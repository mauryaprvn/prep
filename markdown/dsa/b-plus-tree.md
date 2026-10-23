# B+ Trees

Audience: senior and staff interviews  
Language: Go 1.22+

Sections 1 and 2 build the tree from sorted pages and state its invariants. Sections 3 to 5 read: routing, `Get`, `Range`. Sections 6 to 9 insert and split. Sections 10 and 11 delete and rebalance. Section 12 has the complete code in one block, section 13 tests it, and section 14 gives the costs. Sections 15 to 17 map the tree onto database pages and indexes. Section 18 holds interview questions with answers, and section 19 is the recall sheet.

---

## 1. From sorted pages to a tree

**Problem (design, no LeetCode version):** build an ordered map from `int` keys to `string` values with `Put`, `Get`, `Delete`, and `Range(lo, hi)`. Reading one node is the expensive step: a disk page read in a database, a cache miss in memory.

```text
Put(k, "v"+k) for k = 20, 10, 15, 40, 50, 45, 5, 25, 35, 30
Get(30)        → "v30", true
Get(33)        → "", false
Range(12, 42)  → [15 20 25 30 35 40]
```

The usual map structures each fail one requirement:

| Structure | What fails |
| --- | --- |
| hash map | keys have no order, so `Range` reads every entry |
| sorted array | `Put` and `Delete` shift up to `n` keys |
| balanced BST | one key per node, so a lookup reads about 30 nodes when `n = 10⁹` |

![Sorted pages linked left to right, then a node of page boundaries above them](assets/b-plus-tree/01-pages-to-tree.svg)

Start from the sorted array and cut it into pages of at most 4 keys. A database page is 8 or 16 KB and holds hundreds of keys; 4 keeps the figures small. Link every page to the next one, so an in-order scan walks the pages from left to right. An insert now shifts keys inside one page instead of the whole array. A lookup still reads pages from the left: finding 45 reads 3 pages, and in general up to `n/4`.

Then add one node that stores the first key of every page after the first: `[20 | 40]`. A key below 20 is in the first page, a key from 20 up to 39 is in the second, and a key of 40 or more is in the third. A binary search over this node picks the page, so a lookup reads 2 pages. When there are too many pages for one boundary node, split the boundary nodes the same way and put a node of their first keys above them. Each level divides the candidate pages by the fanout `F`, the number of children per node, so the height is about `log_F n`.

That structure is a B+ tree. The pages that hold keys and values are leaves. The boundary nodes are internal nodes, and their keys are separators.

---

## 2. Node layout and invariants

One `node` type serves both kinds. A node with no children is a leaf.

```go
const (
	maxKeys = 4           // a node splits when it reaches 5 keys
	minKeys = maxKeys / 2 // a non-root node with fewer keys must borrow or merge
)

type node struct {
	keys     []int
	vals     []string // leaf only: vals[i] belongs to keys[i]
	children []*node  // internal only: len(children) == len(keys)+1
	next     *node    // leaf only: the leaf to the right
}

func (n *node) isLeaf() bool { return n.children == nil }

type BPlusTree struct {
	root *node
}

func New() *BPlusTree { return &BPlusTree{root: &node{}} }
```

`New` starts with an empty leaf as the root, so no method needs a nil check. Every operation keeps these invariants:

1. The keys in each node are sorted and unique.
2. An internal node with `k` keys has `k + 1` children. Separator `keys[i]` divides `children[i]` from `children[i+1]`: every key under `children[i]` is less than `keys[i]`, and every key under `children[i+1]` is at least `keys[i]`.
3. Only leaves hold values. The `next` pointers link the leaves in key order.
4. All leaves are at the same depth.
5. Every node except the root holds between `minKeys` and `maxKeys` keys.

> [!IMPORTANT]
> A key equal to a separator lives in the right child. Routing, splitting, and borrowing all depend on this choice.

Invariant 5 bounds the height. Every internal node except the root has at least `F/2` children, so the height is at most about `log_{F/2} n`. For `F = 1000` and `n = 10⁹` that is 4 levels instead of 3.

A B-tree, without the plus, also stores values in internal nodes, and each key appears in exactly one node. A B+ tree keeps values only in leaves. Its internal nodes hold only keys and child pointers, so more of them fit in a page. A lookup always ends at a leaf, and an ordered scan reads the leaf chain without going back up the tree.

---

## 3. Choosing a child

`child(key)` returns the index of the child whose range holds `key`. `slices.BinarySearch` returns the first index whose key is at least `key`, and whether that key equals `key`. On a match the key belongs to the right of that separator, so the index moves one further.

```go
// child returns the index of the child whose key range holds key.
// A key equal to a separator lives on its right.
func (n *node) child(key int) int {
	i, found := slices.BinarySearch(n.keys, key)
	if found {
		i++
	}
	return i
}
```

On the root `[20 | 40]`:

```text
key   BinarySearch   child   range of that child
15    (0, false)     0       k < 20
20    (0, true)      1       20 ≤ k < 40
35    (1, false)     1       20 ≤ k < 40
45    (2, false)     2       k ≥ 40
```

> [!WARNING]
> Without `i++`, `child(20)` returns 0 and the search reads the leaf `[5 10 15]`. `Get(20)` then reports a stored key as missing.

---

## 4. Get

![Get(20) follows the middle pointer of the root and finds 20 in the middle leaf](assets/b-plus-tree/02-get.svg)

`findLeaf` applies `child` at every internal node until it reaches a leaf. The child ranges do not overlap, so only one leaf can hold the key, and `Get` binary-searches that leaf.

```go
func (t *BPlusTree) findLeaf(key int) *node {
	n := t.root
	for !n.isLeaf() {
		n = n.children[n.child(key)]
	}
	return n
}

func (t *BPlusTree) Get(key int) (string, bool) {
	leaf := t.findLeaf(key)
	i, found := slices.BinarySearch(leaf.keys, key)
	if !found {
		return "", false
	}
	return leaf.vals[i], true
}
```

`Get(20)` goes to child 1 because 20 equals the first separator, then finds 20 at index 0 of `[20 25 30 35]`. `Get(33)` also goes to child 1, where `BinarySearch` returns `(3, false)`, so the result is `"", false`. The search reads one node per level.

---

## 5. Range

![Range(12, 42) descends to the first leaf, then follows next across three leaves](assets/b-plus-tree/03-range.svg)

`Range` reuses `findLeaf(lo)` from section 4 and then follows `next` from leaf to leaf until a key passes `hi`.

```go
// Range returns the keys in [lo, hi] in increasing order.
func (t *BPlusTree) Range(lo, hi int) []int {
	var out []int
	for leaf := t.findLeaf(lo); leaf != nil; leaf = leaf.next {
		for _, k := range leaf.keys {
			if k > hi {
				return out
			}
			if k >= lo {
				out = append(out, k)
			}
		}
	}
	return out
}
```

`Range(12, 42)` starts at `findLeaf(12)`, the leaf `[5 10 15]`. It skips 5 and 10, which are below 12, and emits 15. It emits every key of `[20 25 30 35]`, then 40, and returns at 45 because 45 > 42. It never compares 50.

Only the first leaf can hold keys below `lo`. That leaf's range ends at a separator greater than `lo`, and every later leaf starts at or after that separator. To return values instead of keys, loop over indexes and append `leaf.vals[i]`.

A balanced BST answers the same query with an in-order walk that visits `O(log n + K)` nodes for `K` results, one node per key. The B+ tree descends once and then reads each leaf of the answer once: `O(log_F n + K/L)` nodes, where `L` is the number of keys per leaf. A freshly built database index also stores its leaves in key order on disk, so the scan reads pages sequentially.

---

## 6. Put into a leaf with room

`Put` routes like `Get`. In the leaf, `BinarySearch` gives the position where the key belongs. A key that is already there gets its value replaced, and a new key is inserted at that position. The leaf branch of `put`:

```go
i, found := slices.BinarySearch(n.keys, key)
if found {
	n.vals[i] = val
	return 0, nil
}
n.keys = slices.Insert(n.keys, i, key)
n.vals = slices.Insert(n.vals, i, val)
```

`Put(12)` on the sample tree: `child(12) = 0`, and `BinarySearch([5 10 15], 12)` returns `(2, false)`, so the leaf becomes `[5 10 12 15]`. It now holds `maxKeys` keys, which is allowed, and the parent does not change. Here `put` returns `(0, nil)`; section 7 shows the other result.

---

## 7. Splitting a full leaf

![Put(28) overflows the middle leaf, which splits into two leaves, and 28 is copied into the root](assets/b-plus-tree/04-leaf-split.svg)

`Put(28)` routes to child 1 and inserts 28 at index 2: `[20 25 28 30 35]`. Five keys are more than `maxKeys`, so the leaf splits at `mid = len(keys)/2 = 2`. The leaf keeps `[20 25]`, and a new leaf takes `[28 30 35]`. The new leaf takes over the old leaf's `next`, and the old leaf points to the new one, so the chain stays in key order.

The parent now needs a separator between the two leaves. By invariant 2 it must be greater than every key on the left and no greater than any key on the right. The smallest key of the new leaf, 28, is both. 28 stays in the leaf because it is data, and the parent receives a copy.

Only the parent can change its own `keys` and `children`, so `put` returns the separator and the new node instead of inserting them:

```text
put(n, key, val) returns (0, nil)        nothing split
                 returns (sep, right)    the parent must insert sep and right
```

The leaf branch of `split`:

```go
mid := len(n.keys) / 2
right := &node{
	keys: slices.Clone(n.keys[mid:]),
	vals: slices.Clone(n.vals[mid:]),
	next: n.next,
}
n.keys, n.vals, n.next = n.keys[:mid], n.vals[:mid], right
return right.keys[0], right // copy up: the key stays in the leaf
```

> [!WARNING]
> Clone the right half. `n.keys[mid:]` shares its backing array with `n.keys[:mid]`, and `slices.Insert` on the left leaf writes into that spare capacity. In a new tree, `Put` 20, 25, 30, 35, 28 gives `[20 25] [28 30 35]`; a following `Put(22)` turns the right leaf into `[25 30 35]`, and `Get(28)` fails.

---

## 8. Inserting the separator into the parent

The parent descended into `children[i]`. When that child returns `(sep, right)`, the parent inserts `sep` at `keys[i]` and `right` at `children[i+1]`, directly after the child that split:

```go
n.keys = slices.Insert(n.keys, i, sep)
n.children = slices.Insert(n.children, i+1, right)
```

In section 7, `i = 1`. The root `[20 40]` becomes `[20 28 40]`, with `[20 25]` at index 1 and `[28 30 35]` at index 2. Every key in `[20 25]` is below 28, and every key in `[28 30 35]` is at least 28, so invariant 2 holds.

> [!CAUTION]
> Put the new child at `i+1`, not `i`. At `i` it lands before the left half, so the root `[20 28 40]` points to `[28 30 35]` for keys from 20 to 27 and to `[20 25]` for keys from 28 to 39: `Get(25)` and `Get(30)` both miss.

---

## 9. Splitting an internal node and growing the root

![Put(130) splits the last leaf, the root overflows with 5 keys, and the root splits under a new root 70](assets/b-plus-tree/05-root-split.svg)

`Put(10)`, `Put(20)`, …, `Put(120)` in order build the tree in panel 1. `Put(130)` overflows the last leaf. Its split copies 110 into the root, which now holds 5 keys and 6 children (panel 2), so the root must split too.

An internal split differs from a leaf split in one way: the middle key moves up instead of being copied. Splitting `[30 50 70 90 110]` at `mid = 2` gives a left node `[30 50]` with the first 3 children and a right node `[90 110]` with the last 3. Each side has 2 keys for 3 children, as invariant 2 requires, and 70 has no slot left in either node. It is the boundary between the two halves, and only the parent needs it. A leaf has no children to count and its keys are data, which is why the leaf split kept 28.

The internal branch of `split`:

```go
sep := n.keys[mid]
right := &node{
	keys:     slices.Clone(n.keys[mid+1:]),
	children: slices.Clone(n.children[mid+1:]),
}
n.keys, n.children = n.keys[:mid], n.children[:mid+1]
return sep, right // move up: the key leaves this level
```

> [!CAUTION]
> Keeping the middle key in the right node (`keys[mid:]`) gives it 3 keys for 3 children. In the tree above, `Get(80)` then routes to `[90 100]` and reports 80 as missing, and `Get(130)` indexes past the last child and panics.

The root has no parent to return `(sep, right)` to, so `Put` handles it: it makes a new root with one separator and two children (panel 3). This is the only place the height grows, and it adds one level above every leaf at once, so invariant 4 holds without any rebalancing.

The complete insert path:

```go
func (t *BPlusTree) Put(key int, val string) {
	sep, right := t.root.put(key, val)
	if right != nil {
		t.root = &node{keys: []int{sep}, children: []*node{t.root, right}}
	}
}

// put inserts into the subtree under n. If n splits, put returns the
// separator and the new right node; the parent must insert both.
func (n *node) put(key int, val string) (int, *node) {
	if n.isLeaf() {
		i, found := slices.BinarySearch(n.keys, key)
		if found {
			n.vals[i] = val
			return 0, nil
		}
		n.keys = slices.Insert(n.keys, i, key)
		n.vals = slices.Insert(n.vals, i, val)
	} else {
		i := n.child(key)
		sep, right := n.children[i].put(key, val)
		if right == nil {
			return 0, nil
		}
		n.keys = slices.Insert(n.keys, i, sep)
		n.children = slices.Insert(n.children, i+1, right)
	}
	if len(n.keys) <= maxKeys {
		return 0, nil
	}
	return n.split()
}

func (n *node) split() (int, *node) {
	mid := len(n.keys) / 2
	if n.isLeaf() {
		right := &node{
			keys: slices.Clone(n.keys[mid:]),
			vals: slices.Clone(n.vals[mid:]),
			next: n.next,
		}
		n.keys, n.vals, n.next = n.keys[:mid], n.vals[:mid], right
		return right.keys[0], right // copy up: the key stays in the leaf
	}
	sep := n.keys[mid]
	right := &node{
		keys:     slices.Clone(n.keys[mid+1:]),
		children: slices.Clone(n.children[mid+1:]),
	}
	n.keys, n.children = n.keys[:mid], n.children[:mid+1]
	return sep, right // move up: the key leaves this level
}
```

How the tree grows under `Put(10)`, `Put(20)`, … in order:

```text
after Put(40)    [10 20 30 40]                                   the root is one leaf
after Put(50)    [30] / [10 20] [30 40 50]                       the root leaf splits: height 2
after Put(120)   [30 50 70 90] / [10 20] … [90 100 110 120]
after Put(130)   [70] / [30 50] [90 110] / [10 20] … [110 120 130]   the root splits: height 3
```

> [!NOTE]
> Sequential keys leave every leaf except the last one half full. Each split leaves 2 keys on the left, and no later key lands there. Section 15 shows how databases avoid this.

---

## 10. Delete without rebalancing

The simplest `Delete` removes the key from its leaf and stops:

```go
func (n *node) del(key int) {
	if n.isLeaf() {
		if i, found := slices.BinarySearch(n.keys, key); found {
			n.keys = slices.Delete(n.keys, i, i+1)
			n.vals = slices.Delete(n.vals, i, i+1)
		}
		return
	}
	n.children[n.child(key)].del(key)
}
```

Deleting a key that is also a separator does not require changing the separator. `Delete(20)` on the sample tree leaves the root `[20 40]` over the leaves `[5 10 15] [25 30 35] [40 45 50]`. Invariant 2 only requires the keys under the middle child to be at least 20, and 25, 30 and 35 are. Every key still routes to the right leaf.

> [!NOTE]
> A separator does not have to be a stored key. Any value that divides the two children's key ranges works, so databases shorten long string separators to the shortest prefix that still divides the two pages (suffix truncation).

This version lets nodes shrink to zero keys. Scans then read empty leaves, and the tree keeps its height after most keys are gone. PostgreSQL works close to this: it removes an index page only after VACUUM finds the page empty. Section 11 keeps every node at least half full instead.

---

## 11. Borrowing and merging after an underflow

**What we tweak:** section 10's `del` removed the key and returned. A node that drops below `minKeys` cannot repair itself, because the repair needs a sibling and the separator between them, and both belong to the parent. So the parent checks the child after the recursive call returns, and calls `fix(i)` when it is short.

```diff
-	n.children[n.child(key)].del(key)
+	i := n.child(key)
+	n.children[i].del(key)
+	if len(n.children[i].keys) < minKeys {
+		n.fix(i)
+	}
```

`fix` tries the cheapest repair first:

```go
// fix repairs children[i], which has minKeys-1 keys.
func (n *node) fix(i int) {
	switch {
	case i > 0 && len(n.children[i-1].keys) > minKeys:
		n.borrowFromLeft(i)
	case i+1 < len(n.children) && len(n.children[i+1].keys) > minKeys:
		n.borrowFromRight(i)
	case i > 0:
		n.merge(i - 1) // fold children[i] into its left sibling
	default:
		n.merge(i) // fold the right sibling into children[i]
	}
}
```

A borrow moves one key from a sibling that has more than `minKeys`. It changes one separator in the parent and never changes how many keys the parent holds, so it cannot cascade. A merge joins two siblings and removes their separator from the parent. That can leave the parent below `minKeys`, and the grandparent then repairs the parent the same way.

The minimum is half the maximum so that a merge always fits. A merge happens only when the node has `minKeys − 1` keys and its sibling has exactly `minKeys`. An internal merge also pulls the separator down, so the merged node holds `(minKeys − 1) + 1 + minKeys = 2·minKeys` keys, which is at most `maxKeys`. In the other direction, a split of `maxKeys + 1` keys leaves at least `minKeys` keys on each side.

The examples run one after another on the tree built by `Put(10)` to `Put(150)` in order:

```text
[70]
[30 50] [90 110 130]
[10 20] [30 40] [50 60] [70 80] [90 100] [110 120] [130 140 150]
```

### Borrowing from a leaf sibling

![Delete(120) leaves 110 alone; 130 moves over from the right sibling and the separator becomes 140](assets/b-plus-tree/06-delete-borrow.svg)

`Delete(120)` leaves `[110]` with 1 key, and its parent runs `fix(2)`. The left sibling `[90 100]` has exactly `minKeys`, so it cannot lend. The right sibling `[130 140 150]` can. `borrowFromRight` moves 130 to the end of `[110]`. The separator between the two leaves must now be greater than 130, so it becomes the right sibling's new first key, 140.

### Merging leaves, then borrowing through the root

![Delete(20) merges two leaves; the parent underflows and borrows through the root](assets/b-plus-tree/07-delete-merge-rotate.svg)

`Delete(20)` leaves `[10]`. It has no left sibling under its parent, and its right sibling `[30 40]` has exactly 2 keys, so `fix(0)` calls `merge(0)`. The leaf becomes `[10 30 40]`, its `next` skips the removed leaf, and the parent drops separator 30 with the removed child. The parent `[50]` now has 1 key, so the root runs `fix(0)` on it.

The parent's right sibling `[90 110 140]` has 3 keys and can lend. An internal borrow cannot move only a key, because `[50]` also needs one more child. `borrowFromRight` rotates through the root: the root separator 70 comes down to the end of `[50]`, the sibling's first child `[70 80]` moves across with it, and the sibling's first key 90 goes up into the root. 70 now divides `[50 60]` from `[70 80]`, and 90 divides the left subtree, whose keys now end at 80, from the right subtree, which starts at 90. The leaf chain does not change.

### Merging internal nodes and removing the root

![Delete(140) merges two leaves, then two internal nodes with 90 pulled down, and the empty root is removed](assets/b-plus-tree/08-delete-root-collapse.svg)

`Delete(140)` leaves `[150]`. Its only sibling `[110 130]` cannot lend, so `merge(1)` folds `[150]` into it and the parent `[110 140]` drops 140. The parent `[110]` underflows, and its only sibling `[50 70]` has exactly 2 keys, so the root merges the two. The merged node gets 3 + 2 = 5 children and needs 4 keys, so the root's separator 90 comes down between the halves: `[50 70] + 90 + [110] = [50 70 90 110]`.

The root now has no keys and one child. `Delete` makes that child the root, and the height drops from 3 to 2. This is the reverse of the root split in section 9, and like it, it changes the depth of every leaf at once.

The rest of the delete path:

```go
func (t *BPlusTree) Delete(key int) {
	t.root.del(key)
	if !t.root.isLeaf() && len(t.root.keys) == 0 {
		t.root = t.root.children[0] // the tree loses one level
	}
}

func (n *node) borrowFromLeft(i int) {
	c, left := n.children[i], n.children[i-1]
	last := len(left.keys) - 1
	if c.isLeaf() {
		c.keys = slices.Insert(c.keys, 0, left.keys[last])
		c.vals = slices.Insert(c.vals, 0, left.vals[last])
		left.keys, left.vals = left.keys[:last], left.vals[:last]
		n.keys[i-1] = c.keys[0]
		return
	}
	c.keys = slices.Insert(c.keys, 0, n.keys[i-1])
	c.children = slices.Insert(c.children, 0, left.children[last+1])
	n.keys[i-1] = left.keys[last]
	left.keys, left.children = left.keys[:last], left.children[:last+1]
}

func (n *node) borrowFromRight(i int) {
	c, right := n.children[i], n.children[i+1]
	if c.isLeaf() {
		c.keys = append(c.keys, right.keys[0])
		c.vals = append(c.vals, right.vals[0])
		right.keys, right.vals = right.keys[1:], right.vals[1:]
		n.keys[i] = right.keys[0]
		return
	}
	c.keys = append(c.keys, n.keys[i])
	c.children = append(c.children, right.children[0])
	n.keys[i] = right.keys[0]
	right.keys, right.children = right.keys[1:], right.children[1:]
}

// merge folds children[i+1] into children[i] and removes separator keys[i].
func (n *node) merge(i int) {
	left, right := n.children[i], n.children[i+1]
	if left.isLeaf() {
		left.keys = append(left.keys, right.keys...)
		left.vals = append(left.vals, right.vals...)
		left.next = right.next
	} else {
		left.keys = append(append(left.keys, n.keys[i]), right.keys...)
		left.children = append(left.children, right.children...)
	}
	n.keys = slices.Delete(n.keys, i, i+1)
	n.children = slices.Delete(n.children, i+1, i+2)
}
```

Each repair has a leaf version and an internal version:

| Operation | Leaf | Internal node |
| --- | --- | --- |
| split | right takes `keys[mid:]`; the parent gets a copy of `right.keys[0]` | right takes `keys[mid+1:]` and `children[mid+1:]`; `keys[mid]` moves to the parent |
| borrow | one key and value move across; the parent separator becomes the right node's first key | the parent separator comes down, the sibling's end key goes up, and one child moves across |
| merge | concatenate and relink `next`; the parent drops the separator | the parent separator comes down between the two halves |

In a leaf the separator is copied or recomputed, because leaf keys are data. In an internal node the separator moves, because the node must keep exactly one more child than keys.

> [!WARNING]
> Without the root collapse in `Delete`, the tree keeps an internal root with 0 keys and one child. The next underflow of that child calls `merge(0)` on a root with no second child, and Go panics. `Put` of 10, 20, 30, 40, 50 followed by `Delete` of 10, 20, 30, 40 crashes on the last call.

> [!CAUTION]
> Borrow only from a sibling with more than `minKeys` keys. Borrowing from a sibling with exactly `minKeys` moves the underflow to the sibling, and nothing repairs it.

---

## 12. The complete code

Sections 2 to 11 in one file, in the order they introduced each function. It compiles as package `bplustree` with Go 1.22 or later.

```go
package bplustree

import "slices"

const (
	maxKeys = 4           // a node splits when it reaches 5 keys
	minKeys = maxKeys / 2 // a non-root node with fewer keys must borrow or merge
)

type node struct {
	keys     []int
	vals     []string // leaf only: vals[i] belongs to keys[i]
	children []*node  // internal only: len(children) == len(keys)+1
	next     *node    // leaf only: the leaf to the right
}

func (n *node) isLeaf() bool { return n.children == nil }

type BPlusTree struct {
	root *node
}

func New() *BPlusTree { return &BPlusTree{root: &node{}} }

// child returns the index of the child whose key range holds key.
// A key equal to a separator lives on its right.
func (n *node) child(key int) int {
	i, found := slices.BinarySearch(n.keys, key)
	if found {
		i++
	}
	return i
}

func (t *BPlusTree) findLeaf(key int) *node {
	n := t.root
	for !n.isLeaf() {
		n = n.children[n.child(key)]
	}
	return n
}

func (t *BPlusTree) Get(key int) (string, bool) {
	leaf := t.findLeaf(key)
	i, found := slices.BinarySearch(leaf.keys, key)
	if !found {
		return "", false
	}
	return leaf.vals[i], true
}

// Range returns the keys in [lo, hi] in increasing order.
func (t *BPlusTree) Range(lo, hi int) []int {
	var out []int
	for leaf := t.findLeaf(lo); leaf != nil; leaf = leaf.next {
		for _, k := range leaf.keys {
			if k > hi {
				return out
			}
			if k >= lo {
				out = append(out, k)
			}
		}
	}
	return out
}

func (t *BPlusTree) Put(key int, val string) {
	sep, right := t.root.put(key, val)
	if right != nil {
		t.root = &node{keys: []int{sep}, children: []*node{t.root, right}}
	}
}

// put inserts into the subtree under n. If n splits, put returns the
// separator and the new right node; the parent must insert both.
func (n *node) put(key int, val string) (int, *node) {
	if n.isLeaf() {
		i, found := slices.BinarySearch(n.keys, key)
		if found {
			n.vals[i] = val
			return 0, nil
		}
		n.keys = slices.Insert(n.keys, i, key)
		n.vals = slices.Insert(n.vals, i, val)
	} else {
		i := n.child(key)
		sep, right := n.children[i].put(key, val)
		if right == nil {
			return 0, nil
		}
		n.keys = slices.Insert(n.keys, i, sep)
		n.children = slices.Insert(n.children, i+1, right)
	}
	if len(n.keys) <= maxKeys {
		return 0, nil
	}
	return n.split()
}

func (n *node) split() (int, *node) {
	mid := len(n.keys) / 2
	if n.isLeaf() {
		right := &node{
			keys: slices.Clone(n.keys[mid:]),
			vals: slices.Clone(n.vals[mid:]),
			next: n.next,
		}
		n.keys, n.vals, n.next = n.keys[:mid], n.vals[:mid], right
		return right.keys[0], right // copy up: the key stays in the leaf
	}
	sep := n.keys[mid]
	right := &node{
		keys:     slices.Clone(n.keys[mid+1:]),
		children: slices.Clone(n.children[mid+1:]),
	}
	n.keys, n.children = n.keys[:mid], n.children[:mid+1]
	return sep, right // move up: the key leaves this level
}

func (t *BPlusTree) Delete(key int) {
	t.root.del(key)
	if !t.root.isLeaf() && len(t.root.keys) == 0 {
		t.root = t.root.children[0] // the tree loses one level
	}
}

func (n *node) del(key int) {
	if n.isLeaf() {
		if i, found := slices.BinarySearch(n.keys, key); found {
			n.keys = slices.Delete(n.keys, i, i+1)
			n.vals = slices.Delete(n.vals, i, i+1)
		}
		return
	}
	i := n.child(key)
	n.children[i].del(key)
	if len(n.children[i].keys) < minKeys {
		n.fix(i)
	}
}

// fix repairs children[i], which has minKeys-1 keys.
func (n *node) fix(i int) {
	switch {
	case i > 0 && len(n.children[i-1].keys) > minKeys:
		n.borrowFromLeft(i)
	case i+1 < len(n.children) && len(n.children[i+1].keys) > minKeys:
		n.borrowFromRight(i)
	case i > 0:
		n.merge(i - 1) // fold children[i] into its left sibling
	default:
		n.merge(i) // fold the right sibling into children[i]
	}
}

func (n *node) borrowFromLeft(i int) {
	c, left := n.children[i], n.children[i-1]
	last := len(left.keys) - 1
	if c.isLeaf() {
		c.keys = slices.Insert(c.keys, 0, left.keys[last])
		c.vals = slices.Insert(c.vals, 0, left.vals[last])
		left.keys, left.vals = left.keys[:last], left.vals[:last]
		n.keys[i-1] = c.keys[0]
		return
	}
	c.keys = slices.Insert(c.keys, 0, n.keys[i-1])
	c.children = slices.Insert(c.children, 0, left.children[last+1])
	n.keys[i-1] = left.keys[last]
	left.keys, left.children = left.keys[:last], left.children[:last+1]
}

func (n *node) borrowFromRight(i int) {
	c, right := n.children[i], n.children[i+1]
	if c.isLeaf() {
		c.keys = append(c.keys, right.keys[0])
		c.vals = append(c.vals, right.vals[0])
		right.keys, right.vals = right.keys[1:], right.vals[1:]
		n.keys[i] = right.keys[0]
		return
	}
	c.keys = append(c.keys, n.keys[i])
	c.children = append(c.children, right.children[0])
	n.keys[i] = right.keys[0]
	right.keys, right.children = right.keys[1:], right.children[1:]
}

// merge folds children[i+1] into children[i] and removes separator keys[i].
func (n *node) merge(i int) {
	left, right := n.children[i], n.children[i+1]
	if left.isLeaf() {
		left.keys = append(left.keys, right.keys...)
		left.vals = append(left.vals, right.vals...)
		left.next = right.next
	} else {
		left.keys = append(append(left.keys, n.keys[i]), right.keys...)
		left.children = append(left.children, right.children...)
	}
	n.keys = slices.Delete(n.keys, i, i+1)
	n.children = slices.Delete(n.children, i+1, i+2)
}
```

---

## 13. Testing the implementation

`check` walks the tree and fails on the first broken invariant from section 2. It passes down the key range `[lo, hi)` that each subtree must stay inside, so every key is tested against all of its ancestors' separators, not only its parent's. `TestSample` runs the section 1 sample. `TestRandomOps` runs random `Put` and `Delete` calls against a Go map and calls `check` after every one.

Save the section 12 code as `bptree.go` and this block as `bptree_test.go` in the same folder, then run `go mod init bplustree && go test`.

```go
package bplustree

import (
	"fmt"
	"math"
	"math/rand/v2"
	"slices"
	"strconv"
	"testing"
)

// check fails if the subtree under n breaks an invariant. Every key under n
// must satisfy lo <= key < hi. It returns the depth of the leaves under n.
func check(n *node, lo, hi int, isRoot bool) (int, error) {
	for i, k := range n.keys {
		if k < lo || k >= hi {
			return 0, fmt.Errorf("key %d outside [%d, %d)", k, lo, hi)
		}
		if i > 0 && n.keys[i-1] >= k {
			return 0, fmt.Errorf("keys not increasing: %v", n.keys)
		}
	}
	if len(n.keys) > maxKeys || (!isRoot && len(n.keys) < minKeys) {
		return 0, fmt.Errorf("node %v breaks the size limits", n.keys)
	}
	if n.isLeaf() {
		if len(n.vals) != len(n.keys) {
			return 0, fmt.Errorf("leaf %v has %d values", n.keys, len(n.vals))
		}
		return 0, nil
	}
	if len(n.keys) == 0 || len(n.children) != len(n.keys)+1 {
		return 0, fmt.Errorf("node %v has %d children", n.keys, len(n.children))
	}
	depth := -1
	for i, c := range n.children {
		clo, chi := lo, hi
		if i > 0 {
			clo = n.keys[i-1]
		}
		if i < len(n.keys) {
			chi = n.keys[i]
		}
		d, err := check(c, clo, chi, false)
		if err != nil {
			return 0, err
		}
		if depth >= 0 && d != depth {
			return 0, fmt.Errorf("leaves at depths %d and %d", depth, d)
		}
		depth = d
	}
	return depth + 1, nil
}

func TestSample(t *testing.T) {
	tr := New()
	for _, k := range []int{20, 10, 15, 40, 50, 45, 5, 25, 35, 30} {
		tr.Put(k, "v"+strconv.Itoa(k))
	}
	if v, ok := tr.Get(30); v != "v30" || !ok {
		t.Errorf("Get(30) = %q, %v", v, ok)
	}
	if _, ok := tr.Get(33); ok {
		t.Error("Get(33) found a key that was never stored")
	}
	if got := tr.Range(12, 42); !slices.Equal(got, []int{15, 20, 25, 30, 35, 40}) {
		t.Errorf("Range(12, 42) = %v", got)
	}
}

func TestRandomOps(t *testing.T) {
	for seed := uint64(0); seed < 50; seed++ {
		r := rand.New(rand.NewPCG(seed, 7))
		universe := 10 + 8*int(seed) // few distinct keys for small seeds
		tr, want := New(), map[int]string{}
		for op := 0; op < 4000; op++ {
			k := r.IntN(universe)
			if r.IntN(3) == 0 {
				tr.Delete(k)
				delete(want, k)
			} else {
				v := strconv.Itoa(op)
				tr.Put(k, v)
				want[k] = v
			}
			if _, err := check(tr.root, math.MinInt, math.MaxInt, true); err != nil {
				t.Fatalf("seed %d op %d: %v", seed, op, err)
			}
		}

		var keys []int
		for k, v := range want {
			keys = append(keys, k)
			if got, ok := tr.Get(k); !ok || got != v {
				t.Fatalf("Get(%d) = %q, %v, want %q", k, got, ok, v)
			}
		}
		slices.Sort(keys)
		if got := tr.Range(math.MinInt, math.MaxInt); !slices.Equal(got, keys) {
			t.Fatalf("Range = %v, want %v", got, keys)
		}

		for _, k := range keys {
			tr.Delete(k)
		}
		if !tr.root.isLeaf() || len(tr.root.keys) != 0 {
			t.Fatalf("seed %d: tree not empty after deleting every key", seed)
		}
	}
}
```

The key universe grows with the seed, from 10 to 402 distinct keys. With few keys the same keys come back often, so the root splits and collapses many times; with more keys the tree reaches 5 levels and internal borrows and merges run. The full `Range` compares the `next` chain with the map, which `check` does not walk. Deleting every key at the end must leave one empty leaf, which tests the root collapse all the way down.

---

## 14. Cost of each operation

With `n` keys, fanout `F`, `L` keys per leaf, and height `h = O(log_F n)`:

| Operation | Nodes read | Work in each node |
| --- | --- | --- |
| `Get` | `h` | `O(log F)` binary search |
| `Range` returning `K` keys | `h + K/L` | one comparison per key read |
| `Put` | `h`, plus a split per level on the way back up in the worst case | `O(F)` to shift a slice |
| `Delete` | `h`, plus a borrow or merge per level in the worst case | `O(F)` |

Splits are rare. Under inserts only, every split creates one node, and the finished tree has at most about `2n/F` nodes because each is at least half full, so a `Put` causes about `2/F` splits on average. Shifting up to `F` keys inside a node is cheap next to reading the node from disk.

---

## 15. Nodes as disk pages

In a database a node is a fixed-size page: 8 KB in PostgreSQL, 16 KB in InnoDB, 4 KB by default in SQLite. A child pointer is a page number. The buffer pool keeps recently used pages in memory, and reading a page that is not there costs a disk read.

An internal entry with an 8-byte integer key, a 4-byte page number, and a small record header takes under 20 bytes, so a 16 KB internal page holds on the order of 1,000 children. Leaves hold fewer entries because they carry values. With 100 rows per leaf:

| Height | Leaf pages | Rows |
| --- | --- | --- |
| 2 | 1,000 | 100 thousand |
| 3 | 1 million | 100 million |
| 4 | 1 billion | 100 billion |

A billion rows need 10 million leaves, about 10,000 internal pages above them, then 10, then the root: height 4. The internal pages total about 160 MB and stay in the buffer pool, so a point lookup usually costs one disk read, for the leaf.

Section 9 showed that splitting in half leaves sequential inserts with half-empty leaves. Engines detect inserts at the right edge. When PostgreSQL splits the rightmost leaf, it fills the left page to the index fillfactor (90% by default) instead of half. InnoDB fills pages to about 15/16 on sequential inserts, and to between 1/2 and 15/16 on random ones.

Random keys, such as UUIDv4 primary keys, spread inserts over every leaf. Once the index is larger than the buffer pool, most inserts first read a leaf from disk, and splits happen all over the tree instead of at one edge. Time-ordered keys (auto-increment, UUIDv7, ULID) send new rows to the rightmost leaf, which stays in memory.

A split on disk changes several pages: the old leaf, the new leaf, the parent, and, in engines with doubly linked leaves, the next leaf's back pointer. The engine writes these changes to the write-ahead log (WAL) before any of the pages reach disk, so recovery after a crash never leaves half a split (question 18 has the details). [Database storage engines](../system-design/04-storage/02-database-storage-engines.md) covers the WAL and the buffer pool.

---

## 16. What a leaf stores

![InnoDB: a secondary index on email leads to the primary key, then the clustered index; PostgreSQL: the index on email leads to a heap page and slot](assets/b-plus-tree/09-index-leaves.svg)

InnoDB stores a table as a B+ tree on its primary key, the clustered index, whose leaves hold whole rows. A secondary index leaf holds the indexed columns plus the primary key. A lookup by email searches the email index, reads the primary key, and then searches the clustered index.

PostgreSQL stores a table as a heap: unordered pages, with each row at a (page, slot) address called a tuple id (TID). Every index, the primary key's included, is a separate B+ tree whose leaves hold the key and the TID. A lookup searches the index and then reads one heap page.

A wide InnoDB primary key, such as a 36-character UUID string, is copied into every secondary index entry.

A covering index answers a query from its leaves alone, with no second lookup. In InnoDB that is a secondary index containing every column the query reads; its primary key columns come with it. In PostgreSQL it is an index with `INCLUDE` columns read by an index-only scan, which also needs the visibility map to mark the heap page all-visible.

A non-unique index is still a tree of unique keys. InnoDB appends the primary key to secondary entries. PostgreSQL 12+ treats the TID as the last key column, and PostgreSQL 13+ stores a run of equal keys as one posting list.

---

## 17. Composite keys and the leftmost prefix

![Entries of an index on (tenant, day): one query matches a contiguous run, the other matches entries under every tenant](assets/b-plus-tree/10-composite-key-order.svg)

An index on `(tenant, day)` sorts entries by `tenant`, and by `day` within each tenant. A query can seek only on a prefix of that order. `tenant = 2 AND day BETWEEN 1 AND 4` fixes the first column and bounds the second, so its matches form one run: seek to `(2,1)`, scan, and stop at `(2,8)`. `day BETWEEN 3 AND 5` fixes nothing in the first column, so its matches sit under every tenant.

Rules that follow from the sort order:

1. Put the columns compared with `=` first and the range column last.
2. A range on the first column stops the second from narrowing the seek. `tenant > 1 AND day = 4` scans every entry with `tenant > 1` and filters on `day` inside that scan.
3. `WHERE tenant = 2 ORDER BY day` reads entries already in `day` order, so the query needs no sort step.
4. Skip scan (MySQL 8.0.13+, PostgreSQL 18, Oracle) runs one seek per distinct `tenant` for a query on `day` alone. It pays off only when the first column has few distinct values.

---

## 18. Interview questions

### Q1. Why do databases use B+ trees instead of balanced binary search trees?

The cost that matters is nodes read, and each read is a disk page or a cache miss. A BST stores one key per node, so a lookup among 10⁹ keys reads about 30 nodes. A B+ tree node fills a page with hundreds of keys, so the height is `log_F n`: a billion rows fit in 4 levels, and the 3 internal levels stay in memory.

### Q2. What is the difference between a B-tree and a B+ tree?

A B-tree stores each key and its value once, in whichever node holds the key, internal or leaf. A B+ tree stores all values in leaves, and its internal keys are separator copies. Its internal nodes therefore fit more children per page, every lookup ends at a leaf, and a range scan reads only the linked leaves. A B-tree lookup can stop early at an internal node, but its range scan has to move up and down the tree.

### Q3. Why are the leaves linked?

`Range` descends once and then reads leaves in key order. Without `next`, moving to the following leaf needs a walk back up to a common ancestor. In a database the links also let a scan request the following pages before it needs them.

### Q4. Why does a leaf split copy the separator up while an internal split moves it?

Leaf keys are data, so the first key of the new leaf has to stay there and the parent gets a copy. An internal node needs exactly one more child than keys. Splitting `2m + 1` keys and `2m + 2` children leaves `m` keys and `m + 1` children on each side, and the middle key is left over. It becomes the parent's boundary between the halves.

### Q5. Why does the tree stay balanced without rotations?

The height changes only at the root. A root split adds a level above every leaf, and a root collapse removes the level above every leaf, so all leaves stay at one depth. Splits, borrows, and merges below the root move keys sideways and never change a leaf's depth.

### Q6. Why is the minimum fill half of the maximum?

A merge happens when one node has `minKeys − 1` keys and its sibling has `minKeys`. With the separator pulled down, the result holds `2·minKeys` keys, which must fit in `maxKeys`. A split of `maxKeys + 1` keys must also leave at least `minKeys` on each side. `minKeys = maxKeys / 2` satisfies both, and it bounds the height by `log_{F/2} n`.

### Q7. When does Delete borrow, and when does it merge?

It borrows when a sibling has more than `minKeys` keys. A borrow changes one parent separator and cannot cascade. It merges only when the siblings it checks are at `minKeys`. A merge removes a separator from the parent, which can underflow the parent and repeat up to the root. The code tries the left sibling first; trying the right one first is equally correct.

### Q8. If you delete a key that is also a separator, must the separator change?

No. A separator only has to divide the key ranges of its two children. After `Delete(20)` the root `[20 40]` still routes correctly, because every key in the middle leaf is still at least 20.

### Q9. How do you support duplicate keys?

Make every tree key unique by appending a tiebreaker such as the row id, and look up key `k` as a range from `(k, smallest id)` to `(k, largest id)`. Databases do this. Storing raw duplicates breaks routing: when a leaf full of `k` splits, copies of `k` end up on both sides of a separator equal to `k`. The search must then route equal keys left to find the first copy and scan right from there.

### Q10. How do you build a tree from n sorted keys faster than n Puts?

Load it bottom-up. Fill leaves left to right to a target fill such as 90%, and link them. Build the level above by giving each parent the first key of each of its children except its first child, and repeat until one node remains. That is `O(n)` after sorting, with no splits, and the leaves come out full and in order on disk. `CREATE INDEX` in PostgreSQL and InnoDB sorts the rows and builds the index this way.

### Q11. How would you find the kth smallest key?

Store in each internal node the number of keys under each child. To find the `k`th key, walk the children from the left, subtracting each child's count while `k` is larger, then descend into the child where `k` lands; at the leaf, return `keys[k-1]`. `Put` and `Delete` update the counts along the path, and splits, borrows, and merges recompute them for the nodes they touch. The cost is `O(h · F)`, or `O(h · log F)` with prefix sums of the counts.

### Q12. How would you test your implementation?

Run thousands of random `Put` and `Delete` calls against a Go map, with a small key universe so keys repeat and every split, borrow, and merge path runs. After each call run `check` from section 13, and at the end compare `Get` and a full `Range` with the map. Add the worked examples as fixed tests so a failure points at one case.

### Q13. How many disk reads does a point lookup on a billion-row table take?

Usually one. With about 1,000 children per internal page and 100 rows per leaf the tree is 4 levels deep, and the 3 internal levels take about 160 MB, which stays in the buffer pool. Only the leaf is likely to miss. A lookup through an InnoDB secondary index adds a search of the clustered index, usually one more leaf read.

### Q14. What is the difference between a clustered and a secondary index?

A clustered index stores the rows themselves in its leaves, in key order, so a table has at most one. A secondary index stores the key plus a pointer to the row: the primary key in InnoDB, the TID in PostgreSQL. A range scan on the clustered key reads consecutive rows. A range scan on a secondary key does one row lookup per match unless the index covers the query.

### Q15. Why do random UUID primary keys slow down inserts?

Each insert lands in a random leaf. When the index is larger than the buffer pool, most inserts first read that leaf from disk, splits happen across the whole tree, and pages settle between half and 15/16 full instead of nearly full. In InnoDB the 16-byte (binary) or 36-byte (string) key is also copied into every secondary index entry. Time-ordered ids such as auto-increment, UUIDv7, or ULID append at the rightmost leaf, which stays cached.

### Q16. Which queries can use an index on (a, b)?

Queries that fix a prefix of the key: `a = ?`, `a = ? AND b = ?`, `a = ? AND b > ?`, and `a > ?`. `a = ? ORDER BY b` reads rows already sorted. `b = ?` alone cannot seek, because its matches are spread under every value of `a`; the engine scans the whole index or, with skip scan, seeks once per distinct `a`. In `a > ? AND b = ?`, the condition on `b` only filters entries inside the `a` range.

### Q17. How do readers stay correct while another thread splits a page?

With latch crabbing, a thread latches a child before releasing its parent. A writer keeps ancestor latches only until it reaches a safe child, one that cannot split on this insert or underflow on this delete. Most inserts do not split, so many engines first descend with read latches and write-latch only the leaf, and restart with write latches when the leaf must split. PostgreSQL uses the Lehman and Yao B-link tree instead: each page has a right-link and a high key, and a reader that arrives after a concurrent split sees its key above the high key and follows the right-link. A reader then holds one page latch at a time.

### Q18. How does a page split survive a crash?

The split's WAL records reach disk before any changed page does, and recovery replays them. InnoDB groups all page changes of a split into one mini-transaction, whose log records are applied all together or not at all. PostgreSQL logs the child split and the parent insert as two records. After a crash between them, the left page is flagged as an incomplete split, the right page is still reachable through the right-link, and the next insert that reaches the page finishes the parent update.

### Q19. Why do engines merge pages late, or not at all?

A merge rewrites and logs several pages. Merging at exactly half full can also produce a full node, which the next insert splits again, so alternating inserts and deletes near that node split and merge it repeatedly. InnoDB merges a page only when it falls below `MERGE_THRESHOLD` (50% by default, settable per index). PostgreSQL does not merge pages; VACUUM deletes only pages that are empty, and `REINDEX` reclaims the rest.

### Q20. When would you choose an LSM tree over a B+ tree?

A B+ tree updates pages in place. A read is one descent, but each small write dirties a whole page and adds a WAL record. An LSM tree buffers writes in memory, writes them out as sorted files, and merges the files in the background (compaction). It sustains much higher write throughput, but a read may check several files (Bloom filters skip most of them), and compaction costs background I/O. Choose a B+ tree for read-heavy and range-heavy transactional workloads, and an LSM tree for write-heavy ingest; RocksDB and Cassandra are LSM engines. See [LSM trees](../system-design/04-storage/03-lsm-trees.md).

### Q21. Why are B-trees also used in memory?

A cache miss costs in memory what a page read costs on disk. A red-black tree with 10⁶ keys is 20 to 40 levels deep, and each level is a pointer to another cache line. A B-tree node keeps several keys next to each other and is searched within a few cache lines. Rust's `BTreeMap` (up to 11 keys per node, searched linearly) and Go's `github.com/google/btree` use this layout.

---

## 19. Recall sheet

Invariants:

```text
1. keys sorted and unique in every node
2. internal: len(children) == len(keys)+1; under children[i] < keys[i] ≤ under children[i+1]
3. values only in leaves; leaves linked by next in key order
4. all leaves at one depth
5. non-root nodes hold minKeys..maxKeys keys, minKeys = maxKeys / 2
```

Templates:

```text
child(key)      i, found := BinarySearch(keys, key); if found { i++ }
Get             findLeaf(key), then BinarySearch in the leaf
Range           findLeaf(lo), walk next; skip k < lo, return at k > hi
put             returns (0, nil), or (sep, right) for the parent to insert
parent insert   Insert(keys, i, sep); Insert(children, i+1, right)
leaf split      right = keys[mid:]; sep = right.keys[0], copied; relink next
internal split  right = keys[mid+1:], children[mid+1:]; sep = keys[mid], moved
root split      new root {keys: [sep], children: [old root, right]}
del             the parent checks children[i] after the call; < minKeys → fix(i)
fix             borrow left, else borrow right, else merge with left, else merge with right
root collapse   internal root with 0 keys → root = children[0]
```

Traps:

1. `child` without `i++` sends a key equal to a separator to the wrong leaf.
2. A split without `slices.Clone` leaves two nodes sharing one backing array.
3. An internal split that keeps `keys[mid]` in a child leaves that child with one key too many.
4. A leaf split or merge that forgets `next` breaks `Range` but not `Get`.
5. Borrowing from a sibling at `minKeys` moves the underflow instead of fixing it.
6. A missing root collapse panics on a later delete.
7. Stale separators after a delete are correct; rewriting them is wasted work.
