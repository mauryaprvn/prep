# LSM Trees

## 1. Writing small records at high rates

### 1.1 Records, pages, and files

A **record** is one entry stored by the database. A page-based database groups records into **pages**, which are fixed-size ranges of bytes in a **data file**. A file can hold many pages, and a page can hold several records.

> [!NOTE]
> RocksDB is an embedded key-value store that the application calls as a library. A `PUT` for Asha passes `user:42` as the key and `{"name": "Asha"}` as the value, both as bytes. The application chooses the prefix so `user:42` and `order:42` can coexist, and uses two-digit IDs in this example so `user:07` sorts before `user:12`.
>
> A relational `users` table would store `id = 42` and `name = Asha` in one row. The application can pass the ID as a number when it uses SQL, and the database handles its storage format.

One database can use several files on the same SSD. The SSD stores the bytes. The **filesystem** organizes those bytes into named files and finds them when the database asks for a range within a file. This example uses one directory for the database's files.

```text
SSD
└─ Filesystem
   └─ Database directory
      ├─ users.dat    [page 0][page 1] ... [page 17 holds user:42 and other records] ...
      ├─ orders.dat   [page 0][page 1] ... [page 17] ...
      └─ wal.log      [change record][change record] ...
```

Page numbers here start at 0 within each file, so page 17 of `users.dat` and page 17 of `orders.dat` are different pages. With 16 KiB pages, both are at offset `17 × 16 KiB = 272 KiB` from the beginning of their respective files. [Database Storage Engines](03-database-storage-engines.md)

### 1.2 Writing an updated page

In the page-based example, updating `user:42` touches page 17 of `users.dat`. The engine looks for that page in the **buffer pool**, its cache of database pages in RAM. If the page is missing, the engine asks for 16 KiB starting at offset 272 KiB in `users.dat`. Once it has the page in RAM, it changes the bytes for `user:42` inside that copy.

The engine also encodes the change as a recovery record and appends it to `wal.log`, the **write-ahead log (WAL)** in the diagram. The log must be durable through that change before the engine can flush page 17. The database can acknowledge a durable commit while the updated page is still in memory. If the machine crashes before the page is flushed, recovery reads the WAL and reapplies the change.

When the engine flushes page 17, it writes the whole 16 KiB page back to the same offset in `users.dat`. This is a separate write from the WAL append. If many pages have changed, those page writes can go to scattered offsets in the data file.

Suppose the node receives 100,000 updates per second, each changing 200 bytes. Assume every update results in its own page flush.

```text
Client payload     100,000 updates/s × 200 bytes/update = 20 MB/s
Data-file writes   100,000 pages/s × 16,384 bytes/page = 1,638,400,000 bytes/s ≈ 1.64 GB/s
```

The 1.64 GB/s counts only data-file writes. WAL traffic is additional. If ten updates reach page 17 before it is flushed, the engine applies them to the same copy in memory. It can still record each change in the WAL, but a single 16 KiB page write saves all ten changes to the data file. The data-file rate depends on the number of page flushes per second.

An **LSM tree** (log-structured merge tree) can record an update by appending to a log and building sorted data files in batches. The engine may then hold several versions of `user:42`. It needs to find the latest one a read can see and recover acknowledged writes after a power cut. Start with the log.

## 2. An append-only log

Start with a single file. A `PUT` appends a key and value to the end. A `DELETE` appends a marker for the key. Appending turns scattered updates into sequential writes, but the file is ordered by arrival time. The key alone gives you no way to tell where its latest record landed.

![An append-only log with user:42 at offsets 0 and 2](assets/lsm-trees/02-append-log.svg)

To read `user:42`, start at the end and go backward. The search passes records for other users until it reaches offset 2, the newest entry for `user:42`. If the first entry for the key were a delete marker, the result would be “not found.” The older value at offset 0 would still be on disk.

A missing key exposes the cost of searching by arrival time. After an hour at 20 MB/s, the log holds 72 GB. Even at 2 GB/s of sustained read bandwidth, scanning the whole file takes at least 36 seconds.

A hash map in RAM could give you the newest offset for each key, as in a Bitcask-style design. That makes point reads cheap, but the map grows with the number of distinct keys and has no key order for range scans. An LSM tree keeps recent writes sorted in memory and writes them out as sorted files in batches. The log can then serve recovery while lookups use the sorted entries.

## 3. A write-ahead log and a sorted memtable

Start with one standalone `PUT user:42` in RocksDB. The caller supplies the key and value as bytes. If the value is Asha's profile in JSON, the application encodes it before calling `Put`.

The engine assigns the write a **sequence number**, which lets a read tell this version from earlier versions of the same key. It records the write in the WAL, where recovery can find it after a crash, and inserts the entry into the **memtable**, a structure in RAM sorted by key. A `GET` can look up the key in that memtable as soon as the entry is visible.

![The durable write path for user:42 at sequence 900](assets/lsm-trees/03-wal-and-memtable.svg)

In the figure, `PUT user:42` gets sequence 900. RocksDB appends it to WAL 7, syncs the log, inserts the entry into the memtable, and acknowledges the call. This is one write from the application's point of view.

> [!IMPORTANT]
> The figure assumes WAL logging is enabled and `sync = true`. With RocksDB's default `sync = false` and normal WAL buffering, the OS page cache can retain the WAL after a database process crash. A power cut can lose records that were acknowledged before reaching durable storage. [RocksDB write options](https://github.com/meta/rocksdb/wiki/Basic-Operations#synchronous-writes)

### Group commit

If a WAL sync takes 100 µs and the engine waits for each sync before starting another, it can complete at most 10,000 syncs per second. To accept 100,000 writes per second under that assumption, each sync must cover at least ten writes on average. WAL I/O, CPU time and queueing can push the required batch size higher.

![Several writers share a WAL append and sync](assets/lsm-trees/03b-group-commit.svg)

In **group commit**, RocksDB can append compatible writes from several waiting callers together and sync the WAL once. That sync can make several separate writes durable. A write arriving during the sync waits for a later group. [RocksDB WAL performance](https://github.com/facebook/rocksdb/wiki/WAL-Performance)

### Making several changes together

Suppose one request needs to update `user:42` and `user:43` together. With two separate `Put` calls, the first can succeed on its own. Put both changes into a **`WriteBatch`** and submit the batch once to make them take effect together. Group commit shares a sync across callers. A write batch groups the changes that the application wants to apply as a unit. [RocksDB atomic updates](https://github.com/meta/rocksdb/wiki/Basic-Operations#atomic-updates)

If the application also needs to read a key and check for a concurrent change before committing, it can use RocksDB's **`TransactionDB`** and read that key with `GetForUpdate`. With the default `WriteCommitted` policy, the transaction holds its writes in its own batch and applies them to the shared memtable at commit. Section 7 shows what a reader checks when a different policy writes to the memtable earlier. [RocksDB transaction API](https://github.com/meta/rocksdb/wiki/Transactions)

### Searching the memtable

Once an entry reaches the shared memtable, it has to fit into key order. That lets a lookup search the memtable and lets a flush walk it in order. Inserting into the middle of a sorted array would shift the entries after the insertion point. RocksDB's default memtable uses a **skip list**, a sorted linked list with extra links that let a search pass over groups of keys. [RocksDB memtable](https://github.com/facebook/rocksdb/wiki/MemTable)

![Searching a skip list for key 38](assets/lsm-trees/04-skiplist.svg)

> [!NOTE]
> The skip-list figure shows the numeric part of each key. For example, 38 stands for `user:38`.

To find 38, start at the highest level. Follow a link while its destination is smaller than 38. If the next link would reach or pass 38, drop a level and continue. The bottom level holds every key, so that's where you confirm the match. Higher levels contain progressively fewer nodes, which gives expected logarithmic search time.

### Inserting a new key

Suppose a `PUT` adds `user:35` for the first time. After appending the write to the WAL, the engine uses the same search to find where to link the new entry. With the numeric labels in the diagram, the search finds that `31` comes before `35` on both level 0 and level 1.

The engine picks a random height for the new entry. Suppose it gets two levels. It links `35` between `31` and `38` on level 0, then between `31` and `44` on level 1. The links above those two levels stay in place.

```text
Level 1   31 → 35 → 44
Level 0   31 → 35 → 38
```

### Deleting a key

If the application later calls `DELETE user:35`, the engine assigns the delete a higher sequence number and records it in the WAL. It then inserts a new entry for `user:35` with a delete type and no value. That entry is a **tombstone**. Entries for the same key are sorted with the highest sequence number first, so a current `GET user:35` sees the tombstone ahead of the old value and returns “not found.”

The old value may already be in a sorted file. The tombstone goes through the same flush as a value entry, so it can keep hiding that older value after the memtable is freed.

## 4. Flushing a memtable to disk

When the active memtable reaches its size target, the engine seals it and sends new writes to a fresh memtable. Reads can still see the sealed one while a background thread writes its entries out in key order. The result is an **SSTable** (sorted string table), a file whose contents stay fixed after it is written.

![A sealed memtable becomes SST 4 while new writes go to the active memtable](assets/lsm-trees/05-seal-and-flush.svg)

In the figure, new writes go to WAL 8 and the new active memtable. The background thread writes the sealed memtable to SST 4 and syncs the file. Once the engine has durably recorded SST 4 as part of the database, it can release the sealed memtable and retire WAL 7, which holds writes now covered by SST 4 in this example. Section 8 shows how that file-list update survives a crash. [RocksDB WAL lifecycle](https://github.com/facebook/rocksdb/wiki/Write-Ahead-Log-%28WAL%29)

At 20 MB/s, a 64 MB buffer fills in about three seconds if you count only user bytes. Entry overhead can make it fill sooner. If flushes take longer than new memtables take to fill, sealed memtables accumulate. A configured buffer limit eventually slows or stops writes until a flush frees space. [RocksDB write stalls](https://github.com/facebook/rocksdb/wiki/Write-Stalls)

### Finding the current version

So far the files come from successive flushes. A point read first checks the active memtable, then any sealed memtables and flushed files, newest first. Suppose SST 4 has sequence 900 for `user:42` and SST 1 has sequence 120. The search finds the newer entry in SST 4 and can stop there.

![RocksDB and LevelDB store the sequence number and record type with the user key](assets/lsm-trees/05b-internal-key.svg)

The **internal key** includes the user key, sequence number, and record type. Within each memtable or SSTable, the engine sorts by user key and then by descending sequence number. If SST 4 held both versions of `user:42`, sequence 900 would appear before sequence 120. Compaction uses the same order to bring versions of one key together. [RocksDB internal key comparator](https://github.com/facebook/rocksdb/blob/main/db/dbformat.cc)

Sequence 900 travels with the entry into SST 4, where a later read can compare it with other versions. The entry's position in WAL 7 was an address in the recovery log. SST 4 can still serve reads after RocksDB retires WAL 7. To find sequence 900 inside the file, the reader first needs to locate its data block.

### Finding a block inside one SSTable

![The reader follows the footer to the index, loads it into RAM, then uses user:47 to locate data block 4 for user:42](assets/lsm-trees/06-sstable-layout.svg)

The engine starts at the end of the SSTable, where it can find the **footer**. In the layout shown, the footer's **index handle** gives the index block's byte offset from the start of the file and its size. Here the index starts at byte 65,536 and is 192 bytes long. The engine uses those numbers to fetch the index into RAM and can reuse it for later reads. [RocksDB block-based table format](https://github.com/facebook/rocksdb/wiki/Rocksdb-BlockBasedTable-Format)

Each index entry pairs a **separator key** with a data block's offset and size. The figure uses each block's last user key as its separator. For `user:42`, the first separator at or above the lookup key is `user:47`. Its entry points to block 4, at byte 9,215 with a stored size of 3,400 bytes. The engine fetches that block if the **block cache**, which keeps recently used blocks in RAM, doesn't have it, then searches inside it. Some formats can use a shorter separator key that still separates neighboring blocks. [RocksDB index block format](https://github.com/facebook/rocksdb/wiki/Index-Block-Format)

> [!NOTE]
> RocksDB table format 6 and later uses an extra step. The footer locates a metadata block called the **metaindex**, and the metaindex contains the index handle. [RocksDB footer format](https://github.com/facebook/rocksdb/blob/main/table/format.cc) · [RocksDB index reader](https://github.com/facebook/rocksdb/blob/main/table/block_based/block_based_table_reader.cc#L3205)

That index narrows the search to one block in a file. It can't tell you whether `user:57` is present inside the selected block. If ten files all cover that key, a miss may still fetch ten blocks.

## 5. Skipping files with Bloom filters

Since an SSTable stays fixed, the engine can build a compact summary of its keys when it writes the file. A **Bloom filter** tells you either that a key is absent or that it might be present. If the answer is absent, a point lookup can skip the file before consulting its data block.

![A 16-bit Bloom filter with three inserted keys](assets/lsm-trees/07-bloom-16-bits.svg)

In the figure, each key hashes to two bit positions. Inserting `user:07` sets bits 2 and 9. Inserting `user:42` sets bits 5 and 9, so the two keys share bit 9. A lookup for `user:57` checks bits 4 and 13. Bit 4 is clear, so the file can't contain `user:57`. Inserting that key would have set bit 4.

Now look up `user:31`. Its positions are 2 and 5, both set by other keys. The filter says “maybe,” and the engine reads a block to find out. This is a **false positive**. With a whole-key filter, even a short range such as `user:50` through `user:59` still has to consider files whose ranges overlap it. [Bloom Filters](../09-specialized-structures/01-bloom-filters.md)

![All ten filters rule out user:57 before any data block is read](assets/lsm-trees/07b-ten-files.svg)

The figure shows a miss that reads zero blocks because all ten filters rule out the key. Across many such lookups, at roughly a 1% false-positive rate, ten probes yield about 0.1 unnecessary block lookups per miss on average. That estimate assumes the filters are already in memory. Whether a false positive turns into a disk read depends on the block cache. [RocksDB Bloom filters](https://github.com/facebook/rocksdb/wiki/RocksDB-Bloom-Filter)

Suppose the SSTables hold 1 TB of records at 200 bytes each before compression. That's about five billion records. At 10 bits per key, the filters take about 6.25 GB of RAM if they are all loaded, before overhead.

In RocksDB, you enable Bloom filters by setting a filter policy. You can split large filters and indexes into smaller pieces by key range. A lookup then loads the pieces it needs into the cache. [RocksDB Bloom filters](https://github.com/facebook/rocksdb/wiki/RocksDB-Bloom-Filter)

As more SSTables accumulate, a lookup for a missing key like `user:57` can have more filters to check. Older versions of updated records also keep taking up disk space. Merging files lets the engine discard old versions it no longer needs. Organizing the merged files by key range lets it skip more files before checking their filters.

## 6. Organizing files with compaction

A flush starts with a sealed memtable. It follows the links at the bottom of the memtable's skip list (level 0), where every entry appears in sorted order. The flush packs those entries into the data blocks of a new SSTable and writes an index and footer.

A **compaction** starts with SSTables already on disk. It reads their sorted entries and writes new SSTables.

### From L0 to L1

Start with SST 4, SST 3, SST 2 and SST 1 from the flush example. They are the four newest files, grouped together in **level 0 (L0)**. Each file is sorted inside, but a memtable can receive writes for any user, so the files' key ranges overlap. That's how `user:42` ended up in both SST 4 at sequence 900 and SST 1 at sequence 120.

When enough files have piled up in L0, the engine can pick all four for a merge. In this example, it writes the result to L1. The engine opens a cursor, called an **iterator**, on each input file and reads records from its data blocks in order. It compares the next key from each cursor, takes the smallest, and advances the cursor it took that entry from. This is the same operation as merging several sorted arrays, with each cursor reading one file in order. For `user:42`, this brings sequences 900 and 120 together. The merge keeps sequence 900 and can drop sequence 120 if no reader still needs it.

The merge writes the sorted entries into one output file at a time. As a file reaches its target size, the engine starts another one. Here that produces four SSTables with distinct key ranges. Each range below shows the first and last key in the file. L2 already contains older files, which this merge leaves in place. [RocksDB leveled compaction](https://github.com/facebook/rocksdb/wiki/Leveled-Compaction)

| Level | Before the merge | After the merge |
|---|---|---|
| L0 | SST 4, SST 3, SST 2, SST 1 | Empty until new flushes arrive |
| L1 | Empty | SST 5 (`00–24`), SST 6 (`25–49`), SST 7 (`50–74`), SST 8 (`75–99`) |
| L2 | Older files | Same older files |

The first merge found L1 empty. When L0 fills again, the engine also includes any L1 files that overlap the selected L0 files. Suppose the next L0 batch covers `20–44`. It overlaps SST 5 (`00–24`) and SST 6 (`25–49`), so the engine merges the new L0 files and both L1 files together. The output might cover `00–19` and `20–49`. Those new files replace SST 5 and SST 6, while SST 7 and SST 8 stay in L1. [RocksDB compaction file selection](https://github.com/facebook/rocksdb/wiki/Choose-Level-Compaction-Files)

The same overlapping-file rule applies when L1 compacts into L2. L0 can contribute several source files to the same job because their ranges can overlap one another.

### From L1 to L2

![Compaction merges the L1 file covering 50–74 with three overlapping L2 files](assets/lsm-trees/09-compaction.svg)

As more data reaches L1, it can grow past its target size. Suppose the engine picks SST 7, which covers `user:50` through `user:74`, to compact into L2. L2 already has files covering `50–59`, `60–69` and `70–79`. The merge reads SST 7 and those three overlapping L2 files together. It carries forward any entries that are still needed, including keys from `75–79` in the last input file.

The diagram shows four new L2 files with ranges `50–56`, `57–63`, `64–71` and `72–79`. The merge replaces SST 7 and the three L2 inputs with those outputs. The other L1 files stay in L1, and L2 files outside the merge range stay in L2. Readers already using the input files can finish before those files are removed. If L2 later exceeds its target, the engine can use the same rule to merge selected files into L3. [RocksDB leveled compaction](https://github.com/facebook/rocksdb/wiki/Leveled-Compaction)

### Finding a file by key range

In **leveled compaction**, the files in each level below L0 have disjoint key ranges. A key can still have versions in different levels. When new flushes refill L0, their ranges can overlap again.

![A lookup for user:57 checks overlapping files in L0, then one candidate per lower level](assets/lsm-trees/08-levels.svg)

The figure shows a lookup after more flushes and compactions. The engine keeps each file's first and last key in RAM. In L0, it checks the files whose ranges cover `user:57`. In L1, those boundaries lead straight to the one candidate, `50–74`. The L2 candidate in this layout is `50–59`, and the L3 candidate is `55–59`. Only then does the engine use each candidate's Bloom filter and block index.

### Why compaction writes extra data

Suppose the old L2 file covering `70–79` holds a record for `user:78`. SST 7 ends at `user:74`, so it has no update for `user:78`. The merge replaces the old L2 file, though, so it has to copy the existing `user:78` record into the new file covering `72–79`. Compaction writes that record again even though the application never changed it.

**Write amplification** measures how much disk writing the engine does for each byte the application sends. If the WAL, memtable flushes, and compaction together write 20 bytes for every byte of application data, the write amplification is 20×. At the example's input rate of 20 MB/s, that's `20 MB/s × 20 = 400 MB/s` of disk writes. The device also has to read the input files for compaction and serve application reads.

If compaction finishes more slowly than new SSTables arrive, L0 accumulates files. A point lookup then has more files to check. If the backlog grows large enough, RocksDB can slow or pause incoming writes so compaction has time to catch up. This is called a **write stall**. A rising L0 file count or a growing estimate of bytes waiting for compaction can show the backlog before writes stall. [RocksDB write stalls](https://github.com/facebook/rocksdb/wiki/Write-Stalls)

### Leveled and size-tiered compaction

**Size-tiered compaction** waits for several similarly sized runs and merges them into a larger run. A **run** is a sorted sequence of entries that may span multiple files. Waiting lets several batches move together, so existing data is typically rewritten less often. Runs in the same tier may cover the same keys, so a lookup can have more candidates and overwritten versions can stay on disk longer. During a large merge, both inputs and outputs need space. [Cassandra size-tiered compaction](https://cassandra.apache.org/doc/stable/cassandra/managing/operating/compaction/stcs.html) · [RocksDB universal compaction](https://github.com/facebook/rocksdb/wiki/Universal-Compaction)

Favor leveled compaction when you need fewer files per lookup and tighter control of space. Favor tiered compaction when sustained ingest is the priority and you have room for extra files and temporary merge output. For time-series data where records expire together, Cassandra's **Time Window Compaction Strategy** groups files by time window so a fully expired file can be dropped when it is safe to do so. [Cassandra time-window compaction](https://cassandra.apache.org/doc/latest/cassandra/managing/operating/compaction/twcs.html)

During the merge, RocksDB can discard an older value once no active snapshot needs it. A delete marker has a second job. It may still need to hide a version in a file this merge leaves untouched.

## 7. Tombstones and snapshots

A tombstone starts hiding older values as soon as current reads can see it. Compaction can eventually remove those older values, but the marker has to survive a merge as long as it still hides a value in an untouched file.

![A tombstone hides two older versions of user:42 until compaction can remove them](assets/lsm-trees/10-tombstones.svg)

For this delete example, suppose `user:42` has sequence 900 in L1 and sequence 120 already in L2. `DELETE user:42` writes a tombstone at sequence 1500. A merge into L1 can remove the value at sequence 900 if no read needs it. The merge has to keep the tombstone because L2 still holds sequence 120. Dropping the marker from L1 would make that value visible again.

In the figure, a later compaction merges the tombstone with sequence 120 in L2, the last level. In this example the engine can discard both once it knows no older value can be exposed and no snapshot needs either record. Reaching the last level is one way to prove there is no older value below. An engine can sometimes prove the same thing earlier using file ranges.

### Reading an earlier version

A **snapshot** captures a stable view of RocksDB at a particular sequence number. In the standalone write path we've followed, the reader looks for the newest entry at or before its snapshot's sequence. Here a snapshot at 1000 skips the delete at 1500 and returns the value at 900. A current read that can see 1500 finds the tombstone first and returns “not found.” [RocksDB snapshots](https://github.com/meta/rocksdb/wiki/Snapshot)

The older entry needs only its own sequence number. The newer visible entry, whether a value or a tombstone, determines when reads stop returning it. The L1 merge has to keep sequence 900 while the snapshot at 1000 still needs it.

A long-lived snapshot can keep needed versions in compaction output. A long-lived RocksDB iterator can also keep whole input files on disk by holding a reference to the file set it started with. Either can explain why disk use stays high after a successful delete. [RocksDB snapshots](https://github.com/facebook/rocksdb/wiki/Snapshot) · [RocksDB stale file deletion](https://github.com/facebook/rocksdb/wiki/Delete-Stale-Files)

If one tenant's keys occupy a continuous interval, RocksDB's `DeleteRange(start, end)` writes a marker for the whole interval `[start, end)`. Reads apply that marker to older keys in the range. You avoid issuing a delete for every key, but compaction still has to reclaim the bytes, subject to retention by snapshots and iterators. [RocksDB range deletion](https://github.com/facebook/rocksdb/wiki/DeleteRange-Implementation)

### When a transaction writes to the memtable before commit

Set the delete aside and start again with `user:42` at sequence 900, with `email = 'a@x'`. A transaction wants to change the email to `b@x`. With the default `WriteCommitted` policy from section 3, the change stays in the transaction's batch until commit. Other readers keep finding `a@x` in the shared database.

RocksDB can also put unfinished writes into the memtable earlier. That moves work out of the commit step or reduces how much the transaction has to buffer. In two-phase commit, `Prepare` is the step where the transaction records its writes and waits for a commit or rollback decision. [RocksDB WritePrepared design](https://github.com/meta/rocksdb/wiki/WritePrepared-Transactions), [RocksDB transaction options](https://github.com/facebook/rocksdb/blob/main/include/rocksdb/utilities/transaction_db.h#L219-L222)

| RocksDB policy | When the new entry can reach the shared memtable |
|---|---|
| `WriteCommitted` (default) | At commit |
| `WritePrepared` | At `Prepare` |
| `WriteUnprepared` | In chunks before `Prepare` when the batch exceeds the configured threshold |

An early write can now turn up during a lookup while its transaction is still open. Suppose `WritePrepared` puts `b@x` into the memtable at prepare sequence **910**. A reader takes a snapshot at **920** after other writes advance the sequence. It still reads `a@x` because the new value is pending.

The transaction then commits at **940**, and RocksDB associates the entry at 910 with that commit. If the reader tries again with snapshot 920, it still gets `a@x` because the commit is outside its snapshot. A fresh snapshot at 940 can return `b@x`. [RocksDB prepare and commit sequences](https://github.com/meta/rocksdb/wiki/WritePrepared-Transactions#writeprepared-in-a-nutshell)

> [!NOTE]
> PostgreSQL faces the same question when an `UPDATE` puts a replacement tuple on a shared heap page before commit. Its tuple header identifies the creating transaction with `xmin`, and the old tuple records the same transaction with `xmax`. The reader checks those changes against its snapshot. See §4 of [Database Storage Engines](03-database-storage-engines.md).

### Deleting across replicas

So far we've followed one node. With replicas, a delete marker also needs time to reach other copies. Suppose three Cassandra replicas, A, B, and C, all store `user:42`. Repair compares the replicas and reconciles the versions they hold.

1. **C misses the delete.** C is offline when the application deletes `user:42`. A and B store a tombstone for the key. C still holds the old value.
2. **A and B remove the tombstone.** The table's grace period, `gc_grace_seconds`, passes while C still has the old value. The default is ten days. Compaction on A and B can then remove the tombstone along with the old value it hides. In this example, A and B now have no record for `user:42`.
3. **Repair brings the record back.** C returns with the old value. Repair finds that value on C and no newer tombstone on A or B. It can copy C's value back to A and B, making the deleted record visible again.

If repair reaches C while A and B still have the tombstone, the newer delete wins and repair sends the tombstone to C. Schedule repair to reach every replica within the grace period. [Cassandra compaction and tombstones](https://cassandra.apache.org/doc/latest/cassandra/managing/operating/compaction/overview.html)

Suppose a worker uses a Cassandra table as a queue. It reads jobs oldest first, then deletes each job after finishing it. If jobs 1 and 2 are finished, a read from the front of the queue still has to pass their tombstones before it can return job 3. Each read that starts at the front repeats that work until compaction removes the markers. [Cassandra queue example](https://cassandra.apache.org/doc/latest/cassandra/developing/data-modeling/data-modeling_logical.html)

Grouping jobs by hour gives the worker a way to skip old markers. Once the application knows every job in the 09:00 group is finished, it can start the next read at 10:00. Cassandra can retain the 09:00 tombstones for repair without the worker scanning them again.

On each node, file replacement must also survive a crash. Recovery needs to know which flushes and compactions finished and which writes still need replaying.

## 8. Recovering the live files and recent writes

Return to the standalone write and compaction examples. Suppose compaction has written its output when the machine crashes. Both inputs and outputs may exist after restart. The set of file names alone can't tell the engine which set to use.

[WAL recovery](02-write-ahead-logging.md#4-recovering-after-a-crash) starts with data that already survived on disk. RocksDB first has to identify which SSTables belong to that set.

RocksDB records changes to the live file set in an append-only **MANIFEST**. A **Version** is the set of live SSTables and their levels. A **VersionEdit** records a change to that set, such as adding a flush output or replacing compaction inputs with outputs. The engine makes the new files durable before recording the replacement. Once the edit is durable, recovery can select the new files together. Old input files can be removed when their last reader finishes. [RocksDB MANIFEST](https://github.com/facebook/rocksdb/wiki/MANIFEST) · [RocksDB stale file deletion](https://github.com/facebook/rocksdb/wiki/Delete-Stale-Files)

![Recovery reads CURRENT, rebuilds the live file set, and replays WAL 8](assets/lsm-trees/11-manifest-recovery.svg)

1. Read `CURRENT` to find the active MANIFEST, here `MANIFEST-000006`.
2. Replay the MANIFEST edits to rebuild the live file set. In the figure, L0 still has `000003.sst` and `000004.sst`. The MANIFEST never recorded the replacement with `000005.sst`.
3. Replay the WAL records that the live files don't already cover. In this single-memtable example, recovery starts at log number 8 and restores the `user:42` delete at sequence 1500. WAL 7's records are already covered by the committed flush.
4. Reclaim orphan files such as `000005.sst`. If the replacement edit had committed before the crash, recovery would use the output and reclaim the obsolete inputs instead.

When the MANIFEST grows, the engine can start another one from the current file set. It makes the replacement MANIFEST durable before switching `CURRENT` with a rename, then syncs the directory so the change persists across a crash. [RocksDB MANIFEST](https://github.com/facebook/rocksdb/wiki/MANIFEST) · [RocksDB CURRENT update source](https://github.com/facebook/rocksdb/blob/main/file/filename.cc)

A crash can interrupt the last WAL write and leave a partial record. RocksDB's point-in-time recovery mode stops before corruption and recovers a consistent prefix. Its absolute-consistency mode fails the open on detected WAL corruption. Restart time depends in part on how much WAL must be replayed and how many SSTables the engine opens. For RocksDB with multiple column families, `max_total_wal_size` can trigger flushes when live WALs accumulate. It is a flush trigger, so WAL size can exceed it while work is pending. [RocksDB WAL recovery modes](https://github.com/facebook/rocksdb/wiki/WAL-Recovery-Modes) · [RocksDB options](https://github.com/facebook/rocksdb/blob/main/include/rocksdb/options.h)

![The complete design connects the WAL, memtables, sorted files, and MANIFEST](assets/lsm-trees/01-architecture.svg)

The figure shows illustrative level sizes. RocksDB can also derive level targets from the size of the largest level. A write enters the WAL and active memtable. A flush creates an SSTable in L0, and compaction merges files into lower levels. The MANIFEST tracks which files are live so recovery can distinguish a finished change from an incomplete one.

## 9. Incidents

### Writes stall in bursts

Write latency spikes and RocksDB reports too many L0 files or too many pending compaction bytes.

<details><summary>Cause and fix</summary>Flushes or compactions are falling behind. Compare the incoming write rate and measured write amplification with available disk bandwidth. Increase background concurrency only if there is spare I/O capacity. Otherwise reduce ingest or choose a compaction strategy with fewer rewrites. See sections 4 and 6.</details>

### Point reads get slower as the database grows

Misses require more block reads, or the block cache hit rate falls.

<details><summary>Cause and fix</summary>Check the number of overlapping L0 files and whether index and filter blocks fit in memory. If L0 is growing, address compaction throughput. If metadata is displacing data blocks, consider partitioned indexes and filters and measure cache behavior again. See sections 5 and 6.</details>

### Disk usage stays high after a tenant delete

The delete returns quickly, but disk usage hardly changes.

<details><summary>Cause and fix</summary>The delete makes the keys invisible before compaction reclaims them. Check outstanding snapshots and iterators, then check whether compaction has reached the affected files. In RocksDB, a targeted manual compaction can help when you have spare I/O and disk space. See section 7.</details>

### Free space drops during compaction

The disk fills while a large merge is running.

<details><summary>Cause and fix</summary>The engine needs space for the output while the input files still exist. Set headroom from the largest expected merge and check whether long-running readers keep retired inputs around. See sections 6 and 7.</details>

### Deleted rows reappear after Cassandra repair

A row returns after a replica that missed its delete comes back.

<details><summary>Cause and fix</summary>The repair may have run after the tombstone became eligible for purging and was removed. Keep successful repair coverage inside the table's grace period. See section 7.</details>

### A power cut loses acknowledged writes

The engine opens after reboot, but recent writes are missing.

<details><summary>Cause and fix</summary>Check whether acknowledgments waited for WAL sync. With normal RocksDB buffering and <code>sync = false</code>, recent WAL records can still be in the OS page cache when power fails. Enable synchronous WAL writes for local durability and measure group commit under load. See section 3.</details>

### Restart takes minutes

The process is running, but the database is still opening.

<details><summary>Cause and fix</summary>Separate WAL replay time from SSTable open time. If replay dominates, inspect how much WAL remains live and which memtables hold it. If opening files dominates, check the live file count and table-open settings. See section 8.</details>

## 10. Design limits

- Range scans can be efficient when few sorted runs overlap the requested range. Frequent overlap makes the engine merge more streams. A B-tree is worth evaluating when scans dominate and predictable latency matters.
- Compaction uses bandwidth and temporary disk space. Benchmark sustained ingest and tail latency with compaction running, and measure how quickly the store reclaims space after large deletes.
- The write and recovery paths here protect one node. Replication, failover and sharding belong above the local engine. [Replication](../05-scaling-data/01-replication.md) · [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md)
- An atomic write batch applies several updates together. Transaction isolation also needs rules about which concurrent versions readers can see and how writers resolve conflicts. [Transaction Isolation and MVCC](../06-consistency/01-transaction-isolation-and-mvcc.md)

## 11. Interview use

Bring up an LSM tree when sustained writes make in-place page updates expensive. Tie the choice to read latency and disk capacity under steady compaction.

| Question | Good answer | What to add |
|---|---|---|
| Why use an LSM tree? | Batch small updates into sequential writes and sorted files. | Budget disk bandwidth using measured write amplification and leave room for merge outputs. |
| When is a write durable? | After the WAL record has been synced to durable storage. | Explain group commit and distinguish a process crash from a power cut. |
| How do point reads stay fast? | Use file ranges, Bloom filters and block indexes. | Explain that each stage rules out a different amount of work and that whole-key filters are for point lookups. |
| What happens on delete? | Write a tombstone that hides older versions. | Explain why lower files, snapshots and replica repair affect when the marker can be dropped. |
| Which compaction strategy fits? | Leveled for read and space pressure, tiered for ingest pressure. | Check the workload's overlap, overwrite rate, latency target and free space. |
| What happens after a crash? | Recover the live file set and replay the WAL. | Explain why a compaction output is usable only once the MANIFEST commits its replacement. |

Use the mechanism when discussing message history, feed storage and metadata indexes. [Realtime Messaging](../10-problems/03-realtime-messaging.md) · [Read-heavy Feeds](../10-problems/02-read-heavy-feeds.md) · [Object Storage](../10-problems/08-object-storage.md)

## 12. Quick reference

| Section | Rule |
|---|---|
| 2. Append-only log | The first matching record in a backward scan is the newest. |
| 3. WAL and memtable | The WAL recovers recent writes. The sorted memtable serves reads. Group commit shares a sync. |
| 4. Flush and file layout | Seal the memtable, write a sorted file, and retire the old WAL once its records are covered. |
| 5. Bloom filters | A filter's “absent” rules out the file. “Maybe” sends the read to the block index. |
| 6. Compaction | Leveled compaction keeps disjoint ranges within each level below L0. Tiered compaction merges similarly sized runs. |
| 7. Deletes and snapshots | Keep versions readers can still see and tombstones that still hide older values. For a prepared write, check its commit sequence against the snapshot. |
| 8. Recovery | Read `CURRENT`, reconstruct the live set from the MANIFEST, and replay the WAL still needed. |

## 13. Check yourself

<details><summary>1. At 100,000 writes per second and 200 bytes each, how much does the append-only log grow in ten minutes? What does a missing key cost at 2 GB/s?</summary>It grows by 12 GB. A missing key scans all of it, which takes at least six seconds at that read rate.</details>

<details><summary>2. If a WAL sync takes 2 ms, what average group size sustains 100,000 writes per second in the sync-only model?</summary>At most 500 syncs fit in a second, so the average group needs at least 200 writes. Actual throughput also depends on append, CPU and scheduling time.</details>

<details><summary>3. What happens if a 64 MB memtable fills every 3.2 seconds and each flush takes five seconds?</summary>Sealed memtables accumulate. With a small buffer limit, writes eventually stall and sustained throughput is limited by the flush rate, about 12.8 MB/s for one flusher.</details>

<details><summary>4. Why do ten Bloom filters with a 1% false-positive rate yield about 0.1 unnecessary block lookups per miss?</summary>Each probe has an expected cost of 0.01 unnecessary lookups. Add that across ten candidate files. A cache hit can avoid physical I/O.</details>

<details><summary>5. Which files does the level diagram check for a missing user:12?</summary>Any L0 files whose ranges cover it, then 00–24 in L1, 10–19 in L2 and 10–14 in L3. Each level below L0 contributes at most one candidate file to a point lookup.</details>

<details><summary>6. A read holds a snapshot at sequence 1000 while the delete at 1500 is compacted into L1. Why must sequence 900 survive?</summary>It is the newest version the snapshot can see. A current read sees the delete and returns “not found.”</details>

<details><summary>7. A compaction's outputs are durable, but it crashes before the replacement reaches the MANIFEST. What serves reads after restart?</summary>The inputs remain live because recovery never sees the replacement edit. The outputs are orphans that the engine can reclaim.</details>

<details><summary>8. A prepared value enters the memtable at sequence 910 and commits at 940. Does a reader at snapshot 920 see it?</summary>It still reads the older value. Sequence 910 records when the new entry was prepared. Its commit at 940 is outside the snapshot.</details>

## 14. Related notes

- [Write-Ahead Logging and Crash Recovery](02-write-ahead-logging.md)
- [Database Storage Engines](03-database-storage-engines.md)
- [Storage Families](01-storage-families.md)
- [Bloom Filters](../09-specialized-structures/01-bloom-filters.md)
- [Transaction Isolation and MVCC](../06-consistency/01-transaction-isolation-and-mvcc.md)
- [Replication](../05-scaling-data/01-replication.md)
- [Messaging and Streams](../08-async/01-messaging-and-streams.md)
- [B+ Tree](../../dsa/b-plus-tree.md)
