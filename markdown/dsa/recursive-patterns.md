# Recursive Patterns

Audience: Senior and staff interviews
Language: Go 1.22
Goal: learn the recursion **contract** first, then see named problems as variations of the same mechanism.

The note starts from two basic templates, and each section changes one thing in the previous section's code:

```text
contract -> seed template -> variation (one tweak) -> problem family -> code
```

## The Recursion Contract

A recursive function is a contract you trust before it is implemented:

```text
f(input) := the answer you want for `input`,
            assuming f is already correct on every strictly smaller input.
```

Three obligations:

| Obligation     | What it means                                                                   |
| -------------- | ------------------------------------------------------------------------------- |
| Base case      | The smallest inputs where the answer is direct, no further calls.               |
| Recursive case | Combine answers from one or more strictly smaller subproblems.                  |
| Progress       | Every recursive call moves strictly toward a base case (otherwise: stack blows). |

The mental move: **assume the recursion already works on the smaller piece, and only design the combine step.** Never trace the calls in your head; trust the contract. This is the inductive hypothesis, sometimes called the leap of faith.

# ![Recursion contract: trust the smaller call](assets/recursive-patterns/contract.svg)

If you can't write the contract as one sentence, the recursion isn't designed yet. Most recursion bugs are really contract bugs.

```text
maxDepth(root)    := length of longest root-to-leaf path in `root`
lca(root, p, q)   := lowest node in `root` whose subtree contains both p and q
subsets(nums, i)  := all subsets formed from nums[i..]
editDist(i, j)    := min edits to turn s[..i] into t[..j]
```

## What A Frame Costs, And Where Work Can Live

Every call pushes a **frame** holding locals and a return address. Frames unwind in LIFO order.

![fact(4) pushes four frames and pops them with 1, 2, 6, 24; stack memory follows depth, not node count](assets/recursive-patterns/call-stack.svg)

Two facts to say out loud in an interview:

- **Memory is O(depth), not O(nodes).** A balanced tree is `log n` deep; a skewed tree is `n` deep. Depth, not total work, is what overflows the stack.
- **Each frame can do work on the way down and on the way up.** The shape of a recursion is decided by *where* you place the work, not by what the function returns.

Four positions exist inside one frame:

```go
func f(node) X {
	// (A) pre-order:  use node before recursing
	L := f(node.Left)
	// (B) in-order:   use node between children
	R := f(node.Right)
	// (C) post-order: combine L, R, node
	return combined
}

func dfs(node, state) {
	// (D) dfs-with-state: state threaded down, often no return value
}
```

![One frame has three places for work; on the same tree pre, in and post visit 4 2 1 3 6, 1 2 3 4 6 and 1 3 2 6 4](assets/recursive-patterns/pre-vs-post.svg)

Independently of position, information moves in two directions:

![Path sum 9 passes the remaining target down and finds 4, 2, 3; max depth returns heights up and gives 3](assets/recursive-patterns/pass-down-return-up.svg)

| Direction   | Carried as        | Example                                          |
| ----------- | ----------------- | ------------------------------------------------ |
| Pass down   | arguments         | remaining target, path so far, (lo, hi) bounds   |
| Return up   | return value      | depth, count, best path, found-marker            |

Rule of thumb: **if the answer is about a single root-to-leaf walk, pass it down; if it is about combining children, return it up.** Both can be used together; pick the smallest set of values that does the job.

Everything below is one of two seeds, and choosing between them is the most important decision in recursive problem solving (labuladong calls it *decompose vs traverse*):

- **Seed A — decompose.** Trust `f` on the subtrees, combine the return values. Thinks in **subtrees**. Extended, it becomes divide and conquer and DP.
- **Seed B — traverse.** Walk the decision tree once, collecting along the way into shared state. Thinks in **edges**, the choices between nodes. Extended, it becomes backtracking.

In both, you only ever design **one frame**: decide what this node does and when, and the recursion applies that decision at every node.

---

## Seed A: Return-Up Recursion

The basic form is a straight line: one call per frame, shrinking by one:

![fact(5) is a chain of five frames; calls go down, values 1, 2, 6, 24, 120 come back up](assets/recursive-patterns/linear-stick.svg)

```go
// fact(n) := n!, assuming fact(n-1) is correct.
func fact(n int) int {
	if n <= 1 {
		return 1
	}
	return n * fact(n-1)
}
```

Depth `n`, work `n`, combine is one multiplication.

The same stick with a pointer contract — **reverse a linked list**:

```go
// reverse(head) := head of the reversed list starting at `head`.
func reverse(head *Node) *Node {
	if head == nil || head.Next == nil {
		return head
	}
	newHead := reverse(head.Next)
	head.Next.Next = head // the next node points back at me
	head.Next = nil       // I become the tail
	return newHead
}
```

The leap of faith: `reverse(head.Next)` already reversed everything after me; my only job is to splice myself onto the end. The post-order line `head.Next.Next = head` does all the work.

```text
Input:  head = 1 → 2 → 3
Output: 3 → 2 → 1
```

![In the frame for head = 1, the child returned 3 → 2 → nil; head.Next.Next = head links 2 → 1 and head.Next = nil ends the list](assets/recursive-patterns/reverse-list-splice.svg)

## Variation A1: Shrink By Half, Not By One

**What we tweak:** the subproblem size. `n-1` becomes `n/2`; depth drops from `n` to `log n`.

**Pow(x, n)** ([LC 50](https://leetcode.com/problems/powx-n/)): compute `x` raised to the integer power `n`.

```text
Input:  x = 2.00000, n = 10
Output: 1024.00000
```

```go
// power(x, n) := x^n, assuming power(x, n/2) is correct.
func power(x float64, n int) float64 {
	if n == 0 {
		return 1
	}
	if n < 0 {
		return 1 / power(x, -n)
	}
	half := power(x, n/2)
	if n%2 == 0 {
		return half * half
	}
	return half * half * x
}
```

Diff from the seed:

```diff
- return n * fact(n-1)              // depth n
+ half := power(x, n/2)             // depth log n
+ return half * half                // reuse one result twice
```

Why `half * half` works: `x^n = x^(n/2) · x^(n/2)` for even `n`; for odd `n`, integer division loses one `x`, so multiply it back. **Binding `half` once is the optimization.** Writing `power(x, n/2) * power(x, n/2)` makes two calls per level, the tree branches, and the cost goes back to `O(n)`.

One trace, down then up:

```text
power(2, 10)                     exponent chain: 10 → 5 → 2 → 1 → 0

returns unwind:
  power(2, 0) = 1
  power(2, 1) = 1·1·2   = 2      (odd: ·x)
  power(2, 2) = 2·2     = 4
  power(2, 5) = 4·4·2   = 32     (odd: ·x)
  power(2, 10)= 32·32   = 1024
```

Five frames for `n=10`; doubling `n` adds one frame.

**Problem sets created**

- [Pow(x, n)](https://leetcode.com/problems/powx-n/)
- Binary search (same halving, no combine)
- GCD (`gcd(b, a%b)` — shrink by modulus, not half, same log-depth idea)

## Variation A2: Two Calls — Recurse On Structure

**What we tweak:** the number of calls. The input is a tree, so each frame recurses into both children. The stick becomes a tree; depth is height; total work is node count.

**Maximum Depth of Binary Tree** ([LC 104](https://leetcode.com/problems/maximum-depth-of-binary-tree/)): the number of nodes on the longest root-to-leaf path.

```text
Input:  root = [3,9,20,null,null,15,7]
Output: 3
```

![maxDepth on [3,9,20,null,null,15,7] makes 11 calls; each real node returns 1 + max(L, R) and the root returns 3](assets/recursive-patterns/binary-tree.svg)

```go
// maxDepth(node) := number of nodes on the longest root-to-leaf path.
func maxDepth(node *T) int {
	if node == nil {
		return 0
	}
	return 1 + max(maxDepth(node.Left), maxDepth(node.Right))
}
```

Diff from the seed:

```diff
- one call on n-1                    // stick, depth n
+ two calls on node.Left, node.Right // tree, depth = height
+ combine with 1 + max(L, R)
```

The general post-order template every tree problem instantiates:

```go
func solve(node *T) Result {
	if node == nil {
		return zero
	}
	L := solve(node.Left)
	R := solve(node.Right)
	return combine(L, R, node)
}
```

The key choice is `Result`: **return the minimum envelope that lets the parent combine.**

**Problem sets created**

- [Maximum Depth of Binary Tree](https://leetcode.com/problems/maximum-depth-of-binary-tree/)
- Count nodes, sum of subtree, symmetric / same tree

## Variation A3: Return The Composable Value, Harvest The Answer

**What we tweak:** the return value and the answer are no longer the same thing.

**Diameter of a binary tree** breaks the naive contract. "Return diameter of subtree" does not compose — the parent's diameter may pass *through* the parent using both children's **depths**, and a child's diameter tells the parent nothing about depth. So return the composable quantity (height) and record diameter as a side effect when a candidate path passes through the current node.

**Problem ([LC 543 Diameter of Binary Tree](https://leetcode.com/problems/diameter-of-binary-tree/)):** the length in edges of the longest path between any two nodes.

```text
Input:  root = [1,2,3,4,5]
Output: 3          (path 4 → 2 → 1 → 3)
```

```go
func diameter(root *T) int {
	best := 0
	var height func(n *T) int
	height = func(n *T) int {
		if n == nil {
			return 0
		}
		L := height(n.Left)
		R := height(n.Right)
		best = max(best, L+R) // path through n: L+R edges
		return 1 + max(L, R)
	}
	height(root)
	return best
}
```

Diff from A2:

```diff
- return 1 + max(L, R)          // answer == return value
+ best = max(best, L+R)         // answer harvested in passing
+ return 1 + max(L, R)          // return stays composable
```

**This comes up in many tree problems.** The parent needs a different value than the final answer, so return what the parent can combine and keep the answer in a closure variable.

```text
        a
       / \
      b   c
     / \
    d   e

height(d)=1  height(e)=1     at b: best = max(best, 1+1) = 2
height(b)=2  height(c)=1     at a: best = max(best, 2+1) = 3
height(a)=3                  diameter = 3 edges (d–b–a–c)
```

Notice the answer `3` never travels through a return value. Only heights do.

The same move with negatives — **Binary Tree Maximum Path Sum** ([LC 124](https://leetcode.com/problems/binary-tree-maximum-path-sum/)). A path may dip through both children at one node, but a path that continues up to the parent can use only one child:

```text
Input:  root = [-10,9,20,null,null,15,7]
Output: 42         (15 + 20 + 7)
```

```go
// gain(n) := max sum of a path starting at n going down into at most one child.
func maxPathSum(root *T) int {
	ans := math.MinInt32
	var gain func(n *T) int
	gain = func(n *T) int {
		if n == nil {
			return 0
		}
		L := max(0, gain(n.Left))  // negative subtree: skip it entirely
		R := max(0, gain(n.Right))
		ans = max(ans, n.Val+L+R)  // dip path through n
		return n.Val + max(L, R)   // only one arm can extend upward
	}
	gain(root)
	return ans
}
```

Diff from diameter:

```diff
- L := height(n.Left)
+ L := max(0, gain(n.Left))     // clamp: a negative arm is worse than no arm
- best = max(best, L+R)
+ ans = max(ans, n.Val+L+R)     // dip uses both arms
- return 1 + max(L, R)
+ return n.Val + max(L, R)      // extension uses one arm
```

When a side-effect variable feels wrong, the other resolution is to **widen the envelope** — return every future the parent might need and let the parent choose. **House Robber III** ([LC 337](https://leetcode.com/problems/house-robber-iii/)):

```text
Input:  root = [3,2,3,null,3,null,1]
Output: 7          (3 + 3 + 1)
```

```go
// rob(n) := (best if n is robbed, best if n is skipped).
var rob func(n *T) (int, int)
rob = func(n *T) (int, int) {
	if n == nil {
		return 0, 0
	}
	rL, sL := rob(n.Left)
	rR, sR := rob(n.Right)
	robbed := n.Val + sL + sR            // robbing n forces skipping children
	skipped := max(rL, sL) + max(rR, sR) // skipping n frees both choices
	return robbed, skipped
}
```

Same tension, opposite fix: diameter keeps the return small and harvests the answer aside; robber returns both futures. Choose by asking who needs the extra value — if the **parent** needs it to combine, widen the envelope; if only the **global answer** needs it, harvest it aside.

**Problem sets created**

- [Diameter of Binary Tree](https://leetcode.com/problems/diameter-of-binary-tree/)
- [Binary Tree Maximum Path Sum](https://leetcode.com/problems/binary-tree-maximum-path-sum/)
- [Longest Univalue Path](https://leetcode.com/problems/longest-univalue-path/)
- [House Robber III](https://leetcode.com/problems/house-robber-iii/)

## Variation A4: Overload The Return — The Found-Marker

**What we tweak:** the return value carries different meanings over its lifetime, and one combine rule handles all of them.

**Problem ([LC 236 Lowest Common Ancestor of a Binary Tree](https://leetcode.com/problems/lowest-common-ancestor-of-a-binary-tree/)):** return the lowest node that has both `p` and `q` in its subtree.

```text
Input:  root = [3,5,1,6,2,null,null,null,null,7,4], p = 6, q = 4
Output: 5
```

Think of each subtree as filing a one-pointer report to its parent. Only four reports are possible:

```text
nil       neither p nor q lives in this subtree
p         saw p (q not seen here)
q         saw q (p not seen here)
the LCA   saw both — the answer is already decided down here
```

The code is one combine rule over those reports:

```go
// lca(root, p, q) := LCA if both are in the subtree;
//                    else whichever of p, q is present; else nil.
func lca(root, p, q *T) *T {
	if root == nil || root == p || root == q {
		return root
	}
	L := lca(root.Left, p, q)
	R := lca(root.Right, p, q)
	if L != nil && R != nil {
		return root // p and q split here: root is the LCA
	}
	if L != nil {
		return L
	}
	return R
}
```

Casework on the two child reports:

| L       | R      | Return | Meaning                                            |
| ------- | ------ | ------ | -------------------------------------------------- |
| nil     | nil    | nil    | nothing here                                       |
| marker  | nil    | L      | relay the sighting upward                          |
| marker  | marker | root   | p and q diverge exactly here — root is the LCA     |
| the LCA | nil    | L      | already solved below; relay the answer untouched   |

The natural objection: a parent receiving one non-nil pointer cannot tell whether it holds a marker or the finished answer. **It never needs to.** Once some node X returns the LCA, both targets live inside X's subtree — so every ancestor's *other* side searches a subtree containing neither and reports nil. From that point the casework always lands in a relay row, and the answer rides to the root untouched. The ambiguity is safe because both interpretations demand the same action: pass it up.

The early return `root == p || root == q` uses the same idea. On finding p, return immediately — do not search below for q. Two cases, one correct action:

- q is somewhere under p → p **is** the LCA (p contains itself, and q is below it) — returning p is returning the answer.
- q is elsewhere → p is a plain marker; some ancestor will see q arrive from its other side and declare itself the split point.

Either way p is the right report, so looking deeper is wasted work.

Trace, `lca(6, 4)`:

```text
        3
       / \
      5   1
     / \
    6   2
       / \
      7   4

at 6:  root == p           → report 6      (marker)
at 7:  nothing             → nil
at 4:  root == q           → report 4      (marker)
at 2:  L=nil, R=4          → relay 4       (marker)
at 5:  L=6, R=4, both set  → report 5      (the answer, decided here)
at 1:  nothing             → nil
at 3:  L=5, R=nil          → relay 5       (answer rides up untouched)
```

**Problem sets created**

- [Lowest Common Ancestor of a Binary Tree](https://leetcode.com/problems/lowest-common-ancestor-of-a-binary-tree/)
- Find node / find path variants, subtree-of-another-tree style searches

## Variation A5: Split The Data — The Merge Earns The Answer

**What we tweak:** we recurse on halves of an array instead of children of a node, and the combine step becomes a real algorithm.

```go
// mergeSort(a) := a sorted permutation of a.
func mergeSort(a []int) []int {
	if len(a) <= 1 {
		return a
	}
	mid := len(a) / 2
	L := mergeSort(a[:mid])
	R := mergeSort(a[mid:])
	return merge(L, R) // linear two-pointer merge
}
```

`T(n) = 2T(n/2) + O(n)` gives `O(n log n)`. The recursion only hands you sorted halves; the merge does the algorithmic work.

Now make the merge report something — **count inversions**: pairs `i < j` with `a[i] > a[j]`.

```text
Input:  a = [3,7,2,5]
Output: 3          (pairs (3,2), (7,2), (7,5))
```

Splitting at the middle sorts every inversion into one of three buckets:

```text
left-only    both elements in the left half     → counted by the left recursion
right-only   both elements in the right half    → counted by the right recursion
cross        bigger element left, smaller right → counted by the merge
```

Two observations let the merge count the cross bucket in its ordinary linear pass:

1. **Sorting the halves does not change the cross count.** A cross pair `(l, r)` cares about three things only: `l` lives left, `r` lives right, `l > r`. Reordering *within* a half changes none of them. So the recursion is free to hand back sorted halves , and sorted halves are what make counting cheap.
2. **On sorted halves, every take-from-right is a bulk count.** When the merge emits `R[j]` because `R[j] < L[i]`, sortedness of L means `R[j]` is also smaller than everything after `L[i]`. That is `len(L) - i` cross inversions discovered in O(1).

```go
func mergeCount(L, R []int) ([]int, int) {
	merged := make([]int, 0, len(L)+len(R))
	cross, i, j := 0, 0, 0
	for i < len(L) && j < len(R) {
		if L[i] <= R[j] {
			merged = append(merged, L[i]) // L[i] beats nobody still in R
			i++
		} else {
			cross += len(L) - i // R[j] beaten by every remaining left element
			merged = append(merged, R[j])
			j++
		}
	}
	merged = append(merged, L[i:]...)
	merged = append(merged, R[j:]...)
	return merged, cross
}
```

```text
L = [3, 7], R = [2, 5]       cross pairs: (3,2) (7,2) (7,5)

emit 2 from R:  remaining L = {3, 7} → cross += 2     counts (3,2), (7,2)
emit 3 from L:  3 <= 5, beats nothing → no count
emit 5 from R:  remaining L = {7}    → cross += 1     counts (7,5)
emit 7 from L:  done                                  cross = 3 ✓
```

Each cross pair `(l, r)` is counted exactly once: `l > r` means the merge emits `r` first, and at that moment `l` is still waiting in L. Ties take from the left without counting — equal values are not inversions, hence the `<=`.

The recursion that stacks the three buckets:

```go
// count(a) := (sorted a, number of inversions in a).
func count(a []int) ([]int, int) {
	if len(a) <= 1 {
		return a, 0
	}
	mid := len(a) / 2
	L, cL := count(a[:mid])
	R, cR := count(a[mid:])
	merged, cross := mergeCount(L, R) // counts cross-half inversions
	return merged, cL + cR + cross
}
```

On the sample, the recursion splits to singles and the merges return bottom-up. Only the top merge finds cross pairs:

![count on [3,7,2,5] splits to singles and merges up; the top merge counts 3 cross pairs](assets/recursive-patterns/divide-conquer.svg)

Diff from merge sort:

```diff
- return merge(L, R)
+ merged, cross := mergeCount(L, R)
+ return merged, cL + cR + cross
```

**Problem sets created**

- [Count of Smaller Numbers After Self](https://leetcode.com/problems/count-of-smaller-numbers-after-self/)
- [Reverse Pairs](https://leetcode.com/problems/reverse-pairs/)

## Variation A6: Drop One Branch

**What we tweak:** recurse into only one side. The recurrence changes from `2T(n/2) + n` to `T(n/2) + n`, which sums to `O(n)` average.

**Quickselect** — kth smallest without a full sort, the core of [LC 215 Kth Largest Element in an Array](https://leetcode.com/problems/kth-largest-element-in-an-array/):

```text
Input:  nums = [3,2,1,5,6,4], k = 2
Output: 5          (the 2nd largest is the 5th smallest, index 4 counting from 0)
```

The core is `partition`: pick a pivot, sweep once, move every smaller element to its left and every larger to its right. One sweep gives one guarantee:

```text
after partition, the pivot sits at index p — its final sorted position —
while NEITHER side is sorted, and neither ever will be.
```

```go
// partition(a) := the pivot's final sorted index. Smaller values end up
// to its left, larger to its right; both sides stay unsorted.
func partition(a []int) int {
	pivot := a[len(a)-1] // randomize this choice in practice
	p := 0
	for i := 0; i < len(a)-1; i++ {
		if a[i] < pivot {
			a[i], a[p] = a[p], a[i]
			p++
		}
	}
	a[p], a[len(a)-1] = a[len(a)-1], a[p]
	return p
}
```

One confirmed rank is all the recursion needs, because it answers "which side owns the kth smallest" with certainty:

```go
// kth(a, k) := the k-th smallest element of a (0-indexed).
func kth(a []int, k int) int {
	p := partition(a)
	switch {
	case k == p:
		return a[p] // the pivot IS the kth smallest
	case k < p:
		return kth(a[:p], k) // p elements sit below the pivot; answer among them
	default:
		return kth(a[p+1:], k-p-1) // p+1 elements disposed of; rank shifts down
	}
}
```

The rank arithmetic in the last case: discarding the left side plus the pivot removes `p+1` elements, every one confirmed smaller than everything that remains. So the kth smallest overall is the `(k-p-1)`th smallest of what's left.

```text
a = [3, 2, 1, 5, 6, 4], k = 4       0-indexed: want the 5th smallest, which is 5

partition around 4:   [3, 2, 1 | 4 | 6, 5]  p = 3 — sides unsorted
k=4 > p=3  →  the left side and the pivot can never contain the answer;
              discard 4 elements forever, recurse on [6, 5], k' = 4-3-1 = 0

partition around 5:   [ | 5 | 6]            p = 0 = k'  →  answer 5
```

No sorting happened: exactly two elements ever learned their final rank (4, then 5), and that was enough. A full sort keeps refining *both* sides at every level — which is where its `log n` factor comes from. Quickselect abandons one side per level, so the work sums geometrically: `n + n/2 + n/4 + … < 2n`.

Diff from merge sort:

```diff
- L := mergeSort(a[:mid])          // solve both halves
- R := mergeSort(a[mid:])          // T(n) = 2T(n/2) + n  ->  n log n
+ recurse into exactly one side    // T(n) =  T(n/2) + n  ->  n average
```

The key point to say: *it beats sorting because one recursive branch is discarded at every level.* Then add the caveat: a bad pivot chain degrades to `O(n²)`; a random pivot makes `O(n)` the expected cost, and median-of-medians makes it worst-case at a constant-factor price.

**Problem sets created**

- [Kth Largest Element in an Array](https://leetcode.com/problems/kth-largest-element-in-an-array/)
- Binary search on answer, median of two sorted arrays (drop a quarter per step)

---

## Seed B: DFS With State — Choose, Explore, Unchoose

Seed A's `f` returns the answer for its piece of the input, and answers combine upward. Seed B's `dfs` returns nothing. They work differently:

```text
Seed A: many independent results   one per call, combined by parents
Seed B: ONE shared partial answer  edited in place by a walker
```

Picture the space of all possible solutions as a **decision tree**: each node a partial solution, each edge one choice, each leaf a complete solution. `dfs` is a walker traversing that tree. The shared state, `cur`, records the path from the root to the walker, and the whole template keeps one invariant:

```text
At every moment, cur == the choices along the path
from the root to wherever the walker is standing.
```

![The walker edits one buffer; cur always equals the path from the root to the walker](assets/recursive-patterns/backtracking-tree.svg)

The template maintains that invariant. Walking down an edge = making a choice = `apply`. Walking back up the same edge = `undo`. Standing on a leaf = holding a full solution = `emit`:

```go
func backtrack(state) {
	if isComplete(state) { // standing on a leaf
		emit(state)        // snapshot it — the walker will keep editing state
		return
	}
	for _, choice := range candidates(state) { // the edges out of this node
		if !feasible(state, choice) {
			continue // prune: don't even walk that edge
		}
		apply(state, choice) // walk down the edge
		backtrack(state)     // explore that entire subtree
		undo(state, choice)  // walk back up the SAME edge
	}
}
```

Read `undo` as the walker stepping back up, not as cleanup. `apply` and `undo` bracket every call, so `state` is bit-identical before and after each edge — which is what lets the next loop iteration start from a clean path. Without the undo, `state` no longer matches where the walker is.

Why share one buffer at all, instead of passing a fresh copy down every call (`dfs(clone(cur) + choice)`)? Copies would be correct too — they just cost O(depth) per edge. The shared buffer with undo discipline buys the same isolation for O(1) per edge. **Backtracking is an optimization over copying state.**

One distinction decides where undo is needed at all:

```text
passed as argument   (i, target, k)   each frame owns its copy → backtracks for FREE
shared across frames (cur, board)     one object for all frames → undo BY HAND
```

Every `undo` in this note exists because something is shared; values passed down as arguments never need one.

The base instance — **Subsets**.

> **Problem statement**
>
> Given an array `nums` of distinct integers, return every possible subset (the power set), in any order. ([Subsets](https://leetcode.com/problems/subsets/))

```text
Input:  nums = [1,2,3]
Output: [[],[3],[2],[2,3],[1],[1,3],[1,2],[1,2,3]]     (any order; this is the code's emit order, leaves 1 to 8 in the figure)
```

State is `(cur, i)`: the choices so far, plus the next index to decide. At index `i` there are exactly two edges out: exclude `nums[i]` or include it.

![subsets([1,2,3]): eight leaves, one include or exclude decision per index, and why emit copies cur](assets/recursive-patterns/subset-include-exclude.svg)

```go
// dfs(i) emits every subset extending cur with elements of nums[i..].
func subsets(nums []int) [][]int {
	var out [][]int
	var cur []int
	var dfs func(i int)
	dfs = func(i int) {
		if i == len(nums) {
			out = append(out, append([]int(nil), cur...))
			return
		}
		dfs(i + 1)                  // exclude
		cur = append(cur, nums[i])  // include
		dfs(i + 1)
		cur = cur[:len(cur)-1]      // undo
	}
	dfs(0)
	return out
}
```

The template, instantiated line by line:

```text
template        subsets
--------        -------
state           cur (shared — undone by hand) + i (argument — backtracks free)
isComplete      i == len(nums): every index has been decided
emit            copy cur into out
candidates      two fixed edges: exclude nums[i], include nums[i]
apply / undo    exclude — nothing: not taking changes no state
                include — append nums[i] / pop it
feasible        always true: nothing to prune yet (B2 adds it)
```

Two candidates, so the template's loop is **unrolled into two explicit blocks** — that is why this code has no `for`. The exclude edge's apply is a no-op, which is why the first `dfs(i+1)` stands bare; the include edge wraps its call in append/pop. B1 rolls the branches back into a real loop, and every variation after it keeps the loop form.

**Why copy before emitting:** `cur` is one shared slice, mutated for the rest of the run. Appending `cur` itself stores a view that later mutations overwrite. `append([]int(nil), cur...)` is a detail interviewers check.

Trace it once; after that, trust the contract:

```text
subsets([1,2])

dfs(0) cur=[]
├─ exclude 1 → dfs(1) cur=[]
│  ├─ exclude 2 → dfs(2)  emit []
│  └─ include 2 → dfs(2)  emit [2],  pop → cur=[]
└─ include 1 → dfs(1) cur=[1]
   ├─ exclude 2 → dfs(2)  emit [1]
   └─ include 2 → dfs(2)  emit [1,2], pop → cur=[1], pop → cur=[]
```

The pops are why the `include 1` branch starts from a clean `cur` after the exclude branch finished. Every undo in this note is doing exactly this job.

**Problem sets created**

- [Subsets](https://leetcode.com/problems/subsets/)

## Variation B1: Fold The Two Branches Into A Loop

**What we tweak:** the branch structure — from one decision per *input element* to one decision per *output slot*.

> **Problem statement**
>
> Given `n` and `k`, return all combinations of `k` numbers chosen from `1..n`. ([Combinations](https://leetcode.com/problems/combinations/))

```text
Input:  n = 4, k = 2
Output: [[1,2],[1,3],[1,4],[2,3],[2,4],[3,4]]
```

Subsets asked, at every index, "is `nums[i]` in or out?" — a binary edge per element, so the tree is depth `n` even when almost nothing gets taken. When the output has a fixed size `k`, flip the question to "**who fills the next slot?**": each frame loops over the remaining candidates, and only picks cost stack frames. Depth drops from `n` (every index decided) to `k` (every slot filled). The not-picks don't disappear; they become the loop iterations you step past, as the mapping below shows. This loop form is what every later variation builds on.

```go
// dfs(start) emits all k-sized combinations whose next element comes from start...n.
func combine(n, k int) [][]int {
	var out [][]int
	var cur []int
	var dfs func(start int)
	dfs = func(start int) {
		if len(cur) == k {
			out = append(out, append([]int(nil), cur...))
			return
		}
		for i := start; i <= n; i++ {
			cur = append(cur, i)
			dfs(i + 1)
			cur = cur[:len(cur)-1]
		}
	}
	dfs(1)
	return out
}
```

The pick / not-pick pair is still there, just rewritten:

```text
subsets (binary form)              combinations (loop form)
------------------------------     -----------------------------------------
exclude nums[i]: dfs(i+1)          skip i: the next sibling starts after i
include nums[i]: take, dfs(i+1)    take i: append, dfs(i+1), pop
```

But that table hides the timing. In the loop code, a single iteration is **not** pick and skip. A single iteration is only the pick branch:

```go
for i := start; i <= n; i++ {
	cur = append(cur, i)        // pick i for this slot
	dfs(i + 1)                 // explore every answer that includes this pick
	cur = cur[:len(cur)-1]     // undo the pick so the next sibling is clean
}
```

The **skip** happens between iterations, after undo. When the `i=1` branch finishes and the loop increments to `i=2`, the next branch is now saying: "for this same output slot, do not use `1`; try `2` instead." The pop did not skip `1`; the pop merely removed `1` so the sibling branch can start from the same clean `cur`.

Trace `n=4, k=2`:

```text
dfs(1), cur=[]
  i=1: append 1              cur=[1]      // pick 1 as first slot
       dfs(2) emits [1,2], [1,3], [1,4]
       pop 1                 cur=[]       // cleanup, not the skip

  i=2: append 2              cur=[2]      // this sibling skipped 1 as first slot
       dfs(3) emits [2,3], [2,4]
       pop 2                 cur=[]

  i=3: append 3              cur=[3]      // this sibling skipped 1 and 2 as first slot
       dfs(4) emits [3,4]
       pop 3                 cur=[]
```

So yes: when `i=1`, we already added `1` to the solution. That branch is the **include/pick 1** branch. The **skip 1** branch is the next sibling branch, `i=2`, which can only run correctly because the previous branch popped `1` first.

Passing `i+1` (not `start+1`) into the next call enforces strictly increasing indexes. Once this branch picked `2`, the later slots may only pick from `3..n`; that is what makes `[2,1]` unreachable and keeps combinations from becoming permutations.

**Problem sets created**

- [Combinations](https://leetcode.com/problems/combinations/)
- [Combination Sum](https://leetcode.com/problems/combination-sum/) (reuse allowed: recurse with `i`, not `i+1`)
- [Letter Combinations of a Phone Number](https://leetcode.com/problems/letter-combinations-of-a-phone-number/) (loop over letters instead of indexes)

## Variation B2: Prune The Loop Bound

> **Problem statement**
>
> Same as B1: given `n` and `k`, return all `k`-sized combinations from `1..n`. ([Combinations](https://leetcode.com/problems/combinations/))

```text
Input:  n = 4, k = 2
Output: [[1,2],[1,3],[1,4],[2,3],[2,4],[3,4]]
```

B1 is already correct. B2 does **not** change the output. It only stops the loop from starting a sibling branch that cannot possibly fill the remaining slots.

In B1, this frame:

```text
dfs(start), cur already has len(cur) values
```

is choosing the next value. Suppose there are `need := k - len(cur)` slots still empty. If this frame tries `i`, then the only values available for this slot and all later slots are:

```text
i, i+1, i+2, ..., n
```

That pool has `n - i + 1` values. For the branch to have any chance, the pool must be at least as large as the number of empty slots:

```text
n - i + 1 >= need
```

Rearrange it to get the last useful `i`:

```text
i <= n - need + 1
```

So the loop should stop at `last := n - need + 1`:

```go
func combine(n, k int) [][]int {
	var out [][]int
	var cur []int
	var dfs func(start int)
	dfs = func(start int) {
		if len(cur) == k {
			out = append(out, append([]int(nil), cur...))
			return
		}

		need := k - len(cur)
		last := n - need + 1
		for i := start; i <= last; i++ {
			cur = append(cur, i)
			dfs(i + 1)
			cur = cur[:len(cur)-1]
		}
	}
	dfs(1)
	return out
}
```

Concrete frame: `n=6`, `k=4`, `cur=[1]`, so `start=2` and `need=3`.

```text
next i   values available for this slot + later slots   can fill 3 slots?
------   ---------------------------------------------   -----------------
2        [2,3,4,5,6]                                     yes
3        [3,4,5,6]                                       yes
4        [4,5,6]                                         yes, exactly
5        [5,6]                                           no
6        [6]                                             no
```

So this frame should loop only over `2,3,4`. Starting with `5` or `6` would append a value, recurse, and then discover there are not enough numbers left. B2 prevents those dead branches before the `append`.

This is the key difference from B1:

```go
// B1: correct, but tries impossible late siblings.
for i := start; i <= n; i++ {
	...
}

// B2: same output, but only starts siblings that can still finish.
need := k - len(cur)
last := n - need + 1
for i := start; i <= last; i++ {
	...
}
```

It is the same combination loop with a tighter stop condition.

Diff from B1:

```diff
- for i := start; i <= n; i++ {
+ need := k - len(cur)
+ for i := start; i <= n-need+1; i++ {
```

The runtime is still output-bound because we must copy every emitted combination: `O(C(n,k) * k)`. The prune removes calls that emit nothing.

**Problem sets created**

- [Combinations](https://leetcode.com/problems/combinations/) at full marks
- [Combination Sum II](https://leetcode.com/problems/combination-sum-ii/), [Combination Sum III](https://leetcode.com/problems/combination-sum-iii/) (sorted input: `break` once the sum overshoots)

## Variation B3: Duplicates — Skip Equals At The Same Depth

> **Problem statement**
>
> Given an array `nums` that may contain duplicates, return all unique subsets. ([Subsets II](https://leetcode.com/problems/subsets-ii/))

```text
Input:  nums = [1,2,2]
Output: [[],[1],[1,2],[1,2,2],[2],[2,2]]
```

The output is judged by values, but the recursion walks array positions. With `[1,1,2]`, the first `1` and second `1` are different positions but the same value. If both positions are allowed to start sibling branches at the same depth, they produce duplicate subsets.

The loop skeleton is still B1-style choose, recurse, undo. The difference is that Subsets II emits at every frame because every prefix is a valid subset:

```go
sort.Ints(nums)
var dfs func(start int)
dfs = func(start int) {
	out = append(out, append([]int(nil), cur...))
	for i := start; i < len(nums); i++ {
		if i > start && nums[i] == nums[i-1] {
			continue // duplicate sibling at this depth
		}
		cur = append(cur, nums[i])
		dfs(i + 1)
		cur = cur[:len(cur)-1]
	}
}
```

The duplicate rule is:

```text
Within one loop invocation, if this value already appeared as an earlier sibling,
skip this sibling before append.
```

That is exactly this line:

```diff
+ if i > start && nums[i] == nums[i-1] {
+     continue
+ }
```

Use labels to separate positions from values:

```text
nums = [1a, 1b, 2]

dfs(0), cur=[]
  i=0: pick 1a
       dfs(1) emits [1a], [1a,1b], [1a,2], [1a,1b,2]
       pop 1a

  i=1: would pick 1b as the first value
       skip, because 1a already owned the "first value is 1" sibling subtree

  i=2: pick 2
       dfs(3) emits [2]
       pop 2
```

Now look inside the branch that already picked `1a`:

```text
dfs(1), cur=[1a]
  emits [1a] on entry

  i=1: pick 1b
       dfs(2) emits [1a,1b], [1a,1b,2]
       pop 1b

  i=2: pick 2
       dfs(3) emits [1a,2]
       pop 2
```

Here `i=1` is allowed because `i == start`. In this new frame, `1b` is the first sibling being offered. It is not duplicating an earlier sibling at this depth. That is how `[1,1]` remains reachable.

So `i > start`, not `i > 0`, means:

```text
i > start: this is not the first sibling in the current loop.
nums[i] == nums[i-1]: this sibling has the same value as the previous sibling.
both true: this sibling would open a duplicate subtree, so continue before append.
```

The `continue` is a prune before pick. There is no pop on that path because nothing was appended.

**Problem sets created**

- [Subsets II](https://leetcode.com/problems/subsets-ii/)
- [Combination Sum II](https://leetcode.com/problems/combination-sum-ii/)

### Interview Moves For B1-B3

These tricks are easy to miss because the code does not say "skip" out loud. Train yourself to ask frame-level questions instead of line-level questions.

**Move 1: Name the siblings of this frame.**

In loop backtracking, one `dfs(start)` frame is not deciding the whole array. It is offering sibling choices for **one position in the output**.

```text
dfs(start), cur=[...]
  sibling 1: pick start
  sibling 2: pick start+1
  sibling 3: pick start+2
```

When sibling 2 runs, sibling 1 is already over and undone. That is why sibling 2 represents "do not use sibling 1's value for this output position." The skip is not a line; it is the fact that the next sibling starts from the restored `cur`.

Interview cue: if the output is a list of choices and order does not matter, think "siblings for the next output slot."

**Move 2: Treat `pop` as cleanup, not logic.**

This line:

```go
cur = cur[:len(cur)-1]
```

does not mean skip. It restores the invariant:

```text
Before each loop iteration, cur is exactly the prefix owned by this frame.
```

If that invariant is true, each sibling can start clean. If it is false, sibling branches contaminate each other.

Interview cue: say, "append chooses the edge, recursion explores it, pop restores the frame for the next sibling."

**Move 3: Derive pruning from seats and candidates.**

For fixed-size combinations, do not memorize `n - (k-len(cur)) + 1`. Ask:

```text
How many seats are empty?      need = k - len(cur)
If I start at i, how many candidates remain?   n - i + 1
Can this branch ever finish?   n - i + 1 >= need
```

Then rearrange:

```text
i <= n - need + 1
```

Interview cue: fixed output length means there is probably a "not enough remaining candidates" prune.

**Move 4: For duplicates, ask who owns the subtree.**

After sorting, equal values become adjacent. At one loop depth:

```text
first 1 sibling   owns all subsets whose next value is 1
second 1 sibling  would rebuild the same subtree
```

So skip the second equal sibling before append:

```go
if i > start && nums[i] == nums[i-1] {
	continue
}
```

The condition is not "never use equal values." It is "never start the same value twice as siblings in one frame." Equal values deeper in the same branch are still valid.

Interview cue: duplicates in input plus unique output usually means "sort, then skip duplicate siblings."

**Move 5: Identify the knob before writing code.**

Most nearby problems are the same loop with one knob changed:

| Problem shape | Code knob | Example |
| --- | --- | --- |
| No reuse of a picked value | recurse with `dfs(i+1)` | Combinations, Subsets II |
| Reuse allowed | recurse with `dfs(i)` | Combination Sum |
| Fixed number of picks | stop at `len(cur) == k`, prune by `need` | Combinations, Combination Sum III |
| Target sum | track remaining sum, stop at `remain == 0` | Combination Sum |
| Sorted positive candidates | `break` when `candidate > remain` | Combination Sum II |
| Duplicate input, unique output | sort + skip duplicate siblings | Subsets II, Combination Sum II |
| Order matters | remove `start`, use `used[]` or swaps | Permutations |
| Pick a piece, not one element | loop over cut endpoints | Palindrome Partitioning, Restore IP Addresses |

The reliable interview script:

```text
1. What does one frame choose: next slot, next cut, next cell, or next unused item?
2. Are siblings allowed to reuse earlier indexes?
3. Is output order meaningful, or should I force increasing index order?
4. Can a branch still finish with the remaining candidates?
5. If values repeat, would equal siblings open the same subtree?
```

Answer those five before coding. B1-B3 all follow from the same sibling-loop model.

## Variation B4: Order Matters — Permutations

**What we tweak:** the loop no longer starts at `start`. Every frame scans all of `nums` and skips positions already used, because order now matters.

> **Problem statement**
>
> Given an array `nums` of distinct integers, return all permutations. ([Permutations](https://leetcode.com/problems/permutations/))

```text
Input:  nums = [1,2,3]
Output: [[1,2,3],[1,3,2],[2,1,3],[2,3,1],[3,1,2],[3,2,1]]     (any order)
```

The forward-only pool (`start..n`) is what made each unordered output appear once: after picking `2`, the next frame cannot go back and pick `1`, so `[2,1]` is impossible and only `[1,2]` survives.

Permutations change the question a frame asks. Combinations are a **hallway**: keep walking right so the same unordered set is produced once. Permutations are **seats**: fill slot `0`, then slot `1`, then slot `2`; every slot may choose any card that is not already seated.

```text
Which unused card should I place into the next empty slot?
```

That one sentence explains why `start` must disappear. If slot `0` picks `2`, slot `1` must still be allowed to pick `1`; otherwise `[2,1,3]` can never be produced.

### First approach: `cur` plus `used[]`

Keep two pieces of state:

```text
cur       = the seats already filled, in order
used[i]   = whether original card nums[i] is already sitting in cur
```

The frame contract is:

```text
dfs() fills slot len(cur) using every nums[i] whose used[i] is false.
```

![Permutations of [1,2,3] with cur and used: one tree level per slot, the frame at [2] skips the used card, the root loop places and undoes](assets/recursive-patterns/permutation-used-slots.svg)

The bottom panel of the diagram is the root call:

```text
dfs(), cur=[]
```

This frame owns **slot 0** because `len(cur) == 0`. Its loop first tries `i=0`, so it puts `nums[0] = 1` into slot 0 and calls `dfs()`. That recursive call does not return after one permutation; it returns only after every permutation starting with `[1]` has been emitted.

When that child call returns, execution resumes in the same root frame, immediately after `dfs()`:

```go
cur = cur[:len(cur)-1]
used[i] = false
```

These two lines do not choose `2`. They only restore the root frame to its clean state:

```text
cur=[]                 // slot 0 is empty again
used=[false,false,false]
```

Now the root frame's loop is still alive, so it advances to the next sibling, `i=1`, and puts `nums[1] = 2` into the same slot 0. That is how other array elements get a turn as the first element. The sequence is:

```text
pick 1 for slot 0 -> explore all [1, ...] -> undo -> pick 2 for slot 0
pick 2 for slot 0 -> explore all [2, ...] -> undo -> pick 3 for slot 0
```

So `used` does not mean "this value is globally forbidden." It means "this exact input position is already in the current partial permutation." The undo removes the current path's claim so the next sibling can reuse that card in a different position.

```go
used := make([]bool, len(nums))
var dfs func()
dfs = func() {
	if len(cur) == len(nums) {
		out = append(out, append([]int(nil), cur...))
		return
	}
	for i := 0; i < len(nums); i++ {
		if used[i] {
			continue
		}
		used[i] = true
		cur = append(cur, nums[i])
		dfs()
		cur = cur[:len(cur)-1]
		used[i] = false
	}
}
```

Diff from B1:

```diff
- for i := start; i <= n; i++ {         // combinations: only move right
+ for i := 0; i < len(nums); i++ {      // permutations: reopen the full pool
+     if used[i] { continue }           // but not cards already seated
+     used[i] = true
      ...
+     used[i] = false
```

The memory trick for the first approach:

```text
Combination = hallway: walk right through the input with start.
Permutation = seats: reopen all cards each slot, but skip used cards.
```

This is the practical difference between `dfs()` and `dfs(i+1)`:

```text
Combination call:  dfs(i+1)
Meaning:           "next slot may only use cards to the right of i"
Effect:            [2,1,...] is impossible after picking 2

Permutation call:  dfs()
Meaning:           "next slot scans the whole array again"
Effect:            [2,1,...] is possible, unless card 1 is already used on this path
```

For combinations, the **argument** carries the fence. For permutations, there is no fence; the current slot is implicit in `len(cur)`, and `used[]` is the only thing that blocks reuse inside the same path.

### Second approach: in-place swap

The swap version is the same idea, but it stores the seating chart inside `nums` instead of using `cur` and `used[]`.

At frame `slot`, split the array into two zones:

```text
nums[0 .. slot-1]     locked prefix = seats already filled
nums[slot .. n-1]     open suffix   = cards not used yet
```

![With nums = [2,1,3] and slot 1, the prefix is locked and the suffix is open; each j swaps in, recurses and swaps back](assets/recursive-patterns/permutation-swap-zones.svg)

Now there is no `used[]` because the used cards are physically sitting in the locked prefix. There is no separate `cur` because the prefix of `nums` itself is the current partial permutation.

At frame `slot`, try every candidate `j` in the open suffix:

```text
1. swap nums[j] into nums[slot]      // seat that card
2. recurse to fill slot+1
3. swap back                        // restore the open suffix for the next sibling
```

![Permutations of [1,2,3] by swapping into each slot: three slot-0 swaps, two slot-1 swaps each, six leaves](assets/recursive-patterns/permutation-swap.svg)

```go
var dfs func(slot int)
dfs = func(slot int) {
	if slot == len(nums) {
		out = append(out, append([]int(nil), nums...))
		return
	}
	for j := slot; j < len(nums); j++ {
		nums[slot], nums[j] = nums[j], nums[slot] // seat nums[j]
		dfs(slot + 1)
		nums[slot], nums[j] = nums[j], nums[slot] // unseat it
	}
}
```

The two versions are equivalent:

| `used[]` version | swap version |
| --- | --- |
| `cur` stores the filled prefix | `nums[0..slot-1]` stores the filled prefix |
| `used[]` marks cards already seated | the locked prefix physically contains seated cards |
| loop scans all indexes and skips used ones | loop scans only the open suffix |
| undo = pop + `used[i]=false` | undo = swap back |

Remember the difference:

```text
used[] version: keep the original nums fixed; track seated cards separately.
swap version:  move seated cards into the front of nums; the prefix is the used set.
```

For duplicates ([Permutations II](https://leetcode.com/problems/permutations-ii/): `[1,1,2]` gives `[[1,1,2],[1,2,1],[2,1,1]]`), the B3 skip returns with one extra condition:

```diff
  sort.Ints(nums)
  if used[i] { continue }
+ if i > 0 && nums[i] == nums[i-1] && !used[i-1] { continue }
```

**Why `!used[i-1]`:** it forces equal values to be consumed left to right. If the previous equal element is *not* in the current path, an earlier branch already built this exact permutation starting from it.

**Problem sets created**

- [Permutations](https://leetcode.com/problems/permutations/), [Permutations II](https://leetcode.com/problems/permutations-ii/)

### Checkpoint: One Template, Three Knobs

B1–B4 use one loop with three settings: the pool bound, the reuse index, and the duplicate skip:

| Variant                    | Knob                                                    |
| -------------------------- | ------------------------------------------------------- |
| subsets / combinations     | pool moves forward: recurse with `i+1`                  |
| element reuse allowed      | recurse with `i` ([Combination Sum](https://leetcode.com/problems/combination-sum/)) |
| duplicates in input        | sort + skip `i > start && nums[i] == nums[i-1]`         |
| order matters              | full pool every frame + `used[]` (or in-place swap)     |
| order matters + duplicates | sort + `used[i]` skip + `!used[i-1]` skip               |

The nine named problems (Subsets / Combinations / Permutations, each × unique / duplicates / reuse) are different settings of one function. Choose the settings from the problem statement and the code follows.

## Variation B5: Name The Invariant — Feasibility In O(1)

**What we tweak:** the `feasible` check. Until now a choice was valid or not **by simple bookkeeping**: the element unused (B4), the pool still big enough (B2). Now a choice can conflict with *any earlier choice*, so feasibility means checking against everything already placed.

> **Problem statement**
>
> Given an integer `n`, place exactly `n` queens on an `n × n` chessboard. A queen attacks every square in its row, column, and both diagonal directions. Return every board placement where no two queens attack each other. ([N-Queens](https://leetcode.com/problems/n-queens/))

```text
Input:  n = 4
Output: [[".Q..","...Q","Q...","..Q."],
         ["..Q.","Q...","...Q",".Q.."]]
```

First reduce the board to the backtracking shape. We place queens **row by row**:

```text
dfs(r) = place queens for rows r, r+1, ..., n-1
```

One frame owns one row. At row `r`, the only question is:

```text
Which column c can hold this row's queen?
```

This row-by-row choice already prevents row conflicts. We never need `rows[]`, because the recursion itself guarantees exactly one queen in each previous row and at most one queen in the current row.

The hard part is checking whether `(r,c)` conflicts with queens in earlier rows. The naive check scans every placed queen:

```text
for each old queen (oldR, oldC):
    same column?    oldC == c
    same diagonal?  abs(oldR-r) == abs(oldC-c)
```

That works, but it costs `O(n)` for every candidate square. B5's move is: **name the attack lines**, then keep those lines in boolean arrays.

![N-Queens row choice and diagonal ids](assets/recursive-patterns/nqueens-invariants.svg)

There are only three conflicts left to remember:

| Conflict line | Why it identifies an attack line | Boolean array |
| --- | --- | --- |
| Column | all cells in column `c` share the same `c` | `cols[c]` |
| `\` diagonal | moving down-right changes `(r,c)` to `(r+1,c+1)`, so `r-c` stays constant | `d1[r-c+n]` |
| `/` diagonal | moving down-left changes `(r,c)` to `(r+1,c-1)`, so `r+c` stays constant | `d2[r+c]` |

The diagonal arrays are lookup tables indexed by diagonal ID.

For `d1`, the raw ID is `r-c`. It can be negative:

```text
n = 4
(0,1), (1,2), (2,3) are on the same \ diagonal.
r-c = -1 for all three.
```

Array indexes cannot be negative, so shift by `+n`:

```text
d1 index = r - c + n
```

Since `r-c` ranges from `-(n-1)` to `+(n-1)`, `r-c+n` ranges from `1` to `2*n-1`. That is why `make([]bool, 2*n)` is enough: valid indexes are `0..2*n-1`, with index `0` simply unused. A tighter version could use `r-c+n-1` with length `2*n-1`, but `+n` is easier to remember.

For `d2`, the raw ID is already non-negative:

```text
(0,1), (1,0) are on the same / diagonal.
r+c = 1 for both.
```

So:

```text
d2 index = r + c
```

For `d2`, `r+c` ranges from `0` to `2*n-2`, so `make([]bool, 2*n)` is also enough.

The invariant:

```text
Before dfs(r), cols/d1/d2 describe every attack line occupied
by queens already placed in rows 0..r-1.
```

So a candidate `(r,c)` is legal exactly when all three attack lines are currently empty:

![N-Queens pruning](assets/recursive-patterns/nqueens-pruning.svg)

```go
cols := make([]bool, n)
d1 := make([]bool, 2*n) // indexed by r-c+n
d2 := make([]bool, 2*n) // indexed by r+c

var dfs func(r int)
dfs = func(r int) {
	if r == n {
		emit()
		return
	}
	for c := 0; c < n; c++ {
		if cols[c] || d1[r-c+n] || d2[r+c] {
			continue
		}
		cols[c], d1[r-c+n], d2[r+c] = true, true, true
		dfs(r + 1)
		cols[c], d1[r-c+n], d2[r+c] = false, false, false
	}
}
```

The set/unset lines are the same backtracking invariant as `used[]` in permutations:

```text
choose  (r,c): mark its column and two diagonals occupied
explore row r+1
unchoose: remove those marks so the next column sibling starts clean
```

The difference from permutations is only the feasibility rule. There, "can I pick this card?" was `!used[i]`. Here, "can I place this queen?" is `!cols[c] && !d1[r-c+n] && !d2[r+c]`.

Diff from the B seed:

```diff
- if !feasible(state, choice) { continue }   // opaque check
+ if cols[c] || d1[r-c+n] || d2[r+c] { continue }  // named invariants, O(1)
```

**Problem sets created**

- [N-Queens](https://leetcode.com/problems/n-queens/), [N-Queens II](https://leetcode.com/problems/n-queens-ii/)
- [Sudoku Solver](https://leetcode.com/problems/sudoku-solver/) (row / column / box occupancy sets)

## Variation B6: The Input Is The State

**What we tweak:** where the shared state lives. Every variation so far kept the current path in a separate structure (`cur`, `used[]`, `cols/d1/d2`). Here that would be a whole visited matrix, but the input grid has room to store it.

> **Problem statement**
>
> Given a grid of letters and a word, decide whether the word can be traced through horizontally or vertically adjacent cells, using no cell twice. ([Word Search](https://leetcode.com/problems/word-search/))

```text
Input:  board = [["A","B","C","E"],
                 ["S","F","C","S"],
                 ["A","D","E","E"]], word = "ABCCED"
Output: true
```

Overwrite the cell with a sentinel while the search is past it, and restore it on the way back, so the board itself records the current path:

```go
var dfs func(r, c, k int) bool
dfs = func(r, c, k int) bool {
	if k == len(word) {
		return true
	}
	if r < 0 || c < 0 || r >= R || c >= C || board[r][c] != word[k] {
		return false
	}
	save := board[r][c]
	board[r][c] = '#' // choose: mark visited in place
	found := dfs(r+1, c, k+1) || dfs(r-1, c, k+1) ||
		dfs(r, c+1, k+1) || dfs(r, c-1, k+1)
	board[r][c] = save // unchoose
	return found
}
```

Diff from the B seed:

```diff
- apply(state, choice)     // separate visited structure
+ board[r][c] = '#'        // the board is the visited structure
- undo(state, choice)
+ board[r][c] = save
```

The argument-vs-shared rule from Seed B applies: `(r, c, k)` are arguments, so position and progress backtrack for free — only the board is shared, so only the board gets the save/restore pair.

Also note the contract changed from *emit all* to *does one exist* — the four directions are combined with `||`, which short-circuits the moment any arm succeeds. The DP bridge and the loop section below cover that change.

**Problem sets created**

- [Word Search](https://leetcode.com/problems/word-search/)
- Flood fill, number of islands (DFS marking), [Unique Paths III](https://leetcode.com/problems/unique-paths-iii/)

## Variation B7: Loop Over The Cut, Not The Element

**What we tweak:** what a choice consumes. Every choice so far took exactly one element or one cell. Cutting problems take a variable-length **run**: the choice is where the current piece *ends*, and recursion resumes just past it.

> **Problem statement**
>
> Given a string `s`, split it so that every piece is a palindrome; return all such partitions. ([Palindrome Partitioning](https://leetcode.com/problems/palindrome-partitioning/))

```text
Input:  s = "aab"
Output: [["a","a","b"],["aa","b"]]
```

![dfs on "aab" tries pieces a, aa, aab; the palindrome pieces give [a,a,b] and [aa,b]](assets/recursive-patterns/partition-cuts.svg)

Same loop as B1 — but each iteration commits a whole substring `s[i..k]` instead of one element, and feasibility judges the piece:

```go
// dfs(i) emits every palindrome partition of s[i..].
var dfs func(i int)
dfs = func(i int) {
	if i == len(s) {
		out = append(out, append([]string(nil), cur...))
		return
	}
	for k := i; k < len(s); k++ {
		if !isPalin(s, i, k) {
			continue // feasibility prune on the piece
		}
		cur = append(cur, s[i:k+1])
		dfs(k + 1)
		cur = cur[:len(cur)-1]
	}
}
```

Diff from B1:

```diff
- for i := start; i <= n; i++ {     // choose the next element
-     cur = append(cur, i)
-     dfs(i + 1)
+ for k := i; k < len(s); k++ {     // choose where the current piece ends
+     if !isPalin(s, i, k) { continue }
+     cur = append(cur, s[i:k+1])
+     dfs(k + 1)                    // resume after the piece
```

The same shape with a piece-length loop and a validity predicate gives [Restore IP Addresses](https://leetcode.com/problems/restore-ip-addresses/): `for length := 1; length <= 3; length++`, prune on leading zeros and `> 255`, stop at exactly 4 parts.

The interval flavor generalizes the cut to *both* ends: `f(l, r)` picks a split point `k` inside `[l, r]` and combines with `+` / `max` instead of emitting. That is [Burst Balloons](https://leetcode.com/problems/burst-balloons/), Matrix Chain Multiplication, Optimal BST — interval DP once memoized.

**Problem sets created**

- [Palindrome Partitioning](https://leetcode.com/problems/palindrome-partitioning/)
- [Restore IP Addresses](https://leetcode.com/problems/restore-ip-addresses/)
- [Word Break](https://leetcode.com/problems/word-break/) (next section), [Burst Balloons](https://leetcode.com/problems/burst-balloons/)

---

## The DP Bridge: Change What The Leaf Returns

The decision tree stays identical through this whole section. Only the contract at the leaf changes — and that change turns backtracking into dynamic programming.

![Pick / not-pick recursion](assets/recursive-patterns/pick-not-pick.svg)

**Step 1 — from *emit all* to *does one exist*.** Subset sum:

```go
// can(i, target) := can a subset of nums[i..] sum to target?
var can func(i, target int) bool
can = func(i, target int) bool {
	if target == 0 {
		return true
	}
	if i == len(nums) || target < 0 {
		return false
	}
	return can(i+1, target-nums[i]) || can(i+1, target)
}
```

Diff from Subsets:

```diff
- if i == len(nums) { out = append(out, copy of cur); return }
+ if target == 0 { return true }
+ if i == len(nums) || target < 0 { return false }
- dfs(i+1); append; dfs(i+1); pop      // walk everything, emit at leaves
+ return can(i+1, target-nums[i]) || can(i+1, target)  // include || exclude
```

No `cur`, no undo — nothing is mutated, so there is nothing to restore. The `||` short-circuits: the exclude branch never runs if include succeeds.

**Step 2 — from *exists* to *count*.** Swap the combiner:

```diff
- return can(i+1, target-nums[i]) || can(i+1, target)
+ return count(i+1, target-nums[i]) + count(i+1, target)
```

The base case must tighten with it: counting `1` at `target == 0 && i == len(nums)` counts subsets that use the full index range; counting at bare `target == 0` counts prefixes. **The exact base case is part of the contract**, and getting it wrong causes off-by-one answers.

**Step 3 — from *count* to *best*.** 0/1 Knapsack:

```go
// best(i, cap) := max value achievable from items[i..] with capacity cap.
var best func(i, cap int) int
best = func(i, cap int) int {
	if i == n {
		return 0
	}
	skip := best(i+1, cap)
	if w[i] > cap {
		return skip
	}
	return max(skip, v[i]+best(i+1, cap-w[i]))
}
```

```diff
- return A + B        // count
+ return max(A, B)    // best
```

One tree, four contracts: `emit` → `||` → `+` → `max`. Recognizing which combiner the problem statement is asking for ("list all" / "does there exist" / "how many ways" / "what is the best") is faster than recognizing the problem.

## Memoization: Cache The Pure States

**What we tweak:** nothing about the recursion — we add a cache keyed on the arguments.

This is legal only when the function is a **pure function of its arguments**: two calls with equal arguments must give equal answers, whenever they happen. `can(i, target)` qualifies; a backtracking frame that reads a shared `cur` does not.

![Overlapping subproblems → memo](assets/recursive-patterns/memoization.svg)

**Word Break** — B7's cut loop, contract "does any valid partition exist", state is just `i`:

```go
memo := map[int]bool{}
var dfs func(i int) bool
dfs = func(i int) bool {
	if i == len(s) {
		return true
	}
	if v, ok := memo[i]; ok {
		return v
	}
	for k := i; k < len(s); k++ {
		if dict[s[i:k+1]] && dfs(k+1) {
			memo[i] = true
			return true
		}
	}
	memo[i] = false
	return false
}
```

Diff — three lines turn exponential into `O(n²)` calls:

```diff
  var dfs func(i int) bool
  dfs = func(i int) bool {
      if i == len(s) { return true }
+     if v, ok := memo[i]; ok { return v }
      for k := i; k < len(s); k++ {
          if dict[s[i:k+1]] && dfs(k+1) {
+             memo[i] = true
              return true
          }
      }
+     memo[i] = false
      return false
  }
```

**Identifying the state dimension is the first DP move.** Ask what `f` depends on: Word Break depends on `i` alone (1-D memo); knapsack on `(i, cap)`; LCS on `(i, j)`; interval problems on `(l, r)`.

## Bottom-Up: Fill States In Dependency Order

Memoized recursion and the iterative table are the same DP; the table just makes the dependency direction explicit. The three-step bridge, on Fibonacci:

```go
// 1. Recursion:      fib(n) = fib(n-1) + fib(n-2)          O(2^n) calls
// 2. Memoize on n:   each state computed once               O(n) states
// 3. Bottom-up:      fill increasing n
dp := make([]int, n+1)
dp[1] = 1
for i := 2; i <= n; i++ {
	dp[i] = dp[i-1] + dp[i-2]
}
```

Two inputs give a 2-D grid — **Longest Common Subsequence**, `lcs(i, j) :=` LCS length of `s[..i]` and `t[..j]`:

![Two-input recursion grid](assets/recursive-patterns/two-input-grid.svg)

```go
for i := 1; i <= n; i++ {
	for j := 1; j <= m; j++ {
		if s[i-1] == t[j-1] {
			dp[i][j] = 1 + dp[i-1][j-1]
		} else {
			dp[i][j] = max(dp[i-1][j], dp[i][j-1])
		}
	}
}
```

Each cell reads up, left, and up-left — so both loops run forward. The loop order is not a convention; it is read off the recurrence.

**When memoization fails** — the purity test breaks two common ways:

- The recursion reads mutated shared state (a path buffer, a marked board). The arguments no longer determine the answer; the cache key is wrong. Either widen the key (usually too expensive) or rewrite without mutation.
- Graph DFS with cycles. Without a `visiting` marker the recursion never terminates; with one, you are doing DP over a topological order, and cycles mean there isn't one.

**Problem sets created**

- [Word Break](https://leetcode.com/problems/word-break/), [Climbing Stairs](https://leetcode.com/problems/climbing-stairs/), [Decode Ways](https://leetcode.com/problems/decode-ways/) — pure in `i`
- [Longest Common Subsequence](https://leetcode.com/problems/longest-common-subsequence/), [Edit Distance](https://leetcode.com/problems/edit-distance/) — pure in `(i, j)`
- [Partition Equal Subset Sum](https://leetcode.com/problems/partition-equal-subset-sum/), [Target Sum](https://leetcode.com/problems/target-sum/) — pure in `(i, target)`
- [Burst Balloons](https://leetcode.com/problems/burst-balloons/) — pure in `(l, r)`

---

## Sizing A Recursion Before Running It

Two numbers, always quoted separately:

```text
work  = number of tree nodes × work per node
memory = stack depth (+ output, + memo)
```

| Shape                          | Size                                       | Instances                                            |
| ------------------------------ | ------------------------------------------ | ---------------------------------------------------- |
| branching `b`, depth `d`       | `O(b^d)` nodes                             | subset tree `2^n`, phone letters `4^n`, N-Queens `≤ n!` |
| emit-all                       | output size is the floor                   | subsets `2^n · n`, permutations `n! · n`, combinations `C(n,k) · k` |
| memoized                       | `#states × per-state transition cost`      | Word Break `n × n`, knapsack `nW × 1`, LCS `nm × 1`, interval DP `n² × n` |
| recursion on `n` tree nodes    | `O(n)` nodes, depth = height               | every Seed A tree problem                            |
| halving, both branches, linear combine | `T(n) = 2T(n/2) + n → n log n`     | merge sort, count inversions                         |
| halving, one branch            | `T(n) = T(n/2) + n → n` avg (`+1 → log n`) | quickselect (binary search)                          |

Three habits behind the table:

- **Un-memoized:** count leaves as `branching^depth`, multiply by per-node work (the copy at an emit leaf costs the `·n`). Pruning tightens the constant, not the shape — quote the bound, then say pruning is what makes it run.
- **Memoized:** ignore the tree entirely. Count distinct argument tuples, multiply by the cost of one call body. Word Break: `n` states × `O(n)` cut loop = `O(n²)`.
- **Emit-all:** you cannot beat the size of what you print. Quote output-sensitive complexity and move on.

Stack depth is its own sentence: `n` for sticks and skewed trees, `log n` balanced, answer-length for decision trees. Say it without being asked.

## Reading Recursion Inside A Loop

This is where recursion code is most confusing. The fix is keeping two axes separate:

- **Vertical** (the call): descend into a child frame, run its *entire* subtree, come back with one value.
- **Horizontal** (the loop): siblings under this frame, executed left to right. The loop is the branching factor.

![Loop body fans out across siblings; recursion descends into each](assets/recursive-patterns/loop-as-fanout.svg)

One frame, annotated:

```go
func dfs(state) X {
	if base(state) {
		return baseValue
	}
	for _, choice := range candidates(state) {
		apply(state, choice)
		r := dfs(next(state, choice)) // ↓ entire subtree runs, then control returns HERE
		use(r, choice)                // combine r per the contract
		undo(state, choice)
	}
	return finalValue // identity element of the combiner
}
```

What does `dfs(...)` return? Whatever the contract promised — do not trace it. The loop's only job is combining returned values, and there are exactly four ways:

| Pattern          | Loop body                          | After the loop   | Problem family                                   |
| ---------------- | ---------------------------------- | ---------------- | ------------------------------------------------ |
| A: Aggregate     | `ans += dfs(child)`                | `return ans`     | Climbing Stairs, Decode Ways, count paths        |
| B: Short-circuit | `if dfs(child) { return true }`    | `return false`   | Word Search, trie wildcard, Sudoku               |
| C: Best-so-far   | `best = max(best, dfs(child))`     | `return best`    | Longest Increasing Path, longest univalue path   |
| D: Side effect   | `dfs(child)` (return unused)       | (none)           | Subsets, Permutations, letter combinations       |

Read the pattern off the problem statement: "how many ways" → A; "does there exist" → B; "what is the best" → C; "list all" → D. These are the same four combiners as the DP bridge — `+`, `||`, `max`, emit — seen from inside the loop.

### The short-circuit cascade

![Return inside the loop snaps the entire ancestor chain shut](assets/recursive-patterns/short-circuit-return.svg)

```go
func pathExists(node *T, target int) bool {
	if node == nil {
		return false
	}
	if node.Val == target {
		return true
	}
	for _, c := range node.Children {
		if pathExists(c, target) {
			return true // abandons remaining siblings
		}
	}
	return false // every sibling failed
}
```

`return true` inside the loop does three things in order: kills the remaining siblings of this frame, skips the trailing `return false`, and hands `true` to the caller's loop — which short-circuits *its* siblings too. The whole chain of ancestors returns. This cascade is why backtracking finds *one* answer far faster than enumerating all of them.

### The one bug to never write

```go
for _, c := range node.Children {
	return search(c, target) // BUG: returns after the first child, always
}
```

The `return` fires on the first iteration regardless of the result; siblings are unreachable. Gate it:

```diff
- return search(c, target)
+ if search(c, target) { return true }
  ...
+ return false
```

Rule: an **unconditional** `return f(...)` inside a multi-iteration loop is almost certainly wrong.

### Undo discipline on the success branch

If the recursion only answers yes/no, undo unconditionally after the call. But when the **caller reads the mutated state as the answer** — a Sudoku board holding the solution — undoing on success destroys it:

```go
for d := byte('1'); d <= '9'; d++ {
	if !feasible(r, c, d) {
		continue
	}
	board[r][c] = d
	if solve(next(r, c)) {
		return true // success: leave the digit in place
	}
	board[r][c] = '.' // failure: undo, try the next digit
}
return false
```

Contrast with Subsets, where the leaf snapshotted `cur` into the output, so undoing on every iteration is correct. Two disciplines, both right; pick by asking whether the caller reads the live state afterward.

### Two disguised loops

**Trie wildcard search** ([Design Add and Search Words](https://leetcode.com/problems/design-add-and-search-words-data-structure/)) — pattern B where the branching factor depends on the input character. A letter follows one child (branching 1); a `.` fans out over all existing children:

```go
func (n *Node) search(word string, i int) bool {
	if i == len(word) {
		return n.isEnd
	}
	if ch := word[i]; ch != '.' {
		nxt := n.children[ch-'a']
		return nxt != nil && nxt.search(word, i+1)
	}
	for _, c := range n.children { // fan out on '.'
		if c != nil && c.search(word, i+1) {
			return true
		}
	}
	return false
}
```

The tree is mostly a stick with fan-outs at wildcard positions; worst case `O(26^k · |w|)` for `k` wildcards. No mutation, so no undo — read-only DFS needs no backtracking discipline.

**Regex matching** ([LeetCode 10](https://leetcode.com/problems/regular-expression-matching/)) — no `for` keyword, but `A || B` over two recursive calls *is* a 2-iteration short-circuit loop:

```go
if j+1 < len(p) && p[j+1] == '*' {
	return isMatch(s, p, i, j+2) ||               // consume zero of x
		(firstMatch && isMatch(s, p, i+1, j)) //     consume one of x
}
```

Any disjunction of `dfs(...)` calls reads the same way: each `||` term is one sibling in the recursion tree. Word Search's four directions were already this.

### The five-question checklist

When reading any recursion-in-a-loop code:

1. What does `dfs(...)` promise? One English sentence.
2. What is the loop iterating over — children, choices, cut positions, neighbors?
3. Which of the four patterns consumes the return value?
4. What is mutated, and is the undo unconditional or failure-only?
5. What does the frame return after the loop exits normally? It must be the combiner's identity: `0` for `+`, `false` for `||`, `-inf` for `max`, nothing for emit.

With those five answers, the loop is just the sibling level of the recursion tree.

---

## Converting To Iteration

**Tail recursion** — the recursive call is the frame's last action, so nothing is pending:

```go
func factTail(n, acc int) int {
	if n <= 1 {
		return acc
	}
	return factTail(n-1, n*acc)
}
```

Go does **not** perform tail-call optimization; this still consumes stack. But the tail shape is what a loop conversion mimics: the accumulator becomes a loop variable. Non-tail recursion converts with an explicit stack:

```go
// Iterative in-order traversal.
var st []*T
cur := root
for cur != nil || len(st) > 0 {
	for cur != nil {
		st = append(st, cur)
		cur = cur.Left
	}
	cur = st[len(st)-1]
	st = st[:len(st)-1]
	visit(cur)
	cur = cur.Right
}
```

Convert away from recursion when depth can hit `10^5` (skewed tree, long list), when traversal must suspend and resume (iterators), or when you need `O(1)` space (Morris traversal). Otherwise recursion is fine , but **state the worst-case depth out loud** when you use it.

---

## Common Pitfalls

Most of these are contract bugs:

| Symptom                                          | Root cause                                                                 |
| ------------------------------------------------ | -------------------------------------------------------------------------- |
| Infinite recursion / stack overflow              | Missing base case, or the subproblem is not strictly smaller (`dfs(i)` instead of `dfs(i+1)`). |
| Output slices all identical                      | Emitted `cur` without `append([]T(nil), cur...)`; every entry aliases one backing array. |
| Duplicate subsets / permutations                 | Missing sort + same-depth skip (`i > start && nums[i] == nums[i-1]`).      |
| Stale path after DFS                             | Missing unchoose (`cur = cur[:len(cur)-1]`).                               |
| Sibling branches contaminated                    | Undo missing between loop iterations.                                      |
| Solution vanishes (Sudoku-style)                 | Undid on the success branch when the caller reads live state.              |
| Loop returns after first child                   | Unconditional `return dfs(...)` inside the loop.                           |
| Right answer, exponentially slow                 | Pure state, no memo — or the cache key omits a dimension the answer depends on. |
| Memoized recursion returns wrong answers         | Function reads mutable state that is not part of the key; purity test fails. |
| Parent cannot use the child's return             | Returned the answer instead of the composable value (diameter vs height).  |
| Off-by-one at the base case                      | Base case and recursive case disagree about whether the last element is consumed. |
| `+=` where the contract says exists (or `\|\|` where it says count) | Wrong combiner for the contract.                        |

The diagnostic move when stuck: write the contract on paper, list every dependency of the answer, and confirm each one is either a base case or a strictly smaller call.

## Decision Summary

| If the problem says...                                  | Think...                                             |
| ------------------------------------------------------- | ---------------------------------------------------- |
| summarize a subtree (depth, count, balance)              | post-order return-up, minimal envelope               |
| best path / diameter through nodes                       | return the composable value, harvest `best` aside    |
| find a node / an ancestor relationship                   | found-marker return (LCA shape)                      |
| count pairs across a split                               | divide and conquer; the merge earns the answer       |
| kth / one answer, not all                                | drop a branch (quickselect) or short-circuit          |
| list all subsets / combinations / partitions             | choose–explore–unchoose, copy on emit                |
| input has duplicates, output must not                    | sort + skip equals at the same depth                 |
| order matters                                            | permutation pool: `used[]` or in-place swap          |
| place pieces under constraints                           | name the conflict invariant, prune the loop          |
| cut a string / array into valid pieces                   | loop over cut positions, recurse past the piece      |
| exists / how many / best over the same choices           | pick–not-pick with `\|\|` / `+` / `max`, then memo    |
| answer depends only on `(i)` / `(i,j)` / `(l,r)`         | that tuple is the DP state; memoize, then bottom-up  |
| depth can be huge, or traversal must pause               | explicit stack, or restructure to iteration          |
| "and the complexity?"                                    | un-memoized: `b^depth` × node work; memoized: states × transition; emit-all: output size |

Recognize the variation first. You shouldn't need to remember the problem name.

## Five Problems That Cover The Surface

If you can write each of these in five minutes from a blank file, everything else in this note is a diff:

1. **Maximum Depth of Binary Tree** — post-order, return-up int (A2).
2. **Lowest Common Ancestor** — found-marker return (A4).
3. **Subsets II** — choose–explore–unchoose, same-depth skip (B seed + B3).
4. **Permutations II** — `used[]` + sort + `!used[i-1]` (B4).
5. **Word Break** — cut-position loop + 1-D memo (B7 + the bridge).

## Interview Framing

A good order for explaining a solution:

1. **State the contract.** "Define `f(state) :=` the answer for `state`, assuming `f` works on smaller states."
2. **Name the shape.** "Post-order on the tree; each node combines two child results."
3. **Pick the return envelope.** "The parent needs *height*, not diameter; diameter is harvested as a side effect."
4. **State the base case** — and why it agrees with the recursive case.
5. **Argue progress and complexity.** "Strictly smaller subtrees; `O(n)` work, `O(h)` stack."
6. **Name the edge cases.** Empty input, single node, skewed depth, negatives, duplicates.
7. **Offer the conversion.** "If depth is a concern, this becomes an iterative DFS with an explicit stack."
