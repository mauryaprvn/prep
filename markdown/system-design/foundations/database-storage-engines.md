# Database Storage Engines — A Staff-Level Deep Dive

## 1. The 38 Bytes

Your application sends 38 bytes down a socket:

```sql
SELECT * FROM users WHERE id = 42;
```

Roughly 200 microseconds later, a row comes back. In that 200 µs the database split itself in half and one half answered a question the other half asked.

The asking half is the **query engine**: it reads the bytes off the socket, parses them into a tree, resolves `users` to a real table, picks an access path (probably an index scan on the primary key), and finally calls something that looks like this:

```
tid = access_method.index_lookup(users_pkey, key=42)
tuple = heap.fetch_by_tid(users, tid)
```

That handoff crosses into the other half — the **storage engine** — and everything after it is a story about disks, pages, caches, and logs. The query engine asks *what rows do I want?* The storage engine answers *here are those bytes, fast and durable.*

The seam between them is small and stable. Four calls do most of the work:

```
open_scan(index, range)
fetch_by_tid(table, tid)
insert_tuple(table, bytes)
update_tuple(table, tid, bytes)
```

Above that seam lives parsing, planning, optimization, type checking — a separate discipline with its own books. Below it lives this article: the data structures that make those four calls fast, the durability tricks that make them survive a power loss, and the tradeoffs that decide whether your database is good at writes or good at reads (it almost never gets to be both).

The next move is to look at *why* the storage engine's job is hard. The answer is one number.

---

## 2. The 1000× Cliff

If you remember one number from this article, remember this: **DRAM is about 100 nanoseconds. An SSD is about 100 microseconds.** A factor of a thousand. Six orders of magnitude separate the CPU register from cloud object storage.

![Storage hierarchy and latency](./assets/database-storage-engines/02-storage-hierarchy.svg)

| Tier | Latency | What it costs you, relative to DRAM |
|---|---|---|
| L1 cache | 1 ns | a tenth of a DRAM read |
| DRAM | 100 ns | 1 |
| NVMe SSD (random) | 100 µs | 1,000 |
| HDD (random) | 5–10 ms | 50,000–100,000 |
| Cloud object store | 50–100 ms | 500,000–1,000,000 |

Every storage-engine design choice is downstream of that cliff. Three consequences follow, and they shape the rest of this article.

**Buffer-pool misses dominate latency.** Once a query falls off the DRAM ledge it spends ~100 µs touching the disk — far more than the few microseconds spent parsing, planning, and walking the index combined. The engine's first job is therefore not "be clever," it is *touch the disk as rarely as possible.*

**Sequential I/O crushes random I/O.** A modern NVMe sustains several GB/s sequentially but caps near 1 GB/s on 4 KB random reads. On a spinning disk the gap is 100×. Designs that turn random writes into sequential writes win — that one sentence is the entire intuition behind LSM trees, a few beats from now.

**The unit of I/O is the page, not the byte.** The OS reads in 4 KB blocks. The database stacks its own 8 KB or 16 KB pages on top. Touching one byte costs the same as touching the whole page, so every page had better be packed dense.

That third consequence is the bridge. If the page is the unit, the engine had better have a precise idea of what a page *looks like* — what goes in the header, what goes in the body, and how a single row finds a home inside it.

---

## 3. The Page — One 8 KB Slab

Pull up one page of one table. In PostgreSQL it's 8,192 bytes. In InnoDB, 16,384. In SQL Server, 8,192. The number varies; the shape does not.

Why is the size fixed? Because the file becomes an array. Page `n` lives at byte offset `n × PAGE_SIZE`. Mapping a logical page number to a disk offset is one multiplication — and that arithmetic is the bedrock of every storage engine on this list.

Open the page. PostgreSQL, Oracle, and SQL Server all use the same internal layout, called a **slotted page**:

![Slotted page layout](./assets/database-storage-engines/03-slotted-page.svg)

| Region | Direction | What it holds |
|---|---|---|
| Page header | Top, fixed 24 B | LSN (for recovery), checksum, free-space pointers, flags |
| Slot array | Grows down ↓ | One entry per tuple: `(offset, length, flags)` |
| Free space | The squeeze | Whatever's left between slot array and tuples |
| Tuple data | Grows up ↑ | Variable-length rows packed from the bottom |
| Special area | Bottom | Per-access-method footer (e.g., B-Tree leaf sibling pointers) |

The slot array and the tuple data grow toward each other. The free-space pointer in the header tells the inserter how much room is left. When they meet, the page is full and a new one is allocated.

The clever bit is the indirection: a row's address is not `(file_offset, length)` — it's `(page_no, slot_no)`, a **Tuple ID** (or `ctid` in PostgreSQL). When a row inside the page moves (because some other row shrank, say), the slot array entry updates its offset but the `ctid` stays the same, so no index has to be rewritten.

So far we have one page. A table is millions of them — and they aren't sorted. How do we find anything?

---

## 4. The Heap File — A Table Is An Array Of Pages

In PostgreSQL, a table on the file system is one big file (split across 1 GB segments if huge). Inside that file: pages, indexed 0, 1, 2, …, packed end to end. No sorting. Tuples land wherever there's room — hence the name *heap*.

![Heap file layout](./assets/database-storage-engines/04-heap-file.svg)

```
/var/lib/postgresql/16/main/base/16384/16407
  ├─ page 0  ┐
  ├─ page 1  │   each page is 8 KB
  ├─ page 2  │   the file IS the table
  ├─ page 3  │   row N lives somewhere — we don't know where yet
  …          │
  └─ page N  ┘
```

Two side files keep this honest:

- **Free-Space Map (`16407_fsm`).** A tree of summaries: "page 1842 has 423 bytes free, page 1843 is full, page 1844 has 1.1 KB." The inserter consults the FSM to find a page with room — without it, every `INSERT` would scan the whole table.
- **Visibility Map (`16407_vm`).** One bit per page: "every tuple on this page is visible to every transaction alive right now." Lets index-only scans skip the heap entirely.

The insert algorithm becomes a tight loop:

```
1. ask the FSM for a page with enough free space
2. read that page into the buffer pool
3. find a dead slot, or grow the slot array
4. write the tuple bytes into the free area
5. update the slot array; update the page header
6. mark the page dirty; emit a WAL record
7. (later) flush the dirty page to disk
```

Step 6 is a promise we'll cash in when we reach the WAL. For now: the table can store rows. But to *find* a row by primary key without scanning every page, we need an index.

---

## 5. The Journey Ahead

Two concrete things on the table now — a page, and a file of them. Before we descend further, here's the path the rest of the article walks. If a stop is already familiar, skip ahead.

```
   you are here ─┐
                 ▼
  page → heap → INDEX problem → B+Tree → split → write wall
                                                     │
                                                     ▼
                                            WAL + buffer pool
                                                     │
              ┌──────────────────────────────────────┘
              ▼
         LSM bet → memtable → SSTable → bloom → compaction
                                                     │
                                                     ▼
                                          THREE NUMBERS (amplification)
                                                     │
                                                     ▼
                              INSERT path        SELECT path
                                                     │
                                                     ▼
                                 MVCC: PG / InnoDB / LSM tombstones
                                                     │
                                                     ▼
                                      ARIES recovery + group commit
                                                     │
                                                     ▼
                              Real engines  →  Decision framework
                                                     │
                                                     ▼
                                          Interview drills
```

The arc fits in one sentence: *the first half teaches the data structures, the middle wires them into the path of a query, the last quarter turns the picture into engineering choices.* Onward to the index problem.

---

## 6. The Index Problem: What "Find Row 42" Really Costs

The job is small to describe and large to implement: given an index key such as `id = 42`, return the row address. In PostgreSQL that row address is a TID like `(page_no, slot_no)`.

The first instinct is a binary search tree. A BST node holds one key and two child pointers:

```text
        50
       /  \
     <50  >50
```

That is why the height is `log₂(n)`. Every node visit cuts the remaining search space into 2 parts. For 1 billion keys, `log₂(1B) ≈ 30`, so an in-memory BST needs about 30 pointer hops.

The hidden assumption is that a node visit is cheap. On disk, it is not. If every BST node lives on some separate disk page, those 30 pointer hops become about 30 random page reads. At ~100 µs each, a single lookup has already spent about 3 ms before returning one row.

A B+Tree changes the branching factor. One B+Tree node is normally one database page, and that page can hold hundreds of separator keys plus hundreds of child page numbers. If an internal page has fanout `F = 500`, one page read chooses among 500 child ranges, not 2. The height becomes roughly `log_F(number_of_leaf_pages)`.

That is the missing link between the two logs:

| Structure | What one node can choose between | Height intuition |
|---|---:|---|
| BST | 2 children | `log₂(n)` |
| B+Tree | `F` children per page | `log_F(leaf_pages)` |

So the B+Tree does not beat the BST by doing fewer CPU comparisons. It wins because it packs the decision tree into page-sized chunks. The unit that matters is no longer "one key comparison." The unit is "one page read."

---

## 7. The B+Tree's Shape: One Node Is One Page

A B+Tree node is a page inside the index file. In PostgreSQL that page is usually 8 KB. In InnoDB it is usually 16 KB. Same physical idea: the database reads and writes the whole page as a unit.

There are two kinds of pages:

| Page type | What it holds | What it means |
|---|---|---|
| Internal page | Separator keys plus child page numbers | "For this key range, go to that child page." |
| Leaf page | Sorted index entries | "This indexed key maps to this row address." |

An internal page does not hold rows. It is a router:

```text
internal page p1

keys:      [20, 60]
children:  p4  p5  p6

meaning:
  key < 20        -> read child page p4
  20 <= key < 60  -> read child page p5
  key >= 60       -> read child page p6
```

A leaf page holds the actual index entries. In a PostgreSQL heap table, the leaf entry for `42` does not contain the row itself. It contains a pointer to the row:

```text
leaf page p812

38 -> TID(1841, 9)
42 -> TID(1842, 17)
47 -> TID(1844, 2)
```

Here `42` is the indexed value, such as `users.id = 42`. `TID(1842, 17)` means "go to heap page 1842, slot 17, and read the tuple there." In a clustered engine such as InnoDB, the primary-key leaf contains the row data itself, but the routing idea is the same.

The fanout comes from page size. If an 8 KB internal page can fit about 500 compact `(separator_key, child_page_id)` entries, then each internal page can point to about 500 child pages. With about 500 entries per leaf page too, the shape looks like this:

| Rows | Approx leaf pages | Page reads from root to leaf |
|---:|---:|---:|
| 1,000 | 2 | 2 |
| 1,000,000 | 2,000 | 3 |
| 1,000,000,000 | 2,000,000 | 4 |
| 1,000,000,000,000 | 2,000,000,000 | 5 |

The exact fanout depends on key width, page size, compression, and per-entry overhead. The durable idea is simpler: a B+Tree is shallow because every internal page chooses among hundreds of child pages.

Now the search path can be read literally as page reads.

---

## 8. Search: Three Index Pages, Then A Heap Fetch

A B+Tree differs from a plain B-Tree in two ways that matter:

- **All row pointers live in the leaves.** Internal pages are pure routers.
- **Leaves are linked horizontally.** A range scan is "find the start leaf, then walk the sibling chain."

Here's the picture for fanout 4 (in practice, 100–500):

![B+Tree structure and search](./assets/database-storage-engines/05-btree-search.svg)

Search code is six lines:

```
search(tree, key):
    node = tree.root
    while node is internal:
        i = binary_search(node.separator_keys, key)
        node = read_page(node.children[i])
    return binary_search(node.entries, key)  # leaf: key -> row pointer
```

For `id = 42`, the walk is:

```text
1. read root page
   root keys [20, 60]
   42 is between 20 and 60, so choose child page p5

2. read branch page p5
   branch keys [35, 50]
   42 is between 35 and 50, so choose its matching leaf page

3. read leaf page
   entries [38 -> TID(...), 42 -> TID(1842,17), 47 -> TID(...)]
   return TID(1842,17)

4. read heap page 1842
   locate slot 17
   return the row bytes
```

That is why "three reads" in the diagram means three index pages, not three rows. The leaf does not magically return the table row in PostgreSQL. It returns a TID, and the heap fetch is the next page read unless the query can be satisfied from the index alone.

With a billion-row table, the top index levels are tiny compared with the leaf level. The root is one page. The next level may be only hundreds of pages. Those pages usually stay hot in the buffer pool, so the real disk work is often the leaf page and then the heap page. For a hot key, even those are cached and the traversal stays in memory.

Inserts are harder, because a leaf can run out of room.

---

## 9. The Split: The Storage-Engine View

When a B+Tree leaf has room, insertion is boring: search to the leaf page, add the new `(key, row_pointer)` entry in sorted order, mark the page dirty.

When the leaf is full, the engine must split physical pages:

```text
1. allocate a new leaf page
2. move about half the sorted entries into it
3. repair the linked list between leaf pages
4. copy a separator key into the parent page
5. repeat upward if the parent page also overflows
6. create a new root only if the old root splits
```

The important storage-engine point is not the exact toy example. It is what a split proves:

| Split consequence | Why it matters |
|---|---|
| Leaf pages stay sorted | Point lookups and range scans still work. |
| Leaf pages stay at the same depth | Search cost remains bounded by tree height. |
| A separator is copied into the parent | Internal pages remain routers, not row holders. |
| Multiple pages become dirty | A single logical insert can dirty a leaf, a new leaf, and one or more ancestors. |

For the full algorithmic treatment, including matching diagrams, separator propagation, root split, and Go code, use the DSA note: [B+Trees for DSA interviews](../../dsa/b-plus-tree.md).

This section only needs the storage conclusion: B+Trees stay shallow because splits preserve balance, but inserts can dirty scattered pages. The structure is elegant; the write I/O pattern is not.

---

## 10. The Write Wall: Why Random B+Tree Inserts Hurt

Imagine a `users(email)` index. Emails are essentially random strings. Every insert lands on a different leaf. With 100 million rows, the leaf level can be many GB or tens of GB, often larger than the buffer-pool slice that stays hot for this one index:

```
INSERT (alice@...)  -> leaf page 84,239
INSERT (zoe@...)    -> leaf page 1,002
INSERT (bob@...)    -> leaf page 73,651
...
```

Each insert has to modify the target leaf page. If that page is not already in memory, the engine first pays a random read to bring it into the buffer pool. Then it changes the page in memory and marks it dirty. Later, that dirty page must reach disk.

The naive engine would synchronously write each dirty leaf page before acknowledging the client:

```text
1. find target leaf
2. read leaf page if cold
3. modify leaf page
4. fsync that random leaf page
5. acknowledge client
```

That design collapses. At 10,000 inserts/sec, a random `email` index can ask for thousands of cold leaf reads per second and thousands of scattered dirty pages to write back. The exact number depends on cache hit rate and batching, but the shape is the problem: key order chooses pages, and random keys scatter writes across the leaf level.

The fix is to separate two questions that feel like one question:

| Question | Fast answer |
|---|---|
| How can the database promise the commit survives a crash? | Append a small record to the WAL and fsync the WAL. |
| How can the database avoid reading the same hot pages repeatedly? | Keep pages in the buffer pool. |
| How can dirty data pages reach disk without blocking every commit? | Flush them later with background writers and checkpoints. |

The next two beats close those answers.

---

## 11. The WAL: Durability Without Synchronous Random Page Writes

The Write-Ahead Log is the durability trick. Instead of fsyncing the modified heap page and index leaf page synchronously, the database appends small log records that describe the changes, fsyncs the log, and acknowledges the client. The dirty data pages can be flushed later.

```text
  client INSERT
       |
       v
  [buffer pool]  modify the leaf page in memory; mark it dirty
       |
       v
  [WAL]          append "insert key=42 into index page 842"
       |         append "insert tuple into heap page 1842 slot 17"
       |         fsync WAL up to commit LSN
       v
  acknowledge to client
       |
       | later, in the background
       v
  [data files]   flush dirty heap/index pages to disk
```

Why this works:

| Property | Meaning |
|---|---|
| WAL is append-only | The synchronous write is sequential, not scattered across random heap and index pages. |
| WAL is written first | A dirty page is not allowed to reach disk before the WAL records needed to redo it are durable. |
| Pages carry LSNs | A page knows the latest log sequence number applied to it, so recovery can replay only missing changes. |
| Group commit batches fsync | Many transactions can share one WAL fsync. |

After a crash, an acknowledged transaction may have its WAL record on disk while its data page never made it out of memory. That is fine. Recovery replays the WAL record into the page. The forbidden state is the opposite: a data page reaches disk with a change whose WAL record was never made durable. That would leave recovery with no trustworthy explanation of the page.

The WAL closes the durability part of the write wall. It does not remove dirty pages, and it does not make cold leaf reads free. It only changes what must be synchronous before the client hears "committed."

The remaining question is where all those read and dirty pages live while the database is running. That is the buffer pool.

---

## 12. The Buffer Pool: Where Hot And Dirty Pages Live

The buffer pool is the database's own in-process cache of pages, sized in gigabytes and tuned with one knob (`shared_buffers` in PG, `innodb_buffer_pool_size` in MySQL). It sits between the access method and the OS:

```text
page = buffer_pool.get(page_no)
if page is None:
    evict a clean page (or write back a dirty one)
    page = pread(fd, 8192, page_no * 8192)
    buffer_pool.put(page_no, page)
pin(page)        # prevent eviction while in use
latch(page)      # short-term mutex for read/write
```

The buffer pool stores the same physical objects the B+Tree uses: root pages, branch pages, leaf pages, and heap pages. A lookup for `id = 42` is really a sequence of `buffer_pool.get(page_no)` calls. If the page is present, the access is memory-speed. If absent, the engine reads the whole page from disk and caches it.

Two protocols layer on top:

| Protocol | Job |
|---|---|
| Pin | Prevent eviction while a query is using the page. |
| Latch | Protect the in-memory page structure during a short read or modification. |

Latches are not transaction locks. A row lock may live until commit. A page latch is held only long enough to safely inspect or change the bytes of one page.

The read-side win is locality. The root page is almost always cached. The next level is small enough to stay hot in most OLTP workloads. Many lookups therefore skip the top disk reads and only risk missing on a leaf page or heap page.

The write-side win is delayed write-back. When an insert changes a leaf page, the buffer pool marks that page dirty. The client can commit once the WAL is durable. The dirty page is flushed later when:

1. the buffer pool needs the frame for another page,
2. a background writer decides to clean pages gradually, or
3. a checkpoint pushes dirty pages older than a target LSN to disk.

Now the B+Tree story closes:

```text
fanout       -> few page reads
buffer pool  -> hot upper pages stay in memory
WAL          -> commit waits for sequential log fsync, not random page fsync
checkpoint   -> dirty pages reach disk later
```

This is why B+Trees work for OLTP. They make reads shallow, and the WAL plus buffer pool keep random writes off the synchronous commit path. The cost is still real, just delayed: dirty pages must eventually flush, checkpoints can create write bursts, and random-key indexes can churn the cache.

But what if we never wrote a random page at all?

---

## 13. The LSM Bet — What If Writes Were ONLY Sequential?

A B-Tree does random page writes; the WAL hides the latency. An LSM tree asks a different question: *what if we just… didn't?*

A **Log-Structured Merge-tree** splits a logical sorted index across several layers:

![LSM tree levels and flow](./assets/database-storage-engines/07-lsm-levels.svg)

- **Memtable** — an in-memory sorted structure (skip list or red-black tree). All writes land here first.
- **WAL** — same idea as the B-Tree's. Every memtable write is also appended to a log so a crash doesn't lose it.
- **SSTables** — when the memtable fills, it's frozen and written *whole* to disk as a single sorted file. Once written, it never changes again.
- **Levels (L0, L1, L2, …)** — SSTables accumulate at L0, then are merged into larger files at L1, then L2. Each level is typically 10× the size of the previous.
- **Compaction** — background workers merge overlapping SSTables, dropping duplicates and applying tombstones.

The write path becomes almost embarrassingly simple:

```
INSERT(k, v)
    1. append (k, v) to the WAL              ← sequential
    2. insert (k, v) into the memtable       ← in-memory only
    3. ack to client

later, when the memtable hits its threshold:
    4. seal it, allocate a new one
    5. write the sealed memtable as a sorted SSTable   ← sequential
    6. retire the old WAL segment
```

Three properties fall out:

1. **Every disk write is sequential.** WAL appends, memtable flushes, compaction reads and writes — all sequential or near-sequential.
2. **Writes never overwrite.** SSTables are immutable. Updates are new entries that shadow old ones; deletes are *tombstones*.
3. **Reads must merge multiple files.** A key may live in the memtable, in any L0 SSTable, and in one SSTable per level below.

The first two properties are what make LSMs sustain millions of writes per second. The third is what makes reads work — and the question now is how a read avoids touching every SSTable in the path.

---

## 14. SSTables — Sorted, Indexed, And (Crucially) Immutable

An **SSTable** is the on-disk image of a flushed memtable. It's a single file with a precise structure:

![SSTable file layout](./assets/database-storage-engines/08-sstable-layout.svg)

| Section | What's in it |
|---|---|
| Data blocks | Sorted, compressed runs of `(key, value)` entries. Typically 4–32 KB each. |
| Index block | One entry per data block: `last_key_in_block → block_offset`. Loaded into memory when the SSTable is opened. |
| Bloom filter | A bit-array-with-k-hashes: "is key K possibly in this file?" |
| Metadata | Min/max key, entry count, codec, sequence numbers. |
| Footer | Fixed-size pointer to the index and metadata. Read first to locate everything else. |

Reading a key from one SSTable is a tight algorithm:

```
1. open the file; read the footer
2. footer points to index + metadata
3. consult the bloom filter → "definitely not here" → stop
4. binary search the in-memory index → find the one block that could contain K
5. read that single data block from disk
6. binary search inside the block → return K's value (or "not found")
```

**One disk read per SSTable, gated by an in-memory bloom check.** That's the trick. With a bloom filter false-positive rate of 1%, a key truly absent from an SSTable costs zero disk reads 99% of the time.

Immutability buys more than just a clean compaction story. It buys:

- **Lock-free reads.** Compaction writes new files; readers either see the old set or the new set, never a half-written one.
- **Trivial compression.** Sorted, deduplicated runs compress to 20–40% of memtable size.
- **Replication as "ship the file."** Cassandra streams SSTables verbatim to new replicas.

The bloom filter is the piece doing the real magic. It deserves its own beat.

---

## 15. The Bloom Filter — Probably Not, Definitely Yes

A bloom filter is a bit array `B` of `m` bits plus `k` hash functions. To add a key, set `B[h₁(k)] = B[h₂(k)] = … = B[h_k(k)] = 1`. To check membership, AND the same `k` bits — if any is `0`, the key is *definitely not* in the set. If all are `1`, the key is *probably* in the set.

```
add(k):       for i in 1..k:  B[h_i(k)] = 1
contains(k):  for i in 1..k:  if B[h_i(k)] == 0: return NO
              return MAYBE
```

The asymmetry is the whole feature: **no false negatives.** `NO` is final, `MAYBE` is checked against disk. The false-positive rate is tunable — 10 bits per key gives ~1%, 16 bits per key gives ~0.05%. For a 1 GB SSTable holding ~10 M keys, a 10-bit-per-key bloom is ~12 MB; trivial to keep in memory.

The arithmetic that explains why LSMs are practical:

```
point read for a missing key across 10 SSTables
  with bloom filters at 1% false-positive rate
  = 10 × 0.01 = 0.1 expected disk reads
```

LSM read amplification with bloom filters is close to constant in practice. Without them, every point lookup would touch every SSTable in the path — and the LSM would be a non-starter.

The next operational reality: those SSTables can't accumulate forever. Something has to merge them.

---

## 16. Compaction — The Operational Reality Of LSMs

Compaction is what keeps an LSM from drowning in its own files. It's the LSM equivalent of a B-Tree's vacuum: merge overlapping SSTables, drop obsolete versions, apply tombstones, keep read amplification bounded.

The strategy you pick is the single biggest performance lever an LSM has.

![Leveled compaction](./assets/database-storage-engines/09-leveled-compaction.svg)

**Leveled compaction** (RocksDB / LevelDB default).
- L0 is special: SSTables overlap in key range (one per memtable flush). Capped at ~4 files; beyond that, writes stall.
- L1...Ln: SSTables within a level have *disjoint* key ranges. Total size of L(i+1) is 10× L(i).
- Compaction picks one SSTable at L(i), merges it with all overlapping SSTables at L(i+1), and writes new files into L(i+1).

**Tiered compaction** (Cassandra default, RocksDB "universal").
- Each tier accumulates several SSTables of similar size.
- When enough small SSTables exist at a tier, they're merged into one big SSTable at the next tier.

The two strategies trade the same three amplification metrics differently:

| Metric | Leveled | Tiered |
|---|---|---|
| Read amplification | Low (~1 per level, bloom-shielded) | High (many files per tier, more bloom checks) |
| Write amplification | High (~10× per key as it descends levels) | Low (~log_T(N) rewrites per key) |
| Space amplification | ~1.1× | Up to ~2× (temporary duplicates) |

**Use leveled when reads are hot and you can afford to spend write CPU.** **Use tiered when writes are the bottleneck and read latency can wait.**

The operational hazard is the same in both: compaction competes with foreground I/O for disk bandwidth. A misconfigured compaction falls behind, L0 file count grows, reads stall, writes stall — and "L0 → L1 compaction lagging" becomes the canonical Cassandra/RocksDB on-call symptom.

With both engine families on the table, we can compare them numerically.

---

## 17. Three Numbers — The B-Tree vs LSM Tradeoff, Quantified

Every storage-engine choice boils down to three ratios:

| Metric | Asks | B+Tree | LSM (leveled) | LSM (tiered) |
|---|---|---|---|---|
| **Read amplification** | I/Os per logical read | 1–4 | 1–2 (with bloom) | 2–10 |
| **Write amplification** | Disk bytes per logical byte written | 2–10 (WAL + page) | 10–30 | 3–10 |
| **Space amplification** | Disk bytes per logical byte stored | 1.1–1.5 | 1.1 | 1.5–2 |

Read them together. **B-Trees give you cheap reads (a couple of cached page hits) in exchange for moderate write amp (WAL + dirty page) and tight space.** **Leveled LSM gives you the cheapest reads of all (bloom-shielded) at the cost of brutal write amp — every key is rewritten on its way down the levels — but excellent space.** **Tiered LSM gives you the cheapest writes (each key is rewritten only a few times) at the cost of higher read amp and bloated disk usage.**

Pick by workload:

![B-Tree vs LSM decision](./assets/database-storage-engines/10-btree-vs-lsm.svg)

| Pick B+Tree when... | Pick LSM when... |
|---|---|
| Reads dominate, or reads chase recent writes | Writes dominate (logs, metrics, events, IoT) |
| You need strong, low-latency in-place updates (banking, OLTP) | You can tolerate higher read latency or use bloom filters effectively |
| You need MVCC with predictable space | You're on slow disk, or care about flash endurance |
| You need transactional joins, foreign keys, complex plans | You need horizontal scale — Cassandra, Scylla, BigTable, Dynamo |
| You want cheap point-in-time snapshots | Range scans on time-prefixed keys compress well |

The hybrids are revealing. **WiredTiger** (MongoDB) lets you pick per collection. **MyRocks** is MySQL with RocksDB underneath, used at Facebook for write-heavy MySQL. **FoundationDB** uses a B-Tree for storage and an LSM-like log for the transaction system. The two structures aren't enemies — they solve different shapes of the same problem.

Now we walk one write and one read all the way through, with these structures in place.

---

## 18. The Write Path — An `INSERT`, Every Microsecond Accounted For

```sql
INSERT INTO users (id, email, name) VALUES (42, 'alice@example.com', 'Alice');
```

In PostgreSQL with a heap on `users` and a B-Tree index on `id`:

![Write path INSERT pipeline](./assets/database-storage-engines/11-write-path.svg)

```
1. SOCKET             ~5 µs    backend reads the wire-protocol message
2. PARSE + PLAN       ~30 µs   AST → "Insert on users with index updates"
3. EXECUTOR           ~10 µs   form tuple in memory, take row lock, take snapshot
4. HEAP INSERT        ~10 µs   FSM → page 1842 → pin, latch, write tuple → TID (1842, 17)
5. WAL APPEND         ~10 µs   XLOG_HEAP_INSERT record → WAL buffer in shared memory
6. INDEX INSERT       ~10 µs   B-Tree leaf for id=42; maybe split → more WAL records
7. COMMIT — fsync     ~50 µs   XLOG_COMMIT → fsync(WAL) up to commit LSN   ← SYNC POINT
8. ACK                ~5 µs    release locks, send CommandComplete

   ── async, much later ──
9. BACKGROUND WRITER           eventually flush dirty page 1842 to disk
10. CHECKPOINT                 force all dirty pages prior to a given LSN, truncate WAL
```

End-to-end: about **100 µs on warm cache, NVMe**. The fsync in step 7 is the single biggest contributor — and group commit divides its cost across however many transactions are in the batch.

The LSM version of the same INSERT is even shorter:

```
1. WriteBatch built in client thread
2. Append to WAL → fsync (group commit)        ← SYNC POINT
3. Insert into active memtable (skip list)
4. Ack

   ── async ──
5. Memtable full → freeze, allocate a new one
6. Flush thread writes the immutable memtable as an L0 SSTable
7. WAL segment retired
8. Compaction threads merge L0 → L1, L1 → L2, …
```

Almost nothing synchronous after the WAL fsync. That's how a single RocksDB node sustains a million writes per second.

The read path is shorter, with subtler caching dynamics.

---

## 19. The Read Path — A `SELECT`, Hot And Cold

```sql
SELECT id, email, name FROM users WHERE id = 42;
```

![Read path SELECT pipeline](./assets/database-storage-engines/12-read-path.svg)

**PostgreSQL (B-Tree) read path:**

```
1. Parse + plan: picks 'Index Scan using users_pkey'.
2. Open the index; call index_first(42).
3. B-Tree traversal:
     root page  → almost always cached
     branch     → almost always cached
     leaf       → often cached for hot keys
   → returns TID (1842, 17)
4. Heap fetch:
     buffer_pool.get(1842)
       cached → return immediately (~5 µs)
       miss   → pread() from disk (~100 µs on NVMe)
   → locate slot 17 → tuple bytes
5. MVCC visibility check (next beat).
6. Project (id, email, name) → form result → send on wire.
```

Hot path (everything cached): **~30 µs.** Cold path (heap page miss): **~200 µs**, dominated by that one disk read.

One optimization worth naming: the **index-only scan.** If all requested columns are already in the index, the heap fetch is skipped entirely — PostgreSQL just checks the visibility map and returns the index entry. The cost drops to "B-Tree traversal," nothing else.

**RocksDB (LSM) read path:**

```
1. Build the lookup key (binary serialized id=42).
2. Check the memtable (and any immutable memtables).
     skip-list lookup, fully in memory
     if found → check for tombstone, return
3. For each L0 SSTable, newest first:
     bloom check → likely skip
     else read index + data block → check tombstone
4. For each level L1..Ln:
     binary-search the level's manifest → find the one SSTable whose
       key range contains 42
     bloom check
     read one data block
5. Return the newest non-tombstoned value.
```

Read amplification = how many places we checked. Bloom filters keep the *disk* I/O close to one when the key exists, and close to zero when it doesn't.

Neither path is complete without answering: what happens when another transaction is writing this same row?

---

## 20. The Real Hard Problem — Reads That Don't Block Writers

`INSERT` is easy. `SELECT` is easy. The hardest moment in storage-engine design is `UPDATE` while another transaction is reading the same row.

The naive approach: take a write lock, block all readers, write the new value, release. Correct but unusable — a single hot row becomes a queue, and any long-running read blocks every writer. Production OLTP systems chose the opposite tradeoff fifty years ago: **readers never block writers, writers never block readers.** The technique is **Multi-Version Concurrency Control** — MVCC.

The premise is simple: keep the old version of the row around until no transaction needs it. A reader sees whichever version was current when its transaction started. A writer creates a new version next to the old.

The premise is simple. The accounting is not. Three engines solve it three different ways, and the choice shapes everything from how `VACUUM` works to how big the undo log gets.

---

## 21. PostgreSQL's MVCC — A Version Chain In The Heap Itself

PostgreSQL never overwrites a tuple. Every row carries hidden columns:

| Hidden column | Meaning |
|---|---|
| `xmin` | Transaction ID that created this version |
| `xmax` | Transaction ID that *deleted* (or updated → deleted-old) this version; 0 = still live |
| `ctid` | This tuple's TID `(page, slot)` |
| `t_ctid` | Pointer to the *next* version of this row (a HOT or update chain) |

`UPDATE users SET email='b@x' WHERE id=42` actually does this:

1. Insert a new tuple with the new email; `xmin` = my txid.
2. Set the old tuple's `xmax` = my txid (in place — the tuple header is allowed to mutate; writers of the same row are mutually excluded by a row lock).
3. Set the old tuple's `t_ctid` to point at the new one.
4. Update every index whose column changed to point at the new tuple. *(HOT optimization: if no indexed column changed and the new tuple fits on the same page, skip index updates.)*

![MVCC version chain](./assets/database-storage-engines/13-mvcc-versions.svg)

A reader with snapshot `S` walks the chain and returns the version visible to `S`:

```
version is visible to S iff
    xmin committed before S started
    AND (xmax = 0  OR  xmax committed after S started  OR  xmax aborted)
```

The dead versions stay until **VACUUM** reclaims them. This is PostgreSQL's famous "vacuum is everything" property: a long-running transaction holds back the visibility horizon, dead tuples accumulate, the table bloats, the indexes bloat, and autovacuum spends ever more I/O catching up.

InnoDB makes the opposite tradeoff.

---

## 22. InnoDB's MVCC — Old Versions Live In The Undo Log

InnoDB *does* update in place. But before overwriting, it writes the old version to an **undo log**. Readers reconstruct old versions by walking the undo chain backward from the current row.

| Aspect | PostgreSQL | InnoDB |
|---|---|---|
| Updates | New tuple per version | In-place; old version → undo log |
| Where old versions live | In the heap alongside live data | In undo segments (separate file) |
| Cleanup mechanism | `VACUUM` | Purge thread truncates undo |
| Read path for old versions | Walk forward via `t_ctid` | Walk backward via undo pointer |
| Write amplification | High (new tuple + new index entries) | Lower (in-place write + small undo record) |
| Long-running readers cost | Table bloat | Undo log growth |

Neither design is strictly better. PostgreSQL keeps writers simple but creates vacuum work. InnoDB keeps the live heap tight but ties writers to the undo system and turns long readers into undo-log bloat. The same long-running `SELECT` is a problem in both — just a differently shaped problem.

LSMs solve the same problem in a third way, and the third way falls out of immutability for free.

---

## 23. LSM Updates — There Is No `UPDATE`, Only Newer Writes

An LSM has no concept of "update." An update is just an insert with the same key; the merge logic picks the newest sequence number at read time. A delete is an insert of a special **tombstone** entry.

```
seq 1003: PUT  key=42 value="Alice"
seq 1042: PUT  key=42 value="Alicia"   ← newer write
seq 1078: DEL  key=42                  ← tombstone
```

Reads walk through SSTables newest-first and return the first entry they find for the key. A tombstone means "not found." Two consequences:

- **Tombstones are physical entries.** They take space. They're only removed when a compaction can prove no older SSTable in the path contains the same key.
- **Massive deletes pollute upper levels.** `DELETE FROM t WHERE k BETWEEN a AND z` writes one tombstone per row — and those tombstones sit in L0 until compactions push them down. RocksDB's **range tombstone** is a single entry that says "delete everything in [a, z)" — one entry, instead of millions.

LSM MVCC is essentially "the sequence number is the version." Snapshots capture a sequence number; reads filter to entries at or below it. Cheap, immutable, no vacuum.

With versions handled, the last unanswered question is: what happens when the machine loses power mid-transaction?

---

## 24. Crash Recovery — ARIES, Or "The WAL Was Right All Along"

After power loss, the engine reconstructs a consistent state from two sources of truth: the data files (possibly torn, only partially flushed) and the WAL (durable up to the last fsync). The WAL is authoritative between the last checkpoint and the crash.

![WAL and recovery timeline](./assets/database-storage-engines/14-wal-recovery.svg)

```
Time →     checkpoint @LSN=900 ────────────── crash @LSN=1500 ────────
                  │                                  │
                  │  all dirty pages with LSN ≤ 900  │
                  │  are durable on disk             │
                  │                                  │
                  └── WAL records 901..1500 may not yet be applied to data files

On restart:
  1. find the latest checkpoint record in the WAL  → LSN = 900
  2. REDO: scan WAL from 900 → 1500
        for each record: if page.LSN < record.LSN, re-apply it
        the data files reach LSN = 1500
  3. UNDO: for every transaction still in flight at crash (no COMMIT record),
        walk its records in reverse, apply compensation actions
  4. open for connections
```

This is **ARIES** — Algorithms for Recovery and Isolation Exploiting Semantics, IBM 1992. Every relational engine you've heard of uses some variation. Three properties make it work:

- **LSN-stamped pages.** Each page header carries the LSN of the last log record applied to it, so REDO is idempotent — re-applying a record already in the page is a no-op.
- **Write-ahead invariant.** A page is only flushed *after* the WAL records describing its changes are durable.
- **CLR (compensation log records).** UNDO writes its own log records, so UNDO is itself crash-safe — a second crash mid-recovery doesn't lose progress.

Two operational dials follow:

- **Checkpoint frequency.** Frequent → shorter recovery, more steady-state I/O. Infrequent → faster steady-state, minutes-long recovery. PG's `checkpoint_timeout` defaults to 5 minutes.
- **Group commit.** A single fsync per commit caps throughput at ~1000 commits/sec on a typical SSD. Group commit batches concurrent transactions into one fsync, trading ~100 µs of latency for 10–100× throughput.

The picture is now complete. Four real engines wire these pieces together — each in a slightly different way.

---

## 25. Four Engines, One Anatomy

Every production engine is some combination of the pieces in this article: a heap-or-tree, a WAL, a buffer or block cache, an MVCC scheme, a cleanup mechanism. Here's how four of them assemble:

| Engine | Tables | Indexes | MVCC | Cleanup | Best fit |
|---|---|---|---|---|---|
| **PostgreSQL** | Heap (slotted pages) | B+Tree, GIN, GiST, BRIN | xmin/xmax in heap | autovacuum | OLTP, complex SQL, rich types |
| **InnoDB** (MySQL) | Clustered B+Tree on PK | Secondary indexes store PK, not TID | Undo logs | Purge thread | OLTP, MySQL ecosystem |
| **RocksDB** | LSM (memtable + L0..Ln) | App maintains separate LSMs per index | Sequence numbers | Compaction threads | Embedded write-heavy KV |
| **Cassandra** | LSM, partitioned by `hash(partition_key)` | Within partition, ordered by clustering key | Sequence numbers | Compaction | Distributed write-heavy |

Each row hides a personality. PostgreSQL's strength is depth — rich types, deep SQL, MVCC for free — but the heap + separate index design means every update without HOT touches all indexes, and vacuum is everyone's least favorite operator. InnoDB's clustered PK means range scans on the primary key are essentially sequential, but a secondary-index lookup needs *two* B-Tree walks (secondary → PK → heap row). RocksDB has knobs for everything, including knobs that hurt you when turned wrong; compaction tuning is a job. Cassandra scales horizontally to thousands of nodes but pays for it in read amplification and tombstone pitfalls.

The honest summary: the engine is not the choice. The *workload* is the choice.

---

## 26. Picking An Engine — The Workload Picks, You Just Listen

The anti-pattern is choosing the engine first and forcing the workload onto it. The pattern is reversing the question: describe the read shape, the write shape, the durability requirement, and the scale, and the engine almost picks itself.

| If your workload is... | Consider |
|---|---|
| **Append-heavy** (events, metrics, logs, time-series) | LSM (Cassandra, Scylla, ClickHouse) or columnar OLAP |
| **Mixed OLTP** with point reads and small updates | B-Tree relational (PG, MySQL, SQL Server, Oracle) |
| Rich **SQL with joins and aggregates** | B-Tree relational |
| **Horizontally scaled, eventual consistency OK** | Distributed LSM (Cassandra, Scylla, Dynamo) |
| **Horizontally scaled, strong consistency required** | Spanner, CockroachDB, Yugabyte, FoundationDB (B-Tree + Paxos/Raft) |
| **Analytical scans and aggregates** | Columnar OLAP (ClickHouse, DuckDB, BigQuery, Snowflake) |
| **Embedded in your app process** | SQLite (B-Tree) or RocksDB (LSM) |
| **Caching, durability optional** | Redis (radix / hash / skip-list, not paged) |
| **Documents, flexible schema** | MongoDB / WiredTiger |
| **Search (text, faceted)** | Inverted indexes (Elasticsearch, OpenSearch) |
| **Graph traversals** | Neo4j, or relational with recursive CTEs |

A few hardware shifts have moved the constants without moving the shape:

- **NVMe / PCIe Gen4.** Random reads got cheap; B-Trees stay viable for larger working sets. LSMs lose some of their write-side edge but still win on flash endurance.
- **Object storage as primary (S3).** Forces immutable, large-segment designs. Everyone converges on LSM-shaped formats: Iceberg, Delta, Hudi.
- **Shared-disk architectures (Aurora, Neon).** Split the storage engine from the compute. The "database" becomes a distributed WAL with a thin compute layer over it.
- **Persistent memory (Optane, RIP).** Changed the constants but not the shape — engines that bet on it still kept B-Trees for ordered structures.

With the design space mapped, what remains is using the picture to answer the questions an interviewer will ask.

---

## 27. Interview Drills — The Questions, And The Shape Of A Good Answer

A staff-level interviewer is looking for three things: that you know where time is spent, that you reason about workload shape and amplification, and that you can name a tradeoff without flinching.

| Question | What's being tested | Shape of a strong answer |
|---|---|---|
| Walk me through `SELECT * FROM t WHERE id = 1`. | Every layer, where time is spent. | Network → parse → plan (index scan) → executor → B-Tree (root cached, leaf maybe not) → buffer pool → if miss, `pread` 8 KB → MVCC check → project → send. ~30 µs hot, ~200 µs cold. |
| Why is a B-Tree better than a BST for disk indexes? | Page-sized I/O. | BST = one key per page = one I/O per comparison. B-Tree packs hundreds of keys per page, so height for 1 B rows is 4, not 30. Bottleneck is page reads, not comparisons. |
| When would you pick Cassandra over PostgreSQL? | Workload shape, amplification. | Append-heavy, time-series, multi-region, eventual consistency tolerable → LSM + horizontal partitioning. PG wins on OLTP, joins, small-to-medium working sets. |
| What is write amplification, and why do you care? | LSM internals. | Bytes written to disk per logical user byte. Leveled LSM with 10× growth = ~10–30×. Matters because SSD endurance is byte-write limited and compaction competes with foreground I/O. |
| Why does PostgreSQL need `VACUUM`? | MVCC understanding. | PG never overwrites tuples; updates and deletes leave dead versions behind. Vacuum reclaims them and updates the visibility map. Long-running transactions hold back the horizon → bloat. |
| How does the WAL make a B-Tree fast? | Durability separation. | Turns synchronous random writes into one synchronous sequential append. Dirty pages flush asynchronously. The only sync cost is WAL fsync, which group commit amortizes. |
| What is a bloom filter and where does an LSM use it? | Read-amplification mitigation. | Bit-array-with-k-hashes; no false negatives. Each SSTable carries one. Point read checks the bloom in memory before touching disk, so I/O scales with "matching" SSTables, not "total." |
| Why is `fsync` important — and why do databases worry about it lying? | Durability contract. | `fsync` is the OS's only API for "really durable." Disks and filesystems historically lied for benchmarks, causing silent corruption after power loss. Engines now use `fdatasync`, `O_DSYNC`, or FUA flags. |
| Handle a 50 GB hot partition in Cassandra. | LSM physical layout. | Split the partition key — compound key, time-bucket suffix, salt. A partition lives on one set of replicas; its SSTables and compactions all run there. Write storms become CPU- and disk-bound on three machines while the rest of the cluster idles. |
| Random reads to find a row in a 1 B-row indexed table? | Fanout. | 8 KB pages, ~500 entries per internal page, height ≈ 4. Top two levels always cached. 1–2 real I/Os. |
| What changes if the working set fits in RAM? | Buffer pool dominance. | All hot reads are memory-speed (~30 µs). Writes still bottlenecked by WAL fsync. B-Tree vs LSM gap narrows dramatically. |
| Clustered vs non-clustered index? | On-disk layout. | Clustered: the table IS the index (InnoDB PK); range scans on PK are sequential; secondary indexes store the PK, so non-covering scans are two B-Trees. Non-clustered: heap + separate index → every lookup costs a heap fetch. |

And when the question goes open-ended — "design the storage layer of a key-value store" — the answer fits in five minutes:

1. **Pick the access pattern.** Point reads + writes, no range → hash + log. With range scans → ordered structure.
2. **Pick the structure.** Write-heavy → LSM. Read-heavy → B-Tree. Mixed → benchmark.
3. **Define the page.** 4 / 8 KB; slotted; checksummed; LSN-stamped.
4. **Define the WAL.** Sequential append, group commit, segmented, truncated at checkpoint.
5. **Define the buffer pool.** Clock-LRU; pin/latch protocol; dirty-page write-back.
6. **Define MVCC.** In-heap (PG) vs undo (InnoDB) — name the tradeoff.
7. **Define compaction or vacuum.** Background, bandwidth-throttled, observable.
8. **Define recovery.** ARIES: REDO from last checkpoint, UNDO uncommitted.
9. **Define backup and replication.** WAL shipping (B-Tree) or SSTable streaming (LSM).
10. **Identify failure modes.** fsync lying, half-written pages, torn writes, runaway compaction, long-running readers, hot partitions.

Each of those ten boxes is one expansion deeper into one of the beats above. Everything in this article is the unpacking of that list.

---

## Appendix A — Glossary

| Term | Definition |
|---|---|
| **Access method** | The storage-engine API: open scan, fetch tuple, insert, update, delete. |
| **ARIES** | The classic recovery protocol: REDO + UNDO with LSN-stamped pages. |
| **B+Tree** | A B-Tree with all data in leaves and linked leaf pages for range scans. |
| **Block (LSM)** | A unit of compression and read inside an SSTable; typically 4–32 KB. |
| **Bloom filter** | Bit-array-with-k-hashes; no false negatives, controlled false positives. |
| **Buffer pool** | The DB's own in-memory cache of pages, separate from OS page cache. |
| **Checkpoint** | A WAL marker after which all prior dirty pages are durable. |
| **Compaction** | LSM background merge of SSTables to reclaim space and bound read amp. |
| **Dirty page** | A page modified in the buffer pool but not yet on disk. |
| **fsync** | The kernel call that flushes buffered writes to durable media. |
| **Group commit** | Batching multiple transactions into one fsync. |
| **Heap file** | The unsorted-pages-of-tuples layout PG uses for tables. |
| **HOT update** | PG's heap-only-tuple optimization; avoids index updates when columns unchanged. |
| **Latch** | A short-lived mutex on a page/buffer; distinct from a transactional lock. |
| **LSN** | Log Sequence Number; monotonic byte offset within the WAL. |
| **Memtable** | The in-memory sorted structure in an LSM; the buffer for incoming writes. |
| **MVCC** | Multi-Version Concurrency Control; readers don't block writers. |
| **Page** | Fixed-size unit of storage I/O (4 / 8 / 16 KB). |
| **Slotted page** | Page layout with a slot array and tuples packed from the end. |
| **SSTable** | Sorted String Table; immutable, sorted, indexed, bloom-filtered LSM file. |
| **Tombstone** | LSM marker that a key is deleted. |
| **TID / ctid** | Tuple ID; `(page_no, slot_no)`. |
| **Vacuum** | PG's reclamation of dead tuples. |
| **WAL** | Write-Ahead Log; durability spine of every modern DB. |
| **Write amplification** | Disk bytes written per logical user byte written. |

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
