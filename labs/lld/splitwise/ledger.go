package splitwise

// Balances holds who owes whom right now. Each pair keeps one direction only.
// owes["Bob"]["Alice"] = 30000 means Bob owes Alice ₹300.
type Balances struct {
	owes map[UserID]map[UserID]Money
}

func NewBalances() *Balances {
	return &Balances{owes: make(map[UserID]map[UserID]Money)}
}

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

func (b *Balances) set(from, to UserID, amount Money) {
	if amount == 0 {
		delete(b.owes[from], to)
		return
	}
	if b.owes[from] == nil {
		b.owes[from] = make(map[UserID]Money)
	}
	b.owes[from][to] = amount
}

// Debts lists every nonzero debt, sorted by debtor then creditor.
func (b *Balances) Debts() []Debt {
	var debts []Debt
	for _, from := range sortedUsers(b.owes) {
		for _, to := range sortedUsers(b.owes[from]) {
			debts = append(debts, Debt{From: from, To: to, Amount: b.owes[from][to]})
		}
	}
	return debts
}

// Net returns what each person should receive overall (negative: should pay).
func (b *Balances) Net() map[UserID]Money {
	net := make(map[UserID]Money)
	for _, d := range b.Debts() {
		net[d.From] -= d.Amount
		net[d.To] += d.Amount
	}
	return net
}
