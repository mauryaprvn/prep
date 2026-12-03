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

The interleaved reads and writes of two transactions form a **schedule**. A serializable schedule has the same observations and effects as a possible serial order. [Transaction Isolation and MVCC](01-transaction-isolation-and-mvcc.md) derives this rule from Alice's two debits and draws a dependency graph for the doctor example in its section 8. This section builds the same graph from individual reads and writes, because the locking rules in section 4 are designed around it.

### Conflicts and the precedence graph

Two operations in different transactions conflict when they access the same item and at least one writes. Their order constrains a schedule.

- **write-read (WR)**: T2 reads a row T1 wrote. If T1 hasn't committed, this is a dirty read.
- **read-write (RW)**: T2 writes a row T1 already read, so T1's read is now stale.
- **write-write (WW)**: T2 overwrites a row T1 wrote, so T1's write can be lost.

Each conflict fixes an order: whichever operation ran first puts its transaction first. If T1 wrote `x` and T2 then read `x`, any equivalent serial order must run T1 before T2, so draw an arrow `T1 → T2`. Add an arrow for each conflict to get a **precedence graph**. If the graph has no cycle, sorting it topologically gives a serial order with the same conflicts. A cycle means no serial order fits, and the schedule is not **conflict-serializable**.

Here is Alice's lost update as a schedule on one item `x`, her balance:

```text
T1: r(x)=100                      T1 → T2  (RW: T1 read x, then T2 wrote it)
T2: r(x)=100                      T2 → T1  (RW: T2 read x, then T1 wrote it)
T2: w(x)=70                       T2 → T1  (WW: T2 wrote x, then T1 wrote it)
T1: w(x)=70
```

The arrows `T1 → T2` and `T2 → T1` form a cycle, which matches the result in Transaction Isolation and MVCC: neither serial order produces $70. Some schedules that fail this test still produce a serial result by coincidence, but engines enforce conflict serializability because they can check it from the operations alone.

### Recoverability: the second axis

Serializability is about order. A second, independent property is about aborts. Suppose T2 reads a value T1 wrote, then T1 aborts. T2 has read a value that was never committed. If T2 has already committed, the engine can't undo it, and T2's results rest on data that the database now says never existed. Schedules form a hierarchy by how well they survive an abort:

- **Recoverable**: a transaction commits only after every transaction whose data it read has committed. The minimum bar.
- **Cascadeless**: transactions read only *committed* data, so one abort never drags others down with it (no cascading aborts).
- **Strict**: no transaction reads *or overwrites* uncommitted data. This is the strongest level and the cheapest to undo, because rolling back T1 only has to restore T1's before-images. No other transaction has built on them.

Section 4 shows how strict two-phase locking produces strict schedules by holding write locks until commit or abort.

### The anomaly catalogue

Each classic anomaly breaks one of the two properties. Later sections refer back to this table:

| Anomaly | What happens | Axis it violates |
|---|---|---|
| Dirty write | T2 overwrites a row T1 wrote but hasn't committed. If T1 aborts, restoring T1's before-image erases T2's write. | recoverability |
| Dirty read | T2 reads a row T1 wrote but hasn't committed; T1 then aborts, so T2 read a value that was never committed. | recoverability |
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

Latches are needed even when only one transaction is running, because the database's own background processes share the same memory. A `SELECT` reads page P from a buffer-pool slot. At the same time the checkpointer copies P to disk, and the eviction code looks for a slot to reuse. If the eviction code replaced P while the `SELECT` was halfway through it, the `SELECT` would read bytes from two different pages. Latches on the slot and the page stop that.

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

Three steps. Step 1: reader S-latches the root. Step 2: reader S-latches the chosen branch, *then* releases the root. Step 3: reader S-latches the leaf, releases the branch, reads the row, releases the leaf. During each handoff the reader briefly holds both the parent and child latches.

Readers acquire S-latches; writers (insert/split) acquire X-latches. Because S and X are incompatible, a split blocks until the reader is past, and a reader blocks until the split finishes. A reader never follows a pointer into a page that is halfway through a split.

PostgreSQL's B-tree avoids even the brief overlap. It follows the Lehman and Yao design, where every page has a link to its right sibling. A reader releases the parent before latching the child. If a split moved its key to a new right sibling in that gap, the reader sees that the key is beyond the page's high key and follows the right link. Each reader holds one latch at a time.

### Latches versus locks

| | Latch | Lock |
|---|---|---|
| Protects | A physical in-memory structure (page, slot) | A logical resource (row, range, table) |
| Held for | One operation (microseconds) | A whole transaction (microseconds to seconds) |
| Scope | Single thread / single statement | Whole transaction |
| Deadlock handling | None; the engine designer ensures consistent acquisition order | Detection or prevention; victim aborts |
| Granted by | The buffer manager, the access-method code | The lock manager |
| Modes | Usually S / X | S / X plus IS / IX / SIX, plus predicate / gap |
| Failure cost | Corrupted memory, segfault | Wrong query result |

In `pg_stat_activity`, `wait_event_type` distinguishes a latch wait (`LWLock`) from a lock wait (`Lock`). The `wait_event` field names the particular wait within that type.

### Why latch contention can still bottleneck you

Latches are nanoseconds when uncontended, but they live on shared cache lines. Two cores updating the same latch word can spend substantial CPU time in coherence traffic or spinning. Measure the wait and CPU profile on the workload. The classic offenders:

- **The B+ tree root.** Every descent latches it. Even a shared latch writes to the latch word to record the new reader, so every core descending the tree pulls the root's latch line into its cache.
- **The buffer mapping table.** Every page lookup checks a hash table of which page is in which slot. PostgreSQL splits it into 128 partitions, each with its own LWLock, so lookups for different pages rarely touch the same latch.
- **The lock manager.** The lock-table hash buckets are latched. A few hot rows mean many transactions queueing on one bucket.

When a latch is still the limit after partitioning, the remaining option is a lock-free data structure built on compare-and-swap, with hazard pointers or epoch-based reclamation to free memory safely. In-memory engines such as Hekaton and Silo use these heavily.

> [!NOTE]
> Why a nanosecond latch can dominate a CPU profile: a latch is a word that cores change with atomic instructions, and the cache-coherence protocol (MESI) lets only one core hold that cache line for writing. When two cores alternate on one latch, the line moves between their caches on every acquisition (**cache-line bouncing**), at tens to hundreds of nanoseconds each. Engines spin on latches rather than sleep because the wait is usually shorter than a context switch. They pad hot latches to their own 64-byte line, because two unrelated latches on one line bounce as if they were one (false sharing), and they partition hot structures per CPU socket on multi-socket machines. Lock-free designs such as the Bw-Tree (Hekaton), Masstree, and Silo remove the shared latch word, but none has replaced the latched B+ tree in mainstream disk engines.

Latches keep one operation safe. The next layer keeps a whole *transaction* safe.


## 4. Two-Phase Locking: transactional safety in microseconds to seconds

A latch protects bytes for one CPU instruction's worth of time. A lock protects a logical resource (a row, a range of rows, a table) for the lifetime of a transaction. The protocol that says how to acquire and release these locks safely is Two-Phase Locking (2PL).

Every transaction has a **growing phase**, in which it acquires locks but never releases any, and a **shrinking phase**, in which it releases locks but never acquires any. The moment between the two, when the transaction holds all its locks, is its **lock point**.

This rule keeps the precedence graph from section 1 acyclic. An arrow `T1 → T2` exists only if T1 touched an item first and T2 later took a conflicting lock on it, which T2 could do only after T1 released its lock. T1 releases only after its lock point, so T1's lock point comes before T2's. Every arrow points from an earlier lock point to a later one, and a cycle would need some transaction's lock point to come before itself. So every schedule 2PL allows is conflict-serializable, and the lock points give the serial order. The rest of this section covers the machinery that makes the rule practical.

### The three variants you actually see

Three common variants differ in when a transaction can release locks and when it must acquire them.

![2PL phases: basic, strict, conservative](./assets/concurrency-control/03-2pl-phases.svg)

- **Basic 2PL**. Locks released in the shrinking phase as soon as they are no longer needed. Correct, but suffers from *cascading aborts*: if T1 releases a lock on row R and aborts later, every T2 that read T1's uncommitted write must also abort. Nobody uses pure basic 2PL.
- **Strict 2PL**. All X-locks held until COMMIT (S-locks may be released earlier in some implementations). This eliminates cascading aborts, because nobody can read or overwrite uncommitted writes: it produces the strict schedules from section 1. Many engines hold write locks to commit while providing versioned reads. The isolation guarantee still depends on the read and range rules.
- **Conservative 2PL**. Acquire the entire declared lock set together before proceeding. Waiting without retaining a partial lock set prevents cycles among those locks, but requires you to know every lock you'll need up front. Useful for batch loaders and stored procedures that touch a predictable set of rows; rare in interactive workloads.

The cascading-abort problem is concrete. Imagine basic 2PL released T1's X-lock on the row right after the `UPDATE`, before commit:

```sql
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

Some engines escalate: hold too many row locks on the same table and the lock manager replaces them with one table lock to save memory. SQL Server escalates at around 5,000 locks on one object. PostgreSQL never escalates, because it records an ordinary row lock in the tuple header (the `xmax` field from Transaction Isolation and MVCC) rather than in the shared lock table, so locking a million rows costs no lock-table memory.

The phantom from the section 1 catalogue is harder. A `SELECT * FROM users WHERE age BETWEEN 30 AND 40` returns rows that exist *now*. If that query, run twice in one transaction, must return the same rows, then no concurrent transaction may insert a new row matching the predicate in between. Row locks cannot prevent this because the row does not exist yet to be locked:

```sql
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

```sql
-- T1 (InnoDB, REPEATABLE READ)              -- T2
BEGIN;                                       BEGIN;
SELECT * FROM users WHERE age = 30           SELECT * FROM users WHERE age = 40
  FOR UPDATE;  -- no row: gap lock on (20,50)    FOR UPDATE;  -- same gap (20,50)
-- both succeed: gap locks can coexist,       -- so neither blocks yet

INSERT INTO users(age) VALUES (30);          INSERT INTO users(age) VALUES (40);
-- needs an insert-intention lock in the      -- needs insert-intention in the same
-- gap, but T2 holds the gap -> T1 waits      -- gap, but T1 holds it -> T2 waits
--                          DEADLOCK: ERROR 1213, InnoDB aborts one transaction
```

Neither row overlaps, `30` and `40` are distinct keys, yet both inserts target the same index gap between `20` and `50`, and the gap locks they each hold block the other's insert-intention lock. InnoDB's deadlock detector picks a victim and returns `ERROR 1213 (40001): Deadlock found`. Under InnoDB's default `REPEATABLE READ`, locking reads (`FOR UPDATE`, `FOR SHARE`) also lock the gaps around the keys they search, and two transactions searching nearby keys can collide even when they never touch the same row.

In InnoDB, the index you search also decides which locks you take. InnoDB stores the row itself in the clustered index (keyed by primary key), and every secondary-index entry stores the primary key, not a heap pointer. So a lookup by a secondary key takes locks in *two* indexes:

- `WHERE id = 5` (primary key) → locks one record in the clustered index. Clean.
- `WHERE email = 'a@b.com'` (secondary key) → locks the matching secondary-index record and then the clustered-index record it points to: two locks, two indexes, in that order.
- A range scan on a secondary index takes next-key locks on the *secondary* index, gaps included.

Two transactions that modify the same rows through *different* indexes, one by `id`, one by `email`, can therefore grab the same two clustered-index locks in opposite orders and deadlock, even though neither statement mentions the other's column. The fix is the consistent lock ordering described under Deadlock below, and you can only apply it once you know that a secondary-key write also takes a clustered-index lock.

### Deadlock: definition, detection, prevention

Two transactions hold locks each wants. Neither can progress. That is a deadlock, and it is structurally a cycle in the wait-for graph:

![Deadlock: cycle in wait-for graph, with detection and prevention strategies](./assets/concurrency-control/04-deadlock.svg)

The usual trigger is two transactions locking the same two rows in opposite order, as in the transfer from Transaction Isolation and MVCC, section 4:

```sql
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

```text
ERROR:  deadlock detected
DETAIL: Process 18874 waits for ShareLock on transaction 4012; blocked by process 18901.
        Process 18901 waits for ShareLock on transaction 4011; blocked by process 18874.
HINT:   See server log for query details.
```

The fix belongs in the application: acquire locks in a consistent order. If both transfers always update the lower `id` first, the cycle cannot form. Whichever transaction locks row 1 first proceeds, and the other waits for row 1 without holding row 2. The locks are still taken one row at a time; only their order is fixed.

Two strategies live in the field:

- **Detection.** Build the wait-for graph at runtime. Check for cycles when the engine’s detection policy calls for it. On finding one, abort a victim selected by the engine. The aborted transaction retries from the client.
- **Prevention.** Make cycles impossible at acquisition time. The two classic schemes both use transaction *age* as priority:
  - **Wait-die**: if T_old wants a lock T_young holds, T_old waits. If T_young wants a lock T_old holds, T_young dies (aborts and retries). The only wait edge goes from older to younger, so following a chain of waits cannot return to its starting transaction.
  - **Wound-wait**: if T_old wants a lock T_young holds, T_old wounds T_young (preempts the lock; T_young is aborted). If T_young wants a lock T_old holds, T_young waits. The wait edges go from younger to older. Keeping the original age on retry lets a transaction retain its priority.

Detecting a cycle across multiple nodes requires collecting wait edges across the network. Spanner describes wound-wait for lock conflicts. InnoDB can detect deadlocks and also has a configurable lock-wait timeout for prolonged waits.

### Inside the lock manager

Use this simplified lock-manager model to trace a request. A lock tag identifies a resource such as an account row. The hash selects a bucket that holds the entry and its queues.

```text
lock table  (hash on object id)
   bucket 7  ──►  LOCKTAG(rel=accounts, tuple=42)
                     granted:  [ T1: X ]
                     waiting:  [ T2: X ] → [ T3: S ]      (FIFO)
   bucket 8  ──►  LOCKTAG(rel=orders, tuple=99)
                     granted:  [ T4: S , T5: S ]
                     waiting:  [ ]
```

Every object carries two queues: a granted list (transactions currently holding the lock, in mutually compatible modes) and a wait queue (blocked transactions, in arrival order). To acquire a lock, a transaction hashes the lock tag to a bucket, latches the bucket, and checks the granted list for a conflict using the compatibility matrix above. With no conflict it joins the granted list. With a conflict it joins the wait queue and sleeps. To release, it removes itself from the granted list and wakes the head of the wait queue if that request is now compatible. The bucket latch is where the latch layer and the lock layer meet.

This structure explains two behaviors:

- The bucket latch is its own bottleneck. This is the lock-manager item from the latch-contention list in section 3: a few very hot rows hash to a few buckets, and every transaction touching them serializes on that bucket's latch. PostgreSQL spreads the table across 16 partitions (`NUM_LOCK_PARTITIONS`), each with its own latch, so unrelated hot rows usually land in different partitions.
- The wait queue is where fairness and deadlock live. The deadlock detector described above walks exactly these edges: T2 waits-for T1 because T1 sits in `granted` ahead of T2 in `waiting`. FIFO ordering is also what stops a steady stream of S-lockers from starving a queued X-locker: a waiting X at the head blocks newly arriving S requests behind it instead of letting them jump onto the granted list.

The hash table and queues above are a model. `pg_locks` reports granted and waiting locks from PostgreSQL’s lock structures. An ordinary row holder usually appears through its transaction ID.

### Why 2PL alone is not enough for production

Under pure 2PL, every reader takes an S-lock and every writer an X-lock, and the two conflict. A report that reads a million rows holds S-locks on all of them until it commits, and every writer to any of those rows waits behind it. A writer holding an X-lock makes every reader of that row wait in turn. MVCC removes the reader-writer half of that waiting.


## 5. MVCC: snapshot reads without blocking

Under strict 2PL, a reader and a writer on the same row block each other: the writer holds the X-lock, the reader's S-lock conflicts, and one of them waits. MVCC removes that wait with a single idea: a write does not overwrite the old value, it adds a new version next to it. The old version stays until no transaction can still need it. A reader and a writer on the same row now touch *different versions*, so neither waits for the other.

If a row has several versions, the query's **snapshot** decides which one it reads. A snapshot records which transactions had committed when it was taken, at the start of each statement or of the whole transaction depending on the isolation level. A reader returns the newest version that was committed as of its snapshot and ignores anything committed later, no matter how many writers commit while it runs.

![Snapshot isolation: two readers, two snapshots, one row, different answers](./assets/concurrency-control/06-snapshot-timeline.svg)

Writer W begins at t=100 and commits at t=120. Reader A took its snapshot at t=110, before W committed, so it reads the old value for its whole life. Reader B took its snapshot at t=125, after W committed, so it reads the new value. Both can be running at the same wall-clock instant; the snapshot decides what each one sees, not the wall clock.

In SQL, the snapshot is pinned by the isolation level. Under `REPEATABLE READ`, a reader keeps the same snapshot for its whole transaction even as writers commit underneath it:

```sql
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

Reader A took no row lock; only the ordinary table lock that every query takes applied. It kept reading the old row version that was current when its snapshot was taken. Under `READ COMMITTED` (PostgreSQL's default) each *statement* takes a fresh snapshot, so the second `SELECT` would have returned 2000. The machinery is the same, and only the snapshot's lifetime differs. Section 6 covers how to choose between the levels.

### Version visibility and physical storage

[Isolation and MVCC, sections 5–6](01-transaction-isolation-and-mvcc.md#5-mvcc-every-row-is-a-chain-of-versions) derive PostgreSQL's tuple visibility checks and hint bits. You need that rule here: select the version visible to the statement or transaction snapshot, accounting for commit status and your own writes. An ordinary `SELECT` returns the visible version, not every physical version in the heap.

The remaining engine question is where those older versions live, because that determines the lookup and cleanup costs.

### Three places to keep the old version

Each engine needs a visibility rule, with engine-specific metadata. What differs between engines is *where they store the old versions*. There are three answers in production.

![Three storage strategies: PG-MVCC writes new tuples; InnoDB ships old images to undo](./assets/concurrency-control/07-three-storage-strategies.svg)

- **PostgreSQL** never overwrites row data. Every `UPDATE` inserts a new tuple in the heap with `xmin = my_txid`, sets the old tuple's `xmax` to `my_txid` in place, and sets a `t_ctid` pointer from old to new. Three versions of row 42 mean three tuples in the heap. Dead versions stay until `VACUUM` reclaims them.
- **InnoDB and Oracle** update the row in place and copy the before-image to an undo log. InnoDB's current record carries a `DB_ROLL_PTR` into its undo chain, and a reader with an older snapshot follows that chain back to the version it may see. SQL Server keeps row versions for its snapshot-based isolation in `tempdb`, or in the database itself when Accelerated Database Recovery is on.
- **RocksDB** retains versions in an LSM structure. Every write is a new entry tagged with a monotonically increasing sequence number. A reader at snapshot `S` scans the memtable and SSTables, finds all entries for the key, and returns the one with the largest sequence number `≤ S`. A tombstone with the largest qualifying seq number means "deleted." CockroachDB stores MVCC versions under timestamped keys, ordered by a hybrid logical clock (HLC). Spanner also uses timestamped versions, assigned with TrueTime.

### HOT updates

PostgreSQL's new-tuple-per-update design has a cost on indexed tables. Every index entry points at a heap location, so a new heap tuple normally needs a new entry in every index, even indexes on columns that didn't change. Updating one row's `last_seen` timestamp would add entries to the primary-key index, the email index, and any others.

**HOT** (heap-only tuple) updates avoid that cost in the common case. When an update (a) changes no column referenced by a non-summarizing index and (b) the new version fits on the *same heap page* as the old one, PostgreSQL can reuse the ordinary index entries. It writes the new tuple to the same heap page and links the old tuple to it through `t_ctid`. A reader follows the page-local chain and chooses a visible version. Summarizing indexes such as BRIN have separate maintenance rules.

A table setting can leave room for those versions. Keep some free space per page (`fillfactor < 100`) so HOT has room to land the new version on-page; a full page forces an off-page tuple and forfeits HOT. Updating a column referenced by an ordinary PostgreSQL index forfeits HOT. Since PostgreSQL 16, columns covered only by summarizing indexes such as BRIN don't count. [PostgreSQL HOT](https://www.postgresql.org/docs/18/storage-hot.html). After adding an index, compare `n_tup_hot_upd` with `n_tup_upd` over the same workload interval to see whether the HOT proportion changed.

### What MVCC leaves to other mechanisms

Once PostgreSQL keeps old row versions, an ordinary snapshot read can choose one without waiting for a concurrent row update to finish. The table lock for that read can still conflict with DDL. Writers to the same row still need ordering, and a range invariant needs its own protection.

| Concurrent operations | How they coordinate |
|---|---|
| Ordinary read and row update | The snapshot can use an older version. |
| Two updates to one row | The second writer may wait for the first, then recheck or abort according to isolation level. |
| Range read followed by an insert based on that range | Use a constraint, a locking strategy that covers the range, or Serializable dependency checking. |
| DDL and an ordinary read | Table locks coordinate incompatible changes. |
| Two processes accessing bytes on one page | Latches protect the in-memory structure. |

### Index entries and visibility

An index finds candidate tuple versions, and the tuple header decides whether a transaction can see each one. An index entry is a pointer. It says "row id=42 may live at `(page, slot)`." It does not say "this version is visible to your snapshot." The visibility check happens *after* the executor visits the candidate, by reading the tuple header at the target.

![Reader follows index pointers, then runs visibility per tuple](./assets/concurrency-control/09-index-router-header-judge.svg)

This is also where covering indexes get tricky in PostgreSQL. A covering index can carry the *returned column values* in its leaves (`INCLUDE`), but it does not carry per-version visibility state for every concurrent transaction. PostgreSQL closes that gap with a visibility map, two bits per heap page, all-visible and all-frozen. Index-only scans use the all-visible bit. An index-only scan skips the heap only for pages whose bit is set, and `VACUUM` is what sets it. On a write-heavy table where vacuum falls behind, the bits stay unset and an index-only scan turns back into heap fetches. `EXPLAIN (ANALYZE)` reports these as `Heap Fetches`.

### The cost: old versions must be stored, then cleaned up

MVCC trades storage and a cleanup process for ordinary snapshot reads that avoid conflicting row read locks. Every engine pays for that in a different way:

| Symptom | Engine | Underlying cost |
|---|---|---|
| Table grows 2–5× live size; seq scans slow | PostgreSQL | Heap bloat from dead tuples; autovacuum behind or a long transaction holds the horizon back. |
| Undo tablespace grows unbounded | InnoDB | Long reader prevents undo purge. |
| `ORA-01555 snapshot too old` | Oracle | Undo was reclaimed before the long reader was done. The mirror failure of the above. |
| `tempdb` runs out of space | SQL Server | Version store growth under RCSI. |
| Compaction backlog grows | RocksDB | Tombstones and superseded versions cannot be dropped because a snapshot is held open. |

The same cause sits under every row: a long-running reader keeps old versions alive. [Transaction Isolation and MVCC, section 9](01-transaction-isolation-and-mvcc.md#9-vacuum-dead-tuples-and-the-long-transaction-hazard) works through PostgreSQL's cleanup horizon and how to find the session holding it.

## 6. Isolation levels and engine choices

[Transaction Isolation and MVCC](01-transaction-isolation-and-mvcc.md#3-the-ansi-levels-and-where-they-diverge-from-practice) covers what each level guarantees and how PostgreSQL implements it. This section applies the mechanisms from sections 4 and 5 to three reservation shapes that appear in design problems.

### Assigned seats, pools, and intervals

Seat `14C` is one row in `seats(seat_id, state, hold_id, hold_expires_at)`. Two customers request it at the same moment, and each runs:

```sql
UPDATE seats
   SET state = 'held', hold_id = $1, hold_expires_at = now() + interval '10 minutes'
 WHERE seat_id = '14C' AND state = 'available';
```

This is the atomic conditional update from Transaction Isolation and MVCC. The second request waits on the first's row lock, rechecks `state = 'available'` against the committed row, finds `held`, and updates zero rows.

Suppose the winner's hold ID is `h7`. When payment starts, checkout runs `UPDATE seats SET state = 'confirming' WHERE seat_id = '14C' AND hold_id = 'h7' AND state = 'held' AND hold_expires_at > now()`. An expiry job runs `UPDATE seats SET state = 'available', hold_id = NULL WHERE seat_id = '14C' AND hold_id = 'h7' AND state = 'held' AND hold_expires_at <= now()`. Both statements lock the row, so they run one after the other, and whichever runs second finds its condition false. Both also check the hold ID, so a delayed job for `h7` can't touch the seat after it has been released and held again as `h8` by another buyer. [When checkout and expiry happen together](../10-problems/07-scarce-resource-reservation.md#when-checkout-and-expiry-happen-together).

An interchangeable pool, such as 200 general-admission tickets, has many eligible rows. If every buyer runs `SELECT ... WHERE state = 'available' LIMIT 1 FOR UPDATE`, they all pick the same first row and queue on its lock. Adding `SKIP LOCKED` makes each buyer skip rows another transaction has locked and take the next free one. An empty result then means only that every remaining candidate is locked at that instant, so check the count of available rows before telling the buyer the pool is sold out.

An appointment protects an interval for one room. A half-open range such as `[10:00, 11:00)` leaves `11:00` free for the next appointment. A PostgreSQL range exclusion constraint can prevent overlapping committed intervals for that room. If a multi-night booking promises a specific room, verify and claim every night on that room. If the rooms are identical and chosen at check-in, nightly counts are enough for each guest to stay in one room. [Rooms, dates and times](../10-problems/07-scarce-resource-reservation.md#18-dates-and-times) · [PostgreSQL locking clauses](https://www.postgresql.org/docs/18/sql-select.html#SQL-FOR-UPDATE-SHARE) · [PostgreSQL range constraints](https://www.postgresql.org/docs/18/rangetypes.html#RANGETYPES-CONSTRAINT).

## 7. Serializable Snapshot Isolation in the engine

[Transaction Isolation and MVCC, section 8](01-transaction-isolation-and-mvcc.md#8-serializable-snapshot-isolation) explains PostgreSQL's **SSI** from the doctor example. In engine terms, SIREAD entries live in the lock manager from section 4, but they never block. A write that changes data a concurrent transaction read records a read-write edge. Two consecutive edges form a dangerous structure, and PostgreSQL aborts a participant when overlap and commit order mean the structure could close into a cycle. It aborts before a full cycle exists, so false positives are possible.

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

This optional section names other ways to choose or validate transaction order. Mainstream disk-based OLTP engines use the three layers above, so these appear mostly in specialized and distributed systems.

- **Optimistic Concurrency Control (OCC)**. No locks during execution; record reads and writes in a private workspace; at commit, validate that nothing the transaction read has changed; abort and retry on conflict. SQL Server's in-memory OLTP (Hekaton), FoundationDB, and the application-level `WHERE version = ?` update all use it. It's cheap when conflicts are rare and wastes most of its work when they are common, because every conflict throws away a completed transaction. The application-level version is the compare-and-swap update from Transaction Isolation and MVCC, section 4:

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
- **Serializable Snapshot Isolation (SSI)**. Section 7 covers it: MVCC plus runtime read-write dependency tracking, which is how PostgreSQL detects write skew without locking reads.
- **Timestamp Ordering (T/O)**. Every operation gets a timestamp; an operation that would execute "out of order" relative to an existing read or write timestamp aborts. Used as a building block in distributed systems (Spanner's commit-wait, CockroachDB's HLC ordering).
- **Deterministic execution**. Set transaction order early. Calvin can use deterministic locking to enforce the order. A single-threaded partition in VoltDB can execute its local transactions in order. Some designs need read and write sets up front to schedule the work.

Production engines layer these mechanisms. PostgreSQL uses MVCC for reads, strict 2PL row locks for writes, LWLocks for memory, and SSI for `SERIALIZABLE`. Calling it an "MVCC database" describes only the read path. The next section runs one statement through every layer in order.


## 10. Life of an UPDATE: BEGIN to VACUUM

Account 42 has balance 1000. At PostgreSQL Read Committed, run `UPDATE accounts SET balance = balance - 100 WHERE id = 42`. Follow the update through the heap, commit, and cleanup.

1. **`BEGIN`.** Nothing visible happens yet. PostgreSQL usually assigns a permanent transaction ID lazily when the transaction needs it, for example to write a row. A function such as `pg_current_xact_id()` can explicitly request one.

2. **Snapshot.** The statement opens by taking a snapshot ([Transaction Isolation and MVCC, section 6](01-transaction-isolation-and-mvcc.md#6-the-visibility-rule)): the `xmin` horizon, `xmax`, and the `xip` list of in-flight transactions. This fixes which versions the statement may see.

3. Index search → buffer manager → latch. The planner chose an index scan on `accounts_pkey`. The executor uses relation locks and accesses index pages through the buffer manager. It pins each buffer and latches each page while it reads it. PostgreSQL's B-tree holds one page latch at a time and follows right links if a concurrent split moved the key (section 3). The leaf entry says row 42 lives at heap `(page, slot)`.

4. Heap fetch → visibility check. The executor visits the heap tuple and runs the visibility check (section 5) against the snapshot, consulting hint bits or the commit log. It finds the live version: `balance = 1000`.

5. **Row lock.** This is a write, so the transaction needs an assigned `xid` and an exclusive row lock on tuple 42 (strict 2PL, section 4). PostgreSQL records the lock by writing its `xid` into the tuple's `xmax`. If another transaction already holds the row, this one waits on that transaction's ID through the lock manager (section 4) and sleeps; the deadlock detector starts watching the new wait-for edge. At Read Committed, PostgreSQL can recheck the changed version against the update's predicate. This path is called **EvalPlanQual**. If the other writer changed 1000 to 950 and committed while this update waited, the debit subtracts from 950 and writes 850. Without the competing write, the running example below produces 900.

6. Create the new version. The engine writes a new heap tuple (`xmin = my_xid`, `balance = 900`), stamps the old tuple's `xmax = my_xid`, and links `t_ctid` old → new. If no indexed column changed and the page has room, this is a HOT update (section 5) and no index entry is written; otherwise a fresh `accounts_pkey` entry is added. The pages are X-latched only for the instant of the write, then released.

7. **WAL.** Before the change is allowed to reach disk, its redo record is appended to the write-ahead log: "on page P, slot S, the tuple changed thus." This is the durability layer; [Write-Ahead Logging and Crash Recovery](../04-storage/02-write-ahead-logging.md) covers log records, full-page writes, checkpoints, and recovery. The one fact concurrency needs from it: the WAL record exists now, but it is *not yet guaranteed on disk*.

8. **`COMMIT`**, in this order:
   1. A commit record is appended to the WAL.
   2. The WAL up to that record is flushed (`fsync`), unless `synchronous_commit = off` trades durability for latency. This flush is usually the slowest part of a commit; group commit shares one `fsync` among many concurrent transactions.
   3. For a synchronously durable commit, the required WAL flush precedes publication of the commit. Later snapshots can see it. A previously acquired snapshot can still select an older version.
   4. The lock manager wakes the wait queues for every lock the transaction held and releases them (strict 2PL releases at commit, section 4).

   With `synchronous_commit = off`, a change can become visible before its WAL is flushed. A crash can lose that change.

9. The old version is superseded and still present. The pre-update tuple (`balance = 1000`, `xmax = my_xid`) is invisible to every new snapshot. It still occupies its slot because an older transaction’s snapshot might need it. Storage hasn't moved.

10. **`VACUUM`, later.** Eventually autovacuum visits the page and applies the horizon test (section 5): is the dead tuple's `xmax` older than the oldest snapshot any session still holds? If yes, it reclaims the line pointer and updates the free space and visibility maps. If a long-running transaction is holding the horizon back, the tuple waits and the table bloats. This is the back half of MVCC's bill, paid asynchronously.

A slow update can spend time at several of these steps. Use the wait type and table statistics to locate the step before changing it.


> [!IMPORTANT]
> Latches protect memory for one operation, locks protect rows for a whole transaction, and versions let readers avoid both. To diagnose a slowdown, first name which of the three it is waiting on.

## 11. Where contention actually comes from

Each layer fails in its own way, and the fix for one layer does nothing for another. When throughput collapses, match the symptom to a layer first:

| Symptom in production | Layer | What's actually happening | First move |
|---|---|---|---|
| One row, many writers, latency cliff | Lock (2PL) | Every writer queues on the row's X lock. Throughput is bounded by roughly one divided by the mean exclusive lock hold time. | Shorten the holding transaction. Partition or append only if the write path can still enforce the invariant. |
| `wait_event_type = LWLock`, high CPU in spinlocks | Latch | Cores bouncing a hot cache line, buffer-pool partition, lock-table bucket, WAL insert (section 3). | Partition the structure; spread the key; pad against false sharing. |
| Table bloats, reads slow, autovacuum "behind" | MVCC | A long transaction pins the `xmin` horizon; versions still needed by that snapshot cannot be reclaimed (section 5). | Check `backend_xmin`, `backend_xid`, and retention from slots before choosing how to clear the blocker. |
| SERIALIZABLE workload aborting often | SSI | Dangerous-structure false positives, perhaps after SIREAD escalation under read volume (section 7). | Add retry-on-`40001`; shrink the read footprint; or use explicit `FOR UPDATE`. |
| Periodic write-latency spikes | Durability / MVCC | Checkpoint or WAL `fsync` storm, or a vacuum/freeze pass. | Spread checkpoints; throttle vacuum. |
| Deadlocks on "unrelated" rows | Lock (2PL) | Gap / next-key locks, or secondary→clustered index lock ordering (section 4), colliding. | Consistent lock order; narrower ranges; reconsider isolation level. |

A latch problem and a lock problem both look like "slow" on a coarse dashboard. Partitioning a buffer pool does nothing for a hot-row lock queue, and shortening transactions does nothing for cache-line bouncing, so check `wait_event_type` before choosing a fix.


## 12. Incidents

Each symptom below names the layer it comes from. Establish the layer first, because latch, lock, and MVCC problems look similar on a latency graph. Incidents about table bloat, long transactions, hint-bit writes, write skew, and serialization failures are in [Transaction Isolation and MVCC, section 10](01-transaction-isolation-and-mvcc.md#10-incidents).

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

### An update suddenly costs far more than it used to

Signal: write latency and WAL volume step up after a schema or query change; index writes appear where there were none.

<details><summary>Cause and fix</summary>
A heap-only update became a full one. Updating no indexed column and fitting on the same page lets the engine skip every index write and keep the new version in the page (section 5). Compare increases in `n_tup_hot_upd` and `n_tup_upd` over equivalent intervals. A lower HOT proportion can account for extra index maintenance. If HOT is unchanged, check plan changes and ordinary index write costs separately.
</details>

## 13. What this does not solve

- MVCC does not remove write locking. It replaced read locking, so two writers to one row still serialize under an exclusive lock, and the contended-row ceiling in section 11 is unaffected by it.
- Snapshot isolation does not give serializability. Its write-write check rejects transactions whose write sets overlap, and in write skew the two transactions write different rows, so the check never fires.
- Serializable does not remove the need for a retry loop. Both implementations reach it by rejecting transactions, through deadlock victims under 2PL and through aborted pivots under SSI, so an application without retries converts correctness into user-visible errors.
- Latches do not detect deadlock. They are not transactional and have no wait-for graph, so a latch ordering bug hangs the process rather than producing an error. Ordering latch acquisition is a code-level invariant.
- A level name does not tell you the guarantee. PostgreSQL's REPEATABLE READ is snapshot isolation and prevents phantoms the standard permits; Oracle's SERIALIZABLE is snapshot isolation and still allows write skew. Read the engine's documentation rather than the level's name.
- Background cleanup does not return space to the filesystem by default. It makes space reusable inside the table, so a table that has already bloated usually needs a rewrite.
- None of this crosses machines. Every mechanism here assumes one engine with one clock and one lock table; [Distributed Transactions](03-distributed-transactions.md) picks up where that assumption ends.

## 14. In an interview

Name the layer before the mechanism. Asking whether a symptom is a latch problem, a lock problem, or a visibility problem rules out most explanations at once, and it stops you from reaching for MVCC to explain a write-contention problem.


| Prompt | What they are testing | Crisp answer |
|---|---|---|
| "What's the difference between a latch and a lock?" | Layer separation. | Latch: in-memory mutex, nanoseconds, no deadlock detection. Lock: transactional, microseconds-to-seconds, deadlock-detected. Latches protect bytes; locks protect transactions. |
| "Why does a latch get slow if it's 'just nanoseconds'?" | Hardware. | Under contention the cache line bounces between cores (MESI), each bounce tens-to-hundreds of ns. That's the spinlock CPU. False sharing and NUMA make it worse. |
| "Why does PostgreSQL need 2PL if it has MVCC?" | Reads vs writes. | MVCC handles reads non-blockingly. Two writers to the same row still need mutual exclusion; that's the row X-lock under strict 2PL. MVCC replaced read locking, not write locking. |
| "What is a HOT update?" | PG heap optimization. | The new version fits on the same heap page and the update leaves columns used by ordinary indexes unchanged. Readers can follow the on-page chain from the existing index entry. Since PostgreSQL 16, columns covered only by summarizing indexes such as BRIN don't block HOT. |
| "InnoDB has weird deadlocks on inserts / on different columns. Why?" | Gap & index locks. | Next-key locks cover the gap before an index entry, so non-overlapping inserts into one gap conflict. And a secondary-key write also locks the clustered-index row, so two txns using different indexes can lock the same rows in opposite order. |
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


## 16. Related Notes

![The boundary each consistency note covers](assets/consistency-series/series-map.svg)

- [Transaction Isolation and MVCC](01-transaction-isolation-and-mvcc.md): the same machinery approached from the anomalies, with the visibility rule and `VACUUM` worked through in detail.
- [Consensus, Leases, and Fencing](05-consensus-leases-and-fencing.md) explains which writer a protected destination accepts when ownership can move.
- [Distributed Transactions](03-distributed-transactions.md) explains atomic outcomes and cross-shard snapshots once one operation spans several participants.
- [Idempotency Tokens](04-idempotency-tokens.md): the claim-then-write pattern, which uses a unique-index conflict to let exactly one request win, the same way the write-write check lets one transaction win.
- [Database Storage Engines](../04-storage/03-database-storage-engines.md) for the on-disk form of version chains and undo records.
- [Write-Ahead Logging and Crash Recovery](../04-storage/02-write-ahead-logging.md) for group commit and recovery.
- [Index Fundamentals](../03-data-modeling/07-index-fundamentals.md) and [Operating Indexes](../03-data-modeling/10-operating-indexes.md): the B+ tree that section 3's latches protect, and the covering-index and visibility-map interaction.
