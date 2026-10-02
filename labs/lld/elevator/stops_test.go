package elevator

import (
	"reflect"
	"testing"
)

func stopsWith(m map[Floor]Stop) Stops {
	s := make(Stops, 10)
	for f, st := range m {
		s[f] = st
	}
	return s
}

func TestShouldStop(t *testing.T) {
	tests := []struct {
		name  string
		stops map[Floor]Stop
		f     Floor
		d     Direction
		want  bool
	}{
		{"car call", map[Floor]Stop{5: StopCar}, 5, Up, true},
		{"hall call the same way", map[Floor]Stop{5: StopUp}, 5, Up, true},
		{"hall call the other way, more stops ahead", map[Floor]Stop{5: StopDown, 8: StopCar}, 5, Up, false},
		{"hall call the other way at the turn point", map[Floor]Stop{5: StopDown}, 5, Up, true},
		{"nothing here", map[Floor]Stop{8: StopCar}, 5, Up, false},
		{"down sweep mirror", map[Floor]Stop{3: StopUp, 1: StopCar}, 3, Down, false},
	}
	for _, tt := range tests {
		if got := stopsWith(tt.stops).ShouldStop(tt.f, tt.d); got != tt.want {
			t.Errorf("%s: ShouldStop = %v, want %v", tt.name, got, tt.want)
		}
	}
}

func TestServeAnnouncesDirection(t *testing.T) {
	tests := []struct {
		name  string
		stops map[Floor]Stop
		f     Floor
		d     Direction
		want  Direction
		left  Stop // what stays at f
	}{
		{"same way", map[Floor]Stop{5: StopUp | StopDown, 8: StopCar}, 5, Up, Up, StopDown},
		{"turn point", map[Floor]Stop{5: StopDown | StopCar}, 5, Up, Down, 0},
		{"car call, stops only behind", map[Floor]Stop{5: StopCar, 2: StopCar}, 5, Up, Down, 0},
		{"idle, both buttons", map[Floor]Stop{5: StopUp | StopDown}, 5, None, Up, StopDown},
	}
	for _, tt := range tests {
		s := stopsWith(tt.stops)
		if got := s.Serve(tt.f, tt.d); got != tt.want || s[tt.f] != tt.left {
			t.Errorf("%s: Serve = %v, left %b; want %v, left %b", tt.name, got, s[tt.f], tt.want, tt.left)
		}
	}
}

func TestLOOKSweepOrder(t *testing.T) {
	s := newSim(0)
	s.call(5, StopCar)
	s.call(2, StopCar)
	s.call(8, StopCar)
	s.run()
	if want := []Floor{2, 5, 8}; !reflect.DeepEqual(s.stops, want) {
		t.Fatalf("stops %v, want %v", s.stops, want)
	}
}

// The running example: car at 0 with a car call to 8, hall Down at 4, hall Up at 6.
func TestHallCallsKeepTheirDirection(t *testing.T) {
	s := newSim(0)
	s.call(8, StopCar)
	s.call(4, StopDown)
	s.call(6, StopUp)
	s.run()
	if want := []Floor{6, 8, 4}; !reflect.DeepEqual(s.stops, want) {
		t.Fatalf("stops %v, want %v", s.stops, want)
	}
	if want := []HallCall{{6, Up}, {4, Down}}; !reflect.DeepEqual(s.rec.served, want) {
		t.Fatalf("served %v, want %v", s.rec.served, want)
	}
}

func TestTurnPointServesTheOtherWay(t *testing.T) {
	s := newSim(0)
	s.call(7, StopDown)
	s.call(9, StopUp)
	s.run()
	if want := []Floor{9, 7}; !reflect.DeepEqual(s.stops, want) {
		t.Fatalf("stops %v, want %v", s.stops, want)
	}
}

func TestBothButtonsAtOneFloor(t *testing.T) {
	s := newSim(3)
	s.call(3, StopUp)
	s.call(3, StopDown) // the doors are open for Up: this one waits
	s.run()
	if want := []HallCall{{3, Up}, {3, Down}}; !reflect.DeepEqual(s.rec.served, want) {
		t.Fatalf("served %v, want %v", s.rec.served, want)
	}
	if got := s.car.Snapshot().State; got != Idle {
		t.Fatalf("state %v, want Idle", got)
	}
}
