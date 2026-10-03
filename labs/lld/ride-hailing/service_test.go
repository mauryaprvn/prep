package ridehailing

import (
	"errors"
	"testing"
	"time"
)

// The running example: Asha asks for a Sedan; Farid has the best drive time.
func TestHappyPath(t *testing.T) {
	w := newWorld(t, 2)
	w.cast()
	w.surge.Set(grid.CellOf(pickup), 13_000)

	q, err := w.svc.Quote("asha", pickup, drop, Sedan)
	if err != nil || q.SurgeBP != 13_000 || q.Estimate.Total != 27700 {
		t.Fatalf("quote: %+v, %v", q, err)
	}
	id, err := w.svc.RequestRide(q.ID)
	if err != nil {
		t.Fatal(err)
	}
	w.accept(id, "farid")
	w.check()
	if w.status("farid") != OnRide || w.ride(id).State != Assigned {
		t.Fatal("not assigned")
	}

	w.ping("farid", Point{2650, 2300})
	if err := w.svc.Arrive("farid", id); err != nil {
		t.Fatal(err)
	}
	if err := w.svc.StartTrip("farid", id); err != nil {
		t.Fatal(err)
	}
	w.surge.Set(grid.CellOf(pickup), 20_000) // a surge change after the request does not count
	w.clock.Advance(12 * time.Minute)
	w.ping("farid", Point{6750, 2300})
	w.clock.Advance(12 * time.Minute)
	w.ping("farid", Point{6750, 6400})

	fare, err := w.svc.EndTrip("farid", id)
	if err != nil || fare.Total != 27700 || fare.Distance != 11480 || fare.Time != 4800 {
		t.Fatalf("fare: %+v, %v", fare, err)
	}
	w.check()
	if v := w.ride(id); v.State != Completed || v.Payment != Paid || w.pay.charged[string(id)] != 27700 {
		t.Fatalf("after end: %+v, charged %v", v, w.pay.charged)
	}
	if w.status("farid") != Available {
		t.Fatal("driver not free")
	}
	if again, err := w.svc.EndTrip("farid", id); err != nil || again != fare {
		t.Fatalf("retry of EndTrip: %+v, %v", again, err)
	}
	w.request("asha") // the rider may book again
}

func TestOfferTimeoutMovesOn(t *testing.T) {
	w := newWorld(t, 10)
	w.cast()
	id := w.request("asha")
	first := w.offeredTo(id, "farid")

	w.clock.Advance(15 * time.Second)
	w.offeredTo(id, "meena")
	w.check()
	if w.status("farid") != Available {
		t.Fatal("farid still reserved")
	}
	if err := w.svc.AcceptOffer("farid", first.ID); !errors.Is(err, ErrOfferGone) {
		t.Fatalf("late accept: %v", err)
	}
	w.clock.Advance(15 * time.Second)
	w.offeredTo(id, "ravi")
	w.clock.Advance(15 * time.Second)
	// Everyone timed out. The ride waits for a new driver until the deadline.
	if v := w.ride(id); v.State != Matching || v.Offer.ID != "" {
		t.Fatalf("after three timeouts: %+v", v)
	}
	w.driver("zara", Sedan, Point{2700, 2400}, 2*time.Minute)
	w.clock.Advance(5 * time.Second)
	w.offeredTo(id, "zara")
}

// The timer goroutine is late. The deadline in the offer still holds.
func TestAcceptAfterDeadlineBeforeTimer(t *testing.T) {
	w := newWorld(t, 10)
	w.cast()
	id := w.request("asha")
	o := w.offeredTo(id, "farid")
	w.clock.Jump(15 * time.Second)
	if err := w.svc.AcceptOffer("farid", o.ID); !errors.Is(err, ErrOfferGone) {
		t.Fatalf("accept at the deadline: %v", err)
	}
	w.clock.Advance(0) // the late timer runs now
	w.offeredTo(id, "meena")
	w.check()
}

func TestDeclineMovesOn(t *testing.T) {
	w := newWorld(t, 10)
	w.cast()
	id := w.request("asha")
	o := w.offeredTo(id, "farid")
	if err := w.svc.DeclineOffer("farid", o.ID); err != nil {
		t.Fatal(err)
	}
	if err := w.svc.DeclineOffer("farid", o.ID); err != nil { // a retry
		t.Fatal(err)
	}
	w.offeredTo(id, "meena")
	if w.note.count(OfferSent) != 2 {
		t.Fatalf("offers sent: %d", w.note.count(OfferSent))
	}
	w.clock.Advance(15 * time.Second) // farid's old timer is stale and does nothing
	w.offeredTo(id, "ravi")
	w.check()
}

func TestNoDriverFound(t *testing.T) {
	w := newWorld(t, 10)
	id := w.request("asha")
	w.clock.Advance(119 * time.Second)
	if w.ride(id).State != Matching {
		t.Fatal("ended early")
	}
	w.clock.Advance(1 * time.Second)
	if v := w.ride(id); v.State != NoDriverFound || w.note.count(NoDriver) != 1 {
		t.Fatalf("after the deadline: %+v", v)
	}
	w.check()
	w.request("asha") // the rider may try again
}

func TestRiderCancelWhileOffered(t *testing.T) {
	w := newWorld(t, 10)
	w.cast()
	id := w.request("asha")
	o := w.offeredTo(id, "farid")
	if err := w.svc.CancelByRider("asha", id); err != nil {
		t.Fatal(err)
	}
	if err := w.svc.AcceptOffer("farid", o.ID); !errors.Is(err, ErrOfferGone) {
		t.Fatalf("accept after cancel: %v", err)
	}
	w.clock.Advance(time.Minute) // the stale timer finds no offer
	if v := w.ride(id); v.State != Cancelled || v.Payment != NothingDue || w.status("farid") != Available {
		t.Fatalf("after cancel: %+v", v)
	}
	w.check()
}

func TestRiderCancelFee(t *testing.T) {
	w := newWorld(t, 10)
	w.cast()
	free := w.request("asha")
	w.accept(free, "farid")
	w.clock.Advance(time.Minute)
	if err := w.svc.CancelByRider("asha", free); err != nil {
		t.Fatal(err)
	}
	if v := w.ride(free); v.Payment != NothingDue {
		t.Fatalf("cancel within the free window: %+v", v)
	}

	paid := w.request("asha")
	w.accept(paid, "farid")
	w.clock.Advance(3 * time.Minute)
	if err := w.svc.CancelByRider("asha", paid); err != nil {
		t.Fatal(err)
	}
	if v := w.ride(paid); v.Payment != Paid || w.pay.charged[string(paid)] != 5000 {
		t.Fatalf("late cancel: %+v", v)
	}
	w.check()
}

func TestDriverBacksOut(t *testing.T) {
	w := newWorld(t, 10)
	w.cast()
	id := w.request("asha")
	w.accept(id, "farid")
	w.clock.Advance(90 * time.Second)
	if err := w.svc.CancelByDriver("farid", id); err != nil {
		t.Fatal(err)
	}
	if err := w.svc.CancelByDriver("farid", id); err != nil { // a retry
		t.Fatal(err)
	}
	// Farid is free and still the nearest, but this ride skips Farid.
	w.offeredTo(id, "meena")
	w.check()
	// The match deadline starts again from the cancel.
	w.clock.Advance(15 * time.Second)
	w.clock.Advance(15 * time.Second)
	w.clock.Advance(20 * time.Second) // 140 s after the request, 50 s after the cancel
	if w.ride(id).State != Matching {
		t.Fatal("deadline did not restart")
	}
}

func TestNoShow(t *testing.T) {
	w := newWorld(t, 10)
	w.cast()
	id := w.request("asha")
	w.accept(id, "farid")
	w.ping("farid", Point{2600, 2400})
	if err := w.svc.Arrive("farid", id); err != nil {
		t.Fatal(err)
	}
	w.clock.Advance(5 * time.Minute)
	if err := w.svc.CancelByDriver("farid", id); err != nil {
		t.Fatal(err)
	}
	if v := w.ride(id); v.State != Cancelled || w.pay.charged[string(id)] != 5000 || w.status("farid") != Available {
		t.Fatalf("no-show: %+v", v)
	}
	w.check()
}

func TestArriveTooFar(t *testing.T) {
	w := newWorld(t, 10)
	w.cast()
	id := w.request("asha")
	w.accept(id, "farid")
	if err := w.svc.Arrive("farid", id); !errors.Is(err, ErrTooFar) {
		t.Fatalf("arrive 1500 m away: %v", err)
	}
	if err := w.svc.StartTrip("farid", id); !errors.Is(err, ErrWrongState) {
		t.Fatalf("start before arrive: %v", err)
	}
}

func TestRequestIdempotentAndOneOpenRide(t *testing.T) {
	w := newWorld(t, 10)
	w.cast()
	q, _ := w.svc.Quote("asha", pickup, drop, Sedan)
	a, _ := w.svc.RequestRide(q.ID)
	b, err := w.svc.RequestRide(q.ID)
	if err != nil || a != b || w.note.count(OfferSent) != 1 {
		t.Fatalf("retry: %s %s %v, offers %d", a, b, err, w.note.count(OfferSent))
	}
	q2, _ := w.svc.Quote("asha", pickup, drop, Sedan)
	if _, err := w.svc.RequestRide(q2.ID); !errors.Is(err, ErrActiveRide) {
		t.Fatalf("second ride: %v", err)
	}
	q3, _ := w.svc.Quote("bina", pickup, drop, Sedan)
	w.clock.Advance(6 * time.Minute)
	if _, err := w.svc.RequestRide(q3.ID); !errors.Is(err, ErrQuoteExpired) {
		t.Fatalf("old quote: %v", err)
	}
}

func TestPaymentRetryChargesOnce(t *testing.T) {
	w := newWorld(t, 10)
	w.cast()
	id := w.request("asha")
	w.accept(id, "farid")
	w.ping("farid", pickup)
	w.svc.Arrive("farid", id)
	w.svc.StartTrip("farid", id)
	w.clock.Advance(10 * time.Minute)
	w.pay.fail = 1
	if _, err := w.svc.EndTrip("farid", id); err != nil {
		t.Fatal(err)
	}
	if v := w.ride(id); v.Payment != Due {
		t.Fatalf("after a failed charge: %+v", v)
	}
	w.svc.RetryPayments()
	w.svc.RetryPayments() // nothing is due now
	if v := w.ride(id); v.Payment != Paid || w.pay.calls != 2 || len(w.pay.charged) != 1 {
		t.Fatalf("after retry: %+v, calls %d", v, w.pay.calls)
	}
}

func TestPingOrderAndMeter(t *testing.T) {
	w := newWorld(t, 10)
	w.cast()
	id := w.request("asha")
	w.accept(id, "farid")
	w.ping("farid", pickup)
	w.svc.Arrive("farid", id)
	w.svc.StartTrip("farid", id)
	w.ping("farid", Point{2600, 3300}) // +1000 m
	old := w.sent["farid"].Add(-time.Second)
	w.svc.UpdateLocation(Ping{Driver: "farid", At: Point{9000, 9000}, SentAt: old}) // late: dropped
	w.ping("farid", Point{2600, 4300})                                              // +1000 m
	w.clock.Advance(4 * time.Minute)
	fare, _ := w.svc.EndTrip("farid", id)
	if fare.Distance != 2800 { // 2 km × ₹14
		t.Fatalf("meter: %+v", fare)
	}
}

func TestGoOffline(t *testing.T) {
	w := newWorld(t, 10)
	w.cast()
	id := w.request("asha")
	w.offeredTo(id, "farid")
	if err := w.svc.GoOffline("farid"); err != nil {
		t.Fatal(err)
	}
	w.offeredTo(id, "meena")
	w.accept(id, "meena")
	if err := w.svc.GoOffline("meena"); !errors.Is(err, ErrBusy) {
		t.Fatalf("offline on a ride: %v", err)
	}
	w.check()
}

func TestSweepStale(t *testing.T) {
	w := newWorld(t, 10)
	w.cast()
	w.clock.Advance(50 * time.Second)
	w.ping("meena", Point{3900, 3900})
	w.clock.Advance(20 * time.Second)
	w.svc.SweepStale() // 70 s since the others' last ping; 20 s for meena
	if w.status("farid") != Offline || w.status("meena") != Available {
		t.Fatal("sweep")
	}
	id := w.request("asha")
	w.offeredTo(id, "meena")
}
