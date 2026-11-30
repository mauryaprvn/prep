"""Figures for markdown/system-design/09-specialized-structures/03-inverted-index.md.

Usage: python3 scripts/inverted-index-figures.py
Writes to markdown/system-design/09-specialized-structures/assets/inverted-index/.

Colour roles, the same in every figure:
  saffron      a word or term
  steel blue   a document or document ID (solid blue = the answer)
  grey dashed  work the engine skips: never read, never decoded, never scored

The asserts recompute the example values that the note and the figures share.
"""
import html
import math
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "markdown/system-design/09-specialized-structures/assets/inverted-index"

INK = "#22262e"; MUTED = "#6b7280"; FAINT = "#a3a9b3"; HAIR = "#dde1e6"; CARD = "#f3f4f6"
TERM = "#c98a0b"; TERM_SOFT = "#fdf0cf"; TERM_TEXT = "#7a5200"
DOC = "#3a6ea5"; DOC_SOFT = "#e1ecf8"; DOC_TEXT = "#1d4a7a"
SANS = 'ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, &quot;Segoe UI&quot;, sans-serif'
MONO = 'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace'
MARKERS = {INK: "mi", MUTED: "mm", FAINT: "mf", TERM: "mt", DOC: "md"}
CW = 9.6  # width of one 16px monospace character



# The corpus and scores the note uses.
N = 100_000_000
DF = {"redis": 3_000_000, "failover": 200_000, "cache": 5_000_000, "quorum": 500, "the": 90_000_000}
K1, B, AVG = 1.2, 0.75, 170


def idf(n, docs=N):
    return math.log(1 + (docs - n + 0.5) / (n + 0.5))


def tf(f, length=AVG, b=B):
    return f * (K1 + 1) / (f + K1 * (1 - b + b * length / AVG))


def esc(s):
    return html.escape(s, quote=False)


class Fig:
    def __init__(self, w, h, title):
        self.w, self.h, self.el = w, h, []
        self.text(40, 48, title, "t", anchor="start")

    def text(self, x, y, s, cls="l", anchor="middle", fill=None):
        f = f' style="fill:{fill}"' if fill else ""
        self.el.append(f'<text class="{cls}" x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}"{f}>{esc(s)}</text>')

    def line(self, x1, y1, x2, y2, color=INK, w=1.6, dash=None, arrow=False):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        m = f' marker-end="url(#{MARKERS[color]})"' if arrow else ""
        self.el.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{color}" stroke-width="{w}" stroke-linecap="round"{d}{m}/>')

    def path(self, d, color=INK, w=1.6, fill="none", dash=None, arrow=False):
        ds = f' stroke-dasharray="{dash}"' if dash else ""
        m = f' marker-end="url(#{MARKERS[color]})"' if arrow else ""
        self.el.append(f'<path d="{d}" fill="{fill}" stroke="{color}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round"{ds}{m}/>')

    def rect(self, x, y, w, h, fill="#fff", stroke=None, sw=1.4, rx=8, dash=None):
        s = f' stroke="{stroke}" stroke-width="{sw}"' if stroke else ' stroke="none"'
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.el.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}"{s}{d}/>')

    def circle(self, x, y, r, fill="#fff", stroke=INK, sw=1.6):
        self.el.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')

    def chip(self, x, y, s, kind="term", h=34, cls="c", center=False, minw=0):
        """A rounded label. kind: term, doc, hit, plain, skip. Returns its width."""
        w = max(len(s) * CW + 22, minw)
        if center:
            x -= w / 2
        fill, stroke, col, dash = {
            "term": (TERM_SOFT, None, TERM_TEXT, None),
            "doc": (DOC_SOFT, None, DOC_TEXT, None),
            "hit": (DOC, None, "#ffffff", None),
            "plain": (CARD, None, INK, None),
            "skip": ("#ffffff", FAINT, FAINT, "4 4"),
        }[kind]
        self.rect(x, y, w, h, fill, stroke, 1.4, 7, dash)
        self.text(x + w / 2, y + h / 2 + 5.5, s, cls, fill=col)
        return w

    def save(self, name):
        defs = "".join(
            f'<marker id="{mid}" viewBox="0 0 10 10" refX="8.6" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
            f'<path d="M1.2,1.2 L8.8,5 L1.2,8.8" fill="none" stroke="{c}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></marker>'
            for c, mid in MARKERS.items())
        css = f"""
  text {{ font-family: {SANS}; fill: {INK}; white-space: pre; }}
  .t {{ font-size: 21px; font-weight: 650; }}
  .h {{ font-size: 16px; font-weight: 650; }}
  .l {{ font-size: 15px; fill: {MUTED}; }}
  .li {{ font-size: 15px; }}
  .k {{ font-size: 14px; font-weight: 650; fill: {MUTED}; letter-spacing: 0.8px; }}
  .c {{ font-family: {MONO}; font-size: 16px; }}
  .m {{ font-family: {MONO}; font-size: 15px; fill: {MUTED}; }}
  .mb {{ font-family: {MONO}; font-size: 15px; font-weight: 650; }}
"""
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" height="{self.h}" xml:space="preserve">\n'
               f'<style>{css}</style>\n<defs>{defs}</defs>\n'
               f'<rect width="{self.w}" height="{self.h}" fill="#ffffff"/>\n' + "\n".join(self.el) + "\n</svg>\n")
        (OUT / name).write_text(svg)


def legend(f, x, y, items):
    """items: list of (kind, label)."""
    for kind, label in items:
        w = f.chip(x, y - 15, " ", kind, h=20, minw=26)
        f.text(x + w + 10, y, label, "l", anchor="start")
        x += w + 10 + len(label) * 8.2 + 34


# 01 Forward and inverted ---------------------------------------------------------
def book_index():
    f = Fig(1200, 470, "Three tickets, stored two ways")
    docs = [("T-801", ["redis", "cluster", "failover"]),
            ("T-802", ["redis", "cache", "eviction"]),
            ("T-803", ["cache", "failover", "plan"])]
    inv = {}
    f.text(60, 104, "FORWARD   document → its words", "k", anchor="start")
    for i, (ticket, words) in enumerate(docs):
        y = 150 + i * 92
        f.chip(60, y, f"doc {i}", "doc")
        f.text(60 + 40, y + 54, ticket, "m")
        x = 156
        for w_ in words:
            inv.setdefault(w_, []).append(i)
            x += f.chip(x, y, w_, "term") + 8
    f.path("M 556 259 L 624 259", INK, 2, arrow=True)
    f.text(590, 242, "invert", "l")
    assert inv["failover"] == [0, 2]
    f.text(660, 104, "INVERTED   word → documents that contain it", "k", anchor="start")
    for i, (t, ds) in enumerate(inv.items()):
        y = 124 + i * 50
        f.chip(660, y, t, "term", minw=110)
        f.line(782, y + 17, 808, y + 17, FAINT, 1.4, arrow=True)
        x = 820
        for d in ds:
            x += f.chip(x, y, str(d), "doc", minw=38) + 8
    legend(f, 660, 440, [("term", "word"), ("doc", "doc ID")])
    f.save("01-forward-vs-inverted.svg")


# 02 Intersection, one comparison per row -------------------------------------------------
def intersection():
    a, b = [2, 5, 8, 13, 21, 34], [5, 13, 40]
    f = Fig(1200, 500, "redis AND failover, one comparison per row")
    xa, xb, step = 90, 480, 56
    f.text(xa, 100, "redis", "h", anchor="start", fill=TERM_TEXT)
    f.text(xb, 100, "failover", "h", anchor="start", fill=TERM_TEXT)
    f.text(700, 100, "what happens", "k", anchor="start")
    f.text(1040, 100, "answer", "k", anchor="start")
    i = j = n = 0
    out = []
    while i < len(a) and j < len(b):
        y = 118 + n * 58
        f.text(48, y + 23, str(n + 1), "m")
        same = a[i] == b[j]
        for vals, pos, x0 in ((a, i, xa), (b, j, xb)):
            for k, v in enumerate(vals):
                x = x0 + k * step
                if k < pos:
                    f.chip(x, y, str(v), "skip", minw=46)
                else:
                    f.chip(x, y, str(v), "hit" if k == pos and same else "doc", minw=46)
                if k == pos:
                    f.rect(x - 1, y - 1, 48, 36, "none", INK, 2.4, 8)
        if same:
            out.append(a[i])
            msg = f"{a[i]} = {b[j]}: keep {a[i]}, move both"
            i, j = i + 1, j + 1
        else:
            assert a[i] < b[j]
            msg = f"{a[i]} < {b[j]}: move redis"
            i += 1
            if i == len(a):
                msg += ", which is now empty"
        f.text(700, y + 23, msg, "li", anchor="start")
        f.text(1040, y + 23, ", ".join(map(str, out)) if out else "none yet", "mb" if out else "l", anchor="start",
               fill=DOC_TEXT if out else None)
        n += 1
    assert out == [5, 13] and n == 6
    f.rect(90, 468, 30, 18, "none", INK, 2.2, 6)
    f.text(130, 483, "current ID in each list", "l", anchor="start")
    f.rect(330, 468, 30, 18, "#ffffff", FAINT, 1.4, 6, "4 4")
    f.text(370, 483, "already passed", "l", anchor="start")
    f.save("02-intersection.svg")


# 03 Analyzer ---------------------------------------------------------------------
def analyzer():
    f = Fig(1200, 470, "A title and a query, analyzed the same way")
    rows = [("text", None, ["Redis Failover: Running Replicas!"], "plain"),
            ("split", "on spaces and punctuation", ["Redis", "Failover", "Running", "Replicas"], "plain"),
            ("lowercase", None, ["redis", "failover", "running", "replicas"], "plain"),
            ("stem", "running → run, replicas → replica", ["redis", "failover", "run", "replica"], "term")]
    for i, (label, note, chips, kind) in enumerate(rows):
        y = 92 + i * 70
        f.text(40, y + 23, label, "h", anchor="start")
        x = 170
        for c in chips:
            x += f.chip(x, y, c, kind) + 10
        if note:
            f.text(x + 14, y + 23, note, "l", anchor="start")
        if i:
            f.line(150, y - 30, 150, y - 6, FAINT, 1.4, arrow=True)
    y = 392
    f.line(40, y - 18, 1160, y - 18, HAIR, 1)
    f.text(40, y + 23, "query", "h", anchor="start")
    x = 170
    x += f.chip(x, y, '"running replica"', "plain") + 14
    f.line(x, y + 17, x + 40, y + 17, FAINT, 1.4, arrow=True)
    x += 54
    for c in ["run", "replica"]:
        x += f.chip(x, y, c, "term") + 10
    f.text(x + 14, y + 23, "the same three steps", "l", anchor="start")
    f.save("03-analyzer.svg")


# 04 BM25 saturation ------------------------------------------------------------------
def saturation():
    f = Fig(1200, 500, "Term frequency score as a word repeats in one document")
    x0, y0, xw, yh = 140, 420, 900, 300
    X = lambda v: x0 + v / 20 * xw
    Y = lambda s: y0 - s / 2.4 * yh
    f.line(x0, y0, x0 + xw + 20, y0, INK, 1.4)
    f.line(x0, y0, x0, y0 - yh - 10, INK, 1.4)
    for v in (0, 1, 2, 5, 10, 15, 20):
        f.line(X(v), y0, X(v), y0 + 6, INK, 1.4)
        f.text(X(v), y0 + 26, str(v), "m")
    f.text(x0 + xw / 2, y0 + 52, "times the word appears in the document  (f)", "l")
    for s in (0, 1, 2):
        f.text(x0 - 14, Y(s) + 5, f"{s:.1f}", "m", anchor="end")
    f.line(x0, Y(2.2), x0 + xw, Y(2.2), FAINT, 1.4, "6 5")
    f.text(x0 + xw + 14, Y(2.2) + 5, "ceiling 2.2 = k1 + 1", "li", anchor="start")
    # raw count, scaled so f = 1 scores 1.0; it leaves the chart at f = 2.4
    f.line(X(0), Y(0), X(2.4), Y(2.4), FAINT, 2)
    f.text(X(2.4) + 12, Y(2.4) + 14, "raw count", "l", anchor="start")
    assert [round(tf(k), 2) for k in (1, 5, 20)] == [1.0, 1.77, 2.08] and round(tf(2), 3) == 1.375
    pts = []
    for i in range(0, 201):
        v = i / 10
        pts.append((X(v), Y(v * 2.2 / (v + 1.2))))
    f.path("M " + " L ".join(f"{a:.1f} {b:.1f}" for a, b in pts), INK, 2.6)
    for v, s in ((1, 1.00), (2, 1.38), (5, 1.77), (20, 2.08)):
        y = Y(v * 2.2 / (v + 1.2))
        f.circle(X(v), y, 5.5, INK, INK)
        f.text(X(v) + (14 if v < 20 else -14), y + 22, f"{s:.2f}", "mb", anchor="start" if v < 20 else "end")
    f.text(X(9), Y(1.55), "BM25 term frequency part", "h", anchor="start")
    f.text(X(9), Y(1.55) + 22, "k1 = 1.2, document of average length", "l", anchor="start")
    f.save("04-bm25-saturation.svg")


# 05 Term dictionary ------------------------------------------------------------------
def term_dictionary():
    f = Fig(1200, 560, 'Looking up "redis": from a prefix to a block to a posting list')
    f.text(40, 100, "TERM INDEX (.tip)", "k", anchor="start")
    f.text(40, 124, "block prefixes, usually cached in RAM", "l", anchor="start")
    nodes = {"root": (70, 290, ""), "q": (170, 190, "q"), "r": (170, 290, "r"), "s": (170, 390, "s"),
             "a": (290, 220, "a"), "e": (290, 290, "e"), "o": (290, 360, "o")}
    edges = [("root", "q"), ("root", "r"), ("root", "s"), ("r", "a"), ("r", "e"), ("r", "o")]
    hot = {("root", "r"), ("r", "e")}
    for a, b in edges:
        (x1, y1, _), (x2, y2, _) = nodes[a], nodes[b]
        on = (a, b) in hot
        f.line(x1, y1, x2, y2, TERM if on else HAIR, 3 if on else 1.6)
    for k, (x, y, ch) in nodes.items():
        on = k in {"root", "r", "e"}
        f.circle(x, y, 19, TERM_SOFT if on else "#ffffff", TERM if on else FAINT, 1.8)
        f.text(x, y + 6, ch, "c", fill=TERM_TEXT if on else INK)
    f.text(322, 226, "block 6", "l", anchor="start")
    f.text(322, 366, "block 8", "l", anchor="start")
    bx, by = 470, 160
    f.text(bx, 100, "TERM DICTIONARY (.tim)", "k", anchor="start")
    f.text(bx, 124, "sorted terms, read one block at a time", "l", anchor="start")
    f.rect(bx, by, 370, 300, CARD, rx=10)
    f.text(bx + 20, by + 32, 'block 7: terms starting "re"', "h", anchor="start")
    f.text(bx + 20, by + 64, "suffix", "l", anchor="start")
    f.text(bx + 130, by + 64, "full term", "l", anchor="start")
    f.text(bx + 240, by + 64, ".doc offset", "l", anchor="start")
    rows = [("dis", "redis", 4096), ("pair", "repair", 3108864), ("plica", "replica", 3142656), ("start", "restart", 3157504)]
    assert [t for _, t, _ in rows] == sorted(t for _, t, _ in rows) and all("re" + x == t for x, t, _ in rows)
    assert rows[1][2] - rows[0][2] > DF["redis"]  # about 1 byte per redis posting
    for i, (suffix, term, off) in enumerate(rows):
        y = by + 78 + i * 52
        f.chip(bx + 16, y, suffix, "term" if i == 0 else "plain", minw=84)
        f.text(bx + 130, y + 23, term, "mb" if i == 0 else "m", anchor="start", fill=TERM_TEXT if i == 0 else None)
        f.text(bx + 240, y + 23, f"{off}", "mb" if i == 0 else "m", anchor="start", fill=DOC_TEXT if i == 0 else None)
    f.line(310, 290, bx - 8, 290, TERM, 2, arrow=True)
    f.text(388, 278, "re → block 7", "li")
    px = 900
    f.text(px, 100, "POSTINGS (.doc)", "k", anchor="start")
    f.text(px, 124, "doc IDs and frequencies", "l", anchor="start")
    f.rect(px, 190, 260, 130, DOC_SOFT, rx=10)
    f.text(px + 20, 222, "offset 4096", "mb", anchor="start", fill=DOC_TEXT)
    f.text(px + 20, 252, "redis: 2, 5, 8, 13, 21, …", "m", anchor="start")
    f.text(px + 20, 286, "found in 3,000,000 docs", "l", anchor="start")
    f.line(bx + 300, by + 95, px - 8, by + 95, DOC, 2, arrow=True)
    f.text(40, 510, "1  Follow r → e. The prefix re gives block 7.", "li", anchor="start")
    f.text(470, 510, "2  Find the suffix dis in block 7.", "li", anchor="start")
    f.text(900, 510, "3  Read from offset 4096.", "li", anchor="start")
    f.save("05-term-dictionary.svg")


# 06 Gap encoding ---------------------------------------------------------------------
def gaps():
    f = Fig(1200, 440, "Five doc IDs stored as gaps, 9 bits each")
    ids = [1, 9, 420, 421, 900]
    gs = [a - b for a, b in zip(ids, [0] + ids)]
    assert gs == [1, 8, 411, 1, 479] and max(gs).bit_length() == 9
    f.text(40, 126, "doc IDs", "h", anchor="start")
    f.text(40, 196, "gaps", "h", anchor="start")
    for i, (a, g) in enumerate(zip(ids, gs)):
        x = 190 + i * 120
        f.chip(x, 102, str(a), "doc", center=True, minw=70)
        f.chip(x, 172, str(g), "doc", center=True, minw=70)
        f.text(x, 160, f"{a} − {ids[i-1] if i else 0}", "m")
    f.text(820, 126, "sorted, so every gap is positive", "l", anchor="start")
    f.text(820, 196, "largest gap 479 needs 9 bits", "l", anchor="start")
    # bit bars
    u = 6
    y1, y2 = 290, 380
    f.text(40, y1 - 18, "raw   5 × 32 bits = 160 bits", "mb", anchor="start")
    for i in range(5):
        f.rect(40 + i * 32 * u, y1, 32 * u - 4, 30, CARD, rx=4)
    f.text(40, y2 - 18, "packed   5 × 9 bits = 45 bits", "mb", anchor="start", fill=DOC_TEXT)
    for i in range(5):
        f.rect(40 + i * 9 * u, y2, 9 * u - 4, 30, DOC, rx=4)
    f.text(40 + 45 * u + 24, y2 + 21, "the block header stores the width, 9", "l", anchor="start")
    f.save("06-gap-encoding.svg")


# 07 Skip data and next-GEQ ----------------------------------------------------------
def skips():
    f = Fig(1200, 520, "quorum AND redis: one redis block decoded for each lookup")
    lasts = [1900, 4100, 6050, 9800, 14200, 20700, 26300, 31000]
    look = {5012: 5012, 20450: 20466, 30877: 30877}
    hit = {}
    for d, found in look.items():
        i = next(k for k, last in enumerate(lasts) if last >= d)
        assert found <= lasts[i]
        hit[i] = (d, found)
    assert sorted(hit) == [2, 5, 7]
    bw, gap, x0, yb = 112, 6, 40, 290
    f.chip(x0, 92, "quorum", "term", minw=110)
    f.chip(x0, yb, "redis", "term", minw=110)
    f.text(x0, yb + 64, "128 IDs per block", "l", anchor="start")
    f.text(x0, yb + 124, "ID returned", "h", anchor="start")
    bx0 = 180
    for i, last in enumerate(lasts):
        x = bx0 + i * (bw + gap)
        cx, on = x + bw / 2, i in hit
        f.text(cx, yb - 14, f"last {last:,}", "mb" if on else "m", fill=DOC_TEXT if on else None)
        f.rect(x, yb, bw, 46, DOC_SOFT if on else "#ffffff", None if on else FAINT, 1.4, 7, None if on else "4 4")
        f.text(cx, yb + 21, f"block {i}", "li" if on else "l", fill=DOC_TEXT if on else FAINT)
        f.text(cx, yb + 39, "decoded" if on else "skipped", "li" if on else "l", fill=DOC_TEXT if on else FAINT)
        if on:
            d, found = hit[i]
            f.chip(cx, 92, f"{d:,}", "doc", center=True, minw=80)
            f.line(cx, 130, cx, yb - 34, DOC, 1.8, arrow=True)
            f.text(cx + 8, 200, "advance", "l", anchor="start")
            f.line(cx, yb + 50, cx, yb + 96, DOC, 1.8, arrow=True)
            f.chip(cx, yb + 102, f"{found:,}", "hit" if found == d else "doc", center=True, minw=80)
            f.text(cx, yb + 160, "match" if found == d else "no match", "li")
    f.text(x0, 494, "The blocks are a small part of the redis list. The last ID of one block is the starting point for the next.", "l", anchor="start")
    f.save("07-skip-jumps.svg")


# 08 Block-Max WAND -------------------------------------------------------------------
def blockmax():
    f = Fig(1200, 560, "redis OR failover: the highest possible score in each doc ID range")
    theta = 15.0
    fo = [(0, 21000, 8.0), (21000, 42000, 11.5)]
    re_ = [(0, 9000, 4.2), (9000, 15000, 6.8), (15000, 28000, 3.9), (28000, 34000, 6.1), (34000, 42000, 4.4)]
    assert all(m < 2.2 * idf(DF["failover"]) for *_, m in fo) and all(m < 2.2 * idf(DF["redis"]) for *_, m in re_)
    cuts = sorted({c for a, b, _ in fo + re_ for c in (a, b)})
    X = lambda d: 180 + d / 42000 * 960
    wins = []
    for a, b in zip(cuts, cuts[1:]):
        m = lambda rows: next(v for lo, hi, v in rows if lo <= a and b <= hi)
        wins.append((a, b, m(fo), m(re_)))
    totals = [round(x + y, 1) for *_, x, y in wins]
    assert totals == [12.2, 14.8, 11.9, 15.4, 17.6, 15.9]
    live = [(a, b) for (a, b, *_), t in zip(wins, totals) if t > theta]
    for label, rows, y in (("failover", fo, 104), ("redis", re_, 190)):
        f.chip(40, y + 8, label, "term", minw=110)
        for k, (a, b, m) in enumerate(rows):
            on = any(a < hi and lo < b for lo, hi in live)
            f.rect(X(a) + 2, y, X(b) - X(a) - 4, 52, TERM_SOFT if on else "#ffffff", None if on else FAINT, 1.4, 7, None if on else "4 4")
            c = (X(a) + X(b)) / 2
            f.text(c, y + 23, f"{label[0].upper()}{k}", "h", fill=TERM_TEXT if on else MUTED)
            f.text(c, y + 43, f"max {m}", "m")
    for c in cuts:
        f.line(X(c), 90, X(c), 262, HAIR, 1.2, "3 4")
        f.text(X(c), 282, f"{c:,}", "m")
    f.text(40, 282, "doc ID", "l", anchor="start")
    y0, s = 490, 8.6
    for (a, b, x, y), t in zip(wins, totals):
        on = t > theta
        w = X(b) - X(a) - 16
        if on:
            f.rect(X(a) + 8, y0 - x * s, w, x * s, TERM, rx=0)
            f.rect(X(a) + 8, y0 - t * s, w, y * s, TERM_SOFT, rx=0)
        else:
            f.rect(X(a) + 8, y0 - t * s, w, t * s, "#ffffff", FAINT, 1.4, 0, "4 4")
        c = (X(a) + X(b)) / 2
        f.text(c, y0 - 30, f"{t}", "mb", fill="#ffffff" if on else MUTED)
        f.text(c, y0 + 22, "check" if on else "skip", "h" if on else "l", fill=DOC_TEXT if on else MUTED)
    f.line(X(0), y0, X(42000), y0, INK, 1.4)
    f.line(X(0), y0 - theta * s, X(42000), y0 - theta * s, INK, 1.6, "7 5")
    f.text(X(0) - 12, y0 - theta * s + 5, "θ = 15.0", "mb", anchor="end")
    f.text(40, y0 - 40, "combined", "l", anchor="start")
    f.text(40, y0 - 20, "maximum", "l", anchor="start")
    f.rect(180, 530, 26, 18, TERM, rx=5)
    f.text(216, 544, "failover block maximum", "l", anchor="start")
    f.rect(430, 530, 26, 18, TERM_SOFT, rx=5)
    f.text(466, 544, "redis block maximum", "l", anchor="start")
    f.rect(660, 530, 26, 18, "#ffffff", FAINT, 1.4, 5, "4 4")
    f.text(696, 544, "skipped. Block sizes are simplified.", "l", anchor="start")
    f.save("08-block-max-wand.svg")


# 09 Positions ------------------------------------------------------------------------
def positions():
    f = Fig(1200, 500, 'Looking for "redis failover" in two matching documents')
    X = lambda p: 230 + p * 44
    docs = [("doc 5", [0, 5, 12], [6, 13], 100), ("doc 13", [3], [20], 310)]
    for name, rp, fp, y in docs:
        found = [p for p in rp if p + 1 in fp]
        f.text(40, y, name, "h", anchor="start", fill=DOC_TEXT)
        f.text(110, y, "position", "l", anchor="start")
        for p in range(21):
            f.text(X(p), y, str(p), "m")
        for t, ps, yy in (("redis", rp, y + 18), ("failover", fp, y + 92)):
            f.chip(40, yy, t, "term", minw=110)
            f.line(X(0) - 20, yy + 17, X(20) + 20, yy + 17, HAIR, 1.4)
            for p in ps:
                on = p in found if t == "redis" else p - 1 in found
                f.chip(X(p), yy, str(p), "hit" if on else "doc", center=True, minw=40)
        for p in found:
            f.line(X(p), y + 54, X(p + 1) - 4, y + 87, DOC, 1.8, arrow=True)
            f.text(X(p + 1) + 4, y + 70, "+1", "mb", anchor="start", fill=DOC_TEXT)
        f.text(X(20) + 26, y - 26, f"{len(found)} phrase match" + ("" if len(found) == 1 else "es"), "h", anchor="end",
               fill=DOC_TEXT if found else MUTED)
        assert found == ([5, 12] if name == "doc 5" else [])
    f.save("09-positions.svg")


# 10 Filter bitsets -------------------------------------------------------------------
def bitsets():
    f = Fig(1200, 520, "Checking two filters before scoring redis matches")
    tenant, status = "111100110011", "010110111010"
    both = "".join("1" if a == b == "1" else "0" for a, b in zip(tenant, status))
    redis = [1, 2, 4, 7, 8, 10]
    keep = [d for d in redis if both[d] == "1"]
    assert keep == [1, 7, 10] and [d for d in range(12) if both[d] == "1"] == [1, 3, 6, 7, 10]
    x0, cw = 260, 66
    f.text(40, 98, "doc ID", "l", anchor="start")
    for i in range(12):
        f.text(x0 + i * cw + 26, 98, str(i), "m")
    for j, (label, bits) in enumerate((("tenant = acme", tenant), ("status = open", status), ("both filters", both))):
        y = 112 + j * 56 + (16 if j == 2 else 0)
        f.text(40, y + 27, label, "h", anchor="start")
        for i, b in enumerate(bits):
            on = b == "1"
            f.rect(x0 + i * cw, y, 52, 40, DOC_SOFT if on else CARD, rx=6)
            f.text(x0 + i * cw + 26, y + 26, b, "c", fill=DOC_TEXT if on else FAINT)
    f.line(40, 230, x0 + 12 * cw - 14, 230, INK, 1.2)
    f.text(x0 + 12 * cw + 2, 235, "AND", "k", anchor="start")
    f.text(40, 365, "redis posting list", "h", anchor="start")
    f.text(40, 460, "result", "h", anchor="start")
    for d in redis:
        c = x0 + d * cw + 26
        on = d in keep
        f.line(c, 336, c, 286, DOC if on else FAINT, 1.8, None if on else "4 4", arrow=True)
        f.chip(c, 342, str(d), "doc" if on else "skip", center=True, minw=50)
        if on:
            f.line(c, 384, c, 430, DOC, 1.8, arrow=True)
            f.chip(c, 438, str(d), "hit", center=True, minw=50)
        f.text(c, 494 if on else 396, "score" if on else "skip", "li" if on else "l")
    f.text(x0 + 12 * cw + 8, 318, "check the bit", "l", anchor="start")
    f.save("10-filter-bitsets.svg")


# 11 Segments and merges --------------------------------------------------------------
def segments():
    f = Fig(1200, 590, "Updating T-802 and adding T-804, then merging the segments")
    seg_a = [("T-801", "redis cluster failover", True), ("T-802", "redis cache eviction", False), ("T-803", "cache failover plan", True)]
    seg_b = [("T-802", "redis cache failover", True), ("T-804", "redis quorum loss", True)]
    merged = [d for d in seg_a + seg_b if d[2]]

    def postings(docs, t):
        return [i for i, (_, words, _) in enumerate(docs) if t in words.split()]
    assert [d[0] for d in merged] == ["T-801", "T-803", "T-802", "T-804"]
    assert postings(merged, "redis") == [0, 2, 3] and postings(merged, "failover") == [0, 1, 2]

    def segment(x, title, docs, note=None):
        f.text(x, 130, title, "h", anchor="start")
        f.rect(x, 144, 336, 24 + len(docs) * 46, CARD, rx=10)
        for i, (ticket, words, live) in enumerate(docs):
            y = 156 + i * 46
            f.chip(x + 12, y, str(i), "doc" if live else "skip", minw=38)
            col = None if live else FAINT
            f.text(x + 62, y + 23, ticket, "mb", anchor="start", fill=col)
            f.text(x + 120, y + 23, words, "li", anchor="start", fill=col)
            if not live:
                f.line(x + 60, y + 18, x + 252, y + 18, MUTED, 1.4)
                f.text(x + 324, y + 23, "deleted", "l", anchor="end")
        y = 376
        for t in ("redis", "failover"):
            f.chip(x, y, t, "term", minw=100)
            xx = x + 116
            for d in postings(docs, t):
                xx += f.chip(xx, y, str(d), "doc" if docs[d][2] else "skip", minw=38) + 8
            y += 46
    f.text(40, 92, "BEFORE THE MERGE   numbers on the left are doc IDs", "k", anchor="start")
    f.text(824, 92, "AFTER THE MERGE", "k", anchor="start")
    segment(40, "segment A", seg_a)
    segment(410, "segment B", seg_b)
    segment(824, "segment C", merged)
    f.line(762, 220, 812, 220, INK, 1.8, arrow=True)
    f.text(787, 206, "merge", "l")
    f.line(40, 488, 1160, 488, HAIR, 1)
    f.text(40, 520, "new doc IDs", "h", anchor="start")
    f.text(170, 520, "A0 → C0     A1 is dropped     A2 → C1     B0 → C2     B1 → C3", "m", anchor="start")
    f.text(40, 556, "redis list", "h", anchor="start")
    f.text(170, 556, "A [0, 1] and B [0, 1]  →  C [0, 2, 3]", "m", anchor="start")
    f.save("11-segments.svg")


# 12 Write lifecycle ------------------------------------------------------------------
def lifecycle():
    f = Fig(1200, 400, "One new ticket, from request to commit")
    xs = [("index request", 140), ("translog fsync, ack", 400), ("refresh, about 1 s", 660), ("commit", 920)]
    y = 140
    f.line(80, y, 1140, y, INK, 1.6, arrow=True)
    f.text(1140, y - 14, "time", "l", anchor="end")
    for label, x in xs:
        f.circle(x, y, 7, INK, INK)
        f.text(x, y - 20, label, "h")
    bands = [("survives a crash", 400, "a restart replays the translog"),
             ("a query can find it", 660, "the refresh opened its new segment"),
             ("segment fsynced", 920, "saved in the commit")]
    for j, (label, start, note) in enumerate(bands):
        yy = 196 + j * 62
        f.text(40, yy + 25, label, "li", anchor="start")
        f.rect(200, yy, start - 200, 38, CARD, rx=6)
        f.text(200 + (start - 200) / 2, yy + 25, "no", "l", fill=FAINT)
        f.rect(start, yy, 1140 - start, 38, DOC if j == 1 else DOC_SOFT, rx=6)
        f.text(start + 16, yy + 25, note, "li", anchor="start", fill="#ffffff" if j == 1 else DOC_TEXT)
    f.save("12-write-lifecycle.svg")


# 13 Scatter gather ------------------------------------------------------------------
def scatter():
    f = Fig(1200, 500, "Finding the top 3 across four shards")
    tops = [[8.1, 6.0, 4.2], [9.3, 5.5, 5.1], [7.7, 7.2, 3.9], [6.4, 6.1, 2.8]]
    every = sorted(((v, i) for i, t in enumerate(tops) for v in t), reverse=True)
    best = every[:3]
    assert best == [(9.3, 1), (8.1, 0), (7.7, 2)]
    for x, t, sub in ((40, "1  SEND", "query to every shard"), (270, "2  SEARCH", "each shard finds its top 3"),
                      (690, "3  MERGE", "12 doc IDs and scores"), (940, "4  FETCH", "3 documents to show")):
        f.text(x, 96, t, "k", anchor="start")
        f.text(x, 120, sub, "l", anchor="start")
    f.rect(40, 256, 140, 70, CARD, rx=10)
    f.text(110, 297, "coordinator", "h")
    f.rect(690, 206, 150, 170, CARD, rx=10)
    f.text(765, 236, "coordinator", "h")
    for k, (v, i) in enumerate(best):
        f.chip(765, 250 + k * 40, f"{v}", "hit", center=True, minw=70)
    for i, t in enumerate(tops):
        y = 146 + i * 82
        c = y + 29
        f.line(184, 291, 262, c, FAINT, 1.4, arrow=True)
        f.rect(270, y, 130, 58, "#ffffff", FAINT, 1.4, 10)
        f.text(335, y + 25, f"shard {i}", "h")
        f.text(335, y + 46, "one copy", "l")
        for k, v in enumerate(t):
            f.chip(420 + k * 64, c - 17, f"{v}", "hit" if (v, i) in best else "doc", minw=56)
        f.line(612, c, 682, 291, FAINT, 1.4, arrow=True)
        row = next(((k, v) for k, (v, j) in enumerate(best) if j == i), None)
        if row:
            f.line(844, 267 + row[0] * 40, 932, c, DOC, 1.8, arrow=True)
            f.rect(940, y, 220, 58, DOC_SOFT, rx=10)
            f.text(1050, c + 6, f"shard {i}: document with {row[1]}", "li", fill=DOC_TEXT)
        else:
            f.rect(940, y, 220, 58, "#ffffff", FAINT, 1.4, 10, "4 4")
            f.text(1050, c + 6, f"shard {i}: nothing to fetch", "l")
    f.text(40, 482, "Dark blue scores are in the overall top 3. These scores use the same IDF on every shard.", "l", anchor="start")
    f.save("13-scatter-gather.svg")


# 13a Rebuild with concurrent changes -------------------------------------------------
def rebuild():
    f = Fig(1200, 520, "Building a new index while tickets change")
    lanes = [("change log", 140), ("database scan", 230), ("new index", 320)]
    for label, y in lanes:
        f.text(40, y + 6, label, "h", anchor="start")
    f.line(190, 140, 1150, 140, INK, 1.6, arrow=True)
    f.text(1150, 124, "time", "l", anchor="end")

    def event(x, pos, label):
        f.circle(x, 140, 7, DOC, DOC)
        f.text(x, 120, str(pos), "mb", fill=DOC_TEXT)
        f.text(x, 168, label, "li")
    f.line(230, 96, 230, 440, INK, 1.4, "6 5")
    f.text(240, 100, "saved position 500", "li", anchor="start")
    events = [(420, 520, "T-801 v6 deleted"), (560, 530, "T-802 updated to v8"), (760, 540, "T-900 v1 created")]
    for e in events:
        event(*e)
    f.rect(250, 208, 560, 44, CARD, rx=8)
    for x, t in ((340, "reads T-801 v5"), (660, "reads T-802 v8")):
        f.circle(x, 230, 5, INK, INK)
        f.text(x + 12, 235, t, "li", anchor="start")
    f.rect(250, 298, 560, 44, TERM_SOFT, rx=8)
    f.text(530, 325, "write the tickets found by the scan", "li", fill=TERM_TEXT)
    f.rect(826, 298, 310, 44, DOC, rx=8)
    f.text(981, 325, "replay changes after 500", "li", fill="#ffffff")

    index = {"T-801": 5, "T-802": 8}
    log = [(520, "T-801", 6, "delete"), (530, "T-802", 8, "write"), (540, "T-900", 1, "write")]
    notes = []
    for pos, t, v, op in log:
        if v <= index.get(t, 0):
            notes.append(f"{pos}: skip {t} v{v}, already there")
        elif op == "delete":
            del index[t]
            notes.append(f"{pos}: delete {t}")
        else:
            index[t] = v
            notes.append(f"{pos}: add {t} v{v}")
    assert index == {"T-802": 8, "T-900": 1} and "skip" in notes[1]
    f.text(250, 382, "after the scan", "k", anchor="start")
    f.text(250, 410, "T-801 v5", "m", anchor="start")
    f.text(250, 436, "T-802 v8", "m", anchor="start")
    f.text(826, 382, "what the replay does", "k", anchor="start")
    for i, n in enumerate(notes):
        f.text(826, 410 + i * 26, n, "m", anchor="start")
    f.text(40, 498, "final result", "h", anchor="start")
    f.text(250, 498, "T-802 v8 and T-900 v1", "mb", anchor="start", fill=DOC_TEXT)
    f.save("13a-rebuild.svg")


# 14 Hybrid retrieval -----------------------------------------------------------------
def hybrid():
    f = Fig(1200, 360, "Combining keyword and vector search")
    def box(x, y, w, h, t, sub, fill=CARD, col=INK):
        f.rect(x, y, w, h, fill, rx=10)
        f.text(x + w / 2, y + h / 2 - 2, t, "h", fill=col)
        if sub:
            f.text(x + w / 2, y + h / 2 + 20, sub, "l")
    box(40, 168, 120, 64, "query", None)
    box(230, 96, 270, 72, "keyword search", "BM25, top 100", TERM_SOFT, TERM_TEXT)
    box(230, 232, 270, 72, "vector search", "HNSW, top 100")
    box(580, 168, 150, 64, "RRF", "1 / (60 + rank)")
    box(800, 168, 170, 64, "cross-encoder", "scores the top 100")
    box(1040, 168, 120, 64, "top 10", None, DOC, "#ffffff")
    f.path("M 160 190 C 190 190 190 132 222 132", INK, 1.6, arrow=True)
    f.path("M 160 210 C 190 210 190 268 222 268", INK, 1.6, arrow=True)
    f.path("M 500 132 C 540 132 540 190 572 190", INK, 1.6, arrow=True)
    f.path("M 500 268 C 540 268 540 210 572 210", INK, 1.6, arrow=True)
    f.line(730, 200, 792, 200, INK, 1.6, arrow=True)
    f.line(970, 200, 1032, 200, INK, 1.6, arrow=True)
    f.text(365, 84, "finds exact words and IDs", "l")
    f.text(365, 330, "finds similar meanings", "l")
    f.save("14-hybrid.svg")


# 15 One page map ---------------------------------------------------------------------
def one_page():
    f = Fig(1200, 610, "How the parts of a search index fit together")

    def row(y, label, items):
        f.text(40, y + 22, label, "k", anchor="start")
        x = 150
        for i, it in enumerate(items):
            w = f.chip(x, y, it, "plain", cls="li")
            if i < len(items) - 1:
                f.line(x + w + 4, y + 17, x + w + 24, y + 17, FAINT, 1.4, arrow=True)
            x += w + 30
    row(86, "SYNC", ["database commit", "outbox or CDC", "indexer, with version checks", "index request"])
    row(146, "WRITE", ["document", "analyzer", "memory buffer + translog", "refresh", "segment", "merge"])
    f.rect(150, 210, 1010, 214, "#ffffff", HAIR, 1.4, 14)
    f.text(40, 238, "SEGMENT", "k", anchor="start")
    f.text(176, 242, "term dictionary", "h", anchor="start")
    f.text(176, 264, "block prefix → block → term", "l", anchor="start")
    f.chip(176, 278, "redis", "term")
    f.line(256, 295, 432, 295, FAINT, 1.4, arrow=True)
    f.text(440, 242, "posting list, sorted by doc ID", "h", anchor="start")
    f.text(440, 264, "gaps in blocks, with skip data and impacts", "l", anchor="start")
    for k in range(4):
        f.rect(440 + k * 160, 278, 150, 34, DOC_SOFT, rx=7)
        f.text(515 + k * 160, 300, f"block {k}", "li", fill=DOC_TEXT)
    f.text(176, 354, "also in each segment", "h", anchor="start")
    x = 176
    for it in ["positions", "BKD trees", "doc values", "stored fields", "live-docs bitmap"]:
        x += f.chip(x, 368, it, "plain", cls="li") + 12
    row(452, "SEARCH", ["query", "analyzer", "find terms and filters", "filter, skip and score", "top k for this shard"])
    row(518, "SHARDS", ["coordinator", "one copy of each shard", "combine top k", "fetch documents"])
    f.save("15-one-page-map.svg")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for fn in (book_index, intersection, analyzer, saturation, term_dictionary, gaps, skips,
               blockmax, positions, bitsets, segments, lifecycle, scatter, rebuild, hybrid, one_page):
        fn()
    print("wrote", len(list(OUT.glob("*.svg"))), "svgs to", OUT)
