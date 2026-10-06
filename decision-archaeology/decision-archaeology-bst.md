# Decision Archaeology: BST

Companion to `markdown/dsa/bst-staff-interview-prep-go.md`. Shared catalog: `markdown/dsa/pitfall-patterns.md`.

Every counterexample below was run in Go against a brute-force checker (all-pairs ancestor check for validity, sorted-array scans for range, closest, and Two Sum, all-subtrees validation for Maximum Sum BST). Each "smallest input" is the smallest tree a random search over trees of up to 7 nodes found. Values are small on purpose.

## 0. Forks At A Glance

| # | Problem | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|---|
| 1 | Validate | what a node is compared with | parent and children only | `[5,null,7,4]` | false | true |
| 2 | Validate | bounds passed down | child keeps only the parent's bound | `[5,4,6,null,null,3,7]` | false | true |
| 3 | Validate | equal values | `<` and `>` as the reject test | `[2,null,2]` | false | true |
| 4 | Validate | initial bound | `math.MinInt32` as the lower bound | `[-2147483648]` | true | false |
| 5 | Validate | inorder check position | compare before visiting left | `[4,3]` | true | false |
| 6 | Kth Smallest | traversal order | preorder | `[3,1,4,null,2]`, `k=1` | 1 | 3 |
| 7 | Insert | child link | recursive call result discarded | `[4,2,7,1,3]`, insert 5 | `[4,2,7,1,3,5]` | unchanged |
| 8 | Delete | search branch return | `return root.Left` | `[8,3,null,1]`, key 1 | `[8,3]` | `[]` |
| 9 | Delete | search branch result | result not assigned | `[2,null,6]`, key 6 | `[2]` | `[2,null,6]` |
| 10 | Delete | two children | return only the left child | `[2,1,3]`, key 2 | `[3,1]` | `[1]` |
| 11 | Delete | copy successor | successor never removed | `[2,1,3]`, key 2 | `[3,1]` | `[3,1,3]` |
| 12 | Delete | successor | `root.Right` instead of its leftmost node | `[3,2,6,null,null,5]`, key 3 | `[5,2,6]` | `[6,2,5]` |
| 13 | Delete | reattach left subtree | at the rightmost node of the right subtree | `[5,3,8,null,4,6,9]`, key 5 | valid | invalid |
| 14 | Range Sum | prune direction | too small goes left | `[1,null,6]`, `[3,7]` | 6 | 0 |
| 15 | Range Sum | boundary | `<=` low, `>=` high | `[3]`, `[1,3]` | 3 | 0 |
| 16 | Trim | out-of-range node | return `nil` | `[8,1]`, `[1,4]` | `[1]` | `[]` |
| 17 | Trim | replacement subtree | returned without trimming | `[1,null,3,2]`, `[3,3]` | `[3]` | `[3,2]` |
| 18 | Trim | in-range node | children not trimmed | `[2,null,8]`, `[1,2]` | `[2]` | `[2,null,8]` |
| 19 | Closest | tie | strict `<` only | `[7,3]`, target 5 | 3 | 7 |
| 20 | Closest | candidate | last node on the path | `[10,2,null,null,9]`, 9.6 | 10 | 9 |
| 21 | Closest | target type | `int(target)` | `[4,2,5,1,3]`, 3.714286 | 4 | 3 |
| 22 | Two Sum IV | self pair | add to `seen` before the lookup | `[2]`, `k=4` | false | true |
| 23 | Two Sum IV | pruning | assume values are non-negative | `[1,-2]`, `k=-1` | true | false |
| 24 | Max Sum BST | nil summary | `min=0, max=0` or swapped | `[1]` | 1 | 0 |
| 25 | Max Sum BST | answer start | `math.MinInt` | `[-2]` | 0 | -2 |
| 26 | Max Sum BST | grown `min` | `left.min` only | `[3,null,-2]` | 0 | 1 |
| 27 | Max Sum BST | validity test | parent-child check at each node | `[5,2,null,null,6]` | 8 | 13 |
| 28 | Sorted to BST | base case | `lo >= hi` with inclusive `hi` | `[1]` | `[1]` | empty |
| 29 | Sorted to BST | build order | insert in sorted order | `[1,2,3]` | height 2 | height 3 |

Forks that looked wrong and passed every test: both validation methods (bounds and inorder), Kth Smallest without the early exit, successor or predecessor in Delete, left or right as the returned subtree in Delete, lower or upper middle in Sorted to BST. They are collected in section 10.

---

## 1. Validate BST

**Problem ([LC 98 Validate Binary Search Tree](https://leetcode.com/problems/validate-binary-search-tree/)):** return whether a binary tree is a valid BST. Left subtree values are strictly smaller and right subtree values strictly larger, at every node.

```text
Input:  root = [5,1,4,null,null,3,6]
Output: false
```

The accepted solution passes `(low, high)` to each child. A node is valid when `low < v < high`. The left child receives `(low, v)` and the right child `(v, high)`.

### Fork 1: compare a node with its children only

The rule reads "left child smaller, right child larger", so check that at each node.

```go
if n.Left != nil && n.Left.Val >= n.Val { return false }
if n.Right != nil && n.Right.Val <= n.Val { return false }
return valid(n.Left) && valid(n.Right)
```

`[5,null,7,4]`: node 5 has right child 7 (larger, fine). Node 7 has left child 4 (smaller, fine). The check returns `true`. Node 4 sits in the right subtree of 5 and is smaller than 5, so the tree is invalid.

The rule applies to every value in a subtree, not only to its root. A parent-child check covers one edge, and the constraint on 4 comes from a grandparent. This is the `P17` shape: a necessary condition used as a sufficient one.

### Fork 2: pass a bound down, but only the nearest one

A fix that keeps the DFS: the left child gets `(−∞, v)`, the right child gets `(v, +∞)`.

`[5,4,6,null,null,3,7]` (LC's second example): node 6 receives `(5, +∞)`. Its left child 3 receives `(−∞, 6)`. The bound 5 is dropped, so `3 < 6` passes and the function returns `true`. The correct call is `dfs(n.Left, low, v)`: the lower bound inherited from above stays, and only the upper bound tightens.

Fork 1 and fork 2 both fail on a 3-node and a 7-node tree respectively and pass LC's first example, `[2,1,3]`. A test set made of balanced, locally valid trees will not catch either.

### Fork 3: equal values

`low <= v` and `v <= high` as the valid test (reject only when `v < low` or `v > high`) accepts `[2,null,2]` and `[2,2,2]`. LC 98 defines strict ordering. If a problem says duplicates are allowed, decide the side first: `left <= node < right` or `left < node <= right`. Then exactly one of the two bounds is inclusive.

The inorder version has the same fork: `node.Val < prev.Val` (reject only when strictly less) accepts `[2,null,2]`. The reject test must be `<=`.

### Fork 4: sentinel bounds

Node values are `int32`. Start with `math.MinInt32` and `math.MaxInt32` as bounds and the tests `v <= low` and `v >= high` reject a node whose value is exactly `-2147483648` or `2147483647`. On `[-2147483648]` the function returns `false`. The root has no ancestor, so no bound should apply to it.

Two ways out: `int64` bounds (the note's choice), or `*int` bounds where `nil` means no bound. In the inorder version, `prev := math.MinInt32` fails the same way. `var prev *TreeNode` does not.

### Fork 5: where the inorder check sits

Inorder is `left, node, right`. Comparing `node` with `prev` before visiting `left` makes it a preorder walk. `[4,3]` is valid, but preorder emits 4 then 3 and rejects it.

### Free choices

Bounds and inorder agree on every tree tested (200,000 random trees of 1 to 6 nodes, values 1 to 4). Use bounds when the interviewer asks which ancestor makes a node invalid. Use inorder when the follow-up is "find the two swapped nodes" (LC 99).

---

## 2. Kth Smallest In A BST

**Problem ([LC 230 Kth Smallest Element in a BST](https://leetcode.com/problems/kth-smallest-element-in-a-bst/)):** return the `k`th smallest value, 1-indexed.

```text
Input:  root = [3,1,4,null,2], k = 1
Output: 1
```

### Fork 6: preorder

Count nodes in the order they are visited and stop at `k`. In preorder the first visited node is the root, `3`, so `k=1` returns 3. Sorted order only comes from inorder. On `[3,1,4,null,2]`, preorder visits `3, 1, 2, 4`, and `k=2` returns 1 where the answer is 2.

### Free choice: no early exit

Counting through the whole tree and keeping the value seen when the count equals `k` returns the right answer every time. It costs `O(n)` instead of `O(h + k)`. The early exit only matters when `k` is small and the tree is deep on the left.

### Follow-up: many inserts and deletes between queries

An inorder walk per query costs `O(h + k)`. If queries are frequent, store a subtree size in each node. At a node with `left.size = s`: `k <= s` goes left, `k == s+1` is the node, otherwise go right with `k - s - 1`. Every insert and delete then updates the sizes on the path it walks.

---

## 3. Insert Into A BST

**Problem ([LC 701 Insert into a Binary Search Tree](https://leetcode.com/problems/insert-into-a-binary-search-tree/)):** insert a value and return the root. Values are distinct.

```text
Input:  root = [4,2,7,1,3], val = 5
Output: [4,2,7,1,3,5]
```

### Fork 7: discard the recursive result

```go
if v < root.Val { insert(root.Left, v) } else { insert(root.Right, v) }
return root
```

When `root.Left` is nil, the call creates a node and returns it. The caller throws it away, so nothing links to it. `[4,2,7,1,3]` with 5 comes back unchanged. Only inserting into an empty tree works. The fix is `root.Left = insert(root.Left, v)`.

The iterative form has the same bug with a different cause. Walking `cur` to `nil` and then writing `cur = &TreeNode{...}` only changes a local variable. The loop has to stop one step earlier and write `parent.Left` or `parent.Right`.

---

## 4. Delete A Node

**Problem ([LC 450 Delete Node in a BST](https://leetcode.com/problems/delete-node-in-a-bst/)):** delete the node with value `key`, keep BST order, return the root.

```text
Input:  root = [5,3,6,2,4,null,7], key = 3
Output: [5,4,6,2,null,null,7]
```

Every call returns the root of its subtree after deletion. The search branches return `root`. The found node returns its replacement: `nil` for a leaf, the one child for a single child, and for two children the successor's value is copied in and the successor is deleted from the right subtree.

### Fork 8: return the child in the search branch

```go
if key < root.Val {
	root.Left = deleteNode(root.Left, key)
	return root.Left       // wrong
}
```

The call assigned the repaired left subtree and then returned it in place of the current node, which cuts the current node out. `[8,3,null,1]`, key 1: node 3 sets `3.Left = nil` and returns it, so 8 sets `8.Left = nil` and returns nil. The result is `[]`, and the correct result is `[8,3]`. `[3]` with an absent key 1 also returns `[]`.

### Fork 9: skip the assignment

`deleteNode(root.Right, key)` without `root.Right =` leaves every link unchanged. `[2,null,6]`, key 6: the call at node 6 returns nil, nobody stores it, and the tree is unchanged. Root deletions still work, which hides the bug: when the key is at the root, the returned replacement is the whole answer.

### Fork 10: two children, return one child

For two children, return `root.Left` and move on. The right subtree is dropped. `[2,1,3]`, key 2 returns `[1]`, correct is `[3,1]`.

### Fork 11: copy the successor and forget to delete it

```go
succ := leftmost(root.Right)
root.Val = succ.Val
return root
```

The value now exists twice. `[2,1,3]`, key 2 gives `[3,1,3]`. Deleting by the original `key` instead of `succ.Val` in the recursive call fails the same way, because `key` is no longer in the right subtree. The call has to be `deleteNode(root.Right, succ.Val)`.

### Fork 12: the successor is `root.Right`

The successor is the smallest value larger than the deleted one: the leftmost node of the right subtree. Copying `root.Right.Val` is right only when `root.Right` has no left child. `[3,2,6,null,null,5]`, key 3: `root.Right` is 6, but the successor is 5. Copying 6 leaves 5 as the right child of 6, and the result `[6,2,5]` is not a BST. Correct is `[5,2,6]`.

### Fork 13: reattach the left subtree at the wrong end

The variant that returns the old right subtree has to hang the old left subtree somewhere. Everything in it is smaller than everything in the right subtree, so it goes below the leftmost node of the right subtree, as that node's left child. Using the rightmost node puts small values at the large end.

`[5,3,8,null,4,6,9]`, key 5: hanging `3` under the rightmost node `9` gives `[8,6,9,null,null,3,null,null,4]`. Node 3 is inside the right subtree of 8, so the tree is invalid. Hanging it under the leftmost node `6` gives `[8,6,9,3,null,null,null,null,4]`, which is valid.

### Free choices

Successor or predecessor (copy the largest value of the left subtree and delete it there) both pass 20,000 random trees. Returning the old right subtree with the left attached to its leftmost node passes the same trees. These are three equivalent repairs. Pick the one with the least code to type.

---

## 5. Range Sum And Trim

**Problem ([LC 938 Range Sum of BST](https://leetcode.com/problems/range-sum-of-bst/)):** sum all values in `[low, high]`.

```text
Input:  root = [10,5,15,3,7,null,18], low = 7, high = 15
Output: 32
```

**Problem ([LC 669 Trim a Binary Search Tree](https://leetcode.com/problems/trim-a-binary-search-tree/)):** remove nodes outside `[low, high]`, keep relative structure, return the new root.

```text
Input:  root = [1,0,2], low = 1, high = 2
Output: [1,null,2]
```

### Fork 14: prune the wrong side

A node smaller than `low` means the node and its left subtree are all too small, so the search continues right. Sending it left gives `25` on the sample instead of `32`. On `[1,null,6]` with `[3,7]` the walk goes left from 1, finds nothing, and returns 0. The answer is 6.

### Fork 15: strict versus non-strict at the boundary

`[low, high]` is inclusive. `root.Val <= low` as the "too small" test discards a node equal to `low`. The sample returns `10` instead of `32`. `[3]` with `[1,3]` returns 0, because `3 >= high` sends the root to its left subtree. The pruning tests are strict: `< low` and `> high`.

### Fork 16: out-of-range node returns nil

For Trim, an out-of-range node can be replaced by `nil`, since it does not belong. `[8,1]` with `[1,4]`: root 8 is above the range, returns nil, and the in-range node 1 on its left goes with it. The result is `[]`, correct is `[1]`. An out-of-range node has one side that may still contain valid nodes. Too small keeps the right side, too large keeps the left side.

### Fork 17: return the replacement without trimming it

```go
if root.Val < low { return root.Right }
```

The right subtree can contain out-of-range nodes of its own. `[1,null,3,2]` with `[3,3]`: root 1 is too small and returns `3`, which still has `2` as its left child. The result is `[3,2]` and the correct result is `[3]`. The replacement must be `trim(root.Right, low, high)`.

### Fork 18: stop at the first in-range node

After the first in-range node, children that fell outside the range still hang off it. `[2,null,8]` with `[1,2]` returns `[2,null,8]`. Both children need the recursive call too.

---

## 6. Closest Value

**Problem ([LC 270 Closest Binary Search Tree Value](https://leetcode.com/problems/closest-binary-search-tree-value/)):** return the value closest to `target`. On a tie, return the smaller value.

```text
Input:  root = [4,2,5,1,3], target = 3.714286
Output: 4
```

The accepted code walks the search path for the target, comparing each node with the best value seen.

### Fork 19: strict improvement

```go
if abs(root.Val - target) < abs(best - target) { best = root.Val }
```

The root is seen first. `[7,3]`, target 5: 7 and 3 are both distance 2. Strict `<` keeps 7. The problem wants 3. The update needs `d < bestD || (d == bestD && root.Val < best)`. The source note's earlier code had the strict form only, and this run found it. A random search found 6,624 failing trees out of 100,000. With the tie rule added, the code matched the brute force on all of them.

### Fork 20: answer is the last node on the path

The path ends at a nil, so the last node is a neighbour of the target. It is only one of the two neighbours, the predecessor and the successor of `target`, and the other lies higher on the path. `[10,2,null,null,9]`, target 9.6: the path is `10, 2, 9`. The last node, 9, is 0.6 away. Node 10 is 0.4 away. The best value has to be updated at every node on the path.

### Fork 21: truncate the target

Writing `target int` or `int(target)` makes `3.714286` into `3`. `[4,2,5,1,3]` then returns 3, correct is 4. The target is a float, and so are the distances.

### Why one path is enough

Moving left when `target < root.Val` discards the right subtree, whose values are all greater than `root.Val`, hence farther from a target below `root.Val`. The same holds in the other direction. The best value is always on the path. The code was compared to a scan of the inorder array on 100,000 trees once the tie rule was added: no failures.

---

## 7. Two Sum IV

**Problem ([LC 653 Two Sum IV - Input is a BST](https://leetcode.com/problems/two-sum-iv-input-is-a-bst/)):** return whether two different nodes sum to `k`.

```text
Input:  root = [5,3,6,2,4,null,7], k = 9
Output: true
```

### Fork 22: a node pairs with itself

Inserting `n.Val` into `seen` before looking up `k - n.Val` matches the node against itself when `k = 2 * n.Val`. `[2]` with `k=4` returns `true`. The lookup goes first, then the insert.

The same bug appears twice more. An inorder two-pointer loop with `l <= r` pairs an element with itself when `l == r`. The loop condition is `l < r`. A BST lookup for `k - n.Val` from the root finds the same node when `k = 2 * n.Val`, so the found node has to differ from `n`. In the random search each of the three versions failed on the same 5,824 of 50,000 trees.

### Fork 23: prune subtrees larger than `k`

This works for non-negative values: a node larger than `k` cannot be part of a pair. LC 653 allows negative values. `[1,-2]` with `k=-1`: node 1 is larger than `k`, so it is skipped and never added to `seen`. Node -2 then looks for 1 and does not find it. The answer is `true` and the code returns `false`. There is no value-based pruning without a sign guarantee.

---

## 8. Maximum Sum BST

**Problem ([LC 1373 Maximum Sum BST in Binary Tree](https://leetcode.com/problems/maximum-sum-bst-in-binary-tree/)):** return the largest sum over all subtrees that are BSTs. An empty subtree counts as a BST with sum 0.

```text
Input:  root = [1,4,3,2,4,2,5,null,null,null,null,null,null,4,6]
Output: 20
```

Each call returns `{ok, min, max, sum}` for its subtree. A node is a BST when both children are, `left.max < v` and `v < right.min`.

### Fork 24: nil returns `{min: 0, max: 0}` or the swapped infinities

A nil child is "empty", so `0` looks neutral. A leaf with value `v > 0` then fails `v < right.min`, as `v < 0` is false. Every leaf is rejected. `[1]` returns 0, the answer is 1. Swapping the infinities (`min = MinInt`, `max = MaxInt`) fails the same way: `left.max < v` is `MaxInt < v`. Derivation: an empty left child must pass `left.max < v` for every `v`, so `left.max = −∞`. An empty right child must pass `v < right.min`, so `right.min = +∞`. This is the `P46` shape.

### Fork 25: start the answer at `math.MinInt`

Starting at the smallest integer feels like "no answer yet". The statement allows the empty BST, so the best sum is never below 0. `[-2]` returns `-2`. The correct value is 0. LC's third example, `[-4,-2,-5]`, shows the same.

### Fork 26: the grown `min` is `left.min`

For a valid node, the subtree minimum is `left.min`, which is true when the left child is not empty. With an empty left child, `left.min = +∞`, so a node with no left child reports `min = +∞`. The parent then passes `v < right.min` for any `v`. `[3,null,-2]`: the leaf -2 reports `min = +∞`, the root accepts it as a valid right child, and the function returns 1. The right answer is 0. The fix is `min(left.min, v)`, and the mirror for `max`. This is the `P55` shape: an absent branch's default must be the value that lets the formula ignore it.

### Fork 27: validate each node with a parent-child check

Running the local check from Validate fork 1 at every node, then summing, accepts `[5,2,null,null,6]`. Node 2 is the left child of 5 and node 6 is the right child of 2, so the local check sees `2 < 5` and `6 > 2` and accepts the whole tree with sum `13`. Node 6 lies in the left subtree of 5 and must be smaller than 5. The true best is `8`, the subtree rooted at 2.

Calling a correct `isValidBST` at every node gives the right answer, but each call walks its whole subtree. On a chain of `n` nodes that is `n + (n-1) + ... = O(n²)`. The summary version reads each node once.

### Why postorder

The decision at a node needs the min, max, and sum of both subtrees. The parent cannot see those facts before visiting the children, so the order is children first. Validate BST went the other way, top-down, because the facts it needs, the ancestors' values, exist before the visit.

---

## 9. Sorted Array To BST

**Problem ([LC 108 Convert Sorted Array to Binary Search Tree](https://leetcode.com/problems/convert-sorted-array-to-binary-search-tree/)):** build a height-balanced BST from a sorted array.

```text
Input:  nums = [-10,-3,0,5,9]
Output: [0,-3,9,-10,null,5]   (any height-balanced answer is accepted)
```

### Fork 28: inclusive range, exclusive base case

With `build(lo, hi)` and `hi = len(nums)-1`, the base case is `lo > hi`. Writing `lo >= hi` stops one element early. `[1]` builds an empty tree. For `n = 7` the tree has 3 of 7 nodes. Pick one convention. Inclusive: base `lo > hi`, children `(lo, mid-1)` and `(mid+1, hi)`. Half-open: base `lo >= hi`, children `(lo, mid)` and `(mid+1, hi)`.

### Fork 29: insert in sorted order

The inputs form a valid BST if inserted one at a time. Each value is larger than every earlier one, so each goes to the right of the previous. `[1,2,3]` has height 3 and `n = 7` has height 7. The balance requirement is what forces the middle element to be the root.

### Free choices

The lower middle (`lo + (hi-lo)/2`) and the upper middle (`lo + (hi-lo+1)/2`) both give a height-balanced tree for `n = 1..7`. They differ at even `n`: for `[1,3]`, lower gives `[1,null,3]` and upper gives `[3,1]`. LC accepts either.

---

## 10. Choices That Do Not Matter

| Choice | Why it is free |
|---|---|
| Bounds or inorder for Validate | same verdict on all random trees |
| No early exit in Kth Smallest | same value, higher cost only |
| Successor or predecessor in Delete | both keep the order, both pass 20,000 random trees |
| Return old right or old left subtree in Delete | symmetric repairs |
| Lower or upper middle in Sorted to BST | both height-balanced |
| Seen set, sorted array with two pointers, or two iterators in Two Sum IV | same answers, different space |

---

## 11. Reusable Patterns

| Pattern | Entry | Seen here |
|---|---|---|
| Checking a local condition when the rule is global | `P17` | forks 1, 2, 27 |
| Strictness copied from the wrong problem | `P5` | forks 3, 15, 19 |
| Domain assumption (values non-negative, int range) | `P6` | forks 4, 23, 25 |
| Tie-break not checked | `P7` | fork 19 |
| Sentinel does not satisfy the formula's identity | `P46` | fork 24 |
| Absent branch default | `P55` | forks 24, 26 |
| Self match before the lookup | `P52` | fork 22 |
| Link or return value dropped | `P60` | forks 7, 8, 9, 17 |

Checks that catch most of these before running anything:

1. Write down the rule as it applies to every node in a subtree, then ask which of your tests covers a grandchild.
2. Test a single node, an empty tree, and a tree whose answer is the root.
3. For each recursive call that mutates, find the line that stores its return value.
4. For each sentinel, substitute it into the comparison it feeds.
