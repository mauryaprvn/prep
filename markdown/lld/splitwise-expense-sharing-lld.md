# Splitwise / Expense Sharing LLD

## Interview Positioning

Splitwise looks like a CRUD app — "add an expense, show who owes whom" — and
that framing is a trap. A staff-level interviewer is probing five orthogonal
axes, and a shallow answer fails on every one of them:

- **Money is not a `float`.** The moment you write `amount / n` as a
  floating-point division you have lost cents and broken the invariant that
  every expense's splits sum *exactly* to the expense total. The right model is
  integer minor units plus a deterministic remainder-distribution rule. This is
  the single fastest way to separate a candidate who has shipped a payments
  system from one who has not.
- **Balances are a derived projection, not a stored truth.** The source of
  truth is an append-only log of immutable **expenses** and **settlements**.
  "Who owes whom" is a fold over that log. Candidates who put a mutable
  `balance` field on `User` and increment it in place cannot answer "show me the
  history", "undo expense #42", or "why is this number wrong?".
- **Splitting is a Strategy, validated against the total.** Equal, exact,
  percentage, and share-based splits are four implementations of one interface,
  and each must satisfy the same contract: *the shares sum to the expense
  amount, to the cent.* The interviewer will hand you a `33.33 / 33.33 / 33.34`
  case to see if you know who eats the extra penny.
- **Debt simplification is a graph problem with an NP-hard core.** Reducing
  "everyone pays everyone" to the fewest transactions is the *minimum
  transactions to settle debt* problem (LeetCode 465, Optimal Account
  Balancing) — it is NP-hard. Splitwise ships a **greedy net-balance
  heuristic** that guarantees at most `n-1` transactions but not the true
  minimum. Knowing the difference, and why Splitwise chose the heuristic, is the
  staff signal.
- **Concurrency is a lost-update problem on a shared edge.** Two roommates
  adding expenses to the same group at the same time both touch the
  `(Alice, Bob)` balance. Naive read-modify-write loses one. The fix is to make
  the balance pair the unit of serialization, with a canonical edge ordering to
  avoid deadlock.

The shallow answer stores `float balance` on `User`, splits with `/`, settles
pairwise, and mutates balances under a global lock. The rigorous answer models
expenses as immutable commands, derives balances as a fold, splits in integer
cents with largest-remainder, simplifies debt with a documented heuristic, and
serializes writes per balance-edge.

> **The one-sentence framing:** *the expense log is the source of truth, the
> pairwise balance map is a materialized view kept consistent by the write
> path, and debt simplification is a separate read-side projection that never
> mutates the ledger.*

---

## What Are We Designing?

An in-process expense-sharing engine that supports:

- **Users** and **groups** (roommates, trips, households).
- Adding **expenses** with a payer (or multiple payers), an amount, and a split
  across participants.
- Four **split strategies**: equal, exact amounts, percentages, and shares
  (e.g. "Alice 2 shares, Bob 1 share").
- A **balance ledger**: the net amount any two users owe each other, queryable
  in O(1), and a per-user net balance.
- **Settlements** (partial or full) that record a real payment from one user to
  another and reduce the balance.
- **Debt simplification** ("simplify debts"): given a group's balances, produce
  a minimal-ish set of transactions that settles everyone.
- **Multi-currency** expenses (each expense carries its own currency; balances
  are kept per currency).
- **Notifications** on expense add, settle, and reminders, via pluggable
  channels.

Not in scope: the HLD concerns — database sharding, the mobile sync protocol,
push-notification infrastructure at scale, payment-gateway integration
(Stripe/UPI wire formats), auth, and multi-region replication. Those belong in
`markdown/system-design/`. This note is about the in-process domain model,
the money math, the split/settle algorithms, and the concurrency ownership.

---

## Clarifying Questions

| Question | What it changes |
|---|---|
| Single process or distributed service? | Single process means in-memory repositories and `sync` primitives suffice. Distributed adds row-versioning and a transactional outbox for the ledger projection. |
| Is the smallest unit a cent, or do we need sub-cent precision (FX, crypto)? | Cents → `int64` minor units. Sub-cent → a scaled integer (e.g. micros) or `big.Rat`. The *type of the money primitive* pivots on this. |
| Must split shares sum *exactly* to the total, or is a rounding tolerance allowed? | Exact → we need a deterministic remainder-distribution rule (largest-remainder). Tolerance → we can drop the residual cent, which silently corrupts the ledger over time. |
| Are balances pairwise (Alice owes Bob $5) or netted per user (Alice is −$5 overall)? | Pairwise preserves "who you owe" detail and matches the Splitwise UI. Netted loses the edge identity but is what the simplification algorithm consumes. We keep **both**: pairwise as the view, netted as a derived input to simplification. |
| Can an expense have multiple payers? | Single payer → `payerID` is one field. Multiple payers → `paidBy map[UserID]Money`, and the split must reconcile *paid* against *owed*. We support multiple payers. |
| Is "simplify debts" allowed to introduce a payment between two people who never transacted? | Yes — that is the entire point of simplification (A→C directly instead of A→B→C). The interviewer wants to confirm you understand this changes *who* pays whom, not just *how much*. |
| Do we need the *true minimum* number of settle transactions, or is "good enough" fine? | True minimum is NP-hard (LeetCode 465). We use a greedy heuristic (≤ n−1 txns). An exact bitmask-DP solver is offered as an extension for small groups. |
| Are expenses ever edited or deleted? | Yes. Because the ledger is a fold over immutable events, an edit is a *reversing event + a new event*, never an in-place mutation. This keeps history auditable. |
| Multi-currency: do we convert at expense time or settle time? | We store each expense in its own currency and keep balances **per currency**. Conversion is a read-side concern with a pluggable FX rate, never baked into the stored balance. |
| Notifications synchronous or async? | Async via an outbox so a slow push channel never blocks the expense-add commit. |

**Assumptions for this design:** single process; money is `int64` minor units
(cents) with an explicit currency; splits must sum exactly to the total via
largest-remainder; balances are kept **pairwise per currency** and netted on
demand for simplification; multiple payers are supported; expenses are
immutable (edits are reversing events); debt simplification uses a greedy
heuristic with an exact solver as an extension; notifications are dispatched
asynchronously via an outbox.

---

## How We Derive the Entities

Start from the problem-domain nouns and filter aggressively. The filter step is
where staff-level modeling shows: collapsing "cent" into a `Money` value type,
or recognizing that "balance" is a *derived* edge and not an entity with a
lifecycle, signals that we model intent rather than surface vocabulary.

**Step 1 — Nouns from the problem statement:**

> user, friend, group, expense, amount, payer, participant, split, equal split,
> percentage, share, exact amount, balance, debt, settlement, payment, currency,
> transaction, notification, reminder, simplify, who-owes-whom, ledger, history.

**Step 2 — Filter the nouns.**

| Noun | Keep? | Reason |
|---|---:|---|
| User | Yes | Identity: id, name, email, preferred currency. Has no mutable balance field. |
| Friend | Collapsed | A friendship is just an edge in the balance graph between two `User`s. Not an entity. |
| Group | Yes (aggregate root) | Owns its member set and its expense log. The transaction/serialization boundary. |
| Expense | Yes (immutable event) | The atomic fact: who paid, how much, in what currency, split how. Append-only. |
| Amount | Collapsed into `Money` | A scalar with a currency. Modeled as an immutable value type, never a bare number. |
| Payer / participant | Collapsed into `Expense` fields | `paidBy map[UserID]Money` and `splits []Split`. Roles of `User`, not entities. |
| Split | Yes (value type) | A `(UserID, owedAmount)` pair — the *result* of applying a strategy. |
| Equal / percent / exact / share split | Strategy implementations | `SplitStrategy` interface; each is a pluggable computation, not a stored entity. |
| Balance / debt / who-owes-whom | Derived edge | A `(from, to, currency) -> Money` projection folded from the log. Materialized as a view, not an aggregate. |
| Settlement | Yes (immutable event) | A real payment that reduces a balance. Lives in the same log as expenses. |
| Payment / transaction | Collapsed | The *output* of simplification or the content of a settlement. A `(from, to, amount)` value. |
| Currency | Value (part of `Money`) | An ISO-4217 code plus minor-unit exponent. |
| Notification / reminder | Yes | An outbound event with a channel; reminders are notifications with a future `NotBefore`. |
| Simplify | Operation | A read-side algorithm (`DebtSimplifier`), not an entity. |
| Ledger / history | Collapsed into the log | The ordered list of immutable events owned by the group. |

**Step 3 — One responsibility per surviving entity:**

```text
ExpenseService    -> orchestrate add-expense / settle / simplify; the write entry point
GroupRepository   -> persist groups and their event logs by id
UserRepository    -> persist users and currency preferences
BalanceLedger     -> materialized pairwise balances; the only mutable view, updated on the write path
SplitStrategy     -> compute []Split from (amount, participants, params); validate sum == total
DebtSimplifier    -> read-side: net the balances, emit a minimal-ish transaction set
NotificationBus   -> deliver expense/settle/reminder events via channels, async, with retry
Clock             -> single source of "now"; injectable for tests
Group             -> aggregate: members, append-only []Event (Expense | Settlement)
Expense           -> immutable: id, paidBy, splits, currency, createdAt
Settlement        -> immutable: id, from, to, amount, currency, createdAt
Money             -> immutable: (minorUnits int64, currency Currency); all arithmetic lives here
Split             -> immutable: (userID, owed Money)
User              -> identity: id, name, email, preferredCurrency
```

---

## Design Patterns Used (and Why)

| Pattern | Where | Why it fits |
|---|---|---|
| **Strategy** | `SplitStrategy` (Equal / Exact / Percent / Share) | "How is this expense divided?" has four valid policies. Each is swapped in without touching `ExpenseService`. The strategy also owns *validation* — equal can't fail, but percent must sum to 100 and exact must sum to the total. |
| **Command** | `Expense`, `Settlement` as immutable events | Each mutation is reified as an immutable, idempotent (by id) command appended to the group log. This is what makes the ledger auditable and lets us derive balances as a fold. Prevents the in-place-mutation hazard. |
| **Repository** | `GroupRepository`, `UserRepository` | Hides storage. Tests wire in-memory fakes; production swaps a SQL store with optimistic CAS on the group version. |
| **Observer** | `NotificationBus` | Multiple channels (push, email, in-app) react to the same `LedgerEvent`. The publisher doesn't know how many subscribers exist, and a slow channel can't block the commit. |
| **Memento / Event Sourcing (lite)** | `Group.events` + `BalanceLedger` projection | The event log is the source of truth; the ledger is a replayable projection. An expense edit becomes a *reversing event*, never a mutation — undo and audit fall out for free. |
| **Factory** | `SplitStrategy.Apply(...) []Split` | Given raw params, produce validated `Split` values. Keeps the cent-distribution logic in one place. |
| **Optimistic Concurrency (pattern)** | `Group.version`, CAS on save | Two concurrent expense adds to the same group are detected at write time without holding a lock across the user's think time. |

### SOLID in This Design

- **SRP.** Each type changes for exactly one reason. `Money` changes only when
  the money representation changes (e.g. sub-cent precision). `SplitStrategy`
  implementations change only when a split *rule* changes. `BalanceLedger`
  changes only when the projection shape changes. `DebtSimplifier` changes only
  when the settle heuristic changes. Crucially, adding a split type never
  touches the ledger, and changing the ledger never touches simplification.
- **OCP.** A new split type (e.g. "split by adjustment/itemized") is one new
  struct implementing `SplitStrategy`, registered at construction. Zero changes
  to `ExpenseService`, `Group`, or `BalanceLedger`. Same for a new notification
  channel or a new simplification algorithm (greedy → exact DP).
- **LSP.** Every `SplitStrategy.Apply` must satisfy: *(1) the returned splits
  sum **exactly** to the input amount in minor units; (2) every participant
  appears exactly once; (3) no split is negative.* Any implementation that
  violates the sum contract corrupts the ledger — so the contract is enforced
  by `ExpenseService` after every `Apply`, defending against a bad strategy.
- **ISP.** `GroupRepository` is split into `GroupReader` (`Find`, `FindByUser`)
  and `GroupWriter` (`Save`). `DebtSimplifier` and balance queries take only the
  reader; the write path takes the writer. The query side cannot accidentally
  call `Save`. `SplitStrategy` is deliberately minimal (one method) so it never
  grows toward "and also notify" or "and also persist".
- **DIP.** `ExpenseService` never constructs a clock, repository, strategy, or
  channel. All are injected via interfaces at the composition root, which is the
  single place that picks concrete implementations.

---

## Core Types

### Primitives and Enums

```go
type (
    UserID       string
    GroupID      string
    ExpenseID    string
    SettlementID string
    EventID      string // idempotency key for log append
)

// Currency is an ISO-4217 code plus the number of minor-unit digits.
// USD -> ("USD", 2), JPY -> ("JPY", 0), BHD -> ("BHD", 3).
type Currency struct {
    Code  string
    Scale uint8 // digits after the decimal point
}

type SplitKind uint8

const (
    SplitEqual SplitKind = iota
    SplitExact
    SplitPercent
    SplitShare
)

type EventKind uint8

const (
    EventExpenseAdded EventKind = iota
    EventExpenseReversed // the "edit/delete" mechanism — never mutate in place
    EventSettled
)
```

### Value Types (immutable)

```go
// Money is the cornerstone value type. All arithmetic that touches currency
// lives here so rounding and overflow are handled in exactly one place.
// minorUnits is the amount in the currency's smallest unit (cents for USD).
// NEVER a float anywhere in the system.
type Money struct {
    minorUnits int64
    currency   Currency
}

func (m Money) Add(o Money) (Money, error) {
    if m.currency != o.currency {
        return Money{}, ErrCurrencyMismatch
    }
    return Money{m.minorUnits + o.minorUnits, m.currency}, nil
}

func (m Money) Neg() Money { return Money{-m.minorUnits, m.currency} }
func (m Money) IsZero() bool { return m.minorUnits == 0 }

// Split is the result of applying a strategy: what one participant owes.
type Split struct {
    UserID UserID
    Owed   Money // always >= 0; sums across an expense == expense total
}

// Expense is an immutable event. paidBy supports multiple payers; the sum of
// paidBy equals the sum of splits equals the expense amount.
type Expense struct {
    ID        ExpenseID
    GroupID   GroupID
    Desc      string
    Currency  Currency
    PaidBy    map[UserID]Money // who fronted the cash, and how much
    Splits    []Split          // who owes what
    CreatedAt time.Time
    CreatedBy UserID
}

// Settlement is an immutable event: a real payment that reduces a balance.
type Settlement struct {
    ID        SettlementID
    GroupID   GroupID
    From      UserID
    To        UserID
    Amount    Money
    CreatedAt time.Time
}

// Transaction is the OUTPUT of debt simplification — a proposed payment.
// It is not stored; it becomes a Settlement only when the user confirms it.
type Transaction struct {
    From   UserID
    To     UserID
    Amount Money
}
```

### Interfaces

```go
// Clock is the sole source of "now". Production wires a wall clock; tests
// wire a deterministic fake.
type Clock interface {
    Now() time.Time
}

// SplitStrategy computes the per-participant splits for an expense.
// Implemented by EqualSplit/ExactSplit/PercentSplit/ShareSplit; called only by
// ExpenseService. Contract: returned splits sum EXACTLY to `amount`.
type SplitStrategy interface {
    Kind() SplitKind
    // Apply distributes `amount` across `params` and MUST return splits whose
    // Owed sums to amount to the minor unit. Returns ErrSplitMismatch otherwise.
    Apply(amount Money, params SplitParams) ([]Split, error)
}

// GroupReader is the read side of the group repository.
// Used by balance queries and DebtSimplifier; never by the write path.
type GroupReader interface {
    Find(id GroupID) (*Group, error)
    FindByUser(uid UserID) ([]*Group, error)
}

// GroupWriter is the write side. Save is a CAS on (id, version).
type GroupWriter interface {
    Save(g *Group) error // returns ErrStaleVersion on CAS miss
}

// BalanceLedger is the materialized pairwise-balance view. It is the only
// mutable projection and is advanced ONLY by Apply, on the write path.
type BalanceLedger interface {
    // Apply folds one event into the pairwise balances. Idempotent on EventID.
    Apply(evt LedgerEvent)
    // Balance returns what `from` owes `to` in `cur` (negative => to owes from).
    Balance(from, to UserID, cur Currency) Money
    // NetBalances returns each user's net position in `cur` for a group.
    NetBalances(g GroupID, cur Currency) map[UserID]Money
}

// DebtSimplifier turns a group's net balances into a transaction set.
// Strategy interface: greedy heuristic or exact bitmask-DP solver.
type DebtSimplifier interface {
    Simplify(net map[UserID]Money) []Transaction
}

// NotificationChannel is the boundary to one delivery transport.
// Implementations must be idempotent on the event id and distinguish
// retryable transport errors from permanent ones.
type NotificationChannel interface {
    Name() string
    Deliver(evt LedgerEvent) error // ErrTransient or ErrPermanent
}
```

---

## Entity and Communication Diagram

```mermaid
classDiagram
    %% ── Interfaces ─
    class Clock {
        <<interface>>
        +Now() time.Time
    }
    class SplitStrategy {
        <<interface>>
        +Kind() SplitKind
        +Apply(amount Money, params SplitParams) []Split
    }
    class GroupReader {
        <<interface>>
        +Find(id GroupID) Group
        +FindByUser(uid UserID) []Group
    }
    class GroupWriter {
        <<interface>>
        +Save(g Group) error
    }
    class BalanceLedger {
        <<interface>>
        +Apply(evt LedgerEvent) void
        +Balance(from UserID, to UserID, cur Currency) Money
        +NetBalances(g GroupID, cur Currency) map~UserID,Money~
    }
    class DebtSimplifier {
        <<interface>>
        +Simplify(net map~UserID,Money~) []Transaction
    }
    class NotificationChannel {
        <<interface>>
        +Name() string
        +Deliver(evt LedgerEvent) error
    }

    %% ── Concrete classes ─
    class ExpenseService {
        -reader GroupReader
        -writer GroupWriter
        -ledger BalanceLedger
        -strategies map~SplitKind,SplitStrategy~
        -bus NotificationBus
        -clock Clock
        +AddExpense(cmd AddExpenseCommand) (ExpenseID, error)
        +Settle(cmd SettleCommand) (SettlementID, error)
        +Simplify(g GroupID, cur Currency) []Transaction
        +Balance(from UserID, to UserID, cur Currency) Money
    }
    class EqualSplit {
        +Kind() SplitKind
        +Apply(amount Money, params SplitParams) []Split
    }
    class ExactSplit {
        +Kind() SplitKind
        +Apply(amount Money, params SplitParams) []Split
    }
    class PercentSplit {
        +Kind() SplitKind
        +Apply(amount Money, params SplitParams) []Split
    }
    class ShareSplit {
        +Kind() SplitKind
        +Apply(amount Money, params SplitParams) []Split
    }
    class GreedySimplifier {
        +Simplify(net map~UserID,Money~) []Transaction
    }
    class ExactDPSimplifier {
        +Simplify(net map~UserID,Money~) []Transaction
    }
    class PairwiseLedger {
        -mu sync.RWMutex
        -bal map~edgeKey,Money~
        -seen map~EventID,bool~
        +Apply(evt LedgerEvent) void
        +Balance(from UserID, to UserID, cur Currency) Money
        +NetBalances(g GroupID, cur Currency) map~UserID,Money~
    }
    class NotificationBus {
        -outbox chan~LedgerEvent~
        -channels []NotificationChannel
        +Publish(evt LedgerEvent) void
        -worker() void
    }
    class InMemoryGroupRepo {
        -mu sync.RWMutex
        -byID map~GroupID,Group~
        +Find(id GroupID) Group
        +Save(g Group) error
    }

    %% ── Value / immutable types ─
    class Group {
        +ID GroupID
        +Members []UserID
        +Events []LedgerEvent
        +Version uint64
    }
    class Expense {
        +ID ExpenseID
        +GroupID GroupID
        +Currency Currency
        +PaidBy map~UserID,Money~
        +Splits []Split
        +CreatedAt time.Time
    }
    class Settlement {
        +ID SettlementID
        +From UserID
        +To UserID
        +Amount Money
    }
    class Money {
        -minorUnits int64
        +currency Currency
        +Add(o Money) Money
        +Neg() Money
        +IsZero() bool
    }
    class Split {
        +UserID UserID
        +Owed Money
    }
    class Transaction {
        +From UserID
        +To UserID
        +Amount Money
    }
    class User {
        +ID UserID
        +Email string
        +PreferredCurrency Currency
    }

    %% ── Realizations ─
    EqualSplit ..|> SplitStrategy
    ExactSplit ..|> SplitStrategy
    PercentSplit ..|> SplitStrategy
    ShareSplit ..|> SplitStrategy
    GreedySimplifier ..|> DebtSimplifier
    ExactDPSimplifier ..|> DebtSimplifier
    PairwiseLedger ..|> BalanceLedger
    InMemoryGroupRepo ..|> GroupReader
    InMemoryGroupRepo ..|> GroupWriter

    %% ── Aggregations / dependencies ─
    ExpenseService o-- "1" GroupReader
    ExpenseService o-- "1" GroupWriter
    ExpenseService o-- "1" BalanceLedger
    ExpenseService o-- "*" SplitStrategy
    ExpenseService o-- "1" NotificationBus
    ExpenseService o-- "1" Clock
    ExpenseService ..> DebtSimplifier
    NotificationBus o-- "*" NotificationChannel
    Group *-- "*" Expense
    Group *-- "*" Settlement
    Expense *-- "*" Split
    Expense *-- "1" Money
    Split *-- "1" Money
    ExpenseService ..> Transaction
```

---

## Conceptual Foundations Needed Before Behavior

### What Is "Money as Integer Minor Units" and Why It Matters

This is the single most important modeling decision and the most common
failure. `float64` cannot represent `0.1 + 0.2` exactly — it yields
`0.30000000000000004`. Run that through ten thousand expenses and the ledger
drifts. Worse, the **sum invariant** breaks: a $10 bill split three ways is
`3.333…` each, and three of those do not add back to `10.00`.

Three properties are load-bearing:

1. **Store `int64` minor units, never a float.** `$12.34` is the integer
   `1234`. Each currency carries its `Scale` (USD=2, JPY=0, BHD=3) so the
   presentation layer knows where to put the decimal point. All arithmetic is
   integer arithmetic — associative, exact, and overflow-checkable.
2. **A `Money` is `(amount, currency)` and arithmetic across currencies is a
   typed error.** You cannot add USD to JPY; `Money.Add` returns
   `ErrCurrencyMismatch`. This is why balances are kept *per currency*.
3. **Division must conserve the total.** `1000 / 3` is not "333 each". It is
   "334, 333, 333" — the floor for everyone, then the remainder distributed one
   minor unit at a time. The rule used below is **largest-remainder** (the same
   method used by US payroll and stock-dividend distribution), which is
   deterministic and order-stable.

### What Is a Derived Balance Ledger (Event Sourcing, Lite)

The naive model puts a mutable `balance` field on `User` and does
`alice.balance -= 5; bob.balance += 5`. This cannot answer "show history", makes
"undo expense #42" impossible without compensating math, and is the source of
every "my balance is wrong" bug.

Instead:

- The **source of truth** is `Group.events` — an append-only, ordered list of
  immutable `Expense` and `Settlement` events.
- The **pairwise balance** is a *projection*: `balance(from,to,cur)` is a fold
  over the log. We **materialize** it in `PairwiseLedger` for O(1) reads, and
  advance it on the write path with `ledger.Apply(evt)`.
- An **edit or delete** is not a mutation. It is an `EventExpenseReversed`
  (negate the original splits and payers) followed, for an edit, by a fresh
  `EventExpenseAdded`. History stays complete; the projection self-corrects.

The materialized view must be derivable by replaying the log from scratch — that
is the consistency invariant. If `Apply`-on-write and replay-from-zero ever
disagree, the projection has a bug.

### What Is the Net-Balance Graph (Foundation for Simplification)

"Who owes whom" is a directed weighted graph: an edge `A →$5→ B` means A owes B
$5. With `n` people transacting freely you can have up to `O(n²)` edges. Two
observations collapse it:

1. **Only the *net* per person matters for settling up.** Sum every user's
   incoming minus outgoing: each person becomes a single number — a **creditor**
   (positive, is owed) or a **debtor** (negative, owes). The individual edges are
   irrelevant to the question "what is the fewest payments to get everyone to
   zero?".
2. **The sum of all net balances is always zero** (every cent paid was owed by
   someone). So creditors and debtors always balance, and the settle problem is:
   *match debtors to creditors with the fewest edges.*

This reframing is what makes both the greedy heuristic and the exact DP
possible. It is also why simplification is a **read-side** operation: it consumes
the netted projection and proposes `Transaction`s, but never writes to the log
until a user confirms one as a `Settlement`.

---

## External Boundaries to the System

Every boundary is an interface so tests can substitute deterministic fakes.

| Boundary | Interface | Production impl | Test impl |
|---|---|---|---|
| Wall clock | `Clock` | `realClock` (`time.Now()`) | `fakeClock` (advances on demand) |
| Storage | `GroupReader/Writer` | `SQLGroupRepo` (CAS on version) | `InMemoryGroupRepo` |
| Delivery | `NotificationChannel` | `PushChannel`, `EmailChannel` | `RecordingChannel` (captures to a slice) |
| FX rates (extension) | `RateProvider` | `LiveRateProvider` | `FixedRateProvider` |

Reminders ("you owe Bob $20") are notifications with a future `NotBefore`. They
live in the bus's delay queue and fire when `Clock.Now() >= NotBefore`. In
tests, the fake clock's `Advance(d)` drains all due reminders deterministically.

---

## Core State Machine: Expense and Settlement Lifecycle

An individual **expense** has a deliberately tiny lifecycle — that is the point
of immutability. The interesting state lives in the *group ledger*, not the
event.

```mermaid
stateDiagram-v2
    [*] --> Validating: AddExpense(cmd)
    Validating --> [*]: [split sum != amount]\n/ return ErrSplitMismatch
    Validating --> Committed: [valid]\n/ append event + ledger.Apply + publish
    Committed --> Reversed: ReverseExpense(id)\n/ append reversing event + ledger.Apply
    Reversed --> [*]
    Committed --> [*]: (terminal; immutable)
```

```mermaid
stateDiagram-v2
    [*] --> Proposed: Simplify(group, cur)
    Proposed --> Confirmed: user accepts Transaction\n/ Settle(from,to,amount)
    Proposed --> [*]: user ignores (no state written)
    Confirmed --> Recorded: append Settlement + ledger.Apply + publish
    Recorded --> [*]
```

Key invariants on these machines:

- **`Validating` is transient and in-memory.** An expense whose splits do not
  sum to the amount is rejected before any append — it never reaches the log.
  The sum check is the LSP guard that protects the ledger from a buggy strategy.
- **`Committed` is terminal and immutable.** There is no edit edge. Correction
  flows through `Reversed` (a negating event) plus a new add. This is what makes
  the log auditable and the projection rebuildable.
- **Simplification proposes, it never commits.** `Proposed` transactions are
  pure output. A `Settlement` is only written when a user confirms one. This
  keeps the read-side algorithm free of side effects and idempotent.
- **A settlement is a one-way edge.** `Settle(from,to,amount)` reduces what
  `from` owes `to`; it can be partial (any amount ≤ the balance) or full.

---

## Sub-Component Lifecycle: The Balance Ledger Update

The `PairwiseLedger.Apply` path is the single most fault-prone surface in the
design. Bugs here are silent (a balance is off by a cent and nobody notices for
months) and concurrent (two expenses touching the same edge race). It earns its
own walkthrough.

```mermaid
stateDiagram-v2
    [*] --> CheckSeen
    CheckSeen --> [*]: [EventID already applied]\n/ skip (idempotent)
    CheckSeen --> Lock: [new event]
    Lock --> MutateEdges: acquire write lock
    MutateEdges --> Unlock: for each (payer,ower) delta\n/ bal[edge] += delta
    Unlock --> [*]: release lock (BEFORE any I/O)
```

**Why pairwise edges, and how a single expense updates them.** An expense where
Alice pays $30 split equally among Alice, Bob, Carol means Bob owes Alice $10
and Carol owes Alice $10. The ledger stores **canonical edges** so that
`balance(Bob,Alice)` and `balance(Alice,Bob)` are the same slot with opposite
sign — preventing two half-truths from drifting apart.

```text
edgeKey(a, b, cur):
    if a < b:  return key{a, b, cur}, sign=+1   // stored as "a owes b"
    else:      return key{b, a, cur}, sign=-1

Apply(expense Alice pays $30, equal among A/B/C):
    splits = [A:10, B:10, C:10]; payer = A
    for each ower o in splits, o != payer:
        delta = splits[o].Owed                 // o owes payer
        k, s = edgeKey(o, payer, cur)
        bal[k] += s * delta
    # Bob:   edge{Alice,Bob}  += -10  -> "Alice owes Bob -10" == "Bob owes Alice 10"
    # Carol: edge{Alice,Carol} += -10
```

**Normal-path walkthrough (single expense):**

```
[CheckSeen] event e1 not in seen-set -> proceed
[Lock]      acquire write lock on ledger
[Mutate]    edge{Alice,Bob}   : 0   -> -10   (Bob owes Alice 10)
[Mutate]    edge{Alice,Carol} : 0   -> -10   (Carol owes Alice 10)
[Unlock]    release lock
[publish]   LedgerEvent{ExpenseAdded, e1}  (OUTSIDE the lock)
```

**Concurrent-edge walkthrough (the hazard the lock prevents):**

```
e1: Alice pays $10 for Bob   -> edge{Alice,Bob} -= 10
e2: Bob pays   $4  for Alice -> edge{Alice,Bob} += 4   (concurrent)

WITHOUT serialization (lost update):
  T1 reads edge =  0
  T2 reads edge =  0
  T1 writes 0 - 10 = -10
  T2 writes 0 +  4 =  +4   <-- T1's write lost; Bob now "owes" Alice nothing
  correct answer: -10 + 4 = -6  (Bob owes Alice 6)

WITH the write lock (or per-group stripe): T1 and T2 serialize on the same
edge; final value is -6. Correct.
```

**Idempotency walkthrough (retry after a crash):**

```
[Apply e1] seen={e1}; edge{Alice,Bob} -= 10
   <crash + retry — the same event is replayed>
[Apply e1] e1 in seen-set -> skip; edge unchanged
```

The `seen` set keyed by `EventID` makes `Apply` idempotent so a write retry (or
a projection rebuild that overlaps a live append) never double-counts.

Configurable knobs:

| Knob | Default | Too low | Too high |
|---|---|---|---|
| Ledger lock granularity | per-group | per-edge → deadlock risk on multi-edge expense | global → all groups serialize, throughput cliff |
| `seen` set retention | full (in-memory) | prune too early → replays double-count | unbounded growth → memory leak; bound by log compaction |
| Replay-verification cadence | nightly | never → silent drift undetected | every write → doubles write cost |

---

## Why Not a Simple/Naive Approach?

### Naive 1: `float` balances mutated in place on `User`

```text
AddExpense($10 split 3 ways among A,B,C, A paid):
  share := 10.0 / 3          // 3.3333333...
  B.balance += share          // float drift begins
  C.balance += share
  A.balance -= 2 * share
```

Two failures:

```
sum check: 3.3333 + 3.3333 + 3.3334 != 10.00 in float; the ledger never
           exactly closes, and the error compounds over thousands of expenses.

history:   there is no log. "Undo expense #42" requires reconstructing the
           float deltas — which were lossy — so undo cannot be exact.
```

### Naive 2: settle every pairwise edge directly

For a trip where everyone front-pays different meals, the pairwise graph is
dense. Settling each edge means up to `n(n-1)/2` payments:

```
4 friends, everyone owes everyone a little:
  A->B, A->C, A->D, B->C, B->D, C->D   = 6 payments

After netting + greedy simplification:
  net: A=-15, B=-5, C=+8, D=+12
  D<-A 12, C<-A 3, C<-B 5              = 3 payments
```

Six payments collapse to three. The naive approach makes people send money back
and forth (A→B→C) when A could just pay C directly. The wasted work scales
quadratically with group size.

### Naive 3: compute the *true minimum* transactions on every view

The temptation after seeing Naive 2 is "then always compute the optimal minimum".
But minimum-transactions-to-settle is **NP-hard** (LeetCode 465, Optimal Account
Balancing — it embeds subset-sum: finding zero-sum subgroups that can settle
internally). The exact solver is exponential (`O(2^n · n)` bitmask DP). For a
50-person group that is `2^50` states — unusable on a hot read path.

```
exact DP feasible:    n <= ~15-18 (settle screen for a small group)
exact DP infeasible:  n = 50 trip with split-the-house dynamics
```

The chosen approach below uses a **greedy heuristic** that is `O(n log n)` per
step and guarantees **at most `n-1`** transactions — not always the true minimum,
but always correct (everyone reaches zero) and always fast. This is exactly the
trade-off Splitwise itself ships.

---

## Chosen Algorithm — Visualised

There are two algorithms: **splitting** (write path, must conserve cents) and
**debt simplification** (read path, minimize transactions).

### Splitting with Largest-Remainder (conserve every cent)

Split `$100.00` (10000 minor units) by shares `A:2, B:1, C:1` (total 4 shares):

```
raw share = 10000 * shareᵢ / 4   (integer floor) + track remainder

A: 10000*2/4 = 5000   rem 0
B: 10000*1/4 = 2500   rem 0
C: 10000*1/4 = 2500   rem 0
sum = 10000  -> exact, no remainder to distribute. Done: A=5000 B=2500 C=2500
```

Now the hard case — split `$100.00` equally three ways:

```
floor share = 10000 / 3 = 3333   (remainder of the division = 1)
A: 3333   B: 3333   C: 3333   sum = 9999   -> 1 minor unit short

distribute the 1 leftover cent by LARGEST fractional remainder first
(here all fractional parts are equal, so tie-break by participant order):

A: 3333 + 1 = 3334   B: 3333   C: 3333   sum = 10000  ✓
```

The invariant — `Σ owed == amount` to the cent — holds by construction: we floor
everyone, count the residual `R = amount - Σ floors`, and hand out `R` extra
minor units one at a time to the `R` participants with the largest fractional
remainders. `R` is always `< participantCount`, so at most one extra unit each.

### Debt Simplification with the Greedy Heuristic

Net balances for a group (already summed, sum to zero):

```
A = -15   (debtor)
B = -5    (debtor)
C = +8    (creditor)
D = +12   (creditor)
```

Greedy: repeatedly settle the **largest debtor** against the **largest
creditor** for the min of their magnitudes. Use two heaps (max-heap of
creditors, max-heap of debtors).

```
step 1: largest debtor A(-15), largest creditor D(+12)
        pay min(15,12)=12:   A -> D  $12
        A becomes -3, D becomes 0 (settled, drop)
        txns: [A->D 12]

step 2: largest debtor A(-3), largest creditor C(+8)
        pay min(3,8)=3:      A -> C  $3
        A becomes 0 (drop), C becomes +5
        txns: [A->D 12, A->C 3]

step 3: largest debtor B(-5), largest creditor C(+5)
        pay min(5,5)=5:      B -> C  $5
        both settled
        txns: [A->D 12, A->C 3, B->C 5]   -> 3 transactions
```

Each step zeros out at least one person, so the loop runs at most `n-1` times →
**at most `n-1` transactions**, the guarantee. It is not always the true minimum
(if A=-5,B=-5,C=+5,D=+5 the optimum is 2 disjoint payments and greedy also finds
2 here, but on adversarial inputs greedy can exceed the optimum by a constant
factor), but it is fast and correct.

---

## Chosen Algorithm — Code

### Largest-remainder splitter (the shared core of every strategy)

```go
// distribute splits `amount` (minor units) across weights, conserving every
// minor unit via the largest-remainder method. weights sum need not be `amount`
// — they are relative (shares, percents, or all-1 for equal).
func distribute(amount Money, users []UserID, weights []int64) ([]Split, error) {
    var totalW int64
    for _, w := range weights {
        if w < 0 {
            return nil, ErrNegativeWeight
        }
        totalW += w
    }
    if totalW == 0 {
        return nil, ErrZeroWeight
    }

    splits := make([]Split, len(users))
    var allocated int64
    remainders := make([]struct {
        idx int
        rem int64 // numerator of the fractional part: (amount*w) % totalW
    }, len(users))

    for i, w := range weights {
        // floor of amount.minorUnits * w / totalW
        num := amount.minorUnits * w
        share := num / totalW
        splits[i] = Split{UserID: users[i], Owed: Money{share, amount.currency}}
        allocated += share
        remainders[i] = struct {
            idx int
            rem int64
        }{i, num % totalW}
    }

    // R leftover minor units go to the R largest fractional remainders.
    leftover := amount.minorUnits - allocated // always 0 <= leftover < len(users)
    sort.SliceStable(remainders, func(i, j int) bool {
        return remainders[i].rem > remainders[j].rem // largest remainder first
    })
    for k := int64(0); k < leftover; k++ {
        i := remainders[k].idx
        splits[i].Owed.minorUnits++
    }
    return splits, nil
}
```

Each strategy is a thin adapter over `distribute`:

```go
func (EqualSplit) Apply(amount Money, p SplitParams) ([]Split, error) {
    w := make([]int64, len(p.Users))
    for i := range w {
        w[i] = 1 // equal weight
    }
    return distribute(amount, p.Users, w)
}

func (ShareSplit) Apply(amount Money, p SplitParams) ([]Split, error) {
    return distribute(amount, p.Users, p.Shares) // shares are the weights
}

func (PercentSplit) Apply(amount Money, p SplitParams) ([]Split, error) {
    var sum int64
    for _, pct := range p.Percents { // percents in basis points: 33.34% = 3334
        sum += pct
    }
    if sum != 10000 {
        return nil, ErrPercentsNot100
    }
    return distribute(amount, p.Users, p.Percents)
}

func (ExactSplit) Apply(amount Money, p SplitParams) ([]Split, error) {
    // exact amounts are provided directly; we only validate the sum.
    var sum int64
    splits := make([]Split, len(p.Users))
    for i, a := range p.Exact {
        if a < 0 {
            return nil, ErrNegativeSplit
        }
        splits[i] = Split{p.Users[i], Money{a, amount.currency}}
        sum += a
    }
    if sum != amount.minorUnits {
        return nil, ErrSplitMismatch // sum must equal the total, exactly
    }
    return splits, nil
}
```

### The add-expense write path

```go
func (s *ExpenseService) AddExpense(cmd AddExpenseCommand) (ExpenseID, error) {
    // (1) validate currency + load strategy
    strat, ok := s.strategies[cmd.Kind]
    if !ok {
        return "", ErrUnknownSplitKind
    }

    // (2) compute splits and ENFORCE the sum contract (defends against a
    //     buggy strategy — LSP guard).
    splits, err := strat.Apply(cmd.Amount, cmd.SplitParams)
    if err != nil {
        return "", err
    }
    if err := assertSumEquals(splits, cmd.Amount); err != nil {
        return "", err
    }
    // payers must also sum to the amount
    if err := assertPayersSum(cmd.PaidBy, cmd.Amount); err != nil {
        return "", err
    }

    exp := Expense{
        ID: newID(), GroupID: cmd.GroupID, Currency: cmd.Amount.currency,
        PaidBy: cmd.PaidBy, Splits: splits, CreatedAt: s.clock.Now(),
        CreatedBy: cmd.CreatedBy,
    }

    // (3) append to the group log under optimistic concurrency
    g, err := s.reader.Find(cmd.GroupID)
    if err != nil {
        return "", err
    }
    g.Events = append(g.Events, LedgerEvent{Kind: EventExpenseAdded, Expense: &exp})
    if err := s.writer.Save(g); err != nil { // CAS on g.Version
        if errors.Is(err, ErrStaleVersion) {
            return s.retryAddExpense(cmd) // re-read, re-append, single retry
        }
        return "", err
    }

    // (4) advance the materialized projection (idempotent on event id)
    s.ledger.Apply(LedgerEvent{Kind: EventExpenseAdded, Expense: &exp})

    // (5) publish — non-blocking; never couples commit latency to push delivery
    s.bus.Publish(LedgerEvent{Kind: EventExpenseAdded, Expense: &exp})
    return exp.ID, nil
}
```

### The greedy debt simplifier

```go
type acct struct {
    user UserID
    amt  int64 // net minor units; >0 creditor, <0 debtor
}

func (GreedySimplifier) Simplify(net map[UserID]Money) []Transaction {
    var creditors, debtors []acct // max-heaps by magnitude
    var cur Currency
    for u, m := range net {
        cur = m.currency
        switch {
        case m.minorUnits > 0:
            creditors = append(creditors, acct{u, m.minorUnits})
        case m.minorUnits < 0:
            debtors = append(debtors, acct{u, -m.minorUnits}) // store magnitude
        }
    }
    cMax := newMaxHeap(creditors) // by amt desc
    dMax := newMaxHeap(debtors)

    var txns []Transaction
    for cMax.Len() > 0 && dMax.Len() > 0 {
        c := cMax.Pop() // largest creditor
        d := dMax.Pop() // largest debtor
        pay := min64(c.amt, d.amt)

        txns = append(txns, Transaction{
            From: d.user, To: c.user, Amount: Money{pay, cur},
        })

        // whoever is not fully settled goes back on the heap
        if c.amt > pay {
            cMax.Push(acct{c.user, c.amt - pay})
        }
        if d.amt > pay {
            dMax.Push(acct{d.user, d.amt - pay})
        }
        // at least one of c, d hit zero this round -> <= n-1 iterations total
    }
    return txns
}
```

The structural argument for correctness: every iteration drops at least one
account to zero (the smaller of the two), so the loop body runs at most `n-1`
times, producing **at most `n-1`** transactions. Since the net balances sum to
zero, both heaps empty simultaneously and no debt is left unsettled.

---

## Communication Protocol

The service has two cross-boundary channels.

### 1. Per-group write serialization

The correctness boundary is the **group**: every expense and settlement in a
group touches that group's edges, so writes within a group must serialize, while
different groups proceed in parallel. We stripe by `GroupID`.

```go
type writeReq struct {
    cmd    AddExpenseCommand
    replyC chan writeResp
}
type writeResp struct {
    id  ExpenseID
    err error
}

const writeChanCap = 64 // burst absorption per group

func (s *ExpenseService) submitWrite(cmd AddExpenseCommand) (ExpenseID, error) {
    req := writeReq{cmd: cmd, replyC: make(chan writeResp, 1)}
    stripe := s.stripeFor(cmd.GroupID)
    select {
    case stripe.in <- req:
    default:
        return "", ErrWriteOverloaded // explicit backpressure; caller retries
    }
    resp := <-req.replyC
    return resp.id, resp.err
}

func (st *groupStripe) run() {
    for req := range st.in {
        id, err := st.svc.AddExpense(req.cmd) // sole writer for this group
        req.replyC <- writeResp{id: id, err: err}
    }
}
```

The send is **non-blocking with explicit backpressure** — a stalled writer
goroutine wedging the stripe is far worse than a rejected request the caller can
retry. The reply channel is buffered (cap 1) so the worker never blocks on a
slow caller.

### 2. Notification outbox

```go
func (b *NotificationBus) Publish(evt LedgerEvent) {
    select {
    case b.outbox <- evt:
    default:
        b.spill(evt) // durable spill; NEVER block the write goroutine
    }
}

func (b *NotificationBus) worker() {
    for evt := range b.outbox {
        for _, ch := range b.channels {
            if err := ch.Deliver(evt); err != nil {
                if isTransient(err) {
                    b.requeue(evt) // exponential backoff, capped
                }
                // permanent error -> dead-letter + log; never retried
            }
        }
    }
}
```

**Why not a single global mutex over all balances?** Quantified: with 200
expense-adds/sec, each holding the lock ~2ms across split computation and edge
mutation, a global lock saturates above ~330/sec and p99 climbs into the
hundreds of milliseconds during bursts. Striping by `GroupID` reduces contention
to *within-group* serial — which is the true correctness boundary, since two
different households never share an edge.

---

## Notification / Output Flow

```
ExpenseService.AddExpense
       │
       ├── writer.Save (CAS commit; outbox row appended atomically in SQL case)
       ├── ledger.Apply (advance materialized pairwise balances)
       │
       └── bus.Publish(LedgerEvent)
                  │ (non-blocking enqueue)
                  ▼
              outbox chan
                  │
                  ▼
            bus.worker  ──► PushChannel.Deliver   ──► APNS/FCM
                  │       ──► EmailChannel.Deliver ──► SMTP
                  │       ──► InAppChannel.Deliver ──► WebSocket
                  ▼
            (transient err) requeue w/ backoff   (permanent err) dead-letter
```

Five rules govern this flow:

1. **Publish never blocks the writer.** `AddExpense` returns the moment the
   outbox enqueue (or spill) returns.
2. **Delivery is idempotent on the event id.** The retry loop re-delivers the
   same event; the channel must not send a duplicate "Bob added an expense" push.
3. **Permanent errors are dead-lettered, not retried.** An unsubscribed device
   token is `ErrPermanent`.
4. **Reminders are events with a future `NotBefore`.** The worker re-enqueues
   anything not yet due — no separate timer wheel.
5. **The bus never reads the ledger or the repo.** The `LedgerEvent` carries the
   projected fields the notification needs, breaking any cycle that would let a
   flaky channel become observable to the write path.

---

## Concurrency Model

```
   Caller goroutines              Group stripe (per GroupID)
   ─────────────────              ──────────────────────────
   submitWrite(cmd) ──► [chan writeReq cap=64] ──► run() loop
                                                    │
                                                    ├─ strategy.Apply + sum check
                                                    ├─ writer.Save (CAS on version)
                                                    ├─ ledger.Apply (edge mutation)
                                                    └─ bus.Publish
                                                                 │
                                                                 ▼
                                                       [outbox chan cap=4096]
                                                                 │
                                                                 ▼
                                                           worker goroutine
                                                                 │
                                                 ┌───────────────┼───────────────┐
                                                 ▼               ▼               ▼
                                              PushCh          EmailCh         InAppCh
```

Ownership invariants:

> **For every `GroupID`, exactly one stripe goroutine writes that group's event
> log and advances its balance edges.** Concurrent adds to the same group are
> serialized by the stripe regardless of how many caller goroutines exist.

> **`Money` and all events are immutable.** No goroutine mutates a `Money`,
> `Expense`, or `Settlement` after creation; "changes" are new events. This
> eliminates the partial-read race class entirely.

> **The pairwise edge is the unit of consistency.** Canonical edge ordering
> (`min(a,b)` first) means a multi-edge expense always locks edges in a total
> order, so two concurrent multi-edge expenses cannot deadlock.

> **The outbox channel is the sole bridge between the write path and delivery.**
> The notification worker never holds a reference to a group, ledger, or event
> log.

Rejected: a single `sync.Mutex` over the whole ledger — throughput cliff at
~330/sec single process, p99 in hundreds of ms during bursts. Rejected:
per-edge locking with no group stripe — a single expense touches many edges, so
lock-ordering bugs and deadlock risk reappear; the group stripe makes the whole
multi-edge update atomic with one lock.

---

## Key Design Decisions and Rejected Alternatives

### Decision 1: Money is `int64` minor units, never a float.

**Chosen.** `Money{minorUnits int64, currency Currency}`; all arithmetic is
integer and lives on the type. Division uses largest-remainder so splits always
sum to the total.

**Rejected: `float64` dollars.** `0.1+0.2 != 0.3`; the sum invariant breaks and
the error compounds. Disqualifying for anything touching money.

**Rejected: `decimal`/`big.Rat` everywhere.** Correct but heavier and slower;
overkill when the smallest unit is a cent. Reserve `big.Rat` for FX conversion
where sub-cent precision genuinely matters, then round once at the boundary.

### Decision 2: The event log is the source of truth; balances are a projection.

**Chosen.** `Group.events` is append-only and immutable; `PairwiseLedger` is a
materialized fold, advanced on write and rebuildable by replay.

**Rejected: mutable `balance` field on `User`.** No history, no exact undo,
no audit, and "my balance is wrong" becomes unprovable. Edits become lossy.

**Rejected: pure event sourcing with no materialized view.** Correct but every
"who owes whom" read replays the whole log — O(events) per query. The
materialized projection gives O(1) reads while preserving replayability as the
consistency check.

### Decision 3: Splitting is a Strategy, with the sum contract enforced by the service.

**Chosen.** `SplitStrategy` per kind; `ExpenseService` re-checks
`Σ splits == amount` after every `Apply`.

**Rejected: a giant `switch kind` inside `AddExpense`.** Violates OCP — every
new split type edits the service. Also scatters the cent-distribution logic.

**Rejected: trusting the strategy's output without a sum check.** A single buggy
strategy silently corrupts the ledger. The service-level assert is cheap
insurance (LSP guard).

### Decision 4: Debt simplification is a greedy heuristic, not the true minimum.

**Chosen.** Greedy max-debtor↔max-creditor netting → at most `n-1` transactions,
`O(n log n)` per step. Read-side only; proposes, never commits.

**Rejected: exact minimum on every view.** Minimum-transactions is NP-hard
(LeetCode 465). Exact bitmask DP is `O(2^n·n)` — fine for n≤~15, unusable for a
50-person trip on a hot path. We offer it as an opt-in `ExactDPSimplifier` for
small groups.

**Rejected: settle every pairwise edge.** Up to `n(n-1)/2` payments and forces
money to bounce A→B→C when A could pay C directly.

### Decision 5: Balances are kept pairwise per currency; netting is on demand.

**Chosen.** Store `(from,to,currency) -> Money` edges; net per user only when
simplification or a net-balance view asks.

**Rejected: store only net-per-user.** Loses "who you owe" detail that the
Splitwise UI needs ("you owe Bob $5, Carol owes you $3") and can't show
relationship history.

**Rejected: a single cross-currency balance.** Adding USD to JPY is meaningless;
`Money.Add` rightly errors. Per-currency edges keep the math sound; FX is a
separate, explicit read-side conversion.

### Decision 6: Writes serialize per group; notifications go through an outbox.

**Chosen.** One stripe goroutine per `GroupID` owns the log and edges; the
outbox decouples delivery.

**Rejected: global mutex.** Throughput cliff; couples unrelated groups.

**Rejected: publish inside the write goroutine.** A 200ms push timeout becomes
200ms of add-expense latency. The outbox makes the commit independent of channel
health.

---

## Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| $10 split 3 ways | Largest-remainder: 3.34 / 3.33 / 3.33. Sum is exactly 10.00. The extra cent is deterministic (first by remainder, then by participant order). |
| Percentages that sum to 99% or 101% | `PercentSplit.Apply` returns `ErrPercentsNot100` (percents in basis points must sum to 10000). Rejected before any append. |
| Exact splits that don't sum to the total | `ExactSplit.Apply` returns `ErrSplitMismatch`. The service's `assertSumEquals` is a second guard. |
| Multiple payers (Alice paid $30, Bob paid $20 of a $50 dinner) | `PaidBy` map; `assertPayersSum` checks payers sum to the amount. Edges are computed as (each ower's owed) minus (what they themselves paid). |
| Two users add expenses to the same group simultaneously | The group stripe serializes them; the ledger sees both. CAS on `Group.version` is defence-in-depth if stripes are bypassed (distributed scale-out). |
| Concurrent expenses touching the same `(Alice,Bob)` edge | Serialized by the group stripe; the read-modify-write on the edge cannot lose an update. Final balance = sum of both deltas. |
| User edits an expense after others have settled against it | Edit = `EventExpenseReversed` + new `EventExpenseAdded`. The reversal re-opens the balance; the prior settlement remains a real recorded payment and is netted in. |
| Settle more than is owed | Reject if `amount > balance` (or allow overpay that flips the edge sign, per product choice — we reject by default with `ErrOverSettle`). |
| Settle a partial amount | Allowed: any `amount ≤ balance` reduces the edge. Common real-world case ("I'll pay you $20 of the $50 now"). |
| Cross-currency group (trip with USD and EUR expenses) | Balances kept per currency; a user can owe Bob $5 *and* €3 simultaneously. Simplification runs per currency. FX conversion is an explicit, opt-in read-side step. |
| Debt cycle A→B→C→A all equal | Net balances are all zero → simplifier returns **no** transactions. The cycle cancels out entirely. |
| Simplify produces a payment between two people who never transacted | Expected and correct — that is the whole point (A pays C directly instead of A→B→C). |
| Replaying the log disagrees with the materialized ledger | Nightly verification re-folds from zero and compares; a mismatch alerts and the replayed value wins (the log is the source of truth). |
| Floating-point creeping in via a JSON `number` field | The API layer parses money as a string/int into minor units; `Money` has no float constructor. The type makes the mistake unrepresentable. |
| A user leaves a group with non-zero balance | Block removal until balances with that user are zero, or force-settle; never silently drop the edge (that loses real debt). |

---

## Extension Points

| Extension | What changes |
|---|---|
| New split type (itemized / by adjustment) | New `SplitStrategy` impl registered in the `strategies` map at construction. Zero changes to `ExpenseService`, `Group`, or the ledger. |
| Exact-minimum settlement for small groups | Swap `GreedySimplifier` for `ExactDPSimplifier` (bitmask DP). `DebtSimplifier` interface is unchanged; pick by group size at the call site. |
| SQL persistence | Replace `InMemoryGroupRepo` with `SQLGroupRepo` implementing `GroupReader`/`GroupWriter`; the notification outbox becomes a table written in the same transaction as the event append. |
| Multi-currency display in one net number | Add a `RateProvider`; convert per-currency net balances to the viewer's preferred currency at read time, rounding once at the boundary with `big.Rat`. Stored balances are untouched. |
| New notification channel (WhatsApp, Slack) | New `NotificationChannel` impl registered with the bus. Same idempotent-delivery + backoff path. Zero domain changes. |
| Recurring expenses (monthly rent) | A scheduler emits an `AddExpenseCommand` on a cron; reuses the entire write path. The recurrence rule is a new value type, not a change to `Expense`. |
| Payment-gateway-backed settlements | `Settle` gains an optional `PaymentRef`; a `PaymentGateway` interface is injected. The settlement event still records the ledger truth; the gateway is a side effect. |
| Distributed scale-out | Replace the per-`GroupID` in-process stripe with a per-group lease/partition. The aggregate, ledger projection, and algorithms are unchanged; only the stripe coordinator becomes distributed. |
| Spending analytics / reports | New read-side projections that fold the same event log. The log being the source of truth means analytics never touches the write path. |

---

## Staff-Level Summary

```
   Caller                 Domain                          Read-side
   ──────                 ──────                          ─────────

  AddExpenseCmd ─► ExpenseService ─► GroupRepository(CAS) ─► event log (truth)
                        │
                        ├─► SplitStrategy (Strategy)  ── largest-remainder, sum==total
                        │
                        ├─► BalanceLedger.Apply (projection) ─► pairwise edges (O(1) view)
                        │                                         │
                        │                                         ▼
                        │                              DebtSimplifier (greedy, read-only)
                        │                                         │
                        │                                         └─► []Transaction (proposed)
                        │
                        └─► NotificationBus (Observer)
                                   │
                                   └─► outbox chan ─► [Push | Email | InApp]
                                                       (idempotent, backoff)
```

The non-negotiable invariants this design guarantees:

1. **Every expense's splits sum to the expense total, to the minor unit.**
   Enforced by largest-remainder distribution and re-checked by the service
   after every `SplitStrategy.Apply`. No cent is ever created or lost.
2. **The event log is the single source of truth; the balance ledger is a
   replayable projection.** Folding the log from zero must equal the
   materialized balances — verified on a cadence. Edits are reversing events,
   never in-place mutations.
3. **Money is integer minor units with an explicit currency, and cross-currency
   arithmetic is a typed error.** No `float` touches money anywhere in the
   system; the type makes the mistake unrepresentable.
4. **Each group's log and balance edges are written by exactly one goroutine.**
   Concurrent adds to the same group serialize on the group stripe; CAS on the
   group version is defence-in-depth. Lost updates on a shared edge are
   impossible by structure.
5. **Debt simplification is a side-effect-free read-side projection.** It
   proposes at most `n-1` transactions via a greedy heuristic and only ever
   produces a `Settlement` when a user confirms one — it never mutates the
   ledger.
6. **Commit is decoupled from notification delivery.** `AddExpense` returns the
   moment the event is durable; delivery is at-least-once, idempotent per event
   id, and a slow channel can never block a write.

---

## Sources

- [Design Splitwise — AlgoMaster.io](https://algomaster.io/learn/lld/design-splitwise)
- [Splitwise problem — ashishps1/awesome-low-level-design (GitHub)](https://github.com/ashishps1/awesome-low-level-design/blob/main/problems/splitwise.md)
- [Splitwise / Expense Sharing System LLD — Rajendra Bisoi, Medium](https://coderraj07.medium.com/splitwise-expense-sharing-system-low-level-design-lld-e448cf770339)
- [Deep Dive into Splitwise Application Design — Riya Gupta, Medium](https://medium.com/@riyag283/splitwise-an-lld-approach-c87e149af438)
- [Low-Level Design of Splitwise (simplified transitive payments) — InterviewReady, Medium](https://medium.com/@interviewready/low-level-design-of-splitwise-f334c8f6ff77)
- [System Design of Backend for Expense Sharing Apps like Splitwise — GeeksforGeeks](https://www.geeksforgeeks.org/system-design/system-design-of-backend-for-expense-sharing-apps-like-splitwise/)
- [Algorithm Behind Splitwise's Debt Simplification Feature — Mithun Mohan K, Medium](https://medium.com/@mithunmk93/algorithm-behind-splitwises-debt-simplification-feature-8ac485e97688)
- [Debt simplification — Terbium](https://terbium.io/2020/09/debt-simplification/)
- [I Finally Understood Ford–Fulkerson by Solving Splitwise's "Simplify Debts" — DEV Community](https://dev.to/ayush-k-anand/i-finally-understood-ford-fulkerson-by-solving-splitwises-simplify-debts-2dnp)
- [Minimize Cash Flow Among a Set of Friends — GeeksforGeeks](https://www.geeksforgeeks.org/dsa/minimize-cash-flow-among-given-set-friends-borrowed-money/)
- [465. Optimal Account Balancing — In-Depth Explanation (algo.monster)](https://algo.monster/liteproblems/465)
- [Leetcode 465. Optimal Account Balancing — Hello Interview](https://www.hellointerview.com/community/questions/optimal-account-balancing/cm5eguhab02db838o1qbyie4f)
- [Floats Don't Work For Storing Cents — Modern Treasury](https://www.moderntreasury.com/journal/floats-dont-work-for-storing-cents)
- [Precision Matters: Why Using Cents Instead of Floating Point — HackerOne](https://www.hackerone.com/blog/precision-matters-why-using-cents-instead-floating-point-transaction-amounts-crucial)
