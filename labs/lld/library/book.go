package library

import (
	"slices"
	"sync"
	"time"
)

// Book is the aggregate root for one title: its copies and its hold queue.
// Every change to them goes through its methods, under its one lock.
// Book calls Member methods under its lock, and Member calls nothing back,
// so the lock order is always Book, then Member.
type Book struct {
	mu     sync.Mutex
	Info   BookInfo
	copies []*Copy   // a few copies, in the order they were added
	queue  []*Member // the hold queue, first in line first
}

// Copy is one physical copy. Book guards it.
type Copy struct {
	Barcode  Barcode
	State    CopyState
	holder   *Member   // the borrower when OnLoan; the member it is kept for when OnHoldShelf
	pickupBy time.Time // OnHoldShelf only
}

func NewBook(info BookInfo) *Book { return &Book{Info: info} }

func (b *Book) find(code Barcode) *Copy {
	for _, c := range b.copies {
		if c.Barcode == code {
			return c
		}
	}
	return nil
}

// handOff gives a copy that came back to the first member in the queue, or
// puts it on the open shelf when nobody waits. It is the only code that makes
// a copy Available, so a copy never waits on the open shelf while a member
// waits in the queue. The caller holds b.mu.
func (b *Book) handOff(c *Copy, now time.Time) Shelving {
	if len(b.queue) == 0 { // Case 1: nobody waits
		c.State, c.holder, c.pickupBy = Available, nil, time.Time{}
		return Shelving{Copy: c.Barcode}
	}
	m := b.queue[0] // Cases 2 and 4: the first member who waits
	b.queue = b.queue[1:]
	c.State, c.holder, c.pickupBy = OnHoldShelf, m, now.Add(PickupWindow)
	return Shelving{Copy: c.Barcode, HeldFor: m.ID, PickupBy: c.pickupBy}
}

// AddCopy adds a new copy. It goes to the first member who waits, if any.
func (b *Book) AddCopy(code Barcode, now time.Time) Shelving {
	b.mu.Lock()
	defer b.mu.Unlock()
	c := &Copy{Barcode: code}
	b.copies = append(b.copies, c)
	return b.handOff(c, now)
}

// Lend lends a copy to m. The copy must be on the open shelf, or on the
// hold shelf for m. Member checks its limit and standing under its own lock.
func (b *Book) Lend(code Barcode, m *Member, now time.Time) (Loan, error) {
	b.mu.Lock()
	defer b.mu.Unlock()
	c := b.find(code)
	switch {
	case c == nil:
		return Loan{}, ErrNoCopy
	case c.State == OnLoan && c.holder == m:
		return m.loan(code), nil // the desk scanned the same borrow two times
	case c.State == OnHoldShelf && c.holder != m:
		return Loan{}, ErrReserved
	case c.State == OnLoan || c.State == Lost:
		return Loan{}, ErrNotAvailable
	}
	l := Loan{Copy: code, Book: b.Info.ISBN, Member: m.ID, Borrowed: now, Due: now.Add(LoanPeriod)}
	if err := m.addLoan(l, now); err != nil { // Book, then Member
		return Loan{}, err // the copy stays where it was
	}
	c.State, c.holder, c.pickupBy = OnLoan, m, time.Time{}
	return l, nil
}

// Return closes the loan of a copy, adds the fine to the borrower, and hands
// the copy to the first member in the queue. One lock hold covers all three,
// so a hold placed at the same moment either joins the queue before the
// return, or sees the copy on the open shelf after it.
func (b *Book) Return(code Barcode, fines FinePolicy, now time.Time) (Receipt, error) {
	b.mu.Lock()
	defer b.mu.Unlock()
	c := b.find(code)
	if c == nil {
		return Receipt{}, ErrNoCopy
	}
	if c.State != OnLoan { // Case 5: a second scan adds no second fine
		return Receipt{}, ErrNotOnLoan
	}
	// Case 2: the fine goes to the borrower. Book lock, then Member lock.
	loan, fine := c.holder.closeLoan(code, fines, now)
	// The copy goes to the first member who waits, or to the open shelf.
	return Receipt{Loan: loan, Fine: fine, Next: b.handOff(c, now)}, nil
}

// Renew adds a loan period to a loan when nobody waits for the book.
func (b *Book) Renew(code Barcode, m *Member, now time.Time) (Loan, error) {
	b.mu.Lock()
	defer b.mu.Unlock()
	c := b.find(code)
	if c == nil || c.State != OnLoan || c.holder != m {
		return Loan{}, ErrNotOnLoan
	}
	if len(b.queue) > 0 {
		return Loan{}, ErrHoldsWaiting
	}
	return m.renew(code, now)
}

// PlaceHold adds m to the end of the queue and returns m's place in it.
// It refuses when a copy is on the open shelf, so the queue only grows
// while every copy is out.
func (b *Book) PlaceHold(m *Member) (int, error) {
	b.mu.Lock()
	defer b.mu.Unlock()
	for _, c := range b.copies {
		if c.State == Available { // Case 3: the return came first
			return 0, ErrAvailable
		}
		if c.holder == m {
			return 0, ErrHasCopy
		}
	}
	if i := slices.Index(b.queue, m); i >= 0 {
		return i + 1, nil // a retry keeps its place
	}
	b.queue = append(b.queue, m) // Case 3: the hold came first
	return len(b.queue), nil
}

// CancelHold takes m out of the queue, or gives up the copy that the hold
// shelf keeps for m. A copy that m gives up goes to the next member.
func (b *Book) CancelHold(m *Member, now time.Time) (Shelving, error) {
	b.mu.Lock()
	defer b.mu.Unlock()
	if i := slices.Index(b.queue, m); i >= 0 {
		b.queue = slices.Delete(b.queue, i, i+1)
		return Shelving{}, nil
	}
	for _, c := range b.copies {
		if c.State == OnHoldShelf && c.holder == m {
			return b.handOff(c, now), nil
		}
	}
	return Shelving{}, ErrNoHold
}

// ReportLost closes the loan of a lost copy and charges the borrower its price.
func (b *Book) ReportLost(code Barcode, m *Member) (Money, error) {
	b.mu.Lock()
	defer b.mu.Unlock()
	c := b.find(code)
	if c == nil || c.State != OnLoan || c.holder != m {
		return 0, ErrNotOnLoan
	}
	m.closeLost(code, b.Info.Price)
	c.State, c.holder = Lost, nil
	return b.Info.Price, nil
}

// ExpireHolds hands each copy whose pickup deadline passed to the next member.
// It returns the pull list: the copies that the staff must move.
func (b *Book) ExpireHolds(now time.Time) []Shelving {
	b.mu.Lock()
	defer b.mu.Unlock()
	var moves []Shelving
	for _, c := range b.copies {
		if c.State == OnHoldShelf && !now.Before(c.pickupBy) { // Case 4
			moves = append(moves, b.handOff(c, now))
		}
	}
	return moves
}

// Availability counts the copies at the time of the call.
func (b *Book) Availability() Availability {
	b.mu.Lock()
	defer b.mu.Unlock()
	a := Availability{Book: b.Info, Waiting: len(b.queue)}
	for _, c := range b.copies {
		if c.State != Lost {
			a.Copies++
		}
		if c.State == Available {
			a.OnShelf++
		}
	}
	return a
}
