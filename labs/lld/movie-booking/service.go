package moviebooking

import (
	"errors"
	"fmt"
	"sort"
	"sync"
)

// BookingService is the entry point. It finds the show, reads the clock,
// and makes the calls to other systems outside the show lock.
type BookingService struct {
	shows    ShowStore
	payments Payments
	notifier Notifier
	clock    Clock
}

func NewBookingService(shows ShowStore, payments Payments, notifier Notifier, clock Clock) *BookingService {
	return &BookingService{shows: shows, payments: payments, notifier: notifier, clock: clock}
}

func (s *BookingService) Shows(movie, city string) []ShowInfo { return s.shows.Find(movie, city) }

func (s *BookingService) SeatMap(id ShowID) (map[SeatID]SeatStatus, error) {
	show, err := s.shows.Get(id)
	if err != nil {
		return nil, err
	}
	return show.SeatMap(s.clock.Now()), nil
}

func (s *BookingService) Hold(req HoldRequest) (Booking, error) {
	show, err := s.shows.Get(req.Show)
	if err != nil {
		return Booking{}, err
	}
	return show.Hold(req.Booking, req.User, req.Seats, s.clock.Now())
}

// Pay charges a Held booking and confirms it. The show lock is held to claim
// the booking and to record the result, never during Charge.
func (s *BookingService) Pay(showID ShowID, id BookingID) (Booking, error) {
	show, err := s.shows.Get(showID)
	if err != nil {
		return Booking{}, err
	}
	// 1. Claim, under the show lock.
	b, claimed, err := show.StartPay(id, s.clock.Now())
	if err != nil || !claimed {
		return b, err // a retry after success returns the Confirmed booking
	}
	// 2. Charge, without a lock. The key is the same for a retry of this attempt.
	key := fmt.Sprintf("%s/%d", b.ID, b.Attempt)
	chargeErr := s.payments.Charge(key, b.Amount)
	// 3. Record the result, under the show lock.
	b = show.FinishPay(id, chargeErr, s.clock.Now())
	if chargeErr != nil {
		return b, chargeErr
	}
	s.notifier.Notify(b.User, "booking confirmed", b.ID)
	return b, nil
}

func (s *BookingService) Cancel(showID ShowID, id BookingID) (Booking, error) {
	show, err := s.shows.Get(showID)
	if err != nil {
		return Booking{}, err
	}
	return show.Cancel(id, s.clock.Now())
}

func isDeclined(err error) bool { return errors.Is(err, ErrDeclined) }

// MemoryStore keeps shows in memory.
type MemoryStore struct {
	mu    sync.RWMutex
	shows map[ShowID]*Show
}

func NewMemoryStore(shows ...*Show) *MemoryStore {
	m := &MemoryStore{shows: make(map[ShowID]*Show)}
	for _, s := range shows {
		m.shows[s.Info.ID] = s
	}
	return m
}

func (m *MemoryStore) Get(id ShowID) (*Show, error) {
	m.mu.RLock()
	defer m.mu.RUnlock()
	s, ok := m.shows[id]
	if !ok {
		return nil, ErrNoShow
	}
	return s, nil
}

// Find returns the shows of a movie in a city, earliest first.
func (m *MemoryStore) Find(movie, city string) []ShowInfo {
	m.mu.RLock()
	defer m.mu.RUnlock()
	var out []ShowInfo
	for _, s := range m.shows {
		if s.Info.Movie == movie && s.Info.City == city {
			out = append(out, s.Info)
		}
	}
	sort.Slice(out, func(i, j int) bool { return out[i].Start.Before(out[j].Start) })
	return out
}
