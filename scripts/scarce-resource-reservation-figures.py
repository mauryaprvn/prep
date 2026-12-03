"""Figures for markdown/system-design/10-problems/07-scarce-resource-reservation.md.

Uses the classes and colours of scripts/feed-figures.py: grey for parts the
reader already knows, blue for the part a figure adds or the active path,
orange for a loss, a failure or a wait, green for a good outcome.

The running example: theatre show e7, seat 14C at $30.00. Cara holds it as h7,
then pays with booking-h7, checkout-h7 and capture-h7 (Fernpay payment p7). Dan
asks for 14C and 14D, and can take 14C as h8 after h7 ends. Maya holds two
standing tickets for stadium show e42 as h20. Eli is offered 14C as h30. Dan's
hold h9 on 14D is lost in a failover. Zoe, Yuri and Xan stay in a hotel, and
trip-5 needs flights f1 and f2 (holds h51 and h52) on two shards.

Usage: python3 scripts/scarce-resource-reservation-figures.py markdown/system-design/10-problems/assets/scarce-resource-reservation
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


def lines(f, x, y, rows, cls="", size=14, gap=20, anchor="start"):
    for i, s in enumerate(rows):
        f.text(x, y + i * gap, s, cls, size, anchor=anchor)


def cells(f, x, y, w, rows, cls="box", title=None, tcls="", gap=22, size=14):
    """A box with an optional bold title and centred lines of text."""
    h = 20 + (26 if title else 0) + gap * len(rows)
    f.rect(x, y, w, h, cls)
    ty = y + 28
    if title:
        f.text(x + w / 2, ty, title, tcls, 15, 600, "middle")
        ty += 26
    for s in rows:
        f.text(x + w / 2, ty, s, "", size, anchor="middle")
        ty += gap
    return h


# ---------------------------------------------------------------- figure 1
f = Fig("01-one-seat.svg", 1200, 440,
        "Reading a seat and then saving it lets two people get it; a conditional update lets only one")
f.rect(20, 20, 570, 400, "panel", 12)
f.rect(610, 20, 570, 400, "panel", 12)
f.text(40, 52, "READ, THEN SAVE", "band")
f.text(630, 52, "ONE CONDITIONAL UPDATE", "band")
for y, who, hold in ((76, "Cara", "h7"), (290, "Dan", "h8")):
    f.text(40, y + 38, who, "", 15, 600)
    f.rect(96, y, 150, 62, "cell")
    f.text(171, y + 27, "reads 14C", "", 14, 600, "middle")
    f.text(171, y + 48, "available", "okt", 14, 600, "middle")
    f.path(f"M248,{y + 31} H274", "ln-grey")
    f.rect(278, y, 150, 62, "cell-hl")
    f.text(353, y + 27, f"saves {hold}", "", 14, 600, "middle")
    f.text(353, y + 48, "doesn't check again", "muted", 13, anchor="middle")
    f.path(f"M430,{y + 31} H456", "ln-grey")
    f.rect(460, y, 114, 62, "cell-hl")
    f.text(517, y + 37, "told: yours", "hlt", 14, 600, "middle")
f.text(40, 222, "14C", "mono", 15, 600)
for x, w, s, cls in ((96, 222, "available", "cell-ok"), (322, 110, "held, h7", "cell-new"), (436, 138, "held, h8", "cell-hl")):
    f.rect(x, 192, w, 46, cls, 5)
    f.text(x + w / 2, 221, s, "", 14, 600, "middle")
f.path("M353,140 V188", "ln-hl")
f.path("M400,288 C400,264 460,262 478,242", "ln-hl")
f.text(305, 398, "Both people are told they have seat 14C.", "hlt", 15, 600, "middle")

f.text(630, 114, "Cara", "", 15, 600)
f.rect(690, 76, 170, 62, "cell-new")
f.text(775, 103, "locks 14C", "", 14, 600, "middle")
f.text(775, 124, "it's available", "muted", 13, anchor="middle")
f.path("M862,107 H892", "ln-new")
f.rect(896, 76, 130, 62, "cell-ok")
f.text(961, 103, "1 row changed", "", 14, 600, "middle")
f.text(961, 124, "commits", "muted", 13, anchor="middle")
f.path("M1028,107 H1052", "ln-ok")
f.rect(1056, 76, 108, 62, "cell-ok")
f.text(1110, 113, "has h7", "okt", 15, 600, "middle")
f.text(630, 222, "14C", "mono", 15, 600)
f.rect(690, 192, 270, 46, "cell-ok", 5)
f.text(825, 221, "available", "", 14, 600, "middle")
f.rect(964, 192, 200, 46, "cell-new", 5)
f.text(1064, 221, "held, h7", "", 14, 600, "middle")
f.path("M961,140 V188", "ln-ok")
f.text(630, 328, "Dan", "", 15, 600)
f.rect(690, 290, 270, 62, "cell-hl")
f.text(825, 327, "waits for the row lock", "", 14, 600, "middle")
f.rect(964, 290, 200, 62, "cell")
f.text(1064, 317, "checks the new row", "", 14, 600, "middle")
f.text(1064, 338, "0 rows changed: taken", "hlt", 13, 600, "middle")
f.path("M1064,240 V286", "ln-new")
f.text(895, 398, "Only Cara changes the row, so only Cara has seat 14C.", "okt", 15, 600, "middle")
f.save()

# ---------------------------------------------------------------- figure 2
f = Fig("02-architecture.svg", 1200, 590,
        "The CDN, queue, API, booking service and its shards, Fernpay, change events, the map server and scanners")
f.rect(20, 160, 140, 400, "box")
f.text(90, 350, "buyers", "", 16, 700, "middle")
f.text(90, 374, "browser or app", "muted", 13, anchor="middle")
f.node(240, 40, 210, 76, "map server", "one for each event")
f.node(240, 180, 210, 80, "CDN", "pages, queue status,", sub2="saved seat map")
f.node(240, 330, 210, 84, "queue service", "positions and passes,", sub2="in its own database")
f.node(240, 476, 210, 84, "API", "checks passes,", sub2="limits each event")
f.path("M162,220 H236", "ln-grey")
f.path("M162,372 H236", "ln-new")
f.text(198, 362, "join, pass", "muted", 12, anchor="middle")
f.path("M162,518 H236", "ln-new")
f.text(198, 508, "pass", "muted", 12, anchor="middle")
f.path("M345,118 V176", "ln-grey")
f.text(355, 152, "saved map", "muted", 12)
f.path("M345,328 V264", "ln-grey")
f.text(355, 300, "status file", "muted", 12)
f.path("M345,416 V472", "ln-dash")
f.text(355, 449, "public keys", "muted", 12)
f.path("M238,78 H90 V156", "ln-grey")
f.text(162, 68, "live map updates", "muted", 12, anchor="middle")

f.rect(550, 180, 330, 380, "box-new")
f.text(715, 212, "booking service", "", 17, 700, "middle")
f.text(715, 235, "the only one that changes these rows", "muted", 13, anchor="middle")
f.rect(576, 254, 278, 156, "cell-new", 6)
f.text(715, 282, "8 database shards", "", 15, 600, "middle")
f.text(715, 308, "seats, pools and holds", "", 14, anchor="middle")
f.text(715, 331, "bookings and payment steps", "", 14, anchor="middle")
f.text(715, 354, "tickets and the outbox", "", 14, anchor="middle")
f.text(715, 390, "each event is on one shard", "newt", 13, 600, "middle")
f.rect(576, 426, 278, 112, "cell", 6)
f.text(715, 454, "workers", "", 15, 600, "middle")
f.text(715, 480, "release expired holds", "muted", 13, anchor="middle")
f.text(715, 501, "send and check payment steps", "muted", 13, anchor="middle")
f.text(715, 522, "cancel bookings at their deadline", "muted", 13, anchor="middle")
f.path("M452,518 H546", "ln-new")
f.text(499, 508, "requests", "muted", 12, anchor="middle")

f.node(580, 40, 270, 76, "event stream (Kafka)", "seat changes and the outbox")
f.path("M715,178 V120", "ln-grey")
f.text(725, 154, "changes, in order for each seat", "muted", 12)
f.path("M578,78 H454", "ln-grey")
f.text(516, 68, "seat changes", "muted", 12, anchor="middle")
f.node(970, 40, 210, 76, "consumers", "emails, wallet passes,", sub2="search and reports")
f.path("M852,78 H966", "ln-grey")
f.text(909, 68, "events", "muted", 12, anchor="middle")
f.node(970, 254, 210, 120, "Fernpay", "reserves, collects", sub2="and refunds money")
f.path("M882,292 H966", "ln-new")
f.text(924, 282, "steps, keys", "newt", 12, 600, "middle")
f.path("M968,336 H886", "ln-grey")
f.text(926, 356, "results", "muted", 12, anchor="middle")
f.node(970, 450, 210, 84, "entry scanners", "check tickets")
f.path("M882,492 H966", "ln-grey")
f.text(924, 482, "ticket list", "muted", 12, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 3
f = Fig("03-storage-shapes.svg", 1200, 420,
        "Rows for specific seats, a pool of identical tickets, room nights, and bookings that start and end at any time")
PW = 280
for i, (band, sub) in enumerate((("A SPECIFIC SEAT", "one row for each seat"),
                                 ("ANY STANDING TICKET", "one row with a count"),
                                 ("A ROOM TYPE BY NIGHT", "one row for each night"),
                                 ("ANY START AND END TIME", "one row for each booking"))):
    x = 20 + i * 293
    f.rect(x, 20, PW, 380, "panel", 12)
    f.text(x + 18, 52, band, "band")
    f.text(x + 18, 76, sub, "muted", 14)
x = 38
for i, (seat, st, cls) in enumerate((("14B", "available", "cell-ok"), ("14C", "held by h7", "cell-new"),
                                     ("14D", "available", "cell-ok"))):
    f.rect(x, 104 + i * 64, 244, 52, cls, 6)
    f.mono(x + 16, 136 + i * 64, seat, "", 15, 600)
    f.text(x + 228, 136 + i * 64, st, "", 14, anchor="end")
f.text(x, 330, "Claim: change the row", "newt", 14, 600)
f.text(x, 352, "if it's available", "newt", 14, 600)
x = 331
f.rect(x, 104, 244, 116, "cell-new", 6)
f.mono(x + 16, 132, "standing", "", 15, 600)
f.text(x + 16, 164, "sell limit", "muted", 14)
f.mono(x + 228, 164, "6,000", "", 15, 600, "end")
f.text(x + 16, 198, "taken", "muted", 14)
f.mono(x + 228, 198, "5,998", "", 15, 600, "end")
f.text(x, 258, "Maya asks for 2:", "", 14)
f.mono(x, 284, "5,998 + 2 = 6,000", "okt", 15, 600)
f.text(x, 330, "Claim: add to taken,", "newt", 14, 600)
f.text(x, 352, "up to the sell limit", "newt", 14, 600)
x = 624
for k, (t, dx, anc) in enumerate((("night", 16, "start"), ("limit", 150, "end"), ("taken", 228, "end"))):
    f.text(x + dx, 118, t, "muted", 13, anchor=anc)
for i, night in enumerate(("Monday", "Tuesday")):
    y = 130 + i * 62
    f.rect(x, y, 244, 50, "cell-new", 6)
    f.text(x + 16, y + 31, night, "", 14, 600)
    f.mono(x + 150, y + 31, "2", "", 15, 600, "end")
    f.mono(x + 228, y + 31, "1 → 2", "", 15, 600, "end")
f.text(x, 284, "Zoe stays for both nights.", "", 14)
f.text(x, 330, "Claim: add 1 to every", "newt", 14, 600)
f.text(x, 352, "night, or change none", "newt", 14, 600)
x = 917
f.text(x, 118, "room r1", "mono muted", 13)
TX, HW = x + 4, 78
for k, t in enumerate(("10:00", "11:00", "12:00", "13:00")):
    f.text(TX + k * HW, 140, t, "muted", 12, anchor="start" if k == 0 else ("end" if k == 3 else "middle"))
    f.path(f"M{TX + k * HW},146 V262", "axis", False)
f.rect(TX, 152, HW, 32, "cell", 4)
f.text(TX + HW / 2, 173, "booked", "", 13, 600, "middle")
f.rect(TX + HW, 188, HW, 32, "cell-ok", 4)
f.text(TX + HW * 1.5, 209, "fits", "okt", 13, 600, "middle")
f.rect(TX + HW / 2, 224, HW, 32, "cell-hl", 4)
f.text(TX + HW, 245, "overlaps", "hlt", 13, 600, "middle")
f.text(x, 284, "11:00 can be an end and a start.", "", 14)
f.text(x, 330, "Claim: insert the booking", "newt", 14, 600)
f.text(x, 352, "if nothing overlaps it", "newt", 14, 600)
f.save()

# ---------------------------------------------------------------- figure 4
f = Fig("04-claim.svg", 1200, 470,
        "Cara claims 14C; Dan waits for 14C, sees it is held, and changes neither 14C nor 14D")
for y in (20, 128, 236, 344):
    f.rect(20, y, 1160, 100, "panel", 12)
f.text(40, 66, "Cara asks", "", 15, 600)
f.text(40, 88, "for 14C", "", 15, 600)
f.text(40, 184, "seat 14C", "", 15, 600)
f.text(40, 282, "Dan asks for", "", 15, 600)
f.text(40, 304, "14C and 14D", "", 15, 600)
f.text(40, 400, "seat 14D", "", 15, 600)


def st(x, y, w, a, b=None, cls="cell-new"):
    """A step in a lane: a bold line and an optional muted one."""
    f.rect(x, y, w, 68, cls, 6)
    if b is None:
        f.text(x + w / 2, y + 39, a, "", 14, 600, "middle")
    else:
        f.text(x + w / 2, y + 29, a, "", 14, 600, "middle")
        f.text(x + w / 2, y + 50, b, "muted", 13, anchor="middle")


st(180, 36, 140, "lock Cara's row", "check the limit")
st(330, 36, 110, "lock 14C")
st(450, 36, 170, "it's available", "save h7 and the result", "cell-ok")
st(630, 36, 100, "commit", None, "cell-ok")
st(180, 144, 550, "available", None, "cell-ok")
st(740, 144, 420, "held by h7", "until 12:10:30")
st(180, 252, 140, "lock Dan's row", "check the limit")
st(330, 252, 400, "waits for 14C", None, "cell-hl")
st(740, 252, 130, "lock 14C, 14D", "in that order")
st(880, 252, 170, "14C is held", "save the result: taken", "cell-hl")
st(1060, 252, 100, "commit", None, "cell-ok")
st(180, 360, 980, "available", "Dan doesn't change 14D, so someone else can claim it", "cell-ok")
f.path("M680,106 V140", "ln-ok")
f.path("M805,214 V248", "ln-new")
f.save()

# ---------------------------------------------------------------- figure 5
f = Fig("05-seat-states.svg", 1200, 430,
        "A seat goes from available to held, confirming and sold, and can return to available from each of them")
SX = {"available": 40, "held": 350, "confirming": 660, "sold": 970}
for name, cls, l1, l2 in (("available", "box-ok", "no hold", None),
                          ("held", "box-new", "h7, until", "12:10:30"),
                          ("confirming", "box-new", "h7, no hold deadline", "pay by confirm_by"),
                          ("sold", "box-ok", "booking-h7", None)):
    x = SX[name]
    f.rect(x, 160, 190, 104, cls)
    f.text(x + 95, 194, name, "", 16, 700, "middle")
    f.text(x + 95, 220, l1, "muted", 13, anchor="middle")
    if l2:
        f.text(x + 95, 240, l2, "muted", 13, anchor="middle")
for a, b, t1, t2 in (("available", "held", "claim", "save h7"),
                     ("held", "confirming", "start checkout", "save booking-h7"),
                     ("confirming", "sold", "approved", "before capture")):
    x0, x1 = SX[a] + 192, SX[b] - 4
    f.path(f"M{x0},212 H{x1}", "ln-new")
    f.text((x0 + x1) / 2, 178, t1, "newt", 13, 600, "middle")
    f.text((x0 + x1) / 2, 196, t2, "muted", 12, anchor="middle")
f.path("M395,158 C395,92 160,92 160,156", "ln-grey")
f.text(278, 68, "released, or its deadline has passed", "", 14, anchor="middle")
f.text(278, 88, "only if it's still h7", "muted", 13, anchor="middle")
f.path("M480,158 C480,96 530,96 526,156", "ln-hl")
f.text(546, 112, "after its deadline, Dan's claim", "", 14)
f.text(546, 132, "can replace h7 with h8", "", 14)
f.path("M755,266 C755,336 180,336 180,268", "ln-hl")
f.text(468, 344, "payment failed, or confirm_by passed", "", 14, anchor="middle")
f.text(468, 364, "the same transaction cancels the booking", "muted", 13, anchor="middle")
f.path("M1065,266 C1065,424 90,424 90,268", "ln-hl")
f.text(760, 400, "the same transaction cancels the booking and voids the ticket", "", 14, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 6
f = Fig("06-expiry-and-checkout.svg", 1200, 520,
        "Near 12:10:30, whichever transaction locks seat 14C first decides its next state")
X0, PX = 240, 25.0           # x of 12:10:24, pixels per second


def tx(sec):
    return X0 + (sec - 24) * PX


f.text(40, 40, "CARA HOLDS 14C AS H7. IT ENDS AT 12:10:30.", "band")
for s in (24, 27, 30, 33, 36, 39, 42, 45, 48, 51, 54):
    f.text(tx(s), 70, f":{s}", "muted" if s != 30 else "hlt", 13, 600 if s == 30 else None, "middle")
rows6 = (
    ("Checkout is first", 86,
     (("held by h7", 24, 28, "cell-new"), ("confirming for h7", 28, 60, "cell-ok")),
     (("Cara's checkout", "before the deadline: 1 row", 28, "ln-ok", "okt"),
      ("expiry worker", "not held: no change", 42, "ln-grey", "muted"))),
    ("The worker is first", 232,
     (("held by h7", 24, 31, "cell-new"), ("available", 31, 60, "cell")),
     (("expiry worker", "after the deadline: 1 row", 31, "ln-new", "newt"),
      ("Cara's checkout", "no h7: hold_expired", 44, "ln-hl", "hlt"))),
    ("Dan is first", 378,
     (("held by h7", 24, 32, "cell-new"), ("held by h8", 32, 60, "cell-ok")),
     (("Dan's claim", "after the deadline: h8", 32, "ln-new", "newt"),
      ("Cara's checkout", "no h7: hold_expired", 45, "ln-hl", "hlt"))),
)
for label, y, bars, evs in rows6:
    f.rect(20, y, 1160, 130, "panel", 12)
    f.text(40, y + 100, label, "", 15, 600)
    for s, a, b, cls in bars:
        f.rect(tx(a), y + 74, (b - a) * PX - 4, 42, cls, 5)
        f.text((tx(a) + tx(b)) / 2 - 2, y + 101, s, "", 14, 600, "middle")
    for who, what, at, ln, tc in evs:
        side = -10 if at < 30 else 10                # keep labels off the deadline line
        anc = "end" if at < 30 else "start"
        f.text(tx(at) + side, y + 28, who, "", 14, 600, anc)
        f.text(tx(at) + side, y + 48, what, tc, 13, anchor=anc)
        f.path(f"M{tx(at)},{y + 16} V{y + 70}", ln)
f.path(f"M{tx(30)},76 V508", "ln-dash", False)
f.save()

# ---------------------------------------------------------------- figure 7
f = Fig("07-checkout.svg", 1200, 470,
        "Three short transactions, with Fernpay called after the first two commits")
f.rect(20, 20, 1160, 212, "panel", 12)
f.rect(20, 262, 1160, 150, "panel", 12)
f.text(40, 50, "BOOKING DATABASE", "band")
f.text(40, 396, "FERNPAY", "band")
for x, n, title, ls in ((40, "1", "Start checkout", ("14C: held → confirming", "booking-h7: authorizing", "save checkout-h7")),
                        (430, "2", "Mark as sold", ("14C: confirming → sold", "booking-h7: capturing", "save capture-h7")),
                        (820, "3", "Finish", ("booking-h7: paid", "create the ticket", "add an outbox event"))):
    f.rect(x, 64, 250, 148, "box-new")
    f.step(x + 24, 90, n)
    f.text(x + 46, 95, title, "", 15, 600)
    for i, s in enumerate(ls):
        f.text(x + 20, 130 + i * 26, s, "", 14)
for x, t1, t2, t3 in ((275, "reserve $30.00", "key checkout-h7", "not collected yet"),
                      (665, "collect $30.00", "key capture-h7", "the seat is already sold")):
    f.rect(x, 282, 170, 92, "box")
    f.text(x + 85, 308, t1, "", 15, 600, "middle")
    f.mono(x + 85, 332, t2, "newt", 13, 600, "middle")
    f.text(x + 85, 356, t3, "muted", 13, anchor="middle")
for a, b, c, d, ans in ((200, 310, 410, 500, "approved"), (590, 700, 800, 890, "captured")):
    f.path(f"M{a},214 V248 H{b} V278", "ln-new")
    f.path(f"M{c},280 V248 H{d} V216", "ln-ok")
    f.text(d + 8, 252, ans, "okt", 13, 600)
f.text(196, 252, "commit, then call", "newt", 13, 600, "end")
f.path("M1072,138 H1092", "ln-grey")
f.rect(1094, 94, 76, 88, "cell-ok", 6)
for i, s in enumerate(("email", "and", "pass")):
    f.text(1132, 120 + i * 22, s, "", 13, anchor="middle")
f.text(600, 446, "Each commit is copied to another region before the next call or email. No transaction stays open during a call.",
       "muted", 14, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 8
f = Fig("08-late-payment.svg", 1200, 400,
        "booking-h7 is cancelled before p7 is approved, so the approval is cancelled and Dan keeps the seat")
T0, MP = 210, 40.0           # x of 12:10, pixels per minute


def mx(m):
    return T0 + (m - 10) * MP


for m in (10, 15, 20, 25, 27, 29, 31):
    f.text(mx(m), 44, f"12:{m}", "hlt" if m in (25, 31) else "muted", 13, 600 if m in (25, 31) else None, "middle")
for y, name in ((60, "seat 14C"), (160, "booking-h7"), (260, "payment p7")):
    f.rect(20, y, 1160, 88, "panel", 12)
    f.mono(40, y + 50, name, "", 15, 600)


def bar8(y, a, b, s, cls, sub=None):
    f.rect(mx(a), y + 16, (b - a) * MP - 4, 56, cls, 5)
    c = (mx(a) + mx(b)) / 2 - 2
    if sub:
        f.text(c, y + 40, s, "", 14, 600, "middle")
        f.text(c, y + 60, sub, "muted", 12, anchor="middle")
    else:
        f.text(c, y + 49, s, "", 14, 600, "middle")


bar8(60, 10, 25, "confirming for h7", "cell-new")
bar8(60, 25, 27, "available", "cell-ok")
bar8(60, 27, 29, "Dan", "cell-new", "h8")
bar8(60, 29, 34, "sold to Dan, booking-h8", "cell-ok")
bar8(160, 10, 25, "authorizing", "cell-new", "confirm_by is 12:25")
bar8(160, 25, 34, "cancelled", "cell", "it can't change back")
bar8(260, 10, 25, "no result yet", "cell-hl")
bar8(260, 25, 31, "still no result", "cell-hl", "cancel-h7 has been sent")
bar8(260, 31, 34, "approved", "cell-hl", "then cancelled")
f.path(f"M{mx(25)},52 V356", "ln-dash", False)
f.text(600, 384, "The approval doesn't change the seat. Dan keeps 14C, and Cara's money is never collected.", "okt", 15, 600,
       "middle")
f.save()

# ---------------------------------------------------------------- figure 9
f = Fig("09-pool-release.svg", 1200, 430,
        "Lowering the count without checking the hold returns its tickets twice; changing the hold first returns them once")
f.rect(20, 20, 570, 390, "panel", 12)
f.rect(610, 20, 570, 390, "panel", 12)
f.text(40, 52, "LOWER THE COUNT WITHOUT CHECKING THE HOLD", "band")
f.text(630, 52, "CHANGE THE HOLD FIRST", "band")
for ox, good in ((20, False), (610, True)):
    f.rect(ox + 20, 72, 530, 52, "cell", 6)
    f.mono(ox + 36, 104, "h20", "", 15, 600)
    f.text(ox + 90, 104, "2 standing tickets, held by Maya", "", 14)
    f.mono(ox + 534, 104, "taken 6,000", "", 15, 600, "end")
    for k, who in enumerate(("Maya's release", "expiry worker")):
        y = 146 + k * 106
        f.text(ox + 20, y + 40, who, "", 15, 600)
        if good:
            win = k == 0
            f.rect(ox + 154, y, 190, 78, "cell-ok" if win else "cell", 6)
            f.text(ox + 249, y + 32, "held → released", "", 14, 600, "middle")
            f.text(ox + 249, y + 56, "1 row changed" if win else "0 rows changed", "okt" if win else "muted", 13, 600,
                   "middle")
            f.path(f"M{ox + 346},{y + 39} H{ox + 372}", "ln-ok" if win else "ln-grey")
            f.rect(ox + 376, y, 174, 78, "cell-ok" if win else "cell", 6)
            f.text(ox + 463, y + 32, "subtract 2" if win else "don't subtract", "", 14, 600, "middle")
            f.text(ox + 463, y + 56, "in the same transaction" if win else "h20 isn't held anymore", "muted", 12.5,
                   anchor="middle")
        else:
            f.rect(ox + 154, y, 190, 78, "cell", 6)
            f.text(ox + 249, y + 32, "finds h20", "", 14, 600, "middle")
            f.text(ox + 249, y + 56, "sees 2 tickets", "muted", 13, anchor="middle")
            f.path(f"M{ox + 346},{y + 39} H{ox + 372}", "ln-hl")
            f.rect(ox + 376, y, 174, 78, "cell-hl", 6)
            f.text(ox + 463, y + 32, "subtract 2", "", 14, 600, "middle")
            f.text(ox + 463, y + 56, "taken 5,998" if k == 0 else "taken 5,996", "hlt", 13, 600, "middle")
f.text(305, 374, "taken is 5,996, but 5,998 tickets are in use.", "hlt", 15, 600, "middle")
f.text(305, 396, "Two extra tickets can be sold.", "muted", 14, anchor="middle")
f.text(895, 374, "taken is 5,998, and 5,998 tickets are in use.", "okt", 15, 600, "middle")
f.text(895, 396, "Sending either release again changes nothing.", "muted", 14, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 10
f = Fig("10-busy-pool.svg", 1200, 440,
        "Four ways to claim 100,000 pairs: one row locked for 20 or 4 ms, 16 buckets, or groups of 100 claims")
for i, (band, rate, total) in enumerate((("ONE ROW, 20 MS", "50 claims/s", "33 minutes"),
                                         ("UPDATED LAST, 4 MS", "250 claims/s", "6.7 minutes"),
                                         ("16 BUCKETS", "up to 4,000 claims/s", "100 seconds"),
                                         ("GROUPS OF 100", "up to 5,000 claims/s", "100 seconds"))):
    x = 20 + i * 293
    f.rect(x, 20, 280, 400, "panel", 12)
    f.text(x + 18, 52, band, "band")
    f.text(x + 140, 336, rate, "hlt" if i < 2 else "okt", 17, 700, "middle")
    f.text(x + 140, 364, f"100,000 pairs in {total}", "", 14, anchor="middle")
f.text(160, 392, "each commit waits for another region", "muted", 13, anchor="middle")
f.text(453, 392, "holds don't wait", "muted", 13, anchor="middle")
f.text(746, 392, "only 1,000 people are let in each second", "muted", 12.5, anchor="middle")
f.text(1039, 392, "only 1,000 people are let in each second", "muted", 12.5, anchor="middle")
for i, ms in ((0, "locked for 20 ms"), (1, "locked for 4 ms")):
    x = 20 + i * 293
    for k in range(4):
        f.rect(x + 22, 84 + k * 44, 84, 32, "cell" if k else "cell-new", 5)
        f.text(x + 64, 105 + k * 44, "claim", "", 13, 600, "middle")
    f.text(x + 64, 278, "waiting", "muted", 13, anchor="middle")
    f.path(f"M{x + 108},100 H{x + 142}", "ln-new")
    f.rect(x + 146, 72, 116, 150, "box-hl" if i == 0 else "box-new")
    f.mono(x + 204, 124, "sku-5", "", 15, 600, "middle")
    f.text(x + 204, 152, "one row", "", 13, anchor="middle")
    f.text(x + 204, 182, ms, "hlt" if i == 0 else "newt", 12.5, 600, "middle")
x = 606
for k in range(4):
    f.rect(x + 22, 84 + k * 44, 84, 32, "cell-new", 5)
    f.text(x + 64, 105 + k * 44, "claim", "", 13, 600, "middle")
for k, (tgt, lab) in enumerate(((1, "bucket 0"), (3, "bucket 1"), (0, "bucket 2"), (2, "bucket 15"))):
    f.rect(x + 162, 84 + k * 44, 100, 32, "cell-ok", 5)
    f.text(x + 212, 105 + k * 44, lab, "", 13, 600, "middle")
    f.path(f"M{x + 108},{100 + tgt * 44} L{x + 158},{100 + k * 44}", "ln-new")
f.text(x + 212, 278, "…and 12 more", "muted", 13, anchor="middle")
x = 899
f.rect(x + 18, 72, 104, 150, "cell", 8)
for k in range(3):
    f.rect(x + 30, 84 + k * 38, 80, 28, "cell-new", 5)
    f.text(x + 70, 103 + k * 38, "claim", "", 13, 600, "middle")
f.text(x + 70, 212, "up to 100", "muted", 13, anchor="middle")
f.path(f"M{x + 124},147 H{x + 148}", "ln-ok")
f.rect(x + 152, 72, 110, 150, "box-ok")
f.mono(x + 207, 124, "sku-5", "", 15, 600, "middle")
f.text(x + 207, 152, "one update", "", 13, anchor="middle")
f.text(x + 207, 182, "20 ms a group", "okt", 12.5, 600, "middle")
f.text(x + 140, 278, "each claim keeps its own result", "muted", 13, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 11
f = Fig("11-waiting-room.svg", 1200, 540,
        "People join without positions, the early group is shuffled at 10:00, and positions are called during the sale")
for x, w, band in ((20, 330, "9:30 TO 10:00: JOINING"), (366, 380, "10:00: SHUFFLING"), (762, 418, "DURING THE SALE")):
    f.rect(x, 20, w, 500, "panel", 12)
    f.text(x + 20, 52, band, "band")
f.text(40, 82, "One entry for each account, in any order", "muted", 14)
for i, (who, eid) in enumerate((("Dan", "entry 5d1f"), ("Cara", "entry c07e"), ("a bot account", "entry 91ab"),
                                ("…", "999,997 more"))):
    y = 100 + i * 62
    f.rect(40, y, 290, 50, "cell", 6)
    f.text(56, y + 31, who, "", 14, 600)
    f.mono(314, y + 31, eid, "muted", 13, anchor="end")
f.text(40, 384, "No positions yet", "newt", 15, 600)
lines(f, 40, 412, ["Joining early doesn't help.", "Accounts and presale codes", "are checked now."], "muted", 14, 22)

f.text(386, 82, "The entries are sorted using a secret seed.", "muted", 14)
for i, (pos, who, cls) in enumerate((("1", "entry 91ab", "cell"), ("18,211", "Cara, c07e", "cell-new"),
                                     ("402,877", "Dan, 5d1f", "cell"), ("1,000,000", "entry 2e60", "cell"))):
    y = 100 + i * 62
    f.rect(386, y, 340, 50, cls, 6)
    f.mono(402, y + 31, pos, "", 15, 600)
    f.mono(710, y + 31, who, "muted", 13, anchor="end")
f.text(386, 384, "The order is saved before any position is.", "newt", 14, 600)
f.text(386, 408, "If the job restarts, it uses the same order.", "muted", 14)
f.rect(386, 430, 340, 72, "cell-hl", 6)
f.mono(402, 460, "1,000,001 onwards", "", 15, 600)
f.text(402, 484, "late people, in the order they arrive", "muted", 13)

f.rect(782, 72, 378, 92, "box-new")
f.text(971, 100, "one status file on the CDN", "", 15, 600, "middle")
f.mono(971, 126, '"serving": 18400', "newt", 15, 600, "middle")
f.text(971, 150, "every phone checks it every 10 seconds", "muted", 13, anchor="middle")
f.text(782, 198, "Cara", "", 15, 600)
f.mono(782, 220, "18,211", "", 14)
f.path("M848,206 H872", "ln-ok")
f.rect(876, 182, 122, 50, "cell-ok", 6)
f.text(937, 212, "called", "", 14, 600, "middle")
f.path("M1000,207 H1022", "ln-ok")
f.rect(1026, 182, 134, 50, "cell-ok", 6)
f.text(1093, 203, "shopping pass", "", 14, 600, "middle")
f.text(1093, 222, "15 minutes", "muted", 12, anchor="middle")
f.path("M1093,234 V262", "ln-ok")
f.rect(876, 266, 284, 58, "box")
f.text(1018, 290, "the API checks the pass", "", 14, 600, "middle")
f.text(1018, 311, "and Cara can try to claim tickets", "muted", 13, anchor="middle")
f.text(782, 356, "Dan", "", 15, 600)
f.mono(782, 378, "402,877", "", 14)
f.path("M848,364 H872", "ln-grey")
f.rect(876, 340, 284, 50, "cell-hl", 6)
f.text(1018, 370, "not called yet: keeps waiting", "", 14, 600, "middle")
f.text(782, 430, "About 29 positions are called each second.", "", 14)
f.text(782, 454, "If 70% show up, about 20 people start shopping.", "muted", 14)
f.text(782, 490, "If the queue fails, nobody new gets in.", "hlt", 15, 600)
f.save()

# ---------------------------------------------------------------- figure 12
f = Fig("12-seat-map.svg", 1200, 430,
        "The map server sends numbered batches; a viewer that misses one reloads the saved map")
f.node(20, 52, 200, 84, "booking database", "seat 14C, version 8")
f.path("M222,94 H296", "ln-grey")
f.text(259, 84, "changes", "muted", 12, anchor="middle")
f.rect(300, 40, 300, 108, "box-new")
f.text(450, 68, "map server for the event", "", 15, 600, "middle")
f.text(450, 94, "keeps each seat's highest version", "muted", 13, anchor="middle")
f.text(450, 114, "ignores older changes", "muted", 13, anchor="middle")
f.text(450, 134, "sends one batch each second", "muted", 13, anchor="middle")
f.path("M602,94 H716", "ln-grey")
f.text(659, 84, "saved map", "muted", 12, anchor="middle")
f.node(720, 52, 260, 84, "saved map on the CDN", "13.5 KB, with its last batch number")
f.rect(20, 180, 1160, 108, "panel", 12)
f.rect(20, 302, 1160, 108, "panel", 12)
f.text(40, 240, "batches sent", "", 15, 600)
f.text(40, 362, "viewer", "", 15, 600)
f.path("M450,150 V176", "ln-new")
BX = {4811: 200, 4812: 400, 4813: 600, 4814: 960}
for n, x in BX.items():
    f.rect(x, 204, 150, 60, "cell-hl" if n == 4812 else "cell-new", 6)
    f.mono(x + 75, 240, str(n), "", 16, 600, "middle")
f.path("M275,266 V322", "ln-ok")
f.rect(200, 326, 150, 60, "cell-ok", 6)
f.text(275, 361, "applies 4811", "", 14, 600, "middle")
f.path("M475,266 V290", "ln-hl")
f.text(475, 318, "lost", "hlt", 14, 600, "middle")
f.path("M675,266 V322", "ln-hl")
f.rect(560, 326, 226, 60, "cell-hl", 6)
f.text(673, 350, "last batch was 4811,", "", 14, 600, "middle")
f.text(673, 372, "so it can't use 4813 yet", "", 14, 600, "middle")
f.path("M788,356 H812", "ln-new")
f.rect(816, 326, 130, 60, "cell-new", 6)
f.text(881, 350, "reloads", "", 14, 600, "middle")
f.text(881, 372, "the map at 4813", "", 13, anchor="middle")
f.path("M881,138 V322", "ln-new")
f.path("M1035,266 V322", "ln-ok")
f.rect(960, 326, 150, 60, "cell-ok", 6)
f.text(1035, 361, "applies 4814", "", 14, 600, "middle")
f.save()

# ---------------------------------------------------------------- figure 13
f = Fig("13-room-assignment.svg", 1200, 390,
        "With rooms chosen in advance, Zoe has no single room; choosing at check-in lets all three stays fit")
f.rect(20, 20, 570, 350, "panel", 12)
f.rect(610, 20, 570, 350, "panel", 12)
f.text(40, 52, "ROOMS ARE CHOSEN WHEN BOOKED", "band")
f.text(630, 52, "ROOMS ARE CHOSEN AT CHECK-IN", "band")
for ox in (20, 610):
    f.text(ox + 250, 86, "Monday", "", 14, 600, "middle")
    f.text(ox + 440, 86, "Tuesday", "", 14, 600, "middle")
    for k, room in enumerate(("room 201", "room 202")):
        f.text(ox + 24, 138 + k * 76, room, "", 15, 600)
    f.text(ox + 24, 292, "rooms left", "muted", 14)
for x, y, w, s, cls in ((160, 100, 180, "Yuri", "cell"), (350, 100, 180, "free", "cell-ok"),
                        (160, 176, 180, "free", "cell-ok"), (350, 176, 180, "Xan", "cell")):
    f.rect(20 + x, y, w, 62, cls, 6)
    f.text(20 + x + w / 2, y + 37, s, "okt" if s == "free" else "", 15, 600, "middle")
for x, y, w, s, cls in ((160, 100, 370, "Zoe", "cell-new"), (160, 176, 180, "Yuri", "cell"),
                        (350, 176, 180, "Xan", "cell")):
    f.rect(610 + x, y, w, 62, cls, 6)
    f.text(610 + x + w / 2, y + 37, s, "", 15, 600, "middle")
for c in (270, 460):
    f.text(c, 292, "1", "", 16, 700, "middle")
    f.text(590 + c, 292, "0", "", 16, 700, "middle")
f.text(305, 332, "Each night has one free room, but they're different.", "", 15, anchor="middle")
f.text(305, 356, "Zoe can't stay in one room for both nights.", "hlt", 15, 600, "middle")
f.text(895, 332, "Each night has two rooms and two guests.", "", 15, anchor="middle")
f.text(895, 356, "Everyone stays in one room.", "okt", 15, 600, "middle")
f.save()

# ---------------------------------------------------------------- figure 14
f = Fig("14-two-shards.svg", 1200, 632,
        "trip-5 confirms holds on two shards, gets payment approval, saves one decision and sends it to both")
f.rect(20, 20, 1160, 344, "panel", 12)
f.text(40, 50, "BOTH FLIGHTS SAY YES", "band")
for y, name in ((92, "flight f1's shard"), (192, "trip-5's home shard"), (292, "flight f2's shard")):
    f.text(40, y + 34, name, "", 15, 600)
for y, h in ((92, "h51"), (292, "h52")):
    f.rect(220, y, 130, 56, "cell", 6)
    f.text(285, y + 34, f"{h}: held", "", 14, 600, "middle")
    f.rect(430, y, 150, 56, "cell-new", 6)
    f.text(505, y + 24, f"{h}: confirming", "", 14, 600, "middle")
    f.text(505, y + 44, "saves yes", "muted", 12.5, anchor="middle")
    f.rect(990, y, 170, 56, "cell-ok", 6)
    f.text(1075, y + 34, f"{h}: sold", "", 14, 600, "middle")
    f.path(f"M352,{y + 28} H426", "ln-grey")
    f.path(f"M582,{y + 28} H986", "ln-dash")
    f.text(784, y + 18 if y < 200 else y + 48, "only the saved decision can change this", "muted", 13, anchor="middle")
for x, w, a, b, cls in ((220, 150, "save preparing", None, "cell-new"), (600, 160, "payment approved", "not collected", "cell-new"),
                        (790, 150, "save: sell", "and the capture", "box-ok")):
    f.rect(x, 192, w, 56, cls, 6)
    if b:
        f.text(x + w / 2, 216, a, "", 14, 600, "middle")
        f.text(x + w / 2, 236, b, "muted", 12.5, anchor="middle")
    else:
        f.text(x + w / 2, 226, a, "", 14, 600, "middle")
f.path("M372,212 C410,208 450,186 470,152", "ln-new")
f.path("M372,228 C410,232 450,254 470,288", "ln-new")
f.text(398, 182, "confirm?", "newt", 13, 600, "end")
f.path("M540,150 C552,188 566,208 596,212", "ln-ok")
f.path("M540,290 C552,252 566,232 596,228", "ln-ok")
f.text(576, 180, "yes", "okt", 13, 600)
f.text(576, 270, "yes", "okt", 13, 600)
f.path("M762,220 H786", "ln-new")
f.path("M942,212 C984,208 1010,186 1030,152", "ln-ok")
f.path("M942,228 C984,232 1010,254 1030,288", "ln-ok")
f.text(1040, 226, "sell, until both reply", "okt", 13, 600)

f.rect(20, 380, 1160, 232, "panel", 12)
f.text(40, 410, "A RELEASE ARRIVES BEFORE THE REQUEST TO CONFIRM", "band")
f.text(40, 484, "trip-5's home shard", "", 15, 600)
f.text(40, 570, "flight f2's shard", "", 15, 600)
for x, w, a, cls in ((220, 190, "asks h52 to confirm", "cell-hl"), (470, 230, "gives up: saves cancel", "cell")):
    f.rect(x, 454, w, 50, cls, 6)
    f.text(x + w / 2, 484, a, "", 14, 600, "middle")
for x, w, a, cls in ((220, 190, "h52: held", "cell"), (500, 170, "h52: released", "cell-ok"),
                     (790, 250, "h52 isn't held: saves no", "cell-ok")):
    f.rect(x, 540, w, 50, cls, 6)
    f.text(x + w / 2, 570, a, "", 14, 600, "middle")
f.path("M412,565 H496", "ln-grey")
f.path("M585,506 V536", "ln-new")
f.text(595, 526, "release", "newt", 13, 600)
f.path("M315,452 V432 H915 V536", "ln-hl")
f.text(926, 470, "the request to confirm is late", "hlt", 13, 600)
f.text(926, 492, "it can't make h52 confirming", "muted", 13)
f.text(1060, 570, "nothing is stuck", "okt", 14, 600)
f.save()

# ---------------------------------------------------------------- figure 15
f = Fig("15-cancellation.svg", 1200, 400,
        "Cara's ticket is cancelled and 14C is kept for the waitlist, then claimed for Eli as h30")
f.rect(20, 56, 330, 250, "box-new")
f.text(185, 88, "cancel booking-h7", "", 16, 700, "middle")
f.text(185, 110, "one transaction", "newt", 13, 600, "middle")
for i, (a, b) in enumerate((("Cara's ticket", "valid → void"), ("booking-h7", "paid → cancelled"),
                            ("refund-h7", "saved"), ("seat 14C", "for the waitlist only"))):
    y = 126 + i * 43
    f.rect(36, y, 298, 36, "cell-new", 5)
    f.text(48, y + 23, a, "", 14, 600)
    f.text(322, y + 23, b, "", 13.5, anchor="end")
f.text(185, 336, "copied to another region", "muted", 13, anchor="middle")
f.text(185, 356, "before anything else happens", "muted", 13, anchor="middle")
f.path("M352,120 H426", "ln-grey")
f.node(430, 84, 250, 72, "Fernpay", "sends the refund, key refund-h7")
f.path("M352,256 H426", "ln-new")
f.rect(430, 212, 250, 94, "box-new")
f.text(555, 240, "waitlist worker", "", 15, 600, "middle")
f.text(555, 264, "locks Eli, checks the limit,", "muted", 13, anchor="middle")
f.text(555, 284, "then claims 14C as h30", "muted", 13, anchor="middle")
f.path("M682,258 H746", "ln-new")
f.text(714, 248, "commit", "muted", 12, anchor="middle")
f.node(750, 222, 160, 72, "email to Eli", "30 minutes to pay")
f.path("M912,240 C940,216 950,176 976,148", "ln-ok")
f.path("M912,276 C940,296 950,312 976,322", "ln-hl")
f.rect(980, 96, 200, 76, "box-ok")
f.text(1080, 126, "Eli pays", "", 15, 600, "middle")
f.text(1080, 150, "the seat is sold again", "muted", 13, anchor="middle")
f.rect(980, 288, 200, 76, "box-hl")
f.text(1080, 318, "Eli doesn't pay", "", 15, 600, "middle")
f.text(1080, 342, "the next person is offered it", "muted", 12.5, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 16
f = Fig("16-failover.svg", 1200, 460,
        "The other region has the first three changes but not h9, so the sale survives a failover and h9 is lost")
f.text(40, 44, "CHANGES, IN ORDER", "band")
LOG = (("1", "h7 holds 14C", "doesn't wait", "cell"), ("2", "start booking-h7", "waits", "cell-new"),
       ("3", "14C is sold", "waits", "cell-new"), ("4", "h9 holds 14D", "doesn't wait", "cell-hl"))
for y, name, n in ((64, "old primary", 4), (170, "other region", 3)):
    f.rect(20, y, 1160, 92, "panel", 12)
    f.text(40, y + 52, name, "", 15, 600)
    for i, (num, what, wait, cls) in enumerate(LOG):
        x = 190 + i * 232
        if i < n:
            f.rect(x, y + 14, 218, 64, cls, 6)
            f.step(x + 24, y + 46, num)
            f.text(x + 46, y + 41, what, "", 14, 600)
            f.text(x + 46, y + 62, wait, "newt" if wait == "waits" else "muted", 13)
        else:
            f.text(x + 109, y + 51, "hasn't arrived", "hlt", 14, 600, "middle")
f.path("M1132,58 V262", "ln-hl", False)
f.text(1142, 46, "the primary fails", "hlt", 14, 600, "end")
f.rect(20, 290, 1160, 150, "panel", 12)
f.text(40, 322, "ON THE NEW PRIMARY", "band")
for x, w, a, b, cls in ((40, 350, "14C: sold to booking-h7", "its sale and payment step are still there", "box-ok"),
                        (425, 330, "14D: available", "h9 is gone, and someone else can hold it", "box"),
                        (790, 370, "Dan's checkout for h9: hold_expired", "no payment has been requested", "box-hl")):
    f.rect(x, 340, w, 80, cls)
    f.text(x + w / 2, 372, a, "", 15, 600, "middle")
    f.text(x + w / 2, 398, b, "muted", 13, anchor="middle")
f.path("M757,380 H786", "ln-grey")
f.save()
