"""Figures for markdown/system-design/10-problems/01-distributed-rate-limiter.md.

Color roles (matching scripts/web-crawler-figures.py):
  grey   = baseline parts or idle state
  blue   = active path, routing, or key mechanism
  orange = trap, denial, bottleneck, race, or locked/lost state
  green  = safe, atomic, allowed, or durable commit

Running example:
  Pixie photo platform · Maya (u42) at agency Acme.
  - POST /photos: 10 burst, refill 1 token / 2 s (30/min), regional Redis.
  - GET /search:  Region (100->90) + Acme (20->10) + Maya (0 -> DENY).
  - POST /exports: 10,000/UTC hr (EU 4,000 + US 4,000 + Pool 2,000), eu:E42.

Usage:
  /opt/homebrew/bin/python3 scripts/rate-limiter-figures.py \
      markdown/system-design/10-problems/assets/distributed-rate-limiter-hld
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
  .band { font-size: 13px; font-weight: 700; letter-spacing: 0.8px; fill: #5b6573; }
  .panel { fill: #f4f6fa; stroke: #d5dbe6; stroke-width: 1.5; }
  .panel-hl { fill: #fef9f3; stroke: #e6bf92; stroke-width: 1.5; }
  .panel-new { fill: #f2f6fe; stroke: #b8cef6; stroke-width: 1.5; }
  .panel-ok { fill: #f2fbf4; stroke: #a8dab6; stroke-width: 1.5; }
  .box { fill: #ffffff; stroke: #c9ced6; stroke-width: 1.5; }
  .box-ink { fill: #ffffff; stroke: #1f2933; stroke-width: 1.5; }
  .box-new { fill: #ffffff; stroke: #3b6fd8; stroke-width: 2.2; }
  .box-hl { fill: #fdf3e7; stroke: #c8741f; stroke-width: 2; }
  .box-ok { fill: #e4f4e8; stroke: #2f8a4a; stroke-width: 2; }
  .cell { fill: #eef0f3; stroke: #c9ced6; stroke-width: 1; }
  .cell-new { fill: #e3ecfb; stroke: #3b6fd8; stroke-width: 1.5; }
  .cell-hl { fill: #fdf3e7; stroke: #c8741f; stroke-width: 1.5; }
  .cell-ok { fill: #e4f4e8; stroke: #2f8a4a; stroke-width: 1.5; }
  .pill { fill: #eef2f8; stroke: #c5d0e0; stroke-width: 1.2; }
  .pill-new { fill: #e3ecfb; stroke: #3b6fd8; stroke-width: 1.2; }
  .pill-hl { fill: #fdf3e7; stroke: #c8741f; stroke-width: 1.2; }
  .pill-ok { fill: #e4f4e8; stroke: #2f8a4a; stroke-width: 1.2; }
  .ln { stroke: #1f2933; stroke-width: 2; fill: none; }
  .ln-grey { stroke: #5b6573; stroke-width: 2; fill: none; }
  .ln-hl { stroke: #c8741f; stroke-width: 2.2; fill: none; }
  .ln-new { stroke: #3b6fd8; stroke-width: 2; fill: none; }
  .ln-ok { stroke: #2f8a4a; stroke-width: 2; fill: none; }
  .ln-dash { stroke: #5b6573; stroke-width: 1.5; fill: none; stroke-dasharray: 6 5; }
  .ln-dash-hl { stroke: #c8741f; stroke-width: 1.8; fill: none; stroke-dasharray: 6 5; }
  .ln-dash-new { stroke: #3b6fd8; stroke-width: 1.8; fill: none; stroke-dasharray: 6 5; }
  .ln-dash-ok { stroke: #2f8a4a; stroke-width: 1.8; fill: none; stroke-dasharray: 6 5; }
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

HEADS = {
    "ln": "h",
    "ln-grey": "hm",
    "ln-dash": "hm",
    "ln-dash-hl": "ho",
    "ln-dash-new": "hb",
    "ln-dash-ok": "hg",
    "ln-hl": "ho",
    "ln-new": "hb",
    "ln-ok": "hg",
}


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

    def mono(self, x, y, s, cls="", size=13, weight=None, anchor="start"):
        self.text(x, y, s, ("mono " + cls).strip(), size, weight, anchor)

    def path(self, d, cls="ln", arrow=True):
        m = f' marker-end="url(#{HEADS[cls]})"' if arrow and cls in HEADS else ""
        self.el.append(f'<path class="{cls}" d="{d}"{m}/>')

    def step(self, cx, cy, n):
        self.el.append(f'<circle class="dot" cx="{cx}" cy="{cy}" r="11.5"/>')
        self.text(cx, cy + 4.5, str(n), "dot-t", 13, anchor="middle")

    def pill(self, x, y, w, h, s, cls="pill", text_cls="muted", size=12):
        self.rect(x, y, w, h, cls, rx=h / 2)
        self.text(x + w / 2, y + h / 2 + 4, s, text_cls, size, 700, "middle")

    def node(self, x, y, w, h, title_s, sub=None, cls="box", sub2=None, title_cls="", sub_cls="muted", sub2_cls="muted"):
        self.rect(x, y, w, h, cls)
        lines = 1 + (sub is not None) + (sub2 is not None)
        top = y + h / 2 - (lines - 1) * 10 + 5
        self.text(x + w / 2, top, title_s, title_cls, 15, 650, "middle")
        if sub is not None:
            self.text(x + w / 2, top + 20, sub, sub_cls, 13, anchor="middle")
        if sub2 is not None:
            self.text(x + w / 2, top + 40, sub2, sub2_cls, 13, anchor="middle")

    def db_cylinder(self, x, y, w, h, title_s, sub, cls="box-ok", title_cls="okt"):
        """Minimal database cylinder icon with centered label."""
        ry = 9
        fill_map = {
            "box": "#ffffff",
            "box-new": "#f2f6fe",
            "box-hl": "#fdf3e7",
            "box-ok": "#e4f4e8",
        }
        stroke_map = {
            "box": "#c9ced6",
            "box-new": "#3b6fd8",
            "box-hl": "#c8741f",
            "box-ok": "#2f8a4a",
        }
        fill = fill_map.get(cls, "#ffffff")
        stroke = stroke_map.get(cls, "#5b6573")
        sw = 2 if cls != "box" else 1.5
        body_d = f"M{x},{y+ry} V{y+h-ry} A{w/2},{ry} 0 0,0 {x+w},{y+h-ry} V{y+ry} Z"
        self.el.append(f'<path d="{body_d}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')
        self.el.append(f'<ellipse cx="{x+w/2}" cy="{y+ry}" rx="{w/2}" ry="{ry}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')
        self.text(x + w / 2, y + h / 2 + 2, title_s, title_cls, 15, 650, "middle")
        if sub:
            self.text(x + w / 2, y + h / 2 + 21, sub, "muted", 12.5, anchor="middle")

    def save(self):
        os.makedirs(ROOT, exist_ok=True)
        body = "\n".join(self.el)
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" '
            f'height="{self.h}" role="img" aria-label="{html.escape(self.label)}" xml:space="preserve">\n'
            f"<style>{STYLE}</style>\n{DEFS}\n"
            f'<rect width="{self.w}" height="{self.h}" fill="#ffffff"/>\n{body}\n</svg>\n'
        )
        out = os.path.join(ROOT, self.name)
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(svg)
        print(out)


def title(f, value, sub=None):
    f.text(24, 34, value, size=22, weight=650)
    if sub:
        f.text(24, 56, sub, "muted", 14.5)


def label(f, x, y, value, cls="muted", size=13.5, weight=None):
    f.text(x, y, value, cls, size, weight, anchor="middle")


def table(f, x, y, columns, values, highlights=(), row2=None, highlights2=()):
    """Draw a clean header + 1 or 2 example rows with optional cell highlights."""
    width = sum(cw for _, cw in columns)
    row_h = 36
    hdr_h = 30
    total_h = hdr_h + row_h * (2 if row2 else 1)
    f.rect(x, y, width, hdr_h, "panel", rx=0)
    f.rect(x, y + hdr_h, width, row_h, "box", rx=0)
    if row2:
        f.rect(x, y + hdr_h + row_h, width, row_h, "box", rx=0)

    left = x
    for idx, ((field, cw), val) in enumerate(zip(columns, values, strict=True)):
        if idx in highlights:
            cls = highlights[idx] if isinstance(highlights, dict) else "cell-new"
            f.rect(left, y + hdr_h, cw, row_h, cls, rx=0)
        if row2 and idx in highlights2:
            cls2 = highlights2[idx] if isinstance(highlights2, dict) else "cell-new"
            f.rect(left, y + hdr_h + row_h, cw, row_h, cls2, rx=0)
        if idx:
            f.path(f"M{left},{y} V{y + total_h}", "ln-dash", arrow=False)
        f.mono(left + 10, y + 20, field, "muted", 13, 600)
        f.mono(left + 10, y + hdr_h + 23, val, size=14)
        if row2:
            f.mono(left + 10, y + hdr_h + row_h + 23, row2[idx], size=14)
        left += cw


# ---------------------------------------------------------------------------
# 01. The Trap vs. The Invariant
# ---------------------------------------------------------------------------
def fig01_split_balance():
    f = Fig("01-problem-split-balance.svg", 1180, 355,
            "Local gateway buckets multiply Maya's burst by 5; one shared balance owner enforces the 10-token cap")
    title(f, "Why local gateway counters break a rate limit",
          "Maya (u42) has a 10-upload burst limit across 5 Pixie gateways")

    # Left panel: Trap
    f.rect(24, 74, 550, 258, "panel-hl")
    f.text(44, 100, "TRAP · LOCAL BUCKET PER GATEWAY", "band hlt")
    f.step(552, 92, 1)

    f.node(44, 152, 114, 62, "Maya (u42)", "Burst uploads", "box")
    gws = ("GW-1", "GW-2", "GW-3", "GW-4", "GW-5")
    for i, gw in enumerate(gws):
        gy = 114 + i * 34
        f.rect(204, gy, 148, 28, "box-hl", rx=5)
        f.mono(215, gy + 19, f"{gw}  [10 tokens]", "hlt", 12.5, 600)
        f.path(f"M158,183 H180 V{gy+14} H204", "ln-hl")
        f.path(f"M352,{gy+14} H370 V183 H388", "ln-hl")

    f.rect(388, 134, 168, 112, "box-hl", rx=8)
    f.text(472, 164, "5 × 10 = 50", "hlt", 20, 700, "middle")
    f.text(472, 190, "uploads admitted", "hlt", 14, 600, "middle")
    f.text(472, 214, "5× over contract", "muted", 13, anchor="middle")
    f.text(44, 312, "Each gateway sees only its own counter.", "muted", 13.5)

    # Right panel: Invariant
    f.rect(604, 74, 552, 258, "panel-ok")
    f.text(624, 100, "INVARIANT · ONE SHARED BALANCE OWNER", "band okt")
    f.step(1134, 92, 2)

    f.node(624, 152, 110, 62, "Maya (u42)", "Burst uploads", "box")
    for i, gw in enumerate(("GW-1", "GW-2", "GW-3", "GW-4", "GW-5")):
        gy = 114 + i * 34
        f.rect(774, gy, 84, 28, "box", rx=5)
        f.mono(816, gy + 19, gw, size=12.5, weight=600, anchor="middle")
        f.path(f"M734,183 H754 V{gy+14} H774", "ln-grey")
        f.path(f"M858,{gy+14} H886 V183 H912", "ln-ok")

    f.db_cylinder(912, 128, 224, 110, "Shared owner", "10 tokens · atomic debit", "box-ok", "okt")
    f.step(924, 136, 3)

    f.rect(912, 254, 224, 42, "box-ok", rx=6)
    f.text(1024, 280, "10 allowed · 40 denied (429)", "okt", 14, 700, "middle")
    f.text(624, 312, "All gateways check and debit the same key.", "muted", 13.5)
    f.save()


# ---------------------------------------------------------------------------
# 02. Sizing and Nested Latency Budget
# ---------------------------------------------------------------------------
def fig02_sizing():
    f = Fig("02-sizing-budget.svg", 1180, 412,
            "1M requests/s times 3 rules gives 3M checks/s, 100 Redis primaries, 3 GB memory, and a 10 ms nested latency budget")
    title(f, "Capacity sizing and nested latency budget",
          "Rounded peak inputs across 3 regions")

    # Top: throughput fan-out
    f.node(350, 74, 480, 70, "1,000,000 req/s × 3 rules/req", "= 3,000,000 Redis checks/s  (1M batched RPCs/s)", "box-new", title_cls="newt")
    f.step(364, 74, 1)

    f.path("M590,144 V174 M200,174 H980", "ln-new", arrow=False)
    cards = (
        (24, "100 Redis primaries", "3M ÷ 30,000 checks/s", "50k peak cap at 60% target", 2),
        (414, "30M keys · 3 GB RAM", "10M active subjects × 3 keys", "× 100 B/key before replicas", 3),
        (804, "Hot key overrides fleet", "1 key = 1 primary (30k/s max)", "Adding shards won't split 1 key", 4),
    )
    for x, head, s1, s2, n in cards:
        cx = x + 176
        f.path(f"M{cx},174 V196", "ln-new" if n < 4 else "ln-hl")
        cls = "box-ok" if n < 4 else "box-hl"
        tcls = "okt" if n < 4 else "hlt"
        f.node(x, 196, 352, 82, head, s1, cls, s2, title_cls=tcls)
        f.step(x + 14, 196, n)

    # Bottom: Nested latency budget bar
    f.rect(24, 302, 1132, 92, "panel")
    f.text(42, 324, "NESTED P99 LATENCY BUDGET (REGIONAL CHECK)", "band")
    f.step(1134, 320, 5)

    # Nested bars: 10 ms outer -> 8 ms middle -> 5 ms inner
    f.rect(42, 336, 1094, 42, "box", rx=6)
    f.text(1122, 362, "Gateway overhead: 2 ms  (Total 10 ms)", "muted", 13.5, 600, "end")

    f.rect(46, 340, 820, 34, "panel-new", rx=5)
    f.text(854, 362, "Limiter routing: 3 ms  (RPC 8 ms)", "newt", 13.5, 600, "end")

    f.rect(50, 344, 530, 26, "cell-ok", rx=4)
    f.text(315, 362, "Redis parallel Lua checks: 5 ms max (slowest shard)", "okt", 13.5, 700, "middle")
    f.save()


# ---------------------------------------------------------------------------
# 03. Source of Truth Part 1: Policy SQL + Redis Primary In-Memory Layout
# ---------------------------------------------------------------------------
def fig03_sot_redis_policy():
    f = Fig("03-source-of-truth-redis-policy.svg", 1180, 520,
            "Policy definitions live in relational SQL; regional rate buckets live as Redis in-memory hashes with TTL")
    title(f, "Source of truth (1/2): policy store and regional buckets",
          "Two storage engines split infrequent durable configuration from high-rate bucket state")

    # Section 1: Relational SQL Policy Store
    f.rect(24, 72, 1132, 188, "panel")
    f.step(46, 98, 1)
    f.text(68, 103, "Policy Store · Control Plane", size=17, weight=650)
    f.pill(310, 84, 212, 26, "RELATIONAL SQL · DURABLE", "pill-new", "newt", 11.5)
    f.text(1136, 102, "Infrequent conditional writes · async snapshots", "muted", 13.5, anchor="end")

    f.mono(42, 134, "table: rate_rules   (versioned by policy_snapshots.revision = 42)", "muted", 13.5, 600)
    table(
        f, 42, 144,
        (("PK · rule_id", 150), ("route", 170), ("subject", 130), ("algorithm", 160), ("params", 220), ("outage_policy", 160), ("mode", 106)),
        ("r_upload", "POST /photos", "user_id", "token_bucket", "cap=10, 0.5/s", "fail_closed", "enforce"),
        highlights={0: "cell-new", 4: "cell-new"},
        row2=("r_search_ac", "GET /search", "tenant_id", "token_bucket", "cap=20, 10/s", "local_emerg", "enforce"),
        highlights2={5: "cell-hl"},
    )

    # Section 2: Redis Primary In-Memory Hash
    f.rect(24, 282, 1132, 218, "panel-ok")
    f.step(46, 308, 2)
    f.text(68, 313, "Regional Bucket Store · EU Data Plane", size=17, weight=650)
    f.pill(390, 294, 252, 26, "REDIS PRIMARY · IN-MEMORY HASH", "pill-ok", "okt", 11.5)
    f.text(1136, 312, "Single-threaded Lua RMW · async replica · disposable", "muted", 13.5, anchor="end")

    # Key anatomy bar
    f.mono(42, 344, "KEY ANATOMY (hash-slot routed by Redis Cluster):", "muted", 13, 600)
    parts = (
        (42, 110, "rl:v1:", "format ver", "cell"),
        (156, 95, "eu:", "region", "cell-new"),
        (255, 165, "r_upload:", "rule_id", "cell-new"),
        (424, 250, "hmac(u42)", "keyed subject digest", "cell-ok"),
    )
    for px, pw, tok, cap, ccls in parts:
        f.rect(px, 354, pw, 32, ccls, rx=4)
        f.mono(px + pw / 2, 375, tok, size=14, weight=700, anchor="middle")
        f.text(px + pw / 2, 403, cap, "muted", 12, anchor="middle")

    # Arrow from Key to Hash Value + TTL
    f.path("M674,370 H728", "ln-ok")
    f.step(701, 353, 3)

    # Hash value table on the right
    f.mono(728, 344, "HASH FIELDS + KEY METADATA (in RAM):", "muted", 13, 600)
    table(
        f, 728, 354,
        (("tokens", 120), ("last_refill_ms", 170), ("EXPIRE (TTL)", 120)),
        ("0.0", "12:00:00.000", "60 s"),
        highlights={0: "cell-ok", 2: "cell-hl"},
    )
    f.text(42, 476, "Missing key = full bucket (10 tokens).   Full refill = 20 s  ->  60 s TTL never resets an active deficit.", "muted", 13.5)
    f.text(42, 452, "Co-location variant:  rl:v1:eu:{u42}:r_upload  and  rl:v1:eu:{u42}:r_search  hash to the same Redis slot.", "newt", 13.5)
    f.save()


# ---------------------------------------------------------------------------
# 04. Source of Truth Part 2: Global Export Quota (Quorum SQL)
# ---------------------------------------------------------------------------
def fig04_sot_export_ledger():
    f = Fig("04-source-of-truth-export-ledger.svg", 1180, 566,
            "Strict global exports use quorum-backed relational SQL for both the global allocator ledger and each regional spender")
    title(f, "Source of truth (2/2): strict global export ledger",
          "Quorum-backed relational SQL keeps Acme's 10,000/UTC-hour cap exact across crashes and retries")

    # Panel 1: Global Allocator
    f.rect(24, 72, 1132, 212, "panel-new")
    f.step(46, 98, 1)
    f.text(68, 103, "Global Allocator Ledger", size=17, weight=650)
    f.pill(278, 84, 240, 26, "QUORUM SQL · RAFT / SYNC", "pill-new", "newt", 11.5)
    f.text(1136, 102, "Commits grants before sending · called only on refill", "muted", 13.5, anchor="end")

    f.mono(42, 132, "partner_hour_budget", "muted", 13.5, 600)
    table(
        f, 42, 142,
        (("PK · partner_id", 155), ("PK · hour_utc", 145), ("cap", 95), ("allocated", 115), ("unallocated", 125)),
        ("acme", "2026-12-04T12", "10,000", "8,000", "2,000"),
        highlights={2: "cell-new", 4: "cell-ok"},
    )

    f.mono(684, 132, "quota_grants", "muted", 13.5, 600)
    table(
        f, 684, 142,
        (("PK · grant_id", 132), ("region", 72), ("size", 80), ("final_spent", 104), ("status", 66)),
        ("G-eu-1", "eu", "4,000", "NULL", "OPEN"),
        highlights={0: "cell-new", 4: "cell-ok"},
        row2=("G-us-1", "us", "4,000", "NULL", "OPEN"),
        highlights2={0: "cell-new", 4: "cell-ok"},
    )
    f.text(42, 266, "Invariant:  SUM(OPEN grants.size) + SUM(CLOSED grants.final_spent)  <=  10,000", "newt", 14, 650)

    # Dashed grant link arrow down
    f.path("M752,248 V308", "ln-dash-new")
    f.text(766, 297, "idempotent grant delivery (G-eu-1 = 4,000)", "newt", 13)

    # Panel 2: Regional Spender (EU)
    f.rect(24, 308, 1132, 240, "panel-ok")
    f.step(46, 334, 2)
    f.text(68, 339, "Regional Spender Store (EU)", size=17, weight=650)
    f.pill(318, 320, 240, 26, "QUORUM SQL · RAFT / SYNC", "pill-ok", "okt", 11.5)
    f.text(1136, 338, "1 local ACID tx spends 1 right + saves approval & job", "muted", 13.5, anchor="end")

    f.mono(42, 368, "local_grants", "muted", 13.5, 600)
    table(
        f, 42, 378,
        (("PK · grant_id", 125), ("hour_utc", 135), ("remaining", 115), ("spent", 95), ("status", 90)),
        ("G-eu-1", "12:00 UTC", "3,999", "1", "OPEN"),
        highlights={2: "cell-ok", 4: "cell-ok"},
    )

    f.mono(42, 464, "export_approvals   (UNIQUE (partner_id, idempotency_key) · kept >= 24 h)", "muted", 13.5, 600)
    table(
        f, 42, 474,
        (("PK · partner_id", 140), ("PK · idemp_key", 145), ("req_hash", 115), ("grant_id", 105), ("hour_utc", 120), ("job_id", 110), ("created_at", 135)),
        ("acme", "eu:E42", "sha:9f2a", "G-eu-1", "12:00", "J-901", "12:59:10"),
        highlights={1: "cell-new", 5: "cell-ok"},
    )

    # Atomic tx brace box on right
    f.rect(936, 378, 200, 162, "box-ok", rx=8)
    f.step(952, 394, 3)
    f.text(1036, 412, "One ACID tx", "okt", 15, 700, "middle")
    f.mono(950, 442, "1. Check eu:E42", size=12.5)
    f.mono(950, 464, "2. remaining -= 1", "okt", 12.5, 600)
    f.mono(950, 486, "3. INSERT J-901", "okt", 12.5, 600)
    f.mono(950, 514, "WHERE remaining>0", "muted", 11.5)
    f.mono(950, 530, "  AND status=OPEN", "muted", 11.5)
    f.save()


# ---------------------------------------------------------------------------
# 05. Baseline Regional Architecture (Control Plane + Data Plane)
# ---------------------------------------------------------------------------
def fig05_architecture():
    f = Fig("05-architecture-request-path.svg", 1180, 500,
            "Control plane publishes policy snapshots; data plane checks Redis via the regional limiter before forwarding")
    title(f, "Baseline regional architecture (EU)",
          "Policy snapshots flow asynchronously; request path stays inside one region")

    # Control Plane band
    f.rect(24, 72, 1132, 92, "panel")
    f.text(42, 95, "CONTROL PLANE", "band")
    f.step(1134, 92, 1)

    f.node(42, 108, 236, 42, "Policy API", "PublishPolicy(rev=42)", "box")
    f.node(424, 108, 286, 42, "SQL Policy Store", "Validated rule snapshots", "box-new")
    f.node(846, 108, 290, 42, "Snapshot Distributor", "Async push / poll to fleet", "box")
    f.path("M278,129 H424", "ln-new")
    label(f, 351, 120, "CAS rev 41->42", "newt")
    f.path("M710,129 H846", "ln-grey")

    # Data Plane band (drawn before dashed arrows so arrows stay visible on top)
    f.rect(24, 200, 1132, 280, "panel-new")
    f.text(42, 224, "DATA PLANE · EU", "band newt")

    # Dashed snapshot lines down to Gateway and Limiter via clean gutter (x=214)
    f.path("M990,150 V184 H316 V240", "ln-dash")
    f.path("M316,184 H214 V387 H244", "ln-dash")
    label(f, 650, 176, "policy snapshot rev=42 (cached locally on gateways & limiters)")

    # Row 1: Client -> Gateway -> App
    f.node(42, 240, 140, 68, "Client", "POST /photos", "box")
    f.node(244, 240, 226, 68, "API Gateway", "Auth · match · prefilter", "box-new")
    f.node(604, 240, 210, 68, "Photo / Search", "Application backend", "box-ok")
    f.node(922, 240, 214, 68, "Client Error", "429 Deny · 503 Outage", "box-hl", title_cls="hlt")

    f.step(258, 240, 2)
    f.path("M182,274 H244", "ln-new")
    f.path("M470,274 H604", "ln-ok")
    label(f, 537, 263, "ALLOW", "okt", 13, 700)

    # Error path from Gateway right-top to Client Error
    f.path("M392,240 V222 H1029 V240", "ln-hl")
    label(f, 710, 214, "DENY (429 Retry-After)  or  UNAVAILABLE (503 / fallback)", "hlt", 13)

    # Row 2: Gateway -> Regional Limiter -> Redis Primary
    f.node(244, 352, 226, 70, "Regional Limiter", "Batch RPC · route by key", "box-new")
    f.db_cylinder(604, 344, 210, 78, "Redis Primary", "Lua refill + debit (RAM)", "box-ok", "okt")
    f.node(922, 352, 214, 70, "Async Telemetry", "Sampled decisions · metrics", "box")

    f.step(258, 352, 3)
    f.step(618, 352, 4)

    f.path("M357,308 V352", "ln-new")
    f.text(368, 336, "CheckAndConsume (8 ms)", "newt", 13)
    f.path("M470,387 H604", "ln-ok")
    label(f, 537, 376, "Lua (5 ms)", "okt", 13)
    f.path("M357,422 V456 H1029 V422", "ln-dash")
    label(f, 700, 448, "async decision events & metrics (off request path)")
    f.save()


# ---------------------------------------------------------------------------
# 06. Token Bucket Timeline + Last-Token Race
# ---------------------------------------------------------------------------
def fig06_token_bucket_race():
    f = Fig("06-token-bucket-and-race.svg", 1180, 466,
            "Maya's 10-token bucket refills 1 token every 2 seconds; at 12:00:02 an atomic Lua script stops a double spend")
    title(f, "Lazy token bucket refill and the last-token race",
          "Maya (u42): capacity 10, refill 0.5 tokens/s (1 token every 2 s)")

    # Top: Timeline
    f.rect(24, 72, 1132, 148, "panel")
    f.text(42, 95, "BUCKET STATE OVER TIME  (NO BACKGROUND TIMER · COMPUTED ON ARRIVAL)", "band")
    f.path("M42,158 H1136", "ln-grey", arrow=False)

    ticks = (
        (60,  "12:00:00", "10 uploads arrive", "10 -> 0 saved", "box-ok", "okt", 1),
        (420, "12:00:01 (+1 s)", "1 upload · bal = 0.5", "DENY · Retry-After: 1", "box-hl", "hlt", 2),
        (788, "12:00:02 (+2 s)", "2 uploads (A & B) · bal = 1.0", "Last-token race!", "box-new", "newt", 3),
    )
    for tx, tlbl, sub1, sub2, bcls, tcls, n in ticks:
        f.node(tx, 108, 310, 86, tlbl, sub1, bcls, sub2, title_cls=tcls, sub2_cls=tcls)
        f.step(tx + 14, 108, n)

    # Bottom: Race comparison
    # Left: Separate GET/SET (broken)
    f.rect(24, 240, 550, 204, "panel-hl")
    f.text(44, 266, "SEPARATE GET + SET  (BROKEN)", "band hlt")
    f.step(552, 260, 4)

    f.mono(44, 298, "t1  Req A: GET  -> reads tokens = 1.0  (enough!)", size=13.5)
    f.mono(44, 324, "t2  Req B: GET  -> reads tokens = 1.0  (enough!)", "hlt", 13.5, 600)
    f.mono(44, 350, "t3  Req A: SET  -> writes tokens = 0.0 -> ALLOW", size=13.5)
    f.mono(44, 376, "t4  Req B: SET  -> writes tokens = 0.0 -> ALLOW", "hlt", 13.5, 600)
    f.rect(44, 394, 510, 34, "box-hl", rx=5)
    f.text(299, 416, "Both A and B pass · 1 token spent twice", "hlt", 14.5, 700, "middle")

    # Right: Single Redis Lua script (atomic)
    f.rect(604, 240, 552, 204, "panel-ok")
    f.text(624, 266, "ONE REDIS LUA SCRIPT ON PRIMARY  (ATOMIC)", "band okt")
    f.step(1134, 260, 5)

    f.rect(624, 280, 512, 50, "box-ok", rx=5)
    f.mono(636, 300, "Script A: refill(1.0) -> >= 1 -> save(0.0) -> ALLOW", "okt", 13.5, 600)
    f.mono(636, 320, "  (Redis runs the whole script before next command)", "muted", 12)

    f.rect(624, 338, 512, 46, "box", rx=5)
    f.mono(636, 358, "Script B: refill(0.0) -> < 1  -> no write  -> DENY", "hlt", 13.5, 600)
    f.mono(636, 376, "  returns Retry-After: 2 s  (leaves TTL & state intact)", "muted", 12)

    f.rect(624, 394, 512, 34, "box-ok", rx=5)
    f.text(880, 416, "A allowed · B denied · balance stays exact", "okt", 14.5, 700, "middle")
    f.save()


# ---------------------------------------------------------------------------
# 07. Algorithms Under the Same Burst (Visual Comparison)
# ---------------------------------------------------------------------------
def fig07_algorithms():
    f = Fig("07-algorithm-bursts.svg", 1180, 456,
            "Visual comparison of token bucket, fixed window double burst, sliding window counter error, and leaky bucket queue")
    title(f, "How four algorithms handle a 10-per-minute limit",
          "Pick the algorithm that matches the product promise under a burst")

    # 1. Token Bucket
    f.rect(24, 72, 554, 174, "panel-ok")
    f.step(44, 94, 1)
    f.text(66, 99, "Token bucket (cap 10, refill 10/min)", size=16, weight=650)
    f.text(66, 120, "Allows immediate burst after idle, then steady refill", "muted", 13)
    # timeline bar
    f.path("M48,176 H550", "ln-grey", arrow=False)
    f.rect(52, 140, 120, 32, "cell-ok", rx=4)
    f.mono(112, 161, "10 burst", "okt", 13, 700, "middle")
    for i in range(5):
        f.rect(192 + i * 70, 146, 52, 26, "cell-new", rx=4)
        f.mono(218 + i * 70, 163, "+2", "newt", 12.5, 600, "middle")
    f.mono(52, 196, "0 s", "muted", 12)
    f.mono(544, 196, "60 s", "muted", 12, anchor="end")
    f.text(48, 226, "State: 2 numbers (tokens, ts) · O(1) memory", "okt", 13, 600)

    # 2. Fixed Window Counter (Edge Double Burst)
    f.rect(602, 72, 554, 174, "panel-hl")
    f.step(622, 94, 2)
    f.text(644, 99, "Fixed window counter (10 per UTC min)", size=16, weight=650)
    f.text(644, 120, "Boundary spike admits 20 requests in 2 seconds", "hlt", 13)
    f.path("M626,176 H1128", "ln-grey", arrow=False)
    f.path("M877,134 V196", "ln-dash-hl", arrow=False)
    f.rect(752, 140, 120, 32, "cell-hl", rx=4)
    f.mono(812, 161, "10 at :59", "hlt", 13, 700, "middle")
    f.rect(882, 140, 120, 32, "cell-hl", rx=4)
    f.mono(942, 161, "10 at :00", "hlt", 13, 700, "middle")
    f.mono(626, 196, "12:00:00", "muted", 12)
    f.mono(877, 210, "12:01:00 boundary", "hlt", 12, 700, "middle")
    f.mono(1128, 196, "12:02:00", "muted", 12, anchor="end")
    f.text(626, 232, "State: 1 counter/window · O(1) memory · edge overshoot", "muted", 13)

    # 3. Sliding Window Counter vs Log
    f.rect(24, 266, 554, 170, "panel-new")
    f.step(44, 288, 3)
    f.text(66, 293, "Sliding window: exact log vs weighted counter", size=16, weight=650)
    f.text(66, 314, "Weighted check at 12:01:30 (50% overlap): 10×0.5 + 4 = 9 < 10", "newt", 13)
    f.rect(48, 330, 240, 36, "box", rx=4)
    f.mono(168, 353, "prev min: 10 (all at :55)", "hlt", 12.5, anchor="middle")
    f.rect(294, 330, 256, 36, "box", rx=4)
    f.mono(422, 353, "curr min: 4 -> allows 5th!", "newt", 12.5, anchor="middle")
    f.rect(170, 372, 244, 22, "cell-new", rx=3)
    f.mono(292, 387, "trailing 60 s true count = 15", "hlt", 12, 700, "middle")
    f.text(48, 418, "Log = exact (stores every ts) · Counter = O(1) approx", "muted", 13)

    # 4. Leaky Bucket & Concurrency Slots
    f.rect(602, 266, 554, 170, "panel")
    f.step(622, 288, 4)
    f.text(644, 293, "Leaky bucket (queue) & concurrency slots", size=16, weight=650)
    f.text(644, 314, "Shapes output rate or bounds active backend work", "muted", 13)
    f.node(626, 334, 194, 54, "Bounded queue", "40 queued @ 10/s = 4 s", "box")
    f.path("M820,361 H878", "ln-ok")
    f.node(878, 334, 254, 54, "Concurrency cap (20 slots)", "Hold until backend finishes", "box-ok", title_cls="okt")
    f.text(626, 418, "Refuse early if queue wait exceeds client deadline", "muted", 13)
    f.save()


# ---------------------------------------------------------------------------
# 08. Multi-Budget Search Composition & Partial Charge
# ---------------------------------------------------------------------------
def fig08_multi_budget():
    f = Fig("08-multi-budget-fanout.svg", 1180, 378,
            "One batched RPC fans out to three Redis primaries in parallel; personal denial returns 429 after region and tenant debited")
    title(f, "Multi-budget search: parallel fan-out and partial charge",
          "Maya (u42) at Acme sends GET /search estimated at 10 work points")

    f.node(24, 148, 184, 78, "API Gateway", "1 batched RPC", "box-new", "3 rules attached")
    f.step(38, 148, 1)

    f.node(272, 148, 198, 78, "Regional Limiter", "Parallel fan-out", "box-new", "Wait = slowest shard")
    f.step(286, 148, 2)
    f.path("M208,187 H272", "ln-new")

    # 3 Redis primaries stacked
    shards = (
        (82,  "Shard 1 · Regional (eu)",   "100 - 10 = 90 pts", "ALLOW (spent)", "box-ok", "ln-ok", "okt"),
        (166, "Shard 7 · Tenant (acme)",   "20 - 10 = 10 pts",  "ALLOW (spent)", "box-ok", "ln-ok", "okt"),
        (250, "Shard 42 · User (u42)",     "0 < 1 token",       "DENY",          "box-hl", "ln-hl", "hlt"),
    )
    for sy, stitle, smath, sres, bcls, lcls, tcls in shards:
        f.path(f"M470,187 H520 V{sy+32} H562", lcls)
        f.rect(562, sy, 344, 64, bcls, rx=8)
        f.text(578, sy + 26, stitle, size=15, weight=650)
        f.mono(578, sy + 48, smath, "muted", 13.5)
        f.text(892, sy + 38, sres, tcls, 14, 700, "end")

    f.step(576, 82, 3)

    # Aggregated outcome on right
    f.path("M906,114 H942 V187 H974", "ln-grey")
    f.path("M906,198 H942", "ln-grey", arrow=False)
    f.path("M906,282 H942 V187", "ln-hl", arrow=False)

    f.rect(974, 118, 182, 138, "box-hl", rx=8)
    f.step(988, 118, 4)
    f.text(1065, 152, "Client gets 429", "hlt", 17, 700, "middle")
    f.text(1065, 180, "Region & Acme", "muted", 13.5, anchor="middle")
    f.text(1065, 200, "already debited", "muted", 13.5, anchor="middle")
    f.text(1065, 224, "10 pts each", "hlt", 13.5, 600, "middle")

    # Bottom takeaway bar
    f.rect(24, 330, 1132, 34, "panel", rx=6)
    f.text(42, 352, "Want all-or-nothing debit? Co-locate same-owner keys with a Redis {hash_tag} on one shard, or run a two-phase admission.", "muted", 13.5)
    f.save()


# ---------------------------------------------------------------------------
# 09. Hot Key Bottleneck & Mitigations
# ---------------------------------------------------------------------------
def fig09_hot_key():
    f = Fig("09-hot-key-mitigations.svg", 1180, 444,
            "Acme's 60,000 checks/s saturate one 30,000/s primary; compare prefiltering, static shares, and on-demand batches")
    title(f, "Hot key bottleneck: Acme sends 60,000 checks/s to one shard",
          "Adding Redis shards leaves Acme's single tenant key on Shard 7")

    # Top: The bottleneck
    f.rect(24, 72, 1132, 110, "panel-hl")
    f.step(44, 94, 1)
    f.text(66, 99, "THE BOTTLENECK · 2× OVER PRIMARY CAPACITY", "band hlt")

    f.node(42, 112, 238, 54, "Acme search traffic", "60,000 checks/s on 1 key", "box-hl", title_cls="hlt")
    f.path("M280,139 H386", "ln-hl")
    label(f, 333, 129, "1 hash slot", "hlt")
    f.db_cylinder(386, 102, 250, 72, "Shard 7 (saturated)", "60k/s > 30k/s target", "box-hl", "hlt")
    f.node(704, 112, 200, 54, "Shard 8 (idle)", "Normal users · 10k/s", "box")
    f.node(930, 112, 206, 54, "Shard 9 (idle)", "Normal users · 10k/s", "box")
    f.text(920, 96, "Adding shards cannot split one key", "muted", 13, anchor="middle")

    # Bottom: 3 Levers
    levers = (
        (24,  2, "Gateway prefilter", "Drop 50% obvious excess locally", "60,000/s -> 30,000/s on Shard 7",
         "Trade-off: may deny while global cap has room", "box-new", "newt"),
        (414, 3, "Static sharded shares", "10 shards × 100 rights = 1,000 cap", "Each shard decides locally",
         "Trade-off: 1 hot shard starves while others sit idle", "box", "muted"),
        (804, 4, "On-demand right batches", "Local owners lease 1,000 rights/batch", "60,000 ÷ 1,000 = 60 allocator calls/s",
         "Trade-off: small stranded rights if a node dies", "box-ok", "okt"),
    )
    for x, n, head, line1, math_s, trade, bcls, tcls in levers:
        f.rect(x, 208, 352, 214, "panel" if n == 3 else ("panel-new" if n == 2 else "panel-ok"))
        f.step(x + 20, 228, n)
        f.text(x + 42, 234, head, size=16, weight=650)
        f.rect(x + 18, 254, 316, 44, "box", rx=6)
        f.text(x + 176, 281, line1, size=13.5, anchor="middle")
        f.rect(x + 18, 310, 316, 44, bcls, rx=6)
        f.mono(x + 176, 337, math_s, tcls, 13, 700, "middle")
        f.text(x + 18, 382, trade[:44], "muted", 12.5)
        if len(trade) > 44:
            # cleanly split on space near 44
            idx = trade.rfind(" ", 0, 46)
            f.el.pop()
            f.text(x + 18, 380, trade[:idx], "muted", 12.5)
            f.text(x + 18, 398, trade[idx+1:], "muted", 12.5)
    f.save()


# ---------------------------------------------------------------------------
# 10. Global Export Quota Grants & Partition Reclaim
# ---------------------------------------------------------------------------
def fig10_global_grants():
    f = Fig("10-global-quota-grants.svg", 1180, 488,
            "Acme's 10,000 hourly export cap splits into 4,000 EU, 4,000 US, and 2,000 pool; EU's 1,000 unused rights unlock only after durable close")
    title(f, "Global export quota: reserve before spend, close before reclaim",
          "Acme · 12:00 UTC hour · strict global cap = 10,000 exports")

    # Top: Global Allocator
    f.rect(240, 72, 700, 80, "panel-new")
    f.step(260, 92, 1)
    f.text(590, 102, "Global Allocator (Quorum SQL) · Cap = 10,000", "newt", 17, 700, "middle")
    f.mono(590, 130, "EU grant: 4,000   +   US grant: 4,000   +   Free pool: 2,000", size=14.5, weight=600, anchor="middle")

    # Arrows down to EU and US
    f.path("M420,152 V198 H300 V222", "ln-dash-new")
    f.text(286, 186, "G-eu-1 = 4,000", "newt", 13.5, 600, "end")

    f.path("M760,152 V198 H880 V222", "ln-dash-ok")
    f.text(894, 186, "G-us-1 = 4,000 (+2,000 free pool)", "okt", 13.5, 600)

    # Left: EU disconnected
    f.rect(24, 222, 540, 152, "panel-hl")
    f.step(44, 242, 2)
    f.text(66, 248, "EU Spender · DISCONNECTED", "hlt", 16, 700)
    f.text(66, 272, "Last reported 3,000 spent before partition", "muted", 13.5)

    # Visual bar of 4,000 = 3,000 spent + 1,000 uncertain
    f.rect(44, 288, 360, 38, "cell", rx=4)
    f.mono(224, 312, "3,000 spent", size=14, weight=600, anchor="middle")
    f.rect(408, 288, 136, 38, "cell-hl", rx=4)
    f.mono(476, 312, "1,000 LOCKED", "hlt", 13, 700, "middle")
    f.text(44, 354, "May still be spending locally -> allocator cannot reuse yet", "hlt", 13)

    # Right: US healthy
    f.rect(616, 222, 540, 152, "panel-ok")
    f.step(636, 242, 3)
    f.text(658, 248, "US Spender · HEALTHY", "okt", 16, 700)
    f.text(658, 272, "Keeps approving locally; requests top-up from pool", "muted", 13.5)

    f.rect(636, 288, 330, 38, "cell-ok", rx=4)
    f.mono(801, 312, "4,000 local grant", "okt", 14, 600, "middle")
    f.rect(970, 288, 166, 38, "cell-new", rx=4)
    f.mono(1053, 312, "+2,000 pool", "newt", 13.5, 700, "middle")
    f.text(636, 354, "Safe now: 4,000 (EU) + 4,000 (US) + 2,000 (pool) = 10,000", "okt", 13)

    # Bottom: Durable Close & Reclaim bar
    f.rect(24, 396, 1132, 74, "panel-ok")
    f.step(46, 433, 4)
    f.text(72, 424, "Safe Reclaim Rule (once EU reconnects):", "okt", 15, 700)
    f.mono(72, 450, "1. EU sets G-eu-1.status = CLOSED (final_spent = 3,000)   2. Allocator records close -> +1,000 unlocked", size=14)
    f.save()


# ---------------------------------------------------------------------------
# 11. Idempotent Export Commit & Cross-Hour Retry
# ---------------------------------------------------------------------------
def fig11_export_retry():
    f = Fig("11-export-idempotent-retry.svg", 1180, 464,
            "An approved export at 12:59 whose reply is lost returns the same job ID on retry at 13:05 without spending a 13:00 right")
    title(f, "Idempotent export approval across a UTC hour boundary",
          "Idempotency-Key: eu:E42 pins ownership to EU even if the retry enters US")

    cols = ((140, "Partner (Acme)"), (430, "US / EU Gateway"), (750, "EU Spender (SQL)"), (1040, "Export Worker"))
    for x, name in cols:
        f.node(x - 102, 72, 204, 40, name)
        f.path(f"M{x},112 V432", "ln-dash", arrow=False)

    # Step 1: 12:59 commit
    f.path("M140,144 H430", "ln-new")
    label(f, 285, 134, "12:59 · POST /exports (eu:E42)", "newt")
    f.path("M430,144 H750", "ln-new")
    label(f, 590, 134, "route by prefix eu:", "newt")
    f.step(112, 144, 1)

    f.rect(614, 162, 272, 48, "box-ok", rx=6)
    f.text(750, 182, "ACID tx: spend 12:00 G-eu-1", "okt", 13.5, 700, "middle")
    f.mono(750, 200, "save (acme, eu:E42) -> J-901", "okt", 12, anchor="middle")
    f.step(598, 186, 2)

    # Lost response + async worker
    f.path("M750,240 H1040", "ln-grey")
    label(f, 895, 230, "enqueue job J-901")
    f.path("M750,254 H260", "ln-dash-hl")
    f.text(440, 272, "202 {job: J-901}  ×  response lost in network!", "hlt", 13.5, 600, "middle")

    # Hour boundary line
    f.path("M36,298 H1144", "ln-dash-hl", arrow=False)
    f.rect(470, 286, 240, 24, "box-hl", rx=4)
    f.mono(590, 302, "13:00 UTC HOUR ROLLOVER", "hlt", 12.5, 700, "middle")

    # Step 3: 13:05 retry (even through US!)
    f.path("M140,338 H430", "ln-new")
    label(f, 285, 328, "13:05 · Retry eu:E42 (via US)", "newt")
    f.path("M430,338 H750", "ln-new")
    label(f, 590, 328, "prefix eu: -> EU owner", "newt")
    f.step(112, 338, 3)

    f.rect(614, 352, 272, 34, "box-new", rx=6)
    f.mono(750, 374, "HIT UNIQUE(acme, eu:E42) FIRST", "newt", 12.5, 700, "middle")

    f.path("M750,412 H140", "ln-ok")
    f.rect(250, 396, 390, 28, "box-ok", rx=4)
    label(f, 445, 415, "202 {job: J-901} · zero 13:00 rights spent", "okt", 13.5, 700)
    f.step(112, 412, 4)
    f.save()


# ---------------------------------------------------------------------------
# 12. Redis Async Failover & Lost Debit
# ---------------------------------------------------------------------------
def fig12_redis_failover():
    f = Fig("12-redis-failover-debit-loss.svg", 1180, 378,
            "Redis primary acknowledges A and crashes before async replication; promoted replica still holds 1 token and admits B")
    title(f, "Why async Redis failover can restore a spent token",
          "Acceptable bounded overshoot for uploads; unacceptable for paid global exports")

    cols = ((160, "Gateway"), (520, "Redis Primary"), (920, "Redis Replica"))
    for x, name in cols:
        f.node(x - 110, 72, 220, 40, name)
        f.path(f"M{x},112 V314", "ln-dash", arrow=False)

    # Step 1: A spends 1 -> 0
    f.path("M160,144 H520", "ln-new")
    label(f, 340, 134, "Req A: spend 1 token", "newt")
    f.step(134, 144, 1)

    f.rect(412, 154, 216, 32, "box-ok", rx=5)
    f.mono(520, 175, "tokens: 1 -> 0 (RAM)", "okt", 13, 600, "middle")
    f.path("M520,198 H160", "ln-ok")
    label(f, 340, 189, "ALLOW A", "okt", 13.5, 700)

    # Step 2: Async replication dropped on crash
    f.path("M520,218 H760", "ln-dash-hl")
    f.text(770, 223, "× primary crashes before sync", "hlt", 13.5, 700)
    f.step(648, 198, 2)

    # Step 3: Replica promoted with stale 1 token -> B passes!
    f.rect(790, 236, 260, 36, "box-hl", rx=5)
    f.mono(920, 259, "PROMOTED · still holds 1", "hlt", 13, 700, "middle")
    f.step(774, 254, 3)

    f.path("M160,294 H920", "ln-hl")
    f.rect(388, 278, 300, 26, "box-hl", rx=4)
    label(f, 538, 296, "Req B: sees restored 1 -> ALLOW B!", "hlt", 13.5, 700)

    # Bottom contrast bar
    f.rect(24, 328, 1132, 36, "panel", rx=6)
    f.text(42, 351, "Uploads (Redis): tolerates up to 1 bucket capacity on failover.   Exports (Quorum SQL): acks only after quorum commit -> zero lost debits.", "muted", 13.5)
    f.save()


# ---------------------------------------------------------------------------
# 13. Migration Playbook (S1)
# ---------------------------------------------------------------------------
def fig13_migration():
    f = Fig("13-migration-stages.svg", 1180, 236,
            "Four rollout stages: local locked map, shadow mode, cohort cutover with warm state, and global grants")
    title(f, "Rollout playbook: local map to global quotas without downtime",
          "Verify behavior under real traffic before cutting over enforcement")

    stages = (
        (24,  1, "Local locked map", "Single process or node", "Trigger: 2nd gateway added", "box"),
        (316, 2, "Shadow mode", "Run Redis on separate state", "Compare denials & latency", "box-new"),
        (608, 3, "Cohort cutover", "Warm balance -> 1 owner", "Stage policy before flip", "box-ok"),
        (900, 4, "Global grants", "Add quorum SQL allocator", "Trigger: strict global cap", "box-ok"),
    )
    for x, n, head, sub1, sub2, cls in stages:
        f.node(x, 78, 256, 114, head, sub1, cls, sub2)
        f.step(x + 14, 78, n)
        if n < 4:
            f.path(f"M{x+256},135 H{x+292}", "ln-grey")
    f.text(24, 218, "Never switch a subject mid-window to an empty bucket or roll back to a stale snapshot; both restore spent tokens.", "hlt", 13.5)
    f.save()


if __name__ == "__main__":
    for fn in (
        fig01_split_balance,
        fig02_sizing,
        fig03_sot_redis_policy,
        fig04_sot_export_ledger,
        fig05_architecture,
        fig06_token_bucket_race,
        fig07_algorithms,
        fig08_multi_budget,
        fig09_hot_key,
        fig10_global_grants,
        fig11_export_retry,
        fig12_redis_failover,
        fig13_migration,
    ):
        fn()
