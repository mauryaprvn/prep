"""Figures for markdown/system-design/04-storage/03-lsm-trees.md, sections 1-3, 7 and 8.

Sections 4 to 6 use figures exported from the HTML prototype; these use the
same classes and colours: grey for parts from earlier sections, blue for parts
the section adds, orange for the highlighted path or a cost, green for a good
outcome.

Usage: python3 scripts/lsm-trees-figures.py markdown/system-design/04-storage/assets/lsm-trees
"""
import html
import os
import sys

OUT = sys.argv[1]
os.makedirs(OUT, exist_ok=True)

STYLE = """
  text { font-family: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; fill: #1f2933; white-space: pre; }
  .mono { font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; }
  .muted { fill: #5b6573; }
  .okt { fill: #2f8a4a; }
  .hlt { fill: #c8741f; }
  .newt { fill: #3b6fd8; }
  .f-ram { fill: #f4f6fa; stroke: #d5dbe6; }
  .f-disk { fill: #f5f6f0; stroke: #d9dccf; }
  .band { font-size: 14px; font-weight: 600; letter-spacing: 1px; fill: #5b6573; }
  .box { fill: #ffffff; stroke: #c9ced6; stroke-width: 1.5; }
  .box-ink { fill: #ffffff; stroke: #1f2933; stroke-width: 1.5; }
  .box-new { fill: #ffffff; stroke: #3b6fd8; stroke-width: 2.5; }
  .box-hl { fill: #fdf3e7; stroke: #c8741f; stroke-width: 2; }
  .box-ok { fill: #e4f4e8; stroke: #2f8a4a; stroke-width: 2; }
  .ghost { fill: none; stroke: #5b6573; stroke-width: 1.5; stroke-dasharray: 6 5; }
  .cell { fill: #eef0f3; stroke: #c9ced6; }
  .cell-new { fill: #e3ecfb; stroke: #3b6fd8; stroke-width: 1.5; }
  .chk { fill: #eef0f3; stroke: #c8741f; stroke-width: 2.5; }
  .blk { fill: #e3ecfb; stroke: #3b6fd8; stroke-width: 1.2; }
  .ln { stroke: #1f2933; stroke-width: 2; fill: none; }
  .ln-grey { stroke: #5b6573; stroke-width: 2; fill: none; }
  .ln-hl { stroke: #c8741f; stroke-width: 2.5; fill: none; }
  .ln-dash { stroke: #5b6573; stroke-width: 1.5; fill: none; stroke-dasharray: 6 5; }
  .axis { stroke: #c9ced6; stroke-width: 1.5; fill: none; }
  .head { fill: #1f2933; }
  .head-mute { fill: #5b6573; }
  .head-hl { fill: #c8741f; }
  .dot { fill: #1f2933; }
  .dot-t { fill: #ffffff; font-size: 14px; font-weight: 700; }
"""

DEFS = """  <defs>
    <marker id="h" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto"><path class="head" d="M0,0 L10,5 L0,10 z"/></marker>
    <marker id="hm" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto"><path class="head-mute" d="M0,0 L10,5 L0,10 z"/></marker>
    <marker id="ho" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto"><path class="head-hl" d="M0,0 L10,5 L0,10 z"/></marker>
  </defs>"""

HEADS = {"ln": "h", "ln-grey": "hm", "ln-dash": "hm", "ln-hl": "ho"}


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

    def path(self, d, cls="ln", arrow=True):
        m = f' marker-end="url(#{HEADS[cls]})"' if arrow and cls in HEADS else ""
        self.el.append(f'<path class="{cls}" d="{d}"{m}/>')

    def step(self, cx, cy, n):
        self.el.append(f'<circle class="dot" cx="{cx}" cy="{cy}" r="12"/>')
        self.text(cx, cy + 5, str(n), "dot-t", 14, anchor="middle")

    def legend(self, x, y, old="from section 3", new="new here"):
        self.rect(x, y, 26, 18, "box", 4)
        self.text(x + 36, y + 15, old, "muted")
        self.rect(x, y + 32, 26, 18, "box-new", 4)
        self.text(x + 36, y + 47, new)

    def save(self):
        body = "\n".join(self.el)
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" '
               f'height="{self.h}" role="img" aria-label="{html.escape(self.label)}" xml:space="preserve">\n'
               f"<style>{STYLE}</style>\n{DEFS}\n"
               f'<rect width="{self.w}" height="{self.h}" fill="#ffffff"/>\n{body}\n</svg>\n')
        with open(os.path.join(OUT, self.name), "w", encoding="utf-8") as f:
            f.write(svg)
        print(self.name)


# ---------------------------------------------------------------- section 1
f = Fig("01-architecture.svg", 1200, 690,
        "The finished LSM tree: WAL and memtables, levels L0 to L6, the MANIFEST, and the order a GET checks them")
f.rect(240, 30, 940, 180, "f-ram", 14)
f.text(1162, 56, "RAM · LOST ON CRASH", "band", 14, anchor="end")
f.rect(240, 240, 940, 380, "f-disk", 14)
f.text(1162, 266, "DISK · SURVIVES CRASH", "band", 14, anchor="end")

f.rect(30, 95, 170, 90, "box-ink", 10)
f.text(115, 130, "Client", "", 18, 600, "middle")
f.text(115, 158, "PUT · GET · DELETE", "muted", 14, anchor="middle")

f.rect(270, 75, 270, 110, "box", 10)
f.text(290, 104, "Active memtable", "", 18, 600)
f.text(290, 132, "sorted skiplist, 64 MB", "muted")
f.text(290, 158, "takes every write", "muted")
f.rect(630, 75, 270, 110, "box", 10)
f.text(650, 104, "Immutable memtable", "", 18, 600)
f.text(650, 132, "full, read only", "muted")
f.text(650, 158, "being flushed", "muted")
f.path("M540,130 H624", "ln-grey")
f.text(582, 120, "seal", "muted", 14, anchor="middle")

f.rect(270, 270, 270, 70, "box", 10)
f.text(290, 299, "WAL", "", 17, 600)
f.text(290, 324, "append, fsync per write group", "muted", 14)
f.rect(630, 270, 270, 70, "box", 10)
f.text(650, 299, "MANIFEST", "", 17, 600)
f.text(650, 324, "which files are live, per level", "muted", 14)
f.path("M200,125 H264", "ln")
f.path("M115,185 V305 H264", "ln")
f.path("M765,185 V230 H1010 V372", "ln-grey")
f.text(1022, 226, "flush", "muted", 14)

# levels
x0, x1 = 330, 1060
f.text(262, 392, "L0", "", 17, 600)
for i, (a, b) in enumerate([(20, 900), (0, 880), (40, 930), (10, 910)]):
    f.rect(x0 + a * (x1 - x0) / 1000, 372 + i * 15, (b - a) * (x1 - x0) / 1000, 11, "cell", 3)
f.text(1078, 392, "4 files,", "muted", 14)
f.text(1078, 411, "ranges overlap", "muted", 14)
f.text(262, 460, "L1", "", 17, 600)
for i in range(4):
    f.rect(x0 + i * (x1 - x0) / 4 + 2, 440, (x1 - x0) / 4 - 4, 30, "cell", 4)
f.text(1078, 460, "256 MB", "muted", 14)
f.text(262, 510, "L2", "", 17, 600)
for i in range(10):
    f.rect(x0 + i * (x1 - x0) / 10 + 2, 490, (x1 - x0) / 10 - 4, 30, "cell", 4)
f.text(1078, 510, "2.56 GB", "muted", 14)
f.text(695, 548, "⋮", "muted", 18, anchor="middle")
f.text(262, 580, "L6", "", 17, 600)
for i in range(30):
    f.rect(x0 + i * (x1 - x0) / 30 + 1, 560, (x1 - x0) / 30 - 2, 30, "cell", 3)
f.text(1078, 572, "last level,", "muted", 14)
f.text(1078, 591, "~90% of data", "muted", 14)
f.path("M215,380 V585", "ln-grey")
f.text(30, 470, "compaction", "", 15, 600)
f.text(30, 492, "merges files", "muted", 14)
f.text(30, 512, "one level down", "muted", 14)

f.step(527, 88, 1)
f.step(887, 88, 2)
f.step(306, 386, 3)
f.step(306, 455, 4)
f.text(30, 660, "GET order: 1 active memtable, 2 immutable memtable, 3 every L0 file, newest first, "
       "4 one file per level from L1 down. The first record found wins.", "", 15)
f.save()

# ---------------------------------------------------------------- section 2
f = Fig("02-append-log.svg", 1200, 300,
        "An append-only log: PUT appends at the end; GET user:42 scans back from the end to offset 2")
recs = ["PUT user:42=a", "PUT user:13=b", "PUT user:42=c", "PUT user:88=d",
        "DEL user:13", "PUT user:61=e", "PUT user:07=f"]
w, gap, x = 134, 8, 30
for i, r in enumerate(recs):
    cx = x + i * (w + gap)
    f.text(cx + 4, 92, str(i), "mono muted", 14)
    cls = "box-ok" if i == 2 else ("chk" if i > 2 else "box")
    f.rect(cx, 102, w, 56, cls, 6)
    f.text(cx + w / 2, 136, r, "mono", 14, anchor="middle")
cx = x + 7 * (w + gap)
f.rect(cx, 102, w, 56, "ghost", 6)
f.text(cx + w / 2, 136, "next append", "muted", 14, anchor="middle")
f.path(f"M{cx + w / 2},40 V96", "ln")
f.text(cx + w / 2, 32, "PUT user:57=g", "mono", 14, anchor="middle")
f.text(30, 40, "one log file, offsets 0 to 6", "muted", 15)
start = x + 6 * (w + gap) + w / 2
end = x + 2 * (w + gap) + w / 2
f.path(f"M{start},196 H{end + 6}", "ln-hl")
f.text(start, 226, "GET user:42 reads offsets 6, 5, 4, 3, 2", "hlt", 15, 600, "end")
f.text(start, 248, "and stops at the first user:42 it meets", "muted", 15, anchor="end")
f.text(end - 40, 196, "newest user:42", "okt", 15, 600, "end")
f.text(end - 40, 218, "returns c", "muted", 15, anchor="end")
f.save()

# ---------------------------------------------------------------- section 3: write path
f = Fig("03-wal-and-memtable.svg", 1200, 470,
        "PUT user:42: append to WAL 7 and fsync, insert into the sorted memtable, then acknowledge; a GET searches only the memtable")
f.rect(240, 30, 940, 170, "f-ram", 14)
f.text(1162, 56, "RAM · LOST ON CRASH", "band", 14, anchor="end")
f.rect(240, 230, 940, 170, "f-disk", 14)
f.text(1162, 256, "DISK · SURVIVES CRASH", "band", 14, anchor="end")

f.rect(30, 160, 170, 100, "box-ink", 10)
f.text(115, 197, "Client", "", 18, 600, "middle")
f.text(115, 226, "PUT user:42", "mono", 15, anchor="middle")

f.rect(330, 70, 470, 110, "box-new", 10)
f.text(350, 99, "Memtable", "", 18, 600)
for i, k in enumerate(["user:07", "user:42", "user:88"]):
    f.rect(350 + i * 96, 114, 88, 40, "cell", 5)
    f.text(394 + i * 96, 140, k, "mono", 14, anchor="middle")
f.text(650, 140, "sorted by key", "muted", 15)

f.rect(330, 270, 600, 110, "box", 10)
f.text(350, 299, "WAL 7", "muted", 18, 600)
f.text(430, 299, "the log from section 2, in arrival order", "muted", 15)
for i, r in enumerate(["seq 900 PUT user:42", "seq 901 PUT user:88", "seq 902 PUT user:07"]):
    f.rect(350 + i * 190, 316, 182, 40, "cell", 5)
    f.text(441 + i * 190, 342, r, "mono", 14, anchor="middle")

f.path("M200,230 H270 V336 H324", "ln")
f.step(270, 290, 1)
f.step(905, 296, 2)
f.text(890, 301, "fsync", "", 15, 600, "end")
f.path("M200,190 H270 V125 H324", "ln")
f.step(270, 160, 3)
f.step(30, 145, 4)
f.text(50, 150, "ack after 3", "muted", 14)
f.text(840, 105, "GET user:42", "mono", 15)
f.text(840, 128, "searches the memtable", "muted", 15)
f.text(840, 150, "and never reads the WAL", "muted", 15)
f.legend(30, 410, "from section 2")
f.save()

# ---------------------------------------------------------------- section 3: group commit
f = Fig("03b-group-commit.svg", 1200, 330,
        "Group commit: three writers share one WAL write and one fsync")
for i, (wr, k) in enumerate([("A", "PUT user:42"), ("B", "PUT user:88"), ("C", "PUT user:07")]):
    y = 40 + i * 80
    f.rect(30, y, 180, 56, "box", 8)
    f.text(46, y + 24, f"writer {wr}", "", 15, 600)
    f.text(46, y + 45, k, "mono muted", 14)
    f.path(f"M210,{y + 28} C240,{y + 28} 240,148 266,148", "ln-grey")
f.rect(272, 108, 170, 80, "box-ink", 8)
f.text(357, 140, "write group", "", 16, 600, "middle")
f.text(357, 166, "leader: A", "muted", 14, anchor="middle")
f.path("M442,148 H500", "ln")
f.step(471, 124, 1)
f.rect(506, 60, 300, 176, "box", 10)
f.text(526, 88, "WAL 7: one write()", "", 16, 600)
for i, r in enumerate(["seq 900 PUT user:42", "seq 901 PUT user:88", "seq 902 PUT user:07"]):
    f.rect(526, 102 + i * 42, 260, 34, "cell", 5)
    f.text(540, 125 + i * 42, r, "mono", 14)
f.path("M806,148 H864", "ln")
f.step(835, 124, 2)
f.rect(870, 108, 130, 80, "box-hl", 8)
f.text(935, 141, "fsync", "hlt", 17, 600, "middle")
f.text(935, 166, "once", "hlt", 15, anchor="middle")
f.path("M1000,148 H1054", "ln")
f.step(1027, 124, 3)
f.rect(1060, 108, 115, 80, "box", 8)
f.text(1117, 141, "memtable", "", 15, 600, "middle")
f.text(1117, 166, "3 inserts", "muted", 14, anchor="middle")
f.text(1117, 216, "ack A, B, C", "", 15, 600, "middle")
f.text(30, 300, "Writers that arrive while an fsync runs queue up. The first in the queue leads the next group.",
       "muted", 15)
f.save()

# ---------------------------------------------------------------- section 3: skiplist
f = Fig("04-skiplist.svg", 1200, 380, "Searching a skiplist for 38")
levels_y = {3: 60, 2: 120, 1: 180, 0: 240}
cols = {"H": 150, 3: 265, 7: 360, 12: 455, 19: 550, 25: 645, 31: 740, 38: 835, 44: 930, 50: 1025}
height = {3: 0, 7: 1, 12: 0, 19: 2, 25: 0, 31: 1, 38: 0, 44: 3, 50: 0, "H": 3}
path_nodes = {("H", 3), ("H", 2), (19, 2), (19, 1), (31, 1), (31, 0)}
for lvl, y in levels_y.items():
    f.text(30, y + 6, f"level {lvl}", "", 15, 600)
    row = [k for k in cols if height[k] >= lvl]
    for a, b in zip(row, row[1:]):
        on = (a, lvl) in path_nodes and (b, lvl) in path_nodes
        f.path(f"M{cols[a] + 28},{y} H{cols[b] - 32}", "ln-hl" if on else "ln-grey")
    last = row[-1]
    f.path(f"M{cols[last] + 28},{y} H{1120}", "ln-grey")
    f.text(1130, y + 5, "NIL", "mono muted", 14)
    for k in row:
        if k == "H":
            cls = "chk" if ("H", lvl) in path_nodes else "cell"
            f.rect(cols[k] - 28, y - 18, 56, 36, cls, 6)
            continue
        cls = "box-ok" if k == 38 else ("chk" if (k, lvl) in path_nodes else "box-ink")
        f.rect(cols[k] - 28, y - 18, 56, 36, cls, 6)
        f.text(cols[k], y + 5, str(k), "mono", 14, anchor="middle")
f.text(cols["H"], 284, "HEAD", "mono muted", 14, anchor="middle")
for x, y1, y2 in [(cols["H"], 78, 102), (cols[19], 138, 162), (cols[31], 198, 222)]:
    f.path(f"M{x},{y1} V{y2 - 2}", "ln-hl")
f.path(f"M{cols[31] + 28},240 H{cols[38] - 32}", "ln-hl")
f.text(30, 330, "compares:  44 > 38 down   19 < 38 right   44 > 38 down   31 < 38 right   44 > 38 down   38 found",
       "mono", 14)
f.text(30, 358, "Each node gets a random height. The search moves right while the next key is smaller, "
       "and drops a level otherwise.", "muted", 15)
f.save()

# ---------------------------------------------------------------- section 7: tombstones
f = Fig("10-tombstones.svg", 1200, 490,
        "Deleting user:42: the tombstone hides seq 900 and seq 120; compaction drops seq 900 first and the rest at the last level")
cols3 = [(30, 1, "After DELETE user:42"), (420, 2, "Flush, compaction into L1"), (810, 3, "Compaction into L2, the last level")]
rows = ["memtable", "L1", "L2 (last)"]
cells = [
    [("cell-new", "DEL  seq 1500", ""), ("box", "PUT  seq 900", ""), ("box", "PUT  seq 120", "")],
    [("ghost", "no user:42 record", "muted"), ("cell-new", "DEL  seq 1500", ""), ("box", "PUT  seq 120", "")],
    [("ghost", "no user:42 record", "muted"), ("ghost", "no user:42 record", "muted"), ("ghost", "no user:42 record", "muted")],
]
notes = [["GET finds the DEL first:", "not found."],
         ["seq 900 dropped. DEL stays,", "because L2 still holds seq 120."],
         ["DEL and seq 120 dropped:", "nothing below, no snapshot needs them."]]
for c, (x, n, title) in enumerate(cols3):
    f.rect(x, 30, 360, 300, "f-ram", 12)
    f.step(x + 28, 62, n)
    f.text(x + 50, 68, title, "", 16, 600)
    for r, label in enumerate(rows):
        y = 100 + r * 66
        f.text(x + 20, y + 28, label, "", 15, 600)
        cls, s, tcls = cells[c][r]
        f.rect(x + 130, y, 210, 44, cls, 6)
        f.text(x + 235, y + 28, s, "mono " + tcls if tcls else "mono", 14, anchor="middle")
    f.text(x + 20, 304, notes[c][0], "", 15)
    f.text(x + 20, 324, notes[c][1], "muted", 15)
f.path("M390,180 H414", "ln")
f.path("M780,180 H804", "ln")
f.rect(30, 350, 1140, 60, "box-hl", 10)
f.text(600, 376, "If step 2 had dropped the tombstone, the next GET would find seq 120 in L2: the deleted key comes back.",
       "hlt", 15, 600, "middle")
f.text(600, 398, "A snapshot taken before seq 1500 keeps seq 900, the version it sees, until the snapshot is released.",
       "muted", 15, anchor="middle")
f.legend(30, 422, "records from sections 3 to 6", "tombstone, new here")
f.save()

# ---------------------------------------------------------------- section 8: MANIFEST and recovery
f = Fig("11-manifest-recovery.svg", 1200, 560,
        "Restart: CURRENT names the MANIFEST, its edits give the live files, WAL 8 rebuilds the memtable, and an orphan file is deleted")
f.rect(30, 30, 300, 410, "f-disk", 12)
f.text(50, 60, "/db directory", "", 17, 600)
files = [("CURRENT", "box-new"), ("MANIFEST-000006", "box-new"), ("000001.sst", "box"), ("000002.sst", "box"),
         ("000003.sst", "box"), ("000004.sst", "box"), ("000005.sst", "box-hl"), ("000008.log", "box")]
for i, (name, cls) in enumerate(files):
    y = 78 + i * 44
    f.rect(50, y, 170, 34, cls, 6)
    f.text(64, y + 23, name, "mono hlt" if cls == "box-hl" else "mono", 14)
f.step(242, 78 + 6 * 44 + 17, 4)
f.text(260, 78 + 6 * 44 + 12, "no edit", "hlt", 14, 600)
f.text(260, 78 + 6 * 44 + 30, "lists it", "hlt", 14, 600)

f.rect(390, 30, 400, 410, "box-new", 12)
f.text(410, 60, "MANIFEST-000006", "mono", 16, 600)
edits = [["snapshot of the Version:", "L1 000001.sst 000002.sst"],
         ["add L0 000003.sst", "log_number = 7"],
         ["add L0 000004.sst", "log_number = 8"]]
for i, e in enumerate(edits):
    y = 80 + i * 86
    f.rect(410, y, 360, 70, "cell", 6)
    f.text(426, y + 28, e[0], "mono", 14)
    f.text(426, y + 52, e[1], "mono", 14)
f.rect(410, 340, 360, 70, "ghost", 6)
f.text(426, 368, "compaction 000003 → 000005", "mono muted", 14)
f.text(426, 392, "crashed before its edit", "muted", 14)
f.path("M220,95 C300,95 300,62 384,62", "ln")
f.step(300, 78, 1)

f.rect(850, 30, 320, 180, "box-new", 12)
f.text(870, 60, "Version after replay", "", 17, 600)
for i, line in enumerate(["L0: 000003.sst 000004.sst", "L1: 000001.sst 000002.sst",
                          "log_number = 8"]):
    f.text(870, 94 + i * 28, line, "mono", 14)
f.text(870, 188, "the live files GETs and compaction use", "muted", 14)
f.path("M790,120 H844", "ln")
f.step(817, 96, 2)

f.rect(850, 250, 320, 130, "box", 12)
f.text(870, 280, "Memtable rebuilt", "", 17, 600)
f.text(870, 312, "replay 000008.log (WAL 8):", "mono", 14)
f.text(870, 336, "logs numbered ≥ log_number 8", "muted", 14)
f.text(870, 360, "DEL user:42 seq 1500", "mono", 14)
f.path("M220,407 C520,500 760,500 850,346", "ln")
f.step(560, 480, 3)
f.text(30, 530, "1 CURRENT names the MANIFEST.  2 Replay its edits into a Version.  3 Replay WAL files from log_number.  "
       "4 Delete files no edit lists.", "", 15)
f.legend(850, 400, "files from sections 3 to 6", "new here")
f.save()
