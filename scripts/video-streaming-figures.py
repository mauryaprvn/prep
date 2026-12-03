"""Figures for markdown/system-design/10-problems/05-video-streaming.md.

Uses the classes and colours of scripts/object-storage-figures.py: grey for
parts the reader already knows, blue for the part a figure adds or the active
path, orange for a loss, a failure or a cost, green for a good outcome.

Usage: python3 scripts/video-streaming-figures.py markdown/system-design/10-problems/assets/video-streaming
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
  .grid { stroke: #e6e9ef; stroke-width: 1; fill: none; }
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


# ---------------------------------------------------------------- figure 1
f = Fig("01-one-segment.svg", 1200, 560,
        "The video surf-video points to the HD package. The 720p playlist gives segment 40 as 1,902,000 bytes at byte 74,310,000, which is in 2 MB blocks 37 and 38")
f.text(40, 36, "DATABASE", "band")
f.rect(40, 50, 300, 120, "box-ink")
f.mono(60, 82, "surf-video", "", 16, 600)
f.text(60, 110, "current source: 1", "muted", 14)
f.mono(60, 144, "current package: HD", "newt", 14, 600)
f.path("M342,110 H426", "ln-new")
f.text(430, 36, "HD PACKAGE, 720p PLAYLIST", "band")
f.rect(430, 50, 730, 120, "box-new")
f.text(450, 82, "segment 40, 4:00 to 4:06", "", 15, 600)
f.mono(450, 114, "#EXT-X-BYTERANGE:1902000@74310000", "newt", 15, 600)
f.mono(450, 146, "../renditions/720p-<unique-id>.mp4", "", 14)
f.text(820, 114, "length 1,902,000, start 74,310,000", "muted", 14)
f.path("M600,172 V232", "ln-new")
f.text(616, 208, "bytes 74,310,000 to 76,211,999", "newt", 14, 600)
f.text(40, 262, "720p-<unique-id>.mp4, 187.5 MB, IN 2 MB BLOCKS ON THE EDGE", "band")
bw, x0 = 320, 120
for i in range(3):
    b = 36 + i
    hit = b in (37, 38)
    f.rect(x0 + i * bw, 284, bw, 64, "cell-new" if hit else "cell", 0)
    f.text(x0 + (i + 0.5) * bw, 322, f"block {b}", "", 15, 600, "middle")
for i in range(4):
    f.text(x0 + i * bw, 372, f"{(36 + i) * 2} MB", "muted", 13, anchor="middle")
px = lambda b: x0 + (b / 2e6 - 36) * bw
f.rect(round(px(74_310_000), 1), 292, round(px(76_212_000) - px(74_310_000), 1), 12, "box-ok", 3)
f.text(round((px(74_310_000) + px(76_212_000)) / 2, 1), 400, "segment 40", "okt", 14, 600, "middle")
f.text(40, 446, "SAME TIMES IN EVERY FILE", "band")
for j, (n, mb) in enumerate([("1080p", "3.75 MB"), ("720p", "1.875 MB"), ("480p", "900 KB"), ("360p", "525 KB"), ("240p", "225 KB"), ("audio", "96 KB")]):
    x = 40 + j * 188
    f.rect(x, 460, 176, 52, "cell-new" if n == "720p" else "cell", 5)
    f.text(x + 88, 482, n, "", 14, 600, "middle")
    f.text(x + 88, 502, f"average {mb}", "muted", 12, anchor="middle")
f.text(600, 542, "If both blocks are cached, the edge can serve the segment without contacting storage.", "muted", 14, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 2
f = Fig("02-architecture.svg", 1200, 800,
        "Uploads go to object storage, workers make packages, and the metadata database stores them. Players get tokens from the playback API and media from edges. Policy changes go to every edge")
f.text(40, 36, "UPLOAD AND ENCODE", "band")
f.node(40, 60, 170, 80, "Maya's app", "15 parts")
f.node(290, 60, 200, 80, "upload API", "metadata and URLs only", "box-new")
f.node(590, 60, 230, 80, "metadata database", "sources, jobs and packages", "box-ink")
f.node(930, 60, 230, 80, "scheduler", "assigns encoding tasks")
f.path("M212,88 H286", "ln-grey")
f.path("M286,114 H214", "ln-grey")
f.text(249, 78, "JSON", "muted", 13, anchor="middle")
f.text(249, 133, "URLs", "muted", 13, anchor="middle")
f.path("M390,142 V246", "ln-grey")
f.text(402, 188, "start and complete", "muted", 13)
f.text(402, 206, "the multipart upload", "muted", 13)
f.path("M492,100 H586", "ln-new")
f.text(540, 90, "save job", "newt", 13, 600, "middle")
f.path("M822,100 H926", "ln-grey")
f.text(874, 90, "event", "muted", 13, anchor="middle")
f.node(290, 250, 530, 90, "object storage", "originals, renditions and playlists", "box-ink")
f.path("M125,142 V295 H286", "ln-new")
f.text(140, 218, "PUT parts using", "newt", 13, 600)
f.text(140, 236, "presigned URLs", "newt", 13, 600)
f.node(930, 250, 230, 90, "workers and checks", "encode, assemble, check", "box-new", "and publish")
f.path("M1045,142 V246", "ln-grey")
f.text(1058, 200, "tasks", "muted", 13)
f.path("M926,282 H824", "ln-new")
f.path("M824,316 H926", "ln-grey")
f.text(874, 272, "write", "newt", 13, 600, "middle")
f.text(874, 338, "read", "muted", 13, anchor="middle")
f.path("M960,248 C930,196 860,190 792,144", "ln-new")
f.text(720, 214, "publish package", "newt", 13, 600)
f.text(40, 416, "PLAY", "band")
f.node(40, 440, 170, 90, "Omar's player", "chooses each segment")
f.node(290, 440, 200, 90, "edge sites", "check tokens, cache", "box-new", "2 MB blocks")
f.node(590, 440, 230, 90, "shields", "combine requests", "box-new", "for the same block")
f.path("M212,474 H286", "ln-new")
f.path("M286,500 H214", "ln-ok")
f.text(249, 464, "token", "newt", 13, 600, "middle")
f.text(249, 520, "video", "okt", 13, 600, "middle")
f.path("M492,485 H586", "ln-grey")
f.text(539, 475, "misses", "muted", 13, anchor="middle")
f.path("M705,438 V344", "ln-grey")
f.text(718, 424, "misses", "muted", 13)
f.node(290, 640, 200, 90, "playback API", "chooses a package", "box-new", "and signs a token")
f.path("M125,532 V685 H286", "ln-new")
f.text(140, 622, "start playback", "newt", 13, 600)
f.node(590, 640, 230, 90, "policy store", "access rules and blocks", "box-ink", "saved in 3 regions")
f.path("M492,685 H586", "ln-grey")
f.text(539, 675, "policy", "muted", 13, anchor="middle")
f.node(930, 440, 230, 90, "policy service", "sends ordered changes", "box", "to every edge")
f.path("M822,670 H1045 V534", "ln-hl")
f.text(930, 660, "policy log", "hlt", 13, 600, "middle")
f.path("M1045,438 V386 H390 V436", "ln-hl")
f.text(560, 376, "policy changes", "hlt", 13, 600, "middle")
f.text(600, 776, "The playback API also reads the current package from a copy of the metadata database.", "muted", 14, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 3
f = Fig("03-upload.svg", 1200, 1010,
        "POST /videos sends metadata only. The API starts the multipart upload and signs a URL for each part. The app sends parts straight to object storage, then the API completes the upload and saves the source and job")
APP, API, DB, S3 = 130, 450, 760, 1070
for x, name, sub_ in ((APP, "Maya's app", "has surf.mov"), (API, "upload API", "JSON only"), (DB, "metadata database", "videos, uploads, sources, jobs"), (S3, "object storage (S3)", "gets the file")):
    f.node(x - 105, 16, 210, 60, name, sub_, "box-ink")
    f.path(f"M{x},78 V962", "ln-dash", False)
groups = [(96, 238, "CREATE THE UPLOAD, METADATA ONLY", "panel"), (344, 116, "GET THE PART URLS", "panel"),
          (470, 128, "UPLOAD THE FILE", "cell-new"), (608, 350, "COMPLETE THE UPLOAD", "panel")]
bands = []
for y, h, name, cls in groups:
    bands.append(f'<rect class="{cls}" x="12" y="{y}" width="1176" height="{h}" rx="10"/>')
f.el = bands + f.el
for y, h, name, cls in groups:
    f.rect(20, y + 5, round(len(name) * 9.9 + 18), 22, "box", 5)
    f.text(28, y + 21, name, "band")


def msg(a, b, y, label, cls="ln-grey", tcls="", step=None, mono=False, weight=None):
    d = 4 if b > a else -4
    f.path(f"M{a + d},{y} H{b - d}", cls)
    mid = (a + b) / 2
    if abs(b - a) > 400:
        mid = (APP + API) / 2 if a == APP or b == APP else (DB + S3) / 2
    (f.mono if mono else f.text)(mid, y - 8, label, tcls, 13, weight, "middle")
    if step:
        f.step(a, y, step)


msg(APP, API, 146, "POST /videos {title, size}", step=1, mono=True)
msg(API, DB, 178, "save surf-video and vireo-upload-1", step=2)
msg(API, S3, 212, "CreateMultipartUpload", mono=True)
msg(S3, API, 246, "upload ID s3-upload-1", "ln-grey", "muted")
msg(API, DB, 280, "save s3-upload-1 with it")
msg(API, APP, 316, "201: video ID, vireo-upload-1, part size", "ln-grey", "muted")
msg(APP, API, 394, "POST /uploads/vireo-upload-1/parts", step=3, mono=True)
msg(API, APP, 436, "15 presigned URLs", "ln-ok", "okt", step=4, weight=600)
f.text(API + 22, 414, "signs each URL itself, without calling S3", "muted", 13)
msg(APP, S3, 528, "PUT 15 parts, 100 MB each", "ln-new", "newt", step=5, weight=600)
f.text((DB + S3) / 2, 520, "only these requests send the file", "newt", 13, 600, "middle")
msg(S3, APP, 568, "an ETag for each part", "ln-grey", "muted")
msg(APP, API, 660, "POST /uploads/vireo-upload-1/complete", step=6, mono=True)
f.text((APP + API) / 2, 680, "part numbers and ETags", "muted", 13, anchor="middle")
msg(API, DB, 696, "mark vireo-upload-1 completing", step=7)
msg(API, S3, 730, "ListParts", mono=True)
msg(S3, API, 764, "parts, sizes and ETags", "ln-grey", "muted")
msg(API, S3, 798, "CompleteMultipartUpload", mono=True)
msg(S3, API, 832, "object-version-1", "ln-grey", "muted")
msg(API, DB, 878, "check size, then one transaction", "ln-ok", "okt", step=8, weight=600)
f.text((API + DB) / 2, 898, "upload complete, source 1, job and event", "muted", 13, anchor="middle")
msg(API, APP, 936, "202 processing", "ln-ok", "okt", step=9, weight=600)
f.text(600, 990, "vireo-upload-1 is in Vireo's database. s3-upload-1 is in S3, and each presigned URL includes it with one part number.", "muted", 14, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 4
# Filled circles are markers explained by number in section 11.
f = Fig("04-chunks.svg", 1200, 790,
        "A first-pass task for chunk 7 covers 3:30 up to 4:00. Its worker reads one stored original, decodes from 3:27.4, and encodes a keyframe every two seconds in each of its three outputs. Each output contains segments 35 to 39. Assembly makes one file per rendition with segments 0 to 99")
LX, X0, X1 = 150, 176, 1160
f.text(LX, 54, "Stored original", "", 15, 600, "end")
f.text(LX, 72, "20 time ranges", "muted", 13, anchor="end")
cw = (X1 - X0) / 20
for i in range(20):
    f.rect(round(X0 + i * cw, 1), 36, round(cw, 1), 44, "cell-new" if i == 7 else "cell", 0)
    f.text(round(X0 + (i + .5) * cw, 1), 63, str(i), "", 14, 700 if i == 7 else None, "middle")
c7, c8 = round(X0 + 7 * cw, 1), round(X0 + 8 * cw, 1)
for x, lab, cls in ((X0, "0:00", "muted"), (c7, "3:30", "newt"), (c8, "4:00", "newt"), (X1, "10:00", "muted")):
    f.text(x, 100, lab, cls, 13, 600 if cls == "newt" else None, "middle")
f.step(X0 - 2, 32, 1)
f.mono(176, 125, "originals/surf-video/vireo-upload-1", "muted", 12)

GX, GW = 300, 600
sx = lambda sec: round(GX + (sec - 210) / 30 * GW, 1)
f.path(f"M{c7},108 L{sx(210)},166", "ln-dash", False)
f.path(f"M{c8},108 L{sx(240)},166", "ln-dash", False)
f.text(LX, 198, "Source read", "", 15, 600, "end")
f.rect(sx(207.4), 170, round(sx(210) - sx(207.4), 1), 46, "cell-hl", 0)
f.rect(sx(210), 170, GW, 46, "cell-new", 0)
f.text(round((sx(210) + sx(240)) / 2, 1), 198, "Pictures to encode", "", 15, 700, "middle")
f.text(sx(207.4), 160, "K 3:27.4", "hlt", 13, 600, "middle")
f.step(round((sx(207.4) + sx(210)) / 2, 1), 193, 3)
f.step(sx(210) + 24, 193, 4)
f.node(926, 134, 234, 84, "First-pass task", "source 1 · chunk 7 · 3:30 to 4:00",
       cls="box-new", sub2="480p · 360p · 240p")
f.step(1156, 136, 2)

for k in range(6):
    sec = 210 + 6 * k
    f.text(sx(sec), 248, f"{sec // 60}:{sec % 60:02d}", "muted", 13, 600, "middle")
    f.path(f"M{sx(sec)},256 V516", "ln-dash" if k in (0, 5) else "axis", False)
f.text(LX, 291, "keyframes", "", 15, 600, "end")
for i in range(15):
    x = sx(210 + 2 * i)
    f.rect(x + 2, 264, GW / 15 - 4, 44, "cell-new", 4)
    f.rect(x + 2, 264, 16, 44, "box-ok", 3)
    f.text(x + 10, 291, "K", "", 12, 700, "middle")
f.step(sx(240) + 4, 262, 5)
f.text(sx(240) + 24, 282, "K every 2 s = 60 frames", "", 14, 600)
f.text(sx(240) + 24, 306, "900 / 60 = 15 GOPs", "", 14, 600)
f.text(LX, 428, "Worker outputs", "", 15, 600, "end")
f.text(LX, 448, "segments inside each", "muted", 13, anchor="end")
for i in range(5):
    xa, xb = sx(210 + 6 * i) + 4, sx(216 + 6 * i) - 4
    f.path(f"M{xa},316 v8 H{xb} v-8", "ln-grey", False)
    f.text((xa + xb) / 2, 342, "3 GOPs", "muted", 13, 600, "middle")
for r, name in enumerate(["480p", "360p", "240p"]):
    y = 356 + r * 54
    f.text(GX - 14, y + 28, name, "", 14, 600, "end")
    for i in range(5):
        f.rect(sx(210 + 6 * i) + 2, y, GW / 5 - 4, 44, "cell-ok", 4)
        f.text(sx(213 + 6 * i), y + 28, str(35 + i), "", 15, 600, "middle")
f.step(sx(240) + 4, 354, 6)
f.text(sx(240) + 24, 400, "15 / 3 = 5 per rendition", "okt", 14, 700)
f.text(sx(240) + 24, 424, "first pass: 3 x 5 = 15", "muted", 14)
f.text(sx(240) + 24, 448, "HD pass: 2 x 5 = 10", "muted", 14)

f.path(f"M{sx(225)},520 V560", "ln")
f.node(sx(225) - 130, 564, 260, 50, "assembly", "all 20 chunks", "box-ink")
f.path(f"M{sx(225)},616 V650", "ln")
f.step(sx(225) + 130, 564, 7)
f.text(LX, 680, "one file per", "", 15, 600, "end")
f.text(LX, 700, "rendition", "", 15, 600, "end")
sw = (X1 - X0) / 100
for i in range(20):
    f.rect(round(X0 + i * 5 * sw, 1), 654, round(5 * sw, 1), 48, "cell", 0)
f.rect(round(X0 + 35 * sw, 1), 654, round(5 * sw, 1), 48, "cell-ok", 0)
for i in range(1, 100):
    if i % 5:
        f.path(f"M{round(X0 + i * sw, 1)},654 v48", "axis", False)
for i, lab in ((0, "0"), (35, "35"), (40, "40"), (99, "99")):
    f.text(round(X0 + (i + (.5 if i in (0, 99) else 0)) * sw, 1), 724, lab, "okt" if i in (35, 40) else "muted", 13, 600, "middle")
f.text(X0, 766, "key", "muted", 13, 600)
for x, cls, lab in ((220, "cell-hl", "decoded, then discarded"), (450, "cell-new", "chunk 7"), (590, "cell-ok", "segments from chunk 7"), (800, "cell", "other chunks or segments")):
    f.rect(x, 752, 26, 18, cls, 4)
    f.text(x + 34, 766, lab, "muted", 13)
f.text(1030, 766, "K = keyframe", "muted", 13, 600)
f.save()

# ---------------------------------------------------------------- figure 5
# Filled circles are markers explained by number in section 11. Boxes hold frame numbers.
f = Fig("05-keyframes.svg", 1200, 890,
        "Keyframes are set during encoding, and cases A and B happen during playback. Case A: 240p segment 40 starts with K1. Case B: its first keyframe is K37 at 4:01.2, and a 60-frame GOP crosses the segment boundary. Markers 1 to 11 are explained in the text")
W39, W40, BX = 58, 74, 440
x39 = lambda i: 178 + i * 62
x40 = lambda i: 458 + i * 79


def cells(y, labels, cls, xf, w):
    for i, lab in enumerate(labels):
        c = cls[i] if isinstance(cls, list) else cls
        if lab == "...":
            f.text(xf(i) + w / 2, y + 28, "...", "muted", 18, 600, "middle")
            continue
        f.rect(xf(i), y, w, 44, c, 5)
        f.text(xf(i) + w / 2, y + 28, lab, "", 15, 700 if lab[0] == "K" else None, "middle")


def needs(y, a, b, cls="ln-grey"):
    f.path(f"M{a},{y - 2} C{a},{y - 28} {b},{y - 28} {b},{y - 4}", cls)


def gop(x, w, y, label, cls="cell-new"):
    f.rect(x, y, w, 26, cls, 4)
    f.text(x + w / 2 + (40 if "24 +" in label else 0), y + 18, label, "", 13, 600, "middle")


END = x40(8) + W40
stages = [("Upload", "Maya's app", "box"), ("Encode", "workers", "box-ink"), ("Publish", "package", "box"), ("Play", "Omar's player", "box-ink")]
for i, (name, who, cls) in enumerate(stages):
    x = 20 + i * 300
    f.rect(x, 16, 260, 82, cls, 8)
    f.text(x + 130, 42, name, "", 16, 700, "middle")
    f.text(x + 130, 61, who, "muted", 13, anchor="middle")
    if i < 3:
        f.path(f"M{x + 262},57 H{x + 296}", "ln-grey")
f.text(150, 83, "surf.mov", "", 13, anchor="middle")
f.text(450, 83, "decode original, set keyframes", "", 13, anchor="middle")
f.text(750, 83, "playlists and files", "", 13, anchor="middle")
f.text(1050, 83, "download, decode, show", "", 13, anchor="middle")
f.step(322, 22, 1)
f.step(922, 22, 2)
f.path("M1050,100 V136 H600 V164", "ln")
f.text(825, 128, "A and B", "", 14, 700, "middle")
for p, (top, h, title) in enumerate([(170, 268, "A"), (452, 364, "B")]):
    f.rect(20, top, 1160, h, "panel", 12)
    f.text(44, top + 42, title, "", 26, 700)
    f.text(302, top + 44, "segment 39", "muted", 14, 600, "middle")
    f.text((x40(0) + END) / 2, top + 44, "segment 40", "muted", 14, 600, "middle")
    r1, r2 = top + 60, top + (150 if p == 0 else 190)
    g = r2 + (62 if p == 0 else 106)
    f.path(f"M{BX},{top + 34} V{g + 32}", "ln-dash", False)
    f.text(BX, top + 26, "4:00", "newt", 14, 700, "middle")
    f.text(150, r1 + 28, "1080p", "", 16, 600, "end")
    f.text(150, r2 + 28, "240p", "", 16, 600, "end")
    f.text(150, g + 18, "240p GOPs", "muted", 13, 600, "end")
    cells(r1, ["K121", "...", "179", "180"], "cell-ok", x39, W39)
    f.rect(x40(0), r1, END - x40(0), 44, "cell", 5)
    f.text((x40(0) + END) / 2, r1 + 28, "...", "muted", 18, 600, "middle")
    if p == 0:
        cells(r2, ["K121", "...", "179", "180"], "cell", x39, W39)
        cells(r2, ["K1", "2", "3", "...", "36", "37", "38", "39", "..."], "cell-ok", x40, W40)
        for i in (1, 2, 5, 6, 7):
            needs(r2, x40(i) + 26, x40(i - 1) + 52)
        gop(x39(0), BX - 4 - x39(0), g, "60 frames")
        gop(BX + 4, END - BX - 4, g, "60 frames")
        f.step(x39(0) - 14, r1 + 4, 3)
        f.step(BX + 34, top + 22, 4)
        f.step(x40(0) + 6, r2 - 8, 5)
    else:
        cells(r2, ["K157", "...", "179", "180"], "cell", x39, W39)
        cells(r2, ["1", "2", "3", "...", "36", "K37", "38", "39", "..."], ["cell-hl"] * 5 + ["cell-ok"] * 4, x40, W40)
        needs(r2, x40(0) + 22, x39(3) + 38, "ln-hl")
        for i in (1, 2, 6, 7):
            needs(r2, x40(i) + 26, x40(i - 1) + 52)
        ax, ay, bx, by = x40(0) + 44, r2 - 4, x39(3) + 30, r1 + 48
        f.path(f"M{ax},{ay} L{bx},{by}", "ln-dash", False)
        mx, my = round((ax + bx) / 2, 1), round((ay + by) / 2, 1)
        f.path(f"M{mx - 8},{my - 8} l16,16 M{mx + 8},{my - 8} l-16,16", "ln-hl", False)
        kx = x40(5) - 2.5
        f.path(f"M{kx},{r2 - 16} V{g + 32}", "ln-new", False)
        f.text(kx, r2 - 24, "4:01.2", "newt", 14, 700, "middle")
        yb = r2 + 56
        f.path(f"M{x40(0)},{yb} v10 H{x40(4) + W40} v-10", "ln-hl", False)
        f.text((x40(0) + x40(4) + W40) / 2, yb + 30, "1.2 s x 30 = 36 frames", "hlt", 14, 700, "middle")
        f.path(f"M{x39(0)},{yb} v10 H{x39(3) + W39} v-10", "ln-grey", False)
        f.text((x39(0) + x39(3) + W39) / 2, yb + 30, "24 frames", "muted", 14, 700, "middle")
        gop(x39(0), kx - 4 - x39(0), g, "24 + 36 = 60 frames")
        f.path(f"M{BX},{g - 6} V{g + 32}", "ln-dash", False)
        gop(kx + 4, END - kx - 4, g, "60 frames")
        f.step(round(kx + 40, 1), r2 - 29, 6)
        f.step(round((x40(0) + x40(4) + W40) / 2 - 96, 1), yb + 25, 7)
        f.step(x39(0) - 14, r2 + 4, 8)
        f.step(x39(3) + 6, r2 - 30, 9)
        f.step(mx + 30, my - 12, 10)
        f.step(x40(1) + 80, r2 - 36, 11)
ky = 854
for x, cls, lab in ((40, "cell-ok", "can be decoded"), (210, "cell-hl", "can't be decoded"), (395, "cell", "not downloaded"), (575, "cell-new", "GOP")):
    f.rect(x, ky - 15, 26, 20, cls, 4)
    f.text(x + 36, ky, lab, "muted", 13)
f.text(690, ky, "K = keyframe", "muted", 13, 600)
f.path(f"M870,{ky - 5} H838", "ln-grey")
f.text(880, ky, "points to the frame it needs", "muted", 13)
f.save()

# ---------------------------------------------------------------- figure 8
# Filled circles are markers explained by number in section 13.
f = Fig("08-playback.svg", 1200, 186,
        "The API gives the player a playlist URL and token. The player gets the main playlist, a quality's playlist and segments from the edge, then chooses the next quality and repeats")
boxes = [("playback API", "playlist URL, token", "box-ink"), ("main playlist", "qualities", "box-new"), ("720p playlist", "segments", "box-new"),
         ("segment", "download and play", "box-new"), ("next quality", "speed and buffer", "box-ok")]
f.path("M260,22 H940", "ln-new", False)
f.rect(560, 10, 80, 24, "box", 6)
f.text(600, 27, "edge", "newt", 14, 700, "middle")
for i, (title, sub, cls) in enumerate(boxes):
    x = 20 + i * 240
    f.node(x, 46, 200, 72, title, sub, cls)
    f.step(x, 46, i + 1)
    if i < 4:
        f.path(f"M{x + 202},82 H{x + 236}", "ln")
f.path("M1080,120 V156 H840 V122", "ln-ok")
f.text(960, 176, "repeat for each segment", "okt", 14, 600, "middle")
f.save()

# ---------------------------------------------------------------- figure 9
f = Fig("09-token-cache-key.svg", 1200, 570,
        "The edge checks and removes two different tokens, then uses the same cache key. The second request is a hit. If tokens stay in the key, both requests miss")
for p, (y, title) in enumerate([(20, "CHECK THE TOKEN, THEN REMOVE IT"), (280, "LEAVE THE TOKEN IN THE CACHE KEY")]):
    f.rect(20, y, 1160, 240, "panel", 12)
    f.text(40, y + 30, title, "band")
    for i, who in enumerate(["Omar", "Asha"]):
        yy = y + 50 + i * 90
        f.rect(40, yy, 380, 70, "box", 8)
        f.text(58, yy + 22, who, "", 15, 600)
        f.mono(58, yy + 41, f"/token/<{who}'s token>/surf-video/source-1/", "", 12)
        f.mono(58, yy + 58, "renditions/720p-<unique-id>.mp4", "", 12)
        f.path(f"M422,{yy + 35} H496", "ln-new")
        f.rect(500, yy, 170, 70, "box-new", 8)
        f.text(585, yy + 30, f"check {who}'s token", "", 14, 600, "middle")
        f.text(585, yy + 50, "remove it" if p == 0 else "keep it", "muted" if p == 0 else "hlt", 13, 600, "middle")
        if p:
            f.path(f"M672,{yy + 35} H736", "ln-hl")
            f.rect(740, yy, 420, 70, "cell-hl", 6)
            f.mono(758, yy + 28, f"/token/<{who}'s token>/.../720p-<unique-id>.mp4", "", 12)
            f.text(758, yy + 52, "block 37, miss", "hlt", 14, 600)
    if p == 0:
        f.path(f"M672,{y + 85} C706,{y + 85} 700,{y + 118} 736,{y + 118}", "ln-new")
        f.path(f"M672,{y + 175} C706,{y + 175} 700,{y + 142} 736,{y + 142}", "ln-ok")
        f.rect(740, y + 75, 420, 110, "cell-ok", 6)
        f.mono(758, y + 100, "/surf-video/source-1/renditions/", "", 13, 600)
        f.mono(758, y + 119, "720p-<unique-id>.mp4", "", 13, 600)
        f.text(758, y + 142, "block 37", "", 14)
        f.text(758, y + 168, "Omar's request misses. Asha's is a hit.", "okt", 14, 600)
f.text(600, 552, "The edge checks access before it looks in the cache, even when the block is already there.", "muted", 14, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 10
f = Fig("10-takedown.svg", 1200, 560,
        "A copyright block at 14:00:00 makes policy version 8 and change 500. Most edges reject version 7 by 14:00:02 and a slow edge by 14:00:40. App tokens expire by 14:10 and longer ones by 20:00. Edges keep the change until 21:00")
f.rect(20, 20, 340, 120, "box-new")
f.text(40, 50, "Policy store, 14:00:00", "", 15, 600)
f.text(40, 78, "add copyright block, version 7 to 8", "", 14)
f.mono(40, 106, "change 500: surf-video needs v8", "newt", 13, 600)
f.path("M362,80 H446", "ln-new")
f.node(450, 30, 290, 100, "policy service", "sends changes in order", "box", "and tracks each edge")
f.path("M742,80 H826", "ln-new")
f.rect(830, 20, 350, 120, "box-ok")
f.text(850, 50, "Most edges, by 14:00:02", "", 15, 600)
f.text(850, 78, "reject Omar's version 7 token", "", 14)
f.text(850, 106, "before checking the cache", "muted", 13)
f.text(40, 186, "OLD TOKENS AND THE POLICY CHANGE", "band")
pos = {"14:00:00": 310, "14:00:02": 400, "14:00:10": 490, "14:00:40": 590, "14:10": 750, "20:00": 950, "21:00": 1120}
f.path("M300,462 H1160", "ln-grey")
for lab, x in pos.items():
    f.path(f"M{x},204 V468", "grid", False)
    f.text(x, 490, lab, "", 13, 600, "middle")
tl = [("API can issue old tokens", "14:00:00", "14:00:10", "bar-hl", "at most 10 s"),
      ("most edges accept them", "14:00:00", "14:00:02", "bar-hl", "rejected"),
      ("one slow edge accepts them", "14:00:00", "14:00:40", "bar-hl", "then it rejects them"),
      ("app tokens not yet expired", "14:00:00", "14:10", "bar", "expired by 14:10"),
      ("longer tokens not yet expired", "14:00:00", "20:00", "bar", "expired by 20:00"),
      ("edges keep change 500", "14:00:00", "21:00", "box-ok", "")]
for i, (lab, a, b, cls, note) in enumerate(tl):
    y = 208 + i * 42
    f.text(290, y + 19, lab, "", 14, anchor="end")
    f.rect(pos[a], y, pos[b] - pos[a], 28, cls, 4)
    if note:
        f.text(pos[b] + 10, y + 19, note, "muted", 13)
f.text(600, 522, "Times aren't to scale. An edge must receive the change before it can reject an old token.", "muted", 14, anchor="middle")
f.text(600, 544, "Token expiry is based on when the policy was known to be current. The seventh hour allows for clock differences.", "muted", 14, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 11
f = Fig("11-cache-tiers.svg", 1200, 360,
        "Players need 208 Tbit/s. Edges have 95%, so 10.4 Tbit/s goes to shields. They have 80% of that, so 2.1 Tbit/s goes to storage")
f.node(30, 30, 200, 110, "players", "83.3M streams", "box", "208 Tbit/s at peak")
f.node(350, 30, 220, 110, "edge sites", "target: 95% hits", "box-new", "serve 197.9 Tbit/s")
f.node(690, 30, 210, 110, "shields", "target: 80% hits", "box-new", "serve 8.3 Tbit/s")
f.node(1010, 30, 170, 110, "object storage", "peak target", "box-ink", "2.1 Tbit/s")
for a, b, lab, sub, cls, tcls in ((232, 346, "208", "Tbit/s", "ln-new", "newt"), (572, 686, "10.4", "Tbit/s missed", "ln-hl", "hlt"), (902, 1006, "2.1", "Tbit/s missed", "ln-hl", "hlt")):
    f.path(f"M{a},85 H{b}", cls)
    f.text((a + b) / 2, 68, lab, tcls, 16, 600, "middle")
    f.text((a + b) / 2, 110, sub, "muted", 13, anchor="middle")
f.text(40, 210, "IF THE EDGE HIT RATE FALLS TO 94%", "band")
f.rect(40, 230, 500, 34, "bar", 4)
f.text(60, 253, "95%: 10.4 Tbit/s goes to the shields", "", 14, 600)
f.rect(40, 276, 600, 34, "bar-hl", 4)
f.text(60, 299, "94%: 12.5 Tbit/s goes to the shields", "", 14, 600)
f.text(662, 299, "20% more traffic for the shields", "hlt", 15, 600)
f.text(600, 346, "These are targets. Measure hits by region, rendition and block.", "muted", 14, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 12
f = Fig("12-miss-storm.svg", 1200, 560,
        "20,000 requests arrive in 200 ms. Without combining them, storage gets 20,000. Edge sites reduce that to 1,000, and shields to 10")
cases = [("Don't combine requests", [("1,000 edge sites", "send every request", "20,000"), ("object storage", "", None)], "20,000", "hlt"),
         ("Combine at each edge site", [("1,000 edge sites", "send one each", "1,000"), ("object storage", "", None)], "1,000", "newt"),
         ("Combine at edges and shields", [("1,000 edge sites", "send one each", "1,000"), ("10 shields", "send one each", "10"), ("object storage", "", None)], "10", "okt")]
f.text(40, 34, "ONE MISSING BLOCK, 100,000 REQUESTS A SECOND, 200 ms TO GET IT", "band")
for i, (title, stages_, total, tcls) in enumerate(cases):
    y = 52 + i * 160
    f.rect(20, y, 1160, 146, "panel", 12)
    f.text(40, y + 28, title, "", 15, 600)
    f.node(40, y + 46, 170, 76, "viewers", "20 at each site")
    f.path(f"M212,{y + 84} H306", "ln-grey")
    f.text(259, y + 74, "20,000", "muted", 13, anchor="middle")
    xs_ = [310, 900] if len(stages_) == 2 else [310, 610, 900]
    for j, (name, sub, out) in enumerate(stages_):
        last = j == len(stages_) - 1
        if last:
            f.node(900, y + 46, 220, 76, name, f"gets {total} requests", "box-hl" if i == 0 else ("box-ok" if i == 2 else "box-ink"))
        else:
            f.node(xs_[j], y + 46, 180, 76, name, sub, "box-new")
            f.path(f"M{xs_[j] + 182},{y + 84} H{xs_[j + 1] - 4}", "ln-hl" if i == 0 else "ln-new")
            f.text((xs_[j] + 180 + xs_[j + 1]) / 2, y + 74, out, tcls, 14, 600, "middle")
f.text(600, 548, "Requests can be combined only if their cache keys match, so the keys can't include tokens.", "muted", 14, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 13
f = Fig("13-storage-over-time.svg", 1200, 500,
        "The original is archived after 30 days. HD is removed after 90 days without views, but 480p and below stay available. If the video becomes popular again, HD is recreated")
cols = [("First 30 days", "new video"), ("After 30 days", "still watched"), ("No views for 90 days", "rarely watched"), ("Popular again", "20 views in a day")]
for i, (a, b) in enumerate(cols):
    x = 250 + i * 235
    f.text(x + 110, 36, a, "", 15, 600, "middle")
    f.text(x + 110, 56, b, "muted", 13, anchor="middle")
    if i < 3:
        f.path(f"M{x + 218},44 h20", "ln-grey")
rows = [("Original", "1.5 GB", [("ready to read", "cell-new"), ("archived", "cell"), ("archived", "cell"), ("restore", "cell-hl")]),
        ("480p, 360p, 240p", "and audio, 175 MB", [("ready to play", "cell-ok")] * 4),
        ("720p and 1080p", "563 MB", [("ready to play", "cell-new"), ("ready to play", "cell-new"), ("removed", "cell"), ("recreate", "cell-hl")])]
for r, (name, size, cells) in enumerate(rows):
    y = 80 + r * 104
    f.text(225, y + 38, name, "", 15, 600, "end")
    f.text(225, y + 60, size, "muted", 13, anchor="end")
    for i, (t, cls) in enumerate(cells):
        f.rect(250 + i * 235, y, 220, 84, cls, 6)
        f.text(360 + i * 235, y + 47, t, "muted" if t in ("archived", "removed") else "", 15, 600, "middle")
f.text(360 + 2 * 235, 414, "new SD package", "newt", 14, 600, "middle")
f.text(360 + 3 * 235, 414, "published later with HD", "newt", 14, 600, "middle")
f.text(600, 454, "Viewers can watch in up to 480p while the original is restored and HD is recreated.", "okt", 15, 600, "middle")
f.text(600, 480, "Publish the package without HD first. Wait seven days and check that nothing uses the HD files before removing them.", "muted", 13, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 14
f = Fig("14-regions.svg", 1200, 660,
        "Before the failure, A accepts writes and B has copies. The policy store uses A, B and C. After A fails, B and C keep the policy store running, and B serves the HD or SD package")
for p, (y, title) in enumerate([(20, "BEFORE THE FAILURE"), (340, "AFTER REGION A FAILS")]):
    f.rect(20, y, 1160, 290, "panel", 12)
    f.text(40, y + 28, title, "band")
    failed = p == 1
    f.rect(40, y + 46, 330, 136, "cell" if failed else "box-ink", 8)
    f.text(60, y + 74, "Region A" + (", unavailable" if failed else ""), "hlt" if failed else "", 15, 600)
    f.text(60, y + 104, "can't accept writes" if failed else "uploads and metadata writes", "muted" if failed else "", 14)
    f.text(60, y + 128, "some recent originals may be lost" if failed else "all originals and renditions", "muted" if failed else "", 14)
    f.rect(560, y + 46, 600, 136, "box-new", 8)
    f.text(580, y + 74, "Region B", "", 15, 600)
    if failed:
        f.text(580, y + 104, "takes over metadata after A's lease expires", "", 14)
        f.rect(580, y + 120, 270, 44, "cell-ok", 5)
        f.text(715, y + 147, "watched recently: HD package", "", 14, 600, "middle")
        f.rect(866, y + 120, 276, 44, "cell-ok", 5)
        f.text(1004, y + 147, "surf-video, no HD: SD package", "", 14, 600, "middle")
        f.text(465, y + 104, "wait, then", "muted", 13, anchor="middle")
        f.text(465, y + 122, "take over", "muted", 13, anchor="middle")
    else:
        f.text(580, y + 104, "copies of metadata and originals", "", 14)
        f.text(580, y + 128, "480p and below for every video", "", 14)
        f.text(580, y + 152, "720p and 1080p if watched in the last 30 days", "", 14)
        f.path(f"M372,{y + 114} H556", "ln-grey")
        f.text(464, y + 104, "copied later", "muted", 13, anchor="middle")
    f.text(40, y + 225, "POLICY STORE", "band")
    for i, r in enumerate("ABC"):
        dead = failed and r == "A"
        f.rect(170 + i * 150, y + 198, 130, 44, "cell" if dead else "cell-ok", 5)
        f.text(235 + i * 150, y + 225, f"region {r}" + (", down" if dead else ""), "muted" if dead else "", 14, 600, "middle")
    f.text(640, y + 225, "two of three regions save every change" if not failed else "B and C can still save policy changes", "okt", 14, 600)
    f.text(40, y + 272, "Shields get missing blocks from A's object storage." if not failed else "Edges keep serving cached blocks. Shields get missing blocks from B. B checks the policy and source before starting playback.", "muted", 13)
f.save()

# ---------------------------------------------------------------- figure 15
f = Fig("15-growth.svg", 1200, 520,
        "Four stages: one MP4, managed encoding, chunks and packages with shields, then Vireo's own edges and a second region")
stages = [
    ("1", "One file", "1,000 hours a day", [("object storage", "one MP4"), ("CDN", "checks each request")], "Main limit", "one bitrate"),
    ("2", "Managed encoding", "100,000 hours a day", [("managed encoder", "bitrate ladder, HLS"), ("CDN", "quality can change")], "Adds", "several bitrates"),
    ("3", "Chunks and packages", "10 million hours a day", [("parallel encoding", "immutable packages"), ("shields and CDNs", "combined requests")], "Adds", "speed and safe publishing"),
    ("4", "Vireo's own edges", "1 billion hours a day", [("storage rules", "second region"), ("edges and CDNs", "policy checks")], "Adds", "lower delivery costs"),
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
f.text(600, 486, "The video ID stays the same. Access rules are separate from processing in every stage.", "muted", 14, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 16
f = Fig("16-multipart-and-segments.svg", 1200, 440,
        "A single PUT and a multipart upload each create one object. Upload segments can be decoded as they arrive")
f.text(400, 28, "WHILE UPLOADING", "band", anchor="middle")
f.text(970, 28, "WHEN THE UPLOAD FINISHES", "band", anchor="middle")
for y, name, sub_ in ((42, "Single PUT", "one request"), (164, "Multipart upload", "cut by size"), (300, "Upload segments", "cut before keyframes")):
    f.rect(20, y, 1160, 112 if y == 42 else 126, "panel", 12)
    f.text(40, y + 50, name, "", 15, 600)
    f.text(40, y + 70, sub_, "muted", 13)
f.rect(220, 62, 400, 42, "cell", 5)
f.text(420, 88, "surf.mov is uploading", "", 14, 600, "middle")
f.text(420, 130, "no new object yet", "muted", 14, anchor="middle")
f.path("M640,83 H776", "ln-grey")
f.text(708, 72, "PUT finishes", "muted", 13, anchor="middle")
f.rect(780, 62, 380, 42, "box-ok", 5)
f.text(970, 88, "one object: surf.mov", "", 14, 600, "middle")
f.text(220, 183, "upload ID: s3-upload-1", "newt", 13, 600)
for i in range(15):
    f.rect(220 + i * 27, 192, 25, 42, "cell-new" if i < 9 else "cell", 3)
    f.text(232.5 + i * 27, 218, str(i + 1), "" if i < 9 else "muted", 11, anchor="middle")
f.text(420, 254, "GetObject can't read the object yet", "hlt", 13, 600, "middle")
f.text(420, 276, "GetPart can read 1 to 9 (S3, since 29 Nov 2026)", "newt", 13, 600, "middle")
f.path("M640,213 H776", "ln-new")
f.text(708, 184, "Complete", "newt", 13, 600, "middle")
f.text(708, 202, "MultipartUpload", "newt", 13, 600, "middle")
f.rect(780, 192, 380, 42, "box-ok", 5)
f.text(970, 218, "one object: surf.mov", "", 14, 600, "middle")
f.text(970, 260, "storage joined the bytes", "muted", 13, anchor="middle")
for i in range(6):
    f.rect(220 + i * 67, 320, 60, 42, "cell-ok" if i < 4 else "cell", 4)
    f.text(250 + i * 67, 346, str(i + 1), "" if i < 4 else "muted", 13, anchor="middle")
f.text(420, 384, "workers can decode 1 to 4", "okt", 13, 600, "middle")
f.text(420, 406, "while 5 and 6 are uploading", "okt", 13, 600, "middle")
f.path("M640,341 H776", "ln-ok")
f.text(708, 330, "all arrive", "okt", 13, 600, "middle")
f.rect(780, 320, 380, 42, "box-ok", 5)
f.text(970, 346, "all upload segments have arrived", "", 14, 600, "middle")
f.text(970, 388, "a video tool joins the encoded segments", "muted", 13, anchor="middle")

f.save()

# ---------------------------------------------------------------- figure 18
# Filled circles are markers explained by number at the start of section 11.
f = Fig("18-encoding-flow.svg", 1200, 700,
        "Two workers each encode half of the video in two renditions. The halves are joined, and the player switches from high to low at the start of segment 3")
L, XA, XB, W = 168, 190, 680, 480


def seg(x, y, w, label, cls):
    f.rect(x, y, w, 46, cls, 5)
    f.rect(x + 6, y + 8, 26, 30, "box-ok", 3)
    f.text(x + 19, y + 28, "K", "", 13, 700, "middle")
    f.text(x + w / 2 + 14, y + 29, label, "", 16, 600, "middle")


f.text(L, 59, "original", "", 15, 600, "end")
f.rect(XA, 32, W + 5, 44, "cell-new", 0)
f.rect(XB - 5, 32, W + 5, 44, "cell-hl", 0)
f.text(XA + W / 2, 60, "chunk A", "", 16, 600, "middle")
f.text(XB + W / 2, 60, "chunk B", "", 16, 600, "middle")
f.step(XA, 30, 1)
f.text(L, 145, "workers", "", 15, 600, "end")
for x, n, cls in ((XA, "A", "cell-new"), (XB, "B", "cell-hl")):
    f.path(f"M{x + W / 2},78 V112", "ln")
    f.rect(x + 120, 116, W - 240, 48, cls, 8)
    f.text(x + W / 2, 146, f"worker {n}", "", 16, 600, "middle")
    f.path(f"M{x + W / 2},166 V200", "ln")
f.step(XA + 120, 114, 2)
for r, name in enumerate(("high", "low")):
    y = 204 + r * 56
    f.text(L, y + 29, name, "", 15, 600, "end")
    for x, first, cls in ((XA, 1, "cell-new"), (XB, 3, "cell-hl")):
        for j in range(2):
            seg(x + j * 241, y, 239, str(first + j), cls)
f.step(XA, 202, 3)
for x in (XA, XB):
    f.path(f"M{x + W / 2},310 V332 H675 V356", "ln", x == XB)
f.text(L, 382, "join", "", 15, 600, "end")
f.rect(555, 360, 240, 40, "box-ink", 8)
f.text(675, 385, "one file each", "", 15, 600, "middle")
f.step(555, 358, 4)
f.path("M675,402 V432", "ln")
sw = 242.5
for r, name in enumerate(("high file", "low file")):
    y = 436 + r * 56
    f.text(L, y + 29, name, "", 15, 600, "end")
    for i in range(4):
        used = (r == 0) == (i < 2)
        seg(XA + i * sw, y, sw - 2, str(i + 1), "box-new" if used else "cell")
f.path("M675,542 V570", "ln")
f.text(L, 603, "player", "", 15, 600, "end")
for i, lab in enumerate(("high 1", "high 2", "low 3", "low 4")):
    seg(XA + i * sw, 574, sw - 2, lab, "box-new")
f.step(XA, 572, 5)
f.path(f"M{XA + 2 * sw - 1},574 V630", "ln-hl", False)
f.text(XA + 2 * sw - 1, 646, "switch", "hlt", 14, 700, "middle")
f.rect(190, 666, 26, 18, "cell-new", 4)
f.text(226, 680, "chunk A", "muted", 13)
f.rect(340, 666, 26, 18, "cell-hl", 4)
f.text(376, 680, "chunk B", "muted", 13)
f.rect(490, 666, 26, 18, "box-new", 4)
f.text(526, 680, "segment the player uses", "muted", 13)
f.rect(750, 666, 26, 18, "box-ok", 4)
f.text(763, 680, "K", "", 12, 700, "middle")
f.text(786, 680, "keyframe at the start of a segment", "muted", 13)
f.save()

# ---------------------------------------------------------------- figure 19
# Filled circles are markers explained by number in section 11. 1 minute = 26 px.
f = Fig("19-chunk-size.svg", 1200, 156,
        "8 minutes of encoding, with 1 minute to start each chunk. One chunk: wait 9, total 9. Four chunks: wait 3, total 12. Eight chunks: wait 2, total 16")
M = 26
for p, (n, x) in enumerate(((1, 16), (4, 412), (8, 808))):
    enc = 8 // n
    f.rect(x, 12, 376, 132, "panel", 10)
    f.text(x + 18, 40, f"{n} chunk" + ("s" if n > 1 else ""), "", 16, 700)
    f.rect(x + 18, 70, M, 26, "cell-hl", 3)
    f.rect(x + 18 + M, 70, enc * M, 26, "cell-new", 3)
    f.text(x + 18 + M / 2, 88, "1", "", 13, 600, "middle")
    f.text(x + 18 + M + enc * M / 2, 88, str(enc), "", 13, 700, "middle")
    if n > 1:
        f.text(x + 18 + (1 + enc) * M + 12, 89, f"× {n}", "", 16, 700)
    f.text(x + 18, 128, "wait", "muted", 14)
    f.text(x + 54, 128, f"{1 + enc} min", "okt", 16, 700)
    f.text(x + 180, 128, "total", "muted", 14)
    f.text(x + 218, 128, f"{8 + n} min", "", 16, 700)
f.step(16 + 18 + 4, 66, 1)
f.step(16 + 18 + M + 24, 66, 2)
f.step(16 + 130, 123, 3)
f.step(16 + 298, 123, 4)
f.step(412 + 18 + 3 * M + 62, 83, 5)
f.save()

# -------------------------------------------------------- source-of-truth rows
def sql_record(fig, x, y, name, fields, values, highlighted=()):
    """Draw the column headers and one sample SQL row."""
    width = sum(column_width for _, column_width in fields)
    fig.text(x, y - 10, name, "", 16, 650)
    fig.rect(x, y, width, 29, "panel", 0)
    fig.rect(x, y + 29, width, 32, "box", 0)
    left = x
    for index, ((field, column_width), value) in enumerate(zip(fields, values, strict=True)):
        if index in highlighted:
            fig.rect(left, y + 29, column_width, 32, "cell-new", 0)
        if index:
            fig.path(f"M{left},{y} V{y + 61}", "grid", False)
        fig.mono(left + 9, y + 19, field, "muted", 13, 600)
        fig.mono(left + 9, y + 50, value, "", 14)
        left += column_width


f = Fig("21-source-of-truth.svg", 1200, 556,
        "Four relational metadata rows for surf-video reference playlists, encoded media, and the original in object storage")
f.step(36, 33, 1)
f.text(54, 39, "Metadata database · sharded relational SQL", "", 20, 650)
f.text(24, 64, "PostgreSQL or MySQL · hash(video_id) selects the shard", "muted", 15)
f.step(908, 33, 2)
f.text(926, 39, "Object storage · S3", "", 20, 650)
f.text(896, 64, "Media key prefix", "muted", 15)
f.mono(896, 85, "media/surf-video/source-1/", "muted", 13)

sql_record(f, 24, 101, "Video",
           (("video_id", 155), ("source_id", 130), ("package_id", 160), ("package_seq", 125), ("sd_package_id", 176)),
           ("surf-video", "source-1", "hd-package", "2", "sd-package"), (2,))
sql_record(f, 24, 219, "Package",
           (("package_id", 144), ("source_id", 118), ("seq", 56), ("playlist_key", 250), ("media_keys", 178)),
           ("hd-package", "source-1", "2", "hd-package/main.m3u8", "720p MP4 key + …"), (0, 4))
f.path("M389,162 V184 H96 V219", "ln-grey")
f.text(240, 179, "Same package ID", "muted", 13, anchor="middle")

sql_record(f, 24, 329, "Media",
           (("media_key", 304), ("index_key", 304), ("state", 138)),
           ("renditions/720p-<unique-id>.mp4", "renditions/720p-<unique-id>.json", "live"), (0,))
f.path("M681,280 V301 H176 V329", "ln-grey")
f.text(428, 296, "Same MP4 key", "muted", 13, anchor="middle")
sql_record(f, 24, 439, "Source",
           (("source_id", 100), ("video_id", 108), ("number", 65), ("object_version", 155), ("object_key", 318)),
           ("source-1", "surf-video", "1", "object-version-1", "originals/surf-video/vireo-upload-1"))

for y, name, files, second in (
    (229, "Published playlists", "main.m3u8", "720p.m3u8"),
    (339, "Encoded rendition and index", "720p-<unique-id>.mp4", "720p-<unique-id>.json"),
    (449, "Uploaded original", "originals/surf-video/vireo-upload-1", "object-version-1"),
):
    f.rect(896, y, 280, 79, "box", 6)
    f.text(909, y + 23, name, "", 15, 650)
    f.mono(909, y + 45, files, "", 12)
    f.mono(909, y + 64, second, "muted", 12)

f.path("M467,219 V200 H856 V268 H896", "ln-grey")
f.text(659, 193, "playlist_key", "muted", 13, anchor="middle")
f.path("M176,390 V409 H856 V378 H896", "ln-grey")
f.path("M480,390 V409", "ln-grey", False)
f.text(668, 426, "MP4 and index keys", "muted", 13, anchor="middle")
f.path("M770,488 H896", "ln-grey")
f.text(833, 478, "key + version", "muted", 13, anchor="middle")

f.text(24, 532, "Package IDs are shortened. Media keys are shown relative to the media prefix.", "muted", 14)
f.save()

f = Fig("22-policy-layout.svg", 1200, 348,
        "Policy, Block and PolicyLog are SQL rows committed together by two of three regions")
f.step(36, 33, 1)
f.text(54, 39, "Policy database · SQL replicated across regions", "", 20, 650)
sql_record(f, 24, 76, "Policy",
           (("video_id", 172), ("version", 123), ("visibility", 158), ("countries", 171), ("min_source", 168)),
           ("surf-video", "8", "public", "all", "1"), (1,))
sql_record(f, 24, 171, "Block",
           (("video_id", 172), ("block_id", 228), ("reason", 150), ("countries", 126), ("active", 116)),
           ("surf-video", "copyright-block", "copyright", "all", "true"))
sql_record(f, 24, 266, "PolicyLog",
           (("change_no", 216), ("video_id", 252), ("min_policy_version", 324)),
           ("500", "surf-video", "8"), (2,))

f.path("M816,123 H850 V313 H816 M816,218 H850", "ln-grey", False)
f.path("M850,218 H886", "ln-grey")
f.rect(889, 138, 287, 162, "box", 8)
f.step(901, 138, 2)
f.text(910, 167, "One transaction", "", 17, 650)
f.text(910, 194, "Commit after two regions save it", "muted", 15)
for region, x, css in (("A", 910, "cell-ok"), ("B", 992, "cell-ok"), ("C", 1074, "cell")):
    f.rect(x, 215, 72, 38, css, 4)
    f.text(x + 36, 239, region, "", 15, 650, "middle")
f.text(910, 279, "Example quorum: A and B", "muted", 14)
f.save()
