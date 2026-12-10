"""Figures for markdown/system-design/10-problems/09-collaborative-editing.md.

Visual system: instructions/diagrams/AGENTS.md botanical/mineral palette +
context-driven shapes.
  - White canvas (#ffffff), graphite ink (#272b28), muted labels (#535b55),
    connectors (#667168), and light dividers (#d8dcd6).
  - Three restrained accents:
      olive (#66765c, tint #f1f4ef) = active/healthy path, committed state, safe merge
      clay  (#775645, tint #f7f1ee) = trap, lost edit, stale/fenced owner, conflict
      slate (#596d7d, tint #eef1f2) = ownership/routing, storage layout, secondary view

Running example:
  - Document d42 starts as "Ship Friday" at revision 1012.
  - Alice (A7) sends A7:31 insert(5, "on ") -> rev 1013.
  - Bob (B3) sends B3:12 insert(11, " 5pm") -> transformed to insert(14, " 5pm") -> rev 1014.
  - Bob types "!" while B3:12 is in flight -> B3:13 insert(18, "!") -> rev 1015.
  - Bob types "next " -> B3:14 insert(8, "next ") -> rev 1016.
  - d42 hashes to slot 812, owned by S4 (epoch 307), taken over by S9 (epoch 312).
  - Board w9 has note N5 (id A7-204) starting at (100, 80) in frame F2 at rev 57.
  - Busy document d7 has 100 editors (20 active at 5 edits/s) and 5,000 viewers.

Usage:
  /opt/homebrew/bin/python3 scripts/collaborative-editing-figures.py \
      markdown/system-design/10-problems/assets/collaborative-editing
"""
import html
import os
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "markdown/system-design/10-problems/assets/collaborative-editing"

STYLE = """
  text { font-family: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; fill: #272b28; white-space: pre; }
  .mono { font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; }
  .muted { fill: #535b55; }
  .okt { fill: #4f6046; }
  .hlt { fill: #775645; }
  .newt { fill: #495d6d; }
  .band { font-size: 11.5px; font-weight: 700; letter-spacing: 0.75px; fill: #535b55; }
  .panel { fill: #fafbf9; stroke: #d8dcd6; stroke-width: 1.25; }
  .box { fill: #ffffff; stroke: #c9cec7; stroke-width: 1.35; }
  .box-dash { fill: #ffffff; stroke: #9aa39b; stroke-width: 1.35; stroke-dasharray: 5 4; }
  .box-ink { fill: #ffffff; stroke: #272b28; stroke-width: 1.65; }
  .box-new { fill: #ffffff; stroke: #596d7d; stroke-width: 1.8; }
  .box-hl { fill: #ffffff; stroke: #775645; stroke-width: 1.8; }
  .box-ok { fill: #ffffff; stroke: #66765c; stroke-width: 1.8; }
  .tint-new { fill: #eef1f2; stroke: #596d7d; stroke-width: 1.45; }
  .tint-hl { fill: #f7f1ee; stroke: #775645; stroke-width: 1.45; }
  .tint-ok { fill: #f1f4ef; stroke: #66765c; stroke-width: 1.45; }
  .cell { fill: #f3f5f2; stroke: #c9cec7; stroke-width: 1.15; }
  .cell-dash { fill: #f7f8f6; stroke: #a8b0a9; stroke-width: 1.15; stroke-dasharray: 4 3; }
  .cell-new { fill: #eef1f2; stroke: #8fa2b0; stroke-width: 1.2; }
  .cell-hl { fill: #f7f1ee; stroke: #b89888; stroke-width: 1.2; }
  .cell-ok { fill: #f1f4ef; stroke: #8fa185; stroke-width: 1.2; }
  .pill { fill: #f1f3f0; stroke: #c9cec7; stroke-width: 1; }
  .pill-new { fill: #eef1f2; stroke: #9fb0bc; stroke-width: 1.1; }
  .pill-hl { fill: #f7f1ee; stroke: #c4a798; stroke-width: 1.1; }
  .pill-ok { fill: #f1f4ef; stroke: #9fb095; stroke-width: 1.1; }
  .ln { stroke: #272b28; stroke-width: 1.75; fill: none; }
  .ln-grey { stroke: #667168; stroke-width: 1.55; fill: none; }
  .ln-hl { stroke: #775645; stroke-width: 1.85; fill: none; }
  .ln-new { stroke: #596d7d; stroke-width: 1.85; fill: none; }
  .ln-ok { stroke: #66765c; stroke-width: 1.85; fill: none; }
  .ln-dash { stroke: #9aa39b; stroke-width: 1.35; fill: none; stroke-dasharray: 5 4; }
  .ln-dash-ok { stroke: #66765c; stroke-width: 1.5; fill: none; stroke-dasharray: 5 4; }
  .ln-dash-new { stroke: #596d7d; stroke-width: 1.5; fill: none; stroke-dasharray: 5 4; }
  .ln-dash-hl { stroke: #775645; stroke-width: 1.5; fill: none; stroke-dasharray: 5 4; }
  .div { stroke: #d8dcd6; stroke-width: 1.1; fill: none; }
  .head { fill: #272b28; }
  .head-mute { fill: #667168; }
  .head-hl { fill: #775645; }
  .head-new { fill: #596d7d; }
  .head-ok { fill: #66765c; }
  .dot { fill: #272b28; }
  .dot-t { fill: #ffffff; font-size: 11.5px; font-weight: 700; }
"""

DEFS = """  <defs>
    <marker id="h" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7.5" markerHeight="7.5" orient="auto"><path class="head" d="M0,1 L9,5 L0,9 z"/></marker>
    <marker id="hm" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7.5" markerHeight="7.5" orient="auto"><path class="head-mute" d="M0,1 L9,5 L0,9 z"/></marker>
    <marker id="ho" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7.5" markerHeight="7.5" orient="auto"><path class="head-hl" d="M0,1 L9,5 L0,9 z"/></marker>
    <marker id="hb" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7.5" markerHeight="7.5" orient="auto"><path class="head-new" d="M0,1 L9,5 L0,9 z"/></marker>
    <marker id="hg" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7.5" markerHeight="7.5" orient="auto"><path class="head-ok" d="M0,1 L9,5 L0,9 z"/></marker>
  </defs>"""

HEADS = {
    "ln": "h",
    "ln-grey": "hm",
    "ln-dash": "hm",
    "ln-dash-ok": "hg",
    "ln-dash-new": "hb",
    "ln-dash-hl": "ho",
    "ln-hl": "ho",
    "ln-new": "hb",
    "ln-ok": "hg",
}

ACCENT = {
    "new": "#596d7d",
    "hl": "#775645",
    "ok": "#66765c",
    "grey": "#9aa39b",
    "ink": "#272b28",
}


class Fig:
    def __init__(self, name, w, h, title, desc):
        self.name, self.w, self.h = name, w, h
        self.title, self.desc = title, desc
        self.el = []

    def rect(self, x, y, w, h, cls="box", rx=6):
        self.el.append(f'<rect class="{cls}" x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}"/>')

    def bar_rect(self, x, y, w, h, accent="ok", rx=6, cls="box"):
        self.rect(x, y, w, h, cls, rx=rx)
        self.el.append(f'<rect x="{x + 0.7}" y="{y + 0.7}" width="4" height="{h - 1.4}" rx="2" fill="{ACCENT[accent]}"/>')

    def poly(self, pts, cls="box"):
        p = " ".join(f"{px:.1f},{py:.1f}" for px, py in pts)
        self.el.append(f'<polygon class="{cls}" points="{p}"/>')

    def circle(self, cx, cy, r, cls="box"):
        self.el.append(f'<circle class="{cls}" cx="{cx}" cy="{cy}" r="{r}"/>')

    def text(self, x, y, s, cls="", size=13.5, weight=None, anchor="start"):
        a = f' class="{cls}"' if cls else ""
        a += f' font-size="{size}"'
        if weight:
            a += f' font-weight="{weight}"'
        if anchor != "start":
            a += f' text-anchor="{anchor}"'
        self.el.append(f'<text{a} x="{x}" y="{y}">{html.escape(s, quote=False)}</text>')

    def mono(self, x, y, s, cls="", size=12.5, weight=None, anchor="start"):
        self.text(x, y, s, ("mono " + cls).strip(), size, weight, anchor)

    def path(self, d, cls="ln-grey", arrow=True):
        m = f' marker-end="url(#{HEADS[cls]})"' if arrow and cls in HEADS else ""
        self.el.append(f'<path class="{cls}" d="{d}"{m}/>')

    def line(self, x1, y1, x2, y2, cls="div"):
        self.el.append(f'<line class="{cls}" x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}"/>')

    def step(self, cx, cy, n):
        self.el.append(f'<circle class="dot" cx="{cx}" cy="{cy}" r="10.5"/>')
        self.text(cx, cy + 4, str(n), "dot-t", 11.5, anchor="middle")

    def pill(self, x, y, w, h, s, cls="pill", text_cls="muted", size=11.5, mono=False):
        self.rect(x, y, w, h, cls, rx=h / 2)
        c = ("mono " + text_cls).strip() if mono else text_cls
        self.text(x + w / 2, y + h / 2 + 4, s, c, size, 650, "middle")

    def node(self, x, y, w, h, title_s, sub=None, cls="box", sub2=None, title_cls="", sub_cls="muted", sub2_cls="muted", title_size=13.5, sub_size=11.5, accent=None):
        if accent:
            self.bar_rect(x, y, w, h, accent=accent, cls=cls)
        else:
            self.rect(x, y, w, h, cls)
        lines = 1 + (sub is not None) + (sub2 is not None)
        top = y + h / 2 - (lines - 1) * 9 + 4.5
        self.text(x + w / 2, top, title_s, title_cls, title_size, 650, "middle")
        if sub is not None:
            self.text(x + w / 2, top + 18, sub, sub_cls, sub_size, anchor="middle")
        if sub2 is not None:
            self.text(x + w / 2, top + 36, sub2, sub2_cls, sub_size, anchor="middle")

    def worker_stack(self, x, y, w, h, title_s, sub=None, sub2=None, cls="box", title_cls="", title_size=13.5, sub_size=11.5, accent=None):
        self.rect(x + 8, y - 8, w, h, "panel", rx=6)
        self.rect(x + 4, y - 4, w, h, "box", rx=6)
        self.node(x, y, w, h, title_s, sub, cls, sub2, title_cls=title_cls, title_size=title_size, sub_size=sub_size, accent=accent)

    def octagon(self, x, y, w, h, title_s, sub=None, cls="tint-hl", title_cls="hlt", cut=11, title_size=12.5, sub_size=11):
        pts = [
            (x + cut, y), (x + w - cut, y),
            (x + w, y + cut), (x + w, y + h - cut),
            (x + w - cut, y + h), (x + cut, y + h),
            (x, y + h - cut), (x, y + cut),
        ]
        self.poly(pts, cls)
        if sub is not None:
            self.text(x + w / 2, y + h / 2 - 4, title_s, title_cls, title_size, 700, "middle")
            self.text(x + w / 2, y + h / 2 + 13, sub, "muted", sub_size, anchor="middle")
        else:
            self.text(x + w / 2, y + h / 2 + 4, title_s, title_cls, title_size, 700, "middle")

    def kafka_log(self, x, y, w, h, title_s, sub=None, cls="box", accent="ok"):
        self.rect(x, y, w, h, cls, rx=5)
        seg_w = 9
        for i in range(4):
            sx = x + w - 40 + i * seg_w
            fill = "#f1f3f0" if i % 2 == 0 else "#fafbf9"
            self.el.append(f'<rect x="{sx}" y="{y + 6}" width="{seg_w - 2}" height="{h - 12}" rx="1.5" fill="{fill}" stroke="#c9cec7" stroke-width="0.9"/>')
        if accent != "grey":
            self.el.append(f'<rect x="{x + 0.7}" y="{y + 0.7}" width="4" height="{h - 1.4}" rx="2" fill="{ACCENT[accent]}"/>')
        self.text(x + 14, y + (22 if sub else h / 2 + 4.5), title_s, "", 12.5, 650)
        if sub:
            self.text(x + 14, y + 39, sub, "muted", 11)

    def db_cylinder(self, x, y, w, h, title_s, sub=None, cls="box", title_cls="", sub2=None, title_size=13.5, sub_size=11.5):
        ry = 8.0
        fill_map = {
            "box": "#ffffff", "box-new": "#ffffff", "box-hl": "#ffffff", "box-ok": "#ffffff",
            "tint-new": "#eef1f2", "tint-hl": "#f7f1ee", "tint-ok": "#f1f4ef",
        }
        stroke_map = {
            "box": "#c9cec7", "box-new": "#596d7d", "box-hl": "#775645", "box-ok": "#66765c",
            "tint-new": "#596d7d", "tint-hl": "#775645", "tint-ok": "#66765c",
        }
        fill = fill_map.get(cls, "#ffffff")
        stroke = stroke_map.get(cls, "#c9cec7")
        sw = 1.8 if cls != "box" else 1.35
        body_d = f"M{x},{y + ry} V{y + h - ry} A{w / 2},{ry} 0 0,0 {x + w},{y + h - ry} V{y + ry} Z"
        self.el.append(f'<path d="{body_d}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')
        self.el.append(f'<ellipse cx="{x + w / 2}" cy="{y + ry}" rx="{w / 2}" ry="{ry}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')
        lines = 1 + (sub is not None) + (sub2 is not None)
        cy = y + ry * 2 + (h - ry * 2) / 2
        top = cy - (lines - 1) * 8.5 + 3.5
        self.text(x + w / 2, top, title_s, title_cls, title_size, 700, "middle")
        if sub:
            self.text(x + w / 2, top + 17, sub, "muted", sub_size, anchor="middle")
        if sub2:
            self.text(x + w / 2, top + 34, sub2, "muted", sub_size, anchor="middle")

    def header(self, title_s, sub_s):
        self.text(24, 30, title_s, size=18, weight=700)
        self.text(24, 50, sub_s, "muted", size=12.5)

    def save(self):
        os.makedirs(ROOT, exist_ok=True)
        body = "\n".join(self.el)
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" '
            f'width="{self.w}" height="{self.h}" role="img" aria-labelledby="title desc" xml:space="preserve">\n'
            f'  <title id="title">{html.escape(self.title)}</title>\n'
            f'  <desc id="desc">{html.escape(self.desc)}</desc>\n'
            f"<style>{STYLE}</style>\n{DEFS}\n"
            f'<rect width="{self.w}" height="{self.h}" fill="#ffffff"/>\n'
            f"{body}\n</svg>\n"
        )
        out = os.path.join(ROOT, self.name)
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(svg)
        print(out)


# ================================================================ 00-overview
def fig_00_overview():
    f = Fig(
        "00-overview.svg", 960, 295,
        "Whole-document saves versus merged edits on document d42",
        "Alice types 'on ' before Friday while Bob types ' 5pm' at the end of 'Ship Friday'. Saving the whole document lets Bob overwrite Alice's text. Ordering and adjusting small edits merges both changes into 'Ship on Friday 5pm'.",
    )
    f.header("Concurrent typing on document d42", 'Both Alice and Bob start with "Ship Friday" and see their own typing immediately.')

    # Left panel: whole-document save trap
    f.rect(24, 68, 444, 206, "panel")
    f.text(40, 92, "WHOLE-DOCUMENT SAVE (OVERWRITES)", "band")
    f.node(40, 108, 196, 52, "Alice types 'on '", '"Ship on Friday"', cls="box", accent="grey")
    f.node(256, 108, 196, 52, "Bob types ' 5pm'", '"Ship Friday 5pm"', cls="box", accent="grey")
    f.path("M138,160 L138,186 L216,186", "ln-grey")
    f.path("M354,160 L354,186 L276,186", "ln-hl")
    f.text(128, 180, "1st save", "muted", 11.5, anchor="end")
    f.text(364, 180, "2nd save wins", "hlt", 11.5, 650, anchor="start")
    f.bar_rect(40, 200, 412, 58, accent="hl", cls="tint-hl")
    f.text(246, 223, 'Saved text: "Ship Friday 5pm"', "hlt", 13.5, 700, "middle")
    f.text(246, 244, "× Alice's 'on ' is silently lost", "hlt", 12, 600, "middle")

    # Right panel: ordered small edits
    f.rect(492, 68, 444, 206, "panel")
    f.text(508, 92, "ORDERED SMALL EDITS (BOTH SURVIVE)", "band")
    f.node(508, 108, 196, 52, "Alice sends small edit", 'insert "on " at pos 5', cls="box", accent="ok")
    f.node(724, 108, 196, 52, "Bob sends small edit", 'insert " 5pm" at pos 11', cls="box", accent="new")
    f.path("M606,160 L606,186 L684,186", "ln-ok")
    f.path("M822,160 L822,186 L744,186", "ln-new")
    f.text(596, 180, "1st: pos 5", "okt", 11.5, 650, anchor="end")
    f.text(832, 180, "2nd: 11 → 14", "newt", 11.5, 650, anchor="start")
    f.bar_rect(508, 200, 412, 58, accent="ok", cls="tint-ok")
    f.text(714, 223, 'Merged text: "Ship on Friday 5pm"', "okt", 13.5, 700, "middle")
    f.text(714, 244, "✓ Both screens converge on the same text", "okt", 12, 600, "middle")

    f.save()


# ================================================================ 01-problem-sizing
def fig_01_problem_sizing():
    f = Fig(
        "01-problem-sizing.svg", 960, 260,
        "Problem-level sizing pipelines for Inkwell",
        "Three calculations from product targets: 100B daily keystrokes compress via solo batching to 28B edits/day (1M/s peak); 2B documents with 20 saved versions require 2 PB logical history; one busy document with 100 editors and 5,000 viewers reaches 510,000 deliveries/s without batching.",
    )
    f.header("Three ceilings derived from product targets", "Problem-level inputs only, before choosing storage engines or server topology.")

    rows = [
        ("1", "WRITE RATE", "50M DAU × 2K keys", "100B keys/day", "Solo batching (80% ÷ 10)", "28B edits/day", "1M edits/s peak", "ok"),
        ("2", "HISTORY VOLUME", "2B docs × 50 KB", "100 TB live", "× 20 saved versions", "2 PB versions", "History dominates GB", "new"),
        ("3", "SINGLE-DOC FAN-OUT", "20 typing × 5/s", "100 edits/s", "× 5,100 open clients", "510K msgs/s", "Fan-out breaks first", "hl"),
    ]
    for i, (num, label, inp, mid, factor, out1, out2, acc) in enumerate(rows):
        y = 70 + i * 60
        f.step(38, y + 23, num)
        f.text(58, y + 17, label, "band")
        f.node(58, y + 22, 168, 30, inp, cls="box", title_size=12)
        f.path(f"M226,{y + 37} H250", "ln-grey")
        f.node(252, y + 22, 140, 30, mid, cls="box", title_size=12.5)
        f.path(f"M392,{y + 37} H418", "ln-grey")
        f.pill(420, y + 24, 174, 26, factor, cls=f"pill-{acc}", text_cls=f"{acc}t" if acc != "new" else "newt", size=11)
        f.path(f"M594,{y + 37} H620", f"ln-{acc}")
        f.bar_rect(622, y + 20, 146, 34, accent=acc, cls="box")
        f.text(697, y + 41, out1, "", 12.5, 700, "middle")
        f.path(f"M768,{y + 37} H792", f"ln-{acc}")
        f.rect(794, y + 20, 144, 34, f"tint-{acc}")
        tc = "okt" if acc == "ok" else ("hlt" if acc == "hl" else "newt")
        f.text(866, y + 41, out2, tc, 12, 700, "middle")

    f.save()


# ================================================================ 02-baseline-architecture
def fig_02_baseline_architecture():
    f = Fig(
        "02-baseline-architecture.svg", 960, 290,
        "Minimal five-component baseline architecture",
        "Clients maintain a live WebSocket to a Document Server holding one in-memory room per open document. The room verifies roles via the Permission Service, appends ordered revisions to the Revision Log, and stores periodic snapshots in Object Storage.",
    )
    f.header("Minimal baseline architecture (5 components)", "One Document Server orders edits for each open document, persists them, and broadcasts committed revisions.")

    # Clients
    f.node(24, 90, 145, 58, "Alice's Client", "local copy + WebSocket", cls="box", accent="ok")
    f.node(24, 186, 145, 58, "Bob's Client", "local copy + WebSocket", cls="box", accent="new")

    # Document Server / Room
    f.rect(270, 82, 270, 174, "panel")
    f.text(286, 105, "DOCUMENT SERVER", "band")
    f.bar_rect(286, 118, 238, 122, accent="ok", cls="box-ok")
    f.text(405, 144, "Room for d42", "okt", 14.5, 700, "middle")
    f.text(405, 165, "In-memory text + recent revisions", "muted", 11.5, anchor="middle")
    f.text(405, 184, "Single serialized message queue", "muted", 11.5, anchor="middle")
    f.pill(310, 198, 190, 26, "OT (text) · LWW (boards)", cls="pill-ok", text_cls="okt", size=11)

    # Stores / Services on right
    f.node(668, 74, 264, 52, "Permission Service", "role check on open & edit", cls="box", accent="new")
    f.db_cylinder(668, 142, 264, 62, "Revision Log", "durable ordered edits per doc", cls="tint-ok", title_cls="okt")
    f.db_cylinder(668, 218, 264, 58, "Object Storage", "snapshots & uploaded media", cls="box", title_cls="")

    # Arrows
    f.path("M169,119 H268", "ln-ok")
    f.path("M268,131 H169", "ln-grey")
    f.text(218, 112, "edit", "okt", 11.5, 650, "middle")
    f.text(218, 146, "ack / rev", "muted", 11, anchor="middle")

    f.path("M169,215 H268", "ln-new")
    f.path("M268,227 H169", "ln-grey")
    f.text(218, 208, "edit", "newt", 11.5, 650, "middle")
    f.text(218, 242, "ack / rev", "muted", 11, anchor="middle")

    f.path("M540,126 L666,100", "ln-new")
    f.path("M540,174 H666", "ln-ok")
    f.path("M540,214 L666,246", "ln-dash")

    f.step(218, 88, 1)
    f.step(602, 160, 2)
    f.step(602, 244, 3)

    f.text(602, 190, "commit first", "okt", 11.5, 650, "middle")
    f.text(602, 98, "check role", "newt", 11, anchor="middle")
    f.text(602, 268, "snapshots", "muted", 11, anchor="middle")

    f.save()


# ================================================================ 03-edit-path
def fig_03_edit_path():
    f = Fig(
        "03-edit-path.svg", 960, 395,
        "Sequence trace of Alice's and Bob's concurrent edits on d42",
        "Alice sends A7:31 insert(5, 'on ') with base 1012; the room appends rev 1013 and then acknowledges and broadcasts it. Bob sends B3:12 insert(11, ' 5pm') with base 1012; the room transforms it past 1013 to insert(14, ' 5pm'), commits rev 1014, then acknowledges and broadcasts it.",
    )
    f.header("Following two concurrent edits on d42", 'Both clients start at rev 1012: "Ship Friday". Commit to the Revision Log always happens before ack or broadcast.')

    xs = [110, 415, 665, 865]
    actors = [
        ("Alice (A7)", "shows 'Ship on Friday'"),
        ("Room for d42", "head = 1012"),
        ("Revision Log", "3-zone majority commit"),
        ("Bob (B3)", "shows 'Ship Friday 5pm'"),
    ]
    for x, (t, s) in zip(xs, actors):
        f.node(x - 86, 66, 172, 46, t, s, cls="box")
        f.line(x, 112, x, 376, "ln-dash")

    # Step 1: Alice sends A7:31
    y = 142
    f.path(f"M{xs[0]},{y} H{xs[1] - 4}", "ln-ok")
    f.mono(262, y - 6, 'A7:31 base=1012 insert(5,"on ")', "okt", 11.5, 650, "middle")
    f.step(xs[0] + 18, y, 1)

    # Step 2: Room commits 1013
    y = 176
    f.path(f"M{xs[1]},{y} H{xs[2] - 4}", "ln-ok")
    f.mono(540, y - 6, "append rev 1013", "okt", 11.5, 650, "middle")
    f.path(f"M{xs[2]},{y + 18} H{xs[1] + 4}", "ln-dash-ok")
    f.text(540, y + 32, "committed (2/3 zones, ~10 ms)", "okt", 11, anchor="middle")
    f.step(xs[1] + 20, y, 2)

    # Step 3: Ack Alice + Broadcast to Bob
    y = 224
    f.path(f"M{xs[1]},{y} H{xs[0] + 4}", "ln-grey")
    f.mono(262, y - 6, "ack A7:31 → rev 1013", "muted", 11.5, anchor="middle")
    f.path(f"M{xs[1]},{y} H{xs[3] - 4}", "ln-ok")
    f.mono(765, y - 6, 'rev 1013: insert(5,"on ")', "okt", 11, anchor="middle")
    f.step(xs[1] - 20, y, 3)

    # Step 4: Bob sends B3:12 (concurrent, base 1012)
    y = 266
    f.path(f"M{xs[3]},{y} H{xs[1] + 4}", "ln-new")
    f.mono(640, y - 6, 'B3:12 base=1012 insert(11," 5pm")', "newt", 11.5, 650, "middle")
    f.step(xs[3] - 20, y, 4)

    # Transform pill on room
    f.pill(xs[1] - 110, 278, 220, 24, "OT past 1013: pos 11 → 14", cls="pill-new", text_cls="newt", size=11.5, mono=True)

    # Step 5: Room commits 1014
    y = 324
    f.path(f"M{xs[1]},{y} H{xs[2] - 4}", "ln-new")
    f.mono(544, y - 6, 'append rev 1014: insert(14," 5pm")', "newt", 11, 650, "middle")
    f.path(f"M{xs[2]},{y + 16} H{xs[1] + 4}", "ln-dash-new")
    f.step(xs[1] - 18, y, 5)

    # Step 6: Ack Bob + Broadcast to Alice
    y = 358
    f.path(f"M{xs[1]},{y} H{xs[3] - 4}", "ln-grey")
    f.mono(765, y - 6, "ack B3:12 → rev 1014", "muted", 11, anchor="middle")
    f.path(f"M{xs[1]},{y} H{xs[0] + 4}", "ln-new")
    f.mono(262, y - 6, 'rev 1014: insert(14," 5pm")', "newt", 11, anchor="middle")
    f.step(xs[0] + 18, y, 6)

    f.save()


# ================================================================ 04-open-and-join
def fig_04_open_and_join():
    f = Fig(
        "04-open-and-join.svg", 960, 250,
        "Opening document d42 without missing a revision",
        "When no room is active, the server loads snapshot 1000 from Object Storage and replays revisions 1001 to 1015 from the Revision Log. In one atomic queue turn, it adds the client to the room and sends state at 1015 before streaming revision 1016 and onward.",
    )
    f.header("Opening a cold document without a revision gap", "Rebuilding state from snapshot + tail log, then atomically subscribing and snapshotting memory.")

    # Left: load cold room
    f.db_cylinder(24, 78, 185, 62, "Object Storage", "snapshot rev 1000 (~50 ms)", cls="box")
    f.db_cylinder(24, 162, 185, 62, "Revision Log", "revs 1001..1015 (~10 ms)", cls="box")

    f.path("M209,109 H278", "ln-grey")
    f.path("M209,193 H278", "ln-grey")
    f.step(244, 109, 1)

    # Middle: Room state + atomic turn
    f.rect(280, 74, 344, 154, "panel")
    f.text(296, 97, "ROOM FOR d42 (SINGLE QUEUE)", "band")
    f.bar_rect(296, 108, 312, 46, accent="new", cls="box")
    f.text(452, 128, "Replay 1001..1015 in memory (~5 ms)", "", 12.5, 650, "middle")
    f.mono(452, 145, 'head = 1015 · "Ship on Friday 5pm!"', "newt", 11.5, anchor="middle")

    f.bar_rect(296, 164, 312, 52, accent="ok", cls="tint-ok")
    f.text(452, 184, "Atomic join turn (no interleaving)", "okt", 12.5, 700, "middle")
    f.text(452, 203, "1) Add client to subscriber list   2) Copy state @ 1015", "muted", 11.2, anchor="middle")
    f.step(296, 164, 2)

    # Right: Ordered WebSocket stream to client
    f.path("M624,148 H686", "ln-ok")
    f.step(655, 148, 3)

    f.rect(688, 74, 248, 154, "box-ok")
    f.text(704, 97, "ORDERED WEBSOCKET TO CLIENT", "band")
    f.rect(704, 108, 216, 40, "cell-ok")
    f.mono(812, 126, "opened {rev: 1015, content}", "okt", 11.2, 650, "middle")
    f.text(812, 141, "initial full state", "muted", 10.5, anchor="middle")

    f.path("M812,148 V164", "ln-ok")
    f.rect(704, 166, 216, 48, "cell-new")
    f.mono(812, 185, "revs [1016], [1017], ...", "newt", 11.5, 650, "middle")
    f.text(812, 203, "client verifies zero rev gaps", "muted", 10.8, anchor="middle")

    f.save()


# ================================================================ 05-revision-log-schema
def fig_05_revision_log_schema():
    f = Fig(
        "05-revision-log-schema.svg", 960, 325,
        "Storage layout of doc_heads and revisions sharded by doc_id",
        "Shard 42 holds both doc_heads and revisions for document d42 so every append runs in one local transaction. doc_heads gates head_rev before inserting into revisions, while a unique index on (doc_id, client_id, client_seq) prevents duplicate commits on client retries.",
    )
    f.header("Revision log storage layout (Shard 42 · 3 AZ majority commit)", "Sharding both tables by doc_id keeps head-row locking, uniqueness checks, and revision inserts in one single-shard transaction.")

    f.rect(24, 66, 912, 240, "panel")
    f.text(40, 88, "SHARD 42  (OWNED BY doc_id = 'd42' · REPLICATED ACROSS AZ-a, AZ-b, AZ-c)", "band")

    # Table 1: doc_heads (before -> after)
    f.rect(40, 100, 408, 86, "box")
    f.text(54, 119, "doc_heads", "", 13, 700)
    f.pill(140, 105, 118, 20, "PK (doc_id)", cls="pill-new", text_cls="newt", size=10.5, mono=True)
    f.line(40, 129, 448, 129, "div")
    f.mono(54, 145, "doc_id    head_rev", "muted", 11.5, 650)
    f.rect(50, 152, 180, 26, "cell")
    f.mono(58, 169, "d42       1012  (before)", "muted", 11.5)
    f.path("M234,165 H254", "ln-ok")
    f.rect(256, 152, 182, 26, "cell-ok")
    f.mono(264, 169, "d42       1014  (after)", "okt", 11.5, 650)

    # Atomic transaction callout box
    f.bar_rect(468, 100, 452, 86, accent="ok", cls="tint-ok")
    f.text(484, 119, "Single-shard conditional append (Alice's rev 1013)", "okt", 12.5, 700)
    f.mono(484, 139, "UPDATE doc_heads SET head_rev = 1013", "", 11.2)
    f.mono(484, 155, " WHERE doc_id='d42' AND head_rev=1012;  -- must hit 1 row", "okt", 11.2, 650)
    f.mono(484, 171, "INSERT INTO revisions ('d42', 1013, 'A7', 31, ...); COMMIT;", "", 11.2)
    f.step(468, 100, 1)

    # Table 2: revisions
    f.rect(40, 202, 880, 92, "box")
    f.text(54, 222, "revisions", "", 13, 700)
    f.pill(134, 207, 142, 20, "PK (doc_id, rev)", cls="pill-new", text_cls="newt", size=10.5, mono=True)
    f.pill(286, 207, 250, 20, "UNIQUE (doc_id, client_id, client_seq)", cls="pill-ok", text_cls="okt", size=10.5, mono=True)
    f.step(552, 217, 2)
    f.line(40, 232, 920, 232, "div")
    f.mono(54, 248, "doc_id   rev    client_id  client_seq  user_id  committed_at          fmt  op", "muted", 11, 650)
    f.rect(48, 254, 864, 17, "cell-ok")
    f.mono(54, 266, 'd42      1013   A7         31          alice    2026-11-30T15:04:05Z  1    insert(5, "on ")', "okt", 11)
    f.rect(48, 273, 864, 17, "cell-new")
    f.mono(54, 285, 'd42      1014   B3         12          bob      2026-11-30T15:04:05Z  1    insert(14, " 5pm")', "newt", 11)

    f.save()


# ================================================================ 06-batched-appends
def fig_06_batched_appends():
    f = Fig(
        "06-batched-appends.svg", 960, 255,
        "Group-commit pipelining in a room",
        "While transaction 1 commits revision 1013 over 10 ms, the room transforms and numbers edits 1014 to 1016 in memory without acknowledging or broadcasting them. Once transaction 1 commits, the room shares 1013 and commits 1014 to 1016 together in transaction 2.",
    )
    f.header("Group-commit batching: 100/s → 5,000 edits/s per document", "Only one transaction is in flight per room, while incoming edits transform speculatively in memory and wait for commit before broadcast.")

    # Time axis
    f.path("M165,222 H928", "ln-grey")
    for x, lbl in [(175, "0 ms"), (465, "10 ms"), (755, "20 ms"), (915, "time")]:
        f.line(x, 217, x, 227, "ln-grey")
        f.text(x, 242, lbl, "muted", 11.5, anchor="middle")

    # Lane 1: Room memory
    f.text(24, 108, "Room memory", "", 13, 700)
    f.text(24, 125, "(transform & queue)", "muted", 11)
    f.rect(175, 84, 70, 42, "cell-ok")
    f.mono(210, 109, "1013", "okt", 12, 700, "middle")

    f.rect(258, 84, 198, 42, "cell-new")
    f.mono(357, 103, "1014 · 1015 · 1016", "newt", 12, 700, "middle")
    f.text(357, 119, "buffered · NOT visible yet", "muted", 10.5, anchor="middle")
    f.step(357, 74, 1)

    # Lane 2: Revision Log
    f.text(24, 174, "Revision Log", "", 13, 700)
    f.text(24, 191, "(3-zone commit)", "muted", 11)
    f.bar_rect(175, 152, 285, 44, accent="ok", cls="tint-ok")
    f.text(318, 172, "Tx 1: append rev 1013", "okt", 12.5, 700, "middle")
    f.text(318, 188, "2/3 zones (~10 ms)", "muted", 11, anchor="middle")

    f.bar_rect(470, 152, 285, 44, accent="new", cls="tint-new")
    f.text(612, 172, "Tx 2: batch 1014..1016 (up to 50)", "newt", 12.5, 700, "middle")
    f.text(612, 188, "1 head update + 3 rows (~10 ms)", "muted", 11, anchor="middle")

    # Commit markers & broadcast pills
    f.path("M460,152 V126", "ln-ok")
    f.pill(474, 88, 188, 32, "✓ ack & broadcast 1013", cls="pill-ok", text_cls="okt", size=11.5)
    f.step(474, 104, 2)

    f.path("M755,152 V126", "ln-new")
    f.pill(768, 88, 168, 32, "✓ ack & share 1014..16", cls="pill-new", text_cls="newt", size=11)
    f.step(768, 104, 3)

    f.save()


# ================================================================ 07-client-states
def fig_07_client_states():
    f = Fig(
        "07-client-states.svg", 960, 300,
        "Bob's client state machine with one edit in flight and one buffer",
        "Bob starts with 'Ship Friday 5pm!' on screen, B3:12 in flight, and '!' buffered. When Alice's rev 1013 arrives, Bob transforms 1013 past both local edits and shifts both local edits by +3. When rev 1014 acknowledges B3:12, the client sends the buffer as B3:13 with base 1014.",
    )
    f.header("Client state machine: one edit in flight + local buffer (Bob · B3)", "Every sent edit anchors to a committed server base; additional typing merges into one local buffer.")

    cols = [
        ("1. Bob types ' 5pm' then '!'", '"Ship Friday 5pm!"', 'B3:12 base=1012\ninsert(11, " 5pm")', 'insert(15, "!")', "box"),
        ("2. Rev 1013 arrives: ins(5,'on ')", '"Ship on Friday 5pm!"', 'B3:12 (shifted)\ninsert(14, " 5pm")', 'insert(18, "!")', "tint-new"),
        ("3. Rev 1014 acks B3:12", '"Ship on Friday 5pm!"', 'B3:13 base=1014\ninsert(18, "!")', '(empty, promoted)', "tint-ok"),
    ]
    xs = [24, 344, 664]
    for i, ((head, scr, infl, buf, cls), x) in enumerate(zip(cols, xs)):
        f.rect(x, 68, 272, 212, "panel")
        f.text(x + 14, 90, head, "", 12.5, 700)

        # Screen box
        f.rect(x + 14, 102, 244, 44, "box")
        f.text(x + 24, 118, "SCREEN (immediate)", "band")
        f.mono(x + 24, 137, scr, "okt" if i >= 1 else "", 12, 650)

        # In-flight box
        f.rect(x + 14, 156, 244, 54, cls if i > 0 else "cell-new")
        f.text(x + 24, 172, "IN FLIGHT (max 1)", "band")
        l1, l2 = infl.split("\n")
        f.mono(x + 24, 189, l1, "newt" if i < 2 else "okt", 11.5, 650)
        f.mono(x + 24, 203, l2, "", 11.5)

        # Buffer box
        f.rect(x + 14, 220, 244, 46, "cell" if i < 2 else "box-dash")
        f.text(x + 24, 236, "LOCAL BUFFER (IndexedDB)", "band")
        f.mono(x + 24, 255, buf, "muted" if i == 2 else "", 11.5)

    f.path("M296,174 H342", "ln-new")
    f.step(319, 152, 1)
    f.path("M616,174 H662", "ln-ok")
    f.step(639, 152, 2)

    f.save()


# ================================================================ 08-placement-and-store
def fig_08_placement_and_store():
    f = Fig(
        "08-placement-and-store.svg", 960, 330,
        "Edge routing, slot placement store, and doc_heads epoch fencing",
        "Clients hold WebSockets to stateless Edge Servers. Edges hash d42 to slot 812, consult their cached copy of Placement Service's slot_owner table to route to Document Server S4 (epoch 307), and S4 passes epoch 307 to the doc_heads gate on every append.",
    )
    f.header("Single-owner routing, Placement Service store, and epoch gate", "Decoupling WebSocket Edges from 400 Document Servers keeps connections alive when a slot moves.")

    # Left: Clients -> Edge
    f.node(24, 90, 122, 56, "Clients", "10M WebSockets", cls="box")
    f.path("M146,118 H182", "ln-grey")
    f.worker_stack(184, 90, 162, 68, "Edge Servers (72)", "200K conns/edge", "caches slot_owner map", cls="box-new", title_cls="newt")
    f.step(265, 68, 1)

    # Middle: Document Server S4
    f.path("M354,124 H454", "ln-ok")
    f.mono(404, 114, "slot 812 → S4", "okt", 11, 650, "middle")
    f.worker_stack(456, 90, 190, 68, "Doc Server S4 (of 400)", "≤20,000 rooms/server", "d42 · epoch 307", cls="box-ok", title_cls="okt")
    f.step(551, 68, 2)

    # Right: Epoch fence octagon -> Revision Log
    f.path("M654,124 H692", "ln-ok")
    f.octagon(694, 92, 114, 64, "EPOCH GATE", "epoch = 307", cls="tint-ok", title_cls="okt", cut=10)
    f.path("M808,124 H838", "ln-ok")
    f.db_cylinder(840, 90, 98, 68, "Rev Log", "doc_heads", cls="tint-ok", title_cls="okt", title_size=12.5, sub_size=11)
    f.step(751, 68, 3)

    # Bottom: Placement Service authoritative store (etcd)
    f.rect(24, 192, 912, 122, "panel")
    f.text(40, 214, "PLACEMENT SERVICE STORAGE LAYOUT (etcd · 3 OR 5 ZONES · 65,536 VIRTUAL SLOTS)", "band")

    # Table 1: slot_owner
    f.rect(40, 224, 330, 78, "box")
    f.text(52, 242, "slot_owner", "", 12.5, 700)
    f.pill(134, 228, 178, 19, "slot = hash(doc_id) % 65536", cls="pill-new", text_cls="newt", size=10, mono=True)
    f.line(40, 251, 370, 251, "div")
    f.mono(52, 267, "slot    server   epoch  (global counter)", "muted", 11, 650)
    f.rect(48, 273, 314, 21, "cell-ok")
    f.mono(54, 288, "812     S4       307    (d42 lives here)", "okt", 11, 650)

    # Table 2: server_lease
    f.rect(390, 224, 260, 78, "box")
    f.text(402, 242, "server_lease", "", 12.5, 700)
    f.pill(496, 228, 144, 19, "10 s TTL · renew 3 s", cls="pill-new", text_cls="newt", size=10)
    f.line(390, 251, 650, 251, "div")
    f.mono(402, 267, "server   lease_expires_at", "muted", 11, 650)
    f.rect(398, 273, 244, 21, "cell")
    f.mono(404, 288, "S4       15:04:10Z  (~130/s total)", "", 11)

    # Table 3: doc_heads updated with epoch
    f.rect(670, 224, 250, 78, "box")
    f.text(682, 242, "doc_heads (+ epoch)", "", 12.5, 700)
    f.line(670, 251, 920, 251, "div")
    f.mono(682, 267, "doc_id  epoch  head_rev", "muted", 11, 650)
    f.rect(678, 273, 234, 21, "cell-ok")
    f.mono(684, 288, "d42     307    1015", "okt", 11, 650)

    # Watch & lease arrows from Placement Service up to Edge and S4
    f.path("M281,192 V156", "ln-dash-new")
    f.text(289, 179, "watch map", "newt", 10.5)
    f.path("M549,154 V190", "ln-dash")
    f.text(557, 179, "renew 1 lease/server", "muted", 10.5)

    f.save()


# ================================================================ 09-takeover
def fig_09_takeover():
    f = Fig(
        "09-takeover.svg", 960, 325,
        "Fenced takeover when S4 pauses and S9 claims slot 812",
        "At t=0 S4 renews its lease and pauses with B3:14 in memory. At t=10s S4's lease expires. At t=10.5s S9 gets slot 812 with epoch 312, writes epoch 312 to doc_heads BEFORE reading revisions through 1015, and saves Bob's retry as 1016. When S4 wakes at t=15s, its append with epoch 307 matches zero rows and rolls back.",
    )
    f.header("Safe takeover: fence doc_heads before reading the log", "A paused server (S4) can wake up after its lease expires; only the database epoch check stops stale appends.")

    # Time axis
    f.path("M145,286 H930", "ln-grey")
    ticks = [(160, "0 s"), (390, "10 s"), (490, "10.5 s"), (660, "12 s"), (830, "15 s")]
    for tx, lbl in ticks:
        f.line(tx, 74, tx, 290, "div")
        f.text(tx, 306, lbl, "muted", 11.5, 650, "middle")

    # Lane 1: S4 (old owner, epoch 307)
    f.text(24, 108, "S4 (old owner)", "hlt", 12.5, 700)
    f.mono(24, 124, "epoch = 307", "muted", 11)
    f.rect(160, 88, 230, 36, "tint-hl")
    f.text(275, 105, "GC pause / partition (holds B3:14)", "hlt", 11.5, 650, "middle")
    f.text(275, 120, "lease active until 10 s", "muted", 10.5, anchor="middle")
    f.step(160, 88, 1)

    f.pill(342, 130, 96, 22, "lease expired", cls="pill-hl", text_cls="hlt", size=10.5)

    # S4 wakes at 15s
    f.rect(760, 88, 166, 44, "tint-hl")
    f.text(843, 108, "S4 wakes & appends", "hlt", 11.5, 700, "middle")
    f.mono(843, 124, "epoch=307 → 0 rows ×", "hlt", 11, 700, "middle")
    f.step(843, 80, 4)

    # Lane 2: Placement + S9 (new owner, epoch 312)
    f.text(24, 190, "S9 (new owner)", "okt", 12.5, 700)
    f.mono(24, 206, "epoch = 312", "okt", 11, 650)

    f.bar_rect(445, 166, 178, 52, accent="ok", cls="tint-ok")
    f.text(534, 188, "1) Write epoch=312 first", "okt", 11.5, 700, "middle")
    f.text(534, 206, "2) Read log ≤ 1015", "okt", 11.5, 650, "middle")
    f.step(490, 158, 2)

    f.bar_rect(638, 166, 152, 52, accent="new", cls="box-new")
    f.text(714, 188, "Bob resends B3:14", "newt", 11.5, 650, "middle")
    f.mono(714, 206, "commit rev 1016 ✓", "okt", 11.5, 700, "middle")
    f.step(660, 158, 3)

    # Lane 3: doc_heads state
    f.text(24, 254, "doc_heads row", "", 12.5, 700)
    f.rect(160, 236, 304, 34, "cell")
    f.mono(312, 257, "epoch=307 · head_rev=1015", "muted", 11.5, anchor="middle")
    f.rect(470, 236, 178, 34, "cell-ok")
    f.mono(559, 257, "epoch=312 · head=1015", "okt", 11.2, 650, "middle")
    f.rect(654, 236, 272, 34, "cell-ok")
    f.mono(790, 257, "epoch=312 · head=1016 (blocks 307)", "okt", 11.2, 700, "middle")

    # Arrows to doc_heads
    f.path("M534,218 V234", "ln-ok")
    f.path("M714,218 V234", "ln-new")
    f.path("M843,132 V234", "ln-dash-hl")

    f.save()


# ================================================================ 10-history-and-snapshots
def fig_10_history_and_snapshots():
    f = Fig(
        "10-history-and-snapshots.svg", 960, 348,
        "Snapshots, version history replay, and forward-only restore",
        "Snapshots every 500 revisions bound cold-open replay to at most 500 rows. Viewing Tuesday 3 pm loads snapshot 500 and replays through rev 842. Restoring rev 1012 computes a diff and appends rev 1016 rather than rolling head_rev backward.",
    )
    f.header("Snapshots, point-in-time replay, and forward-only restore", "Revisions stay immutable and append-only; checked snapshots allow pruning log rows older than 30 days.")

    # Top: Log strip + snapshots
    f.rect(24, 68, 912, 152, "panel")
    f.text(40, 88, "REVISION TIMELINE FOR d42 (APPEND-ONLY)", "band")

    # Revision strip
    f.rect(40, 124, 880, 30, "cell")
    marks = [
        (78, "500", "snap", "new"),
        (280, "842", "Tue 3pm", "new"),
        (468, "1000", "snap", "ok"),
        (615, "1012", "target", "hl"),
        (730, "1015", "head", "ok"),
        (862, "1016", "restore", "ok"),
    ]
    for mx, rev, lbl, acc in marks:
        f.circle(mx, 139, 6, f"tint-{acc}")
        f.mono(mx, 118, f"rev {rev}", f"{acc}t" if acc != "new" else "newt", 11, 700, "middle")
        f.text(mx, 169, lbl, "muted", 10.5, anchor="middle")

    # Replay arcs
    f.path("M84,139 Q180,104 274,139", "ln-new")
    f.text(180, 102, "1) Replay 501..842 (view history)", "newt", 11, 650, "middle")

    f.path("M474,139 Q600,104 724,139", "ln-ok")
    f.text(600, 102, "2) Open room: snap 1000 + 1001..1015", "okt", 11, 650, "middle")

    f.path("M615,174 Q738,204 862,174", "ln-hl")
    f.text(738, 211, "3) Restore 1012 → append diff as rev 1016 (never roll head back)", "hlt", 11, 650, "middle")

    # Bottom: Authoritative metadata tables + object key
    f.rect(24, 234, 470, 96, "box")
    f.text(38, 254, "snapshots  (metadata table)", "", 12.5, 700)
    f.pill(232, 239, 248, 20, "PK (doc_id, generation, rev, hash)", cls="pill-new", text_cls="newt", size=10, mono=True)
    f.line(24, 264, 494, 264, "div")
    f.mono(38, 281, "object_key: snapshots/d42/3/1000-9f2c", "okt", 11.2, 650)
    f.text(38, 300, "Embeds content + last client_seq map (for idempotency)", "muted", 11)
    f.text(38, 318, "checked_at set only after replay-hash verification", "muted", 11)

    f.rect(510, 234, 426, 96, "box")
    f.text(524, 254, "versions  (named checkpoints)", "", 12.5, 700)
    f.pill(782, 239, 142, 20, "PK (doc_id, version_id)", cls="pill-ok", text_cls="okt", size=10, mono=True)
    f.line(510, 264, 936, 264, "div")
    f.mono(524, 281, "d42 · v19 · rev=1012 · 'Before launch' · key=...", "", 11)
    f.text(524, 300, "Retained after 30-day revision log pruning:", "muted", 11)
    f.text(524, 318, "≤30d all revs · ≤1y named + 1/day · >1y named + 1/mo", "newt", 11, 650)

    f.save()


# ================================================================ 11-formatting
def fig_11_formatting():
    f = Fig(
        "11-formatting.svg", 960, 295,
        "Concurrent bold formatting and text insertion: convergence versus intention",
        "From 'Ship on Friday 5pm!', Alice bolds 'on Friday' (5..14) while Bob inserts 'next ' at 8 (rev 1016). Ignoring concurrent inserts leaves 'next ' unbolded; growing the range only on the server diverges from Alice's client; applying the rule in both transform directions makes every screen bold 'on next Friday'.",
    )
    f.header('Formatting + concurrent insert on "Ship on Friday 5pm!"', 'Alice: format(5, 14, bold) on "on Friday"   ·   Bob: rev 1016 insert(8, "next ")')

    # Column headers
    f.text(30, 84, "TRANSFORM RULE", "band")
    f.text(335, 84, "SERVER (AFTER ALICE'S FORMAT)", "band")
    f.text(650, 84, "ALICE'S CLIENT (AFTER BOB'S INSERT)", "band")
    f.line(24, 92, 936, 92, "div")

    rows = [
        ("1. No range growth", "Converges (TP1 ✓), loses intent", "Ship ", "on ", False, "next ", False, "Friday", True, "Ship ", "on ", False, "next ", False, "Friday", True, "hl", "plain 'next '"),
        ("2. One-way growth only", "Breaks TP1 (copies diverge ×)", "Ship ", "on ", True, "next ", True, "Friday", True, "Ship ", "on ", True, "next ", False, "Friday", True, "hl", "MISMATCH ×"),
        ("3. Bidirectional growth", "Converges + preserves intent ✓", "Ship ", "on ", True, "next ", True, "Friday", True, "Ship ", "on ", True, "next ", True, "Friday", True, "ok", "MATCH ✓"),
    ]
    # Note: row 1 "on " IS bold, only "next " is plain! Fix booleans cleanly below.
    specs = [
        ("1. No range growth", "TP1 ✓ · loses Alice's intent", [("Ship ", False), ("on ", True), ("next ", False), ("Friday", True)], [("Ship ", False), ("on ", True), ("next ", False), ("Friday", True)], "pill-hl", "hlt", "INTENT LOST"),
        ("2. Server-only growth", "TP1 × · screens diverge!", [("Ship ", False), ("on next Friday", True)], [("Ship ", False), ("on ", True), ("next ", False), ("Friday", True)], "pill-hl", "hlt", "DIVERGES ×"),
        ("3. Bidirectional rule", "TP1 ✓ · preserves intent ✓", [("Ship ", False), ("on next Friday", True)], [("Ship ", False), ("on next Friday", True)], "pill-ok", "okt", "CONVERGED ✓"),
    ]
    for i, (name, sub, srv, cli, pcls, tcls, badge) in enumerate(specs):
        y = 104 + i * 62
        f.rect(24, y, 912, 52, "tint-ok" if i == 2 else "box")
        f.text(38, y + 22, name, "okt" if i == 2 else "", 13, 700)
        f.text(38, y + 40, sub, tcls if i < 2 else "okt", 11.2)

        def draw_runs(start_x, runs):
            cx = start_x
            for txt, is_bold in runs:
                w_est = len(txt) * 7.8 + (6 if is_bold else 0)
                if is_bold:
                    f.rect(cx - 2, y + 12, w_est, 26, "cell-ok" if i == 2 else "cell-new", rx=3)
                    f.mono(cx + 2, y + 30, txt, "", 12.5, 700)
                else:
                    f.mono(cx, y + 30, txt, "hlt" if txt.strip() == "next" else "muted", 12.5)
                cx += w_est + 2

        draw_runs(335, srv)
        draw_runs(650, cli)
        f.pill(834, y + 14, 94, 24, badge, cls=pcls, text_cls=tcls, size=10)

    f.save()


# ================================================================ 12-board-layers
def fig_12_board_layers():
    f = Fig(
        "12-board-layers.svg", 960, 286,
        "Two-layer local state prevents flicker on board w9",
        "Alice drops note N5 at (400, 120) in her local layer while server layer is (100, 80). Bob's rev 58 updates server layer to (250, 300) without flickering Alice's screen. When rev 59 acknowledges Alice's drop, server layer becomes (400, 120) and local layer clears; on rejection, local clears to reveal (250, 300).",
    )
    f.header("Board w9 · note N5: two-layer client state stops drag flicker", "Display prefers the unacknowledged local layer over the server layer until ack or reject clears it.")

    steps = [
        ("1. Alice drops N5", "Server: (100, 80)", "Local: (400, 120)", "Screen: (400, 120)", "new"),
        ("2. Bob's rev 58 arrives", "Server: (250, 300)", "Local: (400, 120)", "Screen: (400, 120)", "new"),
        ("3a. Rev 59 acks Alice", "Server: (400, 120)", "Local: empty", "Screen: (400, 120) ✓", "ok"),
        ("3b. If Alice rejected", "Server: (250, 300)", "Local: empty", "Screen: (250, 300)", "hl"),
    ]
    xs = [24, 256, 488, 720]
    for i, ((t, srv, loc, scr, acc), x) in enumerate(zip(steps, xs)):
        f.rect(x, 70, 214, 176, "panel")
        f.text(x + 12, 92, t, f"{acc}t" if acc != "new" else "newt", 12.5, 700)

        f.rect(x + 12, 104, 190, 38, "box")
        f.text(x + 20, 118, "SERVER LAYER", "band")
        f.mono(x + 20, 134, srv.replace("Server: ", ""), "", 11.5)

        f.rect(x + 12, 150, 190, 38, "cell-new" if i < 2 else "box-dash")
        f.text(x + 20, 164, "LOCAL LAYER (unacked)", "band")
        f.mono(x + 20, 180, loc.replace("Local: ", ""), "newt" if i < 2 else "muted", 11.5, 650 if i < 2 else None)

        f.bar_rect(x + 12, 198, 190, 36, accent=acc, cls=f"tint-{acc}")
        f.mono(x + 107, 220, scr, f"{acc}t" if acc != "new" else "newt", 11.5, 700, "middle")

    f.path("M238,158 H254", "ln-grey")
    f.path("M470,158 H486", "ln-ok")
    f.path("M470,240 Q594,278 718,240", "ln-dash-hl")

    f.save()


# ================================================================ 13-drag-and-viewport
def fig_13_drag_and_viewport():
    f = Fig(
        "13-drag-and-viewport.svg", 960, 275,
        "Ephemeral drag previews and spatial viewport loading on large boards",
        "Left: dragging N5 sends 10 Hz ephemeral presence previews and writes one durable set(N5, pos) revision only on drop. Right: on a 100,000-object board, the room sends only objects inside Alice's viewport plus off-screen dependency N8 referenced by a visible arrow.",
    )
    f.header("Large boards: ephemeral drag previews and viewport partial loading", "Keep 60 Hz drags out of the revision log, and stream only visible objects plus their visual dependencies.")

    # Left panel: Drag preview vs commit
    f.rect(24, 68, 444, 188, "panel")
    f.text(40, 90, "1) DRAG PREVIEW VS COMMITTED DROP", "band")
    f.node(40, 106, 122, 54, "Drag start", "N5 @ (100, 80)", cls="box")
    f.path("M162,133 H204", "ln-dash-new")
    f.node(206, 106, 114, 54, "Presence", "≤10/s · lossy", cls="tint-new", title_cls="newt")
    f.path("M320,133 H356", "ln-ok")
    f.node(358, 106, 94, 54, "Drop", "1 revision", cls="tint-ok", title_cls="okt")

    f.rect(40, 178, 412, 62, "box")
    f.mono(52, 198, "Drag: presence {preview: N5 → (260, 104)} (0 rows)", "newt", 10.6)
    f.mono(52, 217, "Drop: edit set(N5, pos=(400, 120))  → 1 rev saved", "okt", 10.6, 650)
    f.text(52, 233, "Disconnect mid-drag → preview expires; N5 stays at (100, 80).", "muted", 10.6)

    # Right panel: Spatial viewport + dependency graph
    f.rect(492, 68, 444, 188, "panel")
    f.text(508, 90, "2) VIEWPORT + DEPENDENCY GRAPH (100K OBJECTS)", "band")

    # Board canvas background
    f.rect(508, 104, 412, 136, "box")
    # Viewport dashed box
    f.rect(522, 116, 224, 112, "tint-ok")
    f.text(532, 132, "Alice's viewport (subscribed)", "okt", 11, 700)
    f.rect(534, 144, 92, 68, "box")
    f.text(544, 160, "Frame F2", "muted", 10.5)
    f.rect(546, 168, 66, 34, "cell-ok")
    f.text(579, 189, "N5", "okt", 12, 700, "middle")

    # Arrow from N5 to off-screen N8
    f.path("M612,185 H784", "ln-new")
    f.text(700, 177, "arrow link", "newt", 10.5, 650, "middle")

    # Off-screen objects: N8 (loaded as dependency) vs N41 (not loaded)
    f.rect(786, 164, 118, 42, "tint-new")
    f.text(845, 182, "N8 (loaded)", "newt", 11.5, 700, "middle")
    f.text(845, 198, "needed by arrow", "muted", 10, anchor="middle")

    f.rect(786, 114, 118, 36, "box-dash")
    f.text(845, 136, "N41 (skipped)", "muted", 11, anchor="middle")

    f.save()


# ================================================================ 14-presence
def fig_14_presence():
    f = Fig(
        "14-presence.svg", 960, 235,
        "Revision-anchored cursor transformation",
        "Bob sends cursor position 8 anchored to revision 1015, right before 'Friday'. Alice's client has already applied revision 1016 inserting 'next ' at index 8, so Alice transforms Bob's cursor to index 13, keeping it right before 'Friday'.",
    )
    f.header("Revision-anchored cursors survive concurrent edits", "A raw index without a revision number drifts; every presence update carries the revision it belongs to.")

    # Left: Bob at rev 1015
    f.rect(24, 70, 294, 144, "panel")
    f.text(40, 92, "BOB'S CLIENT (REV 1015)", "band")
    f.rect(40, 108, 262, 46, "box")
    f.mono(52, 135, "Ship on ", "muted", 13)
    f.line(118, 114, 118, 146, "ln-hl")
    f.mono(122, 135, "Friday 5pm!", "", 13, 650)
    f.pill(40, 166, 206, 26, "sends {cursor: 8, rev: 1015}", cls="pill-hl", text_cls="hlt", size=11, mono=True)

    # Arrow with transform rule
    f.path("M318,142 H436", "ln-new")
    f.text(377, 130, "presence", "newt", 11.5, 650, "middle")
    f.text(377, 158, "ephemeral", "muted", 10.5, anchor="middle")

    # Right: Alice at rev 1016
    f.rect(438, 70, 498, 144, "panel")
    f.text(454, 92, "ALICE'S CLIENT (ALREADY AT REV 1016 · +insert(8,'next '))", "band")
    f.rect(454, 108, 466, 46, "box-ok")
    f.mono(466, 135, "Ship on ", "muted", 13)
    f.mono(532, 135, "next ", "okt", 13, 700)
    f.line(575, 114, 575, 146, "ln-ok")
    f.mono(580, 135, "Friday 5pm!", "", 13, 650)

    f.pill(454, 166, 250, 26, "transform(8) past rev 1016 → 13 ✓", cls="pill-ok", text_cls="okt", size=11, mono=True)
    f.pill(714, 166, 206, 26, "if Alice at 1014: wait for 1015", cls="pill", text_cls="muted", size=10.5)

    f.save()


# ================================================================ 15-busy-document
def fig_15_busy_document():
    f = Fig(
        "15-busy-document.svg", 960, 275,
        "Scaling busy document d7 from 510,000 down to 6,000 messages per second",
        "Twenty editors produce 100 edits/s into room d7. Instead of 510,000 individual deliveries, the room sends one copy per edge, 100 ms revision frames to 100 editors (1,000 msg/s), and 1-second composed updates to 5,000 viewers (5,000 msg/s).",
    )
    f.header("Busy document d7: 85× fan-out reduction (510,000 → 6,000 msgs/s)", "Split delivery into per-edge multicast, 100 ms editor frames (individual revs), and 1 s viewer composed diffs.")

    # Left: Room d7
    f.bar_rect(24, 104, 186, 108, accent="ok", cls="box-ok")
    f.text(117, 130, "Room for d7", "okt", 14, 700, "middle")
    f.text(117, 150, "20 typing × 5/s = 100 edits/s", "muted", 11, anchor="middle")
    f.pill(42, 166, 150, 26, "Naive: 510,000 msgs/s", cls="pill-hl", text_cls="hlt", size=11)

    # Middle: Edge fan-out
    f.path("M210,158 H292", "ln-ok")
    f.text(251, 146, "1 copy/edge", "okt", 11, 650, "middle")
    f.text(251, 174, "≤72 edges", "muted", 10.5, anchor="middle")
    f.step(251, 126, 1)

    f.worker_stack(294, 108, 186, 100, "Edge Servers (≤72)", "1 MB send queue/client", "slow client → reconnect", cls="box-new", title_cls="newt")

    # Split to Editors (top) and Viewers (bottom)
    f.path("M480,136 L576,112", "ln-ok")
    f.path("M480,180 L576,204", "ln-new")
    f.step(534, 106, 2)
    f.step(534, 210, 3)

    # Top: 100 Editors
    f.bar_rect(578, 72, 358, 82, accent="ok", cls="tint-ok")
    f.text(594, 95, "100 Editors  →  100 ms frames (all revs in order)", "okt", 12.5, 700)
    f.text(594, 115, "Needs every revision separately to transform local edits", "muted", 11)
    f.mono(594, 137, "100 editors × 10 frames/s = 1,000 msgs/s", "okt", 11.5, 700)

    # Bottom: 5,000 Viewers
    f.bar_rect(578, 170, 358, 82, accent="new", cls="tint-new")
    f.text(594, 193, "5,000 Viewers  →  1 s composed diff (1 edit/s)", "newt", 12.5, 700)
    f.text(594, 213, "No unsaved edits; >5,000 viewers move to CDN snapshot", "muted", 11)
    f.mono(594, 235, "5,000 viewers × 1 update/s = 5,000 msgs/s", "newt", 11.5, 700)

    f.save()


# ================================================================ 16-region-failover
def fig_16_region_failover():
    f = Fig(
        "16-region-failover.svg", 960, 305,
        "Multi-region failover with generations and MAC-verified client recovery",
        "Region A fails after committing generation 3 revision 1015 while Region B only replicated through 1013. After Region A's 3-region home-region lease expires, Region B runs a 30-second read-only recovery window accepting MAC-signed revisions from clients, then starts generation 4.",
    )
    f.header("Region failover: 3-region lease, MAC recovery, and generation 4", "Generations stop clients at old rev 1015 from silently skipping Region B's new rev 1014.")

    # Left: Region A dead
    f.rect(24, 72, 224, 152, "tint-hl")
    f.text(38, 94, "REGION A (FAILED)", "band")
    f.mono(38, 118, "gen = 3 · head = 1015", "hlt", 12, 700)
    f.text(38, 140, "Acked 1014 & 1015 with", "muted", 11.5)
    f.text(38, 157, "server-signed MACs", "muted", 11.5)
    f.pill(38, 180, 194, 28, "3-region lease expires + skew", cls="pill-hl", text_cls="hlt", size=10.5)

    # Async lag arrow
    f.path("M248,144 H322", "ln-dash-hl")
    f.text(285, 134, "async lag", "hlt", 11, 650, "middle")
    f.text(285, 160, "≤1013 only", "muted", 10.5, anchor="middle")
    f.step(285, 108, 1)

    # Middle: Region B recovery gate
    f.rect(324, 72, 266, 152, "panel")
    f.text(340, 94, "REGION B TAKEOVER", "band")
    f.mono(340, 118, "replicated ≤ rev 1013", "newt", 12, 650)
    f.bar_rect(340, 130, 234, 80, accent="new", cls="box-new")
    f.text(457, 150, "30 s read-only recovery window", "newt", 12, 700, "middle")
    f.text(457, 169, "Clients submit cached 1014, 1015", "muted", 11, anchor="middle")
    f.text(457, 186, "Verify MACs in order; stop at 1st gap", "muted", 11, anchor="middle")
    f.step(457, 72, 2)

    # Two outcomes on right
    f.path("M590,124 H646", "ln-ok")
    f.path("M590,180 H646", "ln-hl")
    f.step(618, 124, 3)

    f.bar_rect(648, 72, 288, 72, accent="ok", cls="tint-ok")
    f.text(664, 94, "Case A: 1014 & 1015 MAC-recovered", "okt", 12, 700)
    f.mono(664, 114, "Start gen 4 after rev 1015 ✓", "okt", 11.5, 650)
    f.text(664, 133, "Zero edits lost; clients continue editing", "muted", 11)

    f.bar_rect(648, 156, 288, 72, accent="hl", cls="tint-hl")
    f.text(664, 178, "Case B: gap after 1013", "hlt", 12, 700)
    f.mono(664, 198, "Start gen 4 after rev 1013", "hlt", 11.5, 650)
    f.text(664, 217, "Clients >1013 enter diff review (new id)", "muted", 11)

    # Bottom schema strip: generations
    f.rect(24, 240, 912, 48, "box")
    f.text(40, 268, "generations", "", 12.5, 700)
    f.pill(134, 253, 188, 22, "PK (doc_id, generation)", cls="pill-new", text_cls="newt", size=10.5, mono=True)
    f.mono(340, 268, "(d42, 3) → base_rev=0     (d42, 4) → base_rev=1015 (or 1013)", "okt", 11.5, 650)

    f.save()


# ================================================================ 17-crdt-sync
def fig_17_crdt_sync():
    f = Fig(
        "17-crdt-sync.svg", 960, 260,
        "CRDT state-vector delta sync between Alice's client and server",
        "Alice holds A7:31 and B3:11 while the server holds A7:30 and B3:12. Exchanging compact state vectors identifies only the missing updates: Alice uploads A7:31 (saved durably before ack) and receives B3:12; both converge without central revision ordering.",
    )
    f.header("CRDT alternative: state-vector delta sync (Yjs model)", "Updates carry permanent IDs and merge in any order; state vectors ship only what the peer lacks.")

    # Left: Alice
    f.bar_rect(24, 72, 244, 118, accent="new", cls="box-new")
    f.text(146, 96, "Alice's Client (A7)", "newt", 13.5, 700, "middle")
    f.mono(146, 122, "state vector: {A7: 31, B3: 11}", "", 11.5, 650, "middle")
    f.text(146, 146, "+ delete set (tombstones)", "muted", 11, anchor="middle")
    f.pill(56, 158, 180, 22, "has A7:31 · missing B3:12", cls="pill-new", text_cls="newt", size=10.5)

    # Right: Server
    f.bar_rect(692, 72, 244, 118, accent="ok", cls="box-ok")
    f.text(814, 96, "Sync Server / Binary Store", "okt", 13.5, 700, "middle")
    f.mono(814, 122, "state vector: {A7: 30, B3: 12}", "", 11.5, 650, "middle")
    f.text(814, 146, "stores Yjs binary (never JSON)", "muted", 11, anchor="middle")
    f.pill(724, 158, 180, 22, "has B3:12 · missing A7:31", cls="pill-ok", text_cls="okt", size=10.5)

    # Exchange arrows
    f.path("M268,98 H690", "ln-grey")
    f.mono(488, 91, "exchange state vectors", "muted", 11.5, 650, "middle")
    f.step(296, 98, 1)

    f.path("M268,136 H690", "ln-new")
    f.mono(488, 129, "upload missing update A7:31 → persist before ack", "newt", 11.5, 650, "middle")
    f.step(296, 136, 2)

    f.path("M690,172 H268", "ln-ok")
    f.mono(472, 165, "send missing update B3:12 (merges in any order)", "okt", 11.5, 650, "middle")
    f.step(664, 172, 3)

    # Bottom convergence banner
    f.rect(24, 206, 912, 38, "tint-ok")
    f.mono(480, 229, "Both converge on {A7: 31, B3: 12}  ·  Auth, quotas, presence & E2EE key rotation still require server coordination", "okt", 11.5, 650, "middle")

    f.save()


# ================================================================ 18-full-architecture
def fig_18_full_architecture():
    f = Fig(
        "18-full-architecture.svg", 1040, 485,
        "Full evolved collaborative editing architecture across all planes",
        "Clients connect over WebSockets to 72 Edge Servers with priority edit/presence queues and viewer/editor fan-out. Edges route by 65,536 virtual slots from etcd Placement Service to 400 Document Servers (20,000 rooms each). Rooms verify live roles with Permission Service, batch-append fenced by epoch to 200 3-AZ Revision Log shards, write checked snapshots to Object Storage, emit CDC events to Kafka for search and notifications, and asynchronously replicate to Region B guarded by a 3-region home-region lease.",
    )
    f.header("Full evolved architecture (all planes synthesized)", "Every component shown here was motivated in Sections 3–9: edges, fenced rooms, sharded log, snapshots, CDC, and DR.")

    # Plane 1: Edge & Real-Time
    f.rect(20, 66, 236, 396, "panel")
    f.text(34, 88, "EDGE & CLIENT PLANE", "band")
    f.node(36, 102, 204, 72, "Clients (10M peak)", "OT / LWW + IndexedDB", cls="box", sub2="1 in-flight · hash check", accent="ok")
    f.path("M138,174 V212", "ln-ok")
    f.path("M150,212 V174", "ln-grey")
    f.text(164, 198, "WSS", "muted", 10.5)
    f.worker_stack(36, 220, 204, 102, "Edge Servers (72)", "200K conns · slot cache", "edit vs presence queues", cls="box-new", title_cls="newt")
    f.pill(46, 336, 184, 24, "100 ms editor frames", cls="pill-ok", text_cls="okt", size=10.5)
    f.pill(46, 366, 184, 24, "1 s viewer composed diff", cls="pill-new", text_cls="newt", size=10.5)
    f.pill(46, 396, 184, 24, "≤10 Hz presence frames", cls="pill", text_cls="muted", size=10.5)
    f.text(138, 444, "Media uploads bypass rooms →", "muted", 10.5, anchor="middle")

    # Plane 2: Stateful Editing & Control
    f.rect(276, 66, 330, 396, "panel")
    f.text(290, 88, "STATEFUL ROOMS & CONTROL PLANE", "band")
    f.worker_stack(294, 108, 294, 118, "Document Servers (400)", "≤20K rooms/server · 8M open", "rope + spatial index · 50-op batch", cls="box-ok", title_cls="okt")
    f.step(294, 108, 1)

    # Control services below rooms
    f.node(294, 256, 294, 86, "Placement Service (etcd · 3/5 AZ)", "65,536 slots · global epoch counter", cls="box-new", sub2="10 s per-server leases (renew 3 s)", title_cls="newt", accent="new")
    f.node(294, 360, 294, 86, "Permission Service", "role checks · versioned 5 s push", cls="box", sub2="60 s fail-closed expiry", accent="hl")

    # Connections inside & between planes 1 and 2
    f.path("M240,256 L292,182", "ln-ok")
    f.text(266, 206, "slot", "okt", 10.5, 650, "middle")
    f.path("M294,298 H242", "ln-dash-new")
    f.path("M441,226 V254", "ln-dash")
    # Permission -> Doc servers on right side
    f.path("M588,402 H600 V192 H590", "ln-dash-hl")

    # Plane 3: Durable Storage, Derived & DR
    f.rect(626, 66, 394, 396, "panel")
    f.text(640, 88, "STORAGE, DERIVED & MULTI-REGION PLANE", "band")

    # Revision Log + Epoch fence
    f.octagon(642, 118, 86, 56, "EPOCH", "gate", cls="tint-ok", title_cls="okt", cut=8, title_size=11.5, sub_size=10.5)
    f.path("M588,146 H640", "ln-ok")
    f.path("M728,146 H754", "ln-ok")
    f.db_cylinder(756, 102, 246, 86, "Revision Log (200 shards)", "3-AZ majority · 504 TB (30d)", cls="tint-ok", title_cls="okt", sub2="doc_heads · revisions · gens", title_size=13, sub_size=11)
    f.step(756, 102, 2)

    # Object Storage
    f.db_cylinder(642, 212, 162, 78, "Object Storage", "checked snapshots", cls="box", sub2="2 PB versions + media", title_size=12.5, sub_size=10.5)
    f.path("M588,180 L640,240", "ln-grey")
    f.step(642, 212, 3)

    # CDC + Kafka + Derived workers
    f.kafka_log(828, 216, 174, 70, "CDC → Kafka", "keyed by doc_id", accent="new")
    f.path("M915,188 V214", "ln-new")
    f.node(828, 304, 174, 56, "Derived Workers", "Search · Thumbs · Mentions", cls="box", title_size=12, sub_size=10.5)
    f.path("M915,286 V302", "ln-new")

    # Region B DR box
    f.bar_rect(642, 376, 360, 72, accent="hl", cls="tint-hl")
    f.text(656, 398, "Region B (DR) + 3-Region Home Lease", "hlt", 12.5, 700)
    f.text(656, 417, "Async log + snapshot copy · 30 s MAC recovery", "muted", 11)
    f.text(656, 434, "Starts new generation after lease expiry + skew", "muted", 11)
    # Route async replication down the open corridor at x=816
    f.path("M816,188 V374", "ln-dash-hl")
    f.path("M804,254 H816", "ln-dash-hl", arrow=False)
    f.step(816, 374, 4)

    f.save()


# ================================================================ 19-growth-stages
def fig_19_growth_stages():
    f = Fig(
        "19-growth-stages.svg", 960, 312,
        "Four-stage growth staircase for collaborative editing",
        "Schematic growth path: Stage 1 single server + DB upgrades on crash blast radius and open latency to Stage 2 snapshots, edges, and fenced slots, upgrades on 60 Hz pointers and 5,000-viewer fan-out to Stage 3 boards, presence frames, and viewer diffs, and upgrades on regional disaster and E2EE to Stage 4 multi-region generations and CRDT option.",
    )
    f.header("Evolution stages (schematic)", "Add each layer only when a measured bottleneck or requirement triggers it; keep (doc_id, rev) and edit IDs from day one.")

    stages = [
        ("Stage 1 · Single server", "1 room server + 1 DB", "doc_heads + edit IDs + OT", "", "box"),
        ("Stage 2 · Fenced fleet", "Edges + 65K slots + etcd", "Checked snapshots + 200 shards", "Trigger: load latency & server crashes", "box-new"),
        ("Stage 3 · Boards & scale", "LWW boards + 100 ms frames", "Viewer diffs + 5 s auth push", "Trigger: pointers & 5K-viewer fan-out", "box-ok"),
        ("Stage 4 · Multi-region", "3-region lease + gens + MAC", "Optional CRDT for E2EE / P2P", "Trigger: region DR & offline/E2EE", "tint-ok"),
    ]
    xs = [24, 256, 488, 720]
    ys = [220, 176, 132, 88]
    for i, ((t, s1, s2, trig, cls), x, y) in enumerate(zip(stages, xs, ys)):
        f.node(x, y, 216, 70, t, s1, cls=cls, sub2=s2, title_size=12.5, sub_size=10.8)
        if i > 0:
            px, py = xs[i - 1] + 216, ys[i - 1] + 20
            f.path(f"M{px},{py} H{x - 10} V{y + 42} H{x - 2}", "ln-ok" if i >= 2 else "ln-new")
            f.text(x - 12, y - 8, trig, "hlt", 10.5, 650, "end")

    f.save()


def main():
    os.makedirs(ROOT, exist_ok=True)
    fig_00_overview()
    fig_01_problem_sizing()
    fig_02_baseline_architecture()
    fig_03_edit_path()
    fig_04_open_and_join()
    fig_05_revision_log_schema()
    fig_06_batched_appends()
    fig_07_client_states()
    fig_08_placement_and_store()
    fig_09_takeover()
    fig_10_history_and_snapshots()
    fig_11_formatting()
    fig_12_board_layers()
    fig_13_drag_and_viewport()
    fig_14_presence()
    fig_15_busy_document()
    fig_16_region_failover()
    fig_17_crdt_sync()
    fig_18_full_architecture()
    fig_19_growth_stages()


if __name__ == "__main__":
    main()
