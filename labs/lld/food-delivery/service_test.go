package fooddelivery

import (
	"errors"
	"testing"
	"time"
)

func TestCartHoldsOneRestaurant(t *testing.T) {
	w := newWorld(t)
	w.fillCart()
	err := w.svc.AddToCart("asha", "burger", "burger", 1)
	if !errors.Is(err, ErrOtherRestaurant) {
		t.Fatalf("got %v", err)
	}
	w.must(w.svc.ClearCart("asha"))
	w.must(w.svc.AddToCart("asha", "burger", "burger", 1))
}

func TestCheckoutFreezesPrices(t *testing.T) {
	w := newWorld(t)
	id := w.placed()
	w.must(w.svc.SetItem("spice", MenuItem{ID: "paneer", Name: "Paneer Tikka", Price: 20000, Available: true}))

	v := w.order(id)
	if v.Bill != (Bill{Items: 44000, DeliveryFee: 4000, Total: 48000}) {
		t.Fatalf("bill %+v", v.Bill)
	}
	if v.Lines[1].Item != "paneer" || v.Lines[1].Price != 18000 {
		t.Fatalf("lines %+v", v.Lines)
	}
	if v.State != Placed || w.pay.charged["order-1"] != 48000 {
		t.Fatalf("%+v, charged %v", v, w.pay.charged)
	}
	if w.note.count(OrderPlaced) != 1 {
		t.Fatal("restaurant not told")
	}
}

func TestCheckoutRetryChargesOnce(t *testing.T) {
	w := newWorld(t)
	w.fillCart()
	a, err := w.svc.Checkout("asha", "key-1")
	w.must(err)
	b, err := w.svc.Checkout("asha", "key-1")
	w.must(err)
	if a != b || w.pay.chargeCalls != 1 || len(w.svc.orders) != 1 {
		t.Fatalf("%s %s, %d charges", a, b, w.pay.chargeCalls)
	}
}

func TestFailedChargeKeepsCart(t *testing.T) {
	w := newWorld(t)
	w.fillCart()
	w.pay.failCharge = 1
	id, err := w.svc.Checkout("asha", "key-1")
	if !errors.Is(err, ErrPaymentFailed) {
		t.Fatalf("got %v", err)
	}
	if v := w.order(id); v.State != Cancelled || v.CancelledBy != BySystem || v.Refund != 0 {
		t.Fatalf("%+v", v)
	}
	if w.note.count(OrderPlaced) != 0 {
		t.Fatal("restaurant saw an unpaid order")
	}
	if _, err := w.svc.Checkout("asha", "key-2"); err != nil {
		t.Fatalf("the cart should still be there: %v", err)
	}
}

func TestClosedOrUnavailable(t *testing.T) {
	w := newWorld(t)
	w.fillCart()
	w.must(w.svc.SetItem("spice", MenuItem{ID: "naan", Name: "Butter Naan", Price: 4000}))
	if _, err := w.svc.Checkout("asha", "key-1"); !errors.Is(err, ErrUnavailable) {
		t.Fatalf("got %v", err)
	}
	w.must(w.svc.SetOpen("spice", false))
	if _, err := w.svc.Checkout("asha", "key-2"); !errors.Is(err, ErrClosed) {
		t.Fatalf("got %v", err)
	}
}

func TestAcceptAssignsJustInTimeCourier(t *testing.T) {
	w := newWorld(t)
	w.couriers()
	id := w.accepted()
	v := w.order(id)
	if v.State != Preparing || !v.ReadyAt.Equal(noon.Add(15*time.Minute)) {
		t.Fatalf("%+v", v)
	}
	// Ravi and Meena both pick up at 12:15. Meena waits 3 min, Ravi 12 min.
	if v.Courier != "meena" || w.status("meena") != Assigned || w.status("ravi") != Available {
		t.Fatalf("courier %s", v.Courier)
	}
	w.check()
}

func TestDeclineSkipsCourier(t *testing.T) {
	w := newWorld(t)
	w.couriers()
	id := w.accepted()
	w.must(w.svc.Decline("meena", id))
	if v := w.order(id); v.Courier != "ravi" {
		t.Fatalf("courier %s", v.Courier)
	}
	w.must(w.svc.Decline("meena", id)) // a retry
	w.must(w.svc.Decline("ravi", id))
	w.must(w.svc.Decline("farid", id))
	w.svc.Sweep()
	if v := w.order(id); v.Courier != "" {
		t.Fatalf("a courier who declined got the order again: %s", v.Courier)
	}
	w.check()
}

func TestRestaurantTimeout(t *testing.T) {
	w := newWorld(t)
	id := w.placed()
	w.clock.Advance(4 * time.Minute)
	w.svc.Sweep()
	if w.order(id).State != Placed {
		t.Fatal("cancelled too early")
	}
	w.clock.Advance(time.Minute)
	w.svc.Sweep()
	v := w.order(id)
	if v.State != Cancelled || v.CancelledBy != BySystem || w.pay.refunded["refund-order-1"] != 48000 {
		t.Fatalf("%+v, refunded %v", v, w.pay.refunded)
	}
	if err := w.svc.Accept("spice", id, 15*time.Minute); !errors.Is(err, ErrWrongState) {
		t.Fatalf("late accept: %v", err)
	}
}

func TestCustomerCancelRefunds(t *testing.T) {
	w := newWorld(t)
	w.couriers()
	id := w.placed()
	w.must(w.svc.CancelByCustomer("asha", id))
	if v := w.order(id); v.Refund != 48000 {
		t.Fatalf("cancel while Placed: %+v", v)
	}

	w2 := newWorld(t)
	w2.couriers()
	id = w2.accepted()
	w2.must(w2.svc.CancelByCustomer("asha", id))
	w2.must(w2.svc.CancelByCustomer("asha", id)) // a retry
	if v := w2.order(id); v.Refund != 4000 || w2.pay.refundCalls != 1 {
		t.Fatalf("cancel while Preparing: %+v, %d refunds", v, w2.pay.refundCalls)
	}
	if w2.status("meena") != Available {
		t.Fatal("courier still held")
	}
	if err := w2.svc.PickUp("meena", id); !errors.Is(err, ErrWrongState) {
		t.Fatalf("pickup after cancel: %v", err)
	}
	w2.check()
}

func TestRestaurantRejectRefundsAll(t *testing.T) {
	w := newWorld(t)
	w.couriers()
	id := w.accepted()
	w.must(w.svc.Reject("spice", id))
	v := w.order(id)
	if v.CancelledBy != ByRestaurant || v.Refund != 48000 || w.status("meena") != Available {
		t.Fatalf("%+v", v)
	}
}

func TestPickUpAndDeliver(t *testing.T) {
	w := newWorld(t)
	w.couriers()
	id := w.accepted()
	if err := w.svc.PickUp("meena", id); !errors.Is(err, ErrNotReady) {
		t.Fatalf("got %v", err)
	}
	if err := w.svc.PickUp("ravi", id); !errors.Is(err, ErrNotFound) {
		t.Fatalf("wrong courier: %v", err)
	}
	w.clock.Advance(15 * time.Minute)
	w.must(w.svc.MarkReady("spice", id))
	w.must(w.svc.PickUp("meena", id))
	w.must(w.svc.PickUp("meena", id)) // a retry
	if w.status("meena") != Delivering {
		t.Fatal("not Delivering")
	}
	if err := w.svc.CancelByCustomer("asha", id); !errors.Is(err, ErrWrongState) {
		t.Fatalf("cancel after pickup: %v", err)
	}
	if err := w.svc.Decline("meena", id); !errors.Is(err, ErrWrongState) {
		t.Fatalf("decline after pickup: %v", err)
	}
	w.must(w.svc.Deliver("meena", id))
	w.must(w.svc.Deliver("meena", id)) // a retry
	if w.order(id).State != Delivered || w.status("meena") != Available {
		t.Fatal("not delivered")
	}
	if w.note.count(OrderDelivered) != 1 {
		t.Fatal("customer told more than once")
	}
	w.check()
}

func TestReadyFoodGetsNearestCourier(t *testing.T) {
	w := newWorld(t)
	id := w.accepted() // no courier online
	w.clock.Advance(15 * time.Minute)
	w.must(w.svc.MarkReady("spice", id))
	w.couriers()
	w.svc.Sweep()
	// The food waits now, so the courier who arrives first wins.
	if v := w.order(id); v.Courier != "ravi" {
		t.Fatalf("courier %s", v.Courier)
	}
}

func TestNoCourierDeadline(t *testing.T) {
	w := newWorld(t)
	id := w.accepted()
	w.clock.Advance(15 * time.Minute)
	w.must(w.svc.MarkReady("spice", id))
	w.clock.Advance(20 * time.Minute)
	w.svc.Sweep()
	v := w.order(id)
	if v.State != Cancelled || v.CancelledBy != BySystem || v.Refund != 48000 {
		t.Fatalf("%+v", v)
	}
}

func TestRefundRetry(t *testing.T) {
	w := newWorld(t)
	id := w.placed()
	w.pay.failRefund = 1
	w.must(w.svc.CancelByCustomer("asha", id))
	if len(w.pay.refunded) != 0 {
		t.Fatal("refund should have failed")
	}
	w.svc.Sweep()
	w.svc.Sweep()
	if w.pay.refunded["refund-order-1"] != 48000 || w.pay.refundCalls != 2 {
		t.Fatalf("refunded %v in %d calls", w.pay.refunded, w.pay.refundCalls)
	}
}

func TestCourierOffline(t *testing.T) {
	w := newWorld(t)
	w.couriers()
	w.accepted()
	if err := w.svc.GoOffline("meena"); !errors.Is(err, ErrBusy) {
		t.Fatalf("got %v", err)
	}
	w.must(w.svc.GoOffline("ravi"))
	if err := w.svc.UpdateLocation("ravi", raviAt); !errors.Is(err, ErrWrongState) {
		t.Fatalf("got %v", err)
	}
}
