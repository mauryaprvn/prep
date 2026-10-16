package parkinglot

import (
	"testing"
	"time"
)

func TestTariff(t *testing.T) {
	in := time.Date(2026, 10, 3, 10, 0, 0, 0, time.UTC)
	cases := []struct {
		v    VehicleType
		stay time.Duration
		want Money
	}{
		{Car, 10 * time.Minute, 0},
		{Car, 15 * time.Minute, 0},
		{Car, 16 * time.Minute, 50 * Rupee},
		{Car, 2 * time.Hour, 100 * Rupee},
		{Car, 2*time.Hour + time.Minute, 150 * Rupee},
		{Car, 2*time.Hour + 50*time.Minute, 150 * Rupee},
		{Car, 7 * time.Hour, 300 * Rupee},
		{Car, 24 * time.Hour, 300 * Rupee},
		{Car, 26 * time.Hour, 400 * Rupee},
		{Car, 50 * time.Hour, 700 * Rupee},
		{Motorcycle, 3 * time.Hour, 60 * Rupee},
		{Truck, 3 * time.Hour, 300 * Rupee},
	}
	for _, c := range cases {
		if got := tariff.Fee(Vehicle{"X", c.v}, in, in.Add(c.stay)); got != c.want {
			t.Errorf("Fee(%v, %v) = %d; want %d", c.v, c.stay, got, c.want)
		}
	}
}

// Lot.due depends on this: a longer stay never costs less.
func TestTariffNeverDecreases(t *testing.T) {
	in := time.Date(2026, 10, 3, 10, 0, 0, 0, time.UTC)
	for _, v := range []VehicleType{Motorcycle, Car, Truck} {
		var last Money
		for m := 0; m <= 4*24*60; m++ {
			fee := tariff.Fee(Vehicle{"X", v}, in, in.Add(time.Duration(m)*time.Minute))
			if fee < last {
				t.Fatalf("%v: fee drops from %d to %d at minute %d", v, last, fee, m)
			}
			last = fee
		}
	}
}
