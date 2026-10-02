package elevator

import (
	"fmt"
	"sync"
	"time"
)

// fakeHW records commands and remembers which way the motor runs.
type fakeHW struct {
	mu      sync.Mutex
	dir     Direction
	running bool
	log     []string
}

func (h *fakeHW) Move(d Direction) {
	h.mu.Lock()
	defer h.mu.Unlock()
	h.dir, h.running = d, true
	h.log = append(h.log, fmt.Sprintf("move %+d", d))
}
func (h *fakeHW) StopAt(f Floor) {
	h.mu.Lock()
	defer h.mu.Unlock()
	h.running = false
	h.log = append(h.log, fmt.Sprintf("stop %d", f))
}
func (h *fakeHW) OpenDoor() {
	h.mu.Lock()
	defer h.mu.Unlock()
	h.log = append(h.log, "open")
}
func (h *fakeHW) CloseDoor(nudge bool) {
	h.mu.Lock()
	defer h.mu.Unlock()
	if nudge {
		h.log = append(h.log, "nudge")
	} else {
		h.log = append(h.log, "close")
	}
}

// fakeClock keeps timers until the test fires them.
type fakeClock struct {
	mu     sync.Mutex
	timers []func()
}

func (k *fakeClock) AfterFunc(_ time.Duration, f func()) {
	k.mu.Lock()
	defer k.mu.Unlock()
	k.timers = append(k.timers, f)
}

// recorder is a Listener that records what the car reports.
type recorder struct {
	mu       sync.Mutex
	served   []HallCall
	released []HallCall
	avail    int
}

func (r *recorder) Served(_ CarID, c HallCall) {
	r.mu.Lock()
	defer r.mu.Unlock()
	r.served = append(r.served, c)
}
func (r *recorder) Released(_ CarID, cs []HallCall) {
	r.mu.Lock()
	defer r.mu.Unlock()
	r.released = append(r.released, cs...)
}
func (r *recorder) Available(CarID) {
	r.mu.Lock()
	defer r.mu.Unlock()
	r.avail++
}

var testCfg = Config{Floors: 10, RecallFloor: 0, Dwell: 5 * time.Second, DoorLimit: 10 * time.Second,
	MaxReopens: 2, BypassLoad: 80, OverLoad: 100}

// sim drives one car without goroutines. It plays the hardware and the clock.
type sim struct {
	car   *Car
	hw    *fakeHW
	clock *fakeClock
	rec   *recorder
	stops []Floor // floors where the doors opened, in order
}

func newSim(start Floor) *sim {
	s := &sim{hw: &fakeHW{}, clock: &fakeClock{}, rec: &recorder{}}
	s.car = NewCar("A", testCfg, s.hw, s.clock, s.rec)
	s.car.floor = start
	s.car.publish()
	return s
}

// send handles ev, then every event that ev queued (timer callbacks).
func (s *sim) send(ev Event) {
	s.car.Handle(ev)
	s.drain()
}

func (s *sim) drain() {
	for {
		select {
		case ev := <-s.car.inbox:
			s.car.Handle(ev)
		default:
			return
		}
	}
}

// fireLast fires the newest timer. Older timers are stale.
func (s *sim) fireLast() {
	s.clock.mu.Lock()
	f := s.clock.timers[len(s.clock.timers)-1]
	s.clock.mu.Unlock()
	f()
	s.drain()
}

// fire fires timer i (0 is the oldest).
func (s *sim) fire(i int) {
	s.clock.mu.Lock()
	f := s.clock.timers[i]
	s.clock.mu.Unlock()
	f()
	s.drain()
}

func (s *sim) call(f Floor, st Stop) { s.send(Event{Kind: AddStop, Floor: f, Stop: st}) }

// step plays one physical event. It returns false when nothing more will happen.
func (s *sim) step() bool {
	snap := s.car.Snapshot()
	switch {
	case snap.Door == DoorOpening:
		s.stops = append(s.stops, snap.Floor)
		s.send(Event{Kind: DoorFullyOpen})
	case snap.Door == DoorOpen && snap.State != FireRecall:
		s.fireLast()
	case snap.Door == DoorClosing || snap.Door == DoorNudging:
		s.send(Event{Kind: DoorFullyClosed})
	case snap.Door == DoorClosed && s.hw.running:
		s.send(Event{Kind: FloorReached, Floor: snap.Floor + Floor(s.hw.dir)})
	default:
		return false
	}
	return true
}

func (s *sim) run() {
	for i := 0; i < 500 && s.step(); i++ {
	}
}
