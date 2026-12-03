"""Figures for markdown/system-design/10-problems/02-read-heavy-feeds.md.

Uses the classes and colours of scripts/redis-figures.py: grey for parts the
reader already knows, blue for the part a figure adds or the active path,
orange for a cost or a dropped item, green for a good outcome.

The running example: at 10:45 Maya follows ben (400 followers), priya (2,000)
and nova (40M). She blocked lee at 10:35. p914 is ben's repost of lee's p903.
Figure 4 uses p930 and p931 at 11:10. Figure 8 uses a new reader, Sam.

Usage: python3 scripts/feed-figures.py markdown/system-design/10-problems/assets/read-heavy-feeds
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
f = Fig("01-home-feed.svg", 1200, 430,
        "Posts by nova, ben and priya merged newest first; p914 is dropped because it reposts lee, whom Maya blocked")
f.text(40, 40, "RECENT POSTS BY AUTHOR", "band")
authors = [
    ("nova", "40M followers", [("p915", "10:44", "cell"), ("p907", "10:36", "cell")]),
    ("ben", "400 followers", [("p914", "10:43", "cell-hl"), ("p912", "10:41", "cell")]),
    ("priya", "2,000 followers", [("p909", "10:38", "cell"), ("p901", "10:28", "cell")]),
]
for i, (name, fol, posts) in enumerate(authors):
    y = 60 + i * 105
    f.rect(40, y, 440, 86, "box")
    f.text(60, y + 38, name, "", 17, 600)
    f.text(60, y + 60, fol, "muted", 13)
    for j, (pid, t, cls) in enumerate(posts):
        x = 215 + j * 128
        f.rect(x, y + 18, 116, 50, cls, 5)
        f.mono(x + 58, y + 39, pid, "", 14, 600, "middle")
        f.mono(x + 58, y + 58, t, "muted", 13, anchor="middle")
    f.path(f"M482,{y + 43} C520,{y + 43} 516,208 548,208", "ln-grey")
f.node(552, 160, 160, 96, "merge and check", "newest first", "box-new", "then who can see it")
f.path("M714,208 H766", "ln-new")
f.text(774, 40, "ORDER CHECKED AT 10:45", "band")
rows = [("p915", "nova", "10:44", "cell-ok", "shown", "okt"),
        ("p914", "ben reposts lee", "10:43", "cell-hl", "hidden", "hlt"),
        ("p912", "ben", "10:41", "cell-ok", "shown", "okt"),
        ("p909", "priya", "10:38", "cell-ok", "shown", "okt"),
        ("p907", "nova", "10:36", "cell-ok", "shown", "okt"),
        ("p901", "priya", "10:28", "cell", "next page", "muted")]
for i, (pid, who, t, cls, note, nc) in enumerate(rows):
    f.post(774, 58 + i * 52, 300, pid, who, t, cls, 40, note, nc)
f.text(40, 404, "Maya follows 300 accounts. The figure shows 3 of them and uses pages of 4 posts. p914 is ben's repost of lee's p903.",
       "muted", 14)
f.save()

# ---------------------------------------------------------------- figure 2
f = Fig("02-architecture.svg", 1200, 690,
        "Publishing path through the post database, change data capture and Kafka to the index replicas, and the read path through the feed service")
f.rect(20, 20, 1160, 160, "panel", 12)
f.text(40, 48, "PUBLISHING A POST", "band")
f.node(40, 76, 120, 72, "app", "post + media ids")
f.path("M162,112 H216", "ln")
f.step(189, 94, 1)
f.node(220, 76, 140, 72, "post service", "creates the id")
f.path("M362,112 H416", "ln")
f.step(389, 94, 2)
f.node(420, 70, 230, 84, "post database", "author's shard, one transaction:", "box-ink", "request + post + outbox")
f.path("M652,112 H716", "ln")
f.step(684, 94, 3)
f.node(720, 76, 140, 72, "CDC", "reads the log")
f.path("M862,112 H926", "ln")
f.node(930, 76, 230, 72, "Kafka", "256 partitions, one per post shard")
f.path("M1045,150 V222", "ln")
f.step(1069, 200, 4)
f.node(890, 226, 270, 92, "index replicas", "each holds all 7 days of entries", "box-new", "grouped by author, in memory")

f.rect(20, 350, 1160, 320, "panel", 12)
f.text(40, 378, "READING A FEED", "band")
f.node(40, 490, 120, 72, "app", "feed + cursor")
f.path("M162,526 H236", "ln")
f.node(240, 400, 170, 252, "feed service", "merges, filters", "box-new", "and checks posts")
# dependencies
deps = [
    (400, "viewer cache", "follows, blocks, mutes", 1, "graph database"),
    (466, "recommendations", "Home only", 2, None),
    (532, "ranking service", "Home only", 3, None),
    (598, "post and account caches", "content, state and version", 4, "post and account data"),
]
for y, t, s, n, db in deps:
    f.node(560, y, 230, 54, t, s)
    f.path(f"M412,{y + 27} H556", "ln-grey")
    f.step(486, y + 27, n)
    if db:
        f.path(f"M792,{y + 27} H886", "ln-dash")
        f.text(839, y + 18, "on a miss", "muted", 12, anchor="middle")
        f.node(890, y, 230, 54, db, None, "box-ink")
# feed service to the index
f.path("M325,398 V272 H886", "ln-new")
f.step(325, 374, 2)
f.text(615, 258, "followed account ids, cursor and limit", "newt", 14, anchor="middle")
f.text(615, 296, "returns up to 200 entries for Following or 500 for Home", "muted", 14, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 3
f = Fig("03-index-merge.svg", 1200, 480,
        "The map points to each author's list; the heap takes p915, p914, p912, p909, p907 and p901 in order")
f.text(40, 40, "INDEX IN ONE REPLICA", "band")
f.text(40, 70, "author map", "muted", 13)
f.text(236, 70, "entries, oldest to newest", "muted", 13)
lists = [("nova", ["p907", "p915"]), ("ben", ["p912", "p914"]), ("priya", ["p901", "p909"])]
for i, (name, ps) in enumerate(lists):
    y = 84 + i * 84
    f.rect(40, y, 140, 56, "cell", 5)
    f.text(110, y + 34, name, "", 15, 600, "middle")
    f.path(f"M182,{y + 28} H232", "ln-grey")
    for j, p in enumerate(ps):
        x = 236 + j * 124
        f.rect(x, y, 112, 56, "cell-new" if j == 1 else "cell", 5)
        f.mono(x + 56, y + 34, p, "", 15, 600, "middle")
f.text(40, 366, "An account with no recent posts isn't in the map.", "muted", 14)
f.text(40, 390, "Blue entries start in the heap. Each entry is 32 bytes: the post id,", "muted", 14)
f.text(40, 412, "the original post and author ids for a repost, and flags.", "muted", 14)

f.text(570, 40, "MERGE WITH A MAX-HEAP", "band")
f.text(570, 70, "step", "muted", 13)
f.text(640, 70, "heap, newest first", "muted", 13)
f.text(920, 70, "take", "muted", 13)
f.text(1020, 70, "then add", "muted", 13)
steps = [
    (["p915", "p914", "p909"], "p915", "nova's p907"),
    (["p914", "p909", "p907"], "p914", "ben's p912"),
    (["p912", "p909", "p907"], "p912", "ben has no more"),
    (["p909", "p907"], "p909", "priya's p901"),
    (["p907", "p901"], "p907", "nova has no more"),
    (["p901"], "p901", "priya has no more"),
]
for i, (heap, take, add) in enumerate(steps):
    y = 84 + i * 58
    f.step(584, y + 22, i + 1)
    for j, p in enumerate(heap):
        x = 640 + j * 86
        f.rect(x, y, 78, 44, "cell-new" if j == 0 else "cell", 5)
        f.mono(x + 39, y + 27, p, "", 14, 600, "middle")
    f.mono(936, y + 27, take, "newt", 15, 600, "middle")
    f.text(1020, y + 27, add, "muted", 14)
f.text(570, 456, "Order returned: p915, p914, p912, p909, p907, p901", "", 15, 600)
f.save()

# ---------------------------------------------------------------- figure 4
f = Fig("04-late-post.svg", 1200, 500,
        "p930 gets its id before p931 but commits later; a refresh must read 60 seconds below p931 to find it")
f.text(40, 40, "CREATING AND COMMITTING TWO POSTS", "band")
X0, PX = 190, 46   # x at 11:10:00 and pixels per second


def tx(s):
    return X0 + s * PX


f.path(f"M{tx(0)},232 H{tx(20.6)}", "axis", False)
for s in (0, 2, 5, 9, 15, 20):
    f.path(f"M{tx(s)},226 V238", "axis", False)
    f.mono(tx(s), 258, f"11:10:{s:02d}", "muted", 13, anchor="middle")
f.text(40, 94, "priya's p930", "", 15, 600)
f.rect(tx(0), 72, 9 * PX, 34, "cell-hl", 5)
f.text(tx(4.5), 94, "id created at :00, commits at :09", "", 14, anchor="middle")
f.text(40, 150, "nova's p931", "", 15, 600)
f.rect(tx(2), 128, 1 * PX, 34, "cell-new", 5)
f.text(tx(3) + 12, 150, "id created at :02, commits at :03", "", 14)
f.path(f"M{tx(5)},182 V224", "ln-new")
f.text(tx(5) + 10, 200, "app's newest post is p931", "newt", 14)
f.path(f"M{tx(20)},182 V224", "ln-new")
f.text(tx(20) - 10, 200, "refresh", "newt", 14, anchor="end")

f.rect(40, 292, 545, 176, "panel", 12)
f.text(60, 322, "ASK ONLY FOR IDS ABOVE p931", "band")
f.text(60, 352, "p930 is below p931, so this never returns it.", "", 15)
f.rect(60, 376, 120, 44, "cell-new", 5)
f.mono(120, 404, "p931", "", 15, 600, "middle")
f.rect(196, 376, 120, 44, "cell-hl", 5)
f.mono(256, 404, "p930", "", 15, 600, "middle")
f.text(332, 404, "missed", "hlt", 15, 600)
f.text(60, 450, "The app already has p931, and the request never looks below it.", "muted", 14)

f.rect(615, 292, 545, 176, "panel", 12)
f.text(635, 322, "READ DOWN TO 60 SECONDS BEFORE p931", "band")
f.text(635, 352, "The app adds p930 and skips posts it already has.", "", 15)
f.rect(635, 376, 120, 44, "cell-new", 5)
f.mono(695, 404, "p931", "", 15, 600, "middle")
f.rect(771, 376, 120, 44, "cell-ok", 5)
f.mono(831, 404, "p930", "", 15, 600, "middle")
f.text(907, 404, "found", "okt", 15, 600)
f.text(635, 450, "Read every id created at 11:09:02 or later.", "muted", 14)
f.save()

# ---------------------------------------------------------------- figure 5
f = Fig("05-block.svg", 1200, 470,
        "Maya blocks lee with one transaction on each person's shard, then both viewer caches are cleared")
f.node(30, 152, 130, 72, "Maya's app", "blocks lee")
f.path("M162,188 H206", "ln")
f.node(210, 152, 130, 72, "graph service")
f.rect(390, 36, 350, 304, "panel", 12)
f.text(410, 66, "MAYA'S SHARD", "band")
f.step(708, 61, 1)
f.text(410, 94, "one transaction, locks Maya's row first", "muted", 14)
f.rect(410, 110, 310, 48, "cell-new", 5)
f.mono(426, 139, "blocks(maya, lee)", "", 14, 600)
f.mono(704, 139, "v5", "newt", 14, 600, "end")
f.rect(410, 174, 310, 48, "cell-hl", 5)
f.mono(426, 203, "following(maya, lee)", "", 14)
f.text(704, 203, "removed", "hlt", 14, 600, "end")
f.rect(410, 238, 310, 48, "cell-new", 5)
f.text(426, 267, "outbox: update lee's shard", "", 14)
f.mono(704, 267, "v5", "newt", 14, 600, "end")
f.text(410, 320, "After this commits, Maya's block is saved.", "muted", 14)
f.rect(820, 36, 350, 304, "panel", 12)
f.text(840, 66, "LEE'S SHARD", "band")
f.step(1138, 61, 2)
f.text(840, 94, "one transaction, locks lee's row first", "muted", 14)
f.rect(840, 110, 310, 48, "cell-new", 5)
f.mono(856, 139, "blocked_by(lee, maya)", "", 14, 600)
f.mono(1134, 139, "v5", "newt", 14, 600, "end")
f.rect(840, 174, 310, 48, "cell-hl", 5)
f.mono(856, 203, "following(lee, maya)", "", 14)
f.text(1134, 203, "removed", "hlt", 14, 600, "end")
f.text(840, 258, "Apply only if v5 is newer than the saved version.", "muted", 14)
f.text(840, 320, "lee's follow request locks the same row.", "muted", 14)
f.path("M342,188 H386", "ln")
f.path("M742,188 H816", "ln")
f.text(779, 176, "v5", "muted", 14, anchor="middle")
f.rect(390, 366, 780, 76, "box-ok")
f.step(418, 404, 3)
f.text(444, 398, "Clear Maya's and lee's viewer caches, then return 200.", "", 15, 600)
f.text(444, 422, "If step 2 or 3 isn't finished, return 202 and keep retrying. lee may still see Maya's posts.", "muted", 14)
f.path("M995,342 V362", "ln-ok")
f.save()

# ---------------------------------------------------------------- figure 6
f = Fig("06-delete-and-cache.svg", 1200, 560,
        "Without a lease, an old cache write restores deleted p912; with a lease, the cache refuses that write")


def lanes(x, title, lease):
    f.rect(x, 20, 570, 520, "panel", 12)
    f.text(x + 20, 50, title, "band")
    cols = [x + 90, x + 285, x + 480]
    for cx, lab in zip(cols, ("feed server", "cache", "post database")):
        f.rect(cx - 70, 68, 140, 36, "box")
        f.text(cx, 91, lab, "", 14, 600, "middle")
        f.path(f"M{cx},106 V440", "axis", False)
    a, c, d = cols
    y = 142
    f.step(a - 52, y, 1)
    f.path(f"M{a},{y} H{c - 4}", "ln-grey")
    f.text((a + c) / 2, y - 10, "p912 isn't cached", "", 13, anchor="middle")
    if lease:
        f.text((a + c) / 2, y + 20, "cache gives token t1", "newt", 13, anchor="middle")
    y = 206
    f.step(a - 52, y, 2)
    f.path(f"M{d},{y} H{a + 4}", "ln-grey")
    f.text((c + d) / 2, y - 10, "reads p912: live", "", 13, anchor="middle")
    y = 268
    f.step(a - 52, y, 3)
    f.rect(d - 72, y - 18, 144, 36, "cell-hl", 5)
    f.text(d, y + 5, "p912: deleted", "hlt", 14, 600, "middle")
    f.text(c - 10, y + 5, "ben's delete commits", "", 13, anchor="end")
    y = 330
    f.step(a - 52, y, 4)
    f.rect(c - 92, y - 18, 184, 36, "cell", 5)
    f.text(c, y + 5, "p912 and t1 removed" if lease else "p912 removed", "", 14, anchor="middle")
    y = 400
    f.step(a - 52, y, 5)
    f.path(f"M{a},{y} H{c - 4}", "ln-ok" if lease else "ln-hl")
    f.text((a + c) / 2, y - 10, "save live p912 (t1)" if lease else "save live p912", "", 13, anchor="middle")
    f.rect(x + 20, 462, 530, 58, "box-ok" if lease else "box-hl")
    f.text(x + 285, 497, "The cache refuses the old copy because t1 was cancelled." if lease
           else "The deleted post is back in the cache.", "okt" if lease else "hlt", 15, 600, "middle")


lanes(20, "WITHOUT A LEASE", False)
lanes(610, "WITH A LEASE", True)
f.save()

# ---------------------------------------------------------------- figure 7
f = Fig("07-ranked-home.svg", 1200, 440,
        "Home gathers followed and recommended posts, filters and ranks them, saves the top 200 and checks each page")
f.text(30, 40, "ONCE FOR EACH NEW LIST", "band")
f.node(30, 64, 190, 64, "recent-post index", "up to 500 followed posts")
f.node(30, 152, 190, 64, "recommendations", "up to 500 posts")
f.path("M222,96 C250,96 250,130 270,130", "ln-grey")
f.path("M222,184 C250,184 250,150 270,150", "ln-grey")
f.node(274, 92, 200, 96, "remove posts that are", "older than 48 hours, seen,", "box", "duplicate or hidden")
f.path("M476,140 H506", "ln-grey")
f.node(510, 92, 170, 96, "fast score", "choose up to 500")
f.path("M682,140 H712", "ln-grey")
f.node(716, 92, 190, 96, "ranking model", "then limits on", "box-new", "repeated authors")
f.path("M908,140 H938", "ln-grey")
f.node(942, 92, 228, 96, "ranked list", "up to 200, saved for 10 min", "box-ink", "ids and source")
f.path("M1056,190 V286", "ln-new")
f.text(1044, 244, "25 ids at a time", "newt", 14, anchor="end")

f.text(30, 262, "ON EVERY PAGE", "band")
f.node(860, 290, 310, 72, "read the next ids", "cursor: list id and position")
f.path("M856,326 H766", "ln-grey")
f.node(452, 290, 310, 72, "load the posts and authors", "a few extra in case a check fails")
f.path("M448,326 H358", "ln-grey")
f.node(30, 290, 324, 72, "check who can see them", "then return the page", "box-ok")
f.text(30, 412, "If Maya blocks lee after the first page, the check on the next page removes lee's posts. The saved order stays the same.",
       "muted", 14)
f.save()

# ---------------------------------------------------------------- figure 8
f = Fig("08-follow-race.svg", 1200, 500,
        "Copying ben's posts before saving Sam's follower row can miss p912; saving the row first cannot")


def race(x, title, rows, result, ok):
    f.rect(x, 20, 570, 460, "panel", 12)
    f.text(x + 20, 50, title, "band")
    f.text(x + 60, 80, "Sam's follow", "muted", 14)
    f.text(x + 322, 80, "ben's post and fanout", "muted", 14)
    for i, (lane, l1, l2, cls) in enumerate(rows):
        y = 94 + i * 74
        f.step(x + 32, y + 29, i + 1)
        bx = x + 60 if lane == 0 else x + 322
        f.rect(bx, y, 228, 58, cls, 5)
        f.text(bx + 14, y + 25, l1, "", 14, 600)
        f.text(bx + 14, y + 46, l2, "muted", 13)
    f.rect(x + 20, 402, 530, 58, "box-ok" if ok else "box-hl")
    f.text(x + 285, 437, result, "okt" if ok else "hlt", 15, 600, "middle")


race(20, "COPY, THEN SAVE THE ROW",
     [(0, "copy ben's posts", "p912 isn't there yet", "cell-hl"),
      (1, "p912 commits", "in the post database", "cell"),
      (1, "fanout reads followers", "Sam isn't listed yet", "cell-hl"),
      (0, "save Sam's follower row", "after both reads", "cell")],
     "Neither one adds p912 to Sam's timeline.", False)
race(610, "SAVE THE ROW, THEN COPY",
     [(1, "p912 commits", "in the post database", "cell"),
      (1, "fanout reads followers", "Sam isn't listed yet", "cell"),
      (0, "save Sam's follower row", "before copying posts", "cell-new"),
      (0, "copy ben's posts", "this includes p912", "cell-ok")],
     "Fanout missed Sam, so the copy includes p912.", True)
f.save()

# ---------------------------------------------------------------- figure 9
f = Fig("09-regions.svg", 1200, 600,
        "Each region's local post replica and change capture update a full index; Maya's graph data has a synchronous copy")
cols = [(20, "US-EAST", "ben's home region"), (415, "AP-NORTHEAST", "Maya's home region"),
        (810, "AP-SOUTHEAST", "synchronous copy of Maya's graph data")]
for x, name, sub in cols:
    f.rect(x, 20, 370, 500, "panel", 12)
    f.text(x + 20, 48, name, "band")
    f.text(x + 20, 70, sub, "muted", 13)
for i, (x, *_rest) in enumerate(cols):
    f.node(x + 30, 130, 310, 62, "post database", "leader for ben's posts" if i == 0 else "replica of ben's posts",
           "box-ink" if i == 0 else "box")
    f.path(f"M{x + 185},194 V232", "ln-grey")
    f.node(x + 30, 236, 310, 52, "local CDC and Kafka")
    f.path(f"M{x + 185},290 V318", "ln-grey")
    f.node(x + 30, 322, 310, 62, "full recent-post index", "7 days of posts from every region", "box-new")
# asynchronous copies, drawn above the boxes
f.path("M185,128 V104 H600 V126", "ln-dash")
f.path("M600,104 H995 V126", "ln-dash")
f.text(500, 96, "asynchronous", "muted", 13, anchor="middle")
f.text(900, 96, "asynchronous", "muted", 13, anchor="middle")
f.node(50, 426, 310, 72, "feed service", "serves viewers whose home is here")
f.path("M205,424 V388", "ln-grey")
f.node(430, 426, 146, 72, "feed service", "serves Maya")
f.path("M510,424 V388", "ln-grey")
f.node(626, 426, 146, 72, "Maya's graph", "leader", "box-ink")
f.path("M578,462 H622", "ln-grey")
f.path("M774,462 H866", "ln-new")
f.text(20, 558, "Blue arrow: each change to Maya's graph data waits for both copies.", "newt", 14, 600)
f.node(870, 426, 280, 72, "copy of Maya's graph", "can take over with every confirmed block", "box-ok")
f.text(20, 582, "Each region's CDC follows its own database, so a post reaches the local database before the local index.", "muted", 14)
f.save()
