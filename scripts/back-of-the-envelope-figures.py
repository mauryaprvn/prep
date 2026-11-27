"""Figures for markdown/system-design/00-estimation/01-back-of-the-envelope-estimation.md.

Usage: python3 scripts/back-of-the-envelope-figures.py
Writes to markdown/system-design/00-estimation/assets/back-of-the-envelope-estimation/.
"""
import html
import math
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "markdown/system-design/00-estimation/assets/back-of-the-envelope-estimation"

INK = "#1f2328"; MUTED = "#59636e"; FAINT = "#8c959f"; RULE = "#d1d9e0"
PANEL = "#f6f8fa"; ACC = "#0a58b8"; ACC_SOFT = "#e7f0fb"
ORG = "#bc4c00"; ORG_SOFT = "#fff1e5"; OK = "#1a7f37"; OK_SOFT = "#e6f4ea"
SANS = 'ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, &quot;Segoe UI&quot;, sans-serif'
MONO = 'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace'
MARKERS = {INK: "ai", ACC: "aa", ORG: "ao", FAINT: "af", OK: "ak"}


def esc(s):
    return html.escape(s, quote=False)


class Fig:
    def __init__(self, w, h, title, sub):
        self.w, self.h = w, h
        self.el = []
        self.text(32, 42, title, "t", anchor="start")
        self.text(32, 68, sub, "s", anchor="start")
        self.line(32, 86, w - 32, 86, RULE, 1)

    def text(self, x, y, s, cls="l", anchor="middle", fill=None, halo=False):
        f = f' style="fill:{fill}"' if fill else ""
        c = f"{cls} halo" if halo else cls
        self.el.append(f'<text class="{c}" x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}"{f}>{esc(s)}</text>')

    def line(self, x1, y1, x2, y2, color=INK, w=1.5, dash=None, arrow=False):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        m = f' marker-end="url(#{MARKERS[color]})"' if arrow else ""
        self.el.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{color}" stroke-width="{w}"{d}{m}/>')

    def path(self, d, color=INK, w=1.5, fill="none", dash=None):
        ds = f' stroke-dasharray="{dash}"' if dash else ""
        self.el.append(f'<path d="{d}" fill="{fill}" stroke="{color}" stroke-width="{w}"{ds}/>')

    def rect(self, x, y, w, h, fill="#fff", stroke=INK, sw=1.2, rx=6):
        self.el.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')

    def dot(self, x, y, r=6, color=ACC):
        self.el.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{color}"/>')

    def save(self, name):
        defs = "".join(
            f'<marker id="{mid}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0.8 L9.5,5 L0,9.2 Z" fill="{c}"/></marker>'
            for c, mid in MARKERS.items())
        css = f"""
  text {{ font-family: {SANS}; fill: {INK}; white-space: pre; }}
  .t {{ font-size: 22px; font-weight: 650; }}
  .s {{ font-size: 15px; fill: {MUTED}; }}
  .h {{ font-size: 16px; font-weight: 650; }}
  .l {{ font-size: 15px; fill: {MUTED}; }}
  .li {{ font-size: 15px; }}
  .k {{ font-size: 14px; font-weight: 650; fill: {MUTED}; letter-spacing: 0.6px; }}
  .m {{ font-family: {MONO}; font-size: 15px; fill: {MUTED}; }}
  .mb {{ font-family: {MONO}; font-size: 15px; font-weight: 650; }}
  .big {{ font-family: {MONO}; font-size: 26px; font-weight: 700; }}
  .halo {{ paint-order: stroke; stroke: #ffffff; stroke-width: 5px; stroke-linejoin: round; }}
"""
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" height="{self.h}" xml:space="preserve">\n'
               f'<style>{css}</style>\n<defs>{defs}</defs>\n'
               f'<rect width="{self.w}" height="{self.h}" fill="#ffffff"/>\n' + "\n".join(self.el) + "\n</svg>\n")
        (OUT / name).write_text(svg)


# 01 ─ Per day to per second ──────────────────────────────────────────────
def per_day_ruler():
    f = Fig(1200, 430, "Events per day and events per second",
            "Both rulers use the same log scale. Each lower value is the upper value divided by 10⁵, the seconds in a day rounded up.")
    x0, dx = 150, 150   # 10^5 per day at x0, one decade per dx
    yt, yb = 160, 290
    f.text(40, yt + 5, "per day", "h", anchor="start")
    f.text(40, yb + 5, "per second", "h", anchor="start")
    f.line(x0 - 20, yt, x0 + 6 * dx + 20, yt, INK, 1.5)
    f.line(x0 - 20, yb, x0 + 6 * dx + 20, yb, INK, 1.5)
    top = ["100K", "1M", "10M", "100M", "1B", "10B", "100B"]
    bot = ["1", "10", "100", "1K", "10K", "100K", "1M"]
    for i in range(7):
        x = x0 + i * dx
        f.line(x, yt - 8, x, yt + 8, INK, 1.5)
        f.line(x, yb - 8, x, yb + 8, INK, 1.5)
        f.line(x, yt + 14, x, yb - 14, RULE, 1, "4 4")
        f.text(x, yt - 18, top[i], "mb")
        f.text(x, yb + 32, bot[i], "mb")
    f.text(x0 + 6 * dx + 50, (yt + yb) / 2 + 5, "÷ 10⁵", "big", anchor="start", fill=ACC)
    for i, label in ((1, "1M a day ≈ 10 a second"), (4, "1B a day ≈ 10K a second")):
        x = x0 + i * dx
        f.dot(x, yt, 7, ACC)
        f.dot(x, yb, 7, ACC)
        f.line(x, yt + 9, x, yb - 9, ACC, 2)
        f.text(x + 10, (yt + yb) / 2 + 5, label, "li", anchor="start", fill=ACC, halo=True)
    f.text(32, 372, "1 day = 86,400 s ≈ 10⁵ s        1 month ≈ 2.6 × 10⁶ s ≈ 3 × 10⁶ s        1 year ≈ 3.2 × 10⁷ s ≈ π × 10⁷ s", "m", anchor="start")
    f.text(32, 400, "Dividing by 10⁵ instead of 86,400 makes every rate about 14% low.", "l", anchor="start")
    f.save("01-per-day-per-second.svg")


# 03 ─ Latency ladder ─────────────────────────────────────────────────────
def latency_ladder():
    f = Fig(1200, 500, "Latency from 1 ns to 1 s",
            "Log scale. Blue points: main memory 100 ns, SSD read 100 µs, cross-ocean round trip 100 ms. Lower row: each latency × 10⁹.")
    x0, dx, ya = 110, 112, 300   # 1 ns at x0, one decade per dx
    def X(sec):
        return x0 + (math.log10(sec) + 9) * dx
    # band shading
    for lo, hi, label in ((-9, -6, "ns: CPU caches, memory"), (-6, -3, "µs: SSDs, datacenter network"), (-3, 0, "ms: hard disks, long distance")):
        f.rect(X(10 ** lo), 108, X(10 ** hi) - X(10 ** lo), 38, PANEL, RULE, 1, 4)
        f.text((X(10 ** lo) + X(10 ** hi)) / 2, 133, label, "k")
    f.line(X(1e-9) - 10, ya, X(1) + 10, ya, INK, 1.5)
    ticks = ["1 ns", "10 ns", "100 ns", "1 µs", "10 µs", "100 µs", "1 ms", "10 ms", "100 ms", "1 s"]
    for i, t in enumerate(ticks):
        x = x0 + i * dx
        f.line(x, ya - 6, x, ya + 6, INK, 1.5)
        f.text(x, ya + 26, t, "m")
    pts = [
        (1e-9, "L1 cache", 250, False, "1 s"),
        (1e-7, "main memory", 200, True, "2 min"),
        (1e-4, "SSD random read", 250, True, "1 day"),
        (5e-4, "same-datacenter round trip", 196, False, "6 days"),
        (1e-2, "HDD seek", 250, False, "4 months"),
        (1e-1, "cross-ocean round trip", 196, True, "3 years"),
    ]
    for sec, label, ly, anchor, human in pts:
        x = X(sec)
        c = ACC if anchor else INK
        f.line(x, ly + 8, x, ya - 8, c if anchor else FAINT, 1.5)
        f.dot(x, ya, 7 if anchor else 5, c)
        f.text(x, ly, label, "li" if not anchor else "h", fill=c if anchor else None, halo=True)
        f.line(x, ya + 40, x, 380, RULE, 1, "3 4")
        f.text(x, 404, human, "mb", fill=c if anchor else None)
    f.text(32, 404, "× 10⁹", "k", anchor="start")
    f.text(32, 446, "Light in fibre travels about 200 km per ms, so a round trip takes at least 1 ms per 100 km of distance.", "l", anchor="start")
    f.text(32, 470, "New York to London is 5,600 km: at least 56 ms.", "l", anchor="start")
    f.save("03-latency-ladder.svg")


# 04 ─ Time to move 1 TB ──────────────────────────────────────────────────
def move_a_terabyte():
    f = Fig(1200, 420, "Time to read or send 1 TB",
            "Log scale. An NVMe SSD and a 10 Gbps link both move about 1 GB/s.")
    rows = [
        ("memory", "10 GB/s", 1e2, "100 s"),
        ("NVMe SSD, 10 Gbps link", "1 GB/s", 1e3, "17 min"),
        ("hard disk, 1 Gbps link", "100 MB/s", 1e4, "3 hours"),
        ("100 Mbps internet uplink", "10 MB/s", 1e5, "1 day"),
    ]
    x0, dx = 400, 170   # 10 s at x0
    def X(sec):
        return x0 + (math.log10(sec) - 1) * dx
    for i, t in enumerate(("10 s", "100 s", "1,000 s", "10⁴ s", "10⁵ s")):
        x = x0 + i * dx
        f.line(x, 110, x, 330, RULE, 1, "3 4")
        f.text(x, 352, t, "m")
    for i, (name, rate, sec, human) in enumerate(rows):
        y = 124 + i * 52
        hl = rate == "1 GB/s"
        f.text(32, y + 23, name, "h" if hl else "li", anchor="start", fill=ACC if hl else None)
        f.text(370, y + 23, rate, "mb", anchor="end", fill=ACC if hl else None)
        f.rect(x0, y + 4, X(sec) - x0, 28, ACC if hl else ACC_SOFT, ACC, 1, 3)
        f.text(X(sec) + 12, y + 24, human, "mb", anchor="start")
    f.text(32, 396, "Link speeds are in bits per second. Divide by 8 for bytes, or by 10 to allow for protocol overhead: 10 Gbps ≈ 1 GB/s.", "l", anchor="start")
    f.save("05-move-a-terabyte.svg")


# 05 ─ One box ladder ─────────────────────────────────────────────────────
def one_box():
    f = Fig(1200, 500, "Planning rates for one server",
            "Log scale, per second. One server: 32 to 64 cores, 256 GB RAM, NVMe, a 10 to 25 Gbps NIC.")
    ax = 520
    yf = lambda v: 450 - (math.log10(v) - 3) * 100   # 1K/s at y=450
    f.line(ax, yf(1e3) + 20, ax, yf(1e6) - 20, INK, 1.5)
    for v, t in ((1e3, "1K"), (1e4, "10K"), (1e5, "100K"), (1e6, "1M")):
        y = yf(v)
        f.line(ax - 6, y, ax + 6, y, INK, 1.5)
        f.text(ax + 14, y + 5, t, "mb", anchor="start", halo=True)
    f.text(ax - 30, 116, "ONE SERVER", "k", anchor="end")
    f.text(ax + 100, 116, "REBUILD FROM", "k", anchor="start")
    rows = [
        (1e6, "idle open connections", "20 KB each × 10⁶ = 20 GB of RAM"),
        (1e5, "Redis GET/SET, one instance", "one thread, about 10 µs a command"),
        (1e4, "SQL indexed reads", "about 1 ms CPU a query, 10 of 32 cores busy"),
        (1e4, "app requests at 3 ms CPU", "32 cores ÷ 3 ms ≈ 10K"),
        (2e3, "SQL durable writes, 1K to 5K", "a log flush takes 0.1 to 1 ms"),
    ]
    seen = {}
    for v, a, b in rows:
        y = yf(v) + seen.get(v, 0)
        seen[v] = seen.get(v, 0) + 34
        f.dot(ax, yf(v), 5, INK)
        f.text(ax - 30, y + 5, a, "li", anchor="end")
        f.text(ax + 100, y + 5, b, "m", anchor="start")
    f.save("06-one-server.svg")


# 02 ─ Size ladder ─────────────────────────────────────────────────────────
def glyph(f, kind, cx, cy):
    c = ACC
    if kind == "B":
        f.rect(cx - 22, cy - 22, 44, 44, ACC_SOFT, c, 1.5, 6)
        f.text(cx, cy + 9, "A", "big", fill=c)
    elif kind == "KB":
        f.rect(cx - 40, cy - 16, 80, 32, ACC_SOFT, c, 1.5, 4)
        for dx in (-14, 12):
            f.line(cx + dx, cy - 16, cx + dx, cy + 16, c, 1.2)
        for x0, x1 in ((-34, -20), (-8, 6), (18, 34)):
            f.line(cx + x0, cy, cx + x1, cy, c, 2)
    elif kind == "MB":
        f.rect(cx - 34, cy - 26, 68, 52, ACC_SOFT, c, 1.5, 4)
        f.path(f"M{cx-30},{cy+22} L{cx-10},{cy-4} L{cx+4},{cy+12} L{cx+14},{cy+2} L{cx+30},{cy+22} Z", c, 1.2, fill=ACC)
        f.dot(cx + 18, cy - 12, 6, ORG)
    elif kind == "GB":
        f.rect(cx - 40, cy - 24, 80, 48, INK, INK, 1, 3)
        for i in range(6):
            x = cx - 34 + i * 13
            f.rect(x, cy - 20, 7, 6, "#fff", "#fff", 0, 1)
            f.rect(x, cy + 14, 7, 6, "#fff", "#fff", 0, 1)
        f.rect(cx - 30, cy - 10, 26, 20, ACC_SOFT, ACC_SOFT, 0, 2)
        f.rect(cx + 4, cy - 10, 26, 20, ACC_SOFT, ACC_SOFT, 0, 2)
    elif kind == "TB":
        f.rect(cx - 38, cy - 22, 76, 44, ACC_SOFT, c, 1.5, 8)
        f.dot(cx + 22, cy + 8, 5, c)
        f.line(cx - 26, cy - 8, cx + 10, cy - 8, c, 2)
    elif kind == "PB":
        for i in range(4):
            y = cy - 28 + i * 15
            f.rect(cx - 38, y, 76, 12, ACC_SOFT, c, 1.3, 2)
            f.dot(cx + 28, y + 6, 2.5, c)


def size_ladder():
    f = Fig(1200, 470, "Common sizes, from 1 byte to 1 petabyte",
            "Each box is 1,000 times the one to its left.")
    cols = [
        ("B", "1 B", ["one ASCII letter", "8 B: a timestamp", "16 B: a UUID"]),
        ("KB", "1 KB", ["a database row", "with its indexes"]),
        ("MB", "1 MB", ["a phone photo", "a minute of MP3"]),
        ("GB", "1 GB", ["an hour of SD video", "HD 3 GB, 4K 7 GB"]),
        ("TB", "1 TB", ["a million photos", "4 phones of 256 GB"]),
        ("PB", "1 PB", ["a billion photos", "50 disks of 20 TB"]),
    ]
    w, gap, y = 150, 46, 112
    for i, (kind, unit, lines) in enumerate(cols):
        x = 32 + i * (w + gap)
        f.rect(x, y, w, 250, PANEL, RULE, 1, 8)
        glyph(f, kind, x + w / 2, y + 56)
        f.text(x + w / 2, y + 132, unit, "big")
        for j, s in enumerate(lines):
            f.text(x + w / 2, y + 172 + j * 24, s, "l")
        if i < len(cols) - 1:
            f.line(x + w + 4, y + 124, x + w + gap - 4, y + 124, FAINT, 1.5, arrow=True)
            f.text(x + w + gap / 2, y + 110, "×1000", "m")
    f.text(32, 410, "Example:", "h", anchor="start")
    f.text(130, 410, "10M items a day × 1 KB = 10 GB a day,  × 365 ≈ 4 TB a year", "mb", anchor="start")
    f.text(130, 438, "10M items a day × 1 MB = 10 TB a day,  × 365 ≈ 4 PB a year", "mb", anchor="start")
    f.save("02-size-ladder.svg")


# 04 ─ Distance and round trip ─────────────────────────────────────────────
def light_distance():
    f = Fig(1200, 380, "Shortest possible round trip by distance",
            "Light in fibre covers 200 km per ms, so a round trip takes at least 1 ms per 100 km. Real paths add 20 to 60%.")
    x0, x1, ya = 120, 1120, 250
    X = lambda km: x0 + km / 20000 * (x1 - x0)
    f.line(x0, ya, x1, ya, INK, 2)
    for km in range(0, 20001, 5000):
        x = X(km)
        f.line(x, ya - 7, x, ya + 7, INK, 1.5)
        f.text(x, ya + 30, f"{km:,} km", "m")
        f.text(x, ya + 54, f"{km // 100} ms", "mb", fill=ACC)
    pts = [
        (4100, "San Francisco–New York", -1),
        (5600, "New York–London", 1),
        (10900, "London–Singapore", -1),
        (11900, "San Francisco–Sydney", 1),
        (20000, "other side of the Earth", -1),
    ]
    for km, name, side in pts:
        x = X(km)
        f.dot(x, ya, 7, ACC)
        ly = ya - 70 if side < 0 else ya - 120
        f.line(x, ly + 10, x, ya - 9, FAINT, 1)
        anchor = "end" if km == 20000 else "middle"
        f.text(x, ly - 18, name, "li", anchor=anchor)
        f.text(x, ly, f"≥ {km // 100} ms", "mb", anchor=anchor, fill=ACC)
    f.text(32, ya + 30, "distance", "k", anchor="start")
    f.text(32, ya + 54, "RTT", "k", anchor="start")
    f.text(32, 350, "Inside one datacenter: about 0.5 ms.  Between zones in one region: 1 to 2 ms.", "l", anchor="start")
    f.save("04-light-distance.svg")


# 07 ─ Queue at 50% and 90% ────────────────────────────────────────────────
def mm1(rho, T, seed):
    import random
    r = random.Random(seed)
    t, arr = 0.0, []
    while t < T:
        t += r.expovariate(rho)
        arr.append(t)
    free, events, waits = 0.0, [], []
    for a in arr:
        start = max(a, free)
        free = start + r.expovariate(1.0)
        events.append((a, 1))
        events.append((free, -1))
        waits.append(free - a)
    events.sort()
    return events, sum(waits) / len(waits)


def queue_sim(seeds=(21, 23)):
    f = Fig(1200, 520, "Requests waiting at 50% and at 90% busy",
            "One server, random arrivals, same average service time. Height is the number of requests in the system.")
    T = 120
    x0, x1 = 230, 1150
    X = lambda t: x0 + t / T * (x1 - x0)
    rows = [(0.5, seeds[0], 230, "50% busy", "about 2× the service time"),
            (0.9, seeds[1], 440, "90% busy", "about 10× the service time")]
    for rho, seed, base, name, avg in rows:
        ev, _ = mm1(rho, T, seed)
        n, pts = 0, [f"{X(0):.1f},{base:.1f}"]
        for t, d in ev:
            if t > T:
                break
            pts.append(f"{X(t):.1f},{base - min(n, 15) * 9:.1f}")
            n += d
            pts.append(f"{X(t):.1f},{base - min(n, 15) * 9:.1f}")
        pts.append(f"{X(T):.1f},{base - min(n, 15) * 9:.1f}")
        pts.append(f"{X(T):.1f},{base:.1f}")
        c = ACC if rho < 0.8 else ORG
        soft = ACC_SOFT if rho < 0.8 else ORG_SOFT
        f.line(x0, base - 90, x1, base - 90, RULE, 1, "3 4")
        f.path("M" + " L".join(pts) + " Z", c, 1.2, fill=soft)
        f.line(x0, base, x1, base, INK, 1.5)
        f.text(x0 - 8, base - 85, "10", "m", anchor="end")
        f.text(x0 - 8, base + 5, "0", "m", anchor="end")
        f.text(32, base - 64, name, "h", anchor="start", fill=c)
        f.text(32, base - 40, "time in system:", "l", anchor="start")
        f.text(32, base - 18, avg, "l", anchor="start")
    f.text(x0, 488, "At 90% the server is idle only 10% of the time, so a backlog takes a long time to clear.", "l", anchor="start")
    f.save("07-queue-50-vs-90.svg")


# 08 ─ Nines ───────────────────────────────────────────────────────────────
def nines():
    f = Fig(1200, 380, "Downtime allowed per year",
            "Each extra nine divides the downtime by 10. Bars use a log scale.")
    rows = [("99%", "3.7 days", "a long weekend", 3.65 * 24 * 60, "7 h a month"),
            ("99.9%", "8.8 hours", "a working day", 8.76 * 60, "44 min a month"),
            ("99.99%", "53 minutes", "a lunch break", 52.6, "4 min a month"),
            ("99.999%", "5 minutes", "a coffee break", 5.26, "26 s a month")]
    x0 = 160
    scale = 520 / math.log10(3.65 * 24 * 60)
    for i, (n, d, rel, minutes, month) in enumerate(rows):
        y = 112 + i * 62
        f.text(x0 - 16, y + 27, n, "mb", anchor="end")
        wbar = math.log10(minutes) * scale
        f.rect(x0, y + 8, wbar, 30, ACC_SOFT, ACC, 1, 3)
        f.text(x0 + wbar + 12, y + 28, d, "h", anchor="start")
        f.text(x0 + wbar + 120, y + 28, rel, "l", anchor="start")
        f.text(1168, y + 28, month, "m", anchor="end")
    f.save("08-nines.svg")


# 09 ─ Fan-out ─────────────────────────────────────────────────────────────
def fanout():
    f = Fig(1200, 470, "Fan-out: one slow call in a hundred",
            "Each call lands on one of 100 squares; the orange one is slower than p99. A request waits for its slowest call.")
    s, g = 18, 4
    gx, gy = 40, 120
    for i in range(100):
        r, c = divmod(i, 10)
        hit = i == 67
        f.rect(gx + c * (s + g), gy + r * (s + g), s, s, ORG if hit else ACC_SOFT, ORG if hit else ACC, 1, 2)
    f.text(gx + 5 * (s + g), gy + 10 * (s + g) + 28, "1 call: 1% slow", "li")
    rows = [(10, "10 calls", "10%"), (70, "70 calls", "50%"), (100, "100 calls", "63%")]
    x0 = 400
    for k, (n, label, p) in enumerate(rows):
        y = 140 + k * 100
        f.text(x0, y - 8, label, "h", anchor="start")
        for i in range(n):
            hit = n >= 70 and i == n // 2
            f.rect(x0 + i * 6.4, y + 4, 5, 26, ORG if hit else ACC_SOFT, ORG if hit else ACC, 0.8, 1)
        c = ORG if n >= 70 else ACC
        f.text(x0 + 110, y - 8, f"{p} of requests slow", "mb", anchor="start", fill=c)
    f.text(x0, 440, "Chance a request is slow = 1 − 0.99ᴺ ≈ 1 − e^(−N/100).", "l", anchor="start")
    f.save("09-fanout.svg")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    per_day_ruler(); size_ladder(); latency_ladder(); light_distance(); move_a_terabyte()
    one_box(); queue_sim(); nines(); fanout()
