# Database Storage Engines — A Staff-Level Deep Dive

## 1. The 38 Bytes

Your application sends 38 bytes down a socket:

```sql
SELECT * FROM users WHERE id = 42;
```

Roughly 200 microseconds later, a row comes back. In that 200 µs the database split itself in half and one half answered a question the other half asked.

The asking half is the **query engine**: it reads the bytes off the socket, parses them into a tree, resolves `users` to a real table, picks an access path (probably an index scan on the primary key), and finally calls something that looks like this:

```
tuple = access_method.fetch_by_tid(users_pkey, key=42)
```

That single call crosses into the other half — the **storage engine** — and everything after it is a story about disks, pages, caches, and logs. The query engine asks *what rows do I want?* The storage engine answers *here are those bytes, fast and durable.*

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

Step 6 is a promise we'll cash in two beats. For now: the table can store rows. But to *find* a row by primary key without scanning every page, we need an index.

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

## 6. The Index Problem — What "Find Row 42" Really Costs

The job is small to describe and large to implement: given a key, return a TID in `O(log n)` time, on disk. *On disk* is the constraint that breaks every textbook answer.

Walk the naive options:

| Structure | Lookup | Range scan | Insert | The catch |
|---|---|---|---|---|
| Unsorted array | O(n) | O(n) | O(1) | Lookups linear |
| Sorted array | O(log n) | O(log n + k) | O(n) | Insert rewrites the array |
| Hash table | O(1) | **none** | O(1) | No `ORDER BY`, no `>=`, no prefix |
| In-memory BST | O(log n) | O(log n + k) | O(log n) | `log₂(10⁹) ≈ 30` page reads — every step a cache miss |
| **B+Tree** | **O(log_B n)** | **O(log_B n + k)** | **O(log_B n)** | Wins, and we'll see why |

The trap is the BST row. In RAM, `log₂(10⁹) ≈ 30` hops is fine — 30 nanoseconds. On disk, each hop is a different page, so 30 random reads = 30 × 100 µs = **3 milliseconds per lookup.** Times millions of queries per second, and the index has destroyed the database.

The fix is the central insight of every disk-based index: **on disk, the cost is the number of pages touched, not the number of comparisons.** Pack hundreds of keys into one page, and you descend past hundreds of keys per disk read. That is the B-Tree's whole idea.

---

## 7. The B-Tree's Bet — Fanout Collapses Tree Height

Suppose every internal node holds 200 entries (a realistic fanout for 8 KB pages and 8-byte keys). The height of a tree with `N` leaves becomes `log₂₀₀(N)`. Run the numbers:

| Rows | BST height (log₂) | B-Tree height (log₂₀₀) |
|---|---|---|
| 1,000 | 10 | 2 |
| 1,000,000 | 20 | 3 |
| 1,000,000,000 | 30 | 4 |
| 1,000,000,000,000 | 40 | 5 |

A billion-row B-Tree is four pages deep. The top two levels are tiny — root is one page, second level ~200 pages, totaling under 2 MB — so they almost always live in the buffer pool. **You do one or two real disk reads to find any row.**

That single fact is why B-Trees rule transactional databases. Hash tables match the constant-time lookup but lose range scans. Sorted arrays match range scans but lose inserts. The B-Tree is the structure where every operation stays cheap *because the tree is short.*

Now we look at how the tree actually finds, inserts, and survives splits.

---

## 8. Search — Three Reads, Done

A B+Tree differs from a plain B-Tree in two ways that matter:

- **All values live in the leaves.** Internal nodes are pure routers — separator keys and child pointers, nothing else.
- **Leaves are linked horizontally.** A range scan is "find the start leaf, then walk the sibling chain."

Here's the picture for fanout 4 (in practice, 100–500):

![B+Tree structure and search](./assets/database-storage-engines/05-btree-search.svg)

Search code is six lines:

```
search(tree, key):
    node = tree.root
    while node is internal:
        i = binary_search(node.keys, key)   # find first separator > target
        node = node.children[i]
    return binary_search(node.keys, key)    # leaf: exact match
```

Each step is one page read. With height 4 and the top two levels cached, the cost is **one or two real I/Os.** A hot key — one the buffer pool has touched recently — costs *zero* disk reads; the whole traversal stays in memory.

Inserts are harder, because a leaf can run out of room.

---

## 9. The Split — How A B+Tree Grows Without Falling Over

Most inserts are easy: find the right leaf, write the entry, done. The interesting case is the full leaf.

![B+Tree split on insert](./assets/database-storage-engines/06-btree-split.svg)

```
1. allocate a new leaf page R
2. move the upper half of L's entries into R
3. wire siblings:  L.next = R,  R.next = L.old_next
4. promote R's smallest key K up to the parent as a separator
5. if the parent is now full, split it too — recurse upward
6. if the root splits, create a new root with two children
   — and only here does the tree gain a level
```

Two invariants protect the tree's shape:

- **Every leaf sits at the same depth.** The tree only grows at the root.
- **Every node except the root is at least half full.** This bounds the height to `log_(B/2) N` and prevents pathological under-fill.

Delete is the mirror operation: if a node falls below half-full, either borrow from a sibling or merge with one (and demote the parent's separator). Real engines often skip the merge — they let leaves get sparse and rely on a background reorg (`VACUUM FULL`, `OPTIMIZE TABLE`) rather than rebalancing on every delete. The cost of rebalancing on the hot path exceeds the cost of a slightly wider tree.

The tree handles random inserts gracefully. But the *I/O pattern* of random inserts is another story — and it nearly killed B-Trees in the disk era.

---

## 10. The Write Wall — Why Random B-Tree Inserts Hurt

Imagine a `users(email)` index. Emails are essentially random strings. Every insert lands on a different leaf. With 100 million rows the leaf level alone is hundreds of GB — far larger than any reasonable buffer pool:

```
INSERT (alice@…)  → leaf page 84,239   ← random read, then random write
INSERT (zoe@…)    → leaf page 1,002    ← random read, then random write
INSERT (bob@…)    → leaf page 73,651   ← random read, then random write
…
```

At 10,000 inserts/sec, that's 10,000 random page reads/sec *plus* 10,000 random page writes/sec — past the IOPS budget of any single SSD. The B-Tree's elegance for reads becomes a liability for writes.

There are three rescues, and together they are the second great trick in disk-based databases — *separate the durable write from the data write.*

---

## 11. The WAL — Durability Without The I/O Cost

The fix is to stop writing the modified data page synchronously. Instead, write a tiny **log record** describing the change to an append-only file, fsync *that*, and acknowledge the client. The actual data page gets flushed later, in batches, off the critical path.

```
  client INSERT
       │
       ▼
  [buffer pool]  modify the leaf page in memory; mark it dirty
       │
       ▼
  [WAL]          append "INSERT leaf p=842 slot=17 bytes=..." to the log
       │         fsync()                              ← the ONLY sync I/O
       ▼
  acknowledge to client
       │
       ────  later, in the background  ────
       │
       ▼
  [data files]   flush dirty leaf p=842 back to the heap/index
```

Why this works:

- **Sequential writes are 100× faster than random writes.** The WAL is one file, written end to end. The dirty data pages can wait.
- **Durability is preserved.** Once the WAL fsync returns, the change survives a crash — on recovery, the engine replays WAL records into the data files.
- **Group commit amortizes fsync.** Many concurrent transactions share one fsync, so throughput scales with batch size while latency stays roughly flat.

The WAL is the spine of every relational engine and every LSM. It is the single most important data structure in this article — every other choice bends around it.

But the WAL only solves the *write* side. For reads, the engine needs to keep hot pages out of the disk read path entirely. That's the buffer pool.

---

## 12. The Buffer Pool — Caching The Tree's Top

The buffer pool is the database's own in-process cache of pages, sized in gigabytes and tuned with one knob (`shared_buffers` in PG, `innodb_buffer_pool_size` in MySQL). It sits between the access method and the OS:

```
page = buffer_pool.get(page_no)
if page is None:
    evict a clean page (or write back a dirty one)
    page = pread(fd, 8192, page_no × 8192)
    buffer_pool.put(page_no, page)
pin(page)        # prevent eviction while in use
latch(page)      # short-term mutex for read/write
```

Two protocols layer on top: **pinning** prevents eviction while a query holds the page; **latching** synchronizes concurrent access (latches are not transactional locks — they're held for nanoseconds, not seconds).

Replacement is some flavor of clock-LRU. The hot top of the B+Tree stays resident forever, which is why traversals do most of their work in memory — root and level-2 are always cached, level-3 usually is, only the leaf might miss.

The mirror of the read cache is the **dirty-page write-back path:** pages modified in the buffer pool but not yet on disk. They're flushed when (a) the buffer pool needs to evict one, (b) the background writer rotates through, or (c) a **checkpoint** forces all dirty pages older than a given LSN so the WAL can be truncated.

Buffer pool amortizes reads. WAL amortizes writes. fsync is the only thing on the client's critical path. That's the entire B-Tree write story — without these three, B-Trees would be unusable on disk.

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
