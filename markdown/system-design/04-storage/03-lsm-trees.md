# LSM Trees

## 1. The prompt

> "Design the storage engine for one node of a key-value store. It takes 100,000 writes per second of ~200-byte records, serves point reads in a few milliseconds, and must not lose an acknowledged write when the power fails."

This note builds the answer in seven versions. Each version fixes what broke in the one before it. This is where it ends:

![An LSM tree: write path, levels, and read order](assets/lsm-trees/01-architecture.svg)

Engines built this way: LevelDB, RocksDB, Pebble (CockroachDB), TiKV and YugabyteDB (both on RocksDB), Cassandra, ScyllaDB, HBase, and Bigtable.

Try these before you read. Each one is answered in the version named after it.

1. Why not update B-tree pages in place at this write rate? (v0)
2. What makes a write durable, and how do 100,000 writes per second share one fsync? (v1)
3. Why is the memtable a skiplist and not a hash map? (v1)
4. How does a GET for a missing key avoid reading ten files? (v3)
5. Why does a delete write a record, and when is the disk space freed? (v5)
6. After a crash in the middle of a compaction, how does the engine know which files are live? (v6)

## 2. v0: An append-only log

![An append-only log of key-value records](assets/lsm-trees/02-append-log.svg)

A B-tree updates pages in place. A 200-byte write dirties a whole page (8 KB in PostgreSQL, 16 KB in InnoDB) somewhere in the file, so writes to random keys become random page writes:

```text
100,000 writes/s, each on a different 16 KB page  = 1.6 GB/s of random page writes
100,000 writes/s × 200 B appended to one file      = 20 MB/s sequential
```

Sequential writes are cheaper on every device. A 7,200 RPM disk does 100 to 200 random writes per second but streams 150 to 250 MB/s. On an SSD, small random writes force the flash translation layer to garbage-collect erase blocks, which multiplies physical writes and wears the drive. [Database Storage Engines](02-database-storage-engines.md) covers the B-tree path and the full B-tree vs LSM comparison.

v0 appends every write to one file. A DELETE appends a DEL record. A GET scans backward from the end, and the first record for the key is the newest one.

Bitcask (Riak) adds an in-memory hash map from key to file offset, so a GET is one seek. Every key must then fit in RAM, and a hash map cannot serve range scans.

> [!CAUTION]
> Breaks when: the log grows. A GET costs O(n) records, and old versions stay forever. Keep recent writes sorted by key so a lookup can search instead of scan.

## 3. v1: WAL and a sorted memtable

![One write group: three PUTs, one fsync](assets/lsm-trees/03-group-commit.svg)

v1 keeps the log from v0 only for recovery and calls it the write-ahead log (WAL). Reads go to the memtable, a sorted structure in RAM. A write:

```text
1. encode {seq, type, key, value}; append it to the WAL
2. fsync the WAL, if the write asks for durability
3. insert into the memtable
4. acknowledge the client
```

On restart, replaying the WAL rebuilds the memtable.

### What makes a write durable

A write survives a power loss only when its WAL record has been fsynced. The defaults do not always do that:

| Engine | Default | Effect |
|---|---|---|
| RocksDB, LevelDB | `WriteOptions.sync = false` | WAL goes to the OS page cache. Survives a process crash, not a power loss. |
| RocksDB, LevelDB | `sync = true` | fsync (fdatasync) before the ack, once per write group |
| Cassandra | `commitlog_sync: periodic`, every 10 s | Acks before the fsync and relies on other replicas to cover one node's power loss |
| Cassandra | `batch` or `group` | fsyncs before the ack |

> [!WARNING]
> With RocksDB defaults, a power cut can lose writes the engine already acknowledged. The prompt says "no acknowledged write lost", so set `sync = true`.

### Group commit

One fsync per write caps throughput at the fsync rate:

```text
fsync on NVMe          ≈ 20 µs with power-loss protection; up to a few ms without
at 100 µs per fsync    → at most 10,000 synced writes/s per WAL
100,000 writes/s       → each fsync must cover ≥ 10 writes
```

RocksDB groups writers. Writers that arrive while a sync is running queue up. The first one in the queue becomes the leader, appends all queued records in one write, and syncs once. Then each writer inserts into the memtable (concurrently when `allow_concurrent_memtable_write = true`, the default) and is acknowledged. Each writer waits a little longer; the WAL does one fsync per group instead of one per write. PostgreSQL's `commit_delay` grows groups the same way by waiting briefly before the flush.

### Why the memtable is a skiplist

The memtable must stay sorted (a flush writes keys in order; range scans walk them in order) and accept many concurrent inserts.

| Structure | Sorted | Concurrent insert | Result |
|---|---|---|---|
| Hash map | No | Easy | Cannot flush in order or scan a range |
| Red-black tree | Yes | Rotations change nodes far from the insert; needs locks | Contention on every write |
| Sorted array | Yes | O(n) shift | Too slow |
| Skiplist | Yes | Changes only the predecessors' `next` pointers; lock-free with CAS | Used by LevelDB, RocksDB, Cassandra |

![Searching a skiplist for 38](assets/lsm-trees/04-skiplist.svg)

A skiplist is a sorted linked list with extra levels of links. Each new node gets a random height: it rises one more level with probability p. Level i then holds about n·pⁱ nodes, so a search skips about 1/p nodes per level and takes O(log n) expected steps. Search starts at HEAD's top level, moves right while the next key is smaller than the target, and drops a level otherwise.

Insert runs the same search and records the last node visited on each level, the predecessors. It draws the new node's height, then links the node bottom-up: at each level, `new.next = pred.next`, then `pred.next = new` (a CAS in the lock-free version). Because level 0 is linked first, a reader that finds the node on a higher level can always reach it on level 0. Nothing is rebalanced, and inserts at different keys change different pointers.

LevelDB and RocksDB use p = 1/4 and a maximum height of 12:

```text
expected pointers per node   1/(1−p)            p = 1/2: 2      p = 1/4: 1.33
expected search comparisons  (1/p)·log_{1/p} n  p = 1/2: 2·log₂ n   p = 1/4: 2·log₂ n
```

p = 1/4 saves a third of the pointer memory at the same expected search cost, with more variance per search.

| Engine | Memtable |
|---|---|
| RocksDB | `InlineSkipList`: nodes in an arena, concurrent inserts. After a flush the whole arena is freed at once. |
| LevelDB | Skiplist with one writer at a time (writers queue on a mutex); readers take no lock |
| Cassandra | `ConcurrentSkipListMap` on the JVM heap; 5.0 adds a trie-based memtable as an option |

RocksDB's `write_buffer_size` (memtable size) defaults to 64 MB. At 20 MB/s of user data plus per-entry overhead, it fills in about 3 s.

> [!CAUTION]
> Breaks when: the memtable reaches its size limit. RAM is finite, and a large WAL makes restart slow. Write the memtable to disk as a sorted file.

## 4. Flush to immutable SSTables

The engine writes each full memtable to disk as a sorted, read-only file called an SSTable, then deletes the WAL that covered it. At the prompt's 20 MB/s, a 64 MB memtable (RocksDB's default `write_buffer_size`) fills about every 3 s.

### Sealing and flushing a memtable

![Sealing and flushing a memtable](assets/lsm-trees/05-seal-and-flush.svg)

The grey parts are the memtable and WAL from section 3, and they keep the same job: every write goes to both. The blue parts are new. The immutable memtable is a full memtable that takes no more writes, and the SST files hold flushed memtables on disk. WAL 7 is the old log, kept until its memtable is on disk.

| Step | What happens | Why |
|---|---|---|
| 1 | The active memtable passes 64 MB. Under a short mutex, the engine marks it immutable, creates a new active memtable, and opens WAL 8. | No data is copied, so writes wait only for a pointer swap. |
| 2 | A background thread writes the immutable memtable to SST 4 in key order and fsyncs the file. | The skiplist from section 3 is already sorted, so the flush is one sequential pass. |
| 3 | The engine records SST 4 in the MANIFEST (section 8), frees the immutable memtable, and deletes WAL 7. | Every record in WAL 7 is now in SST 4, so a restart no longer needs it. |
| 4 | A GET checks the active memtable, the immutable memtable, then the SST files from newest to oldest. It returns the first record it finds. | A newer record for a key replaces every older one. |

The flush must keep up with the write rate:

```text
64 MB every 3 s  ≈  21 MB/s of sequential writes
```

> [!WARNING]
> If the next memtable fills before the flush ends, RocksDB holds two full memtables. That is the default `max_write_buffer_number` of 2, and the engine stops accepting writes until the flush finishes.

### Sequence numbers

![Internal key: user key, then 8 bytes with a 56-bit sequence number and an 8-bit type](assets/lsm-trees/05b-internal-key.svg)

Step 4 relies on knowing which record is newer. The engine gives every write a sequence number, one higher than the last. RocksDB and LevelDB store it in the internal key: the user key, then 8 bytes holding a 56-bit sequence number and an 8-bit type (PUT, DELETE, and others).

Entries sort by user key ascending, then by sequence number descending, so the newest version of a key comes first inside a file and in any merge.

Example: `user:42` was written at seq 120 and flushed to SST 1. It was rewritten at seq 900 and flushed to SST 4. The GET in step 4 reaches SST 4 first, returns the seq 900 value, and never opens SST 3, SST 2 or SST 1.

### Inside an SSTable

SSTable stands for Sorted String Table: key-value pairs in key order, in a file that nothing changes after its fsync.

![Inside one SST file, and a lookup of user:42](assets/lsm-trees/06-sstable-layout.svg)

| Step | What happens |
|---|---|
| 1 | When the engine opens the file, it reads the fixed-size footer at the end. The footer holds the offsets of the index and metaindex blocks, and a magic number. |
| 2 | It loads the index into RAM: one entry per data block, holding a separator key and the block's offset and size. For `user:42`, a binary search finds the first separator ≥ 42, which is 47, so only block 4 can hold the key. |
| 3 | It reads block 4 and searches it. That is one 4 KB read, or none when the block is already in the block cache. |

The figure shows each separator as the block's last key. RocksDB stores a shorter key when it can: any key ≥ every key in the block and < every key in the next block works.

The other parts of the file:

| Part | Contents |
|---|---|
| Data blocks | Sorted entries, 4 KB before compression by default in RocksDB and LevelDB (Cassandra compresses 16 KB chunks). Keys are prefix-compressed, with a full key every 16 entries (a restart point) so a block can be binary searched. Compressed with LZ4, Snappy, or ZSTD. |
| Filter block | Empty until section 5 adds a Bloom filter. |
| Metaindex block | Offsets of the filter and properties blocks. |

Index size at the default block size:

```text
index entries per file   64 MB / 4 KB blocks  =  16,384 entries × ~30 B  ≈  0.5 MB
index memory             ≈ 0.75% of data      →  ~7.5 GB of index per TB
```

Larger blocks (16 to 64 KB) shrink the index and help range scans; 4 KB blocks read less per point lookup.

> [!TIP]
> At ~7.5 GB of index per TB, RocksDB's partitioned index (`kTwoLevelIndexSearch`) keeps only a small top-level index in memory. Index partitions load through the block cache like data blocks.

Because nothing rewrites a file once it exists, readers take no lock on it, a cached block never goes stale, a compaction can read a file while GETs read it, and a backup can hard-link the files (RocksDB checkpoints do this).

### Check yourself

<details><summary>1. Writes arrive at 20 MB/s, <code>write_buffer_size</code> is 64 MB, and one flush takes 5 s. What happens with <code>max_write_buffer_number = 2</code>?</summary>A memtable fills about every 3 s, so the next one is full before the 5 s flush ends. With two full memtables, RocksDB stops writes until the flush finishes. Sustained write throughput falls to the flush rate, 64 MB per 5 s, about 13 MB/s.</details>

<details><summary>2. <code>user:42</code> has seq 120 in SST 1 and seq 900 in SST 4. Neither memtable holds it. Which value does a GET return, and which files does it read?</summary>The seq 900 value. The GET checks both memtables, then SST 4, the newest file, finds the key there and stops. SST 3, SST 2 and SST 1 are not read.</details>

> [!CAUTION]
> Breaks when: a GET asks for `user:57`, which is in no file. Each memtable held keys from the whole key space, so every file's key range covers `user:57` and its index always points to a block. The GET reads one block from each file: after 30 s that is 10 files, 10 reads, about 1 ms. A new file arrives every 3 s. The engine needs to rule out a file without reading it.

## 5. A Bloom filter per SSTable

Each SST file gets a Bloom filter. The filter is kept in RAM and answers "is this key in the file?" with no or maybe.

### A Bloom filter with 16 bits

![A 16-bit Bloom filter: three keys added, two keys probed](assets/lsm-trees/07-bloom-16-bits.svg)

This filter has 16 bits and two hash functions. Adding a key sets the bit at each of its two hash positions: `user:07` sets bits 2 and 9, `user:42` sets 5 and 9, and `user:88` sets 0 and 13. Two keys can share a bit, as `user:07` and `user:42` share bit 9.

A probe reads the same two positions. `user:57` hashes to 4 and 13. Bit 4 is 0, and adding `user:57` would have set it, so the key is not in the file and the engine skips the file. `user:31` hashes to 2 and 5, which `user:07` and `user:42` set. The filter answers maybe, the engine reads a block, and `user:31` is not there. That wasted read is a false positive.

> [!IMPORTANT]
> A 0 at any probed position means the key is not in the file. All probed positions at 1 means it may be. A key that was added always finds its bits set, so the filter never answers no for a key in the file.

A filter tests one exact key. A range scan from `user:50` to `user:59` still reads every file whose key range overlaps it.

> [!NOTE]
> RocksDB's prefix filter (`prefix_extractor`) helps scans that share a fixed key prefix: the filter stores the prefix, and a scan within one prefix probes it once.

### False-positive rate

A real filter uses about 10 bits per key, which gives the usual "1%". With the best number of hash functions, k ≈ 0.69 × bits per key:

```text
false-positive rate  ≈  0.6185 ^ (bits per key)
```

Each extra 4.8 bits per key divides the rate by 10.

| Bits per key | False positives | Memory per 1M keys |
|---|---|---|
| 6 | ~5.6% | 750 KB |
| 10 | ~0.8% | 1.25 MB |
| 16 | ~0.05% | 2 MB |
| 20 | ~0.007% | 2.5 MB |

RocksDB's Ribbon filter reaches the same rate in about 30% less memory and costs more CPU to build. Choosing k and other filter variants are in [Bloom Filters](../09-specialized-structures/01-bloom-filters.md).

### Ten files, ten filters

![GET user:57 across 10 SST files: every filter answers no](assets/lsm-trees/07b-ten-files.svg)

The index row and the files are the same as in section 4, where this GET followed each index to a block and read 10 blocks. The new filter row sits in front of the index. All 10 filters answer no, so the GET reads no block.

Each file's filter is built during its flush (step 2 in section 4) and stored in the filter block that was empty in section 4. The engine loads it into RAM with the index. Cassandra builds one per SSTable by default and sets the rate per table with `bloom_filter_fp_chance`: 0.01, or 0.1 with leveled compaction.

> [!WARNING]
> RocksDB and LevelDB build no filter unless you set one, for example `filter_policy = NewBloomFilterPolicy(10)`. Without it, a GET for a missing key still reads 10 blocks.

```text
filters probed             = 10, all in RAM
expected wasted reads      = 10 × 0.008 ≈ 0.08 per GET
GET for a key that exists  = 1 block read + ~0.08 wasted
```

### Filter memory

At the prompt's scale, with 10 bits per key:

```text
1 TB of 200 B records  =  5 × 10⁹ keys × 10 bits
                       =  6.25 GB of filters
```

Filters and indexes take RAM that the block cache could otherwise use.

> [!TIP]
> RocksDB's `optimize_filters_for_hits = true` builds no filter for the last level, which holds about 90% of the keys (section 6). Filter memory drops about 10×; a GET for a missing key pays one last-level block read.

### Check yourself

<details><summary>1. In the 16-bit filter, <code>user:80</code> hashes to bits 9 and 13. What does the probe answer, and what does the engine do?</summary>Bits 9 and 13 are both 1 (set by <code>user:07</code> and <code>user:42</code>, and by <code>user:88</code>), so the filter answers maybe. The engine reads a block and does not find <code>user:80</code>: a false positive.</details>

<details><summary>2. The 10 filters use 6 bits per key instead of 10. How many wasted block reads does a GET for a missing key expect, and what do they cost at 100 µs each?</summary>10 × 0.056 ≈ 0.56 reads, about 56 µs per GET. At 10 bits per key it is 0.08 reads, about 8 µs.</details>

<details><summary>3. Why can the filters not skip files for a scan of <code>user:50</code> to <code>user:59</code>?</summary>A probe tests one exact key, and the hashes of neighbouring keys land on unrelated bits. The engine cannot probe every possible key in a range of strings, so it reads every file whose key range overlaps the scan.</details>

> [!CAUTION]
> Breaks when: files keep arriving, one every 3 s, about 1,100 an hour. A GET for a missing key then probes 1,100 filters and still pays 1,100 × 0.008 ≈ 9 wasted block reads, close to the 10 reads per GET without filters. Every file adds filter and index RAM, and a key overwritten 1,000 times keeps 1,000 records on disk. The engine needs to merge files in the background.

## 6. Levels and compaction

Compaction merges files in the background into levels. L0 is the pile of flushed files from section 5. From L1 down, each level is one sorted run: its files have key ranges that do not overlap.

### Key ranges by level

![Key ranges of SST files in L0 to L3, and the files a GET for user:57 checks](assets/lsm-trees/08-levels.svg)

Each level is drawn with fewer files than it holds, and orange marks the files the GET checks. The engine keeps each file's smallest and largest key in RAM. To find the L1 file that can hold `user:57`, it binary-searches those ranges and finds 50–74. It probes that file's filter, then does the same in L2 and L3. L0 files still overlap, because each one is a flushed memtable, so the GET checks all of them.

```text
files checked for user:57  =  4 in L0 + 1 in each of L1 to L6  =  10
expected wasted reads      =  10 × 0.008 ≈ 0.08 per GET
```

> [!IMPORTANT]
> From L1 down, a GET checks at most one file per level. The count grows with the number of levels, about log₁₀ of the data size, and compaction keeps L0 near 4 files.

RocksDB sizing defaults:

| Setting | Default | Meaning |
|---|---|---|
| `level0_file_num_compaction_trigger` | 4 | Compact L0 into L1 at 4 files |
| `max_bytes_for_level_base` | 256 MB | Target size of L1 |
| `max_bytes_for_level_multiplier` | 10 | Each level is 10× the one above |
| `num_levels` | 7 | L0 to L6 |
| `target_file_size_base` | 64 MB | Size of compaction output files |
| `level_compaction_dynamic_level_bytes` | true (since 8.4) | Targets are computed backward from the last level's real size, so the last level holds ~90% of data |

### One compaction from L1 into L2

![Compaction: L1 file 50–74 merges with the three L2 files it overlaps](assets/lsm-trees/09-compaction.svg)

| Step | What happens | Why |
|---|---|---|
| 1 | L1 is over its 256 MB target. Compaction picks one L1 file, 50–74. | RocksDB compacts the level with the highest ratio of size to target first. |
| 2 | It finds the L2 files whose key ranges overlap 50–74: 50–59, 60–69 and 70–79. | L2's ranges do not overlap each other, so these are adjacent files. |
| 3 | A k-way merge reads the four files in key order. It keeps the newest version of each key and drops the older versions. | Section 7 adds the cases where an older version must stay. |
| 4 | It writes new L2 files of about 64 MB. One MANIFEST edit replaces the four inputs with the outputs, and the inputs are deleted once no reader uses them. | A reader sees either the old set of files or the new set. |

### Write amplification

Write amplification is the bytes the engine writes to disk divided by the bytes the user writes. Step 3 rewrites the L1 file together with every L2 file it overlaps. At a 10× fanout, one input file overlaps about 10 files in the next level. Summed over the levels, leveled compaction writes each user byte 10 to 30 times in practice.

```text
user data             100,000/s × 200 B   =  20 MB/s
leveled, WA 20        20 MB/s × 20        =  400 MB/s ≈ 35 TB/day
3.84 TB SSD, 1 DWPD   3.84 TB/day         →  9× over its rating
size-tiered, WA 6     20 MB/s × 6         =  120 MB/s ≈ 10 TB/day
```

Compaction needs that write rate as sustained disk bandwidth, on top of the reads it does. When it falls behind, L0 files pile up and RocksDB throttles writers: it slows writes at 20 L0 files (`level0_slowdown_writes_trigger`) and stops them at 36 (`level0_stop_writes_trigger`). It also slows and stops writes when pending compaction bytes pass 64 GB and 256 GB.

> [!WARNING]
> A stall looks like a write outage while disk usage stays normal. Alert on the L0 file count and pending compaction bytes, not only on disk space.

### Leveled and size-tiered compaction

Size-tiered compaction merges several files of similar size into one larger file and keeps no levels with separate key ranges. Each byte is rewritten fewer times, and a read has more overlapping files to check.

Three costs decide the strategy: write amplification, read amplification (files or blocks checked per read), and space amplification (bytes on disk ÷ bytes of live data). The RUM conjecture states that a design can minimize at most two of read, update, and memory (space) overhead.

| | Leveled | Size-tiered |
|---|---|---|
| Used by | RocksDB default, LevelDB, Cassandra LCS | Cassandra STCS, RocksDB universal |
| Write amplification | 10 to 30 | about 5 to 10 |
| Files a point read checks | L0 files + 1 per level | several overlapping files per tier |
| Disk used ÷ live data | about 1.1 | up to about 2: stale versions stay until their tier merges, and merging the largest tier needs free space equal to its inputs |
| Fits | point reads, space-sensitive data | write-heavy ingest |

Cassandra's default is size-tiered (STCS). The other strategies worth knowing:

| Strategy | Engine | How it works | Fits |
|---|---|---|---|
| LCS | Cassandra | Leveled, with 160 MB SSTables and a fanout of 10 | read-heavy tables |
| UCS | Cassandra 5.0 | One parameter per level makes it tiered or leveled; the default in `cassandra_latest.yaml` | most workloads, in place of STCS and LCS |
| TWCS | Cassandra | Groups SSTables by write-time window and drops a whole file once every row in it has expired | time series with a TTL |
| Universal | RocksDB | Size-tiered, with `max_size_amplification_percent` (default 200) as a space cap | write-heavy ingest |
| FIFO | RocksDB | Deletes the oldest files | caches with a TTL |

### Check yourself

<details><summary>1. In the key-range figure, a GET asks for <code>user:12</code>, which is in no file. Which files does it check in L0 to L3?</summary>All 4 L0 files, then 00–24 in L1, 10–19 in L2 and 10–14 in L3: 7 filter probes. Each probe is in RAM, and with 10 bits per key the GET expects about 0.06 wasted block reads.</details>

<details><summary>2. Users write 50 MB/s, and leveled write amplification is 25. What disk write bandwidth does compaction need, and what happens if the disk delivers less?</summary>50 × 25 = 1.25 GB/s. If the disk delivers less, compaction falls behind and L0 files pile up. RocksDB slows writes at 20 L0 files and stops them at 36.</details>

> [!CAUTION]
> Breaks when: a key is deleted. Files are immutable, so a DELETE cannot remove the record from disk. Dropping only the newest copy during a compaction would expose an older copy in a lower level. Section 7 adds tombstones.

## 7. v5: Tombstones, sequence numbers, and snapshots

![Deleting user:42: a tombstone and the versions it hides](assets/lsm-trees/10-tombstones.svg)

An overwrite takes the normal write path. Its higher sequence number shadows the older record, which stays on disk until compaction drops it.

A DELETE writes a tombstone: `{key, seq, type = DELETE}` with no value. A GET that finds a tombstone as the newest record returns not found.

A snapshot is a sequence number. A read at snapshot S returns the newest version with seq ≤ S. RocksDB snapshots and iterators work this way; TiKV and CockroachDB instead put an MVCC timestamp in the key. For each live snapshot, compaction keeps the version that snapshot sees. Open iterators hold an implicit snapshot.

Compaction frees space in two steps:

1. It drops versions shadowed by a newer record, once no live snapshot needs them.
2. It drops the tombstone only when no older version can exist below it: at the last level, or when no lower-level file's range overlaps the key.

> [!WARNING]
> A tombstone dropped early lets an older version in a lower level reappear.

Deleted data keeps using disk until compaction reaches its files. RocksDB's `CompactOnDeletionCollector` marks files dense with tombstones for compaction, and `CompactRange` forces it.

`DeleteRange(start, end)` writes one range tombstone that covers `[start, end)`. RocksDB stores range tombstones in a separate block of each SST file, and reads and compaction consult them. One record replaces millions of point tombstones, for example when deleting one tenant's keys.

### Tombstones in a replicated store

In Cassandra, a replica that was down during a DELETE still holds the old value. Each tombstone is kept for `gc_grace_seconds` (default 864,000 s, 10 days) so that repair can copy it to that replica. If repair does not run within that window, compaction purges the tombstone, and the next repair copies the old value back from the replica that missed the delete: the deleted data returns.

> [!IMPORTANT]
> Run a full repair on every Cassandra table more often than its `gc_grace_seconds`.

Scans also pay for tombstones. A table used as a queue (insert, read the oldest, delete) builds a prefix of tombstones that every scan reads before it reaches live rows. Cassandra warns at 1,000 tombstones read by one query (`tombstone_warn_threshold`) and aborts at 100,000 (`tombstone_failure_threshold`).

> [!CAUTION]
> Breaks when: the process crashes during a flush or compaction. The directory then holds finished files, half-written files, and obsolete inputs, and nothing records which ones form the database.

## 8. v6: MANIFEST and recovery

![Restart: CURRENT, MANIFEST, and WAL replay](assets/lsm-trees/11-manifest-recovery.svg)

The MANIFEST is an append-only log of VersionEdits. Each flush or compaction appends one edit and fsyncs it before the change becomes visible, so that append is the commit point. An edit lists:

- Files added: level, file number, size, smallest and largest key, sequence number range.
- Files deleted.
- `log_number`: WAL files older than this are fully flushed.
- `next_file_number` and `last_sequence`.

Replaying every edit produces a Version: the live files per level that GETs and compaction use. Older Versions stay alive while an iterator or a compaction still references them, so an input file is deleted only after its last reader finishes.

`CURRENT` is a small file holding the name of the active MANIFEST. When the MANIFEST grows past `max_manifest_file_size` (RocksDB default 1 GB), and when RocksDB opens the database, the engine writes a new MANIFEST that starts with a snapshot of the current Version, then switches `CURRENT` by writing a temporary file and renaming it over the old one. POSIX rename is atomic; an fsync of the directory makes it durable.

Recovery:

```text
1. read CURRENT                   → name of the MANIFEST
2. replay its VersionEdits        → Version, log_number, last_sequence
3. replay WAL files numbered ≥ log_number into memtables
4. delete files the Version does not list (output of an interrupted compaction)
5. accept reads and writes
```

A crash can leave a torn record at the end of the WAL. RocksDB's default `wal_recovery_mode` (`kPointInTimeRecovery`) stops replay at the first corrupt record and keeps everything before it. Restart time grows with WAL size, which `max_total_wal_size` bounds (by default 4× the total memtable memory), and with the number of files opened at startup (`max_open_files = -1` opens them all).

## 9. Incidents

Read the symptom, guess the cause, then open the answer.

### Writes stall in bursts

p99 write latency jumps; the RocksDB LOG shows "Stalling writes because of too many level-0 files".

<details><summary>Cause and fix</summary>Compaction cannot keep up with write rate × write amplification. Raise `max_background_jobs`, give compaction more disk bandwidth, lower write amplification with larger memtables or tiered compaction for ingest-heavy data, or rate-limit writers upstream (v4).</details>

### Read latency rises as the data grows

p99 GET latency and disk reads per GET climb; the block cache hit rate falls.

<details><summary>Cause and fix</summary>Filters and index blocks no longer fit in memory, or L0 holds many files. Use partitioned index and filters, pin L0 filter and index blocks, set `optimize_filters_for_hits`, and keep L0 small (v2, v3, v4).</details>

### Disk usage does not drop after deleting a tenant

The delete returned quickly; days later the disk is as full as before.

<details><summary>Cause and fix</summary>Tombstones have not reached the last level, or a long-lived snapshot or iterator keeps old versions. Release snapshots, use `DeleteRange`, and run `CompactRange` over the deleted range (v5).</details>

### Disk fills up during a compaction

Free space falls to zero while one large compaction runs.

<details><summary>Cause and fix</summary>A size-tiered merge of the largest tier needs free space equal to its inputs. Keep about 50% of the disk free with STCS, or move to leveled compaction or UCS, or cap space with universal `max_size_amplification_percent` (v4).</details>

### Deleted rows reappear in Cassandra

Rows deleted weeks ago come back after a repair.

<details><summary>Cause and fix</summary>Repair did not run within `gc_grace_seconds`. Compaction purged the tombstone, and repair copied the old value back from a replica that missed the delete. Run repair more often than `gc_grace_seconds` (v5).</details>

### Range scans time out on a queue-like table

Cassandra logs tombstone warnings, then `TombstoneOverwhelmingException`.

<details><summary>Cause and fix</summary>Each scan reads the tombstones of every consumed item before it reaches live rows. Bucket keys by time and drop whole buckets, use range deletes, or use TTL with time-window compaction (v4, v5).</details>

### Acknowledged writes are missing after a power cut

The client received success; after the host rebooted, the last writes are gone.

<details><summary>Cause and fix</summary>The WAL was in the OS page cache: RocksDB `sync = false` or Cassandra `commitlog_sync: periodic`. Use `sync = true` with group commit, or acknowledge only after a quorum of replicas has the write (v1).</details>

### Restart takes minutes

The process is up, but the database takes minutes to open.

<details><summary>Cause and fix</summary>A large WAL to replay, or thousands of files opened at startup. Bound `max_total_wal_size`, flush memtables before a planned shutdown, and limit `max_open_files` (v6).</details>

## 10. Interview Use

Bring this in for write-heavy storage: telemetry, logs, time series, message history, feeds, and any key-value store at high ingest. It also explains Cassandra, ScyllaDB, HBase, Bigtable, and RocksDB-based systems when the interviewer asks how they work.

| The interviewer asks | Good answer | Staff answer adds |
|---|---|---|
| "Why an LSM tree here?" | Writes are sequential | Write amplification as a disk bandwidth and SSD endurance budget; compaction throughput as a capacity input |
| "When is a write durable?" | After the WAL write | After the WAL fsync, shared by group commit; RocksDB defaults to `sync = false`; Cassandra's periodic commit log relies on replicas |
| "How are reads fast?" | Bloom filters | 10 bits per key ≈ 1%, 10 files → 0.1 wasted reads; 6.25 GB of filters per TB of 200 B records; no help for range scans |
| "How do deletes work?" | Tombstones | Dropped only at the last level and after snapshots release; range tombstones; `gc_grace_seconds` and repair in Cassandra |
| "Leveled or tiered?" | Depends on the workload | Leveled for reads and space, tiered for ingest, TWCS for TTL data; UCS in Cassandra 5.0 |
| "What happens on a crash?" | Replay the WAL | MANIFEST edit as the commit point, `CURRENT` switched by rename, orphan files deleted |

| Problem | What this note supplies |
|---|---|
| [Read-heavy feeds](../10-problems/02-read-heavy-feeds.md) | Post store on Cassandra: append-heavy writes, tombstones |
| [Realtime messaging](../10-problems/03-realtime-messaging.md) | Message history on Cassandra or ScyllaDB |
| [Object storage](../10-problems/08-object-storage.md) | Metadata index shards that are LSM trees under Raft |

Choose a B-tree instead when reads dominate, range scans over recent data matter, or write latency must stay flat without compaction bursts. [Database Storage Engines](02-database-storage-engines.md) has the comparison.

Mistakes that cost points:

- Treating LSM writes as free and ignoring compaction bandwidth.
- Claiming Bloom filters speed up range scans.
- Saying a delete frees space at once.
- Assuming default WAL settings survive a power loss.

## 11. Cheat card

```text
v0 append-only log    sequential appends; GET scans O(n)                    → keep keys sorted
v1 WAL + memtable     ack after WAL fsync; group commit (≥10 writes/fsync    → memtable fills RAM
                      at 100k/s); skiplist p=1/4, O(log n), CAS inserts;
                      RocksDB sync=false by default; memtable 64 MB
v2 SSTables           seal + background flush to L0; WAL deleted after flush; → too many files
                      4 KB blocks, index (separator → block), footer;
                      internal key = key + (seq, type), newest first
v3 Bloom filters      10 bits/key ≈ 1%; 10 files → 0.1 wasted reads;         → files pile up
                      not for scans; RocksDB needs filter_policy set
v4 levels+compaction  L0 overlaps; L1 256 MB, ×10 per level, 7 levels;       → deletes
                      leveled WA 10-30, tiered WA ~5-10 and up to 2× space;
                      stall at 20 / stop at 36 L0 files
v5 tombstones         drop at last level after snapshots release; DeleteRange;
                      Cassandra gc_grace 10 days, repair more often           → crash mid-change
v6 MANIFEST           VersionEdit append = commit point; CURRENT via rename;
                      recovery = MANIFEST replay + WAL ≥ log_number + orphan cleanup
```

## 12. Related Notes

- [Database Storage Engines](02-database-storage-engines.md): the B-tree read and write path, and B-tree vs LSM trade-offs.
- [Storage Families](01-storage-families.md): where LSM-based stores fit among database types.
- [Bloom Filters](../09-specialized-structures/01-bloom-filters.md): false-positive math, choosing k, and variants.
- [Transaction Isolation and MVCC](../06-consistency/01-transaction-isolation-and-mvcc.md): snapshots built on sequence numbers.
- [Replication](../05-scaling-data/01-replication.md): repair and anti-entropy, which tombstones depend on.
- [Messaging and Streams](../08-async/01-messaging-and-streams.md): the same append-only log as a message store.
- [B+ Tree](../../dsa/b-plus-tree.md): the in-place alternative at the data-structure level.
