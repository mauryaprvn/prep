package splitwise

// Balances returns a copy of who owes whom and each person's net amount.
func (g *Group) Balances() (debts []Debt, net map[UserID]Money) {
	g.mu.Lock()
	defer g.mu.Unlock()
	return g.balances.Debts(), g.balances.Net()
}

// SuggestPayments proposes payments that settle everyone. It changes nothing;
// when a member actually pays, the app calls RecordPayment.
func (g *Group) SuggestPayments(s Simplifier) []Debt {
	_, net := g.Balances()
	return s.Simplify(net)
}

// Rebuild recomputes balances from saved expenses and payments.
// It must equal the live balances; use it to check or repair them.
func (g *Group) Rebuild() []Debt {
	g.mu.Lock()
	defer g.mu.Unlock()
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
