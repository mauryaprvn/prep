# Splitwise / Expense Sharing LLD

> Design an expense-sharing app. Members of a group add bills, choose how to split them, record payments to each other, see who owes whom, and get a short list of payments that settles everyone.

## 1. Interview Positioning

What the interviewer grades:

- Money as integer paise with a fixed rounding rule, so no paise is lost or invented.
- Keeping what happened (expenses, payments) apart from what is owed now (balances), so any balance can be explained and any expense undone.
- Several payers on one bill, handled through each person's paid − owed, not one debt per payer.
- Split rules behind one interface (Strategy).
- Debt simplification as a read-only suggestion that keeps every person's net amount. Greedy gives at most k − 1 payments and moves the least money; the true minimum is k minus the number of zero-sum groups, which is NP-hard and solved exactly by a subset DP only for small groups.
- One lock per group, so an expense updates every affected balance together and a retried request applies once.

**Staff signal:** A strong answer rebuilds every balance from saved records, and deletes an expense without a change to any payment that already happened.

## 2. What Are We Designing?

One running example is used throughout: a trip group with Alice, Bob and Carol. Alice pays ₹900 for dinner and the three split it equally. The app has to keep three separate things:

![Dinner ₹900: paid, owed, debts](assets/splitwise-expense-sharing-lld/01-three-facts.svg)

Alice's own ₹300 share cancels against what she paid, so the bill leaves two debts. The app supports five actions:

| Action | What it does | Writes? |
|---|---|---|
| `AddExpense` | Accept a bill, split it, add its debts to the balances. | Yes |
| `RecordPayment` | Record money one member paid another outside the app. | Yes |
| `DeleteExpense` / `EditExpense` | Undo a bill's debts, optionally adding a corrected bill. Payments stay. | Yes |
| `Balances` | Return who owes whom and each person's net amount. | No |
| `SuggestPayments` | Propose a short list of payments that settles everyone. | No |

## 3. Glossary

| Term | Meaning in this design |
|---|---|
| Paise | The unit of `Money`. ₹1 is 100 paise, so every amount is an integer. |
| Share | One person's part of a bill: what they paid, or what they owe. |
| Debt | One person owes another person an amount: `From` owes `To`. |
| Net amount | What a person paid minus what they owe, over all records. A positive net means the group owes that person. |
| Balances | The current debts between pairs. The group updates them when a record arrives. |
| Settle | Bring every net amount to zero with payments. |
| Suggestion | A list of payments that settles everyone. The app computes it on read and saves nothing. |
| Zero-sum group | A set of people whose net amounts add up to zero. Each set can settle on its own. |

## 4. Clarifying Questions

| Question | What it changes |
|---|---|
| Can several people pay one bill? | `Expense` holds `Paid []Share`, and debts come from each person's paid − owed. |
| Can the payer be outside the split? | Payers and people who owe are separate lists. Both must be group members. |
| How is ₹10 split three ways? | Integer paise. Leftover paise go by largest remainder, ties broken by user ID. |
| Is "simplify debts" a rewrite or a suggestion? | A suggestion computed on read. Saved debts stay as they were, so they can be explained. |
| Must simplify find the fewest payments? | Greedy (at most k − 1) by default; an exact search for groups with up to 20 people who owe or are owed. Both sit behind a `Simplifier` interface. |
| May simplify ask someone to pay a person they never shared a bill with? | If not, simplify is off for that group, or a simplifier that only cancels cycles in existing debts is used. |
| Can a bill be edited after someone has paid? | Each expense keeps its own debts so it can be undone exactly. Payments are never changed. |
| Several currencies? | Changes the balance key. Assumed one currency per group here; see Extension Points. |
| Does the app move money? | No. A payment is a record of money paid outside the app. |
| Can two members add bills at the same time? | Yes. Changes to one group are serialized; different groups never wait on each other. |

**Assumptions:** members are registered; each group uses one currency (INR, stored as paise); amounts are positive integers; the client generates expense and payment IDs.

## 5. Requirements and Use Cases

| Requirement | Primary use case | Observable result |
|---|---|---|
| Split a bill by a rule | Alice pays ₹900 for dinner, split equally among three. | Bob and Carol each owe Alice ₹300. |
| Several payers on one bill | Alice pays ₹600 and Bob pays ₹300 for a ₹900 hotel, split equally. | Carol owes Alice ₹300. Bob owes nothing, because he paid his own share. |
| Exact rounding | ₹10 is split three ways. | The shares are 334, 333 and 333 paise. They add up to 1000. |
| Record a payment | Bob pays Alice ₹300 outside the app. | Bob's debt to Alice goes to zero. |
| Show balances | A member opens the group. | The app shows who owes whom and each net amount. The read changes nothing. |
| Suggest payments | The group wants to settle. | A short list of payments brings every net amount to zero. The app saves nothing. |
| Delete or edit a bill | A bill has the wrong total. | The app reverses the debts of that bill. Payments stay. |
| Safe retry | A phone sends the same expense request two times. | The second request changes nothing. |

## 6. How We Derive the Entities

**Nouns:** user, member, group, expense, bill, amount, payer, participant, split, share, balance, debt, payment, settlement, notification.

| Noun | Becomes | Reason |
|---|---|---|
| User | Value Object → `UserID` | Identity only. No balance field: a balance belongs to a group, not a person. |
| Member | Attribute → `Group.members` | A user inside one group. `check` rejects a share that names a non-member. |
| Group | Entity → `Group` | Owns members, expenses, payments and balances. The unit that must change together, so it owns the lock. |
| Expense | Entity → `Expense` | The saved record of one bill. It has an ID and can be deleted or edited. |
| Bill | Synonym → `Expense` | The same thing as an expense. One name for one concept. |
| Amount | Value Object → `Money` | `int64` paise. A value with no identity. |
| Payer | Attribute → `Expense.Paid` | A role inside one expense, held as a list of `Share`. No lifecycle of its own. |
| Participant | Attribute → `Expense.Owed` | A role inside one expense, held as a list of `Share`. No lifecycle of its own. |
| Share | Value Object → `Share` | `{User, Amount}`. Two shares with the same fields are the same share. |
| Split | Interface → `Splitter` | A strategy: each rule is a type. Its output, `[]Share`, is saved, so a later change to a rule cannot change an old bill. |
| Debt | Value Object → `Debt` | `{From, To, Amount}`. Each expense saves the debts it created. |
| Balance | Derived → `Balances` | Current debt per pair. It can always be rebuilt from expenses and payments. |
| Payment | Entity → `Payment` | A record with an ID that money moved between two members. |
| Settlement | Synonym → `Payment` | The same thing as a payment. |
| Notification | Interface → `Notifier` | A port: a side effect after a change. It never decides whether the change happened. |

**Responsibilities:** each type that the design keeps, with its one responsibility.

```text
UserID          names one user; a user has no balance outside a group
Money           holds an amount in integer paise
Share           holds one person's part of a bill: paid or owed
Debt            records that one person owes another an amount
Group           members, expenses, payments, balances; one lock
Expense         a bill: who paid, who owes what share, the debts it created
Payment         money one member paid another outside the app
Balances        who owes whom right now; derived from expenses and payments
Splitter        turns a total into shares (equal, exact, percent, weight)
Simplifier      turns net amounts into suggested payments (greedy, fewest)
ExpenseService  splits the bill, hands it to the group, notifies members
GroupStore      finds a group by ID
Notifier        tells members about a change
```

## 7. Core Types

The full code, with a test for every example in this note, is in [labs/lld/splitwise](../../labs/lld/splitwise/). Run it with `go test -race ./...`.

### Primitives and Enums

```go
type UserID string

// Money is an amount in paise. ₹10.50 is 1050. Integers keep every paise exact.
type Money int64
```

### Value Types

```go
// Share is one person's part of a bill: what they paid, or what they owe.
type Share struct {
	User   UserID
	Amount Money
}

// Debt means From owes To Amount.
type Debt struct {
	From, To UserID
	Amount   Money
}

// AddExpenseRequest is what a client sends to ExpenseService.
type AddExpenseRequest struct {
	GroupID     string
	ExpenseID   string // made by the client; a retry sends the same ID
	Description string
	Total       Money
	Paid        []Share
	Split       Splitter
}
```

### Interfaces

```go
// Splitter is called by ExpenseService; implemented by EqualSplit, ExactSplit, PercentSplit and WeightSplit.
// It turns a bill total into what each person owes.
type Splitter interface {
	Split(total Money) ([]Share, error)
}

// Simplifier is called by Group.SuggestPayments; implemented by Greedy and FewestPayments.
// It turns net amounts into payments that settle everyone.
type Simplifier interface {
	Simplify(net map[UserID]Money) []Debt
}

// GroupStore is called by ExpenseService; implemented by MemoryStore.
// It finds a group by ID.
type GroupStore interface {
	Get(id string) (*Group, error)
}

// Notifier is called by ExpenseService after the group lock is released; implemented by a push or email sender.
// It tells members about a change.
type Notifier interface {
	Notify(groupID, what, id string)
}
```

### Entities

```go
// Group is the aggregate root. Every change to a group's records and balances
// goes through its methods, under its one lock.
type Group struct {
	mu       sync.Mutex
	ID       string
	members  map[UserID]bool
	expenses map[string]*Expense
	payments map[string]Payment
	balances *Balances
}

// Balances holds who owes whom right now. Group rebuilds it from expenses and payments.
type Balances struct {
	owes map[UserID]map[UserID]Money // owes["Bob"]["Alice"] = what Bob owes Alice
}

// ExpenseService is the entry point: it splits a bill, hands it to the group, and notifies members.
type ExpenseService struct {
	groups   GroupStore
	notifier Notifier
}

type Expense struct {
	ID          string
	Description string
	Total       Money
	Paid        []Share // who paid the bill
	Owed        []Share // who consumed it
	Debts       []Debt  // who owes whom because of this bill; kept so it can be undone exactly
	Deleted     bool
}

// Payment is money that really moved between two members, outside the app.
type Payment struct {
	ID       string
	From, To UserID
	Amount   Money
}
```

## 8. Entity and Communication Diagram

```mermaid
classDiagram
    direction LR
    %% ── Interfaces ──
    class Splitter {
        <<interface>>
        +Split(total Money) ([]Share, error)
    }
    class Simplifier {
        <<interface>>
        +Simplify(net map) []Debt
    }
    class GroupStore {
        <<interface>>
        +Get(id string) (*Group, error)
    }
    class Notifier {
        <<interface>>
        +Notify(groupID string, what string, id string) void
    }
    %% ── Concrete classes ──
    class ExpenseService {
        -groups GroupStore
        -notifier Notifier
        +AddExpense(req AddExpenseRequest) error
        +RecordPayment(groupID string, p Payment) error
    }
    class MemoryStore {
        -groups map of string to Group
        +Get(id string) (*Group, error)
    }
    class Group {
        -mu sync.Mutex
        +ID string
        -members map of UserID to bool
        -expenses map of string to Expense
        -payments map of string to Payment
        -balances *Balances
        +AddExpense(e Expense) (bool, error)
        +RecordPayment(p Payment) (bool, error)
        +EditExpense(oldID string, next Expense) (bool, error)
        +DeleteExpense(id string) error
        +Balances() ([]Debt, map)
        +SuggestPayments(s Simplifier) []Debt
        +Rebuild() []Debt
    }
    class Balances {
        -owes map of UserID to map of UserID to Money
        +Add(d Debt) void
        +Debts() []Debt
        +Net() map
    }
    class Greedy {
        +Simplify(net map) []Debt
    }
    class FewestPayments {
        +Simplify(net map) []Debt
    }
    class EqualSplit {
        +Users []UserID
        +Split(total Money) ([]Share, error)
    }
    class ExactSplit {
        +Amounts map of UserID to Money
        +Split(total Money) ([]Share, error)
    }
    class PercentSplit {
        +Percents map of UserID to int64
        +Split(total Money) ([]Share, error)
    }
    class WeightSplit {
        +Weights map of UserID to int64
        +Split(total Money) ([]Share, error)
    }
    %% ── Entities with all-public fields ──
    class Expense {
        +ID string
        +Description string
        +Total Money
        +Paid []Share
        +Owed []Share
        +Debts []Debt
        +Deleted bool
    }
    class Payment {
        +ID string
        +From UserID
        +To UserID
        +Amount Money
    }
    %% ── Value types ──
    class AddExpenseRequest {
        +GroupID string
        +ExpenseID string
        +Description string
        +Total Money
        +Paid []Share
        +Split Splitter
    }
    class Share {
        +User UserID
        +Amount Money
    }
    class Debt {
        +From UserID
        +To UserID
        +Amount Money
    }
    %% ── Realizations ──
    EqualSplit ..|> Splitter
    ExactSplit ..|> Splitter
    PercentSplit ..|> Splitter
    WeightSplit ..|> Splitter
    MemoryStore ..|> GroupStore
    Greedy ..|> Simplifier
    FewestPayments ..|> Simplifier
    %% ── Aggregations and compositions ──
    ExpenseService o-- "1" GroupStore
    ExpenseService o-- "1" Notifier
    MemoryStore o-- "*" Group
    Group "1" *-- "1" Balances
    Group "1" *-- "*" Expense
    Group "1" *-- "*" Payment
    Expense "1" *-- "*" Share : paid and owed
    Expense "1" *-- "*" Debt : debts it created
    %% ── Associations ──
    AddExpenseRequest --> "1" Splitter
    %% ── Dependencies ──
    ExpenseService ..> AddExpenseRequest : AddExpense input
    ExpenseService ..> Splitter : one per request
    Group ..> Simplifier : passed to SuggestPayments
```

## 9. Design Patterns Used

| Pattern | Where | Why it fits |
|---|---|---|
| Strategy | `Splitter`: `EqualSplit`, `ExactSplit`, `PercentSplit`, `WeightSplit` | Each rule checks different input but returns the same `[]Share`. A new rule is a new type; the group code does not change. |
| Strategy | `Simplifier`: `Greedy`, `FewestPayments` | Cheap-and-good versus exact-but-exponential is a per-group choice. The group passes its nets in and gets payments back. |
| Aggregate | `Group` | One expense changes several balances. Without one owner, a reader could see half a bill. |
| Repository | `GroupStore` | The service asks for a group by ID without knowing whether it lives in memory or in a database. |
| Observer | `Notifier` | The expense code does not know about push or email, and a failed notification cannot undo an expense. |

### SOLID in This Design

**Single Responsibility:** a `Splitter` changes when a split rule changes; `matchDebts` changes when we change who pays whom; `Group` changes when the rules for accepting a change do; `Notifier` changes with delivery channels.

**Open/Closed:** splitting by item adds an `ItemSplit` type; a "keep existing pairs" simplifier adds one more `Simplifier`. `ExpenseService` and `Group` stay as they are.

**Liskov Substitution:** every `Splitter` must return shares that are nonnegative and add up to exactly the total, or an error. `Group.check` enforces the sum again, so a buggy rule is rejected, not saved. Every `Simplifier` must return positive payments that bring every net to zero.

**Interface Segregation:** `Splitter`, `Simplifier`, `GroupStore` and `Notifier` have one method each. If `Notifier` grows email, push and SMS methods, split it per channel.

**Dependency Inversion:** `ExpenseService` holds `GroupStore` and `Notifier` interfaces, wired in `NewExpenseService`. Business methods never construct their dependencies.

The rest of the note builds this design in layers. Each layer starts from the previous one's code and changes one thing.

## 10. Layer 1: one payer, equal split

Start with the dinner. Alice paid, so everyone else owes Alice their share:

```go
type Expense struct {
	ID     string
	Total  Money
	PaidBy UserID
	Owed   []Share
	Debts  []Debt
}

func (g *Group) AddExpense(e Expense) error {
	if err := g.check(e); err != nil { // members only; shares add up to Total
		return err
	}
	for _, s := range e.Owed {
		if s.User != e.PaidBy && s.Amount > 0 {
			e.Debts = append(e.Debts, Debt{From: s.User, To: e.PaidBy, Amount: s.Amount})
		}
	}
	g.expenses[e.ID] = &e
	for _, d := range e.Debts {
		g.balances.Add(d)
	}
	return nil
}
```

`Balances` is a two-level map: `owes["Bob"]["Alice"]` is what Bob owes Alice. Adding a debt is one line:

```go
type Balances struct {
	owes map[UserID]map[UserID]Money
}

func (b *Balances) Add(d Debt) {
	if b.owes[d.From] == nil {
		b.owes[d.From] = make(map[UserID]Money)
	}
	b.owes[d.From][d.To] += d.Amount
}
```

After the dinner, `owes` holds Bob → Alice 30000 and Carol → Alice 30000 (paise).

The expense saves its `Debts` and the balances add them. Both are kept on purpose: the expense says why a debt exists, and the balances answer "who owes whom" without reading every bill. Layer 7 uses the saved debts to undo a bill.

> [!NOTE]
> A single `balance` field on `User` cannot work. Alice and Bob can share a trip group and a flat group, and "Bob owes Alice ₹300" must say which group it belongs to. Balances live inside `Group`.

## 11. Layer 2: rounding to the paise

**What we tweak:** Layer 1 assumed `total / n` divides evenly. ₹10 among three people is 1000 paise ÷ 3 = 333 each, which adds up to 999. One paise disappears. The fix rounds everyone down, then gives the leftover paise out one at a time:

![Splitting ₹10 three ways in paise](assets/splitwise-expense-sharing-lld/02-rounding.svg)

```go
func equalSplit(total Money, users []UserID) []Share { // users sorted by ID
	n := Money(len(users))
	each, leftover := total/n, total%n
	shares := make([]Share, len(users))
	for i, u := range users {
		shares[i] = Share{u, each}
		if Money(i) < leftover { // the first `leftover` users get one extra paise
			shares[i].Amount++
		}
	}
	return shares
}
```

The leftover is always fewer paise than people, so nobody gets more than one extra. Sorting by user ID makes the same bill give the same shares every time, which matters when a test or a support engineer replays it.

> [!WARNING]
> Do not use `float64` for money. `0.1 + 0.2 != 0.3` in binary floating point, and "round at the end" still has to decide who absorbs the leftover paise. Integer paise and a fixed rule make every bill add up exactly.

## 12. Layer 3: more split rules

**What we tweak:** Layer 2's `equalSplit` was the only rule. Splitwise also splits by exact amounts, by percentage, and by shares ("Alice 2, Bob 1, Carol 1"). Each rule checks different input but produces the same `[]Share`, so they sit behind one interface:

```go
type EqualSplit struct{ Users []UserID }
type ExactSplit struct{ Amounts map[UserID]Money }
type PercentSplit struct{ Percents map[UserID]int64 } // basis points: 3333 = 33.33%
type WeightSplit struct{ Weights map[UserID]int64 }   // "2 shares, 1 share, 1 share"
```

Equal, percent and weight are all "divide by weight": equal is every weight 1, and percent is weights that must sum to 10,000. One helper handles all three. It generalizes Layer 2: round everyone down, then hand the leftover paise to the people whose exact share was cut the most (largest remainder), ties by user ID.

```go
func splitByWeight(total Money, weights map[UserID]int64) ([]Share, error) {
	var weightSum int64
	for _, w := range weights {
		if w < 0 || w > maxWeight {
			return nil, ErrInvalid
		}
		weightSum += w
	}
	if total <= 0 || total > MaxTotal || weightSum == 0 {
		return nil, ErrInvalid
	}

	users := sortedUsers(weights)
	shares := make([]Share, len(users))
	remainders := make([]int64, len(users))
	for i, u := range users {
		exact := int64(total) * weights[u]
		shares[i] = Share{u, Money(exact / weightSum)}
		remainders[i] = exact % weightSum
	}

	order := make([]int, len(users)) // indexes, largest remainder first
	for i := range order {
		order[i] = i
	}
	sort.SliceStable(order, func(a, b int) bool { return remainders[order[a]] > remainders[order[b]] })

	leftover := total - sum(shares) // always fewer than len(users) paise
	for i := 0; Money(i) < leftover; i++ {
		shares[order[i]].Amount++
	}
	return shares, nil
}
```

`maxWeight` is 1,000,000 and `MaxTotal` is 10¹² paise, so `total * weight` stays under 10¹⁸ and fits in `int64`.

Each rule is a few lines on top of it:

```go
func (s EqualSplit) Split(total Money) ([]Share, error) {
	weights := make(map[UserID]int64, len(s.Users))
	for _, u := range s.Users {
		weights[u] = 1
	}
	if len(weights) != len(s.Users) {
		return nil, ErrInvalid // a user listed twice
	}
	return splitByWeight(total, weights)
}

func (s PercentSplit) Split(total Money) ([]Share, error) {
	var points int64
	for _, p := range s.Percents {
		points += p
	}
	if points != 10_000 {
		return nil, ErrInvalid
	}
	return splitByWeight(total, s.Percents)
}

func (s WeightSplit) Split(total Money) ([]Share, error) {
	return splitByWeight(total, s.Weights)
}
```

`ExactSplit` divides nothing. It checks that every amount is nonnegative and that they add up to the total, then returns them.

What each rule gives for a small bill (Alice, Bob, Carol):

| Rule | Input | Total | Shares |
|---|---|---:|---|
| Equal | everyone | 1000 | 334, 333, 333 |
| Exact | 500, 300, 200 | 1000 | 500, 300, 200 |
| Percent | 33.34%, 33.33%, 33.33% | 1000 | 334, 333, 333 |
| Weight | 2 : 1 : 1 | 1001 | 501, 250, 250 |

In the weight row, Alice's exact share is 500.5 and Bob's and Carol's are 250.25. Rounding down gives 500 + 250 + 250 = 1000, so 1 paise is left. Alice's remainder is the largest, so she gets it.

## 13. Layer 4: several payers

**What we tweak:** Layer 1's `PaidBy UserID` becomes `Paid []Share`, and the loop that made "everyone owes the payer" is replaced by two small functions.

The trip's second bill is groceries for ₹600, split equally. Bob paid ₹400 and Carol paid ₹200. Work out for each person what they paid minus what they owe. Positive means they should get money back; negative means they owe:

![Groceries ₹600 paid by Bob and Carol](assets/splitwise-expense-sharing-lld/03-multiple-payers.svg)

```diff
 type Expense struct {
 	ID     string
 	Total  Money
-	PaidBy UserID
+	Paid   []Share // several people can pay one bill
 	Owed   []Share
 	Debts  []Debt
 }
```

```diff
-	for _, s := range e.Owed {
-		if s.User != e.PaidBy && s.Amount > 0 {
-			e.Debts = append(e.Debts, Debt{From: s.User, To: e.PaidBy, Amount: s.Amount})
-		}
-	}
+	e.Debts = matchDebts(netPositions(e.Paid, e.Owed))
```

```go
// netPositions returns paid − owed for each person.
// Positive: should get money back. Negative: owes money. The values sum to zero.
func netPositions(paid, owed []Share) map[UserID]Money {
	net := make(map[UserID]Money)
	for _, s := range paid {
		net[s.User] += s.Amount
	}
	for _, s := range owed {
		net[s.User] -= s.Amount
	}
	return net
}

// matchDebts turns net amounts that sum to zero into debts.
// It pairs debtors with creditors in user-ID order. Each step settles at least
// one person, so k people with a nonzero net need at most k−1 debts.
func matchDebts(net map[UserID]Money) []Debt {
	var debtors, creditors []Share // amounts still to pay / still to receive
	for _, u := range sortedUsers(net) {
		if net[u] < 0 {
			debtors = append(debtors, Share{u, -net[u]})
		}
		if net[u] > 0 {
			creditors = append(creditors, Share{u, net[u]})
		}
	}

	var debts []Debt
	i, j := 0, 0
	for i < len(debtors) && j < len(creditors) {
		amount := min(debtors[i].Amount, creditors[j].Amount)
		debts = append(debts, Debt{From: debtors[i].User, To: creditors[j].User, Amount: amount})
		debtors[i].Amount -= amount
		creditors[j].Amount -= amount
		if debtors[i].Amount == 0 {
			i++
		}
		if creditors[j].Amount == 0 {
			j++
		}
	}
	return debts
}
```

With one payer this gives the same debts as Layer 1: the payer is the only creditor and everyone else is a debtor. Section 15 runs `matchDebts` again, over the whole group's balances, to suggest payments.

With two or more debtors and two or more creditors there can be several valid sets of debts. Sorting by user ID picks one and makes it repeatable. The expense saves that choice in `Debts`, so a later change to `matchDebts` cannot change how an old bill is undone.

> [!CAUTION]
> Splitting each payer's amount separately ("Bob's ₹400 split three ways, Carol's ₹200 split three ways") gives the same totals but four debts with fractions of a rupee: Alice → Bob ₹133.33, Carol → Bob ₹133.33, Alice → Carol ₹66.67, Bob → Carol ₹66.67. Netting first gives one debt and no rounding.

### Balances must cancel opposite debts

Groceries create Alice → Bob ₹200, but Bob already owes Alice ₹300 from dinner. Layer 1's `Add` would keep both entries. People expect one number per pair: Bob owes Alice ₹100.

**What we tweak:** `Add` first cancels against any debt in the opposite direction, and only the rest is added:

```go
// Add records that d.From owes d.To d.Amount more.
// If d.To already owes d.From, the two debts cancel first.
func (b *Balances) Add(d Debt) {
	back := b.owes[d.To][d.From] // what To already owes From
	if back >= d.Amount {
		b.set(d.To, d.From, back-d.Amount)
		return
	}
	b.set(d.To, d.From, 0)
	b.set(d.From, d.To, b.owes[d.From][d.To]+d.Amount-back)
}
```

`set` writes the amount, or deletes the entry when it is zero. Each pair now holds at most one direction:

| Before | Add | After |
|---|---|---|
| Bob → Alice 300 | Alice → Bob 200 | Bob → Alice 100 |
| Bob → Alice 300 | Alice → Bob 300 | nothing |
| Bob → Alice 300 | Alice → Bob 500 | Alice → Bob 200 |

## 14. Layer 5: payments and reading balances

**What we tweak:** nothing in `Balances`. A payment is one more call to `Add`.

Bob pays Alice ₹100 in cash. After that, Alice is ₹100 "ahead" with Bob, which is the same as Alice owing Bob ₹100. `Add` cancels that against Bob's ₹100 debt:

```go
// RecordPayment saves a payment that already happened. Bob paying Alice ₹100
// is the same as Alice now owing Bob ₹100, which cancels against Bob's debt.
func (g *Group) RecordPayment(p Payment) error {
	if p.ID == "" || p.Amount <= 0 || p.Amount > MaxTotal || p.From == p.To {
		return ErrInvalid
	}
	if !g.members[p.From] || !g.members[p.To] {
		return ErrNotMember
	}
	g.payments[p.ID] = p
	g.balances.Add(Debt{From: p.To, To: p.From, Amount: p.Amount})
	return nil
}
```

The payment is saved as its own record. It does not mark dinner as paid and does not change any expense.

Then Carol pays ₹300 for a taxi, split equally. Here is the whole trip so far, one record at a time:

![Trip balances after each record](assets/splitwise-expense-sharing-lld/04-balance-trace.svg)

Reading balances lists every entry in `owes`, plus each person's net amount: what they should receive in total, negative if they should pay.

```go
// Net returns what each person should receive overall (negative: should pay).
func (b *Balances) Net() map[UserID]Money {
	net := make(map[UserID]Money)
	for _, d := range b.Debts() {
		net[d.From] -= d.Amount
		net[d.To] += d.Amount
	}
	return net
}
```

| Person | Net | From the balances |
|---|---:|---|
| Alice | +₹200 | Carol owes her ₹200. |
| Bob | −₹100 | He owes Carol ₹100. |
| Carol | −₹100 | She owes Alice ₹200 and Bob owes her ₹100. |

Net amounts always sum to zero, because every debt subtracts from one person and adds the same amount to another.

## 15. Layer 6: simplifying debts

The trip's balances say Carol owes Alice ₹200 and Bob owes Carol ₹100. Paying them as recorded takes two payments and moves ₹300, and Carol receives ₹100 only to pass it on. Simplifying means finding a different set of payments that leaves everyone in the same final position.

### What a plan must keep

Only each person's net amount matters. Alice is owed ₹200 in total; Bob and Carol each owe ₹100 in total. Any set of payments in which every person receives minus pays exactly their net settles the group, whoever pays whom. That gives two things to minimize:

- **Payments.** Fewer transfers for people to make.
- **Money moved.** Creditors must receive the sum of positive nets (₹200 here), so no plan moves less. A plan where nobody both pays and receives moves exactly that. The raw debts move ₹300 because Carol does both.

### Greedy: match debtors to creditors

**What we tweak:** no new algorithm. `matchDebts` from Layer 4 runs on the whole group's net amounts instead of one bill's.

![Suggesting payments for the trip](assets/splitwise-expense-sharing-lld/05-simplify.svg)

How to simplify is a choice, so it sits behind an interface, like splitting:

```go
// A Simplifier turns net amounts (which sum to zero) into payments that settle everyone.
type Simplifier interface {
	Simplify(net map[UserID]Money) []Debt
}

// Greedy pairs debtors with creditors in user-ID order.
type Greedy struct{}

func (Greedy) Simplify(net map[UserID]Money) []Debt { return matchDebts(net) }

// SuggestPayments proposes payments that settle everyone. It changes nothing;
// when a member actually pays, the app calls RecordPayment.
func (g *Group) SuggestPayments(s Simplifier) []Debt {
	_, net := g.Balances()
	return s.Simplify(net)
}
```

Greedy has two guarantees:

- **At most k − 1 payments** for `k` people with a nonzero net. Each payment is the smaller of the current debtor's and creditor's amounts, so it brings at least one of them to zero. The last payment brings both to zero, because the nets sum to zero.
- **Least money moved.** A person is only ever a debtor or a creditor, never both, so the total paid is exactly the sum of positive nets.

The suggestion is computed on every read and never saved. The saved debts still say Bob owes Carol, which is what happened on the trip.

When both members pay as suggested, each payment goes through `RecordPayment`. Bob → Alice ₹100 adds Alice → Bob ₹100, a pair that had no debt. Carol → Alice ₹100 cuts Carol's debt to ₹100. The balances are now a cycle: Alice → Bob 100, Bob → Carol 100, Carol → Alice 100. Every net amount is zero, so the next suggestion is empty and the group is settled. Bob paid someone he had no direct debt to, which is why `RecordPayment` checks only membership and amount. The app shows people their net amounts and the suggestions, not the raw cycle.

### When greedy is not the fewest payments

`k − 1` is an upper bound, not the minimum. Five people with debtors A 8, B 7, C 5 and creditors X 12, Y 8:

| Step | Debtor left | Creditor left | Payment |
|---|---|---|---|
| 1 | A 8 | X 12 | A → X 8 |
| 2 | B 7 | X 4 | B → X 4 |
| 3 | B 3 | Y 8 | B → Y 3 |
| 4 | C 5 | Y 5 | C → Y 5 |

Four payments. But A owes exactly what Y is owed, so A → Y 8 settles both in one payment, and B → X 7, C → X 5 settle the rest: three payments. The saving came from {A, Y} summing to zero on its own.

A common interview version keeps two max-heaps, one of debtors and one of creditors. Each step pops the largest of each, pays the smaller amount, and pushes back the remainder. It does not find the saving either:

| Step | Largest debtor | Largest creditor | Payment | Pushed back |
|---|---|---|---|---|
| 1 | A 8 | X 12 | A → X 8 | X 4 |
| 2 | B 7 | Y 8 | B → Y 7 | Y 1 |
| 3 | C 5 | X 4 | C → X 4 | C 1 |
| 4 | C 1 | Y 1 | C → Y 1 | none |

Still four payments. The heap changes which pairs pay, not the count. So this design uses no heap: `Greedy` sorts once, and only `FewestPayments` lowers the count.

![Greedy versus fewest payments](assets/splitwise-expense-sharing-lld/06-fewest-payments.svg)

### The minimum is k minus the number of zero-sum groups

Draw a plan's payments as lines between people. People joined by lines form clusters, and money only moves inside a cluster, so each cluster's nets sum to zero. A cluster of `m` people needs at least `m − 1` lines to be connected. So a plan that splits the `k` people into `g` clusters makes at least `k − g` payments.

Greedy run inside each zero-sum group makes exactly `m − 1` payments for that group, reaching the bound. So:

```text
fewest payments = k − g,   g = the most disjoint groups whose nets each sum to zero
```

In the example, k = 5 and the best split is {A, Y} and {B, C, X}, so g = 2 and the minimum is 3. Finding `g` is NP-hard (it contains the subset-sum problem), so no fast exact algorithm is known. For the group sizes an expense app sees, an exact search over subsets is fine.

### Fewest payments with a subset DP

Line the people up in some order and keep a running sum of their nets. Each time the sum returns to zero, the people since the last zero form a zero-sum group. Panel 2 of the figure uses the order X, C, B, Y, A: the sum goes 12, 7, 0, 8, 0, so it closes two groups. The best line-up gives `g`.

Trying every order is `k!`. The DP uses one fact: the running sum after a set of people is just their total, whatever order they stood in. So whether the line hits zero at its last person depends only on *which* people are in line. For a set of people `mask`, `groups[mask]` is the most zeros any line-up of exactly those people can reach. To compute it, try each person in `mask` as the last one in line: the people before them reach at most `groups[mask without them]` zeros, and the last person adds one more if the whole set sums to zero.

```go
// FewestPayments finds the minimum number of payments. Its cost doubles with
// each person, so above MaxExact people with a nonzero net it falls back to Greedy.
type FewestPayments struct{}

const MaxExact = 20

func (FewestPayments) Simplify(net map[UserID]Money) []Debt {
	var users []UserID
	for _, u := range sortedUsers(net) {
		if net[u] != 0 {
			users = append(users, u)
		}
	}
	k := len(users)
	if k > MaxExact {
		return matchDebts(net)
	}
	full := 1<<k - 1

	// sum[mask] = total net of the people in mask.
	sum := make([]Money, full+1)
	for mask := 1; mask <= full; mask++ {
		lowest := bits.TrailingZeros(uint(mask))
		sum[mask] = sum[mask&(mask-1)] + net[users[lowest]]
	}

	// groups[mask] = most zero-sum groups the people in mask can be cut into.
	groups := make([]int, full+1)
	for mask := 1; mask <= full; mask++ {
		for i := 0; i < k; i++ {
			if mask&(1<<i) != 0 {
				groups[mask] = max(groups[mask], groups[mask&^(1<<i)])
			}
		}
		if sum[mask] == 0 {
			groups[mask]++
		}
	}

	// Walk back from everyone to recover a line-up that reaches that count.
	var order []UserID
	for mask := full; mask != 0; {
		closes := 0
		if sum[mask] == 0 {
			closes = 1
		}
		for i := 0; i < k; i++ {
			rest := mask &^ (1 << i)
			if mask&(1<<i) != 0 && groups[rest]+closes == groups[mask] {
				order = append(order, users[i]) // users[i] is last in line for mask
				mask = rest
				break
			}
		}
	}
	slices.Reverse(order)

	// Cut the line where the running sum hits zero and settle each group on its own.
	var debts []Debt
	group := make(map[UserID]Money)
	var running Money
	for _, u := range order {
		group[u] = net[u]
		running += net[u]
		if running == 0 {
			debts = append(debts, matchDebts(group)...)
			group = make(map[UserID]Money)
		}
	}
	return debts
}
```

`sum[mask]` reuses the sum without the lowest person: `mask&(mask-1)` clears the lowest set bit. On the example, the walk back finds the line-up X, C, B, Y, A, cuts it after B and after A, and returns B → X 7, C → X 5, A → Y 8.

The lab checks this against a brute force over every line-up on 400 random groups. It also checks that both simplifiers always settle everyone and move only the sum of positive nets.

The work is `2^k × k` steps and `2^k` entries:

| People with a nonzero net | Steps | Memory |
|---:|---:|---:|
| 10 | about 10 thousand | tiny |
| 20 | about 21 million | about 16 MB |
| 30 | about 32 billion | about 16 GB |

That is why `MaxExact` is 20. The same problem is [LeetCode 465, Optimal Account Balancing](https://leetcode.com/problems/optimal-account-balancing/).

### Choosing a simplifier

| Option | Payments | Cost | Use when |
|---|---|---|---|
| `Greedy` | at most k − 1 | sort, then one pass | Default for any group; stable and cheap on every read. |
| Exact pairs first, then greedy | fewer when some debtor owes exactly what a creditor is owed | one map lookup per person | Large groups. Fixes the A/Y example, but not zero-sum groups of three or more. |
| `FewestPayments` | the minimum | `2^k × k` | Up to 20 people with a nonzero net; cache the result until the group changes. |
| Keep existing pairs only | cancels cycles in the raw debts | graph walk | Members who refuse to pay people they never shared a bill with. |

Product decisions the interviewer may ask about:

- **Opt-in.** Simplifying can ask Bob to pay Alice when Bob only ever owed Carol. Splitwise makes it a per-group setting; without it, the app suggests paying the raw debts.
- **Read-only and recomputed.** Suggestions are a function of the current net amounts. They are never saved, so there is nothing to keep in sync. With `FewestPayments`, cache the result until the group changes, so repeated reads don't redo the search.
- **Suggestions can change.** One new ₹50 coffee changes the nets and can reshuffle every suggestion. The app presents them as "settle up" options, not promises. Sorting by user ID at least gives the same answer for the same balances.
- **Per currency.** With several currencies, nets and suggestions are computed per currency. Converting is a separate, explicit step.

## 16. Layer 7: deleting and editing expenses

**What we tweak:** `AddExpense`'s body moves into `apply`, and a matching `undo` adds each saved debt reversed. `Expense` gets a `Deleted` flag.

Suppose the groceries were entered by mistake, after Bob's payment and the taxi. Deleting them must not erase Bob's payment, because that money really moved. Undo adds the reverse of the debt groceries saved (Alice → Bob ₹200 becomes Bob → Alice ₹200). The result matches a replay of the trip without groceries:

![Deleting the groceries after Bob's payment](assets/splitwise-expense-sharing-lld/07-correction.svg)

```go
func (d Debt) Reverse() Debt {
	return Debt{From: d.To, To: d.From, Amount: d.Amount}
}

// apply and undo run with the lock held, after check has passed.
func (g *Group) apply(e *Expense) {
	e.Paid = append([]Share(nil), e.Paid...) // the caller can't change a saved expense
	e.Owed = append([]Share(nil), e.Owed...)
	e.Debts = matchDebts(netPositions(e.Paid, e.Owed))
	g.expenses[e.ID] = e
	for _, d := range e.Debts {
		g.balances.Add(d)
	}
}

func (g *Group) undo(e *Expense) {
	for _, d := range e.Debts {
		g.balances.Add(d.Reverse())
	}
	e.Deleted = true
}
```

`undo` uses the debts the expense saved, not a fresh `matchDebts`. If the matching rule changed since the bill was added, recomputing could pick different pairs and leave wrong balances behind.

An edit is a delete plus an add, done in one step. The new version is checked before anything changes, so a bad edit leaves the old expense in place:

```go
func (g *Group) EditExpense(oldID string, next Expense) error {
	old, ok := g.expenses[oldID]
	if !ok || old.Deleted {
		return ErrNotFound
	}
	if err := g.check(next); err != nil {
		return err // nothing has changed yet
	}
	g.undo(old)
	g.apply(&next)
	return nil
}
```

`check` is the one place an expense is validated:

```go
// check validates an expense against the group. It changes nothing.
func (g *Group) check(e Expense) error {
	if e.ID == "" || e.Total <= 0 || e.Total > MaxTotal {
		return ErrInvalid
	}
	for _, shares := range [][]Share{e.Paid, e.Owed} {
		for _, s := range shares {
			if !g.members[s.User] {
				return ErrNotMember
			}
			if s.Amount < 0 || s.Amount > e.Total {
				return ErrInvalid
			}
		}
		if sum(shares) != e.Total {
			return ErrInvalid
		}
	}
	return nil
}
```

```mermaid
stateDiagram-v2
    [*] --> Active: AddExpense [check passes] / apply its debts
    Active --> Deleted: DeleteExpense / add each saved debt reversed
    Active --> Deleted: EditExpense [new version passes check] / undo old, apply new
    Deleted --> Deleted: DeleteExpense [already deleted] / no change
```

The old expense is kept with `Deleted: true`, so the group's history still shows what was entered. There is no timestamp; see Activity feed in Extension Points. Payments have no states: once recorded, a payment is never changed. A refund is a new payment in the other direction.

Because balances are only a sum of saved debts, they can always be rebuilt. `Add` is order-independent for the final numbers, so the replay does not need the original order:

```go
// Rebuild recomputes balances from saved expenses and payments.
// It must equal the live balances; use it to check or repair them.
func (g *Group) Rebuild() []Debt {
	b := NewBalances()
	for _, e := range g.expenses {
		if !e.Deleted {
			for _, d := range e.Debts {
				b.Add(d)
			}
		}
	}
	for _, p := range g.payments {
		b.Add(Debt{From: p.To, To: p.From, Amount: p.Amount})
	}
	return b.Debts()
}
```

The lab's tests call `Rebuild` after every step of the trip and compare it with the live balances.

## 17. Layer 8: concurrency, retries and notifications

Two members can add bills to the trip at the same moment, and a phone on a bad network can send the same request twice. Three hazards follow:

- **Lost update:** two goroutines read `owes["Bob"]["Alice"]` and both write their own new value; one bill's debt disappears.
- **Half an expense:** a reader sees the expense saved but only some of its debts applied.
- **Double apply:** a retry after a lost response adds the same bill twice.

**What we tweak:** `Group` gets a mutex that every method takes. A method first checks everything, then applies, so a reader holding the lock sees all of a change or none of it. The client creates the expense ID, and a retry sends the same ID, so `AddExpense` can tell a retry from a new bill:

```diff
 type Group struct {
+	mu       sync.Mutex
 	ID       string
 	members  map[UserID]bool
 	expenses map[string]*Expense
 	payments map[string]Payment
 	balances *Balances
 }
```

```go
// AddExpense saves e and applies its debts. added is false when e.ID was
// already saved: the caller is retrying a request that already succeeded.
func (g *Group) AddExpense(e Expense) (added bool, err error) {
	g.mu.Lock()
	defer g.mu.Unlock()
	if _, done := g.expenses[e.ID]; done {
		return false, nil
	}
	if err := g.check(e); err != nil {
		return false, err
	}
	g.apply(&e)
	return true, nil
}
```

`RecordPayment`, `EditExpense` and `DeleteExpense` get the same lock and the same "already done?" check. `Balances` copies the debts and net amounts under the lock, so a caller never holds a map that another goroutine is changing.

> [!NOTE]
> A production retry check compares a hash of the request too. Then the same ID with different content is rejected instead of silently treated as done.

One lock per group is enough. Expense apps have small groups and few writes per second per group, and the lock is held only for map updates, never for I/O. Different groups never share a lock. Per-pair locks would not help: one bill touches several pairs, so it would need several locks in a fixed order, and readers could still see half a bill.

### The service: split outside the lock, notify after it

`ExpenseService` does the work that needs no group state before taking the lock, and the slow work after releasing it:

```go
func (s *ExpenseService) AddExpense(req AddExpenseRequest) error {
	group, err := s.groups.Get(req.GroupID)
	if err != nil {
		return err
	}
	owed, err := req.Split.Split(req.Total)
	if err != nil {
		return err
	}
	added, err := group.AddExpense(Expense{ID: req.ExpenseID, Description: req.Description,
		Total: req.Total, Paid: req.Paid, Owed: owed})
	if err != nil {
		return err
	}
	if added { // a retry does not notify twice
		s.notifier.Notify(group.ID, "expense added", req.ExpenseID)
	}
	return nil
}
```

```mermaid
sequenceDiagram
    participant C as Client
    participant S as ExpenseService
    participant P as Splitter
    participant G as Group
    participant N as Notifier
    C->>S: AddExpense(req with client-made ExpenseID)
    S->>P: Split(total)
    P-->>S: owed []Share
    S->>G: AddExpense(expense)
    Note over G: lock, skip if ID seen, check, matchDebts, apply, unlock
    G-->>S: added = true
    S->>N: Notify("expense added")
    S-->>C: ok
```

A notification failure does not undo the expense. In memory, that is all we need. In a database there is a gap: the process can crash after the commit and before `Notify`. The fix is an outbox: insert a "notify" row in the same transaction as the expense, and let a worker send it and retry on failure.

```mermaid
stateDiagram-v2
    [*] --> Pending: expense committed / outbox row in the same transaction
    Pending --> Sending: worker claims row
    Sending --> Sent: provider accepts / mark done
    Sending --> Pending: temporary failure [retries left] / back off
    Sending --> Failed: permanent failure or no retries left / keep error
```

A worker that crashes after the provider accepted a message will send it again. Use the provider's idempotency key where it exists.

### The same design in a database

| In memory | In a database |
|---|---|
| `Group.mu` | One transaction per change, locking the group row (`SELECT ... FOR UPDATE`) or checking a version column |
| `expenses` map | `expenses`, `expense_shares`, `expense_debts` tables |
| `Balances.owes` | `balances(group_id, from_user, to_user, amount)` rows, updated in the same transaction |
| `if _, done := g.expenses[e.ID]` | Unique key on `(group_id, expense_id)` |
| `Notify` after unlock | Outbox row in the same transaction, sent by a worker |
| `Rebuild` | A nightly job that sums `expense_debts` and payments and compares with `balances` |

## 18. Key Design Decisions and Rejected Alternatives

### Balances are derived from records

**Chosen:** save expenses and payments; keep `Balances` as a running sum that `Rebuild` can recompute.

**Rejected: store only balances.** Fast, but nobody can explain why Bob owes ₹200, and an expense cannot be deleted because its effect is mixed into the totals.

**Rejected: recompute balances from all records on every read.** Correct, but each read scans the whole history.

### Each expense saves its debts

**Chosen:** `Expense.Debts` holds the debts made when it was added; `undo` reverses exactly those.

**Rejected: recompute debts at delete time.** If `matchDebts` or a split rule changed since then, the recomputed debts differ and the balances drift.

### One lock per group

**Chosen:** a mutex (or a row lock in a database) per group; check everything, then apply.

**Rejected: a global lock.** Correct, but every group in the app waits on every other.

**Rejected: a lock per pair.** One bill touches several pairs, which needs ordered multi-locking, and readers can still see half a bill.

### Simplify is a suggestion

**Chosen:** `SuggestPayments` runs a `Simplifier` on net amounts at read time and saves nothing.

**Rejected: rewrite saved debts into the simplified form.** The record of who owes whom from which bill is lost, and an undo would no longer match.

### Greedy by default, exact on request

**Chosen:** `Greedy` for every group; `FewestPayments` for groups with up to 20 people who owe or are owed, falling back to `Greedy` above that.

**Rejected: always exact.** The search doubles with each person; at 30 people it needs about 16 GB.

**Rejected: largest-first with two heaps.** Common in interviews, but it is still a heuristic: it makes four payments on the example where three suffice. The sort-once greedy has the same k − 1 bound with no push back.

### Integer paise

**Chosen:** `Money` is `int64` paise, with largest-remainder rounding at split time.

**Rejected: `float64` rupees.** Sums drift and nobody owns the leftover paise.

## 19. Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| ₹10 split three ways | `splitByWeight` gives 334, 333, 333; ties go to the smaller user ID. |
| Percentages add to 99.99% | `PercentSplit` rejects: basis points must sum to exactly 10,000. |
| Exact amounts add to more than the bill | `ExactSplit` rejects; `check` would reject it again. |
| Paid amounts do not add up to the bill | `check` rejects before any map changes. |
| A share names a non-member | `check` returns `ErrNotMember`; nothing changes. |
| Retry after a lost response | Same expense ID: `AddExpense` returns `added = false`. No second debt, no second notification. |
| Two members add bills at the same time | The group lock runs them one after the other; both apply. Tested with 50 goroutines under `-race`. |
| Bob pays more than he owes | `Add` cancels his debt and the rest flips: Alice owes Bob the extra. |
| Payment between two people with no direct debt | Allowed. It follows a suggestion; net amounts stay correct. |
| Raw debts form a cycle with every net at zero | Both simplifiers suggest nothing; the group is settled. |
| Simplify for more than 20 people with a nonzero net | `FewestPayments` falls back to `Greedy`: at most k − 1 payments. |
| A new expense arrives while members look at suggestions | Suggestions are recomputed from the new nets; old ones were never saved. |
| Delete a bill after someone paid part of it | Reverse the bill's saved debts; the payment stays (figure in section 16). |
| Edit with an invalid new version | `check` fails before `undo`, so the old expense still counts. |
| Delete the same expense twice | The second call sees `Deleted` and changes nothing. |
| Balances disagree with records after a bug | `Rebuild` from expenses and payments; replace the balances. |
| A member wants to leave with a nonzero net | Block removal until their net is zero; never delete their debts. |
| Very large amounts | `MaxTotal` (10¹² paise) and `maxWeight` (10⁶) keep `total * weight` inside `int64`. |

## 20. Extension Points

| Extension | What changes |
|---|---|
| Several currencies | Balances keyed by `(currency, from, to)`; `Net` and `SuggestPayments` run per currency. Converting needs an explicit FX record with both amounts and the rate. |
| Split by item | A new `ItemSplit` type implementing `Splitter`. `Group` and `Balances` are untouched. |
| Recurring bills | A scheduler calls `AddExpense` with a stable ID per occurrence, such as `rent-2026-10`. A retry stays safe. |
| Simplify without new pairs | A `Simplifier` that only cancels cycles in the raw debts, for members who won't pay strangers. |
| Cheaper near-minimum for big groups | A `Simplifier` that first pairs each debtor with a creditor owed the exact same amount, then runs greedy. |
| Pay inside the app | A payment-gateway workflow (pending, succeeded, failed). `RecordPayment` is called only after success. |
| Activity feed | Add a `CreatedAt` to expenses and payments, or a per-group sequence number, and list records in that order. |
| Notifications per channel | Split `Notifier` into push, email and SMS implementations behind the same interface. |

## 21. Staff-Level Summary

```text
WRITE   Client ──► ExpenseService ──► Splitter        Strategy; pure, outside the lock
                        │
                        ▼
                      Group                          Aggregate; one lock: check, then apply
                        │  expenses + payments ──Rebuild──► Balances (one direction per pair)
                        ▼
                    Notifier                         Observer; after unlock, outbox in a database

READ    Group.Balances ──► net amounts ──► Simplifier    Strategy; Greedy or FewestPayments
                                                         suggestions only, never saved
```

### Invariants

1. **Exact totals.** Every expense has `sum(Paid) == sum(Owed) == Total`, in integer paise.
2. **Saved debts.** An expense's saved `Debts` reproduce each person's paid − owed for that bill.
3. **Replayable balances.** Balances always equal a replay of non-deleted expenses and all payments.
4. **One direction per pair.** Each pair holds at most one direction of debt, and net amounts sum to zero.
5. **All or nothing.** A change to a group applies completely or not at all, and a retried ID applies once.
6. **Read-only suggestions.** Suggesting payments never writes, keeps every net amount, and moves only the sum of positive nets.
7. **Payments stay.** Deleting an expense never changes a payment.

### Sources

- [Splitwise LLD problem statement](https://github.com/ashishps1/awesome-low-level-design/blob/main/problems/splitwise.md): the common interview requirements.
- [Splitwise: what is "simplify debts"?](https://kb.splitwise.com/balances-and-expenses/what-is-simplify-debts): the product behavior that section 15 implements as a suggestion.
- [LeetCode 465, Optimal Account Balancing](https://leetcode.com/problems/optimal-account-balancing/): the fewest-payments problem from section 15.
