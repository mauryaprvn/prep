package library

import (
	"errors"
	"fmt"
	"sync"
	"testing"
	"time"
)

// The running example: two copies of "Designing Data-Intensive Applications",
// and the members Alice, Bob, Carol and Dev. Day d is d October 2026, 10:00.
const ddia ISBN = "9781449373320"

func oct(d int) time.Time { return time.Date(2026, 10, d, 10, 0, 0, 0, time.UTC) }

var fines = PerDayFine{Rate: 10 * Rupee, Cap: 200 * Rupee}

// fakeClock starts on 1 October.
type fakeClock struct {
	mu  sync.Mutex
	now time.Time
}

func (c *fakeClock) Now() time.Time {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.now
}

func (c *fakeClock) set(t time.Time) {
	c.mu.Lock()
	c.now = t
	c.mu.Unlock()
}

type fakeNotifier struct {
	mu   sync.Mutex
	sent []string // "bob: message"
}

func (n *fakeNotifier) Notify(to MemberID, msg string) {
	n.mu.Lock()
	defer n.mu.Unlock()
	n.sent = append(n.sent, fmt.Sprintf("%s: %s", to, msg))
}

func (n *fakeNotifier) all() []string {
	n.mu.Lock()
	defer n.mu.Unlock()
	return append([]string(nil), n.sent...)
}

type world struct {
	lib   *Library
	store *MemoryStore
	clock *fakeClock
	note  *fakeNotifier
}

func newWorld(t testing.TB) *world {
	t.Helper()
	w := &world{store: NewMemoryStore(), clock: &fakeClock{now: oct(1)}, note: &fakeNotifier{}}
	w.lib = New(w.store, NewIndexCatalog(), fines, w.note, w.clock)
	must(t, w.lib.AddBook(BookInfo{
		ISBN:     ddia,
		Title:    "Designing Data-Intensive Applications",
		Authors:  []string{"Martin Kleppmann"},
		Subjects: []string{"databases", "distributed systems"},
		Price:    1500 * Rupee,
	}))
	for _, code := range []Barcode{"ddia-1", "ddia-2"} {
		_, err := w.lib.AddCopy(ddia, code)
		must(t, err)
	}
	for _, id := range []MemberID{"alice", "bob", "carol", "dev"} {
		must(t, w.lib.AddMember(id, string(id)))
	}
	return w
}

func must(t testing.TB, err error) {
	t.Helper()
	if err != nil {
		t.Fatal(err)
	}
}

func wantErr(t testing.TB, err, want error) {
	t.Helper()
	if !errors.Is(err, want) {
		t.Fatalf("got error %v, want %v", err, want)
	}
}

func (w *world) book(t testing.TB, isbn ISBN) *Book {
	t.Helper()
	b, err := w.store.Book(isbn)
	must(t, err)
	return b
}

// state returns the state of a copy and the member it belongs to, if any.
func (w *world) state(t testing.TB, code Barcode) (CopyState, MemberID) {
	t.Helper()
	b, err := w.store.BookOf(code)
	must(t, err)
	b.mu.Lock()
	defer b.mu.Unlock()
	c := b.find(code)
	if c.holder == nil {
		return c.State, ""
	}
	return c.State, c.holder.ID
}

// checkInvariants checks the invariants of the note's summary on every book and member.
func (w *world) checkInvariants(t testing.TB) {
	t.Helper()
	onLoan := map[Barcode]MemberID{}
	for _, b := range w.store.Books() {
		b.mu.Lock()
		inQueue := map[*Member]bool{}
		for _, m := range b.queue {
			if inQueue[m] {
				t.Errorf("%s waits two times for %s", m.ID, b.Info.ISBN)
			}
			inQueue[m] = true
		}
		for _, c := range b.copies {
			switch c.State {
			case Available:
				if len(b.queue) > 0 {
					t.Errorf("%s is on the open shelf while %d members wait", c.Barcode, len(b.queue))
				}
			case OnLoan:
				onLoan[c.Barcode] = c.holder.ID
			case OnHoldShelf:
				if c.holder == nil || c.pickupBy.IsZero() {
					t.Errorf("%s is on the hold shelf for nobody", c.Barcode)
				} else if inQueue[c.holder] {
					t.Errorf("%s is on the hold shelf for %s, who still waits", c.Barcode, c.holder.ID)
				}
			}
		}
		b.mu.Unlock()
	}
	loans := 0
	w.store.mu.RLock()
	members := make([]*Member, 0, len(w.store.members))
	for _, m := range w.store.members {
		members = append(members, m)
	}
	w.store.mu.RUnlock()
	for _, m := range members {
		ls := m.Loans()
		if len(ls) > MaxLoans {
			t.Errorf("%s has %d loans", m.ID, len(ls))
		}
		for _, l := range ls {
			if onLoan[l.Copy] != m.ID {
				t.Errorf("%s has a loan of %s, but the copy says %q", m.ID, l.Copy, onLoan[l.Copy])
			}
			loans++
		}
	}
	if loans != len(onLoan) {
		t.Errorf("members have %d loans, books have %d copies on loan", loans, len(onLoan))
	}
}
