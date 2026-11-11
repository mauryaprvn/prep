#!/usr/bin/env python3
"""Layout for the Priority Queue And Heap canvas projection.

Sheets place the note's blocks by id (scripts/build-canvas.py). The note's own figures sit in
full-width rows so their labels stay readable on an iPad 11"; text runs in two columns above them.
"""
import json
from pathlib import Path

HERE = Path(__file__).parent
NOTE = "markdown/dsa/priority-queue.md"
OUT = "cheatsheets/head-first/priority-queue-canvas.html"

S = {
    "T": "Priority Queue And Heap In Go", "P1": "Part 1: Incremental Pattern Builder",
    "H0": "0. Heap Invariant", "H1": "1. Base Go Min-Heap", "H2": "2. Variation: Min-Heap To Max-Heap",
    "H3": "3. Variation: Scalar Priority To Structured Entry", "H4": "4. Variation: Unbounded Heap To Fixed-Size Top-K",
    "H5": "5. Variation: One Heap To Two Heaps", "H6": "6. Variation: Element Heap To Cursor Heap",
    "H7": "7. Variation: Available-Now Heap", "H8": "8. Variation: Lazy Deletion",
    "H9": "9. Variation: Greedy Heap To Best-First Search", "H10": "10. Variation: Heap Alone To Line Sweep + Heap",
    "P2": "Part 2: Full Problem Statements And Go Solutions",
    "L215": "[LC 215](https://leetcode.com/problems/kth-largest-element-in-an-array/): Kth Largest Element In An Array",
    "L703": "[LC 703](https://leetcode.com/problems/kth-largest-element-in-a-stream/): Kth Largest Element In A Stream",
    "L347": "[LC 347](https://leetcode.com/problems/top-k-frequent-elements/): Top K Frequent Elements",
    "F347": "LC 347 Follow-Up: Top K Frequent Over A Stream",
    "L295": "[LC 295](https://leetcode.com/problems/find-median-from-data-stream/): Find Median From Data Stream",
    "L480": "[LC 480](https://leetcode.com/problems/sliding-window-median/): Sliding Window Median",
    "L23": "[LC 23](https://leetcode.com/problems/merge-k-sorted-lists/): Merge K Sorted Lists",
    "L373": "[LC 373](https://leetcode.com/problems/find-k-pairs-with-smallest-sums/): Find K Pairs With Smallest Sums",
    "L621": "[LC 621](https://leetcode.com/problems/task-scheduler/): Task Scheduler",
    "L1834": "[LC 1834](https://leetcode.com/problems/single-threaded-cpu/): Single-Threaded CPU",
    "L743": "[LC 743](https://leetcode.com/problems/network-delay-time/): Network Delay Time",
    "L218": "[LC 218](https://leetcode.com/problems/the-skyline-problem/): The Skyline Problem",
    "PRI": "Pattern Recognition Index", "CR": "Complexity Reference", "SL": "Staff-Level Interview Moves", "PL": "Practice Ladder",
}

LX, LW, RX, RW = 60, 700, 820, 720     # two columns
WX, WW = 160, 1280                      # full-width row for a figure


def it(x):
    """'H4.3' -> block; dict passes through; ('H4.3', 'cls') -> block with class."""
    if isinstance(x, dict): return dict(x)
    if isinstance(x, tuple): return {"b": x[0], "as": x[1]}
    return {"b": x, "as": ""}


def sheet(title, L=(), R=(), W=(), label="", big=False, after_w=()):
    pl = [{"h": title, "x": 60, "y": 36, "w": 1480, "style": "font-size:4.2cqw" if big else ""}]
    for col, (x, w) in ((L, (LX, LW)), (R, (RX, RW))):
        for k, x0 in enumerate(col):
            d = it(x0); d.setdefault("x", x); d.setdefault("w", w)
            d["y"] = (190 if big else 130) if k == 0 else "+16"
            pl.append(d)
    for k, x0 in enumerate(W):
        d = it(x0); d.setdefault("x", WX); d.setdefault("w", WW)
        d["y"] = "max+20"
        pl.append(d)
    return {"place": pl, "label": label}


def recall(front, back, **k): return {"recall": [front, back], **k}
def h3(sid): return {"h": sid, "level": 3}


sheets = [
    sheet("T", L=["T.0", "T.1", "T.2", "T.5", "T.6"], R=["T.3", "T.4",
          {"say": "What does the root prove?", "w": 520}], big=True, label="Title"),
    sheet("P1", L=[h3("H0"), "H0.0", "H0.1"], R=["H0.3", "H0.4", ("H0.5", "box")], label="Heap invariant"),
    sheet("H0", W=[{"b": "H0.2", "w": 1060, "x": 270}, {"b": "H0.6", "w": 1060, "x": 270}], label="Array and tree, sift up and down"),
    sheet("H1", L=["H1.0", "H1.2", "H1.3", "H1.4"], R=["H1.1"], label="Base Go min-heap"),
    sheet("H2", L=[("H2.0", "box"), "H2.1", "H2.2", "H2.3"], R=[("H2.4", "note")], label="Min-heap to max-heap"),
    sheet("H3", L=[("H3.0", "box"), "H3.1"], R=["H3.2", "H3.3", ("H3.4", "note")], label="Structured entry"),
    sheet("H4", L=[("H4.0", "box"), "H4.1", "H4.2", "H4.3"], R=["H4.5", ("H4.6", "note"),
          recall("kth largest / kth smallest", "fixed-size heap")], W=["H4.4"], label="Fixed-size top-k"),
    sheet("H5", L=[("H5.0", "box"), "H5.1"], R=["H5.2", "H5.3", "H5.5", ("H5.6", "box")], label="Two heaps"),
    sheet("H5", W=["H5.4", recall("running median", "two heaps", x=560, w=480)], label="Two heaps partition"),
    sheet("H6", L=[("H6.0", "box"), "H6.1"], R=["H6.2", "H6.3", ("H6.5", "note")], W=["H6.4"], label="Cursor heap"),
    sheet("H6", L=["H6.6", "H6.7"], R=[recall("merge k sorted lists / arrays", "cursor heap")], W=["H6.8"], label="Sorted matrix"),
    sheet("H7", L=[("H7.0", "box"), "H7.1", "H7.2"], R=[("H7.3", "box"), "H7.4", "H7.5", "H7.6"], label="Available-now heap"),
    sheet("H7", L=[("H7.8", "note")], W=["H7.7"], label="Unlock step"),
    sheet("H7", L=["H7.9"], W=["H7.10", ("H7.11", "note")], R=[recall("IPO / prerequisites then choose", "unlock scan + max-heap")], label="Eligible examples"),
    sheet("H8", L=[("H8.0", "box"), "H8.1", "H8.2", "H8.3", "H8.4"], R=[("H8.5", "box"), "H8.6", "H8.7", "H8.8"], label="Lazy deletion"),
    sheet("H8", L=["H8.9", "H8.10"], R=[("H8.12", "note")], W=["H8.11"], label="Lazy deletion trace"),
    sheet("H8", L=["H8.13", "H8.14", "H8.15", "H8.16"], R=["H8.17", "H8.18", recall("sliding window median", "two heaps + lazy deletion")], label="Lazy or indexed"),
    sheet("H9", L=[("H9.0", "box"), ("H9.3", "note")], R=["H9.1"], W=["H9.2"], label="Best-first search"),
    sheet("H10", L=[("H10.0", "box"), ("H10.2", "note")], R=["H10.1", recall("skyline / calendar overlap", "line sweep + active heap")], label="Line sweep + heap"),
]

# Part 2: each problem gets a text + code sheet, then a figure sheet with any trailing text.
problems = {
    "L215": (["L215.0", "L215.1", "L215.2", "L215.5"], ["L215.4"], ["L215.3"], []),
    "L703": (["L703.0", "L703.1", "L703.2"], ["L703.3"], [], []),
    "L347": (["L347.0", "L347.1", "L347.2", "L347.5"], ["L347.4"], ["L347.3"], []),
    "L295": (["L295.0", "L295.1", "L295.2", "L295.5"], ["L295.4"], ["L295.3"], []),
    "L23": (["L23.0", "L23.1", "L23.2", "L23.5"], ["L23.4"], ["L23.3"], []),
    "L373": (["L373.0", "L373.1", "L373.2"], ["L373.4"], ["L373.3"], []),
    "L621": (["L621.0", "L621.1", "L621.2", "L621.5"], ["L621.4"], ["L621.3"], []),
    "L1834": (["L1834.0", "L1834.1", "L1834.2"], ["L1834.4"], ["L1834.3"], []),
    "L743": (["L743.0", "L743.1", "L743.2", "L743.5"], ["L743.4"], ["L743.3"], []),
    "L218": (["L218.0", "L218.1", "L218.2", "L218.5"], ["L218.4"], ["L218.3"], []),
}
sheets.append(sheet("P2", L=["P2.0"], label="Part 2"))


def problem(sid, text, code, figs, extra_code=()):
    """Statement and pattern above the figure; then the code in two columns, split if long."""
    sheets.append(sheet(sid, L=text[:3], R=text[3:], W=figs, label=sid))
    for c in (code,) + tuple(extra_code):
        sheets.append(sheet(sid, W=[{"b": c, "as": "small cols2", "x": 60, "w": 1480}], label=sid + " code"))


problem("L215", ["L215.0", "L215.1", "L215.2", "L215.5"], "L215.4", ["L215.3"])
problem("L703", ["L703.0", "L703.1", "L703.2"], "L703.3", [])
problem("L347", ["L347.0", "L347.1", "L347.2", "L347.5"], "L347.4", ["L347.3"])
sheets += [
    sheet("F347", L=["F347.0", "F347.1"], R=[("F347.2", "box"), ("F347.3", "note")], label="Stream follow-up"),
    sheet("F347", W=["F347.4"], label="Counts and heap view"),
    sheet("F347", L=["F347.5", "F347.6"], R=[("F347.8", "note")], label="Exact insert-only stream"),
    sheet("F347", W=[{"b": "F347.7", "as": "small cols2", "x": 60, "w": 1480}], label="Exact insert-only stream code"),
    sheet("F347", L=["F347.9", "F347.10", "F347.11", "F347.12"], R=["F347.13", "F347.14"], label="O(1) increment, bounded memory"),
    sheet("F347", L=["F347.15", "F347.16"], R=[recall("top k frequent over a stream", "full counts + size-k live-count heap (or Space-Saving)")], label="Sliding window"),
]
problem("L295", ["L295.0", "L295.1", "L295.2", "L295.5"], "L295.4", ["L295.3"])
problem("L480", ["L480.0", "L480.1", "L480.2", "L480.5"], "L480.4@0-70", ["L480.3"], extra_code=("L480.4@70-140",))
for sid, text, code, figs in [
    ("L23", ["L23.0", "L23.1", "L23.2", "L23.5"], "L23.4", ["L23.3"]),
    ("L373", ["L373.0", "L373.1", "L373.2"], "L373.4", ["L373.3"]),
    ("L621", ["L621.0", "L621.1", "L621.2", "L621.5"], "L621.4", ["L621.3"]),
    ("L1834", ["L1834.0", "L1834.1", "L1834.2"], "L1834.4", ["L1834.3"]),
    ("L743", ["L743.0", "L743.1", "L743.2", "L743.5"], "L743.4", ["L743.3"]),
    ("L218", ["L218.0", "L218.1", "L218.2", "L218.5"], "L218.4", ["L218.3"])]:
    problem(sid, text, code, figs)
sheets += [
    sheet("PRI", W=["PRI.0"], label="Pattern recognition index"),
    sheet("CR", L=["CR.0"], R=[h3("SL"), "SL.0"], label="Complexity and interview moves"),
    sheet("PL", W=["PL.0"], label="Practice ladder"),
]
spec = {"note": NOTE, "out": OUT, "title": "Priority Queue And Heap In Go · canvas", "sections": S,
        "notes": [], "recall_labels": ["Prompt wording", "Pattern"], "sheets": sheets}
(HERE / "priority-queue.json").write_text(json.dumps(spec, indent=1, ensure_ascii=False))
print("sheets:", len(sheets))
