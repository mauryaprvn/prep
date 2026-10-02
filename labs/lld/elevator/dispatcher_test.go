package elevator

import (
	"fmt"
	"reflect"
	"sync"
	"testing"
	"time"
)

type fakeCar struct {
	mu     sync.Mutex
	id     CarID
	snap   Snapshot
	jammed bool // the inbox is full
	got    []Event
}

func (f *fakeCar) ID() CarID { return f.id }
func (f *fakeCar) Snapshot() Snapshot {
	f.mu.Lock()
	defer f.mu.Unlock()
	return f.snap
}
func (f *fakeCar) TrySend(ev Event) bool {
	f.mu.Lock()
	defer f.mu.Unlock()
	if f.jammed {
		return false
	}
	f.got = append(f.got, ev)
	return true
}

type fakePanel struct {
	mu  sync.Mutex
	log []string
}

func (p *fakePanel) Lamp(f Floor, d Direction, on bool) {
	p.mu.Lock()
	defer p.mu.Unlock()
	p.log = append(p.log, fmt.Sprintf("lamp %d%+d %v", f, d, on))
}
func (p *fakePanel) Lantern(car CarID, f Floor, d Direction) {
	p.mu.Lock()
	defer p.mu.Unlock()
	p.log = append(p.log, fmt.Sprintf("lantern %s %d%+d", car, f, d))
}

func idleAt(id CarID, f Floor) *fakeCar {
	return &fakeCar{id: id, snap: Snapshot{ID: id, State: Idle, Floor: f, Stops: make(Stops, 10), InPool: true}}
}

func movingAt(id CarID, f Floor, d Direction, stops map[Floor]Stop) *fakeCar {
	return &fakeCar{id: id, snap: Snapshot{ID: id, State: Moving, Floor: f, Dir: d, Stops: stopsWith(stops), InPool: true}}
}

func setup(cars ...*fakeCar) (*Dispatcher, *fakePanel) {
	p := &fakePanel{}
	d := NewDispatcher(LOOKCost{}, p)
	for _, c := range cars {
		d.AddCar(c)
	}
	return d, p
}

// The nearest car is moving away. LOOK picks the car that is on its way.
func TestNearestCarIsNotTheCheapest(t *testing.T) {
	a := movingAt("A", 6, Down, map[Floor]Stop{0: StopCar})
	b := movingAt("B", 2, Up, nil)
	d, _ := setup(a, b)
	d.Press(HallCall{7, Up})
	if got := d.AssignedTo(HallCall{7, Up}); got != "B" {
		t.Fatalf("assigned to %q, want B", got)
	}
}

func TestSecondPressChangesNothing(t *testing.T) {
	a := idleAt("A", 0)
	d, p := setup(a)
	d.Press(HallCall{5, Up})
	d.Press(HallCall{5, Up})
	if len(a.got) != 1 || len(p.log) != 1 {
		t.Fatalf("sent %d events, %d panel calls; want 1 and 1", len(a.got), len(p.log))
	}
}

func TestFullInboxFallsToNextCar(t *testing.T) {
	a, b := idleAt("A", 4), idleAt("B", 0)
	a.jammed = true
	d, _ := setup(a, b)
	d.Press(HallCall{5, Up})
	if got := d.AssignedTo(HallCall{5, Up}); got != "B" {
		t.Fatalf("assigned to %q, want B", got)
	}
}

func TestReleasedCallsMoveToAnotherCar(t *testing.T) {
	a, b := idleAt("A", 4), idleAt("B", 0)
	d, _ := setup(a, b)
	d.Press(HallCall{5, Up})
	d.Released("B", []HallCall{{5, Up}}) // not B's call: ignored
	if got := d.AssignedTo(HallCall{5, Up}); got != "A" {
		t.Fatalf("assigned to %q, want A", got)
	}
	a.mu.Lock()
	a.snap.State, a.snap.InPool = Fault, false
	a.mu.Unlock()
	d.Released("A", []HallCall{{5, Up}})
	if got := d.AssignedTo(HallCall{5, Up}); got != "B" {
		t.Fatalf("assigned to %q, want B", got)
	}
}

func TestWaitingCallsRetryInPressOrder(t *testing.T) {
	a := idleAt("A", 0)
	a.snap.State, a.snap.InPool = Maintenance, false
	d, _ := setup(a)
	d.Press(HallCall{6, Down})
	d.Press(HallCall{2, Up})
	if d.Waiting() != 2 {
		t.Fatalf("waiting %d, want 2", d.Waiting())
	}
	a.mu.Lock()
	a.snap.State, a.snap.InPool = Idle, true
	a.mu.Unlock()
	d.Available("A")
	if d.Waiting() != 0 {
		t.Fatalf("waiting %d, want 0", d.Waiting())
	}
	if a.got[0].Floor != 6 || a.got[1].Floor != 2 {
		t.Fatalf("order %d, %d; want 6, 2", a.got[0].Floor, a.got[1].Floor)
	}
}

func TestServedClearsTheLamp(t *testing.T) {
	a := idleAt("A", 0)
	d, p := setup(a)
	d.Press(HallCall{5, Up})
	d.Served("A", HallCall{5, Up})
	want := []string{"lamp 5+1 true", "lamp 5+1 false", "lantern A 5+1"}
	if !reflect.DeepEqual(p.log, want) {
		t.Fatalf("panel %v, want %v", p.log, want)
	}
	d.Press(HallCall{5, Up}) // a new passenger: a new call
	if len(a.got) != 2 {
		t.Fatalf("sent %d, want 2", len(a.got))
	}
}

func TestFireRecallDropsHallCalls(t *testing.T) {
	a := idleAt("A", 0)
	d, _ := setup(a)
	d.Press(HallCall{5, Up})
	d.FireRecall()
	d.Press(HallCall{3, Up})
	if d.AssignedTo(HallCall{5, Up}) != "" || len(a.got) != 1 {
		t.Fatal("hall calls still active after fire recall")
	}
}

// Real cars in their own goroutines. Many passengers press at once while
// other goroutines read snapshots. Run with -race.
func TestConcurrentPresses(t *testing.T) {
	p := &fakePanel{}
	d := NewDispatcher(LOOKCost{}, p)
	cfg := testCfg
	cfg.Dwell = time.Hour // the doors stay open for the length of the test
	var cars []*Car
	for i, start := range []Floor{0, 9} {
		c := NewCar(CarID(rune('A'+i)), cfg, &fakeHW{}, RealClock{}, d)
		c.floor = start
		c.publish()
		cars = append(cars, c)
		d.AddCar(c)
	}
	done := make(chan struct{})
	defer close(done)
	for _, c := range cars {
		go c.Run(done)
	}

	var calls []HallCall
	for f := Floor(0); f < 10; f++ {
		if f < 9 {
			calls = append(calls, HallCall{f, Up})
		}
		if f > 0 {
			calls = append(calls, HallCall{f, Down})
		}
	}
	var wg sync.WaitGroup
	for _, call := range calls {
		for k := 0; k < 3; k++ { // three passengers press the same button
			wg.Add(1)
			go func(call HallCall) { defer wg.Done(); d.Press(call) }(call)
		}
		wg.Add(1)
		go func() { defer wg.Done(); _ = cars[0].Snapshot(); _ = cars[1].Snapshot() }()
	}
	wg.Wait()

	// Each call is served, or held by exactly one car.
	deadline := time.Now().Add(2 * time.Second)
	for _, call := range calls {
		for {
			owner := d.AssignedTo(call)
			holders := 0
			for _, c := range cars {
				if c.Snapshot().Stops[call.Floor]&hallStop(call.Dir) != 0 {
					holders++
				}
			}
			if (owner == "" && holders == 0 && d.Waiting() == 0) || (owner != "" && holders == 1) {
				break
			}
			if time.Now().After(deadline) {
				t.Fatalf("call %v: owner %q, held by %d cars", call, owner, holders)
			}
			time.Sleep(time.Millisecond)
		}
	}
}
