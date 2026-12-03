# Payments and Ledgers (Stripe, PayPal, Wallets)

Fernpay runs wallets for people and takes card payments for shops. This note follows two payments:

- Alice has $100.00 in a Fernpay wallet and sends Bob $30.00. Alice's app gives the transfer the id `t17`.
- Cara pays $30.00 by card for seat 14C at a theatre. The theatre is merchant `m9`, and Fernpay calls the payment `p7`.

They need different designs. Alice's transfer takes place entirely in Fernpay's database. Cara's card is charged by **provider A**, a company that connects Fernpay to the card networks and the banks behind them. A Fernpay database transaction can't include a change in provider A's systems.

![Left: the service commits Alice's balance, $100.00 to $70.00, and crashes before it updates Bob's, so $30.00 is missing. Right: one database transaction saves posting t17 with a $30.00 debit to wallet:alice and a $30.00 credit to wallet:bob. The balances become $70.00 and $30.00, and debits equal credits.](assets/payments-and-ledgers/01-one-transfer.svg)

Suppose the wallet service takes $30.00 from Alice, commits, and crashes before it adds the money to Bob's balance. The $30.00 is missing. If the app tries again, Alice can lose another $30.00. Neither balance shows which payment went wrong.

A **ledger** keeps a permanent record of every movement of money. Each movement is a **posting**, which is a group of **entries** saved in one database transaction. Each entry changes one account. `t17` has two: one takes $30.00 out of Alice's wallet, and the other adds $30.00 to Bob's. The same transaction checks that Alice has enough money, updates both balances and saves the result under `t17`. If the app sends `t17` again, it gets that saved result.

A card payment also needs a record of what Fernpay asked provider A to do. Before each call, Fernpay saves an **operation** with a key that it sends on every attempt. For example, `capture-7` asks provider A to collect Cara's $30.00. If the reply is lost, the operation stays pending until something shows what happened. That could be a later reply, a status lookup, a webhook or provider A's settlement report. [Idempotency Across External Effects](../06-consistency/06-idempotency-for-external-effects.md) explains how to recover one such call.

Fernpay also has to pay merchants, handle refunds and disputes, and compare its records with its providers and banks. It needs to handle very busy accounts, transfers between database shards, and the loss of a region. Until section 17, assume Alice and Bob are on the same shard.

---

## 1. The trap, the invariants, and the recognition signal

### The trap

A common first answer stores a balance for each user, updates two of them in a transaction, calls Stripe and adds an idempotency key. It leaves six problems:

- Balances don't explain themselves. If Alice's balance is wrong, nothing shows which payment caused it or how to fix it.
- Calling the provider inside a database transaction holds locks for the whole call. If the service crashes after the card is charged, the rollback also removes the only record of the call.
- A timeout doesn't mean the payment failed. If Cara is told to pay again, the card can be charged twice.
- One `status` column can't describe a payment that's partly refunded and also disputed.
- Fernpay's own accounts are the busiest. If every card payment locks one row for "money provider A owes us", that row limits how many payments Fernpay can take.
- Nobody compares the ledger with the providers and banks, so mistakes stay hidden until a customer complains.

### The invariants

1. In every posting, debits equal credits in each currency. Entries are never changed or deleted, and a correction is a new posting.
2. A request can't take an account's available money below its **floor**, which is usually zero.
3. Each business event is posted at most once, under a unique **posting key**.
4. Each payment is captured through at most one attempt. Fernpay never sends the same step again under a new key while the first one might still succeed.
5. Any difference between the ledger, a provider and a bank becomes a **case**, with an owner and a deadline.

Invariant 3 covers Fernpay's own database. Invariant 4 also depends on the provider recognizing repeated keys, so Fernpay must stop resending before the provider forgets them (section 12).

Three rules follow from these, and the rest of the design uses them:

- **Save before you call.** Save the operation first, send the same key every time, and keep it pending until there's evidence.
- **Take money out before you send it.** Move it from the customer's balance to an **in-transit account** before you call a bank or provider. If the call's result is unknown, the customer can't spend the money again. Only add money to a customer's balance once you know it has arrived or is owed.
- **Check requests, but always record facts.** A transfer is a request, so it can be declined. When a bank takes money back in a dispute, it has already happened. The ledger must record it, even if the merchant's balance goes below its floor.

> [!IMPORTANT]
> Books that balance can still be wrong. In a simulation of transfers between shards, one version undid a debit after a timeout and then paid the credit anyway. Every posting balanced, but customers ended up with too much money. The only sign was an in-transit total that no unfinished transfer explained (section 17). Check that every posting balances, and that unfinished work explains every in-transit balance.

### The recognition signal

Something people can spend moves between accounts, and some steps take place in another company's system. It could be money, gift cards, loyalty points or prepaid credits. "Design Stripe", "design a digital wallet" and "design the payment system for an online shop" are typical prompts.

| If the prompt is mainly about | Use |
| --- | --- |
| Selling a limited number of seats or items | [Scarce-resource reservation](07-scarce-resource-reservation.md), which calls a payment system |
| Matching orders to buy and sell | An exchange (6.3 in [Problem Patterns](../12-curriculum/04-problem-patterns.md)). Its trades still end up in a ledger. |
| Counting usage for a dashboard | [Counters and analytics](13-counters-and-analytics.md). Dashboards can be approximate, but invoices can't. |
| A long process with no money in it | A [workflow engine](11-workflow-engine-as-a-service.md) |

---

## 2. Requirements

### Functional

- Send money between wallets and to merchants. Hold money for a purchase that may be completed later.
- Take card payments. Merchants can **authorize** a payment, which reserves money on the card, and then **capture** it to collect the money. They can also cancel or refund payments.
- Retry a failed payment with another card or provider without charging twice.
- Show merchants what's pending, available and paid out, and pay money out to bank accounts.
- Record provider fees, disputes and returned payouts.
- Compare every payment with provider reports and bank statements.
- Support several currencies.

### Non-functional

- Correctness: the invariants hold through crashes, retries and failovers.
- Durability: losing one server, zone or region doesn't lose a confirmed posting or operation.
- Latency: a wallet transfer takes less than 200 ms at p99. Card payments depend on the card networks, but Fernpay adds less than 150 ms at p99.
- Freshness: after a transfer, people see their new balance straight away. Merchant dashboards are at most 1 minute behind.
- Recovery: posting starts again within 30 seconds after a region fails.
- Reconciliation: provider reports are compared within 4 hours of arriving. Every case has an owner within one business day.
- Audit: Fernpay can explain any balance on any date in the past 7 years.

For comparison, India's UPI handled [25.47 billion payments in October 2026](https://inc42.com/buzz/upi-transactions-rise-5-8-mom-to-record-25-47-bn-in-october/). That's 822 million a day, or about 9,500 a second on average. Fernpay handles 100 million a day.

### What not to build (S4)

- A card network, or the bank that connects merchants to one. Fernpay uses two providers.
- A distributed transaction with a provider or bank. Their payment APIs don't offer one.
- Fraud models, identity checks and sanctions screening. Fernpay calls those services and can hold money during a review.
- The company's accounting system. Fernpay sends it totals for each closed day (section 19).
- Currency trading. Fernpay buys quotes from a provider.
- Shards in the first version. Start with one database, and add shards before its peak load gets close to its tested limit.

---

## 3. Clarifying questions (S5)

Ask three or four, then commit to a design.

| Question | What the answer changes |
| --- | --- |
| Does all the money stay in our system, or do card networks and banks move some of it? | If it all stays inside, postings are enough. External calls also need operations, pending results and reconciliation. |
| Do we hold customers' money, or does a provider hold it for us? | If we hold it, our ledger decides who owns what. There are also legal rules about protecting it, so ask which ones apply. |
| Can a balance go below zero? Can people spend money that hasn't arrived yet? | This sets each account's floor, and decides who loses money when a payment is reversed. |
| Are authorization and capture separate? | If they are, we can safely try another provider after a timeout (section 13). |
| How busy is the busiest account, and does it send money or only receive it? | An account that only receives money may not need a lock. One that sends money needs a check for every request (section 18). |
| Which currencies do we support, and do we convert between them? | Each currency balances separately, so conversion needs more accounts (section 20). |
| How soon do merchants get paid? Can that be before we are? | Paying them early means lending them money (section 15). |
| Can we lose confirmed payments if a region fails? | If not, every commit must wait for a second region (section 22). |

This note assumes Fernpay holds customers' money and uses two card providers. Wallets can't go below zero, and authorization and capture are separate. Losing one region must not lose a confirmed payment.

---

## 4. Sizing

```text
Card payments       40M a day, $30 each on average  =  463/s on average
Wallet transfers    60M a day                       =  694/s on average
Merchants           2M, and 1M take card payments on a given day
Peak                5 times the average, on a big sale day
```

### Postings and entries

With 16 shards, only about 1 transfer in 16 stays on one shard, so this estimate treats every transfer as crossing two. It then needs two postings (section 17). A refund, a payout or a wallet **cash-out** (a payment to the customer's bank) needs one posting when it starts and another when it ends.

| Event | Events a day | Postings each | Entries in each posting | Postings a day | Entries a day |
| --- | ---: | ---: | ---: | ---: | ---: |
| Card capture | 40M | 1 | 3 | 40M | 120M |
| Wallet transfer | 60M | 2 | 2 | 120M | 240M |
| Refund | 2M | 2 | 2 | 4M | 8M |
| Payout or cash-out | 4M | 2 | 2 | 8M | 16M |
| Making a merchant's money available | 1M | 1 | 2 | 1M | 2M |
| **Total** | | | | **173M** | **386M** |

Settlement postings and corrections are too rare to change the total. 173M postings a day is about 2,000 a second on average, and 10,000 at peak.

### Shards and storage

```text
Planning limit     1,000 postings/s on each shard, set from load tests
Shards needed      10,000 / 1,000 = 10. Use 16, or about 630/s each at peak
Row size           about 300 bytes for a posting or an entry, with its indexes
New data           (173M + 386M) × 300 B = 168 GB a day per copy
Kept online        90 days = 15 TB per copy, or about 1 TB on each shard
Five copies        75 TB (section 22 explains why there are five)
7-year archive     428 TB before compression
```

A payment takes about 3 KB with its attempts, operations and indexes. That's 120 GB a day per copy. People can dispute a payment many months later, so Fernpay keeps these rows for 18 months (540 days). That's 65 TB per copy, or about 4 TB on each of 16 payments shards. Five copies take 324 TB. Transfer records are about 200 bytes each, so 18 months of them take 6.5 TB per copy.

### Calls to providers

At peak, Fernpay takes 2,315 card payments a second. If each authorization takes 1 second, about 2,315 calls are open at once. If a provider slows down and each call takes 10 seconds, that grows to 23,150. Each provider needs its own connection limit and timeout, so a slow one can't use up the connections the others need.

Suppose provider A takes 60% of payments and stops replying at peak. That's 1,389 authorizations a second. With a 10-second timeout, about 14,000 have been sent before the first one times out and Fernpay stops sending more. Their results are unknown. At 200 status lookups a second, checking them takes about 70 seconds once provider A recovers.

### Busy accounts

Spread over 16 shards, the peak is about 145 captures a second on each one. A posting locks any balance row it updates until it commits, which takes about 20 ms. One row can therefore handle at most 50 postings a second. If every capture locked its shard's row for "money provider A owes us", captures would reach that limit at about a third of their peak. This row would be a bottleneck before any merchant's. Section 18 removes the lock.

### Reconciliation

Providers report 40M captures and 2M refunds a day. At 500 bytes a line, that's 21 GB. Suppose 0.1% don't match at first, and software resolves 95% of those:

```text
42M lines × 0.1%           = 42,000 that don't match at first
42,000 × 5%                =  2,100 for people to check
2,100 × 5 minutes          =    175 hours a day, or 25 people at 7 hours each
```

These rates are assumptions, so measure your own. In this example, 25 people's work depends on the 0.1% and the 95%. Section 26 uses this in the cost model.

---

## 5. API and access patterns

The theatre's server starts a payment. The card token comes from a card form that the theatre's server never sees (section 21).

```http
POST /v1/payments
Idempotency-Key: checkout-h7

{"amount": 3000, "currency": "USD", "order_ref": "booking-h7",
 "card": "tok_cara", "capture": "manual"}
```

The response is `201`, with payment id `p7` and status `authorized`, `declined`, `needs_action` or `processing`. `processing` means that the result isn't known yet. Amounts are whole numbers of cents, so `3000` is $30.00.

| Call | What it does |
| --- | --- |
| `POST /v1/transfers` | Sends money between wallets. The result is `completed`, `declined`, `returned` or `pending`. |
| `POST /v1/holds`, then `/capture` or `/release` | Holds wallet money for a later purchase |
| `POST /v1/payments/p7/capture`, `/cancel` or `/refunds` | Takes the next step for a card payment |
| `POST /v1/payouts` | Sends available money to a bank account |
| `GET /v1/payments/p7` | Returns the payment, its amounts and its attempts |
| `GET /v1/accounts/{id}/entries?before=` | Lists an account's history, newest first |
| `GET /v1/events?after=` | Lists events, so a merchant can recover missed webhooks |
| `post(posting_key, template, values)` | Internal: asks the ledger to make a posting |

### Keys and repeated requests

Every call that moves money needs an `Idempotency-Key`. The client creates the key when the user decides to pay, saves it, and uses it for every retry. [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md) covers the details. Fernpay has four rules:

- A key belongs to one caller and one type of request. Fernpay also saves a hash of the request. If the same key arrives with a different request, Fernpay rejects it.
- A decline is also a saved result. If Alice adds money and the app sends `t17` again, it's still declined. The app uses a new key when Alice chooses to try again. Otherwise, an old request that arrives late could move money after Alice has given up.
- The key stays with the payment or transfer for 18 months. The full first response is kept for 30 days. After that, a retry gets the payment's id and current state, but it never creates another payment.
- **A key can't tell that two requests are for the same order.** If the theatre's site creates a new key each time Cara clicks Pay, two clicks send two valid keys. For merchants that need it, Fernpay allows only one open or paid payment for each `(merchant_id, order_ref)`.

### Access patterns

| Request | How it finds the data | What it needs |
| --- | --- | --- |
| Start or repeat a transfer | `(payer, client_key)` on the payer's shard | a unique key on the primary |
| Check that there's enough money | `balances` by account | a locked row on the primary |
| Show an account's history | `(account_id, account_seq)` | a replica that has the latest `account_seq` the reader needs |
| Find operations that need work | an index on `next_check_at` | only unfinished operations |
| Match a reply, webhook or report | provider, account, and key or reference | a unique match |
| Make a merchant's money available | unreleased rows by account and date | each row can be released only once |
| Explain a balance on a date | the closing balance before that date, plus that day's entries | days that can't change after they close |

---

## 6. Double-entry accounting for engineers

### Why changes to balances aren't enough

If every account were a wallet, `t17` could be −30.00 for Alice and +30.00 for Bob, and the two would add up to zero. That stops working when money comes in from outside. After `capture-7`, provider A owes Fernpay $30.00, and Fernpay owes the theatre most of that. Both amounts go up, so the changes don't add up to zero.

**Double-entry accounting** solves this by giving each entry a side, **debit** or **credit**. The two sides of a posting are always equal. The type of account decides which side adds to its balance:

| Account type | What it shows | Debit | Credit | Fernpay's accounts |
| --- | --- | --- | --- | --- |
| Asset | what Fernpay has, or is owed | adds | subtracts | `bank`, and `A-receivable` for what provider A owes |
| Liability | what Fernpay owes | subtracts | adds | wallets, `m9:pending`, `m9:available`, money in transit, unmatched money |
| Revenue | what Fernpay has earned | subtracts | adds | `fees` |
| Expense | what Fernpay has spent | adds | subtracts | `costs` |

There's also equity, which shows what belongs to a company's owners. The only equity account in this note is for opening balances (section 25).

Alice's wallet is a liability, because Fernpay owes Alice that money. When Alice sends $30.00, Fernpay owes Alice less, so the wallet is debited. It owes Bob more, so Bob's wallet is credited. In everyday use, a "credit" usually means someone receives money. In a ledger, what a credit does depends on the type of account.

### Following Cara's $30.00

Fernpay charges the theatre 2.9% plus 30 cents, rounded to the nearest cent. On $30.00, that's $0.87 + $0.30 = $1.17, so the theatre gets $28.83. Provider A charges Fernpay $0.75.

![Seven postings as rows, with accounts as columns. Capture-7 debits A-receivable 30.00 and credits m9:pending 28.83 and fees 1.17. Settlement credits A-receivable 30.00 and debits bank 29.25 and costs 0.75. The release moves 28.83 from m9:pending to m9:available. Refund-7 moves 10.00 through refunds in transit to A-receivable. Payout po3 moves 18.83 through payouts in transit to bank. The final balances are A-receivable −10.00, bank 10.42, costs 0.75 and fees 1.17.](assets/payments-and-ledgers/03-money-flow.svg)

1. **`capture-7` succeeds.** Provider A owes Fernpay $30.00. Fernpay owes the theatre $28.83 and has earned $1.17. Authorizing the payment earlier didn't create a posting. It only reserved money on Cara's card, so nobody owed anyone anything yet.
2. **Provider A pays.** It sends $29.25 after taking its $0.75 fee. Those two amounts cover the whole $30.00 it owed.
3. **The theatre's money is released.** It moves from `m9:pending` to `m9:available`, where the theatre can use it.
4. **The theatre refunds $10.00.** `refund-7:start` checks that the theatre has enough money available, and moves the $10.00 to `refunds in transit`. Fernpay then calls provider A. Fernpay keeps its original fee, as [Stripe does](https://docs.stripe.com/refunds).
5. **The refund succeeds.** `refund-7:done` moves the $10.00 from `refunds in transit` to `A-receivable`. That account falls to −$10.00, because provider A will take $10.00 from a later settlement.
6. **The theatre asks for a payout.** `po3:start` moves the remaining $18.83 to `payouts in transit` before Fernpay calls the bank.
7. **The bank confirms it.** `po3:done` moves the $18.83 from `payouts in transit` to `bank`, reducing Fernpay's bank balance.

Afterwards, the assets and expenses add up to −10.00 + 10.42 + 0.75 = 1.17. The liabilities are zero and revenue is 1.17, so both sides match. Once provider A takes its $10.00, Fernpay has $0.42 left. That's its $1.17 fee minus the $0.75 cost.

A total like this, across every account, is a **trial balance**. It catches a posting that doesn't balance, but not one that uses the wrong account or amount. Two more checks catch many of those mistakes: every in-transit balance must match unfinished work, and reconciliation compares the ledger with records from outside Fernpay (section 16).

### Posting templates

Other services don't choose debits and credits themselves. They ask the ledger to use a named **template**. `card_capture`, version 3, takes an amount and a fee and makes the three entries in step 1. Each posting saves its template's name and version, so finance can see which rule created it. When a rule changes, new postings use a new version. Existing postings don't change.

Each template also says whether it's a request or a fact. A request checks the floor. A fact doesn't.

### Storing amounts

Store each amount as a whole number of the currency's smallest unit, along with the currency. A floating-point number can't store $0.10 exactly, so adding many of them can give the wrong total. The number of decimal places depends on the currency. US dollars have two, Japanese yen have none and Kuwaiti dinars have three. Read it from a table, so nobody assumes that every amount is 100 times the price. Section 20 covers providers with different rules and how to split an amount.

---

## 7. Source of truth

| Fact | Where the truth is |
| --- | --- |
| How money has moved, and what each account holds | Ledger entries |
| Whether Alice can spend $30.00 now | Alice's balance row, updated in the same transaction as the entries |
| Money held for a purchase | Hold rows. The same transactions update the held total in the balance row. |
| What we asked a provider to do, and what we've learned since | Operations, with their keys, requests and saved evidence |
| Whether Cara's card was charged | Provider A. Fernpay keeps evidence, but doesn't decide the answer. |
| How much money is in Fernpay's bank account | The bank's statement |
| Why someone decided how to resolve a difference | The case, with its evidence and approvals |
| Card numbers | The card vault |
| Whether seat 14C was booked | The theatre's booking system |

> [!WARNING]
> Never use a cache, replica or dashboard to check whether there's enough money. Two requests can both see an old balance of $60.00 and spend it. The check must use the same locked row that the posting updates.

---

## 8. Derived views

These can be rebuilt:

- **Merchant dashboards, search and statements**, built from ledger and payment events. Each shows how recent its data is.
- **Daily closing balances**, the total for each account at the end of each day. You can recalculate them from the entries after a day closes. Once older entries move to the archive, you need these balances to work out current ones for accounts without a balance row (section 19).
- **The data warehouse**, where finance runs its reports and reconciliation compares large files.
- **Risk features**, such as how many cards a customer has tried in the past hour.
- **Webhooks to merchants.** If one is lost, the merchant can get its event from `GET /v1/events`.

Services save events in an **outbox**, a table they write in the same transaction as the change. A separate process copies those events to Kafka. It may send one twice, so each consumer saves the event id in the same transaction as its own update. [Distributed Transactions](../06-consistency/03-distributed-transactions.md#15-the-transactional-outbox) explains this in detail.

Cases and their evidence aren't derived, because they record people's decisions. Back them up like the ledger.

---

## 9. Key design

### The ledger

These are the main tables on each ledger shard. Sections 11 and 15 cover `holds` and `pending_items`. Indexes that don't affect correctness are left out.

```sql
CREATE TABLE transfers (
  payer        text   NOT NULL,
  client_key   text   NOT NULL,             -- 't17'
  request_hash bytea  NOT NULL,
  payee        text   NOT NULL,
  amount       bigint NOT NULL CHECK (amount > 0),
  currency     char(3) NOT NULL,
  state        text   NOT NULL,             -- sent, completed, declined, returned
  PRIMARY KEY (payer, client_key)
);

CREATE TABLE postings (
  posting_key      text  PRIMARY KEY,       -- 'alice/t17', 'capture-7'
  request_hash     bytea NOT NULL,
  result           text  NOT NULL,          -- posted, declined, rejected
  template         text  NOT NULL,
  template_version int   NOT NULL,
  occurred_at      timestamptz NOT NULL,    -- when the original event happened
  ledger_day       date  NOT NULL
);

CREATE TABLE closings (                     -- one row for each finished start posting
  start_key text PRIMARY KEY,               -- 'po3:start'
  closed_by text NOT NULL                   -- 'po3:done' or 'po3:undo'
);

CREATE TABLE entries (
  ledger_day    date    NOT NULL,
  posting_key   text    NOT NULL,
  entry_no      int     NOT NULL,
  account_id    text    NOT NULL,
  side          char(1) NOT NULL CHECK (side IN ('D', 'C')),
  amount        bigint  NOT NULL CHECK (amount > 0),
  currency      char(3) NOT NULL,
  account_seq   bigint,                     -- guarded accounts only
  balance_after bigint,
  PRIMARY KEY (ledger_day, posting_key, entry_no)
) PARTITION BY RANGE (ledger_day);

CREATE TABLE balances (                     -- guarded accounts only
  account_id text    PRIMARY KEY,
  currency   char(3) NOT NULL,
  posted     bigint  NOT NULL,
  held       bigint  NOT NULL DEFAULT 0,
  floor      bigint  NOT NULL DEFAULT 0,
  seq        bigint  NOT NULL DEFAULT 0,    -- the account's last account_seq
  status     text    NOT NULL               -- open, blocked, closed
);
```

A **guarded account** has a balance row. Postings lock and update it, and requests check it. Wallets and merchants' available money are guarded. Other accounts, such as `A-receivable` and `fees`, don't limit requests, so they have no balance row. Section 18 explains why that matters.

`closings` links a start posting to the one that ended it. `po3:done` and `po3:undo` each need to add the row for `po3:start` in their own transaction. Its primary key allows only one row, so only one of them can commit. The ledger also checks that `po3:start` was posted and is still online.

The entries are stored in daily partitions so whole days can be archived. `postings` can't use the same layout. In PostgreSQL, [a unique constraint on a partitioned table must include its partition columns](https://www.postgresql.org/docs/18/ddl-partitioning.html). If postings were split by day, the same `capture-7` could be saved on two days. Split `postings` and `closings` by a hash of their primary keys instead. This is also why `closings` is a separate table. In a `postings` table split by `posting_key`, PostgreSQL couldn't make a `closes` column unique.

The database should block changes as well as the code. The ledger service's database user can add rows to `entries`, but it can't update or delete them. At commit, a trigger checks every posting that has new entries, and rejects it if its debits and credits don't match in each currency. Repair scripts use the same database user, so they have the same limits. The job that removes archived partitions has its own restricted account.

### Payments and operations

```sql
CREATE TABLE payments (
  payment_id   text    PRIMARY KEY,         -- 'p7'
  merchant_id  text    NOT NULL,
  client_key   text    NOT NULL,            -- 'checkout-h7'
  request_hash bytea   NOT NULL,
  order_ref    text    NOT NULL,            -- 'booking-h7'
  one_per_order boolean NOT NULL,           -- copied from the merchant's setting
  amount       bigint  NOT NULL,
  currency     char(3) NOT NULL,
  state        text    NOT NULL,            -- open, paid, canceled, failed
  winner       int,                         -- the attempt that can be captured
  capturing    bigint  NOT NULL DEFAULT 0,
  captured     bigint  NOT NULL DEFAULT 0,
  refunding    bigint  NOT NULL DEFAULT 0,
  refunded     bigint  NOT NULL DEFAULT 0,
  disputed     bigint  NOT NULL DEFAULT 0,
  UNIQUE (merchant_id, client_key)
);

CREATE UNIQUE INDEX one_payment_per_order ON payments (merchant_id, order_ref)
  WHERE one_per_order AND state IN ('open', 'paid');

CREATE TABLE attempts (
  payment_id text   NOT NULL,
  attempt    int    NOT NULL,
  provider   text   NOT NULL,
  card_token text   NOT NULL,               -- 'tok_cara'
  state      text   NOT NULL,               -- open, authorized, declined, abandoned, voided
  authorized bigint NOT NULL DEFAULT 0,
  expires_at timestamptz,                   -- when the authorization expires
  PRIMARY KEY (payment_id, attempt)
);

CREATE TABLE operations (
  operation_id     text PRIMARY KEY,        -- 'capture-7'
  payment_id       text,                    -- null for a payout
  attempt          int,
  type             text NOT NULL,           -- authorize, capture, void, refund, payout
  provider         text NOT NULL,           -- 'A'
  provider_account text NOT NULL,           -- 'merchant-9'
  endpoint         text NOT NULL,           -- every retry goes to the same one
  provider_key     text NOT NULL,
  request          jsonb NOT NULL,          -- needed to send the same request again
  state            text NOT NULL,           -- reserving, pending, succeeded, failed
  provider_ref     text,
  resend_until     timestamptz,             -- set before the first call
  next_check_at    timestamptz,
  UNIQUE (provider, provider_account, provider_key),
  UNIQUE (provider, provider_account, type, provider_ref)
);
```

Payments are sharded by `merchant_id`, so one shard can check both a merchant's keys and its order references. Attempts and operations are stored on the same shard as their payment.

Both services use PostgreSQL. The database must support transactions with row locks, unique constraints, and a commit that waits for enough copies. A distributed SQL database can do this too. Section 17 compares it with managing shards yourself.

### What each id protects

| Id | Example | Unique within | What it prevents |
| --- | --- | --- | --- |
| Client key | `t17`, `checkout-h7` | one payer or merchant | a repeated request moving money twice |
| Order reference | `booking-h7` | one merchant's open and paid payments | two keys paying for one order |
| Operation id | `capture-7` | a payments shard | two results for one step |
| Provider key | `capture-7` | one account at one provider | the provider repeating a step, while it remembers the key |
| Posting key | `alice/t17`, `capture-7` | a ledger shard, for 90 days (section 19) | one event being posted twice |
| `closings.start_key` | `po3:start` | a ledger shard, for as long as the start posting is online | both finishing and undoing the same work |

This note uses short ids so they're easier to follow. Real operation ids and provider keys should be random, such as UUIDs, and stored before the first call. The payer's id comes from their login, not from the request, so one person can't use another person's key.

---

## 10. Baseline architecture

![Cara's browser sends the card to the card vault. The theatre's server and Alice's app use the API. Card requests go to the payments service, which saves operations in its database and calls providers and banks through connectors. Transfers go to the ledger service and its 16 shards. Webhooks return through the webhook intake. Reconciliation reads reports and statements, sends evidence to the payments service, and asks the ledger for postings. Both services' outboxes feed Kafka, which feeds merchant webhooks and derived views.](assets/payments-and-ledgers/02-architecture.svg)

- The **payments service** handles card payments, refunds and payouts. It saves each operation before a connector calls the provider or bank.
- The **ledger service** makes postings, checks balances and manages holds. No other service writes to its tables.
- **Connectors** turn Fernpay's operations into each provider's API. Each one has its own timeout, connection limit, and rules for deciding whether a result is final.
- The **webhook intake** checks and saves each provider's message, replies, and then processes it.
- **Reconciliation** compares records and opens cases. Its report lines can also show whether a pending operation succeeded.
- The **card vault** is the only part that stores card numbers (section 21).

Transfers go straight to the ledger, because they don't need an outside company. For a card capture, the payments service saves the result and an outbox row in one transaction. A worker reads that row and asks the ledger to make the posting. If the worker stops and tries again, the ledger finds `capture-7` and returns the saved result. Section 24 covers what to do if a successful operation has no posting.

Refunds and payouts take money out, so their first posting comes **before** the call:

```text
card capture    call provider A  →  save the result  →  post capture-7
payout          post po3:start   →  call the bank    →  post po3:done or po3:undo
```

### Latency budget

| Step | Transfer on one shard | Transfer between shards | Card authorization |
| --- | ---: | ---: | ---: |
| API, login, limits and risk check | 10 ms | 10 ms | 60 ms |
| First posting, or saving the operation | 20 ms | 20 ms | 20 ms |
| Message to the other shard, and its posting | none | 22 ms | none |
| Provider A, the network and the bank | none | none | 300 to 3,000 ms |
| Saving the result | part of the posting | after replying to Alice | 20 ms |
| **Fernpay's part, normally** | **30 ms** | **52 ms** | **100 ms** |

These are planning numbers. They leave room under the limits in section 2 (200 ms and 150 ms at p99), but p99 also includes slower commits and time waiting for locks. Measure it under load.

Fernpay shouldn't make the theatre wait forever for provider A. If there's no result after 10 seconds, it returns `processing`, and the theatre gets the result from a webhook or by asking for `p7`. An operation can stay pending for much longer than any HTTP request.

---

## 11. Moving money between wallets

Alice has $100.00, but $40.00 of it is held for an order. Alice's app sends `t17` for $30.00. At the same moment, a game Alice uses sends `t18` for $50.00. Alice can afford either of them, but not both.

![Both requests save their keys. t17 locks Alice's balance row first, with $100.00 posted, $40.00 held and $60.00 available. $60.00 covers $30.00, so it saves its entries and commits. t18 waits for the lock, then sees $70.00 posted, $40.00 held and $30.00 available. $30.00 can't cover $50.00, so it saves the result as declined and commits.](assets/payments-and-ledgers/04-funds-check.svg)

### One transaction

When both wallets are on one shard, the ledger runs this for `t17`:

```sql
BEGIN;  -- Read Committed
-- 1. Take the shared day lock, then read the open day (section 19).
-- 2. Claim the key. A second copy of t17 waits here for the first one to finish.
INSERT INTO transfers (payer, client_key, request_hash, payee, amount, currency, state)
VALUES ('alice', 't17', :hash, 'bob', 3000, 'USD', 'completed')
ON CONFLICT DO NOTHING;
-- If no row is added, roll back, then read the saved row and compare its hash.

-- 3. Lock both balances, always in account order.
SELECT account_id, posted, held, floor, seq, status FROM balances
WHERE account_id IN ('wallet:alice', 'wallet:bob')
ORDER BY account_id FOR UPDATE;

-- 4. Check that both wallets are open, and that 10000 - 4000 - 3000 >= 0.
--    If not, change the transfer to 'declined' and commit without the steps below.

-- 5. Update both balances, and add the posting, its two entries and an outbox row.
UPDATE balances SET posted = posted - 3000, seq = seq + 1 WHERE account_id = 'wallet:alice';
UPDATE balances SET posted = posted + 3000, seq = seq + 1 WHERE account_id = 'wallet:bob';
INSERT INTO postings ...;  INSERT INTO entries ...;  INSERT INTO outbox ...;
COMMIT;
```

`t18` waits at step 3 until `t17` commits. The row it then gets shows $70.00 posted and $40.00 held, so only $30.00 is available. Its key is saved with the result `declined`, and no entries are added.

- **Why not read the balance first and lock it later?** Both transactions could read $60.00 before either one updates it. In 3,000 simulated runs, that took available money below zero in 2,187 of them. Checking the locked row never did.
- **Why lock in account order?** Suppose Alice pays Bob while Bob pays Alice. Each transaction could lock its payer and then wait for the other's row. PostgreSQL would detect the [deadlock](https://www.postgresql.org/docs/18/explicit-locking.html#LOCKING-DEADLOCKS) and cancel one of them. In the simulation, locking the payer first caused 49,414 deadlocks. Using the same order every time caused none.
- **What does the key do?** It makes a second copy of `t17` wait, then return the first copy's result. Without a key, the simulation saved 3,867 transfers more than once.

`account_seq` is the account's next number, and it's assigned while the balance row is locked. It puts the account's history in a fixed order. Each entry also saves `balance_after`, so a daily job can check that every number follows the last and every balance is correct.

### When the commit's reply is lost

If the connection fails during `COMMIT`, the ledger doesn't know whether `t17` was saved. It reads `(alice, t17)` again from the primary:

- If the row is there, the whole transaction committed, so it returns the saved result.
- If not, the transaction rolled back or is still running. It's safe to run the same transaction again. If the first one is still running, the new insert waits. If the first one commits, the new insert adds nothing.

### Holds

A **hold** reserves money for a purchase that may not happen, such as a taxi ride or an order that hasn't shipped. `hold-5` keeps $40.00 of Alice's money for an order. It isn't a posting, because no money has moved yet:

```text
available = posted − held − floor
```

![Alice's wallet starts with $40.00 held and $60.00 available, from $100.00 posted. After t17, $40.00 is held and $30.00 is available, from $70.00 posted. If the shop captures $35.00, posted and available are both $35.00. If the shop cancels, or hold-5 expires, posted and available are both $70.00.](assets/payments-and-ledgers/05-holds.svg)

- **Create:** lock the balance row, check that enough is available, add to `held`, and save the hold.
- **Capture:** post up to $40.00, set the hold to `captured`, and take the full $40.00 off `held`. If the shop captures $35.00, the other $5.00 becomes available again.
- **Release or expire:** set the hold to `released` or `expired`, and take its full amount off `held`.

Each of these locks the balance row first and then the hold. A capture also needs the hold to be active and not past its `expires_at` time, using the database's clock. If a capture and the expiry job run together, the first one to get the lock decides. The other sees that the hold has ended and changes nothing. If the expiry job is late, less money is available for longer, but none is spent by mistake.

A wallet hold is in Fernpay's database, so its result is always known. A card authorization is held by Cara's bank, so it needs an operation.

---

## 12. When a card payment's result is unknown

![The theatre asks Fernpay to pay $30.00. The payments service commits p7 and auth-7, then calls provider A with key auth-7 while no database transaction is open. It commits the approval and replies authorized. To capture the payment, it commits capture-7, calls provider A with key capture-7, then commits the result with an outbox row. The outbox makes the ledger posting and sends the merchant's webhook.](assets/payments-and-ledgers/06-card-payment.svg)

### The normal path

1. The theatre's server asks for $30.00 with the key `checkout-h7`.
2. The payments service saves `p7` and `auth-7` in one transaction. `auth-7` starts as `pending`.
3. It calls provider A with the key `auth-7`. No database transaction is open during the call.
4. Provider A approves it and returns the reference `A-8841`. Fernpay saves this result, then replies `authorized`.
5. After confirming the seat, the theatre asks Fernpay to capture the payment. Fernpay saves `capture-7` as `pending`.
6. It calls provider A with the key `capture-7`.
7. When provider A confirms the capture, Fernpay saves the result and its outbox rows together.
8. A worker asks the ledger to post `capture-7`, and sends the theatre a webhook.

An authorization is valid for a limited time. For online payments that the customer starts, Stripe lists [7 days for the four card brands it covers](https://docs.stripe.com/payments/place-a-hold-on-a-payment-method). Save the actual expiry from the provider's response. Capture before then, or cancel and ask the customer to pay again.

### When there's no reply

Suppose Fernpay sends `capture-7` and gets no reply. Provider A may have captured the money, may still be working on it, or may never have received the request. All three look the same to Fernpay.

![capture-7 is saved at 0:00 and first checked after 30 seconds. The same key can be sent again, to the same endpoint, until 23:55. A short margin ends at 24:00, when the key may have been forgotten. Late replies, status lookups, webhooks and settlement reports all use one finalize step. It locks the payment, checks the amount and currency, and saves the result once. The result is succeeded, with one posting, or failed, only when provider A confirms that the capture didn't happen.](assets/payments-and-ledgers/07-unknown-result.svg)

Fernpay keeps `capture-7` pending and looks for evidence:

1. **Look it up** by key or reference, first after 30 seconds and then less and less often. If the lookup finds nothing, the capture may still be in progress or not visible yet. That doesn't prove that it failed.
2. **Send the same request again**, with the same key, to the same endpoint, but only until `resend_until`. Stripe's v1 API keeps keys for [at least 24 hours](https://docs.stripe.com/api/idempotent_requests), so Fernpay stops after 23 hours 55 minutes. Set this deadline when you save the operation, before the first call. Check it again just before each call, in case the request has been waiting in a queue. Those five minutes must cover clock differences and the longest time a request can take to arrive. If you can't limit that time, don't resend automatically.
3. **Use webhooks** that match the operation. Check their signatures first.
4. **Wait for the settlement report.** If `capture-7` is in it with the right amount, it succeeded, even if every reply was lost. If it isn't, the capture may be in a later report, so keep it pending. After a set time, open a case and ask provider A.

> [!CAUTION]
> Retrying doesn't always tell you what happened. Stripe's v1 API [saves the first response after it starts processing a request, including a `500`](https://docs.stripe.com/error-low-level). A retry with the same key returns that `500` again, even if the payment went through. Look up the payment instead. Stripe's v2 API handles retries differently and keeps keys for 30 days. Adyen keeps them for [7 to 14 days, but doesn't check them across its regional endpoints](https://docs.adyen.com/development-resources/api-idempotency/). Put each provider's rules in its connector, and test them.

### Saving one final result

Replies, lookups, webhooks and reports can arrive at the same time, so all of them use one function, `finalize(operation, evidence)`. In one transaction, it:

1. Locks the payment row, then reads the operation.
2. Checks the provider account, reference, amount and currency.
3. If the operation already has a final result, changes nothing when the evidence agrees with it. Otherwise, it opens a case.
4. Saves the result, updates the payment's amounts, and adds outbox rows for the posting and the merchant's webhook.

An operation becomes `failed` only when the provider gives a final answer, such as a decline or a confirmed rejection. A timeout is never final.

I simulated 20,000 captures with lost requests and replies, duplicate and missing webhooks, slow lookups, and recovery workers that were down for more than a day:

| Version | Payments captured more than once |
| --- | ---: |
| One saved key, and no resends after the deadline | 0 |
| A new key for each retry | 1,488 |
| One saved key, but resent after the provider forgot it | 177 |
| Timeout saved as `failed`, and the customer pays again | 3,948 |

In the last version, 9,005 captures were never posted. This model made failures much more common than they should be, so the numbers only compare the versions. They don't predict how often this happens in production.

### Webhooks from providers

Check each webhook's signature using its exact original bytes. Save it under `(provider, account, event_id)`, reply with `200`, and then process it. If it's sent again, it uses the same id, so Fernpay processes it only once. Events can arrive in any order, and Stripe [stops retrying after up to three days](https://docs.stripe.com/webhooks). Before acting on an event, get the latest record from the provider, or check that its state can still change that way. Webhooks can speed up recovery, but pending operations still need to be checked on a schedule.

If a webhook has an unknown reference, keep it and try again later. Fernpay saves each operation before its call, so the operation should already exist. If it still can't be found, open a case. Someone may have charged the card outside Fernpay.

### When Cara has to approve the payment

Some payments need Cara to approve them in a banking app or with a code. This is called 3-D Secure. `auth-7` stays `pending`, the theatre sees `needs_action`, and Cara goes to the bank's approval page. The browser returning to the theatre's site doesn't prove that Cara approved the payment. Fernpay asks provider A for the result. If Cara doesn't finish within 30 minutes, Fernpay asks provider A to cancel the payment. It keeps `auth-7` open until provider A confirms that.

### When the theatre can give Cara the seat

The theatre should wait for a server response or webhook that says `authorized` before it confirms the seat, and for `captured` before it delivers anything it can't take back. It must also check its own booking. If hold `h7` has expired, a late payment doesn't give Cara the seat. The theatre cancels the authorization, or refunds the payment if it was captured. [Scarce-Resource Reservation](07-scarce-resource-reservation.md) covers the booking side.

---

## 13. One payment, several attempts

A **payment** is one thing the customer wants to pay for. An **attempt** is one card through one provider. Cara might try a second card, or Fernpay might try another provider. Each attempt has its own operations, but they all belong to the same payment.

### What to do after an attempt fails

| Result | What to do |
| --- | --- |
| Declined, and Cara can fix it | Ask for another card. |
| The card is lost, stolen or closed | Don't use that card again. |
| A temporary decline | Try again later or use another provider, within the card network's retry limits. |
| The request was definitely never sent | Try another provider now. |
| The result is unknown | Wait, or use the switching rule below. Never treat it as a decline. |

"Definitely never sent" means that Fernpay stopped the request before sending it, for example because it had already paused calls to that provider. After any bytes have been sent, a connection error means the result is unknown.

### Switching providers after an unknown result

Checkout can't wait hours to learn what happened to an authorization. If authorization and capture are separate, Fernpay can try another provider without risking a second charge. An authorization only reserves money, and Fernpay decides which one to capture. Payment `p11` shows how:

![On payment p11, auth-11.1 at provider A gets no reply after 10 seconds. Under the payment's row lock, Fernpay marks attempt 1 abandoned, so it can't be captured. Provider B approves auth-11.2, so attempt 2 wins and capture-11 collects the money once. Later, a webhook shows that provider A approved attempt 1. It's abandoned, so Fernpay sends void-11.1 to release the money it reserved.](assets/payments-and-ledgers/08-switching-providers.svg)

1. Lock `p11` and mark attempt 1 `abandoned`. It can't be captured, whatever happens later. Commit this before starting attempt 2.
2. Start attempt 2 at provider B with its own operation and key.
3. When an approval arrives, lock the payment. If that attempt isn't abandoned and there's no `winner`, make it the winner. Otherwise, save a `void` operation and release the approval.
4. Only capture the winner. Check `winner` in the same transaction that saves the capture operation.

In a simulation of 50,000 payments, this never charged anyone twice, and all 13,783 extra approvals were released. When each attempt authorized and captured in one call, 10,438 payments were charged more than once.

This has a cost. Cara's bank may reserve $30.00 twice until the void is processed or the authorization expires. With a debit card, Cara can't spend that money in the meantime. Let merchants choose, use it only for unknown **authorizations**, and limit how many times a payment can switch. If a capture's result is unknown, wait for evidence. Never try it at another provider.

### Why the payment stores amounts

A single status can't show that `p7` was captured for $30.00, then had $10.00 refunded and $20.00 disputed. The payment stores each amount instead:

```text
captured + capturing ≤ amount authorized on the winner
refunded + refunding + disputed ≤ captured        checked when a refund is requested
```

`capturing` and `refunding` include operations that haven't finished. Any status shown to merchants, such as `partially_refunded`, is worked out from these amounts.

Many card payments allow only one capture. If the theatre captures $25.00 of a $30.00 authorization, the other $5.00 is usually released. Save what the provider returns and don't assume that a second capture will work.

---

## 14. Refunds, cancellations and disputes

### Cancelling or refunding

Before a payment is captured, cancel it. A `void` operation releases the authorization. After it's captured, use a `refund`. If a capture is pending, wait for its result before choosing. Fernpay allows only one unfinished capture or void for each payment, and checks that under the payment's row lock. Otherwise, it could be capturing and cancelling the same payment at the same time.

### Refunding part of a payment

The theatre refunds $10.00 of `p7`:

1. Lock `p7`. Check `refunded + refunding + disputed + $10.00 ≤ captured`, add $10.00 to `refunding`, and save `refund-7` as `reserving`.
2. Ask the ledger for `refund-7:start`, which moves $10.00 from `m9:available` to `refunds in transit`. If the theatre doesn't have enough, the ledger declines it. Fernpay then marks `refund-7` as failed and takes $10.00 off `refunding`.
3. Set `refund-7` to `pending` and its `resend_until` time. Only then call provider A with the key `refund-7`.
4. Save the final result and update the payment's amounts. If it succeeded, the outbox asks for `refund-7:done`. If it failed, it asks for `refund-7:undo`. The ledger allows only one posting to close `refund-7:start`.

If a worker stops between these steps, another continues from the operation's state. Every request uses the same key again, so a repeated step returns its saved result.

Step 1 also stops two refunds from using the same money. If two $20.00 refunds arrive together, the first changes `refunding` to $20.00. The second would take the total to $40.00, above the $30.00 that was captured, so it's refused. In a simulation of 50,000 sets of overlapping refunds, checking only finished refunds paid back too much 30,826 times. Reserving the money first never did.

`succeeded` may not be the end. Stripe says a refund [can fail later](https://docs.stripe.com/refunds), for example because the card or bank account can't accept it. Getting the money back can take up to 30 days. `refund-7:done` stays in the ledger. A new fact posting, `refund-7:returned`, debits `A-receivable` and credits `m9:available` by $10.00. In the same transaction that records this result and queues the posting, the payments service takes $10.00 off `refunded`. The theatre then needs another way to repay Cara.

### Disputes

In a **dispute**, Cara asks the bank to take the money back. Provider A takes it from Fernpay straight away and sends Fernpay an event. Suppose this happens after `po3` has paid out all the theatre's money. Cara disputes the remaining $20.00:

```text
posting dispute-7 (a fact, so it doesn't check the floor)
  D  m9:available    20.00      its balance is now −20.00
  C  A-receivable    20.00      provider A will take this from a later settlement
```

If Fernpay rejected this posting because the theatre had no money, the ledger would be wrong. The money has already gone, and now the theatre owes it to Fernpay. New payouts and refunds check the floor, so they're declined until enough new sales are released. If those sales don't cover it, Fernpay asks the theatre to pay or records a loss.

If provider A charges a dispute fee, it gets its own entries. If the theatre wins, `dispute-7:won` moves the $20.00 back. `disputed` goes up by $20.00 when the dispute opens, and down again if the theatre wins. Disputes are facts, so the limit on refunds doesn't apply to them. If someone has already been refunded and then disputes the same money, record the dispute and send proof of the refund to challenge it.

Cardholders usually have [120 days to open a dispute](https://docs.stripe.com/disputes/how-disputes-work), but event tickets can be different. Those 120 days usually start on the date of the event. Cara could buy a ticket six months early and dispute it ten months after paying. That's why Fernpay keeps payment rows for 18 months. Riskier merchants may also need a **reserve**: Fernpay moves part of each sale to `m9:reserve` and releases it later.

---

## 15. Settlement, payouts and bank payments

### When provider A pays

A capture makes `A-receivable` go up, but it doesn't put money in Fernpay's bank. Provider A usually pays a few days later. It sends one total for many payments, after taking off its fees, refunds and disputes. Fernpay makes the settlement posting when the report and the bank deposit match (section 16). The same step marks each matching row in `pending_items` as settled.

`pending_items` has one row for each capture that adds to `m9:pending`, with its amount, release date and the release that used it. The capture posting adds the row in the same transaction. A daily release job posts each merchant's settled rows to `m9:available`. Section 18 explains how it avoids missing any.

If Fernpay releases the money before provider A pays, it's lending the theatre its own money. If the payment turns out to be fraud, or provider A goes out of business, Fernpay may lose it. Set a limit for each merchant, and treat early payment as a lending decision.

### Payouts

![Payout po3 has three accounts: m9:available, payouts in transit, and bank. po3:start moves $18.83 to payouts in transit before the bank is called. po3:done moves it to bank once the payout is confirmed, or po3:undo returns it to m9:available. If the money comes back days later, a new posting, po3:returned, moves it from bank to m9:available. Only one posting can close po3:start.](assets/payments-and-ledgers/09-in-transit.svg)

Fernpay moves the $18.83 out of `m9:available` before it calls the bank. If the result is unknown, the money stays in `payouts in transit`, so the theatre can't withdraw it again. Fernpay finds out what happened in the same way as for a card capture. `po3:done` needs confirmation from the bank, and `po3:undo` needs proof that the payout was rejected or never sent. A timeout isn't proof.

Banks work in different ways, and each connector needs to handle them:

- **Payment files.** Many payouts may go in one file. Give the file an id, and each payout in it a permanent id. If the upload times out, find the bank's record of that file before doing anything else. If you need to send it again, send the same file with the same id, and only if the bank rejects duplicate files. A rebuilt file with new ids can pay everyone twice.
- **Returned payouts.** A payout can come back after it was confirmed, for example because the account is closed. `po3:done` has already closed `po3:start`, so a new posting, `po3:returned`, puts the money back in `m9:available`.
- **Instant payments.** Networks such as FedNow and RTP make payments that [can't be taken back once they settle](https://stripe.com/resources/more/fednow-vs-rtp). Check the account, limits and risk before sending. If the result is unknown, still look it up with the original payment id. "Instant" doesn't mean that replies never get lost.

### Adding money to a wallet

If Alice adds $50.00 by card or bank transfer, when can Alice spend it? A card payment can be disputed, and a bank debit can be returned. In the US, an unauthorized debit from a consumer's account can come back [up to 60 days later](https://www.nacha.org/rules/differentiating-unauthorized-return-reasons). Waiting 60 days would make the wallet hard to use, so Fernpay sets a limit on how much Alice can spend early, based on risk.

The posting adds $50.00 to `wallet:alice` as soon as the payment is confirmed. In the same transaction, Fernpay puts a hold on the part Alice can't spend yet. Fernpay releases the hold when the waiting period ends. If the money is later taken back, that's a fact posting, so Alice's balance can go below zero. Fernpay may have to cover the part Alice could spend early.

---

## 16. Reconciliation

Reconciliation compares records kept by different organizations. It finds mistakes that Fernpay can't find by checking its own books, such as a wrong fee or a card charged outside Fernpay. It can also show the final result of a pending operation.

### Three comparisons

1. **Ledger and operations.** Every successful operation must have its posting, and every posting for an operation must have a matching successful one. The amounts and currencies must also match. Every unfinished operation must explain its money in transit.
2. **Operations and provider reports.** Each report line must match one operation. Each successful operation must appear in a report by its expected date.
3. **Reports and the bank.** The net total of a report should match one deposit. Every other deposit or withdrawal on the bank statement also needs a match.

Comparing only daily totals isn't enough. A missing $20.00 payment and an unexpected $20.00 payment cancel each other out. The companies may also start and end their days at different times, so match each item by its reference.

### Importing a report

Save the original file with a checksum before reading it. Then save each line under the provider's own id for it. If there isn't one, use the report id and line number. If the same file is imported again, those ids stop its lines from being added twice. If the provider sends a corrected file, keep both versions and link the new lines to the ones they replace.

Report `A-2291` has three lines, and the deposit matches its net total:

![Provider A's report lists capture-7 for 30.00, capture-8 for 50.00 and an unknown payment, A-9907, for 20.00. After fees, the three lines add up to 97.50, which matches one bank deposit. Fernpay shows capture-7 as succeeded and capture-8 as pending, and has no operation for A-9907. Fernpay also has a successful capture-9 for 12.00 that isn't in this report or an earlier one. The posting debits bank 97.50 and costs 2.50, and credits A-receivable 80.00 and unmatched money 20.00.](assets/payments-and-ledgers/10-reconciliation.svg)

| What Fernpay finds | What it means | What to do |
| --- | --- | --- |
| `capture-7` is the same in both | It's settled. | Match it. |
| `capture-8` is pending, but it's in the report | It succeeded, but Fernpay never got the reply. | Use the line as evidence, and finalize it. This also posts the capture. |
| `A-9907` is only in the report | It could be a duplicate, a charge made outside Fernpay, or a reference Fernpay saved incorrectly. | Put $20.00 in `unmatched money` and open a case. |
| `capture-9` succeeded, but isn't in any report | It may just be late. After its expected date, something may be wrong. | Open a case after that date, and ask provider A. |
| The amount or currency is different | Either side could be wrong. | Leave it unmatched and open a case. |
| The fee is different | Provider A may have used the wrong rate. | Post the fee it actually charged. Report the difference to the team that manages the contract. |

The deposit's posting is called `settle:A-2291`. It credits $80.00 to `A-receivable`, for `capture-7` and `capture-8`. If `capture-8` hasn't been posted yet, `A-receivable` is $50.00 too low until it is. These accounts don't have a floor, so either posting can happen first. The unknown $20.00 doesn't reduce `A-receivable`, because it doesn't match anything that account expected. In this example, the payments all belong to merchants on one shard. Section 18 covers a report with merchants on several.

### Resolving cases

Each case records its type, amount, currency, age, owner and evidence. Rules can close common types automatically, such as a late item that appears in the next report. Each rule needs a test and a limit on the amount it can handle.

Never post a difference to an expense just to make the totals match. That hides the cause, and the same problem will happen again. A person can fix it with a new posting that links to the case, once they know what caused it. A second person must approve it. Keep a small-difference account only for cases with a known cause, such as converting currency. Give it a limit, and report its total.

`unmatched money` should always equal the total of its open cases. Watch how old they are as well as their total, because one old case can be more serious than many new ones.

---

## 17. Transfers between shards

`t17` is simple when both wallets are on the same shard. Accounts are assigned to shards by a hash of their owner's id. Now suppose Alice is on shard L3 and Bob is on shard L6. Sharding by account keeps each balance and its history together, but most transfers then need two shards.

### Two postings and an in-transit account

![Posting alice/t17:debit on shard L3 debits Alice's wallet 30.00 and credits the L3 to L6 in-transit account. L3 keeps asking L6 to credit t17 until it answers. Posting alice/t17:credit on L6 debits that in-transit account and credits Bob's wallet. A table shows that 30.00 is in flight after the debit and none after the credit. If the transfer is undone after a timeout and also credited, customers have 130.00 and the in-flight total is −30.00, although both shards balance.](assets/payments-and-ledgers/11-cross-shard.svg)

1. **On L3, in one transaction:** claim `(alice, t17)`, check Alice's balance, and post `alice/t17:debit`. It debits Alice's wallet and credits the in-transit account for transfers from L3 to L6. The same transaction sets the transfer's state to `sent` and saves an outbox message for L6.
2. **On L6, in one transaction:** claim the key `alice/t17:credit`. If Bob's wallet can receive the money, debit the in-transit account there and credit Bob's wallet. If not, save the result as `rejected`, with no entries. Either way, reply with the saved result. If the message arrives again, send the same reply.
3. **Back on L3:** if L6 credited Bob, set the transfer to `completed`. If L6 rejected it, post `alice/t17:undo` to give the money back, and set the transfer to `returned`.

If L6 doesn't answer, L3 sends the same message again. It **never undoes the debit because of a timeout**, because L6 may have already paid Bob. Saving the rejection matters too. Otherwise, L6 could reject the message while Bob's wallet is blocked, then credit Bob when a copy arrives after the wallet is unblocked. By then, L3 may have already refunded Alice.

I tested this with lost, repeated and out-of-order messages, crashes, and wallets that kept being blocked and unblocked. Each version ran 1,500 times, with more than 21,000 transfers:

| Version | Transfers both credited and undone | Extra customer money |
| --- | ---: | ---: |
| L3 only undoes the debit after a saved rejection | 0 | $0 |
| L3 undoes the debit after a timeout | 2,309 | $89,625 |
| L6 doesn't save its rejections | 190 | $6,950 |

Every posting balanced in all three versions. The two versions with mistakes only show up in the total across both shards. For the L3 to L6 in-transit account, add the credits on both shards and subtract the debits on both. The result must equal the transfers that L3 has sent but that haven't been credited or undone. Check the in-transit accounts for every other pair of shards in the same way. Compare them after messages have had time to arrive, or use one consistent snapshot of both shards. Otherwise, normal delays will look like errors.

If L6 answers within 1 second, Alice's app shows `completed` or `returned`. Otherwise, it shows `pending`, and Alice can't spend the $30.00. Check that Bob can receive money before the first posting, so that `returned` is rare. Bob's wallet could still be blocked after that check, so L6 must check again when it makes the credit.

A hold is captured in the same way. The shard with the hold captures it and posts its debit, and then the payee's shard posts the credit. If the credit is rejected, the undo returns the money to the customer's available balance. It doesn't reopen the hold.

### Using one transaction instead

A distributed SQL database, such as Spanner or CockroachDB, can update both accounts in one transaction. A sharded database with two-phase commit can do this too. [Distributed Transactions](../06-consistency/03-distributed-transactions.md) explains both.

| | Two postings | One distributed transaction |
| --- | --- | --- |
| What people see | Alice's money is in transit for a short time | Both balances change together |
| Locks | Each wallet is locked for one local commit | Both wallets may be locked until the transaction commits across shards |
| A shard fails between steps | The transfer is pending and continues later | The database resolves it, and other transactions on those wallets may wait |
| What you build | Retries, rejections, and checks on money in transit | Less of this, but you depend more on one database |

A distributed SQL database is a good choice if you already run one and your busiest accounts can handle its longer commits. [Square's Books](https://developer.squareup.com/blog/books-an-immutable-double-entry-accounting-database-service/) runs on Spanner. Fernpay uses two postings so that transfers don't hold locks across shards. It already needs the same pattern for payouts, which can't share a transaction with the bank.

---

## 18. Scaling bottleneck: busy accounts

Adding shards helps when many different accounts are busy. It doesn't help one account, because all its postings update the same row. A posting holds that row's lock until the commit is stored in enough copies, about 20 ms in total. That includes the wait for another region. PostgreSQL's documentation says that [transactions keep their locks while they wait for synchronous replication](https://www.postgresql.org/docs/18/warm-standby.html#SYNCHRONOUS-REPLICATION). One row can therefore handle about 1,000 / 20 = 50 postings a second.

### Fernpay's own accounts get busy first

Each card capture uses `A-receivable` and `fees`, whichever merchant it's for. Giving each shard its own copy, such as `A-receivable@L5`, lets a capture use only its merchant's shard. Add up the 16 copies to get the total. One copy can be negative while the total is right, so only compare the total with other records. That includes `bank`, whose total is compared with the bank statement. The in-transit accounts for transfers are named for their two shards and are also checked as a group.

Each shard still has about 145 captures a second at peak, or almost three times what one row can handle:

![If each capture locks A-receivable, 20 ms for each posting allows 50 a second, but each shard has 145 captures a second at peak. If captures only add entries, they don't wait for each other. For a busy account that needs a check, saving 100 postings in each transaction allows 5,000 a second. Splitting $1,000 into four $250 accounts allows 200 postings a second, but a $300 request fails until money moves between them.](assets/payments-and-ledgers/12-busy-accounts.svg)

No request depends on the balance of `A-receivable`, `fees`, `costs`, `bank`, the in-transit accounts or `m9:pending`. They don't need balance rows. Their postings only add entries, so they don't wait for each other. To get a current balance, start with the last closing balance and add entries for the days since. Dashboards can cache this, but `A-receivable` has more than 2 million entries on each shard every day. They need a separate running total, or the next closing balance. Only accounts that limit requests need balance rows.

A settlement report can cover merchants on several shards. Fernpay splits it into one posting for each shard, such as `settle:A-2291@L5`. Each one includes only its own report lines, so it balances. Lines with no operation go on one chosen shard. Together, the postings must match the report and the deposit. A failed posting can be retried under the same key.

### Making money available without missing any

Crediting `m9:pending` only adds an entry and a `pending_items` row, so a busy merchant's captures don't wait for each other. Each day, the release job adds up the rows it can release and makes one posting from `m9:pending` to `m9:available`. Finding those rows has a common bug:

![Row 501, for $28.83, gets its id first but commits late. Row 502, for $48.25, gets its id second and commits first. A release job sees 502 and saves 502 as its last id. On its next run, it only reads ids above 502, so it never reads 501. A job that marks each row releases 502 in its first run and 501 in its next.](assets/payments-and-ledgers/13-skipped-entry.svg)

PostgreSQL gives out sequence numbers before a transaction commits. A transaction with a lower number can therefore commit after one with a higher number. If the job remembers the last id it read, it misses any lower id that commits later. The theatre never gets that money. In 5,000 simulated runs, this version missed money every time.

Instead, mark each row in the same transaction as the release:

```sql
UPDATE pending_items SET released_by = 'rel-m9-day3'
WHERE account_id = 'm9:pending' AND settled AND release_on <= :open_day
  AND released_by IS NULL
RETURNING amount;
-- Claim rel-m9-day3 before this update. Afterwards, in the same transaction,
-- add up the amounts and post rel-m9-day3 for the total.
```

If row 501 commits late, the next release picks it up. Two jobs can't release the same row, because the second waits for the first and then checks `released_by` again. If there are no rows, roll back, so the key isn't used. Use a new posting key for each run, but keep the same key for retries of that run. If a retry finds that `rel-m9-day3` was already posted, it returns that result without marking any more rows. At the daily close, check that the unreleased rows add up to the closing balance of `m9:pending`.

Any job that uses ids to find new rows can have this problem, including one that updates balances or copies data. Mark each row, or use change data capture (CDC), which reads changes in commit order.

### Very busy accounts

- **One account that only receives money.** If one merchant has 2,000 captures a second, its shard's limit of 1,000 postings a second is too low, even without a locked row. Spread captures over `m1:pending#0` to `m1:pending#7`, on different shards. Send the released money to `m1:available` with the cross-shard steps in section 17. A fundraiser's wallet works the same way: donations go to pending accounts, and are added to its balance a few seconds later.
- **One account that sends money.** Suppose a company sends 1,000 rewards a second from its wallet. A request for each reward needs a check, and one row can only handle 50 a second. The ledger can collect requests for that wallet for a few milliseconds, then put up to 100 in one transaction. It claims their keys in order and locks every balance row once, in account order. Then it checks each request in turn. For example, if $50.00 is available, it might accept $30.00, decline $25.00, and then accept $10.00. Each request gets its own result. At 20 ms for each transaction, that's up to 5,000 rewards a second. If the transaction fails, retry the group with the same keys, or each request on its own.
- **Splitting a balance.** Give each of several accounts part of the money. Each one has its own row and floor, so the total can't go below the combined floor. The cost is that requests can be declined when there's enough in total. If four accounts have $250 each, none of them can pay $300 until some money moves.

Try a group of postings first, because the balance stays in one place. If that isn't enough, use the engine in section 23 before you split a balance that customers see.

Make each lock as short as possible. Do risk checks before the transaction, lock balances late, and never wait for another service while holding a lock. Limit how long requests can wait. A request that reaches that limit gets `pending` or an error that tells the client to try again with the same key.

---

## 19. Closing a day, corrections and archiving

### Closing a day

Finance needs totals for Monday that won't change. It isn't enough to use the clock and add up Monday's entries after midnight. A posting can be dated Monday at 23:59:59 and commit after that calculation, so the total misses it. In a simulation, this gave the wrong total for 15,795 of 20,000 days. The model had far more overlap than normal, but one late posting would be enough.

Each shard stores its open day in one row. A posting takes a **shared** lock, then reads that day and uses it as its `ledger_day`. Many postings can hold the shared lock together. To close the day, a job takes the same lock as **exclusive**, which waits for all of them to finish:

```sql
-- At the start of each posting, in two separate statements
SELECT pg_advisory_xact_lock_shared(:close_lock);
SELECT open_day FROM ledger_state;

-- To close the day
BEGIN;
SELECT pg_advisory_xact_lock(:close_lock);
UPDATE ledger_state SET open_day = open_day + 1;
COMMIT;
```

![Postings 1 and 2 hold the shared lock and are dated Monday. The job to close Monday waits for both, then takes the exclusive lock and opens Tuesday. Postings 3 and 4 wait for that job and are dated Tuesday. Once the job has the exclusive lock, Monday's totals are final.](assets/payments-and-ledgers/14-day-close.svg)

Once the job has the exclusive lock, every posting dated Monday has either committed or rolled back. Postings that arrive while it waits are dated Tuesday. With this lock, every total in the simulation was right. Limit how long a posting can run, because one slow posting delays the close and every posting waiting behind it.

Postings must use Read Committed. In that mode, each statement sees the latest committed data, so the second one sees Tuesday after waiting for the close. With Repeatable Read, the first statement fixes what the whole transaction can see. A posting could wait for the close and still read Monday.

Shards close a few seconds apart. `t17` can be debited on L3 on Monday and credited on L6 on Tuesday. In Monday's totals, the $30.00 is in transit, which is correct.

After closing, each shard:

1. Checks that the day's debits and credits match in each currency. Then it works out each account's closing balance from the previous one and the day's entries.
2. Checks that every guarded account's closing balance matches `balance_after` on its last entry, and that no `account_seq` is missing.
3. Saves a hash of the day's entries, the closing balances and the previous day's hash. The copy goes to write-once storage that the ledger's staff can't change.

The hashes show if anyone later changes or removes an entry. Finance receives the totals only after every shard has closed and passed its checks. If Fernpay learns on Thursday about something that happened on Monday, it's posted on Thursday. `occurred_at` keeps Monday's date.

### Correcting mistakes

Suppose version 4 of `card_capture` charged 3.9% instead of 2.9% on 100,000 payments. One was `capture-21`, for $30.00. Its fee was $1.47, so the theatre got $0.30 too little. To fix this:

1. Turn off version 4.
2. Use the template version to list the affected postings. Save the list, the correction for each one, and the total.
3. Ask a second person to check and approve it.
4. Make a posting for each, such as `fix-88/capture-21`: debit `fees` $0.30 and credit `m9:available` $0.30. The keys let you stop and restart the job without making any correction twice.
5. Compare the number and total of the corrections with the approved list. Tell the merchants.

Each posting uses the current day, and links to the case and the original posting. If a mistake used the wrong accounts, reverse the whole posting and make the correct one. Never edit old entries, even on a day that's still open. Reports, merchants and events may have already used them.

If Fernpay paid merchants too much, the corrections might take some balances below their floor. Decide with the finance and legal teams how to get the money back before you post anything.

### Archiving

After 90 days, a job copies a closed day's entries to write-once object storage. It checks the number of rows, the totals and the day's hash, then removes the day's partition from the database. Closing balances stay online, because you still need them to calculate current balances.

Posting keys are also deleted after 90 days, which creates a new risk. A bug could resend a capture from 100 days ago. Its posting key is gone, so the ledger would post it again. Two rules prevent that:

- **The ledger rejects automatic postings for events that happened more than 60 days ago.** It opens a case, and someone checks the archive. `occurred_at` must come from the original event and be copied on every retry. If each retry used the current time, this check would never work. Using 60 days instead of 90 leaves room for slow queues.
- **A start posting stays online until it's closed.** The start posting, its closing posting and their `closings` row are deleted together. If something later tries to close the same work again, the ledger can't find the start posting and rejects it.

This rule uses the date of each event, not of the original payment. A dispute opened today on a payment from eight months ago is new, so it's posted normally. Clients' own keys don't depend on posting keys. They stay with their payments and transfers for 18 months.

---

## 20. Several currencies

### Converting money

Alice sends $30.00 to Chloe, whose wallet is in euros. Fernpay offers quote `q5`, with a rate of 0.92 euros per dollar for 60 seconds. Chloe gets €27.60.

![In US dollars, wallet:alice is debited 30.00 and conversion:USD is credited 30.00. In euros, conversion:EUR is debited 27.60 and wallet:chloe is credited 27.60. All four entries are in one posting, which saves the id of quote q5. Fernpay now owes its customers 30.00 fewer dollars and 27.60 more euros.](assets/payments-and-ledgers/15-two-currencies.svg)

Never balance $30.00 directly against €27.60. The result would depend on an exchange rate that changes, so you couldn't check old entries just by adding them up. Each currency balances separately through a **conversion account**. After this transfer, Fernpay owes its customers fewer dollars and more euros. It has to buy euros to match, and may make or lose money if the rate changes before it does. Finance records that gain or loss separately.

The quote includes both amounts, when it expires, and the customer who can use it. The posting uses those saved amounts and doesn't calculate them again. Alice's shard also adds the quote to a separate table, with `quote_id` as its primary key, so each quote can be used only once. If `q5` has expired, the app must show Alice a new quote. Any fee is a separate entry, so the rate stays visible.

If Alice and Chloe are on different shards, Alice's shard makes the conversion. It debits Alice and credits the **euro** in-transit account. Chloe's shard then credits €27.60. If Chloe's shard rejects it, the undo reverses all four entries on Alice's shard, so Alice gets back exactly $30.00.

### Rounding and splitting

Choose a rounding rule for each calculation, store it with the template version, and round only where the rule says to. When you split an amount, the parts must add up to the original. Dividing $10.00 by three gives $3.33 each and leaves one cent. Give that cent to the first recipient, in order of their ids. They get $3.34, $3.33 and $3.33 every time, including on retries.

### Provider rules

Providers can use a different number of decimal places from your ledger. For example, Stripe accepts [Hungarian forint charges with two decimal places, but payouts must be in whole forints](https://docs.stripe.com/currencies). Store these rules for each provider and type of operation, and let its connector convert the amount. If the amount can't be represented exactly, reject it. Never round it without telling anyone.

Refund Cara in the currency and amount that Cara paid. If the exchange rate has changed, decide in advance whether Fernpay or the theatre gains or loses the difference, and record both amounts and rates.

---

## 21. Card data, access and fraud

### Keeping card numbers separate

Cara enters the card number in a form that comes from the card vault and runs in an iframe. The number goes straight to the vault, which returns the token `tok_cara`. The theatre and the payments service only use that token. When a connector calls provider A, its request goes through the vault, which replaces the token with the card number.

This limits how many systems handle card numbers, and so how much of Fernpay must meet PCI DSS, the security standard for card data. An assessor decides exactly which systems are included. The card's security code **can't be stored after authorization, [even if it's encrypted](https://www.pcisecuritystandards.org/faqs/1533/)**. Keep it out of requests saved for retries, logs and traces. If a retry would need a code that Fernpay no longer has, wait for other evidence or ask Cara to try again after the result is known.

### Who can move money

- Check that the caller owns the payment, account or hold on every request. A valid login doesn't allow access to another merchant's `p7`.
- Each internal service can use only the templates it needs. For example, the payments service can ask for `card_capture`, but not a manual adjustment.
- A manual adjustment needs a case, an amount limit, and approval from two people.
- If a payout's bank account changes, confirm it with the owner another way, then wait before sending money there. Changing these details lets someone who has taken over an account steal its next payout.
- Record who viewed payment data as well as who changed it.

### Fraud checks and limits

Fernpay checks a card payment's risk before it calls the provider. It can accept the payment, ask for 3-D Secure, send it for review, or refuse it. If the risk service doesn't answer within 50 ms, use simple rules based on the amount and the customer's history. Don't accept or refuse every payment. Choose these rules before an outage, and set a limit on the total value accepted with them.

In a **card testing** attack, criminals make many small payments to find cards that work. Limit attempts by card, device, network address and merchant. These limits can use [approximate counters](01-distributed-rate-limiter.md).

A wallet's daily spending limit needs an exact check. If it's checked before the posting, two requests can both pass and then go over it together. Store the amount used today in a row on the payer's shard. Lock and update that row in the same transaction, after the balance rows and in the same order every time.

If a wallet payment needs a review, place a hold first. Nobody can spend that money while the review is open.

---

## 22. Several regions

### Keeping every confirmed posting

Suppose east sends changes to central asynchronously, and east fails just after confirming `t17`. Central never received it, so Alice still has $30.00 there and can spend it again. Bob may have already sent the first $30.00 to a bank. Fernpay would have to cover the loss.

To prevent this, each ledger and payments shard has five copies: two in east, two in central and one in west. A commit needs three of them, so every confirmed commit is in at least two regions:

![Normally, the leader and a copy are in east, and the first reply from central makes three copies, so a commit takes about 15 ms. If east fails, its two copies can't commit. Central has a new leader and another copy, and the reply from west makes three, so a commit takes about 35 ms.](assets/payments-and-ledgers/16-regions.svg)

| | One region | Three regions | After east fails |
| --- | ---: | ---: | ---: |
| Round trip to the nearest copy needed | 1 ms | 12 ms | 30 ms |
| Commit | about 3 ms | about 15 ms | about 35 ms |
| Time a balance row is locked | about 8 ms | about 20 ms | about 40 ms |
| Postings a second on one row | about 125 | about 50 | about 25 |

Losing east cuts the limit for each locked row in half. Work through the limits in section 18 again using 40 ms, and test them. If traffic stays the same, the busiest balances are the first to have problems.

The database needs safe elections as well as enough copies. With PostgreSQL, `synchronous_standby_names = 'ANY 2 (...)'` makes a commit wait for [any two of the standbys](https://www.postgresql.org/docs/18/warm-standby.html#SYNCHRONOUS-REPLICATION). List all four standbys, so that three copies have each confirmed commit, including the leader's. Keep `synchronous_commit` at `on` or stronger. PostgreSQL doesn't choose a new leader itself. A failover manager needs an election it can trust, must stop the old leader, and must choose a copy with every confirmed commit. Any three surviving copies include at least one like that, because the two groups of three come from the same five copies. A database that uses Raft includes these steps. [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md) explains them.

If east is cut off but still running, its two copies can't commit. Its old leader might still show someone an old balance. It can't confirm a payment that uses that balance, because the check is part of a transaction that can't commit.

If both east and central fail, the one remaining copy can't commit. The ledger stops until at least three copies can agree again, or people approve a recovery plan that may lose data. Choose and practise that plan before you need it.

### Calls to providers during a failover

Workers in both regions might try to send `capture-7`. Both use the saved operation, so they send the same request, with the same key, to the same endpoint. While it remembers the key, the provider treats them as one capture. East's worker might already be sending the request when its region is cut off. Choosing a new leader can't stop that call, so the operation's key needs to make it safe.

This is why each operation stores its `endpoint`. [Adyen doesn't check keys across its regional endpoints](https://docs.adyen.com/development-resources/api-idempotency/). If a worker in central used another one, the same key could create a second payment. If an endpoint is down, keep the operation pending. Don't send the same operation through another endpoint unless the provider guarantees that both check the same keys.

With asynchronous replication, central may not know that `capture-7` was ever sent. If the theatre tries again, Fernpay could create a new operation with a new key and capture the money twice. That's why payments need the same five copies as the ledger.

Some banks don't detect duplicate payouts. Before switching regions, stop the old workers and find out which files the bank received. If you can't confirm this, leave those payouts in transit and don't send them again.

### What still works during a failover

Until a new leader is ready, new transfers, payments and captures get an error or time out. Clients use the same key to try again. People can see balances from replicas, with a label showing how old they are, but those balances can't approve a payment. Webhook intake also needs the database, so providers send their webhooks again later. Dashboards and reports can wait.

---

## 23. A purpose-built ledger engine

Some prompts ask for a wallet that handles 1 million transfers a second. That's about 170 times the 5,800 transfers and card payments a second that Fernpay needs at peak. Thousands of SQL shards could handle that many in total, but one account would still be limited by its row lock.

A **ledger engine** doesn't use row locks. It puts requests in one order and handles them one at a time, with balances in memory:

![Requests go to a leader, which puts them in batches and adds the batches to a replicated log. After a batch is stored on 3 of 5 copies, a single-threaded state machine checks each id, then each balance, and updates them. It returns one result per id and saves snapshots. Every copy applies the same batches in the same order.](assets/payments-and-ledgers/17-ledger-engine.svg)

1. The leader groups requests into batches and puts them in a **replicated log**, using Raft or a similar protocol.
2. After most copies have stored a batch, one thread applies its requests in order. For each one, it checks the id, whether the accounts are open, and the floor. Then it updates the balances.
3. The leader returns the results. Other copies apply the same batch and get the same balances.
4. Each copy saves snapshots. After a restart, it loads the latest one and replays the batches that followed.

Copies only match if their code is **deterministic**: the same input must always give the same result. Put anything that could differ in the log, such as the time a hold expires or an exchange rate. The code can't read the clock, use random numbers, or call another service. Replay old logs through each new version and compare the results before releasing it. If the results need to change, all copies must switch at the same point in the log.

The cost of storing and replicating a batch is shared by all its requests. [TigerBeetle](https://docs.tigerbeetle.com/concepts/performance/) is a database like this. It uses one CPU core, with up to [8,189 transfers in a batch](https://docs.tigerbeetle.com/coding/requests/). It also supports [two-phase transfers](https://docs.tigerbeetle.com/coding/two-phase-transfers/), which reserve money first and then post or release it. Adding copies protects the data, but doesn't add throughput.

For 1 million transfers a second, use 32 partitions:

```text
Postings       2 for each transfer between partitions = 2M/s, or 62,500/s each
Balances       100M accounts × 128 B = 12.8 GB
Log            2M/s × 128 B = 256 MB/s, or about 22 TB a day per copy
Transfer ids   1M/s × 16 B = about 1.4 TB a day, before indexes
```

Test 62,500 postings a second with your own checks, batch sizes and distance between regions. Balances fit in memory, but the transfer ids already used don't. Keep their index on disk with a cache of recent ids, or include a time in each id and reject any that are too old. If partition A sends a transfer to partition B, it still needs the two postings and saved rejections from section 17. A very large account can still be too busy for one partition. Split it as in section 18.

SQL databases are easier to query, and more people know how to run them. An engine needs its own recovery tests, safe upgrades, and a separate database for reports. Use one when measured row-lock limits affect the product, and keep the same posting keys, templates and reconciliation.

---

## 24. Failure modes

### A customer was charged twice

Find every payment, attempt and operation for the order. Two payments mean the client used two keys, and the order reference didn't stop the second one. Two captures for one payment mean that a retry used a new key or another endpoint, or that the provider had forgotten the key. Refund the extra charge, and fix the cause before turning retries back on. Two ledger postings with only one real charge are a ledger problem, so don't refund the card.

### Payments stay pending

Group them by provider, operation type and age. Check for a provider outage, a stopped recovery worker, failed lookups, or a connector that doesn't recognize a new response. Look at operations close to `resend_until` first. Don't mark any as failed just to clear the queue. After the deadline, use reports and the provider's help.

### The customer paid, but there's no order

Check that the result was saved, its outbox row was sent, and the merchant accepted the webhook. If the merchant missed the webhook, it can get the event again or ask for the payment. If the booking has expired, cancel or refund the payment. Don't give away a booking that now belongs to someone else.

### A payment succeeded, but there's no posting

Read its outbox row and the ledger's result for its posting key. If it was never sent, start the worker again with the same key. If the ledger rejected it, fix the cause. If the event is more than 60 days old, check the archive first.

<details><summary>Every posting balances, but the theatre's balance is wrong. How is that possible?</summary>Balancing only checks that each posting's debits and credits match. The posting could use the wrong merchant, amount or template, or a capture could be missing. Compare successful operations with their postings, provider report lines, and the theatre's entries. Then correct it with a new posting.</details>

### A balance row doesn't match its entries

Stop new requests for that account, but keep recording facts. Find the first `account_seq` that's missing or has the wrong `balance_after`. Check who or what can write to the table, because only the ledger service should. Save the evidence. After two people approve it, rebuild the balance row from the entries and check its holds before taking requests again. If the entries are damaged too, recover them from another copy or the archive.

### Money stays in transit

Compare the balance with its unfinished work. For a payout, check the bank. For a transfer, read the results saved on both shards. If `t17` was neither credited nor rejected, send its credit message again. Never undo it because of its age. If the in-transit balance is larger or smaller than the unfinished work explains, stop automatic closing postings for that flow. Then look for a missing or duplicate posting.

### Transfers for one account are slow

Look at lock waits, commit times and what each transaction does while holding the lock. After a region failure, also compare commit times with section 22. If the account only receives money, consider a pending account. If it sends money, try batches. Look for a transaction waiting on another service or updating a shared total. Adding shards doesn't help one locked row.

### Deadlocks suddenly increase

Find the SQL in PostgreSQL's deadlock reports, and compare its lock order with the rules. All keys come first, in sorted order. Balance rows come next, in account order, then holds and spending limits. A new repair script often causes this. A deadlocked transaction rolled back, so it's safe to run the whole transaction again with the same key.

### Pending money isn't released

Check whether it has settled, its release date, and `released_by`. If those are right but the row was missed, check whether the job uses the last id it read (section 18). Find every missed row that's ready, not just the ones in complaints. Release them with new posting keys.

### A refund or payout was sent twice

Check whether both sends had the same provider key or file id. If they did, ask the provider why it accepted both. If not, find out what created the second one. Pause sending to that provider while you find every affected payment, but keep recording results. Don't use a ledger posting to take back money that someone has already received. Use an approved recovery process.

### A merchant's balance is below zero

Find the dispute, refund or returned payment that caused it. Keep the fact postings. Check that new payouts and refunds are being declined, and whether future sales will cover the balance. If they won't, tell the risk and finance teams.

### A provider has an outage

Stop new calls to it when its timeout rate reaches a limit, then send a few test requests. Send new payments to another provider. Operations with unknown results stay where they are, except authorizations that meet section 13's rules. When the provider recovers, check pending operations at a limited rate, so that the checks don't cause another outage.

### A deploy posts the wrong amounts

Turn off the template version and use it to find the affected postings. Follow the correction steps in section 19. Don't edit entries or start by restoring the database. A restore can't undo money that has already been sent, and it would lose correct payments made since the backup.

### A region fails

Check which copies have votes, whether the old leader can still commit, and how long commits take. Before recovery workers send anything, check the endpoints saved with the operations. Keep unconfirmed bank files in transit. Once the ledger is back, compare pending operations and in-transit balances before sending payouts again.

### What to monitor

| Measure | What it finds |
| --- | --- |
| Trial balance, with a target difference of zero | postings that don't balance |
| Successful operations without postings, and postings without successful operations | missing or extra postings |
| In-transit balance not explained by unfinished work | duplicate, missing or incorrect closing postings |
| Oldest pending operation, and how many are close to `resend_until` | recovery that's stopped or too slow |
| Number, value and age of open cases, including unmatched money | problems that reconciliation can't resolve |
| Differences between reports and deposits | missing deposits, fees or report lines |
| Lock waits and transaction times for each account | busy accounts and slow commits |
| Declines by reason and provider | provider, card or fraud problems |
| Age of the oldest outbox row | delayed postings, webhooks and dashboards |
| Total value of balances below zero | possible losses |

Page someone when postings don't balance, or when money in transit can't be explained. Use these measures to check each release as well. Don't put card numbers, bank account numbers or full requests in logs.

---

## 25. Migration playbook (S1)

1. Start with one database for payments and the ledger. Use posting keys, templates and entries that can't be edited from the beginning. If both are in one database, save the capture result and its posting in one transaction.
2. Save provider operations before every call. Use one `finalize` function for replies and webhooks, then add lookups and recovery workers.
3. Import provider reports and bank statements. Use them to find problems before they can finalize operations automatically.
4. Add in-transit accounts for refunds and payouts, with closing postings.
5. Add daily closes, hashes and the archive. Test the 60-day limit before deleting any posting keys.
6. Remove balance rows from accounts that don't need checks, such as `A-receivable`.
7. Separate the payments and ledger services, with an outbox between them. Check that every successful operation has a posting.
8. Add shards and transfers between them. Add a second provider, and allow switching only for authorizations.
9. Add copies in other regions. Test lost regions and unknown payouts before turning on automatic failover.

### Moving from balance columns to a ledger

Suppose the old service has one `balance` column for each wallet. Give each account a mode, starting with `old`. For each group of accounts:

1. Set the mode to `migrating`. Every old write checks the mode in its own transaction, so no new write can commit after this change. If these accounts have unfinished payments or holds, finish them first or move them too. Transfers with accounts that haven't moved must wait, or use an in-transit account.
2. Post `open/alice`: debit the equity account `opening balances` $100.00, and credit `wallet:alice` $100.00. Use the same key when retrying.
3. Compare the totals, including holds. Then set the mode to `ledger`.

When you move the bank and provider balances too, post their opening balances against the same equity account. After everything has moved, its balance is what the company had before: assets minus what it owed. Compare it with finance's records, including earlier profits. A difference that nobody can explain may have been hidden by the old system. Open a case for it, and don't change opening balances to make the totals match.

If the old table and the ledger are in one database, update both in the same transaction while you watch for problems. You can then go back by stopping writes to an account, comparing both balances, and changing its mode. If they're in different databases, you can't roll back by changing the mode alone. Stop writes and work out the old balances from the ledger first. Pending operations and holds need the same care. Never let both systems accept requests for the same account.

### Removing a balance row

Before you remove the row for `A-receivable`, find every request that checks it. If there aren't any, close a day and compare its balance row with its entries. Change the template so new postings don't update the row, and deploy that change to every server. Then compare the account's entry total with provider reports for a few days. Delete the row only after that. To add the row back, pause new postings and calculate its balance from the entries.

### Moving accounts to another shard

Move all accounts with the same owner together, including their holds, transfers and posting keys. Give each slot an owner and an epoch, which every posting checks in its own transaction. Copy the data first. Then pause that slot, copy the last changes and compare them. In the old database, record that the slot has moved. Only then, give the new shard a higher epoch and open it. The old shard rejects new postings because it knows the slot has moved, so it's safe if a request arrives late.

Other shards may still send credit messages to the old one. It must forward them or tell the sender where the account is now. The saved results must move too. Otherwise, the new shard could apply a credit that the old one had already applied or rejected. In-transit accounts keep the names of the original shards. Keep records of where each slot has been, so the check for each pair of shards still works.

### Adding a provider

Run its connector in test mode, including lost replies, repeated webhooks and expired keys. Import its reports before sending it real payments. Start with a small group of merchants and low-value payments. Pick the provider before creating an attempt. If you stop using it later, keep its connector, webhooks and reports running until its authorizations, refunds, disputes and settlements are finished.

### Changing a template

Compare new entries with old ones for the same events, without saving the new entries. Check that each posting balances, and have finance review the accounts. Start using the new version at a clear point. A retry of an older event must use the version it started with, so save the version in its outbox row.

---

## 26. Staff-level tradeoffs

### Cost model (S2)

| Cost | What sets it | At this note's numbers |
| --- | --- | --- |
| Provider fees | payment value, number of payments and card type | $0.75 each, or $30M a day |
| Fraud, disputes and unpaid balances | the payments you accept, and how early money is available | measure by product |
| Reconciliation staff | report lines, mismatch rate and time per case | 2,100 cases a day, or about 25 people |
| Ledger storage | entries, days online and copies | 168 GB a day per copy, 75 TB for five |
| Payment storage | payments, months kept and copies | 324 TB for five copies |
| Regions | how long commits wait, and how much data crosses regions | 15 ms, and at least three extra copies outside east |

- A day's card payments are worth $1.2B. Cutting provider fees by 0.1% of that saves $1.2M a day. Compare that with your database costs before you reduce the number of copies.
- A duplicate charge in one of every million payments would mean 40 customers charged twice every day. Each also costs a refund and support time.
- Cutting the mismatch rate from 0.1% to 0.05% removes 1,050 manual cases a day, which saves about 12 people's time. Fixing the biggest causes can be worth more than a faster matching job.
- Keeping entries and postings online for one more day takes 168 GB × 5 = 840 GB.

### Team boundaries (S3)

| Team | Owns | Contract |
| --- | --- | --- |
| Payments | payments, attempts, operations, refunds and payouts | one final result for each operation, and an event for each change |
| Provider connections | connectors, provider logins, webhooks and provider rules | `call`, `lookup`, and results that are final, retryable or unknown |
| Ledger | accounts, postings, balances, holds and daily closes | `post(posting_key, template, values)` returns the same result every time |
| Finance | account meanings, template rules, reports and accounting approval | approves each template version and correction |
| Reconciliation | reports, statements, matching and cases | sends evidence and asks for postings, but never writes to other teams' tables |
| Risk | fraud checks, early payment and reserve limits | accept, 3-D Secure, review or refuse, with a reason |
| Security | card vault, secrets and access reviews | exchanges card numbers and tokens through a limited API |

Product teams send business facts, such as "payout confirmed". They don't send debit and credit lines. Finance decides what each entry means, and the ledger team makes sure it's recorded once. This lets a new product use an existing template without changing the ledger's code.

### Consistency by component

| Component | Consistency | When it's down |
| --- | --- | --- |
| Guarded balances | always current, because checks use locked rows on the primary | Decline the request or ask the client to try again. Never use a cache. |
| Accounts without balance rows | each posting appears all at once; running totals may be behind | Use the last closing balance. New postings continue. |
| Transfers between shards | each shard commits its own part, and money in transit shows the rest | The transfer stays pending. Nothing is undone because of a timeout. |
| Payments and operations | one final result, saved under a row lock | Don't start new calls. |
| Provider | depends on its contract and API | Keep unknown results pending, and send safe new work elsewhere. |
| Webhooks and dashboards | may be late, or receive the same event more than once | Catch up from the event log. |
| Reconciliation | hours or days behind | Keep the original files and try again. |
| Closed days | don't change | Delay the finance report. Never report a day before it passes its checks. |

### Comparing real systems

| System | What it does | What to compare |
| --- | --- | --- |
| [Stripe's Ledger](https://stripe.dev/blog/ledger-stripe-system-for-tracking-and-validating-money-movement) (2024) | It's an immutable log that records money movement across Stripe's systems. It sees 5 billion events a day, and checks that flows clear and that data is complete and arrives on time. | in-transit checks, and matching ids across systems |
| [Square's Books](https://developer.squareup.com/blog/books-an-immutable-double-entry-accounting-database-service/) (2019) | It uses double-entry accounting on Cloud Spanner. Each book has a balance and a version, and mistakes are fixed with new entries. | managing shards or using distributed SQL |
| [TigerBeetle](https://docs.tigerbeetle.com/concepts/performance/) | It's a double-entry database that applies batches of transfers on one core. | locking rows or running one thread |
| [Airbnb's Orpheus](https://medium.com/airbnb-engineering/avoiding-double-payments-in-a-distributed-payments-system-2981f6b070bb) (2019) | It's a shared idempotency library. It keeps database work separate from network calls, with a database step before and after each call. | shared code for calling providers |
| [Uber's LedgerStore](https://www.uber.com/us/en/blog/how-ledgerstore-supports-trillions-of-indexes/) (2024) | It stores immutable financial records and has trillions of index entries. Some indexes are strongly consistent, and others are updated later. | indexes that need to be current, and indexes that can lag |

These articles are from different years, so the systems may have changed. Use them to support your reasons for a design. Your design doesn't have to copy theirs.

---

## 27. Canonical prompts

- **A payment gateway, such as Stripe**: merchant API, operations, webhooks, card vault, several providers and reconciliation. Sections 12 to 16 and 21 cover most of it.
- **A checkout that uses a provider**: the same operations, finalization and order links. If the provider holds all the money, keep a simpler ledger for orders, fees and refunds. You still need reconciliation.
- **A digital wallet, such as PayPal or Venmo**: postings, guarded balances, holds, transfers between shards and cash-outs (sections 11, 15, 17 and 18). Ask how soon people can spend money they add.
- **A wallet with 1 million transfers a second**: start with how busy the busiest account is. Use partitions, batches and an engine, plus the cross-partition steps (sections 17, 18 and 23).
- **Marketplace payouts to drivers, hosts or sellers**: split each payment between several accounts. Add reserves, payout schedules and returned payouts. Check that the parts add up to the total.
- **Subscription billing**: allow only one invoice for each `(subscription, billing period)`, and save its amounts when it's issued. Each payment is a separate attempt, and a scheduler handles retries. A plan change adds invoice lines, and never changes an issued invoice.
- **Prepaid API or AI credits**: hold the highest possible cost before a request, then post the actual usage and release the rest. If the request may have stopped but is still using credits, keep its hold until you know. Record when each group of credits expires, and use the ones that expire first. Choose a rule for what happens if usage goes over the hold.
- **Gift cards and loyalty points**: use their own accounts and units, and never mix them with cash in a posting. Record what the company owes, and what happens to expired value.
- **A fundraising page**: payments don't change, but donations use a pending account. The public total can be a few seconds late, so use a [sharded counter](13-counters-and-analytics.md). Only the ledger decides how much can be paid out.
- **Buy now, pay later**: add a loan and a repayment schedule. Each repayment is its own payment and reduces the loan balance. Interest, late fees and missed payments need their own rules.

---

## 28. Drill questions

1. Alice has $100.00, and $40.00 of it is held. Two $50.00 transfers, with different keys, arrive together. Why does one succeed and the other get declined?
<details><summary>Answer</summary>$60.00 is available. Each transaction claims its own key, then tries to lock Alice's balance row. The first to get the lock sees $60.00 and accepts the $50.00 transfer, leaving $10.00 available. The second waits, sees $10.00 and saves a declined result. Both requests check and update the same locked row. Reading the balance before locking it would let both use $60.00.</details>

2. `t17` commits, but the reply is lost. What happens if Alice's app sends `t17` again, sends it with a different amount, or uses a new key?
<details><summary>Answer</summary>With the same key and request, the app gets the saved result and no money moves. With the same key but a different amount, the hashes don't match, so Fernpay rejects it. A new key is a new transfer, and Fernpay checks the balance again. The app should use a new key only when Alice chooses to send more money. Alice's app must save the key before sending the first request, so it still has it after a restart.</details>

3. Why can't every posting be a set of balance changes that add up to zero? Show the posting for `capture-7`.
<details><summary>Answer</summary>When <code>capture-7</code> succeeds, provider A owes Fernpay more, and Fernpay owes the theatre more. Both balances go up, so the changes don't add up to zero. The posting debits <code>A-receivable</code> $30.00, and credits <code>m9:pending</code> $28.83 and <code>fees</code> $1.17. Debits add to assets, and credits add to liabilities and revenue, so each side totals $30.00.</details>

4. Why shouldn't Fernpay call provider A inside the database transaction that saves the payment?
<details><summary>Answer</summary>The call can take seconds, and the transaction would keep its locks and database connection the whole time. The bigger risk is a crash after provider A charges the card but before the commit. The database would roll back and lose the only record of the operation and its key. Commit the operation first, call without an open transaction, and save the result in a second transaction.</details>

5. `capture-7` reached provider A, but its reply was lost and the worker stopped. What happens in the first minute, over the next day, and after 24 hours? Who resolves it if there's still no answer?
<details><summary>Answer</summary>It stays pending. After 30 seconds, another worker looks it up. Until 23:55, it can also send the same request, with the same key, to the same endpoint. Webhooks can finalize it at any time. After 23:55, it isn't sent again, because provider A may have forgotten the key. Fernpay keeps checking lookups, webhooks and settlement reports. A matching report line proves that it succeeded, but a missing one doesn't prove that it failed. The reconciliation team opens a case after its expected date, and the provider connections team asks provider A. Only final evidence can close it.</details>

6. Cara clicks Pay twice, and the theatre's site creates a different key for each click. What prevents two charges?
<details><summary>Answer</summary>The keys don't, because each one looks like a new request. Both requests have the order reference <code>booking-h7</code>. A unique index allows only one open or paid payment for that merchant and order, so the second request gets the first payment. The theatre should also use one key for each purchase. The order reference still works if that code fails. If a payment fails or is cancelled, the order can have a new one. An unknown result isn't a failure, so it still blocks another payment.</details>

7. `auth-11.1` at provider A times out. When can Fernpay try provider B, and what happens if both approve it? What if the call also captured the money?
<details><summary>Answer</summary>It can try provider B if the merchant allows it and authorization and capture are separate. It first locks <code>p11</code>, marks attempt 1 abandoned and commits. If provider B approves attempt 2, it becomes the winner, and only attempt 2 can be captured. If provider A approves attempt 1 later, Fernpay voids that approval. Cara's bank might reserve the money twice for a while. If the first call could also capture the money, Fernpay can't switch while its result is unknown, because both providers could charge Cara.</details>

8. `p7` was captured for $30.00. Two $20.00 refunds arrive together. How does Fernpay prevent a $40.00 refund, and what happens if the first one fails?
<details><summary>Answer</summary>The first locks <code>p7</code> and adds $20.00 to <code>refunding</code>. The second would make the total $40.00, above the $30.00 captured, so it's refused. The first refund's start posting then moves $20.00 out of the theatre's available balance, before Fernpay calls provider A. If that posting is declined, or provider A confirms that the refund failed, Fernpay takes $20.00 off <code>refunding</code>. If provider A rejected it, the ledger also posts the undo. The theatre can then ask for another refund. A timeout doesn't release the money.</details>

9. All of `m9`'s money has been paid out. Cara then disputes the remaining $20.00. Should the ledger decline the posting?
<details><summary>Answer</summary>No. Provider A has already taken the money, so this is a fact. <code>dispute-7</code> debits <code>m9:available</code> and credits <code>A-receivable</code> by $20.00, without checking the floor. The theatre now has −$20.00, so it owes Fernpay. New refunds and payouts are requests, so they're declined. Released sales can repay the balance. If not, Fernpay collects the money from the theatre or records a loss. If the theatre wins the dispute, another posting moves the money back.</details>

10. The bank call for payout `po3` times out. Why can't the theatre withdraw the same $18.83 again? When can Fernpay undo the payout?
<details><summary>Answer</summary>Before the call, <code>po3:start</code> moved $18.83 from <code>m9:available</code> to <code>payouts in transit</code>. Another payout can only use what's still available. If the bank confirms the payout, post <code>po3:done</code>. Post <code>po3:undo</code> only if the bank confirms that it rejected the payout, or Fernpay can prove that it never sent it. A timeout isn't proof. Both postings close <code>po3:start</code>, so only one can be saved. If the payout is confirmed and returned later, use <code>po3:returned</code>.</details>

11. Provider A's report and the bank deposit are both $97.50, but the report includes an unknown $20.00 payment. Is it reconciled? What does Fernpay post?
<details><summary>Answer</summary>The report matches the deposit, but one of its lines doesn't match an operation. Fernpay debits <code>bank</code> $97.50 and <code>costs</code> $2.50. It credits <code>A-receivable</code> $80.00 for the two known payments, and <code>unmatched money</code> $20.00. The unknown payment needs a case. It could be a duplicate, a payment made outside Fernpay, or a wrong reference. Fernpay shouldn't treat the $20.00 as revenue or give it to a merchant until it knows why it arrived.</details>

12. Alice is on L3 and Bob is on L6. `t17` was debited, but L6 doesn't answer. Why can't L3 undo it after a timeout? What must L6 save if Bob's wallet is blocked?
<details><summary>Answer</summary>L6 may have already credited Bob, with only its reply lost. If L3 undid the debit, Alice and Bob would both have the $30.00. Both shards would still balance, but the in-flight total would be −$30.00. L3 keeps sending the same message until it gets the saved result. If L6 rejects the transfer, it saves that under the transfer's credit key. If another copy of the message arrives after Bob's wallet is unblocked, L6 returns the same rejection. L3 can then safely give the money back.</details>

13. Every capture updates `A-receivable` and `fees`. At peak, each shard gets 145 captures a second, and a transaction holds each lock for 20 ms. What breaks, and how do you fix it?
<details><summary>Answer</summary>One locked row can handle 1,000 / 20 = 50 postings a second. With 145 captures a second, requests wait longer and longer, whichever merchant they're for. No request checks either balance, so neither account needs a balance row. Captures only add entries. The balance is the last closing balance plus later entries. A merchant's pending money works the same way. Its available balance still needs a locked row, because requests spend from it.</details>

14. A release job remembers the last id it used, and a merchant is missing $28.83. What happened, and how do you fix it?
<details><summary>Answer</summary>Row 501 got its id before 502, but committed after it. The job read 502 first and saved 502 as its last id. Later runs only looked for ids above 502, so they never read 501. Each row should have a <code>released_by</code> value instead. Fill in the empty values and make the release posting in one transaction. If a row commits late, the next run finds it. If two jobs run together, the row lock and the second <code>released_by</code> check mean only one can use each row.</details>

15. Monday must close while postings continue. Why can't you use the clock and add up Monday's entries after midnight?
<details><summary>Answer</summary>A posting can be dated Monday before midnight and commit after the total is calculated. Monday's total would then change. Instead, each posting takes a shared lock before it reads the open day. The close takes the exclusive lock, which waits for those postings to commit or roll back. It then opens Tuesday and commits. Later postings read Tuesday. These steps need Read Committed and separate statements, so a posting that waited can see the new day.</details>

16. A deploy charged 100,000 payments 3.9% instead of 2.9%. How do you fix the ledger?
<details><summary>Answer</summary>Turn off the template version, and use it to find the affected postings. Calculate and save each correction, and have someone else approve the list and total. Post each correction on the current day with a permanent key, such as <code>fix-88/capture-21</code>. For a $30.00 payment, it debits <code>fees</code> $0.30 and credits <code>m9:available</code> $0.30. Link each one to the case and the original posting, compare the results with the approved list, and tell the merchants. Don't edit the original entries. Keys let the job restart safely.</details>

17. Alice sends $30.00, and Chloe gets €27.60. Which entries do you make, and why can't you balance dollars against euros?
<details><summary>Answer</summary>In dollars, debit <code>wallet:alice</code> 30.00 and credit <code>conversion:USD</code> 30.00. In euros, debit <code>conversion:EUR</code> 27.60 and credit <code>wallet:chloe</code> 27.60. Save all four entries in one posting, with the quote's id. A mix of dollars and euros only balances at one exchange rate, which changes over time. If each currency balances separately, anyone can check the posting later without knowing the rate. The conversion accounts show the currency Fernpay needs to buy or sell.</details>

18. East fails, and Alice's old $100.00 balance is still on a screen. Can Alice use it to make a payment? Which work can continue?
<details><summary>Answer</summary>No. A payment needs the locked balance row and a commit stored in three copies. East only has two, so its old leader can't confirm a payment. Central and west can elect a leader with every confirmed posting. Until then, new transfers, payments, captures and refunds fail or time out, and clients try them again with the same keys. People can read balances if their age is shown, but a payment can't use those balances. Unconfirmed payouts stay in transit. Workers use each operation's saved request, key and endpoint when they continue.</details>

19. A bug resends a `capture-7` event from 100 days ago. Its posting key was deleted after 90 days. How do you prevent a second posting?
<details><summary>Answer</summary>The ledger rejects automatic postings for events that are more than 60 days old, and opens a case. Someone checks the archive before allowing a posting. The 60-day limit is shorter than the 90 days that keys stay online, which leaves time for delayed messages. <code>occurred_at</code> must be copied from the original event. If a retry replaced it with the current time, the ledger would accept the old event. A start posting also stays online until it's closed. The two are deleted together.</details>

20. Traffic grows ten times. What breaks first?
<details><summary>Answer</summary>It depends on how the traffic grows. Ten times as many payments, spread over many accounts, means 100,000 postings a second at peak. That needs at least 100 shards, about 1.7 TB of new data a day per copy, and more provider capacity. At the same error rates, it also means 21,000 cases a day, or about 250 people. If most of the growth is in one account, its row lock becomes the limit first. Use a pending account for money it receives and batches for money it sends. Check provider limits and the busiest accounts before adding shards.</details>

### Mistakes that cost points

- Updating two balances without a ledger posting that links them.
- Checking a cached balance, or reading it before locking the row.
- Calling a provider inside a database transaction.
- Treating a timeout or an empty lookup as a failure.
- Using a new key for a retry, or using the same key after the provider may have forgotten it.
- Switching providers after a call that might have captured the money.
- Using one status for captures, refunds and disputes.
- Refunding money without reserving it on the payment first.
- Sending a payout before taking the money out of the customer's balance.
- Declining to record a dispute because the merchant has no money.
- Undoing a transfer between shards because of a timeout.
- Locking a balance row for an account that no request checks.
- Using the last id read to find new rows.
- Closing a day without waiting for its postings to commit.
- Editing old entries, or posting an unexplained difference to make the totals match.
- Assuming that balanced postings mean the books are right.

---

## 29. Quick reference

The 90-second answer: a ledger records every movement of money as a posting. Its debits and credits match in each currency, and it's never changed. A transfer claims its key and locks the balances. Then it checks the money that's available, adds the entries, and saves the result in the same transaction. Each step of a card payment is an operation, saved before the provider is called. It uses the same key on every try. A timeout stays pending until a reply, lookup, webhook or settlement report shows what happened, and one function saves the final result. Money is moved to an in-transit account before it's sent out. Requests check balances, but facts are always recorded. Between shards, the payer's shard makes the debit. The payee's shard saves either a credit or a rejection, and the debit is undone only after a rejection. Accounts that no request checks don't have a locked balance row. Each day is closed with a lock, and the ledger is compared with operations, provider reports and bank statements. Every difference becomes a case. A commit needs copies in two regions, so losing one region doesn't lose confirmed payments.

| Item | Value |
| --- | --- |
| Traffic | 40M card payments and 60M transfers a day; 5,800 a second at peak |
| Ledger | 173M postings and 386M entries a day; 10,000 postings a second at peak |
| Shards | 16, with a planning limit of 1,000 postings/s each |
| Storage | 168 GB a day per copy; 15 TB per copy for 90 days, or 75 TB for five |
| Card payment records | kept for 18 months; 324 TB for five copies |
| Busy row | 20 ms per lock = 50 postings/s; up to 5,000/s with groups of 100 |
| Provider keys | resend until 23:55 if the provider keeps keys for 24 hours; otherwise, follow its rules |
| Unknown authorizations | about 14,000 after a 10-second outage at provider A; about 70 seconds to check at 200/s |
| Posting keys | kept for 90 days; events older than 60 days go to a person |
| Reconciliation | 42M lines a day, 42,000 mismatches and 2,100 manual cases |
| Copies | two in east, two in central and one in west; three needed to commit |
| Commit time | about 15 ms, or 35 ms after east fails |
| Ledger engine | for 1M transfers/s: 2M postings/s on 32 partitions, or 62,500/s each |

The order to present in 45 minutes:

1. Ask who holds the money, whether payments leave your system, whether capture is separate, and how busy the busiest account is.
2. Show the posting for a transfer and for a card capture. Say which accounts need balance checks.
3. Draw the payments service, the ledger, the providers and reconciliation.
4. Follow a transfer with a retry, then a card capture with a lost reply.
5. Cover refunds, payouts and in-transit accounts, then transfers between shards.
6. Finish with busy accounts, regions, reconciliation, cost and the migration plan.

---

## 30. Related notes and references

- [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md): client keys, request hashes and saved results.
- [Idempotency Across External Effects](../06-consistency/06-idempotency-for-external-effects.md): recovering one provider call, using the same `auth-7` and `capture-7`.
- [Transaction Isolation and MVCC](../06-consistency/01-transaction-isolation-and-mvcc.md) and [Concurrency Control](../06-consistency/02-concurrency-control.md): Read Committed, row locks and deadlocks.
- [Distributed Transactions](../06-consistency/03-distributed-transactions.md): two-phase commit, sagas and the outbox.
- [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md) and [Multi-Region and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md): elections, old leaders and region failures.
- [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md): busy keys and moving data.
- [Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md): CDC and repeated events.
- [Worked Key Designs](../03-data-modeling/04-worked-key-designs.md): a smaller schema for a payment and its ledger entries.
- [Scarce-Resource Reservation](07-scarce-resource-reservation.md): seat hold `h7` and what happens when a payment arrives late.
- Stripe: [idempotent requests](https://docs.stripe.com/api/idempotent_requests), [low-level errors](https://docs.stripe.com/error-low-level), [authorization and capture](https://docs.stripe.com/payments/place-a-hold-on-a-payment-method), [webhooks](https://docs.stripe.com/webhooks), [refunds](https://docs.stripe.com/refunds), [disputes](https://docs.stripe.com/disputes/how-disputes-work) and [currencies](https://docs.stripe.com/currencies).
- Adyen, [API idempotency](https://docs.adyen.com/development-resources/api-idempotency/): how long keys last, and regional endpoints.
- PostgreSQL 18: [isolation levels](https://www.postgresql.org/docs/18/transaction-iso.html), [locks](https://www.postgresql.org/docs/18/explicit-locking.html), [sequences](https://www.postgresql.org/docs/18/functions-sequence.html), [partitioning](https://www.postgresql.org/docs/18/ddl-partitioning.html) and [synchronous replication](https://www.postgresql.org/docs/18/warm-standby.html#SYNCHRONOUS-REPLICATION).
- Stripe, [Ledger: Stripe's system for tracking and validating money movement](https://stripe.dev/blog/ledger-stripe-system-for-tracking-and-validating-money-movement) (2024).
- Square, [Books, an immutable double-entry accounting database service](https://developer.squareup.com/blog/books-an-immutable-double-entry-accounting-database-service/) (2019).
- TigerBeetle: [financial accounting](https://docs.tigerbeetle.com/coding/financial-accounting/), [two-phase transfers](https://docs.tigerbeetle.com/coding/two-phase-transfers/) and [currency exchange](https://docs.tigerbeetle.com/coding/recipes/currency-exchange/).
- Modern Treasury, [How to Scale a Ledger, Part V](https://www.moderntreasury.com/journal/how-to-scale-a-ledger-part-v): immutable entries, and balancing each currency separately.
- Airbnb, [Avoiding Double Payments in a Distributed Payments System](https://medium.com/airbnb-engineering/avoiding-double-payments-in-a-distributed-payments-system-2981f6b070bb) (2019).
- Uber, [How LedgerStore Supports Trillions of Indexes](https://www.uber.com/us/en/blog/how-ledgerstore-supports-trillions-of-indexes/) (2024).
- Nacha, [unauthorized return reasons](https://www.nacha.org/rules/differentiating-unauthorized-return-reasons), and the PCI Security Standards Council on [storing card security codes](https://www.pcisecuritystandards.org/faqs/1533/).
