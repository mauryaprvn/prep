# Transaction Isolation and MVCC

Customer Alice, account number ending in 8841, had $100 in her checking account on Tuesday morning. By Tuesday evening, her balance read $70. But the daily reconciliation pulled from the card network and the bill-pay system shows $60 of money actually left her account, $30 to an ATM withdrawal in Seattle at 09:14:02, and $30 to her electric utility at 09:14:02 as well. Same minute. Same second.

The account balance is wrong by $30. Worse, nobody can find where the missing $30 went. There's no error log. No exception. No failed transaction. The application code did everything it was written to do. The database accepted every write. And yet, somehow, an account that should read $40 reads $70, and Alice has effectively been *given* $30 by the bank, which the bank will eventually have to either claw back or eat.

You ask to see the application code. It's the obvious shape any developer would write:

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

Read the balance. Check it's enough. Write the new balance back. Three lines of logic. The kind of code that gets written in five minutes and ships for years.

Then you look at the timestamps in the database log, and the picture sharpens. Two calls to `Debit(alice, 30)` arrived at almost exactly the same moment, on two different application servers. One from the ATM network, one from the bill-pay system. They interleaved like this, and the interleaving is the whole bug:

![Two $30 debits read the same balance before either writes, so the second overwrites the first](assets/transaction-isolation-and-mvcc/01-lost-update.svg)

Both transactions read $100. Both computed `100 - 30 = 70`. Both wrote $70 back. The second write didn't see the first one. It overwrote it with a value computed from stale data. Two real $30 debits collapsed into a single $30 update to the row. Alice's balance is $70, but $60 of her money is gone. The bank just lost $30.

You stare at the timeline. The code did exactly what it was written to do. The database executed every statement faithfully. Neither service crashed, neither network call failed, neither timeout fired. And yet the system, taken as a whole, did the wrong thing.

This is the moment the words *transaction isolation* stop being something you remember from a database class and start feeling like a property you wish someone had loudly explained to you on day one of your career. Somewhere in that interleaving, the second transaction should have noticed that the row it was about to update was no longer what it had read. Or, better. The first transaction should have been able to lock the row in a way that made the second one wait. Or, better still. The database should have refused to commit both, and forced one of them to retry against fresh data.

There are several mechanisms that would have prevented this, and the database vendors have spent forty years arguing about which one is best. The names you might have heard, *Read Committed*, *Repeatable Read*, *Serializable*, *Snapshot Isolation*, *MVCC*, are not random database trivia. Each one is a specific contract about *what concurrent transactions are allowed to see of each other*, and each one would have failed (or saved) Alice in this scenario in a different way.


## 1. Serializability, the correctness target

Forget the database for a minute. Imagine a perfect, magical accounting system. You can submit transactions to it, debits, credits, transfers, queries, and the system processes them. You don't know how. You don't care how. The only promise it makes is this:

> Each transaction will run as if it were the only transaction in the world. No other transaction will be visible to it. Its reads will not see anyone else's in-progress writes. Its writes will not be affected by anyone else's concurrent reads. When it commits, the world updates atomically with its changes, and the next transaction starts from that new world.

This promise has a formal name: **serializability**. It says that even though many transactions might run at the same time on the same data, the *final result* must be equivalent to *some* sequential execution of those transactions one after another, in some order. The database is allowed to be clever about how it schedules things internally. It can interleave operations, run things in parallel, whatever it wants, but the observable outcome must be indistinguishable from running them one at a time.

Stop and notice what this promise gives you as a developer. If serializability is in force, the three-line `Debit` function from the opening is *correct*. No interleaving can hurt it. You can reason about it the way you reason about single-threaded code: read the balance, check it, subtract, write back. Done. The database guarantees that whatever other transactions are doing concurrently, the effect of yours will look like it ran alone.

Serializability is, in a real sense, the only isolation contract a working programmer ever actually *wants*. Everything weaker than serializability requires you to think about what other transactions might be doing while yours runs, and that thinking is hard, error-prone, and almost never done correctly. The history of database bugs is largely the history of programmers writing code that would be correct under serializability and running it on a database that quietly gave them something weaker.

### Re-examining Alice's incident through this lens

Run a serializable database on Alice's two debits. There are exactly two possible serial orderings:

Ordering 1: A runs first, then B.

```text
Alice starts at $100.
Transaction A reads $100, checks 100 ≥ 30, writes $70. Commits.
Alice is now at $70.
Transaction B reads $70, checks 70 ≥ 30, writes $40. Commits.
Alice is now at $40.  ← correct
```

Ordering 2: B runs first, then A.

By symmetry, the result is also $40.

Those are the only two serial orderings. Both produce the same answer: $40. And $40 is the *only* answer a serializable database is allowed to produce, because every legal observable outcome must match *some* serial ordering, and both serial orderings agree.

Now look at what actually happened: Alice's balance ended at $70. There is no serial ordering of `Debit(alice, 30)` and `Debit(alice, 30)` that produces $70 as the final balance. *None.* The result we observed cannot be explained by any legal interleaving of the two transactions. Therefore, the execution we got was not serializable. The database we were using offered a weaker contract than the magical one, and the gap between what we wanted and what we got is exactly the gap Alice's missing $30 fell into.

This is what isolation levels are, formally. Each isolation level is a precise statement of *how much weaker than serializability* the database is permitted to be. Serializable forbids every anomaly. Each weaker level permits a specific named set of anomalies in exchange for cheaper execution. When someone says "we run at Read Committed," they are saying, whether they realize it or not, *"we accept that some non-serializable outcomes will happen in production, in exchange for throughput."*

### Why don't we just always run Serializable, then?

This is the obvious question and it deserves a direct answer: because serializability is expensive, and for many workloads the cost would dominate everything else the database does. Concretely:

- To guarantee serializability, the database must either (a) take enough locks to prevent any non-serializable interleaving: which means readers block writers and writers block readers, and your concurrency collapses, or (b) track every read and write that every transaction performs and abort transactions at commit time whenever it detects a conflict that would violate serializability. Option (a) is the *pessimistic* approach (2PL, two-phase locking); option (b) is the *optimistic* approach (SSI, serializable snapshot isolation, which Postgres uses for its Serializable level).
- Both approaches cost real CPU, memory, and, in the case of (b), wasted work when transactions get aborted and have to retry. On a busy OLTP database, the difference between Serializable and Read Committed can be a factor of two or three in throughput.
- Most workloads, most of the time, don't actually need serializability. A query that reads a customer's last login time doesn't need to be protected against phantom rows. A pageview counter that occasionally undercounts by one is fine. Paying the full Serializable tax for every transaction would be like running every HTTP request through a global lock just in case one of them mattered.

So databases offer a *menu* of isolation levels, and the developer is expected to pick the weakest level that's still correct for their workload. The trouble, and it is a real trouble, is that this menu is widely misunderstood, the default is often weaker than people think, and "correct for my workload" is a judgment call that requires understanding exactly which anomalies each level permits.

That menu is the next section. We're going to walk through the four classical anomalies, lost update, dirty read, non-repeatable read, phantom read, and then look at the ANSI SQL isolation levels as a table that says, for each level, which anomalies it forbids and which it permits. By the end of the next section, you'll be able to look at any piece of code and ask the right question: *which anomalies could break me?*, and from that, pick the isolation level you actually need.

Serializability is the contract every programmer wants and almost no programmer gets by default. The gap between the two is where Alice's $30 went, and the rest of this note is about where that gap sits at each isolation level.


## 2. The four anomalies

If isolation levels are defined by *which anomalies they forbid*, then we need to know the anomalies before the levels make any sense. There are four classical ones. Each is a specific way concurrent transactions can interfere with each other, each has a name that has been stable in the database literature for forty years, and each can be demonstrated in a two-column timeline that fits on a napkin.

One of them already cost Alice $30. It has a name, and three siblings.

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

**One-line takeaway:** *Read-modify-write on the same row by concurrent transactions causes one write to silently overwrite the other.*

Lost update is the bug Alice's incident demonstrated. It's the most common production-impacting anomaly because it doesn't require any unusual timing, any two debits, any two counter increments, any two upvotes on the same record can produce it.

### Anomaly 2: Dirty Read

One transaction reads a value that another transaction has written but not yet committed. If the writer then rolls back, the reader has acted on data that, officially, never existed in the database.

```text
T1: Refund $50 to Alice            T2: Email Alice her balance
─────────────────────────────────  ─────────────────────────────────
BEGIN
UPDATE balance = balance + 50
(alice's balance row now shows
 150 to anyone reading it)
                                   BEGIN
                                   SELECT balance → 150
                                   send_email("Your balance: $150")
                                   COMMIT
ROLLBACK  ← refund failed
(alice's balance is back to 100,
 but the email said $150)
```

**One-line takeaway:** *Reading a writer's uncommitted state means you can act on data that gets rolled back behind you.*

Dirty reads are the most obviously wrong anomaly, virtually every database forbids them by default, and the only ANSI level that allows them is *Read Uncommitted*, which essentially no one runs on purpose. (Postgres famously refuses to allow it at all; if you request Read Uncommitted, you get Read Committed.) Still, knowing what a dirty read *is* matters, because the other anomalies are defined in contrast to it.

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

**One-line takeaway:** *A transaction cannot trust that a row it read earlier still has the same value if it reads it again later.*

This breaks transactions that read the same row more than once and assume the value is stable, auditing code, multi-step calculations, anything that reads-then-checks-then-reads. The classic fix is to capture the value in a local variable on first read and never re-query, but that's a fragile discipline, and the right fix is an isolation level that forbids it.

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

**One-line takeaway:** *A transaction cannot trust that the set of rows matching a predicate is stable, new rows can appear underneath it.*

Phantoms are subtler than non-repeatable reads. A non-repeatable read is about a row whose *value* changed; a phantom is about a row that *didn't exist before* but exists now. Defending against phantoms is strictly harder than defending against non-repeatable reads, because the database has to lock not just the rows that *were* read but the *predicate space*, "no one can insert a row matching `status='pending'` while I'm in this transaction." Most databases use *predicate locks* or *range locks* for this; some achieve it through MVCC snapshots, which we'll see later.

### The vocabulary, compressed

Side by side, each anomaly reduces to one line:

| Anomaly | What you read | What another transaction did | What you saw |
|---|---|---|---|
| Lost Update | A row's value | Wrote a new value based on the same read | Your write overwritten by theirs |
| Dirty Read | A row's value | Wrote it (but didn't commit) | A value that may not exist after rollback |
| Non-Repeatable Read | A row's value | Updated it and committed | A different value on re-read |
| Phantom Read | A set of rows by predicate | Inserted a new matching row | A new row on re-query |

Later literature adds write skew, read skew and the serialization anomaly, none of which are in the original ANSI definition. They matter for snapshot isolation specifically, and section 7 takes them up. The four above are enough to read the classical isolation levels.

The question to carry into any code review is which of these four could happen here, and whether the code would be wrong if it did. Most code tolerates phantoms. Most code does not tolerate lost updates. Once the question is precise, the level is a lookup.


## 3. The ANSI levels, and where they diverge from practice

The ANSI SQL-92 spec defined four isolation levels, named by which anomalies each is permitted to allow. You've seen this table in every database textbook ever written:

| Isolation Level | Dirty Read | Non-Repeatable Read | Phantom Read |
|---|---|---|---|
| Read Uncommitted | Possible | Possible | Possible |
| Read Committed | Prevented | Possible | Possible |
| Repeatable Read | Prevented | Prevented | Possible |
| Serializable | Prevented | Prevented | Prevented |

That's the canonical answer. Walk down the rows: each level is strictly stronger than the one above it, each forbids one more anomaly, and Serializable is the top of the ladder. Read across, and you get a clean menu of tradeoffs. The spec is the spec, the table is the table, you pick a level and you're done.

You will notice immediately that "Lost Update", the anomaly that cost Alice $30 in the opening, is not in the table. That is not an oversight here; it is not in the original ANSI spec either. The 1992 committee considered lost update either a consequence of non-repeatable reads (and therefore implicitly handled by Repeatable Read or stronger) or a write-write conflict outside the formal model. We'll come back to this gap in a moment, because it matters.

### What each level actually means in plain English

Read down the table once more, but this time with what each level lets you *assume* in your application code:

- **Read Uncommitted**: anything goes. You might read values that get rolled back behind you. The database promises nothing about consistency between transactions. Almost no one runs this on purpose. Postgres famously *refuses* to implement it: if you ask for Read Uncommitted in Postgres, you silently get Read Committed.
- **Read Committed**: you can only read values that some transaction has actually committed. But *between* two reads in your own transaction, the world can change underneath you. The same SELECT, twice, can give two different answers. This is the default isolation level in Postgres, Oracle, and SQL Server. Most code in the wild is running here, whether the developer realizes it or not.
- **Repeatable Read**: once your transaction reads a row, that row's value is *frozen* for your transaction. You can re-read it and get the same answer. But new rows matching your *predicates* can still appear: phantoms.
- **Serializable**: the contract from section 1. Your transaction behaves as if it were the only one in the universe. No anomalies. The most expensive level. Not the default anywhere.

That's the spec's story. Now let me tell you what's actually true.

### The first complication: lost update isn't on the table, but it should be

If you run two concurrent `Debit(alice, 30)` transactions at Read Committed, Postgres's default, what happens? Re-read the timeline from the opening. Both transactions read $100. Both pass the balance check. Both write $70. The second `UPDATE` is not a dirty read (it's reading a committed value), not a non-repeatable read (it doesn't re-read), and not a phantom read (no predicate involved). The spec's table says Read Committed forbids dirty reads, so we're fine, right?

We're not fine. Alice still loses $30. Read Committed does *not* prevent lost update under the read-modify-write pattern, because the spec's anomaly list was missing it.

This is the single most important thing to internalize about the ANSI table: the levels are defined by what they forbid from a small list of anomalies, and that list is incomplete. A database can be ANSI-compliant at Read Committed and still allow your application to lose updates. To prevent lost update at Read Committed, you have to add your own machinery, `SELECT ... FOR UPDATE`, or a version column, or an atomic `UPDATE ... SET balance = balance - 30 WHERE id = 'alice' AND balance >= 30`. The database won't do it for you unless you specifically opt in to a higher level (and even then, see the next complication).

### The second complication: vendors lie about what their levels do

The ANSI spec describes isolation levels by what they forbid. It does *not* describe how they should be implemented. Different databases pick different implementations, and the resulting behavior diverges from the spec in ways that have caused production incidents for thirty years.

The worst offender by reputation is Postgres's "Repeatable Read." What Postgres calls Repeatable Read is actually a different (and stronger) isolation level called **Snapshot Isolation**. The whole transaction sees a consistent snapshot of the database from the moment it started. This is strictly stronger than ANSI Repeatable Read on most dimensions. It actually *does* prevent phantom reads in many cases, because the snapshot is frozen at transaction start and inserts after that point are invisible. But it introduces a new anomaly the ANSI spec doesn't name, called **write skew**, where two transactions read overlapping data and make decisions that, taken together, violate a constraint that each individual decision would have respected. (We'll meet write skew properly when we get to MVCC; for now, just know that Postgres's Repeatable Read is *not* what the spec says Repeatable Read is.)

**MySQL/InnoDB's "Repeatable Read"** is yet another animal: it also uses snapshots, but it adds *gap locks* and *next-key locks* to prevent phantom reads in some cases (and to enable some classic deadlock scenarios). InnoDB's Repeatable Read is the default in MySQL, and the gap-locking behavior surprises a lot of developers coming from Postgres.

**Oracle's "Serializable"** is also Snapshot Isolation under the hood, not true serializability, it's vulnerable to write skew. Oracle does not implement a true Serializable level.

**Postgres's "Serializable"**, since version 9.1, *is* true serializability. It uses Serializable Snapshot Isolation (SSI), which we'll see in detail later. Postgres is one of the few mainstream databases that gives you genuine ANSI Serializable behavior.

What this means for you, practically: when you write "I need Repeatable Read," that statement is ambiguous until you also name the database. The actual table for real-world databases is closer to this:

| Level you ask for | Postgres gives you | MySQL/InnoDB gives you | Oracle gives you |
|---|---|---|---|
| Read Uncommitted | Read Committed | Read Uncommitted | Read Committed |
| Read Committed | Read Committed | Read Committed | Read Committed |
| Repeatable Read | Snapshot Isolation | RR + gap locks | Snapshot Isolation |
| Serializable | True Serializable (SSI) | RR + gap locks (≈ SI) | Snapshot Isolation |

Notice that "Serializable" in MySQL and Oracle is *not* the same thing as "Serializable" in Postgres. Notice also that MySQL's "Serializable" is structurally weaker than Postgres's. Notice that the only database in this table that gives you the strongest level the spec describes, when you ask for it, is Postgres, and even then only since 2011.

### The third complication: the default is almost always Read Committed

Add this on top of vendor divergence: the *default* isolation level on virtually every mainstream OLTP database is Read Committed (MySQL is the exception with Repeatable Read by default). That means every connection your application makes, every transaction your code begins without specifying an isolation level, runs at Read Committed unless you explicitly ask for stronger.

So the world we live in is: most application code is running at Read Committed, most developers don't realize that's what's happening, Read Committed permits lost update under read-modify-write, and the spec table you learned in school doesn't even *mention* lost update. The reason production has so many subtle data races is not that the database is buggy, it's that everyone is running at a level that's weaker than they think it is, against a spec that's weaker than they need it to be.

### What to do with this

Three practical takeaways carry forward:

1. Know your database's defaults. Run `SHOW transaction_isolation;` in your production Postgres and find out where you're actually at. Most likely it's Read Committed.
2. Don't trust the ANSI table. Use it as a starting vocabulary, then check what your specific database gives you when you ask for a given level. The Postgres docs and the MySQL docs both have specific sections on how their levels diverge from the spec; read them.
3. **Read Committed is fine for almost everything *except* the cases where it isn't.** The places it isn't fine are: read-modify-write patterns (lost update), multi-step calculations that read the same data twice (non-repeatable read), and queries that depend on a set of rows being stable (phantoms). For each of those, you need *either* a stronger isolation level *or* application-level mechanisms (locks, version columns, atomic SQL).

the next section picks up exactly there: the practical fix for the most common case, Alice's lost update, using the two patterns developers actually reach for in production. After that, we'll dive into MVCC itself and finally see what's happening underneath all this when Postgres serves you a "snapshot."


## 4. Fixing Alice: pessimistic and optimistic

We're going to fix the `Debit` function from the opening two different ways. Both fixes work. Both are widely used in production. They have very different performance profiles, very different failure modes, and very different feels in code. Knowing which one to reach for is one of the most important judgment calls a database-touching engineer makes.

The two patterns are called **pessimistic** and **optimistic** concurrency control, and they correspond to two different beliefs about what's about to happen:

- **Pessimistic** assumes "another transaction is probably about to touch this row, so I'll grab a lock and make them wait." Take the lock first; if there's a conflict, the second arrival waits.
- **Optimistic** assumes "another transaction probably *isn't* about to touch this row, so I'll just try my update and check at the end whether anyone got in my way." No locks; instead, detect conflict at commit time and have the loser retry.

Both prevent Alice's $30 from going missing. They get there by very different paths.

### Pessimistic: SELECT ... FOR UPDATE

The pessimistic fix is one line in the SQL: change the `SELECT` that reads the balance to a `SELECT ... FOR UPDATE`. That phrase tells Postgres to *take an exclusive row-level lock* on the row being read, held until the transaction commits or rolls back. Any other transaction that tries to `SELECT ... FOR UPDATE` or `UPDATE` the same row will block until the first transaction finishes.

```go
func Debit(ctx context.Context, db *sql.DB, accountID string, amount int64) error {
    tx, err := db.BeginTx(ctx, nil)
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

The second transaction was *forced to wait* until the first one committed, then read the now-current value of $70 and computed the correct subtraction. Lost update prevented.

This is the simplest fix to reason about. The downside is the part you can't see: while T1 is doing its work, T2 is *blocked.* Throughput on contended rows collapses to whatever the slowest holder of the lock takes to commit. If every debit takes 50 ms, you get 20 debits per second per account, period. Worse, if `Debit` happens to do something slow inside the transaction, a network call, a complex computation, a wait for user input, that slow operation now serializes all concurrent debits on the same row.

There's a second hazard: deadlocks. Two transactions that lock multiple rows in different orders can deadlock. Imagine a transfer: `Transfer(alice, bob, 30)` locks alice then bob; concurrently `Transfer(bob, alice, 30)` locks bob then alice. Each is holding what the other wants. Postgres will detect this within a few hundred milliseconds and abort one of the transactions with a deadlock error, your code has to handle it. The classic prevention is to always lock rows in a consistent order (e.g., by account ID, lexicographically), which works but requires every code path that locks multiple rows to remember the rule.

### Optimistic: a version column and a conditional UPDATE

The optimistic fix doesn't lock anything. Instead, it adds a `version` column to the `accounts` table:

```sql
ALTER TABLE accounts ADD COLUMN version BIGINT NOT NULL DEFAULT 0;
```

The handler reads the row *with* its version, computes the new value, and writes back *only if the version is still what we read*. The UPDATE includes the version in its `WHERE` clause and increments it as part of the SET:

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

        rows, _ := res.RowsAffected()
        if rows == 1 {
            return nil // success
        }

        // rows == 0 → someone else updated the row between our read and our write.
        // Sleep with backoff and retry from a fresh read.
        time.Sleep(backoff + time.Duration(rand.Int63n(int64(backoff))))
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

T2's first UPDATE affected zero rows because the version in the database had moved on. The `rows == 0` branch is how we detect "someone else got there first", and the retry loop reads fresh data and tries again. The customer experiences a tiny extra latency on the second attempt but the lost update is prevented.

The pattern has a name in the database world: compare-and-swap on a row. It's the same idea as atomic CAS in concurrent programming, read a value plus its version, compute, write back conditionally, applied at the database row level.

### Atomic SQL, a third option in disguise

There's a special case worth naming. Some operations don't need a read-modify-write pattern at all because the math can be expressed directly in SQL:

```go
res, err := db.ExecContext(ctx, `
    UPDATE accounts
       SET balance = balance - $1
     WHERE id = $2 AND balance >= $1
`, amount, accountID)
rows, _ := res.RowsAffected()
if rows == 0 {
    return errors.New("insufficient funds or account missing")
}
```

This is one SQL statement. The database evaluates `balance - $1` and the `balance >= $1` predicate atomically against the current row. No interleaving is possible because there is only one operation. This is the *simplest* fix to Alice's problem, and when it applies, when your business logic can be expressed as a single conditional UPDATE, it's strictly better than both the pessimistic and optimistic patterns above.

The catch is that not every operation fits this shape. A transfer that touches two rows; a debit that consults a daily-limit table; anything that needs to read more than one piece of data and then decide. These can't collapse to a single statement and you're back to picking pessimistic vs optimistic. But for plain counter increments, balance debits with simple constraints, and similar single-row operations, the atomic UPDATE is the right move and you should reach for it first.

### Which to pick

The two patterns are not interchangeable. They have different ideal workloads:

| Dimension | Pessimistic (`FOR UPDATE`) | Optimistic (version column) |
|---|---|---|
| Best when | Contention is high; conflicts are common | Contention is low; conflicts are rare |
| Throughput under contention | Drops linearly (serialized) | Drops faster than linearly (retries pile up) |
| Throughput with no contention | Slight overhead (row lock acquire) | Zero overhead (just an extra column check) |
| Deadlock risk | Yes, must lock multi-row updates in consistent order | No |
| Holds DB resources | Yes (row lock held until commit) | No (no locks, retries are stateless) |
| Failure mode | Blocking; worst case timeout | Retry exhaustion; client sees an error |
| Code complexity | Low (one SQL change) | Medium (retry loop, version column, schema migration) |

The rule of thumb I use: pessimistic by default when conflicts are expected, optimistic when conflicts are rare. For a checking account with frequent concurrent debits, pessimistic (`FOR UPDATE`) is usually right. The contention is real and the blocking serializes correctly. For an `inventory_items` table where any given item is updated maybe once an hour, optimistic is better. You avoid the lock overhead in the 99.9% of cases where there's no conflict.

A third rule sits above both: prefer atomic SQL when the operation fits. A `UPDATE balance = balance - $1 WHERE id = $2 AND balance >= $1` is simpler than `FOR UPDATE`, has no retry loop, no version column, and no deadlock risk. The cases it doesn't cover are exactly the ones where you actually need the more sophisticated patterns.

### What Serializable would have done for free

Notice what both fixes have in common: they're *manual.* The developer has to know that this code path is vulnerable to lost update, remember to add `FOR UPDATE` or a version column, get the retry logic right, and not forget on the next feature that touches the same table. Every place in your code base that does a read-modify-write is a separate opportunity to forget.

Serializable isolation gives you all of this protection *for free*, across every row, without you having to add a single thing to the SQL. Run `Debit` at `SET TRANSACTION ISOLATION LEVEL SERIALIZABLE` and Postgres will detect the conflict between two concurrent debits at commit time and abort one of them with a `40001 serialization_failure` error. The application still has to retry on that error (just like the optimistic pattern), but you don't have to add per-table version columns or remember to `FOR UPDATE` in fifty different code paths. The whole class of "I forgot to lock this row" bugs disappears.

The catch is the one section 1 noted: serializable is expensive and it is not the default. Section 8 shows what Postgres does to make it affordable.

That leaves the mechanism underneath every level named so far, which is how a database hands each transaction its own consistent view of the data without locking any of it.


## 5. MVCC: every row is a chain of versions

Here is the single idea behind MVCC. Read it once before any code:

> When a transaction "updates" a row, the database does not modify the row in place. It marks the old row as obsolete (as of this transaction) and inserts a brand new row with the updated values. Both the old and the new row coexist physically in the table for some time. Other transactions, reading concurrently, can be directed to *either* version depending on when they started.

That's it. That's the whole mechanism. Everything else, snapshots, visibility rules, VACUUM, the long-transaction problem, why writers don't block readers, is a consequence of this one design choice.

The textbook name for this is *multi-version concurrency control*. The reason it works is that, at any given moment, the database isn't a set of single-valued rows, it's a set of rows where each one has a *history*, and concurrent transactions are reading different points in that history. The reason it's *cheap* is that creating a new version is just an insert, no different from any other insert; no locks are taken on the old version; readers and writers don't contend.

The bookkeeping that makes this work is two hidden columns on every row.

### The hidden columns: xmin and xmax

Every row in every table in Postgres has two columns you don't see in `\d`: `xmin` and `xmax`. They are system columns, always present, always populated, and Postgres uses them to decide which version of a row is visible to which transaction.

- **`xmin`**: the ID of the transaction that *created* this row version.
- **`xmax`**: the ID of the transaction that *deleted or updated* this row version. Zero (well, `0::xid`) if the row is still live.

Transaction IDs (`xid`s) are 32-bit unsigned integers that Postgres hands out monotonically. Every transaction that does any write gets one. Transaction 100 is older than transaction 101, which is older than 102, and so on, forever (well, until 4 billion, wraparound is a real concern that we'll touch on later).

You can see these columns directly. Open `psql` and run a query that asks for them:

```sql
postgres=# SELECT xmin, xmax, * FROM accounts WHERE id = 'alice';
 xmin | xmax |  id   | balance | version
------+------+-------+---------+---------
  847 |    0 | alice |     100 |       0
```

Translate that row: the row was created by transaction 847; xmax is 0, meaning no transaction has yet deleted or updated it. As far as the world is concerned, this is the live version.

Updating Alice's balance shows what happens to the physical storage.

### Watching an UPDATE in slow motion

![One logical row stored as three physical versions, each tagged with the transaction that created and superseded it](assets/transaction-isolation-and-mvcc/02-version-chain.svg)

Open a fresh transaction and update the row:

```sql
postgres=# BEGIN;
BEGIN
postgres=# SELECT txid_current();  -- get our transaction ID
 txid_current
--------------
          848
postgres=# UPDATE accounts SET balance = 70 WHERE id = 'alice';
UPDATE 1
postgres=# COMMIT;
COMMIT
```

We were transaction 848, and we set Alice's balance to 70. Naively you'd expect the row to now read `(alice, 70)`, with the storage having been overwritten. That is not what happened. What actually happened is this:

1. Postgres found the existing row with `xmin=847, xmax=0`.
2. It set the existing row's `xmax` to 848, marking it "obsolete as of transaction 848."
3. It inserted a new row into the table with `xmin=848, xmax=0, balance=70`.

So the table now contains *both* rows. The query above only showed one because Postgres's normal visibility rules hide the obsolete version, but a low-level inspection tool would reveal both. Let me show you what's there using the `pageinspect` extension (a real diagnostic tool that ships with Postgres):

```sql
postgres=# SELECT t_xmin, t_xmax, t_data
postgres-#   FROM heap_page_items(get_raw_page('accounts', 0));
 t_xmin | t_xmax |   t_data
--------+--------+-------------------
    847 |    848 | (alice, 100, 0)   ← old version, marked dead by tx 848
    848 |      0 | (alice,  70, 1)   ← new version, live
```

Both rows physically exist in the same data page. The old version's `xmax=848` says "this version is no longer current as of transaction 848." The new version's `xmin=848, xmax=0` says "this version was created by 848 and is still live."

If you re-run the normal `SELECT xmin, xmax, * FROM accounts` query now, you'll see only the new row, because Postgres's normal visibility logic hides the old one from queries that started after transaction 848 committed. But the old row is still *physically there*, taking up space, until VACUUM comes along and reclaims it.

### What DELETE does (less than you'd think)

DELETE is even simpler than UPDATE. Postgres doesn't actually remove the row from the data file; it just sets the row's `xmax` to the deleting transaction's id, marking it dead.

```sql
postgres=# BEGIN;
postgres=# SELECT txid_current();  → 849
postgres=# DELETE FROM accounts WHERE id = 'alice';
postgres=# COMMIT;
```

After this, the row physically remains in storage with `xmin=848, xmax=849`. To any transaction that started after 849 committed, the row is invisible. The visibility rule sees the non-zero `xmax` and says "deleted, skip." To a transaction that started *before* 849 (and is still running), the row is still visible, because that transaction was alive before the delete happened.

This is the reason Postgres doesn't need a separate "tombstone" mechanism that some other databases use. The row *is* its own tombstone, marked by xmax.

### What INSERT does (the simplest case)

INSERT just writes a new row with `xmin` set to the inserting transaction's id and `xmax` set to 0. Nothing else moves. There's no in-place modification because there's nothing to modify.

The clean pattern: every row's life is `xmin=creator_xid, xmax=0` for as long as it's live, then `xmin=creator_xid, xmax=deleter_or_updater_xid` once it's been deleted or updated. Once `xmax` is set and that transaction has committed and no live transaction can still see this version, the row is dead and a future VACUUM will reclaim its storage.

### Where this gets us

That bookkeeping answers the question section 1 left open: how a database gives one transaction a consistent snapshot without locking anything.

The answer is that it never has to lock anything. The old version of every row is still physically present in the table, tagged with the transaction that obsoleted it. A transaction that wants to read "the database as it was when I started" doesn't need a lock or a snapshot copy of the data. It just needs to know which versions to read and which to skip. That decision is made on the fly by looking at `xmin` and `xmax` on each row and comparing them to information the transaction captured when it started.

That decision procedure, the rule for "which version is visible to this transaction?", is the part we haven't written down yet. It's three lines of pseudo-code, but until you've seen it written out, the words "snapshot" and "visibility" are just hand-waving. the next section is that decision procedure: the **visibility rule**, in plain English and in pseudo-Go, with worked examples showing how the same row stack appears differently to two different transactions.

After we've nailed the visibility rule, every isolation level from section 3 will reduce to a one-line difference in how the snapshot is taken, and you'll see, mechanically, why Postgres's Read Committed and Repeatable Read are the same machinery with different snapshot-acquisition policies.


## 6. The visibility rule

Here is the entire decision procedure Postgres runs to answer the question *"is this row version visible to me?"* It runs once per row, per read. It is the heart of MVCC.

We're going to build it up in three steps: what a snapshot actually is, what the visibility rule does with that snapshot, and how the isolation levels from section 3 are just different policies for *when* you take the snapshot.

### What a snapshot is (three pieces of information)

When a transaction acquires a snapshot, it captures exactly three things from the database's global transaction state:

1. **`xmin_snapshot`**: the *lowest* transaction ID that is still in-flight (uncommitted) at this moment. Any transaction with a smaller xid is definitely committed or aborted.
2. **`xmax_snapshot`**: the *next* transaction ID that will be assigned. Any transaction with this xid or higher hadn't started yet when we took the snapshot, and from our perspective doesn't exist.
3. **`xip_list`**: the explicit list of transaction IDs that are currently in-flight (between `xmin_snapshot` and `xmax_snapshot`). These are the holes, transactions that are alive at this instant but might commit or abort later.

A snapshot is, in short, a frozen view of *which transactions had finished* at the moment the snapshot was taken. That's all. No copy of the data, no locks, no allocation proportional to table size, just three small fields recording the state of the transaction system at one instant.

You can see this directly in Postgres. Inside a transaction, `pg_current_snapshot()` returns the snapshot for that transaction:

```sql
postgres=# BEGIN;
postgres=# SELECT pg_current_snapshot();
 pg_current_snapshot
---------------------
 1003:1006:1004,1005
```

Read that as: `xmin_snapshot=1003` (everything below 1003 is finished), `xmax_snapshot=1006` (nothing at 1006 or above exists yet from our perspective), `xip_list={1004, 1005}` (these two transactions are currently in-flight). Our own transaction id is somewhere in this range; if we're 1006, we just started.

### The visibility rule, in pseudo-Go

![A snapshot's three fields deciding which of four row versions a transaction may see](assets/transaction-isolation-and-mvcc/03-visibility-rule.svg)

Given the snapshot, here's the rule the database runs for each row version it considers returning. The pseudo-code is intentionally close to what Postgres actually does in `HeapTupleSatisfiesMVCC`:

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

That's it. Eight conditions, two phases. The two phases ask the same question, *had this transaction finished, from our perspective, when we took our snapshot?*, first for the row's creator (`xmin`), then for the row's deleter (`xmax`). A version is visible if and only if its creator finished in our past AND its deleter (if any) is in our future or aborted.

The `snap.Contains(xid)` check is the in-flight list: did this xid happen to be one of the holes that was alive at snapshot time? If so, treat it as "not yet committed," even if it has committed *now*, because from our snapshot's point of view, it was still running.

### A worked example: two transactions, one row, two views

Run the rule against a concrete situation. Suppose Alice's accounts row has been touched twice. First, transaction 100 created the row; later, transaction 200 updated it. The table physically contains two row versions:

```text
Version A: xmin=100, xmax=200, balance=100  ← created by 100, obsoleted by 200
Version B: xmin=200, xmax=0,   balance=70   ← created by 200, still live
```

Now two transactions try to read Alice's balance.

**Transaction T1** started at xid 150 (after 100 committed but before 200 had even started). Its snapshot is `xmin_snapshot=150, xmax_snapshot=151, xip_list=[]`: at the moment T1 started, every transaction below 150 was done, nothing was in flight, and nothing at 151 or above had started yet. T1 runs the rule on each version:

- **Version A** (xmin=100, xmax=200):
  - Creator 100: `100 < 151` ✓, not in xip_list ✓, committed ✓ → row is born for T1.
  - Deleter 200: `200 >= 151` ✓: the deleter is from the future, so for T1 the row is still alive.
  - **Visible.** T1 reads `balance=100`.
- **Version B** (xmin=200, xmax=0):
  - Creator 200: `200 >= 151`: the creator is from the future, this version doesn't exist for T1.
  - **Not visible.**

T1 sees Alice with a $100 balance. Even though we (the operator) know transaction 200 has since committed and the "real" balance is now $70, T1 is correctly looking at the past.

**Transaction T2** started at xid 250 (after both 100 and 200 committed). Its snapshot is `xmin_snapshot=250, xmax_snapshot=251, xip_list=[]`. T2 runs the rule:

- **Version A** (xmin=100, xmax=200):
  - Creator 100: committed before our snapshot ✓ → born.
  - Deleter 200: `200 < 251` ✓, not in xip_list ✓, committed ✓ → dead.
  - **Not visible.**
- **Version B** (xmin=200, xmax=0):
  - Creator 200: `200 < 251` ✓, not in xip_list ✓, committed ✓ → born.
  - Deleter is 0: still live.
  - **Visible.** T2 reads `balance=70`.

T2 sees Alice with a $70 balance.

Two transactions, same query, two correct different answers. Both views of the database are internally consistent. Neither one ever blocked. And the database did this by storing both physical rows and running a fast in-memory rule per row to pick the right one. That's MVCC.

### The one knob that turns Read Committed into Repeatable Read

We now have everything we need to see the difference between Postgres's two main isolation levels. The mechanism, xmin, xmax, snapshots, the visibility rule, is *identical* for both levels. Only one thing differs: when does the transaction acquire its snapshot?

- **Read Committed**: a fresh snapshot is acquired *at the start of each statement.* The transaction's first SELECT gets snapshot S1. While the transaction is processing, other transactions can commit. The transaction's second SELECT gets a *new* snapshot S2 that includes whatever committed in the interval. Same transaction, two different snapshots, two potentially different views of the world.
- **Repeatable Read** (also known as Snapshot Isolation): a single snapshot is acquired *once, at the start of the transaction*, and every statement in the transaction uses that same snapshot. The world the transaction sees is frozen at BEGIN. Every SELECT returns answers consistent with that one moment in time.

That's it. Every behavioral difference you've ever observed between these two levels in Postgres. The non-repeatable reads at Read Committed, the stable view at Repeatable Read, the phantom-immune behavior of Repeatable Read in many cases, all of it reduces to "do we re-take the snapshot per statement, or hold one snapshot for the whole transaction?" Same machinery, one knob.

You can stress this in code. Open a transaction at Repeatable Read and read the same row twice with a `pg_sleep(5)` between them. While it sleeps, in another psql session, update the row and commit. The first transaction's second read will return the *old* value, because its snapshot was frozen at BEGIN and the new version's xmin is *after* its `xmax_snapshot`. Now repeat the exercise at Read Committed: the second read returns the new value, because the second SELECT got a fresh snapshot that includes the committed update.

### What the visibility rule does NOT do

It's worth being precise about what the rule above gives you and what it doesn't. The visibility rule prevents *dirty reads* (you can never see an uncommitted writer's data, they're either in your xip_list or haven't started yet). At Repeatable Read it prevents *non-repeatable reads* and prevents *most* phantom reads (a new row inserted after your snapshot has `xmin >= xmax_snapshot` and is invisible).

What the visibility rule does *not* directly prevent is the **lost update** that started this whole guide. Two concurrent transactions at Repeatable Read can both read Alice's row at snapshot time, see balance=100, and both try to UPDATE her balance. The visibility rule applies only to *reads*; writes go through a different code path that takes a row lock. The first UPDATE acquires the row lock, modifies the row, and commits. The second UPDATE blocks waiting for the lock; when it unblocks, it sees that the row has been modified by a transaction not in its snapshot, and Postgres throws a `40001 serialization_failure` error.

So Postgres's Repeatable Read does prevent lost update, but it does so by aborting one of the two transactions, not by serializing them. The application has to be prepared to retry on `40001`. This is the optimistic concurrency model we saw in section 4, except that Postgres does it for you across every row, with no version column required, as a *consequence* of how MVCC interacts with row locks.

And it's also the bridge to the next subtle point: Repeatable Read prevents lost update on the same row, but it does *not* prevent **write skew**: a sneakier anomaly where two transactions read overlapping rows, then write *different* rows, and the combined effect violates an invariant that each individual transaction would have respected. Write skew is the anomaly that Snapshot Isolation (which is what Postgres calls Repeatable Read) cannot eliminate by itself. To prevent write skew, you need true serializability, and that requires more than the visibility rule. That requires SSI.

Which is the next section: the anomaly snapshot isolation still permits, and how Postgres's Serializable level finally closes the gap by adding read-set tracking and conflict detection on top of the MVCC foundation we just laid.


## 7. Write skew, which snapshot isolation cannot prevent

Snapshot Isolation gives you a lot. Dirty reads, gone. Non-repeatable reads, gone. Most phantom reads, gone. Lost update on the same row, gone (Postgres aborts one transaction with `40001`). For most applications, most of the time, Postgres at Repeatable Read feels like the contract you actually wanted.

And yet there is a class of bug that slides clean through everything sections 5 and 6 built. It's called **write skew**, and once you've seen it, you'll start spotting it everywhere, in invariants you didn't realize you depended on, in code that looked obviously correct, in production incidents that no one could explain. The canonical example is so good I'll lead with it.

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
BEGIN (snapshot at xid 500)
SELECT COUNT(*) WHERE on_call=true
→ 2 (sees Alice + Bob)
                                      BEGIN (snapshot at xid 501)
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

Walk back through Postgres's visibility rule and ask yourself: *where would it have detected this?* T1 updated only `alice`. T2 updated only `bob`. Their write sets do not overlap. Neither transaction wrote a row the other one read at the same key. Postgres's row-lock-based lost-update detection only fires when two transactions write the *same* row, that's the whole machinery. Here, two different rows were written, and the visibility rule has nothing to say. Both transactions committed cleanly, no `40001` error, no warning, no nothing.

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

### What does NOT save you

Several intuitive defenses don't actually work against write skew, and it's worth knowing why so you don't reach for them:

- A higher snapshot precision doesn't help. Both transactions had perfectly consistent snapshots; the snapshot was the *cause* of the bug, not the cure: each transaction read a frozen-in-time view that no longer reflected reality when the second one committed.
- `SELECT ... FOR UPDATE` on the rows you read *can* help, because it turns disjoint reads into a row-locked pessimistic protocol. T1 locks Alice and Bob (the rows it read for the count); T2 then blocks; the conflict serializes. But this requires you to *know* to add the lock: which is exactly the discipline write skew makes invisible.
- **A unique index** catches one specific case (the username/email uniqueness one) but doesn't generalize to the doctor or the booking scenarios.
- **Application-level retries** don't help, because both transactions commit successfully: there's nothing to retry.

### What does save you (preview)

The thing that saves you is the database noticing, at commit time, that the *combination* of T1's reads and writes with T2's reads and writes describes an execution that no serial ordering could have produced, and aborting one of them with a `40001` error before it can do damage. This requires the database to track *what each transaction read*, not just what it wrote, and to detect a specific dependency pattern called a "dangerous structure" at commit time.

That mechanism exists in Postgres. It's called Serializable Snapshot Isolation (SSI), it shipped in Postgres 9.1, and it's what `SET TRANSACTION ISOLATION LEVEL SERIALIZABLE` actually gives you in modern Postgres. Run the doctor scenario at SERIALIZABLE and Postgres aborts one of the two transactions with `40001 serialization_failure`. The application retries, the retried transaction sees the updated count, the invariant holds. No deadlock, no global lock, no read-set materialization in the application code. Just an abort and a retry.

SSI is one of the cleverest pieces of engineering in modern relational databases, and it's the next section. Once you see how it works, and how lightweight it actually is, compared to what you'd expect, you'll start reaching for Serializable a lot more often than you currently do.


## 8. Serializable Snapshot Isolation

Serializable Snapshot Isolation is the algorithm Postgres uses to give you genuine ANSI Serializable behavior. It was first published in a 2008 paper by Cahill, Röhm, and Fekete and shipped in Postgres 9.1 in 2011. Before that paper, the only known ways to get serializability were strict two-phase locking (which blocks reads against writes, terrible for OLTP) or optimistic concurrency control with materialized read sets (which is what you'd write yourself, badly). SSI is a third path that turns out to be cheaper than either.

The whole algorithm rests on one insight from concurrency theory, which we should look at before any code.

### The insight: serializability is about dependencies, not conflicts

Two concurrent transactions T1 and T2 can have three kinds of dependencies on each other:

- **ww (write-write):** Both transactions write the same row. The order they commit in determines who "wins." Already prevented by Postgres's row locks: the second writer either blocks or gets `40001`.
- **wr (write-read):** T1 writes a row, T2 reads it. Snapshot Isolation already handles this: T2's snapshot determines whether it sees T1's write at all.
- rw (read-write, or "anti-dependency"): T1 *reads* a row, T2 then *writes* that row. Reading "T1 → T2" here means "T1 must come before T2 in any equivalent serial ordering, because T2's write is invisible to T1's read." Under Snapshot Isolation, nothing prevents this from happening. T2 can write any row that T1 already read, freely.

The Cahill paper's central theorem is this: any non-serializable execution under Snapshot Isolation contains two consecutive rw-antidependencies forming a pivot. That is, there's some transaction T2 such that T1 → T2 (T1 read something T2 then wrote) *and* T2 → T3 (T2 read something T3 then wrote). The "two consecutive rw edges" pattern is the *only* way SI can go wrong. If we can detect this pattern at commit time, we can abort one of the participants and the remaining executions are guaranteed serializable.

That's it. That's the whole algorithm. The rest is mechanism: how do we track rw-antidependencies efficiently, and how do we detect the dangerous structure without blocking anyone?

### SIREAD locks: tracking reads without blocking anyone

To detect rw-antidependencies, the database needs to know *what each transaction read*. Postgres tracks this with something called an SIREAD lock: a misleading name, because it doesn't actually lock anything. It's a soft marker that records "transaction T read this row" (or "T read this index range"). No transaction blocks on an SIREAD lock. Writers don't even check for them at write time.

What SIREAD locks do is this: when a transaction writes a row, the database checks whether any *other* SIREAD lock exists for that row. If T2 writes a row that T1 has an SIREAD lock on, the database draws an edge: T1 → T2 (rw-antidependency). The edge is recorded; nothing else happens yet. Both transactions continue running. The cost is just a memory entry per row read per transaction.

This is the move that makes SSI cheap. SIREAD locks are *advisory*. They don't block readers or writers at the moment of conflict. They just leave a trail that the database can examine later, at commit time, to ask "did a dangerous structure form?"

For predicate reads (`WHERE on_call=true`), Postgres uses index-level SIREAD locks. A query that scans an index range registers an SIREAD lock on that range. If another transaction inserts a new row into the indexed range, that insert creates an rw-antidependency edge. This is how SSI catches phantoms *and* write skew under the same mechanism.

### Detecting the dangerous structure at commit time

Each transaction maintains two booleans in memory: `inConflict` (does some other transaction have an rw edge *to me*?) and `outConflict` (do I have an rw edge to some other transaction?). When an rw edge is drawn between T1 and T2, the database sets `T1.outConflict = true` and `T2.inConflict = true`.

The abort rule is one line: **if a transaction has *both* `inConflict` and `outConflict` set, it is the pivot of a dangerous structure, and it must be aborted.** Postgres aborts it with `40001 serialization_failure`.

That's the entire detection. No graph traversal at commit time, no cycle detection, no global computation. Two booleans per transaction, set as edges are drawn, checked at commit. The algorithm is faster than you'd guess for something that gives you full serializability.

### Walking the doctor scenario under SSI

The same doctor scenario from section 7, with both transactions at SERIALIZABLE. The edges form like this:

```text
T1 (Alice off-call)                       T2 (Bob off-call)
─────────────────────────────────────     ─────────────────────────────────────
BEGIN (SERIALIZABLE)
SELECT COUNT(*) WHERE on_call=true
  → SIREAD locks placed on the index
    range matching on_call=true,
    covering rows {alice, bob}
  → COUNT returns 2
                                          BEGIN (SERIALIZABLE)
                                          SELECT COUNT(*) WHERE on_call=true
                                            → SIREAD locks placed on the
                                              same index range, also covering
                                              {alice, bob}
                                            → COUNT returns 2

UPDATE doctors SET on_call=false
  WHERE id='alice'
  → write conflicts with T2's
    SIREAD on the alice index entry
  → DRAW EDGE: T2 → T1 (rw)
  → T2.outConflict = true
  → T1.inConflict = true
COMMIT
                                          UPDATE doctors SET on_call=false
                                            WHERE id='bob'
                                            → write conflicts with T1's
                                              SIREAD on the bob index entry
                                            → DRAW EDGE: T1 → T2 (rw)
                                            → T1.outConflict = true (was set)
                                            → T2.inConflict = true (now set)
                                          COMMIT
                                            → check: T2.inConflict AND
                                                     T2.outConflict?
                                              YES, dangerous structure
                                            → ABORT T2 with 40001
```

T1 committed cleanly, at the moment T1 committed, only `T1.inConflict` was set, not both. T2, by the time it tried to commit, had both `inConflict` and `outConflict` set: T1 had an rw edge to T2 (T1 read bob, T2 wrote bob), and T2 had an rw edge to T1 (T2 read alice, T1 wrote alice). That's the pivot. T2 gets aborted with `40001`.

The application retries T2. On retry, T2 takes a fresh snapshot, which now includes T1's commit, sees `COUNT(*) = 1`, fails its own invariant check, and politely refuses to take Bob off-call. The invariant holds. No deadlock occurred, no global lock was taken, and no doctor-specific code was needed, Postgres did it from the SQL alone.

### What this costs

Three costs are worth being honest about:

1. Memory for SIREAD locks. Each transaction's read set is tracked in shared memory. For OLTP workloads with small read sets, this is negligible. For analytical queries that scan millions of rows, Postgres falls back to coarser-grained tracking (page-level, then table-level), which trades precision for memory. The fallback can cause more aborts than necessary on mixed workloads.
2. **Aborts and retries.** SSI is fundamentally an optimistic protocol. It lets conflicting transactions run and aborts one at commit time. On hot-write paths with high concurrency, the abort rate can be significant. The application *must* be written to retry on `40001`, which is a discipline most application code does not have by default.
3. A small per-transaction overhead for read tracking and edge bookkeeping. Postgres benchmarks generally show SSI within 5–10% of Snapshot Isolation on read-heavy workloads, growing to 20–30% on hot-write workloads. Not free, not catastrophic.

### The retry loop, in Go

The application contract for Serializable is "be ready to retry on `40001`." That looks like this:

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
                time.Sleep(backoff + time.Duration(rand.Int63n(int64(backoff))))
                backoff *= 2
                continue
            }
            return err
        }

        if err := tx.Commit(); err != nil {
            if isSerializationFailure(err) {
                time.Sleep(backoff + time.Duration(rand.Int63n(int64(backoff))))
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

Two things to note. The retry check has to look at the SQLSTATE code (`40001`), not the error message text. And the retry must re-execute the *entire transaction's logic*, not just re-issue the COMMIT. Every statement in the failed transaction is gone after the rollback, and the retry has to redo them against the new snapshot.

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

Every elegant mechanism has a price. The price of MVCC is dead tuples.

Recall section 5: every UPDATE creates a new row alongside the old, and every DELETE just marks a row with its `xmax`. The old versions don't go anywhere. They sit in the table's heap, taking up disk pages, until something comes along to reclaim them. That something is **VACUUM**.

VACUUM is the unsung hero of every running Postgres database. It does several distinct jobs, all critical, and when it fails to do them, or is prevented from doing them, the database degrades in ways that look like performance problems but are actually a slow leak in the storage model itself.

### What VACUUM actually does

Four jobs, in the same background pass:

1. Mark dead tuples as reusable. When a tuple has an `xmax` that committed before *every* live transaction's snapshot, that tuple is provably invisible to anyone. VACUUM marks its space in the page as free, and the next INSERT or UPDATE can write a new tuple there. The disk space isn't returned to the OS, that's a different operation (`VACUUM FULL`, which rewrites the whole table and takes an exclusive lock, almost never what you want online), but it's reclaimed *for the table's own future use*.
2. Update the visibility map. Postgres maintains a per-table bitmap recording which pages contain only tuples visible to everyone. Index-only scans use this map to avoid touching the heap. VACUUM is what keeps this map current.
3. **Freeze old xids.** Transaction IDs are 32-bit and wrap around at ~2 billion. To prevent ancient tuples from becoming "in the future" after wraparound, VACUUM periodically rewrites their xmin to a special "frozen" value that means "this tuple is older than the universe and visible to everyone." More on this below.
4. **Update planner statistics** (`ANALYZE`). The query planner needs to know roughly how many rows are in each table, what the data distribution looks like, what the most common values are. VACUUM (when run with the `ANALYZE` flag, or via autovacuum) keeps these statistics fresh. Stale statistics cause bad query plans, which cause slow queries, which cause pages.

Autovacuum, a Postgres background process, runs continuously, picking tables to vacuum based on heuristics about how many dead tuples have accumulated. By default it's tuned conservatively to avoid impacting foreground traffic, which means under heavy write load it often *falls behind* and needs operator tuning to keep up.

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

Dead percentages above 20% on a busy table are a strong signal that autovacuum is falling behind. The fix is usually tuning `autovacuum_vacuum_cost_limit` and `autovacuum_vacuum_scale_factor` to be more aggressive on hot tables, or running manual `VACUUM` during maintenance windows.

### The long-running transaction hazard

![One open transaction pinning the cleanup horizon, so dead versions accumulate in every table](assets/transaction-isolation-and-mvcc/05-xmin-horizon.svg)

This is the failure mode that has taken down more Postgres shops than any other MVCC-related issue, and it's worth understanding precisely because it looks like nothing is wrong until suddenly everything is.

VACUUM can only reclaim a dead tuple if it's *provably invisible to every live transaction*. Specifically, the tuple's `xmax` must be older than the **xmin horizon**. The lowest xmin among all currently-open transactions and replication slots. Any tuple newer than that horizon might still be needed by *some* in-flight transaction, so VACUUM has to leave it alone.

Now imagine a single misbehaving connection: an application server that started a transaction, ran one query, then hung, maybe it's waiting on a slow API call, maybe a debugger session was left attached, maybe a connection pooler bug. The transaction sits idle, *but it's still open.* Its snapshot's xmin doesn't advance. Every other live transaction's xmin is way newer, but it doesn't matter. The horizon is held back by the one stuck transaction.

For every minute that this transaction sits open, autovacuum runs against your busy tables and finds that *it cannot reclaim anything* newer than the stuck transaction's snapshot. Dead tuples pile up. Indexes bloat. The hot table that normally hovers at 2 GB grows to 50 GB. Queries get slower because every scan has to walk through pages full of dead tuples. Eventually performance degrades enough to trigger alerts. By the time someone investigates, the table is unrecognizable and you have to kill the offending session and then run `VACUUM FULL` (which takes an exclusive lock) or `pg_repack` (which doesn't, but takes hours) to actually reclaim the disk.

You can detect this *before* it gets bad with:

```sql
SELECT pid,
       state,
       age(clock_timestamp(), xact_start) AS tx_age,
       age(clock_timestamp(), state_change) AS idle_for,
       query
  FROM pg_stat_activity
 WHERE state IN ('idle in transaction', 'active')
   AND xact_start IS NOT NULL
 ORDER BY xact_start ASC;
```

`idle in transaction` for more than a few minutes is a smell. For more than an hour, it's an incident in progress. The single most effective alert you can set up on a Postgres database is "any transaction has been open for more than 30 minutes", and if your application doesn't have any legitimate long-running transactions (most don't), you can set the threshold much lower.

The defensive setting on the database side is `idle_in_transaction_session_timeout`: Postgres will automatically abort any transaction that's been idle longer than the configured threshold. A reasonable default is 5 minutes. Set this, and a buggy application server can no longer hold back the xmin horizon by accident.

### Transaction ID wraparound: the existential bug

Transaction IDs in Postgres are 32-bit unsigned integers. The counter wraps around at roughly 2 billion. After wraparound, an xid of, say, 100 could refer to a brand-new transaction or to one from years ago, context-dependent. To prevent ambiguity, Postgres uses *modular arithmetic* on xids and considers a window of "2 billion before this xid" to be the past and "2 billion after" to be the future.

This works as long as no tuple in the database has an xmin more than 2 billion transactions old. To guarantee that, Postgres has VACUUM "freeze" old tuples. It rewrites their xmin to a sentinel value that means "always visible, no comparison needed." Frozen tuples are immune to wraparound.

If VACUUM falls behind for long enough that *unfrozen* tuples get within 1 million xids of the wraparound boundary, Postgres takes drastic action: it refuses any new write transactions until VACUUM catches up. The database goes read-only with the error `database is not accepting commands to avoid wraparound data loss in database "foo"`. Every write fails. Production is down until you can VACUUM the entire database. On a large database, this can take hours.

This has happened to companies you've heard of. Sentry wrote a famous post-mortem about it in 2015. Mailchimp had a similar incident. Joyent. The common cause is always the same: autovacuum was tuned too conservatively, or a long-running transaction held back the xmin horizon for weeks, and freezing didn't happen on schedule.

The monitoring query for this is short and worth having on a dashboard:

```sql
SELECT datname,
       age(datfrozenxid) AS xid_age,
       round(100.0 * age(datfrozenxid) / 2.1e9, 1) AS pct_of_wraparound
  FROM pg_database
 ORDER BY age(datfrozenxid) DESC;
```

`age(datfrozenxid)` tells you how many transactions have happened since the oldest unfrozen tuple in the database. Default Postgres triggers an "aggressive" wraparound-prevention VACUUM at 200 million; the database goes read-only at around 2 billion. If you see a database climbing past 1 billion, it's time to investigate why VACUUM isn't keeping up, usually a long-running transaction, sometimes an autovacuum configuration issue.

### The operational checklist

Five things to verify on any Postgres deployment that runs at non-trivial scale:

1. **Autovacuum is enabled.** It's on by default; don't turn it off unless you're absolutely sure you have a replacement strategy. Some shops have learned this the hard way.
2. **`idle_in_transaction_session_timeout` is set.** Five minutes is a reasonable default; tune it based on the longest legitimate transaction your application runs.
3. **Long-transaction monitoring exists** and is alerted on. The `pg_stat_activity` query above, run every minute, with an alert at 30 minutes or whatever your application's legitimate ceiling is.
4. **Bloat monitoring exists.** `pg_stat_user_tables.n_dead_tup` as a percentage of total tuples, alerted at 20% or 30%.
5. **Wraparound monitoring exists.** `age(datfrozenxid)` against a 1-billion threshold. If you cross 1B, escalate; if you cross 1.5B, drop everything else.

These five together will prevent essentially every operational disaster MVCC can produce. They are not Postgres-specific advice. They are the price of admission for running an MVCC database at scale.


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
Expected behavior at SERIALIZABLE, not a bug (section 8). SSI tracks reads with SIREAD records and aborts the pivot of a dangerous structure, so the abort rate tracks the read footprint. Every SERIALIZABLE transaction needs a retry loop, and narrowing the read footprint with a better index reduces how much gets tracked.
</details>

### A read-only query performs writes

Signal: a `SELECT` dirties pages and generates WAL, usually the first read after a bulk load.

<details><summary>Cause and fix</summary>
Hint bits (section 6). The visibility check must consult each transaction's commit status in the commit log, and the engine caches that answer in the tuple header so later readers skip the lookup. The first reader after a load pays that cost on behalf of everyone after it.
</details>

### A table grows while its row count stays flat

Signal: table and index size climbing; `n_dead_tup` high; sequential scans getting slower.

<details><summary>Cause and fix</summary>
Updates and deletes create dead versions and only `VACUUM` reclaims them (section 9). If it is not keeping up, either write volume exceeds its budget or the `xmin` horizon is pinned. Space already lost is reusable inside the table but is not returned to the filesystem without a rewrite.
</details>

### Bloat appears in tables that nothing is writing to

Signal: dead tuples accumulating database-wide; one very old transaction open, often idle in transaction.

<details><summary>Cause and fix</summary>
`VACUUM` can only remove versions older than the oldest snapshot any transaction might still need, so one long-lived transaction pins that horizon for every table (section 9). An idle open transaction does this as effectively as a busy one. Set `idle_in_transaction_session_timeout`, alert on the oldest transaction age, and never hold a transaction open across a user interaction or an external call.
</details>

### The database starts refusing writes and warns about wraparound

Signal: warnings about transaction ID wraparound; `age(datfrozenxid)` approaching two billion.

<details><summary>Cause and fix</summary>
Transaction IDs are 32 bits and visibility is computed by comparing them, so they must be frozen before the counter laps (section 9). The database stops accepting writes rather than let visibility become ambiguous, which is the correct choice and a severe outage. Treat one billion as escalate and 1.5 billion as drop everything, and find what blocked the freeze: a long transaction, an abandoned replication slot, or autovacuum turned off.
</details>

## 11. What this does not solve

- An isolation level does not tell you what it guarantees, because the names are not reliable. PostgreSQL's REPEATABLE READ is snapshot isolation and prevents the phantoms the standard permits. Oracle's SERIALIZABLE is also snapshot isolation and still allows write skew. Read the engine's documentation rather than the level's name.
- Read Committed does not prevent lost update, and the ANSI table will not tell you, because lost update is not in it. The 1992 committee treated it as a write-write conflict outside the model, so a level can be fully compliant and still lose Alice's $30.
- Snapshot isolation does not give serializability. It admits a transaction whose write set collides with nobody's, and write skew is exactly the case where two transactions break a shared invariant while writing different rows, so first-committer-wins never fires.
- MVCC does not stop writers blocking writers. It gave readers a consistent past without locks; two transactions updating one row still serialize on that row's exclusive lock.
- A snapshot is not a copy of the database. It is a transaction ID horizon plus the list of in-flight transactions, and every visibility decision is arithmetic against those, which is why snapshots are cheap enough to take per statement.
- SERIALIZABLE does not remove the need for application code to handle failure. It reaches correctness by aborting transactions, so an application without a retry loop converts a correctness guarantee into user-visible errors.
- `VACUUM` does not shrink a table on disk by default, and it cannot remove any version a live snapshot might still need, which is why one idle transaction can hold bloat open everywhere.

## 12. In an interview

The question behind every isolation question is the same one: what could go wrong if a second transaction ran at the same time? Answer that first, name the anomaly, and only then pick a level. Candidates who start from the level name tend to pick SERIALIZABLE for everything or READ COMMITTED for everything, and both answers are the same mistake in opposite directions.

| Question | A good answer | What a staff answer adds |
|---|---|---|
| What does serializable mean? | The result equals some serial order | That the formal test is an acyclic precedence graph, and that any serial order counts rather than a specific one |
| Which level stops lost update? | Repeatable Read or stronger | That lost update is absent from the ANSI table, so compliance does not imply safety, and that atomic SQL often beats raising the level |
| What is actually in a snapshot? | A view of the data | Three fields: the `xmin` horizon, `xmax`, and the in-progress transaction list. Visibility is arithmetic against them, never a copy |
| Read Committed versus Repeatable Read? | One is stricter | That the only difference is when the snapshot is taken: per statement or once per transaction |
| What is write skew? | A concurrency anomaly | A worked example where the write sets do not overlap, which is why first-committer-wins misses it and only true serializable prevents it |
| How does PostgreSQL do SERIALIZABLE? | It locks more | SSI: SIREAD records that never block, and an abort when a pivot has both an incoming and an outgoing read-write antidependency. The cost is aborts, not waits |
| Why does a long transaction hurt? | It holds locks | That it pins the `xmin` horizon, so `VACUUM` cannot reclaim dead versions in any table, and an idle transaction does it just as well |
| Why 32-bit transaction IDs? | Historical | That visibility is a comparison of transaction IDs, so the counter must be frozen before it laps, and that the database refuses writes rather than make visibility ambiguous |

Mistakes that cost points: trusting a level's name across engines; calling write skew a lost update; proposing SERIALIZABLE with no retry loop; saying MVCC means writers never block; and treating `VACUUM` as a tuning detail rather than a correctness dependency.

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
    (in PG and Oracle this is Snapshot Isolation: phantoms blocked, WRITE SKEW allowed)
  SERIALIZABLE      full serializability      SSI (PG) or 2PL + range locks

The one knob: when the snapshot is taken. Per statement = RC. Per transaction = RR.

MVCC bookkeeping (PostgreSQL):
  every tuple carries xmin (creating txn) and xmax (deleting/superseding txn)
  UPDATE  = insert a new tuple, set xmax on the old one      (no in-place write)
  DELETE  = set xmax                                        (row stays physically)
  INSERT  = set xmin
  snapshot = (xmin horizon, xmax, in-progress xid list) -> visibility is arithmetic
  hint bits cache commit status in the tuple header, so a first SELECT can write

Fixing a read-modify-write, best first:
  1 atomic SQL      UPDATE bal = bal - $1 WHERE id = $2 AND bal >= $1
  2 FOR UPDATE      pessimistic: serialize writers on the row lock
  3 version column  optimistic: UPDATE ... WHERE version = $old, retry on 0 rows
  4 SERIALIZABLE    let the engine detect it; ALWAYS with a retry loop

Operational floor for any MVCC database at scale:
  autovacuum ON · idle_in_transaction_session_timeout set
  alert: oldest transaction age · dead-tuple ratio · age(datfrozenxid) vs 1B
  one long transaction pins the xmin horizon for EVERY table
```

## 14. Related Notes

- [Concurrency Control](02-concurrency-control.md): the same machinery from the engine side, with latches, the lock manager, 2PL variants, and how real engines compose the layers.
- [Distributed Transactions](03-distributed-transactions.md): what atomicity and isolation cost once a transaction spans machines, and the anomalies a saga re-introduces at the business level.
- [Idempotency Tokens](04-idempotency-tokens.md): the request-level version of the same problem, where the retry rather than the concurrent transaction is what duplicates the write.
- [Consensus, Leases, and Fencing](05-consensus-leases-and-fencing.md): single-writer enforcement when the writers are separate processes.
- [Database Storage Engines](../04-storage/02-database-storage-engines.md): the WAL and crash recovery under commit, and the on-disk form of version chains and undo records.
- [Operating Indexes](../03-data-modeling/10-operating-indexes.md): bloat, the visibility map, and index-only scans.
