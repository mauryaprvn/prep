#!/usr/bin/env python3
"""Generate frame-fields-from-sample-cuts.svg for
markdown/dsa/stack-queue-staff-interview-prep-go.md.

Usage:
    /opt/homebrew/bin/python3 scripts/stack-frame-cut-figure.py
"""
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "markdown/dsa/assets/stack-queue-staff-interview-prep-go/frame-fields-from-sample-cuts.svg"

INK = "#44403c"
INK_DARK = "#292524"
MUTED = "#78716c"
RULE = "#d6d3d1"
PANEL = "#f5f5f4"
SAGE_BG = "#edf3ee"
SAGE_ST = "#506b56"
BLUE_BG = "#e9f0f7"
BLUE_ST = "#4a6b8a"
TERRA_BG = "#fdf0ea"
TERRA_ST = "#c96f4a"
OPENER_BG = "#6b6560"

STYLE = """
  text { white-space: pre; font-family: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; fill: #44403c; }
  .h { font-size: 17px; font-weight: 600; fill: #44403c; }
  .sub { font-size: 13px; fill: #78716c; }
  .col { font-size: 12.5px; font-weight: 700; fill: #44403c; }
  .col-s { font-size: 11px; fill: #78716c; }
  .pname { font-size: 12.5px; font-weight: 700; fill: #44403c; }
  .mono { font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 13px; fill: #292524; }
  .mono-f { font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 13px; fill: #a8a29e; }
  .note-s { font-size: 10.5px; fill: #78716c; }
  .tile-s { font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 12.5px; font-weight: 600; fill: #3f5745; text-anchor: middle; dominant-baseline: central; }
  .tile-b { font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 12.5px; font-weight: 600; fill: #35516b; text-anchor: middle; dominant-baseline: central; }
  .tile-t { font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 12.5px; font-weight: 600; fill: #9a4d30; text-anchor: middle; dominant-baseline: central; }
  .tile-o { font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 13px; font-weight: 700; fill: #ffffff; text-anchor: middle; dominant-baseline: central; }
  .fold { font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 12.5px; fill: #44403c; }
  .esc-h { font-size: 12.5px; font-weight: 700; fill: #44403c; }
  .esc-s { font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 11.5px; fill: #57534e; }
  .badge-t { font-size: 12px; font-weight: 700; fill: #ffffff; text-anchor: middle; dominant-baseline: central; }
"""


def build():
    W, H = 1200, 636
    el = []

    def rect(x, y, w, h, fill="#ffffff", stroke=RULE, sw=1.4, rx=6, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        el.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}/>')

    def line(x1, y1, x2, y2, stroke=RULE, sw=1.2, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        el.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{stroke}" stroke-width="{sw}"{d}/>')

    def text(x, y, s, cls="mono", anchor=None):
        a = f' text-anchor="{anchor}"' if anchor else ""
        el.append(f'<text class="{cls}" x="{x:.1f}" y="{y:.1f}"{a}>{escape(s)}</text>')

    def badge(cx, cy, n):
        el.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="11.5" fill="{INK_DARK}" stroke="#ffffff" stroke-width="2"/>')
        el.append(f'<text class="badge-t" x="{cx:.1f}" y="{cy:.1f}">{n}</text>')

    def chip(x, y, w, h, label, kind):
        cfg = {
            "s": (SAGE_BG, SAGE_ST, "tile-s"),
            "b": (BLUE_BG, BLUE_ST, "tile-b"),
            "t": (TERRA_BG, TERRA_ST, "tile-t"),
            "o": (OPENER_BG, OPENER_BG, "tile-o"),
        }
        bg, st, tc = cfg[kind]
        rect(x, y, w, h, fill=bg, stroke=st, sw=1.5, rx=5)
        text(x + w / 2, y + h / 2, label, tc)

    text(40, 36, "Deriving Frame Fields by Cutting Example 1 at Every Opener", "h")
    text(40, 58, "Green and blue tiles match the struct fields inside one saved slice; terracotta is the active inner level.", "sub")

    C1 = 40
    C2 = 278
    C3 = 650
    C4 = 900

    hy = 98
    headers = [
        (C1, 1, "Stop at an inner closer", "active prefix | rest"),
        (C2, 2, "Cut at every opener", "saved slices  |  active cur"),
        (C3, 3, "Read one saved slice", "type frame struct"),
        (C4, 4, "Fold on closer", "pop + combine"),
    ]
    for cx, num, title, sub in headers:
        badge(cx + 12, hy, num)
        text(cx + 30, hy - 1, title, "col")
        text(cx + 30, hy + 15, sub, "col-s")

    line(40, 124, 1160, 124, stroke=RULE, sw=1.4)
    for gx in (C2 - 16, C3 - 16, C4 - 16):
        line(gx, 86, gx, 534, stroke="#e7e5e4", sw=1.1)

    rows = [
        (
            "LC 394  Decode String",
            "3[a2[c", "]]", None,
            [("\"\"", "s", 34), ("3", "b", 26), ("[", "o", 22), ("\"a\"", "s", 36), ("2", "b", 26), ("[", "o", 22), ("\"c\"", "t", 42)],
            [("prev []byte", "s", 104), ("k int", "b", 76)],
            "prev + repeat(cur, k)",
        ),
        (
            "LC 224  Basic Calculator",
            "10-(2+(3-1", "))", None,
            [("10", "s", 34), ("'-'", "b", 34), ("(", "o", 22), ("2", "s", 28), ("'+'", "b", 34), ("(", "o", 22), ("3-1", "t", 46)],
            [("sum int", "s", 92), ("sign int", "b", 88)],
            "sum + sign * cur",
        ),
        (
            "LC 856  Paren Score",
            "(()(()", "))", "inner () collapsed to 1",
            [("0", "s", 34), ("(", "o", 22), ("1", "s", 34), ("(", "o", 22), ("1", "t", 38)],
            [("score int", "s", 116)],
            "score + max(1, 2*cur)",
        ),
        (
            "LC 1190  Reverse Parens",
            "(u(love", ")i)", None,
            [("\"\"", "s", 34), ("(", "o", 22), ("\"u\"", "s", 38), ("(", "o", 22), ("\"love\"", "t", 64)],
            [("buf []byte", "s", 116)],
            "buf + reverse(cur)",
        ),
        (
            "LC 1106  Boolean Expr",
            "&(t,|(f,t", "))", None,
            [("'&'", "b", 34), ("(", "o", 22), ("[t]", "s", 40), ("'|'", "b", 34), ("(", "o", 22), ("[f,t]", "t", 54)],
            [("op byte", "b", 84), ("vals []bool", "s", 102)],
            "eval(op, vals) -> parent",
        ),
    ]

    top_y = 138
    pitch = 79

    for r_idx, (name, pref, rest, sub_note, tiles, fields, fold) in enumerate(rows):
        y = top_y + r_idx * pitch
        if r_idx > 0:
            line(40, y - 8, 1160, y - 8, stroke="#e7e5e4", sw=1)

        text(C1, y + 17, name, "pname")
        text(C1, y + 41, pref, "mono")
        px_rest = C1 + len(pref) * 7.85
        text(px_rest, y + 41, rest, "mono-f")
        line(C1, y + 47, px_rest - 2, y + 47, stroke=TERRA_ST, sw=1.6)
        if sub_note:
            text(C1, y + 61, sub_note, "note-s")

        tx = C2
        ty = y + 14
        th = 34
        for lbl, kind, tw in tiles:
            if kind == "o":
                cx_cut = tx + tw / 2
                line(cx_cut, y + 2, cx_cut, y + 58, stroke=MUTED, sw=1.4, dash="4 3")
                chip(tx, ty + 3, tw, th - 6, lbl, "o")
                tx += tw + 9
            else:
                chip(tx, ty, tw, th, lbl, kind)
                tx += tw + 6

        fx = C3
        fw_total = sum(w for _, _, w in fields) + (len(fields) - 1) * 8 + 16
        rect(fx, y + 9, fw_total, 44, fill=PANEL, stroke=RULE, sw=1.3, rx=7)
        cx_f = fx + 8
        for flbl, fkind, fw in fields:
            chip(cx_f, y + 15, fw, 32, flbl, fkind)
            cx_f += fw + 8

        text(C4, y + 36, fold, "fold")

    line(40, 542, 1160, 542, stroke=RULE, sw=1.4)

    # Box (5): Raw token stack
    rect(40, 556, 545, 62, fill=PANEL, stroke=RULE, sw=1.3, rx=8)
    badge(62, 587, 5)
    text(84, 579, "Escape hatch A: raw token stack (no struct)", "esc-h")
    text(84, 601, "push '(' or '[' marker -> on closer, pop to marker & push result", "esc-s")

    # Box (6): Recursive parse(s, &i)
    rect(615, 556, 545, 62, fill=SAGE_BG, stroke=SAGE_ST, sw=1.3, rx=8)
    badge(637, 587, 6)
    text(659, 579, "Escape hatch B: recursive parse(s, &i) (no manual stack)", "esc-h")
    text(659, 601, "call parse(s, i) on opener, return on closer -> call stack saves", "esc-s")

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" xml:space="preserve" width="{W}" height="{H}" '
        f'viewBox="0 0 {W} {H}" role="img" aria-labelledby="title desc">',
        '  <title id="title">Deriving Frame Fields by Cutting Example 1 at Every Opener</title>',
        '  <desc id="desc">Five nested stack problems cut at every opener before a closer, mapping saved chunks directly to frame struct fields and close-time fold rules, plus two interview escape hatches.</desc>',
        "  <defs>",
        f"    <style>{STYLE}</style>",
        "  </defs>",
        *[f"  {e}" for e in el],
        "</svg>",
    ]
    OUT.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    build()
