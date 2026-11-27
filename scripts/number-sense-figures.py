"""Figures for markdown/system-design/00-estimation/02-number-sense-for-scale.md.

Usage: python3 scripts/number-sense-figures.py
Writes to markdown/system-design/00-estimation/assets/number-sense-for-scale/.
Reuses the Fig helper and palette from back-of-the-envelope-figures.py.
"""
import importlib.util
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("bote", HERE / "back-of-the-envelope-figures.py")
bote = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bote)

OUT = HERE.parent / "markdown/system-design/00-estimation/assets/number-sense-for-scale"
bote.OUT = OUT
Fig = bote.Fig
INK, MUTED, FAINT, RULE = bote.INK, bote.MUTED, bote.FAINT, bote.RULE
PANEL, ACC, ACC_SOFT = bote.PANEL, bote.ACC, bote.ACC_SOFT
ORG, ORG_SOFT = bote.ORG, bote.ORG_SOFT


# 01 ─ Powers of ten in both systems, and as seconds ──────────────────────
def powers_of_ten():
    f = Fig(1280, 470, "Powers of ten in Western and Indian names, and as a count of seconds",
            "Each column is 10 times the one to its left. The highlighted column is the anchor: 1 lakh seconds is about one day.")
    x0, dx = 240, 108
    rows = [
        (132, "power of ten", "mb", ["10³", "10⁴", "10⁵", "10⁶", "10⁷", "10⁸", "10⁹", "10¹⁰", "10¹¹", "10¹²"]),
        (182, "Western name", "li", ["thousand", "10 thousand", "100 thousand", "1 million", "10 million",
                                     "100 million", "1 billion", "10 billion", "100 billion", "1 trillion"]),
        (232, "Indian name", "li", ["thousand", "10 thousand", "1 lakh", "10 lakh", "1 crore",
                                    "10 crore", "100 crore", "1,000 crore", "10,000 crore", "1 lakh crore"]),
        (282, "that many seconds", "li", ["17 min", "2.8 hours", "1.2 days", "12 days", "4 months",
                                          "3.2 years", "32 years", "320 years", "3,200 years", "32,000 years"]),
    ]
    hx = x0 + 2 * dx
    f.rect(hx - dx / 2 + 3, 104, dx - 6, 200, ACC_SOFT, ACC, 1.2, 6)
    for y, label, cls, vals in rows:
        f.text(32, y, label, "h", anchor="start")
        f.line(32, y + 18, 1248, y + 18, RULE, 1)
        for i, v in enumerate(vals):
            fill = ACC if i == 2 else None
            hl = {"mb": "mb", "li": "h"}[cls] if label != "Western name" else "li"
            f.text(x0 + i * dx, y, v, hl if i == 2 else cls, fill=fill)
    f.text(32, 350, "The same number, grouped two ways", "k", anchor="start")
    f.text(32, 382, "Western groups digits in threes:", "l", anchor="start")
    f.text(380, 382, "1,000,000  = 1 million       10,000,000  = 10 million       1,000,000,000  = 1 billion", "mb", anchor="start")
    f.text(32, 414, "Indian groups in twos after the first three:", "l", anchor="start")
    f.text(380, 414, "10,00,000  = 10 lakh         1,00,00,000 = 1 crore          1,00,00,00,000 = 100 crore", "mb", anchor="start")
    f.text(32, 448, "Million to lakh: × 10.   Crore to million: × 10.   Billion to crore: × 100.   Trillion = 1 lakh crore.", "l", anchor="start")
    f.save("01-powers-of-ten.svg")


# 02 ─ Where one component runs out as daily users grow ───────────────────
def tiers():
    f = Fig(1200, 680, "Peak requests per second as daily users grow, against what one component handles",
            "Assumes 50 reads and 2 writes per user per day, peak = 3 × average, and per day ÷ 10⁵ for per second.")
    px0, px1, py0, py1 = 140, 908, 120, 480

    def X(dau):
        return px0 + math.log10(dau / 1e6) * (px1 - px0) / 3

    def Y(v):
        return py1 - (math.log10(v) - 1) * (py1 - py0) / 6

    # axes and grid
    for k in range(1, 8):
        y = Y(10 ** k)
        f.line(px0, y, px1, y, RULE, 1)
        f.text(px0 - 12, y + 5, ["10", "100", "1K", "10K", "100K", "1M", "10M"][k - 1], "m", anchor="end")
    xt = ["10 lakh (1M)", "1 crore (10M)", "10 crore (100M)", "100 crore (1B)"]
    for i, d in enumerate([1e6, 1e7, 1e8, 1e9]):
        x = X(d)
        f.line(x, py0, x, py1, RULE, 1)
        f.text(x, py1 + 26, xt[i], "m", anchor="middle" if 0 < i < 3 else ("start" if i == 0 else "end"))
    f.text((px0 + px1) / 2, py1 + 54, "daily active users", "h")
    f.text(32, py0 - 14, "peak per second", "h", anchor="start")

    # limits of one component
    f.rect(px0, Y(5e3), px1 - px0, Y(1e3) - Y(5e3), ORG_SOFT, ORG_SOFT, 0, 0)
    f.line(px0, Y(1e4), px1, Y(1e4), FAINT, 1.5, "6 4")
    f.line(px0, Y(1e5), px1, Y(1e5), FAINT, 1.5, "6 4")
    f.text(px1 + 14, Y(1e5) + 5, "one Redis: 100K/s", "li", anchor="start")
    f.text(px1 + 14, Y(1e4) + 5, "one SQL database:", "li", anchor="start")
    f.text(px1 + 14, Y(1e4) + 25, "indexed reads 10K/s", "li", anchor="start")
    f.text(px1 + 14, (Y(5e3) + Y(1e3)) / 2 + 12, "one SQL primary:", "li", anchor="start", fill=ORG)
    f.text(px1 + 14, (Y(5e3) + Y(1e3)) / 2 + 32, "durable writes 1K to 5K/s", "li", anchor="start", fill=ORG)

    # series
    daus = [1e6, 1e7, 1e8, 1e9]
    for per_user, color, label, ly in ((50, ACC, "peak reads", -14), (2, INK, "peak writes", 22)):
        pts = [(X(d), Y(d * per_user / 1e5 * 3)) for d in daus]
        f.path("M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts), color, 2.5)
        for (x, y), d in zip(pts, daus):
            f.dot(x, y, 5, color)
            v = d * per_user / 1e5 * 3
            s = f"{v/1e6:g}M" if v >= 1e6 else (f"{v/1e3:g}K" if v >= 1e3 else f"{v:g}")
            f.text(x + 10, y + ly, s, "mb", anchor="start", fill=color, halo=True)
        f.text(X(1.9e6), pts[0][1] + ly + (2 if ly < 0 else 4) - (14 if ly < 0 else -14), label, "h", anchor="start", fill=color, halo=True)

    # crossings
    marks = [(1, 1e4 / (50 / 1e5 * 3), 1e4), (2, 1e3 / (2 / 1e5 * 3), 1e3), (3, 1e5 / (50 / 1e5 * 3), 1e5)]
    for n, d, v in marks:
        x, y = X(d), Y(v)
        f.el.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="13" fill="{ORG}"/>')
        f.text(x, y + 5, str(n), "mb", fill="#ffffff")
    notes = [
        "1   ≈ 70 lakh DAU: reads pass one SQL database. Add a cache and read replicas.",
        "2   ≈ 1.7 to 8 crore DAU: writes pass one SQL primary. Partition the writes across primaries.",
        "3   ≈ 7 crore DAU: reads pass one Redis instance. Spread the cache over a Redis cluster.",
    ]
    for i, s in enumerate(notes):
        f.text(32, 588 + i * 28, s, "li", anchor="start")
    f.save("02-where-design-changes.svg")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    powers_of_ten(); tiers()
