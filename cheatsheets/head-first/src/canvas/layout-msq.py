#!/usr/bin/env python3
"""Layout for the Monotonic Stack And Queue canvas projection.

Writes the drawings (draw/*.svg, SVG in 1600 x 1000 units) and the layout file
(monotonic-stack-queue-recreated.json) that scripts/build-canvas.py reads.
Words on the sheets are note blocks placed by id; drawing labels are phrases cut
from the note or values from the note's own examples.
"""
import json
from pathlib import Path

HERE = Path(__file__).parent
DRAW = HERE / "draw"
SWASH = ""


def svg(name, body):
    (DRAW / name).write_text(SWASH + "\n" + body.strip() + "\n")
    return name


def t(x, y, s, cls="tag", anchor="start", size=None, extra=""):
    st = f' style="font-size:{size}px"' if size else ""
    return f'<text class="{cls}" x="{x}" y="{y}" text-anchor="{anchor}"{st}{extra}>{s}</text>'


def bars(x0, base, vals, unit, w=100, gap=40, cls=None, labels=True, idx=True):
    """Hand-drawn bars; cls maps index -> rect class."""
    out = ['<g class="rough">']
    for i, v in enumerate(vals):
        x = x0 + i * (w + gap); h = v * unit
        out.append(f'<rect class="{(cls or {}).get(i, "bar")}" x="{x}" y="{base-h}" width="{w}" height="{h}"/>')
    out.append(f'<path class="ground" d="M{x0-30} {base} H {x0 + len(vals)*(w+gap) - gap + 30}"/></g>')
    for i, v in enumerate(vals):
        x = x0 + i * (w + gap) + w / 2; h = v * unit
        if labels: out.append(t(x, base - h / 2 + 10, v, "val", "middle"))
        if idx: out.append(t(x, base + 30, i, "lbl", "middle"))
    return "\n".join(out)


def boxes(items, y, h=86, w=130):
    """Stack-view boxes: items = (x, cls, line1, line2)."""
    out = ['<g class="rough">'] + [f'<rect class="{c}" x="{x}" y="{y}" width="{w}" height="{h}" rx="8" style="{"fill:#fff" if c=="pop" else ""}"/>' for x, c, a, b in items] + ['</g>']
    for x, c, a, b in items:
        if b:
            out.append(t(x + w / 2, y + h / 2 - 4, a, "mono", "middle"))
            out.append(t(x + w / 2, y + h / 2 + 24, b, "mono", "middle"))
        else:
            out.append(t(x + w / 2, y + h / 2 + 7, a, "mono", "middle"))
    return "\n".join(out)


def arrow(d, cls="arr", head=True, dash=False):
    return f'<g class="rough"><path class="{cls}{" dash" if dash else ""}" d="{d}"{" marker-end=\"url(#ah)\"" if head else ""}/></g>'


def circ(cx, cy, rx, ry):
    return f'<g class="rough"><ellipse class="circ" cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}"/></g>'


def H(sid, x=60, y=36, w=1480): return {"h": sid, "x": x, "y": y, "w": w}
def B(ref, x, y, w, cls="", style="", mark=()): return {"b": ref, "x": x, "y": y, "w": w, "as": cls, "style": style, "mark": list(mark)}
def RC(f, b, x, y, w=420): return {"recall": [f, b], "x": x, "y": y, "w": w}
def SAY(s, x, y, w, **k): return {"say": s, "x": x, "y": y, "w": w, **k}
def CARD(ref, x, y, w): return B(ref, x, y, w, "card", "") | {"as": "note card-paper"}


sheets = []

# ── title ────────────────────────────────────────────────────────────────
flow = ["definition", "invariant", "variation", "problem family", "code"]
body = []
for i, f in enumerate(flow):
    x = 60 + i * 300
    body.append(f'<g class="rough"><rect class="{"wall" if i == 2 else "bar"}" x="{x}" y="560" width="240" height="90" rx="12"/></g>')
    body.append(t(x + 120, 616, f, "tag" if i == 2 else "val", "middle", 30))
    if i < 4: body.append(arrow(f"M{x+246} 605 H {x+294}"))
sheets.append({"place": [H("T", y=60) | {"as": "", "style": "font-size:5cqw"},
                         B("T.0", 60, 200, 900, "note"), B("T.1", 60, 330, 900), B("T.2", 60, 380, 760)],
               "draw": svg("title.svg", "\n".join(body).replace(SWASH, "")), "label": "The note's flow: definition, invariant, variation, problem family, code."})
sheets[-1]["place"].append(SAY("Recognize the variation first; the problem name follows from it.", 900, 760, 620, right=True))

# ── definition ───────────────────────────────────────────────────────────
d = [boxes([], 0)]
d = ['<g class="rough">',
     '<rect class="pop" x="900" y="190" width="150" height="66" rx="8" style="fill:var(--mint)"/>',
     '<rect class="pop" x="900" y="262" width="150" height="66" rx="8" style="fill:var(--mint)"/>',
     '<rect class="bar" x="900" y="334" width="150" height="66" rx="8"/>',
     '<rect class="wall" x="1240" y="250" width="150" height="66" rx="8"/>', '</g>',
     t(975, 232, 2, "val", "middle"), t(975, 304, 4, "val", "middle"), t(975, 376, 7, "val", "middle"), t(1315, 293, 5, "val", "middle"),
     t(975, 172, "pending", "lbl", "middle", 26), t(1315, 236, "a new value arrives", "tag", "middle", 26),
     arrow("M1236 274 C 1160 240, 1110 222, 1056 222", "arr t", dash=True), arrow("M1236 292 C 1160 300, 1110 296, 1056 296", "arr t", dash=True),
     t(1100, 440, "it resolves every pending entry it beats", "tag s", "middle", 26)]
sheets.append({"place": [H("D"), B("D.0", 60, 130, 700), B("D.2", 60, "+16", 700), B("D.3", 60, "+10", 700),
                         B("D.4", 60, "+16", 700), B("D.5", 60, "+10", 1480, "box"), B("D.6", 60, "+16", 1300)],
               "draw": svg("def.svg", "\n".join(d)), "covers": ["D.1"],
               "label": "A pending stack 2, 4, 7. The new value 5 arrives and resolves 2 and 4, the entries it beats."})

# ── variation 1 ──────────────────────────────────────────────────────────
v1 = [bars(820, 470, [5, 3, 4, 7], 45, cls={0: "pop", 1: "bar", 2: "bar", 3: "wall"}),
      arrow("M1250 162 C 1120 120, 960 140, 878 236", "arr s"), t(1000, 250, "next greater", "tag s", "middle", 28), t(1290, 140, "i", "tag", "middle"),
      arrow("M1384 250 C 1372 252, 1362 256, 1352 262", "arr t"),
      t(1392, 236, "it is sitting to", "tag", "start", 22), t(1392, 262, "their right and", "tag", "start", 22), t(1392, 288, "it is bigger", "tag", "start", 22)]
sheets.append({"place": [H("V1"), B("V1.0", 60, 130, 620), B("V1.6", 60, 320, 580, "note card-paper"),
                         B("V1.2", 60, 560, 820, mark=["ans[j] = a[i]"]), RC("nearest greater or smaller", "monotonic stack", 60, "+24", 400),
                         RC("answer appears when current resolves older indexes", "pop-to-answer", 480, "+24", 400) | {"col": 60, "y": "="},
                         B("V1.3", 1000, 560, 540), B("V1.4", 1000, 660, 540), B("V1.5", 1010, 770, 520, "note sticky-paper")],
               "draw": svg("v1.svg", "\n".join(v1)), "covers": ["V1.1"],
               "label": "Bars 5, 3, 4, 7. The current bar 7 is to the right of 5 and bigger, so it is its next greater."})

# ── variation 2 ──────────────────────────────────────────────────────────
v2 = [bars(880, 470, [6, 2, 4, 5], 45, cls={0: "pop", 1: "gone", 2: "gone", 3: "wall"}),
      arrow("M1340 240 C 1240 150, 1030 140, 940 196", "arr s"), t(1130, 150, "previous greater", "tag s", "middle", 28),
      t(1350, 222, "i", "tag", "middle"), t(930, 525, "survivor", "tag s", "middle", 24),
      t(1140, 525, "too short to matter", "tag", "middle", 24)]
sheets.append({"place": [H("V2"), B("V2.0", 60, 130, 680), B("V2.5", 60, 310, 620, "note card-paper"),
                         B("V2.2", 60, 490, 780, "small", mark=["<="]), B("V2.3", 900, 560, 640), B("V2.4", 900, "+10", 640, "box"),
                         RC("nearest greater or smaller", "monotonic stack", 60, "+24", 400)],
               "draw": svg("v2.svg", "\n".join(v2)), "covers": ["V2.1"],
               "label": "Bars 6, 2, 4, 5. The current bar 5 pops 2 and 4, too short to matter, and reads the survivor 6 as its previous greater."})

# ── mirror ───────────────────────────────────────────────────────────────
m = []
for row, (y, label, ans_x, j_x, d) in enumerate([(330, "next", 1370, 930, "M820 420 H 1440"), (590, "previous", 820, 1260, "M1440 680 H 820")]):
    for k in range(6):
        x = 820 + k * 110
        cls = "pop" if x == ans_x - 0 else ("wall" if x == j_x else "bar")
        m.append(f'<g class="rough"><rect class="{cls}" x="{x}" y="{y}" width="90" height="60" rx="6"/></g>')
    m.append(arrow(d, "arr", True))
    m.append(t(j_x + 45, y - 12, "j", "tag", "middle"))
    m.append(t(ans_x + 45, y + 38, label, "tag s", "middle", 24))
m += [t(1130, 455, "walked left to right", "lbl", "middle", 24), t(1130, 715, "walked right to left", "lbl", "middle", 24)]
sheets.append({"place": [H("M"), B("M.0", 60, 130, 1300), B("M.2", 60, 320, 680, "box"), B("M.3", 60, 790, 1300)],
               "draw": svg("mirror.svg", "\n".join(m)), "covers": ["M.1"],
               "label": "Two walks over the same cells. Left to right the answer for j is on its right, next; right to left it is on its left, previous."})

# ── variation 3 ──────────────────────────────────────────────────────────
v3 = []
vals = [1, 2, 1]
for lap in range(2):
    for k, v in enumerate(vals):
        x = 880 + lap * 330 + k * 100
        cls = "bar" if lap == 0 else "gone"
        if lap == 0 and k == 2: cls = "wall"
        if lap == 1 and k == 1: cls = "pop"
        v3.append(f'<g class="rough"><rect class="{cls}" x="{x}" y="190" width="84" height="70" rx="6"/></g>')
        v3.append(t(x + 42, 236, v, "val", "middle"))
        v3.append(t(x + 42, 290, k, "lbl", "middle"))
v3 += ['<g class="rough"><path class="arr" d="M1192 170 V 300" style="stroke-dasharray:6 6"/></g>',
       t(1010, 166, "first lap", "lbl", "middle", 24), t(1340, 166, "second lap", "lbl", "middle", 24),
       arrow("M1090 268 C 1150 340, 1280 340, 1300 268", "arr s"), t(1200, 360, "the wrap", "tag s", "middle", 26)]
sheets.append({"place": [H("V3"), B("V3.0", 60, 130, 720), B("V3.2", 60, "+16", 720), B("V3.3", 60, "+10", 520),
                         B("V3.4", 60, "+16", 720), B("V3.5", 840, 420, 700, mark=["if i < n {"]), B("V3.6", 840, "+20", 700, "note sage")],
               "draw": svg("v3a.svg", "\n".join(v3).replace("circ", "circ") ), "covers": ["V3.1"],
               "label": "a = 1, 2, 1 written twice. Index 2 finds nothing bigger on the first lap; the wrap shows the 2 again and resolves it."})
sheets.append({"place": [H("V3"), B("V3.7", 60, 130, 720), B("V3.8", 60, 300, 780, mark=["i < n &&"]),
                         B("V3.9", 920, 300, 520, "note card-paper"), RC("circular array", "scan one extra lap", 920, 420, 400)],
               "draw": svg("v3b.svg", ""), "label": "The mirror route for circular reach."})

# ── variation 4 (drawings from the hand-laid sample) ──────────────────────
import re
def frag_svg(name):
    s = (HERE / "fragments" / name).read_text()
    return re.search(r'<svg class="ink"[^>]*>(.*?)</svg>', s, re.S).group(1)
v4a = frag_svg("v4-sheet1.html").replace('<path d="M64 108 C 200 98, 380 112, 560 102" fill="none" stroke="var(--terra)" stroke-width="4" stroke-linecap="round"/>', "")
sheets.append({"place": [H("V4"), B(["V4.0", "V4.1"], 60, 130, 600), B("V4.2:0", 1296, 285, 272, "note"), B("V4.2:1", 330, 395, 330, "note"),
                         B("V4.3", 60, 590, 600), B("V4.4", 60, 680, 600), B("V4.6", 760, 890, 780, "note sage"),
                         SAY("Both walls, from one event.", 60, 830, 600)],
               "draw": svg("v4a.svg", v4a), "covers": ["V4.5", "V4.7"],
               "label": "Histogram 3, 6, 5, 2. The arriving 2 pops the 5; the 3 underneath is the left wall, the 2 the right wall; width 2, area 10."})
v4b = frag_svg("v4-sheet2.html")
v4b = re.sub(r'<!-- teacher marks on the code -->.*?<!-- margin notes on the code -->.*?</g>', "", v4b, flags=re.S)

sheets.append({"place": [B("V4.8", 60, 50, 600), B("V4.9", 70, 470, 440, "note sticky-paper"), B("V4.10", 700, 50, 840, mark=["i <= len(h)"]),
                         B("V4.11", 700, 600, 520, "note card-paper"), RC("need previous and next boundary", "pop gives right boundary; new top gives left boundary", 1260, 600, 290)],
               "draw": svg("v4b.svg", v4b), "label": "Bars 2, 3, 4 and a virtual 0 at i == len(h) that pops every bar still standing."})
v4c = frag_svg("v4-sheet3.html")
sheets.append({"place": [B("V4.1", 60, 60, 1100)], "draw": svg("v4c.svg", v4c),
               "label": "Variation 4 on 3, 6, 5, 2 frame by frame."})

# ── variation 5 ──────────────────────────────────────────────────────────
v5 = ['<rect x="1040" y="380" width="140" height="120" style="fill:rgba(90,160,214,.25)"/>',
      bars(900, 560, [4, 1, 3], 60, w=140, gap=0, cls={0: "wall", 1: "pop", 2: "wall"}),
      t(1110, 450, "water", "tag s", "middle", 26), t(970, 300, "left wall", "tag", "middle", 26),
      t(1250, 360, "right wall", "tag", "middle", 26), t(1110, 600, "", "lbl"),
      t(1110, 640, "the floor", "tag s", "middle", 24),
      boxes([(900, "wall", "i = 0", "h = 4"), (1040, "pop", "i = 1", "h = 1"), (1300, "wall", "i = 2", "h = 3")], 720),
      arrow("M1296 763 H 1176"), t(1236, 750, "pops", "lbl", "middle", 22), t(1365, 706, "h[i] = 3 arrives", "tag", "middle", 22),
      t(965, 836, "left wall", "tag", "middle", 22), t(1105, 836, "the floor", "tag s", "middle", 22)]
sheets.append({"place": [H("V5"), B("V5.0", 60, 130, 720), B("V5.1", 60, "+16", 720), B("V5.2", 60, "+12", 720, "box warn"),
                         B("V5.4", 60, "+16", 720, "note sage")],
               "draw": svg("v5a.svg", "\n".join(v5)), "covers": ["V5.3", "V5.5"],
               "label": "Bars 4, 1, 3. The 3 pops the floor 1; the 4 is the left wall and the 3 the right wall; water sits on the floor."})
sheets.append({"place": [H("V5"), B("V5.6", 60, 130, 700), B("V5.7", 60, "+12", 700), B("V5.9", 60, "+28", 330, "note card-paper"),
                         RC("need previous and next boundary", "pop gives right boundary; new top gives left boundary", 420, "+28", 340) | {"col": 60, "y": "="},
                         B("V5.8", 820, 130, 720), {"h": "DUP", "x": 820, "y": "+24", "w": 720, "level": 3},
                         B("DUP.0", 820, "+12", 720), B("DUP.1", 60, "+28", 720)],
               "draw": svg("v5b.svg", ""), "label": "The mirror table, the rain water code, and the duplicate question."})

# ── variation 6 ──────────────────────────────────────────────────────────
v6 = ['<rect x="990" y="195" width="360" height="275" style="fill:var(--sage-t)"/>',
      bars(860, 470, [1, 4, 3, 5, 1], 55, w=100, gap=30, cls={0: "wall", 2: "pop", 4: "wall"}),
      t(910, 395, "smaller", "tag", "middle", 22), t(1300 + 130 - 40, 395, "smaller", "tag", "middle", 22),
      '<g class="rough"><path class="arr s" d="M992 520 q0 12 12 12 H 1105 q12 0 12 12 q0 -12 12 -12 H 1206 q12 0 12 -12"/></g>',
      t(1110, 580, "start room", "tag s", "middle", 24),
      '<g class="rough"><path class="arr t" d="M1122 600 q0 12 12 12 H 1235 q12 0 12 12 q0 -12 12 -12 H 1336 q12 0 12 -12"/></g>',
      t(1240, 660, "end room", "tag", "middle", 24)]
sheets.append({"place": [H("V6"), B("V6.0", 60, 130, 720), B("V6.4", 60, "+20", 720), B("V6.5", 60, "+14", 760),
                         B("V6.6", 60, "+14", 720), B("V6.7", 60, "+14", 720), B("V6.8", 860, 700, 680)],
               "draw": svg("v6a.svg", "\n".join(v6)), "covers": ["V6.1"],
               "label": "Array 1, 4, 3, 5, 1. The 3 at index 2 is the minimum of every subarray between the smaller 1s: start room index 1 or 2, end room index 2 or 3."})
v6b = [boxes([(820, "bar", "i = 0", "h = 1"), (960, "pop", "i = 2", "h = 3"), (1100, "gone", "i = 3", "h = 5"), (1370, "wall", "i = 4", "h = 1")], 150),
       arrow("M1366 193 H 1236"), t(1300, 180, "pops", "lbl", "middle", 22),
       t(1165, 270, "pops", "tag", "middle", 22), t(1025, 270, "pops", "tag s", "middle", 22), t(885, 270, "previous smaller", "tag", "middle", 22),
       t(1435, 270, "next smaller", "tag", "middle", 22)]
sheets.append({"place": [H("V6"), B("V6.2", 60, 130, 700, "note sage"), B("V6.9", 60, 300, 1480), B("V6.10", 60, 395, 620), B("V6.11", 720, 395, 820, "small2"),
                         B("V6.12", 60, "+24", 620), B("V6.13", 720, "+16", 820, "small2"), B("V6.14", 60, "+24", 620, "note"),
                         B("V6.15", 720, "+20", 480, "note card-paper"), RC("sum over all subarrays by min or max", "contribution ownership", 1240, "+20", 300) | {"col": 720, "y": "="}],
               "draw": svg("v6b.svg", "\n".join(v6b)), "covers": ["V6.3"],
               "label": "Stack at i = 4: the arriving 1 pops 5, then 3; the 1 at index 0 underneath is 3's previous smaller and index 4 its next smaller."})

# ── variation 7 ──────────────────────────────────────────────────────────
v7 = [boxes([(1000, "bar", "(100, 1)", "")], 470, h=60, w=170), boxes([(1000, "bar", "(75, 4)", "")], 404, h=60, w=170),
      boxes([(1000, "gone", "(70, 2)", "")], 338, h=60, w=170), boxes([(1300, "wall", "80", "")], 360, h=60, w=120),
      arrow("M1296 390 C 1250 360, 1210 360, 1176 368", "arr t"), t(1085, 320, "stack", "lbl", "middle", 22),
      t(1360, 345, "today's price", "tag", "middle", 22), boxes([(1300, "pop", "(80, 7)", "")], 470, h=60, w=170),
      t(1385, 560, "span := 1 + 2 + 4", "mono", "middle")]
v7 = [x.replace('y="' + str(470) , 'y="470') for x in v7]
sheets.append({"place": [H("V7"), B("V7.0", 60, 130, 420, "box"), B("V7.1", 60, "+16", 760), B("V7.2", 60, "+12", 760),
                         B("V7.3", 60, 430, 300), B("V7.4", 60, 470, 360), B("V7.5", 460, 430, 200), B("V7.6", 460, 470, 420),
                         B("V7.7", 60, "+30", 820), B("V7.8", 60, "+12", 820), SAY("how far back can I absorb dominated history?", 60, "+20", 620, think=True)],
               "draw": svg("v7a.svg", "\n".join(v7).replace('<text class="mono" x="1385" y="560" text-anchor="middle">span := 1 + 2 + 4</text>', '')), "covers": ["V7.9"],
               "label": "A decreasing stack of (price, span) entries (100, 1), (75, 4), (70, 2). Today's price 80 pops (70, 2) and (75, 4) and pushes (80, 7)."})
sheets.append({"place": [H("V7"), B(["V7.10", "V7.11"], 60, 130, 360, "note card-paper"), B("V7.12", 480, 130, 1060), B("V7.13", 480, 220, 760, "box"),
                         B("V7.14", 60, 420, 300), B("V7.15", 60, 460, 720), B("V7.16", 840, 420, 300), B("V7.17", 840, 460, 700)],
               "draw": svg("v7b.svg", ""), "label": "Stock Span code and its diff from the index stack."})

# ── stack problem set ────────────────────────────────────────────────────
def three(title, cols, cls="small"):
    pl = [H(title)] if title else []
    for k, (sid, q, c) in enumerate(cols):
        x = 60 + k * 500
        pl += [{"h": sid, "x": x, "y": 120, "w": 460, "level": 3}, B(q, x, "+8", 460), B(c, x, "+14", 460, cls)]
    return pl
sheets.append({"place": three("SP", [("NGE", "NGE.0", "NGE.1"), ("DT", "DT.0", "DT.1"), ("NGE2", "NGE2.0", "NGE2.1")]), "draw": svg("sp1.svg", ""), "label": "Stack problem set."})
sheets.append({"place": [H("LRH"), B("LRH.0", 60, 130, 640), B("LRH.1", 60, "+14", 640, "small"),
                         B("LRH.2", 760, 130, 780), B("LRH.3", 760, "+6", 780), B("LRH.4", 760, "+8", 500), B("LRH.5", 760, "+8", 780)],
               "draw": svg("lrh1.svg", ""), "label": "Largest Rectangle in Histogram."})
sheets.append({"place": [H("LRH"), B(["LRH.6", "LRH.7"], 60, 130, 700, "box warn"), B("LRH.8", 60, "+24", 300), B("LRH.9", 60, "+10", 700),
                         B("LRH.10", 820, 130, 720), B("LRH.11", 820, "+10", 720, "small")],
               "draw": svg("lrh2.svg", ""), "label": "Cleanup rule and the cleanup loop."})
sheets.append({"place": [{"h": "TRW", "x": 60, "y": 50, "w": 700, "level": 3}, B("TRW.0", 60, "+8", 700), B("TRW.1", 60, "+14", 700),
                         {"h": "OSS", "x": 820, "y": 50, "w": 720, "level": 3}, B("OSS.0", 820, "+8", 720), B("OSS.1", 820, "+14", 720)],
               "draw": "", "label": "Trapping Rain Water and Online Stock Span."})
sheets[-1]["draw"] = None
sheets.append({"place": [{"h": "SSM", "x": 60, "y": 50, "w": 1480, "level": 3}, B("SSM.0", 60, "+8", 1100), B("SSM.1", 60, "+16", 1480, "cols2")],
               "draw": "", "label": "Sum of Subarray Minimums."})
sheets[-1]["draw"] = None

# ── queue ────────────────────────────────────────────────────────────────
q = ['<g class="rough"><rect class="frame" x="900" y="170" width="460" height="110" rx="14"/></g>',
     boxes([(930, "pop", "9", ""), (1070, "bar", "6", ""), (1210, "bar", "4", "")], 190, h=70, w=120),
     arrow("M926 225 H 830", "arr t"), t(860, 320, "front pop", "tag", "middle", 26),
     arrow("M1450 205 H 1366", "arr"), arrow("M1366 250 H 1450", "arr s"), t(1410, 320, "back pop", "tag s", "middle", 26)]
sheets.append({"place": [H("Q"), B("Q.0", 60, 130, 740), B("Q.2", 60, "+14", 740), B("Q.3", 60, "+10", 740, "box"),
                         B("Q.4", 60, "+14", 740), B("Q.5", 860, 420, 680), B("Q.6", 60, "+14", 740)],
               "draw": svg("q.svg", "\n".join(q)), "covers": ["Q.1"],
               "label": "A deque 9, 6, 4. The front exit drops the answer once it has gone out; the back exit drops dominated values, like a stack."})
q1 = ['<g class="rough"><rect class="frame" x="1130" y="170" width="380" height="110" rx="14" style="stroke:var(--sage);stroke-width:2.4"/></g>',
      boxes([(880, "gone", "1", ""), (1000, "gone", "3", ""), (1150, "gone", "-1", ""), (1270, "gone", "-3", ""), (1390, "pop", "5", "")], 190, h=70, w=105),
      t(1320, 160, "window, k = 3", "tag s", "middle", 24), t(990, 320, "front: index left the window", "tag", "middle", 22),
      t(1270, 320, "back: dominated", "tag", "middle", 22)]
sheets.append({"place": [H("Q1"), B("Q1.0", 60, 130, 700), B("Q1.1", 60, "+12", 700), B("Q1.3", 60, "+20", 1000, mark=["dq[0] <= i-k"]),
                         B("Q1.4", 1100, 420, 440, "note card-paper"), RC("fixed-size window max or min", "monotonic deque", 1100, 560, 440)],
               "draw": svg("q1.svg", "\n".join(q1)), "covers": ["Q1.2"],
               "label": "Window of width 3 over 1, 3, -1, -3, 5. Indexes 0 and 1 have left the window; the 5 dominates -1 and -3; the front holds 5."})
pts = [(900, 560), (1040, 400), (1180, 480), (1320, 320), (1460, 240)]
q2 = ['<g class="rough"><path class="arr" style="stroke:var(--soft)" d="M' + " L ".join(f"{x} {y}" for x, y in pts) + '"/>',
      '<path class="arr t dash" d="M860 480 H 1500"/></g>']
for i, (x, y) in enumerate(pts):
    cls = "pop" if i == 2 else ("wall" if i == 4 else "bar")
    q2.append(f'<g class="rough"><circle class="{cls}" cx="{x}" cy="{y}" r="22"/></g>')
    q2.append(t(x, y + 9, [0, 2, 1, 3, 4][i], "val", "middle", 24))
    q2.append(t(x, 620, i, "lbl", "middle"))
q2 += [t(1500, 470, "P[j] &lt;= P[i] - K", "mono", "end"), t(1180, 530, "front", "tag s", "middle", 24), t(1460, 200, "i", "tag", "middle"),
       '<g class="rough"><path class="arr s" d="M1182 660 q0 14 14 14 H 1306 q14 0 14 12 q0 -12 14 -12 H 1444 q14 0 14 -14"/></g>',
       t(1320, 720, "len 2", "tag s", "middle", 24), t(860, 200, "P", "lbl")]
sheets.append({"place": [H("Q2"), B("Q2.0", 60, 130, 720), B("Q2.1", 60, "+10", 720), B("Q2.2", 60, "+12", 720), B("Q2.3", 60, "+12", 720),
                         SAY('"grow until valid, then shrink"', 60, "+24", 600, think=True)],
               "draw": svg("q2a.svg", "\n".join(q2)), "covers": ["Q2.4"],
               "label": "Prefixes 0, 2, 1, 3, 4 for K = 3. At end i = 4 the front start index 2 clears the threshold, giving length 2."})
sheets.append({"place": [H("Q2"), B("Q2.5", 60, 130, 720), B("Q2.6", 60, "+12", 720, "box"), B("Q2.7", 60, "+16", 720),
                         B("Q2.8", 820, 130, 720), B("Q2.9", 820, "+10", 720, "small"), B("Q2.10", 820, "+14", 720, "small"),
                         B("Q2.11", 820, "+24", 440, "note card-paper"), RC("signed numbers and shortest valid subarray", "prefix-sum deque", 1290, "+24", 250) | {"col": 820, "y": "="}],
               "draw": svg("q2b.svg", ""), "label": "The two removals, the trace, and the code."})
q3 = boxes([(840, "bar", "10", ""), (980, "pop", "12", ""), (1120, "bar", "2", ""), (1260, "wall", "17", ""), (1400, "gone", "", "")], 520, h=70, w=110)
q3 += "\n" + "\n".join([t(895 + k * 140, 620, k, "lbl", "middle") for k in range(5)] + [t(800, 562, "dp", "lbl", "end"),
       '<g class="rough"><rect class="frame" x="966" y="506" width="278" height="98" rx="12" style="fill:none;stroke:var(--sage);stroke-width:2.4"/></g>',
       t(1105, 496, "last k indices", "tag s", "middle", 22), arrow("M1035 600 C 1080 680, 1260 680, 1312 596", "arr s"), t(1180, 700, "best dp[j]", "tag s", "middle", 24)])
sheets.append({"place": [H("Q3"), B("Q3.0", 60, 130, 720), B("Q3.1", 60, "+12", 720), B("Q3.2", 60, "+12", 720), B("Q3.3", 60, "+12", 720, "box"),
                         B("Q3.4", 60, "+12", 720), B("Q3.5", 60, "+10", 720), B("Q3.6", 60, "+10", 720),
                         SAY('"dp[i] = best sum using indices 0..i,"', 840, 130, 680, think=True), B("Q3.7", 840, 260, 700)],
               "draw": svg("q3a.svg", q3), "covers": ["Q3.8"],
               "label": "dp 10, 12, 2 then 17 at index 3: the largest dp in the last k = 2 indices is 12, so dp[3] extends it."})
sheets.append({"place": [H("Q3"), B("Q3.9", 60, 130, 720), B("Q3.10", 60, "+14", 720, "box"), B("Q3.11", 820, 130, 720, mark=["dp[dq[0]] > 0"]),
                         B("Q3.12", 820, "+24", 440, "note card-paper"), RC("DP needs best value in last `k` indexes", "deque as transition optimizer", 1290, "+24", 250) | {"col": 820, "y": "="}],
               "draw": svg("q3b.svg", ""), "label": "The deque's two exits on dp, and the code."})
sheets.append({"place": [H("QP"), {"h": "SWM", "x": 60, "y": 118, "w": 700, "level": 3}, B("SWM.0", 60, "+8", 700), B("SWM.1", 60, "+14", 700),
                         {"h": "SSK", "x": 820, "y": 118, "w": 720, "level": 3}, B("SSK.0", 820, "+8", 720), B("SSK.1", 820, "+14", 720, "small")],
               "draw": svg("qp.svg", ""), "label": "Sliding Window Maximum and Shortest Subarray With Sum At Least K."})
sheets.append({"place": [{"h": "CSS", "x": 60, "y": 50, "w": 900, "level": 3}, B("CSS.0", 60, "+8", 900), B("CSS.1", 60, "+14", 900)],
               "draw": svg("qp2.svg", ""), "label": "Constrained Subsequence Sum."})

am = []
for k in range(6):
    x = 120 + k * 90
    am += [f'<g class="rough"><rect class="bar" x="{x}" y="620" width="64" height="56" rx="6"/></g>', t(x + 32, 657, k, "val", "middle", 24),
           arrow(f"M{x+22} 600 V 618", "arr s"), arrow(f"M{x+42} 680 V 708", "arr t")]
am += [t(380, 590, "inserted once", "tag s", "middle", 24), t(380, 740, "removed at most once", "tag", "middle", 24)]
sheets.append({"place": [H("AM", w=640), B("AM.0", 60, 130, 640), B("AM.1", 60, "+12", 640), B("AM.2", 60, "+10", 640, "box"), B("AM.3", 60, "+12", 640),
                         {"h": "DS", "x": 760, "y": 36, "w": 780}, B("DS.0", 760, 130, 780), B("DS.1", 760, "+16", 780)],
               "draw": svg("am.svg", "\n".join(am)), "label": "Each index is inserted once and removed at most once."})

for sh in sheets:
    if sh.get("draw") is None: sh.pop("draw")
spec = json.loads((HERE / "monotonic-stack-queue-recreated.json").read_text())
spec["sheets"] = sheets
(HERE / "monotonic-stack-queue-recreated.json").write_text(json.dumps(spec, indent=1, ensure_ascii=False))
print("sheets:", len(sheets))
