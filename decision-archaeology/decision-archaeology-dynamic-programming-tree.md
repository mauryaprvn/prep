# Decision Archaeology: Dynamic Programming — Tree DP

Companion to `dynamic-programming/11-tree.md` (House Robber III, Binary Tree Maximum Path Sum, Diameter of Binary Tree, and Sum of Distances in Tree / rerooting). That note teaches the accepted recurrence for each problem. This note plays the candidate arriving there: the first instinct, why it reads as a reasonable move, the verified input that breaks it, and what's left standing once the wrong turns are ruled out. Same method as `decision-archaeology.md`, `decision-archaeology-dynamic-programming-1d.md`, and `decision-archaeology-dynamic-programming-grids.md`; same shared catalog in `pitfall-patterns.md`.

Tree DP replaces a linear or grid index with a post-order DFS, so most of the array-DP forks (fill order, sentinel identity, state shape) reappear here wearing a recursion instead of a loop. Every counterexample below was traced against actual code (transcribed faithfully from the Go recurrences into Python) and cross-checked against a brute-force or independently-correct reference; the trace tables are given inline so the arithmetic can be re-verified without re-running anything.

## 0. How Each Dissection Works

For every problem:

1. State it the way the tutorial does, and name which piece of `11-tree.md`'s translation checklist (state shape, base case, what a node hands its parent) is being varied.
2. Play the candidate — write the version that looks like the most natural reading of the recurrence, or a natural over-application of a lesson from the *previous* problem in this same family, and say why it's tempting.
3. Break it with a concrete, verified counterexample: the input, the trace, the wrong answer, and the true answer confirmed independently.
4. Repeat with the next instinct until the accepted recurrence is the only thing left standing.
5. Once the recurrence is right, stress-test the *implementation* — base cases, sentinel identity, and domain assumptions the problem's own constraints happen to guarantee.
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`.

---

## Beat 1 — Two States Per Node: House Robber III

A binary tree of house values; you cannot rob two directly connected houses. Maximize the loot. ([LeetCode 337](https://leetcode.com/problems/house-robber-iii/).)

**Attempt 1 — reach directly into the grandchildren, no memoization.** The rule "rob a node ⇒ skip its children" reads most literally as: either take this node plus whatever its *grandchildren* can offer, or skip this node and take whatever its *children* can offer.

```go
func robNaive(node *TreeNode) int {
	if node == nil {
		return 0
	}
	robTotal := node.Val
	if node.Left != nil {
		robTotal += robNaive(node.Left.Left) + robNaive(node.Left.Right)
	}
	if node.Right != nil {
		robTotal += robNaive(node.Right.Left) + robNaive(node.Right.Right)
	}
	skipTotal := robNaive(node.Left) + robNaive(node.Right)
	return max(robTotal, skipTotal)
}
```

This is not a wrong idea — it computes the right number — but it's worth dissecting anyway, for two reasons that have nothing to do with correctness. First, it recomputes every subtree's answer from scratch at every ancestor, the same exponential blowup an unmemoized Fibonacci hits, since `robNaive(node.Left)` and the grandchild calls both redo work `robNaive(node.Left)`'s own children already did one level up. Second, every one of the four grandchild accesses needs its own nil guard (`node.Left != nil` gates *two* calls, `node.Left.Left` and `node.Left.Right`, and forgetting either one panics on a tree where `node.Left` exists but has no children, a shape that is not an edge case, it's the ordinary shape of a leaf's parent). Neither problem is a logic bug; both are reasons to look for a different shape before this recurrence gets memoized as-is.

**Attempt 2 — memoize a single value per node, and combine children's memoized values for the rob branch too.** Once the exponential blowup is the visible problem, memoizing by node identity looks like the fix, and once there's a `best(node)` function returning one number, it's natural to simplify `robTotal` down to `node.Val + best(left) + best(right)` — the same shape the `skipTotal` line already uses, on the theory that `best(child)` already accounts for everything worth knowing about that subtree, robbed or not.

```go
memo := map[*TreeNode]int{}
var best func(*TreeNode) int
best = func(node *TreeNode) int {
	if node == nil {
		return 0
	}
	if v, ok := memo[node]; ok {
		return v
	}
	bl, br := best(node.Left), best(node.Right)
	robTotal := node.Val + bl + br // BUG: bl/br might already include robbing node.Left or node.Right
	skipTotal := bl + br
	memo[node] = max(robTotal, skipTotal)
	return memo[node]
}
```

Counterexample (verified): `root = 5`, both children leaves valued `10`. The true optimum skips the root and takes both leaves: `20`. Tracing the buggy version: each leaf has no children, so `best(leaf) = max(10+0+0, 0+0) = 10` — a leaf's memoized value is exactly "rob this leaf." At the root, `bl = br = 10`, so `robTotal = 5 + 10 + 10 = 25`, and `skipTotal = 10 + 10 = 20`; the function returns `max(25, 20) = 25`. **`25` is not achievable by any legal selection** — it requires robbing the root *and* crediting both leaves' "best" value, which for each leaf came from robbing that leaf, and a leaf is directly connected to the root. **Why it fails:** `best(child)` conflates two different subtree values (its own `rob` and `skip`) into one number, and the collapsed number doesn't say which one it came from. The `robTotal` line specifically needs the *skip* value of each child (loot available with the child left alone), not "whichever of rob/skip happened to be larger for that child" — the same shape as sorting away the index in Container With Most Water: the collapse throws away exactly the one bit `robTotal` needs to stay legal.

**What survives: return a `(rob, skip)` pair per node**, the tutorial's accepted solution, so the parent can read the one value it needs without ever guessing which branch a collapsed number came from:

```go
func rob(root *TreeNode) int {
	var dfs func(*TreeNode) (int, int) // (rob this node, skip this node)
	dfs = func(node *TreeNode) (int, int) {
		if node == nil {
			return 0, 0
		}
		lr, ls := dfs(node.Left)
		rr, rs := dfs(node.Right)
		robThis := node.Val + ls + rs         // rob node -> children must be skipped
		skipThis := max(lr, ls) + max(rr, rs) // skip node -> children pick their best
		return robThis, skipThis
	}
	r, s := dfs(root)
	return max(r, s)
}
```

**Remaining implementation details:**

- **The nil base case `(0, 0)` is a safe additive identity here, unlike a `min`-based DP's sentinel.** Both components are added into a sum, never compared against a running minimum, so `0` costs nothing to fold in regardless of what the rest of the tree looks like. Contrast this with Minimum Path Sum's `dp[i][j] = grid[i][j] + min(up, left)` (`decision-archaeology-dynamic-programming-grids.md`, Beat 3), where a missing edge defaulting to `0` instead of `+∞` fabricates a free path segment — the sentinel there has to be the identity for `min`, not for `+`. House Robber III never has this fork: both branches only ever add.
- **Negative house values don't need a domain caveat, verified.** A lone node valued `-5` returns `rob=-5, skip=0`, and the top-level `max` correctly declines to rob it (`0`). A root of `-5` with two leaf `10`s still returns `20`. Unlike a running-frontier greedy whose safety can depend on values staying non-negative (`pitfall-patterns.md`, P6), this recurrence never accumulates a value it can't also choose not to use — every node's contribution is gated by an explicit `max`, not carried forward unconditionally, so sign never has anywhere to hide.

**Patterns surfaced:** P2 (collapsing `(rob, skip)` into one memoized number erases exactly the bit `robTotal` needs — which branch produced the child's best value — the same shape as sorting away Container With Most Water's index or collapsing Constrained Subsequence Sum's last-chosen index).

---

## Beat 2 — Return-to-Parent Is Not Contributed-Answer: Max Path Sum and Diameter

Find the maximum sum of any node-to-node path in a binary tree; a path need not pass through the root and need not be a straight line down. ([LeetCode 124](https://leetcode.com/problems/binary-tree-maximum-path-sum/).)

The tutorial's own accepted solution introduces something new: what a node *returns* to its parent (`node.Val + max(left, right)`, a value that can still be extended upward) and what it *contributes to the global answer* (`node.Val + left + right`, the bend, a value that cannot). Two separate forks live in this one function, and both are worth dissecting because a candidate who gets the "bend" idea right can still get either fork wrong.

**Fork A — the global-best sentinel.** `best := 0` reads as "no path found yet," the same natural-language instinct `pitfall-patterns.md`'s P46 already names for a greedy frontier and a partition-DP cut count.

Counterexample (verified): `root = -3`, left child `-2` (single-branch, no right child). The only two candidate paths are `{-3}` and `{-2}`, so the true answer is `-2`. Seeding `best := 0`: at the leaf `-2`, `l = r = 0` (no children), so the bend candidate is `-2 + 0 + 0 = -2`, which loses to the sentinel `0` and `best` stays `0`; the leaf returns `-2 + max(0,0) = -2` upward. At the root, `l = max(-2, 0) = 0` (the negative gain gets clamped away here too), `r = 0`, so the bend candidate is `-3 + 0 + 0 = -3`, again loses to `0`. Final answer: `0`, a path sum that no actual path in this tree produces — the empty selection isn't a legal path, and every real path here is negative. Seeding `best := math.MinInt` instead correctly surfaces `-2`. **Why it fails:** `0` is not the identity element for "the best of at least one real candidate" when every real candidate can be negative; it's a value that happens to look like "nothing yet" in English. Same shape, same fix, as `math.MinInt` in Non-overlapping Intervals' `end` sentinel.

**Fork B — returning the bend instead of the one-sided contribution.** Once the "clamp negative gains to zero" idea is in place, it's tempting to let the function return the same expression it just used to update `best`, on the theory that "the best path found here" is one coherent number worth handing up: `return node.Val + l + r` instead of `return node.Val + max(l, r)`.

Counterexample (verified): a node `B` with `Val = 20` and two leaves `15` and `7`, given a parent `root = 100` with no other children. The true best path is `15 → 20 → 100`, summing to `135` (confirmed by brute-force enumeration over every simple path in the tree). Tracing the buggy version: at `B`, `l = 15, r = 7`, `best` updates to `max(best, 20+15+7) = 42`, and the function **returns the bend value, `42`**, up to the root instead of the correct one-sided `20 + max(15,7) = 35`. At the root, `l = max(42, 0) = 42` (the inflated value survives the clamp, since it's positive), so the bend candidate there is `100 + 42 + 0 = 142`. `best` becomes `142` — a number no real path produces. Reaching it would require using both of `B`'s children *and* `B`'s edge to the root at the same time, a three-way junction at `B` that no simple path can pass through. **Why it fails:** the bend total already spends both of a node's child-edges to build one finished path through that node; handing that number to the parent invites the parent to spend a *third* edge (the one to this node) on the same node. The bug is invisible at a leaf, where both children are absent and `max(left, right)` and `left + right` both evaluate to the same thing (the leaf's own value plus nothing), and only shows up once a node with two live children also has a live parent to extend into — exactly `B`'s position here, and exactly why the tutorial's own two worked examples (a two-level tree, and a tree where the winning path never reaches the root) don't happen to exercise it.

**What survives — the tutorial's accepted solution:**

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

**Why Diameter of Binary Tree needs neither fix, and that's worth stating rather than assuming.** Diameter counts edges on the longest path, and `height(node) = 1 + max(left, right)` can never be negative — a height is a count, not a value that can go below its own base case of `0`. So the sentinel `best := 0` is exactly correct here (an empty diameter, zero edges, is a legitimate base answer, unlike Max Path Sum's "at least one node" requirement), and the `max(left, right)` clamp in the return line was never guarding against a negative height in the first place, it's guarding against nothing — heights are non-negative by construction. Porting Max Path Sum's `math.MinInt` sentinel into Diameter would still be correct (an unreachable floor is a harmless overcautious floor), but porting Diameter's `best := 0` into Max Path Sum is the exact bug in Fork A. The two problems look identical in shape (same bend/return split) and differ in exactly one thing: whether the quantity being maximized can be negative.

**Patterns surfaced:** P46 (Max Path Sum's `best := 0`, a third tutorial family confirming the same sentinel-identity shape as Non-overlapping Intervals and Palindrome Partitioning II), and:

### P54 — A node's return-to-parent must stay extendable; substituting the value already finished as an answer promotes the node to a junction no real path can pass through

**The instinct:** once a node's value is used both to update a global "best so far" and to hand a number up to the caller, and both computations reference the same `l`, `r`, and `node.Val`, assume one expression can serve both purposes — especially once the leaf case, where the two expressions happen to agree, has already been checked and looks right.
**Why it fails:** the value contributed to the global answer already spends every edge a finished path through this node is allowed to use (both children, in a binary tree). Returning that same value up to the parent invites the parent to spend one more edge, the one connecting to this node, on a node that has already used its full budget — asking a path to pass through the node from three directions at once, which is not a path. The bug is invisible at a leaf (no children means `max(left, right)` and `left + right` are both "nothing," so the two expressions coincide) and only shows up once a node with two live children also sits underneath a live parent.
**Seen in:** Binary Tree Maximum Path Sum (`decision-archaeology-dynamic-programming-tree.md`, Beat 2) — returning `node.Val + l + r` instead of `node.Val + max(l, r)`: on `root = 100` with one child `B = 20` whose own two leaves are `15` and `7`, the correct algorithm reports `135` (the real path `15 → 20 → 100`, confirmed by brute force); returning `B`'s bend value (`42`) up to the root lets the root's own bend calculation compute `100 + 42 + 0 = 142`, a sum that would require using both of `B`'s children and `B`'s parent edge simultaneously.
**The tell:** for any function computing two different things from the same local variables (a value contributed to a global answer, and a value handed to a caller for further use), write out in one phrase what each one is allowed to do next. If the "handed up" value is supposed to still be extendable and the "contributed" value is supposed to already be finished, check a node with two live children under a live parent, not just a leaf, before trusting that one expression serves both. (One instance so far; general enough — any tree DP that separately tracks "answer so far" and "value to propagate," including Longest Univalue Path and Longest Path With Same Value on a general tree, is a candidate — to expect a second sighting rather than fold it into an existing entry.)

---

## Beat 3 — Rerooting: Sum of Distances in Tree

For every node, return the sum of distances to all other nodes, in `O(n)` total rather than `O(n)` per node. ([LeetCode 834](https://leetcode.com/problems/sum-of-distances-in-tree/).)

The setup itself hides a fork: `edges` is an undirected list, not a rooted tree, and it is not guaranteed to already read as `[parent, child]` pairs in traversal order.

**Fork A — build the adjacency list from `edges` in the direction given, without adding the reverse.** The worked example in `11-tree.md`, `edges = [[0,1],[0,2],[2,3],[2,4],[2,5]]`, happens to already list every pair as `[parent, child]` relative to a DFS rooted at `0`. A candidate who builds `g[e[0]] = append(g[e[0]], e[1])` and stops there gets the right answer on that exact input, which is exactly what makes the omission easy to miss.

Counterexample (verified): the same tree, same edges, listed the other way around — `edges = [[1,0],[2,0],[3,2],[4,2],[5,2]]` (an equally valid undirected description of the identical tree). Building the adjacency list in the given direction only: `g[0]` ends up empty (nothing lists `0` as its *first* element), so `post(0, -1)` visits node `0` and stops — every other node is unreachable from the traversal's root. The function returns `[0, 0, 0, 0, 0, 0]`. The true answer, confirmed by a brute-force BFS from every node, is `[8, 12, 6, 10, 10, 10]`, identical to the first edge ordering, since it's the same tree. **Why it fails:** an edge list only "reads" as parent-to-child if you assume the input was handed to you pre-rooted, which the problem statement never promises — it promises a set of undirected connections. The fix (`g[e[0]] = append(..., e[1]); g[e[1]] = append(..., e[0])`) is the same one-line correction as failing to check whether an assumed input property (sortedness, distinctness, direction) is actually guaranteed, and it fails *silently*: `0` is a completely plausible-looking distance sum for an isolated node, not a crash.

**Fork B — the reroot delta, once the two-pass structure is right.** The hard-won formula, moving the root from a node to one of its children `ch`, is `ans[ch] = ans[node] - count[ch] + (n - count[ch])`: the `count[ch]` nodes inside the child's own subtree each get one edge closer, and the `n - count[ch]` nodes outside it each get one edge farther. Two independent slips reproduce a wrong-but-plausible number here rather than a crash, and both are worth naming because they're easy to swap by accident when typing the line from memory:

```go
// WRONG (sign flip): swaps which term is added and which is subtracted
ans[ch] = ans[node] + count[ch] - (n - count[ch])

// WRONG (wrong node's count): uses the parent's own subtree size instead of the child's
ans[ch] = ans[node] - count[node] + (n - count[node])
```

Counterexample (verified), same six-node tree, `ans[0] = 8` from the first pass, moving the root to node `2` (`count[2] = 4`, `n = 6`, true `ans[2] = 6`): the sign-flip version computes `8 + 4 - 2 = 10`; the wrong-node-count version uses `count[0] = n = 6` in place of `count[2]`, computing `8 - 6 + (6-6) = 2`. Both are wrong, and both are wrong in different, equally plausible-looking ways — neither overflows, panics, or produces a negative number that would flag itself. **Why they fail:** the shift has to be priced from the one edge actually being crossed (parent `node` to child `ch`), which is exactly `count[ch]` nodes moving closer and `n - count[ch]` moving farther. Swapping the sign is the same "flip a direction without re-deriving what the flipped state now means" shape as sorting Non-overlapping Intervals by end descending while leaving the take-condition unchanged; swapping which node's `count` gets read is a reminder that the formula's own two aggregates, `ans[node]` (the mover's *old* total) and `count[ch]` (the *destination's* subtree size), are anchored to two different nodes on purpose, not interchangeable stand-ins for "some count nearby."

**What survives — build the adjacency list both ways, then gather subtree packages before editing them one edge at a time:**

```go
func sumOfDistancesInTree(n int, edges [][]int) []int {
	g := make([][]int, n)
	for _, e := range edges {
		g[e[0]] = append(g[e[0]], e[1])
		g[e[1]] = append(g[e[1]], e[0]) // undirected: both directions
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
			ans[ch] = ans[node] - count[ch] + (n - count[ch]) // count[ch]: the mover's destination, not its own count[node]
			pre(ch, node)
		}
	}
	pre(0, -1)
	return ans
}
```

**Remaining implementation details:**

- **The formula silently assumes unit edge weight.** `- count[ch] + (n - count[ch])` prices every node crossing the moved edge at exactly `±1`. A weighted variant (each edge has its own length `w`) needs `- w*count[ch] + w*(n - count[ch])`; reusing the unit-weight line on a weighted tree compiles, runs, and returns a number for every node, none of them right unless every edge happens to weigh `1`. Say this rather than assuming the next tree problem that looks like this one shares the assumption.
- **`count[]` from the first pass never gets recomputed relative to the new root, and doesn't need to.** It's tempting to think a subtree size should be "re-rooted" the same way `ans[]` is; it shouldn't be. `count[ch]` — how many nodes sit on the far side of the one edge between `node` and `ch` — is a property of the edge itself, unchanged no matter which node the rest of the algorithm currently calls the root. Only `ans[]`, the thing being asked for, needs the per-edge edit.

**Patterns surfaced:** P6 (Fork A: assuming an undirected edge list already carries a parent-to-child direction is the structural-domain-assumption shape, next to Redundant Connection's "the network is one connected component" and Critical Connections' unstated no-repeated-edges guarantee), P3 (Fork B's sign flip: reversing which term is added and which is subtracted without re-deriving what each one prices, the same half-reversal shape as a flipped sort direction left paired with an unflipped take-condition).

---

## New catalog entries recap

`P54` is introduced in Beat 2 above and is cited in `pitfall-patterns.md`.

More patterns get added here, and to `pitfall-patterns.md`, as this note and the rest of the `decision-archaeology*` series grow to cover more of the tutorial notes. When a new problem's wrong turn doesn't fit any entry in the catalog, that's the signal to write `P55`.
