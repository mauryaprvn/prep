# Concurrency Control

A database is a million tiny races. Two transactions read the same row at the same nanosecond. A reader walks down a B+ tree while a writer splits the page underneath it. Two writers grab two rows in opposite order and wait on each other forever. The engine has to make every one of these come out right without making the common case feel slow.

Consider the most boring query you can write:

```sql
BEGIN;
SELECT email FROM users WHERE id = 42;
COMMIT;
```

One row, by primary key. It looks atomic, and as far as your application is concerned it is. Inside the engine it is anything but. To answer it, a thread walks an in-memory B+ tree from root to leaf while other threads are splitting and merging those same pages. It reads a row that another transaction may be halfway through rewriting. And it must return a value consistent with a single moment in this transaction's life, even though dozens of other transactions are committing while it runs.

That is three different races, at three different scales:

- A memory race, lasting nanoseconds: two CPU cores touching the same buffer-pool page.
- A transaction race, lasting microseconds to seconds: two transactions wanting to write the same row.
- A time race: deciding which of several versions of the row, each committed at a different instant, this query is entitled to see.

The engine has to win all three on every query without making the boring case feel slow, and the boring case is nearly all of them. The rest of this note is how. But before we can talk about winning a race, we need to be able to say precisely what it means to lose one.


## 1. What correct means, and the ways it breaks

Two transactions run at once. Their reads and writes interleave in some order the engine chose; that interleaving is a schedule. Most schedules are harmless. A few corrupt your data or expose states that could never exist in a world where transactions ran one at a time. Concurrency control is the machinery that admits the first kind and rejects the second, so the first thing it needs is a precise line between them.

The line is **serializability**. A schedule is serializable if it produces the same result as *some* execution in which the transactions ran one-at-a-time, start to finish, with no overlap. Not a specific order, any serial order will do. If running T1 and T2 concurrently leaves the database in a state that either "T1 then T2" or "T2 then T1" would also have produced, then from the outside nobody can tell the transactions overlapped, and the interleaving was safe. This is the gold standard precisely because it lets a programmer reason about one transaction at a time: write each as if it owned the database, and the engine promises the result will be as if it did.

### Conflicts and the precedence graph

The engine doesn't reason about final results directly. It reasons about conflicts. Two operations conflict when they touch the same item and at least one is a write. There are three shapes:

- **write-read (WR)**: T2 reads a row T1 wrote: the seed of a dirty read.
- **read-write (RW)**: T2 writes a row T1 already read: T1's read is now stale.
- **write-write (WW)**: T2 overwrites a row T1 wrote: one of the writes is at risk of vanishing.

Each conflict imposes an order. If T1 writes a row before T2 reads it, then in any equivalent serial schedule T1 has to come before T2: draw an arrow `T1 → T2`. Do that for every conflict across all live transactions and you get the **precedence graph**. The theorem the whole field rests on, Eswaran et al., 1976, is short: *a schedule is serializable if and only if its precedence graph has no cycle.* A cycle says "T1 must precede T2 and T2 must precede T1," which no serial order can satisfy, so no serial order is equivalent, so the schedule is an anomaly. Every mechanism in this note is, underneath, a different strategy for keeping that graph acyclic.

### Recoverability: the second axis

Serializability is about *order*. There is a second, independent axis about *abort*. Suppose T2 reads a value T1 wrote, then T1 aborts. T2 has now read something that officially never happened; if T2 has already committed, you cannot take it back, and the database is corrupt. Schedules form a hierarchy by how well they survive an abort:

- **Recoverable**: a transaction commits only after every transaction whose data it read has committed. The minimum bar.
- **Cascadeless**: transactions read only *committed* data, so one abort never drags others down with it (no cascading aborts).
- **Strict**: no transaction reads *or overwrites* uncommitted data. The strongest, and the cheapest to undo: rolling back is just restoring the before-image.

Strict 2PL, which the next sections build toward, earns its name by producing strict schedules. Hold that thought; it's why production engines settled on it.

### The anomaly catalogue

Put the two axes together and you can name every classic failure. The rest of this note keeps pointing back here, so the whole catalogue lives in one table:

| Anomaly | What happens | Axis it violates |
|---|---|---|
| Dirty write | T2 overwrites a row T1 wrote but hasn't committed; now neither transaction's invariant holds. | recoverability |
| Dirty read | T2 reads a row T1 wrote but hasn't committed; T1 then aborts, so T2 read a ghost. | recoverability |
| Lost update | T1 and T2 both read `x`, both write a value derived from it; one update silently overwrites the other. | serializability (WW) |
| Non-repeatable read | T1 reads a row, T2 commits a change to it, T1 reads it again and gets a different value. | serializability (RW) |
| Phantom | T1 runs the same `WHERE` twice; the second run returns extra rows because T2 inserted some in between. | serializability (RW on a predicate) |
| Read skew | T1 reads `x`, then `y`; T2 modifies both between the reads; T1's two reads belong to different moments and break a cross-row invariant. | serializability |
| Write skew | T1 and T2 each read an overlapping set and each write a *different* row; both commit; together they break an invariant neither broke alone. | serializability |

The first two are recoverability failures, fixed by never exposing uncommitted data. The rest are serializability failures, fixed by keeping the precedence graph acyclic. Note the distinctions people tend to blur: a non-repeatable read is about a row that *changed*; a phantom is about a row that *appeared*; write skew is about two rows that individually looked fine. Different cells, caught by different mechanisms, which is exactly why one mechanism isn't enough.

We now have the target (serializable, strict) and a catalogue of what missing it looks like. The uncomfortable fact is that enforcing the target with a single mechanism is too slow to ship. Real engines reach it with three mechanisms at three scales. The same three scales as the three races we opened with.


## 2. Three mechanisms at three scales

Three scales of race, three mechanisms, each built for one scale and nearly useless at the others:

![Three layers: latches, locks, and MVCC, with their scopes and costs](./assets/concurrency-control/01-three-layers.svg)

- A **latch** is held for nanoseconds while a single CPU touches a single in-memory page. It exists because the OS will preempt a thread mid-instruction, and another thread on another core will read garbage if there is no mutual exclusion. Latches are not transactional and have no deadlock detection; the engine simply orders its acquisitions correctly.
- A **lock** is held for microseconds to seconds across many operations of one transaction. It exists because two transactions writing the same row must not interleave. Locks are transactional, support deadlock detection, and come in a richer set of modes than latches.
- **MVCC** is the version-keeping scheme that lets a reader sidestep the lock entirely by reading the *old* version of the row while the writer creates a new one. MVCC sits on top of the other two; it does not replace them.

They are not interchangeable, and confusing them produces wrong fixes: you cannot solve a lock-contention problem by tuning latches, and you cannot solve heap bloat by adding locks. The rest of this note takes them one at a time, deepest first, starting with the layer that runs in nanoseconds and protects raw bytes.


## 3. Latches: memory safety in nanoseconds

A latch is a mutex. Specifically, it is a short-lived mutex over an in-memory data structure inside the database process: a buffer-pool page, a B+ tree node, a slot in the lock table, an entry in a hash bucket. Held for one operation, released immediately, not associated with any transaction. PostgreSQL calls them LWLocks (light-weight locks) plus spinlocks underneath. InnoDB calls them rw_locks plus mutexes. The names differ; the role is the same.

Latches matter because the database is not allowed to corrupt itself even when there is no concurrent transaction in flight. A single `SELECT` reads a page from the buffer pool. Concurrently, the background writer evicts a different page from the same buffer pool slot. Concurrently, a checkpoint flushes still other pages to disk. All three threads touch shared memory. Without a latch on each page slot, two of them will read torn bytes or write over each other's updates.

### Two modes, one rule

The standard set is just two modes:

| Mode | Purpose |
|---|---|
| S-latch (shared) | Reader holds; multiple readers can hold simultaneously. Blocks X-latch acquisition. |
| X-latch (exclusive) | Writer holds; nobody else can hold either mode. |

Some engines add an upgrade mode (acquire as S, promote to X without releasing) to avoid a "release-and-reacquire" race, but it is not universal.

### The classic problem: walking a B+ tree while it is being modified

A reader descends a B+ tree from root to leaf. While it is at a branch, a concurrent writer splits the leaf the reader is heading toward. Without protection, the reader follows a stale child pointer into a page that is being rewritten.

The textbook fix is latch coupling (also called crab-walking). Acquire the child latch *before* releasing the parent. Hold both for one moment, just long enough that no concurrent writer can split the child without first taking out the parent's latch and finding the reader still there:

![Latch coupling on a B+ tree descent](./assets/concurrency-control/02-latch-coupling.svg)

Three steps. Step 1: reader S-latches the root. Step 2: reader S-latches the chosen branch, *then* releases the root. Step 3: reader S-latches the leaf, releases the branch, reads the row, releases the leaf. At any instant the reader holds exactly one latch. Total hold time across the descent: microseconds, even on a deep tree.

Readers acquire S-latches; writers (insert/split) acquire X-latches. Because S and X are incompatible, a split blocks until the reader is past, and a reader blocks until the split finishes. No torn reads, no orphaned descents.

### Latches versus locks (the confusion every junior engineer hits)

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

### Why latch contention can still bottleneck you

Latches are nanoseconds when uncontended, but they live on shared cache lines. Two cores hammering the same buffer-pool root latch cause cache-line ping-pong that shows up as 30–40% of CPU spent in spinlocks. The classic offenders:

- B+ tree root latch: every descent touches it. Modern engines use lock-free root caching (atomic pointer swap) to avoid this.
- **Buffer-pool eviction**: a global LRU is single-latched. PostgreSQL partitions the buffer-pool clock into many slots to spread the contention.
- **Lock manager itself**: the lock-table hash buckets are latched. A few hot rows mean many transactions queueing on one bucket.

The escape hatch when latches become the limit is lock-free data structures: compare-and-swap, hazard pointers, epoch-based reclamation. Modern in-memory engines (Hekaton, SILO) lean on these heavily.

### Latches and the CPU: where the nanoseconds actually go

The "nanoseconds" figure assumes the cache line the latch lives on is already sitting in the acquiring core's L1. Under contention it isn't, and the gap between those two cases is the difference between a latch that disappears and a latch that dominates your profile. To reason about latch contention you have to drop one level, into the cache-coherence hardware.

A latch is, physically, a word in memory that cores mutate with atomic instructions (`LOCK XCHG`, `LOCK CMPXCHG` on x86). The hardware keeps those mutations coherent with the **MESI** protocol: every cache line is, in each core's cache, in one of four states, Modified, Exclusive, Shared, Invalid. When core A writes the latch word it must hold the line Modified, which forces every other core's copy to Invalid. When core B then touches the same word it takes a coherence miss, drags the line across the interconnect, and invalidates A in turn. Two cores fighting over one latch word bounce that line back and forth, cache-line bouncing, and each bounce costs tens to low-hundreds of nanoseconds, an order of magnitude more than the uncontended latch. That is the real shape of the "30–40% in spinlocks" from §3.4: not the lock logic, the coherence traffic.

Three consequences worth carrying:

- This is why spinlocks exist. If the expected wait is shorter than a context switch (a few hundred ns), spinning on the atomic, retrying the CAS in a tight loop, is cheaper than sleeping and being rescheduled. That is exactly the regime a latch lives in, which is why engines *spin* on latches and *block* on locks. Spin too long, though, and every retry is another bounce: spinning is cheap only because the critical section is.
- **False sharing.** Coherence is per-line (64 bytes), not per-word. Two unrelated latches that happen to land on the same cache line bounce as if they were one latch. Engines pad hot latches to their own line to prevent it; if you ever see two logically independent counters contending, suspect false sharing before you suspect logic.
- **NUMA.** On a multi-socket box the latch's home memory hangs off one socket. A core on the *other* socket pays a cross-socket hop on every bounce. This is why buffer-pool and lock-table partitioning is often NUMA-aware: keep a hot structure's coherence traffic on the socket that owns its memory.

This is also the ceiling that motivates lock-free structures: if there is no shared word to bounce, there is no bounce. Instead of one latch guarding a tree node, a lock-free design lets readers proceed with no latch and writers publish changes with a single atomic CAS. The research lineage is worth knowing by name, because interviewers reach for it: the Bw-Tree (delta records over a mapping table, used in Microsoft's Hekaton), BzTree (persistent-memory, built on a multi-word CAS), Masstree and ART (cache-conscious trie/tree hybrids), and SILO (an OCC engine that keeps the read path free of shared-memory writes entirely). None has displaced the latched B+ tree in mainstream disk engines, but every one of them is a direct answer to cache-line bouncing. The place latch contention ultimately bottoms out.

Latches keep one operation safe. The next layer keeps a whole *transaction* safe.


## 4. Two-Phase Locking: transactional safety in microseconds to seconds

A latch protects bytes for one CPU instruction's worth of time. A lock protects a logical resource (a row, a range of rows, a table) for the lifetime of a transaction. The protocol that says how to acquire and release these locks safely is Two-Phase Locking (2PL).

The rule, in one sentence: every transaction has a growing phase, in which it acquires locks but never releases any, and a shrinking phase, in which it releases locks but never acquires any. The boundary between the two is the "lock point." Applied to every transaction, this single rule is enough to keep the precedence graph from §1 acyclic, and therefore to make every legal schedule serializable. 2PL is the most common way to guarantee that property; the rest of this section is the machinery that makes it practical.

### The three variants you actually see

Three variants of 2PL exist in textbooks. Production engines basically use one of them.

![2PL phases: basic, strict, conservative](./assets/concurrency-control/03-2pl-phases.svg)

- **Basic 2PL**. Locks released in the shrinking phase as soon as they are no longer needed. Correct, but suffers from *cascading aborts*: if T1 releases a lock on row R and aborts later, every T2 that read T1's uncommitted write must also abort. Nobody uses pure basic 2PL.
- **Strict 2PL**. All X-locks held until COMMIT (S-locks may be released earlier in some implementations). Eliminates cascading aborts entirely, because nobody can read uncommitted writes: it produces the *strict* schedules from §1.2. This is what PostgreSQL, InnoDB, SQL Server, Oracle all use in practice.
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

### Lock modes: more than just shared and exclusive

Locks at the row level are S (shared, for reads) and X (exclusive, for writes). The complication starts when the engine wants to lock at multiple granularities at once, say "I am about to update many rows in this table, so lock the table loosely while I lock specific rows tightly." For that, locks need intention modes:

| Mode | Means |
|---|---|
| S (shared) | I am reading the resource. |
| X (exclusive) | I am writing the resource; nobody else may even read it. |
| IS (intent shared) | I plan to take S locks on children of this node. |
| IX (intent exclusive) | I plan to take X locks on children of this node. |
| SIX | I am reading the whole resource (S) and plan to write some children (IX). |

The compatibility matrix (does mode in column conflict with mode in row?):

|       | IS  | IX  | S   | SIX | X  |
|-------|-----|-----|-----|-----|----|
| IS  | ✓   | ✓   | ✓   | ✓   | ✗  |
| IX  | ✓   | ✓   | ✗   | ✗   | ✗  |
| S   | ✓   | ✗   | ✓   | ✗   | ✗  |
| SIX | ✓   | ✗   | ✗   | ✗   | ✗  |
| X   | ✗   | ✗   | ✗   | ✗   | ✗  |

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

### Granularity, predicate locks, and which index you touch

Locks can sit at row, page, or table level. The trade-off is the usual one:

- **Row locks**: maximum concurrency, maximum lock-table memory (one entry per locked row), high lock-manager overhead.
- **Page locks**: a write blocks unrelated rows on the same page. Cheap and rare in modern OLTP.
- **Table locks**: trivial overhead, terrible concurrency. Used for DDL (`ALTER TABLE`).

Most engines auto-escalate: hold too many row locks on the same table and the lock manager promotes to a table lock. SQL Server escalates around 5000 row locks per object. PostgreSQL does not escalate; it can lock millions of rows individually.

A subtler problem is the phantom from the §1 catalogue. A `SELECT * FROM users WHERE age BETWEEN 30 AND 40` returns rows that exist *now*. If that query, run twice in one transaction, must return the same rows, then no concurrent transaction may insert a new row matching the predicate in between. Row locks cannot prevent this because the row does not exist yet to be locked:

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

The row-level X-locks T1 might hold cover the 5 rows it saw, but they cannot cover a row that did not exist when T1 read. The fix is predicate locks or their practical approximation:

- **Predicate locks**: lock the search condition. Theoretically clean, expensive to implement.
- **Gap locks**: lock the index *gaps* between existing keys. InnoDB does this with next-key locks (gap + the next index entry, taken together).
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
--                          DEADLOCK: ERROR 1213, InnoDB aborts one transaction
```

Neither row overlaps, `30` and `40` are distinct keys, yet both inserts target the same index gap `(20, 50]`, and the gap locks they each hold block the other's insert-intention lock. InnoDB's deadlock detector picks a victim and returns `ERROR 1213 (40001): Deadlock found`. The lesson: under InnoDB's default `REPEATABLE READ`, locking reads (`FOR UPDATE`/`FOR SHARE`) lock *ranges*, not just rows, and ranges collide far more often than rows do.

One more InnoDB-specific wrinkle, because it explains a whole class of deadlocks that *look* impossible: which index you touch decides which locks you take. InnoDB stores the row itself in the clustered index (keyed by primary key), and every secondary-index entry stores the primary key, not a heap pointer. So a lookup by a secondary key takes locks in *two* indexes:

- `WHERE id = 5` (primary key) → locks one record in the clustered index. Clean.
- `WHERE email = 'a@b.com'` (secondary key) → locks the matching secondary-index record and then the clustered-index record it points to: two locks, two indexes, in that order.
- A range scan on a secondary index takes next-key locks on the *secondary* index, gaps included.

Two transactions that modify the same rows through *different* indexes, one by `id`, one by `email`, can therefore grab the same two clustered-index locks in opposite orders and deadlock, even though neither statement mentions the other's column. The cure is the same lock-ordering discipline as §4.4, but you can only apply it once you know a secondary-key write quietly takes a clustered-index lock underneath.

### Deadlock: definition, detection, prevention

Two transactions hold locks each wants. Neither can progress. That is a deadlock, and it is structurally a cycle in the wait-for graph:

![Deadlock: cycle in wait-for graph, with detection and prevention strategies](./assets/concurrency-control/04-deadlock.svg)

The textbook trigger is two transactions grabbing the same two rows in opposite order. The money-transfer bug that ships in real code:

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

The fix is not a database setting, it's acquire locks in a consistent order. If both transactions always touch the lower `id` first, the cycle cannot form: whoever grabs row 1 wins, the other waits cleanly for row 1 and never holds row 2 ahead of it. This is conservative-2PL-by-convention applied at the application layer.

Two strategies live in the field:

- **Detection.** Build the wait-for graph at runtime. Scan it for cycles every N milliseconds (PostgreSQL: 1 s). On finding one, pick a victim (usually the transaction with the least work done) and abort it. The aborted transaction retries from the client.
- **Prevention.** Make cycles impossible at acquisition time. The two classic schemes both use transaction *age* as priority:
  - **Wait-die**: if T_old wants a lock T_young holds, T_old waits. If T_young wants a lock T_old holds, T_young dies (aborts and retries). Younger transactions never block older ones, so cycles cannot form.
  - **Wound-wait**: if T_old wants a lock T_young holds, T_old wounds T_young (preempts the lock; T_young is aborted). If T_young wants a lock T_old holds, T_young waits.

Detection is what relational engines use because it makes the common (no-deadlock) case fast. Prevention is what distributed systems prefer, because building a global wait-for graph across nodes is expensive. Spanner and CockroachDB use wound-wait. InnoDB layers both: detection plus a 50-second `innodb_lock_wait_timeout` backstop.

### Inside the lock manager

Modes, granularity, and deadlock detection all have to live in a concrete data structure, and that structure is itself a contention point worth picturing. A lock manager is a hash table keyed by the locked object's identity (database, relation, page, tuple). Each bucket holds the locks for whatever objects hash there:

```
lock table  (hash on object id)
   bucket 7  ──►  LOCKTAG(rel=accounts, tuple=42)
                     granted:  [ T1: X ]
                     waiting:  [ T2: X ] → [ T3: S ]      (FIFO)
   bucket 8  ──►  LOCKTAG(rel=orders, tuple=99)
                     granted:  [ T4: S , T5: S ]
                     waiting:  [ ]
```

Every object carries two queues: a granted list (transactions currently holding the lock, in mutually compatible modes) and a wait queue (blocked transactions, in arrival order). Acquiring a lock is: hash to the bucket, *latch the bucket* (a latch. The two layers meet here), scan the granted list for a conflict using the compatibility matrix from §4.2; if none, append to granted; if there is one, append to the wait queue and sleep. Releasing is: remove yourself from granted, then wake the head of the wait queue if its mode has now become compatible.

Two things fall straight out of this picture:

- The bucket latch is its own bottleneck. This is the "lock manager itself" offender from §3.4 made concrete: a handful of very hot rows hash to a handful of buckets, and every transaction touching them serializes on that bucket's latch: a lock-layer queue caused by a latch-layer collision. PostgreSQL spreads it across 16 lock-table partitions (`NUM_LOCK_PARTITIONS`), each separately latched, so unrelated hot rows usually land in different partitions and don't contend.
- The wait queue is where fairness and deadlock live. The deadlock detector of §4.4 walks exactly these edges: T2 waits-for T1 because T1 sits in `granted` ahead of T2 in `waiting`. FIFO ordering is also what stops a steady stream of S-lockers from starving a queued X-locker: a waiting X at the head blocks newly arriving S requests behind it instead of letting them jump onto the granted list.

`pg_locks` is a literal dump of this structure. One row per granted-or-waiting entry, and the `granted` boolean is simply which of the two queues the entry sits in.

### Why 2PL alone is not enough for production

2PL serializes transactions correctly, but it pays for that correctness in contention. Every reader needs an S-lock; every writer needs an X-lock; S and X conflict; a hot row becomes a queue. Tail latency on the hot row collapses to the speed of the slowest writer. This is exactly the pathology that motivated the third layer.


## 5. MVCC: snapshot reads without blocking

Under strict 2PL, a reader and a writer on the same row block each other: the writer holds the X-lock, the reader's S-lock conflicts, and one of them waits. MVCC removes that wait with a single idea: a write does not overwrite the old value, it adds a new version next to it. The old version stays until no transaction can still need it. A reader and a writer on the same row now touch *different versions*, so neither waits for the other.

That immediately raises a question: if a row has several versions, which one does a given query read? The answer is the query's **snapshot**. The set of data that was already committed at the instant the query's transaction began. A reader returns the newest version that was committed as of its snapshot and ignores anything committed later, no matter how many writers commit while it runs.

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

Reader A never waited and never took a lock; it simply kept reading the old row version that was current when its snapshot was taken. Under `READ COMMITTED` (PostgreSQL's default) each *statement* takes a fresh snapshot, so the second `SELECT` would have returned 2000. The same MVCC machinery, a different snapshot lifetime. That dial is the subject of §6.

### Why each version stores xmin and xmax

For the snapshot rule to work, the engine has to look at a version and decide whether that version belongs in this reader's snapshot. To decide that, every version has to answer two questions about itself: when did I start existing, and when did I stop? A version is the right one to read only if it already existed when the snapshot was taken *and* had not yet been replaced as of that snapshot.

So the engine stamps two transaction ids into every version's header:

- **xmin**: the id of the transaction that *created* this version (an `INSERT`, or the new half of an `UPDATE`). Meaning: "I started existing when xmin committed."
- **xmax**: the id of the transaction that *deleted or replaced* this version (a `DELETE`, or the old half of an `UPDATE`). It is `0` while the version is still current. Meaning: "I stopped existing when xmax committed."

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

- A reader whose snapshot predates txn 4011, for whom 4011 has not committed, sees the old version as `xmin=4007` (committed, in my past) and `xmax=4011` (not committed for me, so not yet replaced) → visible. The new version is `xmin=4011` (not committed for me) → invisible. It reads `1000`.
- A reader whose snapshot postdates 4011 sees the reverse and reads `2000`.

Same heap, same instant, different answer, entirely because the two readers answer "did this version's creator commit before me?" and "did its replacer commit before me?" differently.

### What a snapshot actually is

The word "snapshot" invites the wrong picture: a frozen copy of the database taken at `BEGIN`. It is nothing of the sort, copying the database per transaction would be absurd. A snapshot is a tiny descriptor, a handful of integers, that lets the visibility check answer *committed-before-me or not?* for any transaction id it runs into. In PostgreSQL it is essentially three fields:

```
Snapshot
  xmin = 100              -- lowest txid still in progress: everything < 100 is definitively done
  xmax = 108              -- next txid to be assigned: everything >= 108 hadn't started yet
  xip  = {101, 104, 107}  -- "in progress": txids in [xmin, xmax) that were live when I started
```

"Did transaction T commit before my snapshot?" then becomes pure arithmetic against those three fields, no locks, no shared reads:

- `T < xmin` → T was already complete when I started. Committed, in my past.
- `T >= xmax` → T hadn't even begun. Invisible.
- `xmin <= T < xmax` and `T ∈ xip` → T was *running* when I took my snapshot, so whatever it does is invisible to me, even if it commits a microsecond later.
- `xmin <= T < xmax` and `T ∉ xip` → T had already finished when I started. Committed and visible.

That `xip` list is the whole trick: it freezes "who was in flight at my instant," which is why two readers that started a microsecond apart can permanently disagree about a transaction that committed between them. It is also why a single long-running transaction is so corrosive (§5.8): its txid holds the global "oldest still-running" value down, pinning `xmin` low for *everyone*, and nothing below that horizon can be cleaned up. `READ COMMITTED` takes a fresh snapshot (a fresh `xip`) at the start of every statement; `REPEATABLE READ` takes one at the first statement and keeps it. Same descriptor, different refresh policy, exactly the dial of §6.

### The full visibility check, and why hint bits exist

§5.1 gave the two-question version of visibility. The real check has more states, because between "created" and "committed" a transaction can also be *in progress* or *aborted*, and the answer differs for each. For the creating transaction (`xmin`):

- `xmin` aborted → the version never legitimately existed. Invisible; the tuple is dead.
- `xmin` in progress and not mine → not committed for me. Invisible.
- `xmin` is *my own* transaction → visible (I can see my own writes).
- `xmin` committed and ordered before my snapshot → candidate-visible; now check the deleter.

For the deleting transaction (`xmax`):

- `xmax = 0` → never deleted. Visible.
- `xmax` aborted → the delete didn't happen. Still visible.
- `xmax` in progress and not mine → still alive for me. Visible.
- `xmax` committed and ordered before my snapshot → deleted in my past. Invisible.

To answer any of these the engine must know each txid's final status, committed or aborted, which lives in the commit log (`pg_xact`, historically `clog`). Consulting that log for every tuple on every scan would be ruinous. So the first time a tuple's visibility is resolved, PostgreSQL writes the answer back into the tuple header as **hint bits** (`XMIN_COMMITTED` / `XMIN_INVALID` and the `xmax` equivalents). Every later reader sees the hint bit and skips the commit-log lookup entirely.

Hint bits explain two genuinely confusing symptoms. First, a table that was bulk-loaded once can get *slower on its first read* and generate write I/O on a `SELECT`: that read is setting hint bits and dirtying pages it only meant to scan. Second, this is why `VACUUM` and a first post-load scan touch pages you thought were read-only. Without knowing hint bits exist, both look like the database doing I/O for no reason.

### Three places to keep the old version

The visibility predicate is universal. What differs between engines is *where they store the old versions*. There are three answers in production.

![Three storage strategies: PG-MVCC writes new tuples; InnoDB ships old images to undo](./assets/concurrency-control/07-three-storage-strategies.svg)

- **PostgreSQL** never overwrites. Every `UPDATE` inserts a new tuple in the heap with `xmin = my_txid`, edits the old tuple's `xmax` to `my_txid` in place, and sets a `t_ctid` pointer from old to new. Three versions of row 42 mean three tuples in the heap, all reachable via the index. Dead versions stay until `VACUUM` reclaims them.
- **InnoDB and Oracle** overwrite the row in place but copy the old image to a separate undo log before doing so. The current row carries a `DB_ROLL_PTR` back into the undo chain. SQL Server does the same with a tempdb version store when RCSI is on. A reader at an older snapshot walks the undo chain backward until it finds a visible image.
- **RocksDB and Cassandra** never overwrite anything (LSM design). Every write is a new entry tagged with a monotonically increasing sequence number. A reader at snapshot `S` scans the memtable and SSTables, finds all entries for the key, and returns the one with the largest sequence number `≤ S`. A tombstone with the largest qualifying seq number means "deleted." CockroachDB and Spanner generalize this to `(user_key, hlc_timestamp)` keys, with HLC giving distributed snapshot semantics.

### HOT updates: the optimization that saves PostgreSQL from itself

PostgreSQL's "new tuple per update" design carries an ugly tax. Every index on a table points into the heap, so a new heap tuple normally demands a new entry in *every* index, even indexes on columns that didn't change. Update one row's `last_seen` timestamp and you would ordinarily churn the primary-key index, the email index, and any others, for a column none of them reference.

**HOT** (Heap-Only Tuple) removes that tax in the common case. When an update (a) changes no indexed column and (b) the new version fits on the *same heap page* as the old one, PostgreSQL skips the indexes entirely. It writes the new tuple on the page, points the old tuple's `t_ctid` at it, and leaves every index still pointing at the old tuple. A reader arrives via the index at the old tuple and follows the HOT chain within the page to the live version. No index write, no index bloat.

Two practical corollaries fall out, and both show up in real tuning. Keep some free space per page (`fillfactor < 100`) so HOT has room to land the new version on-page; a full page forces an off-page tuple and forfeits HOT. And an update that touches *any* indexed column also forfeits HOT and pays the full index-write cost. "Why did adding an index on this column triple my update write volume?" is, nine times out of ten, an update that used to be HOT and just stopped being.

### What MVCC does *not* do

It is tempting to finish here believing MVCC replaced locking. It didn't. It replaced *read* locking. That division of labor is the most useful thing to know about a modern engine:

| Concern | Mechanism | Why MVCC can't own it |
|---|---|---|
| Reader vs writer on a row | MVCC | They touch different versions; there is no conflict to resolve. |
| Writer vs writer on a row | row X-lock (2PL) | Two new versions of the same row *do* conflict, one must win. Snapshots don't serialize writes. |
| Phantom / predicate on a range | gap / predicate / SIREAD locks | A snapshot hides rows from *you*; it does not stop someone else inserting one that breaks serializability. |
| Schema vs everything | table lock | DDL changes the shape every version assumes; versioning a heap row doesn't help a concurrent scan read a changing catalog. |
| Bytes in a shared page | latch | A version is a logical concept; the physical page still has one set of bytes two cores can corrupt. |

So a writing transaction under MVCC still takes a row X-lock (strict 2PL), still may take gap locks, still latches every page it touches, and still takes table-level intention locks. MVCC sits *on top* and removes only the read-write conflicts. "PostgreSQL is an MVCC database" is shorthand for "MVCC for reads, strict 2PL for writes, latches for memory". The same point §2 opened with, now earned from the inside.

### Indexes route, headers judge

The connection between MVCC and the rest of the engine is one sentence:

> Indexes find candidate tuple versions. Tuple headers decide whether a transaction can see that version.

An index entry is a pointer. It says "row id=42 may live at `(page, slot)`." It does not say "this version is visible to your snapshot." The visibility check happens *after* the executor visits the candidate, by reading the tuple header at the target.

![Reader follows index pointers, then runs visibility per tuple](./assets/concurrency-control/09-index-router-header-judge.svg)

This is also where covering indexes get tricky in PostgreSQL. A covering index can carry the *returned column values* in its leaves (`INCLUDE`), but it does not carry per-version visibility state for every concurrent transaction. PostgreSQL closes that gap with a visibility map, one bit per heap page meaning "every tuple here is visible to everyone." Index-only scans are only truly heap-free when the page bit is set, and the bit is maintained by `VACUUM`. The chain "write-heavy table → vacuum behind → bit unset → index-only scan degrades to heap fetches" is the canonical PostgreSQL performance mystery.

### The cost: old versions must be stored, then cleaned up

MVCC trades storage and a cleanup process for non-blocking reads and writes. Every engine pays for that in a different way:

| Symptom | Engine | Underlying cost |
|---|---|---|
| Table grows 2–5× live size; seq scans slow | PostgreSQL | Heap bloat from dead tuples; autovacuum behind or a long transaction holds the horizon back. |
| Undo tablespace grows unbounded | InnoDB | Long reader prevents undo purge. |
| `ORA-01555 snapshot too old` | Oracle | Undo was reclaimed before the long reader was done. The mirror failure of the above. |
| `tempdb` runs out of space | SQL Server | Version store growth under RCSI. |
| Compaction backlog grows | RocksDB | Tombstones and superseded versions cannot be dropped because a snapshot is held open. |

The cleanup process is `VACUUM`, and its core decision is the horizon test. For each dead tuple: is its `xmax` older than the oldest snapshot any live session still holds. The global `xmin` horizon from §5.2? If yes, no one can ever need that version again, so vacuum reclaims its line pointer, updates the free space map (so future inserts find the hole) and the visibility map (setting the all-visible bit that lets index-only scans skip the heap, §5.7). If no, because one long transaction is holding the horizon down. The tuple stays, and the table bloats. That single horizon test is why "keep transactions short" is the entire operational story of MVCC.

The universal pathology: long-running transactions hold the visibility horizon back; nothing below the horizon can be reclaimed. Same problem in every engine, different name (vacuum lag, undo bloat, version-store growth, compaction backlog). The operational fix is the same too: keep transactions short, or run long ones on a replica with relaxed retention.

MVCC hands you a snapshot; 2PL hands you locks. How much of the §1 anomaly catalogue you actually pay to prevent is not fixed by the engine, it's a dial you set per transaction. That dial is the isolation level.


## 6. Isolation levels: the dial on top of the machinery

The last three sections gave you mechanisms, latches, locks, snapshots, and none of them is something you request by name in application code. What you write is `BEGIN ISOLATION LEVEL …`, and that one choice decides how aggressively the engine deploys those mechanisms on your behalf. An isolation level is a contract about which anomalies from the §1 catalogue the engine promises you will never see, and, implicitly, how much concurrency you are willing to surrender to get the promise.

The SQL standard defines four levels by exactly this, not by implementation, but by which anomalies each one still permits. Weakest to strongest:

- **READ UNCOMMITTED**: promises almost nothing. You may see dirty reads: data another transaction wrote and hasn't committed (and might roll back). Few MVCC engines bother to implement it as distinct from the next level, because reading the last *committed* version is no harder than reading an uncommitted one. PostgreSQL silently treats it as READ COMMITTED.
- **READ COMMITTED**: every statement sees only committed data, but each statement takes a *fresh* snapshot. No dirty reads. But read the same row twice and you can get two answers (a non-repeatable read), because a writer committed in between. This is the default in PostgreSQL, Oracle, and SQL Server: cheap, and good enough for most code.
- **REPEATABLE READ**: one snapshot for the whole transaction. Read a row twice, get the same answer, no matter who commits. Non-repeatable reads gone. Whether phantoms are also gone depends on the engine, which is where the standard turns slippery (next).
- **SERIALIZABLE**: the result is guaranteed equivalent to running the transactions one at a time. Every anomaly in the catalogue, prevented. You pay in aborts or blocking.

As a matrix, ✗ means "can still happen at this level," ✓ means "prevented":

| Anomaly | READ UNCOMMITTED | READ COMMITTED | REPEATABLE READ (ANSI) | SNAPSHOT (SI) | SERIALIZABLE |
|---|:---:|:---:|:---:|:---:|:---:|
| Dirty read | ✗ | ✓ | ✓ | ✓ | ✓ |
| Non-repeatable read | ✗ | ✗ | ✓ | ✓ | ✓ |
| Phantom | ✗ | ✗ | ✗ | ✓ | ✓ |
| Lost update | ✗ | ✗ | ✓ | ✓ | ✓ |
| Write skew | ✗ | ✗ | ✗ | ✗ | ✓ |

That SNAPSHOT column is not in the SQL standard, and its absence is the whole story of the next part.

One PostgreSQL-specific subtlety hides inside READ COMMITTED and trips people up constantly. Because each *statement* gets a fresh snapshot, an `UPDATE … WHERE status='pending'` can match a row, go to lock it, and find that another transaction already updated-and-committed a newer version of that row. One this statement's snapshot never saw. Rather than fail or silently skip, PostgreSQL runs **EvalPlanQual**: it fetches the *latest committed* version, re-checks the `WHERE` against it, and applies the update only if it still matches. That is why a READ COMMITTED `UPDATE` can act on a row newer than its own snapshot, and why a conditional update sometimes fires on (or skips) a row in a way "everything in one statement sees one snapshot" wouldn't predict.

### Snapshot isolation, the level the standard forgot

When SQL-92 wrote down its four levels, it defined them with three anomalies: dirty read, non-repeatable read, phantom. In 1995, Berenson, Bernstein, Gray and co-authors published *A Critique of ANSI SQL Isolation Levels* and showed the definitions were broken in a specific way. There is a real, widely shipped isolation level that prevents all three ANSI anomalies and yet is not serializable. They named it Snapshot Isolation (SI), and it is exactly the MVCC behavior from §5: your transaction reads from one consistent snapshot taken at its start, and at commit the engine checks only that no one else wrote a row *you* wrote, *first-committer-wins*.

SI prevents dirty reads (you read committed data), non-repeatable reads (your snapshot is frozen), and even phantoms (a row inserted after your snapshot simply isn't in it). By the ANSI table it looks like SERIALIZABLE. But it permits one anomaly the ANSI table never named: **write skew**.

This is not academic, because of a naming accident: most engines' "REPEATABLE READ" is really Snapshot Isolation, and Oracle's "SERIALIZABLE" is *also* only Snapshot Isolation. PostgreSQL's REPEATABLE READ is SI, and, unlike the ANSI definition, it does prevent phantoms. The same two words name materially different guarantees depending on whose database you are holding.

### Write skew, the anomaly snapshots cannot see

Write skew is the anomaly that makes "just use snapshots" insufficient. Two transactions read an overlapping set of rows, each decides its own write is safe *based on what it read*, and each writes a different row. Neither overwrites the other, so first-committer-wins finds nothing to reject, but together they break an invariant that held for each of them alone.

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

The fix is genuine SERIALIZABLE. On a 2PL engine that comes from the *reads* taking range or predicate locks, so the two transactions actually conflict instead of passing in the night. PostgreSQL takes a cleverer route that keeps reads non-blocking, and it is elegant enough to deserve its own section, next.


## 7. Serializable Snapshot Isolation, in depth

§6.2 left a debt: Snapshot Isolation permits write skew, and PostgreSQL's `SERIALIZABLE` pays that debt with an algorithm worth understanding in full. The obvious way to get true serializability on top of MVCC is to make reads take locks. The 2PL route InnoDB and SQL Server use. PostgreSQL refuses to slow reads down. Instead it lets every transaction run at plain Snapshot Isolation, *watches the dependencies between transactions at runtime*, and aborts one only when those dependencies prove the schedule could not have been serial. This is Serializable Snapshot Isolation (SSI), due to Cahill, Röhm, and Fekete (2008), shipped in PostgreSQL since 9.1.

### SIREAD "locks" don't lock

The first thing to unlearn: the predicate locks SSI takes are not locks. They are called SIREAD locks, but they block nothing, a SIREAD on a row or an index range never makes another transaction wait. They are *records*, not mutexes: "transaction T read this set of rows." The engine keeps them so that, later, it can notice when someone *writes* something T read. A SIREAD is a tripwire, not a gate.

This is the single most common misconception about PostgreSQL SERIALIZABLE: people assume it locks predicates the way InnoDB locks gaps, and budget for the blocking. It doesn't. Reads stay non-blocking; the cost shows up later, as aborts, not as waits.

### The dangerous structure

The theory underneath (Fekete et al.) says something sharp: every non-serializable execution under Snapshot Isolation contains a specific pattern, two consecutive rw-antidependency edges with a common pivot. An rw-antidependency `T1 ──rw──► T2` means *T1 read some item, then T2 wrote a new version of it that T1 didn't see*; since T1 read the old data, in any serial order T1 must come before T2. The dangerous structure is two of those in a row through one pivot transaction:

```
        rw                 rw
  Tin ─────────► Tpivot ─────────► Tout
                              (Tout may be Tin: a cycle)
```

Fekete's result: no such structure, no anomaly. So SSI never has to detect general cycles. It only has to watch for *one transaction that has both an incoming and an outgoing rw-edge* (the pivot). That is cheap to track with the SIREAD records.

The doctors write-skew from §6.2 is exactly this structure:

```
T1 (Alice off)                          T2 (Bob off)
  reads {Alice, Bob} on_call=true         reads {Alice, Bob} on_call=true
  writes Alice.on_call = false            writes Bob.on_call = false

T1 read Bob,   T2 wrote Bob    ⇒   T1 ──rw──► T2     (T1's read of Bob is stale w.r.t. T2)
T2 read Alice, T1 wrote Alice  ⇒   T2 ──rw──► T1     (T2's read of Alice is stale w.r.t. T1)

  T1 ──rw──► T2 ──rw──► T1   :  T2 (or T1) is a pivot with an in- and out-edge.
```

When the second commit arrives, the SIREAD records show the in-and-out rw-edges on a pivot, PostgreSQL declares the structure dangerous, and aborts one transaction:

```
ERROR:  could not serialize access due to read/write dependencies among transactions
HINT:   The transaction might succeed if retried.
```

### The price

SSI buys non-blocking serializable reads and pays in two currencies. False positives: the dangerous-structure test is sufficient but not necessary, so some flagged schedules would actually have been serializable, and those aborts are wasted. The trade is deliberate, cheap conservative tracking beats expensive exact cycle detection. Memory: SIREAD records accumulate for the life of a transaction (and a little beyond), so a read-heavy SERIALIZABLE workload can exhaust the predicate-lock table, at which point PostgreSQL *escalates granularity* (row → page → relation), which makes false positives more likely in turn.

So the operational shape of PG SERIALIZABLE is: reads stay fast, but the application must tolerate retry-on-abort, and very read-heavy serializable transactions get coarser tracking and abort more often. Retry logic on `40001` is the contract rather than decoration. With that settled, all of these layers can be watched at once.


## 8. How real engines compose the layers

The three mechanisms are not alternatives. Every production engine uses all of them at once, each holding up a different part of the isolation contract from §6:

![PostgreSQL, InnoDB, Spanner: same three layers, different choices](./assets/concurrency-control/10-engine-composition.svg)

A trace of one `UPDATE users SET email='b@x.com' WHERE id=42` in PostgreSQL (at the default READ COMMITTED) touches all three:

1. **Latch layer**. The executor opens the `users_pkey` index. Walks the B+ tree from root to leaf with LWLock coupling: S-latch root, S-latch branch, release root, S-latch leaf, release branch. Reads the TID of the heap tuple. Total latch time: microseconds.
2. **Lock layer**. Acquires an X lock on the row (`tuple` lock in PG terminology). If another writer holds it, this transaction enters `pg_stat_activity` with `wait_event_type='Lock'`. Deadlock detector runs every second; if a cycle forms, this transaction may be the victim.
3. **MVCC layer**. Inserts a new heap tuple with `xmin = my_txid` and the new email. Marks the old tuple's `xmax = my_txid`. Sets `t_ctid` from old to new. Concurrent readers with older snapshots continue to see the old version; they never noticed the X lock because they never tried to acquire one (MVCC reads do not lock).

Substitute InnoDB and the trace differs in the details: the lock layer also takes a next-key lock on the index gap to prevent phantom inserts (the cost of its locking REPEATABLE READ); the MVCC layer writes the old image to the undo log instead of leaving it in the heap; the latch layer uses `rw_lock_t` instead of LWLock.

Now lift the assumption that has held since §0. One machine, one buffer pool, one lock table, one clock, and put the rows on ten machines. Each of the three layers needs a distributed answer. The lock table is now sharded across nodes, so the wait-for graph the deadlock detector needs would span the network; that is why distributed engines abandon detection for **wound-wait** prevention (§4.4), whose age-based priority needs no global graph. The snapshot's "committed before me" test needed a total order on transaction ids, which a single node got for free from a counter; across nodes there is no free global clock, so versions get keyed by a timestamp that must be comparable across machines, a Hybrid Logical Clock, or in Spanner's case a **TrueTime** interval with commit-wait to make the order physically real. And a transaction spanning nodes can't just flip a local commit bit; it needs two-phase commit so every shard agrees. Those moving parts get their own treatment in `distributed-transactions.md`; the one-line version is the Spanner column of the diagram: wound-wait for locks, `(key, HLC)` for versions, TrueTime for external consistency.

The skill is not memorizing which engine does what. The skill is recognizing that any concurrency anomaly you see is a failure at one specific layer, and the fix lives at that layer. A torn page is a latch bug. A non-repeatable read is a lock-mode bug or an isolation-level mismatch. A "vacuum is behind" pager is an MVCC cleanup problem. A write skew that survived "SERIALIZABLE" means you were really on Snapshot Isolation. Knowing which layer owns the symptom is half the debugging, a point §11 turns into a table.


## 9. Adjacent techniques worth naming

The three-layer design won the OLTP debate, but a few contenders are worth naming so you know the whole map. Brief, because none of them dominates production:

- Optimistic Concurrency Control (OCC). No locks during execution; record reads and writes in a private workspace; at commit, validate that nothing the transaction read has changed; abort and retry on conflict. SQL Server Hekaton, FoundationDB, Datomic, and many application patterns (`WHERE version = ?` updates) use this. Cheap when conflicts are rare, terrible when they are common. The application-level version is the compare-and-swap update:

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

  The `version = 7` predicate is the validation step: it fails atomically when a concurrent writer has bumped the version, turning a lost-update bug into a cheap retry, with zero locks held during the user's think-time.
- Serializable Snapshot Isolation (SSI). Covered in depth in §7: MVCC plus runtime rw-dependency tracking, the way PostgreSQL closes the write-skew gap without locking reads.
- **Timestamp Ordering (T/O)**. Every operation gets a timestamp; an operation that would execute "out of order" relative to an existing read or write timestamp aborts. Used as a building block in distributed systems (Spanner's commit-wait, CockroachDB's HLC ordering).
- **Deterministic execution**. Pre-decide a global order; execute every transaction in that order without conflicts. Calvin, FaunaDB, VoltDB (single-thread per partition). Sidesteps locks entirely, at the cost of needing all reads/writes known up front.

The thing to internalize: most engines layer mechanisms. PostgreSQL is MVCC for reads + Strict 2PL row locks for writes + LWLocks for memory + SSI for `SERIALIZABLE`. "MVCC database" is a useful shorthand but a misleading description of what is actually running. The cleanest proof of that is to run a single statement through every layer in order, which is the next chapter.


## 10. Life of an UPDATE: BEGIN to VACUUM

Every mechanism in this note has appeared on its own. This chapter runs one statement through all of them in sequence, so the layers stop being a list and become one sequence you can follow end to end. One transaction, `UPDATE accounts SET balance = balance - 100 WHERE id = 42`, on PostgreSQL at READ COMMITTED.

1. `BEGIN`: assign nothing yet. `BEGIN` does almost nothing visible. No transaction id is handed out until the transaction first *writes* (PostgreSQL assigns `xid` lazily, so read-only transactions never burn one). A transaction-state slot appears in shared memory.

2. **Snapshot.** The statement opens by taking a snapshot (§5.2): the `xmin` horizon, `xmax`, and the `xip` list of in-flight transactions. This freezes which versions the statement may see.

3. Index search → buffer manager → latch. The planner chose an index scan on `accounts_pkey`. The executor descends the B+ tree; each page it reads is pinned in the buffer pool and S-latched with latch coupling (§3.2), one latch at a time, root to leaf. The leaf entry says row 42 lives at heap `(page, slot)`.

4. Heap fetch → visibility check. The executor visits the heap tuple and runs the visibility check (§5.3) against the snapshot, consulting hint bits or the commit log. It finds the live version: `balance = 1000`.

5. **Row lock.** This is a write, so before modifying anything the transaction takes a row-level X lock on tuple 42 (strict 2PL, §4) and, having now written, gets a real `xid` plus a table-level `RowExclusiveLock` (IX). If another transaction already holds tuple 42's X lock, this one joins the wait queue in the lock manager (§4.5) and sleeps; the deadlock detector starts watching the new wait-for edge. *Twist:* because this is READ COMMITTED, if the row was updated-and-committed by someone else after this statement's snapshot, EvalPlanQual (§6) refetches the latest version, re-checks `WHERE id = 42`, and proceeds on it.

6. Create the new version. The engine writes a new heap tuple (`xmin = my_xid`, `balance = 900`), stamps the old tuple's `xmax = my_xid`, and links `t_ctid` old → new. If no indexed column changed and the page has room, this is a HOT update (§5.5) and no index entry is written; otherwise a fresh `accounts_pkey` entry is added. The pages are X-latched only for the instant of the write, then released.

7. **WAL.** Before the change is allowed to reach disk, its redo record is appended to the write-ahead log: "on page P, slot S, the tuple changed thus." This is the durability layer; its mechanics, log records, full-page writes, checkpoints, ARIES redo/undo, live in `database-storage-engines.md` §11 and §24. The one fact concurrency needs from it: the WAL record exists now, but it is *not yet guaranteed on disk*.

8. `COMMIT`, and its ordering is the part people miss.
   1. A commit record is appended to the WAL.
   2. The WAL up to that record is flushed (`fsync`), unless `synchronous_commit = off` trades durability for latency. This flush is the millisecond in "why is COMMIT slow"; group commit amortizes it by batching many transactions into one `fsync` (mechanics in §11 of the storage-engines note).
   3. *Only after the flush returns* does the transaction mark itself committed in the commit log. That single bit-flip is the instant it becomes visible, atomically, to everyone.
   4. The lock manager wakes the wait queues for every lock the transaction held and releases them (strict 2PL releases at commit, §4.1).

   Notice the order: durable first, visible second, unlocked third. A reader can never observe a committed change that isn't already on disk.

9. The old version is now dead, but still present. The pre-update tuple (`balance = 1000`, `xmax = my_xid`) is invisible to every new snapshot. It is *dead*, yet it still occupies its slot, because some older transaction's snapshot might still need it. Storage hasn't moved.

10. **`VACUUM`, later.** Eventually autovacuum visits the page and applies the horizon test (§5.8): is the dead tuple's `xmax` older than the oldest snapshot any session still holds? If yes, it reclaims the line pointer and updates the free space and visibility maps. If a long-running transaction is holding the horizon back, the tuple waits and the table bloats. This is the back half of MVCC's bill, paid asynchronously.

Read steps 2–10 as one gesture and the whole note collapses into a sentence: *take a snapshot, latch your way to the row, check visibility, lock it to write, version it, log it, flush-then-commit-then-unlock, and let vacuum clean up behind you.* Every section of this document is one frame of that movie.


## 11. Where contention actually comes from

The layers also partition the ways a system falls over. When throughput collapses, the symptom usually points straight at one layer, and pointing at the wrong one wastes a day, because the fixes don't transfer. The map:

| Symptom in production | Layer | What's actually happening | First move |
|---|---|---|---|
| One row, many writers, latency cliff | Lock (2PL) | Every writer queues on the row's X lock; throughput on that row ≈ 1 / write-latency. | Shorten the holding transaction; shard the hot value; or move to an OCC / append pattern. |
| `wait_event = LWLock`, high CPU in spinlocks | Latch | Cores bouncing a hot cache line, buffer-pool partition, lock-table bucket, WAL insert (§3.5). | Partition the structure; spread the key; pad against false sharing. |
| Table bloats, reads slow, autovacuum "behind" | MVCC | A long transaction pins the `xmin` horizon; nothing below it can be vacuumed (§5.2). | Find and kill the long / idle-in-transaction session (`pg_stat_activity.xact_start`). |
| SERIALIZABLE workload aborting often | SSI | Dangerous-structure false positives, perhaps after SIREAD escalation under read volume (§7.3). | Add retry-on-`40001`; shrink the read footprint; or use explicit `FOR UPDATE`. |
| Periodic write-latency spikes | Durability / MVCC | Checkpoint or WAL `fsync` storm, or a vacuum/freeze pass. | Spread checkpoints; throttle vacuum; (mechanics in storage-engines §11). |
| Deadlocks on "unrelated" rows | Lock (2PL) | Gap / next-key locks, or secondary→clustered index lock ordering (§4.3), colliding. | Consistent lock order; narrower ranges; reconsider isolation level. |

The unifying diagnostic question is the one from §8: *which layer owns this symptom?* A latch problem and a lock problem both read as "slow" on a coarse dashboard, and their fixes are disjoint, partitioning a buffer pool does nothing for a hot-row lock queue, and shortening transactions does nothing for cache-line bouncing.


## 12. Incidents

Each symptom below names the layer it comes from, which is the first thing to establish: a latch problem, a lock problem and an MVCC problem look similar on a latency graph and have nothing in common underneath.

### Throughput collapses as you add cores

Signal: CPU climbs with core count while completed transactions fall; perf shows time in spin loops; one buffer-pool page or lock-table bucket dominates.

<details><summary>Cause and fix</summary>
Latch contention on a hot cache line, not a transaction conflict (section 3). The line bounces between cores under MESI and every bounce costs tens to hundreds of nanoseconds, so more cores make it worse rather than better. Look for a hot page (the rightmost B+ tree leaf under monotonic inserts is the classic) and spread the access: hash or reverse the key, partition the structure, or pad to remove false sharing.
</details>

### Writers queue behind each other on one row

Signal: lock waits in `pg_locks` or `sys.innodb_lock_waits` concentrated on a single row; readers unaffected.

<details><summary>Cause and fix</summary>
Strict 2PL holds the exclusive row lock until commit, so the row serializes at `1 / transaction_duration` (sections 4 and 11). MVCC does not help, because it removed read locking and never removed write locking. Shorten the transaction so the lock is held for less time, or change the data model so the contended value is not one row: a sharded counter, or an append-and-aggregate instead of an in-place update.
</details>

### Transactions abort with deadlock errors under load

Signal: deadlock entries in the engine log, each naming two transactions and the rows they held.

<details><summary>Cause and fix</summary>
Two transactions acquired the same rows in opposite order and the detector broke the cycle (section 4). This is correct behavior and the fix is in your code: acquire in a consistent order, usually sorted by primary key. A retry loop is necessary regardless, because the detector always has a victim.
</details>

### The table keeps growing after you delete from it

Signal: table size climbs while row count does not; sequential scans get slower; the engine reports many dead tuples.

<details><summary>Cause and fix</summary>
A delete only marks versions dead; reclamation is a background job that can only remove versions no snapshot can still need (section 5). If it is not keeping up, either the write rate exceeds it or something is holding the horizon back. Check the oldest transaction first, then tune the cleanup aggressiveness. Space already lost usually needs a rewrite to return.
</details>

### One long transaction degrades the whole database

Signal: dead tuples accumulate everywhere, including tables the long transaction never touched; one very old transaction is open.

<details><summary>Cause and fix</summary>
Reclamation can only free versions older than the oldest snapshot anyone might still read, so a single long-lived transaction pins that horizon database-wide (section 5). An idle-in-transaction session does it just as effectively as a busy one. Cap transaction age, alert on the oldest open transaction, and never leave a transaction open across a user interaction or an external API call.
</details>

### A first SELECT after a bulk load does write I/O

Signal: a read-only query dirties pages and generates WAL.

<details><summary>Cause and fix</summary>
Expected, and worth recognizing so you do not chase it: the visibility check must consult each version's commit status, and the engine caches that answer in the tuple header as hint bits so later reads skip the lookup (section 5). The first reader after a load pays the cost of setting them for everyone.
</details>

### An update suddenly costs far more than it used to

Signal: write latency and WAL volume step up after a schema or query change; index writes appear where there were none.

<details><summary>Cause and fix</summary>
A heap-only update became a full one. Updating no indexed column and fitting on the same page lets the engine skip every index write and keep the new version in the page (section 5). Adding an index on a frequently updated column, or filling the page, loses that optimization silently. Check whether a newly added index covers a hot column.
</details>

### An invariant breaks while every transaction reports success

Signal: a business rule is violated in the data, no errors anywhere, and the isolation level is REPEATABLE READ or Oracle SERIALIZABLE.

<details><summary>Cause and fix</summary>
Write skew (sections 6 and 7). Two transactions read an overlapping set, each wrote a different row, and because their write sets did not overlap, first-committer-wins had nothing to reject. Snapshot isolation permits this by construction. Either move to true serializable, or materialize the conflict so the two transactions do write the same row and the engine can see it.
</details>

### Serializable transactions start failing under read-heavy load

Signal: serialization-failure errors rising with read volume rather than write volume.

<details><summary>Cause and fix</summary>
SSI tracks what each transaction read and aborts the pivot of a dangerous dependency structure, so the abort rate scales with the read footprint (section 7). The cost of serializable is aborts rather than waits. Narrow the read footprint with better indexes so fewer rows are tracked, and make sure every serializable transaction sits inside a retry loop, because an abort here is a normal outcome rather than a bug.
</details>

## 13. What this does not solve

- MVCC does not remove write locking. It replaced read locking, so two writers to one row still serialize under an exclusive lock, and the contended-row ceiling in section 11 is unaffected by it.
- Snapshot isolation does not give serializability. First-committer-wins rejects transactions whose write sets overlap, and write skew is precisely the case where two transactions break an invariant while writing different rows, so the check it rests on never fires.
- Serializable does not remove the need for a retry loop. Both implementations reach it by rejecting transactions, through deadlock victims under 2PL and through aborted pivots under SSI, so an application without retries converts correctness into user-visible errors.
- Latches do not detect deadlock. They are not transactional and have no wait-for graph, so a latch ordering bug hangs the process rather than producing an error. Ordering latch acquisition is a code-level invariant.
- A level name does not tell you the guarantee. PostgreSQL's REPEATABLE READ is snapshot isolation and prevents phantoms the standard permits; Oracle's SERIALIZABLE is snapshot isolation and still allows write skew. Read the engine's documentation rather than the level's name.
- Background cleanup does not return space to the filesystem by default. It makes space reusable inside the table, so a table that has already bloated usually needs a rewrite.
- None of this crosses machines. Every mechanism here assumes one engine with one clock and one lock table; [Distributed Transactions](03-distributed-transactions.md) picks up where that assumption ends.

## 14. In an interview

The move that separates a strong answer here is naming the layer before naming the mechanism. "Is this a latch problem, a lock problem or a visibility problem?" rules out two thirds of the possibilities in one sentence, and interviewers notice when a candidate reaches for MVCC to explain a write-contention problem.


| Prompt | What they are testing | Crisp answer |
|---|---|---|
| "What's the difference between a latch and a lock?" | Layer separation. | Latch: in-memory mutex, nanoseconds, no deadlock detection. Lock: transactional, microseconds-to-seconds, deadlock-detected. Latches protect bytes; locks protect transactions. |
| "What does serializable actually mean?" | The correctness target. | The result is equivalent to *some* serial order of the transactions. Formally: the precedence graph of the schedule has no cycle. |
| "Why does a latch get slow if it's 'just nanoseconds'?" | Hardware. | Under contention the cache line bounces between cores (MESI), each bounce tens-to-hundreds of ns. That's the spinlock CPU. False sharing and NUMA make it worse. |
| "Why does PostgreSQL need 2PL if it has MVCC?" | Reads vs writes. | MVCC handles reads non-blockingly. Two writers to the same row still need mutual exclusion; that's the row X-lock under strict 2PL. MVCC replaced read locking, not write locking. |
| "What is actually in a snapshot?" | Snapshot internals. | Not a copy of the DB. Three fields: xmin horizon, xmax, and the list of in-progress xids (xip). Visibility is arithmetic against those. |
| "Why do hint bits exist?" | Visibility cost. | The full visibility check needs each xid's commit/abort status from the commit log. Hint bits cache that answer in the tuple header so later reads skip the lookup, which is why a first SELECT can do write I/O. |
| "What is a HOT update?" | PG heap optimization. | An update that changes no indexed column and fits on the same page skips all index writes; the index points at the old tuple and reads follow the in-page chain. Touch an indexed column and you lose it. |
| "RC vs RR vs Snapshot, what changes?" | Isolation levels. | RC: fresh snapshot per statement. RR: one snapshot per txn. Snapshot Isolation: RR that also blocks phantoms and lost updates but still permits write skew. |
| "What is write skew, and which level stops it?" | The SI gap. | Two txns read an overlapping set, each writes a different row, together breaking an invariant. First-committer-wins misses it (writes don't overlap). Only true SERIALIZABLE (SSI, or 2PL with range locks) prevents it. |
| "Do PostgreSQL SERIALIZABLE reads take locks?" | SSI / SIREAD. | No. SIREAD records track what was read; they never block. SSI watches for a pivot transaction with both an in- and out- rw-antidependency edge and aborts it. Cost is aborts, not waits. |
| "Why isn't PostgreSQL's REPEATABLE READ the same as ANSI's?" | Naming traps. | PG's RR is Snapshot Isolation, which (unlike ANSI) prevents phantoms. Oracle's SERIALIZABLE is also only SI, so it still allows write skew. |
| "InnoDB has weird deadlocks on inserts / on different columns. Why?" | Gap & index locks. | Next-key locks cover the gap before an index entry, so non-overlapping inserts into one gap conflict. And a secondary-key write also locks the clustered-index row, so two txns using different indexes can lock the same rows in opposite order. |
| "Why does a long SELECT slow down INSERTs on the same table?" | MVCC cleanup. | The SELECT pins the xmin horizon. Dead tuples (PG) or undo (InnoDB) can't be reclaimed. Inserts aren't slow because of the SELECT; they're slow because cleanup stopped. |
| "Walk an UPDATE from BEGIN to VACUUM." | Whole-stack synthesis. | Snapshot → index descent with latch coupling → visibility check → row X-lock → new version + xmin/xmax → WAL → commit (flush, then mark committed, then release locks) → old version dead → vacuum reclaims past the horizon. |

Mistakes that cost points: saying MVCC means readers never block writers and stopping there, without noting writers still block writers; calling REPEATABLE READ serializable; describing write skew as a lost update; proposing serializable without a retry loop; and explaining a latch with deadlock-detection language.

## 15. Quick Reference

| Layer | Held for | Protects | Granularity | Failure mode |
|---|---|---|---|---|
| Latch | Nanoseconds, one operation | In-memory pages, slots, table entries | Page, cache line | Torn read, hang on an ordering bug |
| Lock (2PL) | Microseconds to seconds, one transaction | Logical rows, ranges, tables | Row, gap, table | Deadlock, queueing |
| MVCC | Until no reader needs the version | Snapshot-consistent reads | Tuple version | Bloat, pinned horizon |

| Level | New guarantee over the level below | Still allows | Typical implementation |
|---|---|---|---|
| READ UNCOMMITTED | Baseline | Dirty reads | Rarely distinct in MVCC engines |
| READ COMMITTED | No dirty reads | Non-repeatable read, phantom, lost update | A fresh snapshot per statement |
| REPEATABLE READ / Snapshot | Repeatable reads; snapshot isolation also blocks phantoms and lost update | Write skew | One snapshot per transaction plus first-committer-wins |
| SERIALIZABLE | Full serializability, write skew gone | Nothing | SSI, or 2PL with range locks |

| Mechanism | Primary cost | Scales badly with |
|---|---|---|
| Latches | CPU: cache-line bouncing and spinning | Core count on one hot line |
| Locks (2PL) | Waiting behind the holder | Writers per hot row |
| MVCC | Storage plus background cleanup | Long transactions, write rate |
| SSI | Abort rate and retries | Read footprint at serializable |
| Gap and next-key locks | Reduced range concurrency | Range width, insert rate |
| Predicate and SIREAD records | Memory in the lock table | Rows read at serializable |
| WAL and commit | One `fsync` per commit | Commit rate, amortized by group commit |
| Background cleanup | Background I/O | Dead-tuple churn |


| Engine | Latch primitive | Lock model | MVCC variant | Default / strongest isolation |
|---|---|---|---|---|
| PostgreSQL | LWLock + spinlock | Strict 2PL row locks + advisory locks; cycle detection | New heap version + xmin/xmax + VACUUM | READ COMMITTED / SERIALIZABLE (SSI) |
| InnoDB | rw_lock_t + mutex | Strict 2PL row + next-key gap locks; detection + 50 s timeout | In-place + undo log + purge | REPEATABLE READ / SERIALIZABLE |
| Oracle | latch + mutex | Strict 2PL row locks; cycle detection | In-place + UNDO tablespace | READ COMMITTED / SERIALIZABLE (= SI) |
| SQL Server | latch + spinlock | Strict 2PL row + key-range locks; detection | In-place + tempdb version store (RCSI) | READ COMMITTED / SERIALIZABLE |
| RocksDB | port::Mutex | row-level locks via OCC (TransactionDB) | Sequence-numbered SSTable entries | snapshot reads / SERIALIZABLE (OCC) |
| Spanner / CockroachDB | in-process latches + Paxos | Strict 2PL + wound-wait prevention | (key, HLC) KV + GC by TTL | SERIALIZABLE (only) |


| Term | Meaning |
|---|---|
| Schedule | The interleaving of several transactions' reads and writes that the engine actually executed. |
| Serializability | A schedule is serializable if its result equals some serial (one-at-a-time) order of the same transactions. Equivalent to: its precedence graph is acyclic. |
| Precedence graph | One node per transaction, one edge per conflict, pointing in the forced order. A cycle means not serializable. |
| Recoverable / cascadeless / strict | The recovery hierarchy: commit only after read-from txns commit / read only committed data / neither read nor overwrite uncommitted data. |
| Latch | Short-lived mutex over an in-memory database structure; not transactional. |
| MESI / false sharing | Cache-coherence states (Modified/Exclusive/Shared/Invalid); false sharing is two unrelated words on one line bouncing as if shared. The hardware reason latches contend. |
| Lock | Transactional mutual exclusion on a logical resource (row, range, table). |
| Lock table | Hash table of locked-object → {granted queue, wait queue}; bucket-latched and partitioned. Surfaced by `pg_locks`. |
| 2PL / Strict 2PL | Two-Phase Locking; strict variant holds all X locks until COMMIT (the production default). |
| Intention lock | Coarse-grained lock (IS, IX, SIX) declaring intent to lock children. Enables multi-granularity locking. |
| Gap / next-key lock | InnoDB lock covering the range before an index entry; prevents phantom inserts. |
| MVCC | Multi-Version Concurrency Control; multiple row versions, snapshot-based reads. |
| Snapshot | xmin horizon + xmax + in-progress xid list (xip) that decides per-version visibility. |
| xmin / xmax | PostgreSQL's per-tuple creator / deleter transaction ids. |
| Hint bits | Cached commit/abort status in the tuple header, so visibility checks skip the commit log. |
| HOT update | Heap-Only Tuple: an update with no indexed-column change, kept on-page with no index write. |
| EvalPlanQual | PG's READ COMMITTED recheck of a concurrently-updated row against the latest committed version. |
| Snapshot Isolation (SI) | Read from one snapshot, commit if no one wrote your rows (first-committer-wins). Blocks the ANSI anomalies but allows write skew. |
| Write skew | Two transactions read an overlapping set and write different rows, jointly breaking an invariant. Only SERIALIZABLE prevents it. |
| SSI / SIREAD | Serializable Snapshot Isolation; SIREAD records (non-blocking) track reads so a dangerous rw-antidependency pivot can be aborted. |
| WAL | Write-ahead log; redo records written before pages, flushed at commit. Mechanics in storage-engines §11/§24. |
| VACUUM / Purge / Compaction | Per-engine cleanup that reclaims versions past the global xmin horizon. |
| Wait-die / Wound-wait | Age-based deadlock-prevention schemes used in distributed databases. |
| HLC / TrueTime | Cross-node version timestamps; HLC = physical + logical counter, TrueTime = a bounded-uncertainty clock with commit-wait. |

## 16. Related Notes

- [Transaction Isolation and MVCC](01-transaction-isolation-and-mvcc.md): the same machinery approached from the anomalies, with the visibility rule and `VACUUM` worked through in detail.
- [Distributed Transactions](03-distributed-transactions.md): where the one-engine assumption ends, and what atomic commit and cross-shard snapshots cost.
- [Consensus, Leases, and Fencing](05-consensus-leases-and-fencing.md): single-writer enforcement when the writers are on different machines.
- [Idempotency Tokens](04-idempotency-tokens.md): the claim-then-write pattern, which is this note's first-committer-wins at the request layer.
- [Database Storage Engines](../04-storage/02-database-storage-engines.md): the WAL, group commit, crash recovery, and the on-disk form of version chains and undo records.
- [Index Fundamentals](../03-data-modeling/07-index-fundamentals.md) and [Operating Indexes](../03-data-modeling/10-operating-indexes.md): the B+ tree that section 3's latches protect, and the covering-index and visibility-map interaction.
