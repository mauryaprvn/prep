package ridehailing

import (
	"errors"
	"time"
)

type (
	RiderID  string
	DriverID string
	RideID   string
	OfferID  string
)

// Money is an amount in paise. ₹1 is 100 paise, so every amount is an integer.
type Money int64

type VehicleType int

const (
	Mini VehicleType = iota + 1
	Sedan
	SUV
)

// RideState is the state of one ride. The note draws it as the ride state machine.
type RideState int

const (
	Matching      RideState = iota + 1 // the dispatch round looks for a driver
	Assigned                           // a driver accepted and drives to the pickup
	Arrived                            // the driver waits at the pickup
	OnTrip                             // the rider is in the car; the meter runs
	Completed                          // the fare is final
	Cancelled                          // the rider or the driver ended the ride
	NoDriverFound                      // no driver accepted before the match deadline
)

func (s RideState) String() string {
	return [...]string{"?", "Matching", "Assigned", "Arrived", "OnTrip", "Completed", "Cancelled", "NoDriverFound"}[s]
}

// DriverStatus says whether the dispatcher may offer a ride to a driver.
type DriverStatus int

const (
	Offline   DriverStatus = iota // not in the index
	Available                     // may get an offer
	Offered                       // holds one open offer; gets no second offer
	OnRide                        // assigned to one ride, from accept to the end of the ride
)

func (s DriverStatus) String() string {
	return [...]string{"Offline", "Available", "Offered", "OnRide"}[s]
}

type PaymentStatus int

const (
	NothingDue PaymentStatus = iota
	Due                      // the charge has not succeeded yet
	Paid
)

// Point is a position in meters east (X) and north (Y) of the city origin.
// The API edge projects GPS latitude and longitude to a Point.
type Point struct{ X, Y int }

// Route is a road distance and a drive time. Immutable.
type Route struct {
	Meters   int
	Duration time.Duration
}

// Fare is a price breakdown. Immutable. SurgeBP is in basis points: 10000 is 1.0x.
type Fare struct {
	Base, Distance, Time Money
	SurgeBP              int64
	Total                Money
}

// Quote is a price that a rider sees before the request. Immutable.
// A ride locks the quote, so a later surge change does not change the ride.
type Quote struct {
	ID        string
	Rider     RiderID
	Pickup    Point
	Drop      Point
	Vehicle   VehicleType
	SurgeBP   int64
	Estimate  Fare
	ExpiresAt time.Time
}

// Offer reserves one driver for one ride until ExpiresAt. Immutable.
type Offer struct {
	ID        OfferID
	Ride      RideID
	Driver    DriverID
	ExpiresAt time.Time
}

// Spot is one driver from the index, with the straight-line distance to the pickup. Immutable.
type Spot struct {
	Driver DriverID
	At     Point
	Meters float64
}

// Candidate is one driver with the drive time to the pickup. Immutable.
type Candidate struct {
	Driver DriverID
	ETA    time.Duration
}

// Ping is one GPS fix from a driver app. Immutable.
type Ping struct {
	Driver DriverID
	At     Point
	SentAt time.Time // device time; compared only with the last ping from the same device
}

type EventKind int

const (
	OfferSent       EventKind = iota + 1
	OfferClosed               // the offer expired or the ride was cancelled
	DriverAssigned            // to the rider
	DriverArrived             // to the rider
	TripStarted               // to the rider
	TripEnded                 // to the rider
	RideCancelled             // to the other party
	DriverBackedOut           // to the rider: the ride looks for another driver
	NoDriver                  // to the rider
)

// Event is one message for one app. Exactly one of Rider and Driver is set. Immutable.
type Event struct {
	Kind   EventKind
	Ride   RideID
	Rider  RiderID
	Driver DriverID
	Offer  OfferID
}

var (
	ErrNotFound     = errors.New("not found")
	ErrOfferGone    = errors.New("offer expired or withdrawn")
	ErrQuoteExpired = errors.New("quote expired")
	ErrActiveRide   = errors.New("rider already has an open ride")
	ErrWrongState   = errors.New("action not allowed in this state")
	ErrTooFar       = errors.New("driver is not at the pickup")
	ErrBusy         = errors.New("driver is on a ride")
)

// Config holds the timers and limits. Immutable after NewRideService.
type Config struct {
	OfferTimeout  time.Duration // a driver has this long to accept
	RetryInterval time.Duration // wait before the next search when no driver is free
	MatchDeadline time.Duration // a ride in Matching ends as NoDriverFound after this
	QuoteTTL      time.Duration // a quote is valid this long
	FreeCancel    time.Duration // a rider may cancel free this long after assignment
	NoShowWait    time.Duration // a driver may cancel with a fee after this wait at the pickup
	StaleAfter    time.Duration // an Available driver with no ping for this long goes Offline
	ArriveRadius  float64       // meters from the pickup that count as arrived
}

func DefaultConfig() Config {
	return Config{
		OfferTimeout:  15 * time.Second,
		RetryInterval: 5 * time.Second,
		MatchDeadline: 2 * time.Minute,
		QuoteTTL:      5 * time.Minute,
		FreeCancel:    2 * time.Minute,
		NoShowWait:    5 * time.Minute,
		StaleAfter:    60 * time.Second,
		ArriveRadius:  200,
	}
}
