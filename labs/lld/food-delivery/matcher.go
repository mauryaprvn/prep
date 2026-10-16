package fooddelivery

import (
	"sort"
	"time"
)

// JustInTime ranks couriers by the time they can pick the food up, then by
// how long they wait at the counter. The trip from the restaurant to the
// customer is the same for every courier, so the rank ignores it.
type JustInTime struct {
	Routes RouteEstimator
}

func (m JustInTime) Rank(pickup Point, readyAt, now time.Time, free []Candidate) []CourierID {
	type scored struct {
		id     CourierID
		pickUp time.Time     // max(arrival, readyAt)
		wait   time.Duration // the courier waits this long at the counter
	}
	all := make([]scored, 0, len(free))
	for _, c := range free {
		arrive := now.Add(m.Routes.TravelTime(c.At, pickup))
		pickUp := arrive
		if readyAt.After(arrive) {
			pickUp = readyAt // the courier waits for the food
		}
		all = append(all, scored{c.Courier, pickUp, pickUp.Sub(arrive)})
	}
	sort.Slice(all, func(i, j int) bool {
		a, b := all[i], all[j]
		if !a.pickUp.Equal(b.pickUp) {
			return a.pickUp.Before(b.pickUp) // Case 1 and Case 3: the earlier pickup wins
		}
		if a.wait != b.wait {
			return a.wait < b.wait // Case 2: on a tie, the shorter wait wins
		}
		return a.id < b.id
	})
	ids := make([]CourierID, len(all))
	for i, s := range all {
		ids[i] = s.id
	}
	return ids
}
