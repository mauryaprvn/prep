package fooddelivery

import (
	"errors"
	"sync"
	"testing"
	"time"
)

var noon = time.Date(2026, 10, 10, 12, 0, 0, 0, time.UTC)

type fakeClock struct {
	mu  sync.Mutex
	now time.Time
}

func (c *fakeClock) Now() time.Time {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.now
}

func (c *fakeClock) Advance(d time.Duration) {
	c.mu.Lock()
	c.now = c.now.Add(d)
	c.mu.Unlock()
}

// fakeRoutes returns a fixed travel time from some courier positions, and a
// straight line at 5 m/s from any other point.
type fakeRoutes struct{ eta map[Point]time.Duration }

func (f fakeRoutes) TravelTime(from, to Point) time.Duration {
	if d, ok := f.eta[from]; ok {
		return d
	}
	return time.Duration(dist(from, to) / 5 * float64(time.Second))
}

// fakePay moves money once for each key, like a real provider. failCharge and
// failRefund make the next calls fail with no money moved.
type fakePay struct {
	mu                     sync.Mutex
	failCharge, failRefund int
	charged, refunded      map[string]Money
	chargeCalls            int
	refundCalls            int
}

func (p *fakePay) Charge(key string, _ CustomerID, amount Money) error {
	p.mu.Lock()
	defer p.mu.Unlock()
	p.chargeCalls++
	if p.failCharge > 0 {
		p.failCharge--
		return errors.New("card declined")
	}
	if _, ok := p.charged[key]; !ok {
		p.charged[key] = amount
	}
	return nil
}

func (p *fakePay) Refund(key string, amount Money) error {
	p.mu.Lock()
	defer p.mu.Unlock()
	p.refundCalls++
	if p.failRefund > 0 {
		p.failRefund--
		return errors.New("provider timeout")
	}
	if _, ok := p.refunded[key]; !ok {
		p.refunded[key] = amount
	}
	return nil
}

type fakeNotifier struct {
	mu     sync.Mutex
	events []Event
}

func (n *fakeNotifier) Notify(e Event) {
	n.mu.Lock()
	n.events = append(n.events, e)
	n.mu.Unlock()
}

func (n *fakeNotifier) count(k EventKind) int {
	n.mu.Lock()
	defer n.mu.Unlock()
	c := 0
	for _, e := range n.events {
		if e.Kind == k {
			c++
		}
	}
	return c
}

// The running example: Spice Route, Asha, and three couriers.
var (
	spiceAt = Point{3000, 3000}
	ashaAt  = Point{6000, 3000}
	raviAt  = Point{3400, 3000} //  3 min to Spice Route
	meenaAt = Point{5000, 5000} // 12 min
	faridAt = Point{6000, 6000} // 20 min
)

type world struct {
	t     *testing.T
	svc   *DeliveryService
	clock *fakeClock
	pay   *fakePay
	note  *fakeNotifier
}

func newWorld(t *testing.T) *world {
	clock := &fakeClock{now: noon}
	pay := &fakePay{charged: map[string]Money{}, refunded: map[string]Money{}}
	note := &fakeNotifier{}
	routes := fakeRoutes{eta: map[Point]time.Duration{
		raviAt: 3 * time.Minute, meenaAt: 12 * time.Minute, faridAt: 20 * time.Minute,
	}}
	cfg := Config{
		DeliveryFee:     4000,
		AcceptTimeout:   5 * time.Minute,
		CourierDeadline: 20 * time.Minute,
		MaxDistance:     5000,
	}
	svc := NewDeliveryService(cfg, Deps{Clock: clock, Pay: pay, Notify: note,
		Match: JustInTime{Routes: routes}, Refund: StandardRefund{}})
	svc.AddRestaurant("spice", spiceAt,
		MenuItem{ID: "paneer", Name: "Paneer Tikka", Price: 18000, Available: true},
		MenuItem{ID: "naan", Name: "Butter Naan", Price: 4000, Available: true})
	svc.AddRestaurant("burger", Point{1000, 1000},
		MenuItem{ID: "burger", Name: "Veg Burger", Price: 15000, Available: true})
	svc.AddCustomer("asha", ashaAt)
	return &world{t: t, svc: svc, clock: clock, pay: pay, note: note}
}

// couriers puts Ravi, Meena and Farid online.
func (w *world) couriers() {
	for id, at := range map[CourierID]Point{"ravi": raviAt, "meena": meenaAt, "farid": faridAt} {
		w.svc.AddCourier(id)
		w.must(w.svc.GoOnline(id, at))
	}
}

// fillCart adds 2 Paneer Tikka and 2 Butter Naan: ₹440 of items.
func (w *world) fillCart() {
	w.must(w.svc.AddToCart("asha", "spice", "paneer", 2))
	w.must(w.svc.AddToCart("asha", "spice", "naan", 2))
}

// placed returns a paid order that waits for Spice Route.
func (w *world) placed() OrderID {
	w.fillCart()
	id, err := w.svc.Checkout("asha", "key-1")
	w.must(err)
	return id
}

// accepted returns an order that Spice Route accepted with a 15-minute prep time.
func (w *world) accepted() OrderID {
	id := w.placed()
	w.must(w.svc.Accept("spice", id, 15*time.Minute))
	return id
}

func (w *world) order(id OrderID) OrderView {
	v, err := w.svc.Order(id)
	w.must(err)
	return v
}

func (w *world) status(id CourierID) CourierStatus {
	st, _, err := w.svc.CourierStatus(id)
	w.must(err)
	return st
}

func (w *world) must(err error) {
	w.t.Helper()
	if err != nil {
		w.t.Fatal(err)
	}
}

// check verifies the links between couriers and orders under the lock.
func (w *world) check() {
	w.t.Helper()
	s := w.svc
	s.mu.Lock()
	defer s.mu.Unlock()
	for _, c := range s.couriers {
		switch c.Status {
		case Assigned, Delivering:
			o := s.orders[c.Order]
			if o == nil || o.Courier != c.ID {
				w.t.Fatalf("courier %s holds %q, which does not point back", c.ID, c.Order)
			}
			if c.Status == Assigned && o.State != Preparing && o.State != Ready {
				w.t.Fatalf("courier %s Assigned to %s in state %v", c.ID, o.ID, o.State)
			}
			if c.Status == Delivering && o.State != PickedUp {
				w.t.Fatalf("courier %s Delivering %s in state %v", c.ID, o.ID, o.State)
			}
		default:
			if c.Order != "" {
				w.t.Fatalf("free courier %s still holds %s", c.ID, c.Order)
			}
		}
	}
	held := map[CourierID]OrderID{}
	for _, o := range s.orders {
		active := o.State == Preparing || o.State == Ready || o.State == PickedUp
		if !active || o.Courier == "" {
			continue
		}
		if prev, ok := held[o.Courier]; ok {
			w.t.Fatalf("courier %s holds %s and %s", o.Courier, prev, o.ID)
		}
		held[o.Courier] = o.ID
		if c := s.couriers[o.Courier]; c.Order != o.ID {
			w.t.Fatalf("order %s points at %s, which holds %q", o.ID, c.ID, c.Order)
		}
	}
	w.pay.mu.Lock()
	defer w.pay.mu.Unlock()
	for key, amount := range w.pay.refunded {
		o := s.orders[OrderID(key[len("refund-"):])]
		if o.State != Cancelled || amount != o.Refund || amount > o.Bill.Total {
			w.t.Fatalf("refund %s of %d for %+v", key, amount, o)
		}
	}
}
