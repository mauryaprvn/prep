package library

import (
	"sort"
	"sync"
	"time"
)

// Member is the aggregate root for one member's loans and fines.
// Its methods take only its own lock and call no other aggregate,
// so a goroutine can take it while it holds a Book lock.
type Member struct {
	mu    sync.Mutex
	ID    MemberID
	Name  string
	loans map[Barcode]*Loan
	owed  Money
}

func NewMember(id MemberID, name string) *Member {
	return &Member{ID: id, Name: name, loans: make(map[Barcode]*Loan)}
}

// standing returns why the member may not borrow or renew, or nil.
// The caller holds m.mu.
func (m *Member) standing(now time.Time) error {
	if m.owed >= BlockAt {
		return ErrBlocked
	}
	for _, l := range m.loans {
		if !now.Before(l.Due) {
			return ErrOverdue
		}
	}
	return nil
}

// addLoan records l if the member may borrow. The check and the write
// share one lock hold, so two terminals cannot both take the fifth loan.
func (m *Member) addLoan(l Loan, now time.Time) error {
	m.mu.Lock()
	defer m.mu.Unlock()
	if err := m.standing(now); err != nil {
		return err
	}
	if len(m.loans) >= MaxLoans {
		return ErrLimit
	}
	m.loans[l.Copy] = &l
	return nil
}

func (m *Member) loan(code Barcode) Loan {
	m.mu.Lock()
	defer m.mu.Unlock()
	return *m.loans[code]
}

// closeLoan ends a loan and adds its fine to what the member owes.
func (m *Member) closeLoan(code Barcode, fines FinePolicy, now time.Time) (Loan, Money) {
	m.mu.Lock()
	defer m.mu.Unlock()
	l := *m.loans[code] // Book saw the copy OnLoan to m, so the loan exists
	delete(m.loans, code)
	fine := fines.Fine(l, now)
	m.owed += fine
	return l, fine
}

func (m *Member) renew(code Barcode, now time.Time) (Loan, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	if err := m.standing(now); err != nil {
		return Loan{}, err
	}
	l := m.loans[code]
	if l.Renewals >= MaxRenewals {
		return Loan{}, ErrRenewLimit
	}
	l.Due = l.Due.Add(LoanPeriod)
	l.Renewals++
	return *l, nil
}

func (m *Member) closeLost(code Barcode, price Money) {
	m.mu.Lock()
	defer m.mu.Unlock()
	delete(m.loans, code)
	m.owed += price
}

// Pay takes a payment and returns what the member still owes.
func (m *Member) Pay(amount Money) (Money, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	if amount <= 0 || amount > m.owed {
		return m.owed, ErrAmount
	}
	m.owed -= amount
	return m.owed, nil
}

// Loans returns copies of the member's loans, earliest due first.
func (m *Member) Loans() []Loan {
	m.mu.Lock()
	defer m.mu.Unlock()
	out := make([]Loan, 0, len(m.loans))
	for _, l := range m.loans {
		out = append(out, *l)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].Due.Before(out[j].Due) })
	return out
}

func (m *Member) Owed() Money {
	m.mu.Lock()
	defer m.mu.Unlock()
	return m.owed
}
