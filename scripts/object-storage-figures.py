"""Figures for markdown/system-design/10-problems/08-object-storage.md.

Visual system: instructions/diagrams/AGENTS.md botanical/mineral palette +
context-driven shapes.
  - White canvas (#ffffff), graphite ink (#272b28), muted labels (#535b55),
    connectors (#667168), and light dividers (#d8dcd6).
  - Three restrained accents:
      olive (#66765c, tint #f1f4ef) = active/healthy path, durable commit, safe state
      clay  (#775645, tint #f7f1ee) = trap, failure, lost zone/drive, wait/blocked state
      slate (#596d7d, tint #eef1f2) = ownership, metadata/index/routing, data fragments

Running example:
  - Bucket pixie-photos (bucket_id b42), photo u42/sunset.jpg (2 MB, v1, seq 41)
  - Packed in 1 GB extent x7031 (Cell 7), offset 412 MB (12 MB into fragment D3)
  - 5+4 fragments (200 MB each):
      Zone a: D1, D4, P2   Zone b: D2, D5, P3   Zone c: D3, P1, P4
  - Large upload: u42/concert.mp4 (5 GB, upload up9, 50 x 100 MB parts, part 7 in x7032, seq 88)

Usage:
  /opt/homebrew/bin/python3 scripts/object-storage-figures.py \
      markdown/system-design/10-problems/assets/object-storage
"""
import html
import os
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "markdown/system-design/10-problems/assets/object-storage"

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

    def node(self, x, y, w, h, title_s, sub=None, cls="box", sub2=None, title_cls="", sub_cls="muted", sub2_cls="muted", title_size=13.5, sub_size=11.5):
        self.rect(x, y, w, h, cls)
        lines = 1 + (sub is not None) + (sub2 is not None)
        top = y + h / 2 - (lines - 1) * 9 + 4.5
        self.text(x + w / 2, top, title_s, title_cls, title_size, 650, "middle")
        if sub is not None:
            self.text(x + w / 2, top + 18, sub, sub_cls, sub_size, anchor="middle")
        if sub2 is not None:
            self.text(x + w / 2, top + 36, sub2, sub2_cls, sub_size, anchor="middle")

    def worker_stack(self, x, y, w, h, title_s, sub=None, sub2=None, cls="box", title_cls="", title_size=13.5, sub_size=11.5):
        self.rect(x + 8, y - 8, w, h, "panel", rx=6)
        self.rect(x + 4, y - 4, w, h, "box", rx=6)
        self.node(x, y, w, h, title_s, sub, cls, sub2, title_cls=title_cls, title_size=title_size, sub_size=sub_size)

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
        self.text(24, 32, title_s, size=19, weight=700)
        self.text(24, 52, sub_s, "muted", size=13)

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
        "00-overview.svg", 960, 178,
        "Storing and reading a photo across three availability zones",
        "PUT saves immutable copies of u42/sunset.jpg in three zones, records its location so the key becomes visible, and returns 200 OK. GET looks up that location and reads an available copy.",
    )
    xs = [95, 295, 505, 705, 865]
    y = 84
    labels = [
        ("Upload photo", "PUT u42/sunset.jpg (2 MB)"),
        ("Save 3 durable copies", "One copy per zone"),
        ("Record location", "Key becomes visible"),
        ("Confirm write", "Return 200 OK"),
        ("Read photo", "GET returns bytes"),
    ]
    for i in range(len(xs) - 1):
        cls = "ln-ok" if i < 3 else "ln-new"
        f.path(f"M{xs[i] + 7},{y} H{xs[i + 1] - 9}", cls)
    for x, (t1, t2) in zip(xs, labels):
        stroke = "#66765c" if x <= 705 else "#596d7d"
        f.el.append(f'<circle cx="{x}" cy="{y}" r="5.5" fill="#ffffff" stroke="{stroke}" stroke-width="2.2"/>')
        f.text(x, 42, t1, "", 14, 700, "middle")
        f.text(x, 62, t2, "muted", 12, anchor="middle")

    # Bottom read loop
    f.path(f"M{xs[4]},{y + 7} V138 H{xs[2]} V{y + 11}", "ln-new")
    f.path(f"M{xs[2]},138 H{xs[1]} V{y + 11}", "ln-new")
    f.el.append(f'<circle cx="{xs[2]}" cy="138" r="4" fill="#ffffff" stroke="#596d7d" stroke-width="1.8"/>')
    f.text(685, 129, "1. Look up key location", "newt", 12, 600, "middle")
    f.text(400, 129, "2. Read from a healthy zone copy", "newt", 12, 600, "middle")
    f.text(480, 164, "Crash before recording location: photo stays invisible. Once recorded: every later GET finds it.", "muted", 12, anchor="middle")
    f.save()


# =========================================================== 01-problem-sizing
def fig_01_problem_sizing():
    f = Fig(
        "01-problem-sizing.svg", 960, 272,
        "Problem-level sizing from 1 trillion live objects",
        "One trillion live objects at 1 MB mean size yield 1 EB of logical capacity. A 500-day average lifetime produces 2 billion new objects per day, 60K peak PUT/s (60 GB/s), and 600K peak GET/s (600 GB/s).",
    )
    f.header(
        "Problem-level sizing: two independent ceilings",
        "Inventory × mean size sets logical capacity; inventory ÷ lifetime sets request rate and bandwidth",
    )
    # Row 1: Capacity
    f.step(38, 108, 1)
    f.text(58, 97, "CAPACITY", "band")
    f.node(58, 106, 175, 50, "1 trillion objects", "live inventory", "box-new", title_cls="newt")
    f.path("M234,131 H292", "ln-new")
    f.text(263, 122, "× 1 MB", "newt", 11.5, 650, "middle")
    f.node(294, 106, 195, 50, "1 EB logical data", "10¹⁸ bytes stored", "tint-new", title_cls="newt")
    f.path("M490,131 H558", "ln-grey")
    f.text(524, 122, "÷ 500 d", "muted", 11.5, 650, "middle")
    f.node(560, 106, 185, 50, "2 PB / day ingest", "2B new objects / day", "box")
    f.pill(768, 117, 168, 28, "Capacity ceiling", "pill-new", "newt", 12)

    # Row 2: Throughput & Bandwidth
    f.step(38, 200, 2)
    f.text(58, 189, "REQUEST RATE & BANDWIDTH (100K s/day FIRST PASS · 10:1 READ/WRITE · 3× PEAK)", "band")
    f.node(58, 198, 175, 52, "2B new / day", "÷ 100,000 s/day", "box-ok", title_cls="okt")
    f.path("M234,224 H292", "ln-ok")
    f.text(263, 215, "avg", "okt", 11.5, 650, "middle")
    f.node(294, 198, 195, 52, "20K PUT/s · 200K GET/s", "20 GB/s in · 200 GB/s out", "box")
    f.path("M490,224 H558", "ln-ok")
    f.text(524, 215, "× 3 peak", "okt", 11.5, 650, "middle")
    f.node(560, 198, 185, 52, "60K PUT/s · 600K GET/s", "60 GB/s in · 600 GB/s out", "tint-ok", title_cls="okt")
    f.pill(768, 210, 168, 28, "660 GB/s peak I/O", "pill-ok", "okt", 12)
    f.save()


# ===================================================== 02-baseline-architecture
def fig_02_baseline_architecture():
    f = Fig(
        "02-baseline-architecture.svg", 960, 292,
        "Minimal five-component baseline architecture",
        "Clients send PUT and GET requests to stateless front ends, which write three object copies across three availability zones and record object metadata in a metadata store.",
    )
    f.header(
        "Minimal baseline architecture: five core pieces",
        "Olive = write & read data path · slate = metadata lookup & commit · single region, 3 availability zones",
    )
    f.node(24, 128, 128, 66, "Client", "Pixie app / SDK", "box-ink")
    f.path("M153,161 H228", "ln")
    f.text(190, 151, "HTTPS", "muted", 11.5, 600, "middle")

    f.worker_stack(232, 124, 182, 74, "Front Ends", "Auth · encrypt · stream", "Stateless pool (3 AZs)", "box-ok", title_cls="okt")

    # Metadata Store (top right)
    f.db_cylinder(540, 78, 236, 76, "Metadata Store", "Buckets + object rows", "tint-new", title_cls="newt", sub2="Strong reads & commits")
    f.path("M418,142 H478 V116 H536", "ln-new")
    f.step(478, 116, 2)
    f.text(478, 97, "commit / lookup", "newt", 11.5, 650, "middle")

    # Storage Nodes (bottom right)
    f.rect(522, 174, 414, 102, "panel", rx=8)
    f.text(538, 193, "STORAGE NODES (ONE COPY PER AVAILABILITY ZONE)", "band")
    zones = [("Zone a", "Copy 1"), ("Zone b", "Copy 2"), ("Zone c", "Copy 3")]
    for i, (z, sub) in enumerate(zones):
        f.db_cylinder(536 + i * 130, 202, 118, 62, z, sub, "box-ok", title_cls="okt", title_size=12.5, sub_size=11)

    f.path("M418,176 H478 V233 H532", "ln-ok")
    f.step(478, 233, 1)
    f.text(462, 255, "write 3 copies", "okt", 11.5, 650, "end")
    f.text(462, 271, "or read 1", "okt", 11.5, 650, "end")

    # Step 3 & 4 callout pills
    f.step(190, 184, 3)
    f.text(190, 206, "200 OK / bytes", "okt", 11.5, 650, "middle")
    f.save()


# ================================================================= 03-put-flow
def fig_03_put_flow():
    f = Fig(
        "03-put-flow.svg", 960, 404,
        "Six-step PUT path for u42/sunset.jpg showing durability before visibility",
        "Front end checks access and encrypts u42/sunset.jpg, saves durable copies in three zones, verifies the client checksum, commits the metadata row to make the photo visible, and returns 200 OK.",
    )
    f.header(
        "PUT /pixie-photos/u42/sunset.jpg: durable before visible",
        "Bytes become durable at step 3, but no GET can find the photo until step 5 commits the metadata row",
    )
    f.node(24, 116, 122, 68, "Client", "PUT sunset.jpg", "box-ink")
    f.path("M148,138 H238", "ln")
    f.step(193, 124, 1)
    f.text(193, 107, "photo + checksum", "muted", 11.5, anchor="middle")

    f.node(242, 108, 174, 84, "Front End", "Auth · data key", "box-new", "encrypt blocks", title_cls="newt")
    f.path("M240,166 H150", "ln-ok")
    f.step(193, 184, 6)
    f.text(193, 206, "200 · ETag · v1", "okt", 11.5, 650, "middle")

    # Storage nodes across 3 AZs
    f.rect(584, 72, 352, 146, "panel", rx=8)
    f.text(600, 91, "STORAGE NODES (3 AVAILABILITY ZONES)", "band")
    f.node(600, 102, 166, 46, "Zone a (primary)", "NVMe journal + disk", "box-ok", title_cls="okt", title_size=12.5, sub_size=11)
    f.node(786, 102, 136, 44, "Zone b", "saves copy 2", "box", title_size=12.5, sub_size=11)
    f.node(786, 160, 136, 44, "Zone c", "saves copy 3", "box", title_size=12.5, sub_size=11)
    f.path("M768,124 H782", "ln-grey")
    f.path("M768,134 H776 V182 H782", "ln-grey")

    # Arrows between Front End and Storage
    f.path("M418,124 C480,104 532,104 596,118", "ln-new")
    f.step(506, 98, 2)
    f.text(506, 82, "encrypted blocks", "newt", 11.5, 650, "middle")

    f.path("M596,136 C532,152 480,152 420,144", "ln-ok")
    f.step(506, 158, 3)
    f.text(506, 177, "all 3 zones durable", "okt", 11.5, 650, "middle")

    # Step 4 verify checksum
    f.step(278, 214, 4)
    f.text(296, 218, "verify client checksum (400 on mismatch)", "muted", 11.5, 600)

    # Step 5 commit row
    f.db_cylinder(624, 232, 286, 68, "Metadata Store", "add row (pixie-photos, u42/sunset.jpg, v1)", "tint-new", title_cls="newt", sub2="atomic single-key commit", sub_size=11)
    f.path("M278,228 V266 H620", "ln-new")
    f.step(448, 266, 5)
    f.text(448, 250, "commit row (key becomes visible)", "newt", 11.5, 650, "middle")

    # Visibility bar
    f.line(48, 344, 912, 344, "div")
    bar_steps = [(60, 1), (220, 2), (380, 3), (560, 4), (710, 5), (890, 6)]
    f.rect(394, 314, 302, 22, "pill-hl", rx=11)
    f.text(545, 329, "durable on 3 zones, NOT visible yet", "hlt", 11.5, 700, "middle")
    f.rect(722, 314, 182, 22, "pill-ok", rx=11)
    f.text(813, 329, "durable AND visible", "okt", 11.5, 700, "middle")
    for sx, sn in bar_steps:
        f.step(sx, 344, sn)
    f.text(480, 384, "Crash before step 5: unused bytes cleaned up later. Crash after step 5: GET finds v1 even if 200 is lost.", "muted", 12, anchor="middle")
    f.save()


# ==================================================== 04-extent-and-cell-layout
def fig_04_extent_and_cell_layout():
    f = Fig(
        "04-extent-and-cell-layout.svg", 980, 466,
        "Extent map indirection and physical containment inside Cell 7",
        "Left: storing drive addresses in object rows forces 16 million updates when one 16 TB drive fails; pointing rows to 1 GB extent x7031 and tracking drives in a per-cell extent map reduces repair to one map update per extent. Right: nested containment from Cell 7 down to sunset.jpg.",
    )
    f.header(
        "Packing objects into 1 GB extents and 20 storage cells",
        "One level of indirection decouples object metadata from drive repairs; cell IDs bound blast radius",
    )

    # LEFT PANEL: Trap vs Indirection
    f.rect(20, 68, 476, 380, "panel", rx=8)
    f.text(36, 89, "1. WHY AN EXTENT MAP REPLACES DIRECT DRIVE ADDRESSES", "band")

    # Trap box
    f.bar_rect(34, 102, 448, 92, accent="hl", cls="box")
    f.text(50, 123, "Trap: drive addresses in every object row", "hlt", 13, 700)
    f.mono(50, 144, "u42/sunset.jpg -> Drive A, Drive B, Drive C", "muted", 11.5)
    f.pill(50, 158, 174, 24, "16 TB Drive A fails", "pill-hl", "hlt", 11.5)
    f.path("M226,170 H264", "ln-hl")
    f.pill(268, 158, 200, 24, "~16M object row rewrites!", "pill-hl", "hlt", 11.5)

    # Fix box
    f.bar_rect(34, 208, 448, 226, accent="ok", cls="box")
    f.text(50, 229, "Fix: pack ~1,000 objects into 1 GB extent x7031", "okt", 13, 700)
    f.rect(50, 242, 416, 44, "cell-new", rx=5)
    f.text(62, 260, "Object row (never changes on drive repair)", "newt", 11, 700)
    f.mono(62, 277, "u42/sunset.jpg -> x7031, off 412 MB, 2 MB", "", 11.5, 600)

    f.path("M148,286 V314", "ln-new")
    f.mono(158, 304, "extent_id = x7031", "newt", 11, 650)

    f.rect(50, 318, 416, 56, "cell-ok", rx=5)
    f.text(62, 335, "Cell 7 Extent Map (KEY: extent_id · 15 GB/cell)", "okt", 11, 700)
    f.mono(62, 353, "x7031 | state: open | epoch: 4", "", 11.5, 600)
    f.mono(62, 368, "      | N12/DrvA (AZ a), N44/DrvB (b), N89/DrvC (c)", "muted", 11)

    f.pill(50, 390, 204, 28, "Drive A replaced: 1 map update", "pill-ok", "okt", 11)
    f.octagon(266, 384, 200, 38, "epoch 4 fence", "blocks stale primary appends", "tint-hl", "hlt", cut=9, title_size=11.5, sub_size=10)

    # RIGHT PANEL: Physical containment in Cell 7
    f.rect(512, 68, 448, 380, "panel", rx=8)
    f.text(528, 89, "2. PHYSICAL CONTAINMENT INSIDE CELL 7 (1 OF 20 CELLS)", "band")

    # Cell 7
    f.rect(528, 102, 416, 298, "box-new", rx=8)
    f.text(544, 123, "Cell 7 (x7xxx)", "newt", 13.5, 700)
    f.text(650, 123, "independent placement + extent map · 3 AZs", "muted", 11.5)

    # Storage Node
    f.rect(544, 136, 384, 248, "box", rx=7)
    f.text(560, 157, "Storage Node-12 (AZ a)", "", 13, 700)
    f.text(722, 157, "~36 HDDs + NVMe journal", "muted", 11.5)

    # Drive A
    f.rect(560, 170, 352, 198, "panel", rx=6)
    f.text(576, 191, "Drive A · 16 TB usable HDD", "", 12.5, 700)
    f.text(764, 191, "~16,000 1 GB files", "muted", 11.5)

    # Extent x7031
    f.rect(576, 204, 320, 124, "box-ok", rx=6)
    f.text(592, 224, "Extent x7031 · 1 GB append-only file", "okt", 12.5, 700)
    f.text(592, 241, "replicated per extent (not 1:1 node mirroring)", "muted", 11)

    # Photo record
    f.rect(592, 252, 288, 62, "tint-hl", rx=5)
    f.mono(606, 272, "u42/sunset.jpg · offset 412 MB, 2 MB", "hlt", 11.5, 700)
    f.text(606, 290, "encrypted header (bucket, key, ver, crc)", "muted", 11)
    f.text(606, 305, "+ AES-GCM encrypted payload blocks", "muted", 11)

    f.mono(576, 352, "+ x7030, x7032, ... (copies on other drives)", "muted", 10.5)

    f.text(528, 422, "Front ends parse x7031 -> Cell 7 directly (no global directory).", "muted", 11.5)
    f.text(528, 439, "If Cell 7 degrades, new PUTs spill straight to Cells 8..20.", "muted", 11.5)
    f.save()


# ===================================================== 05-encode-and-zone-loss
def fig_05_encode_and_zone_loss():
    f = Fig(
        "05-encode-and-zone-loss.svg", 920, 408,
        "5+4 erasure coding disk savings and zone-plus-drive survival",
        "Top: 5+4 erasure coding cuts 1 GB of data from 3.0 GB (three copies) to 1.8 GB (five 200 MB data fragments and four 200 MB parity fragments). Bottom: placing three fragments per zone leaves 6 when zone c fails and 5 when drive P3 also fails, meeting the 5-fragment recovery threshold.",
    )
    f.header(
        "Reed–Solomon 5+4: 40% less disk while surviving a zone + drive loss",
        "Every sealed 1 GB extent splits into five 200 MB data fragments and four 200 MB parity fragments",
    )

    # Band A: Proportional disk space bars
    f.text(24, 82, "A. DISK SPACE FOR SEALED 1 GB EXTENT x7031 (SAME SCALE)", "band")
    f.text(24, 114, "Three copies", "", 13.5, 700)
    f.text(24, 132, "3.0 GB raw", "muted", 12)
    bx = 190
    for i in range(3):
        f.rect(bx + i * 210, 96, 210, 38, "cell", rx=0)
        f.text(bx + i * 210 + 105, 120, f"Copy {i + 1} · 1 GB", "", 13, 600, "middle")

    f.text(24, 180, "5+4 encoding", "", 13.5, 700)
    f.text(24, 198, "1.8 GB raw", "okt", 12, 650)
    f.text(bx + 105, 156, "5 data × 200 MB", "newt", 11.5, 650, "middle")
    f.text(bx + 294, 156, "4 parity × 200 MB", "hlt", 11.5, 650, "middle")
    for i in range(5):
        f.rect(bx + i * 42, 164, 42, 38, "cell-new", rx=0)
        f.mono(bx + i * 42 + 21, 188, f"D{i + 1}", "newt", 12.5, 700, "middle")
    for i in range(4):
        f.rect(bx + 210 + i * 42, 164, 42, 38, "cell-hl", rx=0)
        f.mono(bx + 210 + i * 42 + 21, 188, f"P{i + 1}", "hlt", 12.5, 700, "middle")
    f.rect(bx + 378, 164, 252, 38, "cell-dash", rx=0)
    f.text(bx + 504, 188, "1.2 GB saved (40% less disk)", "okt", 12.5, 650, "middle")

    # Divider
    f.line(24, 224, 896, 224, "div")

    # Band B: Zone + Drive Loss Matrix
    f.text(24, 246, "B. PLACEMENT ACROSS THREE ZONES (ONE FRAGMENT PER RACK · ANY 5 REBUILD x7031)", "band")
    cols = [(220, "Zone a"), (420, "Zone b"), (620, "Zone c")]
    for cx, zt in cols:
        f.text(cx + 84, 268, zt, "", 13, 700, "middle")
    f.text(840, 268, "5 needed", "", 13, 700, "middle")

    rows_data = [
        ("All zones up", set(), "9 available", "okt"),
        ("Zone c down", {"D3", "P1", "P4"}, "6 available", "newt"),
        ("+ Drive P3 fails", {"D3", "P1", "P4", "P3"}, "5 available ✓", "okt"),
    ]
    zone_frags = [("D1", "D4", "P2"), ("D2", "D5", "P3"), ("D3", "P1", "P4")]
    for r_i, (rlabel, down, status, scls) in enumerate(rows_data):
        ry = 282 + r_i * 40
        f.text(24, ry + 22, rlabel, "", 13, 650 if r_i == 2 else 500)
        for z_i, frags in enumerate(zone_frags):
            zx = 220 + z_i * 200
            for f_i, fn in enumerate(frags):
                fx = zx + f_i * 58
                is_down = fn in down
                cls = "cell-dash" if is_down else ("cell-new" if fn[0] == "D" else "cell-hl")
                tcls = "muted" if is_down else ("newt" if fn[0] == "D" else "hlt")
                f.rect(fx, ry, 52, 30, cls, rx=4)
                f.mono(fx + 26, ry + 20, fn, tcls, 12.5, 700 if not is_down else 400, "middle")
                if is_down:
                    f.line(fx + 10, ry + 15, fx + 42, ry + 15, "ln-hl")
        f.text(840, ry + 21, status, scls, 13, 700, "middle")
    f.save()


# ============================================================ 06-degraded-read
def fig_06_degraded_read():
    f = Fig(
        "06-degraded-read.svg", 920, 298,
        "Normal read versus degraded range reconstruction for u42/sunset.jpg",
        "Photo u42/sunset.jpg starts at 412 MB in x7031, or 12 MB into D3. A normal read fetches 2 MB from D3. When Zone c is down, the front end reads bytes 12 to 14 MB from D1, D2, D4, D5, and P2 (10 MB total) and reconstructs the 2 MB photo.",
    )
    f.header(
        "Reading u42/sunset.jpg with and without its data drive",
        "Each parity byte covers the same byte offset across D1–D5, so degraded reads only fetch the 2 MB range",
    )

    # Top byte strip
    sx, sy, sw, sh = 170, 96, 710, 38
    f.text(24, sy + 24, "Extent x7031", "", 13.5, 700)
    seg = sw / 5
    for i in range(5):
        cls = "tint-new" if i == 2 else "cell-new"
        f.rect(sx + i * seg, sy, seg, sh, cls, rx=0)
        f.mono(sx + (i + 0.5) * seg, sy + 24, f"D{i + 1}", "newt", 13, 700, "middle")
        f.text(sx + i * seg, sy + sh + 17, f"{i * 200} MB" if i else "0 MB", "muted", 11.5, anchor="middle")
    f.text(sx + sw, sy + sh + 17, "1,000 MB", "muted", 11.5, anchor="middle")

    # 412 MB marker
    px = sx + sw * 0.412
    f.rect(px, sy, 6, sh, "tint-ok", rx=0)
    f.path(f"M{px + 3},{sy - 2} V76 H{px + 26}", "ln-ok", arrow=False)
    f.text(px + 32, 80, "sunset.jpg at 412 MB = 12 MB into D3 (2 MB)", "okt", 12.5, 700)

    f.line(24, 166, 896, 166, "div")

    # Normal read
    f.text(24, 194, "Normal read", "", 13.5, 700)
    f.text(24, 212, "D3 healthy", "muted", 12)
    f.rect(170, 178, 290, 40, "cell-new", rx=5)
    f.mono(315, 203, "D3 · bytes 12–14 MB", "newt", 13, 700, "middle")
    f.path("M464,198 H646", "ln-ok")
    f.text(555, 190, "1 drive read · 2 MB", "okt", 12, 650, "middle")
    f.node(650, 176, 230, 44, "2 MB photo", "verify block checksum + decrypt", "tint-ok", title_cls="okt", title_size=13, sub_size=11)

    # Degraded read
    f.text(24, 256, "Degraded read", "", 13.5, 700)
    f.text(24, 274, "Zone c down", "hlt", 12, 650)
    frags = [("D1", "cell-new", "newt"), ("D2", "cell-new", "newt"), ("D4", "cell-new", "newt"), ("D5", "cell-new", "newt"), ("P2", "cell-hl", "hlt")]
    for i, (fn, fc, tc) in enumerate(frags):
        fx = 170 + i * 59
        f.rect(fx, 238, 54, 34, fc, rx=4)
        f.mono(fx + 27, 260, fn, tc, 12.5, 700, "middle")
    f.text(315, 288, "bytes 12–14 MB from each surviving peer", "muted", 11.5, anchor="middle")
    f.path("M464,255 H646", "ln-hl")
    f.text(555, 247, "5 drive reads · 10 MB", "hlt", 12, 650, "middle")
    f.node(650, 234, 230, 44, "2 MB photo (rebuilt)", "RS decode 5 → 1, verify + decrypt", "tint-ok", title_cls="okt", title_size=13, sub_size=11)
    f.save()


# ========================================== 07-repair-window-and-parallel
def fig_07_repair_window_and_parallel():
    f = Fig(
        "07-repair-window-and-parallel.svg", 960, 448,
        "Repair window T exponent and declustered parallel rebuild",
        "Top: short repair window T restores a 5+4 extent from 8 back to 9 fragments safely, while long T lets four more drives fail and drops below the 5-fragment threshold with risk growing as T to the 4th power. Bottom: declustered repair spreads 80,000 fragments across ~5,000 cell drives, cutting rebuild time from ~30 hours on one spare to ~32 minutes.",
    )
    f.header(
        "Shrinking the repair window T protects data as powerfully as extra parity",
        "Loss risk for 5+4 scales as T⁴; declustered parallel repair cuts rebuild time ~60×",
    )

    # Top row: two step charts
    for idx, (px, title, accent) in enumerate([
        (20, "Short repair window T → rebuilds safely", "ok"),
        (492, "Long repair window T → 4 more fail → data lost", "hl"),
    ]):
        f.rect(px, 68, 448, 198, "panel", rx=8)
        f.text(px + 18, 90, title, "okt" if accent == "ok" else "hlt", 13.5, 700)
        # Y axis labels 9..4
        f.text(px + 18, 108, "frags left", "muted", 10.5)
        for v in range(9, 3, -1):
            yy = 122 + (9 - v) * 18
            f.mono(px + 34, yy + 4, str(v), "muted", 11, anchor="end")
        # 5 needed dashed threshold
        y5 = 122 + 4 * 18
        f.line(px + 42, y5, px + 428, y5, "ln-dash")
        f.text(px + 424, y5 - 5, "5 needed", "muted", 10.5, anchor="end")

        if accent == "ok":
            # Shaded window (borderless tint so only the step curve carries stroke)
            f.el.append(f'<rect x="{px + 114}" y="114" width="102" height="108" fill="#f1f4ef" stroke="none"/>')
            f.path(f"M{px + 42},122 H{px + 114} V140 H{px + 216} V122 H{px + 428}", "ln-ok", arrow=False)
            f.text(px + 122, 156, "1st fails", "okt", 11, 700)
            f.text(px + 224, 138, "rebuilt to 9 ✓", "okt", 11.5, 700)
            f.path(f"M{px + 114},232 H{px + 214}", "ln-grey")
            f.text(px + 165, 249, "short T (~32 min)", "okt", 11.5, 650, "middle")
        else:
            f.el.append(f'<rect x="{px + 114}" y="114" width="240" height="108" fill="#f7f1ee" stroke="none"/>')
            f.path(
                f"M{px + 42},122 H{px + 114} V140 H{px + 168} V158 H{px + 224} V176 H{px + 286} V194 H{px + 354} V212 H{px + 428}",
                "ln-hl", arrow=False,
            )
            f.text(px + 120, 156, "1st", "hlt", 11, 700)
            f.text(px + 360, 208, "4 left → lost", "hlt", 11.5, 700)
            f.path(f"M{px + 114},232 H{px + 352}", "ln-grey")
            f.text(px + 234, 249, "long T (7d vs 1d ≈ 2,400× higher risk)", "hlt", 11.5, 650, "middle")

    # Bottom row: Single spare vs Declustered parallel repair
    f.rect(20, 282, 386, 150, "panel", rx=8)
    f.text(36, 304, "SINGLE-SPARE REBUILD (WIDE T)", "band")
    f.node(36, 318, 148, 56, "Failed 16 TB drive", "80,000 fragments", "tint-hl", title_cls="hlt", title_size=12.5, sub_size=11)
    f.path("M186,346 H224", "ln-hl")
    f.node(228, 318, 160, 56, "1 spare drive", "150 MB/s write cap", "box-hl", title_cls="hlt", title_size=12.5, sub_size=11)
    f.pill(110, 388, 206, 30, "~30 hours (1.25 days)", "pill-hl", "hlt", 13)

    f.rect(422, 282, 518, 150, "panel", rx=8)
    f.text(438, 304, "DECLUSTERED PARALLEL REPAIR ACROSS CELL 7 (SHORT T)", "band")
    f.worker_stack(438, 322, 168, 54, "~5,000 peer drives", "read 5 peers / frag", "80 TB total reads", "box-new", title_cls="newt", title_size=12.5, sub_size=10.5)
    f.path("M616,349 H736", "ln-ok")
    f.text(676, 336, "10 MB/s total / drive", "okt", 11, 650, "middle")
    f.text(676, 366, "96 TB ÷ 50 GB/s", "muted", 11, anchor="middle")
    f.worker_stack(740, 322, 178, 54, "~5,000 target drives", "~16 rebuilt frags each", "16 TB total writes", "box-ok", title_cls="okt", title_size=12.5, sub_size=10.5)
    f.pill(534, 388, 296, 30, "~32 minutes (~60× faster)", "pill-ok", "okt", 13)
    f.save()


# ======================================================= 08-metadata-key-layout
def fig_08_metadata_key_layout():
    f = Fig(
        "08-metadata-key-layout.svg", 960, 514,
        "Four-layer lookup chain for GET /pixie-photos/u42/sunset.jpg",
        "Bucket DB maps pixie-photos to bucket_id b42; Object Index maps (b42, u42/sunset.jpg, seq=41) to extent x7031 at offset 412 MB; Cell 7 Extent Map maps x7031 (epoch 5, 5+4) to fragment D3 on Node-89/Drive C; storage node reads 2 MB at offset 12 MB inside D3.",
    )
    f.header(
        "Key design and lookup chain: GET /pixie-photos/u42/sunset.jpg",
        "Three separate metadata stores match three different scales, update rates, and caching rules",
    )

    # 1. Bucket DB
    f.step(34, 88, 1)
    f.text(52, 92, "BUCKET DATABASE", "band")
    f.text(192, 92, "millions of rows · Raft · heavily cached on front ends", "muted", 11.5)
    f.rect(24, 102, 912, 54, "box", rx=6)
    f.line(238, 102, 238, 156, "div")
    f.text(38, 118, "KEY (bucket name)", "band")
    f.mono(38, 141, "pixie-photos", "", 13, 700)
    f.text(254, 118, "VALUE", "band")
    f.pill(254, 125, 134, 24, "bucket_id: b42", "pill-new", "newt", 11.5, mono=True)
    f.mono(404, 141, "owner: Pixie   policy: private   versioning: on   settings_version: 1", "muted", 11.5)

    # Connector 1 -> 2 cleanly into top of Object Index box
    f.path("M321,150 V176 H110 V218", "ln-new")
    f.mono(332, 171, "bucket_id = b42", "newt", 11.5, 650)

    # 2. Object Index
    f.step(34, 206, 2)
    f.text(142, 210, "OBJECT INDEX", "band")
    f.text(254, 210, "trillions of rows · 50K range partitions · LSM + 3-AZ Raft on NVMe", "muted", 11.5)
    f.rect(24, 220, 912, 76, "box-new", rx=6)
    f.line(356, 220, 356, 296, "div")
    f.text(38, 237, "SORT KEY  (bucket_id, key, seq DESC)", "band")
    f.mono(38, 261, "(b42, u42/sunset.jpg, seq=41)", "", 12.5, 700)
    f.text(38, 282, "newest seq sorts first · partition counter", "muted", 11)
    f.text(372, 237, "SERIALIZED VALUE", "band")
    f.pill(372, 245, 122, 24, "extent: x7031", "pill-new", "newt", 11.5, mono=True)
    f.pill(502, 245, 146, 24, "off 412 MB, 2 MB", "pill-ok", "okt", 11.5, mono=True)
    f.mono(658, 261, "ver: v1   etag: e1   crc1", "muted", 11.5)
    f.mono(372, 284, "storage_class: Standard · wrapped_data_key · tags · retention/legal_hold", "muted", 11)

    # Connector 2 -> 3 cleanly into KEY column of Extent Map (x=88) without crossing text
    f.path("M433,270 V314 H88 V344", "ln-new")
    f.mono(444, 311, "parse x7031 -> Cell 7", "newt", 11.5, 650)

    # 3. Extent Map
    f.step(34, 334, 3)
    f.text(112, 338, "EXTENT MAP (CELL 7)", "band")
    f.text(266, 338, "1B extents total (15 GB/cell) · Raft · cached on front ends", "muted", 11.5)
    f.rect(24, 348, 912, 56, "box", rx=6)
    f.line(156, 348, 156, 404, "div")
    f.text(38, 364, "KEY (extent_id)", "band")
    f.mono(38, 388, "x7031", "", 13, 700)
    f.text(172, 364, "VALUE", "band")
    f.mono(172, 388, "sealed · 5+4 · epoch: 5", "", 12, 600)
    f.pill(362, 371, 186, 24, "D3: Node-89 / DrvC (AZ c)", "pill-ok", "okt", 11.5, mono=True)
    f.mono(560, 388, "+ D1, D2, D4, D5, P1–P4 on 8 racks", "muted", 11.5)

    # Connector 3 -> 4 cleanly into sunset.jpg segment at x=455 without crossing subtitle
    f.path("M455,396 V452", "ln-ok")
    f.mono(466, 424, "read D3 · offset 12 MB, 2 MB", "okt", 11.5, 650)

    # 4. Fragment D3 on Drive C
    f.step(34, 442, 4)
    f.text(52, 446, "FRAGMENT D3 · DRIVE C", "band")
    f.text(218, 446, "200 MB (400–600 MB of x7031)", "muted", 11.5)
    f.rect(24, 456, 912, 40, "cell", rx=4)
    f.rect(325, 456, 260, 40, "tint-ok", rx=0)
    f.text(174, 481, "0–12 MB (earlier records)", "muted", 12, anchor="middle")
    f.mono(455, 481, "sunset.jpg · 12–14 MB (2 MB)", "okt", 12.5, 700, "middle")
    f.text(760, 481, "14–200 MB (later records)", "muted", 12, anchor="middle")
    f.save()


# ========================================================== 09-range-partitions
def fig_09_range_partitions():
    f = Fig(
        "09-range-partitions.svg", 960, 368,
        "Range partition split and stale-epoch routing retry",
        "The ordered object index splits into 10 GB LSM+Raft partitions. After P2 splits between keys into P2a and P2b at epoch 4, a front end with a stale epoch-3 map hits P2a, gets rejected by the epoch gate, refreshes its map, and commits PUT u42/sunset.jpg on P2b at epoch 4.",
    )
    f.header(
        "Ordered range partitions: splitting between keys with epoch fencing",
        "Each ~10 GB partition runs an LSM tree replicated across 3 zones with Raft",
    )

    # Top: Ordered keyspace
    f.text(24, 80, "ORDERED KEY SPACE", "band")
    f.rect(24, 92, 180, 66, "box", rx=6)
    f.text(114, 118, "Partition P1", "", 13, 700, "middle")
    f.mono(114, 138, "b00 .. b41", "muted", 11.5, anchor="middle")

    # Split P2 -> P2a + P2b
    f.rect(218, 92, 514, 66, "panel", rx=6)
    f.text(475, 80, "P2 SPLIT BETWEEN KEYS (NEVER INSIDE ONE KEY'S VERSIONS)", "band", anchor="middle")
    f.bar_rect(228, 102, 238, 46, accent="hl", cls="box")
    f.text(244, 122, "P2a · epoch 4", "hlt", 12.5, 700)
    f.mono(244, 140, "b42/a .. b42/u41  (3× Raft)", "muted", 11)

    f.bar_rect(482, 102, 238, 46, accent="ok", cls="box")
    f.text(498, 122, "P2b · epoch 4", "okt", 12.5, 700)
    f.mono(498, 140, "b42/u42 .. b42/z  (3× Raft)", "muted", 11)

    f.rect(746, 92, 190, 66, "box", rx=6)
    f.text(841, 118, "Partition P3", "", 13, 700, "middle")
    f.mono(841, 138, "b43 .. bFF", "muted", 11.5, anchor="middle")

    # Bottom: Stale front-end retry sequence
    f.node(24, 218, 200, 74, "Front End", "cached map: P2 @ epoch 3", "box-new", "(stale after split)", title_cls="newt")

    # (1) Stale PUT -> P2a epoch gate
    f.octagon(300, 194, 174, 52, "P2a epoch gate", "sees 3 < 4 → reject", "tint-hl", "hlt", cut=10)
    f.path("M226,226 H296", "ln-hl")
    f.step(260, 212, 1)
    f.mono(260, 194, "PUT (ep 3)", "hlt", 11, 650, "middle")
    f.path("M387,192 V152", "ln-dash-hl", arrow=False)

    # (2) Refresh map
    f.node(300, 294, 174, 46, "Partition Map", "P2a, P2b @ epoch 4", "box", title_size=12.5, sub_size=11)
    f.path("M298,316 H124 V296", "ln-new")
    f.step(212, 316, 2)
    f.text(212, 338, "refresh map (epoch 4)", "newt", 11.5, 650, "middle")

    # (3) Retry to P2b (clean corridor at y=268 between octagon y=246 and map y=294)
    f.node(548, 224, 236, 74, "P2b Leader (epoch 4)", "verifies epoch 4 == 4", "tint-ok", "commits u42/sunset.jpg ✓", title_cls="okt")
    f.path("M666,222 V152", "ln-dash-ok", arrow=False)
    f.path("M226,268 H544", "ln-ok")
    f.step(506, 268, 3)
    f.mono(506, 288, "retry (ep 4)", "okt", 11, 650, "middle")

    f.text(808, 246, "Rule: splits never", "muted", 11.5, 650)
    f.text(808, 264, "divide one key's", "muted", 11.5)
    f.text(808, 282, "versions (<100K/key).", "muted", 11.5)
    f.save()


# ================================================================= 10-versions
def fig_10_versions():
    f = Fig(
        "10-versions.svg", 960, 326,
        "Versioning and delete marker sequence for u42/sunset.jpg",
        "Four steps in a versioned bucket: PUT v1, PUT v2, plain DELETE inserts delete marker v3 so GET returns 404, and DELETE ?versionId=v3 removes the marker so GET returns v2 again.",
    )
    f.header(
        "Versioning and delete markers for u42/sunset.jpg",
        "Rows sort newest seq first; plain GET reads only the top row without a separate current pointer",
    )
    states = [
        ("1", "PUT", [("41", "v1", "photo", "cell-ok")], "GET → v1", "okt"),
        ("2", "PUT", [("57", "v2", "photo", "cell-ok"), ("41", "v1", "photo", "cell")], "GET → v2", "okt"),
        ("3", "DELETE", [("90", "v3", "delete marker", "cell-hl"), ("57", "v2", "photo", "cell"), ("41", "v1", "photo", "cell")], "GET → 404", "hlt"),
        ("4", "DELETE ?ver=v3", [("57", "v2", "photo", "cell-ok"), ("41", "v1", "photo", "cell")], "GET → v2", "okt"),
    ]
    for i, (n, op, rows, res, rcls) in enumerate(states):
        x = 20 + i * 234
        f.rect(x, 68, 222, 236, "panel", rx=8)
        f.step(x + 24, 92, n)
        f.mono(x + 42, 96, op, "", 12.5, 700)
        f.text(x + 16, 126, "seq", "muted", 11)
        f.text(x + 56, 126, "ver", "muted", 11)
        f.text(x + 100, 126, "kind", "muted", 11)
        for j, (seq, v, kind, cls) in enumerate(rows):
            y = 134 + j * 42
            f.rect(x + 10, y, 202, 34, cls, rx=4)
            f.mono(x + 18, y + 21, seq, "", 12)
            f.mono(x + 56, y + 21, v, "", 12, 700)
            f.text(x + 100, y + 21, kind, "hlt" if kind == "delete marker" else "", 12, 600 if j == 0 else 400)
        f.pill(x + 42, 266, 138, 26, res, "pill-hl" if rcls == "hlt" else "pill-ok", rcls, 12.5, mono=True)
    f.save()


# ============================================================ 11-list-delimiter
def fig_11_list_delimiter():
    f = Fig(
        "11-list-delimiter.svg", 960, 394,
        "Prefix LIST with delimiter skipping nested keys via one seek",
        "LIST with prefix u42/ and delimiter / emits three direct keys, records u42/trips/ on the first nested key, seeks directly to u42/trips0 to skip the nested group, and stops at u43/avatar.png.",
    )
    f.header(
        "Ordered LIST: prefix=u42/ & delimiter=/",
        "No real directories exist; seeking past ASCII '/' (47) to '0' (48) skips an entire nested group in one jump",
    )
    f.text(24, 80, "ORDERED KEYS IN OBJECT INDEX", "band")
    keys = [
        ("u42/avatar.png", "cell-ok", "okt"),
        ("u42/concert.mp4", "cell-ok", "okt"),
        ("u42/sunset.jpg", "cell-ok", "okt"),
        ("u42/trips/2025/beach.jpg", "cell-new", "newt"),
        ("u42/trips/2025/snow.jpg", "cell", "muted"),
        ("u42/trips/2026/lake.jpg", "cell", "muted"),
        ("u43/avatar.png", "cell-hl", "hlt"),
    ]
    for i, (k, cls, tcls) in enumerate(keys):
        y = 92 + i * 40
        f.rect(24, y, 272, 32, cls, rx=4)
        f.mono(38, y + 20, k, tcls if tcls == "muted" else "", 12, 650 if tcls != "muted" else 400)

    # Step markers & jump arc
    f.path("M302,96 H314 V200 H302", "ln-ok", arrow=False)
    f.step(336, 148, 1)
    f.text(354, 144, "seek to u42/", "", 12.5, 700)
    f.text(354, 161, "emit 3 direct keys", "muted", 11.5)

    f.step(336, 228, 2)
    f.text(354, 224, "hit extra '/' → emit", "newt", 12.5, 700)
    f.mono(354, 241, "u42/trips/", "newt", 11.5, 650)

    f.path("M298,236 C322,250 322,332 300,342", "ln-new")
    f.step(336, 290, 3)
    f.mono(354, 286, "seek u42/trips0", "newt", 12.5, 700)
    f.text(354, 303, "skips entire nested group", "muted", 11.5)

    f.step(336, 348, 4)
    f.text(354, 344, "stop (past u42/)", "hlt", 12.5, 700)
    f.text(354, 361, "return page + token", "muted", 11.5)

    # Response box
    f.text(566, 80, "LIST PAGE RESPONSE", "band")
    f.rect(566, 92, 370, 232, "box-new", rx=8)
    f.text(586, 120, "Contents (3 keys)", "okt", 13, 700)
    for i, k in enumerate(["u42/avatar.png", "u42/concert.mp4", "u42/sunset.jpg"]):
        f.mono(602, 146 + i * 24, k, "", 12.5)
    f.line(586, 212, 916, 212, "div")
    f.text(586, 238, "CommonPrefixes (1 group)", "newt", 13, 700)
    f.mono(602, 264, "u42/trips/", "newt", 12.5, 700)
    f.pill(586, 284, 330, 26, "4 results total (max 1,000 / page)", "pill", "muted", 11.5)

    f.text(566, 348, "ASCII '/' = 47, '0' = 48 → u42/trips0 sorts right after", "muted", 11.5)
    f.text(566, 366, "every key starting with u42/trips/.", "muted", 11.5)
    f.save()


# ========================================================= 12-multipart-commit
def fig_12_multipart_commit():
    f = Fig(
        "12-multipart-commit.svg", 960, 362,
        "Atomic multipart upload completion inside one object index partition",
        "Upload up9 and its 50 parts for u42/concert.mp4 share the (b42, u42/concert.mp4) sort-key prefix. CompleteMultipartUpload validates all 50 part rows, writes the visible object row at seq 88, marks up9 completed with a 7-day cached result, and deletes the part rows in one local Raft transaction.",
    )
    f.header(
        "Multipart completion for 5 GB u42/concert.mp4 (50 × 100 MB parts)",
        "Sharing the (b42, u42/concert.mp4) key prefix keeps upload, parts, and object in one Raft partition",
    )

    # Left panel: Before
    f.rect(20, 72, 412, 268, "panel", rx=8)
    f.text(36, 94, "BEFORE COMPLETE (ONE PARTITION · INVISIBLE)", "band")
    rows_b = [
        ("(b42, concert.mp4, upload, up9)", "state: open", "cell-new"),
        ("(b42, concert.mp4, part, up9, 1)", "x7029 · 0 MB, 100 MB", "cell"),
        ("(b42, concert.mp4, part, up9, 7)", "x7032 · 300 MB, 100 MB", "cell-ok"),
        ("...", "parts 8 .. 49 in extents", "panel"),
        ("(b42, concert.mp4, part, up9, 50)", "x7041 · 600 MB, 100 MB", "cell"),
    ]
    for i, (k, v, cls) in enumerate(rows_b):
        y = 106 + i * 44
        f.rect(32, y, 388, 36, cls, rx=4)
        f.mono(42, y + 16, k, "", 11, 650 if i in (0, 2) else 400)
        f.mono(42, y + 30, v, "muted", 10.5)

    # Center arrow
    f.path("M436,204 H524", "ln-ok")
    f.text(480, 180, "Complete", "okt", 12.5, 700, "middle")
    f.text(480, 196, "1 local", "okt", 11.5, 650, "middle")
    f.text(480, 222, "Raft txn", "okt", 11.5, 650, "middle")

    # Right panel: After
    f.rect(528, 72, 412, 268, "panel", rx=8)
    f.text(544, 94, "AFTER COMPLETE (ATOMIC REFERENCE TRANSFER)", "band")
    f.bar_rect(540, 108, 388, 78, accent="ok", cls="box")
    f.text(556, 128, "Visible object row", "okt", 12.5, 700)
    f.mono(556, 147, "(b42, u42/concert.mp4, seq=88)", "", 11.5, 700)
    f.mono(556, 165, "50 part locations (or manifest extent ptr)", "muted", 11)
    f.pill(834, 114, 84, 22, "VISIBLE", "pill-ok", "okt", 10.5)

    f.bar_rect(540, 198, 388, 58, accent="new", cls="box")
    f.text(556, 218, "Completed upload record (idempotent retry)", "newt", 12, 700)
    f.mono(556, 236, "(b42, concert.mp4, upload, up9) · result cached 7d", "muted", 10.5)

    f.rect(540, 268, 388, 56, "cell-dash", rx=5)
    f.text(556, 290, "All 50 part rows removed in the same transaction", "muted", 12, 650)
    f.text(556, 309, "No gap between part drop & object add → GC safe", "okt", 11.5, 650)
    f.save()


# ================================================= 13-hotspots-and-coalescing
def fig_13_hotspots_and_coalescing():
    f = Fig(
        "13-hotspots-and-coalescing.svg", 980, 388,
        "Avoiding hot index partitions and linearizable lookup coalescing",
        "Left: timestamp-prefixed keys keep 100% of writes on the rightmost split partition, while a short hash prefix spreads writes across partitions. Right: a GET arriving after PUT v2 commits cannot share an earlier lookup L1 that may return stale v1; it triggers a fresh lookup L2.",
    )
    f.header(
        "Handling skew: monotonic key prefixes and viral-object coalescing",
        "Hash prefixes spread sequential writes across partitions; linearizable coalescing keeps hot reads strongly consistent",
    )

    # LEFT PANEL: Hot range vs hash prefix
    f.rect(20, 68, 458, 302, "panel", rx=8)
    f.text(36, 90, "1. MONOTONIC KEYS VS. HASH PREFIX", "band")

    # Bad: timestamps
    f.bar_rect(34, 102, 430, 120, accent="hl", cls="box")
    f.text(50, 123, "Timestamp keys: splitting fails to spread writes", "hlt", 12.5, 700)
    f.mono(50, 146, "2026-12-07T14:00:01", "hlt", 11)
    f.mono(50, 164, "2026-12-07T14:00:02", "hlt", 11)
    f.rect(220, 132, 104, 42, "cell", rx=4)
    f.text(272, 150, "P8a (old)", "muted", 11.5, 600, "middle")
    f.text(272, 166, "0% writes", "muted", 10.5, anchor="middle")
    f.rect(338, 132, 114, 42, "tint-hl", rx=4)
    f.text(395, 150, "P8b (rightmost)", "hlt", 11.5, 700, "middle")
    f.text(395, 166, "100% writes!", "hlt", 10.5, 700, "middle")
    # Route cleanly below P8a into P8b
    f.path("M188,162 C226,192 316,192 356,176", "ln-hl")
    f.text(50, 210, "Every new timestamp still sorts after the split point.", "muted", 11.5)

    # Good: hash prefix
    f.bar_rect(34, 234, 430, 124, accent="ok", cls="box")
    f.text(50, 255, "Short hash prefix: spreads writes evenly", "okt", 12.5, 700)
    for i, (k, pn) in enumerate([("0a/2026-12-07...", "P1"), ("3f/2026-12-07...", "P4"), ("9c/2026-12-07...", "P8")]):
        yy = 268 + i * 24
        f.mono(50, yy + 14, k, "", 11)
        f.path(f"M184,{yy + 10} H250", "ln-ok")
        f.rect(254, yy, 196, 20, "cell-ok", rx=4)
        f.text(352, yy + 14, f"{pn} · ~625 writes/s", "okt", 11, 650, "middle")
    f.text(50, 349, "16 prefixes cut 10K/s to ~625/s each (trade: merge 16 LISTs).", "muted", 11)

    # RIGHT PANEL: Linearizable lookup coalescing
    f.rect(494, 68, 466, 302, "panel", rx=8)
    f.text(510, 90, "2. LINEARIZABLE LOOKUP COALESCING (VIRAL OBJECT)", "band")
    f.text(510, 110, "time →", "muted", 11.5)
    f.path("M560,106 H938", "ln-grey")

    # Vertical time guides
    for tx, tl in [(560, "t0"), (664, "t1"), (736, "t2"), (810, "t3"), (918, "t4")]:
        f.line(tx, 116, tx, 314, "ln-dash")
        f.mono(tx, 330, tl, "muted", 11, anchor="middle")

    # Row 1: L1
    f.text(510, 146, "L1", "newt", 12, 700)
    f.rect(560, 130, 250, 26, "cell-new", rx=5)
    f.text(685, 147, "lookup L1 (reads v1)", "newt", 11.5, 650, "middle")

    # Row 2: PUT v2
    f.text(510, 190, "PUT", "okt", 12, 700)
    f.rect(624, 174, 40, 26, "tint-ok", rx=5)
    f.text(644, 191, "v2", "okt", 11.5, 700, "middle")
    f.text(672, 191, "commits & returns 200", "okt", 11, 650)

    # Row 3: GET2 arrives at t2 -> blocked from L1, joins L2
    f.text(510, 238, "GET2", "hlt", 12, 700)
    f.octagon(684, 214, 140, 38, "× cannot join L1", "would return stale v1", "tint-hl", "hlt", cut=8, title_size=11, sub_size=10)

    # Row 4: L2
    f.text(510, 290, "L2", "okt", 12, 700)
    f.rect(736, 274, 182, 26, "tint-ok", rx=5)
    f.text(827, 291, "fresh L2 (reads v2 ✓)", "okt", 11.5, 700, "middle")
    f.path("M736,252 V272", "ln-ok")
    f.text(510, 355, "GET2 + later waiters share L2 → leader sees ≤165 concurrent lookups.", "muted", 11.5)
    f.save()


# ================================================= 14-gc-safety-and-compaction
def fig_14_gc_safety_and_compaction():
    f = Fig(
        "14-gc-safety-and-compaction.svg", 960, 412,
        "Upload commit deadline versus GC floor and safe extent compaction",
        "Top: the index rejects commits more than 6 hours after a record's signed storage timestamp, while GC waits 24 hours, leaving an 18-hour clock-skew margin. Bottom: compaction copies live records from 30%-dead x7031 to x9120, updates each index row conditionally, and quarantines x7031 for 7 days to match index backups.",
    )
    f.header(
        "Safe garbage collection: protecting in-flight uploads and backups",
        "Two time fences guarantee GC never deletes live uploads or bytes still needed by a restored backup",
    )

    # Band A: Upload vs GC race timeline
    f.rect(20, 68, 920, 144, "panel", rx=8)
    f.text(36, 90, "A. UPLOAD-VS-GC INVARIANT (WHY GC NEVER DELETES AN IN-FLIGHT PUT)", "band")
    ay = 148
    f.path(f"M56,{ay} H906", "ln-grey")

    # t=0
    f.el.append(f'<circle cx="72" cy="{ay}" r="6" fill="#596d7d"/>')
    f.mono(72, 126, "t = 0 h", "newt", 12, 700, "middle")
    f.text(72, 174, "bytes saved", "muted", 11, anchor="middle")
    f.text(72, 190, "(signed ts)", "muted", 10.5, anchor="middle")

    # 0..6h valid commit zone
    f.rect(86, ay - 6, 198, 12, "tint-ok", rx=2)
    f.text(185, 132, "commit allowed (≤ 6 h)", "okt", 11.5, 650, "middle")

    # t+6h fence
    f.octagon(290, 124, 144, 48, "6 h commit fence", "reject late commits", "tint-hl", "hlt", cut=9, title_size=11.5, sub_size=10.5)

    # 6h..24h clock skew margin
    f.rect(438, ay - 6, 206, 12, "cell", rx=2)
    f.text(541, 132, "18-hour clock-skew buffer", "muted", 11.5, 650, "middle")
    f.text(541, 176, "neither commit nor GC acts", "muted", 11, anchor="middle")

    # t+24h GC eligible
    f.el.append(f'<circle cx="654" cy="{ay}" r="6" fill="#66765c"/>')
    f.mono(654, 114, "t + 24 h", "okt", 12, 700, "middle")
    f.rect(664, ay - 6, 232, 12, "tint-new", rx=2)
    f.text(780, 132, "GC safe to reclaim", "newt", 12, 700, "middle")
    f.text(780, 176, "unreferenced record can never commit", "muted", 11, anchor="middle")

    # Band B: 4-step compaction
    f.rect(20, 228, 920, 166, "panel", rx=8)
    f.text(36, 250, "B. EXTENT COMPACTION & 7-DAY QUARANTINE", "band")

    boxes = [
        (36, 266, 196, 86, "1. Pick x7031", "sealed > 24 h", "≥ 30% dead (hint)", "box-hl", "hlt"),
        (264, 266, 200, 86, "2. Verify live", "check each header", "vs. index leader", "box-new", "newt"),
        (496, 266, 212, 86, "3. Copy + CAS", "copy live → x9120", "CAS: only if still x7031", "box-ok", "okt"),
        (740, 266, 184, 86, "4. Quarantine 7d", "matches 7d backups", "re-check → delete", "tint-new", "newt"),
    ]
    for bx, by, bw, bh, t, s1, s2, cls, tcls in boxes:
        f.node(bx, by, bw, bh, t, s1, cls, s2, title_cls=tcls, title_size=13, sub_size=11)
    f.path("M234,309 H260", "ln-grey")
    f.path("M466,309 H492", "ln-ok")
    f.path("M710,309 H736", "ln-new")
    f.text(480, 376, "CAS prevents resurrection if DELETE removed v1 mid-copy. 7-day quarantine keeps restored index backups valid.", "muted", 11.5, anchor="middle")
    f.save()


# ======================================================== 15-full-architecture
def fig_15_full_architecture():
    f = Fig(
        "15-full-architecture.svg", 1060, 578,
        "Full evolved object storage architecture across control, cell, background, and replication planes",
        "Region-wide front ends authenticate, encrypt, cache immutable blocks, and talk to the Raft-backed Bucket DB and 50,000-partition Object Index (which writes a transactional outbox to Kafka). Twenty independent storage cells each run a Raft Placement and Extent Map over 3-AZ HDD+NVMe storage nodes storing 5+4 fragments. Background workers encode, repair, scrub, compact, run lifecycle rules, and replicate asynchronously to Region B.",
    )
    f.header(
        "Full evolved architecture: metadata plane, 20 storage cells, and async planes",
        "Cylinders = durable Raft/disk stores · stacked cards = stateless pools · segmented bar = Kafka change log",
    )

    # PLANE 1: Region-wide control & metadata
    f.rect(20, 66, 988, 152, "panel", rx=8)
    f.step(38, 84, 1)
    f.text(56, 88, "REGION-WIDE FRONT ENDS & METADATA PLANE (SHARED ACROSS ALL BUCKETS)", "band")

    f.node(36, 114, 102, 68, "Clients /", "CDN", "box-ink", title_size=12.5, sub_size=12.5)
    f.path("M140,148 H170", "ln")

    f.worker_stack(174, 108, 194, 80, "Front Ends (165)", "Auth · shuffle-sharded · KMS", "NVMe block cache · x7→Cell 7", "box-ok", title_cls="okt", title_size=13, sub_size=10.5)

    f.db_cylinder(416, 96, 150, 54, "Bucket DB", "Raft · cached", "box-new", title_cls="newt", title_size=12.5, sub_size=10.5)
    f.db_cylinder(416, 158, 250, 52, "Object Index (300 NVMe)", "50K LSM+Raft ranges · Outbox", "tint-new", title_cls="newt", title_size=12.5, sub_size=10.5)
    f.path("M376,132 H412", "ln-new")
    f.path("M376,176 H412", "ln-new")

    f.kafka_log(730, 148, 260, 54, "Kafka · change log", "transactional outbox events", "box", accent="ok")
    f.path("M668,180 H726", "ln-ok")
    f.text(697, 171, "relay", "okt", 10.5, 650, "middle")

    # PLANE 2: 20 Storage Cells
    f.rect(20, 240, 960, 164, "panel", rx=8)
    f.step(38, 258, 2)
    f.text(56, 262, "20 INDEPENDENT STORAGE CELLS (3 AZs · 5% BLAST RADIUS)", "band")

    # Cell 1 ghost
    f.rect(36, 274, 118, 114, "box", rx=6)
    f.text(95, 302, "Cell 1", "muted", 13, 700, "middle")
    f.mono(95, 324, "x1xxx", "muted", 11.5, anchor="middle")
    f.text(95, 348, "own Extent Map", "muted", 11, anchor="middle")
    f.text(95, 364, "+ 3-AZ HDDs", "muted", 11, anchor="middle")

    # Cell 7 expanded
    f.rect(168, 272, 650, 118, "box-new", rx=8)
    f.text(184, 291, "Cell 7 (x7xxx · ~5,625 HDDs after 5+4)", "newt", 12.5, 700)

    f.db_cylinder(184, 302, 206, 74, "Placement + Extent Map", "Raft · 15 GB/cell", "tint-new", title_cls="newt", sub2="epoch fencing + CAS", title_size=12, sub_size=10.5)
    f.path("M392,339 H438", "ln-ok")

    f.rect(442, 300, 360, 78, "panel", rx=6)
    f.text(456, 317, "STORAGE NODES (HDD + NVMe WAL · 5+4)", "band")
    for i, (zn, fr) in enumerate([("AZ a", "D1 D4 P2"), ("AZ b", "D2 D5 P3"), ("AZ c", "D3 P1 P4")]):
        f.node(456 + i * 114, 325, 106, 44, zn, fr, "box-ok", title_cls="okt", title_size=12, sub_size=10.5)

    # Cell 8..20 ghost
    f.rect(832, 274, 134, 114, "box-dash", rx=6)
    f.text(899, 302, "Cells 8..20", "okt", 13, 700, "middle")
    f.mono(899, 324, "x8xxx ..", "muted", 11.5, anchor="middle")
    f.text(899, 348, "take new PUTs", "okt", 11, 650, "middle")
    f.text(899, 364, "if Cell 7 degrades", "muted", 11, anchor="middle")

    # Front End -> Cell 7 direct route (drops at x=660 completely clear of band title)
    f.path("M271,190 V228 H660 V268", "ln-ok")
    f.text(465, 223, "parse x7031 → route direct to Cell 7", "okt", 11, 650, "middle")

    # PLANE 3: Background Workers & Cross-Region Replication
    f.rect(20, 426, 988, 138, "panel", rx=8)
    f.step(38, 444, 3)
    f.text(56, 448, "BACKGROUND DATA MAINTENANCE & ASYNC CROSS-REGION REPLICATION", "band")

    workers = [
        (36, "Erasure Encoder", "sealed 3× → 5+4", "CAS epoch 4 → 5"),
        (220, "Repair & Scrubber", "32m parallel rebuild", "30d scrub · auditor"),
        (404, "Compactor & GC", "24h floor · 30% dead", "CAS index · 7d quar."),
        (588, "Lifecycle & Events", "daily follower scan", "tier / expire / abort"),
    ]
    for wx, wt, ws1, ws2 in workers:
        f.worker_stack(wx, 470, 162, 74, wt, ws1, ws2, "box", title_size=12, sub_size=10.5)

    # Clean inter-plane maintenance connectors (label centered neatly between arrows)
    f.path("M215,424 V406", "ln-dash-ok")
    f.path("M695,424 V406", "ln-dash-new")
    f.text(455, 419, "background cell & index maintenance (CAS updates)", "muted", 11, anchor="middle")

    # Cross-Region Replicator -> Region B via dedicated outer right channel at x=1000
    f.bar_rect(780, 460, 212, 86, accent="new", cls="box")
    f.text(796, 480, "Cross-Region Replicator", "newt", 12.5, 700)
    f.text(796, 498, "copies bytes → Region B", "muted", 11)
    f.text(796, 514, "separate acct · RPO = max lag", "muted", 10.5)
    f.pill(796, 521, 180, 19, "3-region write lease", "pill-hl", "hlt", 10)
    f.path("M992,175 H1006 V496 H996", "ln-dash-ok")
    f.text(1014, 326, "Kafka", "okt", 11, 650)
    f.text(1014, 341, "events", "okt", 11, 650)
    f.save()


# ============================================================ 16-growth-stages
def fig_16_growth_stages():
    f = Fig(
        "16-growth-stages.svg", 960, 390,
        "Four-stage growth staircase for object storage",
        "Schematic growth staircase with triggers on each riser: Stage 1 One server (20 GB), Stage 2 Three copies (20 TB), Stage 3 Packed extents, range index, and 5+4 (2 PB), Stage 4 20 cells, storage tiers, and multi-region (1 EB).",
    )
    f.header(
        "Evolution staircase: add complexity only when measurements trigger it",
        "Schematic progression (heights show order, not scale) · object keys and version IDs never change",
    )

    stages = [
        (24, 266, "Stage 1 · One server", "10K photos · 20 GB", "DB + 1 file/photo + backups", "box", ""),
        (256, 206, "Stage 2 · Three copies", "10M photos · 20 TB", "Replicated DB + 3 checked copies", "box-new", "newt"),
        (488, 146, "Stage 3 · Extents & 5+4", "1B photos · 2 PB", "1 GB extents · ranges · 5+4 · GC", "box-ok", "okt"),
        (720, 86, "Stage 4 · Cells & regions", "1T objects · 1 EB", "20 cells · tiers · async CRR", "tint-ok", "okt"),
    ]
    risers = [
        (256, 266, 206, "Drive loss & uptime"),
        (488, 206, 146, "IOPS, rebuilds & 3× disk"),
        (720, 146, 86, "Blast radius & region DR"),
    ]
    for sx, sy, t, s1, s2, cls, tcls in stages:
        f.node(sx, sy, 216, 76, t, s1, cls, s2, title_cls=tcls, title_size=13, sub_size=11)

    for rx, y_lo, y_hi, trig in risers:
        f.path(f"M{rx - 16},{y_lo + 38} H{rx - 8} V{y_hi + 38} H{rx - 2}", "ln-hl")
        # Place each trigger pill right beside the riser, centered above the left half of the transition
        f.pill(rx - 208, y_hi + 22, 194, 24, trig, "pill-hl", "hlt", 10.5)

    f.text(480, 368, "Keep checksums, repair, and tested backups working at Stage 2 before relying on durability estimates.", "muted", 12, anchor="middle")
    f.save()


def main():
    fig_00_overview()
    fig_01_problem_sizing()
    fig_02_baseline_architecture()
    fig_03_put_flow()
    fig_04_extent_and_cell_layout()
    fig_05_encode_and_zone_loss()
    fig_06_degraded_read()
    fig_07_repair_window_and_parallel()
    fig_08_metadata_key_layout()
    fig_09_range_partitions()
    fig_10_versions()
    fig_11_list_delimiter()
    fig_12_multipart_commit()
    fig_13_hotspots_and_coalescing()
    fig_14_gc_safety_and_compaction()
    fig_15_full_architecture()
    fig_16_growth_stages()


if __name__ == "__main__":
    main()
