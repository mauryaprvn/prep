"""Figures for markdown/system-design/01-request-path/02-single-threaded-servers.md.

Usage: python3 scripts/single-threaded-servers-figures.py
Writes to markdown/system-design/01-request-path/assets/single-threaded-servers/.
"""
import html
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "markdown/system-design/01-request-path/assets/single-threaded-servers"

INK = "#1f2328"; MUTED = "#59636e"; FAINT = "#8c959f"; RULE = "#d1d9e0"
PANEL = "#f6f8fa"; ACC = "#0a58b8"; ACC_SOFT = "#e7f0fb"; BAD = "#b42318"; BAD_SOFT = "#fdeceb"
OK = "#1a7f37"; OK_SOFT = "#e6f4ea"; KERN = "#eef1f5"; WORK = "#f3eefb"; WORK_LINE = "#8250df"
SANS = 'ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, &quot;Segoe UI&quot;, sans-serif'
MONO = 'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace'
MARKERS = {INK: "ai", ACC: "aa", BAD: "ab", FAINT: "af", OK: "ao", WORK_LINE: "aw"}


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
        """Box with centred lines. The first line is the heading; '`' prefix sets a line in mono."""
        if dark:
            fill, stroke = ACC, ACC
        self.rect(x, y, w, h, fill, stroke, 1.2, 6, dash)
        step = 20
        y0 = y + h / 2 - (len(lines) - 1) * step / 2 + 5
        for i, s in enumerate(lines):
            cls = "h" if i == 0 else "l"
            if s.startswith("`"):
                s, cls = s[1:], "m" if i else "mb"
            if s.startswith("!"):
                self.text(x + w / 2, y0 + i * step, s[1:], "lb", fill=BAD)
                continue
            self.text(x + w / 2, y0 + i * step, s, cls, fill="#ffffff" if dark else None)

    def zone(self, x, y, w, h, label, fill):
        self.rect(x, y, w, h, fill, RULE, 1, 8)
        self.text(x + 14, y + 22, label, "k", anchor="start")

    def badge(self, x, y, n, color=ACC):
        self.el.append(f'<circle cx="{x}" cy="{y}" r="11" fill="{color}"/>')
        self.text(x, y + 4.5, str(n), "n")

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
  .ml {{ font-family: {MONO}; font-size: 13.5px; }}
  .halo {{ paint-order: stroke; stroke: #ffffff; stroke-width: 5px; stroke-linejoin: round; }}
"""
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" height="{self.h}" xml:space="preserve">\n'
               f'<style>{css}</style>\n<defs>{"".join(defs)}</defs>\n'
               f'<rect width="{self.w}" height="{self.h}" fill="#ffffff"/>\n' + "\n".join(self.el) + "\n</svg>\n")
        (OUT / name).write_text(svg)


# 01 ─ Three idle connections, two designs ────────────────────────────────
def parked_vs_saved():
    f = Fig(1200, 560, "Three idle connections: parked threads vs saved records",
            "Same three sockets, nothing to read. Left: one blocked thread each. Right: one thread and a table row each.")
    for px, title in ((32, "THREAD PER CONNECTION"), (616, "EVENT LOOP")):
        f.text(px, 112, title, "k", anchor="start")
        f.zone(px, 124, 552, 190, "USER SPACE", OK_SOFT)
        f.zone(px, 330, 552, 160, "KERNEL", KERN)
    # left
    for i, (t, fd) in enumerate((("A", 17), ("B", 42), ("C", 88))):
        x = 52 + i * 180
        f.box(x, 160, 160, 120, [f"thread {t}", "user stack", "8 MB reserved", "8 KB+ touched"])
        f.box(x, 366, 160, 100, [f"fd {fd} wait queue", f"thread {t} asleep", "kernel stack 16 KB"])
        f.line(x + 80, 280, x + 80, 364, INK, 1.4, "5 4", True)
    f.text(308, 518, "Per idle connection: 1 thread, 2 stacks, 1 scheduler entity", "lb")
    # right
    f.box(640, 168, 170, 104, ["loop thread", "blocked in", "`epoll_wait()"], dark=True)
    f.rect(850, 150, 300, 146, "#fff", INK, 1.2, 6)
    f.text(1000, 172, "connection table", "h")
    rows = (("fd 17", "READING"), ("fd 42", "WAITING_UPSTREAM"), ("fd 88", "KEEPALIVE_IDLE"))
    for i, (a, b) in enumerate(rows):
        y = 186 + i * 34
        f.line(862, y, 1138, y, RULE, 1)
        f.text(876, y + 23, a, "ml", anchor="start")
        f.text(950, y + 23, b, "m", anchor="start")
    f.line(810, 220, 848, 220, INK, 1.4, None, True)
    f.box(640, 362, 290, 108, ["epoll instance", "`interest: 17, 42, 88", "`ready list: empty"])
    f.line(725, 272, 725, 360, INK, 1.4, "5 4", True)
    for i, fd in enumerate((17, 42, 88)):
        f.box(960 + (i % 3) * 66, 394, 58, 44, [f"`{fd}"], fill=PANEL, stroke=FAINT)
    f.text(1052, 380, "sockets", "l")
    f.line(930, 416, 958, 416, FAINT, 1.2)
    f.text(892, 518, "Per idle connection: 1 table row and 1 epoll entry", "lb")
    f.save("01-parked-vs-saved.svg")


# 02 ─ Readiness vs completion: syscall count ──────────────────────────────
def readiness_completion():
    f = Fig(1200, 600, "Reading 3 ready sockets: epoll vs io_uring",
            "Solid arrows cross into the kernel (a syscall). Green arrows are plain memory reads and writes.")
    # epoll panel
    f.text(32, 114, "EPOLL (READINESS)", "k", anchor="start")
    U, K = 130, 480
    for x, name in ((U, "loop thread"), (K, "kernel")):
        f.text(x, 146, name, "h")
        f.line(x, 156, x, 500, RULE, 2)
    calls = (("epoll_wait()", "ready: 17, 42, 88"), ("read(17)", "1,400 bytes"),
             ("read(42)", "600 bytes"), ("read(88)", "2,100 bytes"))
    for i, (c, r) in enumerate(calls):
        y = 196 + i * 78
        f.badge(U - 34, y, i + 1)
        f.line(U, y, K, y, INK, 1.5, None, True)
        f.text(U + 14, y - 8, c, "ml", anchor="start", halo=True)
        f.line(K, y + 30, U, y + 30, FAINT, 1.4, "5 4", True)
        f.text(K - 14, y + 22, r, "m", anchor="end", halo=True)
    f.rect(32, 520, 552, 52, BAD_SOFT, RULE, 1, 6)
    f.text(308, 552, "4 syscalls = 1 + N.  You do each read yourself.", "lb")
    # io_uring panel
    f.text(616, 114, "IO_URING (COMPLETION)", "k", anchor="start")
    U2, R, K2 = 690, 900, 1110
    f.rect(R - 70, 132, 140, 372, "#fff8e6", "#d4a72c", 1, 6)
    f.text(R, 152, "shared memory", "k")
    f.text(R, 168, "SQ and CQ rings", "l")
    for x, name in ((U2, "loop thread"), (K2, "kernel")):
        f.text(x, 146, name, "h")
        f.line(x, 156, x, 500, RULE, 2)
    f.line(U2, 214, R - 4, 214, OK, 1.6, None, True)
    f.text(U2 + 10, 204, "write 3 SQEs", "ml", anchor="start", halo=True)
    f.text(U2 + 10, 236, "recv 17, 42, 88", "m", anchor="start")
    f.badge(U2 - 34, 290, 1)
    f.line(U2, 290, K2, 290, INK, 1.5, None, True)
    f.text(U2 + 10, 280, "io_uring_enter(submit 3, wait 3)", "ml", anchor="start", halo=True)
    f.text(K2 - 8, 326, "runs 3 recvs", "m", anchor="end", halo=True)
    f.line(K2, 360, R + 4, 360, OK, 1.6, None, True)
    f.text(K2 - 8, 350, "posts 3 CQEs", "ml", anchor="end", halo=True)
    f.line(K2, 400, U2, 400, FAINT, 1.4, "5 4", True)
    f.text(U2 + 10, 392, "returns", "m", anchor="start", halo=True)
    f.line(R - 4, 452, U2, 452, OK, 1.6, None, True)
    f.text(U2 + 10, 444, "read 3 CQEs", "ml", anchor="start", halo=True)
    f.text(U2 + 10, 476, "res = bytes in your buffer", "m", anchor="start", halo=True)
    f.rect(616, 520, 552, 52, OK_SOFT, RULE, 1, 6)
    f.text(892, 552, "1 syscall for the batch.  The kernel did the reads.", "lb")
    f.save("02-readiness-vs-completion.svg")


# 03 ─ One loop turn ───────────────────────────────────────────────────────
def loop_turn():
    f = Fig(1200, 640, "One event-loop turn",
            "The steps of the loop code, top to bottom. Only step 1 sleeps; every other step must be short.")
    X, W = 120, 520
    steps = (
        (110, 64, ["`epoll_wait(timeout = next timer)"], "Sleeps until a socket is ready or the", "next timer is due. The only wait."),
        (196, 52, ["`run_due_timers()"], "Fails requests and closes connections", "whose deadline has passed."),
        (270, 196, None, "Per ready fd, bounded by a read and a", "write budget so one busy fd cannot take the turn."),
        (488, 52, ["`run_ready_continuations()"], "DB replies and worker results that", "arrived during this turn."),
        (562, 52, ["`record_loop_lag()"], "How late this turn started.", "The metric for a blocked loop."),
    )
    for i, (y, h, lines, n1, n2) in enumerate(steps):
        f.badge(X - 30, y + 20, i + 1)
        if lines:
            f.box(X, y, W, h, lines, fill=ACC_SOFT if i == 0 else "#fff", stroke=ACC if i == 0 else INK)
        f.text(X + W + 44, y + 22, n1, "l", anchor="start")
        f.text(X + W + 44, y + 42, n2, "l", anchor="start")
    # step 3 expanded
    y = 270
    f.rect(X, y, W, 196, PANEL, INK, 1.2, 6)
    f.text(X + 16, y + 24, "for each ready fd:", "ml", anchor="start")
    sub = ("read until EAGAIN or budget", "parse; if request complete: start_handler()",
           "write until EAGAIN or budget", "update_interest(readable / writable)")
    for j, s in enumerate(sub):
        yy = y + 44 + j * 36
        f.rect(X + 36, yy, W - 56, 28, "#fff", RULE, 1, 4)
        f.text(X + 50, yy + 19, s, "ml", anchor="start")
        if j < 3:
            f.line(X + 60, yy + 28, X + 60, yy + 36, FAINT, 1.2)
    f.text(X + W + 44, y + 96, "start_handler() sends any DB call on a", "l", anchor="start")
    f.text(X + W + 44, y + 116, "non-blocking socket and returns at once.", "l", anchor="start")
    # arrows between steps
    for y1, y2 in ((174, 194), (248, 268), (466, 486), (540, 560)):
        f.line(X + W / 2, y1, X + W / 2, y2, INK, 1.4, None, True)
    f.path(f"M{X},{588} H44 V142 H{X - 2}", INK, 1.4, None, True)
    f.el.append(f'<text class="l" x="36" y="365" text-anchor="middle" transform="rotate(-90 36 365)">next turn</text>')
    f.save("03-loop-turn.svg")


# 04 ─ Three overlapping requests ──────────────────────────────────────────
def overlapping():
    f = Fig(1200, 470, "Requests A, B, C on one loop thread",
            "The loop runs one short slice at a time. Each request spends most of its life waiting outside the thread.")
    T0, DT = 240, 150
    xs = [T0 + i * DT for i in range(6)]
    for i, x in enumerate(xs):
        f.text(x + 55, 112, f"t{i}", "ml")
        f.line(x, 120, x, 420, RULE, 1, "3 4")
    lanes = ("loop thread", "request A", "request B", "request C", "database", "cache")
    ly = {n: 140 + i * 46 for i, n in enumerate(lanes)}
    for n, y in ly.items():
        f.text(230, y + 22, n, "h", anchor="end")
    slices = ("accept A", "read A, query", "read B, lookup", "read C, write C", "write B", "write A")
    for i, s in enumerate(slices):
        f.box(xs[i] + 4, ly["loop thread"], DT - 8, 32, [s], fill=ACC, stroke=ACC, dark=True)

    def bar(lane, a, b, label, kind):
        fill, stroke, dash = {"cpu": (ACC_SOFT, ACC, None), "wait": ("#fff", FAINT, "5 4"),
                              "work": (WORK, WORK_LINE, None), "done": (OK_SOFT, OK, None)}[kind]
        f.rect(a, ly[lane], b - a, 32, fill, stroke, 1.2, 5, dash)
        f.text((a + b) / 2, ly[lane] + 21, label, "l")

    bar("request A", xs[0] + 4, xs[2] - 4, "accepted, query sent", "cpu")
    bar("request A", xs[2] + 4, xs[5] - 4, "waiting for DB: a table row, no thread", "wait")
    bar("request A", xs[5] + 4, xs[5] + DT - 4, "response", "done")
    bar("request B", xs[2] + 4, xs[3] - 4, "lookup sent", "cpu")
    bar("request B", xs[3] + 4, xs[4] - 4, "waiting", "wait")
    bar("request B", xs[4] + 4, xs[5] - 4, "response", "done")
    bar("request C", xs[3] + 4, xs[4] - 4, "response", "done")
    bar("database", xs[2] + 4, xs[5] - 4, "query runs on the DB host", "work")
    bar("cache", xs[3] + 4, xs[4] - 4, "lookup", "work")
    f.save("04-overlapping-requests.svg")


# 05 ─ Connection states ───────────────────────────────────────────────────
def states():
    f = Fig(1200, 540, "States of one HTTP connection in the loop",
            "Each arrow is one event the loop handles. The state lives in the connection record, not on a stack.")
    B = {"READING": (90, 250), "HANDLING": (390, 250), "WAITING_UPSTREAM": (620, 130),
         "WRITING": (850, 250), "KEEPALIVE_IDLE": (470, 410), "CLOSED": (900, 420)}
    w, h = 200, 54
    for n, (x, y) in B.items():
        bad = n == "CLOSED"
        f.box(x, y, w, h, [f"`{n}"], fill=BAD_SOFT if bad else (ACC_SOFT if n == "WAITING_UPSTREAM" else "#fff"),
              stroke=BAD if bad else INK)
    f.line(40, 277, 88, 277, INK, 1.4, None, True)
    f.text(40, 268, "accept", "l", anchor="start")
    f.line(290, 277, 388, 277, INK, 1.4, None, True)
    f.text(339, 268, "request", "l"); f.text(339, 300, "complete", "l")
    f.path("M490,250 C500,180 560,160 618,158", INK, 1.4, None, True)
    f.text(470, 186, "upstream call sent", "l", anchor="end")
    f.path("M820,158 C880,160 940,190 948,248", INK, 1.4, None, True)
    f.text(912, 180, "reply event", "l", anchor="start")
    f.line(590, 277, 848, 277, INK, 1.4, None, True)
    f.text(719, 268, "response ready", "l")
    f.path("M900,304 C880,380 800,430 672,436", INK, 1.4, None, True)
    f.text(835, 372, "sent, keep-alive", "l", anchor="end")
    f.path("M470,437 C320,440 200,380 190,306", INK, 1.4, None, True)
    f.text(250, 420, "readable", "l", anchor="end")
    f.line(1000, 304, 1000, 418, BAD, 1.4, None, True)
    f.text(1010, 366, "sent, close", "l", anchor="start")
    # self loops
    f.path("M150,250 C130,190 230,190 210,248", INK, 1.4, None, True)
    f.text(180, 184, "partial request: EAGAIN", "l")
    f.path("M1050,264 C1100,250 1100,305 1052,292", INK, 1.4, None, True)
    f.text(1060, 222, "partial write:", "l", anchor="start")
    f.text(1060, 240, "wait writable", "l", anchor="start")
    f.text(1168, 500, "From any state: deadline passed, error, or peer closed", "l", anchor="end", fill=BAD)
    f.save("05-connection-states.svg")


# 06 ─ Queues on the request path ──────────────────────────────────────────
def queues():
    f = Fig(1200, 600, "Queues on one request's path and what happens when each is full",
            "Each box is a queue. The red line is its behaviour when full. The loop owns the user-space ones.")
    f.zone(32, 100, 520, 470, "KERNEL", KERN)
    f.zone(572, 100, 596, 470, "USER SPACE (LOOP PROCESS)", OK_SOFT)
    BW, BH = 200, 66
    f.box(52, 216, 150, BH, ["NIC RX ring", "!full: drop packet"], fill=PANEL)
    f.box(300, 132, 228, BH, ["accept queue", "!full: drop SYN / ACK"])
    f.box(300, 216, 228, BH, ["socket recv buffer", "!full: shrink TCP window"])
    f.box(300, 360, 228, BH, ["socket send buffer", "!full: write() = EAGAIN"])
    f.box(52, 360, 150, BH, ["NIC TX ring", "to the network"], fill=PANEL)
    f.box(300, 470, 228, BH, ["epoll ready list", "bounded by watched fds"])
    f.line(202, 249, 298, 249, INK, 1.4, None, True)
    f.path("M202,236 C250,236 250,165 298,165", INK, 1.4, None, True)
    f.line(298, 393, 204, 393, INK, 1.4, None, True)
    f.box(600, 216, 210, BH, ["input buffer", "!full: stop reading fd"])
    f.box(600, 360, 210, BH, ["output buffer", "!full: close slow client"])
    f.box(850, 216, 110, 210, ["handler", "on the", "loop"], dark=True)
    f.line(528, 249, 598, 249, INK, 1.4, None, True)
    f.text(563, 240, "read", "m", halo=True)
    f.line(810, 249, 848, 249, INK, 1.4, None, True)
    f.line(848, 393, 812, 393, INK, 1.4, None, True)
    f.line(598, 393, 530, 393, INK, 1.4, None, True)
    f.text(563, 384, "write", "m", halo=True)
    f.path("M528,503 H905 V428", ACC, 1.4, "5 4", True)
    f.text(716, 495, "epoll_wait returns ready fds", "l", halo=True)
    f.box(990, 150, 160, BH, ["worker submit q", "!full: reject, 503"], fill=WORK, stroke=WORK_LINE)
    f.box(990, 290, 160, BH, ["worker threads", "N = cores"], fill=WORK, stroke=WORK_LINE)
    f.box(990, 430, 160, BH, ["completion q", "loop drains it"], fill=WORK, stroke=WORK_LINE)
    f.path("M960,240 C975,240 975,183 988,183", WORK_LINE, 1.4, None, True)
    f.line(1070, 216, 1070, 288, WORK_LINE, 1.4, None, True)
    f.line(1070, 356, 1070, 428, WORK_LINE, 1.4, None, True)
    f.path("M988,463 C972,463 975,410 962,410", WORK_LINE, 1.4, None, True)
    f.save("06-queue-map.svg")


# 07 ─ TCP backpressure across two hosts ───────────────────────────────────
def backpressure():
    f = Fig(1200, 520, "Backpressure from a slow handler to the sender",
            "Data flows right (grey). Each full queue stops the one before it (red, in numbered order).")
    f.zone(32, 100, 430, 220, "SENDER HOST", PANEL)
    f.zone(738, 100, 430, 220, "RECEIVER HOST", PANEL)
    f.box(52, 170, 170, 80, ["producer", "app writes"])
    f.box(262, 170, 180, 80, ["send buffer", "kernel"], fill=KERN)
    f.box(758, 170, 120, 80, ["recv buffer", "kernel"], fill=KERN)
    f.box(898, 170, 120, 80, ["input buffer", "loop"])
    f.box(1038, 170, 112, 80, ["handler", "slow"], fill=BAD_SOFT, stroke=BAD)
    for a, b in ((222, 260), (442, 756), (878, 896), (1018, 1036)):
        f.line(a, 196, b, 196, FAINT, 2, None, True)
    f.text(600, 186, "TCP segments", "l")
    f.line(756, 228, 444, 228, BAD, 1.6, "6 4", True)
    f.text(600, 248, "ACKs advertise window = 0", "l", fill=BAD)
    f.badge(1094, 152, 1, BAD); f.badge(958, 152, 2, BAD); f.badge(818, 152, 3, BAD)
    f.badge(600, 270, 4, BAD); f.badge(372, 152, 5, BAD); f.badge(300, 152, 6, BAD); f.badge(137, 152, 7, BAD)
    steps = ("Handler falls behind.",
             "Input buffer reaches its high watermark; the loop drops read interest for the fd.",
             "Kernel receive buffer fills because nobody reads it.",
             "Receiver advertises a zero window in its ACKs.",
             "Sender's kernel stops transmitting.",
             "Sender's send buffer fills.",
             "write() returns EAGAIN; the sender's loop stops producing for that connection.")
    for i, s in enumerate(steps):
        y = 350 + i * 22
        f.badge(52, y - 5, i + 1, BAD)
        f.text(72, y, s, "l", anchor="start")
    f.save("07-tcp-backpressure.svg")


# 08 ─ Worker pool round trip ──────────────────────────────────────────────
def worker_pool():
    f = Fig(1200, 520, "Offloading a CPU job and getting the result back to the loop",
            "The loop never waits for a worker. A full queue is a fast rejection, and a done job wakes the loop through an fd.")
    f.zone(32, 100, 1136, 290, "USER SPACE", OK_SOFT)
    f.zone(32, 404, 1136, 90, "KERNEL", KERN)
    f.box(56, 176, 170, 110, ["loop thread", "`try_submit(job)", "state = WAITING"], dark=True)
    f.box(300, 176, 200, 110, ["submit queue", "bounded, e.g. 1,000"], fill=WORK, stroke=WORK_LINE)
    for i in range(3):
        f.box(574, 150 + i * 56, 170, 46, [f"worker {i + 1}"], fill=WORK, stroke=WORK_LINE)
    f.text(659, 336, "N workers = cores", "l")
    f.box(818, 176, 170, 110, ["completion queue", "job id + result"], fill=WORK, stroke=WORK_LINE)
    f.box(1030, 176, 120, 110, ["503", "to client"], fill=BAD_SOFT, stroke=BAD)
    f.line(226, 231, 298, 231, INK, 1.4, None, True)
    f.line(500, 231, 572, 231, WORK_LINE, 1.4, None, True)
    f.line(744, 231, 816, 231, WORK_LINE, 1.4, None, True)
    f.path("M400,176 V124 H1090 V174", BAD, 1.4, "5 4", True)
    f.text(745, 118, "queue full: reject at once, never block the loop", "l", fill=BAD, halo=True)
    f.box(574, 420, 340, 58, ["eventfd", "in the loop's epoll interest list"])
    f.path("M903,286 V350 H760 V418", WORK_LINE, 1.4, None, True)
    f.text(842, 344, "write(eventfd)", "m", halo=True)
    f.path("M574,449 H141 V288", ACC, 1.4, None, True)
    f.text(360, 440, "readable: drain completions, resume connections", "l", halo=True)
    f.save("08-worker-pool.svg")


# 09 ─ Many loops on one port ──────────────────────────────────────────────
def reuseport():
    f = Fig(1200, 500, "Four loop processes accepting on port 443",
            "Left: one shared listening socket. Right: SO_REUSEPORT gives each process its own socket and accept queue.")
    f.text(32, 114, "SHARED LISTENING SOCKET", "k", anchor="start")
    f.text(616, 114, "SO_REUSEPORT", "k", anchor="start")
    # left
    f.box(52, 140, 140, 60, ["new connection"], fill=PANEL)
    f.box(230, 140, 300, 60, ["one accept queue"], fill=KERN)
    f.line(192, 170, 228, 170, INK, 1.4, None, True)
    for i in range(4):
        x = 52 + i * 130
        ok = i == 0
        f.box(x, 300, 118, 70, [f"loop {i + 1}", "accepts" if ok else "!EAGAIN"],
              fill=OK_SOFT if ok else BAD_SOFT, stroke=OK if ok else BAD)
        f.path(f"M380,200 C380,250 {x + 59},250 {x + 59},298", OK if ok else BAD, 1.4, None if ok else "5 4", True)
    f.text(308, 404, "One connection wakes all 4 waiters; 3 find nothing.", "l")
    f.text(308, 426, "EPOLLEXCLUSIVE (Linux 4.5) wakes one.", "l")
    # right
    f.box(636, 140, 140, 60, ["new connection"], fill=PANEL)
    f.box(816, 140, 330, 60, ["kernel: hash(4-tuple) % 4"], fill=KERN)
    f.line(776, 170, 814, 170, INK, 1.4, None, True)
    for i in range(4):
        x = 636 + i * 130
        f.box(x, 250, 118, 44, [f"queue {i + 1}"], fill=KERN)
        f.box(x, 324, 118, 46, [f"loop {i + 1}"], fill=OK_SOFT, stroke=OK)
        f.line(x + 59, 294, x + 59, 322, INK, 1.4, None, True)
        f.path(f"M981,200 C981,225 {x + 59},225 {x + 59},248", OK if i == 2 else FAINT, 1.4, None, True)
    f.text(892, 404, "Each connection goes to one queue; one process wakes.", "l")
    f.text(892, 426, "Skews with few client IPs or long-lived connections.", "l")
    f.text(892, 448, "A closed listener resets its queued connections", "l")
    f.text(892, 470, "unless net.ipv4.tcp_migrate_req=1 (Linux 5.14).", "l")
    f.save("09-reuseport.svg")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for fn in (parked_vs_saved, readiness_completion, loop_turn, overlapping, states, queues,
               backpressure, worker_pool, reuseport):
        fn()
