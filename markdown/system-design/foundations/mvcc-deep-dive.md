# MVCC From First Principles: A Staff-Level Deep Dive

> Two transactions touch the same row at the same wall-clock millisecond. One reads it. One writes it. What does the reader see? Does it wait for the writer? If it sees an old value, where is that old value stored? Who eventually deletes it? Why is the answer different in PostgreSQL, InnoDB, Oracle, SQL Server, and RocksDB even though the SQL looks identical?
>
> This note builds MVCC (Multi-Version Concurrency Control) from the ground up. Read sections 1–3 for the core intuition, sections 4–6 for the rule and how each engine encodes it, sections 7–9 for the interactions with indexes, storage, and cost, and section 10 as your interview drill kit.

---

## Table of Contents

1. The Question: what does "read while writing" mean?
2. The two axes you must keep separate: heap vs MVCC
3. First principle: a transaction sees a *consistent past*
4. The visibility rule, made concrete
5. PG-MVCC: write a new version into the heap
6. Undo-MVCC: overwrite in place, keep the old image elsewhere
7. LSM-MVCC: every write carries a sequence number
8. Indexes find candidates, tuple headers decide visibility
9. The cost of MVCC: bloat, undo growth, write amp, GC
10. Engine matrix and interview drills

---

## 1. The Question: What Does "Read While Writing" Mean?

Start with a concrete moment. Two clients hit the same row at the same time:

```sql
-- Session W (writer)
BEGIN;
UPDATE users SET email = 'b@x.com' WHERE id = 42;
COMMIT;

-- Session A (reader), running concurrently
BEGIN;
SELECT email FROM users WHERE id = 42;   -- what value does this return?
```

The naive answer is "depends on who got there first." That answer is wrong, or at least incomplete, on every modern OLTP database. The right answer is: the reader sees a *consistent past*, and the writer never blocks it. The mechanism that makes that possible is **Multi-Version Concurrency Control**.

Before MVCC, the textbook answer was Two-Phase Locking (2PL): the writer grabs an exclusive lock on the row, the reader grabs a shared lock, shared and exclusive are incompatible, so one of them waits. Throughput on a hot row collapses to the speed of the slowest writer. Tail latency spikes whenever a write touches a popular row.

![Why MVCC exists at all: lock-based vs MVCC behavior on a contended row](./assets/mvcc-deep-dive/07-without-mvcc.svg)

MVCC's trick is to never throw away the old value when a write happens. The writer creates a *new version*; the old version lingers long enough for any concurrent reader to still see it. Readers do not block writers. Writers do not block readers. The cost is storage and a background cleanup job.

That trick is what every section below unpacks.

---

## 2. The Two Axes You Must Keep Separate: Heap vs MVCC

Engineers conflate "heap" and "MVCC" all the time. They are independent. Mixing them up turns interview answers into mush.

- **Heap** is a statement about *physical table layout*. A heap table is an unsorted array of pages of tuples. Tuples go wherever there is free space. Indexes are separate B+ trees that point at heap tuples by `(page, slot)`. PostgreSQL tables are heap-organized. SQL Server tables are heap by default unless you create a clustered index.

- **Clustered** is the alternative physical layout: the table *is* the primary-key B+ tree. There is no separate heap. Leaves contain full rows. InnoDB tables are clustered by primary key. So are SQL Server tables with a clustered index.

- **MVCC** is a statement about *transaction visibility*. It says: keep multiple versions of a row around, tag each version with the transaction that produced it, and let each reader pick the version that matches its snapshot.

These two choices are orthogonal. You pick one physical layout. You pick one concurrency model. Every combination shows up in real systems:

![Heap and MVCC live on different axes; pick one of each](./assets/mvcc-deep-dive/01-orthogonal-axes.svg)

A few examples that drive the point home:

| Engine | Physical layout | Concurrency model |
|---|---|---|
| PostgreSQL | heap | PG-MVCC (new version in heap, xmin/xmax in tuple header) |
| InnoDB (MySQL) | clustered (PK B+ tree) | Undo-MVCC (in-place + undo log) |
| Oracle | heap (data blocks) | Undo-MVCC (UNDO tablespace) |
| SQL Server (RCSI on) | clustered or heap | Undo-MVCC (tempdb version store) |
| RocksDB / Cassandra | LSM (no heap concept) | seq-MVCC (per-key sequence numbers) |
| CockroachDB / Spanner | LSM under the hood | HLC-MVCC (timestamp-keyed versions) |

The lesson: when someone says "PostgreSQL is a heap engine and an MVCC engine," they are stating two facts on two axes, not one fact twice. Treat them that way.

---

## 3. First Principle: A Transaction Sees A *Consistent Past*

The whole MVCC machine exists to give every transaction the illusion that it ran alone, on a database that was frozen at one moment. That moment is the transaction's **snapshot**. Once a transaction has a snapshot, every subsequent read inside that transaction returns what the database looked like at that instant, no matter how many writers commit while the transaction runs.

A diagram makes this immediate:

![Snapshot isolation: A and B share wall-clock time but see different rows](./assets/mvcc-deep-dive/02-snapshot-timeline.svg)

Walk it left to right:

1. At t=100, the writer W begins. It updates email and commits at t=120.
2. Reader A took its snapshot at t=110, *before* W committed. Every read A does for the rest of its life returns the pre-commit value.
3. Reader B took its snapshot at t=125, *after* W committed. B sees the new value.

Both readers can be running at the same physical instant (say, both calling `SELECT` at t=130). They see different rows. That is not a bug. It is exactly the contract of snapshot isolation, and MVCC is the implementation that makes it cheap.

> Aside: snapshot isolation is not serializable. Two transactions with disjoint reads and writes can still cause anomalies (the famous write-skew). PostgreSQL's `SERIALIZABLE` is snapshot isolation plus SSI (Serializable Snapshot Isolation), which detects dangerous read-write cycles and aborts one transaction. Most production systems run at `READ COMMITTED` or `REPEATABLE READ`, both of which are pure MVCC variants.

---

## 4. The Visibility Rule, Made Concrete

Every MVCC engine implements the same predicate, with slightly different vocabulary:

```
Tuple version V is visible to snapshot S iff
    V.created_by  committed before S    AND
    (V.deleted_by  is 0
         OR V.deleted_by  was committed AFTER S
         OR V.deleted_by  aborted)
```

In PostgreSQL terms, `created_by` is `xmin` and `deleted_by` is `xmax`, both stored in the tuple header. In InnoDB terms, `created_by` is `DB_TRX_ID` on the current row and an older `DB_TRX_ID` reachable through `DB_ROLL_PTR` in the undo log. In RocksDB terms, `created_by` is the sequence number on the key entry, and `deleted_by` is the sequence number on a tombstone for the same key.

As a decision tree per tuple version:

![The visibility rule as a decision tree](./assets/mvcc-deep-dive/05-visibility-rule.svg)

The interesting work is not the predicate itself. It is two questions the engine has to answer fast:

1. **Did transaction X commit, and if so, when?** Implementations: PostgreSQL keeps a `pg_xact` (formerly `clog`) bitmap of commit/abort status per transaction id; InnoDB tracks active read views; CockroachDB stores commit timestamps in a transaction record.
2. **Which versions can I throw away?** The horizon below which no live reader can see anything older. PostgreSQL computes `RecentGlobalXmin`. InnoDB computes the "purge view." LSMs compute the smallest live snapshot sequence number.

The visibility predicate is universal. The engineering effort is in answering those two questions cheaply.

---

## 5. PG-MVCC: Write A New Version Into The Heap

PostgreSQL's choice: never overwrite a tuple. Every `UPDATE` inserts a new tuple version into the heap and marks the old one as deleted by the current transaction. Each tuple carries the visibility metadata in its header.

The tuple header fields that matter:

| Field | Meaning |
|---|---|
| `xmin` | Transaction id that created this version. |
| `xmax` | Transaction id that deleted (or updated-deleted) this version. 0 means still live. |
| `t_ctid` | Tuple ID of the next version (forms the update chain). |
| `infomask` | Cached commit/abort bits to avoid hitting `pg_xact` for hot tuples. |

`UPDATE users SET email='b@x.com' WHERE id=42` actually does:

1. Insert a new tuple in the heap with `xmin = my_txid`.
2. Update the old tuple's `xmax = my_txid` in place. This is allowed because writers of the same row are mutually excluded by row-level locking, and `xmax` lives in the header, not the data.
3. Set the old tuple's `t_ctid` to point at the new tuple, forming an update chain.
4. For each index on a column that *did not* change, optionally skip the index update if the new tuple fits on the same heap page (HOT update). For each index on a column that *did* change, insert a new index entry.

The reader's job: chase the update chain, check `xmin`/`xmax` against its snapshot, return the first version that passes the visibility predicate.

After two updates to row id=42, the heap looks like this:

![PG-MVCC writes a new tuple per UPDATE; Undo-MVCC overwrites and keeps an undo image](./assets/mvcc-deep-dive/03-undo-vs-newversion.svg)

The good: writers are conceptually simple. They never destroy data, so a concurrent reader can always find an old version somewhere in the heap. The bad: dead tuples pile up. A table that gets one update per row will eventually be twice as large on disk as it needs to be. That space is reclaimed by `VACUUM`, run by the autovacuum process.

> Why the "vacuum is everything" reputation. A single long-running transaction holds the visibility horizon back. While it lives, no tuple newer than its snapshot can be reclaimed, even if it is obviously dead. Dead tuples accumulate, pages bloat, index entries point at dead tuples, sequential scans pay to skip over them. The fix is operational: kill long transactions, raise `autovacuum_naptime`, partition aggressively. The root cause is design: storing dead versions inline.

---

## 6. Undo-MVCC: Overwrite In Place, Keep The Old Image Elsewhere

InnoDB, Oracle, and SQL Server (when RCSI/SI is enabled) go the other way. The table page always contains the *current* row. When a write happens, the engine first copies the old image to a separate place (the **undo log** in InnoDB and Oracle, the **tempdb version store** in SQL Server), then overwrites in place. The current row carries a back-pointer into the undo chain.

Same logical row after two updates, but the storage is now split:

![PG-MVCC writes a new tuple per UPDATE; Undo-MVCC overwrites and keeps an undo image](./assets/mvcc-deep-dive/03-undo-vs-newversion.svg)

The current row has:

- `DB_TRX_ID` (InnoDB): the transaction that wrote this row.
- `DB_ROLL_PTR` (InnoDB): pointer into the undo log, leading to the previous image.

A reader with an older snapshot walks the undo chain backward, reconstructing the row as it looked at its snapshot moment. Once no live transaction needs an undo record, the purge thread (InnoDB) or undo retention (Oracle) drops it.

Trade-offs against PG-MVCC:

| Aspect | PG-MVCC | Undo-MVCC |
|---|---|---|
| Updates | New tuple in heap; old becomes dead. | In-place; old image to undo. |
| Index churn on update | If any indexed column changes, every index gets a new entry. HOT updates avoid this only when nothing indexed changed. | Secondary indexes also need versioning, handled via "purge" plus a delete-mark flag. Generally less churn for unchanged indexed columns. |
| Long-running readers | Cause heap bloat (dead tuples stay). | Cause undo growth (cannot purge yet). |
| Reader cost | Forward chase via `t_ctid`. | Backward chase via roll pointer. |
| Cleanup | `VACUUM`. | Purge thread / undo retention. |
| Famous failure mode | "VACUUM is behind" → bloat, slow index-only scans. | "ORA-01555 snapshot too old" → reader's required undo got purged. |

Neither design is strictly better. PG keeps the writer's hot path simple at the cost of vacuum overhead. InnoDB and Oracle keep the data files compact at the cost of binding writers to the undo subsystem.

---

## 7. LSM-MVCC: Every Write Carries A Sequence Number

LSM engines (RocksDB, Cassandra, ScyllaDB) get MVCC almost for free. They never overwrite. Every write is appended to a memtable, then flushed to an SSTable. The engine already stamps each write with a monotonically increasing **sequence number** to order operations. That sequence number doubles as the version tag.

A key's history looks like:

```
seq 1003  PUT  key=42  value="Alice"
seq 1042  PUT  key=42  value="Alicia"
seq 1078  DEL  key=42
seq 1101  PUT  key=42  value="Alex"
```

A reader takes a snapshot at some sequence number `S`. To read key 42 at snapshot `S`, the engine scans all SSTables and the memtable, finds entries for key 42, and returns the one with the largest sequence number `≤ S`. A tombstone with the largest qualifying seq means "deleted."

CockroachDB and TiDB push this further: keys in the underlying KV store are `(user_key, hlc_timestamp)`, sorted so that the most recent versions come first. A reader binds a single HLC timestamp at the start of the transaction, then every point lookup walks forward until the timestamp matches.

The cleanup mechanism is compaction. When compaction merges SSTables, it drops superseded versions and tombstones that no live snapshot can see. The cost surface is identical in shape to PG's vacuum problem: a long reader holds back the GC horizon, compaction cannot reclaim, the on-disk footprint grows. The mechanics are completely different but the dynamic is the same.

---

## 8. Indexes Find Candidates, Tuple Headers Decide Visibility

This is the single most useful sentence to remember about MVCC and indexes:

> Indexes find candidate tuple versions. Tuple headers decide whether a transaction can see that version.

Why this matters: an index entry is just a pointer. It says "if you are looking for `id=42`, look at heap location `(page, slot)`." It does not say "this version is visible to your snapshot." The visibility check happens *after* the index hands you the candidate, by reading the tuple header at the target.

Consider a reader at snapshot t=130, executing `SELECT email WHERE id=42`, against a row that has been updated twice:

![Indexes find candidates, tuple headers decide visibility](./assets/mvcc-deep-dive/04-index-finds-headers-decide.svg)

The index has three leaf entries for id=42 (one per heap version, in PG-MVCC). The reader visits each candidate in turn, reads its `xmin`/`xmax`, and only V2 satisfies the visibility predicate. V1 is too old (`xmax=120 ≤ 130`); V3 was not yet committed at the snapshot (`xmin=140 > 130`).

A covering index can carry the *returned column values* in its leaves (PostgreSQL's `INCLUDE`, MySQL's secondary-with-payload). That is enough to answer queries without touching the heap, *if* the engine can prove visibility some other way. It is not enough on its own to make the read truly index-only, because the leaf does not carry the full per-version visibility state of every concurrent transaction.

PostgreSQL closes this gap with the **visibility map**: one bit per heap page meaning "every tuple on this page is visible to every transaction in the system." If the bit is set, the heap fetch can be skipped and the index entry trusted directly. If the bit is not set (because of a recent write), the engine falls back to a heap visibility check for that row. The visibility map is maintained by `VACUUM`. Hence the famous link: in PostgreSQL, an index-only scan's effectiveness is gated by how recently vacuum ran. On a write-heavy or rarely-vacuumed table, `EXPLAIN ANALYZE` shows `Heap Fetches:` climbing and the optimization erodes.

Other engines arrange this differently. InnoDB embeds enough version info in the clustered PK leaf that secondary-index lookups always finish through the PK (and visibility there is the back-pointer through undo). The engineering varies. The principle does not: the index is a router, the header is a judge.

---

## 9. The Cost Of MVCC: Bloat, Undo Growth, Write Amp, GC

MVCC is not free. Every engine pays in a different currency. The skill is recognizing the symptom and naming the currency.

| Symptom | Engine | Underlying cost |
|---|---|---|
| Tables grow 2–5× their live size; `seq_scan` is slow | PostgreSQL | Heap bloat from dead tuples; autovacuum cannot keep up or a long transaction holds the horizon back. |
| `ibdata1` / undo tablespace grows without bound | InnoDB | Long-running reader prevents undo purge. |
| `ORA-01555 snapshot too old` | Oracle | Undo got reclaimed before a long reader was done with it. The reverse failure of the above. |
| `tempdb` runs out of space | SQL Server | Version store growth under RCSI. |
| Compaction backlog grows, level 0 swells | RocksDB | Tombstones and superseded versions accumulate because a snapshot is held open. |
| Reads slow, range scans stall | Cassandra | Tombstone scans (`TombstoneOverwhelmingException` at scale). |

Two operational rules of thumb fall out:

1. **Long-running transactions are the universal MVCC killer.** Every engine has a horizon below which cleanup cannot proceed. A 6-hour reporting query holds that horizon for 6 hours. The fix is to kill it, or to run it on a replica with a relaxed retention policy. This is the same pathology in every engine, just with different names: vacuum lag, undo bloat, version store growth, compaction backlog.
2. **Write amplification on UPDATE is a hidden tax.** In PG, a small update can rewrite the whole tuple. In InnoDB, it writes the new row, the undo record, and possibly index versioning. In RocksDB, it adds a new key entry plus eventual tombstone work in compaction. None of this is visible from the SQL. You will only see it in IOPS graphs and in the bytes-written column on the storage device.

---

## 10. Engine Matrix And Interview Drills

A compact view of the field, suitable for whiteboarding from memory:

![How each engine realizes MVCC: layout, version storage, cleanup, reader path](./assets/mvcc-deep-dive/06-engine-matrix.svg)

### Decision framework

- **Pick PG-MVCC (PostgreSQL) when** you want a heap layout, rich SQL, and you are willing to operate `VACUUM` correctly. Keep transactions short. Watch `pg_stat_progress_vacuum`.
- **Pick Undo-MVCC (InnoDB, Oracle) when** you want compact data files and clustered indexes are a good fit (PK-heavy workloads). Watch undo size and purge lag.
- **Pick seq-MVCC (LSM, RocksDB-family) when** writes dominate and you need horizontal scale. Accept compaction tuning as part of operating the system.
- **Pick HLC-MVCC (CockroachDB, Spanner) when** you need distributed transactions with snapshot isolation across regions. Accept that "visibility" is now a function of clock uncertainty too.

### Interview drills

| Prompt | What they are testing | Crisp answer |
|---|---|---|
| "Why doesn't a reader block a writer in PostgreSQL?" | Do you understand MVCC at the row level? | The reader is reading an old version (`xmin/xmax` in the heap header); the writer is writing a *new* version. They touch different tuples. The only contention is the row lock on the write, not on the read. |
| "What is a snapshot?" | Do you separate snapshot from transaction? | A snapshot is the set of transaction ids that are visible to a reader. In PostgreSQL, a snapshot is `(xmin, xmax, xip[])`: everything ≤ xmin is visible, everything ≥ xmax is invisible, plus an explicit list of in-flight ids that are invisible. |
| "What is the visibility map and what does it have to do with index-only scans?" | Can you connect MVCC to indexing? | A per-page bit saying "all tuples on this page are visible to everyone." It lets index-only scans skip the heap. It is maintained by VACUUM. If vacuum is behind, index-only scans degrade into heap fetches. |
| "InnoDB vs PostgreSQL MVCC, name two trade-offs." | Engine-level depth. | (1) PG bloats the heap, InnoDB grows undo. (2) PG can do HOT to avoid index updates; InnoDB updates in place by default, so the PK leaf does not move and secondary indexes keep their pointers. |
| "Heap or MVCC, which one is PostgreSQL?" | Do you keep the axes separate? | Both. Heap is the physical layout (unsorted pages with `(page, slot)` TIDs). MVCC is the concurrency model (xmin/xmax per tuple). They are independent choices and PG made both. |
| "Does Cassandra do MVCC?" | Beyond row stores. | Yes, indirectly. Every write has a timestamp; reads merge SSTables and return the freshest write per key as of the snapshot. Tombstones are the delete primitive. The visibility predicate is "largest seq ≤ snapshot." |
| "ORA-01555: what happened?" | Oracle-flavored MVCC. | A reader held a snapshot long enough that the undo it needed to reconstruct an old version had already been overwritten. Undo retention was too low for the longest reader. |
| "Why does a long-running SELECT slow down INSERTs on the same table?" | Vacuum/purge intuition. | It holds the visibility horizon, preventing dead-tuple reclamation (PG) or undo purge (InnoDB). Inserts are not slow because of the SELECT directly. They are slow because the cleanup that keeps storage efficient cannot run. |

### Glossary

| Term | Meaning |
|---|---|
| **MVCC** | Multi-Version Concurrency Control: keep multiple versions of each row so readers and writers do not block each other. |
| **Snapshot** | The set of committed transactions visible to a reader. Often a single timestamp or transaction id. |
| **xmin / xmax** | In PostgreSQL, the transaction ids that created and deleted a tuple version. |
| **t_ctid** | In PostgreSQL, the tuple-id pointer to the next version in an update chain. |
| **DB_TRX_ID / DB_ROLL_PTR** | In InnoDB, the writing transaction id and the pointer into the undo log. |
| **Undo log** | A separate area (InnoDB, Oracle) where old row images live until no reader needs them. |
| **Version store** | SQL Server's tempdb area for row versions under RCSI/SI. |
| **Visibility map** | PostgreSQL per-heap-page bit indicating "all tuples here are visible to all transactions." |
| **VACUUM** | PostgreSQL's reclamation process for dead tuples; also updates the visibility map. |
| **Purge** | InnoDB's reclamation process for undo records no longer needed. |
| **Tombstone** | A marker meaning "this key is deleted." Used by LSMs and Cassandra. |
| **HLC** | Hybrid Logical Clock: physical time plus a logical counter, used by CockroachDB and Spanner to order distributed transactions. |
| **Snapshot too old** | The class of failure where the engine has already discarded the version a reader needs. ORA-01555 is the famous one. |

### Further reading

- PostgreSQL source: `src/backend/access/heap/heapam_visibility.c`, `src/backend/utils/time/snapmgr.c`.
- InnoDB source: `storage/innobase/trx/trx0rec.cc` (undo records), `storage/innobase/read/read0read.cc` (read views).
- "Architecture of a Database System": Hellerstein, Stonebraker, Hamilton (the storage and concurrency chapters).
- RocksDB wiki: "Snapshots", "Sequence numbers", "Compaction".
- The PG "vacuum is everything" essays by Robert Haas and Peter Geoghegan.

Cross-link: see `database-storage-engines.md` §14 for the PG-vs-InnoDB write-path mechanics, and `index-design.md` §7 for the covering-index interaction with the visibility map.
