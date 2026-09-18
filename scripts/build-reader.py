#!/usr/bin/env python3
"""Index every Markdown note under markdown/ for the reader site.

This script never modifies a note. It reads markdown/, derives navigation
metadata that already exists in the text (title from the first h1, topic from
the folder, outline from the headings), and writes two JSON files that the
reader loads:

    reader/data/index.json   metadata only, loaded on startup
    reader/data/search.json  full note bodies, loaded on first search

Standard library only. Run it after adding or renaming a note.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys
import time


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "markdown"
OUT = ROOT / "reader" / "data"

SKIP_NAMES = {"AGENTS.md", "REVIEW.md"}

TOPIC_LABELS = {
    "ai": "AI",
    "dsa": "DSA",
    "golang": "Go",
    "interview-prep": "Interview Prep",
    "lld": "LLD",
    "system-design": "System Design",
}

GROUP_LABELS = {
    "ai-foundations": "AI Foundations",
    "buckets": "Buckets",
    "data-structures-for-scale": "Data Structures For Scale",
    "drills": "Drills",
    "foundations": "Foundations",
}

ORDER_PREFIX = re.compile(r"^(\d+)-")

FENCE = re.compile(r"^\s{0,3}(```|~~~)")
HEADING = re.compile(r"^(#{1,4})\s+(.+?)\s*#*\s*$")
IMAGE = re.compile(r"!\[[^\]]*\]\(([^)\s]+)")
WORDS_PER_MINUTE = 220


def label_for(slug: str, table: dict) -> str:
    if slug in table:
        return table[slug]
    return slug.replace("-", " ").title()


def clean_inline(text: str) -> str:
    """Strip the Markdown decoration that would look wrong in a nav label."""
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"\*\*([^*]*)\*\*", r"\1", text)
    text = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"\1", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    return text.strip()


def iter_notes(src: Path):
    for path in sorted(src.rglob("*.md")):
        parts = path.relative_to(src).parts
        if "assets" in parts:
            continue
        if path.name in SKIP_NAMES:
            continue
        yield path


def parse_note(path: Path) -> dict:
    raw = path.read_text(encoding="utf-8")
    lines = raw.split("\n")

    title = ""
    headings = []
    in_fence = False
    fence_marker = ""

    for line in lines:
        fence_hit = FENCE.match(line)
        if fence_hit:
            marker = fence_hit.group(1)
            if not in_fence:
                in_fence, fence_marker = True, marker
            elif marker == fence_marker:
                in_fence, fence_marker = False, ""
            continue
        if in_fence:
            continue

        hit = HEADING.match(line)
        if not hit:
            continue
        level = len(hit.group(1))
        text = clean_inline(hit.group(2))
        if not text:
            continue
        if level == 1 and not title:
            title = text
        elif level in (2, 3):
            headings.append({"level": level, "text": text})

    rel = path.relative_to(SRC)
    parts = list(rel.parts)
    topic = parts[0]
    group = parts[1] if len(parts) > 2 else ""
    doc_id = str(rel.with_suffix("")).replace(os.sep, "/")

    if not title:
        title = rel.stem.replace("-", " ").title()

    words = len(raw.split())

    return {
        "id": doc_id,
        "path": "markdown/" + str(rel).replace(os.sep, "/"),
        "dir": "markdown/" + str(rel.parent).replace(os.sep, "/"),
        "title": title,
        "topic": topic,
        "topicLabel": label_for(topic, TOPIC_LABELS),
        "group": group,
        "groupLabel": label_for(group, GROUP_LABELS) if group else "",
        "headings": headings,
        "sections": len(headings),
        "words": words,
        "minutes": max(1, round(words / WORDS_PER_MINUTE)),
        "bytes": len(raw.encode("utf-8")),
        "modified": time.strftime("%Y-%m-%d", time.localtime(path.stat().st_mtime)),
        "mermaid": "```mermaid" in raw,
        "images": len(IMAGE.findall(raw)),
    }, raw


def build() -> int:
    if not SRC.is_dir():
        print("no markdown/ directory at %s" % SRC, file=sys.stderr)
        return 1

    notes = []
    bodies = {}
    failures = []

    for path in iter_notes(SRC):
        try:
            note, raw = parse_note(path)
        except Exception as err:  # keep going, report the file
            failures.append("%s: %s" % (path, err))
            continue
        notes.append(note)
        bodies[note["id"]] = raw

    def sort_key(n):
        # A numeric file-name prefix ("03-strings.md") sets the reading order
        # inside a folder; other notes keep sorting by title.
        hit = ORDER_PREFIX.match(n["path"].rsplit("/", 1)[-1])
        order = int(hit.group(1)) if hit else float("inf")
        return (n["topic"], n["group"], order, n["title"].lower())

    notes.sort(key=sort_key)

    topics = {}
    for note in notes:
        entry = topics.setdefault(
            note["topic"],
            {"id": note["topic"], "label": note["topicLabel"], "count": 0, "groups": []},
        )
        entry["count"] += 1
        if note["group"] and note["groupLabel"] not in entry["groups"]:
            entry["groups"].append(note["groupLabel"])

    index = {
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "counts": {
            "notes": len(notes),
            "topics": len(topics),
            "words": sum(n["words"] for n in notes),
            "diagrams": sum(n["images"] for n in notes),
        },
        "topics": [topics[k] for k in sorted(topics, key=lambda k: -topics[k]["count"])],
        "notes": notes,
    }

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "index.json").write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
    (OUT / "search.json").write_text(json.dumps(bodies, ensure_ascii=False), encoding="utf-8")

    idx_kb = (OUT / "index.json").stat().st_size / 1024
    src_kb = (OUT / "search.json").stat().st_size / 1024
    print("indexed %d notes across %d topics" % (len(notes), len(topics)))
    print("  reader/data/index.json   %6.0f KB" % idx_kb)
    print("  reader/data/search.json  %6.0f KB" % src_kb)

    for line in failures:
        print("  skipped %s" % line, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(build())
