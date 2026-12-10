#!/usr/bin/env python3
"""Draw the worked layouts in the Storage Families chapter."""

from html import escape
from pathlib import Path


OUT = Path(__file__).resolve().parents[1] / "markdown/system-design/04-storage/assets/storage-families"
WIDTH = 940
INK = "#272b28"
OLIVE = "#66765c"
CLAY = "#775645"
SLATE = "#596d7d"
RULE = "#d8dcd6"
TINT = "#eef1ec"
WARM = "#f7f1ee"

STYLE = """
text { font: 15px ui-sans-serif,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif; fill: #272b28; white-space: pre; }
.heading { font-size: 17px; font-weight: 650; }
.muted { fill: #535b55; }
.mono { font-family: ui-monospace,SFMono-Regular,Menlo,Monaco,Consolas,monospace; }
.warn { fill: #775645; }
.mark { fill: #fff; font-size: 12px; font-weight: 650; }
"""


class Figure:
    def __init__(self, name, title, description, height):
        self.name = name
        self.parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height}" viewBox="0 0 {WIDTH} {height}" role="img" aria-labelledby="title desc" xml:space="preserve">',
            f'<title id="title">{escape(title)}</title>',
            f'<desc id="desc">{escape(description)}</desc>',
            f'<style>{STYLE}</style>',
            '<defs>',
            *[
                f'<marker id="{key}" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" markerUnits="userSpaceOnUse" orient="auto"><path d="M0 0 L8 4 L0 8 Z" fill="{colour}"/></marker>'
                for key, colour in (("main", OLIVE), ("other", SLATE), ("late", CLAY))
            ],
            '</defs>',
            f'<rect width="{WIDTH}" height="{height}" fill="#fff"/>',
        ]

    def text(self, x, y, value, style="", anchor="start"):
        self.parts.append(f'<text x="{x}" y="{y}" class="{style}" text-anchor="{anchor}">{escape(value)}</text>')

    def box(self, x, y, width, height, fill="#fff", stroke=RULE, radius=0):
        self.parts.append(f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="{radius}" fill="{fill}" stroke="{stroke}"/>')

    def path(self, data, colour=RULE, *, arrow=None, dash=False, weight=1.25):
        end = f' marker-end="url(#{arrow})"' if arrow else ""
        dashed = ' stroke-dasharray="4 4"' if dash else ""
        self.parts.append(f'<path d="{data}" fill="none" stroke="{colour}" stroke-width="{weight}"{dashed}{end}/>')

    def arrow(self, data, route="main", *, dash=False):
        colour = {"main": OLIVE, "other": SLATE, "late": CLAY}[route]
        self.path(data, colour, arrow=route, dash=dash, weight=1.6)

    def dot(self, x, y, r=4, fill=OLIVE, stroke="none"):
        self.parts.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{fill}" stroke="{stroke}"/>')

    def badge(self, x, y, number):
        self.dot(x, y, 10, INK)
        self.text(x, y + 4, str(number), "mark", "middle")

    def database_icon(self, x, y):
        self.path(
            f"M{x} {y} q8 -6 16 0 v10 q-8 6 -16 0 Z M{x} {y} q8 6 16 0",
            SLATE,
        )

    def cell(self, x, y, width, height, value, *, active=False):
        self.box(x, y, width, height, TINT if active else "#fff", OLIVE if active else RULE)
        self.text(x + width / 2, y + height / 2 + 5, value, "mono", "middle")

    def save(self):
        self.parts.append("</svg>")
        (OUT / f"{self.name}.svg").write_text("\n".join(self.parts) + "\n", encoding="utf-8")


def block():
    f = Figure("18-block-layout", "Logical blocks and an aligned write",
               "An eight KiB page spans blocks 200 and 201 of a volume with four KiB logical blocks. A four KiB aligned write to block 201 changes only that logical block.", 155)
    f.badge(34, 28, 1)
    f.text(52, 33, "Volume · 4 KiB per logical block", "heading")
    for n in range(4):
        f.cell(165 + n * 145, 62, 145, 34, str(199 + n), active=n == 2)
    f.path("M310 104 V113 H600 V104", SLATE)
    f.text(455, 134, "8 KiB database page spans two blocks", "muted", "middle")
    f.badge(784, 61, 2)
    f.text(802, 66, "Write block 201")
    f.arrow("M776 76 H752 V48 H527 V61")
    f.save()


def file():
    f = Figure("19-file-layout", "File path, inode, and data blocks",
               "The path receipts/p18.pdf resolves to inode 88. Its illustrated extent maps file blocks zero to three onto volume blocks 300 to 303. Offset 8192 selects block 302.", 182)
    f.badge(28, 27, 1)
    f.text(46, 32, "Directory entries", "heading")
    f.text(46, 66, "📁 receipts/", "mono")
    f.path("M63 75 V130 H76 M63 99 H76", SLATE)
    f.text(84, 104, "📄 p18.pdf", "mono")
    f.text(84, 135, "📄 p17.pdf", "mono muted")
    f.arrow("M198 99 H281")
    f.text(288, 80, "inode 88", "mono")
    f.text(288, 104, "file blocks 0–3", "mono muted")
    f.arrow("M428 99 H494")
    f.badge(509, 27, 2)
    f.text(527, 32, "Extent on the volume", "heading")
    for n in range(4):
        f.text(563 + n * 83, 71, str(n), "mono muted", "middle")
        f.cell(521.5 + n * 83, 83, 83, 34, str(300 + n), active=n == 2)
    f.text(729, 146, "File offset 8,192 B", "mono", "middle")
    f.path("M729 121 V128", OLIVE)
    f.save()


def object_store():
    f = Figure("20-object-layout", "Object identity and a range read",
               "The published receipt row points to a verified object version, o81. That version locates data in an illustrative extent. The range request reads bytes 4096 through 8191 of the object.", 191)
    f.badge(30, 27, 1)
    f.text(48, 32, "Published receipt row", "heading")
    f.text(48, 76, "p18 → verified o81", "mono")
    f.arrow("M217 72 H298")
    f.database_icon(312, 42)
    f.text(338, 54, "Object metadata", "heading")
    f.text(312, 80, "receipts / p18/v2.pdf", "mono")
    f.text(312, 103, "version o81 · extent E7 + 32 KiB", "mono muted")
    f.arrow("M617 90 H651 V108 H701 V113")
    f.badge(31, 145, 2)
    f.text(49, 150, "GET bytes=4096-8191", "mono")
    for index, value in enumerate(("0–4 KiB", "4–8 KiB", "8–12 KiB")):
        f.cell(661 + index * 80, 115, 80, 31, value, active=index == 1)
    f.path("M184 157 H781 V147", OLIVE, arrow="main")
    f.text(781, 178, "Offsets within o81", "muted", "middle")
    f.save()


def relational():
    f = Figure("21-relational-layout", "Primary-key B-tree and heap row",
               "The primary-key B-tree chooses the p11 through p19 leaf. The p18 entry points to heap page 1842 slot 1, which contains merchant 42 and amount 40.", 192)
    f.badge(30, 27, 1)
    f.text(48, 32, "B-tree on payment_id", "heading")
    f.text(48, 82, "seek p18", "mono")
    f.arrow("M130 77 H213")
    f.cell(219, 61, 102, 31, "p11–p19", active=True)
    f.arrow("M270 95 V123")
    f.cell(164, 127, 210, 34, "p18 → (1842, 1)", active=True)
    f.arrow("M376 144 H510 V120 H570")
    f.badge(573, 27, 2)
    f.text(591, 32, "Heap page 1842", "heading")
    f.box(573, 49, 308, 116, radius=5)
    f.text(591, 75, "slot   id   merchant   amount", "mono muted")
    f.box(585, 103, 282, 31, TINT, OLIVE)
    f.text(591, 124, "1      p18  42         40", "mono")
    f.text(591, 152, "2      p19  99         25", "mono")
    f.save()


def key_value():
    f = Figure("22-key-value-layout", "One complete key through a sorted key-value engine",
               "A lookup for receipt:p18 misses in the memtable. A sorted file covering p10 to p19 remains a candidate; its block index leads to a block containing the p18 value.", 169)
    f.badge(30, 29, 1)
    f.text(48, 34, "GET receipt:p18", "mono heading")
    f.text(48, 92, "Memtable: miss", "mono")
    f.arrow("M201 86 H280")
    f.text(288, 68, "SSTable key range", "heading")
    f.cell(288, 79, 168, 29, "p10–p19", active=True)
    f.text(288, 133, "Bloom filter: maybe", "muted")
    f.arrow("M464 94 H530")
    f.badge(543, 29, 2)
    f.text(561, 34, "Block index → data block", "heading")
    f.text(547, 72, "separator p19 → block 4", "mono muted")
    f.cell(548, 85, 172, 29, "receipt:p17")
    f.cell(720, 85, 172, 29, "receipt:p18", active=True)
    f.text(804, 138, "{amount: 40}", "mono", "middle")
    f.save()


def document():
    f = Figure("23-document-layout", "Nested document and a multikey index",
               "A nested-field index entry shoe-red leads to receipt p18. Its total and line items are embedded. One document is the boundary for an atomic document update.", 189)
    f.badge(30, 28, 1)
    f.text(48, 33, "Index on items.sku", "heading")
    f.text(48, 83, "shoe-red → p18", "mono")
    f.text(48, 114, "laces    → p19", "mono muted")
    f.arrow("M189 78 H350")
    f.badge(355, 28, 2)
    f.text(373, 33, "Document p18 · one atomic update boundary", "heading")
    f.box(353, 52, 540, 114, radius=6, stroke=OLIVE)
    f.text(372, 83, "_id: p18", "mono")
    f.text(372, 110, "total: 40", "mono")
    f.box(523, 65, 348, 79, TINT, OLIVE, 4)
    f.text(540, 91, "items[0]", "mono muted")
    f.text(540, 120, "{sku: shoe-red, amount: 40}", "mono")
    f.save()


def wide_column():
    f = Figure("24-wide-column-layout", "Partition routing and in-partition order",
               "Merchant 42 selects a group of three replicas. Each holds an ordered partition with p18, p17, then p16. Merchant 99 has a separate partition.", 205)
    f.badge(30, 29, 1)
    f.text(48, 34, "Partition key", "heading")
    f.text(48, 107, "merchant 42", "mono")
    f.arrow("M162 101 H263")
    f.box(297, 69, 165, 79, stroke=SLATE, radius=6)
    f.box(288, 78, 165, 79, stroke=SLATE, radius=6)
    f.box(279, 87, 165, 79, stroke=OLIVE, radius=6)
    f.text(362, 116, "3 replicas", "mono", "middle")
    f.text(362, 144, "partition 42", "mono", "middle")
    f.arrow("M450 126 H553")
    f.badge(557, 29, 2)
    f.text(575, 34, "One copy · clustering order", "heading")
    f.text(575, 62, "paid_at  payment_id  amount", "mono muted")
    for n, value in enumerate(("09:02    p18         40", "09:02    p17          7", "09:01    p16         12")):
        y = 73 + n * 32
        f.box(562, y, 325, 32, TINT if n < 2 else "#fff", OLIVE if n < 2 else RULE)
        f.text(575, y + 21, value, "mono")
    f.text(575, 187, "Partition 99 has a separate route", "muted")
    f.save()


def columnar():
    f = Figure("25-columnar-layout", "Parquet row groups and column ranges",
               "A file footer gives column chunk locations and date statistics. October can be skipped. The engine fetches the amount chunk in the November row group.", 166)
    f.badge(28, 24, 1)
    f.text(46, 29, "Query · November amount total", "heading")
    f.text(46, 61, "October row group · skipped", "muted")
    f.text(398, 61, "November row group", "muted")
    for x in (46, 398):
        for index, value in enumerate(("paid_at", "amount", "note")):
            f.cell(x + index * 107, 75, 107, 34, value, active=x == 398 and index == 1)
    f.cell(756, 75, 136, 34, "Footer")
    f.arrow("M825 114 V126 H558 V112")
    f.badge(48, 140, 2)
    f.text(65, 145, "Fetch the November amount byte range", "muted")
    f.save()


def text_index():
    f = Figure("26-text-index-layout", "Term postings and the searchable version",
               "The intersection of red and shoes in the current merchant-42 search view contains p18. When a refresh publishes p18 version 2 with blue shoes, the old posting stops matching p18.", 200)
    f.badge(29, 27, 1)
    f.text(47, 32, "Postings for merchant 42's receipts", "heading")
    f.text(49, 84, "red", "mono")
    f.text(49, 122, "shoes", "mono")
    f.cell(128, 62, 69, 30, "p16")
    f.cell(197, 62, 69, 30, "p18", active=True)
    f.cell(128, 100, 69, 30, "p17")
    f.cell(197, 100, 69, 30, "p18", active=True)
    f.path("M231 134 V150", OLIVE)
    f.text(230, 173, "AND → p18", "mono", "middle")
    f.path("M373 48 V175", RULE)
    f.badge(416, 27, 2)
    f.text(433, 32, "Published search view", "heading")
    f.text(433, 75, "Before refresh", "muted")
    f.text(616, 75, "segment A · p18 v1 · red shoes", "mono")
    f.path("M433 95 H891")
    f.text(433, 121, "After refresh", "muted")
    f.text(616, 121, "segment B · p18 v2 · blue shoes", "mono")
    f.text(616, 153, "red AND shoes → 0 matches", "mono")
    f.save()


def vector():
    f = Figure("27-vector-layout", "Vector candidates and filtered top two",
               "An HNSW search descends from a sparse layer to a denser graph. In the distance example, global top two are A and B. Filtering those to project Y leaves B, though the exact project-Y top two are B and D.", 207)
    f.badge(29, 28, 1)
    f.text(47, 33, "HNSW · schematic layers", "heading")
    f.path("M95 80 H276 M95 143 H147 L208 155 L276 126 M147 143 L276 126 M95 80 V139", SLATE)
    f.arrow("M61 79 H90")
    f.text(49, 66, "entry", "muted")
    for x, y, node in ((95, 80, "A"), (276, 80, "D"), (95, 143, "A"), (147, 143, "B"), (208, 155, "C"), (276, 126, "D")):
        f.dot(x, y, 10, "#fff", OLIVE)
        f.text(x, y + 5, node, "mono", "middle")
    f.badge(369, 28, 2)
    f.text(387, 33, "Toy distances from the query", "heading")
    for n, (name, value) in enumerate((("A · X", 1), ("B · Y", 2), ("C · X", 3), ("D · Y", 4))):
        f.text(391, 69 + n * 29, name, "mono")
        f.box(462, 59 + n * 29, value * 44, 10, OLIVE if n % 2 else RULE, "none")
        f.text(474 + value * 44, 69 + n * 29, str(value), "mono")
    f.text(701, 84, "Global top 2: A, B", "mono")
    f.text(701, 114, "Then filter Y: B", "mono warn")
    f.text(701, 144, "Exact within Y: B, D", "mono")
    f.save()


def time_series():
    f = Figure("28-time-series-layout", "Series chunks across a time window",
               "The metric and merchant label identify series 74. A query from 11:35 to 12:35 reads chunks that overlap the window, from the 10 to noon block and the head. The 08 to 10 block is skipped.", 185)
    f.badge(28, 27, 1)
    f.text(46, 32, 'payment_count{merchant="42"} → series 74', "mono heading")
    f.badge(28, 78, 2)
    f.text(46, 83, "Time blocks", "heading")
    f.text(200, 68, "08:00–10:00", "mono muted")
    f.text(458, 68, "10:00–12:00", "mono muted")
    f.text(718, 68, "Head", "muted")
    for index in range(8):
        f.box(180 + index * 64, 81, 64, 30)
    f.box(638, 81, 54, 30, TINT, OLIVE)
    f.box(692, 81, 76, 30, TINT, OLIVE)
    f.text(407, 102, "Chunks for series 74", "muted", "middle")
    f.path("M638 119 V128 H768 V119", OLIVE)
    f.text(638, 150, "11:35", "mono", "middle")
    f.text(768, 150, "12:35", "mono", "middle")
    f.text(703, 173, "Query window", "muted", "middle")
    f.save()


def graph():
    f = Figure("29-graph-layout", "Adjacency records and hop distance",
               "A has outgoing edges to B and C. B and C both point to D. D points back to already visited A. B and C are one hop away and D is two hops away.", 220)
    f.badge(31, 27, 1)
    f.text(48, 32, "Outgoing adjacency", "heading")
    for n, value in enumerate(("A → B, C", "B → D", "C → D", "D → A")):
        f.text(52, 72 + 34 * n, value, "mono")
    f.path("M185 50 V182")
    f.badge(247, 27, 2)
    f.text(265, 32, "Traversal from A", "heading")
    f.dot(425, 123, 81, "none", RULE)
    f.dot(425, 123, 44, "none", RULE)
    for route, kind in (
        ("M434 115 L448 99", "main"), ("M434 131 L448 147", "main"),
        ("M467 94 L495 115", "main"), ("M467 151 L495 131", "main"),
        ("M503 112 C495 43 366 51 419 112", "other"),
    ):
        f.arrow(route, kind, dash=kind == "other")
    for x, y, node in ((425, 123, "A"), (456, 91, "B"), (456, 154, "C"), (506, 123, "D")):
        f.dot(x, y, 11, "#fff", OLIVE)
        f.text(x, y + 5, node, "mono", "middle")
    f.text(581, 83, "B, C · 1 hop", "mono")
    f.text(581, 115, "D · 2 hops · visit once", "mono")
    f.text(581, 147, "D → A · already visited", "mono muted")
    f.save()


def cache():
    f = Figure("30-cache-layout", "Cache entry and the miss path",
               "A hit on receipt:p18 returns the in-memory value 40 at version 1. An absent or expired entry sends the request to the authoritative store and can fill the cache again.", 188)
    f.badge(30, 27, 1)
    f.text(48, 32, "RAM lookup", "heading")
    f.cell(44, 57, 189, 37, "receipt:p18", active=True)
    f.arrow("M236 75 H300")
    f.box(302, 54, 258, 77, TINT, OLIVE, 5)
    f.text(316, 83, "amount 40 · source v1", "mono")
    f.text(316, 109, "expires at 12:01:00", "mono muted")
    f.arrow("M570 74 H658")
    f.text(675, 79, "Hit → return cached value")
    f.badge(30, 154, 2)
    f.text(48, 159, "Miss or expiry", "muted")
    f.arrow("M176 154 H567", "other")
    f.database_icon(590, 147)
    f.text(615, 159, "Authoritative store")
    f.arrow("M715 141 V119 H574", "other", dash=True)
    f.save()


def event_log():
    f = Figure("31-event-log-layout", "Partition segments, snapshot, and replay",
               "Order events share partition 7. A snapshot includes events through offset 101. Replay resumes at 102, which corrects the payment. The producer can append the next event at 103.", 176)
    f.badge(29, 25, 1)
    f.text(47, 30, "Partition 7 · ordered offsets", "heading")
    f.text(240, 49, "Closed segment", "muted", "middle")
    f.text(558, 49, "Active segment", "muted", "middle")
    cells = (("100 · created", 192), ("101 · paid 40", 192), ("102 · corrected to 35", 251))
    x = 48
    for index, (value, width) in enumerate(cells):
        f.cell(x, 67, width, 38, value, active=index == 2)
        x += width
    f.path("M48 61 V55 H432 V61 M432 61 V55 H683 V61", SLATE)
    f.path("M687 67 H901 V105 H687 Z", SLATE, dash=True)
    f.text(795, 91, "103 · next append", "mono muted", "middle")
    f.text(240, 130, "Snapshot through 101", "mono muted", "middle")
    f.badge(427, 146, 2)
    f.arrow("M448 146 H682")
    f.text(568, 134, "Replay from 102", "mono", "middle")
    f.save()


def ledger():
    f = Figure("32-ledger-layout", "Two entries for one transfer",
               "Transfer t7 contains a minus 40 entry on A and a plus 40 entry on B. Both commit together. Starting balances 100 and zero finish at 60 and 40.", 190)
    f.badge(30, 25, 1)
    f.text(48, 30, "Transfer t7 · one commit", "heading")
    f.box(46, 52, 365, 111, stroke=OLIVE, radius=5)
    f.text(67, 76, "account     change (USD)", "mono muted")
    f.text(67, 106, "A           −40", "mono")
    f.text(67, 137, "B           +40", "mono")
    f.arrow("M419 109 H530")
    f.badge(544, 25, 2)
    f.text(562, 30, "Balance after posting", "heading")
    f.text(548, 76, "account     before   after", "mono muted")
    f.text(548, 106, "A              100      60", "mono")
    f.text(548, 137, "B                0      40", "mono")
    f.text(265, 181, "−40 + 40 = 0", "mono", "middle")
    f.save()


def object_publication():
    f = Figure("33-object-publication-sequence", "Publishing a verified receipt",
               "The application uploads a new receipt to the object API and verifies version o81. Then it commits the new pointer for p18 in the database. The old pointer is in use until that commit.", 218)
    for x, name, end in ((194, "Application", 202), (485, "Object API", 126), (795, "Receipt database", 202)):
        f.text(x, 27, name, "heading", "middle")
        f.path(f"M{x} 37 V{end}", RULE)
    f.badge(35, 59, 1)
    f.text(341, 56, "PUT p18/v2.pdf", "mono", "middle")
    f.arrow("M194 65 H485")
    f.text(341, 83, "completed · version o81", "mono muted", "middle")
    f.arrow("M485 91 H194", "other", dash=True)
    f.text(215, 120, "Verify object identity and checksum", "muted")
    f.badge(35, 150, 2)
    f.text(497, 143, "Commit receipt p18 → o81", "mono", "middle")
    f.arrow("M194 152 H795")
    f.text(497, 174, "Pointer committed", "muted", "middle")
    f.arrow("M795 182 H194", "other", dash=True)
    f.save()


if __name__ == "__main__":
    for draw in (block, file, object_store, relational, key_value, document, wide_column,
                 columnar, text_index, vector, time_series, graph, cache, event_log, ledger,
                 object_publication):
        draw()
