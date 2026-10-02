package elevator

import "math"

// Ineligible is the cost of a car that must not get the call.
const Ineligible = math.MaxInt

// CostFunc is called by Dispatcher; implemented by LOOKCost.
// It scores one car for one hall call. A lower cost is better.
type CostFunc interface {
	Cost(s Snapshot, call HallCall) int
}

// LOOKCost is the number of floors the car travels before it reaches the call,
// if it keeps its LOOK sweep.
type LOOKCost struct{}

func (LOOKCost) Cost(s Snapshot, call HallCall) int {
	if !s.InPool || s.Full {
		return Ineligible
	}
	p, c, d := s.Floor, call.Floor, s.Dir
	if d == None {
		return dist(p, c) // Case 1: idle
	}
	ahead := (c-p)*Floor(d) > 0 || (c == p && s.State == Stopped)
	if ahead && call.Dir == d {
		return dist(p, c) // Case 2: on the way, no turn
	}
	turn1 := s.Stops.far(p, d, c) // the last floor before the car turns
	if call.Dir != d {
		return dist(p, turn1) + dist(turn1, c) // Case 3: one turn
	}
	turn2 := s.Stops.far(turn1, -d, c)                          // the call is behind and the same way
	return dist(p, turn1) + dist(turn1, turn2) + dist(turn2, c) // Case 4: two turns
}

func dist(a, b Floor) int {
	if a > b {
		return int(a - b)
	}
	return int(b - a)
}
