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
    foot = (("load grows with clients", "delay up to the interval"), ("one request per event", "works through any proxy"),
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
    f = Fig(1200, 560, "An SSE response, line by line",
            "Left: the bytes the server writes. Right: what the browser's EventSource does with each line.")
    f.rect(32, 104, 560, 420, PANEL, RULE, 1, 8)
    lines = ("HTTP/1.1 200 OK", "Content-Type: text/event-stream", "Cache-Control: no-cache", "",
             "retry: 3000", "", "id: 104", "event: message", 'data: {"room":"r9","text":"hi"}', "",
             ": ping", "", "id: 105", "event: typing", 'data: {"room":"r9","user":42}', "")
    y0 = 134
    for i, s in enumerate(lines):
        y = y0 + i * 24
        if s == "":
            f.text(56, y, "⏎  blank line", "m", anchor="start", fill=FAINT)
        else:
            f.text(56, y, s, "ml", anchor="start")
    notes = (
        (0, 2, "Response headers. Flush them at once so the", "browser fires onopen without waiting for an event."),
        (4, 4, "Reconnect delay in ms for this stream.", ""),
        (6, 6, "Event ID. The browser keeps it as lastEventId", "and sends it back as Last-Event-ID on reconnect."),
        (7, 7, "Event name. \"message\" (or no event line) fires", "onmessage; other names need addEventListener."),
        (8, 9, "Payload. A blank line ends the event and", "dispatches it."),
        (10, 10, "Comment. The browser ignores it; it keeps", "proxies and NATs from closing an idle stream."),
        (12, 14, "Next event, delivered to", "es.addEventListener(\"typing\", ...)."),
    )
    text_y = (152, 225, 262, 308, 354, 400, 448)
    for (a, b, n1, n2), ty in zip(notes, text_y):
        ya, yb = y0 + a * 24 - 14, y0 + b * 24 + 4
        f.path(f"M600,{ya} h8 V{yb} h-8", ACC, 1.3)
        ym = (ya + yb) / 2
        f.path(f"M608,{ym} C624,{ym} 624,{ty} 640,{ty}", ACC, 1.2)
        f.text(650, ty + (-4 if n2 else 5), n1, "l", anchor="start", fill=INK)
        if n2:
            f.text(650, ty + 14, n2, "l", anchor="start")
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
    f.text(570, 244, "error → cancel(ctx): both exit, hub.Remove(conn)", "l", anchor="start", fill=BAD)
    f.text(600, 420, "Never close the send channel: a publisher holding a stale reference would panic. Cancel the context instead.", "l")
    f.save("04-ws-goroutines.svg")


# 05 ─ Slow consumers ──────────────────────────────────────────────────────
def slow_consumer():
    f = Fig(1200, 480, "Publishing to a room with one slow client",
            "The hub never waits on a socket. What happens to a full queue depends on the event's class.")
    f.box(40, 210, 150, 70, ["publish", "`room r9, id 105"], dark=True)
    f.box(240, 210, 150, 70, ["hub", "snapshot r9 subs"], fill=WORK, stroke=WORK_LINE)
    f.line(190, 245, 238, 245, INK, 1.4, None, True)
    rows = (("alice", 3, "queued, sent by the pump", OK), ("bob", 8, "full: drop live copy; bob replays 105 from his cursor", BAD),
            ("carol", 8, "full, badge event: replace the slot with the latest count", WARN))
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
    f.text(600, 452, "A queue that stays full for 30 s: close with 1013 (try again later); the client reconnects and replays.", "l")
    f.save("05-slow-consumer.svg")


# 06 ─ Idle timers in the path ─────────────────────────────────────────────
def idle_timers():
    f = Fig(1200, 440, "Idle timeouts between the browser and your server",
            "Any hop closes a connection that is silent for longer than its timer. The heartbeat must beat the shortest one.")
    X0, PX = 320, 2.6   # seconds to pixels
    rows = (("mobile carrier NAT", 30, 300), ("corporate proxy", 60, 600), ("nginx proxy_read_timeout", 60, 60),
            ("AWS ALB idle timeout", 60, 60), ("Cloudflare proxy", 100, 100), ("GCP backend timeout*", 30, 30))
    for s in (0, 30, 60, 100, 150, 200, 250, 300):
        x = X0 + s * PX
        f.line(x, 104, x, 360, RULE, 1, "3 4")
        f.text(x, 380, f"{s} s", "m")
    for i, (n, lo, hi) in enumerate(rows):
        y = 116 + i * 40
        f.text(X0 - 16, y + 18, n, "lb", anchor="end")
        if lo == hi:
            f.rect(X0, y + 4, lo * PX, 22, KERN, FAINT, 1, 3)
            f.text(X0 + lo * PX + 8, y + 20, f"{lo} s" + ("" if "Cloudflare" in n else " default"), "l", anchor="start")
        else:
            f.rect(X0, y + 4, lo * PX, 22, KERN, FAINT, 1, 3)
            end = min(hi, 300)
            f.rect(X0 + lo * PX, y + 4, (end - lo) * PX, 22, PANEL, FAINT, 1, 3, "4 3")
            f.text(X0 + end * PX + 8, y + 20, f"{lo} to {hi} s", "l", anchor="start")
    f.line(X0 + 20 * PX, 100, X0 + 20 * PX, 362, OK, 2.4)
    f.text(X0 + 20 * PX - 6, 98, "heartbeat every 20 s", "lb", anchor="end", fill=OK)
    f.text(40, 412, "* On GCP's external Application Load Balancer the backend service timeout caps the whole WebSocket lifetime, idle or not. Raise it.", "l", anchor="start")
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
    f.text(X + 2 * W, 190, "trimmed (MAXLEN)", "l", fill=FAINT)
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
    f.text(X + 9 * W, yb + 20, "098 < oldest kept 101: send a snapshot + cursor 110, client shows a gap notice", "l", fill=INK)
    f.text(40, 420, "Client rules: apply the event, then save the cursor. Drop events whose ID it has already applied.", "lb", anchor="start")
    f.text(40, 444, "A crash between apply and save causes one duplicate on reconnect, which the dedupe absorbs. Saving first would lose the event.", "l", anchor="start")
    f.save("07-resume.svg")


# 08 ─ Many edge nodes ─────────────────────────────────────────────────────
def multi_node():
    f = Fig(1200, 540, "Delivering one chat message across edge nodes",
            "Each socket lives on one edge. The log makes the message durable; the bus tells the right edges to push it.")
    f.box(40, 120, 120, 56, ["alice", "sends"], fill=PANEL)
    f.box(220, 120, 150, 56, ["chat API", "auth, validate"])
    f.line(160, 148, 218, 148, INK, 1.4, None, True)
    f.text(189, 139, "POST", "m", halo=True)
    f.box(450, 112, 220, 72, ["durable log", "`XADD room:r9 → 105", "Redis Stream / Kafka"], fill=OK_SOFT, stroke=OK)
    f.line(370, 148, 448, 148, INK, 1.4, None, True)
    f.badge(410, 124, 1)
    f.box(450, 290, 220, 72, ["live bus", "`PUBLISH room:r9", "Redis Pub/Sub / NATS"], fill=WORK, stroke=WORK_LINE)
    f.line(560, 184, 560, 288, INK, 1.4, None, True)
    f.badge(578, 236, 2)
    f.text(590, 241, "after the append succeeds", "l", anchor="start")
    edges = (("edge 1", "has r9 subscribers", True, 112), ("edge 2", "no r9 subscribers", False, 250), ("edge 3", "has r9 subscribers", True, 388))
    for name, sub, has, y in edges:
        f.box(800, y, 170, 72, [name, sub], fill="#fff" if has else PANEL, stroke=INK if has else FAINT)
        if has:
            f.path(f"M670,326 C735,326 735,{y + 36} 798,{y + 36}", WORK_LINE, 1.4, None, True)
            for k in range(2):
                f.box(1030, y + k * 38, 120, 32, [("bob", "carol", "dave", "erin")[k + (0 if y == 112 else 2)]], fill=PANEL)
                f.line(970, y + 36, 1028, y + 16 + k * 38, ACC, 1.3, None, True)
    f.badge(745, 214, 3)
    f.badge(811, 486, 3)
    f.text(830, 491, "Subscribed edges push to their local sockets.", "l", anchor="start")
    f.text(830, 511, "Edge 2 has no r9 subscribers, so it gets nothing.", "l", anchor="start")
    f.text(40, 480, "A lost bus message is fine:", "lb", anchor="start")
    f.text(40, 500, "clients replay 105 from the log", "l", anchor="start")
    f.text(40, 520, "on their next reconnect.", "l", anchor="start")
    f.save("08-multi-node.svg")


# 09 ─ Reconnect storm vs jitter ───────────────────────────────────────────
def drain():
    f = Fig(1200, 470, "Reconnects after restarting a node with 200,000 sockets",
            "Same total work. The jitter window decides the peak the rest of the fleet must absorb.")
    X0, PX, BASE = 140, 30, 0
    for r, (title, y, bars, color, note) in enumerate((
            ("fixed 2 s retry", 110, [100] * 2 + [0] * 28, BAD, "200,000 in 2 s = 100,000 reconnects/s"),
            ("drain hint + full jitter over 30 s", 280, [6.7] * 30, OK, "200,000 over 30 s ≈ 6,700 reconnects/s"))):
        f.text(40, y + 4, title, "h", anchor="start")
        f.line(X0, y + 130, X0 + 30 * PX, y + 130, INK, 1.2)
        for i, v in enumerate(bars):
            h = v * 1.15
            if h:
                f.rect(X0 + i * PX + 3, y + 130 - h, PX - 6, h, BAD_SOFT if color == BAD else OK_SOFT, color, 1, 2)
        f.text(X0 + 30 * PX, y + 4, note, "lb", anchor="end", fill=color)
    for s in (0, 10, 20, 30):
        f.text(X0 + s * PX, 430, f"{s} s", "m")
    f.text(X0 + 15 * PX, 452, "seconds after the node starts closing sockets", "l")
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


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for fn in (four_transports, sse_stream, ws_handshake, ws_goroutines, slow_consumer, idle_timers,
               resume, multi_node, drain, choose):
        fn()
