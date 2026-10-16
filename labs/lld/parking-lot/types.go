package parkinglot

import (
	"errors"
	"sync"
	"time"
)

// VehicleType decides the smallest spot size that holds a vehicle.
type VehicleType uint8

const (
	Motorcycle VehicleType = iota
	Car
	Truck
)

// SpotSize is the size of a spot. A spot holds every vehicle whose smallest
// size is the same or smaller.
type SpotSize uint8

const (
	Small SpotSize = iota
	Medium
	Large
	numSizes
)

// minSize[v] is the smallest spot size that holds v.
var minSize = [...]SpotSize{Motorcycle: Small, Car: Medium, Truck: Large}

func (v VehicleType) valid() bool { return int(v) < len(minSize) }

// TicketState is the lifecycle of one visit. See the ticket state machine.
type TicketState uint8

const (
	Active TicketState = iota // vehicle inside, nothing paid
	Paying                    // a Charge call is in progress; no second payment or exit
	Paid                      // paid through PaidAt
	Closed                    // vehicle left; the spot is free again
)

// Money is an amount in paise. ₹50 is 5000.
type Money int64

const Rupee Money = 100

type SpotID string
type TicketID string

var (
	ErrInvalid  = errors.New("invalid vehicle")
	ErrFull     = errors.New("no free spot fits this vehicle")
	ErrInside   = errors.New("this plate already has an open ticket")
	ErrNoTicket = errors.New("unknown ticket")
	ErrClosed   = errors.New("ticket already used to exit")
	ErrPaying   = errors.New("a payment for this ticket is in progress")
	ErrDue      = errors.New("ticket has a fee to pay")
)

// Vehicle is immutable. The plate names it; Type decides which spots fit.
type Vehicle struct {
	Plate string
	Type  VehicleType
}

// Spot is immutable layout data. Whether a spot is free is kept by the Allocator.
type Spot struct {
	ID    SpotID
	Floor int
	Size  SpotSize
	Rank  int // order from the entrance; a lower rank is nearer
}

// Count is the number of free spots of one size on one floor. Immutable.
type Count struct {
	Floor int
	Size  SpotSize
	Free  int
}

// Allocator is called by Lot under its lock; implemented by NearestFit.
// It chooses a free spot for a vehicle type and takes the spot back at exit.
type Allocator interface {
	Take(v VehicleType) (Spot, bool)
	Release(s Spot)
	Free() []Count
}

// Pricing is called by Lot; implemented by Tariff.
// Fee is the price of the whole stay. It never decreases as out grows.
type Pricing interface {
	Fee(v Vehicle, in, out time.Time) Money
}

// Payments is called by Lot.Pay without the lock; implemented by a card or cash adapter.
// A second call with the same key must not charge again.
type Payments interface {
	Charge(key string, amount Money) error
}

// Clock is called by Lot; implemented by SystemClock, and by a fake clock in tests.
type Clock interface {
	Now() time.Time
}

// SystemClock reads the system time. time.Time keeps a monotonic reading,
// so Sub inside one process is safe from wall-clock jumps.
type SystemClock struct{}

func (SystemClock) Now() time.Time { return time.Now() }

// Ticket is one visit, from Enter to Exit.
type Ticket struct {
	ID        TicketID
	Vehicle   Vehicle
	Spot      Spot
	EnteredAt time.Time
	Paid      Money     // total paid so far
	PaidAt    time.Time // time of the last payment
	State     TicketState
}

// Lot is the aggregate root. Every change to spots and tickets goes through
// its methods, under its one lock. No I/O runs while the lock is held.
type Lot struct {
	mu         sync.Mutex
	alloc      Allocator
	pricing    Pricing
	payments   Payments
	clock      Clock
	exitWithin time.Duration // time to leave after a payment
	tickets    map[TicketID]*Ticket
	byPlate    map[string]TicketID // open tickets only
	seq        int
}
