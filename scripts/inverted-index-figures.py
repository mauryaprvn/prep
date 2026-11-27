"""Figures for markdown/system-design/09-specialized-structures/03-inverted-index.md.

Usage: python3 scripts/inverted-index-figures.py
Writes to markdown/system-design/09-specialized-structures/assets/inverted-index/.

Colour roles, the same in every figure:
  saffron      a word or term
  steel blue   a document or document ID (solid blue = the answer)
  grey dashed  work the engine skips: never read, never decoded, never scored
"""
import html
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "markdown/system-design/09-specialized-structures/assets/inverted-index"

INK = "#22262e"; MUTED = "#6b7280"; FAINT = "#a3a9b3"; HAIR = "#dde1e6"; CARD = "#f3f4f6"
TERM = "#c98a0b"; TERM_SOFT = "#fdf0cf"; TERM_TEXT = "#7a5200"
DOC = "#3a6ea5"; DOC_SOFT = "#e1ecf8"; DOC_TEXT = "#1d4a7a"
SANS = 'ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, &quot;Segoe UI&quot;, sans-serif'
MONO = 'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace'
MARKERS = {INK: "mi", MUTED: "mm", FAINT: "mf", TERM: "mt", DOC: "md"}
CW = 9.6  # width of one 16px monospace character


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
    f = Fig(1200, 470, "Three documents, stored two ways")
    docs = [("1", ["redis", "cluster", "failover"]),
            ("2", ["redis", "cache", "eviction"]),
            ("3", ["cache", "failover", "plan"])]
    f.text(60, 104, "FORWARD   document → its words", "k", anchor="start")
    for i, (d, words) in enumerate(docs):
        y = 150 + i * 92
        f.chip(60, y, f"doc {d}", "doc")
        x = 150
        for w_ in words:
            x += f.chip(x, y, w_, "term") + 8
    f.path("M 556 245 L 624 245", INK, 2, arrow=True)
    f.text(590, 228, "flip", "l")
    inv = [("redis", "1 2"), ("cluster", "1"), ("failover", "1 3"),
           ("cache", "2 3"), ("eviction", "2"), ("plan", "3")]
    f.text(660, 104, "INVERTED   word → documents that contain it", "k", anchor="start")
    for i, (t, ds) in enumerate(inv):
        y = 124 + i * 50
        f.chip(660, y, t, "term", minw=110)
        f.line(782, y + 17, 808, y + 17, FAINT, 1.4, arrow=True)
        x = 820
        for d in ds.split():
            x += f.chip(x, y, d, "doc", minw=38) + 8
    legend(f, 60, 440, [("term", "word"), ("doc", "document ID")])
    f.save("01-forward-vs-inverted.svg")


# 02 Intersection on a number line -------------------------------------------------
def intersection():
    f = Fig(1200, 430, "redis AND failover: two sorted lists, two pointers")
    X = lambda v: 230 + v * 21
    lists = [("redis", [2, 5, 8, 13, 21, 34], 112), ("failover", [5, 13, 40], 212)]
    hits = {5, 13}
    for t, ids, y in lists:
        f.chip(40, y, t, "term", minw=110)
        f.line(X(0) - 20, y + 17, X(42) + 20, y + 17, HAIR, 1.4)
        for v in ids:
            f.chip(X(v), y, str(v), "hit" if v in hits else "doc", center=True, minw=42)
    for v in sorted(hits):
        f.line(X(v), 150, X(v), 208, DOC, 1.8, "4 4")
        f.line(X(v), 250, X(v), 302, DOC, 1.8, arrow=True)
    f.chip(40, 312, "answer", "plain", minw=110)
    for v in sorted(hits):
        f.chip(X(v), 312, str(v), "hit", center=True, minw=42)
    f.text(40, 392, "Point at the head of each list. Equal: emit and move both. Unequal: move the pointer on the smaller ID.", "li", anchor="start")
    f.text(40, 418, "Each list is read left to right once, so the cost is the two lengths added together.", "l", anchor="start")
    f.save("02-intersection.svg")


# 03 Analyzer ---------------------------------------------------------------------
def analyzer():
    f = Fig(1200, 470, "The analyzer turns a title into terms")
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
    f.text(x + 14, y + 23, "the same steps, so the query terms match the stored terms", "l", anchor="start")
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
    f.text(X(2.4) + 12, Y(2.4) + 14, "raw count: keeps climbing, so stuffing a word pays", "l", anchor="start")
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
    f = Fig(1200, 520, "Finding a term: walk the automaton in RAM, read one block on disk")
    f.text(40, 100, "RAM   shared prefixes are stored once", "k", anchor="start")
    nodes = {"root": (70, 290, ""), "r": (150, 290, "r"), "e": (230, 290, "e"),
             "d": (320, 200, "d"), "i": (410, 200, "i"), "s": (500, 200, "s"),
             "p": (320, 370, "p"), "a": (410, 330, "a"), "i2": (500, 330, "i"), "r2": (590, 330, "r"),
             "l": (410, 410, "l"), "i3": (500, 410, "i"), "c": (590, 410, "c"), "a2": (680, 410, "a")}
    edges = [("root", "r"), ("r", "e"), ("e", "d"), ("d", "i"), ("i", "s"), ("e", "p"),
             ("p", "a"), ("a", "i2"), ("i2", "r2"), ("p", "l"), ("l", "i3"), ("i3", "c"), ("c", "a2")]
    hot = {("root", "r"), ("r", "e"), ("e", "d"), ("d", "i"), ("i", "s")}
    for a, b in edges:
        (x1, y1, _), (x2, y2, _) = nodes[a], nodes[b]
        f.line(x1, y1, x2, y2, TERM if (a, b) in hot else HAIR, 3 if (a, b) in hot else 1.6)
    ends = {"s", "r2", "a2"}
    for k, (x, y, ch) in nodes.items():
        on = k in {"root", "r", "e", "d", "i", "s"}
        f.circle(x, y, 19, TERM_SOFT if on else "#ffffff", TERM if on else FAINT, 1.8)
        if k in ends:
            f.circle(x, y, 14, "none", TERM if on else FAINT, 1.4)
        f.text(x, y + 6, ch, "c", fill=TERM_TEXT if on else INK)
    f.text(410, 160, 'lookup "redis"', "h")
    # autocomplete bracket
    f.path("M 300 445 Q 300 470 330 470 L 690 470 Q 720 470 720 445", TERM, 1.6, dash="5 4")
    f.text(510, 496, 'stop at "rep" and list what is below: repair, replica', "li")
    # disk block
    bx, by = 820, 150
    f.text(bx, 100, "DISK   one block of sorted terms", "k", anchor="start")
    f.rect(bx, by, 340, 190, CARD, rx=10)
    rows = [("redis", ".doc @ 4096"), ("repair", ".doc @ 9120"), ("replica", ".doc @ 9388")]
    for i, (t, off) in enumerate(rows):
        y = by + 22 + i * 54
        f.chip(bx + 18, y, t, "term" if i == 0 else "plain", minw=96)
        f.text(bx + 140, y + 23, off, "m" if i else "mb", anchor="start", fill=None if i else DOC_TEXT)
    f.path(f"M 522 200 C 640 200 700 190 {bx - 8} 190", TERM, 2, arrow=True)
    f.text(680, 178, "output: block 7", "l")
    f.path(f"M {bx + 280} {by + 46} C {bx + 330} {by + 46} {bx + 330} 400 {bx + 240} 400", DOC, 1.8, arrow=True)
    f.chip(bx + 40, 384, "posting list", "doc")
    f.text(bx, 460, "The walk costs one step per letter, all in RAM.", "l", anchor="start")
    f.text(bx, 484, "Disk is read only for the block and the list.", "l", anchor="start")
    f.save("05-term-dictionary.svg")


# 06 Gap encoding ---------------------------------------------------------------------
def gaps():
    f = Fig(1200, 470, "Store the differences, then pack them at the smallest width that fits")
    ids, gs = [1, 9, 420, 421, 900], [1, 8, 411, 1, 479]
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
    f.text(40, 450, "A real block holds 128 gaps. A common term has small gaps, so its list packs tightest.", "li", anchor="start")
    f.save("06-gap-encoding.svg")


# 07 Skip data and next-GEQ ----------------------------------------------------------
def skips():
    f = Fig(1200, 480, "failover drives, redis jumps: each lookup decodes one block")
    lasts = ["1,900", "4,100", "6,050", "9,800", "14,200", "20,700", "26,300", "31,000"]
    hit = {2: "5,012", 5: "20,450", 7: "30,877"}
    bw, gap, x0, yb = 112, 6, 40, 300
    f.chip(x0, 92, "failover", "term", minw=110)
    f.chip(x0, yb, "redis", "term", minw=110)
    f.text(x0, yb + 66, "8 blocks × 128 IDs", "l", anchor="start")
    bx0 = 180
    for i, last in enumerate(lasts):
        x = bx0 + i * (bw + gap)
        on = i in hit
        f.text(x + bw / 2, yb - 14, f"last {last}", "m" if not on else "mb", fill=None if not on else DOC_TEXT)
        f.rect(x, yb, bw, 46, DOC_SOFT if on else "#ffffff", None if on else FAINT, 1.4, 7, None if on else "4 4")
        f.text(x + bw / 2, yb + 29, "decoded" if on else "skipped", "li" if on else "l", fill=DOC_TEXT if on else FAINT)
        if on:
            cx = x + bw / 2
            f.chip(cx, 92, hit[i], "doc", center=True, minw=80)
            f.path(f"M {cx} 130 L {cx} {yb - 34}", DOC, 1.8, arrow=True)
            f.text(cx + 8, 200, "next-GEQ", "l", anchor="start")
    f.text(x0, 410, "next-GEQ(d) returns the first redis ID at or after d. It reads the small 'last ID' headers,", "li", anchor="start")
    f.text(x0, 436, "finds the one block whose range covers d, and decodes only those 128 IDs.", "li", anchor="start")
    f.save("07-skip-jumps.svg")


# 08 Block-Max WAND -------------------------------------------------------------------
def blockmax():
    f = Fig(1200, 520, "Block-Max WAND: a block that cannot beat θ is never opened")
    r = [1.1, 0.9, 1.4, 1.0, 0.6, 1.2, 0.8, 0.7]
    fo = [0.0, 2.9, 0.4, 3.1, 0.2, 0.0, 2.6, 0.3]
    theta = 3.0
    x0, y0, bw, gap, s = 170, 400, 90, 28, 62
    for i, (a, b) in enumerate(zip(r, fo)):
        x = x0 + i * (bw + gap)
        tot = a + b
        on = tot >= theta
        if on:
            f.rect(x, y0 - a * s, bw, a * s, TERM_SOFT, rx=0)
            f.rect(x, y0 - tot * s, bw, b * s, TERM, rx=0) if b else None
        else:
            f.rect(x, y0 - tot * s, bw, tot * s, "#ffffff", FAINT, 1.4, 0, "4 4")
        f.text(x + bw / 2, y0 - tot * s - 10, f"{tot:.1f}", "mb" if on else "m")
        f.text(x + bw / 2, y0 + 26, "score" if on else "skip", "h" if on else "l", fill=DOC_TEXT if on else FAINT)
    f.line(x0 - 20, y0, x0 + 8 * (bw + gap), y0, INK, 1.4)
    f.line(x0 - 20, y0 - theta * s, x0 + 8 * (bw + gap), y0 - theta * s, INK, 1.6, "7 5")
    f.text(x0 - 30, y0 - theta * s + 5, "θ = 3.0", "mb", anchor="end")
    f.text(x0 - 30, y0 - theta * s + 27, "k-th best", "l", anchor="end")
    f.text(x0 - 30, y0 - theta * s + 46, "so far", "l", anchor="end")
    f.text(x0 + 4 * (bw + gap) - gap / 2, y0 + 54, "one column = one block of 128 doc IDs, left to right", "l")
    f.rect(40, 466, 26, 20, TERM_SOFT, rx=6)
    f.text(76, 481, "block max for redis", "l", anchor="start")
    f.rect(260, 466, 26, 20, TERM, rx=6)
    f.text(296, 481, "block max for failover", "l", anchor="start")
    f.rect(500, 466, 26, 20, "#ffffff", FAINT, 1.4, 6, "4 4")
    f.text(536, 481, "best possible total is below θ, so the block is never decoded", "l", anchor="start")
    f.save("08-block-max-wand.svg")


# 09 Positions ------------------------------------------------------------------------
def positions():
    f = Fig(1200, 380, 'Phrase "redis failover" inside one document: failover must sit one position after redis')
    X = lambda p: 230 + p * 60
    rows = [("redis", [0, 5, 12], 112), ("failover", [6, 13], 212)]
    for p in range(15):
        f.text(X(p), 88, str(p), "m")
    for t, ps, y in rows:
        f.chip(40, y, t, "term", minw=110)
        f.line(X(0) - 20, y + 17, X(14) + 20, y + 17, HAIR, 1.4)
        for p in ps:
            on = p in (5, 6, 12, 13)
            f.chip(X(p), y, str(p), "hit" if on else "doc", center=True, minw=42)
    for p in (5, 12):
        f.path(f"M {X(p)} 150 C {X(p)} 185 {X(p + 1)} 175 {X(p + 1)} 206", DOC, 1.8, arrow=True)
        f.text(X(p + 1) + 14, 182, "+1", "mb", anchor="start", fill=DOC_TEXT)
    f.text(40, 300, "position = word number inside the document, counted from 0", "li", anchor="start")
    f.text(40, 328, "The phrase occurs at 5–6 and again at 12–13. Redis at 0 has no failover at 1.", "l", anchor="start")
    f.save("09-positions.svg")


# 10 Filter bitsets -------------------------------------------------------------------
def bitsets():
    f = Fig(1200, 440, "Filters are bitsets: one bit per document, combined with AND")
    rows = [("redis candidates", "011010011010", "doc"),
            ("tenant = acme", "111100110011", "doc"),
            ("status = open", "010110111010", "doc")]
    res = "".join("1" if all(r[1][i] == "1" for r in rows) else "0" for i in range(12))
    x0, cw = 260, 62
    for i in range(12):
        f.text(x0 + i * cw + 26, 98, str(i), "m")
    allrows = rows + [("result", res, "hit")]
    for j, (label, bits, kind) in enumerate(allrows):
        y = 116 + j * 62 + (18 if j == 3 else 0)
        f.text(40, y + 28, label, "h", anchor="start")
        for i, b in enumerate(bits):
            on = b == "1"
            fill = (DOC if kind == "hit" else DOC_SOFT) if on else CARD
            f.rect(x0 + i * cw, y, 52, 42, fill, rx=6)
            f.text(x0 + i * cw + 26, y + 27, b, "c", fill="#ffffff" if (on and kind == "hit") else (DOC_TEXT if on else FAINT))
    f.line(40, 116 + 3 * 62 + 4, x0 + 12 * cw, 116 + 3 * 62 + 4, INK, 1.2)
    f.text(40, 420, "tenant and status bitsets are computed once per segment and cached, because a segment never changes.", "l", anchor="start")
    f.save("10-filter-bitsets.svg")


# 11 Segments and merges --------------------------------------------------------------
def segments():
    f = Fig(1200, 410, "Writes become small immutable segments; a merge folds them into one")
    f.rect(40, 150, 150, 120, "#ffffff", FAINT, 1.4, 10, "5 4")
    f.text(115, 136, "memory buffer", "h")
    for k in range(4):
        f.rect(62 + (k % 2) * 56, 172 + (k // 2) * 46, 46, 34, DOC_SOFT, rx=5)
    f.path("M 200 210 L 258 210", INK, 1.8, arrow=True)
    f.text(229, 196, "refresh", "l")
    segs = [("A", 4, None), ("B", 3, 1), ("C", 4, 2), ("D", 2, None)]
    x = 276
    for name, n, dead in segs:
        h = 30 + n * 22
        f.rect(x, 120, 84, h + 20, CARD, rx=10)
        f.text(x + 42, 108, f"seg {name}", "h")
        for k in range(n):
            y = 136 + k * 22
            if k == dead:
                f.rect(x + 14, y, 56, 16, "#ffffff", FAINT, 1.2, 4, "3 3")
                f.line(x + 30, y + 2, x + 54, y + 14, FAINT, 1.4)
                f.line(x + 54, y + 2, x + 30, y + 14, FAINT, 1.4)
            else:
                f.rect(x + 14, y, 56, 16, DOC_SOFT, rx=4)
        x += 100
    f.path("M 680 210 L 760 210", INK, 1.8, arrow=True)
    f.text(720, 196, "merge", "l")
    f.rect(780, 120, 160, 30 + 6 * 22 + 20, CARD, rx=10)
    f.text(860, 108, "seg ABCD", "h")
    for k in range(11):
        f.rect(796 + (k // 6) * 66, 136 + (k % 6) * 22, 56, 16, DOC_SOFT, rx=4)
    f.text(960, 160, "13 docs in, 11 out:", "li", anchor="start")
    f.text(960, 184, "the merge drops the", "l", anchor="start")
    f.text(960, 206, "two crossed-out ones", "l", anchor="start")
    f.text(276, 330, "Once written, a segment is never edited.", "li", anchor="start")
    f.text(276, 356, "A delete flips the document's bit in the segment's live-docs bitmap; the bytes stay until a merge.", "l", anchor="start")
    f.text(276, 382, "Every query searches every segment, so many small segments make every query slower.", "l", anchor="start")
    f.save("11-segments.svg")


# 12 Write lifecycle ------------------------------------------------------------------
def lifecycle():
    f = Fig(1200, 430, "One write, three moments: durable, searchable, on disk")
    xs = [("index request", 140), ("translog fsync, ack", 400), ("refresh, about 1 s", 660), ("commit", 920)]
    y = 140
    f.line(80, y, 1140, y, INK, 1.6, arrow=True)
    f.text(1140, y - 14, "time", "l", anchor="end")
    for label, x in xs:
        f.circle(x, y, 7, INK, INK)
        f.text(x, y - 20, label, "h")
    bands = [("survives a crash", 400, "the translog is replayed after a crash"),
             ("a query can find it", 660, "only refresh makes a new segment visible"),
             ("segment fsynced", 920, "translog can be trimmed")]
    for j, (label, start, note) in enumerate(bands):
        yy = 196 + j * 62
        f.text(40, yy + 25, label, "li", anchor="start")
        f.rect(200, yy, start - 200, 38, CARD, rx=6)
        f.text(200 + (start - 200) / 2, yy + 25, "no", "l", fill=FAINT)
        f.rect(start, yy, 1140 - start, 38, DOC if j == 1 else DOC_SOFT, rx=6)
        f.text(start + 16, yy + 25, note, "li", anchor="start", fill="#ffffff" if j == 1 else DOC_TEXT)
    f.text(40, 410, "Near real time means the gap between the request and the refresh: the second row.", "l", anchor="start")
    f.save("12-write-lifecycle.svg")


# 13 Scatter gather ------------------------------------------------------------------
def scatter():
    f = Fig(1200, 520, "One query, four shards: each returns its local top 3, the coordinator keeps the best 3")
    cx = 600
    f.rect(cx - 150, 84, 300, 56, CARD, rx=10)
    f.text(cx, 118, "coordinator", "h")
    tops = [["8.1", "6.0", "4.2"], ["9.3", "5.5", "5.1"], ["7.7", "7.2", "3.9"], ["6.4", "6.1", "2.8"]]
    best = {"9.3", "8.1", "7.7"}
    for i in range(4):
        x = 90 + i * 270
        f.line(cx - 60 + i * 40, 150, x + 100, 222, FAINT, 1.4, arrow=True)
        f.line(x + 100, 222, cx - 60 + i * 40, 150, FAINT, 1.4, arrow=True)
        f.rect(x, 230, 200, 150, "#ffffff", HAIR, 1.4, 12)
        f.text(x + 100, 258, f"shard {i}", "h")
        for k in range(3):
            f.rect(x + 22 + k * 54, 276, 44, 30, CARD, rx=5)
        f.text(x + 100, 330, "segments", "l")
        for k, s in enumerate(tops[i]):
            f.chip(x + 12 + k * 62, 400, s, "hit" if s in best else "doc", minw=54)
    f.text(cx + 170, 106, "down: the query", "l", anchor="start")
    f.text(cx + 170, 128, "up: each shard's local top 3", "l", anchor="start")
    f.text(cx - 170, 118, "global top 3: 9.3, 8.1, 7.7", "mb", anchor="end", fill=DOC_TEXT)
    f.text(40, 478, "A shard is a slice of the documents owned by one machine. Segments live inside a shard and merge only with each other.", "l", anchor="start")
    f.text(40, 502, "The query waits for the slowest shard. Each shard computes IDF from its own counts, so its scores are local.", "l", anchor="start")
    f.save("13-scatter-gather.svg")


# 14 Hybrid retrieval -----------------------------------------------------------------
def hybrid():
    f = Fig(1200, 400, "Hybrid retrieval: two cheap retrievers, one fusion, one precise reranker")
    def box(x, y, w, h, t, sub, fill=CARD, col=INK):
        f.rect(x, y, w, h, fill, rx=10)
        f.text(x + w / 2, y + h / 2 - 2, t, "h", fill=col)
        if sub:
            f.text(x + w / 2, y + h / 2 + 20, sub, "l")
    box(40, 168, 120, 64, "query", None)
    box(230, 96, 270, 72, "lexical", "BM25 over the inverted index", TERM_SOFT, TERM_TEXT)
    box(230, 232, 270, 72, "dense", "HNSW over embeddings")
    box(580, 168, 150, 64, "RRF", "1 / (60 + rank)")
    box(800, 168, 170, 64, "cross-encoder", "top ~100 in")
    box(1040, 168, 120, 64, "top 10", None, DOC, "#ffffff")
    f.path("M 160 190 C 190 190 190 132 222 132", INK, 1.6, arrow=True)
    f.path("M 160 210 C 190 210 190 268 222 268", INK, 1.6, arrow=True)
    f.path("M 500 132 C 540 132 540 190 572 190", INK, 1.6, arrow=True)
    f.path("M 500 268 C 540 268 540 210 572 210", INK, 1.6, arrow=True)
    f.line(730, 200, 792, 200, INK, 1.6, arrow=True)
    f.line(970, 200, 1032, 200, INK, 1.6, arrow=True)
    f.text(365, 84, "exact words, IDs, SKUs", "l")
    f.text(365, 330, "meaning, paraphrase", "l")
    f.text(40, 374, "RRF reads only ranks, because a BM25 score and a cosine similarity are on scales that do not compare.", "l", anchor="start")
    f.save("14-hybrid.svg")


# 15 One page map ---------------------------------------------------------------------
def one_page():
    f = Fig(1200, 600, "The whole inverted index on one page")
    def row(y, label, items, kind):
        f.text(40, y + 22, label, "k", anchor="start")
        x = 150
        for i, it in enumerate(items):
            w = f.chip(x, y, it, kind, cls="li" if kind == "plain" else "c")
            if i < len(items) - 1:
                f.line(x + w + 4, y + 17, x + w + 24, y + 17, FAINT, 1.4, arrow=True)
            x += w + 30
    row(96, "WRITE", ["document", "analyzer", "buffer + translog", "refresh", "segment", "merge"], "plain")
    f.rect(150, 168, 1010, 214, "#ffffff", HAIR, 1.4, 14)
    f.text(40, 192, "SEGMENT", "k", anchor="start")
    f.text(176, 200, "term dictionary", "h", anchor="start")
    f.text(176, 222, "FST in RAM → term block on disk", "l", anchor="start")
    f.chip(176, 236, "redis", "term")
    f.line(250, 253, 290, 253, FAINT, 1.4, arrow=True)
    f.text(470, 200, "posting list, sorted by doc ID", "h", anchor="start")
    f.text(470, 222, "gaps, packed in blocks of 128 · skip headers · block max score", "l", anchor="start")
    x = 300
    for k in range(4):
        f.rect(x, 236, 150, 34, DOC_SOFT, rx=7)
        f.text(x + 75, 258, f"block {k}", "li", fill=DOC_TEXT)
        x += 160
    f.text(176, 312, "also per segment", "h", anchor="start")
    x = 176
    for it in ["positions", "doc-values", "live-docs bitmap", "filter bitsets"]:
        x += f.chip(x, 326, it, "plain", cls="li") + 12
    row(404, "READ", ["query", "analyzer", "term lookup", "WAND over BM25", "AND filter bitsets", "local top-k"], "plain")
    row(470, "SHARDS", ["coordinator", "scatter to one replica per shard", "merge global top-k", "fetch stored fields"], "plain")
    f.text(40, 560, "Source of truth: the document store. The index is a copy you can rebuild, at 20–50% of the text size.", "li", anchor="start")
    f.save("15-one-page-map.svg")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for fn in (book_index, intersection, analyzer, saturation, term_dictionary, gaps, skips,
               blockmax, positions, bitsets, segments, lifecycle, scatter, hybrid, one_page):
        fn()
    print("wrote", len(list(OUT.glob("*.svg"))), "svgs to", OUT)
