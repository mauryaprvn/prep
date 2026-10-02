package elevator

import (
	"sync/atomic"
	"time"
)

// Hardware is called by Car; implemented by the controller adapter and by a fake in tests.
// The controller enforces the physical interlocks. Software only states intent.
type Hardware interface {
	Move(d Direction)     // run the motor; the controller reverses safely if needed
	StopAt(f Floor)       // stop level with floor f
	OpenDoor()            //
	CloseDoor(nudge bool) // nudge: slow close with a buzzer, light curtain off
}

// Listener is called by Car after it publishes a snapshot; implemented by Dispatcher.
type Listener interface {
	Served(car CarID, call HallCall)      // the doors opened for this hall call
	Released(car CarID, calls []HallCall) // the car gave these hall calls back
	Available(car CarID)                  // the car is back in the pool
}

// Clock is called by Car to start timers; implemented by RealClock and by a fake in tests.
type Clock interface {
	AfterFunc(d time.Duration, f func())
}

type RealClock struct{}

func (RealClock) AfterFunc(d time.Duration, f func()) { time.AfterFunc(d, f) }

type Config struct {
	Floors      int
	RecallFloor Floor
	Dwell       time.Duration // how long the doors stay open
	DoorLimit   time.Duration // the longest time a door move may take
	MaxReopens  int           // reopens in one door cycle before the door nudges
	BypassLoad  int           // percent; a car at or above it skips hall calls
	OverLoad    int           // percent; above it the doors stay open
}

// Car is one elevator. One goroutine, Run, owns every field below inbox.
// Other goroutines send events to inbox and read the published snapshot.
type Car struct {
	id    CarID
	cfg   Config
	hw    Hardware
	clock Clock
	out   Listener
	inbox chan Event
	snap  atomic.Pointer[Snapshot]

	state     State
	floor     Floor
	dir       Direction
	door      DoorState
	stops     Stops
	load      int
	reopens   int      // reopens in this door cycle
	gen       uint64   // the generation of the one live timer
	toService bool     // maintenance requested; finish car calls, then stop
	notes     []func() // listener calls, run after the snapshot is published
}

func NewCar(id CarID, cfg Config, hw Hardware, clock Clock, out Listener) *Car {
	c := &Car{id: id, cfg: cfg, hw: hw, clock: clock, out: out,
		inbox: make(chan Event, 64), stops: make(Stops, cfg.Floors)}
	c.publish()
	return c
}

func (c *Car) ID() CarID { return c.id }

// Snapshot returns the last published state. It never blocks.
func (c *Car) Snapshot() Snapshot { return *c.snap.Load() }

// TrySend delivers an event if the inbox has room. The dispatcher uses it,
// so a slow car never stalls the dispatcher.
func (c *Car) TrySend(ev Event) bool {
	select {
	case c.inbox <- ev:
		return true
	default:
		return false
	}
}

// Send waits for room in the inbox. Sensors, timers and the fire panel use it,
// because the car must not lose these events.
func (c *Car) Send(ev Event) { c.inbox <- ev }

// Run processes events one at a time until done closes.
func (c *Car) Run(done <-chan struct{}) {
	for {
		select {
		case ev := <-c.inbox:
			c.Handle(ev)
		case <-done:
			return
		}
	}
}

// Handle applies one event, publishes the new snapshot, then tells the listener.
// Only Run calls it in production. Tests call it directly.
func (c *Car) Handle(ev Event) {
	switch ev.Kind {
	case AddStop:
		c.addStop(ev.Floor, ev.Stop)
	case FloorReached:
		c.floorReached(ev.Floor)
	case DoorFullyOpen, DoorFullyClosed, DoorBlocked, DwellExpired, DoorTimeout:
		c.doorEvent(ev)
	case LoadChanged:
		c.load = ev.Load
	case HardwareFault:
		c.leavePool(Fault)
	case StartFireRecall:
		if c.state == Idle || c.state == Moving || c.state == Stopped {
			c.startRecall() // a car in Fault or Maintenance does not move
		}
	case SetMaintenance:
		c.setMaintenance(ev.On)
	case Reset:
		if c.state == Fault || c.state == FireRecall {
			c.reset()
			c.note(func() { c.out.Available(c.id) })
		}
	}
	c.publish()
	notes := c.notes
	c.notes = nil
	for _, n := range notes {
		n()
	}
}

func (c *Car) inPool() bool {
	return !c.toService && (c.state == Idle || c.state == Moving || c.state == Stopped)
}

func (c *Car) addStop(f Floor, st Stop) {
	if f < 0 || int(f) >= len(c.stops) {
		return
	}
	if hall := st &^ StopCar; hall != 0 && !c.inPool() {
		c.release(HallCall{f, dirOf(hall)}) // the dispatcher had an old snapshot
		return
	}
	if c.state != Idle && c.state != Moving && c.state != Stopped {
		return // car calls are off in Fault, Maintenance and FireRecall
	}
	c.stops[f] |= st
	switch {
	case c.state == Idle:
		c.decide()
	case c.state == Stopped && f == c.floor && (c.dir == None || st&(StopCar|hallStop(c.dir)) != 0):
		c.serveHere() // a call at the open door: hold or reopen, no new trip
	}
}

// decide runs when the car stands with closed doors: in Idle, or after a door cycle.
func (c *Car) decide() {
	if c.state == FireRecall {
		c.headToRecall()
		return
	}
	f := c.floor
	dir := c.stops.Next(f, c.dir)
	switch {
	case c.stops[f] != 0 && (dir == None || dir != c.dir):
		c.openDoors() // a call here, or the call the other way at the turn point
	case dir != None:
		c.state, c.dir = Moving, dir
		c.hw.Move(dir)
	case c.toService:
		c.state, c.dir = Maintenance, None
	default:
		c.state, c.dir = Idle, None
	}
}

func (c *Car) floorReached(f Floor) {
	switch c.state {
	case FireRecall:
		c.floor = f
		if f == c.cfg.RecallFloor && c.door == DoorClosed {
			c.hw.StopAt(f)
			c.door = DoorOpening
			c.hw.OpenDoor()
		}
	case Moving:
		c.floor = f
		if c.load >= c.cfg.BypassLoad {
			c.releaseHall(f) // a full car keeps only car calls
		}
		if c.stops.ShouldStop(f, c.dir) {
			c.hw.StopAt(f)
			c.openDoors()
		}
	}
}

// openDoors starts a door cycle at the current floor.
func (c *Car) openDoors() {
	c.state = Stopped
	c.serveHere()
}

// serveHere clears the stops this floor satisfies, and opens or holds the doors.
func (c *Car) serveHere() {
	f := c.floor
	before := c.stops[f]
	c.dir = c.stops.Serve(f, c.dir)
	if hall := hallStop(c.dir); before&hall != 0 {
		call := HallCall{f, c.dir}
		c.note(func() { c.out.Served(c.id, call) })
	}
	switch c.door {
	case DoorOpen:
		c.startTimer(DwellExpired, c.cfg.Dwell) // hold the doors for one more dwell
	case DoorClosing, DoorNudging, DoorClosed:
		c.door = DoorOpening
		c.hw.OpenDoor()
		c.startTimer(DoorTimeout, c.cfg.DoorLimit)
	}
}

func (c *Car) doorEvent(ev Event) {
	if (ev.Kind == DwellExpired || ev.Kind == DoorTimeout) && ev.Gen != c.gen {
		return // a timer from an earlier door move
	}
	switch {
	case ev.Kind == DoorTimeout:
		c.leavePool(Fault)
	case ev.Kind == DoorFullyOpen && c.door == DoorOpening:
		c.door = DoorOpen
		if c.state == FireRecall {
			c.gen++ // hold the doors open; no dwell
			return
		}
		c.startTimer(DwellExpired, c.cfg.Dwell)
	case ev.Kind == DwellExpired && c.door == DoorOpen:
		if c.load > c.cfg.OverLoad {
			c.startTimer(DwellExpired, c.cfg.Dwell) // stay open until someone leaves
			return
		}
		c.closeDoors()
	case ev.Kind == DoorBlocked && c.door == DoorClosing:
		c.reopens++
		c.door = DoorOpening
		c.hw.OpenDoor()
		c.startTimer(DoorTimeout, c.cfg.DoorLimit)
	case ev.Kind == DoorFullyClosed && (c.door == DoorClosing || c.door == DoorNudging):
		c.door, c.reopens = DoorClosed, 0
		c.gen++
		c.decide()
	}
}

func (c *Car) closeDoors() {
	nudge := c.reopens >= c.cfg.MaxReopens
	c.door = DoorClosing
	if nudge {
		c.door = DoorNudging
	}
	c.hw.CloseDoor(nudge)
	c.startTimer(DoorTimeout, c.cfg.DoorLimit)
}

// startTimer replaces the live timer. A new generation makes the old timer a no-op.
func (c *Car) startTimer(kind EventKind, d time.Duration) {
	c.gen++
	gen := c.gen
	c.clock.AfterFunc(d, func() { c.Send(Event{Kind: kind, Gen: gen}) })
}

// leavePool takes the car out of service and gives back every hall call.
func (c *Car) leavePool(s State) {
	c.state = s
	c.gen++
	var calls []HallCall
	for f := range c.stops {
		for _, d := range []Direction{Up, Down} {
			if c.stops[f]&hallStop(d) != 0 {
				calls = append(calls, HallCall{Floor(f), d})
			}
		}
		c.stops[f] = 0
	}
	if len(calls) > 0 {
		c.note(func() { c.out.Released(c.id, calls) })
	}
}

func (c *Car) startRecall() {
	c.leavePool(FireRecall)
	c.toService = false
	switch c.door {
	case DoorOpening, DoorOpen, DoorClosing:
		c.door = DoorNudging // close now, ignore the light curtain
		c.hw.CloseDoor(true)
		c.startTimer(DoorTimeout, c.cfg.DoorLimit)
	case DoorClosed:
		c.headToRecall()
	}
}

func (c *Car) headToRecall() {
	switch {
	case c.floor == c.cfg.RecallFloor:
		c.door = DoorOpening
		c.hw.OpenDoor()
	case c.floor < c.cfg.RecallFloor:
		c.dir = Up
		c.hw.Move(Up)
	default:
		c.dir = Down
		c.hw.Move(Down)
	}
}

func (c *Car) setMaintenance(on bool) {
	switch {
	case on && c.inPool():
		c.toService = true
		for f := range c.stops {
			c.releaseHall(Floor(f))
		}
		if c.state == Idle {
			c.state = Maintenance
		}
	case !on && (c.state == Maintenance || c.toService):
		c.toService = false
		if c.state == Maintenance {
			c.state = Idle
		}
		c.note(func() { c.out.Available(c.id) })
	}
}

// releaseHall gives back the hall calls at floor f.
func (c *Car) releaseHall(f Floor) {
	for _, d := range []Direction{Up, Down} {
		if c.stops[f]&hallStop(d) != 0 {
			c.stops[f] &^= hallStop(d)
			c.release(HallCall{f, d})
		}
	}
}

func (c *Car) release(call HallCall) {
	c.note(func() { c.out.Released(c.id, []HallCall{call}) })
}

func (c *Car) note(f func()) { c.notes = append(c.notes, f) }

func (c *Car) publish() {
	c.snap.Store(&Snapshot{ID: c.id, State: c.state, Floor: c.floor, Dir: c.dir, Door: c.door,
		Stops: append(Stops(nil), c.stops...), Full: c.load >= c.cfg.BypassLoad, InPool: c.inPool()})
}

func dirOf(hall Stop) Direction {
	if hall&StopUp != 0 {
		return Up
	}
	return Down
}

// reset returns the car to service after a technician clears Fault or FireRecall.
func (c *Car) reset() {
	c.dir, c.reopens = None, 0
	c.gen++
	if c.door == DoorOpen {
		c.state = Stopped // finish the door cycle, then decide
		c.startTimer(DwellExpired, c.cfg.Dwell)
		return
	}
	c.state, c.door = Idle, DoorClosed
}
