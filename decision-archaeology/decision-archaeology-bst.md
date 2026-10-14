# Decision Archaeology: BST

Companion to `markdown/dsa/bst-staff-interview-prep-go.md`. Every failing input below was run in Go against a brute force over all trees of up to 5 or 6 nodes. Each input is the smallest one the search found, unless the text says it is a LeetCode sample.

| # | Problem | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|---|
| 1 | Validate BST | what a node is compared with | its parent only | `[1,null,2,1]` | false | true |
| 2 | Validate BST | bound update | nearest ancestor only | `[1,null,2,1]` | false | true |
| 3 | Validate BST | bound test | `v < low \|\| v > high` | `[1,null,1]` | false | true |
| 4 | Validate BST | sentinel | `MinInt32` / `MaxInt32` bounds | `[2147483647]` | true | false |
| 5 | Validate BST | traversal | preorder must increase | `[2,1]` | true | false |
| 6 | Kth Smallest | traversal | preorder, or right-first | `[2,1]`, k=1 | 1 | 2 |
| 7 | Kth Smallest | counter | test `k == 0` before `k--` | `[1]`, k=1 | 1 | 0 |
| 8 | Delete Node | recursive result | call without assigning it | `[1,null,2]`, key 2 | `[1]` | `[1,null,2]` |
| 9 | Delete Node | two children | return left child | `[2,1,3]`, key 2 | `[3,1]` | `[1]` |
| 10 | Delete Node | successor | the right child | `[2,1,4,null,null,3]`, key 2 | inorder `1 3 4` | inorder `1 4 3` |
| 11 | Trim BST | out-of-range node | return the wrong side | `[1,null,2]`, `[2,2]` | `[2]` | `[]` |
| 12 | Trim BST | in-range node | stop recursing | `[1,null,2]`, `[1,1]` | `[1]` | `[1,null,2]` |
| 13 | Closest Value | candidates | keep only the ceiling | `[1,null,2]`, 1.25 | 1 | 2 |
| 14 | Closest Value | tie | `<` or `<=` on distance | `[2,1]`, 1.5 | 1 | 2 |
| 15 | Two Sum IV | partner lookup | insert before probing | `[1]`, k=2 | false | true |
| 16 | Two Sum IV | pruning | skip nodes `>= k` | `[-3,null,-2]`, k=-5 | true | false |
| 17 | Sorted Array to BST | build order | insert in sorted order | `[1,2,3]` | height 2 | height 3 |
| 18 | Sorted Array to BST | split | one third instead of half | `[1,2,3]` | balanced | unbalanced |
| 19 | Max Sum BST | empty subtree | `min = max = 0` | `[1]` | 1 | 0 |
| 20 | Max Sum BST | answer floor | start at `MinInt` | `[-3]` | 0 | -3 |
| 21 | Max Sum BST | invalid child | skip the sibling | `[5,3,7,4]` | 7 | 4 |

---

## 1. Validate Binary Search Tree

**Problem ([LC 98 Validate Binary Search Tree](https://leetcode.com/problems/validate-binary-search-tree/)):** return whether the tree is a BST. Every value in a left subtree is less than the node, every value in a right subtree is greater.

```text
Input:  root = [2,1,3]
Output: true
```

The rule is about whole subtrees. A check on a child's value alone tests only one of the many pairs the rule covers.

![Validate BST ranges](assets/decision-archaeology-bst/01-validate-ranges.svg)

### Parent-child only (fork 1)

Each node is tested against its two children.

```go
func isValid(n *TreeNode) bool {
	if n == nil {
		return true
	}
	if n.Left != nil && n.Left.Val >= n.Val { return false }
	if n.Right != nil && n.Right.Val <= n.Val { return false }
	return isValid(n.Left) && isValid(n.Right)
}
```

On `[5,1,6,null,null,3,7]` every parent-child pair is ordered, so this returns true. Node 3 sits in the right subtree of 5, so the answer is false. LeetCode's own false sample, `[5,1,4,null,null,3,6]`, has a right child 4 below the root 5, so even this check rejects it. The smallest failing input is `[1,null,2,1]`.

### Nearest ancestor only (fork 2)

Passing the node's value down as one bound is half of the fix. Relative to the accepted bounds code:

```diff
-	return dfs(n.Left, low, v) && dfs(n.Right, v, high)
+	return dfs(n.Left, math.MinInt64, v) && dfs(n.Right, v, math.MaxInt64)
```

The right subtree of 5 should keep `low = 5` all the way down. Resetting `low` at node 6 forgets it, and 3 passes. Bounds must be the intersection of every ancestor's constraint. Going left tightens `high` and keeps `low`. Going right tightens `low` and keeps `high`.

### Inclusive bounds (fork 3)

`v < low || v > high` accepts equal values. `[2,2,2]` returns true; the LeetCode rule is strict on both sides, so the answer is false. Duplicates need a policy from the problem statement, not from habit.

### Sentinel bounds (fork 4)

Seeding with `math.MinInt32` and `math.MaxInt32` fails because node values can be those exact numbers and the test is strict.

| input | `int32` sentinels | `int64` bounds |
|---|---|---|
| `[2147483647]` | false | true |
| `[-2147483648]` | false | true |

The inorder version has the same hole with a seed: `prev := math.MinInt32` rejects `[-2147483648]`. Use `int64` bounds, or track `prev *TreeNode` and skip the comparison while it is nil.

### Preorder (fork 5)

Only inorder produces a sorted stream. Preorder on `[2,1]` gives `2, 1`, which is not increasing, and the tree is valid.

### Free choices

Bounds and inorder-with-`prev` agree on every tree of up to 5 nodes with values 1 to 3. Pick either.

> [!WARNING]
> LeetCode's false sample is rejected by a parent-child check. Test with a deep node that violates a grandparent bound.

---

## 2. Kth Smallest Element In A BST

**Problem ([LC 230 Kth Smallest Element in a BST](https://leetcode.com/problems/kth-smallest-element-in-a-bst/)):** return the `k`th smallest value, 1-indexed.

```text
Input:  root = [3,1,4,null,2], k = 1
Output: 1
```

Inorder is the only order that emits the values sorted, so the `k`th node popped is the answer.

### Preorder or right-first (fork 6)

Preorder on the sample, `k = 1`, returns `3`, the root. Walking right first with the same counter returns the `k`th largest: `4` on the sample.

### Counter order (fork 7)

```diff
 		cur = st[len(st)-1]
 		st = st[:len(st)-1]
-		if k == 0 { return cur.Val }
-		k--
+		k--
+		if k == 0 { return cur.Val }
```

Testing before the decrement returns the `(k+1)`th element. On a single node with `k = 1` the loop ends and the function returns `0`.

### Walk the left spine `k` times

Start at the root and go left `k - 1` times. On the sample with `k = 2` it returns `1`; the second smallest is `2`. It is right only when the `k` smallest values form a left chain.

### Subtree sizes

With a `size` helper, go left if `k <= left`, return the node if `k == left+1`, otherwise recurse right with `k - left - 1`. Writing `k - left` drops the root from the count, and the recursion walks off the tree on `[1,null,2]`, `k = 2` (nil dereference).

### Free choices

Stopping early only saves time. Collecting every value and indexing the sorted slice returns the same answer by definition.

---

## 3. Delete Node In A BST

**Problem ([LC 450 Delete Node in a BST](https://leetcode.com/problems/delete-node-in-a-bst/)):** delete the node whose value is `key`, keep the tree a BST, return the root.

```text
Input:  root = [5,3,6,2,4,null,7], key = 3
Output: [5,4,6,2,null,null,7]
```

A node with at most one child is replaced by that child. A node with two children needs a stand-in that is greater than everything on its left and less than everything on its right. The only values with that property are the largest on the left and the smallest on the right.

![Delete with two children](assets/decision-archaeology-bst/02-delete-two-children.svg)

### Result dropped (fork 8)

```diff
-		root.Left = deleteNode(root.Left, key)
+		deleteNode(root.Left, key)
```

A leaf or one-child node is removed by returning something else, and the parent must store that return value. `[1,null,2]`, key 2 returns `[1,null,2]`. The sample key 3 has two children, so the stand-in is copied into the node in place and the dropped result never matters. The sample passes.

### Return the left child (fork 9)

For two children, `return root.Left` removes the node and loses the right subtree. `[2,1,3]`, key 2 returns `[1]`; the expected tree has both 1 and 3.

### Copy the value, keep the original

Copy the successor's value into the node and forget to delete the successor from the right subtree. `[2,1,3]`, key 2 returns `[3,1,3]`, which has two 3s.

### Wrong stand-in (fork 10)

Two variants.

| variant | `[2,1,4,null,null,3]`, key 2 | inorder |
|---|---|---|
| copy `root.Right.Val` | `[4,1,3]` | `1 4 3` |
| hang `root.Left` on `root.Right.Left` | `[4,1]` | `1 4` |
| copy leftmost of the left subtree (on `[3,2,4,1]`, key 3) | `[1,2,4]` | `2 1 4` |
| correct | `[3,1,4]` | `1 3 4` |

The right child is the smallest value on the right only when it has no left child. Hanging the left subtree on `root.Right.Left` overwrites whatever was there, which is node 3. The correct relink walks to the leftmost node of the right subtree first.

> [!WARNING]
> The LeetCode sample deletes node 3 and passes the dropped-result variant, the right-child variant and the hang-left variant. All three print the expected tree for keys 3 and 5. Test a leaf, a one-child node and a two-child node whose right child has a left child.

### Free choices

Hanging the left subtree under the leftmost node of the right subtree is correct. It returned the right answer on every BST of up to 6 nodes with values 1 to 7 and every key from 0 to 8. Copying the successor's value is also correct. The two differ in node identity: with the copy, the successor node is removed from the tree and its value moves into the deleted node's place. A caller holding a pointer to the successor now holds a detached node. With the relink, that pointer is still in the tree. This matters when other structures hold node pointers, such as an iterator.

---

## 4. Trim A BST

**Problem ([LC 669 Trim a Binary Search Tree](https://leetcode.com/problems/trim-a-binary-search-tree/)):** remove nodes outside `[low, high]`; the relative structure of the remaining nodes stays the same.

```text
Input:  root = [1,0,2], low = 1, high = 2
Output: [1,null,2]
```

```text
Input:  root = [3,0,4,null,2,null,null,1], low = 1, high = 3
Output: [3,2,null,1]
```

The first sample passes the wrong-side and the rebuild variants. The second separates all of them.

A node below `low` is gone, and so is its whole left subtree. Its right subtree may still hold in-range values, so the function returns the trimmed right subtree.

### Wrong side (fork 11)

Returning the trimmed left subtree for `val < low` returns the values that are also too small. The second sample returns `[3]`; `[1,null,2]` with `[2,2]` returns `[]`.

### Stop at the first in-range node (fork 12)

After the root is in range, its children still need trimming. Returning `root` immediately leaves the second sample unchanged. Dropping the assignment (`trim(root.Left)` without `root.Left =`) has the same result.

### Exclusive bounds

`<= low` and `>= high` drop the endpoints. `[1]` with `[1,1]` returns `[]`.

### Filter and rebuild

Take the inorder values in range and build a balanced tree. The values are right and the structure is not. `[2,1]` with `[1,2]` returns `[1,null,2]`; the required answer is `[2,1]`. On the second sample it returns `[2,1,3]`.

---

## 5. Closest BST Value

**Problem ([LC 270 Closest Binary Search Tree Value](https://leetcode.com/problems/closest-binary-search-tree-value/)):** return the value closest to `target`. If two values tie, return the smaller.

```text
Input:  root = [4,2,5,1,3], target = 3.714286
Output: 4
```

The closest value is the floor or the ceiling of `target`. One root-to-leaf search path visits both, so keep the best node seen on the way down.

### Last node on the path

It returns `3` on the sample. The path is `4, 2, 3`; `4` was closer and was visited earlier.

### Ceiling only (fork 13)

Track the smallest value `>= target`. The sample passes, because 4 is closest. `[1,null,2]` with target 1.25 returns `2`; the floor `1` is closer.

### Tie (fork 14)

Two values are equally far from `1.5` in `[2,1]` and in `[1,null,2]`.

| tree | target 1.5, `<` | target 1.5, `<=` | required |
|---|---|---|---|
| `[2,1]` | 2 | 1 | 1 |
| `[1,null,2]` | 1 | 2 | 1 |

The root is visited first, so with `<` the first node visited wins a tie and with `<=` the last one does. Each operator is right on one shape and wrong on the other. A tie needs an explicit rule:

```go
if d < bd || (d == bd && v < best) {
	best = v
}
```

### Truncating the target

`int(target)` before the search moves the target: `[1,null,2]` with `1.75` returns `1`; the answer is `2`.

---

## 6. Two Sum IV, Input Is A BST

**Problem ([LC 653 Two Sum IV - Input is a BST](https://leetcode.com/problems/two-sum-iv-input-is-a-bst/)):** return whether two different nodes sum to `k`.

```text
Input:  root = [5,3,6,2,4,null,7], k = 9
Output: true
```

### Insert before probing (fork 15)

```diff
-		if seen[k-n.Val] { return true }
-		seen[n.Val] = true
+		seen[n.Val] = true
+		if seen[k-n.Val] { return true }
```

`[1]` with `k = 2` returns true: the node finds itself. Two pointers over the inorder slice with `i <= j` has the same hole. With `i < j` it matches brute force on every tree of up to 5 nodes with values from -3 to 3.

### Prune values `>= k` (fork 16)

With positive values a node `>= k` cannot be in a pair. The constraints allow negatives, and the node can pair with a negative partner. `[-3,null,-2]` with `k = -5` returns false; `-3 + -2 = -5`.

### Free choices

The hash set with the probe before the insert, and the sorted-slice two pointers with `i < j`, both match brute force. On the sample, `k = 28` returns false.

---

## 7. Convert Sorted Array To BST

**Problem ([LC 108 Convert Sorted Array to Binary Search Tree](https://leetcode.com/problems/convert-sorted-array-to-binary-search-tree/)):** build a height-balanced BST from a sorted array. Any valid tree is accepted.

```text
Input:  nums = [-10,-3,0,5,9]
Output: [0,-3,9,-10,null,5]
```

Both `[0,-10,5,null,-3,null,9]` and `[0,-3,9,-10,null,5]` are accepted. A lower middle gives the first; an upper middle gives the second.

### Insert in sorted order (fork 17)

The tree is a valid BST and a chain.

### One-third split (fork 18)

`mid = lo + (hi-lo)/3` is balanced for some lengths and not for others.

| n | lower middle | upper middle | insert order | one-third split |
|---|---|---|---|---|
| 3 | height 2, balanced | height 2, balanced | height 3, no | height 3, no |
| 4 | height 3, balanced | height 3, balanced | height 4, no | height 3, balanced |
| 5 | height 3, balanced | height 3, balanced | height 5, no | height 4, no |
| 7 | height 3, balanced | height 3, balanced | height 7, no | height 4, balanced |

A split that is balanced at `n = 4` and `n = 7` passes a quick test. Height balanced needs the subtree heights to differ by at most one at every node, which equal halves (plus or minus one element) guarantee.

### Range convention

Mixing `[lo, hi]` and `[lo, hi)` never reaches the base case. With the left half written `build(lo, mid)` under a closed range, the one-element array `[1]` recurses forever. A half-open call with a closed base case (`lo > hi`) has the same problem on `[1,2,3]`. The harness stopped both at a depth of 100.

### Free choices

Lower and upper middle both gave a balanced BST with the right values for every length from 0 to 200.

---

## 8. Maximum Sum BST In Binary Tree

**Problem ([LC 1373 Maximum Sum BST in Binary Tree](https://leetcode.com/problems/maximum-sum-bst-in-binary-tree/)):** return the maximum sum of any subtree that is a BST. The empty BST is allowed.

```text
Input:  root = [1,4,3,2,4,2,5,null,null,null,null,null,null,4,6]
Output: 20
```

Each node needs, from its children: valid or not, the minimum, the maximum, and the sum. A node is valid when both children are valid, `left.max < val`, and `val < right.min`.

### Empty subtree as zeros (fork 19)

Returning `min = max = 0` for nil makes the test `val < right.min` read `val < 0`. `[1]` returns `0`; the answer is `1`. An empty subtree needs `min = +inf` and `max = -inf`, so both comparisons pass for every value.

### Merged range without the node

Returning `min: left.min, max: right.max` copies the infinities of an empty side into a leaf. On `[4,5]` the leaf 5 reports `max = -inf`, so `-inf < 4` passes and the tree is accepted: `9`, where the answer is `5`. Use `min(left.min, val)` and `max(right.max, val)`.

### Answer floor (fork 20)

The answer for `[-4,-2,-5]` is `0`, the empty BST. Starting `ans` at `math.MinInt` returns `-3` on `[-3]`. The sample stays correct, so the bug is easy to miss.

### Invalid child ignored

Comparing only `left.max < val` and `val < right.min`, without the children's `ok`, accepts a parent over an invalid subtree. `[5,3,7,4]`: node 3 has a left child 4, so 3 is invalid. Its max is 4, which is less than 5. The parent is accepted and the result is `12`. The correct answer is `7`.

### Skip the sibling (fork 21)

Returning as soon as the left child is invalid never visits the right subtree. On `[5,3,7,4]` the function scores leaf 4, finds 3 invalid, and returns from 5. It returns `4`; the valid subtree `7` is never reached. Both children are visited before the node is judged.

### Non-strict comparison

`left.max <= val` accepts equal values. `[1,null,1]` returns `2` and the answer is `1`.

> [!NOTE]
> The LeetCode sample returns 20 under the answer-floor, non-strict and ignored-`ok` variants. Test negative-only trees, duplicate values, and an invalid child under a valid-looking parent.

---

## 9. Checklist

```text
1. Is the check against the neighbour or against the whole region the rule covers?
2. Does each bound keep every ancestor's constraint, or only the nearest?
3. Is the comparison strict or not, as this problem defines it?
4. Do sentinels fit the full value range, or only the common one?
5. Which traversal produces the order the answer depends on?
6. Is the counter tested after the decrement?
7. Does every recursive call that returns a new root have its result stored?
8. Are all children visited before the node is judged?
9. Is the stand-in the extreme of its subtree, or merely its nearest node?
10. What breaks on a tie, and does the visit order change which side wins?
11. Does the node pair with itself?
12. Does the empty case return the identity of the operation, not a plausible zero?
13. Does the sample exercise the case the variant breaks?
```

Pattern tags from `markdown/dsa/pitfall-patterns.md`:

| Beat | Tags |
|---|---|
| 1 Validate | P62, P5, P6 |
| 2 Kth Smallest | none, local to this problem |
| 3 Delete | P63, P1, P60 |
| 4 Trim | P63, P5 |
| 5 Closest | P10, P7 |
| 6 Two Sum IV | P52, P6 |
| 7 Sorted Array to BST | P51, P34 |
| 8 Max Sum BST | P46, P62, P5 |
