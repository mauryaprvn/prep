"""Figures for markdown/system-design/04-storage/05-video-files-and-encoding.md.

Uses the classes and colours of scripts/object-storage-figures.py. Figure 3
uses values read from SiriEducationHomeButton_3x_Light.mov in macOS 26.7.1.

Usage: python3 scripts/video-files-figures.py markdown/system-design/04-storage/assets/video-files-and-encoding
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


# ---------------------------------------------------------------- figure 1
f = Fig("01-layers.svg", 1200, 400,
        "Object storage holds bytes. A container organizes bytes into boxes and tracks. A decoder turns encoded frames into pictures")
cols = [("Object storage", "bytes under a key", "box-ink"), ("Container: MOV", "boxes, tracks and index", "box-new"),
        ("Encoded video: HEVC", "keyframes and other frames", "box-new"), ("Pictures", "one for each frame", "box-ok")]
for i, (a, b, c) in enumerate(cols):
    x = 20 + i * 300
    f.node(x, 30, 260, 74, a, b, c)
    if i < 3:
        f.path(f"M{x + 262},67 H{x + 296}", "ln-grey")
for i in range(8):
    f.rect(20 + i * 33, 150, 30, 40, "cell", 3)
    f.mono(35 + i * 33, 175, ["66", "74", "79", "70", "71", "74", "20", "20"][i], "", 12, anchor="middle")
f.text(150, 226, "doesn't know about frames", "muted", 13, anchor="middle")
for i, (n, w, c) in enumerate([("ftyp", 60, "cell"), ("mdat", 112, "cell-new"), ("moov", 76, "cell-ok")]):
    x = 320 + [0, 64, 180][i]
    f.rect(x, 150, w, 40, c, 3)
    f.mono(x + w / 2, 175, n, "", 13, 600, "middle")
f.text(450, 226, "moov shows where frames are", "muted", 13, anchor="middle")
for i in range(6):
    k = i in (0, 4)
    f.rect(620 + i * 43, 150, 39, 40, "box-ok" if k else "cell", 3)
    f.text(639.5 + i * 43, 175, ("K" if k else "") + str(i + 1), "", 13, 600 if k else None, "middle")
f.text(750, 226, "K = keyframe", "muted", 13, anchor="middle")
for i in range(3):
    x = 920 + i * 87
    f.rect(x, 150, 80, 50, "cell-new", 3)
    f.path(f"M{x + 5},{190 - i * 4} q18,-16 35,0 t35,0", "ln-new", False)
f.text(1050, 226, "decoded pictures", "muted", 13, anchor="middle")
f.rect(20, 268, 1160, 90, "panel", 12)
f.text(600, 304, "Software reads the container's index, requests the byte range it needs, then decodes it.", "", 15, 600, "middle")
f.text(600, 332, "Object storage returns the requested bytes without needing to understand the video.", "muted", 14, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 2
f = Fig("02-gops.svg", 1200, 480,
        "In a closed GOP, frames use only frames in the same GOP. In an open GOP, frame 4 also uses keyframe 5 in the next GOP")
for p, (y, title, sub) in enumerate([(20, "CLOSED GOPs", "Frames use only frames in their own GOP."), (240, "OPEN GOP", "Frame 4 also uses keyframe 5.")]):
    f.rect(20, y, 1160, 200, "panel", 12)
    f.text(40, y + 30, title, "band")
    f.text(1160, y + 30, sub, "okt" if p == 0 else "hlt", 14, 600, "end")
    for i in range(8):
        k = i in (0, 4)
        x = 60 + i * 138 + (12 if i > 3 else 0)
        f.rect(x, y + 94, 112, 54, "box-ok" if k else ("cell-hl" if p and i == 3 else "cell"), 5)
        f.text(x + 56, y + 127, ("K" if k else "") + str(i + 1), "", 16, 600 if k else None, "middle")
    for g in range(2):
        x = 60 + g * 564
        f.text(x + 263, y + 178, f"GOP {g + 1}", "muted", 13, anchor="middle")
    for a in (1, 2, 3, 5, 6, 7):
        xa = 60 + a * 138 + (12 if a > 3 else 0) + 40
        xb = 60 + (a - 1) * 138 + (12 if a - 1 > 3 else 0) + 72
        f.path(f"M{xa},{y + 92} C{xa},{y + 62} {xb},{y + 62} {xb},{y + 90}", "ln-grey")
    if p:
        f.path(f"M{60 + 3 * 138 + 86},{y + 92} C{60 + 3 * 138 + 86},{y + 48} {60 + 4 * 138 + 56},{y + 48} {60 + 4 * 138 + 56},{y + 90}", "ln-hl")
f.text(600, 465, "Each arrow points to a frame that's needed. Frames are shown in display order.", "muted", 13, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 3
f = Fig("03-finding-a-frame.svg", 1200, 560,
        "The moov index is at byte 471,225. Frame 133 needs keyframe 121, which starts chunk 3 at byte 289,493. A worker reads 47,427 bytes and decodes 13 frames")
f.text(40, 34, "SIRIEDUCATIONHOMEBUTTON_3X_LIGHT.MOV, 477,395 BYTES", "band")
f.rect(40, 52, 50, 56, "cell", 3)
f.mono(65, 85, "ftyp", "", 11, 600, "middle")
f.rect(92, 52, 50, 56, "cell", 3)
f.mono(117, 85, "wide", "", 11, 600, "middle")
X0, X1 = 144, 1040
f.rect(X0, 52, X1 - X0, 56, "cell-new", 3)
px = lambda b: round(X0 + (b - 28) / 471197 * (X1 - X0), 1)
f.rect(px(289493), 52, round(px(336920) - px(289493), 1), 56, "box-ok", 2)
f.mono(330, 85, "mdat: encoded video", "", 14, 600, "middle")
f.rect(1044, 52, 116, 56, "box-hl", 3)
f.mono(1102, 85, "moov", "", 14, 600, "middle")
f.text(X0, 130, "28", "muted", 12, anchor="middle")
f.text(px(289493), 130, "289,493", "okt", 13, 600, "middle")
f.text(1102, 130, "471,225", "hlt", 13, 600, "middle")
f.text(1102, 150, "index at the end", "hlt", 13, 600, "middle")
steps = [("stts", "2.2 s is frame 133", "132,000 / 1,000 + 1"), ("stss", "start at keyframe 121", "the last one by 133"), ("stsc", "121 starts chunk 3", "60 samples in chunks 1 to 3"),
         ("stco", "chunk 3 starts at", "byte 289,493"), ("stsz", "read 47,427 bytes", "sizes of 121 to 133")]
f.text(40, 196, "USE THE INDEX", "band")
for i, (a, b, c) in enumerate(steps):
    x = 40 + i * 228
    f.rect(x, 212, 206, 108, "box-new")
    f.step(x + 22, 236, i + 1)
    f.mono(x + 44, 241, a, "newt", 15, 600)
    f.text(x + 14, 272, b, "", 14, 600)
    f.text(x + 14, 298, c, "muted", 13)
    if i < 4:
        f.path(f"M{x + 207},266 H{x + 226}", "ln-grey")
f.text(40, 372, "DECODE THE FRAMES", "band")
for i in range(13):
    n = 121 + i
    x = 40 + i * 86.5
    f.rect(x, 390, 81, 56, "box-ok" if i == 0 else ("box-new" if i == 12 else "cell"), 4)
    f.text(x + 40.5, 424, ("K" if i == 0 else "") + str(n), "", 14, 600 if i in (0, 12) else None, "middle")
f.path("M40,460 V470 H1073 V460", "ln-grey", False)
f.text(556, 494, "decode these 12 pictures, but don't show them", "muted", 14, anchor="middle")
f.text(1118, 494, "show 133", "newt", 14, 600, "middle")
f.text(600, 538, "The worker reads bytes 289,493 to 336,919, plus the boxes it needs to find them.", "muted", 14, anchor="middle")
f.save()
