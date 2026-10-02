package elevator

// Stops is one car's table of every floor in the building: s[f] is floor f.
// Its length is cfg.Floors and never changes. It is not a list of calls.
// A call sets a bit in the entry of its floor; s[f] == 0 means no stop at f.
//
//   - Each entry is a bit set of StopCar, StopUp and StopDown. One floor can
//     hold StopUp and StopDown at the same time: two passengers, two hall buttons.
//   - The dispatcher gives a hall call to the car with the lowest predicted cost.
//     It can give a Down call to a car that goes Up.
//   - Assignment only sets the bit here (stops[f] |= st). The car does not stop at once.
//   - At each floor, ShouldStop checks the bits against the car's direction:
//     a car call stops the car, a hall call the same way stops the car,
//     and a hall call the other way waits while stops lie ahead.
//   - When the door opens, Serve clears only the bits that this stop satisfies.
//     A Down call stays set if the car opened its door on the way Up.
//
// Example: a car goes Up from 2, has a stop at 8, and gets a Down call at 5.
// It passes 5, stops at 8, turns Down, then stops at 5.
type Stops []Stop

// ahead reports whether any stop lies past floor f in direction d.
// d is +1 or -1, so it is also the loop step. None would loop forever.
func (s Stops) ahead(f Floor, d Direction) bool {
	if d == None {
		return false
	}
	for g := f + Floor(d); g >= 0 && int(g) < len(s); g += Floor(d) {
		if s[g] != 0 {
			return true
		}
	}
	return false
}

// ShouldStop reports whether a car that reaches floor f in direction d opens its door there.
func (s Stops) ShouldStop(f Floor, d Direction) bool {
	here := s[f]
	// Car going Up: StopCar|hallStop(Up) = 0b001|0b010 = 0b011.
	// The AND is non-zero if the car bit or the same-way bit is set.
	if here&(StopCar|hallStop(d)) != 0 {
		return true // Rule 1: a car call, or a hall call the same way
	}
	// Rule 2: hallStop(-d) is the opposite-way bit (StopDown for a car going Up).
	// Stop for it only when no stop lies ahead, because the car turns here.
	return here&hallStop(-d) != 0 && !s.ahead(f, d)
}

// Next returns the direction to leave floor f. d is the direction the car had.
func (s Stops) Next(f Floor, d Direction) Direction {
	if s.ahead(f, d) {
		return d // Rule 3: keep the direction while stops lie ahead
	}
	if s.ahead(f, -d) {
		return -d // Rule 4: turn when nothing lies ahead
	}
	if d == None { // an idle car goes toward the nearest stop
		for k := Floor(1); k < Floor(len(s)); k++ {
			if up := f + k; int(up) < len(s) && s[up] != 0 {
				return Up
			}
			if down := f - k; down >= 0 && s[down] != 0 {
				return Down
			}
		}
	}
	return None
}

// Serve clears the stops that an open door at f satisfies.
// It returns the direction the car shows on the hall lantern.
// x &^= b clears the bits of b in x (AND NOT).
func (s Stops) Serve(f Floor, d Direction) Direction {
	s[f] &^= StopCar
	dir := d
	switch {
	case d == None && s[f]&StopUp != 0:
		dir = Up
	case d == None && s[f]&StopDown != 0:
		dir = Down
	case d == None:
		dir = s.Next(f, None)
	case s[f]&hallStop(d) != 0 || s.ahead(f, d):
		// keep d
	case s[f]&hallStop(-d) != 0:
		dir = -d // the turn point
	default:
		dir = s.Next(f, d)
	}
	s[f] &^= hallStop(dir)
	return dir
}

// far returns the floor farthest from f in direction d among the stops and extra.
// It returns f when nothing lies that way. (x-f)*d > 0 means x lies in direction d from f.
func (s Stops) far(f Floor, d Direction, extra Floor) Floor {
	best := f
	if (extra-f)*Floor(d) > 0 {
		best = extra
	}
	for g := f + Floor(d); g >= 0 && int(g) < len(s); g += Floor(d) {
		if s[g] != 0 && (g-best)*Floor(d) > 0 {
			best = g
		}
	}
	return best
}

func (s Stops) count() int {
	n := 0
	for _, st := range s {
		if st != 0 {
			n++
		}
	}
	return n
}
