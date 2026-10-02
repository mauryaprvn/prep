# Binary Tree, Recreated From One Recursion (Go)



---

## The One Mechanism

Every binary-tree solution in the tag is a single function:

```text
dfs(node, down) -> up
```

`down` is what the parent hands the child. `up` is what the child reports back. While you stand on a node, the call stack holds exactly the path from the root to that node. The siblings of that path are not on the stack.

![While dfs runs on node 15 the call stack holds the path 3, 20, 15; the siblings 9 and 7 are not frames](assets/binary-tree-recreated/recursion-as-pathstack.svg)

Standing on a node, you do two jobs:

1. Answer the question at this node. Use what came from above (`down`) and the results from both children. If the final answer can sit anywhere in the tree, record it in a variable outside the recursion.
2. Report to the parent. Return the one thing the parent can use. This is often less than what job 1 used.

The two jobs answer different questions, so they often use different numbers. Diameter is the clearest case: job 1 adds both sides, and job 2 returns only the longer side.

![Standing on a node: down and both child results arrive; job 1 records the answer, job 2 returns to the parent, and Diameter records 5 but returns 4](assets/binary-tree-recreated/node-two-jobs.svg)

To decide what travels down and what travels up, take one node and ask what its answer depends on:

- Only its ancestors (max so far, sum so far, depth): pass the value down. Count Good Nodes is like this.
- Its subtrees (heights, sums, validity): return the value up. Balanced and Diameter are like this.
- Both: two passes, covered under rerooting.

> [!TIP]
> The wording of a problem hints at the direction. "From the root", "so far", "no ancestor greater" and "root to leaf" usually mean down. "Height of a subtree", "longest path between any two nodes", "subtree sum" and "every subtree" usually mean up.
>
> Max Depth works either way because its answer is a single number. Diameter is only cheap when the call returns up.

---

## Go Baseline

The LeetCode node, and the closure-based DFS we will keep reusing:

```go
type TreeNode struct {
	Val   int
	Left  *TreeNode
	Right *TreeNode
}

func solve(root *TreeNode) int {
	best := 0 // job 1 writes here when the answer can sit anywhere in the tree

	var dfs func(node *TreeNode) int // the return type is job 2: what the parent receives
	dfs = func(node *TreeNode) int {
		if node == nil {
			return 0 // what an empty tree returns: 0 works for a height or a count
		}
		left := dfs(node.Left)
		right := dfs(node.Right)
		_, _ = left, right
		// job 1: use left and right to update best
		// job 2: return what the parent can use
		return 0 // placeholder for job 2, for example 1 + max(left, right) for a height
	}

	dfs(root)
	return best
}
```

The two `return 0` lines are placeholders. Each variation changes the return type, the empty-tree value, and the two jobs. Pick the empty-tree value from what the return value means, never from habit.

---

## Postorder Return: Pick What The Subtree Reports Upward

Diameter needs the height of a node's left side and the height of its right side. There are two ways to get them.

The first is to ask. At every node, call a separate `height()` on each child. Each call walks the whole subtree below that child to count it.

The second is to let the children hand the numbers up. Each child had to work out its own height to finish its own call, so it returns that number and the parent reads it. Nothing is asked twice.

The first way repeats work, because `height()` is called again at every ancestor and walks the same nodes each time. On a chain of 5 nodes, `height()` at node 1 walks 4 nodes, at node 2 walks 3, and so on. Node 5 is walked once for every ancestor above it.

![Top-down height() calls walk the same nodes for every ancestor, 10 walks on a 5-node chain; returning the height visits each node once](assets/binary-tree-recreated/topdown-vs-return.svg)

A chain of `n` nodes costs about `n²/2` walks this way, and a balanced tree costs `n log n`. Returning the height costs `n`.

This is the reason to return values whenever a node's answer depends on what is below it. Max Depth and Min Depth need only the depth so far, so passing `depth` down and updating a global also works for them. Balanced, Max Path Sum and Longest Univalue Path below would repeat the same walks if written top-down.

**Starting algorithm.** The smallest non-trivial postorder function is *height*:

```go
func maxDepth(root *TreeNode) int {
	if root == nil {
		return 0
	}
	return 1 + max(maxDepth(root.Left), maxDepth(root.Right))
}
```

**Invariant:** `dfs(node)` returns the height of the subtree rooted at `node`; `dfs(nil) = 0`.

> **Problem statement.** *[Maximum Depth of Binary Tree](https://leetcode.com/problems/maximum-depth-of-binary-tree/).* Return the number of nodes on the longest root-to-leaf path.

```text
Input:  root = [3,9,20,null,null,15,7]
Output: 3
```

![maxDepth on (3,9,20,null,null,15,7) returns 1, 1, 1, 2, 3 in postorder; each parent waits for both children](assets/binary-tree-recreated/height-postorder.svg)

Each variation below changes one thing about that return value: the operator, what it holds, how many values it has, or what it means.

### Variation 1 — Flip the combining operator

**What we tweak:** `max` becomes `min`.

> **Problem statement.** *[Minimum Depth of Binary Tree](https://leetcode.com/problems/minimum-depth-of-binary-tree/).* Return the number of nodes along the shortest root-to-leaf path.

```text
Input:  root = [3,9,20,null,null,15,7]
Output: 2

Input:  root = [2,null,3,null,4,null,5,null,6]
Output: 5
```

The naive diff is wrong:

```diff
- return 1 + max(maxDepth(root.Left), maxDepth(root.Right))
+ return 1 + min(minDepth(root.Left), minDepth(root.Right))
```

It is wrong because **a nil child is not a leaf**. A node with one child must take the *real* side, not the missing one (`min` would pick the `0` from the absent side and report depth `1`).

![On the right-only chain 2, 3, 4, 5, 6 the naive 1 + min(L, R) returns 1 everywhere; guarding the nil side returns 5](assets/binary-tree-recreated/mindepth-trap.svg)

```go
func minDepth(root *TreeNode) int {
	if root == nil {
		return 0
	}
	if root.Left == nil {
		return 1 + minDepth(root.Right)
	}
	if root.Right == nil {
		return 1 + minDepth(root.Left)
	}
	return 1 + min(minDepth(root.Left), minDepth(root.Right))
}
```

Correct diff from `maxDepth`:

```diff
- return 1 + max(maxDepth(root.Left), maxDepth(root.Right))
+ if root.Left == nil  { return 1 + minDepth(root.Right) }
+ if root.Right == nil { return 1 + minDepth(root.Left) }
+ return 1 + min(minDepth(root.Left), minDepth(root.Right))
```

**Problem set created:** Minimum Depth of Binary Tree (and, by the same shape, "smallest" variants where the missing side must be ignored).

### Variation 2 — Carry a failure flag next to the return

**What we tweak:** `up` becomes `(height, ok)`. The height is still the useful payload; `ok` is a local validity check attached to it.

> **Problem statement.** *[Balanced Binary Tree](https://leetcode.com/problems/balanced-binary-tree/).* Return true if for every node the heights of its two subtrees differ by at most 1.

```text
Input:  root = [3,9,20,null,null,15,7]
Output: true

Input:  root = [1,2,2,3,3,null,null,4,4]
Output: false
```

![On (1,2,2,3,3,null,null,4,4) the root sees heights 3 and 1 and returns (0, false)](assets/binary-tree-recreated/balanced-tuple.svg)

```go
func isBalanced(root *TreeNode) bool {
	var dfs func(*TreeNode) (int, bool)
	dfs = func(node *TreeNode) (int, bool) {
		if node == nil {
			return 0, true
		}
		lh, lok := dfs(node.Left)
		if !lok {
			return 0, false
		}
		rh, rok := dfs(node.Right)
		if !rok {
			return 0, false
		}
		if abs(lh-rh) > 1 {
			return 0, false
		}
		return max(lh, rh) + 1, true
	}
	_, ok := dfs(root)
	return ok
}
```

Diff from `maxDepth`: the return type gained a flag, and a short-circuit reads it.

```diff
- func maxDepth(node) int { ... return 1 + max(l, r) }
+ func dfs(node) (int, bool) {
+     ... if !lok { return 0, false }
+     ... if !rok { return 0, false }
+     if abs(lh-rh) > 1 { return 0, false }
+     return max(lh, rh) + 1, true
+ }
```

**Problem set created:** Balanced Binary Tree; the same "value + validity" return is the shape behind [Maximum Sum BST in Binary Tree](https://leetcode.com/problems/maximum-sum-bst-in-binary-tree/) (Variation 7).

### Variation 3 — A path can bend at a node: return one side, record both

**What we tweak:** `maxDepth` still returns the height. Each node now also works out `l + r`: the length of the path that goes down its left side, passes through the node, and goes down its right side. The largest such length is kept in a variable `best` outside the recursion.

> **Problem statement.** *[Diameter of Binary Tree](https://leetcode.com/problems/diameter-of-binary-tree/).* Return the length (in edges) of the longest path between any two nodes.

```text
Input:  root = [1,2,3,4,5]
Output: 3   (edges on 4 -> 2 -> 1 -> 3)

Input:  root = [1,2]
Output: 1
```

![Diameter of (1,2,3,4,5): best records l + r at each node while the call returns max(l, r) + 1; on (1,2) the two numbers differ](assets/binary-tree-recreated/diameter-split.svg)

Two numbers are needed because a path in a tree can do two different things at a node. It can stay on one side and keep going down, or it can bend: come up one child, pass through the node, and go down the other child. Every path bends at exactly one node, the highest node it touches. So the diameter is the largest `l + r` over all nodes.

The parent cannot use a bent path. In the first sample, the path 4, 2, 5 bends at node 2. If it kept going up to node 1, it would have to visit node 2 again. So node 2 tells its parent only about one side: the longer chain hanging below it, plus the edge up, which is `max(l, r) + 1`.

On `[1,2,3,4,5]`, node 2 has `l = 1` and `r = 1`. The path 4, 2, 5 has 2 edges, so `best` becomes 2, and node 2 returns 2. At the root, `l = 2` (the chain 2, 4) and `r = 1` (node 3). The path 4, 2, 1, 3 has 3 edges, so `best` becomes 3.

```go
func diameterOfBinaryTree(root *TreeNode) int {
	best := 0
	var height func(*TreeNode) int
	height = func(node *TreeNode) int {
		if node == nil {
			return 0
		}
		l := height(node.Left)
		r := height(node.Right)
		best = max(best, l+r)   // longest path that bends at this node
		return max(l, r) + 1    // the parent can extend only one side
	}
	height(root)
	return best
}
```

Diff from `maxDepth`: same return, plus one global update before returning.

```diff
  l := height(node.Left)
  r := height(node.Right)
+ best = max(best, l+r)
  return max(l, r) + 1
```

Many tree problems have this shape. Remember it as:

```text
return value = the longest chain going down from this node (the parent can extend it)
best         = the longest path that bends at this node (the parent cannot extend it)
```

**Problem set created:** Diameter of Binary Tree; [Longest Univalue Path](https://leetcode.com/problems/longest-univalue-path/) and [Longest ZigZag Path in a Binary Tree](https://leetcode.com/problems/longest-zigzag-path-in-a-binary-tree/) are the same picture with an extra constraint on which edges may extend.

### Variation 4 — Heights become sums; a negative branch is dropped

**What we tweak:** the payload changes from "height" to "gain", and `max(0, child)` clamps a branch that makes the path worse than empty.

> **Problem statement.** *[Binary Tree Maximum Path Sum](https://leetcode.com/problems/binary-tree-maximum-path-sum/).* Return the maximum sum of any non-empty path. The path may start and end anywhere and need not pass through the root.

```text
Input:  root = [-10,9,20,null,null,15,7]
Output: 42   (15 + 20 + 7)

Input:  root = [2,-1]
Output: 2

Input:  root = [-3]
Output: -3
```

![Max path sum of (-10,9,20,null,null,15,7): node 20 bends over 15 and 7 for 42 but returns 35; negative gains are clamped to 0](assets/binary-tree-recreated/maxpathsum-clamp.svg)

```go
func maxPathSum(root *TreeNode) int {
	best := math.MinInt
	var gain func(*TreeNode) int
	gain = func(node *TreeNode) int {
		if node == nil {
			return 0
		}
		l := max(0, gain(node.Left))
		r := max(0, gain(node.Right))
		best = max(best, node.Val+l+r) // path that bends here: down-left, node, down-right
		return node.Val + max(l, r)    // extend: node + best single branch
	}
	gain(root)
	return best
}
```

Diff from Diameter:

```diff
- best = 0
+ best = math.MinInt
- l := height(node.Left)
- r := height(node.Right)
+ l := max(0, gain(node.Left))
+ r := max(0, gain(node.Right))
- best = max(best, l+r)
+ best = max(best, node.Val+l+r)
- return max(l, r) + 1
+ return node.Val + max(l, r)
```

There are two traps here: `max(0, child)` (never extend into a branch that only lowers the sum) and `best = math.MinInt` (an all-negative tree must still return its least negative single node).

**Problem set created:** Binary Tree Maximum Path Sum.

### Variation 5 — Restrict which edges may extend

**What we tweak:** before extending into a child, check a relation between `node.Val` and `child.Val`. Only the qualifying child contributes to the return; both qualifying children contribute to the global.

> **Problem statement.** *[Longest Univalue Path](https://leetcode.com/problems/longest-univalue-path/).* Return the number of edges on the longest path where every node has the same value.

```text
Input:  root = [5,4,5,1,1,null,5]
Output: 2
```

![On (5,4,5,1,1,null,5) only the two 5 to 5 edges extend the chain; the root returns 2](assets/binary-tree-recreated/univalue-gating.svg)

```go
func longestUnivaluePath(root *TreeNode) int {
	best := 0
	// returns: longest equal-valued chain going DOWN from `node`, in edges
	var dfs func(*TreeNode) int
	dfs = func(node *TreeNode) int {
		if node == nil {
			return 0
		}
		l := dfs(node.Left)
		r := dfs(node.Right)

		lExt, rExt := 0, 0
		if node.Left != nil && node.Left.Val == node.Val {
			lExt = l + 1
		}
		if node.Right != nil && node.Right.Val == node.Val {
			rExt = r + 1
		}
		best = max(best, lExt+rExt) // path that bends here
		return max(lExt, rExt)      // extend one equal-valued branch
	}
	dfs(root)
	return best
}
```

Diff from Diameter: the child's contribution is gated by an equality test instead of always being `l+1`.

```diff
- best = max(best, l+r)
- return max(l, r) + 1
+ lExt := 0; if node.Left  != nil && node.Left.Val  == node.Val { lExt = l + 1 }
+ rExt := 0; if node.Right != nil && node.Right.Val == node.Val { rExt = r + 1 }
+ best = max(best, lExt+rExt)
+ return max(lExt, rExt)
```

**Problem set created:** Longest Univalue Path; Longest ZigZag Path is the same gating idea where the rule is "alternate direction" instead of "equal value", so the return becomes a pair `(longestEndingGoingLeft, longestEndingGoingRight)`.

### Variation 6 — Return a tuple of competing states (tree DP)

**What we tweak:** the return value changes from one number to a pair `(rob, skip)`. One number isn't enough, because the parent's best choice depends on whether each child was used or skipped.

> **Problem statement.** *[House Robber III](https://leetcode.com/problems/house-robber-iii/).* Each node has a value. You cannot rob a node and its direct child. Return the maximum total you can rob.

```text
Input:  root = [3,2,3,null,3,null,1]
Output: 7   (3 + 3 + 1)
```

![House Robber III on (3,2,3,null,3,null,1): each node returns (rob, skip) and the root robs itself for 3 + 3 + 1 = 7](assets/binary-tree-recreated/dp-state-tuple.svg)

```go
func rob(root *TreeNode) int {
	// up = (best if this node is robbed, best if this node is skipped)
	var dfs func(*TreeNode) (int, int)
	dfs = func(node *TreeNode) (int, int) {
		if node == nil {
			return 0, 0
		}
		lRob, lSkip := dfs(node.Left)
		rRob, rSkip := dfs(node.Right)
		robThis := node.Val + lSkip + rSkip
		skipThis := max(lRob, lSkip) + max(rRob, rSkip)
		return robThis, skipThis
	}
	a, b := dfs(root)
	return max(a, b)
}
```

Diff from `maxDepth`: the scalar return became a 2-tuple, and the combine step encodes the constraint.

```diff
- return 1 + max(maxDepth(l), maxDepth(r))
+ robThis  := node.Val + lSkip + rSkip
+ skipThis := max(lRob, lSkip) + max(rRob, rSkip)
+ return robThis, skipThis
```

Same template, different tuple:

| Problem | `up` tuple | Combine rule |
| --- | --- | --- |
| House Robber III | `(rob, skip)` | parent rob needs both children skipped |
| [Binary Tree Cameras](https://leetcode.com/problems/binary-tree-cameras/) | one of `{needsCover, hasCamera, covered}` | greedy: a child that `needsCover` forces a camera |
| [Distribute Coins in Binary Tree](https://leetcode.com/problems/distribute-coins-in-binary-tree/) | surplus `coins - 1` of the subtree | moves `+= abs(leftSurplus) + abs(rightSurplus)` |
| Maximum Sum BST | `(ok, subtreeMin, subtreeMax, sum)` | valid only if `leftMax < node.Val < rightMin` |

> **Problem statement.** *[Binary Tree Cameras](https://leetcode.com/problems/binary-tree-cameras/).* A camera on a node monitors that node, its parent, and its children. Return the minimum number of cameras that monitor every node.

```text
Input:  root = [0,0,null,0,0]
Output: 1

Input:  root = [0,0,null,0,null,0,null,null,0]
Output: 2
```

![A camera watches its node, parent and children; a leaf's parent watches more than the leaf; the six child-state cases and what the node returns](assets/binary-tree-recreated/cameras-cases.svg)

A camera watches its own node, its parent and its children. A leaf's parent watches more than the leaf does, so cameras go on the parents of unwatched nodes, working bottom-up. Each call reports one of three states to its parent:

- `needsCover`: nothing below watches this node, so the parent must take a camera.
- `hasCamera`: this node has a camera, so its parent is watched too.
- `covered`: a child's camera watches this node, but this node cannot watch its parent.

A missing child counts as `covered`, so it never forces a camera. The parent checks its children in this order: any `needsCover` means put a camera here; otherwise any `hasCamera` means `covered`; otherwise `needsCover`. The order matters for a node with one needy child and one child with a camera: it still needs its own camera. The root has no parent, so if it returns `needsCover`, add one more camera.

Walking through the sample, then a chain where the root check matters:

![On (0,0,null,0,0) the leaves return needsCover, so their parent takes the only camera and the root returns covered; on a four-node chain the root returns needsCover and gets an extra camera](assets/binary-tree-recreated/cameras-states.svg)

```go
func minCameraCover(root *TreeNode) int {
	const needsCover, hasCamera, covered = 0, 1, 2
	cameras := 0
	var dfs func(*TreeNode) int
	dfs = func(node *TreeNode) int {
		if node == nil {
			return covered // an absent child must not force a camera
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

Two more from the same table:

```text
Distribute Coins:  root = [3,0,0]  ->  2
Maximum Sum BST:   root = [1,4,3,2,4,2,5,null,null,null,null,null,null,4,6]  ->  20
```

**Problem set created:** House Robber III, Binary Tree Cameras, Distribute Coins in Binary Tree, Maximum Sum BST in Binary Tree.

### Variation 7 — Return a canonical fingerprint of the subtree

**What we tweak:** the return value becomes an integer id for the subtree's shape and values, so two subtrees can be compared in O(1).

> **Problem statement.** *[Find Duplicate Subtrees](https://leetcode.com/problems/find-duplicate-subtrees/).* Given the `root` of a binary tree, return all duplicate subtrees. For each kind of duplicate subtrees, you only need to return the root node of any one of them. Two trees are duplicate if they have the same structure with the same node values.

```text
Input:  root = [1,2,3,4,null,2,4,null,null,4]
Output: [[2,4],[4]]   (any order)
```

![On (1,2,3,4,null,2,4,null,null,4) the leaf 4 gets id 1 and the subtree 2 with left child 4 gets id 2; each is emitted when its count reaches 2](assets/binary-tree-recreated/duplicate-subtree-ids.svg)

Serializing to strings works but re-hashes long strings; giving each distinct `(val, leftId, rightId)` a small integer id avoids that.

```go
func findDuplicateSubtrees(root *TreeNode) []*TreeNode {
	type key struct {
		val, left, right int
	}
	ids := map[key]int{}
	freq := map[int]int{}
	next := 1
	var ans []*TreeNode
	var dfs func(*TreeNode) int
	dfs = func(node *TreeNode) int {
		if node == nil {
			return 0
		}
		k := key{node.Val, dfs(node.Left), dfs(node.Right)}
		id, ok := ids[k]
		if !ok {
			id, ids[k] = next, next
			next++
		}
		if freq[id]++; freq[id] == 2 {
			ans = append(ans, node)
		}
		return id
	}
	dfs(root)
	return ans
}
```

Diff from `maxDepth`: the return is now an id derived from `(node.Val, leftReturn, rightReturn)`, and we count ids.

```diff
- return 1 + max(maxDepth(l), maxDepth(r))
+ k := key{node.Val, dfs(node.Left), dfs(node.Right)}
+ id := intern(k)          // assign/lookup a small integer
+ if freq[id]++; freq[id] == 2 { ans = append(ans, node) }
+ return id
```

**Problem set created:** Find Duplicate Subtrees; Count Univalue Subtrees, [Subtree of Another Tree](https://leetcode.com/problems/subtree-of-another-tree/) (hash/serialize), and [Most Frequent Subtree Sum](https://leetcode.com/problems/most-frequent-subtree-sum/) (return the subtree sum, count sums) use the same idea.

The seven variations differ only in the two jobs:

| Problem | Job 1: answer at this node | Job 2: return to the parent |
| --- | --- | --- |
| Max Depth | none, the root's return is the answer | `1 + max(l, r)` |
| Min Depth | none | `1 + min(l, r)`, real side only when one side is nil |
| Balanced | fail if `abs(lh - rh) > 1` | `(height, ok)` |
| Diameter | `best = max(best, l + r)` | `max(l, r) + 1` |
| Max Path Sum | `best = max(best, val + l + r)` | `val + max(l, r)` |
| Longest Univalue | `best = max(best, lExt + rExt)` | `max(lExt, rExt)` |
| House Robber III | none, the answer is `max(rob, skip)` at the root | `(rob, skip)` |
| Find Duplicate Subtrees | record the node when its id count reaches 2 | the subtree's id |

---

## Preorder Pass-Down: Add One Parameter

So far `dfs` took only `node`. Now add `down`: `dfs(node)` becomes `dfs(node, ctx)`. Every problem that needs information about ancestors uses that extra argument. Preorder and postorder can be combined, and most of these still return something up too.

### Variation 1 — Carry one scalar fact about the ancestors

**What we tweak:** add a scalar `down` summarizing the root-to-parent path; each child receives its **own copy**, so siblings can't corrupt each other.

> **Problem statement.** *[Count Good Nodes in Binary Tree](https://leetcode.com/problems/count-good-nodes-in-binary-tree/).* A node is *good* if no node on the path from the root to it has a strictly greater value. Return the number of good nodes.

```text
Input:  root = [3,1,4,3,null,1,5]
Output: 4   (the good nodes are 3, 3, 4, 5)
```

![Count Good Nodes on (3,1,4,3,null,1,5): each root-to-leaf path keeps its own running maximum, so the copies split at node 4](assets/binary-tree-recreated/passdown-context.svg)

```go
func goodNodes(root *TreeNode) int {
	var dfs func(node *TreeNode, maxSoFar int) int
	dfs = func(node *TreeNode, maxSoFar int) int {
		if node == nil {
			return 0
		}
		good := 0
		if node.Val >= maxSoFar {
			good, maxSoFar = 1, node.Val
		}
		return good + dfs(node.Left, maxSoFar) + dfs(node.Right, maxSoFar)
	}
	return dfs(root, math.MinInt)
}
```

Diff from "just visit every node":

```diff
- dfs(node)
+ dfs(node, maxSoFar)
```

Swap the carried fact and you swap problems:

| `down` carried | Problem | Score it... |
| --- | --- | --- |
| `maxSoFar` | Count Good Nodes | when `node.Val >= maxSoFar` |
| `minSoFar, maxSoFar` | [Maximum Difference Between Node and Ancestor](https://leetcode.com/problems/maximum-difference-between-node-and-ancestor/) | `best = max(best, max(\|node-min\|, \|node-max\|))` |
| running `sum` | [Path Sum](https://leetcode.com/problems/path-sum/) | only at a leaf: `sum+node.Val == target` |
| running number `cur*10+node.Val` | [Sum Root to Leaf Numbers](https://leetcode.com/problems/sum-root-to-leaf-numbers/) | accumulate at leaves |
| parity `mask ^= 1<<node.Val` | [Pseudo-Palindromic Paths](https://leetcode.com/problems/pseudo-palindromic-paths-in-a-binary-tree/) | leaf is valid if `mask` has ≤ 1 bit set |
| `depth` | Deepest Leaves Sum, Maximum Level Sum | by depth |

> **Problem statement.** *[Path Sum](https://leetcode.com/problems/path-sum/).* Return true if some root-to-leaf path sums to `target`.

```text
Input:  root = [5,4,8,11,null,13,4,7,2,null,null,null,1], target = 22
Output: true   (5 + 4 + 11 + 2)
```

![Path Sum on the LeetCode tree: each call receives target minus everything above, and only the leaf 2 receives 2 and matches](assets/binary-tree-recreated/pathsum-remaining.svg)

```go
func hasPathSum(root *TreeNode, target int) bool {
	if root == nil {
		return false
	}
	if root.Left == nil && root.Right == nil {
		return root.Val == target
	}
	rest := target - root.Val
	return hasPathSum(root.Left, rest) || hasPathSum(root.Right, rest)
}
```

"Root to leaf" means you only score at a **leaf**, so the nil base case must return false, not true.

### Variation 2 — Carry the path itself, with backtracking

**What we tweak:** the scalar `down` becomes a *mutable slice* representing the current root-to-node path. Because all branches share that slice, you must pop on the way out.

> **Problem statement.** *[Binary Tree Paths](https://leetcode.com/problems/binary-tree-paths/).* Return every root-to-leaf path as `"a->b->c"` strings. (*[Path Sum II](https://leetcode.com/problems/path-sum-ii/)* is the same with a numeric filter and `[]int` paths.)

```text
Input:  root = [1,2,3,null,5]
Output: ["1->2->5","1->3"]
```

![Binary Tree Paths on (1,2,3,null,5): one shared slice is pushed and popped; storing it without a copy lets later pushes overwrite the saved path](assets/binary-tree-recreated/paths-shared-slice.svg)

```go
func binaryTreePaths(root *TreeNode) []string {
	var ans []string
	var path []string
	var dfs func(*TreeNode)
	dfs = func(node *TreeNode) {
		if node == nil {
			return
		}
		path = append(path, strconv.Itoa(node.Val))
		if node.Left == nil && node.Right == nil {
			ans = append(ans, strings.Join(path, "->"))
		} else {
			dfs(node.Left)
			dfs(node.Right)
		}
		path = path[:len(path)-1] // backtrack: leave the node
	}
	dfs(root)
	return ans
}
```

Diff from Variation 1: scalar `down` → shared slice + explicit pop.

```diff
- dfs(node, sum)              // independent copy per child
+ path = append(path, v)      // one shared slice
+ ...
+ path = path[:len(path)-1]   // must pop, or siblings see stale entries
```

Go trap: if you store `path` into `ans` (for `[][]int` output), **copy it first** — `append([]int(nil), path...)` — otherwise later mutations corrupt your saved answer.

### Variation 3 — Carry a prefix sum plus a backtracked map

**What we tweak:** instead of scoring only root-to-leaf paths, we score paths from any ancestor down to the current node. Such a path sums to `currentPrefix - oldPrefix`. So carry the running prefix down, keep a map of ancestor prefixes, and remove each prefix from the map when you leave its node, because a sibling's prefix is not an ancestor.

> **Problem statement.** *[Path Sum III](https://leetcode.com/problems/path-sum-iii/).* Return the number of downward paths (parent to child direction, any start, any end) whose values sum to `target`.

```text
Input:  root = [10,5,-3,3,2,null,11,3,-2,null,1], targetSum = 8
Output: 3   (5 + 3, 5 + 2 + 1, -3 + 11)
```

![Path Sum III on the LeetCode tree: nodes 3, 1 and 11 all have prefix 18, and 18 minus 8 is the prefix 10 at the root, giving three segments](assets/binary-tree-recreated/pathsum3-prefix.svg)

```go
func pathSum(root *TreeNode, target int) int {
	count := map[int]int{0: 1} // the virtual "before root" prefix
	ans := 0
	var dfs func(node *TreeNode, prefix int)
	dfs = func(node *TreeNode, prefix int) {
		if node == nil {
			return
		}
		prefix += node.Val
		ans += count[prefix-target] // how many ancestor bookmarks make a target-segment?
		count[prefix]++
		dfs(node.Left, prefix)
		dfs(node.Right, prefix)
		count[prefix]-- // backtrack: this prefix is not visible to siblings
	}
	dfs(root, 0)
	return ans
}
```

Diff from Variation 1's "carry a running sum":

```diff
- carry sum; compare sum == target only at leaves
+ carry prefix; ans += count[prefix-target] at every node
+ count[prefix]++ before recursing, count[prefix]-- after  // map mirrors the stack
+ seed count with {0:1}                                    // allows paths that start at the root
```

This is the array prefix-sum trick applied to a root-to-node path. Pseudo-Palindromic Paths is the same shape with a parity bitmask instead of a sum (and the map becomes a single carried `mask`, because the test only happens at the leaf).

**Problem set created:** Path Sum III; Pseudo-Palindromic Paths in a Binary Tree; Count Good Leaf Nodes Pairs (return a depth histogram up, combine at each node).

---

## Combine Both Directions: Two-Pass Rerooting

Postorder tells a node what is inside each child subtree. Preorder tells a child what was already known above it. Some problems need both pieces for every node: the answer at `node` may use its own subtree, its ancestors, and the subtree on the other side of its parent. If we start a fresh DFS from every node, we rediscover the same paths and drift toward `O(n^2)`. Rerooting avoids that repetition with two passes. The first pass computes an `inside` summary for every subtree. The second pass walks from the root down and gives each child an `outside` summary made from everything the child could not see in the first pass: the parent itself, the parent's outside world, and the sibling subtree. Each edge carries information once in each direction, so every node gets a whole-tree answer in `O(n)`.

For example, suppose we want the farthest distance from every node. The postorder pass stores `down[node]`, the farthest distance from `node` to a node in its own subtree. In the second pass, `outside` is the farthest distance to a node outside that subtree. The answer is the larger of the two. When we descend to the left child, its best upward route must cross the parent, then it may stop at the parent, continue through the parent's `outside`, or enter the right sibling subtree. The right child uses the mirror calculation.

```text
Tree:   [1,2,3,4,5]   (edges 1-2, 1-3, 2-4, 2-5)
Output: farthest distance from node 1..5 = 2, 2, 3, 3, 3
```

![Rerooting on (1,2,3,4,5): a postorder pass gives down, a preorder pass gives outside, and the answer is the larger; node 3 is a leaf yet reaches 4 and 5 in 3 edges](assets/binary-tree-recreated/rerooting-two-pass.svg)

```go
func farthestDistanceFromEveryNode(root *TreeNode) map[*TreeNode]int {
	down := map[*TreeNode]int{}

	var collect func(*TreeNode) int
	collect = func(node *TreeNode) int {
		if node == nil {
			return -1 // leaf height becomes 0; distances count edges
		}
		down[node] = 1 + max(collect(node.Left), collect(node.Right))
		return down[node]
	}
	collect(root)

	subtreeHeight := func(node *TreeNode) int {
		if node == nil {
			return -1
		}
		return down[node]
	}

	ans := map[*TreeNode]int{}
	var distribute func(node *TreeNode, outside int)
	distribute = func(node *TreeNode, outside int) {
		if node == nil {
			return
		}
		ans[node] = max(down[node], outside)

		if node.Left != nil {
			// From node.Left: cross to node, then stop, go farther up,
			// or enter node.Right.
			bestFromParent := max(0, max(outside, 1+subtreeHeight(node.Right)))
			distribute(node.Left, 1+bestFromParent)
		}
		if node.Right != nil {
			bestFromParent := max(0, max(outside, 1+subtreeHeight(node.Left)))
			distribute(node.Right, 1+bestFromParent)
		}
	}
	distribute(root, -1) // the root has nothing outside its subtree
	return ans
}
```

Do not memorize that formula. Remember the handoff: **collect what is below, then distribute what was excluded**. The child's second-pass state must exclude the child's own subtree; feeding that information back to the child would count the same region twice. This pattern appears in per-node distance sums, tree eccentricity, rerooted subtree scores, and queries asking what remains after one subtree is removed.

---

## Break The Downward-Only Rule: Tree As A Graph

Every variation so far moved information along existing edges, parent→child or child→parent. The next family needs to move **up** the tree from an arbitrary node — the original pointers don't allow that, so we either add parent links or let recursion bubble *evidence*.

### Variation 1 — Bubble target evidence (LCA)

**What we tweak:** the return value is the target found in this subtree, or `nil`. The first node that gets a non-nil result from both children is the lowest common ancestor; if only one side found something, pass that result up unchanged.

> **Problem statement.** *[Lowest Common Ancestor of a Binary Tree](https://leetcode.com/problems/lowest-common-ancestor-of-a-binary-tree/).* Given `p` and `q` (both guaranteed present), return their lowest common ancestor.

```text
Input:  root = [3,5,1,6,2,0,8,null,null,7,4], p = 5, q = 1
Output: 3

Input:  root = [3,5,1,6,2,0,8,null,null,7,4], p = 5, q = 4
Output: 5   (a node can be its own ancestor)
```

![LCA on the LeetCode tree with p = 5 and q = 1: the calls at 5 and 1 return at once, and the root receives two non-nil results](assets/binary-tree-recreated/lca-evidence.svg)

```go
func lowestCommonAncestor(root, p, q *TreeNode) *TreeNode {
	if root == nil || root == p || root == q {
		return root // finding a target is enough evidence for this subtree
	}
	left := lowestCommonAncestor(root.Left, p, q)
	right := lowestCommonAncestor(root.Right, p, q)
	if left != nil && right != nil {
		return root // the split point: this is the LCA
	}
	if left != nil {
		return left
	}
	return right
}
```

This is mostly postorder (the parent needs both child results to detect a split); the `root == p || root == q` short-circuit is justified *only* by the "both present" guarantee. **Do not delete that check** — without it, a leaf target returns `nil` and its parent never learns the target exists.

**If a node may be missing**, the early return is unsound (it would return `p` when `q` is absent). Switch to a postorder proof: return whether `p` was seen and whether `q` was seen, and snapshot the first node where both are true.

```text
Input:  root = [3,5,1,6,2,0,8,null,null,7,4], p = 5, q = 10   (10 is not in the tree)
Output: nil   (the early-return version would return node 5)
```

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
			ans = node // first postorder node covering both; never overwrite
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

Diff from classic LCA: the boolean *proof* replaces the pointer *shortcut*.

```diff
- if root == p || root == q { return root }   // assumes existence
+ hasP := node == p || lp || rp
+ hasQ := node == q || lq || rq
+ if ans == nil && hasP && hasQ { ans = node } // prove, then commit once
```

If parent pointers exist (or you build a parent map first), LCA becomes "mark every ancestor of `p`, then walk up from `q` until you hit a marked node", and the same map checks that both nodes are actually in the tree.

**Problem set created:** LCA of a Binary Tree; LCA II/III/IV (missing nodes, parent pointers, a set of nodes); Lowest Common Ancestor of Deepest Leaves; [Step-By-Step Directions](https://leetcode.com/problems/step-by-step-directions-from-a-binary-tree-node-to-another/) (find root→start and root→dest paths, drop the common prefix).

### Variation 2 — Add parent links, then BFS the undirected tree

**What we tweak:** build `child -> parent` edges so the tree becomes an undirected graph, then BFS from a node. Distance is now layers, not depth.

> **Problem statement.** *[All Nodes Distance K in Binary Tree](https://leetcode.com/problems/all-nodes-distance-k-in-binary-tree/).* Given the root, a `target` node, and `k`, return all node values whose shortest path to `target` has exactly `k` edges. Answers may be ancestors, descendants, or in a different subtree reached by going up first.

```text
Input:  root = [3,5,1,6,2,0,8,null,null,7,4], target = 5, k = 2
Output: [7,4,1]
```

![All Nodes Distance K with target 5 and k = 2: BFS uses left, right and parent, so layer 2 is 7 and 4 below, and 1 through the parent 3](assets/binary-tree-recreated/parent-map-bfs.svg)

```go
func distanceK(root, target *TreeNode, k int) []int {
	parent := map[*TreeNode]*TreeNode{}
	var build func(node, par *TreeNode)
	build = func(node, par *TreeNode) {
		if node == nil {
			return
		}
		parent[node] = par
		build(node.Left, node)
		build(node.Right, node)
	}
	build(root, nil)

	seen := map[*TreeNode]bool{target: true}
	q := []*TreeNode{target}
	for dist := 0; len(q) > 0; dist++ {
		if dist == k {
			ans := make([]int, 0, len(q))
			for _, n := range q {
				ans = append(ans, n.Val)
			}
			return ans
		}
		var next []*TreeNode
		for _, n := range q {
			for _, nb := range []*TreeNode{n.Left, n.Right, parent[n]} {
				if nb != nil && !seen[nb] {
					seen[nb] = true
					next = append(next, nb)
				}
			}
		}
		q = next
	}
	return nil
}
```

Diff from a plain BFS-down: each node now has *three* neighbours, and you need `seen` because the graph has no orientation.

```diff
- neighbours(n) = {n.Left, n.Right}
+ neighbours(n) = {n.Left, n.Right, parent[n]}
+ seen set, because you can revisit your own parent
```

**Problem set created:** All Nodes Distance K; [Amount of Time for Binary Tree to Be Infected](https://leetcode.com/problems/amount-of-time-for-binary-tree-to-be-infected/) (count BFS layers until everything reachable is burned); Step-By-Step Directions (path diff, no BFS needed); Distance Between Two Nodes (`depth(a) + depth(b) - 2*depth(lca)`).

---

## When Queries Repeat: Preprocess The Tree

The LCA and parent-map solutions above are right for one question about one tree. If the tree stays fixed and the interviewer asks thousands of subtree, ancestor, or LCA queries, walking through many of the same nodes for every query is the waste to remove. Spend one preprocessing phase assigning stable metadata, then answer from that metadata. Two forms cover most interview problems: flatten each subtree into a contiguous range, or cache increasingly large jumps toward the root.

### Flatten a subtree into an interval

A preorder DFS enters a node before any of its descendants and does not leave its subtree until all of them have been visited. That makes every subtree one uninterrupted slice of the traversal order. Record the position on entry as `tin[node]` and the first position after the subtree as `tout[node]`; then the subtree is exactly `order[tin[node]:tout[node]]`.

```go
func subtreeIntervals(root *TreeNode) (
	order []*TreeNode,
	tin map[*TreeNode]int,
	tout map[*TreeNode]int,
) {
	tin = map[*TreeNode]int{}
	tout = map[*TreeNode]int{}

	var dfs func(*TreeNode)
	dfs = func(node *TreeNode) {
		if node == nil {
			return
		}
		tin[node] = len(order)
		order = append(order, node)
		dfs(node.Left)
		dfs(node.Right)
		tout[node] = len(order) // exclusive boundary
	}
	dfs(root)
	return
}
```

```text
Tree:   [1,2,3,4,5]   (node values are the labels)
Query:  sum of the subtree of node 2
Output: 11   (order = [1,2,4,5,3], tin[2] = 1, tout[2] = 4, so 2 + 4 + 5)
```

![Euler tour on (1,2,3,4,5): the subtree of node 2 is the slice order(1:4), and a prefix array turns its sum into one subtraction](assets/binary-tree-recreated/euler-interval.svg)

Once values are laid out in `order`, a prefix-sum array answers a static subtree-sum query in `O(1)`: `prefix[tout[node]] - prefix[tin[node]]`. If values change, put the same flattened array behind a Fenwick tree or segment tree and both updates and range queries become `O(log n)`. Think of the Euler-tour technique as turning a nested tree region into an ordinary array interval.

### Cache upward jumps in powers of two

A parent map lets us move up one edge. Binary lifting stores shortcuts for `1, 2, 4, 8, ...` edges, so a long climb can be assembled from the set bits of its length. If `up[node][j]` is the ancestor `2^j` edges above `node`, then two half-jumps build the next jump:

```text
up[node][j] = up[ up[node][j-1] ][j-1]
```

The table costs `O(n log n)` to build. After that, a kth-ancestor query and an LCA query both take `O(log n)`.

```text
Tree:   [1,2,3,4,5,null,null,6,null,null,null,7]
Query:  kth ancestor of node 7 with k = 3      ->  2
Query:  lca(7, 5)                              ->  2
```

![Binary lifting on a depth-4 chain: node 7 reaches its 3rd ancestor with the 2^0 jump then the 2^1 jump; lca(7, 5) lifts 7 to node 4 and finds the shared parent 2](assets/binary-tree-recreated/binary-lifting.svg)

```go
type ancestorIndex struct {
	depth  map[*TreeNode]int
	up     map[*TreeNode][]*TreeNode
	levels int
}

func buildAncestorIndex(root *TreeNode) ancestorIndex {
	idx := ancestorIndex{
		depth: map[*TreeNode]int{},
		up:    map[*TreeNode][]*TreeNode{},
		levels: 1,
	}
	if root == nil {
		return idx
	}

	parent := map[*TreeNode]*TreeNode{root: nil}
	idx.depth[root] = 0
	order := []*TreeNode{root}
	for head := 0; head < len(order); head++ {
		node := order[head]
		for _, child := range []*TreeNode{node.Left, node.Right} {
			if child != nil {
				parent[child] = node
				idx.depth[child] = idx.depth[node] + 1
				order = append(order, child)
			}
		}
	}

	for (1 << idx.levels) <= len(order) {
		idx.levels++
	}
	for _, node := range order {
		idx.up[node] = make([]*TreeNode, idx.levels)
		idx.up[node][0] = parent[node]
	}
	for j := 1; j < idx.levels; j++ {
		for _, node := range order {
			half := idx.up[node][j-1]
			if half != nil {
				idx.up[node][j] = idx.up[half][j-1]
			}
		}
	}
	return idx
}

func (idx ancestorIndex) lift(node *TreeNode, steps int) *TreeNode {
	depth, present := idx.depth[node]
	if !present || steps < 0 || steps > depth {
		return nil
	}
	for j := 0; j < idx.levels && node != nil; j++ {
		if steps&(1<<j) != 0 {
			node = idx.up[node][j]
		}
	}
	return node
}

func (idx ancestorIndex) lca(a, b *TreeNode) *TreeNode {
	depthA, hasA := idx.depth[a]
	depthB, hasB := idx.depth[b]
	if !hasA || !hasB {
		return nil
	}
	if depthA < depthB {
		a, b = b, a
		depthA, depthB = depthB, depthA
	}
	a = idx.lift(a, depthA-depthB)
	if a == b {
		return a
	}
	for j := idx.levels - 1; j >= 0; j-- {
		if idx.up[a][j] != idx.up[b][j] {
			a = idx.up[a][j]
			b = idx.up[b][j]
		}
	}
	return idx.up[a][0]
}
```

These techniques optimize different shapes of questions. Entry and exit positions turn **subtrees** into ranges; binary lifting turns repeated movement along **ancestor paths** into jumps. They assume the tree is not changing. If edges are inserted or removed between queries, the cached positions and ancestors must be rebuilt or replaced with a dynamic-tree data structure.

---

## BFS Level Wave: Change The Unit Of Work

DFS works one subtree at a time. BFS works one **level** at a time. The loop stays the same (save `size := len(queue)`, then remove exactly that many nodes). Each problem reads the level differently, carries a different index, or stops at a different point.

> **Problem statement.** *[Binary Tree Level Order Traversal](https://leetcode.com/problems/binary-tree-level-order-traversal/).* Return the node values level by level, top to bottom.

```text
Input:  root = [3,9,20,null,null,15,7]
Output: [[3],[9,20],[15,7]]
```

![Level order on (3,9,20,null,null,15,7): each wave fixes size = len(queue), dequeues that many nodes and enqueues the next level](assets/binary-tree-recreated/bfs-level-wave.svg)

```go
func levelOrder(root *TreeNode) [][]int {
	if root == nil {
		return nil
	}
	var ans [][]int
	q := []*TreeNode{root}
	for len(q) > 0 {
		size := len(q)
		level := make([]int, 0, size)
		for i := 0; i < size; i++ {
			n := q[0]
			q = q[1:]
			level = append(level, n.Val)
			if n.Left != nil {
				q = append(q, n.Left)
			}
			if n.Right != nil {
				q = append(q, n.Right)
			}
		}
		ans = append(ans, level)
	}
	return ans
}
```

### Variation 1 — Re-read the same wave

| Tweak inside the level loop | Problem |
| --- | --- |
| keep `level[0]` | Binary Tree Left Side View |
| keep `level[size-1]` | [Binary Tree Right Side View](https://leetcode.com/problems/binary-tree-right-side-view/) |
| reverse `level` on odd depths | [Binary Tree Zigzag Level Order](https://leetcode.com/problems/binary-tree-zigzag-level-order-traversal/) |
| keep `sum/size` or `max(level)` | Average of Levels, Find Largest Value in Each Tree Row |
| stop when you dequeue the first leaf | Minimum Depth (BFS form) |
| reverse the final `ans` | Level Order Bottom-Up |
| reverse `level` on odd depths *in place* | Reverse Odd Levels of Binary Tree |
| at depth `d-1`, splice a new row of `val` | Add One Row to Tree |

The diff for Right Side View is one line:

```diff
- level = append(level, n.Val)            // collect all
+ if i == size-1 { ans = append(ans, n.Val) }   // collect only the last per level
```

### Variation 2 — Carry a heap index alongside the node

**What we tweak:** each queued entry is `(node, idx)` where `left = 2*idx`, `right = 2*idx+1` (the slot in a *full* binary tree). Width counts the missing slots; normalize per level so the index doesn't overflow.

> **Problem statement.** *[Maximum Width of Binary Tree](https://leetcode.com/problems/maximum-width-of-binary-tree/).* Return the maximum width of any level, where width is the distance between the leftmost and rightmost non-null nodes, *including* the null slots between them.

```text
Input:  root = [1,3,2,5,3,null,9]
Output: 4   (slots 0 to 3 on the last level)
```

![Maximum Width on (1,3,2,5,3,null,9): the last level has nodes at slots 0, 1 and 3, so the empty slot 2 makes the width 4](assets/binary-tree-recreated/bfs-width-index.svg)

```go
func widthOfBinaryTree(root *TreeNode) int {
	if root == nil {
		return 0
	}
	type item struct {
		node *TreeNode
		idx  int
	}
	best := 0
	q := []item{{root, 0}}
	for len(q) > 0 {
		size := len(q)
		base := q[0].idx
		var first, last int
		for i := 0; i < size; i++ {
			it := q[0]
			q = q[1:]
			idx := it.idx - base // normalize: widths are shift-invariant
			if i == 0 {
				first = idx
			}
			if i == size-1 {
				last = idx
			}
			if it.node.Left != nil {
				q = append(q, item{it.node.Left, idx * 2})
			}
			if it.node.Right != nil {
				q = append(q, item{it.node.Right, idx*2 + 1})
			}
		}
		best = max(best, last-first+1)
	}
	return best
}
```

Diff from plain level order: the queue carries an index, and the answer is `last-first+1` instead of the values.

```diff
- q := []*TreeNode{root}
+ q := []item{{root, 0}}                 // (node, full-tree slot index)
- level = append(level, n.Val)
+ best = max(best, last-first+1)         // gaps count
+ base := q[0].idx; idx := it.idx - base // keep indices small
```

### Variation 3 — Carry (row, col) and group by column

**What we tweak:** the carried coordinate is 2-D: `left -> (row+1, col-1)`, `right -> (row+1, col+1)`. Grouping by `col` gives vertical views; grouping by `row` gives side views; first/last seen per `col` gives top/bottom views.

> **Problem statement.** *[Vertical Order Traversal of a Binary Tree](https://leetcode.com/problems/vertical-order-traversal-of-a-binary-tree/).* Return columns left to right; within a column, top to bottom; for nodes at the same `(row, col)`, in increasing value order.

```text
Input:  root = [3,9,20,null,null,15,7]
Output: [[9],[3,15],[20],[7]]

Input:  root = [1,2,3,4,5,6,7]
Output: [[4],[2],[1,5,6],[3],[7]]   (5 and 6 share cell (2, 0), so value breaks the tie)
```

![Vertical Order on (3,9,20,null,null,15,7): each node gets (row, col); sorting by col then row then value groups them into columns](assets/binary-tree-recreated/coordinates-grid.svg)

```go
func verticalTraversal(root *TreeNode) [][]int {
	type pt struct{ col, row, val int }
	var pts []pt
	var dfs func(node *TreeNode, row, col int)
	dfs = func(node *TreeNode, row, col int) {
		if node == nil {
			return
		}
		pts = append(pts, pt{col, row, node.Val})
		dfs(node.Left, row+1, col-1)
		dfs(node.Right, row+1, col+1)
	}
	dfs(root, 0, 0)
	sort.Slice(pts, func(i, j int) bool {
		if pts[i].col != pts[j].col {
			return pts[i].col < pts[j].col
		}
		if pts[i].row != pts[j].row {
			return pts[i].row < pts[j].row
		}
		return pts[i].val < pts[j].val
	})
	var ans [][]int
	for i := 0; i < len(pts); {
		j, col := i, pts[i].col
		var group []int
		for j < len(pts) && pts[j].col == col {
			group = append(group, pts[j].val)
			j++
		}
		ans = append(ans, group)
		i = j
	}
	return ans
}
```

Diff from Variation 1 (pass-down): the carried `down` is `(row, col)` and the answer is *assembled by sorting*, not read off the wave.

```diff
- dfs(node, scalarCtx)
+ dfs(node, row, col)
+ collect (col, row, val) for every node
+ sort by col, then row, then val ; cut into column groups
```

Interview detail: *Vertical Order Traversal* (LC 987) breaks ties by value; the older *Vertical Order* (LC 314) breaks ties by BFS visitation order. Same coordinates, different tie policy. **Top View** = first node seen per `col` in BFS; **Bottom View** = last; **Right Side View** = last per `row`.

---

## Make The Call Stack Explicit

Recursive DFS keeps more than a list of nodes. Each call also remembers where execution should resume after the left child or the right child returns. That hidden “resume point” is why replacing recursion with a stack of nodes sometimes fails: a node alone does not say whether we are entering it, returning from its left subtree, or leaving after its right subtree. Store that phase in the stack frame and the iterative traversal becomes a direct simulation of the recursive one.

```go
func allTraversals(root *TreeNode) (preorder, inorder, postorder []int) {
	if root == nil {
		return
	}
	type frame struct {
		node  *TreeNode
		phase uint8
	}

	stack := []frame{{node: root}}
	for len(stack) > 0 {
		top := &stack[len(stack)-1]
		node := top.node

		switch top.phase {
		case 0: // just entered node
			preorder = append(preorder, node.Val)
			top.phase = 1
			if node.Left != nil {
				stack = append(stack, frame{node: node.Left})
			}

		case 1: // left subtree is finished
			inorder = append(inorder, node.Val)
			top.phase = 2
			if node.Right != nil {
				stack = append(stack, frame{node: node.Right})
			}

		default: // both subtrees are finished
			postorder = append(postorder, node.Val)
			stack = stack[:len(stack)-1]
		}
	}
	return
}
```

```text
Tree:      [1,2,3]
preorder:  [1,2,3]
inorder:   [2,1,3]
postorder: [2,3,1]
```

![Explicit stack on (1,2,3): each frame stores (node, phase), and one loop emits preorder, inorder and postorder by phase](assets/binary-tree-recreated/explicit-stack-phases.svg)

The three phases are the three useful moments in a recursive call: before the children, between them, and after both. A two-state `visited` flag is enough when you only need entry and exit; a phase is clearer when inorder timing matters. The frame can also carry the same state a recursive call would carry, such as a running sum, depth, or coordinates.

Postorder calculations work the same way. Compute the node's return value in the final phase, after both child results exist:

```go
height := map[*TreeNode]int{}
// Inside the final phase:
height[node] = 1 + max(height[node.Left], height[node.Right])
stack = stack[:len(stack)-1]
```

Go returns `0` for a missing key in this map, so nil children naturally have height `0`. For richer return values, store a struct instead. The algorithm has not changed; only the storage for suspended calls has moved from the runtime stack into your own slice. Use this form when the tree can be deeply skewed, recursion is disallowed, or you need exact control over when a call resumes. A BFS queue is different: it stores the next frontier, while this stack stores unfinished DFS calls.

---

## Construction: Root Token + Boundary Range

These are really array or string parsing problems. Decide two things: **what identifies the root** and **what bounds each subtree**.

| Input | Root from | Boundary from |
| --- | --- | --- |
| preorder + inorder | next preorder token | root's index in inorder |
| postorder + inorder | next postorder token *from the end* | root's index in inorder |
| preorder + postorder | preorder head | ambiguous unless the tree is full |
| serialized string with nulls | next token | null markers are the boundaries |
| sorted array | middle index | index range *(this is a BST — see the BST note)* |

> **Problem statement.** *[Construct Binary Tree from Preorder and Inorder Traversal](https://leetcode.com/problems/construct-binary-tree-from-preorder-and-inorder-traversal/).* Given both arrays (all values distinct), rebuild the tree.

```text
Input:  preorder = [3,9,20,15,7], inorder = [9,3,15,20,7]
Output: [3,9,20,null,null,15,7]
```

![Build from preorder and inorder: the next preorder token is the root and its inorder position splits the range; the pre pointer only moves forward](assets/binary-tree-recreated/construction-boundary.svg)

```go
func buildTree(preorder, inorder []int) *TreeNode {
	pos := make(map[int]int, len(inorder))
	for i, v := range inorder {
		pos[v] = i
	}
	pre := 0
	var build func(lo, hi int) *TreeNode
	build = func(lo, hi int) *TreeNode {
		if lo > hi {
			return nil
		}
		rootVal := preorder[pre]
		pre++
		mid := pos[rootVal]
		return &TreeNode{
			Val:   rootVal,
			Left:  build(lo, mid-1),  // preorder continues into the LEFT subtree first
			Right: build(mid+1, hi),
		}
	}
	return build(0, len(inorder)-1)
}
```

Why left first: preorder is `root, [entire left subtree], [entire right subtree]`, so once inorder fixes the left subtree's size, the next preorder token must be the left subtree's root. For postorder + inorder you consume from the *end* and build **right before left** for the mirror reason.

> **Problem statement.** *[Serialize and Deserialize Binary Tree](https://leetcode.com/problems/serialize-and-deserialize-binary-tree/).* Encode the tree to a string and decode it back.

```text
Input:  root = [1,2,3,null,null,4,5]
serialize:   "1,2,#,#,3,4,#,#,5,#,#"
deserialize: [1,2,3,null,null,4,5]
```

![Serialize on (1,2,3,null,null,4,5) writes # for every nil child, so 11 tokens rebuild the shape without a second array](assets/binary-tree-recreated/serialize-null-tokens.svg)

A single traversal without null markers cannot recover shape, so emit them:

```go
func serialize(root *TreeNode) string {
	var out []string
	var dfs func(*TreeNode)
	dfs = func(node *TreeNode) {
		if node == nil {
			out = append(out, "#")
			return
		}
		out = append(out, strconv.Itoa(node.Val))
		dfs(node.Left)
		dfs(node.Right)
	}
	dfs(root)
	return strings.Join(out, ",")
}

func deserialize(data string) *TreeNode {
	tok := strings.Split(data, ",")
	i := 0
	var build func() *TreeNode
	build = func() *TreeNode {
		t := tok[i]
		i++
		if t == "#" {
			return nil
		}
		v, _ := strconv.Atoi(t)
		return &TreeNode{Val: v, Left: build(), Right: build()}
	}
	return build()
}
```

Diff from `buildTree`: instead of a *second* array supplying boundaries, the **null token** is the boundary, so one traversal suffices.

```diff
- need preorder AND inorder to fix subtree sizes
+ preorder WITH "#" for every nil child fixes the shape on its own
```

**Problem set created:** Construct from Preorder+Inorder, Inorder+Postorder, Preorder+Postorder; Serialize/Deserialize Binary Tree; Recover a Tree From Preorder Traversal (depth markers instead of null markers); Verify Preorder Serialization of a Binary Tree (slot counting).

---

## Mutation: Traversal Order Protects Pointers

When you rewire pointers, the only real question is "have I already read everything I need from this pointer before I overwrite it?". So the traversal order decides whether the rewiring is correct.

| Operation | Safe order | Why |
| --- | --- | --- |
| Invert Binary Tree | any | swapping children commutes |
| Flatten to Linked List | reverse preorder with a `prev` pointer, or iterative | the node you just finished is the correct successor |
| Prune / Binary Tree Pruning | postorder | a child decides whether it survives before the parent looks at it |
| [Delete Nodes and Return Forest](https://leetcode.com/problems/delete-nodes-and-return-forest/) | postorder + an `isRoot` flag passed *down* | combines `down` and `up`: parent tells child "you may be a new root", child returns its possibly-deleted self |
| Populating Next Right Pointers | BFS, or a perfect-tree pointer walk | siblings are a level concept |
| Recover swapped BST | inorder | the two out-of-order pairs are visible only in sorted order *(BST note)* |

> **Problem statement.** *[Flatten Binary Tree to Linked List](https://leetcode.com/problems/flatten-binary-tree-to-linked-list/).* In place, flatten the tree to a "linked list" using only the right pointers, in preorder.

```text
Input:  root = [1,2,5,3,4,null,6]
Output: [1,null,2,null,3,null,4,null,5,null,6]
```

![Flatten on (1,2,5,3,4,null,6): visiting right, left, then the node builds the list backward from 6 to 1](assets/binary-tree-recreated/flatten-rewire.svg)

```go
func flatten(root *TreeNode) {
	var prev *TreeNode
	var dfs func(*TreeNode)
	dfs = func(node *TreeNode) {
		if node == nil {
			return
		}
		dfs(node.Right) // build the list backward: ..., right subtree, then this node
		dfs(node.Left)
		node.Right = prev
		node.Left = nil
		prev = node
	}
	dfs(root)
}
```

> **Problem statement.** *[Delete Nodes and Return Forest](https://leetcode.com/problems/delete-nodes-and-return-forest/).* Given values to delete, delete those nodes; return the roots of the remaining trees.

```text
Input:  root = [1,2,3,4,5,6,7], to_delete = [3,5]
Output: [[1,2,null,4],[6],[7]]
```

![Delete Nodes on (1,2,3,4,5,6,7) with 3 and 5 deleted: isRoot goes down, so the children 6 and 7 of the deleted 3 become new roots](assets/binary-tree-recreated/delete-forest.svg)

```go
func delNodes(root *TreeNode, toDelete []int) []*TreeNode {
	del := make(map[int]bool, len(toDelete))
	for _, v := range toDelete {
		del[v] = true
	}
	var forest []*TreeNode
	var dfs func(node *TreeNode, isRoot bool) *TreeNode
	dfs = func(node *TreeNode, isRoot bool) *TreeNode {
		if node == nil {
			return nil
		}
		deleted := del[node.Val]
		if isRoot && !deleted {
			forest = append(forest, node)
		}
		node.Left = dfs(node.Left, deleted)  // a child becomes a root iff its parent was deleted
		node.Right = dfs(node.Right, deleted)
		if deleted {
			return nil
		}
		return node
	}
	dfs(root, true)
	return forest
}
```

This problem uses all three parts of the recursion: `isRoot` goes **down**, the pruned (or `nil`) subtree comes **up**, and a side list collects new roots, all in one postorder pass.

**Problem set created:** Invert Binary Tree; Flatten Binary Tree to a Linked List; Binary Tree Pruning; Delete Nodes and Return Forest; Populating Next Right Pointers I & II; Add One Row to Tree.

---

## Identity & Canonical Forms (quick)

When the question *compares* trees, you need a shape-aware comparison. These are all "two-pointer recursion" or "fingerprint" problems:

| Problem | Move |
| --- | --- |
| [Same Tree](https://leetcode.com/problems/same-tree/) | pairwise recursion: `a.Val==b.Val && rec(a.L,b.L) && rec(a.R,b.R)` |
| [Symmetric Tree](https://leetcode.com/problems/symmetric-tree/) | mirror recursion: `rec(a.L,b.R) && rec(a.R,b.L)` |
| [Subtree of Another Tree](https://leetcode.com/problems/subtree-of-another-tree/) | at each node of the big tree, run Same-Tree; or compare serializations |
| [Leaf-Similar Trees](https://leetcode.com/problems/leaf-similar-trees/) | compare the leaf sequences |
| [Flip Equivalent Binary Trees](https://leetcode.com/problems/flip-equivalent-binary-trees/) | match children in either order |
| [Find Duplicate Subtrees](https://leetcode.com/problems/find-duplicate-subtrees/) | Variation 7 above (subtree ids) |

For [Symmetric Tree](https://leetcode.com/problems/symmetric-tree/):

```text
Input:  root = [1,2,2,3,4,4,3]
Output: true

Input:  root = [1,2,2,null,3,null,3]
Output: false
```

![Symmetric Tree on (1,2,2,3,4,4,3): mirror compares outer 3 with 3 and inner 4 with 4; on (1,2,2,null,3,null,3) it compares nil with 3 and returns false](assets/binary-tree-recreated/mirror-pairs.svg)

```go
func isSymmetric(root *TreeNode) bool {
	var mirror func(a, b *TreeNode) bool
	mirror = func(a, b *TreeNode) bool {
		if a == nil || b == nil {
			return a == b
		}
		return a.Val == b.Val && mirror(a.Left, b.Right) && mirror(a.Right, b.Left)
	}
	return root == nil || mirror(root.Left, root.Right)
}
```

---

## Break The Recursion Early: Use The Structural Guarantee

When the tree carries a **completeness/perfectness guarantee**, treating it like an arbitrary tree ignores the guarantee the problem gives you.

| Guarantee | Useful fact |
| --- | --- |
| perfect tree | every internal node has two children, all leaves at the same depth → `2^h - 1` nodes |
| complete tree | every level full except possibly the last, filled left to right |
| heap-like index | node positions map to array indices `i → 2i+1, 2i+2` |

[Count Complete Tree Nodes](https://leetcode.com/problems/count-complete-tree-nodes/) is the standard example: walk down the leftmost and rightmost paths. If their depths match, the subtree is **perfect** and you return `2^depth - 1` in `O(log n)` without visiting any interior node; you only recurse when they differ. That makes the whole count `O(log² n)` instead of `O(n)`.

```text
Input:  root = [1,2,3,4,5,6]
Output: 6
```

![Count Complete Tree Nodes on (1,2,3,4,5,6): node 2 has equal depths 2 and 2 so it counts 3 without being entered; only the path through 1 and 3 recurses](assets/binary-tree-recreated/complete-tree-count.svg)

```go
func countNodes(root *TreeNode) int {
	if root == nil {
		return 0
	}
	leftDepth, rightDepth := 0, 0
	for n := root; n != nil; n = n.Left {
		leftDepth++
	}
	for n := root; n != nil; n = n.Right {
		rightDepth++
	}
	if leftDepth == rightDepth {
		return (1 << leftDepth) - 1 // perfect subtree: closed form, no recursion
	}
	return 1 + countNodes(root.Left) + countNodes(root.Right)
}
```

The change here is that the structural guarantee lets you stop early. This doesn't work for arbitrary binary trees.

---

## The Variation Ladder

The families at a glance:

![Eight families, each one changing a single part of dfs(node, down) -> up](assets/binary-tree-recreated/variation-map.svg)

Each row changes one thing from the row above. To practice, say the change out loud.

| Step | What changes | Becomes | Representative problems |
| --- | --- | --- | --- |
| 0 | — | `dfs(node) -> height` | [Maximum Depth](https://leetcode.com/problems/maximum-depth-of-binary-tree/) |
| 1 | combining operator (`max`→`min`, with the nil-child guard) | shortest path | [Minimum Depth](https://leetcode.com/problems/minimum-depth-of-binary-tree/) |
| 2 | add a validity flag to `up` | value + validity | [Balanced Binary Tree](https://leetcode.com/problems/balanced-binary-tree/) |
| 3 | return one side, record the path that bends here | extendable vs. turning | [Diameter](https://leetcode.com/problems/diameter-of-binary-tree/), [Longest Univalue](https://leetcode.com/problems/longest-univalue-path/)/[ZigZag Path](https://leetcode.com/problems/longest-zigzag-path-in-a-binary-tree/) |
| 4 | payload height→sum, clamp negatives | best path sum | [Binary Tree Maximum Path Sum](https://leetcode.com/problems/binary-tree-maximum-path-sum/) |
| 5 | `up` becomes a tuple of states | tree DP | [House Robber III](https://leetcode.com/problems/house-robber-iii/), [Cameras](https://leetcode.com/problems/binary-tree-cameras/), [Distribute Coins](https://leetcode.com/problems/distribute-coins-in-binary-tree/), [Max Sum BST](https://leetcode.com/problems/maximum-sum-bst-in-binary-tree/) |
| 6 | `up` becomes a canonical id | subtree comparison | [Find Duplicate Subtrees](https://leetcode.com/problems/find-duplicate-subtrees/), [Subtree of Another Tree](https://leetcode.com/problems/subtree-of-another-tree/) |
| 7 | add a scalar `down` | ancestor context | [Count Good Nodes](https://leetcode.com/problems/count-good-nodes-in-binary-tree/), [Max Ancestor Diff](https://leetcode.com/problems/maximum-difference-between-node-and-ancestor/), [Path Sum](https://leetcode.com/problems/path-sum/), [Sum Root to Leaf](https://leetcode.com/problems/sum-root-to-leaf-numbers/) |
| 8 | `down` becomes a backtracked slice | materialized path | [Binary Tree Paths](https://leetcode.com/problems/binary-tree-paths/), [Path Sum II](https://leetcode.com/problems/path-sum-ii/) |
| 9 | `down` becomes prefix + backtracked map | any-ancestor segment | [Path Sum III](https://leetcode.com/problems/path-sum-iii/), [Pseudo-Palindromic Paths](https://leetcode.com/problems/pseudo-palindromic-paths-in-a-binary-tree/) |
| 10 | combine an inside pass with an outside pass | per-node whole-tree answer | Rerooting, per-node distance sums, subtree-removal queries |
| 11 | bubble target evidence | split detection | [LCA](https://leetcode.com/problems/lowest-common-ancestor-of-a-binary-tree/) (and missing-node / parent-pointer variants) |
| 12 | add parent links, BFS undirected | distance is layers | [All Nodes Distance K](https://leetcode.com/problems/all-nodes-distance-k-in-binary-tree/), [Infect Tree](https://leetcode.com/problems/amount-of-time-for-binary-tree-to-be-infected/) |
| 13 | preprocess entry intervals or ancestor jumps | repeated queries become range lookups or jumps | Subtree queries, kth ancestor, repeated LCA |
| 14 | unit of work = level | level wave | [Level Order](https://leetcode.com/problems/binary-tree-level-order-traversal/), Views, [Zigzag](https://leetcode.com/problems/binary-tree-zigzag-level-order-traversal/), Min Depth (BFS) |
| 15 | carry a heap index | gaps count | [Maximum Width](https://leetcode.com/problems/maximum-width-of-binary-tree/) |
| 16 | carry (row, col) | grid views | [Vertical Order](https://leetcode.com/problems/vertical-order-traversal-of-a-binary-tree/), Top/Bottom View |
| 17 | store each call's resume phase | iterative DFS with recursive timing | Preorder, inorder, postorder, iterative tree DP |
| 18 | input is array/string, output is tree | root token + boundary | [Build from traversals](https://leetcode.com/problems/construct-binary-tree-from-preorder-and-inorder-traversal/), [Serialize/Deserialize](https://leetcode.com/problems/serialize-and-deserialize-binary-tree/) |
| 19 | rewire pointers | order protects pointers | Invert, [Flatten](https://leetcode.com/problems/flatten-binary-tree-to-linked-list/), Prune, [Delete-and-Return-Forest](https://leetcode.com/problems/delete-nodes-and-return-forest/) |

---

## Decision Summary

| If the prompt says... | Change this |
| --- | --- |
| height / depth / count below a node | postorder scalar return |
| longest path *between* nodes / path that bends | return one side, record the path that bends here |
| sums, negatives matter | clamp child gains to 0, init best to `MinInt` |
| can't decide locally without "used vs. skipped" | tuple return (tree DP) |
| compare or dedup subtrees | canonical id / serialization |
| "no ancestor is greater", "from the root", "root to leaf" | pass a scalar `down`, score at the right moment |
| return the actual path | pass a slice `down`, backtrack |
| path may start at *any* ancestor | prefix sum + backtracked map |
| every node needs an answer using the whole tree | postorder `inside`, then preorder `outside` (rerooting) |
| two nodes, LCA, directions | bubble evidence (or build a parent map) |
| distance K, infection, "shortest path to" | parent map + BFS on the undirected tree |
| many queries about subtrees | flatten each subtree to `[tin, tout)` |
| many kth-ancestor or LCA queries | preprocess binary-lifting jumps |
| level-by-level, views, zigzag, min depth | BFS, `size := len(q)` |
| width / completeness | BFS carrying a heap index, normalized per level |
| vertical / top / bottom / diagonal | DFS or BFS carrying `(row, col)` |
| recursion may overflow or is disallowed | store the node and resume phase in an explicit stack frame |
| input is a traversal/string | pick the root token and the boundary source |
| output is a modified tree | pick the order that reads pointers before overwriting them |

---

## Complexity Notes

Most traversals above take `O(n)` time because each node is handled a constant number of times. The two rerooting passes are still `O(n)`. An explicit DFS stack keeps the same `O(n)` time and `O(h)` active-call space as recursion; it only moves that space under your control. Vertical Order sorts its collected nodes and takes `O(n log n)`. Subtree intervals take `O(n)` to build, after which a prefix array answers static subtree sums in `O(1)`. Binary lifting takes `O(n log n)` time and space to build, then `O(log n)` per kth-ancestor or LCA query.

Without preprocessing, recursive DFS uses `O(h)` stack space (`O(log n)` for a balanced tree, `O(n)` for a skewed tree). Parent maps, prefix maps, canonical-id tables, BFS queues, rerooting tables, and flattened orders may each use `O(n)` additional space.

---

## Common Pitfalls

- Using `1 + min(left, right)` for Minimum Depth without the nil-child guard — a half-leaf is reported at depth 1.
- Returning a two-branch value to the parent when only one branch can extend upward (Diameter / Max Path Sum).
- Initializing `best = 0` for Max Path Sum when all values may be negative — use `math.MinInt`.
- Deleting the `root == p || root == q` base case in LCA, or using classic LCA when a target may be absent.
- Forgetting to backtrack the prefix map in Path Sum III, so sibling subtrees see each other's prefixes.
- Forgetting to backtrack a shared path slice, or appending it into the answer without copying.
- Passing a child's own `inside` summary back as its rerooted `outside` summary, which double-counts that subtree.
- Treating `tout` as inclusive after defining subtree ranges as `[tin, tout)`.
- Reusing Euler intervals or binary-lifting tables after the tree's edges have changed.
- Letting heap indices overflow in Maximum Width by not normalizing per level.
- Using BFS visitation order for Vertical Order Traversal (LC 987) when ties must be broken by value.
- Replacing recursion with a stack of bare nodes when the algorithm also needs to remember whether a child has returned.
- Overwriting `node.Left`/`node.Right` during a mutation before both children have been processed.
- Picking the nil base case before deciding what `up` means.

---

## Minimal Go Helpers

```go
func max(a, b int) int { if a > b { return a }; return b }
func min(a, b int) int { if a < b { return a }; return b }
func abs(x int) int    { if x < 0 { return -x }; return x }
```

Use `math.MinInt`, `math.MaxInt`, `sort.Slice`, `strconv`, and `strings` as needed. Go 1.22+ has builtin `min`/`max`, but LeetCode's Go version sometimes lags, so keep the helpers handy.

---

## The Recollection Script

Before writing anything, answer these questions. The code follows from the answers:

```text
1. What does dfs RETURN, and what does dfs(nil) mean?
2. What does dfs CARRY DOWN (nothing / scalar / slice / prefix+map)?
3. Where is the answer recorded — before children, at leaves, after children, or per level?
4. Can the answer use BOTH children, or must the returned value extend through ONE child?
5. Do I need order, coordinates, a heap index, parent links, or mutation-safe ordering?
6. Does every node need information from BOTH inside and outside its subtree?
7. Is this one query or many, and can recursion depth be trusted?
```
