"""Figures for markdown/system-design/10-problems/18-web-crawler.md.

Uses the classes and colours of scripts/object-storage-figures.py: grey for
baseline parts, blue for the active path or new mechanism, orange for a trap,
failure or cost, green for a safe or durable outcome.

Running example: https://news.pune.example/metro/line-3.

Usage:
  python3 scripts/web-crawler-figures.py markdown/system-design/10-problems/assets/web-crawler
"""
import html
import os
import sys

ROOT = sys.argv[1]

STYLE = """
  text { font-family: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; fill: #1f2933; white-space: pre; }
  .mono { font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; }
  .muted { fill: #5b6573; }
  .okt { fill: #2f8a4a; }
  .hlt { fill: #c8741f; }
  .newt { fill: #3b6fd8; }
  .band { font-size: 13px; font-weight: 600; letter-spacing: 0.8px; fill: #5b6573; }
  .panel { fill: #f4f6fa; stroke: #d5dbe6; stroke-width: 1.5; }
  .panel-hl { fill: #fef9f3; stroke: #e6bf92; stroke-width: 1.5; }
  .panel-new { fill: #f2f6fe; stroke: #b8cef6; stroke-width: 1.5; }
  .panel-ok { fill: #f2fbf4; stroke: #a8dab6; stroke-width: 1.5; }
  .box { fill: #ffffff; stroke: #c9ced6; stroke-width: 1.5; }
  .box-ink { fill: #ffffff; stroke: #1f2933; stroke-width: 1.5; }
  .box-new { fill: #ffffff; stroke: #3b6fd8; stroke-width: 2.5; }
  .box-hl { fill: #fdf3e7; stroke: #c8741f; stroke-width: 2; }
  .box-ok { fill: #e4f4e8; stroke: #2f8a4a; stroke-width: 2; }
  .cell { fill: #eef0f3; stroke: #c9ced6; stroke-width: 1; }
  .cell-new { fill: #e3ecfb; stroke: #3b6fd8; stroke-width: 1.5; }
  .cell-hl { fill: #fdf3e7; stroke: #c8741f; stroke-width: 1.5; }
  .cell-ok { fill: #e4f4e8; stroke: #2f8a4a; stroke-width: 1.5; }
  .ln { stroke: #1f2933; stroke-width: 2; fill: none; }
  .ln-grey { stroke: #5b6573; stroke-width: 2; fill: none; }
  .ln-hl { stroke: #c8741f; stroke-width: 2.5; fill: none; }
  .ln-new { stroke: #3b6fd8; stroke-width: 2; fill: none; }
  .ln-ok { stroke: #2f8a4a; stroke-width: 2; fill: none; }
  .ln-dash { stroke: #5b6573; stroke-width: 1.5; fill: none; stroke-dasharray: 6 5; }
  .ln-dash-hl { stroke: #c8741f; stroke-width: 1.5; fill: none; stroke-dasharray: 6 5; }
  .head { fill: #1f2933; }
  .head-mute { fill: #5b6573; }
  .head-hl { fill: #c8741f; }
  .head-new { fill: #3b6fd8; }
  .head-ok { fill: #2f8a4a; }
  .dot { fill: #1f2933; }
  .dot-t { fill: #ffffff; font-size: 13px; font-weight: 700; }
"""

DEFS = """  <defs>
    <marker id="h" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto"><path class="head" d="M0,0 L10,5 L0,10 z"/></marker>
    <marker id="hm" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto"><path class="head-mute" d="M0,0 L10,5 L0,10 z"/></marker>
    <marker id="ho" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto"><path class="head-hl" d="M0,0 L10,5 L0,10 z"/></marker>
    <marker id="hb" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto"><path class="head-new" d="M0,0 L10,5 L0,10 z"/></marker>
    <marker id="hg" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto"><path class="head-ok" d="M0,0 L10,5 L0,10 z"/></marker>
  </defs>"""

HEADS = {
    "ln": "h",
    "ln-grey": "hm",
    "ln-dash": "hm",
    "ln-dash-hl": "ho",
    "ln-hl": "ho",
    "ln-new": "hb",
    "ln-ok": "hg",
}


class Fig:
    def __init__(self, name, w, h, label):
        self.name, self.w, self.h, self.label = name, w, h, label
        self.el = []

    def rect(self, x, y, w, h, cls="box", rx=8):
        self.el.append(f'<rect class="{cls}" x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}"/>')

    def text(self, x, y, s, cls="", size=15, weight=None, anchor="start"):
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

    def step(self, cx, cy, n):
        self.el.append(f'<circle class="dot" cx="{cx}" cy="{cy}" r="11"/>')
        self.text(cx, cy + 4.5, str(n), "dot-t", 13, anchor="middle")

    def node(self, x, y, w, h, title, sub=None, cls="box", sub2=None, title_cls=""):
        self.rect(x, y, w, h, cls)
        lines = 1 + (sub is not None) + (sub2 is not None)
        top = y + h / 2 - (lines - 1) * 10 + 5
        self.text(x + w / 2, top, title, title_cls, 15, 600, "middle")
        if sub is not None:
            self.text(x + w / 2, top + 20, sub, "muted", 13, anchor="middle")
        if sub2 is not None:
            self.text(x + w / 2, top + 40, sub2, "muted", 13, anchor="middle")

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


def title(f, value):
    f.text(24, 34, value, size=22, weight=650)


def label(f, x, y, value, cls="muted", size=14):
    f.text(x, y, value, cls, size, anchor="middle")


def table(f, x, y, columns, values, highlights=()):
    """Draw the fields and one example record as a pair of aligned rows."""
    width = sum(column_width for _, column_width in columns)
    f.rect(x, y, width, 31, "panel", rx=0)
    f.rect(x, y + 31, width, 37, "box", rx=0)
    left = x
    for number, ((field, column_width), value) in enumerate(zip(columns, values, strict=True)):
        if number in highlights:
            f.rect(left, y + 31, column_width, 37, "cell-new", rx=0)
        if number:
            f.path(f"M{left},{y} V{y + 68}", "ln-dash", arrow=False)
        f.mono(left + 10, y + 21, field, "muted", 14, 600)
        f.mono(left + 10, y + 55, value, size=15)
        left += column_width


def one_page():
    f = Fig("01-one-page-lifecycle.svg", 1180, 224, "One article becomes saved content and new links to crawl")
    title(f, "Crawling a Pune metro update")
    f.node(24, 72, 244, 70, "Pune news homepage", "Starting URL", "box")
    f.node(390, 72, 310, 70, "Fetch the metro article", "news.pune.example/metro/line-3", "box-new")
    f.node(858, 60, 298, 65, "Save the article", "Search can read it later", "box-ok")
    f.node(858, 145, 298, 65, "Queue newly found links", "More work for the scheduler", "box")
    f.path("M268,107 H390", "ln-new")
    label(f, 329, 96, "article link", "newt")
    f.path("M700,107 H776 V92 H858", "ln-ok")
    f.path("M776,107 V178 H858", "ln-grey")
    f.step(38, 72, 1)
    f.step(404, 72, 2)
    f.step(872, 60, 3)
    f.save()


def canonicalization():
    f = Fig("02-url-canonicalization.svg", 1180, 302, "Two links normalize to one URL, one partition and one record")
    title(f, "From publisher links to one URL key")
    f.mono(24, 78, "https://news.pune.example/metro/line-3?utm_source=rss", size=16)
    f.mono(24, 116, "https://news.pune.example/metro/line-3#comments", size=16)
    f.path("M574,72 H666 V95 H756", "ln-new")
    f.path("M548,110 H666 V95", "ln-new", arrow=False)
    f.node(756, 60, 400, 70, "One canonical URL", "https://news.pune.example/metro/line-3", "box-new")
    f.step(770, 60, 1)
    f.path("M956,130 V167", "ln-new")
    f.node(756, 167, 400, 66, "Hash the hostname", "partition p14 → Shard 14")
    f.step(770, 167, 2)
    f.path("M756,200 H604", "ln-grey")
    label(f, 678, 189, "admit")
    f.node(24, 167, 580, 66, "Ordered key-value record on Shard 14", "(news.pune.example, h42)", "box-ok")
    f.step(38, 167, 3)
    f.text(24, 276, "h42 represents the hash of the canonical URL.", "muted", 15)
    f.save()


def architecture():
    f = Fig("03-architecture.svg", 1180, 478, "Control and data paths from host scheduling to the parser and indexer")
    title(f, "Crawler architecture")
    f.rect(24, 52, 1132, 88, "panel")
    f.text(40, 75, "CONTROL PLANE", "band")
    f.node(40, 86, 218, 38, "Seed & policy API")
    f.node(396, 86, 272, 38, "SQL: assignments & policies")
    f.node(830, 86, 308, 38, "Shard coordinator")
    f.path("M258,105 H396", "ln-grey")
    label(f, 327, 98, "policy")
    f.path("M830,105 H668", "ln-grey")
    label(f, 749, 98, "ownership")
    f.path("M90,124 V210", "ln-grey")
    f.text(103, 158, "seeds", "muted", 14)
    f.path("M534,124 V173 H190 V210", "ln-dash")
    label(f, 381, 163, "policy and ownership epoch")
    f.step(1138, 64, 1)

    f.text(268, 198, "DATA PLANE", "band")
    f.node(24, 210, 238, 65, "Frontier shard", "RocksDB state + outbox", "box-new")
    f.node(338, 210, 206, 65, "Fetch / render", "Rules, DNS, network I/O")
    f.node(624, 210, 215, 65, "Archive packer", "Seal WARC object")
    f.node(934, 210, 222, 65, "Object storage", "Durable WARC bytes", "box-ok")
    f.path("M262,243 H338", "ln-new")
    label(f, 300, 233, "lease", "newt")
    f.path("M544,243 H624", "ln-new")
    label(f, 584, 233, "HTML", "newt")
    f.path("M839,243 H934", "ln-ok")
    label(f, 885, 233, "write", "okt")
    f.path("M731,275 V305 H168 V275", "ln-ok")
    label(f, 451, 297, "ArchiveReady · durable pointer", "okt")
    f.step(38, 210, 2)
    f.step(638, 210, 3)

    f.node(24, 340, 238, 63, "Kafka · page.fetched", "Pointer event from outbox", "box-ok")
    f.node(338, 340, 206, 63, "Parser", "Reads WARC range")
    f.node(624, 340, 215, 63, "Kafka · page.indexable", "After duplicate check", "box-ok")
    f.node(934, 340, 222, 63, "Search indexer", "Consumes independently")
    f.path("M70,275 V340", "ln-ok")
    f.path("M262,373 H338", "ln-ok")
    f.path("M544,373 H624", "ln-ok")
    f.path("M839,373 H934", "ln-ok")
    f.path("M439,403 V447 H12 V248 H24", "ln-new")
    label(f, 225, 438, "Kafka · url.discovered", "newt")
    f.step(352, 340, 4)
    f.save()


def fetch_sequence():
    f = Fig("04-crawl-lifecycle.svg", 1180, 493, "A site lease ends before archive commit and event publication")
    title(f, "One HTTP visit to the Pune article")
    for x, name in ((170, "Shard 14"), (420, "HTTP worker"), (680, "Pune publisher"), (970, "Packer / object store")):
        f.node(x - 102, 61, 204, 42, name)
        f.path(f"M{x},103 V402", "ln-dash", arrow=False)
    f.path("M170,130 H420", "ln-new")
    label(f, 295, 119, "L9 · a19 · ETag v3", "newt")
    f.step(146, 130, 1)
    f.path("M420,175 H680", "ln-new")
    label(f, 550, 164, "GET · If-None-Match: v3", "newt")
    f.path("M680,216 H420", "ln-grey")
    label(f, 550, 205, "200 · ETag v4 · 0.5 s")
    f.step(397, 175, 2)
    f.path("M420,256 H170", "ln-new")
    label(f, 295, 245, "FetchDone · 10:00:00.5", "newt")
    f.step(397, 256, 3)
    f.node(24, 273, 306, 54, "Host ready again at 10:00:05.5", "This URL still awaits archive", "box-new")
    f.path("M420,324 H970", "ln-grey")
    label(f, 833, 313, "HTML for attempt a19 · seal WARC")
    f.path("M970,387 H170", "ln-ok")
    f.rect(344, 353, 472, 29, "box", rx=0)
    label(f, 580, 373, "ArchiveReady · crawl-0042.warc.gz · 100 MB + 25 KB", "okt")
    f.step(146, 387, 4)
    f.rect(24, 414, 1132, 56, "panel-ok")
    f.text(43, 449, "One shard commit", "okt", 16, 700)
    f.mono(223, 449, "URL next_visit_at = 16:00", size=16)
    f.mono(572, 449, "+  Outbox: page.fetched for a19", size=16)
    f.save()


def frontier():
    f = Fig("05-mercator-frontier.svg", 1180, 407, "Priority controls admission to host queues, while the readiness heap controls when hosts can be leased")
    title(f, "Pick work only from eligible hosts")
    f.node(24, 62, 260, 58, "Due URL entries", "Read the SSD due queue")
    f.node(378, 62, 263, 58, "Priority queues", "Give urgent URLs more turns", "box-new")
    f.node(737, 62, 419, 58, "Per-host waiting queues", "Bound the number of staged URLs")
    f.path("M284,91 H378", "ln-grey")
    f.path("M641,91 H737", "ln-new")
    label(f, 689, 81, "admit", "newt")
    f.step(392, 62, 1)
    f.text(24, 153, "AT 10:00:01", "band")
    xs = (24, 245, 602, 875)
    for x, name in zip(xs, ("Priority", "Per-host queue", "Earliest request time", "Scheduler decision"), strict=True):
        f.text(x + 15, 186, name, "muted", 16, 650)
    for y, tone, tier, host, when, decision in (
        (200, "panel-hl", "High", "Pune · metro service update", "10:00:05.5", "Wait"),
        (263, "panel-ok", "Normal", "Kochi · ferry timetable", "10:00:01.0", "Lease now"),
    ):
        f.rect(24, y, 1132, 50, tone)
        for x, value in zip(xs, (tier, host, when, decision), strict=True):
            f.text(x + 15, y + 31, value, size=17, weight=600 if x == 875 else None)
    f.step(801, 180, 2)
    f.path("M984,313 V343 H920", "ln-ok")
    f.node(518, 332, 402, 53, "Ready-host heap → worker", "Kochi is due and has no active lease", "box-ok")
    f.step(532, 332, 3)
    f.save()


def simhash():
    f = Fig("06-simhash-lsh.svg", 1180, 282, "Two matching fingerprint chunks retrieve candidates for a full fingerprint check")
    title(f, "Finding candidate copies of the metro article")
    table(f, 24, 66, (("Publisher", 252), ("Chunk 1", 220), ("Chunk 2", 220), ("Chunk 3", 220), ("Chunk 4", 220)),
          ("Pune original", "1011 0100 1101 0010", "0110 1001 1110 0101", "1100 0011 0101 1010", "0011 1101 0010 1111"), (2, 4))
    f.rect(24, 134, 1132, 37, "box", rx=0)
    for x, value, css in (
        (34, "Mumbai copy", ""), (286, "1011 0101 1101 0010", "hlt"),
        (506, "0110 1001 1110 0101", "newt"), (726, "1100 0011 0100 1010", "hlt"),
        (946, "0011 1101 0010 1111", "newt"),
    ):
        f.mono(x, 158, value, css, 15)
    f.step(1136, 67, 1)
    f.path("M606,171 V199", "ln-new")
    f.path("M1046,171 V199", "ln-new")
    label(f, 606, 218, "match on chunk 2", "newt")
    label(f, 1046, 218, "match on chunk 4", "newt")
    f.node(24, 212, 457, 51, "Full comparison: 2 bits differ", "Within the example threshold of 3", "box-ok")
    f.path("M606,222 V240 H481", "ln-ok")
    f.path("M1046,222 V240 H606", "ln-ok", arrow=False)
    f.step(38, 212, 2)
    f.save()


def fetch_safety():
    f = Fig("07-spider-traps.svg", 1180, 202, "Safety limits at admission, during requests and on parsed links")
    title(f, "Where the crawler limits work")
    for x, n, title_text, sub, sub2 in (
        (24, 1, "Before connecting", "Robots rules and origin budget", "Public network destinations only"),
        (414, 2, "During the response", "Request deadline", "Redirect and decoded-size limits"),
        (804, 3, "After parsing", "Host and URL-pattern caps", "Jaipur exam calendar: cap new links"),
    ):
        f.node(x, 72, 352, 104, title_text, sub, "box", sub2)
        f.step(x + 14, 72, n)
    f.path("M376,123 H414", "ln-grey")
    f.path("M766,123 H804", "ln-grey")
    f.save()


def render_path():
    f = Fig("08-js-rendering-pipeline.svg", 1180, 245, "A missing timetable goes through a separate browser visit and the same crawl budgets")
    title(f, "Fetching a Nashik bus timetable")
    f.node(24, 69, 226, 66, "HTTP fetch", "All 4,000 attempts/s", "box-new")
    f.node(346, 69, 224, 66, "Inspect the body", "Are the routes in the HTML?")
    f.node(916, 69, 240, 66, "Archive HTML", "Ordinary or rendered", "box-ok")
    f.node(346, 166, 292, 60, "Bounded render queue", "Original HTTP lease released")
    f.node(728, 166, 300, 60, "Scheduled browser visit", "Same network budgets", "box-new")
    f.path("M250,102 H346", "ln-new")
    label(f, 298, 91, "HTML", "newt")
    f.path("M570,102 H916", "ln-ok")
    label(f, 744, 91, "routes present", "okt")
    f.path("M443,135 V166", "ln-hl")
    f.text(458, 155, "empty shell · 400/s", "hlt", 14)
    f.path("M638,196 H728", "ln-new")
    label(f, 683, 184, "new lease", "newt")
    f.path("M1028,195 H1081 V135", "ln-ok")
    f.step(38, 69, 1)
    f.step(360, 69, 2)
    f.step(742, 166, 3)
    f.save()


def growth():
    f = Fig("09-growth-stages.svg", 1180, 217, "Four migration stages triggered by measured workload needs")
    title(f, "Growing the crawler in stages")
    for n, (x, name, sub, sub2) in enumerate((
        (24, "One crawler", "Disk-backed URL state", "Measure queue and request age"),
        (316, "Host shards", "Move whole host partitions", "When one node saturates"),
        (608, "Packed archives", "Introduce byte-range pointers", "When object count rises"),
        (900, "Browser and regions", "Add capacity independently", "When content or latency needs it"),
    ), 1):
        f.node(x, 68, 256, 110, name, sub, "box", sub2)
        f.step(x + 14, 68, n)
        if n < 4:
            f.path(f"M{x + 256},124 H{x + 292}", "ln-grey")
    f.save()


def state_layout():
    f = Fig("10-state-layout.svg", 1180, 526, "RocksDB host, URL, due queue and outbox records after the Pune fetch")
    title(f, "Shard 14 · RocksDB on SSD")
    f.text(24, 61, "Ordered key-value records after the Pune article commits", "muted", 16)
    records = (
        ("Host record", (("KEY · host", 302), ("lease_id / expiry", 260), ("owner_epoch", 200), ("next_allowed_at", 370)),
         ("news.pune.example", "—  /  —", "7", "10:00:05.5  (any Pune URL)"), (3,)),
        ("URL record", (("KEY · host + URL hash", 270), ("path · attempt", 210), ("ETag", 65), ("last_visit_at", 142), ("next_visit_at", 142), ("state · archive", 303)),
         ("news.pune.example · h42", "/metro/line-3 · a19", '"v4"', "10:00", "16:00", "scheduled · byte pointer"), (4,)),
        ("Due queue entry", (("KEY · due_at", 220), ("KEY · URL key", 470), ("priority", 222), ("job_kind", 220)),
         ("16:00", "news.pune.example · h42", "high", "HTTP"), ()),
        ("Outbox entry", (("KEY · event ID", 302), ("event", 332), ("archive pointer", 278), ("publish state", 220)),
         ("h42/a19", "page.fetched", "same as URL row", "pending"), ()),
    )
    for n, (name, cols, values, highlights) in enumerate(records, 1):
        y = 90 + (n - 1) * 106
        f.step(36, y, n)
        f.text(56, y + 5, name, size=17, weight=650)
        table(f, 24, y + 14, cols, values, highlights)
    f.save()


def archive_layout():
    f = Fig("11-archive-layout.svg", 1180, 470, "Relational assignment and policy records, and a byte range in a sealed WARC object")
    title(f, "Control database and archive layout")
    f.step(36, 69, 1)
    f.text(56, 74, "Control plane · relational SQL tables", size=18, weight=650)
    f.text(24, 108, "shard_assignment", "muted", 15)
    f.text(603, 108, "host_policy", "muted", 15)
    table(f, 24, 118, (("PK · part", 117), ("owner", 102), ("region", 95), ("epoch", 73), ("valid_until", 166)),
          ("p14", "Shard 14", "Mumbai", "7", "10:01:00"))
    table(f, 603, 118, (("PK · host", 209), ("blocked", 100), ("max_active", 122), ("delay_floor", 122)),
          ("news.pune.example", "false", "1", "1 s"))
    f.step(36, 228, 2)
    f.text(56, 233, "Object storage · immutable WARC file", size=18, weight=650)
    f.text(24, 261, "Pointer in URL row and event", "muted", 15)
    table(f, 24, 270, (("object_key", 340), ("byte_offset", 220), ("record_length", 250), ("expires_at", 322)),
          ("crawl-0042.warc.gz", "100 MB", "25 KB", "30 days after write"), (1, 2))
    f.path("M474,338 V355 H581 V384", "ln-ok")
    f.text(596, 367, "read byte range", "okt", 15)
    f.rect(24, 384, 350, 49, "panel", rx=0)
    f.rect(374, 384, 414, 49, "cell-ok", rx=0)
    f.rect(788, 384, 368, 49, "panel", rx=0)
    label(f, 199, 414, "Earlier compressed records")
    label(f, 581, 414, "Pune record · 25 KB", "okt", 17)
    label(f, 972, 414, "Later compressed records")
    f.mono(374, 453, "100 MB", size=15, anchor="middle")
    f.mono(788, 453, "100 MB + 25 KB", size=15, anchor="middle")
    f.save()


def recrawl():
    f = Fig("12-recrawl.svg", 1180, 217, "An unchanged article updates scheduling while a new body goes through archive and parsing")
    title(f, "Revisit the Pune article at 16:00")
    f.node(24, 89, 282, 66, "Article due again", "Stored ETag: v4", "box-new")
    f.node(406, 89, 264, 66, "Conditional GET", "If-None-Match: v4", "box-new")
    f.node(852, 55, 304, 60, "304 · no new body", "Update visit times", "box-ok")
    f.node(852, 137, 304, 60, "200 · body returned", "Archive, parse, adjust interval")
    f.path("M306,122 H406", "ln-new")
    label(f, 356, 111, "lease", "newt")
    f.path("M670,122 H742 V85 H852", "ln-ok")
    f.path("M742,122 V167 H852", "ln-new")
    f.step(38, 89, 1)
    f.step(866, 55, 2)
    f.step(866, 137, 3)
    f.save()


def handoff():
    f = Fig("13-ownership-handoff.svg", 1180, 239, "Mumbai stops granting leases, Hyderabad catches up, then takes ownership at epoch 8")
    title(f, "Move the Pune partition without overlapping requests")
    f.node(24, 68, 321, 99, "Mumbai · epoch 7", "Stop granting new leases", "box-hl", "Drain active network requests")
    f.node(430, 68, 321, 99, "Transfer committed state", "Copy host timers and due work", "box", "Catch up URL state and outbox")
    f.node(835, 68, 321, 99, "Hyderabad · epoch 8", "Coordinator switches owner", "box-new", "Resume after cooldown")
    f.path("M345,117 H430", "ln-grey")
    f.path("M751,117 H835", "ln-new")
    f.step(38, 68, 1)
    f.step(444, 68, 2)
    f.step(849, 68, 3)
    f.text(24, 210, "New leases pause during the handoff. Discovered links can wait in the event queue.", "muted", 16)
    f.save()


def sizing():
    f = Fig("14-sizing.svg", 1180, 306, "Rounded workload inputs yield link checks, archive throughput and HTTP concurrency")
    title(f, "Start with the monthly fetch budget")
    f.node(380, 65, 420, 78, "10B attempts ÷ 2.5M seconds", "≈ 4,000 attempts/s", "box-new")
    f.step(394, 65, 1)
    f.path("M590,143 V178 M200,178 H980", "ln-new", arrow=False)
    for n, (x, name, input_value) in enumerate((
        (24, "200,000 candidate links/s", "× 50 links per page"),
        (414, "100 MB/s to the archive", "× 25 KB per page"),
        (804, "2,000 HTTP requests in flight", "× 0.5 s per request"),
    ), 2):
        center = x + 176
        f.node(x, 223, 352, 60, name, cls="box-ok")
        f.path(f"M{center},178 V190", "ln-new", arrow=False)
        label(f, center, 207, input_value, "newt")
        f.path(f"M{center},213 V223", "ln-new")
        f.step(x + 14, 223, n)
    f.save()


if __name__ == "__main__":
    for figure in (
        one_page, canonicalization, architecture, fetch_sequence, frontier,
        simhash, fetch_safety, render_path, growth, state_layout,
        archive_layout, recrawl, handoff, sizing,
    ):
        figure()
