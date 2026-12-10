"""Figures for markdown/system-design/10-problems/18-web-crawler.md.

Visual system: instructions/diagrams/AGENTS.md palette + Context-Driven Shapes.
  - White canvas (#ffffff), graphite ink (#272b28), muted labels (#535b55),
    connectors (#667168), and light dividers (#d8dcd6).
  - Three restrained botanical/mineral accents (never stacked):
      olive (#66765c, tint #f1f4ef) = active/ready path, safe invariant, durable commit
      clay  (#775645, tint #f7f1ee) = trap, blocked/WAIT state, bottleneck, stale actor
      slate (#596d7d, tint #eef1f2) = ownership, routing, secondary view, matching keys
  - Semantic silhouettes (shape encodes role before reading text):
      cylinder      = durable storage (Control SQL, RocksDB/Raft Shard, WARC Object Store)
      stacked cards = horizontally scaled stateless worker pool
      octagon       = security / policy boundary (Egress Proxy, fencing gate)
      segmented log = append-only Kafka topic or byte-addressed WARC tape
      slotted pipe  = FIFO / priority queue
      circles+tree  = binary min-heap & cyclic/clock states
      funnel        = volume reduction / filtering / normalization
      diamond       = runtime branch decision
      staircase     = progressive architectural growth stages

Running software engineering examples (fictional .example domains, UTC timestamps):
  - blog.syseng.example/posts/raft-leases (partition p14 -> Shard 14, hash h42, ETag v3 -> v4)
  - docs.godb.example/v2/lsm-compaction (Shard 14, normal priority, ready at 10:00:01.0)
  - digest.devnews.example/reprints/raft-leases (near-duplicate syndicate, 2 of 64 SimHash bits differ)
  - git.forge.example/commits?page=101 (spider trap capped while /releases/v4.2 continues)
  - docs.graphql.example/explorer (empty JS shell queued for headless browser pass)
  - notes.compiler.example (Shard 3) sharing VPS IP 203.0.113.50 with blog.syseng.example

Usage:
  /opt/homebrew/bin/python3 scripts/web-crawler-figures.py \
      markdown/system-design/10-problems/assets/web-crawler
"""
import html
import os
import sys

ROOT = sys.argv[1]

STYLE = """
  text { font-family: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; fill: #272b28; white-space: pre; }
  .mono { font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; }
  .muted { fill: #535b55; }
  .okt { fill: #4f6046; }
  .hlt { fill: #775645; }
  .newt { fill: #495d6d; }
  .band { font-size: 12px; font-weight: 700; letter-spacing: 0.8px; fill: #535b55; }
  .panel { fill: #fafbf9; stroke: #d8dcd6; stroke-width: 1.25; }
  .box { fill: #ffffff; stroke: #c9cec7; stroke-width: 1.35; }
  .box-ink { fill: #ffffff; stroke: #272b28; stroke-width: 1.65; }
  .box-new { fill: #ffffff; stroke: #596d7d; stroke-width: 1.85; }
  .box-hl { fill: #ffffff; stroke: #775645; stroke-width: 1.85; }
  .box-ok { fill: #ffffff; stroke: #66765c; stroke-width: 1.85; }
  .tint-new { fill: #eef1f2; stroke: #596d7d; stroke-width: 1.55; }
  .tint-hl { fill: #f7f1ee; stroke: #775645; stroke-width: 1.55; }
  .tint-ok { fill: #f1f4ef; stroke: #66765c; stroke-width: 1.55; }
  .cell-new { fill: #eef1f2; stroke: #a8b7c2; stroke-width: 1.15; }
  .cell-hl { fill: #f7f1ee; stroke: #cbb5a9; stroke-width: 1.15; }
  .cell-ok { fill: #f1f4ef; stroke: #b1bfa9; stroke-width: 1.15; }
  .pill { fill: #f1f3f0; stroke: #c9cec7; stroke-width: 1; }
  .pill-new { fill: #eef1f2; stroke: #a8b7c2; stroke-width: 1.1; }
  .pill-hl { fill: #f7f1ee; stroke: #cbb5a9; stroke-width: 1.1; }
  .pill-ok { fill: #f1f4ef; stroke: #b1bfa9; stroke-width: 1.1; }
  .ln { stroke: #272b28; stroke-width: 1.75; fill: none; }
  .ln-grey { stroke: #667168; stroke-width: 1.55; fill: none; }
  .ln-hl { stroke: #775645; stroke-width: 1.85; fill: none; }
  .ln-new { stroke: #596d7d; stroke-width: 1.85; fill: none; }
  .ln-ok { stroke: #66765c; stroke-width: 1.85; fill: none; }
  .ln-dash { stroke: #9aa39b; stroke-width: 1.35; fill: none; stroke-dasharray: 5 5; }
  .ln-dash-ok { stroke: #66765c; stroke-width: 1.55; fill: none; stroke-dasharray: 5 4; }
  .head { fill: #272b28; }
  .head-mute { fill: #667168; }
  .head-hl { fill: #775645; }
  .head-new { fill: #596d7d; }
  .head-ok { fill: #66765c; }
  .dot { fill: #272b28; }
  .dot-t { fill: #ffffff; font-size: 12px; font-weight: 700; }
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
    def __init__(self, name, w, h, label):
        self.name, self.w, self.h, self.label = name, w, h, label
        self.el = []

    def rect(self, x, y, w, h, cls="box", rx=6):
        self.el.append(f'<rect class="{cls}" x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}"/>')

    def bar_rect(self, x, y, w, h, accent="ok", rx=6):
        self.rect(x, y, w, h, "box", rx=rx)
        self.el.append(f'<rect x="{x + 0.7}" y="{y + 0.7}" width="4" height="{h - 1.4}" rx="2" fill="{ACCENT[accent]}"/>')

    def poly(self, pts, cls="box"):
        p = " ".join(f"{px:.1f},{py:.1f}" for px, py in pts)
        self.el.append(f'<polygon class="{cls}" points="{p}"/>')

    def circle(self, cx, cy, r, cls="box"):
        self.el.append(f'<circle class="{cls}" cx="{cx}" cy="{cy}" r="{r}"/>')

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

    def path(self, d, cls="ln-grey", arrow=True):
        m = f' marker-end="url(#{HEADS[cls]})"' if arrow and cls in HEADS else ""
        self.el.append(f'<path class="{cls}" d="{d}"{m}/>')

    def step(self, cx, cy, n):
        self.el.append(f'<circle class="dot" cx="{cx}" cy="{cy}" r="10.5"/>')
        self.text(cx, cy + 4.1, str(n), "dot-t", 12, anchor="middle")

    def pill(self, x, y, w, h, s, cls="pill", text_cls="muted", size=11.5):
        self.rect(x, y, w, h, cls, rx=h / 2)
        self.text(x + w / 2, y + h / 2 + 4, s, text_cls, size, 700, "middle")

    def node(self, x, y, w, h, title_s, sub=None, cls="box", sub2=None, title_cls="", sub_cls="muted", sub2_cls="muted", title_size=13.5, sub_size=11.5):
        self.rect(x, y, w, h, cls)
        lines = 1 + (sub is not None) + (sub2 is not None)
        top = y + h / 2 - (lines - 1) * 9 + 4.5
        self.text(x + w / 2, top, title_s, title_cls, title_size, 650, "middle")
        if sub is not None:
            self.text(x + w / 2, top + 18, sub, sub_cls, sub_size, anchor="middle")
        if sub2 is not None:
            self.text(x + w / 2, top + 36, sub2, sub2_cls, sub_size, anchor="middle")

    def worker_stack(self, x, y, w, h, title_s, sub=None, sub2=None, cls="box", title_cls=""):
        self.rect(x + 8, y - 8, w, h, "panel", rx=6)
        self.rect(x + 4, y - 4, w, h, "box", rx=6)
        self.node(x, y, w, h, title_s, sub, cls, sub2, title_cls=title_cls)

    def octagon(self, x, y, w, h, title_s, sub=None, sub2=None, cls="tint-hl", title_cls="hlt", cut=13):
        pts = [
            (x + cut, y), (x + w - cut, y),
            (x + w, y + cut), (x + w, y + h - cut),
            (x + w - cut, y + h), (x + cut, y + h),
            (x, y + h - cut), (x, y + cut),
        ]
        self.poly(pts, cls)
        lines = 1 + (sub is not None) + (sub2 is not None)
        top = y + h / 2 - (lines - 1) * 9 + 4.5
        self.text(x + w / 2, top, title_s, title_cls, 13.5, 700, "middle")
        if sub is not None:
            self.text(x + w / 2, top + 18, sub, "muted", 11.5, anchor="middle")
        if sub2 is not None:
            self.text(x + w / 2, top + 36, sub2, "muted", 11.5, anchor="middle")

    def diamond(self, cx, cy, rx, ry, line1, line2=None, cls="box-ink", text_cls=""):
        pts = [(cx, cy - ry), (cx + rx, cy), (cx, cy + ry), (cx - rx, cy)]
        self.poly(pts, cls)
        if line2:
            self.text(cx, cy - 3, line1, text_cls, 12.5, 700, "middle")
            self.text(cx, cy + 13, line2, "muted", 11, anchor="middle")
        else:
            self.text(cx, cy + 4.5, line1, text_cls, 12.5, 700, "middle")

    def kafka_log(self, x, y, w, h, title_s, sub=None, cls="box", accent="grey"):
        self.rect(x, y, w, h, cls, rx=5)
        seg_w = 10
        for i in range(4):
            sx = x + w - 42 + i * seg_w
            fill = "#f1f3f0" if i % 2 == 0 else "#fafbf9"
            self.el.append(f'<rect x="{sx}" y="{y + 6}" width="{seg_w - 2}" height="{h - 12}" rx="1.5" fill="{fill}" stroke="#c9cec7" stroke-width="0.9"/>')
        if accent != "grey":
            self.el.append(f'<rect x="{x + 0.7}" y="{y + 0.7}" width="4" height="{h - 1.4}" rx="2" fill="{ACCENT[accent]}"/>')
        self.text(x + 14, y + (25 if sub else h / 2 + 5), title_s, "", 13, 650)
        if sub:
            self.text(x + 14, y + 43, sub, "muted", 11.5)

    def queue_pipe(self, x, y, w, h, slots, label_s=None, cls="box", slot_cls="panel", accent=None):
        self.rect(x, y, w, h, cls, rx=4)
        n = len(slots)
        pad = 5
        sw = (w - pad * (n + 1)) / n
        for i, st in enumerate(slots):
            sx = x + pad + i * (sw + pad)
            sc = slot_cls if isinstance(slot_cls, str) else slot_cls[i]
            self.rect(sx, y + 5, sw, h - 10, sc, rx=3)
            self.mono(sx + sw / 2, y + h / 2 + 4, st, "", 10.5, 600, "middle")
        if accent:
            self.el.append(f'<rect x="{x + 0.7}" y="{y + 0.7}" width="4" height="{h - 1.4}" rx="2" fill="{ACCENT[accent]}"/>')
        if label_s:
            self.text(x, y - 7, label_s, "muted", 11.5, 650)

    def clock_badge(self, cx, cy, r, cls="tint-hl", hand_color="#775645"):
        self.circle(cx, cy, r, cls)
        self.el.append(f'<circle cx="{cx}" cy="{cy}" r="1.8" fill="{hand_color}"/>')
        self.el.append(f'<path d="M{cx},{cy} V{cy - r * 0.58} M{cx},{cy} L{cx + r * 0.48},{cy + r * 0.28}" stroke="{hand_color}" stroke-width="1.8" stroke-linecap="round" fill="none"/>')

    def db_cylinder(self, x, y, w, h, title_s, sub=None, cls="box", title_cls="", sub2=None):
        ry = 8.5
        fill_map = {
            "box": "#ffffff",
            "box-new": "#ffffff",
            "box-hl": "#ffffff",
            "box-ok": "#ffffff",
            "tint-new": "#eef1f2",
            "tint-hl": "#f7f1ee",
            "tint-ok": "#f1f4ef",
        }
        stroke_map = {
            "box": "#c9cec7",
            "box-new": "#596d7d",
            "box-hl": "#775645",
            "box-ok": "#66765c",
            "tint-new": "#596d7d",
            "tint-hl": "#775645",
            "tint-ok": "#66765c",
        }
        fill = fill_map.get(cls, "#ffffff")
        stroke = stroke_map.get(cls, "#cbd3de")
        sw = 1.9 if cls != "box" else 1.4
        body_d = f"M{x},{y+ry} V{y+h-ry} A{w/2},{ry} 0 0,0 {x+w},{y+h-ry} V{y+ry} Z"
        self.el.append(f'<path d="{body_d}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')
        self.el.append(f'<ellipse cx="{x+w/2}" cy="{y+ry}" rx="{w/2}" ry="{ry}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')
        lines = 1 + (sub is not None) + (sub2 is not None)
        cy = y + ry * 2 + (h - ry * 2) / 2
        top = cy - (lines - 1) * 9 + 4
        self.text(x + w / 2, top, title_s, title_cls, 13.5, 700, "middle")
        if sub:
            self.text(x + w / 2, top + 18, sub, "muted", 11.5, anchor="middle")
        if sub2:
            self.text(x + w / 2, top + 35, sub2, "muted", 11.5, anchor="middle")

    def header(self, title_s, sub_s):
        self.text(24, 34, title_s, size=21.5, weight=700)
        self.text(24, 56, sub_s, "muted", size=13.5)

    def save(self):
        os.makedirs(ROOT, exist_ok=True)
        body = "\n".join(self.el)
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" '
            f'height="{self.h}" role="img" aria-label="{html.escape(self.label)}" xml:space="preserve">\n'
            f"<style>{STYLE}</style>\n{DEFS}\n"
            f'<rect width="{self.w}" height="{self.h}" fill="#ffffff"/>\n{body}\n</svg>\n'
        )
        out = os.path.join(ROOT, self.name)
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(svg)
        print(out)


def label(f, x, y, value, cls="muted", size=12):
    f.text(x, y, value, cls, size, anchor="middle")


def table_row(f, x, y, columns, values, highlights=(), hl_cls="cell-new"):
    width = sum(cw for _, cw in columns)
    f.rect(x, y, width, 28, "panel", rx=0)
    f.rect(x, y + 28, width, 34, "box", rx=0)
    left = x
    for idx, ((field, cw), value) in enumerate(zip(columns, values, strict=True)):
        if idx in highlights:
            f.rect(left, y + 28, cw, 34, hl_cls, rx=0)
        if idx:
            f.path(f"M{left},{y} V{y + 62}", "ln-dash", arrow=False)
        f.mono(left + 10, y + 19, field, "muted", 12, 600)
        f.mono(left + 10, y + 50, value, size=13)
        left += cw


def fig_00_crawl_overview():
    f = Fig("00-crawl-overview.svg", 1030, 184,
            "The blog archive starts a crawl. Each host has a queue and allows one active fetch by default. The crawler saves the raw page, then reads the saved copy to extract text for search and discover more links. Pages due for a revisit return to their host queue.")
    stages = (
        (85, "Starting links", "Blog archive"),
        (255, "Pages to visit", "One queue per host"),
        (425, "Fetch a page", "1 active per host by default"),
        (596, "Save a copy", "Raw HTML"),
        (769, "Extract text and links", "Read the saved copy"),
        (950, "Send to search", "Article text"),
    )
    for x, label_text, detail in stages:
        f.text(x, 39, label_text, size=16, weight=650, anchor="middle")
        f.text(x, 60, detail, "muted", 14, anchor="middle")
        f.circle(x, 79, 4, "box-ok")
    for (start, _, _), (end, _, _) in zip(stages, stages[1:]):
        f.path(f"M{start + 7} 79 H{end - 7}", "ln-ok")

    f.path("M769 87 V127 H255 V87", "ln-new")
    f.text(512, 117, "Discovered links · 100 from the blog archive", "newt", 15, anchor="middle")
    f.text(43, 161, "Pages due for a revisit", "newt", 15)
    f.path("M211 156 H255 V127", "ln-new", arrow=False)
    f.circle(255, 127, 3, "box-new")
    f.save()


# ---------------------------------------------------------------------------
# 01: Trap vs Invariant
# ---------------------------------------------------------------------------
def fig_01_trap_vs_invariant():
    f = Fig("01-trap-vs-invariant.svg", 1180, 366,
            "A shared URL queue floods blog.syseng.example with 100 concurrent requests; one host owner serializes syseng while keeping workers busy on godb and graphql docs")
    f.header("Why a shared URL queue floods an engineering blog",
             "blog.syseng.example archive index links to 100 articles; 100 idle crawl workers are waiting")

    f.rect(24, 74, 548, 272, "panel", rx=10)
    f.text(42, 99, "TRAP · SHARED FIFO QUEUE", "band")
    f.step(552, 94, 1)

    f.queue_pipe(42, 134, 214, 34, ["p1", "p2", "p3", "...", "p100"], "100 syseng posts in one shared queue")
    for i, (wx, wy, wt) in enumerate(((42, 200, "W1"), (100, 200, "W2"), (158, 200, "W3"), (216, 200, "W100"))):
        f.rect(wx, wy, 48, 28, "box", rx=14)
        f.mono(wx + 24, wy + 18, wt, "", 11, 600, "middle")
        src_x = 64 + i * 50
        f.path(f"M{src_x},168 V200", "ln-grey")
        f.path(f"M{wx + 24},228 V246 H312 V190 H374", "ln-hl", arrow=(i == 0))

    f.circle(464, 190, 74, "tint-hl")
    f.circle(464, 190, 58, "box-hl")
    f.text(464, 174, "100× burst", "hlt", 18, 700, "middle")
    f.mono(464, 194, "blog.syseng", "hlt", 11.5, 600, "middle")
    f.text(464, 213, "HTTP 429 / ban", "muted", 11.5, anchor="middle")

    f.text(42, 326, "Workers see distinct URLs and have no shared host state.", "muted", 12.5)

    f.rect(596, 74, 560, 272, "panel", rx=10)
    f.text(614, 99, "INVARIANT · ONE OWNER PER HOST (SHARD 14)", "band")
    f.step(1136, 94, 2)

    f.db_cylinder(614, 128, 174, 120, "Shard 14", "Owns blog.syseng", "tint-ok", "okt", "99 syseng URLs wait")
    f.step(622, 136, 3)

    f.clock_badge(778, 138, 15, "tint-ok", "#66765c")
    f.mono(798, 134, "10:00:05.5", "okt", 11, 600)

    f.path("M788,166 H850", "ln-ok")
    f.pill(850, 152, 126, 28, "W1 · lease L9", "pill-ok", "okt", 11.5)
    f.path("M976,166 H1014", "ln-ok")
    f.circle(1072, 166, 44, "tint-ok")
    f.text(1072, 161, "1 GET", "okt", 14, 700, "middle")
    f.mono(1072, 178, "blog.syseng", "muted", 10.5, anchor="middle")

    f.path("M788,208 H850", "ln-grey")
    f.pill(850, 194, 126, 28, "W2 · godb", "pill", "", 11.5)
    f.path("M788,236 H818 V248 H850", "ln-grey")
    f.pill(850, 234, 126, 28, "W3 · graphql", "pill", "", 11.5)

    f.path("M976,208 H998 V238 H1018", "ln-grey")
    f.path("M976,248 H1018", "ln-grey")
    f.worker_stack(1018, 224, 114, 48, "Other hosts", "fleet stays busy", cls="box")

    f.text(614, 326, "Politeness stays strict per host while fleet throughput scales.", "muted", 12.5)
    f.save()


# ---------------------------------------------------------------------------
# 02: Sizing & Hardware Drivers
# ---------------------------------------------------------------------------
def fig_02_sizing():
    f = Fig("02-sizing.svg", 980, 140,
            "Monthly attempts determine fetches per second. Known URL count determines bytes stored.")
    f.path("M26 70 H954", "ln-dash", arrow=False)

    for number, y, heading, amount, operation, result, tone in (
        (1, 40, "Fetch traffic", "10B attempts/month", "÷ 2.6M s/month", "≈ 4,000 attempts/s", "ok"),
        (2, 102, "URL state", "50B known URLs", "× 200 B/URL", "10 TB logical", "new"),
    ):
        f.step(31, y - 5, number)
        f.text(50, y, heading, size=17, weight=650)
        f.mono(248, y, amount, size=16)
        f.text(549, y - 8, operation, "muted", 14, anchor="middle")
        f.path(f"M443 {y + 1} H655", f"ln-{tone}")
        f.mono(677, y, result, "okt" if number == 1 else "newt", 16, 650)
    f.save()


# ---------------------------------------------------------------------------
# 03a: Minimal Baseline Architecture (5 components)
# ---------------------------------------------------------------------------
def fig_03_baseline_architecture():
    f = Fig("03-baseline-architecture.svg", 1120, 294,
            "Minimal five-component baseline crawler: Seed and Policy API feeds a Frontier that leases URLs to Fetch Workers, saves raw HTML to a Raw Page Store, and parses text for Search while looping discovered links back to the Frontier")
    f.header("Minimal baseline crawler: five components on the core loop",
             "Olive = main crawl path · slate = host ownership & link-discovery feedback · no sharding or packing yet")

    f.node(24, 76, 184, 44, "Seed & Policy API", "POST /seeds · PUT /policy", "box")
    f.path("M116,120 V150", "ln-grey")
    f.text(126, 140, "seeds · rules", "muted", 11)

    f.rect(368, 76, 168, 44, "box", rx=22)
    f.text(452, 95, "Tech Sites", "", 13.5, 700, "middle")
    f.mono(452, 112, "blog.syseng.example", "muted", 11, anchor="middle")

    f.db_cylinder(24, 150, 184, 76, "Frontier", "URL state + host queue", "tint-new", "newt")
    f.pill(34, 234, 114, 22, "1 active / host", "pill-new", "newt", 10.5)

    f.worker_stack(368, 158, 160, 64, "Fetch Workers", "HTTP GET · robots", None, "box")

    f.path("M208,178 H364", "ln-ok")
    label(f, 286, 169, "Lease (URL, ETag)", "okt", 11.5)
    f.step(286, 146, 1)

    f.path("M364,204 H208", "ln-new")
    label(f, 286, 220, "FetchDone (status, ETag)", "newt", 11)

    f.path("M432,154 V120", "ln-ok")
    f.path("M468,120 V154", "ln-grey")
    f.text(422, 142, "GET", "okt", 11.5, 650, "end")
    f.text(478, 142, "200 HTML", "muted", 11.5)
    f.step(382, 138, 2)

    f.db_cylinder(608, 150, 164, 76, "Raw Page Store", "30-day raw HTML", "tint-ok", "okt")
    f.path("M536,188 H606", "ln-ok")
    label(f, 571, 178, "save copy", "okt", 11.5)
    f.step(571, 154, 3)

    f.worker_stack(828, 158, 136, 64, "Parser", "Text + links", None, "box")
    f.path("M772,188 H824", "ln-ok")
    label(f, 798, 178, "read", "okt", 11.5)
    f.step(840, 158, 4)

    f.node(1008, 164, 88, 52, "Search", "Text out", "box")
    f.path("M972,188 H1008", "ln-ok")

    f.path("M896,222 V268 H182 V226", "ln-new")
    label(f, 540, 261, "Discovered links (queued back on Frontier)", "newt", 12)
    f.save()


# ---------------------------------------------------------------------------
# 03: Master High-Level Architecture (Synthesis)
# ---------------------------------------------------------------------------
def fig_03_architecture():
    f = Fig("03-architecture.svg", 1180, 654,
            "End-to-end crawler architecture with control plane, frontier shards, fetch/browser pools, octagonal egress proxy, WARC archive, and Kafka logs")
    f.header("Full crawler architecture: control plane, crawl path, and async parsing loop",
             "Cylinders = durable stores · stacked cards = worker pools · octagon = egress fence · segmented bars = Kafka logs")

    f.rect(24, 72, 1132, 102, "panel", rx=10)
    f.text(42, 94, "CONTROL PLANE", "band")
    f.step(1136, 92, 1)

    f.node(42, 108, 224, 48, "Seed & Policy API", "POST /seeds · PUT /policy", "box")
    f.db_cylinder(422, 98, 264, 64, "Control SQL", "shard_assignment · host_policy", "box")
    f.node(846, 108, 290, 48, "Shard Coordinator", "Partition leases · epoch fencing", "box")

    f.path("M266,132 H422", "ln-grey")
    label(f, 344, 124, "policy writes")
    f.path("M846,132 H686", "ln-grey")
    label(f, 766, 124, "CAS epoch")

    f.rect(24, 218, 1132, 226, "panel", rx=10)
    f.text(286, 238, "DATA PLANE · CRAWL & ARCHIVE PATH", "band")

    f.path("M106,156 V254", "ln-grey")
    f.text(116, 198, "seeds / sitemaps", "muted", 12)
    f.path("M554,162 V196 H214 V254", "ln-dash")
    label(f, 384, 189, "policy snapshots + ownership epoch", "muted", 12)

    f.db_cylinder(42, 254, 224, 98, "Frontier Shard (14)", "RocksDB + 3× Raft + Outbox", "tint-new", "newt", "Mercator queues + ready heap")
    f.step(52, 260, 2)

    f.worker_stack(332, 264, 192, 78, "Fetch / Browser Pool", "HTTP (~35 vCPU @ 60%)", "Headless JS (~1,400 vCPU)", "box")
    f.step(344, 264, 3)

    f.octagon(604, 258, 220, 86, "Egress Proxy + DNS", "Local async DNS · SSRF block", "Lease deadline · shared-IP cap", "tint-hl", "hlt", cut=15)
    f.step(620, 258, 4)

    f.circle(1024, 301, 60, "box")
    f.text(1024, 290, "Tech Sites", "", 13.5, 700, "middle")
    f.mono(1024, 308, "blog.syseng", "muted", 11.5, anchor="middle")
    f.mono(1024, 324, "docs.godb", "muted", 11.5, anchor="middle")

    f.path("M266,286 H332", "ln-new")
    label(f, 299, 277, "Lease", "newt", 12)
    f.path("M332,320 H266", "ln-new")
    label(f, 299, 336, "FetchDone", "newt", 12)

    f.path("M532,301 H604", "ln-grey")
    label(f, 568, 292, "HTTP")
    f.path("M824,301 H964", "ln-grey")
    label(f, 894, 292, "validated IP")

    f.worker_stack(452, 366, 210, 48, "Archive Packer", "40K pages → 1 GB WARC", None, "box")
    f.step(464, 366, 5)
    f.db_cylinder(776, 356, 232, 64, "Object Storage (WARC)", "Immutable gzipped byte ranges", "tint-ok", "okt")

    f.path("M408,342 V390 H452", "ln-grey")
    f.text(396, 382, "HTML body", "muted", 12, anchor="end")
    f.path("M670,390 H776", "ln-ok")
    label(f, 723, 381, "PUT 1 GB", "okt", 12)

    f.path("M558,414 V434 H208 V352", "ln-ok")
    label(f, 384, 429, "ArchiveReady (object_key, offset, length, epoch)", "okt", 12)

    f.rect(24, 466, 1132, 134, "panel", rx=10)
    f.text(42, 488, "ASYNC PARSING, DEDUPLICATION & SEARCH HANDOFF", "band")

    f.kafka_log(42, 512, 224, 58, "Kafka · page.fetched", "Outbox pointer event", accent="ok")
    f.worker_stack(340, 514, 236, 56, "Parser & Dedup Fleet", "WARC range · LRU · SimHash", None, "box")
    f.step(352, 514, 6)
    f.kafka_log(656, 512, 218, 58, "Kafka · page.indexable", "Canonical extracted text", accent="grey")
    f.worker_stack(944, 514, 186, 56, "Search Indexer", "Independent consumer", None, "box")

    f.path("M112,352 V512", "ln-ok")
    f.text(122, 458, "outbox relay", "okt", 12)

    f.path("M266,541 H340", "ln-grey")
    f.path("M584,541 H656", "ln-grey")
    f.path("M874,541 H944", "ln-grey")

    f.path("M526,506 V480 H892 V420", "ln-dash-ok")
    label(f, 756, 476, "byte-range read from WARC", "okt", 11.5)

    f.path("M458,570 V628 H12 V304 H42", "ln-new")
    label(f, 236, 620, "Kafka · url.discovered (canonical URLs after parser LRU filter)", "newt", 12)
    f.save()


# ---------------------------------------------------------------------------
# 04: One HTTP Visit Sequence Diagram
# ---------------------------------------------------------------------------
def fig_04_crawl_lifecycle():
    f = Fig("04-crawl-lifecycle.svg", 1180, 574,
            "Sequence of one fetch to blog.syseng.example/posts/raft-leases: lease, egress check, FetchDone cooldown, WARC archive commit, and atomic outbox write")
    f.header("Lifecycle of one fetch (blog.syseng.example/posts/raft-leases)",
             "Host lease releases immediately after network I/O (10:00:00.5); URL and outbox commit only after WARC bytes are durable")

    f.db_cylinder(40, 68, 184, 50, "Shard 14 (Frontier)", None, "tint-new", "newt")
    f.worker_stack(274, 76, 178, 38, "HTTP Worker", None, None, "box")
    f.octagon(504, 74, 192, 42, "Egress Proxy", None, None, "tint-hl", "hlt", cut=11)
    f.rect(734, 74, 180, 42, "box", rx=21)
    f.text(824, 99, "blog.syseng", "", 13.5, 650, "middle")
    f.db_cylinder(952, 68, 190, 50, "Packer / WARC", None, "tint-ok", "okt")

    for x in (132, 366, 600, 824, 1046):
        f.path(f"M{x},118 V486", "ln-dash", arrow=False)

    f.path("M132,152 H366", "ln")
    f.rect(144, 124, 210, 22, "box", rx=4)
    label(f, 249, 139, "Lease(L9, a19, epoch=7, \"v3\")", "", 11.5)
    f.step(106, 152, 1)

    f.path("M366,194 H600", "ln")
    f.rect(372, 166, 222, 22, "box", rx=4)
    label(f, 483, 181, "GET /posts/raft-leases · ETag \"v3\"", "", 11.5)
    f.step(342, 194, 2)

    f.octagon(492, 204, 216, 28, "Check IP, robots, deadline", None, None, "tint-hl", "hlt", cut=8)

    f.path("M600,262 H824", "ln-grey")
    f.rect(624, 236, 176, 20, "box", rx=4)
    label(f, 712, 250, "GET (validated public IP)", "muted", 11.5)

    f.path("M824,300 H366", "ln-grey")
    f.rect(470, 274, 250, 20, "box", rx=4)
    label(f, 595, 288, "200 OK · ETag \"v4\" · 50 KB · 0.5 s", "muted", 12)

    f.path("M366,340 H132", "ln-new")
    f.rect(152, 312, 194, 22, "box", rx=4)
    label(f, 249, 327, "FetchDone(L9, a19, 0.5 s)", "newt", 11.5)
    f.step(390, 340, 3)

    f.bar_rect(24, 354, 284, 52, accent="new", rx=6)
    f.clock_badge(52, 380, 14, "tint-new", "#596d7d")
    f.text(76, 376, "Host ready at 10:00:05.5", "newt", 13, 700)
    f.text(76, 395, "10 × 0.5 s cooldown · URL awaits WARC", "muted", 11.5)

    f.path("M366,390 H1046", "ln-grey")
    f.rect(488, 362, 448, 22, "box", rx=4)
    label(f, 712, 377, "Stream HTML for attempt a19 (packer seals at 1 GB or 30 s age limit)", "muted", 11.5)

    f.path("M1046,450 H132", "ln-ok")
    f.rect(342, 418, 514, 26, "box", rx=4)
    label(f, 599, 436, "ArchiveReady(a19, epoch=7, crawl-0042.warc.gz, off=100 MB, len=25 KB)", "okt", 12)
    f.step(106, 450, 4)

    f.bar_rect(24, 498, 1132, 56, accent="ok", rx=6)
    f.text(44, 522, "Single Raft + RocksDB commit on Shard 14", "okt", 14, 700)
    f.mono(44, 542, "Verify a19 current & epoch==7  →  URL state=scheduled, next_visit_at=16:00  +  Due entry  +  Outbox(page.fetched)", "", 12.5)
    f.save()


# ---------------------------------------------------------------------------
# 05: URL Canonicalization
# ---------------------------------------------------------------------------
def fig_05_url_canonicalization():
    f = Fig("05-url-canonicalization.svg", 1180, 344,
            "Three URL variants for the Raft leases post collapse through a normalization funnel into one canonical URL and one contiguous host range on Shard 14")
    f.header("Canonicalization and host-based shard routing",
             "Multiple surface spellings collapse through one normalizer into a single contiguous host range on Shard 14")

    f.rect(24, 78, 444, 126, "panel", rx=8)
    f.text(40, 100, "DISCOVERED VARIANTS (HN, RSS, BLOG INDEX)", "band")
    f.mono(40, 127, "https://BLOG.syseng.example:443/posts/raft-leases?utm_source=hn", "", 11)
    f.mono(40, 156, "https://blog.syseng.example/posts/raft-leases#comments", "", 11)
    f.mono(40, 185, "/posts/raft-leases   (relative link on homepage)", "muted", 11)

    f.poly([(468, 84), (586, 114), (586, 168), (468, 198)], "tint-new")
    f.text(520, 138, "Normalize", "newt", 13, 700, "middle")
    f.text(520, 155, "drop port,", "muted", 10.5, anchor="middle")
    f.text(520, 168, "#frag, utm_*", "muted", 10.5, anchor="middle")
    f.step(482, 86, 1)

    f.path("M586,141 H624", "ln-new")
    f.rect(624, 112, 316, 58, "box-new", rx=29)
    f.text(782, 134, "One canonical URL", "newt", 13, 700, "middle")
    f.mono(782, 153, "https://blog.syseng.example/posts/raft-leases", "", 11, anchor="middle")

    f.path("M940,141 H986", "ln-grey")
    f.circle(1058, 141, 66, "box")
    f.step(1004, 88, 2)
    f.text(1058, 127, "hash(host)", "", 13, 700, "middle")
    f.mono(1058, 147, "p14 → Shard 14", "newt", 12, 600, "middle")
    f.text(1058, 166, "whole host moves", "muted", 10.5, anchor="middle")

    f.path("M1058,207 V266 H852", "ln-ok")
    f.step(36, 232, 3)
    f.text(56, 237, "Contiguous RocksDB range on Shard 14  ·  KEY = (host, url_hash)", "okt", 14, 700)

    segs = (
        (24, 146, "... earlier hosts", "panel", "muted"),
        (170, 200, "(syseng, h01)  /", "box", ""),
        (370, 282, "(syseng, h42)  /posts/raft-leases", "cell-ok", "okt"),
        (652, 200, "(syseng, h99)  /rfc", "box", ""),
    )
    for sx, sw, st, sc, tc in segs:
        f.rect(sx, 248, sw, 42, sc, rx=0)
        f.mono(sx + sw / 2, 274, st, tc, 11.5, 600 if tc == "okt" else None, "middle")
    f.text(24, 314, "Adjacent keys speed up host prefix compression and partition splits; full canonical_url breaks hash collisions.", "muted", 12)
    f.text(874, 290, "All syseng rows sit", "", 12.5, 650)
    f.text(874, 308, "side by side on SSD.", "muted", 12.5)
    f.save()


# ---------------------------------------------------------------------------
# 06: Control SQL + Shard 14 RocksDB Scheduling State
# ---------------------------------------------------------------------------
def fig_06_shard_state_layout():
    f = Fig("06-shard-state-layout.svg", 1180, 616,
            "Control SQL ownership and policy tables paired with the four RocksDB scheduling column families on Shard 14")
    f.header("Durable scheduling state: Control SQL and Shard 14 RocksDB (3× Raft)",
             "Control SQL maps hosts to shards; Shard 14 keeps four ordered column families with tinted cells marking the governing key or timestamp")

    f.step(36, 86, 1)
    f.text(56, 91, "Control SQL (strong CAS for ownership and operator overrides)", size=14.5, weight=700)
    f.text(24, 114, "shard_assignment", "muted", 11.5, 650)
    f.text(606, 114, "host_policy", "muted", 11.5, 650)

    table_row(f, 24, 122,
              (("PK · part", 104), ("owner", 116), ("region", 104), ("epoch", 78), ("valid_until", 148)),
              ("p14", "Shard 14", "us-east", "7", "10:01:00"), (3,), "cell-new")
    table_row(f, 606, 122,
              (("PK · host", 216), ("blocked", 96), ("max_active", 118), ("delay_floor", 120)),
              ("blog.syseng.example", "false", "1", "1 s"), ())

    records = (
        ("Host record on Shard 14 (politeness owner)",
         (("KEY · host", 290), ("lease_id / expiry", 220), ("owner_epoch", 150), ("next_allowed_at", 472)),
         ("blog.syseng.example", "—  /  —", "7", "10:00:05.5   (blocks any syseng URL)"), (3,), "cell-new"),
        ("URL record on Shard 14 (freshness + saved page reference)",
         (("KEY · (host, hash)", 252), ("path · attempt", 232), ("ETag", 74), ("last / next visit", 174), ("state · saved page ref", 400)),
         ("blog.syseng.example · h42", "/posts/raft-leases · a19", '"v4"', "10:00  /  16:00", "scheduled · page_ref (30-day store)"), (3,), "cell-new"),
        ("Priority due index (time-ordered per tier: avoids priority inversion)",
         (("KEY · priority", 174), ("KEY · due_at", 174), ("KEY · url_key", 474), ("role", 310)),
         ("high", "16:00", "blog.syseng.example · h42", "O(1) seek per priority tier"), (0, 1), "cell-new"),
        ("Per-host SSD overflow (isolates noisy hosts when RAM queue is full)",
         (("KEY · host", 268), ("KEY · priority · due_at", 272), ("KEY · url_hash", 222), ("why separate?", 370)),
         ("git.forge.example", "normal · 10:00", "h99104", "Read only when forge RAM drains"), (0,), "cell-hl"),
    )

    for idx, (name, cols, values, highlights, hl_cls) in enumerate(records, 2):
        y = 216 + (idx - 2) * 98
        f.step(36, y, idx)
        f.text(56, y + 5, name, size=14.5, weight=700)
        table_row(f, 24, y + 14, cols, values, highlights, hl_cls)
    f.save()


# ---------------------------------------------------------------------------
# 07: Packed WARC Archive & Transactional Outbox Handoff
# ---------------------------------------------------------------------------
def fig_07_archive_and_outbox():
    f = Fig("07-archive-and-outbox.svg", 1180, 468,
            "Packed 1 GB WARC object storage with byte-range reads paired with decoupled host release and Shard 14's atomic Raft outbox relay to Kafka")
    f.header("Packed 1 GB WARC storage and atomic outbox handoff",
             "Batching 40,000 gzipped pages cuts PUT fees from $50K to $1.25/mo; the shard outbox publishes page.fetched without split state")

    # Band A: WARC archive layout
    f.rect(24, 72, 1132, 198, "panel", rx=10)
    f.step(44, 94, 1)
    f.text(64, 99, "PACKED 1 GB WARC OBJECT (40,000 INDEPENDENTLY GZIPPED MEMBERS)", "band")
    f.pill(742, 82, 186, 24, "$50K → $1.25/mo PUTs", "pill-ok", "okt", 11)
    f.pill(940, 82, 198, 24, "Seal: 1 GB or 30 s cap", "pill-new", "newt", 11)

    table_row(f, 42, 114,
              (("object_key", 320), ("byte_offset", 190), ("record_length", 200), ("expires_at", 386)),
              ("crawl-0042.warc.gz", "100 MB", "25 KB", "30 days after write (replay horizon)"), (1, 2), "cell-ok")

    f.rect(42, 190, 1096, 24, "box", rx=12)
    f.rect(248, 190, 34, 24, "cell-ok", rx=0)
    f.text(140, 206, "0 .. 100 MB", "muted", 11.5, anchor="middle")
    f.text(720, 206, "Remaining compressed WARC members up to 1 GB", "muted", 11.5, anchor="middle")
    f.path("M452,176 V184 H265 V190", "ln-ok")
    f.path("M248,214 L344,226", "ln-dash-ok", arrow=False)
    f.path("M282,214 L824,226", "ln-dash-ok", arrow=False)

    f.bar_rect(344, 226, 480, 34, accent="ok", rx=6)
    f.text(360, 247, "Single-article read:", "okt", 12, 700)
    f.mono(496, 247, "HTTP Range: bytes=100000000-100024999", "", 11.5)

    # Band B: Decoupled FetchDone + Atomic Outbox CF -> Kafka
    f.rect(24, 286, 1132, 166, "panel", rx=10)
    f.text(42, 308, "DECOUPLED COMPLETION & TRANSACTIONAL OUTBOX ON SHARD 14", "band")

    f.bar_rect(42, 324, 232, 112, accent="new", rx=6)
    f.step(54, 324, 2)
    f.text(68, 348, "Step A · FetchDone (0.5 s)", "newt", 13, 700)
    f.text(58, 370, "Clear host lease immediately", "", 12)
    f.mono(58, 389, "next_allowed_at = +5 s", "newt", 11.5, 600)
    f.text(58, 409, "URL → awaiting_archive", "muted", 11.5)
    f.text(58, 425, "(packer can buffer 30 s)", "muted", 11)

    f.path("M274,380 H322", "ln-ok")
    label(f, 298, 368, "WARC", "okt", 11)
    label(f, 298, 396, "durable", "okt", 11)

    f.bar_rect(322, 324, 386, 112, accent="ok", rx=6)
    f.step(334, 324, 3)
    f.text(348, 348, "Step B · ArchiveReady (1 Raft + RocksDB batch)", "okt", 13, 700)
    f.mono(338, 372, "1. URL row   → scheduled + WARC pointer", "", 11.5)
    f.mono(338, 392, "2. Due index → next_visit_at = 16:00", "", 11.5)
    f.mono(338, 412, "3. Outbox CF → seq 9041 · h42/a19 (pending)", "okt", 11.5, 600)
    f.text(338, 428, "All three commit or roll back together", "muted", 11)

    f.path("M708,380 H778", "ln-ok")
    label(f, 743, 368, "async", "okt", 11)
    label(f, 743, 396, "relay", "okt", 11)

    f.kafka_log(778, 330, 214, 58, "Kafka · page.fetched", "Pointer event (replayable)", accent="ok")
    f.path("M992,359 H1026", "ln-grey")
    f.worker_stack(1026, 338, 112, 50, "Parsers", "Range read", None, "box")

    f.pill(778, 402, 360, 26, "Relay ack → RocksDB DeleteRange (no LSM tombstones)", "pill-ok", "okt", 11)
    f.save()


# ---------------------------------------------------------------------------
# 08: Mercator Frontier
# ---------------------------------------------------------------------------
def fig_08_mercator_frontier():
    f = Fig("08-mercator-frontier.svg", 1180, 488,
            "Mercator frontier uses slotted priority front queues, a circular biased selector, per-host back queues with SSD overflow, and a circular binary min-heap")
    f.header("Mercator frontier inside Shard 14 at 10:00:01",
             "Slotted front queues pick priority; per-host pipes isolate politeness; the binary min-heap pops the earliest ready host")

    f.rect(24, 74, 346, 354, "panel", rx=10)
    f.text(42, 98, "1. PRIORITY (FRONT QUEUES)", "band")
    f.step(350, 94, 1)

    f.queue_pipe(42, 134, 198, 34, ["syseng", "status", "rfc"], "F1 · Urgent (weight 3)", accent="ink")
    f.queue_pipe(42, 206, 198, 34, ["godb", "gql", "notes"], "F2 · Normal (weight 1)")
    f.queue_pipe(42, 278, 198, 34, ["arch", "old", "wiki"], "F3 · Low (best-effort)")

    f.circle(312, 223, 38, "box-ink")
    f.text(312, 217, "3 : 1", "", 15, 700, "middle")
    f.text(312, 235, "selector", "muted", 11, anchor="middle")

    f.path("M240,151 H258 V204 H276", "ln")
    f.path("M240,223 H274", "ln-grey")
    f.path("M240,295 H258 V242 H276", "ln-grey")

    f.text(42, 358, "Drained from SSD priority due index.", "muted", 12)
    f.text(42, 378, "3 urgent turns per 1 normal turn", "muted", 12)
    f.text(42, 396, "prevents normal-tier starvation.", "muted", 12)

    f.rect(396, 74, 404, 354, "panel", rx=10)
    f.text(414, 98, "2. POLITENESS (PER-HOST PIPES)", "band")
    f.step(780, 94, 2)

    f.path("M350,223 H414", "ln-grey")
    label(f, 382, 213, "route", "muted", 11.5)

    f.queue_pipe(414, 130, 264, 34, ["/inc-42", "/raft", "/index"], "B1 · blog.syseng.example (High)", accent="hl")
    f.clock_badge(706, 147, 13, "tint-hl", "#775645")
    f.mono(726, 144, "WAIT", "hlt", 11, 700)
    f.mono(726, 158, "10:00:05.5", "muted", 10.5)

    f.queue_pipe(414, 206, 264, 34, ["/lsm", "/wal", "/mvcc"], "B2 · docs.godb.example (Normal)", accent="ok")
    f.pill(690, 210, 94, 26, "READY 01.0", "pill-ok", "okt", 10.5)

    f.queue_pipe(414, 282, 264, 34, ["/explr", "/types", "···"], "B3 · docs.graphql.example")
    f.pill(690, 286, 94, 26, "LEASED", "pill", "muted", 10.5)

    f.path("M476,326 V374 H526", "ln-hl")
    f.text(414, 354, "Cap 1K", "hlt", 11, 650)
    f.text(414, 368, "in RAM", "muted", 11)
    f.db_cylinder(526, 336, 256, 76, "Per-host SSD Overflow", "git.forge.example spills here", "box", "", "never blocks syseng or godb")

    f.rect(826, 74, 330, 354, "panel", rx=10)
    f.text(844, 98, "3. READY-HOST MIN-HEAP", "band")
    f.step(1136, 94, 3)

    f.path("M990,174 L916,252", "ln-grey", arrow=False)
    f.path("M990,174 L1066,252", "ln-grey", arrow=False)

    f.circle(990, 166, 48, "tint-ok")
    f.text(990, 156, "godb", "okt", 14, 700, "middle")
    f.mono(990, 173, "10:00:01.0", "okt", 11.5, 600, "middle")
    f.text(990, 190, "≤ now · POP", "muted", 10.5, anchor="middle")

    f.path("M784,223 H810 V166 H942", "ln-ok")

    f.circle(916, 266, 44, "tint-hl")
    f.text(916, 258, "syseng", "hlt", 13.5, 700, "middle")
    f.mono(916, 274, "10:00:05.5", "hlt", 11, 600, "middle")
    f.text(916, 290, "wait 4.5 s", "muted", 10.5, anchor="middle")

    f.circle(1066, 266, 44, "box")
    f.text(1066, 258, "compiler", "", 13, 650, "middle")
    f.mono(1066, 274, "10:00:08.2", "muted", 11, anchor="middle")
    f.text(1066, 290, "wait 7.2 s", "muted", 10.5, anchor="middle")

    f.path("M1038,166 H1142 V368 H1114", "ln-ok")
    f.worker_stack(858, 344, 248, 56, "Lease → Idle Worker", "godb runs now · B2 refills from F1–F3", "Re-insert on FetchDone", "box")

    f.text(24, 462, "Cooldown rule on FetchDone:  next_allowed_at = fetch_end + max(1 s floor, 10 × fetch_time, configured delay, Retry-After)", "muted", 13)
    f.save()


# ---------------------------------------------------------------------------
# 09: Tapering URL Dedup Funnel + SimHash 6-Block Ribbon
# ---------------------------------------------------------------------------
def fig_09_dedup_and_simhash():
    f = Fig("09-dedup-and-simhash.svg", 1180, 566,
            "A tapering URL deduplication funnel drops 160K/s repeats in an LRU cache before RocksDB Bloom filters; 6-block SimHash catches a syndicated Raft post")
    f.header("Two-layer deduplication: 200K links/s funnel and 64-bit SimHash",
             "Volume tapers physically through RAM LRU and Bloom stages; 6-block SimHash shrinks 50B docs to ~12 candidates")

    f.rect(24, 72, 1132, 206, "panel", rx=10)
    f.text(42, 95, "A. URL DEDUPLICATION FUNNEL (200,000 CANDIDATE LINKS/S)", "band")

    f.worker_stack(42, 128, 134, 72, "Parser output", "200K links/s", "80–95% repeat", "box")
    f.path("M184,160 H224", "ln")

    f.poly([(224, 102), (476, 128), (476, 192), (224, 218)], "tint-ok")
    f.step(236, 106, 1)
    f.text(350, 149, "Hot-URL LRU Cache", "okt", 14, 700, "middle")
    f.text(350, 168, "RAM (Zipf nav / blog indexes)", "muted", 11.5, anchor="middle")
    f.text(350, 185, "Drops ~160K/s locally (80%)", "okt", 11.5, 650, "middle")

    f.path("M350,206 V242", "ln-ok")
    f.pill(258, 242, 184, 24, "160K/s dropped in RAM", "pill-ok", "okt", 11)

    f.path("M476,160 H538", "ln")
    label(f, 507, 150, "~40K/s", "", 12)

    f.poly([(538, 128), (796, 141), (796, 179), (538, 192)], "tint-new")
    f.step(550, 130, 2)
    f.text(667, 156, "Per-file Bloom filters", "newt", 13, 700, "middle")
    f.text(667, 173, "Negative → skip that file", "muted", 11.5, anchor="middle")

    f.path("M667,186 V242", "ln-new")
    f.pill(548, 242, 238, 24, "~20K/s new URLs to add", "pill-new", "newt", 11)

    f.path("M796,160 H878", "ln-hl")
    label(f, 837, 150, "~20.2K/s", "hlt", 11.5)
    f.db_cylinder(878, 114, 256, 94, "RocksDB Exact Key Check", "~20K/s cold repeats + ~200/s FP", "tint-hl", "hlt", "SSD reads depend on cache hits")

    f.text(878, 254, "Never drop on Bloom positive alone.", "muted", 12)

    f.rect(24, 294, 1132, 256, "panel", rx=10)
    f.text(42, 317, "B. CONTENT DEDUPLICATION: EXACT HASH + 64-BIT SIMHASH (SYSENG VS DEVNEWS REPRINT)", "band")

    f.node(42, 336, 186, 46, "Strip HTML chrome", "Drop nav, sidebars, ads", "box")
    f.step(54, 336, 3)
    f.path("M228,359 H266", "ln-grey")
    f.node(266, 336, 206, 46, "Exact SHA-256 text", "Catches verbatim mirrors", "box")
    f.path("M472,359 H510", "ln-grey")
    f.node(510, 336, 232, 46, "64-bit SimHash (shingles)", "Similar text → ≤ 3 bits differ", "box-new", title_cls="newt")
    f.path("M742,359 H780", "ln-grey")
    f.node(780, 336, 356, 46, "Group duplicate · still extract links", "Link devnews copy to syseng; keep outbound links", "box")

    table_row(f, 42, 402,
              (("Article", 162), ("Block 1", 118), ("Block 2", 118), ("Block 3", 118), ("Block 4", 118), ("Block 5", 118), ("Block 6", 118)),
              ("syseng post", "10110100110", "10010011010", "01111001011", "10000110101", "10100011110", "100101111"), (2, 4, 5, 6), "cell-new")
    f.rect(42, 464, 870, 32, "box", rx=0)
    for cx in (204, 322, 440, 558, 676, 794):
        f.path(f"M{cx},464 V496", "ln-dash", arrow=False)
    vals = (
        (52, "devnews copy", ""),
        (214, "10110101110", "hlt"),
        (332, "10010011010", "newt"),
        (450, "01111001001", "hlt"),
        (568, "10000110101", "newt"),
        (686, "10100011110", "newt"),
        (804, "100101111", "newt"),
    )
    for x, v, c in vals:
        f.mono(x, 485, v, c, 12)
    f.step(922, 412, 4)

    f.rect(934, 402, 202, 94, "box", rx=6)
    f.text(948, 422, "Avg candidates (50B docs)", "muted", 11.5, 700)
    f.text(948, 442, "4×16b chunks", "muted", 10.5)
    f.mono(1122, 442, "~770K", "hlt", 11, 700, "end")
    f.rect(948, 447, 174, 10, "cell-hl", rx=2)
    f.text(948, 474, "6-blk C(6,3)=20", "", 10.5, 600)
    f.mono(1122, 474, "~12", "okt", 11.5, 700, "end")
    f.rect(948, 479, 8, 10, "cell-ok", rx=2)

    f.text(42, 528, "Pigeonhole rule for k ≤ 3 differing bits: split 64 bits into 6 blocks; ≥ 3 blocks match (slate) → ~32-bit key shrinks 50B docs to ~12 candidates.", "muted", 12.5)
    f.save()


# ---------------------------------------------------------------------------
# 10: 3-Stage Egress Safety & Git Pagination Spider Trap
# ---------------------------------------------------------------------------
def fig_10_egress_safety():
    f = Fig("10-egress-safety-and-traps.svg", 1180, 424,
            "Three safety checkpoints: octagonal egress shield with shared-IP convergence, response valve pipe against gzip bombs, and git.forge commit-pagination trap filter")
    f.header("Fetching politely and safely: three checkpoints against abuse and traps",
             "Egress shield blocks SSRF and coordinates shared VPS IPs; stream valves stop bombs; path caps prune infinite commit graphs")

    f.rect(24, 74, 416, 328, "panel", rx=10)
    f.text(42, 98, "1. BEFORE CONNECTING (EGRESS SHIELD)", "band")
    f.step(420, 94, 1)

    f.octagon(44, 116, 376, 128, "Egress Proxy + Local Async DNS",
              "Robots.txt cache (RFC 9309 · 404 allows · 5xx pauses)",
              "Resolve once → block 169.254.169.254, 10/8, 127/8, ::1",
              "tint-hl", "hlt", cut=16)
    f.text(232, 224, "Connect straight to validated IP + Host/SNI (no rebinding)", "muted", 11.5, anchor="middle")

    f.rect(44, 260, 376, 124, "box", rx=8)
    f.text(60, 281, "Cross-shard shared-IP semaphore (CDNs exempt)", "", 12.5, 700)
    f.pill(56, 294, 130, 26, "Shard 3 · compiler", "pill", "", 10.5)
    f.pill(56, 336, 130, 26, "Shard 14 · syseng", "pill-new", "newt", 10.5)
    f.path("M186,307 H214 V328 H238", "ln-grey")
    f.path("M186,349 H214 V328 H238", "ln-new")
    f.circle(268, 328, 26, "box-ink")
    f.text(268, 325, "Redis", "", 10.5, 700, "middle")
    f.text(268, 338, "IP cap", "muted", 9.5, anchor="middle")
    f.path("M294,328 H322", "ln-grey")
    f.circle(366, 328, 38, "panel")
    f.mono(366, 325, "203.0.", "", 10.5, 600, "middle")
    f.mono(366, 339, "113.50", "", 10.5, 600, "middle")

    f.path("M440,238 H468", "ln-grey")

    f.rect(468, 74, 304, 328, "panel", rx=10)
    f.text(486, 98, "2. DURING RESPONSE (VALVES)", "band")
    f.step(752, 94, 2)

    f.path("M524,126 V374", "ln", arrow=True)
    valves = (
        (146, "10 s", "Hard wall deadline", "Cuts stalled & slowloris", "box", ""),
        (232, "≤ 5", "Redirect hop cap", "Re-check IP + robots per hop", "box", ""),
        (320, "5 MB", "Decoded-byte valve", "Stops 10 MB → 10 GB gzip bomb", "tint-hl", "hlt"),
    )
    for cy, badge, t, sub, bcls, tcls in valves:
        f.circle(524, cy, 24, bcls)
        f.text(524, cy + 4.5, badge, tcls, 11.5, 700, "middle")
        f.rect(562, cy - 26, 194, 52, "box", rx=6)
        f.text(574, cy - 6, t, tcls, 13, 700)
        f.text(574, cy + 13, sub, "muted", 11.5)

    f.path("M772,238 H800", "ln-grey")

    f.rect(800, 74, 356, 328, "panel", rx=10)
    f.text(818, 98, "3. AFTER PARSING (TRAP SIEVE)", "band")
    f.step(1136, 94, 3)

    f.text(818, 126, "git.forge.example discovered links:", "muted", 12, 650)

    f.rect(818, 138, 320, 86, "tint-hl", rx=8)
    f.mono(832, 160, "/commits?page=101 → 102 → 103", "hlt", 11.5, 600)
    f.path("M1098,154 C1126,154 1126,184 1096,184 H1046", "ln-hl")
    f.text(832, 184, "Infinite commit / diff / blame graph", "muted", 11.5)
    f.pill(832, 194, 196, 22, "Template cap hit → DROP", "pill-hl", "hlt", 10.5)

    f.bar_rect(818, 240, 320, 62, accent="ok", rx=8)
    f.mono(834, 263, "/releases/v4.2   /docs/install", "okt", 12, 600)
    f.text(834, 286, "Healthy docs and releases keep crawling", "muted", 11.5)

    f.rect(818, 318, 320, 66, "box", rx=8)
    f.text(834, 340, "HTML crawl directives", "", 13, 650)
    f.text(834, 358, "Honor rel=\"canonical\", noindex, nofollow", "muted", 11.5)
    f.text(834, 374, "Cap total pending URLs per host on shard", "muted", 11.5)
    f.save()


# ---------------------------------------------------------------------------
# 11: Recrawl & Two-Pass JS
# ---------------------------------------------------------------------------
def fig_11_recrawl_and_js():
    f = Fig("11-recrawl-and-js.svg", 1180, 502,
            "Conditional recrawls branch at a 304 decision diamond; two-pass JS rendering splits 90% plain HTML directly to WARC and 10% empty SPA API docs to a browser pool")
    f.header("Adaptive recrawl (16:00) and two-pass JavaScript rendering",
             "Decision diamonds separate zero-parse 304 skips from 200 updates, and cheap HTTP HTML from 40× browser renders")

    f.rect(24, 72, 1132, 184, "panel", rx=10)
    f.text(42, 95, "A. CONDITIONAL RECRAWL OF RAFT LEASES POST AT 16:00 UTC", "band")

    f.circle(110, 166, 46, "box")
    f.clock_badge(110, 146, 12, "tint-new", "#596d7d")
    f.mono(110, 174, "16:00", "", 13, 700, "middle")
    f.text(110, 191, "ETag \"v4\"", "muted", 11, anchor="middle")
    f.step(74, 128, 1)

    f.path("M156,166 H232", "ln-grey")
    label(f, 194, 156, "lease")

    f.node(232, 134, 212, 64, "Conditional GET", "If-None-Match: \"v4\"", "box", "If-Modified-Since")
    f.path("M444,166 H502", "ln-grey")

    f.diamond(568, 166, 66, 42, "Status?", "304 or 200", "box-ink")

    f.path("M634,148 H664 V128 H706", "ln-ok")
    f.path("M634,184 H664 V204 H706", "ln-grey")

    f.bar_rect(706, 102, 430, 52, accent="ok", rx=6)
    f.text(722, 123, "304 Not Modified  →  Skip archive & parse", "okt", 13.5, 700)
    f.text(722, 142, "Double interval (6 h → 12 h) · keep existing WARC pointer", "muted", 11.5)
    f.step(718, 102, 2)

    f.node(706, 172, 430, 64, "200 OK  →  Archive + compare extracted text hash", "Article edited: shorten (6 h → 3 h) · sidebar churn: keep 6 h", "box")
    f.step(718, 172, 3)

    f.rect(24, 274, 1132, 212, "panel", rx=10)
    f.text(42, 297, "B. TWO-PASS JS RENDERING (docs.graphql.example/explorer)", "band")

    f.worker_stack(42, 326, 196, 62, "Pass 1: HTTP Pool", "All 4,000 attempts/s", "~20 vCPUs total", "box")
    f.step(54, 326, 4)
    f.path("M246,356 H300", "ln-grey")
    label(f, 273, 346, "HTML")

    f.diamond(378, 356, 78, 44, "Empty JS", "shell?", "box-ink")

    f.el.append('<path d="M456,356 H922" stroke="#66765c" stroke-width="4" fill="none" marker-end="url(#hg)"/>')
    label(f, 690, 344, "90% complete HTML (3,600/s) → straight to archive", "okt", 12)

    f.db_cylinder(924, 322, 210, 68, "Archive Packer / WARC", "Plain or rendered DOM", "tint-ok", "okt")

    f.path("M378,400 V436 H436", "ln-hl")
    f.text(366, 428, "10% empty shell (400/s)", "hlt", 11.5, 650, anchor="end")

    f.queue_pipe(436, 418, 210, 36, ["gql-doc", "redoc", "spa3"], None, accent="hl")
    f.text(541, 471, "Bounded render queue (HTTP lease released)", "muted", 11.5, 600, "middle")
    f.step(448, 418, 5)
    f.path("M646,436 H702", "ln-hl")
    label(f, 674, 426, "lease", "hlt", 11.5)

    f.worker_stack(702, 412, 292, 60, "Sandboxed Browser Pool (~800 vCPU)", "All subrequests via Egress Proxy", "Track rendered freshness (shell 304 ≠ fresh)", "box-hl", "hlt")
    f.path("M1002,442 H1058 V390", "ln-grey")
    f.save()


# ---------------------------------------------------------------------------
# 12: Four Scaling Bottlenecks
# ---------------------------------------------------------------------------
def fig_12_scaling_bottlenecks():
    f = Fig("12-scaling-bottlenecks.svg", 1180, 444,
            "Four scaling bottlenecks at 10B attempts per month with visual proportions and mitigations")
    f.header("Four scaling bottlenecks at 10B attempts/month",
             "Each tier saturates a different physical resource; adding fetch workers alone fixes none of them")

    f.rect(24, 74, 554, 166, "panel", rx=10)
    f.text(42, 98, "1. LINK DEDUP POSITIVE-READ SPIKE", "band")
    f.step(558, 94, 1)
    f.text(42, 124, "200K links/s", "", 13.5, 700)
    f.rect(142, 110, 370, 20, "cell-hl", rx=3)
    f.text(327, 124, "90% repeat → 180K known links/s", "hlt", 11.5, 650, "middle")
    f.rect(514, 110, 44, 20, "cell-new", rx=3)
    f.text(536, 124, "10%", "newt", 10.5, 700, "middle")
    f.text(42, 152, "Cold repeats can require random reads from RocksDB.", "muted", 12)
    f.bar_rect(42, 168, 516, 54, accent="ok", rx=6)
    f.text(56, 190, "Fix: Hot-URL LRU cache drops 80% in RAM (~160K/s)", "okt", 12.5, 700)
    f.text(56, 209, "Bloom negatives skip SSTable data blocks", "muted", 11.5)

    f.rect(602, 74, 554, 166, "panel", rx=10)
    f.text(620, 98, "2. HOT-HOST & GIANT-REPO SKEW", "band")
    f.step(1136, 94, 2)
    for sx, sname, fill_h, cls in ((626, "S14", 44, "cell-hl"), (674, "S15", 14, "pill"), (722, "S16", 12, "pill")):
        f.rect(sx, 112 + (44 - fill_h), 36, fill_h, cls, rx=3)
        f.mono(sx + 18, 168, sname, "hlt" if sname == "S14" else "muted", 10.5, 650, "middle")
    f.text(778, 128, "Shard 14 saturated by 1 giant host", "hlt", 13, 700)
    f.text(778, 148, "git.forge / Wikipedia fills disk & starves peers", "muted", 12)
    f.bar_rect(620, 178, 516, 44, accent="ok", rx=6)
    f.text(634, 205, "Fix: Per-host SSD overflow + caps · move partition to own shard", "okt", 12.5, 650)

    f.rect(24, 258, 554, 166, "panel", rx=10)
    f.text(42, 282, "3. HEADLESS BROWSER CPU GAP", "band")
    f.step(558, 278, 3)
    f.text(42, 306, "HTTP (100%)", "muted", 11.5)
    f.rect(142, 294, 12, 16, "cell-new", rx=2)
    f.mono(164, 306, "~20–35 vCPU (~$1.05K/mo)", "", 11.5)
    f.text(42, 334, "JS (10%)", "hlt", 11.5, 700)
    f.rect(142, 322, 416, 18, "cell-hl", rx=3)
    f.text(350, 335, "40× compute: 800–1,400 vCPU (~$42K/mo)", "hlt", 11.5, 700, "middle")
    f.bar_rect(42, 356, 516, 50, accent="ok", rx=6)
    f.text(56, 378, "Fix: Strict 2-pass shell detector + domain render budgets", "okt", 12.5, 700)
    f.text(56, 396, "Cutting JS share 10% → 5% saves ~$21,000/month", "muted", 11.5)

    f.rect(602, 258, 554, 166, "panel", rx=10)
    f.text(620, 282, "4. OBJECT-STORE SMALL-FILE PUT COST", "band")
    f.step(1136, 278, 4)
    f.text(620, 306, "1 obj/page", "hlt", 11.5, 700)
    f.rect(712, 294, 424, 18, "cell-hl", rx=3)
    f.text(924, 307, "10B PUTs/mo → ~$50,000/mo in PUT fees alone", "hlt", 11.5, 700, "middle")
    f.text(620, 334, "1 GB WARC", "okt", 11.5, 700)
    f.rect(712, 322, 10, 16, "cell-ok", rx=2)
    f.mono(732, 334, "250K PUTs/mo → ~$1.25/mo", "okt", 11.5, 700)
    f.bar_rect(620, 356, 516, 50, accent="ok", rx=6)
    f.text(634, 378, "Fix: Pack 40K gzipped records per 1 GB WARC file", "okt", 12.5, 700)
    f.text(634, 396, "Seal on 1 GB or 30–60 s age cap to keep 15-min freshness SLA", "muted", 11.5)
    f.save()


# ---------------------------------------------------------------------------
# 13: Partition Handoff & Split-Brain Fencing (us-east -> eu-west)
# ---------------------------------------------------------------------------
def fig_13_ownership_handoff():
    f = Fig("13-ownership-handoff.svg", 1180, 460,
            "Moving partition p14 from us-east epoch 7 to eu-west epoch 8 through a circular CAS switch, and fencing a delayed worker with octagonal stop gates")
    f.header("Partition handoff (us-east → eu-west) and split-brain fencing",
             "Drain active leases before flipping epoch 7 → 8; two independent gates reject any delayed epoch-7 work")

    f.rect(24, 72, 1132, 158, "panel", rx=10)
    f.text(42, 95, "A. ZERO-OVERLAP PARTITION HANDOFF (PARTITION p14 · blog.syseng.example)", "band")

    f.db_cylinder(42, 112, 260, 98, "us-east · epoch 7 (draining)", "Stop granting new leases for p14", "tint-hl", "hlt", "Drain active I/O (≤ deadline)")
    f.step(54, 118, 1)

    f.path("M302,162 H418", "ln-grey")
    label(f, 360, 150, "snapshot + WAL", "muted", 11.5)

    f.node(418, 126, 224, 72, "Transfer committed state", "Host timers, due queues,", "box", "URL rows, pending outbox")
    f.step(430, 126, 2)

    f.path("M642,162 H704", "ln-new")
    f.circle(758, 162, 52, "tint-new")
    f.text(758, 153, "SQL CAS", "newt", 13, 700, "middle")
    f.mono(758, 171, "epoch 7→8", "newt", 12, 700, "middle")
    f.text(758, 187, "atomic flip", "muted", 10.5, anchor="middle")
    f.path("M810,162 H876", "ln-new")

    f.db_cylinder(876, 112, 260, 98, "eu-west · epoch 8 (active)", "Wait cooldown + clock skew", "tint-new", "newt", "Grant first new lease (a20)")
    f.step(888, 118, 3)

    f.rect(24, 248, 1132, 194, "panel", rx=10)
    f.text(42, 271, "B. FAILOVER FENCING RACE: STALE us-east WORKER WAKES UP AFTER GC PAUSE", "band")

    f.circle(136, 352, 62, "tint-hl")
    f.text(136, 336, "Stale Worker", "hlt", 13, 700, "middle")
    f.mono(136, 354, "epoch 7 · a19", "hlt", 11.5, 600, "middle")
    f.text(136, 372, "wakes up late", "muted", 11, anchor="middle")

    f.path("M194,328 H284 V308 H356", "ln-hl")
    label(f, 276, 298, "tries GET", "hlt", 11.5)
    f.octagon(356, 282, 370, 56, "Egress Proxy checks lease deadline", "Deadline expired → BLOCKED before network", None, "box", "", cut=13)
    f.step(372, 282, 4)

    f.path("M194,376 H284 V394 H356", "ln-hl")
    label(f, 276, 412, "late ArchiveReady", "hlt", 11.5)
    f.octagon(356, 364, 370, 56, "eu-west Shard checks epoch & attempt", "epoch 7 < 8 (or a19 ≠ a20) → REJECTED", None, "box", "", cut=13)
    f.step(372, 364, 5)

    f.path("M726,310 H784 V352 H822", "ln-ok")
    f.path("M726,392 H784 V352", "ln-ok", arrow=False)

    f.bar_rect(822, 294, 314, 116, accent="ok", rx=8)
    f.text(842, 322, "Both invariants hold", "okt", 14.5, 700)
    f.text(842, 348, "1. syseng sees zero overlapping GETs", "", 12.5)
    f.text(842, 370, "2. Newer attempt a20 stays untouched", "", 12.5)
    f.text(842, 392, "Unreferenced WARC bytes expire in 30 d", "muted", 11.5)
    f.save()


# ---------------------------------------------------------------------------
# 14: Growth Stages (Ascending Staircase)
# ---------------------------------------------------------------------------
def fig_14_growth_stages():
    f = Fig("14-growth-stages.svg", 1180, 368,
            "Four ascending zero-downtime migration stages separated by workload trigger milestones")
    f.header("Phased rollout: ascending architecture under load",
             "Climb each step only when measured storage, PUT cost, JS text loss, or latency crosses its trigger")

    f.path("M24,336 H1156", "ln-dash", arrow=False)
    f.text(24, 354, "Schematic order of architectural stages  →  step height shows sequence, not proportional cost", "muted", 12)

    steps = (
        (24, 196, 1, "1. Single-node", "Local RocksDB + heap", "Baseline politeness", "Measure queue age", "grey"),
        (312, 158, 2, "2. Host shards", "Partition by hash(host)", "Drain → move whole hosts", "Zero politeness gap", "new"),
        (600, 120, 3, "3. WARC packs", "Dual-format readers first", "Canary replay, then pack", "$50K → $1.25 PUTs", "ok"),
        (888, 82, 4, "4. Browsers & regions", "Bounded JS worker pool", "Regional epoch CAS", "Dual-lookup canonicalizer", "new"),
    )

    for x, y, n, name, l1, l2, l3, acc in steps:
        h = 336 - y
        f.bar_rect(x, y, 256, h, accent=acc, rx=8)
        f.step(x + 240, y, n)
        f.text(x + 128, y + 32, name, "", 14.5, 700, "middle")
        f.text(x + 128, y + 60, l1, "", 12.5, anchor="middle")
        f.text(x + 128, y + 82, l2, "muted", 12, anchor="middle")
        f.text(x + 128, y + 106, l3, "okt" if n == 3 else "muted", 12, 650 if n == 3 else None, "middle")

    triggers = (
        (280, 196, 158, "> 1 TB SSD"),
        (568, 158, 120, "> 100M PUTs"),
        (856, 120, 82, "> 5% JS / geo"),
    )
    for mx, y_low, y_high, trig in triggers:
        f.path(f"M{mx},{y_low + 36} H{mx + 16} V{y_high + 24} H{mx + 32}", "ln-grey")
        f.pill(mx - 42, y_high - 12, 116, 24, trig, "pill-new", "newt", 10.5)

    f.pill(42, 162, 116, 24, "< 500M URLs", "pill", "muted", 10.5)
    f.save()


if __name__ == "__main__":
    for figure in (
        fig_00_crawl_overview,
        fig_01_trap_vs_invariant,
        fig_02_sizing,
        fig_03_baseline_architecture,
        fig_03_architecture,
        fig_04_crawl_lifecycle,
        fig_05_url_canonicalization,
        fig_06_shard_state_layout,
        fig_07_archive_and_outbox,
        fig_08_mercator_frontier,
        fig_09_dedup_and_simhash,
        fig_10_egress_safety,
        fig_11_recrawl_and_js,
        fig_12_scaling_bottlenecks,
        fig_13_ownership_handoff,
        fig_14_growth_stages,
    ):
        figure()
