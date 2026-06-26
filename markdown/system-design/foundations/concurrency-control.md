# Concurrency Control: A Staff-Level Deep Dive

> A database is a million tiny races. Two transactions read the same row at the same nanosecond. A reader walks down a B+ tree while a writer splits the page underneath it. Two writers grab two rows in opposite order and stare at each other forever. The engine has to make every one of these races come out right without making the common case feel slow.
>
> It does that with three different mechanisms operating at three different scales. **Latches** keep bytes in memory from corrupting each other. **Locks (2PL)** keep transactions from seeing impossible states. **MVCC** lets readers see a consistent past while writers move on. This note starts from what "correct" even means, works each layer in depth, then shows that the isolation level you ask for in `BEGIN` is really a contract those three layers keep — and how PostgreSQL, InnoDB, and Spanner keep it.

---

## 0. The shape of the problem

Consider the most boring query you can write:

```sql
BEGIN;
SELECT email FROM users WHERE id = 42;
COMMIT;
```

One row, by primary key. It looks atomic, and as far as your application is concerned it is. Inside the engine it is anything but. To answer it, a thread walks an in-memory B+ tree from root to leaf while other threads are splitting and merging those same pages. It reads a row that another transaction may be halfway through rewriting. And it must return a value consistent with a single moment in this transaction's life, even though dozens of other transactions are committing while it runs.

That is three different races, at three different scales:

- A **memory race**, lasting nanoseconds: two CPU cores touching the same buffer-pool page.
- A **transaction race**, lasting microseconds to seconds: two transactions wanting to write the same row.
- A **time race**: deciding which of several versions of the row — each committed at a different instant — this query is entitled to see.

The engine has to win all three on every query without making the boring case feel slow, and the boring case is nearly all of them. The rest of this note is how. But before we can talk about winning a race, we need to be able to say precisely what it means to lose one.

---

## 1. What "correct" means: serializability and the ways it breaks

Two transactions run at once. Their reads and writes interleave in some order the engine chose; that interleaving is a **schedule**. Most schedules are harmless. A few corrupt your data or expose states that could never exist in a world where transactions ran one at a time. Concurrency control is the machinery that admits the first kind and rejects the second — so the first thing it needs is a precise line between them.

The line is **serializability**. A schedule is serializable if it produces the same result as *some* execution in which the transactions ran one-at-a-time, start to finish, with no overlap. Not a specific order — any serial order will do. If running T1 and T2 concurrently leaves the database in a state that either "T1 then T2" or "T2 then T1" would also have produced, then from the outside nobody can tell the transactions overlapped, and the interleaving was safe. This is the gold standard precisely because it lets a programmer reason about one transaction at a time: write each as if it owned the database, and the engine promises the result will be as if it did.

### 1.1 Conflicts and the precedence graph

The engine doesn't reason about final results directly — it reasons about **conflicts**. Two operations conflict when they touch the same item and at least one is a write. There are three shapes:

- **write-read (WR)**: T2 reads a row T1 wrote — the seed of a dirty read.
- **read-write (RW)**: T2 writes a row T1 already read — T1's read is now stale.
- **write-write (WW)**: T2 overwrites a row T1 wrote — one of the writes is at risk of vanishing.

Each conflict imposes an order. If T1 writes a row before T2 reads it, then in any equivalent serial schedule T1 has to come before T2: draw an arrow `T1 → T2`. Do that for every conflict across all live transactions and you get the **precedence graph**. The theorem the whole field rests on — Eswaran et al., 1976 — is short: *a schedule is serializable if and only if its precedence graph has no cycle.* A cycle says "T1 must precede T2 and T2 must precede T1," which no serial order can satisfy, so no serial order is equivalent, so the schedule is an anomaly. Every mechanism in this note is, underneath, a different strategy for keeping that graph acyclic.

### 1.2 Recoverability: the second axis

Serializability is about *order*. There is a second, independent axis about *abort*. Suppose T2 reads a value T1 wrote, then T1 aborts. T2 has now read something that officially never happened; if T2 has already committed, you cannot take it back, and the database is corrupt. Schedules form a hierarchy by how well they survive an abort:

- **Recoverable**: a transaction commits only after every transaction whose data it read has committed. The minimum bar.
- **Cascadeless**: transactions read only *committed* data, so one abort never drags others down with it (no cascading aborts).
- **Strict**: no transaction reads *or overwrites* uncommitted data. The strongest, and the cheapest to undo — rolling back is just restoring the before-image.

Strict 2PL, which the next sections build toward, earns its name by producing strict schedules. Hold that thought; it's why production engines settled on it.

### 1.3 The anomaly catalogue

Put the two axes together and you can name every classic failure. The rest of this note keeps pointing back here, so the whole catalogue lives in one table:

| Anomaly | What happens | Axis it violates |
|---|---|---|
| **Dirty write** | T2 overwrites a row T1 wrote but hasn't committed; now neither transaction's invariant holds. | recoverability |
| **Dirty read** | T2 reads a row T1 wrote but hasn't committed; T1 then aborts, so T2 read a ghost. | recoverability |
| **Lost update** | T1 and T2 both read `x`, both write a value derived from it; one update silently overwrites the other. | serializability (WW) |
| **Non-repeatable read** | T1 reads a row, T2 commits a change to it, T1 reads it again and gets a different value. | serializability (RW) |
| **Phantom** | T1 runs the same `WHERE` twice; the second run returns extra rows because T2 inserted some in between. | serializability (RW on a predicate) |
| **Read skew** | T1 reads `x`, then `y`; T2 modifies both between the reads; T1's two reads belong to different moments and break a cross-row invariant. | serializability |
| **Write skew** | T1 and T2 each read an overlapping set and each write a *different* row; both commit; together they break an invariant neither broke alone. | serializability |

The first two are recoverability failures, fixed by never exposing uncommitted data. The rest are serializability failures, fixed by keeping the precedence graph acyclic. Note the distinctions people tend to blur: a non-repeatable read is about a row that *changed*; a phantom is about a row that *appeared*; write skew is about two rows that individually looked fine. Different cells, caught by different mechanisms — which is exactly why one mechanism isn't enough.

We now have the target (serializable, strict) and a catalogue of what missing it looks like. The uncomfortable fact is that enforcing the target with a single mechanism is too slow to ship. Real engines reach it with three mechanisms at three scales — the same three scales as the three races we opened with.

---

## 2. The layered answer

Three scales of race, three mechanisms — each built for one scale and nearly useless at the others:

![Three layers: latches, locks, and MVCC, with their scopes and costs](./assets/concurrency-control/01-three-layers.svg)

- A **latch** is held for nanoseconds while a single CPU touches a single in-memory page. It exists because the OS will preempt a thread mid-instruction, and another thread on another core will read garbage if there is no mutual exclusion. Latches are not transactional and have no deadlock detection; the engine simply orders its acquisitions correctly.
- A **lock** is held for microseconds to seconds across many operations of one transaction. It exists because two transactions writing the same row must not interleave. Locks are transactional, support deadlock detection, and come in a richer set of modes than latches.
- **MVCC** is the version-keeping scheme that lets a reader sidestep the lock entirely by reading the *old* version of the row while the writer creates a new one. MVCC sits on top of the other two; it does not replace them.

They are not interchangeable, and confusing them produces wrong fixes: you cannot solve a lock-contention problem by tuning latches, and you cannot solve heap bloat by adding locks. The rest of this note takes them one at a time, deepest first — starting with the layer that runs in nanoseconds and protects raw bytes.

---

## 3. Latches: memory safety in nanoseconds

A latch is a mutex. Specifically, it is a short-lived mutex over an in-memory data structure inside the database process: a buffer-pool page, a B+ tree node, a slot in the lock table, an entry in a hash bucket. Held for one operation, released immediately, not associated with any transaction. PostgreSQL calls them LWLocks (light-weight locks) plus spinlocks underneath. InnoDB calls them rw_locks plus mutexes. The names differ; the role is the same.

Latches matter because the database is not allowed to corrupt itself even when there is no concurrent transaction in flight. A single `SELECT` reads a page from the buffer pool. Concurrently, the background writer evicts a different page from the same buffer-pool slot. Concurrently, a checkpoint flushes still other pages to disk. All three threads touch shared memory. Without a latch on each page slot, two of them will read torn bytes or write over each other's updates.

### 3.1 Two modes, one rule

The standard set is just two modes:

| Mode | Purpose |
|---|---|
| **S-latch** (shared) | Reader holds; multiple readers can hold simultaneously. Blocks X-latch acquisition. |
| **X-latch** (exclusive) | Writer holds; nobody else can hold either mode. |

Some engines add an upgrade mode (acquire as S, promote to X without releasing) to avoid a "release-and-reacquire" race, but it is not universal.

### 3.2 The classic problem: walking a B+ tree while it is being modified

A reader descends a B+ tree from root to leaf. While it is at a branch, a concurrent writer splits the leaf the reader is heading toward. Without protection, the reader follows a stale child pointer into a page that is being rewritten.

The textbook fix is **latch coupling** (also called crab-walking). Acquire the child latch *before* releasing the parent. Hold both for one moment, just long enough that no concurrent writer can split the child without first taking out the parent's latch and finding the reader still there:

![Latch coupling on a B+ tree descent](./assets/concurrency-control/02-latch-coupling.svg)

Three steps. Step 1: reader S-latches the root. Step 2: reader S-latches the chosen branch, *then* releases the root. Step 3: reader S-latches the leaf, releases the branch, reads the row, releases the leaf. At any instant the reader holds exactly one latch. Total hold time across the descent: microseconds, even on a deep tree.

Readers acquire S-latches; writers (insert/split) acquire X-latches. Because S and X are incompatible, a split blocks until the reader is past, and a reader blocks until the split finishes. No torn reads, no orphaned descents.

### 3.3 Latches versus locks (the confusion every junior engineer hits)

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

### 3.4 Why latch contention can still bottleneck you

Latches are nanoseconds when uncontended, but they live on shared cache lines. Two cores hammering the same buffer-pool root latch cause cache-line ping-pong that shows up as 30–40% of CPU spent in spinlocks. The classic offenders:

- **B+ tree root latch**: every descent touches it. Modern engines use lock-free root caching (atomic pointer swap) to avoid this.
- **Buffer-pool eviction**: a global LRU is single-latched. PostgreSQL partitions the buffer-pool clock into many slots to spread the contention.
- **Lock manager itself**: the lock-table hash buckets are latched. A few hot rows mean many transactions queueing on one bucket.

The escape hatch when latches become the limit is **lock-free** data structures: compare-and-swap, hazard pointers, epoch-based reclamation. Modern in-memory engines (Hekaton, SILO) lean on these heavily.

Latches keep one operation safe. The next layer keeps a whole *transaction* safe.

---

## 4. Two-Phase Locking: transactional safety in microseconds to seconds

A latch protects bytes for one CPU instruction's worth of time. A lock protects a logical resource (a row, a range of rows, a table) for the lifetime of a transaction. The protocol that says how to acquire and release these locks safely is **Two-Phase Locking (2PL)**.

The rule, in one sentence: **every transaction has a growing phase, in which it acquires locks but never releases any, and a shrinking phase, in which it releases locks but never acquires any**. The boundary between the two is the "lock point." Applied to every transaction, this single rule is enough to keep the precedence graph from §1 acyclic, and therefore to make every legal schedule serializable. 2PL is the most common way to guarantee that property; the rest of this section is the machinery that makes it practical.

### 4.1 The three variants you actually see

Three variants of 2PL exist in textbooks. Production engines basically use one of them.

![2PL phases: basic, strict, conservative](./assets/concurrency-control/03-2pl-phases.svg)

- **Basic 2PL**. Locks released in the shrinking phase as soon as they are no longer needed. Correct, but suffers from *cascading aborts*: if T1 releases a lock on row R and aborts later, every T2 that read T1's uncommitted write must also abort. Nobody uses pure basic 2PL.
- **Strict 2PL**. All X-locks held until COMMIT (S-locks may be released earlier in some implementations). Eliminates cascading aborts entirely, because nobody can read uncommitted writes — it produces the *strict* schedules from §1.2. **This is what PostgreSQL, InnoDB, SQL Server, Oracle all use in practice.**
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

### 4.2 Lock modes: more than just shared and exclusive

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

### 4.3 Granularity and predicate locks

Locks can sit at row, page, or table level. The trade-off is the usual one:

- **Row locks**: maximum concurrency, maximum lock-table memory (one entry per locked row), high lock-manager overhead.
- **Page locks**: a write blocks unrelated rows on the same page. Cheap and rare in modern OLTP.
- **Table locks**: trivial overhead, terrible concurrency. Used for DDL (`ALTER TABLE`).

Most engines auto-escalate: hold too many row locks on the same table and the lock manager promotes to a table lock. SQL Server escalates around 5000 row locks per object. PostgreSQL does not escalate; it can lock millions of rows individually.

A subtler problem is the **phantom** from the §1 catalogue. A `SELECT * FROM users WHERE age BETWEEN 30 AND 40` returns rows that exist *now*. If that query, run twice in one transaction, must return the same rows, then no concurrent transaction may insert a new row matching the predicate in between. Row locks cannot prevent this because the row does not exist yet to be locked:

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

### 4.4 Deadlock: definition, detection, prevention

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

### 4.5 Why 2PL alone is not enough for production

2PL serializes transactions correctly, but it pays for that correctness in contention. Every reader needs an S-lock; every writer needs an X-lock; S and X conflict; a hot row becomes a queue. Tail latency on the hot row collapses to the speed of the slowest writer. This is exactly the pathology that motivated the third layer.

---

## 5. MVCC: snapshot reads without blocking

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

Reader A never waited and never took a lock; it simply kept reading the old row version that was current when its snapshot was taken. Under `READ COMMITTED` (PostgreSQL's default) each *statement* takes a fresh snapshot, so the second `SELECT` would have returned 2000 — the same MVCC machinery, a different snapshot lifetime. That dial is the subject of §6.

### 5.1 Why each version stores xmin and xmax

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

### 5.2 Three places to keep the old version

The visibility predicate is universal. What differs between engines is *where they store the old versions*. There are three answers in production.

![Three storage strategies: PG-MVCC writes new tuples; InnoDB ships old images to undo](./assets/concurrency-control/07-three-storage-strategies.svg)

- **PostgreSQL** never overwrites. Every `UPDATE` inserts a new tuple in the heap with `xmin = my_txid`, edits the old tuple's `xmax` to `my_txid` in place, and sets a `t_ctid` pointer from old to new. Three versions of row 42 mean three tuples in the heap, all reachable via the index. Dead versions stay until `VACUUM` reclaims them.
- **InnoDB and Oracle** overwrite the row in place but copy the old image to a separate **undo log** before doing so. The current row carries a `DB_ROLL_PTR` back into the undo chain. SQL Server does the same with a **tempdb version store** when RCSI is on. A reader at an older snapshot walks the undo chain backward until it finds a visible image.
- **RocksDB and Cassandra** never overwrite anything (LSM design). Every write is a new entry tagged with a monotonically increasing **sequence number**. A reader at snapshot `S` scans the memtable and SSTables, finds all entries for the key, and returns the one with the largest sequence number `≤ S`. A tombstone with the largest qualifying seq number means "deleted." CockroachDB and Spanner generalize this to `(user_key, hlc_timestamp)` keys, with HLC giving distributed snapshot semantics.

### 5.3 Indexes route, headers judge

The connection between MVCC and the rest of the engine is one sentence:

> Indexes find candidate tuple versions. Tuple headers decide whether a transaction can see that version.

An index entry is a pointer. It says "row id=42 may live at `(page, slot)`." It does not say "this version is visible to your snapshot." The visibility check happens *after* the executor visits the candidate, by reading the tuple header at the target.

![Reader follows index pointers, then runs visibility per tuple](./assets/concurrency-control/09-index-router-header-judge.svg)

This is also where covering indexes get tricky in PostgreSQL. A covering index can carry the *returned column values* in its leaves (`INCLUDE`), but it does not carry per-version visibility state for every concurrent transaction. PostgreSQL closes that gap with a **visibility map**, one bit per heap page meaning "every tuple here is visible to everyone." Index-only scans are only truly heap-free when the page bit is set, and the bit is maintained by `VACUUM`. The chain "write-heavy table → vacuum behind → bit unset → index-only scan degrades to heap fetches" is the canonical PostgreSQL performance mystery.

### 5.4 The cost: old versions must be stored, then cleaned up

MVCC trades storage and a cleanup process for non-blocking reads and writes. Every engine pays for that in a different way:

| Symptom | Engine | Underlying cost |
|---|---|---|
| Table grows 2–5× live size; seq scans slow | PostgreSQL | Heap bloat from dead tuples; autovacuum behind or a long transaction holds the horizon back. |
| Undo tablespace grows unbounded | InnoDB | Long reader prevents undo purge. |
| `ORA-01555 snapshot too old` | Oracle | Undo was reclaimed before the long reader was done. The mirror failure of the above. |
| `tempdb` runs out of space | SQL Server | Version store growth under RCSI. |
| Compaction backlog grows | RocksDB | Tombstones and superseded versions cannot be dropped because a snapshot is held open. |

The universal pathology: **long-running transactions hold the visibility horizon back; nothing below the horizon can be reclaimed**. Same problem in every engine, different name (vacuum lag, undo bloat, version-store growth, compaction backlog). The operational fix is the same too: keep transactions short, or run long ones on a replica with relaxed retention.

MVCC hands you a snapshot; 2PL hands you locks. How much of the §1 anomaly catalogue you actually pay to prevent is not fixed by the engine — it's a dial you set per transaction. That dial is the isolation level.

---

## 6. Isolation levels: the dial on top of the machinery

The last three sections gave you mechanisms — latches, locks, snapshots — and none of them is something you request by name in application code. What you write is `BEGIN ISOLATION LEVEL …`, and that one choice decides how aggressively the engine deploys those mechanisms on your behalf. **An isolation level is a contract about which anomalies from the §1 catalogue the engine promises you will never see**, and, implicitly, how much concurrency you are willing to surrender to get the promise.

The SQL standard defines four levels by exactly this — not by implementation, but by which anomalies each one still permits. Weakest to strongest:

- **READ UNCOMMITTED** — promises almost nothing. You may see dirty reads: data another transaction wrote and hasn't committed (and might roll back). Few MVCC engines bother to implement it as distinct from the next level, because reading the last *committed* version is no harder than reading an uncommitted one. PostgreSQL silently treats it as READ COMMITTED.
- **READ COMMITTED** — every statement sees only committed data, but each statement takes a *fresh* snapshot. No dirty reads. But read the same row twice and you can get two answers (a non-repeatable read), because a writer committed in between. This is the default in PostgreSQL, Oracle, and SQL Server: cheap, and good enough for most code.
- **REPEATABLE READ** — one snapshot for the whole transaction. Read a row twice, get the same answer, no matter who commits. Non-repeatable reads gone. Whether phantoms are also gone depends on the engine — which is where the standard turns slippery (next).
- **SERIALIZABLE** — the result is guaranteed equivalent to running the transactions one at a time. Every anomaly in the catalogue, prevented. You pay in aborts or blocking.

As a matrix — ✗ means "can still happen at this level," ✓ means "prevented":

| Anomaly | READ UNCOMMITTED | READ COMMITTED | REPEATABLE READ (ANSI) | SNAPSHOT (SI) | SERIALIZABLE |
|---|:---:|:---:|:---:|:---:|:---:|
| Dirty read | ✗ | ✓ | ✓ | ✓ | ✓ |
| Non-repeatable read | ✗ | ✗ | ✓ | ✓ | ✓ |
| Phantom | ✗ | ✗ | ✗ | ✓ | ✓ |
| Lost update | ✗ | ✗ | ✓ | ✓ | ✓ |
| Write skew | ✗ | ✗ | ✗ | ✗ | ✓ |

That SNAPSHOT column is not in the SQL standard, and its absence is the whole story of the next part.

### 6.1 Snapshot isolation, the level the standard forgot

When SQL-92 wrote down its four levels, it defined them with three anomalies: dirty read, non-repeatable read, phantom. In 1995, Berenson, Bernstein, Gray and co-authors published *A Critique of ANSI SQL Isolation Levels* and showed the definitions were broken in a specific way. There is a real, widely shipped isolation level that prevents all three ANSI anomalies and yet is **not** serializable. They named it **Snapshot Isolation (SI)**, and it is exactly the MVCC behavior from §5: your transaction reads from one consistent snapshot taken at its start, and at commit the engine checks only that no one else wrote a row *you* wrote — *first-committer-wins*.

SI prevents dirty reads (you read committed data), non-repeatable reads (your snapshot is frozen), and even phantoms (a row inserted after your snapshot simply isn't in it). By the ANSI table it looks like SERIALIZABLE. But it permits one anomaly the ANSI table never named: **write skew**.

This is not academic, because of a naming accident: most engines' "REPEATABLE READ" is really Snapshot Isolation, and Oracle's "SERIALIZABLE" is *also* only Snapshot Isolation. PostgreSQL's REPEATABLE READ is SI — and, unlike the ANSI definition, it does prevent phantoms. The same two words name materially different guarantees depending on whose database you are holding.

### 6.2 Write skew, the anomaly snapshots cannot see

Write skew is the anomaly that makes "just use snapshots" insufficient. Two transactions read an overlapping set of rows, each decides its own write is safe *based on what it read*, and each writes a **different** row. Neither overwrites the other, so first-committer-wins finds nothing to reject — but together they break an invariant that held for each of them alone.

The textbook case is an on-call schedule with one rule: *at least one doctor must be on call at all times.* Two are on call. Each independently decides to take themselves off.

```
-- invariant: COUNT(*) WHERE on_call = true  must stay >= 1.
-- Start state: Alice and Bob are both on call.

-- T1: Alice goes off call                    -- T2: Bob goes off call
BEGIN ISOLATION LEVEL REPEATABLE READ;        BEGIN ISOLATION LEVEL REPEATABLE READ;
--   (PostgreSQL REPEATABLE READ == SI)       --   (same)

SELECT count(*) FROM doctors WHERE on_call;   SELECT count(*) FROM doctors WHERE on_call;
--   => 2, so it's safe for Alice to leave    --   => 2, so it's safe for Bob to leave

UPDATE doctors SET on_call = false            UPDATE doctors SET on_call = false
  WHERE name = 'Alice';                         WHERE name = 'Bob';

COMMIT;   -- writes row 'Alice'               COMMIT;   -- writes row 'Bob'
-- The two UPDATEs touch DIFFERENT rows, so first-committer-wins sees no conflict.
-- Both commit. Now zero doctors are on call. The invariant is broken.
```

Each transaction read the count as 2 from its own frozen snapshot and never saw the other's write, because under SI neither write is visible to the other. The rows written do not overlap, so there is no write-write conflict to catch. The invariant spanned *two rows*, and SI only validates the rows you personally wrote.

The fix is genuine SERIALIZABLE. PostgreSQL's SERIALIZABLE (Serializable Snapshot Isolation, §8) tracks the read-write dependencies at runtime and aborts one of these transactions with `ERROR: could not serialize access due to read/write dependencies among transactions`. On a 2PL engine the same correctness comes from the *reads* taking range or predicate locks, so the two transactions genuinely conflict instead of passing in the night. Either way, the lesson is the one Berenson published: a snapshot is not serializability, and write skew is exactly the gap between them.

### 6.3 What the level is actually called where you work

The level you ask for and the guarantee you get are related by a table you have to memorize per engine, because the words lie:

| Engine | Default level | "REPEATABLE READ" really means | Strongest level | How it enforces the strongest |
|---|---|---|---|---|
| PostgreSQL | READ COMMITTED | Snapshot Isolation (also blocks phantoms) | SERIALIZABLE | SSI — runtime read/write dependency tracking |
| InnoDB (MySQL) | REPEATABLE READ | SI + next-key locks (most phantoms blocked) | SERIALIZABLE | 2PL — S-locks on reads plus gap locks |
| Oracle | READ COMMITTED | (no true RR offered) | SERIALIZABLE = Snapshot Isolation | snapshot + first-committer-wins — **write skew still possible** |
| SQL Server | READ COMMITTED | locking RR (S-locks held to commit) | SERIALIZABLE | 2PL + key-range locks; or opt-in SNAPSHOT (SI) |

Two traps worth burning in. First, Oracle's SERIALIZABLE is Snapshot Isolation, so it permits write skew — code that needs a true serial guarantee on Oracle has to take explicit `SELECT … FOR UPDATE` locks to manufacture the missing conflict. Second, InnoDB reaches REPEATABLE READ with *locks*, not pure snapshots, which is why its locking reads take the gap locks that produced the deadlocks back in §4.3 — that is the price of blocking phantoms the 2PL way.

### 6.4 The locks you take by hand

Isolation levels are the blunt instrument: they govern every statement in the transaction. Often you want to escalate exactly one read. The tools:

- **`SELECT … FOR UPDATE`** — take the X-lock now, on the rows you are about to modify, even though a plain MVCC `SELECT` would take none. This is the standard cure for **lost update** at READ COMMITTED: lock the row, read it, compute, write, commit. We used it in §4.2; its whole job is to create a write-write conflict the snapshot wouldn't have, so a competing transaction blocks instead of silently clobbering.
- **`FOR UPDATE SKIP LOCKED`** — take the lock if you can, and silently skip rows someone else already locked. This is how you build a job queue on a plain SQL table: a hundred workers each run the query below and each grabs a *different* unlocked job, with no external coordination. Without `SKIP LOCKED` they would all queue behind the same first row.

  ```sql
  -- one worker claiming the next available job, concurrently with 99 others
  SELECT id FROM jobs
  WHERE  status = 'pending'
  ORDER  BY created_at
  FOR UPDATE SKIP LOCKED      -- skip rows another worker already holds
  LIMIT  1;
  ```

- **`FOR UPDATE NOWAIT`** — do not wait at all; if the row is locked, fail immediately instead of blocking. For when "someone else is working on this, try later" beats a stalled request.
- **`lock_timeout` (PostgreSQL) / `innodb_lock_wait_timeout` (InnoDB)** — the backstop: cap how long any lock wait may last before the statement gives up. Turns an indefinite stall into a fast, retryable error, which is almost always what an online system wants.

These are the knobs you actually reach for in production, and they all do one thing: locally override the snapshot-by-default behavior to manufacture a conflict — or refuse to wait for one — right where your invariant lives.

An isolation level, then, is a promise; `FOR UPDATE` and friends are manual overrides on that promise. Neither is a mechanism. The mechanisms that *keep* them are the three layers this note has spent its length on, and the cleanest way to see that is to watch a single `UPDATE` pass through all three at once.

---

## 7. How real engines compose the three layers

The three mechanisms are not alternatives. Every production engine uses all three at once, each holding up a different part of the isolation contract from §6:

![PostgreSQL, InnoDB, Spanner: same three layers, different choices](./assets/concurrency-control/10-engine-composition.svg)

A trace of one `UPDATE users SET email='b@x.com' WHERE id=42` in PostgreSQL (at the default READ COMMITTED) touches all three:

1. **Latch layer**. The executor opens the `users_pkey` index. Walks the B+ tree from root to leaf with LWLock coupling: S-latch root, S-latch branch, release root, S-latch leaf, release branch. Reads the TID of the heap tuple. Total latch time: microseconds.
2. **Lock layer**. Acquires an X lock on the row (`tuple` lock in PG terminology). If another writer holds it, this transaction enters `pg_stat_activity` with `wait_event_type='Lock'`. Deadlock detector runs every second; if a cycle forms, this transaction may be the victim.
3. **MVCC layer**. Inserts a new heap tuple with `xmin = my_txid` and the new email. Marks the old tuple's `xmax = my_txid`. Sets `t_ctid` from old to new. Concurrent readers with older snapshots continue to see the old version; they never noticed the X lock because they never tried to acquire one (MVCC reads do not lock).

Substitute InnoDB and the trace differs in the details: the lock layer also takes a next-key lock on the index gap to prevent phantom inserts (the cost of its locking REPEATABLE READ); the MVCC layer writes the old image to the undo log instead of leaving it in the heap; the latch layer uses `rw_lock_t` instead of LWLock. Substitute Spanner and a fourth concern enters: the lock layer uses wound-wait across nodes, and the MVCC layer keys versions by HLC timestamp instead of transaction id, with TrueTime commit-wait ensuring external consistency.

The skill is not memorizing which engine does what. The skill is recognizing that any concurrency anomaly you see is a failure at one specific layer, and the fix lives at that layer. A torn page is a latch bug. A non-repeatable read is a lock-mode bug or an isolation-level mismatch. A "vacuum is behind" pager is an MVCC cleanup problem. A write skew that survived "SERIALIZABLE" means you were really on Snapshot Isolation. Knowing which layer owns the symptom is half the debugging.

These three mechanisms won the OLTP design debate. A few contenders did not — worth naming so you know the whole map.

---

## 8. Adjacent techniques worth naming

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
- **Serializable Snapshot Isolation (SSI)**. MVCC plus a runtime dependency graph that detects dangerous read-write cycles and aborts one transaction. PostgreSQL `SERIALIZABLE` since 9.1, and the thing that closes the write-skew gap from §6.2. Cheaper than full predicate locking, conservative (some aborts are false positives).
- **Timestamp Ordering (T/O)**. Every operation gets a timestamp; an operation that would execute "out of order" relative to an existing read or write timestamp aborts. Used as a building block in distributed systems (Spanner's commit-wait, CockroachDB's HLC ordering).
- **Deterministic execution**. Pre-decide a global order; execute every transaction in that order without conflicts. Calvin, FaunaDB, VoltDB (single-thread per partition). Sidesteps locks entirely, at the cost of needing all reads/writes known up front.

The thing to internalize: most engines layer mechanisms. PostgreSQL is MVCC for reads + Strict 2PL row locks for writes + LWLocks for memory + optional SSI for `SERIALIZABLE`. "MVCC database" is a useful shorthand but a misleading description of what is actually running.

That is the whole landscape. The rest is the one-glance version, for revision and interviews.

---

## 9. Cheat sheet and interview drills

### Layer cheat sheet

| Layer | Held for | Protects | Granularity | Failure mode |
|---|---|---|---|---|
| **Latch** | nanoseconds (one operation) | in-memory pages, slots, table entries | page, cache line | torn read, segfault |
| **Lock (2PL)** | microseconds to seconds (one transaction) | logical rows, ranges, tables | row, gap, table | deadlock, contention |
| **MVCC** | until no reader needs the version | snapshot-consistent reads | tuple version | bloat, stale visibility map |

### Isolation-level cheat sheet

| Level | New guarantee over the level below | Still allows | Typical implementation |
|---|---|---|---|
| READ UNCOMMITTED | (baseline) | dirty reads | rarely distinct in MVCC engines |
| READ COMMITTED | no dirty reads | non-repeatable read, phantom, lost update | fresh snapshot per statement |
| REPEATABLE READ / Snapshot | repeatable reads; SI also blocks phantoms + lost update | **write skew** | one snapshot per txn + first-committer-wins |
| SERIALIZABLE | full serializability — write skew gone | (nothing) | SSI (PG) or 2PL + range locks (InnoDB, SQL Server) |

### Engine quick-reference

| Engine | Latch primitive | Lock model | MVCC variant | Default / strongest isolation |
|---|---|---|---|---|
| PostgreSQL | LWLock + spinlock | Strict 2PL row locks + advisory locks; cycle detection | New heap version + xmin/xmax + VACUUM | READ COMMITTED / SERIALIZABLE (SSI) |
| InnoDB | rw_lock_t + mutex | Strict 2PL row + next-key gap locks; detection + 50 s timeout | In-place + undo log + purge | REPEATABLE READ / SERIALIZABLE |
| Oracle | latch + mutex | Strict 2PL row locks; cycle detection | In-place + UNDO tablespace | READ COMMITTED / SERIALIZABLE (= SI) |
| SQL Server | latch + spinlock | Strict 2PL row + key-range locks; detection | In-place + tempdb version store (RCSI) | READ COMMITTED / SERIALIZABLE |
| RocksDB | port::Mutex | row-level locks via OCC (TransactionDB) | Sequence-numbered SSTable entries | snapshot reads / SERIALIZABLE (OCC) |
| Spanner / CockroachDB | in-process latches + Paxos | Strict 2PL + wound-wait prevention | (key, HLC) KV + GC by TTL | SERIALIZABLE (only) |

### Interview drills

| Prompt | What they are testing | Crisp answer |
|---|---|---|
| "What's the difference between a latch and a lock?" | Layer separation. | Latch: in-memory mutex, nanoseconds, no deadlock detection. Lock: transactional, microseconds-to-seconds, deadlock-detected. Latches protect bytes; locks protect transactions. |
| "What does serializable actually mean?" | The correctness target. | The result is equivalent to *some* serial order of the transactions. Formally: the precedence graph of the schedule has no cycle. |
| "Why does PostgreSQL need 2PL if it has MVCC?" | Reads vs writes. | MVCC handles reads non-blockingly. Two writers to the same row still need mutual exclusion; that is what the row X-lock provides under strict 2PL. |
| "What is latch coupling?" | B+ tree concurrency. | Acquire the child latch before releasing the parent. Holds both for one instant. Prevents a concurrent split from moving the child out from under the reader. |
| "Why intention locks?" | Multi-granularity locking. | They let the engine table-lock without scanning every row. A table-level IX conflicts with a table-level X directly; without intention locks, the engine would have to check every individual row lock. |
| "Wait-die vs wound-wait?" | Deadlock prevention. | Both prioritize by transaction age. Wait-die: older waits, younger aborts. Wound-wait: older preempts (wounds) younger, younger waits. Used by Spanner and CockroachDB to avoid building a global wait-for graph. |
| "RC vs RR vs Snapshot — what changes?" | Isolation levels. | RC: fresh snapshot per statement (non-repeatable reads possible). RR: one snapshot per transaction (repeatable). Snapshot Isolation: RR that also blocks phantoms and lost updates but still permits write skew. |
| "What is write skew, and which level stops it?" | The SI gap. | Two txns read an overlapping set, each writes a different row, together breaking an invariant. First-committer-wins misses it because the writes don't overlap. Only true SERIALIZABLE (SSI, or 2PL with range locks) prevents it. |
| "Why isn't PostgreSQL's REPEATABLE READ the same as ANSI's?" | Naming traps. | PG's RR is Snapshot Isolation, which (unlike the ANSI definition) prevents phantoms. Oracle's SERIALIZABLE is also only SI, so it still allows write skew. |
| "InnoDB has weird deadlocks on inserts that don't overlap. Why?" | Gap / next-key locks. | InnoDB's next-key lock covers the gap before an index entry. Two inserts into the same gap take conflicting locks, even when the rows themselves do not overlap. |
| "Why does a long SELECT slow down INSERTs on the same table?" | MVCC cleanup. | The SELECT pins the visibility horizon. Dead tuples (PG) or undo records (InnoDB) cannot be reclaimed. Inserts are not slow because of the SELECT; they are slow because cleanup stopped. |
| "What is the visibility map?" | PG-specific MVCC + indexes. | A per-heap-page bit saying "every tuple on this page is visible to every transaction." It lets index-only scans skip the heap. Maintained by VACUUM. |
| "Heap or MVCC, which one is PostgreSQL?" | Axes confusion. | Both, and they are different axes. Heap is physical layout (unsorted pages with TIDs). MVCC is concurrency model (xmin/xmax per tuple). PG made both choices. |

### Glossary

| Term | Meaning |
|---|---|
| **Schedule** | The interleaving of several transactions' reads and writes that the engine actually executed. |
| **Serializability** | A schedule is serializable if its result equals some serial (one-at-a-time) order of the same transactions. Equivalent to: its precedence graph is acyclic. |
| **Precedence graph** | One node per transaction, one edge per conflict, pointing in the forced order. A cycle means not serializable. |
| **Recoverable / cascadeless / strict** | The recovery hierarchy: commit only after read-from txns commit / read only committed data / neither read nor overwrite uncommitted data. |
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
| **Isolation level** | The per-transaction contract for which anomalies the engine prevents (RC, RR, SI, SERIALIZABLE). |
| **Snapshot Isolation (SI)** | Read from one snapshot, commit if no one wrote your rows (first-committer-wins). Prevents the ANSI anomalies but allows write skew. |
| **Write skew** | Two transactions read an overlapping set and write different rows, jointly breaking an invariant. Only SERIALIZABLE prevents it. |
| **Lost update** | Two transactions read the same row and both write it; one write is overwritten. Cured by `FOR UPDATE` or RR+. |
| **xmin / xmax** | PostgreSQL's transaction ids in the tuple header (creator, deleter). |
| **DB_TRX_ID / DB_ROLL_PTR** | InnoDB's per-row transaction id and pointer into the undo log. |
| **VACUUM / Purge / Compaction** | Per-engine cleanup processes that reclaim old versions. |
| **HLC** | Hybrid Logical Clock; physical time plus a logical counter. Used by Spanner, CockroachDB. |

### Cross-links

- `database-storage-engines.md` §21–22 cover the on-disk mechanics of MVCC in PG and InnoDB (heap version chains, undo records, WAL interaction).
- `index-design.md` §7 covers the covering-index + visibility-map interaction from the query-planning side.
- `distributed-transactions.md` picks up where §7's Spanner aside stops: atomic commit (2PC), distributed snapshots across shards, and external consistency when the transaction spans machines.
