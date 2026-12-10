"""Figures for markdown/system-design/10-problems/02-read-heavy-feeds.md.

Visual system: instructions/diagrams/AGENTS.md palette + semantic shapes.
  - White canvas (#ffffff), graphite ink (#272b28), muted labels (#535b55),
    connectors (#667168), and light dividers (#d8dcd6).
  - Three restrained accents:
      olive (#66765c, tint #f1f4ef) = active/ready path, safe invariant, shown/found
      clay  (#775645, tint #f7f1ee) = trap, blocked/hidden/lagging/deleted state, failure
      slate (#596d7d, tint #eef1f2) = routing, ownership, secondary view, metadata/keys
  - Semantic silhouettes:
      cylinder      = durable database or object store
      stacked cards = horizontally scaled stateless service or replica pool
      octagon       = visibility gate or consensus fencing boundary
      segmented log = append-only WAL or partitioned Kafka log
      table card    = relational storage & key layout
      binary tree   = k-way max-heap
      funnel        = candidate narrowing pipeline
      staircase     = schematic growth stages

Running examples:
  - At 10:45 Maya follows 300 accounts, including Nova (40M followers), Ben (400),
    and Priya (2,000). She blocked Lee at 10:35.
  - p914 is Ben's repost of Lee's p903 (hidden from Maya); p912 is Ben's post
    (later deleted in the cache-lease trace).
  - At 11:10 Priya's p930 gets its ID at :00 but commits at :09, after Nova's p931 (:02 -> :03).
  - Sam follows Ben concurrently with p912 in the stored-timelines alternative.
  - Regions: us-east (Ben's home), ap-northeast (Maya's home), ap-southeast (Maya's graph standby).

Usage:
  /opt/homebrew/bin/python3 scripts/feed-figures.py \
      markdown/system-design/10-problems/assets/read-heavy-feeds
"""
import html
import os
import sys

ROOT = (
    sys.argv[1]
    if len(sys.argv) > 1
    else "markdown/system-design/10-problems/assets/read-heavy-feeds"
)

STYLE = """
  text { font-family: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; fill: #272b28; white-space: pre; }
  .mono { font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; }
  .muted { fill: #535b55; }
  .okt { fill: #4f6046; }
  .hlt { fill: #775645; }
  .newt { fill: #495d6d; }
  .band { font-size: 12px; font-weight: 700; letter-spacing: 0.7px; fill: #535b55; }
  .panel { fill: #fafbf9; stroke: #d8dcd6; stroke-width: 1.25; }
  .box { fill: #ffffff; stroke: #c9cec7; stroke-width: 1.35; }
  .box-ink { fill: #ffffff; stroke: #272b28; stroke-width: 1.6; }
  .box-new { fill: #ffffff; stroke: #596d7d; stroke-width: 1.8; }
  .box-hl { fill: #ffffff; stroke: #775645; stroke-width: 1.8; }
  .box-ok { fill: #ffffff; stroke: #66765c; stroke-width: 1.8; }
  .tint-new { fill: #eef1f2; stroke: #596d7d; stroke-width: 1.4; }
  .tint-hl { fill: #f7f1ee; stroke: #775645; stroke-width: 1.4; }
  .tint-ok { fill: #f1f4ef; stroke: #66765c; stroke-width: 1.4; }
  .cell { fill: #f4f5f3; stroke: #d8dcd6; stroke-width: 1; }
  .cell-new { fill: #eef1f2; stroke: #a8b7c2; stroke-width: 1.1; }
  .cell-hl { fill: #f7f1ee; stroke: #cbb5a9; stroke-width: 1.1; }
  .cell-ok { fill: #f1f4ef; stroke: #b1bfa9; stroke-width: 1.1; }
  .pill { fill: #f1f3f0; stroke: #c9cec7; stroke-width: 1; }
  .pill-new { fill: #eef1f2; stroke: #a8b7c2; stroke-width: 1.1; }
  .pill-hl { fill: #f7f1ee; stroke: #cbb5a9; stroke-width: 1.1; }
  .pill-ok { fill: #f1f4ef; stroke: #b1bfa9; stroke-width: 1.1; }
  .ln { stroke: #272b28; stroke-width: 1.75; fill: none; }
  .ln-grey { stroke: #667168; stroke-width: 1.5; fill: none; }
  .ln-hl { stroke: #775645; stroke-width: 1.85; fill: none; }
  .ln-new { stroke: #596d7d; stroke-width: 1.85; fill: none; }
  .ln-ok { stroke: #66765c; stroke-width: 1.85; fill: none; }
  .ln-dash { stroke: #9aa39b; stroke-width: 1.35; fill: none; stroke-dasharray: 5 5; }
  .ln-dash-ok { stroke: #66765c; stroke-width: 1.5; fill: none; stroke-dasharray: 5 4; }
  .ln-dash-hl { stroke: #775645; stroke-width: 1.5; fill: none; stroke-dasharray: 5 4; }
  .ln-dash-new { stroke: #596d7d; stroke-width: 1.5; fill: none; stroke-dasharray: 5 4; }
  .axis { stroke: #c9cec7; stroke-width: 1.35; fill: none; }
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
    "default": "#667168",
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

    def bar_rect(self, x, y, w, h, accent="ok", rx=6):
        self.rect(x, y, w, h, "box", rx=rx)
        c = ACCENT[accent]
        self.el.append(f'<rect x="{x}" y="{y}" width="4.5" height="{h}" rx="2" fill="{c}"/>')

    def text(self, x, y, s, cls="", size=14, weight=None, anchor="start"):
        a = f' class="{cls}"' if cls else ""
        a += f' font-size="{size}"'
        if weight:
            a += f' font-weight="{weight}"'
        if anchor != "start":
            a += f' text-anchor="{anchor}"'
        self.el.append(f'<text{a} x="{x}" y="{y}">{html.escape(s, quote=False)}</text>')

    def mono(self, x, y, s, cls="", size=13, weight=None, anchor="start"):
        self.text(x, y, s, ("mono " + cls).strip(), size, weight, anchor)

    def path(self, d, cls="ln", arrow=True):
        m = f' marker-end="url(#{HEADS[cls]})"' if arrow and cls in HEADS else ""
        self.el.append(f'<path class="{cls}" d="{d}"{m}/>')

    def line(self, x1, y1, x2, y2, cls="ln", arrow=True):
        self.path(f"M{x1},{y1} L{x2},{y2}", cls, arrow)

    def step(self, cx, cy, n):
        self.el.append(f'<circle class="dot" cx="{cx}" cy="{cy}" r="11"/>')
        self.text(cx, cy + 4.2, str(n), "dot-t", 12, anchor="middle")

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
            self.bar_rect(x, y, w, h, accent)
        else:
            self.rect(x, y, w, h, cls)
        lines = 1 + (sub is not None) + (sub2 is not None)
        top = y + h / 2 - (lines - 1) * 9.5 + 5
        self.text(x + w / 2, top, title, "", 14, 650, "middle")
        if sub is not None:
            self.text(x + w / 2, top + 18, sub, "muted", 12, anchor="middle")
        if sub2 is not None:
            self.text(x + w / 2, top + 35, sub2, "muted", 11.5, anchor="middle")

    def stack(self, x, y, w, h, title, sub=None, accent=None, count_label=None):
        self.rect(x + 8, y - 8, w, h, "box", rx=6)
        self.rect(x + 4, y - 4, w, h, "box", rx=6)
        self.node(x, y, w, h, title, sub, accent=accent)
        if count_label:
            self.text(x + w + 6, y - 12, count_label, "muted", 11, 600, "end")

    def cylinder(self, x, y, w, h, title, sub=None, tone="default", ry=7.5):
        fill = {"default": "#ffffff", "ok": "#f1f4ef", "new": "#eef1f2", "hl": "#f7f1ee"}[tone]
        stroke = {"default": "#667168", "ok": "#66765c", "new": "#596d7d", "hl": "#775645"}[tone]
        body = (
            f"M{x},{y + ry} L{x},{y + h - ry} "
            f"A{w / 2},{ry} 0 0,0 {x + w},{y + h - ry} "
            f"L{x + w},{y + ry} Z"
        )
        self.el.append(f'<path d="{body}" fill="{fill}" stroke="{stroke}" stroke-width="1.6"/>')
        self.el.append(
            f'<ellipse cx="{x + w / 2}" cy="{y + ry}" rx="{w / 2}" ry="{ry}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="1.6"/>'
        )
        # Center text in the visible cylinder wall below the top rim (y + 2*ry .. y + h)
        body_top = y + 2 * ry
        body_h = h - 2 * ry
        cy = body_top + body_h / 2
        if sub:
            self.text(x + w / 2, cy - 3, title, "", 13.5, 650, "middle")
            self.text(x + w / 2, cy + 14, sub, "muted", 11.5, anchor="middle")
        else:
            self.text(x + w / 2, cy + 4, title, "", 13.5, 650, "middle")

    def octagon(self, x, y, w, h, title, sub=None, tone="new"):
        c = 10
        pts = (
            f"{x + c},{y} {x + w - c},{y} {x + w},{y + c} {x + w},{y + h - c} "
            f"{x + w - c},{y + h} {x + c},{y + h} {x},{y + h - c} {x},{y + c}"
        )
        fill = {"default": "#ffffff", "ok": "#f1f4ef", "new": "#eef1f2", "hl": "#f7f1ee"}[tone]
        stroke = {"default": "#272b28", "ok": "#66765c", "new": "#596d7d", "hl": "#775645"}[tone]
        self.el.append(f'<polygon points="{pts}" fill="{fill}" stroke="{stroke}" stroke-width="1.7"/>')
        if sub:
            self.text(x + w / 2, y + h / 2 - 2, title, "", 13.5, 650, "middle")
            self.text(x + w / 2, y + h / 2 + 15, sub, "muted", 11.5, anchor="middle")
        else:
            self.text(x + w / 2, y + h / 2 + 5, title, "", 13.5, 650, "middle")

    def table_card(self, x, y, w, title, key_note, rows, accent="new"):
        """Relational table schema card with header, key line, and worked rows."""
        row_h = 24
        h = 34 + len(rows) * row_h + 8
        self.bar_rect(x, y, w, h, accent, rx=6)
        self.mono(x + 12, y + 18, title, "", 13, 700)
        self.text(x + w - 10, y + 18, key_note, "muted", 11, anchor="end")
        self.line(x + 6, y + 26, x + w - 6, y + 26, "axis", arrow=False)
        for i, (left, right, tone) in enumerate(rows):
            ry = y + 32 + i * row_h
            if tone:
                ccls = {"ok": "cell-ok", "hl": "cell-hl", "new": "cell-new"}.get(tone, "cell")
                self.rect(x + 10, ry, w - 20, row_h - 3, ccls, rx=4)
            tcls = {"ok": "okt", "hl": "hlt", "new": "newt"}.get(tone or "", "")
            self.mono(x + 16, ry + 14.5, left, "", 11.5, 500)
            if right:
                self.mono(x + w - 16, ry + 14.5, right, tcls or "muted", 11.5, 600 if tcls else None, "end")
        return h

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
# 00: Problem Overview (plain language, zero implementation jargon)
# ---------------------------------------------------------------------------
def fig00_overview():
    f = Fig(
        "00-overview.svg",
        980,
        320,
        "Pixie news feed overview",
        "Posts by Nova, Ben, and Priya are merged newest first and checked against Maya's visibility rules. p914 is hidden because it reposts Lee, whom Maya blocked. Her page shows p915, p912, p909, and p907.",
    )
    f.text(24, 28, "Maya opens Pixie at 10:45", "", 16, 700)
    f.text(956, 28, "3 of 300 followed accounts · 4-post page · blocked Lee at 10:35", "muted", 12, anchor="end")

    f.text(24, 56, "FOLLOWED ACCOUNTS", "band")
    authors = [
        ("Nova", "40M followers", [("p915", "10:44", "cell"), ("p907", "10:36", "cell")]),
        ("Ben", "400 followers", [("p914", "10:43", "cell-hl"), ("p912", "10:41", "cell")]),
        ("Priya", "2,000 followers", [("p909", "10:38", "cell"), ("p901", "10:28", "cell")]),
    ]
    for i, (name, fol, posts) in enumerate(authors):
        y = 68 + i * 80
        f.rect(24, y, 336, 68, "box", rx=6)
        f.text(38, y + 30, name, "", 14.5, 650)
        f.text(38, y + 49, fol, "muted", 12)
        for j, (pid, t, cls) in enumerate(posts):
            px = 148 + j * 102
            f.rect(px, y + 12, 92, 44, cls, rx=5)
            f.mono(px + 46, y + 30, pid, "hlt" if cls == "cell-hl" else "", 13, 650, "middle")
            f.mono(px + 46, y + 47, t, "muted", 11.5, anchor="middle")
        f.path(f"M362,{y + 34} C392,{y + 34} 390,180 416,180", "ln-grey")

    f.node(420, 144, 128, 72, "1. Merge", "newest first", accent="new")
    f.line(548, 180, 580, 180, "ln")
    f.octagon(584, 140, 134, 80, "2. Filter", "follows & blocks", tone="new")
    f.pill(598, 232, 106, 24, "p914 hidden ×", "hl", mono=False, size=11.5)
    f.line(651, 222, 651, 231, "ln-hl", arrow=False)
    f.line(718, 180, 748, 180, "ln-ok")

    f.text(754, 56, "MAYA'S PAGE", "band")
    rows = [
        ("p915", "Nova", "10:44", "cell-ok", "shown", "okt"),
        ("p914", "Ben ↻ Lee", "10:43", "cell-hl", "hidden", "hlt"),
        ("p912", "Ben", "10:41", "cell-ok", "shown", "okt"),
        ("p909", "Priya", "10:38", "cell-ok", "shown", "okt"),
        ("p907", "Nova", "10:36", "cell-ok", "shown", "okt"),
        ("p901", "Priya", "10:28", "cell", "next", "muted"),
    ]
    for i, (pid, who, t, cls, note, nc) in enumerate(rows):
        y = 68 + i * 39
        f.rect(754, y, 202, 33, cls, rx=5)
        f.mono(764, y + 21, pid, "", 12.5, 650)
        f.text(810, y + 21, who, "", 12.5)
        f.text(946, y + 21, note, nc, 11.5, 600, "end")

    f.save()


# ---------------------------------------------------------------------------
# 01: Problem-level Sizing Ceilings (pure problem terms)
# ---------------------------------------------------------------------------
def fig01_sizing():
    f = Fig(
        "01-problem-sizing.svg",
        980,
        245,
        "Problem-level sizing ceilings",
        "Four scale ceilings derived from 300M daily users and 500M daily posts: 312K/s peak page loads vs 18K/s posts, 94M/s naive author lookups vs 10M/s skewed follower deliveries, 3.5B posts in 7 days and 183 TB/yr storage, and 7.8M/s post reads with 900 GB viewer graph.",
    )
    f.text(24, 28, "Four scale ceilings derived from product targets", "", 16, 700)
    f.text(956, 28, "300M DAU · 30 pages/day · 500M posts/day · 3× peak · 300 follows avg", "muted", 12, anchor="end")

    cards = [
        ("1. READ VS. WRITE", "new", "312K/s", "peak page loads (104K/s avg)",
         "18K/s peak posts (5.8K/s avg)", "18 : 1 read-to-write ratio"),
        ("2. LOOKUPS VS. DELIVERIES", "hl", "94M/s", "naive author lookups (312K × 300)",
         "10M/s follower deliveries (287B/d)", "0.05% authors drive 54% fan-out"),
        ("3. 7-DAY WINDOW & LOG", "ok", "3.5B", "posts in the 7-day hot window",
         "500 GB/day logical (1 KB/post)", "183 TB/yr per copy (no media)"),
        ("4. CONTENT & GRAPH", "new", "7.8M/s", "post reads (312K × 25/page)",
         "~3 KB/user graph (300 follows)", "~900 GB active viewer graph"),
    ]
    cw = 224
    gap = 12
    for i, (band, acc, big, sub1, sub2, foot) in enumerate(cards):
        x = 24 + i * (cw + gap)
        f.bar_rect(x, 48, cw, 174, acc, rx=6)
        f.text(x + 14, 70, band, "band", 11)
        tcls = {"ok": "okt", "hl": "hlt", "new": "newt"}[acc]
        f.mono(x + 14, 108, big, tcls, 26, 700)
        f.text(x + 14, 130, sub1, "", 12, 500)
        f.line(x + 14, 144, x + cw - 12, 144, "axis", arrow=False)
        f.text(x + 14, 165, sub2, "muted", 11.5)
        f.pill(x + 12, 184, cw - 24, 26, foot, acc, size=11)

    f.save()


# ---------------------------------------------------------------------------
# 02: Minimal 5-Component Baseline
# ---------------------------------------------------------------------------
def fig02_baseline():
    f = Fig(
        "02-baseline.svg",
        960,
        318,
        "Minimal five-component baseline architecture",
        "Five components in one region: Client App uploads media to Object Storage, calls Post and Graph Service to save posts and relationships in one Core SQL DB, and calls Feed Service to query, filter, and return Maya's page from the same database.",
    )
    f.text(24, 28, "Minimal single-region baseline (5 components)", "", 16, 700)
    f.text(936, 28, "Correct at small scale · breaks at 94M author lookups/s", "muted", 12, anchor="end")

    # Client
    f.node(24, 118, 134, 72, "Client App", "Ben & Maya", accent="ink")

    # Media storage (top)
    f.cylinder(262, 44, 184, 64, "Object Storage", "presigned media", tone="default")
    f.path("M91,118 V76 H260", "ln-dash")
    f.text(175, 67, "media upload", "muted", 11.5, anchor="middle")

    # Post & Graph Service
    f.node(262, 128, 184, 58, "Post & Graph Svc", "publish, follow, block", accent="new")
    f.path("M158,146 H260", "ln")
    f.step(208, 132, 1)

    # Feed Service
    f.node(262, 212, 184, 58, "Feed Service", "merge & filter page", accent="ok")
    f.path("M158,166 H196 V232 H260", "ln-ok")
    f.step(196, 206, 2)

    # Return arrow from Feed Service to Client App with step 4
    f.path("M262,256 H91 V192", "ln-dash-ok")
    f.step(166, 290, 4)
    f.text(184, 294, "p915, p912, p909, p907 + cursor", "okt", 11.5, 600)

    # Core SQL DB
    f.cylinder(592, 114, 224, 148, "Core SQL DB", "posts · following · blocks · users", tone="new")

    # Arrows to DB
    f.path("M446,157 H590", "ln")
    f.text(518, 148, "save p912", "muted", 11.5, anchor="middle")

    f.path("M446,232 H590", "ln-ok")
    f.step(518, 232, 3)
    f.text(518, 253, "LATERAL join (300)", "okt", 11.5, anchor="middle")

    # Right summary card of DB contents
    f.rect(836, 128, 100, 120, "tint-new", rx=6)
    f.text(886, 152, "1 primary", "newt", 12.5, 650, "middle")
    f.text(886, 174, "Single DB", "muted", 11.5, anchor="middle")
    f.text(886, 192, "holds all", "muted", 11.5, anchor="middle")
    f.text(886, 210, "posts and", "muted", 11.5, anchor="middle")
    f.text(886, 228, "social graph", "muted", 11.5, anchor="middle")

    f.save()


# ---------------------------------------------------------------------------
# 03: Authoritative Post Database Schema & Outbox CDC Pipeline
# ---------------------------------------------------------------------------
def fig03_post_store_schema():
    f = Fig(
        "03-post-store-schema.svg",
        980,
        408,
        "Author-sharded post database schema and outbox CDC pipeline",
        "Ben's posts live on Shard 19 across three tables committed in one transaction: posts, post_idempotency, and post_outbox. CDC reads the commit log in order and writes to Kafka partition 19.",
    )
    f.text(24, 28, "Authoritative post store (sharded by author_id) and CDC pipeline", "", 16, 700)
    f.text(956, 28, "256 logical shards · 1 Kafka partition per shard", "muted", 12, anchor="end")

    # Left panel: Shard 19
    f.rect(24, 48, 526, 340, "panel", rx=10)
    f.text(40, 70, "POST SHARD 19  (author_id = ben)", "band")
    f.pill(390, 53, 146, 22, "1 ACID transaction", "ok", size=11)

    h1 = f.table_card(
        40, 82, 494, "posts", "PK (author_id, post_id DESC)",
        [
            ("(ben, p914)", "repost -> lee/p903 · live · v1", "hl"),
            ("(ben, p912)", "\"Sunset\" · media m4 · live · v1", "ok"),
        ],
        accent="ok",
    )
    y2 = 82 + h1 + 12
    h2 = f.table_card(
        40, y2, 494, "post_idempotency", "PK (author_id, idem_key)",
        [
            ("(ben, k88)", "req_hash=9a4c -> p912", "new"),
        ],
        accent="new",
    )
    y3 = y2 + h2 + 12
    f.table_card(
        40, y3, 494, "post_outbox", "PK (author_id, outbox_id)",
        [
            ("(ben, 401)", "CREATE p912 · flags=0 · v1", "ok"),
            ("(shard19, hb)", "HEARTBEAT 10:45:07", ""),
        ],
        accent="ok",
    )
    f.step(26, 134, 1)

    # Right pipeline: WAL -> CDC -> Kafka
    f.path("M550,218 H602", "ln-ok")
    f.step(576, 202, 2)

    f.node(606, 182, 126, 72, "CDC Relay", "tails shard WAL", accent="new")
    f.path("M732,218 H782", "ln")
    f.step(757, 202, 3)

    # Kafka segmented partitions
    f.rect(786, 48, 170, 340, "panel", rx=10)
    f.text(802, 70, "KAFKA (256)", "band", 11.5)
    f.step(938, 66, 4)

    parts = [
        ("P0  (shard 0)", ["p898", "hb"], "cell"),
        ("P19 (ben)", ["p912", "p914", "hb"], "cell-ok"),
        ("P72 (priya)", ["p901", "p909", "hb"], "cell"),
        ("P204 (nova)", ["p907", "p915", "hb"], "cell-new"),
    ]
    for i, (label, items, cls) in enumerate(parts):
        py = 94 + i * 64
        f.mono(802, py + 12, label, "okt" if i == 1 else "muted", 11.5, 650 if i == 1 else None)
        cw = 44
        for j, it in enumerate(items):
            f.rect(802 + j * (cw + 4), py + 18, cw, 24, cls, rx=4)
            f.mono(802 + j * (cw + 4) + cw / 2, py + 34, it, "", 11, 600, "middle")

    f.pill(800, 354, 142, 22, "ordered per author", "ok", size=11)

    f.save()


# ---------------------------------------------------------------------------
# 04: In-Memory Recent-Post Index & Binary Max-Heap Merge
# ---------------------------------------------------------------------------
def fig04_index_merge():
    f = Fig(
        "04-index-merge.svg",
        980,
        435,
        "In-memory recent-post index and k-way max-heap merge",
        "Each 32-byte index entry stores post_id, orig_post_id, orig_author_id, and flags. An author map points to sorted lists per author, and a binary max-heap merges newest entries across Nova, Ben, and Priya.",
    )
    f.text(24, 28, "In-memory recent-post index and k-way max-heap merge", "", 16, 700)
    f.text(956, 28, "140 GB per replica (7 days) · ~50 µs merge for 300 accounts", "muted", 12, anchor="end")

    f.text(24, 58, "32-BYTE ENTRY LAYOUT", "band")
    strip_x = 24
    fields = [
        ("post_id", "8 B", 230, "cell-ok"),
        ("orig_post_id", "8 B", 230, "cell-new"),
        ("orig_author_id", "8 B", 230, "cell-new"),
        ("flags (reply/repost)", "8 B", 242, "cell"),
    ]
    for name, sz, w, cls in fields:
        f.rect(strip_x, 68, w, 36, cls, rx=4)
        f.mono(strip_x + 12, 91, name, "", 12, 600)
        f.mono(strip_x + w - 12, 91, sz, "muted", 11.5, anchor="end")
        strip_x += w

    f.rect(24, 122, 412, 290, "panel", rx=10)
    f.text(40, 145, "AUTHOR MAP -> SORTED LISTS", "band")
    f.step(412, 141, 1)
    f.text(40, 168, "author_id", "muted", 11.5)
    f.text(176, 168, "oldest -> newest (binary search on cursor)", "muted", 11.5)

    lists = [
        ("nova", [("p907", "cell"), ("p915", "cell-ok")]),
        ("ben", [("p912", "cell"), ("p914", "cell-hl")]),
        ("priya", [("p901", "cell"), ("p909", "cell-ok")]),
    ]
    for i, (name, ps) in enumerate(lists):
        y = 184 + i * 68
        f.rect(40, y, 100, 46, "box", rx=5)
        f.mono(90, y + 28, name, "", 13, 650, "middle")
        f.line(140, y + 23, 174, y + 23, "ln-grey")
        for j, (pid, cls) in enumerate(ps):
            px = 178 + j * 114
            f.rect(px, y, 102, 46, cls, rx=5)
            f.mono(px + 51, y + 28, pid, "hlt" if cls == "cell-hl" else "", 13.5, 650, "middle")

    f.pill(40, 378, 174, 22, "rightmost entry seeds heap", "ok", size=11)
    f.pill(224, 378, 194, 22, "p914 filtered on visibility", "hl", size=11)

    f.rect(456, 122, 500, 290, "panel", rx=10)
    f.text(474, 145, "K-WAY MAX-HEAP MERGE", "band")
    f.step(932, 141, 2)

    f.text(560, 168, "Start heap", "muted", 11.5, anchor="middle")
    f.line(560, 200, 514, 248, "ln-grey", arrow=False)
    f.line(560, 200, 606, 248, "ln-grey", arrow=False)
    for cx, cy, pid, fill, stroke in [
        (560, 198, "p915", "#f1f4ef", "#66765c"),
        (514, 252, "p914", "#f7f1ee", "#775645"),
        (606, 252, "p909", "#ffffff", "#667168"),
    ]:
        f.el.append(f'<circle cx="{cx}" cy="{cy}" r="22" fill="{fill}" stroke="{stroke}" stroke-width="1.7"/>')
        f.mono(cx, cy + 5, pid, "", 12, 700, "middle")

    f.path("M636,216 H702", "ln-ok")
    f.text(669, 204, "pop p915", "okt", 11, 600, "middle")
    f.text(669, 232, "+ p907", "muted", 11, anchor="middle")

    f.text(792, 168, "After step 1", "muted", 11.5, anchor="middle")
    f.line(792, 200, 746, 248, "ln-grey", arrow=False)
    f.line(792, 200, 838, 248, "ln-grey", arrow=False)
    for cx, cy, pid, fill, stroke in [
        (792, 198, "p914", "#f7f1ee", "#775645"),
        (746, 252, "p909", "#ffffff", "#667168"),
        (838, 252, "p907", "#eef1f2", "#596d7d"),
    ]:
        f.el.append(f'<circle cx="{cx}" cy="{cy}" r="22" fill="{fill}" stroke="{stroke}" stroke-width="1.7"/>')
        f.mono(cx, cy + 5, pid, "", 12, 700, "middle")

    f.line(474, 296, 938, 296, "axis", arrow=False)
    f.text(474, 318, "RETURNED CANDIDATE ORDER", "band", 11.5)
    f.step(932, 314, 3)
    out_items = [
        ("p915", "cell-ok"),
        ("p914", "cell-hl"),
        ("p912", "cell-ok"),
        ("p909", "cell-ok"),
        ("p907", "cell-ok"),
        ("p901", "cell"),
    ]
    for i, (pid, cls) in enumerate(out_items):
        ox = 474 + i * 78
        f.rect(ox, 330, 62, 36, cls, rx=5)
        f.mono(ox + 31, 353, pid, "hlt" if cls == "cell-hl" else "", 13, 650, "middle")
        if i < len(out_items) - 1:
            f.line(ox + 64, 348, ox + 75, 348, "ln-grey")

    f.text(474, 392, "Following: up to 200 entries, no per-author cap · Home: 500 entries, max 50/author", "muted", 11.5)

    f.save()


# ---------------------------------------------------------------------------
# 05: Aligned Per-Partition Replica Lag & Safe Handoff
# ---------------------------------------------------------------------------
def fig05_replica_handoff():
    f = Fig(
        "05-replica-handoff.svg",
        980,
        312,
        "Per-partition replica lag and safe cursor handoff",
        "Replica B reports a newer overall applied-through time than Replica A yet still lacks newer posts from partition 19 that Replica A served. Safe failover requires B's applied-through time to pass A's read time plus clock skew.",
    )
    f.text(24, 28, "Why comparing applied-through times still causes page gaps", "", 16, 700)
    f.text(956, 28, "Aligned replica progress at Maya's page-2 handoff", "muted", 12, anchor="end")

    def rep_card(x, y, title, sub, p19_s, p7_s, app_s, tone, step_n, missing_note=None):
        w, h = 448, 178
        f.bar_rect(x, y, w, h, tone, rx=8)
        f.text(x + 16, y + 25, title, "", 14.5, 650)
        f.text(x + w - 42, y + 25, sub, "muted", 11.5, anchor="end")
        f.step(x + w - 20, y + 21, step_n)
        f.line(x + 14, y + 38, x + w - 14, y + 38, "axis", arrow=False)

        bx0, bw = x + 116, 250
        for s in (0, 2, 4, 6, 8, 10):
            tx = bx0 + s * (bw / 10)
            f.line(tx, y + 48, tx, y + 126, "axis", arrow=False)
            f.mono(tx, y + 142, f":{s:02d}", "muted", 10.5, anchor="middle")

        f.mono(x + 16, y + 72, "P19 (ben)", "", 12, 600)
        f.rect(bx0, y + 56, p19_s * (bw / 10), 22, "cell-ok" if p19_s == 8 else "cell-hl", rx=3)
        f.mono(bx0 + p19_s * (bw / 10) + 6, y + 72, f"10:45:{p19_s:02d}", "okt" if p19_s == 8 else "hlt", 11.5, 600)

        f.mono(x + 16, y + 110, "P7 (priya)", "", 12, 600)
        f.rect(bx0, y + 94, p7_s * (bw / 10), 22, "cell-new", rx=3)
        f.mono(bx0 + p7_s * (bw / 10) + 6, y + 110, f"10:45:{p7_s:02d}", "newt", 11.5, 600)

        if missing_note:
            gx = bx0 + 5 * (bw / 10)
            gw = 3 * (bw / 10)
            f.rect(gx, y + 56, gw, 22, "tint-hl", rx=3)
            f.text(gx + gw / 2, y + 71, "gap!", "hlt", 11, 700, "middle")

        f.pill(x + 16, y + 150, 224, 22, f"applied_through = min = 10:45:{app_s:02d}", tone, mono=True, size=11)

    rep_card(24, 52, "Replica A (served page 1)", "read = 10:45:08", 8, 2, 2, "new", 1)
    rep_card(508, 52, "Replica B (failover candidate)", "after A restarts", 5, 4, 4, "hl", 2, missing_note=True)

    f.rect(24, 246, 448, 50, "tint-hl", rx=6)
    f.text(40, 267, "Unsafe check: B.applied_through (:04) >= A.applied_through (:02)", "hlt", 12, 650)
    f.text(40, 285, "Passes, yet B misses Ben's P19 posts between :05 and :08.", "muted", 11.5)

    f.rect(508, 246, 448, 50, "tint-ok", rx=6)
    f.step(528, 271, 3)
    f.text(548, 267, "Safe rule: B.applied_through > A.read_time (:08) + clock skew", "okt", 12, 650)
    f.text(548, 285, "Every partition on B now includes everything committed before A's read.", "muted", 11.5)

    f.save()


# ---------------------------------------------------------------------------
# 06: Late-Commit Gantt Timeline & 60s Overlap Refresh
# ---------------------------------------------------------------------------
def fig06_late_post():
    f = Fig(
        "06-late-post.svg",
        980,
        365,
        "Late-committing post and 60-second refresh overlap",
        "Priya's p930 gets its ID at 11:10:00 but commits at 11:10:09, after Nova's p931. Asking only for IDs above p931 misses p930; reading down to 60 seconds before p931 finds it.",
    )
    f.text(24, 28, "Late-committing post during a Following refresh", "", 16, 700)
    f.text(956, 28, "Snowflake IDs are minted before the database transaction commits", "muted", 12, anchor="end")

    f.rect(24, 46, 932, 166, "panel", rx=10)
    x0, px = 158, 37.5

    def tx(s):
        return x0 + s * px

    f.line(tx(0), 178, tx(20.5), 178, "axis", arrow=False)
    for s in (0, 2, 5, 9, 15, 20):
        f.line(tx(s), 173, tx(s), 183, "axis", arrow=False)
        f.mono(tx(s), 199, f"11:10:{s:02d}", "muted", 11, anchor="middle")

    f.text(40, 88, "Priya's p930", "", 13.5, 650)
    f.rect(tx(0), 68, 9 * px, 30, "cell-hl", rx=5)
    f.text(tx(4.5), 88, "ID minted :00 -> commits :09 (9 s slow)", "hlt", 12, 600, "middle")
    f.step(tx(9) + 18, 83, 1)

    f.text(40, 134, "Nova's p931", "", 13.5, 650)
    f.rect(tx(2), 114, 1.4 * px, 30, "cell-ok", rx=5)
    f.text(tx(3.4) + 10, 134, "ID :02 -> commits :03", "okt", 12, 600)

    f.line(tx(5), 148, tx(5), 174, "ln-new")
    f.text(tx(5) + 8, 163, "Maya loads feed (known_top = p931)", "newt", 12, 600)
    f.line(tx(20), 148, tx(20), 174, "ln-ok")
    f.text(tx(20) - 8, 163, "Maya refreshes", "okt", 12, 600, "end")

    f.rect(24, 228, 454, 120, "panel", rx=10)
    f.text(40, 252, "ASK ONLY FOR IDS > p931", "band")
    f.step(454, 248, 2)
    f.rect(40, 268, 92, 36, "cell-new", rx=5)
    f.mono(86, 291, "p931", "", 13.5, 650, "middle")
    f.rect(146, 268, 92, 36, "cell-hl", rx=5)
    f.mono(192, 291, "p930", "hlt", 13.5, 650, "middle")
    f.pill(252, 273, 126, 26, "missed forever ×", "hl", size=11.5)
    f.text(40, 330, "p930 < p931, so the query stops above it.", "muted", 12)

    f.rect(502, 228, 454, 120, "panel", rx=10)
    f.text(518, 252, "READ DOWN TO 60 S BEFORE p931", "band")
    f.step(932, 248, 3)
    f.rect(518, 268, 92, 36, "cell-new", rx=5)
    f.mono(564, 291, "p931", "", 13.5, 650, "middle")
    f.rect(624, 268, 92, 36, "cell-ok", rx=5)
    f.mono(670, 291, "p930", "okt", 13.5, 650, "middle")
    f.pill(730, 273, 132, 26, "found & deduped ✓", "ok", size=11.5)
    f.text(518, 330, "Scans to 11:09:02, returns caught_up: true.", "muted", 12)

    f.save()


# ---------------------------------------------------------------------------
# 07: Viewer-Sharded Social Graph Layout & Dual-Shard Versioned Block
# ---------------------------------------------------------------------------
def fig07_graph_store_schema():
    f = Fig(
        "07-graph-store-schema.svg",
        980,
        448,
        "Viewer-sharded social graph schema and dual-shard block mutation",
        "Maya's viewer record lives on Maya's shard and Lee's on Lee's shard. Blocking Lee runs one row-locked transaction on Maya's shard saving version 5 and an outbox row, then a second row-locked transaction on Lee's shard, and clears both caches before returning 200.",
    )
    f.text(24, 28, "Authoritative social graph store (sharded by viewer) and versioned block", "", 16, 700)
    f.text(956, 28, "Maya blocks Lee (v5) · no global follower list needed", "muted", 12, anchor="end")

    # Left: Maya's shard
    f.rect(24, 48, 434, 316, "panel", rx=10)
    f.text(40, 70, "MAYA'S SHARD", "band")
    f.pill(240, 54, 174, 22, "LOCK users(maya)", "new", mono=True, size=10.5)
    f.step(436, 65, 1)

    h1 = f.table_card(
        40, 84, 402, "blocks & blocked_by", "PK (user_id, target_id)",
        [
            ("blocks(maya, lee)", "active=true · v5", "ok"),
            ("blocked_by(maya, *)", "who blocked Maya", ""),
        ],
        accent="ok",
    )
    y2 = 84 + h1 + 10
    h2 = f.table_card(
        40, y2, 402, "following & mutes", "PK (user_id, account_id)",
        [
            ("following(maya, lee)", "DELETED", "hl"),
            ("following(maya, ben)", "active", ""),
        ],
        accent="hl",
    )
    y3 = y2 + h2 + 10
    f.table_card(
        40, y3, 402, "graph_outbox", "PK (user_id, outbox_id)",
        [
            ("(maya, 91)", "BLOCK lee · v5 -> Lee's shard", "new"),
        ],
        accent="new",
    )

    # Arrow between shards
    f.path("M458,206 H518", "ln")
    f.mono(488, 195, "v5", "newt", 12, 700, "middle")

    # Right: Lee's shard
    f.rect(522, 48, 434, 316, "panel", rx=10)
    f.text(538, 70, "LEE'S SHARD", "band")
    f.pill(746, 54, 166, 22, "LOCK users(lee)", "new", mono=True, size=10.5)
    f.step(934, 65, 2)

    rh1 = f.table_card(
        538, 84, 402, "blocked_by", "PK (user_id, blocker_id)",
        [
            ("blocked_by(lee, maya)", "active=true · v5", "ok"),
            ("guard", "apply only if v5 > stored", "new"),
        ],
        accent="ok",
    )
    ry2 = 84 + rh1 + 10
    rh2 = f.table_card(
        538, ry2, 402, "following", "PK (user_id, account_id)",
        [
            ("following(lee, maya)", "DELETED", "hl"),
        ],
        accent="hl",
    )
    ry3 = ry2 + rh2 + 12
    f.rect(538, ry3, 402, 72, "tint-new", rx=6)
    f.text(552, ry3 + 22, "Concurrent follow serialization", "newt", 12.5, 650)
    f.text(552, ry3 + 42, "Follows lock users(lee) in the same transaction.", "muted", 11.5)
    f.text(552, ry3 + 59, "Follow-first is deleted by step 2; block-first refuses follow.", "muted", 11.5)

    # Bottom step 3: cache clear + status
    f.path("M739,364 V384", "ln-ok")
    f.rect(24, 386, 932, 46, "tint-ok", rx=8)
    f.step(48, 409, 3)
    f.text(72, 406, "Clear Maya's and Lee's viewer caches, then return 200 OK.", "okt", 13, 650)
    f.text(72, 424, "If step 2 or cache clear misses its deadline, return 202 Accepted while an outbox worker retries.", "muted", 11.5)

    f.save()


# ---------------------------------------------------------------------------
# 08: Delete & Cache Lease Race (Sequence Diagram)
# ---------------------------------------------------------------------------
def fig08_delete_and_cache():
    f = Fig(
        "08-delete-and-cache.svg",
        980,
        450,
        "Post delete race with and without a cache lease",
        "Without a lease, a concurrent cache miss reads live p912 before Ben deletes it and writes the stale post back after invalidation. With a lease token t1, invalidation cancels t1 so the cache rejects the stale write.",
    )
    f.text(24, 28, "Preventing a deleted post (p912) from returning to cache", "", 16, 700)
    f.text(956, 28, "Home misses read leader · remote caches clear via local replica CDC", "muted", 12, anchor="end")

    def seq(x, title, lease):
        w = 456
        f.rect(x, 48, w, 384, "panel", rx=10)
        f.text(x + 16, 70, title, "band")
        cols = [x + 84, x + 228, x + 372]
        for cx, lab in zip(cols, ("Feed Server", "Post Cache", "Post DB")):
            f.rect(cx - 56, 84, 112, 30, "box", rx=5)
            f.text(cx, 103, lab, "", 12.5, 650, "middle")
            f.line(cx, 114, cx, 356, "axis", arrow=False)
        a, c, d = cols

        y = 142
        f.step(x + 18, y, 1)
        f.line(a, y, c - 3, y, "ln-grey")
        f.text((a + c) / 2, y - 7, "GET p912 -> miss", "", 11.5, anchor="middle")
        if lease:
            f.text((a + c) / 2, y + 16, "returns lease t1", "newt", 11.5, 600, "middle")

        y = 192
        f.step(x + 18, y, 2)
        f.line(d, y, a + 3, y, "ln-grey")
        f.text((c + d) / 2, y - 7, "reads p912: live", "", 11.5, anchor="middle")

        y = 240
        f.step(x + 18, y, 3)
        f.rect(d - 64, y - 15, 128, 30, "cell-hl", rx=4)
        f.text(d, y + 4, "p912: deleted", "hlt", 12, 650, "middle")
        f.text((a + c) / 2, y + 4, "Ben deletes p912", "muted", 11.5, anchor="middle")

        y = 288
        f.step(x + 18, y, 4)
        f.rect(c - 78, y - 15, 156, 30, "cell-new" if lease else "cell", rx=4)
        f.text(c, y + 4, "DEL p912 + cancel t1" if lease else "DEL p912", "newt" if lease else "", 11.5, 600, "middle")

        y = 338
        f.step(x + 18, y, 5)
        f.line(a, y, c - 3, y, "ln-ok" if lease else "ln-hl")
        f.text((a + c) / 2, y - 7, "SET p912 (t1)" if lease else "SET p912 (live)", "okt" if lease else "hlt", 11.5, 600, "middle")

        f.rect(x + 16, 370, w - 32, 46, "tint-ok" if lease else "tint-hl", rx=6)
        f.text(
            x + w / 2, 398,
            "Rejected: token t1 was cancelled ✓" if lease else "Bug: deleted p912 is cached again ×",
            "okt" if lease else "hlt", 12.5, 650, "middle",
        )

    seq(24, "WITHOUT A LEASE", False)
    seq(500, "WITH A LEASE (LUA SAME-SLOT)", True)
    f.save()


# ---------------------------------------------------------------------------
# 09: Ranked Home Tapering Funnel & Per-Page Serve Path
# ---------------------------------------------------------------------------
def fig09_ranked_home():
    f = Fig(
        "09-ranked-home.svg",
        980,
        382,
        "Home ranking funnel and per-page visibility check",
        "Building a new Home session combines up to 500 followed posts and 500 recommendations, filters older, seen, duplicate, and blocked items, pre-scores 500, ranks with the ML model, and saves the top 200 for 10 minutes. Each page slices 25 posts, hydrates, and re-checks visibility.",
    )
    f.text(24, 28, "Home ranking funnel and per-page serving", "", 16, 700)
    f.text(956, 28, "104K new lists/s peak · 52M scores/s · 212 GB live lists", "muted", 12, anchor="end")

    # Draw both outer panels first so cross-band arrow sits cleanly on top
    f.rect(24, 46, 932, 186, "panel", rx=10)
    f.rect(24, 254, 932, 110, "panel", rx=10)

    # Top panel contents
    f.text(40, 68, "ONCE PER NEW HOME SESSION (10 MIN TTL)", "band")
    f.node(40, 82, 170, 56, "Recent-post index", "≤500 followed (50/auth)", accent="ok")
    f.node(40, 152, 170, 56, "Recommendations", "≤500 (≤100 explore)", accent="new")
    f.path("M210,110 C230,110 230,136 250,136", "ln-ok")
    f.path("M210,180 C230,180 230,154 250,154", "ln-new")
    f.step(230, 145, 1)

    stages = [
        (254, 168, 128, 108, "Filter & dedup", ">48h · Bloom seen · blocked", "#f4f5f3", "#c9cec7"),
        (434, 156, 108, 90, "Fast pre-score", "keep ≤500 (+ explore)", "#eef1f2", "#596d7d"),
        (602, 164, 90, 72, "ML Ranker", "diversity + explore slots", "#eef1f2", "#596d7d"),
    ]
    cy = 145
    for x, w, h1, h2, t, sub, fill, stroke in stages:
        pts = f"{x},{cy - h1 / 2} {x + w},{cy - h2 / 2} {x + w},{cy + h2 / 2} {x},{cy + h1 / 2}"
        f.el.append(f'<polygon points="{pts}" fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>')
        f.text(x + w / 2, cy - 4, t, "", 13, 650, "middle")
        f.text(x + w / 2, cy + 14, sub, "muted", 11, anchor="middle")
    f.line(422, cy, 433, cy, "ln-grey")
    f.line(590, cy, 601, cy, "ln-grey")
    f.line(766, cy, 788, cy, "ln")
    f.step(684, 80, 2)

    f.node(792, 104, 148, 82, "Ranked List", "≤200 IDs + source", accent="ink", sub2="3.4 KB · 10 min")

    # Bottom panel contents
    f.text(40, 276, "ON EVERY PAGE LOAD", "band")
    f.node(736, 288, 204, 60, "Slice ranked list", "cursor: (list_id, pos)", accent="new")
    f.line(736, 318, 682, 318, "ln-grey")
    f.node(456, 288, 224, 60, "Hydrate posts & authors", "fetch ~30 for 25-post page", accent="new")
    f.line(456, 318, 404, 318, "ln-ok")
    f.octagon(210, 286, 192, 64, "Visibility Gate", "re-check blocks & source", tone="ok")
    f.step(306, 276, 3)
    f.line(210, 318, 158, 318, "ln-ok")
    f.rect(40, 292, 116, 52, "tint-ok", rx=6)
    f.text(98, 315, "Home page", "okt", 13.5, 650, "middle")
    f.text(98, 333, "25 visible posts", "muted", 11.5, anchor="middle")

    # Cross-band downward arrow on top
    f.path("M866,186 V285", "ln-ok")
    f.text(854, 246, "next 25+ IDs", "okt", 12, 600, "end")

    f.save()


# ---------------------------------------------------------------------------
# 10: Follow Race in Stored Timelines
# ---------------------------------------------------------------------------
def fig10_follow_race():
    f = Fig(
        "10-follow-race.svg",
        980,
        365,
        "Follow race when Sam follows Ben during p912 in stored timelines",
        "Copying Ben's old posts before adding Sam to Ben's follower list lets p912 slip between the copy and fan-out. Saving Sam's follower row first guarantees at least one path delivers p912.",
    )
    f.text(24, 28, "Closing the new-follower race in stored timelines", "", 16, 700)
    f.text(956, 28, "Sam follows Ben concurrently with Ben publishing p912", "muted", 12, anchor="end")

    def race(x, title, rows, verdict, ok):
        w = 456
        f.rect(x, 48, w, 298, "panel", rx=10)
        f.text(x + 16, 70, title, "band")
        f.text(x + 136, 94, "Sam's follow", "muted", 12, 600, "middle")
        f.text(x + 344, 94, "Ben's post & fan-out", "muted", 12, 600, "middle")
        f.line(x + 240, 86, x + 240, 280, "axis", arrow=False)
        for i, (lane, l1, l2, cls) in enumerate(rows):
            y = 104 + i * 44
            f.step(x + 22, y + 18, i + 1)
            bx = x + 44 if lane == 0 else x + 252
            f.rect(bx, y, 188, 36, cls, rx=5)
            f.text(bx + 10, y + 16, l1, "hlt" if cls == "cell-hl" else ("okt" if cls == "cell-ok" else ""), 12, 650)
            f.text(bx + 10, y + 30, l2, "muted", 11)
        f.rect(x + 16, 288, w - 32, 44, "tint-ok" if ok else "tint-hl", rx=6)
        f.text(x + w / 2, 315, verdict, "okt" if ok else "hlt", 12.5, 650, "middle")

    race(
        24, "COPY FIRST, THEN SAVE FOLLOWER (BUG)",
        [
            (0, "Copy Ben's recent posts", "p912 not committed yet", "cell-hl"),
            (1, "p912 commits", "in Post DB", "cell"),
            (1, "Fan-out reads followers", "Sam missing from list", "cell-hl"),
            (0, "Save Sam's follower row", "too late for both paths", "cell"),
        ],
        "p912 missed in 7 of 20 interleavings ×", False,
    )
    race(
        500, "SAVE FOLLOWER FIRST, THEN COPY (SAFE)",
        [
            (1, "p912 commits", "in Post DB", "cell"),
            (1, "Fan-out reads followers", "Sam missing -> ran earlier", "cell"),
            (0, "Save Sam's follower row", "committed before copy", "cell-new"),
            (0, "Copy Ben's recent posts", "leader read sees p912", "cell-ok"),
        ],
        "0 of 20 missed · sorted set dedups overlap ✓", True,
    )
    f.save()


# ---------------------------------------------------------------------------
# 11: Multi-Region Homing & Fenced Graph Failover
# ---------------------------------------------------------------------------
def fig11_regions():
    f = Fig(
        "11-regions.svg",
        980,
        458,
        "Multi-region replication and fenced graph failover",
        "Ben's posts replicate asynchronously from us-east to post replicas in ap-northeast and ap-southeast, where local CDC updates a full recent-post index. Maya's graph replicates synchronously from ap-northeast to ap-southeast under a 3-region consensus epoch lease.",
    )
    f.text(24, 28, "Multi-region replication and fenced graph failover", "", 16, 700)
    f.text(956, 28, "90 index replicas total (30/region) · 3.6 MB/s events · 18 MB/s full rows", "muted", 12, anchor="end")

    cols = [
        (24, "US-EAST", "Ben's home region"),
        (344, "AP-NORTHEAST", "Maya's home region"),
        (664, "AP-SOUTHEAST", "Maya's graph standby"),
    ]
    for x, name, sub in cols:
        f.rect(x, 48, 292, 338, "panel", rx=10)
        f.text(x + 14, 70, name, "band")
        f.text(x + 278, 70, sub, "muted", 11.5, anchor="end")

    for i, (x, *_r) in enumerate(cols):
        f.cylinder(
            x + 36, 128, 220, 60,
            "Post DB (leader)" if i == 0 else "Post DB (replica)",
            "Ben's writes" if i == 0 else "local read & CDC source",
            tone="ok" if i == 0 else "default",
            ry=7,
        )
        f.line(x + 146, 188, x + 146, 210, "ln-grey")
        f.node(x + 36, 212, 220, 38, "Local CDC & Kafka", None, accent="new")
        f.line(x + 146, 250, x + 146, 268, "ln-grey")
        f.stack(x + 32, 278, 220, 44, "Full Recent-Post Index", "30 replicas · 7d global", accent="ok")

    # Async DB replication cleanly in open band y=96..126
    f.path("M170,126 V100 H490 V126", "ln-dash")
    f.path("M490,100 H810 V126", "ln-dash")
    f.text(330, 93, "async post replication", "muted", 11.5, anchor="middle")
    f.text(650, 93, "async post replication", "muted", 11.5, anchor="middle")
    f.step(330, 114, 1)

    # Bottom row inside regions: Feed + Graph sync
    f.node(60, 334, 220, 40, "US Feed Service", None, accent="new")
    f.node(356, 334, 118, 40, "Feed Svc", None, accent="new")
    f.cylinder(486, 326, 138, 52, "Maya Graph", "leader", tone="ok", ry=6.5)
    f.line(474, 354, 484, 354, "ln-grey")

    f.cylinder(736, 326, 198, 52, "Maya Graph (standby)", "holds every block", tone="ok", ry=6.5)
    f.path("M624,354 H734", "ln-ok")
    f.step(679, 354, 2)

    # Bottom consensus lease bar
    f.octagon(260, 400, 460, 46, "3-Region Consensus Lease (epoch fencing)", "raises epoch · waits old lease + skew · keys include epoch", tone="new")
    f.step(240, 423, 3)
    f.line(555, 400, 555, 380, "ln-dash-new")
    f.path("M720,423 H835 V380", "ln-dash-new")

    f.save()


# ---------------------------------------------------------------------------
# 12: Full Evolved Architecture (Synthesis - Section 11, clean channel routing)
# ---------------------------------------------------------------------------
def fig12_evolved_architecture():
    f = Fig(
        "12-evolved-architecture.svg",
        1060,
        610,
        "Full evolved three-plane Pixie architecture",
        "Complete three-plane synthesis architecture: Plane 1 handles client gateway, post and graph writes, and presigned media; Plane 2 orchestrates feed serving, in-memory recent-post index replicas, Home recommendations and ranking, ranked lists, daily Bloom filters, and leased caches; Plane 3 holds author-sharded post databases with outbox CDC and Kafka, viewer-sharded graph databases, and multi-region consensus leases.",
    )
    f.text(24, 26, "Full evolved architecture (single-region serving with multi-region replication)", "", 16, 700)
    f.text(1036, 26, "Every component earned in Sections 3 through 10", "muted", 12, anchor="end")

    # Plane 1: y=44..156 (clear 24px routing channel below at y=156..180)
    f.rect(20, 44, 1020, 112, "panel", rx=10)
    f.text(36, 64, "PLANE 1 · CLIENTS, GATEWAY, WRITE & MEDIA INGRESS", "band")

    f.stack(36, 86, 134, 54, "Client Apps", "Following · Home", accent="ink")
    f.node(218, 82, 136, 58, "API Gateway", "auth · rate limits", accent="new")
    f.node(406, 82, 152, 58, "Post Service", "Snowflake ID · dedup", accent="ok")
    f.node(602, 82, 154, 58, "Graph Service", "2-shard v-blocks", accent="ok")
    f.cylinder(806, 74, 216, 68, "Media Object Store + CDN", "presigned uploads · async purge", tone="default", ry=7)

    # Plane 1 horizontal arrows (clean, zero text crossing)
    f.line(178, 111, 216, 111, "ln")
    f.line(354, 111, 404, 111, "ln-ok")
    f.step(379, 96, 1)
    # Gateway -> Graph Service via dedicated clean drop line below boxes
    f.path("M302,140 V150 H656 V142", "ln-grey")
    # Client -> Media Object Store via clean dashed top-right arc above boxes
    f.path("M103,78 V70 H914 V73", "ln-dash")
    f.text(682, 65, "direct media upload & CDN fetch", "muted", 11, anchor="middle")

    # Plane 2: y=184..420 (clear 28px routing channel below at y=420..448)
    f.rect(20, 184, 1020, 236, "panel", rx=10)
    f.text(36, 205, "PLANE 2 · FEED SERVING, RECENT-POST INDEX, RANKING & LEASED CACHES", "band")

    # Column 1: Feed Service + Visibility Gate
    f.stack(36, 240, 168, 84, "Feed Service", "1 s hot cache · cursors", accent="ok", count_label="stateless fleet")
    f.octagon(44, 342, 160, 52, "Visibility Gate", "author + orig author", tone="ok")
    f.line(124, 324, 124, 340, "ln-ok", arrow=False)

    # Column 2: Recent-Post Index + Leased Redis Caches
    f.stack(266, 240, 212, 66, "Recent-Post Index", "140 GB · k-way merge", accent="ok", count_label="60/reg (30 in 3-reg)")
    f.node(266, 336, 212, 66, "Leased Redis Caches", "Viewer (900 GB) · Post · Acct", accent="new", sub2="Lua same-slot tokens")

    # Column 3: Recommendations & ML + Session/Seen Stores
    f.node(534, 232, 216, 74, "Recommendations & ML", "52M scores/s · 150 ms cap", accent="new", sub2="fallback: newest-first")
    f.node(534, 336, 216, 66, "Session & Seen Stores", "Ranked lists (212 GB, 10m)", accent="new", sub2="3 daily Bloom filters (810 GB)")

    # Column 4: Snapshotter + Floor Fallback
    f.node(806, 232, 216, 74, "Snapshotter Replica", "hourly 140 GB + offsets", accent="default", sub2="warms new replicas")
    f.node(806, 336, 216, 66, "Floor Fallback Path", "posts > 7d -> Post Shards", accent="hl", sub2="concurrency-capped")

    # Plane 2 internal arrows (clean alleys: y=216 corridor, x=204..264, x=478..532, x=750..804)
    f.line(212, 272, 264, 272, "ln-ok")
    f.step(238, 256, 4)
    f.path("M212,302 H238 V369 H264", "ln-new")
    # Feed Service -> Recommendations cleanly through open alley y=216
    f.path("M124,232 V216 H642 V230", "ln-new")
    # Recommendations -> Session & Seen
    f.line(642, 306, 642, 334, "ln-grey")
    f.step(664, 320, 5)
    # Leased Redis -> Session & Seen (dashed) and Feed -> Floor Fallback via y=412
    f.path("M478,369 H532", "ln-dash")
    f.path("M204,386 H238 V412 H914 V404", "ln-dash-hl")

    # Plane 3: y=448..592
    f.rect(20, 448, 1020, 144, "panel", rx=10)
    f.text(36, 468, "PLANE 3 · AUTHORITATIVE STORAGE, CDC STREAMS & MULTI-REGION FENCING", "band")

    f.cylinder(36, 488, 224, 82, "Post DB (256 shards)", "by author_id · posts+idem+outbox", tone="ok", ry=7.5)
    f.node(308, 496, 146, 68, "CDC + Kafka", "256 partitions + hb", accent="new")
    f.cylinder(508, 488, 224, 82, "Graph DB (sharded)", "by viewer_id · sync 2-region", tone="ok", ry=7.5)
    f.octagon(788, 494, 234, 70, "3-Region Consensus Lease", "epoch fencing · failover", tone="new")

    # Cross-plane wires cleanly routed in margins & dedicated non-overlapping channels
    # (3) API Gateway -> Feed Service via channel y=170
    f.path("M272,140 V170 H88 V230", "ln-ok")
    f.step(180, 170, 3)

    # (2) Post Service -> Post DB cleanly via alley x=494 -> bottom lane y=440 -> Post DB
    f.path("M482,140 V170 H498 V440 H148 V486", "ln-ok")
    f.step(498, 320, 2)

    # Post DB -> CDC + Kafka
    f.line(260, 530, 306, 530, "ln-ok")

    # CDC + Kafka -> Recent-Post Index (lane y=428 -> alley x=250 -> Index)
    f.path("M372,496 V428 H250 V288 H264", "ln-ok")

    # CDC + Kafka -> Snapshotter (lane y=434 -> far right gutter x=1032 -> Snapshotter)
    f.path("M410,496 V434 H1032 V269 H1024", "ln-dash")

    # Graph Service -> Graph DB (down through right-middle alley x=774 -> lane y=440 -> Graph DB)
    f.path("M679,140 V170 H774 V440 H646 V486", "ln-ok")

    # Leased Redis Caches miss -> Graph DB (lane y=422)
    f.path("M372,402 V422 H590 V486", "ln-dash")

    # Graph DB <-> 3-Region Consensus Lease
    f.line(732, 530, 786, 530, "ln-dash-new")
    f.step(759, 514, 6)

    f.save()


# ---------------------------------------------------------------------------
# 13: Five-Stage Schematic Growth Staircase
# ---------------------------------------------------------------------------
def fig13_growth_stages():
    f = Fig(
        "13-growth-stages.svg",
        980,
        332,
        "Five-stage schematic growth staircase for Pixie",
        "Schematic staircase evolving from a single PostgreSQL database through the in-memory recent-post index, sharded post and graph databases with leased caches, Home ML ranking with session lists and Bloom filters, and finally an author-sharded index with multi-region failover.",
    )
    f.text(24, 28, "Growth stages and operational upgrade triggers (schematic)", "", 16, 700)
    f.text(956, 28, "Adopt each stage only when its measured trigger hits", "muted", 12, anchor="end")

    stages = [
        ("Stage 1 · Baseline", "1 PostgreSQL DB", "LATERAL join on read", None),
        ("Stage 2 · Index", "Outbox + CDC + Kafka", "Full in-memory index", ">50K lookups/s"),
        ("Stage 3 · Shards", "Author & viewer shards", "Leased Redis caches", ">1 DB primary"),
        ("Stage 4 · Home ML", "Ranker + 10m lists", "3 daily Bloom filters", "Ranking launch"),
        ("Stage 5 · Global", "Author-sharded index", "3-region fenced failover", ">1 host RAM / RPO"),
    ]
    w, h = 166, 74
    stride = 192
    for i, (title, l1, l2, trigger) in enumerate(stages):
        x = 24 + i * stride
        y = 228 - i * 40
        acc = "ok" if i in (1, 4) else "new"
        f.bar_rect(x, y, w, h, acc, rx=6)
        f.text(x + 12, y + 22, title, "", 13, 700)
        f.text(x + 12, y + 42, l1, "", 11.5)
        f.text(x + 12, y + 59, l2, "muted", 11)
        if i > 0:
            px = 24 + (i - 1) * stride + w
            py = 228 - (i - 1) * stride * 0 - (i - 1) * 40 + 37
            mid = px + (x - px) / 2
            f.path(f"M{px},{py} H{mid} V{y + 37} H{x - 2}", "ln-grey")
            f.pill(x + 2, y + h + 8, 126, 21, trigger, "hl", size=10.5)

    f.save()


if __name__ == "__main__":
    fig00_overview()
    fig01_sizing()
    fig02_baseline()
    fig03_post_store_schema()
    fig04_index_merge()
    fig05_replica_handoff()
    fig06_late_post()
    fig07_graph_store_schema()
    fig08_delete_and_cache()
    fig09_ranked_home()
    fig10_follow_race()
    fig11_regions()
    fig12_evolved_architecture()
    fig13_growth_stages()
