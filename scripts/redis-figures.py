"""Figures for the Redis series in markdown/system-design/04-storage/redis/.

Uses the classes and colours of scripts/lsm-trees-figures.py: grey for parts the
reader already knows, blue for the part a figure adds, orange for a cost or a
failure, green for a good outcome.

Usage: python3 scripts/redis-figures.py markdown/system-design/04-storage/redis/assets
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

# ------------------------------------------------------------ note 2, figure 1
f = Fig(N2, "01-two-increments.svg", 1200, 500,
        "Two INCR commands from servers 7 and 31 give 10; GET then SET from both servers gives 9 and loses one increment")
panels = [(30, "GET, then SET in app code"), (615, "INCR on the server")]
for px, title in panels:
    f.rect(px, 20, 555, 460, "panel", 12)
    f.text(px + 20, 52, title, "", 17, 600)
    f.mono(px + 20, 76, "rl:player:42:1005 starts at 8", "muted", 13)
    cols = (px + 85, px + 277, px + 470)
    for cx, lab in zip(cols, ("server 7", "Redis main thread", "server 31")):
        f.text(cx, 112, lab, "", 14, 600, "middle")
        f.path(f"M{cx},122 V{400}", "life", False)
    f.text(px + 20, 140, "time", "muted", 12)
    f.path(f"M{px + 30},148 V200", "ln-dash")


def call(f, px, y, from_left, cmd, effect, reply, cls="box", tcls=""):
    left, mid, right = px + 85, px + 277, px + 470
    f.rect(mid - 80, y - 20, 160, 40, cls, 8)
    f.mono(mid, y + 5, effect, tcls, 14, anchor="middle")
    if from_left:
        f.path(f"M{left},{y} H{mid - 86}", "ln")
        f.mono((left + mid - 80) / 2, y - 8, cmd, "", 13, anchor="middle")
        f.mono(left + 6, y + 22, reply, "muted", 13)
    else:
        f.path(f"M{right},{y} H{mid + 86}", "ln")
        f.mono((right + mid + 80) / 2, y - 8, cmd, "", 13, anchor="middle")
        f.mono(right - 6, y + 22, reply, "muted", 13, anchor="end")


call(f, 30, 170, True, "GET", "read 8", "reply 8")
call(f, 30, 230, False, "GET", "read 8", "reply 8")
call(f, 30, 290, True, "SET 9", "write 9", "OK")
call(f, 30, 350, False, "SET 9", "write 9 again", "OK", "box-hl", "hlt")
f.rect(60, 418, 495, 44, "box-hl", 8)
f.text(307, 446, "Counter is 9 after two answers: one increment lost.", "hlt", 15, 600, "middle")

call(f, 615, 180, True, "INCR", "8 → 9", "reply 9")
call(f, 615, 260, False, "INCR", "9 → 10", "reply 10")
f.rect(645, 418, 495, 44, "box-ok", 8)
f.text(892, 446, "Counter is 10 after two answers.", "okt", 15, 600, "middle")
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
f = Fig(N3, "02-incremental-rehash.svg", 1200, 520,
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
f = Fig(N3, "03-listpack.svg", 1200, 330,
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
f = Fig(N3, "04-skiplist.svg", 1200, 540,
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
