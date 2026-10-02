package elevator

import "testing"

func TestLOOKCostCases(t *testing.T) {
	moving := func(p Floor, d Direction, stops map[Floor]Stop) Snapshot {
		return Snapshot{State: Moving, Floor: p, Dir: d, Stops: stopsWith(stops), InPool: true}
	}
	tests := []struct {
		name string
		snap Snapshot
		call HallCall
		want int
	}{
		{"Case 1: idle", Snapshot{State: Idle, Floor: 2, Stops: stopsWith(nil), InPool: true}, HallCall{7, Up}, 5},
		{"Case 2: on the way", moving(2, Up, map[Floor]Stop{8: StopCar}), HallCall{6, Up}, 4},
		{"Case 3: one turn", moving(2, Up, map[Floor]Stop{8: StopCar}), HallCall{4, Down}, 10},
		{"Case 4: two turns", moving(5, Up, map[Floor]Stop{8: StopCar, 1: StopCar}), HallCall{3, Up}, 12},
		{"Case 2: doors open here", Snapshot{State: Stopped, Floor: 4, Dir: Up, Stops: stopsWith(nil), InPool: true}, HallCall{4, Up}, 0},
		{"Case 3: down sweep mirror", moving(7, Down, map[Floor]Stop{2: StopCar}), HallCall{5, Up}, 8},
		{"moving car, call at its floor is behind", moving(4, Up, map[Floor]Stop{6: StopCar}), HallCall{4, Up}, 4},
		{"full car", Snapshot{Full: true, InPool: true}, HallCall{1, Up}, Ineligible},
		{"out of pool", Snapshot{State: Fault}, HallCall{1, Up}, Ineligible},
	}
	for _, tt := range tests {
		if got := (LOOKCost{}).Cost(tt.snap, tt.call); got != tt.want {
			t.Errorf("%s: cost %d, want %d", tt.name, got, tt.want)
		}
	}
}
