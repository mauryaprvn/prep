# Decision Archaeology: Dynamic Programming — Tree

Companion to `dynamic-programming-tree.md` (House Robber III, Binary Tree Maximum Path Sum / Diameter, and rerooting via Sum of Distances in Tree). That note teaches the accepted recurrence for each problem. This note plays the candidate arriving there: the first instinct, why it reads as a reasonable move, the verified input that breaks it, and what's left standing once the wrong turns are ruled out. Same method as `decision-archaeology.md`, `decision-archaeology-dynamic-programming-1d.md`, `decision-archaeology-dynamic-programming-lis.md`, and the rest of the series; same shared catalog in `pitfall-patterns.md`.

Every counterexample below was traced against actual (buggy) code and cross-checked against a brute-force / independently-correct reference — not eyeballed. Go is the tutorial's language; the traces below use Python only to search for and verify counterexamples quickly (brute force over every valid node selection, or a plain BFS distance sum), with the resulting numbers then re-traced by hand against the Go-shaped recurrence.

## 0. How Each Dissection Works

For every problem:

1. State it the way the tutorial does, and name which structural idea (tuple state, bend-vs-continue, reroot edit) it exercises.
2. Play the candidate — write the version that looks like the most natural reading of the recurrence, and say why it's tempting.
3. Break it with a concrete, verified counterexample: the tree, the trace, the wrong answer, and the true answer confirmed independently.
4. Repeat with the next instinct until the accepted recurrence is the only thing left standing.
5. Once the recurrence is right, stress-test the *implementation* — boundaries, base cases, and domain assumptions (all-negative values, the shape of the input, which node gets picked as the initial root) the problem's own constraints happen to guarantee.
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`.

---

## Beat 1 — Two States Per Node: House Robber III

A binary tree of house values; no two directly-connected houses. ([LeetCode 337](https://leetcode.com/problems/house-robber-iii/).)

**Attempt 1 — a node and its child are never "adjacent" in the array sense, but a node and its *grandchild* are always safe together, so alternate by depth: sum every even-depth node, sum every odd-depth node, take the max.** This is the tree translation of the exact instinct `decision-archaeology-dynamic-programming-1d.md` already catalogs for the linear House Robber (P11): "no two adjacent" reads like "alternate," and on a tree the natural axis to alternate over is depth, since a parent and child always differ by exactly one level — same-parity depths are *never* directly connected, so the selection is always legal. That legality is exactly what makes the instinct feel safe, not just tempting.

```go
// WRONG: legal (no two robbed houses are ever adjacent), but not necessarily optimal
func robAlternateDepth(root *TreeNode) int {
    var even, odd int
    var walk func(*TreeNode, int)
    walk = func(node *TreeNode, depth int) {
        if node == nil {
            return
        }
        if depth%2 == 0 {
            even += node.Val
        } else {
            odd += node.Val
        }
        walk(node.Left, depth+1)
        walk(node.Right, depth+1)
    }
    walk(root, 0)
    return max(even, odd)
}
```

Counterexample (verified against both the accepted tuple recurrence and a brute-force max-weight independent set over every valid subset): a straight one-child chain, values `2, 1, 1, 9` at depths `0, 1, 2, 3`. Even-depth sum: `2+1=3`. Odd-depth sum: `1+9=10`. `max(3,10)=10`. The true optimum is `11` — rob the root (`2`) and the bottom leaf (`9`), a selection that mixes *both* parities (depth `0` and depth `3`), which neither pure alternation can express. **Why it fails:** the constraint only bounds the *minimum* gap between two robbed houses on any single root-to-leaf line (at least one skipped in between); it says nothing about a fixed parity. Depth-parity is one specific way among many to satisfy that gap — the values are what should decide which legal pattern wins, exactly as in the linear case, just walked down two axes (`Left`/`Right`) instead of one.

**What survives: a pair returned per node — `dfs(node) → (rob, skip)`** — so the parent decides without re-walking the subtree, as the tutorial derives: `rob = val + skip(L) + skip(R)`, `skip = max(rob,skip)(L) + max(rob,skip)(R)`.

**Attempt 2 — once the pair is accepted, a subtler slip: define `skip(node)` as "since node isn't robbed, my children are unconstrained, so let each just take its own `rob` value."** This reads as a faithful restatement of what "unconstrained" should mean — the child is "free," and `rob(child)` is the child's own headline number, so plugging it in feels like using the child's best offer. The bug is quietly discarding the other half of what "free" means: the child might do *better* by not being robbed either.

```go
// WRONG: skip forces each child into its "rob" branch instead of its own best of (rob, skip)
func robBuggySkip(root *TreeNode) int {
    var dfs func(*TreeNode) (int, int)
    dfs = func(node *TreeNode) (int, int) {
        if node == nil {
            return 0, 0
        }
        lr, ls := dfs(node.Left)
        rr, rs := dfs(node.Right)
        rob := node.Val + ls + rs
        skip := lr + rr // BUG: should be max(lr, ls) + max(rr, rs)
        return rob, skip
    }
    r, s := dfs(root)
    return max(r, s)
}
```

Counterexample (verified): a chain `Root(5) -> D(1) -> A(1)`, where `A` has two leaf children `B(100)` and `C(100)`. The true optimum, confirmed by brute force, is `205` — rob `Root`, `B`, and `C` (`5+100+100`), skipping `D` and `A` entirely so that `A`'s own subtree can use its better `skip` value (`200`, from robbing both leaves) instead of its `rob` value (`1`). Tracing the buggy version bottom-up: at the leaves, `rob`/buggy-`skip` happen to agree with the correct recurrence (a leaf's `skip` is always `0 ≤ rob`, so the bug is invisible exactly one level above a leaf — `skipBuggy(A) = rob(B)+rob(C) = 200`, still correct by coincidence). The corruption shows up one level higher: `skipBuggy(D) = rob(A) + rob(nil) = 1 + 0 = 1`, where the correct `skip(D)` is `max(rob(A),skip(A)) = max(1,200) = 200`. That `1` then feeds `robBuggy(Root) = 5 + skipBuggy(D) + 0 = 6`, versus the correct `205`. The buggy `skip(Root)` happens to stay accurate (it routes through `robBuggy(D)`, which was never touched by the bug), so the final `max` still returns a plausible-looking `201` — silently `4` short of the true `205`, with nothing about the run signaling that anything went wrong. **Why it fails, precisely:** "unconstrained" does not mean "must rob" — it means "free to be in *either* of its own two states," and the moment a child's own descendants are valuable enough that skipping the child beats robbing it, forcing `rob(child)` throws away exactly the branch that was worth taking. The failure is invisible near the leaves and only surfaces once a genuinely better `skip` value exists somewhere below — which is precisely why a small, shallow test tree can pass while a deeper one silently returns the wrong number.

**Remaining implementation details:**

- **The base case `dfs(nil) → (0, 0)` has to return *both* zero, not just one.** Returning a lone zero (collapsing back to a single-number return) is what reopens Attempt 2's whole failure mode one level up — a tuple base case is what lets every ancestor keep asking "which of my two states is better," all the way down.
- **Negative or zero values need no special-casing, unlike Problem 2's bend trick below.** Because the recurrence already offers `skip` as a live alternative at *every* node (never just at the root), a node with unprofitable descendants is naturally routed away from by the `max(rob,skip)` at its parent — there is no separate clamp to add. This is worth stating explicitly rather than assumed, because Problem 2 in this same file needs an explicit clamp for the analogous situation and it is easy to over-generalize "clamp non-positive contributions" as a rule that applies here too.

**Patterns surfaced:** P11 (alternating by depth parity is the tree-shaped instance of the same fixed-periodicity instinct already cataloged for linear House Robber — legal, but blind to the actual values, the same shape as always jumping farthest in Jump Game). P45 *(new, see below)* — a "children are unconstrained" DP state has to take the max over each child's own full set of states, not resolve to one state chosen by name.

---

## Beat 2 — Return-to-Parent vs. Contributed-Answer: Binary Tree Maximum Path Sum

Find the maximum sum of any path; the path need not pass through the root and need not use every node's children. ([LeetCode 124](https://leetcode.com/problems/binary-tree-maximum-path-sum/); [Diameter of Binary Tree — LeetCode 543](https://leetcode.com/problems/diameter-of-binary-tree/) is the identical shape with edges instead of values.)

**Attempt 1 — extend the "take or leave a branch" instinct from Problem 1 halfway, and use `max(gain(Left), 0)` only where it's convenient, forgetting the clamp entirely at the point where the child's return feeds the parent's *own* return value.** Concretely: clamp when updating `best`, but reuse the raw (unclamped) `gain(Left)`/`gain(Right)` when computing what to hand upward. It's an easy slip because the two lines look almost identical, and "a negative branch is bad" already feels handled once it's been written once.

```go
// WRONG: negative child gains are never floored at zero
func maxPathSumNoClamp(root *TreeNode) int {
    best := math.MinInt
    var gain func(*TreeNode) int
    gain = func(node *TreeNode) int {
        if node == nil {
            return 0
        }
        l := gain(node.Left)  // BUG: not max(..., 0)
        r := gain(node.Right) // BUG: not max(..., 0)
        best = max(best, node.Val+l+r)
        return node.Val + max(l, r)
    }
    gain(root)
    return best
}
```

Counterexample (verified against brute-force enumeration of every simple path in the tree): `root = 1`, with children `-2` and `-3` (both leaves). The only candidate paths are `{1}`, `{1,-2}`, `{1,-3}`, and the bend `{-2,1,-3}`; the true best is `1` (the root alone). The unclamped version instead reports `-2`: at the leaf `-2`, `best` is updated to `-2` before the root is even reached (`node.Val + l + r = -2 + 0 + 0`, since a leaf's `l`/`r` are structurally `0` regardless of the clamp), and by the time the root is processed, `1 + (-2) + (-3) = -4` doesn't beat the already-recorded `-2`, so the final answer stays at `-2` — worse than not taking any extra node at all. **Why it fails:** a child branch is optional — a path is always free to stop at the current node and not extend into a child at all — so any child contribution worse than "don't extend there" (i.e., negative) must be floored to `0` before it's used *anywhere*, not just at the one call site that happens to be checked. Clamping in one place and not the other doesn't halve the bug; it just moves it to whichever computation was left unclamped.

**What survives: `l, r := max(gain(Left),0), max(gain(Right),0)`, applied uniformly before either use** — the version the tutorial gives.

**Attempt 2 — with the clamp correctly in place everywhere, a second, more structural slip: return the *bend* value (`node.Val + l + r`, the thing just computed as a finished candidate) up to the parent, instead of the single-branch continuation (`node.Val + max(l, r)`).** This looks like a natural simplification once both quantities are already sitting in the same function: "the bend value is the best thing this subtree found — why compute a second, smaller number just to hand upward?" The tutorial's own framing ("what a node returns is not the same as the answer it contributes") is exactly the distinction this attempt collapses.

```go
// WRONG: hands the parent a value that already uses both children
func maxPathSumReturnBend(root *TreeNode) int {
    best := math.MinInt
    var gain func(*TreeNode) int
    gain = func(node *TreeNode) int {
        if node == nil {
            return 0
        }
        l := max(gain(node.Left), 0)
        r := max(gain(node.Right), 0)
        best = max(best, node.Val+l+r)
        return node.Val + l + r // BUG: should be node.Val + max(l, r)
    }
    gain(root)
    return best
}
```

Counterexample (verified): `root(1) -> A(2) -> {B(10), C(10)}` (`B`, `C` leaves). The true best path is `B - A - C`, bending at `A`: `10+2+10=22`. Tracing the buggy version: at `A`, `l=r=10`, `best` correctly updates to `22`, but `A` returns `2+10+10=22` upward instead of `2+max(10,10)=12`. At `root`, that inflated `22` is treated as a legitimate single continuation from `A`: `l = max(22,0) = 22`, and `best = max(22, 1+22+0) = 23`. The reported answer, `23`, corresponds to a shape with three segments meeting at `A` — `B`, `C`, *and* the edge up to `root` — which is not a simple path at all; no route through the tree actually visits nodes summing to `23`. **Why it fails:** a value handed to a parent has to remain a single, extendable strand — the node has already "spent" both of its open sides the moment it uses both children for the bend, so there is nothing left to offer upward. Returning the bend value anyway lets a parent silently attach a third branch onto a node that has none left to give, and the resulting "path" is an artifact of the bug, not a real route through the tree.

**Remaining implementation details:**

- **Diameter of Binary Tree is the exact same failure shape with `1 + max(l,r)` instead of `val + max(l,r)`, and `l+r` instead of `val+l+r`.** Both the no-clamp and the return-bend mistakes transplant identically (values are non-negative edge counts already, so the clamp attempt would have no observable effect there — worth noting as *why* Diameter's tutorial code has no clamp, rather than assuming the clamp was simply forgotten).
- **An all-negative tree needs no separate special case, and it's worth checking rather than assuming.** Verified: `root(-3) -> left(-2)` (leaf). At the leaf, `l=r=0` (nil children), so `best` updates to `-2+0+0=-2` using the leaf's own unclamped value — the clamp only ever caps what a *child's return* contributes to its *parent*, it never floors a node's own contribution to `best`. At the root, `l=max(-2,0)=0`, so `best` stays `-2` (`-3+0+0=-3` doesn't beat it). Final answer `-2`, matching brute force — the least-bad single node, found without any extra "if everything is negative" branch, because `best` starts at `math.MinInt` and is only ever raised by an actual node's own value.

**Patterns surfaced:** P46 *(new, see below)* — the return value handed to a parent and the value counted as a finished answer are different quantities that happen to share a formula only at a leaf; treating them as interchangeable is what turns a Y-shaped non-path into a false candidate. The no-clamp attempt is a fresh instance of the same "each branch is optional, and an option worse than not taking it must be floored" idea used for Problem 1's `skip` state, now applied to a return value that can genuinely go negative (unlike Problem 1's, since money never subtracts there).

---

## Beat 3 — Rerooting: Sum of Distances in Tree

For every node, the sum of distances to all other nodes, in `O(n)` total rather than `O(n²)` per-node re-runs. ([LeetCode 834](https://leetcode.com/problems/sum-of-distances-in-tree/).)

**Attempt 0 (the instinct the technique exists to avoid) — for each node, run a fresh BFS and sum the distances.** This is not a wrong-answer bug — it is exactly correct, verified identical to the accepted two-pass solution on every test tree — but it is the natural first reach, since "sum of distances from a node" is literally the definition of a single-source BFS, and the problem asks for that sum *n* times. The reason it doesn't survive is scale, not correctness: `n` independent BFS runs cost `O(n²)`, and this problem's constraints (`n` up to `3 × 10⁴` on LeetCode) make that too slow. The instructive part is *why* the faster solution isn't a small optimization of this one: a per-node BFS treats each of the `n` runs as unrelated, while the rerooting technique's entire premise is that consecutive roots (neighbors in the tree) share almost their whole distance table — only the two "sides" of the one edge between them actually change. Naming that shared structure explicitly is the creative step; without it, there is no way to see that an `O(1)` edit between adjacent roots is even possible.

**Attempt 1 — build the DFS as a plain traversal over the adjacency list, without excluding the edge back to the parent.** `edges` is undirected, so every node's neighbor list includes the direction it was just arrived from. Reusing the same "just DFS the adjacency list" habit from a graph that already carries a `visited` set (or, worse, no cycle-prevention at all, on the theory that "it's a tree, it can't have a cycle") walks straight back along the edge that was just crossed.

```go
// WRONG: no parent parameter, no visited set — walks back the way it came, forever
func postNoGuard(g [][]int, node int) {
    for _, ch := range g[node] {
        postNoGuard(g, ch) // BUG: revisits the parent on every call
    }
}
```

Verified on the smallest possible case, `edges = [[0,1]]`: `post(0)` visits neighbor `1`, which calls `post(1)`, whose only neighbor is `0`, which calls `post(0)` again — the recursion never reaches a base case and never terminates (confirmed: still recursing past 20 calls on a 2-node tree, where a correct traversal needs exactly 2). This is the tree-DP-specific version of the same idea the tutorial states directly ("this is the standard way to traverse an undirected tree without needing a separate `visited` set") — but stated as a *requirement*, not a convenience: an undirected adjacency list has no other signal for "don't go back," so either a `parent` parameter or an explicit `visited` set is required, not optional. **A subtlety worth naming:** a `parent`-only guard is correct *specifically because* the input is guaranteed to be a tree (`n` nodes, `n-1` edges, connected, no cycles) — the LeetCode constraint this problem relies on. If that guarantee didn't hold (an extra edge creating a genuine cycle not through the immediate parent), excluding only the parent would still walk into an infinite loop through the cycle; a general undirected-graph traversal needs a real `visited` set, and a tree's parent-exclusion is a cheaper special case of that, not a different mechanism.

**Attempt 2 — with the two-pass structure and the `parent`-guarded DFS both in place, get the `O(1)` reroot edit half right: `ans[child] = ans[parent] - count[child]`, and stop there.** Once the "nodes inside the moved subtree get one edge closer" half of the edit is derived (correctly — that's the `- count[child]` term), it's easy to treat it as the whole story: those are the only nodes that were *inside* the piece of the tree that moved, so it feels like they're the only ones affected.

```go
// WRONG: only debits the subtree that got closer, never credits the rest of the tree
func preIncomplete(g [][]int, count, ans []int, n, node, parent int) {
    for _, ch := range g[node] {
        if ch == parent {
            continue
        }
        ans[ch] = ans[node] - count[ch] // BUG: missing "+ (n - count[ch])"
        preIncomplete(g, count, ans, n, ch, node)
    }
}
```

Counterexample (verified, using the tutorial's own worked tree, `n=6`, `edges=[[0,1],[0,2],[2,3],[2,4],[2,5]]`, where `ans[0]=8` and `count[2]=4` are already independently confirmed by direct distance summation): the correct `ans[2] = 8 - 4 + 2 = 6` (also independently confirmed: `dist(2,0)+dist(2,1)+dist(2,3)+dist(2,4)+dist(2,5) = 1+2+1+1+1 = 6`). The incomplete edit gives `8 - 4 = 4` — and the error doesn't stay local to node `2`; it propagates through the rest of the `pre` pass, since every descendant's edit starts from its parent's (now wrong) total. Run against a brute-force BFS-from-every-node reference over the full array, the incomplete version reports `[8, 7, 4, 3, 3, 3]` where the correct output is `[8, 12, 6, 10, 10, 10]` — every entry except the untouched root is wrong. **Why it fails:** moving the root across one edge doesn't just change distances for the nodes that crossed into a "closer" relationship with the new root — it changes distances for *every other node in the tree* too, since each of them is now on the far side of that same edge and got exactly one step farther away. A single edge has exactly two sides; crediting only the side that got closer and ignoring the side that got farther edits half the tree and silently leaves the other half holding stale, pre-reroot distances.

**Remaining implementation details:**

- **The initial root (`0`) is an arbitrary, not a special, choice.** The `post`/`pre` pair works starting from any node — `0` is convenient only because a tree with `n ≥ 1` nodes is guaranteed to have it. Rerooting to node `2` first and then computing everyone else's answer relative to `2` would produce the identical final array; nothing in the derivation singles node `0` out.
- **`count[]` is computed once, during `post`, and is never recomputed during `pre`.** It doesn't need to be — a subtree's *size* doesn't change when the root moves elsewhere in the tree, only the *distances* to it do. Recomputing `count[]` per candidate root (rather than reusing the single `post` pass's values) would silently reintroduce the `O(n²)` cost the whole technique exists to avoid, without changing any individual answer.

**Patterns surfaced:** P47 *(new, see below)* — an edit across a single tree edge always has two sides (what moves closer, what moves farther); crediting only one silently assumes the other side of the tree doesn't exist. The no-guard traversal (Attempt 1) is the tree-specific instance of applying a graph-traversal habit (implicit or explicit cycle prevention) without re-deriving which guarantee of the input (here: "this is genuinely a tree") is what lets the cheaper `parent`-only version stand in for a full `visited` set — the same mechanical-template-without-its-precondition shape as P8, now on graph traversal instead of two pointers.

---

## New catalog entries

### P45 — "Free to choose" is a max over every state a child can be in, not one state chosen by name

**The instinct:** when a DP state means "this node isn't used, so its children carry no constraint from it," resolve each child by plugging in whichever single one of the child's own named states reads as the "normal"/primary one (its `rob`/`take`/`include` value), rather than the best of every state the child could legally end up in.
**Why it fails:** "no constraint from above" doesn't mean "must be in its primary state" — it means the child is free to be in whichever of its *own* states is best, which can be the non-primary one whenever the child's own descendants make that the better choice. Collapsing back to a single named branch reintroduces a constraint that was supposed to have just been lifted, and the corruption is invisible near the leaves (where the two states often coincide) and only shows up once a genuinely better alternate state exists further down.
**Seen in:** House Robber III (`decision-archaeology-dynamic-programming-tree.md`, Beat 1) — `skip(node) = rob(left) + rob(right)` instead of `max(rob(left),skip(left)) + max(rob(right),skip(right))`: on a chain `Root(5) -> D(1) -> A(1) -> {B(100), C(100)}`, the corrupted `skip(D)` (`1` instead of the correct `200`) silently propagates upward, and the final answer comes out `201` instead of the true optimum `205`.
**The tell:** whenever a state licenses "no constraint carries down," check that every place consuming a child's result takes the max/min over *all* of that child's listed states — not a single one selected by which name sounds like "the free choice."

### P46 — The value returned to a parent and the value counted as a finished answer are not the same number

**The instinct:** once a node has computed the best combination using both of its children (the "bend," a complete candidate), return that same combined value up to the parent too — it's the best thing the subtree produced, so reusing it as the return value feels like avoiding redundant work.
**Why it fails:** a value handed to a parent has to remain a single strand the parent can still extend — using both children at once already spends both of the node's open sides, leaving nothing free to attach to. Returning the bend value anyway lets the parent silently treat the node as if it still had a free branch on both sides, producing a shape where three segments meet at one node — not a simple path — and inflating the answer with a route nothing in the tree actually traces.
**Seen in:** Binary Tree Maximum Path Sum (`decision-archaeology-dynamic-programming-tree.md`, Beat 2) — returning `node.Val + left + right` instead of `node.Val + max(left, right)`: on `root(1) -> A(2) -> {B(10), C(10)}`, the correct best path (`B-A-C`, bending at `A`) is `22`; letting `A`'s bend value propagate up lets the root attach a third branch onto `A`, reporting `23` for a shape no simple path can trace.
**The tell:** at any node computing a "best if it bends here" DP, ask two separate questions — "what's the best finished answer that could end at this node?" (uses everything available, never leaves the function) and "what's the best thing this node can still offer upward?" (must leave exactly one side free) — and keep two variables, never collapse them into one.

### P47 — An edit across a single tree edge has two sides; crediting only one leaves the other half of the tree stale

**The instinct:** having correctly identified that moving the root across an edge makes every node *inside* the crossed-into subtree one step closer, apply only that correction — those are the nodes that were physically inside the piece of the tree that moved, so it's easy to treat them as the only ones affected.
**Why it fails:** a rooted-tree total answer for a node is a sum over *every other node in the tree*, not just the ones in one subtree — moving the root across an edge also makes every node **outside** that subtree exactly one step farther away, since they're now on the far side of the same edge relative to the new root. Applying only the "got closer" correction and skipping the "got farther" one edits a minority of the tree and silently leaves the majority holding pre-reroot distances.
**Seen in:** Sum of Distances in Tree (`decision-archaeology-dynamic-programming-tree.md`, Beat 3) — `ans[child] = ans[parent] - count[child]`, omitting `+ (n - count[child])`: on the worked example (`n=6`, `count[2]=4`, `ans[0]=8`), the correct edit gives `8 - 4 + 2 = 6` (independently confirmed by direct distance summation), the incomplete edit gives `4`, and the error propagates through every descendant of the mis-edited node — a brute-force check reports `[8,7,4,3,3,3]` against the true `[8,12,6,10,10,10]`.
**The tell:** whenever an edge move is described as "everyone in this piece gets one step closer," immediately ask what happens to everyone *not* in that piece — a single cut edge always has exactly two sides, and any total that edits only one of them has quietly assumed the other side is empty.

---

More patterns get added here as `decision-archaeology.md`, `decision-archaeology-monotonic-stack-queue.md`, `decision-archaeology-binary-search.md`, `decision-archaeology-sliding-window.md`, `decision-archaeology-dynamic-programming-1d.md`, `decision-archaeology-two-pointers.md`, `decision-archaeology-graphs.md`, `stack-queue-decision-archaeology.md`, `decision-archaeology-dynamic-programming-lis.md`, `decision-archaeology-dynamic-programming-subsequences.md`, `decision-archaeology-dynamic-programming-stocks.md`, `decision-archaeology-priority-queue.md`, `decision-archaeology-dynamic-programming-tree.md`, and companion decision-audit notes (e.g. `interval-scheduling-decision-audit.md`, `binary-search-decision-audit.md`) grow to cover more of the tutorial notes. When a new problem's wrong turn doesn't fit any entry above, that's the signal to write `P48`.
