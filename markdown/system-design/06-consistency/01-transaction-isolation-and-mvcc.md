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

The observed $70 balance matches neither row, because both debits used the same initial value. For this test, treat each whole debit (read, check, write) as one unit that should happen all at once. The opening code doesn't do that: each debit runs as two separate autocommit transactions. An isolation level only governs the statements inside one transaction, so raising it does nothing for Alice until the read and the write share a transaction.

**Strict serializability** adds a real-time rule. Suppose Alice's debit commits and returns at 10:00:01. A new request starts at 10:00:02 and reads the old $100 balance. That history could be explained by putting the read before the debit in serial order, so it is serializable. Strict serializability forbids that ordering because the debit finished before the read began. A single PostgreSQL primary rules out the 10:00:02 read, because every snapshot taken after a commit returns includes that commit. The distinction starts to matter once reads can go to replicas or to other nodes, which [Consensus, Leases, and Fencing](05-consensus-leases-and-fencing.md) covers.

## 2. The four anomalies

The SQL standard defines its isolation levels by three read phenomena: dirty read, non-repeatable read, and phantom read (section 3 has the table). Lost update isn't one of them, but it is Alice's bug, so it comes first.

### What a transaction locks by default

Each timeline below runs as two transactions, T1 and T2, each between `BEGIN` and `COMMIT`. A transaction doesn't lock everything it touches. At PostgreSQL's default level, Read Committed, it locks only the rows it writes:

- A plain `SELECT` takes no row lock. It reads the latest committed version of the row (section 5 shows how), so it never waits for a writer and never makes a writer wait.
- An `UPDATE` or `DELETE` locks each row when the statement reaches it and holds the lock until commit or rollback.

So the lock arrives at the write, after the read that the write depends on. In the lost update below, both `SELECT`s run with no lock, and by the time T1's `UPDATE` locks the row, T2 has already committed and released it. Nothing waits, and T1 overwrites T2's result.

Pessimistic locking happens only when a transaction asks for it with `SELECT ... FOR UPDATE` (section 4), or when the engine implements a level with read locks. SQL Server's default Read Committed takes a shared lock for each read and releases it when the statement ends, which stops dirty reads and nothing more. MySQL InnoDB's Serializable turns every plain `SELECT` into a locking read held until commit. With read locks held until commit, each anomaly below turns into a wait:

| Anomaly | Lock that prevents it | Who waits |
|---|---|---|
| Lost update | Exclusive lock taken at the read (`FOR UPDATE`) | The second debit's read waits until the first commits, then reads $70 |
| Dirty read | The reader's shared lock conflicts with the writer's uncommitted exclusive lock | The reader waits for the writer to commit or roll back |
| Non-repeatable read | Shared lock on the row held until the reader commits | The deposit waits until the interest calculation finishes |
| Phantom | Range lock on the index entries matching `status='pending'` | The new order's insert waits until the count finishes |

Engines don't do this by default because read locks make readers and writers wait for each other. A report that reads a million rows would block every write to those rows until it commits. MVCC engines drop read locks entirely and let a reader use an older version instead. The isolation level then decides which anomalies the application accepts in exchange (section 3), and the application adds a lock or a conditional write where it can't accept one (section 4). [Concurrency Control](02-concurrency-control.md) covers the locking protocol in detail.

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

T1 needs every value it reads to come from one consistent view of the database. Copying the balance into a local variable after the first read keeps that one value stable, but it doesn't help once the computation also reads other rows, such as Alice's interest rate. Repeatable Read gives the whole transaction one view, and section 6 shows how.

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

A phantom is a change in the result set of a predicate. An insert, delete, or update can change which rows match. There are two ways to stop it. A stable view of the data (section 6) hides rows committed after the view was taken, so T1 keeps seeing 1247. A locking engine can instead lock the index range `status='pending'` covers, so T2's insert waits until T1 finishes. [Concurrency Control](02-concurrency-control.md) covers those range locks.

### The four anomalies side by side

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

### Reading the level names

Each level name is the guarantee that removes one anomaly, stated as a promise. Each level also keeps every promise of the level above it in the table.

| Level | The name promises | Anomaly it removes |
|---|---|---|
| Read Uncommitted | Nothing: you may read data that isn't committed yet | None |
| Read Committed | Every value you read was committed | Dirty read |
| Repeatable Read | Reading the same row again returns the same value | Non-repeatable read |
| Serializable | The result matches some one-at-a-time order | Phantom, and every other anomaly |

To recall what a level still allows, check what its promise leaves out. Read Committed promises only that a value was committed, so a later read of the same row can return a newer committed value, and new rows can appear. Repeatable Read promises the same value for a row you already read, but not that the set of matching rows stays the same, so the standard still allows phantoms. The names don't mention lost update or write skew, and those are the anomalies where engines differ most.

In PostgreSQL, also remember when each level takes its snapshot (section 6 shows the mechanism):

| PostgreSQL level | Snapshot | What follows from it |
|---|---|---|
| Read Committed | A new one for each statement | Each statement sees everything committed before it started |
| Repeatable Read | One for the whole transaction | Nothing committed later is visible, including new rows, so PostgreSQL also prevents phantoms here |
| Serializable | One for the whole transaction, plus dependency checks | Adds detection of write skew (section 8) |

### What the engines provide

| Engine | Default and normal reads | Stronger level |
|---|---|---|
| PostgreSQL 18 | Read Committed gives a fresh snapshot to each ordinary statement. | Repeatable Read gives a transaction snapshot and rejects conflicting writes to the same row. Concurrent phantom reads are prevented, while write skew remains possible. Serializable adds SSI. |
| MySQL 8.4 InnoDB | Repeatable Read uses the snapshot established by the first consistent read for other consistent reads in the transaction. Locking reads and writes follow index-locking rules. | Serializable uses shared locking reads for plain reads in a multi-statement transaction. The locking path differs from a PostgreSQL transaction snapshot. |
| Oracle | Read Committed gives statement-level read consistency. | Oracle's named Serializable mode gives a transaction-level consistent view and rejects conflicting updates to rows changed since the transaction began. Disjoint writes can still produce the write skew illustrated in section 7. |

Run `SHOW transaction_isolation;` in PostgreSQL to check the transaction’s setting. When you need to protect a specific invariant, choose the database operation and the scope it covers. [PostgreSQL 18 isolation](https://www.postgresql.org/docs/18/transaction-iso.html) · [MySQL 8.4 isolation](https://dev.mysql.com/doc/refman/8.4/en/innodb-transaction-isolation-levels.html) · [Oracle concurrency and consistency](https://docs.oracle.com/en/database/oracle/oracle-database/23/cncpt/data-concurrency-and-consistency.html).

## 4. Fixing Alice's debit

There are three ways to close the gap between the read and the write: do both in one statement, lock the row while the application decides, or detect a concurrent change and retry.

### Atomic conditional update

The database already has the balance that Alice's debit needs. Put the limit and the subtraction in the same statement.

```sql
UPDATE accounts
   SET balance = balance - $1
 WHERE id = $2 AND balance >= $1;
```

Validate that the amount is positive and that it uses the same integer units as the balance. Check the execution error first, then the row count: one updated row means the debit applied, and zero rows means the account is missing or the balance was too low.

This works because the `UPDATE` locks Alice's row before it changes it. When the second debit arrives while the first is still uncommitted, it waits on that row lock. At PostgreSQL Read Committed, once the first commits, the waiting statement re-reads the new row version and rechecks `balance >= $1` against it. So the first statement changes $100 to $70 and the second changes $70 to $40. If both had tried to debit $70, the second would find $30, fail the check, and update zero rows.

The atomic statement only fits when the whole decision can be written as SQL. When the application has to look at the row and do other work before it decides what to write, use one of the two patterns below. A locking read holds the row while the application decides. A version check takes no lock and retries if another writer got in first.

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

There's a second hazard: deadlocks. Two transactions that lock multiple rows in different orders can deadlock. Imagine a transfer: `Transfer(alice, bob, 30)` locks alice then bob; concurrently `Transfer(bob, alice, 30)` locks bob then alice. Each is holding what the other wants. PostgreSQL runs its deadlock check after a transaction has waited `deadlock_timeout` (1 second by default). If it finds a cycle, it aborts one transaction with SQLSTATE `40P01`, and the application retries it. The classic prevention is to always lock rows in a consistent order (e.g., by account ID, lexicographically), which works but requires every code path that locks multiple rows to remember the rule.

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

T2's first UPDATE affected zero rows because the version in the database had moved on. The `rows == 0` branch detects that another writer got there first, and the retry loop reads fresh data and tries again. The retry adds another read and write attempt. If conflicts persist, the retry budget eventually returns an error.

The single conditional write is **compare-and-swap (CAS)**. The expected version is the comparison input. The replacement balance and next version are the changes made together.

### Comparing the three write paths

| What the invariant needs | Operation | Work at contention |
|---|---|---|
| One current balance and one limit | Conditional SQL update | The database serializes writes to the row and checks the predicate. |
| A read followed by several dependent steps | `SELECT ... FOR UPDATE` in one transaction | Wait for the locking read. Hold the lock until the transaction finishes. |
| Application work after a read | Update where the version still matches | Wait for any concurrent write to finish. If the version changed, re-read and decide again. |

A short transaction limits the time every other writer waits for the same row. A transfer that locks multiple rows can use a consistent order to avoid cycles among those rows.

All three paths share one gap. If the connection drops after the client sends `COMMIT` (or after the autocommit `UPDATE`), the client can't tell whether the debit applied. Retrying would debit Alice twice if the first attempt had committed. Retry only when the database returned a definite abort, such as `40001` or `40P01`. For an unknown outcome, store a client-supplied operation ID with the debit so the retry can check whether it already applied. [Idempotency Tokens](04-idempotency-tokens.md) builds that mechanism.

### Serializable protection and transaction boundaries

PostgreSQL Serializable protects a read-modify-write when all its statements run in one transaction. The opening `Debit` function uses separate autocommit statements, so changing their individual isolation levels does not make the complete debit serializable. Wrap the read and write in `BeginTx` with `sql.LevelSerializable`, and retry the entire transaction on `40001`.

The engine can reject a conflicting operation at any statement, not only at commit, so the retry has to re-run the whole transaction from `BEGIN`. Serializable saves you from adding version columns or placing row locks by hand, at the cost of the engine's dependency tracking and occasional retries. Section 8 explains how PostgreSQL decides which transaction to abort. For this debit, the atomic conditional `UPDATE` is still the simpler choice.

## 5. MVCC: every row is a chain of versions

Sections 2 to 4 used two terms without saying how the engine implements them: a transaction's "view" of the data, and the row lock a writer takes. This section and the next show the PostgreSQL machinery under both.

PostgreSQL stores a table's rows in a **heap**: a file of 8 KB pages with rows in no particular order. An `UPDATE` doesn't overwrite Alice's row in place. It leaves the $100 version on its page and writes a new $70 version beside it. A **tuple** is one stored row version, so two tuples now represent the same logical account.

Keeping both versions lets a reader that started before the update keep returning $100 while a later reader returns $70. Each reader holds a **snapshot**, a record of which transactions had committed when it started, and uses it to pick the version it may see. Section 6 shows what a snapshot contains. Because readers pick a version instead of waiting, an ordinary `SELECT` never blocks on a writer and a writer never blocks on a `SELECT`. Writers that change the same row still wait for each other through the row lock.

This design is **multiversion concurrency control (MVCC)**. Its cost is the space old versions take until a cleanup process removes them, which section 9 covers.

### The hidden columns: xmin and xmax

A PostgreSQL heap tuple exposes two transaction IDs as system columns. They describe the stored version of the row.

- **`xmin`**: the ID of the transaction that *created* this row version.
- **`xmax`**: in this example, the transaction that updated or deleted this row version. PostgreSQL also uses the field to record a row lock, which is where `SELECT ... FOR UPDATE` leaves its mark, or a MultiXact, a shared record used when several transactions lock the same row. The tuple's flag bits say which meaning applies.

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

![Reader A sees $100 while reader B sees $70 from the same tuples](assets/transaction-isolation-and-mvcc/03-visibility-rule.svg)

Read the snapshots as `xmin_snapshot:xmax_snapshot:xip_list`. Reader A's `848:850:848` says 848 is the oldest transaction still running, everything from 850 up hadn't finished, and 848 is the one hole. Reader B's `850:850:` has no holes, so everything below 850 had finished.

| Reader and snapshot | Check version A | Check version B | Balance |
|---|---|---|---|
| A: `848:850:848` | Creator 847 committed before the snapshot. Deleter 848 was in progress, so this reader still sees A. | Creator 848 was in progress, so this reader skips B. | $100 |
| B: `850:850:` | Creator 847 and deleter 848 both committed before the snapshot. This reader skips A. | Creator 848 committed before the snapshot and no deletion is recorded. This reader sees B. | $70 |

Reader A can use its older snapshot even after Reader B reports $70. Keeping both tuples allows each reader to apply its own snapshot.

### The visibility rule, in pseudo-Go

The table applied two questions to each tuple: is its creator visible to this snapshot, and is its deleter visible? The function below writes them out. This model covers ordinary heap tuples written by other transactions. PostgreSQL also checks its own writes using command IDs and handles tuple flags such as row locks, MultiXacts, and freezing. Those cases are outside the pseudocode.

```go
// Snapshot holds the three fields PostgreSQL prints as xmin:xmax:xip.
type Snapshot struct {
    XminSnapshot uint32   // lowest transaction ID still running at snapshot time
    XmaxSnapshot uint32   // one past the highest finished transaction ID
    XipList      []uint32 // IDs between the two bounds that were still running
}

// OutsideSnapshot reports whether transaction id had not finished when the
// snapshot was taken, so its effects must be ignored even if it has committed since.
func (s Snapshot) OutsideSnapshot(id uint32) bool {
    if id < s.XminSnapshot {
        return false // every ID below xmin had finished: no list lookup needed
    }
    if id >= s.XmaxSnapshot {
        return true // started at or after the snapshot: from the future for us
    }
    return slices.Contains(s.XipList, id) // between the bounds: the xip list decides
}

// IsVisible reports whether a row version is visible to a transaction
// that holds the given snapshot.
func IsVisible(row RowVersion, snap Snapshot) bool {
    // Step 1: the creator (xmin) must have finished before the snapshot and committed.
    if snap.OutsideSnapshot(row.Xmin) {
        return false // creator still running or from the future: version doesn't exist for us
    }
    if !IsCommitted(row.Xmin) {
        return false // creator aborted: this version never existed
    }

    // Step 2: a deleter (xmax) hides the version only if it is inside the snapshot and committed.
    if row.Xmax == 0 {
        return true // nobody deleted or replaced it
    }
    if snap.OutsideSnapshot(row.Xmax) {
        return true // deleter still running or from the future: for us it hasn't happened
    }
    if !IsCommitted(row.Xmax) {
        return true // deleter aborted: the version is still live
    }
    return false // deleter committed before our snapshot: version is dead for us
}
```

`OutsideSnapshot` is where all three snapshot fields are used. The two bounds settle most IDs without touching the list: anything below `xmin_snapshot` had finished, and anything at or above `xmax_snapshot` hadn't started. Only an ID between the bounds needs the `xip_list` lookup. Apply it to Reader A's snapshot `848:850:848`: for version A, creator 847 is below 848, so it is inside the snapshot; deleter 848 is between the bounds and in the list, so the deletion is ignored and Reader A sees $100.

A visible tuple needs a committed creator inside the snapshot. A deletion hides it only when the deleting transaction is inside the snapshot and committed too. The `xip_list` keeps a transaction outside this snapshot even if it has committed since, which is why Reader A still sees $100 after 848 commits. PostgreSQL's own check (`XidInMVCCSnapshot`) follows the same order of tests.

`IsCommitted` looks up the transaction's status in the commit log (`pg_xact`). To avoid repeating that lookup, the first reader to learn the answer caches it in the tuple header as a **hint bit**. Setting the bit modifies the page, so a plain `SELECT` can dirty pages that then have to be written back. With data checksums or `wal_log_hints` enabled, the first hint-bit change on a page after a checkpoint also writes a full page image to the WAL.

### When Read Committed and Repeatable Read take snapshots

| Mode in PostgreSQL | When an ordinary query gets its view | Alice’s second read after a concurrent debit commits |
|---|---|---|
| Read Committed | Each statement starts with a new snapshot. | $70 |
| Repeatable Read | The first non-transaction-control statement establishes the transaction snapshot. | $100 |

Both modes see earlier writes made by their own transaction. To run this example in two sessions, read Alice before the other session commits. Then repeat the read in the same transaction. Starting with `BEGIN` and delaying the first read can establish the snapshot after the other session has already committed. [PostgreSQL 18 isolation](https://www.postgresql.org/docs/18/transaction-iso.html).

### Where the visibility rule stops

The visibility rule only decides what a read returns. Writes need a separate check. Suppose Alice's two $30 debits run at PostgreSQL Repeatable Read, each as one transaction with its read and its write. Both read $100 from their snapshots. The first updates the row to $70 and commits. The second tries to update the same row, waits on the first's row lock, and then finds that the version it read was replaced by a transaction outside its snapshot. Writing $70 now would lose the first debit, so PostgreSQL raises `40001` and the second transaction must start again from a fresh snapshot, where it reads $70. This same-row check is often called **first-updater-wins**.

That check only fires when both transactions update the same row. The next example gives two transactions different rows to update, with one rule that depends on both.

## 7. Write skew, which snapshot isolation cannot prevent

Two doctors are on call. Each doctor wants to go off call and updates a different row. Both decisions depend on how many doctors remain.

### The on-call doctors

![Two transactions each check the on-call count, then each take a different doctor off call](assets/transaction-isolation-and-mvcc/04-write-skew.svg)

A hospital has one invariant: at least one doctor must be marked as on call at any time, so someone is available if a patient needs urgent care. The schema:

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

The application has a "take myself off call" feature. Before letting a doctor go off call, it counts the doctors currently on call. If there are two or more, it's safe to remove one. If there is only one, it refuses.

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

The count, the check, and the update all run in one Repeatable Read transaction, which is the fix section 4 recommended for Alice. Now suppose Dr. Alice and Dr. Bob tap the button within milliseconds of each other. (These are doctor rows `alice` and `bob`, unrelated to Alice's bank account.) Their two transactions interleave like this:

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

Each transaction's snapshot showed two doctors on call, so both passed the check and both committed. Nobody is on call now.

Go back to the two mechanisms from section 6 and look for the one that should have stopped this. The visibility rule did its job: each transaction correctly saw the committed state as of its snapshot. The first-updater-wins check compares write targets, and T1 updated only `alice` while T2 updated only `bob`. Both transactions read both rows, but neither wrote a row the other wrote, so PostgreSQL saw no conflict and raised no `40001`.

This is **write skew**: two transactions read an overlapping set of rows, each makes a decision from what it read, and each writes a different row. Each change is safe on its own. Together they break an invariant that both transactions checked.

### Why this is genuinely non-serializable

Apply the test from section 1: is the observed outcome equivalent to *some* serial ordering of T1 and T2?

- T1 first, then T2. T1 sees 2 doctors, takes Alice off-call, commits (1 doctor on-call remaining). T2 then runs: it sees 1 doctor on-call, *fails the invariant check*, refuses to take Bob off. Final state: Alice off, Bob on. One doctor on-call.
- T2 first, then T1. By symmetry, Bob goes off, Alice stays. One doctor on-call.

Both serial orderings leave one doctor on call. The observed outcome, zero doctors on call, matches neither, so the execution was not serializable, and PostgreSQL Repeatable Read accepted it.

Repeatable Read in PostgreSQL is **snapshot isolation (SI)**: every transaction reads from one snapshot, and the only write conflict the engine checks is two transactions writing the same row. Oracle's level named Serializable is also snapshot isolation. Any engine that checks only write-write conflicts permits write skew, because the conflict here is between one transaction's read and the other's write.

### Other write-skew examples

The same shape appears whenever a transaction checks a condition over several rows and then writes one of them, or inserts a new one:

- **Room booking.** "Is this room free from 14:00 to 15:00? If so, insert a reservation." Two requests both see no overlapping reservation and both insert. The rows they write are new, so there is no existing row for the engine to lock or compare. This is write skew through a phantom.
- **Uniqueness checked in application code.** Two signups for `dana@example.com` both run `SELECT ... WHERE email = $1`, both see no row, and both insert. A unique index on `email` stops this, because the second insert conflicts on the index entry.
- **A limit across accounts.** Alice has $500 in checking and $500 in savings, and the bank allows either balance to go negative as long as the sum stays at or above $0. Two withdrawals each read both balances, see a $1,000 sum, and withdraw $700 from different accounts. The sum is now -$400.

In each case the rule depends on a set of rows, and each transaction writes a different member of that set (or adds a new one).

### Protecting the shared invariant

There are three ways to make the two transactions conflict.

The first is to give them one row to contend for. Create a one-row table `on_call_guard(id)`, and make every transaction that changes the roster lock that row first:

```sql
BEGIN;  -- Read Committed
SELECT 1 FROM on_call_guard WHERE id = 1 FOR UPDATE;      -- T2 waits here
SELECT COUNT(*) FROM doctors WHERE on_call = true;        -- runs after T1 commits
UPDATE doctors SET on_call = false WHERE id = $1;
COMMIT;
```

T2 blocks on the guard row until T1 commits. At Read Committed, T2's count is a new statement with a new snapshot, so it sees T1's change, counts one doctor, and refuses. Creating a row only so that conflicting transactions lock it is called **materializing the conflict**. It works only if every code path that changes the roster takes the same lock.

The second is a constraint that the database enforces on every write. A unique index covers one discrete slot, such as one booking per room per hour. A range exclusion constraint covers overlapping time intervals for one room. A constraint also works for inserts, where a guard taken on existing rows wouldn't help because the conflicting row doesn't exist yet. [PostgreSQL range constraints](https://www.postgresql.org/docs/18/rangetypes.html#RANGETYPES-CONSTRAINT).

The third is to run the check and the write at Serializable and let the engine detect the read-write conflict. That needs no schema change and covers predicates a constraint can't express, at the cost of retries. The next section explains how PostgreSQL detects it.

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

Draw a graph with one node per transaction and one arrow per edge. The history is serializable exactly when the graph has no cycle, because a cycle means each transaction must come before another one that must come before it. Fekete and colleagues proved that under snapshot isolation, every non-serializable history has a cycle with two consecutive read-write edges, each between concurrent transactions: T1 → T2 → T1 in the doctor example, or T0 → T1 → T2 inside a longer cycle. The middle transaction is called the **pivot**.

Building the full graph would cost too much, so PostgreSQL watches only for that pattern, which it calls a **dangerous structure**: a transaction with an incoming and an outgoing read-write edge to concurrent transactions. When it sees one, and the commit order means it could close into a cycle, it aborts one participant. Some dangerous structures would never have closed into a cycle, so some aborts are false positives. That is the price of checking a local pattern instead of the whole graph.

### SIREAD and the retry result

To find read-write edges, PostgreSQL has to remember what each serializable transaction read. It records **SIREAD** entries in the lock manager. They are called locks but never block anyone. When another transaction writes a row, it checks for SIREAD entries covering that row and records a read-write edge for each one. Tracking may cover a tuple, page, or relation depending on the plan. A sequential scan of the tiny doctors table can produce a relation-level record. The records can outlast a reader's commit while overlapping transactions finish.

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

Use SQLSTATE `40001` to recognize a serialization failure. A retry starts a new transaction and repeats the original reads and writes against a new snapshot. A connection loss during commit is different: the outcome is unknown, so resolve it with a stable operation ID (section 4) instead of repeating the work as if it had aborted.

Retrying is safe only because an aborted transaction leaves no trace in the database. Anything the function did outside the database is not rolled back. If `fn` sent an email or charged a card before the abort, the retry sends or charges again. Keep the retried function to database work, and send external effects after commit through the mechanisms in [Idempotency Tokens](04-idempotency-tokens.md) and [Idempotency Across External Effects](06-idempotency-for-external-effects.md).

### Choosing a mechanism

Pick by what the invariant covers:

1. Read Committed, the PostgreSQL default, is enough for single statements and for reads that don't feed a write decision.
2. A single-row read-modify-write that fits in SQL uses an atomic conditional `UPDATE`. The check and the write happen in one statement, so there is no gap between them.
3. A single-row read-modify-write that needs application logic uses `SELECT ... FOR UPDATE` or a version column. The row lock or the version check makes a second writer wait or retry.
4. A transaction that reads the same data several times and needs the reads to agree uses Repeatable Read, which keeps one snapshot for the whole transaction.
5. An invariant over several rows, where each transaction writes only some of them, needs a guard row, a constraint, or Serializable with a retry loop (section 7). Snapshot isolation alone doesn't detect it.

All of these mechanisms leave old tuple versions behind for snapshots that might still need them. Section 9 covers how PostgreSQL removes them, and how one open transaction can stop that removal across the whole database.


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

- Sequential scans get slower because they read pages full of dead tuples.
- Index scans get slower because the indexes hold entries that point at dead tuples, and each one costs a heap visit.
- The table on disk is much larger than the live data would justify (`pg_total_relation_size` reports 50 GB, but `SELECT COUNT(*)` and average row size suggest maybe 8 GB of live data).

One optimization reduces the problem without VACUUM. When an `UPDATE` changes no indexed column and the new tuple fits on the same page, PostgreSQL makes a **heap-only tuple (HOT)** update: it adds no new index entries, and a later read of that page can prune the dead versions in place. Alice's balance update qualifies if `balance` isn't indexed and the page has free space. `pg_stat_user_tables.n_tup_hot_upd` shows how many updates took this path, and [Concurrency Control](02-concurrency-control.md#hot-updates) covers the conditions in detail.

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

PostgreSQL's **cleanup horizon** (often called the `xmin` horizon) is the oldest transaction ID that any running snapshot might still treat as in progress. VACUUM may remove a dead tuple only if its deleting transaction committed before that horizon, because only then can no snapshot still see the old version. Active snapshots, assigned transaction IDs, replication slots, and prepared transactions all hold the horizon back.

Here is how one session causes database-wide bloat. At 10:00 a reporting job opens a Repeatable Read transaction, reads one row from `users`, and then waits on a slow API call. Its snapshot pins the horizon at 10:00. Meanwhile `accounts` takes 1,000 updates per second. VACUUM runs on `accounts` but can't remove any version superseded after 10:00, because as far as PostgreSQL can tell the reporting job might still read `accounts`. After an hour, `accounts` carries the 3.6 million dead tuples from the calculation above, although the job never touched that table.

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

1. **Autovacuum is enabled.** It's on by default. Turning it off leaves dead tuples and transaction-ID age to grow until someone runs VACUUM by hand.
2. **`idle_in_transaction_session_timeout` is set.** Five minutes is a reasonable default; tune it based on the longest legitimate transaction your application runs.
3. **Long-transaction monitoring exists** and is alerted on. The `pg_stat_activity` query above, run every minute, with an alert at 30 minutes or whatever your application's legitimate ceiling is.
4. **Bloat monitoring exists.** `pg_stat_user_tables.n_dead_tup` as a percentage of total tuples, alerted at 20% or 30%.
5. **Wraparound monitoring exists.** `age(datfrozenxid)` against a 1-billion threshold. Past 1 billion, find what is blocking freezing. Past 1.5 billion, treat it as an incident, because PostgreSQL will stop assigning transaction IDs if the age keeps climbing.

These are PostgreSQL checks. Set alert thresholds from workload history, available disk, transaction-ID consumption rate, and recovery time. Other MVCC engines have different cleanup mechanisms and controls.


> [!IMPORTANT]
> A decision based on a read is safe only if the read is locked (`FOR UPDATE`), the write checks its own condition (a conditional `UPDATE` or a constraint), or the engine detects the conflict (Serializable, with a retry loop). Any other transaction can lose an update or let write skew through.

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
Write skew (section 7). Both transactions read the overlapping set, each wrote a different row, and because their write sets never overlapped, the same-row write check had nothing to reject. Both of those level names mean snapshot isolation, which checks only write-write conflicts. Move to PostgreSQL SERIALIZABLE, add a constraint, or materialize the conflict with a guard row that both transactions lock.
</details>

### Transactions fail with serialization errors under read-heavy load

Signal: `40001` errors climbing with read volume; the workload is at SERIALIZABLE.

<details><summary>Cause and fix</summary>
Expected behavior at SERIALIZABLE, not a bug (section 8). SSI tracks reads with SIREAD records. A larger read footprint can increase overlapping dependencies and the chance of an abort. Every SERIALIZABLE transaction needs a retry loop, and narrowing the read footprint with a better index reduces how much gets tracked.
</details>

### A read-only query performs writes

Signal: a `SELECT` dirties pages and generates WAL, usually the first read after a bulk load.

<details><summary>Cause and fix</summary>
Hint bits (section 6). The visibility check must consult each transaction's commit status in the commit log, and the first reader caches that answer in the tuple header so later readers skip the lookup. After a bulk load every tuple still lacks its hint bits, so the first full scan dirties every page, and with checksums or `wal_log_hints` it also writes full page images to the WAL. Running `VACUUM` after the load sets the bits up front.
</details>

### A table grows while its row count stays flat

Signal: table and index size climbing; `n_dead_tup` high; sequential scans getting slower.

<details><summary>Cause and fix</summary>
Updates and deletes create dead versions, and apart from HOT pruning only `VACUUM` reclaims them (section 9). If it is not keeping up, either write volume exceeds its budget or the cleanup horizon is pinned. Space already lost is reusable inside the table but is not returned to the filesystem without a rewrite.
</details>

### Bloat appears in tables that nothing is writing to

Signal: dead tuples accumulating database-wide; one very old transaction open, often idle in transaction.

<details><summary>Cause and fix</summary>
`VACUUM` can only remove versions older than the oldest snapshot any transaction might still need, so a retained snapshot or assigned transaction ID can delay cleanup across tables (section 9). An idle transaction can do this if it retains a snapshot or an assigned transaction ID. Set `idle_in_transaction_session_timeout`, alert on the oldest transaction age, and never hold a transaction open across a user interaction or an external call.
</details>

### The database starts refusing writes and warns about wraparound

Signal: warnings about transaction ID wraparound; `age(datfrozenxid)` approaching two billion.

<details><summary>Cause and fix</summary>
Transaction IDs are 32 bits and visibility is computed by comparing them, so old ones must be frozen before the counter laps (section 9). The database stops assigning transaction IDs rather than let visibility become ambiguous, which protects the data and is still a severe outage. Escalate at one billion, treat 1.5 billion as an incident, and find what blocked the freeze: a long transaction, an abandoned replication slot, a forgotten prepared transaction, or autovacuum turned off.
</details>

## 11. What isolation does not cover

Every mechanism in this note works inside one database transaction on one database. The rest of this series picks up where that boundary stops.

![The boundary each consistency note covers](assets/consistency-series/series-map.svg)

| Situation | Why isolation doesn't help | Where it's covered |
|---|---|---|
| The engine's locks, latches, and version storage | This note showed what a transaction sees, not how the engine schedules concurrent access underneath | [Concurrency Control](02-concurrency-control.md) |
| One business operation writes to two databases or a database and a broker | Each database isolates its own transaction, and nothing makes the two commit together | [Distributed Transactions](03-distributed-transactions.md) |
| The client retries after an unknown commit outcome | The retry is a new transaction, and isolation can't tell it from a new debit | [Idempotency Tokens](04-idempotency-tokens.md) |
| Two processes both believe they are the single writer | Row locks protect rows inside the database, not a role such as "the leader" held by a process | [Consensus, Leases, and Fencing](05-consensus-leases-and-fencing.md) |
| The transaction sends an email or charges a card | An abort rolls back rows, not effects in other systems | [Idempotency Across External Effects](06-idempotency-for-external-effects.md) |

## 12. In an interview

For any isolation question, first say what could go wrong if a second transaction ran at the same time, name the anomaly, and only then pick a mechanism. Starting from a level name leads to SERIALIZABLE everywhere (retries and tracking overhead you didn't need) or READ COMMITTED everywhere (lost updates and write skew you didn't see).

| Question | A good answer | What a staff answer adds |
|---|---|---|
| What does serializable mean? | The result equals some serial order | That any serial order counts, and that the test is whether the dependency graph from section 8 has a cycle. Strict serializability adds real-time order |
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

| Topic | Remember |
|---|---|
| Lost update | Two read-modify-writes; the second overwrites the first. Not in the ANSI table. |
| Dirty read | Reading data that is later rolled back. |
| Non-repeatable read | The same row read twice returns different values. |
| Phantom | The same predicate read twice returns a different set of rows. |
| Write skew | Disjoint writes break a rule both transactions checked. Not in the ANSI table. |
| Default locking | A plain read locks nothing; a write locks its row until commit. |
| Read Committed | Promises committed data. PostgreSQL takes a new snapshot per statement. The default. |
| Repeatable Read | Promises a re-read returns the same value. PostgreSQL keeps one snapshot per transaction (snapshot isolation); write skew is still possible. |
| Serializable | Promises a result equal to some serial order. PostgreSQL adds SSI to the snapshot; retry on `40001`. |
| Fixing a read-modify-write | 1 atomic conditional `UPDATE` · 2 `SELECT ... FOR UPDATE` · 3 version column with retry · 4 Serializable with retry |
| Fixing write skew | A guard row every writer locks · a constraint · Serializable |
| Unknown commit outcome | Don't retry blindly; check by operation ID. |
| MVCC in PostgreSQL | `UPDATE` writes a new tuple and sets the old one's `xmax`. A snapshot is `xmin:xmax:in-progress IDs`. |
| Cleanup | VACUUM removes versions older than the oldest snapshot, so one open transaction stops cleanup in every table. |
| Wraparound | Freeze before `age(datfrozenxid)` nears 2 billion; alert at 1 billion. |

## 14. Related Notes

- [Concurrency Control](02-concurrency-control.md): the same machinery from the engine side, with latches, the lock manager, 2PL variants, and how real engines compose the layers.
- [Distributed Transactions](03-distributed-transactions.md): what atomicity and isolation cost once a transaction spans machines, and the anomalies a saga re-introduces at the business level.
- [Idempotency Tokens](04-idempotency-tokens.md): the request-level version of the same problem, where the retry rather than the concurrent transaction is what duplicates the write.
- [Consensus, Leases, and Fencing](05-consensus-leases-and-fencing.md): single-writer enforcement when the writers are separate processes.
- [Database Storage Engines](../04-storage/03-database-storage-engines.md) for the on-disk form of version chains and undo records.
- [Write-Ahead Logging and Crash Recovery](../04-storage/02-write-ahead-logging.md) for commit durability.
- [Operating Indexes](../03-data-modeling/10-operating-indexes.md): bloat, the visibility map, and index-only scans.

Sources for implementation details: [PostgreSQL isolation](https://www.postgresql.org/docs/18/transaction-iso.html), [transaction IDs](https://www.postgresql.org/docs/18/transaction-id.html), and [vacuuming](https://www.postgresql.org/docs/18/routine-vacuuming.html). Operational thresholds above are examples, not vendor defaults.
