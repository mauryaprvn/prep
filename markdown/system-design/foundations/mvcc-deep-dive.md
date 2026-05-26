# MVCC From First Principles: A Staff-Level Deep Dive

> Two sessions hit row `id=42` at the same wall-clock millisecond. One reads `email`. One overwrites `email`. What does the reader see? Does it wait for the writer? If it sees an old value, where is the old value stored? Who eventually deletes it? Why is the answer different in PostgreSQL, InnoDB, Oracle, SQL Server, and RocksDB even though the SQL looks identical?
>
> This note follows one row through one update and watches each engine answer those questions differently. By the end you should be able to recite the visibility predicate from memory, name where each engine puts the old version, explain why a long-running `SELECT` slows down `INSERT`s on the same table, and keep "heap" and "MVCC" cleanly separated as the two independent questions they actually are.

---

## 1. The Moment That Made Someone Invent MVCC

Picture a production database five seconds before pager duty kicks in. Two sessions arrive together:

```sql
-- Session W (writer): the user just changed their email
BEGIN;
UPDATE users SET email = 'b@x.com' WHERE id = 42;
COMMIT;

-- Session A (reader): a dashboard query, fired one millisecond later
BEGIN;
SELECT email FROM users WHERE id = 42;
```

What should the reader return? The 1990s textbook answer is Two-Phase Locking. The writer grabs an exclusive lock on the row; the reader needs a shared lock; shared and exclusive are incompatible; the reader waits. That is correct, and on a quiet system, fast enough. The problem shows up when row `id=42` is hot. If `id=42` is the singleton `accounts` row for a big tenant, every reader behind every writer stacks up:

![Why MVCC exists at all: lock-based vs MVCC behavior on a contended row](./assets/mvcc-deep-dive/07-without-mvcc.svg)

Throughput collapses to the rate of the slowest writer on the hottest row. Tail latency spikes whenever a `SELECT` happens to land while a write is in flight. Worse, a long-running write makes every concurrent reader feel slow even though their work is genuinely cheap.

So the question turns sharply: can we let the reader through *without waiting*, while the writer is still in the middle of its update? Holding both "the old answer" and "the new answer" at the same time would do it. That is the whole idea of **Multi-Version Concurrency Control**.

The rest of this note is about how each major engine makes that idea work, what it costs, and where it leaks.

---

## 2. The One-Sentence Trick, And Why The Reader Cares About Time

The trick in one sentence: **never destroy the old value when a write happens; let the old value linger until no one needs it any more**. The writer creates a new version. The reader sees whichever version belonged to its world. They stop fighting because they are no longer touching the same bytes.

That is enough to fix the contention picture above. But it raises a sharper question: when there are two versions sitting in the engine at the same time, which one is "yours"? The answer has to be principled, not arbitrary, otherwise the database stops being a database and becomes a coin flip.

The principle every MVCC engine commits to is this. When a transaction begins, it captures the state of the world at that instant. That captured state is called its **snapshot**. From then on, every read inside that transaction returns the data as it looked at the snapshot moment, no matter how many other transactions commit while it runs. Inside the transaction, time is frozen.

The picture is easier than the words. Three transactions sharing wall-clock time, holding different snapshots, all reading the same row:

![Snapshot isolation: A and B share wall-clock time but see different rows](./assets/mvcc-deep-dive/02-snapshot-timeline.svg)

Walk it left to right. Writer W begins at t=100 and commits at t=120. Reader A took its snapshot at t=110, *before* W committed, so every read A does for the rest of its life returns the pre-commit value. Reader B took its snapshot at t=125, *after* W committed, so B sees the new value. A and B can be running at exactly the same wall-clock instant. They simply see different rows, and the engine is fine with that. The reader's snapshot, not the wall clock, decides.

> Aside on isolation levels. Snapshot isolation, by itself, is not serializable. Two transactions with disjoint reads and writes can still produce anomalies (the famous write-skew). PostgreSQL's `SERIALIZABLE` is snapshot isolation plus SSI, which detects dangerous read-write cycles and aborts one transaction. Most production systems run at `READ COMMITTED` or `REPEATABLE READ`. Both are pure MVCC variants. The mechanism we are unpacking here is what makes those isolation levels cheap.

We now have the user-facing contract. The engine's job is to honor it. To honor it, the engine has to do two things on every read: find every version that *might* be the right one for the current snapshot, and decide which one actually is. The decision rule is next.

---

## 3. The Visibility Rule, Stated Once

Every MVCC engine, no matter how different the storage looks, evaluates the same predicate. A tuple version is the right one for snapshot `S` when:

```
Tuple version V is visible to snapshot S iff
    V.created_by  committed before S    AND
    (V.deleted_by  is 0
        OR V.deleted_by  was committed AFTER S
        OR V.deleted_by  aborted)
```

In plain English: "this version was already there when I started, and nobody has yet deleted it from my point of view." The first line keeps you from seeing the future. The second line keeps the version alive in your snapshot until something *you* would also have observed kills it.

Engines use different names for `created_by` and `deleted_by`. PostgreSQL calls them `xmin` and `xmax` and stores them right inside the tuple header. InnoDB calls them `DB_TRX_ID` (on the current row) and an older `DB_TRX_ID` reachable through `DB_ROLL_PTR` in the undo log. RocksDB encodes them as the sequence number on the key entry and the sequence number on a tombstone for the same key. The vocabulary changes; the predicate does not.

Drawn as a decision tree, with the per-tuple check that fires on every visit during a scan:

![The visibility rule as a decision tree](./assets/mvcc-deep-dive/05-visibility-rule.svg)

So far we have stated a rule. The interesting work the engine has to do is actually *answer* the two embedded sub-questions cheaply: "did transaction X commit, and if so, when?" and "which versions are safe to throw away?" PostgreSQL keeps a `pg_xact` bitmap (formerly `clog`) of commit/abort per transaction id; InnoDB maintains a read view that lists active transactions; CockroachDB stores commit timestamps in a transaction record keyed by id. Cleanup is the second half of the same problem and gets its own section later.

The predicate is universal. What actually differs between engines is **where they put the old version**, which is where design choices start to bite.

---

## 4. Three Places To Keep The Old Value

There are three answers in production. Each one is a different trade between writer cost, reader cost, and how much the engine has to clean up later. We will use the same worked example for all three: row `id=42` is updated twice, going `a@x.com` → `b@x.com` → `c@x.com`. The engine must remember enough that an old reader can still see `a@x.com` if its snapshot demands it.

### 4.1 Put the old version next to the new one (PostgreSQL)

PostgreSQL never overwrites a tuple. Every `UPDATE` inserts a brand-new tuple in the heap and marks the old one as deleted by the current transaction. The old tuple stays put, hidden by its own `xmax`, until `VACUUM` decides nobody needs it.

A concrete walkthrough of `UPDATE users SET email='b@x.com' WHERE id=42`:

1. Append a new tuple in the heap with `xmin = my_txid` and the new email.
2. Edit the old tuple's `xmax` to `my_txid`, in place. (This is allowed because writers of the same row are mutually excluded by the row lock, and `xmax` lives in the tuple header, separate from the data.)
3. Set the old tuple's `t_ctid` to point at the new tuple, forming an update chain readers can follow.
4. Update indexes whose columns changed; skip the index update if the new tuple fits on the same heap page and no indexed column changed (HOT update).

After two updates, the heap holds all three versions:

![PG-MVCC writes a new tuple per UPDATE; Undo-MVCC overwrites and keeps an undo image](./assets/mvcc-deep-dive/03-undo-vs-newversion.svg)

A reader at snapshot `S` finds an index entry that points at the heap, then walks the update chain (`t_ctid` → next version) and picks the first version whose `xmin/xmax` satisfy the predicate. Three versions on disk, exactly one returned. The dead versions stay until autovacuum reclaims them and updates the visibility map.

The good thing about this design is that the writer's hot path is conceptually simple: append a tuple, flip two header fields, done. The bad thing is that dead versions accumulate inside the live data, and the only thing that fixes that is `VACUUM`. We will come back to that in §6, because it is also the reason index-only scans care about vacuum lag.

### 4.2 Overwrite in place, ship the old image to a side log (InnoDB, Oracle, SQL Server)

InnoDB, Oracle, and SQL Server (when RCSI or SI is on) go the other way. The current row sits in its page, fully overwritten in place. Before the overwrite happens, the engine copies the old image to a separate area: the **undo log** in InnoDB and Oracle, the **tempdb version store** in SQL Server. The current row carries a back-pointer (`DB_ROLL_PTR` in InnoDB) into that side log.

Same id=42 example, redrawn on the right of the figure above. The data page holds only the current row (`email = 'c@x.com'`). The undo segment holds U2 (`email = 'b@x.com'`) and U1 (`email = 'a@x.com'`), each linked back to the previous image. A reader with a snapshot at t=130 starts at the current row, sees that its `DB_TRX_ID` is newer than the snapshot, follows the roll pointer backward, finds U2, checks again, and returns `'b@x.com'`.

This design pays writers a bit more (every update writes a row plus an undo record) but keeps the live data files tight and indexes stable: secondary indexes still point at the same PK leaf they always did. There is no `t_ctid` chain littering the heap.

### 4.3 Never overwrite, but tag every write with a sequence number (RocksDB, Cassandra, CockroachDB)

LSM engines get MVCC almost for free. They never overwrite *anything*. Every write becomes a new entry in the memtable, then in an SSTable, stamped with a monotonically increasing **sequence number** the engine already needed for ordering. That sequence number doubles as the version tag.

The same id=42 history looks like a stream of keyed entries:

```
seq 1003  PUT  key=42  value="a@x.com"
seq 1042  PUT  key=42  value="b@x.com"
seq 1078  PUT  key=42  value="c@x.com"
```

A reader takes a snapshot at some sequence number `S`. To read key 42, it scans the memtable plus every SSTable that might contain key 42, finds all entries for the key, and returns the one with the largest sequence number that is still `≤ S`. A tombstone with the largest qualifying seq number means "deleted from your point of view."

CockroachDB and TiDB push the same idea into distributed systems. Keys in their underlying KV store are `(user_key, hlc_timestamp)`, sorted so the most recent version comes first. A transaction binds a single HLC timestamp at the start, and every point lookup walks forward until the timestamp matches.

### 4.4 Three storage shapes, one rule

Three completely different layouts. The visibility predicate is the same in all three. The difference shows up in which background process pays the cleanup bill: `VACUUM` for PostgreSQL, the purge thread for InnoDB, undo retention for Oracle, the version cleanup task for SQL Server, compaction for RocksDB and friends. We come back to that bill in §6.

Before that, an aside that catches a lot of people in interviews: heap layout and MVCC are not the same axis.

---

## 5. Heap And MVCC Are Different Questions

A common confusion: "PostgreSQL is a heap engine" and "PostgreSQL is an MVCC engine" are two separate facts on two separate axes. Mixing them up turns interview answers into mush. By now you have seen enough variants to see the distinction without forcing it.

**Heap** is a statement about *physical table layout*. A heap table is an unsorted array of pages of tuples; new tuples land wherever there is free space; indexes live in their own B+ trees and point at heap tuples by `(page, slot)`. PostgreSQL tables are heap-organized. SQL Server tables are heap by default unless you create a clustered index.

**Clustered** is the alternative physical layout: the table itself *is* the primary-key B+ tree. The leaves contain the full rows. There is no separate heap. InnoDB tables are clustered by primary key, always.

**MVCC** is a statement about *transaction visibility*: keep multiple versions, tag each one with the transaction that produced it, and let each reader pick the version that matches its snapshot.

These two choices are orthogonal. You make one decision about layout. You make a separate decision about concurrency. Every observed combination shows up in real systems:

![Heap and MVCC live on different axes; pick one of each](./assets/mvcc-deep-dive/01-orthogonal-axes.svg)

A small table makes it concrete:

| Engine | Physical layout | Concurrency model |
|---|---|---|
| PostgreSQL | heap | PG-MVCC (new version in heap, xmin/xmax in tuple header) |
| InnoDB (MySQL) | clustered (PK B+ tree) | Undo-MVCC (in-place + undo log) |
| Oracle | heap (data blocks) | Undo-MVCC (UNDO tablespace) |
| SQL Server (RCSI on) | clustered or heap | Undo-MVCC (tempdb version store) |
| RocksDB / Cassandra | LSM (no heap concept) | seq-MVCC (per-key sequence numbers) |
| CockroachDB / Spanner | LSM under the hood | HLC-MVCC (timestamp-keyed versions) |

The next bridge falls out of this. If indexes live separately from row versions (heap engines) or even alongside them (clustered, LSM), how does the engine decide which version an index entry actually refers to? That is where MVCC and indexes meet, and where covering indexes get their famous PostgreSQL caveat.

---

## 6. Indexes Route, Tuple Headers Judge

The single most useful sentence to memorize:

> Indexes find candidate tuple versions. Tuple headers decide whether a transaction can see that version.

An index entry is a router, nothing more. It says "if you are looking for `id=42`, the row lives somewhere near heap location `(page, slot)`." It does not know which transaction's snapshot is asking, and it cannot tell you whether the version sitting at that location is visible to you. That decision happens *after* the index hands the executor a candidate, when the executor reads the tuple header and runs the visibility predicate.

The same id=42 worked example, now seen from the index side. Reader B at snapshot t=130, three versions on disk:

![Indexes find candidates, tuple headers decide visibility](./assets/mvcc-deep-dive/04-index-finds-headers-decide.svg)

The index has three leaf entries for `id=42`, one per heap version. The reader visits each candidate, reads `xmin`/`xmax`, and only V2 passes the predicate. V1 fails because `xmax=120 ≤ 130` (deleted before the snapshot). V3 fails because `xmin=140 > 130` (created after the snapshot). The index did not know any of that. The header did.

This is exactly where covering indexes get interesting in PostgreSQL. A covering index can carry the *returned column values* in its leaves via `INCLUDE`. That is enough to answer a query without touching the heap, *if* the engine can prove visibility some other way. The leaf entries do not, by themselves, carry per-version visibility state for every transaction.

PostgreSQL closes the gap with the **visibility map**: one bit per heap page meaning "every tuple on this page is visible to every transaction in the system." If the bit is set, the heap fetch can be skipped and the index entry trusted directly: a true index-only scan. If the bit is not set, the engine falls back to a heap visibility check for that row. The visibility map is maintained by `VACUUM`. That is the famous link: in PostgreSQL, the *effectiveness* of an index-only scan is gated by vacuum freshness. On a write-heavy or rarely-vacuumed table, `EXPLAIN ANALYZE` shows `Heap Fetches:` climbing and the optimization quietly erodes.

Other engines arrange this differently. InnoDB embeds version info into the clustered PK leaf, so a secondary-index lookup ultimately finishes through the PK and gets visibility there from `DB_ROLL_PTR`. The engineering varies. The principle does not: **the index is a router, the header is a judge**.

That bookkeeping is not free, which is the bill we have been deferring.

---

## 7. The Bill Comes Due

MVCC is a deal: storage and a background cleanup process now, in exchange for non-blocking reads and writers forever. Every engine pays the bill in a different currency. The skill is recognizing the symptom and naming the currency that produced it.

| Symptom you will see in production | Engine | Underlying cost |
|---|---|---|
| Tables grow 2–5× their live size; `seq_scan` is slow | PostgreSQL | Heap bloat from dead tuples; autovacuum cannot keep up, or a long transaction holds the horizon back. |
| `ibdata1` or undo tablespace grows without bound | InnoDB | Long-running reader prevents undo purge. |
| `ORA-01555 snapshot too old` | Oracle | Undo got reclaimed before a long reader was done with it. The mirror of the InnoDB failure above. |
| `tempdb` runs out of space | SQL Server | Version store growth under RCSI. |
| Compaction backlog grows, level 0 swells | RocksDB | Tombstones and superseded versions accumulate because a snapshot is held open. |
| Reads slow, range scans stall | Cassandra | Tombstone scans (`TombstoneOverwhelmingException` at scale). |

Two operational rules of thumb fall straight out of the table:

1. **Long-running transactions are the universal MVCC killer.** Every engine has a horizon below which cleanup cannot proceed, because some live reader might still need a version older than that horizon. A six-hour reporting query holds the horizon for six hours. Dead versions pile up in PostgreSQL; undo blocks pile up in InnoDB and Oracle; SSTables full of superseded keys pile up in RocksDB. The symptom is engine-specific. The cause is the same.
2. **Write amplification on `UPDATE` is a hidden tax.** In PostgreSQL, even a one-byte update rewrites the whole tuple. In InnoDB, every update writes the new row plus an undo record, plus any index-versioning work. In RocksDB, every update is a new entry plus eventual tombstone work in compaction. None of this is visible from the SQL. You will only see it in IOPS graphs and in the "bytes written" column on the storage device.

The fix to (1) is operational and the same everywhere: keep transactions short; if a query genuinely needs hours, run it on a replica with a more permissive retention policy so it does not poison cleanup on the primary. The fix to (2) is design: batch writes when you can, choose schemas that update fewer columns, and understand that "small SQL update" does not always mean "small disk write."

That covers the engineering. The remaining beat is a compact map of the field, suitable for whiteboarding from memory.

---

## 8. The Cheat Sheet

A one-page picture you can redraw in five minutes:

![How each engine realizes MVCC: layout, version storage, cleanup, reader path](./assets/mvcc-deep-dive/06-engine-matrix.svg)

### A decision framework

- **PG-MVCC (PostgreSQL)** when you want a heap layout, rich SQL, and you are willing to operate `VACUUM` correctly. Keep transactions short. Watch `pg_stat_progress_vacuum` and `pg_stat_all_tables.n_dead_tup`.
- **Undo-MVCC (InnoDB, Oracle)** when you want compact data files and clustered indexes match the workload (PK-heavy point lookups, range scans on PK). Watch undo size and purge lag.
- **seq-MVCC (LSM, RocksDB-family)** when writes dominate and you need horizontal scale. Accept compaction tuning as part of operating the system.
- **HLC-MVCC (CockroachDB, Spanner)** when you need distributed transactions with snapshot isolation across regions. Accept that "visibility" is now a function of clock uncertainty too.

### Interview drills

| Prompt | What they are testing | Crisp answer |
|---|---|---|
| "Why doesn't a reader block a writer in PostgreSQL?" | MVCC at the row level. | The reader sees an old tuple version (selected by `xmin/xmax`); the writer is inserting a *new* tuple version. They never touch the same bytes. The only lock is on the write side, on the row identity. |
| "What is a snapshot?" | Separating snapshot from transaction. | The set of committed transactions visible to a reader. In PostgreSQL, a snapshot is `(xmin, xmax, xip[])`: everything `≤ xmin` is visible, everything `≥ xmax` is not, plus an explicit list of in-flight ids that are also invisible. |
| "What is the visibility map and what does it have to do with index-only scans?" | Connecting MVCC to indexing. | A per-heap-page bit saying "all tuples on this page are visible to every transaction." It lets index-only scans skip the heap. It is maintained by `VACUUM`. If vacuum is behind, index-only scans degrade into heap fetches. |
| "InnoDB vs PostgreSQL MVCC, name two trade-offs." | Engine-level depth. | (1) PG bloats the heap with dead versions; InnoDB grows undo segments. (2) PG can do HOT to avoid index updates when no indexed column changed; InnoDB updates in place, so PK leaves do not move and secondary indexes keep their pointers. |
| "Heap or MVCC, which one is PostgreSQL?" | Whether you keep the axes separate. | Both. Heap is the physical layout (unsorted pages with `(page, slot)` TIDs). MVCC is the concurrency model (xmin/xmax per tuple). Independent choices; PG made both. |
| "Does Cassandra do MVCC?" | Beyond row stores. | Yes. Every write is timestamped; reads merge SSTables and return the freshest write per key as of the snapshot. Tombstones are the delete primitive. The visibility predicate is "largest seq ≤ snapshot." |
| "ORA-01555: what happened?" | Oracle-flavored MVCC. | A reader held a snapshot long enough that the undo it needed had already been overwritten. Undo retention was too low for the longest reader on the system. |
| "Why does a long-running `SELECT` slow down `INSERT`s on the same table?" | Vacuum/purge intuition. | The `SELECT` pins the visibility horizon. While it lives, dead versions (PG) or undo records (InnoDB) cannot be reclaimed. `INSERT`s are not slow because of the `SELECT` directly; they are slow because the storage layer is no longer being cleaned up. |

### Glossary

| Term | Meaning |
|---|---|
| **MVCC** | Multi-Version Concurrency Control: keep multiple versions of each row so readers and writers do not block each other. |
| **Snapshot** | The set of committed transactions visible to a reader. Often a single timestamp or transaction id, plus an in-flight list. |
| **xmin / xmax** | PostgreSQL: the transaction ids that created and deleted a tuple version, stored in the tuple header. |
| **t_ctid** | PostgreSQL: pointer to the next version in an update chain. |
| **DB_TRX_ID / DB_ROLL_PTR** | InnoDB: the writing transaction id and the pointer into the undo log. |
| **Undo log** | A separate area (InnoDB, Oracle) where old row images live until no reader needs them. |
| **Version store** | SQL Server's tempdb area for row versions under RCSI/SI. |
| **Visibility map** | PostgreSQL per-heap-page bit indicating "all tuples here are visible to all transactions." |
| **VACUUM** | PostgreSQL's reclamation process for dead tuples; also updates the visibility map. |
| **Purge** | InnoDB's reclamation process for undo records no longer needed. |
| **Tombstone** | A marker meaning "this key is deleted." Used by LSMs and Cassandra. |
| **HLC** | Hybrid Logical Clock: physical time plus a logical counter, used by CockroachDB and Spanner to order distributed transactions. |
| **Snapshot too old** | The class of failure where the engine has already discarded the version a reader needs. ORA-01555 is the famous case. |

### Further reading

- PostgreSQL source: `src/backend/access/heap/heapam_visibility.c`, `src/backend/utils/time/snapmgr.c`.
- InnoDB source: `storage/innobase/trx/trx0rec.cc` (undo records), `storage/innobase/read/read0read.cc` (read views).
- *Architecture of a Database System*, Hellerstein, Stonebraker, Hamilton: storage and concurrency chapters.
- RocksDB wiki: "Snapshots", "Sequence numbers", "Compaction".
- Robert Haas and Peter Geoghegan have written the canonical "vacuum is everything" essays for PostgreSQL.

Cross-links: `database-storage-engines.md` §14 covers the PG-vs-InnoDB write-path mechanics in disk terms. `index-design.md` §7 covers the covering-index interaction with the visibility map in query terms.
