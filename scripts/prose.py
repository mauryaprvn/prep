#!/usr/bin/env python3
"""Tooling for the prose loop. The run procedure is docs/prose-loop/PROMPT.md.

Subcommands
  notes                 list the in-scope notes
  hash PATH...          print the sha256 of each file's bytes
  signals PATH...       count prose signals outside protected content
  eligible              list notes that need a pass, in run order
  log PATH ...          append a row to the audit log
  tics                  n-grams whose use rose across the audited notes

Counts are evidence for a human reading, never an acceptance test.
"""

import argparse
import hashlib
import re
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

SCOPE = ("markdown/system-design", "markdown/dsa")
EXCLUDE = re.compile(r"(?:^|/)(?:agents|audit[^/]*)\.md$", re.I)
LOG = ".prose-audit-log.tsv"
BASELINE_FILE = "docs/prose-loop/BASELINE"
LOG_COLUMNS = ("path", "timestamp", "pass", "sha256", "outcome", "notes")

# Signals come from the prose rules in AGENTS.md and from constructions the
# loop has already been caught introducing. Add one only with evidence, which
# means a row in docs/prose-loop/REJECTED.md or a hit from the tics subcommand.
SIGNALS = {
    "em_dash": r"—",
    "wh_cleft": r"\bWhat [a-z][^.!?\n]{0,60}?\b(?:is|are|does|gives|costs|buys|means)\b",
    "cost_figure": r"\bbuys you\b|\bwhat you pay\b|\bthe price you pay\b|\byou pay for\b",
    "in_your_head": r"\bin your head\b",
    "says_nothing": r"\bsays nothing about\b",
    "announced_analogy": r"\bthink of it as\b|\bimagine (?:a|an|the|that)\b|\bpicture (?:a|an|the)\b",
    "authority_phrase": r"\bat its core\b|\bunder the hood\b|\bthe real question is\b|\bthe key insight\b|\bit is worth noting\b",
    "not_x_but_y": r"\b[Nn]ot (?:just |only |merely )?[^.,;:\n]{2,40}, (?:but|it'?s|its|they are|rather) ",
    "signposting": r"\blet'?s (?:dive|look|walk|start)\b|\bas we (?:will see|saw)\b|\bin this section we\b",
    "pep": r"\bbeautifully\b|\belegant(?:ly)?\b|\bthe crux\b|\byou just saved\b|\bwhat separates a\b",
    # A bold-lead sentence (ends in a full stop) is the one AGENTS.md says to
    # turn into the matching alert. A bold label that ends in a colon is a
    # term, table or entry label and stays, so it is not counted.
    "bold_lead_sentence": r"(?m)^(?!\s*\|)\s*(?:[-*>+] |[0-9]+\. )*\*\*[^*\n]{10,120}\.\*\*",
    "bold_mid_sentence": r"(?<=[a-z,] )\*\*[^*\n]+\*\*",
}


def run(*args: str) -> str:
    return subprocess.run(args, capture_output=True, text=True, check=True).stdout


def repo_root() -> Path:
    return Path(run("git", "rev-parse", "--show-toplevel").strip())


ROOT = repo_root()


def in_scope() -> list[str]:
    out = []
    for d in SCOPE:
        base = ROOT / d
        if not base.is_dir():
            continue
        for p in sorted(base.rglob("*.md")):
            rel = p.relative_to(ROOT).as_posix()
            if not EXCLUDE.search(rel):
                out.append(rel)
    return sorted(out)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prose_only(text: str) -> str:
    """Drop fenced code, inline code, HTML and SVG blocks, and image lines.

    Handles both backtick and tilde fences, and keeps line count stable so a
    reported hit can still be found by eye.
    """
    lines = text.split("\n")
    out, fence = [], None
    for line in lines:
        stripped = line.lstrip()
        m = re.match(r"(`{3,}|~{3,})", stripped)
        if m:
            marker = m.group(1)
            if fence is None:
                fence = marker[0] * 3
                out.append("")
                continue
            if marker[0] * 3 == fence:
                fence = None
                out.append("")
                continue
        out.append("" if fence else line)
    text = "\n".join(out)
    text = re.sub(r"<svg\b.*?</svg>", "", text, flags=re.S | re.I)
    text = re.sub(r"<(?:script|style)\b.*?</(?:script|style)>", "", text, flags=re.S | re.I)
    text = re.sub(r"`[^`\n]+`", "", text)
    text = re.sub(r"(?m)^\s*!\[.*$", "", text)
    return text


def read_prose(rel: str) -> str:
    return prose_only((ROOT / rel).read_text(encoding="utf-8"))


def count_signals(text: str) -> dict[str, int]:
    return {name: len(re.findall(pat, text)) for name, pat in SIGNALS.items()}


def log_rows() -> list[dict[str, str]]:
    path = ROOT / LOG
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split("\t")
        parts += [""] * (len(LOG_COLUMNS) - len(parts))
        rows.append(dict(zip(LOG_COLUMNS, parts)))
    return rows


def latest_by_path() -> dict[str, dict[str, str]]:
    latest: dict[str, dict[str, str]] = {}
    for row in log_rows():
        latest[row["path"]] = row
    return latest


def baseline_sha() -> str | None:
    path = ROOT / BASELINE_FILE
    if not path.exists():
        return None
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            return line.split()[0]
    return None


def git_show(sha: str, rel: str) -> str | None:
    proc = subprocess.run(["git", "show", f"{sha}:{rel}"], capture_output=True, text=True)
    return proc.stdout if proc.returncode == 0 else None


# An n-gram built only from function words ("and it is") rises and falls with
# ordinary sentence churn and says nothing about a habit, so it is not reported.
FUNCTION_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "but", "by", "can", "do",
    "does", "for", "from", "has", "have", "in", "is", "it", "its", "not", "of",
    "on", "one", "or", "same", "so", "that", "the", "their", "them", "then",
    "there", "these", "they", "this", "to", "too", "two", "up", "was", "what",
    "when", "which", "will", "with", "you", "your",
}


def has_content_word(gram: str) -> bool:
    return any(w not in FUNCTION_WORDS for w in gram.split())


def ngrams(text: str, lo: int = 3, hi: int = 5):
    words = re.findall(r"[a-z][a-z'-]*", text.lower())
    for n in range(lo, hi + 1):
        for i in range(len(words) - n + 1):
            yield " ".join(words[i : i + n])


# --- subcommands ---------------------------------------------------------


def cmd_notes(_args) -> None:
    for rel in in_scope():
        print(rel)


def cmd_hash(args) -> None:
    for p in args.paths:
        print(f"{sha256(Path(p))}\t{p}")


def cmd_signals(args) -> None:
    for rel in args.paths:
        counts = count_signals(read_prose(rel))
        total = sum(counts.values())
        hits = " ".join(f"{k}={v}" for k, v in counts.items() if v)
        print(f"{rel}\ttotal={total}\t{hits}")


def cmd_eligible(args) -> None:
    latest = latest_by_path()
    rows = []
    for rel in in_scope():
        row = latest.get(rel)
        current = sha256(ROOT / rel)
        if row and row.get("sha256") == current:
            continue
        reason = "never audited" if not row else f"changed since pass {row.get('pass') or '?'}"
        counts = count_signals(read_prose(rel))
        rows.append((sum(counts.values()), rel, reason, counts))
    rows.sort(key=lambda r: (-r[0], r[1]))
    if args.limit:
        rows = rows[: args.limit]
    for total, rel, reason, counts in rows:
        hits = " ".join(f"{k}={v}" for k, v in counts.items() if v)
        print(f"{total}\t{rel}\t{reason}\t{hits}")


def cmd_log(args) -> None:
    rel = Path(args.path).as_posix()
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    row = [rel, stamp, str(args.pass_no), sha256(ROOT / rel), args.outcome, args.notes]
    path = ROOT / LOG
    with path.open("a", encoding="utf-8") as fh:
        fh.write("\t".join(row) + "\n")
    print("\t".join(row))


def cmd_tics(args) -> None:
    """Report n-grams whose document frequency rose across the audited notes.

    The comparison is each audited note against its own text at the baseline
    commit, so it needs no unedited control set and stays valid after every
    note has been audited.
    """
    sha = args.baseline or baseline_sha()
    if not sha:
        sys.exit(f"no baseline commit: pass --baseline or write one to {BASELINE_FILE}")
    audited = [r["path"] for r in log_rows() if (ROOT / r["path"]).exists()]
    audited = sorted(set(audited))
    if not audited:
        sys.exit("no audited notes in the log yet")
    before, after, missing = Counter(), Counter(), []
    for rel in audited:
        old = git_show(sha, rel)
        if old is None:
            missing.append(rel)
            continue
        before.update(set(ngrams(prose_only(old))))
        after.update(set(ngrams(read_prose(rel))))
    n = len(audited) - len(missing)
    rows = []
    for gram, post in after.items():
        pre = before.get(gram, 0)
        if post >= args.min_notes and post - pre >= args.min_rise and has_content_word(gram):
            rows.append((post - pre, post, pre, gram))
    rows.sort(key=lambda r: (-r[0], -r[1], r[3]))
    print(f"# baseline {sha[:12]}  audited notes compared: {n}")
    if missing:
        print(f"# not at baseline (skipped): {', '.join(missing)}")
    print("rise\tnow\twas\tn-gram")
    for rise, post, pre, gram in rows[: args.limit]:
        print(f"+{rise}\t{post}\t{pre}\t{gram}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("notes").set_defaults(func=cmd_notes)

    p = sub.add_parser("hash")
    p.add_argument("paths", nargs="+")
    p.set_defaults(func=cmd_hash)

    p = sub.add_parser("signals")
    p.add_argument("paths", nargs="+")
    p.set_defaults(func=cmd_signals)

    p = sub.add_parser("eligible")
    p.add_argument("--limit", type=int, default=0)
    p.set_defaults(func=cmd_eligible)

    p = sub.add_parser("log")
    p.add_argument("path")
    p.add_argument("--pass", dest="pass_no", type=int, required=True)
    p.add_argument("--outcome", required=True, choices=["edited", "no change", "partial", "historical"])
    p.add_argument("--notes", required=True)
    p.set_defaults(func=cmd_log)

    p = sub.add_parser("tics")
    p.add_argument("--baseline")
    p.add_argument("--min-notes", type=int, default=3)
    p.add_argument("--min-rise", type=int, default=2)
    p.add_argument("--limit", type=int, default=40)
    p.set_defaults(func=cmd_tics)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
