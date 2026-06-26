# Concurrency Control: A Staff-Level Deep Dive

> A database is a million tiny races. Two transactions read the same row at the same nanosecond. A reader walks down a B+ tree while a writer splits the page underneath it. Two writers grab two rows in opposite order and stare at each other forever. The engine has to make every one of these races come out right without making the common case feel slow.
>
> It does that with three different mechanisms operating at three different scales. **Latches** keep bytes in memory from corrupting each other. **Locks (2PL)** keep transactions from seeing impossible states. **MVCC** lets readers see a consistent past while writers move on. This note works through each layer in depth, then shows how PostgreSQL, InnoDB, and Spanner stitch them together.

---

## 1. The Layered Answer

Consider one query:

```sql
BEGIN;
SELECT email FROM users WHERE id = 42;
COMMIT;
```

It looks atomic, but inside the engine it does three different concurrent operations: it traverses an in-memory B+ tree from root to leaf, it reads a row that some other transaction may be in the middle of updating, and it returns a value that must be consistent with a single moment in the transaction's life. Each operation is protected by a different mechanism, and they cannot be substituted for each other:

![Three layers: latches, locks, and MVCC, with their scopes and costs](./assets/concurrency-control/01-three-layers.svg)

- A **latch** is held for nanoseconds while a single CPU touches a single in-memory page. It exists because the OS will preempt a thread mid-instruction and another thread on another core will read garbage if there is no mutual exclusion. Latches are not transactional and have no deadlock detection; the engine simply orders its acquisitions correctly.
- A **lock** is held for microseconds to seconds across many operations of one transaction. It exists because two transactions writing to the same row must not interleave. Locks are transactional, support deadlock detection, and come in a richer set of modes than latches.
- **MVCC** is the version-keeping scheme that lets a reader sidestep the lock entirely by reading the *old* version of the row while the writer creates a new one. MVCC sits on top of the other two; it does not replace them.

The rest of this note is one section per layer, deepest first, then a section showing how the three compose.

---

## 2. Latches: Memory Safety In Nanoseconds

A latch is a mutex. Specifically, it is a short-lived mutex over an in-memory data structure inside the database process: a buffer-pool page, a B+ tree node, a slot in the lock table, an entry in a hash bucket. Held for one operation, released immediately, not associated with any transaction. PostgreSQL calls them LWLocks (light-weight locks) plus spinlocks underneath. InnoDB calls them rw_locks plus mutexes. The names differ; the role is the same.

Latches matter because the database is not allowed to corrupt itself even when there is no concurrent transaction in flight. A single `SELECT` reads a page from the buffer pool. Concurrently, the background writer evicts a different page from the same buffer pool slot. Concurrently, a checkpoint flushes still other pages to disk. All three threads touch shared memory. Without a latch on each page slot, two of them will read torn bytes or write over each other's updates.

### 2.1 Two modes, one rule

The standard set is just two modes:

| Mode | Purpose |
|---|---|
| **S-latch** (shared) | Reader holds; multiple readers can hold simultaneously. Blocks X-latch acquisition. |
| **X-latch** (exclusive) | Writer holds; nobody else can hold either mode. |

Some engines add an upgrade mode (acquire as S, promote to X without releasing) to avoid a "release-and-reacquire" race, but it is not universal.

### 2.2 The classic problem: walking a B+ tree while it is being modified

A reader descends a B+ tree from root to leaf. While it is at a branch, a concurrent writer splits the leaf the reader is heading toward. Without protection, the reader follows a stale child pointer into a page that is being rewritten.

The textbook fix is **latch coupling** (also called crab-walking). Acquire the child latch *before* releasing the parent. Hold both for one moment, just long enough that no concurrent writer can split the child without first taking out the parent's latch and finding the reader still there:

![Latch coupling on a B+ tree descent](./assets/concurrency-control/02-latch-coupling.svg)

Three steps. Step 1: reader S-latches the root. Step 2: reader S-latches the chosen branch, *then* releases the root. Step 3: reader S-latches the leaf, releases the branch, reads the row, releases the leaf. At any instant the reader holds exactly one latch. Total hold time across the descent: microseconds, even on a deep tree.

Readers acquire S-latches; writers (insert/split) acquire X-latches. Because S and X are incompatible, a split blocks until the reader is past, and a reader blocks until the split finishes. No torn reads, no orphaned descents.

### 2.3 Latches versus locks (the confusion every junior engineer hits)

| | Latch | Lock |
|---|---|---|
| Protects | A physical in-memory structure (page, slot) | A logical resource (row, range, table) |
| Held for | One operation (microseconds) | A whole transaction (microseconds to seconds) |
| Scope | Single thread / single statement | Whole transaction |
| Deadlock handling | None; the engine designer ensures consistent acquisition order | Detection or prevention; victim aborts |
| Granted by | The buffer manager, the access-method code | The lock manager |
| Modes | Usually S / X | S / X plus IS / IX / SIX, plus predicate / gap |
| Failure cost | Corrupted memory, segfault | Wrong query result |

Mixing them up is the source of a lot of bad mental models. A latch wait shows up in `pg_stat_activity` as `LWLock:` something; a lock wait shows up as `Lock:` something. Different layer, different ops dashboards, different fixes.

### 2.4 Why latch contention can still bottleneck you

Latches are nanoseconds when uncontended, but they live on shared cache lines. Two cores hammering the same buffer-pool root latch cause cache-line ping-pong that shows up as 30–40% of CPU spent in spinlocks. The classic offenders:

- **B+ tree root latch**: every descent touches it. Modern engines use lock-free root caching (atomic pointer swap) to avoid this.
- **Buffer-pool eviction**: a global LRU is single-latched. PostgreSQL partitions the buffer-pool clock into many slots to spread the contention.
- **Lock manager itself**: the lock-table hash buckets are latched. A few hot rows mean many transactions queueing on one bucket.

The escape hatch when latches become the limit is **lock-free** data structures: compare-and-swap, hazard pointers, epoch-based reclamation. Modern in-memory engines (Hekaton, SILO) lean on these heavily.

Latches keep one operation safe. The next layer keeps a whole *transaction* safe.

---

## 3. Two-Phase Locking: Transactional Safety In Microseconds To Seconds

A latch protects bytes for one CPU instruction's worth of time. A lock protects a logical resource (a row, a range of rows, a table) for the lifetime of a transaction. The protocol that says how to acquire and release these locks safely is **Two-Phase Locking (2PL)**.

The rule, in one sentence: **every transaction has a growing phase, in which it acquires locks but never releases any, and a shrinking phase, in which it releases locks but never acquires any**. The boundary between the two is the "lock point." This single rule, applied to every transaction, is sufficient to make every legal schedule serializable. That is Eswaran et al.'s 1976 theorem and the whole edifice rests on it.

### 3.1 The three variants you actually see

Three variants of 2PL exist in textbooks. Production engines basically use one of them.

![2PL phases: basic, strict, conservative](./assets/concurrency-control/03-2pl-phases.svg)

- **Basic 2PL**. Locks released in the shrinking phase as soon as they are no longer needed. Correct, but suffers from *cascading aborts*: if T1 releases a lock on row R and aborts later, every T2 that read T1's uncommitted write must also abort. Nobody uses pure basic 2PL.
- **Strict 2PL**. All X-locks held until COMMIT (S-locks may be released earlier in some implementations). Eliminates cascading aborts entirely, because nobody can read uncommitted writes. **This is what PostgreSQL, InnoDB, SQL Server, Oracle all use in practice.**
- **Conservative 2PL**. All locks declared at BEGIN, before any work is done. Eliminates deadlock entirely (no transaction ever waits for a lock it didn't pre-declare), but requires you to know every lock you'll need up front. Useful for batch loaders and stored procedures that touch a predictable set of rows; rare in interactive workloads.

The cascading-abort problem is concrete. Imagine basic 2PL released T1's X-lock on the row right after the `UPDATE`, before commit:

```
-- T1 (basic 2PL: releases X-lock early, BEFORE commit)
BEGIN;
UPDATE accounts SET balance = 500 WHERE id = 1;   -- writes 500, then releases lock
-- ... still doing other work, not committed ...

-- T2 reads the released row
BEGIN;
SELECT balance FROM accounts WHERE id = 1;          -- reads 500 (uncommitted!)
UPDATE accounts SET balance = balance - 100 WHERE id = 1;  -- writes 400 based on 500

-- T1 now hits an error and rolls back
ROLLBACK;   -- balance 500 never existed; T2's 400 is built on a phantom value
            -- => T2 MUST also abort. The abort cascades.
```

Strict 2PL forbids this by construction: T1's X-lock survives until `COMMIT`/`ROLLBACK`, so T2's `SELECT` *blocks* until T1 finishes. T2 can only ever read committed data, so there is nothing to cascade. The cost is reduced concurrency (T2 waits); the benefit is recoverability. Every production engine pays that price. The rest of this section is about strict 2PL.

### 3.2 Lock modes: more than just shared and exclusive

Locks at the row level are S (shared, for reads) and X (exclusive, for writes). The complication starts when the engine wants to lock at multiple granularities at once, say "I am about to update many rows in this table, so lock the table loosely while I lock specific rows tightly." For that, locks need **intention** modes:

| Mode | Means |
|---|---|
| **S** (shared) | I am reading the resource. |
| **X** (exclusive) | I am writing the resource; nobody else may even read it. |
| **IS** (intent shared) | I plan to take S locks on children of this node. |
| **IX** (intent exclusive) | I plan to take X locks on children of this node. |
| **SIX** | I am reading the whole resource (S) and plan to write some children (IX). |

The compatibility matrix (does mode in column conflict with mode in row?):

|       | IS  | IX  | S   | SIX | X  |
|-------|-----|-----|-----|-----|----|
| **IS**  | ✓   | ✓   | ✓   | ✓   | ✗  |
| **IX**  | ✓   | ✓   | ✗   | ✗   | ✗  |
| **S**   | ✓   | ✗   | ✓   | ✗   | ✗  |
| **SIX** | ✓   | ✗   | ✗   | ✗   | ✗  |
| **X**   | ✗   | ✗   | ✗   | ✗   | ✗  |

The reason intention locks exist: without them, taking an S-lock on a whole table would require scanning every row to confirm no X-lock is held. With them, the table-level IS conflicts directly with a table-level X, so the check is one comparison instead of a million.

In practice you rarely name these modes; the engine takes them for you. A plain `SELECT` under MVCC takes none on the rows (it reads a snapshot). To take an explicit S or X lock you ask for it:

```sql
-- S-lock the row (other readers OK, writers block)
SELECT * FROM accounts WHERE id = 1 FOR SHARE;

-- X-lock the row (everyone else blocks until you commit) -- the classic
-- "read-modify-write" pattern that prevents lost updates
BEGIN;
SELECT balance FROM accounts WHERE id = 1 FOR UPDATE;   -- X-lock acquired here
UPDATE accounts SET balance = balance - 100 WHERE id = 1;
COMMIT;                                                  -- X-lock released here
```

You can watch the modes the engine actually picked. In PostgreSQL, the `UPDATE` above takes a row-level X lock *and* a table-level `RowExclusiveLock` (the IX-equivalent):

```sql
SELECT locktype, relation::regclass, mode, granted
FROM   pg_locks
WHERE  pid = pg_backend_pid();

--  locktype  | relation |       mode       | granted
-- -----------+----------+------------------+---------
--  relation  | accounts | RowExclusiveLock | t        <- IX on the table
--  transactionid |      | ExclusiveLock    | t        <- the txn's own id lock
--  tuple     | accounts | ExclusiveLock    | t        <- X on the specific row
```

The table-level `RowExclusiveLock` is exactly the intention (IX) lock from the matrix: it conflicts with anyone trying to take a full-table `AccessExclusiveLock` (e.g. `ALTER TABLE`), so DDL waits behind your row write without the engine scanning every row to discover the conflict.

### 3.3 Granularity and predicate locks

Locks can sit at row, page, or table level. The trade-off is the usual one:

- **Row locks**: maximum concurrency, maximum lock-table memory (one entry per locked row), high lock-manager overhead.
- **Page locks**: a write blocks unrelated rows on the same page. Cheap and rare in modern OLTP.
- **Table locks**: trivial overhead, terrible concurrency. Used for DDL (`ALTER TABLE`).

Most engines auto-escalate: hold too many row locks on the same table and the lock manager promotes to a table lock. SQL Server escalates around 5000 row locks per object. PostgreSQL does not escalate; it can lock millions of rows individually.

A subtler problem: a `SELECT * FROM users WHERE age BETWEEN 30 AND 40` returns rows that exist *now*. If the same query, run twice in one transaction under `SERIALIZABLE`, must return the same rows, no concurrent transaction may insert a new row matching the predicate in between. Row locks cannot prevent this because the row does not exist yet. This is the **phantom read**, and you can reproduce it under weaker isolation:

```
-- T1 (REPEATABLE READ on InnoDB, or any engine without predicate locks)
BEGIN;
SELECT count(*) FROM users WHERE age BETWEEN 30 AND 40;   -- returns 5

                          -- T2 (concurrent)
                          BEGIN;
                          INSERT INTO users(name, age) VALUES ('Mallory', 35);
                          COMMIT;   -- a NEW row appears in the predicate's range

-- T1 again
SELECT count(*) FROM users WHERE age BETWEEN 30 AND 40;   -- returns 6 -- a phantom!
COMMIT;
```

The row-level X-locks T1 might hold cover the 5 rows it saw — but they cannot cover a row that did not exist when T1 read. The fix is **predicate locks** or their practical approximation:

- **Predicate locks**: lock the search condition. Theoretically clean, expensive to implement.
- **Gap locks**: lock the index *gaps* between existing keys. InnoDB does this with **next-key locks** (gap + the next index entry, taken together).
- **Range locks**: SQL Server's key-range locks for SERIALIZABLE isolation.

This is also the cause of a lot of mysterious InnoDB deadlocks: two transactions inserting "non-overlapping" rows that happen to fall in the same gap. Concretely, with an index on `users(age)` and existing keys `age = 20` and `age = 50`:

```
-- T1 (InnoDB, REPEATABLE READ)              -- T2
BEGIN;                                       BEGIN;
SELECT * FROM users WHERE age = 30           SELECT * FROM users WHERE age = 40
  FOR UPDATE;  -- next-key locks gap (20,50]   FOR UPDATE;  -- SAME gap (20,50]
-- both succeed: gap S-intention locks are    -- shared, so neither blocks yet

INSERT INTO users(age) VALUES (30);          INSERT INTO users(age) VALUES (40);
-- needs an insert-intention lock in the      -- needs insert-intention in the same
-- gap, but T2 holds the gap -> T1 waits      -- gap, but T1 holds it -> T2 waits
--                          DEADLOCK: ERROR 1213 — InnoDB aborts one transaction
```

Neither row overlaps — `30` and `40` are distinct keys — yet both inserts target the same index gap `(20, 50]`, and the gap locks they each hold block the other's insert-intention lock. InnoDB's deadlock detector picks a victim and returns `ERROR 1213 (40001): Deadlock found`. The lesson: under InnoDB's default `REPEATABLE READ`, locking reads (`FOR UPDATE`/`FOR SHARE`) lock *ranges*, not just rows, and ranges collide far more often than rows do.

### 3.4 Deadlock: definition, detection, prevention

Two transactions hold locks each wants. Neither can progress. That is a **deadlock**, and it is structurally a cycle in the wait-for graph:

![Deadlock: cycle in wait-for graph, with detection and prevention strategies](./assets/concurrency-control/04-deadlock.svg)

The textbook trigger is two transactions grabbing the same two rows in opposite order — the money-transfer bug that ships in real code:

```
-- T1: transfer from account 1 -> 2       -- T2: transfer from account 2 -> 1
BEGIN;                                     BEGIN;
UPDATE accounts SET balance = balance-100  UPDATE accounts SET balance = balance-50
  WHERE id = 1;   -- X-locks row 1           WHERE id = 2;   -- X-locks row 2

UPDATE accounts SET balance = balance+100  UPDATE accounts SET balance = balance+50
  WHERE id = 2;   -- wants row 2,            WHERE id = 1;   -- wants row 1,
                  -- held by T2 -> WAITS                     -- held by T1 -> WAITS
--                          CYCLE: T1 -> row2(T2) -> row1(T1). Deadlock.
```

PostgreSQL's detector runs ~1 s after T2 blocks, finds the cycle, and aborts one side:

```
ERROR:  deadlock detected
DETAIL: Process 18874 waits for ShareLock on transaction 4012; blocked by process 18901.
        Process 18901 waits for ShareLock on transaction 4011; blocked by process 18874.
HINT:   See server log for query details.
```

The fix is not a database setting — it's **acquire locks in a consistent order**. If both transactions always touch the lower `id` first, the cycle cannot form: whoever grabs row 1 wins, the other waits cleanly for row 1 and never holds row 2 ahead of it. This is conservative-2PL-by-convention applied at the application layer.

Two strategies live in the field:

- **Detection.** Build the wait-for graph at runtime. Scan it for cycles every N milliseconds (PostgreSQL: 1 s). On finding one, pick a victim (usually the transaction with the least work done) and abort it. The aborted transaction retries from the client.
- **Prevention.** Make cycles impossible at acquisition time. The two classic schemes both use transaction *age* as priority:
  - **Wait-die**: if T_old wants a lock T_young holds, T_old waits. If T_young wants a lock T_old holds, T_young dies (aborts and retries). Younger transactions never block older ones, so cycles cannot form.
  - **Wound-wait**: if T_old wants a lock T_young holds, T_old wounds T_young (preempts the lock; T_young is aborted). If T_young wants a lock T_old holds, T_young waits.

Detection is what relational engines use because it makes the common (no-deadlock) case fast. Prevention is what distributed systems prefer, because building a global wait-for graph across nodes is expensive. Spanner and CockroachDB use wound-wait. InnoDB layers both: detection plus a 50-second `innodb_lock_wait_timeout` backstop.

### 3.5 Why 2PL alone is not enough for production

2PL serializes transactions correctly, but it pays for that correctness in contention. Every reader needs an S-lock; every writer needs an X-lock; S and X conflict; a hot row becomes a queue. Tail latency on the hot row collapses to the speed of the slowest writer. This is exactly the pathology that motivated the third layer.

---

## 4. MVCC: Snapshot Reads Without Blocking

Under strict 2PL, a reader and a writer on the same row block each other: the writer holds the X-lock, the reader's S-lock conflicts, and one of them waits. MVCC removes that wait with a single idea: **a write does not overwrite the old value, it adds a new version next to it.** The old version stays until no transaction can still need it. A reader and a writer on the same row now touch *different versions*, so neither waits for the other.

That immediately raises a question: if a row has several versions, which one does a given query read? The answer is the query's **snapshot** — the set of data that was already committed at the instant the query's transaction began. A reader returns the newest version that was committed as of its snapshot and ignores anything committed later, no matter how many writers commit while it runs.

![Snapshot isolation: two readers, two snapshots, one row, different answers](./assets/concurrency-control/06-snapshot-timeline.svg)

Writer W begins at t=100 and commits at t=120. Reader A took its snapshot at t=110, before W committed, so it reads the old value for its whole life. Reader B took its snapshot at t=125, after W committed, so it reads the new value. Both can be running at the same wall-clock instant; the snapshot decides what each one sees, not the wall clock.

In SQL, the snapshot is pinned by the isolation level. Under `REPEATABLE READ`, a reader keeps the same snapshot for its whole transaction even as writers commit underneath it:

```
-- Reader A (REPEATABLE READ)                 -- Writer W
BEGIN ISOLATION LEVEL REPEATABLE READ;
SELECT balance FROM accounts WHERE id = 1;    -- A's snapshot is fixed here
-- => 1000

                                              BEGIN;
                                              UPDATE accounts SET balance = 2000
                                                WHERE id = 1;
                                              COMMIT;   -- new version committed

SELECT balance FROM accounts WHERE id = 1;    -- STILL 1000 -- A reads its snapshot,
-- => 1000  (not 2000!)                       -- never blocked, never saw a lock
COMMIT;

SELECT balance FROM accounts WHERE id = 1;    -- now a fresh snapshot => 2000
```

Reader A never waited and never took a lock; it simply kept reading the old row version that was current when its snapshot was taken. Under `READ COMMITTED` (PostgreSQL's default) each *statement* takes a fresh snapshot, so the second `SELECT` would have returned 2000 — the same MVCC machinery, a different snapshot lifetime.

### 4.1 Why each version stores xmin and xmax

For the snapshot rule to work, the engine has to look at a version and decide whether that version belongs in this reader's snapshot. To decide that, every version has to answer two questions about itself: **when did I start existing, and when did I stop?** A version is the right one to read only if it already existed when the snapshot was taken *and* had not yet been replaced as of that snapshot.

So the engine stamps two transaction ids into every version's header:

- **xmin** — the id of the transaction that *created* this version (an `INSERT`, or the new half of an `UPDATE`). Meaning: "I started existing when xmin committed."
- **xmax** — the id of the transaction that *deleted or replaced* this version (a `DELETE`, or the old half of an `UPDATE`). It is `0` while the version is still current. Meaning: "I stopped existing when xmax committed."

An `UPDATE` is internally a delete-plus-insert: it stamps `xmax` on the old version (marking it superseded) and writes a new version with a fresh `xmin`. A row's history is therefore a chain of versions where each version's `xmax` equals the next version's `xmin`. PostgreSQL exposes both stamps as hidden system columns, so you can watch the chain directly:

```sql
-- one row that was INSERTed (balance 1000), then UPDATEd to 2000
SELECT xmin, xmax, ctid, balance FROM accounts WHERE id = 1;

--  xmin | xmax | ctid  | balance
-- ------+------+-------+---------
--  4007 | 4011 | (0,1) |    1000   -- old version: born in txn 4007, replaced by txn 4011
--  4011 |    0 | (0,2) |    2000   -- new version: born in txn 4011, still current
```

Both versions are physically in the heap (the old one lingers until `VACUUM` removes it). To pick which one to return, the engine asks the two questions of each version, *relative to the reader's snapshot*:

- A reader whose snapshot predates txn 4011 — for whom 4011 has not committed — sees the old version as `xmin=4007` (committed, in my past) and `xmax=4011` (not committed for me, so not yet replaced) → **visible**. The new version is `xmin=4011` (not committed for me) → **invisible**. It reads `1000`.
- A reader whose snapshot postdates 4011 sees the reverse and reads `2000`.

Same heap, same instant, different answer — entirely because the two readers answer "did this version's creator commit before me?" and "did its replacer commit before me?" differently.

Written out, that is the visibility rule every MVCC engine evaluates per version on every read:

```
Version V is visible to my snapshot iff
    xmin committed before my snapshot         -- its creator is in my past
  AND
    ( xmax is 0                               -- nothing has replaced it, or
      OR xmax committed after my snapshot     -- it was replaced, but after my time, or
      OR xmax was aborted )                   -- the replacer rolled back, so V still counts
```

The only thing that changes between engines is the names of the two stamps. PostgreSQL calls them `xmin`/`xmax`. InnoDB reaches them through `DB_TRX_ID` on the row plus the undo chain via `DB_ROLL_PTR`. RocksDB uses the sequence number on the key entry and on its tombstone. The rule above is the same in all of them.

### 4.2 Three places to keep the old version

The visibility predicate is universal. What differs between engines is *where they store the old versions*. There are three answers in production.

![Three storage strategies: PG-MVCC writes new tuples; InnoDB ships old images to undo](./assets/concurrency-control/07-three-storage-strategies.svg)

- **PostgreSQL** never overwrites. Every `UPDATE` inserts a new tuple in the heap with `xmin = my_txid`, edits the old tuple's `xmax` to `my_txid` in place, and sets a `t_ctid` pointer from old to new. Three versions of row 42 mean three tuples in the heap, all reachable via the index. Dead versions stay until `VACUUM` reclaims them.
- **InnoDB and Oracle** overwrite the row in place but copy the old image to a separate **undo log** before doing so. The current row carries a `DB_ROLL_PTR` back into the undo chain. SQL Server does the same with a **tempdb version store** when RCSI is on. A reader at an older snapshot walks the undo chain backward until it finds a visible image.
- **RocksDB and Cassandra** never overwrite anything (LSM design). Every write is a new entry tagged with a monotonically increasing **sequence number**. A reader at snapshot `S` scans the memtable and SSTables, finds all entries for the key, and returns the one with the largest sequence number `≤ S`. A tombstone with the largest qualifying seq number means "deleted." CockroachDB and Spanner generalize this to `(user_key, hlc_timestamp)` keys, with HLC giving distributed snapshot semantics.

### 4.3 Indexes route, headers judge

The connection between MVCC and the rest of the engine is one sentence:

> Indexes find candidate tuple versions. Tuple headers decide whether a transaction can see that version.

An index entry is a pointer. It says "row id=42 may live at `(page, slot)`." It does not say "this version is visible to your snapshot." The visibility check happens *after* the executor visits the candidate, by reading the tuple header at the target.

![Reader follows index pointers, then runs visibility per tuple](./assets/concurrency-control/09-index-router-header-judge.svg)

This is also where covering indexes get tricky in PostgreSQL. A covering index can carry the *returned column values* in its leaves (`INCLUDE`), but it does not carry per-version visibility state for every concurrent transaction. PostgreSQL closes that gap with a **visibility map**, one bit per heap page meaning "every tuple here is visible to everyone." Index-only scans are only truly heap-free when the page bit is set, and the bit is maintained by `VACUUM`. The chain "write-heavy table → vacuum behind → bit unset → index-only scan degrades to heap fetches" is the canonical PostgreSQL performance mystery.

### 4.4 The cost: old versions must be stored, then cleaned up

MVCC trades storage and a cleanup process for non-blocking reads and writes. Every engine pays for that in a different way:

| Symptom | Engine | Underlying cost |
|---|---|---|
| Table grows 2–5× live size; seq scans slow | PostgreSQL | Heap bloat from dead tuples; autovacuum behind or a long transaction holds the horizon back. |
| Undo tablespace grows unbounded | InnoDB | Long reader prevents undo purge. |
| `ORA-01555 snapshot too old` | Oracle | Undo was reclaimed before the long reader was done. The mirror failure of the above. |
| `tempdb` runs out of space | SQL Server | Version store growth under RCSI. |
| Compaction backlog grows | RocksDB | Tombstones and superseded versions cannot be dropped because a snapshot is held open. |

The universal pathology: **long-running transactions hold the visibility horizon back; nothing below the horizon can be reclaimed**. Same problem in every engine, different name (vacuum lag, undo bloat, version-store growth, compaction backlog). The operational fix is the same too: keep transactions short, or run long ones on a replica with relaxed retention.

---

## 5. How Real Engines Compose The Three Layers

The three mechanisms are not alternatives. Every production engine uses all three at once, with engine-specific choices at each layer:

![PostgreSQL, InnoDB, Spanner: same three layers, different choices](./assets/concurrency-control/10-engine-composition.svg)

A trace of one `UPDATE users SET email='b@x.com' WHERE id=42` in PostgreSQL touches all three:

1. **Latch layer**. The executor opens the `users_pkey` index. Walks the B+ tree from root to leaf with LWLock coupling: S-latch root, S-latch branch, release root, S-latch leaf, release branch. Reads the TID of the heap tuple. Total latch time: microseconds.
2. **Lock layer**. Acquires an X lock on the row (`tuple` lock in PG terminology). If another writer holds it, this transaction enters `pg_stat_activity` with `wait_event_type='Lock'`. Deadlock detector runs every second; if a cycle forms, this transaction may be the victim.
3. **MVCC layer**. Inserts a new heap tuple with `xmin = my_txid` and the new email. Marks the old tuple's `xmax = my_txid`. Sets `t_ctid` from old to new. Concurrent readers with older snapshots continue to see the old version; they never noticed the X lock because they never tried to acquire one (MVCC reads do not lock).

Substitute InnoDB and the trace differs in the details: the lock layer also takes a next-key lock on the index gap to prevent phantom inserts; the MVCC layer writes the old image to the undo log instead of leaving it in the heap; the latch layer uses `rw_lock_t` instead of LWLock. Substitute Spanner and a fourth concern enters: the lock layer uses wound-wait across nodes, and the MVCC layer keys versions by HLC timestamp instead of transaction id, with TrueTime commit-wait ensuring external consistency.

The skill is not memorizing which engine does what. The skill is recognizing that any concurrency anomaly you see is a failure at one specific layer, and the fix lives at that layer. A torn page is a latch bug. A non-repeatable read is a lock-mode bug or an isolation-level mismatch. A "vacuum is behind" pager is an MVCC cleanup problem. Knowing which layer owns the symptom is half the debugging.

---

## 6. Adjacent Techniques Worth Naming

A taxonomy is incomplete without the alternatives that exist but did not win the OLTP design debate. Brief, because none of them dominates production:

- **Optimistic Concurrency Control (OCC)**. No locks during execution; record reads and writes in a private workspace; at commit, validate that nothing the transaction read has changed; abort and retry on conflict. SQL Server Hekaton, FoundationDB, Datomic, and many application patterns (`WHERE version = ?` updates) use this. Cheap when conflicts are rare, terrible when they are common. The application-level version is the compare-and-swap update:

  ```sql
  -- read, including the version column
  SELECT balance, version FROM accounts WHERE id = 1;   -- balance=1000, version=7

  -- ... compute new balance in app code, no lock held ...

  -- write ONLY if nobody else changed the row since we read it
  UPDATE accounts SET balance = 900, version = 8
  WHERE id = 1 AND version = 7;
  -- if rows-affected = 1: success. if rows-affected = 0: someone else won the
  -- race (version is no longer 7) -> re-read and retry the whole operation.
  ```

  The `version = 7` predicate is the validation step: it fails atomically when a concurrent writer has bumped the version, turning a lost-update bug into a cheap retry — with zero locks held during the user's think-time.
- **Serializable Snapshot Isolation (SSI)**. MVCC plus a runtime dependency graph that detects dangerous read-write cycles and aborts one transaction. PostgreSQL `SERIALIZABLE` since 9.1. Cheaper than full predicate locking, conservative (some aborts are false positives).
- **Timestamp Ordering (T/O)**. Every operation gets a timestamp; an operation that would execute "out of order" relative to an existing read or write timestamp aborts. Used as a building block in distributed systems (Spanner's commit-wait, CockroachDB's HLC ordering).
- **Deterministic execution**. Pre-decide a global order; execute every transaction in that order without conflicts. Calvin, FaunaDB, VoltDB (single-thread per partition). Sidesteps locks entirely, at the cost of needing all reads/writes known up front.

The thing to internalize: most engines layer mechanisms. PostgreSQL is MVCC for reads + Strict 2PL row locks for writes + LWLocks for memory + optional SSI for `SERIALIZABLE`. "MVCC database" is a useful shorthand but a misleading description of what is actually running.

---

## 7. Cheat Sheet And Interview Drills

### Layer cheat sheet

| Layer | Held for | Protects | Granularity | Failure mode |
|---|---|---|---|---|
| **Latch** | nanoseconds (one operation) | in-memory pages, slots, table entries | page, cache line | torn read, segfault |
| **Lock (2PL)** | microseconds to seconds (one transaction) | logical rows, ranges, tables | row, gap, table | deadlock, contention |
| **MVCC** | until no reader needs the version | snapshot-consistent reads | tuple version | bloat, stale visibility map |

### Engine quick-reference

| Engine | Latch primitive | Lock model | MVCC variant |
|---|---|---|---|
| PostgreSQL | LWLock + spinlock | Strict 2PL row locks + advisory locks; cycle detection | New heap version + xmin/xmax + VACUUM |
| InnoDB | rw_lock_t + mutex | Strict 2PL row + next-key gap locks; detection + 50 s timeout | In-place + undo log + purge |
| Oracle | latch + mutex | Strict 2PL row locks; cycle detection | In-place + UNDO tablespace |
| SQL Server | latch + spinlock | Strict 2PL row + key-range locks; detection | In-place + tempdb version store (RCSI) |
| RocksDB | port::Mutex | row-level locks via OCC (TransactionDB) | Sequence-numbered SSTable entries |
| Spanner / CockroachDB | in-process latches + Paxos | Strict 2PL + wound-wait prevention | (key, HLC) KV + GC by TTL |

### Interview drills

| Prompt | What they are testing | Crisp answer |
|---|---|---|
| "What's the difference between a latch and a lock?" | Layer separation. | Latch: in-memory mutex, nanoseconds, no deadlock detection. Lock: transactional, microseconds-to-seconds, deadlock-detected. Latches protect bytes; locks protect transactions. |
| "Why does PostgreSQL need 2PL if it has MVCC?" | Reads vs writes. | MVCC handles reads non-blockingly. Two writers to the same row still need mutual exclusion; that is what the row X-lock provides under strict 2PL. |
| "What is latch coupling?" | B+ tree concurrency. | Acquire the child latch before releasing the parent. Holds both for one instant. Prevents a concurrent split from moving the child out from under the reader. |
| "Why intention locks?" | Multi-granularity locking. | They let the engine table-lock without scanning every row. A table-level IX conflicts with a table-level X directly; without intention locks, the engine would have to check every individual row lock. |
| "Wait-die vs wound-wait?" | Deadlock prevention. | Both prioritize by transaction age. Wait-die: older waits, younger aborts. Wound-wait: older preempts (wounds) younger, younger waits. Used by Spanner and CockroachDB to avoid building a global wait-for graph. |
| "InnoDB has weird deadlocks on inserts that don't overlap. Why?" | Gap / next-key locks. | InnoDB's next-key lock covers the gap before an index entry. Two inserts into the same gap take conflicting locks, even when the rows themselves do not overlap. |
| "Why does a long SELECT slow down INSERTs on the same table?" | MVCC cleanup. | The SELECT pins the visibility horizon. Dead tuples (PG) or undo records (InnoDB) cannot be reclaimed. Inserts are not slow because of the SELECT; they are slow because cleanup stopped. |
| "What is the visibility map?" | PG-specific MVCC + indexes. | A per-heap-page bit saying "every tuple on this page is visible to every transaction." It lets index-only scans skip the heap. Maintained by VACUUM. |
| "Heap or MVCC, which one is PostgreSQL?" | Axes confusion. | Both, and they are different axes. Heap is physical layout (unsorted pages with TIDs). MVCC is concurrency model (xmin/xmax per tuple). PG made both choices. |

### Glossary

| Term | Meaning |
|---|---|
| **Latch** | Short-lived mutex over an in-memory database structure; not transactional. |
| **LWLock** | PostgreSQL's name for its latch primitive (light-weight lock). |
| **Lock** | Transactional mutual exclusion on a logical resource (row, range, table). |
| **2PL** | Two-Phase Locking; the protocol that makes lock-based execution serializable. |
| **Strict 2PL** | 2PL variant where all X locks are held until COMMIT. The production default. |
| **Intention lock** | Coarse-grained lock (IS, IX, SIX) declaring intent to lock children. Enables multi-granularity locking. |
| **Gap / next-key lock** | InnoDB lock that covers the range before an index entry; prevents phantom inserts. |
| **Predicate lock** | A lock on a query predicate (used by PG SSI to detect dangerous cycles). |
| **Deadlock** | A cycle in the wait-for graph. Resolved by detection or prevention. |
| **Wait-die / Wound-wait** | Age-based deadlock prevention schemes. Used in distributed databases. |
| **MVCC** | Multi-Version Concurrency Control; multiple row versions, snapshot-based reads. |
| **Snapshot** | The set of committed transactions visible to a reader at one instant. |
| **xmin / xmax** | PostgreSQL's transaction ids in the tuple header (creator, deleter). |
| **DB_TRX_ID / DB_ROLL_PTR** | InnoDB's per-row transaction id and pointer into the undo log. |
| **VACUUM / Purge / Compaction** | Per-engine cleanup processes that reclaim old versions. |
| **HLC** | Hybrid Logical Clock; physical time plus a logical counter. Used by Spanner, CockroachDB. |

### Cross-links

- `database-storage-engines.md` §14 covers the on-disk mechanics of MVCC in PG and InnoDB (heap tuples, undo records, WAL interaction).
- `index-design.md` §7 covers the covering-index + visibility-map interaction from the query-planning side.
