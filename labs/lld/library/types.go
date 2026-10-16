// Package library is the lab for markdown/lld/library-management-lld.md.
package library

import (
	"errors"
	"time"
)

type (
	ISBN     string // one book: a title in one edition
	Barcode  string // one physical copy: "ddia-1"
	MemberID string
)

// Money is an amount in paise. ₹10 is 1000.
type Money int64

const Rupee Money = 100

// CopyState is the lifecycle of one copy. See the state machine in the note.
type CopyState uint8

const (
	Available   CopyState = iota // on the open shelf
	OnLoan                       // a member has it until Loan.Due
	OnHoldShelf                  // kept for one member until PickupBy
	Lost                         // the borrower reported it lost and paid its price
)

func (s CopyState) String() string {
	return [...]string{"Available", "OnLoan", "OnHoldShelf", "Lost"}[s]
}

const (
	MaxLoans     = 5                   // loans that one member can have at a time
	LoanPeriod   = 14 * 24 * time.Hour // a loan, and each renewal
	MaxRenewals  = 2                   // renewals of one loan
	PickupWindow = 3 * 24 * time.Hour  // how long the hold shelf keeps a copy
	BlockAt      = 100 * Rupee         // a member who owes this much cannot borrow
)

var (
	ErrNoBook       = errors.New("no such book")
	ErrNoCopy       = errors.New("no such copy")
	ErrNoMember     = errors.New("no such member")
	ErrExists       = errors.New("already exists")
	ErrLimit        = errors.New("loan limit reached")
	ErrBlocked      = errors.New("member owes fines")
	ErrOverdue      = errors.New("member has an overdue loan")
	ErrNotAvailable = errors.New("copy is on loan or lost")
	ErrReserved     = errors.New("copy is on the hold shelf for another member")
	ErrNotOnLoan    = errors.New("copy is not on loan to this member")
	ErrHoldsWaiting = errors.New("members wait for this book")
	ErrRenewLimit   = errors.New("renewal limit reached")
	ErrAvailable    = errors.New("a copy is on the open shelf")
	ErrHasCopy      = errors.New("member already has a copy of this book")
	ErrNoHold       = errors.New("no hold for this member")
	ErrAmount       = errors.New("amount must be more than 0 and at most what the member owes")
)

// BookInfo is the catalog data of one book. It never changes after AddBook.
type BookInfo struct {
	ISBN     ISBN
	Title    string
	Authors  []string
	Subjects []string
	Price    Money // what a member pays for a lost copy
}

// Loan is one copy lent to one member. Member guards it; callers get copies.
type Loan struct {
	Copy     Barcode
	Book     ISBN
	Member   MemberID
	Borrowed time.Time
	Due      time.Time
	Renewals int
}

// Shelving tells the desk where a copy goes after a return, a new copy,
// a cancelled hold or a sweep. HeldFor is empty for the open shelf.
type Shelving struct {
	Copy     Barcode
	HeldFor  MemberID
	PickupBy time.Time
}

// Receipt is the result of a return: the closed loan, the fine it added,
// and where the desk puts the copy.
type Receipt struct {
	Loan Loan
	Fine Money
	Next Shelving
}

// Availability is a search result: catalog data and copy counts at the time of the call.
type Availability struct {
	Book    BookInfo
	Copies  int // copies that are not lost
	OnShelf int // copies on the open shelf
	Waiting int // members in the hold queue
}

// Store is called by Library; implemented by MemoryStore.
// It returns the same *Book and *Member for one ID, because the locks live in them.
type Store interface {
	AddBook(b *Book) error
	AddMember(m *Member) error
	LinkCopy(code Barcode, isbn ISBN) error // BookOf(code) finds the book after this
	Book(isbn ISBN) (*Book, error)
	BookOf(code Barcode) (*Book, error)
	Member(id MemberID) (*Member, error)
	Books() []*Book
}

// Catalog is called by Library.Search and Library.AddBook; implemented by IndexCatalog.
type Catalog interface {
	Add(info BookInfo)
	Search(query string) []ISBN
}

// FinePolicy is called by Member.closeLoan under the book and member locks; implemented by PerDayFine.
// It must not do I/O or take a lock.
type FinePolicy interface {
	Fine(l Loan, returned time.Time) Money
}

// Notifier is called by Library after the locks are released; implemented by a push or email sender.
type Notifier interface {
	Notify(to MemberID, msg string)
}

// Clock is called by Library; implemented by a wall clock and by a fake in tests.
type Clock interface {
	Now() time.Time
}
