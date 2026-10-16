package parkinglot

import (
	"errors"
	"sync"
	"testing"
	"time"
)

// layout is the running example: two floors with four spots each.
// Rank is floor × 100 + position, so every ground-floor spot is nearer.
func layout() []Spot {
	return []Spot{
		{"F0-1", 0, Small, 1}, {"F0-2", 0, Medium, 2}, {"F0-3", 0, Medium, 3}, {"F0-4", 0, Large, 4},
		{"F1-1", 1, Small, 101}, {"F1-2", 1, Medium, 102}, {"F1-3", 1, Medium, 103}, {"F1-4", 1, Large, 104},
	}
}

func spot(id SpotID) Spot {
	for _, s := range layout() {
		if s.ID == id {
			return s
		}
	}
	panic("no spot " + id)
}

var tariff = Tariff{
	FreeFor:  15 * time.Minute,
	PerHour:  map[VehicleType]Money{Motorcycle: 20 * Rupee, Car: 50 * Rupee, Truck: 100 * Rupee},
	DailyCap: map[VehicleType]Money{Motorcycle: 100 * Rupee, Car: 300 * Rupee, Truck: 600 * Rupee},
}

// fakeClock is set by the test. The day is fixed; at("13:05") moves the time.
type fakeClock struct {
	mu  sync.Mutex
	now time.Time
}

func (c *fakeClock) Now() time.Time {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.now
}

func (c *fakeClock) at(hhmm string) {
	t, err := time.Parse("2006-01-02 15:04", "2026-10-03 "+hhmm)
	if err != nil {
		panic(err)
	}
	c.mu.Lock()
	c.now = t
	c.mu.Unlock()
}

func (c *fakeClock) add(d time.Duration) {
	c.mu.Lock()
	c.now = c.now.Add(d)
	c.mu.Unlock()
}

var errDeclined = errors.New("card declined")

// fakePayments records every Charge. A key that already succeeded is not charged again.
type fakePayments struct {
	mu      sync.Mutex
	keys    []string
	charged map[string]Money
	decline bool
	hold    chan struct{} // when set, Charge waits until it is closed
	started chan struct{} // when set, Charge signals here before it waits
}

func newPayments() *fakePayments { return &fakePayments{charged: make(map[string]Money)} }

func (p *fakePayments) Charge(key string, amount Money) error {
	if p.started != nil {
		p.started <- struct{}{}
	}
	if p.hold != nil {
		<-p.hold
	}
	p.mu.Lock()
	defer p.mu.Unlock()
	p.keys = append(p.keys, key)
	if p.decline {
		return errDeclined
	}
	if _, done := p.charged[key]; !done {
		p.charged[key] = amount
	}
	return nil
}

func (p *fakePayments) total() Money {
	p.mu.Lock()
	defer p.mu.Unlock()
	var sum Money
	for _, m := range p.charged {
		sum += m
	}
	return sum
}

func newLot() (*Lot, *fakeClock, *fakePayments) {
	clock := &fakeClock{}
	clock.at("10:00")
	pay := newPayments()
	return NewLot(NewNearestFit(layout()), tariff, pay, clock, 15*time.Minute), clock, pay
}

func freeOf(l *Lot, floor int, size SpotSize) int {
	for _, c := range l.Free() {
		if c.Floor == floor && c.Size == size {
			return c.Free
		}
	}
	return -1
}

func must(t *testing.T, err error) {
	t.Helper()
	if err != nil {
		t.Fatal(err)
	}
}

func mustEnter(t *testing.T, l *Lot, plate string, v VehicleType) Ticket {
	t.Helper()
	tk, err := l.Enter(Vehicle{plate, v})
	must(t, err)
	return tk
}
