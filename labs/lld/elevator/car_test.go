package elevator

import (
	"reflect"
	"testing"
)

// openAt brings an idle car's doors fully open at its own floor.
func openAt(s *sim) {
	s.call(s.car.floor, StopCar)
	s.send(Event{Kind: DoorFullyOpen})
}

func TestStaleDwellTimerIsIgnored(t *testing.T) {
	s := newSim(4)
	openAt(s)
	first := len(s.clock.timers) - 1 // dwell timer 1
	s.call(4, StopCar)               // a passenger presses 4 again: dwell restarts
	s.fire(first)
	if got := s.car.Snapshot().Door; got != DoorOpen {
		t.Fatalf("old timer closed the door: %v", got)
	}
	s.fireLast()
	if got := s.car.Snapshot().Door; got != DoorClosing {
		t.Fatalf("door %v, want Closing", got)
	}
}

func TestBlockedDoorReopensThenNudges(t *testing.T) {
	s := newSim(4)
	openAt(s)
	for i := 0; i < testCfg.MaxReopens; i++ {
		s.fireLast() // dwell ends: close
		s.send(Event{Kind: DoorBlocked})
		s.send(Event{Kind: DoorFullyOpen})
	}
	s.fireLast()
	if got := s.car.Snapshot().Door; got != DoorNudging {
		t.Fatalf("door %v, want Nudging", got)
	}
	s.send(Event{Kind: DoorBlocked}) // ignored while nudging
	s.send(Event{Kind: DoorFullyClosed})
	if got := s.car.Snapshot(); got.Door != DoorClosed || got.State != Idle {
		t.Fatalf("got %v/%v, want Closed/Idle", got.Door, got.State)
	}
	if n := len(s.hw.log); s.hw.log[n-1] != "nudge" {
		t.Fatalf("last command %q, want nudge", s.hw.log[n-1])
	}
}

func TestDoorTimeoutFaultsAndReleases(t *testing.T) {
	s := newSim(0)
	s.call(5, StopCar)
	s.call(8, StopDown)
	for s.car.Snapshot().Floor != 5 || s.car.Snapshot().Door != DoorOpen {
		s.step()
	}
	s.fireLast() // dwell ends: closing starts the door-limit timer
	s.fireLast() // the door never reports closed
	snap := s.car.Snapshot()
	if snap.State != Fault || snap.InPool {
		t.Fatalf("state %v inPool %v, want Fault out of pool", snap.State, snap.InPool)
	}
	if want := []HallCall{{8, Down}}; !reflect.DeepEqual(s.rec.released, want) {
		t.Fatalf("released %v, want %v", s.rec.released, want)
	}
	s.call(3, StopUp) // the dispatcher used an old snapshot
	if n := len(s.rec.released); s.rec.released[n-1] != (HallCall{3, Up}) {
		t.Fatal("hall call to a faulted car was not given back")
	}
}

func TestFullCarSkipsHallCalls(t *testing.T) {
	s := newSim(0)
	s.send(Event{Kind: LoadChanged, Load: 85})
	s.call(7, StopCar)
	s.call(5, StopUp)
	s.run()
	if want := []Floor{7}; !reflect.DeepEqual(s.stops, want) {
		t.Fatalf("stops %v, want %v", s.stops, want)
	}
	if want := []HallCall{{5, Up}}; !reflect.DeepEqual(s.rec.released, want) {
		t.Fatalf("released %v, want %v", s.rec.released, want)
	}
}

func TestOverloadHoldsTheDoor(t *testing.T) {
	s := newSim(0)
	openAt(s)
	s.send(Event{Kind: LoadChanged, Load: 110})
	s.fireLast()
	if got := s.car.Snapshot().Door; got != DoorOpen {
		t.Fatalf("door %v, want Open", got)
	}
	s.send(Event{Kind: LoadChanged, Load: 70})
	s.fireLast()
	if got := s.car.Snapshot().Door; got != DoorClosing {
		t.Fatalf("door %v, want Closing", got)
	}
}

func TestFireRecall(t *testing.T) {
	s := newSim(2)
	s.call(8, StopCar)
	s.call(6, StopDown)
	for s.car.Snapshot().Floor != 4 {
		s.step()
	}
	s.send(Event{Kind: StartFireRecall})
	s.call(9, StopCar) // car buttons are off
	s.run()
	snap := s.car.Snapshot()
	if snap.State != FireRecall || snap.Floor != 0 || snap.Door != DoorOpen {
		t.Fatalf("got %v floor %d door %v, want FireRecall at 0, doors open", snap.State, snap.Floor, snap.Door)
	}
	if want := []Floor{0}; !reflect.DeepEqual(s.stops, want) {
		t.Fatalf("stops %v, want %v", s.stops, want)
	}
	if want := []HallCall{{6, Down}}; !reflect.DeepEqual(s.rec.released, want) {
		t.Fatalf("released %v, want %v", s.rec.released, want)
	}
	s.send(Event{Kind: Reset})
	s.run()
	if got := s.car.Snapshot().State; got != Idle {
		t.Fatalf("after reset: %v, want Idle", got)
	}
}

func TestMaintenanceFinishesCarCalls(t *testing.T) {
	s := newSim(0)
	s.call(5, StopCar)
	s.call(7, StopUp)
	s.step()
	s.send(Event{Kind: SetMaintenance, On: true})
	if s.car.Snapshot().InPool {
		t.Fatal("car still in the pool")
	}
	s.run()
	if want := []Floor{5}; !reflect.DeepEqual(s.stops, want) {
		t.Fatalf("stops %v, want %v", s.stops, want)
	}
	if got := s.car.Snapshot().State; got != Maintenance {
		t.Fatalf("state %v, want Maintenance", got)
	}
	s.send(Event{Kind: SetMaintenance, On: false})
	if got := s.car.Snapshot(); got.State != Idle || !got.InPool || s.rec.avail != 1 {
		t.Fatalf("state %v inPool %v avail %d", got.State, got.InPool, s.rec.avail)
	}
}

func TestHallCallAtTheOpenDoor(t *testing.T) {
	s := newSim(0)
	s.call(4, StopUp)
	s.call(7, StopCar)
	for s.car.Snapshot().Door != DoorOpen {
		s.step()
	}
	s.call(4, StopUp) // another passenger presses Up at 4: same doors, no new trip
	if want := []HallCall{{4, Up}, {4, Up}}; !reflect.DeepEqual(s.rec.served, want) {
		t.Fatalf("served %v, want %v", s.rec.served, want)
	}
	s.call(4, StopDown) // the other way waits for the down sweep
	s.run()
	if want := []Floor{4, 7, 4}; !reflect.DeepEqual(s.stops, want) {
		t.Fatalf("stops %v, want %v", s.stops, want)
	}
}

func TestFaultedCarIgnoresFireRecall(t *testing.T) {
	s := newSim(5)
	s.send(Event{Kind: HardwareFault})
	s.send(Event{Kind: StartFireRecall})
	if got := s.car.Snapshot().State; got != Fault || len(s.hw.log) != 0 {
		t.Fatalf("state %v, commands %v; want Fault and no commands", got, s.hw.log)
	}
}
