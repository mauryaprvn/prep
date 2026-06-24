# Binary Tree Staff Interview Prep In Go 9966039997

Audience: senior and staff interviews
Language: Go 1.22+
Goal: learn binary tree problems as a sequence of small reasoning changes, so variants become easy to recall.

Source scan used for this tutorial:

- [LeetCode binary tree problem list](https://leetcode.com/problem-list/binary-tree/) and public tagged problem indexes for the broad problem surface.
- [LeetCode JavaScript binary-tree tag index](https://leetcodejavascript.com/tags/binary-tree/) for a static list of binary-tree-tagged LeetCode problems.
- [Codeintuition Binary Tree learning path](https://www.codeintuition.io/learning-paths/data-structures/binary-tree) for the way common interview problems cluster into traversal, BFS, DFS, construction, path, and LCA buckets.
- [Codeintuition LCA article](https://www.codeintuition.io/blogs/lowest-common-ancestor-binary-tree) for the recursive postorder LCA invariant, LCA II, and repeated-query framing.
- [Hello Interview binary trees overview](https://www.hellointerview.com/learn/code/binary-trees/overview) for the recursive return-value framing.
- [takeUforward binary tree blogs](https://takeuforward.org/blogs/binary-tree) for the practical Striver-style spread: traversals, views, diameter, LCA, distance K, serialization, and construction.

This note is a synthesis. It avoids copying solution text. The point is to build a reusable mental model from the tagged problem universe.

---

## The One Mental Model

Almost every binary tree problem can be derived from this function shape:

```text
dfs(node, informationFromParent) -> informationForParent
```

Change what crosses the edge and you create a problem family.

![Binary tree pattern lattice](assets/binary-tree-staff-interview-prep-go/pattern-lattice.svg)

Read a new problem through these questions:

| Question | If yes, the pattern is probably |
| --- | --- |
| Does the parent give the child context? | preorder / pass-down state |
| Does the parent need a summary from children? | postorder / return-up DP |
| Does left-before-root-before-right matter? | inorder / BST overlay |
| Is the answer grouped by distance from root? | BFS / level order |
| Do positions matter? | BFS/DFS with coordinates |
| Do nodes need ancestors, parent links, or paths between nodes? | LCA / parent map / rerooting |
| Does the problem create a tree from arrays or strings? | construction / parsing by boundaries |
| Does it modify pointers? | mutation with postorder or preorder rewiring |
| Does it compare subtrees? | canonical form / serialization / hashing |

Staff-level habit:

```text
Do not ask "which template?"
Ask "what must cross each edge exactly once?"
```

---

## Go Baseline

Most LeetCode binary tree problems use this node:

```go
type TreeNode struct {
	Val   int
	Left  *TreeNode
	Right *TreeNode
}
```

Use small local helpers. In Go, closure-based DFS is concise and avoids passing many parameters through exported signatures:

```go
func solve(root *TreeNode) int {
	ans := 0

	var dfs func(*TreeNode) int
	dfs = func(node *TreeNode) int {
		if node == nil {
			return 0
		}
		left := dfs(node.Left)
		right := dfs(node.Right)
		// update ans or return a summary
		_ = left
		_ = right
		return 1
	}

	dfs(root)
	return ans
}
```

Base cases decide the meaning of the returned value:

| Return from nil | Use when |
| --- | --- |
| `0` | height in nodes, count, sum, false-by-absence style |
| `-1` | height in edges, impossible sentinel, balance failure |
| `math.MinInt` | max path when negative values matter |
| `(value, ok)` | nil cannot be represented by a simple number |

Interview trap: pick the base case from the invariant, not from habit.

---

## Pattern 1: Preorder Pass-Down State

Start with a parent telling a child what is already known.

```text
visit node using state from ancestors
derive nextState
recurse left and right with nextState
```

Pass-down state means:

```text
Every recursive call receives the facts known on the path from root to parent.
The child does not recompute those facts by walking upward.
```

In Go, the representation depends on what the child needs:

| State form | Use when | Why it solves that shape |
| --- | --- | --- |
| primitive value | one independent fact is enough | `depth`, `sum`, `maxSoFar`, `mask`, or `direction` can be copied cheaply to each child |
| multiple primitives | two or three independent facts are enough | `low, high` bounds for BST validation or `minSoFar, maxSoFar` for ancestor difference |
| small struct passed by value | the facts form one named contract | keeps calls readable when state has fields like `{low, high, depth}` |
| mutable slice with backtracking | the actual path must be materialized | root-to-leaf path output, Path Sum II, Binary Tree Paths |
| map or counter with backtracking | the current ancestor set/prefix history matters | Path Sum III and pseudo-palindromic path variants |

The default choice is primitive or small struct passed by value. Each branch receives its own copy, so the left recursion cannot corrupt the right recursion.

Use a slice only when the answer needs the actual path, not merely a path-derived number. In Go, a slice value is a small header pointing to an underlying array, so `append` plus `path = path[:len(path)-1]` is the usual backtracking pattern. If you store the path in `ans`, copy it first.

Preorder is not "only for passing values." Preorder means the node is processed before its children. A preorder DFS can still return values from children, update a closure variable, or both. The name describes answer timing, not the full function signature.

Examples:

| Shape | Function style |
| --- | --- |
| count good nodes | pass `maxSoFar` down, return count up |
| root-to-leaf path sum | pass `sum` down, return bool up |
| binary tree paths | mutate `path` down, append answer at leaf |
| validate BST | pass `low, high` bounds down, return bool up |
| pseudo-palindromic paths | pass bitmask down, score only at leaves |

Canonical problem:

```text
Count good nodes. A node is good if no ancestor has a value greater than it.
```

```go
func goodNodes(root *TreeNode) int {
	var dfs func(*TreeNode, int) int
	dfs = func(node *TreeNode, maxSoFar int) int {
		if node == nil {
			return 0
		}

		good := 0
		if node.Val >= maxSoFar {
			good = 1
			maxSoFar = node.Val
		}

		return good + dfs(node.Left, maxSoFar) + dfs(node.Right, maxSoFar)
	}

	return dfs(root, math.MinInt)
}
```

What changed from "visit every node":

```diff
- dfs(node)
+ dfs(node, maxSoFar)
```

That single added variable creates this family:

| State carried down | Problem family | Examples |
| --- | --- | --- |
| `depth` | depth-aware scoring | max depth, deepest leaves sum |
| `sum` | root-to-node / root-to-leaf totals | Path Sum, Sum Root to Leaf Numbers |
| `maxSoFar` / `minSoFar` | ancestor constraints | Count Good Nodes, Maximum Ancestor Difference |
| `path []int` | materialize actual path | Binary Tree Paths, root-to-leaf path list |
| `low, high` | bounds from ancestors | Validate BST, BST search range |
| `mask` | parity along path | Pseudo-palindromic Paths |
| `direction/runLen` | local path streak | Longest ZigZag Path |

### Root-To-Leaf Path Sum

Tweak: answer only at leaves.

```go
func hasPathSum(root *TreeNode, target int) bool {
	var dfs func(*TreeNode, int) bool
	dfs = func(node *TreeNode, sum int) bool {
		if node == nil {
			return false
		}

		sum += node.Val
		if node.Left == nil && node.Right == nil {
			return sum == target
		}

		return dfs(node.Left, sum) || dfs(node.Right, sum)
	}

	return dfs(root, 0)
}
```

Why this is easy to remember:

```text
If the problem says "root to leaf", the leaf is the only legal scoring point.
```

### Backtracking Path List

Tweak: instead of a scalar, carry a mutable slice representing the current root-to-node path.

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
		path = path[:len(path)-1]
	}

	dfs(root)
	return ans
}
```

Go trap: if you append `path` itself into an answer, copy it first:

```go
snapshot := append([]int(nil), path...)
```

---

## Pattern 2: Postorder Return-Up Summary

Now flip the direction. A node cannot answer until it knows what both children return.

```text
leftSummary := dfs(left)
rightSummary := dfs(right)
answer at node using leftSummary, rightSummary, node.Val
return summary usable by parent
```

Postorder is about dependency direction:

```text
If the node's answer needs completed child answers, visit children first.
```

It can still accept parameters from ancestors. The general DFS shape is not either/or:

```text
dfs(node, stateFromParent) -> summaryForParent
```

Use both directions when the child needs ancestor context and the parent still needs a child summary. Common examples:

| Downward state | Upward return | Problem shape |
| --- | --- | --- |
| `isRoot` | possibly pruned subtree root | Delete Nodes And Return Forest |
| `depth` | count or best value below node | depth-limited counting, deepest-node variants |
| `target path context` | whether target exists below | path and ancestor queries |
| `bounds` | subtree validity summary | BST validation plus largest-BST-style aggregation |

If there is no ancestor context, keep the function simpler and return only the subtree summary.

This creates the largest binary tree problem family.

### Height

```go
func maxDepth(root *TreeNode) int {
	if root == nil {
		return 0
	}
	left := maxDepth(root.Left)
	right := maxDepth(root.Right)
	if left > right {
		return left + 1
	}
	return right + 1
}
```

Invariant:

```text
dfs(node) returns the height of the subtree rooted at node.
```

Once that invariant exists, each tweak changes either the returned value or the side-effect answer.

### Balanced Binary Tree

Tweak: return height, but also report failure.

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

Memory hook:

```text
Height is still the useful return value.
Balance is the local validity check attached to that return.
```

### Diameter

Tweak: return the best one-branch height to the parent, but update a global two-branch answer at the node.

```go
func diameterOfBinaryTree(root *TreeNode) int {
	best := 0

	var height func(*TreeNode) int
	height = func(node *TreeNode) int {
		if node == nil {
			return 0
		}

		left := height(node.Left)
		right := height(node.Right)
		best = max(best, left+right)

		return max(left, right) + 1
	}

	height(root)
	return best
}
```

This distinction appears everywhere:

```text
return value: what can extend upward through the parent
global answer: what may turn at the current node and stop being extendable
```

### Maximum Path Sum

Tweak from diameter: heights become sums, negative branches are discarded, and the node value is included.

```go
func maxPathSum(root *TreeNode) int {
	best := math.MinInt

	var gain func(*TreeNode) int
	gain = func(node *TreeNode) int {
		if node == nil {
			return 0
		}

		left := max(0, gain(node.Left))
		right := max(0, gain(node.Right))

		best = max(best, node.Val+left+right)
		return node.Val + max(left, right)
	}

	gain(root)
	return best
}
```

Why `max(0, child)` is valid:

```text
A negative child branch makes every path through this node worse, so the best extendable path drops it.
```

Do not initialize `best` to `0`; all values may be negative.

### Postorder Family Table

| Return value | Local check or global update | Problems created |
| --- | --- | --- |
| height | `max(left+right)` | Diameter |
| height | `abs(left-right) <= 1` | Balanced Tree |
| gain | `node+left+right` | Maximum Path Sum |
| count/sum | compare to node value | Count Nodes Equal to Average of Subtree |
| longest same-value chain | `left+right` if child values match | Longest Univalue Path |
| coins surplus | `abs(left)+abs(right)` moves | Distribute Coins |
| camera state | greedy cover state | Binary Tree Cameras |
| include/exclude money | rob or skip node | House Robber III |
| BST info | largest valid BST summary | Maximum Sum BST / Largest BST Subtree |

---

## Pattern 3: Prefix State For Any Downward Path

Root-to-leaf problems only score paths that start at root. The common harder tweak is:

```text
Path can start at any ancestor and end at current node.
```

That turns pass-down sum into prefix-sum counting.

![Prefix state turns an ancestor-to-current segment into a subtraction](assets/binary-tree-staff-interview-prep-go/prefix-pathsum-any-ancestor.svg)

Think of `prefix` as the total weight from the root to the current node. Every ancestor prefix is a bookmark just before a possible path start.

For target `8` at node `3` in the diagram:

```text
currentPrefix = 18
oldPrefix     = 10
18 - 10       = 8
```

So the path after the old prefix, `5 -> 3`, is a valid downward path even though it does not start at the root.

The map answers this question in O(1):

```text
How many ancestor bookmarks equal currentPrefix - target?
```

Backtracking matters because the map must contain only prefixes on the current root-to-node path. A prefix from the left sibling is not an ancestor of a node in the right sibling.

### Path Sum III

```go
func pathSum(root *TreeNode, target int) int {
	count := map[int]int{0: 1}
	ans := 0

	var dfs func(*TreeNode, int)
	dfs = func(node *TreeNode, prefix int) {
		if node == nil {
			return
		}

		prefix += node.Val
		ans += count[prefix-target]

		count[prefix]++
		dfs(node.Left, prefix)
		dfs(node.Right, prefix)
		count[prefix]--
	}

	dfs(root, 0)
	return ans
}
```

The invariant is identical to subarray prefix sum:

```text
If currentPrefix - oldPrefix = target, the path after oldPrefix to current node sums to target.
```

Tree-specific trap: backtrack the map after leaving the node. Sibling branches must not see each other's prefixes.

This creates a reusable family:

| Path property | Prefix state |
| --- | --- |
| target sum | prefix sum counts |
| palindrome possible | parity bitmask |
| max ancestor difference | min and max ancestor values |
| longest zigzag | direction and run length |
| count good leaf pairs | depth histogram returned upward |

---

## Pattern 4: Traversal Order Is A Constraint

Traversal problems are not about remembering preorder/inorder/postorder names. They are about when a node is processed relative to children.

Traversal order is the answer-timing contract:

```text
preorder:  process node before children
inorder:   process node after left and before right
postorder: process node after children
level:     process nodes by distance from root
```

Choose the order that makes the fact you need already available at the processing moment.

| Traversal | Processing moment | Used when |
| --- | --- | --- |
| preorder | before children | parent state must be seen first, serialize with nulls |
| inorder | between left and right | BST sorted order |
| postorder | after children | subtree summary, delete/prune, free children first |
| level order | distance from root | rows, views, minimum depth, width |

The traversal name does not forbid parameters or return values. It only says when the local node action happens.

| Need | Why this order fits |
| --- | --- |
| push root value before descendants in serialization | preorder emits parent before child |
| emit BST values sorted | inorder places every left value before root and every right value after root |
| compute height, diameter, balance, cameras | postorder waits for both child summaries |
| find minimum depth | BFS reaches the first leaf by shortest root distance |
| delete/prune subtrees | postorder lets children finish before the parent pointer is removed |

### Iterative Inorder For BST

```go
func inorderTraversal(root *TreeNode) []int {
	var ans []int
	var stack []*TreeNode
	curr := root

	for curr != nil || len(stack) > 0 {
		for curr != nil {
			stack = append(stack, curr)
			curr = curr.Left
		}

		curr = stack[len(stack)-1]
		stack = stack[:len(stack)-1]
		ans = append(ans, curr.Val)
		curr = curr.Right
	}

	return ans
}
```

Memory hook:

```text
The stack means "nodes whose left side is done, but the node itself is not emitted yet."
```

### BST Iterator

Tweak: instead of emitting all values, expose the next inorder value lazily.

```go
type BSTIterator struct {
	stack []*TreeNode
}

func Constructor(root *TreeNode) BSTIterator {
	it := BSTIterator{}
	it.pushLeft(root)
	return it
}

func (it *BSTIterator) pushLeft(node *TreeNode) {
	for node != nil {
		it.stack = append(it.stack, node)
		node = node.Left
	}
}

func (it *BSTIterator) Next() int {
	n := len(it.stack)
	node := it.stack[n-1]
	it.stack = it.stack[:n-1]
	it.pushLeft(node.Right)
	return node.Val
}

func (it *BSTIterator) HasNext() bool {
	return len(it.stack) > 0
}
```

---

## Pattern 5: BFS Level Wave

BFS changes the unit of work from subtree to level.

![BFS level wave with level answers](assets/binary-tree-staff-interview-prep-go/bfs-level-wave.svg)

For the tree in the diagram:

| Level | Wave         | First | Last | Zigzag output |
| ----- | ------------ | ----- | ---- | ------------- |
| 0     | `[8]`        | `8`   | `8`  | `[8]`         |
| 1     | `[3, 10]`    | `3`   | `10` | `[10, 3]`     |
| 2     | `[1, 6, 14]` | `1`   | `14` | `[1, 6, 14]`  |
| 3     | `[4, 7, 13]` | `4`   | `13` | `[13, 7, 4]`  |

```text
left view  = [8, 3, 1, 4]
right view = [8, 10, 14, 13]
level order = [[8], [3, 10], [1, 6, 14], [4, 7, 13]]
zigzag = [[8], [10, 3], [1, 6, 14], [13, 7, 4]]
```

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
			node := q[0]
			q = q[1:]
			level = append(level, node.Val)
			if node.Left != nil {
				q = append(q, node.Left)
			}
			if node.Right != nil {
				q = append(q, node.Right)
			}
		}
		ans = append(ans, level)
	}

	return ans
}
```

### Level Tweaks

| Tweak | Resulting problem |
| --- | --- |
| take first value in each level | left side view |
| take last value in each level | right side view |
| reverse every other level | zigzag traversal |
| aggregate max/sum/average | largest value or average per level |
| stop at first leaf | minimum depth |
| carry heap-style index | maximum width |
| include nil placeholders | completeness check |

### Maximum Width

Tweak: carry position as if the tree were stored in an array.

![Maximum width keeps null gaps through heap-style indexes](assets/binary-tree-staff-interview-prep-go/maximum-width-index-queue.svg)

The queue stores real nodes only, but each node also carries the position it would have occupied in a full binary tree.

For the diagram:

```text
level 2 queue = [(5,0), (3,1), (9,3)]
```

Index `2` is missing because `2.Left` is `null`. That missing slot still counts in width:

```text
width = rightmostIndex - leftmostIndex + 1
      = 3 - 0 + 1
      = 4
```

```go
type pair struct {
	node *TreeNode
	idx  int
}

func widthOfBinaryTree(root *TreeNode) int {
	if root == nil {
		return 0
	}

	best := 0
	q := []pair{{root, 0}}

	for len(q) > 0 {
		size := len(q)
		base := q[0].idx
		first, last := 0, 0

		for i := 0; i < size; i++ {
			item := q[0]
			q = q[1:]

			idx := item.idx - base
			if i == 0 {
				first = idx
			}
			if i == size-1 {
				last = idx
			}

			if item.node.Left != nil {
				q = append(q, pair{item.node.Left, idx * 2})
			}
			if item.node.Right != nil {
				q = append(q, pair{item.node.Right, idx*2 + 1})
			}
		}

		best = max(best, last-first+1)
	}

	return best
}
```

Why normalize by `base`:

```text
Indexes grow exponentially by level. Subtracting the first index in the level preserves widths and avoids overflow.
```

---

## Pattern 6: DFS - Coordinates Create Views

When the prompt says top, bottom, vertical, diagonal, boundary, or width, plain child summaries are not enough. Attach coordinates.

Common coordinate system:

```text
root: row = 0, col = 0
left child: row + 1, col - 1
right child: row + 1, col + 1
```

![Coordinates turn a tree into table cells and view answers](assets/binary-tree-staff-interview-prep-go/coordinate-views-grid.svg)

The same tree becomes this sparse 2D grid:

```text
          col -2  col -1  col 0   col 1   col 2
row 0       .       .       8       .       .
row 1       .       3       .       10      .
row 2       1       .       6       .       14
row 3       .       4       .       7,13    .
```

This is not a real array allocation requirement. It is a mental model for grouping nodes.

| Problem | Keep per coordinate | Answer from the diagram |
| --- | --- | --- |
| Vertical Order Traversal | all `(col,row,val)`, sort by col then row then val | `[[1], [3,4], [8,6], [10,7,13], [14]]` |
| Top View | first node seen per col by BFS | `[1, 3, 8, 10, 14]` |
| Bottom View | last node seen per col by BFS | `[1, 4, 6, 13, 14]` |
| Right Side View | last node per row | `[8, 10, 14, 13]` |
| Boundary Traversal | left boundary + leaves + reversed right boundary | `[8, 3, 1, 4, 7, 13, 14, 10]` |
| Diagonal Traversal | group by `row-col` or custom diagonal index | diagonals, not columns |
| Width | min and max heap index per row | width uses heap indexes, not `col` |

The important distinction:

```text
row/col coordinates create vertical-style views.
heap indexes create width and completeness answers.
row alone creates side views.
boundary traversal uses shape edges plus leaves, not a full coordinate sort.
```

### Vertical Traversal

```go
type point struct {
	col int
	row int
	val int
}

func verticalTraversal(root *TreeNode) [][]int {
	var pts []point

	var dfs func(*TreeNode, int, int)
	dfs = func(node *TreeNode, row, col int) {
		if node == nil {
			return
		}
		pts = append(pts, point{col: col, row: row, val: node.Val})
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
		col := pts[i].col
		var group []int
		for i < len(pts) && pts[i].col == col {
			group = append(group, pts[i].val)
			i++
		}
		ans = append(ans, group)
	}

	return ans
}
```

Interview distinction:

```text
Vertical order and vertical traversal are not always the same.
If tie-break says sort by value for same row and col, use explicit sorting.
If tie-break says BFS order, queue order is meaningful.
```

---

## Pattern 7: Ancestors, LCA, And Parent Links

If a problem asks about two nodes, paths between nodes, distance K, infection time, or directions, the missing information is usually ancestry: who is above this node, where two root paths stop sharing nodes, or how to move upward when the original tree only points downward.

### Lowest Common Ancestor In A Binary Tree

Classic LCA gives an important guarantee: both `p` and `q` exist in the tree. That is why the target check can return early:

![Early return is safe in classic LCA because both targets exist](assets/binary-tree-staff-interview-prep-go/lca-early-return-safe.svg)

The SVG above is the shortcut: if the other target is below the target you just found, that target is the LCA; if the other target is elsewhere, this target bubbles upward until an ancestor receives both sides.

```go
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

The function is mostly postorder: the parent needs child results before it can detect a split. The target check is the shortcut justified by the guarantee. The final return is evidence bubbling: if only one side found something, preserve that finding for an ancestor.

If the early return feels too implicit, the same invariant can be written as pure postorder:

```go
func lowestCommonAncestorPostorder(root, p, q *TreeNode) *TreeNode {
	if root == nil {
		return nil
	}

	left := lowestCommonAncestorPostorder(root.Left, p, q)
	right := lowestCommonAncestorPostorder(root.Right, p, q)

	if root == p || root == q {
		return root
	}
	if left != nil && right != nil {
		return root
	}
	if left != nil {
		return left
	}
	return right
}
```

This version also works under the "both nodes exist" assumption, but it does extra work below a target.

Do not remove the `root == p || root == q` check entirely. That check is what creates target evidence. Without it, a leaf target returns `nil`, so the parent never learns that `p` or `q` exists below that side.

```text
If p is a leaf:
left == nil, right == nil
without root == p check -> return nil
```

| Version | What happens at `node == p` or `node == q` | Why it is still correct |
| --- | --- | --- |
| compact base-case version | returns immediately before recursing into children | finding the target is enough evidence for this subtree |
| strict-postorder version | first recurses into children, then returns `node` | bubbles the same evidence, but may inspect unnecessary descendants |

Time is `O(n)` because the tree may have no ordering property, so the algorithm may need to inspect every node. Space is `O(h)` for recursion depth.

### LCA When A Node May Be Missing

If either node may be absent, the classic early return is incomplete:

```text
Classic LCA assumes both targets exist.
If p exists but q is absent, classic recursion returns p.
That return value means "I found one target", not "I found the LCA of two targets".
```

![Missing-node LCA uses postorder proof before returning an answer](assets/binary-tree-staff-interview-prep-go/lca-missing-node-postorder.svg)

```go
func lcaWhenNodesMayBeMissing(root, p, q *TreeNode) *TreeNode {
	var ans *TreeNode

	var dfs func(*TreeNode) (bool, bool)
	dfs = func(node *TreeNode) (bool, bool) {
		if node == nil {
			return false, false
		}

		leftHasP, leftHasQ := dfs(node.Left)
		rightHasP, rightHasQ := dfs(node.Right)

		hasP := node == p || leftHasP || rightHasP
		hasQ := node == q || leftHasQ || rightHasQ

		if ans == nil && hasP && hasQ {
			// First postorder node with both proofs is the LCA; do not replace it later.
			ans = node
		}
		return hasP, hasQ
	}

	hasP, hasQ := dfs(root)
	if hasP && hasQ {
		return ans
	}
	return nil
}
```

The same idea without a global variable is to return a small state object: whether `p` exists, whether `q` exists, and the best LCA candidate found inside this subtree.

```go
func lcaWhenNodesMayBeMissingNoGlobal(root, p, q *TreeNode) *TreeNode {
	type state struct {
		hasP bool
		hasQ bool
		lca  *TreeNode
	}

	var dfs func(*TreeNode) state
	dfs = func(node *TreeNode) state {
		if node == nil {
			return state{}
		}

		left := dfs(node.Left)
		right := dfs(node.Right)

		hasP := node == p || left.hasP || right.hasP
		hasQ := node == q || left.hasQ || right.hasQ

		if left.lca != nil {
			// Left subtree already found the lowest answer; keep it.
			return state{hasP: hasP, hasQ: hasQ, lca: left.lca}
		}
		if right.lca != nil {
			// Right subtree already found the lowest answer; keep it.
			return state{hasP: hasP, hasQ: hasQ, lca: right.lca}
		}
		if hasP && hasQ {
			// No child has an LCA, so this is the first node covering both.
			return state{hasP: hasP, hasQ: hasQ, lca: node}
		}
		// Only one or zero targets found so far; bubble existence upward.
		return state{hasP: hasP, hasQ: hasQ}
	}

	res := dfs(root)
	if res.hasP && res.hasQ {
		return res.lca
	}
	return nil
}
```

The child `lca` checks come before `hasP && hasQ` at the current node. If a child already found the LCA, the current node is only a higher ancestor and must not overwrite the lower answer.

### Ancestor-Set LCA With Parent Map

If nodes have parent pointers, or if you build them first, LCA becomes an ancestor-set problem:

```text
Mark every ancestor of p.
Walk upward from q.
The first marked node is the lowest shared ancestor.
```

When the tree does not already expose `Parent`, build a parent map with DFS. The same map also validates that both target pointers are actually in the tree.

```go
func lowestCommonAncestorParentMap(root, p, q *TreeNode) *TreeNode {
	parent := map[*TreeNode]*TreeNode{}

	var build func(*TreeNode, *TreeNode)
	build = func(node, par *TreeNode) {
		if node == nil {
			return
		}
		parent[node] = par
		build(node.Left, node)
		build(node.Right, node)
	}
	build(root, nil)

	if _, ok := parent[p]; !ok {
		return nil
	}
	if _, ok := parent[q]; !ok {
		return nil
	}

	ancestors := map[*TreeNode]bool{}
	for cur := p; cur != nil; cur = parent[cur] {
		ancestors[cur] = true
	}

	for cur := q; cur != nil; cur = parent[cur] {
		if ancestors[cur] {
			return cur
		}
	}
	return nil
}
```

This is also `O(n)` time and `O(n)` space. The useful shift is mental: once you materialize ancestors, you can stop thinking of the tree as only recursive children.

That shift creates the rest of this pattern family:

| Tweak | Problem shape |
| --- | --- |
| return target evidence upward | classic LCA |
| prove both targets exist | LCA II / missing-node variant |
| store every ancestor of one node | parent-map LCA |
| add child-to-parent edges | Distance K, infection time |
| compare two root paths | step-by-step directions |
| answer many ancestor queries | depth, binary lifting, Euler tour |

### Distance K

Problem statement: given the root of a binary tree, a `target` node, and an integer `k`, return all node values whose shortest path from `target` has exactly `k` edges. The answer can include descendants, ancestors, or nodes in a different subtree reached by going up first.

Example:

```text
        3
       / \
      5   1
     / \ / \
    6  2 0  8
      / \
     7   4

target = 5, k = 2
answer = [7, 4, 1]
```

The key twist is that the tree only stores child pointers, but the shortest path may need to move from child to parent. Build a parent map, then BFS from `target` as if the tree were an undirected graph.

```go
func distanceK(root, target *TreeNode, k int) []int {
	parent := map[*TreeNode]*TreeNode{}

	var build func(*TreeNode, *TreeNode)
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
	dist := 0

	for len(q) > 0 {
		if dist == k {
			ans := make([]int, 0, len(q))
			for _, node := range q {
				ans = append(ans, node.Val)
			}
			return ans
		}

		size := len(q)
		for i := 0; i < size; i++ {
			node := q[0]
			q = q[1:]
			for _, next := range []*TreeNode{node.Left, node.Right, parent[node]} {
				if next != nil && !seen[next] {
					seen[next] = true
					q = append(q, next)
				}
			}
		}
		dist++
	}

	return nil
}
```

This same tweak creates:

| Problem | Graph interpretation |
| --- | --- |
| All Nodes Distance K | BFS from target in undirected tree |
| Amount of Time to Infect Tree | BFS layers until all reachable nodes infected |
| Step-By-Step Directions | find path root-to-start and root-to-dest, trim common prefix |
| Distance Between Two Nodes | `depth(a)+depth(b)-2*depth(lca)` |

---

## Pattern 8: BST Is Binary Tree Plus Ordering

BST deserves its own focused progression because the useful intuition starts from sorted inorder traversal, then turns into validation, search-path pruning, range pruning, predecessor/successor reasoning, subtree summaries, and sorted rebuilds.

See [BST Staff Interview Prep In Go](bst-staff-interview-prep-go.md) for the dedicated tutorial with diagrams and Go implementations.

---

## Pattern 9: Construction Is Boundary Management

Tree construction problems are array/string parsing problems. The key is to choose what uniquely identifies the root and what bounds the subtree.

| Input | Root source | Boundary source |
| --- | --- | --- |
| preorder + inorder | next preorder item | root index in inorder |
| postorder + inorder | previous postorder item | root index in inorder |
| preorder + postorder | root from preorder | ambiguous unless full tree constraints are known |
| sorted array | middle index | index range |
| sorted linked list | slow/fast middle or inorder simulation | list segment |
| BST preorder | next preorder item | low/high bounds |
| level order | queue of parents | child slots |
| serialized string | tokens | null markers or depth markers |

### Build From Preorder And Inorder

```go
func buildTree(preorder []int, inorder []int) *TreeNode {
	pos := make(map[int]int, len(inorder))
	for i, v := range inorder {
		pos[v] = i
	}

	pre := 0
	var build func(int, int) *TreeNode
	build = func(lo, hi int) *TreeNode {
		if lo > hi {
			return nil
		}

		rootVal := preorder[pre]
		pre++
		mid := pos[rootVal]

		root := &TreeNode{Val: rootVal}
		root.Left = build(lo, mid-1)
		root.Right = build(mid+1, hi)
		return root
	}

	return build(0, len(inorder)-1)
}
```

Why preorder builds left first:

```text
preorder is root, then entire left subtree, then entire right subtree.
Once inorder gives the left subtree boundary, the next preorder value must belong to the left subtree.
```

### Serialize And Deserialize

Tweak: instead of two arrays, the traversal itself must preserve null structure.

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
	tokens := strings.Split(data, ",")
	i := 0

	var build func() *TreeNode
	build = func() *TreeNode {
		if tokens[i] == "#" {
			i++
			return nil
		}
		v, _ := strconv.Atoi(tokens[i])
		i++
		node := &TreeNode{Val: v}
		node.Left = build()
		node.Right = build()
		return node
	}

	return build()
}
```

Serialization memory hook:

```text
A traversal without nulls may not identify shape.
Add null markers or add another traversal/boundary source.
```

---

## Pattern 10: Mutation And Rewiring

Mutation problems are dangerous because traversal order decides whether you lose a pointer before using it.

| Operation | Safe traversal |
| --- | --- |
| invert tree | preorder or postorder |
| flatten to linked list | postorder from right to left, or iterative stack |
| prune subtrees | postorder |
| delete nodes and return forest | postorder |
| connect next right pointers | BFS or perfect-tree pointer walk |
| add one row | BFS to depth-1 or DFS with depth |
| recover swapped BST | inorder detection, then swap values |

### Flatten Binary Tree To Linked List

Right-to-left preorder using a previous pointer:

```go
func flatten(root *TreeNode) {
	var prev *TreeNode

	var dfs func(*TreeNode)
	dfs = func(node *TreeNode) {
		if node == nil {
			return
		}

		dfs(node.Right)
		dfs(node.Left)

		node.Right = prev
		node.Left = nil
		prev = node
	}

	dfs(root)
}
```

Why right first:

```text
The final list is preorder root-left-right.
Building it backward means visit right, then left, then root.
```

### Delete Nodes And Return Forest

Postorder is safe because children decide their own final roots before the parent possibly disappears.

```go
func delNodes(root *TreeNode, toDelete []int) []*TreeNode {
	del := map[int]bool{}
	for _, v := range toDelete {
		del[v] = true
	}

	var forest []*TreeNode
	var dfs func(*TreeNode, bool) *TreeNode
	dfs = func(node *TreeNode, isRoot bool) *TreeNode {
		if node == nil {
			return nil
		}

		deleted := del[node.Val]
		if isRoot && !deleted {
			forest = append(forest, node)
		}

		node.Left = dfs(node.Left, deleted)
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

---

## Pattern 11: Identity, Symmetry, And Canonical Forms

When the question compares trees or subtrees, you need a shape-aware representation.

| Problem | Representation |
| --- | --- |
| Same Tree | direct pairwise recursion |
| Symmetric Tree | mirror recursion |
| Subtree of Another Tree | direct match at each node, or serialization/hash |
| Find Duplicate Subtrees | postorder serialization or subtree IDs |
| Flip Equivalent Trees | canonical child ordering or recursive cross-match |
| Leaf Similar Trees | leaf sequence |

### Symmetric Tree

```go
func isSymmetric(root *TreeNode) bool {
	var mirror func(*TreeNode, *TreeNode) bool
	mirror = func(a, b *TreeNode) bool {
		if a == nil || b == nil {
			return a == b
		}
		return a.Val == b.Val &&
			mirror(a.Left, b.Right) &&
			mirror(a.Right, b.Left)
	}

	if root == nil {
		return true
	}
	return mirror(root.Left, root.Right)
}
```

### Duplicate Subtrees With IDs

Serializing strings works, but subtree IDs avoid repeated long strings.

```go
func findDuplicateSubtrees(root *TreeNode) []*TreeNode {
	type key struct {
		val         int
		left, right int
	}

	ids := map[key]int{}
	freq := map[int]int{}
	nextID := 1
	var ans []*TreeNode

	var dfs func(*TreeNode) int
	dfs = func(node *TreeNode) int {
		if node == nil {
			return 0
		}

		k := key{node.Val, dfs(node.Left), dfs(node.Right)}
		id, ok := ids[k]
		if !ok {
			id = nextID
			nextID++
			ids[k] = id
		}

		freq[id]++
		if freq[id] == 2 {
			ans = append(ans, node)
		}
		return id
	}

	dfs(root)
	return ans
}
```

---

## Pattern 12: Complete And Perfect Tree Math

Complete/perfect tree problems use structural guarantees. Do not solve them like arbitrary trees if the guarantee is the point.

| Guarantee | Useful fact |
| --- | --- |
| perfect tree | every internal node has two children and all leaves same depth |
| complete tree | all levels full except maybe last, filled left to right |
| heap-like index | node positions map to array indexes |

### Count Complete Tree Nodes

```go
func countNodes(root *TreeNode) int {
	if root == nil {
		return 0
	}

	leftDepth := 0
	for n := root; n != nil; n = n.Left {
		leftDepth++
	}

	rightDepth := 0
	for n := root; n != nil; n = n.Right {
		rightDepth++
	}

	if leftDepth == rightDepth {
		return (1 << leftDepth) - 1
	}
	return 1 + countNodes(root.Left) + countNodes(root.Right)
}
```

Why it works:

```text
In a complete tree, equal leftmost and rightmost depths prove the subtree is perfect.
```

This is not valid for arbitrary binary trees.

---

## Pattern 13: Hard Tree DP State Machines

Some problems require each node to return multiple states, not one scalar.

The staff-level move:

```text
Name each state as a contract with the parent.
Do not let state names depend on implementation details.
```

### House Robber III

State:

```text
rob: best money if this node is robbed
skip: best money if this node is not robbed
```

```go
func rob(root *TreeNode) int {
	var dfs func(*TreeNode) (robThis int, skipThis int)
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

### Binary Tree Cameras

Greedy postorder states:

```text
0 = needs camera from parent
1 = has camera
2 = covered without camera
```

```go
func minCameraCover(root *TreeNode) int {
	cameras := 0

	var dfs func(*TreeNode) int
	dfs = func(node *TreeNode) int {
		if node == nil {
			return 2
		}

		left := dfs(node.Left)
		right := dfs(node.Right)

		if left == 0 || right == 0 {
			cameras++
			return 1
		}
		if left == 1 || right == 1 {
			return 2
		}
		return 0
	}

	if dfs(root) == 0 {
		cameras++
	}
	return cameras
}
```

Why nil returns covered:

```text
An absent child must not force a camera.
```

### Maximum Sum BST In Binary Tree

State:

```text
isBST, minVal, maxVal, sum
```

```go
func maxSumBST(root *TreeNode) int {
	type info struct {
		ok       bool
		minVal   int
		maxVal   int
		sum      int
	}

	best := 0

	var dfs func(*TreeNode) info
	dfs = func(node *TreeNode) info {
		if node == nil {
			return info{ok: true, minVal: math.MaxInt, maxVal: math.MinInt}
		}

		left := dfs(node.Left)
		right := dfs(node.Right)

		if left.ok && right.ok && left.maxVal < node.Val && node.Val < right.minVal {
			sum := left.sum + right.sum + node.Val
			best = max(best, sum)
			return info{
				ok:     true,
				minVal: min(left.minVal, node.Val),
				maxVal: max(right.maxVal, node.Val),
				sum:    sum,
			}
		}

		return info{ok: false}
	}

	dfs(root)
	return best
}
```

This is validate-BST plus postorder aggregation.

---

## The Pattern Ladder

Use this sequence to recollect the whole space. Each row changes exactly one major idea.

| Step | New question | New pattern | Representative problems |
| --- | --- | --- | --- |
| 1 | Can I visit every node? | plain DFS | preorder, inorder, postorder |
| 2 | Does parent context matter? | pass-down state | good nodes, path sum, max ancestor diff |
| 3 | Is the answer only at leaves? | leaf-scored DFS | root-to-leaf paths, sum root-to-leaf numbers |
| 4 | Can a path start at any ancestor? | prefix map with backtracking | Path Sum III |
| 5 | Does parent need child summaries? | postorder return | height, balance, diameter |
| 6 | Can the path turn at a node? | return one branch, score two branches | max path sum, univalue path |
| 7 | Are there multiple local states? | tree DP state machine | robber, cameras, max-sum BST |
| 8 | Is order by depth required? | BFS levels | level order, min depth, right view |
| 9 | Does position matter? | coordinates/indexes | width, vertical traversal, top/bottom view |
| 10 | Do nodes talk through ancestors? | LCA / parent map | LCA, distance K, infection time |
| 11 | Does ordering constrain values? | BST overlay | validate, kth, iterator, range sum |
| 12 | Must we rebuild shape? | construction boundaries | build from traversals, serialize/deserialize |
| 13 | Are pointers changed? | mutation order | flatten, prune, delete forest, connect next |
| 14 | Are subtrees compared? | canonical identity | same, symmetric, duplicate subtrees |
| 15 | Is the tree complete/perfect? | structural math | count complete nodes, completeness check |

---

## Interview Decision Tree

```text
1. Is it a BST?
   yes -> can inorder, bounds, or range pruning solve it?
   no  -> continue.

2. Does the answer depend on root-to-current context?
   yes -> preorder pass-down state.

3. Does the answer depend on both children before deciding?
   yes -> postorder return summary.

4. Does the answer group by level or visible side?
   yes -> BFS with level size.

5. Does position matter beyond depth?
   yes -> attach row/col/index coordinates.

6. Do we need to move upward from a node?
   yes -> LCA, path-to-root, or parent map.

7. Is the input a traversal/string and the output a tree?
   yes -> choose root source and boundary source.

8. Is the output a modified tree?
   yes -> choose traversal order that preserves needed pointers.

9. Are subtrees being compared or deduplicated?
   yes -> pair recursion, mirror recursion, serialization, or subtree IDs.
```

---

## Staff-Level Problem Set By Tweak

Do not grind these randomly. Move down the table and say aloud what changed from the previous row.

| Tweak | Problems to practice |
| --- | --- |
| Traversal mechanics | Binary Tree Preorder/Inorder/Postorder Traversal, N-ary Traversal if desired |
| Basic DFS return | Maximum Depth, Minimum Depth, Count Complete Tree Nodes |
| Leaf scoring | Path Sum, Path Sum II, Sum Root to Leaf Numbers, Binary Tree Paths |
| Downward ancestor state | Count Good Nodes, Maximum Difference Between Node and Ancestor, Pseudo-Palindromic Paths |
| Any ancestor-to-node path | Path Sum III |
| Height plus global answer | Diameter, Longest Univalue Path, Longest ZigZag Path |
| Turn-at-node score | Binary Tree Maximum Path Sum |
| Multi-state DP | House Robber III, Binary Tree Cameras, Distribute Coins, Maximum Sum BST |
| BFS levels | Level Order, Zigzag Level Order, Average of Levels, Right Side View, Find Largest Value in Each Tree Row |
| Index/coordinates | Maximum Width, Vertical Order/Traversal, Top View, Bottom View, Boundary Traversal |
| Ancestors | Lowest Common Ancestor, LCA II/III/IV variants, Step-By-Step Directions |
| Parent map graph | All Nodes Distance K, Amount of Time for Binary Tree to Be Infected |
| BST ordering | Validate BST, Kth Smallest, BST Iterator, Recover BST, Delete Node in BST |
| BST pruning | Range Sum BST, Trim BST, Closest BST Value, Two Sum IV |
| Construction | Construct From Preorder+Inorder, Inorder+Postorder, Sorted Array to BST, Recover From Preorder |
| Serialization | Serialize/Deserialize Binary Tree, Serialize/Deserialize BST, Verify Preorder Serialization |
| Mutation | Invert, Flatten, Prune, Delete Nodes and Return Forest, Add One Row |
| Identity | Same Tree, Symmetric Tree, Subtree of Another Tree, Find Duplicate Subtrees, Flip Equivalent |
| Complete/perfect | Check Completeness, Count Complete Tree Nodes, Populating Next Right Pointers |
| Query-heavy follow-up | Height After Subtree Removal Queries, repeated LCA with binary lifting, Euler tour subtree ranges |

---

## Common Pitfalls

- Treating a BST as valid by checking only immediate children.
- Forgetting that maximum path sum may contain all negative values.
- Returning a two-child path to the parent when only one branch can be extended upward.
- Using sibling branch prefix sums because a map was not backtracked.
- Losing pointers during mutation before both children are processed.
- Assuming classic LCA works when one or both target nodes may be absent.
- Using BFS queue order for vertical traversal when the problem requires sorting ties by value.
- Letting complete-tree index values overflow by not normalizing per level.
- Appending a mutable path slice into answers without copying.
- Choosing nil base cases before deciding what the return value means.

---

## Minimal Go Helpers

LeetCode often does not let you import helpers from another file, but short helpers improve clarity:

```go
func max(a, b int) int {
	if a > b {
		return a
	}
	return b
}

func min(a, b int) int {
	if a < b {
		return a
	}
	return b
}

func abs(x int) int {
	if x < 0 {
		return -x
	}
	return x
}
```

Use `math.MinInt`, `math.MaxInt`, `sort.Slice`, `strconv`, and `strings` where appropriate.

---

## The Recollection Script

Before coding, say this:

```text
1. What does dfs return?
2. What state comes from ancestors?
3. Where is the answer recorded: before children, at leaves, after children, or per level?
4. Can the answer use both children, or must the returned value be extendable through one child?
5. Do I need order, coordinates, parent links, BST bounds, or mutation safety?
```

If you can answer those five questions, the implementation is usually mechanical.
