package splitwise

import (
	"errors"
	"sort"
)

type UserID string

// Money is an amount in paise. ₹10.50 is 1050. Integers keep every paise exact.
type Money int64

// MaxTotal caps one expense at ₹1,000 crore so weight math stays inside int64.
const MaxTotal Money = 1_000_000_000_000

var (
	ErrInvalid   = errors.New("invalid amount or split")
	ErrNotMember = errors.New("user is not in the group")
	ErrNotFound  = errors.New("not found")
)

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

// Reverse returns the debt that cancels d.
func (d Debt) Reverse() Debt {
	return Debt{From: d.To, To: d.From, Amount: d.Amount}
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

func sum(shares []Share) Money {
	var total Money
	for _, s := range shares {
		total += s.Amount
	}
	return total
}

func sortedUsers[V any](m map[UserID]V) []UserID {
	users := make([]UserID, 0, len(m))
	for u := range m {
		users = append(users, u)
	}
	sort.Slice(users, func(i, j int) bool { return users[i] < users[j] })
	return users
}
