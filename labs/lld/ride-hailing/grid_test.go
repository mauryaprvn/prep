package ridehailing

import (
	"math/rand"
	"slices"
	"testing"
	"time"
)

func ids(spots []Spot) []DriverID {
	var out []DriverID
	for _, s := range spots {
		out = append(out, s.Driver)
	}
	return out
}

func exampleIndex() *GridIndex {
	x := NewGridIndex(grid, 5)
	x.Upsert("ravi", Sedan, Point{2300, 2900}, true)
	x.Upsert("meena", Sedan, Point{3900, 3900}, true)
	x.Upsert("farid", Sedan, Point{4100, 2300}, true)
	x.Upsert("dev", Mini, Point{2400, 2100}, true)
	x.Upsert("kabir", Sedan, Point{2950, 2450}, false) // on another ride
	return x
}

// The cases of section "Chosen Algorithm: Visualised".
func TestNearbyCases(t *testing.T) {
	x := exampleIndex()
	// Case 1: Ravi is 671 m away. After ring 1, nothing outside is nearer than 1000 m.
	if got := ids(x.Nearby(pickup, Sedan, 1)); !slices.Equal(got, []DriverID{"ravi"}) {
		t.Fatalf("k=1: got %v", got)
	}
	// Case 2: after ring 1 the second driver is Meena at 2062 m, more than 1000 m.
	// Ring 2 holds Farid at 1500 m, so the search goes on and finds Farid.
	if got := ids(x.Nearby(pickup, Sedan, 2)); !slices.Equal(got, []DriverID{"ravi", "farid"}) {
		t.Fatalf("k=2: got %v", got)
	}
	// Case 3: ring limit 1 stops before Farid; the result is not the true nearest.
	small := NewGridIndex(grid, 1)
	small.Upsert("ravi", Sedan, Point{2300, 2900}, true)
	small.Upsert("meena", Sedan, Point{3900, 3900}, true)
	small.Upsert("farid", Sedan, Point{4100, 2300}, true)
	if got := ids(small.Nearby(pickup, Sedan, 2)); !slices.Equal(got, []DriverID{"ravi", "meena"}) {
		t.Fatalf("ring limit: got %v", got)
	}
	if got := small.Nearby(Point{90_000, 90_000}, Sedan, 2); len(got) != 0 {
		t.Fatalf("far away: got %v", got)
	}
}

func TestRankByDriveTime(t *testing.T) {
	x := exampleIndex()
	routes := &fakeRoutes{eta: map[Point]time.Duration{
		{2300, 2900}: 9 * time.Minute, {4100, 2300}: 4 * time.Minute, {3900, 3900}: 7 * time.Minute,
	}}
	m := NearestETA{Index: x, Routes: routes, K: 2, Speed: 8}
	got := m.Rank(pickup, Sedan, nil)
	if len(got) != 2 || got[0].Driver != "farid" || got[1].Driver != "ravi" {
		t.Fatalf("Case 4: got %v", got)
	}
	// A skipped driver does not take one of the K places.
	got = m.Rank(pickup, Sedan, map[DriverID]bool{"farid": true})
	if len(got) != 2 || got[0].Driver != "meena" || got[1].Driver != "ravi" {
		t.Fatalf("skip farid: got %v", got)
	}
	// The maps service is down: straight-line time at 8 m/s.
	routes.down = true
	got = m.Rank(pickup, Sedan, nil)
	if got[0].Driver != "ravi" || got[0].ETA != time.Duration(dist(pickup, Point{2300, 2900})/8*float64(time.Second)) {
		t.Fatalf("fallback: got %v", got)
	}
}

func TestCellOfNegative(t *testing.T) {
	for _, tc := range []struct {
		p    Point
		want Cell
	}{
		{Point{0, 0}, Cell{0, 0}}, {Point{999, 999}, Cell{0, 0}}, {Point{1000, 0}, Cell{1, 0}},
		{Point{-1, 0}, Cell{-1, 0}}, {Point{-1000, -1}, Cell{-1, -1}}, {Point{-1001, 0}, Cell{-2, 0}},
	} {
		if got := grid.CellOf(tc.p); got != tc.want {
			t.Errorf("CellOf(%v) = %v, want %v", tc.p, got, tc.want)
		}
	}
	if n := len(ring(Cell{}, 3)); n != 24 {
		t.Errorf("ring 3 has %d cells, want 24", n)
	}
}

// Nearby must return the same drivers as a sort of every driver, as long as
// the ring limit covers the whole area.
func TestNearbyMatchesBruteForce(t *testing.T) {
	rng := rand.New(rand.NewSource(7))
	for round := 0; round < 300; round++ {
		x := NewGridIndex(Grid{Size: 500}, 30)
		var all []Spot
		at := Point{rng.Intn(10_000) - 5_000, rng.Intn(10_000) - 5_000}
		for i := 0; i < 40; i++ {
			id := DriverID(rune('A'+i/26)) + DriverID(rune('a'+i%26))
			p := Point{rng.Intn(10_000) - 5_000, rng.Intn(10_000) - 5_000}
			v, ok := VehicleType(1+rng.Intn(2)), rng.Intn(4) > 0
			x.Upsert(id, v, Point{0, 0}, true) // then move, to test the cell change
			x.Upsert(id, v, p, ok)
			if v == Sedan && ok {
				all = append(all, Spot{id, p, dist(at, p)})
			}
		}
		sortSpots(all)
		k := 1 + rng.Intn(8)
		want := ids(all[:min(k, len(all))])
		if got := ids(x.Nearby(at, Sedan, k)); !slices.Equal(got, want) {
			t.Fatalf("round %d, k=%d: got %v, want %v", round, k, got, want)
		}
	}
}
