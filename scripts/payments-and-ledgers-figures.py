"""Figures for markdown/system-design/10-problems/14-payments-and-ledgers.md.

Uses the classes and colours of scripts/feed-figures.py: grey for parts the
reader already knows, blue for the part a figure adds or the active path,
orange for a loss, a failure or a cost, green for a good outcome.

The running example: Alice has $100.00, with $40.00 held by hold-5, so $60.00
is available. Transfer t17 sends Bob $30.00, and t18 asks for $50.00. Cara pays
theatre m9 $30.00 for seat 14C as payment p7, through provider A, with
operations auth-7, capture-7 and refund-7. Fernpay's fee is $1.17 and provider
A's is $0.75. m9 refunds $10.00 and is paid $18.83 as payout po3. Payment p11
shows a switch from provider A to provider B. Alice is on shard L3, Bob on L6.

Usage: python3 scripts/payments-and-ledgers-figures.py markdown/system-design/10-problems/assets/payments-and-ledgers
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


# ---------------------------------------------------------------- figure 1
f = Fig("01-one-transfer.svg", 1200, 430,
        "Two separate balance updates lose $30.00 after a crash; one posting changes both wallets together")
f.rect(20, 20, 500, 390, "panel", 12)
f.rect(540, 20, 640, 390, "panel", 12)
f.text(40, 52, "TWO BALANCE UPDATES", "band")
f.text(560, 52, "ONE POSTING IN THE LEDGER", "band")

f.rect(50, 80, 200, 92, "box")
f.text(150, 108, "Alice's balance", "", 15, 600, "middle")
f.mono(150, 134, "$100.00 → $70.00", "", 15, 600, "middle")
f.text(150, 158, "committed", "muted", 13, anchor="middle")
f.path("M252,126 H288", "ln-hl")
f.rect(292, 80, 200, 92, "box-hl")
f.text(392, 120, "the service crashes", "hlt", 15, 600, "middle")
f.text(392, 144, "before the second update", "muted", 13, anchor="middle")
f.path("M392,176 V228", "ln-dash")
f.rect(292, 232, 200, 92, "box")
f.text(392, 260, "Bob's balance", "", 15, 600, "middle")
f.mono(392, 286, "$0.00", "", 15, 600, "middle")
f.text(392, 310, "never updated", "muted", 13, anchor="middle")
f.text(270, 362, "$30.00 is missing.", "hlt", 15, 600, "middle")
f.text(270, 386, "Neither balance shows which payment went wrong.", "muted", 14, anchor="middle")

f.rect(560, 76, 600, 250, "box-new")
f.text(580, 106, "one database transaction", "newt", 14, 600)
f.text(1140, 106, "posting t17, result: posted", "", 14, 600, "end")
hx = (580, 800, 900, 1140)
for x, t, a in ((hx[0], "account", "start"), (hx[1], "side", "start"), (hx[2] + 70, "amount", "end"),
                (hx[3], "balance after", "end")):
    f.text(x, 140, t, "muted", 13, anchor=a)
for y, acct, side, bal, why in ((152, "wallet:alice", "debit", "$70.00", "Fernpay owes Alice less"),
                                (206, "wallet:bob", "credit", "$30.00", "Fernpay owes Bob more")):
    f.rect(574, y, 572, 44, "cell-new", 6)
    f.mono(584, y + 28, acct, "", 14, 600)
    f.text(800, y + 28, side, "", 14)
    f.mono(970, y + 28, "$30.00", "", 14, 600, "end")
    f.mono(1136, y + 28, bal, "", 14, 600, "end")
f.text(580, 286, "debits $30.00 = credits $30.00", "okt", 15, 600)
f.text(580, 310, "The same transaction checks that Alice has the money.", "muted", 14)
f.text(860, 362, "Either all of it commits, or none of it does.", "okt", 15, 600, "middle")
f.text(860, 386, "If t17 is sent again, it gets the saved result.", "muted", 14, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 2
f = Fig("02-architecture.svg", 1200, 690,
        "Clients, the API, the card vault, the payments service, the ledger shards, provider connectors and reconciliation")
f.node(20, 40, 160, 66, "Cara's browser", "card form")
f.node(20, 180, 160, 66, "theatre m9", "its server")
f.node(20, 290, 160, 66, "Alice's app", "wallet")
f.node(250, 40, 180, 66, "card vault", "card number to token", "box-ink")
f.path("M182,73 H246", "ln")
f.text(214, 62, "card", "muted", 12, anchor="middle")
f.rect(250, 180, 120, 176, "box")
f.text(310, 262, "API", "", 15, 600, "middle")
f.text(310, 284, "identity, limits", "muted", 12, anchor="middle")
f.path("M182,213 H246", "ln-new")
f.path("M182,323 H246", "ln-new")

f.rect(450, 130, 260, 170, "box-new")
f.text(580, 160, "payments service", "", 16, 700, "middle")
f.text(580, 182, "attempts, calls, refunds, payouts", "muted", 13, anchor="middle")
f.rect(470, 196, 220, 88, "cell-new", 6)
f.text(580, 220, "payments database", "", 14, 600, "middle")
f.mono(580, 244, "p7, auth-7, capture-7", "", 13, anchor="middle")
f.text(580, 268, "saved before each call", "muted", 13, anchor="middle")
f.rect(450, 372, 260, 170, "box-new")
f.text(580, 402, "ledger service", "", 16, 700, "middle")
f.text(580, 424, "balances checked in the posting", "muted", 13, anchor="middle")
f.rect(470, 438, 220, 88, "cell-new", 6)
f.text(580, 462, "ledger shards L1 to L16", "", 14, 600, "middle")
f.text(580, 486, "postings, entries,", "muted", 13, anchor="middle")
f.text(580, 506, "balances, holds", "muted", 13, anchor="middle")
f.path("M372,226 H446", "ln-new")
f.path("M372,330 C410,340 410,430 446,440", "ln-new")
f.text(394, 404, "transfers", "muted", 12, anchor="end")
f.path("M580,302 V368", "ln-new")
f.text(590, 340, "post, by posting key", "newt", 13, 600)

f.node(790, 130, 170, 76, "connectors", "one per provider")
f.node(790, 232, 170, 68, "webhook intake", "verify, save, reply")
f.path("M712,168 H786", "ln-new")
f.text(749, 158, "calls", "muted", 12, anchor="middle")
f.path("M788,266 H714", "ln-grey")
f.text(751, 256, "results", "muted", 12, anchor="middle")
f.path("M432,60 H875 V126", "ln-dash")
f.text(640, 50, "the vault adds the card number on the way out", "muted", 13, anchor="middle")
f.rect(1020, 100, 166, 218, "panel", 10)
for i, (t, sub) in enumerate((("provider A", "cards"), ("provider B", "cards"), ("banks", "payouts, deposits"))):
    f.node(1030, 110 + i * 68, 146, 60, t, sub)
f.path("M962,168 H1016", "ln-new")
f.path("M1018,266 H964", "ln-grey")
f.rect(790, 372, 170, 170, "box")
f.text(875, 404, "reconciliation", "", 15, 600, "middle")
lines(f, 875, 432, ["compares every", "operation, report line", "and bank deposit,", "and opens cases"], "muted", 13, 22,
      "middle")
f.path("M1103,320 V456 H964", "ln-grey")
f.text(1034, 446, "reports and", "muted", 12, anchor="middle")
f.text(1034, 474, "statements", "muted", 12, anchor="middle")
f.path("M788,456 H714", "ln-new")
f.text(751, 446, "postings", "muted", 12, anchor="middle")
f.path("M830,370 C820,330 770,300 716,288", "ln-grey")
f.text(790, 346, "evidence", "muted", 12, anchor="end")

f.node(450, 594, 260, 64, "event log (Kafka)", "fed by both services' outboxes")
f.path("M580,544 V590", "ln-grey")
f.node(160, 594, 200, 64, "merchant webhooks", "sent again until accepted")
f.path("M446,626 H364", "ln-grey")
f.node(790, 594, 370, 64, "dashboards, statements, search, warehouse", "can be rebuilt")
f.path("M712,626 H786", "ln-grey")
f.save()

# ---------------------------------------------------------------- figure 3
f = Fig("03-money-flow.svg", 1200, 560,
        "Seven postings for payment p7, a refund and a payout; debits equal credits in every row")
cols = [("A-receivable", 262), ("bank", 376), ("costs", 490), ("m9:pending", 618), ("m9:available", 732),
        ("refunds in transit", 846), ("payouts in transit", 960), ("fees", 1074)]
CW = 108
f.rect(254, 20, 352, 474, "panel", 10)
f.rect(610, 20, 576, 474, "panel", 10)
f.text(430, 44, "ASSETS AND EXPENSES: A DEBIT ADDS", "band", 13, anchor="middle")
f.text(898, 44, "LIABILITIES AND REVENUE: A CREDIT ADDS", "band", 13, anchor="middle")
for name, x in cols:
    if name.endswith("in transit"):
        f.text(x + CW / 2, 66, name.split()[0], "", 12, 600, "middle")
        f.text(x + CW / 2, 81, "in transit", "", 12, 600, "middle")
    else:
        f.mono(x + CW / 2, 74, name, "", 12.5, 600, "middle")
rows = [("1", "day 1: capture-7 succeeds", {0: ("D", "30.00"), 3: ("C", "28.83"), 7: ("C", "1.17")}),
        ("2", "day 3: provider A pays", {0: ("C", "30.00"), 1: ("D", "29.25"), 2: ("D", "0.75")}),
        ("3", "day 3: m9's money released", {3: ("D", "28.83"), 4: ("C", "28.83")}),
        ("4", "day 4: refund-7 starts", {4: ("D", "10.00"), 5: ("C", "10.00")}),
        ("5", "day 4: refund-7 succeeds", {5: ("D", "10.00"), 0: ("C", "10.00")}),
        ("6", "day 5: payout po3 starts", {4: ("D", "18.83"), 6: ("C", "18.83")}),
        ("7", "day 6: the bank confirms po3", {6: ("D", "18.83"), 1: ("C", "18.83")})]
for i, (n, label, cells) in enumerate(rows):
    y = 94 + i * 50
    f.step(30, y + 20, n)
    f.text(48, y + 25, label, "", 14, 600)
    for c, (side, amt) in cells.items():
        x = cols[c][1]
        f.rect(x, y, CW, 40, "cell-new" if side == "D" else "cell", 5)
        f.text(x + 12, y + 26, side, "newt" if side == "D" else "muted", 14, 700)
        f.mono(x + CW - 10, y + 26, amt, "", 14, 600, "end")
f.text(48, 474, "balance afterwards", "", 14, 600)
for (name, x), v in zip(cols, ("−10.00", "10.42", "0.75", "0.00", "0.00", "0.00", "0.00", "1.17")):
    f.rect(x, 448, CW, 40, "cell-ok", 5)
    f.mono(x + CW - 10, 474, v, "", 14, 700, "end")
f.text(430, 522, "−10.00 + 10.42 + 0.75 = 1.17", "okt", 15, 600, "middle")
f.text(898, 522, "0.00 + 0.00 + 0.00 + 0.00 + 1.17 = 1.17", "okt", 15, 600, "middle")
f.text(600, 548, "D is a debit, C is a credit. Amounts are in US dollars.", "muted", 13, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 4
f = Fig("04-funds-check.svg", 1200, 400,
        "t17 and t18 arrive together; t18 waits for Alice's row and sees the balance after t17")
f.rect(20, 20, 1160, 104, "panel", 12)
f.rect(20, 136, 1160, 104, "panel", 12)
f.rect(20, 252, 1160, 104, "panel", 12)
f.text(40, 78, "t17, $30.00", "", 15, 600)
f.text(40, 194, "Alice's balance row", "", 15, 600)
f.text(40, 310, "t18, $50.00", "", 15, 600)


def stage(x, y, w, rows_, cls):
    f.rect(x, y, w, 64, cls, 6)
    if len(rows_) == 1:
        f.text(x + w / 2, y + 37, rows_[0], "", 14, 600, "middle")
    else:
        f.text(x + w / 2, y + 27, rows_[0], "", 14, 600, "middle")
        f.text(x + w / 2, y + 48, rows_[1], "muted", 13, anchor="middle")


stage(220, 40, 120, ["claim t17"], "cell-new")
stage(350, 40, 120, ["lock the row"], "cell-new")
stage(480, 40, 190, ["$60.00 covers $30.00", "save the entries"], "cell-ok")
stage(680, 40, 110, ["commit"], "cell-ok")
stage(220, 272, 120, ["claim t18"], "cell-new")
stage(350, 272, 440, ["waits for the lock"], "cell-hl")
stage(800, 272, 230, ["$30.00 can't cover $50.00", "save the result: declined"], "cell-hl")
stage(1040, 272, 110, ["commit"], "cell-ok")
for x, w, p, h, a, cls in ((350, 440, "$100.00", "$40.00", "$60.00", "cell"),
                           (800, 350, "$70.00", "$40.00", "$30.00", "cell-new")):
    f.rect(x, 156, w, 64, cls, 6)
    f.text(x + w / 2, 182, f"posted {p}, held {h}", "", 14, anchor="middle")
    f.text(x + w / 2, 204, f"available {a}", "", 14, 700, "middle")
f.path("M410,106 V152", "ln-new")
f.path("M735,106 V130 H815 V152", "ln-new")
f.path("M915,222 V268", "ln-new")
f.text(600, 384, "The check and the update use the same locked row, so t18 can't use the old $60.00.", "muted", 14,
       anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 5
f = Fig("05-holds.svg", 1200, 416,
        "A hold lowers the available balance without changing the posted balance; a capture or expiry ends it")
X0, S = 400, 5.0
f.rect(20, 20, 1160, 150, "panel", 12)
f.rect(20, 184, 1160, 212, "panel", 12)
f.text(40, 48, "BEFORE HOLD-5 ENDS", "band")
f.text(40, 212, "HOLD-5 ENDS IN ONE OF THESE WAYS", "band")


def bar(y, label, sub, held, avail, posted):
    f.text(40, y + 18, label, "", 15, 600)
    f.text(40, y + 38, sub, "muted", 13)
    x = X0
    if held:
        f.rect(x, y, held * S, 44, "cell-hl", 4)
        f.text(x + held * S / 2, y + 27, f"held ${held}.00", "", 13, 600, "middle")
        x += held * S
    f.rect(x, y, avail * S, 44, "cell-ok", 4)
    f.text(x + avail * S / 2, y + 27, f"available ${avail}.00", "", 13, 600, "middle")
    f.mono(1160, y + 27, f"posted ${posted}.00", "", 14, 600, "end")


bar(60, "Alice's wallet", "hold-5 keeps $40.00 for an order", 40, 60, 100)
bar(114, "after t17 sends $30.00", "available is posted minus held", 40, 30, 70)
bar(226, "the shop captures $35.00", "$35.00 is posted, $5.00 freed", 0, 35, 35)
bar(280, "or the shop cancels", "all $40.00 is freed, nothing posted", 0, 70, 70)
bar(334, "or hold-5 expires", "same as a cancellation", 0, 70, 70)
f.save()

# ---------------------------------------------------------------- figure 6
f = Fig("06-card-payment.svg", 1200, 720,
        "Each operation is committed before provider A is called, and each result is committed before it is reported")
LX = {"m9": 110, "pay": 370, "db": 620, "A": 870, "led": 1090}
for k, t in (("m9", "theatre's server"), ("pay", "payments service"), ("db", "payments database"), ("A", "provider A"),
             ("led", "ledger")):
    f.rect(LX[k] - 88, 20, 176, 40, "box-new" if k == "pay" else "box")
    f.text(LX[k], 45, t, "", 14, 600, "middle")
    f.path(f"M{LX[k]},62 V664", "ln-dash", False)


def msg(y, a, b, s, cls="ln-new", tcls="newt", pos=None, mono=False):
    x1, x2 = LX[a], LX[b]
    d = 6 if x2 > x1 else -6
    f.path(f"M{x1 + d},{y} H{x2 - d}", cls)
    cx = pos if pos is not None else (x1 + x2) / 2
    w = len(s) * (7.9 if mono else 6.9) + 10
    f.el.append(f'<rect x="{cx - w / 2}" y="{y - 24}" width="{w}" height="18" fill="#ffffff"/>')
    (f.mono if mono else f.text)(cx, y - 10, s, tcls, 13, 600, "middle")


f.el.append('<rect x="18" y="78" width="104" height="20" fill="#ffffff"/>')
f.text(22, 92, "AUTHORIZE", "band")
msg(116, "m9", "pay", "pay $30.00, key checkout-h7", pos=240)
f.step(22, 112, 1)
msg(152, "pay", "db", "commit p7 and auth-7")
f.step(22, 148, 2)
f.text(632, 157, "auth-7 is pending", "muted", 13)
msg(204, "pay", "A", "authorize, key auth-7", pos=495)
f.step(22, 200, 3)
f.rect(886, 182, 180, 44, "cell-new", 6)
f.text(976, 200, "no database transaction", "", 12, 600, "middle")
f.text(976, 217, "is open during the call", "", 12, 600, "middle")
msg(250, "A", "pay", "approved, reference A-8841", "ln-ok", "okt", pos=495)
msg(292, "pay", "db", "commit the result")
f.step(22, 288, 4)
msg(328, "pay", "m9", "authorized", "ln-ok", "okt", pos=240)

f.path("M20,356 H1180", "axis", False)
f.el.append('<rect x="18" y="370" width="330" height="20" fill="#ffffff"/>')
f.text(22, 384, "CAPTURE, AFTER THE SEAT IS CONFIRMED", "band")
msg(416, "m9", "pay", "capture $30.00", pos=240)
f.step(22, 412, 5)
msg(452, "pay", "db", "commit capture-7")
f.text(632, 457, "capture-7 is pending", "muted", 13)
msg(500, "pay", "A", "capture, key capture-7", pos=495)
f.step(22, 496, 6)
msg(544, "A", "pay", "captured", "ln-ok", "okt", pos=495)
msg(588, "pay", "db", "commit result, outbox")
f.step(22, 584, 7)
msg(624, "db", "led", "post capture-7: 30.00 = 28.83 + 1.17", pos=750)
f.step(22, 620, 8)
msg(650, "db", "m9", "captured, by webhook", "ln-ok", "okt", pos=240)
f.text(600, 700, "If any reply is lost, the operation stays pending and keeps its key.", "muted", 14, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 7
f = Fig("07-unknown-result.svg", 1200, 500,
        "capture-7 stays pending after a lost reply; the same key is safe to resend for a limited time, and any evidence ends in one finalizer")
f.rect(20, 20, 1160, 210, "panel", 12)
f.text(40, 50, "WHEN CAPTURE-7 GETS NO REPLY", "band")
f.rect(60, 74, 640, 46, "cell-ok", 6)
f.text(380, 102, "the same key can be sent again, to the same provider endpoint", "", 14, 600, "middle")
f.rect(706, 74, 60, 46, "cell-hl", 6)
f.text(736, 102, "margin", "", 12, 600, "middle")
f.rect(772, 74, 388, 46, "cell-hl", 6)
f.text(966, 102, "don't resend: the key may have been forgotten", "", 14, 600, "middle")
f.path("M60,150 H1160", "axis", False)
for x, a, b in ((60, "0:00", "saved, then sent"), (230, "30 s", "first check"), (703, "23:55", "last resend"),
                (769, "24:00", ""), (1000, "day 3", "settlement report")):
    f.path(f"M{x},144 V156", "ln-grey", False)
    f.mono(x, 176, a, "", 13, 600, "start" if x == 60 else "middle")
    if b:
        f.text(x, 196, b, "muted", 13, anchor="start" if x == 60 else ("end" if x == 703 else "middle"))
f.text(1160, 218, "capture-7 stays pending until there's evidence, however long that takes", "muted", 13, anchor="end")

for i, (t, s) in enumerate((("late reply", "from a resend"), ("status lookup", "by key or reference"),
                            ("webhook", "signature checked"), ("settlement report", "a captured line"))):
    y = 250 + i * 58
    f.rect(40, y, 260, 48, "box")
    f.text(54, y + 29, t, "", 14, 600)
    f.text(288, y + 29, s, "muted", 13, anchor="end")
    f.path(f"M302,{y + 24} C360,{y + 24} 380,362 436,362", "ln-new")
f.rect(440, 296, 300, 132, "box-new")
f.text(590, 324, "finalize capture-7", "", 16, 700, "middle")
lines(f, 590, 350, ["lock the payment row", "check the amount and currency", "if it's already final, change nothing"], "muted",
      13, 22, "middle")
f.text(590, 416, "otherwise save the result", "muted", 13, anchor="middle")
f.path("M742,340 C780,330 790,310 826,304", "ln-ok")
f.path("M742,386 C780,396 790,420 826,426", "ln-hl")
f.node(830, 266, 330, 74, "succeeded", "one result, and one posting called capture-7", "box-ok")
f.node(830, 390, 330, 74, "failed", "only when provider A confirms it didn't happen", "box-hl")
f.save()

# ---------------------------------------------------------------- figure 8
f = Fig("08-switching-providers.svg", 1200, 470,
        "Payment p11 moves from provider A to provider B; only the winning attempt is captured and the other is voided")
f.rect(20, 20, 1160, 112, "panel", 12)
f.rect(20, 144, 1160, 112, "panel", 12)
f.rect(20, 268, 1160, 112, "panel", 12)
f.text(40, 70, "attempt 1", "", 15, 700)
f.text(40, 92, "provider A", "muted", 13)
f.text(40, 194, "payment p11", "", 15, 700)
f.text(40, 216, "row lock", "muted", 13)
f.text(40, 318, "attempt 2", "", 15, 700)
f.text(40, 340, "provider B", "muted", 13)


def ev(x, y, w, a, b, cls):
    f.rect(x, y, w, 68, cls, 6)
    f.mono(x + w / 2, y + 28, a, "", 14, 600, "middle") if a[:4] in ("auth", "capt", "void") else \
        f.text(x + w / 2, y + 28, a, "", 14, 600, "middle")
    f.text(x + w / 2, y + 50, b, "muted", 13, anchor="middle")


ev(150, 42, 190, "auth-11.1", "no reply after 10 s", "cell-hl")
ev(300, 166, 190, "attempt 1 abandoned", "never capture it", "cell-hl")
ev(440, 290, 170, "auth-11.2", "approved", "cell-ok")
ev(590, 166, 170, "attempt 2 wins", "capture only this one", "cell-ok")
ev(740, 290, 170, "capture-11", "captured once", "cell-ok")
ev(640, 42, 200, "A's approval arrives", "late, by webhook", "cell-hl")
ev(800, 166, 220, "attempt 1 is abandoned", "so void its approval", "cell-new")
ev(980, 42, 180, "void-11.1", "releases the approval", "cell-new")
f.path("M300,112 C300,140 340,140 360,162", "ln-hl")
f.path("M440,236 C470,250 490,262 500,286", "ln-new")
f.path("M600,288 C640,280 650,260 660,238", "ln-ok")
f.path("M720,236 C760,250 790,262 800,286", "ln-ok")
f.path("M800,112 C810,136 830,146 850,162", "ln-new")
f.path("M980,164 C1010,154 1040,140 1060,114", "ln-new")
f.text(600, 412, "This is safe only because authorization and capture are separate calls.", "", 15, 600, "middle")
f.text(600, 438, "Cara's bank may reserve $30.00 twice for a while, but only one attempt can ever be captured.", "muted", 14,
       anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 9
f = Fig("09-in-transit.svg", 1200, 450,
        "Payout po3 moves $18.83 from m9 to an in-transit account before the bank is called, and one closing posting ends it")
for x, t, s in ((40, "m9:available", "what m9 can spend or withdraw"), (460, "payouts in transit", "sent, not yet confirmed"),
                (880, "bank", "Fernpay's money at its bank")):
    f.rect(x, 130, 280, 96, "box-new" if x == 460 else "box-ink")
    f.text(x + 140, 166, t, "", 16, 700, "middle")
    f.text(x + 140, 192, s, "muted", 13, anchor="middle")
f.path("M322,160 H456", "ln-new")
f.mono(389, 148, "po3:start", "newt", 13, 600, "middle")
f.path("M742,178 H876", "ln-ok")
f.mono(809, 166, "po3:done", "okt", 13, 600, "middle")
f.path("M458,204 H326", "ln-hl")
f.mono(391, 222, "po3:undo", "hlt", 13, 600, "middle")
f.path("M1020,126 C1020,60 180,60 180,126", "ln-dash")
f.mono(600, 60, "po3:returned", "", 13, 600, "middle")
f.text(600, 98, "a new posting, if the money comes back days later", "muted", 13, anchor="middle")
rows = [("1", "Before calling the bank", "po3:start checks that m9 has $18.83 and moves it out of m9:available."),
        ("2", "Call the bank with po3", "The result may be unknown. The $18.83 stays in transit and can't be spent."),
        ("3", "Once the result is known", "Post po3:done or po3:undo. The ledger lets only one of them close po3:start.")]
for i, (n, a, b) in enumerate(rows):
    y = 256 + i * 60
    f.rect(40, y, 1120, 48, "panel", 8)
    f.step(64, y + 24, n)
    f.text(86, y + 29, a, "", 14, 600)
    f.text(330, y + 29, b, "", 14)
f.save()

# ---------------------------------------------------------------- figure 10
f = Fig("10-reconciliation.svg", 1200, 590,
        "Operations, provider A's report lines and the bank deposit compared; unmatched items become cases")
f.rect(20, 20, 380, 404, "panel", 12)
f.rect(416, 20, 440, 404, "panel", 12)
f.rect(872, 20, 308, 404, "panel", 12)
f.text(40, 50, "FERNPAY'S OPERATIONS", "band")
f.text(436, 50, "PROVIDER A'S REPORT A-2291", "band")
f.text(892, 50, "BANK STATEMENT", "band")
for _x, _t in ((690, "gross"), (756, "fee"), (828, "net")):
    f.text(_x, 80, _t, "muted", 12, anchor="end")
left = [("capture-7", "succeeded", "30.00", "cell-ok"), ("capture-8", "pending", "50.00", "cell-hl"),
        (None, None, None, None), ("capture-9", "succeeded", "12.00", "cell-hl")]
right = [("capture-7", "30.00", "0.75", "29.25", "cell-ok"), ("capture-8", "50.00", "1.25", "48.75", "cell-ok"),
         ("A-9907", "20.00", "0.50", "19.50", "cell-hl"), None]
for i in range(4):
    y = 90 + i * 80
    k, st, amt, cls = left[i]
    if k:
        f.rect(36, y, 348, 56, cls, 6)
        f.mono(50, y + 34, k, "", 14, 600)
        f.text(168, y + 34, st, "muted", 13)
        f.mono(370, y + 34, amt, "", 14, 600, "end")
    else:
        f.text(210, y + 34, "no operation", "hlt", 14, 600, "middle")
    if right[i]:
        rk, g, fe, n, rc = right[i]
        f.rect(432, y, 408, 56, rc, 6)
        f.mono(446, y + 34, rk, "", 14, 600)
        f.mono(690, y + 34, g, "", 14, anchor="end")
        f.mono(756, y + 34, fe, "", 14, anchor="end")
        f.mono(828, y + 34, n, "", 14, 600, "end")
    else:
        f.text(636, y + 34, "not in this report or an earlier one", "hlt", 14, 600, "middle")
for y in (118, 198):
    f.path(f"M386,{y} H428", "ln-ok")
f.rect(888, 130, 276, 130, "cell-ok", 8)
f.text(1026, 162, "one deposit", "", 15, 600, "middle")
f.mono(1026, 194, "$97.50", "", 20, 700, "middle")
f.text(1026, 222, "29.25 + 48.75 + 19.50", "muted", 13, anchor="middle")
f.text(1026, 244, "= 97.50, so it matches", "okt", 13, 600, "middle")
f.path("M858,196 H884", "ln-ok")
lines(f, 892, 300, ["capture-7: matched", "capture-8: succeeded, finalize it", "A-9907: unknown, open a case",
                    "capture-9: late, open a case"], "", 13.5, 28)
f.rect(20, 438, 1160, 132, "panel", 12)
f.text(40, 468, "THE POSTING FOR THIS DEPOSIT", "band")
for i, (side, acct, amt) in enumerate((("D", "bank", "97.50"), ("D", "costs", "2.50"), ("C", "A-receivable", "80.00"),
                                       ("C", "unmatched money", "20.00"))):
    x = 40 + i * 284
    f.rect(x, 482, 268, 42, "cell-new" if side == "D" else ("cell-hl" if i == 3 else "cell"), 6)
    f.text(x + 12, 508, side, "newt" if side == "D" else "muted", 14, 700)
    f.text(x + 34, 508, acct, "", 14, 600)
    f.mono(x + 256, 508, amt, "", 14, 600, "end")
f.text(600, 552, "Debits 100.00 = credits 100.00. The unknown $20.00 stays in unmatched money until someone resolves its case.",
       "muted", 14, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 11
f = Fig("11-cross-shard.svg", 1200, 560,
        "Transfer t17 debits Alice on shard L3 and credits Bob on shard L6, using an in-transit account on each shard")
for x, t, rows_, key in ((20, "SHARD L3: ALICE", (("D", "wallet:alice", "30.00"), ("C", "transit L3 to L6", "30.00")),
                          "posting alice/t17:debit"),
                         (680, "SHARD L6: BOB", (("D", "transit L3 to L6", "30.00"), ("C", "wallet:bob", "30.00")),
                          "posting alice/t17:credit")):
    f.rect(x, 20, 500, 220, "panel", 12)
    f.text(x + 20, 50, t, "band")
    f.rect(x + 20, 64, 460, 156, "box-new")
    f.text(x + 36, 92, key, "", 14, 600)
    for i, (side, acct, amt) in enumerate(rows_):
        y = 106 + i * 48
        f.rect(x + 34, y, 432, 40, "cell-new" if side == "D" else "cell", 6)
        f.text(x + 48, y + 26, side, "newt" if side == "D" else "muted", 14, 700)
        f.text(x + 74, y + 26, acct, "", 14, 600)
        f.mono(x + 454, y + 26, amt, "", 14, 600, "end")
f.path("M522,108 H676", "ln-new")
f.text(600, 98, "credit t17", "newt", 13, 600, "middle")
f.text(600, 126, "sent until answered", "muted", 12, anchor="middle")
f.path("M678,186 H526", "ln-ok")
f.text(600, 176, "credited", "okt", 13, 600, "middle")
f.text(600, 204, "or rejected", "muted", 12, anchor="middle")

f.rect(20, 256, 1160, 284, "panel", 12)
f.text(40, 286, "THE TWO SHARDS' BOOKS", "band")
hdr = [("", 40), ("Alice", 400), ("transit on L3", 560), ("transit on L6", 720), ("Bob", 860), ("in flight", 1010)]
for t, x in hdr[1:]:
    f.text(x, 312, t, "muted", 13, anchor="end")
f.text(1160, 312, "customers hold", "muted", 13, anchor="end")
tab = [("before t17", "100.00", "0.00", "0.00", "0.00", "0.00", "100.00", "cell"),
       ("after the debit", "70.00", "30.00", "0.00", "0.00", "30.00", "70.00", "cell-new"),
       ("after the credit", "70.00", "30.00", "−30.00", "30.00", "0.00", "100.00", "cell-ok"),
       ("wrong: undone, then also credited", "100.00", "0.00", "−30.00", "30.00", "−30.00", "130.00",
        "cell-hl")]
for i, row in enumerate(tab):
    y = 322 + i * 46
    f.rect(34, y, 1132, 38, row[7], 6)
    f.text(46, y + 24, row[0], "", 13.5, 600)
    for v, (t, x) in zip(row[1:6], hdr[1:]):
        f.mono(x, y + 24, v, "", 13.5, anchor="end")
    f.mono(1156, y + 24, row[6], "", 13.5, 700, "end")
f.text(600, 528, "Each shard balances in all four rows. Only the in-flight total, −30.00, shows that the last row is wrong.",
       "hlt", 14, 600, "middle")
f.save()

# ---------------------------------------------------------------- figure 12
f = Fig("12-busy-accounts.svg", 1200, 540,
        "A locked row limits each busy account to 50 postings a second; accounts without a limit only insert entries")
f.rect(20, 20, 570, 250, "panel", 12)
f.rect(610, 20, 570, 250, "panel", 12)
f.text(40, 50, "LOCKING A-RECEIVABLE FOR EACH CAPTURE", "band")
f.text(630, 50, "ONLY ADDING ENTRIES", "band")
for i in range(5):
    f.rect(44 + i * 62, 92, 54, 40, "cell-hl", 5)
    f.text(71 + i * 62, 117, "wait", "", 13, anchor="middle")
f.path("M356,112 H400", "ln-hl")
f.rect(404, 80, 166, 64, "box-hl")
f.mono(487, 106, "A-receivable", "", 14, 600, "middle")
f.text(487, 128, "one locked row", "muted", 13, anchor="middle")
f.text(305, 178, "20 ms for each posting = 50 postings a second", "hlt", 15, 600, "middle")
f.text(305, 204, "Each shard has 145 captures a second at peak.", "muted", 14, anchor="middle")
f.text(305, 240, "Every merchant's payments would wait in this queue.", "", 14, anchor="middle")
for i in range(4):
    x = 634 + i * 132
    f.rect(x, 80, 122, 64, "cell-ok", 6)
    f.text(x + 61, 105, "capture", "", 13, 600, "middle")
    f.text(x + 61, 127, "adds entries", "muted", 13, anchor="middle")
f.text(895, 178, "No shared row, so captures don't wait for each other", "okt", 15, 600, "middle")
f.text(895, 204, "The balance is the last closed day plus today's entries.", "muted", 14, anchor="middle")
f.text(895, 240, "Use this for accounts that no request needs to check.", "", 14, anchor="middle")

f.rect(20, 286, 1160, 234, "panel", 12)
f.text(40, 316, "A BUSY ACCOUNT THAT DOES NEED A CHECK", "band")
f.rect(44, 334, 540, 164, "box")
f.text(314, 362, "Save many postings in one transaction", "", 15, 600, "middle")
for i in range(5):
    f.rect(70 + i * 52, 380, 44, 34, "cell-new", 5)
    f.text(92 + i * 52, 402, ("1", "2", "3", "…", "100")[i], "", 13, 600, "middle")
f.path("M334,397 H370", "ln-new")
f.rect(374, 376, 186, 42, "cell-ok", 6)
f.text(467, 402, "lock once, commit once", "", 13, 600, "middle")
f.text(314, 448, "100 postings every 20 ms = 5,000 a second", "okt", 14, 600, "middle")
f.text(314, 474, "Each request is checked in turn and gets its own result.", "muted", 13, anchor="middle")
f.rect(616, 334, 540, 164, "box")
f.text(886, 362, "Split the balance between several accounts", "", 15, 600, "middle")
for i in range(4):
    f.rect(650 + i * 122, 380, 106, 34, "cell-new", 5)
    f.mono(703 + i * 122, 402, "$250", "", 13, 600, "middle")
f.text(886, 448, "4 rows = 200 postings a second", "okt", 14, 600, "middle")
f.text(886, 474, "A $300 request fails until money moves, although the total is $1,000.", "hlt", 13, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 13
f = Fig("13-skipped-entry.svg", 1200, 470,
        "A job that remembers the last id misses a row that commits later with a lower id")
f.rect(20, 20, 1160, 250, "panel", 12)
f.text(40, 50, "REMEMBERING THE LAST ID", "band")
T0, TS = 250, 1.0
for y, a, b in ((70, "row 501", "$28.83"), (124, "row 502", "$48.25"), (178, "release job", "")):
    f.text(40, y + 25, a, "", 14, 600)
    if b:
        f.mono(220, y + 25, b, "", 14, anchor="end")
f.rect(260, 70, 560, 38, "bar-hl", 5)
f.text(540, 94, "gets id 501, and commits late", "", 13, 600, "middle")
f.rect(330, 124, 190, 38, "bar", 5)
f.text(425, 148, "gets 502, commits", "", 13, 600, "middle")
f.rect(560, 178, 220, 38, "cell-new", 5)
f.text(670, 202, "sees 502, saves last id = 502", "", 13, 600, "middle")
f.rect(880, 178, 270, 38, "cell-hl", 5)
f.text(1015, 202, "reads ids above 502, finds nothing", "", 13, 600, "middle")
f.path("M520,143 H600 V174", "ln-new")
f.path("M820,89 H1015 V174", "ln-dash")
f.text(1030, 130, "501 is never read", "hlt", 13, 600)
f.text(600, 250, "m9 never gets its $28.83. Ids are given out before commit, so they don't show the order of commits.",
       "hlt", 14, 600, "middle")

f.rect(20, 286, 1160, 164, "panel", 12)
f.text(40, 316, "MARKING EACH ROW", "band")
for x, t, rows_ in ((40, "first run", (("502", "$48.25", "released by rel-1", "cell-ok"),
                                       ("501", "$28.83", "not committed yet", "cell"))),
                    (620, "next run", (("502", "$48.25", "already released", "cell"),
                                       ("501", "$28.83", "released by rel-2", "cell-ok")))):
    f.text(x, 350, t, "", 14, 600)
    for i, (a, b, c, cls) in enumerate(rows_):
        y = 336 + i * 50
        f.rect(x + 90, y, 440, 40, cls, 6)
        f.mono(x + 106, y + 26, a, "", 14, 600)
        f.mono(x + 240, y + 26, b, "", 14, anchor="end")
        f.text(x + 516, y + 26, c, "", 14, anchor="end")
f.save()

# ---------------------------------------------------------------- figure 14
f = Fig("14-day-close.svg", 1200, 430,
        "Closing Monday waits for postings that hold the shared lock; postings that start later are dated Tuesday")
f.rect(20, 20, 1160, 350, "panel", 12)
f.path("M673,40 V346", "ln-dash", False)
f.path("M772,202 V346", "ln-dash", False)
rows_ = [(50, "posting 1", 220, 300, "bar", "shared lock, dated Monday"),
         (104, "posting 2", 330, 340, "bar", "shared lock, dated Monday"),
         (158, "close Monday", 430, 240, "bar-hl", "waits for 1 and 2"),
         (212, "posting 3", 500, 270, "bar-hl", "waits for the close"),
         (266, "posting 4", 560, 210, "bar-hl", "waits for the close")]
for y, t, x, w, cls, lab in rows_:
    f.text(44, y + 25, t, "", 14, 600)
    f.rect(x, y, w, 38, cls, 5)
    f.text(x + w / 2, y + 24, lab, "", 13, 600, "middle")
f.rect(676, 158, 92, 38, "cell-new", 5)
f.text(722, 182, "Tuesday", "", 13, 600, "middle")
f.text(782, 182, "exclusive lock: open Tuesday, then commit", "newt", 13, 600)
for y in (212, 266):
    f.rect(776, y, 290, 38, "cell-ok", 5)
    f.text(921, y + 24, "shared lock, dated Tuesday", "", 13, 600, "middle")
f.text(664, 340, "Monday's last posting has committed", "okt", 13, 600, "end")
f.text(782, 340, "Tuesday is open", "okt", 13, 600)
f.text(600, 400, "Once the close holds the exclusive lock, no more postings can be dated Monday, so its totals are final.",
       "muted", 14, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 15
f = Fig("15-two-currencies.svg", 1200, 344,
        "Alice sends 30.00 USD and Chloe gets 27.60 EUR; each currency balances through its own conversion account")
for x, t, rows_, tot in ((20, "US DOLLARS", (("D", "wallet:alice", "30.00"), ("C", "conversion:USD", "30.00")),
                          "debits 30.00 = credits 30.00"),
                         (680, "EUROS", (("D", "conversion:EUR", "27.60"), ("C", "wallet:chloe", "27.60")),
                          "debits 27.60 = credits 27.60")):
    f.rect(x, 20, 500, 232, "panel", 12)
    f.text(x + 20, 52, t, "band")
    for i, (side, acct, amt) in enumerate(rows_):
        y = 70 + i * 58
        f.rect(x + 20, y, 460, 48, "cell-new" if side == "D" else "cell", 6)
        f.text(x + 36, y + 30, side, "newt" if side == "D" else "muted", 15, 700)
        f.mono(x + 64, y + 30, acct, "", 14, 600)
        f.mono(x + 466, y + 30, amt, "", 15, 600, "end")
    f.text(x + 250, 222, tot, "okt", 15, 600, "middle")
f.rect(532, 84, 136, 110, "box-new")
f.text(600, 110, "quote q5", "", 15, 600, "middle")
f.mono(600, 134, "0.92", "newt", 16, 700, "middle")
f.text(600, 156, "EUR per USD,", "muted", 12.5, anchor="middle")
f.text(600, 174, "for 60 seconds", "muted", 12.5, anchor="middle")
f.text(600, 290, "All four entries are one posting, and it saves the quote's id.", "", 15, 600, "middle")
f.text(600, 318, "Fernpay now owes customers 30.00 fewer dollars and 27.60 more euros, so it buys euros to match.",
       "muted", 14, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 16
f = Fig("16-regions.svg", 1200, 540,
        "Five copies in three regions; a commit needs three copies, so every commit is stored in at least two regions")


def regions(y, title, states, note, ncls):
    f.rect(20, y, 1160, 236, "panel", 12)
    f.text(40, y + 30, title, "band")
    for x, name, copies in ((60, "east", 2), (440, "central", 2), (820, "west", 1)):
        st = states[name]
        f.rect(x, y + 46, 320, 124, "box-hl" if st[0] == "down" else "box")
        f.text(x + 16, y + 72, name, "", 15, 700)
        f.text(x + 304, y + 72, st[1], "hlt" if st[0] == "down" else "muted", 13, anchor="end")
        for i in range(copies):
            lab, cls = st[2][i]
            cx = x + 16 + i * 148
            f.rect(cx, y + 90, 140, 60, cls, 6)
            f.text(cx + 70, y + 125, lab, "", 13.5, 600, "middle")
    f.text(600, y + 206, note, ncls, 15, 600, "middle")


regions(20, "NORMAL", {"east": ("up", "12 ms to central", [("leader", "cell-ok"), ("copy", "cell-ok")]),
                       "central": ("up", "12 ms to east", [("first reply", "cell-ok"), ("copy", "cell")]),
                       "west": ("up", "30 ms to both", [("copy", "cell")])},
        "Three copies in two regions: about 15 ms to commit", "okt")
regions(272, "AFTER EAST FAILS", {"east": ("down", "only 2 copies, so it can't commit",
                                           [("old leader", "cell-hl"), ("copy", "cell-hl")]),
                                  "central": ("up", "30 ms to west", [("new leader", "cell-ok"), ("copy", "cell-ok")]),
                                  "west": ("up", "30 ms to central", [("reply", "cell-ok")])},
        "Central and west have every confirmed commit: about 35 ms to commit", "okt")
f.text(600, 530, "A round trip to the nearest region that's needed decides the commit time.", "muted", 14, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 17
f = Fig("17-ledger-engine.svg", 1200, 470,
        "A ledger partition puts requests in a replicated log and applies them one at a time to balances in memory")
f.rect(20, 20, 1160, 296, "panel", 12)
f.text(40, 50, "ONE PARTITION", "band")
f.node(40, 120, 160, 90, "requests", "each has its own id")
f.node(246, 120, 160, 90, "leader", "puts them in batches", "box-new")
f.rect(470, 84, 240, 162, "box-ink")
f.text(590, 110, "replicated log", "", 15, 600, "middle")
for i, t in enumerate(("batch 8801", "batch 8802", "batch 8803")):
    f.rect(486, 122 + i * 38, 208, 32, "cell-new" if i == 2 else "cell", 5)
    f.mono(590, 143 + i * 38, t, "", 13, 600 if i == 2 else None, "middle")
f.rect(810, 84, 170, 162, "box-new")
f.text(895, 112, "state machine", "", 15, 600, "middle")
lines(f, 895, 138, ["one thread", "checks each id,", "then each balance,", "then updates them"], "muted", 13, 22, "middle")
f.node(1030, 120, 130, 90, "results", "one per id", "box-ok")
f.path("M202,165 H242", "ln-new")
f.path("M408,165 H466", "ln-new")
f.text(436, 155, "append", "newt", 12, 600, "middle")
f.path("M712,165 H806", "ln-ok")
f.text(758, 138, "stored on", "okt", 12, 600, "middle")
f.text(758, 154, "3 of 5", "okt", 12, 600, "middle")
f.path("M982,165 H1026", "ln-ok")
f.path("M895,248 V272", "ln-grey")
f.text(895, 292, "snapshots, so a new copy replays only recent batches", "muted", 13, anchor="middle")
f.text(60, 292, "Every copy applies the same batches in the same order.", "", 14, 600)
f.rect(20, 332, 1160, 118, "panel", 12)
f.text(40, 362, "WHAT CHANGES", "band")
lines(f, 40, 390, ["No row locks: one thread handles every account in the partition, including the busiest.",
                   "Transfers between partitions still need two postings and an in-transit account.",
                   "The ids already used take more space than the balances, so most of them must be on disk."], "", 14, 22)
f.save()
