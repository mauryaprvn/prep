"""Figures for markdown/system-design/10-problems/08-object-storage.md.

Uses the classes and colours of scripts/feed-figures.py: grey for parts the
reader already knows, blue for the part a figure adds or the active path,
orange for a loss, a failure or a cost, green for a good outcome.

The running example: photo u42/sunset.jpg (2 MB) in bucket pixie-photos is at
extent x7031, offset 412 MB. Encoded with 5+4, x7031 has 200 MB fragments:
zone a holds D1, D4, P2; zone b holds D2, D5, P3; zone c holds D3, P1, P4.

Usage: python3 scripts/object-storage-figures.py markdown/system-design/10-problems/assets/object-storage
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


ZONES = {"a": ["D1", "D4", "P2"], "b": ["D2", "D5", "P3"], "c": ["D3", "P1", "P4"]}


def frag(f, x, y, w, h, name, cls="cell", note=None):
    """One fragment cell, with an optional second line."""
    f.rect(x, y, w, h, cls, 5)
    f.mono(x + w / 2, y + h / 2 + (5 if note is None else -2), name, "", 14, 600, "middle")
    if note:
        f.text(x + w / 2, y + h / 2 + 16, note, "muted", 12, anchor="middle")


def strip(f, x, y, w, h, hl="D3"):
    """Extent x7031 as five 200 MB pieces with the photo marked at 412 MB."""
    seg = w / 5
    for i in range(5):
        name = f"D{i + 1}"
        f.rect(x + i * seg, y, seg, h, "cell-new" if name == hl else "cell", 0)
        f.mono(x + (i + 0.5) * seg, y + h / 2 + 5, name, "", 14, 600, "middle")
        f.text(x + i * seg, y + h + 20, f"{i * 200} MB" if i else "0", "muted", 13, anchor="middle")
    f.text(x + w, y + h + 20, "1,000 MB", "muted", 13, anchor="middle")
    px = x + w * 0.412
    f.rect(px, y, 8, h, "box-ok", 0)
    return px + 4


# ---------------------------------------------------------------- figure 1
f = Fig("01-one-photo.svg", 1200, 600,
        "The index row for u42/sunset.jpg points to extent x7031 at 412 MB. The extent map lists nine fragments, three per zone. The photo is 12 MB into D3 in zone c")
f.text(40, 36, "INDEX", "band")
f.rect(40, 50, 500, 120, "box-new")
f.mono(60, 80, "pixie-photos / u42/sunset.jpg", "", 15, 600)
f.text(60, 108, "version v1, 2 MB, checksum", "muted", 14)
f.mono(60, 142, "x7031, offset 412 MB, length 2 MB", "newt", 14, 600)
f.text(660, 36, "EXTENT MAP", "band")
f.rect(660, 50, 500, 120, "box-new")
f.mono(680, 80, "x7031", "", 15, 600)
f.text(746, 80, "encoded, 5+4, epoch 5", "muted", 14)
f.text(680, 108, "one drive address for each fragment:", "muted", 14)
f.mono(680, 142, "a: D1 D4 P2   b: D2 D5 P3   c: D3 P1 P4", "newt", 14, 600)
f.path("M542,110 H656", "ln-new")
f.text(599, 98, "extent ID", "newt", 13, 600, "middle")
f.text(40, 232, "EXTENT x7031, 1 GB", "band")
px = strip(f, 40, 262, 1120, 48)
f.path(f"M{px},172 V258", "ln-ok")
f.text(px + 14, 222, "offset 412 MB, 12 MB into D3", "okt", 13, 600)
f.text(40, 384, "NINE FRAGMENTS ON NINE RACKS, 200 MB EACH", "band")
for i, (z, names) in enumerate(ZONES.items()):
    x = 40 + i * 380
    f.rect(x, 400, 360, 130, "panel", 12)
    f.text(x + 20, 428, f"zone {z}", "", 15, 600)
    for j, n in enumerate(names):
        hit = n == "D3"
        frag(f, x + 20 + j * 110, 446, 100, 62, n, "cell-ok" if hit else "cell",
             "holds the photo" if hit else ("parity" if n[0] == "P" else "data"))
f.text(600, 570, "A normal read takes 2 MB from D3. Any five fragments can rebuild the extent.", "muted", 14, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 2
f = Fig("02-versions.svg", 1200, 400,
        "After two PUTs and a DELETE, the delete marker v3 is first and GET returns 404. Removing v3 makes v2 current again")
states = [
    ("1", "PUT", [("41", "v1", "photo", "cell-new")], "GET returns v1", "okt"),
    ("2", "PUT", [("57", "v2", "photo", "cell-new"), ("41", "v1", "photo", "cell")], "GET returns v2", "okt"),
    ("3", "DELETE", [("90", "v3", "marker", "cell-hl"), ("57", "v2", "photo", "cell"), ("41", "v1", "photo", "cell")],
     "GET returns 404", "hlt"),
    ("4", "DELETE ?versionId=v3", [("57", "v2", "photo", "cell-new"), ("41", "v1", "photo", "cell")],
     "GET returns v2", "okt"),
]
for i, (n, op, rows, res, rcls) in enumerate(states):
    x = 20 + i * 295
    f.rect(x, 20, 275, 330, "panel", 12)
    f.step(x + 26, 48, n)
    f.mono(x + 46, 53, op, "", 14, 600)
    f.text(x + 20, 92, "seq", "muted", 13)
    f.text(x + 76, 92, "version", "muted", 13)
    f.text(x + 160, 92, "kind", "muted", 13)
    for j, (seq, v, kind, cls) in enumerate(rows):
        y = 104 + j * 52
        f.rect(x + 12, y, 251, 42, cls, 5)
        f.mono(x + 22, y + 26, seq, "", 14)
        f.mono(x + 78, y + 26, v, "", 14, 600)
        f.text(x + 160, y + 26, "delete marker" if kind == "marker" else kind, "", 14)
    f.text(x + 137, 318, res, rcls, 16, 600, "middle")
f.text(600, 382, "Rows for u42/sunset.jpg, newest first. A GET without a version ID reads only the first row.", "muted", 14, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 3
f = Fig("03-list-delimiter.svg", 1200, 480,
        "The scan returns three keys, records u42/trips/, seeks to u42/trips0 to skip the group, and stops at u43/avatar.png")
f.text(40, 36, "KEYS IN THE INDEX, IN ORDER", "band")
keys = [("u42/avatar.png", "cell-ok"), ("u42/concert.mp4", "cell-ok"), ("u42/sunset.jpg", "cell-ok"),
        ("u42/trips/2025/beach.jpg", "cell-new"), ("u42/trips/2025/snow.jpg", "cell"),
        ("u42/trips/2026/lake.jpg", "cell"), ("u43/avatar.png", "cell-hl")]
for i, (k, cls) in enumerate(keys):
    y = 54 + i * 54
    f.rect(40, y, 330, 42, cls, 5)
    f.mono(56, y + 26, k, "muted" if cls == "cell" else "", 14, 600 if cls != "cell" else None)
f.path("M376,56 H390 V202 H376", "ln-ok", False)
f.step(414, 129, 1)
f.text(434, 124, "seek to u42/", "", 14, 600)
f.text(434, 144, "and return 3 keys", "muted", 13)
f.step(414, 237, 2)
f.text(434, 232, "record u42/trips/", "newt", 14, 600)
f.text(434, 252, "as a common prefix", "muted", 13)
f.path("M372,248 C396,262 396,382 374,394", "ln-new")
f.step(414, 322, 3)
f.text(434, 317, "seek to u42/trips0", "newt", 14, 600)
f.text(434, 337, "the rest of the group is skipped", "muted", 13)
f.step(414, 399, 4)
f.text(434, 394, "stop", "hlt", 14, 600)
f.text(434, 414, "u43/ is outside the prefix", "muted", 13)
f.text(740, 36, "RESPONSE", "band")
f.rect(740, 54, 420, 290, "box-new")
f.text(764, 88, "Contents", "", 15, 600)
for i, k in enumerate(["u42/avatar.png", "u42/concert.mp4", "u42/sunset.jpg"]):
    f.mono(784, 120 + i * 28, k, "", 14)
f.path("M764,206 H1136", "axis", False)
f.text(764, 240, "CommonPrefixes", "", 15, 600)
f.mono(784, 272, "u42/trips/", "newt", 14, 600)
f.text(764, 320, "4 results, counting the prefix", "muted", 13)
f.text(740, 392, "In ASCII, 0 comes right after /, so u42/trips0", "muted", 14)
f.text(740, 414, "sorts after every key that starts with u42/trips/.", "muted", 14)
f.save()

# ---------------------------------------------------------------- figure 4
f = Fig("04-architecture.svg", 1200, 680,
        "Front ends append bytes to storage nodes in three zones and commit locations to the index; the placement service maps extents to drives; background workers maintain the data")
f.node(30, 150, 150, 80, "client", "app, SDK or CDN")
f.path("M182,190 H256", "ln")
f.text(219, 178, "HTTPS", "muted", 13, anchor="middle")
f.node(260, 130, 230, 120, "front ends", "check, encrypt, stream", "box-new", "165 to cover a lost zone")
f.node(690, 40, 440, 96, "index service", "object, upload and part rows in 50,000 ranges", "box-ink",
       "3 Raft replicas per range, one in each zone")
f.node(690, 190, 440, 96, "placement service, one per cell", "extent map: x7031 to nine drives", "box-ink",
       "chooses drives, seals extents, fences primaries")
f.path("M492,160 C590,160 590,88 686,88", "ln-new")
f.text(500, 76, "read or commit a row", "newt", 13, 600)
f.path("M492,226 C590,226 590,238 686,238", "ln-grey")
f.text(500, 262, "look up an extent (cached)", "muted", 13)
f.rect(260, 370, 870, 130, "panel", 12)
f.text(280, 396, "STORAGE NODES", "band")
f.text(420, 396, "NVMe journals and hard drives", "muted", 13)
for i, z in enumerate("abc"):
    f.node(280 + i * 285, 412, 260, 70, f"zone {z}", "replicas and fragments")
f.path("M375,252 V366", "ln-new")
f.text(390, 326, "append or read bytes", "newt", 13, 600)
f.path("M910,288 V366", "ln-grey")
f.text(925, 332, "assign drives", "muted", 13)
f.rect(260, 560, 870, 90, "panel", 12)
f.text(280, 586, "BACKGROUND WORKERS", "band")
for i, n in enumerate(["encode", "scrub", "repair", "compact", "lifecycle", "replicate"]):
    f.rect(280 + i * 140, 600, 126, 36, "cell", 5)
    f.text(343 + i * 140, 623, n, "", 14, anchor="middle")
f.path("M600,558 V504", "ln-grey")
f.text(615, 536, "read, verify and write bytes", "muted", 13)
f.path("M1132,605 H1166 V88 H1134", "ln-grey")
f.path("M1166,238 H1134", "ln-grey")
f.text(1120, 536, "checked updates", "muted", 13, anchor="end")
f.node(30, 570, 150, 70, "region B", "its own full store")
f.path("M258,605 H184", "ln-grey")
f.text(221, 593, "copy", "muted", 13, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 5
f = Fig("05-put-path.svg", 1200, 590,
        "PUT path: bytes are saved on three replicas in steps 2 and 3, the index commit in step 5 makes the photo visible, and step 6 returns 200")
f.node(30, 150, 160, 80, "client", "PUT sunset.jpg")
f.path("M192,172 H336", "ln")
f.step(264, 156, 1)
f.text(264, 136, "photo, checksum", "muted", 13, anchor="middle")
f.path("M336,212 H194", "ln-ok")
f.step(264, 228, 6)
f.text(264, 258, "200, ETag, version ID", "okt", 13, 600, "middle")
f.node(340, 140, 200, 100, "front end", "check access, encrypt", "box-new")
f.step(352, 270, 4)
f.text(370, 275, "compare checksums", "", 14, 600)
f.text(800, 28, "EXTENT x7031, OPEN", "band")
for i, (z, s) in enumerate([("zone a, primary", "chooses offset 412 MB"), ("zone b", "saves a full copy"), ("zone c", "saves a full copy")]):
    f.node(800, 44 + i * 94, 260, 64, z, s, "box-new" if i == 0 else "box")
f.path("M542,158 C680,158 660,64 796,64", "ln-new")
f.step(660, 100, 2)
f.text(560, 72, "encrypted record", "newt", 13, 600)
f.path("M796,92 C700,92 690,190 544,190", "ln-ok")
f.step(716, 130, 3)
f.text(600, 222, "all three saved it at 412 MB", "okt", 13, 600)
f.path("M930,110 V134", "ln-grey")
f.text(944, 128, "forward", "muted", 13)
f.path("M1062,76 H1100 V264 H1064", "ln-grey")
f.text(1108, 176, "forward", "muted", 13)
f.node(800, 350, 260, 84, "index leader", "add row v1 at x7031", "box-ink", "saved by a majority")
f.path("M526,242 V392 H796", "ln-new")
f.step(640, 376, 5)
f.text(660, 380, "commit the row", "newt", 14, 600)
f.path("M60,500 H1140", "axis", False)
for x, lab in [(60, "1"), (290, "2"), (520, "3"), (750, "4"), (920, "5"), (1090, "6")]:
    f.step(x, 500, lab)
f.rect(535, 462, 370, 22, "bar-hl", 4)
f.text(720, 478, "durable, but not visible", "", 13, 600, "middle")
f.rect(935, 462, 200, 22, "box-ok", 4)
f.text(1035, 478, "durable and visible", "", 13, 600, "middle")
f.text(60, 544, "A crash before step 5 can leave unused bytes, but never a visible object.", "muted", 14)
f.text(60, 568, "A crash after step 5 leaves a visible object, even if the client didn't get the 200.", "muted", 14)
f.save()

# ---------------------------------------------------------------- figure 6
f = Fig("06-encode-extent.svg", 1200, 590,
        "x7031 is split into D1 to D5 of 200 MB; four parity fragments are calculated; each zone stores three of the nine fragments")
f.text(40, 36, "SEALED EXTENT x7031, 1 GB", "band")
px = strip(f, 40, 56, 1120, 48)
f.text(px + 14, 46, "u42/sunset.jpg at 412 MB", "okt", 13, 600)
f.path("M600,132 V176", "ln-new")
f.text(616, 160, "calculate four 200 MB parity fragments from D1 to D5", "newt", 14, 600)
for i in range(4):
    frag(f, 300 + i * 155, 182, 135, 50, f"P{i + 1}", "cell-new", "parity")
f.path("M600,238 V282", "ln")
f.text(616, 266, "save nine fragments on nine racks, then check them", "", 14, 600)
for i, (z, names) in enumerate(ZONES.items()):
    x = 40 + i * 380
    f.rect(x, 290, 360, 130, "panel", 12)
    f.text(x + 20, 318, f"zone {z}", "", 15, 600)
    for j, n in enumerate(names):
        cls = "cell-ok" if n == "D3" else ("cell-new" if n[0] == "P" else "cell")
        frag(f, x + 20 + j * 110, 336, 100, 62, n, cls, "holds the photo" if n == "D3" else f"rack {z}{j + 1}")
f.text(40, 458, "EXTENT MAP ENTRY FOR x7031", "band")
f.rect(40, 472, 460, 64, "cell", 6)
f.mono(60, 500, "epoch 4", "", 14, 600)
f.text(60, 522, "sealed, three replicas", "muted", 13)
f.path("M504,504 H696", "ln-new")
f.text(600, 494, "only if still epoch 4", "newt", 13, 600, "middle")
f.rect(700, 472, 460, 64, "cell-new", 6)
f.mono(720, 500, "epoch 5", "", 14, 600)
f.text(720, 522, "encoded, nine fragments", "muted", 13)
f.text(600, 570, "The index row still says x7031 at 412 MB. The replicas are removed an hour later.", "muted", 14, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 7
f = Fig("07-zone-loss.svg", 1200, 500,
        "Losing zone c leaves 9 of 10 needed for 10+4, 6 of 6 for 6+3, and 6 with 5 needed for 5+4")
codes = [
    ("10+4", [5, 4, 5], "9 left, 10 needed", "can't read the data", "hlt", "box-hl"),
    ("6+3", [3, 3, 3], "6 left, 6 needed", "can't lose another", "hlt", "box-hl"),
    ("5+4", [3, 3, 3], "6 left, 5 needed", "can lose one more", "okt", "box-ok"),
]
for i, (name, per, left, res, rcls, box) in enumerate(codes):
    x = 20 + i * 395
    f.rect(x, 20, 370, 450, "panel", 12)
    f.text(x + 24, 58, name, "", 20, 600)
    f.text(x + 346, 57, f"{sum(per)} fragments", "muted", 14, anchor="end")
    for j, z in enumerate("abc"):
        zx = x + 20 + j * 112
        lost = z == "c"
        f.rect(zx, 80, 106, 262, "box-hl" if lost else "box", 8)
        f.text(zx + 53, 106, f"zone {z}", "hlt" if lost else "", 14, 600, "middle")
        for k in range(per[j]):
            f.rect(zx + 14, 120 + k * 38, 78, 30, "cell-hl" if lost else "cell-new", 4)
            if lost:
                f.path(f"M{zx + 20},{125 + k * 38} L{zx + 86},{145 + k * 38}", "ln-hl", False)
        if lost:
            f.text(zx + 53, 330, "lost", "hlt", 14, 600, "middle")
    f.rect(x + 20, 366, 330, 84, box, 8)
    f.text(x + 185, 400, left, "", 17, 600, "middle")
    f.text(x + 185, 428, res, rcls, 15, 600, "middle")
f.save()

# ---------------------------------------------------------------- figure 8
f = Fig("08-degraded-read.svg", 1200, 510,
        "Normal: 2 MB from D3 in zone c. With zone c down: 2 MB each from D1, D2, D4, D5 and P2 rebuild the same range of D3; P3 is spare")


def read_panel(x, title, degraded):
    f.rect(x, 20, 570, 420, "panel", 12)
    f.text(x + 20, 52, title, "band")
    for i, (z, names) in enumerate(ZONES.items()):
        y = 72 + i * 120
        down = degraded and z == "c"
        f.rect(x + 20, y, 330, 104, "box-hl" if down else "box", 8)
        f.text(x + 34, y + 24, f"zone {z}" + (", down" if down else ""), "hlt" if down else "", 14, 600)
        for j, n in enumerate(names):
            used = (n in ("D1", "D4", "P2", "D2", "D5")) if degraded else n == "D3"
            cls = "cell-hl" if down else ("cell-new" if used else "cell")
            note = "spare" if degraded and n == "P3" else ("2 MB" if used else None)
            frag(f, x + 34 + j * 103, y + 36, 94, 54, n, cls, note)
    return x


x = read_panel(20, "ALL ZONES UP", False)
f.node(x + 430, 320, 120, 84, "front end", "2 MB", "box-ok", "no decoding")
f.path(f"M{x + 352},364 H{x + 426}", "ln-ok")
x = read_panel(610, "ZONE C DOWN", True)
f.node(x + 430, 160, 120, 104, "front end", "10 MB in,", "box-new", "2 MB out")
f.path(f"M{x + 352},124 C{x + 396},124 {x + 396},190 {x + 426},190", "ln-new")
f.path(f"M{x + 352},244 C{x + 396},244 {x + 396},230 {x + 426},230", "ln-new")
f.text(x + 490, 292, "rebuilds", "newt", 13, 600, "middle")
f.text(x + 490, 310, "D3, 12-14 MB", "newt", 13, 600, "middle")
f.text(305, 476, "One drive read", "okt", 15, 600, "middle")
f.text(895, 476, "Five drive reads of the same 12-14 MB range", "newt", 15, 600, "middle")
f.save()

# ---------------------------------------------------------------- figure 9
f = Fig("09-repair-window.svg", 1200, 470,
        "After one failure, repair returns a 5+4 extent to nine fragments. If four more fail before repair finishes, four remain and the data is lost")


def window_panel(x, title, tcls, drops, repair):
    f.rect(x, 20, 570, 430, "panel", 12)
    f.text(x + 20, 54, title, tcls, 16, 600)
    ax, top, gap = x + 70, 100, 48
    yof = lambda n: top + (9 - n) * gap
    f.text(x + 20, 84, "fragments left", "muted", 13)
    for n in range(9, 3, -1):
        f.mono(ax - 12, yof(n) + 5, str(n), "muted", 13, anchor="end")
    w0, w1 = ax + 90, ax + 390
    f.rect(w0, top - 12, w1 - w0, 5 * gap + 24, "cell", 0)
    f.path(f"M{ax},{yof(5)} H{x + 550}", "ln-dash", False)
    f.text(x + 550, yof(5) - 8, "5 needed", "muted", 13, anchor="end")
    d, n = f"M{ax},{yof(9)}", 9
    for t in drops:
        d += f" H{w0 + t} V{yof(n - 1)}"
        n -= 1
    if repair:
        d += f" H{w1} V{yof(9)} H{x + 550}"
        f.path(d, "ln-ok", False)
    else:
        f.path(d + f" H{x + 550}", "ln-hl", False)
    f.path(f"M{w0},{top + 5 * gap + 34} H{w1}", "ln-grey")
    f.text((w0 + w1) / 2, top + 5 * gap + 56, "repair window T", "muted", 14, anchor="middle")
    return w0, yof


w0, yof = window_panel(20, "Repair finishes in time", "okt", [0], True)
f.text(w0 + 14, yof(8) + 26, "1 of 9 fails", "", 13, 600)
f.text(w0 + 292, yof(8) - 14, "rebuilt", "okt", 13, 600, "end")
w0, yof = window_panel(610, "Four more fail first", "hlt", [0, 70, 130, 200, 260], False)
f.text(w0 + 10, yof(8) + 22, "1st", "", 13, 600)
f.text(w0 + 268, yof(4) - 14, "data lost", "hlt", 14, 600)
f.text(w0 + 80, yof(4) - 4, "4 left, 5 needed", "hlt", 13, 600)
f.save()

# ---------------------------------------------------------------- figure 10
f = Fig("10-repair.svg", 1200, 470,
        "One spare drive takes about 30 hours to rebuild 16 TB at 150 MB/s; about 5,000 drives sharing 96 TB of I/O at 10 MB/s each take about 32 minutes")
f.rect(20, 20, 470, 430, "panel", 12)
f.text(40, 54, "REBUILD ONTO ONE SPARE", "band")
f.node(50, 100, 160, 84, "failed drive", "16 TB", "box-hl", "80,000 fragments")
f.path("M214,142 H296", "ln-hl")
f.node(300, 100, 160, 84, "one spare", "150 MB/s", "box-hl", "of writes")
f.text(255, 262, "16 TB / 150 MB/s", "", 16, None, "middle")
f.text(255, 306, "about 30 hours", "hlt", 24, 600, "middle")
f.text(255, 350, "The spare's write speed is the limit.", "muted", 14, anchor="middle")
f.rect(510, 20, 670, 430, "panel", 12)
f.text(530, 54, "SPREAD THE REPAIR", "band")
for side, (bx, lab, sub) in enumerate([(540, "read 80 TB", "five fragments each"), (930, "write 16 TB", "one fragment each")]):
    for r in range(4):
        for c in range(7):
            f.rect(bx + c * 31, 84 + r * 31, 25, 25, "cell-new" if side == 0 else "cell-ok", 4)
    f.text(bx + 105, 230, lab, "", 15, 600, "middle")
    f.text(bx + 105, 250, sub, "muted", 13, anchor="middle")
f.path("M764,144 H922", "ln-new")
f.text(843, 130, "rebuild", "newt", 14, 600, "middle")
f.text(843, 168, "80,000 fragments", "muted", 13, anchor="middle")
f.text(845, 300, "96 TB / (5,000 drives × 10 MB/s)", "", 16, None, "middle")
f.text(845, 344, "about 32 minutes", "okt", 24, 600, "middle")
f.text(845, 386, "About 5,000 drives share all the reads and writes.", "muted", 14, anchor="middle")
f.text(845, 410, "Each square stands for many of them, and a drive can do both.", "muted", 14, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 11
f = Fig("11-multipart.svg", 1200, 560,
        "Upload up9 sends 50 parts of 100 MB in parallel. Each gets a part row. Completion adds v1 and marks up9 complete in one transaction")
f.text(40, 36, "CLIENT", "band")
f.rect(40, 50, 250, 300, "box")
f.text(165, 80, "u42/concert.mp4", "", 15, 600, "middle")
f.text(165, 102, "5 GB, 50 parts of 100 MB", "muted", 13, anchor="middle")
parts = ["part 1", "part 2", "part 3", "...", "part 50"]
for i, n in enumerate(parts):
    f.rect(70, 118 + i * 44, 190, 34, "cell-new" if n != "..." else "cell", 5)
    f.text(165, 140 + i * 44, n, "", 14, 600 if n != "..." else None, "middle")
f.text(450, 36, "UPLOAD AND PART ROWS", "band")
f.rect(450, 50, 310, 46, "cell", 5)
f.mono(466, 79, "up9: open", "", 14, 600)
f.path("M292,73 H446", "ln")
f.step(340, 73, 1)
f.text(359, 64, "create", "muted", 13)
rows = ["up9, 1 -> x8101", "up9, 2 -> x8102", "up9, 3 -> x8103", "...", "up9, 50 -> x8150"]
for i, r in enumerate(rows):
    y = 118 + i * 44
    f.rect(450, y, 310, 34, "cell-new" if r != "..." else "cell", 5)
    f.mono(466, y + 22, r, "", 14)
    if r != "...":
        f.path(f"M262,{y + 17} H446", "ln-new")
f.step(370, 157, 2)
f.text(605, 352, "Parts are sent in parallel. Retry only the one that fails.", "newt", 13, 600, "middle")
f.path("M165,352 V466 H296", "ln")
f.step(165, 396, 3)
f.text(186, 392, "complete", "", 14, 600)
f.text(186, 412, "with 50 ETags", "muted", 13)
f.rect(300, 410, 860, 130, "box-ok", 10)
f.step(326, 438, 4)
f.text(346, 443, "ONE TRANSACTION IN ONE INDEX PARTITION", "band")
for i, (a, b) in enumerate([("check up9 and parts", "still open and unchanged"), ("add object row v1", "points to the part list"),
                            ("mark up9 complete", "save its result")]):
    f.node(325 + i * 278, 460, 254, 64, a, b, "box")
f.path("M605,364 V406", "ln-ok")
f.text(850, 36, "AFTER THE COMMIT", "band")
f.rect(850, 50, 310, 152, "box-ok")
f.mono(868, 82, "u42/concert.mp4, v1", "", 14, 600)
f.text(868, 110, "50 locations, stored in the row", "muted", 13)
f.text(868, 130, "or in a separate manifest record", "muted", 13)
f.mono(868, 162, "up9: complete", "okt", 14, 600)
f.text(868, 186, "the video is visible now", "okt", 13, 600)
f.path("M1005,406 V206", "ln-ok")
f.save()

# ---------------------------------------------------------------- figure 12
f = Fig("12-hot-range.svg", 1200, 450,
        "Splitting evenly spread keys gives each half 3,000 writes per second; splitting a time-ordered range leaves all 6,000 on the later half")


def split_panel(x, title, rng, halves, good):
    f.rect(x, 20, 570, 400, "panel", 12)
    f.text(x + 20, 54, title, "band")
    f.text(x + 30, 94, "before", "muted", 14)
    f.rect(x + 110, 72, 430, 70, "cell-hl", 6)
    f.mono(x + 325, 102, rng, "", 14, 600, "middle")
    f.text(x + 325, 126, "6,000 writes/s", "hlt", 14, 600, "middle")
    f.path(f"M{x + 325},146 V206", "ln")
    f.text(x + 340, 182, "split", "", 14, 600)
    f.text(x + 30, 234, "after", "muted", 14)
    for i, (r, w) in enumerate(halves):
        hot = w == "6,000 writes/s"
        hx = x + 110 + i * 220
        f.rect(hx, 212, 210, 84, "cell-hl" if hot else ("cell-ok" if good else "cell"), 6)
        f.mono(hx + 105, 246, r, "", 13, 600, "middle")
        f.text(hx + 105, 274, w, "hlt" if hot else ("okt" if good else "muted"), 14, 600, "middle")


split_panel(20, "KEYS SPREAD ACROSS THE RANGE", "u1... to u9...",
            [("u1... to u5...", "3,000 writes/s"), ("u5... to u9...", "3,000 writes/s")], True)
split_panel(610, "KEYS START WITH THE TIME", "17:00 to the end",
            [("17:00 to 17:30", "0 writes/s"), ("17:30 to the end", "6,000 writes/s")], False)
f.text(305, 346, "Both halves handle new writes.", "okt", 15, 600, "middle")
f.text(305, 372, "Each is under 3,500 writes a second.", "muted", 14, anchor="middle")
f.text(895, 346, "All the new keys are still in the last range.", "hlt", 15, 600, "middle")
f.text(895, 372, "Hash prefixes would spread them out.", "muted", 14, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 13
f = Fig("13-gc-race.svg", 1200, 560,
        "Without a deadline, garbage collection deletes a record at 10:05 and the PUT commits at 10:07. With it, commits end at 16:00 and checks start at 10:00 the next day")
f.rect(20, 20, 1160, 230, "panel", 12)
f.text(40, 54, "WITHOUT A COMMIT DEADLINE", "band")
f.path("M80,140 H1140", "ln-grey")
ev = [(160, "10:00", "PUT saves the bytes", "", "cell-new"), (480, "10:05", "GC finds no row", "deletes the bytes", "cell-hl"),
      (800, "10:07", "PUT adds its row", "", "cell-new")]
for x, t, a, b, cls in ev:
    f.path(f"M{x},132 V148", "ln", False)
    f.mono(x, 124, t, "", 14, 600, "middle")
    f.rect(x - 110, 160, 220, 62 if b else 40, cls, 6)
    f.text(x, 185, a, "", 14, 600, "middle")
    if b:
        f.text(x, 208, b, "hlt", 13, 600, "middle")
f.text(935, 178, "The new row points", "hlt", 14, 600)
f.text(935, 200, "to missing bytes.", "hlt", 14, 600)
f.rect(20, 270, 1160, 270, "panel", 12)
f.text(40, 304, "WITH A 6-HOUR COMMIT DEADLINE AND A 24-HOUR WAIT", "band")
x0, x6, x24, x1 = 120, 370, 900, 1140
f.rect(x0, 366, x6 - x0, 46, "cell-ok", 0)
f.text((x0 + x6) / 2, 394, "a row can be added", "", 14, 600, "middle")
f.rect(x6, 366, x24 - x6, 46, "cell", 0)
f.text((x6 + x24) / 2, 394, "no new reference is allowed, and GC still waits", "", 14, 600, "middle")
f.rect(x24, 366, x1 - x24, 46, "cell-new", 0)
f.text((x24 + x1) / 2, 394, "GC can check for a row", "", 14, 600, "middle")
for x, t, s in [(x0, "10:00", "bytes saved"), (x6, "16:00", "6 hours later"), (x24, "10:00 the next day", "24 hours later")]:
    f.path(f"M{x},356 V422", "ln", False)
    f.mono(x, 346, t, "", 14, 600, "middle")
    f.text(x, 442, s, "muted", 13, anchor="middle")
f.text(600, 486, "The 18 hours between the limits allows for clock differences.", "", 14, None, "middle")
f.text(600, 512, "After the 24-hour check, no new row can point to these bytes.", "okt", 15, 600, "middle")
f.save()

# ---------------------------------------------------------------- figure 14
f = Fig("14-lifecycle.svg", 1200, 460,
        "A backup moves from Standard to Standard-IA after 30 days and to Deep Archive after 120, then expires after 730. Each move writes to a new extent and updates the row")
f.text(40, 36, "db-2026-11-30.tar, VERSION v1", "band")
xs = [60, 300, 600, 1110]
for (xa, xb, name, sub, cls) in [(xs[0], xs[1], "Standard", "first 30 days", "cell-new"),
                                 (xs[1], xs[2], "Standard-IA", "90 days", "cell"),
                                 (xs[2], xs[3], "Deep Archive", "610 days, restore before reading", "cell")]:
    f.rect(xa, 76, xb - xa, 74, cls, 0)
    f.text((xa + xb) / 2, 108, name, "", 16, 600, "middle")
    f.text((xa + xb) / 2, 132, sub, "muted", 13, anchor="middle")
for x, t in zip(xs, ["day 0", "day 30", "day 120", "day 730"]):
    f.path(f"M{x},68 V160", "ln", False)
    f.mono(x, 182, t, "", 14, 600, "middle")
f.text(1110, 204, "expire", "hlt", 14, 600, "middle")
f.text(600, 222, "Not to scale. The key and version ID don't change.", "muted", 13, anchor="middle")
f.text(40, 270, "EACH MOVE", "band")
steps = [("copy the bytes", "to extents in the new class"), ("verify the copy", "before changing the row"),
         ("change the location", "only if the row is unchanged"), ("clean up later", "after the safety checks")]
for i, (a, b) in enumerate(steps):
    x = 40 + i * 290
    f.node(x, 290, 250, 84, a, b, "box-ok" if i == 2 else "box")
    f.step(x + 20, 290, i + 1)
    if i < 3:
        f.path(f"M{x + 252},332 H{x + 286}", "ln-grey")
f.text(600, 420, "If the object changes first, step 3 fails and the new copy isn't used.", "muted", 14, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 15
f = Fig("15-cross-region.svg", 1200, 540,
        "Region A commits v1 and its change event together. A worker copies and verifies the bytes, and region B commits the same version ID")
f.rect(20, 20, 490, 310, "panel", 12)
f.text(40, 52, "REGION A, ACCEPTS WRITES", "band")
f.node(50, 80, 120, 70, "client", "PUT v1")
f.path("M172,104 H236", "ln")
f.path("M236,132 H174", "ln-ok")
f.text(205, 152, "200", "okt", 13, 600, "middle")
f.rect(240, 70, 250, 140, "box-ink", 8)
f.step(262, 92, 1)
f.text(282, 97, "one index transaction", "", 14, 600)
f.rect(260, 112, 210, 38, "cell-new", 5)
f.text(365, 136, "object row v1", "", 14, anchor="middle")
f.rect(260, 158, 210, 38, "cell-new", 5)
f.text(365, 182, "change event for v1", "", 14, anchor="middle")
f.node(240, 248, 250, 60, "storage nodes", "bytes of v1")
f.node(545, 150, 120, 100, "worker", "copy and", "box-new", "verify bytes")
f.step(605, 138, 2)
f.path("M472,177 H541", "ln-grey")
f.path("M492,278 C520,278 516,230 541,230", "ln-new")
f.rect(700, 20, 480, 310, "panel", 12)
f.text(720, 52, "REGION B, REPLICA", "band")
f.node(740, 80, 250, 84, "object row v1", "same version ID", "box-ok", "same source order")
f.step(740, 80, 3)
f.node(740, 248, 250, 60, "storage nodes", "verified copy of v1", "box-ok")
f.path("M667,230 C706,230 700,278 736,278", "ln-new")
f.path("M865,246 V168", "ln-ok")
f.text(880, 214, "commit after the bytes are saved", "okt", 13, 600)
f.text(40, 374, "REPLICATION LAG", "band")
f.path("M80,430 H1140", "ln-grey")
f.rect(260, 412, 540, 36, "cell-hl", 4)
f.text(530, 435, "only region A has v1", "", 14, 600, "middle")
for x, t in [(260, "A commits v1"), (800, "B commits v1")]:
    f.path(f"M{x},404 V456", "ln", False)
    f.text(x, 478, t, "", 14, 600, "middle")
f.text(970, 416, "both regions have v1", "okt", 14, 600, "middle")
f.text(600, 518, "If region A is lost during this time, region B doesn't have v1.", "hlt", 14, 600, "middle")
f.save()

# ---------------------------------------------------------------- figure 16
f = Fig("16-growth.svg", 1200, 520,
        "Four stages: one server; three replicas; packed extents with a range-partitioned index; independent cells with 5+4")
stages = [
    ("1", "One server", "10,000 photos, 20 GB", [("database", "object rows"), ("files", "one per photo")],
     "Main risk", "one drive holds it all"),
    ("2", "Three copies", "10 million photos, 20 TB", [("database + replica", "object rows"), ("3 storage servers", "checked file copies")],
     "Adds", "copies, checks and repair"),
    ("3", "Extents and ranges", "1 billion photos, 2 PB", [("index ranges", "3 Raft replicas each"), ("1 GB extents", "3 copies, then 5+4")],
     "Adds", "packing, 5+4 and compaction"),
    ("4", "Cells and regions", "1 trillion objects, 1 EB", [("50,000 index ranges", "location per version"), ("20 storage cells", "separate extent maps")],
     "Adds", "smaller failures, region B"),
]
for i, (n, name, size, boxes, lab, gain) in enumerate(stages):
    x = 20 + i * 295
    f.rect(x, 20, 275, 420, "panel", 12)
    f.step(x + 28, 50, n)
    f.text(x + 48, 55, name, "", 16, 600)
    f.text(x + 20, 86, size, "muted", 13)
    for j, (a, b) in enumerate(boxes):
        f.node(x + 25, 110 + j * 120, 225, 90, a, b, "box-ink" if j == 0 else "box-new")
    f.path(f"M{x + 137},202 V226", "ln-grey")
    f.text(x + 20, 362, lab, "muted", 13)
    f.text(x + 20, 388, gain, "okt" if i else "hlt", 15, 600)
    if i < 3:
        f.path(f"M{x + 276},230 H{x + 293}", "ln-grey")
f.text(600, 486, "The client keeps using the same object keys and version IDs as the storage underneath changes.", "muted", 14, anchor="middle")
f.save()
