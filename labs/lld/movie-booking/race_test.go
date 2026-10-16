package moviebooking

import (
	"errors"
	"fmt"
	"math/rand"
	"sync"
	"testing"
)

// 300 users ask for random seat pairs at once. No seat may end up in two bookings.
func TestConcurrentHolds(t *testing.T) {
	w := newWorld()
	seats := screen()
	var wg sync.WaitGroup
	var mu sync.Mutex
	won := map[SeatID]BookingID{}
	for i := 0; i < 300; i++ {
		wg.Add(1)
		go func(i int) {
			defer wg.Done()
			r := rand.New(rand.NewSource(int64(i)))
			a, b := r.Intn(len(seats)), r.Intn(len(seats))
			if a == b {
				b = (b + 1) % len(seats)
			}
			id := BookingID(fmt.Sprintf("u%d", i))
			bk, err := w.hold(t, id, UserID(id), seats[a].ID, seats[b].ID)
			if errors.Is(err, ErrTaken) {
				return
			}
			if err != nil {
				t.Error(err)
				return
			}
			mu.Lock()
			defer mu.Unlock()
			for _, s := range bk.Seats {
				if other, ok := won[s]; ok {
					t.Errorf("%s in %s and %s", s, other, id)
				}
				won[s] = id
			}
		}(i)
	}
	wg.Wait()
	m, _ := w.svc.SeatMap("S1")
	held := 0
	for _, s := range m {
		if s == SeatHeld {
			held++
		}
	}
	if held != len(won) {
		t.Fatalf("seat map shows %d held, bookings own %d", held, len(won))
	}
}

// 20 Pay calls for one booking at once give one charge.
func TestConcurrentPay(t *testing.T) {
	w := newWorld()
	w.mustHold(t, "alice-1", "alice", "B4", "B5")
	var wg sync.WaitGroup
	for i := 0; i < 20; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			if _, err := w.svc.Pay("S1", "alice-1"); err != nil && !errors.Is(err, ErrPaying) {
				t.Error(err)
			}
		}()
	}
	wg.Wait()
	if w.pay.calls() != 1 {
		t.Fatalf("charges = %d", w.pay.calls())
	}
}
