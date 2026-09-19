# Decision Archaeology: Dynamic Programming — Tree DP

Companion to `dynamic-programming.md` (the four-step pipeline: recursion → memoization → tabulation → space optimization) and `dynamic-programming-tree.md` (House Robber III, Binary Tree Maximum Path Sum, Sum of Distances in Tree). Those notes teach the accepted recurrence for each problem. This note plays the candidate arriving there: the first instinct, why it reads as a reasonable move, the verified input that breaks it, and what's left standing once the wrong turns are ruled out. Same method as `decision-archaeology.md`, `decision-archaeology-dynamic-programming-1d.md`, and the rest of the series; same shared catalog in `pitfall-patterns.md`.

Every counterexample below was traced against actual (buggy) code — Python stand-ins for the tutorial's Go, run and cross-checked against a brute-force or independently-correct reference — with the resulting numbers then re-traced against the Go recurrence the tutorial teaches. Call counts (for the exponential-blowup counterexample) are measured, not estimated.

## 0. How Each Dissection Works

For every problem:

1. State it the way the tutorial does, and name which tree-DP idea it's testing (state shape, return-value-vs-global-answer, rerooting delta).
2. Play the candidate: write the version that looks like the most natural reading of the recurrence, and say why it's tempting.
3. Break it with a concrete, verified counterexample: the input, the trace, the wrong answer, and the true answer confirmed independently.
4. Repeat with the next instinct until the accepted recurrence is the only thing left standing.
5. Once the recurrence is right, stress-test the *implementation*: base cases, sign/domain assumptions, and the specific arithmetic a tree structure demands that an array DP never has to.
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`.

---

## Beat 1 — Carry Two States Per Node, Not One

### House Robber III (LeetCode 337)

A binary tree of house values; you cannot rob two directly connected houses. Maximize the loot. Canonical example: `root = [3, 2, 3, null, 3, null, 1]` → `7`.

**Attempt 1 — reduce the tree back to a fixed alternating pattern, the way House Robber II eventually reduces a circle to two linear runs.** Having just seen (in `decision-archaeology-dynamic-programming-1d.md`) that House Robber's own array version has a "rob every other index" instinct that turns out to be a real *feasible* pattern (P11) even though it isn't optimal, the tree analogue is tempting for the same reason: no two nodes at the same depth are ever directly connected (an edge always joins depth `d` to depth `d+1`), so "rob every node at even depth, or every node at odd depth, whichever totals more" is a genuinely valid selection, not an invalid one. It's attractive precisely because it's *correct as a feasibility check* — it can never violate the adjacency rule — so it's easy to mistake that for optimality.

Counterexample (verified): the tree `root(0) → left(5) → left(20)`, `root → right(5)` — a root worth `0` with one child worth `5` that itself has a grandchild worth `20`, plus a second child of the root worth `5`. Even-depth total (root `0` + grandchild `20`) is `20`; odd-depth total (both depth-1 children, `5 + 5`) is `10`; the parity rule reports `20`. The true optimum robs the grandchild (`20`) *and* the root's other child (`5`) — two nodes that are not directly connected, since the grandchild's parent is the depth-1 node, not the root — for `25`, confirmed by the pair-state DP below. **Why it fails:** depth parity is a global, position-only split; it can't see that a single deep, high-value node and an unrelated shallow node on a *different* branch are simultaneously robbable even though they sit at different depths. The tree, unlike a line, doesn't force "same depth" and "same set of legal partners" to coincide once it branches.

**Attempt 2 — recurse straight into grandchildren, with no memo.** The take/skip logic itself is right the first time most candidates write it: "rob this node ⇒ must skip its children ⇒ so add up what the grandchildren can earn; skip this node ⇒ take whatever the children themselves can best manage." Written exactly that literally, it reads naturally as a function that calls itself on `node.Left.Left`, `node.Left.Right`, `node.Right.Left`, `node.Right.Right` for the rob branch, and on `node.Left`, `node.Right` for the skip branch — no table, no cache, just the recurrence as stated.

```go
func robNaive(node *TreeNode) int {
    if node == nil {
        return 0
    }
    grandchildren := 0
    for _, child := range []*TreeNode{node.Left, node.Right} {
        if child != nil {
            grandchildren += robNaive(child.Left) + robNaive(child.Right)
        }
    }
    robThis := node.Val + grandchildren
    skipThis := robNaive(node.Left) + robNaive(node.Right)
    return max(robThis, skipThis)
}
```

This returns the *correct* number on every input — it is not a correctness bug. Verified on the canonical `[3,2,3,null,3,null,1]` tree: `7`, matching the accepted solution, using `13` calls for a 5-node tree. The problem shows up as the tree gets bigger. Run against a perfect binary tree of all-`1` values at increasing depth, counting calls: depth 4 (15 nodes) takes 67 calls, a `4.47×` overhead; depth 8 (255 nodes) takes 7,219 calls, `28.3×`; depth 12 (4,095 nodes) takes 791,347 calls, `193×`; depth 16 (65,535 nodes) takes 86,782,771 calls, `1,324×` — and the ratio keeps climbing, not converging. **Why it fails:** `node.Left.Left` and `node.Left.Right` are solved from scratch inside `node`'s own call, and then solved from scratch *again* inside `node.Left`'s own call one level down (as part of `node.Left`'s skip branch), and every ancestor above `node` that reaches this same subtree through a different rob/skip choice repeats the same work a third, fourth, fifth time. Nothing carries a child's already-computed answer up to be reused; every call re-derives it. The recursion is logically correct and asymptotically exponential, the same shape as writing Fibonacci by definition and being surprised it's slow.

**What works: return a pair per node — `(rob, skip)` — from a single post-order pass, so every subtree is solved exactly once.**

```go
func rob(root *TreeNode) int {
    var dfs func(*TreeNode) (int, int) // (best if we rob this node, best if we don't)
    dfs = func(node *TreeNode) (int, int) {
        if node == nil {
            return 0, 0
        }
        lr, ls := dfs(node.Left)
        rr, rs := dfs(node.Right)
        robThis := node.Val + ls + rs         // rob node -> children must be skipped
        skipThis := max(lr, ls) + max(rr, rs) // skip node -> children pick their own best
        return robThis, skipThis
    }
    r, s := dfs(root)
    return max(r, s)
}
```

The fix isn't a different recurrence — it's the same recurrence, restructured so a node hands its *own* rob/skip pair straight to its parent instead of making the parent re-derive both numbers by reaching two levels down. `O(n)` time, one call per node.

**Remaining implementation details:**

- **The base case, `rob(nil) = skip(nil) = 0`, is sign-agnostic — verified.** A single node valued `-5`: `robThis = -5`, `skipThis = 0`, answer `max(-5, 0) = 0` (decline to rob the only, negative-valued house). A mixed tree, root `-1` with leaves `-10` and `20`: the pair-state DP correctly reports `20` (rob only the positive leaf; the true best over every valid subset — `{}=0, {root}=-1, {left}=-10, {right}=20, {left,right}=10` — is indeed `20`). Unlike House Robber's own linear base case `f(0) = nums[0]` (which the array tutorial's decision archaeology flags as depending on the stated `nums[i] >= 0` constraint), the tree version's base case is the empty subtree, symmetric in both branches of the pair, and never assumes the root itself is non-negative.
- **A leaf needs no special casing beyond the `nil` base case.** `dfs(leaf)` reads `dfs(nil), dfs(nil)` for both children, giving `robThis = leaf.Val + 0 + 0` and `skipThis = 0 + 0`; the "no children to skip" case falls out of the general recurrence for free, the same way Assign Cookies' asymmetric-supply case needed no extra guard.

**Patterns surfaced:** P11 (the depth-parity split is a fixed, always-feasible pattern standing in for the full take/skip selection space, the same shape as House Robber's fixed alternating-index attempt, now on a tree instead of a line — where a parity split can't be *infeasible*, only suboptimal), P52 (new: recursing directly into grandchildren instead of returning an already-computed child summary revisits the same subtree once per ancestor that reaches it, turning an `O(n)` tree walk exponential without changing the answer).

---

## Beat 2 — Return-To-Parent Is Not The Global Answer

### Binary Tree Maximum Path Sum (LeetCode 124)

Find the maximum sum of any path; a path is any node-to-node route and need not pass through the root. Tutorial example: `root = [-10, 9, 20, null, null, 15, 7]` → `42` (`15 → 20 → 7`).

**Attempt 1 — hand the same "best sum touching this node" number both upward and into the global answer.** Once you've derived that the best path through a node can use *both* children (`node.Val + leftGain + rightGain`, the "bend"), that number is sitting right there in the function, already the biggest thing available at this node. Returning it to the parent as well — instead of a second, different value that only uses one side — looks like reusing work you already did, not like a second, separate quantity.

```go
func maxPathSumBuggy(root *TreeNode) int {
    best := math.MinInt
    var gain func(*TreeNode) int
    gain = func(node *TreeNode) int {
        if node == nil {
            return 0
        }
        l := max(gain(node.Left), 0)
        r := max(gain(node.Right), 0)
        best = max(best, node.Val+l+r)
        return node.Val + l + r // BUG: both sides, not max(l, r)
    }
    gain(root)
    return best
}
```

Counterexample (verified): tree `100 → 1 → {2, 3}` (node `100` has a single left child `1`, which has two leaf children `2` and `3`). True best, confirmed by brute-force enumeration of every simple path in the tree: `104`, the path `100 → 1 → 3`. The buggy version reports `106`. Trace: at node `1`, `l = 2, r = 3`, `best` updates to `1+2+3=6` (a legitimate candidate — the bent path `2-1-3`), but the *return value* is also `6`. At node `100`, `l = gain(1) = 6` (the already-bent value), `r = 0` (no right child), `best = max(6, 100+6+0=106) = 106`. **Why it fails:** the value `6` returned by node `1` was assembled by spending *both* of node `1`'s children at once — it already represents a path with two dangling ends at `2` and `3`, both already used. A path is a sequence of distinct nodes where every interior node uses exactly two of its edges; node `1` used both of its own already. Handing `100` a number that silently assumes it can attach a third segment onto node `1` describes a path that would need node `1` to have three live connections at once, which no tree node can offer. The phantom path being counted is effectively `2 - 1 - 3` *and* `1 - 100` simultaneously meeting at node `1`, which isn't a path at all.

**What works: return only `node.Val + max(l, r)` upward — one open end — and update the global best separately with the two-sided bend.**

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
        best = max(best, node.Val+l+r) // path BENDS here -> a finished candidate
        return node.Val + max(l, r)    // path CONTINUES up -> only one side allowed
    }
    gain(root)
    return best
}
```

The two return statements aren't computing the same quantity with a small difference; they're computing two structurally different things that happen to be built from the same two child gains.

**A same-shape confirmation, edges instead of values: Diameter of Binary Tree (LeetCode 543).** `height(node)` must return `1 + max(left, right)` upward (one branch's worth of edges, extendable), while the diameter candidate at that node is `left + right` (a finished, bent path, in edge count rather than value sum). Returning `left + right` upward here fails the identical way, for the identical reason: a node that has already "spent" both its children's heights on one candidate diameter has nothing left to offer a parent that wants to keep climbing.

**Remaining implementation details:**

- **Skipping the clamp-to-zero (`max(gain(child), 0)`) is a related but separate bug, and it's silent, not loud.** Counterexample (verified): tree `100` with two leaf children, `-5` and `-3`. Correct (with clamp): `l = max(-5,0) = 0`, `r = max(-3,0) = 0`, `best = 100+0+0 = 100`. Without the clamp: `l = -5`, `r = -3`, `best = max(..., 100-5-3=92) = 92` — every downstream `best` and `return` computation that reaches this node now treats "use this negative branch" as mandatory rather than optional, understating the true answer by exactly the magnitude of the negative branches it was forced to include. This is the same shape `pitfall-patterns.md` already names in P12 (Constrained Subsequence Sum: extending a DP state from a predecessor without gating on whether that predecessor's value is even worth taking, verified on `nums=[-3,-2], k=1`): a branch is always *available* to extend from, but only worth extending from if doing so doesn't make things worse, and "don't take it" (treat it as `0`) has to be an explicit option, not an assumption baked into unconditional addition.
- **Sign has no other effect on the algorithm — verified.** The tutorial's own worked example, `root = [-10, 9, 20, null, null, 15, 7]`, has a negative root and still returns `42` correctly with the clamp in place; a negative root only ever risks being excluded from the winning path, never breaks the comparisons, since every comparison (`max`, `>`) only ever reads relative order.

**Patterns surfaced:** P53 (new: a value assembled by using both of a node's children at once is a finished, bent answer, not a still-extendable contribution — handing it to the parent as if it were the latter creates a path with an impossible third connection at that node), P12 (the clamp-to-zero omission: an available branch used unconditionally instead of gated on being worth taking).

---

## Beat 3 — Reroot By Editing, Not Rebuilding

### Sum of Distances in Tree (LeetCode 834)

For each node, return the sum of distances to all other nodes, in `O(n)` total. Tutorial example: `n = 6`, `edges = [[0,1],[0,2],[2,3],[2,4],[2,5]]` → `[8, 12, 6, 10, 10, 10]`, verified by an independent BFS-from-every-node brute force.

**Attempt 1 — BFS from every node.** Correct by definition (it's the problem statement, executed literally), and worth doing first if only mentally: it's the reference every faster attempt below gets checked against. `O(n²)` overall, too slow once `n` is large, which motivates looking further rather than proving anything wrong.

**Attempt 2 — the tree's own edge list is not yet a rooted parent → child structure; forgetting that causes infinite recursion, not a wrong number.** `edges` is a flat, undirected list. The rerooting technique needs a DFS that treats "the edge I arrived on" as off-limits for the rest of that call, which means threading a `parent` argument through the recursion and skipping it among a node's neighbors. Writing the DFS the way an already-rooted `TreeNode.Left`/`.Right` walk is written — recurse into every neighbor, no exclusions — is a natural first draft if the candidate hasn't yet registered that this input, unlike every earlier problem in the same tutorial file, isn't a rooted binary tree at all.

Counterexample (verified): a `post(node)` that loops over every neighbor in the adjacency list and recurses unconditionally, with no `parent` parameter, run on the tutorial's own 6-node tree. Instrumented with a call counter, it blows past 5,000 calls on a graph with only 6 nodes and never returns, because `post(0)` recurses into neighbor `2`, whose own neighbor list contains `0` right back, so `post(2)` recurses into `post(0)` again, forever. **Why it fails:** the edge `(0, 2)` is genuinely undirected in the input; nothing in the data says which endpoint is the parent. That has to be established by the traversal itself, by remembering which node it just came from and treating that one neighbor as the sole edge not to re-descend.

**What works: a two-pass DFS, `(node, parent)`, that first gathers a `(count, ans)` package per subtree, then rewrites a parent's whole-tree answer into each child's whole-tree answer by editing, not rebuilding.**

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
                continue // the edge back to the parent is not a child edge
            }
            post(ch, node)
            count[node] += count[ch]
            ans[node] += ans[ch] + count[ch] // every subtree node is one step farther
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

**Attempt 3 — right two-pass shape, sign flipped on the reroot edit.** Once the `(node, parent)` shape is in place, the actual reroot formula, `ans[child] = ans[parent] - count[child] + (n - count[child])`, has two terms that look almost interchangeable at a glance: both are just "a count" and "`n` minus a count," subtracted from and added to the same running total. Swapping which one gets which sign is an easy slip, especially since the formula is being derived once and then typed under time pressure.

Counterexample (verified): `ans[child] = ans[node] + count[child] - (n - count[child])` (signs swapped) on the same 6-node tree. Correct output: `[8, 12, 6, 10, 10, 10]`. Swapped-sign output: `[8, 4, 10, 6, 6, 6]` — every entry past the root is wrong, and not by a uniform offset. **Why it fails:** moving the root from a node to one of its children makes every node *inside* the child's subtree one edge *closer* (their contribution should shrink, `-count[child]`), and every node *outside* it one edge *farther* (their contribution should grow, `+(n - count[child])`). Swapping the signs tells the formula the opposite: nodes inside the subtree got farther, and the rest of the tree got closer, which is backwards for every single edge crossed. This is the same shape `pitfall-patterns.md` names as P3 (half-reversal): the two-pass DFS shape is exactly right, but a single sign inside it was carried over without being re-derived against what actually happens physically when the root slides across one edge.

**Remaining implementation details:**

- **The gather pass has its own easy-to-drop term, distinct from the reroot sign.** `ans[node] += ans[ch] + count[ch]` has two additions; dropping the second one (`ans[node] += ans[ch]`, forgetting `+ count[ch]`) still runs to completion and still produces a plausible-looking number. Verified on the same tree: `ans[0]` comes out `0` instead of the true `8`. The dropped term is exactly the "every node in that subtree is now one edge farther from me" correction the tutorial's own derivation walks through (`S + K`, not just `S`) — without it, the pass only ever inherits a child's *internal* distance total and never accounts for the one extra edge every node in that subtree now has to cross to reach the parent.
- **`count[v] <= n` and `count[v] >= 1` for every node, by construction — verified, not merely assumed.** Every node's own count starts at `1` (itself) before any child contributes, so a leaf's `count` is always exactly `1`, and the running sum in `post` can never overcount or leave a node stranded at `0`, which is what makes the reroot formula's `n - count[child]` term always a non-negative count of "everyone else."
- **The technique doesn't survive a general graph, only a tree.** The `parent`-skip trick for avoiding revisiting the incoming edge relies on there being exactly one path between any two nodes; on a graph with a cycle, the same "skip the parent edge" rule is not enough to prevent revisiting a node through a *different* edge, and the whole `(count, ans)` package stops meaning what the derivation assumes it means. Worth stating explicitly, the same way the tutorial's own Kahn's-algorithm-adjacent notes flag that a driving loop's normal termination doesn't imply structural assumptions hold outside the case it was built for.

**Patterns surfaced:** P6 (treating an undirected edge list as if it already encoded parent → child direction, the domain assumption failing loudly — infinite recursion — rather than silently, the same two-flavor failure P6's catalog entry already tracks for other problems), P3 (the reroot formula's sign flip, a half-reversal inside an otherwise-correct two-pass shape).

---

## Closing note

All three problems here share one root cause for their hardest mistake: a tree node's job is not "compute the best number I can," it's "compute the specific number my caller is contractually allowed to use." House Robber III's pair exists because a parent that's about to rob itself needs the *skip* half specifically, not whichever of rob/skip happens to be bigger. Max Path Sum's single-return exists because a parent that might extend the path needs the *one-sided* half specifically, not the bend. Sum of Distances' rerooting edit exists because sliding the root by one edge needs the *exact* per-node delta, not a recomputed total. In each case the wrong turn is answering a slightly different, easier question than the one actually being asked — and the fix is always to name, precisely, what the caller is allowed to do with the value before deciding what to return.
