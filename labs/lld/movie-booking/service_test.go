package moviebooking

import (
	"errors"
	"testing"
	"time"
)

func TestPayConfirms(t *testing.T) {
	w := newWorld()
	w.mustHold(t, "alice-1", "alice", "B4", "B5")
	b, err := w.svc.Pay("S1", "alice-1")
	if err != nil || b.State != Confirmed {
		t.Fatalf("pay: %v %v", b.State, err)
	}
	if w.pay.keys[0] != "alice-1/0" || w.pay.amounts[0] != 500*Rupee {
		t.Fatalf("charge: %v %v", w.pay.keys, w.pay.amounts)
	}
	if len(w.note.sent) != 1 || w.note.sent[0] != "alice booking confirmed alice-1" {
		t.Fatalf("notify: %v", w.note.sent)
	}
	// A retry after success charges nothing and notifies nobody.
	again, err := w.svc.Pay("S1", "alice-1")
	if err != nil || again.State != Confirmed || w.pay.calls() != 1 || len(w.note.sent) != 1 {
		t.Fatalf("retry: %v %v calls=%d", again.State, err, w.pay.calls())
	}
	// A confirmed booking never expires.
	w.clock.add(time.Hour)
	if _, err := w.hold(t, "bob-1", "bob", "B4"); !errors.Is(err, ErrTaken) {
		t.Fatalf("hold on a sold seat: %v", err)
	}
	if _, err := w.svc.Cancel("S1", "alice-1"); !errors.Is(err, ErrConfirmed) {
		t.Fatalf("cancel confirmed: %v", err)
	}
}

func TestDeclineThenNewCard(t *testing.T) {
	w := newWorld()
	w.pay.results = []error{ErrDeclined, nil}
	w.mustHold(t, "alice-1", "alice", "B4", "B5")
	b, err := w.svc.Pay("S1", "alice-1")
	if !errors.Is(err, ErrDeclined) || b.State != Held || b.Attempt != 1 {
		t.Fatalf("decline: %v %v %d", b.State, err, b.Attempt)
	}
	if _, err := w.hold(t, "bob-1", "bob", "B5"); !errors.Is(err, ErrTaken) {
		t.Fatal("a decline freed the seats inside the hold time")
	}
	b, err = w.svc.Pay("S1", "alice-1")
	if err != nil || b.State != Confirmed {
		t.Fatalf("second card: %v %v", b.State, err)
	}
	if w.pay.keys[0] != "alice-1/0" || w.pay.keys[1] != "alice-1/1" {
		t.Fatalf("keys: %v", w.pay.keys)
	}
}

func TestTimeoutKeepsKey(t *testing.T) {
	w := newWorld()
	timeout := errors.New("provider timeout")
	w.pay.results = []error{timeout, nil}
	w.mustHold(t, "alice-1", "alice", "B4")
	if _, err := w.svc.Pay("S1", "alice-1"); !errors.Is(err, timeout) {
		t.Fatal(err)
	}
	if _, err := w.svc.Pay("S1", "alice-1"); err != nil {
		t.Fatal(err)
	}
	if w.pay.keys[0] != "alice-1/0" || w.pay.keys[1] != "alice-1/0" {
		t.Fatalf("an unknown result must reuse the key: %v", w.pay.keys)
	}
}

// The hold time runs out while the charge is in progress.
func TestPayingKeepsSeatsPastDeadline(t *testing.T) {
	w := newWorld()
	w.mustHold(t, "alice-1", "alice", "B4")
	w.clock.add(HoldFor - time.Second)
	var bobErr error
	w.pay.during = func() {
		w.clock.add(time.Minute) // the deadline passes during Charge
		_, bobErr = w.hold(t, "bob-1", "bob", "B4")
	}
	b, err := w.svc.Pay("S1", "alice-1")
	if err != nil || b.State != Confirmed {
		t.Fatalf("pay: %v %v", b.State, err)
	}
	if !errors.Is(bobErr, ErrTaken) {
		t.Fatalf("bob took a seat in Paying: %v", bobErr)
	}
}

func TestDeclineAfterDeadlineExpires(t *testing.T) {
	w := newWorld()
	w.pay.results = []error{ErrDeclined}
	w.mustHold(t, "alice-1", "alice", "B4")
	w.clock.add(HoldFor - time.Second)
	w.pay.during = func() { w.clock.add(time.Minute) }
	b, err := w.svc.Pay("S1", "alice-1")
	if !errors.Is(err, ErrDeclined) || b.State != Expired {
		t.Fatalf("decline after deadline: %v %v", b.State, err)
	}
	if w.status(t, "B4") != SeatFree {
		t.Fatal("B4 not free")
	}
}

func TestPayDuringPay(t *testing.T) {
	w := newWorld()
	w.mustHold(t, "alice-1", "alice", "B4")
	var second, cancel error
	w.pay.during = func() {
		_, second = w.svc.Pay("S1", "alice-1")
		_, cancel = w.svc.Cancel("S1", "alice-1")
	}
	if _, err := w.svc.Pay("S1", "alice-1"); err != nil {
		t.Fatal(err)
	}
	if !errors.Is(second, ErrPaying) || !errors.Is(cancel, ErrPaying) || w.pay.calls() != 1 {
		t.Fatalf("second=%v cancel=%v calls=%d", second, cancel, w.pay.calls())
	}
}

func TestFindShows(t *testing.T) {
	late := NewShow(ShowInfo{ID: "S2", Movie: "Dune", City: "Pune", Start: saturday.Add(3 * time.Hour)}, screen(), pricing)
	other := NewShow(ShowInfo{ID: "S3", Movie: "Dune", City: "Delhi", Start: saturday}, screen(), pricing)
	store := NewMemoryStore(late, newShow(), other)
	got := store.Find("Dune", "Pune")
	if len(got) != 2 || got[0].ID != "S1" || got[1].ID != "S2" {
		t.Fatalf("find: %+v", got)
	}
	if _, err := store.Get("S9"); !errors.Is(err, ErrNoShow) {
		t.Fatal(err)
	}
}
