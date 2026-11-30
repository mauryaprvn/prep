"""Figures for markdown/system-design/12-curriculum/04-problem-patterns.md.

Uses the classes and colours of scripts/redis-figures.py: grey for a planned
node, green for a category with a worked note, orange for a gap.

Usage: python3 scripts/problem-patterns-figures.py markdown/system-design/12-curriculum/assets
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
  .band { font-size: 13px; font-weight: 600; letter-spacing: 1px; fill: #5b6573; }
  .panel { fill: #f4f6fa; stroke: #d5dbe6; }
  .box { fill: #ffffff; stroke: #c9ced6; stroke-width: 1.5; }
  .box-hl { fill: #fdf3e7; stroke: #c8741f; stroke-width: 2; }
  .box-ok { fill: #e4f4e8; stroke: #2f8a4a; stroke-width: 2; }
"""


class Fig:
    def __init__(self, folder, name, w, h, label):
        self.out = os.path.join(ROOT, folder)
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

    def save(self):
        os.makedirs(self.out, exist_ok=True)
        body = "\n".join(self.el)
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" '
               f'height="{self.h}" role="img" aria-label="{html.escape(self.label)}" xml:space="preserve">\n'
               f"<style>{STYLE}</style>\n"
               f'<rect width="{self.w}" height="{self.h}" fill="#ffffff"/>\n{body}\n</svg>\n')
        with open(os.path.join(self.out, self.name), "w", encoding="utf-8") as f:
            f.write(svg)
        print(os.path.join(self.out, self.name))


# status: "written" has a worked note, "planned" has a curriculum node only, "gap" has neither
FAMILIES = [
    ("4", ["Read-heavy views"], [
        ("4.1 Feeds and timelines", ["one post must reach the home", "view of every follower"], "Twitter, News Feed, Reddit", "written"),
        ("4.2 Short links and unique IDs", ["unique short keys with no", "coordination; 100:1 reads"], "TinyURL, Pastebin, Snowflake", "planned"),
        ("4.3 Search and typeahead", ["find documents by their content", "within about 200 ms"], "Google, post search, typeahead", "written"),
    ]),
    ("5", ["Live connections"], [
        ("5.1 Chat and messaging", ["every message to every recipient,", "in order, offline included"], "WhatsApp, Slack, Messenger", "written"),
        ("5.2 Live broadcast and presence", ["one event to millions of open", "connections; drops allowed"], "FB Live, Twitch chat, scores", "planned"),
        ("5.3 Calls and real-time games", ["one shared session within 150 ms,", "in memory on one server"], "Zoom, chess, multiplayer", "gap"),
        ("5.4 Collaborative editing", ["concurrent edits to one document", "converge on every copy"], "Google Docs, Figma, Sheets", "written"),
    ]),
    ("6", ["Contended state", "and money"], [
        ("6.1 Reservations and inventory", ["one unit, many claimants: hold,", "then conditional confirm"], "Ticketmaster, hotels, coupons", "written"),
        ("6.2 Payments and ledgers", ["money moves once, across", "providers that time out"], "Stripe, wallet, billing", "planned"),
        ("6.3 Exchanges and auctions", ["one strict order of bids per", "instrument or item"], "stock exchange, eBay, RTB", "gap"),
    ]),
    ("7", ["Bytes and media"], [
        ("7.1 Object and file storage", ["durable bytes at exabyte scale,", "metadata kept apart"], "S3, GFS/HDFS, Haystack", "written"),
        ("7.2 File sync and backup", ["devices converge after offline", "edits; upload changed blocks"], "Dropbox, Drive, backup", "planned"),
        ("7.3 Video and audio streaming", ["transcode once, serve each view", "from a CDN at many bitrates"], "YouTube, Netflix, Twitch", "written"),
    ]),
    ("8", ["Space and graphs"], [
        ("8.1 Proximity and dispatch", ["what is near a point, while", "points move every few seconds"], "Yelp, Uber, DoorDash", "written"),
        ("8.2 Maps and routing", ["fastest path through a", "continental graph in ms"], "Google Maps, ETA, transit", "gap"),
        ("8.3 Social graphs", ["2 to 3 hop queries over nodes", "with millions of edges"], "PYMK, LinkedIn degrees", "gap"),
    ]),
    ("9", ["Event streams", "and aggregation"], [
        ("9.1 Counters, top-K, leaderboards", ["count and rank hot keys at", "millions of events per second"], "view counts, top K, ad clicks", "planned"),
        ("9.2 Metrics, logs, and traces", ["ingest all telemetry, keep it", "cheaply, alert within seconds"], "Datadog, ELK, Jaeger", "planned"),
        ("9.3 Crawlers and batch pipelines", ["throughput over huge external", "inputs; every stage can rerun"], "web crawler, Google News, ETL", "planned"),
    ]),
    ("10", ["Background work", "and compute"], [
        ("10.1 Job scheduling and workflows", ["run each job at its time, with", "the effect of once after crashes"], "cron, Airflow, Temporal", "written"),
        ("10.2 Notification delivery", ["deliver through providers that", "fail, throttle, and cost money"], "push, SMS, email, webhooks", "written"),
        ("10.3 Code execution and compute", ["run untrusted code isolated,", "placed, and started fast"], "LeetCode, Lambda, Kubernetes", "gap"),
    ]),
    ("11", ["Platform", "building blocks"], [
        ("11.1 KV stores, caches, databases", ["design the storage system itself:", "partitions, replicas, engine"], "Dynamo, Redis, Spanner", "written"),
        ("11.2 Message queues and logs", ["durable delivery in order per", "key to independent consumers"], "Kafka, SQS, pub/sub", "written"),
        ("11.3 Locks, limits, coordination", ["nodes agree on small shared", "state despite failures"], "Chubby, rate limiter, etcd", "written"),
        ("11.4 Routing and content delivery", ["route every request fast and", "keep serving when backends fail"], "load balancer, CDN, DNS", "planned"),
        ("11.5 Deploys, flags, experiments", ["send desired state to a fleet", "in stages that can be reversed"], "deploys, LaunchDarkly, A/B", "gap"),
        ("11.6 Identity and authorization", ["who is calling, may they act:", "fast checks, no stale grants"], "OAuth, Zanzibar, IAM", "planned"),
    ]),
    ("12", ["Ranking and AI"], [
        ("12.1 Recommendations, ads, fraud", ["score many candidates within", "100 ms with consistent features"], "Netflix recs, ads, fraud", "planned"),
        ("12.2 LLM serving and RAG", ["GPU-bound token streaming,", "answers grounded in documents"], "ChatGPT, inference, RAG bot", "written"),
    ]),
]

STATUS = {"written": ("box-ok", "okt"), "planned": ("box", "muted"), "gap": ("box-hl", "hlt")}

W = 1400
LEFT, FAM_W = 30, 190
CARD_X0, GAP, COLS = LEFT + FAM_W + 16, 14, 4
CARD_W = (W - LEFT - 12 - CARD_X0 - GAP * (COLS - 1)) // COLS
CARD_H, ROW_GAP, PAD = 98, 12, 10
TOP = 86

BAND_GAP = 10


def band_height(cards):
    nrows = (len(cards) + COLS - 1) // COLS
    return nrows * (CARD_H + ROW_GAP) - ROW_GAP + 2 * PAD


H = TOP + sum(band_height(c) + BAND_GAP for _, _, c in FAMILIES) - BAND_GAP + 20

f = Fig("problem-patterns", "01-category-map.svg", W, H,
        "Thirty design problem categories in nine families, each card showing the differentiator, "
        "example prompts, and whether the repo has a worked note, a planned node, or a gap")

f.text(LEFT, 34, "DESIGN PROBLEM CATEGORIES", "band", 13)
f.text(LEFT, 58, "Each card: category, its differentiator, example prompts, and coverage in this repo.", "muted", 14)
lx = 770
for label, desc in (("written", "worked note"), ("planned", "curriculum node, no note"), ("gap", "no node")):
    box, txt = STATUS[label]
    f.rect(lx, 40, 22, 22, box, 4)
    f.text(lx + 30, 56, label, txt, 13, 600)
    f.text(lx + 30 + len(label) * 7.6 + 6, 56, desc, "muted", 13)
    lx += 30 + len(label) * 7.6 + 6 + len(desc) * 6.6 + 26

y = TOP
for num, name_lines, cards in FAMILIES:
    band_h = band_height(cards)
    f.rect(LEFT, y - PAD, W - 2 * LEFT, band_h, "panel", 10)
    f.text(LEFT + 16, y + 22, f"§{num}", "muted", 13, 600)
    for i, line in enumerate(name_lines):
        f.text(LEFT + 16, y + 44 + i * 19, line, "", 15, 600)
    for i, (title, diff, examples, status) in enumerate(cards):
        r, c = divmod(i, COLS)
        cx = CARD_X0 + c * (CARD_W + GAP)
        cy = y + r * (CARD_H + ROW_GAP)
        box, txt = STATUS[status]
        f.rect(cx, cy, CARD_W, CARD_H, box, 8)
        f.text(cx + 12, cy + 22, title, "", 14, 600)
        f.text(cx + 12, cy + 44, diff[0], "", 13)
        f.text(cx + 12, cy + 62, diff[1], "", 13)
        f.text(cx + 12, cy + 86, examples, "muted", 12.5)
        f.text(cx + CARD_W - 12, cy + 86, status, txt, 12, 600, "end")
    y += band_h + BAND_GAP

f.save()
