#!/usr/bin/env python3
"""Layout for the Binary Tree canvas projection.

An auto-layout walks each section's blocks in note order: prose and small code fill the left
column, larger code the right column, and each figure gets a full-width row below them. When an
estimated column height runs out, a new sheet starts with the section heading repeated. The
overlap checker in the browser confirms the real heights.
"""
import importlib.util, json, re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).parent
NOTE = "markdown/dsa/binary-tree-recreated.md"
OUT = "cheatsheets/head-first/binary-tree-recreated-canvas.html"
spec_b = importlib.util.spec_from_file_location("b", ROOT / "scripts/build-canvas.py")
b = importlib.util.module_from_spec(spec_b); spec_b.loader.exec_module(b)
secs = b.parse((ROOT / NOTE).read_text())

order = [h for h in secs if h not in ("_top",)]
ids = {f"S{k}": h for k, h in enumerate(order)}
rev = {h: s for s, h in ids.items()}

H_TOP, H_MAX = 130, 1080          # usable band of a 1600 x 1118 sheet
LX, LW, RX, RW = 60, 700, 820, 720
FIG_W = 1000


def est(blk, width):
    kind, p = blk
    cpl = width / 9.6                       # characters per line of body text
    if kind in ("p", "h4"):
        text = p if isinstance(p, str) else " ".join(p)
        return 34 * max(1, -(-len(re.sub(r"\(http[^)]*\)", "", text)) // int(cpl))) + 16
    if kind in ("list", "ol", "quote"):
        lines = [l for l in p if l.strip()]
        return sum(34 * max(1, -(-len(l) // int(cpl * 0.95))) for l in lines) + 40
    if kind == "code":
        return 25 * len(p[1].split("\n")) + 40
    if kind == "table":
        return 46 * len(p) + 20
    if kind == "img":
        return 0
    return 60


def fig_h(blk):
    svg = (ROOT / NOTE).parent / blk[1][1]
    m = re.search(r'viewBox="0 0 (\d+) (\d+)"', svg.read_text())
    return FIG_W * int(m.group(2)) / int(m.group(1)) + 24


# measured heights from the last build (scripts/measure-canvas.sh), keyed by block ref
MEASURED = {}
_m = HERE / "measure-bt.html"
if _m.exists():
    for ref, h in re.findall(r'data-ref="([^"]+)"[^>]*?data-h="(\d+)"', _m.read_text()):
        MEASURED[ref] = int(h)


def height(ref, blk, width):
    return MEASURED.get(ref, est(blk, width))


sheets = []
CAP = 1118 - 40                      # bottom edge for content
TOP0 = 130


class Sheet:
    def __init__(self, sid, title_extra=None):
        self.sid, self.rows, self.h, self.extra = sid, [], TOP0 + (60 if title_extra else 0), title_extra

    def emit(self):
        if not self.rows: return
        pl = []
        if self.extra:   # the note title rides on the first sheet, above the first section heading
            pl.append({"h": self.extra, "x": 60, "y": 30, "w": 1480, "style": "font-size:4cqw"})
            pl.append({"h": self.sid, "x": 60, "y": 110, "w": 1480, "level": 3})
        else:
            pl.append({"h": self.sid, "x": 60, "y": 36, "w": 1480})
        first = True
        for row in self.rows:
            y0 = (TOP0 + (60 if self.extra else 0)) if first else "max+22"
            first = False
            if row["kind"] == "fig":
                pl.append({"b": row["ref"], "x": (1600 - FIG_W) // 2, "w": FIG_W, "as": "", "y": y0})
                continue
            if row["kind"] == "wide":
                pl.append({"b": row["ref"], "x": 60, "w": 1480, "as": row.get("cls", ""), "y": y0})
                continue
            for k, (ref, cls) in enumerate(row["L"]):
                pl.append({"b": ref, "x": LX, "w": LW, "as": cls, "y": y0 if k == 0 else "+16"})
            for k, (ref, cls) in enumerate(row["R"]):
                if k == 0:
                    d = {"b": ref, "x": RX, "w": RW, "as": cls}
                    if row["L"]: d["y"] = "row"
                    else: d["y"] = y0
                else:
                    d = {"b": ref, "x": RX, "w": RW, "as": cls, "y": "+16"}
                pl.append(d)
        sheets.append({"place": pl, "label": ids[self.sid]})


title_sid = "S0"
for sid, h in ids.items():
    blocks = secs[h]
    if not blocks:
        continue
    cur = Sheet(sid, title_sid if sid == "S1" else None)
    row = None
    for n, blk in enumerate(blocks):
        ref, kind = f"{sid}.{n}", blk[0]
        if kind == "table":
            th = height(ref, blk, 1480)
            if cur.h + th > CAP:
                cur.emit(); cur = Sheet(sid)
            cur.rows.append({"kind": "wide", "ref": ref, "cls": "small" if th + TOP0 > CAP else ""}); cur.h += th + 22; row = None
            continue
        if kind == "img":
            fh = fig_h(blk)
            if cur.h + fh > CAP:
                cur.emit(); cur = Sheet(sid)
            cur.rows.append({"kind": "fig", "ref": ref}); cur.h += fh + 22; row = None
            continue
        lines = len(blk[1][1].split("\n")) if kind == "code" else 0
        if kind == "code" and lines > 34:
            cur.emit()
            for lo in range(0, lines, 70):
                part = f"{ref}@{lo}-{lo + 70}" if lines > 70 else ref
                s = Sheet(sid); s.rows.append({"kind": "col", "L": [], "R": []})
                sheets_row = {"kind": "fig", "ref": part}
                s.rows = [{"kind": "col", "L": [(part, "small cols2")], "R": []}]
                # full width: widen the left column for this block
                s.emit(); sheets[-1]["place"][1].update({"w": 1480})
            cur = Sheet(sid); row = None
            continue
        side = "R" if (kind == "code" and lines > 12) else "L"
        cls = "small" if kind == "code" and lines > 20 else ""
        hb = height(ref, blk, LW if side == "L" else RW)
        if row is None:
            if cur.h + hb > CAP:
                cur.emit(); cur = Sheet(sid)
            row = {"kind": "col", "L": [], "R": [], "hL": 0, "hR": 0, "base": cur.h}
            cur.rows.append(row)
        if row["base"] + row["h" + side] + hb > CAP:
            other = "L" if side == "R" else "R"
            if row["base"] + row["h" + other] + hb <= CAP and kind != "code":
                side = other
            else:
                cur.emit(); cur = Sheet(sid)
                row = {"kind": "col", "L": [], "R": [], "hL": 0, "hR": 0, "base": cur.h}
                cur.rows.append(row)
        row[side].append((ref, cls)); row["h" + side] += hb + 16
        cur.h = row["base"] + max(row["hL"], row["hR"])
    cur.emit()

spec = {"note": NOTE, "out": OUT, "title": "Binary Tree, Recreated From One Recursion (Go) · canvas",
        "sections": ids, "notes": [], "recall_labels": ["If the prompt says...", "Change this"], "sheets": sheets}
(HERE / "binary-tree-recreated.json").write_text(json.dumps(spec, indent=1, ensure_ascii=False))
print("sheets:", len(sheets))
