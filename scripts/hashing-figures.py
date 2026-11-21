#!/usr/bin/env python3
"""Draw the figures for markdown/dsa/hashing.md in the DSA playbook style.

Style (markdown/dsa/AGENTS.md, "Worked-Example Diagrams"): 1200px canvas with
no card fill; terracotta for the answer, sage for kept state, white with a
taupe stroke for neutral values, dashed taupe for empty slots; system fonts.

    python3 scripts/hashing-figures.py
"""

from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "markdown/dsa/assets/hashing"
W = 1200

SANS = 'ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif'
MONO = "ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace"

STYLE = f"""
  <defs>
    <style>
      text {{ white-space: pre; }}
      .h {{ fill: #44403c; font-family: {SANS}; font-size: 17px; font-weight: 600; }}
      .sub {{ fill: #78716c; font-family: {SANS}; font-size: 13px; }}
      .lab {{ fill: #57534e; font-family: {SANS}; font-size: 14px; }}
      .col {{ fill: #78716c; font-family: {MONO}; font-size: 13px; text-anchor: middle; }}
      .code {{ fill: #44403c; font-family: {MONO}; font-size: 14px; }}
      .note {{ fill: #57534e; font-family: {SANS}; font-size: 14px; }}
      .res {{ fill: #9a4d30; font-family: {SANS}; font-size: 14px; font-weight: 700; }}
      .idx {{ fill: #a8a29e; font-family: {MONO}; font-size: 12px; text-anchor: middle; }}
      .ck {{ fill: #44403c; font-family: {MONO}; font-size: 16px; text-anchor: middle; dominant-baseline: central; }}
      .cw {{ fill: #ffffff; font-family: {MONO}; font-size: 16px; font-weight: 600; text-anchor: middle; dominant-baseline: central; }}
      .cd {{ fill: #a8a29e; font-family: {MONO}; font-size: 16px; text-anchor: middle; dominant-baseline: central; }}
    </style>
    <marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0 0 10 5 0 10z" fill="#78716c"/>
    </marker>
    <marker id="aht" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0 0 10 5 0 10z" fill="#9a4d30"/>
    </marker>
  </defs>"""

KIND = {
    # fill, stroke, text class, dash
    "n": ("#ffffff", "#a8a29e", "ck", ""),
    "a": ("#c96f4a", "#9a4d30", "cw", ""),
    "k": ("#6f8c75", "#506b56", "cw", ""),
    "e": ("none", "#a8a29e", "cd", ' stroke-dasharray="5 4"'),
}


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def cell(x, y, w, h, text, kind="n"):
    fill, stroke, cls, dash = KIND[kind]
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="{fill}" stroke="{stroke}" stroke-width="1.5"{dash}/>'
            f'<text class="{cls}" x="{x + w / 2}" y="{y + h / 2}">{esc(text)}</text>')


def text(x, y, s, cls="lab", anchor=None):
    a = f' text-anchor="{anchor}"' if anchor else ""
    return f'<text class="{cls}" x="{x}" y="{y}"{a}>{esc(s)}</text>'


def arrow(x1, y1, x2, y2, accent=False):
    c, m = ("#9a4d30", "aht") if accent else ("#78716c", "ah")
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{c}" stroke-width="1.5" marker-end="url(#{m})"/>'


def arc(x1, x2, y, lift, accent=True):
    c, m = ("#9a4d30", "aht") if accent else ("#78716c", "ah")
    mx = (x1 + x2) / 2
    return f'<path d="M{x1} {y} Q{mx} {y + lift} {x2} {y}" fill="none" stroke="{c}" stroke-width="1.5" marker-end="url(#{m})"/>'


def svg(name, h, title, sub, body, desc):
    doc = (f'<svg xmlns="http://www.w3.org/2000/svg" xml:space="preserve" width="{W}" height="{h}" '
           f'viewBox="0 0 {W} {h}" role="img" aria-labelledby="title desc">\n'
           f'  <title id="title">{esc(title)}</title>\n  <desc id="desc">{esc(desc)}</desc>{STYLE}\n'
           f'  {text(40, 38, title, "h")}\n  {text(40, 62, sub, "sub")}\n  '
           + "\n  ".join(body) + "\n</svg>\n")
    (OUT / name).write_text(doc, encoding="utf-8")


def big(x, y, w, h, v, k, size=20):
    c = cell(x, y, w, h, v, k)
    for cls in ("ck", "cw", "cd"):
        c = c.replace(f'class="{cls}"', f'class="{cls}" style="font-size:{size}px"')
    return c


def two_sum():
    # One row per step: the array with the current index marked, the question
    # that number asks, the map at that moment, and the map's reply.
    nums = ["2", "7", "11", "15"]
    ax, cw = 40, 62                       # array left edge, cell pitch
    b = [text(ax + 2 * cw, 104, "scan nums", "col"), text(480, 104, "asks the map", "col"),
         text(710, 104, "map", "col"), text(950, 104, "map replies", "col")]
    rows = [(0, "seen 7?", "{ }", "no", "n"),
            (1, "seen 2?", "{2: 0}", "yes, at index 0", "k")]
    for r, (i, q, m, reply, k) in enumerate(rows):
        y = 124 + r * 150
        for j, v in enumerate(nums):
            x = ax + j * cw
            kind = "n" if j <= i else "e"
            c = cell(x, y, 54, 54, v, kind)
            if j == i:                    # the current number: heavier border
                c = c.replace('stroke-width="1.5"', 'stroke-width="3" stroke="#44403c"', 1)
                c = c.replace('stroke="#a8a29e" stroke-width="3"', 'stroke-width="3"')
            b.append(c)
            b.append(text(x + 27, y + 72, f"[{j}]", "idx"))
        px = ax + i * cw + 27              # pointer under the current cell
        b.append(f'<path d="M{px} {y + 80} l-7 12 h14 z" fill="#44403c"/>')
        b.append(text(px, y + 110, "i", "idx"))
        b.append(arrow(ax + 4 * cw + 4, y + 27, 386, y + 27))
        b.append(big(390, y, 180, 54, q, "n"))
        b.append(arrow(574, y + 27, 636, y + 27))
        b.append(big(640, y, 140, 54, m, "n"))
        b.append(arrow(784, y + 27, 846, y + 27))
        b.append(big(850, y, 220, 54, reply, k))
    # a miss stores the number, which is where the next row's {2: 0} comes from
    b.append('<path d="M960 180 C 960 236, 720 236, 710 270" fill="none" stroke="#78716c" '
             'stroke-width="1.5" stroke-dasharray="5 4" marker-end="url(#ah)"/>')
    b.append(text(850, 244, "store 2 → 0", "code"))
    b.append(text(850, 360, "answer [0, 1]", "h"))
    b.append(text(40, 430, "11 and 15 are never visited: the scan stops at the first number whose partner is already in the map.", "note"))
    svg("two-sum-trace.svg", 454, "Two Sum on [2, 7, 11, 15], target 9",
        "Scan left to right; each number asks the map for its partner, 9 − x.", b,
        "At index 0, 2 asks whether 7 is in the empty map; no, so 2 is stored at index 0. "
        "At index 1, 7 asks whether 2 is in the map; it is, at index 0, so the answer is [0, 1].")


def rule(x1, y1, x2, y2, dash=False):
    d = ' stroke-dasharray="5 4"' if dash else ""
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#d6d3d1" stroke-width="1.5"{d}/>'


def top_k():
    # Slot c holds the values seen c times. Walking down from the
    # top slot meets values in frequency order; stop once k are taken.
    b = [text(95, 100, "buckets[c]", "idx")]
    for r, c in enumerate([6, 5, 4, 3, 2, 1, 0]):
        y = 110 + r * 52
        b.append(text(110, y + 28, f"{c}", "code", "end"))
        b.append(rule(130, y + 44, 520, y + 44))
        v = {3: "1", 2: "2", 1: "3"}.get(c)
        if v:
            b.append(cell(150, y + 2, 54, 40, v, "k" if c >= 2 else "n"))
    b.append(arrow(560, 112, 560, 250))
    b.append(text(580, 170, "walk down from the top slot", "note"))
    b.append(text(580, 194, "take values until k = 2 are taken", "note"))
    b.append(f'<line x1="130" y1="266" x2="760" y2="266" stroke="#9a4d30" stroke-width="1.5" stroke-dasharray="5 4"/>')
    b.append(text(580, 290, "stop: answer [1, 2]", "res"))
    b.append(text(580, 380, "buckets[3] = [1], buckets[2] = [2], buckets[1] = [3]", "sub"))
    b.append(text(580, 404, "a value appears at most n = 6 times: 7 slots", "sub"))
    svg("top-k-buckets.svg", 490, "Top 2 frequent in [1, 1, 1, 2, 2, 3]",
        "Each value sits in the slot numbered by the times it was seen.", b,
        "Counts are 1:3, 2:2, 3:1, so 1 sits in slot 3, 2 in slot 2, 3 in slot 1. Walking down from slot 6 "
        "takes 1 then 2 and stops.")


def group_anagrams():
    # Words curve into the key they produce; each key holds its list of words.
    words = ["eat", "tea", "tan", "ate", "nat", "bat"]
    keys = ["a:1 e:1 t:1", "a:1 n:1 t:1", "a:1 b:1 t:1"]
    which = [0, 0, 1, 0, 1, 2]
    b = [text(85, 100, "word", "col"), text(520, 100, "key: letter counts", "col"),
         text(820, 100, "value: []string", "col")]
    ky = lambda j: 124 + j * 112
    for i, w in enumerate(words):
        y = 112 + i * 56
        b.append(cell(40, y, 90, 44, w))
        t = ky(which[i]) + 25
        b.append(f'<path d="M134 {y + 22} C 280 {y + 22}, 280 {t}, 406 {t}" fill="none" stroke="#a8a29e" '
                 f'stroke-width="1.5" marker-end="url(#ah)"/>')
    for j, k in enumerate(keys):
        y = ky(j)
        b.append(cell(410, y, 220, 50, k, "k"))
        b.append(arrow(634, y + 25, 686, y + 25))
        for n, w in enumerate(x for x, q in zip(words, which) if q == j):
            b.append(cell(690 + n * 100, y, 90, 50, w))
    b.append(text(40, 480, "Anagrams have the same letter counts, so they get the same key and append to the same list.", "note"))
    b.append(text(40, 506, "A key needs ==: a [26]int array or a sorted string \"aet\" works, a []int slice does not compile.", "sub"))
    svg("group-anagrams.svg", 530, "Group Anagrams on eat, tea, tan, ate, nat, bat",
        "map[key][]string: words with the same key land in the same list.", b,
        "eat, tea and ate share key a:1 e:1 t:1; tan and nat share a:1 n:1 t:1; bat is alone.")


def prefix_pairs():
    # Two Sum style, one row per number on [1, -1, 1], k = 1: the array with
    # the current number marked, the running total, the question to the tally,
    # the tally at that moment, the reply, and the answer so far.
    nums, k = [1, -1, 1], 1
    heads = [(133, "scan nums"), (335, "running total"), (515, "asks the tally"),
             (720, "tally (total: times)"), (930, "tally replies"), (1100, "answer")]
    b = []
    for n, (x, h) in enumerate(heads):
        b.append(f'<circle cx="{x}" cy="88" r="11" fill="#44403c"/>')
        b.append(text(x, 92, str(n + 1), "idx").replace('class="idx"', 'class="idx" style="fill:#fff;font-weight:700"'))
        b.append(text(x, 120, h, "col"))
    seen, p, ans = {0: 1}, 0, 0
    stretches = {0: "[1]", 2: "[1, -1, 1] and [1]"}
    for i, x in enumerate(nums):
        y = 168 + i * 120
        p += x
        q = p - k
        hit = seen.get(q, 0)
        ans += hit
        for j, v in enumerate(nums):
            c = cell(40 + j * 62, y, 54, 54, str(v), "n" if j <= i else "e")
            if j == i:
                c = c.replace('stroke-width="1.5"', 'stroke-width="3" stroke="#44403c"', 1)
                c = c.replace('stroke="#a8a29e" stroke-width="3"', 'stroke-width="3"')
            b.append(c)
        b.append(f'<path d="M{40 + i * 62 + 27} {y + 64} l-7 12 h14 z" fill="#44403c"/>')
        b.append(big(295, y, 80, 54, str(p), "n"))
        b.append(big(430, y, 170, 54, f"seen {q}?", "n", 18))
        tally = ", ".join(f"{t}:{c}" for t, c in seen.items())
        b.append(big(630, y, 180, 54, "{" + tally + "}", "n", 16))
        reply = f"seen {hit} time{'s' if hit > 1 else ''}" if hit else "never seen"
        b.append(big(840, y, 180, 54, reply, "k" if hit else "n", 16))
        if hit:
            n_end = f"so far, {hit} earlier total{'s' if hit > 1 else ''} of {q}"
            b.append(text(930, y + 76, n_end, "res", "middle"))
            b.append(text(930, y + 96, f"each starts one subarray: {stretches[i]}", "sub", "middle"))
            tots = [0]
            for v in nums[:i]:
                tots.append(tots[-1] + v)
            for g, t in enumerate(tots):          # the earlier totals the tally counted
                if t == q:
                    gxp = 40 + g * 62 - 4
                    b.append(f'<line x1="{gxp}" y1="{y - 2}" x2="{gxp}" y2="{y + 60}" stroke="#506b56" stroke-width="3"/>')
                    b.append(text(gxp, y + 92, f"total {q}", "idx").replace('class="idx"', 'class="idx" style="fill:#506b56;font-weight:700"'))
            starts = [g for g in range(i + 1) if sum(nums[g:i + 1]) == k]
            for n, st in enumerate(sorted(starts, key=lambda g: -g)):   # brackets end at the pointer
                by = y - 8 - n * 14
                b.append(f'<path d="M{40 + st * 62 + 2} {by} v-6 H{40 + i * 62 + 52} v6" fill="none" '
                         f'stroke="#506b56" stroke-width="2.5"/>')
        b.append(arrow(1024, y + 27, 1066, y + 27))
        b.append(text(1045, y + 18, f"+{hit}", "res" if hit else "idx", "middle"))
        b.append(big(1070, y, 60, 54, str(ans), "n"))
        seen[p] = seen.get(p, 0) + 1
        ax = 720
        if i < len(nums) - 1:
            b.append(f'<line x1="{ax}" y1="{y + 58}" x2="{ax}" y2="{y + 114}" stroke="#78716c" stroke-width="1.5" '
                     f'stroke-dasharray="5 4" marker-end="url(#ah)"/>')
            b.append(text(ax + 12, y + 92, f"add total {p}", "code"))
        else:
            after = ", ".join(f"{t}:{c}" for t, c in seen.items())
            b.append(text(ax, y + 80, f"add total {p} → {{{after}}}", "code", "middle"))
    b.append(f'<line x1="40" y1="536" x2="1160" y2="536" stroke="#d6d3d1" stroke-width="1"/>')
    b.append('<circle cx="52" cy="563" r="10" fill="#44403c"/>')
    b.append(text(52, 567, "1", "idx").replace('class="idx"', 'class="idx" style="fill:#fff;font-weight:700"'))
    b.append(text(74, 568, "Read the next number. Dashed numbers are not read yet.", "note"))
    b.append('<circle cx="52" cy="591" r="10" fill="#44403c"/>')
    b.append(text(52, 595, "2", "idx").replace('class="idx"', 'class="idx" style="fill:#fff;font-weight:700"'))
    b.append(text(74, 596, "Add it to the running total.", "note"))
    b.append('<circle cx="52" cy="619" r="10" fill="#44403c"/>')
    b.append(text(52, 623, "3", "idx").replace('class="idx"', 'class="idx" style="fill:#fff;font-weight:700"'))
    b.append(text(74, 624, "Ask the tally for total − k. Each earlier total equal to it starts a subarray that ends here and sums to k.", "note"))
    b.append('<circle cx="52" cy="647" r="10" fill="#44403c"/>')
    b.append(text(52, 651, "4", "idx").replace('class="idx"', 'class="idx" style="fill:#fff;font-weight:700"'))
    b.append(text(74, 652, "The tally maps each running total to how many times it has appeared. It starts at {0:1}: total 0 before any number.", "note"))
    b.append('<circle cx="52" cy="675" r="10" fill="#44403c"/>')
    b.append(text(52, 679, "5", "idx").replace('class="idx"', 'class="idx" style="fill:#fff;font-weight:700"'))
    b.append(text(74, 680, "The reply is how many earlier totals equal total − k. Each one (green line) starts a subarray that ends here (bracket).", "note"))
    b.append('<circle cx="52" cy="703" r="10" fill="#44403c"/>')
    b.append(text(52, 707, "6", "idx").replace('class="idx"', 'class="idx" style="fill:#fff;font-weight:700"'))
    b.append(text(74, 708, "Add the reply to the answer: every subarray is counted once, at the index where it ends.", "note"))
    b.append('<line x1="40" y1="731" x2="64" y2="731" stroke="#78716c" stroke-width="1.5" stroke-dasharray="5 4" marker-end="url(#ah)"/>')
    b.append(text(74, 736, "After the reply, add this row's total to the tally.", "note"))
    b.append(cell(74, 754, 70, 26, "", "k"))
    b.append(text(156, 772, "Before the last number, total 0 has appeared twice, so its reply is 2: [1, -1, 1] and [1].", "note"))
    svg("prefix-pairs.svg", 800, "Subarray Sum Equals K on [1, -1, 1], k = 1",
        "Each number updates the running total and asks the tally how often total − k was seen.", b,
        "Total 1 asks for 0: seen once, answer 1. Total 0 asks for -1: no. Total 1 asks for 0: seen twice, "
        "the subarrays [1, -1, 1] and [1], answer 3.")

def consecutive():
    # One row per number: ask the set for x - 1. A hit means x sits inside a
    # run, so skip it; a miss means x starts a run, so walk x + 1, x + 2, ...
    b = [text(80, 134, "x", "col"), text(250, 134, "asks the set", "col"),
         text(445, 134, "set replies", "col"), text(760, 134, "walk up from x while the set has it", "col")]
    b.append(text(40, 100, "set = {100, 4, 200, 1, 3, 2}", "code"))
    rows = [("100", "99", None), ("4", "3", "skip"), ("200", "199", None),
            ("1", "0", None), ("3", "2", "skip"), ("2", "1", "skip")]
    runs = {"100": ["100"], "200": ["200"], "1": ["1", "2", "3", "4"]}
    for r, (x, q, skip) in enumerate(rows):
        y = 150 + r * 72
        b.append(big(40, y, 80, 50, x, "n"))
        b.append(arrow(124, y + 25, 166, y + 25))
        b.append(big(170, y, 160, 50, f"seen {q}?", "n", 18))
        b.append(arrow(334, y + 25, 376, y + 25))
        if skip:
            b.append(big(380, y, 130, 50, "yes: skip", "e", 16))
            b.append(text(560, y + 31, f"{x} is inside a run that starts lower", "sub"))
            continue
        b.append(big(380, y, 130, 50, "no: start", "n", 16))
        run = runs[x]
        best = x == "1"
        for j, v in enumerate(run):
            b.append(cell(560 + j * 70, y + 4, 60, 42, v, "k" if best else "n"))
        nxt = str(int(run[-1]) + 1)
        xm = 560 + len(run) * 70
        b.append(cell(xm, y + 4, 60, 42, nxt, "e"))
        b.append(text(xm + 76, y + 31, f"length {len(run)}", "res" if best else "note"))
    b.append(text(40, 598, "Only 100, 200 and 1 start a walk, and 1 2 3 4 is walked once. Each number is touched at most twice: O(n).", "note"))
    b.append(text(40, 622, "The code loops over the set, whose order varies; any order gives the same skips and the same walks.", "sub"))
    svg("consecutive-runs.svg", 646, "Longest Consecutive Sequence on [100, 4, 200, 1, 3, 2]",
        "A number starts a run only when x - 1 is missing; only starts walk upward.", b,
        "100, 200 and 1 have no predecessor, so each walks upward: 100 and 200 stop at once, 1 walks 2, 3, 4 and stops at 5. "
        "4, 3 and 2 find their predecessor and are skipped. Answer 4.")

def divisible():
    # Running totals of [4, 5, 0, -2, -3, 1] at each gap, with their remainder
    # mod 5. Totals with the same remainder differ by a multiple of 5, so every
    # pair inside one remainder group is a subarray whose sum divides by 5.
    nums, k = [4, 5, 0, -2, -3, 1], 5
    tot = [0]
    for v in nums:
        tot.append(tot[-1] + v)
    rem = [t % k for t in tot]
    gx = [150 + j * 110 for j in range(len(tot))]
    b = [text(40, 158, "nums", "lab"), text(40, 232, "total", "lab"), text(40, 280, "mod 5", "lab")]
    for i, v in enumerate(nums):
        b.append(cell(gx[i] + 14, 130, 82, 44, str(v)))
    for g, x in enumerate(gx):
        b.append(f'<line x1="{x}" y1="126" x2="{x}" y2="190" stroke="#d6d3d1" stroke-width="1.5"/>')
        b.append(text(x, 232, str(tot[g]), "code", "middle"))
        b.append(cell(x - 22, 256, 44, 36, str(rem[g]), "k" if rem[g] == 4 else "n"))
    # one worked pair: totals 9 and 4, both remainder 4
    x1, x2 = gx[3], gx[5]
    b.append(f'<path d="M{x1 + 4} 120 v-10 H{x2 - 4} v10" fill="none" stroke="#506b56" stroke-width="2.5"/>')
    b.append(text((x1 + x2) / 2, 100, "−2 − 3 = −5 = total 4 − total 9", "res", "middle"))
    b.append(f'<line x1="40" y1="324" x2="1160" y2="324" stroke="#d6d3d1" stroke-width="1"/>')
    rows = [("remainder 4", "totals 4, 9, 9, 4", "4 totals: 4·3/2 = 6 pairs", "k"),
            ("remainder 0", "totals 0, 5", "2 totals: 1 pair", "n"),
            ("remainder 2", "total 7", "1 total: no pair", "n")]
    for r, (a, t, c, kd) in enumerate(rows):
        y = 344 + r * 52
        b.append(cell(40, y, 150, 38, a, kd))
        b.append(text(210, y + 25, t, "code"))
        b.append(text(470, y + 25, c, "note"))
    b.append(text(40, 516, "6 + 1 = 7 subarrays. The code counts the same pairs one total at a time: each total adds how many", "note"))
    b.append(text(40, 540, "earlier totals share its remainder.", "note"))
    svg("divisible-remainders.svg", 566, "Subarray Sums Divisible by K on [4, 5, 0, -2, -3, 1], k = 5",
        "Two totals with the same remainder mod 5 differ by a multiple of 5.", b,
        "Totals 0 4 9 9 7 4 5 have remainders 0 4 4 4 2 4 0. Four totals share remainder 4 (6 pairs) and two share "
        "remainder 0 (1 pair), so 7 subarrays.")


def longest_substring():
    # One row per right index on "abcabcbb". Sage cells are the window. When
    # s[right] was last seen inside the window, left jumps past that copy.
    st = "abcabcbb"
    pitch = 50
    b = [text(240, 104, "s, window in sage", "col"), text(560, 104, "last seen s[right]", "col"),
         text(770, 104, "left", "col"), text(900, 104, "window", "col"), text(1060, 104, "best", "col")]
    last, left, best = {}, 0, 0
    for r, ch in enumerate(st):
        y = 124 + r * 66
        j = last.get(ch)
        old = left
        if j is not None and j >= left:
            left = j + 1
        last[ch] = r
        best = max(best, r - left + 1)
        for c, v in enumerate(st):
            kind = "k" if left <= c <= r else ("e" if c > r else "n")
            cl = cell(40 + c * pitch, y, 44, 44, v, kind)
            if c == r:
                cl = cl.replace('stroke-width="1.5"', 'stroke-width="3" stroke="#44403c"', 1)
                cl = cl.replace('stroke="#506b56" stroke-width="3"', 'stroke-width="3"')
            b.append(cl)
        if j is not None and j >= old:                 # the earlier copy and the jump
            x1, x2 = 40 + r * pitch + 22, 40 + j * pitch + 22
            b.append(f'<path d="M{x1} {y - 2} Q{(x1 + x2) / 2} {y - 22} {x2} {y - 2}" fill="none" stroke="#78716c" '
                     f'stroke-width="1.5" marker-end="url(#ah)"/>')
            b.append(text(560, y + 28, f"at {j}, inside window", "code", "middle"))
            b.append(text(770, y + 28, f"{old} → {left}", "res", "middle"))
        else:
            b.append(text(560, y + 28, "new" if j is None else f"at {j}, left of window", "code", "middle"))
            b.append(text(770, y + 28, str(left), "code", "middle"))
        b.append(text(900, y + 28, f'"{st[left:r + 1]}"', "code", "middle"))
        b.append(text(1060, y + 28, str(best), "res" if r == 2 else "code", "middle"))
    b.append(text(40, 668, "A repeat inside the window moves left to one past the earlier copy (arrow). Each index enters", "note"))
    b.append(text(40, 692, "and leaves the window once, so the scan is O(n). Best is 3: \"abc\".", "note"))
    svg("longest-substring.svg", 716, "Longest Substring Without Repeating Characters on \"abcabcbb\"",
        "The map keeps each character's last index, so left jumps straight past a repeat.", b,
        "The window grows to abc, then each repeat a, b, c moves left past its earlier copy, keeping length 3; "
        "the two b's at the end shrink it to cb and then b. Best 3.")


def swap_delete():
    b = [text(40, 135, "before")]
    for i, (v, k) in enumerate([("5", "n"), ("8", "a"), ("3", "n"), ("9", "k")]):
        x = 160 + i * 110
        b.append(cell(x, 110, 90, 46, v, k))
        b.append(text(x + 45, 176, f"[{i}]", "idx"))
    b.append(arc(160 + 3 * 110 + 45, 160 + 110 + 50, 108, -54, accent=False))
    b.append(text(640, 128, "remove 8: copy the last value (9) into 8's slot,", "code"))
    b.append(text(640, 150, "point the map at its new index, drop the last slot", "code"))
    b.append(text(40, 245, "after"))
    for i, (v, k) in enumerate([("5", "n"), ("9", "k"), ("3", "n")]):
        x = 160 + i * 110
        b.append(cell(x, 220, 90, 46, v, k))
        b.append(text(x + 45, 286, f"[{i}]", "idx"))
    b.append(text(640, 249, "map: 5→0, 9→1, 3→2", "code"))
    b.append(text(40, 330, "Deleting from the end of a slice is O(1). The swap turns every delete into a delete from the end.", "note"))
    svg("swap-delete.svg", 354, "Removing 8 from [5, 8, 3, 9] in O(1)",
        "The map stores each value's index in the slice.", b,
        "9 is copied over 8 at index 1, the map updates 9 to index 1, and the last slot is dropped, leaving 5, 9, 3.")


def buckets():
    keys = [12, 7, 20, 3, 28, 15]
    b = [text(40, 104, "key", "lab"), text(130, 104, "hash % 8", "lab")]
    for i, k in enumerate(keys):
        y = 132 + i * 34
        b.append(text(40, y, str(k), "code"))
        b.append(text(130, y, f"{k} % 8 = {k % 8}", "code"))
    chains = {}
    for k in keys:
        chains.setdefault(k % 8, []).append(k)
    for slot in range(8):
        y = 90 + slot * 46
        b.append(text(470, y + 24, f"[{slot}]", "idx"))
        chain = chains.get(slot)
        b.append(cell(500, y, 52, 36, "", "n" if chain else "e"))
        x = 552
        for j, k in enumerate(chain or []):
            b.append(arrow(x, y + 18, x + 36, y + 18))
            b.append(cell(x + 40, y, 80, 36, str(k), "a" if slot == 4 and j else "n"))
            x += 120
    b.append(text(40, 486, "Keys with the same bucket (collisions) share a chain. Terracotta: 20 and 28 collided with 12.", "note"))
    b.append(text(40, 510, "Load factor = keys / buckets. Past a limit, the table doubles and every key is re-bucketed.", "note"))
    svg("buckets.svg", 534, "A hash table with 8 buckets and chaining",
        "The hash picks a bucket; a lookup scans only that bucket's short chain.", b,
        "12, 20 and 28 hash to bucket 4 and form a chain; 3 is in bucket 3; 7 and 15 are in bucket 7.")


if __name__ == "__main__":
    for draw in (two_sum, top_k, group_anagrams, consecutive, prefix_pairs, divisible, longest_substring, swap_delete, buckets):
        draw()
    print("wrote 9 figures to", OUT)
