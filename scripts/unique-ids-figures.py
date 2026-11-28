"""Figures for markdown/system-design/05-scaling-data/06-unique-id-generation.md.

Same palette as scripts/counters-figures.py: grey for existing parts,
orange for a cost or a failure, green for the fix or the answer.

Usage: python3 scripts/unique-ids-figures.py markdown/system-design/05-scaling-data/assets/unique-id-generation
"""
import os
import sys

ROOT = sys.argv[1]

INK = "#1f2430"
MUTE = "#8b919c"
CELL = "#f2f4f7"
HL = "#c98a12"
HL_FILL = "#fbf0dc"
OK = "#2c7a5b"
OK_FILL = "#dcefe5"
RULE = "#d9dde3"
PANEL = "#fafbfc"
BLUE = "#3f6fb5"
BLUE_FILL = "#e3ecf8"

STYLE = f"""<style>
  text {{ font-family: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; fill: {INK}; white-space: pre; }}
  .t {{ font-size: 21px; font-weight: 600; }}
  .h {{ font-size: 18px; font-weight: 600; }}
  .l {{ font-size: 17px; }}
  .s {{ font-size: 15px; fill: {MUTE}; }}
  .m {{ font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 16px; }}
  .ms {{ font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 14px; fill: {MUTE}; }}
</style>"""


class Svg:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.out = [
            '<defs>'
            f'<marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="{INK}"/></marker>'
            f'<marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="{HL}"/></marker>'
            f'<marker id="ao" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="{OK}"/></marker>'
            '</defs>'
        ]

    def text(self, x, y, s, cls="l", anchor="start", fill=None, weight=None):
        style = []
        if fill:
            style.append(f"fill:{fill}")
        if weight:
            style.append(f"font-weight:{weight}")
        st = f' style="{";".join(style)}"' if style else ""
        s = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        self.out.append(f'<text class="{cls}" x="{x}" y="{y}" text-anchor="{anchor}"{st}>{s}</text>')

    def rect(self, x, y, w, h, fill=CELL, stroke="none", sw=1.5, rx=8, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}/>')

    def line(self, x1, y1, x2, y2, stroke=RULE, sw=1.5, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.out.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{stroke}" stroke-width="{sw}"{d}/>')

    def poly(self, pts, stroke=INK, sw=2.5, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        p = " ".join(f"{x},{y}" for x, y in pts)
        self.out.append(f'<polyline points="{p}" fill="none" stroke="{stroke}" stroke-width="{sw}"{d}/>')

    def circle(self, x, y, r, fill=INK, stroke="none"):
        self.out.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{fill}" stroke="{stroke}" stroke-width="2"/>')

    def arrow(self, pts, color=INK, dash=None):
        marker = {INK: "a", HL: "ah", OK: "ao"}[color]
        d = f' stroke-dasharray="{dash}"' if dash else ""
        p = " ".join(f"{x},{y}" for x, y in pts)
        self.out.append(f'<polyline points="{p}" fill="none" stroke="{color}" stroke-width="2"{d} marker-end="url(#{marker})"/>')

    def box(self, x, y, w, h, title, lines=(), fill=PANEL, stroke=RULE, title_fill=INK, sw=1.5):
        self.rect(x, y, w, h, fill, stroke, sw)
        self.text(x + 16, y + 30, title, "h", fill=title_fill)
        for i, ln in enumerate(lines):
            self.text(x + 16, y + 58 + i * 24, ln, "m")

    def save(self, name):
        body = "\n".join(self.out)
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" '
               f'width="{self.w}" height="{self.h}" xml:space="preserve">\n{STYLE}\n'
               f'<rect width="{self.w}" height="{self.h}" fill="#ffffff"/>\n{body}\n</svg>\n')
        with open(os.path.join(ROOT, name), "w") as f:
            f.write(svg)


def fig_commit_order():
    s = Svg(1200, 520)
    s.text(40, 50, "Posts 101 and 102: the sequence hands out IDs in one order, and transactions commit in another", "t")

    def x(ms):
        return 260 + ms * 2.1

    # time axis
    s.line(x(0), 410, x(420), 410, MUTE, 1.5)
    for ms in (0, 100, 200, 300, 400):
        s.line(x(ms), 404, x(ms), 416, MUTE, 1.5)
        s.text(x(ms), 438, f"09:30:00.{ms:03d}", "ms", "middle")
    s.text(x(420), 400, "time", "s", "end")

    lanes = [(130, "T1: post with photos"), (220, "T2: text post"), (320, "Search indexer")]
    for y, label in lanes:
        s.text(40, y + 6, label, "h")
        s.line(x(0), y, x(420), y, RULE, 1)

    # T1
    s.rect(x(0), 116, x(300) - x(0), 28, CELL, RULE, 1.5, 6)
    s.text(x(0) + 10, 136, "nextval → 101, uploads photo rows", "ms")
    s.rect(x(300) - 4, 112, 8, 36, HL, "none", 0, 2)
    s.text(x(300) + 10, 106, "COMMIT 101 at .300", "m", fill=HL)

    # T2
    s.rect(x(20), 206, x(60) - x(20), 28, CELL, RULE, 1.5, 6)
    s.text(x(20), 196, "nextval → 102", "ms")
    s.rect(x(60) - 4, 202, 8, 36, OK, "none", 0, 2)
    s.text(x(60) + 12, 226, "COMMIT 102 at .060", "m", fill=OK)

    # indexer polls
    for ms, q, r in ((100, "post_id > 100", "sees 102, cursor = 102"), (400, "post_id > 102", "sees nothing")):
        s.circle(x(ms), 320, 7, INK)
        s.text(x(ms), 348, q, "m", "middle")
        s.text(x(ms), 370, r, "ms", "middle")
    s.arrow([(x(300), 150), (x(300), 300)], HL, "5 4")
    s.text(x(300) + 10, 280, "101 becomes visible here,", "s")
    s.text(x(300) + 10, 298, "below the cursor", "s")

    s.line(40, 462, 1160, 462)
    s.text(40, 496, "The indexer saw 102 before 101 existed for any reader. Its cursor moved past 101, so no later poll returns it.", "l")
    s.save("01-allocation-vs-commit-order.svg")


def fig_blocks():
    s = Svg(1200, 600)
    s.text(40, 50, "Two post servers take blocks of 1,000 IDs from one allocator row", "t")

    # allocator panel
    s.rect(40, 80, 470, 330, PANEL, RULE, 1.5)
    s.text(60, 114, "Allocator database: table id_blocks", "h")
    s.rect(60, 132, 430, 34, CELL, "none", 0, 4)
    s.text(76, 155, "name   next_id", "m", weight=600)
    s.text(76, 190, "post   2001     before any server starts", "m")
    s.line(60, 206, 490, 206)
    rows = [
        ("A", "2001 → 3001", "returns 2001-3000"),
        ("B", "3001 → 4001", "returns 3001-4000"),
        ("A", "4001 → 5001", "returns 4001-5000, A's next block"),
    ]
    for i, (who, ch, ret) in enumerate(rows):
        y = 232 + i * 50
        s.text(76, y, f"{who}: next_id {ch}", "m")
        s.text(76, y + 22, ret, "ms")
    s.text(60, 394, "one UPDATE ... RETURNING per block", "s")

    # servers
    s.box(600, 90, 560, 140, "Server A", [
        "current block  2001-3000   next to issue 2101",
        "next block     4001-5000   fetched at 10% used",
        "issues IDs from memory, no network call",
    ], fill=OK_FILL, stroke=OK, sw=2)
    s.box(600, 260, 560, 116, "Server B", [
        "current block  3001-4000   next to issue 3061",
        "issues IDs from memory, no network call",
    ], fill=OK_FILL, stroke=OK, sw=2)
    s.arrow([(510, 236), (596, 160)])
    s.arrow([(510, 292), (596, 318)])
    s.arrow([(510, 348), (596, 190)], dash="5 4")

    # creation order strip
    s.text(40, 452, "Posts in the order they were created, with the ID each one got:", "h")
    seq = [("A", 2098), ("B", 3058), ("B", 3059), ("A", 2099), ("B", 3060), ("A", 2100)]
    for i, (who, v) in enumerate(seq):
        bx = 40 + i * 186
        s.rect(bx, 470, 170, 50, CELL, RULE, 1.5, 6)
        s.text(bx + 85, 501, f"{v}  ({who})", "m", "middle")
        if i < len(seq) - 1:
            s.arrow([(bx + 170, 495), (bx + 184, 495)])
    s.text(40, 562, "Sorted by ID, all of A's posts in block 2001-3000 come before all of B's posts in 3001-4000.", "l", fill=HL)
    s.text(40, 586, "IDs are unique and compact, and they carry no creation order across servers.", "s")
    s.save("02-block-allocation.svg")


def fig_layout():
    s = Svg(1200, 560)
    s.text(40, 50, "The 64 bits of post ID 384999358980050949", "t")

    x0, y0, bw, bh = 40, 110, 1120 / 64, 92
    fields = [
        (1, "sign", "0", "bit 63", CELL, RULE),
        (41, "timestamp: ms since 2024-01-01 UTC", "00001010101011111001010111000001000111011", "bits 62-22", BLUE_FILL, BLUE),
        (10, "worker", "0000100101", "bits 21-12", OK_FILL, OK),
        (12, "sequence", "000000000101", "bits 11-0", HL_FILL, HL),
    ]
    x = x0
    for n, name, bits, pos, fill, stroke in fields:
        w = n * bw
        s.rect(x, y0, w, bh, fill, stroke, 2, 4)
        s.text(x + w / 2, y0 - 12, pos, "ms", "middle")
        if n > 1:
            s.text(x + w / 2, y0 + 34, name if n > 2 else "", "h", "middle")
            s.text(x + w / 2, y0 + 66, bits, "ms" if n < 41 else "m", "middle", fill=INK)
        else:
            s.text(x + w / 2, y0 + 56, bits, "m", "middle")
        x += w

    # values under fields
    s.text(40 + bw, 240, "91,791,000,123 ms after the epoch", "m")
    s.text(40 + bw, 264, "= 2026-11-28 09:30:00.123 UTC", "ms")
    s.text(40 + 42 * bw, 240, "37", "m")
    s.text(40 + 42 * bw, 264, "which process", "ms")
    s.text(40 + 52 * bw, 240, "5", "m")
    s.text(40 + 52 * bw, 264, "6th ID this ms", "ms")

    s.line(40, 296, 1160, 296)
    s.text(40, 334, "Encode", "h")
    s.text(160, 334, "id = t << 22 | worker << 12 | sequence", "m")
    s.text(160, 360, "   = 91791000123 × 4194304 + 37 × 4096 + 5 = 384999358980050949", "m")
    s.text(40, 404, "Decode", "h")
    s.text(160, 404, "t = id >> 22     worker = (id >> 12) & 1023     sequence = id & 4095", "m")

    s.line(40, 436, 1160, 436)
    caps = [
        ("41 bits of ms", "2^41 ms = 69.7 years", "this epoch ends 2093-09-06"),
        ("10 bits of worker", "1,024 generators", "running at the same time"),
        ("12 bits of sequence", "4,096 IDs per ms", "per worker: 4.1 million a second"),
    ]
    for i, (a, b, c) in enumerate(caps):
        cx = 40 + i * 380
        s.text(cx, 472, a, "h")
        s.text(cx, 498, b, "m")
        s.text(cx, 522, c, "s")
    s.save("03-snowflake-layout.svg")


def fig_lease():
    s = Svg(1200, 640)
    s.text(40, 50, "Worker ID 37 after process A pauses for 15 s with a 10 s lease", "t")

    def x(sec):
        return 220 + sec * 24

    def axis(y):
        s.line(x(0), y, x(30), y, MUTE, 1.5)
        for sec in (0, 5, 10, 15, 20, 25, 30):
            s.line(x(sec), y - 5, x(sec), y + 5, MUTE, 1.5)
            s.text(x(sec), y + 24, f"{sec} s", "ms", "middle")

    # top panel: without deadline
    s.text(40, 96, "Without a deadline", "h", fill=HL)
    s.text(40, 140, "process A", "h")
    s.rect(x(0), 124, x(4) - x(0), 26, OK_FILL, OK, 1.5, 4)
    s.text(x(0) + 8, 142, "issues", "ms", fill=INK)
    s.rect(x(4), 124, x(19) - x(4), 26, CELL, RULE, 1.5, 4, "5 4")
    s.text(x(11.5), 142, "paused (GC or VM freeze)", "ms", "middle")
    s.rect(x(19), 124, x(24) - x(19), 26, HL_FILL, HL, 2, 4)
    s.text(x(19) + 8, 142, "issues", "ms", fill=INK)

    s.text(40, 192, "lease on 37", "h")
    s.rect(x(0), 176, x(10) - x(0), 26, BLUE_FILL, BLUE, 1.5, 4)
    s.text(x(0) + 8, 194, "A until 10 s", "ms", fill=INK)
    s.rect(x(12), 176, x(30) - x(12), 26, BLUE_FILL, BLUE, 1.5, 4)
    s.text(x(12) + 8, 194, "B from 12 s", "ms", fill=INK)

    s.text(40, 244, "process B", "h")
    s.rect(x(12), 228, x(30) - x(12), 26, OK_FILL, OK, 1.5, 4)
    s.text(x(12) + 8, 246, "issues", "ms", fill=INK)
    s.rect(x(19), 116, x(24) - x(19), 146, "none", HL, 2, 4, "6 4")
    axis(282)
    for k, ln in enumerate(["19 s to 24 s: A and B", "both put worker 37 and", "the same timestamps", "into IDs. The first ID", "in each ms has", "sequence 0 on both."]):
        s.text(x(30) + 20, 132 + k * 20, ln, "s", fill=HL)

    s.line(40, 328, 1160, 328)

    # bottom panel: with deadline
    s.text(40, 362, "With a deadline checked against the timestamp inside each ID", "h", fill=OK)
    s.text(40, 410, "process A", "h")
    s.rect(x(0), 394, x(4) - x(0), 26, OK_FILL, OK, 1.5, 4)
    s.text(x(0) + 8, 412, "issues", "ms", fill=INK)
    s.rect(x(4), 394, x(19) - x(4), 26, CELL, RULE, 1.5, 4, "5 4")
    s.text(x(11.5), 412, "paused", "ms", "middle")
    s.rect(x(19), 394, x(30) - x(19), 26, CELL, RULE, 1.5, 4)
    s.text(x(19) + 8, 412, "19 s > 9 s: stops", "ms", fill=INK)
    s.line(x(9), 388, x(9), 428, OK, 2.5)
    s.text(x(9) + 8, 386, "deadline 9 s", "ms", fill=OK)

    s.text(40, 462, "process B", "h")
    s.rect(x(13), 446, x(30) - x(13), 26, OK_FILL, OK, 1.5, 4)
    s.text(x(13) + 8, 464, "issues from 13 s (12 s + 1 s margin)", "ms", fill=INK)
    axis(500)

    s.text(40, 556, "A stops issuing at 9 s: its renewal was sent at 0 s, and 10 s TTL minus a 1 s margin gives 9 s.", "l")
    s.text(40, 582, "An ID that A built at 3.999 s and returned after the pause carries 3.999 s, which B never issues.", "l")
    s.text(40, 608, "The margin covers clock skew between A and B.", "s")
    s.save("04-worker-lease-overlap.svg")


def fig_clock_step():
    s = Svg(1200, 560)
    s.text(40, 50, "Worker 37's clock steps back 200 ms at 09:30:00.500", "t")
    panels = [
        ("No check", HL, ".300 to .500 used twice"),
        ("Refuse until past .500", HL, "no IDs for 200 ms"),
        ("Stay at .500 until past it", OK, "unique and increasing"),
    ]
    pw, ph = 350, 300
    for i, (title, color, note) in enumerate(panels):
        px = 40 + i * 380
        py = 110
        s.rect(px, py - 40, pw, ph + 110, PANEL, RULE, 1.5)
        s.text(px + 16, py - 12, title, "h", fill=color)
        # axes: true time 300..900 on x, id timestamp 200..800 on y
        ax0, ax1 = px + 60, px + pw - 20
        ay0, ay1 = py + ph - 40, py + 20

        def X(ms):
            return ax0 + (ms - 300) / 600 * (ax1 - ax0)

        def Y(ms):
            return ay0 - (ms - 200) / 600 * (ay0 - ay1)

        s.line(ax0, ay0, ax1, ay0, MUTE, 1.5)
        s.line(ax0, ay0, ax0, ay1, MUTE, 1.5)
        for ms in (300, 500, 700, 900):
            s.text(X(ms), ay0 + 20, f".{ms:03d}", "ms", "middle")
        for ms in (300, 500, 700):
            s.text(ax0 - 8, Y(ms) + 5, f".{ms:03d}", "ms", "end")
            s.line(ax0, Y(ms), ax1, Y(ms), RULE, 1, "3 4")
        s.text((ax0 + ax1) / 2, ay0 + 42, "true time", "s", "middle")
        s.text(px + 12, ay1 - 14, "ID timestamp", "s")
        # wall clock (dashed grey)
        s.poly([(X(300), Y(300)), (X(500), Y(500))], MUTE, 1.5, "5 4")
        s.poly([(X(500), Y(300)), (X(900), Y(700))], MUTE, 1.5, "5 4")
        if i == 0:
            s.poly([(X(300), Y(300)), (X(500), Y(500))], INK)
            s.poly([(X(500), Y(300)), (X(900), Y(700))], INK)
            s.rect(X(500), Y(500), X(700) - X(500), Y(300) - Y(500), HL_FILL, "none", 0, 0)
            s.poly([(X(500), Y(300)), (X(700), Y(500))], HL, 3)
            s.line(X(300), Y(300), X(500), Y(500), HL, 3)
        elif i == 1:
            s.poly([(X(300), Y(300)), (X(500), Y(500))], INK)
            s.poly([(X(700), Y(500)), (X(900), Y(700))], INK)
            s.rect(X(500), ay0 - 6, X(700) - X(500), 12, HL, "none", 0, 2)
        else:
            s.poly([(X(300), Y(300)), (X(500), Y(500)), (X(700), Y(500)), (X(900), Y(700))], INK)
            s.poly([(X(500), Y(500)), (X(700), Y(500))], OK, 4)
        s.text(px + 16, py + ph + 30, note, "m", fill=color)

    s.text(40, 510, "Dashed grey: the wall clock. Solid: the timestamps the worker puts into IDs.", "s")
    s.text(40, 536, "The worker issues about 1 ID per ms, so 200 ms at .500 fits in sequence numbers 0 to 249 with room to spare.", "s")
    s.save("05-clock-step-back.svg")


def fig_skew():
    s = Svg(1200, 520)
    s.text(40, 50, "A reply gets a smaller ID than the post it answers", "t")

    def x(ms):
        return 280 + ms * 1.4

    s.line(x(0), 340, x(600), 340, MUTE, 1.5)
    for ms in (0, 200, 400, 600):
        s.line(x(ms), 334, x(ms), 346, MUTE, 1.5)
        s.text(x(ms), 368, f"09:30:00.{ms:03d}", "ms", "middle")
    s.text(x(600), 326, "true time", "s", "end")

    s.text(40, 140, "worker 3", "h")
    s.text(40, 162, "clock 800 ms fast", "s")
    s.text(40, 250, "worker 9", "h")
    s.text(40, 272, "clock correct", "s")
    s.line(x(0), 140, x(600), 140, RULE, 1)
    s.line(x(0), 250, x(600), 250, RULE, 1)

    s.circle(x(0), 140, 9, BLUE)
    s.text(x(0) - 12, 98, "post P created", "m")
    s.text(x(0) - 12, 120, "ID timestamp 09:30:00.800", "m", fill=BLUE)
    s.circle(x(500), 250, 9, OK)
    s.text(x(500) + 16, 280, "bot reply R created", "m", "end")
    s.text(x(500) + 16, 302, "ID timestamp 09:30:00.500", "m", "end", fill=OK)
    s.arrow([(x(0) + 10, 146), (x(500) - 10, 244)], INK, "6 4")
    s.text(x(250) + 30, 182, "reads P, replies 500 ms later", "s")

    s.line(40, 400, 1160, 400)
    s.text(40, 436, "ORDER BY post_id:", "h")
    s.rect(240, 414, 290, 34, OK_FILL, OK, 1.5, 4)
    s.text(256, 437, "R  (timestamp .500)", "m")
    s.arrow([(530, 431), (566, 431)])
    s.rect(570, 414, 290, 34, BLUE_FILL, BLUE, 1.5, 4)
    s.text(586, 437, "P  (timestamp .800)", "m")
    s.text(40, 486, "Each ID is ordered by the clock of the machine that made it. Two machines' IDs are ordered only to within their clock skew.", "l")
    s.save("06-clock-skew-inversion.svg")


def fig_placement():
    s = Svg(1200, 660)
    s.text(40, 50, "Where 1,000 new posts land under three storage layouts", "t")
    cols = [
        ("One B-tree", "Postgres, InnoDB", "leaf pages"),
        ("Range-partitioned", "Spanner, CockroachDB, Bigtable", "key ranges, one node each"),
        ("Hash-partitioned", "Cassandra, DynamoDB", "nodes chosen by hash(id)"),
    ]
    rows = [
        ("Time-ordered IDs", "Snowflake, UUIDv7"),
        ("Random IDs", "UUIDv4"),
    ]
    cells = {
        (0, 0): ([0, 0, 0, 1000], OK, "appends to the last page,", "which stays in memory"),
        (0, 1): ([250, 250, 250, 250], HL, "each insert reads and may", "split a random page"),
        (1, 0): ([0, 0, 0, 1000], HL, "the newest range takes", "every insert: one busy node"),
        (1, 1): ([250, 250, 250, 250], OK, "inserts spread over", "every range's node"),
        (2, 0): ([250, 250, 250, 250], OK, "hash(id) spreads inserts", "whatever the ID order"),
        (2, 1): ([250, 250, 250, 250], OK, "hash(id) spreads inserts", "whatever the ID order"),
    }
    cw, rh = 300, 230
    for c, (name, ex, unit) in enumerate(cols):
        cx = 200 + c * (cw + 10)
        s.text(cx + 10, 96, name, "h")
        s.text(cx + 10, 118, ex, "s")
    for r, (name, ex) in enumerate(rows):
        ry = 140 + r * (rh + 14)
        s.text(40, ry + 90, name, "h")
        s.text(40, ry + 114, ex, "s")
        for c in range(3):
            cx = 200 + c * (cw + 10)
            counts, color, n1, n2 = cells[(c, r)]
            fill = OK_FILL if color == OK else HL_FILL
            s.rect(cx, ry, cw, rh, PANEL, RULE, 1.5)
            s.text(cx + 14, ry + 26, cols[c][2], "ms")
            for k, n in enumerate(counts):
                bx = cx + 14 + k * 69
                full = 100
                h = full * n / 1000
                s.rect(bx, ry + 40, 60, full + 4, CELL, RULE, 1, 4)
                if n:
                    s.rect(bx + 2, ry + 42 + full - h, 56, h, fill, color, 1.5, 3)
                s.text(bx + 30, ry + 166, str(n), "m", "middle")
            s.text(cx + 14, ry + 196, n1, "s", fill=color)
            s.text(cx + 14, ry + 216, n2, "s", fill=color)
    s.text(40, 640, "The same ID order is cheap on one B-tree and concentrates load on a range-partitioned store.", "l")
    s.save("07-insert-placement.svg")


if __name__ == "__main__":
    os.makedirs(ROOT, exist_ok=True)
    fig_commit_order()
    fig_blocks()
    fig_layout()
    fig_lease()
    fig_clock_step()
    fig_skew()
    fig_placement()
