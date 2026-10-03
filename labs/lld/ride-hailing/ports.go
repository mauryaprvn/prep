package ridehailing

import "time"

// Clock is called by RideService; implemented by RealClock and FakeClock.
type Clock interface {
	Now() time.Time
	// AfterFunc runs f on another goroutine after d. Callers never cancel it.
	AfterFunc(d time.Duration, f func())
}

// RouteEstimator is called by RideService and NearestETA, outside the lock; implemented by a maps client.
type RouteEstimator interface {
	Estimate(from, to Point) (Route, error)
}

// DriverIndex is called by RideService (writes, under its lock) and NearestETA (reads); implemented by GridIndex.
type DriverIndex interface {
	Upsert(id DriverID, v VehicleType, at Point, available bool)
	Remove(id DriverID)
	// Nearby returns up to k available drivers of type v, nearest first by straight line.
	Nearby(at Point, v VehicleType, k int) []Spot
}

// Matcher is called by RideService outside the lock; implemented by NearestETA.
// It returns available drivers for a pickup, best first. The result can be stale.
type Matcher interface {
	Rank(pickup Point, v VehicleType, skip map[DriverID]bool) []Candidate
}

// Pricer is called by RideService for a quote, a trip end and a cancel fee; implemented by RateCard.
type Pricer interface {
	Price(v VehicleType, r Route, surgeBP int64) Fare
	CancelFee(v VehicleType) Money
}

// SurgePolicy is called by RideService.Quote; implemented by SurgeTable.
type SurgePolicy interface {
	Multiplier(at Point) int64 // basis points: 10000 is 1.0x
}

// PaymentGateway is called by RideService after the lock is released; implemented by a payment provider client.
// The provider charges each key at most once.
type PaymentGateway interface {
	Charge(key string, rider RiderID, amount Money) error
}

// Notifier is called by RideService after the lock is released; implemented by a push sender.
type Notifier interface {
	Notify(e Event)
}
