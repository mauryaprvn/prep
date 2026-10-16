package parkinglot

import "time"

// Day is the period of the daily cap.
const Day = 24 * time.Hour

// Tariff charges each started hour, with free minutes and a cap per 24 hours.
type Tariff struct {
	FreeFor  time.Duration // a stay of this length or less is free
	PerHour  map[VehicleType]Money
	DailyCap map[VehicleType]Money
}

// Fee charges each started hour at the hourly rate. Each full day costs
// DailyCap, and the hours after the last full day cost at most DailyCap.
func (t Tariff) Fee(v Vehicle, in, out time.Time) Money {
	stay := out.Sub(in)
	if stay <= t.FreeFor {
		return 0
	}
	rate, dayCap := t.PerHour[v.Type], t.DailyCap[v.Type]
	days := Money(stay / Day)
	hours := Money((stay%Day + time.Hour - 1) / time.Hour) // started hours after the last full day
	return days*dayCap + min(hours*rate, dayCap)
}
