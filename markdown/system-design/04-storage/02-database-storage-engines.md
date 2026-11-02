# Database Storage Engines

## 1. The prompt

> "Design the storage layer of a single-node relational database. A `users` table holds 1 billion rows of about 100 bytes. Point reads by `id` must take under 1 ms, range scans on `id` must work, the table takes 10,000 writes per second, and a power cut must not lose a committed write."

This note builds the answer in seven versions. Each version fixes what broke in the one before it. This is where it ends:

![A storage engine under one SQL query](./assets/database-storage-engines/01-engine-overview.svg)

The query engine (parser, planner, executor) decides which rows it wants. It reaches the storage engine through a few access-method calls:

```text
open_scan(index, range)
fetch(table, tid)
insert(table, tuple)
update(table, tid, tuple)
```

Try these before you read. Each one is answered in the version named after it.

1. Why is a table stored as fixed-size pages instead of one row after another? (v0)
2. How many disk reads does it take to find one row among 1 billion, and why is the answer not 30? (v1, v2)
3. A commit returns before the changed page is on disk. Why is that safe? (v3)
4. The power fails halfway through a page write. What does restart do? (v4)
5. A 2-hour report runs while users update rows. Why does a PostgreSQL table grow, and where does MySQL put the same growth? (v5)
6. When does an LSM tree beat a B+tree, and what does it pay for that? (v6)

## 2. v0: Fixed-size pages and a heap file

![Latency of one random read, by tier](./assets/database-storage-engines/02-latency-tiers.svg)

| Tier | Latency | Relative to DRAM |
|---|---|---|
| L1 cache | 1 ns | 0.01 |
| DRAM | 100 ns | 1 |
| NVMe SSD, random 4 KB read | 50–100 µs | ~1,000 |
| HDD, random read | 5–10 ms | 50,000–100,000 |
| Object store GET (S3) | 10–100 ms | 100,000–1,000,000 |

Three consequences:

- A read that misses memory costs about 1,000 DRAM reads. The engine keeps hot pages in its own cache (v2) so that most reads never reach the disk.
- Sequential I/O is much cheaper than random I/O. An HDD reads ~200 MB/s sequentially but only ~150 random 4 KB reads per second (0.6 MB/s). An NVMe drive reads 3–7 GB/s sequentially; at queue depth 1 it does about 10,000 random 4 KB reads per second (~40 MB/s), and it needs dozens of reads in flight to get near its sequential rate. The WAL (v3) and the LSM tree (v6) both turn random writes into sequential ones.
- The unit of I/O is a block, not a byte. The OS and the drive move 4 KB blocks, and the database moves its own fixed-size pages on top of them: 8 KB in PostgreSQL, SQL Server and Oracle (default), 16 KB in InnoDB. Reading one byte costs a whole page, so pages are packed full.

A fixed page size turns a file into an array: page `n` starts at byte `n × page_size`. Finding a page is one multiplication, and a free page from a delete can hold any later row.

### The slotted page

![PostgreSQL heap page: 8,192 bytes](./assets/database-storage-engines/03-slotted-page.svg)

| Region | Size | Holds |
|---|---|---|
| Page header | 24 B | LSN of the last WAL record applied (v3), checksum, `pd_lower`, `pd_upper` |
| Line pointer array | 4 B per row, grows down | Offset, length and flag bits of each tuple |
| Free space | the rest | Gap between `pd_lower` and `pd_upper` |
| Tuples | grow up from the end | 23 B tuple header (`xmin`, `xmax`, `t_ctid`, flags, null bitmap) plus column data |
| Special space | 0 B on heap pages | Per-index data on index pages, for example B+tree sibling links |

An insert takes a line pointer from the top of the free space and the tuple bytes from the bottom. The page is full when `pd_lower` meets `pd_upper`.

The address of a row is a tuple ID (TID, `ctid` in PostgreSQL): `(page number, slot number)`, 6 bytes. An index stores the TID, not the byte offset. When the engine compacts a page, tuple bytes move and their line pointers get new offsets, but slot numbers stay, so no index entry changes.

```text
row size on disk  ≈ 100 B data + 24 B tuple header (23, aligned) + 4 B line pointer = 128 B
rows per page     ≈ (8,192 − 24) / 128 ≈ 63
1 B rows          ≈ 16 M pages ≈ 130 GB
```

> [!NOTE]
> SQL Server uses the same idea with the directions swapped: rows grow from the header, the slot array grows back from the end. InnoDB keeps the records of a page in a linked list in key order, with a small page directory of slots that each point to a group of 4 to 8 records.

### The heap file

![A table on disk: heap file plus two maps](./assets/database-storage-engines/04-heap-file.svg)

In PostgreSQL a table is one file of pages under `base/<database oid>/<relfilenode>`, split into 1 GB segment files. Rows go wherever there is room, so the file is in insert order, not key order. That unordered file is called a heap.

Two small side files keep the heap usable:

- The free space map (`_fsm`) stores the free bytes of each page in 32-byte steps, in a tree, so an insert finds a page with room without reading the table.
- The visibility map (`_vm`) stores two bits per page. All-visible means every tuple on the page is visible to every transaction, so an index-only scan can skip the heap read. All-frozen means VACUUM can skip the page during freezing (v5).

```text
insert(row):
  1. ask the free space map for a page with enough room
  2. load that page into the buffer pool (v2), pin and latch it
  3. reuse a free line pointer or add one; copy the tuple bytes into the free space
  4. update pd_lower and pd_upper, mark the page dirty
  5. append a WAL record (v3); the page reaches the data file later
```

> [!CAUTION]
> Breaks when: a query asks for `id = 42`. The heap is in insert order, so finding one row means reading all 130 GB: about 45 s at 3 GB/s.

## 3. v1: A B+tree index on the key

![B+tree search for id = 42](./assets/database-storage-engines/05-btree-search.svg)

A B+tree differs from a plain B-tree in two ways. Inner nodes hold only separator keys and child pointers, and every key with its value (a TID, or the row itself in InnoDB) lives in a leaf. Leaves link to their neighbours, so a range scan finds its first key once and then reads leaves left to right.

```text
search(tree, key):
    node = tree.root
    while node is inner:
        i = number of separators in node that are ≤ key
        node = node.child[i]            # one page read
    return binary_search(node.keys, key)
```

### Fanout and tree height

The index must map a key to a TID in a few page reads and keep keys in order for range scans.

| Structure | Lookup | Range scan | Insert | Limit |
|---|---|---|---|---|
| Unsorted array | O(n) | O(n) | O(1) | Every lookup is a full scan |
| Sorted array | O(log n) | O(log n + k) | O(n) | An insert shifts half the file |
| Hash table | O(1) | none | O(1) | No `ORDER BY`, no `>`, no prefix match |
| Binary search tree | O(log₂ n) | O(log₂ n + k) | O(log₂ n) | One key per node: 30 page reads for 10⁹ keys |
| B+tree | O(log_F n) | O(log_F n + k) | O(log_F n) | F = keys per page, in the hundreds |

On disk the cost is pages read, not comparisons. A binary search tree with 1 billion keys is 30 levels deep, and if each node is its own page that is 30 random reads × 100 µs = 3 ms per lookup. A B+tree puts hundreds of keys in each page, so each page read narrows the search by a factor of hundreds.

```text
PostgreSQL index entry for a bigint key ≈ 8 B header (TID + flags) + 8 B key + 4 B line pointer = 20 B
fanout F ≈ 8,168 / 20 ≈ 400
height    = ⌈log_F(N)⌉
```

| Rows | Binary tree height (log₂) | B+tree height, F = 400 |
|---|---|---|
| 1,000 | 10 | 2 |
| 1,000,000 | 20 | 3 |
| 1,000,000,000 | 30 | 4 |
| 1,000,000,000,000 | 40 | 5 |

For 1 billion rows, counted from the bottom:

```text
leaves     1e9 / 400   = 2.5 M pages   = 20 GB
level 2    2.5 M / 400 = 6,250 pages   = 50 MB
level 3    6,250 / 400 = 16 pages
root                     1 page
```

All levels above the leaves fit in 50 MB of memory.

### Insert and split

![Leaf split on INSERT 37 (four keys per leaf)](./assets/database-storage-engines/06-btree-split.svg)

Most inserts find the leaf and add the entry. When the leaf is full:

```text
1. allocate a new leaf R and move the upper half of the entries into it
2. link the leaves: L.next = R, R.next = L's old next
3. insert R's first key into the parent as a new separator
4. if the parent is full, split it the same way; repeat up the tree
5. if the root splits, make a new root with two children
```

The tree gains a level only at step 5, so every leaf stays at the same depth. Every node except the root stays at least half full, which keeps the height at most `log_(F/2) N`.

Fill depends on the key order. Random keys leave pages about 69% full on average (ln 2), so the index takes ~1.45× the space of its entries. Increasing keys always land in the rightmost leaf, and PostgreSQL and InnoDB split that leaf unevenly so the left page stays nearly full (90% in PostgreSQL, set by the index `fillfactor`).

On delete, engines differ. InnoDB merges a page with a neighbour when it drops below `MERGE_THRESHOLD` (50% by default). PostgreSQL never merges; VACUUM removes a page only once it is empty, and `REINDEX` rebuilds a sparse index.

### Heap plus index, or a clustered index

| | PostgreSQL | InnoDB |
|---|---|---|
| Table storage | Heap file; every index is separate | The table is a B+tree on the primary key (clustered index); leaves hold whole rows |
| Index leaf stores | TID | Secondary index: the primary key value |
| Lookup by primary key | Index walk, then one heap page | One tree walk |
| Lookup by secondary key | Index walk, then one heap page | Secondary walk, then a primary key walk |
| Range scan by primary key | Heap pages in insert order, so possibly one per row | Rows already in key order in the leaves |
| Index-only scan | Allowed when the visibility map says the page is all-visible | Allowed when the index covers every column |

> [!WARNING]
> In InnoDB a random primary key (UUIDv4) inserts into a random leaf of the clustered index, splits pages all over the tree, and leaves them about 69% full. Use an increasing key (`BIGINT AUTO_INCREMENT`, UUIDv7) for the clustered index, and keep the primary key short because every secondary index stores a copy of it.

> [!CAUTION]
> Breaks when: every lookup still reads 4 index pages and 1 heap page from disk, 5 × 100 µs = 0.5 ms, even though the top three index levels are the same 50 MB for every query.

## 4. v2: A buffer pool

![Buffer pool: a fixed array of page frames](./assets/database-storage-engines/07-buffer-pool.svg)

The buffer pool is the engine's own cache of pages: a fixed array of page-sized frames plus a hash table from page ID to frame. It is set by one knob, `shared_buffers` in PostgreSQL and `innodb_buffer_pool_size` in InnoDB.

```text
get_page(page_id):
    frame = page_table.get(page_id)
    if frame is none:                                  # miss
        frame = pick_victim()                          # clock sweep or LRU
        if frame.dirty:
            flush WAL up to frame.page_lsn             # v3 rule
            write frame to its data file
        pread(file, frame.bytes, 8192, page_no × 8192)
        page_table.put(page_id, frame)
    frame.pin_count += 1                               # cannot be evicted while > 0
    return frame                                       # caller latches before reading bytes
```

| Term | Meaning | Held for |
|---|---|---|
| Pin | A query is using this frame; do not evict it | The duration of the access |
| Latch | Short read/write mutex on the page bytes | Microseconds |
| Lock | Transaction-level lock on a row or table | Until commit |
| Dirty | Changed in memory, not yet written to the data file | Until write-back |

Replacement policies resist one large scan wiping out the hot pages:

- PostgreSQL uses clock sweep. Each frame has a usage count (at most 5) that every access raises. The hand skips pinned frames, decrements the count of each frame it passes, and reuses the first frame it finds at 0. Large sequential scans use a small ring of frames instead of the whole pool.
- InnoDB uses an LRU list split into a young part and an old part (the old part is 3/8 of the list). New pages enter at the head of the old part and move to the young part only if they are read again more than 1 s later, so one table scan does not evict the hot set.

Sizing differs because PostgreSQL reads through the OS page cache and InnoDB usually bypasses it with `O_DIRECT`:

| Engine | Typical size | Rest of RAM |
|---|---|---|
| PostgreSQL `shared_buffers` | ~25% of RAM | OS page cache acts as a second cache level |
| InnoDB buffer pool | 50–80% of RAM on a dedicated server | Connections, sort buffers, OS |

For the prompt (130 GB heap, 20 GB index, 64 GB RAM), the 50 MB of inner index pages and the hot rows stay in memory:

```text
hot key      all pages cached                     ~10–30 µs
cold key     inner levels cached; leaf + heap miss  2 × 100 µs ≈ 200 µs
```

Dirty pages leave the pool in three ways: the pool evicts one, the background writer writes some ahead of time, or a checkpoint (v3) writes all of them.

> [!CAUTION]
> Breaks when: a changed page exists only in memory and the power fails. Writing every changed page at commit time instead costs a random 8 KB write per page per commit, and a crash in the middle of an 8 KB write leaves a torn page: part new bytes, part old.

## 5. v3: A write-ahead log and group commit

![Commit path: one WAL fsync for three transactions](./assets/database-storage-engines/08-wal-group-commit.svg)

The write-ahead log (WAL) is an append-only file of change records. Each record has a log sequence number (LSN), its byte position in the log. A change updates the page in the buffer pool, appends a WAL record, and stamps the record's LSN in the page header. Two rules make this durable:

> [!IMPORTANT]
> 1. Write-ahead: a data page may be written to disk only after the WAL is durable up to that page's LSN.
> 2. Commit: a commit returns only after its commit record is durable (`fsync`).

The commit pays one sequential `fsync` instead of random writes of every page it touched. The data pages reach their files later, and one page write can carry many changes.

```text
commit latency floor = one WAL fsync
  enterprise NVMe with power-loss protection     ~20–100 µs
  cloud block volume (EBS, Persistent Disk)      ~0.5–2 ms
  drive that must flush a volatile write cache   ~1–10 ms
```

Group commit makes one `fsync` cover every commit record already in the WAL buffer. With 1 ms per `fsync`, commits that wait for their own flush top out at 1,000 per second. The prompt asks for 10,000 writes per second, so at least 10 commits must share each flush. PostgreSQL does this on its own, because one flush covers all records up to the flushed LSN; `commit_delay` makes it wait a few microseconds for more commits to join. MySQL also groups binlog and redo log flushes.

### Settings that trade durability for latency

| Setting | Behaviour | Loses on crash |
|---|---|---|
| PostgreSQL `synchronous_commit = on` (default) | Commit waits for the WAL flush | Nothing committed |
| PostgreSQL `synchronous_commit = off` | Commit returns before the flush | Up to 3 × `wal_writer_delay` (600 ms by default); no corruption |
| PostgreSQL `fsync = off` | No flushes at all | Anything, including a corrupt cluster |
| InnoDB `innodb_flush_log_at_trx_commit = 1` (default) | Write and flush the redo log at each commit | Nothing committed |
| InnoDB `innodb_flush_log_at_trx_commit = 2` | Write to the OS at commit, flush about once per second | ~1 s on an OS crash or power loss; nothing if only `mysqld` crashes |
| InnoDB `innodb_flush_log_at_trx_commit = 0` | Write and flush about once per second | ~1 s even if only `mysqld` crashes |
| MySQL `sync_binlog = 1` | Flush the binlog at each commit | Needed with the redo setting `1` so replicas agree with the primary |

### Torn pages

A page is 8 or 16 KB, but the drive guarantees atomic writes of only 512 B or 4 KB. Redo cannot repair a page that is half old and half new, so each engine keeps a whole copy:

- PostgreSQL `full_page_writes = on` (default): the first change to a page after each checkpoint logs the entire page image in the WAL. Recovery restores that image and then applies later records.
- InnoDB doublewrite buffer: pages are written to a doublewrite area and flushed there first, then written in place. After a crash, a torn page is restored from its doublewrite copy.

### Checkpoints

A checkpoint writes every dirty page to its data file, then records a redo point in the WAL. Recovery starts from the latest redo point, and WAL before it can be recycled or archived.

| PostgreSQL setting | Default | Effect |
|---|---|---|
| `checkpoint_timeout` | 5 min | Longer: fewer full-page images and less write I/O, slower recovery |
| `max_wal_size` | 1 GB | A checkpoint also starts when this much WAL accumulates |
| `checkpoint_completion_target` | 0.9 | Spreads the page writes over 90% of the interval to avoid I/O spikes |

The same WAL stream feeds replicas and point-in-time recovery; see [Replication](../05-scaling-data/01-replication.md).

> [!WARNING]
> On Linux, a failed `fsync` could mark the dirty pages clean and let the next `fsync` report success, so the lost write went unnoticed. Since the 2019 minor releases, PostgreSQL treats a failed data-file `fsync` as fatal (PANIC) and recovers from the WAL instead of retrying.

> [!CAUTION]
> Breaks when: the power fails. The data files now hold some pages written after the last checkpoint and miss others, and some written pages contain changes from transactions that never committed.

## 6. v4: Crash recovery

![Restart after a crash: three passes over the WAL](./assets/database-storage-engines/09-crash-recovery.svg)

Two choices from v2 and v3 decide what recovery must do:

| Policy | Meaning | Recovery needs |
|---|---|---|
| Steal | A dirty page holding uncommitted changes may be written to disk (to free a frame) | Undo |
| No-force | A commit does not write its pages to disk | Redo |

Almost every engine uses steal and no-force, because the alternatives tie buffer pool size to transaction size or make each commit write every page it touched. ARIES (Mohan et al., [ACM TODS 1992](https://dl.acm.org/doi/10.1145/128765.128770)) is the recovery algorithm built for that pair:

```text
1. Analysis   read the WAL forward from the last checkpoint's redo point;
              rebuild the list of in-flight transactions and dirty pages
2. Redo       re-apply every record whose LSN is newer than the page's LSN,
              including records of transactions that will be rolled back
3. Undo       roll back each in-flight transaction, newest record first,
              writing a compensation log record (CLR) for each step
```

- Redo is idempotent: the LSN in each page header says which records the page already has.
- A CLR records that a step was undone. A crash during undo does not repeat that step on the next restart.
- Restart time grows with the WAL written since the redo point. `checkpoint_timeout` and `max_wal_size` set that bound.

InnoDB, SQL Server and DB2 follow ARIES. InnoDB applies the redo log, opens for connections, and rolls back unfinished transactions from the undo log in the background.

> [!IMPORTANT]
> PostgreSQL recovery is redo only. An update writes a new tuple instead of changing the old one (v5), so an uncommitted transaction leaves tuples whose `xmin` is never marked committed in the commit log (`pg_xact`). Readers treat them as invisible, and VACUUM removes them later.

> [!CAUTION]
> Breaks when: a 2-hour report reads rows that users keep updating. With only locks, the report's read locks block every update to the rows it has read, and an update's write lock blocks every reader of that row.

## 7. v5: Multiple row versions (MVCC)

![Where old row versions live: PostgreSQL vs InnoDB](./assets/database-storage-engines/10-mvcc-postgres-vs-innodb.svg)

Multi-version concurrency control keeps old versions of a row until no running transaction needs them. A reader uses a snapshot, the set of transactions that had committed when the snapshot was taken, and sees the newest version written by one of them. A writer adds a new version instead of waiting for readers. Readers do not block writers and writers do not block readers; two writers on the same row still wait for each other's row lock.

Below is where each engine stores versions and what cleanup costs. The visibility rule and isolation anomalies are in [Transaction Isolation and MVCC](../06-consistency/01-transaction-isolation-and-mvcc.md).

### PostgreSQL: versions in the heap

Every tuple header carries:

| Field | Meaning |
|---|---|
| `xmin` | ID of the transaction that created this version |
| `xmax` | ID of the transaction that deleted or replaced it; 0 if none |
| `t_ctid` | TID of the next newer version, or its own TID if it is the newest |

`UPDATE users SET email = 'c@x' WHERE id = 42` by transaction 150:

```text
1. take the row lock on the current version (slot 2)
2. write a new tuple: xmin = 150, xmax = 0             → slot 3
3. set slot 2: xmax = 150, t_ctid = (12, 3)
4. add an entry pointing at slot 3 to every index, unless the update is HOT
```

A heap-only tuple (HOT) update skips step 4. It applies when no indexed column changed and the new version fits on the same page. The index keeps pointing at the first slot of the chain, and a reader follows `t_ctid` within the page. A table `fillfactor` below 100 leaves room on each page for HOT updates.

Dead versions stay until cleanup:

- Page pruning removes dead HOT versions whenever a later access finds the page short of space. It needs no VACUUM.
- VACUUM removes dead tuples that no snapshot can see, removes their index entries, frees their line pointers, and updates the free space map and the visibility map.
- Freezing: transaction IDs are 32 bits and compared modulo 2³², so only about 2 billion transactions can be ordered at once. VACUUM marks old tuples frozen (visible to all). Autovacuum starts an anti-wraparound VACUUM when a table's oldest unfrozen ID is 200 million transactions old (`autovacuum_freeze_max_age`). If freezing still falls behind, PostgreSQL refuses new transaction IDs until a VACUUM finishes.

The oldest running snapshot sets the cleanup horizon. One transaction left open for hours keeps every version written since it began, so tables and indexes grow, and scans read pages full of dead tuples.

### InnoDB: newest version in place, older ones in undo

Each clustered index record carries `DB_TRX_ID` (6 B, the last transaction to change it) and `DB_ROLL_PTR` (7 B, a pointer to the undo record holding the previous version). An update writes the old values into an undo log record, then changes the row in place (or deletes and reinserts it within the page if it no longer fits). A reader whose read view is older than `DB_TRX_ID` follows `DB_ROLL_PTR` and applies undo records until it reaches a version it may see.

Secondary indexes hold no version information. An update to an indexed column delete-marks the old entry and inserts a new one; a reader that finds an entry checks the clustered record to decide whether it is visible. The purge thread removes undo records and delete-marked entries once no read view needs them.

| | PostgreSQL | InnoDB |
|---|---|---|
| Update writes | A new tuple; new index entries unless HOT | Row in place plus an undo record |
| Old versions live in | The heap, next to live rows | Undo logs in undo tablespaces |
| Reader reaches an old version by | Following index entries and `t_ctid` | Applying undo records backwards from the current row |
| Cleanup | Page pruning, VACUUM, freezing | Purge threads |
| Long-running transaction causes | Heap and index bloat; dead tuples scanned | Undo growth (history list length); old-snapshot reads apply long undo chains |
| Rollback | Nothing to undo: the tuples become invisible | Apply undo records to the rows |
| Watch | `n_dead_tup`, oldest `backend_xmin`, `age(datfrozenxid)` | `History list length` in `SHOW ENGINE INNODB STATUS` |

> [!CAUTION]
> Breaks when: the workload is mostly inserts and updates on random keys into an index far larger than memory. Each insert reads one random leaf and later writes the whole 8 KB page back for a ~100 B change, and a non-HOT PostgreSQL update also adds an entry to every index.

## 8. v6: A log-structured merge tree (LSM)

![LSM tree: writes go to memory, then to immutable sorted files](./assets/database-storage-engines/11-lsm-write-and-read.svg)

An LSM tree never updates a page in place. Writes go to a sorted structure in memory, full memory buffers are written out as sorted immutable files, and background compaction merges files into larger ones level by level. The first design is from O'Neil et al., 1996; LevelDB, RocksDB, Cassandra, ScyllaDB, HBase and Pebble (CockroachDB) use it. [LSM Trees](03-lsm-trees.md) covers the parts in depth: memtable, SSTable layout, compaction strategies, tombstones and the MANIFEST.

```text
put(k, v):
    append (seq, k, v) to the WAL        # sequential; fsync with group commit
    insert into the memtable             # in-memory skip list
    ack

when the memtable reaches write_buffer_size (64 MB in RocksDB):
    freeze it, start a new one
    write the frozen one as one sorted file in L0     # sequential
    delete the WAL segment it covered

compaction (background):
    merge overlapping files into the next level, keep the newest version
    of each key, drop deleted and overwritten entries when it is safe
```

| Level | Key ranges of its files | Size (RocksDB defaults) |
|---|---|---|
| L0 | Overlap; one file per flush | Compaction starts at 4 files |
| L1 | Disjoint | 256 MB (`max_bytes_for_level_base`) |
| L2, L3, … | Disjoint | 10× the level above |

A point read checks the memtable, the frozen memtable, every L0 file newest first, and then the one file per level whose key range covers the key. The first entry found for the key wins. Each file has a bloom filter in memory that answers "definitely absent" or "maybe present", so most files are ruled out without a disk read:

```text
false-positive rate   p ≈ (1 − e^(−k·n/m))^k,  best k = (m/n) · ln 2
10 bits per key       p ≈ 0.8%   (k = 7)
16 bits per key       p ≈ 0.05%  (k = 11)
missing key, 10 files at 1%  → 0.1 disk reads expected
```

Range scans get no help from bloom filters: they merge one iterator per level plus one per L0 file. More on the filter itself is in [Bloom Filters](../09-specialized-structures/01-bloom-filters.md).

### Updates, deletes and snapshots

An update is a newer write of the same key. A delete writes a tombstone, a marker that hides older values of the key. Every write gets a sequence number (56 bits in RocksDB). A snapshot is a sequence number, and a read with a snapshot ignores entries newer than it. That is the LSM form of MVCC: there is no VACUUM, and compaction drops an old version or tombstone once no snapshot needs it and no older copy of the key remains in a lower level. RocksDB's `DeleteRange` writes one range tombstone instead of one tombstone per key.

### Where the cost goes

![Bytes written for one 100-byte insert with a random key](./assets/database-storage-engines/12-random-insert-cost.svg)

| Measure | B+tree, in-place pages | LSM, leveled | LSM, tiered |
|---|---|---|---|
| Write amplification (bytes written per byte changed) | Page size / bytes changed per page between write-backs: a few × for increasing keys, up to ~80× (8 KB / 100 B) for random keys; plus WAL and full-page images | ~10–30× | Lower than leveled |
| Kind of write I/O | Random page writes | Sequential | Sequential |
| Disk reads per point read | 1–2 (inner levels cached) | ~1 with bloom filters | Several: more files per level |
| Range scan | Follow the leaf chain | Merge one iterator per level | Merge many files |
| Space amplification | ~1.3–1.5× (pages ~70% full after random inserts) | ~1.1× | ~2× or more; a full compaction needs free space equal to the data |

The LSM tree takes random-key writes as sequential I/O and keeps compressed files dense. It pays with compaction I/O in the background, more work per read, and stalls when compaction falls behind. RocksDB slows writes at 20 L0 files and stops them at 36.

> [!NOTE]
> Facebook moved its main MySQL user database from InnoDB to MyRocks (MySQL on RocksDB) to cut storage space and bytes written to flash ([VLDB 2020](https://www.vldb.org/pvldb/vol13/p3217-matsunobu.pdf)).

### Choosing an engine

| Workload | Engine shape | Examples |
|---|---|---|
| OLTP: point reads, small updates, joins | B+tree with WAL and MVCC | PostgreSQL, MySQL/InnoDB, SQL Server, Oracle |
| Write-heavy events, logs, metrics, time series | LSM | Cassandra, ScyllaDB, RocksDB, HBase |
| Distributed SQL with strong consistency | Raft or Paxos per key range, LSM per replica | CockroachDB (Pebble), TiDB (TiKV on RocksDB), YugabyteDB (DocDB on RocksDB), Spanner |
| Analytical scans and aggregates | Columnar files, merged in the background | ClickHouse (MergeTree), DuckDB, BigQuery, Snowflake |
| Embedded in the application process | B+tree or LSM | SQLite (B+tree), RocksDB (LSM) |
| Cache where loss is acceptable | In-memory structures, not pages | Redis; see [Redis Internals](04-redis-internals.md) |

| Engine | Table storage | Indexes | Old versions | Cleanup |
|---|---|---|---|---|
| PostgreSQL | Heap of slotted pages | B+tree, GIN, GiST, BRIN; leaves hold TIDs | Tuples in the heap (`xmin`/`xmax`) | Pruning, autovacuum |
| InnoDB | Clustered B+tree on the primary key | Secondary B+trees; leaves hold primary keys | Undo log | Purge threads |
| RocksDB | LSM of sorted files | None built in; the application writes index keys | Sequence numbers | Compaction |
| Cassandra | LSM per table; rows placed by `hash(partition key)`, sorted by clustering key inside a partition | Local secondary indexes on each node | Timestamps per cell | Compaction; tombstones kept for `gc_grace_seconds` (10 days) |

Newer hardware changes the constants, not these designs. Fast NVMe makes random reads cheap, so B+trees can keep larger working sets on disk; LSM trees still write fewer bytes, which matters for flash wear. Object storage as primary storage (Iceberg, Delta Lake, Hudi) uses immutable files plus a metadata log. Shared-storage databases (Aurora, Neon) send only the WAL from compute to a storage service that rebuilds pages from it.

## 9. Incidents

Read the symptom, guess the cause, then open the answer.

### Table size doubles while the row count stays flat

`pg_total_relation_size` grows every day; `n_dead_tup` is in the millions; one session shows `idle in transaction` for 9 hours.

<details><summary>Cause and fix</summary>The open transaction holds back the cleanup horizon, so VACUUM cannot remove any version written since it began. Set `idle_in_transaction_session_timeout`, alert on the oldest `backend_xmin` and on the age of replication slots, and use `pg_repack` or `VACUUM FULL` to shrink the bloated table afterwards (v5).</details>

### PostgreSQL refuses writes with "database is not accepting commands to avoid wraparound data loss"

`age(datfrozenxid)` had climbed past a billion for weeks.

<details><summary>Cause and fix</summary>Freezing fell behind: autovacuum was blocked by a long transaction or a stale replication slot, or throttled too hard on a huge table. Remove the blocker and run VACUUM. Alert on `age(datfrozenxid)` well before 1 billion (v5).</details>

### MySQL undo grows to 100 GB and queries on hot rows slow down

`History list length` in `SHOW ENGINE INNODB STATUS` rises from thousands to tens of millions.

<details><summary>Cause and fix</summary>A long transaction keeps an old read view open, so purge cannot drop undo records, and readers apply long undo chains. End or time out the transaction; alert on history list length (v5).</details>

### Commit latency jumps every 5 minutes

p99 commit time spikes at the times of the "checkpoint starting" lines in the log (`log_checkpoints`); disk write throughput spikes with it.

<details><summary>Cause and fix</summary>Each checkpoint writes all dirty pages at once, and right after it every first change to a page logs a full-page image. Raise `checkpoint_completion_target` and `max_wal_size`, and lengthen `checkpoint_timeout` if the longer recovery is acceptable (v3).</details>

### Rows committed just before a power cut are missing

The application logged a successful commit; after restart the rows are gone; no error was reported.

<details><summary>Cause and fix</summary>Something acknowledged a write that was not durable: `synchronous_commit = off`, `innodb_flush_log_at_trx_commit = 0` or `2`, `fsync = off`, or a drive with a volatile write cache that ignores flush requests. Restore the durable settings and use drives with power-loss protection (v3).</details>

### Restart after a crash takes 20 minutes

The server log shows "redo starts at" followed by a long replay; the WAL directory held tens of GB.

<details><summary>Cause and fix</summary>Checkpoints were far apart (`max_wal_size` set very high, or checkpoints stalled), so recovery replays all WAL since an old redo point. Bound the WAL between checkpoints to the restart time you can accept (v4).</details>

### Reads are 10× slower for 30 minutes after every restart

Buffer cache hit ratio starts near 0 and recovers slowly; disk read IOPS are at the drive's limit.

<details><summary>Cause and fix</summary>The buffer pool starts empty, so every hot page is a disk read. Save and reload the list of cached pages: `pg_prewarm` with autoprewarm, or `innodb_buffer_pool_dump_at_shutdown` and `innodb_buffer_pool_load_at_startup` (v2).</details>

### Inserts slow down as an InnoDB table grows

Insert latency rises with table size; page splits per second are high; the table takes ~1.5× the space of its rows.

<details><summary>Cause and fix</summary>The primary key is a random UUID, so each insert reads a random leaf of the clustered index that no longer fits in memory and splits pages all over the tree. Use an increasing key such as `BIGINT AUTO_INCREMENT` or UUIDv7 (v1).</details>

### Writes stall on a RocksDB node

Write latency jumps to seconds; the log shows "Stalling writes because of too many level-0 files".

<details><summary>Cause and fix</summary>Flushes add L0 files faster than compaction merges them into L1. Add compaction threads or disk bandwidth, raise the rate limiter, or reduce the write rate. Alert on L0 file count and pending compaction bytes before the slowdown trigger (v6).</details>

### Reads slow down after a bulk delete in Cassandra

Read latency rises on one table; logs warn about reading thousands of tombstones per query.

<details><summary>Cause and fix</summary>Each deleted row left a tombstone, and reads must scan past them until compaction removes them after `gc_grace_seconds`. Delete whole partitions or use range deletes, model data so deletes expire by time window, and watch tombstones per read (v6).</details>

## 10. Interview Use

Bring this in when the interviewer asks what is under the database you chose: why reads are fast, why writes are durable, why a table bloats, or why to pick Cassandra over PostgreSQL.

| The interviewer asks | Good answer | Staff answer adds |
|---|---|---|
| "Walk me through `SELECT … WHERE id = 42`." | Index lookup, then fetch the row | Inner levels are 50 MB for 1 B rows and stay cached; cold read = 1 leaf + 1 heap page ≈ 200 µs, hot ≈ 30 µs; index-only scan skips the heap when the visibility map allows |
| "Why a B+tree and not a hash or a binary tree?" | Ranges and O(log n) | Cost is pages, not comparisons: fanout ~400 gives height 4 for 1 B rows vs 30 for a binary tree; a hash index has no range scan |
| "How is a commit durable if pages are written later?" | WAL | Write-ahead and commit rules; one fsync per group of commits; full-page writes or doublewrite for torn pages; fsync failure means PANIC and recover |
| "What happens after a crash?" | Replay the log | Steal plus no-force needs redo and undo; ARIES analysis, redo, undo with CLRs; PostgreSQL is redo only; restart time is bounded by the checkpoint interval |
| "Why does PostgreSQL need VACUUM?" | Updates leave dead tuples | Long transactions hold back the horizon; 32-bit transaction IDs need freezing; InnoDB moves the same cost to undo and purge |
| "B+tree or LSM for 1 M events per second?" | LSM, because writes are sequential | Random-key insert: ~80× bytes as random writes vs 10–30× sequential; LSM pays in compaction backlog, L0 stalls, read and range-scan work, tombstones |
| "Clustered or heap table?" | InnoDB clusters on the primary key | Secondary lookups walk two trees; keep the key short and increasing; random UUIDs split pages everywhere |

| Problem | What this note supplies |
|---|---|
| [Object Storage (S3)](../10-problems/08-object-storage.md) | A sorted metadata index on an LSM per shard, so `LIST prefix` is a range scan |
| [News Feed](../10-problems/02-read-heavy-feeds.md) | Post store on Cassandra: LSM writes, partition plus clustering key layout, tombstones |
| [Ticket and Inventory Reservation](../10-problems/07-scarce-resource-reservation.md) | Row locks and versions under `SELECT … FOR UPDATE` and conditional updates |

For an open "design the storage layer of a key-value store" prompt, walk the versions in order: access pattern (point only, or ranges), structure (B+tree or LSM by write shape), page format, WAL and group commit, buffer pool, MVCC and its cleanup, compaction or vacuum, recovery, replication from the WAL, and the failure modes in section 9.

Mistakes that cost points:

- Saying B+trees have low write amplification. They write a whole page for a small change; their problem with random keys is random I/O and bytes per change.
- Leaving out the WAL fsync as the floor of commit latency.
- Treating MVCC as free, with no mention of VACUUM, purge, or long transactions.
- Choosing an LSM store without mentioning compaction backlog, read amplification, or tombstones.

## 11. Cheat card

```text
v0 pages + heap   8 KB PG / 16 KB InnoDB; 24 B header, 4 B line ptr,   → find id=42 = scan 130 GB
                  23 B tuple hdr; TID = (page, slot), 6 B; FSM, VM
v1 B+tree         fanout ~400 → height 4 for 1e9; inner levels 50 MB;   → 5 disk reads per lookup
                  split upward, ~69% fill on random keys; InnoDB clusters on PK
v2 buffer pool    frames + page table; pin, latch, dirty; clock sweep /  → dirty pages lost on crash,
                  LRU with old sublist; PG ~25% RAM, InnoDB 50–80%          torn pages
v3 WAL            write-ahead + commit rules; commit = 1 fsync, grouped; → crash leaves mixed pages
                  full-page writes / doublewrite; checkpoint 5 min, 1 GB
v4 recovery       steal + no-force → ARIES analysis, redo, undo + CLRs;  → readers vs writers block
                  PG redo only; restart time ∝ WAL since redo point
v5 MVCC           PG: tuples with xmin/xmax, HOT, VACUUM, freeze at 200M; → random-key writes: 8 KB
                  InnoDB: in place + undo, purge, history list length       per 100 B, random I/O
v6 LSM            WAL + memtable → L0 → L1 256 MB → ×10; bloom 10 bits ≈ 1%;
                  write amp 10–30× sequential; stalls at 20/36 L0 files; tombstones
```

## 12. Related Notes

- [Storage Families](01-storage-families.md): choosing a database family from the access pattern.
- [LSM Trees](03-lsm-trees.md): memtable, SSTables, compaction strategies, tombstones, and the MANIFEST in depth.
- [Index Fundamentals](../03-data-modeling/07-index-fundamentals.md): composite, covering, and partial indexes on top of the B+tree here.
- [Transaction Isolation and MVCC](../06-consistency/01-transaction-isolation-and-mvcc.md): snapshots, the visibility rule, and isolation anomalies.
- [Replication](../05-scaling-data/01-replication.md): shipping the WAL to followers.
- [Bloom Filters](../09-specialized-structures/01-bloom-filters.md): the filter in front of each SSTable.
- [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md): caches outside the database's buffer pool.
- [B+ Tree](../../dsa/b-plus-tree.md): the data structure with code, splits, and merges.

### Further reading

- Hellerstein, Stonebraker, Hamilton, [Architecture of a Database System](https://dsf.berkeley.edu/papers/fntdb07-architecture.pdf) (2007): the layers of a relational engine.
- Goetz Graefe, *Modern B-Tree Techniques* (2011).
- O'Neil, Cheng, Gawlick, O'Neil, *The Log-Structured Merge-Tree* (1996).
- Mohan et al., *ARIES* (1992).
- Martin Kleppmann, *Designing Data-Intensive Applications*, chapter 3.
- CMU 15-445 lecture notes and videos (Andy Pavlo).
- PostgreSQL source: `src/backend/access/heap`, `src/backend/access/nbtree`, `src/backend/access/transam/xlog.c`.
