package ridehailing

import (
	"testing"
	"time"
)

func TestFare(t *testing.T) {
	for _, tc := range []struct {
		name  string
		route Route
		surge int64
		want  Fare
	}{
		// The note's example: 8.2 km, 24 min, 1.3x. ₹212.80 × 1.3 = ₹276.64, so ₹277.
		{"example", Route{8200, 24 * time.Minute}, 13_000,
			Fare{Base: 5000, Distance: 11480, Time: 4800, SurgeBP: 13_000, Total: 27700}},
		// ₹212.50 rounds up to ₹213.
		{"half rupee", Route{8179, 24 * time.Minute}, 10_000,
			Fare{Base: 5000, Distance: 11450, Time: 4800, SurgeBP: 10_000, Total: 21300}},
		// ₹61 is below the ₹100 minimum.
		{"minimum", Route{500, 2 * time.Minute}, 10_000,
			Fare{Base: 5000, Distance: 700, Time: 400, SurgeBP: 10_000, Total: 10000}},
	} {
		if got := rates.Price(Sedan, tc.route, tc.surge); got != tc.want {
			t.Errorf("%s: got %+v, want %+v", tc.name, got, tc.want)
		}
	}
}

func TestSurgeTable(t *testing.T) {
	s := NewSurgeTable(grid)
	if got := s.Multiplier(pickup); got != 10_000 {
		t.Fatalf("default: %d", got)
	}
	s.Set(grid.CellOf(pickup), 13_000)
	if got := s.Multiplier(Point{2001, 2999}); got != 13_000 {
		t.Fatalf("same cell: %d", got)
	}
}
