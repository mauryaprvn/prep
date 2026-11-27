# Database Storage Engines

## 1. Follow a row through PostgreSQL

Run `SELECT email FROM users WHERE id = 42`. PostgreSQL can find 42 in an index, then use the address stored there to fetch the email from the table. When you change that email, PostgreSQL needs a way for an existing reader to keep seeing the old value and a way to recover the new value if power fails just after commit.

We'll use a `users` table with a `bigint` primary key on `id` and `text` columns for `email` and `name`. The primary key is the only index. User 42 is Asha, whose email starts as `a@x`. We'll look up that row, insert user 437, update user 42's email, and see what happens when we delete user 42.

For the sizing examples, assume one billion rows, about 100 bytes of column data per row, a target under 1 ms for point reads, and 10,000 row writes per second. A commit acknowledged to the client must survive a power cut. The [WAL tutorial](02-write-ahead-logging.md) explains that guarantee.

## 2. Where a row lives

### 2.1 Files and pages

The **heap** is the collection of pages that hold the table's rows. PostgreSQL stores the `users` heap in its own files and the primary-key index, `users_pkey`, in another set of files. A filesystem file is a named sequence of bytes on a storage volume. PostgreSQL divides those bytes into fixed-size **database pages**, usually 8 KiB each. A *heap page* holds row versions. An *index page* belongs to an index.

```text
Storage volume
└── Filesystem
    └── Database directory
        ├── 16407    users heap       → pages 0–131071
        ├── 16407.1  users heap       → pages 131072–262143
        ├── 16412    users_pkey index → pages 0–131071
        └── 16412.1  users_pkey index → pages 131072–262143
```

The table and the index each number their pages from zero. Heap page 1842 starts at byte `1842 × 8192 = 15,089,664` in the heap file. Index page 1842, if present, is at the same offset in the index file. In the default layout, each full 1 GiB file segment holds 131,072 pages. Heap page 131072 is therefore at byte zero of file `16407.1`. The page number belongs to the heap and continues across files. The byte offset starts again in each file. [PostgreSQL file layout](https://www.postgresql.org/docs/current/storage-file-layout.html)

A database page is the unit PostgreSQL loads into its own cache. The operating system and storage device have their own page and sector sizes. When PostgreSQL needs an uncached row, it asks the filesystem for the database page that contains it.

### 2.2 Slots and row addresses

A **row** is one entry in the table, such as `id = 42, email = 'a@x'`. PostgreSQL calls the stored record for one version of that row a **tuple**. The heap page contains the bytes of that tuple, including its header and column values.

Tuples can take up different amounts of space. The `bigint` ID takes 8 bytes, while a `text` column uses space according to its value. For example, `'a@x'` contributes 3 bytes of email text and `'alice@example.com'` contributes 17. These counts are for the text alone. Each tuple also contains a header.

To fetch user 42, PostgreSQL can get `(1842, 1)` from the `users_pkey` index. That's a **tuple ID** (TID). The `1842` identifies the page in the `users` heap, and `1` identifies an entry in the directory inside that page.

![The lookup follows TID (1842, 1) into bytes 15,089,664 through 15,097,855 of file 16407. The diagram accounts for every byte of heap page 1842 and shows slot 1 pointing to bytes 8112 through 8159 of that page.](./assets/database-storage-engines/03-slotted-page.svg)

On a cache miss, PostgreSQL reads the 8,192 bytes of page 1842 from file `16407`, from file byte `15,089,664` through `15,097,855`. When looking inside the page, it counts from the start of those 8,192 bytes. Offsets inside the page therefore run from `0` through `8191`.

![Expanded header of heap page 1842. The diagram labels all eight fields and shows how pd_lower at 36 and pd_upper at 8,032 bound the 7,996-byte free gap.](./assets/database-storage-engines/18-heap-page-header.svg)

The first 24 bytes hold the page header. The three **slots**, also called line pointers, take 4 bytes each, so the directory spans bytes `24–35`. The header stores the boundaries of the free space between the slot directory and the tuple data. A new slot can grow the directory from one end of that gap, while a new tuple takes space from the other end.

For user 42, PostgreSQL reads slot 1 at bytes `24–27`. That slot stores offset `8112` and length `48`, so the engine reads bytes `8112–8159` of the same in-memory page. Those bytes hold the tuple header and column values.

Suppose user 97 was deleted and nobody can still see that tuple. PostgreSQL can reclaim that space, pack the remaining tuples together, and move user 42's bytes from 8112 to 8144. The engine updates the offset in slot 1. Page 1842 and slot 1 stay in place, so the index entry still contains `(1842, 1)`. [PostgreSQL page layout](https://www.postgresql.org/docs/current/storage-page-layout.html)

> [!NOTE]
> PostgreSQL exposes a tuple's address as `ctid`. An update gives the new version a different address. Use the primary key, `id`, to identify the row across updates. [PostgreSQL system columns](https://www.postgresql.org/docs/current/ddl-system-columns.html)

### 2.3 What would it cost to read the whole heap?

On an 8 KiB heap page, the 24-byte page header leaves **8,168 bytes** for tuples and slots. For the sizing estimate, imagine every tuple has exactly 100 bytes of column data including any alignment between columns. After adding its header and padding, the tuple uses 128 bytes. Its slot uses 4 more, for **132 bytes per row**.

At 132 bytes each, **61 whole rows** fit in those 8,168 bytes. One billion rows at 61 per page need about 16.4 million pages. At 8 KiB per page, that's **about 134 GB** for the packed heap. The estimate counts one live version per row and just the heap pages.

> [!NOTE]
> With 8-byte alignment, the 23-byte tuple header pads to 24 bytes. Add 100 bytes of column data and the tuple is 124 bytes long. PostgreSQL reserves 128 bytes so the tuple starts on an 8-byte boundary. [PostgreSQL page layout](https://www.postgresql.org/docs/current/storage-page-layout.html), [PostgreSQL page insertion code](https://doxygen.postgresql.org/bufpage_8c_source.html#l00324)

At an assumed sequential read rate of 3 GB/s, reading the whole 134 GB heap would take about 45 seconds. An index on `id` gives PostgreSQL the TID of the row it's looking for, so it only needs to fetch the relevant heap page. First it has to find the entry in the index.

## 3. Reading through the primary-key index

### 3.1 Find one key, then follow the leaves for a range

PostgreSQL makes each B+ tree node the size of one index page. The root, internal nodes, and leaves for `users_pkey` are pages in the index's own files, starting with `16412`. A node contains as many entries as fit in its 8 KiB page. One page fetch brings those entries into RAM at once. [PostgreSQL B-tree structure](https://www.postgresql.org/docs/current/btree.html#BTREE-STRUCTURE)

![The search for user 42 visits index pages 900000, 4, 5, and 22, then uses TID (1842, 1) to fetch the row from heap page 1842.](./assets/database-storage-engines/05-btree-search.svg)

The primary-key index stores `id → TID` entries in sorted leaf pages. Pages above the leaves hold separator keys and pointers to child pages. For example, the separators 40 and 800 on page 5 bound the range routed to leaf 22. The search for 42 follows that pointer. **On leaf 22, `42 → (1842, 1)`** gives PostgreSQL the heap page and slot from section 2.2. For this initial lookup, slot 1 contains `a@x`.

For `SELECT email FROM users WHERE id BETWEEN 42 AND 910 ORDER BY id`, an index scan can use the same descent to start at 42 on leaf 22. When it reaches the end of that leaf, it follows the link to leaf 23 and reads through 910. It fetches each matching email from the heap page named in that index entry, so the index scan can visit leaves in order while the heap fetches jump between pages. The planner can choose a different plan if it expects the range to match enough rows that a scan and sort would cost less. [PostgreSQL indexes and ordering](https://www.postgresql.org/docs/current/indexes-ordering.html)

> [!NOTE]
> PostgreSQL can skip a heap fetch when the index contains all the columns the query needs and the *visibility map* marks that heap page all-visible. The primary-key index in this example supplies `id`. It would need to contain `email` too for this query to use that shortcut. [PostgreSQL index-only scans](https://www.postgresql.org/docs/current/indexes-index-only-scans.html)

### 3.2 Which page visits need a storage read?

After PostgreSQL reads heap page 1842 for user 42, the next query that needs that page can reuse its in-memory copy. The table has millions of pages, so PostgreSQL reserves a limited amount of shared RAM for its **buffer pool**. The `shared_buffers` setting controls the size of that pool. [PostgreSQL shared buffers](https://www.postgresql.org/docs/current/runtime-config-resource.html#GUC-SHARED-BUFFERS)

Every database page in this example is 8 KiB, so PostgreSQL divides its pool into 8 KiB slots called **frames**. The frame number says where the bytes are in PostgreSQL's shared memory. The page number says where they belong in the table or index. PostgreSQL maps an object and page number, such as `users/1842`, to the frame that currently holds it.

![The lookup finds users/1842 in frame 2. A miss for users/1901 reads the page from the heap file and reuses frame 4, replacing the old mapping for users/77.](./assets/database-storage-engines/07-buffer-pool.svg)

A **buffer hit** for `users/1842` lets PostgreSQL use the bytes already in frame 2. When a request for `users/1901` misses, PostgreSQL can reuse frame 4. It evicts page 77, reads page 1901 into the same RAM, and updates the mapping. Reusing frames keeps the pool within its memory budget. If PostgreSQL later loads page 1842 into a different frame, the index still points to tuple address `(1842, 1)`.

Before reusing a frame, PostgreSQL has to check two things. A query **pins** the frame so PostgreSQL cannot give that slot to a different page while the query uses it. An update can make the page **dirty**, meaning its bytes in RAM have changed since the last write to the file. PostgreSQL skips pinned frames and writes back a dirty page before reusing its frame. PostgreSQL follows the [write-ahead rule](02-write-ahead-logging.md#2-what-the-database-writes-while-the-transaction-runs) before writing the page back. [PostgreSQL buffer manager](https://github.com/postgres/postgres/blob/REL_18_STABLE/src/backend/storage/buffer/bufmgr.c)

The operating system manages a separate **file cache**. On a buffer hit, PostgreSQL already has the page where it needs it. On a miss, a buffered file read can still get the bytes from the OS cache in RAM. The slowest case is when the request has to reach the storage device. [PostgreSQL shared buffers](https://www.postgresql.org/docs/current/runtime-config-resource.html#GUC-SHARED-BUFFERS)

> [!NOTE]
> The same idea shows up in RocksDB's **block cache**. It keeps uncompressed SSTable blocks in RAM under a memory budget, so a hit can save both a file read and decompression. When it evicts a block, it can discard the copy because the SSTable is unchanged. The **memtable** holds new writes until they are flushed into an SSTable. With buffered I/O, RocksDB can use the OS file cache as well. [LSM Trees](04-lsm-trees.md), [RocksDB block cache and OS cache](https://github.com/meta/rocksdb/wiki/Memory-usage-in-RocksDB#block-cache)

### 3.3 How tall is the index?

The lookup for 42 visits four index pages and one heap page. To see how four levels can serve a billion keys, use 400 entries per leaf and 400 child pointers per parent as a sizing model. The number of children a parent can point to is its **fanout**.

```text
2,500,000 leaves     1 billion keys ÷ 400
    6,250 parents    2,500,000 ÷ 400
       16 parents    6,250 ÷ 400, rounded up
        1 root       Points to those 16 pages
```

The 6,267 pages above the leaves take about **49 MiB**. If they stay in the buffer pool, the remaining two requests are for leaf 22 and heap page 1842. If both pages miss PostgreSQL's buffer pool and the OS file cache, the lookup needs two storage reads. At an illustrative 100 µs per read, that's about 200 µs of the 1 ms target. The measured latency also includes work such as query execution and queueing.

> [!NOTE]
> Each tree node occupies a full 8 KiB page even when partly empty. If the same index held 1,000 keys in three leaves and one root, those would be four tree pages plus the **metapage** at page 0. The metapage records where to find the root, whose page number can change as the tree grows. An index with 1,000 tree nodes takes about 7.81 MiB for the nodes and has 1,001 pages including its metapage. [PostgreSQL B-tree structure](https://www.postgresql.org/docs/current/btree.html#BTREE-STRUCTURE)

## 4. Inserting, updating, and deleting rows

Every SQL statement runs inside a **transaction**. If no transaction is open and you send a single `INSERT`, `UPDATE`, or `DELETE`, PostgreSQL starts a transaction for it and commits when the statement succeeds. You can also put several statements between `BEGIN` and `COMMIT`. An insert for user 437 and an update for user 42 can then commit together, and a `ROLLBACK` cancels both. [PostgreSQL transactions](https://www.postgresql.org/docs/current/tutorial-transactions.html)

The statements modify heap and index pages as they run. Other sessions can see those changes after the transaction commits. Start with the pages an insert changes.

### 4.1 Insert user 437

Run `INSERT INTO users (id, email) VALUES (437, 'new@x')`. PostgreSQL uses its **free space map** to find a heap page with room for both the tuple and its slot. If it can't find space in the existing pages, it can extend the heap. Here it finds room on page 1901, which the cache figure just loaded. It writes the tuple into slot 1 and stores the inserting transaction's ID in the tuple header.

The heap can place 437 wherever it fits. To let a lookup find the tuple, PostgreSQL adds `437 → (1901, 1)` to `users_pkey`. The index puts the entry in key order and checks that 437 is available. A live row already using that ID would cause a duplicate-key error. [PostgreSQL free space map](https://www.postgresql.org/docs/current/storage-fsm.html), [PostgreSQL uniqueness checks](https://www.postgresql.org/docs/current/index-unique-checks.html)

The same index descent we used for reads takes 437 to leaf 22. If the leaf has room, PostgreSQL inserts the entry in order. In this example leaf 22 is full, so it splits.

![Before the split, page 5 points to leaves 22 and 23. After the split, it also points to leaf 72 for IDs 400–799. A forward scan follows leaf pages 22, 72, and 23 in key order.](./assets/database-storage-engines/06-btree-split.svg)

PostgreSQL uses page 72 for the new leaf and splits the entries at 400 in this example. Leaf 22 keeps the entries below 400, including user 42. Page 72 gets the entries from 400 through 799, including the new entry for 437. Moving an index entry leaves its heap tuple where it is.

To route later lookups, PostgreSQL adds separator `400` and a pointer to page 72 in parent page 5. A lookup for 42 still goes to page 22, while a lookup for 437 goes to page 72.

Numbers such as 22 and 72 are page numbers in the `users_pkey` index. A leaf is one of those index pages. Each leaf holds entries ordered by `users.id`. A forward range scan follows sibling pointers in key order. Page 22 covers IDs 40–399, page 72 covers 400–799, and page 23 starts at 800. So the forward links now go **22 → 72 → 23**. [PostgreSQL B-tree sibling links](https://github.com/postgres/postgres/blob/REL_18_STABLE/src/backend/access/nbtree/README)

Page 5 has room for the new pointer, so the split stops there. If page 5 were full, it would split and its parent would need a new separator. The tree gains a level only when the root splits and PostgreSQL creates a new root above it. [PostgreSQL B-tree implementation](https://www.postgresql.org/docs/current/btree.html#BTREE-STRUCTURE)

The insert leaves dirty heap and index pages in the buffer pool. PostgreSQL also puts change records in the **write-ahead log** (WAL). Section 5 follows the order of those edits and log records.

### 4.2 Why an update creates a second tuple

Start with user 42 at `(1842, 1)`, where the email is `a@x`. Transaction 100 inserted this tuple and committed. Reader R runs a `SELECT` at **Repeatable Read** and sees `a@x`. That first query takes a **snapshot**, which fixes the view of other transactions' changes that R will use for the rest of its transaction. [PostgreSQL transaction isolation](https://www.postgresql.org/docs/current/transaction-iso.html#XACT-REPEATABLE-READ)

In another session, transaction 150 starts with `BEGIN` and runs `UPDATE users SET email = 'b@x' WHERE id = 42`. Leave that transaction open for now. PostgreSQL has already written the new tuple to slot 4 of the cached heap page 1842. It keeps the old tuple at slot 1 so R can still read `a@x` using its earlier snapshot.

![Transaction 150 adds b@x at slot 4 and leaves a@x at slot 1. The old tuple's header links to the new tuple, and the primary-key index entry still points to slot 1.](./assets/database-storage-engines/14-postgres-hot-update.svg)

PostgreSQL stores transaction IDs in each tuple's header so it can tell which transaction created or retired that version. These are database-assigned IDs. Both tuples still have the same user ID, 42.

- **`xmin`** is the ID of the transaction that created this tuple. Slot 1 has `xmin = 100` because the original insert created it. Slot 4 has `xmin = 150` because the update created it.
- **`xmax`** identifies the transaction that replaced or deleted this tuple in our example. The update sets slot 1's `xmax` to 150. The new tuple at slot 4 has no replacing or deleting transaction yet.

The same ID ties the two changes to one outcome. When a reader can see 150's commit, the retirement of `a@x` and the creation of `b@x` take effect together. If 150 also updated user 437, that new tuple could have `xmin = 150` too. A tuple is one version of one row. A transaction groups the changes that commit or roll back together. [PostgreSQL system columns](https://www.postgresql.org/docs/current/ddl-system-columns.html), [PostgreSQL visibility checks](https://doxygen.postgresql.org/heapam__visibility_8c.html)

> [!NOTE]
> A row lock can also set `xmax`. PostgreSQL uses other bits in the tuple header to distinguish a lock from an update or delete. [PostgreSQL tuple headers](https://github.com/postgres/postgres/blob/REL_18_STABLE/src/include/access/htup_details.h)

The old tuple's header also stores a link, `t_ctid = (1842, 4)`, to the new tuple. The indexed column `id` stayed the same, and both tuples fit on one page. That lets PostgreSQL use a **heap-only tuple** (HOT) update. It keeps one entry in `users_pkey`, pointing to slot 1. The new version can be reached from there without another index entry. [PostgreSQL HOT updates](https://www.postgresql.org/docs/current/storage-hot.html)

### 4.3 How a read picks the old or new tuple

Before transaction 150 commits, a `SELECT` in another session still reads `a@x`. Both tuples are already on the heap page. The transaction ID tells PostgreSQL whose change it is, the transaction's status tells it whether that change committed, and the snapshot tells it whether this reader can see the commit. Keeping multiple versions so each reader can use its own snapshot is **multi-version concurrency control** (MVCC). [PostgreSQL transaction isolation](https://www.postgresql.org/docs/current/transaction-iso.html)

Now let 150 commit. R repeats `SELECT email FROM users WHERE id = 42` with its original snapshot, and a new reader runs the same query with a fresh snapshot. Both readers start at the same index entry, `42 → (1842, 1)`. In this HOT chain, PostgreSQL starts at slot 1 and tests each tuple in order until it finds one visible to the reader's snapshot. [PostgreSQL HOT-chain search](https://doxygen.postgresql.org/heapam__indexscan_8c_source.html#l00070)

1. **R still sees `a@x`.** At slot 1, `xmin = 100` refers to a transaction that had already committed when R took its snapshot. `xmax = 150` refers to a change outside that snapshot. Slot 1 is visible, so PostgreSQL returns its email and stops there.
2. **A fresh reader sees `b@x`.** At slot 1, the fresh snapshot sees 150's commit, so `xmax = 150` makes that version invisible. PostgreSQL follows the link to slot 4. Its `xmin = 150` is visible to the fresh snapshot, and no visible transaction has replaced it. PostgreSQL returns `b@x` from slot 4.

> [!NOTE]
> At the default **Read Committed** level, each statement takes a fresh snapshot. A `SELECT` that starts before 150 commits sees `a@x`. A second `SELECT` that starts after the commit can see `b@x`, even in the same transaction. Repeatable Read keeps the first snapshot, which is why R can still see `a@x`. [PostgreSQL Read Committed](https://www.postgresql.org/docs/current/transaction-iso.html#XACT-READ-COMMITTED)

> [!NOTE]
> A write's **LSN** is its position in the log. If 150 updates user 42 and stays open while 170 updates user 437 and commits, a fresh snapshot can see 170's change and still reads `a@x` for user 42. The tuple's `xmin` identifies which writer's commit the reader must check. [PostgreSQL visibility checks](https://doxygen.postgresql.org/heapam__visibility_8c.html)

### 4.4 What if the new tuple needs another page?

So far the two readers could use one index entry because both tuples fit on page 1842. Replay the email update with less free space on that page. The old tuple stays in slot 1. PostgreSQL finds room for `b@x` in slot 1 of another heap page, 1902. Even though the tuples now live on different pages, the same transaction IDs tie them together. The old tuple gets `xmax = 150`, and the new tuple gets `xmin = 150`.

![A cross-page update leaves two index entries for 42. The old entry points to a@x at (1842, 1), and the new entry points to b@x at (1902, 1). The original snapshot sees a@x and a fresh snapshot after commit sees b@x.](./assets/database-storage-engines/16-postgres-cross-page-update.svg)

A HOT chain stays within one heap page. With the replacement on page 1902, PostgreSQL adds a second index entry, `42 → (1902, 1)`, and keeps `42 → (1842, 1)` for readers that still need the old version. A lookup for 42 now gets both addresses from the index. The index scan uses those two TIDs to fetch the candidates, and the same heap visibility checks let R return only `a@x` and the fresh reader return only `b@x`. The primary key still enforces uniqueness because no snapshot can see both versions as separate rows. [PostgreSQL HOT updates](https://www.postgresql.org/docs/current/storage-hot.html), [PostgreSQL index uniqueness checks](https://www.postgresql.org/docs/current/index-unique-checks.html)

> [!NOTE]
> The old tuple can still record the replacement's address in `t_ctid`. An ordinary index scan follows that link within a HOT chain. For this cross-page update, it reaches the new version through the new index entry. [PostgreSQL tuple headers](https://github.com/postgres/postgres/blob/REL_18_STABLE/src/include/access/htup_details.h), [PostgreSQL HOT-chain search](https://doxygen.postgresql.org/heapam__indexscan_8c_source.html#l00215)

If `email` had a B-tree index, changing it would also prevent HOT, even if the new tuple fit on page 1842. PostgreSQL would add entries for the replacement's TID in both indexes. If transaction 150 changed `id` itself from 42 to an unused 1042, the new primary-key entry would be under 1042. After commit, a fresh snapshot finds the row under 1042, while R can still find its version under 42. PostgreSQL logs the heap and index changes in each case.

### 4.5 Delete user 42

Return to the same-page update in section 4.2. Transaction 150 has committed, so the current version of user 42 holds `b@x` at slot 4 on heap page 1842. Now transaction 160 runs `DELETE FROM users WHERE id = 42`. PostgreSQL follows `42 → (1842, 1)` in the index and the link from slot 1 to slot 4.

PostgreSQL records the delete in **the existing tuple's header**. Slot 4 keeps its email and `xmin = 150`, and gets `xmax = 160`. The index entry still points to slot 1, and the chain still ends at slot 4. [PostgreSQL system columns](https://www.postgresql.org/docs/current/ddl-system-columns.html), [PostgreSQL heap delete](https://github.com/postgres/postgres/blob/REL_18_STABLE/src/backend/access/heap/heapam.c#L2934-L2956)

While 160 is open, a separate reader that can see transaction 150 still gets `b@x`. A rollback leaves `b@x` visible because the transaction that tried to delete it never committed. After 160 commits, a fresh snapshot sees that both versions were retired. The index can still lead to the page, but the lookup returns zero rows.

| When the reader took its snapshot | Result of looking up 42 after 160 commits |
|---|---|
| After the original insert committed and before 150 committed | `a@x` from slot 1 |
| After 150 committed and before 160 committed the delete | `b@x` from slot 4 |
| After 160 committed the delete | No row |

> [!NOTE]
> A RocksDB delete adds a separate **tombstone** entry that hides older values for the key. PostgreSQL records the deleting transaction in the tuple that already holds the value. In each engine, older snapshots can keep the old bytes around. [LSM Trees](04-lsm-trees.md)

Once no active snapshot can see either version, PostgreSQL can reclaim the tuple space and remove the index entry, as section 7 shows. The next section follows the heap and index changes into PostgreSQL's WAL.

## 5. From a page change to a durable commit

### 5.1 What the statement writes in RAM

PostgreSQL keeps heap and index pages in `shared_buffers` and stages log records in separate WAL buffers, sized by `wal_buffers`. The pages are written to table and index files. The log records go to `pg_wal`. [Write-Ahead Logging and Crash Recovery](02-write-ahead-logging.md#2-what-the-database-writes-while-the-transaction-runs), [PostgreSQL WAL buffer settings](https://www.postgresql.org/docs/current/runtime-config-wal.html#GUC-WAL-BUFFERS)

Run the insert for user 437 again, this time with room in index page 22.

![The insert edits heap page 1901 and logs the change, then edits index page 22 and logs that change. The page headers store the end positions of the respective WAL records.](./assets/database-storage-engines/17-postgres-heap-and-index-write.svg)

PostgreSQL puts the tuple in slot 1 of heap page 1901 and appends the heap insert record. It uses the tuple's address to add `437 → (1901, 1)` to index page 22, then appends the B-tree insert record. For each page, PostgreSQL holds the page lock through the edit, the WAL append, and the update to the page's log position (**LSN**). A leaf split also logs the changes to the leaves and their parent. [PostgreSQL insert order](https://github.com/postgres/postgres/blob/REL_18_STABLE/src/backend/executor/nodeModifyTable.c#L1151-L1162), [Heap insert](https://github.com/postgres/postgres/blob/REL_18_STABLE/src/backend/access/heap/heapam.c#L2018-L2130), [B-tree insert](https://github.com/postgres/postgres/blob/REL_18_STABLE/src/backend/access/nbtree/nbtinsert.c#L1203-L1320)

When an update needs a new index entry, PostgreSQL makes and logs the heap changes first as well. Transaction 150's HOT update needs only the heap change because the index already points to the head of the chain. [PostgreSQL update order](https://github.com/postgres/postgres/blob/REL_18_STABLE/src/backend/executor/nodeModifyTable.c#L2159-L2186), [PostgreSQL HOT updates](https://www.postgresql.org/docs/current/storage-hot.html)

### 5.2 Committing the HOT update

When the client sends `COMMIT` for transaction 150, PostgreSQL appends the commit record. With [local synchronous commit](02-write-ahead-logging.md#3-what-a-synchronous-commit-waits-for), it acknowledges success after WAL is durable through that record. Heap page 1842 can still be dirty in RAM with `b@x` at slot 4. [PostgreSQL commit code](https://github.com/postgres/postgres/blob/REL_18_STABLE/src/backend/access/transam/xact.c#L1349-L1419)

## 6. Recovering after a power cut

Suppose power fails just after the acknowledgment and the heap file still has the old page. [WAL replay](02-write-ahead-logging.md#4-recovering-after-a-crash) restores slot 4 and the link to it from slot 1. The commit record restores 150's committed status. The index entry still points to slot 1, so a fresh lookup follows the restored HOT chain to `b@x`.

If the crash happens with the heap change durable in WAL and 150 still open, replay can restore those same tuple bytes. A fresh lookup sees `a@x` because its replacement belongs to a transaction that never committed. [PostgreSQL write-ahead logging](https://www.postgresql.org/docs/current/wal-intro.html), [PostgreSQL transaction visibility](https://www.postgresql.org/docs/current/transaction-iso.html)

## 7. Reusing space after old readers finish

### Pruning old tuples on a heap page

Return to page 1842 after transaction 150 commits. Reader R still sees `a@x` at slot 1. In this run, user 42 changes their email again. The indexed ID stays the same and the new tuple, `c@x`, fits at slot 5. After that update commits, a fresh reader sees `c@x`, and the one index entry still points to slot 1. Page 1842 now has three versions of the same row.

R's snapshot keeps `a@x` available even between queries. Once R finishes and PostgreSQL can determine that no remaining snapshot could see either old version, PostgreSQL can remove the old tuple bytes. This is **pruning**. It can happen during a later visit to the page, including a read, if the page qualifies and PostgreSQL can take the page's cleanup lock. [PostgreSQL HOT updates](https://www.postgresql.org/docs/18/storage-hot.html), [PostgreSQL pruning code](https://github.com/postgres/postgres/blob/REL_18_STABLE/src/backend/access/heap/pruneheap.c#L191-L243)

![Before pruning, the index reaches c@x through slots 1, 4, and 5 on page 1842. After pruning, slot 1 redirects to slot 5, slot 4 is reusable, and the index still points to slot 1.](./assets/database-storage-engines/19-postgres-heap-pruning.svg)

PostgreSQL removes the bytes for `a@x` and `b@x` and packs the remaining tuples together. That adds space to the free gap from section 2.2. It can reuse slot 4 immediately after pruning because the index points to slot 1. Slot 1 becomes a redirect to slot 5, keeping the index's existing address `(1842, 1)` usable. Another update can use the bytes the old tuples freed. [PostgreSQL HOT updates](https://www.postgresql.org/docs/18/storage-hot.html), [PostgreSQL page layout](https://www.postgresql.org/docs/18/storage-page-layout.html)

### Vacuuming the heap and its indexes

Continue this run with the delete from section 4.5, now with `c@x` at slot 5. After the delete commits and no snapshot can still see the row, there’s no live version left for the index entry `42 → (1842, 1)` to find. PostgreSQL has to clean up both the heap and the index before that address can be reused. Assume this `VACUUM` pass includes index cleanup.

1. `VACUUM` scans the heap, prunes dead tuple bytes where it can, and collects the dead slot's address `(1842, 1)`.
2. During index cleanup, it removes the entry that points to that address.
3. It makes slot 1 reusable. That order prevents an old index entry from leading to a different row that later takes the same slot. [PostgreSQL vacuum phases](https://www.postgresql.org/docs/18/progress-reporting.html#VACUUM-PHASES), [PostgreSQL index cleanup](https://www.postgresql.org/docs/18/btree.html#BTREE-DELETION)

**Autovacuum** schedules plain `VACUUM` in the background as dead versions accumulate. Normal reads and writes can continue while plain `VACUUM` works on the table. Any older snapshot that can still see a tuple delays reclaiming that tuple's space. An update-heavy table can grow even while its live row count stays flat if old versions accumulate faster than cleanup can reclaim them. [PostgreSQL routine vacuuming](https://www.postgresql.org/docs/18/routine-vacuuming.html)

> [!NOTE]
> PostgreSQL uses *parallel vacuum* for a more specific feature. A manual `VACUUM` can use separate workers for eligible indexes on the same table. The `users` example has one index, so it doesn't get extra index workers for that table. [PostgreSQL VACUUM](https://www.postgresql.org/docs/18/sql-vacuum.html)

> [!NOTE]
> A B-tree leaf that is about to split can sometimes free room by removing obsolete index entries on that leaf. PostgreSQL calls one such path **bottom-up index deletion**. Plain `VACUUM` handles cleanup across the table and its indexes. [PostgreSQL B-tree deletion](https://www.postgresql.org/docs/18/btree.html#BTREE-DELETION)

### Reusing space and shrinking the file

If cleanup frees space in the middle of the heap file, PostgreSQL can put future tuples in those pages. The **free space map** helps an insert find a page with room. Plain `VACUUM` can sometimes return disk space by truncating fully empty pages at the end of the file. [PostgreSQL free space map](https://www.postgresql.org/docs/18/storage-fsm.html), [PostgreSQL space recovery](https://www.postgresql.org/docs/18/routine-vacuuming.html#VACUUM-FOR-SPACE-RECOVERY)

`VACUUM FULL` packs the table into a new copy and rebuilds its indexes. That can shrink a file that has free space spread across many pages. It requires an `ACCESS EXCLUSIVE` table lock and extra disk space while the old and new copies coexist. [PostgreSQL space recovery](https://www.postgresql.org/docs/18/routine-vacuuming.html#VACUUM-FOR-SPACE-RECOVERY)

> [!NOTE]
> RocksDB also keeps versions that older snapshots can still see. [LSM compaction](04-lsm-trees.md#6-organizing-files-with-compaction) can discard obsolete versions as it merges sorted files into new ones.

## 8. How other storage engines organize the same work

### 8.1 InnoDB puts the row in the primary-key leaf

Put the same `users` table in MySQL with InnoDB, starting before the email update. Keep `id` as the primary key. InnoDB stores the table's rows in the leaves of the primary-key B+ tree. This tree is called the **clustered index**. A lookup for `id = 42` reaches a leaf entry that has the row's values, including `email = 'a@x'` and `name = 'Asha'`. A range scan by `id` can read rows in key order by following those leaves.

`CREATE INDEX users_email_idx ON users (email)` builds a second B+ tree for the same SQL table. This **secondary index** has its own root and its leaves are ordered by email. Its entry for Asha contains `('a@x', 42)`. The email tells InnoDB where to find the entry in this tree. The ID tells it how to find the row in the clustered tree. [InnoDB clustered and secondary indexes](https://dev.mysql.com/doc/refman/8.4/en/innodb-index-types.html)

![One InnoDB users table contains two B+ trees. A secondary lookup for email a@x finds id 42, which leads to the row with name Asha in the clustered index.](./assets/database-storage-engines/13-innodb-clustered-and-email-indexes.svg)

For `SELECT name FROM users WHERE email = 'a@x'`, InnoDB first searches the email tree and gets `id = 42` from the matching entry. It then searches the primary-key tree for 42 and reads `name` from the row at that leaf. A lookup that starts with `id = 42` can go directly to the primary-key tree.

> [!NOTE]
> With InnoDB's file-per-table setup, both trees live in the same `users.ibd` file. [InnoDB file-per-table storage](https://dev.mysql.com/doc/refman/8.4/en/innodb-file-per-table-tablespaces.html)

Now run the same change from `a@x` to `b@x`. The clustered leaf holds the current row. A reader with an older read view follows the row's undo pointer and reconstructs `a@x` from an **undo record**. InnoDB's purge can remove the record once older read views stop needing it. During crash recovery InnoDB uses redo to restore pages and undo to roll back incomplete transactions. [InnoDB row versions](https://dev.mysql.com/doc/refman/8.4/en/innodb-multi-versioning.html), [InnoDB recovery](https://dev.mysql.com/doc/refman/8.4/en/innodb-recovery.html)

### 8.2 LSM engines batch changes across keys

In PostgreSQL, the new version of user 42 went into a cached heap page and the change went into WAL. If many updates hit that page while it is cached, PostgreSQL can write them back together. Scattered updates can dirty many different pages for the same volume of row changes.

For example, if each of 10,000 changes per second carries 100 B of logical data and triggers its own 8 KiB page write-back, that is 1 MB/s of payload and about 82 MB/s of page writes. At ten changes per page write-back, it is about 8.2 MB/s. **Write amplification** is the ratio of physical bytes written to logical bytes changed. These two estimates count heap page writes alone. To measure it for the engine, count the WAL and writes to other pages too.

To make the same change with RocksDB, the application can call `Put` for key `user:42` with a value containing `b@x`. In the standalone write path, RocksDB records the write in its WAL and puts the new version in a **memtable**, a sorted structure in RAM. The memtable batches writes across keys and eventually flushes them to a new sorted file. **Compaction** merges sorted files in the background. It writes the output sequentially and can rewrite the same entry several times as files are merged again. [RocksDB overview](https://github.com/facebook/rocksdb/wiki/RocksDB-Overview)

Now put that write inside a RocksDB transaction. With the default `WriteCommitted` policy, the new value stays in the transaction's private batch until commit. In our PostgreSQL example, the `UPDATE` already put `b@x` in the shared heap page while transaction 150 was still open, so readers check the tuple's transaction IDs against their snapshots. RocksDB also offers policies that put unfinished writes into the shared memtable earlier. Those policies add a commit check to the read path. See §7 of [LSM Trees](04-lsm-trees.md) for a reader that encounters a prepared write. [RocksDB transaction write policies](https://github.com/meta/rocksdb/wiki/WritePrepared-Transactions)

> [!NOTE]
> MyRocks adds a relational storage layer on top of RocksDB. MySQL still accepts SQL, while MyRocks represents rows and indexes as key-value entries. The MyRocks authors describe using this design for Facebook's MySQL User Database. [MyRocks paper](https://www.vldb.org/pvldb/vol13/p3217-matsunobu.pdf)

### 8.3 What to measure before choosing an engine

A PostgreSQL point read follows an index path to the heap. In an LSM engine, recent writes can be in memory and earlier versions in several sorted files. A point read checks the relevant sources for the latest visible version. File key ranges and Bloom filters, which can tell whether a key is definitely absent, help rule out files. A range scan reads from the overlapping sorted sources and merges their results in key order.

| Workload observation | What to measure |
|---|---|
| Range scans are frequent or large | Compare the page engine's leaf and heap reads with the LSM engine's work merging overlapping sources. A clustered B+ tree can read whole rows in leaf order. |
| Writes repeatedly touch a small page set | Measure how many changes each dirty page absorbs before write-back. A warm page cache can make the page-based engine efficient. |
| Sustained writes hit random keys across data much larger than RAM | Compare page misses and write-back with LSM flush and compaction I/O. Test whether compaction can keep up while reads meet their latency target. |

The [LSM Trees chapter](04-lsm-trees.md) follows the write from the memtable to sorted files, then walks through a point read and successive compactions with actual key ranges. For choices across database families, see [Storage Families](01-storage-families.md).

## 9. Incidents

### A point read slows after restart

Disk reads rise and p99 for the same indexed lookup is high until the workload has run for a while.

<details><summary>What to check</summary>Compare index and heap buffer hits before and after restart. Internal pages and hot leaves must be loaded again. Compare physical I/O too. The operating system can serve some cache misses from its own cache.</details>

### A table grows while its live row count stays flat

PostgreSQL reports many dead tuples and a session has held an old snapshot for hours. In InnoDB the comparable symptom is a growing history list.

<details><summary>What to check</summary>Identify which snapshots or read views still need old versions. PostgreSQL may be unable to reclaim tuples in the heap. InnoDB may be unable to purge old undo records. Compare the oldest active snapshot with the update rate and the progress of vacuum or purge.</details>

### PostgreSQL warns about transaction ID wraparound

`age(datfrozenxid)` keeps climbing, even though routine vacuum runs.

<details><summary>What to check</summary>Check the age of the oldest unfrozen transaction IDs and whether vacuum can finish on the oldest tables. PostgreSQL uses a finite transaction ID space. Vacuum freezes old tuples so future readers can still recognize them as old and committed after IDs wrap. This work is needed even on tables with few updates.</details>

## 10. Interview use

| Question | Walk through |
|---|---|
| How does `SELECT email FROM users WHERE id = 42` find its data? | Follow the B+ tree to a TID and then the heap slot. Count index levels separately from physical reads. For InnoDB, stop at the clustered leaf. |
| Why does a long report increase storage usage? | Name the older version it still needs, where that version lives, and what keeps vacuum or purge from reclaiming it. |
| When would you test an LSM engine? | Estimate how many pages the write workload touches. Compare actual bytes written and tail read latency under sustained compaction, using the same dataset and query mix. |

> [!TIP]
> Run `EXPLAIN (ANALYZE, BUFFERS) SELECT email FROM users WHERE id = 42;` to see the plan and its shared-buffer hits and reads. A shared-buffer read can still come from the OS cache. [PostgreSQL EXPLAIN](https://www.postgresql.org/docs/current/sql-explain.html)

## 11. Check yourself

1. The index entry for user 42 points to `(1842, 1)`. The tuple moves within the page. Which address changes?
2. The root and internal levels are cached. The leaf and heap page are each absent from both caches. How many storage reads does the point lookup need in this model?
3. The update to `b@x` no longer fits on page 1842. How does a read find the new version?
4. After 150 commits, what do R and a fresh reader see? What changes for a fresh reader after the delete commits?
5. Transaction 150 writes a tuple, then 170 writes and commits while 150 stays open. What does a fresh snapshot see?

<details><summary>Answers</summary>1. The offset stored in slot 1 changes. The TID stays the same. 2. Two, one for the leaf and one for the heap page. 3. The index yields two TIDs for 42, one per heap page. PostgreSQL checks each candidate against the snapshot and returns the visible version. 4. R sees a@x at slot 1. A fresh reader sees b@x at slot 4. After the delete commits, a fresh reader sees no row, even if the index entry still exists. 5. The fresh snapshot sees 170's change and reads a@x for user 42 because 150 is still open.</details>

## 12. Related notes

- [Storage Families](01-storage-families.md) for choosing a data model and database family.
- [Write-Ahead Logging and Crash Recovery](02-write-ahead-logging.md) for the commit, redo, and checkpoint mechanisms.
- [LSM Trees](04-lsm-trees.md) for memtables, SSTable lookups, compaction, and recovery.
- [Index Fundamentals](../03-data-modeling/07-index-fundamentals.md) for selecting index keys and recognizing index-only queries.
- [B+ Tree](../../dsa/b-plus-tree.md) for implementation and split mechanics.
- [Transaction Isolation and MVCC](../06-consistency/01-transaction-isolation-and-mvcc.md) for snapshots, visibility, and isolation levels.
- [Replication](../05-scaling-data/01-replication.md) for shipping WAL to followers.
