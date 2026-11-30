"""Figures for markdown/system-design/10-problems/06-search-autocomplete.md.

Usage: python3 scripts/search-autocomplete-figures.py
Writes to markdown/system-design/10-problems/assets/search-autocomplete-hld/.

Colour roles, the same in every figure:
  saffron      text a user types or a completion
  steel blue   the index, IDs and the result (solid blue = the answer or the active version)
  grey dashed  skipped, dropped or not used

The asserts recompute the example values that the note and the figures share.
"""
import html
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "markdown/system-design/10-problems/assets/search-autocomplete-hld"

INK = "#22262e"; MUTED = "#6b7280"; FAINT = "#a3a9b3"; HAIR = "#dde1e6"; CARD = "#f3f4f6"
TERM = "#c98a0b"; TERM_SOFT = "#fdf0cf"; TERM_TEXT = "#7a5200"
DOC = "#3a6ea5"; DOC_SOFT = "#e1ecf8"; DOC_TEXT = "#1d4a7a"
SANS = 'ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, &quot;Segoe UI&quot;, sans-serif'
MONO = 'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace'
MARKERS = {INK: "mi", MUTED: "mm", FAINT: "mf", TERM: "mt", DOC: "md"}
CW = 9.6  # width of one 16px monospace character

# Completions in text order, so a position is the local ID. Scores are expected searches per hour.
COMPLETIONS = [("react native", 1800), ("receive", 900), ("red bull", 2400), ("reddit", 9000),
               ("redis", 4200), ("redis cluster", 700), ("redux", 2000)]
K = 2  # the note uses 100; the figures use 2


def esc(s):
    return html.escape(s, quote=False)


def id_range(prefix):
    ids = [i for i, (t, _) in enumerate(COMPLETIONS) if t.startswith(prefix)]
    return ids[0], ids[-1]


def best(prefix, k=K):
    a, b = id_range(prefix)
    return sorted(range(a, b + 1), key=lambda i: (-COMPLETIONS[i][1], i))[:k]


def osa(a, b):
    """Edit distance where swapping two neighbouring characters counts as one edit."""
    d = [[i + j if i * j == 0 else 0 for j in range(len(b) + 1)] for i in range(len(a) + 1)]
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] != b[j - 1]))
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[-1][-1]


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


# 01 Architecture ------------------------------------------------------------------
def box(f, x, y, w, h, title, sub=None, fill=CARD, col=INK, stroke=None):
    f.rect(x, y, w, h, fill, stroke, rx=10)
    f.text(x + w / 2, y + h / 2 + (-3 if sub else 6), title, "h", fill=col)
    if sub:
        f.text(x + w / 2, y + h / 2 + 18, sub, "l")


def architecture():
    f = Fig(1200, 620, "How suggestions are served and kept up to date")
    box(f, 40, 96, 130, 180, "browser")
    box(f, 250, 96, 130, 64, "CDN", "30 s copies")
    box(f, 250, 212, 130, 64, "gateway", "checks sign-in")
    f.line(174, 128, 242, 128, INK, 1.6, arrow=True)
    f.text(208, 116, "public", "l")
    f.line(174, 244, 242, 244, INK, 1.6, arrow=True)
    f.text(208, 232, "personal", "l")
    f.rect(460, 84, 530, 204, "#ffffff", DOC, 1.8, 14)
    f.text(725, 116, "suggest node", "h")
    f.text(725, 140, "everything a public request needs is in memory", "l")
    f.line(384, 128, 452, 128, INK, 1.6, arrow=True)
    f.text(418, 116, "miss", "l")
    f.line(384, 244, 452, 244, INK, 1.6, arrow=True)
    cols = [(550, "prefix index", "daily build", "index v42, once a day"),
            (725, "trending overlay", "trending job", "new set every 30 s"),
            (900, "block list", "safety team", "new copy every 5 s")]
    for cx, chip, title, sub in cols:
        f.chip(cx, 196, chip, "doc", center=True, cls="li", minw=150)
        box(f, cx - 82, 366, 164, 68, title, sub, TERM_SOFT if title != "safety team" else CARD)
        f.line(cx, 362, cx, 296, INK, 1.6, arrow=True)
    box(f, 1050, 150, 120, 72, "profile store", "personal only")
    f.line(994, 186, 1042, 186, INK, 1.6, arrow=True)
    box(f, 40, 512, 130, 64, "search service")
    f.line(105, 280, 105, 504, INK, 1.6, arrow=True)
    f.text(116, 400, "submitted search", "l", anchor="start")
    box(f, 468, 512, 340, 64, "search events", "one event for each submitted search", DOC_SOFT, DOC_TEXT)
    f.line(174, 544, 460, 544, INK, 1.6, arrow=True)
    f.line(550, 508, 550, 442, INK, 1.6, arrow=True)
    f.line(725, 508, 725, 442, INK, 1.6, arrow=True)
    f.save("01-architecture.svg")


# 02 Latency budget ----------------------------------------------------------------
def latency():
    f = Fig(1200, 300, "A 150 ms target after the last key")
    parts = [("debounce", 50, TERM_SOFT, TERM_TEXT), ("network, both ways", 50, DOC_SOFT, DOC_TEXT), ("gateway", 5, CARD, INK),
             ("suggest node", 10, DOC, "#ffffff"), ("render", 10, CARD, INK), ("spare", 25, "#ffffff", MUTED)]
    assert sum(p[1] for p in parts) == 150 and sum(p[1] for p in parts[1:]) == 100
    x0, s, y = 60, 7.2, 130
    t = 0
    for name, ms, fill, col in parts:
        x, w = x0 + t * s, ms * s
        f.rect(x, y, w - 2, 56, fill, FAINT if name == "spare" else None, 1.4, 4, "4 4" if name == "spare" else None)
        if ms >= 25:
            f.text(x + w / 2, y + 25, name, "li", fill=col)
            f.text(x + w / 2, y + 45, f"{ms} ms", "m", fill=col)
        else:
            f.text(x + w / 2, y + 34, str(ms), "m", fill=col)
            up = name == "suggest node"
            f.line(x + w / 2, y - 4 if up else y + 60, x + w / 2, y - 20 if up else y + 76, FAINT, 1.2)
            f.text(x + w / 2, y - 28 if up else y + 94, f"{name}, {ms} ms", "li")
        t += ms
    f.line(x0, 260, x0 + 50 * s - 6, 260, TERM, 2)
    f.text(x0 + 25 * s, 284, "before the request", "l")
    f.line(x0 + 50 * s, 260, x0 + 150 * s, 260, DOC, 2)
    f.text(x0 + 100 * s, 284, "request sent to results shown, 100 ms", "l")
    f.save("02-latency-budget.svg")


# 03 Late response -----------------------------------------------------------------
def late_response():
    f = Fig(1200, 430, "A late response for an older prefix")
    X = lambda ms: 190 + ms * 1.4
    keys = [(0, "r"), (120, "re"), (210, "red"), (420, "redi"), (580, "redis")]
    wait = 50
    f.text(40, 116, "search box", "h", anchor="start")
    for (t, text), (end, _) in zip(keys, keys[1:] + [(690, "")]):
        f.rect(X(t), 92, X(end) - X(t) - 3, 38, TERM_SOFT, rx=6)
        f.text((X(t) + X(end)) / 2, 117, text, "c", fill=TERM_TEXT)
        f.text(X(t), 154, f"{t}", "m")
    f.text(X(690) + 12, 154, "ms", "l", anchor="start")
    sent = {text: t + wait for t, text in keys}
    reqs = [("red", sent["red"], 560, False, 210), ("redi", sent["redi"], 530, True, 290)]
    for text, a, b, ok, y in reqs:
        shown = [txt for t, txt in keys if t <= b][-1]
        assert (shown == text) == ok
        f.text(40, y + 6, f"request: {text}", "h", anchor="start")
        f.line(X(a), y, X(b) - 6, y, DOC if ok else FAINT, 2.4, None if ok else "6 5", arrow=True)
        f.circle(X(a), y, 5, DOC if ok else FAINT, DOC if ok else FAINT)
        f.text(X(a), y - 14, f"sent at {a}", "l")
        f.text(X(b) + 10, y - 4, f"arrives at {b}", "li", anchor="start")
        f.text(X(b) + 10, y + 18, f"box says {shown}: " + ("show it" if ok else "ignore it"), "l", anchor="start")
    f.line(40, 340, 1160, 340, HAIR, 1)
    f.text(40, 374, "Each response includes its prefix. The page shows it only if that prefix matches the text in the box.", "li", anchor="start")
    f.text(40, 402, "Other requests aren't shown.", "l", anchor="start")
    f.save("03-late-response.svg")


# 04 Prefix index ------------------------------------------------------------------
def prefix_index():
    f = Fig(1200, 520, "Finding the best completions for a prefix (K = 2)")
    tx, ty, rh = 560, 130, 50
    f.text(tx, 108, "ID", "k", anchor="start")
    f.text(tx + 80, 108, "COMPLETION", "k", anchor="start")
    f.text(tx + 420, 108, "SCORE", "k", anchor="end")
    for i, (t, s) in enumerate(COMPLETIONS):
        y = ty + i * rh
        f.chip(tx - 8, y, str(i), "doc", minw=40)
        f.chip(tx + 70, y, t, "term")
        f.text(tx + 420, y + 23, f"{s:,}", "mb", anchor="end")
    cards = [("re", 490), ("red", 515), ("redi", 538)]
    for n, (p, bx) in enumerate(cards):
        a, b = id_range(p)
        top = best(p)
        stored = b - a + 1 > K
        y = 112 + n * 124
        f.rect(40, y, 340, 100, DOC_SOFT if stored else CARD, rx=10)
        f.chip(56, y + 12, p, "term")
        f.text(150, y + 35, f"IDs {a} to {b}", "mb", anchor="start")
        f.text(56, y + 78, f"stored list: {top}" if stored else f"{b - a + 1} completions: no list, check them all", "li", anchor="start")
        y1, y2 = ty + a * rh + 2, ty + b * rh + 32
        f.path(f"M {bx + 8} {y1} L {bx} {y1} L {bx} {y2} L {bx + 8} {y2}", DOC if stored else MUTED, 2)
        yc = y + 50
        f.line(384, yc, bx - 2, min(max(yc, y1 + 6), y2 - 6), DOC if stored else MUTED, 1.4)
    assert best("re") == [3, 4] and id_range("red") == (2, 6) and id_range("redi") == (4, 5)
    f.text(1010, 190, "list [3, 4]", "mb", anchor="start", fill=DOC_TEXT)
    f.text(1010, 216, "reddit 9,000", "l", anchor="start")
    f.text(1010, 240, "redis 4,200", "l", anchor="start")
    f.save("04-prefix-index.svg")


# 05 Building the stored lists -----------------------------------------------------
def build_lists():
    f = Fig(1200, 480, "Filling the lists from the highest score down (K = 2)")
    order = sorted(range(len(COMPLETIONS)), key=lambda i: (-COMPLETIONS[i][1], i))
    lists = {"re": [], "red": []}
    f.text(40, 100, "NEXT COMPLETION", "k", anchor="start")
    f.text(310, 100, "SCORE", "k", anchor="start")
    f.text(440, 100, "LIST FOR re", "k", anchor="start")
    f.text(690, 100, "LIST FOR red", "k", anchor="start")
    f.text(930, 100, "WHAT HAPPENS", "k", anchor="start")
    for n, i in enumerate(order):
        t, s = COMPLETIONS[i]
        y = 116 + n * 50
        f.chip(40, y, t, "term")
        f.text(310, y + 23, f"{s:,}", "mb", anchor="start")
        added = []
        for p, x in (("re", 440), ("red", 690)):
            if t.startswith(p) and len(lists[p]) < K:
                lists[p].append(i)
                added.append(p)
            for m, v in enumerate(lists[p]):
                f.chip(x + m * 52, y, str(v), "hit" if p in added and m == len(lists[p]) - 1 else "doc", minw=44)
        f.text(930, y + 23, f"add ID {i} to both" if added else "both lists are full", "li" if added else "l", anchor="start")
    assert lists == {"re": best("re"), "red": best("red")}
    f.save("05-build-lists.svg")


# 06 Switching index versions ------------------------------------------------------
def swap():
    f = Fig(1200, 430, "Switching one node from v41 to v42")
    X = lambda t: 190 + t * 9.6
    for label, y in (("v41", 130), ("v42", 206), ("request A", 282), ("request B", 344)):
        f.text(40, y + 6, label, "h", anchor="start")
    f.rect(X(0), 110, X(60) - X(0) - 2, 40, DOC, rx=6)
    f.text((X(0) + X(60)) / 2, 135, "new requests use v41", "li", fill="#ffffff")
    f.rect(X(60), 110, X(78) - X(60), 40, DOC_SOFT, rx=6)
    f.text((X(60) + X(78)) / 2, 135, "finish request A", "li", fill=DOC_TEXT)
    f.text(X(78) + 14, 135, "free v41", "l", anchor="start")
    for a, b, t in ((4, 22, "download"), (22, 36, "check files"), (36, 60, "warm up and test")):
        f.rect(X(a), 186, X(b) - X(a) - 3, 40, CARD, rx=6)
        f.text((X(a) + X(b)) / 2, 211, t, "li")
    f.rect(X(60), 186, X(100) - X(60), 40, DOC, rx=6)
    f.text((X(60) + X(100)) / 2, 211, "new requests use v42", "li", fill="#ffffff")
    f.line(X(60), 90, X(60), 372, INK, 1.6, "6 5")
    f.text(X(60), 396, "switch one pointer", "h")
    f.line(X(50), 282, X(78), 282, DOC, 3)
    f.circle(X(50), 282, 5, DOC, DOC)
    f.circle(X(78), 282, 5, DOC, DOC)
    f.text(X(50) - 12, 287, "starts on v41", "l", anchor="end")
    f.text(X(78) + 14, 287, "ends on v41", "l", anchor="start")
    f.line(X(66), 344, X(84), 344, DOC, 3)
    f.circle(X(66), 344, 5, DOC, DOC)
    f.circle(X(84), 344, 5, DOC, DOC)
    f.text(X(84) + 14, 349, "only v42", "l", anchor="start")
    f.save("06-switch-index.svg")


# 07 Trending ----------------------------------------------------------------------
def trending():
    f = Fig(1200, 420, 'Adding trending searches for "el"')
    # completion, daily score, usual rate at this time, recent rate
    rows = [("electrician", 5000, None, None), ("elephant", 3000, None, None),
            ("election results", 200, 200, 40000), ("election recount", 0, 0, 8000)]
    final = {t: s + (0.5 * max(0, r - u) if r else 0) for t, s, u, r in rows}
    ranked = sorted(rows, key=lambda r: -final[r[0]])
    assert [r[0] for r in ranked] == ["election results", "electrician", "election recount", "elephant"]
    assert final["election results"] == 20100 and final["election recount"] == 4000
    f.text(40, 104, "COMPLETION", "k", anchor="start")
    f.text(270, 104, "DAILY", "k", anchor="start")
    f.text(350, 104, "USUAL", "k", anchor="start")
    f.text(440, 104, "RECENT", "k", anchor="start")
    f.text(540, 104, "FINAL SCORE", "k", anchor="start")
    s_ = 540 / 20100
    for n, (t, st, u, r) in enumerate(ranked):
        y = 122 + n * 60
        f.chip(40, y, t, "term")
        f.text(270, y + 23, f"{st:,}", "m", anchor="start")
        if r:
            f.text(350, y + 23, f"{u:,}", "m", anchor="start")
            f.text(440, y + 23, f"{r:,}", "m", anchor="start")
        else:
            f.text(350, y + 23, "not trending", "l", anchor="start")
        f.rect(540, y, max(st * s_, 2), 34, DOC, rx=3)
        add = final[t] - st
        if add:
            f.rect(540 + st * s_, y, add * s_, 34, TERM, rx=3)
        f.text(540 + final[t] * s_ + 12, y + 23, f"{final[t]:,.0f}", "mb", anchor="start")
    f.rect(40, 382, 26, 18, DOC, rx=5)
    f.text(76, 396, "daily score", "l", anchor="start")
    f.rect(200, 382, 26, 18, TERM, rx=5)
    f.text(236, 396, "half of the increase above the usual rate", "l", anchor="start")
    f.save("07-trending.svg")


# 08 Matching a prefix with a typo -------------------------------------------------
def fuzzy():
    typed = "recie"
    f = Fig(1200, 500, f'Matching "{typed}" with up to one edit')
    f.text(40, 104, "PREFIXES IN THE INDEX", "k", anchor="start")
    f.text(500, 104, "COMPLETIONS UNDER THEM", "k", anchor="start")
    f.text(850, 104, "COMPARING THE WHOLE WORD", "k", anchor="start")
    nodes = {"rec": (90, 280), "rece": (270, 190), "reci": (270, 340), "reco": (270, 430)}
    comps = [("receipt", "rece", 122), ("receive", "rece", 176), ("recent", "rece", 230), ("recipe", "reci", 323), ("record", "reco", 413)]
    for a, b in (("rec", "rece"), ("rec", "reci"), ("rec", "reco")):
        (x1, y1), (x2, y2) = nodes[a], nodes[b]
        ok = osa(typed, b) <= 1
        f.line(x1 + 46, y1, x2 - 48, y2, TERM if ok else FAINT, 2.4 if ok else 1.4, None if ok else "4 4")
    for p, (x, y) in nodes.items():
        d = osa(typed, p)
        ok = d <= 1
        f.chip(x, y - 17, p, "hit" if ok else "skip", center=True, minw=90)
        f.text(x, y + 36, f"{d} edit" + ("" if d == 1 else "s"), "li" if ok else "l")
    for w, p, y in comps:
        ok = any(osa(typed, w[:n]) <= 1 for n in range(1, len(w) + 1))
        assert ok == (p != "reco")
        f.line(322, nodes[p][1], 492, y + 17, TERM if ok else FAINT, 1.6, None if ok else "4 4")
        f.chip(500, y, w, "term" if ok else "skip", minw=110)
        d = osa(typed, w)
        f.text(850, y + 23, f"{d} edit" + ("" if d == 1 else "s") + (": match" if d <= 1 else ": no match"), "li" if d <= 1 else "l", anchor="start")
    assert osa(typed, "receive") == 2 and osa(typed, "recipe") == 1
    words = [w for w, *_ in comps]
    assert [w for w in words if any(osa("reciev", w[:n]) <= 1 for n in range(1, len(w) + 1))] == ["receive"]
    f.save("08-fuzzy-prefix.svg")


# 09 Removing a suggestion ---------------------------------------------------------
def removal():
    f = Fig(1200, 400, "How long a blocked suggestion can still be served")
    X = lambda t: 280 + t * 13.6
    for t in range(0, 61, 10):
        f.line(X(t), 100, X(t), 330, HAIR, 1.2)
        f.text(X(t), 90, f"{t} s", "m")
    f.text(40, 90, "since the block is published", "l", anchor="start")
    poll, stale, ttl = 10, 30, 30
    assert poll + ttl == 40 and stale + ttl == 60
    rows = [("node gets updates", "every 10 s", 130, poll), ("node gets no updates", "stops after 30 s", 240, stale)]
    for title, sub, y, old in rows:
        f.text(40, y + 14, title, "h", anchor="start")
        f.text(40, y + 36, sub, "l", anchor="start")
        f.rect(X(0), y, X(old) - X(0), 30, TERM, rx=4)
        f.text((X(0) + X(old)) / 2, y + 20, "old block list", "li", fill="#ffffff")
        f.rect(X(old), y + 36, X(old + ttl) - X(old), 30, TERM_SOFT, rx=4)
        f.text((X(old) + X(old + ttl)) / 2, y + 56, "CDN copy saved at the last moment", "li", fill=TERM_TEXT)
        f.text(X(old + ttl) + 8, y + 56, "gone", "h", anchor="start")
    f.text(40, 374, "A page that already shows the suggestion keeps it until its results change. The limits also leave out time to send responses.", "l", anchor="start")
    f.save("09-removal.svg")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for fn in (architecture, latency, late_response, prefix_index, build_lists, swap, trending, fuzzy, removal):
        fn()
    print("wrote 9 svgs to", OUT)
