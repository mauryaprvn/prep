#!/usr/bin/env python3
"""Figures for markdown/dsa/b-plus-tree.md.

Run: python3 scripts/b-plus-tree-figures.py [out-dir]

Every tree drawn here is the output of the note's Go code (section 12) on the
note's samples."""
import os
import sys

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "markdown", "dsa", "assets", "b-plus-tree")

SANS = 'ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif'
MONO = 'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace'

STYLE = f"""
    text {{ white-space: pre; }}
    .h {{ font: 600 17px {SANS}; fill: #44403c; }}
    .sub {{ font: 400 12px {SANS}; fill: #78716c; }}
    .lab {{ font: 400 12px {SANS}; fill: #78716c; }}
    .labk {{ font: 600 12px {SANS}; fill: #44403c; }}
    .mono {{ font: 400 12px {MONO}; fill: #78716c; }}
    .res {{ font: 700 13px {MONO}; fill: #9a4d30; }}
    .k {{ font: 500 14px {MONO}; fill: #292524; text-anchor: middle; dominant-baseline: central; }}
    .kw {{ font: 600 14px {MONO}; fill: #ffffff; text-anchor: middle; dominant-baseline: central; }}
    .ks {{ font: 500 14px {MONO}; fill: #a8a29e; text-anchor: middle; dominant-baseline: central; }}
    .cell {{ fill: #ffffff; stroke: #d6d3d1; stroke-width: 1; }}
    .node {{ fill: none; stroke: #78716c; stroke-width: 1.5; }}
    .node-over {{ fill: none; stroke: #9a4d30; stroke-width: 2.4; }}
    .node-under {{ fill: none; stroke: #9a4d30; stroke-width: 2; stroke-dasharray: 6 4; }}
    .node-new {{ fill: none; stroke: #506b56; stroke-width: 2.4; }}
    .node-gone {{ fill: none; stroke: #a8a29e; stroke-width: 1.5; stroke-dasharray: 5 4; }}
    .pick {{ fill: #c96f4a; stroke: #9a4d30; stroke-width: 1; }}
    .keep {{ fill: #6f8c75; stroke: #506b56; stroke-width: 1; }}
    .stale {{ fill: #f5f5f4; stroke: none; }}
    .ring {{ fill: none; stroke: #9a4d30; stroke-width: 1.8; }}
    .absent {{ fill: #ffffff; stroke: #a8a29e; stroke-width: 1.2; stroke-dasharray: 4 3; }}
    .edge {{ stroke: #a8a29e; stroke-width: 1.5; fill: none; }}
    .edge-hot {{ stroke: #c96f4a; stroke-width: 2.6; fill: none; }}
    .edge-new {{ stroke: #6f8c75; stroke-width: 2.4; fill: none; }}
    .link {{ stroke: #78716c; stroke-width: 1.4; fill: none; marker-end: url(#a-t); }}
    .link-hot {{ stroke: #c96f4a; stroke-width: 2.2; fill: none; marker-end: url(#a-c); }}
    .flow {{ stroke: #78716c; stroke-width: 1.6; fill: none; marker-end: url(#a-t); }}
    .flow-hot {{ stroke: #c96f4a; stroke-width: 2.2; fill: none; marker-end: url(#a-c); }}
    .dot {{ fill: #78716c; }}
    .dot-hot {{ fill: #c96f4a; }}
    .rule {{ stroke: #d6d3d1; stroke-width: 1; }}
    .panel {{ fill: none; stroke: #a8a29e; stroke-width: 2; }}
    .box {{ fill: #ffffff; stroke: #78716c; stroke-width: 1.5; }}
"""

DEFS = """
    <marker id="a-t" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#78716c"/></marker>
    <marker id="a-c" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#c96f4a"/></marker>
"""


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class Fig:
    def __init__(self, w, h, title, desc):
        self.w, self.h, self.title, self.desc = w, h, title, desc
        self.parts = []

    def add(self, s):
        self.parts.append(s)

    def text(self, x, y, s, cls="lab", anchor="start"):
        a = "" if anchor == "start" else f' text-anchor="{anchor}"'
        self.add(f'<text class="{cls}" x="{x:.1f}" y="{y:.1f}"{a}>{esc(s)}</text>')

    def heading(self, x, y, num, title, sub=None):
        self.text(x, y, f"{num}  {title}" if num else title, "h")
        if sub:
            for i, line in enumerate(sub if isinstance(sub, list) else [sub]):
                self.text(x, y + 22 + 17 * i, line, "sub")

    def rule(self, x1, y1, x2, y2):
        self.add(f'<line class="rule" x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}"/>')

    def path(self, d, cls):
        self.add(f'<path class="{cls}" d="{d}"/>')

    def save(self, name):
        body = "\n  ".join(self.parts)
        svg = f"""<svg xmlns="http://www.w3.org/2000/svg" xml:space="preserve" width="{self.w}" height="{self.h}" viewBox="0 0 {self.w} {self.h}" role="img" aria-labelledby="title desc">
  <title id="title">{esc(self.title)}</title>
  <desc id="desc">{esc(self.desc)}</desc>
  <defs>{DEFS}    <style>{STYLE}    </style>
  </defs>
  <rect width="{self.w}" height="{self.h}" fill="#ffffff"/>
  {body}
</svg>
"""
        with open(os.path.join(OUT, name), "w") as f:
            f.write(svg)


# ---------------------------------------------------------------- trees

def L(*keys, **kw):
    return dict(keys=list(keys), kids=None, **kw)


def N(keys, kids, **kw):
    return dict(keys=list(keys), kids=kids, **kw)


MARK = {"*": "pick", "+": "keep", "~": "stale", "?": "absent", "!": "ring"}


def parse(k):
    k = str(k)
    if k and k[-1] in MARK:
        return k[:-1], MARK[k[-1]]
    return k, None


class Tree:
    """Lays out a B+ tree: leaves left to right, parents centred over children."""

    def __init__(self, root, W=40, H=30, leaf_gap=30, level_gap=62):
        self.root, self.W, self.H = root, W, H
        self.leaf_gap, self.level_gap = leaf_gap, level_gap
        self.leaves = []
        self.ids = {}
        self._depth(root, 0)
        x = [0.0]
        self._place(root, x)
        self.width = x[0] - leaf_gap
        self.height = (self.depth) * (H + level_gap) + H

    def _depth(self, n, d):
        n["d"] = d
        self.depth = max(getattr(self, "depth", 0), d)
        if "id" in n:
            self.ids[n["id"]] = n
        for c in n["kids"] or []:
            self._depth(c, d + 1)

    def _place(self, n, x):
        n["w"] = max(1, len(n["keys"])) * self.W
        if not n["kids"]:
            n["x"] = x[0]
            x[0] += n["w"] + self.leaf_gap
            self.leaves.append(n)
        else:
            for c in n["kids"]:
                self._place(c, x)
            lo = n["kids"][0]["x"]
            hi = n["kids"][-1]["x"] + n["kids"][-1]["w"]
            n["x"] = (lo + hi) / 2 - n["w"] / 2
        n["y"] = n["d"] * (self.H + self.level_gap)

    def draw(self, fig, ox, oy):
        """Draw with the top-left of the layout at (ox, oy)."""
        self.ox, self.oy = ox, oy
        self._edges(fig, self.root)
        for a, b in zip(self.leaves, self.leaves[1:]):
            cls = "link-hot" if a.get("hotlink") else "link"
            y = oy + a["y"] + self.H / 2
            fig.path(f"M{ox + a['x'] + a['w'] + 3:.1f},{y:.1f} L{ox + b['x'] - 3:.1f},{y:.1f}", cls)
        if self.leaves and self.leaves[-1].get("tail"):
            a = self.leaves[-1]
            y = oy + a["y"] + self.H / 2
            fig.path(f"M{ox + a['x'] + a['w'] + 3:.1f},{y:.1f} L{ox + a['x'] + a['w'] + 22:.1f},{y:.1f}", "link")
        self._nodes(fig, self.root)

    def _edges(self, fig, n):
        if not n["kids"]:
            return
        k = len(n["keys"])
        for i, c in enumerate(n["kids"]):
            if k == 0:
                px = n["x"] + n["w"] / 2
            elif i == 0:
                px = n["x"] + 5
            elif i == k:
                px = n["x"] + n["w"] - 5
            else:
                px = n["x"] + i * self.W
            x1, y1 = self.ox + px, self.oy + n["y"] + self.H
            x2, y2 = self.ox + c["x"] + c["w"] / 2, self.oy + c["y"]
            cls = "edge"
            if n.get("hot") == i:
                cls = "edge-hot"
            elif i in (n.get("newedge") if isinstance(n.get("newedge"), (list, tuple)) else [n.get("newedge")]):
                cls = "edge-new"
            fig.path(f"M{x1:.1f},{y1:.1f} L{x2:.1f},{y2:.1f}", cls)
            dot = "dot-hot" if cls == "edge-hot" else "dot"
            fig.add(f'<circle class="{dot}" cx="{x1:.1f}" cy="{y1:.1f}" r="2.6"/>')
            self._edges(fig, c)

    def _nodes(self, fig, n):
        x, y, W, H = self.ox + n["x"], self.oy + n["y"], self.W, self.H
        g = '<g opacity="0.4">' if n.get("dim") else "<g>"
        out = [g]
        if not n["keys"]:
            out.append(f'<rect class="cell" x="{x:.1f}" y="{y:.1f}" width="{W}" height="{H}"/>')
        for i, k in enumerate(n["keys"]):
            t, m = parse(k)
            cx = x + i * W
            out.append(f'<rect class="cell" x="{cx:.1f}" y="{y:.1f}" width="{W}" height="{H}"/>')
            tcls = "k"
            if m in ("pick", "keep"):
                out.append(f'<rect class="{m}" x="{cx + 3:.1f}" y="{y + 3:.1f}" width="{W - 6}" height="{H - 6}" rx="4"/>')
                tcls = "kw"
            elif m == "stale":
                out.append(f'<rect class="stale" x="{cx + 1:.1f}" y="{y + 1:.1f}" width="{W - 2}" height="{H - 2}"/>')
                tcls = "ks"
            elif m == "absent":
                out.append(f'<rect class="absent" x="{cx + 3:.1f}" y="{y + 3:.1f}" width="{W - 6}" height="{H - 6}" rx="4"/>')
                tcls = "ks"
            elif m == "ring":
                out.append(f'<rect class="ring" x="{cx + 3:.1f}" y="{y + 3:.1f}" width="{W - 6}" height="{H - 6}" rx="4"/>')
            out.append(f'<text class="{tcls}" x="{cx + W / 2:.1f}" y="{y + H / 2 + 1:.1f}">{esc(t)}</text>')
        ncls = {"over": "node-over", "under": "node-under", "new": "node-new", "gone": "node-gone"}.get(n.get("flag"), "node")
        out.append(f'<rect class="{ncls}" x="{x:.1f}" y="{y:.1f}" width="{n["w"]:.1f}" height="{H}" rx="3"/>')
        out.append("</g>")
        fig.add("".join(out))
        for c in n["kids"] or []:
            self._nodes(fig, c)

    # geometry helpers in figure coordinates
    def box(self, node_id):
        n = self.ids[node_id]
        return self.ox + n["x"], self.oy + n["y"], n["w"], self.H

    def cell_x(self, node_id, i):
        n = self.ids[node_id]
        return self.ox + n["x"] + i * self.W + self.W / 2


def below(fig, tree, node_id, s, cls="lab", dy=18, dx=0):
    x, y, w, h = tree.box(node_id)
    fig.text(x + w / 2 + dx, y + h + dy, s, cls, "middle")


def above(fig, tree, node_id, s, cls="lab", dy=10, dx=0):
    x, y, w, h = tree.box(node_id)
    fig.text(x + w / 2 + dx, y - dy, s, cls, "middle")


def right_of(fig, tree, node_id, s, cls="lab", dx=14, dy=0):
    x, y, w, h = tree.box(node_id)
    fig.text(x + w + dx, y + h / 2 + 4 + dy, s, cls)


def left_of(fig, tree, node_id, s, cls="lab", dx=14, dy=0):
    x, y, w, h = tree.box(node_id)
    fig.text(x - dx, y + h / 2 + 4 + dy, s, cls, "end")


# ---------------------------------------------------------------- figures

def sample(hot=None, l0=(5, 10, 15), l1=(20, 25, 30, 35), l2=(40, 45, 50), root=(20, 40), **kw):
    return N(list(root), [L(*l0, id="l0", **kw.get("k0", {})),
                          L(*l1, id="l1", **kw.get("k1", {})),
                          L(*l2, id="l2", **kw.get("k2", {}))], id="root", hot=hot)


def fig1():
    f = Fig(1200, 330, "From sorted pages to a B+ tree",
            "Left: the keys 5 to 50 stored in sorted pages of at most four keys, linked left to right; "
            "finding 45 reads three pages. Right: a node holding the first key of every page after the first, "
            "20 and 40, routes 45 to the third page in one step.")
    f.rule(600, 24, 600, 306)
    # left
    f.heading(30, 40, 1, "Sorted pages, linked in key order",
              "Inserting shifts keys inside one page. Finding 45 still reads pages from the left.")
    leaves = [L(5, 10, 15, id="p0"), L(20, 25, 30, 35, id="p1"), L(40, "45*", 50, id="p2", tail=True)]
    # lay the pages out under a dummy parent, then draw only the leaves and links
    forest = Tree(N([1, 2], leaves), W=36, leaf_gap=40)
    ox = 30 + (540 - forest.width) / 2
    oy = 180 - forest.leaves[0]["y"]
    forest.ox, forest.oy = ox, oy
    for a, b in zip(forest.leaves, forest.leaves[1:]):
        y = oy + a["y"] + forest.H / 2
        f.path(f"M{ox + a['x'] + a['w'] + 3:.1f},{y:.1f} L{ox + b['x'] - 3:.1f},{y:.1f}", "link")
    for lf in forest.leaves:
        forest._nodes(f, lf)
    for i, pid in enumerate(["p0", "p1", "p2"]):
        below(f, forest, pid, f"read {i + 1}", "mono")
    f.text(300, 284, "3 page reads to find 45", "res", "middle")

    # right
    f.heading(630, 40, 2, "Add a node of page boundaries",
              "It holds the first key of every page after the first.")
    t = Tree(N([20, "40*"], [L(5, 10, 15, id="p0"), L(20, 25, 30, 35, id="p1"),
                             L(40, "45*", 50, id="p2", tail=True)], id="root", hot=2), W=36, leaf_gap=40)
    ox = 630 + (540 - t.width) / 2
    t.draw(f, ox, 112)
    below(f, t, "p0", "k < 20", "mono")
    below(f, t, "p1", "20 ≤ k < 40", "mono")
    below(f, t, "p2", "k ≥ 40", "mono")
    right_of(f, t, "root", "45 ≥ 40: third page")
    f.text(900, 284, "2 page reads to find 45", "res", "middle")
    f.save("01-pages-to-tree.svg")


def fig2():
    f = Fig(600, 320, "Get(20) on the sample tree",
            "20 equals the first separator of the root 20, 40, so child(20) returns 1 and the search reads "
            "the middle leaf 20, 25, 30, 35, where 20 is at index 0.")
    f.add('<rect class="panel" x="10" y="10" width="580" height="300" rx="14"/>')
    f.heading(34, 46, None, "Get(20)", "20 equals a separator. Equal keys live on its right, so child(20) = 1.")
    t = Tree(N(["20*", 40], [L(5, 10, 15, id="l0"), L("20*", 25, 30, 35, id="l1"), L(40, 45, 50, id="l2")],
               id="root", hot=1), W=36, leaf_gap=40)
    t.draw(f, (600 - t.width) / 2, 112)
    right_of(f, t, "root", "BinarySearch → (0, true) → i = 1")
    below(f, t, "l1", "BinarySearch → (0, true)", "mono")
    f.text(300, 284, 'Get(20) → "v20", true', "res", "middle")
    f.save("02-get.svg")


def fig2b():
    f = Fig(600, 320, "Range(12, 42) on the sample tree",
            "The search descends once to the first leaf. It skips 5 and 10, emits 15, every key of the middle leaf, "
            "and 40, and stops at 45 because 45 is greater than 42. 50 is never compared.")
    f.add('<rect class="panel" x="10" y="10" width="580" height="300" rx="14"/>')
    f.heading(34, 46, None, "Range(12, 42)", "Descend once with child(12), then follow next until a key passes 42.")
    t = Tree(N([20, 40], [L("5~", "10~", "15+", id="l0", hotlink=True),
                          L("20+", "25+", "30+", "35+", id="l1", hotlink=True),
                          L("40+", "45!", "50?", id="l2")], id="root", hot=0), W=36, leaf_gap=40)
    t.draw(f, (600 - t.width) / 2, 112)
    right_of(f, t, "root", "child(12) = 0")
    below(f, t, "l0", "5, 10 < 12: skip", "mono", dx=-18)
    x = t.cell_x("l2", 1)
    _, y, _, h = t.box("l2")
    f.text(x + 8, y + h + 18, "45 > 42: stop", "mono", "middle")
    f.text(300, 284, "out = [15 20 25 30 35 40]", "res", "middle")
    f.save("03-range.svg")


def fig3():
    f = Fig(1200, 520, "Put(28) splits a full leaf",
            "Top: Put(28) makes the middle leaf hold 20, 25, 28, 30, 35, one more than maxKeys = 4. "
            "Bottom: the leaf splits at mid = 2 into 20, 25 and a new leaf 28, 30, 35. "
            "28 stays in the new leaf and a copy goes into the root, which becomes 20, 28, 40.")
    f.heading(30, 40, 1, "Put(28) lands in a full leaf", "The leaf now holds 5 keys; maxKeys is 4.")
    t = Tree(N([20, 40], [L(5, 10, 12, 15, id="l0"), L(20, 25, "28*", 30, 35, id="l1", flag="over"),
                          L(40, 45, 50, id="l2")], id="root", hot=1), W=38, leaf_gap=40)
    ox = (1200 - t.width) / 2
    t.draw(f, ox, 100)
    right_of(f, t, "root", "child(28) = 1")
    below(f, t, "l1", "len(keys) = 5 > maxKeys", "mono")
    f.rule(30, 262, 1170, 262)

    f.heading(30, 300, 2, "Split at mid = 2; copy 28 into the parent",
              "The new right leaf keeps 28 as data. The root gets a copy of 28 as a boundary.")
    t = Tree(N([20, "28*", 40], [L(5, 10, 12, 15, id="l0"), L(20, 25, id="l1"),
                                 L("28*", 30, 35, id="r", flag="new"), L(40, 45, 50, id="l2")],
               id="root", newedge=2), W=38, leaf_gap=40)
    ox = (1200 - t.width) / 2
    t.draw(f, ox, 370)
    right_of(f, t, "root", "keys[1] = right.keys[0] = 28")
    below(f, t, "l1", "keys[:2]", "mono")
    below(f, t, "r", "keys[2:], new node", "mono")
    f.save("04-leaf-split.svg")


def fig4():
    f = Fig(1200, 760, "Put(130) splits a leaf and then the root",
            "The tree built by Put(10) to Put(120) in order has root 30, 50, 70, 90. "
            "Put(130) overflows the last leaf, which splits and copies 110 into the root. "
            "The root then holds five keys and splits at mid = 2: 30, 50 stay left, 90, 110 go right, "
            "and 70 moves up into a new root. The height grows from 2 to 3.")
    W = 42
    f.heading(30, 40, 1, "Put(130) overflows the last leaf", "Built by Put(10), Put(20), …, Put(120) in order.")
    t = Tree(N([30, 50, 70, 90], [L(10, 20), L(30, 40), L(50, 60), L(70, 80),
                                  L(90, 100, 110, 120, "130*", id="big", flag="over")], id="root", hot=4),
             W=W, leaf_gap=30)
    t.draw(f, (1200 - t.width) / 2, 96)
    below(f, t, "big", "5 keys: split", "mono")
    f.rule(30, 238, 1170, 238)

    f.heading(30, 274, 2, "The leaf splits and copies 110 up; now the root holds 5 keys",
              "Leaf split: right = [110 120 130], separator 110 stays in the leaf.")
    t = Tree(N([30, 50, "70!", 90, "110*"], [L(10, 20), L(30, 40), L(50, 60), L(70, 80), L(90, 100),
                                             L("110*", 120, 130, id="r", flag="new")],
               id="root", flag="over", newedge=5), W=W, leaf_gap=30)
    t.draw(f, (1200 - t.width) / 2, 330)
    right_of(f, t, "root", "5 keys: split at mid = 2")
    f.rule(30, 472, 1170, 472)

    f.heading(30, 508, 3, "The root splits; 70 moves up into a new root",
              "70 is a boundary only, so it leaves the internal level. Height grows from 2 to 3 at the top.")
    t = Tree(N(["70*"], [N([30, 50], [L(10, 20), L(30, 40), L(50, 60)], id="a"),
                         N([90, 110], [L(70, 80), L(90, 100), L(110, 120, 130)], id="b", flag="new")],
               id="root", flag="new"), W=W, leaf_gap=30, level_gap=44)
    t.draw(f, (1200 - t.width) / 2, 562)
    right_of(f, t, "root", "new root: keys [70], children [left, right]")
    left_of(f, t, "a", "keys[:2]", "mono")
    right_of(f, t, "b", "keys[3:], new node", "mono")
    f.save("05-root-split.svg")


def fig5():
    f = Fig(1200, 340, "Delete(120) borrows from the right sibling",
            "In the tree built from 10 to 150, Delete(120) leaves the leaf 110 alone, below minKeys = 2. "
            "Its left sibling 70, 80 has only two keys. Its right sibling 130, 140, 150 has three, "
            "so 130 moves left and the parent separator changes from 130 to 140.")
    f.rule(600, 24, 600, 306)
    f.heading(30, 40, 1, "Delete(120) leaves [110]",
              ["Below minKeys = 2. Left sibling [90 100] has exactly 2;",
               "right sibling [130 140 150] has 3, so it can lend one."])
    t = Tree(N([90, 110, "130!"], [L(70, 80), L(90, 100, id="left"), L(110, "120?", id="c", flag="under"),
                                   L("130*", 140, 150, id="right")], id="p", hot=2), W=40, leaf_gap=26)
    t.draw(f, 30 + (540 - t.width) / 2, 150)
    above(f, t, "p", "right child of root [70]", "mono", dy=12)
    below(f, t, "c", "1 key", "mono")
    f.text(300, 318, "fix(2): borrowFromRight(2)", "res", "middle")
    f.heading(630, 40, 2, "Borrow 130; the separator becomes 140",
              ["130 moves to the end of [110]. The parent separator becomes",
               "the right sibling's new first key."])
    t = Tree(N([90, 110, "140*"], [L(70, 80), L(90, 100), L(110, "130+", id="c"),
                                   L(140, 150, id="right")], id="p"), W=40, leaf_gap=26)
    t.draw(f, 630 + (540 - t.width) / 2, 150)
    f.text(900, 318, "n.keys[2] = right.keys[0] = 140", "res", "middle")
    f.save("06-delete-borrow.svg")


def fig6():
    f = Fig(1200, 930, "Delete(20): merge two leaves, then rotate through the root",
            "Delete(20) leaves the leaf 10 alone. Its only sibling 30, 40 has two keys, so the two leaves merge "
            "into 10, 30, 40 and the parent drops separator 30. The parent, now holding only 50, underflows. "
            "Its right sibling 90, 110, 140 has three keys, so the root key 70 comes down into the left node, "
            "the leaf 70, 80 moves across, and 90 goes up to the root.")
    W = 42
    f.heading(30, 40, 1, "Delete(20) leaves [10]; its sibling [30 40] cannot lend",
              "Tree after Delete(120). The leaf has no left sibling under the same parent.")
    t = Tree(N([70], [N(["30!", 50], [L(10, "20?", id="c", flag="under"), L(30, 40, id="s"), L(50, 60)], id="a",
                        hot=0),
                      N([90, 110, 140], [L(70, 80), L(90, 100), L(110, 130), L(140, 150)])], id="root", hot=0),
             W=W, leaf_gap=26, level_gap=44)
    t.draw(f, (1200 - t.width) / 2, 100)
    below(f, t, "s", "2 keys = minKeys", "mono")
    f.rule(30, 310, 1170, 310)

    f.heading(30, 350, 2, "Merge the leaves; the parent drops 30 and underflows",
              "merge(0): [10] + [30 40]; keys[0] and children[1] leave the parent, which keeps only 50.")
    t = Tree(N(["70!"], [N([50], [L(10, "30+", "40+", id="m", flag="new"), L(50, 60)], id="a", flag="under"),
                         N(["90!", 110, 140], [L(70, 80, id="x"), L(90, 100), L(110, 130), L(140, 150)], id="b")],
               id="root"), W=W, leaf_gap=26, level_gap=44)
    t.draw(f, (1200 - t.width) / 2, 410)
    left_of(f, t, "a", "1 key < minKeys", "mono")
    right_of(f, t, "b", "3 keys: can lend", "mono")
    f.rule(30, 620, 1170, 620)

    f.heading(30, 660, 3, "Borrow through the root: 70 comes down, 90 goes up",
              "The leaf [70 80] changes parent. The leaf chain does not change.")
    t = Tree(N(["90*"], [N([50, "70*"], [L(10, 30, 40), L(50, 60), L(70, 80, id="x")], id="a", newedge=2),
                         N([110, 140], [L(90, 100), L(110, 130), L(140, 150)], id="b")],
               id="root"), W=W, leaf_gap=26, level_gap=44)
    t.draw(f, (1200 - t.width) / 2, 720)
    below(f, t, "x", "moved child", "mono")
    f.save("07-delete-merge-rotate.svg")


def fig7():
    f = Fig(1200, 930, "Delete(140): two merges, and the root goes away",
            "Delete(140) leaves the leaf 150 alone. Its only sibling 110, 130 has two keys, so they merge and the "
            "parent drops 140, leaving 110 alone. Its sibling 50, 70 also has two keys, so the two internal nodes "
            "merge with the root key 90 pulled down between them: 50, 70, 90, 110. The root has no keys left, "
            "so its only child becomes the root and the height drops from 3 to 2.")
    W = 42
    f.heading(30, 40, 1, "Delete(140) leaves [150]; its sibling [110 130] cannot lend",
              "Tree after Delete(20).")
    t = Tree(N([90], [N([50, 70], [L(10, 30, 40), L(50, 60), L(70, 80)], id="a"),
                      N([110, "140!"], [L(90, 100), L(110, 130, id="s"), L("140?", 150, id="c", flag="under")],
                        id="b", hot=2)], id="root", hot=1),
             W=W, leaf_gap=26, level_gap=44)
    t.draw(f, (1200 - t.width) / 2, 100)
    below(f, t, "s", "2 keys = minKeys", "mono")
    f.rule(30, 310, 1170, 310)

    f.heading(30, 350, 2, "Merge the leaves; the parent drops 140 and underflows",
              "merge(1): [110 130] + [150]. The parent keeps only 110; its sibling [50 70] has exactly 2.")
    t = Tree(N(["90!"], [N([50, 70], [L(10, 30, 40), L(50, 60), L(70, 80)], id="a"),
                         N([110], [L(90, 100), L(110, 130, "150+", id="m", flag="new")], id="b", flag="under")],
               id="root"), W=W, leaf_gap=26, level_gap=44)
    t.draw(f, (1200 - t.width) / 2, 410)
    right_of(f, t, "b", "1 key < minKeys", "mono")
    left_of(f, t, "a", "2 keys: cannot lend", "mono")
    f.rule(30, 620, 1170, 620)

    f.heading(30, 660, 3, "Merge the internal nodes with 90 pulled down; drop the empty root",
              "The root has 0 keys and one child, so Delete makes that child the root. Height drops from 3 to 2.")
    t = Tree(N([], [N([50, 70, "90*", 110], [L(10, 30, 40), L(50, 60), L(70, 80), L(90, 100), L(110, 130, 150)],
                      id="m", flag="new")], id="root", flag="gone"),
             W=W, leaf_gap=26, level_gap=44)
    t.draw(f, (1200 - t.width) / 2, 720)
    right_of(f, t, "root", "old root: 0 keys", "mono")
    right_of(f, t, "m", "t.root = old root.children[0]", "mono")
    f.save("08-delete-root-collapse.svg")


# ---------------------------------------------------------------- database figures

def entry_row(f, x, y, cells, cw, h=30, cls_map=None, node_cls="node"):
    """Draw one node whose cells hold short text. cells: list of (text, mark)."""
    out = []
    for i, (t, m) in enumerate(cells):
        cx = x + i * cw
        out.append(f'<rect class="cell" x="{cx:.1f}" y="{y:.1f}" width="{cw}" height="{h}"/>')
        tcls = "k"
        if m in ("pick", "keep"):
            out.append(f'<rect class="{m}" x="{cx + 3:.1f}" y="{y + 3:.1f}" width="{cw - 6}" height="{h - 6}" rx="4"/>')
            tcls = "kw"
        elif m == "stale":
            tcls = "ks"
        out.append(f'<text class="{tcls}" x="{cx + cw / 2:.1f}" y="{y + h / 2 + 1:.1f}" style="font-size:13px">{esc(t)}</text>')
    out.append(f'<rect class="{node_cls}" x="{x:.1f}" y="{y:.1f}" width="{cw * len(cells):.1f}" height="{h}" rx="3"/>')
    f.add("".join(out))
    return x, y, cw * len(cells), h


def small_tree(f, x, y, root_cells, leaves, cw_root, cw_leaf, hot_leaf, gap=24, level=56, hot_cell=None):
    """Root over two or three leaves. leaves: list of cell lists. Returns leaf boxes."""
    widths = [cw_leaf * len(c) for c in leaves]
    total = sum(widths) + gap * (len(leaves) - 1)
    lx = x
    boxes = []
    for c, w in zip(leaves, widths):
        boxes.append((lx, y + level, w, 30))
        lx += w + gap
    rw = cw_root * len(root_cells)
    rx = x + total / 2 - rw / 2
    k = len(root_cells)
    for i, (bx, by, bw, bh) in enumerate(boxes):
        px = rx + 5 if i == 0 else (rx + rw - 5 if i == k else rx + i * cw_root)
        cls = "edge-hot" if i == hot_leaf else "edge"
        f.path(f"M{px:.1f},{y + 30:.1f} L{bx + bw / 2:.1f},{by:.1f}", cls)
        f.add(f'<circle class="{"dot-hot" if i == hot_leaf else "dot"}" cx="{px:.1f}" cy="{y + 30:.1f}" r="2.6"/>')
    for a, b in zip(boxes, boxes[1:]):
        yy = a[1] + 15
        f.path(f"M{a[0] + a[2] + 3:.1f},{yy:.1f} L{b[0] - 3:.1f},{yy:.1f}", "link")
    entry_row(f, rx, y, root_cells, cw_root)
    for c, (bx, by, bw, bh) in zip(leaves, boxes):
        entry_row(f, bx, by, c, cw_leaf)
    return boxes, total


def fig8():
    f = Fig(1200, 560, "What an index leaf stores in InnoDB and in PostgreSQL",
            "Top: in InnoDB a secondary index on email maps c@x to primary key 3, and a second search of the "
            "clustered index on id finds the row with id 3 in a leaf. Bottom: in PostgreSQL the index on email "
            "maps c@x to tuple id (0,2), the page and slot of the row in the heap.")
    f.heading(30, 40, 1, "InnoDB: secondary index → primary key → clustered index",
              "The table is the clustered index: its leaves hold whole rows. Secondary leaves hold the primary key.")
    boxes, tw = small_tree(f, 60, 110, [("d@x", None)],
                           [[("a@x → 7", None), ("c@x → 3", "pick")], [("d@x → 1", None), ("f@x → 9", None)]],
                           64, 92, 0)
    f.text(60, 100, "index on email", "labk")
    f.text(60 + tw / 2, 222, "leaf entry: (email, id)", "mono", "middle")
    # arrow to clustered
    f.path(f"M{60 + tw + 20:.1f},181 L{620:.1f},181", "flow-hot")
    f.text((60 + tw + 20 + 620) / 2, 172, "id = 3", "mono", "middle")
    boxes2, tw2 = small_tree(f, 640, 110, [("5", None)],
                             [[("1: d@x, Ann", None), ("3: c@x, Cy", "pick")], [("7: a@x, Bo", None), ("9: f@x, Di", None)]],
                             40, 118, 0)
    f.text(640, 100, "clustered index on id", "labk")
    f.text(640 + tw2 / 2, 222, "leaf entry: (id, whole row)", "mono", "middle")
    f.text(600, 256, "two tree searches per lookup", "res", "middle")
    f.rule(30, 284, 1170, 284)

    f.heading(30, 322, 2, "PostgreSQL: every index → tuple id → heap page",
              "The table is a heap of unordered pages. Every index leaf, including the primary key's, holds (page, slot).")
    boxes, tw = small_tree(f, 60, 392, [("d@x", None)],
                           [[("a@x → (1,1)", None), ("c@x → (0,2)", "pick")],
                            [("d@x → (0,1)", None), ("f@x → (1,2)", None)]], 64, 110, 0)
    f.text(60, 382, "index on email", "labk")
    f.text(60 + tw / 2, 504, "leaf entry: (email, tuple id)", "mono", "middle")
    f.path(f"M{60 + tw + 20:.1f},463 L{700:.1f},463", "flow-hot")
    f.text((60 + tw + 20 + 700) / 2, 454, "page 0, slot 2", "mono", "middle")
    # heap pages
    hx = 720
    for p, rows, hot in [(0, ["1: d@x, Ann", "3: c@x, Cy"], 1), (1, ["7: a@x, Bo", "9: f@x, Di"], None)]:
        x = hx + p * 220
        f.text(x, 382, f"heap page {p}", "labk")
        for s, r in enumerate(rows):
            entry_row(f, x, 394 + s * 34, [(f"slot {s + 1}  {r}", "pick" if s == hot else None)], 190)
    f.text(940, 504, "rows in insert order, not key order", "mono", "middle")
    f.text(600, 538, "index search, then one heap page read", "res", "middle")
    f.save("09-index-leaves.svg")


def fig9():
    f = Fig(1200, 360, "Leaf order of an index on (tenant, day)",
            "Index entries sorted by tenant, then day: (1,3) (1,7) (2,1) (2,4) (2,8) (3,2) (3,5) (3,9). "
            "The query tenant = 2 and day between 1 and 4 matches (2,1) and (2,4), which sit next to each other. "
            "The query day between 3 and 5 matches (1,3), (2,4) and (3,5), one under each tenant, "
            "spread across the whole index.")
    entries = [[(1, 3), (1, 7), (2, 1)], [(2, 4), (2, 8), (3, 2)], [(3, 5), (3, 9)]]

    def chain(y, hot):
        cw, gap = 62, 34
        x = (1200 - (8 * cw + 2 * gap)) / 2
        boxes = []
        for leaf in entries:
            cells = [(f"{a},{b}", "pick" if (a, b) in hot else None) for a, b in leaf]
            boxes.append(entry_row(f, x, y, cells, cw))
            x += cw * len(leaf) + gap
        for a, b in zip(boxes, boxes[1:]):
            f.path(f"M{a[0] + a[2] + 3:.1f},{y + 15:.1f} L{b[0] - 3:.1f},{y + 15:.1f}", "link")
        return boxes

    f.heading(30, 40, 1, "WHERE tenant = 2 AND day BETWEEN 1 AND 4",
              "Both columns narrow the seek: start at (2,1), stop after (2,4). One contiguous run.")
    chain(96, {(2, 1), (2, 4)})
    f.text(1200 - 175, 88, "entries: (tenant, day)", "mono", "end")
    f.text(600, 150, "seek (2,1) → scan → stop at (2,8)", "res", "middle")
    f.rule(30, 178, 1170, 178)
    f.heading(30, 216, 2, "WHERE day BETWEEN 3 AND 5",
              "No tenant is fixed, so matches sit under every tenant. The scan reads the whole index or skips per tenant.")
    chain(272, {(1, 3), (2, 4), (3, 5)})
    f.text(600, 326, "no single seek: scan all entries, or one seek per tenant (skip scan)", "res", "middle")
    f.save("10-composite-key-order.svg")


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    for fn in (fig1, fig2, fig2b, fig3, fig4, fig5, fig6, fig7, fig8, fig9):
        fn()
