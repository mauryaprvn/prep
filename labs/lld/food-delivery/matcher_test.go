package fooddelivery

import (
	"slices"
	"testing"
	"time"
)

func TestJustInTime(t *testing.T) {
	m := JustInTime{Routes: fakeRoutes{eta: map[Point]time.Duration{
		raviAt: 3 * time.Minute, meenaAt: 12 * time.Minute, faridAt: 20 * time.Minute,
	}}}
	all := []Candidate{{"farid", faridAt}, {"ravi", raviAt}, {"meena", meenaAt}}
	tests := []struct {
		name  string
		ready time.Duration // food ready this long after noon
		free  []Candidate
		want  []CourierID
	}{
		// Case 1: the food is ready, so the earliest arrival wins.
		{"food waits", 0, all, []CourierID{"ravi", "meena", "farid"}},
		// Case 2: Ravi and Meena both pick up at 12:15; Meena waits 3 min, Ravi 12.
		{"couriers wait", 15 * time.Minute, all, []CourierID{"meena", "ravi", "farid"}},
		// Case 3: Meena picks up at 12:15, Farid at 12:20.
		{"on time beats late", 15 * time.Minute, all[:1:1], []CourierID{"farid"}},
		{"on time beats late", 15 * time.Minute, []Candidate{all[0], all[2]}, []CourierID{"meena", "farid"}},
		// Equal pickup and equal wait: the courier ID decides, so tests are stable.
		{"tie", 0, []Candidate{{"b", raviAt}, {"a", raviAt}}, []CourierID{"a", "b"}},
		{"none", 0, nil, []CourierID{}},
	}
	for _, tc := range tests {
		got := m.Rank(spiceAt, noon.Add(tc.ready), noon, tc.free)
		if !slices.Equal(got, tc.want) {
			t.Errorf("%s: got %v, want %v", tc.name, got, tc.want)
		}
	}
}

func TestStandardRefund(t *testing.T) {
	b := Bill{Items: 44000, DeliveryFee: 4000, Total: 48000}
	tests := []struct {
		st   OrderState
		by   Party
		want Money
	}{
		{Pending, BySystem, 0},
		{Placed, ByCustomer, 48000},
		{Placed, ByRestaurant, 48000},
		{Placed, BySystem, 48000},
		{Preparing, ByCustomer, 4000},
		{Ready, ByCustomer, 4000},
		{Preparing, ByRestaurant, 48000},
		{Ready, BySystem, 48000},
	}
	for _, tc := range tests {
		if got := (StandardRefund{}).Refund(tc.st, tc.by, b); got != tc.want {
			t.Errorf("Refund(%v, %v) = %d, want %d", tc.st, tc.by, got, tc.want)
		}
	}
}
