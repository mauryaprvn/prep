"""Figures for markdown/system-design/10-problems/07-scarce-resource-reservation.md.

Visual system: instructions/diagrams/AGENTS.md palette + semantic shapes.
  - White canvas (#ffffff), graphite ink (#272b28), muted labels (#535b55),
    connectors (#667168), and light dividers (#d8dcd6).
  - Three restrained accents:
      olive (#66765c, tint #f1f4ef) = active/ready path, safe invariant, durable commit
      clay  (#775645, tint #f7f1ee) = trap, blocked/conflict/expired state, failure
      slate (#596d7d, tint #eef1f2) = routing, ownership, secondary view, metadata/keys
  - Semantic silhouettes:
      cylinder      = durable store (Booking DB, Queue DB, Shard)
      stacked cards = stateless service / worker pool
      octagon       = gate / policy / fencing boundary
      segmented log = append-only WAL or Kafka event stream
      slotted bar   = queue / waiting room
      table card    = relational storage & key layout

Running examples (consistent with 14-payments-and-ledgers.md):
  - Theatre show e7 (merchant m9), seat 14C ($30.00): Cara holds h7, pays via
    booking-h7 / checkout-h7 / capture-h7 (Fernpay p7). Dan competes for 14C+14D,
    can take 14C as h8 after h7 expires, and loses local-only hold h9 on 14D in failover.
  - Stadium show e42: 60,000 tickets (54,000 numbered + 6,000 standing), 1M buyers.
    Maya holds 2 standing tickets as h20. Eli receives waitlist offer h30 for 14C.
  - Flash sale sku-5: 100,000 identical pairs at 1,000 admitted buyers/s.
  - Hotel (2 rooms): Yuri (Mon), Xan (Tue), Zoe (Mon+Tue).
  - Multi-shard trip-5: flights f1 (h51) and f2 (h52).

Usage:
  /opt/homebrew/bin/python3 scripts/scarce-resource-reservation-figures.py \
      markdown/system-design/10-problems/assets/scarce-resource-reservation
"""
import html
import os
import sys

ROOT = (
    sys.argv[1]
    if len(sys.argv) > 1
    else "markdown/system-design/10-problems/assets/scarce-resource-reservation"
)

STYLE = """
  text { font-family: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; fill: #272b28; white-space: pre; }
  .mono { font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; }
  .muted { fill: #535b55; }
  .okt { fill: #4f6046; }
  .hlt { fill: #775645; }
  .newt { fill: #495d6d; }
  .band { font-size: 12px; font-weight: 700; letter-spacing: 0.7px; fill: #535b55; }
  .panel { fill: #fafbf9; stroke: #d8dcd6; stroke-width: 1.25; }
  .box { fill: #ffffff; stroke: #c9cec7; stroke-width: 1.35; }
  .box-ink { fill: #ffffff; stroke: #272b28; stroke-width: 1.6; }
  .box-new { fill: #ffffff; stroke: #596d7d; stroke-width: 1.8; }
  .box-hl { fill: #ffffff; stroke: #775645; stroke-width: 1.8; }
  .box-ok { fill: #ffffff; stroke: #66765c; stroke-width: 1.8; }
  .tint-new { fill: #eef1f2; stroke: #596d7d; stroke-width: 1.5; }
  .tint-hl { fill: #f7f1ee; stroke: #775645; stroke-width: 1.5; }
  .tint-ok { fill: #f1f4ef; stroke: #66765c; stroke-width: 1.5; }
  .cell { fill: #f4f5f3; stroke: #d8dcd6; stroke-width: 1; }
  .cell-new { fill: #eef1f2; stroke: #a8b7c2; stroke-width: 1.1; }
  .cell-hl { fill: #f7f1ee; stroke: #cbb5a9; stroke-width: 1.1; }
  .cell-ok { fill: #f1f4ef; stroke: #b1bfa9; stroke-width: 1.1; }
  .pill { fill: #f1f3f0; stroke: #c9cec7; stroke-width: 1; }
  .pill-new { fill: #eef1f2; stroke: #a8b7c2; stroke-width: 1.1; }
  .pill-hl { fill: #f7f1ee; stroke: #cbb5a9; stroke-width: 1.1; }
  .pill-ok { fill: #f1f4ef; stroke: #b1bfa9; stroke-width: 1.1; }
  .ln { stroke: #272b28; stroke-width: 1.75; fill: none; }
  .ln-grey { stroke: #667168; stroke-width: 1.5; fill: none; }
  .ln-hl { stroke: #775645; stroke-width: 1.85; fill: none; }
  .ln-new { stroke: #596d7d; stroke-width: 1.85; fill: none; }
  .ln-ok { stroke: #66765c; stroke-width: 1.85; fill: none; }
  .ln-dash { stroke: #9aa39b; stroke-width: 1.35; fill: none; stroke-dasharray: 5 5; }
  .ln-dash-ok { stroke: #66765c; stroke-width: 1.5; fill: none; stroke-dasharray: 5 4; }
  .ln-dash-hl { stroke: #775645; stroke-width: 1.5; fill: none; stroke-dasharray: 5 4; }
  .ln-dash-new { stroke: #596d7d; stroke-width: 1.5; fill: none; stroke-dasharray: 5 4; }
  .axis { stroke: #c9cec7; stroke-width: 1.35; fill: none; }
  .head { fill: #272b28; }
  .head-mute { fill: #667168; }
  .head-hl { fill: #775645; }
  .head-new { fill: #596d7d; }
  .head-ok { fill: #66765c; }
  .dot { fill: #272b28; }
  .dot-t { fill: #ffffff; font-size: 12px; font-weight: 700; }
"""

DEFS = """  <defs>
    <marker id="h" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7.5" markerHeight="7.5" orient="auto"><path class="head" d="M0,1 L9,5 L0,9 z"/></marker>
    <marker id="hm" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7.5" markerHeight="7.5" orient="auto"><path class="head-mute" d="M0,1 L9,5 L0,9 z"/></marker>
    <marker id="ho" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7.5" markerHeight="7.5" orient="auto"><path class="head-hl" d="M0,1 L9,5 L0,9 z"/></marker>
    <marker id="hb" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7.5" markerHeight="7.5" orient="auto"><path class="head-new" d="M0,1 L9,5 L0,9 z"/></marker>
    <marker id="hg" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7.5" markerHeight="7.5" orient="auto"><path class="head-ok" d="M0,1 L9,5 L0,9 z"/></marker>
  </defs>"""

HEADS = {
    "ln": "h",
    "ln-grey": "hm",
    "ln-dash": "hm",
    "ln-dash-ok": "hg",
    "ln-dash-hl": "ho",
    "ln-dash-new": "hb",
    "ln-hl": "ho",
    "ln-new": "hb",
    "ln-ok": "hg",
}

ACCENT = {
    "ok": "#66765c",
    "hl": "#775645",
    "new": "#596d7d",
    "ink": "#272b28",
}


class Fig:
    def __init__(self, name, w, h, title, desc):
        self.name = name
        self.w = w
        self.h = h
        self.title = title
        self.desc = desc
        self.el = []

    def rect(self, x, y, w, h, cls="box", rx=6):
        self.el.append(f'<rect class="{cls}" x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}"/>')

    def bar_rect(self, x, y, w, h, accent="ok", rx=6):
        """White card with a 4px left accent bar."""
        self.rect(x, y, w, h, "box", rx=rx)
        c = ACCENT[accent]
        self.el.append(f'<rect x="{x}" y="{y}" width="4.5" height="{h}" rx="2" fill="{c}"/>')

    def text(self, x, y, s, cls="", size=14, weight=None, anchor="start"):
        a = f' class="{cls}"' if cls else ""
        a += f' font-size="{size}"'
        if weight:
            a += f' font-weight="{weight}"'
        if anchor != "start":
            a += f' text-anchor="{anchor}"'
        self.el.append(f'<text{a} x="{x}" y="{y}">{html.escape(s, quote=False)}</text>')

    def mono(self, x, y, s, cls="", size=13, weight=None, anchor="start"):
        self.text(x, y, s, ("mono " + cls).strip(), size, weight, anchor)

    def path(self, d, cls="ln", arrow=True):
        m = f' marker-end="url(#{HEADS[cls]})"' if arrow and cls in HEADS else ""
        self.el.append(f'<path class="{cls}" d="{d}"{m}/>')

    def line(self, x1, y1, x2, y2, cls="ln", arrow=True):
        self.path(f"M{x1},{y1} L{x2},{y2}", cls, arrow)

    def step(self, cx, cy, n):
        self.el.append(f'<circle class="dot" cx="{cx}" cy="{cy}" r="11"/>')
        self.text(cx, cy + 4.2, str(n), "dot-t", 12, anchor="middle")

    def pill(self, x, y, w, h, label, tone="default", mono=False, size=11.5):
        cls = {
            "default": "pill",
            "ok": "pill-ok",
            "hl": "pill-hl",
            "new": "pill-new",
        }[tone]
        tcls = {
            "default": "muted",
            "ok": "okt",
            "hl": "hlt",
            "new": "newt",
        }[tone]
        self.rect(x, y, w, h, cls, rx=h / 2)
        if mono:
            self.mono(x + w / 2, y + h / 2 + 4, label, tcls, size, 600, "middle")
        else:
            self.text(x + w / 2, y + h / 2 + 4, label, tcls, size, 600, "middle")

    def node(self, x, y, w, h, title, sub=None, cls="box", sub2=None, accent=None):
        if accent:
            self.bar_rect(x, y, w, h, accent)
        else:
            self.rect(x, y, w, h, cls)
        lines = 1 + (sub is not None) + (sub2 is not None)
        top = y + h / 2 - (lines - 1) * 9.5 + 5
        self.text(x + w / 2, top, title, "", 14, 650, "middle")
        if sub is not None:
            self.text(x + w / 2, top + 18, sub, "muted", 12.5, anchor="middle")
        if sub2 is not None:
            self.text(x + w / 2, top + 36, sub2, "muted", 12, anchor="middle")

    def stack(self, x, y, w, h, title, sub=None, accent=None, count_label=None):
        """Offset stack of cards for horizontally scaled stateless pools."""
        self.rect(x + 8, y - 8, w, h, "box", rx=6)
        self.rect(x + 4, y - 4, w, h, "box", rx=6)
        self.node(x, y, w, h, title, sub, accent=accent)
        if count_label:
            self.text(x + w + 2, y - 11, count_label, "muted", 11, 600, "end")

    def cylinder(self, x, y, w, h, title, sub=None, tone="default"):
        """Durable database cylinder silhouette."""
        ry = 9
        fill = {"default": "#ffffff", "ok": "#f1f4ef", "new": "#eef1f2", "hl": "#f7f1ee"}[tone]
        stroke = {"default": "#667168", "ok": "#66765c", "new": "#596d7d", "hl": "#775645"}[tone]
        body = (
            f"M{x},{y + ry} L{x},{y + h - ry} "
            f"A{w/2},{ry} 0 0,0 {x + w},{y + h - ry} "
            f"L{x + w},{y + ry} Z"
        )
        self.el.append(f'<path d="{body}" fill="{fill}" stroke="{stroke}" stroke-width="1.6"/>')
        self.el.append(
            f'<ellipse cx="{x + w/2}" cy="{y + ry}" rx="{w/2}" ry="{ry}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="1.6"/>'
        )
        cy = y + ry + (h - 2 * ry) / 2
        if sub:
            self.text(x + w / 2, cy - 2, title, "", 13.5, 650, "middle")
            self.text(x + w / 2, cy + 15, sub, "muted", 11.5, anchor="middle")
        else:
            self.text(x + w / 2, cy + 5, title, "", 13.5, 650, "middle")

    def octagon(self, x, y, w, h, title, sub=None, tone="new"):
        """Chamfered gate/fencing boundary."""
        c = 10
        pts = (
            f"{x+c},{y} {x+w-c},{y} {x+w},{y+c} {x+w},{y+h-c} "
            f"{x+w-c},{y+h} {x+c},{y+h} {x},{y+h-c} {x},{y+c}"
        )
        fill = {"default": "#ffffff", "ok": "#f1f4ef", "new": "#eef1f2", "hl": "#f7f1ee"}[tone]
        stroke = {"default": "#272b28", "ok": "#66765c", "new": "#596d7d", "hl": "#775645"}[tone]
        self.el.append(f'<polygon points="{pts}" fill="{fill}" stroke="{stroke}" stroke-width="1.7"/>')
        if sub:
            self.text(x + w / 2, y + h / 2 - 2, title, "", 13.5, 650, "middle")
            self.text(x + w / 2, y + h / 2 + 15, sub, "muted", 11.5, anchor="middle")
        else:
            self.text(x + w / 2, y + h / 2 + 5, title, "", 13.5, 650, "middle")

    def log_bar(self, x, y, w, h, items, label=None):
        """Segmented append-only log strip."""
        if label:
            self.text(x, y - 7, label, "band", 11.5)
        n = len(items)
        cw = w / n
        for i, (txt, cls) in enumerate(items):
            cx = x + i * cw
            self.rect(cx, y, cw - 3, h, cls, rx=4)
            self.mono(cx + (cw - 3) / 2, y + h / 2 + 4.5, txt, "", 11.5, 600, "middle")

    def save(self):
        os.makedirs(ROOT, exist_ok=True)
        body = "\n".join(self.el)
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" '
            f'width="{self.w}" height="{self.h}" role="img" aria-labelledby="title desc" '
            f'xml:space="preserve">\n'
            f'<title id="title">{html.escape(self.title)}</title>\n'
            f'<desc id="desc">{html.escape(self.desc)}</desc>\n'
            f"<style>{STYLE}</style>\n{DEFS}\n"
            f'<rect width="{self.w}" height="{self.h}" fill="#ffffff"/>\n'
            f"{body}\n</svg>\n"
        )
        out = os.path.join(ROOT, self.name)
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(svg)
        print(out)


# ---------------------------------------------------------------------------
# 00: Problem Overview (plain language, zero implementation jargon)
# ---------------------------------------------------------------------------
def fig00_overview():
    f = Fig(
        "00-overview.svg",
        960,
        245,
        "Ticket reservation overview",
        "Buyers enter an event sale, temporarily hold a seat or standing ticket, pay, and receive a valid ticket; unpaid holds return to available inventory.",
    )
    f.text(24, 30, "Stagefern ticket reservation flow", "", 16, 700)
    f.text(936, 30, "Theatre e7 (seat 14C, $30) · Stadium e42 (60k tickets, 1M waiting)", "muted", 12.5, anchor="end")

    # Left: Buyers
    f.stack(24, 82, 138, 68, "Buyers", "Cara, Dan, 1M crowd", accent="new")

    # Step 1: Admit
    f.node(208, 74, 148, 76, "1. Admit crowd", "Fair order & pacing", accent="new")
    # Step 2: Hold
    f.node(398, 74, 162, 76, "2. Reserve briefly", "10 min hold · 1 buyer", accent="ok")
    # Step 3: Pay
    f.node(602, 74, 152, 76, "3. Pay & confirm", "Authorize, then collect", accent="ok")
    # Outputs
    f.rect(796, 56, 140, 48, "tint-ok", rx=6)
    f.text(866, 77, "Valid ticket", "okt", 13.5, 650, "middle")
    f.text(866, 95, "14C sold to Cara", "muted", 11.5, anchor="middle")

    f.rect(796, 122, 140, 48, "tint-hl", rx=6)
    f.text(866, 143, "Rejected / Retry", "hlt", 13.5, 650, "middle")
    f.text(866, 161, "14C already taken", "muted", 11.5, anchor="middle")

    # Main arrows
    f.line(170, 112, 206, 112, "ln")
    f.line(356, 112, 396, 112, "ln-ok")
    f.line(560, 112, 600, 112, "ln-ok")
    f.path("M754,96 L776,96 L776,80 L794,80", "ln-ok")
    f.path("M512,150 L512,172 L776,172 L776,146 L794,146", "ln-hl")
    f.text(620, 166, "seat taken / over limit", "hlt", 11.5, anchor="middle")

    # Return loop for expired / failed payment
    f.path("M722,150 L722,208 L478,208 L478,152", "ln-dash-hl")
    f.text(600, 226, "Hold expires or payment fails -> seat returns to available pool", "hlt", 12, anchor="middle")

    f.save()


# ---------------------------------------------------------------------------
# 01: Minimal 5-Component Baseline Architecture
# ---------------------------------------------------------------------------
def fig01_baseline():
    f = Fig(
        "01-baseline.svg",
        940,
        285,
        "Minimal five-component booking baseline",
        "Buyer client sends requests through an API Gateway to a Booking Service backed by one relational Booking DB, calling Fernpay for card payment.",
    )
    f.text(24, 30, "Minimal baseline: five components for single-event seat booking (e7)", "", 15.5, 700)

    # Components
    f.node(24, 96, 130, 68, "Buyer Client", "Cara's app", accent="new")
    f.octagon(204, 96, 134, 68, "API Gateway", "Auth · Rate limit", tone="new")
    f.stack(390, 96, 174, 68, "Booking Service", "Claims · Holds · Orders", accent="ok")
    f.cylinder(630, 64, 146, 76, "Booking DB", "Single primary SQL", tone="ok")
    f.node(630, 178, 146, 66, "Fernpay", "External payments", accent="new")

    # Arrows with numbered markers
    f.line(154, 122, 202, 122, "ln")
    f.line(338, 122, 388, 122, "ln")
    f.step(178, 102, 1)

    # Booking Service <-> DB
    f.path("M564,114 L596,114 L596,102 L628,102", "ln-ok")
    f.step(596, 80, 2)
    f.text(703, 52, "Hold h7 / Sell 14C", "okt", 11.5, anchor="middle")

    # Booking Service <-> Fernpay
    f.path("M564,146 L596,146 L596,211 L628,211", "ln-new")
    f.step(596, 180, 3)
    f.text(703, 260, "Authorize & capture $30 (p7)", "newt", 11.5, anchor="middle")

    # Return response
    f.path("M390,144 L340,144", "ln-dash")
    f.path("M204,144 L156,144", "ln-dash")
    f.step(271, 186, 4)
    f.text(271, 208, "201 hold h7 / booking-h7 + ticket", "muted", 12, anchor="middle")

    # Right side callout pills showing source of truth
    f.rect(796, 74, 122, 56, "tint-ok", rx=6)
    f.text(857, 97, "Authoritative", "okt", 12.5, 650, "middle")
    f.text(857, 115, "seats · bookings", "muted", 11.5, anchor="middle")

    f.rect(796, 184, 122, 54, "tint-new", rx=6)
    f.text(857, 206, "Card truth", "newt", 12.5, 650, "middle")
    f.text(857, 224, "payment p7", "muted", 11.5, anchor="middle")

    f.save()


# ---------------------------------------------------------------------------
# 02: Read-Then-Write Race vs Atomic Conditional Update
# ---------------------------------------------------------------------------
def fig02_one_seat_race():
    f = Fig(
        "02-one-seat-race.svg",
        960,
        320,
        "Read-then-write race versus atomic conditional update",
        "Left: Cara and Dan both read seat 14C as available and both save holds. Right: one conditional update locks row 14C; Cara changes 1 row and Dan changes 0 rows.",
    )
    # Left panel: trap
    f.rect(20, 18, 448, 284, "panel", rx=8)
    f.text(38, 44, "Read then write (double booking)", "hlt", 15, 700)

    f.mono(38, 72, "Row 14C: state = available", "muted", 12.5)
    f.line(38, 82, 450, 82, "axis", False)

    # Lifelines
    for cx, name in [(105, "Cara"), (245, "Seat 14C"), (385, "Dan")]:
        f.text(cx, 102, name, "", 13.5, 650, "middle")
        f.line(cx, 110, cx, 260, "ln-dash", False)

    # Both read available
    f.line(105, 134, 243, 134, "ln-grey")
    f.text(174, 128, "SELECT -> available", "muted", 11.5, anchor="middle")
    f.line(385, 152, 247, 152, "ln-grey")
    f.text(316, 146, "SELECT -> available", "muted", 11.5, anchor="middle")

    # Both write
    f.line(105, 194, 243, 194, "ln-hl")
    f.text(174, 188, "UPDATE -> held (Cara)", "hlt", 11.5, anchor="middle")
    f.line(385, 224, 247, 224, "ln-hl")
    f.text(316, 218, "UPDATE -> held (Dan)", "hlt", 11.5, anchor="middle")

    f.rect(52, 264, 384, 26, "tint-hl", rx=5)
    f.text(244, 281, "Both callers told OK -> seat 14C promised twice", "hlt", 12.5, 650, "middle")
    f.step(245, 244, 1)

    # Right panel: safe conditional update
    f.rect(492, 18, 448, 284, "panel", rx=8)
    f.text(510, 44, "Conditional update on locked row (safe)", "okt", 15, 700)
    f.mono(510, 72, "UPDATE seats ... WHERE seat_id='14C' AND state='available'", "muted", 11.2)
    f.line(510, 82, 922, 82, "axis", False)

    for cx, name in [(575, "Cara"), (715, "Seat 14C"), (855, "Dan")]:
        f.text(cx, 102, name, "", 13.5, 650, "middle")
        f.line(cx, 110, cx, 260, "ln-dash", False)

    # Lock bar on 14C
    f.rect(709, 130, 12, 54, "tint-ok", rx=3)
    f.line(575, 138, 707, 138, "ln-ok")
    f.text(641, 132, "Lock + UPDATE", "okt", 11.5, anchor="middle")
    f.line(707, 178, 577, 178, "ln-ok")
    f.text(641, 172, "1 row -> hold h7", "okt", 11.5, anchor="middle")

    # Dan waits then gets 0 rows
    f.line(855, 152, 723, 152, "ln-hl")
    f.text(792, 146, "waits for lock", "hlt", 11.5, anchor="middle")
    f.line(723, 220, 853, 220, "ln-grey")
    f.text(792, 214, "re-checks -> 0 rows", "muted", 11.5, anchor="middle")
    f.pill(742, 230, 100, 20, "409 taken", "hl", mono=True, size=11)

    f.rect(524, 264, 384, 26, "tint-ok", rx=5)
    f.text(716, 281, "Only Cara gets h7; row lock commits immediately", "okt", 12.5, 650, "middle")
    f.step(715, 200, 2)

    f.save()


# ---------------------------------------------------------------------------
# 03: Concurrent Multi-Seat Claim (14C vs 14C+14D in sorted lock order)
# ---------------------------------------------------------------------------
def fig03_multi_seat_claim():
    f = Fig(
        "03-multi-seat-claim.svg",
        920,
        310,
        "Concurrent multi-seat claim with sorted row locks",
        "Cara locks 14C first and claims h7. Dan asks for 14C and 14D in sorted order, waits on 14C, sees it held, and leaves 14D available.",
    )
    f.text(24, 28, "All-or-nothing multi-seat claim: sorted lock order prevents partial holds and deadlocks", "", 15, 700)

    cols = [(110, "Cara (14C)"), (355, "Seat 14C"), (565, "Seat 14D"), (810, "Dan (14C, 14D)")]
    for cx, title in cols:
        f.rect(cx - 72, 46, 144, 32, "box-ink" if "Seat" in title else "box", rx=6)
        f.text(cx, 67, title, "", 13, 650, "middle")
        f.line(cx, 78, cx, 266, "ln-dash", False)

    # Cara locks 14C
    f.rect(349, 98, 12, 68, "tint-ok", rx=3)
    f.line(110, 108, 347, 108, "ln-ok")
    f.text(228, 102, "FOR UPDATE (available)", "okt", 12, anchor="middle")
    f.line(110, 152, 347, 152, "ln-ok")
    f.text(228, 146, "SET state='held', hold='h7' · COMMIT", "okt", 12, anchor="middle")
    f.step(82, 130, 1)

    # Dan requests 14C then 14D in sorted order
    f.path("M810,124 L363,124", "ln-hl")
    f.text(685, 118, "ORDER BY seat_id -> waits on 14C", "hlt", 12, anchor="middle")
    f.step(460, 124, 2)

    # After Cara commits, Dan locks 14C then 14D
    f.rect(349, 176, 12, 54, "tint-new", rx=3)
    f.rect(559, 192, 12, 38, "tint-new", rx=3)
    f.line(361, 186, 557, 186, "ln-new")
    f.text(460, 180, "14C=held, then locks 14D", "newt", 11.5, anchor="middle")
    f.line(571, 218, 808, 218, "ln-hl")
    f.text(690, 212, "skip UPDATE · save 'taken' · COMMIT", "hlt", 12, anchor="middle")
    f.step(690, 236, 3)

    # Final state pills
    f.pill(296, 272, 118, 24, "14C: held (h7)", "ok", mono=True, size=11.5)
    f.pill(500, 272, 130, 24, "14D: available", "new", mono=True, size=11.5)

    f.save()


# ---------------------------------------------------------------------------
# 04: Seat States + Expiry vs Checkout Race (3 Gantt timelines)
# ---------------------------------------------------------------------------
def fig04_expiry_and_checkout():
    f = Fig(
        "04-expiry-and-checkout.svg",
        960,
        435,
        "Seat state machine and expiry-versus-checkout race at 12:10:30",
        "Top: seat states from available to held, confirming, and sold. Bottom: three timelines at 12:10:30 showing whichever transaction locks 14C first wins.",
    )
    # Top band: Seat State Machine
    f.rect(20, 14, 920, 166, "panel", rx=8)
    f.text(36, 35, "SEAT LIFECYCLE STATES", "band", 12)

    states = [
        (46, 78, 134, 42, "available", "hold_id = NULL", "box-new"),
        (252, 78, 152, 42, "held", "hold_expires_at set", "tint-new"),
        (488, 78, 162, 42, "confirming", "expires_at = NULL", "tint-ok"),
        (736, 78, 164, 42, "sold", "ticket issued", "box-ok"),
    ]
    for x, y, w, h, st, sub, cls in states:
        f.rect(x, y, w, h, cls, rx=21)
        f.mono(x + w / 2, y + 18, st, "", 13, 700, "middle")
        f.text(x + w / 2, y + 34, sub, "muted", 11, anchor="middle")

    # Forward transitions
    f.line(180, 99, 250, 99, "ln-ok")
    f.text(215, 91, "claim", "okt", 11.5, anchor="middle")
    f.line(404, 99, 486, 99, "ln-ok")
    f.text(445, 91, "checkout", "okt", 11.5, anchor="middle")
    f.line(650, 99, 734, 99, "ln-ok")
    f.text(692, 91, "auth OK", "okt", 11.5, anchor="middle")

    # Top return arc: sold -> available (well below header)
    f.path("M818,78 L818,56 L113,56 L113,76", "ln-dash")
    f.text(465, 50, "booking cancelled + ticket voided", "muted", 11.5, anchor="middle")

    # Bottom return arcs (staggered so labels never cross lines)
    f.path("M328,120 L328,142 L106,142 L106,122", "ln-dash-hl")
    f.text(220, 137, "release / expire", "hlt", 11.5, anchor="middle")
    f.path("M569,120 L569,160 L124,160 L124,122", "ln-dash-hl")
    f.text(448, 173, "payment fail / confirm_by cancel", "hlt", 11.5, anchor="middle")

    # Bottom band: Three timelines at 12:10:30
    f.rect(20, 194, 920, 226, "panel", rx=8)
    f.text(36, 218, "THREE RACES AT HOLD DEADLINE (12:10:30 = 10 MIN COUNTDOWN + 30 S GRACE)", "band", 12)

    # Deadline vertical axis
    dx = 500
    f.line(dx, 240, dx, 404, "ln-dash-hl", False)
    f.mono(dx, 236, "12:10:30", "hlt", 12, 700, "middle")

    rows = [
        (
            270,
            "Case A: Checkout first",
            1,
            (256, 234, "Cara checkout -> confirming", "tint-ok", "okt"),
            (516, 206, "Worker sees confirming -> skips", "cell", "muted"),
            "h7 keeps seat",
            "ok",
        ),
        (
            324,
            "Case B: Worker first",
            2,
            (510, 184, "Expiry worker -> available", "tint-hl", "hlt"),
            (704, 214, "Cara checkout -> 0 rows (expired)", "cell-hl", "hlt"),
            "seat freed",
            "hl",
        ),
        (
            378,
            "Case C: Lazy takeover",
            3,
            (510, 184, "Dan claim replaces h7 -> h8", "tint-new", "newt"),
            (704, 214, "Cara checkout (h7) -> 0 rows", "cell-hl", "hlt"),
            "h8 owns 14C",
            "new",
        ),
    ]
    for y, label, num, b1, b2, pill_txt, tone in rows:
        f.step(42, y, num)
        f.text(62, y + 5, label, "", 13, 650)
        f.line(220, y, 924, y, "axis", False)
        x1, w1, t1, c1, tc1 = b1
        f.rect(x1, y - 15, w1, 30, c1, rx=5)
        f.text(x1 + w1 / 2, y + 4, t1, tc1, 11.5, 600, "middle")
        x2, w2, t2, c2, tc2 = b2
        f.rect(x2, y - 15, w2, 30, c2, rx=5)
        f.text(x2 + w2 / 2, y + 4, t2, tc2, 11.5, 600, "middle")
        if num == 1:
            f.pill(742, y - 12, 124, 24, pill_txt, tone, size=11.5)
        else:
            f.pill(226, y - 12, 124, 24, pill_txt, tone, size=11.5)

    f.save()


# ---------------------------------------------------------------------------
# 05: Authoritative Storage Layout & Key Design (seats, hold_requests, event_buyers)
# ---------------------------------------------------------------------------
def fig05_seat_storage_layout():
    f = Fig(
        "05-seat-storage-layout.svg",
        960,
        355,
        "Booking database table layout and key design for numbered seats",
        "Shows event_buyers, seats (with before/after row for 14C and partial indexes), and hold_requests linked by event_id, buyer_id, and hold_id.",
    )
    f.text(24, 28, "Authoritative PostgreSQL shard layout: single-transaction claim tables (event e7)", "", 15, 700)

    # Table 1: event_buyers (top-left)
    f.rect(24, 48, 260, 108, "box-new", rx=7)
    f.rect(24, 48, 260, 28, "tint-new", rx=6)
    f.mono(36, 67, "event_buyers", "newt", 13, 700)
    f.text(274, 67, "Locked first", "newt", 11.5, 600, "end")
    f.mono(36, 94, "PK (event_id, buyer_id)", "muted", 11.5)
    f.rect(34, 104, 240, 22, "cell-new", rx=3)
    f.mono(42, 119, "('e7', 'cara')  [FOR UPDATE]", "", 11.5)
    f.text(36, 146, "Serializes per-buyer cap checks", "muted", 11.5)

    # Table 2: hold_requests (bottom-left)
    f.rect(24, 184, 340, 148, "box-ink", rx=7)
    f.rect(24, 184, 340, 28, "cell", rx=6)
    f.mono(36, 203, "hold_requests", "", 13, 700)
    f.text(352, 203, "Idempotency & audit", "muted", 11.5, anchor="end")
    f.mono(36, 228, "PK (event_id, buyer_id, client_key)", "muted", 11.5)
    f.mono(36, 245, "UNIQUE (hold_id)", "muted", 11.5)
    f.rect(34, 256, 320, 26, "cell-ok", rx=3)
    f.mono(42, 273, "('e7','cara','pick-1') -> held, h7, cnt=1", "okt", 11.2)
    f.rect(34, 288, 320, 26, "cell-hl", rx=3)
    f.mono(42, 305, "('e7','dan','pick-2')  -> taken, NULL", "hlt", 11.2)

    # Table 3: seats (right side, wider, before -> after)
    f.rect(404, 48, 532, 284, "box-ok", rx=7)
    f.rect(404, 48, 532, 28, "tint-ok", rx=6)
    f.mono(416, 67, "seats", "okt", 13, 700)
    f.text(924, 67, "PK (event_id, seat_id) · Sorted FOR UPDATE", "okt", 11.5, 600, "end")

    # Column header
    f.mono(418, 96, "seat  state       hold_id  buyer  expires_at     ver", "muted", 11.5, 600)
    f.line(414, 104, 924, 104, "axis", False)

    # Before row
    f.text(418, 122, "Before Cara's claim:", "muted", 11.5, 600)
    f.rect(416, 128, 506, 26, "cell", rx=4)
    f.mono(424, 145, "14C   available   NULL     NULL   NULL             0", "", 11.5)

    # After row
    f.text(418, 174, "After Cara's claim (h7):", "okt", 11.5, 600)
    f.rect(416, 180, 506, 26, "cell-ok", rx=4)
    f.mono(424, 197, "14C   held        h7       cara   12:10:30         1", "okt", 11.5, 600)

    # Unchanged neighbor row
    f.rect(416, 212, 506, 24, "cell", rx=4)
    f.mono(424, 228, "14D   available   NULL     NULL   NULL             0", "muted", 11.5)

    # Partial indexes & check constraints
    f.line(414, 248, 924, 248, "axis", False)
    f.text(418, 266, "CHECK constraints & partial indexes:", "", 12, 650)
    f.mono(418, 285, "CHECK ((state = 'held') = (hold_expires_at IS NOT NULL))", "okt", 11)
    f.mono(418, 303, "seats_to_expire ON (hold_expires_at) WHERE state = 'held'", "newt", 11)
    f.mono(418, 321, "seats_by_hold   ON (event_id, hold_id) WHERE hold_id IS NOT NULL", "newt", 11)

    # Connecting arrows showing matching keys
    f.path("M284,115 L380,115 L380,192 L414,192", "ln-new")
    f.step(340, 115, 1)
    f.path("M354,269 L384,269 L384,200 L414,200", "ln-ok")
    f.step(384, 238, 2)

    f.save()


# ---------------------------------------------------------------------------
# 06: Three-Transaction Checkout + Late Payment Defense
# ---------------------------------------------------------------------------
def fig06_checkout_and_late_payment():
    f = Fig(
        "06-checkout-and-late-payment.svg",
        960,
        430,
        "Three-transaction checkout and late payment defense",
        "Top: three short database transactions around Fernpay authorize and capture with no open DB lock during network calls. Bottom: late approval after confirm_by cancellation cannot steal Dan's seat.",
    )
    # Top panel: Happy path 3-tx checkout
    f.rect(20, 16, 920, 216, "panel", rx=8)
    f.text(36, 38, "HAPPY PATH: THREE SHORT TRANSACTIONS (NO DB LOCK ACROSS NETWORK CALLS)", "band", 12)

    # Actors as swimlane rows
    lanes = [(76, "Booking DB"), (144, "Booking Service"), (200, "Fernpay")]
    for y, name in lanes:
        f.text(34, y + 4, name, "", 12.5, 650)
        f.line(146, y, 924, y, "axis", False)

    # Tx 1
    f.rect(164, 54, 170, 44, "tint-ok", rx=5)
    f.text(249, 72, "Tx 1: confirming", "okt", 12, 650, "middle")
    f.mono(249, 89, "booking-h7 · checkout-h7", "muted", 10.5, anchor="middle")
    f.step(164, 54, 1)

    # Auth call
    f.path("M249,98 L249,144 L362,144 L362,184", "ln-new")
    f.rect(318, 182, 134, 34, "tint-new", rx=5)
    f.text(385, 198, "Auth $30 (manual)", "newt", 11.5, 650, "middle")
    f.mono(385, 211, "p7 approved", "muted", 10.5, anchor="middle")

    # Tx 2
    f.path("M420,182 L420,144 L518,144 L518,100", "ln-ok")
    f.rect(438, 54, 174, 44, "tint-ok", rx=5)
    f.text(525, 72, "Tx 2: mark sold", "okt", 12, 650, "middle")
    f.mono(525, 89, "capturing · capture-h7", "muted", 10.5, anchor="middle")
    f.step(438, 54, 2)

    # Capture call
    f.path("M544,98 L544,144 L658,144 L658,184", "ln-new")
    f.rect(612, 182, 134, 34, "tint-new", rx=5)
    f.text(679, 198, "Capture $30", "newt", 11.5, 650, "middle")
    f.mono(679, 211, "p7 captured", "muted", 10.5, anchor="middle")

    # Tx 3
    f.path("M712,182 L712,144 L806,144 L806,100", "ln-ok")
    f.rect(728, 54, 184, 44, "tint-ok", rx=5)
    f.text(820, 72, "Tx 3: paid + ticket", "okt", 12, 650, "middle")
    f.mono(820, 89, "outbox -> email/wallet", "muted", 10.5, anchor="middle")
    f.step(728, 54, 3)

    # Bottom panel: Late approval defense
    f.rect(20, 248, 920, 166, "panel", rx=8)
    f.text(36, 272, "LATE PAYMENT DEFENSE: BOOKING CANCELLED AT 12:25 BEFORE APPROVAL ARRIVES AT 12:31", "band", 12)

    # Time axis
    f.line(54, 336, 916, 336, "axis", False)

    # 12:25 cancel + release in one tx
    f.rect(58, 290, 240, 56, "tint-hl", rx=6)
    f.mono(178, 308, "12:25 confirm_by reached", "hlt", 11.5, 700, "middle")
    f.text(178, 325, "1 tx: cancel booking-h7 + free 14C", "", 11.5, anchor="middle")
    f.mono(178, 340, "save cancel-h7 -> void p7", "muted", 10.5, anchor="middle")
    f.step(58, 290, 4)

    # 12:27 Dan buys 14C
    f.rect(342, 290, 210, 56, "tint-ok", rx=6)
    f.mono(447, 308, "12:27 Dan claims & pays", "okt", 11.5, 700, "middle")
    f.text(447, 325, "14C sold to booking-h8", "", 11.5, anchor="middle")
    f.mono(447, 340, "hold_id = h8", "muted", 10.5, anchor="middle")

    # 12:31 Late webhook for p7
    f.rect(596, 290, 314, 56, "tint-new", rx=6)
    f.mono(753, 308, "12:31 Late webhook: p7 approved", "newt", 11.5, 700, "middle")
    f.text(753, 325, "booking-h7 is cancelled -> void p7", "", 11.5, anchor="middle")
    f.text(753, 340, "14C untouched (Dan keeps seat)", "okt", 11.5, 650, "middle")
    f.step(596, 290, 5)

    f.line(298, 318, 340, 318, "ln-grey")
    f.line(552, 318, 594, 318, "ln-grey")

    f.text(480, 392, "Key invariant: cancelling the booking and releasing 14C commit in one transaction; late results only cancel or refund.", "muted", 12.5, 600, "middle")

    f.save()


# ---------------------------------------------------------------------------
# 07: Pool Double-Release Trap vs State-Gated Release
# ---------------------------------------------------------------------------
def fig07_pool_release():
    f = Fig(
        "07-pool-release.svg",
        960,
        295,
        "Pool double-release bug versus state-gated release",
        "Left: manual release and expiry worker both subtract 2 from standing pool taken, dropping 6000 to 5996. Right: both try to transition h20 from held to released; only one updates 1 row and decrements taken to 5998.",
    )
    # Left panel: trap
    f.rect(20, 18, 448, 258, "panel", rx=8)
    f.text(38, 44, "Unguarded decrement (2 tickets oversold)", "hlt", 14.5, 700)
    f.mono(38, 68, "Pool standing: limit=6000, taken=6000 (h20 holds 2)", "muted", 11.5)

    f.node(38, 90, 152, 52, "Maya release", "DELETE /holds/h20", accent="hl")
    f.node(38, 166, 152, 52, "Expiry worker", "h20 past deadline", accent="hl")

    f.rect(256, 114, 190, 74, "tint-hl", rx=6)
    f.mono(351, 138, "pools.taken", "hlt", 13, 700, "middle")
    f.mono(351, 158, "6000 -> 5998 -> 5996", "hlt", 12.5, 700, "middle")
    f.text(351, 178, "2 ghost units created", "muted", 11.5, anchor="middle")

    f.path("M190,116 L254,138", "ln-hl")
    f.text(222, 112, "-2", "hlt", 12, 700, "middle")
    f.path("M190,192 L254,166", "ln-hl")
    f.text(222, 198, "-2", "hlt", 12, 700, "middle")
    f.step(254, 152, 1)

    f.text(244, 256, "Actual active holds = 5,998, but counter says 5,996", "hlt", 12, 600, "middle")

    # Right panel: state-gated
    f.rect(492, 18, 448, 258, "panel", rx=8)
    f.text(510, 44, "State-gated release in one transaction (safe)", "okt", 14.5, 700)
    f.mono(510, 68, "UPDATE pool_holds SET state='released' WHERE state='held'", "muted", 11.3)

    f.node(510, 90, 136, 52, "Maya release", "runs first", accent="ok")
    f.node(510, 166, 136, 52, "Expiry worker", "runs second", accent="new")

    f.octagon(682, 116, 110, 68, "h20 row", "held -> released", tone="ok")

    f.rect(822, 114, 102, 74, "tint-ok", rx=6)
    f.mono(873, 138, "taken", "okt", 12.5, 700, "middle")
    f.mono(873, 160, "5,998", "okt", 14, 700, "middle")
    f.text(873, 178, "exact", "muted", 11.5, anchor="middle")

    f.path("M646,116 L680,136", "ln-ok")
    f.text(663, 110, "1 row", "okt", 11, 700, "middle")
    f.path("M646,192 L680,168", "ln-grey")
    f.text(672, 204, "0 rows", "muted", 11, 600, "middle")

    f.line(792, 148, 820, 148, "ln-ok")
    f.text(806, 138, "-2", "okt", 12, 700, "middle")
    f.step(737, 102, 2)

    f.text(716, 256, "Worker sees 0 rows updated and skips pool decrement", "okt", 12, 600, "middle")

    f.save()


# ---------------------------------------------------------------------------
# 08: Busy Pool Scaling Options (sku-5: 100,000 pairs)
# ---------------------------------------------------------------------------
def fig08_busy_pool():
    f = Fig(
        "08-busy-pool.svg",
        940,
        295,
        "Scaling a single busy pool row for 100,000 flash-sale pairs",
        "Compares claims per second and sell-out time across four options: 20ms cross-region lock (50/s, 33 min), 4ms local hold (250/s, 6.7 min), 16 buckets (4,000/s, 100 s), and 100-claim micro-batches (5,000/s, 100 s).",
    )
    f.text(24, 30, "Flash sale sku-5: 100,000 pairs with 1,000 admitted buyers/s", "", 15.5, 700)
    f.text(916, 30, "Bar width = max claims/s (log-scaled visually; demand capped at 1,000/s)", "muted", 12, anchor="end")

    # Demand target marker
    tx = 558
    f.line(tx, 52, tx, 252, "ln-dash-ok", False)
    f.text(tx, 48, "1,000/s demand target", "okt", 11.5, 650, "middle")

    rows = [
        (72, "1 row · 20 ms sync lock", "waits for 2nd region", 36, "50 / s", "33 min", "tint-hl", "hlt"),
        (124, "1 row · 4 ms local hold", "update last, no sync wait", 104, "250 / s", "6.7 min", "tint-new", "newt"),
        (176, "16 split buckets", "random + multi-bucket fallback", 374, "4,000 / s", "100 s", "tint-ok", "okt"),
        (228, "Micro-batch (100 claims)", "5 ms window · 20 ms sync", 430, "5,000 / s", "100 s", "tint-ok", "okt"),
    ]
    bx = 280
    for y, title, sub, bw, rate, dur, cls, tcls in rows:
        f.text(24, y + 12, title, "", 13.5, 650)
        f.text(24, y + 29, sub, "muted", 11.5)
        f.rect(bx, y + 2, bw, 28, cls, rx=5)
        f.mono(bx + bw + 10, y + 21, f"{rate}  ({dur})", tcls, 12.5, 700)

    f.text(24, 280, "Note: Above 1,000 claims/s, the admission rate (not the database row) sets the 100-second sell-out time.", "muted", 12)
    f.save()


# ---------------------------------------------------------------------------
# 09: Three-Phase Shuffled Waiting Room (e42)
# ---------------------------------------------------------------------------
def fig09_waiting_room():
    f = Fig(
        "09-waiting-room.svg",
        960,
        305,
        "Three-phase virtual waiting room for stadium sale e42",
        "Phase 1 (9:30-10:00): buyers join lobby and get an unnumbered entry. Phase 2 (10:00): keyed hash shuffles 1M early entries into positions 1..1M; latecomers start at 1,000,001. Phase 3: CDN serves status JSON (serving 18,400); Cara (18,211) gets a shopping pass while Dan (402,877) waits.",
    )
    f.text(24, 28, "Virtual waiting room for e42 (1,000,000 buyers competing for 60,000 tickets)", "", 15, 700)

    # Phase 1
    f.rect(20, 48, 280, 236, "panel", rx=8)
    f.text(36, 70, "1. PRE-SALE LOBBY (9:30-10:00)", "band", 11.5)
    f.node(38, 88, 244, 58, "Join & pre-check", "Account · presale · geo", accent="new")
    f.rect(38, 166, 244, 62, "box", rx=6)
    f.mono(50, 188, "entry (e42, cara) -> id=r9a", "", 11.5)
    f.mono(50, 208, "entry (e42, dan)  -> id=r4f", "", 11.5)
    f.pill(68, 240, 184, 24, "No position assigned yet", "new", size=11.5)
    f.step(282, 58, 1)

    # Phase 2
    f.rect(322, 48, 294, 236, "panel", rx=8)
    f.text(338, 70, "2. FAIR SHUFFLE AT 10:00", "band", 11.5)
    f.octagon(342, 86, 254, 54, "Sort by HMAC(seed, id)", "Save order file before numbering", tone="ok")
    f.rect(342, 158, 254, 66, "tint-ok", rx=6)
    f.mono(354, 179, "Early 1..1,000,000 (random)", "okt", 11.5, 650)
    f.mono(354, 198, "  Cara -> #18,211  (signed)", "", 11.5)
    f.mono(354, 214, "  Dan  -> #402,877 (signed)", "", 11.5)
    f.rect(342, 234, 254, 34, "cell", rx=5)
    f.mono(354, 255, "Late >= 1,000,001 (FIFO seq)", "muted", 11.5)
    f.step(598, 58, 2)

    # Phase 3
    f.rect(638, 48, 302, 236, "panel", rx=8)
    f.text(654, 70, "3. PACED ADMISSION (20/s)", "band", 11.5)
    f.rect(656, 86, 266, 52, "box-new", rx=6)
    f.text(789, 106, "CDN status JSON (500 B / 10 s)", "newt", 12, 650, "middle")
    f.mono(789, 126, '{"state":"open","serving":18400}', "", 11.5, 650, "middle")

    f.rect(656, 156, 266, 50, "tint-ok", rx=6)
    f.text(670, 176, "Cara (#18,211 <= 18,400)", "okt", 12, 650)
    f.text(670, 195, "Exchanges token -> 15 min pass", "muted", 11.5)

    f.rect(656, 218, 266, 50, "tint-hl", rx=6)
    f.text(670, 238, "Dan (#402,877 > 18,400)", "hlt", 12, 650)
    f.text(670, 257, "Keeps polling CDN; never hits DB", "muted", 11.5)
    f.step(922, 58, 3)

    # Phase connectors
    f.line(300, 146, 320, 146, "ln")
    f.line(616, 146, 636, 146, "ln-ok")

    f.save()


# ---------------------------------------------------------------------------
# 10: Versioned Live Seat Map Pipeline & Gap Recovery
# ---------------------------------------------------------------------------
def fig10_seat_map():
    f = Fig(
        "10-seat-map.svg",
        960,
        295,
        "Live seat map pipeline and missing-batch recovery",
        "Booking DB changes stream to a Map Server that keeps the max version per seat, publishes a 1-second batch over SSE and snapshots to CDN. A viewer missing batch 4812 detects the gap at 4813 and reloads the CDN snapshot.",
    )
    f.text(24, 28, "Derived seat map: versioned stream, 1-second batches, and gap recovery", "", 15, 700)

    # Top pipeline
    f.cylinder(24, 62, 126, 70, "Booking DB", "seats/pools.ver", tone="ok")
    f.log_bar(180, 78, 170, 38, [("14C:v1", "cell-ok"), ("14D:v3", "cell"), ("p0:v9", "cell-new")], "WAL CDC STREAM")
    f.node(384, 60, 176, 74, "Map Server (e42)", "Bitmap + top-50 blocks", sub2="Emit 1 s numbered batch", accent="new")

    # CDN snapshot & SSE fanout
    f.node(618, 46, 152, 54, "CDN Snapshot", "13.5 KB @ batch 4813", accent="new")
    f.node(618, 114, 152, 54, "SSE Stream", "500 B/s · pass holders", accent="ok")
    f.stack(812, 82, 124, 66, "Shoppers", "6,000 viewers", accent="ok")

    f.line(150, 97, 178, 97, "ln-ok")
    f.line(350, 97, 382, 97, "ln-ok")
    f.path("M560,82 L588,82 L588,73 L616,73", "ln-new")
    f.path("M560,114 L588,114 L588,141 L616,141", "ln-ok")
    f.path("M770,73 L792,73 L792,102 L810,102", "ln-new")
    f.path("M770,141 L792,141 L792,126 L810,126", "ln-ok")
    f.step(472, 48, 1)

    # Bottom panel: Viewer gap recovery
    f.rect(24, 186, 912, 94, "panel", rx=8)
    f.text(40, 208, "VIEWER GAP RECOVERY", "band", 11.5)

    steps = [
        (40, 222, 164, 42, "Snapshot #4810", "initial load", "cell-new"),
        (232, 222, 134, 42, "Batch #4811", "applied OK", "cell-ok"),
        (394, 222, 144, 42, "Batch #4812 lost", "gap detected!", "cell-hl"),
        (566, 222, 170, 42, "Reload snap #4813", "on seeing #4813", "tint-new"),
        (764, 222, 152, 42, "Batch #4814", "resume stream", "cell-ok"),
    ]
    for x, y, w, h, t1, t2, cls in steps:
        f.rect(x, y, w, h, cls, rx=5)
        f.mono(x + w / 2, y + 18, t1, "", 11.5, 650, "middle")
        f.text(x + w / 2, y + 34, t2, "muted", 11, anchor="middle")
    f.line(204, 243, 230, 243, "ln-ok")
    f.line(366, 243, 392, 243, "ln-hl")
    f.line(538, 243, 564, 243, "ln-new")
    f.line(736, 243, 762, 243, "ln-ok")
    f.step(466, 212, 2)

    f.save()


# ---------------------------------------------------------------------------
# 11: Five Inventory Storage Shapes
# ---------------------------------------------------------------------------
def fig11_storage_shapes():
    f = Fig(
        "11-storage-shapes.svg",
        960,
        320,
        "Inventory storage shapes matched to what the buyer is promised",
        "Shows five relational layouts: numbered seat rows, identical-unit pool counter, hotel nightly counts, continuous interval exclusion constraint, and train segment bitmask.",
    )
    f.text(24, 28, "Match the storage layout to the promise made to the buyer", "", 15.5, 700)

    # Card 1: Numbered seats
    f.bar_rect(24, 48, 290, 118, "ok")
    f.text(40, 70, "1. Specific seat (Ticketmaster)", "", 13.5, 650)
    f.mono(40, 92, "seats (event_id, seat_id)", "muted", 11)
    f.rect(40, 102, 260, 24, "cell-ok", rx=3)
    f.mono(48, 118, "('e7','14C')  held  h7", "okt", 11.5)
    f.text(40, 148, "Lock row -> flip available to held", "muted", 11.5)

    # Card 2: Pool counter
    f.bar_rect(334, 48, 290, 118, "new")
    f.text(350, 70, "2. Identical units (Standing, Flash)", "", 13.5, 650)
    f.mono(350, 92, "pools (event_id, pool_id, bucket)", "muted", 11)
    f.rect(350, 102, 260, 24, "cell-new", rx=3)
    f.mono(358, 118, "standing  taken=5998 / 6000", "newt", 11.5)
    f.text(350, 148, "taken + q <= sell_limit; gate release", "muted", 11.5)

    # Card 3: Hotel nights
    f.bar_rect(644, 48, 292, 118, "ok")
    f.text(660, 70, "3. Room type x night (Hotels)", "", 13.5, 650)
    f.mono(660, 92, "nightly_stock (type, night)", "muted", 11)
    f.rect(660, 102, 126, 24, "cell-ok", rx=3)
    f.mono(668, 118, "Mon: 1 / 2", "okt", 11.5)
    f.rect(794, 102, 126, 24, "cell-ok", rx=3)
    f.mono(802, 118, "Tue: 1 / 2", "okt", 11.5)
    f.text(660, 148, "Lock dates in order; assign at check-in", "muted", 11.5)

    # Card 4: Arbitrary time ranges
    f.bar_rect(24, 184, 444, 118, "new")
    f.text(40, 206, "4. Arbitrary time intervals (Meeting rooms)", "", 13.5, 650)
    f.mono(40, 228, "EXCLUDE USING gist (room_id WITH =, during WITH &&)", "newt", 11)
    f.rect(40, 238, 188, 24, "cell-new", rx=3)
    f.mono(48, 254, "r1  [10:00, 11:00) OK", "newt", 11.2)
    f.rect(236, 238, 216, 24, "cell-hl", rx=3)
    f.mono(244, 254, "r1  [10:30, 11:30) 23P01", "hlt", 11.2)
    f.text(40, 284, "Half-open ranges; include cleaning buffer + time zone", "muted", 11.5)

    # Card 5: Train route segments
    f.bar_rect(492, 184, 444, 118, "ok")
    f.text(508, 206, "5. Route segments (Train seat 5A: A-B-C-D-E)", "", 13.5, 650)
    f.mono(508, 228, "UPDATE ... SET used = used | 3 WHERE (used & 3) = 0", "okt", 11)
    segs = [("A->B (1)", "cell-ok"), ("B->C (1)", "cell-ok"), ("C->D (0)", "cell"), ("D->E (0)", "cell")]
    for i, (lbl, cls) in enumerate(segs):
        sx = 508 + i * 102
        f.rect(sx, 238, 96, 24, cls, rx=3)
        f.mono(sx + 48, 254, lbl, "", 11, 600, "middle")
    f.text(508, 284, "Two passengers share seat 5A on disjoint legs (A->C, C->E)", "muted", 11.5)

    f.save()


# ---------------------------------------------------------------------------
# 12: Hotel Room Fragmentation vs Deferred Assignment
# ---------------------------------------------------------------------------
def fig12_room_assignment():
    f = Fig(
        "12-room-assignment.svg",
        940,
        245,
        "Eager room assignment versus deferred check-in assignment",
        "Left: pre-assigning Yuri to 201 on Monday and Xan to 202 on Tuesday blocks Zoe's 2-night stay. Right: deferring assignment gives Yuri 202 on Monday, Xan 202 on Tuesday, and Zoe 201 for both nights.",
    )
    # Left panel
    f.rect(20, 16, 440, 212, "panel", rx=8)
    f.text(38, 42, "Pre-assigned at booking (8% stays blocked)", "hlt", 14, 700)
    f.text(200, 68, "Monday", "muted", 12, 600, "middle")
    f.text(350, 68, "Tuesday", "muted", 12, 600, "middle")

    f.text(44, 102, "Room 201", "", 12.5, 650)
    f.rect(128, 80, 142, 34, "cell-new", rx=5)
    f.text(199, 101, "Yuri (fixed)", "newt", 12, 600, "middle")
    f.rect(278, 80, 142, 34, "cell", rx=5)
    f.text(349, 101, "free", "muted", 12, anchor="middle")

    f.text(44, 148, "Room 202", "", 12.5, 650)
    f.rect(128, 126, 142, 34, "cell", rx=5)
    f.text(199, 147, "free", "muted", 12, anchor="middle")
    f.rect(278, 126, 142, 34, "cell-new", rx=5)
    f.text(349, 147, "Xan (fixed)", "newt", 12, 600, "middle")

    f.rect(40, 176, 398, 36, "tint-hl", rx=5)
    f.text(239, 199, "Zoe (Mon+Tue): no single room free both nights -> blocked", "hlt", 12, 650, "middle")

    # Right panel
    f.rect(480, 16, 440, 212, "panel", rx=8)
    f.text(498, 42, "Nightly counts + assign at check-in (0% blocked)", "okt", 14, 700)
    f.text(660, 68, "Monday (2/2)", "okt", 12, 600, "middle")
    f.text(810, 68, "Tuesday (2/2)", "okt", 12, 600, "middle")

    f.text(504, 102, "Room 201", "", 12.5, 650)
    f.rect(588, 80, 292, 34, "tint-ok", rx=5)
    f.text(734, 101, "Zoe (Mon + Tue, one room)", "okt", 12.5, 650, "middle")

    f.text(504, 148, "Room 202", "", 12.5, 650)
    f.rect(588, 126, 142, 34, "cell-new", rx=5)
    f.text(659, 147, "Yuri", "newt", 12, 600, "middle")
    f.rect(738, 126, 142, 34, "cell-new", rx=5)
    f.text(809, 147, "Xan", "newt", 12, 600, "middle")

    f.rect(500, 176, 398, 36, "tint-ok", rx=5)
    f.text(699, 199, "Interval partitioning: nightly max <= 2 rooms guarantees a fit", "okt", 12, 650, "middle")

    f.save()


# ---------------------------------------------------------------------------
# 13: Multi-Shard Booking (trip-5: flights f1 + f2)
# ---------------------------------------------------------------------------
def fig13_two_shards():
    f = Fig(
        "13-two-shards.svg",
        960,
        365,
        "Two-shard atomic booking for trip-5 across flights f1 and f2",
        "Trip coordinator prepares f1 (h51) and f2 (h52) into confirming, authorizes payment, durably saves sell or cancel, and delivers the decision idempotently; out-of-order release ends held h52 before a late prepare arrives.",
    )
    f.text(24, 28, "Multi-shard trip-5: durable coordinator decision across flight f1 and flight f2", "", 15, 700)

    # Left: Commit flow
    f.rect(20, 46, 560, 300, "panel", rx=8)
    f.text(36, 68, "ALL-OR-NOTHING TWO-PHASE BOOKING", "band", 11.5)

    xs = [(106, "Trip Shard"), (266, "Flight f1 (h51)"), (410, "Flight f2 (h52)"), (526, "Fernpay")]
    for cx, lbl in xs:
        f.text(cx, 92, lbl, "", 12, 650, "middle")
        f.line(cx, 100, cx, 326, "ln-dash", False)

    # Step 1: Prepare both
    f.line(106, 122, 264, 122, "ln-new")
    f.line(106, 138, 408, 138, "ln-new")
    f.text(186, 116, "prepare -> confirming", "newt", 11, anchor="middle")
    f.step(48, 130, 1)

    f.line(264, 162, 108, 162, "ln-ok")
    f.line(408, 178, 108, 178, "ln-ok")
    f.text(338, 172, "YES (no local timeout)", "okt", 11, anchor="middle")

    # Step 2: Auth payment
    f.line(106, 208, 524, 208, "ln-new")
    f.text(315, 202, "authorize payment (manual capture)", "newt", 11.5, anchor="middle")
    f.line(524, 228, 108, 228, "ln-ok")
    f.text(315, 223, "approved", "okt", 11, anchor="middle")
    f.step(48, 218, 2)

    # Step 3: Durable decision
    f.rect(38, 244, 136, 28, "tint-ok", rx=5)
    f.mono(106, 262, "COMMIT: sell", "okt", 11.5, 700, "middle")
    f.step(48, 292, 3)

    # Step 4: Tell shards + capture
    f.text(345, 286, "sell (retry until acked) + capture", "okt", 11, anchor="middle")
    f.line(106, 296, 264, 296, "ln-ok")
    f.line(106, 310, 408, 310, "ln-ok")
    f.line(106, 324, 524, 324, "ln-ok")

    # Right: Out-of-order release rule
    f.rect(600, 46, 340, 300, "panel", rx=8)
    f.text(616, 68, "OUT-OF-ORDER CANCEL RULE", "band", 11.5)

    f.text(682, 92, "Trip Shard", "", 12, 650, "middle")
    f.text(856, 92, "Flight f2 (h52)", "", 12, 650, "middle")
    f.line(682, 100, 682, 284, "ln-dash", False)
    f.line(856, 100, 856, 284, "ln-dash", False)

    # Delayed prepare crosses early release
    f.path("M682,126 L854,234", "ln-dash-hl")
    f.text(778, 138, "slow prepare", "hlt", 11)

    f.path("M682,174 L854,174", "ln-hl")
    f.text(768, 168, "cancel arrives first", "hlt", 11.5, 650, "middle")
    f.pill(792, 182, 130, 22, "end held h52", "hl", mono=True, size=10.5)

    f.pill(786, 240, 140, 24, "late prepare -> NO", "ok", mono=True, size=10.5)
    f.step(622, 174, 4)

    f.rect(616, 292, 308, 42, "tint-ok", rx=5)
    f.text(770, 310, "Ending a still-held seat on cancel stops", "okt", 11.5, 600, "middle")
    f.text(770, 326, "late prepares from sticking in confirming", "okt", 11.5, 600, "middle")

    f.save()


# ---------------------------------------------------------------------------
# 14: Cancellation & Waitlist Handoff (Two Separate Transactions)
# ---------------------------------------------------------------------------
def fig14_cancellation_waitlist():
    f = Fig(
        "14-cancellation-waitlist.svg",
        960,
        285,
        "Cancellation and waitlist offer in two separate transactions",
        "Transaction 1 voids Cara's ticket, cancels booking-h7, saves refund-h7, and marks seat 14C available only to the waitlist. Transaction 2 locks Eli before 14C to preserve global lock order, claims h30, waits for cross-region replication, then emails Eli.",
    )
    f.text(24, 28, "Cancelling booking-h7 and offering 14C to Eli on the waitlist (two transactions)", "", 15, 700)

    # Tx 1 panel
    f.rect(24, 48, 360, 186, "box-hl", rx=7)
    f.rect(24, 48, 360, 28, "tint-hl", rx=6)
    f.text(38, 67, "Transaction 1: Cancel booking-h7", "hlt", 13, 700)
    f.step(366, 62, 1)

    f.text(40, 96, "Lock booking-h7 -> seat 14C:", "", 12, 650)
    f.mono(40, 118, "1. ticket:  valid -> void", "hlt", 11.5)
    f.mono(40, 138, "2. booking: paid  -> cancelled", "hlt", 11.5)
    f.mono(40, 158, "3. save payment_step 'refund-h7'", "newt", 11.5)
    f.mono(40, 178, "4. seat 14C: available, alloc='waitlist'", "okt", 11.5, 650)
    f.pill(40, 194, 260, 24, "Wait for 2nd region -> call Fernpay refund", "new", size=11)

    # Middle handoff arrow
    f.line(384, 142, 466, 142, "ln-ok")
    f.text(425, 126, "Public claims", "muted", 11, anchor="middle")
    f.text(425, 138, "blocked", "hlt", 11, 650, "middle")

    # Tx 2 panel
    f.rect(468, 48, 326, 186, "box-ok", rx=7)
    f.rect(468, 48, 326, 28, "tint-ok", rx=6)
    f.text(482, 67, "Transaction 2: Waitlist Worker", "okt", 13, 700)
    f.step(776, 62, 2)

    f.text(484, 96, "Preserves global lock order:", "", 12, 650)
    f.mono(484, 118, "1. lock event_buyers ('e7','eli')", "newt", 11.5)
    f.mono(484, 138, "2. check Eli's ticket limit", "", 11.5)
    f.mono(484, 158, "3. lock seat 14C -> hold h30 (30m)", "okt", 11.5, 650)
    f.mono(484, 178, "4. COMMIT (sync to 2nd region)", "okt", 11.5, 650)
    f.pill(484, 194, 242, 24, "Avoids seat->buyer deadlock", "ok", size=11)

    # Email Eli
    f.line(794, 142, 826, 142, "ln-ok")
    f.node(828, 106, 108, 72, "Email Eli", "Offer h30", sub2="30 min to pay", accent="ok")
    f.step(810, 124, 3)

    f.text(480, 264, "Offline scanners: stop reselling cancelled seats early enough for every scanner to sync voided ticket IDs.", "muted", 12, anchor="middle")

    f.save()


# ---------------------------------------------------------------------------
# 15: Multi-Region WAL Replication & Safe Failover
# ---------------------------------------------------------------------------
def fig15_failover():
    f = Fig(
        "15-failover.svg",
        960,
        320,
        "Multi-region ordered WAL replication and selective synchronous commit",
        "East primary commits h7, checkout booking-h7 (sync), 14C sold (sync), and Dan's local-only hold h9 on 14D. After east fails, central promotes with 14C sold and h9 absent; Dan's checkout is safely rejected with zero double sales.",
    )
    f.text(24, 28, "Five-copy quorum (2 east, 2 central, 1 west): ordered WAL preserves every sale", "", 15, 700)

    # Top: East Primary WAL
    f.text(24, 62, "EAST PRIMARY (FAILS)", "band", 11.5)
    f.log_bar(
        24,
        72,
        590,
        42,
        [
            ("1. h7 (14C)", "cell-ok"),
            ("2. booking-h7", "cell-ok"),
            ("3. 14C sold", "cell-ok"),
            ("4. h9 (14D) local", "cell-hl"),
        ],
    )
    f.pill(630, 81, 142, 24, "1-3: sync_commit=on", "ok", mono=True, size=10.5)
    f.pill(782, 81, 154, 24, "4: sync_commit=local", "hl", mono=True, size=10.5)

    # Sync boundary line
    f.line(466, 62, 466, 206, "ln-dash-ok", False)
    f.text(466, 56, "replicated to 3 of 5 copies", "okt", 11.5, 650, "middle")

    # Bottom: Central Promoted Primary WAL
    f.text(24, 154, "CENTRAL NEW PRIMARY (PROMOTED)", "band", 11.5)
    f.log_bar(
        24,
        164,
        442,
        42,
        [
            ("1. h7 (14C)", "cell-ok"),
            ("2. booking-h7", "cell-ok"),
            ("3. 14C sold", "cell-ok"),
        ],
    )
    # Missing slot for h9
    f.rect(470, 164, 142, 42, "tint-hl", rx=4)
    f.mono(541, 189, "h9 not present", "hlt", 11.5, 650, "middle")

    f.step(466, 134, 1)

    # Outcomes after failover
    f.rect(24, 232, 442, 68, "tint-ok", rx=6)
    f.text(40, 254, "Seat 14C (Cara's sale): durable", "okt", 13, 650)
    f.text(40, 274, "Ordered WAL guarantees h7 + booking-h7 + sold all survive.", "muted", 12)
    f.text(40, 290, "Payment workers resume checking any pending steps.", "muted", 12)
    f.step(448, 248, 2)

    f.rect(490, 232, 446, 68, "tint-hl", rx=6)
    f.text(506, 254, "Seat 14D (Dan's local hold h9): dropped safely", "hlt", 13, 650)
    f.text(506, 274, "14D returns to available. If Dan posts checkout for h9,", "muted", 12)
    f.text(506, 290, "new primary rejects it -> zero payment call, zero double sale.", "muted", 12)
    f.step(918, 248, 3)

    f.save()


# ---------------------------------------------------------------------------
# 16: Full Evolved Synthesis Architecture
# ---------------------------------------------------------------------------
def fig16_evolved_architecture():
    f = Fig(
        "16-evolved-architecture.svg",
        1040,
        486,
        "Full evolved multi-plane architecture for Stagefern",
        "Shows four planes: Edge and Waiting Room (CDN, Queue Service, Queue DB), Request Entry (API Gateway verifying passes and caps), Authoritative Booking Plane (Booking Service, 8 event-sharded 5-copy PostgreSQL clusters, Expiry/Payment/Waitlist Workers, Fernpay), and Derived Event Plane (Outbox/Kafka feeding Live Map SSE, Ticket Delivery, and Search/Reports).",
    )
    f.text(24, 28, "Full evolved architecture: four isolated planes around event-sharded booking truth", "", 15.5, 700)

    # Plane 1: Edge & Waiting Room (top)
    f.rect(20, 44, 1000, 104, "panel", rx=8)
    f.text(36, 64, "1. EDGE & VIRTUAL WAITING ROOM (ABSORBS 1M CROWD)", "band", 11.5)
    f.stack(36, 82, 128, 52, "Buyers", "1M waiting / 6k live", accent="new")
    f.node(210, 78, 152, 56, "CDN", "Queue JSON · Map snap", accent="new")
    f.stack(420, 82, 174, 52, "Queue Service", "Shuffle · Passes (20/s)", accent="new")
    f.cylinder(652, 72, 134, 64, "Queue DB", "Entries · Serving #", tone="new")
    f.node(836, 78, 168, 56, "Trust & Presale", "Pre-sale checks", accent="new")

    f.line(164, 106, 208, 106, "ln-new")
    f.line(362, 106, 418, 106, "ln-new")
    f.line(594, 106, 650, 106, "ln-new")
    f.line(786, 106, 834, 106, "ln-dash")
    f.step(390, 86, 1)

    # Plane 2 + 3: API Gateway + Authoritative Booking Plane (middle)
    f.rect(20, 166, 1000, 162, "panel", rx=8)
    f.text(132, 186, "2. REQUEST ENTRY & AUTHORITATIVE BOOKING PLANE (ONE SHARD PER EVENT)", "band", 11.5)

    f.octagon(36, 212, 146, 72, "API Gateway", "Pass sig · Event cap", tone="ok")
    f.stack(238, 216, 172, 68, "Booking Service", "Claims · Holds · Orders", accent="ok")
    f.cylinder(476, 202, 168, 86, "8 Event Shards", "PG · 5 copies / 3 sync", tone="ok")
    f.stack(702, 200, 148, 48, "Booking Workers", "Expiry · Pay · Waitlist", accent="ok")
    f.node(884, 200, 120, 52, "Fernpay", "Auth · Capture", accent="new")
    f.rect(690, 270, 316, 42, "tint-ok", rx=5)
    f.text(848, 287, "Same shard transaction owns:", "okt", 11.5, 650, "middle")
    f.mono(848, 303, "seats · pools · bookings · payment_steps · outbox", "muted", 9.8, anchor="middle")

    # Connections into Plane 2/3
    f.path("M507,134 L507,156 L109,156 L109,210", "ln-ok")
    f.text(310, 151, "signed 15 min shopping pass", "okt", 11.5, anchor="middle")
    f.line(182, 248, 236, 248, "ln-ok")
    f.line(410, 248, 474, 248, "ln-ok")
    f.line(644, 224, 700, 224, "ln-ok")
    f.line(850, 224, 882, 224, "ln-new")
    f.step(442, 228, 2)
    f.step(866, 208, 3)

    # Plane 4: Derived Event Plane (bottom)
    f.rect(20, 344, 1000, 124, "panel", rx=8)
    f.text(136, 364, "3. ASYNC STREAMS (WAL CDC FOR MAP · OUTBOX FOR DOMAIN EVENTS) & DERIVED VIEWS", "band", 11.5)

    f.rect(42, 378, 118, 34, "cell-new", rx=5)
    f.mono(101, 399, "WAL CDC", "newt", 11.5, 700, "middle")
    f.rect(42, 420, 118, 34, "cell-ok", rx=5)
    f.mono(101, 441, "Outbox->Kafka", "okt", 11, 700, "middle")

    f.node(218, 374, 212, 48, "Live Map Server", "Max ver · 1 s SSE · Best-50", accent="new")
    f.node(470, 374, 186, 48, "Ticket Delivery", "Email · Wallet (idem)", accent="ok")
    f.node(696, 374, 146, 48, "Queue Sync", "Done · sold_out", accent="new")
    f.node(874, 374, 130, 48, "Search/BI", "Catalog · Reports", accent="new")

    # Streams from DB shards down to WAL CDC and Outbox->Kafka
    f.path("M544,288 L544,334 L101,334 L101,376", "ln-dash-new")
    f.path("M576,288 L576,338 L28,338 L28,437 L40,437", "ln-dash-ok")
    f.step(360, 334, 4)

    # WAL CDC -> Live Map Server
    f.line(160, 395, 216, 395, "ln-new")
    # Outbox->Kafka -> Ticket Delivery, Queue Sync, Search/BI
    f.path("M160,437 L563,437 L563,424", "ln-ok")
    f.path("M563,437 L769,437 L769,424", "ln-new")
    f.path("M769,437 L939,437 L939,424", "ln-grey")

    f.save()


# ---------------------------------------------------------------------------
# 17: Schematic Growth Staircase (S1 Migration Progression)
# ---------------------------------------------------------------------------
def fig17_growth_stages():
    f = Fig(
        "17-growth-stages.svg",
        960,
        310,
        "Schematic growth staircase for reservation architecture",
        "Six evolutionary stages from single-DB conditional updates up to confirming+payment steps, expiry+live map, waiting room, event sharding, and bucketed pools, each triggered by a measured threshold.",
    )
    f.text(24, 28, "Evolution stages: add each mechanism only when its measured trigger arrives (schematic)", "", 14.5, 700)

    stages = [
        ("Stage 1", "Conditional SQL", "1 DB · hold_id", "first concurrent\nclaims"),
        ("Stage 2", "confirming +", "payment_steps", "timeouts / slow\ncard auths"),
        ("Stage 3", "Expiry worker", "+ live seat map", "stale map >2s /\nabandoned holds"),
        ("Stage 4", "Shuffled queue", "+ signed passes", "on-sale rush\n>> seat count"),
        ("Stage 5", "Event shards", "+ 5-copy quorum", "multi-event peak\n>1k tx/s / DR"),
        ("Stage 6", "Pool buckets", "or micro-batch", "single SKU row\n>250 claims/s"),
    ]
    sw = 140
    gap = 14
    base_y = 248
    step_h = 30
    for i, (st, t1, t2, trig) in enumerate(stages):
        x = 24 + i * (sw + gap)
        y = base_y - i * step_h
        cls = "tint-ok" if i in (0, 1, 5) else "box-new"
        f.rect(x, y - 48, sw, 48, cls, rx=6)
        f.text(x + sw / 2, y - 31, t1, "", 12.5, 650, "middle")
        f.text(x + sw / 2, y - 13, t2, "muted", 11, anchor="middle")
        f.text(x + 6, y - 54, st, "band", 10.5)
        if i > 0:
            # Riser connector from previous tread
            px = x - gap
            py = base_y - (i - 1) * step_h
            f.path(f"M{px},{py - 24} L{x - 4},{py - 24} L{x - 4},{y - 24} L{x},{y - 24}", "ln-ok")
        # Trigger label underneath
        lines = trig.split("\n")
        for li, ln in enumerate(lines):
            f.text(x + sw / 2, y + 16 + li * 14, ln, "hlt" if i >= 3 else "muted", 10.5, 600 if i >= 3 else None, "middle")

    f.save()


def main():
    fig00_overview()
    fig01_baseline()
    fig02_one_seat_race()
    fig03_multi_seat_claim()
    fig04_expiry_and_checkout()
    fig05_seat_storage_layout()
    fig06_checkout_and_late_payment()
    fig07_pool_release()
    fig08_busy_pool()
    fig09_waiting_room()
    fig10_seat_map()
    fig11_storage_shapes()
    fig12_room_assignment()
    fig13_two_shards()
    fig14_cancellation_waitlist()
    fig15_failover()
    fig16_evolved_architecture()
    fig17_growth_stages()


if __name__ == "__main__":
    main()
