package library

import (
	"reflect"
	"testing"
	"time"
)

// The timeline of the running example in the note.
func TestRunningExample(t *testing.T) {
	w := newWorld(t)

	// 1 Oct: Alice and Carol borrow the two copies.
	a, err := w.lib.Borrow("alice", "ddia-1")
	must(t, err)
	_, err = w.lib.Borrow("carol", "ddia-2")
	must(t, err)
	if !a.Due.Equal(oct(15)) {
		t.Fatalf("due %v, want 15 Oct", a.Due)
	}

	// 2 Oct: nobody waits, so Alice can renew.
	w.clock.set(oct(2))
	a, err = w.lib.Renew("alice", "ddia-1")
	must(t, err)
	if !a.Due.Equal(oct(29)) || a.Renewals != 1 {
		t.Fatalf("renewed loan %+v, want due 29 Oct, 1 renewal", a)
	}

	// 3 Oct: both copies are out, so Bob places a hold.
	w.clock.set(oct(3))
	pos, err := w.lib.PlaceHold("bob", ddia)
	must(t, err)
	if pos != 1 {
		t.Fatalf("Bob is number %d, want 1", pos)
	}
	if got := w.lib.Search("data intensive"); len(got) != 1 || got[0].OnShelf != 0 || got[0].Waiting != 1 {
		t.Fatalf("search %+v, want DDIA with 0 on the shelf and 1 waiting", got)
	}

	// 14 Oct: Bob waits, so Carol cannot renew.
	w.clock.set(oct(14))
	_, err = w.lib.Renew("carol", "ddia-2")
	wantErr(t, err, ErrHoldsWaiting)

	// 17 Oct: Carol returns two days late. The copy goes to Bob.
	w.clock.set(oct(17))
	r, err := w.lib.Return("ddia-2")
	must(t, err)
	want := Shelving{Copy: "ddia-2", HeldFor: "bob", PickupBy: oct(20)}
	if r.Fine != 20*Rupee || r.Next != want {
		t.Fatalf("receipt %+v, want ₹20 and %+v", r, want)
	}
	if got := w.note.all(); !reflect.DeepEqual(got, []string{`bob: "Designing Data-Intensive Applications" waits for you until 2026-10-20`}) {
		t.Fatalf("notices %q", got)
	}
	_, err = w.lib.Borrow("dev", "ddia-2")
	wantErr(t, err, ErrReserved)

	// 18 Oct: Bob takes the copy from the hold shelf.
	w.clock.set(oct(18))
	b, err := w.lib.Borrow("bob", "ddia-2")
	must(t, err)
	if !b.Due.Equal(time.Date(2026, 11, 1, 10, 0, 0, 0, time.UTC)) {
		t.Fatalf("Bob's due date %v, want 1 Nov", b.Due)
	}

	// 29 Oct: Alice returns on time, and nobody waits.
	w.clock.set(oct(29))
	r, err = w.lib.Return("ddia-1")
	must(t, err)
	if r.Fine != 0 || r.Next != (Shelving{Copy: "ddia-1"}) {
		t.Fatalf("receipt %+v, want no fine, the open shelf", r)
	}
	w.checkInvariants(t)
}

func TestSearch(t *testing.T) {
	w := newWorld(t)
	must(t, w.lib.AddBook(BookInfo{ISBN: "9780134190440", Title: "The Go Programming Language", Authors: []string{"Alan Donovan", "Brian Kernighan"}, Subjects: []string{"programming"}}))
	for _, q := range []string{"Kleppmann", "distributed DATA", "data-intensive"} {
		got := w.lib.Search(q)
		if len(got) != 1 || got[0].Book.ISBN != ddia || got[0].Copies != 2 || got[0].OnShelf != 2 {
			t.Fatalf("Search(%q) = %+v", q, got)
		}
	}
	if got := w.lib.Search("kernighan databases"); len(got) != 0 {
		t.Fatalf("every word must match, got %+v", got)
	}
}

func TestBorrowRules(t *testing.T) {
	w := newWorld(t)
	for i := range 6 {
		isbn := ISBN(rune('a' + i))
		must(t, w.lib.AddBook(BookInfo{ISBN: isbn, Title: string(isbn)}))
		_, err := w.lib.AddCopy(isbn, Barcode(isbn+"-1"))
		must(t, err)
	}
	for _, code := range []Barcode{"a-1", "b-1", "c-1", "d-1", "e-1"} {
		_, err := w.lib.Borrow("alice", code)
		must(t, err)
	}
	_, err := w.lib.Borrow("alice", "f-1")
	wantErr(t, err, ErrLimit)

	// A second scan of the same borrow returns the same loan.
	again, err := w.lib.Borrow("alice", "a-1")
	must(t, err)
	if again.Copy != "a-1" || !again.Due.Equal(oct(15)) {
		t.Fatalf("second scan %+v", again)
	}

	// A copy on loan to Alice is not available to Bob.
	_, err = w.lib.Borrow("bob", "a-1")
	wantErr(t, err, ErrNotAvailable)

	// An overdue loan blocks the member.
	w.clock.set(oct(15))
	_, err = w.lib.Return("a-1")
	must(t, err)
	_, err = w.lib.Borrow("alice", "f-1")
	wantErr(t, err, ErrOverdue)

	// Fines of ₹100 or more block the member until they pay.
	w.clock.set(oct(25))
	for _, code := range []Barcode{"b-1", "c-1", "d-1", "e-1"} {
		_, err := w.lib.Return(code)
		must(t, err)
	}
	if owed := w.store.members["alice"].Owed(); owed != 4*100*Rupee { // 10 days late each
		t.Fatalf("owed ₹%d, want ₹400", owed/Rupee)
	}
	_, err = w.lib.Borrow("alice", "f-1")
	wantErr(t, err, ErrBlocked)
	_, err = w.lib.PayFine("alice", 1000*Rupee)
	wantErr(t, err, ErrAmount)
	left, err := w.lib.PayFine("alice", 360*Rupee)
	must(t, err)
	if left != 40*Rupee {
		t.Fatalf("left %d", left)
	}
	_, err = w.lib.Borrow("alice", "f-1")
	must(t, err)
	w.checkInvariants(t)
}

func TestReturnTwice(t *testing.T) {
	w := newWorld(t)
	_, err := w.lib.Borrow("carol", "ddia-2")
	must(t, err)
	w.clock.set(oct(17))
	_, err = w.lib.Return("ddia-2")
	must(t, err)
	_, err = w.lib.Return("ddia-2")
	wantErr(t, err, ErrNotOnLoan)
	if owed := w.store.members["carol"].Owed(); owed != 20*Rupee {
		t.Fatalf("owed %d paise, want one fine of ₹20", owed)
	}
}

func TestHoldRules(t *testing.T) {
	w := newWorld(t)
	_, err := w.lib.PlaceHold("bob", ddia)
	wantErr(t, err, ErrAvailable) // two copies on the open shelf

	_, err = w.lib.Borrow("alice", "ddia-1")
	must(t, err)
	_, err = w.lib.PlaceHold("bob", ddia)
	wantErr(t, err, ErrAvailable) // ddia-2 is still on the shelf

	_, err = w.lib.Borrow("carol", "ddia-2")
	must(t, err)
	_, err = w.lib.PlaceHold("alice", ddia)
	wantErr(t, err, ErrHasCopy)

	p1, err := w.lib.PlaceHold("bob", ddia)
	must(t, err)
	p2, err := w.lib.PlaceHold("bob", ddia) // a retry keeps its place
	must(t, err)
	p3, err := w.lib.PlaceHold("dev", ddia)
	must(t, err)
	if p1 != 1 || p2 != 1 || p3 != 2 {
		t.Fatalf("places %d %d %d, want 1 1 2", p1, p2, p3)
	}
	w.checkInvariants(t)
}

// Case 4 of the note: the pickup deadline passes.
func TestPickupDeadline(t *testing.T) {
	w := newWorld(t)
	w.lib.Borrow("alice", "ddia-1")
	w.lib.Borrow("carol", "ddia-2")
	w.lib.PlaceHold("bob", ddia)
	w.lib.PlaceHold("dev", ddia)
	w.clock.set(oct(17))
	r, err := w.lib.Return("ddia-2")
	must(t, err)
	if r.Next.HeldFor != "bob" {
		t.Fatalf("held for %q", r.Next.HeldFor)
	}

	w.clock.set(oct(19))
	if pull := w.lib.ExpireHolds(); len(pull) != 0 {
		t.Fatalf("pull list %+v before the deadline", pull)
	}
	w.clock.set(oct(20))
	pull := w.lib.ExpireHolds()
	if want := []Shelving{{Copy: "ddia-2", HeldFor: "dev", PickupBy: oct(23)}}; !reflect.DeepEqual(pull, want) {
		t.Fatalf("pull list %+v, want %+v", pull, want)
	}
	_, err = w.lib.Borrow("bob", "ddia-2")
	wantErr(t, err, ErrReserved)

	w.clock.set(oct(23))
	pull = w.lib.ExpireHolds()
	if want := []Shelving{{Copy: "ddia-2"}}; !reflect.DeepEqual(pull, want) {
		t.Fatalf("pull list %+v, want the open shelf", pull)
	}
	if s, _ := w.state(t, "ddia-2"); s != Available {
		t.Fatalf("ddia-2 is %v", s)
	}
	if n := len(w.note.all()); n != 2 {
		t.Fatalf("%d notices, want 2: Bob, then Dev", n)
	}
	w.checkInvariants(t)
}

// The holder can take the copy after the deadline until the sweep moves it.
func TestHolderBeforeSweep(t *testing.T) {
	w := newWorld(t)
	w.lib.Borrow("alice", "ddia-1")
	w.lib.Borrow("carol", "ddia-2")
	w.lib.PlaceHold("bob", ddia)
	w.clock.set(oct(17))
	w.lib.Return("ddia-2")
	w.clock.set(oct(20).Add(5 * time.Hour))
	_, err := w.lib.Borrow("bob", "ddia-2")
	must(t, err)
	if pull := w.lib.ExpireHolds(); len(pull) != 0 {
		t.Fatalf("pull list %+v", pull)
	}
}

func TestAddCopyWhileMembersWait(t *testing.T) {
	w := newWorld(t)
	w.lib.Borrow("alice", "ddia-1")
	w.lib.Borrow("carol", "ddia-2")
	w.lib.PlaceHold("bob", ddia)
	s, err := w.lib.AddCopy(ddia, "ddia-3")
	must(t, err)
	if s.HeldFor != "bob" {
		t.Fatalf("new copy %+v, want held for Bob", s)
	}
	_, err = w.lib.AddCopy(ddia, "ddia-3")
	wantErr(t, err, ErrExists)
	w.checkInvariants(t)
}

func TestCancelHold(t *testing.T) {
	w := newWorld(t)
	w.lib.Borrow("alice", "ddia-1")
	w.lib.Borrow("carol", "ddia-2")
	w.lib.PlaceHold("bob", ddia)
	w.lib.PlaceHold("dev", ddia)

	// Bob leaves the queue.
	must(t, w.lib.CancelHold("bob", ddia))
	wantErr(t, w.lib.CancelHold("bob", ddia), ErrNoHold)

	// Dev gives up a copy on the hold shelf; nobody else waits.
	w.clock.set(oct(17))
	r, _ := w.lib.Return("ddia-2")
	if r.Next.HeldFor != "dev" {
		t.Fatalf("held for %q", r.Next.HeldFor)
	}
	must(t, w.lib.CancelHold("dev", ddia))
	if s, _ := w.state(t, "ddia-2"); s != Available {
		t.Fatalf("ddia-2 is %v", s)
	}
	w.checkInvariants(t)
}

func TestRenewRules(t *testing.T) {
	w := newWorld(t)
	w.lib.Borrow("alice", "ddia-1")
	_, err := w.lib.Renew("bob", "ddia-1")
	wantErr(t, err, ErrNotOnLoan)
	for range MaxRenewals {
		_, err := w.lib.Renew("alice", "ddia-1")
		must(t, err)
	}
	_, err = w.lib.Renew("alice", "ddia-1")
	wantErr(t, err, ErrRenewLimit)
	w.clock.set(oct(1).Add(3 * LoanPeriod))
	_, err = w.lib.Renew("alice", "ddia-1")
	wantErr(t, err, ErrOverdue)
}

func TestReportLost(t *testing.T) {
	w := newWorld(t)
	w.lib.Borrow("carol", "ddia-2")
	charge, err := w.lib.ReportLost("carol", "ddia-2")
	must(t, err)
	if charge != 1500*Rupee {
		t.Fatalf("charge %d", charge)
	}
	if got := w.lib.Search("kleppmann")[0]; got.Copies != 1 || got.OnShelf != 1 {
		t.Fatalf("availability %+v, want 1 copy", got)
	}
	_, err = w.lib.Return("ddia-2")
	wantErr(t, err, ErrNotOnLoan)
	_, err = w.lib.Borrow("bob", "ddia-2")
	wantErr(t, err, ErrNotAvailable)
	w.checkInvariants(t)
}

func TestPerDayFine(t *testing.T) {
	l := Loan{Due: oct(15)}
	for _, c := range []struct {
		returned time.Time
		want     Money
	}{
		{oct(14), 0},
		{oct(15), 0},
		{oct(15).Add(time.Minute), 10 * Rupee}, // a started day counts
		{oct(17), 20 * Rupee},
		{oct(15).AddDate(0, 2, 0), 200 * Rupee}, // the cap
	} {
		if got := fines.Fine(l, c.returned); got != c.want {
			t.Errorf("Fine at %v = %d, want %d", c.returned, got, c.want)
		}
	}
}

// Two copies pass the pickup deadline in one sweep, and one member waits.
func TestSweepTwoCopiesOneMember(t *testing.T) {
	w := newWorld(t)
	w.lib.Borrow("alice", "ddia-1")
	w.lib.Borrow("carol", "ddia-2")
	w.lib.PlaceHold("bob", ddia)
	w.lib.PlaceHold("dev", ddia)
	w.clock.set(oct(10))
	w.lib.Return("ddia-1") // to Bob
	w.lib.Return("ddia-2") // to Dev
	must(t, w.lib.AddMember("eve", "eve"))
	if _, err := w.lib.PlaceHold("eve", ddia); err != nil {
		t.Fatal(err)
	}
	w.clock.set(oct(13))
	pull := w.lib.ExpireHolds()
	want := []Shelving{{Copy: "ddia-1", HeldFor: "eve", PickupBy: oct(16)}, {Copy: "ddia-2"}}
	if !reflect.DeepEqual(pull, want) {
		t.Fatalf("pull list %+v, want %+v", pull, want)
	}
	w.checkInvariants(t)
}

// A holder who owes fines cannot borrow, and the copy stays on the hold shelf for them.
func TestBlockedHolderKeepsHold(t *testing.T) {
	w := newWorld(t)
	w.lib.Borrow("alice", "ddia-1")
	w.lib.Borrow("bob", "ddia-2")
	w.clock.set(oct(30)) // Bob is 15 days late: ₹150
	w.lib.Return("ddia-2")
	w.lib.Borrow("carol", "ddia-2")
	w.lib.PlaceHold("bob", ddia)
	r, err := w.lib.Return("ddia-1") // Alice, to Bob
	must(t, err)
	if r.Next.HeldFor != "bob" {
		t.Fatalf("held for %q", r.Next.HeldFor)
	}
	_, err = w.lib.Borrow("bob", "ddia-1")
	wantErr(t, err, ErrBlocked)
	if s, h := w.state(t, "ddia-1"); s != OnHoldShelf || h != "bob" {
		t.Fatalf("ddia-1 is %v for %q", s, h)
	}
	_, err = w.lib.PayFine("bob", 150*Rupee)
	must(t, err)
	_, err = w.lib.Borrow("bob", "ddia-1")
	must(t, err)
	w.checkInvariants(t)
}
