# Transaction Isolation Levels and MVCC, From First Principles

## 1. The transfer that lost sixty dollars

The conference room is the kind of beige that only exists in banks. There are four people around the table: you (the senior engineer on the platform team), a product manager, a customer success lead with a printed support ticket, and a representative from the finance team holding a reconciliation report. The report is the reason the meeting exists.

Customer Alice, account number ending in 8841, had $100 in her checking account on Tuesday morning. By Tuesday evening, her balance read $70. But the daily reconciliation pulled from the card network and the bill-pay system shows $60 of money actually left her account — $30 to an ATM withdrawal in Seattle at 09:14:02, and $30 to her electric utility at 09:14:02 as well. Same minute. Same second.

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

Then you look at the timestamps in the database log, and the picture sharpens. Two calls to `Debit(alice, 30)` arrived at almost exactly the same moment, on two different application servers — one from the ATM network, one from the bill-pay system. They interleaved like this:

```
t = 0.000  Goroutine A: SELECT balance FROM accounts WHERE id='alice' → 100
t = 0.001  Goroutine B: SELECT balance FROM accounts WHERE id='alice' → 100
t = 0.002  Goroutine A: balance < amount?  100 < 30? no, proceed.
t = 0.003  Goroutine B: balance < amount?  100 < 30? no, proceed.
t = 0.004  Goroutine A: UPDATE accounts SET balance = 70 WHERE id='alice'
t = 0.005  Goroutine B: UPDATE accounts SET balance = 70 WHERE id='alice'
```

Both transactions read $100. Both computed `100 - 30 = 70`. Both wrote $70 back. The second write didn't see the first one — it overwrote it with a value computed from stale data. Two real $30 debits collapsed into a single $30 update to the row. Alice's balance is $70, but $60 of her money is gone. The bank just lost $30.

You stare at the timeline. The code did exactly what it was written to do. The database executed every statement faithfully. Neither service crashed, neither network call failed, neither timeout fired. And yet the system, taken as a whole, did the wrong thing.

This is the moment the words *transaction isolation* stop being something you remember from a database class and start feeling like a property you wish someone had loudly explained to you on day one of your career. Somewhere in that interleaving, the second transaction should have noticed that the row it was about to update was no longer what it had read. Or — better — the first transaction should have been able to lock the row in a way that made the second one wait. Or — better still — the database should have refused to commit both, and forced one of them to retry against fresh data.

There are several mechanisms that would have prevented this, and the database vendors have spent forty years arguing about which one is best. The names you might have heard — *Read Committed*, *Repeatable Read*, *Serializable*, *Snapshot Isolation*, *MVCC* — are not random database trivia. Each one is a specific contract about *what concurrent transactions are allowed to see of each other*, and each one would have failed (or saved) Alice in this scenario in a different way.

This guide is about understanding those contracts from first principles. By the end of it, you'll be able to look at any piece of code that touches a database and tell me, on inspection, what isolation level it needs to be correct, and what the database is actually doing under the hood to give you that guarantee. We'll build up to MVCC — the mechanism Postgres, Oracle, and most modern databases use — by first understanding what problem it's solving and why every other approach we could imagine has worse tradeoffs.

But before we touch any of that machinery, the next beat has to answer the question the timeline above forces on us: *what would a database have to do, in principle, to make Alice's incident impossible?*

---

## 2. Serializability: the contract we wish we always had

Forget the database for a minute. Imagine a perfect, magical accounting system. You can submit transactions to it — debits, credits, transfers, queries — and the system processes them. You don't know how. You don't care how. The only promise it makes is this:

> Each transaction will run **as if it were the only transaction in the world.** No other transaction will be visible to it. Its reads will not see anyone else's in-progress writes. Its writes will not be affected by anyone else's concurrent reads. When it commits, the world updates atomically with its changes, and the next transaction starts from that new world.

This promise has a formal name: **serializability**. It says that even though many transactions might run at the same time on the same data, the *final result* must be equivalent to *some* sequential execution of those transactions one after another, in some order. The database is allowed to be clever about how it schedules things internally — it can interleave operations, run things in parallel, whatever it wants — but the observable outcome must be indistinguishable from running them one at a time.

Stop and notice what this promise gives you as a developer. If serializability is in force, the three-line `Debit` function from beat 1 is *correct*. No interleaving can hurt it. You can reason about it the way you reason about single-threaded code: read the balance, check it, subtract, write back. Done. The database guarantees that whatever other transactions are doing concurrently, the effect of yours will look like it ran alone.

Serializability is, in a real sense, the only isolation contract a working programmer ever actually *wants*. Everything weaker than serializability requires you to think about what other transactions might be doing while yours runs — and that thinking is hard, error-prone, and almost never done correctly. The history of database bugs is largely the history of programmers writing code that would be correct under serializability and running it on a database that quietly gave them something weaker.

### Re-examining Alice's incident through this lens

Let's run our magical serializable database on Alice's two debits and see what *should* have happened. There are exactly two possible serial orderings:

**Ordering 1: A runs first, then B.**

```
Alice starts at $100.
Transaction A reads $100, checks 100 ≥ 30, writes $70. Commits.
Alice is now at $70.
Transaction B reads $70, checks 70 ≥ 30, writes $40. Commits.
Alice is now at $40.  ← correct
```

**Ordering 2: B runs first, then A.**

By symmetry, the result is also $40.

Those are the only two serial orderings. Both produce the same answer: $40. And $40 is the *only* answer a serializable database is allowed to produce, because every legal observable outcome must match *some* serial ordering, and both serial orderings agree.

Now look at what actually happened: Alice's balance ended at $70. There is no serial ordering of `Debit(alice, 30)` and `Debit(alice, 30)` that produces $70 as the final balance. *None.* The result we observed cannot be explained by any legal interleaving of the two transactions. Therefore, the execution we got was **not serializable**. The database we were using offered a weaker contract than the magical one, and the gap between what we wanted and what we got is exactly the gap Alice's missing $30 fell into.

This is what isolation levels are, formally. Each isolation level is a precise statement of *how much weaker than serializability* the database is permitted to be. Serializable forbids every anomaly. Each weaker level permits a specific named set of anomalies in exchange for cheaper execution. When someone says "we run at Read Committed," they are saying — whether they realize it or not — *"we accept that some non-serializable outcomes will happen in production, in exchange for throughput."*

### Why don't we just always run Serializable, then?

This is the obvious question and it deserves a direct answer: because serializability is expensive, and for many workloads the cost would dominate everything else the database does. Concretely:

- To guarantee serializability, the database must either (a) take **enough locks** to prevent any non-serializable interleaving — which means readers block writers and writers block readers, and your concurrency collapses — or (b) **track every read and write** that every transaction performs and **abort transactions** at commit time whenever it detects a conflict that would violate serializability. Option (a) is the *pessimistic* approach (2PL — two-phase locking); option (b) is the *optimistic* approach (SSI — serializable snapshot isolation, which Postgres uses for its Serializable level).
- Both approaches cost real CPU, memory, and — in the case of (b) — wasted work when transactions get aborted and have to retry. On a busy OLTP database, the difference between Serializable and Read Committed can be a factor of two or three in throughput.
- Most workloads, most of the time, don't actually need serializability. A query that reads a customer's last login time doesn't need to be protected against phantom rows. A pageview counter that occasionally undercounts by one is fine. Paying the full Serializable tax for every transaction would be like running every HTTP request through a global lock just in case one of them mattered.

So databases offer a *menu* of isolation levels, and the developer is expected to pick the weakest level that's still correct for their workload. The trouble — and it is a real trouble — is that this menu is widely misunderstood, the default is often weaker than people think, and "correct for my workload" is a judgment call that requires understanding exactly which anomalies each level permits.

That menu is the next beat. We're going to walk through the four classical anomalies — lost update, dirty read, non-repeatable read, phantom read — and then look at the ANSI SQL isolation levels as a table that says, for each level, which anomalies it forbids and which it permits. By the end of the next beat, you'll be able to look at any piece of code and ask the right question: *which anomalies could break me?* — and from that, pick the isolation level you actually need.

For now, the takeaway is this: **serializability is the contract every programmer wants and almost no programmer gets by default.** The whole rest of this guide is about navigating the gap between what you want and what your database is actually giving you, without falling into it the way Alice's debit did.

---
