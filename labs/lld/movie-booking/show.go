package moviebooking

import (
	"sort"
	"sync"
	"time"
)

// Show is the aggregate root for the seats of one show. Every change to its
// seats and bookings goes through its methods, under its one lock.
// Show makes no calls to other systems, so no I/O runs under the lock.
type Show struct {
	mu       sync.Mutex
	Info     ShowInfo
	layout   map[SeatID]Seat
	holder   map[SeatID]*Booking // the last booking that took each seat; it may have expired
	bookings map[BookingID]*Booking
	pricing  Pricing
}

func NewShow(info ShowInfo, seats []Seat, pricing Pricing) *Show {
	s := &Show{
		Info:     info,
		layout:   make(map[SeatID]Seat, len(seats)),
		holder:   make(map[SeatID]*Booking),
		bookings: make(map[BookingID]*Booking),
		pricing:  pricing,
	}
	for _, seat := range seats {
		s.layout[seat.ID] = seat
	}
	return s
}

// Hold keeps all the requested seats for the booking, or none of them.
func (s *Show) Hold(id BookingID, user UserID, seats []SeatID, now time.Time) (Booking, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if b, ok := s.bookings[id]; ok { // Case 4: a retry of a hold that already succeeded
		return b.copy(), nil
	}
	if err := s.check(id, user, seats); err != nil {
		return Booking{}, err
	}
	var taken []SeatID
	for _, seat := range seats {
		if h := s.holder[seat]; h != nil && h.holds(now) {
			taken = append(taken, seat)
		}
	}
	if len(taken) > 0 { // Case 2: one seat is kept, so the show changes nothing
		return Booking{}, &TakenError{Seats: taken}
	}
	b := &Booking{ID: id, User: user, Show: s.Info.ID, State: Held, HeldUntil: now.Add(HoldFor)}
	for _, seat := range seats { // Case 1: every seat is free
		if old := s.holder[seat]; old != nil {
			s.expire(old, now) // Case 3: the seat was kept by a hold that ran out
		}
		s.holder[seat] = b
		b.Seats = append(b.Seats, seat)
		b.Amount += s.pricing.Price(s.Info, s.layout[seat]) // the price is frozen here
	}
	s.bookings[id] = b
	return b.copy(), nil
}

// check validates a hold request against the layout. It changes nothing.
func (s *Show) check(id BookingID, user UserID, seats []SeatID) error {
	if id == "" || user == "" || len(seats) == 0 || len(seats) > MaxSeats {
		return ErrInvalid
	}
	seen := make(map[SeatID]bool, len(seats))
	for _, seat := range seats {
		if _, ok := s.layout[seat]; !ok || seen[seat] {
			return ErrInvalid
		}
		seen[seat] = true
	}
	return nil
}

// expire moves a Held booking whose time ran out to Expired and frees its seats.
// It does nothing to a booking in any other state.
func (s *Show) expire(b *Booking, now time.Time) {
	if b.State == Held && !now.Before(b.HeldUntil) {
		b.State = Expired
		s.release(b)
	}
}

// release frees the seats that b still keeps.
func (s *Show) release(b *Booking) {
	for _, seat := range b.Seats {
		if s.holder[seat] == b {
			delete(s.holder, seat)
		}
	}
}

// StartPay claims a Held booking for one payment. claimed is false when the
// booking is already Confirmed: the caller is retrying a payment that succeeded.
func (s *Show) StartPay(id BookingID, now time.Time) (b Booking, claimed bool, err error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	bk, ok := s.bookings[id]
	if !ok {
		return Booking{}, false, ErrNoBooking
	}
	s.expire(bk, now)
	switch bk.State {
	case Held:
		bk.State = Paying
		return bk.copy(), true, nil
	case Paying:
		return bk.copy(), false, ErrPaying
	case Confirmed:
		return bk.copy(), false, nil
	case Expired:
		return bk.copy(), false, ErrExpired
	default:
		return bk.copy(), false, ErrCancelled
	}
}

// FinishPay records the result of the charge that StartPay claimed.
func (s *Show) FinishPay(id BookingID, chargeErr error, now time.Time) Booking {
	s.mu.Lock()
	defer s.mu.Unlock()
	b := s.bookings[id] // StartPay found it, and no call removes a booking
	if b.State != Paying {
		return b.copy()
	}
	if chargeErr == nil {
		b.State = Confirmed
		return b.copy()
	}
	if isDeclined(chargeErr) {
		b.Attempt++ // a new card needs a new key; an unknown result keeps the old key
	}
	b.State = Held
	s.expire(b, now) // the hold time can run out during the charge
	return b.copy()
}

// Cancel gives the seats of a Held booking back. A second Cancel changes nothing.
func (s *Show) Cancel(id BookingID, now time.Time) (Booking, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	b, ok := s.bookings[id]
	if !ok {
		return Booking{}, ErrNoBooking
	}
	s.expire(b, now)
	switch b.State {
	case Held:
		b.State = Cancelled
		s.release(b)
		return b.copy(), nil
	case Paying:
		return b.copy(), ErrPaying
	case Confirmed:
		return b.copy(), ErrConfirmed
	case Expired:
		return b.copy(), ErrExpired
	default:
		return b.copy(), nil // already cancelled
	}
}

// SeatMap returns the status of every seat at time now. It changes nothing:
// a hold that ran out shows as free before any call moves it to Expired.
func (s *Show) SeatMap(now time.Time) map[SeatID]SeatStatus {
	s.mu.Lock()
	defer s.mu.Unlock()
	m := make(map[SeatID]SeatStatus, len(s.layout))
	for id := range s.layout {
		m[id] = SeatFree
		if h := s.holder[id]; h != nil && h.holds(now) {
			m[id] = SeatHeld
			if h.State == Confirmed {
				m[id] = SeatBooked
			}
		}
	}
	return m
}

// Expire moves every Held booking whose time ran out to Expired, and returns
// them so the caller can tell the users. Correctness does not depend on it:
// Hold and SeatMap already treat such a hold as free.
func (s *Show) Expire(now time.Time) []Booking {
	s.mu.Lock()
	defer s.mu.Unlock()
	var out []Booking
	for _, b := range s.bookings {
		if b.State == Held && !now.Before(b.HeldUntil) {
			s.expire(b, now)
			out = append(out, b.copy())
		}
	}
	sort.Slice(out, func(i, j int) bool { return out[i].ID < out[j].ID })
	return out
}

// Get returns a copy of one booking.
func (s *Show) Get(id BookingID) (Booking, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	b, ok := s.bookings[id]
	if !ok {
		return Booking{}, ErrNoBooking
	}
	return b.copy(), nil
}
