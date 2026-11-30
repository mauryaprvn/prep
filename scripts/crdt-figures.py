"""Figures for 09-specialized-structures/04-crdts-and-operational-transformation.md.

The text in every figure is computed from the note's own rules (the OT
transform, the RGA tree walk, sorting by position id, the counter and set
merges), and the asserts pin the results the prose quotes.

Colours: grey for existing text, indigo for a new edit, green for a correct
result, red for a wrong one. Every coloured result also has a text label.

Usage: python3 scripts/crdt-figures.py markdown/system-design/09-specialized-structures/assets/crdts-and-operational-transformation
"""
import os
import sys

ROOT = sys.argv[1]

INK, MUTE, RULE, LINE = "#1c1c1c", "#66625c", "#e2ded6", "#7d7a74"
CELL = ("#f1eee8", INK)
NEW = ("#ebe9fc", "#4b4bc4")
OK = ("#e0f4ee", "#0b7a61")
BAD = ("#fce8e3", "#c9412c")
MONO = "ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace"


# ---------------------------------------------------------------- the rules

def T(edit, other, tie=True):
    """Section 2's transform. An op is (kind, pos, char, site) or None."""
    if edit is None or other is None:
        return edit
    kind, pos, ch, site = edit
    if other[1] > pos:
        return edit
    if other[1] < pos:
        return (kind, pos + (1 if other[0] == "ins" else -1), ch, site)
    if kind == "ins" and other[0] == "ins":
        return (kind, pos + (1 if tie and site > other[3] else 0), ch, site)
    if kind == "del" and other[0] == "ins":
        return (kind, pos + 1, ch, site)
    if kind == "del":
        return None
    return edit


def ap(s, op):
    if op is None:
        return s
    kind, pos, ch, _ = op
    return s[:pos] + ch + s[pos:] if kind == "ins" else s[:pos] + s[pos + 1:]


def show(op):
    return f"insert({op[1]},'{op[2]}')" if op[0] == "ins" else f"delete({op[1]})"


def rga(ops, newest_first=True):
    """Walk the inserted-after tree. ops: (id, parent, char); ROOT parent is None."""
    kids = {}
    for i, parent, ch in ops:
        kids.setdefault(parent, []).append((i, ch))

    def walk(p):
        return "".join(ch + walk(i) for i, ch in sorted(kids.get(p, []), reverse=newest_first))
    return walk(None)


# ---------------------------------------------------------------- drawing

def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class Svg:
    def __init__(self, w, h, title):
        self.w, self.h, self.body = w, h, []
        self.text(40, 46, title, "t")

    def text(self, x, y, s, cls="l", anchor="start", fill=None):
        style = f' style="fill:{fill}"' if fill else ""
        self.body.append(f'<text class="{cls}" x="{x}" y="{y}" text-anchor="{anchor}"{style}>{esc(s)}</text>')

    def line(self, x1, y1, x2, y2, color=RULE, width=1.2, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.body.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="{width}" stroke-linecap="round"{d}/>')

    def arrow(self, x1, y1, x2, y2, color=LINE, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        m = {LINE: "ag", BAD[1]: "ar", OK[1]: "ao", NEW[1]: "an"}[color]
        self.body.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="1.8" stroke-linecap="round" marker-end="url(#{m})"{d}/>')

    def rect(self, x, y, w, h, fill="#ffffff", stroke="none", rx=8):
        self.body.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="1.4"/>')

    def cells(self, x, y, text, styles=None, below=None, w=40, strike=None, h=48):
        """Draw one box per character. styles: {char: colour pair}."""
        styles = styles or {}
        for k, ch in enumerate(text):
            fill, ink = styles.get(ch, CELL) if strike != k else styles.get("strike", BAD)
            cx = x + k * (w + 6)
            self.rect(cx, y, w, h, fill, rx=7)
            self.text(cx + w / 2, y + h / 2 + 9, ch, "c", "middle", ink)
            if strike == k:
                self.line(cx + 5, y + h / 2, cx + w - 5, y + h / 2, ink, 2.6)
            if below:
                self.text(cx + w / 2, y + h + 20, str(below[k]), "mi", "middle")
        return x + len(text) * (w + 6) - 6

    def save(self, name):
        marks = "".join(
            f'<marker id="{i}" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">'
            f'<path d="M1,1 L9,5 L1,9" fill="none" stroke="{c}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></marker>'
            for i, c in (("ag", LINE), ("ar", BAD[1]), ("ao", OK[1]), ("an", NEW[1])))
        style = f"""<style>
  text {{ font-family: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; fill: {INK}; white-space: pre; }}
  .t {{ font-size: 22px; font-weight: 600; }}
  .h {{ font-size: 18px; font-weight: 600; }}
  .l {{ font-size: 18px; }}
  .lm {{ font-size: 17px; fill: {MUTE}; }}
  .m {{ font-family: {MONO}; font-size: 17px; }}
  .mi {{ font-family: {MONO}; font-size: 15px; fill: {MUTE}; }}
  .c {{ font-family: {MONO}; font-size: 26px; font-weight: 500; }}
  .big {{ font-family: {MONO}; font-size: 36px; font-weight: 600; }}
</style>"""
        out = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" height="{self.h}" xml:space="preserve">\n'
               f'{style}\n<defs>{marks}</defs>\n<rect width="{self.w}" height="{self.h}" fill="#ffffff"/>\n'
               + "\n".join(self.body) + "\n</svg>\n")
        with open(os.path.join(ROOT, name), "w") as f:
            f.write(out)
        print("wrote", name)


def width(n, w=40):
    return n * (w + 6) - 6


# ---------------------------------------------------------------- figures

def fig02():
    ins, dele = ("ins", 0, "X", "A"), ("del", 1, "", "B")
    alice, bob = ap("HELLO", ins), ap("HELLO", dele)
    raw, fixed = ap(alice, dele), ap(alice, T(dele, ins))
    other = ap(bob, ins)
    assert (alice, bob, raw, fixed, other) == ("XHELLO", "HLLO", "XELLO", "XHLLO", "XHLLO")
    s = Svg(1200, 500, "Both copies start as \"HELLO\" and then receive the other edit")
    L, R = 250, 720
    s.text(L, 96, "Alice's copy", "h")
    s.text(R, 96, "Bob's copy", "h")
    s.line(660, 80, 660, 460)

    s.text(40, 146, "after its own edit")
    s.text(L, 130, "insert(0,'X')", "m", fill=NEW[1])
    s.cells(L, 142, alice, {"X": NEW}, range(6))
    s.text(R, 130, "delete(1)", "m", fill=NEW[1])
    s.cells(R, 142, bob, None, range(4))

    s.text(40, 266, "the other edit,")
    s.text(40, 290, "applied as sent")
    s.text(L, 250, "delete(1) removes H", "m", fill=BAD[1])
    s.cells(L, 262, alice, strike=1)
    s.text(L + width(6) + 16, 293, f"{raw}", "m", fill=BAD[1])
    s.text(R, 250, "insert(0,'X')", "m")
    s.cells(R, 262, other, {"X": OK})
    s.text(R + width(5) + 16, 293, f"{other}", "m", fill=OK[1])

    s.text(40, 386, "Bob's edit, shifted")
    s.text(L, 370, "delete(2) removes E", "m", fill=OK[1])
    s.cells(L, 382, alice, {"strike": OK}, strike=2)
    s.text(L + width(6) + 16, 413, f"{fixed}", "m", fill=OK[1])
    s.text(R, 413, "no change: XHLLO, same as Alice", "lm")
    s.text(40, 478, "In Alice's copy, E moved from index 1 to index 2 when X was inserted.", "lm")
    s.save("02-index-shift.svg")


def fig03():
    s = Svg(1200, 735, "T(edit, other): how other changes the index in edit")
    s.text(40, 88, "Start: \"abcdef\". edit is at index 3, where d is.", "lm")
    edit = ("del", 3, "", "B")
    rows = [("other inserts at 1", ("ins", 1, "Z", "A"), "insert to the left of edit: +1"),
            ("other deletes at 1", ("del", 1, "", "A"), "delete to the left of edit: -1"),
            ("other inserts at 5", ("ins", 5, "Z", "A"), "change to the right of edit: no change")]
    y = 112
    for label, other, why in rows:
        out = T(edit, other)
        txt = ap("abcdef", other)
        assert txt[out[1]] == "d"
        s.text(40, y + 31, label)
        s.cells(250, y, txt, {"d": NEW}, range(len(txt)))
        s.text(620, y + 31, f"3 → {out[1]}", "m", fill=NEW[1])
        s.text(740, y + 31, why, "lm")
        y += 96
    s.line(40, y + 6, 1160, y + 6)
    s.text(40, y + 44, "Same index, 3. Here, edit is Bob's and other is Alice's.", "h")
    y += 66
    heads = [("edit", 40), ("other", 220), ("text after other", 400), ("edit becomes", 770)]
    for h, x in heads:
        s.text(x, y + 10, h, "lm")
    y += 26
    cases = [(("ins", 3, "X", "B"), ("ins", 3, "Z", "A"), "Alice's id is lower, so Z goes first"),
             (("del", 3, "", "B"), ("ins", 3, "Z", "A"), "Z landed in front of d"),
             (("ins", 3, "X", "B"), ("del", 3, "", "A"), "the gap before d is still at 3"),
             (("del", 3, "", "B"), ("del", 3, "", "A"), "d is already gone")]
    for m, t, why in cases:
        out = T(m, t)
        txt = ap("abcdef", t)
        s.text(40, y + 25, show(m), "m")
        s.text(220, y + 25, show(t), "m")
        s.cells(400, y, txt, {"d": NEW, "Z": ("#e7e3da", INK)}, h=38)
        s.text(770, y + 17, "nothing to do" if out is None else show(out), "m", fill=NEW[1])
        s.text(770, y + 39, why, "lm")
        y += 64
    s.save("03-transform-rules.svg")


def fig03b():
    alice, bob, carol = ("ins", 0, "X", "A"), ("ins", 2, "Y", "B"), ("del", 1, "", "C")
    v0 = "abc"
    v1 = ap(v0, alice)
    bob1 = T(bob, alice)
    v2 = ap(v1, bob1)
    carol1 = T(carol, alice)
    carol2 = T(carol1, bob1)
    wrong = T(carol1, bob)
    assert (v1, show(bob1), v2) == ("Xabc", "insert(3,'Y')", "XabYc")
    assert (show(carol1), show(carol2), ap(v2, carol2)) == ("delete(2)", "delete(2)", "XaYc")
    assert (show(wrong), ap(v2, wrong)) == ("delete(3)", "Xabc")
    assert (ap(v0, bob), ap(v0, carol)) == ("abYc", "ac")

    s = Svg(1200, 780, "How the text changes on Alice's laptop before Carol's edit arrives")
    s.text(40, 88, "Bob and Carol each wrote their edit for \"abc\", before receiving anyone else's.", "lm")
    s.text(40, 140, "Bob's laptop")
    s.cells(180, 112, v0, None, range(3))
    s.arrow(322, 136, 460, 136)
    s.text(391, 124, show(bob), "m", "middle", NEW[1])
    s.cells(468, 112, ap(v0, bob), {"Y": NEW})
    s.text(680, 140, "Carol's laptop")
    s.cells(812, 112, v0, {"b": NEW}, range(3))
    s.arrow(954, 136, 1062, 136)
    s.text(1008, 124, show(carol), "m", "middle", NEW[1])
    s.cells(1070, 112, ap(v0, carol))

    s.line(40, 210, 1160, 210)
    s.text(40, 246, "Alice's laptop", "h")
    xs = (40, 430, 860)
    for x, name, txt in zip(xs, ("version 0", "version 1", "version 2"), (v0, v1, v2)):
        s.text(x, 284, name, "lm")
        s.cells(x, 298, txt, {"b": NEW}, range(len(txt)))
    for x1, x2, who, op in ((xs[0] + width(3) + 12, xs[1] - 10, "Alice's edit", alice),
                            (xs[1] + width(4) + 12, xs[2] - 10, "Bob's edit, changed", bob1)):
        mid = (x1 + x2) / 2
        s.arrow(x1, 322, x2, 322)
        s.text(mid, 308, show(op), "m", "middle", NEW[1])
        s.text(mid, 350, who, "lm", "middle")
    s.text(40, 424, "Carol's edit, always meaning b", "h")
    for x, op, ver in zip(xs, (carol, carol1, carol2), (0, 1, 2)):
        s.text(x, 462, show(op), "m", fill=NEW[1])
        s.text(x, 486, f"written for version {ver}", "lm")
    for x1, x2, label in ((xs[0] + 190, xs[1] - 10, "past Alice's edit"),
                          (xs[1] + 190, xs[2] - 10, f"past {show(bob1)}")):
        s.arrow(x1, 466, x2, 466)
        s.text((x1 + x2) / 2, 454, label, "lm", "middle")
    s.text(40, 530, f"Apply {show(carol2)} to version 2: b is removed, and the text is \"{ap(v2, carol2)}\".", "l", fill=OK[1])

    s.line(40, 560, 1160, 560)
    s.text(40, 596, "What goes wrong if the second step uses the edit Bob sent", "h")
    s.text(40, 646, f"Carol's {show(carol1)}", "m")
    s.text(40, 670, "written for version 1", "lm")
    s.cells(250, 622, v1, {"b": BAD}, range(4))
    s.text(500, 646, f"Bob's {show(bob)}", "m")
    s.text(500, 670, "written for version 0", "lm", fill=BAD[1])
    s.cells(720, 622, v0, {"c": BAD}, range(3))
    s.text(900, 640, "Same number, different", "l", fill=BAD[1])
    s.text(900, 664, "places: b, and the gap before c", "l", fill=BAD[1])
    s.text(40, 750, f"T treats them as tied and returns {show(wrong)}. That removes Y from version 2, leaving \"{ap(v2, wrong)}\".", "l", fill=BAD[1])
    s.save("03b-moving-past-two-edits.svg")


def diamond(s, cx, dx, alice, bob, tie, top):
    """Both orders of two concurrent edits, with Alice's copy on the left."""
    left, right = ap("abc", alice), ap("abc", bob)
    tb, ta = T(bob, alice, tie), T(alice, bob, tie)
    lres, rres = ap(left, tb), ap(right, ta)
    st = {"X": NEW, "Y": NEW}
    s.cells(cx - width(3) / 2, top, "abc")
    for side, edit, txt, res, name, call, out in (
            (-1, alice, left, lres, "Alice's copy", "T(bob, alice)", tb),
            (1, bob, right, rres, "Bob's copy", "T(alice, bob)", ta)):
        x = cx + side * dx
        s.arrow(cx + side * 40, top + 56, x - side * 20, top + 100)
        s.text(cx + side * (dx / 2 + 45), top + 62, show(edit), "m", "end" if side < 0 else "start", NEW[1])
        s.text(x, top + 124, name, "h", "middle")
        s.cells(x - width(4) / 2, top + 136, txt, st)
        s.text(x, top + 218, "the other edit arrives:", "lm", "middle")
        s.text(x, top + 244, f"{call}", "m", "middle", NEW[1])
        s.text(x, top + 268, f"= {show(out)}", "m", "middle", NEW[1])
        s.arrow(x, top + 280, x, top + 308)
        color = OK if lres == rres else BAD
        s.cells(x - width(5) / 2, top + 316, res, {"X": color, "Y": color})
    if lres == rres:
        s.text(cx, top + 398, f"both copies have {lres}", "l", "middle", OK[1])
    else:
        s.text(cx, top + 398, "the copies have different text", "l", "middle", BAD[1])
    return lres, rres


def fig03a():
    alice, bob = ("ins", 1, "X", "A"), ("ins", 1, "Y", "B")
    s = Svg(1200, 560, "Two inserts at index 1 of \"abc\"")
    s.line(600, 80, 600, 530)
    s.text(40, 96, "No shared rule: the arriving insert doesn't move", "h")
    s.text(640, 96, "Shared rule: the lower copy id goes first", "h")
    assert diamond(s, 300, 150, alice, bob, False, 120) == ("aYXbc", "aXYbc")
    assert diamond(s, 900, 150, alice, bob, True, 120) == ("aXYbc", "aXYbc")
    s.save("03a-same-index-tie.svg")


def fig04():
    alice, bob = ("ins", 0, "X", "A"), ("ins", 1, "Y", "B")
    s = Svg(1200, 520, "TP1: the same two edits in either order")
    s.text(40, 92, "alice = insert(0,'X')     bob = insert(1,'Y')", "m")
    s.text(40, 120, "Both were written for \"abc\".", "lm")
    assert diamond(s, 600, 270, alice, bob, True, 92) == ("XaYbc", "XaYbc")
    s.save("04-tp1-diamond.svg")


def fig05():
    alice, bob, carol = ("ins", 2, "X", "A"), ("del", 1, "", "B"), ("ins", 1, "Y", "C")
    s = Svg(1200, 630, "TP2: Alice's edit moves past the same two edits in different orders")
    s.text(40, 90, "alice = insert(2,'X')     bob = delete(1)     carol = insert(1,'Y')", "m")
    s.text(40, 120, "All were written for \"abc\". Alice put X to the right of b, Carol put Y to its left, and Bob deleted b.", "lm")
    s.text(40, 146, "The result should be \"aYXc\".", "lm")
    s.line(600, 170, 600, 600)

    def column(x0, name, fn, first, sn, second, want, color, verdict):
        t1 = ap("abc", first)
        second2 = T(second, first)
        t2 = ap(t1, second2)
        a1 = T(alice, first)
        a2 = T(a1, second2)
        res = ap(t2, a2)
        assert (t2, res) == ("aYc", want)
        cx = x0 + 340
        s.text(x0, 194, name, "h")
        s.text(x0, 234, f"1. applies {fn}", "m")
        s.text(x0, 258, f"   {show(first)}", "m", fill=NEW[1])
        s.cells(cx, 214, t1, {"Y": NEW})
        s.text(x0, 310, f"2. applies T({sn}, {fn})", "m")
        s.text(x0, 334, f"   {show(second2)}", "m", fill=NEW[1])
        s.cells(cx, 290, t2, {"Y": OK})
        s.text(x0, 372, "Both copies have \"aYc\" here, so TP1 worked.", "lm", fill=OK[1])
        s.text(x0, 418, f"3. alice arrives: {show(alice)}", "m")
        s.text(x0, 446, f"   past {show(first)}", "m")
        s.text(x0 + 260, 446, f"→ {show(a1)}", "m", fill=NEW[1])
        tie = a1[1] == second2[1]
        s.text(x0, 474, f"   past {show(second2)}", "m")
        s.text(x0 + 260, 474, f"→ {show(a2)}" + ("  (tie)" if tie else ""), "m", fill=color[1])
        s.text(x0, 534, f"4. applies {show(a2)}", "m", fill=color[1])
        s.cells(cx, 504, res, {"X": color, "Y": color})
        s.text(x0, 590, verdict, "l", fill=color[1])

    column(40, "Bob's copy", "bob", bob, "carol", carol, "aXYc", BAD, "X is on the wrong side of Y")
    column(640, "Carol's copy", "carol", carol, "bob", bob, "aYXc", OK, "X and Y are where their authors put them")
    s.save("05-tp2-divergence.svg")


def fig06():
    alice, bob = ("ins", 0, "X", "A"), ("ins", 1, "Y", "B")
    b2, a2 = T(bob, alice), T(alice, bob)
    assert ap(ap("abc", alice), b2) == ap(ap("abc", bob), a2) == "XaYbc"
    s = Svg(1200, 715, "One server numbers the edits")
    AX, SX, BX = 240, 590, 930
    for x, n in ((AX, "Alice's client"), (SX, "server"), (BX, "Bob's client")):
        s.text(x, 92, n, "h", "middle")
        s.line(x, 106, x, 630, "#d4d1c4", 2)
    s.text(AX - 16, 136, "Xabc", "m", "end")
    s.text(AX - 16, 160, "pending: alice", "lm", "end")
    s.text(BX + 16, 136, "aYbc", "m")
    s.text(BX + 16, 160, "pending: bob", "lm")
    s.text(AX + 12, 136, f"alice = {show(alice)}, base 0", "m", fill=NEW[1])
    s.text(BX - 12, 136, f"bob = {show(bob)}, base 0", "m", "end", NEW[1])

    s.rect(SX - 125, 190, 250, 40, "#f1eee8")
    s.text(SX, 216, f"rev 1 = {show(alice)}", "m", "middle")
    s.rect(SX - 195, 316, 390, 40, "#f1eee8")
    s.text(SX, 342, f"rev 2 = T(bob,alice) = {show(b2)}", "m", "middle")
    s.arrow(AX, 152, SX - 131, 206)
    s.arrow(BX, 152, SX + 190, 312)

    s.arrow(SX - 125, 222, AX + 6, 300)
    s.text(AX + 70, 258, "ack rev 1", "lm", "middle")
    s.text(AX - 16, 306, "pending: none", "lm", "end")
    s.arrow(SX + 125, 222, BX - 6, 400)
    s.text(BX - 104, 372, "rev 1", "lm", "end")
    s.text(BX + 16, 396, "shows T(alice,bob)", "m", fill=NEW[1])
    s.text(BX + 16, 420, f"= {show(a2)}", "m", fill=NEW[1])
    s.text(BX + 16, 448, "pending bob becomes", "lm")
    s.text(BX + 16, 472, "T(bob,alice)", "m")
    s.text(BX + 16, 496, f"= {show(b2)}", "m")

    s.arrow(SX - 120, 358, AX + 6, 480)
    s.text(AX + 80, 412, "rev 2", "lm", "middle")
    s.text(AX - 16, 480, f"shows {show(b2)}", "m", "end", NEW[1])
    s.text(AX - 16, 506, "as received", "lm", "end")
    s.arrow(SX + 120, 358, BX - 6, 560)
    s.text(BX - 190, 508, "ack rev 2", "lm", "end")
    s.text(BX + 16, 566, "pending: none", "lm")

    for x in (AX, SX, BX):
        s.cells(x - width(5) / 2, 640, "XaYbc", {"X": OK, "Y": OK})
    s.save("06-jupiter-exchange.svg")


def fig07():
    s = Svg(1200, 500, "Two inserts in the same gap, received in opposite orders")
    base = [((10, ""), "a"), ((20, ""), "b"), ((30, ""), "c")]
    x, y = ((15, "A"), "X"), ((15, "B"), "Y")

    def label(p):
        (n, site), _ = p
        return f"{n}@{site}" if site else str(n)

    def row(x0, yy, pairs, new, color):
        pairs = sorted(pairs)
        txt = "".join(c for _, c in pairs)
        s.cells(x0, yy, txt, {c: color for c in new}, [label(p) for p in pairs], w=60)
        return txt

    s.line(600, 80, 600, 400)
    for x0, name, first, second, n1, n2 in (
            (40, "Alice's copy", x, y, "adds its own pair", "receives Bob's pair"),
            (640, "Bob's copy", y, x, "adds its own pair", "receives Alice's pair")):
        s.text(x0, 96, name, "h")
        s.text(x0, 132, f"1. {n1}  ({label(first)}, {first[1]})", "m", fill=NEW[1])
        row(x0, 146, base + [first], first[1], NEW)
        s.text(x0, 262, f"2. {n2}  ({label(second)}, {second[1]})", "m", fill=NEW[1])
        assert row(x0, 276, base + [first, second], "XY", OK) == "aXYbc"
        s.text(x0, 384, "sorted by id: \"aXYbc\"", "l", fill=OK[1])
    s.line(40, 414, 1160, 414)
    s.text(40, 448, "Both ids have the number 15, so the copy id decides: A sorts before B.", "l")
    s.text(40, 476, "That order was fixed when each character was created. No copy chooses it on arrival.", "lm")
    s.save("07-stable-ids.svg")


def fig08():
    s = Svg(1200, 575, "Merging likes: replica A counted 3 and replica B counted 2")
    s.text(40, 84, "B's state reaches A twice. The true total is 5.", "lm")
    for x, h, l1, l2, res in ((40, "one number, merge with +", "3 + 2 = 5", "5 + 2 = 7   resend", "7"),
                              (430, "one number, merge with max", "max(3, 2) = 3", "max(3, 2) = 3   resend", "3")):
        s.text(x, 130, h, "h")
        s.text(x, 166, l1, "m")
        s.text(x, 194, l2, "m")
        s.text(x, 246, res, "big", fill=BAD[1])
    s.text(84, 244, "counts B's likes twice", "l", fill=BAD[1])
    s.text(474, 244, "loses B's likes", "l", fill=BAD[1])
    s.line(40, 280, 1160, 280)
    s.text(40, 318, "one slot per replica, merge with max in each slot", "h")

    def slots(x, y, v, hot=(), color=NEW):
        for k, n in enumerate(v):
            fill, ink = color if k in hot else CELL
            s.rect(x + k * 52, y, 46, 42, fill, rx=7)
            s.text(x + k * 52 + 23, y + 29, str(n), "c", "middle", ink)

    xs = (200, 400, 600, 800, 1000)
    for x, h in zip(xs, ("before", "after merge", "B resends", "more likes", "after merge")):
        s.text(x, 356, h, "lm")
        s.text(x + 23, 380, "A", "mi", "middle")
        s.text(x + 75, 380, "B", "mi", "middle")
    s.text(40, 418, "replica A")
    s.text(40, 474, "replica B")
    A, B = [3, 0], [0, 2]
    mg = [max(p) for p in zip(A, B)]
    A2, B2 = [mg[0] + 1, mg[1]], [mg[0], mg[1] + 2]
    fin = [max(p) for p in zip(A2, B2)]
    assert mg == [3, 2] and fin == [4, 4]
    slots(xs[0], 390, A, (0,))
    slots(xs[0], 446, B, (1,))
    slots(xs[1], 390, mg, (0, 1), OK)
    slots(xs[1], 446, mg, (0, 1), OK)
    slots(xs[2], 390, mg, (0, 1), OK)
    slots(xs[2], 446, mg, (0, 1), OK)
    slots(xs[3], 390, A2, (0,))
    slots(xs[3], 446, B2, (1,))
    slots(xs[4], 390, fin, (0, 1), OK)
    slots(xs[4], 446, fin, (0, 1), OK)
    s.text(40, 526, "total")
    s.text(xs[1], 526, str(sum(mg)), "m", fill=OK[1])
    s.text(xs[2], 526, str(sum(mg)), "m", fill=OK[1])
    s.text(xs[3], 526, "A shows 5 + 1 = 6", "lm")
    s.text(xs[3], 548, "B shows 5 + 2 = 7", "lm")
    s.text(xs[4], 526, f"{sum(fin)}   (5 + 1 + 2)", "m", fill=OK[1])
    s.save("08-g-counter.svg")


def fig09():
    s = Svg(1200, 420, "An add-wins set: a remove covers only the tags its author has seen")
    cols = (230, 560, 830)
    for x, h in zip(cols, ("milk tags added", "milk tags removed", "milk on the list?")):
        s.text(x, 94, h, "lm")

    def pills(x, y, tags, color=CELL):
        for k, t in enumerate(tags):
            fill, ink = color.get(t, CELL) if isinstance(color, dict) else color
            s.rect(x + k * 100, y - 24, 90, 36, fill, rx=18)
            s.text(x + k * 100 + 45, y + 1, t, "m", "middle", ink)
        if not tags:
            s.text(x, y, "none", "lm")

    rows = [("both start", ["(A,1)"], [], {}, "yes", INK),
            ("Alice removes milk", ["(A,1)"], ["(A,1)"], {"(A,1)": NEW}, "no", INK),
            ("Bob adds milk", ["(A,1)", "(B,1)"], [], {"(B,1)": NEW}, "yes", INK)]
    y = 138
    for name, add, rem, col, on, ink in rows:
        s.text(40, y, name)
        pills(cols[0], y, add, col if "Bob" in name else CELL)
        pills(cols[1], y, rem, col)
        s.text(cols[2], y, on, "l", fill=ink)
        y += 62
    s.line(40, y - 26, 1160, y - 26)
    added = sorted(set(rows[1][1]) | set(rows[2][1]))
    removed = sorted(set(rows[1][2]) | set(rows[2][2]))
    live = [t for t in added if t not in removed]
    assert live == ["(B,1)"]
    y += 14
    s.text(40, y, "after merging")
    pills(cols[0], y, added, {"(B,1)": OK})
    pills(cols[1], y, removed)
    s.text(cols[2], y, "yes, (B,1) was never removed", "l", fill=OK[1])
    s.text(40, y + 58, "Each column merges by set union. Milk is on the list when an added tag is missing from the removed tags.", "lm")
    s.save("09-add-wins-set.svg")


BASE = [((1, "S"), None, "a"), ((2, "S"), (1, "S"), "b"), ((3, "S"), (2, "S"), "c")]


def node(s, cx, y, ch, label, color=CELL):
    s.rect(cx - 30, y, 60, 52, color[0], rx=8)
    s.text(cx, y + 35, ch, "c", "middle", color[1])
    if label:
        s.text(cx + 38, y + 32, label, "mi")


def fig10():
    ops = BASE + [((4, "A"), (1, "S"), "X"), ((4, "B"), (1, "S"), "Y")]
    good, old = rga(ops), rga(ops, False)
    assert (good, old) == ("aYXbc", "abcXY")
    s = Svg(1200, 540, "\"abc\", then X and Y both typed after a")
    s.rect(285, 80, 90, 40, "#ffffff", "#bdb8ad")
    s.text(330, 106, "start", "l", "middle")
    s.arrow(330, 122, 330, 152)
    node(s, 330, 156, "a", "(1,S)")
    s.text(40, 380, "children of a, newest first →", "lm")
    for cx, ch, lab, col in ((120, "Y", "(4,B)", NEW), (330, "X", "(4,A)", NEW), (540, "b", "(2,S)", CELL)):
        s.arrow(330, 210, cx, 286)
        node(s, cx, 292, ch, lab, col)
    s.arrow(540, 346, 540, 400)
    node(s, 540, 406, "c", "(3,S)")
    s.text(40, 510, "An arrow points from a character to one typed right after it.", "lm")
    s.line(690, 80, 690, 500)
    s.text(730, 100, "Children newest first", "h")
    s.cells(730, 116, good, {"X": OK, "Y": OK})
    s.text(730, 194, "X and Y stay next to a. (4,B) and (4,A) have", "lm")
    s.text(730, 218, "the same counter, so the copy id decides.", "lm")
    s.text(730, 300, "Children oldest first", "h")
    s.cells(730, 316, old, {"X": BAD, "Y": BAD})
    s.text(730, 394, "The walk reads all of b's branch, b and c,", "lm")
    s.text(730, 418, "before X, so both inserts land at the end.", "lm")
    s.save("10-inserted-after-tree.svg")


def fig11():
    mid = lambda lo, hi: (lo + hi) // 2
    h = mid(10, 20)
    i = mid(h, 20)
    pos = sorted([((10, ""), "a"), ((20, ""), "b"), ((30, ""), "c"),
                  ((h, "A"), "H"), ((i, "A"), "i"), ((h, "B"), "Y"), ((i, "B"), "o")])
    mixed = "".join(c for _, c in pos)
    a = (1, "S")
    chain = rga(BASE + [((4, "A"), a, "H"), ((5, "A"), (4, "A"), "i"), ((4, "B"), a, "Y"), ((5, "B"), (4, "B"), "o")])
    assert (h, i, mixed, chain) == (15, 17, "aHYiobc", "aYoHibc")
    s = Svg(1200, 540, "Alice types \"Hi\" and Bob types \"Yo\", both right after a")
    s.line(600, 80, 600, 510)
    s.text(40, 100, "Position numbers", "h")
    s.text(40, 130, "Each letter takes the midpoint of the gap on its right.", "lm")
    s.text(40, 176, "Alice:  H = 15@A   i = 17@A", "m", fill=NEW[1])
    s.text(40, 204, "Bob:    Y = 15@B   o = 17@B", "m", fill=NEW[1])
    s.cells(40, 240, mixed, {c: BAD for c in "HiYo"},
            [f"{n}@{st}" if st else str(n) for (n, st), _ in pos], w=62)
    s.text(40, 356, "Every copy agrees, and the words are mixed.", "l", fill=BAD[1])

    s.text(640, 100, "Links to the character typed before", "h")
    node(s, 890, 120, "a", "(1,S)")
    for cx, c1, l1, c2, l2, col in ((690, "Y", "(4,B)", "o", "(5,B)", NEW),
                                    (890, "H", "(4,A)", "i", "(5,A)", NEW),
                                    (1080, "b", "(2,S)", "c", "(3,S)", CELL)):
        s.arrow(890, 174, cx, 216)
        node(s, cx, 220, c1, l1, col)
        s.arrow(cx, 274, cx, 310)
        node(s, cx, 314, c2, l2, col)
    s.cells(640, 400, chain, {c: OK for c in "HiYo"})
    s.text(640, 488, "Each word is one branch, so it stays whole.", "l", fill=OK[1])
    s.save("11-interleaving.svg")


def fig12():
    s = Svg(1200, 640, "Every copy has seen the delete, and an insert after X is still on its way")
    BX, AX, CX = 320, 640, 1060
    for x, n in ((AX, "Alice"), (BX, "Bob"), (CX, "Carol")):
        s.text(x, 92, n, "h", "middle")
        s.text(x, 116, "{A:1}", "mi", "middle")
        s.line(x, 126, x, 580, "#d4d1c4", 2)
    s.text(40, 92, "All three have X,", "lm")
    s.text(40, 116, "which is update (A,1).", "lm")

    s.text(AX + 14, 150, "deletes X: (A,2), vector {A:2}", "m", fill=NEW[1])
    s.text(BX - 14, 164, "types Z after X: (B,1)", "m", "end", NEW[1])
    s.text(BX - 14, 188, "vector {A:1, B:1}", "mi", "end")
    s.arrow(BX, 170, AX - 6, 500, NEW[1], "7 6")
    s.text(500, 420, "insert Z,", "lm", "end")
    s.text(500, 442, "delayed", "lm", "end")

    s.arrow(AX, 170, BX + 6, 250)
    s.text(500, 192, "delete X", "lm", "middle")
    s.arrow(AX, 170, CX - 6, 216)
    s.text(860, 184, "delete X", "lm", "middle")
    s.text(BX - 14, 256, "vector {A:2, B:1}", "mi", "end")
    s.text(CX + 14, 222, "{A:2}", "mi")
    s.arrow(BX, 264, AX - 6, 334)
    s.text(AX - 10, 290, "reports {A:2, B:1}", "mi", "end")
    s.arrow(CX, 232, AX + 6, 306)
    s.text(900, 296, "reports {A:2}", "mi", "start")

    s.text(AX + 16, 356, "lowest A entry in the reports is 2", "m")
    s.text(AX + 16, 384, "Too early to drop X.", "l", fill=BAD[1])
    s.text(AX + 16, 410, "Bob's report covers (B,1), and Alice doesn't have it.", "lm")
    s.text(AX + 16, 500, "applies Z after X, vector {A:2, B:1}", "m", fill=OK[1])
    s.text(AX + 16, 528, "Bob's report now counts, so the delete is stable.", "l", fill=OK[1])
    s.text(40, 620, "If Alice drops X too early, Z arrives and names a character that Alice's copy no longer has.", "lm")
    s.save("12-stability-in-flight.svg")


for f in (fig02, fig03, fig03a, fig03b, fig04, fig05, fig06, fig07, fig08, fig09, fig10, fig11, fig12):
    f()
