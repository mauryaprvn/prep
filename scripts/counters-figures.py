"""Figures for markdown/system-design/10-problems/13-counters-and-analytics.md.

Same palette as scripts/count-min-figures.py: grey for existing parts,
orange for a cost or a failure, green for the fix or the answer.

Usage: python3 scripts/counters-figures.py markdown/system-design/10-problems/assets/counters-and-analytics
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

    def line(self, x1, y1, x2, y2, stroke=RULE, sw=1.5):
        self.out.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{stroke}" stroke-width="{sw}"/>')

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


def fig_hot_row():
    s = Svg(1200, 560)
    s.text(40, 50, "The viral photo at 50,000 views a second: one row update per view, or one write per minute", "t")

    # left panel: per-event updates
    s.rect(40, 80, 540, 380, PANEL, RULE, 1.5)
    s.text(60, 114, "Every view runs UPDATE ... SET views = views + 1", "h")
    s.box(60, 140, 190, 90, "API servers", ["50,000/s"])
    # queue of waiting updates
    for i in range(7):
        s.rect(280 + i * 22, 168, 16, 34, HL_FILL, HL, 1.5, 3)
    s.arrow([(250, 185), (276, 185)])
    s.arrow([(436, 185), (458, 185)], HL)
    s.box(460, 140, 100, 90, "row 123", ["lock"], fill=HL_FILL, stroke=HL, sw=2)
    s.text(280, 226, "waiting for the lock", "ms")
    s.text(60, 290, "Each update holds the row lock until it commits,", "l")
    s.text(60, 316, "so updates to one row run one at a time:", "l")
    s.text(60, 352, "about 1,000 commits/s for that row", "m", fill=HL)
    s.text(60, 380, "49,000 updates/s join the queue", "m", fill=HL)
    s.text(60, 420, "Requests hold connections while they wait,", "s")
    s.text(60, 442, "so other photos' requests time out too.", "s")

    # right panel: pre-aggregation
    s.rect(620, 80, 540, 380, PANEL, RULE, 1.5)
    s.text(640, 114, "Views go to the event log and are counted first", "h")
    s.box(640, 140, 150, 90, "Event log", ["50,000/s"])
    s.box(820, 140, 160, 90, "64 tasks", ["~780/s each"])
    s.box(1010, 140, 130, 90, "row 123", ["1 write/min"], fill=OK_FILL, stroke=OK, sw=2)
    s.arrow([(790, 185), (816, 185)])
    s.arrow([(980, 185), (1006, 185)], OK)
    s.text(995, 254, "64 partial counts a minute", "ms", "end")
    s.text(640, 290, "Each task counts its share of the photo's views", "l")
    s.text(640, 316, "for one minute and sends one partial count.", "l")
    s.text(640, 352, "64 records a minute reach the summing step", "m", fill=OK)
    s.text(640, 380, "1 row write a minute", "m", fill=OK)
    s.text(640, 420, "The count shown lags by up to a minute, and", "s")
    s.text(640, 442, "no request waits on the row.", "s")

    s.line(40, 490, 1160, 490)
    s.text(40, 530, "Spreading writes over many rows is easy to scale. Concentrating them on one row is the problem, and pre-aggregation removes it.", "l")
    s.save("01-hot-row.svg")


def fig_pipeline():
    s = Svg(1200, 670)
    s.text(40, 50, "Pixie's counting pipeline: one event log, two stream stages, four outputs, and a daily exact recount", "t")
    y1, h1 = 90, 135
    s.box(40, y1, 200, h1, "Apps and API", ["each event gets", "an ID"])
    s.box(290, y1, 240, h1, "Event log (Kafka)", ["views, likes:", "  key user_id", "clicks: click_id"])
    s.box(580, y1, 260, h1, "Stage 1", ["count per partition", "1-minute windows", "drop dup click_ids"])
    s.box(890, y1, 270, h1, "Stage 2", ["regroup by key:", "photo, creator, ad", "sum per key, minute"])
    s.arrow([(240, 158), (286, 158)])
    s.arrow([(530, 158), (576, 158)])
    s.arrow([(840, 158), (886, 158)])

    # bus to sinks
    y2, h2 = 300, 100
    xs = [290, 513, 736, 959]
    sinks = [
        ("Counter store", ["photo totals", "10 s read cache"]),
        ("Trending", ["last 60 minutes", "per photo, top 100"]),
        ("Leaderboard", ["Redis sorted set", "one key per week"]),
        ("Ad minutes", ["advertiser", "dashboard"]),
    ]
    s.line(1025, y1 + h1, 1025, 262, INK, 2)
    s.line(390, 262, 1059, 262, INK, 2)
    for x, (title, lines) in zip(xs, sinks):
        s.arrow([(x + 100, 262), (x + 100, y2 - 3)])
        s.box(x, y2, 200, h2, title, lines)
    s.text(1012, 250, "per-key, per-minute counts", "ms", "end")

    # raw log to object storage
    y3, h3 = 480, 100
    s.arrow([(310, y1 + h1), (310, 255), (140, 255), (140, y3 - 3)])
    s.text(150, 290, "copy", "ms")
    s.box(40, y3, 250, h3, "Object storage", ["raw events,", "kept for years"])
    s.box(340, y3, 300, h3, "Daily batch job", ["exact dedup by click_id", "final fraud verdicts"])
    s.box(690, y3, 200, h3, "Invoices", ["per advertiser,", "per day"], fill=OK_FILL, stroke=OK, title_fill=OK)
    s.box(940, y3, 220, h3, "Reconcile", ["batch vs stream,", "alert above 0.1%"])
    s.arrow([(290, 530), (336, 530)])
    s.arrow([(640, 530), (686, 530)])
    s.arrow([(890, 530), (936, 530)])
    s.arrow([(1059, y2 + h2), (1059, y3 - 3)], dash="6 5")

    s.line(40, 610, 1160, 610)
    s.text(40, 645, "The event log is the source of truth. Every box after it is derived and can be rebuilt by replaying the log or rerunning the batch job.", "s")
    s.save("02-pipeline.svg")


def marker(s, x, y, n, color=HL):
    s.out.append(f'<circle cx="{x}" cy="{y}" r="14" fill="{color}"/>')
    s.text(x, y + 6, str(n), "h", "middle", "#ffffff")


def cell(s, x, y, w, h, value, fill=CELL, stroke="none", color=INK, cls="m", sw=1.5):
    s.rect(x, y, w, h, fill, stroke, sw, 6)
    s.text(x + w / 2, y + h / 2 + 6, value, cls, "middle", color)


def fig_duplicates():
    s = Svg(1200, 640)
    s.text(40, 50, "Where a click can arrive twice, and what a replay does to an increment and to an overwrite", "t")
    # top strip
    xs = [40, 270, 500, 730, 960]
    names = ["App", "API", "Kafka", "Stream job", "Store"]
    for x, n in zip(xs, names):
        s.box(x, 80, 200, 60, n)
    for x in xs[:-1]:
        s.arrow([(x + 200, 110), (x + 226, 110)])
    marker(s, 235, 110, 1)
    marker(s, 465, 110, 2)
    marker(s, 925, 110, 3)
    notes = [
        (40, "1  response lost, the app retries", "fix: click_id made before the first try; stage 1 drops repeats"),
        (40, "2  the producer retries a write that succeeded", "fix: Kafka's idempotent producer"),
        (40, "3  the job restarts and re-emits closed windows", "fix: overwrite each window's row"),
    ]
    for i, (x, a, b) in enumerate(notes):
        y = 182 + i * 30
        s.text(x, y, a, "l")
        s.text(560, y, b, "m", fill=OK)
    s.line(40, 290, 1160, 290)

    # bottom: replay comparison
    s.text(40, 330, "Window (ad 7, 14:03) closes with 412 clicks; the job crashes after writing it and replays it", "h")
    rows = [
        ("increment", "clicks[ad 7] += 412", ["0", "412", "824"], HL, HL_FILL),
        ("overwrite", "clicks[(ad 7, 14:03)] = 412", ["0", "412", "412"], OK, OK_FILL),
    ]
    steps = ["before", "first write", "replayed write"]
    for c, st in enumerate(steps):
        s.text(560 + c * 200 + 60, 368, st, "ms", "middle")
    for r, (label, op, vals, color, fill) in enumerate(rows):
        y = 385 + r * 100
        s.text(40, y + 32, label, "h", fill=color)
        s.text(40, y + 60, op, "m")
        for c, v in enumerate(vals):
            last = c == 2
            cell(s, 560 + c * 200, y + 6, 120, 52, v,
                 fill if last else CELL, color if last else "none", color if last else INK, "h", 2)
            if c < 2:
                s.arrow([(560 + c * 200 + 120, y + 32), (560 + c * 200 + 196, y + 32)])
    s.line(40, 595, 1160, 595)
    s.text(40, 625, "An increment adds every time it runs. An overwrite sets the window's row to the window's count, so running it twice changes nothing.", "s")
    s.save("03-duplicates-and-replay.svg")


def fig_trending():
    s = Svg(1200, 560)
    s.text(40, 50, "Trending over the last hour: each photo's 60 minute counts on its own task, then one merge of local top lists", "t")
    s.rect(40, 80, 620, 380, PANEL, RULE, 1.5)
    s.text(60, 114, "Photo 88 on stage 2 task 5, when 14:04 closes", "h")
    minutes = ["13:04", "13:05", "13:06", "…", "14:02", "14:03"]
    counts = ["40", "55", "61", "…", "290", "305"]
    x0, y0, w = 60, 150, 76
    for i, (m, c) in enumerate(zip(minutes, counts)):
        x = x0 + i * (w + 8)
        s.text(x + w / 2, y0 - 8, m, "ms", "middle")
        drop = i == 0
        cell(s, x, y0, w, 46, c, HL_FILL if drop else CELL, HL if drop else "none", HL if drop else INK, "m", 2)
    xn = x0 + 6 * (w + 8)
    s.text(xn + w / 2, y0 - 8, "14:04", "ms", "middle")
    cell(s, xn, y0, w, 46, "310", OK_FILL, OK, OK, "m", 2)
    s.text(60, 236, "drop 13:04", "ms", fill=HL)
    s.text(xn + w, 236, "add 14:04", "ms", "end", OK)
    s.text(60, 290, "sum = 6,410 + 310 − 40 = 6,680", "m")
    s.text(60, 326, "One addition and one subtraction per photo per minute.", "l")
    s.text(60, 352, "Then the task scans its photos' sums for its top 100.", "l")
    s.text(60, 410, "Photos with no views in the hour hold no state.", "s")

    s.rect(700, 80, 460, 380, PANEL, RULE, 1.5)
    s.text(720, 114, "Merging 64 tasks' lists", "h")
    for i, t in enumerate(["task 0", "task 1", "task 2", "…", "task 63"]):
        y = 140 + i * 50
        if t == "…":
            s.text(800, y + 28, "…", "l", "middle")
            continue
        s.box(720, y, 160, 40, t)
        s.text(860, y + 26, "100", "ms", "end")
        s.arrow([(880, y + 20), (958, 280)])
    s.box(960, 245, 180, 70, "global top 100", fill=OK_FILL, stroke=OK, title_fill=OK)
    s.text(720, 410, "Exact: each photo's whole count is", "s")
    s.text(720, 432, "on one task, so it is in that task's list.", "s")
    s.line(40, 490, 1160, 490)
    s.text(40, 528, "Merging each minute's top 100 instead would lose a photo that is 150th every minute and first for the hour.", "l")
    s.save("04-trending-window.svg")


def fig_leaderboard():
    s = Svg(1200, 540)
    s.text(40, 50, "The weekly leaderboard: each minute's batch applied once, and a rank across shards", "t")
    s.rect(40, 80, 620, 370, PANEL, RULE, 1.5)
    s.text(60, 114, "Batch (task 7, 14:03) from stage 2", "h")
    for i, (c, d) in enumerate([("creator:42", "+12"), ("creator:9", "−1"), ("creator:77", "+3")]):
        s.text(60, 150 + i * 26, c, "m")
        s.text(240, 150 + i * 26, d, "m", "end")
    s.text(300, 150, "Lua script:", "l")
    s.text(300, 176, "SET applied:…:7:14:03 NX", "m")
    s.text(300, 202, "then ZINCRBY for each", "m")
    s.line(60, 240, 640, 240)
    cell(s, 60, 262, 250, 46, "first run: OK", OK_FILL, OK, OK, "m", 2)
    s.text(330, 292, "3 scores change", "l", fill=OK)
    cell(s, 60, 332, 250, 46, "replay: marker exists", HL_FILL, HL, HL, "m", 2)
    s.text(330, 362, "nothing changes", "l", fill=HL)
    s.text(60, 420, "Both keys use the {2026-W48} hash tag, so they share a slot.", "s")

    s.rect(700, 80, 460, 370, PANEL, RULE, 1.5)
    s.text(720, 114, "Rank of a creator with 9,130 likes", "h")
    s.text(720, 146, "ZCOUNT lb (9130 +inf on each shard", "m")
    for i, (sh, n) in enumerate([("shard 0", "1,204"), ("shard 1", "988"), ("shard 2", "1,311"), ("shard 3", "1,097")]):
        y = 168 + i * 48
        cell(s, 720, y, 170, 38, sh)
        s.text(1000, y + 26, n, "m", "end")
    s.line(720, 368, 1010, 368, INK, 1.5)
    s.text(1000, 396, "4,600", "m", "end")
    s.text(720, 396, "higher scores", "l")
    s.text(720, 430, "rank = 4,600 + 1 = 4,601", "m", fill=OK)
    s.line(40, 480, 1160, 480)
    s.text(40, 515, "Each ZCOUNT is O(log N) on its shard. The global top 100 is the merge of each shard's top 100, exact because a creator lives on one shard.", "s")
    s.save("05-leaderboard.svg")


def fig_pacing():
    s = Svg(1200, 520)
    s.text(40, 50, "A $1,000 budget at 50 clicks a second ($20 a second): pacing on a minute-old count against a counter seconds old", "t")
    x0, y0, x1, y1 = 120, 440, 1100, 90  # axes: t 0..120 s, $0..2,400
    def X(t):
        return x0 + (x1 - x0) * t / 120
    def Y(v):
        return y0 - (y0 - y1) * v / 2400
    s.line(x0, y0, x1, y0, INK, 1.5)
    s.line(x0, y0, x0, y1, INK, 1.5)
    for t in range(0, 121, 20):
        s.text(X(t), y0 + 24, f"{t} s", "ms", "middle")
    for v in range(0, 2401, 600):
        s.text(x0 - 10, Y(v) + 5, f"${v:,}", "ms", "end")
    # budget line
    s.out.append(f'<line x1="{x0}" y1="{Y(1000)}" x2="{x1}" y2="{Y(1000)}" stroke="{INK}" stroke-width="1.5" stroke-dasharray="6 5"/>')
    s.text(x1, Y(1000) - 10, "budget $1,000", "ms", "end")
    # stream-based: spends until t=110
    s.out.append(f'<polyline points="{X(0)},{Y(0)} {X(110)},{Y(2200)} {X(120)},{Y(2200)}" fill="none" stroke="{HL}" stroke-width="3"/>')
    s.text(X(110) - 10, Y(2200) - 14, "stops at 110 s: $2,200", "m", "end", HL)
    s.text(X(8), Y(1800), "pacing on stream ad minutes,", "ms", fill=HL)
    s.text(X(8), Y(1800) + 20, "a minute late", "ms", fill=HL)
    # redis-based: stops at ~49 s at $980
    s.out.append(f'<polyline points="{X(0)},{Y(0)} {X(49)},{Y(980)} {X(120)},{Y(980)}" fill="none" stroke="{OK}" stroke-width="3"/>')
    s.text(X(52), Y(980) + 26, "stops at 49 s: $980", "m", fill=OK)
    s.text(X(52), Y(980) + 48, "pacing on a Redis counter, a few seconds old", "ms", fill=OK)
    s.save("06-pacing.svg")


def fig_phases():
    s = Svg(1200, 520)
    s.text(40, 50, "Four phases: what each design adds, and what breaks it at the next scale", "t")
    phases = [
        ("Phase 1", "10K users", ["UPDATE per view", "in the request"], ["hot row at", "~1,000/s", "retries double"]),
        ("Phase 2", "1M users", ["Redis INCR,", "flush every 10 s"], ["crash loses 1-2 s", "no event history", "retries double"]),
        ("Phase 3", "100M users", ["event log,", "two-stage stream,", "daily batch"], ["one region:", "distant users pay", "cross-region latency"]),
        ("Phase 4", "300M, 3 regions", ["each region counts;", "global = sum of", "regions"], ["other regions'", "counts are", "seconds late"]),
    ]
    w, gap = 250, 40
    for i, (name, scale, design, breaks) in enumerate(phases):
        x = 40 + i * (w + gap)
        s.text(x, 100, name, "h")
        s.text(x, 124, scale, "ms")
        final = i == 2
        s.box(x, 140, w, 140, "design", design, fill=OK_FILL if final else PANEL,
              stroke=OK if final else RULE, title_fill=OK if final else INK)
        s.rect(x, 300, w, 120, HL_FILL if i < 3 else PANEL, HL if i < 3 else RULE, 1.5)
        s.text(x + 16, 330, "breaks" if i < 3 else "limit", "h", fill=HL if i < 3 else INK)
        for j, ln in enumerate(breaks):
            s.text(x + 16, 358 + j * 22, ln, "m")
        if i < 3:
            s.arrow([(x + w, 210), (x + w + gap - 4, 210)])
    s.line(40, 450, 1160, 450)
    s.text(40, 488, "Phase 3 is the design in section 11. Phase 4 runs one copy per region and adds the regions' numbers.", "l")
    s.save("07-phases.svg")


if __name__ == "__main__":
    os.makedirs(ROOT, exist_ok=True)
    fig_hot_row()
    fig_pipeline()
    fig_duplicates()
    fig_trending()
    fig_leaderboard()
    fig_pacing()
    fig_phases()
