package parkinglot

import "testing"

func mustTake(t *testing.T, a Allocator, v VehicleType, want SpotID) {
	t.Helper()
	s, ok := a.Take(v)
	if !ok || s.ID != want {
		t.Fatalf("Take(%v) = %v, %v; want %s", v, s.ID, ok, want)
	}
}

// The four cases from the note, in order. F0-2 and F0-3 are taken first.
func TestNearestFitCases(t *testing.T) {
	a := NewNearestFit(layout())
	mustTake(t, a, Car, "F0-2")
	mustTake(t, a, Car, "F0-3")

	// Case 1: the nearest medium spot, although large F0-4 is nearer.
	mustTake(t, a, Car, "F1-2")
	mustTake(t, a, Car, "F1-3")

	// Case 2: no medium spot is free, so the car gets the nearest large spot.
	mustTake(t, a, Car, "F0-4")
	mustTake(t, a, Truck, "F1-4")

	// Case 3: no large spot is free. Small spots do not help a truck.
	if s, ok := a.Take(Truck); ok {
		t.Fatalf("truck got %s; want no spot", s.ID)
	}

	// Case 4: the car in F0-4 leaves. F0-4 goes back to the large heap.
	a.Release(spot("F0-4"))
	mustTake(t, a, Truck, "F0-4")
}

func TestMotorcycleFallsThroughSizes(t *testing.T) {
	a := NewNearestFit(layout())
	for _, want := range []SpotID{"F0-1", "F1-1", "F0-2", "F0-3", "F1-2", "F1-3", "F0-4", "F1-4"} {
		mustTake(t, a, Motorcycle, want)
	}
	if _, ok := a.Take(Motorcycle); ok {
		t.Fatal("ninth motorcycle got a spot in an eight-spot lot")
	}
}

func TestReleaseTwiceDoesNotDuplicate(t *testing.T) {
	a := NewNearestFit(layout())
	s, _ := a.Take(Truck)
	a.Release(s)
	a.Release(s) // a bug in the caller; ignored
	a.Release(Spot{ID: "nowhere", Size: Large})
	mustTake(t, a, Truck, s.ID)
	mustTake(t, a, Truck, "F1-4")
	if got, ok := a.Take(Truck); ok {
		t.Fatalf("third truck got %s; only two large spots exist", got.ID)
	}
}

func TestFreeCounts(t *testing.T) {
	a := NewNearestFit(layout())
	mustTake(t, a, Car, "F0-2")
	mustTake(t, a, Truck, "F0-4")
	mustTake(t, a, Truck, "F1-4")
	want := []Count{
		{0, Small, 1}, {0, Medium, 1}, {0, Large, 0},
		{1, Small, 1}, {1, Medium, 2}, {1, Large, 0},
	}
	got := a.Free()
	if len(got) != len(want) {
		t.Fatalf("Free() = %v; want %v", got, want)
	}
	for i := range want {
		if got[i] != want[i] {
			t.Fatalf("Free() = %v; want %v", got, want)
		}
	}
}
