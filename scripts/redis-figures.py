"""Figures for the Redis series in markdown/system-design/13-redis/.

Uses the classes and colours of scripts/lsm-trees-figures.py: grey for parts the
reader already knows, blue for the part a figure adds, orange for a cost or a
failure, green for a good outcome.

Usage: python3 scripts/redis-figures.py markdown/system-design/13-redis/assets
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
  .tag { fill: #e3ecfb; stroke: none; }
  .tick { fill: #8c959f; }
  .wedge { fill: #fdf3e7; stroke: #c8741f; stroke-width: 1.5; }
  .ln { stroke: #1f2933; stroke-width: 2; fill: none; }
  .ln-grey { stroke: #5b6573; stroke-width: 2; fill: none; }
  .ln-hl { stroke: #c8741f; stroke-width: 2.5; fill: none; }
  .ln-new { stroke: #3b6fd8; stroke-width: 2; fill: none; }
  .ln-dash { stroke: #5b6573; stroke-width: 1.5; fill: none; stroke-dasharray: 6 5; }
  .life { stroke: #c9ced6; stroke-width: 1.5; fill: none; stroke-dasharray: 4 5; }
  .axis { stroke: #c9ced6; stroke-width: 1.5; fill: none; }
  .head { fill: #1f2933; }
  .head-mute { fill: #5b6573; }
  .head-hl { fill: #c8741f; }
  .head-new { fill: #3b6fd8; }
  .dot { fill: #1f2933; }
  .dot-t { fill: #ffffff; font-size: 13px; font-weight: 700; }
"""

DEFS = """  <defs>
    <marker id="h" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto"><path class="head" d="M0,0 L10,5 L0,10 z"/></marker>
    <marker id="hm" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto"><path class="head-mute" d="M0,0 L10,5 L0,10 z"/></marker>
    <marker id="ho" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto"><path class="head-hl" d="M0,0 L10,5 L0,10 z"/></marker>
    <marker id="hb" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto"><path class="head-new" d="M0,0 L10,5 L0,10 z"/></marker>
  </defs>"""

HEADS = {"ln": "h", "ln-grey": "hm", "ln-dash": "hm", "ln-hl": "ho", "ln-new": "hb"}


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

    def mono(self, x, y, s, cls="", size=14, weight=None, anchor="start"):
        self.text(x, y, s, ("mono " + cls).strip(), size, weight, anchor)

    def path(self, d, cls="ln", arrow=True):
        m = f' marker-end="url(#{HEADS[cls]})"' if arrow and cls in HEADS else ""
        self.el.append(f'<path class="{cls}" d="{d}"{m}/>')

    def raw(self, s):
        self.el.append(s)

    def poly(self, points, cls):
        self.el.append(f'<polygon class="{cls}" points="{points}"/>')

    def step(self, cx, cy, n):
        self.el.append(f'<circle class="dot" cx="{cx}" cy="{cy}" r="11"/>')
        self.text(cx, cy + 4.5, str(n), "dot-t", 13, anchor="middle")

    def save(self):
        os.makedirs(self.out, exist_ok=True)
        body = "\n".join(self.el)
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" '
               f'height="{self.h}" role="img" aria-label="{html.escape(self.label)}" xml:space="preserve">\n'
               f"<style>{STYLE}</style>\n{DEFS}\n"
               f'<rect width="{self.w}" height="{self.h}" fill="#ffffff"/>\n{body}\n</svg>\n')
        with open(os.path.join(self.out, self.name), "w", encoding="utf-8") as f:
            f.write(svg)
        print(os.path.join(self.out, self.name))


N1 = "keys-values-and-commands"
N2 = "command-execution"

# ------------------------------------------------------------ note 1, figure 2
f = Fig(N1, "02-request-reply.svg", 1200, 350,
        "SET profile:42 Asha sent as a RESP array of length-prefixed strings, and the +OK reply")
f.rect(30, 40, 170, 270, "box-ink", 10)
f.text(115, 160, "app server", "", 16, 600, "middle")
f.text(115, 184, "client library", "muted", 14, anchor="middle")
f.rect(1000, 40, 170, 270, "box-ink", 10)
f.text(1085, 160, "Redis", "", 16, 600, "middle")
f.text(1085, 184, "port 6379", "muted", 14, anchor="middle")

f.text(225, 72, "request", "band", 13)
f.text(300, 72, "SET profile:42 Asha", "mono muted", 13)
parts = [("*3\\r\\n", "3 strings"), ("$3\\r\\n", "3 bytes"), ("SET\\r\\n", "command"),
         ("$10\\r\\n", "10 bytes"), ("profile:42\\r\\n", "key"), ("$4\\r\\n", "4 bytes"),
         ("Asha\\r\\n", "value")]
x = 225
for s, lab in parts:
    w = len(s) * 8.6 + 18
    cls = "cell-new" if lab in ("command", "key", "value") else "cell"
    f.rect(x, 86, w, 38, cls, 5)
    f.mono(x + w / 2, 110, s, "", 14, anchor="middle")
    f.text(x + w / 2, 146, lab, "muted", 13, anchor="middle")
    x += w + 8
f.path("M204,172 H994", "ln")

f.text(225, 222, "reply", "band", 13)
w = len("+OK\\r\\n") * 8.6 + 18
f.rect(540, 236, w, 38, "cell-new", 5)
f.mono(540 + w / 2, 260, "+OK\\r\\n", "", 14, anchor="middle")
f.text(540 + w + 14, 260, "+ means simple string: OK", "muted", 13)
f.path("M996,294 H206", "ln")
f.text(600, 336, "Each $n gives the length of the next string, so the server reads exactly n bytes.",
       "muted", 14, anchor="middle")
f.save()

# ------------------------------------------------------------ note 1, figure 3
f = Fig(N1, "03-keyspace-types.svg", 1200, 600,
        "Six keys of the quiz game with their types and values: strings, a hash, a list, a set, and a sorted set")
f.text(30, 36, "KEY", "band")
f.text(310, 36, "TYPE", "band")
f.text(440, 36, "VALUE", "band")
f.path("M30,48 H1170", "axis", False)
rows = [("profile:42", "string"), ("rl:player:42:1005", "string"), ("session:9f2c", "hash"),
        ("jobs:scoring", "list"), ("answered:901:q7", "set"), ("lb:daily:2026-11-27", "sorted set")]
y0, rh = 62, 88
for i, (k, t) in enumerate(rows):
    y = y0 + i * rh
    f.mono(30, y + 38, k, "", 15, 600)
    f.rect(310, y + 18, 104, 30, "tag", 15)
    f.text(362, y + 38, t, "newt", 14, 600, "middle")
    f.path(f"M{418},{y + 33} H{434}", "ln-grey")


def cells(f, x, y, items, h=38, pad=18, gap=8, cls="cell", size=14):
    out = []
    for s in items:
        w = len(s) * 8.6 + pad
        f.rect(x, y, w, h, cls, 5)
        f.mono(x + w / 2, y + h / 2 + 5, s, "", size, anchor="middle")
        out.append((x, w))
        x += w + gap
    return out


y = y0
cells(f, 440, y + 14, ['{"name":"Asha","level":7,"region":"eu"}'])
f.text(880, y + 38, "one opaque string, TTL 600 s", "muted", 14)
y += rh
cells(f, 440, y + 14, ["11"])
f.text(500, y + 38, "digits that INCR parses as an integer, TTL 60 s", "muted", 14)
y += rh
x = 440
for fld, val in (("player_id", "42"), ("name", "Asha"), ("region", "eu"), ("match", "901")):
    wf = len(fld) * 8.6 + 16
    wv = len(val) * 8.6 + 16
    f.rect(x, y + 14, wf, 38, "cell", 5)
    f.mono(x + wf / 2, y + 38, fld, "muted", 14, anchor="middle")
    f.rect(x + wf, y + 14, wv, 38, "cell-new", 5)
    f.mono(x + wf + wv / 2, y + 38, val, "", 14, anchor="middle")
    x += wf + wv + 12
f.text(x + 6, y + 38, "field and value pairs", "muted", 14)
y += rh
f.text(440, y + 38, "LPUSH", "mono muted", 13)
f.path(f"M492,{y + 33} H516", "ln-grey")
pos = cells(f, 522, y + 14, ["match:903", "match:902", "match:901"])
end = pos[-1][0] + pos[-1][1]
f.path(f"M{end + 6},{y + 33} H{end + 30}", "ln-grey")
f.text(end + 36, y + 38, "RPOP", "mono muted", 13)
f.text(end + 90, y + 38, "newest left, oldest right", "muted", 14)
y += rh
pos = cells(f, 440, y + 14, ["player:42", "player:7", "player:19"], cls="cell")
end = pos[-1][0] + pos[-1][1]
f.text(end + 16, y + 38, "unique members, no order", "muted", 14)
y += rh
pos = cells(f, 440, y + 14, ["player:7  9800", "player:42  9130", "player:19  8700"])
end = pos[-1][0] + pos[-1][1]
f.text(end + 16, y + 38, "unique members, ordered by score", "muted", 14)
f.save()

# ------------------------------------------------------------ note 1, shared helpers
CW = 8.6  # width of one 14px monospace character, with a little slack


def kv(f, x, y, key, val=None, new=False, h=38, note=None):
    """A key cell followed by its value cell. Returns the right edge."""
    wk = len(key) * CW + 18
    f.rect(x, y, wk, h, "cell", 5)
    f.mono(x + wk / 2, y + h / 2 + 5, key, "", 14, 600, "middle")
    x += wk + 6
    if val is None:
        f.text(x + 6, y + h / 2 + 5, "missing", "muted", 14)
        return x + 70
    wv = len(val) * CW + 18
    f.rect(x, y, wv, h, "cell-new" if new else "cell", 5)
    f.mono(x + wv / 2, y + h / 2 + 5, val, "", 14, anchor="middle")
    x += wv
    if note:
        f.text(x + 10, y + h / 2 + 5, note, "muted", 13)
        x += 10 + len(note) * 7
    return x


def step_arrow(f, x1, x2, y, cmd, reply, cls="ln", rcls="muted"):
    """A left-to-right arrow with the command above it and the reply below it."""
    f.path(f"M{x1},{y} H{x2}", cls)
    f.mono((x1 + x2) / 2, y - 10, cmd, "", 13, 600, "middle")
    f.text((x1 + x2) / 2, y + 22, reply, rcls, 13, anchor="middle")


# ------------------------------------------------------------ note 1, figure 4
f = Fig(N1, "04-string-commands.svg", 1200, 470,
        "SET writes a value with a TTL, INCR turns a missing counter into 1 and then 2, "
        "and SET NX writes only the first time")
f.text(30, 36, "SET AND GET", "band")
y = 64
e = kv(f, 30, y, "profile:42")
step_arrow(f, e + 14, e + 264, y + 19, "SET profile:42 <json> EX 600", "reply: OK")
sb = e + 274
e = kv(f, sb, y, "profile:42", "<json>", True, note="TTL 600 s")
f.text(e + 40, y + 14, "GET profile:42", "mono", 13, 600)
f.text(e + 40, y + 32, "reply: <json>", "muted", 13)
f.text(e + 40, y + 58, "GET profile:99", "mono", 13, 600)
f.text(e + 40, y + 76, "reply: nil (missing key)", "muted", 13)
f.path(f"M{e + 6},{y + 19} H{e + 30}", "ln-grey")

f.text(30, 186, "INCR", "band")
y = 214
e = kv(f, 30, y, "rl:player:42:1005")
step_arrow(f, e + 14, e + 234, y + 19, "INCR rl:player:42:1005", "reply: 1 (missing = 0)")
e = kv(f, e + 244, y, "rl:player:42:1005", "1", True)
step_arrow(f, e + 14, e + 114, y + 19, "INCR", "reply: 2")
kv(f, e + 124, y, "rl:player:42:1005", "2", True)

f.text(30, 336, "SET ... NX", "band")
y = 364
e = kv(f, 30, y, "seen:req:7f3a")
step_arrow(f, e + 14, e + 284, y + 19, "SET seen:req:7f3a 1 NX EX 300", "reply: OK, written", "ln", "okt")
e = kv(f, e + 294, y, "seen:req:7f3a", "1", True, note="TTL 300 s")
step_arrow(f, e + 14, e + 214, y + 19, "same command again", "reply: nil, no write", "ln-hl", "hlt")
kv(f, e + 224, y, "seen:req:7f3a", "1")
f.text(600, 452, "Each arrow is one command. The cell after it shows the key once the command has run.",
       "muted", 14, anchor="middle")
f.save()

# ------------------------------------------------------------ note 1, figure 5
f = Fig(N1, "05-ttl-timeline.svg", 1200, 430,
        "Two timelines for profile:42: the TTL counts down to deletion, or a plain SET removes the TTL")
X0, PX = 270, 1.25  # x of t = 0 s, pixels per second


def tx(t):
    return X0 + t * PX


f.path(f"M{tx(0)},380 H{tx(700)}", "axis", False)
for t in (0, 300, 600):
    f.path(f"M{tx(t)},374 V386", "axis", False)
    f.text(tx(t), 404, f"{t} s", "muted", 13, anchor="middle")
f.text(tx(700), 404, "time", "muted", 13, anchor="end")


def event(f, t, y, cmd, reply, cls="", up=True):
    f.el.append(f'<circle class="dot" cx="{tx(t)}" cy="{y}" r="6"/>')
    if up:
        f.mono(tx(t), y - 34, cmd, cls, 13, 600, "middle")
        f.text(tx(t), y - 16, reply, "muted", 13, anchor="middle")
    else:
        f.mono(tx(t), y + 28, cmd, cls, 13, 600, "middle")
        f.text(tx(t), y + 46, reply, "muted", 13, anchor="middle")


f.text(30, 64, "DEADLINE", "band")
f.text(30, 84, "REACHED", "band")
y = 120
f.rect(tx(0), y - 9, 600 * PX, 18, "cell-new", 4)
f.path(f"M{tx(600)},{y} H{tx(700)}", "ln-dash", False)
event(f, 0, y, "SET profile:42 <json> EX 600", "deadline = now + 600 s")
event(f, 300, y, "TTL profile:42", "reply: 300")
event(f, 600, y, "deleted", "")
event(f, 660, y, "TTL profile:42", "reply: -2  (key missing)", up=False)
f.text(tx(300), y + 36, "counts down whether or not anyone reads the key", "newt", 13, anchor="middle")

f.text(30, 234, "PLAIN SET", "band")
f.text(30, 254, "DROPS IT", "band")
y = 290
f.rect(tx(0), y - 9, 300 * PX, 18, "cell-new", 4)
f.rect(tx(300), y - 9, 400 * PX, 18, "box-hl", 4)
event(f, 0, y, "SET profile:42 <json> EX 600", "deadline = now + 600 s")
event(f, 300, y, "SET profile:42 <json>", "no EX, no KEEPTTL", "hlt")
event(f, 520, y, "TTL profile:42", "reply: -1  (no TTL, never expires)", up=False)
f.save()

# ------------------------------------------------------------ note 1, figure 6
f = Fig(N1, "06-hash-commands.svg", 1200, 470,
        "The session hash: HSET and HINCRBY change one field, HMGET and HGET read named fields, "
        "HGETALL reads every field, and EXPIRE sets one TTL for the whole key")
BX, BW = 450, 300
f.rect(BX - 14, 88, BW + 28, 270, "box-hl", 10)
f.rect(BX, 102, BW, 40, "box-ink", 6)
f.mono(BX + 14, 128, "session:9f2c", "", 15, 600)
f.text(BX + BW - 12, 127, "TTL 86400 s", "muted", 13, anchor="end")
rows = [("player_id", "42", False), ("name", "Asha", False), ("match", "902", True), ("answers", "8", True)]
ry = {}
for i, (fld, val, new) in enumerate(rows):
    yy = 152 + i * 48
    ry[fld] = yy + 19
    f.rect(BX, yy, 150, 38, "cell", 5)
    f.mono(BX + 75, yy + 24, fld, "muted", 14, anchor="middle")
    f.rect(BX + 156, yy, BW - 156, 38, "cell-new" if new else "cell", 5)
    f.mono(BX + 156 + (BW - 156) / 2, yy + 24, val, "", 14, anchor="middle")

f.text(30, 60, "WRITES", "band")
f.mono(30, 50 + 50, "EXPIRE session:9f2c 86400", "", 13, 600)
f.text(30, 118, "one TTL for the whole hash", "muted", 13)
f.path(f"M260,{96} H{BX - 6}", "ln")
f.mono(30, ry["match"] - 4, "HSET session:9f2c match 902", "", 13, 600)
f.text(30, ry["match"] + 14, "reply: 0 (field existed, value replaced)", "muted", 13)
f.path(f"M{340},{ry['match'] - 8} H{BX - 6}", "ln")
f.mono(30, ry["answers"] + 6, "HINCRBY session:9f2c answers 1", "", 13, 600)
f.text(30, ry["answers"] + 24, "reply: 8 (the new value)", "muted", 13)
f.path(f"M{340},{ry['answers'] + 2} H{BX - 6}", "ln")

RX = BX + BW + 30
f.text(RX + 40, 60, "READS", "band")
f.path(f"M{BX + BW + 6},{ry['player_id']} H{RX + 30}", "ln-grey")
f.path(f"M{BX + BW + 6},{ry['match']} H{RX + 10} V{ry['player_id'] + 4} H{RX + 30}", "ln-grey", False)
f.mono(RX + 40, ry["player_id"] - 4, "HMGET session:9f2c player_id match", "", 13, 600)
f.text(RX + 40, ry["player_id"] + 14, 'reply: ["42", "902"]', "muted", 13)
f.path(f"M{BX + BW + 6},{ry['name']} H{RX + 30}", "ln-grey")
f.mono(RX + 40, ry["name"] + 6, "HGET session:9f2c name", "", 13, 600)
f.text(RX + 40, ry["name"] + 24, 'reply: "Asha"', "muted", 13)
f.mono(BX + BW / 2, 386, "HGETALL session:9f2c", "hlt", 13, 600, "middle")
f.text(BX + BW / 2, 404, "every field and value: work grows with the hash (orange box)",
       "muted", 13, anchor="middle")
f.text(600, 448, "Blue cells are the fields the writes on the left changed.", "muted", 14, anchor="middle")
f.save()

# ------------------------------------------------------------ note 1, figure 7
f = Fig(N1, "07-list-commands.svg", 1200, 480,
        "The scoring queue as a list with indexes from both ends, LPUSH adding at the left, BRPOP "
        "taking from the right, and LTRIM keeping indexes 0 to 19")
f.text(30, 36, "QUEUE: jobs:scoring", "band")
items = ["match:903", "match:902", "match:901"]
LX, IW = 400, 120
for i, it in enumerate(items):
    x = LX + i * (IW + 8)
    f.rect(x, 110, IW, 40, "cell-new" if i == 0 else "cell", 5)
    f.mono(x + IW / 2, 135, it, "", 14, anchor="middle")
    f.mono(x + IW / 2, 98, str(i), "newt", 13, 600, "middle")
    f.mono(x + IW / 2, 172, str(i - 3), "muted", 13, 600, "middle")
LE = LX + 3 * IW + 16
f.text(LX - 14, 98, "index", "newt", 13, anchor="end")
f.text(LX - 14, 172, "from the right", "muted", 13, anchor="end")
f.path(f"M{LX - 130},130 H{LX - 8}", "ln")
f.mono(30, 126, "LPUSH jobs:scoring match:903", "", 13, 600)
f.text(30, 144, "reply: 3 (the new length)", "muted", 13)
f.path(f"M{LE + 8},130 H{LE + 90}", "ln")
f.mono(LE + 100, 126, "BRPOP jobs:scoring 5", "", 13, 600)
f.text(LE + 100, 144, 'reply: ["jobs:scoring", "match:901"]', "muted", 13)
f.text(LE + 100, 162, "an empty list makes it wait up to 5 s", "muted", 13)
f.path(f"M{LX},196 V206 H{LE - 8} V196", "ln-hl", False)
f.mono((LX + LE - 8) / 2, 228, "LRANGE jobs:scoring 0 -1", "hlt", 13, 600, "middle")
f.text((LX + LE - 8) / 2, 246, "every element, from index 0 to the last", "muted", 13, anchor="middle")
f.text(30, 210, "left end: LPUSH, LPOP", "muted", 13)
f.text(1170, 210, "right end: RPUSH, RPOP, BRPOP", "muted", 13, anchor="end")

f.text(30, 300, "LAST 20: recent:player:42", "band")
labels = ["0", "1", "2", "...", "19", "20", "21"]
x = 330
for i, s in enumerate(labels):
    w = 64
    dropped = i >= 5
    f.rect(x, 330, w, 40, "box-hl" if dropped else ("cell" if s == "..." else "cell-new"), 5)
    f.mono(x + w / 2, 355, s, "hlt" if dropped else "", 14, anchor="middle")
    x += w + 8
kept_end = 330 + 5 * 72 - 8
f.path(f"M330,382 V392 H{kept_end} V382", "ln-new", False)
f.text((330 + kept_end) / 2, 412, "kept", "newt", 13, anchor="middle")
f.text(kept_end + 80, 412, "removed", "hlt", 13, anchor="middle")
f.mono(30, 346, "LTRIM recent:player:42 0 19", "", 13, 600)
f.text(30, 364, "reply: OK", "muted", 13)
f.text(600, 456, "LRANGE and LTRIM take a start and a stop index, both included; -1 is the last element.",
       "muted", 14, anchor="middle")
f.save()

# ------------------------------------------------------------ note 1, figure 8
f = Fig(N1, "08-set-commands.svg", 1200, 400,
        "The answered set: SADD returns 0 for a repeat and 1 for a new member, SISMEMBER and SCARD "
        "read it, and SMEMBERS returns every member")
SX, SY, SW, SH = 450, 70, 300, 210
f.rect(SX, SY, SW, SH, "panel", 14)
f.mono(SX + 16, SY + 26, "answered:901:q7", "muted", 14, 600)
spots = {"player:42": (SX + 30, SY + 50, False), "player:7": (SX + 160, SY + 90, False),
         "player:19": (SX + 160, SY + 150, False), "player:5": (SX + 30, SY + 150, True)}
cen = {}
for m, (x, yy, new) in spots.items():
    w = len(m) * CW + 18
    f.rect(x, yy, w, 36, "cell-new" if new else "cell", 18)
    f.mono(x + w / 2, yy + 23, m, "", 14, anchor="middle")
    cen[m] = (x, x + w, yy + 18)
f.text(SX + SW / 2, SY + SH + 22, "members are unique and have no order", "muted", 13, anchor="middle")

f.text(30, 60, "WRITES", "band")
f.mono(30, 108, "SADD answered:901:q7 player:42", "", 13, 600)
f.text(30, 126, "reply: 0 (already a member)", "muted", 13)
f.path(f"M300,{cen['player:42'][2]} H{cen['player:42'][0] - 6}", "ln")
f.mono(30, cen["player:5"][2] - 4, "SADD answered:901:q7 player:5", "", 13, 600)
f.text(30, cen["player:5"][2] + 14, "reply: 1 (added)", "okt", 13)
f.path(f"M300,{cen['player:5'][2]} H{cen['player:5'][0] - 6}", "ln")

RX = SX + SW + 40
f.text(RX, 60, "READS", "band")
f.path(f"M{cen['player:7'][1] + 6},{cen['player:7'][2]} H{RX - 6}", "ln-grey")
f.mono(RX, cen["player:7"][2] - 4, "SISMEMBER answered:901:q7 player:7", "", 13, 600)
f.text(RX, cen["player:7"][2] + 14, "reply: 1 (0 if absent)", "muted", 13)
f.mono(RX, 220, "SCARD answered:901:q7", "", 13, 600)
f.text(RX, 238, "reply: 4 (member count)", "muted", 13)
f.mono(600, 340, "SMEMBERS answered:901:q7", "hlt", 13, 600, "middle")
f.text(600, 358, "every member: work grows with the set; walk a big set with SSCAN", "muted", 13, anchor="middle")
f.save()

# ------------------------------------------------------------ note 1, figure 9
f = Fig(N1, "09-sorted-set-commands.svg", 1200, 470,
        "The daily leaderboard before and after ZINCRBY, with ZREVRANK counted from the top, ZRANK "
        "from the bottom, and ZRANGE 0 1 REV selecting the top two")


def ladder(f, x, y, rows, hl=None):
    f.text(x + 10, y - 12, "member", "band")
    f.text(x + 236, y - 12, "score", "band", anchor="end")
    for i, (m, s) in enumerate(rows):
        yy = y + i * 48
        cls = "cell-new" if m == hl else "cell"
        f.rect(x, yy, 150, 38, cls, 5)
        f.mono(x + 12, yy + 24, m, "", 14)
        f.rect(x + 156, yy, 90, 38, cls, 5)
        f.mono(x + 236, yy + 24, s, "", 14, anchor="end")


L1, L2, LY = 40, 600, 120
f.text(L1, 60, "BEFORE", "band")
ladder(f, L1, LY, [("player:7", "9800"), ("player:42", "9130"), ("player:19", "8700")])
f.text(L2, 60, "AFTER", "band")
ladder(f, L2, LY, [("player:42", "10030"), ("player:7", "9800"), ("player:19", "8700")], "player:42")
f.path(f"M310,{LY + 67} H{L2 - 96}", "ln-new")
f.mono((310 + L2 - 96) / 2, LY + 30, "ZINCRBY lb:daily:2026-11-27", "", 13, 600, "middle")
f.mono((310 + L2 - 96) / 2, LY + 50, "900 player:42", "", 13, 600, "middle")
f.text((310 + L2 - 96) / 2, LY + 92, 'reply: "10030"', "muted", 13, anchor="middle")
f.text((310 + L2 - 96) / 2, LY + 110, "player:42 moves to the top", "newt", 13, anchor="middle")
f.mono(L2 - 16, LY - 12, "ZREVRANK", "newt", 12, 600, "end")
f.mono(L2 + 262, LY - 12, "ZRANK", "muted", 12, 600)
for i in range(3):
    f.mono(L2 - 40, LY + i * 48 + 24, str(i), "newt", 15, 600, "middle")
    f.mono(L2 + 280, LY + i * 48 + 24, str(2 - i), "muted", 15, 600, "middle")
BXr = L2 + 330
f.path(f"M{BXr},{LY} H{BXr + 10} V{LY + 86} H{BXr}", "ln-new", False)
f.mono(BXr + 22, LY + 34, "ZRANGE lb:daily:2026-11-27", "", 13, 600)
f.mono(BXr + 22, LY + 54, "0 1 REV WITHSCORES", "", 13, 600)
f.text(BXr + 22, LY + 74, "top two, highest first", "muted", 13)

y = 330
f.text(L2, y, "READS ON THE AFTER STATE", "band")
reads = [("ZREVRANK lb:daily:2026-11-27 player:42", "0"),
         ("ZRANK lb:daily:2026-11-27 player:42", "2"),
         ("ZSCORE lb:daily:2026-11-27 player:19", '"8700"')]
for i, (c, r) in enumerate(reads):
    f.mono(L2, y + 30 + i * 26, c, "", 13, 600)
    f.text(L2 + 330, y + 30 + i * 26, "reply: " + r, "muted", 13)
f.mono(L1, y + 30, "ZADD lb:daily:2026-11-27 9130 player:42", "", 13, 600)
f.text(L1, y + 48, "score before member; creates the key", "muted", 13)
f.text(L1, y + 82, "Ties sort by member bytes, so equal scores", "muted", 13)
f.text(L1, y + 100, "order player:19 before player:42.", "muted", 13)
f.save()

# ------------------------------------------------------------ note 1, figure 10
f = Fig(N1, "10-command-grid.svg", 1200, 760,
        "Redis core commands in a grid: one row per operation, one column per type, with the type "
        "prefix in blue and irregular names in orange")
PREFIX = {"hash": "H", "list": "L", "set": "S", "sorted set": "Z"}
types = ["string", "hash", "list", "set", "sorted set"]
OPX, CX0, CWD, RH, Y0 = 24, 200, 196, 56, 84
for j, t in enumerate(types):
    x = CX0 + j * CWD
    f.text(x + 10, 46, t.upper(), "band")
    if t in PREFIX:
        f.mono(x + 10, 68, f"prefix {PREFIX[t]}", "newt", 13, 600)
    else:
        f.text(x + 10, 68, "no prefix", "muted", 13)
f.text(OPX, 46, "OPERATION", "band")
f.path(f"M{OPX},{Y0 - 6} H1176", "axis", False)

N = ("—", "", "none")
grid = [
    ("write", "", [("SET k v", "", ""), ("HSET k f v", "", ""), ("LPUSH k e", "RPUSH: right end", ""),
                   ("SADD k m", "", ""), ("ZADD k s m", "score first", "irr")]),
    ("read one", "", [("GET k", "", ""), ("HGET k f", "", ""), ("LINDEX k i", "walks the list", "irr"),
                      ("—", "no order", "none"), ("ZSCORE k m", "", "")]),
    ("read several", "", [("MGET k k", "", ""), ("HMGET k f f", "", ""), ("LRANGE k 0 9", "", ""), N,
                          ("ZRANGE k 0 9 REV", "top 10", "")]),
    ("read all", "work grows with size", [N, ("HGETALL k", "", ""), ("LRANGE k 0 -1", "", ""),
                                          ("SMEMBERS k", "", ""), ("ZRANGE k 0 -1", "", "")]),
    ("count", "", [("STRLEN k", "bytes", ""), ("HLEN k", "", ""), ("LLEN k", "", ""),
                   ("SCARD k", "CARD, not LEN", "irr"), ("ZCARD k", "CARD, not LEN", "irr")]),
    ("increment", "", [("INCRBY k n", "INCR k: by 1", ""), ("HINCRBY k f n", "field, then n", "irr"), N, N,
                       ("ZINCRBY k n m", "n, then member", "irr")]),
    ("remove", "", [("DEL k", "any key", "gen"), ("HDEL k f", "", ""), ("LPOP k", "RPOP; BRPOP k t waits", ""),
                    ("SREM k m", "", ""), ("ZREM k m", "", "")]),
    ("test", "", [("EXISTS k", "any key", "gen"), ("HEXISTS k f", "", ""), N,
                  ("SISMEMBER k m", "IS + MEMBER", "irr"), ("ZSCORE k m", "nil = absent", "")]),
    ("rank", "", [N, N, N, N, ("ZREVRANK k m", "0 = highest score", "")]),
    ("iterate", "", [("SCAN 0", "any key", "gen"), ("HSCAN k 0", "", ""), ("—", "no LSCAN", "none"),
                     ("SSCAN k 0", "", ""), ("ZSCAN k 0", "", "")]),
]
for i, (op, opnote, cells_) in enumerate(grid):
    y = Y0 + i * RH
    if op == "read all":
        f.rect(OPX - 8, y + 2, 1176 - OPX + 16, RH - 4, "box-hl", 6)
    f.text(OPX, y + 26, op, "", 15, 600)
    if opnote:
        f.text(OPX, y + 45, opnote, "hlt", 12.5)
    for j, (cmd, note, kind) in enumerate(cells_):
        x = CX0 + j * CWD + 10
        t = types[j]
        if kind == "none":
            f.mono(x, y + 26, cmd, "tick", 15)
        elif kind == "gen":
            f.mono(x, y + 26, cmd, "muted", 15, 600)
        else:
            p = PREFIX.get(t, "")
            if p and cmd.startswith(p):
                f.raw(f'<text class="mono" font-size="15" font-weight="600" x="{x}" y="{y + 26}">'
                      f'<tspan class="newt">{p}</tspan>{html.escape(cmd[1:])}</text>')
            else:
                f.mono(x, y + 26, cmd, "", 15, 600)
        if note:
            f.text(x, y + 45, note, "hlt" if kind == "irr" else "muted", 12.5)
    f.path(f"M{OPX},{y + RH} H1176", "axis", False)

y = Y0 + len(grid) * RH + 30
f.text(OPX, y, "ANY KEY", "band")
f.mono(CX0 + 10, y, "DEL k   EXISTS k   TYPE k   EXPIRE k s   TTL k   PERSIST k   SCAN 0 MATCH p COUNT n",
       "", 14, 600)
f.text(OPX, y + 40, "k key   v value   f field   e element   m member   s score   n amount   i index   t timeout",
       "muted", 13)
f.text(OPX, y + 62, "Blue letter: type prefix.  Orange note: a name or argument order that breaks the pattern.  "
       "Orange row: reads every element.", "muted", 13)
f.save()

# ------------------------------------------------------------ note 2, figure 1
f = Fig(N2, "01-event-loop.svg", 1200, 480,
        "Three connections' query buffers feed the main thread, which reads, parses, runs, and replies one command at a time; BRPOP on an empty list parks the worker's connection")
f.text(30, 40, "QUERY BUFFERS", "band")
f.text(440, 40, "MAIN THREAD", "band")
f.text(870, 40, "OUTPUT BUFFERS", "band")
rows = [("server 7", "INCR rl:player:42:1005", r":9\r\n"),
        ("server 31", "HGET session:9f2c name", r"$4\r\nAsha\r\n"),
        ("worker 3", "BRPOP jobs:scoring 5", None)]
for i, (who, cmd, reply) in enumerate(rows):
    y = 80 + i * 90
    f.text(30, y, who, "", 14, 600)
    f.rect(30, y + 10, 300, 38, "cell", 4)
    f.mono(44, y + 34, cmd, "", 13)
    f.path(f"M332,{y + 29} H432", "ln")
    f.text(870, y, who, "", 14, 600)
    if reply:
        f.rect(870, y + 10, 300, 38, "cell-new", 4)
        f.mono(884, y + 34, reply, "", 13)
        f.path(f"M762,{y + 29} H862", "ln-new")
    else:
        f.raw(f'<rect x="870" y="{y + 10}" width="300" height="38" rx="4" fill="#ffffff" stroke="#5b6573" stroke-width="1.5" stroke-dasharray="5 4"/>')
        f.mono(884, y + 34, "later: [jobs:scoring, match:903]", "muted", 13)
f.rect(440, 70, 320, 260, "box-new", 10)
for i, s in enumerate(("read the socket into its buffer", "parse one RESP command",
                       "run it against the keyspace", "append the reply")):
    f.step(472, 112 + i * 48, i + 1)
    f.text(494, 117 + i * 48, s, "", 14)
f.text(600, 312, "then the next command, from any connection", "muted", 13, anchor="middle")
f.rect(440, 380, 320, 74, "box", 8)
f.text(460, 408, "waiting on jobs:scoring", "", 14, 600)
f.mono(460, 434, "worker 3, until a push or 5 s", "muted", 13)
f.path("M180,308 V417 H434", "ln-dash")
f.text(192, 372, "list is empty: park the connection", "muted", 13)
f.path("M762,417 H1020 V314", "ln-grey")
f.text(790, 406, "an LPUSH to jobs:scoring hands", "muted", 13)
f.text(790, 440, "its job to the longest waiter", "muted", 13)
f.save()

# ------------------------------------------------------------ note 2, figure 2
f = Fig(N2, "02-sequences.svg", 1200, 660,
        "Four timelines of the main thread: separate commands let two purchases both pass; MULTI/EXEC runs queued commands together; WATCH makes the second EXEC return nil; a Lua script runs the check and the writes as one block")
QD = '<rect x="{x}" y="{y}" width="{w}" height="38" rx="5" fill="#ffffff" stroke="#5b6573" stroke-width="1.5" stroke-dasharray="5 4"/>'


def sw(s):
    return max(64, len(s) * 7.9 + 22)


def seq_lane(f, y, title, result, rcls, items):
    f.text(30, y - 52, title, "", 16, 600)
    f.text(1170, y - 52, result, rcls, 14, 600, "end")
    f.path(f"M130,{y} H1170", "axis", False)
    f.text(30, y + 5, "main thread", "muted", 12)
    x = 140
    for it in items:
        if it[0] == "unit":
            _, who, subs = it
            ws = [sw(s) for s, r in subs]
            w = sum(ws)
            f.rect(x, y - 19, w, 38, "box-new", 5)
            f.text(x + w / 2, y - 27, who, "newt", 12, 600, "middle")
            sx = x
            for (s, r), wi in zip(subs, ws):
                if sx > x:
                    f.path(f"M{sx},{y - 19} V{y + 19}", "axis", False)
                f.mono(sx + wi / 2, y + 5, s, "", 13, anchor="middle")
                f.mono(sx + wi / 2, y + 38, r, "muted", 13, anchor="middle")
                sx += wi
        else:
            kind, who, s, r = it
            w = sw(s)
            rc = "muted"
            if kind == "queued":
                f.raw(QD.format(x=x, y=y - 19, w=w))
            elif kind == "bad":
                f.rect(x, y - 19, w, 38, "box-hl", 5)
                rc = "hlt"
            else:
                f.rect(x, y - 19, w, 38, "box-ink" if kind == "a" else "cell", 5)
            f.mono(x + w / 2, y + 5, s, "", 13, anchor="middle")
            f.text(x + w / 2, y - 27, who, "muted", 12, anchor="middle")
            f.mono(x + w / 2, y + 38, r, rc, 13, anchor="middle")
        x += w + 12


seq_lane(f, 100, "Separate commands", "both purchases pass: coins end at -40", "hlt", [
    ("a", "phone", "GET", "60"), ("b", "tablet", "GET", "60"),
    ("a", "phone", "DECRBY 50", "10"), ("bad", "tablet", "DECRBY 50", "-40")])
seq_lane(f, 255, "MULTI / EXEC (rate limiter)", "INCR and EXPIRE run together", "okt", [
    ("a", "server 7", "MULTI", "OK"), ("queued", "server 7", "INCR", "QUEUED"),
    ("b", "server 31", "HGET", '"Asha"'), ("queued", "server 7", "EXPIRE 60 NX", "QUEUED"),
    ("unit", "server 7: EXEC", [("INCR", "3"), ("EXPIRE 60 NX", "0")])])
seq_lane(f, 410, "WATCH, then MULTI / EXEC", "one purchase; the tablet retries and sees 10", "okt", [
    ("a", "phone", "WATCH", "OK"), ("a", "phone", "GET", "60"),
    ("b", "tablet", "WATCH", "OK"), ("b", "tablet", "GET", "60"),
    ("unit", "phone: EXEC", [("DECRBY 50", "10"), ("SADD", "1")]),
    ("b", "tablet", "EXEC", "nil"), ("b", "tablet", "WATCH", "OK"), ("b", "tablet", "GET", "10")])
seq_lane(f, 565, "Lua script", "one purchase, one round trip each, no retry", "okt", [
    ("unit", "phone: EVAL", [("GET", "60"), ("DECRBY 50", "10"), ("SADD", "1")]),
    ("unit", "tablet: EVAL", [("GET", "10"), ("return 0", "0")])])
f.text(30, 640, "Solid boxes run when they arrive; dashed boxes are queued and run inside EXEC; a blue box runs as one unit. MULTI and the queued commands are not drawn in the third lane.", "muted", 13)
f.save()

# ------------------------------------------------------------ note 2, figure 3
f = Fig(N2, "03-slow-command.svg", 1200, 380,
        "KEYS holds the main thread for about 400 ms while about 32,000 commands queue and time out")
X0, PX = 150, 2.0  # x of time 0, pixels per ms
f.text(30, 92, "main thread", "", 15, 600)
f.text(30, 192, "commands", "", 15, 600)
f.text(30, 212, "waiting", "", 15, 600)
for ms in range(0, 501, 100):
    x = X0 + ms * PX
    f.path(f"M{x},270 V278", "axis", False)
    f.text(x, 296, f"{ms} ms", "muted", 13, anchor="middle")
f.path(f"M{X0},270 H{X0 + 500 * PX}", "axis", False)
for ms in list(range(0, 60, 3)) + list(range(460, 500, 2)):
    f.rect(X0 + ms * PX, 66, 2, 40, "tick", 0)
f.rect(X0 + 60 * PX, 66, 400 * PX, 40, "box-hl", 4)
f.mono(X0 + 260 * PX, 92, "KEYS rl:player:42:*   about 400 ms", "hlt", 14, 600, "middle")
f.poly(f"{X0 + 60 * PX},250 {X0 + 460 * PX},150 {X0 + 460 * PX},250", "wedge")
f.poly(f"{X0 + 460 * PX},150 {X0 + 490 * PX},250 {X0 + 460 * PX},250", "wedge")
f.text(X0 + 330 * PX, 238, "about 32,000 queued", "hlt", 14, 600, "middle")
f.path(f"M{X0 + 110 * PX},120 V262", "ln-dash", False)
f.text(X0 + 114 * PX, 136, "50 ms in: queued requests start to time out", "muted", 13)
f.text(600, 340, "Small commands before and after take microseconds each. During KEYS, none of them run.",
       "", 15, anchor="middle")
f.save()

# ------------------------------------------------------------ note 2, figure 4
f = Fig(N2, "04-pipelining.svg", 1200, 450,
        "Three ZINCRBY commands sent one per round trip compared with a pipeline that sends them in one write")


def lanes(f, ytop, title, sub):
    f.text(30, ytop, title, "", 16, 600)
    f.text(30, ytop + 22, sub, "muted", 14)
    a, b = ytop + 56, ytop + 126
    f.text(30, a + 5, "worker", "", 14, 600)
    f.text(30, b + 5, "Redis", "", 14, 600)
    f.path(f"M120,{a} H1170", "axis", False)
    f.path(f"M120,{b} H1170", "axis", False)
    return a, b


a, b = lanes(f, 30, "One command per round trip", "each ZINCRBY waits for the previous reply")
x = 140
for i in range(3):
    f.path(f"M{x},{a} L{x + 80},{b - 4}", "ln")
    f.rect(x + 82, b - 8, 14, 16, "cell-new", 2)
    f.path(f"M{x + 98},{b} L{x + 178},{a + 4}", "ln-grey")
    f.mono(x - 6, a - 10, "ZINCRBY", "", 12)
    x += 200
f.text(x + 10, a + 40, "… 100 round trips × 0.2 ms ≈ 20 ms", "hlt", 15, 600)

a, b = lanes(f, 250, "Pipeline", "the worker writes all commands, then reads all replies")
for i in range(3):
    f.path(f"M{140 + i * 14},{a} L{220 + i * 14},{b - 4}", "ln")
f.rect(250, b - 8, 50, 16, "cell-new", 2)
for i in range(3):
    f.path(f"M{302 + i * 14},{b} L{382 + i * 14},{a + 4}", "ln-grey")
f.mono(140, a - 10, "100 × ZINCRBY in one write", "", 12)
f.mono(330, b + 26, "100 replies", "muted", 12)
f.text(470, a + 40, "1 round trip + 0.5 ms in Redis ≈ 0.7 ms", "okt", 15, 600)
f.save()

# ------------------------------------------------------------ note 2, figure 5
f = Fig(N2, "05-threads.svg", 1200, 440,
        "Threads in one Redis process: I/O threads, the main thread, bio threads, and a forked child that writes snapshots")
f.rect(40, 20, 260, 50, "box", 8)
f.text(170, 51, "client connections", "", 15, 600, "middle")
f.rect(20, 100, 860, 320, "panel", 12)
f.text(40, 126, "REDIS-SERVER PROCESS", "band")
f.path("M170,70 V146", "ln-grey")
f.rect(40, 150, 260, 170, "box", 10)
f.text(60, 180, "I/O threads", "", 16, 600)
f.mono(60, 204, "io-threads N", "muted", 13)
for i, s in enumerate(("read sockets", "parse RESP", "write replies")):
    f.text(60, 236 + i * 26, s, "", 14)
f.rect(340, 140, 280, 190, "box-new", 10)
f.text(360, 172, "Main thread", "", 16, 600)
for i, s in enumerate(("runs every command,", "one at a time", "owns the keyspace in RAM")):
    f.text(360, 204 + i * 26, s, "", 14)
f.path("M300,210 H334", "ln")
f.text(304, 200, "", "muted", 12)
f.path("M340,270 H306", "ln-grey")
f.text(318, 196, "args", "muted", 12, anchor="middle")
f.text(318, 292, "replies", "muted", 12, anchor="middle")
f.rect(660, 150, 200, 170, "box", 10)
f.text(680, 180, "bio threads", "", 16, 600)
for i, s in enumerate(("close files", "fsync the AOF", "free large values")):
    f.text(680, 214 + i * 26, s, "", 14)
f.path("M620,235 H654", "ln-grey")
f.text(640, 226, "jobs", "muted", 12, anchor="middle")
f.rect(920, 150, 250, 130, "box", 10)
f.text(940, 180, "Forked child process", "", 16, 600)
for i, s in enumerate(("RDB snapshot", "AOF rewrite", "replica full sync")):
    f.text(940, 210 + i * 24, s, "", 14)
f.path("M480,330 V390 H900 V215 H914", "ln-grey")
f.mono(690, 382, "fork()", "muted", 13, anchor="middle")
f.rect(940, 330, 210, 50, "box", 8)
f.mono(1045, 361, "dump.rdb", "", 14, anchor="middle")
f.path("M1045,280 V324", "ln-grey")
f.save()

N3 = "how-a-key-is-stored-in-memory"


def cellrow(f, x, y, items, h=34, size=13):
    """items: (text, width, cls). Returns right edge."""
    for s, w, cls in items:
        f.rect(x, y, w, h, cls, 3)
        f.mono(x + w / 2, y + h / 2 + 5, s, "", size, anchor="middle")
        x += w
    return x


# ------------------------------------------------------------ note 3, figure 1
f = Fig(N3, "01-one-key.svg", 1200, 470,
        "rl:player:42:1005 as a bucket slot, a dict entry, a key SDS, a robj, and an expires entry that points to the same key")
f.text(40, 44, "MAIN TABLE", "band")
for i in range(6):
    f.rect(40, 60 + i * 30, 80, 30, "cell-new" if i == 3 else "cell", 0)
    f.mono(80, 80 + i * 30, f"slot {i}", "muted", 12, anchor="middle")
f.text(40, 258, "8 B per slot", "muted", 13)
f.path("M120,165 H214", "ln")
f.text(220, 112, "dict entry   24 B → 32 B", "", 14, 600)
for i, s in enumerate(("key", "value", "next")):
    f.rect(220, 122 + i * 32, 200, 32, "box", 0)
    f.mono(240, 143 + i * 32, s, "", 13)
f.text(560, 50, "key SDS   1 + 17 + 1 B → 32 B", "", 14, 600)
cellrow(f, 560, 62, [("17", 50, "cell"), ("rl:player:42:1005", 190, "cell-new"), ("\\0", 40, "cell")])
f.text(560, 92 + 26, "length header, key bytes, trailing zero byte", "muted", 13)
f.path("M420,138 H480 V79 H554", "ln")
f.text(560, 160, "robj   16 B", "", 14, 600)
cellrow(f, 560, 172, [("string", 80, "cell"), ("int", 56, "cell"), ("LRU/LFU", 84, "cell"),
                      ("refcount", 90, "cell"), ("ptr = 11", 96, "cell-new")])
f.text(560, 230, "type, encoding, 24 access bits, references, value", "muted", 13)
f.path("M420,170 H480 V189 H554", "ln")
f.mono(220, 246, "next → null: no other key in slot 3", "muted", 13)

f.text(40, 310, "EXPIRES TABLE", "band")
for i in range(4):
    f.rect(40, 326 + i * 30, 80, 30, "cell-new" if i == 1 else "cell", 0)
    f.mono(80, 346 + i * 30, f"slot {i}", "muted", 12, anchor="middle")
f.path("M120,371 H214", "ln")
f.text(220, 318, "expires entry   24 B → 32 B", "", 14, 600)
for i, s in enumerate(("key", "deadline 1764238560000 ms", "next")):
    f.rect(220, 328 + i * 32, 260, 32, "box", 0)
    f.mono(240, 349 + i * 32, s, "", 13)
f.path("M480,344 H1000 V79 H846", "ln-new")
f.text(990, 300, "same key string,", "newt", 13, anchor="end")
f.text(990, 318, "not a copy", "newt", 13, anchor="end")
f.text(560, 400, "The deadline sits in the entry's value field, so a TTL needs no extra allocation.", "muted", 13)
f.save()

# ------------------------------------------------------------ note 3, figure 2
f = Fig(N3, "03-incremental-rehash.svg", 1200, 520,
        "Incremental rehash: an old array of 4 slots with slots 0 and 1 already moved, and a new array of 8 slots")
f.text(60, 44, "OLD ARRAY · 4 SLOTS", "band")
f.text(640, 44, "NEW ARRAY · 8 SLOTS", "band")
old = [[], [], ["profile:42", "rl:player:42:1005"], ["session:9f2c"]]
for i, chain in enumerate(old):
    y = 64 + i * 56
    moved = i < 2
    f.rect(60, y, 80, 40, "cell" if not moved else "box", 0)
    f.mono(100, y + 25, f"slot {i}", "muted", 12, anchor="middle")
    if moved:
        f.text(156, y + 25, "moved", "muted", 13)
    x = 160
    for k in chain:
        f.path(f"M{x - 18},{y + 20} H{x - 4}", "ln-grey")
        w = len(k) * 8.2 + 20
        f.rect(x, y + 3, w, 34, "box", 6)
        f.mono(x + w / 2, y + 25, k, "", 13, anchor="middle")
        x += w + 26
f.text(462, 201, "← rehash index = 2", "hlt", 13, 600)
new = {1: ["lb:daily:2026-11-27"], 4: ["jobs:scoring"], 6: ["session:1a7e"], 7: ["seen:req:7f3a"]}
for i in range(8):
    y = 64 + i * 46
    f.rect(640, y, 80, 36, "cell", 0)
    f.mono(680, y + 23, f"slot {i}", "muted", 12, anchor="middle")
    for k in new.get(i, []):
        w = len(k) * 8.2 + 20
        cls = "box-new" if k.startswith("seen") else "box"
        f.path(f"M722,{y + 18} H738", "ln-grey")
        f.rect(742, y + 1, w, 34, cls, 6)
        f.mono(742 + w / 2, y + 23, k, "newt" if cls == "box-new" else "", 13, anchor="middle")
        if cls == "box-new":
            f.text(742 + w + 14, y + 23, "a new key always goes here", "newt", 13)
f.text(60, 320, "Slots 0 and 1 are empty: their entries now live in the new array.", "", 14)
f.text(60, 350, "Next step: move the chain in slot 2, then slot 3, then free the old array.", "", 14)
f.step(70, 440, 1)
f.text(90, 445, "GET checks the old array first, then the new one.", "", 14)
f.step(70, 476, 2)
f.text(90, 481, "Each command that touches the table moves one slot; a timer moves more for up to 1 ms.", "", 14)
f.save()

# ------------------------------------------------------------ note 3, figure 3
f = Fig(N3, "04-listpack.svg", 1200, 330,
        "The session hash as one 42-byte listpack: header, three field and value pairs, and an end byte")
x, y = 40, 90
groups = [
    ("header", [("total 42", 76, "cell"), ("count 6", 70, "cell")], "6 B"),
    ("field", [("enc", 34, "cell"), ("player_id", 88, "cell-new"), ("bl", 28, "cell")], "11 B"),
    ("value", [("42", 40, "cell-new"), ("bl", 28, "cell")], "2 B"),
    ("field", [("enc", 34, "cell"), ("name", 52, "cell-new"), ("bl", 28, "cell")], "6 B"),
    ("value", [("enc", 34, "cell"), ("Asha", 52, "cell-new"), ("bl", 28, "cell")], "6 B"),
    ("field", [("enc", 34, "cell"), ("match", 60, "cell-new"), ("bl", 28, "cell")], "7 B"),
    ("value", [("902", 50, "cell-new"), ("bl", 28, "cell")], "3 B"),
    ("end", [("FF", 40, "cell")], "1 B"),
]
for label, items, size in groups:
    x0 = x
    x = cellrow(f, x, y, items, 38)
    f.text((x0 + x) / 2, y - 14, label, "muted", 13, anchor="middle")
    f.text((x0 + x) / 2, y + 62, size, "", 13, 600, anchor="middle")
    x += 8
f.text(40, 196, "enc: type and length of the element    bl: the element's own length, for walking backwards", "muted", 13)
f.text(40, 220, "42 and 902 are stored as integers: the encoding byte holds 42 directly, and 902 takes 2 bytes.", "muted", 13)
f.rect(40, 248, 520, 50, "box-ok", 8)
f.text(60, 279, "listpack: 42 B in one allocation → 48 B", "okt", 15, 600)
f.rect(600, 248, 560, 50, "box-hl", 8)
f.text(620, 279, "same hash as a hash table: ~250 B in 11 allocations", "hlt", 15, 600)
f.save()

# ------------------------------------------------------------ note 3, figure 4
f = Fig(N3, "06-skiplist.svg", 1200, 540,
        "A six-member sorted set as a skiplist with spans on each link; the search for player:42 adds spans 2 and 1")
nodes = [("header", None, 3), ("player:19", 8700, 1), ("player:5", 8950, 2), ("player:42", 9130, 1),
         ("player:11", 9420, 3), ("player:7", 9800, 1), ("player:23", 10200, 2)]
xs = [40, 190, 330, 470, 610, 750, 890]
NW = 104
LY = {0: 400, 1: 330, 2: 260}
for (m, s, lv), x in zip(nodes, xs):
    for l in range(lv):
        cls = "cell"
        f.rect(x, LY[l] - 16, NW, 32, cls, 3)
        f.mono(x + 14, LY[l] + 5, f"L{l}", "muted", 12)
    if s is None:
        f.text(x + NW / 2, 450, "header", "", 14, 600, "middle")
    else:
        f.rect(x, 430, NW, 52, "box-new" if m == "player:42" else "box", 6)
        f.mono(x + NW / 2, 452, m, "", 13, 600, "middle")
        f.mono(x + NW / 2, 472, str(s), "muted", 13, anchor="middle")
f.text(1060, LY[1] + 5, "null", "muted", 13)
f.text(1060, LY[0] + 5, "null", "muted", 13)
f.text(1060, LY[2] + 5, "null", "muted", 13)


def link(f, a, b, l, span, cls="ln-grey"):
    x1 = xs[a] + NW
    x2 = xs[b] if b is not None else 1052
    y = LY[l]
    f.path(f"M{x1 - 30},{y} H{x2 - 4}", cls)
    if span:
        f.mono((x1 + x2) / 2 - 10, y - 8, str(span), "hlt" if cls == "ln-hl" else "muted", 13, 600, "middle")


link(f, 0, 4, 2, 4)
link(f, 4, None, 2, None)
link(f, 0, 2, 1, 2, "ln-hl")
link(f, 2, 4, 1, 2)
link(f, 4, 6, 1, 2)
link(f, 6, None, 1, None)
for i in range(6):
    link(f, i, i + 1, 0, 1, "ln-hl" if i == 2 else "ln-grey")
link(f, 6, None, 0, None)
f.path(f"M{xs[0] + 60},{LY[2] + 16} V{LY[1] - 20}", "ln-hl")
f.path(f"M{xs[2] + 60},{LY[1] + 16} V{LY[0] - 20}", "ln-hl")
f.text(40, 44, "SEARCH FOR player:42 (9130)", "band")
f.text(40, 72, "L2: header → player:11 would overshoot (9420), so drop to L1.", "", 14)
f.text(40, 96, "L1: header → player:5 (8950), span 2. player:5 → player:11 overshoots, so drop to L0.", "", 14)
f.text(40, 120, "L0: player:5 → player:42, span 1.   Spans 2 + 1 = 3, so ZRANK = 2 and ZREVRANK = 6 − 3 = 3.", "", 14)
f.rect(820, 150, 340, 82, "box", 8)
f.text(840, 176, "hash table beside it", "", 14, 600)
f.mono(840, 202, "player:42 → 9130  (ZSCORE: O(1))", "muted", 13)
f.mono(840, 222, "… one entry per member", "muted", 13)
f.text(40, 520, "Members are ordered from the lowest score. The orange path is the search; orange numbers are the spans it adds.", "muted", 13)
f.save()

N4 = "expiry-and-eviction"

# ------------------------------------------------------------ note 3, figure 2
f = Fig(N3, "02-key-bytes.svg", 900, 290,
        "rl:player:42:1005 with a TTL takes about 136 bytes of allocations to store 19 bytes of key and value")
BPX = 5.4  # pixels per byte
f.text(40, 40, "WHAT REDIS ALLOCATES", "band")
x = 40
for name, b, approx in (("slot", 12, True), ("dict entry", 32, False), ("key SDS", 32, False),
                        ("robj", 16, False), ("expires entry + slot", 44, True)):
    w = b * BPX
    f.rect(x, 56, w, 58, "cell", 3)
    f.text(x + w / 2, 81, name, "", 13, 600, "middle")
    f.mono(x + w / 2, 102, ("~" if approx else "") + f"{b} B", "muted", 13, anchor="middle")
    x += w
f.text(x + 14, 92, "~136 B", "hlt", 18, 700)
f.text(40, 160, "WHAT YOU STORED", "band")
f.rect(40, 176, 17 * BPX, 58, "cell-new", 3)
f.mono(40 + 17 * BPX / 2, 210, "17 B", "", 13, anchor="middle")
f.rect(40 + 17 * BPX, 176, 2 * BPX, 58, "cell-new", 3)
f.text(40 + 19 * BPX + 16, 200, "the key rl:player:42:1005 (17 B) and the value 11 (2 B)", "", 14)
f.text(40 + 19 * BPX + 16, 222, "19 B in all", "okt", 15, 700)
f.text(40, 272, "Both bars use the same scale. For any small key, the overhead is 100 to 150 B.", "muted", 14)
f.save()

# ------------------------------------------------------------ note 3, figure 5
f = Fig(N3, "05-region-map.svg", 980, 350,
        "One string key per player costs about 108 bytes; one field in a 500-field listpack hash costs about 7 bytes")
RPX = 6.5
f.text(40, 40, "ONE STRING KEY PER PLAYER", "band")
f.mono(40, 64, 'SET region:12345678 eu', "", 14)
x = 40
for name, b in (("key SDS", 32), ("dict entry", 32), ("bucket", 12), ('robj + "eu"', 32)):
    w = b * RPX
    f.rect(x, 78, w, 52, "cell", 3)
    f.text(x + w / 2, 100, name, "", 13, 600, "middle")
    f.mono(x + w / 2, 120, f"{b} B", "muted", 13, anchor="middle")
    x += w
f.text(x + 16, 100, "≈ 108 B", "hlt", 16, 700)
f.text(x + 16, 122, "× 30 M = 3.2 GB", "hlt", 15, 600)
f.text(40, 180, "ONE FIELD IN A 500-FIELD LISTPACK HASH", "band")
f.mono(40, 204, "HSET region:24691 178 eu", "", 14)
f.text(270, 204, "24691 = 12345678 / 500, field 178 = the remainder", "muted", 13)
f.rect(40, 218, 3 * RPX, 52, "cell-new", 3)
f.rect(40 + 3 * RPX, 218, 4 * RPX, 52, "cell-new", 3)
f.text(40 + 7 * RPX + 16, 240, "≈ 7 B: field 3 B, value 4 B", "okt", 16, 700)
f.text(40 + 7 * RPX + 16, 262, "60,000 hashes × 3.6 KB ≈ 220 MB", "okt", 15, 600)
f.text(40, 312, "Same scale. The hash pays its key, entry, and header once for 500 players,", "muted", 14)
f.text(40, 334, "and it stays a listpack under the 512-field limit.", "muted", 14)
f.save()

# ------------------------------------------------------------ note 3, figure 7
f = Fig(N3, "07-quicklist.svg", 1200, 300,
        "A quicklist: a doubly linked list of nodes, each pointing to a listpack of up to 8 KB; LPUSH writes into the head node and RPOP reads from the tail node")
f.rect(40, 30, 220, 76, "box-ink", 8)
f.text(56, 56, "quicklist", "", 15, 600)
f.mono(56, 80, "head  tail  count", "muted", 13)
f.mono(56, 98, "jobs:scoring", "muted", 12)
NX = (330, 620, 910)
for i, nx in enumerate(NX):
    f.rect(nx, 40, 220, 56, "box", 8)
    f.mono(nx + 16, 74, "prev", "muted", 13)
    f.mono(nx + 90, 74, "next", "muted", 13)
    f.mono(nx + 160, 74, "lp", "", 13, 600)
    f.path(f"M{nx + 170},96 V140", "ln-grey")
    cells = [(f"match:{909 - i * 3 - k}", 64, "cell") for k in range(3)]
    if i == 0:
        cells[0] = ("match:909", 64, "cell-new")
    cellrow(f, nx + 14, 146, cells, 34, 11)
    f.text(nx + 110, 206, "listpack, up to 8 KB", "muted", 12, anchor="middle")
    if i < 2:
        f.path(f"M{nx + 222},60 H{NX[i + 1] - 6}", "ln-grey")
        f.path(f"M{NX[i + 1]},80 H{nx + 228}", "ln-grey")
f.path("M260,68 H324", "ln-grey")
f.path("M344,250 V186", "ln-new")
f.mono(352, 262, "LPUSH writes into the head node", "newt", 13)
f.path("M1112,186 V246", "ln")
f.mono(1104, 262, "RPOP reads from the tail node", "", 13, anchor="end")
f.text(40, 290, "Pointers are paid per node, not per element, and an insert shifts at most one node's bytes.", "muted", 14)
f.save()

# ------------------------------------------------------------ note 3, figure 8
f = Fig(N3, "08-string-encodings.svg", 1200, 380,
        "Three string encodings: an integer inside the robj pointer field, an embstr in one 64-byte allocation, and a raw string in its own allocation")
f.text(40, 40, "INT: rl:player:42:1005 HOLDS 11", "band")
cellrow(f, 40, 54, [("string", 90, "cell"), ("int", 60, "cell"), ("LRU/LFU", 90, "cell"),
                    ("refcount", 90, "cell"), ("ptr = 11", 110, "cell-new")], 36, 13)
f.text(500, 77, "16 B: the number sits in the pointer field, so INCR allocates nothing", "", 14)
f.text(40, 140, "EMBSTR: A STRING OF UP TO 44 B", "band")
cellrow(f, 40, 154, [("robj 16 B", 160, "cell"), ("hdr 3", 60, "cell"),
                     ("up to 44 B of data", 250, "cell-new"), ("\\0", 40, "cell")], 36, 13)
f.text(570, 177, "one allocation: 16 + 3 + 44 + 1 = 64 B, one size class", "", 14)
f.text(40, 240, "RAW: profile:42 HOLDS 200 B OF JSON", "band")
cellrow(f, 40, 254, [("robj 16 B", 160, "cell"), ("ptr", 60, "cell")], 36, 13)
f.path("M260,272 H318", "ln-grey")
cellrow(f, 324, 254, [("hdr", 50, "cell"), ("200 B of JSON", 250, "cell-new"), ("\\0", 40, "cell")], 36, 13)
f.text(690, 277, "two allocations; the string's 204 B round up to 224 B", "", 14)
f.text(40, 350, "A longer string, or one changed in place by APPEND, uses the raw form.", "muted", 14)
f.save()

# ------------------------------------------------------------ note 4, figure 1
f = Fig(N4, "01-active-expiry.svg", 1200, 430,
        "One run of the active expiry cycle: batches of 20 keys with 9, 4, and 1 expired; the run stops after the batch at 5%")
f.text(60, 44, "ONE RUN OF THE CYCLE · BATCHES OF 20 KEYS FROM THE EXPIRES TABLE, IN CURSOR ORDER", "band")
batches = [(9, "9 of 20 expired: 45%", "above 10%: check another batch", "hlt"),
           (4, "4 of 20 expired: 20%", "above 10%: check another batch", "hlt"),
           (1, "1 of 20 expired: 5%", "at or below 10%: stop until the next tick", "okt")]
import random as _r
_r.seed(7)
for bi, (n, a, b, cls) in enumerate(batches):
    y = 74 + bi * 80
    expired = set(_r.sample(range(20), n))
    for i in range(20):
        f.rect(60 + i * 28, y, 24, 30, "box-hl" if i in expired else "cell", 3)
    f.text(640, y + 13, a, "", 14, 600)
    f.text(640, y + 33, b, cls, 14)
    f.step(36, y + 15, bi + 1)
    if bi < 2:
        f.path(f"M{340},{y + 34} V{y + 72}", "ln-grey")
f.rect(60, 318, 24, 18, "box-hl", 3)
f.text(92, 332, "expired: deleted now", "muted", 13)
f.rect(260, 318, 24, 18, "cell", 3)
f.text(292, 332, "deadline not reached: left alone", "muted", 13)
X0 = 60
f.text(X0, 380, "time budget", "", 14, 600)
f.rect(X0 + 110, 366, 800, 20, "cell", 3)
f.rect(X0 + 110, 366, 200, 20, "cell-new", 3)
f.text(X0 + 210, 381, "≤ 25 ms", "newt", 13, 600, "middle")
f.text(X0 + 110, 408, "0", "muted", 12, anchor="middle")
f.text(X0 + 310, 408, "25 ms", "muted", 12, anchor="middle")
f.text(X0 + 910, 408, "100 ms: next run", "muted", 12, anchor="middle")
f.save()

# ------------------------------------------------------------ note 4, figure 2
f = Fig(N4, "03-eviction-pool.svg", 1200, 450,
        "Eviction samples five keys, merges them into a pool of sixteen candidates sorted by idle time, and evicts the best")
f.text(40, 44, "1 · SAMPLE 5 RANDOM KEYS", "band")
sample = [("profile:88", "340 s"), ("profile:12", "4 s"), ("rl:player:7:1004", "61 s"),
          ("profile:501", "1,200 s"), ("profile:77", "9 s")]
for i, (k, idle) in enumerate(sample):
    y = 64 + i * 50
    f.rect(40, y, 300, 38, "box", 6)
    f.mono(58, y + 24, k, "", 13)
    f.mono(322, y + 24, f"idle {idle}", "muted", 13, anchor="end")
f.path("M346,190 H420", "ln")
f.text(383, 180, "merge", "muted", 13, anchor="middle")
f.text(430, 44, "2 · POOL OF 16 CANDIDATES", "band")
f.text(640, 44, "kept between rounds", "muted", 13)
pool = [("profile:501", "1,200 s", True), ("profile:930", "900 s", False), ("profile:16", "610 s", False),
        ("profile:88", "340 s", True), ("profile:240", "300 s", False), ("rl:player:7:1004", "61 s", True)]
for i, (k, idle, new) in enumerate(pool):
    y = 64 + i * 44
    cls = "box-hl" if i == 0 else ("cell-new" if new else "box")
    f.rect(430, y, 330, 36, cls, 6)
    f.mono(448, y + 23, k, "hlt" if i == 0 else "", 13, 600 if i == 0 else None)
    f.mono(742, y + 23, f"idle {idle}", "muted", 13, anchor="end")
f.text(595, 352, "… up to 16 entries, most idle first", "muted", 13, anchor="middle")
f.path("M766,82 H860", "ln-hl")
f.text(870, 44, "3 · EVICT THE BEST", "band")
f.rect(870, 62, 290, 40, "box-hl", 6)
f.mono(888, 87, "DEL profile:501", "hlt", 14, 600)
f.text(870, 136, "Repeat until used_memory", "", 14)
f.text(870, 158, "is under maxmemory.", "", 14)
f.rect(560, 380, 22, 16, "cell-new", 3)
f.text(590, 393, "joined the pool this round", "muted", 13)
f.text(40, 393, "profile:12 and profile:77, idle for seconds, rank at the bottom if they enter at all.", "muted", 13)
f.text(40, 430, "LFU policies use the same pool, scored by a low access counter instead of idle time.", "muted", 13)
f.save()

N5 = "persistence-rdb-and-aof"

# ------------------------------------------------------------ note 4, figure 2
f = Fig(N4, "02-expiry-spike.svg", 1200, 400,
        "One million profiles with the same TTL expire in one second at 10:00; with 0 to 600 seconds of jitter they expire at about 1,700 a second for ten minutes")
for i, (px, title, sub) in enumerate(((40, "SAME TTL", "all 1 M profiles: SET ... EX 3600 at 09:00"),
                                      (640, "TTL WITH JITTER", "EX 3600 + random 0 to 600 s"))):
    f.text(px, 40, title, "band")
    f.mono(px, 64, sub, "muted", 13)
    ax0, ay = px + 50, 300
    f.path(f"M{ax0},{ay} H{px + 520}", "axis", False)
    f.path(f"M{ax0},{ay} V100", "axis", False)
    f.text(ax0 - 8, 106, "keys", "muted", 12, anchor="end")
    f.text(ax0 - 8, 122, "expiring", "muted", 12, anchor="end")
    f.text(ax0 - 8, 138, "per second", "muted", 12, anchor="end")
    for k, lab in enumerate(("09:58", "10:00", "10:05", "10:10", "10:12")):
        t = (-2, 0, 5, 10, 12)[k]
        x = ax0 + 20 + (t + 2) * 32
        f.path(f"M{x},{ay} V{ay + 6}", "axis", False)
        f.mono(x, ay + 24, lab, "muted", 12, anchor="middle")
    if i == 0:
        x = ax0 + 20 + 2 * 32
        f.rect(x - 4, 110, 8, ay - 110, "box-hl", 1)
        f.text(x + 14, 126, "1,000,000 in one second", "hlt", 14, 600)
        f.text(x + 14, 150, "every sampled batch is 100% expired:", "", 13)
        f.text(x + 14, 168, "the cycle runs at its 25% limit", "", 13)
        f.text(x + 14, 192, "every read of a profile misses", "", 13)
        f.text(x + 14, 210, "and goes to the database at once", "", 13)
    else:
        x1, x2 = ax0 + 20 + 2 * 32, ax0 + 20 + 12 * 32
        f.rect(x1, ay - 14, x2 - x1, 14, "box-ok", 1)
        f.text((x1 + x2) / 2, ay - 26, "about 1,700 a second for ten minutes", "okt", 14, 600, "middle")
        f.text((x1 + x2) / 2, 150, "a few hundred keys per 100 ms tick,", "", 13, anchor="middle")
        f.text((x1 + x2) / 2, 168, "well inside the cycle's budget", "", 13, anchor="middle")
f.text(40, 372, "The two panels use different vertical scales: on the left scale, the right panel's band would be 600 times lower than the spike.",
       "muted", 13)
f.save()

# ------------------------------------------------------------ note 4, figure 4
f = Fig(N4, "04-scan-lru-lfu.svg", 1200, 420,
        "After a night scan loads cold profiles, LRU would evict the hot profiles first because they were idle longest; LFU evicts the newly loaded cold profiles first because their counters are low")
for px, title, rows, verdict, vcls in (
        (40, "allkeys-lru: next to evict at the top",
         [("profile:42", "hot, idle 3,600 s", "box-hl"), ("profile:7", "hot, idle 3,000 s", "box-hl"),
          ("profile:88", "hot, idle 2,400 s", "box-hl"), ("profile:8812031", "scan, idle 2 s", "box"),
          ("profile:9001455", "scan, idle 0 s", "box")],
         "the hot set goes first, and daytime reads miss", "hlt"),
        (640, "allkeys-lfu: next to evict at the top",
         [("profile:9001455", "scan, counter 5", "box"), ("profile:8812031", "scan, counter 6", "box"),
          ("profile:3310772", "scan, counter 6", "box"), ("profile:88", "hot, counter 60", "box-ok"),
          ("profile:42", "hot, counter 90", "box-ok")],
         "the scan's own profiles go first", "okt")):
    f.text(px, 40, title, "", 15, 600)
    for k, (key, note, cls) in enumerate(rows):
        y = 60 + k * 54
        f.rect(px, y, 500, 44, cls, 8)
        f.mono(px + 18, y + 28, key, "", 14)
        f.text(px + 482, y + 28, note, "muted", 13, anchor="end")
    f.text(px, 352, verdict, vcls, 15, 600)
f.text(40, 396, "The night job reads every player's profile through the cache, so each miss loads a cold profile and forces an eviction.",
       "muted", 13)
f.save()

# ------------------------------------------------------------ note 4, figure 5
f = Fig(N4, "05-two-instances.svg", 1200, 380,
        "A cache instance on allkeys-lfu holds profiles; a state instance on noeviction holds sessions and the leaderboard with an alert at 80% of maxmemory; rate-limit counters fit either")
for px, title, policy, keys, cost, ccls, extra in (
        (20, "CACHE INSTANCE", "maxmemory-policy allkeys-lfu", ("profile:42", "profile:88", "profile:501"),
         "losing a key costs one database read", "okt", "every key can be rebuilt"),
        (760, "STATE INSTANCE", "maxmemory-policy noeviction", ("session:9f2c", "lb:daily:2026-11-27"),
         "losing a key logs a player out or loses scores", "hlt", "alert at 80% of maxmemory")):
    f.rect(px, 20, 420, 300, "panel", 12)
    f.text(px + 20, 48, title, "band")
    f.mono(px + 20, 74, policy, "newt", 14, 600)
    for k, key in enumerate(keys):
        f.rect(px + 20, 94 + k * 50, 260, 38, "box", 6)
        f.mono(px + 36, 118 + k * 50, key, "", 14)
    f.text(px + 20, 270, cost, ccls, 14, 600)
    f.text(px + 20, 296, extra, "muted", 13)
f.rect(470, 120, 260, 38, "box", 6)
f.mono(486, 144, "rl:player:42:1005", "", 14)
f.text(600, 100, "rate-limit counters: either", "", 14, 600, "middle")
f.path("M466,139 H446", "ln-grey")
f.path("M734,139 H754", "ln-grey")
f.text(600, 186, "cache: eviction can reset", "muted", 13, anchor="middle")
f.text(600, 204, "a player's quota", "muted", 13, anchor="middle")
f.text(600, 236, "state: they take memory", "muted", 13, anchor="middle")
f.text(600, 254, "from sessions", "muted", 13, anchor="middle")
f.text(20, 356, "A volatile-* policy on one shared instance would evict sessions too, because sessions need a TTL.", "muted", 14)
f.save()

# ------------------------------------------------------------ note 4, figure 6
f = Fig(N4, "06-host-ram.svg", 900, 310,
        "With maxmemory 2 GB the process needs about 3.7 GB, which fits a 4 GB host; with maxmemory 3.8 GB on the same host a snapshot pushes it past the host's RAM")
GPX = 140  # pixels per GB
HOST = 4.0


def ram_bar(f, y, parts, label):
    f.text(40, y - 12, label, "band")
    x = 40
    for name, gb, cls in parts:
        w = gb * GPX
        f.rect(x, y, w, 50, cls, 3)
        if w > 60:
            f.text(x + w / 2, y + 22, name, "", 12, 600, "middle")
            f.mono(x + w / 2, y + 40, f"{gb} GB", "muted", 12, anchor="middle")
        else:
            f.text(x + w / 2, y + 68, f"{name} {gb} GB", "muted", 12, anchor="middle")
        x += w
    return x


hx = 40 + HOST * GPX
ram_bar(f, 60, (("maxmemory", 2.0, "cell-new"), ("fragmentation", 0.4, "cell"), ("snapshot", 0.6, "cell"),
                ("buffers", 0.2, "cell"), ("OS", 0.5, "cell")), "MAXMEMORY 2 GB: THE PROCESS AND OS NEED 3.7 GB")
ram_bar(f, 190, (("maxmemory", 3.8, "cell-new"), ("fragmentation", 0.4, "box-hl"), ("snapshot", 0.6, "box-hl")),
        "MAXMEMORY 3.8 GB ON THE SAME HOST: 4.8 GB BEFORE BUFFERS AND OS")
f.path(f"M{hx},36 V262", "ln-hl", False)
f.text(hx + 8, 30, "4 GB host", "hlt", 13, 600)
f.text(40, 290, "Past the host line, the kernel's OOM killer ends redis-server, although used_memory never passed maxmemory.", "muted", 13)
f.save()

# ------------------------------------------------------------ note 5, figure 1
f = Fig(N5, "01-fork-copy-on-write.svg", 1200, 430,
        "After fork, parent and child page tables point to the same pages; a parent write to page C copies it")
for px, title in ((20, "Right after fork()"), (610, "After the parent writes page C")):
    f.rect(px, 20, 570, 390, "panel", 12)
    f.text(px + 20, 52, title, "", 17, 600)
    f.text(px + 20, 100, "parent page table", "muted", 13)
    f.text(px + 230, 100, "physical pages", "muted", 13)
    f.text(px + 420, 100, "child page table", "muted", 13)
    for i, pg in enumerate("ABCD"):
        y = 112 + i * 54
        f.rect(px + 20, y, 120, 36, "box", 4)
        f.mono(px + 80, y + 23, pg, "", 14, anchor="middle")
        f.rect(px + 420, y, 120, 36, "box", 4)
        f.mono(px + 480, y + 23, pg, "", 14, anchor="middle")
        f.rect(px + 225, y, 110, 36, "cell", 4)
        f.mono(px + 280, y + 23, f"page {pg}", "", 14, anchor="middle")
        f.path(f"M{px + 414},{y + 18} H{px + 341}", "ln-grey")
        after = px > 300 and pg == "C"
        if not after:
            f.path(f"M{px + 140},{y + 18} H{px + 219}", "ln-grey")
px = 610
y = 112 + 2 * 54
f.rect(px + 225, 340, 110, 36, "cell-new", 4)
f.mono(px + 280, 363, "copy of C", "newt", 14, 600, "middle")
f.path(f"M{px + 140},{y + 18} H{px + 180} V358 H{px + 219}", "ln-new")
f.text(px + 20, 398, "The parent's HSET lands in the copy.", "newt", 13)
f.text(px + 345, 398, "The child still reads the old C.", "muted", 13)
f.text(40, 398, "No page is copied at the fork itself.", "muted", 13)
f.save()

# ------------------------------------------------------------ note 5, figure 2
f = Fig(N5, "04-aof-everysec.svg", 1200, 430,
        "Under everysec, each loop turn writes to the page cache and a background fsync reaches the disk once a second")
X0, PX = 220, 360  # x of t=0, px per second
lanes = [("main thread", "write() each loop turn,", "then replies", 90),
         ("page cache", "survives a process crash", "", 170),
         ("disk", "fsync once a second", "by a background thread", 250)]
for name, a, b, y in lanes:
    f.text(30, y + 4, name, "", 15, 600)
    f.text(30, y + 22, a, "muted", 12)
    if b:
        f.text(30, y + 38, b, "muted", 12)
    f.path(f"M{X0},{y} H{X0 + 2.6 * PX}", "axis", False)
for t in [i * 0.05 for i in range(52)]:
    f.rect(X0 + t * PX, 76, 3, 28, "tick", 0)
f.rect(X0, 158, 1.0 * PX, 24, "box-ok", 3)
f.text(X0 + 0.5 * PX, 175, "flushed at 1.0 s", "okt", 13, 600, "middle")
f.rect(X0 + 1.0 * PX, 158, 0.6 * PX, 24, "box-hl", 3)
f.text(X0 + 1.3 * PX, 175, "not yet on disk", "hlt", 13, 600, "middle")
for t in (1.0, 2.0):
    x = X0 + t * PX
    f.path(f"M{x},186 V{240}", "ln-grey")
    f.rect(x - 34, 238, 68, 26, "cell-new", 4)
    f.mono(x, 256, "fsync", "newt", 13, 600, "middle")
for t in (0, 1, 2):
    f.text(X0 + t * PX, 300, f"{t} s", "muted", 13, anchor="middle")
xc = X0 + 1.6 * PX
f.path(f"M{xc},64 V284", "ln-dash", False)
f.text(xc + 8, 60, "crash at 1.6 s", "", 13, 600)
f.rect(40, 322, 540, 76, "box-ok", 8)
f.text(60, 350, "Process crash: the page cache survives.", "okt", 15, 600)
f.text(60, 374, "Nothing acknowledged is lost.", "okt", 14)
f.rect(620, 322, 540, 76, "box-hl", 8)
f.text(640, 350, "Machine crash: the page cache is gone.", "hlt", 15, 600)
f.text(640, 374, "Writes after the 1.0 s fsync are lost: about 0.6 s here.", "hlt", 14)
f.save()

# ------------------------------------------------------------ note 5, figure 3
f = Fig(N5, "05-aof-rewrite.svg", 1200, 430,
        "The AOF directory before, during, and after a rewrite: the manifest switches from base 1 and incr 1 to base 2 and incr 2")
cols = [(20, "Before"), (420, "During the rewrite"), (820, "After")]
for px, title in cols:
    f.rect(px, 20, 360, 390, "panel", 12)
    f.text(px + 20, 52, title, "", 17, 600)


def file(f, x, y, name, cls="box", note=None, ncls="muted", w=300):
    f.rect(x, y, w, 36, cls, 5)
    f.mono(x + 14, y + 23, name, "newt" if cls == "box-new" else ("muted" if cls == "cell" else ""), 13)
    if note:
        f.text(x, y + 54, note, ncls, 12)


file(f, 40, 80, "manifest → base 1, incr 1", "box-ink")
file(f, 40, 150, "aof.1.base.rdb")
file(f, 40, 220, "aof.1.incr.aof", note="new writes are appended here")

file(f, 440, 80, "manifest → base 1, incr 1 + 2", "box-ink", "updated at once to list incr 2")
file(f, 440, 160, "aof.1.base.rdb")
file(f, 440, 210, "aof.1.incr.aof", note="closed: no more writes")
file(f, 440, 280, "aof.2.incr.aof", "box-new", "parent: new writes go here", "newt")
file(f, 440, 350, "temp base (child writing)", "cell", None)
f.text(440, 404, "child: writes current data in RDB format", "muted", 12)

file(f, 840, 80, "manifest → base 2, incr 2", "box-new", "renamed into place in one step", "newt")
file(f, 840, 160, "aof.2.base.rdb")
file(f, 840, 210, "aof.2.incr.aof")
f.rect(840, 290, 300, 36, "cell", 5)
f.mono(854, 313, "aof.1.base.rdb, aof.1.incr.aof", "muted", 13)
f.path("M846,308 H1134", "ln-grey", False)
f.text(840, 346, "deleted", "muted", 12)
f.save()

N6 = "streams-and-work-queues"

# ------------------------------------------------------------ note 5, figure 2
import random as _random
f = Fig(N5, "02-cow-share.svg", 1200, 400,
        "Share of the 2 GB dataset copied during a save at 40,000 random writes per second: 32% for a 5 second save, 53% for 10 seconds, and nearly all of it with 2 MB huge pages")
_rng = _random.Random(7)
for k, (px, title, sub, p, res, rcls) in enumerate((
        (40, "4 KB PAGES, 5 s SAVE", "200,000 writes over 524,288 pages", 0.32, "32% copied: about 0.65 GB", "hlt"),
        (430, "4 KB PAGES, 10 s SAVE", "400,000 writes over 524,288 pages", 0.53, "53% copied: about 1.1 GB", "hlt"),
        (820, "2 MB HUGE PAGES, 5 s SAVE", "200,000 writes over 1,024 pages", 1.0, "nearly 100%: about 2 GB", "hlt"))):
    f.text(px, 40, title, "band")
    f.text(px, 62, sub, "muted", 13)
    for r in range(16):
        for c in range(24):
            hit = _rng.random() < p
            f.rect(px + c * 14, 80 + r * 14, 12, 12, "box-hl" if hit else "cell", 1)
    f.text(px, 330, res, rcls, 15, 700)
f.text(40, 372, "Each square stands for an equal share of the dataset; orange squares were written at least once, so the kernel copied them.",
       "muted", 13)
f.save()

# ------------------------------------------------------------ note 5, figure 3
f = Fig(N5, "03-wal-vs-aof.svg", 1200, 380,
        "A database writes and fsyncs its log before it replies; Redis applies the write, writes the AOF to the page cache, replies, and fsyncs about once a second in a background thread")


def stepbox(f, x, y, w, l1, l2, cls="box", tcls=""):
    f.rect(x, y, w, 58, cls, 8)
    f.text(x + w / 2, y + 25, l1, tcls, 14, 600, "middle")
    f.text(x + w / 2, y + 45, l2, "muted", 12, anchor="middle")


f.text(40, 40, "DATABASE WITH A WRITE-AHEAD LOG", "band")
xs = (40, 320, 600, 880)
for i, (a, b) in enumerate((("write log record", "in memory"), ("apply the change", "to pages in memory"),
                            ("fsync the log", "the commit is on disk"), ("reply COMMIT", "after the fsync"))):
    stepbox(f, xs[i], 56, 240, a, b, "box-ok" if i == 2 else "box", "okt" if i == 2 else "")
    if i < 3:
        f.path(f"M{xs[i] + 242},85 H{xs[i + 1] - 6}", "ln-grey")
f.text(40, 160, "REDIS AOF, appendfsync everysec", "band")
for i, (a, b) in enumerate((("apply the change", "to the keyspace"), ("write() the AOF buffer", "into the page cache"),
                            ("send the reply", "end of the loop turn"), ("fsync", "background thread, ~1 s later"))):
    stepbox(f, xs[i], 176, 240, a, b, "box-hl" if i == 3 else "box", "hlt" if i == 3 else "")
    if i < 3:
        f.path(f"M{xs[i] + 242},205 H{xs[i + 1] - 6}", "ln-grey" if i < 2 else "ln-dash")
f.rect(40, 264, 520, 70, "box-ok", 8)
f.text(60, 292, "Process crash after the reply", "okt", 14, 600)
f.text(60, 314, "the page cache survives the process: nothing acknowledged is lost", "", 13)
f.rect(600, 264, 520, 70, "box-hl", 8)
f.text(620, 292, "Machine crash before the fsync", "hlt", 14, 600)
f.text(620, 314, "the page cache is gone: up to about 1 s of acknowledged writes lost", "", 13)
f.save()

# ------------------------------------------------------------ note 5, figure 6
f = Fig(N5, "06-loss-windows.svg", 1200, 420,
        "What a machine crash at 10:00:58 loses under each mode: everything without persistence, 58 seconds with RDB, about one second with AOF everysec, nothing acknowledged with AOF always")
T0, TPX = 190, 13.0  # x at 09:59:50, pixels per second
def tx5(sec):  # seconds after 09:59:50
    return T0 + sec * TPX
f.path(f"M{tx5(0)},330 H{tx5(70)}", "axis", False)
for sec, lab in ((0, "09:59:50"), (10, "10:00:00"), (40, "10:00:30"), (68, "10:00:58")):
    f.path(f"M{tx5(sec)},330 V336", "axis", False)
    f.mono(tx5(sec), 354, lab, "muted", 12, anchor="middle")
f.path(f"M{tx5(68)},40 V330", "ln-dash", False)
f.text(tx5(68) - 6, 34, "machine crash", "", 13, 600, "end")
f.path(f"M{tx5(10)},60 V330", "life", False)
f.text(tx5(10) + 6, 74, "last snapshot started", "muted", 12)
rows = [("no persistence", 0, 68, "the whole dataset", "box-hl", "hlt"),
        ("RDB, default rules", 10, 68, "58 s of writes since the snapshot started", "box-hl", "hlt"),
        ("AOF everysec", 67, 68, "about 1 s since the last fsync", "box-hl", "hlt"),
        ("AOF always", None, None, "nothing acknowledged", None, "okt")]
for i, (name, a, b, lab, cls, tcls) in enumerate(rows):
    y = 100 + i * 56
    f.text(30, y + 24, name, "", 13, 600)
    f.path(f"M{T0},{y + 18} H{tx5(70)}", "axis", False)
    if a is not None:
        f.rect(tx5(a), y + 4, (b - a) * TPX, 28, cls, 3)
        if b - a > 20:
            f.text((tx5(a) + tx5(b)) / 2, y + 23, lab, tcls, 13, 600, "middle")
        else:
            f.text(tx5(a) - 10, y + 23, lab, tcls, 13, 600, "end")
    else:
        f.text(tx5(68) - 10, y + 23, lab, tcls, 13, 600, "end")
f.text(30, 396, "A process crash loses nothing acknowledged under either AOF policy, because the page cache survives the process.", "muted", 13)
f.save()

# ------------------------------------------------------------ note 6, figure 1
f = Fig(N6, "02-stream-storage.svg", 1200, 430,
        "A stream as a radix tree keyed by entry ID whose leaves are listpack nodes; inside a node, a master entry holds the field names")
f.text(40, 44, "RADIX TREE, KEYED BY ENTRY ID", "band")
f.rect(40, 64, 300, 44, "box-ink", 8)
f.text(190, 92, "jobs:scoring", "", 15, 600, "middle")
leaves = [("node: first ID …0123-0", 150), ("node: first ID …7720-0", 230), ("node: first ID …9874-0", 310)]
for i, (lab, y) in enumerate(leaves):
    f.path(f"M190,108 V{y + 18} H{70}", "ln-grey", False) if False else None
    f.path(f"M120,108 V{y + 18} H136", "ln-grey")
    f.rect(140, y, 260, 36, "box-new" if i == 0 else "box", 6)
    f.mono(156, y + 23, lab, "newt" if i == 0 else "", 13)
f.text(40, 380, "Each leaf is one listpack of up to 100 entries or 4 KB.", "muted", 13)
f.text(40, 402, "A lookup by ID walks the tree to the node whose range holds that ID.", "muted", 13)
f.path("M404,168 H470", "ln-new")
f.text(480, 44, "ONE NODE (A LISTPACK)", "band")
rows = [("master entry", "fields: [match] · ID …0123-0", "cell-new"),
        ("entry", "same fields · ID +0-0 · 901", "cell"),
        ("entry", "same fields · ID +0-1 · 902", "cell"),
        ("entry", "same fields · ID +348-0 · 903", "cell"),
        ("…", "up to 100 entries", "cell")]
for i, (k, v, cls) in enumerate(rows):
    y = 64 + i * 52
    f.rect(480, y, 150, 40, cls, 4)
    f.text(496, y + 25, k, "newt" if i == 0 else "", 14, 600 if i == 0 else None)
    f.rect(630, y, 400, 40, cls, 4)
    f.mono(646, y + 25, v, "", 13)
f.text(480, 342, "An entry with the master's fields stores a flag, its ID as a difference", "muted", 13)
f.text(480, 362, "from the master ID, and its values. A job costs a few bytes, not a key.", "muted", 13)
f.save()

# ------------------------------------------------------------ note 6, figure 2
f = Fig(N6, "03-consumer-group.svg", 1200, 470,
        "Consumer group scorers: 901 acknowledged, 902 pending with w3, 903 pending with w5, 904 to 906 not yet delivered")
f.text(40, 44, "STREAM jobs:scoring", "band")
ents = [("901", "…0123-0", "box-ok", "acknowledged"), ("902", "…0123-1", "box-hl", "pending · w3"),
        ("903", "…0471-0", "box-hl", "pending · w5"), ("904", "…0471-1", "cell", ""),
        ("905", "…0902-0", "cell", ""), ("906", "…0902-1", "cell", "")]
for i, (m, id_, cls, lab) in enumerate(ents):
    x = 40 + i * 180
    f.rect(x, 62, 166, 62, cls, 8)
    f.mono(x + 83, 88, f"match {m}", "okt" if cls == "box-ok" else ("hlt" if cls == "box-hl" else ""), 14, 600, "middle")
    f.mono(x + 83, 110, id_, "muted", 12, anchor="middle")
    if lab:
        f.text(x + 83, 146, lab, "okt" if cls == "box-ok" else "hlt", 13, anchor="middle")
cx = 40 + 3 * 180 - 7
f.path(f"M{cx},52 V176", "ln-new", False)
f.text(cx, 194, "last-delivered ID", "newt", 13, 600, "middle")
f.text(40 + 4 * 180 + 83, 146, "not delivered yet: lag = 3", "muted", 13, anchor="middle")
f.text(40, 236, "PENDING ENTRIES LIST (PEL)", "band")
hdr = ["entry", "consumer", "idle", "deliveries"]
xs_ = [40, 220, 400, 560]
for x, h in zip(xs_, hdr):
    f.text(x, 262, h, "muted", 13, 600)
for r, (e, c, idle, d) in enumerate([("902", "w3", "75 s", "1"), ("903", "w5", "4 s", "1")]):
    y = 274 + r * 40
    f.rect(36, y, 640, 34, "box", 4)
    for x, v in zip(xs_, (f"match {e}", c, idle, d)):
        f.mono(x + 4, y + 22, v, "hlt" if (e == "902" and v == "75 s") else "", 13)
f.text(40, 372, "pending = 2: delivered, not acknowledged", "hlt", 13)
f.text(40, 398, "XACK of 901 deleted its PEL record. The entry itself stays in the stream until trimmed.", "muted", 13)
f.text(800, 236, "CONSUMERS", "band")
f.rect(800, 258, 360, 44, "box-hl", 8)
f.text(820, 286, "w3: crashed while scoring 902", "hlt", 14, 600)
f.rect(800, 314, 360, 44, "box", 8)
f.text(820, 342, "w5: scoring 903", "", 14)
f.text(800, 386, "After 60 s idle, XAUTOCLAIM moves 902 to w5", "newt", 13)
f.text(800, 406, "and raises its delivery count to 2.", "newt", 13)
f.save()

N7 = "replication-and-failover"

# ------------------------------------------------------------ note 6, figure 1
f = Fig(N6, "01-crash-three-queues.svg", 1200, 440,
        "Worker w3 crashes while scoring match:901: with BRPOP the job is gone; with BLMOVE it waits in w3's processing list for a reaper you build; with a stream it stays in the consumer group's pending list for XAUTOCLAIM")
cols = ((20, "BRPOP"), (420, "BLMOVE + PROCESSING LIST"), (820, "STREAM + CONSUMER GROUP"))
for px, title in cols:
    f.rect(px, 20, 360, 340, "panel", 12)
    f.text(px + 20, 48, title, "band")
# BRPOP
f.mono(40, 82, "jobs:scoring", "muted", 13)
cellrow(f, 40, 92, [("match:903", 110, "cell"), ("match:902", 110, "cell")], 34, 13)
f.rect(40, 170, 320, 60, "box-hl", 8)
f.text(60, 196, "w3 crashed holding match:901", "hlt", 14, 600)
f.text(60, 216, "BRPOP removed it from Redis", "", 13)
f.text(40, 330, "match:901 is gone", "hlt", 15, 700)
# BLMOVE
f.mono(440, 82, "jobs:scoring", "muted", 13)
cellrow(f, 440, 92, [("match:903", 110, "cell"), ("match:902", 110, "cell")], 34, 13)
f.mono(440, 160, "jobs:processing:w3", "muted", 13)
cellrow(f, 440, 170, [("match:901", 110, "cell-new")], 34, 13)
f.text(440, 236, "the job waits in w3's list, but the list", "", 13)
f.text(440, 254, "records no pickup time and no retry count", "", 13)
f.text(440, 330, "you build the reaper and retry counts", "", 15, 700)
# stream
f.mono(840, 82, "jobs:scoring", "muted", 13)
cellrow(f, 840, 92, [("901", 70, "cell-new"), ("902", 70, "cell"), ("903", 70, "cell"), ("…", 50, "cell")], 34, 13)
f.mono(840, 160, "pending entries list", "muted", 13)
cellrow(f, 840, 170, [("901", 60, "cell-new"), ("w3", 50, "cell"), ("idle 75 s", 110, "cell"), ("1 delivery", 100, "cell")], 34, 12)
f.text(840, 236, "the entry stays in the stream, and the", "", 13)
f.text(840, 254, "group records its owner, idle time, and count", "", 13)
f.text(840, 330, "XAUTOCLAIM hands it to another worker", "okt", 15, 700)
f.text(20, 400, "Same moment in all three: w3 took match:901 and crashed before finishing it. Sections 2 to 4 build each design.", "muted", 14)
f.save()

# ------------------------------------------------------------ note 6, figure 4
f = Fig(N6, "04-dead-letter.svg", 1200, 330,
        "Entry 902 fails on every delivery; XAUTOCLAIM passes it between workers and raises its delivery count until the sixth delivery exceeds the limit of 5 and it moves to the dead-letter stream")
f.text(40, 40, "ENTRY match 902, ITS DATA BREAKS THE HANDLER", "band")
owners = ("w3", "w5", "w7", "w5", "w3", "w7")
for i, w in enumerate(owners):
    x = 40 + i * 160
    last = i == 5
    f.rect(x, 60, 130, 64, "box-hl" if last else "box", 8)
    f.text(x + 65, 86, f"{w}: delivery {i + 1}", "hlt" if last else "", 14, 600, "middle")
    f.text(x + 65, 108, "6 > limit 5" if last else "fails", "hlt" if last else "muted", 13, anchor="middle")
    if i < 5:
        f.path(f"M{x + 132},92 H{x + 154}", "ln-grey")
f.text(520, 150, "each arrow: XAUTOCLAIM after 60 s idle, delivery count + 1", "muted", 13, anchor="middle")
f.path("M975,124 V196", "ln-new")
f.rect(560, 200, 610, 50, "box-new", 8)
f.mono(576, 230, 'XADD jobs:scoring:dead * match 902 error "player 17 missing"', "newt", 13)
f.rect(40, 200, 480, 50, "box", 8)
f.mono(56, 230, "XACK jobs:scoring scorers …0123-1", "", 13)
f.path("M556,225 H526", "ln-grey")
f.text(40, 288, "The dead-letter stream keeps the job and the reason for a person to inspect; the XACK removes it from the PEL", "muted", 13)
f.text(40, 308, "and stops the retries. Without it, the job moves from worker to worker every 60 seconds forever.", "muted", 13)
f.save()

# ------------------------------------------------------------ note 7, figure 1
f = Fig(N7, "01-psync.svg", 1200, 420,
        "The primary keeps the last 1 MB of its stream in a backlog; replica A's offset is inside it and gets a partial resync, replica B's is older and gets a full resync")
f.text(40, 44, "PRIMARY'S REPLICATION STREAM (OFFSETS IN BYTES)", "band")
X0, X1 = 60, 1140
f.rect(X0, 70, X1 - X0, 40, "cell", 4)
f.rect(X1 - 300, 70, 300, 40, "cell-new", 4)
f.text(X1 - 150, 95, "backlog: the last 1 MB", "newt", 14, 600, "middle")
f.mono(X0, 132, "0", "muted", 12)
f.mono(X1 - 300, 132, "9,000,000", "muted", 12, anchor="middle")
f.mono(X1, 62, "10,048,576 (now)", "muted", 12, anchor="end")
xa, xb = X1 - 120, X1 - 520
for x, lab, cls in ((xa, "replica A: next offset 9,800,000", "newt"), (xb, "replica B: next offset 8,500,000", "hlt")):
    f.path(f"M{x},176 V116", "ln-new" if cls == "newt" else "ln-hl")
    f.text(x, 196, lab, cls, 13, 600, "middle")
f.rect(640, 230, 520, 150, "box-ok", 10)
f.text(660, 260, "A: offset is in the backlog", "okt", 15, 600)
f.mono(660, 290, "+CONTINUE", "okt", 14, 600)
f.text(660, 318, "The primary sends only the 248,576 missing bytes.", "", 14)
f.text(660, 342, "Takes milliseconds; no fork.", "muted", 13)
f.rect(40, 230, 560, 150, "box-hl", 10)
f.text(60, 260, "B: offset fell out of the backlog", "hlt", 15, 600)
f.mono(60, 290, "+FULLRESYNC", "hlt", 14, 600)
f.text(60, 318, "The primary forks and sends a snapshot of the whole dataset,", "", 14)
f.text(60, 342, "then the writes buffered during the transfer.", "", 14)
f.text(60, 366, "Costs a fork, a full transfer, and a load on the replica.", "muted", 13)
f.save()

# ------------------------------------------------------------ note 7, figure 2
f = Fig(N7, "03-lost-write.svg", 1200, 400,
        "The primary acknowledges ZINCRBY, dies before sending it to the replica, and the promoted replica never has the write")
lanes = [("worker", 90), ("primary", 190), ("replica", 290)]
for name, y in lanes:
    f.text(40, y + 5, name, "", 15, 600)
    f.path(f"M140,{y} H1160", "axis", False)
f.path("M170,90 L270,186", "ln")
f.mono(212, 116, "ZINCRBY … 900 player:42", "", 12)
f.rect(276, 176, 110, 28, "box", 4)
f.mono(331, 195, "9130 → 10030", "", 12, anchor="middle")
f.path("M392,186 L480,94", "ln-grey")
f.mono(300, 150, "reply 10030", "okt", 12, 600)
f.rect(486, 74, 220, 32, "box-ok", 5)
f.text(596, 95, "worker: points saved", "okt", 13, 600, "middle")
f.path("M400,194 L470,250", "ln-dash", False)
f.mono(470, 246, "not sent yet", "muted", 12)
f.text(560, 196, "✕", "hlt", 30, 700, "middle")
f.text(580, 196, "primary dies", "hlt", 14, 600)
f.rect(760, 274, 220, 32, "box-new", 5)
f.text(870, 295, "promoted to primary", "newt", 13, 600, "middle")
f.mono(1000, 295, "player:42 = 9130", "hlt", 13, 600)
f.text(40, 360, "The worker was told the write succeeded. The new primary never received it, so the 900 points are gone.", "", 14)
f.save()

# ------------------------------------------------------------ note 7, figure 3
f = Fig(N7, "04-sentinel-failover.svg", 1200, 470,
        "Three zones each with a Sentinel; the primary in zone a dies, Sentinels elect a leader, and replica 1 is promoted")
zones = [(30, "zone a"), (420, "zone b"), (810, "zone c")]
for x, z in zones:
    f.rect(x, 20, 360, 250, "panel", 12)
    f.text(x + 20, 48, z.upper(), "band")
f.rect(60, 70, 300, 60, "box-hl", 8)
f.text(80, 98, "primary", "hlt", 15, 600)
f.text(80, 118, "host died", "hlt", 13)
f.rect(450, 70, 300, 60, "box-new", 8)
f.text(470, 98, "replica 1 → new primary", "newt", 15, 600)
f.text(470, 118, "largest offset, priority 100", "muted", 13)
f.rect(840, 70, 300, 60, "box", 8)
f.text(860, 98, "replica 2", "", 15, 600)
f.text(860, 118, "repointed to replica 1", "muted", 13)
for i, (x, z) in enumerate(zones):
    f.rect(x + 30, 170, 300, 60, "box-ink" if i == 1 else "box", 8)
    f.text(x + 50, 198, f"Sentinel {i + 1}", "", 15, 600)
    f.text(x + 50, 218, "leader for this failover" if i == 1 else "votes for Sentinel 2", "muted", 13)
f.path("M600,170 V136", "ln-new")
f.path("M750,120 H834", "ln-grey")
steps = ["No reply for down-after-milliseconds: each Sentinel marks the primary subjectively down.",
         "quorum Sentinels agree: objectively down. Sentinel 2 asks for votes and gets 3 of 3 (a majority is 2).",
         "Sentinel 2 picks replica 1 (priority, then largest offset) and sends REPLICAOF NO ONE.",
         "Sentinel 2 points replica 2 at replica 1 and announces the new address.",
         "Clients ask a Sentinel for the primary, reconnect, and check ROLE."]
for i, s in enumerate(steps):
    f.step(44, 306 + i * 32, i + 1)
    f.text(66, 311 + i * 32, s, "", 14)
f.save()

# ------------------------------------------------------------ note 7, figure 4
f = Fig(N7, "05-two-primaries.svg", 1200, 440,
        "A partition isolates the old primary with two app servers while the majority side promotes a replica; both accept writes until the network heals")
f.rect(20, 20, 420, 300, "panel", 12)
f.text(40, 48, "MINORITY SIDE", "band")
f.rect(500, 20, 680, 300, "panel", 12)
f.text(520, 48, "MAJORITY SIDE", "band")
f.path("M470,10 V330", "ln-hl", False)
f.text(470, 350, "partition", "hlt", 13, 600, "middle")
f.rect(50, 70, 360, 60, "box-hl", 8)
f.text(70, 98, "old primary", "hlt", 15, 600)
f.text(70, 118, "still accepts writes, unaware", "hlt", 13)
f.rect(50, 170, 170, 46, "box", 8)
f.text(135, 198, "app servers 1-2", "", 13, anchor="middle")
f.rect(240, 170, 170, 46, "box", 8)
f.text(325, 198, "Sentinel 1", "", 13, anchor="middle")
f.path("M135,170 V136", "ln")
f.mono(50, 250, "HSET session:… writes", "muted", 12)
f.mono(50, 268, "land here", "muted", 12)
f.rect(530, 70, 360, 60, "box-new", 8)
f.text(550, 98, "new primary (was replica 1)", "newt", 15, 600)
f.text(550, 118, "promoted by Sentinels 2 and 3", "muted", 13)
f.rect(530, 170, 200, 46, "box", 8)
f.text(630, 198, "app servers 3-50", "", 13, anchor="middle")
f.rect(750, 170, 200, 46, "box", 8)
f.text(850, 198, "Sentinels 2, 3", "", 13, anchor="middle")
f.path("M630,170 V136", "ln")
f.rect(960, 70, 200, 60, "box", 8)
f.text(980, 98, "replica 2", "", 15, 600)
f.rect(40, 372, 540, 54, "box-hl", 8)
f.text(60, 395, "When the network heals, the old primary becomes a replica", "hlt", 13, 600)
f.text(60, 414, "and discards every write it accepted alone.", "hlt", 13)
f.rect(620, 372, 540, 54, "box-ok", 8)
f.text(640, 395, "min-replicas-to-write 1 + min-replicas-max-lag 10:", "okt", 13, 600)
f.text(640, 414, "the old primary rejects writes about 10 s after losing its replicas.", "okt", 13)
f.save()

N8 = "redis-cluster"

# ------------------------------------------------------------ note 7, figure 2
f = Fig(N7, "02-resync-loop.svg", 1200, 400,
        "During a full resync the primary buffers 2 MB/s of new writes for the replica; the buffer passes the 64 MB soft limit at 32 s and the replica is dropped at 92 s, before a 100 s transfer and load finishes, so it starts over")
PX0, PXS, PY0, PYS = 120, 7.5, 320, 1.0  # x of 0 s, px per s, y of 0 MB, px per MB
def bx(t):
    return PX0 + t * PXS
def by(mb):
    return PY0 - mb * PYS
f.text(40, 40, "THE PRIMARY'S BUFFER FOR ONE REPLICA DURING A FULL RESYNC", "band")
f.rect(bx(32), by(270), (92 - 32) * PXS, 270 * PYS, "wedge", 0)
f.text(bx(62), by(215), "60 s above 64 MB", "hlt", 13, 600, "middle")
f.path(f"M{bx(0)},{by(0)} H{bx(130)}", "axis", False)
f.path(f"M{bx(0)},{by(0)} V{by(270)}", "axis", False)
for t in (0, 30, 60, 90, 120):
    f.path(f"M{bx(t)},{by(0)} V{by(0) + 6}", "axis", False)
    f.mono(bx(t), by(0) + 24, f"{t} s", "muted", 12, anchor="middle")
for mb, lab, cls in ((64, "64 MB soft limit: drop after 60 s above it", "ln-dash"),
                     (256, "256 MB hard limit: drop at once", "ln-dash")):
    f.path(f"M{bx(0)},{by(mb)} H{bx(130)}", cls, False)
    f.text(bx(130) - 4, by(mb) - 8, lab, "muted", 12, anchor="end")
    f.mono(bx(0) - 8, by(mb) + 4, f"{mb}", "muted", 12, anchor="end")
f.mono(bx(0) - 8, by(0) + 4, "0 MB", "muted", 12, anchor="end")
f.path(f"M{bx(0)},{by(0)} L{bx(92)},{by(184)}", "ln-hl", False)
f.path(f"M{bx(92)},{by(184)} V{by(0)}", "ln-hl", False)
f.path(f"M{bx(92)},{by(0)} L{bx(122)},{by(60)}", "ln-dash", False)
f.text(bx(92) + 8, by(184) - 6, "dropped at 92 s", "hlt", 13, 600)
f.text(bx(113), by(0) - 8, "starts over: fork again", "muted", 12)
f.path(f"M{bx(100)},{by(0)} V{by(110)}", "ln-new", False)
f.text(bx(100) + 6, by(110), "transfer + load would", "newt", 12)
f.text(bx(100) + 6, by(110) + 16, "finish at 100 s", "newt", 12)
f.text(40, 384, "The line grows at 2 MB/s, the game's write rate. Raising the limit, or sending the buffer to the replica on a second connection, breaks the loop.",
       "muted", 13)
f.save()

# ------------------------------------------------------------ note 8, figure 1
f = Fig(N8, "01-hash-slots.svg", 1200, 420,
        "Four keys hash to slots 6277, 16257, 4284, and 4284; slots 0-5460 belong to A, 5461-10922 to B, 10923-16383 to C")
X0, X1 = 60, 1140
def sx(slot):
    return X0 + (X1 - X0) * slot / 16384
f.text(40, 40, "16,384 SLOTS, EACH OWNED BY ONE PRIMARY", "band")
owners = [("primary A", 0, 5460), ("primary B", 5461, 10922), ("primary C", 10923, 16383)]
for name, a_, b_ in owners:
    mid = (sx(a_) + sx(b_)) / 2
    f.rect(sx(a_), 84, sx(b_) - sx(a_) - 4, 40, "cell", 4)
    f.text(mid, 109, f"slots {a_}-{b_}", "", 13, anchor="middle")
    f.path(f"M{mid},124 V146", "ln-grey")
    f.rect(mid - 90, 150, 180, 38, "box-ink", 8)
    f.text(mid, 175, name, "", 15, 600, "middle")
for slot_, lab in ((6277, "6277"), (16257, "16257"), (4284, "4284 (two keys)")):
    x = sx(slot_)
    f.path(f"M{x},64 V80", "ln-new")
    f.text(x, 58, lab, "newt", 12, 600, "middle")
f.text(40, 236, "KEY", "band")
f.text(420, 236, "CRC16(key) MOD 16384", "band")
f.text(700, 236, "OWNER", "band")
keys = [("rl:player:42:1005", "6277", "primary B"), ("session:9f2c", "16257", "primary C"),
        ("lb:{2026-11-27}", "4284", "primary A"), ("lb:{2026-11-27}:scored", "4284", "primary A")]
for i, (k, s_, o) in enumerate(keys):
    y = 250 + i * 40
    f.rect(40, y, 300, 32, "box", 5)
    f.mono(56, y + 21, k, "", 13)
    f.path(f"M346,{y + 16} H414", "ln-grey")
    f.rect(420, y, 120, 32, "cell-new", 5)
    f.mono(480, y + 21, f"slot {s_}", "newt", 13, 600, "middle")
    f.path(f"M546,{y + 16} H694", "ln-grey")
    f.text(700, y + 21, o, "", 14, 600)
f.text(860, 351, "Only {2026-11-27} is hashed,", "muted", 13)
f.text(860, 371, "so both keys share slot 4284.", "muted", 13)
f.save()

# ------------------------------------------------------------ note 8, figure 2
f = Fig(N8, "02-moved-ask.svg", 1200, 440,
        "While slot 6277 moves from B to D: a key still on B is served by B, a moved key gets ASK, and after the move every request gets MOVED")
cases = [("Key still on B", [("client", "GET k1", "B"), ("B", "value", "client")], "served by B", "okt"),
         ("Key already copied to D", [("client", "GET k2", "B"), ("B", "-ASK 6277 D", "client"),
                                       ("client", "ASKING + GET k2", "D"), ("D", "value", "client")],
          "one command redirected; map unchanged", "newt"),
         ("Move finished", [("client", "GET k1", "B"), ("B", "-MOVED 6277 D", "client")],
          "client updates its map: 6277 → D", "hlt")]
cols = {"client": 140, "B": 420, "D": 700}
f.text(40, 40, "SLOT 6277 MOVING FROM B TO D", "band")
for name, x in cols.items():
    f.text(x, 70, name if name == "client" else f"primary {name}", "", 14, 600, "middle")
y = 96
for title, msgs, out, cls in cases:
    f.text(840, y + 14, title, "", 14, 600)
    f.text(840, y + 34, out, cls, 13)
    for a, lab, b in msgs:
        xa, xb = cols[a], cols[b]
        f.path(f"M{xa},{y} H{xb + (-6 if xb > xa else 6)}", "ln" if a == "client" else "ln-grey")
        lx = 560 if (a == "D" or b == "D") else (xa + xb) / 2
        f.mono(lx, y - 6, lab, "hlt" if "MOVED" in lab else ("newt" if ("ASK" in lab) else ""), 12, anchor="middle")
        y += 26
    y += 34
for x in cols.values():
    f.path(f"M{x},80 V{y - 30}", "life", False)
f.save()

# ------------------------------------------------------------ note 8, figure 3
f = Fig(N8, "03-cluster-failover.svg", 1200, 420,
        "Cluster failover: B is cut off at 0 s, accepts writes until 15 s, A and C mark it failed, and replica B1 wins the vote and takes B's slots")
X0, PX = 220, 48  # px per second
lanes = [("A and C", "majority side", 90), ("B1", "replica of B", 190), ("B", "cut off", 290)]
for name, sub, y in lanes:
    f.text(30, y + 4, name, "", 15, 600)
    f.text(30, y + 22, sub, "muted", 12)
    f.path(f"M{X0},{y} H{X0 + 19 * PX}", "axis", False)
for t in (0, 5, 10, 15, 19):
    f.text(X0 + t * PX, 350, f"{t} s", "muted", 12, anchor="middle")
f.path(f"M{X0},60 V330", "ln-dash", False)
f.text(X0 + 6, 56, "partition", "", 13, 600)
f.rect(X0 + 15 * PX - 60, 76, 120, 28, "box", 4)
f.text(X0 + 15 * PX, 95, "mark B failed", "", 12, anchor="middle")
f.rect(X0 + 15.8 * PX, 176, 70, 28, "box", 4)
f.text(X0 + 15.8 * PX + 35, 195, "ask votes", "", 12, anchor="middle")
f.path(f"M{X0 + 15 * PX},104 V170", "ln-grey")
f.rect(X0 + 17.2 * PX, 176, 150, 28, "box-new", 4)
f.text(X0 + 17.2 * PX + 75, 195, "owns B's slots", "newt", 12, 600, "middle")
f.rect(X0, 278, 15 * PX, 24, "box-hl", 3)
f.text(X0 + 7.5 * PX, 295, "accepts writes that will be lost", "hlt", 13, 600, "middle")
f.rect(X0 + 15 * PX, 278, 4 * PX, 24, "cell", 3)
f.mono(X0 + 17 * PX, 295, "CLUSTERDOWN", "muted", 12, anchor="middle")
f.text(30, 396, "Both waits are cluster-node-timeout (15 s): the majority's wait before marking B failed, and B's wait before it stops taking writes.", "muted", 13)
f.save()

# ------------------------------------------------------------ note 8, figure 4
f = Fig(N8, "04-partitioned-leaderboard.svg", 1200, 350,
        "Regional boards on three primaries; the global top 3 is a merge of each region's top 3, and a global rank sums ZCOUNT across regions")
regions = [("lb:eu:2026-11-27", [("player:7", 12400), ("player:91", 11800), ("player:42", 10030)], 2),
           ("lb:na:2026-11-27", [("player:15", 13100), ("player:8", 10900), ("player:60", 9950)], 1),
           ("lb:as:2026-11-27", [("player:33", 11200), ("player:4", 9700), ("player:21", 9600)], 0)]
for i, (k, rows, above) in enumerate(regions):
    x = 40 + i * 300
    f.mono(x, 44, k, "", 13, 600)
    f.text(x, 64, ["on primary A", "on primary B", "on primary C"][i], "muted", 12)
    for j, (m, s) in enumerate(rows):
        y = 78 + j * 40
        cls = "box-new" if m == "player:42" else "box"
        f.rect(x, y, 270, 32, cls, 5)
        f.mono(x + 12, y + 21, m, "newt" if m == "player:42" else "", 13)
        f.mono(x + 258, y + 21, str(s), "muted", 13, anchor="end")
    f.mono(x, 220, f"ZCOUNT ({10030} +inf → {above}", "hlt", 13)
f.rect(940, 78, 220, 112, "box-ok", 8)
f.text(956, 102, "global top 3", "okt", 14, 600)
for j, (m, s) in enumerate([("player:15", 13100), ("player:7", 12400), ("player:91", 11800)]):
    f.mono(956, 126 + j * 20, f"{j + 1}. {m}  {s}", "", 13)
f.path("M910,134 H934", "ln-grey")
f.text(40, 272, "Global top 3: merge the three regional top-3 lists and keep the 3 highest. Any global top-3 player is in their region's top 3.", "", 14)
f.text(40, 300, "Global rank of player:42 (10030): 1 + (2 + 1 + 0) players above = rank 4.", "", 14)
f.text(40, 328, "One ZCOUNT per region, each O(log N). The (10030 bound excludes 10030 itself.", "muted", 13)
f.save()

N9 = "redis-in-a-system-design"

# ------------------------------------------------------------ note 9, figure 1
f = Fig(N9, "01-fencing-token.svg", 1200, 430,
        "Worker 1 pauses holding token 33, worker 2 pays with token 34, and the payment service rejects worker 1's late payment with 33")
X0, PX = 230, 90
lanes = [("worker 1", 90), ("lock service", 170), ("worker 2", 250), ("payment service", 330)]
for name, y in lanes:
    f.text(30, y + 5, name, "", 15, 600)
    f.path(f"M{X0 - 20},{y} H{X0 + 10 * PX}", "axis", False)
for t in (0, 5, 10):
    f.text(X0 + t * PX, 372, f"{t} s", "muted", 12, anchor="middle")
f.path(f"M{X0 + 0.2 * PX},166 L{X0 + 0.2 * PX},96", "ln-grey")
f.mono(X0 + 0.3 * PX, 136, "lock, token 33", "", 12)
f.rect(X0 + 0.6 * PX, 78, 7.6 * PX, 24, "box-hl", 3)
f.text(X0 + 4.4 * PX, 95, "paused: garbage collection, 8 s", "hlt", 13, 600, "middle")
f.path(f"M{X0 + 5 * PX},150 V190", "ln-dash", False)
f.text(X0 + 5 * PX, 210, "lease expires at 5 s", "muted", 12, anchor="middle")
f.path(f"M{X0 + 5.6 * PX},176 L{X0 + 5.6 * PX},244", "ln-grey")
f.mono(X0 + 5.7 * PX, 226, "lock, token 34", "", 12)
f.path(f"M{X0 + 6.4 * PX},256 L{X0 + 6.4 * PX},324", "ln")
f.mono(X0 + 6.5 * PX, 300, "pay, token 34", "", 12)
f.rect(X0 + 6.1 * PX, 336, 150, 26, "box-ok", 4)
f.text(X0 + 6.1 * PX + 75, 354, "paid; highest = 34", "okt", 12, 600, "middle")
f.path(f"M{X0 + 8.4 * PX},96 L{X0 + 8.9 * PX},324", "ln-hl")
f.mono(X0 + 8.75 * PX, 150, "pay, token 33", "hlt", 12, 600)
f.rect(X0 + 8.3 * PX, 336, 190, 26, "box-hl", 4)
f.text(X0 + 8.3 * PX + 95, 354, "rejected: 33 < 34", "hlt", 12, 600, "middle")
f.text(30, 410, "The payment service, not the lock, stops the second payment. The token must come from a store that never reuses a number.", "muted", 13)
f.save()

# ------------------------------------------------------------ note 9, figure 2
f = Fig(N9, "02-two-regions.svg", 1200, 470,
        "EU and US regions each run app servers, a Redis cache cluster, a Redis state cluster, and a change-log consumer; the database is shared across regions")
for px, name, players in ((20, "EU REGION", "players with home region EU"), (620, "US REGION", "players with home region US")):
    f.rect(px, 20, 560, 330, "panel", 12)
    f.text(px + 20, 48, name, "band")
    f.rect(px + 20, 64, 520, 40, "box", 8)
    f.text(px + 280, 89, players, "muted", 13, anchor="middle")
    f.rect(px + 20, 124, 520, 40, "box-ink", 8)
    f.text(px + 280, 149, "app servers", "", 14, 600, "middle")
    f.path(f"M{px + 280},104 V118", "ln-grey")
    f.rect(px + 20, 196, 250, 56, "box-new", 8)
    f.text(px + 36, 220, "Redis cache cluster", "newt", 14, 600)
    f.text(px + 36, 240, "profiles · allkeys-lfu", "muted", 12)
    f.rect(px + 290, 196, 250, 56, "box", 8)
    f.text(px + 306, 220, "Redis state cluster", "", 14, 600)
    f.text(px + 306, 240, "sessions, limits · noeviction", "muted", 12)
    f.path(f"M{px + 145},164 V190", "ln-grey")
    f.path(f"M{px + 415},164 V190", "ln-grey")
    f.rect(px + 20, 282, 250, 50, "box", 8)
    f.text(px + 36, 312, "change-log consumer", "", 13, 600)
    f.path(f"M{px + 145},282 V258", "ln-hl")
    f.text(px + 160, 272, "DEL changed keys", "hlt", 12, 600)
f.rect(300, 384, 600, 60, "box-ink", 10)
f.text(600, 410, "database: the source of truth", "", 15, 600, "middle")
f.text(600, 430, "replicated across regions by the database itself", "muted", 12, anchor="middle")
f.path("M298,414 H165 V338", "ln-grey")
f.path("M600,382 V360 H765 V338", "ln-grey")
f.text(176, 372, "reads the change log", "muted", 12)
f.save()


# ------------------------------------------------------------ note 1, figure 1: the type ring
def type_ring():
    """Every type on a ring, grouped by what it stores; commands fan outward."""
    import math
    from html import escape
    W, H = 2300, 1570
    CX, CY = 1150, 720
    RX, RY = 420, 320          # node ring
    AX, AY = 610, 500          # card anchor ellipse
    NR = 56                    # node radius
    LH = 27                    # card line height
    MONO = 'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace'
    SANS = 'ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif'
    MS, GS = 14, 12.5          # mono / gloss size
    MW = 0.602 * MS            # mono char width
    GW = 0.52 * GS             # approx sans char width

    # (name, tag, kind, [(cmd, args, gloss, trap)])
    # kind: core | on | new
    FAMILIES = [
      ("VALUES AS BYTES", [
        ("string", "core", "core", [
          ("SET", "k v EX 60 NX", "write; TTL; only if absent", 0),
          ("GET", "k", "read", 0),
          ("MGET", "k1 k2", "read many", 0),
          ("INCRBY", "k 5", "atomic add, new value", 0),
        ]),
        ("bitmap", "inside a string", "on", [
          ("SETBIT", "k 7 1", "set bit 7, old bit back", 0),
          ("GETBIT", "k 7", "read one bit", 0),
          ("BITCOUNT", "k", "count 1 bits", 0),
          ("BITOP", "AND dst k1 k2", "combine bitmaps", 0),
          ("BITFIELD", "k INCRBY u8 #0 1", "packed small counters", 0),
        ]),
        ("HyperLogLog", "inside a string", "on", [
          ("PFADD", "k a b", "add; 1 if estimate moved", 0),
          ("PFCOUNT", "k1 k2", "distinct count, 0.81% error", 0),
          ("PFMERGE", "dst k1 k2", "union", 0),
        ]),
      ]),
      ("RECORDS", [
        ("hash", "core", "core", [
          ("HSET", "k f v f2 v2", "set fields, count new", 0),
          ("HGET", "k f", "one field", 0),
          ("HMGET", "k f1 f2", "some fields", 0),
          ("HINCRBY", "k f 1", "field, then n", 0),
          ("HDEL", "k f", "remove field", 0),
          ("HEXPIRE", "k 60 FIELDS 1 f", "TTL per field, 7.4+", 0),
          ("HGETALL", "k", "every field, O(N)", 1),
        ]),
        ("JSON", "Redis 8.0", "new", [
          ("JSON.SET", "k $ '{\"n\":1}'", "write at a path", 0),
          ("JSON.GET", "k $.n", "read a path", 0),
          ("JSON.NUMINCRBY", "k $.n 1", "add to a number", 0),
          ("JSON.ARRAPPEND", "k $.tags '\"x\"'", "push into an array", 0),
          ("JSON.DEL", "k $.n", "remove a path", 0),
        ]),
      ]),
      ("SEQUENCES", [
        ("list", "core", "core", [
          ("LPUSH", "k v", "push left, new length", 0),
          ("RPOP", "k", "pop right (FIFO)", 0),
          ("BRPOP", "k 0", "wait for an item", 0),
          ("LMOVE", "src dst RIGHT LEFT", "pop + push in one step", 0),
          ("LTRIM", "k 0 99", "keep first 100", 0),
          ("LLEN", "k", "length", 0),
          ("LRANGE", "k 0 -1", "whole list, O(N)", 1),
        ]),
        ("array", "Redis 8.8", "new", [
          ("ARSET", "k 0 a b", "set from index 0 on", 0),
          ("ARGET", "k 5", "one index; nil if unset", 0),
          ("ARMSET", "k 0 a 900 b", "scattered indexes", 0),
          ("ARINSERT", "k a b", "write at the cursor", 0),
        ]),
        ("stream", "core, 5.0", "core", [
          ("XADD", "k * f v", "append, server assigns ID", 0),
          ("XRANGE", "k - + COUNT 10", "read by ID range", 0),
          ("XREAD", "BLOCK 0 STREAMS k $", "wait for new entries", 0),
          ("XGROUP", "CREATE k g $ MKSTREAM", "make consumer group", 0),
          ("XREADGROUP", "GROUP g c STREAMS k >", "> = never delivered", 1),
          ("XACK", "k g id", "done; leaves pending list", 0),
        ]),
        ("time series", "Redis 8.0", "new", [
          ("TS.CREATE", "k RETENTION 86400000", "keep 1 day (ms)", 0),
          ("TS.ADD", "k * 21.5", "sample at now", 0),
          ("TS.GET", "k", "latest sample", 0),
          ("TS.RANGE", "k - + AGGREGATION avg 60000", "1-minute averages", 0),
          ("TS.MRANGE", "- + FILTER room=a", "many series by label", 0),
        ]),
      ]),
      ("MEMBERSHIP", [
        ("set", "core", "core", [
          ("SADD", "k m", "add, 1 if new", 0),
          ("SREM", "k m", "remove", 0),
          ("SISMEMBER", "k m", "test, 1 or 0", 0),
          ("SCARD", "k", "size (CARD, not LEN)", 0),
          ("SINTER", "k1 k2", "common members", 0),
          ("SMEMBERS", "k", "every member, O(N)", 1),
        ]),
        ("probabilistic", "Redis 8.0", "new", [
          ("BF.RESERVE", "k 0.01 1000000", "error rate, capacity", 0),
          ("BF.ADD", "k x", "Bloom filter add", 0),
          ("BF.EXISTS", "k x", "maybe yes, surely no", 0),
          ("CF.DEL", "k x", "cuckoo filter can delete", 0),
          ("CMS.INCRBY", "k x 1", "frequency estimate", 0),
          ("TOPK.ADD", "k x", "track heavy hitters", 0),
        ]),
      ]),
      ("RANKED", [
        ("sorted set", "core", "core", [
          ("ZADD", "k 100 m", "score first", 1),
          ("ZINCRBY", "k 5 m", "n, then member", 0),
          ("ZSCORE", "k m", "read score", 0),
          ("ZREVRANK", "k m", "rank from the top", 0),
          ("ZRANGE", "k 0 9 REV WITHSCORES", "top 10", 0),
          ("ZRANGE", "k 100 200 BYSCORE", "by score range", 0),
          ("ZREM", "k m", "remove", 0),
        ]),
        ("geo", "inside a sorted set", "on", [
          ("GEOADD", "k lon lat m", "longitude first", 1),
          ("GEOSEARCH", "k FROMMEMBER m BYRADIUS 5 km ASC", "nearby, closest first", 0),
          ("GEOSEARCH", "k FROMLONLAT lon lat BYBOX 4 2 km", "inside a box", 0),
          ("GEODIST", "k m1 m2 km", "distance", 0),
          ("GEOPOS", "k m", "coordinates back", 0),
          ("GEOHASH", "k m", "geohash string", 0),
        ]),
        ("vector set", "Redis 8.0", "new", [
          ("VADD", "k VALUES 3 0.1 0.2 0.3 m", "add embedding", 0),
          ("VSIM", "k ELE m COUNT 10", "10 most similar to m", 0),
          ("VSIM", "k VALUES 3 0.1 0.2 0.3 WITHSCORES", "similar to a vector", 0),
          ("VREM", "k m", "remove", 0),
          ("VCARD", "k", "size", 0),
        ]),
      ]),
    ]

    GENERIC = [
      ("TYPE", "k", "which type"),
      ("EXISTS", "k", "1 or 0"),
      ("DEL", "k", "remove (UNLINK: in background)"),
      ("EXPIRE", "k 60", "TTL in seconds"),
      ("TTL", "k", "-1 none, -2 missing"),
      ("SCAN", "0 MATCH user:* COUNT 100", "iterate keys"),
    ]

    INK, MUTED, FAINT = "#1f2933", "#5b6573", "#c9ced6"
    BLUE, BLUE_BG, ORANGE = "#3b6fd8", "#e3ecfb", "#c8741f"
    CARD_BG = "#f4f6fa"

    out = []
    def add(s): out.append(s)

    # ---- angles: families separated by a gap
    GAP = 0.7
    n_nodes = sum(len(f[1]) for f in FAMILIES)
    unit = 360 / (n_nodes + GAP * len(FAMILIES))
    a = -90 - unit * 1.0 - 0.5 * GAP * unit + 8     # string family around the top
    nodes, fam_spans = [], []
    for fname, types in FAMILIES:
        a += GAP * unit / 2
        start = a
        for t in types:
            nodes.append((a + unit / 2, fname, t))
            a += unit
        fam_spans.append((fname, start, a))
        a += GAP * unit / 2

    def ell(ang, rx, ry):
        r = math.radians(ang)
        return CX + rx * math.cos(r), CY + ry * math.sin(r)

    # ---- cards
    cards = []
    for ang, fname, (name, tag, kind, cmds) in nodes:
        sw = max(len(c) + 1 + len(ar) for c, ar, g, t in cmds) * MW
        gw = max(len(g) for c, ar, g, t in cmds) * GW
        w = 16 + sw + 22 + gw + 16
        h = len(cmds) * LH + 14
        ax, ay = ell(ang, AX, AY)
        right = math.cos(math.radians(ang)) >= 0
        x = ax if right else ax - w
        y = ay + math.sin(math.radians(ang)) * h / 2 - h / 2
        cards.append(dict(ang=ang, name=name, tag=tag, kind=kind, cmds=cmds,
                          sw=sw, w=w, h=h, x=x, y=y, right=right))

    # de-collide per side: push apart vertically, away from the horizontal axis
    for side in (True, False):
        cs = sorted([c for c in cards if c["right"] == side], key=lambda c: c["y"])
        for _ in range(200):
            moved = False
            for i in range(len(cs) - 1):
                a1, b1 = cs[i], cs[i + 1]
                ox = min(a1["x"] + a1["w"], b1["x"] + b1["w"]) - max(a1["x"], b1["x"])
                over = a1["y"] + a1["h"] + 22 - b1["y"]
                if ox > 0 and over > 0:
                    a1["y"] -= over / 2; b1["y"] += over / 2; moved = True
            if not moved:
                break

    # ---- draw
    add(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="Redis data types on a ring in five groups, each with its commands fanning outward; commands for any key in the centre" xml:space="preserve" font-family=\'{SANS}\'>')
    add('<style>text { white-space: pre }</style>')
    add(f'<rect width="{W}" height="{H}" fill="#ffffff"/>')

    # ring + family arcs
    add(f'<ellipse cx="{CX}" cy="{CY}" rx="{RX}" ry="{RY}" fill="none" stroke="{FAINT}" stroke-width="2"/>')
    for fname, s, e in fam_spans:
        pts = [ell(s + (e - s) * i / 40, RX, RY) for i in range(41)]
        d = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        add(f'<path d="{d}" fill="none" stroke="#8a96a3" stroke-width="7" stroke-linecap="round"/>')
        lx, ly = ell((s + e) / 2, RX - 105, RY - 80)
        add(f'<text x="{lx:.1f}" y="{ly + 5:.1f}" text-anchor="middle" font-size="13" font-weight="700" letter-spacing="1.5" fill="{MUTED}">{fname}</text>')

    # center: any key
    bw, bh = 380, 230
    bx, by = CX - bw / 2, CY - bh / 2
    add(f'<rect x="{bx}" y="{by}" width="{bw}" height="{bh}" rx="14" fill="{CARD_BG}" stroke="{FAINT}"/>')
    add(f'<text x="{CX}" y="{by + 32}" text-anchor="middle" font-size="15" font-weight="700" letter-spacing="1.5" fill="{INK}">ANY KEY</text>')
    for i, (c, ar, g) in enumerate(GENERIC):
        yy = by + 64 + i * 27
        add(f'<text x="{bx + 20}" y="{yy}" font-family=\'{MONO}\' font-size="{MS}"><tspan font-weight="700" fill="{INK}">{c}</tspan><tspan fill="{MUTED}"> {escape(ar)}</tspan></text>')
        add(f'<text x="{bx + bw - 18}" y="{yy}" text-anchor="end" font-size="{GS}" fill="{MUTED}">{escape(g)}</text>')

    # fans, then cards, then nodes on top
    for c in cards:
        nx, ny = ell(c["ang"], RX, RY)
        c["nx"], c["ny"] = nx, ny
        ex = c["x"] if c["right"] else c["x"] + c["w"]
        col = BLUE if c["kind"] == "new" else "#9aa5b1"
        for i, cmd in enumerate(c["cmds"]):
            ey = c["y"] + 7 + LH * i + LH / 2
            dx, dy = ex - nx, ey - ny
            L = math.hypot(dx, dy)
            sx, sy = nx + dx / L * NR, ny + dy / L * NR
            rdx, rdy = math.cos(math.radians(c["ang"])), math.sin(math.radians(c["ang"]))
            c1 = (sx + rdx * 90, sy + rdy * 90)
            k = -1 if c["right"] else 1
            c2 = (ex + k * 70, ey)
            add(f'<path d="M{sx:.1f},{sy:.1f} C{c1[0]:.1f},{c1[1]:.1f} {c2[0]:.1f},{c2[1]:.1f} {ex:.1f},{ey:.1f}" fill="none" stroke="{col}" stroke-width="1.3" opacity="0.75"/>')
            add(f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="2.6" fill="{col}"/>')

    for c in cards:
        stroke = BLUE if c["kind"] == "new" else FAINT
        add(f'<rect x="{c["x"]:.1f}" y="{c["y"]:.1f}" width="{c["w"]:.1f}" height="{c["h"]:.1f}" rx="10" fill="{CARD_BG}" stroke="{stroke}" stroke-width="1"/>')
        for i, (cmd, ar, g, trap) in enumerate(c["cmds"]):
            yy = c["y"] + 7 + LH * i + LH / 2 + 5
            cc = ORANGE if trap else (BLUE if c["kind"] == "new" else INK)
            gc = ORANGE if trap else MUTED
            add(f'<text x="{c["x"] + 16:.1f}" y="{yy:.1f}" font-family=\'{MONO}\' font-size="{MS}"><tspan font-weight="700" fill="{cc}">{escape(cmd)}</tspan><tspan fill="{MUTED}"> {escape(ar)}</tspan></text>')
            add(f'<text x="{c["x"] + 16 + c["sw"] + 22:.1f}" y="{yy:.1f}" font-size="{GS}" fill="{gc}">{escape(g)}</text>')

    for c in cards:
        nx, ny = c["nx"], c["ny"]
        if c["kind"] == "new":
            add(f'<circle cx="{nx:.1f}" cy="{ny:.1f}" r="{NR}" fill="{BLUE_BG}" stroke="{BLUE}" stroke-width="2.5"/>')
        elif c["kind"] == "on":
            add(f'<circle cx="{nx:.1f}" cy="{ny:.1f}" r="{NR}" fill="#ffffff" stroke="{INK}" stroke-width="2" stroke-dasharray="6 4"/>')
        else:
            add(f'<circle cx="{nx:.1f}" cy="{ny:.1f}" r="{NR}" fill="#ffffff" stroke="{INK}" stroke-width="2.5"/>')
        words = c["name"].split(" ") if len(c["name"]) > 11 else [c["name"]]
        if c["name"] == "HyperLogLog":
            words = ["Hyper", "LogLog"]
        fs = 16
        for j, wd in enumerate(words):
            yy = ny - 4 + (j - (len(words) - 1) / 2) * 18
            add(f'<text x="{nx:.1f}" y="{yy:.1f}" text-anchor="middle" font-size="{fs}" font-weight="700" fill="{INK}">{escape(wd)}</text>')
        tag = c["tag"]
        tl = tag.split(" ", 1) if tag.startswith("inside") else [tag]
        if tag.startswith("inside"):
            tl = ["inside a", tag.split(" ", 2)[2]]
        for j, t in enumerate(tl):
            yy = ny + 6 + (len(words) - 1) * 9 + 14 + j * 13
            add(f'<text x="{nx:.1f}" y="{yy:.1f}" text-anchor="middle" font-size="11" fill="{BLUE if c["kind"]=="new" else MUTED}">{escape(t)}</text>')

    # legend
    lx, ly = 60, H - 95
    items = [
        ("core", "built-in type"),
        ("on", "stored inside another type (TYPE says string / zset)"),
        ("new", "added to Redis Open Source in 8.0 or later; the tag gives the version"),
    ]
    for i, (k, label) in enumerate(items):
        x = lx + i * 560
        if k == "new":
            add(f'<circle cx="{x + 14}" cy="{ly}" r="13" fill="{BLUE_BG}" stroke="{BLUE}" stroke-width="2.5"/>')
        elif k == "on":
            add(f'<circle cx="{x + 14}" cy="{ly}" r="13" fill="#fff" stroke="{INK}" stroke-width="2" stroke-dasharray="5 3"/>')
        else:
            add(f'<circle cx="{x + 14}" cy="{ly}" r="13" fill="#fff" stroke="{INK}" stroke-width="2.5"/>')
        add(f'<text x="{x + 38}" y="{ly + 5}" font-size="15" fill="{INK}">{escape(label)}</text>')
    add(f'<text x="{lx}" y="{ly + 46}" font-size="15" fill="{ORANGE}" font-weight="700">orange</text>')
    add(f'<text x="{lx + 64}" y="{ly + 46}" font-size="15" fill="{INK}">= the trap to remember: argument order, a read that grows with size, or a special ID</text>')

    add('</svg>')
    path = os.path.join(ROOT, N1, "01-type-ring.svg")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(out) + "\n")
    print(path)


type_ring()
