package elevator

import (
	"sort"
	"sync"
)

// Elevator is called by Dispatcher; implemented by Car and by a fake in tests.
type Elevator interface {
	ID() CarID
	Snapshot() Snapshot
	TrySend(ev Event) bool
}

// HallPanel is called by Dispatcher; implemented by the landing hardware adapter.
type HallPanel interface {
	Lamp(f Floor, d Direction, on bool)      // the light in a hall button
	Lantern(car CarID, f Floor, d Direction) // the arrow and chime over a car door
}

// Dispatcher gives each hall call to one car. It holds the hall-call table:
// every call from the press until a car serves it.
type Dispatcher struct {
	mu     sync.Mutex
	cars   []Elevator
	cost   CostFunc
	panel  HallPanel
	calls  map[HallCall]*callState
	seq    uint64
	onFire bool
}

type callState struct {
	car CarID  // "" while the call waits for an eligible car
	seq uint64 // press order; a released call keeps its place
}

func NewDispatcher(cost CostFunc, panel HallPanel) *Dispatcher {
	return &Dispatcher{cost: cost, panel: panel, calls: make(map[HallCall]*callState)}
}

// AddCar is called once per car at startup, before any press.
func (d *Dispatcher) AddCar(e Elevator) { d.cars = append(d.cars, e) }

// Press is called by the hall panel adapter when a passenger presses a hall button.
func (d *Dispatcher) Press(call HallCall) {
	d.mu.Lock()
	if _, lit := d.calls[call]; lit || d.onFire {
		d.mu.Unlock()
		return // a second press of a lit button changes nothing
	}
	d.seq++
	d.calls[call] = &callState{seq: d.seq}
	d.assign(call)
	d.mu.Unlock()
	d.panel.Lamp(call.Floor, call.Dir, true)
}

// assign gives call to the cheapest car that accepts it. The caller holds mu.
func (d *Dispatcher) assign(call HallCall) {
	rec := d.calls[call]
	rec.car = ""
	for _, car := range d.rank(call) {
		ev := Event{Kind: AddStop, Floor: call.Floor, Stop: hallStop(call.Dir)}
		if car.TrySend(ev) {
			rec.car = car.ID()
			return
		}
	}
	// No car can take it now. Retry gives it another chance.
}

// rank returns the eligible cars, cheapest first. Ties go to the lower car ID.
func (d *Dispatcher) rank(call HallCall) []Elevator {
	type scored struct {
		car  Elevator
		cost int
	}
	var out []scored
	for _, car := range d.cars {
		if c := d.cost.Cost(car.Snapshot(), call); c != Ineligible {
			out = append(out, scored{car, c})
		}
	}
	sort.Slice(out, func(i, j int) bool {
		if out[i].cost != out[j].cost {
			return out[i].cost < out[j].cost
		}
		return out[i].car.ID() < out[j].car.ID()
	})
	cars := make([]Elevator, len(out))
	for i, s := range out {
		cars[i] = s.car
	}
	return cars
}

// Served is called by a car when its doors open for a hall call.
func (d *Dispatcher) Served(car CarID, call HallCall) {
	d.mu.Lock()
	delete(d.calls, call)
	d.mu.Unlock()
	d.panel.Lamp(call.Floor, call.Dir, false)
	d.panel.Lantern(car, call.Floor, call.Dir)
}

// Released is called by a car that gives hall calls back: fault, full, maintenance.
func (d *Dispatcher) Released(car CarID, calls []HallCall) {
	d.mu.Lock()
	defer d.mu.Unlock()
	for _, call := range calls {
		if rec, ok := d.calls[call]; ok && rec.car == car {
			d.assign(call)
		}
	}
}

// Available is called by a car that returns to the pool.
func (d *Dispatcher) Available(car CarID) { d.Retry() }

// Retry assigns the waiting calls in press order. A 1-second ticker also calls it,
// because a car that stops being full sends no event.
func (d *Dispatcher) Retry() {
	d.mu.Lock()
	defer d.mu.Unlock()
	var waiting []HallCall
	for call, rec := range d.calls {
		if rec.car == "" {
			waiting = append(waiting, call)
		}
	}
	sort.Slice(waiting, func(i, j int) bool { return d.calls[waiting[i]].seq < d.calls[waiting[j]].seq })
	for _, call := range waiting {
		d.assign(call)
	}
}

// FireRecall is called by the fire panel adapter. The adapter also sends
// StartFireRecall to every car directly, so the recall does not depend on the dispatcher.
func (d *Dispatcher) FireRecall() {
	d.mu.Lock()
	d.onFire = true
	calls := d.calls
	d.calls = make(map[HallCall]*callState)
	d.mu.Unlock()
	for call := range calls {
		d.panel.Lamp(call.Floor, call.Dir, false)
	}
}

// Waiting returns the calls with no car, for tests and the operator console.
func (d *Dispatcher) Waiting() int {
	d.mu.Lock()
	defer d.mu.Unlock()
	n := 0
	for _, rec := range d.calls {
		if rec.car == "" {
			n++
		}
	}
	return n
}

// AssignedTo returns the car that holds call, or "".
func (d *Dispatcher) AssignedTo(call HallCall) CarID {
	d.mu.Lock()
	defer d.mu.Unlock()
	if rec, ok := d.calls[call]; ok {
		return rec.car
	}
	return ""
}
