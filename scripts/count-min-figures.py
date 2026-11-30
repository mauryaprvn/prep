"""Figures for markdown/system-design/09-specialized-structures/06-count-min-sketch.md.

Every figure uses the note's running example: five queries hashed into
three rows of eight counters. The hash assignments below are the note's
h0, h1 and h2; the grids are computed from them, so prose and figures
cannot drift apart.

Colours follow the HyperLogLog figures: grey for existing state, orange for
the cells a query reads or a failure, green for the answer.

Usage: python3 scripts/count-min-figures.py markdown/system-design/09-specialized-structures/assets/count-min-sketch
"""
import os
import sys

ROOT = sys.argv[1]
W = 8

# Server A's stream: query -> count, and each query's column in rows 0, 1, 2.
STREAM_A = {"weather": 5, "news": 3, "taxes": 2, "flights": 1, "recipes": 1}
STREAM_B = {"weather": 2, "news": 4, "lyrics": 1}
COLS = {
    "weather": (2, 6, 3),
    "news": (5, 1, 3),
    "taxes": (2, 4, 7),
    "flights": (7, 4, 0),
    "recipes": (5, 0, 6),
    "lyrics": (2, 4, 3),
}


def grid(stream, rows=3):
    g = [[0] * W for _ in range(rows)]
    for q, c in stream.items():
        for r in range(rows):
            g[r][COLS[q][r]] += c
    return g


def estimate(g, q):
    return min(g[r][COLS[q][r]] for r in range(len(g)))


INK = "#1f2430"
MUTE = "#8b919c"
CELL = "#f2f4f7"
HL = "#c98a12"
HL_FILL = "#fbf0dc"
OK = "#2c7a5b"
OK_FILL = "#dcefe5"
RULE = "#d9dde3"

STYLE = f"""<style>
  text {{ font-family: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; fill: {INK}; white-space: pre; }}
  .t {{ font-size: 21px; font-weight: 600; }}
  .l {{ font-size: 17px; }}
  .s {{ font-size: 15px; fill: {MUTE}; }}
  .m {{ font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 17px; }}
  .mb {{ font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 22px; }}
  .ms {{ font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 14px; fill: {MUTE}; }}
</style>"""


class Svg:
    def __init__(self, w, h):
        self.w, self.h, self.out = w, h, []

    def text(self, x, y, s, cls="l", anchor="start", fill=None, weight=None):
        style = []
        if fill:
            style.append(f"fill:{fill}")
        if weight:
            style.append(f"font-weight:{weight}")
        st = f' style="{";".join(style)}"' if style else ""
        s = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        self.out.append(f'<text class="{cls}" x="{x}" y="{y}" text-anchor="{anchor}"{st}>{s}</text>')

    def rect(self, x, y, w, h, fill=CELL, stroke="none", sw=2, rx=6, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}/>')

    def line(self, x1, y1, x2, y2, stroke=RULE, sw=1.5):
        self.out.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{stroke}" stroke-width="{sw}"/>')

    def cells(self, x, y, values, cw, ch, gap, hl=(), ok=(), cls="mb"):
        """One row of counters. hl and ok hold column indexes."""
        for i, v in enumerate(values):
            cx = x + i * (cw + gap)
            if i in ok:
                self.rect(cx, y, cw, ch, OK_FILL, OK, 2.5)
                col = OK
            elif i in hl:
                self.rect(cx, y, cw, ch, HL_FILL, HL, 2.5)
                col = INK
            else:
                self.rect(cx, y, cw, ch)
                col = INK if v else MUTE
            self.text(cx + cw / 2, y + ch / 2 + 8, str(v), cls, "middle", col)

    def save(self, name):
        body = "\n".join(self.out)
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" '
               f'width="{self.w}" height="{self.h}" xml:space="preserve">\n{STYLE}\n'
               f'<rect width="{self.w}" height="{self.h}" fill="#ffffff"/>\n{body}\n</svg>\n')
        with open(os.path.join(ROOT, name), "w") as f:
            f.write(svg)


def fig_one_row():
    g = grid(STREAM_A, rows=1)[0]
    s = Svg(1200, 470)
    s.text(40, 50, "One row of 8 counters after 12 queries: each query adds its count to the column h0 picks", "t")
    # stream table
    s.text(40, 110, "query", "s")
    s.text(190, 110, "count", "s", "end")
    s.text(290, 110, "h0(query)", "s", "end")
    y = 145
    for q, c in STREAM_A.items():
        col = HL if q == "taxes" else INK
        s.text(40, y, q, "m", fill=col)
        s.text(190, y, str(c), "m", "end", col)
        s.text(290, y, str(COLS[q][0]), "m", "end", col)
        y += 36
    # row
    x0, cw, gap = 400, 86, 14
    s.text(x0 - 20, 160, "h0", "m", "end")
    s.cells(x0, 126, g, cw, 54, gap, hl={2})
    for i in range(W):
        s.text(x0 + i * (cw + gap) + cw / 2, 206, str(i), "ms", "middle")
    s.text(x0 + 2 * (cw + gap) + cw / 2, 240, "weather 5", "ms", "middle")
    s.text(x0 + 2 * (cw + gap) + cw / 2, 260, "+ taxes 2", "ms", "middle")
    s.text(x0 + 5 * (cw + gap) + cw / 2, 240, "news 3", "ms", "middle")
    s.text(x0 + 5 * (cw + gap) + cw / 2, 260, "+ recipes 1", "ms", "middle")
    s.text(x0 + 7 * (cw + gap) + cw / 2, 240, "flights 1", "ms", "middle")
    s.line(40, 330, 1160, 330)
    s.text(40, 380, f"estimate(taxes) = C[2] = {g[2]}, against a true 2. The extra 5 is weather's count, which shares column 2.", "l")
    s.text(40, 412, "A shared counter can only gain other queries' counts, so the estimate is never below the true count.", "s")
    s.save("01-one-row.svg")


def fig_grid_query():
    g = grid(STREAM_A)
    s = Svg(1200, 470)
    s.text(40, 50, "Three rows with different hash functions: estimate(taxes) reads one counter per row and takes the minimum", "t")
    x0, y0, cw, ch, gap = 120, 110, 62, 50, 10
    for i in range(W):
        s.text(x0 + i * (cw + gap) + cw / 2, y0 - 14, str(i), "ms", "middle")
    for r in range(3):
        y = y0 + r * (ch + 18)
        s.text(x0 - 20, y + ch / 2 + 7, f"h{r}", "m", "end")
        c = COLS["taxes"][r]
        s.cells(x0, y, g[r], cw, ch, gap, hl={c} if r != 2 else set(), ok={c} if r == 2 else set())
    # right panel
    px = 730
    s.text(px, 132, "taxes (searched 2 times)", "l", weight="600")
    rows = [(0, "weather 5 + taxes 2"), (1, "taxes 2 + flights 1"), (2, "taxes 2")]
    for i, (r, who) in enumerate(rows):
        c = COLS["taxes"][r]
        s.text(px, 168 + i * 30, f"row {r}, column {c}: {g[r][c]:>2}", "m", fill=OK if r == 2 else INK)
        s.text(px + 270, 168 + i * 30, who, "ms")
    s.text(px, 270, f"min(7, 3, 2) = {estimate(g, 'taxes')}", "m", fill=OK, weight="600")
    s.text(px, 300, "row 2 has no collision, so the minimum is exact", "s")
    s.line(40, 340, 1160, 340)
    lc = COLS["lyrics"]
    s.text(40, 385, f"lyrics, never searched: columns {lc[0]}, {lc[1]}, {lc[2]} hold "
           f"{g[0][lc[0]]}, {g[1][lc[1]]}, {g[2][lc[2]]}, so estimate(lyrics) = {estimate(g, 'lyrics')}, against a true 0.", "l")
    s.text(40, 417, "The minimum is wrong only when every row collides with another query, and then it is too high.", "s")
    s.save("02-grid-query.svg")


def fig_merge():
    a, b = grid(STREAM_A), grid(STREAM_B)
    m = [[a[r][i] + b[r][i] for i in range(W)] for r in range(3)]
    s = Svg(1200, 400)
    s.text(40, 50, "Merging server A's and server B's sketches: add the counters cell by cell", "t")
    cw, ch, gap = 34, 38, 4
    span = W * (cw + gap) - gap
    xs = [60, 60 + span + 70, 60 + 2 * (span + 70)]
    labels = ["server A: 12 queries", "server B: 7 queries", "merged: 19 queries"]
    for k, (gr, x) in enumerate(zip((a, b, m), xs)):
        s.text(x, 105, labels[k], "l", fill=OK if k == 2 else INK, weight="600" if k == 2 else None)
        for r in range(3):
            y = 125 + r * (ch + 10)
            if k == 2:
                for i, v in enumerate(gr[r]):
                    cx = x + i * (cw + gap)
                    s.rect(cx, y, cw, ch, OK_FILL, rx=5)
                    s.text(cx + cw / 2, y + ch / 2 + 6, str(v), "m", "middle", OK)
            else:
                for i, v in enumerate(gr[r]):
                    cx = x + i * (cw + gap)
                    s.rect(cx, y, cw, ch, rx=5)
                    s.text(cx + cw / 2, y + ch / 2 + 6, str(v), "m", "middle", INK if v else MUTE)
    s.text(xs[0] + span + 35, 205, "+", "mb", "middle")
    s.text(xs[1] + span + 35, 205, "=", "mb", "middle")
    s.text(60, 316, "server B saw weather 2, news 4, lyrics 1", "s")
    s.line(40, 336, 1160, 336)
    s.text(40, 372, f"Merged estimates: weather {estimate(m, 'weather')} (5 + 2), news {estimate(m, 'news')} (3 + 4), "
           f"taxes {estimate(m, 'taxes')}. Every cell equals what one sketch fed both streams would hold.", "l")
    s.save("03-merge-add.svg")


def fig_local_topk():
    shards = [("eu", "football"), ("us", "baseball"), ("asia", "cricket")]
    s = Svg(1200, 560)
    s.text(40, 50, "Top-1 query across three regional servers, each with 30 queries in the hour", "t")
    x, pw = 40, 250
    for k, (region, sport) in enumerate(shards):
        px = x + k * (pw + 24)
        s.rect(px, 80, pw, 200, "#fafbfc", RULE, 1.5, 8)
        s.text(px + 20, 112, f"{region} server", "l", weight="600")
        s.rect(px + 16, 130, pw - 32, 40, HL_FILL, HL, 2, 6)
        s.text(px + 30, 157, sport, "m")
        s.text(px + pw - 30, 157, "10", "m", "end")
        s.text(px + 30, 203, "election", "m")
        s.text(px + pw - 30, 203, "9", "m", "end")
        s.text(px + 30, 243, "11 others", "m", fill=MUTE)
        s.text(px + pw - 30, 243, "1 each", "m", "end", MUTE)
    rx = 870
    s.text(rx, 112, "merge each server's top 1", "l", weight="600")
    s.text(rx, 150, "football   10", "m", fill=HL)
    s.text(rx, 178, "baseball   10", "m", fill=HL)
    s.text(rx, 206, "cricket    10", "m", fill=HL)
    s.text(rx, 246, "election is on no list", "s")
    s.line(40, 310, 1160, 310)
    s.text(40, 350, "True totals: election 9 + 9 + 9 = 27, each sport 10. The local lists cannot contain the answer.", "l")
    s.text(40, 400, "Fix: each server sends every query above 25% of its own count (7.5 of 30)", "l", weight="600")
    s.text(40, 436, "candidates   football, baseball, cricket, election", "m")
    s.text(40, 466, "merged sketch   election 27   football 10   baseball 10   cricket 10", "m", fill=OK)
    s.text(40, 510, "A query above 25% of all 90 queries must be above 25% of the queries on at least one server, so it is always a candidate.", "s")
    s.save("04-local-topk.svg")


def arrow(s, x1, y1, x2, y2, color=INK):
    s.out.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="2" marker-end="url(#a)"/>')


def box(s, x, y, w, h, title, lines, fill="#fafbfc", stroke=RULE, title_fill=INK):
    s.rect(x, y, w, h, fill, stroke, 1.5, 8)
    s.text(x + 18, y + 32, title, "l", fill=title_fill, weight="600")
    for i, ln in enumerate(lines):
        s.text(x + 18, y + 62 + i * 24, ln, "ms" if ln.startswith("  ") else "m", fill=INK if not ln.startswith("  ") else None)


def fig_pipeline():
    s = Svg(1200, 520)
    s.out.append('<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto">'
                 f'<path d="M0,0 L10,5 L0,10 z" fill="{INK}"/></marker></defs>')
    s.text(40, 50, "Trending queries for the last hour: per-minute sketches on 20 servers, merged by one aggregator", "t")
    box(s, 40, 90, 280, 170, "20 API servers", ["per minute, each keeps:", "sketch 5 × 27,183", "  544 KB", "candidates above φ·N_i"])
    arrow(s, 320, 175, 478, 175)
    s.text(399, 160, "every minute", "ms", "middle")
    s.text(399, 200, "(server, minute)", "ms", "middle")
    s.text(399, 220, "10.9 MB in all", "ms", "middle")
    box(s, 480, 90, 340, 230, "Aggregator", ["store shipments by ID", "minute = sum of 20 sketches",
                                             "hour = hour + new − old", "rank 60 minutes' candidates",
                                             "  by the hour sketch"], fill=OK_FILL, stroke=OK, title_fill=OK)
    arrow(s, 820, 150, 898, 150)
    s.text(859, 135, "top 100", "ms", "middle")
    box(s, 900, 90, 260, 110, "Trending store", ["top 100 + estimates"])
    arrow(s, 1030, 200, 1030, 248)
    s.text(1045, 230, "read", "ms")
    box(s, 900, 250, 260, 70, "Trending panel", [])
    arrow(s, 898, 400, 822, 300)
    s.text(872, 350, "estimate(q)", "ms", "middle")
    box(s, 900, 360, 260, 80, "Ranking service", ["  point lookups"])
    arrow(s, 150, 260, 150, 358)
    s.text(165, 315, "raw query log", "ms")
    box(s, 40, 360, 780, 80, "Batch job", ["exact recount for reports that need exact numbers"], fill="#ffffff")
    s.text(40, 490, "A retried shipment replaces the stored copy with the same ID, so it can't be added twice. A restart rebuilds the hour from stored shipments.", "s")
    s.save("05-pipeline.svg")


if __name__ == "__main__":
    os.makedirs(ROOT, exist_ok=True)
    fig_pipeline()
    fig_one_row()
    fig_grid_query()
    fig_merge()
    fig_local_topk()
    a = grid(STREAM_A)
    for q in COLS:
        print(q, estimate(a, q), [a[r][COLS[q][r]] for r in range(3)])
