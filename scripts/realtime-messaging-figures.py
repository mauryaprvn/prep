"""Figures for markdown/system-design/10-problems/03-realtime-messaging.md.

Uses the classes and colours of scripts/feed-figures.py: grey for parts the
reader already knows, blue for the part a figure adds or the active path,
orange for a cost or a dropped item, green for a good outcome.

The running example: Alice sends message 105 to Bob in conversation c42 on
Pigeon. Bob has a phone and a laptop, Alice has a phone and a tablet. g7 is a
12-member group, #general is a channel in the 2M-member community rustlang,
and live:nova is a stream chat with 1M viewers.

Usage: python3 scripts/realtime-messaging-figures.py markdown/system-design/10-problems/assets/realtime-messaging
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
  .ln { stroke: #1f2933; stroke-width: 2; fill: none; }
  .ln-grey { stroke: #5b6573; stroke-width: 2; fill: none; }
  .ln-hl { stroke: #c8741f; stroke-width: 2.5; fill: none; }
  .ln-new { stroke: #3b6fd8; stroke-width: 2; fill: none; }
  .ln-ok { stroke: #2f8a4a; stroke-width: 2; fill: none; }
  .ln-dash { stroke: #5b6573; stroke-width: 1.5; fill: none; stroke-dasharray: 6 5; }
  .ln-thin { stroke: #9aa3af; stroke-width: 1; fill: none; }
  .head { fill: #1f2933; }
  .head-mute { fill: #5b6573; }
  .head-hl { fill: #c8741f; }
  .head-new { fill: #3b6fd8; }
  .head-ok { fill: #2f8a4a; }
  .dot { fill: #1f2933; }
  .dot-t { fill: #ffffff; font-size: 13px; font-weight: 700; }
  .pt-on { fill: #3b6fd8; }
  .pt-off { fill: #c9ced6; }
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

    def circle(self, cx, cy, r, cls):
        self.el.append(f'<circle class="{cls}" cx="{cx}" cy="{cy}" r="{r}"/>')

    def step(self, cx, cy, n):
        self.circle(cx, cy, 11, "dot")
        self.text(cx, cy + 4.5, str(n), "dot-t", 13, anchor="middle")

    def node(self, x, y, w, h, title, sub=None, cls="box", sub2=None, mono_sub=False):
        """A box with a bold title and up to two muted lines, centred."""
        self.rect(x, y, w, h, cls)
        lines = 1 + (sub is not None) + (sub2 is not None)
        top = y + h / 2 - (lines - 1) * 10 + 5
        self.text(x + w / 2, top, title, "", 15, 600, "middle")
        put = self.mono if mono_sub else self.text
        if sub is not None:
            put(x + w / 2, top + 20, sub, "muted", 13, anchor="middle")
        if sub2 is not None:
            put(x + w / 2, top + 40, sub2, "muted", 13, anchor="middle")

    def cell(self, x, y, w, h, top, bottom=None, cls="cell"):
        """A log entry: a mono number on top and a muted line under it."""
        self.rect(x, y, w, h, cls, 5)
        if bottom is None:
            self.mono(x + w / 2, y + h / 2 + 5, top, "", 14, 600, "middle")
        else:
            self.mono(x + w / 2, y + h / 2 - 3, top, "", 14, 600, "middle")
            self.text(x + w / 2, y + h / 2 + 15, bottom, "muted", 12, anchor="middle")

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
f = Fig("01-one-message.svg", 1200, 360,
        "Alice's message is stored as 105 in conversation c42, pushed to Bob's phone and Alice's tablet now, "
        "and fetched by Bob's laptop when it wakes")
f.node(30, 130, 190, 96, "Alice's phone", "sends “On my way”", "box", "✓ stored · ✓✓ delivered")
f.path("M222,165 H326", "ln")
f.mono(274, 156, "send", "muted", 13, anchor="middle")
f.path("M326,195 H224", "ln-ok")
f.mono(274, 214, "✓ 105", "okt", 13, anchor="middle")

f.rect(330, 60, 400, 236, "panel", 12)
f.text(352, 90, "PIGEON SERVERS", "band")
f.text(352, 124, "conversation log c42", "", 15, 600)
for i, (seq, who) in enumerate([("102", "bob"), ("103", "alice"), ("104", "bob"), ("105", "alice")]):
    f.cell(352 + i * 90, 138, 80, 58, seq, who, "cell-new" if seq == "105" else "cell")
f.text(352, 228, "105 is written here before any", "muted", 13)
f.text(352, 248, "device is told about it", "muted", 13)

devs = [
    (40, "Bob's phone · online", "live push, on screen in under 0.5 s", "box-ok"),
    (144, "Bob's laptop · asleep", "fetches 105 when it wakes and syncs", "box-hl"),
    (248, "Alice's tablet · online", "live push of her own message", "box-ok"),
]
for y, title, sub, cls in devs:
    f.node(840, y, 330, 72, title, sub, cls)
f.path("M732,170 C790,170 790,76 836,76", "ln-ok")
f.text(772, 112, "now", "okt", 13, 600, "middle")
f.path("M732,180 H836", "ln-dash")
f.text(784, 172, "later", "hlt", 13, 600, "middle")
f.path("M732,190 C790,190 790,284 836,284", "ln-ok")
f.text(772, 258, "now", "okt", 13, 600, "middle")
f.save()

# ---------------------------------------------------------------- figure 2
f = Fig("02-send-path.svg", 1200, 590,
        "Send path: Alice's phone, edge 3, message service, hot message store with outbox, Kafka, fan-out worker, "
        "inbox store, session registry, edges 5 and 1, push service")
# devices
f.node(30, 46, 170, 84, "Alice's phone", "send(c42, a1f3)", "box", "✓ stored 105")
f.node(30, 236, 170, 70, "Alice's tablet", "shows 105", "box-ok")
f.node(30, 356, 170, 84, "Bob's phone", "applies 105", "box-ok", "acks inbox 8813")
f.node(30, 490, 170, 70, "Bob's laptop", "asleep, no socket", "box-hl")
# edges
f.node(270, 53, 150, 70, "edge 3", "Alice's socket")
f.node(270, 236, 150, 70, "edge 5", "Alice's tablet")
f.node(270, 363, 150, 70, "edge 1", "Bob's phone")
f.node(270, 490, 150, 70, "push service", "APNs / FCM")
# services
f.node(500, 53, 210, 70, "message service", "owner of c42's shard", "box-new")
f.node(500, 236, 210, 70, "fan-out worker", "members: alice, bob", "box-new")
# stores
f.rect(790, 40, 380, 96, "box-ink")
f.text(980, 68, "hot message store", "", 15, 600, "middle")
f.mono(980, 92, "c42 last_seq  104 → 105", "muted", 13, anchor="middle")
f.mono(980, 114, "messages(c42,105) + outbox(c42,105)", "muted", 13, anchor="middle")
f.node(790, 186, 380, 70, "Kafka topic: messages", "MessageStored(c42, 105), key c42", "box", mono_sub=False)
f.rect(790, 300, 380, 100, "box")
f.text(980, 326, "session registry", "", 15, 600, "middle")
f.mono(810, 350, "sessions:alice  tablet → edge 5", "muted", 13)
f.mono(810, 370, "sessions:bob    phone  → edge 1", "muted", 13)
f.mono(810, 390, "                laptop: none", "muted", 13)
f.rect(790, 450, 380, 84, "box")
f.text(980, 476, "inbox store", "", 15, 600, "middle")
f.mono(810, 500, "inbox:alice  7730 → c42:105", "muted", 13)
f.mono(810, 520, "inbox:bob    8813 → c42:105", "muted", 13)
# 1 send, 3 ack
f.path("M202,76 H266", "ln")
f.step(234, 62, 1)
f.path("M266,104 H204", "ln-ok")
f.step(234, 118, 3)
# 2 append + commit
f.path("M422,88 H496", "ln")
f.step(459, 72, 2)
f.path("M712,88 H786", "ln")
f.text(749, 80, "commit", "muted", 12, anchor="middle")
# 4 outbox relay
f.path("M980,138 V182", "ln")
f.step(962, 160, 4)
f.text(998, 165, "outbox relay publishes", "muted", 13)
f.path("M788,221 H714", "ln")
# 5 inbox append, 6 lookup and deliver
f.path("M712,286 H736 V492 H786", "ln-new")
f.step(736, 440, 5)
f.path("M712,276 H760 V350 H786", "ln-grey")
f.step(760, 316, 6)
f.path("M498,262 C460,262 460,271 424,271", "ln-ok")
f.path("M498,282 C470,282 460,385 424,385", "ln-ok")
f.text(462, 336, "deliver", "okt", 12, anchor="middle")
f.path("M268,271 H204", "ln-ok")
f.path("M268,385 H204", "ln-ok")
# 8 ack back
f.path("M204,418 H266", "ln-grey")
f.step(234, 432, 8)
# 7 push
f.path("M540,308 V525 H424", "ln-hl")
f.step(540, 470, 7)
f.path("M268,525 H204", "ln-hl")
f.save()

# ---------------------------------------------------------------- figure 3
f = Fig("03-two-logs.svg", 1200, 560,
        "Conversation logs c42 and g7 hold the messages; Bob's inbox lists them in arrival order; "
        "the laptop's cursor 8810 syncs 8811 to 8813")
f.text(40, 38, "CONVERSATION LOGS (source of truth, ordered by seq)", "band")
f.text(40, 70, "c42 · Alice and Bob", "", 15, 600)
for i, (seq, who) in enumerate([("102", "bob"), ("103", "alice"), ("104", "bob"), ("105", "alice")]):
    f.cell(40 + i * 100, 84, 90, 56, seq, who, "cell-new" if seq in ("104", "105") else "cell")
f.text(700, 70, "g7 · climbing group, 12 members", "", 15, 600)
for i, (seq, who) in enumerate([("50", "dan"), ("51", "carol"), ("52", "dan")]):
    f.cell(700 + i * 100, 84, 90, 56, seq, who, "cell-new" if seq == "52" else "cell")

f.text(40, 196, "BOB'S INBOX (derived, one list per user, ordered by inbox seq)", "band")
inbox = [("8810", "g7 · 51", "cell"), ("8811", "c42 · 104", "cell-new"),
         ("8812", "g7 · 52", "cell-new"), ("8813", "c42 · 105", "cell-new")]
for i, (n, ptr, cls) in enumerate(inbox):
    f.cell(100 + i * 250, 240, 210, 60, n, "→ " + ptr, cls)
f.path("M350,234 V226 H1060 V234", "ln-new", False)
f.text(705, 220, "the laptop's sync(after=8810) returns these three", "newt", 13, 600, "middle")
f.path("M955,340 V306", "ln-ok")
f.text(955, 360, "phone's cursor: 8813", "okt", 13, 600, "middle")
f.path("M205,340 V306", "ln-hl")
f.text(205, 360, "laptop's cursor: 8810", "hlt", 13, 600, "middle")

f.text(40, 410, "BOB'S LAPTOP AFTER THE SYNC (each conversation sorted by its own seq)", "band")
f.text(40, 446, "c42", "", 15, 600)
for i, seq in enumerate(["102", "103", "104", "105"]):
    f.cell(90 + i * 80, 424, 70, 40, seq, None, "cell-new" if seq in ("104", "105") else "cell")
f.text(460, 446, "g7", "", 15, 600)
for i, seq in enumerate(["50", "51", "52"]):
    f.cell(500 + i * 80, 424, 70, 40, seq, None, "cell-new" if seq == "52" else "cell")
f.text(780, 440, "new cursor 8813, saved in the same", "muted", 13)
f.text(780, 460, "local transaction as the three messages", "muted", 13)
f.text(40, 520, "One range read on Bob's inbox replaces one “anything new?” query per conversation.",
       "muted", 14)
f.save()

# ---------------------------------------------------------------- figure 4
f = Fig("04-channel-tier.svg", 1200, 560,
        "Channel tier: Bob's message 9001 in #general goes to the community process, which sends it through relays "
        "to active sessions only and updates the channel head; passive Carol sees it as unread when she opens rustlang")
f.node(30, 66, 150, 64, "Bob", "posts in #general")
f.path("M182,98 H226", "ln")
f.node(230, 66, 200, 64, "message service", "seq 9001, log only", "box")
f.path("M432,98 H476", "ln")
f.node(480, 44, 230, 108, "community process", "rustlang · 2M members", "box-new", "200K sessions online")
f.text(595, 176, "no inbox writes", "hlt", 13, 600, "middle")

relays = [(40, "relay 1"), (120, "relay 2"), (230, "relay 14")]
for y, name in relays:
    f.node(790, y, 130, 50, name, "≤ 15K sessions")
    f.path(f"M712,98 C750,98 750,{y + 25} 786,{y + 25}", "ln-new")
    for j in range(10):
        f.circle(950 + j * 22, y + 25, 7, "pt-on" if j == 0 else "pt-off")
    f.path(f"M922,{y + 25} H938", "ln-thin", False)
f.text(1049, 200, "⋮", "muted", 22, anchor="middle")
f.text(855, 200, "⋮", "muted", 22, anchor="middle")
f.circle(800, 308, 7, "pt-on")
f.text(816, 313, "active: community on screen, gets every message", "", 13)
f.circle(800, 332, 7, "pt-off")
f.text(816, 337, "passive: gets a batched unread summary", "", 13)

f.path("M595,154 V218", "ln")
f.node(480, 222, 230, 64, "channel heads", "#general → 9001", "box", mono_sub=True)
f.text(270, 310, "per message: about 20K socket writes", "", 14, 600, "middle")
f.text(270, 330, "and 1 head update, instead of", "", 14, 600, "middle")
f.text(270, 350, "2M inbox writes", "", 14, 600, "middle")

f.rect(30, 384, 1140, 156, "panel", 12)
f.text(50, 412, "CAROL IS PASSIVE AND OPENS RUSTLANG", "band")
f.node(50, 432, 280, 84, "read the heads", "#general → 9001", "box", "#help → 412", mono_sub=True)
f.path("M332,474 H386", "ln")
f.node(390, 432, 330, 84, "compare with her read cursors", "#general 8990 < 9001: unread", "box-new",
       "#help 412 = 412: read", mono_sub=True)
f.path("M722,474 H776", "ln")
f.node(780, 432, 370, 84, "open #general", "read the newest page of the channel log", "box-ok",
       "subscribe as active")
f.save()

# ---------------------------------------------------------------- figure 5
f = Fig("05-live-room.svg", 1200, 600,
        "Live room: 5K messages a second pass rate limits into an origin that sends 100 ms frames to 10 relays and "
        "100 edges; each viewer's queue drops its oldest frame when full")
f.node(30, 190, 150, 84, "viewers write", "5K messages/s", "box", "at peak")
f.path("M182,232 H216", "ln-grey")
f.node(220, 190, 170, 84, "write filters", "rate limits, slow mode", "box-hl", "moderation")
f.path("M392,232 H426", "ln-grey")
f.node(430, 176, 200, 112, "origin: live:nova", "samples to ≤ 20 per", "box-new", "100 ms frame")

rel = [(70, "relay us-east"), (200, "relay eu-west"), (360, "relay ap-south")]
for y, name in rel:
    f.node(690, y, 150, 56, name)
    f.path(f"M632,232 C660,232 660,{y + 28} 686,{y + 28}", "ln-new")
    for k, dy in enumerate((-22, 22)):
        ey = y + 28 + dy
        f.rect(900, ey - 16, 90, 32, "cell", 5)
        f.text(945, ey + 5, "edge", "", 13, anchor="middle")
        f.path(f"M842,{y + 28} C870,{y + 28} 870,{ey} 896,{ey}", "ln-grey")
        f.path(f"M992,{ey} H1016", "ln-grey")
        f.text(1022, ey + 5, "10K viewers", "muted", 13)
f.text(765, 315, "⋮  10 relays", "muted", 14, anchor="middle")
f.text(945, 162, "⋮", "muted", 18, anchor="middle")
f.text(945, 318, "⋮", "muted", 18, anchor="middle")
f.text(1022, 446, "100 edges in all", "muted", 13)

f.rect(30, 450, 600, 130, "panel", 12)
f.text(50, 476, "ONE SLOW VIEWER'S SEND QUEUE (8 FRAMES)", "band")
for i in range(8):
    f.cell(50 + i * 62, 494, 54, 40, f"f{i + 1}", None, "cell-hl" if i == 0 else "cell")
f.path("M600,514 H558", "ln-new")
f.text(606, 519, "f9", "newt", 14, 600)
f.text(77, 556, "f1 dropped", "hlt", 13, 600, "middle")
f.text(170, 556, "so f9 fits; the relay is never blocked", "muted", 13)

f.mono(660, 500, "origin  10 frames/s × 10 relays  = 100 sends/s", "", 13)
f.mono(660, 524, "edge    10K viewers × 10 frames/s = 100K writes/s", "", 13)
f.mono(660, 548, "        × 3 KB a frame ≈ 2.4 Gbit/s", "", 13)
f.mono(660, 572, "join    last 50 messages from relay memory", "", 13)
f.save()

# ---------------------------------------------------------------- figure 6
f = Fig("06-presence.svg", 1200, 470,
        "Presence: pushing Alice's change to all 300 contacts against pushing it only to the two watchers whose "
        "screens show her")
f.rect(20, 20, 570, 340, "panel", 12)
f.rect(610, 20, 570, 340, "panel", 12)
f.text(40, 52, "PUSH TO EVERY CONTACT", "band")
f.text(630, 52, "PUSH TO WATCHERS ONLY", "band")

f.node(40, 160, 170, 70, "Alice goes offline", "phone loses its lease")
for i in range(9):
    y = 76 + i * 26
    f.rect(420, y, 130, 22, "cell-hl" if i == 8 else "cell", 4)
    f.text(485, y + 16, "292 more" if i == 8 else f"contact {i + 1}", "", 12, anchor="middle")
    f.path(f"M212,195 C320,195 320,{y + 11} 416,{y + 11}", "ln-thin", False)
f.text(305, 336, "300 pushes per change", "hlt", 15, 600, "middle")

f.node(630, 160, 150, 70, "Alice goes offline", "lease expires")
f.path("M782,195 H806", "ln-grey")
f.rect(810, 120, 200, 150, "box-new")
f.mono(910, 146, "presence:alice", "", 14, 600, "middle")
f.text(910, 172, "watchers", "muted", 13, anchor="middle")
f.mono(830, 198, "edge 1: bob", "", 13)
f.text(830, 216, "chat with Alice open", "muted", 12)
f.mono(830, 242, "edge 4: carol", "", 13)
f.text(830, 260, "contact list on screen", "muted", 12)
f.node(1040, 130, 120, 50, "edge 1")
f.node(1040, 210, 120, 50, "edge 4")
f.path("M1012,175 C1025,175 1025,155 1036,155", "ln-ok")
f.path("M1012,215 C1025,215 1025,235 1036,235", "ln-ok")
f.text(895, 316, "2 pushes per change", "okt", 15, 600, "middle")
f.text(895, 340, "other contacts read it when a screen shows Alice", "muted", 13, anchor="middle")

f.rect(20, 380, 1160, 70, "box")
f.mono(40, 410, "every contact   115K changes/s × 300 contacts  ≈ 35M pushes/s", "hlt", 14)
f.mono(40, 434, "watchers only   115K changes/s × 3 watchers    ≈ 0.35M pushes/s", "okt", 14)
f.save()

# ---------------------------------------------------------------- figure 7
f = Fig("07-e2ee.svg", 1200, 560,
        "End-to-end encryption: Alice's phone encrypts a 1:1 message once per device; in group g7 it sends its "
        "sender key once over pairwise sessions, then one ciphertext per message")
f.rect(20, 20, 570, 520, "panel", 12)
f.rect(610, 20, 570, 520, "panel", 12)
f.text(40, 52, "1:1 IN c42: ONE CIPHERTEXT PER DEVICE", "band")
f.text(630, 52, "GROUP g7: ONE SENDER KEY, ONE CIPHERTEXT", "band")

f.node(40, 84, 170, 64, "Alice's phone", "encrypts 3 times")
chips = ["for Bob's phone", "for Bob's laptop", "for Alice's tablet"]
for i, c in enumerate(chips):
    y = 176 + i * 40
    f.rect(40, y, 170, 30, "cell-new", 5)
    f.text(125, y + 20, c, "", 13, anchor="middle")
f.path("M125,150 V172", "ln-grey")
f.path("M212,236 H256", "ln")
f.node(260, 196, 150, 80, "Pigeon server", "stores ciphertext", "box-ink", "cannot read it")
devs = ["Bob's phone", "Bob's laptop", "Alice's tablet"]
for i, d in enumerate(devs):
    y = 150 + i * 62
    f.node(440, y, 130, 46, d)
    f.path(f"M412,236 C426,236 426,{y + 23} 436,{y + 23}", "ln-grey")
f.text(305, 372, "one queue per device; each copy is", "muted", 13, anchor="middle")
f.text(305, 392, "deleted when that device acks it", "muted", 13, anchor="middle")
f.text(305, 440, "work per message = recipient devices", "hlt", 14, 600, "middle")
f.text(305, 462, "+ the sender's other devices", "hlt", 14, 600, "middle")

f.text(630, 90, "once per sender, and again after every membership change", "muted", 13)
f.node(630, 106, 150, 56, "Alice's phone")
f.path("M782,134 H826", "ln-new")
f.node(830, 106, 160, 56, "sender key", "23 pairwise copies", "box-new")
f.path("M992,134 H1016", "ln-new")
for j in range(23):
    f.circle(1028 + (j % 12) * 12, 124 + (j // 12) * 18, 4.5, "pt-on")
f.text(1090, 184, "23 other devices", "muted", 12, anchor="middle")

f.text(630, 236, "every message", "muted", 13)
f.node(630, 252, 150, 56, "Alice's phone")
f.path("M782,280 H826", "ln-ok")
f.node(830, 252, 160, 56, "1 ciphertext", "server fans it out", "box-ok")
f.path("M992,280 H1016", "ln-ok")
for j in range(23):
    f.circle(1028 + (j % 12) * 12, 270 + (j // 12) * 18, 4.5, "pt-on")
f.text(1090, 330, "23 other devices", "muted", 12, anchor="middle")
f.text(895, 400, "a member leaves: every remaining member makes", "hlt", 14, 600, "middle")
f.text(895, 422, "a new sender key and sends it pairwise again", "hlt", 14, 600, "middle")
f.text(895, 462, "12 members × 2 devices = 24 devices in g7", "muted", 13, anchor="middle")
f.save()
