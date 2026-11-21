#!/usr/bin/env python3
"""Draw the figures for markdown/dsa/monotonic-stack-queue-recreated.md.

Same style as scripts/hashing-figures.py: one row per step, the array with the
current index marked, the stack (bottom left, top right) after the step, what
the step did, and the answers so far. Sage marks what the step settled.

    python3 scripts/msq-figures.py
"""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("hf", ROOT / "scripts/hashing-figures.py")
hf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hf)
hf.OUT = ROOT / "markdown/dsa/assets/monotonic-stack-queue-recreated"
cell, text, arrow, svg, big = hf.cell, hf.text, hf.arrow, hf.svg, hf.big

SAGE, SAGE_D = "#6f8c75", "#506b56"


def heavy(c):
    c = c.replace('stroke-width="1.5"', 'stroke-width="3" stroke="#44403c"', 1)
    for s in ("#a8a29e", "#506b56", "#9a4d30"):
        c = c.replace(f'stroke="{s}" stroke-width="3"', 'stroke-width="3"')
    return c


def rule(y):
    return f'<line x1="40" y1="{y}" x2="1160" y2="{y}" stroke="#d6d3d1" stroke-width="1"/>'


# ---------------------------------------------------------------- trace engine

AX, AP, AW = 40, 52, 46          # array: left, pitch, cell width
SX, SP, SW = 500, 62, 56         # stack: left, pitch, cell width
EX = 770                         # event text left
RX, RW = 1000, 170               # answers: left, total width


def trace(name, title, sub, arr, rows, heads, desc, right_label=None, foot=(), pitch=82, top=124,
          arr_label=None, rx=RX, rw=RW, top_label="◂ top", ex=EX):
    """rows: dicts with
         i      current index into arr (heavy border), or None
         kinds  per-cell kind list for the array ('n', 'k', 'e', ...)
         stack  list of (text, sublabel, kind), bottom first
         event  list of (text, cls) lines
         right  list of (text, kind) answer cells, or None
         label  optional row label left of the array (e.g. 'i = 3')
    """
    b = [text(AX + len(arr) * AP / 2, 104, arr_label or heads[0], "col"),
         text(SX + 120, 104, heads[1], "col"), text(ex + 100, 104, heads[2], "col")]
    if right_label:
        b.append(text(rx + rw / 2, 104, right_label, "col"))
    for r, row in enumerate(rows):
        y = top + r * pitch
        for j, v in enumerate(arr):
            c = cell(AX + j * AP, y, AW, 44, str(v), row["kinds"][j])
            if j == row.get("i"):
                c = heavy(c)
            b.append(c)
            b.append(text(AX + j * AP + AW / 2, y + 60, str(j), "idx"))
        st = row["stack"]
        if not st:
            b.append(text(SX, y + 27, "empty", "sub"))
        for n, (t, s, k) in enumerate(st):
            b.append(cell(SX + n * SP, y, SW, 44, t, k))
            b.append(text(SX + n * SP + SW / 2, y + 60, s, "idx"))
        if st:
            b.append(text(SX + len(st) * SP - 2, y + 27, top_label, "sub"))
        for n, (t, cls) in enumerate(row["event"]):
            b.append(text(ex, y + 18 + n * 20, t, cls))
        if row.get("right"):
            cells = row["right"]
            p = rw / len(cells)
            for n, (t, k) in enumerate(cells):
                b.append(cell(rx + n * p, y, p - 4, 44, t, k))
    h = top + len(rows) * pitch + 10
    for n, line in enumerate(foot):
        b.append(text(40, h + 14 + n * 24, line, "note"))
    h += 24 * len(foot) + 30
    svg(name, h, title, sub, b, desc)


def kinds_upto(n, i, order=1, extra=None):
    out = []
    for j in range(n):
        seen = j <= i if order == 1 else j >= i
        out.append("n" if seen else "e")
    for j, k in (extra or {}).items():
        out[j] = k
    return out


# ---------------------------------------------------------------- 01 engine

def engine():
    b = [text(150, 104, "stack before", "col"), text(430, 104, "arrives", "col"),
         text(700, 104, "pops: these found their answer", "col"), text(1010, 104, "stack after", "col")]
    y = 130
    for n, v in enumerate([7, 4, 2]):
        b.append(cell(60 + n * 62, y, 56, 50, str(v)))
    b.append(text(60 + 3 * 62, y + 30, "◂ top", "sub"))
    b.append(arrow(300, y + 25, 390, y + 25))
    b.append(heavy(big(400, y, 60, 50, "5", "n")))
    b.append(arrow(470, y + 25, 560, y + 25))
    for n, v in enumerate([2, 4]):
        b.append(cell(600 + n * 120, y, 56, 50, str(v), "k"))
        b.append(text(628 + n * 120, y + 72, "answer 5", "res", "middle"))
    b.append(cell(960, y, 56, 50, "7"))
    b.append(heavy(cell(1022, y, 56, 50, "5")))
    b.append(text(1084, y + 30, "◂ top", "sub"))
    b.append(text(40, 230, "5 is bigger than 2 and 4, which were waiting for a bigger value: pop them and record 5 as their answer.", "note"))
    b.append(text(40, 254, "5 is smaller than 7, so 7 keeps waiting and 5 goes on top of it. The stack stays decreasing.", "note"))
    svg("msq-01-engine.svg", 280, "A new value pops the waiting values it beats",
        "The stack holds values still waiting for a bigger value to their right.", b,
        "Stack 7, 4, 2. Value 5 arrives, pops 2 and 4 and becomes their answer, then sits on 7.")


# ---------------------------------------------------------------- 02 / 03 / 04 next and previous greater

NG = [2, 1, 2, 4, 3]


def next_greater(name, a, title, sub):
    n = len(a)
    ans = [None] * n
    st, rows = [], []
    for i in range(n):
        popped = []
        while st and a[st[-1]] < a[i]:
            j = st.pop()
            ans[j] = a[i]
            popped.append(j)
        st.append(i)
        ev = [(f"pop {j} ({a[j]}): next greater is {a[i]}", "res") for j in popped] or [("nothing smaller on top", "sub")]
        ev.append((f"push {i} ({a[i]})", "sub"))
        rows.append(dict(i=i, kinds=kinds_upto(n, i, extra={j: "k" for j in popped}),
                         stack=[(str(a[j]), f"i{j}", "n") for j in st], event=ev,
                         right=[("" if v is None else str(v), "k" if k in popped else ("n" if v is not None else "e"))
                                for k, v in enumerate(ans)]))
    rows[-1]["event"].append(("left on the stack: -1", "sub"))
    trace(name, title, sub, a, rows, ["a, scan left to right", "stack after (values)", "what this step did"],
          "Each pop writes the popped index's next greater value.", right_label="next greater",
          foot=["A value is answered the moment a bigger value arrives: that value is to its right and is the first bigger one,",
                "because anything between them was smaller and was already popped. Values left on the stack get -1."])


def prev_greater():
    a = NG
    n = len(a)
    ans = [None] * n
    st, rows = [], []
    for i in range(n):
        popped = []
        while st and a[st[-1]] <= a[i]:
            popped.append(st.pop())
        ans[i] = a[st[-1]] if st else -1
        ev = [(f"pop {', '.join(map(str, popped))}: not bigger than {a[i]}", "sub")] if popped else []
        ev.append((f"top {a[st[-1]]} survives: previous greater" if st else "stack empty: -1", "res"))
        st.append(i)
        rows.append(dict(i=i, kinds=kinds_upto(n, i, extra={st[-2]: "k"} if len(st) > 1 else None),
                         stack=[(str(a[j]), f"i{j}", "n") for j in st], event=ev,
                         right=[("" if v is None else str(v), "k" if k == i else ("n" if v is not None else "e"))
                                for k, v in enumerate(ans)]))
    trace("msq-03-prev.svg", "Previous greater on [2, 1, 2, 4, 3]",
          "Pop what is not bigger; the value left on top is the current index's previous greater.", a, rows,
          ["a, scan left to right", "stack after (values)", "what this step did"],
          "Each index reads its answer from the top after popping.", right_label="previous greater",
          foot=["Popped values are thrown away, not answered: they are not bigger than the current value, so they can",
                "never be a later index's previous greater either. The answer is written for the current index."])


def mirror():
    a = NG
    n = len(a)
    ans = [None] * n
    st, rows = [], []
    for i in range(n - 1, -1, -1):
        popped = []
        while st and a[st[-1]] < a[i]:
            j = st.pop()
            ans[j] = a[i]
            popped.append(j)
        st.append(i)
        ev = [(f"pop {j} ({a[j]}): previous greater is {a[i]}", "res") for j in popped] or [("nothing smaller on top", "sub")]
        rows.append(dict(i=i, kinds=kinds_upto(n, i, order=-1, extra={j: "k" for j in popped}),
                         stack=[(str(a[j]), f"i{j}", "n") for j in st], event=ev,
                         right=[("" if v is None else str(v), "k" if k in popped else ("n" if v is not None else "e"))
                                for k, v in enumerate(ans)]))
    trace("msq-04-mirror.svg", "Variation 1's loop walked right to left on [2, 1, 2, 4, 3]",
          "Walking the other way, the popping value sits to the left, so each pop writes a previous greater.", a, rows,
          ["a, scan right to left", "stack after (values)", "what this step did"],
          "Right-to-left scan where each pop writes previous greater.", right_label="previous greater",
          foot=["The answers match the previous-greater trace: the same values, found by popping instead of by",
                "reading the survivor. Values left on the stack get -1."])


# ---------------------------------------------------------------- 05 circular

def circular():
    a = [1, 2, 1]
    n = len(a)
    ans = [-1] * n
    written = [False] * n
    st, rows = [], []
    disp = a + a
    for i in range(2 * n):
        idx = i % n
        popped = []
        while st and a[st[-1]] < a[idx]:
            j = st.pop()
            ans[j] = a[idx]
            written[j] = True
            popped.append(j)
        if i < n:
            st.append(idx)
        ev = [(f"pop {j} ({a[j]}): next greater {a[idx]}", "res") for j in popped]
        ev.append((f"push {idx}" if i < n else "second lap: no push", "sub"))
        kinds = ["n" if (j <= i) else "e" for j in range(2 * n)]
        rows.append(dict(i=i, kinds=kinds, stack=[(str(a[j]), f"i{j}", "n") for j in st], event=ev,
                         right=[(str(ans[k]) if written[k] else "", "k" if k in popped else ("n" if written[k] else "e"))
                                for k in range(n)]))
    trace("msq-05-circular.svg", "Next greater in the circular array [1, 2, 1]",
          "Walk the array twice; the second lap only pops, so index 2 can find the 2 after wrapping.", disp, rows,
          ["a written twice", "stack after (values)", "what this step did"],
          "Index 2 is resolved on the second lap by the 2 at position 1.", right_label="next greater",
          foot=["Positions 3 to 5 are the same cells again (i % 3). Index 1 is never popped: nothing is bigger than 2, so it keeps -1."],
          arr_label="a written twice: positions 0..5")


# ---------------------------------------------------------------- histogram

H = [2, 1, 5, 6, 2, 3]


def bars(b, h, x0, base, unit, pitch, kinds=None, labels=True):
    for i, v in enumerate(h):
        k = (kinds or {}).get(i, "n")
        fill, stroke = {"n": ("#ffffff", "#a8a29e"), "k": (SAGE, SAGE_D), "w": ("#ffffff", "#44403c")}[k]
        b.append(f'<rect x="{x0 + i * pitch}" y="{base - v * unit}" width="{pitch - 10}" height="{v * unit}" '
                 f'fill="{fill}" stroke="{stroke}" stroke-width="{3 if k == "w" else 1.5}"/>')
        if labels:
            b.append(text(x0 + i * pitch + (pitch - 10) / 2, base + 22, f"h = {v}", "code", "middle"))
            b.append(text(x0 + i * pitch + (pitch - 10) / 2, base + 42, f"i{i}", "idx"))


def histogram():
    b = []
    x0, base, unit, pitch = 200, 400, 42, 90
    bars(b, H, x0, base, unit, pitch, {1: "w", 4: "w"})
    # the rectangle of height 5 over indexes 2..3
    b.append(f'<rect x="{x0 + 2 * pitch}" y="{base - 5 * unit}" width="{2 * pitch - 10}" height="{5 * unit}" '
             f'fill="{SAGE}" fill-opacity="0.45" stroke="{SAGE_D}" stroke-width="2.5"/>')
    b.append(text(x0 + 3 * pitch - 5, base - 2.5 * unit, "5 × 2 = 10", "res", "middle"))
    b.append(text(x0 + pitch + 40, base + 70, "left wall", "res", "middle"))
    b.append(text(x0 + 4 * pitch + 40, base + 70, "right wall", "res", "middle"))
    b.append(text(760, 150, "When the 2 at index 4 arrives, it pops 6, then 5.", "note"))
    b.append(text(760, 174, "For the popped 5:", "note"))
    b.append(text(760, 198, "  the 2 arriving is the first lower bar to its right,", "note"))
    b.append(text(760, 222, "  the 1 left on top is the first lower bar to its left,", "note"))
    b.append(text(760, 246, "  so height 5 spans index 2 to 3: width 4 − 1 − 1 = 2.", "note"))
    svg("msq-11-histogram.svg", 500, "Largest Rectangle in Histogram on [2, 1, 5, 6, 2, 3]",
        "One pop gives the popped bar both walls: the arriving bar and the bar left on top.", b,
        "Popping 5 at the arrival of index 4: walls are index 1 and index 4, width 2, area 10, the answer.")


def histogram_trace():
    h = H + [0]
    n = len(H)
    st, rows, best = [], [], 0
    for i in range(n + 1):
        cur = h[i]
        ev, popped = [], []
        while st and H[st[-1]] > cur:
            top = st.pop()
            left = st[-1] if st else -1
            w = i - left - 1
            area = H[top] * w
            best = max(best, area)
            popped.append(top)
            ev.append((f"pop {H[top]}: walls {left}, {i}; {H[top]} × {w} = {area}", "res" if area == 10 else "lab"))
        if not ev:
            ev.append(("taller than the top: push", "sub"))
        st.append(i)
        kinds = ["n" if j <= i else "e" for j in range(n)] + ["n" if i == n else "e"]
        for j in popped:
            kinds[j] = "k"
        rows.append(dict(i=i, kinds=kinds, stack=[(str(h[j]), f"i{j}", "n") for j in st if j < n] +
                         ([("0", "end", "e")] if i == n else []), event=ev,
                         right=[(str(best), "k" if any(r[0].endswith("= 10") for r in ev) else "n")]))
    trace("msq-13-histogram-stack.svg", "The increasing stack on [2, 1, 5, 6, 2, 3]",
          "A lower bar pops the taller bars; each pop measures one rectangle.", h, rows,
          ["heights, plus a 0 at the end", "stack after (heights)", "what this step did"],
          "Each pop computes height times the width between its two walls.", right_label="best", rx=1090, rw=74,
          foot=["Walls are the arriving index and the index left on top after the pop (-1 if the stack is empty).",
                "The 0 at index 6 pops whatever is left, so every bar gets measured."], pitch=84)


# ---------------------------------------------------------------- rain water

R = [4, 2, 0, 3, 2, 5]


def rainwater():
    b = []
    x0, base, unit, pitch = 200, 400, 46, 90
    lm = [max(R[:i + 1]) for i in range(len(R))]
    rm = [max(R[i:]) for i in range(len(R))]
    for i, v in enumerate(R):
        w = min(lm[i], rm[i]) - v
        if w:
            b.append(f'<rect x="{x0 + i * pitch}" y="{base - (v + w) * unit}" width="{pitch - 10}" height="{w * unit}" '
                     f'fill="{SAGE}" fill-opacity="0.45" stroke="{SAGE_D}" stroke-width="1.5"/>')
            b.append(text(x0 + i * pitch + 40, base - (v + w / 2) * unit + 5, str(w), "res", "middle"))
    bars(b, R, x0, base, unit, pitch)
    b.append(text(760, 150, "Water on a bar rises to the lower of the tallest", "note"))
    b.append(text(760, 174, "bar on its left and the tallest bar on its right.", "note"))
    b.append(text(760, 210, "The stack finds that water in layers: each time a", "note"))
    b.append(text(760, 234, "taller bar arrives, it pops a lower floor and fills", "note"))
    b.append(text(760, 258, "the layer between the floor and the lower wall.", "note"))
    b.append(text(760, 300, "Total 2 + 4 + 1 + 2 = 9.", "res"))
    svg("msq-12-rainwater.svg", 470, "Trapping Rain Water on [4, 2, 0, 3, 2, 5]",
        "Sage is water: 9 units in total.", b,
        "Water depths 0, 2, 4, 1, 2, 0 over the bars, total 9.")


def rainwater_trace():
    n = len(R)
    st, rows, total = [], [], 0
    for i in range(n):
        ev, popped = [], []
        while st and R[st[-1]] < R[i]:
            fl = st.pop()
            popped.append(fl)
            if not st:
                ev.append((f"pop floor {fl}: no left wall, water spills", "sub"))
                break
            left = st[-1]
            w = i - left - 1
            d = min(R[left], R[i]) - R[fl]
            total += w * d
            ev.append((f"pop floor {R[fl]}: walls {left}, {i}; {d} × {w} = {d * w}", "res" if d * w else "lab"))
        if not ev:
            ev.append(("lower than the top: push", "sub"))
        st.append(i)
        kinds = ["n" if j <= i else "e" for j in range(n)]
        for j in popped:
            kinds[j] = "k"
        rows.append(dict(i=i, kinds=kinds, stack=[(str(R[j]), f"i{j}", "n") for j in st], event=ev,
                         right=[(str(total), "n")]))
    trace("msq-14-rainwater-stack.svg", "The decreasing stack on [4, 2, 0, 3, 2, 5]",
          "A taller bar pops the lower floors; each pop fills one layer of water.", R, rows,
          ["heights", "stack after (heights)", "what this step did"],
          "Each pop adds (min(left wall, right wall) − floor) × width.", right_label="water", rx=1090, rw=74,
          foot=["Depth is the lower wall minus the floor; width is the gap between the walls. The 3 at index 3 fills",
                "the layer above 0 and above 2; the 5 at index 5 fills the layer above 2 and then above 3."], pitch=96)


# ---------------------------------------------------------------- contribution

C = [3, 1, 2, 4]


def contribution():
    n = len(C)
    prev = [-1] * n
    nxt = [n] * n
    st = []
    for i in range(n):
        while st and C[st[-1]] >= C[i]:
            nxt[st.pop()] = i
        prev[i] = st[-1] if st else -1
        st.append(i)
    rows, total = [], 0
    for i in range(n):
        l, r = i - prev[i], nxt[i] - i
        total += C[i] * l * r
        kinds = ["k" if prev[i] < j < nxt[i] else "n" for j in range(n)]
        rows.append(dict(i=i, kinds=kinds, stack=[], event=[
            (f"smaller walls at {prev[i]} and {nxt[i]}", "lab"),
            (f"starts {l} × ends {r} = {l * r} subarrays", "lab"),
            (f"adds {C[i]} × {l * r} = {C[i] * l * r}", "res")], right=[(str(total), "n")]))
    for row in rows:
        row["stack"] = None
    # draw without the stack column
    b = [text(250, 104, "sage: subarrays where a[i] is the minimum", "col"),
         text(EX - 120, 104, "how many subarrays a[i] is the minimum of", "col"), text(RX + RW / 2, 104, "running sum", "col")]
    for r, row in enumerate(rows):
        y = 124 + r * 96
        for j, v in enumerate(C):
            c = cell(AX + j * AP + 100, y, AW, 44, str(v), row["kinds"][j])
            if j == row["i"]:
                c = heavy(c)
            b.append(c)
            b.append(text(AX + j * AP + 100 + AW / 2, y + 60, str(j), "idx"))
        b.append(text(AX, y + 27, f"i = {row['i']}", "lab"))
        for k, (t, cls) in enumerate(row["event"]):
            b.append(text(EX - 280, y + 14 + k * 22, t, cls))
        b.append(cell(RX + 50, y, 70, 44, row["right"][0][0]))
    h = 124 + n * 96
    b.append(text(40, h + 10, "A subarray has a[i] as its minimum when it starts after the smaller value on the left and ends before", "note"))
    b.append(text(40, h + 34, "the smaller-or-equal value on the right. Sum of subarray minimums = 3 + 6 + 4 + 4 = 17.", "note"))
    svg("msq-06-contribution.svg", h + 60, "Sum of Subarray Minimums on [3, 1, 2, 4]",
        "Each index counts the subarrays it is the minimum of: start choices × end choices.", b,
        "Index 1 (value 1) is the minimum of 2 × 3 = 6 subarrays. Total 17.")


def contribution_trace():
    n = len(C)
    st, rows = [], []
    nxt = [None] * n
    prev = [None] * n
    for i in range(n + 1):
        cur = C[i] if i < n else -1
        ev, popped = [], []
        while st and C[st[-1]] >= cur:
            j = st.pop()
            nxt[j] = i
            prev[j] = st[-1] if st else -1
            popped.append(j)
            ev.append((f"pop {j} ({C[j]}): walls {prev[j]} and {i}", "res"))
        if i < n:
            st.append(i)
        if not ev:
            ev.append(("bigger than the top: push", "sub"))
        kinds = ["n" if j <= i else "e" for j in range(n)]
        for j in popped:
            kinds[j] = "k"
        rows.append(dict(i=i if i < n else None, kinds=kinds, stack=[(str(C[j]), f"i{j}", "n") for j in st], event=ev,
                         right=[(f"{prev[j]},{nxt[j]}" if nxt[j] is not None else "", "k" if j in popped else
                                 ("n" if nxt[j] is not None else "e")) for j in range(n)]))
    rows[-1]["event"].insert(0, ("end: flush, right wall 4", "sub"))
    trace("msq-15-contribution-stack.svg", "Both walls from one pop on [3, 1, 2, 4]",
          "Pop on >= when a value arrives; the popped index gets its left wall from the new top.", C, rows,
          ["a", "stack after (values)", "what this step did"],
          "Each pop fixes both walls of the popped index.", right_label="walls (left, right)", rx=960, rw=210,
          foot=["The last row is the end of the array, which pops everything left with right wall 4 (= n)."], pitch=100)


# ---------------------------------------------------------------- stock span

def stock_span():
    prices = [100, 80, 60, 70, 60, 75, 85]
    st, rows, spans = [], [], []
    for d, p in enumerate(prices):
        span, absorbed = 1, []
        while st and st[-1][0] <= p:
            q, s = st.pop()
            span += s
            absorbed.append((q, s))
        st.append((p, span))
        spans.append(span)
        ev = [(f"absorb {q} (span {s})", "lab") for q, s in absorbed] or [("top is higher: span 1", "sub")]
        ev.append((f"span = {span}", "res"))
        rows.append(dict(i=d, kinds=["n" if j <= d else "e" for j in range(len(prices))],
                         stack=[(f"{q}·{s}", "", "k" if k == len(st) - 1 else "n") for k, (q, s) in enumerate(st)],
                         event=ev, right=None))
    global SW, SP
    old = (SW, SP)
    SW, SP = 62, 68
    trace("stock-span-compressed-runs.svg", "Online Stock Span on 100, 80, 60, 70, 60, 75, 85",
          "Each stack entry is price·span: one entry stands for a run of days.", prices, rows,
          ["prices, one per day", "stack after (price·span)", "what today's price did"],
          "Each day absorbs the lower entries and adds their spans.", ex=900,
          foot=["An absorbed entry already counts the days it absorbed earlier, so the 75 takes 70·2 and 60·1 and",
                "gets span 4 without looking at each old day again. Spans: 1, 1, 1, 2, 1, 4, 6."], pitch=84)
    SW, SP = old


# ---------------------------------------------------------------- deque

W8 = [1, 3, -1, -3, 5, 3, 6, 7]


def deque_two_exits():
    y1, y2 = 150, 300
    b = [text(40, y1 + 30, "before", "lab"), text(40, y2 + 30, "after", "lab")]
    x0 = 470
    for n, t in enumerate(["1:3", "2:-1", "3:-3"]):
        b.append(cell(x0 + n * 84, y1, 76, 50, t, "n"))
    b.append(text(x0 + 38, y1 + 72, "front", "sub", "middle"))
    b.append(text(x0 + 2 * 84 + 38, y1 + 72, "back", "sub", "middle"))
    b.append(arrow(x0 - 6, y1 + 25, x0 - 90, y1 + 25))
    b.append(text(x0 - 100, y1 + 18, "front exit", "res", "end"))
    b.append(text(x0 - 100, y1 + 40, "index 1 is outside the window 2..4", "lab", "end"))
    xb = x0 + 3 * 84 - 2
    b.append(arrow(xb, y1 + 25, xb + 84, y1 + 25))
    b.append(text(xb + 94, y1 + 18, "back exit", "res"))
    b.append(text(xb + 94, y1 + 40, "5 arrives and beats -3, then -1", "lab"))
    b.append(heavy(big(x0, y2, 76, 50, "4:5", "n", 16)))
    b.append(text(x0 + 38, y2 + 72, "front and back", "sub", "middle"))
    b.append(text(40, 410, "A stack has only the back exit. The deque adds the front exit, so the front is always inside the window,", "note"))
    b.append(text(40, 434, "and it is the window's max because the back exit keeps the values decreasing from front to back.", "note"))
    svg("msq-07-deque-two-exits.svg", 460, "Two exits at step i = 4 of Sliding Window Maximum, k = 3",
        "nums = [1, 3, -1, -3, 5, 3, 6, 7]; deque entries are index:value.", b,
        "Before: 1:3, 2:-1, 3:-3. Index 1 leaves at the front; 5 pops -3 and -1 at the back. After: 4:5.")

def window_max():
    a, k = W8, 3
    n = len(a)
    dq, rows, out = [], [], []
    for i in range(n):
        ev = []
        while dq and dq[0] <= i - k:
            ev.append((f"front {dq[0]} left the window", "lab"))
            dq.pop(0)
        dom = []
        while dq and a[dq[-1]] < a[i]:
            dom.append(dq.pop())
        if dom:
            ev.append((f"back: pop {', '.join(str(a[j]) for j in dom)} (smaller than {a[i]})", "lab"))
        dq.append(i)
        if i >= k - 1:
            out.append(a[dq[0]])
            ev.append((f"window max = front = {a[dq[0]]}", "res"))
        if not ev:
            ev.append(("push", "sub"))
        kinds = ["k" if max(0, i - k + 1) <= j <= i else ("n" if j < i else "e") for j in range(n)]
        rows.append(dict(i=i, kinds=kinds, stack=[(f"{a[j]}", f"i{j}", "n") for j in dq], event=ev,
                         right=[(str(v), "n") for v in out] + [("", "e")] * (n - k + 1 - len(out))))
    trace("msq-08-window.svg", "Sliding Window Maximum on [1, 3, -1, -3, 5, 3, 6, 7], k = 3",
          "Sage is the window. The deque keeps decreasing values; its front is the window's max.", a, rows,
          ["nums, window in sage", "deque after (front left)", "what this step did"],
          "Front expires by index, back pops smaller values.", right_label="output", top_label="◂ back",
          foot=["Front exit: the front's index is outside the last k. Back exit: the stack rule, a smaller earlier value",
                "can never be the max of a window that also holds the newer value. Output [3, 3, 5, 5, 6, 7]."], pitch=84)


def shortest():
    nums, K = [2, -1, 2, 1], 3
    P = [0]
    for v in nums:
        P.append(P[-1] + v)
    dq, rows, best = [], [], None
    for i in range(len(P)):
        ev = []
        while dq and P[i] - P[dq[0]] >= K:
            L = i - dq[0]
            best = L if best is None else min(best, L)
            ev.append((f"front {dq[0]}: {P[i]} − {P[dq[0]]} ≥ 3, length {L}, retire", "res"))
            dq.pop(0)
        if dq:
            ev.append((f"front {dq[0]}: {P[i]} − {P[dq[0]]} < 3, stop", "sub"))
        dom = []
        while dq and P[dq[-1]] >= P[i]:
            dom.append(dq.pop())
        if dom:
            ev.append((f"back: pop {', '.join(map(str, dom))} (prefix ≥ {P[i]})", "lab"))
        dq.append(i)
        rows.append(dict(i=i, kinds=["n" if j <= i else "e" for j in range(len(P))],
                         stack=[(str(P[j]), f"i{j}", "n") for j in dq], event=ev or [("push", "sub")],
                         right=[("–" if best is None else str(best), "k" if any(e[1] == "res" for e in ev) else "n")]))
    trace("msq-09-shortest.svg", "Shortest Subarray with Sum at Least K on [2, -1, 2, 1], K = 3",
          "Prefix sums P = [0, 2, 1, 3, 4]. The deque holds start indexes with increasing prefix.", P, rows,
          ["prefix sums P", "deque after (prefix)", "what this step did"],
          "The front retires once it has produced its shortest subarray.", right_label="best", top_label="◂ back", rx=1090, rw=74,
          foot=["A front that clears K gives its shortest subarray now, since later ends are farther away: record it and retire it.",
                "Best 2: P[4] − P[2] = 3, the subarray nums[2..3] = [2, 1]."], pitch=84)


def dp_window():
    nums, k = [10, 2, -10, 5, 20], 2
    n = len(nums)
    dp = [None] * n
    dq, rows = [], []
    for i in range(n):
        ev = []
        while dq and dq[0] < i - k:
            ev.append((f"front {dq[0]} is more than k back", "lab"))
            dq.pop(0)
        best = dp[dq[0]] if dq else None
        dp[i] = nums[i] + (best if best and best > 0 else 0)
        ev.append((f"dp[{i}] = {nums[i]} + {best if best and best > 0 else 0} = {dp[i]}", "res"))
        dom = []
        while dq and dp[dq[-1]] <= dp[i]:
            dom.append(dq.pop())
        if dom:
            ev.append((f"back: pop dp {', '.join(str(dp[j]) for j in dom)}", "lab"))
        dq.append(i)
        rows.append(dict(i=i, kinds=["n" if j <= i else "e" for j in range(n)],
                         stack=[(str(dp[j]), f"i{j}", "n") for j in dq], event=ev,
                         right=[("" if v is None else str(v), "k" if j == i else ("n" if v is not None else "e"))
                                for j, v in enumerate(dp)]))
    trace("msq-10-dp-window.svg", "Constrained Subsequence Sum on [10, 2, -10, 5, 20], k = 2",
          "dp[i] = nums[i] + max(0, the best dp in the last k). The deque front is that best.", nums, rows,
          ["nums", "deque after (dp values)", "what this step did"],
          "The deque serves the max of the last k dp values.", right_label="dp", top_label="◂ back",
          foot=["The deque is Sliding Window Maximum run on dp. Answer max(dp) = 37: 10 + 2 + 5 + 20."], pitch=84)


if __name__ == "__main__":
    engine()
    next_greater("msq-02-next.svg", NG, "Next greater on [2, 1, 2, 4, 3]",
                 "The arriving value pops the smaller values on top and is their next greater.")
    prev_greater()
    mirror()
    circular()
    histogram()
    histogram_trace()
    rainwater()
    rainwater_trace()
    contribution()
    contribution_trace()
    stock_span()
    deque_two_exits()
    window_max()
    shortest()
    dp_window()
    print("wrote 16 figures")
