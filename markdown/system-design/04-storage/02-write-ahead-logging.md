# Write-Ahead Logging and Crash Recovery

## 1. Changing a row in memory

User 42's email is `a@x`. The row lives on page 1842 of `users.dat`. A **page** is a numbered block of bytes in the data file. The client starts transaction 150 and asks the database to change the email to `b@x`.

![The database loads page 1842 from users.dat into the page buffers, then edits the copy in RAM. The file still contains a@x.](assets/write-ahead-logging/00-editing-a-page.svg)

The engine loads page 1842 into its **page buffers** if it isn't already there. It edits that copy in RAM. The cached page now holds the updated email, `b@x`. The copy in `users.dat` still holds `a@x`. The engine calls the cached copy **dirty** because it has changes waiting to be written back to the file.

If power fails at this point, RAM loses its contents and the engine will find `a@x` when it opens the file. To make the update survive, the engine needs to save either the changed page or enough information to rebuild it.

## 2. What the database writes while the transaction runs

The engine uses a separate file to save a description of the update. This file is the **write-ahead log (WAL)**. To record the edit, the engine puts the update record in a separate area of RAM called the **WAL buffer**. It holds the record until the engine writes it to the log file. The page buffer holds the edited page. The WAL buffer holds instructions for reproducing the edit later.

The update record identifies the transaction and tells recovery which page to change. The exact encoding varies by engine. For this example, the record carries the information below. [PostgreSQL WAL introduction](https://www.postgresql.org/docs/current/wal-intro.html), [ARIES recovery paper](https://people.csail.mit.edu/tdanford/6830papers/mohan-aries.pdf)

```text
Update record
  Transaction   150
  Target        users.dat, page 1842
  Change        Set user 42's email to b@x
```

### 2.1 When the dirty page can be written back

Say the engine needs the buffer slot for another page. To reuse the slot, it has to write the dirty copy of page 1842 back to `users.dat`. Before it does that, it needs to know whether the update record can survive a power cut.

The engine can edit page 1842 in RAM first and then put the update record in the WAL buffer. Page 1842 already holds `b@x` in RAM throughout the steps below.

| Where the update record is | Can the engine write page 1842 to `users.dat`? |
|---|---|
| The record is still being prepared. | No. The page stays in RAM. |
| The record is in the database's WAL buffer. | No. The log record is still in RAM. |
| The engine has written the WAL bytes to the file, and they're still only in the operating system's cache. | No. A power cut could still lose the log bytes. |
| The WAL has been synced through the end of the update record. | Yes. The engine can write back the page and reuse the slot. |

> [!IMPORTANT]
> The engine makes the update record durable **before** sending the changed page to its data file. This is the write-ahead rule. If the page reached disk first and power failed, recovery could find the changed page with no log record for the edit. [PostgreSQL write-ahead rule](https://www.postgresql.org/docs/current/wal-intro.html)

The page stores the log position that write-back must wait for. This position is called a **log sequence number (LSN)**. In our example the update record ends at 120, so the engine stores 120 in the page header as its **page LSN**. If the durable WAL already reaches 120, the engine can write the page immediately. Otherwise, it syncs the WAL through 120 first. [PostgreSQL page layout](https://www.postgresql.org/docs/current/storage-page-layout.html), [PostgreSQL page write-back](https://github.com/postgres/postgres/blob/REL_18_STABLE/src/backend/storage/buffer/bufmgr.c#L4053-L4116)

Once the update record is durable, PostgreSQL can write back page 1842 while transaction 150 is still open. At synchronous commit, it has to make the commit record durable too.

## 3. What a synchronous commit waits for

Take the run where the engine keeps page 1842 dirty in RAM and the update record is still in the WAL buffer. When the client sends `COMMIT` for transaction 150, the engine appends a **commit record** to that buffer to record the transaction's outcome. It ends at LSN 160. The update record at 120 comes earlier in the same log.

![The database writes the WAL records through the OS cache and syncs them to storage. It sends commit success once the WAL is durable through 160. The cached page holds b@x and users.dat still holds a@x.](assets/write-ahead-logging/01-synchronous-commit.svg)

1. The database writes the WAL bytes to the log file. With buffered I/O, that write can finish while the bytes are still in the operating system's cache.
2. The database syncs the WAL, for example with `fsync`. Once the sync completes, the log is durable through 160, including the earlier update at 120.
3. The database sends success to the client. This is a **local synchronous commit**. At that moment, `users.dat` can still hold `a@x` because the durable log contains both the update and the commit. [PostgreSQL WAL reliability](https://www.postgresql.org/docs/current/wal-reliability.html), [PostgreSQL WAL and commit](https://www.postgresql.org/docs/current/wal-async-commit.html)

A transaction may change pages at several offsets in several files. The database can make those changes recoverable by appending to one log and waiting for one sync, then write the data pages back separately. [PostgreSQL WAL introduction](https://www.postgresql.org/docs/current/wal-intro.html)

> [!NOTE]
> SQLite in WAL mode writes whole revised pages into its WAL. It can put the commit marker on the transaction's final page record. With `synchronous=FULL`, SQLite syncs the WAL at each commit. [SQLite WAL file format](https://www.sqlite.org/fileformat.html#walformat), [SQLite sync modes](https://www.sqlite.org/wal.html#performance_considerations)

## 4. Recovering after a crash

Cut power just after the client receives success in section 3. The dirty copy in RAM is gone. The engine opens `users.dat` and finds page 1842 with `a@x`. The old page's header shows LSN 80 from an earlier change. The WAL still has the update and the commit.

![Recovery loads page 1842 at LSN 80 and reads the durable WAL. The update at 120 produces b@x on the page, and the commit at 160 restores the outcome of transaction 150.](assets/write-ahead-logging/02-crash-recovery.svg)

1. **Apply the missing update.** The engine reads the update at 120. Page 1842 is still at 80, so the engine applies the logged change in RAM and sets the page LSN to 120. Reproducing a missing change from its log record is called **redo**.
2. **Recover the commit.** The engine reads the commit record at 160 and restores transaction 150's committed status. A fresh lookup for user 42 can now return `b@x`. [ARIES page redo](https://people.csail.mit.edu/tdanford/6830papers/mohan-aries.pdf), [PostgreSQL WAL introduction](https://www.postgresql.org/docs/current/wal-intro.html)

Suppose page 1842 had already reached disk intact before the crash. Its header would say 120, so recovery could skip the update record and still recover the commit. The same check works if recovery writes the restored page and power fails again. The next restart can see which changes are already present. [ARIES page redo](https://people.csail.mit.edu/tdanford/6830papers/mohan-aries.pdf)

> [!NOTE]
> Page redo works whether the row lives in a heap page or a B-tree leaf. An LSM engine such as RocksDB stores recent writes in a sorted in-memory table called a **memtable**. On restart, RocksDB replays the log records still needed to rebuild that table. Writes already covered by durable sorted files need no replay into the memtable. [RocksDB WAL lifecycle](https://github.com/meta/rocksdb/wiki/Write-Ahead-Log-%28WAL%29), [LSM Trees](04-lsm-trees.md#8-recovering-the-live-files-and-recent-writes)

### 4.1 If power fails before commit

Run the same update again and stop before the client sends `COMMIT`. Suppose the update record at 120 is already durable. In an engine that allows early page write-back, page 1842 can also reach the data file at this point. Its WAL requirement has been met, and transaction 150 is still open.

Recovery can find the update record and even the updated page. It still needs to treat 150 as unfinished, so user 42's email is `a@x` after restart. One approach is to roll back the change using saved information about the old state. This is called **undo**. An engine that keeps both row versions can instead hide the unfinished version and let a later cleanup reclaim its space. [ARIES recovery paper](https://people.csail.mit.edu/tdanford/6830papers/mohan-aries.pdf)

> [!NOTE]
> InnoDB uses redo and rolls back unfinished transactions during crash recovery. PostgreSQL can replay the new tuple's bytes but keep that tuple invisible because the inserting transaction never committed. [InnoDB crash recovery](https://dev.mysql.com/doc/refman/8.4/en/innodb-recovery.html), [PostgreSQL recovery of the HOT update](03-database-storage-engines.md#6-recovering-after-a-power-cut)

### 4.2 If power fails during a write

A crash can interrupt the last WAL write. Record lengths and checksums help the engine identify the last complete, valid record. An incomplete tail can be left out of replay. Corruption inside a part of the log still needed for recovery can stop startup. [RocksDB WAL file format](https://github.com/meta/rocksdb/wiki/Write-Ahead-Log-File-Format), [RocksDB recovery modes](https://github.com/meta/rocksdb/wiki/WAL-Recovery-Modes)

A crash can also interrupt a data-page write. A **torn page** contains a mixture of old and new bytes. A redo record for the email alone may depend on bytes that the partial write damaged. Recovery needs a good copy of the page before it can apply later changes.

> [!NOTE]
> PostgreSQL can restore a full-page image saved in WAL. InnoDB's doublewrite buffer keeps a separate copy that recovery can use to repair a torn page before applying redo. [PostgreSQL full-page writes](https://www.postgresql.org/docs/current/runtime-config-wal.html#GUC-FULL-PAGE-WRITES), [InnoDB doublewrite buffer](https://dev.mysql.com/doc/refman/8.4/en/innodb-doublewrite-buffer.html)

## 5. How a checkpoint limits replay

### 5.1 Checking the WAL against each page

Each page has its own LSN in its header. The copy of page 1842 in `users.dat` has LSN 80. That means it already includes the changes logged for that page through 80. Its LSN on disk changes when the engine writes back a newer copy of the page.

The WAL holds changes for many pages in one stream. When recovery reaches the update record ending at 120, the record tells it to change user 42's email on page 1842.

1. Recovery loads page 1842 into RAM if needed and reads LSN 80 from its header.
2. The log record is newer than the page, so recovery applies the update in RAM and sets the page LSN to 120. If the page already had LSN 120 or higher, recovery would skip that update.
3. Recovery moves to the next WAL record. If it names a different page, recovery does the same check using that page's own LSN.

The redo pass reads the WAL in order once for all pages. Each record leads recovery to the page it needs to check. A full scan can recover the database given the complete log and a valid copy of the data files. It still has to read every old record, even when the change is already on disk. [ARIES page redo](https://people.csail.mit.edu/tdanford/6830papers/mohan-aries.pdf)

### 5.2 Where the checkpoint lets recovery start

While the database is running, it can choose a position in the WAL and make sure all page changes logged before that position are on disk. It writes the dirty pages back and syncs the data files so those changes survive a crash. Once that work is done, it records the position in a completed **checkpoint**. After a crash, recovery can start there for the whole database. [PostgreSQL checkpoint configuration](https://www.postgresql.org/docs/18/wal-configuration.html)

![The checkpoint makes changes before LSN 100 durable in the data files. Recovery can start its WAL scan at 100 and still read the update at 120 and commit at 160.](assets/write-ahead-logging/03-checkpoint-and-replay.svg)

Here the checkpoint lets recovery begin at 100. Page 1842 can still be at 80 on disk because its next change is the one at 120. Recovery reads that record and makes the same comparison as before. It gets to the same result with fewer WAL records to read.

The checkpoint can take time to finish. Its completion record ends at 140 and points back to 100, so recovery still sees the update logged at 120 while the checkpoint was running. If power fails before the new checkpoint completes, recovery uses the previous completed checkpoint. [PostgreSQL checkpoint startup](https://www.postgresql.org/docs/18/wal-internals.html)

> [!NOTE]
> The highest page LSN on disk tells you how far one page has advanced. Another page can still be missing an earlier update. PostgreSQL chooses a point in the WAL first, then writes and syncs the data files so every page change logged before that point is durable. Recovery can start at that point for the whole database. [PostgreSQL checkpoint configuration](https://www.postgresql.org/docs/18/wal-configuration.html)

### 5.3 When older WAL can be reused

The WAL spans files called **segments**. Once a checkpoint makes older segments unnecessary for crash recovery, the engine can reuse them when replication and archiving are done with them. More frequent checkpoints can shorten the next recovery scan and make the database write dirty pages more often while it runs. [PostgreSQL checkpoint configuration](https://www.postgresql.org/docs/18/wal-configuration.html), [PostgreSQL WAL archiving](https://www.postgresql.org/docs/18/continuous-archiving.html)

## 6. Waiting for WAL under load

### 6.1 Sharing the sync across commits

Transaction 150's commit ends at 160. If another transaction's commit at 200 is ready for the same sync, a single sync through 200 makes both commits durable. Each client gets its own acknowledgment after that sync. This is **group commit**. [PostgreSQL group commit](https://www.postgresql.org/docs/current/wal-intro.html)

If one sync takes 1 ms and syncs run serially, the database can do at most 1,000 syncs per second. To sustain 10,000 commits per second in that model, each sync needs to cover at least 10 commits on average. With several row changes per transaction, use the transaction rate for this calculation.

### 6.2 Acknowledging before the sync

With **asynchronous commit**, the engine can return success before making the WAL durable. That removes the wait for the sync from the client's request. If the log bytes have reached the operating system's cache, they may survive a database process crash.

> [!CAUTION]
> A power cut can lose WAL bytes that are still in memory and the acknowledged commits that depend on them. [PostgreSQL asynchronous commit](https://www.postgresql.org/docs/current/wal-async-commit.html)

## 7. Replicating with WAL

### 7.1 Starting the standby and sending changes

Add a PostgreSQL standby on a second machine. The server that takes writes is the **primary** or leader. The **standby** or follower starts with a **base backup**, a physical copy of the primary's database files. WAL records often describe changes to existing pages, so the standby needs those files as a starting point. [PostgreSQL standby setup](https://www.postgresql.org/docs/18/warm-standby.html#PREPARING-PRIMARY-FOR-STANDBY)

Once the standby is running, it asks for WAL from the position where it needs to continue. The primary streams the WAL bytes, and the standby saves them in its own WAL files and replays them into its own database pages. This is **physical replication**. The base backup supplies the initial pages. The ongoing stream carries the changes, including transaction commit records. [PostgreSQL streaming replication](https://www.postgresql.org/docs/18/warm-standby.html#STREAMING-REPLICATION), [PostgreSQL replication protocol](https://www.postgresql.org/docs/18/protocol-replication.html)

> [!NOTE]
> PostgreSQL also supports logical replication. It decodes row changes from WAL and sends those changes to the subscriber instead of sending physical page changes for replay. [PostgreSQL logical replication architecture](https://www.postgresql.org/docs/18/logical-replication-architecture.html)

### 7.2 How the primary knows where the standby is

Return to the update for user 42. The primary has sent the update ending at 120 and the commit ending at 160. As the standby processes the stream, it sends status messages back to the primary. Each message reports how far the standby has written, synced, and replayed WAL. On the primary, `pg_stat_replication` shows the last reported values for each connected standby. The primary's own `sent_lsn` shows how far it has sent WAL on that connection. [PostgreSQL standby status messages](https://www.postgresql.org/docs/18/protocol-replication.html), [PostgreSQL replication statistics](https://www.postgresql.org/docs/18/monitoring-stats.html#MONITORING-PG-STAT-REPLICATION-VIEW)

| Reported position | What the standby has done |
|---|---|
| `write_lsn` | Written WAL to its log files through this position. The bytes can still be in the OS cache. |
| `flush_lsn` | Synced WAL through this position to durable storage. |
| `replay_lsn` | Applied the log records through this position. |

The standby reports progress as its write or flush position advances, and it can send periodic updates or reply to a request from the primary. These are the last positions the primary heard about.

For example, the standby might report `write_lsn = 160` and `flush_lsn = 120`. It has written the commit record to its WAL file, and its report says the commit record is still waiting for a sync. A later report with `flush_lsn = 160` tells the primary the standby now has a durable copy of the commit. [PostgreSQL standby status reports](https://www.postgresql.org/docs/18/runtime-config-replication.html#GUC-WAL-RECEIVER-STATUS-INTERVAL)

### 7.3 When the primary acknowledges the client

The primary still makes its own WAL durable through the commit at 160, as in section 3. With **asynchronous replication**, it can then return success while the standby catches up. If the only durable copy is on the primary and that storage is lost, promoting a standby that missed the commit can lose an acknowledged write. [PostgreSQL synchronous replication](https://www.postgresql.org/docs/18/warm-standby.html#SYNCHRONOUS-REPLICATION)

With **synchronous replication**, the primary also waits for a progress reply from the required standby. Assume we configured one synchronous standby and want its WAL to be durable before acknowledging the client.

![The primary streams the update at LSN 120 and commit at LSN 160. The standby reports that it has flushed through 160 and replayed through 120. The primary can send success when waiting for standby flush.](assets/write-ahead-logging/04-wal-stream-and-ack.svg)

The standby reports `flush_lsn = 160` and `replay_lsn = 120`. The primary can return success because both machines have a durable copy of the commit record. A fresh query on the standby can still see `a@x` until it replays the commit at 160. A durable WAL record on the standby is enough to recover the change after a restart. Applying it is what makes it visible to a fresh query. [PostgreSQL synchronous commit settings](https://www.postgresql.org/docs/18/runtime-config-wal.html#GUC-SYNCHRONOUS-COMMIT)

| `synchronous_commit` | What the primary also waits for with a synchronous standby configured |
|---|---|
| `local` | Local WAL sync is enough. |
| `remote_write` | Standby reports `write_lsn >= 160`. |
| `on` | Standby reports `flush_lsn >= 160`. |
| `remote_apply` | Standby reports `replay_lsn >= 160`. A fresh snapshot there can see the commit. |

Waiting for a standby adds a network round trip and can add time for its sync or replay. The primary can keep a commit waiting if the required standby stops reporting progress. With multiple standbys, the configuration determines which replies are required. [PostgreSQL synchronous standby selection](https://www.postgresql.org/docs/18/runtime-config-replication.html#GUC-SYNCHRONOUS-STANDBY-NAMES)

## 8. Check yourself

<details><summary>The WAL is durable through 120. Can the engine write page 1842? Can it send synchronous commit success?</summary>It can write the page if the engine allows write-back while 150 is open. It can send synchronous commit success once the WAL is durable through the commit record at 160.</details>

<details><summary>The completed checkpoint record ends at 140 and says redo starts at 100. Does recovery apply the update ending at 120?</summary>It reads the update because replay starts at 100. It applies the update if the intact page is older than 120. If the page is already at 120 or later, recovery can skip that change.</details>

<details><summary>The client loses its connection just after the commit at 160 becomes durable. What can it infer from that disconnect?</summary>The commit survives recovery in this run. The client sees a disconnect and still has to check whether the transaction committed. An operation identifier can let a retry return the existing outcome without repeating the change.</details>

<details><summary>The primary has synced through 160. The standby reports flush 160 and replay 120. Which synchronous commit can finish?</summary>A commit waiting for standby flush can finish. A commit waiting for standby replay still waits for 160. A fresh query on the standby can still read a@x.</details>

## 9. Related notes

- [Database Storage Engines](03-database-storage-engines.md#5-from-a-page-change-to-a-durable-commit) follows PostgreSQL's heap, index, and WAL writes in statement order.
- [LSM Trees](04-lsm-trees.md#8-recovering-the-live-files-and-recent-writes) shows how RocksDB identifies the sorted files and WAL to recover.
- [Replication](../05-scaling-data/01-replication.md) covers standby setup, catching up, and failover in more detail.
