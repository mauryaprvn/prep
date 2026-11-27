"""Figures for markdown/system-design/01-request-path/03-websockets-and-sse.md.

Usage: python3 scripts/websockets-and-sse-figures.py
Writes to markdown/system-design/01-request-path/assets/websockets-and-sse/.
"""
import html
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "markdown/system-design/01-request-path/assets/websockets-and-sse"

INK = "#1f2328"; MUTED = "#59636e"; FAINT = "#8c959f"; RULE = "#d1d9e0"
PANEL = "#f6f8fa"; ACC = "#0a58b8"; ACC_SOFT = "#e7f0fb"; BAD = "#b42318"; BAD_SOFT = "#fdeceb"
OK = "#1a7f37"; OK_SOFT = "#e6f4ea"; KERN = "#eef1f5"; WORK = "#f3eefb"; WORK_LINE = "#8250df"
WARN_SOFT = "#fff8e6"; WARN = "#9a6700"
SANS = 'ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, &quot;Segoe UI&quot;, sans-serif'
MONO = 'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace'
MARKERS = {INK: "ai", ACC: "aa", BAD: "ab", FAINT: "af", OK: "ao", WORK_LINE: "aw", WARN: "an"}


def esc(s):
    return html.escape(s, quote=False)


class Fig:
    def __init__(self, w, h, title, sub):
        self.w, self.h = w, h
        self.el = []
        self.text(32, 42, title, "t", anchor="start")
        self.text(32, 66, sub, "s", anchor="start")
        self.line(32, 84, w - 32, 84, RULE, 1)

    def text(self, x, y, s, cls="l", anchor="middle", fill=None, halo=False):
        f = f' style="fill:{fill}"' if fill else ""
        c = f"{cls} halo" if halo else cls
        self.el.append(f'<text class="{c}" x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}"{f}>{esc(s)}</text>')

    def line(self, x1, y1, x2, y2, color=INK, w=1.5, dash=None, arrow=False):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        m = f' marker-end="url(#{MARKERS[color]})"' if arrow else ""
        self.el.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{color}" stroke-width="{w}"{d}{m}/>')

    def path(self, d, color=INK, w=1.5, dash=None, arrow=False, fill="none"):
        ds = f' stroke-dasharray="{dash}"' if dash else ""
        m = f' marker-end="url(#{MARKERS[color]})"' if arrow else ""
        self.el.append(f'<path d="{d}" fill="{fill}" stroke="{color}" stroke-width="{w}"{ds}{m}/>')

    def rect(self, x, y, w, h, fill="#fff", stroke=INK, sw=1.2, rx=6, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.el.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}/>')

    def box(self, x, y, w, h, lines, fill="#fff", stroke=INK, dark=False, dash=None):
        """Centred lines; the first is the heading. Prefix '`' for mono, '!' for a red line."""
        if dark:
            fill, stroke = ACC, ACC
        self.rect(x, y, w, h, fill, stroke, 1.2, 6, dash)
        step = 20
        y0 = y + h / 2 - (len(lines) - 1) * step / 2 + 5
        for i, s in enumerate(lines):
            cls = "h" if i == 0 else "l"
            if s.startswith("!"):
                self.text(x + w / 2, y0 + i * step, s[1:], "lb", fill=BAD)
                continue
            if s.startswith("`"):
                s, cls = s[1:], "m" if i else "mb"
            self.text(x + w / 2, y0 + i * step, s, cls, fill="#ffffff" if dark else None)

    def zone(self, x, y, w, h, label, fill):
        self.rect(x, y, w, h, fill, RULE, 1, 8)
        self.text(x + 14, y + 22, label, "k", anchor="start")

    def badge(self, x, y, n, color=ACC):
        self.el.append(f'<circle cx="{x}" cy="{y}" r="11" fill="{color}"/>')
        self.text(x, y + 4.5, str(n), "n")

    def msg(self, x1, y1, x2, y2, label, color=INK, dash=None, cls="ml"):
        self.line(x1, y1, x2, y2, color, 1.5, dash, True)
        d = 1 if x2 > x1 else -1
        self.text(x1 + d * 10, y1 - 7, label, cls, anchor="start" if d > 0 else "end",
                  fill=color if color not in (INK,) else None, halo=True)

    def lifeline(self, x, y0, y1, name):
        self.text(x, y0 - 10, name, "h")
        self.line(x, y0, x, y1, RULE, 2)

    def save(self, name):
        defs = []
        for c, mid in MARKERS.items():
            defs.append(f'<marker id="{mid}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0.8 L9.5,5 L0,9.2 Z" fill="{c}"/></marker>')
        css = f"""
  text {{ font-family: {SANS}; fill: {INK}; white-space: pre; }}
  .t {{ font-size: 21px; font-weight: 650; }}
  .s {{ font-size: 14.5px; fill: {MUTED}; }}
  .h {{ font-size: 15.5px; font-weight: 650; }}
  .l {{ font-size: 14px; fill: {MUTED}; }}
  .lb {{ font-size: 14px; font-weight: 600; }}
  .k {{ font-size: 12px; font-weight: 650; fill: {MUTED}; letter-spacing: 0.6px; }}
  .n {{ font-size: 13px; font-weight: 700; fill: #ffffff; }}
  .m {{ font-family: {MONO}; font-size: 13.5px; fill: {MUTED}; }}
  .mb {{ font-family: {MONO}; font-size: 14px; font-weight: 650; }}
  .ml {{ font-family: {MONO}; font-size: 13px; }}
  .halo {{ paint-order: stroke; stroke: #ffffff; stroke-width: 5px; stroke-linejoin: round; }}
"""
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" height="{self.h}" xml:space="preserve">\n'
               f'<style>{css}</style>\n<defs>{"".join(defs)}</defs>\n'
               f'<rect width="{self.w}" height="{self.h}" fill="#ffffff"/>\n' + "\n".join(self.el) + "\n</svg>\n")
        (OUT / name).write_text(svg)


# 01 ─ Four transports ─────────────────────────────────────────────────────
def four_transports():
    f = Fig(1200, 560, "Four ways to get updates from a server",
            "Time runs down. Blue arrows carry an event; grey arrows carry nothing new.")
    titles = ("SHORT POLLING", "LONG POLLING", "SERVER-SENT EVENTS", "WEBSOCKET")
    foot = (("load grows with clients", "delay up to the interval"), ("new request after each reply", "uses ordinary HTTP"),
            ("one long response", "server to client only"), ("one upgraded connection", "both directions"))
    for i in range(4):
        x0 = 32 + i * 292
        f.text(x0, 112, titles[i], "k", anchor="start")
        C, S = x0 + 40, x0 + 230
        f.lifeline(C, 150, 470, "client"); f.lifeline(S, 150, 470, "server")
        f.text(x0 + 135, 500, foot[i][0], "l"); f.text(x0 + 135, 520, foot[i][1], "l")
        if i == 0:
            for j, y in enumerate((170, 260, 350, 440)):
                f.msg(C, y, S, y + 12, "GET /updates")
                ok = j == 2
                f.msg(S, y + 30, C, y + 42, "200 event" if ok else "204", ACC if ok else FAINT, None if ok else "5 4")
            f.el.append(f'<circle cx="{S}" cy="315" r="6" fill="{ACC}"/>')
            f.text(S + 10, 319, "event", "l", anchor="start")
        elif i == 1:
            f.msg(C, 170, S, 182, "GET ?since=103")
            f.rect(S - 5, 184, 10, 106, ACC_SOFT, ACC, 1, 3)
            f.text(S - 12, 240, "held", "l", anchor="end")
            f.el.append(f'<circle cx="{S}" cy="290" r="6" fill="{ACC}"/>')
            f.msg(S, 296, C, 308, "200 event 104", ACC)
            f.msg(C, 330, S, 342, "GET ?since=104")
            f.rect(S - 5, 344, 10, 76, ACC_SOFT, ACC, 1, 3)
            f.msg(S, 426, C, 438, "204 after 25 s", FAINT, "5 4")
            f.msg(C, 458, S, 468, "GET ?since=104")
        elif i == 2:
            f.msg(C, 170, S, 182, "GET /events")
            f.msg(S, 206, C, 218, "200 event-stream", INK, None)
            f.rect(C - 4, 222, 8, 248, ACC_SOFT, ACC, 1, 3)
            for y, s in ((270, "id: 104"), (330, "id: 105"), (390, "id: 106")):
                f.msg(S, y, C, y + 12, s, ACC)
            f.msg(S, 446, C, 458, ": ping", FAINT, "5 4")
        else:
            f.msg(C, 170, S, 182, "GET Upgrade")
            f.msg(S, 206, C, 218, "101 Switching", INK)
            f.msg(S, 270, C, 282, "event", ACC)
            f.msg(C, 320, S, 332, "send", ACC)
            f.msg(S, 370, C, 382, "event", ACC)
            f.msg(S, 404, C, 414, "ping", FAINT, "5 4")
            f.msg(C, 446, S, 456, "pong", FAINT, "5 4")
    f.save("01-four-transports.svg")


# 02 ─ SSE stream anatomy ──────────────────────────────────────────────────
def sse_stream():
    f = Fig(1200, 730, "Fields in one SSE response", "The server sends the headers once. Subsequent event blocks belong to the same response body.")
    f.rect(95, 108, 475, 568, PANEL, RULE, 1, 8)
    f.rect(598, 108, 570, 568, "#ffffff", RULE, 1, 8)
    f.text(622, 137, "Response field guide", "h", anchor="start")
    lines = ("HTTP/1.1 200 OK", "Content-Type: text/event-stream", "Cache-Control: no-cache", "",
             "retry: 3000", "", "id: 105", "event: message",
             'data: {"text":"Hello"}', "", ": waiting", "",
             "event: typing", 'data: {"user":"alice"}', "")
    markers = {0:1, 1:2, 2:3, 3:4, 4:5, 6:6, 7:7, 8:8, 9:9, 10:10, 12:11, 14:9}
    for index,line in enumerate(lines):
        y=141+index*35
        f.text(122,y,line or "↵  blank line","ml",anchor="start",fill=None if line else FAINT)
        if index in markers:
            f.badge(63,y-5,markers[index])
            f.line(75,y-5,93,y-5,ACC,1.2)
    labels = (
        "The request succeeded.",
        "Read the response body as SSE events.",
        "A cache must revalidate before reusing this response.",
        "Headers end; the response body starts.",
        "Client reconnect delay: 3 seconds after a break.",
        "Remember message ID 105 for reconnection.",
        "Send this block to the message handler.",
        "Event contents: JSON containing the message text.",
        "Event complete; the HTTP response stays open.",
        "Comment: no JavaScript event handler is called.",
        "Typing has no new ID; keep remembering 105.",
    )
    for index,label in enumerate(labels):
        y=176+index*45
        f.badge(624,y-5,index+1)
        f.text(648,y,label,"l",anchor="start")
    f.save("02-sse-stream.svg")


# 03 ─ WebSocket handshake and frames ──────────────────────────────────────
def ws_handshake():
    f = Fig(1200, 600, "A WebSocket connection: one HTTP upgrade, then frames",
            "Left: the messages on one TCP connection. Right: the header in front of every frame.")
    C, S = 110, 560
    f.lifeline(C, 130, 572, "browser"); f.lifeline(S, 130, 572, "server")
    f.msg(C, 160, S, 172, "GET /ws?token=…  HTTP/1.1")
    for j, s in enumerate(("Upgrade: websocket", "Sec-WebSocket-Key: dGhl…", "Origin: https://app.example.com")):
        f.text(C + 10, 192 + j * 18, s, "m", anchor="start")
    f.msg(S, 262, C, 274, "101 Switching Protocols", OK)
    f.text(S - 10, 294, "Sec-WebSocket-Accept: s3pP…", "m", anchor="end")
    f.rect(C + 6, 312, S - C - 12, 26, PANEL, RULE, 1, 4)
    f.text((C + S) / 2, 330, "same TCP connection, now carrying frames", "l")
    f.msg(C, 364, S, 374, 'text  {"type":"subscribe","room":"r9"}', ACC)
    f.msg(S, 404, C, 414, 'text  {"id":105,"text":"hi"}', ACC)
    f.msg(S, 444, C, 452, "ping", FAINT, "5 4")
    f.msg(C, 482, S, 490, "pong  (browser sends it by itself)", FAINT, "5 4")
    f.msg(S, 522, C, 530, "close 1012 service restart", BAD)
    f.msg(C, 558, S, 566, "close 1012", BAD)
    # frame header
    X = 640
    f.text(X, 130, "FRAME HEADER (2 TO 14 BYTES)", "k", anchor="start")
    fields = (("FIN", 1), ("RSV", 3), ("op", 4), ("M", 1), ("len", 7))
    x = X
    for name, bits in fields:
        w = bits * 30 if bits > 1 else 34
        w = {"FIN": 40, "RSV": 60, "op": 80, "M": 34, "len": 130}[name]
        f.box(x, 146, w, 44, [name], fill=ACC_SOFT if name in ("op", "len", "M") else "#fff")
        f.text(x + w / 2, 208, f"{bits} bit" + ("s" if bits > 1 else ""), "l")
        x += w
    f.box(x, 146, 186, 44, ["ext len, mask key"], fill=PANEL, stroke=FAINT, dash="4 3")
    f.text(x + 93, 208, "0 to 12 bytes", "l")
    rows = (("op", "0x1 text · 0x2 binary · 0x0 continuation"),
            ("", "0x8 close · 0x9 ping · 0xA pong"),
            ("M", "1 on browser → server frames: +4 byte mask key"),
            ("len", "0 to 125 inline; 126 → 16-bit, 127 → 64-bit length"),
            ("FIN", "0 while a message continues in later frames"))
    for j, (k, v) in enumerate(rows):
        y = 250 + j * 26
        f.text(X, y, k, "mb", anchor="start")
        f.text(X + 50, y, v, "l", anchor="start")
    f.rect(X, 390, 528, 130, WARN_SOFT, "#d4a72c", 1, 6)
    f.text(X + 16, 416, "What the header does not give you", "h", anchor="start")
    for j, s in enumerate(("Message IDs, ordering across reconnects, or resume.",
                           "Acks. A write that returned may never be read.",
                           "Auth after the handshake.",
                           "You build these in your message schema.")):
        f.text(X + 16, 442 + j * 20, s, "l", anchor="start")
    f.save("03-ws-handshake.svg")


# 04 ─ Goroutines per WebSocket connection ─────────────────────────────────
def ws_goroutines():
    f = Fig(1200, 470, "One WebSocket connection inside a Go server",
            "Two goroutines per connection. Only the write pump writes; publishers only push into the bounded queue.")
    f.box(40, 200, 130, 70, ["browser"], fill=PANEL)
    f.box(230, 180, 130, 110, ["socket", "`*websocket.Conn"], fill=KERN)
    f.line(170, 225, 228, 225, INK, 1.4, None, True)
    f.line(228, 245, 172, 245, INK, 1.4, None, True)
    f.box(450, 112, 220, 84, ["read loop", "`c.Read(ctx)", "parse, auth check, handle"])
    f.box(450, 280, 220, 84, ["write pump", "`c.Write(ctx, …)", "also sends ping every 20 s"])
    f.path("M360,205 C400,205 410,154 448,154", INK, 1.4, None, True)
    f.path("M448,322 C410,322 400,268 362,268", INK, 1.4, None, True)
    f.box(930, 112, 230, 84, ["hub", "room → connections", "subscribe / publish"], fill=WORK, stroke=WORK_LINE)
    f.line(670, 154, 928, 154, WORK_LINE, 1.4, None, True)
    f.text(800, 145, "subscribe(room)", "ml", halo=True)
    # queue
    qx, qy = 740, 300
    f.text(qx + 150, qy - 12, "send queue: chan []byte, cap 64", "ml")
    for k in range(8):
        f.rect(qx + k * 38, qy, 34, 44, ACC_SOFT if k >= 5 else "#fff", ACC, 1, 3)
    f.path(f"M1045,196 V260 H{qx + 300} V298", WORK_LINE, 1.4, None, True)
    f.text(1035, 240, "publish: non-blocking push", "l", anchor="end")
    f.line(qx - 2, 322, 672, 322, ACC, 1.4, None, True)
    f.path("M560,196 V278", BAD, 1.4, "5 4", True)
    f.text(570, 244, "on error: cancel both loops", "l", anchor="start", fill=BAD)
    f.text(600, 420, "Never close the send channel: a publisher holding a stale reference would panic. Cancel the context instead.", "l")
    f.save("04-ws-goroutines.svg")


# 05 ─ Slow consumers ──────────────────────────────────────────────────────
def slow_consumer():
    f = Fig(1200, 480, "Publishing to a room with one slow client",
            "Each row is a separate send queue. Carol's row shows what happens for a badge update instead.")
    f.box(40, 210, 150, 70, ["publish", "`room r9, id 105"], dark=True)
    f.box(240, 210, 150, 70, ["hub", "snapshot r9 subs"], fill=WORK, stroke=WORK_LINE)
    f.line(190, 245, 238, 245, INK, 1.4, None, True)
    rows = (("alice", 3, "queued, sent by the pump", OK), ("bob", 8, "full: skip live copy and trigger recovery", BAD),
            ("carol", 8, "full: replace an older count for the same badge", WARN))
    for i, (n, used, note, color) in enumerate(rows):
        y = 120 + i * 120
        f.path(f"M390,245 C430,245 430,{y + 22} 470,{y + 22}", INK, 1.4, None, True)
        f.text(480, y + 4, n, "h", anchor="start")
        for k in range(8):
            fill = ACC_SOFT if k < used else "#fff"
            if n == "carol" and k == 7:
                fill = WARN_SOFT
            f.rect(480 + k * 30, y + 10, 26, 26, fill, ACC, 1, 3)
        f.line(722, y + 23, 760, y + 23, color, 1.4, None, True)
        f.text(770, y + 28, note, "l", anchor="start", fill=color)
    f.text(600, 452, "If a connection stays backed up, close it after a bounded grace period so it can reconnect and recover.", "l")
    f.save("05-slow-consumer.svg")


# 06 ─ Idle timers in the path ─────────────────────────────────────────────
def idle_timers():
    f = Fig(1200, 447, "Idle timeout and maximum connection age",
            "Example: traffic arrives at 0, 20 and 40 seconds. The idle timeout is 30 seconds.")
    x0, step = 245, 11.8

    def x(seconds):
        return x0 + step * seconds

    for t in (0, 20, 30, 40, 50, 60, 70):
        f.line(x(t), 133, x(t), 377, RULE, 1, "3 4")
        f.text(x(t), 121, f"{t} s", "m")
    f.line(x(0), 172, x(70), 172, RULE, 1.2)
    f.text(x0 - 15, 177, "Traffic observed", "h", anchor="end")
    for t, label in ((0, "Open"), (20, "Ping"), (40, "Ping")):
        f.el.append(f'<circle cx="{x(t)}" cy="172" r="5" fill="{ACC}"/>')
        f.text(x(t), 194, label, "l", fill=ACC)

    f.text(x0 - 15, 226, "Idle timeout", "h", anchor="end")
    for start, end, y, label in (
        (0, 30, 220, "Initial deadline: 30 s"),
        (20, 50, 255, "Moved to 50 s"),
        (40, 70, 290, "Moved to 70 s if no more traffic arrives"),
    ):
        active = start == 40
        f.rect(x(start), y, step * (end - start), 25, OK_SOFT if active else PANEL,
               OK if active else FAINT, 1.2, 4, None if active else "4 3")
        f.text((x(start) + x(end)) / 2, y + 17, label, "l", fill=OK if active else None)

    f.text(x0 - 15, 362, "Maximum age", "h", anchor="end")
    f.line(x(0), 358, x(60), 358, WARN, 2)
    f.line(x(60), 345, x(60), 371, WARN, 2)
    f.text(x(60) + 11, 362, "Closes at 60 s", "lb", anchor="start", fill=WARN)
    f.text(32, 417, "The maximum age starts at connection setup. Heartbeats only move the idle deadline.", "l", anchor="start")
    f.save("06-idle-timers.svg")


# 07 ─ Resume with a cursor ────────────────────────────────────────────────
def resume():
    f = Fig(1200, 500, "Reconnecting with the last applied event ID",
            "The server keeps a per-room log. A client asks for everything after its cursor, or gets a snapshot if the log was trimmed past it.")
    X, W = 230, 64
    ids = list(range(97, 111))
    f.text(X - 20, 152, "room r9 log", "h", anchor="end")
    for i, n in enumerate(ids):
        trimmed = n < 101
        f.rect(X + i * W, 130, W - 4, 36, PANEL if trimmed else "#fff", FAINT if trimmed else INK, 1, 3, "4 3" if trimmed else None)
        f.text(X + i * W + (W - 4) / 2, 153, f"{n:03d}", "ml", fill=FAINT if trimmed else None)
    f.text(X + 2 * W, 190, "outside retention", "l", fill=FAINT)
    f.text(X + 8.5 * W, 190, "retained", "l")

    def span(row_y, a, b, label, fill, stroke):
        x1, x2 = X + (a - 97) * W, X + (b - 97) * W + W - 4
        f.rect(x1, row_y, x2 - x1, 30, fill, stroke, 1, 4)
        f.text((x1 + x2) / 2, row_y + 20, label, "l", fill=INK)

    ya = 240
    f.text(X - 20, ya + 20, "client A", "h", anchor="end")
    f.text(X - 20, ya + 38, "cursor 104", "m", anchor="end")
    span(ya, 101, 104, "applied before the drop", OK_SOFT, OK)
    span(ya, 105, 108, "replay after 104", ACC_SOFT, ACC)
    span(ya, 109, 110, "live", "#fff", ACC)
    yb = 330
    f.text(X - 20, yb + 20, "client B", "h", anchor="end")
    f.text(X - 20, yb + 38, "cursor 098", "m", anchor="end")
    xb = X + (98 - 97) * W + 28
    f.el.append(f'<circle cx="{xb}" cy="{yb + 15}" r="7" fill="{BAD}"/>')
    f.line(xb + 10, yb + 15, X + 4 * W - 6, yb + 15, BAD, 1.4, None, True)
    f.rect(X + 4 * W, yb, 10 * W - 4, 30, BAD_SOFT, BAD, 1, 4)
    f.text(X + 9 * W, yb + 20, "99 and 100 expired: send a snapshot as of 110 with cursor 110", "l", fill=INK)
    f.text(40, 420, "Client rules: apply the event, then save the cursor. Drop events whose ID it has already applied.", "lb", anchor="start")
    f.text(40, 444, "Save state and cursor together, or make reapplying the same event safe.", "l", anchor="start")
    f.save("07-resume.svg")


# 08 ─ Many edge nodes ─────────────────────────────────────────────────────
def multi_node():
    f = Fig(1200, 737, "Sending a chat message over an existing WebSocket",
            "Alice uses her open socket to send to room r9. Bob receives message 105 on his own open socket.")

    def websocket(path):
        marker = MARKERS[ACC]
        f.el.append(f'<path d="{path}" fill="none" stroke="{ACC}" stroke-width="2.4" '
                    f'marker-start="url(#{marker})" marker-end="url(#{marker})"/>')

    f.box(38, 110, 246, 62, ["Alice's phone", "Sends and watches room r9"], fill=PANEL)
    f.box(916, 110, 246, 62, ["Bob's phone", "Watches room r9"], fill=PANEL)
    f.box(366, 105, 468, 72, ["Public load balancer", "Forwards each open socket to its chosen edge"],
          fill=ACC_SOFT, stroke=ACC)
    websocket("M286,141 H364")
    websocket("M836,141 H914")

    websocket("M457,179 V200 H162 V226")
    websocket("M743,179 V200 H1038 V226")
    f.text(307, 191, "Alice's WebSocket", "l", fill=ACC)
    f.text(892, 191, "Bob's WebSocket", "l", fill=ACC)
    f.line(600, 177, 600, 226, FAINT, 1.5, "5 4", True)
    f.text(613, 220, "HTTPS for login and history", "l", anchor="start")

    f.box(38, 228, 246, 101, ["Edge 3", "Holds Alice's socket", "Subscribes to room:r9"],
          fill=ACC_SOFT, stroke=ACC)
    f.box(423, 228, 354, 101, ["Message service / HTTP API", "Checks room access, stores messages, reads history",
                              "HTTP handlers share this pool"], fill=PANEL)
    f.box(916, 228, 246, 101, ["Edge 1", "Holds Bob's and Carol's sockets", "Subscribes to room:r9"],
          fill=ACC_SOFT, stroke=ACC)

    f.line(284, 265, 421, 265, INK, 1.5, None, True)
    f.badge(312, 245, 1)
    f.text(367, 250, "send to r9", "l")
    f.line(423, 303, 286, 303, INK, 1.5, None, True)
    f.text(354, 294, "stored 105", "l")
    f.line(916, 278, 779, 278, FAINT, 1.5, "5 4", True)
    f.text(848, 266, "Read for replay", "l")

    f.line(600, 329, 600, 369, OK, 1.5, None, True)
    f.badge(623, 349, 2)
    f.text(641, 354, "Commit message and outbox", "l", anchor="start")
    f.box(423, 371, 354, 66, ["Shared database", "`room r9, seq 105", "One message row and an outbox entry"],
          fill=OK_SOFT, stroke=OK)
    f.line(600, 437, 600, 467, OK, 1.5, None, True)
    f.text(613, 457, "Read committed outbox", "l", anchor="start")
    f.box(423, 469, 354, 63, ["Publisher worker", "Gets the topic from the room ID"], fill=PANEL)
    f.line(600, 532, 600, 565, WORK_LINE, 1.6, None, True)
    f.badge(623, 547, 3)
    f.text(641, 552, "Publish 105", "l", anchor="start")
    f.box(423, 567, 354, 66, ["Live bus", "`topic: room:r9", "Forwards to subscribed edges"],
          fill=WORK, stroke=WORK_LINE)

    f.path("M423,600 H161 V331", WORK_LINE, 1.6, None, True)
    f.path("M777,600 H1039 V331", WORK_LINE, 1.6, None, True)
    f.badge(1060, 379, 4)
    f.text(1078, 384, "105 to Edge 1", "l", anchor="start", fill=WORK_LINE)
    f.text(148, 384, "105 to Edge 3", "l", anchor="end", fill=WORK_LINE)

    f.line(38, 653, 1162, 653, RULE, 1)
    f.text(38, 680, "LEGEND", "k", anchor="start")
    for x, y, label, color, dash in (
        (126, 675, "Open WebSocket, both directions", ACC, None),
        (462, 675, "Internal send or confirmation", INK, None),
        (802, 675, "HTTP request or history read", FAINT, "5 4"),
        (126, 704, "Database write or outbox read", OK, None),
        (462, 704, "Live message notification", WORK_LINE, None),
    ):
        if color == ACC:
            websocket(f"M{x},{y} H{x + 36}")
        else:
            f.line(x, y, x + 36, y, color, 1.6, dash, True)
        f.text(x + 46, y + 5, label, "l", anchor="start")
    f.save("08-multi-node.svg")


# 09 ─ Reconnect storm vs jitter ───────────────────────────────────────────
def drain():
    f = Fig(1200, 485, "First reconnect attempts after 200,000 sockets close",
            "Each bar represents one second. The charts use different vertical scales.")
    x0, step = 170, 30
    panels = (
        ("Fixed 2 s delay", 227, 200000, BAD, "All 200,000 clients retry at 2 s."),
        ("Random delay from 0 to 30 s", 403, 10000, OK, "≈ 6,700 first attempts per second on average."),
    )
    for i, (title, base, limit, color, note) in enumerate(panels):
        f.text(42, base - 117, title, "h", anchor="start")
        f.text(1070, base - 117, note, "lb", anchor="end", fill=color)
        for tick in (0, limit // 2, limit):
            y = base - tick * 94 / limit
            f.line(x0, y, x0 + 30 * step, y, INK if tick == 0 else RULE,
                   1.2, None if tick == 0 else "3 4")
            f.text(x0 - 12, y + 5, "0" if tick == 0 else f"{tick // 1000}k", "m", anchor="end")
        counts = [0, 0, 200000] + [0] * 27 if i == 0 else [200000 / 30] * 30
        for second, count in enumerate(counts):
            if count:
                height = 94 * count / limit
                f.rect(x0 + second * step + 2, base - height, step - 4, height,
                       BAD_SOFT if i == 0 else OK_SOFT, color, 1, 2)
        for t in ((0, 2, 10, 20, 30) if i == 0 else (0, 10, 20, 30)):
            f.text(x0 + t * step, base + 22, f"{t} s", "m")
    f.text(620, 456, "Time since the connections closed", "l")
    f.save("09-reconnect-storm.svg")


# 10 ─ Choosing a transport ────────────────────────────────────────────────
def choose():
    f = Fig(1200, 420, "Choosing a transport",
            "Start at the left. Most server-push features end at SSE.")
    f.box(40, 170, 170, 70, ["need updates", "from the server"], dark=True)
    f.box(270, 160, 220, 90, ["App closed or phone", "asleep?"], fill=PANEL)
    f.box(270, 300, 220, 70, ["APNs / FCM push", "plus fetch on open"], fill=WORK, stroke=WORK_LINE)
    f.box(560, 160, 270, 90, ["Client also sends often?", "typing, cursors, game input,", "or binary frames"], fill=PANEL)
    f.box(900, 110, 260, 70, ["WebSocket"], fill=ACC_SOFT, stroke=ACC)
    f.box(900, 230, 260, 70, ["SSE", "actions go over normal POST"], fill=OK_SOFT, stroke=OK)
    f.box(900, 330, 260, 60, ["long polling", "when a proxy breaks both"], fill="#fff", stroke=FAINT, dash="4 3")
    f.line(210, 205, 268, 205, INK, 1.4, None, True)
    f.line(380, 250, 380, 298, INK, 1.4, None, True); f.text(392, 280, "yes", "l", anchor="start")
    f.line(490, 205, 558, 205, INK, 1.4, None, True); f.text(524, 196, "no", "l")
    f.path("M830,190 C865,190 865,145 898,145", INK, 1.4, None, True); f.text(856, 150, "yes", "l", anchor="end")
    f.path("M830,220 C865,220 865,265 898,265", INK, 1.4, None, True); f.text(856, 262, "no", "l", anchor="end")
    f.path("M1030,300 V328", FAINT, 1.4, "4 3", True)
    f.save("10-choose-transport.svg")


def replay_or_live():
    f = Fig(1200, 520, "Subscribing to room r9",
            "The server starts listening before it checks stored history. Time runs down in both panels.")
    for x, title, cursor in ((32, "MISSED MESSAGES TO REPLAY", 104),
                             (612, "ALREADY CAUGHT UP", 108)):
        f.zone(x, 104, 556, 334, title, PANEL)
        phone, server = x + 67, x + 488
        f.lifeline(phone, 171, 393, "Bob's phone")
        f.lifeline(server, 171, 393, "Server")
        f.msg(phone, 196, server, 196, f"subscribe(r9, after={cursor})", ACC)
        f.text(phone + 16, 224, "Server starts listening. Latest stored: 108.", "l", anchor="start")
        if cursor == 104:
            f.text(phone + 16, 249, "109 arrives at the server. It waits in the buffer.", "l", anchor="start")
            f.msg(server, 295, phone, 295, "Replay 105–108 from storage", ACC, cls="l")
            f.msg(server, 355, phone, 355, "Then send buffered message 109", OK, cls="l")
            f.text(x + 278, 421, "Bob receives 105, 106, 107, 108, then 109.", "l")
        else:
            f.text(phone + 16, 249, "Bob already has 108. The replay range is empty.", "l", anchor="start")
            f.text(phone + 16, 278, "The server switches to live delivery.", "l", anchor="start")
            f.msg(server, 355, phone, 355, "Send 109 when it arrives", OK, cls="l")
            f.text(x + 278, 421, "Bob's next message is 109.", "l")
    f.text(32, 480, "Missing history is a separate case: if Bob needs old messages that expired, the server may need to send a snapshot.", "l", anchor="start")
    f.save("11-replay-or-live.svg")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for fn in (four_transports, sse_stream, ws_handshake, ws_goroutines, slow_consumer, idle_timers,
               resume, multi_node, drain, choose, replay_or_live):
        fn()
