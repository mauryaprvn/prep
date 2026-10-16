package parkinglot

import (
	"errors"
	"fmt"
	"sync"
	"testing"
	"time"
)

// bigLayout has 100 medium and 20 large spots over five floors.
func bigLayout() []Spot {
	var spots []Spot
	for f := 0; f < 5; f++ {
		for p := 0; p < 24; p++ {
			size := Medium
			if p >= 20 {
				size = Large
			}
			spots = append(spots, Spot{SpotID(fmt.Sprintf("F%d-%02d", f, p)), f, size, f*100 + p})
		}
	}
	return spots
}

// 300 cars race through many entrances for 120 spots that fit them.
func TestEntrancesNeverShareASpot(t *testing.T) {
	clock := &fakeClock{}
	clock.at("10:00")
	l := NewLot(NewNearestFit(bigLayout()), tariff, newPayments(), clock, 15*time.Minute)

	var mu sync.Mutex
	var tickets []Ticket
	full := 0
	var wg sync.WaitGroup
	for i := 0; i < 300; i++ {
		wg.Add(1)
		go func(i int) {
			defer wg.Done()
			tk, err := l.Enter(Vehicle{fmt.Sprintf("CAR%03d", i), Car})
			mu.Lock()
			defer mu.Unlock()
			switch {
			case err == nil:
				tickets = append(tickets, tk)
			case errors.Is(err, ErrFull):
				full++
			default:
				t.Error(err)
			}
		}(i)
	}
	wg.Wait()

	if len(tickets) != 120 || full != 180 {
		t.Fatalf("%d parked, %d turned away; want 120 and 180", len(tickets), full)
	}
	seen := make(map[SpotID]bool)
	for _, tk := range tickets {
		if seen[tk.Spot.ID] {
			t.Fatalf("spot %s given twice", tk.Spot.ID)
		}
		seen[tk.Spot.ID] = true
	}

	// Every car leaves inside the free minutes, from many exits at once.
	for _, tk := range tickets {
		wg.Add(1)
		go func(id TicketID) {
			defer wg.Done()
			if _, err := l.Exit(id); err != nil {
				t.Error(err)
			}
		}(tk.ID)
	}
	wg.Wait()
	total := 0
	for _, c := range l.Free() {
		total += c.Free
	}
	if total != 120 {
		t.Fatalf("%d spots free after every car left; want 120", total)
	}
}

// A double tap at the pay station and the phone app pay the same ticket at once.
func TestOneChargePerDue(t *testing.T) {
	l, clock, pay := newLot()
	tk := mustEnter(t, l, "KA01AB1234", Car)
	clock.at("12:50")

	var wg sync.WaitGroup
	for i := 0; i < 20; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			if _, err := l.Pay(tk.ID); err != nil && !errors.Is(err, ErrPaying) {
				t.Error(err)
			}
		}()
	}
	wg.Wait()
	if len(pay.keys) != 1 || pay.total() != 150*Rupee {
		t.Fatalf("Charge calls %v, total %d; want one call for ₹150", pay.keys, pay.total())
	}
	clock.add(5 * time.Minute)
	_, err := l.Exit(tk.ID)
	must(t, err)
}
