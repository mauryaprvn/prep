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
