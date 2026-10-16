# Splitwise / Expense Sharing LLD

## 1. Interview Positioning

- Money: how do you split ₹10 three ways so that no paise is lost or made up?
- Records: what do you save, and what do you compute from it?
- Payers: how do you turn an expense that two people paid into debts?
- Simplify: how few payments can settle a group, and what does it cost to find the minimum?
- Undo: how do you delete an expense after someone already paid?
- Concurrency: two members add expenses at once, and a phone retries. What keeps the balances right?

**Staff signal:** The candidate states each guarantee with its assumptions, and shows the input on which the obvious design fails.

## 2. What Are We Designing?

> Design an expense-sharing app. Members of a group add expenses, choose how to split them, record payments to each other, see the balances of who owes whom, and get a short list of payments that settles everyone.

The design is the expense core of one process: groups, expenses, split rules, payments, balances and suggested payments. It leaves out accounts, payment gateways, receipts, currency exchange and the storage engine.

![The components of the expense app](assets/splitwise-expense-sharing-lld/00-components.svg)

A member calls `ExpenseService` for each write, and reads balances and suggestions from the `Group`. Layers 1 to 9 derive each box.

One example runs through the note: a trip group with Alice, Bob and Carol. Alice pays ₹900 for dinner, and the three split it equally. The app keeps three separate facts about it:

![Dinner ₹900: paid, owed, debts](assets/splitwise-expense-sharing-lld/01-three-facts.svg)

| Action | What it does | Writes? |
|---|---|---|
| `AddExpense` | Accept an expense, split it, add its debts to the balances. | Yes |
| `RecordPayment` | Record money one member paid another outside the app. | Yes |
| `DeleteExpense` / `EditExpense` | Undo the debts of an expense, and add a corrected expense for an edit. Payments stay. | Yes |
| `Balances` | Return who owes whom and the net amount of each person. | No |
| `SuggestPayments` | Return a short list of payments that settles everyone. | No |

## 3. Glossary

| Term | Meaning in this design |
|---|---|
| Paise | The unit of `Money`. ₹1 is 100 paise, so every amount is an integer. |
| Share | The part of one person in an expense: what they paid, or what they owe. |
| Debt | One person owes another person an amount: `From` owes `To`. |
| Net amount | What a person paid minus what they owe, over all records. A positive net means the group owes that person. |
| Balances | The current debts between pairs. The group updates them when a record arrives. |
| Settle | Bring every net amount to zero with payments. |
| Suggestion | A list of payments that settles everyone. The app computes it on read and saves nothing. |
| Zero-sum group | A set of people whose net amounts add up to zero. Each set can settle on its own. |

## 4. Clarifying Questions

| Question | What it changes |
|---|---|
| Can several people pay one expense? | Yes. `Expense` holds `Paid []Share`, and debts come from the paid − owed of each person. Layer 4. |
| Can the payer be outside the split? | Yes. Payers and people who owe are separate lists. Both must be group members. |
| How is ₹10 split three ways? | Integer paise. Leftover paise go by largest remainder, ties by user ID. Layers 2 and 3. |
| Is "simplify debts" a rewrite or a suggestion? | A suggestion computed on read. Saved debts stay as they were, so they can be explained. Layer 6. |
| Must simplify find the fewest payments? | Greedy (at most k − 1) by default; an exact search for groups with up to 20 people who owe or are owed. Layer 9. |
| May simplify ask someone to pay a person they never shared an expense with? | If not, simplify is off for that group, or a simplifier that only cancels cycles in existing debts is used. |
| Can an expense be edited after someone has paid? | Yes. Each expense keeps its own debts so it can be undone exactly. Payments never change. Layer 7. |
| Can two members add expenses at the same time? | Yes. Changes to one group run one at a time; different groups never wait for each other. Layer 8. |

**Assumptions:** the app moves no money; members are registered; each group uses one currency (INR, stored as paise); amounts are positive integers; the client makes expense and payment IDs.

## 5. Requirements and Use Cases

| Requirement | Primary use case | Observable result |
|---|---|---|
| Split an expense by a rule | Alice pays ₹900 for dinner, split equally among three. | Bob and Carol each owe Alice ₹300. |
| Exact rounding | ₹10 is split three ways. | The shares are 334, 333 and 333 paise. They add up to 1000. |
| Several payers on one expense | Bob pays ₹400 and Carol pays ₹200 for ₹600 of groceries, split equally. | Alice owes Bob ₹200. Carol owes nothing. |
| Record a payment | Bob pays Alice ₹100 outside the app. | Bob's debt to Alice goes down by ₹100. |
| Show balances | A member opens the group. | The app shows who owes whom and each net amount. The read changes nothing. |
| Suggest payments | The group wants to settle. | A short list of payments brings every net amount to zero. The app saves nothing. |
| Delete or edit an expense | An expense has the wrong total. | The app reverses the debts of that expense. Payments stay. |
| Concurrent adds | Two members add expenses at the same moment. | Both expenses count in full. |
| Safe retry | A phone sends the same expense request two times. | The second request changes nothing. |

**Try it yourself:** sketch the classes and their operations, then read on.

## 6. Layer 1: One Payer, Equal Split

**Requirement:** Alice pays ₹900 for dinner, split equally. Bob and Carol each owe Alice ₹300.

**First attempt: a balance field on each user.** `User.Balance` holds what the user owes in total.

```text
group    expense                 Bob.Balance
trip     dinner, Alice paid      -300
flat     rent, Alice paid        -500

Bob.Balance = -800. Owed to whom, and in which group?
```

**Fails because:** one number per user cannot say which group a debt belongs to, or who the debt is owed to. That breaks Show balances, which must say who owes whom inside one group.

**Invariant (safety):** each debt belongs to one group and names both people, and the balances of a group equal the sum of the debts of its records.

**Smallest change:** a `Group` that owns its expenses and its `Balances`, and an `Expense` that saves the debts it created:

```go
type Expense struct {
	ID     string
	Total  Money
	PaidBy UserID // Teaching version: Layer 4 replaces this.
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

`Balances` is a two-level map: `owes["Bob"]["Alice"]` is what Bob owes Alice. After the dinner it holds Bob → Alice 30000 and Carol → Alice 30000 (paise). The expense says why a debt exists, and the balances answer "who owes whom" without a read of every expense. Layer 7 uses the saved debts to undo an expense.

> [!IMPORTANT]
> **P1. Keep each number at the scope of the question that it answers.** Holds when each question has one scope: "who owes whom" is about one group, not one user.

## 7. Layer 2: Rounding to the Paise

**Requirement:** ₹10 is split three ways. The shares add up to exactly 1000 paise.

**First attempt: give each person `total / n`.**

```text
total    1000 paise, 3 people
each     1000 / 3 = 333
sum      333 + 333 + 333 = 999
```

**Fails because:** one paise is lost, which breaks Exact rounding. A `float64` does not help: `0.1 + 0.2 != 0.3` in binary, and a rule must still decide who gets the leftover paise.

**Invariant (safety):** the shares of an expense add up to its total, and the same input always gives the same shares.

**Smallest change:** round everyone down, then give the leftover paise out one at a time, in user-ID order:

![₹10 split three ways in paise](assets/splitwise-expense-sharing-lld/02-rounding.svg)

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

The leftover is always fewer paise than people, so nobody gets more than one extra paise. The sort by user ID makes a replay of the same expense give the same shares.

> [!IMPORTANT]
> **P2. Store money as integers of the smallest unit, and give out the leftover units by a fixed rule.** Holds when the currency has a smallest unit, and every replay must give the same split.

## 8. Layer 3: More Split Rules

**Requirement:** a member splits by exact amounts, by percent, or by shares ("Alice 2, Bob 1, Carol 1"). Each rule gives shares that add up to the total.

**First attempt: each rule rounds on its own.** The percent rule rounds each `total × percent` to the nearest paise.

```text
total     1000 paise
percent   33.34%   33.33%   33.33%
exact     333.4    333.3    333.3
rounded   333      333      333      sum 999
```

**Fails because:** one paise is lost again, which breaks Exact rounding. Each rule that rounds on its own needs its own fix for the leftover.

**Invariant (safety):** every `Splitter` returns shares that are nonnegative and add up to the total, or an error.

**Smallest change:** the interface `Splitter`, one type for each rule, and one helper `splitByWeight` that does all the rounding. Equal is every weight 1, and percent is weights that add up to 10,000 basis points:

```go
type EqualSplit struct{ Users []UserID }
type ExactSplit struct{ Amounts map[UserID]Money }
type PercentSplit struct{ Percents map[UserID]int64 } // basis points: 3333 = 33.33%
type WeightSplit struct{ Weights map[UserID]int64 }   // "2 shares, 1 share, 1 share"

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

`maxWeight` is 1,000,000 and `MaxTotal` is 10¹² paise, so `total * weight` stays under 10¹⁸ and fits in `int64`. Each rule is a few lines on top of the helper:

```go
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
```

`WeightSplit` passes its weights straight through. `EqualSplit` gives each user the weight 1 and rejects a user listed twice. `ExactSplit` divides nothing: it checks that every amount is nonnegative and that the amounts add up to the total.

| Rule | Input | Total | Shares |
|---|---|---:|---|
| Equal | everyone | 1000 | 334, 333, 333 |
| Exact | 500, 300, 200 | 1000 | 500, 300, 200 |
| Percent | 33.34%, 33.33%, 33.33% | 1000 | 334, 333, 333 |
| Weight | 2 : 1 : 1 | 1001 | 501, 250, 250 |

### Your turn

The weight row splits 1001 paise as 2 : 1 : 1. Why does Alice get 501 and not Bob or Carol?

<details><summary>Answer</summary>The exact shares are 500.5, 250.25 and 250.25. Rounded down they give 500 + 250 + 250 = 1000, so 1 paise is left. Alice's remainder (0.5) is the largest, so she gets it.</details>

> [!IMPORTANT]
> **P3. Round in one place, and let each rule only supply weights.** Holds when every rule can be written as weights over the same people.

## 9. Layer 4: Several Payers

**Requirement:** groceries cost ₹600, split equally. Bob paid ₹400 and Carol paid ₹200. Alice owes Bob ₹200, and Carol owes nothing.

**First attempt: split each payer's amount on its own.**

```text
Bob's 400 / 3     Alice -> Bob 133.33    Carol -> Bob 133.33
Carol's 200 / 3   Alice -> Carol 66.67   Bob -> Carol 66.67
```

**Fails because:** the totals are right, but four debts with fractions of a rupee replace one debt of ₹200. That breaks Several payers and Exact rounding.

**Invariant (safety):** the saved debts of an expense give each person exactly their paid − owed for that expense.

**Smallest change:** `Expense.Paid []Share` replaces `PaidBy`, and two functions replace the loop of Layer 1. `netPositions` computes paid − owed, and `matchDebts` pairs debtors with creditors:

![Groceries ₹600 paid by Bob and Carol](assets/splitwise-expense-sharing-lld/03-multiple-payers.svg)

```diff
-	PaidBy UserID
+	Paid   []Share // several people can pay one expense
...
-	for _, s := range e.Owed { ... }
+	e.Debts = matchDebts(netPositions(e.Paid, e.Owed))
```

```go
// netPositions returns paid − owed for each person. The values sum to zero.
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

// matchDebts turns net amounts that sum to zero into debts. It pairs debtors
// with creditors in user-ID order. Each step settles at least one person, so
// k people with a nonzero net need at most k−1 debts.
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

With one payer this gives the debts of Layer 1. With two or more debtors and two or more creditors, several sets of debts are valid. The sort by user ID picks one, and the expense saves that choice in `Debts`.

### Balances must cancel opposite debts

Groceries add Alice → Bob ₹200, but Bob already owes Alice ₹300 from dinner. People expect one number per pair: Bob owes Alice ₹100. So `Add` first cancels against a debt in the other direction:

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

`set` writes the amount, or deletes the entry when it is zero.

| Before | Add | After |
|---|---|---|
| Bob → Alice 300 | Alice → Bob 200 | Bob → Alice 100 |
| Bob → Alice 300 | Alice → Bob 300 | nothing |
| Bob → Alice 300 | Alice → Bob 500 | Alice → Bob 200 |

> [!IMPORTANT]
> **P4. Net first, then match.** Holds when only the final position of each person matters, not which payer covered whom.

## 10. Layer 5: Payments and Balances

**Requirement:** Bob pays Alice ₹100 in cash. His debt to Alice goes down by ₹100, and the dinner expense stays as it was.

**First attempt: a payment marks the expense that it pays as settled.**

```text
dinner          Bob -> Alice 300
Bob pays 100    which expense is settled? 100 is a third of one debt
delete dinner   the payment goes with it, but the ₹100 really moved
```

**Fails because:** a partial payment cannot mark an expense, and a payment tied to an expense disappears when that expense is deleted. That breaks Record a payment and Delete or edit.

**Invariant (safety):** a payment is its own record. No later change to an expense changes a payment.

**Smallest change:** `Payment` and `Group.RecordPayment`. A payment of ₹100 from Bob to Alice has the same effect as a new debt of ₹100 from Alice to Bob, so a payment is one more call to `Add`:

```go
// RecordPayment saves a payment that already happened.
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

Then Carol pays ₹300 for a taxi, split equally. Here is the trip so far, one record at a time:

![Trip balances after each record](assets/splitwise-expense-sharing-lld/04-balance-trace.svg)

A read of the balances lists every entry in `owes`. `Net` subtracts each debt from `From` and adds it to `To`, so after the taxi the nets are Alice +₹200, Bob −₹100 and Carol −₹100. Net amounts always add up to zero, because every debt takes an amount from one person and adds it to another.

> [!IMPORTANT]
> **P5. Record what happened as its own record, and never edit an old record to show a later event.** Holds when a later correction must not erase an event that really happened.

## 11. Layer 6: Suggested Payments

**Requirement:** the trip wants to settle. A short list of payments brings every net amount to zero, and the app saves nothing.

**First attempt: pay the debts as recorded.**

```text
debts now       Carol -> Alice 200,  Bob -> Carol 100
payments        2
money moved     300
Carol           gets 100 from Bob, only to pass it on to Alice
```

**Fails because:** Carol both pays and receives, so ₹100 moves two times. That breaks Suggest payments, which asks for a short list.

Only the net amount of each person matters: Alice +200, Bob −100, Carol −100. Any payments in which every person receives minus pays exactly their net settles the group. Creditors must receive the sum of positive nets, so no plan moves less than ₹200.

**Invariant (safety):** a suggestion keeps every net amount, moves only the sum of positive nets, and writes nothing.

**Smallest change:** the interface `Simplifier`, the strategy `Greedy`, and `Group.SuggestPayments`. `Greedy` runs `matchDebts` from Layer 4 on the net amounts of the whole group:

![Suggested payments for the trip](assets/splitwise-expense-sharing-lld/05-simplify.svg)

```go
type Simplifier interface {
	Simplify(net map[UserID]Money) []Debt
}

// Greedy pairs debtors with creditors in user-ID order.
type Greedy struct{}

func (Greedy) Simplify(net map[UserID]Money) []Debt { return matchDebts(net) }

// SuggestPayments proposes payments that settle everyone. It changes nothing;
// when a member pays, the app calls RecordPayment.
func (g *Group) SuggestPayments(s Simplifier) []Debt {
	_, net := g.Balances()
	return s.Simplify(net)
}
```

Greedy makes at most k − 1 payments for k people with a nonzero net. Each payment is the smaller of two amounts, so it brings at least one person to zero, and the last one brings both to zero. A person is only a debtor or only a creditor, so the money moved is exactly the sum of positive nets.

When both members pay as suggested, Bob → Alice ₹100 adds Alice → Bob ₹100 to a pair that had no debt. The balances become a cycle: Alice → Bob 100, Bob → Carol 100, Carol → Alice 100. Every net is zero, so the next suggestion is empty. This is why `RecordPayment` checks only membership and amount.

> [!IMPORTANT]
> **P6. Compute a suggestion on read, and never save it.** Holds when the suggestion is a function of the current state, and each write can change it.

## 12. Layer 7: Delete and Edit

**Requirement:** the groceries were entered by mistake, after Bob's payment and the taxi. The app reverses the debts of the groceries, and Bob's payment stays.

**First attempt: recompute the debts of the expense at delete time.** The pairs depend on the sort in `matchDebts`, and a later release changes that sort.

```text
expense    Alice paid 300, Bob paid 300; A, B, C, D owe 150
release 1  saved:    C -> A 150,  D -> B 150
release 2  undone:   D -> A 150,  C -> B 150
after      C owes A, D owes B, A owes D, B owes C: 150 each
```

**Fails because:** the nets are right, but four pair balances show debts that no record created. That breaks Delete or edit, which must reverse only the debts of that expense.

**Invariant (safety):** the balances always equal a replay of the debts of the expenses that are not deleted, plus all payments.

**Smallest change:** the body of `AddExpense` moves into `apply`, an `undo` adds each saved debt reversed, and `Expense` gets a `Deleted` flag:

![Delete of the groceries after Bob's payment](assets/splitwise-expense-sharing-lld/07-correction.svg)

```go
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

An edit is a delete plus an add, in one step. The new version passes `check` before anything changes, so a bad edit leaves the old expense in place:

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

`check` is the one place where an expense is validated: a nonempty ID, a total in range, members only, and `Paid` and `Owed` that each add up to the total. Because the balances are only a sum of saved debts, `Rebuild` can always recompute them, in any order:

```go
// Rebuild recomputes balances from saved expenses and payments.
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

The lab calls `Rebuild` after every step of the trip and compares it with the live balances.

> [!IMPORTANT]
> **P7. Save the effect of each record, so that you can undo exactly that effect.** Holds when the rule that computed the effect can change later.

## 13. Layer 8: Concurrent Adds and Retries

**Requirement:** two members add expenses to the trip at the same moment, and a phone on a bad network sends the same request two times. Both expenses count in full, and the retry counts once.

**First attempt: no lock, and the server makes each expense ID.**

```text
goroutine 1   read owes[Bob][Alice] = 300
goroutine 2   read owes[Bob][Alice] = 300
goroutine 1   write 300 + 100 = 400
goroutine 2   write 300 + 50  = 350     the ₹100 is lost
```

**Fails because:** one update overwrites the other, which breaks Concurrent adds. A reader can also see an expense saved with only some of its debts applied. And a retry after a lost reply gets a new ID, so it adds the same expense two times, which breaks Safe retry.

**Invariant (safety):** a change to a group applies in full or not at all, and one expense ID applies once.

**Smallest change:** a mutex in `Group` that every method takes, a check before each change, and an expense ID that the client makes. A retry sends the same ID:

```go
// AddExpense saves e and applies its debts. added is false when e.ID was
// already saved: the caller retries a request that already succeeded.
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

`RecordPayment`, `EditExpense` and `DeleteExpense` take the same lock and do the same "already done?" check. `Balances` copies the debts and the net amounts under the lock, so a caller never holds a map that another goroutine changes. A production retry check also compares a hash of the request, so the same ID with other content is rejected.

`ExpenseService` splits before it takes the lock, and notifies after it:

```go
// ExpenseService.AddExpense, after it found the group:
owed, err := req.Split.Split(req.Total) // no lock: a split reads no group state
...
added, err := group.AddExpense(Expense{ID: req.ExpenseID, Total: req.Total, Paid: req.Paid, Owed: owed})
...
if added { // a retry does not notify two times
	s.notifier.Notify(group.ID, "expense added", req.ExpenseID)
}
```

![Add an expense](assets/splitwise-expense-sharing-lld/08-add-expense.svg)

A failed notification in step 6 does not undo the expense. In a database, a crash between steps 5 and 6 loses the notification. The fix is an outbox: insert a "notify" row in the same transaction as the expense, and let a worker send it and retry. A worker that crashes after the provider accepted a message sends it again, so use the idempotency key of the provider where one exists.

> [!IMPORTANT]
> **P8. One lock per aggregate: check everything, then apply.** Holds when one change touches several fields of one aggregate, and each aggregate gets few writes per second.

## 14. Layer 9: Fewest Payments (optional)

**Requirement:** five people have debtors A 8, B 7, C 5 and creditors X 12, Y 8. The group wants the fewest payments that settle everyone.

**First attempt: greedy in user-ID order.**

```text
step   debtor left   creditor left   payment
1      A 8           X 12            A -> X 8
2      B 7           X 4             B -> X 4
3      B 3           Y 8             B -> Y 3
4      C 5           Y 5             C -> Y 5
```

**Fails because:** A owes exactly what Y is owed, so A → Y 8, B → X 7 and C → X 5 settle everyone in three payments. Greedy makes four. A greedy with two max-heaps (largest debtor pays largest creditor) also makes four on this input: A → X 8, B → Y 7, C → X 4, C → Y 1. The trace shows that greedy is not minimal; k − 1 is only an upper bound.

![Greedy versus fewest payments](assets/splitwise-expense-sharing-lld/06-fewest-payments.svg)

Draw the payments of a plan as lines between people. Money moves only inside a connected cluster, so the nets of each cluster add up to zero. A cluster of `m` people needs at least `m − 1` lines, and greedy inside one zero-sum group makes exactly `m − 1`. So:

```text
fewest payments = k − g
g = the most disjoint groups whose nets each add up to zero
```

In the example, k = 5 and the best split is {A, Y} and {B, C, X}, so g = 2 and the minimum is 3. The search for `g` is NP-hard (it contains subset sum), so an exact search is only for small groups.

**Invariant (safety):** `FewestPayments` returns exactly k − g payments for up to `MaxExact` people with a nonzero net, and falls back to `Greedy` above that.

**Smallest change:** a second `Simplifier`, `FewestPayments`, with a subset DP. Line the people up and keep a running sum; each time it returns to zero, the people since the last zero form a zero-sum group. The sum after a set of people does not depend on their order, so `groups[mask]` is the most zeros that any line-up of the people in `mask` can reach:

```go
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

	sum := make([]Money, full+1) // sum[mask] = total net of the people in mask
	for mask := 1; mask <= full; mask++ {
		lowest := bits.TrailingZeros(uint(mask))
		sum[mask] = sum[mask&(mask-1)] + net[users[lowest]]
	}

	groups := make([]int, full+1) // most zero-sum groups that mask can be cut into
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

	var order []UserID // walk back from everyone to recover a line-up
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

	var debts []Debt // cut where the running sum is zero; settle each group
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

On the example, the walk back finds the line-up X, C, B, Y, A, cuts it after B and after A, and returns B → X 7, C → X 5, A → Y 8. The work is `2^k × k` steps and `2^k` entries.

At 10 people that is about 10 thousand steps; at 20, about 21 million steps and 16 MB; at 30, about 32 billion steps and 16 GB. That is why `MaxExact` is 20. The same problem is [LeetCode 465, Optimal Account Balancing](https://leetcode.com/problems/optimal-account-balancing/).

> [!IMPORTANT]
> **P9. Prove a bound first, and search exactly only below a size cap.** Holds when the exact problem is NP-hard, and a cheap method meets the bound for most inputs.

## 15. How We Derive the Entities

**Nouns:** member, group, expense, splitter, payment, balances, simplifier; from the requirements: share, debt, money, user ID, payer, participant, equal split, exact split, percent split, weight split, greedy, fewest payments, expense service, add expense request, group store, memory store, notifier.

| Noun | Becomes | Reason |
|---|---|---|
| Group | Entity → `Group` | Layers 1 and 8: owns members, expenses, payments and balances under one lock. Without it, a debt has no group, and one expense can apply in part. |
| Expense | Entity → `Expense` | Layers 1 and 7: the saved record of one expense, with an ID. Without it, nothing explains a debt or undoes it. |
| Splitter | Interface → `Splitter` | Layer 3: a strategy, one type for each split rule. Its output `[]Share` is saved, so a later rule change cannot change an old expense. |
| Equal split | Implementation → `EqualSplit` | Implements `Splitter`: the same share for each user. |
| Exact split | Implementation → `ExactSplit` | Implements `Splitter`: a fixed amount for each user. |
| Percent split | Implementation → `PercentSplit` | Implements `Splitter`: a percent for each user, in basis points. |
| Weight split | Implementation → `WeightSplit` | Implements `Splitter`: shares in proportion to a weight for each user. |
| Share | Value Object → `Share` | Layer 2: `{User, Amount}`. Without it, paid and owed amounts have no common type. |
| Debt | Value Object → `Debt` | Layer 1: `{From, To, Amount}`. Without it, an expense cannot save what it created. |
| Balances | Derived → `Balances` | Layer 5: the current debt for each pair. `Rebuild` can recompute it from expenses and payments. |
| Payment | Entity → `Payment` | Layer 5: a record with an ID that money moved. Without it, a delete erases money that really moved. |
| Simplifier | Interface → `Simplifier` | Layer 6: a strategy that turns net amounts into suggested payments. |
| Greedy | Implementation → `Greedy` | Implements `Simplifier`: at most k − 1 payments for k people. |
| Fewest payments | Implementation → `FewestPayments` | Implements `Simplifier`: the minimum number of payments, with a fall back to `Greedy` above 20 people. |
| Expense service | Entity → `ExpenseService` | Layer 8: the split runs before the group lock, and the notification after it. Without it, `Group` calls slow code under its lock. |
| Add expense request | Value Object → `AddExpenseRequest` | Layer 8: what a client sends, with a client-made expense ID. Without the ID, a retry adds a second expense. |
| Group store | Interface → `GroupStore` | A port that finds a group by ID. Storage stays outside the group. |
| Memory store | Implementation → `MemoryStore` | Implements `GroupStore`: groups in memory. |
| Money | Value Object → `Money` | Layer 2: `int64` paise. Without it, floats lose paise. |
| Notifier | Interface → `Notifier` | Layer 8: a port for a side effect after a change. It never decides whether the change happened. |
| User ID | Value Object → `UserID` | Identity only. A balance belongs to a group, not a user (Layer 1). |
| Member | Attribute → `Group.members` | A user inside one group. `check` rejects a share that names a non-member. |
| Payer | Attribute → `Expense.Paid` | A role inside one expense, held as a list of `Share`. |
| Participant | Attribute → `Expense.Owed` | A role inside one expense, held as a list of `Share`. |

**Responsibilities:** each type that the design keeps, with its one responsibility.

```text
UserID             names one user; a user has no balance outside a group
Money              holds an amount in integer paise
Share              holds one person's part of an expense: paid or owed
Debt               records that one person owes another an amount
Group              members, expenses, payments, balances; one lock
Expense            who paid, who owes what share, the debts it created
Payment            money one member paid another outside the app
Balances           who owes whom right now; derived from expenses and payments
Splitter           turns a total into shares
EqualSplit         gives each user the same share
ExactSplit         gives each user a fixed amount
PercentSplit       gives each user a percent of the total
WeightSplit        gives each user a share in proportion to a weight
Simplifier         turns net amounts into suggested payments
Greedy             pairs debtors with creditors: at most k−1 payments
FewestPayments     finds the minimum number of payments for small groups
ExpenseService     splits the expense, hands it to the group, notifies members
AddExpenseRequest  carries one new expense from a client
GroupStore         finds a group by ID
MemoryStore        keeps groups in memory
Notifier           tells members about a change
```

## 16. Core Types

The full code, with a test for every example in this note, is in [labs/lld/splitwise](../../labs/lld/splitwise/). Run it with `go test -race ./...`.

### Primitives and Enums

```go
type UserID string

// Money is an amount in paise. ₹10.50 is 1050. Integers keep every paise exact.
type Money int64
```

### Value Types

```go
// Share is one person's part of an expense: what they paid, or what they owe.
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
// It turns an expense total into what each person owes.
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

// ExpenseService is the entry point: it splits an expense, hands it to the group, and notifies members.
type ExpenseService struct {
	groups   GroupStore
	notifier Notifier
}

type Expense struct {
	ID          string
	Description string
	Total       Money
	Paid        []Share // who paid the expense
	Owed        []Share // who consumed it
	Debts       []Debt  // who owes whom because of this expense; kept so it can be undone exactly
	Deleted     bool
}

// Payment is money that really moved between two members, outside the app.
type Payment struct {
	ID       string
	From, To UserID
	Amount   Money
}

// Splitter implementations: each one turns a total into shares by its own rule.
type EqualSplit struct{ Users []UserID }
type ExactSplit struct{ Amounts map[UserID]Money }
type PercentSplit struct{ Percents map[UserID]int64 } // basis points: 3333 = 33.33%
type WeightSplit struct{ Weights map[UserID]int64 }   // "2 shares, 1 share, 1 share"

// Greedy pairs debtors with creditors in user-ID order: at most k−1 payments.
type Greedy struct{}

// FewestPayments finds the minimum number of payments, up to MaxExact people.
type FewestPayments struct{}

// MemoryStore is the in-memory GroupStore.
type MemoryStore struct {
	mu     sync.RWMutex
	groups map[string]*Group
}
```

## 17. Entity and Communication Diagram

```mermaid
classDiagram
    direction LR
    %% ── Interfaces ──
    class Splitter {
        <<interface>>
        +Split(total Money) []Share, error
    }
    class Simplifier {
        <<interface>>
        +Simplify(net map) []Debt
    }
    class GroupStore {
        <<interface>>
        +Get(id string) *Group, error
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
        +Get(id string) *Group, error
    }
    class Group {
        -mu sync.Mutex
        +ID string
        -members map of UserID to bool
        -expenses map of string to Expense
        -payments map of string to Payment
        -balances *Balances
        +AddExpense(e Expense) bool, error
        +RecordPayment(p Payment) bool, error
        +EditExpense(oldID string, next Expense) bool, error
        +DeleteExpense(id string) error
        +Balances() []Debt, map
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
        +Split(total Money) []Share, error
    }
    class ExactSplit {
        +Amounts map of UserID to Money
        +Split(total Money) []Share, error
    }
    class PercentSplit {
        +Percents map of UserID to int64
        +Split(total Money) []Share, error
    }
    class WeightSplit {
        +Weights map of UserID to int64
        +Split(total Money) []Share, error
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

## 18. Design Patterns Used

| Pattern | Where | Why it fits |
|---|---|---|
| Strategy | `Splitter`: `EqualSplit`, `ExactSplit`, `PercentSplit`, `WeightSplit` | Each rule checks different input but returns the same `[]Share` (Layer 3). A new rule is a new type. |
| Strategy | `Simplifier`: `Greedy`, `FewestPayments` | Cheap and good against exact but exponential is a choice for each group (Layers 6 and 9). |
| Aggregate | `Group` | One expense changes several balances. Without one owner, a reader could see half an expense (Layer 8). |
| Repository | `GroupStore` | The service asks for a group by ID and does not know whether it lives in memory or in a database. |

### SOLID in This Design

**Single Responsibility:** a `Splitter` changes when a split rule changes; `matchDebts` changes when the rule for who pays whom changes; `Group` changes when the rules for a valid change do; `Notifier` changes with the delivery channels.

**Open/Closed:** a split by item is a new `ItemSplit` type, and a simplifier that keeps the current pairs is one more `Simplifier`. `ExpenseService` and `Group` do not change.

**Liskov Substitution:** every `Splitter` must return shares that are nonnegative and add up to exactly the total, or an error. `Group.check` checks the sum again, so a bad rule is rejected, not saved. Every `Simplifier` must return positive payments that bring every net to zero.

**Interface Segregation:** `Splitter`, `Simplifier`, `GroupStore` and `Notifier` have one method each. If `Notifier` gets email, push and SMS methods, split it for each channel.

**Dependency Inversion:** `ExpenseService` holds the `GroupStore` and `Notifier` interfaces, wired in `NewExpenseService`. Business methods never construct their dependencies.

## 19. State Machine: Expense

![State machine: one expense](assets/splitwise-expense-sharing-lld/09-expense-states.svg)

| From | Event | Guard | To | Effect |
|---|---|---|---|---|
| [*] | `AddExpense` | `check` passes | Active | apply its debts |
| Active | `DeleteExpense` | | Deleted | add each saved debt reversed |
| Active | `EditExpense` | the new version passes `check` | Deleted | undo the old expense, apply the new one |
| Deleted | `DeleteExpense` | | Deleted | no change |

The old expense stays with `Deleted: true`, so the history of the group still shows what was entered (Layer 7). A refund is a new payment in the other direction.

## 20. Concurrency Model

```text
 request goroutines, one per call
 AddExpense, RecordPayment, EditExpense, DeleteExpense, Balances
          │
          │ Splitter.Split: no lock, pure
          ▼
 ┌──────────────────────────────────────┐
 │ Group.mu                 one mutex   │   check everything, then apply
 │ expenses, payments, balances         │   no I/O under the lock
 └──────────────────┬───────────────────┘
                    │ after the unlock
                    ▼
             Notifier.Notify
```

One lock per group is enough: groups are small, and each group gets few writes per second. Different groups never share a lock. A lock per pair does not help, because one expense touches several pairs and readers could still see half an expense.

**Ownership invariant:** the expenses, payments and balances of a group change only under its mutex, and only after `check` passed for the whole change.

## 21. Key Design Decisions and Rejected Alternatives

### Balances are derived from records

**Chosen:** save expenses and payments; keep `Balances` as a running sum that `Rebuild` can recompute.

**Rejected: store only balances.** Nobody can explain why Bob owes ₹200, and an expense cannot be deleted because its effect is mixed into the totals. Layer 7.

### Each expense saves its debts

**Chosen:** `Expense.Debts` holds the debts made when it was added; `undo` reverses exactly those.

**Rejected: recompute debts at delete time.** A change to `matchDebts` gives other pairs, and the pair balances drift. Layer 7.

### One lock per group

**Chosen:** a mutex (or a row lock in a database) per group; check everything, then apply.

**Rejected: a global lock.** Correct, but every group in the app waits for every other group.

**Rejected: a lock per pair.** One expense touches several pairs, so it needs several locks in a fixed order, and readers can still see half an expense.

### Simplify is a suggestion

**Chosen:** `SuggestPayments` runs a `Simplifier` on net amounts at read time and saves nothing.

**Rejected: rewrite saved debts into the simplified form.** The record of who owes whom from which expense is lost, and an undo no longer matches. Layer 6.

### Greedy by default, exact on request

**Chosen:** `Greedy` for every group; `FewestPayments` for up to 20 people who owe or are owed, with `Greedy` above that.

**Rejected: always exact.** The search doubles with each person; at 30 people it needs about 16 GB. Layer 9.

**Rejected: largest-first with two heaps.** It is still a heuristic: four payments on the Layer 9 example, where three are enough.

## 22. Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| Exact amounts add up to more than the expense | `ExactSplit` rejects; `check` would reject it again. |
| A share names a non-member | `check` returns `ErrNotMember`; nothing changes. |
| Retry after a lost response | Same expense ID: `AddExpense` returns `added = false`. No second debt, no second notification. |
| Two members add expenses at the same time | The group lock runs them one after the other; both apply. |
| Bob pays more than he owes | `Add` cancels his debt, and the rest flips: Alice owes Bob the extra. |
| A payment between two people with no direct debt | Allowed. It follows a suggestion; net amounts stay correct. |
| Delete the same expense two times | The second call sees `Deleted` and changes nothing. |
| Balances disagree with records after a bug | `Rebuild` from expenses and payments; replace the balances. |
| A member wants to leave with a nonzero net | Block the removal until their net is zero; never delete their debts. |
| Very large amounts | `MaxTotal` (10¹² paise) and `maxWeight` (10⁶) keep `total * weight` inside `int64`. |

## 23. Extension Points

| Extension | What changes |
|---|---|
| Several currencies | Balances keyed by `(currency, from, to)`; `Net` and `SuggestPayments` run per currency. An exchange is an explicit record with both amounts and the rate. |
| Split by item | A new `ItemSplit` type that implements `Splitter`. `Group` and `Balances` do not change. |
| Recurring expenses | A scheduler calls `AddExpense` with a stable ID per occurrence, such as `rent-2026-10`. A retry stays safe. |
| Simplify without new pairs | A `Simplifier` that only cancels cycles in the raw debts, for members who do not pay strangers. |
| Pay inside the app | A payment-gateway workflow (pending, succeeded, failed). `RecordPayment` is called only after success. |

## 24. Staff-Level Summary

```text
WRITE   Client ──► ExpenseService ──► Splitter        Strategy; pure, outside the lock
                        │
                        ▼
                      Group                          Aggregate; one lock: check, then apply
                        │  expenses + payments ──Rebuild──► Balances (one direction per pair)
                        ▼
                    Notifier                         port; after the unlock, outbox in a database

READ    Group.Balances ──► net amounts ──► Simplifier    Strategy; Greedy or FewestPayments
                                                         suggestions only, never saved
```

### Invariants

1. **Exact totals.** Every expense has `sum(Paid) == sum(Owed) == Total`, in integer paise. Safety.
2. **Saved debts.** The saved `Debts` of an expense give each person their paid − owed for that expense. Safety.
3. **Replayable balances.** Balances always equal a replay of the expenses that are not deleted and all payments. Safety.
4. **One direction per pair.** Each pair holds at most one direction of debt, and net amounts add up to zero. Safety.
5. **All or nothing.** A change to a group applies in full or not at all, and a retried ID applies once. Safety.
6. **Read-only suggestions.** A suggestion writes nothing, keeps every net amount, and moves only the sum of positive nets. Safety.
7. **Payments stay.** A delete or an edit of an expense never changes a payment. Safety.

### Sources

- [Splitwise LLD problem statement](https://github.com/ashishps1/awesome-low-level-design/blob/main/problems/splitwise.md): the common interview requirements.
- [Splitwise: what is "simplify debts"?](https://kb.splitwise.com/balances-and-expenses/what-is-simplify-debts): the product behavior that Layer 6 implements as a suggestion.
- [LeetCode 465, Optimal Account Balancing](https://leetcode.com/problems/optimal-account-balancing/): the fewest-payments problem of Layer 9.

## 25. Practice

### Change One Requirement

For each change, name the first decision and the smallest change. Then open the answers.

1. A group uses rupees and euros.
2. A member splits one bill item by item.
3. Members refuse to pay anyone they never shared an expense with.
4. The app moves the money through a payment gateway.

<details><summary>Answers</summary>1. The first decision is the balance key. Balances key by (currency, from, to), and Net and SuggestPayments run per currency; an exchange is its own record. Exact totals still holds in each currency. 2. A new ItemSplit type implements Splitter and returns []Share. Group and Balances do not change, and Exact totals still holds because check sums the shares again. 3. A Simplifier that only cancels cycles in the raw debts replaces Greedy for that group. Read-only suggestions still holds. 4. A gateway workflow with pending, succeeded and failed states sits outside Group; RecordPayment runs only after success, with the gateway's ID as the payment ID. Payments stay and All or nothing still hold.</details>

### Transfer Problem

Give this to someone who has not read this page, or do it yourself in 25 minutes on a blank page.

> Design the cost sharing of a carpool app. Each trip has a driver and up to four riders. The fuel cost of a trip is split by the distance each rider travels; the driver pays the fuel. A rider can pay the driver in cash at any time, for any amount. A trip that was entered with the wrong distance can be corrected a week later. The app shows each person one number per carpool group, and once a month it proposes payments that clear the month.

Write the operations, the owner of each piece of state, the invariants, the method signatures, and one trace of an input on which an obvious design fails.

<details><summary>Answer key: one point each</summary>1. Money in integer paise, and a split by distance as weights with largest-remainder rounding. 2. A trip saves the debts it created, so a correction a week later reverses exactly those. 3. A cash payment is its own record and never changes a trip. 4. The number per person is a net amount inside one carpool group, rebuilt from trips and payments. 5. The monthly proposal is computed on read and saved nowhere. 6. One lock per carpool group, with a client-made ID for each trip and payment. Where a rule of this note does not apply as it is: one driver paid every trip, so each trip has one creditor, and net first then match gives the same debts as a direct split. The monthly proposal with one creditor per group is already minimal, so no exact search is needed. A score is a diagnostic. It does not prove that the reader learned the method.</details>

### Rebuild Check

Two days after you read this page, take a blank page and 30 minutes, with no notes. Design the expense core again: the types, `splitByWeight`, `matchDebts`, `Balances.Add`, `undo` and `AddExpense`. Then check the result against each invariant of the Staff-Level Summary, and against your sketch from Try it yourself. Each invariant that your design breaks names the layer to read again.

### Recall Cards

<details><summary>P1. Why is there no balance field on a user?</summary>A debt belongs to one group and names both people. Counterexample: Bob.Balance = -800 cannot say whether he owes Alice for the trip or the flat.</details>

<details><summary>P2. How do you split 1000 paise three ways?</summary>Round everyone down to 333, then give the 1 leftover paise out in user-ID order: 334, 333, 333. Counterexample: total / n gives 999.</details>

<details><summary>P3. Where does the rounding of each split rule live?</summary>In one helper, splitByWeight; each rule only supplies weights. Counterexample: a percent rule that rounds on its own turns 33.34/33.33/33.33% of 1000 into 999.</details>

<details><summary>P4. Bob paid 400 and Carol 200 of 600 split three ways. What debts?</summary>Net first: Alice −200, Bob +200, Carol 0, so one debt: Alice owes Bob 200. Counterexample: a split per payer gives four debts with fractions of a rupee.</details>

<details><summary>P5. Bob pays Alice ₹100. What changes?</summary>A new Payment record and one Add of Alice → Bob 100 to the balances. No expense changes. Counterexample: a payment that marks dinner as paid disappears when dinner is deleted.</details>

<details><summary>P6. Does the app save suggested payments?</summary>No. It computes them from the current net amounts on each read. Counterexample: saved suggestions go stale after the next ₹50 coffee.</details>

<details><summary>P7. How does a delete undo an expense?</summary>It adds each debt that the expense saved, reversed. Counterexample: debts recomputed by a newer matchDebts give other pairs, and the pair balances drift.</details>

<details><summary>P8. Two members add expenses at once. What keeps both?</summary>One mutex per group; each method checks everything, then applies. Counterexample: without the lock, both read 300 and the second write overwrites the first.</details>

<details><summary>P9. What is the fewest number of payments?</summary>k − g, where g is the most disjoint zero-sum groups; an exact search runs only up to 20 people. Counterexample: greedy makes 4 payments for A 8, B 7, C 5, X 12, Y 8, where 3 are enough.</details>

<details><summary>Invariant: Exact totals</summary>sum(Paid) == sum(Owed) == Total, in integer paise. Counterexample: total / n splits of 1000 add up to 999.</details>

<details><summary>Invariant: Saved debts</summary>The saved Debts of an expense give each person their paid − owed. Counterexample: debts that are not saved must be recomputed at delete time, under a rule that may have changed.</details>

<details><summary>Invariant: Replayable balances</summary>Balances equal a replay of the expenses that are not deleted and all payments. Counterexample: a store of balances only cannot explain why Bob owes ₹200.</details>

<details><summary>Invariant: One direction per pair</summary>Each pair holds at most one direction of debt. Counterexample: Add without the cancel keeps Bob → Alice 300 and Alice → Bob 200 side by side.</details>

<details><summary>Invariant: All or nothing</summary>A change applies in full or not at all, and a retried ID applies once. Counterexample: a retry with a server-made ID adds the same expense two times.</details>

<details><summary>Invariant: Read-only suggestions</summary>A suggestion writes nothing and keeps every net amount. Counterexample: a simplify that rewrites saved debts loses which expense created them.</details>

<details><summary>Invariant: Payments stay</summary>A delete or an edit never changes a payment. Counterexample: a payment tied to the groceries disappears when the groceries are deleted, but the money really moved.</details>

## 26. Principles and Where Else They Apply

| Principle | Holds when | Other notes |
|---|---|---|
| P1. Keep each number at the scope of the question that it answers | Each question has one scope, such as one group or one device. | [Chat application](chat-application-lld.md): member cursors and device last Seq. |
| P2. Store money as integers of the smallest unit, and give out the leftover units by a fixed rule | The currency has a smallest unit, and every replay must give the same split. | [Movie ticket booking](movie-ticket-booking-lld.md): money in integer paise. |
| P3. Round in one place, and let each rule only supply weights | Every rule can be written as weights over the same people. | None yet |
| P4. Net first, then match | Only the final position of each person matters. | None yet |
| P5. Record what happened as its own record, and never edit an old record to show a later event | A later correction must not erase an event that really happened. | None yet |
| P6. Compute a suggestion on read, and never save it | The suggestion is a function of the current state, and each write can change it. | None yet |
| P7. Save the effect of each record, so that you can undo exactly that effect | The rule that computed the effect can change later. | None yet |
| P8. One lock per aggregate: check everything, then apply | One change touches several fields of one aggregate, and each aggregate gets few writes per second. | [Chat application](chat-application-lld.md): one mutex per chat. |
| P9. Prove a bound first, and search exactly only below a size cap | The exact problem is NP-hard, and a cheap method meets the bound for most inputs. | None yet |

## 27. Evidence

The lab is [labs/lld/splitwise](../../labs/lld/splitwise/). `go test -race ./...` passes all 13 tests.

| Claim | Test | Status |
|---|---|---|
| The trip of this note, one record at a time: dinner, groceries, Bob's payment, taxi, net amounts, suggestions and the delete of the groceries, with balances equal to `Rebuild` after every step (Layers 1 and 4 to 7). | `TestTripStory` | Passes |
| Each split rule gives the shares of the Layer 3 table, and rejects bad input (Layers 2 and 3). | `TestSplits` | Passes |
| An `Add` larger than the debt in the other direction flips the pair (Layer 4). | `TestOverpaymentFlipsDirection` | Passes |
| When members pay both suggestions, a zero-net cycle is left and nothing more to pay (Layer 6). | `TestFollowingSuggestionsSettlesGroup` | Passes |
| An edit is one step, and an invalid edit changes nothing (Layer 7). | `TestEditIsOneStep` | Passes |
| An expense whose paid total is wrong changes nothing (Layer 8). | `TestBadExpenseChangesNothing` | Passes |
| The pair drift of the Layer 7 trace when debts are recomputed under a new sort. | None | Not checked |
| A retried expense ID applies once and notifies once (Layer 8). | `TestRetryAppliesOnce` | Passes |
| Concurrent adds to one group all apply (Layer 8). | `TestConcurrentAdds` | Passes |
| Greedy is not always the fewest payments (Layer 9). | `TestGreedyIsNotMinimal` | Passes |
| `FewestPayments` beats greedy on the Layer 9 example. | `TestFewestPaymentsBeatsGreedy` | Passes |
| Both simplifiers make two payments for the trip (Layer 6). | `TestTripSimplifiesTheSameEitherWay` | Passes |
| On 400 random groups, both simplifiers settle everyone and move only the sum of positive nets, and `FewestPayments` matches a brute force. | `TestSimplifiersOnRandomGroups` | Passes |
| `FewestPayments` falls back to greedy above `MaxExact` people. | `TestFewestFallsBackForLargeGroups` | Passes |
| The transfer-problem score shows that a reader learned the method. | None | Not checked |
