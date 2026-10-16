package fooddelivery

import (
	"fmt"
	"math/rand"
	"sync"
	"testing"
	"time"
)

// Accept and a customer cancel race for one order. Either order of the two
// calls must end Cancelled, with the refund of the state that the cancel saw.
func TestAcceptCancelRace(t *testing.T) {
	for i := 0; i < 200; i++ {
		w := newWorld(t)
		w.couriers()
		id := w.placed()
		var wg sync.WaitGroup
		wg.Add(2)
		go func() { defer wg.Done(); w.svc.Accept("spice", id, 15*time.Minute) }()
		go func() { defer wg.Done(); w.svc.CancelByCustomer("asha", id) }()
		wg.Wait()
		w.check()
		v := w.order(id)
		if v.State != Cancelled || (v.Refund != 48000 && v.Refund != 4000) {
			t.Fatalf("run %d: %+v", i, v)
		}
		for _, c := range []CourierID{"ravi", "meena", "farid"} {
			if w.status(c) != Available {
				t.Fatalf("run %d: %s is %v", i, c, w.status(c))
			}
		}
	}
}

// PickUp and a customer cancel race for one Ready order. Exactly one wins.
func TestPickUpCancelRace(t *testing.T) {
	for i := 0; i < 200; i++ {
		w := newWorld(t)
		w.couriers()
		id := w.accepted()
		w.must(w.svc.MarkReady("spice", id))
		var pickErr, cancelErr error
		var wg sync.WaitGroup
		wg.Add(2)
		go func() { defer wg.Done(); pickErr = w.svc.PickUp("meena", id) }()
		go func() { defer wg.Done(); cancelErr = w.svc.CancelByCustomer("asha", id) }()
		wg.Wait()
		w.check()
		v := w.order(id)
		switch {
		case pickErr == nil && cancelErr == ErrWrongState && v.State == PickedUp:
		case cancelErr == nil && pickErr == ErrWrongState && v.State == Cancelled && v.Refund == 4000:
		default:
			t.Fatalf("run %d: pickup %v, cancel %v, %+v", i, pickErr, cancelErr, v)
		}
	}
}

// Ten retries of one checkout at the same time make one order and one charge.
func TestConcurrentCheckoutRetries(t *testing.T) {
	w := newWorld(t)
	w.fillCart()
	ids := make([]OrderID, 10)
	var wg sync.WaitGroup
	for i := range ids {
		wg.Add(1)
		go func(i int) { defer wg.Done(); ids[i], _ = w.svc.Checkout("asha", "key-1") }(i)
	}
	wg.Wait()
	for _, id := range ids {
		if id != "order-1" {
			t.Fatalf("ids %v", ids)
		}
	}
	if len(w.svc.orders) != 1 || w.pay.chargeCalls != 1 {
		t.Fatalf("%d orders, %d charges", len(w.svc.orders), w.pay.chargeCalls)
	}
}

// Many customers, restaurants and couriers act at once. No courier may ever
// hold two orders, and no order may be refunded two times.
func TestNoCourierHoldsTwoOrders(t *testing.T) {
	w := newWorld(t)
	rng := rand.New(rand.NewSource(1))
	var couriers []CourierID
	for i := 0; i < 8; i++ {
		id := CourierID(fmt.Sprintf("c%d", i))
		couriers = append(couriers, id)
		w.svc.AddCourier(id)
		w.must(w.svc.GoOnline(id, Point{2000 + rng.Intn(3000), 2000 + rng.Intn(3000)}))
	}
	orders := make([]OrderID, 40)
	for i := range orders {
		cid := CustomerID(fmt.Sprintf("u%02d", i))
		w.svc.AddCustomer(cid, ashaAt)
		w.must(w.svc.AddToCart(cid, "spice", "paneer", 1))
		id, err := w.svc.Checkout(cid, string(cid))
		w.must(err)
		orders[i] = id
	}

	var wg sync.WaitGroup
	for i, id := range orders {
		wg.Add(1)
		go func(i int, id OrderID) {
			defer wg.Done()
			r := rand.New(rand.NewSource(int64(i)))
			cid := CustomerID(fmt.Sprintf("u%02d", i))
			w.svc.Accept("spice", id, time.Duration(r.Intn(20))*time.Minute)
			if r.Intn(4) == 0 {
				w.svc.CancelByCustomer(cid, id)
			}
			if r.Intn(8) == 0 {
				w.svc.Reject("spice", id)
			}
			w.svc.MarkReady("spice", id)
		}(i, id)
	}
	for n, c := range couriers {
		wg.Add(1)
		go func(n int, c CourierID) {
			defer wg.Done()
			r := rand.New(rand.NewSource(int64(100 + n)))
			for k := 0; k < 200; k++ {
				_, o, _ := w.svc.CourierStatus(c)
				if o == "" {
					continue
				}
				switch r.Intn(3) {
				case 0:
					w.svc.Decline(c, o)
				default:
					w.svc.PickUp(c, o)
					w.svc.Deliver(c, o)
				}
			}
		}(n, c)
	}
	stop := make(chan struct{})
	done := make(chan struct{})
	go func() {
		defer close(done)
		for {
			select {
			case <-stop:
				return
			default:
				w.svc.Sweep()
			}
		}
	}()
	wg.Wait()
	close(stop)
	<-done
	w.check()
	n := map[OrderState]int{}
	for _, id := range orders {
		n[w.order(id).State]++
	}
	if n[Delivered] == 0 || n[Cancelled] == 0 {
		t.Fatalf("the run did not reach both end states: %v", n)
	}
}
