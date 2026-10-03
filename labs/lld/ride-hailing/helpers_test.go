package ridehailing

import (
	"errors"
	"fmt"
	"sync"
	"testing"
	"time"
)

// fakeRoutes drives at 10 m/s in a straight line. eta overrides the drive time
// from a driver position; trip overrides one pickup-to-drop route.
type fakeRoutes struct {
	eta  map[Point]time.Duration
	trip map[[2]Point]Route
	down bool
}

func (f *fakeRoutes) Estimate(from, to Point) (Route, error) {
	if f.down {
		return Route{}, errors.New("maps service down")
	}
	if r, ok := f.trip[[2]Point{from, to}]; ok {
		return r, nil
	}
	m := dist(from, to)
	if d, ok := f.eta[from]; ok {
		return Route{int(m), d}, nil
	}
	return Route{int(m), time.Duration(m / 10 * float64(time.Second))}, nil
}

// fakePay charges each key once, like a real provider. fail makes the next calls fail.
type fakePay struct {
	mu      sync.Mutex
	fail    int
	calls   int
	charged map[string]Money
}

func (p *fakePay) Charge(key string, _ RiderID, amount Money) error {
	p.mu.Lock()
	defer p.mu.Unlock()
	p.calls++
	if p.fail > 0 {
		p.fail--
		return errors.New("provider timeout")
	}
	if _, ok := p.charged[key]; !ok {
		p.charged[key] = amount
	}
	return nil
}

type fakeNotifier struct {
	mu     sync.Mutex
	events []Event
}

func (n *fakeNotifier) Notify(e Event) {
	n.mu.Lock()
	defer n.mu.Unlock()
	n.events = append(n.events, e)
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

var (
	start = time.Date(2026, 10, 2, 9, 0, 0, 0, time.UTC)
	grid  = Grid{Size: 1000}

	// The running example from the note.
	pickup = Point{2600, 2300}
	drop   = Point{9800, 5000}

	rates = RateCard{
		Sedan: {Base: 5000, PerKm: 1400, PerMin: 200, Minimum: 10000, CancelFee: 5000},
		Mini:  {Base: 3000, PerKm: 1000, PerMin: 150, Minimum: 7000, CancelFee: 4000},
	}
)

type world struct {
	t      *testing.T
	clock  *FakeClock
	routes *fakeRoutes
	pay    *fakePay
	note   *fakeNotifier
	surge  *SurgeTable
	index  *GridIndex
	svc    *RideService
	sent   map[DriverID]time.Time // device time of each driver's last ping
}

func newWorld(t *testing.T, k int) *world {
	w := &world{
		t:      t,
		clock:  NewFakeClock(start),
		routes: &fakeRoutes{eta: map[Point]time.Duration{}, trip: map[[2]Point]Route{}},
		pay:    &fakePay{charged: map[string]Money{}},
		note:   &fakeNotifier{},
		surge:  NewSurgeTable(grid),
		index:  NewGridIndex(grid, 5),
		sent:   map[DriverID]time.Time{},
	}
	w.routes.trip[[2]Point{pickup, drop}] = Route{Meters: 8200, Duration: 24 * time.Minute}
	w.svc = NewRideService(DefaultConfig(), Deps{
		Clock: w.clock, Index: w.index, Routes: w.routes, Pricer: rates, Surge: w.surge,
		Pay: w.pay, Notify: w.note,
		Matcher: NearestETA{Index: w.index, Routes: w.routes, K: k, Speed: 8},
	})
	return w
}

func (w *world) driver(id DriverID, v VehicleType, at Point, eta time.Duration) {
	w.t.Helper()
	w.routes.eta[at] = eta
	w.svc.AddDriver(id, v)
	if err := w.svc.GoOnline(id, at); err != nil {
		w.t.Fatal(err)
	}
}

// cast puts the note's drivers online. Kabir is busy, so it is not added here.
func (w *world) cast() {
	w.driver("ravi", Sedan, Point{2300, 2900}, 9*time.Minute)  // same cell, 671 m, across the river
	w.driver("meena", Sedan, Point{3900, 3900}, 7*time.Minute) // ring 1, 2062 m
	w.driver("farid", Sedan, Point{4100, 2300}, 4*time.Minute) // ring 2, 1500 m
	w.driver("dev", Mini, Point{2400, 2100}, 1*time.Minute)    // 283 m, but a Mini
}

func (w *world) ping(id DriverID, at Point) {
	w.t.Helper()
	w.sent[id] = w.sent[id].Add(time.Second)
	if w.sent[id].Before(w.clock.Now()) {
		w.sent[id] = w.clock.Now()
	}
	if err := w.svc.UpdateLocation(Ping{Driver: id, At: at, SentAt: w.sent[id]}); err != nil {
		w.t.Fatal(err)
	}
}

func (w *world) request(rider RiderID) RideID {
	w.t.Helper()
	q, err := w.svc.Quote(rider, pickup, drop, Sedan)
	if err != nil {
		w.t.Fatal(err)
	}
	id, err := w.svc.RequestRide(q.ID)
	if err != nil {
		w.t.Fatal(err)
	}
	return id
}

func (w *world) ride(id RideID) RideView {
	w.t.Helper()
	v, err := w.svc.Ride(id)
	if err != nil {
		w.t.Fatal(err)
	}
	return v
}

func (w *world) status(id DriverID) DriverStatus {
	w.t.Helper()
	st, _, err := w.svc.DriverStatus(id)
	if err != nil {
		w.t.Fatal(err)
	}
	return st
}

// offeredTo checks that the ride's open offer is for d and returns it.
func (w *world) offeredTo(id RideID, d DriverID) Offer {
	w.t.Helper()
	v := w.ride(id)
	if v.State != Matching || v.Offer.Driver != d {
		w.t.Fatalf("ride %s: state %v, offer to %q; want an offer to %q", id, v.State, v.Offer.Driver, d)
	}
	return v.Offer
}

func (w *world) accept(id RideID, d DriverID) {
	w.t.Helper()
	if err := w.svc.AcceptOffer(d, w.offeredTo(id, d).ID); err != nil {
		w.t.Fatal(err)
	}
}

func (w *world) check() {
	w.t.Helper()
	if err := w.svc.checkInvariants(); err != nil {
		w.t.Fatal(err)
	}
}

// checkInvariants checks the ownership rules from the note's summary.
func (s *RideService) checkInvariants() error {
	s.mu.Lock()
	defer s.mu.Unlock()
	held := map[DriverID]RideID{}
	hold := func(d DriverID, r RideID) error {
		if prev, ok := held[d]; ok {
			return fmt.Errorf("driver %s held by %s and %s", d, prev, r)
		}
		held[d] = r
		return nil
	}
	for _, r := range s.rides {
		switch r.State {
		case Matching:
			if r.offer != nil {
				d := s.drivers[r.offer.Driver]
				if d.Status != Offered || d.Ride != r.ID {
					return fmt.Errorf("ride %s offers %s, but the driver is %v on %q", r.ID, d.ID, d.Status, d.Ride)
				}
				if err := hold(d.ID, r.ID); err != nil {
					return err
				}
			}
		case Assigned, Arrived, OnTrip:
			d := s.drivers[r.Driver]
			if r.offer != nil || d.Status != OnRide || d.Ride != r.ID {
				return fmt.Errorf("ride %s assigned to %s, but the driver is %v on %q", r.ID, d.ID, d.Status, d.Ride)
			}
			if err := hold(d.ID, r.ID); err != nil {
				return err
			}
		default:
			if r.offer != nil {
				return fmt.Errorf("ride %s is %v with an open offer", r.ID, r.State)
			}
		}
		open := r.State == Matching || r.State == Assigned || r.State == Arrived || r.State == OnTrip
		if open != (s.riders[r.Rider].Active == r.ID) {
			return fmt.Errorf("ride %s is %v; rider's active ride is %q", r.ID, r.State, s.riders[r.Rider].Active)
		}
	}
	for _, d := range s.drivers {
		busy := d.Status == Offered || d.Status == OnRide
		if busy != (d.Ride != "") || (busy && held[d.ID] != d.Ride) {
			return fmt.Errorf("driver %s is %v on %q; rides hold %q", d.ID, d.Status, d.Ride, held[d.ID])
		}
	}
	return nil
}
