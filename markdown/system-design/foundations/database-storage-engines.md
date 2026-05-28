# Database Storage Engines — A Staff-Level Deep Dive

> What actually happens when you run `SELECT * FROM users WHERE id = 42`? Where does the row live on disk? Why does `INSERT` to a B-tree get slower as the table grows, and why doesn't RocksDB have that problem? What is a page, an SSTable, a memtable, a WAL, and an MVCC tuple — and how do they cooperate so a 3 TB database survives a power loss?
>
> This note is the long, linear answer. Read sections 1–4 to internalize the disk reality, sections 5–10 for B-Tree vs LSM intuition, sections 11–14 for the end-to-end read/write/update paths, and sections 15–18 as your interview drill kit.

---

## Table of Contents

1. The Question — what happens on `SELECT *`?
2. The Storage Hierarchy — why disk shape decides everything
3. The Page — the unit of storage
4. Heap Files — how a table actually lives on disk
5. The Index Problem — why we invented B-Trees
6. B+Trees Deep Dive — structure, search, split, merge
7. The B+Tree Write Problem — random I/O, WAL, buffer pool
8. LSM Trees — trading reads for sequential writes
9. SSTables — sorted, immutable, indexed, bloomed
10. Compaction Strategies — leveled, tiered, universal
11. B-Tree vs LSM — amplification, when to pick which
12. The Write Path — `INSERT` end-to-end
13. The Read Path — `SELECT` end-to-end
14. `UPDATE` and `DELETE` — MVCC, version chains, tombstones
15. Crash Recovery — WAL, ARIES, checkpoints, group commit
16. Real Engines — PostgreSQL, InnoDB, RocksDB, Cassandra
17. Decision Framework — picking a storage engine
18. Interview Drills

---

## 1. The Question — What Happens On `SELECT * FROM users WHERE id = 42`?

Start with a concrete moment. Your application calls:

```sql
SELECT * FROM users WHERE id = 42;
```

The TCP socket carries those 38 bytes to the database server. Roughly 200 microseconds later, a row comes back. What just happened?

The query passed through eight distinct layers, each with its own data structures and its own failure modes:

![Database layers](./assets/database-storage-engines/01-database-layers.svg)

| Layer | Job | Time spent (typical) |
|---|---|---|
| **Network / wire protocol** | Read bytes from socket, parse PG/MySQL/binary protocol frame. | ~30 µs |
| **Parser** | Turn SQL string into an Abstract Syntax Tree (AST). | ~5 µs |
| **Analyzer / binder** | Resolve `users`, `id` to real table OIDs and column types; check permissions. | ~10 µs |
| **Planner / optimizer** | Pick an access path (`Index Scan on users_pkey`), estimate cost from statistics. | ~20 µs |
| **Executor** | Walk the chosen plan: open the index, call `index_fetch(42)`. | ~5 µs |
| **Access method** | The B-Tree code: traverse root → branch → leaf, return a Tuple ID. | ~20 µs |
| **Buffer manager** | Map page number to an in-memory page; pin it, latch it. | ~5 µs (hit) / ~100 µs (miss → SSD) |
| **Storage / OS** | If buffer miss: `pread(fd, buf, 8192, offset)` to the file. | ~100 µs (NVMe) / ~10 ms (HDD) |

The bottom three layers — access method, buffer manager, storage — are **the storage engine**. That is the topic of this note. Everything above is the query engine, which is a different (and largely independent) discipline.

> Mental model. The query engine asks "what rows do I want?" The storage engine answers "here are those bytes, fast and durable." A database is glued together at the interface between them: the access method API (`open_scan`, `fetch_by_tid`, `insert_tuple`, `update_tuple`, `delete_tuple`).

---

## 2. The Storage Hierarchy — Why Disk Shape Decides Everything

Every storage-engine design decision falls out of one brutal fact: **memory is fast and small; disk is slow and large; the gap is six orders of magnitude.**

![Storage hierarchy and latency](./assets/database-storage-engines/02-storage-hierarchy.svg)

| Tier | Typical latency | Typical bandwidth | Size | Cost / GB |
|---|---|---|---|---|
| CPU register | 0.3 ns | — | bytes | — |
| L1 cache | 1 ns | ~1 TB/s | 32 KB | — |
| L2 cache | 4 ns | ~500 GB/s | 1 MB | — |
| L3 cache | 12 ns | ~250 GB/s | 32 MB | — |
| DRAM | 100 ns | ~50 GB/s | 256 GB | ~$3 |
| NVMe SSD (random) | 100 µs | 3–7 GB/s | 8 TB | ~$0.08 |
| SATA SSD (random) | 200 µs | 0.5 GB/s | 4 TB | ~$0.05 |
| HDD (random) | 5–10 ms | 0.2 GB/s seq | 20 TB | ~$0.015 |
| Cloud object store | 50–100 ms | varies | exabytes | ~$0.02 |

Three consequences shape the entire field:

1. **DRAM → SSD is ~1000× slower.** A single random read on SSD costs as much as 1000 CPU operations. Reads that miss the buffer pool dominate query time.
2. **Sequential I/O is 10–100× faster than random I/O.** Even on NVMe, sustained sequential throughput is several GB/s, while 4 KB random reads max out at ~1 GB/s. On HDDs the gap is 100×. **Designs that turn random writes into sequential writes win.** That single sentence is the entire intuition behind LSM trees.
3. **The unit of I/O is the page, not the byte.** The OS reads a 4 KB block at a time. The database stacks its own 8 KB or 16 KB pages on top. Touching one byte costs the same as touching the whole page — so **pack pages densely**.

> Staff note. When NVMe arrived, the rule "random I/O is poison" weakened — random reads on NVMe are 100× faster than HDD random reads. But for **writes** the SSD still has to erase a whole erase block before re-writing, and the FTL (flash translation layer) does its own log-structured magic underneath. Sequential writes still win, just less dramatically than on spinning disks. This is why LSM remains popular even on NVMe.

---

## 3. The Page — The Unit Of Storage

A page is a fixed-size block of bytes, the smallest unit the database reads or writes. PostgreSQL uses 8 KB. InnoDB uses 16 KB. SQL Server uses 8 KB. RocksDB block size defaults to 4 KB. The OS uses 4 KB.

Why fixed-size? Because the file becomes an array indexed by page number: page `n` lives at byte offset `n × PAGE_SIZE`. Mapping a logical page number to a disk offset becomes a multiplication. That arithmetic is the bedrock of every storage engine.

A page has internal structure too. The standard layout — used by PostgreSQL, Oracle, SQL Server — is the **slotted page**:

![Slotted page layout](./assets/database-storage-engines/03-slotted-page.svg)

| Region | Bytes | Purpose |
|---|---|---|
| **Page header** | 24 | LSN (log sequence number for recovery), checksum, free-space pointers, flags. |
| **Slot array** | grows ↓ | Fixed-size entries `{offset, length, flags}` indexed by slot number. |
| **Free space** | shrinks | The gap between slot array (growing down) and tuple data (growing up). |
| **Tuple data** | grows ↑ | Variable-length rows packed from the end of the page. |
| **Special** | 0–N | Per-access-method footer (e.g., B-Tree leaf siblings live here). |

Three properties matter:

- **Tuple ID (TID) = `(page_no, slot_no)`.** Every row in PostgreSQL has a `ctid` you can `SELECT`. Indexes point at TIDs, not at byte offsets. That indirection means a tuple can be moved within a page without rewriting every index — the slot array entry just updates its offset.
- **Variable-length rows.** Slots let you pack rows of different sizes without external fragmentation.
- **Free-space tracking.** The header tells the access method whether a new row fits. If not, allocate a new page.

> Why not a simple "row 1, row 2, row 3, …" layout? Because variable-length rows would force every insert to either find a perfectly sized hole or grow the file. Slotted pages give you O(1) lookup by TID and O(1) deletion (mark slot as dead) at the cost of one level of indirection.

Make that concrete. Suppose an index leaf contains:

```text
order_id = 101 -> TID(page 87, slot 1)
```

Page 87's slot array says:

```text
slot 1 -> byte offset 7420, length 96
```

The index does **not** know about byte offset `7420`. It knows only `(87, 1)`. If the page
is compacted and the tuple bytes move from offset `7420` to `7350`, slot 1 simply changes
its stored offset:

```text
slot 1 -> byte offset 7350, length 96
```

The index entry remains valid because `(page 87, slot 1)` still locates the row. That is
the point of the slot array.

![Tuple ID stability and update cases inside a slotted page](./assets/database-storage-engines/03b-tid-slot-update-cases.svg)

The slot array is not a tiny row catalog. It does not know `customer_id = 7` or
`status = 'paid'`. It stores offsets and lengths. To read a value, the engine follows the
locator to a page and slot, follows the slot to tuple bytes, then decodes those bytes using
the table schema.

![A TID reaches a slot, the slot reaches tuple bytes, and the schema decoder extracts column values](./assets/database-storage-engines/03c-tid-slot-tuple-decode.svg)

That distinction matters when a new index is built later. The build is a table scan over
heap pages: for each live slot, the engine already knows the `TID(page, slot)`, reads the
tuple bytes behind that slot, decodes the indexed column, then emits an index entry such
as `customer_id = 7 -> TID(page 87, slot 1)`.

Now the part that is easy to get wrong: this does **not** mean indexes survive every
update untouched. The slot array hides byte-offset movement inside a page. It does not
hide a changed indexed value, a changed value copied into a covering index, or a new row
version that cannot stay in the same-page HOT chain.

So read the cases this way:

| Event | Does the slot number change? | Do indexes need a new locator? |
|---|---:|---:|
| Page compaction moves tuple bytes within the same page | No. The same slot now points at a new byte offset. | No. `(page, slot)` is stable. |
| Updating a non-indexed column and the new version fits on the same page (PostgreSQL HOT update) | The new version gets another slot on the same page, but existing index entries can still point at the old root slot and follow the HOT chain. | No new index entry. |
| Updating an indexed column | The indexed value changed. | Yes. The index must represent the new value. |
| Updating an `INCLUDE` payload column | The searchable key may not change, but the copied payload value in the index leaf changed. | Yes for that covering index; it is no longer a heap-only update. |
| New version does not fit on the same page | The new row version lands on another page or slot. | Often yes; HOT cannot preserve a same-page chain. |
| `VACUUM` removes dead tuple bytes and compacts the page | Live tuple bytes may move, slot offsets change. | No for surviving TIDs; the slot numbers stay stable. |
| Table rewrite, some schema rewrites, `VACUUM FULL`, or `CLUSTER` | Yes. Rows are physically rewritten into new pages and slots. | Yes. Indexes are rebuilt or updated with new locators. |

The rule is: **indexes store logical tuple locators, not byte offsets.** Byte movement
inside a page is hidden by the slot array. But a new row version, an indexed value change,
a copied index payload change, or a table rewrite can still require index maintenance.

So far we have one page. A table is millions of them — and they aren't sorted. How do we find anything?

---

## 4. Heap Files — How A Table Actually Lives On Disk

A table in PostgreSQL is, at the file system, just an array of pages stored across one or more files. This is called a **heap file** (heap because tuples are *not* stored in any sorted order — they go wherever there's free space):

![Heap file layout](./assets/database-storage-engines/04-heap-file.svg)

```
/var/lib/postgresql/16/main/base/16384/16407
  ├─ page 0  ┐
  ├─ page 1  │   each page is 8192 bytes
  ├─ page 2  │   the file is the table
  ├─ page 3  │   nth tuple lives at (n div tuples_per_page, n mod tuples_per_page)
  …          │
  └─ page N  ┘
```

Two side files come along for the ride in PostgreSQL:

| File | Purpose |
|---|---|
| `16407` (the heap) | The tuples. |
| `16407_vm` | **Visibility map.** One bit per page: "all tuples on this page are visible to all current transactions." Lets index-only scans skip the heap entirely. |
| `16407_fsm` | **Free-space map.** A tree of summaries telling the inserter "page 1842 has 423 bytes free, go there." Without it, every insert would have to scan the whole file. |

Heap insert algorithm:

```
1. ask FSM for a page with enough free space
2. read that page into the buffer pool (or use a cached one)
3. find the first dead slot, or grow the slot array
4. write the tuple bytes into the free area
5. update slot array; update page header free-space pointer
6. mark page dirty; write WAL record describing the insert
7. eventually flush dirty page to disk
```

That's it for the table itself. A heap can store rows, even without a declared primary
key. But to *find* rows by a searched value without scanning every page, we need an
**index**.

---

## 5. The Index Problem — Why We Invented B-Trees

The job of an index: given a key, return a TID (or set of TIDs) in O(log n) time, on disk.

Naive options:

| Structure | Lookup | Range | Insert | Why it fails |
|---|---|---|---|---|
| Unsorted array | O(n) | O(n) | O(1) | Lookups linear. |
| Sorted array | O(log n) | O(log n + k) | O(n) | Insert rewrites the array. |
| Linked list | O(n) | O(n) | O(1) | Lookups linear. |
| In-memory BST / red-black | O(log n) | O(log n + k) | O(log n) | One pointer per node → ~8 bytes data + 24 bytes pointers, terrible cache behavior, but worse: each step is a different page on disk, so log₂(1B) ≈ 30 random reads. |
| Hash table | O(1) | **No range** | O(1) | No `ORDER BY`, no `>=`, no prefix. |
| **B+Tree** | **O(log_B n)** | **O(log_B n + k)** | **O(log_B n)** | Wins. |

The key insight: **on disk, the cost is the number of pages touched, not the number of comparisons.** A binary search tree wastes a whole page per node (one key, two pointers). A B-Tree packs hundreds of keys per page, so each step descends past hundreds of keys instead of one. Tree height collapses.

With a fanout `B = 200`:

| Rows | BST height (log₂) | B-Tree height (log₂₀₀) |
|---|---|---|
| 1 K | 10 | 2 |
| 1 M | 20 | 3 |
| 1 B | 30 | 4 |
| 1 T | 40 | 5 |

A billion-row B-Tree is **four random reads deep**. With the top two levels almost always cached, you do **two real disk reads** to find any row. That is why B-Trees rule transactional databases.

---

## 6. B+Tree Deep Dive — Structure, Search, Split, Merge

A **B+Tree** is a B-Tree where:

- All values live in the **leaves**. Internal nodes are pure routers — they hold separator keys and child pointers only.
- Leaves are **linked horizontally**. A range scan is "find the start leaf, then follow leaf pointers."

This is what makes B+Trees (not plain B-Trees) the standard. The next diagram shows the structure for a tree storing integer keys with fanout 4 (in reality 100–500):

![B+Tree structure and search](./assets/database-storage-engines/05-btree-search.svg)

### 6.1 Search

```
search(tree, key):
    node = tree.root
    while node is internal:
        i = binary_search(node.keys, key)   # find first key > target
        node = node.children[i]
    return binary_search(node.keys, key)    # leaf: exact match
```

Each step reads one page. Tree height ≤ 4 for any realistic table → ≤ 4 random reads, with the top 2–3 levels cached in the buffer pool. Practical cost: **1–2 real I/Os per lookup.**

### 6.2 Insert and the split

Inserts go to the correct leaf. If the leaf has room, write the entry and you're done. If it's full:

![B+Tree split on insert](./assets/database-storage-engines/06-btree-split.svg)

**Split algorithm:**

```
1. allocate a new leaf page R
2. move the upper half of L's entries to R
3. set L.next = R; R.next = L.old_next
4. promote R's smallest key K to the parent as a separator
5. if the parent is now full, split it too (recurse upward)
6. if the root splits, create a new root with two children → tree grows one level
```

Two invariants always hold:

- **Every leaf is at the same depth.** The tree only grows at the root.
- **Every node except the root is at least half full.** This bounds height to `log_(B/2) n` and prevents pathological under-fill.

### 6.3 Delete and the merge

Symmetric. If a node falls below half-full, either borrow an entry from a sibling (redistribute) or merge with a sibling (and demote the separator key from the parent). Real engines often skip the merge — they let leaves get sparse and rely on a background reorg (PostgreSQL's `VACUUM FULL`, MySQL's `OPTIMIZE TABLE`) rather than re-balancing on every delete.

### 6.4 Why high fanout matters

Each internal-node page holds `(PAGE_SIZE - header) / (key_size + pointer_size)` entries. With 8 KB pages, 8-byte keys, and 8-byte pointers, that's about 500. **The tree fits more keys per page than the average laptop has files in `/`.** That's why three levels reach a billion rows.

> Variable-length keys (e.g., `VARCHAR`) reduce fanout, which is why surrogate integer primary keys are usually faster to index than UUID strings. UUIDs as text are particularly bad: 36 bytes per key vs 8 bytes — fanout drops 4×, and they're random (no locality), so every insert lands on a different leaf and pollutes the buffer pool. (UUIDs as binary `uuid` are 16 bytes and still random; v7 UUIDs with time prefix recover locality.)

---

## 7. The B+Tree Write Problem — Random I/O, WAL, Buffer Pool

A B+Tree is a thing of beauty for reads. Writes have a problem.

Imagine a table indexed by `email`. Emails are essentially random strings. Every insert lands on a different leaf page. With 100 M rows, the leaf level alone is hundreds of GB — far larger than the buffer pool. **Each insert dirties a random page that probably isn't in memory:**

```
INSERT (alice@…, …)  → leaf page 84,239   ← random read, then write
INSERT (zoe@…, …)    → leaf page 1,002    ← random read, then write
INSERT (bob@…, …)    → leaf page 73,651   ← random read, then write
…
```

For 10 K insert/s, you'd need 10 K random page reads/s plus writes — well past any single SSD. Three mechanisms rescue B-Trees:

### 7.1 Write-Ahead Log (WAL)

**The WAL is the durability trick.** Instead of writing the modified data page synchronously (random I/O, slow), the engine writes a *log record* describing the change to a sequential append-only file. That file's `fsync()` is the only thing on the synchronous critical path. The actual data page gets written later, asynchronously, in batches.

```
  client INSERT
       │
       ▼
  [memory]  modify the leaf page in the buffer pool (mark dirty)
       │
       ▼
  [WAL]    append "INSERT leaf p=842 slot=17 bytes=...." to log
       │   fsync()                                ← the only sync I/O
       ▼
  acknowledge to client
       │
   ───────  later, on its own schedule  ───────
       │
       ▼
  [data]   flush dirty leaf p=842 back to the heap/index files
```

Why this works:

- **Sequential writes are 100× faster than random writes.** The WAL is one file, written end-to-end.
- **Durability**: after the WAL fsync returns, the change survives a crash. On recovery, the engine replays WAL records into the data files.
- **Group commit**: many transactions' WAL records share one fsync. Throughput scales with batch size, latency does not.

### 7.2 Buffer pool

The buffer pool is the database's own in-process cache of pages. When a page is requested:

```
page = buffer_pool.get(page_no)
if page is None:
    evict a clean page (or write back a dirty one)
    page = read_from_disk(page_no)
    buffer_pool.put(page_no, page)
pin(page)        # prevent eviction while in use
latch(page)      # short-term mutex for read/write
```

Replacement policy is some flavor of LRU/clock. The hot top of B+Trees stays resident, so traversals do most work in memory.

### 7.3 Dirty-page write-back

A dirty page (modified in buffer pool, not yet on disk) is written when:

- The buffer pool needs to evict it.
- The background writer rotates through dirty pages.
- A **checkpoint** runs (every few seconds to minutes), flushing all dirty pages so the WAL can be truncated.

This decouples user writes from disk writes. Throughput is bounded by sequential WAL bandwidth, not random data-page bandwidth.

> The fundamental B-Tree write story: **buffer pool amortizes reads, WAL amortizes writes, fsync of the WAL is the only thing the client waits on.** Without WAL, B-Trees would be useless on disk.

---

## 8. LSM Trees — Trading Reads For Sequential Writes

What if writes were *only* sequential? That's the LSM bet.

A **Log-Structured Merge-tree** (LSM) splits a logical "sorted index" across several layers:

![LSM tree levels and flow](./assets/database-storage-engines/07-lsm-levels.svg)

- **Memtable** — an in-memory sorted structure (skip list or red-black tree). All writes go here first.
- **WAL** — same idea as B-Tree's WAL. Each write is also appended to a log so a crash doesn't lose the memtable.
- **SSTables** — when the memtable fills, it's frozen and written as a single sorted file. Immutable forever.
- **Levels (L0, L1, L2, ...)** — SSTables accumulate at L0, then are merged into larger files at L1, then L2, etc. Each level is typically 10× the size of the previous.
- **Compaction** — background workers merge overlapping SSTables, removing duplicates and tombstones.

The write path becomes:

```
INSERT(k, v)
    1. append (k, v) to WAL                     ← sequential
    2. insert (k, v) into memtable              ← in-memory
    3. ack to client

    later, when memtable hits a threshold:
    4. seal memtable, allocate a new one
    5. write the sealed memtable to disk as a sorted SSTable    ← sequential
    6. start a new WAL segment
```

Three properties fall out:

1. **All disk writes are sequential.** WAL append, SSTable flush, compaction reads/writes — all sequential or near-sequential.
2. **Writes never overwrite.** SSTables are immutable. Updates are new entries that shadow old ones; deletes are *tombstones* (special "deleted" entries).
3. **Reads must merge multiple files.** A key might live in the memtable, in any L0 SSTable, and in one SSTable per level below. Worst case is O(levels × bloom_check + 1 actual read).

### 8.1 Why this is fast for writes

A random-write workload on a B-Tree might *eventually cause* 1 WAL write, 1 random data/index page read, and 1 dirty data/index page write per insert. But your instinct is right: the dirty page write is usually **not** on the client commit path. After the WAL record is durable, the changed page can sit dirty in the buffer pool and be flushed later by the background writer or checkpoint process.

The cleaner comparison is:

| Engine | Foreground insert path | Background debt |
|--------|------------------------|-----------------|
| **B-Tree** | Find target leaf page. If it is not in memory, read a random page. Modify it in the buffer pool. Append and fsync WAL. Ack. | Later, flush dirty heap/index pages back to their original locations. These writes can be scheduled and batched, but the pages are still scattered across the tree. |
| **LSM** | Append and fsync WAL. Insert into memtable. Ack. | Later, flush a sealed memtable as a sorted SSTable, then compact SSTables. This is large sequential file I/O, but it creates compaction write amplification. |

So the real win is not "B-Trees synchronously write data pages and LSMs do not." Modern B-Trees also defer data-page writes behind the WAL. The LSM win is narrower and more precise: **it avoids the foreground random leaf-page read/write pattern by turning new writes into WAL append + memory insert, then pays the disk work later as large sorted file writes.**

On HDD this is 100× faster. On NVMe still 5–10× faster *for write throughput*, plus less write amplification (= fewer flash erase cycles, longer drive life).

### 8.2 Why reads pay for it

A point lookup has to check:

- The memtable.
- All L0 SSTables (they overlap each other in key range).
- One SSTable per level below (within a level, key ranges are disjoint).

Without help, that's 1 + (size of L0) + (number of levels) page reads. Help comes from **bloom filters** (next section).

> The LSM tradeoff. LSMs trade **read amplification** (must consult multiple files) and **space amplification** (multiple copies of a key until compaction merges them) for **sequential writes** and **lower write amplification on rewrite-heavy workloads**. B-Trees trade the opposite way.

---

## 9. SSTables — Sorted, Immutable, Indexed, Bloomed

An **SSTable** (Sorted String Table) is the on-disk representation of a flushed memtable. It's an immutable file with a precise layout. The original Bigtable SSTable and the LevelDB/RocksDB version differ in detail; here's the canonical shape:

![SSTable file layout](./assets/database-storage-engines/08-sstable-layout.svg)

| Section | Contents |
|---|---|
| **Data blocks** | Compressed, sorted runs of `(key, value)` entries. Typically 4–32 KB each. |
| **Index block** | Sparse index: one entry per data block, mapping `last_key_in_block → block_offset`. Loaded into memory when SSTable is opened. |
| **Bloom filter block** | Compact probabilistic structure: "is key K in this SSTable?" — false positives possible, false negatives impossible. |
| **Metadata** | Stats: min/max key, number of entries, version, codec, sequence numbers. |
| **Footer** | Fixed-size pointer to the index and metadata. Read first to locate everything else. |

### 9.1 Reading a key from an SSTable

```
1. open the file; read the footer (last ~50 bytes)
2. footer points at metadata + index block
3. consult bloom filter → if "definitely not present", stop
4. binary search the index block in memory → find the data block that could contain K
5. read that single data block from disk
6. binary search inside the block → return K's value (or "not found")
```

**One disk read per SSTable, gated by an in-memory bloom check.**

### 9.2 The bloom filter is the magic

For a 1 GB SSTable holding ~10 M keys, a 10-bit-per-key bloom filter is ~12 MB — fits easily in memory. False positive rate ~1%. So 99% of the time the engine knows "key not here" without touching disk.

A read for a missing key with 10 SSTables in the path costs ~10 × 0.01 = 0.1 expected disk reads (plus the inevitable check for the level that *does* hold the key). LSM read amplification with bloom filters is close to constant in practice.

### 9.3 Why SSTables are immutable

Immutability is the entire engineering elegance:

- **No locks needed for readers.** Compaction writes new files; readers either see the old set or the new set.
- **Compression is trivial.** Sorted, deduplicated runs compress to 20–40% of memtable size.
- **Tombstones are explicit.** Deletes are entries with a special flag; no in-place mutation required.
- **Replication is "ship the file."** Cassandra streams SSTables verbatim to new replicas.

---

## 10. Compaction Strategies — Leveled, Tiered, Universal

Compaction is the LSM equivalent of a B-Tree's vacuum: it removes obsolete versions, applies tombstones, and keeps read amplification bounded. The strategy you pick is the single biggest performance lever.

### 10.1 Leveled compaction (RocksDB / LevelDB default)

![Leveled compaction](./assets/database-storage-engines/09-leveled-compaction.svg)

- **L0** is special: SSTables overlap in key range (one per memtable flush). Capped at ~4 files; beyond that, writes stall.
- **L1 ... Ln**: within each level, SSTables have *disjoint* key ranges. Total size of `L(i+1)` is 10× `L(i)`.
- Compaction picks one SSTable at level `L(i)`, finds all `L(i+1)` SSTables that overlap its range, and merges them — writing new SSTables into `L(i+1)`.

| Metric | Value |
|---|---|
| Read amplification | ~1 per level → ~7 for 1 TB at 10× growth (with bloom filters: << 1 real I/O). |
| Write amplification | Each key gets rewritten ~10× (once per level on its way down). |
| Space amplification | ~1.1× (only the bottom level is large; upper levels are 10% of next). |

**Use when**: read-heavy or balanced workloads, where you can spend write CPU to keep reads cheap.

### 10.2 Tiered compaction (Cassandra default, RocksDB universal)

Levels accumulate multiple SSTables of similar size. When enough small SSTables exist at a tier, they're merged into one big SSTable at the next tier.

| Metric | Value |
|---|---|
| Read amplification | Higher — many files per tier, more bloom checks. |
| Write amplification | Lower — each key rewritten ~`log_T(N)` times for tier factor T. |
| Space amplification | Higher (up to 2×) — temporary duplicates while old files still exist. |

**Use when**: write-heavy workloads, especially append-only timeseries or log ingestion.

### 10.3 Compaction is the operational reality

The write amplification on leveled compaction means an INSERT-heavy workload can saturate disk bandwidth not from inserts but from compaction. Cassandra clusters get tuned more on compaction throughput than on query throughput.

> Operational hazard: an LSM with a misconfigured compaction can fall behind, leading to L0 file accumulation, read stalls, and write stalls. "L0 -> L1 compaction lagging" is the canonical Cassandra/RocksDB on-call symptom.

---

## 11. B-Tree vs LSM — Amplification, When To Pick Which

Three amplification metrics define the tradeoff:

| Metric | What it means | B+Tree | LSM (leveled) | LSM (tiered) |
|---|---|---|---|---|
| **Read amplification** | I/Os per logical read | 1–4 | 1–2 (with bloom) | 2–10 |
| **Write amplification** | Bytes written to disk per logical byte | 2–10 (WAL + page) | 10–30 | 3–10 |
| **Space amplification** | Disk used per logical byte | 1.1–1.5 | 1.1 | 1.5–2 |

Decision factors:

![B-Tree vs LSM decision](./assets/database-storage-engines/10-btree-vs-lsm.svg)

### Pick B-Tree when …

- **Workload is read-heavy or read-after-write.** Single-page lookup beats merging.
- **You need strong in-place updates with low latency** (banking, OLTP).
- **You need MVCC with predictable space** (PG, Oracle, SQL Server, InnoDB).
- **You need transactional joins, foreign keys, complex query plans.** The mature relational stacks all sit on B-Trees.
- **You want point-in-time snapshots cheaply** — MVCC over a B-Tree gives you them for free.

### Pick LSM when …

- **Workload is write-heavy** — log ingestion, metrics, event streams, IoT, time-series.
- **You can tolerate higher read latency or use bloom filters effectively.**
- **You're storing on slow disk or want low write amplification on SSDs** to extend drive life.
- **Range scans on time-prefixed keys** — LSM's sorted segments compress and scan well.
- **You need horizontal scale**: Cassandra, ScyllaDB, BigTable, DynamoDB all use LSM under the hood.

### Hybrids and outliers

- **WiredTiger** (MongoDB) lets you choose B-Tree or LSM per collection.
- **MyRocks** is MySQL's storage engine API speaking to RocksDB (LSM) — used at Facebook for write-heavy MySQL workloads.
- **FoundationDB** uses B-Tree (Redwood) for the actual storage and an LSM-style log for the transaction system.
- **PostgreSQL** is B-Tree everywhere except for some extensions (TimescaleDB compresses chunks log-structured).

---

## 12. The Write Path — `INSERT` End-To-End

Now we walk a full `INSERT` from socket to durable bytes. Concrete example:

```sql
INSERT INTO users (id, email, name) VALUES (42, 'alice@example.com', 'Alice');
```

In PostgreSQL with the heap + B-Tree on `id`:

![Write path INSERT pipeline](./assets/database-storage-engines/11-write-path.svg)

```
1. SOCKET
   - Backend process reads the wire-protocol message.
   - Parses 'Bind/Execute' (if prepared) or raw SQL.

2. PARSE → PLAN
   - Parser builds an AST.
   - Planner picks 'Insert on users' with target index updates.

3. EXECUTOR
   - Forms the new tuple in memory (header + nulls bitmap + column data).
   - Acquires a row-level lock and a snapshot.

4. HEAP INSERT
   - Asks FSM for a page with enough free space → page 1842.
   - Pins and write-latches page 1842 in the buffer pool.
   - Writes the tuple into the free area; updates the slot array.
   - Tuple ID = (1842, 17).

5. WAL APPEND  (the durability point)
   - Constructs an XLOG_HEAP_INSERT record with: relation OID, page 1842,
     slot 17, tuple bytes, transaction ID 4321.
   - Appends record to the WAL buffer in shared memory.
   - LSN (log sequence number) returned, stamped onto page 1842's header.

6. INDEX INSERT
   - For each index on users, find the leaf page and insert (key, TID).
   - PK B-tree: id = 42 → maybe leaf split → more WAL records.

7. COMMIT
   - Writes XLOG_COMMIT record.
   - fsync()s the WAL up to the commit LSN.    ← THE SYNC POINT
   - Releases row lock; releases snapshot.

8. ACK
   - Sends 'CommandComplete' to the client.
   - Client unblocks.

   ----- async, much later -----

9. BACKGROUND WRITER
   - Eventually flushes dirty page 1842 and dirty index leaves to disk.

10. CHECKPOINT
    - Every checkpoint_timeout, ensures all dirty pages prior to a given LSN are on disk.
    - WAL segments older than that LSN can be recycled or archived.
```

The synchronous critical path:

```
[client] → backend → buffer pool insert → WAL append → fsync(WAL) → ack
              ~5 µs    ~5 µs                ~30 µs       ~50 µs     return
```

About **100 µs** end-to-end on NVMe with a warm cache. The fsync dominates. **Group commit** batches many concurrent transactions into one fsync — at 1000 concurrent inserts you spend the same 50 µs of fsync, dividing the cost.

### LSM version of the same path

For RocksDB (LSM) instead of PostgreSQL (B-Tree):

```
1. WriteBatch is built in the client thread.
2. Append to WAL → fsync (group commit).
3. Insert into active memtable (skip list).
4. Ack.

   ----- async -----

5. Memtable full → make it immutable, allocate new one.
6. Flush thread writes the immutable memtable as an L0 SSTable.
7. WAL segment can be retired.
8. Compaction thread merges L0 into L1, etc.
```

Almost no synchronous work after the WAL fsync. Writes go *only* to memory and the log. That's why LSMs sustain millions of writes/sec on a single node.

---

## 13. The Read Path — `SELECT` End-To-End

```sql
SELECT id, email, name FROM users WHERE id = 42;
```

![Read path SELECT pipeline](./assets/database-storage-engines/12-read-path.svg)

### B-Tree (PostgreSQL) read path

```
1. Parse + plan: picks 'Index Scan using users_pkey'.

2. Executor opens the index, calls index_first(42).

3. B-Tree traversal:
   - read root page (almost always cached)
   - read branch page (almost always cached)
   - read leaf page (often cached for hot keys)
   → returns TID (1842, 17)

4. Heap fetch:
   - buffer manager: get page 1842
     - if cached → return immediately   (~5 µs)
     - if not    → pread() from disk    (~100 µs on NVMe)
   - locate slot 17 → tuple bytes

5. MVCC visibility check:
   - read tuple header: xmin (creating txid), xmax (deleting txid)
   - compare to my snapshot: is this version visible to me?
   - if yes → return; if no → follow the version chain (next section)

6. Project columns (id, email, name) → form result tuple → send on wire.
```

Typical hot read: **~30 µs**, all in memory. Cold read: **~200 µs**, dominated by the heap page miss.

> Index-only scan optimization. If all requested columns are in the index, the heap page fetch is skipped. PostgreSQL still consults the visibility map to confirm "all tuples on heap page X are visible" — if yes, the index entry suffices.

### LSM (RocksDB) read path

```
1. Compute lookup for key 42 (binary serialized).

2. Check memtable (and any immutable memtables).
   - skip-list lookup, in memory.
   - if found → check tombstone, return.

3. For each L0 SSTable (newest first):
   - bloom filter check → likely skip
   - else read index + data block → check tombstone

4. For each level L1..Ln:
   - binary search level's SSTable manifest → find the one SSTable whose
     key range contains 42
   - bloom check
   - read one data block

5. Return the newest non-tombstoned value found.
```

Read amplification = "how many places did we check?" Bloom filters keep it close to 1 actual disk I/O when the key exists, slightly more when it doesn't.

---

## 14. `UPDATE` And `DELETE` — MVCC, Version Chains, Tombstones

The hardest moment in storage-engine design isn't `INSERT` — it's `UPDATE` while another transaction is reading the same row. Two solutions dominate.

### 14.0 Heap and MVCC are orthogonal

Before the mechanics, a framing that gets conflated all the time. **Heap** describes a physical table layout: an unsorted array of pages, with separate index B+ trees pointing at tuples via `(page, slot)`. **MVCC** describes a concurrency model: keep multiple versions of each row so readers and writers do not block each other. These are independent choices.

PostgreSQL is both: heap-organized tables *and* MVCC visibility, with `xmin`/`xmax` stored inside each tuple in the heap. InnoDB is clustered (PK B+ tree as table) *and* MVCC, with old images in a separate undo log. Oracle is heap + MVCC via UNDO tablespace. RocksDB has no heap at all and gets MVCC from its built-in sequence numbers. Saying "PostgreSQL is a heap engine and an MVCC engine" is naming two facts on two axes, not one fact twice.

The next two subsections cover the two dominant MVCC implementations: PG-style in-heap versioning and InnoDB-style undo logs. For the full picture (latches, locks, MVCC together; visibility predicate; LSM-MVCC; HLC-MVCC; deadlock; how indexes interact), see the [concurrency control deep dive](./concurrency-control.md).

### 14.1 PostgreSQL MVCC — write a new tuple version

PostgreSQL never overwrites a tuple. Each row has hidden columns:

| Hidden column | Meaning |
|---|---|
| `xmin` | Transaction ID that created this version. |
| `xmax` | Transaction ID that *deleted* (or updated → deleted-old) this version. 0 = still live. |
| `ctid` | Tuple ID (page, slot). |
| `t_ctid` | "Next" tuple ID, pointing at the newer version of this row (HOT chain or update chain). |

`UPDATE users SET email='b@x' WHERE id=42` actually does:

1. Insert a *new* tuple with the new email; mark `xmin` = my txid.
2. Update the old tuple's `xmax` = my txid (in place — this is allowed because xmax is in the tuple header and writers of the same row are mutually excluded).
3. Set the old tuple's `t_ctid` to point at the new one.
4. Update every index whose column changed to point at the new tuple. (HOT updates: if no indexed column changed and the new tuple fits on the same page, skip index updates.)

![MVCC version chain](./assets/database-storage-engines/13-mvcc-versions.svg)

A reader with snapshot `S` walks the chain and returns the version whose `(xmin, xmax)` is visible to `S`:

```
version visible to S iff
    xmin committed before S started      AND
    (xmax = 0  OR  xmax committed after S started  OR  xmax aborted)
```

The dead versions stay until `VACUUM` reclaims them. This is the famous PostgreSQL "vacuum is everything" property: long-running transactions hold back the visibility horizon, dead tuples pile up, the table bloats.

### 14.2 InnoDB MVCC — undo logs

InnoDB *does* update in place. But it writes the old version to an **undo log** before overwriting. Readers reconstruct old versions by walking the undo chain backward.

| Aspect | PostgreSQL (PG-MVCC) | InnoDB (Undo-MVCC) |
|---|---|---|
| Updates | New tuple version each time. | In-place; old version → undo log. |
| Where old versions live | In the heap (alongside live data). | In undo segments (separate). |
| Cleanup mechanism | `VACUUM`. | Purge thread truncates undo. |
| Read cost | Walk forward via `t_ctid`. | Walk backward via undo pointer. |
| Write amplification | High (new tuple + index entries). | Lower (in-place + undo record). |
| Long-running readers | Cause table bloat. | Cause undo log growth. |

Neither is strictly better. PG's design keeps writers simple but creates vacuum work. InnoDB's keeps storage tight but ties writers to the undo system.

### 14.3 LSM `UPDATE` and `DELETE`

There is no "update" in an LSM. An update is just an insert with the same key — the merge logic at read time picks the newest sequence number. A delete is an insert of a special **tombstone** entry.

```
seq 1003: PUT  key=42 value="Alice"
seq 1042: PUT  key=42 value="Alicia"   ← newer write
seq 1078: DEL  key=42                   ← tombstone
```

Reads return the entry with the largest sequence number; a tombstone means "not found." Tombstones are physically removed only when a compaction can prove no older SSTable in the path contains the same key. This is why LSMs can take a long time to actually free deleted data.

> Range tombstones (RocksDB) are a single entry meaning "delete everything in `[a, z)`." Without them, `DELETE FROM t WHERE k BETWEEN a AND z` would write one tombstone per row, polluting upper levels until compacted out.

---

## 15. Crash Recovery — WAL, ARIES, Checkpoints, Group Commit

After power loss, the engine must reconstruct a consistent state from:

- The data files (possibly torn — only partially flushed).
- The WAL (durable up to the last fsync).

The WAL is the source of truth between the last checkpoint and the crash.

### 15.1 The recovery timeline

![WAL and recovery timeline](./assets/database-storage-engines/14-wal-recovery.svg)

```
Time →   ─── checkpoint @LSN=900 ────────── crash @LSN=1500 ────────
                │                                  │
                │  all dirty pages with LSN≤900    │
                │  are durable on disk             │
                │                                  │
                └── WAL records 901..1500 may not yet be applied to data files

On restart:
1. find the latest checkpoint record in WAL  → LSN=900
2. REDO: scan WAL from 900 → 1500
   - for each record, if page.LSN < record.LSN, re-apply the change
   - this brings the data files up to LSN=1500
3. UNDO: for any transaction in flight at crash time (no COMMIT record), roll back
   - walk its WAL records in reverse, applying compensation actions
4. open for connections
```

This is the **ARIES** algorithm (Algorithms for Recovery and Isolation Exploiting Semantics, IBM 1992). Every relational engine you've heard of uses some variation.

### 15.2 Group commit

A single fsync per commit caps throughput at ~1000 commits/sec on a typical SSD (~1 ms latency). Group commit batches them:

```
Tx A finishes work, requests commit  →  joins commit queue
Tx B finishes work, requests commit  →  joins commit queue
Tx C finishes work, requests commit  →  joins commit queue
                                        ┐
        commit thread issues a single   │ one fsync covers A, B, C
        fsync covering A, B, C's WAL    ┘
                                        →  all three acks released
```

Latency for any individual transaction increases slightly (it might wait ~100 µs to join a batch). Throughput jumps 10–100×.

### 15.3 Checkpoint tuning

Frequent checkpoints → shorter recovery but more I/O during normal operation. Infrequent checkpoints → faster steady state but minutes-long recovery. PostgreSQL's `checkpoint_timeout` default is 5 minutes; RocksDB uses time- and size-based triggers.

> Why isn't the WAL just enough? Because replaying gigabytes of WAL on restart would take ages. Checkpoints bound recovery time by ensuring "everything before LSN X is already in the data files." Recovery only has to replay WAL since the last checkpoint.

---

## 16. Real Engines — How PostgreSQL, InnoDB, RocksDB, Cassandra Realize This

A quick anatomy of four production engines:

### 16.1 PostgreSQL

```
Tables  → heap files (slotted pages, 8 KB)
Indexes → B+Tree (Lehman-Yao concurrent variant), GIN, GiST, BRIN, Hash
MVCC    → in-heap with xmin/xmax + t_ctid chain
WAL     → pg_wal/  (per-cluster, single stream)
Cache   → shared_buffers (own buffer pool) + OS page cache
Cleanup → autovacuum
```

Strengths: rich types, deep SQL, strong consistency, MVCC for free.
Weaknesses: vacuum bloat, no clustered index (every secondary index points at the heap, so updates without HOT cost extra IO), one writer per row.

### 16.2 MySQL / InnoDB

```
Tables  → CLUSTERED B+Tree on primary key (the table IS the PK index)
Indexes → Secondary indexes store PK, not TID → one extra B-Tree lookup per non-covering scan
MVCC    → undo logs
WAL     → redo log (ib_logfile)
Cache   → buffer pool
Cleanup → purge thread for undo
```

Strengths: tight on-disk layout (cluster by PK), strong join performance with index-organized tables.
Weaknesses: PK choice matters enormously (insert order = page locality), secondary indexes have a hop.

### 16.3 RocksDB / LevelDB / MyRocks

```
Tables  → LSM (memtable + L0..Ln SSTables)
Indexes → secondary indexes are themselves separate LSMs maintained by the app
MVCC    → snapshot-based via sequence numbers
WAL     → per-column-family
Cache   → block cache (in-process LRU on data blocks)
Cleanup → compaction threads
```

Strengths: write throughput, easy embedded use, knobs for everything.
Weaknesses: compaction tuning is a job, range scans pay merge cost, no SQL on its own.

### 16.4 Cassandra / ScyllaDB

```
Partition by token = hash(partition_key)
Per partition: ordered by clustering key
Storage: LSM (memtable + SSTables) with tiered or leveled compaction
WAL: commitlog (one per node)
Replication: SSTable-level streaming
Consistency: per-query (ONE / QUORUM / ALL)
```

Strengths: linear horizontal scale, high write throughput, no single point of failure.
Weaknesses: read amplification (especially with tiered compaction), tombstones can cause read storms, no SQL joins, eventually consistent by default.

| Engine | Index structure | MVCC | Best fit |
|---|---|---|---|
| **PostgreSQL** | B+Tree | xmin/xmax in heap | OLTP, complex SQL |
| **InnoDB** | Clustered B+Tree | Undo logs | OLTP, MySQL ecosystem |
| **RocksDB** | LSM | Sequence numbers | Embedded write-heavy KV |
| **Cassandra** | LSM (partitioned) | Sequence numbers | Distributed write-heavy |
| **WiredTiger** | B+Tree or LSM | Snapshots | MongoDB; choose per collection |
| **SQLite** | B+Tree | Rollback or WAL journal | Embedded OLTP |
| **DuckDB** | Columnar (Vector) | MVCC | OLAP embedded |
| **ClickHouse** | LSM-like Merge Tree on columns | none (append) | OLAP |

---

## 17. Decision Framework — Picking A Storage Engine

When designing a system that needs durable storage, walk this decision tree.

| Question | If yes → consider |
|---|---|
| Workload is **append-heavy** (events, metrics, logs, time-series)? | LSM (Cassandra, ScyllaDB, ClickHouse) or columnar OLAP. |
| Workload is **mixed OLTP** with frequent point reads and updates? | B-Tree relational (PG, MySQL, SQL Server, Oracle). |
| Need **rich SQL with joins and aggregates**? | B-Tree relational. |
| Need **horizontal scale beyond one node** with eventual consistency tolerable? | Distributed LSM (Cassandra, Scylla, DynamoDB). |
| Need **strong consistency and horizontal scale**? | Spanner, CockroachDB, YugabyteDB, FoundationDB (B-Tree + Paxos/Raft). |
| Reads are **analytical** (full table scans, aggregates)? | Columnar OLAP (ClickHouse, DuckDB, BigQuery, Snowflake). |
| **Embedded** in your app process? | SQLite (B-Tree) or RocksDB (LSM). |
| **Caching** layer (in-memory, durability optional)? | Redis (radix tree / hash / skip list, not paged). |
| Single-table **document** workloads with flexible schemas? | MongoDB / WiredTiger. |
| **Search** queries (text, faceted)? | Inverted indexes (Elasticsearch, OpenSearch). |
| **Graph** queries? | Specialized graph stores (Neo4j) or relational with recursive CTEs. |

> Anti-pattern: picking the storage engine before the access patterns. The access pattern (read shape + write shape + frequency) is what picks the storage engine; the storage engine never picks the access pattern.

### Hardware notes that change the math

- **NVMe / PCIe Gen4**: random reads are cheap, sequential ceiling is multi-GB/s. LSMs lose some of their write-side advantage; B-Trees stay viable for bigger working sets.
- **Persistent memory (Optane, dead but instructive)**: changed the constants but not the shape; engines that bet on PMEM (e.g., SAP HANA) still mostly use B-Trees for ordered structures.
- **Object storage tiers (S3 as primary)**: forces immutable, large-object designs — pushes everyone toward LSM-shaped formats (Iceberg, Delta, Hudi) where each "segment" is an S3 object.
- **Shared-disk vs shared-nothing**: shared-disk (Aurora, Neon) splits the storage engine from the compute and uses a log-based replication primitive — closer in spirit to a distributed WAL than to either B-Tree or LSM.

---

## 18. Interview Drills

The questions a staff-level interviewer asks, and what they're really checking.

| Question | What it tests | One-paragraph answer shape |
|---|---|---|
| "Walk me through what happens when I run `SELECT * FROM t WHERE id=1`." | Can you name every layer and where time is spent? | Network → parse → plan (picks index) → executor → B-Tree traversal (root cached, leaf maybe not) → buffer pool lookup → if miss, pread() 8 KB → MVCC visibility check → project → send. Latency budget: ~30 µs hot, ~200 µs cold. |
| "Why is a B-Tree a better disk index than a binary search tree?" | Do you reason about page-sized I/O? | BSTs use one key per node = one page per comparison. B-Trees pack hundreds of keys per page so the height for 1 B rows is 4, not 30. The bottleneck is page reads, not comparisons. |
| "When would you pick Cassandra over PostgreSQL?" | Do you reason about workload shape and amplification? | Append-heavy, time-series, multi-region, eventual consistency tolerable — Cassandra's LSM sequentializes writes and partitions horizontally. PG wins on OLTP, joins, and small-to-medium working sets. |
| "What is write amplification and why do I care?" | Do you understand LSM internals? | The ratio of bytes written to physical disk per logical user byte. For leveled LSM with 10× growth, ~10–30×. Matters because SSD endurance is byte-write limited and because compaction competes with foreground I/O. |
| "Why does PostgreSQL need `VACUUM`?" | Do you understand MVCC? | PG never overwrites tuples; updates and deletes leave dead versions behind. Vacuum reclaims them and updates the visibility map. Long-running transactions hold back the horizon, causing bloat. |
| "How does the WAL make a B-Tree fast?" | Do you understand durability separation? | The WAL turns synchronous random writes into one synchronous sequential append. Dirty pages flush asynchronously. The only thing the client waits on is the WAL fsync, which group commit amortizes across many transactions. |
| "What is a bloom filter and where does an LSM use it?" | Do you understand read amplification mitigations? | A bit-array-with-k-hashes that answers "is K possibly in this set?" with no false negatives. Each SSTable carries one. A point read consults each candidate SSTable's bloom in memory before touching disk, cutting the disk I/O count from "one per SSTable" to "one per matching SSTable." |
| "Why is fsync so important and why do databases worry about it lying?" | Do you understand the durability contract? | fsync(2) is the only API the OS exposes for "make these bytes really durable." Many disks (and filesystems) historically lied to keep benchmarks high, leading to silent corruption after power loss. Modern engines use `fdatasync`, O_DSYNC, or explicit `FUA` flags, and run flush checks at startup. |
| "How do you handle a 50 GB write hot partition in Cassandra?" | Do you understand LSM physical layout? | Split the partition key (compound key, time-bucket suffix, salt). A single partition lives on one set of replicas, so its SSTables and compactions all run on those nodes — write storms become CPU- and disk-bound on three machines while the rest of the cluster idles. |
| "Index a billion-row table. How many random reads to find one row by indexed column?" | Do you understand fanout? | With 8 KB pages and ~500 entries per internal page, height = 4. Top two levels essentially always cached, so 1–2 real I/Os. |
| "What changes if the working set fits in RAM?" | Do you understand buffer pool dominance? | All hot reads are memory-speed (~30 µs). Writes are still bottlenecked by WAL fsync. The disk is only touched on cold reads and dirty-page write-back. B-Tree vs LSM gap narrows dramatically. |
| "What is the difference between a clustered and a non-clustered (secondary) index?" | Do you understand on-disk physical layout? | Clustered: the table IS the index (InnoDB PK). Range scans on PK are sequential. Secondary indexes store the PK, so a non-covering scan needs a second B-Tree lookup. Non-clustered: heap + separate index pointing to TIDs (PostgreSQL). All indexes are equal but every lookup costs a heap fetch. |

### Five-minute whiteboard answer to "design the storage layer of a key-value store"

1. **Pick the access pattern.** Point reads + writes, no range scans → hash + log. With range scans → ordered structure.
2. **Pick the structure.** Write-heavy → LSM. Read-heavy → B-Tree. Mixed → benchmark.
3. **Define the page.** 4 KB / 8 KB; slotted; checksummed; with an LSN header.
4. **Define the WAL.** Sequential append; group commit; segmented; truncated at checkpoint.
5. **Define the buffer pool.** Clock-LRU; pin/latch protocol; dirty-page write-back.
6. **Define MVCC if needed.** Inline (PG) vs undo (InnoDB) — name the tradeoff.
7. **Define compaction or vacuum.** Background, bandwidth-throttled, observable.
8. **Define recovery.** ARIES: REDO from last checkpoint, UNDO uncommitted.
9. **Define backup and replication.** WAL shipping (B-Tree) or SSTable streaming (LSM).
10. **Identify failure modes.** fsync lying, half-written pages (use full-page writes), torn writes, runaway compaction, long-running readers, hot partitions.

That sequence is the staff-level answer. Everything in this note is one expansion deeper into one of those ten boxes.

---

## Appendix A — Glossary

| Term | Definition |
|---|---|
| **Access method** | The storage engine API: open scan, fetch tuple, insert, update, delete. |
| **ARIES** | The classic recovery protocol: REDO + UNDO with LSN-stamped pages. |
| **B+Tree** | A B-Tree with all data in leaves and linked leaf pages for range scans. |
| **Block (LSM)** | A unit of compression and read inside an SSTable; typically 4–32 KB. |
| **Buffer pool** | The DB's own in-memory cache of pages, separate from OS page cache. |
| **Bloom filter** | Bit-array-with-k-hashes; no false negatives, controlled false positives. |
| **Checkpoint** | A WAL marker after which all prior dirty pages are durable. |
| **Compaction** | LSM background merge of SSTables to reclaim space and bound read amp. |
| **Dirty page** | A page modified in the buffer pool but not yet on disk. |
| **fsync** | The kernel call that flushes buffered writes to durable media. |
| **Group commit** | Batching multiple transactions into one fsync. |
| **Heap file** | The unsorted-pages-of-tuples layout PG uses for tables. |
| **HOT update** | PG's heap-only-tuple optimization: avoids index updates when columns unchanged. |
| **Latch** | A short-lived mutex on a page/buffer, distinct from a transactional lock. |
| **LSN** | Log Sequence Number; the monotonic byte offset within the WAL. |
| **Memtable** | The in-memory sorted structure in an LSM, the buffer for incoming writes. |
| **MVCC** | Multi-Version Concurrency Control; readers don't block writers. |
| **Page** | Fixed-size unit of storage I/O (4 / 8 / 16 KB). |
| **Slotted page** | Page layout with a slot array of `(offset, length)` and tuples from the end. |
| **SSTable** | Sorted String Table; immutable, sorted, indexed, bloom-filtered LSM file. |
| **Tombstone** | LSM marker that a key is deleted. |
| **TID / ctid** | Tuple ID; `(page_no, slot_no)`. |
| **Vacuum** | PG's reclamation of dead tuples. |
| **WAL** | Write-Ahead Log; durability spine of every modern DB. |
| **Write amplification** | Disk bytes written per logical user byte written. |

---

## Appendix B — Where To Read More

- Hellerstein, Stonebraker, Hamilton — *Architecture of a Database System* (2007). The canonical layered overview.
- Goetz Graefe — *Modern B-Tree Techniques* (2011). Everything you didn't know about B-Trees.
- O'Neil et al — *The Log-Structured Merge-Tree* (1996). The original LSM paper.
- Mohan et al — *ARIES* (1992). The recovery foundation.
- Pat Helland — *Immutability Changes Everything* (2015). Mental model for SSTables and event sourcing.
- Andy Pavlo's CMU 15-445 / 15-721 lectures. Free, exceptional.
- Martin Kleppmann — *Designing Data-Intensive Applications*, chapter 3. Best one-chapter coverage in print.
- Facebook RocksDB wiki. Practical compaction tuning.
- PostgreSQL source: `src/backend/access/heap`, `src/backend/access/nbtree`, `src/backend/access/transam/xlog.c`. The real thing.
