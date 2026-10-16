package moviebooking

import (
	"fmt"
	"testing"
)

// BenchmarkHoldTaken measures one refused 2-seat hold: the common call on a busy show.
func BenchmarkHoldTaken(b *testing.B) {
	w := newWorld()
	if _, err := w.show.Hold("alice-1", "alice", []SeatID{"B4", "B5"}, w.clock.Now()); err != nil {
		b.Fatal(err)
	}
	now := w.clock.Now()
	for i := 0; i < b.N; i++ {
		w.show.Hold(BookingID(fmt.Sprint(i)), "bob", []SeatID{"B5", "B6"}, now)
	}
}
