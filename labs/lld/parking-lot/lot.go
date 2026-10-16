package parkinglot

import (
	"fmt"
	"time"
)

// NewLot wires a lot. exitWithin is how long a vehicle has to leave after it pays.
func NewLot(a Allocator, p Pricing, pay Payments, c Clock, exitWithin time.Duration) *Lot {
	return &Lot{
		alloc:      a,
		pricing:    p,
		payments:   pay,
		clock:      c,
		exitWithin: exitWithin,
		tickets:    make(map[TicketID]*Ticket),
		byPlate:    make(map[string]TicketID),
	}
}

// Enter gives v the nearest free spot that fits and opens a ticket.
func (l *Lot) Enter(v Vehicle) (Ticket, error) {
	if v.Plate == "" || !v.Type.valid() {
		return Ticket{}, ErrInvalid
	}
	l.mu.Lock()
	defer l.mu.Unlock()
	if _, inside := l.byPlate[v.Plate]; inside {
		return Ticket{}, ErrInside
	}
	spot, ok := l.alloc.Take(v.Type)
	if !ok {
		return Ticket{}, ErrFull
	}
	l.seq++
	t := &Ticket{
		ID:        TicketID(fmt.Sprintf("T%d", l.seq)),
		Vehicle:   v,
		Spot:      spot,
		EnteredAt: l.clock.Now(),
		State:     Active,
	}
	l.tickets[t.ID] = t
	l.byPlate[v.Plate] = t.ID
	return *t, nil
}

// Due returns what the ticket owes now. It changes nothing.
func (l *Lot) Due(id TicketID) (Money, error) {
	l.mu.Lock()
	defer l.mu.Unlock()
	t, err := l.open(id)
	if err != nil {
		return 0, err
	}
	return l.due(t, l.clock.Now()), nil
}

// Pay charges what the ticket owes now and returns the amount charged.
// The lock is held to claim the ticket and to record the result.
// The Charge call, which can take seconds, runs without the lock.
func (l *Lot) Pay(id TicketID) (Money, error) {
	// 1. Claim, under the lock.
	l.mu.Lock()
	t, err := l.open(id)
	if err == nil && t.State == Paying {
		err = ErrPaying
	}
	if err != nil {
		l.mu.Unlock()
		return 0, err
	}
	amount := l.due(t, l.clock.Now())
	if amount == 0 {
		l.mu.Unlock()
		return 0, nil
	}
	before := t.State
	t.State = Paying
	key := fmt.Sprintf("%s/%d", t.ID, t.Paid) // the same for a retry of this payment
	l.mu.Unlock()

	// 2. Charge, without the lock.
	err = l.payments.Charge(key, amount)

	// 3. Record the result, under the lock.
	l.mu.Lock()
	defer l.mu.Unlock()
	if err != nil {
		t.State = before
		return 0, err
	}
	t.Paid += amount
	t.PaidAt = l.clock.Now()
	t.State = Paid
	return amount, nil
}

// Exit closes the ticket and frees its spot when nothing is due.
// With ErrDue it returns the amount due, so the exit lane can ask for it.
func (l *Lot) Exit(id TicketID) (Money, error) {
	l.mu.Lock()
	defer l.mu.Unlock()
	t, err := l.open(id)
	if err != nil {
		return 0, err
	}
	if t.State == Paying {
		return 0, ErrPaying
	}
	if d := l.due(t, l.clock.Now()); d > 0 {
		return d, ErrDue
	}
	t.State = Closed
	l.alloc.Release(t.Spot)
	delete(l.byPlate, t.Vehicle.Plate)
	return 0, nil
}

// TicketFor finds the open ticket of a plate, for a driver who lost the ticket.
func (l *Lot) TicketFor(plate string) (TicketID, error) {
	l.mu.Lock()
	defer l.mu.Unlock()
	id, ok := l.byPlate[plate]
	if !ok {
		return "", ErrNoTicket
	}
	return id, nil
}

// Free returns free spots per floor and size. Display boards call it every second.
func (l *Lot) Free() []Count {
	l.mu.Lock()
	defer l.mu.Unlock()
	return l.alloc.Free()
}

// Ticket returns a copy of a ticket.
func (l *Lot) Ticket(id TicketID) (Ticket, bool) {
	l.mu.Lock()
	defer l.mu.Unlock()
	t, ok := l.tickets[id]
	if !ok {
		return Ticket{}, false
	}
	return *t, true
}

// open returns a ticket that has not exited. The caller holds the lock.
func (l *Lot) open(id TicketID) (*Ticket, error) {
	t, ok := l.tickets[id]
	if !ok {
		return nil, ErrNoTicket
	}
	if t.State == Closed {
		return nil, ErrClosed
	}
	return t, nil
}

// due is what t owes at now: the fee for the whole stay minus what was paid.
// For exitWithin after a payment, it is zero. The caller holds the lock.
func (l *Lot) due(t *Ticket, now time.Time) Money {
	if t.State == Paid && now.Sub(t.PaidAt) <= l.exitWithin {
		return 0
	}
	return max(0, l.pricing.Fee(t.Vehicle, t.EnteredAt, now)-t.Paid)
}
