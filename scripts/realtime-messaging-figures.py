"""Figures for markdown/system-design/10-problems/03-realtime-messaging.md.

Visual system: instructions/diagrams/AGENTS.md botanical/mineral palette +
context-driven semantic silhouettes.
  - White canvas (#ffffff), graphite ink (#272b28), muted labels (#535b55),
    connectors (#667168), and light dividers (#d8dcd6).
  - Three restrained accents:
      olive (#66765c, tint #f1f4ef) = active/healthy path, committed state, online/safe
      clay  (#775645, tint #f7f1ee) = trap, offline/asleep, dropped item, bottleneck, failure
      slate (#596d7d, tint #eef1f2) = storage/key layout, routing, secondary view, sync range

Running example:
  - Pigeon chat app; Alice (alice-phone on edge 3, alice-tablet on edge 5) sends
    "On my way" (client_msg_id=a1f3) to Bob (bob-phone on edge 1, bob-laptop asleep
    then waking on edge 2, bob-tablet away 6 weeks) in DM c42 -> committed as c42:105.
  - Bob's inbox appends 8813 -> c42:105; laptop wakes at cursor 8810 and syncs 8811..8813
    (c42:104, g7:52, c42:105) plus buffered live 8814.
  - Group g7 has 12 members (24 devices); Alice sends g7:118; Dan leaves at g7:120.
  - Community rustlang (#general) has 2M members (200K online: ~20K active, ~180K passive);
    Bob posts #general:9001; passive Carol compares heads (#general 8990 < 9001, #help 412 = 412).
  - Live stream live:nova has 1M viewers, 5K msgs/s -> 100 ms frames of <=20 msgs -> 10 relays
    -> 100 edges (10K viewers/edge, 2.4 Gbit/s) -> 8-frame drop-oldest viewer queue.

Usage:
  /opt/homebrew/bin/python3 scripts/realtime-messaging-figures.py \
      markdown/system-design/10-problems/assets/realtime-messaging
"""
import html
import os
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "markdown/system-design/10-problems/assets/realtime-messaging"

STYLE = """
  text { font-family: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; fill: #272b28; white-space: pre; }
  .mono { font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; }
  .muted { fill: #535b55; }
  .okt { fill: #4f6046; }
  .hlt { fill: #775645; }
  .newt { fill: #495d6d; }
  .band { font-size: 11.5px; font-weight: 700; letter-spacing: 0.75px; fill: #535b55; }
  .panel { fill: #fafbf9; stroke: #d8dcd6; stroke-width: 1.25; }
  .box { fill: #ffffff; stroke: #c9cec7; stroke-width: 1.35; }
  .box-dash { fill: #ffffff; stroke: #9aa39b; stroke-width: 1.35; stroke-dasharray: 5 4; }
  .box-ink { fill: #ffffff; stroke: #272b28; stroke-width: 1.65; }
  .box-new { fill: #ffffff; stroke: #596d7d; stroke-width: 1.8; }
  .box-hl { fill: #ffffff; stroke: #775645; stroke-width: 1.8; }
  .box-ok { fill: #ffffff; stroke: #66765c; stroke-width: 1.8; }
  .tint-new { fill: #eef1f2; stroke: #596d7d; stroke-width: 1.45; }
  .tint-hl { fill: #f7f1ee; stroke: #775645; stroke-width: 1.45; }
  .tint-ok { fill: #f1f4ef; stroke: #66765c; stroke-width: 1.45; }
  .cell { fill: #f3f5f2; stroke: #c9cec7; stroke-width: 1.15; }
  .cell-new { fill: #eef1f2; stroke: #8fa2b0; stroke-width: 1.2; }
  .cell-hl { fill: #f7f1ee; stroke: #b89888; stroke-width: 1.2; }
  .cell-ok { fill: #f1f4ef; stroke: #8fa185; stroke-width: 1.2; }
  .pill { fill: #f1f3f0; stroke: #c9cec7; stroke-width: 1; }
  .pill-new { fill: #eef1f2; stroke: #9fb0bc; stroke-width: 1.1; }
  .pill-hl { fill: #f7f1ee; stroke: #c4a798; stroke-width: 1.1; }
  .pill-ok { fill: #f1f4ef; stroke: #9fb095; stroke-width: 1.1; }
  .ln { stroke: #272b28; stroke-width: 1.75; fill: none; }
  .ln-grey { stroke: #667168; stroke-width: 1.5; fill: none; }
  .ln-hl { stroke: #775645; stroke-width: 1.8; fill: none; }
  .ln-new { stroke: #596d7d; stroke-width: 1.8; fill: none; }
  .ln-ok { stroke: #66765c; stroke-width: 1.85; fill: none; }
  .ln-dash { stroke: #9aa39b; stroke-width: 1.35; fill: none; stroke-dasharray: 5 4; }
  .ln-dash-ok { stroke: #66765c; stroke-width: 1.5; fill: none; stroke-dasharray: 5 4; }
  .ln-dash-new { stroke: #596d7d; stroke-width: 1.5; fill: none; stroke-dasharray: 5 4; }
  .ln-dash-hl { stroke: #775645; stroke-width: 1.5; fill: none; stroke-dasharray: 5 4; }
  .div { stroke: #d8dcd6; stroke-width: 1.1; fill: none; }
  .head { fill: #272b28; }
  .head-mute { fill: #667168; }
  .head-hl { fill: #775645; }
  .head-new { fill: #596d7d; }
  .head-ok { fill: #66765c; }
  .dot { fill: #272b28; }
  .dot-t { fill: #ffffff; font-size: 11.5px; font-weight: 700; }
  .pt-on { fill: #66765c; }
  .pt-off { fill: #c9cec7; }
  .pt-new { fill: #596d7d; }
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
    "ln-dash-new": "hb",
    "ln-dash-hl": "ho",
    "ln-hl": "ho",
    "ln-new": "hb",
    "ln-ok": "hg",
}

ACCENT = {
    "new": "#596d7d",
    "hl": "#775645",
    "ok": "#66765c",
    "grey": "#9aa39b",
    "ink": "#272b28",
}


class Fig:
    def __init__(self, name, w, h, title, desc):
        self.name, self.w, self.h = name, w, h
        self.title, self.desc = title, desc
        self.el = []

    def rect(self, x, y, w, h, cls="box", rx=6):
        self.el.append(f'<rect class="{cls}" x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}"/>')

    def bar_rect(self, x, y, w, h, accent="ok", rx=6, cls="box"):
        self.rect(x, y, w, h, cls, rx=rx)
        self.el.append(f'<rect x="{x + 0.8}" y="{y + 0.8}" width="4" height="{h - 1.6}" rx="2" fill="{ACCENT[accent]}"/>')

    def poly(self, pts, cls="box"):
        p = " ".join(f"{px:.1f},{py:.1f}" for px, py in pts)
        self.el.append(f'<polygon class="{cls}" points="{p}"/>')

    def circle(self, cx, cy, r, cls="box"):
        self.el.append(f'<circle class="{cls}" cx="{cx}" cy="{cy}" r="{r}"/>')

    def text(self, x, y, s, cls="", size=13.5, weight=None, anchor="start"):
        a = f' class="{cls}"' if cls else ""
        a += f' font-size="{size}"'
        if weight:
            a += f' font-weight="{weight}"'
        if anchor != "start":
            a += f' text-anchor="{anchor}"'
        self.el.append(f'<text{a} x="{x}" y="{y}">{html.escape(s, quote=False)}</text>')

    def mono(self, x, y, s, cls="", size=12, weight=None, anchor="start"):
        self.text(x, y, s, ("mono " + cls).strip(), size, weight, anchor)

    def path(self, d, cls="ln-grey", arrow=True):
        m = f' marker-end="url(#{HEADS[cls]})"' if arrow and cls in HEADS else ""
        self.el.append(f'<path class="{cls}" d="{d}"{m}/>')

    def line(self, x1, y1, x2, y2, cls="div"):
        self.el.append(f'<line class="{cls}" x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}"/>')

    def step(self, cx, cy, n):
        self.el.append(f'<circle class="dot" cx="{cx}" cy="{cy}" r="10.5"/>')
        self.text(cx, cy + 4, str(n), "dot-t", 11.5, anchor="middle")

    def pill(self, x, y, w, h, s, cls="pill", text_cls="muted", size=11.5, mono=False):
        self.rect(x, y, w, h, cls, rx=h / 2)
        c = ("mono " + text_cls).strip() if mono else text_cls
        self.text(x + w / 2, y + h / 2 + 4, s, c, size, 650, "middle")

    def node(self, x, y, w, h, title_s, sub=None, cls="box", sub2=None, title_cls="",
             sub_cls="muted", sub2_cls="muted", title_size=13.5, sub_size=11.5, accent=None, mono_sub=False):
        if accent:
            self.bar_rect(x, y, w, h, accent=accent, cls=cls)
        else:
            self.rect(x, y, w, h, cls)
        lines = 1 + (sub is not None) + (sub2 is not None)
        top = y + h / 2 - (lines - 1) * 9 + 4.5
        self.text(x + w / 2, top, title_s, title_cls, title_size, 650, "middle")
        put = self.mono if mono_sub else self.text
        if sub is not None:
            put(x + w / 2, top + 18, sub, sub_cls, sub_size, anchor="middle")
        if sub2 is not None:
            put(x + w / 2, top + 36, sub2, sub2_cls, sub_size, anchor="middle")

    def stack(self, x, y, w, h, title_s, sub=None, sub2=None, cls="box", title_cls="",
              title_size=13.5, sub_size=11.5, accent=None):
        self.rect(x + 8, y - 8, w, h, "panel", rx=6)
        self.rect(x + 4, y - 4, w, h, "box", rx=6)
        self.node(x, y, w, h, title_s, sub, cls, sub2, title_cls=title_cls,
                  title_size=title_size, sub_size=sub_size, accent=accent)

    def octagon(self, x, y, w, h, title_s, sub=None, cls="tint-hl", title_cls="hlt",
                cut=11, title_size=12.5, sub_size=11):
        pts = [
            (x + cut, y), (x + w - cut, y),
            (x + w, y + cut), (x + w, y + h - cut),
            (x + w - cut, y + h), (x + cut, y + h),
            (x, y + h - cut), (x, y + cut),
        ]
        self.poly(pts, cls)
        if sub is not None:
            self.text(x + w / 2, y + h / 2 - 4, title_s, title_cls, title_size, 700, "middle")
            self.text(x + w / 2, y + h / 2 + 13, sub, "muted", sub_size, anchor="middle")
        else:
            self.text(x + w / 2, y + h / 2 + 4, title_s, title_cls, title_size, 700, "middle")

    def kafka_log(self, x, y, w, h, title_s, sub=None, cls="box", accent="new"):
        self.rect(x, y, w, h, cls, rx=5)
        seg_w = 9
        for i in range(4):
            sx = x + w - 40 + i * seg_w
            fill = "#f1f3f0" if i % 2 == 0 else "#fafbf9"
            self.el.append(
                f'<rect x="{sx}" y="{y + 6}" width="{seg_w - 2}" height="{h - 12}" '
                f'rx="1.5" fill="{fill}" stroke="#c9cec7" stroke-width="0.9"/>'
            )
        if accent != "grey":
            self.el.append(f'<rect x="{x + 0.8}" y="{y + 0.8}" width="4" height="{h - 1.6}" rx="2" fill="{ACCENT[accent]}"/>')
        self.text(x + 14, y + (22 if sub else h / 2 + 4.5), title_s, "", 12.5, 650)
        if sub:
            self.text(x + 14, y + 39, sub, "muted", 11)

    def db_cylinder(self, x, y, w, h, title_s, sub=None, cls="box", title_cls="",
                    sub2=None, title_size=13, sub_size=11):
        ry = 7.5
        fill_map = {
            "box": "#ffffff", "box-new": "#ffffff", "box-hl": "#ffffff", "box-ok": "#ffffff",
            "tint-new": "#eef1f2", "tint-hl": "#f7f1ee", "tint-ok": "#f1f4ef",
        }
        stroke_map = {
            "box": "#c9cec7", "box-new": "#596d7d", "box-hl": "#775645", "box-ok": "#66765c",
            "tint-new": "#596d7d", "tint-hl": "#775645", "tint-ok": "#66765c",
        }
        fill = fill_map.get(cls, "#ffffff")
        stroke = stroke_map.get(cls, "#c9cec7")
        sw = 1.75 if cls != "box" else 1.35
        body_d = f"M{x},{y + ry} V{y + h - ry} A{w / 2},{ry} 0 0,0 {x + w},{y + h - ry} V{y + ry} Z"
        self.el.append(f'<path d="{body_d}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')
        self.el.append(f'<ellipse cx="{x + w / 2}" cy="{y + ry}" rx="{w / 2}" ry="{ry}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')
        lines = 1 + (sub is not None) + (sub2 is not None)
        cy = y + ry * 2 + (h - ry * 2) / 2
        top = cy - (lines - 1) * 8 + 3.5
        self.text(x + w / 2, top, title_s, title_cls, title_size, 700, "middle")
        if sub:
            self.text(x + w / 2, top + 16, sub, "muted", sub_size, anchor="middle")
        if sub2:
            self.text(x + w / 2, top + 32, sub2, "muted", sub_size, anchor="middle")

    def cell(self, x, y, w, h, top, bottom=None, cls="cell", top_cls=""):
        self.rect(x, y, w, h, cls, 5)
        if bottom is None:
            self.mono(x + w / 2, y + h / 2 + 4.5, top, top_cls, 13, 650, "middle")
        else:
            self.mono(x + w / 2, y + h / 2 - 3, top, top_cls, 13, 650, "middle")
            self.text(x + w / 2, y + h / 2 + 14, bottom, "muted", 11.5, anchor="middle")

    def header(self, title_s, sub_s):
        self.text(24, 30, title_s, size=18, weight=700)
        self.text(24, 50, sub_s, "muted", size=12.5)

    def save(self):
        os.makedirs(ROOT, exist_ok=True)
        body = "\n".join(self.el)
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" '
            f'width="{self.w}" height="{self.h}" role="img" aria-labelledby="title desc" xml:space="preserve">\n'
            f'  <title id="title">{html.escape(self.title)}</title>\n'
            f'  <desc id="desc">{html.escape(self.desc)}</desc>\n'
            f"<style>{STYLE}</style>\n{DEFS}\n"
            f'<rect width="{self.w}" height="{self.h}" fill="#ffffff"/>\n'
            f"{body}\n</svg>\n"
        )
        out = os.path.join(ROOT, self.name)
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(svg)
        print(out)


# ================================================================ 00-overview
def fig_00_overview():
    f = Fig(
        "00-overview.svg", 960, 325,
        "Delivering Alice's message to online and asleep devices",
        "Alice sends 'On my way' to Bob in conversation c42. Pigeon stores it first as position 105, confirms one tick to Alice, pushes it live to Bob's phone and Alice's tablet, and lets Bob's asleep laptop fetch it on wake.",
    )
    f.header("One message, three device states in conversation c42",
             'Alice sends "On my way" to Bob. All four screens must display the same message order.')

    # Sender
    f.node(24, 108, 174, 88, "Alice's phone", 'sends "On my way"', cls="box",
           sub2="✓ stored · ✓✓ delivered", accent="ok")
    f.path("M198,136 H274", "ln")
    f.mono(236, 128, "send", "muted", 12, anchor="middle")
    f.path("M274,166 H202", "ln-ok")
    f.mono(238, 183, "✓ #105", "okt", 12, 650, anchor="middle")

    # Pigeon conversation history
    f.rect(278, 72, 344, 174, "panel", 8)
    f.text(294, 96, "PIGEON · CONVERSATION c42", "band")
    f.pill(496, 80, 112, 22, "stored first", "pill-ok", "okt", 11)
    entries = [("102", "bob"), ("103", "alice"), ("104", "bob"), ("105", "alice")]
    for i, (seq, who) in enumerate(entries):
        cls = "cell-ok" if seq == "105" else "cell"
        tcls = "okt" if seq == "105" else ""
        f.cell(294 + i * 80, 112, 72, 56, seq, who, cls=cls, top_cls=tcls)
    f.text(294, 194, "Position 105 commits before any", "muted", 12)
    f.text(294, 212, "recipient device is notified.", "muted", 12)
    f.text(294, 232, "Devices sort strictly by position.", "okt", 12, 600)

    # Three target devices
    devs = [
        (72, "Bob's phone · online", "live delivery in < 0.5 s", "ok", "tint-ok"),
        (140, "Bob's laptop · asleep", "fetches 105 when it wakes", "hl", "tint-hl"),
        (208, "Alice's tablet · online", "receives her own message", "ok", "tint-ok"),
    ]
    for y, title, sub, acc, cls in devs:
        f.node(704, y, 232, 54, title, sub, cls=cls, accent=acc, title_size=13, sub_size=11.5)

    f.path("M622,146 C660,146 660,99 700,99", "ln-ok")
    f.text(650, 108, "now", "okt", 11.5, 650, "middle")
    f.path("M622,167 H700", "ln-dash-hl")
    f.text(661, 159, "later", "hlt", 11.5, 650, "middle")
    f.path("M622,186 C660,186 660,235 700,235", "ln-ok")
    f.text(644, 232, "now", "okt", 11.5, 650, "middle")

    # Footer: why socket-only forwarding breaks
    f.line(24, 274, 936, 274, "div")
    f.text(24, 297, "Socket-only traps:", "hlt", 12, 700)
    f.pill(144, 282, 238, 24, "× asleep laptop misses 105", "pill-hl", "hlt", 11)
    f.pill(394, 282, 260, 24, "× network drop loses in-flight push", "pill-hl", "hlt", 11)
    f.pill(666, 282, 270, 24, "× retry without ID stores 105 twice", "pill-hl", "hlt", 11)
    f.save()


# ================================================================ 01-problem-sizing
def fig_01_problem_sizing():
    f = Fig(
        "01-problem-sizing.svg", 980, 320,
        "Problem-level sizing pipelines for Pigeon",
        "Four calculations derived directly from product requirements: 20B daily messages yield 700K/s peak sends and 2.1M/s deliveries; 750M active devices reconnecting 45 times daily produce 390K reconnects/s; 300 B per message produces 180 TB for 30 days and 2.2 PB/year; 2M-member communities and 1M-viewer streams create 40M/s to 5B/s fan-out ceilings.",
    )
    f.header("Four ceilings derived from product targets",
             "Problem-level rates and storage volumes only, before selecting storage engines or server counts.")

    rows = [
        ("1", "SENDS & DELIVERY", "500M DAU · 20B/day", "230K/s avg · 700K/s pk", "× ~3 target devices", "2.1M deliveries/s", "ok"),
        ("2", "RECONNECT CATCH-UP", "750M devices × 45/day", "33.8B reconnects/day", "÷ 86,400 s/day", "390K reconnects/s", "new"),
        ("3", "HISTORY STORAGE", "20B/day × 300 B", "6 TB/day (1 copy)", "30 days / 1 year", "180 TB / 2.2 PB", "new"),
        ("4", "LARGE ROOM FAN-OUT", "2M × 20/s · 1M × 5K/s", "40M/s · 5B/s naive", "Push model breaks", "Needs 3 tiers", "hl"),
    ]
    for i, (num, label, c1, c2, c3, out, acc) in enumerate(rows):
        y = 72 + i * 60
        f.step(38, y + 22, num)
        f.text(58, y + 26, label, "band")
        f.rect(230, y, 174, 44, "box", 5)
        f.mono(317, y + 26, c1, "", 11.5, anchor="middle")
        f.path(f"M404,{y + 22} H426", "ln-grey")
        f.rect(430, y, 176, 44, "box", 5)
        f.mono(518, y + 26, c2, "", 11.5, anchor="middle")
        f.path(f"M606,{y + 22} H628", "ln-grey")
        f.rect(632, y, 146, 44, "cell", 5)
        f.text(705, y + 26, c3, "muted", 11.5, 600, "middle")
        f.path(f"M778,{y + 22} H800", f"ln-{acc}")
        cls = {"ok": "tint-ok", "new": "tint-new", "hl": "tint-hl"}[acc]
        tcls = {"ok": "okt", "new": "newt", "hl": "hlt"}[acc]
        f.bar_rect(804, y, 152, 44, accent=acc, cls=cls)
        f.mono(882, y + 26, out, tcls, 11.5, 700, "middle")
    f.save()


# ================================================================ 02-baseline-architecture
def fig_02_baseline_architecture():
    f = Fig(
        "02-baseline-architecture.svg", 960, 345,
        "Minimal five-component baseline architecture for Pigeon",
        "Alice's phone sends c42:105 over WebSocket to an Edge Server, which calls the Message Service. The Message Service checks membership, commits seq 105 to the Conversation Store first, acknowledges Alice, and routes live delivery to Bob's phone or Push Service for his asleep laptop.",
    )
    f.header("Baseline architecture: five components in one region",
             "Minimal working design for DMs and small groups before sharding, inbox sync, or large-room tiers.")

    # Left: Alice's phone
    f.node(24, 96, 152, 74, "Alice's phone", "WebSocket", cls="box", sub2="a1f3 · ✓ 105", accent="ok")

    # Edge Server
    f.node(236, 96, 146, 74, "Edge Server", "holds sockets", cls="box", sub2="no message state", accent="new")

    # Message Service
    f.node(442, 96, 174, 74, "Message Service", "checks member", cls="box", sub2="assigns seq = 105", accent="ok")

    # Conversation Store (cylinder)
    f.db_cylinder(682, 82, 248, 102, "Conversation Store", "c42: 102, 103, 104, 105", cls="tint-ok",
                  title_cls="okt", sub2="committed before ack")

    # Bottom: Delivery Router + Bob's devices + Push
    f.node(442, 232, 174, 68, "Delivery Router", "finds online socket", cls="box", sub2="or calls Push", accent="new")
    f.node(24, 232, 168, 68, "Bob's phone · online", "Edge → live c42:105", cls="tint-ok", accent="ok")
    f.node(704, 232, 226, 68, "Push Notification Service", "Bob's laptop asleep → alert", cls="tint-hl", accent="hl")

    # Arrows
    # 1: Alice -> Edge -> Message Service
    f.path("M176,122 H232", "ln")
    f.step(204, 106, 1)
    f.mono(204, 142, "send", "muted", 11, anchor="middle")
    f.path("M382,122 H438", "ln")

    # 2: Message Service -> Conversation Store
    f.path("M616,133 H678", "ln-ok")
    f.step(647, 114, 2)
    f.text(647, 150, "commit", "okt", 11.5, 650, "middle")

    # 3: Ack back Message Service -> Edge -> Alice
    f.path("M438,152 H386", "ln-ok")
    f.path("M232,152 H180", "ln-ok")
    f.step(410, 170, 3)
    f.mono(410, 190, "stored 105", "okt", 11, 650, anchor="middle")

    # 4: Message Service -> Delivery Router -> Bob's phone & Push
    f.path("M529,170 V228", "ln-new")
    f.step(510, 200, 4)
    f.text(542, 204, "deliver 105", "newt", 11.5, 650)

    # Router -> Edge -> Bob's phone
    f.path("M442,266 H309 V174", "ln-ok")
    f.path("M282,170 V248 H196", "ln-ok")
    f.text(236, 265, "push", "okt", 11.5, 650, "middle")

    # Router -> Push Service
    f.path("M616,266 H700", "ln-dash-hl")
    f.text(658, 256, "offline", "hlt", 11.5, 650, "middle")

    f.save()


# ================================================================ 03-conversation-log-schema
def fig_03_conversation_log_schema():
    f = Fig(
        "03-conversation-log-schema.svg", 980, 435,
        "Conversation log database layout on Shard 42 and Archive partitions",
        "Shard 42 holds conversations, members, messages, and outbox rows for c42 so one single-shard transaction locks last_seq, verifies membership and client_msg_id retry uniqueness, inserts c42:105, and writes an outbox event. Messages older than 30 days move to wide-column archive partitions keyed by (conv_id, month).",
    )
    f.header("Conversation store layout: Shard 42 (30-day hot) and ScyllaDB archive",
             "Sharding hot SQL by conv_id puts the counter, membership, messages, and outbox in one local transaction.")

    # Main hot shard panel
    f.rect(24, 68, 932, 232, "panel", 8)
    f.text(40, 90, "HOT MESSAGE STORE · SHARD 42 (sharded by conv_id · 30-day window · ~150 shards)", "band")
    f.pill(742, 74, 200, 22, "1 atomic local transaction", "pill-ok", "okt", 11)

    # Table 1: conversations
    f.rect(40, 104, 444, 72, "box", 5)
    f.text(52, 122, "conversations", "", 12.5, 700)
    f.pill(156, 108, 96, 18, "PK: conv_id", "pill-new", "newt", 10.5, mono=True)
    f.pill(372, 108, 102, 18, "FOR UPDATE", "pill-ok", "okt", 10.5, mono=True)
    f.line(40, 132, 484, 132, "div")
    f.mono(52, 148, "conv_id   kind   tier   last_seq        home_region", "muted", 10.5)
    f.rect(46, 154, 432, 18, "cell-ok", 3)
    f.mono(52, 167, "c42       dm     push   104 → 105       eu-west", "okt", 11, 650)
    f.step(478, 104, 1)

    # Table 2: members
    f.rect(500, 104, 442, 72, "box", 5)
    f.text(512, 122, "members", "", 12.5, 700)
    f.pill(584, 108, 142, 18, "PK: conv_id, user_id", "pill-new", "newt", 10.5, mono=True)
    f.line(500, 132, 942, 132, "div")
    f.mono(512, 148, "conv_id  user_id  role    joined_seq  left_seq", "muted", 10.5)
    f.mono(512, 166, "c42      alice    member  1           NULL  (active)", "", 11)

    # Table 3: messages
    f.rect(40, 188, 636, 98, "box", 5)
    f.text(52, 206, "messages", "", 12.5, 700)
    f.pill(122, 192, 120, 18, "PK: conv_id, seq", "pill-new", "newt", 10.5, mono=True)
    f.pill(250, 192, 326, 18, "UNIQUE: conv_id, sender_device, client_msg_id", "pill-hl", "hlt", 10.5, mono=True)
    f.line(40, 216, 676, 216, "div")
    f.mono(52, 232, "conv_id  seq  sender  sender_device  client_msg_id  kind   body", "muted", 10.5)
    f.mono(52, 250, "c42      104  bob     bob-phone      b9c1           text   \"Still coming?\"", "muted", 10.5)
    f.rect(46, 258, 624, 22, "cell-ok", 3)
    f.mono(52, 273, "c42      105  alice   alice-phone    a1f3           text   \"On my way\"", "okt", 10.5, 650)
    f.step(670, 188, 2)

    # Table 4: outbox
    f.rect(692, 188, 250, 98, "box", 5)
    f.text(704, 206, "outbox", "", 12.5, 700)
    f.pill(758, 192, 122, 18, "PK: conv_id, seq", "pill-new", "newt", 10.5, mono=True)
    f.line(692, 216, 942, 216, "div")
    f.mono(704, 232, "conv_id  seq  event", "muted", 10.5)
    f.mono(704, 250, "c42      104  MessageStored", "muted", 10.5)
    f.rect(698, 258, 238, 22, "cell-ok", 3)
    f.mono(704, 273, "c42      105  MessageStored", "okt", 10.5, 650)
    f.step(936, 188, 3)

    # Async copy down to Archive
    f.path("M358,300 V330", "ln-dash-new")
    f.text(370, 320, "background job copies messages > 30 days", "newt", 11.5, 600)

    # Archive panel
    f.rect(24, 334, 932, 82, "panel", 8)
    f.text(40, 356, "ARCHIVE STORE · SCYLLADB (> 30 days · ~2.2 PB/yr per copy)", "band")
    f.pill(632, 340, 310, 22, "Partition: (conv_id, month) · Cluster: seq", "pill-new", "newt", 10.5, mono=True)
    f.step(40, 388, 4)
    f.rect(62, 368, 420, 36, "tint-new", 5)
    f.mono(74, 391, "(c42, 2026-10)  →  [ seq 1 | seq 2 | … | seq 88 ]", "newt", 11.5, 650)
    f.rect(500, 368, 442, 36, "box", 5)
    f.mono(512, 391, "(c42, 2026-11)  →  [ seq 89 | seq 90 | … | seq 101 ]", "muted", 11.5)
    f.save()


# ================================================================ 04-inbox-and-registry-schema
def fig_04_inbox_and_registry_schema():
    f = Fig(
        "04-inbox-and-registry-schema.svg", 980, 425,
        "Per-user inbox store layout and Redis session registry",
        "Bob's user shard stores user_inbox_heads (advancing 8812 to 8813), daily-partitioned inbox pointers keyed by (user_id, inbox_seq) with an idempotent unique event_key, and user_convs. Redis Cluster stores sessions:bob and sessions:alice hashes with lease expiry plus edge drain sets protected by conditional conn_id delete.",
    )
    f.header("Derived delivery views: per-user inbox and Redis session registry",
             "The inbox turns 300-conversation reconnects into 1 range read; Redis routes live pushes to the exact edge.")

    # Left panel: Bob's User Shard (Inbox)
    f.rect(24, 68, 524, 336, "panel", 8)
    f.text(40, 90, "INBOX STORE · BOB'S USER SHARD (sharded by user_id · 30-day partitions)", "band")

    # user_inbox_heads
    f.rect(40, 104, 492, 62, "box", 5)
    f.text(52, 122, "user_inbox_heads", "", 12.5, 700)
    f.pill(180, 108, 96, 18, "PK: user_id", "pill-new", "newt", 10.5, mono=True)
    f.line(40, 132, 532, 132, "div")
    f.mono(52, 146, "user_id   inbox_head      oldest_retained_seq", "muted", 10.5)
    f.mono(52, 161, "bob       8812 → 8813     6200   (< 6200 triggers reset)", "okt", 11, 650)
    f.step(526, 104, 1)

    # inbox table
    f.rect(40, 178, 492, 142, "box", 5)
    f.text(52, 196, "inbox (daily)", "", 12.5, 700)
    f.pill(144, 182, 162, 18, "PK: user_id, inbox_seq", "pill-new", "newt", 10.5, mono=True)
    f.pill(312, 182, 198, 18, "UNIQUE: user_id, event_key", "pill-hl", "hlt", 10.5, mono=True)
    f.line(40, 206, 532, 206, "div")
    f.mono(52, 222, "inbox_seq  conv   seq  kind      event_key       cursor", "muted", 10.5)
    f.mono(52, 240, "8810       g7     51   message   msg:g7:51       ← laptop", "hlt", 11)
    f.rect(46, 246, 480, 20, "cell-new", 3)
    f.mono(52, 260, "8811       c42    104  message   msg:c42:104", "newt", 11)
    f.rect(46, 269, 480, 20, "cell-new", 3)
    f.mono(52, 283, "8812       g7     52   message   msg:g7:52", "newt", 11)
    f.rect(46, 292, 480, 22, "cell-ok", 3)
    f.mono(52, 307, "8813       c42    105  message   msg:c42:105     ← phone", "okt", 11, 650)
    f.step(526, 178, 2)

    # user_convs
    f.rect(40, 332, 492, 58, "box", 5)
    f.text(52, 350, "user_convs", "", 12.5, 700)
    f.pill(134, 336, 136, 18, "PK: user_id, conv_id", "pill-new", "newt", 10.5, mono=True)
    f.line(40, 359, 532, 359, "div")
    f.mono(52, 378, "bob  →  [ c42, g7, ... 298 more ]   (for chat list & reset)", "muted", 11)

    # Right panel: Redis Session Registry
    f.rect(568, 68, 388, 336, "panel", 8)
    f.text(584, 90, "SESSION REGISTRY · REDIS CLUSTER (in-memory)", "band")

    # sessions:bob
    f.rect(584, 104, 356, 92, "box", 5)
    f.mono(596, 123, "HASH  sessions:bob", "newt", 12, 700)
    f.line(584, 132, 940, 132, "div")
    f.rect(590, 138, 344, 24, "cell-ok", 3)
    f.mono(596, 154, "bob-phone   → edge-1, k91, exp +90s", "okt", 11, 650)
    f.rect(590, 166, 344, 24, "cell-hl", 3)
    f.mono(596, 182, "bob-laptop  → (none → Push Service)", "hlt", 11)
    f.step(934, 104, 3)

    # sessions:alice
    f.rect(584, 208, 356, 86, "box", 5)
    f.mono(596, 227, "HASH  sessions:alice", "newt", 12, 700)
    f.line(584, 236, 940, 236, "div")
    f.mono(596, 254, "alice-phone  → edge-3, k44  (sender)", "muted", 11)
    f.rect(590, 262, 344, 24, "cell-ok", 3)
    f.mono(596, 278, "alice-tablet → edge-5, k78, exp +90s", "okt", 11, 650)

    # edge drain set + CAS guard
    f.rect(584, 306, 356, 84, "box", 5)
    f.mono(596, 325, "SET  edge:edge-1   (graceful drain)", "muted", 11.5, 650)
    f.mono(596, 343, "{ (bob, bob-phone), (carol, c-phone), … }", "muted", 10.5)
    f.line(584, 353, 940, 353, "div")
    f.mono(596, 375, "Lua CAS: HDEL only if conn_id matches", "hlt", 11, 650)
    f.step(934, 306, 4)

    f.save()


# ================================================================ 05-reconnect-sync
def fig_05_reconnect_sync():
    f = Fig(
        "05-reconnect-sync.svg", 960, 415,
        "Subscribe-then-replay reconnect sequence for Bob's laptop",
        "Bob's laptop wakes with cursor 8810. Edge 2 registers the session before reading the inbox, buffers arriving live entry 8814 during the sync read of 8811 to 8813, delivers entries in order with deduplication, and the laptop saves messages and cursor 8814 in one local SQLite transaction.",
    )
    f.header("Reconnect sync: register session first, then replay from cursor 8810",
             "Registering before reading closes the missed-message window; one local transaction prevents skipped messages.")

    # Lifelines
    actors = [
        (110, "Bob's laptop", "cursor = 8810"),
        (360, "Edge 2", "new connection"),
        (610, "Session Registry", "sessions:bob"),
        (835, "Inbox & Hot Store", "bob · c42 · g7"),
    ]
    for x, title, sub in actors:
        f.node(x - 86, 68, 172, 46, title, sub, cls="box", title_size=13, sub_size=11)
        f.line(x, 114, x, 348, "div")

    # Step 1: Connect + Register BEFORE sync
    f.path("M110,140 H354", "ln")
    f.mono(232, 134, "WSS connect + auth", "muted", 11, anchor="middle")
    f.path("M360,152 H604", "ln-ok")
    f.mono(482, 146, "HSET laptop → edge-2, k99", "okt", 11, 650, anchor="middle")
    f.step(360, 152, 1)
    f.pill(380, 162, 164, 20, "buffer live deliveries", "pill-new", "newt", 10.5)

    # Step 2: sync(after=8810) -> Inbox + Hot Store
    f.path("M110,198 H354", "ln-new")
    f.mono(232, 192, "sync(after=8810, limit=500)", "newt", 11, 650, anchor="middle")
    f.path("M360,210 H829", "ln-new")
    f.mono(595, 204, "range read 8811..8813 + batch fetch (c42:104, g7:52, c42:105)", "newt", 11, anchor="middle")
    f.path("M835,232 H366", "ln-dash-new")
    f.mono(595, 226, "3 messages returned", "muted", 11, anchor="middle")
    f.step(360, 210, 2)

    # Step 3: Live 8814 arrives mid-sync, buffered then flushed in order
    f.rect(368, 242, 224, 26, "tint-hl", 4)
    f.mono(480, 259, "live 8814 arrives → buffered", "hlt", 11, 650, anchor="middle")
    f.path("M354,282 H116", "ln-ok")
    f.mono(235, 276, "8811, 8812, 8813, then 8814", "okt", 11, 650, anchor="middle")
    f.text(235, 297, "(drops any buffered seq ≤ 8813)", "muted", 10.5, anchor="middle")
    f.step(360, 282, 3)

    # Step 4: Local SQLite atomic commit
    f.bar_rect(26, 306, 260, 44, accent="ok", cls="tint-ok")
    f.text(158, 324, "One local SQLite transaction", "okt", 12, 700, "middle")
    f.mono(158, 341, "file by seq + cursor 8810 → 8814", "okt", 11, anchor="middle")
    f.step(26, 328, 4)

    # Bottom reset strip
    f.line(24, 364, 936, 364, "div")
    f.pill(24, 375, 134, 24, "away > 30 days", "pill-hl", "hlt", 11)
    f.mono(170, 391, "cursor < oldest_retained (6200) → reset → load conv list + newest page + set cursor = inbox_head", "muted", 11)
    f.save()


# ================================================================ 06-receipts-and-multidevice
def fig_06_receipts_and_multidevice():
    f = Fig(
        "06-receipts-and-multidevice.svg", 960, 365,
        "Watermark receipts and cross-device unread clearing",
        "Bob's phone sends debounced delivered(c42, 105) to raise delivered_through to 105 and send Alice one receipt covering all messages up to 105. Reading c42:105 raises read_through to 105, appends read_state into Bob's inbox so his laptop clears its unread badge, and sends a throttled read receipt to Alice. Bottom shows group g7 read_state rows for bob, carol, and dan.",
    )
    f.header("Receipts as monotonic watermarks and multi-device badge sync",
             "One position covers any number of messages; read state flows through Bob's own inbox to clear his laptop.")

    # Top flow
    f.node(24, 78, 184, 62, "Bob's phone", "1. delivered(c42, 105)", cls="box", sub2="2. read(c42, 105)", accent="ok")
    f.path("M208,109 H262", "ln-ok")
    f.step(235, 93, 1)

    # read_state table
    f.rect(266, 70, 352, 82, "box", 5)
    f.text(278, 88, "read_state", "", 12.5, 700)
    f.pill(354, 74, 146, 18, "PK: conv_id, user_id", "pill-new", "newt", 10.5, mono=True)
    f.pill(506, 74, 104, 18, "monotonic MAX", "pill-ok", "okt", 10.5)
    f.line(266, 98, 618, 98, "div")
    f.mono(278, 114, "conv  user  delivered_through  read_through", "muted", 10.5)
    f.rect(272, 122, 340, 22, "cell-ok", 3)
    f.mono(278, 137, "c42   bob   103 → 105          103 → 105", "okt", 11, 650)

    # Branch to Alice's inbox & Bob's inbox
    f.path("M618,96 H692", "ln-ok")
    f.step(655, 80, 2)
    f.node(696, 68, 240, 56, "Alice's inbox → devices", "receipt(c42, bob, 105)", cls="tint-ok",
           sub2="marks ≤105 ✓✓ & read", accent="ok", title_size=12.5, sub_size=11)

    f.path("M618,134 H692", "ln-new")
    f.step(655, 150, 3)
    f.node(696, 134, 240, 56, "Bob's inbox → laptop", "read_state(c42, 105)", cls="tint-new",
           sub2="clears unread badge on laptop", accent="new", title_size=12.5, sub_size=11)

    # Bottom: Group g7 read_state panel
    f.rect(24, 212, 912, 134, "panel", 8)
    f.text(40, 234, "GROUP g7 · ALICE SENT MESSAGE 118 (PER-MEMBER WATERMARKS)", "band")

    f.rect(40, 246, 464, 86, "box", 5)
    f.mono(56, 264, "member    delivered_through   read_through   status for 118", "muted", 10.5)
    f.line(40, 272, 504, 272, "div")
    f.mono(56, 290, "bob       118                 118            read", "okt", 11, 650)
    f.mono(56, 308, "carol     118                 115            delivered, unread", "newt", 11)
    f.mono(56, 326, "dan       112                 112            not yet delivered", "hlt", 11, 650)

    # Rule box on right
    f.bar_rect(526, 246, 394, 86, accent="new", cls="box")
    f.text(544, 268, "Group tick rule (small groups only)", "", 12.5, 700)
    f.mono(544, 289, "✓✓ when min(delivered_through) ≥ 118", "okt", 11)
    f.mono(544, 308, "read when min(read_through) ≥ 118", "newt", 11)
    f.text(544, 325, "Dan is at 112 → 118 still shows one tick.", "hlt", 11.5, 600)
    f.save()


# ================================================================ 07-channel-tier
def fig_07_channel_tier():
    f = Fig(
        "07-channel-tier.svg", 980, 440,
        "Channel tier delivery for a 2M-member community",
        "Bob posts #general:9001 in rustlang. Message Service commits only the channel log with zero inbox writes. The Community Process updates channel_heads and sends one copy per relay; 14 relays push live to 20K active sessions and batched unread summaries to 180K passive sessions. When passive Carol opens rustlang, she checks channel_heads and reads #general through a request-coalesced history cache.",
    )
    f.header("Channel tier: rustlang (2M members, 200K online, zero inbox writes)",
             "Work scales with ~20K active viewers via relays instead of 2M per-member inbox appends.")

    # Top path: Bob -> Message Service -> Community Process
    f.node(24, 78, 124, 60, "Bob", "#general post", cls="box", accent="grey")
    f.path("M148,108 H178", "ln")
    f.node(182, 78, 166, 60, "Message Service", "log #general:9001", cls="box", sub2="tier = channel", accent="ok")
    f.path("M348,108 H378", "ln-ok")
    f.node(382, 68, 198, 80, "Community Process", "rustlang · 2M members", cls="tint-new",
           sub2="200K sessions tracked", accent="new")
    f.pill(188, 146, 152, 22, "× 0 inbox writes", "pill-hl", "hlt", 11)

    # Step 1: 14 Relays + active/passive dots
    f.step(602, 108, 1)
    relays = [(66, "relay 1"), (120, "relay 2"), (188, "relay 14")]
    for y, name in relays:
        f.path(f"M580,108 C610,108 614,{y + 20} 636,{y + 20}", "ln-new")
        f.node(640, y, 128, 40, name, "≤15K sessions", cls="box", title_size=12, sub_size=10.5)
        f.line(768, y + 20, 784, y + 20, "div")
        for j in range(9):
            f.circle(794 + j * 18, y + 20, 5.5, "pt-on" if j == 0 else "pt-off")
    f.text(704, 178, "⋮  14 relays", "muted", 12, anchor="middle")
    f.text(866, 178, "⋮", "muted", 15, anchor="middle")

    # Legend for active/passive (stacked vertically so right edge never clips)
    f.circle(648, 244, 5.5, "pt-on")
    f.text(660, 248, "active (~20K): open channel pushed live", "okt", 11.5, 600)
    f.circle(648, 266, 5.5, "pt-off")
    f.text(660, 270, "passive (~180K): batched unread summary", "muted", 11.5)

    # Step 2: Channel Heads
    f.path("M481,148 V192", "ln-new")
    f.step(462, 170, 2)
    f.db_cylinder(382, 196, 198, 70, "Channel Heads", "#general → 9001", cls="tint-ok",
                  title_cls="okt", sub2="everyone_seq → 9001", title_size=12.5, sub_size=10.5)

    # Comparison badge on left
    f.bar_rect(24, 186, 324, 78, accent="ok", cls="box")
    f.text(40, 208, "Cost per message in #general", "", 12.5, 700)
    f.mono(40, 228, "Channel tier: ~20K pushes + 1 head", "okt", 11, 650)
    f.mono(40, 247, "Push tier:    2M inbox writes (40M/s)", "hlt", 11)

    # Bottom panel: Carol passive -> active
    f.rect(24, 286, 932, 134, "panel", 8)
    f.text(40, 308, "PASSIVE CAROL OPENS RUSTLANG", "band")

    f.node(40, 322, 236, 80, "Read channel_heads", "#general → 9001", cls="box",
           sub2="#help → 412", mono_sub=True, accent="new")
    f.step(40, 322, 3)
    f.path("M276,362 H320", "ln-new")

    f.node(324, 322, 266, 80, "Compare with read positions", "#general 8990 < 9001 (unread)", cls="tint-ok",
           sub2="#help    412 = 412  (read)", mono_sub=True, accent="ok")
    f.path("M590,362 H634", "ln-ok")

    f.node(638, 322, 302, 80, "Coalesced History Cache", "routed by channel_id (consistent hash)", cls="box",
           sub2="50K opens → 1 DB read · subscribe active", accent="ok")
    f.step(638, 322, 4)
    f.save()


# ================================================================ 08-live-room
def fig_08_live_room():
    f = Fig(
        "08-live-room.svg", 980, 395,
        "Live tier architecture for a 1M-viewer stream chat",
        "Five thousand incoming messages per second pass through write filters to a single in-memory origin for live:nova that keeps moderator messages and samples up to 20 messages per 100 ms frame. Ten regional relays forward frames to 100 edges serving 10K viewers each. Each viewer has an 8-frame queue that drops its oldest frame when full.",
    )
    f.header("Live tier: live:nova (1M viewers, 5,000 sends/s, drop-oldest queues)",
             "Drops durability and per-message delivery on the hot path so slow viewers never stall the stream.")

    # Top horizontal pipeline
    f.node(24, 96, 118, 66, "Viewers write", "5,000 msgs/s", cls="box", sub2="hype spike", accent="grey")
    f.path("M142,129 H168", "ln")

    f.octagon(172, 92, 152, 74, "Write Filters", "rate · slow · mod", cls="tint-hl", title_cls="hlt")
    f.step(172, 92, 1)
    f.path("M324,129 H354", "ln-hl")

    f.node(358, 86, 174, 86, "Origin · live:nova", "in-memory · no SQL", cls="tint-new",
           sub2="≤20 msgs / 100 ms frame", accent="new")
    f.step(358, 86, 2)

    # Async log off hot path
    f.path("M445,172 V204", "ln-dash")
    f.kafka_log(358, 208, 174, 46, "Replay & Mod Log", "async off hot path", accent="grey")

    # 10 Regional Relays -> 100 Edges
    f.path("M532,129 H566", "ln-new")
    f.stack(574, 98, 154, 66, "10 Regional Relays", "last 50 msgs in RAM", "10 frames/s each", accent="new")
    f.step(574, 98, 3)

    f.path("M728,129 H766", "ln-ok")
    f.stack(774, 98, 174, 66, "100 Edge Servers", "serialize frame once", "10K viewers · 2.4 Gbit/s", cls="tint-ok", accent="ok")

    # Bottom left: 8-frame drop-oldest viewer queue
    f.rect(24, 274, 574, 102, "panel", 8)
    f.text(40, 296, "ONE SLOW VIEWER'S SEND QUEUE ON EDGE (BOUNDED AT 8 FRAMES)", "band")
    f.step(578, 290, 4)
    for i in range(8):
        cls = "cell-hl" if i == 0 else "cell"
        tcls = "hlt" if i == 0 else ""
        f.cell(40 + i * 56, 308, 48, 36, f"f{i + 1}", None, cls=cls, top_cls=tcls)
    f.path("M534,326 H494", "ln-ok")
    f.mono(542, 331, "f9", "okt", 13, 700)
    f.text(64, 363, "× f1 dropped", "hlt", 11.5, 700, "middle")
    f.text(146, 363, "so f9 fits without blocking the relay or healthy viewers", "muted", 11.5)

    # Bottom right: bandwidth box
    f.bar_rect(616, 274, 340, 102, accent="new", cls="box")
    f.text(632, 296, "Live-stream fan-out math", "", 12.5, 700)
    f.mono(632, 317, "origin: 10 frames/s × 10 relays = 100/s", "", 11)
    f.mono(632, 336, "edge:   10K × 10/s × 3 KB ≈ 2.4 Gbit/s", "okt", 11, 650)
    f.mono(632, 355, "stream: 100 edges ≈ 240 Gbit/s egress", "hlt", 11, 650)
    f.save()


# ================================================================ 09-presence-and-leases
def fig_09_presence_and_leases():
    f = Fig(
        "09-presence-and-leases.svg", 980, 445,
        "Watcher-only presence fan-out and lease-plus-grace timeline",
        "Band A compares pushing Alice's offline event to all 300 contacts (35M pushes/s fleet-wide) against pushing only to the 2 edges currently displaying Alice (0.35M pushes/s). Band B shows how a 90 s session lease plus a 30 s offline grace window hides brief mobile handovers while automatically clearing crashed edges within 2 minutes.",
    )
    f.header("Presence: watcher-only push (100× less fan-out) and lease expiry",
             "Leases remove ghost online users after edge crashes; the 30 s grace window hides mobile network handovers.")

    # Band A left: naive push to 300 contacts
    f.rect(24, 66, 456, 186, "panel", 8)
    f.text(40, 88, "PUSH TO ALL 300 CONTACTS (35M PUSHES/S)", "band")
    f.node(40, 126, 146, 56, "Alice offline", "lease expires", cls="tint-hl", accent="hl", title_size=12.5)
    for i in range(6):
        y = 98 + i * 18
        cls = "cell-hl" if i == 5 else "cell"
        lbl = "+295 more" if i == 5 else f"contact {i + 1}"
        f.rect(328, y, 134, 15, cls, 3)
        f.text(395, y + 11.5, lbl, "hlt" if i == 5 else "muted", 10, anchor="middle")
        f.path(f"M186,154 C254,154 254,{y + 7.5} 325,{y + 7.5}", "ln-dash-hl", arrow=False)
    f.pill(40, 218, 422, 22, "× 115K changes/s × 300 contacts ≈ 35M pushes/s (16× peak delivery)", "pill-hl", "hlt", 10.5)

    # Band A right: watcher-only push
    f.rect(500, 66, 456, 186, "panel", 8)
    f.text(516, 88, "PUSH TO WATCHERS ONLY (0.35M PUSHES/S)", "band")
    f.node(516, 126, 126, 56, "Alice offline", "after 30 s grace", cls="box", accent="ok", title_size=12.5)
    f.path("M642,154 H664", "ln-ok")
    f.rect(668, 102, 160, 100, "box-new", 5)
    f.mono(748, 120, "presence:alice", "newt", 11.5, 700, "middle")
    f.line(668, 128, 828, 128, "div")
    f.mono(678, 146, "edge-1: bob", "", 11)
    f.text(678, 160, "chat open", "muted", 10.5)
    f.mono(678, 180, "edge-4: carol", "", 11)
    f.text(678, 194, "list on screen", "muted", 10.5)
    f.node(858, 108, 82, 36, "edge 1", cls="tint-ok", title_size=12)
    f.node(858, 160, 82, 36, "edge 4", cls="tint-ok", title_size=12)
    f.path("M828,142 C842,142 842,126 854,126", "ln-ok")
    f.path("M828,166 C842,166 842,178 854,178", "ln-ok")
    f.pill(516, 218, 424, 22, "✓ 115K changes/s × ~3 watchers ≈ 0.35M pushes/s (100× reduction)", "pill-ok", "okt", 10.5)
    f.step(668, 102, 1)

    # Band B: Lease + 30s grace Gantt timeline
    f.rect(24, 268, 932, 160, "panel", 8)
    f.text(40, 290, "SESSION LEASE (90 s) + OFFLINE GRACE WINDOW (30 s)", "band")
    def tx(sec):
        return 210 + sec * 4.6

    f.line(tx(0), 320, tx(150), 320, "div")
    for s in (0, 30, 60, 90, 120, 150):
        x = tx(s)
        f.line(x, 316, x, 414, "div")
        f.mono(x, 310, f"{s}s", "muted", 10.5, anchor="middle")

    # Row 1: Mobile Wi-Fi -> Cellular handover
    f.text(40, 346, "Wi-Fi → cellular", "", 12, 650)
    f.text(40, 361, "handover", "muted", 11)
    f.rect(tx(0), 332, tx(30) - tx(0), 24, "tint-ok", 4)
    f.text((tx(0) + tx(30)) / 2, 348, "heartbeats", "okt", 10.5, 600, "middle")
    f.rect(tx(30), 332, tx(45) - tx(30), 24, "cell-new", 4)
    f.text((tx(30) + tx(45)) / 2, 348, "drop", "newt", 10, 600, "middle")
    f.rect(tx(45), 332, tx(150) - tx(45), 24, "tint-ok", 4)
    f.text((tx(45) + tx(150)) / 2, 348, "reconnected within lease → stays ONLINE (zero flicker)", "okt", 11, 650, "middle")
    f.step(tx(45), 332, 2)

    # Row 2: Edge crash (no disconnect hook)
    f.text(40, 392, "Edge crashes", "hlt", 12, 650)
    f.text(40, 407, "no cleanup hook", "muted", 11)
    f.rect(tx(0), 378, tx(90) - tx(0), 24, "cell", 4)
    f.text((tx(0) + tx(90)) / 2, 394, "unrenewed lease counts down (90 s)", "muted", 11, anchor="middle")
    f.rect(tx(90), 378, tx(120) - tx(90), 24, "cell-new", 4)
    f.text((tx(90) + tx(120)) / 2, 394, "30 s grace", "newt", 10.5, 650, "middle")
    f.rect(tx(120), 378, tx(150) - tx(120), 24, "tint-hl", 4)
    f.text((tx(120) + tx(150)) / 2, 394, "OFFLINE", "hlt", 11, 700, "middle")
    f.step(tx(120), 378, 3)
    f.save()


# ================================================================ 10-e2ee
def fig_10_e2ee():
    f = Fig(
        "10-e2ee.svg", 980, 415,
        "End-to-end encryption: 1:1 client fan-out versus group sender keys",
        "In 1:1 conversation c42, Alice encrypts message 105 three times using pairwise Double Ratchet sessions, the server checks the device-list version and stores opaque ciphertexts in per-device queues deleted on ack. In group g7 (24 devices), Alice sends her sender key pairwise once, then sends one ciphertext per message that the server fans out; when Dan leaves at g7:120, every remaining sender rotates pairwise.",
    )
    f.header("End-to-end encryption: 1:1 client fan-out vs. group sender keys",
             "Server sees only ciphertext; sender keys avoid O(devices) encryption per group message until someone leaves.")

    # Left panel: 1:1 client fan-out
    f.rect(24, 68, 456, 326, "panel", 8)
    f.text(40, 90, "1:1 IN c42 · CLIENT FAN-OUT (3 CIPHERTEXTS)", "band")

    f.node(40, 108, 128, 56, "Alice's phone", "encrypts 3×", cls="box", accent="new", title_size=12.5)
    f.step(40, 108, 1)
    chips = ["ct → bob-phone", "ct → bob-laptop", "ct → alice-tablet"]
    for i, c in enumerate(chips):
        y = 182 + i * 32
        f.rect(40, y, 128, 24, "cell-new", 4)
        f.mono(104, y + 16, c, "newt", 10.5, anchor="middle")
    f.path("M104,164 V178", "ln-new")
    f.path("M168,226 H196", "ln")

    f.octagon(200, 184, 134, 84, "Device-List", "check + seq 105", cls="tint-hl", title_cls="hlt", cut=11)
    f.text(267, 284, "per-device queues", "muted", 10.5, anchor="middle")
    f.text(267, 298, "deleted on ack", "muted", 10.5, anchor="middle")
    f.step(267, 180, 2)

    devs = ["Bob's phone", "Bob's laptop", "Alice's tablet"]
    for i, d in enumerate(devs):
        y = 148 + i * 54
        f.node(358, y, 108, 40, d, cls="box", title_size=11.5, accent="ok")
        f.path(f"M334,226 C346,226 346,{y + 20} 354,{y + 20}", "ln-ok")

    f.pill(40, 344, 426, 32, "Stale device list → rejected with current device list attached", "pill-hl", "hlt", 11)

    # Right panel: Group g7 sender keys
    f.rect(500, 68, 456, 326, "panel", 8)
    f.text(516, 90, "GROUP g7 (12 MEMBERS · 24 DEVICES) · SENDER KEYS", "band")

    # Step A: setup
    f.text(516, 114, "Once per sender (and after any member leaves):", "muted", 11.5)
    f.node(516, 126, 116, 48, "Alice's phone", cls="box", title_size=12, accent="new")
    f.path("M632,150 H656", "ln-new")
    f.node(660, 126, 132, 48, "Sender Key", "23 pairwise copies", cls="tint-new", accent="new", title_size=12, sub_size=10.5)
    f.path("M792,150 H814", "ln-new")
    for j in range(23):
        f.circle(824 + (j % 8) * 15, 136 + (j // 8) * 14, 4, "pt-new")
    f.text(880, 186, "23 devices", "muted", 10.5, anchor="middle")
    f.step(660, 126, 3)

    # Step B: every message
    f.text(516, 212, "Every message afterward:", "muted", 11.5)
    f.node(516, 224, 116, 48, "Alice's phone", cls="box", title_size=12, accent="ok")
    f.path("M632,248 H656", "ln-ok")
    f.node(660, 224, 132, 48, "1 Ciphertext", "server fans out", cls="tint-ok", accent="ok", title_size=12, sub_size=10.5)
    f.path("M792,248 H814", "ln-ok")
    for j in range(23):
        f.circle(824 + (j % 8) * 15, 234 + (j // 8) * 14, 4, "pt-on")
    f.text(880, 284, "same bytes", "okt", 10.5, 600, anchor="middle")
    f.step(660, 224, 4)

    # Rotation cost warning
    f.bar_rect(516, 310, 424, 68, accent="hl", cls="tint-hl")
    f.text(532, 332, "Dan leaves at g7:120 → forward secrecy rotation", "hlt", 12, 700)
    f.text(532, 350, "Every remaining member creates a new sender key and sends it", "muted", 11)
    f.text(532, 366, "pairwise on next send (~2,000 msgs/sender in a 1K-member group).", "muted", 11)
    f.save()


# ================================================================ 11-multi-region
def fig_11_multi_region():
    f = Fig(
        "11-multi-region.svg", 980, 405,
        "Multi-region conversation homing and regional failover fencing",
        "Conversation c42 is homed in EU while Bob connects locally in US. Bob's send crosses to EU for single-writer sequence assignment, replicates synchronously to nearby EU-B for zero data loss, and asynchronously replicates MessageStored via Kafka to US fan-out for Bob's inbox and edge. A 3-region consensus lease fences region failover.",
    )
    f.header("Multi-region homing: single writer per conversation, local user inboxes",
             "Cross-region sends pay one RTT to the conversation's home; a 3-region lease fences region failover.")

    # Top consensus lease
    f.octagon(340, 62, 300, 42, "3-Region Consensus Lease", "home(c42) = EU · epoch 4", cls="tint-hl", title_cls="hlt", cut=10)
    f.step(642, 83, 4)

    # Left swimlane: Region EU
    f.rect(24, 152, 456, 214, "panel", 8)
    f.text(40, 174, "REGION EU · c42 HOME REGION (seq OWNER)", "band")

    f.node(40, 192, 144, 54, "EU Message Svc", "assigns seq 106", cls="box", accent="ok", title_size=12.5)
    f.db_cylinder(220, 186, 122, 66, "EU Hot Shard", "c42 primary", cls="tint-ok", title_cls="okt", title_size=12)
    f.db_cylinder(356, 186, 110, 66, "EU-B + Witness", "2-of-3 · +15 ms", cls="box-new", title_cls="newt", title_size=11, sub_size=10)

    f.path("M184,219 H216", "ln-ok")
    f.path("M342,219 H353", "ln-new")
    f.step(200, 203, 2)

    f.kafka_log(40, 294, 204, 52, "EU Kafka (conv_id)", "MessageStored(c42, 106)", accent="new")
    # Clean outbox path from EU Hot Shard down then left into EU Kafka
    f.path("M252,252 V276 H142 V290", "ln-grey")
    f.text(200, 271, "outbox relay", "muted", 10.5, anchor="middle")
    f.node(266, 294, 198, 52, "Alice's EU Inbox & Edge", "local delivery (< 155 ms)", cls="tint-ok", accent="ok", title_size=12)
    f.path("M244,320 H262", "ln-ok")

    # Right swimlane: Region US
    f.rect(500, 152, 456, 214, "panel", 8)
    f.text(516, 174, "REGION US · BOB'S HOME REGION", "band")

    f.node(774, 192, 166, 54, "Bob · US Edge", "local WSS conn", cls="box", accent="new", title_size=12.5)
    f.kafka_log(516, 294, 194, 52, "US Kafka Mirror", "async replication", accent="new")
    f.node(736, 294, 204, 52, "US Fan-out & Bob Inbox", "local inbox + push to edge", cls="tint-ok", accent="ok", title_size=12)

    # Cross-region send arrow cleanly in the open corridor ABOVE both panels, entering left of EU Message Svc
    f.path("M857,192 V128 H30 V219 H36", "ln-hl")
    f.pill(390, 116, 202, 24, "send (+80–100 ms RTT)", "pill-hl", "hlt", 11)
    f.step(372, 128, 1)

    # Cross-region Kafka mirror cleanly BELOW panels
    f.path("M142,346 V382 H612 V350", "ln-dash-new")
    f.step(486, 382, 3)
    f.text(360, 396, "async event mirror (EU → US)", "newt", 11, 600, "middle")
    f.path("M710,320 H732", "ln-ok")
    f.path("M857,294 V250", "ln-ok")

    # Lease lines down to EU and US (passing cleanly behind/outside corridor)
    f.path("M360,104 V152", "ln-dash-hl", arrow=False)
    f.path("M620,104 V152", "ln-dash", arrow=False)
    f.save()


# ================================================================ 12-evolved-architecture
def fig_12_evolved_architecture():
    f = Fig(
        "12-evolved-architecture.svg", 1040, 610,
        "Full evolved architecture of Pigeon across three planes",
        "Complete synthesis architecture after Sections 3 through 9: Plane 1 holds 1,400 stateless Edge Servers, Presence Shards, and Push Notification handoff; Plane 2 holds Message Service, Kafka, Push-tier Fan-out Workers, Channel-tier Community Processes and Relays with Coalesced Cache, and an isolated Live-tier Origin and Relay tree; Plane 3 holds 150 Hot Message Shards, ScyllaDB Archive, 150 Inbox Shards, Redis Session Registry, E2EE Key Directory, and 3-Region Home Leases.",
    )
    f.header("Full evolved architecture: three planes, three delivery tiers",
             "Every component added across Sections 3 through 9, separated by durability and fan-out guarantees.")

    # PLANE 1: Edge, Presence & Push
    f.rect(20, 64, 1000, 114, "panel", 8)
    f.text(36, 84, "PLANE 1 · EDGE CONNECTIVITY, PRESENCE & PUSH ALERTS", "band")

    f.node(36, 98, 134, 66, "Client Devices", "200M peak WSS", cls="box", sub2="sort by seq", accent="ok", title_size=12.5)
    f.path("M170,131 H206", "ln")
    f.stack(214, 102, 200, 62, "1,400 Stateless Edges", "200K conns · 6.7M hb/s", "sync + bounded queues", cls="tint-ok", accent="ok", title_size=12.5, sub_size=10.5)
    f.step(190, 116, 1)

    f.path("M414,131 H468", "ln-new")
    f.stack(476, 102, 186, 62, "Presence Shards", "90 s lease + 30 s grace", "watcher-only (0.35M/s)", cls="box", accent="new", title_size=12.5, sub_size=10.5)

    f.node(722, 98, 144, 66, "Push Service", "APNs / FCM", cls="box", sub2="collapsed alerts", accent="hl", title_size=12.5)
    f.node(884, 98, 120, 66, "Media Storage", "presigned URLs", cls="box-dash", sub2="bypass chat", title_size=12, sub_size=10.5)

    # PLANE 2: Core Messaging & Three Delivery Tiers (generous corridor between Plane 1 & 2)
    f.rect(20, 214, 1000, 184, "panel", 8)
    f.text(1004, 234, "PLANE 2 · MESSAGING & THREE TIERS", "band", anchor="end")

    # Left column inside Plane 2: Message Service + Kafka
    f.stack(44, 254, 144, 56, "Message Service", "FOR UPDATE seq", "E2EE device check", cls="tint-ok", accent="ok", title_size=12, sub_size=10.5)
    f.step(44, 254, 2)
    f.kafka_log(44, 330, 152, 48, "Kafka (conv)", "MessageStored", accent="new")

    # Tier 1: Push Tier
    f.rect(224, 248, 240, 134, "box", 6)
    f.text(236, 266, "PUSH TIER (DMs & ≤1K groups)", "okt", 11, 700)
    f.stack(236, 282, 208, 44, "Fan-out Workers", "inbox append + registry push", cls="tint-ok", accent="ok", title_size=11.5, sub_size=10)
    f.node(236, 334, 216, 36, "ReadState Watermarks", "delivered_through · read_through", cls="box", title_size=11.5, sub_size=10)
    f.step(224, 302, 3)

    # Tier 2: Channel Tier
    f.rect(482, 248, 258, 134, "box", 6)
    f.text(494, 266, "CHANNEL TIER (2M communities)", "newt", 11, 700)
    f.node(494, 276, 112, 46, "Community Proc", "active/passive", cls="tint-new", accent="new", title_size=11.5, sub_size=10)
    f.stack(618, 280, 104, 42, "14 Relays", "≤15K each", cls="box", accent="new", title_size=11.5, sub_size=10)
    f.path("M606,299 H614", "ln-new")
    f.node(494, 334, 234, 36, "Channel Heads + Coalesced Cache", "consistent-hashed history reads", cls="box", title_size=11, sub_size=10)
    f.step(482, 302, 4)

    # Tier 3: Live Tier (isolated)
    f.rect(758, 248, 246, 134, "box-dash", 6)
    f.text(770, 266, "LIVE TIER (1M stream · isolated)", "hlt", 11, 700)
    f.octagon(770, 276, 102, 46, "Write Filters", "rate · mod", cls="tint-hl", title_cls="hlt", cut=8, title_size=11, sub_size=10)
    f.node(882, 276, 110, 46, "Live Origin", "100 ms frames", cls="tint-hl", accent="hl", title_size=11.5, sub_size=10)
    f.path("M872,299 H878", "ln-hl")
    f.node(770, 334, 222, 36, "10 Relays → 100 Edges (8-frame Q)", "lossy · async replay log only", cls="box", accent="hl", title_size=11, sub_size=10)
    f.step(758, 302, 5)

    # Clean bus connectors in corridor y=184..206 between Plane 1 & Plane 2
    # Edges -> Message Service (send)
    f.path("M252,164 V196 H116 V246", "ln-ok")
    # Push Tier -> Edges (live deliver)
    f.path("M340,248 V168", "ln-ok")
    # Push Tier -> Push Service (offline alert) via open corridor y=194
    f.path("M404,248 V194 H794 V168", "ln-dash-hl")
    # Channel Tier (Relays) -> Edges via open corridor y=204
    f.path("M628,248 V204 H374 V168", "ln-new")
    # Kafka -> Push Tier & Channel Tier
    f.path("M196,354 H220", "ln-new")
    f.path("M196,368 C290,392 430,392 478,364", "ln-new")

    # PLANE 3: Authoritative & Derived Storage (generous corridor y=398..434)
    f.rect(20, 436, 1000, 152, "panel", 8)
    f.text(1004, 456, "PLANE 3 · STORAGE & FENCING", "band", anchor="end")
    f.step(36, 514, 6)

    f.db_cylinder(54, 472, 162, 92, "150 Hot Shards", "conv_id · 30d (180 TB)", cls="tint-ok", title_cls="okt", sub2="messages + outbox", title_size=12, sub_size=10.5)
    f.path("M216,518 H240", "ln-dash-new")
    f.db_cylinder(244, 472, 146, 92, "ScyllaDB Archive", "(conv_id, month)", cls="box-new", title_cls="newt", sub2="2.2 PB/yr per copy", title_size=12, sub_size=10.5)

    f.db_cylinder(412, 472, 162, 92, "150 Inbox Shards", "user_id · 30d (77 TB)", cls="tint-new", title_cls="newt", sub2="daily partitions", title_size=12, sub_size=10.5)
    f.db_cylinder(596, 472, 148, 92, "Redis Registry", "sessions:{user}", cls="box-new", title_cls="newt", sub2="2.1M lookups/s", title_size=12, sub_size=10.5)
    f.db_cylinder(764, 472, 114, 92, "Key Directory", "X3DH prekeys", cls="box", sub2="device lists", title_size=11.5, sub_size=10.5)
    f.octagon(894, 482, 110, 72, "Home Lease", "3-region fence", cls="tint-hl", title_cls="hlt", cut=10, title_size=11.5, sub_size=10.5)

    # Clean vertical/bus connections Plane 2 <-> Plane 3 (zero crossings through boxes!)
    # Message Service -> 150 Hot Shards along left gutter x=30
    f.path("M44,282 H30 V420 H94 V468", "ln-ok")
    # 150 Hot Shards outbox relay -> Kafka
    f.path("M142,472 V382", "ln-new")
    # Push Tier -> 150 Inbox Shards (append) and Redis Registry (session lookup) via corridor y=416
    f.path("M388,382 V416 H493 V468", "ln-new")
    f.path("M426,382 V408 H670 V468", "ln-grey")
    f.save()


# ================================================================ 13-growth-stages
def fig_13_growth_stages():
    f = Fig(
        "13-growth-stages.svg", 980, 330,
        "Four-stage schematic growth staircase for Pigeon",
        "Schematic migration staircase from Stage 1 single SQL database and WebSocket servers with dense sequence numbers from day one, to Stage 2 stateless edges, outbox, Kafka, registry, and per-user inbox, to Stage 3 150 sharded hot stores, ScyllaDB archive, channel relays, and watcher presence, to Stage 4 multi-region homing, per-conversation E2EE, and isolated live chat.",
    )
    f.header("Evolution stages: add each layer only when a measured trigger hits",
             "Keep (conv_id, seq) and client_msg_id from day one so core identifiers never migrate.")

    stages = [
        (24, 218, "STAGE 1 · LAUNCH", "1 SQL DB + few WS servers", "(conv_id, seq) & client_msg_id", "ok", None),
        (264, 168, "STAGE 2 · DECOUPLED", "Stateless edges + outbox/Kafka", "Redis registry + per-user inbox", "new", "Deploy drops / >50K sync/s"),
        (504, 118, "STAGE 3 · SHARDED", "150 shards + ScyllaDB archive", "Channel relays + watcher presence", "new", ">1 DB shard / >1K rooms"),
        (744, 68, "STAGE 4 · GLOBAL & LIVE", "Multi-region + per-conv E2EE", "Isolated live-stream chat tier", "hl", "Global RTT / E2EE / video"),
    ]
    for i, (x, y, title, l1, l2, acc, trigger) in enumerate(stages):
        w, h = 212, 74
        cls = {"ok": "tint-ok", "new": "box-new", "hl": "tint-hl"}[acc]
        tcls = {"ok": "okt", "new": "newt", "hl": "hlt"}[acc]
        f.bar_rect(x, y, w, h, accent=acc, cls=cls)
        f.text(x + 14, y + 21, title, tcls, 11.5, 700)
        f.text(x + 14, y + 41, l1, "", 12, 600)
        f.text(x + 14, y + 59, l2, "muted", 11)
        f.step(x + w - 16, y + 16, i + 1)

        if i > 0:
            px, py = stages[i - 1][0] + w, stages[i - 1][1] + 24
            f.path(f"M{px},{py} H{x - 14} V{y + 38} H{x - 3}", "ln-grey")
            # Place trigger pill cleanly in the empty sky ABOVE the previous tread
            f.pill(stages[i - 1][0] + 48, stages[i - 1][1] - 32, 166, 22, trigger, "pill", "muted", 10)
            f.path(f"M{stages[i - 1][0] + 214},{stages[i - 1][1] - 21} H{x - 14}", "ln-dash", arrow=False)

    f.text(24, 312, "Schematic staircase: tread height and spacing show rollout sequence, not linear traffic scale.", "muted", 11.5)
    f.save()


if __name__ == "__main__":
    fig_00_overview()
    fig_01_problem_sizing()
    fig_02_baseline_architecture()
    fig_03_conversation_log_schema()
    fig_04_inbox_and_registry_schema()
    fig_05_reconnect_sync()
    fig_06_receipts_and_multidevice()
    fig_07_channel_tier()
    fig_08_live_room()
    fig_09_presence_and_leases()
    fig_10_e2ee()
    fig_11_multi_region()
    fig_12_evolved_architecture()
    fig_13_growth_stages()
