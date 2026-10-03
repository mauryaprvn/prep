package ridehailing

import (
	"sync"
	"time"
)

// Rates is the price list for one vehicle type, in paise. Immutable.
type Rates struct {
	Base, PerKm, PerMin, Minimum, CancelFee Money
}

// RateCard prices a route for each vehicle type.
type RateCard map[VehicleType]Rates

func (rc RateCard) Price(v VehicleType, r Route, surgeBP int64) Fare {
	rt := rc[v]
	f := Fare{
		Base:     rt.Base,
		Distance: rt.PerKm * Money(r.Meters) / 1000,
		Time:     rt.PerMin * Money(r.Duration/time.Second) / 60,
		SurgeBP:  surgeBP,
	}
	sub := int64(f.Base + f.Distance + f.Time)
	// paise × basis points / 1,000,000 is rupees. Add half a rupee first, so
	// the division rounds to the nearest rupee: one rounding step for the total.
	total := Money((sub*surgeBP + 500_000) / 1_000_000 * 100)
	f.Total = max(total, rt.Minimum)
	return f
}

func (rc RateCard) CancelFee(v VehicleType) Money { return rc[v].CancelFee }

// SurgeTable holds one multiplier for each cell. A pricing job writes it about
// once a minute; RideService only reads it.
type SurgeTable struct {
	mu   sync.RWMutex
	grid Grid
	bp   map[Cell]int64
}

func NewSurgeTable(g Grid) *SurgeTable {
	return &SurgeTable{grid: g, bp: make(map[Cell]int64)}
}

func (t *SurgeTable) Set(c Cell, bp int64) {
	t.mu.Lock()
	defer t.mu.Unlock()
	t.bp[c] = bp
}

func (t *SurgeTable) Multiplier(at Point) int64 {
	t.mu.RLock()
	defer t.mu.RUnlock()
	if bp, ok := t.bp[t.grid.CellOf(at)]; ok {
		return bp
	}
	return 10_000
}
