#!/usr/bin/env python3
"""Index every Markdown note under markdown/ for the reader site.

This script never modifies a note. It reads markdown/, derives navigation
metadata that already exists in the text (title from the first h1, topic from
the folder, outline from the headings), and writes two JSON files that the
reader loads:

    reader/data/index.json   metadata only, loaded on startup
    reader/data/search.json  full note bodies, loaded on first search

A note that links to a folder under labs/ gets a code view: the index lists
that lab's files and the Go symbols in them, and the reader fetches the files
at runtime. A lab can declare versions of the same files in a `.reader.json`
(see lab_variants); the code view then shows them as sibling tabs.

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

SKIP_NAMES = {"AGENTS.md", "REVIEW.md", "LLD_PLAYBOOK.md"}
SKIP_GROUPS = {
    ("system-design", "11-drills"),
    ("system-design", "12-curriculum"),
}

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
    "async": "Async Messaging",
    "identity-and-access": "Identity and Access",
    "problems": "Design Problems",
    "specialized-structures": "Specialized Data Structures",
}

ORDER_PREFIX = re.compile(r"^(\d+)-")

# The study order of a topic's notes in the rail, by file stem or group folder.
# A numeric file-name prefix does the same job, but renaming a note breaks the
# links to it and its assets folder, so topics with long-lived file names list
# their order here. Notes missing from a list follow it, sorted by title.
READING_ORDER = {
    "dsa": [
        "hashing",
        "two-pointers",
        "sliding-window",
        "binary-search",
        "linked-list",
        "stack-queue-staff-interview-prep-go",
        "monotonic-stack-queue-recreated",
        "monotonic-stack-queue-2d-visual-guide",
        "priority-queue",
        "merge-intervals-line-sweep",
        "greedy-staff-interview-prep-go",
        "recursive-patterns",
        "binary-tree-recreated",
        "bst-staff-interview-prep-go",
        "trie-staff-interview-prep-go",
        "bitmask",
        "union-find-disjoint-set",
        "graphs",
        "dynamic-programming",
        "b-plus-tree",
        "pitfall-patterns",
        "networking",
    ],
}

# A decision audit names the note it audits on its "Companion to:" line. The
# rail lists the audit under that note instead of as a note of its own.
AUDIT_SUFFIX = "-decision-audit"
AUDIT_PREFIX = re.compile(r"^Decision Audit:\s*", re.I)
COMPANION_LINE = re.compile(r"^Companion to:\s*`([^`]+\.md)`", re.M)

LABS = ROOT / "labs"
LAB_LINK = re.compile(r"\]\(([^)\s]*labs/[^)\s#]*)")
LAB_SKIP_DIRS = {"node_modules", "vendor", "bin", "dist", "build"}
LAB_SKIP_FILES = {"go.sum"}
LAB_TEXT = {".go", ".mod", ".md", ".json", ".yaml", ".yml", ".sql", ".sh", ".proto",
            ".toml", ".txt", ".py", ".js", ".ts"}
LAB_NAMED = {"Makefile", "Dockerfile"}
LAB_MAX_BYTES = 200_000

GO_FUNC = re.compile(r"^func\s+(?:\(\s*(?:\w+\s+)?\*?\s*(\w+)(?:\[[^\]]*\])?\s*\)\s*)?(\w+)")
GO_TOP = re.compile(r"^(type|const|var)\s+(\w+)")
GO_BLOCK = re.compile(r"^(type|const|var)\s*\($")
GO_BLOCK_ITEM = re.compile(r"^\t(\w+)\b")

FENCE = re.compile(r"^\s{0,3}(```|~~~)")
HEADING = re.compile(r"^(#{1,4})\s+(.+?)\s*#*\s*$")
IMAGE = re.compile(r"!\[[^\]]*\]\(([^)\s]+)")
WORDS_PER_MINUTE = 220


def label_for(slug: str, table: dict) -> str:
    # "03-data-modeling" is labelled "Data Modeling"; the prefix only sets order.
    slug = ORDER_PREFIX.sub("", slug)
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
        if len(parts) >= 2 and (parts[0], parts[1]) in SKIP_GROUPS:
            continue
        if path.name in SKIP_NAMES:
            continue
        yield path


PATTERN_LINK = re.compile(r"\(\.\./(\d{2}-[^/]+)/[^)#]+\.md")
PATTERN_FOLDER_MAP = {
    "06-consistency": "Consistency & Leases",
    "08-async": "Async & Outbox",
    "05-scaling-data": "Sharding & Scale",
    "09-specialized-structures": "Indexes & Filters",
    "04-storage": "Storage Engines",
    "03-data-modeling": "Data Modeling",
    "07-read-path": "Caching & Read Path",
    "14-kafka": "Kafka",
    "13-redis": "Redis",
    "02-identity-and-access": "Access & Safety",
    "01-request-path": "Edge & Routing",
}


def extract_patterns(topic: str, group: str, stem: str, raw: str) -> list:
    if topic != "system-design" or group != "10-problems" or stem == "00-overview":
        return []
    found = []
    for folder in PATTERN_LINK.findall(raw):
        label = PATTERN_FOLDER_MAP.get(folder)
        if label and label not in found:
            found.append(label)
    return found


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

    companion = ""
    if path.stem.endswith(AUDIT_SUFFIX):
        hit = COMPANION_LINE.search(raw)
        target = (path.parent / hit.group(1)).resolve() if hit else None
        if target and target.is_file():
            companion = str(target.relative_to(SRC).with_suffix("")).replace(os.sep, "/")
        else:
            print("warning: %s names no companion note; listed on its own" % rel, file=sys.stderr)

    patterns = extract_patterns(topic, group, path.stem, raw)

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
        **({"patterns": patterns} if patterns else {}),
        **({"companion": companion} if companion else {}),
    }, raw


def go_symbols(text: str, rel: str) -> list:
    """Top-level Go declarations: types, funcs, methods, consts and vars."""
    out = []
    block = ""
    for no, line in enumerate(text.split("\n"), 1):
        if block:
            if line.startswith(")"):
                block = ""
                continue
            hit = GO_BLOCK_ITEM.match(line)
            if hit and hit.group(1) != "_":
                out.append({"name": hit.group(1), "kind": block, "file": rel, "line": no})
            continue
        hit = GO_BLOCK.match(line)
        if hit:
            block = hit.group(1)
            continue
        hit = GO_FUNC.match(line)
        if hit:
            recv, name = hit.group(1), hit.group(2)
            sym = {"name": name, "kind": "method" if recv else "func", "file": rel, "line": no}
            if recv:
                sym["recv"] = recv
            out.append(sym)
            continue
        hit = GO_TOP.match(line)
        if hit and hit.group(2) != "_":
            out.append({"name": hit.group(2), "kind": hit.group(1), "file": rel, "line": no})
    return out


def file_summary(text: str) -> str:
    """The first sentence of the first comment block, for the file map."""
    lines = []
    for line in text.split("\n"):
        s = line.strip()
        if s.startswith("//") and not s.startswith("//go:"):
            lines.append(s[2:].strip())
        elif lines:
            break
    summary = " ".join(lines)
    hit = re.match(r"(.+?\.)(\s|$)", summary)
    return (hit.group(1) if hit else summary)[:180]


def lab_variants(path: Path) -> list:
    """Versions of the same files, from the lab's `.reader.json`:

        {"variants": [{"dir": "", "label": "Generic"},
                      {"dir": "nongeneric", "label": "Non-generic"}]}

    `dir` is "" for the lab root, or a folder inside the lab. A file in one
    version folder and a file with the same relative path in another become one
    entry in the file list, with one tab for each version. The first version is
    the one the list shows. A broken file is reported and ignored.
    """
    cfg = path / ".reader.json"
    if not cfg.is_file():
        return []
    try:
        data = json.loads(cfg.read_text(encoding="utf-8"))
        out = []
        for v in data.get("variants", []):
            d = str(v.get("dir", "")).strip("/")
            if d and not (path / d).is_dir():
                raise ValueError("no folder %r" % d)
            out.append({"dir": d, "label": str(v.get("label") or d or "root")})
    except (ValueError, AttributeError) as err:
        print("warning: %s: %s; versions ignored" % (cfg, err), file=sys.stderr)
        return []
    return out if len(out) > 1 else []


def parse_lab(path: Path) -> dict:
    files = []
    symbols = []
    for f in sorted(path.rglob("*")):
        rel_parts = f.relative_to(path).parts
        if not f.is_file() or any(p.startswith(".") or p in LAB_SKIP_DIRS for p in rel_parts):
            continue
        if f.name in LAB_SKIP_FILES:
            continue
        if f.suffix not in LAB_TEXT and f.name not in LAB_NAMED:
            continue
        if f.stat().st_size > LAB_MAX_BYTES:
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        rel = "/".join(rel_parts)
        files.append({
            "path": rel,
            "lines": text.count("\n") + (0 if text.endswith("\n") else 1),
            "test": f.name.endswith("_test.go"),
            "summary": file_summary(text) if f.suffix == ".go" else "",
        })
        if f.suffix == ".go":
            symbols.extend(go_symbols(text, rel))

    rel_dir = path.relative_to(ROOT).as_posix()
    name = path.name.replace("-", " ").title()
    return {
        "id": "code/" + path.relative_to(LABS).as_posix(),
        "dir": rel_dir,
        "name": name,
        "title": name + " (Code)",
        "files": files,
        "symbols": symbols,
        "variants": lab_variants(path),
        "lines": sum(f["lines"] for f in files),
        "tests": sum(1 for f in files if f["test"]),
    }


def find_labs(notes: list, bodies: dict) -> list:
    """Pair each note with the first labs/ folder it links to."""
    labs = []
    seen = set()
    for note in notes:
        for href in LAB_LINK.findall(bodies[note["id"]]):
            target = (ROOT / note["dir"] / href).resolve()
            try:
                target.relative_to(LABS)
            except ValueError:
                continue
            if not target.is_dir() or target in seen:
                continue
            seen.add(target)
            lab = parse_lab(target)
            if not lab["files"]:
                continue
            lab["note"] = note["id"]
            lab["topic"] = note["topic"]
            lab["topicLabel"] = note["topicLabel"]
            note["lab"] = lab["id"]
            note["railTitle"] = lab["name"] + " (Design)"
            labs.append(lab)
            break
    return labs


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

    by_id = {n["id"]: n for n in notes}

    def base_key(n):
        # READING_ORDER, when the topic has one, ranks notes and group folders.
        # Inside that, a numeric file-name prefix ("03-strings.md") sets the
        # order within a folder, and the same prefix on a group folder
        # ("03-data-modeling/") orders the groups. Ties sort by title.
        name = n["path"].rsplit("/", 1)[-1]
        listed = READING_ORDER.get(n["topic"])
        rank = 0
        if listed:
            slot = n["group"] or name[:-3]
            rank = listed.index(slot) if slot in listed else len(listed)
        hit = ORDER_PREFIX.match(name)
        order = int(hit.group(1)) if hit else float("inf")
        group_hit = ORDER_PREFIX.match(n["group"])
        group_order = int(group_hit.group(1)) if group_hit else float("inf")
        return (n["topic"], rank, n["group"] != "", group_order, n["group"], order, n["title"].lower())

    def sort_key(n):
        # An audit sorts directly after its companion note.
        companion = by_id.get(n.get("companion", ""))
        if companion:
            return base_key(companion) + (1, n["title"].lower())
        return base_key(n) + (0, "")

    # Label each audit by what it adds to its companion: a note with one audit
    # shows "Decision audit"; a note with several names each one.
    audits = {}
    for n in notes:
        if n.get("companion") in by_id:
            audits.setdefault(n["companion"], []).append(n)
        else:
            n.pop("companion", None)
    for group in audits.values():
        for n in group:
            rest = AUDIT_PREFIX.sub("", n["title"])
            n["railTitle"] = "Decision audit" if len(group) == 1 else "Decision audit: " + rest

    notes.sort(key=sort_key)
    labs = find_labs(notes, bodies)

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
            "labs": len(labs),
        },
        "topics": [topics[k] for k in sorted(topics, key=lambda k: -topics[k]["count"])],
        "notes": notes,
        "labs": labs,
    }

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "index.json").write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
    (OUT / "search.json").write_text(json.dumps(bodies, ensure_ascii=False), encoding="utf-8")

    idx_kb = (OUT / "index.json").stat().st_size / 1024
    src_kb = (OUT / "search.json").stat().st_size / 1024
    print("indexed %d notes across %d topics, %d labs" % (len(notes), len(topics), len(labs)))
    print("  reader/data/index.json   %6.0f KB" % idx_kb)
    print("  reader/data/search.json  %6.0f KB" % src_kb)

    for line in failures:
        print("  skipped %s" % line, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(build())
