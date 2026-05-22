# B+Tree: DSA Interview Prep In Go

Audience: senior and staff interviews
Language: Go 1.22+
Goal: see the B+Tree data structure first, then implement search, range scan, insertion, and splits without hand-waving.

This note exists because saying "a B+Tree is `O(log_B N)`" is not enough. If you do not know what a node holds, what a separator key means, or why a leaf key like `42` is not a page number, the complexity claim is just a slogan.

The core mental shift is visual:

```text
BST node:     one key, two child pointers
B+Tree node: many sorted keys, many child pointers or many leaf entries
```

That one shift changes the base of the logarithm.

---

## Journey Map

The beats in this note stack in this order:

| Beat | Question it closes |
| --- | --- |
| Data structure invariant | What does the whole structure look like before any algorithm starts? |
| Page-shaped node | What does one B+Tree node physically hold? |
| Internal vs leaf | Which nodes route, and which nodes store answers? |
| Separator keys | What does a key in an internal node actually mean? |
| Branching factor | Why is BST `log_2`, but B+Tree is `log fanout`? |
| Search | How does one lookup move through pages? |
| Range scan | Why are B+Trees good at ordered scans? |
| Insert and split | What changes when a page overflows? |
| Root split | Why does height grow only at the root? |
| Interview variations | What problems naturally fall out of the invariant? |

The unspoken truth: most B+Tree explanations fail because they hide the object until the algorithm is already moving. If the reader has not seen root page, internal pages, leaf pages, separator boundaries, and the leaf chain early, every later split feels like ceremony.

---

## 1. The Data Structure First

A B+Tree is a **wide, height-balanced search tree** where:

```text
internal pages route by separator keys
leaf pages store all records
all leaves sit at the same depth
leaves are linked left to right
```

![B+Tree invariant: internal pages route, leaf pages store records, leaves are linked](assets/b-plus-tree/01-bplus-invariant.svg)

Read the picture before reading the code:

```text
root/internal key 20 is a boundary, not a stored record
leaf entry 20 -> value is the stored record
next leaf pointer makes range scans sequential
```

The smallest complete mental model is:

```text
route down through internal pages
answer in the leaf layer
scan sideways through linked leaves
repair upward only when a page overflows
```

Takeaway: do not start with `O(log_F N)`. Start with the page graph. The complexity falls out after the shape is obvious.

---

## 2. A B+Tree Node Is Usually One Page

In storage-engine language, a B+Tree node is usually one disk or memory page. Common page sizes are 4 KB, 8 KB, or 16 KB. The exact size is engine-specific, but the idea is stable:

```text
one node ~= one page-sized block of bytes
```

![A B+Tree node is a page-shaped object with sorted slots](assets/b-plus-tree/02-page-node-shape.svg)

A toy DSA node might fit only 3 keys:

```text
maxKeys = 3
```

A real index page might fit hundreds of separators because each separator is small:

```text
16 KB page
- page header
- sorted keys
- child page ids or row pointers
- small metadata
```

If a routing entry costs about 16 to 32 bytes after overhead, a 16 KB page can route to hundreds of children. That large fanout is the whole point.

For interviews, keep two models separate:

| Model | Node size | Why use it |
| --- | --- | --- |
| DSA toy B+Tree | 3 or 4 keys per node | easy to draw and split by hand |
| Storage-engine B+Tree | page-sized node | explains low height and page I/O |

Takeaway: when this note says "node," read it as "a page-shaped object containing many sorted entries." The DSA diagrams use small pages so the same rules are visible.

---

## 3. Internal Nodes Route, Leaves Store Answers

A B+Tree has two kinds of nodes.

Internal nodes hold separator keys and child pointers:

```text
internal page

keys:      [10 | 20 | 30]
children:   C0   C1   C2   C3
```

Leaf nodes hold the actual searchable entries:

```text
leaf page

[ 10 -> valueA | 12 -> valueB | 17 -> valueC ] -> next leaf
```

In a database index, the leaf value is often not the full row. It may be a tuple id, row id, or primary key.

```text
[ 42 -> TID(page=1842, slot=17) ]
```

The number `42` is the indexed key. For example, it may be `user_id = 42`. It is not the leaf page number. It is not the child pointer. The value beside it tells the engine where to find the row or the stored payload.

In a key-value store, the same leaf entry may look like:

```text
[ 42 -> "alice" ]
```

The invariant:

```text
internal nodes route searches
leaf nodes contain all key/value or key/TID entries
all leaves are at the same depth
leaves are linked left to right for range scans
```

Takeaway: if you are searching for key `42`, internal keys guide you to the right leaf. The answer lives in the leaf entry `42 -> ...`.

---

## 4. Separator Keys Are Road Signs, Not Records

This note uses one common separator convention:

```text
internal key K means:
the child to the right starts at key K
```

![Separator keys divide child ranges and choose one child](assets/b-plus-tree/03-separator-routing.svg)

So this internal page:

```text
keys:      [10 | 20 | 30]
children:   C0   C1   C2   C3
```

means:

```text
C0: keys < 10
C1: 10 <= keys < 20
C2: 20 <= keys < 30
C3: 30 <= keys
```

To choose a child, find the first separator greater than the search key. The child index is that separator's index. If no separator is greater, go to the last child.

For key `21`:

```text
21 >= 10, move right
21 >= 20, move right
21 < 30, stop

choose child C2
```

In Go:

```go
func childIndex(seps []int, key int) int {
	i := 0
	for i < len(seps) && key >= seps[i] {
		i++
	}
	return i
}
```

This is a linear scan only because the toy node is tiny. In a real implementation, the separator array is sorted, so you can binary search within the page:

```go
import "sort"

func childIndexBinary(seps []int, key int) int {
	return sort.Search(len(seps), func(i int) bool {
		return key < seps[i]
	})
}
```

Takeaway: an internal key is a boundary between child ranges. It tells you which child page can still contain the key. It is not itself the stored record.

---

## 5. From `log_2` To `log fanout`

A balanced BST has height `O(log_2 N)` because each node has at most two children.

```text
        40
      /    \
    20      70
   /  \    /  \
 10   30  60   90
```

Each comparison chooses one of two directions. If the tree is balanced, every level cuts the remaining search space by roughly half.

A B+Tree node does not hold one key. It holds many sorted keys, so it can choose among many child pages in one step.

Toy internal node:

```text
keys:      [10 | 20 | 30]
children:   C0   C1   C2   C3

C0: keys < 10
C1: 10 <= keys < 20
C2: 20 <= keys < 30
C3: 30 <= keys
```

This node has 4 child pointers, so one page read chooses one of 4 directions. A real database page might have hundreds of child pointers, so one page read can choose one of hundreds of directions.

Use `F` for fanout:

```text
BST height:     O(log_2 N)
B+Tree height:  O(log_F N)
```

If `F = 256`, then one level chooses among 256 ranges, not 2. That is why a B+Tree can index millions or billions of keys with height 3 or 4.

Takeaway: the logarithm base is not magic. It is the number of children a node can route to. BST fanout is 2. B+Tree fanout is the number of child pointers that fit inside one page.

---
## 6. The Minimal Go Shape

Here is a compact DSA shape that keeps the two node types explicit.

```go
const maxKeys = 3 // toy page capacity, not a real database page size

type entry struct {
	key   int
	value string
}

type node struct {
	leaf bool

	// Internal node fields.
	keys     []int
	children []*node

	// Leaf node fields.
	entries []entry
	next    *node
}

type BPlusTree struct {
	root *node
}
```

For an internal node:

```text
len(children) == len(keys) + 1
```

For a leaf node:

```text
entries are sorted by entry.key
next points to the next leaf in sorted order
```

The two fields `keys` and `entries` look redundant, but keeping them separate prevents a common mistake: treating internal keys as if they were actual records. They are not. Internal `keys` route. Leaf `entries` answer.

Takeaway: the code shape mirrors the concept shape. Internal pages have `keys + children`; leaf pages have `entries + next`.

---

## 7. Search Is Page Routing Plus Leaf Lookup

Search has two phases:

```text
1. Start at root and use separator keys to choose child pages.
2. Once you reach a leaf, binary search the leaf entries.
```

Example tree:

![Search routes through separators, then checks the leaf page](assets/b-plus-tree/04-search-walk.svg)

```text
                    [20 | 40]
                  /     |      \
                 /      |       \
 [3 | 7 | 12] -> [20 | 31] -> [40 | 44 | 51]
```

Search for `31`:

```text
root [20 | 40]
31 >= 20, move right
31 < 40, choose middle child

leaf [20 | 31]
find 31
return its value or TID
```

Search for `35`:

```text
root [20 | 40]
choose middle child

leaf [20 | 31]
35 is not present
return not found
```

Go:

```go
func (t *BPlusTree) Search(key int) (string, bool) {
	if t.root == nil {
		return "", false
	}

	cur := t.root
	for !cur.leaf {
		i := childIndexBinary(cur.keys, key)
		cur = cur.children[i]
	}

	i := sort.Search(len(cur.entries), func(i int) bool {
		return cur.entries[i].key >= key
	})
	if i < len(cur.entries) && cur.entries[i].key == key {
		return cur.entries[i].value, true
	}
	return "", false
}
```

Takeaway: the root-to-leaf walk costs one node visit per tree level. The leaf lookup costs a small in-page search. The expensive part in a storage engine is usually page access, so high fanout matters more than shaving a comparison inside a page.

---

## 8. Range Scan Uses Leaf Links

A BST range query often does an inorder traversal with pruning. A B+Tree range scan does something more direct:

![Range scan starts with one search, then follows leaf links](assets/b-plus-tree/05-range-scan-leaf-links.svg)

```text
1. Search for the first key >= low.
2. Walk forward inside the leaf.
3. Follow next leaf pointers until key > high.
```

```text
leaf chain

[3 | 7 | 12] -> [20 | 31] -> [40 | 44 | 51] -> [60 | 73]
                  ^
                  start here for range [25, 50]
```

The scan emits:

```text
31, 40, 44
```

Go:

```go
func (t *BPlusTree) Range(low, high int) []entry {
	if t.root == nil || low > high {
		return nil
	}

	cur := t.root
	for !cur.leaf {
		i := childIndexBinary(cur.keys, low)
		cur = cur.children[i]
	}

	var out []entry
	for cur != nil {
		for _, e := range cur.entries {
			if e.key < low {
				continue
			}
			if e.key > high {
				return out
			}
			out = append(out, e)
		}
		cur = cur.next
	}
	return out
}
```

Takeaway: search gets you to the first relevant leaf. Leaf links let the scan continue without climbing back through parents.

---

## 9. Insert Into A Non-Full Leaf

Insertion starts exactly like search: route to the leaf where the key belongs. If the leaf has space, insert the entry in sorted order.

![Insert into a non-full leaf keeps the leaf sorted and does not touch parents](assets/b-plus-tree/06-insert-leaf-local.svg)

Before inserting `12`:

```text
leaf: [3 | 20]
```

After:

```text
leaf: [3 | 12 | 20]
```

Since this note uses `maxKeys = 3`, that leaf still has legal capacity. Nothing propagates to the parent.

If the leaf were already full:

```text
before: [3 | 7 | 20]
insert: 12
after:  [3 | 7 | 12 | 20]
```

then the page would overflow and split. Before splitting, first make sure the local insertion rule is clear.

Go helper:

```go
func insertOrReplaceLeaf(l *node, key int, value string) {
	i := sort.Search(len(l.entries), func(i int) bool {
		return l.entries[i].key >= key
	})

	if i < len(l.entries) && l.entries[i].key == key {
		l.entries[i].value = value
		return
	}

	l.entries = append(l.entries, entry{})
	copy(l.entries[i+1:], l.entries[i:])
	l.entries[i] = entry{key: key, value: value}
}
```

Takeaway: insertion is not "append to a tree." It is "search to the only leaf whose range can contain the key, then insert in sorted order."

---

## 10. Leaf Split: The First Key Of The Right Leaf Goes Up

A leaf page overflows when it has more than `maxKeys` entries.

![Leaf split copies the first right-leaf key up as a separator](assets/b-plus-tree/07-leaf-split.svg)

With `maxKeys = 3`, inserting `12` created:

```text
overflow leaf: [3 | 7 | 12 | 20]
```

Split the entries into two leaves:

```text
left leaf:  [3 | 7]
right leaf: [12 | 20]
```

Then link the leaves:

```text
[3 | 7] -> [12 | 20]
```

The parent needs a separator that tells future searches when to go right. With this note's convention, the separator is the first key in the right leaf:

```text
separator promoted to parent: 12
```

The parent does not take ownership of the record `12`. The record remains in the right leaf. The parent receives a copy of `12` as a road sign.

```text
          [12]
         /    \
 [3 | 7] -> [12 | 20]
```

Go:

```go
type splitResult struct {
	sep   int
	right *node
	ok    bool
}

func splitLeaf(l *node) splitResult {
	mid := len(l.entries) / 2

	rightEntries := append([]entry(nil), l.entries[mid:]...)
	leftEntries := append([]entry(nil), l.entries[:mid]...)

	right := &node{
		leaf:    true,
		entries: rightEntries,
		next:    l.next,
	}
	l.entries = leftEntries
	l.next = right

	return splitResult{
		sep:   right.entries[0].key,
		right: right,
		ok:    true,
	}
}
```

Takeaway: a leaf split creates a new leaf, fixes the leaf chain, and sends one copied separator key upward. The data stays in leaves.

---

## 11. Parent Propagation Inserts Separator Plus Right Child

![Parent propagation inserts a separator and the new right child together](assets/b-plus-tree/08-parent-propagation.svg)

When a child splits, the parent receives exactly two things:

```text
separator key
pointer to new right child
```

Suppose the parent was:

```text
parent keys:      [30]
parent children:   C0   C1
```

Child `C0` splits and returns:

```text
sep = 12
right = C0b
```

The parent inserts both pieces immediately after the original child:

```text
parent keys:      [12 | 30]
parent children:   C0   C0b   C1
```

The separator key count and child pointer count must move together:

```text
len(children) == len(keys) + 1
```

Go:

```go
func insertIntoInternal(p *node, childIdx int, sep int, right *node) {
	p.keys = append(p.keys, 0)
	copy(p.keys[childIdx+1:], p.keys[childIdx:])
	p.keys[childIdx] = sep

	p.children = append(p.children, nil)
	copy(p.children[childIdx+2:], p.children[childIdx+1:])
	p.children[childIdx+1] = right
}
```

Takeaway: parent propagation is not vague bubbling. A split returns exactly two things, a separator and a right child pointer, and the parent inserts them as a pair.

---

## 12. Internal Split: Move The Middle Separator Up

Internal nodes can overflow too. If an internal node has too many separator keys, split it.

![Internal split moves the middle separator up and divides children around it](assets/b-plus-tree/09-internal-split.svg)

Overflow:

```text
keys:      [10 | 20 | 30 | 40]
children:   C0   C1   C2   C3   C4
```

Pick the middle separator, here `30`, and move it up to the parent:

```text
promote: 30
```

Left internal node:

```text
keys:      [10 | 20]
children:   C0   C1   C2
```

Right internal node:

```text
keys:      [40]
children:   C3   C4
```

Why does `30` disappear from the child level? Because internal separators are only routing boundaries. The parent now owns the boundary between the left and right internal nodes:

```text
              [30]
             /    \
     [10 | 20]    [40]
```

This is different from a leaf split. In a leaf split, the promoted separator is copied up and remains as a real key in the right leaf. In an internal split, the promoted separator moves up as a routing boundary.

Go:

```go
func splitInternal(n *node) splitResult {
	mid := len(n.keys) / 2
	sep := n.keys[mid]

	rightKeys := append([]int(nil), n.keys[mid+1:]...)
	rightChildren := append([]*node(nil), n.children[mid+1:]...)

	right := &node{
		leaf:     false,
		keys:     rightKeys,
		children: rightChildren,
	}

	n.keys = append([]int(nil), n.keys[:mid]...)
	n.children = append([]*node(nil), n.children[:mid+1]...)

	return splitResult{
		sep:   sep,
		right: right,
		ok:    true,
	}
}
```

Takeaway: leaf split copies the first right key upward because records stay in leaves. Internal split moves the middle separator upward because internal keys are only routing boundaries.

---

## 13. Full Insert Flow

![Insertion is a downward search plus upward overflow repair](assets/b-plus-tree/10-insert-flow-root-split.svg)

The recursive insertion contract is:

```text
insert(node, key, value) returns either:
- no split
- separator + new right child
```

That contract keeps the implementation small.

```go
func (t *BPlusTree) Insert(key int, value string) {
	if t.root == nil {
		t.root = &node{leaf: true}
	}

	oldRoot := t.root
	res := insert(oldRoot, key, value)
	if !res.ok {
		return
	}

	t.root = &node{
		leaf:     false,
		keys:     []int{res.sep},
		children: []*node{oldRoot, res.right},
	}
}

func insert(n *node, key int, value string) splitResult {
	if n.leaf {
		insertOrReplaceLeaf(n, key, value)
		if len(n.entries) <= maxKeys {
			return splitResult{}
		}
		return splitLeaf(n)
	}

	i := childIndexBinary(n.keys, key)
	res := insert(n.children[i], key, value)
	if !res.ok {
		return splitResult{}
	}

	insertIntoInternal(n, i, res.sep, res.right)
	if len(n.keys) <= maxKeys {
		return splitResult{}
	}
	return splitInternal(n)
}
```

Read it as a story:

```text
search down
insert in the leaf
if overflow, split and report upward
if parent overflows, split and report upward
if root overflows, create a new root
```

Takeaway: B+Tree insertion is local repair. A page overflows, splits, and returns one routing boundary upward. The whole tree is not rebuilt.

---

## 14. Root Split Is The Only Way Height Grows

If the root splits, there is no parent to receive the separator. So we create a new root.

Before root split:

```text
[3 | 7 | 12 | 20]
```

After splitting the leaf root:

```text
          [12]
         /    \
 [3 | 7] -> [12 | 20]
```

The tree height grew from 1 to 2.

Later, an internal root may split:

```text
old root overflow:

keys:      [10 | 20 | 30 | 40]
children:   A    B    C    D    E
```

After:

```text
               [30]
              /    \
      [10 | 20]    [40]
      /   |   \     /  \
     A    B    C   D    E
```

Takeaway: ordinary splits repair a node and notify its parent. Only a root split adds a new level to the tree.

---

## 15. Building The Example By Hand

Use `maxKeys = 3`. Insert:

```text
3, 7, 20, 12, 31, 40, 44, 51
```

![Building a small B+Tree by repeated leaf splits](assets/b-plus-tree/12-build-example-sequence.svg)

After `3, 7, 20`:

```text
[3 | 7 | 20]
```

Insert `12`, leaf overflows and splits:

```text
          [12]
         /    \
 [3 | 7] -> [12 | 20]
```

Insert `31`, then `40`:

```text
          [12 | 31]
         /    |     \
 [3 | 7] -> [12 | 20] -> [31 | 40]
```

Insert `44`:

```text
          [12 | 31]
         /    |     \
 [3 | 7] -> [12 | 20] -> [31 | 40 | 44]
```

Insert `51`, rightmost leaf overflows:

```text
right leaf before split:
[31 | 40 | 44 | 51]

left half:  [31 | 40]
right half: [44 | 51]
promote separator: 44
```

Parent receives `44`:

```text
             [12 | 31 | 44]
          /      |      |      \
[3 | 7] -> [12 | 20] -> [31 | 40] -> [44 | 51]
```

Now search for `40`:

```text
root [12 | 31 | 44]
40 >= 12
40 >= 31
40 < 44
choose child 2

leaf [31 | 40]
found 40
```

Takeaway: in this example, each leaf split promotes the first key in the new right leaf. That is why the root boundaries match the leaf ranges exactly.

---

## 16. What Duplicates Change

Real indexes often allow duplicate search keys, such as many rows with `status = "ACTIVE"`. A plain `key -> value` leaf entry is not enough unless the key is unique.

Common choices:

| Leaf representation | Meaning |
| --- | --- |
| `key -> []TID` | one key points to many row locations |
| `(key, primaryKey) -> TID` | make the index key unique by appending a tie-breaker |
| `key -> posting list page` | large duplicate sets spill elsewhere |

For DSA practice, it is fine to start with unique integer keys. But in interviews, say the assumption out loud:

```text
This implementation treats keys as unique and replaces the value on duplicate insert.
```

Takeaway: duplicates do not destroy the B+Tree shape. They change what a leaf entry stores and how equality is represented.

---

## 17. Complexity With The Right Variables

Let:

```text
N = number of entries
F = internal node fanout
L = max leaf entries per leaf
H = tree height
```

If nodes are kept reasonably full:

```text
H = O(log_F N)
```

Search:

```text
O(H * searchWithinPage)
```

With binary search inside each page:

```text
O(log_F N * log F)
```

For storage-engine reasoning, count page visits:

```text
O(log_F N) page reads
```

Range scan for `K` returned entries:

```text
O(log_F N + K / L) page visits
```

That formula explains the design:

```text
one root-to-leaf search, then sequential leaf pages
```

Takeaway: B+Trees are not faster because comparisons vanish. They are faster for storage-shaped workloads because each page visit eliminates a huge range, and range scans continue through linked leaves.

---

## 18. Common DSA And Interview Problems

B+Trees are less common on LeetCode than BSTs or tries, but they show up in system-heavy interviews and senior DSA rounds. The problem family is still clean if you vary one dimension at a time.

| Variation | Problem shape | Invariant being tested |
| --- | --- | --- |
| Lookup only | implement `Search(key)` | internal keys route, leaves answer |
| Ordered scan | implement `Range(low, high)` | leaves are sorted and linked |
| Insert without deletion | implement `Insert(key, value)` | split overflow pages and propagate separators |
| Validate | verify a B+Tree | child ranges, leaf depth, sorted leaves, parent separator correctness |
| Height math | estimate tree height from page size and key size | fanout drives `log_F N` |
| Bulk load | build from sorted entries | fill leaves, then build parent levels from first keys |
| Augmented tree | support kth or rank | store subtree counts in internal children |
| Duplicate keys | support non-unique index | leaf entry becomes list, composite key, or posting pointer |

The most valuable interview answer is not a huge implementation. It is the invariant:

```text
Every internal separator describes child ranges.
Every record lives in a leaf.
Every leaf is at the same depth.
Every split returns a separator and a right child to the parent.
```

Takeaway: if you can say these four lines and implement search, range, and insert from them, you understand B+Trees at the DSA level.

---

## 19. Validation Problem Sketch

A good staff-level DSA prompt is:

> Given a pointer to a B+Tree root, validate that it satisfies B+Tree invariants.

You need to check:

```text
keys sorted inside every node
internal child count = key count + 1
child key ranges match separators
all records appear only in leaves
all leaves have the same depth
leaf next pointers are globally sorted
non-root nodes satisfy minimum occupancy if the prompt requires it
```

The recursive shape passes a half-open key range downward:

```go
type bound struct {
	value int
	ok    bool
}

func inRange(key int, low, high bound) bool {
	if low.ok && key < low.value {
		return false
	}
	if high.ok && key >= high.value {
		return false
	}
	return true
}
```

For an internal node with separators `[10, 20, 30]`, the child ranges are:

```text
C0: inheritedLow <= key < 10
C1: 10 <= key < 20
C2: 20 <= key < 30
C3: 30 <= key < inheritedHigh
```

This problem is a good test because it reveals whether the candidate knows what separators mean. A memorized insertion algorithm will not save them if they cannot derive child ranges.

Takeaway: validation is search logic turned inside out. Instead of using separators to choose one child, you prove every child range matches its separators.

---

## 20. Bulk Loading From Sorted Entries

If entries arrive sorted, repeated insertion is not the only option. You can bulk load.

![Bulk loading builds the linked leaf layer first, then parent separator levels](assets/b-plus-tree/11-bulk-load.svg)

Given:

```text
1, 2, 3, 4, 5, 6, 7, 8, 9
```

Build leaves first:

```text
[1 | 2 | 3] -> [4 | 5 | 6] -> [7 | 8 | 9]
```

Then build the parent from the first key of each leaf after the first:

```text
          [4 | 7]
        /    |    \
[1|2|3] -> [4|5|6] -> [7|8|9]
```

This is the same separator rule used in leaf split:

```text
separator = first key of right child
```

Takeaway: bulk loading is not a new tree idea. It builds the leaf layer directly, then creates parent separators from child boundaries.

---

## 21. What This Note Deliberately Leaves Out

Deletion is the natural next topic, but it adds redistribution, merge, and parent separator repair. Those are useful, but they distract from the core confusion this note fixes.

Concurrency, latching, WAL, buffer pools, page formats, compression, prefix truncation, MVCC visibility, and crash recovery are storage-engine topics. They use B+Trees, but they are not B+Tree DSA fundamentals.

Final takeaway: learn the page shape, separator semantics, leaf links, and split propagation first. Everything else is a production complication layered on top.
