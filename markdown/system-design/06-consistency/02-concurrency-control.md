# Concurrency Control

```sql
SELECT balance FROM accounts WHERE id = 42;
```

The executor may find account `42` through an index. A page split can happen during that lookup, and another transaction can change the balance before the query returns.

| Object | What the database needs to protect |
|---|---|
| Index or heap page in memory | The bytes stay valid while a process reads or changes them. |
| Account `42` as a logical row | Concurrent writers coordinate changes to the same account. |
| The stored versions of account `42` | The reader sees the version allowed by its isolation level. |

A **latch** protects the in-memory structure. A transaction **lock** coordinates conflicting access to logical data. **MVCC** keeps versions so a reader can choose the one its snapshot can see. Section 10 follows the same account through an update and cleanup.

## 1. What correct means, and the ways it breaks

The interleaved reads and writes of two transactions form a **schedule**. A serializable schedule has the same observations and effects as a possible serial order. [Transaction Isolation and MVCC](01-transaction-isolation-and-mvcc.md) derives this rule from two debits. Here we use conflicts to see which order each operation requires.

### Conflicts and the precedence graph

Two operations in different transactions conflict when they access the same item and at least one writes. Their order constrains a schedule.

- **write-read (WR)**: T2 reads a row T1 wrote: the seed of a dirty read.
- **read-write (RW)**: T2 writes a row T1 already read: T1's read is now stale.
- **write-write (WW)**: T2 overwrites a row T1 wrote: one of the writes is at risk of vanishing.

Each conflict imposes an order. In the single-version conflict model, a write by T1 followed by a conflicting read by T2 puts T1 before T2: draw an arrow `T1 → T2`. Add an edge for each ordered conflict to get a **precedence graph**. If the graph has no cycle, a topological order gives a serial schedule with the same conflict order. A cycle such as `T1 → T2 → T1` means the schedule is not conflict-serializable. Conflict serializability is a stricter test than general view serializability.

### Recoverability: the second axis

Serializability is about *order*. There is a second, independent axis about *abort*. Suppose T2 reads a value T1 wrote, then T1 aborts. T2 has now read something that officially never happened; if T2 has already committed, you cannot take it back, and the database is corrupt. Schedules form a hierarchy by how well they survive an abort:

- **Recoverable**: a transaction commits only after every transaction whose data it read has committed. The minimum bar.
- **Cascadeless**: transactions read only *committed* data, so one abort never drags others down with it (no cascading aborts).
- **Strict**: no transaction reads *or overwrites* uncommitted data. The strongest, and the cheapest to undo: rolling back is just restoring the before-image.

Strict two-phase locking keeps write locks through commit or abort.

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

Dirty reads and writes violate strict execution. Reading uncommitted data can also lead to an unrecoverable schedule if the reader commits first. The other rows show possible failures of serializability. The precedence graph orders conflicting data operations. The wait-for graph in section 4 records which transaction is waiting for another to release a resource.

## 2. Three mechanisms at three scales

![Latches, transaction locks, and MVCC protect different objects](assets/concurrency-control/01-three-layers.svg)

Start with account `42` in a leaf page. A **buffer pin** keeps the page in memory. While the executor reads or changes its bytes, a **latch** coordinates access to the page. The database can hold a **row lock** across several statements after it releases the page latch. An ordinary MVCC read uses the snapshot to choose a visible row version.

A process can release a latch as soon as it finishes the memory access. An update may hold the row lock until commit. The old version stays available until the database can reclaim it.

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

In a generic B+ tree, a reader descends from root to leaf. While it is at a branch, a concurrent writer splits the leaf the reader is heading toward. Without protection, the reader follows a stale child pointer into a page that is being rewritten.

The textbook fix is latch coupling (also called crab-walking). Acquire the child latch *before* releasing the parent. Hold both for one moment, just long enough that no concurrent writer can split the child without first taking out the parent's latch and finding the reader still there:

![Latch coupling on a B+ tree descent](./assets/concurrency-control/02-latch-coupling.svg)

Three steps. Step 1: reader S-latches the root. Step 2: reader S-latches the chosen branch, *then* releases the root. Step 3: reader S-latches the leaf, releases the branch, reads the row, releases the leaf. During each handoff the reader briefly holds both the parent and child latches. Tree implementations vary in when they need both.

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

Mixing them up is the source of a lot of bad mental models. In `pg_stat_activity`, `wait_event_type` distinguishes `LWLock` from `Lock`. The `wait_event` field names the particular wait within that type.

### Why latch contention can still bottleneck you

Latches are nanoseconds when uncontended, but they live on shared cache lines. Two cores updating the same latch word can spend substantial CPU time in coherence traffic or spinning. Measure the wait and CPU profile on the workload. The classic offenders:

- B+ tree root latch: every descent touches it. Modern engines use lock-free root caching (atomic pointer swap) to avoid this.
- **Buffer-pool eviction**: a global LRU is single-latched. PostgreSQL partitions the buffer-pool clock into many slots to spread the contention.
- **Lock manager itself**: the lock-table hash buckets are latched. A few hot rows mean many transactions queueing on one bucket.

The escape hatch when latches become the limit is lock-free data structures: compare-and-swap, hazard pointers, epoch-based reclamation. Modern in-memory engines (Hekaton, SILO) lean on these heavily.

### Latches and the CPU: where the nanoseconds actually go

The previous example needs shared and exclusive access to the page. This optional hardware detail explains why two cores can spend substantial CPU time acquiring that short-lived latch.

The "nanoseconds" figure assumes the cache line the latch lives on is already sitting in the acquiring core's L1. Under contention it isn't, and the gap between those two cases is the difference between a latch that disappears and a latch that dominates your profile. To reason about latch contention you have to drop one level, into the cache-coherence hardware.

A latch is, physically, a word in memory that cores mutate with atomic instructions (`LOCK XCHG`, `LOCK CMPXCHG` on x86). The hardware keeps those mutations coherent with the **MESI** protocol: every cache line is, in each core's cache, in one of four states, Modified, Exclusive, Shared, Invalid. When core A writes the latch word it must hold the line Modified, which forces every other core's copy to Invalid. When core B then touches the same word it takes a coherence miss, drags the line across the interconnect, and invalidates A in turn. Two cores fighting over one latch word bounce that line back and forth, cache-line bouncing, and each bounce costs tens to low-hundreds of nanoseconds, an order of magnitude more than the uncontended latch. The coherence traffic adds work even when the protected operation itself is short.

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

Three common variants differ in when a transaction can release locks and when it must acquire them.

![2PL phases: basic, strict, conservative](./assets/concurrency-control/03-2pl-phases.svg)

- **Basic 2PL**. Locks released in the shrinking phase as soon as they are no longer needed. Correct, but suffers from *cascading aborts*: if T1 releases a lock on row R and aborts later, every T2 that read T1's uncommitted write must also abort. Nobody uses pure basic 2PL.
- **Strict 2PL**. All X-locks held until COMMIT (S-locks may be released earlier in some implementations). Eliminates cascading aborts entirely, because nobody can read uncommitted writes: it produces the *strict* schedules from §1.2. Many engines hold write locks to commit while providing versioned reads. The isolation guarantee still depends on the read and range rules.
- **Conservative 2PL**. Acquire the entire declared lock set together before proceeding. Waiting without retaining a partial lock set prevents cycles among those locks, but requires you to know every lock you'll need up front. Useful for batch loaders and stored procedures that touch a predictable set of rows; rare in interactive workloads.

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

Strict 2PL forbids this by construction: T1's X-lock survives until `COMMIT`/`ROLLBACK`, so T2's `SELECT` *blocks* until T1 finishes. T2 can only ever read committed data, so there is nothing to cascade. The cost is reduced concurrency (T2 waits); the benefit is recoverability. In a locking read path, the reader pays that wait. MVCC can let an ordinary reader use an older committed version instead.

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

T1 wants to update account 42. It takes IX on the accounts table and X on row 42. T2 wants S on the whole accounts table. The lock manager checks T2's table S against T1's table IX. It knows T2 must wait without searching the table for a row X lock. Other writers can still take table IX and update different rows.

In practice you rarely name these modes; the engine takes them for you. A plain `SELECT` under MVCC takes none on the rows (it reads a snapshot). To take an explicit S or X lock you ask for it:

```sql
-- S-lock the row (other readers OK, writers block)
SELECT * FROM accounts WHERE id = 1 FOR SHARE;

-- Lock the row against conflicting writers. Ordinary snapshot reads can continue.
-- Keep the read and the dependent update in one transaction.
BEGIN;
SELECT balance FROM accounts WHERE id = 1 FOR UPDATE;   -- X-lock acquired here
UPDATE accounts SET balance = balance - 100 WHERE id = 1;
COMMIT;                                                  -- X-lock released here
```

PostgreSQL holds a relation-level lock for each referenced table and stores ordinary row lock information in tuple headers. A waiter on an updated tuple typically appears in `pg_locks` as waiting for the transaction ID of the current holder.

```sql
SELECT pid, locktype, relation::regclass, transactionid, mode, granted
FROM pg_locks
WHERE pid = ANY(:session_pids);
```

An `UPDATE` also takes a relation-level `RowExclusiveLock`, which conflicts with an `AccessExclusiveLock` such as one needed by some DDL. Use PostgreSQL's compatibility matrix for those modes. To identify the blocking backend, use `pg_blocking_pids(pid)`. [PostgreSQL lock modes](https://www.postgresql.org/docs/18/explicit-locking.html) · [PostgreSQL lock view](https://www.postgresql.org/docs/18/view-pg-locks.html).

### Granularity, predicate locks, and which index you touch

Locks can sit at row, page, or table level. The trade-off is the usual one:

- **Row locks**: maximum concurrency, maximum lock-table memory (one entry per locked row), high lock-manager overhead.
- **Page locks**: a write blocks unrelated rows on the same page. Cheap and rare in modern OLTP.
- **Table locks**: trivial overhead, terrible concurrency. Used for DDL (`ALTER TABLE`).

Most engines auto-escalate: hold too many row locks on the same table and the lock manager promotes to a table lock. SQL Server escalates around 5000 row locks per object. PostgreSQL does not escalate; it can lock millions of rows individually.

A subtler problem is the phantom from the §1 catalogue. A `SELECT * FROM users WHERE age BETWEEN 30 AND 40` returns rows that exist *now*. If that query, run twice in one transaction, must return the same rows, then no concurrent transaction may insert a new row matching the predicate in between. Row locks cannot prevent this because the row does not exist yet to be locked:

```
-- T1 (Read Committed, fresh snapshot for each ordinary read)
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

Two ordinary consistent reads at InnoDB Repeatable Read would reuse a snapshot and continue to see five rows. To prevent a conflicting insert while making a decision, use a compatible range-locking rule or a database constraint. Locks on the five existing rows leave new keys free.

- **Predicate locks**: lock the search condition. Theoretically clean, expensive to implement.
- **Gap locks**: lock the index *gaps* between existing keys. InnoDB does this with next-key locks (gap + the next index entry, taken together).
- **Range locks**: SQL Server's key-range locks for SERIALIZABLE isolation.

This is also the cause of a lot of mysterious InnoDB deadlocks: two transactions inserting "non-overlapping" rows that happen to fall in the same gap. Concretely, with an index on `users(age)` and existing keys `age = 20` and `age = 50`:

```
-- T1 (InnoDB, REPEATABLE READ)              -- T2
BEGIN;                                       BEGIN;
SELECT * FROM users WHERE age = 30           SELECT * FROM users WHERE age = 40
  FOR UPDATE;  -- locks the relevant gap (20,50)   FOR UPDATE;  -- SAME gap (20,50]
-- both succeed: gap locks can coexist,       -- so neither blocks yet

INSERT INTO users(age) VALUES (30);          INSERT INTO users(age) VALUES (40);
-- needs an insert-intention lock in the      -- needs insert-intention in the same
-- gap, but T2 holds the gap -> T1 waits      -- gap, but T1 holds it -> T2 waits
--                          DEADLOCK: ERROR 1213, InnoDB aborts one transaction
```

Neither row overlaps, `30` and `40` are distinct keys, yet both inserts target the same index gap between `20` and `50`, and the gap locks they each hold block the other's insert-intention lock. InnoDB's deadlock detector picks a victim and returns `ERROR 1213 (40001): Deadlock found`. The lesson: under InnoDB's default `REPEATABLE READ`, locking reads (`FOR UPDATE`/`FOR SHARE`) lock *ranges*, not just rows, and ranges collide far more often than rows do.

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

PostgreSQL checks for deadlock after a lock wait reaches `deadlock_timeout`. If it finds a cycle, it aborts one transaction:

```
ERROR:  deadlock detected
DETAIL: Process 18874 waits for ShareLock on transaction 4012; blocked by process 18901.
        Process 18901 waits for ShareLock on transaction 4011; blocked by process 18874.
HINT:   See server log for query details.
```

The fix is not a database setting, it's acquire locks in a consistent order. If both transactions always touch the lower `id` first, the cycle cannot form: whoever grabs row 1 wins, the other waits cleanly for row 1 and never holds row 2 ahead of it. The application uses consistent lock ordering. The lock set can still be acquired one row at a time.

Two strategies live in the field:

- **Detection.** Build the wait-for graph at runtime. Check for cycles when the engine’s detection policy calls for it. On finding one, abort a victim selected by the engine. The aborted transaction retries from the client.
- **Prevention.** Make cycles impossible at acquisition time. The two classic schemes both use transaction *age* as priority:
  - **Wait-die**: if T_old wants a lock T_young holds, T_old waits. If T_young wants a lock T_old holds, T_young dies (aborts and retries). The only wait edge goes from older to younger, so following a chain of waits cannot return to its starting transaction.
  - **Wound-wait**: if T_old wants a lock T_young holds, T_old wounds T_young (preempts the lock; T_young is aborted). If T_young wants a lock T_old holds, T_young waits. The wait edges go from younger to older. Keeping the original age on retry lets a transaction retain its priority.

Detecting a cycle across multiple nodes requires collecting wait edges across the network. Spanner describes wound-wait for lock conflicts. InnoDB can detect deadlocks and also has a configurable lock-wait timeout for prolonged waits.

### Inside the lock manager

Use this simplified lock-manager model to trace a request. A lock tag identifies a resource such as an account row. The hash selects a bucket that holds the entry and its queues.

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

The hash table and queues above are a model. `pg_locks` reports granted and waiting locks from PostgreSQL’s lock structures. An ordinary row holder usually appears through its transaction ID.

### Why 2PL alone is not enough for production

2PL serializes transactions correctly, but it pays for that correctness in contention. Every reader needs an S-lock; every writer needs an X-lock; S and X conflict; a hot row becomes a queue. Tail latency on the hot row collapses to the speed of the slowest writer. This is exactly the pathology that motivated the third layer.


## 5. MVCC: snapshot reads without blocking

Under strict 2PL, a reader and a writer on the same row block each other: the writer holds the X-lock, the reader's S-lock conflicts, and one of them waits. MVCC removes that wait with a single idea: a write does not overwrite the old value, it adds a new version next to it. The old version stays until no transaction can still need it. A reader and a writer on the same row now touch *different versions*, so neither waits for the other.

That immediately raises a question: if a row has several versions, which one does a given query read? The answer is the query's **snapshot**. The committed data visible when the statement or transaction snapshot was established, depending on the isolation level. A reader returns the newest version that was committed as of its snapshot and ignores anything committed later, no matter how many writers commit while it runs.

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

Reader A did not need a conflicting row read lock; ordinary table locks still apply. It simply kept reading the old row version that was current when its snapshot was taken. Under `READ COMMITTED` (PostgreSQL's default) each *statement* takes a fresh snapshot, so the second `SELECT` would have returned 2000. The same MVCC machinery, a different snapshot lifetime. That dial is the subject of §6.

### Version visibility and physical storage

[Isolation and MVCC, sections 5–6](01-transaction-isolation-and-mvcc.md#5-mvcc-every-row-is-a-chain-of-versions) derive PostgreSQL's tuple visibility checks and hint bits. You need that rule here: select the version visible to the statement or transaction snapshot, accounting for commit status and your own writes. An ordinary `SELECT` returns the visible version, not every physical version in the heap.

The remaining engine question is where those older versions live, because that determines the lookup and cleanup costs.

### Three places to keep the old version

Each engine needs a visibility rule, with engine-specific metadata. What differs between engines is *where they store the old versions*. There are three answers in production.

![Three storage strategies: PG-MVCC writes new tuples; InnoDB ships old images to undo](./assets/concurrency-control/07-three-storage-strategies.svg)

- **PostgreSQL** never overwrites. Every `UPDATE` inserts a new tuple in the heap with `xmin = my_txid`, edits the old tuple's `xmax` to `my_txid` in place, and sets a `t_ctid` pointer from old to new. Three versions of row 42 mean three tuples in the heap, all reachable via the index. Dead versions stay until `VACUUM` reclaims them.
- **InnoDB and Oracle** use undo information to reconstruct earlier row images. InnoDB's current record carries a `DB_ROLL_PTR` into its undo chain. SQL Server also uses row versions for row-versioned isolation, with storage depending on the database's recovery configuration.
- **RocksDB** retains versions in an LSM structure. Every write is a new entry tagged with a monotonically increasing sequence number. A reader at snapshot `S` scans the memtable and SSTables, finds all entries for the key, and returns the one with the largest sequence number `≤ S`. A tombstone with the largest qualifying seq number means "deleted." CockroachDB stores MVCC versions under timestamped keys. Spanner also uses timestamped versions, with TrueTime rather than HLC. Cassandra's timestamp conflict resolution is a separate mechanism and should not be treated as a transaction snapshot API.

### HOT updates: the optimization that saves PostgreSQL from itself

PostgreSQL's "new tuple per update" design carries an ugly tax. Every index on a table points into the heap, so a new heap tuple normally demands a new entry in *every* index, even indexes on columns that didn't change. Update one row's `last_seen` timestamp and you would ordinarily churn the primary-key index, the email index, and any others, for a column none of them reference.

**HOT** (Heap-Only Tuple) removes that tax in the common case. When an update (a) changes no column referenced by a non-summarizing index and (b) the new version fits on the *same heap page* as the old one, PostgreSQL can reuse the ordinary index entries. It writes the new tuple to the same heap page and links the old tuple to it through `t_ctid`. A reader follows the page-local chain and chooses a visible version. Summarizing indexes such as BRIN have separate maintenance rules.

A table setting can leave room for those versions. Keep some free space per page (`fillfactor < 100`) so HOT has room to land the new version on-page; a full page forces an off-page tuple and forfeits HOT. Updating a column referenced by an ordinary PostgreSQL index forfeits HOT. PostgreSQL 18 makes an exception for summarizing indexes such as BRIN. [PostgreSQL HOT](https://www.postgresql.org/docs/18/storage-hot.html). After adding an index, compare `n_tup_hot_upd` with `n_tup_upd` over the same workload interval to see whether the HOT proportion changed.

### What MVCC does *not* do

Once PostgreSQL keeps old row versions, an ordinary snapshot read can choose one without waiting for a concurrent row update to finish. The table lock for that read can still conflict with DDL. Writers to the same row still need ordering, and a range invariant needs its own protection.

| Concurrent operations | How they coordinate |
|---|---|
| Ordinary read and row update | The snapshot can use an older version. |
| Two updates to one row | The second writer may wait for the first, then recheck or abort according to isolation level. |
| Range read followed by an insert based on that range | Use a constraint, a locking strategy that covers the range, or Serializable dependency checking. |
| DDL and an ordinary read | Table locks coordinate incompatible changes. |
| Two processes accessing bytes on one page | Latches protect the in-memory structure. |

### Indexes route, headers judge

The connection between MVCC and the rest of the engine is one sentence:

> Indexes find candidate tuple versions. Tuple headers decide whether a transaction can see that version.

An index entry is a pointer. It says "row id=42 may live at `(page, slot)`." It does not say "this version is visible to your snapshot." The visibility check happens *after* the executor visits the candidate, by reading the tuple header at the target.

![Reader follows index pointers, then runs visibility per tuple](./assets/concurrency-control/09-index-router-header-judge.svg)

This is also where covering indexes get tricky in PostgreSQL. A covering index can carry the *returned column values* in its leaves (`INCLUDE`), but it does not carry per-version visibility state for every concurrent transaction. PostgreSQL closes that gap with a visibility map, two bits per heap page, all-visible and all-frozen. Index-only scans use the all-visible bit. Index-only scans are only truly heap-free when the page bit is set, and the bit is maintained by `VACUUM`. The chain "write-heavy table → vacuum behind → bit unset → index-only scan degrades to heap fetches" is the canonical PostgreSQL performance mystery.

### The cost: old versions must be stored, then cleaned up

MVCC trades storage and a cleanup process for ordinary snapshot reads that avoid conflicting row read locks. Every engine pays for that in a different way:

| Symptom | Engine | Underlying cost |
|---|---|---|
| Table grows 2–5× live size; seq scans slow | PostgreSQL | Heap bloat from dead tuples; autovacuum behind or a long transaction holds the horizon back. |
| Undo tablespace grows unbounded | InnoDB | Long reader prevents undo purge. |
| `ORA-01555 snapshot too old` | Oracle | Undo was reclaimed before the long reader was done. The mirror failure of the above. |
| `tempdb` runs out of space | SQL Server | Version store growth under RCSI. |
| Compaction backlog grows | RocksDB | Tombstones and superseded versions cannot be dropped because a snapshot is held open. |

In PostgreSQL, vacuum can reclaim a dead tuple once it is old enough that no transaction can need it. The cleanup horizon can depend on retained snapshots, assigned transaction IDs, and replication slots. Inspect the holder and compare cleanup throughput with the write rate.

InnoDB retains undo that a consistent read may still need. RocksDB may retain LSM entries visible to a held snapshot. A long reader can raise space or cleanup costs in all three engines. The retention policy and monitoring are specific to each one.

## 6. Isolation levels and engine choices

[Isolation and MVCC, sections 2–8](01-transaction-isolation-and-mvcc.md#2-the-four-anomalies) teach the anomalies, snapshot lifetimes, and the doctor write-skew example. Use those guarantees to choose a level before choosing an implementation.

For PostgreSQL, Read Committed refreshes the snapshot per statement. Repeatable Read retains a transaction snapshot and rejects some concurrent updates, but permits write skew. Serializable adds dependency tracking and may abort a transaction. Other engines implement these names differently; check the engine and version before transferring a conclusion.

For Alice's single-row debit, an atomic conditional update avoids a stale application-side read. For the rule that at least one doctor remains on call, disjoint row updates can still violate the shared invariant under snapshot isolation. That requires serializable execution or an explicit shared conflict, such as a constraint or guard row.

### Assigned seats, pools, and intervals

Seat `14C` has one authoritative row. Two customers request it simultaneously. Match `state = 'available'` and update the row to `held` with a new hold ID. Only one statement changes the row.

Suppose the winner gets hold `h7`. Checkout and expiry each lock the seat row and check that its current hold is `h7` and its current state is `held`. Checkout can change it to `confirming` before the database deadline. Expiry can release it at or after that deadline. If another buyer holds the seat as `h8`, the delayed `h7` action fails the hold-ID check. [Expiry-versus-confirm drill](../10-problems/07-scarce-resource-reservation.md#14-what-goes-wrong-and-how-to-recover).

An interchangeable pool has many eligible rows. `SELECT ... FOR UPDATE SKIP LOCKED` lets workers try to claim different rows. No row returned can mean that all candidates are locked for the moment. Check durable capacity before deciding that the pool is sold out.

An appointment protects an interval for one room. A half-open range such as `[10:00, 11:00)` leaves `11:00` free for the next appointment. A PostgreSQL range exclusion constraint can prevent overlapping committed intervals for that room. If the same physical room is required for a multi-night booking, verify and claim all nights on that room. [Booking walkthrough](../10-problems/07-scarce-resource-reservation.md) · [PostgreSQL locking clauses](https://www.postgresql.org/docs/18/sql-select.html#SQL-FOR-UPDATE-SHARE) · [PostgreSQL range constraints](https://www.postgresql.org/docs/18/rangetypes.html#RANGETYPES-CONSTRAINT).

## 7. Serializable Snapshot Isolation in the engine

PostgreSQL's **SSI** tracks reads using nonblocking SIREAD records. A write that changes data a concurrent transaction read creates a read-write antidependency. Two consecutive antidependencies can form a dangerous structure; transaction overlap and commit ordering also matter. PostgreSQL can abort before a full serialization cycle is established, so false positives are possible.

An index affects the footprint of this tracking. A selective scan can track fewer pages or tuples than a sequential scan; coarse tracking can create more apparent conflicts. This is why a query-plan change can affect serialization failures as well as execution time. SIREAD records can survive a reader's commit until overlapping transactions finish.

Handle SQLSTATE `40001` by retrying the entire transaction with fresh reads and bounded backoff. Keep external effects outside that retry loop unless they have a stable idempotency protocol. Section 8 now combines this read tracking with the physical latches, write locks, and version storage already introduced.

Source: [PostgreSQL Serializable isolation](https://www.postgresql.org/docs/18/transaction-iso.html#XACT-SERIALIZABLE).

## 8. How real engines compose the layers

Use account 42 to compare which part of an operation each engine handles locally. An index lookup, the need to order conflicting writes, and the reader's choice of version are separate decisions.

![PostgreSQL, InnoDB, and Spanner engine composition](assets/concurrency-control/10-engine-composition.svg)

| Engine | Versions of account 42 | Concurrent update |
|---|---|---|
| PostgreSQL | Stores tuples in the heap. A snapshot checks their transaction metadata. | A conflicting writer waits. At Read Committed, it can recheck the updated tuple. |
| InnoDB | Uses undo records to reconstruct the older version. | A locking read or update can lock the record or an index range, depending on the access path and isolation level. |
| Spanner | Uses timestamped versions and can serve a read at an appropriate timestamp. | Read-write transactions can use locking. Their commit order also depends on timestamp assignment and commit-wait. |

In a distributed database, the process still protects its own in-memory pages. The cross-node problem is coordinating ownership, writes, and reads across replicas or ranges. [Consensus, Leases, and Fencing](05-consensus-leases-and-fencing.md) starts with who can write to one protected shard. [Distributed Transactions](03-distributed-transactions.md) builds from participants on multiple shards.

## 9. Adjacent techniques worth naming

This optional comparison describes other ways to choose or validate transaction order.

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
- **Deterministic execution**. Set transaction order early. Calvin can use deterministic locking to enforce the order. A single-threaded partition in VoltDB can execute its local transactions in order. Some designs need read and write sets up front to schedule the work.

The thing to internalize: most engines layer mechanisms. PostgreSQL is MVCC for reads + Strict 2PL row locks for writes + LWLocks for memory + SSI for `SERIALIZABLE`. "MVCC database" is a useful shorthand but a misleading description of what is actually running. The cleanest proof of that is to run a single statement through every layer in order, which is the next chapter.


## 10. Life of an UPDATE: BEGIN to VACUUM

Account 42 has balance 1000. At PostgreSQL Read Committed, run `UPDATE accounts SET balance = balance - 100 WHERE id = 42`. Follow the update through the heap, commit, and cleanup.

1. `BEGIN`: assign nothing yet. `BEGIN` does almost nothing visible. PostgreSQL usually assigns a permanent transaction ID lazily when the transaction needs it, for example to write a row. A function such as `pg_current_xact_id()` can explicitly request one.

2. **Snapshot.** The statement opens by taking a snapshot (section 5): the `xmin` horizon, `xmax`, and the `xip` list of in-flight transactions. This freezes which versions the statement may see.

3. Index search → buffer manager → latch. The planner chose an index scan on `accounts_pkey`. The executor uses relation locks and accesses index pages through the buffer manager. It pins buffers and takes the internal latches required by the access method. Generic latch coupling in §3 shows why a handoff may need a short overlap. The leaf entry says row 42 lives at heap `(page, slot)`.

4. Heap fetch → visibility check. The executor visits the heap tuple and runs the visibility check (section 5) against the snapshot, consulting hint bits or the commit log. It finds the live version: `balance = 1000`.

5. **Row lock.** This is a write, so before modifying anything the transaction takes a row-level X lock on tuple 42 (strict 2PL, §4) and, having now written, needs an assigned `xid`. The relation lock was acquired before the row update. If another transaction already holds tuple 42's X lock, this one joins the wait queue in the lock manager (§4.5) and sleeps; the deadlock detector starts watching the new wait-for edge. At Read Committed, PostgreSQL can recheck the changed version against the update's predicate. This path is called **EvalPlanQual**. If the other writer changed 1000 to 950 and committed while this update waited, the debit subtracts from 950 and writes 850. Without the competing write, the running example below produces 900.

6. Create the new version. The engine writes a new heap tuple (`xmin = my_xid`, `balance = 900`), stamps the old tuple's `xmax = my_xid`, and links `t_ctid` old → new. If no indexed column changed and the page has room, this is a HOT update (section 5) and no index entry is written; otherwise a fresh `accounts_pkey` entry is added. The pages are X-latched only for the instant of the write, then released.

7. **WAL.** Before the change is allowed to reach disk, its redo record is appended to the write-ahead log: "on page P, slot S, the tuple changed thus." This is the durability layer; its mechanics, log records, full-page writes, checkpoints, ARIES redo/undo, live in `database-storage-engines.md` §11 and §24. The one fact concurrency needs from it: the WAL record exists now, but it is *not yet guaranteed on disk*.

8. `COMMIT`, and its ordering is the part people miss.
   1. A commit record is appended to the WAL.
   2. The WAL up to that record is flushed (`fsync`), unless `synchronous_commit = off` trades durability for latency. This flush is the millisecond in "why is COMMIT slow"; group commit amortizes it by batching many transactions into one `fsync` (mechanics in §11 of the storage-engines note).
   3. For a synchronously durable commit, the required WAL flush precedes publication of the commit. Later snapshots can see it. A previously acquired snapshot can still select an older version.
   4. The lock manager wakes the wait queues for every lock the transaction held and releases them (strict 2PL releases at commit, §4.1).

   With `synchronous_commit = off`, a change can become visible before its WAL is flushed. A crash can lose that change.

9. The old version is superseded and still present. The pre-update tuple (`balance = 1000`, `xmax = my_xid`) is invisible to every new snapshot. It still occupies its slot because an older transaction’s snapshot might need it. Storage hasn't moved.

10. **`VACUUM`, later.** Eventually autovacuum visits the page and applies the horizon test (section 5): is the dead tuple's `xmax` older than the oldest snapshot any session still holds? If yes, it reclaims the line pointer and updates the free space and visibility maps. If a long-running transaction is holding the horizon back, the tuple waits and the table bloats. This is the back half of MVCC's bill, paid asynchronously.

A slow update can spend time at several of these steps. Use the wait type and table statistics to locate the step before changing it.


## 11. Where contention actually comes from

The layers also partition the ways a system falls over. When throughput collapses, the symptom usually points straight at one layer, and pointing at the wrong one wastes a day, because the fixes don't transfer. The map:

| Symptom in production | Layer | What's actually happening | First move |
|---|---|---|---|
| One row, many writers, latency cliff | Lock (2PL) | Every writer queues on the row's X lock. Throughput is bounded by roughly one divided by the mean exclusive lock hold time. | Shorten the holding transaction. Partition or append only if the write path can still enforce the invariant. |
| `wait_event_type = LWLock`, high CPU in spinlocks | Latch | Cores bouncing a hot cache line, buffer-pool partition, lock-table bucket, WAL insert (§3.5). | Partition the structure; spread the key; pad against false sharing. |
| Table bloats, reads slow, autovacuum "behind" | MVCC | A long transaction pins the `xmin` horizon; versions still needed by that snapshot cannot be reclaimed (section 5). | Check `backend_xmin`, `backend_xid`, and retention from slots before choosing how to clear the blocker. |
| SERIALIZABLE workload aborting often | SSI | Dangerous-structure false positives, perhaps after SIREAD escalation under read volume (section 7). | Add retry-on-`40001`; shrink the read footprint; or use explicit `FOR UPDATE`. |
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
Writes to one row serialize, so use mean exclusive hold time to estimate the row's throughput limit (sections 4 and 11). Shorten transactions first. Sharding an approximate metric can spread the writes. A strict inventory limit needs each accepted reservation to consume durable capacity, for example through non-overlapping allocations to shards.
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
Reclamation can only free versions older than the oldest snapshot anyone might still read, so an old retained snapshot can delay cleanup across tables (section 5). An idle session can retain a transaction snapshot or assigned transaction ID; a Read Committed read-only statement normally releases its statement snapshot. Inspect `backend_xmin` and `backend_xid`. Cap transaction age, alert on the oldest open transaction, and never leave a transaction open across a user interaction or an external API call.
</details>

### A first SELECT after a bulk load does write I/O

Signal: a read-only query dirties pages and generates WAL.

<details><summary>Cause and fix</summary>
Expected, and worth recognizing so you do not chase it: the visibility check must consult each version's commit status, and the engine caches that answer in the tuple header as hint bits so later reads skip the lookup (section 5). The first reader after a load pays the cost of setting them for everyone.
</details>

### An update suddenly costs far more than it used to

Signal: write latency and WAL volume step up after a schema or query change; index writes appear where there were none.

<details><summary>Cause and fix</summary>
A heap-only update became a full one. Updating no indexed column and fitting on the same page lets the engine skip every index write and keep the new version in the page (section 5). Compare increases in `n_tup_hot_upd` and `n_tup_upd` over equivalent intervals. A lower HOT proportion can account for extra index maintenance. If HOT is unchanged, check plan changes and ordinary index write costs separately.
</details>

### An invariant breaks while every transaction reports success

Signal: a business rule is violated in the data, no errors anywhere, and the isolation level is REPEATABLE READ or Oracle SERIALIZABLE.

<details><summary>Cause and fix</summary>
Write skew (sections 6 and 7). Two transactions read an overlapping set, each wrote a different row, and because their write sets did not overlap, first-committer-wins had nothing to reject. Snapshot isolation permits this by construction. Either move to true serializable, or materialize the conflict so the two transactions do write the same row and the engine can see it.
</details>

### Serializable transactions start failing under read-heavy load

Signal: serialization-failure errors rising with read volume rather than write volume.

<details><summary>Cause and fix</summary>
SSI can abort a transaction when overlapping read and write dependencies may prevent a serial order (section 7). A wider read footprint can increase aborts. Write locks can still cause waits. Narrow the read footprint with better indexes so fewer rows are tracked, and make sure every serializable transaction sits inside a retry loop, because an abort here is a normal outcome rather than a bug.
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
| "What does serializable actually mean?" | The correctness target. | The result is equivalent to *some* serial order of the transactions. For conflict serializability, the precedence graph has no cycle. |
| "Why does a latch get slow if it's 'just nanoseconds'?" | Hardware. | Under contention the cache line bounces between cores (MESI), each bounce tens-to-hundreds of ns. That's the spinlock CPU. False sharing and NUMA make it worse. |
| "Why does PostgreSQL need 2PL if it has MVCC?" | Reads vs writes. | MVCC handles reads non-blockingly. Two writers to the same row still need mutual exclusion; that's the row X-lock under strict 2PL. MVCC replaced read locking, not write locking. |
| "What is actually in a snapshot?" | Snapshot internals. | Not a copy of the DB. Three fields: xmin horizon, xmax, and the list of in-progress xids (xip). Visibility is arithmetic against those. |
| "Why do hint bits exist?" | Visibility cost. | A reader can cache a transaction’s status in the tuple header so later readers can skip the status lookup. Setting a hint bit may dirty the page. |
| "What is a HOT update?" | PG heap optimization. | The new version fits on the same heap page and the update leaves columns used by ordinary indexes unchanged. Readers can follow the on-page chain from the existing index entry. PostgreSQL 18 treats summarizing indexes such as BRIN separately. |
| "RC vs RR vs Snapshot, what changes?" | Isolation levels. | RC: fresh snapshot per statement. RR: one snapshot per txn. Snapshot Isolation: RR that also blocks phantoms and lost updates but still permits write skew. |
| "What is write skew, and which level stops it?" | The SI gap. | Two txns read an overlapping set, each writes a different row, together breaking an invariant. First-committer-wins misses it (writes don't overlap). A Serializable transaction, shared guard, or database constraint can prevent it. |
| "Do PostgreSQL SERIALIZABLE reads take locks?" | SSI / SIREAD. | An ordinary SELECT takes a table lock against incompatible DDL and can set nonblocking SIREAD records. SSI may abort when dependencies, overlap, and commit order indicate a possible anomaly. |
| "Why isn't PostgreSQL's REPEATABLE READ the same as ANSI's?" | Naming traps. | PG's RR is Snapshot Isolation, which (unlike ANSI) prevents phantoms. Oracle's SERIALIZABLE is also only SI, so it still allows write skew. |
| "InnoDB has weird deadlocks on inserts / on different columns. Why?" | Gap & index locks. | Next-key locks cover the gap before an index entry, so non-overlapping inserts into one gap conflict. And a secondary-key write also locks the clustered-index row, so two txns using different indexes can lock the same rows in opposite order. |
| "Why does a long SELECT slow down INSERTs on the same table?" | MVCC cleanup. | The SELECT pins the xmin horizon. Dead tuples (PG) or undo (InnoDB) can't be reclaimed. Inserts aren't slow because of the SELECT; they're slow because cleanup stopped. |
| "Walk an UPDATE from BEGIN to VACUUM." | Whole-stack synthesis. | Snapshot and index lookup → tuple visibility → write exclusion → new tuple and WAL → commit → cleanup after old snapshots no longer need the previous tuple. Synchronous commit waits for the required durability before acknowledging. |

Mistakes that cost points: saying MVCC means readers never block writers and stopping there, without noting writers still block writers; calling REPEATABLE READ serializable; describing write skew as a lost update; proposing serializable without a retry loop; and explaining a latch with deadlock-detection language.

### Apply the mechanism

A new index improves reads but write throughput drops. Separate latch contention, row-lock waits, loss of HOT updates, and SSI aborts. Choose evidence that distinguishes them before proposing a change. Explain your choice aloud with a drawing in 90 seconds, including the invariant, source of truth, and failure behavior.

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
| WAL and commit | Synchronous commit waits for WAL durability | Group commit can share a flush. Asynchronous commit can acknowledge sooner. |
| Background cleanup | Background I/O | Dead-tuple churn |


| Engine | Latch primitive | Lock model | MVCC variant | Default / strongest isolation |
|---|---|---|---|---|
| PostgreSQL | LWLock + spinlock | Strict 2PL row locks + advisory locks; cycle detection | New heap version + xmin/xmax + VACUUM | READ COMMITTED / SERIALIZABLE (SSI) |
| InnoDB | rw_lock_t + mutex | Strict 2PL row + next-key gap locks; detection + 50 s timeout | In-place + undo log + purge | REPEATABLE READ / SERIALIZABLE |
| Oracle | latch + mutex | Strict 2PL row locks; cycle detection | In-place + UNDO tablespace | READ COMMITTED / SERIALIZABLE (= SI) |
| SQL Server | latch + spinlock | Strict 2PL row + key-range locks; detection | Row version store for row-versioned isolation | READ COMMITTED / SERIALIZABLE |
| RocksDB | Local synchronization | TransactionDB locks or OptimisticTransactionDB checks conflicts | Sequence-numbered entries | Snapshot reads. Transaction guarantees depend on the API and options. |
| Spanner / CockroachDB | Local synchronization with Paxos / Raft replication | Engine-specific locked or provisional writes | Timestamped versions. TrueTime in Spanner and HLC in CockroachDB. | Check the engine’s documented isolation modes. |


| Term | Meaning |
|---|---|
| Schedule | The interleaving of several transactions' reads and writes that the engine actually executed. |
| Serializability | A schedule is serializable if its result equals some serial (one-at-a-time) order of the same transactions. An acyclic precedence graph characterizes conflict serializability. |
| Precedence graph | One node per transaction, one edge per conflict, pointing in the forced order. A cycle rules out conflict serializability for that schedule. |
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
| Write skew | Two transactions read an overlapping set and write different rows, jointly breaking an invariant. Serializable execution or a shared constraint or guard can prevent it. |
| SSI / SIREAD | Serializable Snapshot Isolation. Nonblocking SIREAD records record a transaction’s read footprint. Dependencies, overlap, and commit order determine when a possible anomaly requires an abort. |
| WAL | Write-ahead log; redo records written before pages, flushed at commit. Mechanics in storage-engines §11/§24. |
| VACUUM / Purge / Compaction | Per-engine cleanup that reclaims versions past the global xmin horizon. |
| Wait-die / Wound-wait | Age-based deadlock-prevention schemes used in distributed databases. |
| HLC / TrueTime | Cross-node version timestamps; HLC = physical + logical counter, TrueTime = a bounded-uncertainty clock with commit-wait. |

## 16. Related Notes

- [Transaction Isolation and MVCC](01-transaction-isolation-and-mvcc.md): the same machinery approached from the anomalies, with the visibility rule and `VACUUM` worked through in detail.
- [Consensus, Leases, and Fencing](05-consensus-leases-and-fencing.md) explains which writer a protected destination accepts when ownership can move.
- [Distributed Transactions](03-distributed-transactions.md) explains atomic outcomes and cross-shard snapshots once one operation spans several participants.
- [Idempotency Tokens](04-idempotency-tokens.md): the claim-then-write pattern, which is this note's first-committer-wins at the request layer.
- [Database Storage Engines](../04-storage/03-database-storage-engines.md) for the on-disk form of version chains and undo records.
- [Write-Ahead Logging and Crash Recovery](../04-storage/02-write-ahead-logging.md) for group commit and recovery.
- [Index Fundamentals](../03-data-modeling/07-index-fundamentals.md) and [Operating Indexes](../03-data-modeling/10-operating-indexes.md): the B+ tree that section 3's latches protect, and the covering-index and visibility-map interaction.
