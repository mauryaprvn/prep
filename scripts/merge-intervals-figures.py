#!/usr/bin/env python3
"""Draw the figures for markdown/dsa/merge-intervals-line-sweep.md.

Same style as scripts/hashing-figures.py: intervals drawn as bars on a number
line where position matters, then one row per step of the algorithm with the
state it keeps. Sage marks what the step produced.

    python3 scripts/merge-intervals-figures.py
"""
import heapq
import importlib.util
from bisect import bisect_left, bisect_right
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("hf", ROOT / "scripts/hashing-figures.py")
hf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hf)
hf.OUT = ROOT / "markdown/dsa/assets/merge-intervals-line-sweep"
cell, text, arrow, svg, big = hf.cell, hf.text, hf.arrow, hf.svg, hf.big

SAGE, SAGE_D = "#6f8c75", "#506b56"


def heavy(c):
    c = c.replace('stroke-width="1.5"', 'stroke-width="3" stroke="#44403c"', 1)
    for s in ("#a8a29e", "#506b56"):
        c = c.replace(f'stroke="{s}" stroke-width="3"', 'stroke-width="3"')
    return c


def rule(y, x1=40, x2=1160):
    return f'<line x1="{x1}" y1="{y}" x2="{x2}" y2="{y}" stroke="#d6d3d1" stroke-width="1"/>'


# ------------------------------------------------------------ number line

class Line:
    def __init__(self, lo, hi, x0=150, x1=1120):
        self.lo, self.hi, self.x0, self.x1 = lo, hi, x0, x1

    def x(self, v):
        return self.x0 + (v - self.lo) * (self.x1 - self.x0) / (self.hi - self.lo)

    def axis(self, b, y, step=1, labels=None):
        b.append(f'<line x1="{self.x0}" y1="{y}" x2="{self.x1}" y2="{y}" stroke="#a8a29e" stroke-width="1.5"/>')
        v = self.lo
        while v <= self.hi:
            if labels is None or v in labels:
                b.append(f'<line x1="{self.x(v)}" y1="{y - 4}" x2="{self.x(v)}" y2="{y + 4}" stroke="#a8a29e" stroke-width="1.5"/>')
                b.append(text(self.x(v), y + 20, str(v), "idx"))
            v += step

    def bar(self, b, y, a, c, label, kind="n", h=24):
        fill, stroke, cls = {"n": ("#ffffff", "#a8a29e", "ck"), "k": (SAGE, SAGE_D, "cw"),
                             "e": ("none", "#a8a29e", "cd")}[kind]
        dash = ' stroke-dasharray="5 4"' if kind == "e" else ""
        w = max(self.x(c) - self.x(a), 4)
        b.append(f'<rect x="{self.x(a)}" y="{y}" width="{w}" height="{h}" rx="5" fill="{fill}" '
                 f'stroke="{stroke}" stroke-width="1.5"{dash}/>')
        if label and len(label) * 8 + 8 > w:      # too narrow: label beside the bar
            b.append(f'<text class="ck" x="{self.x(a) + w + 6}" y="{y + h / 2}" style="font-size:13px;text-anchor:start">{label}</text>')
        else:
            b.append(f'<text class="{cls}" x="{self.x(a) + w / 2}" y="{y + h / 2}" style="font-size:13px">{label}</text>')


# ------------------------------------------------------------ step table

def table(b, y0, cols, rows, pitch=46):
    """cols: [(x, header, anchor)]; rows: lists of items, one per column.
    item: str | (cls, str) | ("cells", [(text, kind)], width)"""
    for x, h, anc in cols:
        t = text(x, y0, h, "col", anc)
        if anc == "start":
            t = t.replace('class="col"', 'class="col" style="text-anchor:start"')
        b.append(t)
    b.append(rule(y0 + 10))
    for r, row in enumerate(rows):
        y = y0 + 22 + r * pitch
        for (x, _, anc), item in zip(cols, row):
            if item is None or item == "":
                continue
            if isinstance(item, str):
                b.append(text(x, y + 20, item, "lab", anc))
            elif item[0] == "cells":
                cells, w = item[1], item[2]
                for k, (t, kd) in enumerate(cells):
                    b.append(cell(x + k * (w + 6), y, w, 32, t, kd))
            else:
                b.append(text(x, y + 20, item[1], item[0], anc))
    return y0 + 22 + len(rows) * pitch


def foot(b, y, lines):
    for k, line in enumerate(lines):
        b.append(text(40, y + k * 24, line, "note"))
    return y + 24 * len(lines)


# ------------------------------------------------------------ §0 events and the active count

M56 = [[1, 3], [2, 6], [8, 10], [15, 18]]


def events_of(iv, start_first=True):
    ev = []
    for a, c in iv:
        ev.append((a, +1))
        ev.append((c, -1))
    ev.sort(key=lambda e: (e[0], -e[1] if start_first else e[1]))
    return ev


def sweep_count():
    L = Line(0, 19, 150, 1120)
    b = [text(40, 104, "intervals", "lab")]
    for k, (a, c) in enumerate(M56):
        L.bar(b, 88 + (k % 2) * 30, a, c, f"[{a},{c}]")
    L.axis(b, 160)
    b.append(text(40, 214, "events", "lab"))
    ev = events_of(M56)
    for a, d in ev:
        x = L.x(a)
        b.append(f'<path d="M{x} 190 l-6 10 h12 z" fill="{"#44403c" if d > 0 else "#a8a29e"}"/>')
        b.append(text(x, 222, "+1" if d > 0 else "−1", "code", "middle"))
    # active count as a step line
    b.append(text(40, 300, "active", "lab"))
    base, unit = 330, 26
    b.append(f'<line x1="{L.x0}" y1="{base}" x2="{L.x1}" y2="{base}" stroke="#d6d3d1" stroke-width="1"/>')
    act, prev = 0, L.x0
    pts = [f"{L.x0},{base}"]
    for a, d in ev:
        x = L.x(a)
        pts.append(f"{x},{base - act * unit}")
        act += d
        pts.append(f"{x},{base - act * unit}")
    pts.append(f"{L.x1},{base}")
    b.append(f'<polyline points="{" ".join(pts)}" fill="none" stroke="{SAGE_D}" stroke-width="2.5"/>')
    for v in (1, 2):
        b.append(text(L.x0 - 10, base - v * unit + 4, str(v), "idx"))
    b.append(text(L.x(2) + 30, base - 2 * unit - 8, "2 open at once", "sub"))
    y = foot(b, 380, ["Each interval becomes a +1 at its start and a −1 at its end. Sorted by coordinate and summed left to right,",
                      "they give the number of open intervals at every point. Between two events the count cannot change."])
    svg("00-sweep-count.svg", y + 20, "Events and the active count for [[1,3],[2,6],[8,10],[15,18]]",
        "Starts add 1, ends subtract 1; the running sum is how many intervals cover each point.", b,
        "Events at 1, 2, 3, 6, 8, 10, 15, 18. The count rises to 2 between 2 and 3 and is 0 in the gaps.")


# ------------------------------------------------------------ §1 ties at a shared endpoint

def ties():
    b = []
    L = Line(0, 6, 150, 520)
    for p, (title, start_first, verdict) in enumerate([
            ("closed [1,4] and [4,5]: start before end", True, "count stays 1 at x = 4: one block [1,5]"),
            ("half-open [1,4) and [4,5): end before start", False, "count drops to 0 at x = 4: the room is free again")]):
        y0 = 100 + p * 200
        b.append(text(40, y0, title, "h").replace('class="h"', 'class="h" style="font-size:15px"'))
        L.bar(b, y0 + 16, 1, 4, "[1,4]")
        L.bar(b, y0 + 46, 4, 5, "[4,5]")
        L.axis(b, y0 + 90)
        ev = events_of([[1, 4], [4, 5]], start_first)
        act, seq = 0, []
        for a, d in ev:
            act += d
            seq.append((a, d, act))
        x = 600
        b.append(text(x, y0 + 30, "events in order, count after each", "col", "start"))
        for k, (a, d, c) in enumerate(seq):
            kind = "k" if (a == 4) else "n"
            b.append(cell(x + k * 130, y0 + 44, 120, 34, f"{a}{'+' if d > 0 else '−'}  → {c}", kind))
        b.append(text(x, y0 + 106, verdict, "res"))
    y = foot(b, 500, ["At x = 4 one interval ends and one starts. The tie rule in the sort decides which is applied first,",
                      "and with it whether the two intervals count as touching (merge) or as back to back (reuse)."])
    svg("01-boundary-ties.svg", y + 20, "The tie at x = 4 decides whether [1,4] and [4,5] touch",
        "Green events share the coordinate 4; only their order differs.", b,
        "Start-first keeps the count at 1 and merges into [1,5]; end-first drops it to 0, so a room is reused.")


# ------------------------------------------------------------ §2 covered blocks from the count

def covered_blocks():
    ev = events_of(M56)
    rows, act, start, res = [], 0, None, []
    for a, d in ev:
        before = act
        if act == 0 and d > 0:
            start = a
        act += d
        note, out = "", ""
        if before == 0 and d > 0:
            note = ("lab", f"0 → 1: block starts at {a}")
        elif act == 0:
            res.append([start, a])
            note = ("res", f"1 → 0: emit [{start},{a}]")
        else:
            note = ("sub", "still covered")
        rows.append([f"x = {a}", "+1" if d > 0 else "−1", f"{before} → {act}", note,
                     ("cells", [(f"[{s},{e}]", "k") for s, e in res], 66)])
    b = []
    y = table(b, 100, [(40, "event", "start"), (170, "delta", "start"), (260, "active", "start"),
                       (400, "what happens", "start"), (720, "output so far", "start")], rows)
    y = foot(b, y + 20, ["A block starts when the count leaves 0 and ends when it returns to 0. Inside a block at least one",
                         "interval covers every point, so the block is one merged interval."])
    svg("02-covered-component.svg", y + 20, "Merged blocks from the active count on [[1,3],[2,6],[8,10],[15,18]]",
        "Remember where the count left 0; emit the block when it comes back to 0.", b,
        "Blocks [1,6], [8,10], [15,18].")


# ------------------------------------------------------------ §3 last merged block

def last_block():
    L = Line(0, 19, 150, 1120)
    b = [text(40, 100, "sorted by start", "lab")]
    for k, (a, c) in enumerate(M56):
        L.bar(b, 84 + (k % 2) * 30, a, c, f"[{a},{c}]")
    L.axis(b, 156)
    rows, res = [], []
    for a, c in M56:
        if res and a <= res[-1][1]:
            old = res[-1][1]
            res[-1][1] = max(old, c)
            act = ("res", f"{a} <= {old}: extend last block to end {res[-1][1]}")
        else:
            act = ("lab", f"starts after the last block ends: new block" if res else "first interval: new block")
            res.append([a, c])
        rows.append([f"[{a},{c}]", act, ("cells", [(f"[{s},{e}]", "k" if i == len(res) - 1 else "n")
                                                    for i, (s, e) in enumerate(res)], 66)])
    y = table(b, 210, [(40, "next interval", "start"), (200, "compare with the last block", "start"),
                       (720, "res (last block green)", "start")], rows)
    y = foot(b, y + 20, ["Sorted by start, an interval can only overlap the block before it: every earlier block ends before",
                         "that block starts. So only the last block of res can still grow."])
    svg("03-last-merged-block.svg", y + 20, "Merge Intervals on [[1,3],[2,6],[8,10],[15,18]]",
        "Each interval either extends the last merged block or starts a new one.", b,
        "[2,6] extends [1,3] to [1,6]; [8,10] and [15,18] start new blocks.")


# ------------------------------------------------------------ §4 insert interval

def insert_zones():
    iv = [[1, 2], [3, 5], [6, 7], [8, 10], [12, 16]]
    new = [4, 8]
    L = Line(0, 17, 150, 1120)
    b = [text(40, 104, "intervals", "lab"), text(40, 150, "new", "lab")]
    zone = []
    for a, c in iv:
        z = "left" if c < new[0] else ("right" if a > 10 else "middle")
        zone.append(z)
        L.bar(b, 90, a, c, f"[{a},{c}]", "k" if z == "middle" else "n")
    L.bar(b, 136, 4, 8, "[4,8]")
    L.bar(b, 176, 3, 10, "grows to [3,10]", "k")
    L.axis(b, 226)
    for z, (xa, xb) in (("left", (0, 2.5)), ("middle", (2.5, 11)), ("right", (11, 17))):
        b.append(text((L.x(xa) + L.x(xb)) / 2, 272, z, "res" if z == "middle" else "lab", "middle"))
    rows = []
    cur = list(new)
    for (a, c), z in zip(iv, zone):
        if z == "left":
            rows.append([f"[{a},{c}]", f"ends at {c} < new start {new[0]}: copy", f"[{cur[0]},{cur[1]}]"])
        elif z == "middle":
            before = cur[1]
            cur = [min(cur[0], a), max(cur[1], c)]
            rows.append([f"[{a},{c}]", ("res", f"starts at {a} <= new end {before}: absorb"),
                         ("res", f"[{cur[0]},{cur[1]}]")])
        else:
            rows.append([f"[{a},{c}]", f"starts at {a} > {cur[1]}: append new, then copy", f"[{cur[0]},{cur[1]}]"])
    y = table(b, 310, [(40, "interval", "start"), (200, "zone test", "start"), (720, "new interval", "start")], rows, 42)
    y = foot(b, y + 20, ["The list is already sorted and disjoint, so one pass splits it into three runs. Result: [[1,2],[3,10],[12,16]]."])
    svg("04-insert-three-zones.svg", y + 20, "Insert Interval [4,8] into [[1,2],[3,5],[6,7],[8,10],[12,16]]",
        "Left intervals are copied, middle intervals are absorbed into the new one, right intervals are copied after it.", b,
        "[1,2] is left; [3,5], [6,7], [8,10] are absorbed into [3,10]; [12,16] is right.")


# ------------------------------------------------------------ §5 peak overlap

def peak():
    iv = [[0, 30], [5, 10], [15, 20]]
    L = Line(0, 31, 150, 1120)
    b = [text(40, 104, "meetings", "lab")]
    for k, (a, c) in enumerate(iv):
        L.bar(b, 88 + k * 28, a, c, f"[{a},{c})")
    L.axis(b, 184, 5)
    ev = events_of(iv, start_first=False)
    rows, act, best = [], 0, 0
    for a, d in ev:
        act += d
        hit = act > best
        best = max(best, act)
        rows.append([f"x = {a}", "start +1" if d > 0 else "end −1", ("res" if hit else "lab", str(act)),
                     ("res" if hit else "lab", str(best))])
    y = table(b, 240, [(40, "event", "start"), (200, "kind", "start"), (380, "active", "start"), (520, "best", "start")], rows, 40)
    y = foot(b, y + 20, ["Meetings are [start, end), so at a shared time the end is applied before the start. Best = 2 rooms."])
    svg("04-counter-peak.svg", y + 20, "Meeting Rooms II on [[0,30],[5,10],[15,20]]",
        "Track the largest value the active count reaches.", b,
        "The count reaches 2 at x = 5 and again at x = 15. Two rooms.")


# ------------------------------------------------------------ §6 difference array

def diff_array():
    trips = [[2, 1, 5], [3, 3, 7]]
    cap = 4
    n = 8
    diff = [0] * n
    for w, s, e in trips:
        diff[s] += w
        diff[e] -= w
    pre, run = [], 0
    for v in diff:
        run += v
        pre.append(run)
    b = []
    x0, p = 200, 90
    for i in range(n):
        b.append(text(x0 + i * p + 40, 104, f"stop {i}", "col"))
    b.append(text(40, 140, "trip 2 people, 1 → 5", "lab"))
    b.append(text(40, 186, "trip 3 people, 3 → 7", "lab"))
    for i in range(n):
        v1 = "+2" if i == 1 else ("−2" if i == 5 else "")
        v2 = "+3" if i == 3 else ("−3" if i == 7 else "")
        b.append(cell(x0 + i * p, 116, 80, 36, v1, "n" if v1 else "e"))
        b.append(cell(x0 + i * p, 162, 80, 36, v2, "n" if v2 else "e"))
    b.append(text(40, 240, "diff", "lab"))
    b.append(text(40, 296, "running sum", "lab"))
    for i in range(n):
        b.append(cell(x0 + i * p, 216, 80, 36, f"{diff[i]:+d}" if diff[i] else "0"))
        b.append(cell(x0 + i * p, 272, 80, 36, str(pre[i]), "k" if pre[i] > cap else "n"))
    b.append(text(x0 + 3 * p + 40, 340, "5 > capacity 4: return false", "res", "middle"))
    y = foot(b, 380, ["Stops are small integers, so they index an array directly: no events to sort. Each trip writes +people at",
                      "its pickup and −people at its drop-off, and the running sum is the load between stops."])
    svg("05-difference-array.svg", y + 20, "Car Pooling on trips [[2,1,5],[3,3,7]], capacity 4",
        "The array index is the coordinate, so the running sum replaces the sorted sweep.", b,
        "Load is 2 from stop 1, 5 from stop 3, so capacity 4 is exceeded.")


# ------------------------------------------------------------ §7 free time

def gaps():
    sched = [[[1, 2], [5, 6]], [[1, 3]], [[4, 10]]]
    flat = sorted([iv for emp in sched for iv in emp])
    L = Line(0, 11, 150, 1120)
    b = []
    for k, emp in enumerate(sched):
        b.append(text(40, 104 + k * 34, f"employee {k}", "lab"))
        for a, c in emp:
            L.bar(b, 88 + k * 34, a, c, f"[{a},{c}]")
    b.append(f'<rect x="{L.x(3)}" y="80" width="{L.x(4) - L.x(3)}" height="104" fill="{SAGE}" fill-opacity="0.35"/>')
    b.append(text((L.x(3) + L.x(4)) / 2, 206, "free [3,4]", "res", "middle"))
    L.axis(b, 230)
    rows, cur_end, free = [], None, []
    for a, c in flat:
        if cur_end is None:
            cur_end = c
            rows.append([f"[{a},{c}]", "first busy interval", str(cur_end), ""])
        elif a > cur_end:
            free.append([cur_end, a])
            rows.append([f"[{a},{c}]", ("res", f"{a} > {cur_end}: gap [{cur_end},{a}]"), str(c), ("res", f"[{cur_end},{a}]")])
            cur_end = c
        else:
            new = max(cur_end, c)
            rows.append([f"[{a},{c}]", f"{a} <= {cur_end}: busy, extend", str(new), ""])
            cur_end = new
    y = table(b, 280, [(40, "next (sorted by start)", "start"), (240, "test", "start"), (620, "busy until", "start"),
                       (800, "free", "start")], rows, 40)
    y = foot(b, y + 20, ["This is the merge scan with the output flipped: when the next start is past the busy end,",
                         "the space between them is free. Nothing before 1 or after 10 is reported."])
    svg("06-gap-complement.svg", y + 20, "Employee Free Time on [[[1,2],[5,6]],[[1,3]],[[4,10]]]",
        "Merge everyone's busy time; a start beyond the current busy end leaves a gap.", b,
        "Busy until 3, then 4 starts: free [3,4]. Busy until 10 after that.")


# ------------------------------------------------------------ §8 two pointers

def two_lists():
    A = [[0, 2], [5, 10], [13, 23], [24, 25]]
    B = [[1, 5], [8, 12], [15, 24], [25, 26]]
    L = Line(0, 27, 150, 1120)
    b = [text(40, 104, "A", "lab"), text(40, 140, "B", "lab")]
    for a, c in A:
        L.bar(b, 88, a, c, f"[{a},{c}]")
    for a, c in B:
        L.bar(b, 124, a, c, f"[{a},{c}]")
    out = []
    i = j = 0
    rows = []
    while i < len(A) and j < len(B):
        lo, hi = max(A[i][0], B[j][0]), min(A[i][1], B[j][1])
        emit = lo <= hi
        if emit:
            out.append([lo, hi])
        adv = "i" if A[i][1] < B[j][1] else "j"
        rows.append([f"A[{i}] = [{A[i][0]},{A[i][1]}]", f"B[{j}] = [{B[j][0]},{B[j][1]}]",
                     ("res", f"[{lo},{hi}]") if emit else ("sub", "no overlap"),
                     f"{'A' if adv == 'i' else 'B'} ends first: {adv}++"])
        if adv == "i":
            i += 1
        else:
            j += 1
    for lo, hi in out:
        L.bar(b, 160, lo, hi, "", "k", 14)
    b.append(text(40, 172, "both", "lab"))
    L.axis(b, 200, 5)
    y = table(b, 250, [(40, "A pointer", "start"), (240, "B pointer", "start"), (440, "overlap = [max start, min end]", "start"),
                       (760, "advance", "start")], rows, 38)
    y = foot(b, y + 20, ["The interval that ends first cannot overlap anything later in the other list, so it is done.",
                         "Output [[1,2],[5,5],[8,10],[15,23],[24,24],[25,25]]."])
    svg("07-two-cursors.svg", y + 20, "Interval List Intersections",
        "One pointer per list; take the overlap of the two current intervals, then drop the one that ends first.", b,
        "Seven steps produce six overlaps.")


# ------------------------------------------------------------ §9 heap of active intervals per query

def heap_queries():
    iv = sorted([[1, 4], [2, 4], [3, 6], [4, 4]])
    qs = [2, 3, 4, 5]
    L = Line(0, 7, 150, 700)
    b = [text(40, 104, "intervals", "lab")]
    for k, (a, c) in enumerate(iv):
        L.bar(b, 84 + k * 26, a, c if c > a else a + 0.12, f"[{a},{c}]", h=20)
    L.axis(b, 200)
    for q in qs:
        b.append(f'<path d="M{L.x(q)} 226 l-6 10 h12 z" fill="#44403c"/>')
        b.append(text(L.x(q), 254, f"q={q}", "code", "middle"))
    h, k, rows = [], 0, []
    for q in qs:
        pushed = []
        while k < len(iv) and iv[k][0] <= q:
            a, c = iv[k]
            heapq.heappush(h, (c - a + 1, c, a))
            pushed.append(f"[{a},{c}]")
            k += 1
        popped = []
        while h and h[0][1] < q:
            s, c, a = heapq.heappop(h)
            popped.append(f"[{a},{c}]")
        ans = h[0][0] if h else -1
        rows.append([f"q = {q}", ", ".join(pushed) or "none", ", ".join(popped) or "none",
                     ("cells", [(f"{s}:[{a},{c}]", "k" if (s, c, a) == h[0] else "n") for s, c, a in sorted(h)], 92),
                     ("res", str(ans))])
    y = table(b, 300, [(40, "query", "start"), (160, "push (start <= q)", "start"), (360, "pop (end < q)", "start"),
                       (540, "heap by size (root green)", "start"), (1110, "answer", "middle")], rows, 46)
    y = foot(b, y + 20, ["Queries are handled in sorted order, so intervals are pushed once and popped once. A popped interval",
                         "ended before this query and so before every later one. Answers [3, 3, 1, 4]."])
    svg("08-heap-query-sweep.svg", y + 20, "Minimum Interval to Include Each Query",
        "intervals = [[1,4],[2,4],[3,6],[4,4]], queries = [2,3,4,5]; heap entries are size:[start,end].", b,
        "q=2 answer 3; q=3 answer 3; q=4 answer 1 from [4,4]; q=5 answer 4 from [3,6].")


# ------------------------------------------------------------ §10 starts and ends by binary search

def flowers():
    fl = [[1, 6], [3, 7], [9, 12], [4, 13]]
    people = [2, 3, 7, 11]
    starts = sorted(a for a, _ in fl)
    ends = sorted(c for _, c in fl)
    L = Line(0, 14, 150, 1120)
    b = [text(40, 104, "flowers", "lab")]
    for k, (a, c) in enumerate(fl):
        L.bar(b, 84 + k * 26, a, c, f"[{a},{c}]", h=20)
    L.axis(b, 200)
    for t in people:
        b.append(f'<path d="M{L.x(t)} 226 l-6 10 h12 z" fill="#44403c"/>')
        b.append(text(L.x(t), 254, f"t={t}", "code", "middle"))
    rows = []
    for t in people:
        s = bisect_right(starts, t)
        e = bisect_left(ends, t)
        rows.append([f"t = {t}", ("cells", [(str(v), "k" if v <= t else "n") for v in starts], 40), str(s),
                     ("cells", [(str(v), "k" if v < t else "n") for v in ends], 40), str(e), ("res", str(s - e))])
    y = table(b, 300, [(40, "person", "start"), (150, "starts (<= t green)", "start"), (370, "#", "start"),
                       (430, "ends (< t green)", "start"), (650, "#", "start"), (720, "blooming = # starts − # ends", "start")],
              rows, 46)
    y = foot(b, y + 20, ["A flower blooms at t when it has started (start <= t) and has not already ended (end < t is false).",
                         "Both counts are binary searches on sorted arrays. Answers [1, 2, 2, 2]."])
    svg("09-query-binary-search.svg", y + 20, "Number of Flowers in Full Bloom",
        "flowers = [[1,6],[3,7],[9,12],[4,13]], people = [2,3,7,11].", b,
        "At t=7: 3 started, 1 ended, so 2 bloom.")


# ------------------------------------------------------------ §11 end-sorted greedy

def end_greedy():
    iv = sorted([[1, 2], [2, 3], [3, 4], [1, 3]], key=lambda v: v[1])
    L = Line(0, 5, 150, 700)
    b = [text(40, 104, "sorted by end", "lab")]
    last, rows, removed = None, [], 0
    for k, (a, c) in enumerate(iv):
        keep = last is None or a >= last
        L.bar(b, 84 + k * 28, a, c, f"[{a},{c}]", "k" if keep else "e", 22)
        if keep:
            rows.append([f"[{a},{c}]", ("res", f"start {a} >= last end {last}: keep" if last is not None else "first: keep"), str(c)])
            last = c
        else:
            removed += 1
            rows.append([f"[{a},{c}]", f"start {a} < last end {last}: remove", str(last)])
    L.axis(b, 210)
    y = table(b, 260, [(40, "interval", "start"), (200, "test", "start"), (620, "last end", "start")], rows, 40)
    y = foot(b, y + 20, ["Keeping the interval that ends first leaves the most room for the rest: any other choice ends later.",
                         "Removed 1 ([1,3]); three intervals stay."])
    svg("10-end-sorted-selection.svg", y + 20, "Non-overlapping Intervals on [[1,2],[2,3],[3,4],[1,3]]",
        "Sort by end; keep an interval when it starts at or after the last kept end.", b,
        "[1,2], [2,3], [3,4] kept; [1,3] removed.")


# ------------------------------------------------------------ §12 online bookings

def online():
    calls = [(10, 20), (15, 25), (20, 30)]
    L = Line(0, 35, 150, 1120)
    b = []
    booked, rows = [], []
    for k, (s, e) in enumerate(calls):
        idx = bisect_left([x[0] for x in booked], s)
        pred = booked[idx - 1] if idx > 0 else None
        succ = booked[idx] if idx < len(booked) else None
        bad = (pred and pred[1] > s) or (succ and succ[0] < e)
        pt = f"[{pred[0]},{pred[1]}) ends {pred[1]}" if pred else "none"
        st = f"[{succ[0]},{succ[1]}) starts {succ[0]}" if succ else "none"
        if not bad:
            booked.insert(idx, (s, e))
        rows.append([f"book({s}, {e})", pt, st, ("res", "true") if not bad else ("lab", "false: overlaps")])
        y0 = 90 + k * 50
        b.append(text(40, y0 + 16, f"after call {k + 1}", "lab"))
        for a, c in booked:
            L.bar(b, y0, a, c, f"[{a},{c})", "k" if (a, c) == (s, e) and not bad else "n", 22)
        if bad:
            L.bar(b, y0 + 25, s, e, "", "e", 6)
            b.append(text(L.x(e) + 8, y0 + 32, f"[{s},{e}) rejected", "sub"))
    L.axis(b, 250, 5)
    y = table(b, 300, [(40, "call", "start"), (200, "predecessor", "start"), (460, "successor", "start"), (720, "result", "start")],
              rows, 40)
    y = foot(b, y + 20, ["Bookings stay sorted and disjoint, so a new one can only collide with the booking just before its",
                         "start or the one just after. [15,25) fails because the predecessor [10,20) ends at 20 > 15."])
    svg("11-online-neighbors.svg", y + 20, "My Calendar I: book(10,20), book(15,25), book(20,30)",
        "Find where the new start would go; check only the two neighbours.", b,
        "true, false, true.")


# ------------------------------------------------------------ §13 weighted DP

def weighted():
    jobs = sorted(zip([1, 2, 3, 3], [3, 4, 5, 6], [50, 10, 40, 70]), key=lambda j: j[1])
    ends = [e for _, e, _ in jobs]
    L = Line(0, 7, 150, 700)
    b = [text(40, 104, "jobs by end", "lab")]
    for k, (s, e, p) in enumerate(jobs):
        L.bar(b, 84 + k * 28, s, e, f"[{s},{e}] ${p}", "n", 22)
    L.axis(b, 210)
    dp = [0]
    rows = []
    for i, (s, e, p) in enumerate(jobs):
        c = bisect_right(ends, s, 0, i)
        take, skip = dp[c] + p, dp[i]
        dp.append(max(take, skip))
        rows.append([f"[{s},{e}] ${p}", f"{c} job{'' if c == 1 else 's'} end <= {s}", f"dp[{c}] + {p} = {take}", f"dp[{i}] = {skip}",
                     ("res", f"dp[{i + 1}] = {dp[-1]}")])
    y = table(b, 260, [(40, "job", "start"), (200, "compatible prefix", "start"), (420, "take", "start"),
                       (620, "skip", "start"), (800, "best", "start")], rows, 40)
    y = foot(b, y + 20, ["dp[i] is the best profit using the first i jobs by end time. Taking job i adds its profit to the best",
                         "over the jobs that end by its start; skipping keeps dp[i]. Answer 120: [1,3] and [3,6]."])
    svg("12-weighted-dp.svg", y + 20, "Maximum Profit in Job Scheduling",
        "startTime = [1,2,3,3], endTime = [3,4,5,6], profit = [50,10,40,70].", b,
        "dp grows 50, 50, 90, 120.")


# ------------------------------------------------------------ §14 rectangle union by slabs

def rect_area():
    rects = [[0, 0, 2, 2], [1, 0, 2, 3], [1, 0, 3, 1]]
    b = []
    ox, oy, u = 120, 380, 80
    for gx in range(4):
        b.append(f'<line x1="{ox + gx * u}" y1="{oy}" x2="{ox + gx * u}" y2="{oy - 3 * u - 20}" stroke="#d6d3d1" stroke-dasharray="4 4"/>')
        b.append(text(ox + gx * u, oy + 20, str(gx), "idx"))
    for gy in range(4):
        b.append(text(ox - 14, oy - gy * u + 4, str(gy), "idx"))
    b.append(f'<line x1="{ox}" y1="{oy}" x2="{ox + 3 * u + 20}" y2="{oy}" stroke="#a8a29e" stroke-width="1.5"/>')
    b.append(f'<line x1="{ox}" y1="{oy}" x2="{ox}" y2="{oy - 3 * u - 20}" stroke="#a8a29e" stroke-width="1.5"/>')
    for k, (x1, y1, x2, y2) in enumerate(rects):
        b.append(f'<rect x="{ox + x1 * u}" y="{oy - y2 * u}" width="{(x2 - x1) * u}" height="{(y2 - y1) * u}" '
                 f'fill="{SAGE}" fill-opacity="0.25" stroke="{SAGE_D}" stroke-width="1.5"/>')
    b.append(text(ox + 0.5 * u, oy - 1.5 * u, "R0", "lab", "middle"))
    b.append(text(ox + 1.5 * u, oy - 2.5 * u, "R1", "lab", "middle"))
    b.append(text(ox + 2.5 * u, oy - 0.5 * u, "R2", "lab", "middle"))
    xs = sorted({r[0] for r in rects} | {r[2] for r in rects})
    rows, total = [], 0
    for a, c in zip(xs, xs[1:]):
        act = [r for r in rects if r[0] <= a and r[2] >= c]
        ys = sorted((r[1], r[3]) for r in act)
        cov, cur = 0, None
        merged = []
        for y1, y2 in ys:
            if merged and y1 <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], y2)
            else:
                merged.append([y1, y2])
        cov = sum(y2 - y1 for y1, y2 in merged)
        total += cov * (c - a)
        names = ", ".join(f"R{rects.index(r)} y[{r[1]},{r[3]}]" for r in act)
        rows.append([f"x {a} → {c}", names, f"{cov}", f"{cov} × {c - a} = {cov * (c - a)}", ("res", str(total))])
    y = table(b, 100, [(480, "slab", "start"), (580, "active y-intervals", "start"), (880, "covered y", "start"),
                       (980, "area", "start"), (1110, "total", "middle")], rows, 44)
    foot(b, 430, ["Between two neighbouring x edges the set of active rectangles is fixed, so the slab's covered height is fixed.",
                  "Covered height is a 1D merge of the active y-intervals (section 2). Union area 6."])
    svg("14-sweep-measure-y.svg", 470, "Rectangle Area II on [[0,0,2,2],[1,0,2,3],[1,0,3,1]]",
        "Sweep x; in each slab, area = covered y-length × slab width.", b,
        "Slabs 0-1, 1-2, 2-3 cover heights 2, 3, 1: area 2 + 3 + 1 = 6.")


if __name__ == "__main__":
    for f in (sweep_count, ties, covered_blocks, last_block, insert_zones, peak, diff_array, gaps, two_lists,
              heap_queries, flowers, end_greedy, online, weighted, rect_area):
        f()
    print("wrote 15 figures")
