package library

import (
	"fmt"
	"time"
)

// Library is the entry point. It finds the book and the member, reads the
// clock, and sends notices after the book lock is released. It holds no lock.
type Library struct {
	store    Store
	catalog  Catalog
	fines    FinePolicy
	notifier Notifier
	clock    Clock
}

func New(store Store, catalog Catalog, fines FinePolicy, notifier Notifier, clock Clock) *Library {
	return &Library{store: store, catalog: catalog, fines: fines, notifier: notifier, clock: clock}
}

func (l *Library) AddBook(info BookInfo) error {
	if err := l.store.AddBook(NewBook(info)); err != nil {
		return err
	}
	l.catalog.Add(info)
	return nil
}

// AddCopy adds a copy of a known book. The copy goes to the first member who waits, if any.
func (l *Library) AddCopy(isbn ISBN, code Barcode) (Shelving, error) {
	b, err := l.store.Book(isbn)
	if err != nil {
		return Shelving{}, err
	}
	if err := l.store.LinkCopy(code, isbn); err != nil {
		return Shelving{}, err // a barcode names one copy in the whole library
	}
	s := b.AddCopy(code, l.clock.Now())
	l.announce(b.Info, s)
	return s, nil
}

func (l *Library) AddMember(id MemberID, name string) error {
	return l.store.AddMember(NewMember(id, name))
}

// Search returns the books that match every word of the query, with copy
// counts read from each book at the time of the call.
func (l *Library) Search(query string) []Availability {
	var out []Availability
	for _, isbn := range l.catalog.Search(query) {
		if b, err := l.store.Book(isbn); err == nil {
			out = append(out, b.Availability())
		}
	}
	return out
}

// Borrow lends the scanned copy to a member.
func (l *Library) Borrow(member MemberID, code Barcode) (Loan, error) {
	m, b, err := l.memberAndBook(member, code)
	if err != nil {
		return Loan{}, err
	}
	return b.Lend(code, m, l.clock.Now())
}

// Return closes the loan of the scanned copy. The receipt tells the desk the
// fine and where the copy goes. The notice runs after the book lock is released.
func (l *Library) Return(code Barcode) (Receipt, error) {
	b, err := l.store.BookOf(code)
	if err != nil {
		return Receipt{}, err
	}
	r, err := b.Return(code, l.fines, l.clock.Now())
	if err != nil {
		return r, err
	}
	l.announce(b.Info, r.Next)
	return r, nil
}

func (l *Library) Renew(member MemberID, code Barcode) (Loan, error) {
	m, b, err := l.memberAndBook(member, code)
	if err != nil {
		return Loan{}, err
	}
	return b.Renew(code, m, l.clock.Now())
}

// PlaceHold puts a member in the hold queue of a book and returns the place.
func (l *Library) PlaceHold(member MemberID, isbn ISBN) (int, error) {
	m, err := l.store.Member(member)
	if err != nil {
		return 0, err
	}
	b, err := l.store.Book(isbn)
	if err != nil {
		return 0, err
	}
	return b.PlaceHold(m)
}

func (l *Library) CancelHold(member MemberID, isbn ISBN) error {
	m, err := l.store.Member(member)
	if err != nil {
		return err
	}
	b, err := l.store.Book(isbn)
	if err != nil {
		return err
	}
	s, err := b.CancelHold(m, l.clock.Now())
	if err != nil {
		return err
	}
	l.announce(b.Info, s)
	return nil
}

// PayFine takes a payment and returns what the member still owes.
func (l *Library) PayFine(member MemberID, amount Money) (Money, error) {
	m, err := l.store.Member(member)
	if err != nil {
		return 0, err
	}
	return m.Pay(amount)
}

// ReportLost closes the loan of a lost copy and returns the charge.
func (l *Library) ReportLost(member MemberID, code Barcode) (Money, error) {
	m, b, err := l.memberAndBook(member, code)
	if err != nil {
		return 0, err
	}
	return b.ReportLost(code, m)
}

// Loans returns a member's loans, earliest due first.
func (l *Library) Loans(member MemberID) ([]Loan, error) {
	m, err := l.store.Member(member)
	if err != nil {
		return nil, err
	}
	return m.Loans(), nil
}

// ExpireHolds runs once a day. It moves each hold-shelf copy whose pickup
// deadline passed, tells the next members, and returns the pull list.
func (l *Library) ExpireHolds() []Shelving {
	now := l.clock.Now()
	var pull []Shelving
	for _, b := range l.store.Books() {
		for _, s := range b.ExpireHolds(now) { // one book lock at a time
			l.announce(b.Info, s)
			pull = append(pull, s)
		}
	}
	return pull
}

func (l *Library) memberAndBook(member MemberID, code Barcode) (*Member, *Book, error) {
	m, err := l.store.Member(member)
	if err != nil {
		return nil, nil, err
	}
	b, err := l.store.BookOf(code)
	if err != nil {
		return nil, nil, err
	}
	return m, b, nil
}

// announce tells a member that a copy waits on the hold shelf. It runs with no lock held.
func (l *Library) announce(info BookInfo, s Shelving) {
	if s.HeldFor == "" {
		return
	}
	l.notifier.Notify(s.HeldFor, fmt.Sprintf("%q waits for you until %s", info.Title, s.PickupBy.Format(time.DateOnly)))
}
