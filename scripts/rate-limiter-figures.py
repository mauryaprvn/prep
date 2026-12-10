"""Generate the SVGs for the Distributed Rate Limiter study note."""

from html import escape
from pathlib import Path


ROOT = (
    Path(__file__).resolve().parents[1]
    / "markdown/system-design/10-problems/assets/01-distributed-rate-limiter"
)
INK = "#272b28"
SECONDARY = "#535b55"
LINE = "#667168"
DIVIDER = "#d8dcd6"
OLIVE = "#66765c"
CLAY = "#775645"
SLATE = "#596d7d"
WARM = "#f7f1ee"
COOL = "#eef1f2"
PALE = "#eff3eb"
WHITE = "#ffffff"


class Figure:
    def __init__(self, name, width, height, title, description):
        self.name = name
        self.width = width
        self.height = height
        self.title = title
        self.description = description
        self.elements = []

    def text(self, x, y, value, *, size=17, anchor="start", color=INK, bold=False, mono=False):
        weight = 650 if bold else 400
        font = ' class="mono"' if mono else ""
        self.elements.append(
            f'<text x="{x}" y="{y}" text-anchor="{anchor}" fill="{color}" '
            f'font-size="{size}" font-weight="{weight}"{font}>{escape(value)}</text>'
        )

    def mid(self, x, y, value, **style):
        self.text(x, y, value, anchor="middle", **style)

    def path(self, points, *, color=LINE, width=1.6, arrow=False, dashed=False):
        coordinates = " ".join(f"{x},{y}" for x, y in points)
        marker_ids = {LINE: "grey", OLIVE: "olive", CLAY: "clay", SLATE: "slate"}
        marker = f' marker-end="url(#{marker_ids[color]})"' if arrow else ""
        dash = ' stroke-dasharray="5 5"' if dashed else ""
        self.elements.append(
            f'<polyline points="{coordinates}" fill="none" stroke="{color}" '
            f'stroke-width="{width}"{marker}{dash}/>'
        )

    def line(self, x1, y1, x2, y2, **style):
        self.path([(x1, y1), (x2, y2)], **style)

    def rect(self, x, y, width, height, *, fill=WHITE, stroke=DIVIDER, radius=5):
        self.elements.append(
            f'<rect x="{x}" y="{y}" width="{width}" height="{height}" '
            f'rx="{radius}" fill="{fill}" stroke="{stroke}"/>'
        )

    def circle(self, x, y, radius, fill):
        self.elements.append(f'<circle cx="{x}" cy="{y}" r="{radius}" fill="{fill}"/>')

    def step(self, x, y, number):
        self.circle(x, y, 12, INK)
        self.mid(x, y + 5, str(number), size=14, color=WHITE, bold=True)

    def node(self, x, y, width, label, *, fill=WHITE, stroke=DIVIDER):
        self.rect(x, y, width, 38, fill=fill, stroke=stroke)
        self.mid(x + width / 2, y + 25, label, size=16, bold=True)

    def save(self):
        markers = []
        for name, color in (("grey", LINE), ("olive", OLIVE), ("clay", CLAY), ("slate", SLATE)):
            markers.append(
                f'<marker id="{name}" viewBox="0 0 8 8" refX="7" refY="4" '
                'markerWidth="7" markerHeight="7" orient="auto">'
                f'<path d="M0 0L8 4L0 8Z" fill="{color}"/></marker>'
            )
        body = "\n".join(self.elements)
        (ROOT / self.name).write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.width} {self.height}" '
            'role="img" aria-labelledby="title desc">\n'
            f'<title id="title">{escape(self.title)}</title>\n'
            f'<desc id="desc">{escape(self.description)}</desc>\n'
            '<style>text{font-family:ui-sans-serif,system-ui,-apple-system,BlinkMacSystemFont,'
            '"Segoe UI",sans-serif}.mono{font-family:ui-monospace,SFMono-Regular,Menlo,'
            'Monaco,Consolas,monospace}</style>\n'
            f'<defs>{"".join(markers)}</defs>\n'
            f'<rect width="{self.width}" height="{self.height}" fill="{WHITE}"/>\n'
            f'{body}\n</svg>\n',
            encoding="utf-8",
        )


def listing_updates():
    figure = Figure(
        "01-listing-updates.svg", 840, 180,
        "Fifty simultaneous listing updates",
        "Five gateways each receive ten updates from Meera. Ten reach the catalogue and forty receive 429.",
    )
    figure.text(22, 36, "Meera’s listing updates", bold=True)
    figure.text(22, 62, "50 at the same instant", size=15, color=SECONDARY)
    figure.path([(198, 51), (232, 51), (232, 93), (251, 93)], arrow=True)
    figure.text(270, 36, "Five Mumbai gateways", bold=True)
    for index in range(5):
        x = 266 + index * 49
        figure.rect(x, 70, 43, 44, fill=COOL)
        figure.mid(x + 21.5, 98, "10", mono=True)
    figure.path([(510, 93), (556, 93), (556, 65), (596, 65)], color=OLIVE, arrow=True)
    figure.path([(556, 93), (556, 128), (596, 128)], color=CLAY, arrow=True)
    figure.rect(604, 46, 211, 38, fill=PALE, stroke=OLIVE)
    figure.text(621, 71, "10 reach the catalogue", bold=True)
    figure.rect(604, 109, 211, 38, fill=WARM, stroke=CLAY)
    figure.text(621, 134, "40 receive 429", bold=True)
    figure.save()


def regional_baseline():
    figure = Figure(
        "02-regional-baseline.svg", 850, 240,
        "One listing admission",
        "The gateway authenticates Meera and calls the shared Mumbai balance service before forwarding.",
    )
    figure.node(20, 44, 133, "Meera")
    figure.node(320, 44, 185, "Mumbai gateway", fill=COOL)
    figure.node(677, 44, 153, "Catalogue service")
    figure.line(155, 63, 314, 63, arrow=True)
    figure.mid(235, 49, "Update L-301", size=15)
    figure.line(507, 63, 670, 63, arrow=True, color=OLIVE, width=2.5)
    figure.mid(588, 48, "ALLOW → forward", size=15)
    figure.step(589, 84, 2)
    figure.node(290, 165, 246, "Shared Mumbai balance")
    figure.line(371, 83, 371, 158, arrow=True, color=SLATE)
    figure.line(455, 164, 455, 88, arrow=True, dashed=True)
    figure.step(371, 120, 1)
    figure.text(348, 113, "Check and consume 1", anchor="end", size=15)
    figure.text(348, 138, "seller42", anchor="end", size=14, mono=True)
    figure.text(476, 127, "ALLOW or DENY", size=15)
    figure.text(476, 149, "DENY → 429 to Meera", color=CLAY, size=15)
    figure.save()


def bursts_across_boundary():
    figure = Figure(
        "03-bursts-across-boundary.svg", 870, 290,
        "Two bursts across a minute boundary",
        "The fixed window admits 10 at each timestamp. The exact sliding window and token bucket admit 10 and then zero.",
    )
    figure.rect(472, 16, 370, 252, fill=COOL, stroke=COOL, radius=0)
    figure.line(472, 16, 472, 268, color=SLATE, dashed=True)
    figure.text(482, 38, "New clock minute", size=15, color=SLATE, bold=True)
    figure.mid(385, 65, "12:00:59", mono=True, bold=True)
    figure.mid(554, 65, "12:01:00", mono=True, bold=True)
    figure.mid(385, 90, "10 attempts", size=15)
    figure.mid(554, 90, "10 attempts", size=15)
    figure.text(635, 90, "Next admission", size=15, color=SECONDARY, bold=True)
    rows = [
        ("Fixed window", "10 pass", "12:02:00"),
        ("Exact sliding window", "0 pass", "12:01:59"),
        ("Token bucket", "0 pass", "12:01:01"),
    ]
    for index, (label, second, next_admission) in enumerate(rows, 1):
        y = 130 + (index - 1) * 52
        figure.line(23, y + 24, 842, y + 24, color=DIVIDER, width=1)
        figure.step(37, y - 5, index)
        figure.text(61, y, label, bold=True)
        figure.mid(385, y, "10 pass", mono=True, color=OLIVE, bold=True)
        figure.mid(554, y, second, mono=True, color=OLIVE if index == 1 else CLAY, bold=True)
        figure.text(636, y, next_admission, mono=True)
    figure.text(60, 271, "Assumes no more attempts after the second burst.", size=14, color=SECONDARY)
    figure.save()


def refill_and_expiry():
    figure = Figure(
        "04-refill-and-expiry.svg", 860, 270,
        "Listing balance during an idle interval",
        "After five seconds the bucket has earned 2.5 units. Premature expiry creates a full bucket on lookup. At twenty seconds normal refill reaches ten.",
    )
    figure.text(32, 28, "Available listing units", size=16, bold=True)
    left, right, top, bottom = 89, 786, 67, 216
    five, twenty = 247, 721
    figure.line(left, bottom, right, bottom, arrow=True)
    figure.line(left, bottom, left, top - 16, arrow=True)
    for y, label in ((top, "10"), (179, "2.5"), (bottom, "0")):
        figure.text(left - 13, y + 5, label, anchor="end", mono=True, size=14)
        if y != bottom:
            figure.line(left + 1, y, right, y, color=DIVIDER, width=1)
    figure.path([(left, bottom), (twenty, top), (right - 16, top)], color=OLIVE, width=2.8)
    figure.path([(five, 179), (five, top), (twenty, top)], color=CLAY, dashed=True, width=2.2)
    for x, label in ((left, "0 s"), (five, "5 s"), (twenty, "20 s")):
        figure.line(x, bottom - 4, x, bottom + 5, color=INK)
        figure.mid(x, bottom + 23, label, mono=True, size=14)
    figure.text(265, 58, "Balance if the key expires after 5 s", color=CLAY, size=15)
    figure.text(300, 200, "Normal refill", color=OLIVE, size=15)
    figure.step(five, 149, 1)
    figure.step(twenty, top, 2)
    figure.text(right - 6, 254, "Idle time", anchor="end", color=SECONDARY, size=14)
    figure.save()


def last_unit_race():
    figure = Figure(
        "05-last-unit-race.svg", 870, 420,
        "Two listing updates compete for the same unit",
        "With separate reads both requests see one before any write. With an atomic update, B reads the zero that A saved.",
    )
    figure.text(23, 29, "At 12:01:01 · one unit available", mono=True, size=15, color=SECONDARY)
    figure.line(435, 47, 435, 403, color=DIVIDER, width=1)
    panels = (
        (23, 1, "Separate reads and writes", CLAY, "2 forwarded"),
        (461, 2, "Atomic check and debit", OLIVE, "1 forwarded"),
    )
    for left, number, title, accent, outcome in panels:
        a, balance, b = left + 51, left + 193, left + 336
        figure.step(left + 15, 65, number)
        figure.text(left + 35, 71, title, bold=True, size=19)
        for x, actor in ((a, "A"), (balance, "Balance"), (b, "B")):
            figure.mid(x, 111, actor, bold=True, size=15)
            figure.line(x, 119, x, 346, color=DIVIDER, dashed=True)
        if number == 1:
            messages = [
                (a, balance, 142, "Read → 1", LINE),
                (b, balance, 181, "Read → 1", LINE),
                (a, balance, 247, "Write 0", CLAY),
                (b, balance, 286, "Write 0", CLAY),
            ]
            figure.line(a - 9, 213, b + 9, 213, color=DIVIDER, width=1)
            figure.mid(balance, 207, "Both have read 1", color=CLAY, size=14)
        else:
            messages = [
                (a, balance, 142, "Check and debit", LINE),
                (balance, a, 195, "ALLOW", OLIVE),
                (b, balance, 247, "Check and debit", LINE),
                (balance, b, 304, "DENY", CLAY),
            ]
            figure.rect(balance - 43, 151, 86, 29, fill=PALE, stroke=OLIVE)
            figure.mid(balance, 171, "1 → 0", mono=True, color=OLIVE, bold=True, size=15)
            figure.rect(balance - 43, 257, 86, 29, fill=WARM, stroke=CLAY)
            figure.mid(balance, 277, "0 → 0", mono=True, color=CLAY, bold=True, size=15)
        for sender, recipient, y, label, color in messages:
            direction = 1 if sender < recipient else -1
            figure.line(sender + direction * 3, y, recipient - direction * 4, y,
                        color=color, arrow=True, dashed=sender == balance)
            figure.mid((sender + recipient) / 2, y - 7, label, size=14, color=color)
        figure.rect(left + 22, 354, 341, 38, fill=PALE if number == 2 else WARM, stroke=accent)
        figure.mid(balance, 378, f"{outcome} · balance 0", mono=True, bold=True, size=16)
    figure.save()


def failover():
    figure = Figure(
        "06-failover.svg", 850, 335,
        "Acknowledged debit missing after failover",
        "A spends on the primary. The promoted replica has the old refill timestamp, which makes one token available again for B.",
    )
    actors = [(115, "Gateway A"), (333, "Old primary"), (572, "Replica → primary"), (755, "Gateway B")]
    for x, label in actors:
        figure.mid(x, 34, label, bold=True)
        end_y = 176 if x == 333 else 297
        figure.line(x, 47, x, end_y, color=DIVIDER, dashed=True)
    figure.step(39, 91, 1)
    figure.line(117, 89, 329, 89, arrow=True)
    figure.mid(219, 79, "Check and consume", size=15)
    figure.text(347, 79, "1 → 0", color=OLIVE, mono=True)
    figure.line(330, 114, 119, 114, arrow=True, color=OLIVE, dashed=True)
    figure.mid(219, 138, "ALLOW", color=OLIVE, mono=True, size=15)
    figure.line(336, 147, 512, 147, color=CLAY, dashed=True)
    figure.mid(520, 153, "×", color=CLAY, bold=True)
    figure.text(347, 169, "Debit fails to reach replica", color=CLAY, size=15)
    figure.mid(333, 194, "×  crash", color=CLAY, bold=True)
    figure.step(39, 227, 2)
    figure.line(47, 204, 808, 204, color=DIVIDER, width=1)
    figure.text(559, 226, "Promoted with old refill time", anchor="end", bold=True, color=CLAY, size=15)
    figure.line(752, 248, 575, 248, arrow=True)
    figure.mid(664, 241, "Check and consume", size=15)
    figure.text(557, 255, "1 → 0", anchor="end", color=OLIVE, mono=True)
    figure.line(575, 275, 751, 275, arrow=True, color=OLIVE, dashed=True)
    figure.mid(663, 297, "ALLOW", color=OLIVE, mono=True, size=15)
    figure.save()


def search_charges():
    figure = Figure(
        "07-search-charges.svg", 870, 272,
        "Balance changes for one catalogue search",
        "The region and merchant charge ten work points. A denied seller check leaves both debits in place.",
    )
    figure.text(24, 29, "One search by seller42", bold=True)
    for x, label in ((392, "Before"), (482, "Cost"), (570, "After")):
        figure.mid(x, 59, label, size=15, color=SECONDARY, bold=True)
    rows = [
        ("Region", "rl:mum:search:region", "100", "10", "90", "ALLOW"),
        ("Merchant", "rl:mum:search-merchant:aravali", "20", "10", "10", "ALLOW"),
        ("Seller", "rl:mum:search-seller:seller42", "0", "1", "0", "DENY"),
    ]
    for index, (scope, key, before, cost, after, result) in enumerate(rows):
        y = 90 + 48 * index
        color = CLAY if result == "DENY" else OLIVE
        figure.line(24, y + 33, 728, y + 33, color=DIVIDER, width=1)
        figure.text(26, y, scope, bold=True, size=16)
        figure.text(26, y + 19, key, mono=True, size=13, color=SECONDARY)
        figure.mid(392, y + 8, before, mono=True)
        figure.mid(482, y + 8, cost, mono=True)
        figure.mid(570, y + 8, after, mono=True, color=color, bold=True)
        figure.mid(688, y + 8, result, mono=True, color=color, bold=True)
    figure.step(754, 122, 1)
    figure.line(772, 94, 772, 150, color=OLIVE, width=2)
    figure.step(754, 192, 2)
    figure.path([(772, 192), (804, 192), (804, 236), (770, 236)], color=CLAY, arrow=True)
    figure.text(758, 242, "429 returned", anchor="end", bold=True, color=CLAY)
    figure.save()


def hot_key():
    figure = Figure(
        "08-hot-key.svg", 870, 314,
        "Aravali checks per primary",
        "A single primary receives 60,000 checks per second. An even split across three shares receives 20,000 each. A skewed split receives 40,000, 10,000, and 10,000.",
    )
    origin = 272
    scale = 8
    figure.text(22, 30, "Aravali search checks per second", bold=True)
    for tick in (0, 10, 20, 30, 40, 50, 60):
        x = origin + tick * scale
        figure.mid(x, 59, f"{tick}k", size=14, mono=True)
        figure.line(x, 70, x, 290, color=CLAY if tick == 30 else DIVIDER, dashed=tick == 30, width=1)
    figure.rect(origin + 30 * scale + 5, 68, 96, 20, fill=WHITE, stroke=WHITE, radius=0)
    figure.text(origin + 30 * scale + 7, 83, "planning limit", size=14, color=CLAY)
    groups = [
        (108, "One owner", [60]),
        (164, "Three shares · even", [20, 20, 20]),
        (235, "Three shares · skewed", [40, 10, 10]),
    ]
    figure.step(32, 106, 1)
    figure.step(32, 161, 2)
    figure.step(32, 232, 3)
    for y, title, numbers in groups:
        figure.text(52, y + 3, title, size=16, bold=True)
        for index, number in enumerate(numbers):
            row = y + 21 * index
            figure.text(origin - 11, row + 5, f"P{index + 1}", anchor="end", size=13, mono=True)
            figure.rect(origin, row - 8, min(number, 30) * scale, 14, fill=OLIVE, stroke=OLIVE, radius=0)
            if number > 30:
                figure.rect(origin + 30 * scale, row - 8, (number - 30) * scale, 14,
                            fill=CLAY, stroke=CLAY, radius=0)
            figure.text(origin + number * scale + 10, row + 5, f"{number}k", mono=True, size=14)
    figure.save()


def grants():
    figure = Figure(
        "09-grants.svg", 880, 266,
        "Aravali’s rights for the 14:00 IST hour",
        "The fourth thousand Mumbai rights become free only after Mumbai durably closes at three thousand spends.",
    )
    figure.text(22, 30, "Aravali · 14:00–15:00 IST", bold=True)
    start = 270
    scale = 56
    for amount in (0, 3, 4, 8, 10):
        x = start + amount * scale
        figure.line(x, 58, x, 239, color=DIVIDER, width=1)
        figure.mid(x, 54, f"{amount}k", size=14, mono=True)
    rows = [
        ("Grants issued", [(4, "Mumbai 4k", COOL), (4, "Hyderabad 4k", PALE), (2, "Free 2k", WHITE)]),
        ("Mumbai disconnected", [(3, "Reported 3k", COOL), (1, "1k held", WARM),
                                  (4, "Hyderabad 4k", PALE), (2, "Free 2k", WHITE)]),
        ("Mumbai durably closed", [(3, "Final spend 3k", COOL), (1, "1k free", WHITE),
                                    (4, "Hyderabad 4k", PALE), (2, "Free 2k", WHITE)]),
    ]
    for index, (heading, segments) in enumerate(rows, 1):
        y = 65 + (index - 1) * 60
        figure.step(36, y + 20, index)
        figure.text(59, y + 26, heading, bold=True, size=16)
        offset = start
        for size, label, color in segments:
            width = size * scale
            figure.rect(offset, y, width, 40, fill=color, stroke=CLAY if color == WARM else LINE, radius=0)
            figure.mid(offset + width / 2, y + 26, label, size=14, color=CLAY if color == WARM else INK)
            offset += width
    figure.text(start, 255, "After close, total free = 3k.", color=SECONDARY, size=14)
    figure.save()


def export_retry():
    figure = Figure(
        "10-export-retry.svg", 890, 357,
        "A settlement export retry crosses the hour boundary",
        "A Mumbai approval commits J-901. At 15:05 IST the Hyderabad gateway routes the original key to Mumbai and returns J-901 without spending a new right.",
    )
    for x, label in ((233, "Mumbai gateway"), (493, "Mumbai admission store"), (786, "Hyderabad gateway")):
        figure.mid(x, 30, label, bold=True, size=16)
        figure.line(x, 44, x, 330, color=DIVIDER, dashed=True)
    figure.step(34, 89, 1)
    figure.text(57, 95, "14:59 IST", size=15, mono=True)
    figure.line(235, 90, 489, 90, arrow=True, color=SLATE)
    figure.mid(361, 78, "mum:E42", mono=True, size=15)
    figure.rect(512, 94, 209, 57, fill=PALE, stroke=OLIVE)
    figure.text(524, 115, "Commit J-901", mono=True, bold=True, size=15)
    figure.text(524, 139, "−1 right from 14:00 hour", size=14)
    figure.line(489, 130, 289, 130, dashed=True, color=CLAY)
    figure.text(279, 136, "×", anchor="middle", color=CLAY, bold=True, size=19)
    figure.mid(373, 153, "202 response lost", size=14, color=CLAY)
    figure.line(22, 177, 866, 177, color=SLATE, width=1, dashed=True)
    figure.text(56, 169, "15:00 IST", color=SLATE, mono=True, size=14)
    figure.step(34, 228, 2)
    figure.text(57, 233, "15:05 IST", size=15, mono=True)
    figure.line(783, 226, 497, 226, arrow=True, color=SLATE)
    figure.mid(641, 213, "Retry mum:E42", mono=True, size=15)
    figure.rect(280, 229, 194, 57, fill=COOL, stroke=SLATE)
    figure.text(292, 251, "Read recorded J-901", mono=True, bold=True, size=14)
    figure.text(292, 274, "0 rights from 15:00 hour", size=14)
    figure.line(496, 296, 782, 296, arrow=True, color=OLIVE, dashed=True)
    figure.mid(642, 319, "202 Accepted · J-901", color=OLIVE, mono=True, size=15)
    figure.save()


def architecture():
    figure = Figure(
        "11-architecture.svg", 980, 540,
        "Regional catalogue admission and durable export approval",
        "Regional requests stay on their local path. Both regions handle local exports, while an export owned by Mumbai routes there from Hyderabad. Policy snapshots reach gateways and regional limiters asynchronously, and the three-region quorum allocator sends grants separately from local approvals.",
    )
    figure.node(355, 16, 270, "Policy store & snapshots", fill=COOL, stroke=SLATE)
    figure.rect(355, 16, 4, 38, fill=SLATE, stroke=SLATE, radius=0)
    for rx, region in ((20, "Mumbai"), (542, "Hyderabad")):
        figure.rect(rx, 94, 418, 332, stroke=DIVIDER)
        figure.text(rx + 16, 121, region, bold=True, size=18)
        figure.node(rx + 140, 136, 178, "Gateway")
        figure.node(rx + 18, 232, 168, "Regional limiter")
        figure.node(rx + 224, 232, 176, "Catalogue service")
        figure.node(rx + 18, 354, 168, "Redis primaries", fill=WHITE, stroke=LINE)
        figure.rect(rx + 18, 354, 4, 38, fill=OLIVE, stroke=OLIVE, radius=0)
        figure.node(rx + 224, 354, 176, "Export admission DB", fill=WHITE, stroke=LINE)
        figure.rect(rx + 224, 354, 4, 38, fill=SLATE, stroke=SLATE, radius=0)
        # Regional catalogue path: Gateway -> Regional limiter -> Redis primaries
        figure.path([(rx + 178, 174), (rx + 178, 200), (rx + 102, 200), (rx + 102, 226)],
                    color=OLIVE, arrow=True, width=2)
        figure.path([(rx + 266, 174), (rx + 266, 200), (rx + 312, 200), (rx + 312, 226)],
                    color=OLIVE, arrow=True, width=2)
        figure.mid(rx + 312, 193, "ALLOW", size=13, color=OLIVE, mono=True)
        figure.line(rx + 102, 270, rx + 102, 348, arrow=True, color=OLIVE, width=2)
        figure.text(rx + 112, 308, "Check", size=13, color=OLIVE)
        figure.text(rx + 112, 325, "balances", size=13, color=OLIVE)
        # Local export path: Gateway -> Export admission DB through the center column gap
        figure.path([(rx + 206, 174), (rx + 206, 332), (rx + 276, 332), (rx + 276, 348)],
                    color=SLATE, arrow=True, width=1.8)
        figure.text(rx + 284, 328, "Local exports", size=13, color=SLATE)
        # Policy snapshots -> both Gateway and Regional limiter
        figure.line(rx + 126, 72, rx + 126, 226, color=SLATE, dashed=True, arrow=True)
        figure.line(rx + 229, 72, rx + 229, 130, color=SLATE, dashed=True, arrow=True)
    # Horizontal policy distribution bus
    figure.path([(445, 54), (445, 72), (146, 72)], color=SLATE, dashed=True)
    figure.path([(535, 54), (535, 72), (771, 72)], color=SLATE, dashed=True)
    figure.step(490, 72, 3)
    figure.step(102, 200, 1)
    # Cross-region export retry from Hyderabad Gateway -> Mumbai Export admission DB
    figure.path([(542 + 156, 174), (542 + 156, 186), (490, 186), (490, 373), (426, 373)],
                color=SLATE, arrow=True, width=2)
    figure.step(490, 256, 2)
    figure.rect(453, 276, 74, 22, fill=WHITE, stroke=WHITE, radius=0)
    figure.mid(490, 292, "mum:E42", mono=True, color=SLATE, size=14, bold=True)
    # Global grant allocator (3-region quorum + witness)
    figure.rect(340, 468, 300, 50, fill=COOL, stroke=SLATE)
    figure.rect(340, 468, 4, 50, fill=SLATE, stroke=SLATE, radius=0)
    figure.mid(492, 489, "Global grant allocator", size=16, bold=True)
    figure.mid(492, 509, "3-region quorum (Mumbai · Hyd · witness)", size=12.5, color=SECONDARY)
    figure.path([(430, 468), (430, 446), (332, 446), (332, 398)], color=SLATE, arrow=True, dashed=True)
    figure.path([(550, 468), (550, 446), (854, 446), (854, 398)], color=SLATE, arrow=True, dashed=True)
    figure.text(862, 464, "Grants", size=14, color=SLATE)
    figure.save()


def policy_activation():
    figure = Figure(
        "12-policy-activation.svg", 920, 466,
        "A tighter limit takes effect on the balance owner",
        "After revision 43 is published and staged on both the gateway and balance owner, the owner activates it at 12:10:00 and clamps Meera's balance. A check carrying 42 is rejected before it can spend.",
    )
    for x, actor in ((166, "Policy store"), (356, "Current gateway"),
                     (578, "Balance owner"), (796, "Stale gateway")):
        figure.mid(x, 32, actor, bold=True, size=16)
        figure.line(x, 45, x, 448, color=DIVIDER, dashed=True)
    figure.step(34, 81, 1)
    figure.rect(113, 66, 106, 28, fill=COOL, stroke=SLATE)
    figure.mid(166, 85, "Publish 43", mono=True, size=14)
    figure.line(169, 124, 352, 124, arrow=True, color=SLATE, dashed=True)
    figure.mid(260, 114, "Notify & fetch 43", color=SLATE, size=14)
    figure.text(592, 124, "Still accepts 42", color=SECONDARY, size=14)
    figure.line(169, 156, 574, 156, arrow=True, color=SLATE, dashed=True)
    figure.mid(466, 146, "Stage 43 + cutover", color=SLATE, size=14)
    figure.step(34, 202, 2)
    figure.text(55, 208, "12:10:00", mono=True, size=14)
    figure.line(151, 178, 868, 178, color=DIVIDER, width=1)
    figure.rect(490, 190, 176, 30, fill=COOL, stroke=SLATE)
    figure.mid(578, 211, "Activate 43", mono=True, bold=True, size=14)
    figure.line(359, 246, 573, 246, arrow=True, color=OLIVE, width=2)
    figure.mid(466, 236, "Check 43", color=OLIVE, mono=True, size=14)
    figure.rect(462, 256, 232, 32, fill=PALE, stroke=OLIVE)
    figure.mid(578, 277, "6 available → clamp 4 → 3", mono=True, size=14, bold=True)
    figure.step(34, 318, 3)
    figure.text(55, 324, "12:10:01", mono=True, size=14)
    figure.line(793, 318, 582, 318, arrow=True, color=CLAY)
    figure.mid(688, 309, "Check 42", color=CLAY, mono=True, size=14)
    figure.line(582, 348, 792, 348, arrow=True, color=CLAY, dashed=True)
    figure.mid(688, 370, "POLICY_MISMATCH", color=CLAY, mono=True, size=14)
    figure.text(55, 406, "12:10:06", mono=True, size=14)
    figure.line(359, 401, 573, 401, arrow=True, color=OLIVE, width=2)
    figure.mid(466, 391, "Check 43", color=OLIVE, mono=True, size=14)
    figure.rect(462, 411, 232, 31, fill=PALE, stroke=OLIVE)
    figure.mid(578, 431, "3 + 1 refill − 1 debit = 3", color=OLIVE, mono=True, size=13, bold=True)
    figure.save()


def record_table(figure, x, y, name, columns, rows, *, highlighted=()):
    """Draw one storage layout with its fields across the top."""
    width = sum(column[1] for column in columns)
    header = y + 29
    header_height = 39 if any(column[2] for column in columns) else 29
    row_height = 29
    bottom = header + header_height + len(rows) * row_height
    if name:
        figure.text(x, y + 19, name, mono=True, size=16, bold=True)
    figure.rect(x, header, width, bottom - header, stroke=DIVIDER, radius=0)
    offset = x
    for index, (label, column_width, role) in enumerate(columns):
        figure.rect(offset, header, column_width, header_height,
                    fill=COOL if role else "#f7f8f7", stroke=DIVIDER, radius=0)
        figure.text(offset + 9, header + 18, label, mono=True, size=13, bold=True)
        if role:
            figure.text(offset + 9, header + 33, role, size=11, color=SLATE, bold=True)
        for row_index, row in enumerate(rows):
            row_top = header + header_height + row_index * row_height
            active = (row_index, index) in highlighted
            fill = PALE if active else WHITE
            figure.rect(offset, row_top, column_width, row_height, fill=fill,
                        stroke=DIVIDER, radius=0)
            figure.text(offset + 9, row_top + 20, row[index], mono=True, size=14,
                        color=OLIVE if active else INK, bold=active)
        offset += column_width


def redis_bucket_key():
    figure = Figure(
        "13-redis-bucket-key.svg", 900, 310,
        "Redis bucket layout for seller42",
        "The key is made of namespace rl, region mum, listing rule, and seller42. The payload holds balance and refill timestamp. Expiry is key metadata. The record has zero saved units both before and after the debit, with different refill timestamps.",
    )
    figure.text(26, 30, "Redis key layout", bold=True)
    offset = 26
    for label, part, width in (
        ("Namespace", "rl", 125), ("Region", "mum", 132),
        ("Rule ID", "listing-update", 306), ("Verified subject", "seller42", 284),
    ):
        figure.text(offset + 11, 59, label, size=14, color=SECONDARY)
        figure.rect(offset, 68, width, 35, fill=COOL, radius=0)
        figure.text(offset + 11, 92, part, mono=True, bold=True)
        offset += width
        if part != "seller42":
            figure.text(offset - 17, 92, ":", mono=True, color=SLATE)
    figure.text(26, 137, "Same key before and after A spends one unit", size=16, bold=True)
    figure.text(231, 168, "Stored payload", size=14, color=SLATE, bold=True)
    figure.text(703, 168, "Key metadata", size=14, color=SLATE, bold=True)
    figure.line(231, 174, 683, 174, color=SLATE, width=1)
    figure.line(703, 174, 873, 174, color=SLATE, width=1)
    record_table(figure, 26, 153, "", [
        ("Snapshot", 205, ""), ("balance_units", 220, ""),
        ("last_refill_ms", 242, ""), ("Expires at", 180, ""),
    ], [
        ("Before A", "0", "12:00:59", "12:01:19"),
        ("After A", "0", "12:01:01", "12:01:21"),
    ], highlighted={(1, 2), (1, 3)})
    figure.text(26, 290, "Clock times shown for readability. The stored refill timestamp is in epoch milliseconds.",
                size=14, color=SECONDARY)
    figure.save()


def policy_record_keys():
    figure = Figure(
        "14-policy-record-keys.svg", 928, 458,
        "Policy SQL tables and Redis slot layout",
        "The head points to revision 43. The activation table stores the desired revision and cutover for Mumbai cohort p17. Its active rule and seller bucket share a Redis slot.",
    )
    figure.text(24, 28, "Policy SQL", bold=True)
    record_table(figure, 24, 38, "rule_head", [
        ("rule_id", 156, "PK"), ("published_revision", 184, ""),
    ], [("listing-update", "43")], highlighted={(0, 1)})
    record_table(figure, 388, 38, "rule_revision", [
        ("rule_id", 152, "PK · 1"), ("revision", 96, "PK · 2"),
        ("capacity", 100, ""), ("refill_period_s", 160, ""),
    ], [
        ("listing-update", "42", "10", "2"),
        ("listing-update", "43", "4", "6"),
    ], highlighted={(1, 1), (1, 2), (1, 3)})
    record_table(figure, 24, 175, "rule_activation", [
        ("rule_id", 233, "PK · 1"), ("region", 116, "PK · 2"),
        ("cohort", 116, "PK · 3"), ("desired_revision", 176, ""),
        ("effective_at_utc", 231, ""),
    ], [("listing-update", "mum", "p17", "43", "sale date 06:40Z")], highlighted={(0, 3), (0, 4)})
    figure.text(24, 302, "Redis · one slot selected by {mum-p17}", bold=True)
    record_table(figure, 24, 315, "Keys after the first debit under revision 43", [
        ("Redis key", 386, "Shared hash tag"), ("Stored value", 486, ""),
    ], [
        ("rl:{mum-p17}:revision:listing-update", "active=43 · prev=42 · cutover=12:10 IST"),
        ("rl:{mum-p17}:listing-update:seller42", "balance_units=18,000 · refill=12:10:00 · rev=43"),
    ], highlighted={(0, 0), (1, 0)})
    figure.save()


def hourly_budget_row():
    figure = Figure(
        "15-hourly-budget-row.svg", 900, 235,
        "Hourly budget SQL table layout",
        "The merchant and UTC hour together are the primary key. Two rows for Aravali show different hours. Only the 08:30 UTC row changes from 9,999 spent to 10,000.",
    )
    figure.text(24, 28, "Single-owner SQL", bold=True)
    record_table(figure, 24, 43, "merchant_hour_budget", [
        ("merchant_id", 180, "PK · 1"), ("hour_start_utc", 286, "PK · 2"),
        ("cap", 153, ""), ("spent", 233, ""),
    ], [
        ("aravali", "sale date 07:30Z", "10,000", "7,600"),
        ("aravali", "sale date 08:30Z", "10,000", "9,999 → 10,000"),
    ], highlighted={(1, 0), (1, 1), (1, 3)})
    figure.text(24, 200, "One row per merchant and UTC hour. The 08:30Z row is the 14:00 IST bucket.",
                size=15, color=SECONDARY)
    figure.save()


def grant_record_keys():
    figure = Figure(
        "16-grant-record-keys.svg", 940, 453,
        "Allocator and Mumbai SQL grant records",
        "The allocator budget and quota grant hold the 4,000-right reservation. Mumbai stores spendable rights in local_grant under the same G-MUM-1 primary key. The secondary lookup groups open grants by merchant, hour, and status.",
    )
    figure.text(24, 28, "Allocator SQL", bold=True)
    record_table(figure, 24, 42, "merchant_hour_budget", [
        ("merchant_id", 194, "PK · 1"), ("hour_start_utc", 244, "PK · 2"),
        ("cap", 154, ""), ("reserved_or_spent", 300, ""),
    ], [("aravali", "sale date 08:30Z", "10,000", "4,000")], highlighted={(0, 3)})
    record_table(figure, 24, 143, "quota_grant", [
        ("grant_id", 115, "PK"), ("allocation_request_id", 199, "Unique"),
        ("merchant_id", 115, ""), ("hour_start_utc", 164, ""),
        ("region", 88, ""), ("size", 99, ""), ("status", 112, ""),
    ], [
        ("G-MUM-1", "alloc-M1", "aravali", "sale date 08:30Z", "mum", "4,000", "OPEN"),
    ], highlighted={(0, 0)})
    figure.line(24, 261, 916, 261, color=DIVIDER, width=1)
    figure.text(24, 287, "Mumbai admission SQL", bold=True)
    record_table(figure, 24, 301, "local_grant", [
        ("grant_id", 115, "PK"), ("merchant_id", 159, "Index · 1"),
        ("hour_start_utc", 181, "Index · 2"), ("status", 122, "Index · 3"),
        ("size", 90, ""), ("remaining", 123, ""), ("final_spent", 102, ""),
    ], [
        ("G-MUM-1", "aravali", "sale date 08:30Z", "OPEN", "4,000", "4,000", "—"),
    ], highlighted={(0, 0), (0, 5)})
    figure.text(24, 434, "Grant ID links the two copies. The Mumbai index finds open grants for a merchant and hour.",
                size=15, color=SECONDARY)
    figure.save()


def approval_record_keys():
    figure = Figure(
        "17-approval-record-keys.svg", 960, 410,
        "Three rows in the Mumbai approval transaction",
        "The local grant row for G-MUM-1 loses one right. The new approval row has a unique merchant and idempotency key, references the original grant and charged hour, and points to job J-901. The job row starts pending.",
    )
    figure.text(24, 30, "Mumbai admission SQL · rows in one commit", bold=True)
    figure.rect(18, 44, 924, 318, stroke=OLIVE)
    record_table(figure, 28, 50, "local_grant · updated", [
        ("grant_id", 231, "PK"), ("status", 289, ""), ("remaining", 384, ""),
    ], [("G-MUM-1", "OPEN", "1,001 → 1,000")], highlighted={(0, 0), (0, 2)})
    record_table(figure, 28, 150, "export_approval · inserted", [
        ("merchant_id", 112, "PK · 1"), ("idempotency_key", 157, "PK · 2"),
        ("request_hash", 122, ""), ("grant_id", 112, ""),
        ("hour_start_utc", 182, ""), ("job_id", 89, ""), ("retain_until", 130, ""),
    ], [
        ("aravali", "mum:E42", "h42", "G-MUM-1", "sale date 08:30Z", "J-901", "D+1 09:29Z"),
    ], highlighted={(0, 3), (0, 5)})
    record_table(figure, 28, 250, "export_job · inserted", [
        ("job_id", 231, "PK"), ("request_parameters", 393, ""), ("state", 280, ""),
    ], [("J-901", "merchant=aravali, report=settlement", "PENDING")], highlighted={(0, 0)})
    figure.text(24, 388, "The approval key has no hour field. The hour column records which budget paid.",
                size=15, color=SECONDARY)
    figure.save()


def main():
    ROOT.mkdir(parents=True, exist_ok=True)
    listing_updates()
    regional_baseline()
    bursts_across_boundary()
    refill_and_expiry()
    last_unit_race()
    failover()
    search_charges()
    hot_key()
    grants()
    export_retry()
    architecture()
    policy_activation()
    redis_bucket_key()
    policy_record_keys()
    hourly_budget_row()
    grant_record_keys()
    approval_record_keys()


if __name__ == "__main__":
    main()
