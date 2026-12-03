"""Figures for markdown/system-design/10-problems/15-recommendation-system.md.

Uses the classes and colours of scripts/feed-figures.py: grey for parts the
reader already knows, blue for the part a figure adds or the active path,
orange for a cost or a dropped item, green for a good outcome.

The running example: at noon Maya gets list L77, made with release r42. She
doesn't follow kofi (p938), omar (p941) or ines (p944), who joined today.

Usage: python3 scripts/recommendation-system-figures.py markdown/system-design/10-problems/assets/recommendation-system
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

    def post(self, x, y, w, pid, who, t, cls="cell", h=36, note=None, note_cls="muted"):
        """One feed item: post id, author, time."""
        self.rect(x, y, w, h, cls, 5)
        self.mono(x + 12, y + h / 2 + 5, pid, "", 14, 600)
        self.text(x + 70, y + h / 2 + 5, who, "", 14)
        self.mono(x + w - 12, y + h / 2 + 5, t, "muted", 13, anchor="end")
        if note:
            self.text(x + w + 12, y + h / 2 + 5, note, note_cls, 13)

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
f = Fig("01-stages.svg", 1200, 400,
        "200 million posts become 2,000 candidates, then up to 400 plus a pool of 100; up to 500 are ranked and 200 saved")
f.node(30, 150, 170, 92, "200M posts", "can be recommended", "box", "from the last 48 hours")
f.path("M202,196 H236", "ln-grey")
f.node(240, 150, 160, 92, "up to 2,000", "found by", "box", "four sources")
f.path("M402,196 H446", "ln-grey")
f.node(450, 150, 190, 92, "up to 400", "chosen by", "box", "a small model")
f.path("M642,196 H696", "ln-grey")
f.node(700, 150, 180, 92, "up to 500", "after a fast score,", "box-new", "ranked by main model")
f.path("M882,196 H926", "ln-new")
f.node(930, 150, 120, 92, "up to 200", "saved in L77", "box-ink")
f.path("M1052,196 H1086", "ln-grey")
f.node(1090, 150, 90, 92, "25", "per page", "box-ok")
f.node(450, 30, 190, 80, "up to 500", "from followed accounts")
f.path("M642,70 C672,70 668,172 696,172", "ln-grey")
f.node(450, 282, 190, 80, "up to 100", "exploration pool")
f.path("M402,216 C426,216 424,322 446,322", "ln-grey")
f.path("M642,322 H990 V246", "ln-dash")
f.text(816, 312, "can fill exploration slots", "muted", 14, anchor="middle")
f.save()

# ---------------------------------------------------------------- figure 2
f = Fig("02-architecture.svg", 1200, 720,
        "The feed service calls the recommendation and ranking services; events and served records become training examples and tested releases")
f.rect(20, 20, 1160, 380, "panel", 12)
f.text(40, 48, "SERVING A LIST", "band")
f.node(40, 150, 110, 130, "app")
f.path("M152,185 H206", "ln")
f.path("M208,245 H154", "ln-ok")
f.step(181, 245, 6)
f.rect(210, 76, 180, 296, "box-new")
f.text(300, 108, "feed service", "", 15, 600, "middle")
f.text(300, 132, "viewer record, saved", "muted", 13, anchor="middle")
f.text(300, 150, "lists and final checks", "muted", 13, anchor="middle")
f.step(234, 206, 4)
f.text(254, 202, "add followed posts", "", 13)
f.text(254, 220, "and filter them all", "", 13)
f.path("M392,108 H516", "ln-grey")
f.step(454, 108, 1)
f.node(520, 72, 220, 72, "recommendation service", "400 candidates + 100 new posts")
f.path("M742,92 H836", "ln-new")
f.step(789, 92, 2)
f.node(840, 62, 320, 58, "index replica + viewer tower", "both from release r42", "box-new")
f.path("M742,128 C770,128 776,165 836,165", "ln-grey")
f.step(800, 158, 3)
f.node(840, 136, 320, 58, "other sources", "similar, popular and new posts")
f.path("M392,252 H516", "ln-grey")
f.step(454, 252, 5)
f.node(520, 216, 220, 72, "ranking service", "scores up to 500 posts")
f.path("M742,252 H836", "ln-grey")
f.node(840, 222, 320, 58, "features", "viewer row + local post rows")
f.path("M630,290 V314", "ln-grey")
f.node(520, 318, 220, 60, "served list L77", "features, scores, probabilities", "box-ink")
f.node(840, 318, 320, 60, "approved release", "models, index and feature format", "box-ok")

f.rect(20, 420, 1160, 280, "panel", 12)
f.text(120, 448, "LEARNING FROM RESULTS", "band")
f.path("M95,282 V506", "ln")
f.step(95, 476, 1)
f.node(40, 510, 150, 84, "events", "seen, liked, hidden")
f.path("M192,530 C230,530 230,492 266,492", "ln-grey")
f.step(229, 512, 2)
f.node(270, 460, 190, 64, "update features", "viewer and post rows")
f.path("M192,570 C230,570 226,626 266,626 H516", "ln-grey")
f.step(390, 626, 2)
f.path("M630,380 V586", "ln-new")
f.text(642, 500, "values used for ranking", "newt", 14)
f.node(520, 590, 220, 72, "training examples", "events + served values", "box-new")
f.path("M742,626 H806", "ln-grey")
f.step(774, 626, 3)
f.node(810, 590, 140, 72, "train", "daily; some hourly")
f.path("M952,626 H1016", "ln-grey")
f.step(984, 626, 4)
f.node(1020, 590, 140, 72, "test", "then a small group")
f.path("M1090,588 V382", "ln-ok")
f.text(1080, 552, "if it passes", "okt", 14, anchor="end")
f.save()

# ---------------------------------------------------------------- figure 3
f = Fig("03-index-segments.svg", 1200, 440,
        "Nine segments are searched: one live and eight sealed six-hour segments; a segment older than 48 hours is dropped")
f.text(40, 40, "ONE INDEX REPLICA, BY HOURS SINCE POSTS WERE APPROVED", "band")
labels = ["51-57 h", "45-51 h", "39-45 h", "33-39 h", "27-33 h", "21-27 h", "15-21 h", "9-15 h", "3-9 h", "0-3 h"]
for i, lab in enumerate(labels):
    x = 40 + i * 112
    cls = "box-hl" if i == 0 else "box-new" if i == 9 else "box"
    f.rect(x, 130, 104, 96, cls)
    name = "dropped" if i == 0 else "live" if i == 9 else "sealed"
    f.text(x + 52, 166, name, "hlt" if i == 0 else "newt" if i == 9 else "", 15, 600, "middle")
    f.mono(x + 52, 190, lab, "muted", 13, anchor="middle")
    if i in (1, 5, 8):
        f.text(x + 52, 212, "25M posts", "muted", 12, anchor="middle")
f.path("M1100,78 V126", "ln-new")
f.text(1088, 96, "newly approved posts", "newt", 14, anchor="end")
f.text(40, 96, "All its posts are over 48 hours old.", "hlt", 14)
f.path("M92,104 V126", "ln-hl")
f.path("M152,250 V264 H1152 V250", "ln-grey", False)
f.path("M652,264 V296", "ln-grey")
f.node(482, 300, 340, 72, "search these nine segments", "combine the results and keep the 1,000 closest")
f.node(862, 300, 298, 72, "deleted and blocked ids", "checked during every search")
f.path("M858,336 H826", "ln-grey")
f.text(40, 412, "The 45-51 hour segment stays because some posts are still under 48 hours old. Searches skip the older ones.",
       "muted", 14)
f.save()

# ---------------------------------------------------------------- figure 4
f = Fig("04-matching-releases.svg", 1200, 470,
        "A viewer vector from r43 searched against r42 posts finds the wrong posts; reading the replica's release first keeps them matched")
f.rect(20, 20, 570, 430, "panel", 12)
f.rect(610, 20, 570, 430, "panel", 12)
f.text(40, 52, "UPDATED SEPARATELY", "band")
f.text(630, 52, "RELEASE CHOSEN FROM THE REPLICA", "band")
f.node(50, 110, 200, 76, "viewer tower", "r43", "box-hl")
f.path("M252,148 H356", "ln-hl")
f.text(304, 136, "r43 vector", "hlt", 14, anchor="middle")
f.node(360, 110, 200, 76, "index replica", "r42 posts")
f.text(50, 244, "These vectors use different spaces, so their distances", "", 15)
f.text(50, 268, "no longer show which posts are close to Maya.", "", 15)
f.rect(50, 366, 510, 58, "box-hl")
f.text(305, 401, "Test: 0.3% of the original top 500 were found.", "hlt", 15, 600, "middle")

f.node(640, 110, 200, 76, "recommendation", "service", "box-new")
f.node(960, 110, 190, 76, "index replica", "r42 posts")
f.path("M958,126 H844", "ln-grey")
f.step(901, 126, 1)
f.text(901, 100, "has r42", "muted", 14, anchor="middle")
f.path("M842,170 H956", "ln-new")
f.step(901, 170, 3)
f.text(901, 204, "vector + r42", "newt", 14, anchor="middle")
f.path("M740,188 V240", "ln-grey")
f.step(764, 214, 2)
f.node(640, 244, 200, 70, "viewer tower", "r42", "box-ok")
f.text(960, 262, "If r42 has been removed,", "", 14)
f.text(960, 284, "the replica returns an", "", 14)
f.text(960, 306, "error without searching.", "", 14)
f.rect(640, 366, 510, 58, "box-ok")
f.text(895, 401, "The viewer and post vectors always match.", "okt", 15, 600, "middle")
f.save()

# ---------------------------------------------------------------- figure 5
f = Fig("05-feature-time.svg", 1200, 450,
        "The server ranked p941 with 40 likes; event time gives 41 and the current count is 2,310, but only 40 matches what the model used")
f.text(40, 40, "LIKES ON p941 (spacing isn't to scale)", "band")
f.path("M60,150 H1150", "axis", False)
pts = [
    (130, "12:00:05", "someone likes p941", "server hasn't got it yet", None),
    (370, "12:00:20", "Pixie ranks L77", "server has 40", "newt"),
    (610, "12:00:35", "server gets", "the 12:00:05 like", None),
    (840, "12:01:10", "Maya likes p941", "this is the outcome", None),
    (1060, "02:00", "training job runs", "2,310 likes now", "hlt"),
]
for x, t, a, b, c in pts:
    f.path(f"M{x},142 V158", "axis", False)
    f.mono(x, 180, t, "muted", 14, anchor="middle")
    f.text(x, 88, a, c or "", 15, 600, "middle")
    f.text(x, 110, b, c or "muted", 14, anchor="middle")
f.path("M370,120 V140", "ln-new")
f.text(1060, 202, "next day", "muted", 13, anchor="middle")
cards = [
    (40, "box-ok", "okt", "SAVED WHILE RANKING", "40", "The model used this value."),
    (420, "box-hl", "hlt", "EVENTS UP TO 12:00:20", "41", "One like hadn't reached the server."),
    (800, "box-hl", "hlt", "CURRENT COUNT", "2,310", "It includes Maya's like and later ones."),
]
for x, cls, tc, h, v, why in cards:
    f.rect(x, 244, 360, 176, cls)
    f.text(x + 22, 276, h, "band")
    f.text(x + 22, 336, v, tc, 40, 700)
    f.text(x + 22, 388, why, "", 15)
f.save()

# ---------------------------------------------------------------- figure 6
f = Fig("06-training-examples.svg", 1200, 500,
        "p941 is liked before its 30-minute row; p938 is liked later and its row is replaced at 24 hours; p944 is never seen and has no row")
f.text(40, 40, "LIST L77 (spacing isn't to scale)", "band")
xs = [190, 355, 520, 690, 860, 1040]
heads = [("served", "12:00:20"), ("on screen", "times below"), ("like", "12:01:10"), ("first row", "30 min after seen"),
         ("later like", "15:10"), ("final row", "24 h after seen")]
for x, (a, b) in zip(xs, heads):
    f.text(x + 68, 78, a, "", 15, 600, "middle")
    f.text(x + 68, 98, b, "muted", 13, anchor="middle")
lanes = [
    ("p941", "omar", [("in list", "cell"), ("12:00:45", "cell"), ("liked", "cell-new"), ("like: yes", "cell-ok"), None, ("like: yes", "cell-ok")]),
    ("p938", "kofi", [("in list", "cell"), ("12:00:50", "cell"), None, ("like: no", "cell-hl"), ("liked", "cell-new"), ("like: yes", "cell-ok")]),
    ("p944", "ines", [("in list", "cell"), ("never seen", "cell-hl"), None, ("no row", "cell"), None, ("no row", "cell")]),
]
for i, (pid, who, cells) in enumerate(lanes):
    y = 120 + i * 110
    f.mono(40, y + 34, pid, "", 16, 600)
    f.text(40, y + 56, f"by {who}", "muted", 14)
    for x, c in zip(xs, cells):
        if c is None:
            f.path(f"M{x},{y + 38} H{x + 136}", "ln-dash", False)
            continue
        lab, cls = c
        f.rect(x, y + 8, 136, 60, cls, 6)
        f.text(x + 68, y + 43, lab, "", 15, 600, "middle")
f.text(1108, 320, "replaces \"like: no\"", "okt", 14, 600, "middle")
f.text(40, 466, "Each row's key is (list_id, post_id). p944 never appeared on screen, so it isn't a negative example.", "muted", 14)
f.save()

# ---------------------------------------------------------------- figure 7
f = Fig("07-exploration.svg", 1200, 480,
        "After filtering, Pixie gives posts with under 10 views an equal chance, or uses a known formula; p944 is chosen with probability 0.014")
f.node(30, 70, 230, 80, "exploration pool", "up to 100 posts")
f.path("M262,110 H316", "ln-grey")
f.step(289, 110, 1)
f.node(320, 70, 250, 80, "remove posts", "hidden, seen or already in the list", "box-new")
f.path("M572,110 H626", "ln-grey")
f.node(630, 70, 250, 80, "any with under 10 views?")
f.path("M882,110 H936", "ln-grey")
f.text(909, 100, "yes", "muted", 14, anchor="middle")
f.node(940, 70, 230, 80, "choose one of those", "each has an equal chance")
f.step(964, 92, 2)
f.path("M755,152 V226", "ln-new")
f.text(767, 196, "no", "newt", 14)
f.node(590, 230, 330, 100, "choose from the whole pool", "10% is shared equally", "box-new", "90% uses like rate + uncertainty")
f.step(614, 252, 3)
f.path("M588,280 H484", "ln-new")
f.rect(200, 230, 280, 100, "box-ok")
f.mono(340, 264, "p944 chosen", "", 16, 600, "middle")
f.text(340, 290, "0.001 + 0.9 × 0.0144 = 0.014", "okt", 15, 600, "middle")
f.text(340, 314, "example with 100 posts left", "muted", 13, anchor="middle")
f.path("M340,332 V376", "ln-ok")
f.step(364, 356, 4)
f.node(200, 380, 720, 72, "save the method, chosen post and probability with L77", "for 1% of lists, save the pool and its values too", "box-ink")
f.path("M1055,152 V416 H924", "ln-grey")
f.save()
