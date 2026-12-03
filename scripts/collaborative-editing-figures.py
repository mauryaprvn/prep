"""Figures for markdown/system-design/10-problems/09-collaborative-editing.md.

Uses the classes and colours of scripts/feed-figures.py: grey for parts the
reader already knows, blue for the part a figure adds or the active path,
orange for a loss, a failure or a cost, green for a good outcome.

The running example: d42 says "Ship Friday" at revision 1012. Alice's A7:31,
insert(5, "on "), becomes 1013. Bob's B3:12, insert(11, " 5pm"), becomes
insert(14, " 5pm") at 1014, and B3:13, insert(18, "!"), becomes 1015. B3:14,
insert(8, "next "), becomes 1016. d42 is in slot 812, owned by S4 with epoch
307 and later by S9 with epoch 312. On board w9, N5 starts at (100, 80).

Usage: python3 scripts/collaborative-editing-figures.py markdown/system-design/10-problems/assets/collaborative-editing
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


def chars(f, x, y, s, w=30, h=36, marks=None, idx=True, size=15):
    """One cell per character. marks maps an index to a cell class; spaces show as a small open box."""
    marks = marks or {}
    for i, ch in enumerate(s):
        cls = marks.get(i, "cell")
        f.rect(x + i * w, y, w, h, cls, 3)
        blank = ch == " "
        f.mono(x + i * w + w / 2, y + h / 2 + 5, "␣" if blank else ch, "muted" if blank else "", size,
               700 if cls != "cell" else None, "middle")
        if idx:
            f.mono(x + i * w + w / 2, y + h + 15, str(i), "muted", 11, anchor="middle")


def span(a, b, cls):
    return {i: cls for i in range(a, b)}


def lines(f, x, y, rows, cls="", size=14, gap=20, mono=False, anchor="start"):
    for i, s in enumerate(rows):
        (f.mono if mono else f.text)(x, y + i * gap, s, cls, size, anchor=anchor)


# ---------------------------------------------------------------- figure 1
f = Fig("01-two-edits.svg", 1200, 500,
        "Saving whole documents loses Alice's on; the room stores both edits as revisions 1013 and 1014")
f.rect(20, 20, 540, 460, "panel", 12)
f.rect(580, 20, 600, 460, "panel", 12)
f.text(40, 52, "SAVING THE WHOLE DOCUMENT", "band")
f.text(600, 52, "SENDING EDITS TO ONE ROOM", "band")

f.rect(200, 76, 180, 44, "cell", 6)
f.mono(290, 103, "Ship Friday", "", 15, 600, "middle")
f.text(192, 103, "both start with", "muted", 13, anchor="end")
f.path("M250,122 C250,150 160,146 160,172", "ln-grey")
f.path("M330,122 C330,150 420,146 420,172", "ln-grey")
for x, who, val in ((50, "Alice saves first", "Ship on Friday"), (310, "Bob saves second", "Ship Friday 5pm")):
    f.rect(x, 176, 220, 76, "box")
    f.text(x + 110, 204, who, "", 15, 600, "middle")
    f.mono(x + 110, 232, val, "", 15, anchor="middle")
f.path("M160,254 C160,300 230,296 230,326", "ln-grey")
f.path("M420,254 C420,300 350,296 350,326", "ln-hl")
f.rect(150, 330, 280, 76, "box-hl")
f.text(290, 358, "stored document", "", 15, 600, "middle")
f.mono(290, 386, "Ship Friday 5pm", "", 15, anchor="middle")
f.text(290, 440, 'Alice\'s "on " is lost', "hlt", 15, 600, "middle")

for y, who, op in ((76, "Alice's A7:31, base 1012", 'insert(5, "on ")'),
                   (156, "Bob's B3:12, base 1012", 'insert(11, " 5pm")')):
    f.rect(600, y, 250, 64, "box")
    f.text(616, y + 26, who, "", 14, 600)
    f.mono(616, y + 50, op, "", 14)
f.path("M852,108 C890,108 900,130 936,134", "ln-new")
f.path("M852,188 C890,188 900,166 936,162", "ln-new")
f.node(940, 106, 220, 84, "room for d42", "puts edits in one order", "box-new")
f.path("M1050,192 V252", "ln-new")
f.text(600, 270, "REVISION LOG", "band")
f.text(1160, 270, "text at that revision", "muted", 13, anchor="end")
rows = [("1012", "", "", "Ship Friday", "cell"),
        ("1013", "A7:31", 'insert(5, "on ")', "Ship on Friday", "cell-ok"),
        ("1014", "B3:12", 'insert(14, " 5pm")', "Ship on Friday 5pm", "cell-ok")]
for i, (rev, eid, op, txt, cls) in enumerate(rows):
    y = 284 + i * 48
    f.rect(600, y, 560, 40, cls, 5)
    f.mono(614, y + 25, rev, "", 14, 700)
    f.mono(672, y + 25, eid, "muted", 13)
    f.mono(740, y + 25, op, "", 14)
    f.mono(1148, y + 25, txt, "", 14, anchor="end")
f.text(880, 456, "Alice added 3 characters first, so the room moves Bob's index from 11 to 14.", "newt", 14,
       600, "middle")
f.save()

# ---------------------------------------------------------------- figure 2
f = Fig("02-architecture.svg", 1200, 620,
        "Clients, edge servers, rooms on document servers, the revision log, object storage and the placement service")
for y, t, s in ((190, "Alice", "client A7"), (282, "Bob", "client B3"), (374, "viewers", "read only")):
    f.node(30, y, 150, 68, t, s)
for y, t in ((214, "edge 1"), (336, "edge 2")):
    f.node(290, y, 160, 76, t, "WebSockets, queues")
f.path("M182,224 C230,224 240,246 286,246", "ln-new")
f.path("M182,316 C230,316 240,366 286,366", "ln-new")
f.path("M182,408 C230,408 240,384 286,384", "ln-grey")
f.text(234, 210, "edits, updates", "muted", 12, anchor="middle")

f.rect(540, 170, 260, 290, "panel", 12)
f.text(556, 196, "DOCUMENT SERVERS", "band")
f.rect(556, 210, 228, 132, "box-new")
f.text(572, 236, "S4", "", 16, 700)
f.text(604, 236, "slot 812, epoch 307", "muted", 13)
f.rect(572, 248, 196, 44, "cell-new", 6)
f.text(670, 275, "room for d42", "", 14, 600, "middle")
f.rect(572, 298, 196, 32, "cell", 6)
f.text(670, 319, "up to 20,000 rooms", "muted", 13, anchor="middle")
f.node(556, 360, 228, 80, "S9", "other slots and rooms")
f.path("M452,246 C500,246 510,262 568,266", "ln-new")
f.path("M452,372 C510,372 516,286 568,280", "ln-new")

f.node(556, 40, 228, 76, "placement service", "slot to server and epoch")
f.path("M670,168 V120", "ln-grey")
f.text(680, 150, "S4 renews its lease", "muted", 12)
f.path("M554,78 H400 C372,78 370,120 370,210", "ln-dash")
f.text(462, 66, "copy of the table", "muted", 12, anchor="middle")
f.node(910, 40, 250, 76, "permission service", "roles and changes")
f.path("M908,96 C860,110 830,150 802,188", "ln-grey")

f.rect(910, 186, 250, 112, "box-ink")
f.text(1035, 214, "revision log", "", 15, 600, "middle")
f.text(1035, 236, "sharded database, 3 zones", "muted", 13, anchor="middle")
f.text(1035, 262, "append only if", "muted", 12, anchor="middle")
f.mono(1035, 282, "epoch and head_rev match", "newt", 12, 600, "middle")
f.path("M786,262 C840,262 850,242 906,242", "ln-new")
f.text(848, 228, "append", "newt", 13, 600, "middle")
f.node(910, 344, 250, 76, "change events (Kafka)", "search, activity, mentions")
f.path("M1035,300 V340", "ln-grey")
f.node(910, 466, 250, 76, "object storage", "snapshots, versions, images")
f.path("M786,314 C880,322 850,492 906,498", "ln-grey")
f.text(842, 478, "snapshots", "muted", 12, anchor="end")
f.path("M28,316 H14 V582 H1035 V546", "ln-dash")
f.text(500, 572, "images upload directly, using presigned URLs", "muted", 13, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 3
f = Fig("03-edit-path.svg", 1200, 660,
        "Alice's edit becomes revision 1013 and Bob's becomes 1014; each is committed before it is acknowledged and shared")
LX = {"A7": 110, "edge": 340, "room": 600, "log": 860, "B3": 1090}
for k, t in (("A7", "Alice's client A7"), ("edge", "edges"), ("room", "room on S4"), ("log", "revision log"),
             ("B3", "Bob's client B3")):
    f.rect(LX[k] - 88, 20, 176, 40, "box-new" if k == "room" else "box")
    f.text(LX[k], 45, t, "", 14, 600, "middle")
    f.path(f"M{LX[k]},62 V600", "ln-dash", False)


def msg(y, a, b, s, cls="ln-new", tcls="newt", pos=None, mono=True):
    x1, x2 = LX[a], LX[b]
    d = 6 if x2 > x1 else -6
    f.path(f"M{x1 + d},{y} H{x2 - d}", cls)
    cx = pos if pos is not None else (x1 + x2) / 2
    w = len(s) * (7.9 if mono else 6.9) + 10
    f.el.append(f'<rect x="{cx - w / 2}" y="{y - 24}" width="{w}" height="18" fill="#ffffff"/>')
    (f.mono if mono else f.text)(cx, y - 10, s, tcls, 13, 600, "middle")


f.el.append(f'<rect x="{LX["A7"] - 64}" y="72" width="128" height="22" fill="#ffffff"/>')
f.mono(LX["A7"], 88, "Ship on Friday", "okt", 13, 600, "middle")
msg(128, "A7", "room", 'insert(5, "on ")', pos=225)
f.text(225, 148, "A7:31, base 1012", "muted", 13, anchor="middle")
f.step(22, 124, 1)
f.step(LX["edge"], 128, 2)
f.text(LX["edge"] + 18, 148, "d42 is in slot 812, on S4", "muted", 12)
f.rect(490, 160, 220, 32, "cell-new", 6)
f.text(600, 181, "check role, size, format, id", "", 13, 600, "middle")
f.step(472, 176, 3)
msg(230, "room", "log", "append 1013, epoch 307")
f.step(LX["log"] + 26, 226, 4)
msg(268, "B3", "room", 'insert(11, " 5pm")', cls="ln-grey", tcls="", pos=975)
f.text(975, 288, "B3:12, base 1012", "muted", 13, anchor="middle")
msg(308, "log", "room", "committed in 2 of 3 zones", cls="ln-ok", tcls="okt", mono=False)
msg(350, "room", "A7", "ack 1013", cls="ln-ok", tcls="okt", pos=470)
msg(350, "room", "B3", "revision 1013", cls="ln-ok", tcls="okt", pos=975)
f.rect(490, 370, 220, 46, "cell-new", 6)
f.text(600, 389, "move B3:12 past 1013", "", 13, 600, "middle")
f.mono(600, 407, "index 11 becomes 14", "newt", 13, 600, "middle")
f.step(472, 393, 5)
msg(454, "room", "log", "append 1014, epoch 307")
msg(494, "log", "room", "committed", cls="ln-ok", tcls="okt", mono=False)
msg(536, "room", "A7", "revision 1014", cls="ln-ok", tcls="okt", pos=470)
msg(536, "room", "B3", "ack 1014", cls="ln-ok", tcls="okt", pos=975)
f.step(22, 532, 6)
for k in ("A7", "B3"):
    f.rect(LX[k] - 100, 580, 200, 40, "cell-ok", 6)
    f.mono(LX[k], 605, "Ship on Friday 5pm", "", 14, 600, "middle")
f.text(600, 645, "Nobody sees a revision, and no edit is acknowledged, until its append commits.", "muted", 14,
       anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 4
f = Fig("04-batched-appends.svg", 1200, 470,
        "Edits that arrive during an append are saved together in the next append")
X0, MS = 210, 23.5


def tx(t):
    return X0 + t * MS


f.rect(20, 20, 1160, 252, "panel", 12)
f.text(40, 50, "ONE APPEND AT A TIME, WITH WAITING EDITS SAVED TOGETHER", "band")
f.text(40, 98, "edits processed", "", 14, 600)
for t, rev in ((0, "1013"), (2.5, "1014"), (5, "1015"), (7.5, "1016")):
    f.rect(tx(t), 80, 52, 28, "cell-new", 5)
    f.mono(tx(t) + 26, 99, rev, "", 13, 600, "middle")
f.text(tx(10.5), 99, "1014 to 1016 wait in memory", "muted", 13)
f.text(40, 158, "append", "", 14, 600)
for t, lab in ((0, "save 1013"), (10, "save 1014, 1015 and 1016")):
    f.rect(tx(t), 136, 10 * MS - 4, 34, "bar", 5)
    f.text(tx(t) + 5 * MS - 2, 158, lab, "newt", 14, 600, "middle")
f.text(40, 224, "acked and shared", "", 14, 600)
for t, lab in ((10, "1013"), (20, "1014 to 1016")):
    f.path(f"M{tx(t) - 2},172 V200", "ln-ok")
    w = 64 if lab == "1013" else 122
    f.rect(tx(t) - 2 - w / 2, 204, w, 30, "cell-ok", 5)
    f.mono(tx(t) - 2, 224, lab, "", 13, 600, "middle")
f.text(1160, 224, "4 edits saved after 20 ms", "okt", 14, 600, "end")

f.rect(20, 286, 1160, 112, "panel", 12)
f.text(40, 316, "A SEPARATE APPEND FOR EACH EDIT", "band")
f.text(40, 360, "append", "", 14, 600)
for i, rev in enumerate(("1013", "1014", "1015", "1016")):
    f.rect(tx(i * 10), 338, 10 * MS - 4, 34, "bar-hl", 5)
    f.text(tx(i * 10) + 5 * MS - 2, 360, "save " + rev, "hlt", 14, 600, "middle")
f.path(f"M{X0},414 H{tx(40)}", "axis", False)
for t in (0, 10, 20, 30, 40):
    f.path(f"M{tx(t)},414 V421", "axis", False)
    f.text(tx(t), 440, f"{t} ms", "muted", 13, anchor="middle")
f.text(40, 440, "each append: 10 ms", "muted", 13)
f.save()

# ---------------------------------------------------------------- figure 5
f = Fig("05-open-and-join.svg", 1200, 520,
        "A room loads a snapshot and later revisions, then adds a client and copies the content in one step")
f.text(40, 40, "OPENING THE ROOM", "band")
f.node(40, 70, 190, 84, "snapshot", "d42 at revision 1000", "box-ink")
f.text(252, 118, "+", "muted", 20, 600, "middle")
for i, r in enumerate(("1001", "1002", "...", "1015")):
    f.rect(274 + i * 70, 90, 64, 44, "cell", 5)
    f.mono(306 + i * 70, 117, r, "", 14, 600, "middle")
f.text(414, 158, "15 revisions after it", "muted", 13, anchor="middle")
f.path("M562,112 H636", "ln-new")
f.text(599, 100, "replay", "newt", 13, 600, "middle")
f.rect(640, 64, 270, 96, "box-new")
f.text(775, 94, "room for d42", "", 15, 600, "middle")
f.text(775, 116, "content at revision 1015", "muted", 13, anchor="middle")
f.text(775, 138, "epoch 307 is in the head row", "muted", 13, anchor="middle")
f.path("M1006,112 H914", "ln-grey")
f.text(960, 100, "open", "muted", 13, anchor="middle")
f.node(1010, 76, 150, 72, "new client")

f.rect(20, 200, 1160, 130, "panel", 12)
f.text(40, 230, "ADD THE CLIENT AND COPY THE CONTENT IN ONE STEP", "band")
f.rect(40, 250, 300, 54, "cell-new", 6)
f.text(190, 282, "add client, copy content at 1015", "", 14, 600, "middle")
f.path("M342,277 H386", "ln-new")
seq = [("content at 1015", 170), ("1016", 90), ("1017", 90)]
x = 390
for i, (lab, w) in enumerate(seq):
    f.rect(x, 250, w, 54, "cell-ok", 6)
    f.text(x + w / 2, 282, lab, "", 14, 600, "middle")
    if i < 2:
        f.path(f"M{x + w + 2},277 H{x + w + 34}", "ln-ok")
    x += w + 38
f.text(870, 282, "the client gets every revision", "okt", 15, 600)

f.rect(20, 346, 1160, 150, "panel", 12)
f.text(40, 376, "COPY THE CONTENT FIRST, THEN ADD THE CLIENT", "band")
seq = [("copy content at 1015", 190, "cell"), ("1016 commits", 140, "cell-hl"), ("add client", 120, "cell"),
       ("1017", 90, "cell")]
x = 40
for i, (lab, w, cls) in enumerate(seq):
    f.rect(x, 396, w, 54, cls, 6)
    f.text(x + w / 2, 428, lab, "", 14, 600, "middle")
    if i < 3:
        f.path(f"M{x + w + 2},423 H{x + w + 34}", "ln-grey")
    x += w + 38
f.text(870, 420, "1016 isn't in the content,", "hlt", 15, 600)
f.text(870, 442, "and it's never sent", "hlt", 15, 600)
f.text(309, 478, "1016 commits before the client is on the room's list", "muted", 13, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 6
f = Fig("06-client-states.svg", 1200, 430,
        "Bob's screen, in-flight edit and buffer as revisions 1013, 1014 and 1015 arrive")
cols = [("Bob types", '" 5pm", then "!"'), ("revision 1013 arrives", 'insert(5, "on ")'),
        ("1014 is acknowledged", "send the buffer"), ("1015 is acknowledged", "nothing unsaved")]
CW, CX = 254, 138
for i, (t, s) in enumerate(cols):
    x = CX + i * (CW + 8)
    f.rect(x, 20, CW, 58, "box-new" if i == 1 else "box")
    f.text(x + CW / 2, 44, t, "", 15, 600, "middle")
    (f.mono if i == 1 else f.text)(x + CW / 2, 66, s, "newt" if i == 1 else "muted", 13, anchor="middle")
for y, lab in ((122, "screen"), (212, "in flight"), (326, "buffer")):
    f.text(20, y + 5, lab, "", 15, 600)
screen = ["Ship Friday 5pm!"] + ["Ship on Friday 5pm!"] * 3
fl = [("B3:12", 'insert(11, " 5pm")', "base 1012"), ("B3:12", 'insert(14, " 5pm")', "past revision 1013"),
      ("B3:13", 'insert(18, "!")', "base 1014"), None]
buf = ['insert(15, "!")', 'insert(18, "!")', None, None]
for i in range(4):
    x = CX + i * (CW + 8)
    f.rect(x, 94, CW, 52, "cell-new" if i == 1 else ("cell-ok" if i == 3 else "cell"), 6)
    f.mono(x + CW / 2, 125, screen[i], "", 15, 600, "middle")
    if fl[i]:
        f.rect(x, 160, CW, 96, "cell-new" if i in (1, 2) else "cell", 6)
        f.mono(x + CW / 2, 186, fl[i][0], "muted", 13, 600, "middle")
        f.mono(x + CW / 2, 211, fl[i][1], "newt" if i in (1, 2) else "", 15, 600, "middle")
        f.text(x + CW / 2, 238, fl[i][2], "muted", 13, anchor="middle")
    else:
        f.rect(x, 160, CW, 96, "box", 6)
        f.text(x + CW / 2, 213, "empty", "muted", 14, anchor="middle")
    if buf[i]:
        f.rect(x, 270, CW, 100, "cell-new" if i == 1 else "cell", 6)
        f.mono(x + CW / 2, 326, buf[i], "newt" if i == 1 else "", 15, 600, "middle")
    else:
        f.rect(x, 270, CW, 100, "box", 6)
        f.text(x + CW / 2, 325, "empty", "muted", 14, anchor="middle")
f.text(600, 408, 'Both of Bob\'s edits come after "on ", so their indexes go up by 3: 11 to 14, and 15 to 18.', "muted",
       14, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 7
f = Fig("07-placement.svg", 1200, 500,
        "d42 hashes to slot 812, which the placement table assigns to S4 with epoch 307")
f.rect(20, 20, 420, 460, "panel", 12)
f.text(40, 50, "EDGE", "band")
f.rect(40, 72, 380, 48, "cell", 6)
f.mono(230, 101, "hash(d42) mod 65,536 = 812", "", 14, 600, "middle")
f.path("M230,122 V164", "ln-new")
f.text(40, 190, "copy of the placement table", "", 14, 600)
f.rect(40, 202, 380, 34, "cell", 4)
for x, s in ((60, "slot"), (190, "server"), (310, "epoch")):
    f.text(x, 224, s, "muted", 13, 600)
for i, (a, b, c, cls) in enumerate((("811", "S9", "291", "box"), ("812", "S4", "307", "cell-new"),
                                    ("813", "S2", "298", "box"))):
    y = 240 + i * 44
    f.rect(40, y, 380, 40, cls, 4)
    for x, s in ((60, a), (190, b), (310, c)):
        f.mono(x, y + 25, s, "newt" if cls == "cell-new" else "", 14, 600)
f.text(40, 404, "If this copy is old, S4 says it no", "muted", 13)
f.text(40, 424, "longer owns the slot. The edge", "muted", 13)
f.text(40, 444, "then refreshes the table and retries.", "muted", 13)

f.node(540, 44, 260, 80, "placement service", "table, leases and the epoch counter", "box-ink")
f.path("M538,84 C490,84 470,120 452,192", "ln-dash")
f.text(500, 72, "copy", "muted", 13, anchor="middle")
f.rect(540, 238, 260, 150, "box-new")
f.text(560, 268, "S4", "", 17, 700)
f.text(596, 268, "owns about 164 slots", "muted", 13)
f.rect(560, 284, 220, 42, "cell-new", 6)
f.text(670, 310, "room for d42, epoch 307", "", 14, 600, "middle")
f.rect(560, 334, 220, 38, "cell", 6)
f.text(670, 358, "other rooms", "muted", 13, anchor="middle")
f.path("M422,304 H536", "ln-new")
f.text(480, 292, "edits", "newt", 13, 600, "middle")
f.path("M670,236 V128", "ln-grey")
lines(f, 682, 172, ["one 10-second lease for S4,", "renewed every 3 seconds"], "muted", 13, 19)

f.rect(900, 190, 280, 246, "box-ink")
f.text(1040, 220, "revision log", "", 15, 600, "middle")
f.text(920, 250, "d42's head row", "muted", 13, 600)
for i, (k, v) in enumerate((("epoch", "307"), ("head_rev", "1015"), ("generation", "3"))):
    y = 260 + i * 40
    f.rect(920, y, 240, 36, "cell-new" if k == "epoch" else "cell", 4)
    f.mono(934, y + 23, k, "", 14)
    f.mono(1146, y + 23, v, "newt" if k == "epoch" else "", 14, 700, "end")
f.path("M802,304 H896", "ln-new")
f.text(849, 292, "append", "newt", 13, 600, "middle")
lines(f, 1040, 400, ["checks the epoch and", "head_rev on every append"], "muted", 13, 19, anchor="middle")
f.text(800, 466, "The lease detects a failed server. The epoch stops its old rooms from saving.", "muted", 14,
       anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 8
f = Fig("08-takeover.svg", 1200, 560,
        "S4 pauses, its lease expires, S9 records epoch 312 before it reads the log, and S4's late append is rejected")
X0, SEC = 190, 60


def sx(t):
    return X0 + t * SEC


for y, t, s in ((84, "S4", "epoch 307"), (164, "placement", "slot 812"), (244, "S9", "epoch 312"),
                (324, "d42's head row", "epoch allowed to append")):
    f.text(30, y, t, "", 15, 600)
    f.text(30, y + 18, s, "muted", 12)
f.rect(sx(0), 64, sx(15) - sx(0), 44, "cell-hl", 5)
f.text((sx(0) + sx(15)) / 2, 91, "paused, with B3:14 waiting to become revision 1016", "hlt", 14, 600, "middle")
f.rect(sx(0), 144, sx(10) - sx(0), 44, "cell", 5)
f.text((sx(0) + sx(10)) / 2, 171, "S4's lease, last renewed at 0 s", "", 14, anchor="middle")
f.rect(sx(10.5), 144, sx(16) - sx(10.5), 44, "cell-new", 5)
f.text((sx(10.5) + sx(16)) / 2, 171, "slot 812: S9, epoch 312", "newt", 14, 600, "middle")
f.rect(sx(12.2), 224, sx(16) - sx(12.2), 44, "cell-ok", 5)
f.text((sx(12.2) + sx(16)) / 2, 251, "room open, 1016 saved", "", 14, 600, "middle")
f.rect(sx(0), 304, sx(11.1) - sx(0), 44, "cell", 5)
f.mono((sx(0) + sx(11.1)) / 2, 331, "307", "", 15, 700, "middle")
f.rect(sx(11.1), 304, sx(16) - sx(11.1), 44, "cell-new", 5)
f.mono((sx(11.1) + sx(16)) / 2, 331, "312", "newt", 15, 700, "middle")
f.path(f"M{sx(10)},140 V380", "ln-dash", False)
f.step(sx(10.5), 128, 1)
f.path(f"M{sx(11.1)},256 V300", "ln-new")
f.step(sx(11.1), 244, 2)
f.step(sx(11.75), 244, 3)
f.path(f"M{sx(11.75)},300 V259", "ln-new")
f.step(sx(12.2) + 14, 212, 4)
f.path(f"M{sx(15) + 2},86 H1174 V326 H{sx(16) + 4}", "ln-hl")
f.text(sx(16), 368, "append with 307: rejected", "hlt", 13, 600, "end")
f.step(sx(15), 52, 5)
f.path(f"M{X0},380 H{sx(16)}", "axis", False)
for t in (0, 5, 10, 15):
    f.path(f"M{sx(t)},380 V387", "axis", False)
    f.text(sx(t), 406, f"{t} s", "muted", 13, anchor="middle")
steps = [("1", "At 10.5 s, the placement service gives slot 812 to S9 with epoch 312."),
         ("2", "S9 puts 312 in d42's head row. From here, appends with 307 match no row."),
         ("3", "Only then, S9 reads the snapshot and revisions through 1015."),
         ("4", "Bob's client resends B3:14, and S9 saves it as revision 1016."),
         ("5", "S4 wakes and tries to append with 307. Nothing is saved, and its room closes.")]
for i, (n, s) in enumerate(steps):
    y = 438 + i * 25
    f.step(204, y - 5, n)
    f.text(226, y, s, "hlt" if n == "5" else "", 14, 600 if n in "25" else None)
f.save()

# ---------------------------------------------------------------- figure 9
f = Fig("09-history.svg", 1200, 520,
        "Opening, viewing 3 pm on Tuesday and restoring revision 1012 all use the same revision log")
f.text(40, 42, "REVISION LOG", "band")
seg = [("1 to 500", 170, "cell"), ("501 to 842", 170, "cell"), ("843 to 1000", 170, "cell"),
       ("1001 to 1012", 180, "cell"), ("1013 to 1015", 180, "cell"), ("1016", 110, "cell-new")]
x, pos = 40, {}
for lab, w, cls in seg:
    f.rect(x, 58, w, 48, cls, 5)
    f.mono(x + w / 2, 87, lab, "newt" if cls == "cell-new" else "", 14, 600, "middle")
    pos[lab] = (x, w)
    x += w + 6
f.text(pos["1016"][0] + 55, 128, "restore", "newt", 13, 600, "middle")
for lab, name in (("1 to 500", "snapshot at 500"), ("843 to 1000", "snapshot at 1000")):
    px = pos[lab][0] + pos[lab][1]
    f.path(f"M{px},108 V136", "ln-grey")
    f.rect(px - 86, 140, 172, 44, "box-ink", 6)
    f.text(px, 167, name, "", 14, 600, "middle")


def use(y, title, start, end, note, cls):
    f.rect(20, y, 1160, 84, "panel", 10)
    f.text(40, y + 28, title, "", 15, 600)
    f.text(40, y + 54, note, "muted", 14)
    f.mono(820, y + 34, start, "", 14, 600)
    f.mono(820, y + 60, end, cls, 14, 600)


use(204, "Open d42 at revision 1015", "load snapshot 1000", "replay 1001 to 1015", "The newest snapshot, then 15 revisions.",
    "okt")
use(298, "Show 3 pm on Tuesday", "load snapshot 500", "replay 501 to 842",
    "842 is the last revision at or before 3 pm. A snapshot at 1000 is too new.", "okt")
use(392, "Restore revision 1012", "keep 5, delete 3, keep 6, delete 5", "store it as 1016",
    'Turns "Ship on Friday 5pm!" back into "Ship Friday". Revisions 1013 to 1015 stay in the log.', "newt")
f.text(600, 504, "Moving the head back to 1012 would reuse numbers 1013 to 1015, which clients already have.", "hlt", 14,
       600, "middle")
f.save()

# ---------------------------------------------------------------- figure 10
f = Fig("10-formatting.svg", 1200, 596,
        "Three rules for an insert inside a phrase being made bold; only the rule used in both directions makes all copies bold and equal")
base = "Ship on Friday 5pm!"
after = "Ship on next Friday 5pm!"
W0 = 34
f.text(40, 42, "REVISION 1015", "band")
chars(f, 200, 58, base, W0, 38, span(5, 14, "cell-new"))
f.path(f"M{200 + 5 * W0},126 H{200 + 14 * W0}", "ln-new", False)
f.text(200 + 12.2 * W0, 148, "Alice: format(5, 14, bold)", "newt", 14, 600, "middle")
f.path(f"M{200 + 8 * W0},24 V56", "ln-hl")
f.text(200 + 8 * W0 + 16, 38, 'Bob: insert(8, "next "), stored first as 1016', "hlt", 14, 600)
SW = 23
f.text(312, 190, "SERVER", "band", 13, anchor="middle")
f.text(892, 190, "ALICE'S CLIENT", "band", 13, anchor="middle")
bold_all = span(5, 19, "cell-new")
bold_gap = {**span(5, 8, "cell-new"), **span(8, 13, "cell-hl"), **span(13, 19, "cell-new")}
rules = [("No rule", "formatting doesn't apply to the insert", bold_gap, bold_gap,
          'The copies match, but "next " isn\'t bold.', "hlt"),
         ("Only the range grows", "the insert doesn't get its formatting", bold_all, bold_gap,
          'The copies differ: "next " is bold only on the server.', "hlt"),
         ("Both directions", "the range grows, and the insert gets its formatting", bold_all, bold_all,
          "The copies match, and the whole phrase is bold.", "okt")]
for i, (name, note, s1, s2, out, cls) in enumerate(rules):
    y = 204 + i * 118
    f.rect(20, y, 1160, 106, "panel", 10)
    f.text(36, y + 29, name, "", 15, 600)
    f.text(36 + len(name) * 8.2 + 14, y + 29, note, "muted", 13)
    f.text(1164, y + 29, out, cls, 14, 600, "end")
    chars(f, 36, y + 50, after, SW, 38, s1, False, 14)
    chars(f, 616, y + 50, after, SW, 38, s2, False, 14)
f.text(36, 578, "Blue cells are bold. Orange cells are inside the phrase but aren't bold.", "muted", 13)
f.save()

# ---------------------------------------------------------------- figure 11
f = Fig("11-board-layers.svg", 1200, 500,
        "The local value hides newer server values until Alice's move is acknowledged or rejected")
cols = [("Alice drops N5", "not saved yet", (100, 80), (400, 120), (400, 120), "box"),
        ("revision 58 arrives", "Bob's move", (250, 300), (400, 120), (400, 120), "box-new"),
        ("59 is acknowledged", "Alice's move is accepted", (400, 120), None, (400, 120), "box-ok"),
        ("or Alice's move is rejected", "the screen shows the server value", (250, 300), None, (250, 300), "box-hl")]
CW, CX = 254, 138
for y, lab in ((118, "server layer"), (172, "local layer"), (330, "Alice sees")):
    f.text(20, y + 5, lab, "", 15, 600)
for i, (t, s, srv, loc, see, cls) in enumerate(cols):
    x = CX + i * (CW + 8)
    f.rect(x, 20, CW, 60, cls)
    f.text(x + CW / 2, 45, t, "", 15, 600, "middle")
    f.text(x + CW / 2, 67, s, "muted", 13, anchor="middle")
    changed = i in (1, 2)
    f.rect(x, 94, CW, 44, "cell-new" if changed else "cell", 6)
    f.mono(x + CW / 2, 122, f"pos {srv}", "newt" if changed else "", 14, 600, "middle")
    f.rect(x, 148, CW, 44, "cell" if loc else "box", 6)
    if loc:
        f.mono(x + CW / 2, 176, f"pos {loc}", "", 14, 600, "middle")
    else:
        f.text(x + CW / 2, 176, "empty", "muted", 14, anchor="middle")
    bx, by, bw, bh = x, 208, CW, 222
    f.rect(bx, by, bw, bh, "panel", 8)

    def pt(p):
        return bx + p[0] * 0.43, by + p[1] * 0.50

    if srv != see:
        gx, gy = pt(srv)
        f.el.append(f'<rect x="{gx}" y="{gy}" width="62" height="40" rx="4" fill="none" stroke="#5b6573" stroke-dasharray="5 4"/>')
        f.text(gx + 31, gy + 56, "server value", "muted", 11, anchor="middle")
    nx, ny = pt(see)
    f.rect(nx, ny, 62, 40, "cell-hl" if i == 3 else "cell-ok", 4)
    f.text(nx + 31, ny + 25, "N5", "", 14, 700, "middle")
f.text(600, 466, "N5 stays at (400, 120) on Alice's screen unless the move is rejected. Without a local layer,", "muted", 14,
       anchor="middle")
f.text(600, 486, "it would jump to (250, 300) when revision 58 arrives, then back when 59 is acknowledged.", "muted",
       14, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 12
f = Fig("12-drag.svg", 1200, 440,
        "Drag previews are sent 10 times a second and never saved; only the drop is saved")
for px, title in ((20, "ALICE DROPS N5"), (610, "ALICE'S CLIENT DISCONNECTS")):
    f.rect(px, 20, 570, 400, "panel", 12)
    f.text(px + 20, 52, title, "band")
for px, frac in ((20, 1.0), (610, 0.55)):
    x0, x1 = px + 150, px + 450
    end = x0 + (x1 - x0) * frac
    f.text(px + 20, 100, "pointer", "", 14, 600)
    f.text(px + 20, 118, "up to 60/s", "muted", 12)
    n = int(60 * frac)
    for k in range(n + 1):
        cx = x0 + (end - x0) * k / n
        f.el.append(f'<circle cx="{cx:.1f}" cy="98" r="2.2" fill="#5b6573"/>')
    f.text(px + 20, 178, "previews", "", 14, 600)
    f.text(px + 20, 196, "10/s, not saved", "muted", 12)
    m = int(10 * frac)
    for k in range(m + 1):
        cx = x0 + (end - x0) * k / m
        f.el.append(f'<circle cx="{cx:.1f}" cy="176" r="6" fill="#e3ecfb" stroke="#3b6fd8" stroke-width="1.5" stroke-dasharray="3 2"/>')
    f.text(px + 20, 256, "revision log", "", 14, 600)
    f.path(f"M{x0},254 H{px + 540}", "axis", False)
f.path("M470,104 V222", "ln-ok")
f.rect(322, 226, 256, 56, "cell-ok", 6)
f.text(450, 248, "one revision", "", 14, 600, "middle")
f.mono(450, 270, "set(N5, pos = (400, 120))", "", 13, anchor="middle")
lines(f, 305, 336, ["Clients show the previews while Alice drags.", "When Alice drops N5, they show the saved position."],
      "", 14, 24, anchor="middle")
f.text(305, 396, "60 positions, 1 revision for a 1-second drag", "okt", 14, 600, "middle")
f.path("M925,86 V196", "ln-hl", False)
f.text(935, 104, "connection lost", "hlt", 13, 600)
f.text(935, 180, "no more previews", "muted", 13)
f.text(950, 246, "nothing is saved", "muted", 13, anchor="middle")
lines(f, 895, 336, ["Other clients remove the preview when it expires,", "then show the last saved position."], "", 14, 24,
      anchor="middle")
f.text(895, 396, "N5 is back at (100, 80)", "hlt", 14, 600, "middle")
f.save()

# ---------------------------------------------------------------- figure 13
f = Fig("13-board-area.svg", 1200, 530,
        "A client loads the objects in view and any others needed to draw them; moves into and out of view send or remove objects")
f.rect(20, 20, 690, 490, "panel", 12)
f.text(40, 50, "BOARD w9", "band")
f.el.append('<rect x="60" y="90" width="390" height="330" rx="8" fill="#ffffff" stroke="#3b6fd8" stroke-width="3"/>')
f.text(72, 82, "Alice's view", "newt", 14, 600)
f.rect(90, 150, 220, 200, "box", 6)
f.text(104, 174, "F2 (frame)", "muted", 13, 600)
f.rect(130, 210, 130, 80, "cell-new", 5)
f.text(195, 246, "N5", "", 16, 700, "middle")
f.text(195, 268, "in view", "muted", 12, anchor="middle")
f.rect(548, 210, 130, 80, "cell-ok", 5)
f.text(613, 246, "N8", "", 16, 700, "middle")
f.text(613, 268, "loaded for the arrow", "okt", 11, 600, "middle")
f.path("M262,250 H544", "ln")
f.text(382, 240, "arrow", "muted", 13, anchor="middle")
for x, y, n in ((500, 100, "N20"), (560, 360, "N31"), (240, 440, "N44")):
    f.rect(x, y, 110, 54, "cell", 5)
    f.text(x + 55, y + 24, n, "muted", 14, 600, "middle")
    f.text(x + 55, y + 42, "not loaded", "muted", 11, anchor="middle")

f.text(740, 50, "WHEN A MOVE CROSSES THE EDGE OF THE VIEW", "band")
for y, title, out in ((70, "N5 moves into view", "send all of N5 and what it needs"),
                      (292, "N5 moves out of view", "tell the client to remove N5")):
    into = y == 70
    f.rect(740, y, 440, 206, "box")
    f.text(760, y + 30, title, "", 15, 600)
    f.el.append(f'<rect x="770" y="{y + 50}" width="150" height="96" rx="6" fill="#ffffff" stroke="#3b6fd8" stroke-width="2.5"/>')
    f.text(845, y + 66, "view", "newt", 12, 600, "middle")
    inside, outside = (810, y + 86), (1030, y + 86)
    a, b = (outside, inside) if into else (inside, outside)
    f.el.append(f'<rect x="{a[0]}" y="{a[1]}" width="60" height="40" rx="4" fill="none" stroke="#5b6573" stroke-dasharray="5 4"/>')
    f.text(a[0] + 30, a[1] + 25, "N5", "muted", 13, 600, "middle")
    f.rect(b[0], b[1], 60, 40, "cell-ok" if into else "cell-hl", 4)
    f.text(b[0] + 30, b[1] + 25, "N5", "", 13, 700, "middle")
    if into:
        f.path(f"M1028,{y + 106} H874", "ln-ok")
    else:
        f.path(f"M872,{y + 106} H1026", "ln-hl")
    f.text(960, y + 182, out, "okt" if into else "hlt", 14, 600, "middle")
f.save()

# ---------------------------------------------------------------- figure 14
f = Fig("14-presence.svg", 1200, 470,
        "Bob's cursor at index 8 of revision 1015 is at index 13 in revision 1016, before Friday in both")
CW = 32


def caret(x, y, i, label, cls="newt", line="ln-new"):
    cx = x + i * CW
    f.path(f"M{cx},{y - 8} V{y + 44}", line, False)
    f.text(cx, y - 16, label, cls, 14, 600, "middle")


f.rect(20, 20, 1160, 136, "panel", 12)
f.text(40, 50, "BOB SENDS", "band")
f.mono(40, 84, "cursor: 8", "newt", 15, 600)
f.mono(40, 108, "rev: 1015", "newt", 15, 600)
chars(f, 250, 84, "Ship on Friday 5pm!", CW, 38)
caret(250, 84, 8, "Bob, 8")
f.text(880, 106, "The cursor is just before Friday.", "muted", 14)

f.rect(20, 168, 1160, 136, "panel", 12)
f.text(40, 198, "ALICE IS AT 1016", "band")
f.text(40, 232, 'has insert(8, "next ")', "", 14)
f.text(40, 254, "moves 8 to 13", "okt", 14, 600)
chars(f, 250, 232, "Ship on next Friday 5pm!", CW, 38, span(8, 13, "cell-new"))
caret(250, 232, 13, "Bob, 13", "okt", "ln-ok")
f.text(1034, 248, "Still just before", "okt", 14, 600)
f.text(1034, 268, "Friday", "okt", 14, 600)

f.rect(20, 316, 1160, 136, "panel", 12)
f.text(40, 346, "ALICE IS AT 1014", "band")
f.text(40, 380, "1015 hasn't arrived", "", 14)
f.text(40, 402, "keeps the cursor for later", "hlt", 14, 600)
chars(f, 250, 380, "Ship on Friday 5pm", CW, 38)
f.text(850, 394, "Alice's client waits for revision 1015,", "hlt", 14, 600)
f.text(850, 414, "then shows the cursor at 8.", "hlt", 14, 600)
f.save()

# ---------------------------------------------------------------- figure 15
f = Fig("15-busy-document.svg", 1200, 520,
        "Frames for editors and combined updates for viewers cut 510,000 messages per second to 6,000")
f.node(30, 130, 180, 84, "20 people typing", "5 edits/s each")
f.path("M212,172 H282", "ln-new")
f.text(247, 160, "100/s", "newt", 13, 600, "middle")
f.node(286, 124, 170, 96, "room for d7", "one order", "box-new")
f.path("M458,152 C500,152 500,96 536,96", "ln-new")
f.path("M458,192 C500,192 500,250 536,250", "ln-new")
f.rect(540, 50, 230, 92, "cell-new", 8)
f.text(655, 78, "editors' frames", "", 15, 600, "middle")
f.text(655, 100, "1 every 100 ms", "muted", 13, anchor="middle")
f.text(655, 122, "every revision, in order", "muted", 13, anchor="middle")
f.rect(540, 204, 230, 92, "cell", 8)
f.text(655, 232, "viewers' updates", "", 15, 600, "middle")
f.text(655, 254, "1 every second", "muted", 13, anchor="middle")
f.text(655, 276, "revisions combined into one", "muted", 13, anchor="middle")
f.node(830, 124, 130, 96, "edges", "up to 72", "box", "copies")
f.path("M772,96 C806,96 800,152 826,152", "ln-new")
f.path("M772,250 C806,250 800,192 826,192", "ln-new")
f.path("M962,152 C996,152 992,96 1020,96", "ln-ok")
f.path("M962,192 C996,192 992,250 1020,250", "ln-ok")
f.rect(1024, 50, 156, 92, "box")
f.text(1102, 78, "100 editors", "", 15, 600, "middle")
f.text(1102, 102, "10/s each", "muted", 13, anchor="middle")
f.text(1102, 126, "1,000/s in total", "okt", 13, 600, "middle")
f.rect(1024, 204, 156, 92, "box")
f.text(1102, 232, "5,000 viewers", "", 15, 600, "middle")
f.text(1102, 256, "1/s each", "muted", 13, anchor="middle")
f.text(1102, 280, "5,000/s in total", "okt", 13, 600, "middle")

f.path("M30,336 H1170", "axis", False)
f.text(30, 368, "MESSAGES TO CLIENTS", "band")
f.text(30, 408, "every edit to everyone", "", 14, 600)
f.rect(250, 386, 720, 34, "bar-hl", 4)
f.mono(984, 409, "510,000/s", "hlt", 15, 700)
f.text(30, 462, "frames and combined updates", "", 14, 600)
f.rect(250, 440, 720 * 6000 / 510000, 34, "bar", 4)
f.mono(274, 463, "6,000/s", "newt", 15, 700)
f.text(364, 463, "85 times fewer", "okt", 14, 600)
f.text(30, 504, "Bars are to scale. Acknowledgements and presence aren't included.", "muted", 13)
f.save()

# ---------------------------------------------------------------- figure 16
f = Fig("16-region-failover.svg", 1200, 640,
        "Region A saved through 1015 but region B has 1013; clients can supply the missing revisions or generation 4 starts after 1013")
BX, BW = 330, 104


def revs(y, items, label, sub):
    f.text(40, y + 22, label, "", 15, 600)
    f.text(40, y + 42, sub, "muted", 13)
    for i, (r, cls) in enumerate(items):
        x = BX + i * (BW + 6)
        if cls == "gap":
            f.el.append(f'<rect x="{x}" y="{y}" width="{BW}" height="44" rx="5" fill="none" stroke="#c8741f" stroke-width="1.5" stroke-dasharray="5 4"/>')
            f.text(x + BW / 2, y + 27, "missing", "hlt", 13, 600, "middle")
        else:
            f.rect(x, y, BW, 44, cls, 5)
            f.mono(x + BW / 2, y + 27, r, "", 14, 600, "middle")


f.rect(20, 20, 1160, 204, "panel", 12)
f.text(40, 48, "WHEN REGION A FAILS, GENERATION 3", "band")
revs(62, [("1012", "cell"), ("1013", "cell"), ("1014", "cell-hl"), ("1015", "cell-hl")], "region A", "unreachable")
revs(114, [("1012", "cell"), ("1013", "cell"), ("", "gap"), ("", "gap")], "region B", "its copy was behind")
revs(166, [("1012", "cell"), ("1013", "cell"), ("1014", "cell"), ("1015", "cell")], "Alice's and Bob's clients",
     "already show 1015")
lines(f, 800, 140, ["If B used 1014 again in generation 3,", "clients would skip the new edit",
                    "because they already have a 1014."], "hlt", 14, 22)

f.rect(20, 240, 1160, 184, "panel", 12)
f.text(40, 270, "OPTION 1: RECOVER 1014 AND 1015 FROM CLIENTS", "band")
revs(288, [("1012", "cell"), ("1013", "cell"), ("1014", "cell-ok"), ("1015", "cell-ok")], "region B", "generation 3")
x4 = BX + 4 * (BW + 6)
f.path(f"M{x4},276 V346", "ln-new", False)
f.rect(x4 + 10, 288, BW, 44, "cell-new", 5)
f.mono(x4 + 10 + BW / 2, 315, "1016", "newt", 14, 600, "middle")
f.text(x4 + 130, 315, "generation 4 starts after 1015", "newt", 14, 600)
f.text(40, 372, "B stays read-only for 30 seconds. It checks each record's MAC, then adds the records in order until the first gap.",
       "", 14)
f.text(40, 400, "Clients at 1015 or earlier can continue.", "okt", 14, 600)

f.rect(20, 440, 1160, 184, "panel", 12)
f.text(40, 470, "OPTION 2: NOBODY CAN PROVIDE 1014", "band")
revs(488, [("1012", "cell"), ("1013", "cell")], "region B", "generation 3")
x2 = BX + 2 * (BW + 6)
f.path(f"M{x2},476 V546", "ln-new", False)
f.rect(x2 + 10, 488, BW, 44, "cell-new", 5)
f.mono(x2 + 10 + BW / 2, 515, "1014", "newt", 14, 600, "middle")
f.text(x2 + 130, 515, "generation 4 starts after 1013", "newt", 14, 600)
f.text(40, 572, "Clients at 1013 or earlier can continue. A client that's ahead saves its copy before it loads B's content.",
       "", 14)
f.text(40, 600, "Someone reviews the differences and adds any they want as new edits.", "hlt", 14, 600)
f.save()

# ---------------------------------------------------------------- figure 17
f = Fig("17-crdt-sync.svg", 1200, 470,
        "The client and server exchange state vectors and send only the updates the other is missing")
for x, t in ((40, "ALICE'S CLIENT"), (830, "SERVER")):
    f.rect(x, 20, 330, 430, "panel", 12)
    f.text(x + 20, 50, t, "band")


def vec(x, y, a, b, hla=None, hlb=None, label="has"):
    f.text(x, y, label, "muted", 13)
    for i, (k, v, cls) in enumerate((("A7", a, hla), ("B3", b, hlb))):
        f.rect(x + i * 146, y + 10, 136, 44, cls or "cell", 5)
        f.mono(x + 68 + i * 146, y + 38, f"{k}: {v}", "", 15, 600, "middle")


vec(60, 84, 31, 11, "cell-new", "cell-hl", "has edits through")
vec(850, 84, 30, 12, "cell-hl", "cell-new", "has edits through")
f.text(205, 164, "missing B3's edit 12", "hlt", 13, 600, "middle")
f.text(995, 164, "missing A7's edit 31", "hlt", 13, 600, "middle")
f.step(392, 196, 1)
f.path("M410,196 H826", "ln-grey")
f.mono(618, 186, "state vector {A7: 31, B3: 11}", "", 14, 600, "middle")
f.path("M826,232 H376", "ln-grey")
f.mono(601, 222, "state vector {A7: 30, B3: 12}", "", 14, 600, "middle")
f.step(392, 282, 2)
f.path("M410,282 H826", "ln-new")
f.text(618, 272, "A7's update 31", "newt", 14, 600, "middle")
f.rect(860, 260, 270, 44, "cell-new", 6)
f.text(995, 287, "save it, then acknowledge", "", 14, 600, "middle")
f.step(808, 330, 3)
f.path("M790,330 H376", "ln-new")
f.text(583, 320, "B3's update 12", "newt", 14, 600, "middle")
vec(60, 372, 31, 12, "cell-ok", "cell-ok", "both end with")
vec(850, 372, 31, 12, "cell-ok", "cell-ok", "both end with")
lines(f, 600, 388, ["Updates can arrive in any order, or more than once.", "Both copies end up with the same text."], "okt",
      14, 24, anchor="middle")
f.save()
