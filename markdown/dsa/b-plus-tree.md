# B+Tree: DSA first, database index second

Audience: senior and staff interviews  
Language: Go 1.22+  
Goal: learn the B+Tree as an ordered-map data structure first, then map the same structure to database indexes.

This note has two halves.

Part 1 is the DSA version: small node capacity, Go pointers, unique integer keys, and LeetCode-style operations.

Part 2 is the database version: page ids, buffer pools, row locators, clustered vs secondary indexes, write-ahead logging, latching, MVCC, and production range scans.

The important discipline is to not mix these too early. If the DSA model is unclear, database page details become noise. If the database model is ignored, the usual `O(log n)` answer misses why B+Trees matter in storage engines.

---

## Part 1: DSA beats

### DSA beat 1 - ordered-map shape

Use this problem framing:

> Implement an ordered map that supports `Search(key)`, `Insert(key, value)`, and `Range(low, high)`.

A B+Tree is a wide balanced tree for this ordered-map problem.

```text
internal nodes: sorted separator keys + child pointers
leaf nodes:     sorted key/value entries + next leaf pointer
```

![DSA B+Tree shape with internal separators, leaf entries, and linked leaves](assets/b-plus-tree/dsa-01-node-shape.svg)

The "plus" in B+Tree means the returned entries live in the leaf layer. Internal keys route the search; they are not the map entries returned by `Search`.

For a map, a leaf contains key/value entries:

```text
[ 3 -> "a" | 7 -> "b" | 12 -> "c" ] -> next leaf
```

For a sorted set, the value can be omitted:

```text
[ 3 | 7 | 12 ] -> next leaf
```

For this DSA half, assume unique integer keys. Duplicate insert replaces the old value.

---

### DSA beat 2 - node struct and local invariants

Use a tiny capacity while learning. The rules are the same as a larger B+Tree, but splits are easier to see.

```go
const maxKeys = 3 // small interview capacity, not a database page size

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

The local invariants:

```text
internal node:
  keys are sorted
  len(children) == len(keys) + 1

leaf node:
  entries are sorted by entry.key
  next points to the next leaf in sorted order

whole tree:
  all leaves are at the same depth
```

Keeping `keys` and `entries` separate is deliberate. Internal `keys` are separators. Leaf `entries` are data returned to the caller.

---

### DSA beat 3 - separator keys and child selection

This note uses the common convention:

```text
keys[i] is the first key that can appear in children[i+1]
```

For:

```text
keys:      [10 | 20 | 30]
children:   C0   C1   C2   C3
```

the child ranges are:

```text
C0: key < 10
C1: 10 <= key < 20
C2: 20 <= key < 30
C3: 30 <= key
```

![Separator keys define half-open child ranges](assets/b-plus-tree/dsa-02-separator-search.svg)

To choose a child, find the first separator greater than the search key. Its index is the child index. If no separator is greater, choose the last child.

Go's `sort.Search(n, f)` does a binary search over indexes `0..n-1`. It returns the smallest index `i` where `f(i)` is true. If no index satisfies `f`, it returns `n`.

For `key = 21`:

```text
separators = [10 | 20 | 30]
f(i) = key < separators[i]

i=0: 21 < 10 is false
i=1: 21 < 20 is false
i=2: 21 < 30 is true

sort.Search returns 2, so choose children[2].
```

The predicate must be monotonic: false, false, then true. Sorted separators give that property.

```go
import "sort"

func childIndex(seps []int, key int) int {
	return sort.Search(len(seps), func(i int) bool {
		return key < seps[i]
	})
}
```

If the key is `35`, the predicate is false for every separator. `sort.Search` returns `3`, so the search chooses `children[3]`.

---

### DSA beat 4 - lookup

Lookup is separator routing followed by a leaf search.

```text
1. Start at root.
2. While the current node is internal, use separator keys to choose one child.
3. In the leaf, binary search entries by key.
```

Example:

```text
                    [20 | 40]
                  /     |      \
 [3 | 7 | 12] -> [20 | 31] -> [40 | 44 | 51]
```

Search for `31`:

```text
root [20 | 40] chooses the middle child
leaf [20 | 31] contains 31
```

Search for `35`:

```text
root [20 | 40] chooses the middle child
leaf [20 | 31] does not contain 35
```

```go
func (t *BPlusTree) Search(key int) (string, bool) {
	if t.root == nil {
		return "", false
	}

	cur := t.root
	for !cur.leaf {
		i := childIndex(cur.keys, key)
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

The invariant doing the work is the half-open child range. Once the root chooses the middle child for `35`, no other leaf can contain `35`.

---

### DSA beat 5 - range scan

The leaf `next` pointer is what turns lookup into an ordered scan.

```text
1. Search for the first leaf that may contain low.
2. Emit entries inside that leaf.
3. Follow next leaves until key > high.
```

![Range scan searches once, then follows leaf links](assets/b-plus-tree/dsa-03-range-scan.svg)

For range `[25, 50]`:

```text
[3 | 7 | 12] -> [20 | 31] -> [40 | 44 | 51] -> [60 | 73]
                  ^
                  first relevant leaf

output: 31, 40, 44
```

```go
func (t *BPlusTree) Range(low, high int) []entry {
	if t.root == nil || low > high {
		return nil
	}

	cur := t.root
	for !cur.leaf {
		i := childIndex(cur.keys, low)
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

A BST range query has to do an in-order traversal with pruning. A B+Tree range query searches once, then walks the sorted leaf layer.

---

### DSA beat 6 - insert into a non-full leaf

Insert starts the same way as search: route to the only leaf whose range can contain the key.

If that leaf has space, insert the entry in sorted order:

```text
before: [3 | 20]
insert: 12
after:  [3 | 12 | 20]
```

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

At this point nothing touches the parent. Parent repair only starts when a node overflows.

---

### DSA beat 7 - leaf split and parent update

With `maxKeys = 3`, this leaf overflows after inserting `12`:

```text
[3 | 7 | 12 | 20]
```

Split it into two leaves:

```text
left:  [3 | 7]
right: [12 | 20]
```

The parent needs a separator for the new right leaf. Under this note's convention, use the first key in the right leaf:

```text
separator = 12
```

![Leaf split copies the first right-leaf key into the parent](assets/b-plus-tree/dsa-04-insert-split.svg)

The entry `12 -> value` stays in the right leaf. The parent receives a copy of `12` as a routing boundary.

```go
type splitResult struct {
	sep   int
	right *node
	ok    bool
}

func splitLeaf(l *node) splitResult {
	mid := len(l.entries) / 2

	right := &node{
		leaf:    true,
		entries: append([]entry(nil), l.entries[mid:]...),
		next:    l.next,
	}
	l.entries = append([]entry(nil), l.entries[:mid]...)
	l.next = right

	return splitResult{
		sep:   right.entries[0].key,
		right: right,
		ok:    true,
	}
}
```

When a child splits, the parent receives exactly two values:

```text
sep
right child pointer
```

The parent inserts them beside the original child:

```text
before:
keys:      [30]
children:   C0   C1

C0 splits into C0 and C0b, sep = 12

after:
keys:      [12 | 30]
children:   C0   C0b   C1
```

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

The key and child slices must move together. Otherwise the node stops being a valid routing table.

---

### DSA beat 8 - internal split and root growth

An internal split is different from a leaf split.

Overflow:

```text
keys:      [10 | 20 | 30 | 40]
children:   C0   C1   C2   C3   C4
```

Move the middle separator up:

```text
promote: 30
```

Split the remaining keys and children:

```text
left:
keys:      [10 | 20]
children:   C0   C1   C2

right:
keys:      [40]
children:   C3   C4
```

Why does `30` disappear from the child level? Because it was only a routing boundary. After the split, the parent owns the boundary between the left and right internal nodes.

```go
func splitInternal(n *node) splitResult {
	mid := len(n.keys) / 2
	sep := n.keys[mid]

	right := &node{
		leaf:     false,
		keys:     append([]int(nil), n.keys[mid+1:]...),
		children: append([]*node(nil), n.children[mid+1:]...),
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

Full insert uses one recursive contract:

```text
insert(node, key, value) returns:
  no split
  or
  separator + new right child
```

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

	i := childIndex(n.keys, key)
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

Only a root split increases height. Non-root splits are absorbed by an existing parent.

---

### DSA beat 9 - complexity and interview variants

Use:

```text
N = number of entries
F = internal fanout
L = leaf capacity
H = tree height
```

If nodes stay reasonably full:

```text
H = O(log_F N)
```

Search with binary search inside each node:

```text
O(log_F N * log F)
```

Range scan returning `K` entries:

```text
O(log_F N + K/L) node visits
```

Interview variants that naturally build from the same implementation:

| Prompt | What changes |
| --- | --- |
| Validate a B+Tree | recursively check child ranges, sorted leaves, leaf depth, and `next` order |
| Support duplicate keys | leaf entry becomes `key -> []value`, `(key, tieBreaker) -> value`, or a posting list |
| Bulk load sorted data | build leaves first, then parent levels from first keys of right children |
| Support rank / kth key | store subtree counts in internal children |
| Add delete | handle underflow with redistribution, merge, and parent separator repair |

The DSA answer should be able to state the invariant without code:

```text
Internal keys define child ranges.
Leaves store the returned entries.
All leaves have the same depth.
Leaf links support ordered scans.
Splits return a separator and a new right child upward.
```

---

## Part 2: database index mapping

### Database beat 1 - node becomes page

In a database engine, a B+Tree node is usually a fixed-size page. Common sizes are 4 KB, 8 KB, or 16 KB. The exact size is engine-specific, but the shape is stable.

The DSA version follows Go pointers:

```go
type node struct {
	keys     []int
	children []*node
	entries  []entry
	next     *node
}
```

The storage-engine version follows page ids:

```go
type PageID uint64

type internalPage struct {
	id PageID

	// Logically arrays. Physically these are encoded bytes plus a slot directory.
	separators [][]byte
	children   []PageID
}

type leafPage struct {
	id      PageID
	entries []indexEntry
	next    PageID
}
```

![DSA pointers become database page ids loaded through a buffer pool](assets/b-plus-tree/db-01-page-vs-node.svg)

A real page is not a Go struct laid out as slices. It is usually a byte array with:

```text
page header
slot directory
encoded keys and payloads
free space
right-sibling pointer or next-leaf pointer
page LSN / checksum / flags, depending on engine
```

The buffer pool turns a `PageID` into an in-memory frame:

```go
type BufferPool interface {
	FetchPage(id PageID) (*PageFrame, error)
	MarkDirty(id PageID)
	UnpinPage(id PageID)
}
```

That is the first production translation:

```text
DSA child pointer -> database child page id
DSA node access   -> buffer-pool page fetch
DSA node mutation -> dirty page plus logging
```

---

### Database beat 2 - what a leaf stores

A DSA leaf stores whatever the map returns:

```go
type entry struct {
	key   int
	value string
}
```

A database leaf stores an index key plus an engine-specific payload.

![Leaf payloads differ by index type](assets/b-plus-tree/db-02-leaf-payloads.svg)

One useful abstraction:

```go
type RowID struct {
	page PageID
	slot uint16
}

type PrimaryKey []byte

type IndexPayloadKind int

const (
	PayloadRowID IndexPayloadKind = iota
	PayloadPrimaryKey
	PayloadIncludedColumns
	PayloadRow
)

type IndexPayload struct {
	kind       IndexPayloadKind
	rowID      RowID
	primaryKey PrimaryKey
	included   [][]byte
	rowBytes   []byte
}

type indexEntry struct {
	key     []byte
	payload IndexPayload
}
```

Common leaf shapes:

| Index type | Leaf entry |
| --- | --- |
| DSA map | `key -> value` |
| Heap-table secondary index | `secondary key -> row id / tuple id` |
| Clustered primary index | `primary key -> row data` or row-location payload |
| Secondary index on clustered table | `secondary key -> primary key` |
| Covering secondary index | `secondary key -> row locator + included columns` |
| Non-unique index | `(indexed key, tie breaker) -> locator` or `key -> posting list` |

So a database leaf is not "keys only." It stores enough payload to either answer the query directly or locate the base row.

Examples:

```text
users(id primary key, email, status)

primary clustered index on id:
  id -> full row or row payload

secondary index on email:
  email -> id

covering index on (status, created_at) include (email):
  (status, created_at, id) -> email
```

The appended primary key or row id is also a tie breaker. It makes duplicate secondary keys physically sortable.

---

### Database beat 3 - fanout and page reads

The reason B+Trees dominate storage indexes is page fanout.

Suppose an internal page is 16 KB. After header and slot overhead, assume one routing entry costs about 32 bytes.

```text
16 KB / 32 bytes ~= 512 child references
```

The exact number varies, but the point is that fanout is hundreds, not two.

```text
height 1: root only
height 2: root -> leaves
height 3: root -> internal -> leaves
height 4: root -> internal -> internal -> leaves
```

With fanout around 256, height 4 can cover a very large index.

```text
256^3 leaf pages = 16,777,216 leaf pages
```

If each leaf page holds 100 records, that is over a billion entries before needing another level. Real numbers depend on key size, payload size, compression, fill factor, and page format.

For production reasoning, count page accesses:

```text
point lookup: O(log_F N) page reads
range scan:   O(log_F N + scanned leaf pages)
```

CPU comparisons still exist, but the critical cost is usually cache misses, page reads, decompression, visibility checks, or remote storage latency.

---

### Database beat 4 - production range scans

The DSA range scan maps directly to database ordered scans:

```text
seek to first key >= low
scan leaf entries
follow next leaf pages
stop after high
```

Database engines add details:

| Detail | Production reason |
| --- | --- |
| Composite key order | `(tenant_id, created_at)` supports a tenant-bounded time scan; `(created_at, tenant_id)` supports a global time scan |
| Covering index | query can be answered from the leaf without fetching the base row |
| Prefetch / readahead | sequential leaf scans can request upcoming pages early |
| Predicate pushdown | scan can skip entries that fail residual predicates |
| Visibility check | MVCC may hide an entry from the current transaction |
| Locking / isolation | scans may take locks, predicate locks, or use snapshots depending on engine |

Composite-key order matters more than the word "B+Tree":

```text
index: (tenant_id, created_at)

good:
  WHERE tenant_id = 42 AND created_at BETWEEN t1 AND t2

weak:
  WHERE created_at BETWEEN t1 AND t2
```

The second query does not bind the leading key. It may need a much wider scan.

---

### Database beat 5 - writes, latches, and WAL

The DSA insert mutates in-memory nodes. A storage engine insert mutates pages under concurrency and crash-recovery rules.

![Production B+Tree operations coordinate buffer pool, latches, WAL, and page splits](assets/b-plus-tree/db-03-production-read-write.svg)

A simplified production insert:

```text
1. Traverse root to target leaf through the buffer pool.
2. Latch pages while reading or modifying them.
3. Insert entry into the leaf if space exists.
4. If the leaf is full, split it and install a separator in the parent.
5. Write WAL records before dirty pages can be flushed.
6. Unpin pages so the buffer pool can evict them later.
```

The exact latch protocol depends on the engine. A common goal is to avoid holding the whole path exclusively unless a split may propagate.

Production split concerns:

| Concern | Why it matters |
| --- | --- |
| Parent update | the new right page must become reachable from the root |
| Sibling link | range scans need a correct next-leaf chain |
| WAL ordering | recovery must replay or undo changes safely |
| Page LSN | page state must correspond to durable log state |
| Concurrent readers | readers must not see an impossible tree shape |
| Fill factor | pages may be left partly empty to reduce immediate resplits |

The DSA algorithm still describes the logical change:

```text
split page
copy or move separator
attach right sibling
repair parent
```

The production system defines how to make that change atomic, durable, and concurrent.

---

### Database beat 6 - deletes, MVCC, and cleanup

Deletion is harder than insertion in production because removing an index entry may not mean the row is immediately gone.

Important cases:

| Topic | What changes |
| --- | --- |
| Logical delete | an entry may remain until no active transaction can see it |
| MVCC | index lookup may find a row version invisible to the current snapshot |
| Vacuum / purge | background cleanup removes obsolete index entries or row versions |
| Underflow | engines may merge pages, redistribute entries, or defer cleanup |
| Ghost records | some systems mark entries deleted before physically removing them |
| Long range scans | page splits and deletes must preserve scan correctness |

The DSA delete algorithm usually says:

```text
remove entry
if page underflows, borrow from sibling or merge
repair parent separator
```

Production engines may delay the physical merge to avoid expensive page churn. Correctness and throughput often matter more than keeping every page minimally full at all times.

---

### Database beat 7 - what to say in a staff-level interview

For a DSA interview:

```text
I will model a B+Tree as an ordered map. Internal nodes hold sorted separator keys and child pointers. Leaves hold sorted key/value entries and a next pointer. Search routes to one leaf. Range scan searches once and follows leaf links. Insert modifies one leaf, then splits and propagates a separator upward if a node overflows.
```

For a database-index follow-up:

```text
The same logical tree is stored as fixed-size pages. Internal pages store separator keys and child page ids. Leaf pages store index entries; the payload depends on the index type, such as row id, primary key, included columns, or row payload for clustered storage. The buffer pool resolves page ids to memory frames. Writes require latching and WAL. MVCC, visibility checks, fill factor, compression, and cleanup policy are production concerns layered on top of the same B+Tree invariants.
```

The separation is the main signal:

```text
DSA:        prove the invariant and implement the operations.
Production: preserve the invariant across pages, crashes, and concurrent transactions.
```
