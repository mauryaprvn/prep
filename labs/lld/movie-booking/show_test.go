package moviebooking

import (
	"errors"
	"reflect"
	"testing"
	"time"
)

// Case 1 and Case 2: Alice holds B4 and B5; Bob asks for B5 and B6.
func TestAllOrNothing(t *testing.T) {
	w := newWorld()
	a := w.mustHold(t, "alice-1", "alice", "B4", "B5")
	if a.State != Held || a.Amount != 500*Rupee || !a.HeldUntil.Equal(w.clock.Now().Add(HoldFor)) {
		t.Fatalf("alice: %+v", a)
	}
	_, err := w.hold(t, "bob-1", "bob", "B5", "B6")
	var taken *TakenError
	if !errors.Is(err, ErrTaken) || !errors.As(err, &taken) || !reflect.DeepEqual(taken.Seats, []SeatID{"B5"}) {
		t.Fatalf("bob: %v", err)
	}
	if got := w.status(t, "B6"); got != SeatFree {
		t.Fatalf("B6 = %v, want free: a refused hold keeps nothing", got)
	}
	if _, err := w.show.Get("bob-1"); !errors.Is(err, ErrNoBooking) {
		t.Fatalf("a refused hold saved a booking: %v", err)
	}
}

// Case 3: Alice does not pay. At 18:10 her hold has run out.
func TestExpiredHoldIsFree(t *testing.T) {
	w := newWorld()
	w.mustHold(t, "alice-1", "alice", "B4", "B5")
	w.clock.add(HoldFor - time.Second)
	if _, err := w.hold(t, "carol-1", "carol", "B4"); !errors.Is(err, ErrTaken) {
		t.Fatalf("one second before the deadline: %v", err)
	}
	w.clock.add(time.Second)
	if got := w.status(t, "B5"); got != SeatFree {
		t.Fatalf("B5 = %v at the deadline, want free", got)
	}
	w.mustHold(t, "carol-1", "carol", "B4")
	a, _ := w.show.Get("alice-1")
	if a.State != Expired {
		t.Fatalf("alice = %v, want Expired", a.State)
	}
	if _, err := w.svc.Pay("S1", "alice-1"); !errors.Is(err, ErrExpired) {
		t.Fatalf("pay after expiry: %v", err)
	}
	if w.pay.calls() != 0 {
		t.Fatal("charged an expired booking")
	}
	if got := w.status(t, "B5"); got != SeatFree {
		t.Fatalf("B5 = %v, want free: Alice's other seat", got)
	}
}

// Case 4: the same booking ID is sent two times.
func TestHoldRetry(t *testing.T) {
	w := newWorld()
	first := w.mustHold(t, "alice-1", "alice", "B4", "B5")
	w.clock.add(time.Minute)
	again := w.mustHold(t, "alice-1", "alice", "B4", "B5")
	if !reflect.DeepEqual(first, again) {
		t.Fatalf("retry changed the booking: %+v vs %+v", first, again)
	}
}

func TestHoldValidation(t *testing.T) {
	w := newWorld()
	eleven := []SeatID{"A1", "A2", "A3", "A4", "A5", "A6", "A7", "A8", "B1", "B2", "B3"}
	for name, seats := range map[string][]SeatID{
		"none":         nil,
		"unknown seat": {"Z9"},
		"seat twice":   {"B4", "B4"},
		"too many":     eleven,
	} {
		if _, err := w.hold(t, "x", "alice", seats...); !errors.Is(err, ErrInvalid) {
			t.Errorf("%s: %v", name, err)
		}
	}
	if got := w.status(t, "B4"); got != SeatFree {
		t.Fatalf("a rejected request changed B4: %v", got)
	}
}

func TestPricing(t *testing.T) {
	w := newWorld()
	b := w.mustHold(t, "alice-1", "alice", "B4", "C4")
	if b.Amount != 250*Rupee+400*Rupee {
		t.Fatalf("amount = %d", b.Amount)
	}
	friday := ShowInfo{Start: saturday.Add(-24 * time.Hour)}
	if p := pricing.Price(friday, Seat{"C4", Premium}); p != 350*Rupee {
		t.Fatalf("friday premium = %d", p)
	}
}

func TestSeatMap(t *testing.T) {
	w := newWorld()
	w.mustHold(t, "alice-1", "alice", "B4")
	w.mustHold(t, "dev-1", "dev", "C4")
	if _, err := w.svc.Pay("S1", "dev-1"); err != nil {
		t.Fatal(err)
	}
	want := map[SeatID]SeatStatus{"B4": SeatHeld, "C4": SeatBooked, "A1": SeatFree}
	for seat, s := range want {
		if got := w.status(t, seat); got != s {
			t.Errorf("%s = %v, want %v", seat, got, s)
		}
	}
}

func TestCancel(t *testing.T) {
	w := newWorld()
	w.mustHold(t, "alice-1", "alice", "B4", "B5")
	b, err := w.svc.Cancel("S1", "alice-1")
	if err != nil || b.State != Cancelled {
		t.Fatalf("cancel: %v %v", b.State, err)
	}
	if _, err := w.svc.Cancel("S1", "alice-1"); err != nil {
		t.Fatalf("second cancel: %v", err)
	}
	w.mustHold(t, "bob-1", "bob", "B5")
	if _, err := w.svc.Pay("S1", "alice-1"); !errors.Is(err, ErrCancelled) {
		t.Fatalf("pay after cancel: %v", err)
	}
}

func TestSweeperAgreesWithLazyExpiry(t *testing.T) {
	w := newWorld()
	w.mustHold(t, "alice-1", "alice", "B4")
	w.clock.add(5 * time.Minute)
	w.mustHold(t, "bob-1", "bob", "B6")
	w.clock.add(5 * time.Minute) // Alice's deadline; Bob has 5 minutes left
	before := w.status(t, "B4")
	out := w.show.Expire(w.clock.Now())
	if len(out) != 1 || out[0].ID != "alice-1" || out[0].State != Expired {
		t.Fatalf("expired: %+v", out)
	}
	if before != SeatFree || w.status(t, "B4") != SeatFree || w.status(t, "B6") != SeatHeld {
		t.Fatal("the sweeper changed what the seat map shows")
	}
}
