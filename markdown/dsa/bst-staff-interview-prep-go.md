# BST Staff Interview Prep In Go

Audience: senior and staff interviews
Language: Go 1.22+
Goal: learn binary search tree problems as a small set of problem families built from BST ordering.

This note is split from the broader binary-tree tutorial. Keep the general DFS/BFS/LCA patterns in [binary-tree-recreated.md](binary-tree-recreated.md); use this note when the tree has the BST ordering guarantee.

---

## The Core Rule

A BST is a binary tree with this extra rule:

```text
left subtree values < node.Val < right subtree values
```

Start with inorder traversal, not search.

```text
inorder(node) = inorder(left), node, inorder(right)
```

Because every left value is smaller and every right value is larger, inorder traversal emits a sorted stream.

![BST inorder creates a sorted stream](assets/bst-staff-interview-prep-go/01-inorder-sorted-stream.svg)

---

## Go Baseline

```go
type TreeNode struct {
	Val   int
	Left  *TreeNode
	Right *TreeNode
}
```

---

## BST Family 1: Inorder Stream Problems

Use when sorted order directly answers the prompt.

Common problems:

| Problem | What it asks | Why BST order fits |
| --- | --- | --- |
| [Kth Smallest Element in a BST](https://leetcode.com/problems/kth-smallest-element-in-a-bst/) | return the `k`th emitted value in sorted order | inorder emits sorted values |
| [Binary Search Tree Iterator](https://leetcode.com/problems/binary-search-tree-iterator/) | support repeated `Next()` and `HasNext()` in sorted order | iterative inorder exposes one value at a time |
| [Validate Binary Search Tree](https://leetcode.com/problems/validate-binary-search-tree/) | decide whether the tree obeys BST ordering | inorder stream must be strictly increasing |

### Kth Smallest In BST

Problem statement: given the root of a BST and an integer `k`, return the `k`th smallest value, using 1-indexing.

The sorted stream is the answer source. You do not need to store all values; stop when the `k`th value is emitted.

```go
func kthSmallest(root *TreeNode, k int) int {
	var stack []*TreeNode
	curr := root

	for curr != nil || len(stack) > 0 {
		for curr != nil {
			stack = append(stack, curr)
			curr = curr.Left
		}

		curr = stack[len(stack)-1]
		stack = stack[:len(stack)-1]
		k--
		if k == 0 {
			return curr.Val
		}
		curr = curr.Right
	}

	return 0
}
```

Recursive version:

```go
func kthSmallestRecursive(root *TreeNode, k int) int {
	remaining := k
	ans := 0

	var inorder func(*TreeNode) bool
	inorder = func(node *TreeNode) bool {
		if node == nil {
			return false
		}
		if inorder(node.Left) {
			return true
		}
		remaining--
		if remaining == 0 {
			ans = node.Val
			return true
		}
		return inorder(node.Right)
	}

	inorder(root)
	return ans
}
```

Related problem shape: if the interviewer asks for repeated `Next()` / `HasNext()`, the iterative stack becomes `BSTIterator`. The stack holds the path to the next smallest node.

---

### Validate BST

Problem statement: given the root of a binary tree, return whether it is a valid BST. Duplicates are usually invalid unless the problem explicitly allows them.

![Validate BST with inherited bounds](assets/bst-staff-interview-prep-go/02-validate-bounds.svg)

There are two clean ways to think about validation:

| Method | Invariant |
| --- | --- |
| inorder | the emitted stream must be strictly increasing |
| bounds | every node must fit the range created by all ancestors |

Bounds are often clearer in interviews because they expose why local parent-child checks fail.

```go
func isValidBST(root *TreeNode) bool {
	var dfs func(*TreeNode, int64, int64) bool
	dfs = func(node *TreeNode, low, high int64) bool {
		if node == nil {
			return true
		}
		v := int64(node.Val)
		if v <= low || v >= high {
			return false
		}
		return dfs(node.Left, low, v) && dfs(node.Right, v, high)
	}

	return dfs(root, math.MinInt64, math.MaxInt64)
}
```

Use `int64` bounds because node values may be `math.MinInt32` or `math.MaxInt32`.

Inorder alternate:

```go
func isValidBSTInorder(root *TreeNode) bool {
	var prev *TreeNode

	var dfs func(*TreeNode) bool
	dfs = func(node *TreeNode) bool {
		if node == nil {
			return true
		}
		if !dfs(node.Left) {
			return false
		}
		if prev != nil && node.Val <= prev.Val {
			return false
		}
		prev = node
		return dfs(node.Right)
	}

	return dfs(root)
}
```

---

## BST Family 2: One Comparison Path Problems

Use when one comparison tells you which side can still contain the answer.

Common problems:

| Problem | What it asks | Why one path fits |
| --- | --- | --- |
| [Search in a Binary Search Tree](https://leetcode.com/problems/search-in-a-binary-search-tree/) | find the node whose value equals `target` | each comparison discards half the remaining tree shape |
| [Insert into a Binary Search Tree](https://leetcode.com/problems/insert-into-a-binary-search-tree/) | add a value while preserving BST order | the nil slot on the search path is the insertion point |
| [Delete Node in a BST](https://leetcode.com/problems/delete-node-in-a-bst/) | remove a value while preserving BST order | search is one path; only the found node needs repair |
| [Lowest Common Ancestor of a Binary Search Tree](https://leetcode.com/problems/lowest-common-ancestor-of-a-binary-search-tree/) | return the lowest ancestor that contains both targets | when values split around a node, that node is the LCA |

![BST search path family](assets/bst-staff-interview-prep-go/03-search-path-tweaks.svg)

You don't need to DFS both children. At each node, one comparison decides which side can still contain the answer.

### Search In BST

Problem statement: given the root of a BST and a `target`, return the node whose value equals `target`, or `nil` if it does not exist.

```go
func searchBST(root *TreeNode, target int) *TreeNode {
	for root != nil {
		if target == root.Val {
			return root
		}
		if target < root.Val {
			root = root.Left
		} else {
			root = root.Right
		}
	}
	return nil
}
```

### Insert Into BST

Problem statement: given the root of a BST and a value `val`, insert `val` while preserving BST order and return the root.

Insert uses the same path and stops at the nil child slot where the value belongs.

```go
func insertIntoBST(root *TreeNode, val int) *TreeNode {
	if root == nil {
		return &TreeNode{Val: val}
	}
	if val < root.Val {
		root.Left = insertIntoBST(root.Left, val)
	} else if val > root.Val {
		root.Right = insertIntoBST(root.Right, val)
	}
	return root
}
```

This version ignores duplicates. If the problem allows duplicates, the prompt must define whether equal values go left, right, or are counted in the node.

### Delete Node In BST

Problem statement: given the root of a BST and a `key`, delete the node whose value equals `key` while preserving BST order, then return the root.

Delete has one extra step: after finding the node, repair the tree. The clean recursive way to think about it is:

```text
deleteNode(root, key) returns the new root of this subtree after deletion.
```

This is the template:

```go
func deleteNode(root *TreeNode, key int) *TreeNode {
	if root == nil {
		return nil
	}
	if key < root.Val {
		root.Left = deleteNode(root.Left, key)
		return root
	}
	if key > root.Val {
		root.Right = deleteNode(root.Right, key)
		return root
	}

  // handle the deletion here and return replacement
  // delete node is leaf  -- return nil
  // deleted node has one child -- return the child
  // deleted node has both the child -- toughest -- either return the predecessor or successor and rebalance the tree or simply swap.
}
```

Note: Why this ?

```go
if key < root.Val {
	root.Left = deleteNode(root.Left, key)
	return root
}
```

This is not returning "the parent" as a special object. It is returning the current subtree root.

The rule is:

```text
every call returns the node that should replace the node passed into that call
```

In the search branch, `key < root.Val`, the current `root` is not the node being deleted. The deletion happens somewhere inside `root.Left`. After `root.Left` is repaired, the current `root` still remains the root of this subtree, so the correct replacement for this call is still `root`.

If this returned `root.Left` instead, the caller would accidentally cut out the current node. `return root` means: "I repaired my child pointer; keep me connected."

Small example:

```text
delete 1 from:

    8
   /
  3
 /
1

At node 3:
3.Left = deleteNode(1, 1)  // returns nil
return 3                   // 3 still belongs under 8

At node 8:
8.Left = 3
return 8
```

After the target is found, the only real question is: what subtree root should replace this node?

| Variant | What changes in the two-child case | What gets returned |
| --- | --- | --- |
| return old right subtree | attach old left subtree to leftmost node of old right subtree | old right subtree root |
| return old left subtree | attach old right subtree to rightmost node of old left subtree | old left subtree root |
| copy successor value | copy successor value into current node, then delete successor from right subtree | current `root` |
| iterative parent rewire | no recursive return path exists, so carry `parent` and assign `parent.Left` or `parent.Right` directly | original root, via dummy root if needed |



#### Repair Delta 1: Return Old Right Subtree

![BST delete by returning the old right subtree](assets/bst-staff-interview-prep-go/03c-delete-return-old-right.svg)

When the node has two children, one intuitive move is:

```text
1. Keep the right subtree as the replacement root.
2. Find the leftmost node in that right subtree.
3. Attach the deleted node's left subtree as that leftmost node's left child.
4. Return the right subtree.
```

In the example, `root.Right` is `8`, so `8` is returned. The successor `6` is only the attachment point:

```go
replacement := root.Right // 8
succ := replacement       // starts at 8
for succ.Left != nil {
	succ = succ.Left      // moves to 6
}
succ.Left = root.Left     // 3 hangs under 6
return replacement        // returns 8, not 6
```

That is the only special two-child repair for this variant. The full standalone code is collected after the recursive variants.

#### Repair Delta 2: Return Old Left Subtree

![BST delete by returning the old left subtree](assets/bst-staff-interview-prep-go/03d-delete-return-old-left.svg)

The old-left-subtree version is the mirror image:

```text
1. Keep the left subtree as the replacement root.
2. Find the rightmost node in that left subtree.
3. Attach the deleted node's right subtree as that rightmost node's right child.
4. Return the left subtree.
```

Why this works: the rightmost node in the old left subtree is the largest value still smaller than the deleted node. It has no right child, and every value in the old right subtree is larger than it, so the old right subtree can safely hang there.

Symmetrically, this version returns oldLeft. In the example, oldLeft is `3`, so `3` becomes the subtree root. The predecessor `4` is only the attachment point:

```go
replacement := root.Left // 3
pred := replacement      // starts at 3
for pred.Right != nil {
	pred = pred.Right    // moves to 4
}
pred.Right = root.Right  // 8 hangs under 4
return replacement       // returns 3, not 4
```

That is the mirrored two-child repair. The search branch and zero/one-child cases stay the same as the shared recursive skeleton.

#### Repair Delta 3: Copy Successor Value

![BST delete by copying the successor value](assets/bst-staff-interview-prep-go/03e-delete-copy-successor-fixed.svg)

This variant changes what "repair" means. Instead of returning a different subtree root, it keeps the current node object, copies the successor's value into it, and then deletes the duplicate successor from the right subtree.

```text
1. Find the successor: leftmost node in root.Right.
2. Copy successor.Val into root.Val.
3. Delete successor.Val from root.Right.
4. Return root, because the subtree root object stayed in place.
```

The two-child repair block is:

```go
succ := root.Right
for succ.Left != nil {
	succ = succ.Left
}
root.Val = succ.Val
root.Right = deleteNode(root.Right, succ.Val)
return root
```

#### Full Recursive Code For The Three Repairs

These are alternative standalone implementations. In practice, pick one `deleteNode`; do not paste all three into the same file with the same function name.

Return old right subtree:

```go
func deleteNode(root *TreeNode, key int) *TreeNode {
	if root == nil {
		return nil
	}
	if key < root.Val {
		root.Left = deleteNode(root.Left, key)
		return root
	}
	if key > root.Val {
		root.Right = deleteNode(root.Right, key)
		return root
	}

	if root.Left == nil {
		return root.Right
	}
	if root.Right == nil {
		return root.Left
	}

	replacement := root.Right
	succ := replacement
	for succ.Left != nil {
		succ = succ.Left
	}
	succ.Left = root.Left
	return replacement
}
```

Return old left subtree:

```go
func deleteNode(root *TreeNode, key int) *TreeNode {
	if root == nil {
		return nil
	}
	if key < root.Val {
		root.Left = deleteNode(root.Left, key)
		return root
	}
	if key > root.Val {
		root.Right = deleteNode(root.Right, key)
		return root
	}

	if root.Left == nil {
		return root.Right
	}
	if root.Right == nil {
		return root.Left
	}

	replacement := root.Left
	pred := replacement
	for pred.Right != nil {
		pred = pred.Right
	}
	pred.Right = root.Right
	return replacement
}
```

Copy successor value:

```go
func deleteNode(root *TreeNode, key int) *TreeNode {
	if root == nil {
		return nil
	}
	if key < root.Val {
		root.Left = deleteNode(root.Left, key)
		return root
	}
	if key > root.Val {
		root.Right = deleteNode(root.Right, key)
		return root
	}

	if root.Left == nil {
		return root.Right
	}
	if root.Right == nil {
		return root.Left
	}

	succ := root.Right
	for succ.Left != nil {
		succ = succ.Left
	}
	root.Val = succ.Val
	root.Right = deleteNode(root.Right, succ.Val)
	return root
}
```

#### Iterative Parent Rewire

The recursive versions repair the tree by returning a replacement subtree root to the caller:

```go
root.Left = deleteNode(root.Left, key)
```

In an iterative version there is no caller frame waiting for that returned value. So the bottom-up idea is:

```text
carry the parent yourself, then mutate parent.Left or parent.Right directly
```

Build it in three pieces.

##### Building Block 1: Search With A Trailing Parent

During search, `curr` is the node being inspected and `parent` is the node that points to `curr`.

```go
parent := dummy
curr := root

for curr != nil && curr.Val != key {
	parent = curr
	if key < curr.Val {
		curr = curr.Left
	} else {
		curr = curr.Right
	}
}
```

The dummy node is just a fake parent above the real root:

```go
dummy := &TreeNode{Right: root}
```

That makes deleting the original root look like any other delete. If the root is physically removed, the final assignment becomes `dummy.Right = child`, and the function returns `dummy.Right`.

##### Building Block 2: Leaf And One-Child Delete

If `curr` has zero or one child, deletion is only a bypass:

```text
parent.childPointer = replacementChild
```

![BST iterative delete building blocks](assets/bst-staff-interview-prep-go/03f-delete-iterative-building-blocks.svg)

The code chooses the only possible replacement child:

```go
var child *TreeNode
if curr.Left != nil {
	child = curr.Left
} else {
	child = curr.Right
}
```

That covers both cases:

| Case | `child` becomes | Rewire effect |
| --- | --- | --- |
| leaf node | `nil` | parent stops pointing to `curr` |
| one child | that child | parent skips `curr` and points to the child |

Then the same final block works for left-child and right-child positions:

```go
if parent.Left == curr {
	parent.Left = child
} else {
	parent.Right = child
}
```

##### Building Block 3: Reduce Two Children To One-Child Delete

The final rewire block cannot directly delete a node with two children. If `curr` has both children, first copy a sorted neighbor into `curr`, then physically remove that neighbor from lower in the tree.

This version uses the predecessor:

```text
predecessor = rightmost node in curr.Left
```

![BST iterative delete two-child reduction](assets/bst-staff-interview-prep-go/03g-delete-iterative-two-child-reduction.svg)

Use one example: delete `8`. Since `8` has two children, copy predecessor value `6` into it. Now the original target is logically deleted, but a duplicate `6` still exists lower in the tree.

`pred` and `predParent` have different jobs:

| Variable | Meaning | Why it is needed |
| --- | --- | --- |
| `pred` | the inorder predecessor, meaning the rightmost node in `curr.Left` | its value is copied into `curr.Val` |
| `predParent` | the parent of `pred` | after copying, the old `pred` node is now a duplicate, so this parent pointer is needed to remove it |

After `curr.Val = pred.Val`, the physical node to remove is no longer the original `curr`. It is the lower duplicate `pred`. So the code resets the general rewire variables:

```go
parent = predParent
curr = pred
```

After that assignment:

```text
parent = parent of the node we are about to physically remove
curr   = node we are about to physically remove
```

Now the leaf/one-child block can delete `pred`. Because `pred` was the rightmost node in the original target's left subtree, it cannot have a right child. It may have a left child, and that child takes `pred`'s old place.

##### Full Iterative Code

```go
func deleteNode(root *TreeNode, key int) *TreeNode {
	dummy := &TreeNode{Right: root}
	parent := dummy
	curr := root

	for curr != nil && curr.Val != key {
		parent = curr
		if key < curr.Val {
			curr = curr.Left
		} else {
			curr = curr.Right
		}
	}
	if curr == nil {
		return dummy.Right
	}

	if curr.Left != nil && curr.Right != nil {
		predParent := curr
		pred := curr.Left
		for pred.Right != nil {
			predParent = pred
			pred = pred.Right
		}

		curr.Val = pred.Val
		parent = predParent
		curr = pred
	}

	var child *TreeNode
	if curr.Left != nil {
		child = curr.Left
	} else {
		child = curr.Right
	}

	if parent.Left == curr {
		parent.Left = child
	} else {
		parent.Right = child
	}
	return dummy.Right
}
```

---

## BST Family 3: Range Pruning

Use when the prompt gives a value interval and BST order lets you skip entire subtrees.

Common problems:

| Problem | What it asks | Why BST order fits |
| --- | --- | --- |
| [Range Sum of BST](https://leetcode.com/problems/range-sum-of-bst/) | sum values between `low` and `high` | if a node is too small or too large, one whole side is irrelevant |
| [Trim a Binary Search Tree](https://leetcode.com/problems/trim-a-binary-search-tree/) | remove every node outside `[low, high]` and return the new root | skipped sides can be replaced by the only side that may still be valid |

![BST range pruning family](assets/bst-staff-interview-prep-go/04-range-pruning.svg)

The pruning logic comes directly from sorted order:

```text
node.Val < low  -> left subtree is also too small
node.Val > high -> right subtree is also too large
```

### Range Sum BST

Problem statement: given a BST and integers `low` and `high`, return the sum of all node values in `[low, high]`.

```go
func rangeSumBST(root *TreeNode, low, high int) int {
	if root == nil {
		return 0
	}
	if root.Val < low {
		return rangeSumBST(root.Right, low, high)
	}
	if root.Val > high {
		return rangeSumBST(root.Left, low, high)
	}
	return root.Val +
		rangeSumBST(root.Left, low, high) +
		rangeSumBST(root.Right, low, high)
}
```

### Trim BST

Problem statement: given a BST and range `[low, high]`, remove every node outside the range and return the new root.

```go
func trimBST(root *TreeNode, low, high int) *TreeNode {
	if root == nil {
		return nil
	}
	if root.Val < low {
		return trimBST(root.Right, low, high)
	}
	if root.Val > high {
		return trimBST(root.Left, low, high)
	}
	root.Left = trimBST(root.Left, low, high)
	root.Right = trimBST(root.Right, low, high)
	return root
}
```

---

## BST Family 4: Sorted Neighbors

Use when the answer is the nearest smaller/larger value, or when sorted order enables two-pointer movement.

Common problems:

| Problem | What it asks | Why BST order fits |
| --- | --- | --- |
| [Closest Binary Search Tree Value](https://leetcode.com/problems/closest-binary-search-tree-value/) | return the value closest to a numeric target | one search path gives increasingly tight candidates |
| [Inorder Successor in BST](https://leetcode.com/problems/inorder-successor-in-bst/) | return the nearest smaller or larger node | BST order defines sorted neighbors |
| [Two Sum IV - Input is a BST](https://leetcode.com/problems/two-sum-iv-input-is-a-bst/) | decide whether two BST values sum to `k` | sorted traversal enables set lookup, array two pointers, or two iterators |

![BST predecessor and successor family](assets/bst-staff-interview-prep-go/05-predecessor-successor.svg)

### Closest BST Value

Problem statement: given a BST and a numeric target, return the value in the BST closest to the target.

Closest value follows one search path while keeping the best value seen so far. LC 270 asks for the smaller value on a tie, so the update also accepts an equal distance with a smaller value. On `[7,3]` with target `5`, the root `7` is seen first and `3` ties it.

```go
func closestValue(root *TreeNode, target float64) int {
	best := root.Val
	for root != nil {
		d, bestD := math.Abs(float64(root.Val)-target), math.Abs(float64(best)-target)
		if d < bestD || (d == bestD && root.Val < best) {
			best = root.Val
		}
		if target < float64(root.Val) {
			root = root.Left
		} else {
			root = root.Right
		}
	}
	return best
}
```

### Two Sum IV

Problem statement: given a BST and integer `k`, return whether two distinct node values sum to `k`.

Two Sum IV can be solved three ways:

| Approach | Tradeoff |
| --- | --- |
| DFS with `seen` set | simplest, `O(n)` space |
| inorder array + two pointers | easy sorted-array reasoning, `O(n)` space |
| two BST iterators | avoids materializing all values, more code |

The shared idea is predecessor/successor movement over sorted order.

---

## BST Family 5: Postorder BST Summaries

Use when every subtree must prove whether it is a BST and report facts to its parent.

Common problems:

| Problem | What it asks | Why postorder fits |
| --- | --- | --- |
| [Largest BST Subtree](https://leetcode.com/problems/largest-bst-subtree/) | find the largest node-count subtree that is a valid BST | parent validity depends on child validity and child min/max |
| [Maximum Sum BST in Binary Tree](https://leetcode.com/problems/maximum-sum-bst-in-binary-tree/) | find the maximum-sum subtree that is a valid BST | same BST proof, but return subtree sum |

Now the answer is not a single search path or stream position. Every subtree must prove whether it is a BST and report the facts the parent needs.

```text
dfs(node) returns:
ok   -> is this subtree a BST?
min  -> minimum value in this subtree
max  -> maximum value in this subtree
sum  -> subtree sum if it is a BST
```

### Maximum Sum BST

Problem statement: given a binary tree, return the maximum sum of any subtree that is also a valid BST.

This is the opposite direction from regular Validate BST.

| Problem | Direction | State meaning |
| --- | --- | --- |
| Validate BST | top down | ancestors pass the allowed range into the child |
| Maximum Sum BST | bottom up | children return actual facts about their subtree |

![Maximum Sum BST grows subtree summaries upward](assets/bst-staff-interview-prep-go/06-maximum-sum-bst-grow-summary.svg)

Build the code from what the parent needs:

```text
ok  -> can this subtree be used as a BST child?
min -> smallest value inside this subtree
max -> largest value inside this subtree
sum -> score of this subtree if it is a BST
```

Postorder lets node `10` trust summaries already returned by its children. If the left subtree `5 -> 2, 7` returns `{ok:true, min:2, max:7, sum:14}` and the right child `15` returns `{ok:true, min:15, max:15, sum:15}`, the merge check is:

```text
left.ok && right.ok && left.max < node.Val && node.Val < right.min
true    && true     && 7        < 10       && 10       < 15
```

After that passes, return the grown subtree summary: `min=2`, `max=15`, `sum=14+10+15=39`.

Derive the nil base case from the same merge check. Empty children should be valid and should not block a leaf:

```text
empty left:  left.max < leaf.Val   -> max = -infinity
empty right: leaf.Val < right.min  -> min = +infinity
```

So `nil` returns `{ok:true, min:+infinity, max:-infinity}`. In Go, that is `min: math.MaxInt, max: math.MinInt`.

```go
func maxSumBST(root *TreeNode) int {
	type info struct {
		ok       bool
		min, max int
		sum      int
	}

	ans := 0

	var dfs func(*TreeNode) info
	dfs = func(node *TreeNode) info {
		if node == nil {
			return info{ok: true, min: math.MaxInt, max: math.MinInt}
		}

		left := dfs(node.Left)
		right := dfs(node.Right)

		if left.ok && right.ok && left.max < node.Val && node.Val < right.min {
			sum := left.sum + right.sum + node.Val
			ans = max(ans, sum)
			return info{
				ok:  true,
				min: min(left.min, node.Val),
				max: max(right.max, node.Val),
				sum: sum,
			}
		}
		return info{ok: false}
	}

	dfs(root)
	return ans
}
```

The same shape solves Largest BST Subtree by returning `size` instead of `sum`.

---

## BST Family 6: Sorted Data To Tree Shape

Use when sorted order is the input and the output should be a balanced BST.

Common problems:

| Problem | What it asks | Why sorted order fits |
| --- | --- | --- |
| [Convert Sorted Array to Binary Search Tree](https://leetcode.com/problems/convert-sorted-array-to-binary-search-tree/) | build a height-balanced BST from sorted array values | middle value becomes root, halves become subtrees |
| [Convert Sorted List to Binary Search Tree](https://leetcode.com/problems/convert-sorted-list-to-binary-search-tree/) | build a height-balanced BST from a sorted linked list | same shape, but access to middle is harder |
| [Balance a Binary Search Tree](https://leetcode.com/problems/balance-a-binary-search-tree/) | rebuild an unbalanced BST into a balanced one | inorder gives sorted values, then middle-as-root rebuilds |

![Build balanced BST from sorted data](assets/bst-staff-interview-prep-go/07-sorted-rebuild.svg)

### Convert Sorted Array To BST

Problem statement: given a sorted array, build a height-balanced BST containing the same values.

If inorder turns BST into sorted order, sorted order can be turned back into a BST. To keep height small, choose the middle value as the root of each range.

```go
func sortedArrayToBST(nums []int) *TreeNode {
	var build func(int, int) *TreeNode
	build = func(lo, hi int) *TreeNode {
		if lo > hi {
			return nil
		}
		mid := lo + (hi-lo)/2
		return &TreeNode{
			Val:   nums[mid],
			Left:  build(lo, mid-1),
			Right: build(mid+1, hi),
		}
	}

	return build(0, len(nums)-1)
}
```

For a sorted linked list, either find the middle with slow/fast pointers each time, or simulate inorder construction using the list pointer and length.

---

## Interview Recall

Read every BST prompt through this sequence:

| Question | Pattern |
| --- | --- |
| Does sorted order answer the problem? | inorder stream |
| Can I stop the stream early? | kth smallest / iterator |
| Do I need to prove the tree is sorted? | inorder validation or bounds |
| Can one comparison discard a side? | search / insert / delete |
| Does a range make a side irrelevant? | range pruning / trimming |
| Do I need nearest smaller/larger values? | predecessor / successor |
| Am I relinking nodes in sorted order? | inorder previous pointer / running sum |
| Does each subtree need to prove it is a BST? | postorder summary |
| Am I building a BST from sorted data? | middle-as-root construction |
| Am I building a BST from preorder or insertion order? | bounds / monotonic stack / ordered neighbors |
| Am I moving whole valid subtrees? | split / merge / delete-style root repair |
| Am I counting possible BST shapes? | root-choice DP / combinatorics |

Common mistakes:

- Checking only immediate children in Validate BST.
- Forgetting duplicates are usually invalid in strict BST problems.
- Doing full DFS when a single search path is enough.
- Failing to preserve subtrees correctly in delete/trim mutations.
- Returning a subtree as a BST summary without checking both child summaries and boundary values.
- Treating every BST-tagged problem as a `TreeNode` problem; some are really ordered-set or rank-query problems.
