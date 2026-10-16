package moviebooking

import (
	"fmt"
	"sync"
	"testing"
	"time"
)

// The running example: show S1 of "Dune" on Saturday 10 October 2026 at 19:00,
// on a screen with rows A and B (Regular) and row C (Premium), 8 seats a row.
var (
	saturday = time.Date(2026, 10, 10, 19, 0, 0, 0, time.UTC)
	pricing  = TierPricing{Base: map[Tier]Money{Regular: 200 * Rupee, Premium: 350 * Rupee}, Weekend: 50 * Rupee}
)

func screen() []Seat {
	var seats []Seat
	for _, row := range "ABC" {
		tier := Regular
		if row == 'C' {
			tier = Premium
		}
		for n := 1; n <= 8; n++ {
			seats = append(seats, Seat{SeatID(fmt.Sprintf("%c%d", row, n)), tier})
		}
	}
	return seats
}

func newShow() *Show {
	info := ShowInfo{ID: "S1", Movie: "Dune", City: "Pune", Theater: "Cinema One", Screen: "Screen 1", Start: saturday}
	return NewShow(info, screen(), pricing)
}

// fakeClock starts at 18:00 on the show day.
type fakeClock struct {
	mu  sync.Mutex
	now time.Time
}

func newClock() *fakeClock { return &fakeClock{now: saturday.Add(-time.Hour)} }

func (c *fakeClock) Now() time.Time {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.now
}

func (c *fakeClock) add(d time.Duration) {
	c.mu.Lock()
	c.now = c.now.Add(d)
	c.mu.Unlock()
}

// fakePayments records each Charge. results gives the error for each call in order;
// during, if set, runs inside Charge, before it returns.
type fakePayments struct {
	mu      sync.Mutex
	keys    []string
	amounts []Money
	results []error
	during  func()
}

func (p *fakePayments) Charge(key string, amount Money) error {
	if p.during != nil {
		p.during()
	}
	p.mu.Lock()
	defer p.mu.Unlock()
	p.keys = append(p.keys, key)
	p.amounts = append(p.amounts, amount)
	if len(p.results) > 0 {
		err := p.results[0]
		p.results = p.results[1:]
		return err
	}
	return nil
}

func (p *fakePayments) calls() int {
	p.mu.Lock()
	defer p.mu.Unlock()
	return len(p.keys)
}

type fakeNotifier struct {
	mu   sync.Mutex
	sent []string
}

func (n *fakeNotifier) Notify(user UserID, event string, id BookingID) {
	n.mu.Lock()
	defer n.mu.Unlock()
	n.sent = append(n.sent, fmt.Sprintf("%s %s %s", user, event, id))
}

type world struct {
	show  *Show
	svc   *BookingService
	clock *fakeClock
	pay   *fakePayments
	note  *fakeNotifier
}

func newWorld() *world {
	w := &world{show: newShow(), clock: newClock(), pay: &fakePayments{}, note: &fakeNotifier{}}
	w.svc = NewBookingService(NewMemoryStore(w.show), w.pay, w.note, w.clock)
	return w
}

func (w *world) hold(t *testing.T, id BookingID, user UserID, seats ...SeatID) (Booking, error) {
	t.Helper()
	return w.svc.Hold(HoldRequest{Show: "S1", Booking: id, User: user, Seats: seats})
}

func (w *world) mustHold(t *testing.T, id BookingID, user UserID, seats ...SeatID) Booking {
	t.Helper()
	b, err := w.hold(t, id, user, seats...)
	if err != nil {
		t.Fatalf("hold %s %v: %v", id, seats, err)
	}
	return b
}

func (w *world) status(t *testing.T, seat SeatID) SeatStatus {
	t.Helper()
	m, err := w.svc.SeatMap("S1")
	if err != nil {
		t.Fatal(err)
	}
	return m[seat]
}
