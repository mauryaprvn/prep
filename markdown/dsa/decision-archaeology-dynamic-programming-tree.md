# Decision Archaeology: Tree DP (Post-Order States, The Bend, Rerooting)

Companion to `dynamic-programming-tree.md`. That note builds the tree-DP pipeline up one variation at a time — a post-order DFS standing in for the table, a per-node state that's a *pair* instead of a single number, a return value that diverges from the answer it contributes, and finally an *up-and-down* two-pass rerooting that answers the question for every node at once instead of just the one you happened to root at. This note plays the candidate arriving at each of those variations: the version that looks like the most natural reading of "combine what the children handed up," the verified input that breaks it, and what's left once the wrong turns are ruled out. Same method as `decision-archaeology.md`, `decision-archaeology-two-pointers.md`, `decision-archaeology-binary-search.md`, `decision-archaeology-sliding-window.md`, `decision-archaeology-monotonic-stack-queue.md`, `decision-archaeology-priority-queue.md`, `decision-archaeology-graphs.md`, `decision-archaeology-trie.md`, and `decision-archaeology-dynamic-programming-partition.md`; same shared catalog in `pitfall-patterns.md`.

## 0. How Each Dissection Works

For every problem:

1. State it the way an interviewer would, and name which tree-DP variation from `dynamic-programming-tree.md` it uses (two-state post-order, the bend, or rerooting).
2. Play the candidate — write the version that looks like the most natural reading of "let each node combine what its children returned," and say why it's tempting.
3. Break it with a concrete, verified counterexample: the tree, the trace, the wrong number, and the true answer confirmed independently.
4. Repeat until the accepted solution is the only thing left standing.
5. Stress-test the surviving implementation against the assumption it never states out loud.
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`.

---

## Beat 1 — A Parent's Choice Needs To Know What The Child Already Decided

### House Robber III ([LeetCode 337](https://leetcode.com/problems/house-robber-iii/))

Two-state post-order. `node.Val` plus the loot of a subtree, subject to "no two directly connected houses."

**Attempt 1 — one number per node: "the best loot obtainable in this subtree," full stop.** Every 1-D DP earlier in this series returns a single number per index; there's no obvious reason a tree should be different. A single `dfs(node)` that folds its children's single numbers together reads as the direct translation of "a subtree has one best value" — and skip/rob still looks representable inline: either rob `node` and add both children's numbers, or don't.

```go
// WRONG: one collapsed "best subtree value" per node
func robWrongCollapsed(node *TreeNode) int {
    if node == nil {
        return 0
    }
    l := robWrongCollapsed(node.Left)
    r := robWrongCollapsed(node.Right)
    return max(node.Val+l+r, max(l, r)) // rob node using children's collapsed bests, or don't
}
```

Counterexample (verified): the chain `root(4) -> left(1) -> left.left(2)`. `robWrongCollapsed(2) = 2` (a leaf's best is itself). `robWrongCollapsed(1) = max(1+2+0, max(2,0)) = max(3,2) = 3` — but that `3` already means "rob both node `1` and its child `2`," which is illegal; the collapsed number carries no memory of *how* it was reached. `robWrongCollapsed(4) = max(4+3+0, max(3,0)) = 7` — the code now robs `4`, `1`, and `2` all at once, three nodes forming two directly-connected pairs (`4`-`1` and `1`-`2`), for a reported total of `7`. The true maximum (via the accepted rob/skip pair below) is `6`: rob `4` and `2`, skip `1`.

**Why it fails:** when a parent decides to rob itself, it needs to add *the best loot obtainable from each child's subtree given that the child itself is not robbed* — not "the best loot obtainable from each child's subtree," full stop. A single collapsed number can't distinguish those two quantities; the moment a child's own best happens to come from robbing the child, adding the parent's value on top silently reintroduces the exact adjacency violation the problem forbids. This is the tree-shaped instance of `pitfall-patterns.md`'s **P2** (a state that erases a dimension the transition still needs) — here the erased dimension is "did the subtree already commit to robbing its own root," and the parent's rob-transition is precisely the place that needs to ask.

**What survives:** return a *pair* per node — `(rob, skip)`, exactly as `dynamic-programming-tree.md` derives — so the parent can add `skip(child)` when it robs itself and `max(rob(child), skip(child))` when it doesn't, never conflating the two:

```go
func rob(root *TreeNode) int {
    var dfs func(*TreeNode) (int, int)
    dfs = func(node *TreeNode) (int, int) {
        if node == nil {
            return 0, 0
        }
        lr, ls := dfs(node.Left)
        rr, rs := dfs(node.Right)
        return node.Val + ls + rs, max(lr, ls) + max(rr, rs)
    }
    r, s := dfs(root)
    return max(r, s)
}
```

**Attempt 2 — skip the pair-return idea entirely and reach for a level-parity rule instead.** Every edge in a tree connects two adjacent depths, so robbing "every node at an even depth" (or every node at an odd depth) can *never* rob two directly-connected houses — the constraint is satisfied by construction. That makes "sum every even-depth node, sum every odd-depth node, report the larger sum" look like a clean, non-recursive shortcut that sidesteps the whole rob/skip machinery.

Counterexample (verified):

```text
            root(0)
           /       \
        L(0)       R(100)
        /              \
     LL(100)          RR(0)
```

Even-depth sum (`root`, `LL`, `RR`) `= 0 + 100 + 0 = 100`. Odd-depth sum (`L`, `R`) `= 0 + 100 = 100`. The parity rule reports `max(100, 100) = 100`. The true optimum — confirmed by the accepted rob/skip pair above — is `200`: rob `LL` (skip `L` and `root`) *and* rob `R` (skip `RR`), a combination that mixes an even-depth node with an odd-depth one. `LL` and `R` are not directly connected, so the combination is legal, and it beats either pure-parity class because it is *locally* optimal per branch (take the grandchild on the left, take the child on the right) rather than *globally* uniform across the whole tree.

**Why it fails:** "every node at this parity is a valid independent set" is true, but it is only *one* valid independent set among many, and nothing about parity says it is the *best-weighted* one. The real optimum is free to pick a different depth in each branch depending on where that branch's own weight sits — a decision the DP explores automatically (each subtree returns its own best rob/skip pair independently) and a single global parity choice forecloses. This is a tree-shaped third sighting of **P11** — the same shape as House Robber's fixed alternating-index pattern (`decision-archaeology-dynamic-programming-1d.md`, Beat 3) committing to one rigid pattern instead of the take/skip DP's full reachable-selection space, now with "alternate array positions" generalized to "alternate tree depths."

**Remaining implementation details:**

- **The base case really is `(0, 0)`, not `(node.Val, 0)` for a childless leaf treated specially.** A leaf already falls out of the general recurrence correctly (`dfs(nil)` returning `(0,0)` makes `rob(leaf) = leaf.Val`, `skip(leaf) = 0`) — no separate leaf branch is needed, and adding one is redundant rather than wrong, worth naming so it isn't "fixed" into existing.
- **Domain.** Nothing in the rob/skip recurrence uses the sign of `node.Val` — a subtree of all-negative values still correctly settles on `skip` at every level (never forced to rob), the same sign-agnostic habit as `pitfall-patterns.md`'s **P6** entries elsewhere in this catalog.

**Patterns surfaced:** P2 (a collapsed single-number return erases whether the subtree's root was robbed — exactly the bit the parent's own rob-transition needs to check), P11 (level-parity is a fixed, globally-uniform independent set standing in for the DP's full per-branch selection space).

---

## Beat 2 — Return-To-Parent And Contributed-Answer Are Two Different Questions

### Binary Tree Maximum Path Sum ([LeetCode 124](https://leetcode.com/problems/binary-tree-maximum-path-sum/)) and Diameter of Binary Tree ([LeetCode 543](https://leetcode.com/problems/diameter-of-binary-tree/))

The "bend" variation: a path through a node either **continues** upward through exactly one side, or **bends** at the node and is a finished candidate that can never be extended further.

**Attempt 1 — one function that returns "the best path sum anywhere in this subtree," and reuse that same number as if it also meant "how much this subtree can hand upward."** This reads as the more *complete* version of the accepted solution, not a shortcut: instead of returning a partial "extend-only" value and separately remembering a running best, why not have every call just return the full, final answer for its own subtree — union in the possibility that the true best doesn't even touch this node — and let the parent combine those already-complete answers?

```go
// WRONG: return value doubles as "the best path anywhere in this subtree"
func gainWrongCollapsed(node *TreeNode) int {
    if node == nil {
        return 0
    }
    l := gainWrongCollapsed(node.Left)
    r := gainWrongCollapsed(node.Right)
    return max(node.Val, max(node.Val+l, max(node.Val+r, max(node.Val+l+r, max(l, r)))))
}
```

Counterexample (verified): `root(1) -> A(-100) -> B(50), C(50)` (`A` is `root`'s only child; `B` and `C` are `A`'s two leaf children). `gainWrongCollapsed(B) = 50`, `gainWrongCollapsed(C) = 50` (leaves; each one's own best path is itself). `gainWrongCollapsed(A) = max(-100, -100+50, -100+50, -100+50+50, 50) = 50` — correct so far, since the true best path inside `A`'s subtree genuinely is `B` alone (or `C` alone), worth `50`, not touching `A`. `gainWrongCollapsed(root) = max(1, 1+50, 1+0, 1+50+0, 50) = 51`. The true answer (via the accepted algorithm below) is `50`. The `51` is a phantom: `1 + gainWrongCollapsed(A)` treats `A`'s `50` as though it were reachable by continuing from `root` through `A`, but the path that actually earns `A`'s `50` is `B` *alone* — a path that never touches `A` at all, and therefore cannot be chained to `root` through the edge `root -> A`. The real path `root -> A -> B` sums to `1 + (-100) + 50 = -49`, nowhere near `51`.

**Why it fails:** this is **P2** again, now on a tree that isn't even doing take/skip — a single collapsed return erases *whether the winning path inside a subtree actually touches that subtree's own root*, which is exactly the fact a parent must know before it's allowed to chain its own value onto it. `dynamic-programming-tree.md` states this as the section's whole thesis ("what a node returns to its parent is *not* the same as the answer it contributes"); this counterexample is what happens when a candidate quietly merges the two questions back into one function anyway.

**What survives — two separate things per node, one returned and one accumulated globally:**

```go
func maxPathSum(root *TreeNode) int {
    best := math.MinInt
    var gain func(*TreeNode) int
    gain = func(node *TreeNode) int {
        if node == nil {
            return 0
        }
        l := max(gain(node.Left), 0)
        r := max(gain(node.Right), 0)
        best = max(best, node.Val+l+r) // the bend: a finished candidate
        return node.Val + max(l, r)    // the extend: only one side continues
    }
    gain(root)
    return best
}
```

**Attempt 2 — keep the correct clamp-and-extend recurrence, but read the final answer off `gain(root)` itself instead of a separately tracked `best`.** Once the extend/bend split is understood, `gain(root)` looks like it should already be "the answer" — it's the very last value the recursion produces, and every other DP in this series reads its answer off the last cell the fill order reaches.

```go
// WRONG: correct clamp and extend logic, but no separate global tracker —
// the top-level call's return value is used directly as the final answer
func gainWrongNoGlobalBest(node *TreeNode) int {
    if node == nil {
        return 0
    }
    l := max(gainWrongNoGlobalBest(node.Left), 0)
    r := max(gainWrongNoGlobalBest(node.Right), 0)
    return node.Val + max(l, r)
}
// answer := gainWrongNoGlobalBest(root)
```

Counterexample (verified), the classic `root=-10, left=9, right=20(15,7)`: `gainWrongNoGlobalBest(root) = 25` (`-10 + max(9, 20+max(15,7)) = -10 + 35 = 25`). The true answer is `42`, from the path `15 -> 20 -> 7`, which bends entirely inside the right subtree and never reaches `root` at all — exactly the case the tutorial's own example was built to demonstrate. Reading off the top-level return misses it completely, because that return only ever describes paths that pass through `root`.

**Why it fails:** this is `pitfall-patterns.md`'s **P38** ("the objective can end anywhere; read off the max over every state, not the DP's last-filled cell"), confirmed for the first time outside a tabulated array — here "the DP's last-filled cell" is the *root's own return value*, the tree-recursion analogue of reading `dp[n-1]` when the true optimum could have finished at any earlier index. The bend can occur at any node, not just the one the top-level call happens to be standing on, so nothing short of a running max updated at *every* node can see it.

**Remaining implementation details:**

- **Clamp negative branches to `0` — skipping it doesn't just shave the answer, it can flip its sign.** Counterexample (verified): `root(2)` with two leaf children valued `-3` each. Correctly clamped: `l = max(-3,0)=0`, `r=0`, `best = max(2+0+0) = 2` (root alone). Without the clamp: `gain(leaf) = -3` for each leaf (no children to clamp against, so the leaf's own extend value stands as `-3`), and the running best ends up `max(-3, -3, 2-3-3) = -3` — a *negative* answer on a tree that trivially has a single-node path worth `+2`. This is `pitfall-patterns.md`'s **P12** (computing straight from a branch's raw payoff without a separate eligibility gate): the clamp is exactly the gate deciding whether extending through a branch is even worth doing, versus "stop here, contribute nothing" — and the raw, ungated value happily contributes a loss instead.
- **Diameter of Binary Tree is the identical bend shape in edges instead of values — with a specific off-by-one to watch for.** `height(node) = 1 + max(l, r)` returned upward, `best = max(best, l + r)` updated at every node, exactly mirroring extend/bend above. The trap: writing the bend update as `l + r + 1` (nodes on the path) instead of `l + r` (edges on the path) overcounts by exactly one on *every* tree, including the trivial single-node tree, where the true diameter is `0` edges but `l + r + 1 = 0 + 0 + 1 = 1` reports a path where none exists. Restate the problem's own unit (edges, per LeetCode 543's definition) before picking which term gets the `+1` — the same `pitfall-patterns.md`-**P5**-flavored discipline as Non-overlapping Intervals' boundary, just measuring path length instead of comparing endpoints.
- **Domain.** Node values may be negative or mixed-sign by LeetCode 124's own constraints, and nothing above uses sign directly except through the explicit `max(gain, 0)` clamp — which is precisely the mechanism *designed* to handle negatives correctly, not an assumption that they won't occur.

**Patterns surfaced:** P2 (a collapsed "best path anywhere in this subtree" return can't tell the parent whether the winning path actually touches this subtree's root), P38 (the bend can finish at any node, not just the one the top-level call stands on — a first sighting of this pattern outside a tabulated array), P12 (skipping the non-negative clamp removes the gate deciding whether extending through a branch is worth it at all).

---

## Beat 3 — Rerooting Edits An Existing Whole-Tree Total, One Edge At A Time

### Sum of Distances in Tree ([LeetCode 834](https://leetcode.com/problems/sum-of-distances-in-tree/))

Rerooting: gather each subtree's `(count, ans)` package rooted at `0`, then slide the root across each edge by *editing* the parent's already-correct whole-tree total rather than recomputing from scratch.

Reference numbers used throughout this beat, from `dynamic-programming-tree.md`'s own example (`n=6`, `edges=[[0,1],[0,2],[2,3],[2,4],[2,5]]`, tree rooted at `0`): the post-order pass gives `count = [6,1,4,1,1,1]` and, computed purely from each node's own subtree, `ans = [8,0,3,0,0,0]`. The true final answer (confirmed by brute-force BFS from every node) is `[8, 12, 6, 10, 10, 10]`.

**Attempt 1 — brute-force every root with its own BFS/DFS.** Correct, and the obvious first move: it defines what "the answer" means before any `O(1)`-per-edge trick gets checked against it. `O(n^2)` overall, too slow once `n` is large — the reason to look for the reroot shortcut, not proof one exists.

**Attempt 2 — reroot by editing the just-arrived child's own package total, since that's the value already sitting in the slot being written.** The correct edit formula is `ans[ch] = ans[node] - count[ch] + (n - count[ch])` — it reads `ans[node]`, the *parent's* value, on the right-hand side. But the loop is walking down into `ch`, `ch` is the array slot about to be updated, and `ans[ch]` already holds *something* real from the post-order pass (its own subtree-only total) — reusing that already-in-scope value instead of reaching back up to the parent's slot looks like the more local, more obviously-in-scope thing to read from.

```go
// WRONG: edits the child's OWN post-order total, not the parent's whole-tree total
func pre(node, parent int) {
    for _, ch := range g[node] {
        if ch == parent {
            continue
        }
        ans[ch] = ans[ch] - count[ch] + (n - count[ch]) // should read ans[node]
        pre(ch, node)
    }
}
```

Counterexample (verified) on the reference tree: for child `2` of root `0`, `ans[2]` (its own post-order total, `S`) is `3` and `count[2]` is `4`. The wrong edit computes `ans[2] = 3 - 4 + (6-4) = 1`. The true answer, `6`, is confirmed both by the correct reroot formula and by direct brute-force BFS from node `2`. Node `1` (a leaf, `ans[1]=0`, `count[1]=1`) fares no better: wrong edit gives `0 - 1 + (6-1) = 4` against a true answer of `12`. Every non-root node in the tree comes out wrong the same way (full array: `[8,4,1,4,4,4]` against the true `[8,12,6,10,10,10]`) — only the root, which the buggy `pre` never rewrites, survives untouched.

**Why it fails:** `ans[node]` and `ans[ch]`, at the moment `pre` visits the edge `node -> ch`, are two numbers that happen to live in the same array and look interchangeable, but they answer two different, differently-scoped questions. `ans[node]` (already fixed by an earlier step of the same `pre` walk, or by the initial `post` call at the true root) is the *sum of distances from `node` to every other node in the whole tree* — everything the edit formula needs, because the formula's whole job is "shift this total by one edge." `ans[ch]`, before this line runs, is only *the sum of distances from `ch` to nodes inside `ch`'s own subtree* — it has no information at all about the `n - count[ch]` nodes on the other side of the edge, because the post-order pass that computed it never looked past `ch`'s own children. Editing a whole-tree total one edge at a time only works if what's being edited is, in fact, a whole-tree total to begin with.

**Attempt 3 — anchor on the correct value, `ans[node]`, but swap which group gets the `+1` and which gets the `-1`.** Once the anchor is right, the two correction terms (`- count[ch]` for the subtree that got closer, `+ (n - count[ch])` for everyone else who got farther) are easy to transpose, especially since both are the same shape (`± (a node-count) `) sitting on the same line.

```go
// WRONG: same anchor, correction terms transposed
ans[ch] = ans[node] + count[ch] - (n - count[ch]) // should be - count[ch] + (n - count[ch])
```

Counterexample (verified) on the same edge, `0 -> 2`: `ans[0]=8`, `count[2]=4`, `n=6`. The flipped formula gives `8 + 4 - 2 = 10` against the true `6`. Node `1` also comes out wrong under the same flip (`8 + 1 - 5 = 4` against the true `12`) — the full wrong array is `[8,4,10,6,6,6]`.

**Why it fails:** this is `pitfall-patterns.md`'s **P3** (half-reversal — flipping a sign or direction without re-deriving what it has to mean) on a formula instead of a sort or a scan. The two terms are not interchangeable in sign: the `count[ch]` nodes *inside* `ch`'s subtree are the ones that get **one edge closer** when the root moves onto `ch` (they lose the edge `node -> ch` from their path), which is a **subtraction**; the `n - count[ch]` nodes *everywhere else* are the ones that get **one edge farther** (they now have to climb back through `ch -> node` first), which is an **addition**. Swapping which group carries which sign answers a question about a tree where moving the root made the wrong half of the nodes closer.

**What survives — the tutorial's own two-pass code, unchanged:**

```go
func sumOfDistancesInTree(n int, edges [][]int) []int {
    g := make([][]int, n)
    for _, e := range edges {
        g[e[0]] = append(g[e[0]], e[1])
        g[e[1]] = append(g[e[1]], e[0])
    }
    count := make([]int, n)
    ans := make([]int, n)
    var post func(node, parent int)
    post = func(node, parent int) {
        count[node] = 1
        for _, ch := range g[node] {
            if ch == parent {
                continue
            }
            post(ch, node)
            count[node] += count[ch]
            ans[node] += ans[ch] + count[ch]
        }
    }
    post(0, -1)
    var pre func(node, parent int)
    pre = func(node, parent int) {
        for _, ch := range g[node] {
            if ch == parent {
                continue
            }
            ans[ch] = ans[node] - count[ch] + (n - count[ch])
            pre(ch, node)
        }
    }
    pre(0, -1)
    return ans
}
```

**Remaining implementation details:**

- **`edges` is undirected; the adjacency list must record both directions, or the traversal never leaves the arbitrarily-chosen root.** LeetCode 834 states this explicitly, but the input format (`edges[i] = [u, v]`, no separate "parent"/"child" fields) makes it easy to build only the forward direction (`g[u] = append(g[u], v)`) and stop, especially for a reader coming straight from a *rooted* `TreeNode` problem like Beats 1 and 2. Verified: on this section's own reference graph, building only `g[e[0]] = append(g[e[0]], e[1])` leaves `g[0]` empty (no edge in the list has `0` as its first element), so `post(0, -1)` never visits any other node, and every entry past index `0` is left at its zero-initialized default — `[0,0,0,0,0,0]` instead of `[8,12,6,10,10,10]`.
- **The `ch == parent` guard is required in *both* passes, not just one, or the walk recurses forever.** Because the adjacency list is symmetric, every child's neighbor list also contains its own parent; without the guard, `post` (or `pre`) immediately calls back into the node it just came from, which calls back into the first node, indefinitely — a stack overflow, not a wrong number, and therefore easy to notice but worth stating why it happens rather than pattern-matching a fix.
- **Domain.** The `O(1)`-per-edge reroot formula depends on the input actually being a tree — connected, exactly `n-1` edges, no cycles — the same way `pitfall-patterns.md`'s **P6** entries flag an unstated structural guarantee elsewhere in this catalog; LeetCode 834 guarantees it, but a variant admitting a cycle would need the whole derivation (which relies on there being exactly one path, and therefore exactly one edge to cross, between any two nodes) redone from scratch, not merely patched.

**Patterns surfaced:** P51 (new — rerooting edits an already-whole-tree total anchored at the caller; substituting the walked-into node's own differently-scoped partial total, even though it lives in the same-shaped slot, silently answers a smaller question), P3 (the correction terms' signs are not interchangeable — swapping them without re-deriving which group of nodes actually moved closer versus farther is the half-reversal shape applied to a formula instead of a sort or scan).

---

## What's Next

New patterns from this note (`P51`) are folded into `pitfall-patterns.md`. The next tutorial in the series without a decision-archaeology companion is `dynamic-programming-bitmask.md` — subset-as-state, submask enumeration order, and where a greedy XOR-pairing instinct quietly loses to the DP it looks like it should match.
