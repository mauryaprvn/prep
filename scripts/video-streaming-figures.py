"""Figures for markdown/system-design/10-problems/05-video-streaming.md.

Visual system: instructions/diagrams/AGENTS.md palette + semantic shapes.
  - White canvas (#ffffff), graphite ink (#272b28), muted labels (#535b55),
    connectors (#667168), and light dividers (#d8dcd6).
  - Three restrained accents:
      olive (#66765c, tint #f1f4ef) = active/ready path, playable state, safe commit
      clay  (#775645, tint #f7f1ee) = trap, failure, cache miss, blocked/stale state
      slate (#596d7d, tint #eef1f2) = metadata, keys, routing, control plane, packages
  - Semantic silhouettes:
      cylinder      = durable store (Metadata DB, Policy DB, Object Storage)
      stacked cards = stateless service / worker pool / edge fleet
      octagon       = policy & token enforcement gate
      segmented log = append-only event stream / policy log
      table card    = relational storage & key layout

Running example:
  - Maya uploads surf.mov (10 min, 1080p at 20 Mbit/s, 1.5 GB) -> video_id surf-video
  - Upload vireo-upload-1 (S3 multipart s3-upload-1, 15 x 100 MB parts) -> object-version-1, source-1
  - 20 chunks of 30 s; 5 video renditions (1080p..240p) + audio = 737 MB total; 100 x 6 s segments
  - Segment 40 (4:00 to 4:06): 720p bytes 74,310,000..76,211,999 (1,902,000 B) in 2 MB blocks 37 & 38
  - Omar watches on a train (8 Mbit/s -> 0.6 Mbit/s); Asha shares block 37 cache key
  - Takedown at 14:00:00: copyright-block -> policy version 7 -> 8, PolicyLog change 500

Usage:
  /opt/homebrew/bin/python3 scripts/video-streaming-figures.py \
      markdown/system-design/10-problems/assets/video-streaming
"""
import html
import os
import sys

ROOT = (
    sys.argv[1]
    if len(sys.argv) > 1
    else "markdown/system-design/10-problems/assets/video-streaming"
)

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
  .cell { fill: #f3f5f2; stroke: #c9cec7; stroke-width: 1.1; }
  .cell-new { fill: #eef1f2; stroke: #8fa2b0; stroke-width: 1.15; }
  .cell-hl { fill: #f7f1ee; stroke: #b89888; stroke-width: 1.15; }
  .cell-ok { fill: #f1f4ef; stroke: #8fa185; stroke-width: 1.15; }
  .pill { fill: #f1f3f0; stroke: #c9cec7; stroke-width: 1; }
  .pill-new { fill: #eef1f2; stroke: #9fb0bc; stroke-width: 1.1; }
  .pill-hl { fill: #f7f1ee; stroke: #c4a798; stroke-width: 1.1; }
  .pill-ok { fill: #f1f4ef; stroke: #9fb095; stroke-width: 1.1; }
  .bar { fill: #eef1f2; stroke: #596d7d; stroke-width: 1.35; }
  .bar-hl { fill: #f7f1ee; stroke: #775645; stroke-width: 1.45; }
  .bar-ok { fill: #f1f4ef; stroke: #66765c; stroke-width: 1.45; }
  .ln { stroke: #272b28; stroke-width: 1.75; fill: none; }
  .ln-grey { stroke: #667168; stroke-width: 1.5; fill: none; }
  .ln-hl { stroke: #775645; stroke-width: 1.85; fill: none; }
  .ln-new { stroke: #596d7d; stroke-width: 1.85; fill: none; }
  .ln-ok { stroke: #66765c; stroke-width: 1.85; fill: none; }
  .ln-dash { stroke: #9aa39b; stroke-width: 1.35; fill: none; stroke-dasharray: 5 4; }
  .ln-dash-ok { stroke: #66765c; stroke-width: 1.5; fill: none; stroke-dasharray: 5 4; }
  .ln-dash-hl { stroke: #775645; stroke-width: 1.5; fill: none; stroke-dasharray: 5 4; }
  .ln-dash-new { stroke: #596d7d; stroke-width: 1.5; fill: none; stroke-dasharray: 5 4; }
  .axis { stroke: #c9cec7; stroke-width: 1.25; fill: none; }
  .grid { stroke: #e3e6e1; stroke-width: 1; fill: none; }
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
    "ln-dash-hl": "ho",
    "ln-dash-new": "hb",
    "ln-hl": "ho",
    "ln-new": "hb",
    "ln-ok": "hg",
}

ACCENT = {
    "ok": "#66765c",
    "hl": "#775645",
    "new": "#596d7d",
    "ink": "#272b28",
    "grey": "#9aa39b",
}


class Fig:
    def __init__(self, name, w, h, title, desc):
        self.name = name
        self.w = w
        self.h = h
        self.title = title
        self.desc = desc
        self.el = []

    def rect(self, x, y, w, h, cls="box", rx=6):
        self.el.append(f'<rect class="{cls}" x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}"/>')

    def bar_rect(self, x, y, w, h, accent="ok", rx=6, cls="box"):
        self.rect(x, y, w, h, cls, rx=rx)
        c = ACCENT[accent]
        self.el.append(f'<rect x="{x + 0.6}" y="{y + 0.6}" width="4.2" height="{h - 1.2}" rx="2" fill="{c}"/>')

    def text(self, x, y, s, cls="", size=14, weight=None, anchor="start"):
        a = f' class="{cls}"' if cls else ""
        a += f' font-size="{size}"'
        if weight:
            a += f' font-weight="{weight}"'
        if anchor != "start":
            a += f' text-anchor="{anchor}"'
        self.el.append(f'<text{a} x="{x}" y="{y}">{html.escape(s, quote=False)}</text>')

    def mono(self, x, y, s, cls="", size=12.5, weight=None, anchor="start"):
        self.text(x, y, s, ("mono " + cls).strip(), size, weight, anchor)

    def path(self, d, cls="ln", arrow=True):
        m = f' marker-end="url(#{HEADS[cls]})"' if arrow and cls in HEADS else ""
        self.el.append(f'<path class="{cls}" d="{d}"{m}/>')

    def line(self, x1, y1, x2, y2, cls="ln", arrow=True):
        self.path(f"M{x1},{y1} L{x2},{y2}", cls, arrow)

    def step(self, cx, cy, n):
        self.el.append(f'<circle class="dot" cx="{cx}" cy="{cy}" r="10.5"/>')
        self.text(cx, cy + 4, str(n), "dot-t", 11.5, anchor="middle")

    def pill(self, x, y, w, h, label, tone="default", mono=False, size=11.5):
        cls = {"default": "pill", "ok": "pill-ok", "hl": "pill-hl", "new": "pill-new"}[tone]
        tcls = {"default": "muted", "ok": "okt", "hl": "hlt", "new": "newt"}[tone]
        self.rect(x, y, w, h, cls, rx=h / 2)
        if mono:
            self.mono(x + w / 2, y + h / 2 + 4, label, tcls, size, 600, "middle")
        else:
            self.text(x + w / 2, y + h / 2 + 4, label, tcls, size, 600, "middle")

    def node(self, x, y, w, h, title, sub=None, cls="box", sub2=None, accent=None):
        if accent:
            self.bar_rect(x, y, w, h, accent, cls=cls)
        else:
            self.rect(x, y, w, h, cls)
        lines = 1 + (sub is not None) + (sub2 is not None)
        top = y + h / 2 - (lines - 1) * 9 + 4.5
        self.text(x + w / 2, top, title, "", 13.5, 650, "middle")
        if sub is not None:
            self.text(x + w / 2, top + 17.5, sub, "muted", 12, anchor="middle")
        if sub2 is not None:
            self.text(x + w / 2, top + 34.5, sub2, "muted", 11.5, anchor="middle")

    def stack(self, x, y, w, h, title, sub=None, accent=None, count_label=None, sub2=None):
        self.rect(x + 8, y - 7, w, h, "box", rx=6)
        self.rect(x + 4, y - 3.5, w, h, "box", rx=6)
        self.node(x, y, w, h, title, sub, sub2=sub2, accent=accent)
        if count_label:
            self.text(x + w + 4, y - 10, count_label, "muted", 11, 600, "end")

    def cylinder(self, x, y, w, h, title, sub=None, tone="default", sub2=None):
        ry = 8.0
        fill = {"default": "#ffffff", "ok": "#f1f4ef", "new": "#eef1f2", "hl": "#f7f1ee"}[tone]
        stroke = {"default": "#667168", "ok": "#66765c", "new": "#596d7d", "hl": "#775645"}[tone]
        body = (
            f"M{x},{y + ry} L{x},{y + h - ry} "
            f"A{w/2},{ry} 0 0,0 {x + w},{y + h - ry} "
            f"L{x + w},{y + ry} Z"
        )
        self.el.append(f'<path d="{body}" fill="{fill}" stroke="{stroke}" stroke-width="1.55"/>')
        self.el.append(
            f'<ellipse cx="{x + w/2}" cy="{y + ry}" rx="{w/2}" ry="{ry}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="1.55"/>'
        )
        lines = 1 + (sub is not None) + (sub2 is not None)
        body_top = y + 2 * ry + 2
        body_h = h - 3 * ry
        cy = body_top + body_h / 2
        top = cy - (lines - 1) * 7.8 + 4
        self.text(x + w / 2, top, title, "", 13, 650, "middle")
        if sub:
            self.text(x + w / 2, top + 15.5, sub, "muted", 11.2, anchor="middle")
        if sub2:
            self.text(x + w / 2, top + 30, sub2, "muted", 10.8, anchor="middle")

    def octagon(self, x, y, w, h, title, sub=None, tone="new"):
        c = 10
        pts = (
            f"{x+c},{y} {x+w-c},{y} {x+w},{y+c} {x+w},{y+h-c} "
            f"{x+w-c},{y+h} {x+c},{y+h} {x},{y+h-c} {x},{y+c}"
        )
        fill = {"default": "#ffffff", "ok": "#f1f4ef", "new": "#eef1f2", "hl": "#f7f1ee"}[tone]
        stroke = {"default": "#272b28", "ok": "#66765c", "new": "#596d7d", "hl": "#775645"}[tone]
        self.el.append(f'<polygon points="{pts}" fill="{fill}" stroke="{stroke}" stroke-width="1.65"/>')
        if sub:
            self.text(x + w / 2, y + h / 2 - 2, title, "", 13, 650, "middle")
            self.text(x + w / 2, y + h / 2 + 14.5, sub, "muted", 11.5, anchor="middle")
        else:
            self.text(x + w / 2, y + h / 2 + 4.5, title, "", 13, 650, "middle")

    def log_bar(self, x, y, w, h, items, label=None):
        if label:
            self.text(x, y - 6, label, "band", 11)
        n = len(items)
        cw = w / n
        for i, (txt, cls) in enumerate(items):
            cx = x + i * cw
            self.rect(cx, y, cw - 3, h, cls, rx=4)
            self.mono(cx + (cw - 3) / 2, y + h / 2 + 4, txt, "", 11, 600, "middle")

    def sql_record(self, x, y, name, fields, values, highlighted=(), hl_tone="cell-new", val_size=11.5):
        width = sum(cw for _, cw in fields)
        self.text(x, y - 8, name, "", 14, 650)
        self.rect(x, y, width, 25, "panel", 0)
        self.rect(x, y + 25, width, 29, "box", 0)
        left = x
        for i, ((field, cw), val) in enumerate(zip(fields, values)):
            if i in highlighted:
                self.rect(left, y + 25, cw, 29, hl_tone, 0)
            if i:
                self.path(f"M{left},{y} V{y + 54}", "grid", False)
            self.mono(left + 7, y + 16.5, field, "muted", 11, 600)
            self.mono(left + 7, y + 43.5, val, "", val_size)
            left += cw

    def save(self):
        os.makedirs(ROOT, exist_ok=True)
        body = "\n".join(self.el)
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" '
            f'width="{self.w}" height="{self.h}" role="img" aria-labelledby="title desc" '
            f'xml:space="preserve">\n'
            f'<title id="title">{html.escape(self.title)}</title>\n'
            f'<desc id="desc">{html.escape(self.desc)}</desc>\n'
            f"<style>{STYLE}</style>\n{DEFS}\n"
            f'<rect width="{self.w}" height="{self.h}" fill="#ffffff"/>\n'
            f"{body}\n</svg>\n"
        )
        out = os.path.join(ROOT, self.name)
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(svg)
        print(out)


# ---------------------------------------------------------------------------
# 00: Plain-language problem overview (zero internal architecture jargon)
# ---------------------------------------------------------------------------
def fig00_overview():
    f = Fig(
        "00-overview.svg",
        980,
        248,
        "Vireo video streaming overview",
        "Maya uploads surf.mov (10 min, 1.5 GB). Vireo saves the original, prepares smaller quality copies in short playable pieces, checks access rules, and lets Omar stream smoothly on a train even as his signal drops from 8 Mbit/s to 0.6 Mbit/s, while blocking taken-down videos.",
    )
    f.text(24, 28, "Vireo video upload and playback flow", "", 15.5, 700)
    f.text(956, 28, "surf.mov (10 min · 1.5 GB) -> Omar on a train (8 -> 0.6 Mbit/s)", "muted", 12, anchor="end")

    # Input
    f.node(24, 68, 152, 74, "Creator upload", "Maya · surf.mov", sub2="1080p · 20 Mbit/s", accent="new")

    # Step 1: Store & verify
    f.node(214, 68, 158, 74, "1. Store original", "Resumable upload", sub2="Check safety & rights", accent="new")

    # Step 2: Prepare copies
    f.node(410, 68, 174, 74, "2. Prepare copies", "480p first, then HD", sub2="6 s aligned pieces", accent="ok")

    # Step 3: Access check gate
    f.octagon(622, 68, 134, 74, "3. Check access", "Privacy & blocks", tone="new")

    # Outputs
    f.rect(794, 50, 162, 54, "tint-ok", rx=6)
    f.text(875, 72, "Adaptive playback", "okt", 13.5, 650, "middle")
    f.text(875, 91, "Omar: 720p -> 240p", "muted", 11.5, anchor="middle")

    f.rect(794, 120, 162, 54, "tint-hl", rx=6)
    f.text(875, 142, "Blocked / Private", "hlt", 13.5, 650, "middle")
    f.text(875, 161, "Takedown stops play", "muted", 11.5, anchor="middle")

    # Connectors
    f.line(176, 105, 212, 105, "ln")
    f.line(372, 105, 408, 105, "ln-ok")
    f.line(584, 105, 620, 105, "ln-ok")
    f.path("M756,92 L775,92 L775,77 L792,77", "ln-ok")
    f.path("M756,118 L775,118 L775,147 L792,147", "ln-hl")

    # Bottom policy strip
    f.rect(24, 194, 932, 34, "panel", rx=6)
    f.text(490, 215, "Key separation: uploading and preparing video copies run independently of privacy rules and takedowns.", "muted", 12.5, anchor="middle")
    f.save()


# ---------------------------------------------------------------------------
# 01: Problem-level sizing pipelines
# ---------------------------------------------------------------------------
def fig01_problem_sizing():
    f = Fig(
        "01-problem-sizing.svg",
        1020,
        330,
        "Problem-level sizing ceilings",
        "Three independent sizing calculations: 1 billion watch hours per day yield 208 Tbit/s peak delivery and 1.125 EB/day; 500 footage hours per minute yield 4.32M daily uploads and 9.7 PB/day of new media (3.5 EB/yr); encoding 30,000 footage hours per hour requires 123,000 average cores and 369,000 cores at 3x peak.",
    )
    f.text(24, 28, "Three physical ceilings derived directly from requirements", "", 15.5, 700)
    f.text(996, 28, "Decimal units (1 GB = 10⁹ B, 1 Tbit = 10¹² bits)", "muted", 12, anchor="end")

    rows = [
        (
            52,
            "DELIVERY BANDWIDTH",
            "ok",
            [
                ("1B watch hr/day", "÷ 24 hr"),
                ("41.7M avg streams", "× 2× peak"),
                ("83.3M peak streams", "× 2.5 Mbit/s"),
            ],
            "208 Tbit/s peak",
            "1.125 EB/day · 231K starts/s",
        ),
        (
            144,
            "UPLOAD & STORAGE",
            "new",
            [
                ("500 footage hr/min", "× 1,440 min/day"),
                ("720K hr/day (4.32M)", "50/s avg · 150/s peak"),
                ("2.25 GB/video", "1.5 orig + 0.75 copies"),
            ],
            "9.7 PB/day",
            "3.5 EB/yr raw · 1.8 Tbit/s ingress",
        ),
        (
            236,
            "ENCODING COMPUTE",
            "hl",
            [
                ("500 footage hr/min", "× 60 min/hr"),
                ("30,000 hr/hr", "× 4.1 core-hr/hr"),
                ("123K avg cores", "3× peak = 369K cores"),
            ],
            "~176K fleet cores",
            "at 70% util (HD queues at peak)",
        ),
    ]

    for y, band, tone, steps, out_main, out_sub in rows:
        f.rect(20, y, 980, 78, "panel", rx=8)
        f.text(34, y + 20, band, "band", 11)
        xs = [34, 260, 486]
        bw = 196
        for i, (t1, t2) in enumerate(steps):
            f.rect(xs[i], y + 28, bw, 40, "box", rx=5)
            f.text(xs[i] + bw / 2, y + 45, t1, "", 12.5, 650, "middle")
            f.text(xs[i] + bw / 2, y + 61, t2, "muted", 11.5, anchor="middle")
            if i < 2:
                f.line(xs[i] + bw + 2, y + 48, xs[i + 1] - 3, y + 48, "ln-grey")
        f.line(xs[2] + bw + 2, y + 48, 720, y + 48, f"ln-{tone}")
        f.rect(724, y + 22, 262, 48, f"tint-{tone}", rx=6)
        tcls = {"ok": "okt", "new": "newt", "hl": "hlt"}[tone]
        f.text(855, y + 43, out_main, tcls, 14, 700, "middle")
        f.text(855, y + 60, out_sub, "muted", 11.5, anchor="middle")

    f.save()


# ---------------------------------------------------------------------------
# 02: Minimal 6-component baseline
# ---------------------------------------------------------------------------
def fig02_baseline():
    f = Fig(
        "02-baseline.svg",
        980,
        384,
        "Minimal six-component baseline architecture",
        "Six components separate control metadata from media bytes: Client apps call the Video API backed by a Metadata DB for small JSON requests, while uploads, transcode workers, and CDN edge playback transfer large video bytes directly through Object Storage.",
    )
    f.text(24, 28, "Six-component baseline: control plane vs. media data plane", "", 15.5, 700)
    f.text(956, 28, "No media bytes pass through the Video API", "muted", 12, anchor="end")

    # Control plane band
    f.rect(20, 46, 940, 128, "panel", rx=10)
    f.text(36, 66, "CONTROL PLANE  (small JSON metadata & URLs)", "band", 11)

    # Data plane band
    f.rect(20, 212, 940, 154, "panel", rx=10)
    f.text(36, 232, "DATA PLANE  (multi-GB originals, renditions & 6 s segments)", "band", 11)

    # Actors & components
    f.node(40, 86, 158, 66, "Maya's app", "Uploads surf.mov", accent="new")
    f.stack(288, 89, 186, 64, "Video API", "Upload & play metadata", accent="new", count_label="stateless")
    f.cylinder(574, 80, 178, 78, "Metadata DB", "videos, sources, packages", tone="new")

    f.node(40, 260, 158, 66, "Omar's player", "Requests playlists & bytes", accent="ok")
    f.stack(288, 262, 186, 64, "CDN Edge", "Caches playlists & bytes", accent="ok")
    f.cylinder(574, 252, 178, 82, "Object Storage", "originals, renditions, m3u8", tone="ok")
    f.stack(800, 262, 144, 64, "Workers", "Transcode & package", accent="ok")

    # (1) Maya -> Video API
    f.line(198, 119, 286, 119, "ln-new")
    f.text(242, 110, "metadata", "newt", 11.5, 600, "middle")
    f.step(198, 90, 1)

    # Video API <-> Metadata DB
    f.line(482, 119, 572, 119, "ln-grey")
    f.text(527, 110, "read / write", "muted", 11.5, anchor="middle")

    # (2) Maya -> Object Storage (direct upload)
    f.path("M119,152 V193 H663 V250", "ln-new")
    f.text(448, 186, "direct upload to Object Storage (presigned URL)", "newt", 11.5, 600, "middle")
    f.step(119, 193, 2)

    # (3) Object Storage -> Workers (read), Workers -> Object Storage (write), Workers -> Metadata DB (publish)
    f.line(754, 282, 798, 282, "ln-grey")
    f.line(798, 304, 754, 304, "ln-ok")
    f.text(776, 273, "read", "muted", 11, anchor="middle")
    f.text(776, 320, "write", "okt", 11, 600, "middle")
    f.path("M872,255 V119 H754", "ln-ok")
    f.text(862, 110, "publish package", "okt", 11.5, 600, "end")
    f.step(872, 193, 3)

    # (4) Omar -> Video API (play lookup)
    f.path("M198,274 L234,274 L234,140 L286,140", "ln-grey")
    f.text(224, 256, "play?", "muted", 11.5, 600, "end")
    f.step(234, 158, 4)

    # (5) Omar <-> CDN Edge <-> Object Storage
    f.line(286, 296, 200, 296, "ln-ok")
    f.text(242, 316, "segments", "okt", 11.5, 600, "middle")
    f.step(242, 296, 5)
    f.line(482, 294, 572, 294, "ln-grey")
    f.text(527, 285, "cache miss", "muted", 11.5, anchor="middle")

    f.save()


# ---------------------------------------------------------------------------
# 03: Resumable multipart upload sequence
# ---------------------------------------------------------------------------
def fig03_upload():
    f = Fig(
        "03-upload.svg",
        1040,
        782,
        "Resumable multipart upload sequence for surf.mov",
        "Maya's app sends metadata only to POST /v1/videos. The upload API saves surf-video and vireo-upload-1, starts S3 multipart s3-upload-1, signs 15 presigned UploadPart URLs locally, and completes the upload after the app PUTs all 15 parts directly to S3, committing source-1 and the encoding job atomically.",
    )
    APP, API, DB, S3 = 132, 412, 682, 926
    actors = [
        (APP, "Maya's app", "has surf.mov (1.5 GB)", "new"),
        (API, "Upload API", "JSON metadata only", "new"),
        (DB, "Metadata DB", "videos, uploads, sources, jobs", "default"),
        (S3, "Object Storage (S3)", "receives file bytes", "ok"),
    ]

    groups = [
        (92, 192, "CREATE UPLOAD  (metadata only)", "panel"),
        (294, 98, "SIGN PART URLS", "panel"),
        (402, 104, "UPLOAD FILE BYTES DIRECTLY", "tint-ok"),
        (516, 232, "VERIFY & COMPLETE", "panel"),
    ]
    for y, h, name, cls in groups:
        f.rect(14, y, 1012, h, cls, rx=8)

    for x, name, sub, tone in actors:
        if x in (DB, S3):
            f.cylinder(x - 96, 12, 192, 68, name, sub, tone=tone)
        else:
            f.node(x - 96, 16, 192, 58, name, sub, accent=tone)
        f.path(f"M{x},80 V746", "ln-dash", False)

    for y, h, name, cls in groups:
        w_tag = round(len(name) * 7.8 + 26)
        f.rect(22, y + 6, w_tag, 20, "box", rx=4)
        f.text(32, y + 20, name, "band", 10.5)

    def msg(a, b, y, label, cls="ln-grey", tcls="", step=None, mono=False, weight=None, sub=None):
        d = 4 if b > a else -4
        f.path(f"M{a + d},{y} H{b - d}", cls)
        if abs(b - a) > 400:
            mid = (APP + API) / 2 if (a == APP or b == APP) else (DB + S3) / 2
        else:
            mid = (a + b) / 2
        (f.mono if mono else f.text)(mid, y - 7, label, tcls, 11.5, weight, "middle")
        if sub:
            f.text(mid, y + 14, sub, "muted", 11, anchor="middle")
        if step is not None:
            sx = a - 16 if b > a else a + 16
            f.step(sx, y, step)

    msg(APP, API, 140, "POST /v1/videos {request_id, title, size}", "ln", step=1, mono=True)
    msg(API, DB, 168, "save surf-video, vireo-upload-1", "ln-new", "newt", step=2)
    msg(API, S3, 196, "CreateMultipartUpload", "ln-grey", mono=True)
    msg(S3, API, 222, "uploadId = s3-upload-1", "ln-grey", "muted")
    msg(API, DB, 248, "save s3-upload-1")
    msg(API, APP, 272, "201 {surf-video, vireo-upload-1, part_size: 100 MB}", "ln-grey", "muted")

    msg(APP, API, 342, "POST /v1/uploads/vireo-upload-1/parts", "ln", step=3, mono=True)
    msg(API, APP, 376, "15 presigned UploadPart URLs (15 min TTL)", "ln-ok", "okt", step=4, weight=600)
    f.text(API + 32, 362, "API signs locally (no S3 RPC)", "muted", 11.5)

    msg(APP, S3, 452, "PUT 15 parts × 100 MB (parallel, resumable)", "ln-ok", "okt", step=5, weight=600)
    f.text((DB + S3) / 2, 444, "only media transfer", "okt", 11.5, 600, "middle")
    msg(S3, APP, 486, "ETag per part", "ln-grey", "muted")

    msg(APP, API, 562, "POST /v1/uploads/vireo-upload-1/complete", "ln", step=6, mono=True, sub="part numbers + ETags")
    msg(API, DB, 598, "mark vireo-upload-1 completing", "ln-new", "newt", step=7)
    msg(API, S3, 626, "ListParts -> check ETags & size", "ln-grey")
    msg(API, S3, 654, "CompleteMultipartUpload -> object-version-1", "ln-grey")
    msg(API, DB, 690, "1 SQL tx: complete + source-1 + job + outbox", "ln-ok", "okt", step=8, weight=600)
    msg(API, APP, 728, "202 {state: processing}", "ln-ok", "okt", step=9, weight=600)

    f.text(520, 768, "vireo-upload-1 lives in Metadata DB; s3-upload-1 lives in S3 and is embedded inside each presigned part URL.", "muted", 12, anchor="middle")
    f.save()


# ---------------------------------------------------------------------------
# 04: Single PUT vs Multipart parts vs Upload segments
# ---------------------------------------------------------------------------
def fig04_multipart_and_segments():
    f = Fig(
        "04-multipart-and-segments.svg",
        980,
        368,
        "Single PUT, multipart upload parts, and keyframe-cut upload segments",
        "A single PUT and a byte-cut multipart upload both assemble one object on completion; raw multipart parts can split frames and miss container metadata. Keyframe-cut upload segments carry their own metadata so workers can decode and encode early.",
    )
    f.text(390, 24, "WHILE UPLOADING", "band", 11, anchor="middle")
    f.text(808, 24, "WHEN UPLOAD FINISHES", "band", 11, anchor="middle")

    rows = [
        (36, 92, "Single PUT", "one HTTP request"),
        (138, 108, "Multipart upload", "cut by byte size"),
        (256, 102, "Upload segments", "cut before keyframes"),
    ]
    for y, h, name, sub in rows:
        f.rect(18, y, 944, h, "panel", rx=8)
        f.text(34, y + 40, name, "", 14, 650)
        f.text(34, y + 58, sub, "muted", 12)

    # Row 1: Single PUT
    f.rect(206, 54, 368, 36, "cell", rx=5)
    f.text(390, 77, "surf.mov bytes streaming...", "", 13, 600, "middle")
    f.text(390, 112, "no readable object until transfer completes", "muted", 12, anchor="middle")
    f.line(582, 72, 666, 72, "ln-grey")
    f.text(624, 63, "PUT ends", "muted", 11.5, anchor="middle")
    f.rect(670, 54, 274, 36, "tint-ok", rx=5)
    f.text(807, 77, "1 object: surf.mov", "okt", 13, 600, "middle")

    # Row 2: Multipart
    f.mono(206, 156, "s3-upload-1 (15 × 100 MB parts)", "newt", 11.5, 600)
    for i in range(15):
        f.rect(206 + i * 24.5, 164, 22.5, 34, "cell-new" if i < 9 else "cell", rx=3)
        f.text(217.2 + i * 24.5, 185, str(i + 1), "" if i < 9 else "muted", 10.5, anchor="middle")
    f.text(390, 217, "GetObject blocked; GetPart reads bytes but parts may cut mid-frame", "hlt", 11.5, 600, "middle")
    f.text(390, 234, "(Vireo waits for CompleteMultipartUpload)", "muted", 11.5, anchor="middle")
    f.line(582, 181, 666, 181, "ln-new")
    f.text(624, 166, "Complete", "newt", 11, 600, "middle")
    f.text(624, 178, "Multipart", "newt", 11, 600, "middle")
    f.rect(670, 164, 274, 34, "tint-ok", rx=5)
    f.text(807, 186, "1 object: surf.mov", "okt", 13, 600, "middle")
    f.text(807, 218, "storage joins bytes into original", "muted", 11.5, anchor="middle")

    # Row 3: Upload segments
    for i in range(6):
        f.rect(206 + i * 62, 274, 56, 34, "cell-ok" if i < 4 else "cell", rx=4)
        f.text(234 + i * 62, 295, f"K·{i + 1}", "okt" if i < 4 else "muted", 12, 600, "middle")
    f.text(390, 329, "workers can decode 1–4 while 5–6 upload (e.g. Facebook SVE)", "okt", 11.5, 600, "middle")
    f.line(582, 291, 666, 291, "ln-ok")
    f.text(624, 282, "all arrive", "okt", 11.5, 600, "middle")
    f.rect(670, 274, 274, 34, "tint-ok", rx=5)
    f.text(807, 295, "encoded outputs joined", "okt", 13, 600, "middle")
    f.text(807, 329, "video tool joins segments (not raw byte concat)", "muted", 11.5, anchor="middle")

    f.save()


# ---------------------------------------------------------------------------
# 05: High-level parallel encoding flow (2 chunks, 2 renditions, 4 segments)
# ---------------------------------------------------------------------------
def fig05_encoding_flow():
    f = Fig(
        "05-encoding-flow.svg",
        980,
        545,
        "Parallel chunk encoding, segment alignment, assembly, and quality switch",
        "Original video splits logically into chunks A and B. Workers A and B encode both high and low renditions in parallel with keyframes at every segment start. Assembly joins the halves into one file per rendition, letting the player switch from high segment 2 to low segment 3.",
    )
    L, XA, XB, W = 136, 158, 566, 390

    def seg(x, y, w, label, cls):
        f.rect(x, y, w, 38, cls, rx=4)
        f.rect(x + 5, y + 6, 22, 26, "tint-ok", rx=3)
        f.text(x + 16, y + 23, "K", "okt", 11.5, 700, "middle")
        f.text(x + w / 2 + 12, y + 24, label, "", 13.5, 600, "middle")

    f.text(L, 48, "Original", "", 13.5, 650, "end")
    f.rect(XA, 24, W + 9, 36, "cell-new", rx=0)
    f.rect(XB - 9, 24, W + 9, 36, "cell-hl", rx=0)
    f.text(XA + W / 2, 47, "chunk A (first half)", "newt", 13.5, 600, "middle")
    f.text(XB + W / 2, 47, "chunk B (second half)", "hlt", 13.5, 600, "middle")
    f.step(XA, 22, 1)

    f.text(L, 118, "Workers", "", 13.5, 650, "end")
    for x, n, tone in ((XA, "A", "new"), (XB, "B", "hl")):
        f.line(x + W / 2, 62, x + W / 2, 90, "ln")
        f.node(x + 95, 92, W - 190, 42, f"Worker {n}", accent=tone)
        f.line(x + W / 2, 136, x + W / 2, 164, "ln")
    f.step(XA + 95, 92, 2)

    for r, name in enumerate(("High", "Low")):
        y = 166 + r * 46
        f.text(L, y + 24, name, "", 13.5, 650, "end")
        for x, first, cls in ((XA, 1, "cell-new"), (XB, 3, "cell-hl")):
            for j in range(2):
                seg(x + j * 196, y, 192, f"seg {first + j}", cls)
    f.step(XA, 165, 3)

    for x in (XA, XB):
        f.path(f"M{x + W / 2},252 V272 H557 V292", "ln", x == XB)
    f.text(L, 317, "Assemble", "", 13.5, 650, "end")
    f.node(442, 294, 230, 38, "Join into 1 file per rendition", cls="box-ink")
    f.step(442, 294, 4)
    f.line(557, 334, 557, 358, "ln")

    sw = 199.5
    for r, name in enumerate(("High file", "Low file")):
        y = 360 + r * 46
        f.text(L, y + 24, name, "", 13.5, 650, "end")
        for i in range(4):
            used = (r == 0) == (i < 2)
            seg(XA + i * sw, y, sw - 4, f"seg {i + 1}", "box-ok" if used else "cell")
    f.line(557, 446, 557, 468, "ln")

    f.text(L, 495, "Player", "", 13.5, 650, "end")
    for i, lab in enumerate(("high 1", "high 2", "low 3", "low 4")):
        seg(XA + i * sw, 470, sw - 4, lab, "tint-ok")
    f.step(XA, 470, 5)
    f.path(f"M{XA + 2 * sw - 2},470 V518", "ln-hl", False)
    f.text(XA + 2 * sw - 2, 533, "seamless switch at K", "hlt", 12, 700, "middle")

    # Compact key
    f.rect(158, 520, 18, 14, "cell-new", rx=3)
    f.text(182, 532, "chunk A", "muted", 11.5)
    f.rect(254, 520, 18, 14, "cell-hl", rx=3)
    f.text(278, 532, "chunk B", "muted", 11.5)
    f.rect(680, 520, 18, 14, "tint-ok", rx=3)
    f.text(689, 531, "K", "okt", 10.5, 700, "middle")
    f.text(704, 532, "keyframe at segment start", "muted", 11.5)
    f.save()


# ---------------------------------------------------------------------------
# 06: Keyframes and GOP alignment (Case A vs Case B at 4:00 switch)
# ---------------------------------------------------------------------------
def fig06_keyframes():
    f = Fig(
        "06-keyframes.svg",
        1040,
        676,
        "Keyframe alignment at segment boundary: Case A vs Case B",
        "Workers place keyframes during encoding. At playback 4:00, Omar's player switches from 1080p segment 39 to 240p segment 40. In Case A, 240p segment 40 starts with keyframe K1 and decodes immediately. In Case B, the first keyframe is K37 at 4:01.2, leaving frames 1 to 36 undecodable because they depend on undownloaded 240p frame 180.",
    )
    W39, W40, BX = 50, 62, 384
    x39 = lambda i: 154 + i * 54
    x40 = lambda i: 400 + i * 67
    END = x40(8) + W40

    def cells(y, labels, cls, xf, w):
        for i, lab in enumerate(labels):
            c = cls[i] if isinstance(cls, list) else cls
            if lab == "...":
                f.text(xf(i) + w / 2, y + 23, "...", "muted", 15, 600, "middle")
                continue
            f.rect(xf(i), y, w, 36, c, rx=4)
            f.text(xf(i) + w / 2, y + 23, lab, "", 13, 700 if lab[0] == "K" else None, "middle")

    def needs(y, a, b, cls="ln-grey"):
        f.path(f"M{a},{y - 2} C{a},{y - 22} {b},{y - 22} {b},{y - 3}", cls)

    def gop(x, w, y, label, cls="cell-new"):
        f.rect(x, y, w, 22, cls, rx=4)
        f.text(x + w / 2 + (32 if "24 +" in label else 0), y + 15, label, "", 11.5, 600, "middle")

    # Stage strip
    stages = [
        ("Upload", "Maya's app · surf.mov", "box"),
        ("Encode", "workers set keyframes", "box-new"),
        ("Publish", "playlists & files", "box"),
        ("Play", "Omar switches at 4:00", "box-ok"),
    ]
    for i, (name, sub, cls) in enumerate(stages):
        x = 20 + i * 256
        f.node(x, 14, 232, 54, name, sub, cls=cls)
        if i < 3:
            f.line(x + 234, 41, x + 254, 41, "ln-grey")
    f.step(276, 16, 1)
    f.step(788, 16, 2)
    f.path("M904,70 V94 H520 V112", "ln")
    f.text(720, 88, "Playback cases A and B", "", 12, 650, "middle")

    # Case A and Case B panels
    for p, (top, h, title, sub_title, tone) in enumerate([
        (116, 218, "Case A", "K at 4:00", "okt"),
        (346, 290, "Case B", "K at 4:01.2", "hlt"),
    ]):
        f.rect(20, top, 1000, h, "panel", rx=10)
        f.text(36, top + 28, title, tone, 17, 700)
        f.text(36, top + 46, sub_title, "muted", 11.5)
        f.text(262, top + 34, "segment 39", "muted", 12, 600, "middle")
        f.text((x40(0) + END) / 2, top + 34, "segment 40", "muted", 12, 600, "middle")
        r1 = top + 50
        r2 = top + (120 if p == 0 else 152)
        g = r2 + (50 if p == 0 else 88)
        f.path(f"M{BX},{top + 26} V{g + 26}", "ln-dash", False)
        f.text(BX, top + 20, "4:00", "newt", 12.5, 700, "middle")
        f.text(140, r1 + 23, "1080p", "", 13.5, 650, "end")
        f.text(140, r2 + 23, "240p", "", 13.5, 650, "end")
        f.text(140, g + 15, "240p GOPs", "muted", 11.5, 600, "end")

        cells(r1, ["K121", "...", "179", "180"], "cell-ok", x39, W39)
        f.rect(x40(0), r1, END - x40(0), 36, "cell", rx=4)
        f.text((x40(0) + END) / 2, r1 + 23, "not downloaded", "muted", 12, anchor="middle")

        if p == 0:
            cells(r2, ["K121", "...", "179", "180"], "cell", x39, W39)
            cells(r2, ["K1", "2", "3", "...", "36", "37", "38", "39", "..."], "cell-ok", x40, W40)
            for i in (1, 2, 5, 6, 7):
                needs(r2, x40(i) + 22, x40(i - 1) + 42)
            gop(x39(0), BX - 4 - x39(0), g, "60 frames")
            gop(BX + 4, END - BX - 4, g, "60 frames")
            f.step(x39(3) + W39 + 14, r1 + 18, 3)
            f.step(x40(0) + 6, r2 - 6, 4)
        else:
            cells(r2, ["K157", "...", "179", "180"], "cell", x39, W39)
            cells(r2, ["1", "2", "3", "...", "36", "K37", "38", "39", "..."], ["cell-hl"] * 5 + ["cell-ok"] * 4, x40, W40)
            needs(r2, x40(0) + 18, x39(3) + 32, "ln-hl")
            for i in (1, 2, 6, 7):
                needs(r2, x40(i) + 22, x40(i - 1) + 42)
            ax, ay, bx, by = x40(0) + 36, r2 - 2, x39(3) + 26, r1 + 38
            f.path(f"M{ax},{ay} L{bx},{by}", "ln-dash", False)
            mx, my = round((ax + bx) / 2, 1), round((ay + by) / 2, 1)
            f.path(f"M{mx - 7},{my - 7} l14,14 M{mx + 7},{my - 7} l-14,14", "ln-hl", False)

            kx = x40(5) - 2.5
            f.path(f"M{kx},{r2 - 14} V{g + 26}", "ln-new", False)
            f.text(kx, r2 - 20, "4:01.2", "newt", 12.5, 700, "middle")

            yb = r2 + 44
            f.path(f"M{x40(0)},{yb} v8 H{x40(4) + W40} v-8", "ln-hl", False)
            f.text((x40(0) + x40(4) + W40) / 2, yb + 24, "1.2 s × 30 = 36 unplayable frames", "hlt", 12, 700, "middle")
            f.path(f"M{x39(0)},{yb} v8 H{x39(3) + W39} v-8", "ln-grey", False)
            f.text((x39(0) + x39(3) + W39) / 2, yb + 24, "24 frames", "muted", 12, 600, "middle")

            gop(x39(0), kx - 4 - x39(0), g, "24 + 36 = 60 frames (split across boundary)", "cell-hl")
            f.path(f"M{BX},{g - 4} V{g + 26}", "ln-dash", False)
            gop(kx + 4, END - kx - 4, g, "60 frames")

            f.step(round(kx + 38, 1), r2 - 24, 5)
            f.step(x39(3) + 12, r2 - 26, 6)
            f.step(mx + 26, my - 10, 7)
            f.step(x40(2) + 30, r2 - 26, 8)

    ky = 656
    for x, cls, lab in ((26, "cell-ok", "decodable"), (152, "cell-hl", "undecodable"), (292, "cell", "not downloaded"), (452, "cell-new", "closed GOP")):
        f.rect(x, ky - 13, 22, 16, cls, rx=3)
        f.text(x + 28, ky, lab, "muted", 12)
    f.text(588, ky, "K = IDR keyframe", "muted", 12, 600)
    f.path(f"M766,{ky - 4} H736", "ln-grey")
    f.text(774, ky, "depends on earlier frame", "muted", 12)
    f.save()


# ---------------------------------------------------------------------------
# 07: Splitting into 30-second chunks & single-decode multi-output encoding
# ---------------------------------------------------------------------------
def fig07_chunks():
    f = Fig(
        "07-chunks.svg",
        1040,
        595,
        "Chunk 7 encoding from 3:30 to 4:00 and assembly into one rendition file",
        "The original surf-video is split logically into 20 chunks of 30 seconds. Worker for chunk 7 seeks back to keyframe 3:27.4, discards pre-roll frames, decodes once into 480p, 360p, and 240p with 2-second keyframes (15 GOPs, 5 segments 35-39), and assembly joins all 20 chunks into 100 segments.",
    )
    LX, X0, X1 = 136, 158, 1010
    f.mono(1010, 17, "originals/surf-video/vireo-upload-1 (object-version-1)", "muted", 11.5, anchor="end")
    f.text(LX, 44, "Stored original", "", 13.5, 650, "end")
    f.text(LX, 60, "20 × 30 s chunks", "muted", 11.5, anchor="end")
    cw = (X1 - X0) / 20
    for i in range(20):
        f.rect(round(X0 + i * cw, 1), 26, round(cw, 1), 36, "cell-new" if i == 7 else "cell", rx=0)
        f.text(round(X0 + (i + 0.5) * cw, 1), 49, str(i), "newt" if i == 7 else "", 12, 700 if i == 7 else None, "middle")
    c7, c8 = round(X0 + 7 * cw, 1), round(X0 + 8 * cw, 1)
    for x, lab, cls in ((X0, "0:00", "muted"), (c7, "3:30", "newt"), (c8, "4:00", "newt"), (X1, "10:00", "muted")):
        f.text(x, 78, lab, cls, 12, 650 if cls == "newt" else None, "middle")
    f.step(X0 - 4, 24, 1)

    GX, GW = 250, 520
    sx = lambda sec: round(GX + (sec - 210) / 30 * GW, 1)
    f.path(f"M{c7},82 L{sx(210)},126", "ln-dash", False)
    f.path(f"M{c8},82 L{sx(240)},126", "ln-dash", False)

    f.text(LX, 152, "Source read", "", 13.5, 650, "end")
    f.rect(sx(207.4), 128, round(sx(210) - sx(207.4), 1), 38, "cell-hl", rx=0)
    f.rect(sx(210), 128, GW, 38, "cell-new", rx=0)
    f.text(round((sx(210) + sx(240)) / 2, 1), 152, "Decoded pictures kept for chunk 7  [3:30, 4:00)", "newt", 13, 650, "middle")
    f.text(sx(207.4), 120, "K 3:27.4", "hlt", 11.5, 650, "middle")
    f.step(round((sx(207.4) + sx(210)) / 2, 1), 147, 2)
    f.step(sx(210) + 22, 147, 3)

    f.node(794, 108, 216, 68, "SD first-pass task", "source-1 · chunk 7", sub2="480p · 360p · 240p", accent="new")

    for k in range(6):
        sec = 210 + 6 * k
        f.text(sx(sec), 194, f"{sec // 60}:{sec % 60:02d}", "muted", 11.5, 600, "middle")
        f.path(f"M{sx(sec)},200 V394", "ln-dash" if k in (0, 5) else "axis", False)

    f.text(LX, 228, "Keyframes", "", 13.5, 650, "end")
    for i in range(15):
        x = sx(210 + 2 * i)
        f.rect(x + 1.5, 206, GW / 15 - 3, 34, "cell-new", rx=3)
        f.rect(x + 1.5, 206, 14, 34, "tint-ok", rx=2)
        f.text(x + 8.5, 227, "K", "okt", 10.5, 700, "middle")
    f.step(sx(240) + 6, 206, 4)
    f.text(sx(240) + 24, 220, "K every 2 s (60 frames)", "", 12.5, 600)
    f.text(sx(240) + 24, 238, "900 / 60 = 15 closed GOPs", "muted", 12)

    for i in range(5):
        xa, xb = sx(210 + 6 * i) + 3, sx(216 + 6 * i) - 3
        f.path(f"M{xa},246 v6 H{xb} v-6", "ln-grey", False)
        f.text((xa + xb) / 2, 265, "3 GOPs", "muted", 11, 600, "middle")

    f.text(LX, 326, "Worker outputs", "", 13.5, 650, "end")
    f.text(LX, 342, "5 segments each", "muted", 11.5, anchor="end")
    for r, name in enumerate(["480p", "360p", "240p"]):
        y = 276 + r * 40
        f.text(GX - 12, y + 23, name, "", 12.5, 650, "end")
        for i in range(5):
            f.rect(sx(210 + 6 * i) + 2, y, GW / 5 - 4, 34, "cell-ok", rx=4)
            f.text(sx(213 + 6 * i), y + 22, f"seg {35 + i}", "okt", 12, 600, "middle")
    f.step(sx(240) + 6, 278, 5)
    f.text(sx(240) + 24, 312, "1 decode -> 3 encoders", "okt", 12.5, 650)
    f.text(sx(240) + 24, 332, "SD pass: 3 × 5 = 15 segs", "muted", 12)
    f.text(sx(240) + 24, 350, "HD pass: 2 × 5 = 10 segs", "muted", 12)

    f.line(sx(225), 398, sx(225), 426, "ln")
    f.node(sx(225) - 120, 428, 240, 40, "Assembly (all 20 chunks)", cls="box-ink")
    f.step(sx(225) + 120, 428, 6)
    f.line(sx(225), 470, sx(225), 494, "ln")

    f.text(LX, 514, "One fMP4 file", "", 13.5, 650, "end")
    f.text(LX, 530, "per rendition", "muted", 11.5, anchor="end")
    sw = (X1 - X0) / 100
    for i in range(20):
        f.rect(round(X0 + i * 5 * sw, 1), 496, round(5 * sw, 1), 38, "cell", rx=0)
    f.rect(round(X0 + 35 * sw, 1), 496, round(5 * sw, 1), 38, "cell-ok", rx=0)
    for i in range(1, 100):
        if i % 5:
            f.path(f"M{round(X0 + i * sw, 1)},496 v38", "axis", False)
    for i, lab in ((0, "0"), (35, "35"), (40, "40"), (99, "99")):
        f.text(round(X0 + (i + (0.5 if i in (0, 99) else 0)) * sw, 1), 550, lab, "okt" if i in (35, 40) else "muted", 11.5, 650, "middle")

    # Compact legend
    for x, cls, lab in ((158, "cell-hl", "pre-roll decoded & discarded"), (366, "cell-new", "chunk 7 window"), (504, "cell-ok", "chunk 7 segments (35–39)"), (694, "cell", "other chunks/segments")):
        f.rect(x, 566, 20, 14, cls, rx=3)
        f.text(x + 26, 578, lab, "muted", 11.5)
    f.save()


# ---------------------------------------------------------------------------
# 08: How assembly feeds packaging (DB rows -> S3 playlists & renditions)
# ---------------------------------------------------------------------------
def fig08_assembly_package_layout():
    f = Fig(
        "08-assembly-package-layout.svg",
        1080,
        500,
        "How assembly output feeds HLS packaging and database rows",
        "Video, Package, and Media rows in sharded SQL point to sibling prefixes under media/surf-video/source-1/ in object storage. Assembly writes 720p fMP4 and its JSON segment index; packaging reads the JSON index to write main.m3u8 and 720p.m3u8 with byte-range links.",
    )
    f.text(24, 28, "Assembly-to-packaging handoff for surf-video (720p shown)", "", 15.5, 700)

    # Left panel: Metadata DB
    f.rect(20, 44, 434, 412, "panel", rx=10)
    f.step(42, 66, 1)
    f.text(60, 71, "Metadata DB · sharded SQL", "", 14.5, 650)

    f.sql_record(40, 108, "Video", (("video_id", 156), ("package_id", 236)), ("surf-video", "hd-package"), (1,), "cell-ok")
    f.sql_record(40, 208, "Package", (("package_id", 116), ("playlist_key", 152), ("media_keys", 124)), ("hd-package", "hd-pkg/main.m3u8", "720p MP4 + ..."), (0, 2), "cell-new")
    f.sql_record(40, 314, "Media (720p)", (("media_key", 196), ("index_key", 196)), ("renditions/720p-<id>.mp4", "renditions/720p-<id>.json"), (0,), "cell-ok", val_size=11)

    # DB internal arrows
    f.path("M310,162 V179 H30 V248 H38", "ln-grey")
    f.text(176, 175, "same package_id", "muted", 11, anchor="middle")
    f.path("M370,262 V282 H30 V354 H38", "ln-grey")
    f.text(196, 278, "same media_key", "muted", 11, anchor="middle")
    f.text(40, 404, "Keys shown relative to prefix at right.", "muted", 11.5)
    f.text(40, 422, "Package IDs shortened for readability.", "muted", 11.5)

    # Right panel: Object Storage
    f.rect(476, 44, 584, 412, "panel", rx=10)
    f.text(496, 71, "Object Storage · S3", "", 14.5, 650)
    f.mono(664, 71, "media/surf-video/source-1/", "muted", 12)

    # Packaging prefix
    f.rect(494, 88, 548, 168, "tint-new", rx=8)
    f.step(516, 110, 2)
    f.mono(534, 115, "hd-package-<unique-id>/", "newt", 12.5, 650)
    f.text(1026, 115, "Packaging output", "muted", 11.5, anchor="end")

    f.rect(512, 134, 186, 66, "box", rx=6)
    f.mono(524, 158, "main.m3u8", "", 13, 650)
    f.text(524, 178, "HLS master playlist", "muted", 11.5)

    f.rect(748, 134, 278, 108, "box", rx=6)
    f.mono(760, 156, "720p.m3u8", "", 13, 650)
    f.text(760, 174, "HLS media playlist (seg 40)", "muted", 11)
    f.mono(760, 194, "#EXTINF:6.000,", "", 11.5)
    f.mono(760, 211, "#EXT-X-BYTERANGE:1902000@74310000", "newt", 11, 600)
    f.mono(760, 228, "../renditions/720p-<id>.mp4", "", 11)

    f.line(698, 167, 746, 167, "ln-new")
    f.text(722, 158, "link", "newt", 11, 600, "middle")

    # Renditions prefix
    f.rect(494, 294, 548, 146, "tint-ok", rx=8)
    f.step(516, 316, 3)
    f.mono(534, 321, "renditions/", "okt", 12.5, 650)
    f.text(1026, 321, "Assembly output", "muted", 11.5, anchor="end")

    f.rect(512, 338, 244, 86, "box", rx=6)
    f.mono(524, 360, "720p-<unique-id>.mp4", "", 12.5, 650)
    f.text(524, 380, "Setup data + 100 fMP4 segs", "muted", 11.5)
    f.mono(524, 404, "74,310,000..76,211,999", "okt", 11.5, 600)

    f.rect(778, 338, 248, 86, "box", rx=6)
    f.mono(790, 360, "720p-<unique-id>.json", "", 12.5, 650)
    f.text(790, 380, "Internal index (all 100 segs)", "muted", 11.5)
    f.mono(790, 404, "seg 40: 4:00, 6s, 1.902M@74.31M", "hlt", 10.8, 600)

    # Cross-prefix arrows
    f.path("M776,242 V276 H634 V336", "ln-new")
    f.text(705, 270, "MP4 URI + byte range", "newt", 11, 600, "middle")
    f.path("M902,338 V244", "ln-dash-hl")
    f.text(912, 278, "packaging reads index", "hlt", 11, 600)

    # DB -> S3 reference arrows
    f.path("M274,208 V192 H464 V167 H510", "ln-grey")
    f.path("M142,368 V388 H464 V381 H510", "ln-grey")
    f.path("M334,368 V448 H902 V426", "ln-grey")

    # Legend strip
    f.line(24, 478, 52, 478, "ln-grey")
    f.text(58, 482, "DB object-key reference", "muted", 11.5)
    f.line(232, 478, 260, 478, "ln-new")
    f.text(266, 482, "HLS playlist link (player path)", "newt", 11.5)
    f.line(482, 478, 510, 478, "ln-dash-hl")
    f.text(516, 482, "Internal packaging input (never served to players)", "hlt", 11.5)
    f.save()


# ---------------------------------------------------------------------------
# 09: Authoritative Metadata SQL schema & key design
# ---------------------------------------------------------------------------
def fig09_metadata_schema():
    f = Fig(
        "09-metadata-schema.svg",
        1060,
        476,
        "Authoritative metadata database schema and object storage pointers",
        "Sharded relational SQL partitioned by hash(video_id) stores Video, Package, Media, and Source rows for surf-video on one shard so upload completion and package publishing commit locally, referencing immutable S3 objects by key and version.",
    )
    f.step(34, 28, 1)
    f.text(52, 33, "Metadata DB · sharded relational SQL (PostgreSQL / MySQL)", "", 15, 700)
    f.text(52, 51, "Partition key: hash(video_id) keeps all rows for surf-video on one shard", "muted", 12)

    f.step(778, 28, 2)
    f.text(796, 33, "Object Storage · S3", "", 15, 700)
    f.mono(796, 51, "media/surf-video/source-1/", "muted", 11.5)

    TX = 36
    f.sql_record(
        TX,
        82,
        "Video  (PK: video_id)",
        (("video_id", 124), ("source_id", 104), ("package_id", 136), ("pkg_seq", 92), ("sd_package_id", 160)),
        ("surf-video", "source-1", "hd-package", "2", "sd-package"),
        (2,),
        "cell-ok",
    )
    f.sql_record(
        TX,
        184,
        "Package  (PK: package_id)",
        (("package_id", 118), ("source_id", 102), ("seq", 54), ("playlist_key", 184), ("media_keys", 158)),
        ("hd-package", "source-1", "2", "hd-pkg/main.m3u8", "720p MP4 + ..."),
        (0, 4),
        "cell-new",
    )
    f.path(f"M{TX + 296},136 V154 H16 V222 H{TX - 2}", "ln-grey")
    f.text(192, 150, "current package_id", "muted", 11, anchor="middle")

    f.sql_record(
        TX,
        286,
        "Media  (PK: media_key)",
        (("media_key", 254), ("index_key", 258), ("state", 104)),
        ("renditions/720p-<id>.mp4", "renditions/720p-<id>.json", "live"),
        (0, 2),
        "cell-ok",
    )
    f.path(f"M{TX + 536},238 V256 H16 V324 H{TX - 2}", "ln-grey")
    f.text(320, 252, "references live Media rows", "muted", 11, anchor="middle")

    f.sql_record(
        TX,
        384,
        "Source  (PK: source_id)",
        (("source_id", 86), ("video_id", 96), ("num", 44), ("object_version", 132), ("object_key", 258)),
        ("source-1", "surf-video", "1", "object-version-1", "originals/surf-video/vireo-upload-1"),
        (3,),
        "cell-new",
        val_size=11,
    )

    # S3 object cards
    cards = [
        (182, "Published playlists", "hd-package-<id>/main.m3u8", "hd-package-<id>/720p.m3u8", "new"),
        (284, "Encoded rendition & index", "renditions/720p-<id>.mp4", "renditions/720p-<id>.json", "ok"),
        (382, "Uploaded original", "originals/surf-video/vireo-upload-1", "version: object-version-1", "ink"),
    ]
    for y, title, line1, line2, acc in cards:
        f.bar_rect(770, y, 272, 60, acc)
        f.text(784, y + 19, title, "", 13, 650)
        f.mono(784, y + 37, line1, "", 11)
        f.mono(784, y + 52, line2, "muted", 11)

    f.path("M402,184 V168 H726 V212 H768", "ln-new")
    f.text(574, 163, "playlist_key", "newt", 11, 600, "middle")
    f.path("M654,313 H768", "ln-ok")
    f.text(711, 305, "MP4 + JSON", "okt", 11, 600, "middle")
    f.path("M654,412 H768", "ln-grey")
    f.text(711, 404, "key + version", "muted", 11, anchor="middle")

    f.text(36, 464, "Upload, Job, Task, and Outbox rows for surf-video live on the same shard; Request rows shard by user_id.", "muted", 11.5)
    f.save()


# ---------------------------------------------------------------------------
# 10: Playback 5-step flow + client ABR loop
# ---------------------------------------------------------------------------
def fig10_playback():
    f = Fig(
        "10-playback.svg",
        980,
        196,
        "Five-step adaptive playback loop",
        "Omar's app calls Playback API for a CDN URL and token, fetches main.m3u8, 720p.m3u8, and byte-range segments from the CDN edge, then chooses the next segment quality locally based on download speed and playback buffer.",
    )
    # Edge bracket
    f.rect(206, 12, 566, 114, "panel", rx=10)
    f.text(489, 28, "CDN EDGE  (caches playlists & 2 MB media blocks)", "band", 11, anchor="middle")

    boxes = [
        (18, "Playback API", "package URL + token", "new"),
        (216, "main.m3u8", "lists renditions", "new"),
        (406, "720p.m3u8", "segment byte ranges", "new"),
        (596, "MP4 segment", "Range GET + play", "ok"),
        (792, "Next quality", "speed & buffer (ABR)", "ok"),
    ]
    for i, (x, title, sub, acc) in enumerate(boxes):
        f.node(x, 42, 166, 68, title, sub, accent=acc)
        f.step(x + 2, 42, i + 1)
        if i < 4:
            f.line(x + 168, 76, boxes[i + 1][0] - 3, 76, "ln-ok" if i >= 2 else "ln")

    f.path("M875,112 V154 H679 V114", "ln-ok")
    f.text(777, 174, "repeat every 6 s segment (switch quality at any segment boundary)", "okt", 12, 600, "middle")
    f.save()


# ---------------------------------------------------------------------------
# 11: Segment 40 mapped onto 2 MB edge cache blocks + bitrate ladder
# ---------------------------------------------------------------------------
def fig11_segment_cache_blocks():
    f = Fig(
        "11-segment-cache-blocks.svg",
        1000,
        408,
        "Mapping time-based segment 40 onto fixed 2 MB edge cache blocks",
        "720p playlist lists segment 40 (4:00 to 4:06) as 1,902,000 bytes starting at byte 74,310,000. The edge caches 720p-<unique-id>.mp4 in 2 MB blocks; segment 40 spans 1,690,000 bytes of block 37 and 212,000 bytes of block 38. All six renditions share identical 6-second boundaries.",
    )
    f.text(24, 26, "720p PLAYLIST ENTRY (SEGMENT 40 · 4:00 TO 4:06)", "band", 11)
    f.bar_rect(24, 36, 952, 62, "new")
    f.mono(42, 61, "#EXT-X-BYTERANGE:1902000@74310000", "newt", 13.5, 650)
    f.mono(42, 83, "../renditions/720p-<unique-id>.mp4", "muted", 12.5)
    f.text(958, 61, "Requested range: 74,310,000 .. 76,211,999", "", 13, 600, "end")
    f.text(958, 83, "1,902,000 bytes total", "muted", 12, anchor="end")

    f.line(500, 98, 500, 128, "ln-new")
    f.text(24, 146, "EDGE CACHE  (720p-<unique-id>.mp4 SLICED INTO FIXED 2 MB BLOCKS)", "band", 11)

    bw, x0 = 290, 65
    for i in range(3):
        b = 36 + i
        hit = b in (37, 38)
        f.rect(x0 + i * bw, 160, bw, 64, "cell-new" if hit else "cell", rx=0)
        f.text(x0 + (i + 0.5) * bw, 184, f"block {b}", "newt" if hit else "muted", 13.5, 650, "middle")
        if b == 37:
            f.text(x0 + (i + 0.5) * bw, 206, "1,690,000 B used", "okt", 11.5, 600, "middle")
        elif b == 38:
            f.text(x0 + (i + 0.5) * bw, 206, "212,000 B used", "okt", 11.5, 600, "middle")
    for i in range(4):
        f.text(x0 + i * bw, 244, f"{(36 + i) * 2} MB", "muted", 12, anchor="middle")

    px = lambda b: x0 + (b / 2e6 - 36) * bw
    sx1, sx2 = round(px(74_310_000), 1), round(px(76_212_000), 1)
    f.rect(sx1, 254, sx2 - sx1, 18, "tint-ok", rx=4)
    f.text((sx1 + sx2) / 2, 267, "segment 40 (1,902,000 B)", "okt", 11, 700, "middle")

    f.text(24, 304, "ALIGNED 6-SECOND SEGMENT 40 ACROSS ALL SIX TRACKS (AVERAGE SIZE)", "band", 11)
    tracks = [
        ("1080p", "5.0 Mbit/s", "3.75 MB", False),
        ("720p", "2.5 Mbit/s", "1.875 MB", True),
        ("480p", "1.2 Mbit/s", "900 KB", False),
        ("360p", "0.7 Mbit/s", "525 KB", False),
        ("240p", "0.3 Mbit/s", "225 KB", False),
        ("audio", "0.128 Mbit/s", "96 KB", False),
    ]
    for j, (name, rate, sz, active) in enumerate(tracks):
        x = 24 + j * 160
        f.rect(x, 316, 150, 56, "tint-ok" if active else "cell", rx=5)
        f.text(x + 75, 336, name, "okt" if active else "", 13, 650, "middle")
        f.text(x + 75, 353, rate, "muted", 11, anchor="middle")
        f.text(x + 75, 367, f"avg {sz}", "muted", 11, anchor="middle")

    f.text(500, 396, "Time-based segments and byte-aligned 2 MB cache blocks are independent; cached blocks serve any overlapping range.", "muted", 12, anchor="middle")
    f.save()


# ---------------------------------------------------------------------------
# 12: 3-tier cache funnel + cold-block miss-storm coalescing
# ---------------------------------------------------------------------------
def fig12_cache_tiers_and_coalescing():
    f = Fig(
        "12-cache-tiers-and-coalescing.svg",
        1020,
        478,
        "Three-tier cache funnel and cold-block request coalescing",
        "Top: 95% edge hit rate and 80% shield hit rate cut 208 Tbit/s viewer traffic down to 10.4 Tbit/s at shields and 2.1 Tbit/s at object storage; a 1% edge hit-rate drop raises shield traffic 20% to 12.5 Tbit/s. Bottom: request coalescing collapses 20,000 concurrent cold-block requests into 1,000 edge-site fetches and 10 shield fetches.",
    )
    # Top panel: hit-rate funnel
    f.rect(18, 14, 984, 214, "panel", rx=10)
    f.text(34, 36, "STEADY-STATE BANDWIDTH FUNNEL  (208 Tbit/s peak viewer traffic)", "band", 11)

    f.node(34, 52, 168, 72, "Players", "83.3M streams", sub2="208 Tbit/s", accent="new")
    f.stack(282, 55, 178, 68, "Edge sites", "95% hit target", sub2="197.6 Tbit/s served", accent="ok")
    f.stack(546, 55, 178, 68, "Regional shields", "80% hit target", sub2="8.3 Tbit/s served", accent="new")
    f.cylinder(812, 50, 172, 76, "Object Storage", "2.1 Tbit/s peak", tone="default", sub2="1% of viewer bytes")

    f.line(204, 88, 278, 88, "ln-new")
    f.text(241, 79, "208 Tbit/s", "newt", 11.5, 650, "middle")
    f.line(468, 88, 542, 88, "ln-hl")
    f.text(505, 79, "10.4 Tbit/s", "hlt", 11.5, 650, "middle")
    f.text(505, 105, "5% miss", "muted", 11, anchor="middle")
    f.line(732, 88, 810, 88, "ln-hl")
    f.text(771, 79, "2.1 Tbit/s", "hlt", 11.5, 650, "middle")
    f.text(771, 105, "20% miss", "muted", 11, anchor="middle")

    # Sensitivity bars
    f.text(34, 152, "1% edge hit-rate drop (95% -> 94%):", "", 12.5, 650)
    f.rect(282, 138, 300, 26, "bar", rx=4)
    f.text(294, 156, "95% edge hit -> 10.4 Tbit/s to shields", "", 12, 600)
    f.rect(282, 172, 360, 26, "bar-hl", rx=4)
    f.text(294, 190, "94% edge hit -> 12.5 Tbit/s to shields", "hlt", 12, 650)
    f.text(656, 190, "+20% shield load from 1% miss rise", "hlt", 12.5, 650)

    # Bottom panel: miss storm coalescing
    f.rect(18, 242, 984, 224, "panel", rx=10)
    f.text(34, 264, "COLD-BLOCK MISS STORM  (100,000 starts/s × 200 ms fetch across 1,000 sites = 20,000 concurrent misses)", "band", 11)

    rows = [
        (280, "No coalescing", "20,000", None, "20,000 fetches", "hl"),
        (338, "Edge coalescing only", "1,000", None, "1,000 fetches", "new"),
        (396, "Edge + Shield coalescing", "1,000", "10", "10 fetches", "ok"),
    ]
    for y, label, edge_out, sh_out, orig_label, tone in rows:
        f.text(34, y + 26, label, "okt" if tone == "ok" else ("hlt" if tone == "hl" else ""), 13, 650)
        f.rect(226, y + 4, 132, 36, "box", rx=5)
        f.text(292, y + 26, "20,000 reqs", "", 12, 600, "middle")
        f.line(360, y + 22, 412, y + 22, "ln-grey")
        f.rect(414, y + 4, 132, 36, "box-new", rx=5)
        f.text(480, y + 26, "1,000 sites", "", 12, 600, "middle")
        if sh_out is None:
            f.line(548, y + 22, 788, y + 22, f"ln-{tone}")
            f.text(668, y + 14, edge_out, f"{tone}t" if tone != "new" else "newt", 12, 700, "middle")
        else:
            f.line(548, y + 22, 608, y + 22, "ln-new")
            f.text(578, y + 14, edge_out, "newt", 11.5, 650, "middle")
            f.rect(610, y + 4, 118, 36, "box-ok", rx=5)
            f.text(669, y + 26, "10 shields", "", 12, 600, "middle")
            f.line(730, y + 22, 788, y + 22, "ln-ok")
            f.text(759, y + 14, sh_out, "okt", 12, 700, "middle")
        f.rect(790, y + 4, 194, 36, f"tint-{tone}", rx=5)
        tcls = {"ok": "okt", "new": "newt", "hl": "hlt"}[tone]
        f.text(887, y + 26, f"Origin: {orig_label}", tcls, 12.5, 700, "middle")

    f.save()


# ---------------------------------------------------------------------------
# 13: Authoritative Policy SQL schema & 2-of-3 region quorum
# ---------------------------------------------------------------------------
def fig13_policy_schema():
    f = Fig(
        "13-policy-schema.svg",
        1020,
        326,
        "Authoritative Policy SQL schema and 3-region quorum commit",
        "Policy, Block, and PolicyLog live in a separate SQL database replicated across regions A, B, and C. A takedown writes a Block row, increments Policy.version from 7 to 8, and appends country-scoped PolicyLog change 500 in one 2-of-3 quorum transaction.",
    )
    f.step(34, 28, 1)
    f.text(52, 33, "Policy DB · SQL replicated across three regions (separate from Metadata DB)", "", 15, 700)

    f.sql_record(
        24,
        74,
        "Policy  (PK: video_id)",
        (("video_id", 136), ("version", 86), ("visibility", 116), ("countries", 116), ("min_source", 122)),
        ("surf-video", "8", "public", "all", "1"),
        (1,),
        "cell-hl",
    )
    f.sql_record(
        24,
        162,
        "Block  (PK: video_id, block_id)",
        (("video_id", 136), ("block_id", 162), ("reason", 104), ("countries", 94), ("active", 80)),
        ("surf-video", "copyright-block", "copyright", "all", "true"),
        (1, 4),
        "cell-hl",
    )
    f.sql_record(
        24,
        250,
        "PolicyLog  (PK: change_no)",
        (("change_no", 106), ("video_id", 142), ("countries", 118), ("min_policy_version", 210)),
        ("500", "surf-video", "all", "8"),
        (0, 2, 3),
        "cell-new",
    )

    f.path("M600,114 H636 V290 H600 M600,202 H636", "ln-grey", False)
    f.line(636, 202, 680, 202, "ln-ok")

    f.bar_rect(684, 118, 314, 166, "ok")
    f.step(696, 118, 2)
    f.text(712, 146, "One atomic transaction", "", 14.5, 700)
    f.text(712, 168, "Commits after 2 of 3 regions persist WAL", "muted", 12)
    for region, x, css, st in (("Region A", 708, "cell-ok", "ACK"), ("Region B", 802, "cell-ok", "ACK"), ("Region C", 896, "cell", "async")):
        f.rect(x, 186, 84, 48, css, rx=5)
        f.text(x + 42, 207, region, "", 12, 650, "middle")
        f.text(x + 42, 224, st, "okt" if st == "ACK" else "muted", 11, 600, "middle")
    f.text(712, 260, "Encoding workers have no write grant here.", "okt", 12, 600)
    f.save()


# ---------------------------------------------------------------------------
# 14: Token validation at edge + token-stripped cache key
# ---------------------------------------------------------------------------
def fig14_token_cache_key():
    f = Fig(
        "14-token-cache-key.svg",
        1000,
        420,
        "Validating viewer tokens at the edge while sharing one cache key",
        "Top: the edge validates Omar's and Asha's different JWTs at an auth gate, then strips the token so both requests map to one shared cache key for 720p block 37 (Omar misses, Asha hits). Bottom: leaving the token in the cache key causes both requests to miss.",
    )
    for p, (y, title, tone) in enumerate([
        (16, "RIGHT: VALIDATE TOKEN AT EDGE GATE, THEN STRIP IT FROM CACHE KEY", "ok"),
        (220, "TRAP: LEAVE VIEWER TOKEN INSIDE CACHE KEY  (0% CROSS-USER SHARING)", "hl"),
    ]):
        f.rect(18, y, 964, 188, "panel", rx=10)
        f.text(34, y + 24, title, "okt" if tone == "ok" else "hlt", 11.5, 700)

        for i, who in enumerate(["Omar", "Asha"]):
            yy = y + 38 + i * 70
            f.rect(34, yy, 324, 56, "box", rx=6)
            f.text(46, yy + 18, f"{who}'s request", "", 12.5, 650)
            f.mono(46, yy + 35, f"/token/<{who}-jwt>/surf-video/source-1/", "", 10.8)
            f.mono(46, yy + 49, "renditions/720p-<id>.mp4 (block 37)", "muted", 10.8)

            f.line(360, yy + 28, 412, yy + 28, "ln-new")
            f.octagon(414, yy + 2, 148, 52, f"Verify {who}", "strip token" if p == 0 else "keep token", tone="ok" if p == 0 else "hl")

            if p == 1:
                f.line(564, yy + 28, 616, yy + 28, "ln-hl")
                f.rect(618, yy, 348, 56, "tint-hl", rx=6)
                f.mono(630, yy + 22, f"/token/<{who}-jwt>/.../720p-<id>.mp4", "", 11)
                f.text(630, yy + 43, "block 37  ->  CACHE MISS", "hlt", 12, 700)

        if p == 0:
            f.path(f"M564,{y + 66} C594,{y + 66} 588,{y + 92} 616,{y + 92}", "ln-new")
            f.path(f"M564,{y + 136} C594,{y + 136} 588,{y + 114} 616,{y + 114}", "ln-ok")
            f.rect(618, y + 54, 348, 96, "tint-ok", rx=6)
            f.text(632, y + 74, "One shared cache key", "okt", 12.5, 700)
            f.mono(632, y + 95, "/surf-video/source-1/renditions/", "", 11.5)
            f.mono(632, y + 112, "720p-<id>.mp4  |  block 37", "", 11.5, 650)
            f.text(632, y + 136, "Omar: miss (fills cache)  ·  Asha: CACHE HIT", "okt", 12, 650)

    f.save()


# ---------------------------------------------------------------------------
# 15: Takedown propagation flow & Gantt timeline
# ---------------------------------------------------------------------------
def fig15_takedown():
    f = Fig(
        "15-takedown.svg",
        1020,
        476,
        "Fast global takedown propagation and token expiry bounds",
        "At 14:00:00 staff add a copyright block on surf-video, bumping policy version from 7 to 8 and logging change 500. The Playback API stops issuing v7 tokens within 10 seconds, most edges reject v7 by 14:00:02 and slow edges by 14:00:40, while token expiry bounds lagging edges at 14:10 for app tokens and 20:00 for legacy players.",
    )
    # Top flow
    f.bar_rect(20, 16, 286, 86, "hl")
    f.step(20, 16, 1)
    f.text(38, 40, "Policy DB · 14:00:00", "", 14, 700)
    f.text(38, 60, "add copyright-block, version 7 -> 8", "", 12)
    f.mono(38, 82, "change 500: surf-video >= v8", "hlt", 11.5, 650)

    f.line(308, 59, 366, 59, "ln-new")
    f.stack(370, 22, 240, 78, "Policy Service + API", "API denies starts/renewals (<=10 s)", sub2="pushes log + 10 s edge poll", accent="new")
    f.step(370, 22, 2)

    f.line(618, 59, 676, 59, "ln-ok")
    f.bar_rect(680, 16, 320, 86, "ok")
    f.step(680, 16, 3)
    f.text(698, 40, "CDN Edges · ~14:00:02", "", 14, 700)
    f.text(698, 60, "min_policy[surf-video, all] = 8", "okt", 12, 650)
    f.text(698, 82, "reject Omar's v7 token before cache lookup", "muted", 11.5)

    # Bottom Gantt timeline
    f.text(24, 134, "TAKEDOWN WINDOW & TOKEN EXPIRY CEILINGS  (time axis not to scale)", "band", 11)
    pos = {
        "14:00:00": 280,
        "14:00:02": 366,
        "14:00:10": 456,
        "14:00:40": 554,
        "14:10": 698,
        "20:00": 856,
        "21:00": 980,
    }
    f.line(270, 398, 998, 398, "ln-grey")
    for lab, x in pos.items():
        f.path(f"M{x},148 V404", "grid", False)
        f.text(x, 422, lab, "", 11.5, 650, "middle")

    tl = [
        ("Playback API can issue v7", "14:00:00", "14:00:10", "bar-hl", "freshness cap <= 10 s"),
        ("Most edges accept v7", "14:00:00", "14:00:02", "bar-hl", "rejected at 14:00:02"),
        ("Slow edge accepts v7", "14:00:00", "14:00:40", "bar-hl", "poll catches up"),
        ("App tokens unexpired", "14:00:00", "14:10", "bar", "10 min ceiling"),
        ("Legacy player tokens", "14:00:00", "20:00", "bar", "6 hr ceiling"),
        ("Edges retain change 500", "14:00:00", "21:00", "bar-ok", ""),
    ]
    for i, (lab, a, b, cls, note) in enumerate(tl):
        y = 154 + i * 38
        f.text(266, y + 17, lab, "", 12.5, anchor="end")
        f.rect(pos[a], y, pos[b] - pos[a], 24, cls, rx=4)
        if note:
            f.text(pos[b] + 8, y + 17, note, "muted", 11.5)

    f.text(510, 452, "Token expiry is anchored to policy-read time; retaining change 500 for 7 hours covers 6-hour tokens plus clock skew.", "muted", 12, anchor="middle")
    f.save()


# ---------------------------------------------------------------------------
# 16: Encoding queue math (176K cores, 2-hour peak backlog & drain)
# ---------------------------------------------------------------------------
def fig16_encoding_queue():
    f = Fig(
        "16-encoding-queue.svg",
        1000,
        344,
        "SD-first core allocation and HD backlog drain after a two-hour peak",
        "With 176,000 cores, SD claims 99,000 cores during a 3x peak so new videos stay playable, leaving 77,000 cores against 270,000 core-hours/hr of HD demand. Two peak hours queue 386,000 HD core-hours, which delays the last peak HD job by 2.7 hours and drains completely after 7.3 hours.",
    )
    f.text(24, 26, "176,000-core fleet: SD takes priority; HD queues during a 2-hour 3× upload peak", "", 15, 700)

    # Left: Core budget bars
    f.rect(20, 46, 462, 278, "panel", rx=10)
    f.text(36, 70, "CORE ALLOCATION  (176K TOTAL CORES)", "band", 11)

    # Peak bar (scale: 400px = 176k)
    scale = 410 / 176.0
    f.text(36, 102, "During 3× peak (hours 0–2)", "", 13, 650)
    sd_w = round(99 * scale)
    hd_w = 410 - sd_w
    f.rect(36, 112, sd_w, 34, "bar-ok", rx=4)
    f.text(36 + sd_w / 2, 134, "SD: 99K (all met)", "okt", 12, 650, "middle")
    f.rect(36 + sd_w + 2, 112, hd_w - 2, 34, "bar", rx=4)
    f.text(36 + sd_w + hd_w / 2, 134, "HD: 77K", "newt", 12, 650, "middle")
    f.text(36, 166, "HD arrivals: 270K core-hr/hr -> +193K queued per peak hour", "hlt", 12, 600)

    # Post-peak bar
    f.text(36, 206, "After peak (average load)", "", 13, 650)
    sd_w2 = round(33 * scale)
    hd_w2 = 410 - sd_w2
    f.rect(36, 216, sd_w2, 34, "bar-ok", rx=4)
    f.text(36 + sd_w2 / 2, 238, "SD 33K", "okt", 11.5, 650, "middle")
    f.rect(36 + sd_w2 + 2, 216, hd_w2 - 2, 34, "bar", rx=4)
    f.text(36 + sd_w2 + hd_w2 / 2, 238, "HD: 143K cores (90K new + 53K drain)", "newt", 12, 650, "middle")
    f.text(36, 270, "Queue shrinks by 143K − 90K = 53K core-hr/hr", "okt", 12, 600)
    f.text(36, 294, "SD meets its 1–5 min target throughout the peak.", "muted", 11.5)

    # Right: Queue backlog triangle chart
    f.rect(504, 46, 476, 278, "panel", rx=10)
    f.text(520, 70, "HD QUEUE DEPTH  (THOUSAND CORE-HOURS)", "band", 11)

    ox, oy = 562, 276
    w_ax, h_ax = 390, 174
    f.line(ox, oy, ox + w_ax, oy, "ln-grey")
    f.line(ox, oy, ox, oy - h_ax, "ln-grey")

    # x scale: 0 to 10 hours
    tx = lambda hr: round(ox + hr / 10.0 * (w_ax - 16), 1)
    ty = lambda kch: round(oy - kch / 420.0 * (h_ax - 14), 1)

    for kch in (100, 200, 300, 386):
        y = ty(kch)
        f.path(f"M{ox},{y} H{ox + w_ax - 16}", "grid", False)
        f.text(ox - 8, y + 4, f"{kch}K", "hlt" if kch == 386 else "muted", 11, 650 if kch == 386 else None, "end")

    for hr, lab in ((0, "0 h"), (2, "2 h"), (4.7, "4.7 h"), (9.3, "9.3 h")):
        x = tx(hr)
        f.path(f"M{x},{oy} V{oy - h_ax + 14}", "grid", False)
        f.text(x, oy + 18, lab, "newt" if hr in (2, 4.7) else "muted", 11, 600 if hr in (2, 4.7) else None, "middle")

    # Area polygon
    p0, p1, p2 = (tx(0), ty(0)), (tx(2), ty(386)), (tx(9.28), ty(0))
    f.el.append(f'<polygon points="{p0[0]},{p0[1]} {p1[0]},{p1[1]} {p2[0]},{p2[1]}" fill="#f7f1ee" stroke="none"/>')
    f.path(f"M{p0[0]},{p0[1]} L{p1[0]},{p1[1]}", "ln-hl", False)
    f.path(f"M{p1[0]},{p1[1]} L{p2[0]},{p2[1]}", "ln-ok", False)

    # Annotations
    f.text(tx(2) + 8, ty(386) + 2, "386K peak backlog", "hlt", 12, 700)
    f.path(f"M{tx(2)},{ty(190)} H{tx(4.7)}", "ln-new")
    f.text((tx(2) + tx(4.7)) / 2, ty(190) - 8, "2.7 h wait", "newt", 11.5, 650, "middle")
    f.text(tx(7.6), ty(228), "7.3 h total drain", "okt", 12, 650, "middle")
    f.text(ox + w_ax / 2, 314, "Hours since peak started (2.7 h wait is close to 3 h HD SLO)", "muted", 11.5, anchor="middle")
    f.save()


# ---------------------------------------------------------------------------
# 17: Storage lifecycle over time
# ---------------------------------------------------------------------------
def fig17_storage_over_time():
    f = Fig(
        "17-storage-over-time.svg",
        1000,
        374,
        "Video storage lifecycle: hot, archived original, HD removal, and restore",
        "For 30 days all copies of surf-video stay hot. After 30 days the 1.5 GB original moves to archive. After 90 days without views, 720p and 1080p (563 MB) are removed while 480p and below (175 MB) stay playable. If popularity returns (20 views/day), the original is restored and HD recreated while viewers play 480p.",
    )
    cols = [
        ("First 30 days", "new upload"),
        ("After 30 days", "still watched"),
        ("No views for 90 days", "cold tail"),
        ("Popular again", "20 views / day"),
    ]
    for i, (a, b) in enumerate(cols):
        x = 204 + i * 196
        f.text(x + 90, 26, a, "", 13.5, 650, "middle")
        f.text(x + 90, 44, b, "muted", 11.5, anchor="middle")
        if i < 3:
            f.line(x + 180, 34, x + 194, 34, "ln-grey")

    rows = [
        ("Original", "1.5 GB (67%)", [("hot · ready", "cell-new"), ("archived", "cell"), ("archived", "cell"), ("restore (12–48 h)", "cell-hl")]),
        ("480p, 360p, 240p", "+ audio · 175 MB", [("hot · playable", "cell-ok")] * 4),
        ("720p & 1080p", "563 MB (76% rend.)", [("hot · playable", "cell-new"), ("hot · playable", "cell-new"), ("removed (safe)", "cell"), ("recreate HD", "cell-hl")]),
    ]
    for r, (name, sub, cells) in enumerate(rows):
        y = 64 + r * 82
        f.text(186, y + 32, name, "", 13.5, 650, "end")
        f.text(186, y + 50, sub, "muted", 11.5, anchor="end")
        for i, (txt, cls) in enumerate(cells):
            f.rect(204 + i * 196, y, 180, 68, cls, rx=6)
            tcls = "muted" if cls == "cell" else ("okt" if cls == "cell-ok" else ("hlt" if cls == "cell-hl" else "newt"))
            f.text(294 + i * 196, y + 39, txt, tcls, 13, 650, "middle")

    f.pill(204 + 2 * 196 + 18, 314, 144, 24, "publish SD pkg first", "new")
    f.pill(204 + 3 * 196 + 14, 314, 152, 24, "publish new HD pkg", "ok")
    f.text(500, 360, "Invariant: 480p and below remain playable throughout archive restores; wait 7 days and lock rows before deleting HD.", "okt", 12, 600, "middle")
    f.save()


# ---------------------------------------------------------------------------
# 18: Multi-region replication and Region A failover
# ---------------------------------------------------------------------------
def fig18_regions():
    f = Fig(
        "18-regions.svg",
        1020,
        516,
        "Multi-region topology before and after Region A fails",
        "Before failure, Region A accepts uploads and metadata writes and replicates asynchronously to Region B while Policy SQL commits across 2 of 3 regions (A, B, C). After A fails, Policy survives on B and C; B serves HD for recently watched videos and SD fallback for surf-video after checking min_source, then takes over metadata writes once A's lease expires.",
    )
    for p, (y, title) in enumerate([(14, "NORMAL OPERATION"), (266, "AFTER REGION A FAILS")]):
        f.rect(18, y, 984, 236, "panel", rx=10)
        f.text(34, y + 24, title, "band", 11)
        failed = p == 1

        # Region A box
        f.rect(34, y + 38, 286, 114, "tint-hl" if failed else "box-ink", rx=8)
        f.text(50, y + 62, "Region A" + (" · DOWN" if failed else " · Primary"), "hlt" if failed else "", 14, 700)
        if failed:
            f.text(50, y + 86, "No writes accepted (fenced)", "hlt", 12)
            f.text(50, y + 106, "Uncopied originals (<=15 min) at risk", "muted", 11.5)
            f.text(50, y + 126, "Shields in A fail over to other shields", "muted", 11.5)
        else:
            f.text(50, y + 86, "Uploads, encoding & metadata writes", "", 12)
            f.text(50, y + 106, "All originals, SD & HD renditions", "muted", 11.5)
            f.text(50, y + 126, "Shields fill cache misses from A", "muted", 11.5)

        # Region B box
        f.bar_rect(462, y + 38, 522, 114, "ok" if failed else "new")
        f.text(478, y + 62, "Region B" + (" · Active Playback & New Leader" if failed else " · Warm Standby"), "okt" if failed else "newt", 14, 700)
        if failed:
            f.text(478, y + 84, "Promotes metadata after A's lease expires; serves shields from B storage", "", 12)
            f.rect(478, y + 98, 236, 40, "tint-ok", rx=5)
            f.text(596, y + 115, "Recently watched (30 d)", "okt", 11.5, 650, "middle")
            f.text(596, y + 131, "serves HD package", "muted", 11, anchor="middle")
            f.rect(728, y + 98, 240, 40, "tint-new", rx=5)
            f.text(848, y + 115, "surf-video (no HD copy)", "newt", 11.5, 650, "middle")
            f.text(848, y + 131, "serves SD if >= min_source", "muted", 11, anchor="middle")
            f.text(391, y + 88, "wait for", "muted", 11.5, anchor="middle")
            f.text(391, y + 104, "lease expiry", "hlt", 11.5, 650, "middle")
        else:
            f.text(478, y + 86, "Async copies: metadata (seconds), originals (<=15 min target)", "", 12)
            f.text(478, y + 106, "480p & below copied for every video (+0.75 PB/day)", "muted", 11.5)
            f.text(478, y + 126, "720p & 1080p copied only if watched in last 30 days", "muted", 11.5)
            f.line(322, y + 95, 458, y + 95, "ln-grey")
            f.text(390, y + 86, "async copy", "muted", 11.5, anchor="middle")

        # Policy quorum strip
        f.text(34, y + 188, "POLICY QUORUM", "band", 11)
        for i, r in enumerate("ABC"):
            dead = failed and r == "A"
            f.rect(158 + i * 114, y + 166, 102, 34, "tint-hl" if dead else "tint-ok", rx=5)
            f.text(209 + i * 114, y + 188, f"Region {r}" + (" ×" if dead else " ✓"), "hlt" if dead else "okt", 12, 650, "middle")
        f.text(514, y + 188, "2-of-3 quorum commits every block & policy change" if not failed else "B + C maintain 2-of-3 quorum; takedowns stay live", "okt", 12.5, 650)
        f.text(34, y + 220, "Region B tracks playable packages whose files have finished copying and checks Policy.min_source before serving." if failed else "If two policy regions fail, API stops issuing tokens after 10 s; existing edge tokens run until expiry.", "muted", 11.5)
    f.save()


# ---------------------------------------------------------------------------
# 19: Full evolved synthesis multi-plane architecture
# ---------------------------------------------------------------------------
def fig19_evolved_architecture():
    f = Fig(
        "19-evolved-architecture.svg",
        1080,
        694,
        "Full evolved Vireo multi-plane video streaming architecture",
        "Five coordinated planes: Upload & Ingest (presigned parts to Object Storage, Metadata DB shards), Async Encoding & Lifecycle (Scheduler, Sandboxed Workers, Lifecycle GC), Playback & Delivery (Playback API, Steering, CDN Edges with token gate and 2 MB cache, Regional Shields), Access Policy (3-region Policy SQL and Policy Service), and Telemetry (Event Service, Kafka, Counters and Progress).",
    )
    f.text(24, 26, "Full evolved Vireo architecture (five isolated planes)", "", 16, 700)
    f.text(1056, 26, "Every component motivated by Sections 4–11", "muted", 12, anchor="end")

    # Plane 1: Upload & Processing (Top)
    f.rect(18, 42, 1044, 240, "panel", rx=10)
    f.text(34, 62, "1. UPLOAD, METADATA & ASYNC PROCESSING PLANE", "band", 11)

    f.node(34, 80, 134, 60, "Maya's app", "15 × 100 MB parts", accent="new")
    f.stack(226, 83, 152, 58, "Upload API", "JSON + presign", accent="new")
    f.cylinder(448, 72, 180, 78, "Metadata SQL", "sharded by video_id", tone="new", sub2="+ Outbox / Request DB")
    f.stack(696, 83, 146, 58, "Scheduler", "4 priorities · leases", accent="new")
    f.stack(894, 83, 148, 58, "Lifecycle GC", "30d arch · 90d HD", accent="grey")

    f.cylinder(404, 190, 266, 80, "Object Storage (Origin)", "originals, renditions, playlists", tone="ok", sub2="Region A -> async copy to B")
    f.stack(756, 198, 286, 62, "Transcode & Check Workers", "sandboxed · 176K cores · SD/HD chunks", accent="ok")

    f.line(168, 110, 224, 110, "ln-new")
    f.text(196, 102, "JSON", "muted", 11, anchor="middle")
    f.step(176, 80, 1)
    f.line(384, 110, 446, 110, "ln-new")
    f.text(415, 102, "tx+job", "newt", 11, 600, "middle")
    f.line(630, 110, 694, 110, "ln-grey")
    f.text(662, 102, "outbox", "muted", 11, anchor="middle")
    f.path("M101,142 V230 H402", "ln-ok")
    f.text(216, 222, "PUT parts directly", "okt", 11.5, 650, "middle")
    f.path("M302,144 V208 H402", "ln-grey")
    f.text(294, 178, "start/complete", "muted", 10.5, anchor="end")
    f.path("M769,144 V194", "ln-grey")
    f.text(780, 178, "tasks", "muted", 11)
    f.path("M754,218 H672", "ln-ok")
    f.path("M672,240 H754", "ln-grey")
    f.text(713, 211, "write", "okt", 10.5, 600, "middle")
    f.text(713, 254, "read", "muted", 10.5, anchor="middle")
    f.path("M756,200 C724,174 682,166 630,136", "ln-ok")
    f.text(692, 174, "publish pkg", "okt", 10.5, 600, "end")
    f.path("M968,144 V156 H658 V126 H630", "ln-dash")
    f.step(760, 198, 2)

    # Plane 2: Playback & Delivery (Middle)
    f.rect(18, 296, 1044, 200, "panel", rx=10)
    f.text(34, 316, "2. PLAYBACK, DELIVERY & ACCESS POLICY PLANES", "band", 11)

    f.node(34, 344, 128, 66, "Omar's player", "ABR + 8 min renew", accent="ok")
    f.octagon(220, 340, 184, 74, "CDN Edge Sites", "JWT gate + 2 MB cache", tone="ok")
    f.stack(466, 344, 166, 66, "Regional Shields", "10 shields · coalesce", accent="new")
    f.stack(220, 430, 184, 52, "Playback API + Steering", "<=10 s policy · Ed25519", accent="new")
    f.cylinder(466, 424, 174, 64, "Policy SQL (A/B/C)", "2-of-3 quorum · Log", tone="hl")
    f.stack(716, 426, 168, 56, "Policy Service", "push + 10 s edge poll", accent="hl")
    f.node(916, 426, 128, 56, "DRM License", "paid videos · keys", accent="grey")

    # Delivery arrows
    f.line(162, 366, 218, 366, "ln-new")
    f.line(218, 388, 164, 388, "ln-ok")
    f.text(190, 358, "JWT+GET", "newt", 10, 600, "middle")
    f.text(190, 402, "video", "okt", 10.5, 600, "middle")
    f.step(222, 342, 3)

    f.line(406, 376, 464, 376, "ln-hl")
    f.text(442, 368, "5% miss", "hlt", 10, 600, "middle")
    f.path("M549,340 V272", "ln-hl")
    f.text(558, 290, "20% miss (2.1 Tbit/s)", "hlt", 11, 600, "start")

    # Playback API + Policy arrows
    f.path("M98,412 V456 H218", "ln-new")
    f.text(158, 448, "start / renew", "newt", 11, 600, "middle")
    f.line(410, 456, 464, 456, "ln-hl")
    f.text(437, 448, "policy", "hlt", 10.5, 600, "middle")
    f.line(642, 454, 714, 454, "ln-hl")
    f.text(678, 446, "log", "hlt", 10.5, 600, "middle")
    f.path("M800,422 V324 H312 V338", "ln-hl")
    f.text(692, 318, "ordered min_policy updates", "hlt", 11, 650, "middle")
    f.step(470, 428, 4)

    # Metadata read replica link (cleanly routed via corridor x=412 -> 392 -> Metadata SQL)
    f.path("M376,426 V418 H412 V290 H392 V168 H482 V152", "ln-dash-new")
    f.text(384, 290, "read replica (pkg)", "newt", 10.5, 600, "end")

    # Plane 3: Telemetry (Bottom)
    f.rect(18, 510, 1044, 132, "panel", rx=10)
    f.text(34, 530, "3. PLAYBACK TELEMETRY & DERIVED VIEWS PLANE  (never blocks playback)", "band", 11)

    f.stack(220, 558, 172, 56, "Event Service", "2.8M heartbeats/s", accent="new")
    f.log_bar(446, 566, 232, 38, [("p0", "cell-new"), ("p1", "cell-new"), ("p2", "cell-new"), ("p3", "cell-new")], "KAFKA EVENT LOG")
    f.node(730, 544, 152, 40, "View Counters", "approx + audited", accent="ok")
    f.node(730, 592, 152, 40, "Watch Progress", "5 min batch -> DB", accent="ok")
    f.node(906, 544, 138, 88, "Channel Pages", "& Search", sub2="via Outbox", accent="grey")

    f.path("M72,412 V586 H218", "ln-dash")
    f.text(144, 578, "30 s heartbeats", "muted", 11, anchor="middle")
    f.step(222, 558, 5)
    f.line(398, 586, 444, 586, "ln-new")
    f.path("M680,576 L728,564", "ln-ok")
    f.path("M680,594 L728,612", "ln-ok")

    f.text(540, 672, "Read path (Edges + Shields + Policy) stays online if Upload API, Scheduler, Workers, or Telemetry fail.", "okt", 12.5, 650, "middle")
    f.save()


# ---------------------------------------------------------------------------
# 20: Schematic 4-stage growth staircase
# ---------------------------------------------------------------------------
def fig20_growth_stages():
    f = Fig(
        "20-growth-stages.svg",
        1020,
        368,
        "Four-stage schematic growth staircase for Vireo",
        "Schematic staircase from Stage 1 (1,000 hr/day single MP4 behind CDN) to Stage 2 (100K hr/day managed ladder and HLS), Stage 3 (10M hr/day parallel chunks, immutable packages, shields, and multi-CDN), and Stage 4 (1B hr/day own edge sites, storage tiering, and second region). Measured triggers sit on each riser.",
    )
    f.text(24, 26, "Evolution stages: scale one trigger at a time (schematic)", "", 15.5, 700)
    f.text(996, 26, "video_id stays constant; access stays separate from Stage 1", "muted", 12, anchor="end")

    # Staircase geometry (4 treads climbing left-to-right)
    treads = [
        (24, 246, 224, 88, "Stage 1 · Single MP4", "1K hr/day (1.1 TB/d)", "Object store + CDN + policy", "new", None),
        (272, 184, 224, 88, "Stage 2 · Managed ABR", "100K hr/day (113 TB/d)", "Bitrate ladder + HLS + managed", "new", "Mobile rebuffering"),
        (520, 122, 224, 88, "Stage 3 · Chunks & Shields", "10M hr/day (11.3 PB/d)", "Parallel encode + immutable pkg", "ok", "Slow jobs & origin load"),
        (768, 60, 228, 88, "Stage 4 · Own Edges & DR", "1B hr/day (1.125 EB/d)", "Own PoPs + tiering + Region B", "ok", ">5M hr/d CDN cost"),
    ]

    for i, (x, y, w, h, title, scale_txt, detail, acc, trigger) in enumerate(treads):
        f.bar_rect(x, y, w, h, acc)
        f.text(x + 14, y + 24, title, "", 13.5, 700)
        f.text(x + 14, y + 44, scale_txt, "newt" if acc == "new" else "okt", 12, 650)
        f.text(x + 14, y + 66, detail, "muted", 11.5)
        if trigger:
            px, py = treads[i - 1][0] + treads[i - 1][2], treads[i - 1][1] + 24
            f.path(f"M{px},{py} H{x - 12} V{y + 44} H{x - 2}", "ln-hl")
            pw = max(128, round(len(trigger) * 6.4 + 22))
            f.pill(x - pw - 10, y + 16, pw, 22, trigger, "hl", size=10.5)

    # Baseline ground line
    f.path("M24,344 H996", "axis", False)
    f.text(510, 360, "Keep the original from day one and separate access rules from encoding status before adding scale tiers.", "muted", 12, anchor="middle")
    f.save()


if __name__ == "__main__":
    fig00_overview()
    fig01_problem_sizing()
    fig02_baseline()
    fig03_upload()
    fig04_multipart_and_segments()
    fig05_encoding_flow()
    fig06_keyframes()
    fig07_chunks()
    fig08_assembly_package_layout()
    fig09_metadata_schema()
    fig10_playback()
    fig11_segment_cache_blocks()
    fig12_cache_tiers_and_coalescing()
    fig13_policy_schema()
    fig14_token_cache_key()
    fig15_takedown()
    fig16_encoding_queue()
    fig17_storage_over_time()
    fig18_regions()
    fig19_evolved_architecture()
    fig20_growth_stages()
