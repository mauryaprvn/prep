# Transaction Isolation and MVCC

Alice has $100. Two concurrent requests each debit $30. Both read $100, compute $70, and write $70. The correct final balance is $40, but one debit has overwritten the other. This is a lost update: successful writes can still violate an application invariant.

The application takes two trips to the database. It reads the balance, calculates a replacement value, then sends a separate write. Each trip commits independently in **autocommit** mode. The business rule that both debits must count is an **invariant**, a condition the operation has to preserve.

```go
func Debit(ctx context.Context, db *sql.DB, accountID string, amount int64) error {
    // 1. Read the current balance.
    var balance int64
    err := db.QueryRowContext(ctx,
        `SELECT balance FROM accounts WHERE id = $1`, accountID).Scan(&balance)
    if err != nil { return err }

    if balance < amount {
        return errors.New("insufficient funds")
    }

    // 2. Subtract the amount and write it back.
    _, err = db.ExecContext(ctx,
        `UPDATE accounts SET balance = $1 WHERE id = $2`,
        balance - amount, accountID)
    return err
}
```

![Two $30 debits read the same balance before either writes, so the second overwrites the first](assets/transaction-isolation-and-mvcc/01-lost-update.svg)

The second write uses a value read before the first write committed. The database accepts both statements because neither statement alone violates a constraint. You need to protect the entire read-modify-write, or express the debit as one atomic conditional update. To choose the protection, first define what a correct concurrent execution means.

## 1. Serializability, the correctness target

A **serial execution** runs one transaction to completion before starting the next. A concurrent execution is **serializable** if its reads and effects match a possible serial execution.

| Serial order | First debit | Second debit | Final balance |
|---|---|---|---|
| A, then B | $100 → $70 | $70 → $40 | $40 |
| B, then A | $100 → $70 | $70 → $40 | $40 |

The observed $70 balance matches neither row. Both debits used the same initial value. For this test, treat each debit as the operation that should happen all at once. The opening code splits each debit into two database transactions. A stronger isolation level only governs the statements you put in the same transaction.

**Strict serializability** adds a real-time rule. Suppose Alice's debit commits and returns at 10:00:01. A new request starts at 10:00:02 and reads the old $100 balance. That history could be explained by putting the read before the debit in serial order. Strict serializability forbids that ordering because the debit finished before the read began.

## 2. The four anomalies

Three read phenomena appear in the SQL isolation-level table. Start with lost update as well because it explains Alice's result.

### Anomaly 1: Lost Update

Two transactions read the same value, both compute a modification based on what they read, and both write back. The second write overwrites the first using a value computed from now-stale data. The effect of the first write is lost, even though it committed.

```text
T1: Debit Alice $30                T2: Debit Alice $30
─────────────────────────────────  ─────────────────────────────────
SELECT balance → 100
                                   SELECT balance → 100
                                   compute 100 - 30 = 70
                                   UPDATE balance = 70  ✓ commit
compute 100 - 30 = 70
UPDATE balance = 70  ✓ commit      (alice is now $70, should be $40)
```

A relative update inside the database can use the value it holds when it performs the write. An absolute value computed by the application can already be stale.

### Anomaly 2: Dirty Read

One transaction reads a value that another transaction has written but not yet committed. If the writer then rolls back, the reader has acted on data that, officially, never existed in the database.

```text
T1: Refund $50 to Alice            T2: Email Alice her balance
─────────────────────────────────  ─────────────────────────────────
BEGIN
UPDATE balance = balance + 50
(alice's balance row now shows
 150 to readers allowed to see uncommitted data)
                                   BEGIN
                                   SELECT balance → 150
                                   send_email("Your balance: $150")
                                   COMMIT
ROLLBACK  ← refund failed
(alice's balance is back to 100,
 but the email said $150)
```

PostgreSQL maps a request for Read Uncommitted to Read Committed. The dirty-read schedule above requires an engine and isolation level that expose uncommitted data.

### Anomaly 3: Non-Repeatable Read

One transaction reads a row, a second transaction updates that row and commits, and the first transaction re-reads the same row and sees a different value, inside its own transaction. The same SELECT on the same row, at two different moments in the same transaction, returns two different answers.

```text
T1: Compute interest on Alice      T2: Alice deposits $200
─────────────────────────────────  ─────────────────────────────────
BEGIN
SELECT balance → 100
(start computing 100 * 0.05)
                                   BEGIN
                                   UPDATE balance = 100 + 200 = 300
                                   COMMIT
SELECT balance → 300
(now confused: do I apply
 5% to 100 or to 300?)
COMMIT
```

If the computation needs one view of multiple rows, choose a transaction snapshot or a mechanism that protects the relevant invariants. Saving one field locally only preserves that field.

### Anomaly 4: Phantom Read

One transaction runs a query matching a *predicate*, `WHERE status='pending'`, `WHERE created_at > yesterday`, anything that returns a set of rows. A second transaction inserts a new row matching that predicate and commits. The first transaction re-runs its query and sees a row that wasn't there before, a "phantom" that appeared mid-transaction.

```text
T1: Count pending orders           T2: New customer places order
─────────────────────────────────  ─────────────────────────────────
BEGIN
SELECT COUNT(*) FROM orders
  WHERE status='pending' → 1247
                                   BEGIN
                                   INSERT INTO orders
                                     (status, ...) VALUES
                                     ('pending', ...)
                                   COMMIT
SELECT COUNT(*) FROM orders
  WHERE status='pending' → 1248
(within the same transaction,
 two different answers to
 the same query)
COMMIT
```

A phantom is a change in the result set of a predicate. An insert, delete, or update can change which rows match. A stable snapshot hides changes committed after the snapshot. Locking engines can protect the relevant key range if concurrent writers must also be prevented from changing it.

### The vocabulary, compressed

Side by side, each anomaly reduces to one line:

| Anomaly | What you read | What another transaction did | What you saw |
|---|---|---|---|
| Lost Update | A row's value | Wrote a new value based on the same read | Your write overwritten by theirs |
| Dirty Read | A row's value | Wrote it (but didn't commit) | A value that may not exist after rollback |
| Non-Repeatable Read | A row's value | Updated it and committed | A different value on re-read |
| Phantom Read | A set of rows by predicate | Inserted a new matching row | A new row on re-query |

Section 7 uses write skew to show why a stable view can still allow two concurrent decisions to break an invariant.

## 3. The ANSI levels, and where they diverge from practice

The SQL level names give a minimum contract. The engine can provide stronger guarantees.

| Isolation level | Dirty read | Non-repeatable read | Phantom read |
|---|---|---|---|
| Read Uncommitted | Possible | Possible | Possible |
| Read Committed | Prevented | Possible | Possible |
| Repeatable Read | Prevented | Prevented | Possible |
| Serializable | Prevented | Prevented | Prevented |

The first three rows describe the named phenomena. Serializable also requires an execution equivalent to a serial one. The classical table has no lost-update column. Two PostgreSQL Read Committed transactions can each read $100, calculate $70, and write $70 without rereading a row or seeing uncommitted data.

### What the engines provide

| Engine | Default and normal reads | Stronger level |
|---|---|---|
| PostgreSQL 18 | Read Committed gives a fresh snapshot to each ordinary statement. | Repeatable Read gives a transaction snapshot and rejects conflicting writes to the same row. Concurrent phantom reads are prevented, while write skew remains possible. Serializable adds SSI. |
| MySQL 8.4 InnoDB | Repeatable Read uses the snapshot established by the first consistent read for other consistent reads in the transaction. Locking reads and writes follow index-locking rules. | Serializable uses shared locking reads for plain reads in a multi-statement transaction. The locking path differs from a PostgreSQL transaction snapshot. |
| Oracle | Read Committed gives statement-level read consistency. | Oracle's named Serializable mode gives a transaction-level consistent view and rejects conflicting updates to rows changed since the transaction began. Disjoint writes can still produce the write skew illustrated in section 7. |

Run `SHOW transaction_isolation;` in PostgreSQL to check the transaction’s setting. When you need to protect a specific invariant, choose the database operation and the scope it covers. [PostgreSQL 18 isolation](https://www.postgresql.org/docs/18/transaction-iso.html) · [MySQL 8.4 isolation](https://dev.mysql.com/doc/refman/8.4/en/innodb-transaction-isolation-levels.html) · [Oracle concurrency and consistency](https://docs.oracle.com/en/database/oracle/oracle-database/23/cncpt/data-concurrency-and-consistency.html).

## 4. Fixing Alice: pessimistic and optimistic

The database already has the balance that Alice's debit needs. Put the limit and the subtraction in the same statement.

```sql
UPDATE accounts
   SET balance = balance - $1
 WHERE id = $2 AND balance >= $1;
```

Validate that the amount is positive and that it uses the same integer units as the balance. After a successful statement, one updated row means the debit applied. Zero rows means the account is missing or the balance was too low. Use the returned row count only after checking the execution error. At PostgreSQL Read Committed, a writer that waits on a concurrent update rechecks the condition on the updated row. With two $30 debits, the first statement changes $100 to $70 and the second changes $70 to $40. If both attempted $70, only the first would match the balance check.

Use a locking read when application work needs to inspect the row before deciding what to write. Use a version check when the application reads state outside the write transaction and can recompute after a conflict. The three snippets show alternative implementations. If a service mixes write paths, the version-checked path requires every balance writer to advance the version.

### Pessimistic: SELECT ... FOR UPDATE

Put the read, decision, and write in one transaction. On PostgreSQL at Read Committed, `SELECT ... FOR UPDATE` locks the selected row until commit or rollback. A conflicting writer waits. An ordinary read can still see the last committed version allowed by its snapshot.

```go
func Debit(ctx context.Context, db *sql.DB, accountID string, amount int64) error {
    tx, err := db.BeginTx(ctx, &sql.TxOptions{Isolation: sql.LevelReadCommitted})
    if err != nil { return err }
    defer tx.Rollback() // no-op if we Commit; safety net if we return early.

    // 1. Read the balance AND lock the row. Any concurrent debit will block here.
    var balance int64
    err = tx.QueryRowContext(ctx,
        `SELECT balance FROM accounts WHERE id = $1 FOR UPDATE`,
        accountID).Scan(&balance)
    if err != nil { return err }

    if balance < amount {
        return errors.New("insufficient funds")
    }

    // 2. Subtract the amount and write it back. We're holding the lock, so safe.
    _, err = tx.ExecContext(ctx,
        `UPDATE accounts SET balance = $1 WHERE id = $2`,
        balance - amount, accountID)
    if err != nil { return err }

    return tx.Commit()
}
```

Re-run Alice's timeline with this version of the code:

```text
T1: Debit Alice $30                T2: Debit Alice $30
─────────────────────────────────  ─────────────────────────────────
BEGIN
SELECT ... FOR UPDATE → 100
(holds row lock on alice)
                                   BEGIN
                                   SELECT ... FOR UPDATE
                                   ← BLOCKED waiting on T1's lock
balance >= 30? yes
UPDATE balance = 70
COMMIT
(releases row lock)
                                   ← unblocks
                                   → 70
                                   balance >= 30? yes
                                   UPDATE balance = 40
                                   COMMIT
(alice is now $40, correct)
```

T2 gets the updated $70 only after T1 releases the lock. T2 then computes and writes $40. Every debit using this read-modify-write path must acquire that lock before reading.

All successful debits on one account hold the same row lock in turn. If each holds it for 50 ms on average, the account can sustain at most about 20 debits per second before queueing, retries, and other costs. Network calls and waits inside the transaction add to that lock time.

There's a second hazard: deadlocks. Two transactions that lock multiple rows in different orders can deadlock. Imagine a transfer: `Transfer(alice, bob, 30)` locks alice then bob; concurrently `Transfer(bob, alice, 30)` locks bob then alice. Each is holding what the other wants. PostgreSQL checks for deadlock after the configured lock wait. If it detects a cycle, it aborts one transaction. The classic prevention is to always lock rows in a consistent order (e.g., by account ID, lexicographically), which works but requires every code path that locks multiple rows to remember the rule.

### Optimistic: a version column and a conditional UPDATE

The application reads a `version` column, then performs a conditional update. It holds no lock between the read and update. The update itself can wait on a concurrent writer.

```sql
ALTER TABLE accounts ADD COLUMN version BIGINT NOT NULL DEFAULT 0;
```

The handler reads a balance and its version together. The update changes the balance only if the current version matches, then increments it. Every path that changes the balance must increment that version in the same write. If another path changes the balance and leaves the version alone, a stale debit can still pass the check.

```go
func Debit(ctx context.Context, db *sql.DB, accountID string, amount int64) error {
    const maxAttempts = 5
    backoff := 10 * time.Millisecond

    for attempt := 0; attempt < maxAttempts; attempt++ {
        var balance int64
        var version int64
        err := db.QueryRowContext(ctx,
            `SELECT balance, version FROM accounts WHERE id = $1`,
            accountID).Scan(&balance, &version)
        if err != nil { return err }

        if balance < amount {
            return errors.New("insufficient funds")
        }

        // Conditional UPDATE: only write if version is still what we read.
        res, err := db.ExecContext(ctx, `
            UPDATE accounts
               SET balance = $1, version = version + 1
             WHERE id = $2 AND version = $3
        `, balance - amount, accountID, version)
        if err != nil { return err }

        rows, err := res.RowsAffected()
        if err != nil { return err }
        if rows == 1 {
            return nil // success
        }

        // rows == 0 → someone else updated the row between our read and our write.
        // Back off and retry from a fresh read.
        if attempt+1 == maxAttempts { break }
        delay := backoff + time.Duration(rand.Int63n(int64(backoff)))
        select {
        case <-ctx.Done():
            return ctx.Err()
        case <-time.After(delay):
        }
        backoff *= 2
    }
    return errors.New("debit failed after retries, high contention")
}
```

Walk through Alice's timeline with this version:

```text
T1: Debit Alice $30                T2: Debit Alice $30
─────────────────────────────────  ─────────────────────────────────
SELECT balance, version → 100, v=7
                                   SELECT balance, version → 100, v=7
balance >= 30? yes
UPDATE ... WHERE version = 7
→ 1 row affected (v becomes 8)
                                   balance >= 30? yes
                                   UPDATE ... WHERE version = 7
                                   → 0 rows affected (v is already 8)
                                   retry: sleep, then
                                   SELECT balance, version → 70, v=8
                                   balance >= 30? yes
                                   UPDATE ... WHERE version = 8
                                   → 1 row affected (v becomes 9)
                                   (alice is now $40, correct)
```

T2's first UPDATE affected zero rows because the version in the database had moved on. The `rows == 0` branch is how we detect "someone else got there first", and the retry loop reads fresh data and tries again. The retry adds another read and write attempt. If conflicts persist, the retry budget eventually returns an error.

The single conditional write is **compare-and-swap (CAS)**. The expected version is the comparison input. The replacement balance and next version are the changes made together.

### Comparing the three write paths

| What the invariant needs | Operation | Work at contention |
|---|---|---|
| One current balance and one limit | Conditional SQL update | The database serializes writes to the row and checks the predicate. |
| A read followed by several dependent steps | `SELECT ... FOR UPDATE` in one transaction | Wait for the locking read. Hold the lock until the transaction finishes. |
| Application work after a read | Update where the version still matches | Wait for any concurrent write to finish. If the version changed, re-read and decide again. |

A short transaction limits the time every other writer waits for the same row. A transfer that locks multiple rows can use a consistent order to avoid cycles among those rows. A version predicate still needs error handling for lock waits and transport errors. Retry a proven abort or check a stable operation ID when the result of commit is unknown.

### Serializable protection and transaction boundaries

PostgreSQL Serializable protects a read-modify-write when all its statements run in one transaction. The opening `Debit` function uses separate autocommit statements, so changing their individual isolation levels does not make the complete debit serializable. Wrap the read and write in `BeginTx` with `sql.LevelSerializable`, and retry the entire transaction on `40001`.

The engine can reject a conflicting operation before commit, so keep the retry boundary around the whole transaction rather than only `Commit`. This trades explicit version columns or row-lock placement for dependency tracking and possible retries. Atomic conditional SQL remains the simpler choice for this debit.

## 5. MVCC: every row is a chain of versions

PostgreSQL can keep Alice's $100 tuple in the heap while a writer creates a new $70 tuple. A query with an older snapshot can still return $100. A later query can return $70. A **tuple** is one stored row version, so both tuples can represent the same logical account.

This is **multiversion concurrency control (MVCC)**. Old versions need space and cleanup. An ordinary reader uses snapshot visibility for the row. A writer still coordinates with other writers that modify it.

### The hidden columns: xmin and xmax

A PostgreSQL heap tuple exposes two transaction IDs as system columns. They describe the stored version of the row.

- **`xmin`**: the ID of the transaction that *created* this row version.
- **`xmax`**: in this example, the transaction that supersedes the tuple. In PostgreSQL the field can also record row locks or a MultiXact. Interpret it with the tuple flags and transaction status.

PostgreSQL assigns a transaction ID when a transaction needs one. The tuple fields use 32-bit IDs, which eventually wrap. Section 9 explains how the engine keeps old versions interpretable across that wrap.

You can see these columns directly. Open `psql` and run a query that asks for them:

```sql
postgres=# SELECT xmin, xmax, * FROM accounts WHERE id = 'alice';
 xmin | xmax |  id   | balance | version
------+------+-------+---------+---------
  847 |    0 | alice |     100 |       0
```

Transaction 847 created this tuple. A zero `xmax` in this example means it has no recorded deletion, replacement, or row lock.

Updating Alice's balance shows what happens to the physical storage.

### Watching an UPDATE in slow motion

![Alice’s original tuple and the two stored versions after UPDATE 848](assets/transaction-isolation-and-mvcc/02-version-chain.svg)

Open a fresh transaction and update the row:

```sql
postgres=# BEGIN;
BEGIN
postgres=# SELECT txid_current();  -- get our transaction ID
 txid_current
--------------
          848
postgres=# UPDATE accounts SET balance = 70, version = version + 1 WHERE id = 'alice';
UPDATE 1
postgres=# COMMIT;
COMMIT
```

Transaction 848 sets Alice's balance to 70. PostgreSQL records the update on the original tuple and writes another tuple with the new balance.

1. Postgres found the existing row with `xmin=847, xmax=0`.
2. It set the existing row's `xmax` to 848, marking it "obsolete as of transaction 848."
3. It inserted a new row into the table with `xmin=848, xmax=0, balance=70`.

So the table now contains *both* rows. The query above only showed one because Postgres's normal visibility rules hide the obsolete version, but a low-level inspection tool would reveal both. The `pageinspect` extension exposes tuple headers and raw attribute data. The tuple values in the right column below are decoded for illustration. Actual `t_data` output is a byte string. [PostgreSQL pageinspect](https://www.postgresql.org/docs/18/pageinspect.html).

```sql
postgres=# SELECT t_xmin, t_xmax, t_data
postgres-#   FROM heap_page_items(get_raw_page('accounts', 0));
 t_xmin | t_xmax |   t_data
--------+--------+-------------------
    847 |    848 | (alice, 100, 0)   ← old version, marked dead by tx 848
    848 |      0 | (alice,  70, 1)   ← new version, live
```

Both versions can share a heap page in this example. The old version's `xmax=848` says "this version is no longer current as of transaction 848." The new version's `xmin=848, xmax=0` says "this version was created by 848 and is still live."

If you re-run the normal `SELECT xmin, xmax, * FROM accounts` query now, you'll see only the new row, because Postgres's normal visibility logic hides the old one from queries that started after transaction 848 committed. But the old row is still *physically there*, taking up space, until VACUUM comes along and reclaims it.

### What DELETE does (less than you'd think)

For the delete, assume that unrelated transaction 849 has already committed. Transaction 850 records the deletion on Alice's current tuple by setting its `xmax`. The tuple remains on the heap page until it is safe to reclaim.

```sql
postgres=# BEGIN;
postgres=# SELECT txid_current();  → 850
postgres=# DELETE FROM accounts WHERE id = 'alice';
postgres=# COMMIT;
```

After this, the row physically remains in storage with `xmin=848, xmax=850`. An ordinary snapshot taken after transaction 850 committed hides the tuple. An older snapshot can still see it if the tuple’s creator was visible and the delete was outside that snapshot.

The deletion is recorded on this tuple. An LSM-based database can represent a deletion by writing a separate record called a tombstone.

### What INSERT does (the simplest case)

INSERT just writes a new row with `xmin` set to the inserting transaction's id and `xmax` set to 0. Nothing else moves. There's no in-place modification because there's nothing to modify.

For these examples, the writer sets `xmin` at insertion and records a later update or deletion in `xmax`. A reader needs to know whether the transactions in those fields committed before its view of the table. Section 6 works through that decision.

## 6. The visibility rule

When the executor reaches a tuple, it checks whether the tuple's creator and any deletion are visible to the query. The snapshot records in-progress transaction IDs. The engine also needs commit status and the tuple's flags.

### What a snapshot is (three pieces of information)

The tuple's `xmin` and `xmax` name transactions that acted on that tuple. The snapshot's similarly named values are bounds on transaction IDs. Together with the list of IDs still in progress, they let the reader place a writer relative to its view.

1. **`xmin_snapshot`**: the lowest in-progress transaction ID, or the upper bound if none are in progress. Transactions with smaller assigned IDs have already finished.
2. **`xmax_snapshot`**: the upper visibility bound, one past the latest completed transaction ID in the snapshot. A transaction ID at or above this bound is outside the snapshot.
3. **`xip_list`**: the explicit list of transaction IDs that are currently in-flight (between `xmin_snapshot` and `xmax_snapshot`). These are the holes, transactions that are alive at this instant but might commit or abort later.

The transaction ID bounds and in-progress IDs describe the view. The server can reuse the same heap pages for different snapshots. Each reader applies its visibility test to the tuples it encounters.

PostgreSQL shows these three parts as `xmin:xmax:xip` when you call `pg_current_snapshot()`. [PostgreSQL snapshot fields](https://www.postgresql.org/docs/18/functions-info.html#FUNCTIONS-PG-SNAPSHOT).

### A worked example: two transactions, one row, two views

Return to the interval around UPDATE 848 and before DELETE 850. Transaction 847 inserted $100. Transaction 848 updated it to $70. Compare two read-only queries using the tuple headers as they look after 848 finished.

```text
Version A: xmin=847, xmax=848, balance=100
Version B: xmin=848, xmax=0,   balance=70
```

An unrelated transaction 849 commits while UPDATE 848 is still open. Reader A takes its snapshot then, with 848 listed as in progress. Reader B takes its snapshot after 848 commits. No other transaction with an assigned ID is still in progress.

| Reader and snapshot | Check version A | Check version B | Balance |
|---|---|---|---|
| A: `848:850:848` | Creator 847 committed before the snapshot. Deleter 848 was in progress, so this reader still sees A. | Creator 848 was in progress, so this reader skips B. | $100 |
| B: `850:850:` | Creator 847 and deleter 848 both committed before the snapshot. This reader skips A. | Creator 848 committed before the snapshot and no deletion is recorded. This reader sees B. | $70 |

Reader A can use its older snapshot even after Reader B reports $70. Keeping both tuples allows each reader to apply its own snapshot.

### The visibility rule, in pseudo-Go

![Reader A sees $100 while reader B sees $70 from the same tuples](assets/transaction-isolation-and-mvcc/03-visibility-rule.svg)

This model covers ordinary heap tuples written by other transactions. PostgreSQL also checks its own writes using command IDs and handles tuple flags such as row locks, MultiXacts, and freezing. Those cases are outside the pseudocode.

```go
// IsVisible reports whether a given row version is visible to a transaction
// that holds the given snapshot.
func IsVisible(row RowVersion, snap Snapshot) bool {

    // ---- Step 1: was the creator (xmin) finished and committed before our snapshot? ----
    if row.Xmin >= snap.XmaxSnapshot {
        return false // creator is from the future; this version doesn't exist for us
    }
    if snap.Contains(row.Xmin) {
        // creator was in-flight when we took our snapshot; treat as not-yet-committed
        return false
    }
    if !IsCommitted(row.Xmin) {
        return false // creator aborted; this version is garbage
    }
    // At this point: creator committed before our snapshot. This version is "born" for us.

    // ---- Step 2: has anyone deleted/updated this version yet, from our perspective? ----
    if row.Xmax == 0 {
        return true // nobody has deleted it; still live
    }
    if row.Xmax >= snap.XmaxSnapshot {
        return true // the deleter is from the future; for us it hasn't happened
    }
    if snap.Contains(row.Xmax) {
        return true // the deleter was in-flight at snapshot time; for us, not yet done
    }
    if !IsCommitted(row.Xmax) {
        return true // the deleter aborted; the row is alive after all
    }

    // The deleter committed before our snapshot. This version is dead for us.
    return false
}
```

A visible tuple needs a committed creator visible to this snapshot. A deletion hides it only when the deleting transaction is visible and committed too. The in-progress list keeps a transaction outside this snapshot even if the transaction has since committed.

PostgreSQL may cache a transaction's commit status in the tuple header as a **hint bit**. That change can dirty a page during a read. Whether it also needs WAL depends on the configuration and the specific change.

### When Read Committed and Repeatable Read take snapshots

| Mode in PostgreSQL | When an ordinary query gets its view | Alice’s second read after a concurrent debit commits |
|---|---|---|
| Read Committed | Each statement starts with a new snapshot. | $70 |
| Repeatable Read | The first non-transaction-control statement establishes the transaction snapshot. | $100 |

Both modes see earlier writes made by their own transaction. To run this example in two sessions, read Alice before the other session commits. Then repeat the read in the same transaction. Starting with `BEGIN` and delaying the first read can establish the snapshot after the other session has already committed. [PostgreSQL 18 isolation](https://www.postgresql.org/docs/18/transaction-iso.html).

### What the visibility rule does NOT do

An ordinary read uses the snapshot to choose a version. In PostgreSQL Repeatable Read, two concurrent updates to Alice's same row also pass through a write check. Both transactions read $100. The first updates and commits. The second waits for the first and then sees that the target was changed outside its snapshot. PostgreSQL raises `40001`, so the second transaction must start again from a fresh snapshot.

That check applies when both transactions update the same row. The next example gives two transactions different rows to update, with one rule that depends on both.

## 7. Write skew, which snapshot isolation cannot prevent

Two doctors are on call. Each doctor wants to go off call and updates a different row. Both decisions depend on how many doctors remain.

### The on-call doctors

![Two transactions each check the on-call count, then each take a different doctor off call](assets/transaction-isolation-and-mvcc/04-write-skew.svg)

A hospital runs a small invariant: at least one doctor must be marked as on-call at any time. It's a safety property. There has to be someone available if a patient codes. The schema is simple:

```sql
CREATE TABLE doctors (
    id        TEXT PRIMARY KEY,
    name      TEXT NOT NULL,
    on_call   BOOLEAN NOT NULL
);

-- right now: two doctors on call
INSERT INTO doctors VALUES ('alice', 'Dr. Alice', true);
INSERT INTO doctors VALUES ('bob',   'Dr. Bob',   true);
```

The application has a "take myself off-call" feature. Before letting a doctor toggle themselves off, it checks the invariant, *how many doctors are currently on-call?* If two or more, it's safe to remove one. If only one, refuse.

The code looks reasonable:

```go
func GoOffCall(ctx context.Context, db *sql.DB, doctorID string) error {
    tx, err := db.BeginTx(ctx, &sql.TxOptions{
        Isolation: sql.LevelRepeatableRead, // a.k.a. Snapshot Isolation
    })
    if err != nil { return err }
    defer tx.Rollback()

    var onCallCount int
    err = tx.QueryRowContext(ctx,
        `SELECT COUNT(*) FROM doctors WHERE on_call = true`).Scan(&onCallCount)
    if err != nil { return err }

    if onCallCount < 2 {
        return errors.New("cannot go off-call: would leave nobody on duty")
    }

    _, err = tx.ExecContext(ctx,
        `UPDATE doctors SET on_call = false WHERE id = $1`, doctorID)
    if err != nil { return err }

    return tx.Commit()
}
```

Read it. The transaction runs at Repeatable Read. The count is read inside the transaction, the check is applied, the update happens. Looks correct. Looks airtight. Ship it.

Then, one slow afternoon, both Alice and Bob decide at the same time that they want to go off-call. Both tap the button in the staff app within milliseconds of each other. Their two transactions interleave like this:

```text
T1 (Alice goes off-call)              T2 (Bob goes off-call)
────────────────────────────────────  ────────────────────────────────────
BEGIN
-- first statement acquires snapshot
SELECT COUNT(*) WHERE on_call=true
→ 2 (sees Alice + Bob)
                                      BEGIN
                                      SELECT COUNT(*) WHERE on_call=true
                                      → 2 (also sees Alice + Bob)
count >= 2? yes
UPDATE doctors SET on_call=false
  WHERE id='alice'
COMMIT
(alice is now off-call)
                                      count >= 2? yes
                                      UPDATE doctors SET on_call=false
                                        WHERE id='bob'
                                      COMMIT
                                      (bob is now off-call)

-- nobody is on call --
```

Both transactions read the same snapshot showing two doctors on-call. Both passed the invariant check. Both committed their respective updates. The database is now in a state that violates the invariant the application was carefully designed to enforce.

Walk back through Postgres's visibility rule and ask yourself: *where would it have detected this?* T1 updated only `alice`. T2 updated only `bob`. Their write sets do not overlap. Both transactions read both rows. Each writes a different row from the shared read set. Postgres's row-lock-based lost-update detection only fires when two transactions write the *same* row, that's the whole machinery. Here, two different rows were written, and the visibility rule has nothing to say. Both transactions committed cleanly, no `40001` error, no warning, no nothing.

This is **write skew**: two transactions read an overlapping data set, each makes a decision based on what they read, and each writes a *different* row whose change, combined with the other transaction's change, violates an invariant that neither transaction would have violated on its own.

### Why this is genuinely non-serializable

Apply the test from section 1: is the observed outcome equivalent to *some* serial ordering of T1 and T2?

- T1 first, then T2. T1 sees 2 doctors, takes Alice off-call, commits (1 doctor on-call remaining). T2 then runs: it sees 1 doctor on-call, *fails the invariant check*, refuses to take Bob off. Final state: Alice off, Bob on. One doctor on-call.
- T2 first, then T1. By symmetry, Bob goes off, Alice stays. One doctor on-call.

Both serial orderings preserve the invariant. The observed outcome, zero doctors on-call, matches *neither* serial ordering. The execution was, by definition, not serializable. And yet Postgres at Repeatable Read accepted it without complaint.

This is the gap. Snapshot Isolation is provably weaker than true serializability, and the gap has a name. Repeatable Read in Postgres (and SI in Oracle, and SI in CockroachDB at its weakest setting) all permit write skew because their conflict detection is *write-write only*. They catch two transactions trying to modify the *same* row, but they don't catch two transactions whose modifications, while disjoint, conspire to break an invariant.

### Write skew lives everywhere once you start looking

The doctor example is easy to spot because the invariant is loud. The unsettling part is how often the same pattern hides in code that looks fine:

- **Booking systems:** "is this room available for these hours? if so, book it." Two reservations check availability, both see "yes," both write new reservation rows for the same room. Same data set read (the existing reservations), different rows written (the new ones). Two simultaneous reservations.
- Username/email uniqueness, checked in the app: "is this username taken? if not, create the user." Two signups for `dana@example.com`: both transactions check the table, both see "not taken," both insert. (A unique constraint on the column catches this: but if you're enforcing uniqueness in application code without one, you have write skew.)
- Bank overdraft prevention across multiple accounts: Alice has $500 in checking and $500 in savings; the policy is "sum of balances must stay ≥ 0." Two simultaneous withdrawals each check the sum (sees $1000), each withdraws $700 from a different account, both commit. The sum is now -$400.
- Inventory limits across product variants: "are there fewer than N items of *any* color in stock? if so, refuse." Two orders each check, each sees "yes there are plenty in some colors," each deducts from a different color.

The common shape is always the same: read a set of rows, make a decision based on the aggregate, write to one or more rows in that set. When two such transactions race, the visibility rule never fires because the write sets are disjoint. The invariant lives in the *combined* behavior, not in any single row.

### Protecting the shared invariant

For the on-call rule, both transactions can lock the same guard row before reading the on-call count. At Read Committed, take the lock first and run the count in a subsequent statement, so it sees changes committed by the previous holder. Make every path that changes the roster use the same guard.

A booking system can use a unique constraint for one discrete slot or a range exclusion constraint for overlapping intervals in one room. Locking only the existing matches does not protect an empty range from a new insert. For more general predicates, run the complete invariant check at Serializable, then retry a known serialization failure. [PostgreSQL range constraints](https://www.postgresql.org/docs/18/rangetypes.html#RANGETYPES-CONSTRAINT).

## 8. Serializable Snapshot Isolation

PostgreSQL Serializable uses **Serializable Snapshot Isolation (SSI)**. It starts with snapshot reads and tracks dependencies that might make the execution impossible to explain in a serial order.

![Two on-call transactions read the rows the other changes](assets/transaction-isolation-and-mvcc/06-ssi-dependencies.svg)

Alice reads Bob as on call. Bob's transaction changes that row. For Alice to see the old value in a serial execution, Alice must run before Bob. Bob also reads Alice before Alice's change, so Bob must run before Alice. The arrows form a cycle.

### Dependencies between transactions

| Edge | Why one transaction must precede the other |
|---|---|
| Write → read | The reader sees the other transaction’s write. |
| Write → write | One version supersedes a version written by the other transaction. |
| Read → write | The reader sees a version or qualifying set that the other transaction changes. This is a read–write antidependency. |

A nonserializable snapshot-isolation history has a cycle that includes two adjacent read–write edges. PostgreSQL detects a potential **dangerous structure** using such edges together with overlap and commit order. Some dangerous structures would never close into a cycle. PostgreSQL can still abort a participant to preserve serializability.

### SIREAD and the retry result

PostgreSQL uses nonblocking SIREAD records to track data a serializable transaction read. A write can consult those records. Tracking may cover a tuple, page, or relation depending on the plan. A sequential scan of the tiny doctors table can produce a relation-level record. The records can outlast a reader's commit while overlapping transactions finish.

In the doctor example, once the dependencies and commit order make both departures unsafe, PostgreSQL can reject one transaction with `40001`. The error may arrive during a statement or at commit. A retry starts with a new snapshot, sees that only one doctor remains on call, and declines the departure. Measure tracking overhead and retries on the workload. A selective index can narrow the footprint. A read-only deferrable transaction can wait for a safe snapshot before it starts reading. [PostgreSQL SSI implementation](https://github.com/postgres/postgres/blob/master/src/backend/storage/lmgr/README-SSI) · [PostgreSQL Serializable](https://www.postgresql.org/docs/18/transaction-iso.html#XACT-SERIALIZABLE).

### The retry loop, in Go

In two sessions, start Serializable transactions and run the doctors’ count in both before updating either row. Have each session update a different doctor. Run the statements and commits and record which one reports `40001`, then retry that whole transaction. The helper below keeps the retry boundary around both the statements and commit.

```go
func withSerializableRetry(ctx context.Context, db *sql.DB, fn func(*sql.Tx) error) error {
    const maxAttempts = 5
    backoff := 5 * time.Millisecond

    for attempt := 0; attempt < maxAttempts; attempt++ {
        tx, err := db.BeginTx(ctx, &sql.TxOptions{
            Isolation: sql.LevelSerializable,
        })
        if err != nil { return err }

        if err := fn(tx); err != nil {
            tx.Rollback()
            if isSerializationFailure(err) {
                delay := backoff + time.Duration(rand.Int63n(int64(backoff)))
                timer := time.NewTimer(delay)
                select {
                case <-ctx.Done():
                    timer.Stop()
                    return ctx.Err()
                case <-timer.C:
                }
                backoff *= 2
                continue
            }
            return err
        }

        if err := tx.Commit(); err != nil {
            if isSerializationFailure(err) {
                delay := backoff + time.Duration(rand.Int63n(int64(backoff)))
                timer := time.NewTimer(delay)
                select {
                case <-ctx.Done():
                    timer.Stop()
                    return ctx.Err()
                case <-timer.C:
                }
                backoff *= 2
                continue
            }
            return err
        }
        return nil
    }
    return errors.New("serializable transaction failed after retries")
}

func isSerializationFailure(err error) bool {
    var pgErr *pgconn.PgError
    if errors.As(err, &pgErr) {
        return pgErr.Code == "40001"
    }
    return false
}
```

Use SQLSTATE `40001` to recognize a serialization failure. A retry starts a new transaction and repeats the original reads and writes against a new snapshot. A connection loss during commit can leave the outcome unknown. Resolve that case by a stable operation ID rather than repeating the debit as if it had aborted.

That second point is what makes Serializable-with-retry uncomfortable for handlers that do side effects between SQL statements. If the transaction sent an email or charged a card mid-flight and then got aborted, the retry will do those again, which is exactly the at-least-once delivery problem we covered in the idempotency tokens guide. Serializable is cleanest when the entire transaction is pure database work; anything else needs an idempotency layer around the retry.

### When to actually use it

The decision tree I use, distilled from this whole guide:

1. Default to Read Committed for most code paths. It's fast, it's the database's default, and most business logic doesn't actually have invariants that require more.
2. **Use atomic SQL** (`UPDATE ... SET x = x - $1 WHERE id = $2 AND x >= $1`) for single-row read-modify-write. Beats both pessimistic and optimistic patterns when it fits.
3. Use `SELECT ... FOR UPDATE` when you need pessimistic locking on a specific code path that does multi-step work on a single row.
4. **Use Repeatable Read** when a transaction does multiple reads of the same data and needs them to agree.
5. **Use Serializable** when the correctness of the code depends on an invariant that spans multiple rows you read but don't all write. The doctor scenario. The booking system. The cross-account overdraft check. Any place write skew can hide. Be prepared for `40001`-driven retries.

Each entry follows from a mechanism rather than from a convention. Atomic SQL collapses the read-modify-write into one statement, so there is no window to lose. `FOR UPDATE` serializes writers through a row lock. Repeatable Read holds one snapshot for the whole transaction. Serializable adds SIREAD-based conflict detection on top of that snapshot. Knowing which of those four is doing the work is what lets you pick without memorizing the list.

Everything so far assumes the dead row versions eventually go away. They do not go away on their own, and the process that removes them can be blocked by a single open transaction, which turns a correctness mechanism into an operational hazard.


## 9. VACUUM, dead tuples, and the long-transaction hazard

Keep a tuple as long as an older snapshot can still see it. Once no relevant snapshot needs it, PostgreSQL can reclaim the obsolete heap space.

### What VACUUM actually does

1. Reclaim reusable space in heap pages and clean up obsolete index entries as applicable. Ordinary `VACUUM` generally leaves that space available to the table. `VACUUM FULL` rewrites the table under an exclusive lock and can return more space to the filesystem.
2. Update the visibility map. An index-only scan can avoid visiting a heap page when the map says that all tuples on the page are visible to every transaction.
3. Freeze sufficiently old transaction IDs. The 32-bit counter wraps after about 4.29 billion IDs. The safe comparison window is roughly half that range.

`ANALYZE` updates planner statistics. Autovacuum can schedule that separately, and `VACUUM (ANALYZE)` requests both operations. Autovacuum selects work based on table activity and age thresholds. An update-heavy table can need more frequent or faster cleanup than the configured thresholds allow.

### The dead tuple problem, made concrete

To see why VACUUM matters, picture a table that receives 1000 UPDATEs per second on rows that average 200 bytes. Every UPDATE leaves a dead tuple. Over an hour, that's 3.6 million dead tuples, around 700 MB of dead space. Over a day, 86 million dead tuples, around 17 GB. If autovacuum keeps up, the dead space gets reclaimed and the table stays small. If it doesn't, the table grows monotonically, *along with all its indexes* (which have their own dead tuple problem).

The symptoms you'll see when this is happening:

- Sequential scans get slower because they're scanning through dead pages.
- Index scans get slower because the indexes themselves are bloated with dead entries.
- The table on disk is much larger than the live data would justify (`pg_total_relation_size` reports 50 GB, but `SELECT COUNT(*)` and average row size suggest maybe 8 GB of live data).
- Query plans degrade because statistics are stale.
- Replication lag increases because dead-tuple writes to WAL aren't free.

You can see how much dead space you have with:

```sql
SELECT relname,
       n_live_tup,
       n_dead_tup,
       round(100.0 * n_dead_tup / nullif(n_live_tup + n_dead_tup, 0), 1) AS dead_pct,
       last_autovacuum
  FROM pg_stat_user_tables
 ORDER BY n_dead_tup DESC
 LIMIT 20;
```

`n_dead_tup` estimates dead rows. It does not measure free bytes or index bloat. Compare the trend with relation size, update rate, and recent vacuum progress. If cleanup is falling behind and no older snapshot is holding it back, tune the table's vacuum threshold or cleanup budget.

### The long-running transaction hazard

![One open transaction pinning the cleanup horizon, so dead versions accumulate in every table](assets/transaction-isolation-and-mvcc/05-xmin-horizon.svg)

PostgreSQL's **cleanup horizon** limits what vacuum can reclaim. Active snapshots, assigned transaction IDs, or applicable replication-slot horizons can keep that cutoff old. A busy table then accumulates versions that an older transaction might still need.

A session waiting for an API response can retain a transaction-level snapshot or an assigned transaction ID. At Read Committed, a read-only statement normally drops its snapshot when the statement ends. Check `backend_xmin` and `backend_xid` before concluding that an old connection is holding back cleanup.

After the blocker clears, ordinary vacuum can reclaim reusable space. If you need to return substantial space to the filesystem, plan the table rewrite and its lock and I/O costs separately.

Inspect sessions with a snapshot horizon or an assigned transaction ID.

```sql
SELECT pid,
       state,
       backend_xmin,
       backend_xid,
       age(clock_timestamp(), xact_start) AS tx_age,
       age(clock_timestamp(), state_change) AS idle_for,
       query
  FROM pg_stat_activity
 WHERE state IN ('idle in transaction', 'active')
   AND (backend_xmin IS NOT NULL OR backend_xid IS NOT NULL)
 ORDER BY xact_start ASC;
```

An old `backend_xmin` can hold back cleanup even when the reader did not query the table whose versions are accumulating. If no backend explains the horizon, check `pg_replication_slots` for applicable retention and `pg_prepared_xacts` for transactions waiting to finish. Set alerts from the workload and cleanup budget.

Set `idle_in_transaction_session_timeout` for connections that should close after remaining idle within a transaction. An active query can still hold a snapshot, so monitor query duration and replication retention separately. Choose the timeout from the service's longest legitimate pause inside a transaction.

### Transaction ID wraparound: the existential bug

Transaction IDs in Postgres are 32-bit unsigned integers. The counter wraps after roughly four billion transaction IDs. The safe age-comparison window is half that range, roughly two billion. After wraparound, an xid of, say, 100 could refer to a brand-new transaction or to one from years ago, context-dependent. To prevent ambiguity, Postgres uses *modular arithmetic* on xids and considers a window of "2 billion before this xid" to be the past and "2 billion after" to be the future.

This works as long as no tuple in the database has an xmin more than 2 billion transactions old. To guarantee that, Postgres has VACUUM "freeze" old tuples. Since PostgreSQL 9.4, freezing sets a flag that treats the inserting transaction as permanently in the past while preserving the original `xmin`. Older releases replaced `xmin` with `FrozenTransactionId`. Freezing prevents the insertion from being misclassified after wraparound; deletion visibility still needs its own checks. See [PostgreSQL vacuuming](https://www.postgresql.org/docs/18/routine-vacuuming.html#VACUUM-FOR-WRAPAROUND).

If freezing falls behind, PostgreSQL warns and eventually refuses commands that require new transaction IDs before age comparisons become unsafe. Follow the recovery procedure for your deployed version; do not disable the protection. This is about the age of unfrozen data, not the numeric counter simply reaching two billion.

The monitoring query for this is short and worth having on a dashboard:

```sql
SELECT datname,
       age(datfrozenxid) AS xid_age,
       round(100.0 * age(datfrozenxid) / 2.1e9, 1) AS pct_of_wraparound
  FROM pg_database
 ORDER BY age(datfrozenxid) DESC;
```

`age(datfrozenxid)` tells you how many transactions have happened since the oldest unfrozen tuple in the database. PostgreSQL 18 defaults `autovacuum_freeze_max_age` to 200 million; the server eventually refuses new transaction IDs near the unsafe age boundary. If you see a database climbing past 1 billion, it's time to investigate why VACUUM isn't keeping up, usually a long-running transaction, sometimes an autovacuum configuration issue.

### The operational checklist

Five things to verify on any Postgres deployment that runs at non-trivial scale:

1. **Autovacuum is enabled.** It's on by default; don't turn it off unless you're absolutely sure you have a replacement strategy. Some shops have learned this the hard way.
2. **`idle_in_transaction_session_timeout` is set.** Five minutes is a reasonable default; tune it based on the longest legitimate transaction your application runs.
3. **Long-transaction monitoring exists** and is alerted on. The `pg_stat_activity` query above, run every minute, with an alert at 30 minutes or whatever your application's legitimate ceiling is.
4. **Bloat monitoring exists.** `pg_stat_user_tables.n_dead_tup` as a percentage of total tuples, alerted at 20% or 30%.
5. **Wraparound monitoring exists.** `age(datfrozenxid)` against a 1-billion threshold. If you cross 1B, escalate; if you cross 1.5B, drop everything else.

These are PostgreSQL checks. Set alert thresholds from workload history, available disk, transaction-ID consumption rate, and recovery time. Other MVCC engines have different cleanup mechanisms and controls.


## 10. Incidents

Each symptom below is one you will meet in a ticket or on a dashboard, with the signal that identifies it and the section holding the fix.

### A balance is wrong and no error was ever logged

Signal: reconciliation disagrees with the stored value; every transaction committed successfully; two writes landed in the same instant.

<details><summary>Cause and fix</summary>
Alice's incident: a lost update at Read Committed, where two transactions read the same value, each computed from it, and the second overwrote the first (the opening, and section 2). The database did nothing wrong, because Read Committed permits this. Fix it with atomic SQL where the operation fits, `SELECT ... FOR UPDATE` where it does not, or Repeatable Read or stronger with a retry loop (section 4).
</details>

### The same query returns different rows inside one transaction

Signal: a report that sums a set twice in one transaction gets two different totals.

<details><summary>Cause and fix</summary>
Read Committed takes a fresh snapshot per statement, so anything committed between your two statements becomes visible (sections 2 and 6). This is the one knob that separates Read Committed from Repeatable Read. If the transaction needs a stable view, it needs one snapshot for its whole life, which is what Repeatable Read gives it.
</details>

### An invariant breaks although both transactions were serializable by name

Signal: two rows that must not both change did both change; the isolation level is Oracle SERIALIZABLE or PostgreSQL REPEATABLE READ.

<details><summary>Cause and fix</summary>
Write skew (section 7). Both transactions read the overlapping set, each wrote a different row, and because their write sets never overlapped, first-committer-wins had nothing to reject. Both of those level names mean snapshot isolation, which permits this by construction. Move to PostgreSQL SERIALIZABLE, or materialize the conflict so both transactions write the same row.
</details>

### Transactions fail with serialization errors under read-heavy load

Signal: `40001` errors climbing with read volume; the workload is at SERIALIZABLE.

<details><summary>Cause and fix</summary>
Expected behavior at SERIALIZABLE, not a bug (section 8). SSI tracks reads with SIREAD records. A larger read footprint can increase overlapping dependencies and the chance of an abort. Every SERIALIZABLE transaction needs a retry loop, and narrowing the read footprint with a better index reduces how much gets tracked.
</details>

### A read-only query performs writes

Signal: a `SELECT` dirties pages and generates WAL, usually the first read after a bulk load.

<details><summary>Cause and fix</summary>
Hint bits (section 6). The visibility check must consult each transaction's commit status in the commit log, and the engine can cache that answer in the tuple header so later readers skip the lookup. The first reader after a load pays that cost on behalf of everyone after it.
</details>

### A table grows while its row count stays flat

Signal: table and index size climbing; `n_dead_tup` high; sequential scans getting slower.

<details><summary>Cause and fix</summary>
Updates and deletes create dead versions and only `VACUUM` reclaims them (section 9). If it is not keeping up, either write volume exceeds its budget or the `xmin` horizon is pinned. Space already lost is reusable inside the table but is not returned to the filesystem without a rewrite.
</details>

### Bloat appears in tables that nothing is writing to

Signal: dead tuples accumulating database-wide; one very old transaction open, often idle in transaction.

<details><summary>Cause and fix</summary>
`VACUUM` can only remove versions older than the oldest snapshot any transaction might still need, so a retained snapshot or assigned transaction ID can delay cleanup across tables (section 9). An idle transaction can do this if it retains a snapshot or an assigned transaction ID. Set `idle_in_transaction_session_timeout`, alert on the oldest transaction age, and never hold a transaction open across a user interaction or an external call.
</details>

### The database starts refusing writes and warns about wraparound

Signal: warnings about transaction ID wraparound; `age(datfrozenxid)` approaching two billion.

<details><summary>Cause and fix</summary>
Transaction IDs are 32 bits and visibility is computed by comparing them, so they must be frozen before the counter laps (section 9). The database stops accepting writes rather than let visibility become ambiguous, which is the correct choice and a severe outage. Treat one billion as escalate and 1.5 billion as drop everything, and find what blocked the freeze: a long transaction, an abandoned replication slot, or autovacuum turned off.
</details>

## 11. What this does not solve

| Symptom or requirement | First check |
|---|---|
| A partly successful debit was retried | Check whether commit returned a definite abort or left the outcome unknown. Resolve an unknown outcome by operation ID (section 8). |
| A stable snapshot allowed an invariant to break | Check whether the two transactions read the same predicate and wrote different rows (section 7). |
| A query ran at a named isolation level | Check the actual engine and transaction boundaries (sections 3–4). |
| Old versions make reads slower or consume space | Inspect the cleanup horizon, old versions, and vacuum activity (sections 9–10). |

## 12. In an interview

The question behind every isolation question is the same one: what could go wrong if a second transaction ran at the same time? Answer that first, name the anomaly, and only then pick a level. Candidates who start from the level name tend to pick SERIALIZABLE for everything or READ COMMITTED for everything, and both answers are the same mistake in opposite directions.

| Question | A good answer | What a staff answer adds |
|---|---|---|
| What does serializable mean? | The result equals some serial order | That conflict serializability is tested with an acyclic precedence graph, and that any serial order counts rather than a specific one |
| What keeps Alice’s debit from overwriting a concurrent debit? | An atomic conditional update on the balance row. | PostgreSQL Repeatable Read also rejects a conflicting update with `40001` when the read and write share a transaction. Check other engines’ guarantees separately. |
| What is actually in a snapshot? | A view of the data | Three fields: the `xmin` horizon, `xmax`, and the in-progress transaction list. Visibility is arithmetic against them, never a copy |
| Read Committed versus Repeatable Read? | One is stricter | PostgreSQL ordinary reads take a snapshot per statement or at the first non-transaction-control statement. Concurrent writes can also raise `40001` at Repeatable Read. |
| What is write skew? | A concurrency anomaly | Two disjoint updates break a rule that both transactions checked. Use Serializable execution, an enforcing constraint, or a guard that every writer uses. |
| How does PostgreSQL do SERIALIZABLE? | It tracks conflicts between snapshot reads and concurrent writes. | Nonblocking SIREAD records help identify a dangerous dependency structure. Overlap and commit order affect whether PostgreSQL aborts an attempt. |
| Why does a long transaction hurt? | It holds locks | That retained snapshots or assigned transaction IDs can delay cleanup across tables; inspect the actual horizon and transaction state |
| Why 32-bit transaction IDs? | Historical | That visibility is a comparison of transaction IDs, so the counter must be frozen before it laps, and that the database refuses writes rather than make visibility ambiguous |

Mistakes that cost points: trusting a level's name across engines; calling write skew a lost update; proposing SERIALIZABLE with no retry loop; saying MVCC means writers never block; and treating `VACUUM` as a tuning detail rather than a correctness dependency.

### Apply the mechanism

Two inventory reservations each observe one remaining unit and insert different reservation IDs. Show how a conditional decrement on the same stock row enforces capacity. Then show how a constraint or Serializable transaction can protect the invariant when it spans a predicate. Draw the disjoint-write schedule, then explain the retry path. Explain your choice aloud with a drawing in 90 seconds, including the invariant, source of truth, and failure behavior.

## 13. Quick Reference

```text
The anomalies, in the order they bite:
  lost update          two read-modify-writes, second overwrites first   (NOT in ANSI table)
  dirty read           read uncommitted data
  non-repeatable read  same row read twice, different value
  phantom read         same predicate read twice, different row set
  write skew           disjoint writes, shared invariant broken          (NOT in ANSI table)

Levels, by what they add:
  READ UNCOMMITTED  baseline                  (rarely distinct in MVCC engines)
  READ COMMITTED    no dirty reads            fresh snapshot PER STATEMENT   <- the default
  REPEATABLE READ   repeatable reads          one snapshot PER TRANSACTION
    PostgreSQL: transaction snapshot, write skew possible
    Oracle: the level named SERIALIZABLE has snapshot-isolation behavior
  SERIALIZABLE      full serializability      SSI (PG) or 2PL + range locks

Ordinary PostgreSQL reads: RC takes a fresh snapshot per statement.
RR establishes it at the first non-transaction-control statement.

MVCC bookkeeping (PostgreSQL):
  every tuple carries xmin (creating txn) and xmax (deleting/superseding txn)
  UPDATE  = insert a new tuple, update the old tuple header
  DELETE  = set xmax                                        (row stays physically)
  INSERT  = set xmin
  snapshot = (xmin bound, xmax bound, in-progress IDs) + transaction status checks
  hint bits cache commit status in the tuple header, so a first SELECT can write

Fixing a read-modify-write, best first:
  1 atomic SQL      UPDATE bal = bal - $1 WHERE id = $2 AND bal >= $1
  2 FOR UPDATE      pessimistic: serialize writers on the row lock
  3 version column  optimistic: UPDATE ... WHERE version = $old, retry on 0 rows
  4 SERIALIZABLE    retry a known serialization abort; resolve unknown commit by operation ID

PostgreSQL maintenance checks:
  autovacuum ON · idle_in_transaction_session_timeout set
  alert: oldest transaction age · dead-tuple ratio · age(datfrozenxid) vs 1B
  an old snapshot or assigned xid can delay cleanup across tables
```

## 14. Related Notes

- [Concurrency Control](02-concurrency-control.md): the same machinery from the engine side, with latches, the lock manager, 2PL variants, and how real engines compose the layers.
- [Distributed Transactions](03-distributed-transactions.md): what atomicity and isolation cost once a transaction spans machines, and the anomalies a saga re-introduces at the business level.
- [Idempotency Tokens](04-idempotency-tokens.md): the request-level version of the same problem, where the retry rather than the concurrent transaction is what duplicates the write.
- [Consensus, Leases, and Fencing](05-consensus-leases-and-fencing.md): single-writer enforcement when the writers are separate processes.
- [Database Storage Engines](../04-storage/03-database-storage-engines.md) for the on-disk form of version chains and undo records.
- [Write-Ahead Logging and Crash Recovery](../04-storage/02-write-ahead-logging.md) for commit durability.
- [Operating Indexes](../03-data-modeling/10-operating-indexes.md): bloat, the visibility map, and index-only scans.

Sources for implementation details: [PostgreSQL isolation](https://www.postgresql.org/docs/18/transaction-iso.html), [transaction IDs](https://www.postgresql.org/docs/18/transaction-id.html), and [vacuuming](https://www.postgresql.org/docs/18/routine-vacuuming.html). Operational thresholds above are examples, not vendor defaults.
