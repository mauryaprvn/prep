#!/usr/bin/env python3
"""Draw the step-trace figures for markdown/dsa/binary-search.md.

Same style as scripts/hashing-figures.py: one row per probe, the search space
with lo, mid and hi marked, the question asked at mid, and the move it causes.
Sage marks indexes known to be true; dashed cells are already discarded.

    python3 scripts/binary-search-figures.py
"""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("hf", ROOT / "scripts/hashing-figures.py")
hf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hf)
hf.OUT = ROOT / "markdown/dsa/assets/binary-search"
cell, text, arrow, svg, big = hf.cell, hf.text, hf.arrow, hf.svg, hf.big

AX, AP, AW = 40, 62, 54


def heavy(c):
    c = c.replace('stroke-width="1.5"', 'stroke-width="3" stroke="#44403c"', 1)
    for s in ("#a8a29e", "#506b56"):
        c = c.replace(f'stroke="{s}" stroke-width="3"', 'stroke-width="3"')
    return c


def pointers(b, y, marks):
    """marks: {index: label}; draws a triangle and label under each index."""
    for i, lab in marks.items():
        x = AX + i * AP + AW / 2
        b.append(f'<path d="M{x} {y} l-7 12 h14 z" fill="#44403c"/>')
        b.append(text(x, y + 28, lab, "code", "middle"))


def search_rows(arr, pred, start_hi, title, sub, name, ask, desc, foot, pred_label="P", top_note=None,
                closed=False):
    """Template 1 (lo < hi, hi exclusive) or a closed [lo, hi] lo < hi variant when closed=True."""
    n = len(arr)
    P = [pred(i) for i in range(n)]
    b = [text(AX + n * AP / 2, 104, "search space; sage = P true", "col"),
         text(AX + n * AP + 230, 104, "question at mid", "col"), text(1040, 104, "move", "col")]
    lo, hi = 0, start_hi
    r = 0
    y0 = 144
    pitch = 120
    while True:
        y = y0 + r * pitch
        done = lo >= hi
        for i, v in enumerate(arr):
            alive = lo <= i < (hi + 1 if closed else hi) or (done and i == lo)
            k = ("k" if P[i] else "n") if alive else "e"
            c = cell(AX + i * AP, y, AW, 44, str(v), k)
            b.append(c)
            b.append(text(AX + i * AP + AW / 2, y - 6, str(i), "idx"))
        if done:
            b.append(heavy(cell(AX + lo * AP, y, AW, 44, str(arr[lo]), "k")))
            pointers(b, y + 50, {lo: "lo = hi"})
            b.append(text(AX + n * AP + 230, y + 28, foot, "res", "middle"))
            break
        mid = lo + (hi - lo) // 2
        b[-2 * n + 2 * mid] = heavy(b[-2 * n + 2 * mid])
        marks = {lo: "lo", mid: "mid"}
        if hi < n:
            marks[hi] = "hi" if hi not in marks else marks[hi] + ", hi"
        if lo == mid:
            marks[lo] = "lo, mid"
        pointers(b, y + 50, marks)
        if hi >= n:
            b.append(text(AX + n * AP + 4, y + 28, f"hi = {hi}", "sub"))
        q, ans = ask(mid)
        b.append(big(AX + n * AP + 110, y, 240, 44, q, "n", 16))
        b.append(text(AX + n * AP + 230, y + 66, "yes" if ans else "no", "res" if ans else "lab", "middle"))
        if ans:
            hi = mid
            mv = f"hi = mid = {mid}"
        else:
            lo = mid + 1
            mv = f"lo = mid + 1 = {lo}"
        b.append(text(1040, y + 28, mv, "code", "middle"))
        r += 1
    h = y0 + (r + 1) * pitch
    for k, line in enumerate(top_note or []):
        b.append(text(40, h + k * 24, line, "note"))
    h += 24 * len(top_note or []) + 10
    svg(name, h, title, sub, b, desc)


def predicate_boundary():
    A = [1, 3, 5, 7, 9, 11, 13]
    t = 9
    search_rows(A, lambda i: A[i] >= t, len(A), "First index with A[i] >= 9 in [1, 3, 5, 7, 9, 11, 13]",
                "P(i) = A[i] >= 9 is false, false, ..., then true to the end. Each probe drops the half that cannot hold the first true.",
                "predicate-boundary.svg", lambda m: (f"A[{m}] = {A[m]} >= 9?", A[m] >= t),
                "Template 1 on a sorted array: probes at 3, 5, 4 and stops at index 4.", "first true: index 4",
                top_note=["A false mid means everything at or left of it is false: lo = mid + 1. A true mid might be the first true,",
                          "so it stays in the range: hi = mid. When lo meets hi, that index is the first true."])


def rotated():
    A = [4, 5, 6, 7, 0, 1, 2]
    n = len(A)
    # rebuild with the real comparison against the current hi
    b = [text(AX + n * AP / 2, 104, "lo..hi; sage = low run", "col"), text(AX + n * AP + 230, 104, "question at mid", "col"),
         text(1040, 104, "move", "col")]
    lo, hi, r = 0, n - 1, 0
    while True:
        y = 144 + r * 120
        for i, v in enumerate(A):
            k = ("k" if v <= A[-1] else "n") if lo <= i <= hi else "e"
            b.append(cell(AX + i * AP, y, AW, 44, str(v), k))
            b.append(text(AX + i * AP + AW / 2, y - 6, str(i), "idx"))
        if lo >= hi:
            b.append(heavy(cell(AX + lo * AP, y, AW, 44, str(A[lo]), "k")))
            pointers(b, y + 50, {lo: "lo = hi"})
            b.append(text(AX + n * AP + 230, y + 28, f"minimum {A[lo]} at index {lo}", "res", "middle"))
            break
        mid = (lo + hi) // 2
        b.append(heavy(cell(AX + mid * AP, y, AW, 44, str(A[mid]), "k" if A[mid] <= A[-1] else "n")))
        marks = {lo: "lo", hi: "hi", mid: "mid"}
        if mid == lo:
            marks[lo] = "lo, mid"
        pointers(b, y + 50, marks)
        bigger = A[mid] > A[hi]
        b.append(big(AX + n * AP + 110, y, 240, 44, f"A[mid] {A[mid]} > A[hi] {A[hi]}?", "n", 16))
        b.append(text(AX + n * AP + 230, y + 66, "yes: mid is in the high run" if bigger else "no: mid is in the low run",
                      "lab", "middle"))
        if bigger:
            lo = mid + 1
            mv = f"lo = mid + 1 = {lo}"
        else:
            hi = mid
            mv = f"hi = mid = {mid}"
        b.append(text(1040, y + 28, mv, "code", "middle"))
        r += 1
    h = 144 + (r + 1) * 120
    b.append(text(40, h, "Every high-run value is bigger than every low-run value, including A[hi]. So A[mid] > A[hi] puts mid in the", "note"))
    b.append(text(40, h + 24, "high run and the minimum to its right; otherwise the minimum is at mid or to its left.", "note"))
    svg("rotated-array.svg", h + 50, "Find Minimum in Rotated Sorted Array on [4, 5, 6, 7, 0, 1, 2]",
        "Two sorted runs with one drop. Compare A[mid] with A[hi] to learn which run mid is in.", b,
        "Probes at 3, 5, 4. 7 > 2 moves lo to 4; 1 <= 2 and 0 <= 1 move hi down to 4. Minimum 0 at index 4.")


def mountain():
    A = [1, 3, 5, 4, 2]
    n = len(A)
    b = [text(AX + n * AP / 2, 104, "lo..hi; sage = P true (falling)", "col"),
         text(AX + n * AP + 230, 104, "question at mid", "col"), text(1040, 104, "move", "col")]
    P = [i < n - 1 and A[i] > A[i + 1] or i == n - 1 for i in range(n)]
    lo, hi, r = 0, n - 1, 0
    while True:
        y = 144 + r * 120
        for i, v in enumerate(A):
            k = ("k" if P[i] else "n") if lo <= i <= hi else "e"
            b.append(cell(AX + i * AP, y, AW, 44, str(v), k))
            b.append(text(AX + i * AP + AW / 2, y - 6, str(i), "idx"))
        if lo >= hi:
            b.append(heavy(cell(AX + lo * AP, y, AW, 44, str(A[lo]), "k")))
            pointers(b, y + 50, {lo: "lo = hi"})
            b.append(text(AX + n * AP + 230, y + 28, f"peak {A[lo]} at index {lo}", "res", "middle"))
            break
        mid = (lo + hi) // 2
        b.append(heavy(cell(AX + mid * AP, y, AW, 44, str(A[mid]), "k" if P[mid] else "n")))
        marks = {lo: "lo", hi: "hi", mid: "mid"}
        pointers(b, y + 50, marks)
        fall = A[mid] > A[mid + 1]
        b.append(big(AX + n * AP + 110, y, 240, 44, f"A[mid] {A[mid]} > A[mid+1] {A[mid + 1]}?", "n", 16))
        b.append(text(AX + n * AP + 230, y + 66, "yes: past the top" if fall else "no: still climbing", "lab", "middle"))
        if fall:
            hi = mid
            mv = f"hi = mid = {mid}"
        else:
            lo = mid + 1
            mv = f"lo = mid + 1 = {lo}"
        b.append(text(1040, y + 28, mv, "code", "middle"))
        r += 1
    h = 144 + (r + 1) * 120
    b.append(text(40, h, "No target: mid compares with its right neighbour. Still climbing means the peak is to the right;", "note"))
    b.append(text(40, h + 24, "falling means the peak is at mid or to its left.", "note"))
    svg("mountain-peak.svg", h + 50, "Peak Index in a Mountain Array on [1, 3, 5, 4, 2]",
        "P(i) = A[i] > A[i+1]: false while climbing, true from the peak on.", b,
        "Probe 2: 5 > 4, hi = 2. Probe 1: 3 > 5 is false, lo = 2. Peak at index 2.")


def lower_upper():
    A = [5, 7, 7, 8, 8, 10]
    n = len(A)
    b = []
    rows = [("A[i] >= 8", [v >= 8 for v in A], 3, "lower bound = 3: first 8"),
            ("A[i] > 8", [v > 8 for v in A], 5, "upper bound = 5: last 8 is at 5 − 1 = 4")]
    for i, v in enumerate(A):
        b.append(cell(AX + 120 + i * AP, 124, AW, 44, str(v)))
        b.append(text(AX + 120 + i * AP + AW / 2, 118, str(i), "idx"))
    b.append(text(AX, 152, "nums", "lab"))
    for r, (lab, P, first, res) in enumerate(rows):
        y = 210 + r * 110
        b.append(text(AX, y + 28, lab, "code"))
        for i, p in enumerate(P):
            c = cell(AX + 120 + i * AP, y, AW, 44, "T" if p else "F", "k" if p else "n")
            if i == first:
                c = heavy(c)
            b.append(c)
        x = AX + 120 + first * AP + AW / 2
        b.append(f'<path d="M{x} {y + 50} l-7 12 h14 z" fill="#44403c"/>')
        b.append(text(AX + 120 + n * AP + 30, y + 28, res, "res"))
    b.append(text(40, 450, "Both are the same first-true search with a different predicate. The 8s fill indexes 3 to 4, so the answer is [3, 4],", "note"))
    b.append(text(40, 474, "and upper − lower = 2 is how many 8s there are.", "note"))
    svg("lower-upper-bound.svg", 500, "First and Last Position of 8 in [5, 7, 7, 8, 8, 10]",
        "Two predicates over the same array; each one's first true is a boundary of the run of 8s.", b,
        "A[i] >= 8 first turns true at 3; A[i] > 8 first turns true at 5. Answer [3, 4].")


def answer_space():
    W, days = [1, 2, 3], 2

    def need(cap):
        d, cur, parts, part = 1, 0, [], []
        for w in W:
            if cur + w > cap:
                d += 1
                parts.append(part)
                part, cur = [], 0
            cur += w
            part.append(w)
        parts.append(part)
        return d, " | ".join("+".join(map(str, p)) for p in parts)

    caps = [1, 2, 3, 4, 5, 6]
    b = [text(250, 104, "capacity; sage = ships in 2 days", "col"), text(650, 104, "feasible(cap): fill days in order", "col"),
         text(1040, 104, "move", "col")]
    lo, hi, r = 3, 6, 0
    x0 = 60
    while True:
        y = 144 + r * 120
        for j, c in enumerate(caps):
            ok = need(c)[0] <= days
            k = ("k" if ok else "n") if lo <= c <= hi else "e"
            b.append(cell(x0 + j * AP, y, AW, 44, str(c), k))
        if lo >= hi:
            b.append(heavy(cell(x0 + caps.index(lo) * AP, y, AW, 44, str(lo), "k")))
            xp = x0 + caps.index(lo) * AP + AW / 2
            b.append(f'<path d="M{xp} {y + 50} l-7 12 h14 z" fill="#44403c"/>')
            b.append(text(xp, y + 78, "lo = hi", "code", "middle"))
            b.append(text(650, y + 28, "smallest capacity = 3", "res", "middle"))
            break
        mid = (lo + hi) // 2
        j = caps.index(mid)
        b.append(heavy(cell(x0 + j * AP, y, AW, 44, str(mid), "k" if need(mid)[0] <= days else "n")))
        for c, lab in ((lo, "lo"), (mid, "mid"), (hi, "hi")):
            xp = x0 + caps.index(c) * AP + AW / 2
            b.append(f'<path d="M{xp} {y + 50} l-7 12 h14 z" fill="#44403c"/>')
            b.append(text(xp, y + 78, lab if not (c == lo == mid) else "lo, mid", "code", "middle"))
        d, split = need(mid)
        b.append(big(530, y, 240, 44, f"cap {mid}: {split}", "n", 16))
        b.append(text(650, y + 66, f"{d} days: {'yes' if d <= days else 'no'}", "lab", "middle"))
        if d <= days:
            hi = mid
            mv = f"hi = mid = {mid}"
        else:
            lo = mid + 1
            mv = f"lo = mid + 1 = {lo}"
        b.append(text(1040, y + 28, mv, "code", "middle"))
        r += 1
    h = 144 + (r + 1) * 120
    b.append(text(40, h, "lo starts at max(weights) = 3 because a package cannot be split; hi starts at sum(weights) = 6, one day for all.", "note"))
    b.append(text(40, h + 24, "Capacities 1 and 2 are outside the range: cap 2 needs 3 days (1 | 2 | 3). A bigger ship never needs more days.", "note"))
    svg("answer-space-feasibility.svg", h + 50, "Capacity To Ship Packages on weights = [1, 2, 3], days = 2",
        "Search the capacity, not the array: feasible(cap) is false, then true from the answer on.", b,
        "Range 3..6. Probe 4: 1+2 | 3 is 2 days, hi = 4. Probe 3: 1+2 | 3 is 2 days, hi = 3. Answer 3.")


def search_spaces():
    b = []
    rows = [("index space", "nums = [2, 5, 8, 8, 9], first i with nums[i] >= 8", [2, 5, 8, 8, 9],
             [v >= 8 for v in [2, 5, 8, 8, 9]], "probe nums[mid]", "first true: index 2"),
            ("value range", "Find the Duplicate in [1, 3, 4, 2, 2]: first v with count(<= v) > v", [1, 2, 3, 4],
             [sum(x <= v for x in [1, 3, 4, 2, 2]) > v for v in [1, 2, 3, 4]], "probe count(<= mid)", "first true: value 2"),
            ("answer domain", "Ship [1, 2, 3] in 2 days: first capacity that works", [1, 2, 3, 4, 5, 6],
             [c >= 3 for c in [1, 2, 3, 4, 5, 6]], "probe feasible(mid)", "first true: capacity 3")]
    for r, (name, desc, vals, P, probe, res) in enumerate(rows):
        y = 110 + r * 130
        b.append(text(40, y, name, "h").replace('class="h"', 'class="h" style="font-size:15px"'))
        b.append(text(40, y + 22, desc, "sub"))
        for i, (v, p) in enumerate(zip(vals, P)):
            c = cell(40 + i * AP, y + 38, AW, 44, str(v), "k" if p else "n")
            if p and not (i and P[i - 1]):
                c = heavy(c)
            b.append(c)
        b.append(text(40 + 6 * AP + 30, y + 58, probe, "code"))
        b.append(text(40 + 6 * AP + 30, y + 80, res, "res"))
    b.append(text(40, 510, "All three are the same F F T T shape over a different space. Only the index space reads the array at mid;", "note"))
    b.append(text(40, 534, "the other two run a check over the whole input for each candidate value.", "note"))
    svg("search-space-types.svg", 560, "Three search spaces, one first-true search",
        "Sage cells are where the probe answers true; the heavy cell is the first true.", b,
        "Index space on a sorted array, a value range for Find the Duplicate, and capacities for Ship Packages.")


def staircase():
    M = [[1, 4, 7], [2, 5, 8], [3, 6, 9]]
    t = 6
    steps, r, c = [], 0, 2
    dead = set()
    while True:
        v = M[r][c]
        if v == t:
            steps.append((r, c, set(dead), f"{v} = 6: found", None))
            break
        if v > t:
            steps.append((r, c, set(dead), f"{v} > 6: drop column {c}", "col"))
            dead |= {(i, c) for i in range(3)}
            c -= 1
        else:
            steps.append((r, c, set(dead), f"{v} < 6: drop row {r}", "row"))
            dead |= {(r, j) for j in range(3)}
            r += 1
    b = []
    cw, cp = 48, 54
    for s, (r, c, dd, lab, _) in enumerate(steps):
        x0 = 40 + s * 285
        b.append(text(x0, 104, f"step {s + 1}", "lab"))
        for i in range(3):
            for j in range(3):
                k = "e" if (i, j) in dd else ("k" if (i, j) == (r, c) and M[i][j] == t else "n")
                cl = cell(x0 + j * cp, 120 + i * cp, cw, cw, str(M[i][j]), k)
                if (i, j) == (r, c):
                    cl = heavy(cl)
                b.append(cl)
        b.append(text(x0, 310, lab, "res" if "found" in lab else "lab"))
    b.append(text(40, 360, "The top-right cell of the remaining matrix is the largest in its row and the smallest in its column.", "note"))
    b.append(text(40, 384, "Too big: everything below it is bigger too, so its column goes. Too small: everything left of it is smaller, so its row goes.", "note"))
    svg("matrix-staircase.svg", 410, "Search a 2D Matrix II for 6 in [[1,4,7],[2,5,8],[3,6,9]]",
        "Start at the top-right; each comparison drops a whole row or column (dashed).", b,
        "7 > 6 drops column 2; 4 < 6 drops row 0; 5 < 6 drops row 1; 6 is found at row 2, column 1.")


if __name__ == "__main__":
    predicate_boundary()
    search_spaces()
    lower_upper()
    rotated()
    mountain()
    answer_space()
    staircase()
    print("wrote 7 figures")
