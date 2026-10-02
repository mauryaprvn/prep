package splitwise

import "sync"

// Group owns one group's expenses, payments and balances.
// Every change takes the group lock, checks everything first, then applies,
// so a reader never sees half an expense.
type Group struct {
	mu       sync.Mutex
	ID       string
	members  map[UserID]bool
	expenses map[string]*Expense
	payments map[string]Payment
	balances *Balances
}

func NewGroup(id string, members ...UserID) *Group {
	g := &Group{ID: id, members: make(map[UserID]bool), expenses: make(map[string]*Expense),
		payments: make(map[string]Payment), balances: NewBalances()}
	for _, m := range members {
		g.members[m] = true
	}
	return g
}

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

// RecordPayment saves a payment that already happened. Bob paying Alice ₹100
// is the same as Alice now owing Bob ₹100, which cancels against Bob's debt.
func (g *Group) RecordPayment(p Payment) (added bool, err error) {
	g.mu.Lock()
	defer g.mu.Unlock()
	if _, done := g.payments[p.ID]; done {
		return false, nil
	}
	if p.ID == "" || p.Amount <= 0 || p.Amount > MaxTotal || p.From == p.To {
		return false, ErrInvalid
	}
	if !g.members[p.From] || !g.members[p.To] {
		return false, ErrNotMember
	}
	g.payments[p.ID] = p
	g.balances.Add(Debt{From: p.To, To: p.From, Amount: p.Amount})
	return true, nil
}

// DeleteExpense undoes an expense's saved debts. Payments stay as they are.
func (g *Group) DeleteExpense(id string) error {
	g.mu.Lock()
	defer g.mu.Unlock()
	old, ok := g.expenses[id]
	if !ok {
		return ErrNotFound
	}
	if !old.Deleted {
		g.undo(old)
	}
	return nil
}

// EditExpense replaces an expense in one step: undo the old debts, apply the new ones.
func (g *Group) EditExpense(oldID string, next Expense) (added bool, err error) {
	g.mu.Lock()
	defer g.mu.Unlock()
	if _, done := g.expenses[next.ID]; done {
		return false, nil
	}
	old, ok := g.expenses[oldID]
	if !ok || old.Deleted {
		return false, ErrNotFound
	}
	if err := g.check(next); err != nil {
		return false, err // nothing has changed yet
	}
	g.undo(old)
	g.apply(&next)
	return true, nil
}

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
