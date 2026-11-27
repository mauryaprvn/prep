"""Figures for markdown/system-design/10-problems/02-read-heavy-feeds.md.

Uses the classes and colours of scripts/redis-figures.py: grey for parts the
reader already knows, blue for the part a figure adds or the active path,
orange for a cost or a dropped item, green for a good outcome.

The running example: Maya reads her home timeline. ben (400 followers) and
priya (2,000 followers) are normal authors; nova (40M followers) is a celebrity.

Usage: python3 scripts/feed-figures.py markdown/system-design/10-problems/assets/read-heavy-feeds
"""
import html
import math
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
  .band { font-size: 13px; font-weight: 600; letter-spacing: 1px; fill: #5b6573; }
  .panel { fill: #f4f6fa; stroke: #d5dbe6; }
  .box { fill: #ffffff; stroke: #c9ced6; stroke-width: 1.5; }
  .box-ink { fill: #ffffff; stroke: #1f2933; stroke-width: 1.5; }
  .box-new { fill: #ffffff; stroke: #3b6fd8; stroke-width: 2.5; }
  .box-hl { fill: #fdf3e7; stroke: #c8741f; stroke-width: 2; }
  .box-ok { fill: #e4f4e8; stroke: #2f8a4a; stroke-width: 2; }
  .cell { fill: #eef0f3; stroke: #c9ced6; }
  .cell-new { fill: #e3ecfb; stroke: #3b6fd8; stroke-width: 1.5; }
  .cell-hl { fill: #fdf3e7; stroke: #c8741f; stroke-width: 1.5; }
  .cell-ok { fill: #e4f4e8; stroke: #2f8a4a; stroke-width: 1.5; }
  .bar { fill: #e3ecfb; stroke: #3b6fd8; stroke-width: 1.5; }
  .bar-hl { fill: #fdf3e7; stroke: #c8741f; stroke-width: 2; }
  .ln { stroke: #1f2933; stroke-width: 2; fill: none; }
  .ln-grey { stroke: #5b6573; stroke-width: 2; fill: none; }
  .ln-hl { stroke: #c8741f; stroke-width: 2.5; fill: none; }
  .ln-new { stroke: #3b6fd8; stroke-width: 2; fill: none; }
  .ln-ok { stroke: #2f8a4a; stroke-width: 2; fill: none; }
  .ln-dash { stroke: #5b6573; stroke-width: 1.5; fill: none; stroke-dasharray: 6 5; }
  .axis { stroke: #c9ced6; stroke-width: 1.5; fill: none; }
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

HEADS = {"ln": "h", "ln-grey": "hm", "ln-dash": "hm", "ln-hl": "ho", "ln-new": "hb", "ln-ok": "hg"}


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

    def mono(self, x, y, s, cls="", size=14, weight=None, anchor="start"):
        self.text(x, y, s, ("mono " + cls).strip(), size, weight, anchor)

    def path(self, d, cls="ln", arrow=True):
        m = f' marker-end="url(#{HEADS[cls]})"' if arrow and cls in HEADS else ""
        self.el.append(f'<path class="{cls}" d="{d}"{m}/>')

    def step(self, cx, cy, n):
        self.el.append(f'<circle class="dot" cx="{cx}" cy="{cy}" r="11"/>')
        self.text(cx, cy + 4.5, str(n), "dot-t", 13, anchor="middle")

    def node(self, x, y, w, h, title, sub=None, cls="box", sub2=None):
        """A box with a bold title and up to two muted lines, centred."""
        self.rect(x, y, w, h, cls)
        lines = 1 + (sub is not None) + (sub2 is not None)
        top = y + h / 2 - (lines - 1) * 10 + 5
        self.text(x + w / 2, top, title, "", 15, 600, "middle")
        if sub is not None:
            self.text(x + w / 2, top + 20, sub, "muted", 13, anchor="middle")
        if sub2 is not None:
            self.text(x + w / 2, top + 40, sub2, "muted", 13, anchor="middle")

    def post(self, x, y, w, pid, who, t, cls="cell", h=36, note=None, note_cls="muted"):
        """One feed item: post id, author, time."""
        self.rect(x, y, w, h, cls, 5)
        self.mono(x + 12, y + h / 2 + 5, pid, "", 14, 600)
        self.text(x + 70, y + h / 2 + 5, who, "", 14)
        self.mono(x + w - 12, y + h / 2 + 5, t, "muted", 13, anchor="end")
        if note:
            self.text(x + w + 12, y + h / 2 + 5, note, note_cls, 13)

    def save(self):
        os.makedirs(ROOT, exist_ok=True)
        body = "\n".join(self.el)
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" '
               f'height="{self.h}" role="img" aria-label="{html.escape(self.label)}" xml:space="preserve">\n'
               f"<style>{STYLE}</style>\n{DEFS}\n"
               f'<rect width="{self.w}" height="{self.h}" fill="#ffffff"/>\n{body}\n</svg>\n')
        out = os.path.join(ROOT, self.name)
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(svg)
        print(out)


# ---------------------------------------------------------------- figure 1
f = Fig("01-home-timeline.svg", 1200, 430,
        "Maya's home timeline is the posts of ben, priya and nova merged newest first")
f.text(40, 40, "POSTS BY AUTHOR (post store)", "band")
authors = [
    ("ben", "400 followers", [("p912", "10:41"), ("p899", "10:22"), ("p870", "09:31")]),
    ("priya", "2,000 followers", [("p907", "10:38"), ("p890", "10:05"), ("p861", "09:12")]),
    ("nova", "40M followers", [("p915", "10:43"), ("p881", "09:50"), ("p852", "08:40")]),
]
for i, (name, fol, posts) in enumerate(authors):
    y = 60 + i * 105
    f.rect(40, y, 560, 86, "box")
    f.text(60, y + 38, name, "", 17, 600)
    f.text(60, y + 60, fol, "muted", 13)
    for j, (pid, t) in enumerate(posts):
        x = 210 + j * 128
        f.rect(x, y + 18, 116, 50, "cell", 5)
        f.mono(x + 58, y + 39, pid, "", 14, 600, "middle")
        f.mono(x + 58, y + 58, t, "muted", 13, anchor="middle")
    f.path(f"M602,{y + 43} C640,{y + 43} 640,218 668,218", "ln-grey")
f.node(672, 180, 150, 76, "merge", "newest first", "box-new")
f.path("M824,218 H862", "ln-new")
f.text(870, 40, "MAYA'S HOME TIMELINE (page 1)", "band")
page = [("p915", "nova", "10:43"), ("p912", "ben", "10:41"), ("p907", "priya", "10:38"),
        ("p899", "ben", "10:22"), ("p890", "priya", "10:05"), ("p881", "nova", "09:50")]
for i, (pid, who, t) in enumerate(page):
    f.post(870, 60 + i * 46, 290, pid, who, t, "cell-new")
f.text(600, 405, "Maya follows 300 accounts. The figure shows 3 of them.", "muted", 14, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 2
f = Fig("02-pull-vs-push.svg", 1200, 520,
        "Fanout on read does one append per post and 300 log reads per page; fanout on write does 400 inserts per post and one range read per page")
f.rect(20, 20, 570, 480, "panel", 12)
f.rect(610, 20, 570, 480, "panel", 12)
f.text(40, 52, "FANOUT ON READ (PULL)", "band")
f.text(630, 52, "FANOUT ON WRITE (PUSH)", "band")

# pull: write
f.text(40, 92, "when ben posts", "muted", 13)
f.node(40, 104, 160, 56, "ben posts p912")
f.path("M202,132 H262", "ln-grey")
f.node(266, 104, 180, 56, "ben's posts", "append p912")
# pull: read
f.text(40, 214, "when Maya opens the app", "muted", 13)
f.node(40, 226, 140, 56, "Maya", "GET /home")
f.path("M182,254 H222", "ln-grey")
f.node(226, 226, 140, 56, "feed service", None, "box-new")
logs = [("ben's posts", 196), ("priya's posts", 254), ("298 more", 312)]
for lab, y in logs:
    f.rect(420, y, 150, 40, "cell-hl" if lab == "298 more" else "cell", 5)
    f.text(495, y + 25, lab, "", 14, anchor="middle")
    f.path(f"M368,254 C394,254 394,{y + 20} 418,{y + 20}", "ln-grey")
f.text(296, 380, "300 reads, then a merge, on every page load", "hlt", 14, 600, "middle")
f.path("M40,416 H570", "axis", False)
f.text(40, 446, "write cost", "muted", 14)
f.text(170, 446, "1 append", "okt", 15, 600)
f.text(40, 474, "read cost", "muted", 14)
f.text(170, 474, "300 log reads + merge, each page", "hlt", 15, 600)

# push: write
f.text(630, 92, "when ben posts", "muted", 13)
f.node(630, 104, 150, 56, "ben posts p912")
f.path("M782,132 H818", "ln-grey")
f.node(822, 104, 140, 56, "fanout worker", None, "box-new")
tls = [("timeline:maya", 82), ("timeline:ana", 128), ("398 more", 174)]
for lab, y in tls:
    f.rect(1004, y, 160, 36, "cell-hl" if lab == "398 more" else "cell", 5)
    f.mono(1084, y + 23, lab, "", 13, anchor="middle")
    f.path(f"M964,132 C984,132 984,{y + 18} 1002,{y + 18}", "ln-grey")
f.text(1084, 236, "400 inserts", "hlt", 14, 600, "middle")
# push: read
f.text(630, 274, "when Maya opens the app", "muted", 13)
f.node(630, 286, 120, 56, "Maya", "GET /home")
f.path("M752,314 H788", "ln-grey")
f.node(792, 286, 140, 56, "feed service")
f.path("M934,314 H1000", "ln-ok")
f.rect(1004, 296, 160, 36, "cell-ok", 5)
f.mono(1084, 319, "timeline:maya", "", 13, anchor="middle")
f.text(967, 380, "1 range read", "okt", 14, 600, "middle")
f.path("M630,416 H1160", "axis", False)
f.text(630, 446, "write cost", "muted", 14)
f.text(760, 446, "400 inserts, one per follower", "hlt", 15, 600)
f.text(630, 474, "read cost", "muted", 14)
f.text(760, 474, "1 range read, each page", "okt", 15, 600)
f.save()

# ---------------------------------------------------------------- figure 3
f = Fig("05-fanout-cost.svg", 1200, 420,
        "Inserts per post on a log scale: ben 400, priya 2,000, sam 30K, nova 40M, with the time each takes on a 1.2M inserts per second fanout tier")
X0, PX = 300, 120  # x of 10^2, pixels per decade


def lx(v):
    return X0 + (math.log10(v) - 2) * PX


f.text(40, 40, "AUTHOR", "band")
f.text(X0, 40, "INSERTS FOR ONE POST (log scale)", "band")
f.text(1080, 40, "TIER TIME", "band")
rows = [("ben", 400, "400", "0.3 ms"), ("priya", 2_000, "2,000", "1.7 ms"), ("sam", 30_000, "30K", "25 ms"),
        ("nova", 40_000_000, "40M", "33 s")]
for i, (who, n, short, t) in enumerate(rows):
    y = 70 + i * 66
    hl = who == "nova"
    f.text(40, y + 24, who, "", 16, 600)
    f.text(130, y + 24, f"{short} followers", "muted", 13)
    f.rect(X0, y, lx(n) - X0, 36, "bar-hl" if hl else "bar", 4)
    f.mono(lx(n) + 10, y + 24, short, "hlt" if hl else "newt", 14, 600)
    f.mono(1080, y + 24, t, "hlt" if hl else "", 15, 600)
ty = 70 + 4 * 66 + 10
f.path(f"M{X0},{ty} H{lx(10**8)}", "axis", False)
for k, lab in enumerate(["100", "1K", "10K", "100K", "1M", "10M", "100M"]):
    x = X0 + k * PX
    f.path(f"M{x},{ty} V{ty + 8}", "axis", False)
    f.text(x, ty + 26, lab, "muted", 13, anchor="middle")
cx = lx(100_000)
f.path(f"M{cx},56 V{ty}", "ln-dash", False)
f.text(cx + 8, 60, "threshold, e.g. 100K", "muted", 13)
f.text(600, ty + 62, "Tier time = inserts / 1.2M inserts per second, the whole fanout tier's average rate.",
       "muted", 14, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 4
f = Fig("03-truth-and-derived.svg", 1200, 450,
        "The post store and social graph are the source of truth; the timeline cache, celebrity cache, post cache and feature store are derived from them")
f.rect(20, 20, 1160, 160, "panel", 12)
f.text(40, 50, "SOURCE OF TRUTH", "band")
f.text(210, 50, "durable, replicated, backed up", "muted", 13)
f.node(140, 76, 360, 80, "post store", "posts by author_id, deletes as tombstones", "box-ink")
f.node(700, 76, 360, 80, "social graph", "follows, blocks, private accounts", "box-ink")
f.rect(20, 270, 1160, 160, "panel", 12)
f.text(40, 300, "DERIVED VIEWS", "band")
f.text(180, 300, "can be dropped and rebuilt from the truth, allowed to lag", "muted", 13)
dv = [("timeline cache", "timeline:{user}, 800 ids", "built by fanout", 40),
      ("celebrity cache", "recent posts per celebrity", "built from new posts", 330),
      ("post cache", "post bodies for hydration", "filled on read misses", 620),
      ("feature store", "inputs for ranking", "built from post events", 910)]
for title, sub, src, x in dv:
    f.node(x, 320, 250, 92, title, sub, "box-new", src)
f.path("M600,186 V264", "ln")
f.text(616, 222, "derived from posts and edges", "", 14, 600)
f.text(616, 244, "rebuilt from them after a loss", "muted", 13)
f.save()

# ---------------------------------------------------------------- figure 5
f = Fig("06-write-path.svg", 1200, 520,
        "Write path: ben's post is pushed to 230 active follower timelines; nova's post is appended to recent:nova and pushed nowhere")
f.node(30, 60, 170, 60, "author app", "POST /posts")
f.path("M202,90 H246", "ln-grey")
f.node(250, 60, 170, 60, "post service")
f.path("M422,90 H486", "ln")
f.step(454, 72, 1)
f.node(490, 60, 220, 60, "post store", "insert, then ack the author", "box-ink")
f.path("M335,122 V186", "ln")
f.step(350, 154, 2)
f.node(250, 190, 170, 60, "fanout queue", "PostCreated(p912)")
f.path("M422,220 H486", "ln-grey")
f.node(490, 190, 220, 60, "fanout worker", None, "box-new")
f.path("M712,220 H756", "ln-grey")
f.step(734, 202, 3)
f.node(760, 190, 200, 60, "author's followers", "≥ 100K?", "box-new")
# yes branch: celebrity
f.path("M962,220 H1006", "ln-hl")
f.text(984, 210, "yes", "hlt", 13, 600, "middle")
f.node(1010, 182, 170, 76, "celebrity cache", "LPUSH recent:nova", "box-hl", "push nothing")
# no branch
f.path("M860,252 V296 H140 V330", "ln-new")
f.text(872, 284, "no", "newt", 13, 600)
f.step(116, 312, 4)
f.node(40, 334, 220, 72, "social graph", "followers:ben, 400 ids")
f.path("M262,370 H326", "ln-new")
f.step(294, 352, 5)
f.node(330, 334, 260, 72, "keep followers active", "in the last 30 days: 230")
f.path("M592,370 H656", "ln-new")
f.step(624, 352, 6)
f.node(660, 334, 300, 72, "timeline cache", "ZADD timeline:{f} <time> p912", "box-new", "then trim to 800")
f.text(40, 450, "ben's post", "", 14, 600)
f.text(150, 450, "400 followers, 230 active, 230 inserts. Followers see it a few seconds later.", "muted", 14)
f.text(40, 480, "nova's post", "", 14, 600)
f.text(150, 480, "40M followers, 0 inserts. Readers pull it from recent:nova when they load a page.", "muted", 14)
f.save()

# ---------------------------------------------------------------- figure 6
f = Fig("07-read-path.svg", 1200, 560,
        "Read path for Maya: pushed ids and pulled celebrity posts are merged, two are dropped by the visibility check, and a page of four is hydrated")
f.step(42, 34, 1)
f.text(62, 39, "timeline:maya (pushed)", "", 15, 600)
push = [("p912", "ben", "10:41"), ("p907", "priya", "10:38"), ("p903", "lee", "10:30"), ("p899", "ben", "10:22")]
for i, (pid, who, t) in enumerate(push):
    f.post(30, 56 + i * 44, 270, pid, who, t, "cell")
f.step(42, 264, 2)
f.text(62, 269, "celebrities Maya follows (pulled)", "", 15, 600)
f.text(30, 294, "following:maya has 300 ids; 2 are celebrities", "muted", 13)
pull = [("p915", "nova", "10:43"), ("p905", "kai", "10:35")]
for i, (pid, who, t) in enumerate(pull):
    f.post(30, 310 + i * 44, 270, pid, who, t, "cell")
f.path("M306,58 V226", "ln-grey", False)
f.path("M306,142 C330,142 330,180 352,180", "ln-grey")
f.path("M306,312 V388", "ln-grey", False)
f.path("M306,350 C330,350 330,214 352,214", "ln-grey")

f.step(372, 34, 3)
f.text(392, 39, "merge, dedupe by post_id", "", 15, 600)
merged = [("p915", "nova", "10:43"), ("p912", "ben", "10:41"), ("p907", "priya", "10:38"),
          ("p905", "kai", "10:35"), ("p903", "lee", "10:30"), ("p899", "ben", "10:22")]
for i, (pid, who, t) in enumerate(merged):
    f.post(360, 56 + i * 44, 270, pid, who, t, "cell")

f.step(672, 34, 4)
f.text(692, 39, "visibility and delete check", "", 15, 600)
checks = [("visible", "cell-ok", "okt"), ("visible", "cell-ok", "okt"), ("visible", "cell-ok", "okt"),
          ("visible", "cell-ok", "okt"), ("drop: Maya blocked lee", "cell-hl", "hlt"),
          ("drop: p899 deleted", "cell-hl", "hlt")]
for i, (lab, cls, tcls) in enumerate(checks):
    y = 56 + i * 44
    f.path(f"M632,{y + 18} H656", "ln-grey", False)
    f.rect(660, y, 230, 36, cls, 5)
    f.text(676, y + 23, lab, tcls, 14, 600)

f.step(942, 34, 5)
f.text(962, 39, "sort or rank, take 4", "", 15, 600)
for i, (pid, who, t) in enumerate(merged[:4]):
    f.post(930, 56 + i * 44, 240, pid, who, t, "cell-new")
f.path("M892,150 H926", "ln-new")
f.mono(930, 256, "cursor = (10:35, p905)", "newt", 14, 600)

f.step(942, 306, 6)
f.text(962, 311, "hydrate the 4", "", 15, 600)
f.rect(930, 326, 240, 92, "box-ok")
f.text(946, 352, "post cache: text, media URLs", "", 14)
f.text(946, 376, "counters: likes, replies", "", 14)
f.text(946, 400, "4 lookups, not 6", "okt", 14, 600)

f.path("M30,460 H1170", "axis", False)
f.text(30, 492, "Steps 1 to 5 move only ids, authors and times. Text and media are fetched in step 6, for the page alone.",
       "muted", 14)
f.text(30, 520, "p903 and p899 were pushed before the block and the delete. The check in step 4 removes them on this read.",
       "muted", 14)
f.save()

# ---------------------------------------------------------------- figure 7
f = Fig("08-cursor-pagination.svg", 1200, 440,
        "Offset pagination returns p18 twice after p21 arrives; cursor pagination continues at p17")
LX, CX, CW, GAP = 30, 330, 104, 10


def row(y, label, sub, ids, styles, notes=None):
    f.text(LX, y + 18, label, "", 15, 600)
    f.text(LX, y + 38, sub, "muted", 13)
    for i, (pid, cls) in enumerate(zip(ids, styles)):
        x = CX + i * (CW + GAP)
        f.rect(x, y, CW, 40, cls, 5)
        f.mono(x + CW / 2, y + 26, pid, "", 15, 600, "middle")
    if notes:
        for i, (txt, cls) in notes.items():
            f.text(CX + i * (CW + GAP) + CW / 2, y + 62, txt, cls, 13, 600, "middle")


ids6 = ["p20", "p19", "p18", "p17", "p16", "p15"]
row(40, "page 1 at 10:44", "page size 3", ids6, ["cell-new"] * 3 + ["cell"] * 3)
ids7 = ["p21", "p20", "p19", "p18", "p17", "p16", "p15"]
row(140, "p21 arrives at 10:45", "new post at the top", ids7, ["cell-ok"] + ["cell"] * 6, {0: ("new", "okt")})
row(240, "page 2 by offset", "skip 3, take 3", ids7,
    ["cell"] * 3 + ["cell-hl", "cell-new", "cell-new"] + ["cell"], {3: ("seen on page 1", "hlt")})
row(340, "page 2 by cursor", "older than (10:41, p18)", ids7,
    ["cell"] * 4 + ["cell-ok"] * 3, {4: ("next unseen", "okt")})
f.save()

# ---------------------------------------------------------------- figure 4
f = Fig("04-baseline-architecture.svg", 1200, 580,
        "Baseline architecture: the write path pushes post ids into the timeline cache; the read path reads the timeline, the social graph and the post cache")
f.text(30, 40, "WRITE PATH", "band")
f.node(30, 70, 150, 60, "author app")
f.path("M182,100 H236", "ln-grey")
f.text(209, 90, "POST", "muted", 12, anchor="middle")
f.node(240, 70, 170, 60, "post service")
f.path("M412,100 H476", "ln-grey")
f.text(444, 90, "outbox", "muted", 12, anchor="middle")
f.node(480, 70, 190, 60, "fanout queue", "Kafka, PostCreated")
f.path("M672,100 H736", "ln-grey")
f.node(740, 70, 190, 60, "fanout workers", None, "box-new")

f.text(30, 236, "STORES", "band")
f.node(240, 262, 170, 64, "post store", "posts, posts_by_author", "box-ink")
f.node(480, 262, 190, 64, "post cache", "bodies by post id", "box-new")
f.node(740, 262, 190, 64, "social graph", "following, followers", "box-ink")
f.node(980, 262, 190, 64, "timeline cache", "timeline:{user}", "box-new")

f.path("M325,132 V258", "ln")
f.text(335, 200, "insert, then ack", "", 13)
f.path("M800,132 V258", "ln-new")
f.text(810, 186, "followers:{author}", "newt", 13)
f.path("M932,100 H1075 V258", "ln-new")
f.text(1085, 186, "ZADD + trim", "newt", 13)
f.path("M478,294 H414", "ln-dash")
f.text(446, 284, "miss", "muted", 12, anchor="middle")

f.text(30, 430, "READ PATH", "band")
f.node(30, 460, 150, 60, "reader app")
f.path("M182,490 H476", "ln-grey")
f.text(329, 480, "GET /home", "muted", 12, anchor="middle")
f.node(480, 460, 190, 60, "feed service", None, "box-new")
f.path("M575,458 V330", "ln")
f.text(585, 400, "multi-get one page", "", 13)
f.path("M672,476 H860 V330", "ln")
f.text(870, 400, "following, mutes", "", 13)
f.path("M672,504 H1075 V330", "ln")
f.text(1085, 400, "ZRANGE", "", 13)
f.text(1085, 418, "timeline:{me}", "", 13)
f.text(600, 562, "Fanout workers write the timeline cache and the feed service reads it. The two paths share only the stores.",
       "muted", 14, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 9
f = Fig("09-regions.svg", 1200, 540,
        "Two regions: ben's post replicates from us-east to ap-northeast, and each region's fanout writes timelines of followers homed there")
for x0, title in ((20, "US-EAST: BEN'S HOME REGION"), (610, "AP-NORTHEAST: MAYA'S HOME REGION")):
    f.rect(x0, 20, 570, 460, "panel", 12)
    f.text(x0 + 20, 52, title, "band")
f.node(40, 80, 160, 56, "post service", "ben posts p912")
f.path("M202,108 H236", "ln-grey")
f.node(240, 80, 170, 56, "post store", None, "box-ink")
f.path("M325,138 V176", "ln-grey")
f.text(335, 162, "change capture", "muted", 12)
f.node(240, 180, 170, 56, "PostCreated")
f.path("M325,238 V276", "ln-grey")
f.node(240, 280, 170, 64, "fanout workers", "followers:ben:us", "box-new")
f.path("M325,346 V384", "ln-new")
f.node(240, 388, 170, 64, "timeline cache", "US users", "box-new")
f.node(40, 392, 160, 56, "feed service", "US readers")
f.path("M202,420 H236", "ln-grey")
f.path("M412,108 H826", "ln-dash")
f.text(600, 98, "async replication, 100s of ms", "muted", 13, anchor="middle")
f.node(830, 80, 170, 56, "post store", None, "box-ink")
f.path("M915,138 V176", "ln-grey")
f.text(925, 162, "change capture", "muted", 12)
f.node(830, 180, 170, 56, "PostCreated")
f.path("M915,238 V276", "ln-grey")
f.node(830, 280, 170, 64, "fanout workers", "followers:ben:ap", "box-new")
f.path("M915,346 V384", "ln-new")
f.node(830, 388, 170, 64, "timeline cache", "AP users, Maya", "box-new")
f.node(630, 280, 170, 64, "Maya's graph rows", "leader, blocks", "box-ink")
f.node(630, 392, 170, 56, "feed service", "Maya's reads")
f.path("M802,420 H826", "ln-grey")
f.path("M715,390 V348", "ln")
f.text(600, 512, "Each region's fanout writes only the timelines of followers homed there. Maya's block and her reads stay in ap-northeast.",
       "muted", 14, anchor="middle")
f.save()
