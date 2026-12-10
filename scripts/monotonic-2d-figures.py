#!/usr/bin/env python3
"""Generate the 10 visual 2D-staircase SVGs for
markdown/dsa/monotonic-stack-queue-2d-visual-guide.md.

Uses the DSA visual palette (warm stone, terracotta, sage, taupe, dark ink
numbered callout badges) at 1200px landscape width.

Usage:
    /opt/homebrew/bin/python3 scripts/monotonic-2d-figures.py
"""
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "markdown/dsa/assets/monotonic-stack-queue-2d-visual-guide"
OUT.mkdir(parents=True, exist_ok=True)

INK = "#44403c"
INK_DARK = "#292524"
MUTED = "#78716c"
SUB = "#57534e"
RULE = "#d6d3d1"
GRID = "#e7e5e4"
PANEL = "#f5f5f4"
PANEL_STROKE = "#a8a29e"
TERRA = "#c96f4a"
TERRA_D = "#9a4d30"
TERRA_BG = "#fdf0ea"
SAGE = "#6f8c75"
SAGE_D = "#506b56"
SAGE_BG = "#edf3ee"
SAGE_T = "#3f5745"

STYLE = """
  text { white-space: pre; font-family: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; fill: #44403c; }
  .h { font-size: 17px; font-weight: 600; fill: #44403c; }
  .sub { font-size: 13px; fill: #78716c; }
  .band { font-size: 12px; font-weight: 700; letter-spacing: 0.7px; fill: #57534e; }
  .lab { font-size: 13px; fill: #57534e; }
  .lab-b { font-size: 13px; font-weight: 600; fill: #44403c; }
  .small { font-size: 11.5px; fill: #78716c; }
  .mono { font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 12.5px; fill: #44403c; }
  .mono-b { font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 12.5px; font-weight: 700; fill: #292524; }
  .mono-m { font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 11.5px; fill: #78716c; }
  .mono-t { font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 12.5px; font-weight: 600; fill: #9a4d30; }
  .mono-s { font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 12.5px; font-weight: 600; fill: #3f5745; }
  .res { font-size: 13px; font-weight: 700; fill: #9a4d30; }
  .ok { font-size: 13px; font-weight: 700; fill: #3f5745; }
  .badge-t { font-size: 12px; font-weight: 700; fill: #ffffff; text-anchor: middle; dominant-baseline: central; }
"""

DEFS = """  <defs>
    <marker id="ah" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0 1 L9 5 L0 9 z" fill="#78716c"/>
    </marker>
    <marker id="aht" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0 1 L9 5 L0 9 z" fill="#9a4d30"/>
    </marker>
    <marker id="ahs" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0 1 L9 5 L0 9 z" fill="#506b56"/>
    </marker>
    <marker id="ahk" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0 1 L9 5 L0 9 z" fill="#44403c"/>
    </marker>
  </defs>"""


class Canvas:
    def __init__(self, name, h, title, sub, desc):
        self.name = name
        self.w = 1200
        self.h = h
        self.title = title
        self.sub = sub
        self.desc = desc
        self.el = []
        self.text(40, 36, title, "h")
        self.text(40, 58, sub, "sub")

    def rect(self, x, y, w, h, fill="#ffffff", stroke=PANEL_STROKE, sw=1.5, rx=6, dash=None, opacity=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        op = f' fill-opacity="{opacity}"' if opacity is not None else ""
        self.el.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}{op}/>'
        )

    def line(self, x1, y1, x2, y2, stroke=RULE, sw=1.5, dash=None, marker=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        m = f' marker-end="url(#{marker})"' if marker else ""
        self.el.append(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
            f'stroke="{stroke}" stroke-width="{sw}"{d}{m}/>'
        )

    def path(self, d, stroke=INK, sw=2, fill="none", dash=None, marker=None):
        da = f' stroke-dasharray="{dash}"' if dash else ""
        m = f' marker-end="url(#{marker})"' if marker else ""
        self.el.append(f'<path d="{d}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{da}{m}/>')

    def circle(self, cx, cy, r, fill="#ffffff", stroke=INK, sw=2, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.el.append(
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}/>'
        )

    def text(self, x, y, s, cls="lab", anchor=None, size=None, fill=None, weight=None):
        attrs = [f'class="{cls}"', f'x="{x:.1f}"', f'y="{y:.1f}"']
        if anchor:
            attrs.append(f'text-anchor="{anchor}"')
        if size:
            attrs.append(f'font-size="{size}"')
        if fill:
            attrs.append(f'fill="{fill}"')
        if weight:
            attrs.append(f'font-weight="{weight}"')
        self.el.append(f'<text {" ".join(attrs)}>{escape(str(s))}</text>')

    def badge(self, cx, cy, n):
        self.el.append(
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="11.5" fill="{INK_DARK}" stroke="#ffffff" stroke-width="2"/>'
        )
        self.el.append(f'<text class="badge-t" x="{cx:.1f}" y="{cy:.1f}">{n}</text>')

    def dot_alive(self, cx, cy, label=None, dy=-14, dx=0, anchor="middle", cls="mono-s"):
        self.circle(cx, cy, 7, fill=SAGE, stroke=SAGE_D, sw=2)
        if label:
            self.text(cx + dx, cy + dy, label, cls, anchor=anchor)

    def dot_new(self, cx, cy, label=None, dy=-15, dx=0, anchor="middle", cls="mono-t"):
        self.circle(cx, cy, 8, fill=TERRA, stroke=TERRA_D, sw=2.5)
        if label:
            self.text(cx + dx, cy + dy, label, cls, anchor=anchor)

    def dot_killed(self, cx, cy, label=None, dy=18, dx=0, anchor="middle"):
        self.circle(cx, cy, 7, fill="#ffffff", stroke=PANEL_STROKE, sw=1.5, dash="3 2")
        self.line(cx - 4.5, cy - 4.5, cx + 4.5, cy + 4.5, stroke=TERRA_D, sw=2)
        self.line(cx + 4.5, cy - 4.5, cx - 4.5, cy + 4.5, stroke=TERRA_D, sw=2)
        if label:
            self.text(cx + dx, cy + dy, label, "mono-m", anchor=anchor)

    def dot_neutral(self, cx, cy, label=None, dy=-14, dx=0, anchor="middle"):
        self.circle(cx, cy, 6.5, fill="#ffffff", stroke=PANEL_STROKE, sw=1.8)
        if label:
            self.text(cx + dx, cy + dy, label, "mono-m", anchor=anchor)

    def axes(self, x0, y0, w, h, x_labels, y_ticks, x_title="idx", y_title="val", pad_l=34, pad_r=48):
        """Draw crisp 2D axes with non-overlapping tick and axis titles."""
        yb = y0 + h
        self.line(x0, yb, x0 + w + 10, yb, stroke=MUTED, sw=1.6, marker="ah")
        self.line(x0, yb, x0, y0 - 8, stroke=MUTED, sw=1.6, marker="ah")
        # Place x_title clear of rightmost tick label
        self.text(x0 + w + 10, yb + 18, x_title, "small", anchor="end")
        # Place y_title left of top of y-axis, clear of band header
        self.text(x0 - 8, y0 - 1, y_title, "small", anchor="end")

        ymin, ymax = y_ticks[0], y_ticks[-1]
        n = len(x_labels)
        step_x = (w - pad_l - pad_r) / max(1, n - 1) if n > 1 else 0

        def px(idx):
            return x0 + pad_l + idx * step_x

        def py(val):
            return yb - 16 - (val - ymin) / max(1e-6, ymax - ymin) * (h - 32)

        for yt in y_ticks:
            yy = py(yt)
            self.line(x0 + 1, yy, x0 + w, yy, stroke=GRID, sw=1)
            self.text(x0 - 8, yy + 4, str(yt), "mono-m", anchor="end")

        for i, xl in enumerate(x_labels):
            xx = px(i)
            self.line(xx, yb, xx, yb + 4, stroke=MUTED, sw=1.2)
            self.text(xx, yb + 18, str(xl), "mono-m", anchor="middle")

        return px, py

    def code_box(self, x, y, w, lines, title=None, line_h=24, pad_y=14):
        top_extra = 22 if title else 0
        h = pad_y * 2 + top_extra + len(lines) * line_h
        self.rect(x, y, w, h, fill=PANEL, stroke=RULE, sw=1.2, rx=7)
        if title:
            self.text(x + 14, y + 20, title, "band")
        for idx, (bnum, code, cls) in enumerate(lines):
            ly = y + pad_y + top_extra + idx * line_h + 14
            tx = x + 40 if any(b is not None for b, _, _ in lines) else x + 14
            if bnum is not None:
                self.badge(x + 20, ly - 4, bnum)
            self.text(tx, ly, code, cls)
        return h

    def save(self):
        out = [
            f'<svg xmlns="http://www.w3.org/2000/svg" xml:space="preserve" width="{self.w}" height="{self.h}" '
            f'viewBox="0 0 {self.w} {self.h}" role="img" aria-labelledby="title desc">',
            f'  <title id="title">{escape(self.title)}</title>',
            f'  <desc id="desc">{escape(self.desc)}</desc>',
            "  <defs>",
            f"    <style>{STYLE}</style>",
            DEFS.replace("  <defs>\n", "").replace("\n  </defs>", ""),
            "  </defs>",
            *[f"  {e}" for e in self.el],
            "</svg>",
        ]
        path = OUT / f"{self.name}.svg"
        path.write_text("\n".join(out) + "\n", encoding="utf-8")
        print(f"wrote {path.relative_to(ROOT)}")


# ===================================================================== FIG 01
def fig_01_dominance():
    c = Canvas(
        "m2d-01-dominance-staircase",
        448,
        "2D Dominance Staircase on [7, 4, 2, 5, 3]",
        "Older weaker dots fall inside the newcomer's kill zone. Survivors form a monotonic staircase.",
        "Two 2D plots of index vs value showing dominance elimination and the resulting staircase.",
    )
    # Left panel
    c.text(40, 92, "STEP i = 3: (3, 5) ARRIVES", "band")
    px, py = c.axes(85, 122, 465, 248, ["0", "1", "2", "3", "4"], [0, 2, 4, 6, 8], x_title="idx", y_title="val")

    yb = 122 + 248
    c.rect(86, py(5), px(3) - 86, yb - py(5), fill=TERRA_BG, stroke=TERRA, sw=1.3, rx=0, dash="5 4", opacity=0.85)
    c.text(px(1.35), py(0.6), "kill zone (older & <= 5)", "res", anchor="middle", size=12)

    c.dot_alive(px(0), py(7), "(0, 7)", dy=-13)
    c.dot_killed(px(1), py(4), "(1, 4)", dy=-13)
    c.dot_killed(px(2), py(2), "(2, 2)", dy=18)
    c.dot_new(px(3), py(5), "(3, 5)", dy=-15)
    c.dot_neutral(px(4), py(3), "(4, 3)", dy=-13)

    c.path(f"M {px(3)-9:.1f},{py(5)+5:.1f} Q {px(2.5):.1f},{py(3.5):.1f} {px(2)+9:.1f},{py(2)-5:.1f}", stroke=TERRA_D, sw=1.6, dash="4 3", marker="aht")
    c.path(f"M {px(3)-10:.1f},{py(5)+2:.1f} Q {px(2):.1f},{py(4.8):.1f} {px(1)+10:.1f},{py(4)+1:.1f}", stroke=TERRA_D, sw=1.6, dash="4 3", marker="aht")

    c.badge(px(3) + 26, py(5) + 4, 1)
    c.badge(px(0.5), py(2.8), 2)

    c.line(585, 92, 585, 420, stroke=RULE, sw=1.2)

    # Right panel
    c.text(620, 92, "AFTER i = 4: SURVIVING STAIRCASE", "band")
    px2, py2 = c.axes(665, 122, 490, 248, ["0", "1", "2", "3", "4"], [0, 2, 4, 6, 8], x_title="idx", y_title="val")

    c.path(f"M {px2(0):.1f},{py2(7):.1f} L {px2(3):.1f},{py2(5):.1f} L {px2(4):.1f},{py2(3):.1f}", stroke=SAGE_D, sw=2.6)
    c.dot_killed(px2(1), py2(4))
    c.dot_killed(px2(2), py2(2))
    c.dot_alive(px2(0), py2(7), "(0, 7)", dy=-17)
    c.dot_alive(px2(3), py2(5), "(3, 5)", dy=-14)
    c.dot_alive(px2(4), py2(3), "(4, 3)", dy=-19)

    c.circle(px2(0), py2(7), 15, fill="none", stroke=SAGE_D, sw=1.8, dash="4 3")
    c.circle(px2(4), py2(3), 15, fill="none", stroke=TERRA_D, sw=1.8, dash="4 3")

    # Place labels well clear of staircase line
    c.text(px2(0) + 14, py2(7) + 32, "left end (front)", "ok", size=12)
    c.text(px2(0) + 14, py2(7) + 47, "oldest & strongest", "small")

    c.text(px2(4) - 10, py2(3) + 32, "right end (top)", "res", anchor="end", size=12)
    c.text(px2(4) - 10, py2(3) + 47, "newest & weakest", "small", anchor="end")

    c.badge(px2(1.75), py2(6.5), 3)
    c.badge(px2(4) + 27, py2(3) + 2, 4)
    c.badge(px2(0) + 34, py2(7) - 14, 5)

    # Bottom right dominance-failure inset
    c.rect(620, 396, 540, 38, fill=PANEL, stroke=RULE, sw=1.2, rx=6)
    c.badge(640, 415, 6)
    c.text(662, 420, "No dominance -> no staircase: median([4, 2, 5]) = 4 (4 cannot be deleted)", "lab", size=12.5)

    # Bottom left legend
    c.dot_alive(52, 415)
    c.text(68, 419, "survivor", "small")
    c.dot_new(152, 415)
    c.text(168, 419, "new arrival", "small")
    c.dot_killed(270, 415)
    c.text(286, 419, "dominated (deleted)", "small")

    c.save()


# ===================================================================== FIG 02
def fig_02_direction():
    c = Canvas(
        "m2d-02-direction-compass",
        458,
        "Increasing vs Decreasing: Stronger on Left, Weaker on Right",
        "Ask one question: does a bigger value win or does a smaller value win?",
        "Side-by-side comparison of downward decreasing staircase when bigger wins and upward increasing staircase when smaller wins.",
    )
    c.line(600, 88, 600, 435, stroke=RULE, sw=1.2)

    # LEFT: BIGGER WINS -> DECREASING
    c.text(40, 95, "BIGGER WINS  ->  DECREASING STAIRCASE", "band")
    px, py = c.axes(85, 126, 470, 198, ["0", "1", "2", "3", "4"], [0, 2, 4, 6, 8], x_title="idx", y_title="val")
    yb = 324
    c.rect(86, py(5), px(3) - 86, yb - py(5), fill=TERRA_BG, stroke=TERRA, sw=1.2, rx=0, dash="5 4", opacity=0.8)
    c.text(px(1.3), py(0.8), "kill zone: smaller", "res", anchor="middle", size=12)

    c.path(f"M {px(0):.1f},{py(7):.1f} L {px(3):.1f},{py(5):.1f} L {px(4):.1f},{py(3):.1f}", stroke=SAGE_D, sw=2.5)
    c.dot_alive(px(0), py(7), "7", dy=-13)
    c.dot_killed(px(1), py(4), "4", dy=-12)
    c.dot_killed(px(2), py(2), "2", dy=17)
    c.dot_new(px(3), py(5), "5", dy=-14)
    c.dot_alive(px(4), py(3), "3", dy=-13)

    c.badge(px(1.5), py(3.2), 1)
    c.badge(px(3.55), py(4.6), 2)

    c.code_box(
        45, 354, 515,
        [
            (1, "for len(st) > 0 && a[top] < a[i] { pop }", "mono-t"),
            (2, "left -> right:  7  >  5  >  3   (strongest -> weakest)", "mono-s"),
        ],
        line_h=24, pad_y=10,
    )
    c.text(45, 438, "Next/Prev Greater · Daily Temp · Rain Water · Window Max · DP Max", "small")

    # RIGHT: SMALLER WINS -> INCREASING
    c.text(640, 95, "SMALLER WINS  ->  INCREASING STAIRCASE", "band")
    px2, py2 = c.axes(685, 126, 470, 198, ["0", "1", "2", "3", "4", "5"], [0, 2, 4, 6, 8], x_title="idx", y_title="val")
    c.rect(686, 128, px2(4) - 686, py2(2) - 128, fill=TERRA_BG, stroke=TERRA, sw=1.2, rx=0, dash="5 4", opacity=0.8)
    c.text(px2(1.9), py2(7.1), "kill zone: taller", "res", anchor="middle", size=12)

    c.path(f"M {px2(1):.1f},{py2(1):.1f} L {px2(4):.1f},{py2(2):.1f} L {px2(5):.1f},{py2(3):.1f}", stroke=SAGE_D, sw=2.5)
    c.dot_killed(px2(0), py2(2), "2", dy=-12)
    c.dot_alive(px2(1), py2(1), "1", dy=18)
    c.dot_killed(px2(2), py2(5), "5", dy=-12)
    c.dot_killed(px2(3), py2(6), "6", dy=-12)
    c.dot_new(px2(4), py2(2), "2", dy=18)
    c.dot_alive(px2(5), py2(3), "3", dy=-13)

    c.badge(px2(2.5), py2(3.6), 3)
    c.badge(px2(4.55), py2(1.3), 4)

    c.code_box(
        645, 354, 515,
        [
            (3, "for len(st) > 0 && a[top] > a[i] { pop }", "mono-t"),
            (4, "left -> right:  1  <  2  <  3   (strongest -> weakest)", "mono-s"),
        ],
        line_h=24, pad_y=10,
    )
    c.text(645, 438, "Next/Prev Smaller · Histogram · Subarray Mins · Window Min · LC 862 · LC 402", "small")

    c.save()


# ===================================================================== FIG 03
def fig_03_blueprint():
    c = Canvas(
        "m2d-03-graph-to-code-blueprint",
        545,
        "Graph-to-Code Swiss Knife: Six Visual Signals",
        "Every geometric event on the 2D staircase maps to one fixed line of the loop.",
        "Unified 2D staircase diagram annotated 1 through 6 paired with the 6-line Go template bearing matching badges.",
    )
    c.text(40, 92, "2D STAIRCASE EVENTS", "band")
    px, py = c.axes(85, 122, 540, 300, ["0", "1", "2", "3", "4", "5"], [0, 2, 4, 6, 8], x_title="idx", y_title="val")
    yb = 422

    wall_x = px(0.55)
    c.rect(wall_x, 124, px(5.35) - wall_x, yb - 124, fill=SAGE_BG, stroke="none", rx=0, opacity=0.55)
    c.line(wall_x, 122, wall_x, yb, stroke=SAGE_D, sw=2.2, dash="6 4")
    c.text(wall_x + 6, 138, "left cutoff (deque)", "ok", size=11.5)

    c.rect(px(3.55), py(3), px(5) - px(3.55), yb - py(3), fill=TERRA_BG, stroke=TERRA, sw=1.3, rx=0, dash="5 4", opacity=0.85)

    c.path(f"M {px(1):.1f},{py(6):.1f} L {px(3):.1f},{py(4):.1f} L {px(5):.1f},{py(3):.1f}", stroke=SAGE_D, sw=2.6)

    c.dot_killed(px(0), py(7), "(0,7)", dy=-13)
    c.circle(px(1), py(6), 14, fill="none", stroke=SAGE_D, sw=1.8, dash="3 2")
    c.dot_alive(px(1), py(6), "(1,6)", dy=-17)
    c.dot_alive(px(3), py(4), "(3,4)", dy=-15)
    c.dot_killed(px(4), py(2), "(4,2)", dy=18)
    c.dot_new(px(5), py(3), "(5,3)", dy=-15)

    c.badge(wall_x, py(7) + 4, 1)
    c.path(f"M {px(5)-9:.1f},{py(3)+4:.1f} L {px(4)+9:.1f},{py(2)-3:.1f}", stroke=TERRA_D, sw=1.8, marker="aht")
    c.badge(px(4.68), py(1.3), 2)

    c.path(f"M {px(3):.1f},{py(0.65):.1f} L {px(5):.1f},{py(0.65):.1f}", stroke=TERRA_D, sw=2, marker="aht")
    c.line(px(3), py(4) + 10, px(3), py(0.65), stroke=TERRA, sw=1, dash="3 3")
    c.line(px(5), py(3) + 10, px(5), py(0.65), stroke=TERRA, sw=1, dash="3 3")
    c.badge(px(4), py(0.65), 3)

    c.path(f"M {px(5)-6:.1f},{py(3)-10:.1f} Q {px(4):.1f},{py(5.2):.1f} {px(3)+9:.1f},{py(4)-6:.1f}", stroke=INK, sw=1.8, marker="ahk")
    c.badge(px(4.15), py(4.9), 4)
    c.badge(px(5) + 27, py(3), 5)
    # Place badge (6) cleanly below (1,6)
    c.badge(px(1), py(6) + 28, 6)

    c.text(670, 92, "CODE SIGNALLED BY EACH NUMBER", "band")
    c.code_box(
        670, 122, 495,
        [
            (None, "for i := 0; i < n; i++ {", "mono-b"),
            (1, "  for len(d)>0 && expired(d[0], i) { d = d[1:] }", "mono-s"),
            (2, "  for len(d)>0 && weaker(d[back], i) {", "mono-t"),
            (3, "    top := popBack(&d) // DEATH: walls = (newTop, i)", "mono-t"),
            (None, "  }", "mono-t"),
            (4, "  // BIRTH: survivor = d[back] (if non-empty)", "mono-b"),
            (5, "  d = append(d, i)     // join right end", "mono"),
            (6, "  // FRONT: global best = d[0] (deque only)", "mono-s"),
            (None, "}", "mono-b"),
            (None, "// SURVIVAL: remaining d itself is the answer", "mono-m"),
        ],
        line_h=28, pad_y=14,
    )

    y_h = 458
    hooks = [
        ("HOOK A: DEATH (3)", "Inside pop loop · Next / Walls / Subarray Mins", "needs flush or default", TERRA_BG, TERRA, "res"),
        ("HOOK B: BIRTH (4) / FRONT (6)", "After pop loop · Prev / Span / Window / DP", "no flush needed", SAGE_BG, SAGE, "ok"),
        ("HOOK C: SURVIVAL", "After full scan · Remove K Digits / Unique", "gate pops by budget", PANEL, PANEL_STROKE, "lab-b"),
    ]
    for idx, (ht, hd, hf_txt, bg, st, tc) in enumerate(hooks):
        bx = 40 + idx * 380
        c.rect(bx, y_h, 360, 68, fill=bg, stroke=st, sw=1.4, rx=7)
        c.text(bx + 14, y_h + 22, ht, tc, size=12.5)
        c.text(bx + 14, y_h + 41, hd, "small")
        c.text(bx + 14, y_h + 58, hf_txt, "mono-m")

    c.save()


# ===================================================================== FIG 04
def fig_04_stack_right_end():
    c = Canvas(
        "m2d-04-stack-right-end",
        660,
        "Stack Right-End Family: Four Visual Tweaks",
        "All four operate only on the right end of a downward staircase (bigger wins).",
        "Four 2D panels showing Next Greater, Previous Greater, Circular Next Greater, and Online Stock Span with 2-line code signals.",
    )
    c.line(600, 84, 600, 640, stroke=RULE, sw=1.2)
    c.line(40, 362, 1160, 362, stroke=RULE, sw=1.2)

    # Panel A
    c.text(40, 98, "A. DEATH -> NEXT GREATER / DAILY TEMP  [2, 1, 2, 4, 3]", "band")
    px, py = c.axes(82, 128, 480, 144, ["0", "1", "2", "3", "4"], [0, 2, 4], x_title="idx", y_title="val")
    c.rect(83, py(4), px(3) - 83, 272 - py(4), fill=TERRA_BG, stroke=TERRA, sw=1.1, rx=0, dash="4 3", opacity=0.8)
    c.dot_killed(px(0), py(2), "2", dy=-12)
    c.dot_killed(px(1), py(1), "1", dy=16)
    c.dot_killed(px(2), py(2), "2", dy=-12)
    c.dot_new(px(3), py(4), "(3, 4)", dy=-13)
    c.dot_neutral(px(4), py(3), "3", dy=-12)
    c.path(f"M {px(3)-9:.1f},{py(4)+4:.1f} L {px(2)+8:.1f},{py(2)-5:.1f}", stroke=TERRA_D, sw=1.5, marker="aht")
    c.path(f"M {px(3)-10:.1f},{py(4)+2:.1f} Q {px(1.5):.1f},{py(3.5):.1f} {px(0)+8:.1f},{py(2)-5:.1f}", stroke=TERRA_D, sw=1.5, dash="3 2", marker="aht")
    c.badge(px(2.4), py(3.35), 1)
    c.code_box(45, 302, 520, [(1, "for a[top] < a[i] { j := pop(); ans[j] = a[i] } // or i-j", "mono-t")], line_h=22, pad_y=9)

    # Panel B
    c.text(630, 98, "B. BIRTH -> PREVIOUS GREATER  [2, 1, 2, 4, 3]", "band")
    px2, py2 = c.axes(672, 128, 480, 144, ["0", "1", "2", "3", "4"], [0, 2, 4], x_title="idx", y_title="val")
    c.path(f"M {px2(3):.1f},{py2(4):.1f} L {px2(4):.1f},{py2(3):.1f}", stroke=SAGE_D, sw=2.4)
    c.dot_killed(px2(0), py2(2))
    c.dot_killed(px2(1), py2(1))
    c.dot_killed(px2(2), py2(2))
    c.circle(px2(3), py2(4), 13, fill="none", stroke=SAGE_D, sw=1.8, dash="3 2")
    c.dot_alive(px2(3), py2(4), "(3, 4)", dy=-18)
    c.dot_new(px2(4), py2(3), "(4, 3)", dy=-14)
    c.path(f"M {px2(4)-8:.1f},{py2(3)-5:.1f} L {px2(3)+11:.1f},{py2(4)+4:.1f}", stroke=INK, sw=1.8, marker="ahk")
    c.badge(px2(3.65), py2(4.15), 2)
    c.code_box(635, 302, 520, [(2, "for a[top] <= a[i] { pop() }; ans[i] = a[st[top]]", "mono-s")], line_h=22, pad_y=9)

    # Panel C
    c.text(40, 386, "C. WRAPPED X-AXIS -> CIRCULAR LC 503  [1, 2, 1 | 1, 2, 1]", "band")
    px3, py3 = c.axes(82, 416, 480, 144, ["0", "1", "2", "3(0)", "4(1)", "5(2)"], [0, 1, 2, 3], x_title="i", y_title="val", pad_r=38)
    lap_x = (px3(2) + px3(3)) / 2
    c.line(lap_x, 416, lap_x, 560, stroke=TERRA, sw=1.8, dash="5 4")
    c.text(lap_x - 8, 430, "lap 1 (push)", "small", anchor="end")
    c.text(lap_x + 8, 430, "lap 2 (kill only)", "res", size=11.5)
    c.dot_killed(px3(0), py3(1), "1", dy=16)
    c.dot_alive(px3(1), py3(2), "2", dy=-12)
    c.dot_killed(px3(2), py3(1), "1", dy=16)
    c.dot_neutral(px3(3), py3(1), "1", dy=16)
    c.dot_new(px3(4), py3(2), "2", dy=-13)
    c.dot_neutral(px3(5), py3(1), "1", dy=16)
    c.path(f"M {px3(4)-9:.1f},{py3(2)+3:.1f} Q {px3(3):.1f},{py3(2.2):.1f} {px3(2)+9:.1f},{py3(1)-3:.1f}", stroke=TERRA_D, sw=1.8, marker="aht")
    c.badge(px3(3.15), py3(2.3), 3)
    c.code_box(45, 590, 520, [(3, "for i:=0; i<2*n; i++ { pop < a[i%n]; if i<n { push(i) } }", "mono-t")], line_h=22, pad_y=9)

    # Panel D
    c.text(630, 386, "D. ABSORBED WEIGHT -> STOCK SPAN LC 901  [100,80,60,70,60,75,85]", "band")
    px4, py4 = c.axes(672, 416, 480, 144, ["0", "1", "2", "3", "4", "5", "6"], [50, 75, 100], x_title="day", y_title="price")
    c.path(f"M {px4(0):.1f},{py4(100):.1f} L {px4(6):.1f},{py4(85):.1f}", stroke=SAGE_D, sw=2.3)
    c.dot_alive(px4(0), py4(100), "100·1", dy=-12)
    c.dot_killed(px4(1), py4(80), "80·1", dy=17)
    c.dot_killed(px4(2), py4(60))
    c.dot_killed(px4(3), py4(70))
    c.dot_killed(px4(4), py4(60))
    c.dot_killed(px4(5), py4(75), "75·4", dy=17)
    c.dot_new(px4(6), py4(85), "85·6", dy=-13)
    c.path(f"M {px4(5)+7:.1f},{py4(75)-4:.1f} L {px4(6)-8:.1f},{py4(85)+4:.1f}", stroke=TERRA_D, sw=1.7, marker="aht")
    c.path(f"M {px4(1)+8:.1f},{py4(80)-2:.1f} Q {px4(3.5):.1f},{py4(84):.1f} {px4(6)-9:.1f},{py4(85)+1:.1f}", stroke=TERRA_D, sw=1.7, dash="4 3", marker="aht")
    # Badge cleanly placed below staircase line, near the weight-transfer arrow
    c.badge(px4(3.6), py4(81), 4)
    c.code_box(635, 590, 520, [(4, "for top.price <= p { span += pop().span }; push(p, span)", "mono-s")], line_h=22, pad_y=9)

    c.save()


# ===================================================================== FIG 05
def fig_05_two_walls():
    c = Canvas(
        "m2d-05-two-walls-eviction",
        755,
        "One Eviction, Both Walls: Histogram, Rain Water, Subarray Minimums",
        "Popping a dot exposes its left survivor and its right evictor at the exact same instant.",
        "Three 2D bands showing Largest Rectangle in Histogram, Trapping Rain Water horizontal layers, and Sum of Subarray Minimums.",
    )

    # ---- BAND 1: HISTOGRAM ----
    c.text(40, 95, "1. LC 84 HISTOGRAM (UPWARD: SMALLER WINS)  h = [2, 1, 5, 6, 2, 3]  AT i = 4", "band")
    px, py = c.axes(85, 124, 540, 146, ["0", "1", "2", "3", "4", "5"], [0, 3, 6], x_title="idx", y_title="h")
    yb1 = 270
    rx1 = (px(1) + px(2)) / 2
    rx2 = (px(3) + px(4)) / 2
    c.rect(rx1, py(5), rx2 - rx1, yb1 - py(5), fill=SAGE_BG, stroke=SAGE_D, sw=2, rx=2)
    c.text((rx1 + rx2) / 2, py(2.5), "5 x 2 = 10", "ok", anchor="middle", size=13)

    c.dot_killed(px(0), py(2))
    c.dot_alive(px(1), py(1), "L(1,1)", dy=4, dx=-13, anchor="end")
    c.dot_killed(px(2), py(5), "top(2,5)", dy=-13)
    c.dot_killed(px(3), py(6), "6", dy=-12)
    c.dot_new(px(4), py(2), "R(4,2)", dy=-13)
    c.dot_neutral(px(5), py(3))

    c.line(px(1), py(1) - 8, px(1), py(5), stroke=TERRA, sw=1.3, dash="3 3")
    c.line(px(4), py(2) - 8, px(4), py(5), stroke=TERRA, sw=1.3, dash="3 3")
    c.badge(px(2.5), py(3.85), 1)

    c.code_box(
        665, 134, 495,
        [
            (1, "for h[top] > curr { top := pop()", "mono-t"),
            (None, "  width := i - left - 1       // left = newTop (or -1)", "mono-s"),
            (None, "  best = max(best, h[top]*width) }", "mono"),
        ],
        title="FLUSH AT i == n WITH curr = 0",
        line_h=24, pad_y=12,
    )

    c.line(40, 304, 1160, 304, stroke=RULE, sw=1.2)

    # ---- BAND 2: RAIN WATER ----
    c.text(40, 330, "2. LC 42 TRAPPING RAIN WATER (DOWNWARD: TALLER WINS)  h = [4, 2, 0, 3, 2, 5]  AT i = 3", "band")
    px2, py2 = c.axes(85, 358, 540, 146, ["0", "1", "2", "3", "4", "5"], [0, 2, 4, 6], x_title="idx", y_title="h")
    yb2 = 504
    bar_w = 24
    for idx, hv in enumerate([4, 2, 0, 3, 2, 5]):
        if hv > 0:
            c.rect(px2(idx) - bar_w / 2, py2(hv), bar_w, yb2 - py2(hv), fill="#ffffff", stroke=PANEL_STROKE, sw=1.2, rx=2)
    c.rect(px2(1) + bar_w / 2, py2(2), (px2(3) - bar_w / 2) - (px2(1) + bar_w / 2), py2(0) - py2(2), fill=SAGE_BG, stroke=SAGE_D, sw=1.8, rx=1)
    c.text(px2(2), py2(1.0) + 4, "layer 1: 2x1", "ok", anchor="middle", size=11)
    c.rect(px2(0) + bar_w / 2, py2(3), (px2(3) - bar_w / 2) - (px2(0) + bar_w / 2), py2(2) - py2(3), fill=TERRA_BG, stroke=TERRA_D, sw=1.8, rx=1)
    c.text(px2(1.5), py2(2.5) + 4, "layer 2: 1x2", "res", anchor="middle", size=11)

    c.dot_alive(px2(0), py2(4), "L(0,4)", dy=-12)
    c.dot_killed(px2(1), py2(2))
    c.dot_killed(px2(2), py2(0))
    c.dot_new(px2(3), py2(3), "R(3,3)", dy=-13)
    c.dot_neutral(px2(4), py2(2))
    c.dot_neutral(px2(5), py2(5))
    c.badge(px2(2.1), py2(4.0), 2)

    c.code_box(
        665, 368, 495,
        [
            (2, "for h[top] < h[i] { fl := pop(); if empty { break }", "mono-t"),
            (None, "  depth := min(h[left], h[i]) - h[fl]", "mono-s"),
            (None, "  total += (i - left - 1) * depth }", "mono"),
        ],
        title="HORIZONTAL LAYERS (NO FINAL FLUSH)",
        line_h=24, pad_y=12,
    )

    c.line(40, 538, 1160, 538, stroke=RULE, sw=1.2)

    # ---- BAND 3: SUBARRAY MINIMUMS ----
    c.text(40, 564, "3. LC 907 SUBARRAY MINIMUMS (UPWARD: SMALLER WINS)  a = [3, 1, 2, 4]  AT FLUSH i = 4", "band")
    px3, py3 = c.axes(85, 592, 540, 130, ["-1", "0", "1", "2", "3", "4"], [0, 2, 4], x_title="idx", y_title="val")
    c.dot_neutral(px3(0), py3(0), "edge", dy=-12)
    c.dot_killed(px3(1), py3(3), "3", dy=-12)
    c.dot_killed(px3(2), py3(1), "top(1,1)", dy=-13)
    c.dot_killed(px3(3), py3(2), "2", dy=-12)
    c.dot_killed(px3(4), py3(4), "4", dy=-12)
    c.dot_new(px3(5), py3(0), "i=4", dy=-12)

    c.line(px3(0), py3(0.35), px3(2), py3(0.35), stroke=TERRA_D, sw=2.4)
    c.line(px3(2), py3(0.35), px3(5), py3(0.35), stroke=SAGE_D, sw=2.4)
    c.badge(px3(1), py3(0.35), 3)
    c.badge(px3(3.5), py3(0.35), 4)
    c.text(px3(1), py3(1.6), "starts=2", "res", anchor="middle", size=11.5)
    c.text(px3(3.5), py3(1.6), "ends=3", "ok", anchor="middle", size=11.5)

    # Tie pill with badge (5) directly on the plot
    c.rect(px3(4.25), py3(3.85), 148, 30, fill=TERRA_BG, stroke=TERRA, sw=1.2, rx=5)
    c.badge(px3(4.25) + 16, py3(3.85) + 15, 5)
    c.text(px3(4.25) + 34, py3(3.85) + 19, "ties: pop >=", "res", size=11.5)

    c.code_box(
        665, 598, 495,
        [
            (5, "for i==n || a[top] >= a[i] { top := pop() // >= breaks ties", "mono-t"),
            (3, "  starts := top - left          // left wall strict <", "mono-t"),
            (4, "  ends   := i - top             // right wall non-strict <=", "mono-s"),
            (None, "  ans = (ans + a[top]*starts*ends) % mod }", "mono"),
        ],
        line_h=24, pad_y=10,
    )

    c.save()


# ===================================================================== FIG 06
def fig_06_survival():
    c = Canvas(
        "m2d-06-survival-greedy",
        478,
        "Survival Hook: Budget-Gated Kills Keep the Staircase as Output",
        "Pop bigger values from the right end while budget or future supply allows. Return the surviving staircase.",
        "Side-by-side 2D upward staircase plots for LC 402 Remove K Digits and LC 316 Remove Duplicate Letters.",
    )
    c.line(600, 88, 600, 458, stroke=RULE, sw=1.2)

    # LEFT: LC 402
    c.text(40, 96, "LC 402 REMOVE K DIGITS   num = \"1432219\",  k = 3", "band")
    px, py = c.axes(80, 126, 485, 200, ["0", "1", "2", "3", "4", "5", "6"], [0, 3, 6, 9], x_title="pos", y_title="digit")

    c.path(
        f"M {px(0):.1f},{py(1):.1f} L {px(3):.1f},{py(2):.1f} L {px(5):.1f},{py(1):.1f} L {px(6):.1f},{py(9):.1f}",
        stroke=SAGE_D, sw=2.4,
    )
    c.dot_alive(px(0), py(1), "1", dy=-13)
    c.dot_killed(px(1), py(4), "4", dy=-13)
    c.dot_killed(px(2), py(3), "3", dy=-13)
    c.dot_alive(px(3), py(2), "2", dy=-14)
    c.dot_killed(px(4), py(2), "2", dy=17)
    c.dot_new(px(5), py(1), "1", dy=17)
    c.dot_alive(px(6), py(9), "9", dy=-13)

    c.line(px(3.55), py(4.5), px(3.55), py(0.3), stroke=TERRA_D, sw=2, dash="4 3")
    c.text(px(3.55), py(5.2), "k = 0: gate locks!", "res", anchor="middle", size=11.5)
    c.badge(px(3.55), py(3.2), 1)
    c.badge(px(6) - 34, py(6.8), 2)
    c.badge(px(1.5), py(0.5), 3)

    c.code_box(
        45, 356, 520,
        [
            (1, "for len(st)>0 && k>0 && st[top]>d { pop(); k-- }", "mono-t"),
            (2, "st = st[:len(st)-k] // trim leftovers if k > 0", "mono-b"),
            (3, "return stripLeadingZeros(st) // \"1219\"", "mono-s"),
        ],
        line_h=24, pad_y=10,
    )

    # RIGHT: LC 316
    c.text(635, 96, "LC 316 REMOVE DUPLICATE LETTERS   s = \"bcabc\"", "band")
    px2, py2 = c.axes(685, 126, 475, 200, ["0", "1", "2", "3", "4"], [1, 2, 3], x_title="pos", y_title="a..c", pad_l=48)

    c.path(f"M {px2(2):.1f},{py2(1):.1f} L {px2(3):.1f},{py2(2):.1f} L {px2(4):.1f},{py2(3):.1f}", stroke=SAGE_D, sw=2.4)
    c.dot_killed(px2(0), py2(2), "b (last=3)", dy=-13, dx=10, anchor="start")
    c.dot_killed(px2(1), py2(3), "c (last=4)", dy=-13)
    c.dot_new(px2(2), py2(1), "a", dy=4, dx=18, anchor="start")
    c.dot_alive(px2(3), py2(2), "b", dy=-13)
    c.dot_alive(px2(4), py2(3), "c", dy=-13)

    c.path(f"M {px2(2)-8:.1f},{py2(1)-5:.1f} L {px2(1)+7:.1f},{py2(3)+7:.1f}", stroke=TERRA_D, sw=1.7, dash="4 3", marker="aht")
    c.path(f"M {px2(2)-9:.1f},{py2(1)-2:.1f} L {px2(0)+9:.1f},{py2(2)+4:.1f}", stroke=TERRA_D, sw=1.7, dash="4 3", marker="aht")
    c.badge(px2(1.15), py2(1.75), 4)

    c.code_box(
        635, 356, 520,
        [
            (None, "if inSt[c] { continue }", "mono-m"),
            (4, "for len(st)>0 && st[top]>c && last[st[top]]>i { pop() }", "mono-t"),
            (None, "push(c); inSt[c] = true // leftover st = \"abc\"", "mono-s"),
        ],
        line_h=24, pad_y=10,
    )

    c.save()


# ===================================================================== FIG 07
def fig_07_deque_vertical():
    c = Canvas(
        "m2d-07-deque-vertical-wall",
        675,
        "Deque with Vertical Left Wall: Sliding Window Max & Dual-Deque",
        "A moving glass box slices stale dots off the left end while newcomers prune the right end.",
        "Three 2D frames of Sliding Window Maximum on [7,4,2,5,3] k=3, plus a bottom panel for LC 1438 dual max/min staircases.",
    )
    frames = [
        ("i = 2   window [0..2]", 0, 2, [(0, 7, "a"), (1, 4, "a"), (2, 2, "a")], "max = front = 7"),
        ("i = 3   window [1..3]", 1, 3, [(0, 7, "x"), (1, 4, "x"), (2, 2, "x"), (3, 5, "n")], "max = front = 5"),
        ("i = 4   window [2..4]", 2, 4, [(3, 5, "a"), (4, 3, "n")], "max = front = 5"),
    ]
    for fidx, (ftitle, wl, wr, pts, ans_txt) in enumerate(frames):
        ox = 40 + fidx * 385
        c.text(ox, 95, ftitle, "band")
        px, py = c.axes(ox + 34, 124, 320, 166, ["0", "1", "2", "3", "4"], [0, 4, 8], x_title="idx", y_title="val", pad_l=28, pad_r=44)
        yb = 290

        bx1 = px(wl) - 16
        bx2 = px(wr) + 16
        c.rect(bx1, 128, bx2 - bx1, yb - 128, fill=SAGE_BG, stroke=SAGE_D, sw=2, rx=4, opacity=0.6)

        alive_pts = [(idx, val) for idx, val, k in pts if k in ("a", "n")]
        if len(alive_pts) > 1:
            dstr = " ".join(("M" if k == 0 else "L") + f" {px(ii):.1f},{py(vv):.1f}" for k, (ii, vv) in enumerate(alive_pts))
            c.path(dstr, stroke=SAGE_D, sw=2.3)

        for ii, vv, kind in pts:
            if kind == "a":
                c.dot_alive(px(ii), py(vv), str(vv), dy=-12)
            elif kind == "n":
                c.dot_new(px(ii), py(vv), str(vv), dy=-13)
            else:
                c.dot_killed(px(ii), py(vv), str(vv), dy=-12)

        if fidx == 1:
            c.badge(bx1, py(7), 1)
            c.badge(px(2.1), py(3.2), 2)
        if fidx == 2:
            c.circle(px(3), py(5), 13, fill="none", stroke=SAGE_D, sw=1.8, dash="3 2")
            c.badge(px(3) - 24, py(5), 3)

        c.text(ox + 194, 334, ans_txt, "ok", anchor="middle")

    c.code_box(
        40, 352, 1120,
        [
            (1, "for len(dq)>0 && dq[0] <= i-k { dq = dq[1:] }          // left wall cuts expired front", "mono-s"),
            (2, "for len(dq)>0 && a[dq[back]] <= a[i] { popBack(&dq) }  // right arrival kills weaker backups", "mono-t"),
            (3, "dq = append(dq, i); if i >= k-1 { ans = append(ans, a[dq[0]]) } // leftmost = max", "mono-b"),
        ],
        line_h=24, pad_y=10,
    )

    c.line(40, 466, 1160, 466, stroke=RULE, sw=1.2)

    # BOTTOM: LC 1438 Dual-Deque on [8, 2, 4, 7], limit = 4, at i = 3 -> L skips 0 and 1, valid box is [2..3] (7 - 4 = 3 <= 4)
    c.text(40, 492, "LC 1438 DUAL STAIRCASES (ONE SHARED LEFT WALL L)   nums = [8, 2, 4, 7],  limit = 4   AT i = 3", "band")
    pxd, pyd = c.axes(85, 520, 515, 120, ["0", "1", "2", "3"], [0, 4, 8], x_title="idx", y_title="val")
    ybd = 640
    # Valid window [2..3] after L jumps past 0 (8) and 1 (2) because 7 - 2 = 5 > 4
    bx_l = pxd(2) - 26
    bx_r = pxd(3) + 26
    c.rect(bx_l, 522, bx_r - bx_l, ybd - 522, fill=SAGE_BG, stroke=SAGE_D, sw=2, rx=4, opacity=0.55)
    c.dot_killed(pxd(0), pyd(8), "8 (L>0)", dy=-11, dx=6)
    c.dot_killed(pxd(1), pyd(2), "2 (7-2>4)", dy=17)
    c.dot_alive(pxd(2), pyd(4), "min=4", dy=18)
    c.dot_new(pxd(3), pyd(7), "max=7", dy=-12)
    c.line(pxd(2), pyd(4), pxd(3), pyd(7), stroke=SAGE_D, sw=2, dash="4 3")
    c.text(pxd(2.5), pyd(2.1), "7 - 4 = 3 <= 4", "ok", anchor="middle", size=11.5)
    c.badge(bx_l, pyd(6.5), 4)

    c.code_box(
        640, 520, 520,
        [
            (None, "// maintain maxDq (downward) & minDq (upward)", "mono-m"),
            (4, "for a[maxDq[0]] - a[minDq[0]] > limit {", "mono-t"),
            (None, "  L++; if maxDq[0]<L { popFront }; if minDq[0]<L { popFront }", "mono-s"),
            (None, "} best = max(best, i - L + 1)", "mono-b"),
        ],
        line_h=24, pad_y=10,
    )

    c.save()


# ===================================================================== FIG 08
def fig_08_deque_horizontal():
    c = Canvas(
        "m2d-08-deque-horizontal-line",
        488,
        "Deque with Horizontal Cutoff Line: Shortest Subarray >= K (LC 862)",
        "Plot prefix sums (j, P[j]) on an upward staircase. A horizontal line at P[i] - K harvests valid starts from the left.",
        "2D plot of prefix sums [0,2,1,3,4] showing back dominance kill and horizontal cutoff line y = P[4] - 3 = 1 paired with 4-line Go code.",
    )
    c.text(40, 92, "2D PREFIX PLOT  nums = [2, -1, 2, 1],  K = 3,  P = [0, 2, 1, 3, 4]", "band")
    px, py = c.axes(85, 124, 555, 282, ["0", "1", "2", "3", "4"], [0, 1, 2, 3, 4], x_title="j", y_title="P[j]", pad_r=44)
    yb = 406

    cut_y = py(1)
    c.rect(86, cut_y, 554, yb - cut_y, fill=SAGE_BG, stroke="none", rx=0, opacity=0.55)
    c.line(85, cut_y, 640, cut_y, stroke=TERRA_D, sw=2.2, dash="6 4")
    c.text(636, cut_y - 7, "cutoff: P[j] <= P[4] - K = 1", "res", anchor="end", size=12)

    c.rect(px(0.55), py(2.8), px(2) - px(0.55), py(1) - py(2.8), fill=TERRA_BG, stroke=TERRA, sw=1.2, rx=0, dash="4 3", opacity=0.75)

    c.path(f"M {px(2):.1f},{py(1):.1f} L {px(3):.1f},{py(3):.1f} L {px(4):.1f},{py(4):.1f}", stroke=SAGE_D, sw=2.5)
    c.path(f"M {px(0):.1f},{py(0):.1f} L {px(2):.1f},{py(1):.1f}", stroke=SAGE_D, sw=1.8, dash="4 3")

    # Labels positioned cleanly off axes and badges
    c.dot_killed(px(0), py(0), "(0,0) retired @i=3", dy=-14, dx=44)
    c.dot_killed(px(1), py(2), "(1,2) killed @i=2", dy=-14, dx=-4)
    c.circle(px(2), py(1), 13, fill="none", stroke=SAGE_D, sw=2, dash="3 2")
    c.dot_alive(px(2), py(1), "(2,1) len=4-2=2", dy=24, dx=26)
    c.dot_alive(px(3), py(3), "(3,3)", dy=-13)
    c.dot_new(px(4), py(4), "(4,4)", dy=-13)

    c.badge(px(2) - 24, cut_y, 1)
    c.badge(px(1.8), py(2.35), 2)
    c.badge(px(4) + 25, py(4), 3)

    c.rect(40, 434, 600, 36, fill=PANEL, stroke=RULE, sw=1.2, rx=6)
    c.badge(60, 452, 4)
    c.text(82, 456, "Once (2,1) clears K at i=4, any future i'>4 gives length i'-2 > 2 -> retire forever.", "lab", size=12)

    c.text(680, 92, "CODE SIGNALLED BY THE 2D PREFIX PLOT", "band")
    c.code_box(
        680, 124, 480,
        [
            (None, "for i := 0; i <= n; i++ {", "mono-b"),
            (1, "  for len(dq)>0 && P[i]-P[dq[0]] >= K {", "mono-s"),
            (None, "    best = min(best, i - dq[0]); dq = dq[1:]", "mono-s"),
            (None, "  }", "mono-s"),
            (2, "  for len(dq)>0 && P[dq[back]] >= P[i] {", "mono-t"),
            (None, "    dq = dq[:len(dq)-1]", "mono-t"),
            (None, "  }", "mono-t"),
            (3, "  dq = append(dq, i)", "mono"),
            (None, "}", "mono-b"),
        ],
        line_h=27, pad_y=14,
    )

    c.rect(680, 412, 480, 58, fill=TERRA_BG, stroke=TERRA, sw=1.3, rx=6)
    c.text(694, 434, "WHY for (NOT if) AT (1)?", "res", size=12)
    c.text(694, 454, "Multiple dots can sit below P[i]-K at once; pop until front fails.", "small")

    c.save()


# ===================================================================== FIG 09
def fig_09_deque_dp():
    c = Canvas(
        "m2d-09-deque-dp-axis",
        498,
        "Swapping the Y-Axis to dp[j] or g(j): LC 1425 & LC 1499",
        "Whenever brute force separates into f(i) + max g(j) over a sliding range, plot g(j) on the y-axis.",
        "2D plot of dp[j] for Constrained Subsequence Sum on [10,2,-10,5,20] k=2 paired with algebraic separation box and Go code.",
    )
    c.text(40, 92, "LC 1425  nums = [10, 2, -10, 5, 20],  k = 2   AT STEP i = 3 (nums[3] = 5)", "band")
    px, py = c.axes(85, 124, 545, 272, ["0", "1", "2", "3", "4"], [0, 5, 10, 15, 20], x_title="j", y_title="dp[j]")
    yb = 396

    wl_x = px(1) - 22
    wr_x = px(2) + 22
    c.rect(wl_x, 128, wr_x - wl_x, yb - 128, fill=SAGE_BG, stroke=SAGE_D, sw=2, rx=4, opacity=0.55)
    c.text((wl_x + wr_x) / 2, 144, "predecessors [i-k..i-1]", "ok", anchor="middle", size=11.5)

    c.rect(px(0.8), py(17), px(3) - px(0.8), yb - py(17), fill=TERRA_BG, stroke=TERRA, sw=1.2, rx=0, dash="4 3", opacity=0.6)

    # Staircase line connecting existing deque [(1,12), (2,2)]
    c.path(f"M {px(1):.1f},{py(12):.1f} L {px(2):.1f},{py(2):.1f}", stroke=SAGE_D, sw=2.2, dash="5 3")

    c.dot_killed(px(0), py(10), "(0,10)", dy=-12)
    c.circle(px(1), py(12), 13, fill="none", stroke=SAGE_D, sw=2, dash="3 2")
    c.dot_alive(px(1), py(12), "(1,12)", dy=-16)
    c.dot_alive(px(2), py(2), "(2,2)", dy=18)
    c.dot_new(px(3), py(17), "dp[3]=17", dy=-14)
    c.dot_neutral(px(4), py(20), "37 (next)", dy=-12)

    c.path(f"M {px(1)+11:.1f},{py(12)-4:.1f} Q {px(2):.1f},{py(16.8):.1f} {px(3)-10:.1f},{py(17)-1:.1f}", stroke=SAGE_D, sw=2, marker="ahs")

    c.badge(wl_x, py(12), 1)
    c.badge(px(2.05), py(16.1), 2)
    c.badge(px(2.55), py(8.5), 3)

    c.rect(40, 424, 590, 52, fill=TERRA_BG, stroke=TERRA, sw=1.3, rx=6)
    c.text(56, 445, "BOUNDARY DIFF vs LC 239:", "res", size=12)
    c.text(56, 464, "LC 239 includes i (size k) -> dq[0] <= i-k.   LC 1425 checks k predecessors before i -> dq[0] < i-k.", "small")

    c.text(670, 92, "CODE SIGNALLED BY THE dp[j] PLOT", "band")
    c.code_box(
        670, 124, 490,
        [
            (1, "if len(dq)>0 && dq[0] < i-k { dq = dq[1:] }", "mono-s"),
            (2, "dp[i] = nums[i] + max(0, dp[dq[0]])", "mono-b"),
            (3, "for len(dq)>0 && dp[dq[back]] <= dp[i] { popBack }", "mono-t"),
            (None, "dq = append(dq, i)  // answer = max(dp)", "mono"),
        ],
        line_h=27, pad_y=12,
    )

    c.rect(670, 278, 490, 198, fill=PANEL, stroke=PANEL_STROKE, sw=1.4, rx=8)
    c.badge(692, 300, 4)
    c.text(712, 305, "ALGEBRAIC SEPARATION DETECTOR", "band")
    c.text(692, 336, "best(i) = f(i) + max_{j in window} g(j)", "mono-b", size=13.5)
    c.line(690, 352, 1140, 352, stroke=RULE, sw=1)
    c.text(692, 376, "LC 1425  Constrained Subsequence Sum", "lab-b", size=12.5)
    c.text(692, 395, "  f(i) = nums[i]      y-axis g(j) = dp[j]      j >= i - k", "mono-m")
    c.line(690, 410, 1140, 410, stroke=RULE, sw=1)
    c.text(692, 434, "LC 1499  Max Value of Equation  (yi + yj + xi - xj)", "lab-b", size=12.5)
    c.text(692, 453, "  f(i) = yi + xi      y-axis g(j) = yj - xj    xj >= xi - k", "mono-m")

    c.save()


# ===================================================================== FIG 10
def fig_10_swiss_knife_map():
    c = Canvas(
        "m2d-10-swiss-knife-map",
        445,
        "Four-Step Visual Decision Flow: Problem Statement to Code",
        "Answer four checks in order to derive the exact 2D staircase and Go loop.",
        "Four-column flowchart mapping dominance check, staircase slope, left cutoff, and answer hook to code.",
    )
    cols = [
        (
            1, "DOMINANCE CHECK", "Can newer+stronger kill\nolder+weaker forever?",
            [
                ("YES", "Build 2D staircase ->", SAGE_BG, SAGE_D, "ok"),
                ("NO", "Median / arbitrary [L,R]\nUse Heap or SegTree", TERRA_BG, TERRA, "res"),
            ],
        ),
        (
            2, "Y-AXIS & WINNER", "Plot (index, value/P/dp).\nWho wins?",
            [
                ("BIGGER wins", "Downward: big -> small\npop while top < curr", PANEL, PANEL_STROKE, "mono-t"),
                ("SMALLER wins", "Upward: small -> big\npop while top > curr", PANEL, PANEL_STROKE, "mono-s"),
            ],
        ),
        (
            3, "LEFT CUTOFF?", "Does left end ever expire\nor retire?",
            [
                ("NONE", "Stack (right end only)\nV1..V7 + LC 402/316", PANEL, PANEL_STROKE, "lab-b"),
                ("VERTICAL WALL", "Deque: dq[0] <= or < i-k\nLC 239 · 1425 · 1438", SAGE_BG, SAGE_D, "ok"),
                ("HORIZONTAL LINE", "Deque: P[i]-P[dq[0]] >= K\nLC 862 (use for!)", TERRA_BG, TERRA, "res"),
            ],
        ),
        (
            4, "ANSWER HOOK", "When does an element\nproduce its answer?",
            [
                ("DEATH (in pop)", "Walls = (newTop, i)\nNeeds flush or default", TERRA_BG, TERRA, "res"),
                ("BIRTH (after pop)", "Read st[top] or dq[0]\nUse <= ; no flush", SAGE_BG, SAGE_D, "ok"),
                ("SURVIVAL (end)", "Gate pop by k / last[]\nReturn leftover stack", PANEL, PANEL_STROKE, "lab-b"),
            ],
        ),
    ]

    for idx, (num, title, prompt, boxes) in enumerate(cols):
        x = 40 + idx * 288
        w = 256
        c.rect(x, 96, w, 326, fill="#ffffff", stroke=RULE, sw=1.4, rx=8)
        c.badge(x + 22, 118, num)
        c.text(x + 42, 123, title, "band")
        for li, pline in enumerate(prompt.split("\n")):
            c.text(x + 16, 152 + li * 18, pline, "small")

        by = 192
        bh = 62 if len(boxes) == 3 else 94
        gap = 12
        for bhead, bsub, bg, st, tc in boxes:
            c.rect(x + 14, by, w - 28, bh, fill=bg, stroke=st, sw=1.3, rx=6)
            c.text(x + 26, by + 22, bhead, tc, size=12)
            for si, sline in enumerate(bsub.split("\n")):
                c.text(x + 26, by + 40 + si * 16, sline, "small")
            by += bh + gap

        if idx < 3:
            c.line(x + w + 2, 255, x + w + 28, 255, stroke=MUTED, sw=2, marker="ah")

    c.save()


if __name__ == "__main__":
    fig_01_dominance()
    fig_02_direction()
    fig_03_blueprint()
    fig_04_stack_right_end()
    fig_05_two_walls()
    fig_06_survival()
    fig_07_deque_vertical()
    fig_08_deque_horizontal()
    fig_09_deque_dp()
    fig_10_swiss_knife_map()
