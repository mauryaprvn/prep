# Decision Archaeology: Binary Tree

Companion to `binary-tree-recreated.md`. That note teaches each tree pattern as a tweak on a single postorder or preorder skeleton: a scalar return becomes a tuple, a scalar carried down becomes a backtracked map, a downward-only walk grows parent links so it can go up. This note plays the candidate arriving there: the first version that looks like a defensible reading of the tweak, the verified input that breaks it, and what's left once the wrong turns are ruled out. Same method as `decision-archaeology.md`, `decision-archaeology-hashing.md`, `decision-archaeology-dynamic-programming-tree.md`, and the rest of the series; same shared catalog in `pitfall-patterns.md`. It does not re-dissect Diameter of Binary Tree, Max Path Sum, or House Robber III — `decision-archaeology-dynamic-programming-tree.md` already covers those three in full — and instead picks the tutorial's other variations: the tri-state greedy in Variation 6, the prefix-plus-map fork in Preorder Variation 3, the split-detection fork in Break-The-Downward-Only-Rule Variation 1, and the canonical-id fork in Variation 7.

## 0. How Each Dissection Works

For every problem:

1. State it the way an interviewer would, and name which variation of `binary-tree-recreated.md`'s postorder/preorder skeleton it uses.
2. Play the candidate: write the version that looks like the most natural reading of the tweak, and say why it's tempting.
3. Break it with a concrete, verified counterexample: the input, the trace, the wrong answer, and the true answer confirmed independently (against a brute force or a hand-checked case analysis).
4. Repeat until the accepted solution is the only thing left standing.
5. Stress-test the surviving implementation against the assumption it never states out loud.
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`.

Every counterexample below was traced against actual Go code (the snippets shown are runnable, not pseudocode) and cross-checked against a brute force or an independently hand-verified case.

---

## Beat 1 — An Absent Child Must Default To "Already Satisfied," Not "Still Needs Work"

### Binary Tree Cameras ([LeetCode 968](https://leetcode.com/problems/binary-tree-cameras/))

Each node can hold a camera that covers itself, its parent, and its children. Place the minimum number of cameras so every node is covered.

`binary-tree-recreated.md`'s Variation 6 gives the tri-state postorder return (`needsCover`, `hasCamera`, `covered`) and states the nil base case as `covered`, without dwelling on why that specific value was chosen over the other two options.

**Attempt 1 — nil means "nothing has been checked here yet," so it should read as `needsCover`.** Every other postorder base case in this tutorial's family starts from the "weakest" or "least informative" state (height `0`, `rob`/`skip` both `0`), and `needsCover` reads as the tri-state equivalent of "we don't know anything about this position, assume the worst." A candidate who has just learned the three-state shape and hasn't yet reasoned about what each state *commits the parent to* can plausibly reach for this.

```go
// WRONG: an absent child is treated as if it still needs a camera
dfs = func(node *TreeNode) int {
	if node == nil {
		return needsCover
	}
	l := dfs(node.Left)
	r := dfs(node.Right)
	if l == needsCover || r == needsCover {
		cameras++
		return hasCamera
	}
	if l == hasCamera || r == hasCamera {
		return covered
	}
	return needsCover
}
```

Counterexample (verified): a root with two leaf children, no grandchildren. The true optimum is `1` (a single camera at the root covers the root and both leaves; no case analysis over this three-node tree finds a cheaper arrangement). Tracing the buggy version: at each leaf, both children are nil, so `l = r = needsCover` (the bug) — the leaf's own check `l == needsCover` fires immediately, so **every leaf is credited with its own camera** (`cameras` becomes `2`, one per leaf), and each leaf returns `hasCamera`. At the root, `l = r = hasCamera`, so the root returns `covered` and never contributes a camera of its own. Final count: `2`. The correct trace (nil → `covered`) instead lets both leaves return `needsCover` on their own merits (no children *at all* to check, not "a child that needs coverage"), which forces the *root* — not the leaves — to hold the one camera that covers all three nodes at once.

**Why it fails:** `needsCover` is not a neutral "no information" value; it is an active demand that immediately forces whichever node reads it to spend a camera right there, one level too early. A camera one level higher in the tree usually covers strictly more nodes (a parent's camera reaches every child; a child's camera does not reach its siblings), so crediting need to a node one level too low can never be cheaper and is, as here, strictly worse. `covered` is the correct default precisely because it commits the algorithm to nothing: an absent child imposes no requirement on its (non-existent) parent, which is the only claim that's actually true about a position with no node in it.

**What works: nil returns `covered`**, exactly as `binary-tree-recreated.md` states, so a real leaf — whose two children are both absent — reads as `needsCover` from having *no help available*, not from a fabricated demand:

```go
func minCameraCover(root *TreeNode) int {
	const needsCover, hasCamera, covered = 0, 1, 2
	cameras := 0
	var dfs func(*TreeNode) int
	dfs = func(node *TreeNode) int {
		if node == nil {
			return covered
		}
		l := dfs(node.Left)
		r := dfs(node.Right)
		if l == needsCover || r == needsCover {
			cameras++
			return hasCamera
		}
		if l == hasCamera || r == hasCamera {
			return covered
		}
		return needsCover
	}
	if dfs(root) == needsCover {
		cameras++
	}
	return cameras
}
```

**Remaining implementation details:**

- **The top-level `if dfs(root) == needsCover { cameras++ }` check is not redundant, verified.** A single-node tree (root only, no children) has both children absent (`covered`), so the root itself computes `needsCover` and returns it — nothing inside `dfs` ever converts that into a camera, because no parent call exists to read it. Dropping the top-level check reports `0` cameras for a lone, uncovered node instead of the correct `1`.
- **The three states are ordered by how much they cost the parent to ignore, and the checks read them in that order on purpose.** `needsCover` from either child forces an immediate camera (most expensive to ignore); only once neither child needs one does the code check for a free ride off an already-placed camera (`hasCamera`); only if neither applies does the node fall through to `needsCover` itself. Reordering the checks (testing `hasCamera` before `needsCover`) never changes the *arithmetic* here, since the branches are mutually exclusive on any single evaluation, but it is the same "which check runs first" fragility as P48 the moment a future variant of this tri-state shape adds a fourth state or a state that isn't mutually exclusive with the others.

**Patterns surfaced:** P55 (new — see below).

### P55 — An absent branch's default state must be the one the algorithm can ignore for free, not the one that forces an action

**The instinct:** when a postorder function's base case needs "no information yet," reach for whichever named state reads like the natural-language null — "nothing has happened" sounds like it should map to the state that *triggers* work (`needsCover`, `unvisited`, `pending`) rather than the state that requires none.
**Why it fails:** in a greedy or constraint-propagation tree DP, the states aren't just labels, they're commitments: some state read by a parent obligates that parent to act immediately (spend a resource, fail a check), and some state costs the parent nothing. An absent child is a *true absence of any constraint* — it should default to whichever state the algorithm already treats as "nothing to do here," because that is the only description of a non-existent node that isn't a fabrication. Defaulting instead to the state that forces action manufactures an obligation for a node that isn't there, and whichever real node reads that fabricated signal ends up spending a resource one level lower in the tree than it needed to.
**Seen in:** Binary Tree Cameras (`decision-archaeology-binary-tree.md`, Beat 1) — nil returning `needsCover` instead of `covered`: on a root with two leaf children, the correct algorithm places `1` camera (at the root, covering all three nodes); crediting `needsCover` to nil forces both leaves to independently "need" a camera before the root is ever consulted, reporting `2`.
**The tell:** for every named state in a tri-state (or larger) postorder return, ask "if a parent reads this value and does nothing else, what does it cost?" The state assigned to an absent child must be the one whose answer is "nothing" — not the one that reads most naturally as a null in English.

---

## Beat 2 — A Backtracked Map Is A Stack, Not A Running Total

### Path Sum III ([LeetCode 437](https://leetcode.com/problems/path-sum-iii/))

Count the downward (parent-to-child direction, any start, any end) paths whose values sum to `target`.

`binary-tree-recreated.md`'s Preorder Variation 3 gets the recurrence right — carry a running prefix, look up `count[prefix-target]`, then `count[prefix]++` — and its diff explicitly shows a paired `count[prefix]--` after the recursive calls. The tutorial's own "Common Pitfalls" section already names forgetting that decrement as a mistake; this beat verifies exactly what goes wrong and by how much, on a tree small enough to trace by hand.

**Attempt 1 — carry the prefix-sum map like Subarray Sum Equals K's array map (`decision-archaeology-hashing.md`, Beat 3), without the backtrack.** The recurrence looks identical to the array version once the tree is framed as "one root-to-node path per node" — same seed (`{0:1}`), same probe-then-increment order. Nothing about the array version ever needed to *remove* an entry (a linear scan only ever moves forward), so carrying that shape over, increment on the way in and nothing on the way out, reads as a faithful port rather than an omission.

```go
// WRONG: the map is never popped, so a finished branch's prefixes
// stay visible to every subtree visited afterward
func pathSumBuggy(root *TreeNode, target int) int {
	count := map[int]int{0: 1}
	ans := 0
	var dfs func(node *TreeNode, prefix int)
	dfs = func(node *TreeNode, prefix int) {
		if node == nil {
			return
		}
		prefix += node.Val
		ans += count[prefix-target]
		count[prefix]++
		dfs(node.Left, prefix)
		dfs(node.Right, prefix)
	}
	dfs(root, 0)
	return ans
}
```

Counterexample (verified against a brute-force enumeration of every downward path): `root = 0`, left child `L = 3`, right child `R = 3` (two independent leaves, both under the root, neither an ancestor of the other), `target = 0`. The only downward path that actually sums to `0` is the single-node path `{root}` — `{root,L}` and `{L}` alone sum to `3`, `{root,R}` and `{R}` alone sum to `3`; the true count is `1`. Trace: `count = {0:1}`. At `root`, `prefix = 0`; `ans += count[0-0] = count[0] = 1` (this is the real match — the path `{root}` itself); `count[0]++ → {0:2}`. Descend into `L`: `prefix = 3`; `ans += count[3-0] = count[3] = 0` (nothing recorded yet); `count[3]++ → {0:2, 3:1}` — **and this entry is never removed**. Return to `root`, descend into `R`: `prefix = 3` again; `ans += count[3-0] = count[3]`, but `count[3]` is still `1`, the leftover from `L`'s visit, so `ans` gains a second, phantom point, becoming `2`. **Why it fails:** the query at `R` is asking "does any *ancestor* of `R` have prefix `3`, so that the segment from just below it down to `R` sums to `target`?" `L` is not an ancestor of `R` — they're siblings — but the un-popped map answers as if `L`'s prefix were still on the path leading to `R`. The map has to mean "prefixes of nodes currently on the stack above me," and only an explicit pop on the way back out of a subtree keeps that meaning true once the DFS returns to try a different branch.

**What works: pop the entry on the way back up**, restoring the map to exactly the ancestor chain of whichever node is visited next:

```go
func pathSum(root *TreeNode, target int) int {
	count := map[int]int{0: 1}
	ans := 0
	var dfs func(node *TreeNode, prefix int)
	dfs = func(node *TreeNode, prefix int) {
		if node == nil {
			return
		}
		prefix += node.Val
		ans += count[prefix-target]
		count[prefix]++
		dfs(node.Left, prefix)
		dfs(node.Right, prefix)
		count[prefix]-- // backtrack: this prefix is not visible to siblings
	}
	dfs(root, 0)
	return ans
}
```

Re-tracing the same tree with the fix: after `L`'s visit, `count[3]` is decremented back to `0` before `R` is ever visited, so `R`'s probe correctly finds `count[3] = 0` and `ans` stays at the true value, `1`.

**Remaining implementation details:**

- **The bug is invisible on a tree with no siblings, verified as the reason it survives a quick self-check.** A single root-to-leaf chain (no branching at all) never needs the popped entry, because nothing is ever visited "after" a subtree finishes — the DFS just keeps going deeper. The leak only shows up once a node has two children whose prefixes can collide, which is exactly why a candidate who tests on a skewed tree (or on the tutorial's own worked examples, if they happen to avoid a colliding prefix) can walk away believing the un-popped version works.
- **The seed `count[0] = 1`, unaffected by this bug, still has to be there for a different reason.** It represents "the empty prefix, before any node," and is what lets a path starting at the root itself register a match; it is popped by nothing, because it doesn't belong to any one subtree — it's shared context for the whole traversal, not a per-branch entry.

**Patterns surfaced:** P24 (new instance — the map entry for a finished subtree's prefix is exactly the "active state" that has to transition back on every exit path, the same shape as a graph-coloring `GRAY` mark or a visited-cell marker left set after a search backtracks; here the state lives in a map value's count instead of a per-node color or a board cell, and the contamination is silent because the leaked entry looks like an ordinary, plausible prefix rather than an obviously wrong flag).

---

## Beat 3 — A Split-Detection Fork Needs Proof, Not A Presence Check, Once Existence Isn't Guaranteed

### Lowest Common Ancestor of a Binary Tree ([LeetCode 236](https://leetcode.com/problems/lowest-common-ancestor-of-a-binary-tree/))

Given `p` and `q`, return their lowest common ancestor. The classic version guarantees both nodes are present in the tree; this beat asks what happens the moment a caller reuses that same code where the guarantee no longer holds — a realistic slip, since LCA II (LeetCode 1644) changes nothing about the function signature, only the guarantee.

`binary-tree-recreated.md`'s own text already flags this in prose ("This is mostly postorder... justified *only* by the 'both present' guarantee... If a node may be missing, the early return is unsound"). This beat plays it out on a concrete tree to see exactly what "unsound" produces.

**Attempt 1 — reuse the classic short-circuit-on-match recursion, because it already looks like the general "does this subtree contain the evidence I need" idea from Variation 1's own framing.** The classic function returns `root` the instant `root == p || root == q`, and bubbles whichever child's search came back non-nil. Nothing about the code changes if `q` turns out not to exist anywhere in the tree — it will still run to completion and return *something* — so a candidate moving fast between near-identical LCA variants can carry the function over unchanged and never notice the guarantee it depends on silently stopped holding.

```go
// WRONG when p or q might not be in the tree at all
func lowestCommonAncestor(root, p, q *TreeNode) *TreeNode {
	if root == nil || root == p || root == q {
		return root
	}
	left := lowestCommonAncestor(root.Left, p, q)
	right := lowestCommonAncestor(root.Right, p, q)
	if left != nil && right != nil {
		return root
	}
	if left != nil {
		return left
	}
	return right
}
```

Counterexample (verified): a three-node tree, root valued `1` with two leaf children valued `2` and `3`. Call it with `p` = the node valued `2` (present) and `q` = a node valued `99` that is not part of this tree at all. Trace: at the root, `root != p` and `root != q`, so both children are searched. `lowestCommonAncestor(node2, p, q)`: `node2 == p`, so it returns `node2` immediately, **without ever looking at whether `q` exists anywhere below it** — the short-circuit doesn't check, it can't, that's the entire point of the guarantee it's leaning on. `lowestCommonAncestor(node3, p, q)`: `node3` is a leaf, neither match, both recursive calls on its nil children return nil, so it returns nil. Back at the root: `left = node2`, `right = nil`; since `left != nil` and `right == nil`, the function returns `left`, i.e. `node2`. **The function reports "the LCA of `2` and `99` is the node valued `2`," despite `99` not being in the tree at all** — there is no valid LCA to report, and the honest answer is "no such pair exists," not a specific node.

**Why it fails:** `root == p` is being used as a stand-in for "I found `p`, and since I know `q` must be somewhere in this tree too (by the problem's own guarantee), whichever ancestor of `p` I bubble up to must eventually also be an ancestor of `q`." The moment that guarantee is false, `root == p` proves nothing more than "`p` is here" — it carries no information about `q` at all, but the code was written as if reaching this line already answered "found the pair," so it stops looking.

**What works: replace the presence shortcut with an explicit postorder proof** — every node reports whether `p` and whether `q` was seen anywhere in its own subtree, and the first node for which *both* flags are true is recorded once and never overwritten:

```go
func lcaMaybeMissing(root, p, q *TreeNode) *TreeNode {
	var ans *TreeNode
	var dfs func(*TreeNode) (bool, bool)
	dfs = func(node *TreeNode) (bool, bool) {
		if node == nil {
			return false, false
		}
		lp, lq := dfs(node.Left)
		rp, rq := dfs(node.Right)
		hasP := node == p || lp || rp
		hasQ := node == q || lq || rq
		if ans == nil && hasP && hasQ {
			ans = node
		}
		return hasP, hasQ
	}
	hp, hq := dfs(root)
	if hp && hq {
		return ans
	}
	return nil
}
```

Re-tracing the same tree and the same absent `q`: `dfs(node2)` returns `(true, false)` (`hasP` because it's `p`, `hasQ` false — nothing below or at `node2` is `q`). `dfs(node3)` returns `(false, false)`. At the root, `hasP = true` (from the left branch), `hasQ = false` (from neither branch, and the root itself is neither `p` nor `q`) — `ans` never gets set, because `hasP && hasQ` never holds anywhere in the tree. The top-level check `if hp && hq` reads `hp = true, hq = false`, so the function correctly returns `nil`.

**Remaining implementation details:**

- **`ans == nil` in the guard is load-bearing, not defensive boilerplate.** Once both flags go true at some node, every ancestor of that node also has both flags true (the flags only accumulate on the way up) — without the `ans == nil` check, the *last* postorder node visited with both flags set would overwrite `ans`, which is always the root itself if the pair exists at all, silently discarding the actual lowest common ancestor in favor of the highest one.
- **This costs a second pass's worth of information (two booleans instead of one pointer) to buy a guarantee the classic version gets for free.** When the problem statement genuinely guarantees both nodes are present (plain LCA, LC236), the classic short-circuit is not a shortcut taken by mistake — it is strictly cheaper and correct given what the problem promises. The fork is entirely about whether that promise is actually part of the current problem, not about one version being generally superior.

**Patterns surfaced:** P6 (domain-assumption creep — carrying the "both nodes present" guarantee from one LCA variant into a sibling variant that never restates it, the same shape as assuming an edge list's direction or a graph's connectivity without checking the problem actually promises it).

---

## Beat 4 — Detecting A Duplicate Is A One-Time Transition, Not A Standing Condition

### Find Duplicate Subtrees ([LeetCode 652](https://leetcode.com/problems/find-duplicate-subtrees/))

Return one representative root for every subtree shape (structure and values) that appears more than once in the tree.

`binary-tree-recreated.md`'s Variation 7 gives each distinct `(val, leftId, rightId)` triple a small integer id and checks `freq[id] == 2` at the point a node is added to the answer. The `== 2` looks like an arbitrary-seeming magic number next to the more general-looking `> 0` or `> 1`, which is exactly what makes it a plausible target for a candidate simplifying the condition.

**Attempt 1 — report a node the moment its shape has been seen more than once, using `> 1` instead of `== 2`.** `> 1` reads as the more general statement of "this shape is a duplicate" (`== 2` looks like it's hardcoding "exactly the second sighting," which seems needlessly specific), and for a shape that only ever repeats *twice* in the whole tree, `> 1` and `== 2` agree — so a version tested only against inputs with no triply-repeated shape can look correct.

```go
// WRONG: fires on the 3rd, 4th, ... sighting too, not just the 2nd
freq[id]++
if freq[id] > 1 {
	ans = append(ans, node)
}
```

Counterexample (verified): a tree with three separate leaf nodes, each valued `2` (so all three are the identical subtree shape — a single node with value `2` and no children): `root(0)` with `left = leaf(2)`, and `right = node(0)` with `left = leaf(2)`, `right = leaf(2)`. The correct output has exactly one entry — a single representative root for the one duplicate shape (`{val:2, no children}`) — because the problem asks for one root *per shape that repeats*, not one entry per repetition. Trace: the first leaf visited gets a fresh id (say `1`) and `freq[1]` becomes `1` — no match yet, correctly, under either condition. The second leaf visited reuses id `1` (same shape), `freq[1]` becomes `2` — both `== 2` and `> 1` agree here, and the node is (correctly) appended once. The third leaf visited also reuses id `1`, `freq[1]` becomes `3`: `== 2` is now false and correctly stays silent, but **`> 1` is still true and appends this leaf too**, so the buggy version's answer has `2` entries for the one duplicate shape instead of `1`.

**Why it fails:** "this shape is a duplicate" is a fact that becomes true exactly once, at the transition from "seen once" to "seen twice" — it does not become *more* true on the third, fourth, or later sighting. `> 1` treats duplicate-ness as a standing condition that holds continuously once triggered, re-triggering the action (appending to `ans`) on every subsequent evaluation, when the actual requirement was a one-time edge detector on the count crossing from `1` to `2`.

**What works: `== 2`, testing the exact crossing point rather than "at or past" it:**

```go
freq[id]++
if freq[id] == 2 {
	ans = append(ans, node)
}
```

**Remaining implementation details:**

- **A tree with no shape repeated more than twice can never distinguish the two conditions, verified as the reason this survives casual testing.** Both of LeetCode's own canonical examples for this problem cap every duplicate shape's repeat count at exactly `2`; a candidate validating only against the examples given in the problem statement, rather than constructing a three-repeat case by hand, has no way to notice `> 1` and `== 2` have already diverged.
- **The same one-time-transition shape would recur under a different name if the objective changed to "count how many distinct shapes repeat" instead of "list one root per repeating shape."** Both the correct and buggy conditions above still only ever *increment a counter* correctly once per shape if paired with `== 2`; anywhere else in this tutorial's family that a threshold is being tested (a balance hitting zero, a frontier becoming empty, a count reaching a target), the same question — "is this a level that's crossed once, or a state that holds continuously once reached?" — decides between an equality check and an inequality check.

**Patterns surfaced:** P56 (new — see below).

### P56 — A count crossing a threshold is a one-time event; testing "at or past" the threshold instead of "exactly at" it re-fires on every count afterward

**The instinct:** when a running count needs to trigger an action once it reaches some threshold (a first duplicate, a first time a resource runs out), write the condition as `>= threshold` or `> threshold-1` instead of `== threshold`, because the inequality reads as the more defensive, more general version — "at least" sounds safer than "exactly."
**Why it fails:** a monotonically increasing counter crosses any given threshold exactly once; testing `>=` or `>` doesn't just catch that one crossing, it stays true for every value afterward, so an action meant to fire once (append a representative, log an event, allocate a resource) fires again on every later increment. The inequality is not a superset of the equality's correct behavior — it's a different specification, "on or after," when the objective actually wanted "at."
**Seen in:** Find Duplicate Subtrees (`decision-archaeology-binary-tree.md`, Beat 4) — `freq[id] > 1` instead of `freq[id] == 2`: on a tree with one subtree shape (a single leaf valued `2`) repeated three times, the correct condition adds one representative node to the answer (matching the problem's "one root per duplicate shape"); the `> 1` version adds two, firing again on the third sighting.
**The tell:** for any condition gating a one-time action on a running count, ask "does the real-world event this represents happen once, or does it keep happening for every value past this point?" If it's a one-time event, the count needs to be caught at the exact value where it becomes true, not anywhere past it — and if the counter could ever skip past the threshold in one step (incrementing by more than `1`), even `==` isn't safe and the transition has to be tracked explicitly (before-and-after comparison) instead.

---

## 5. Interview Script: The Fork Checklist

State these out loud before writing code, for this problem or any binary-tree problem it resembles:

```text
1. Nil's meaning is not free: before writing `if node == nil { return ... }`, name
   in one sentence what the returned value commits a *parent* to. If two different
   values would both read as plausible "nothing here" defaults, pick the one that
   costs the parent nothing to receive, not the one that sounds most like "empty"
   in English.
2. A backtracked map is a stack: anything written into a map (or slice, or set)
   on the way into a subtree needs a matching removal on every way back out,
   before a sibling subtree runs — the same discipline as popping a call stack,
   just implemented by hand.
3. A short-circuit that returns the instant it finds one target is only sound
   if the problem guarantees the *other* target exists somewhere too. If a
   sibling variant of the same problem drops that guarantee, the short-circuit
   has to become a two-flag postorder proof, collected once both flags are
   true and never overwritten afterward.
4. Count vs. cross: when a running count gates a one-time action, test for the
   count hitting the threshold exactly, not for being at-or-past it — otherwise
   the action re-fires on every count beyond the threshold, not just the first.
```

Every fork above maps to one line in this checklist (absence-state identity, backtrack discipline, existence-guarantee scope, threshold-vs-standing-condition), the same way `decision-archaeology-hashing.md`'s checklist closes out that note.
