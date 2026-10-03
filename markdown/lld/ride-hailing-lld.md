# Ride Hailing Service LLD

> Design a ride hailing service for one city. A rider gets a quote for a car type, then requests a ride from a pickup to a drop. The service offers the ride to one nearby driver at a time, shortest drive time first, and each offer has a 15-second timer. The driver accepts, picks the rider up and drives to the drop. The service meters the trip from GPS pings, computes the fare from a rate card and the surge, takes the payment and sends notifications. A rider or a driver can cancel.

## 1. Interview Positioning

What the interviewer grades:

- One owner for each ride and driver pair. Accept, decline, cancel and timeout change both under one lock, so no driver holds two rides.
- An offer as a reservation with a deadline. The `ExpiresAt` field decides a late accept; the timer only cleans up, and a stale timer does nothing.
- Explicit state machines for the ride and for the dispatch round, with guards on each transition, instead of flags such as `isAssigned`.
- A nearby search over grid cells with a correct stop rule, then a rank by drive time from the maps service.
- No slow call under the lock. The search, maps, push and payment calls run outside it, and the reservation checks the driver again under it.
- Money in integer paise, surge locked in the quote, and each charge sent with an idempotency key.

**Staff signal:** A strong answer proves, with a race test, that no order of accept, decline, cancel and timer gives one driver two rides.

## 2. What Are We Designing?

The design is the core of a ride hailing service for one city, in one process. It quotes a price, finds a driver, runs the trip, prices it and charges the rider. It leaves out ratings, pooled rides, scheduled rides and driver payouts. The maps service and the payment provider are ports. The distributed version, with sharded location data and batch assignment, is in [Ride Matching HLD](../system-design/ride-matching-hld.md).

One example runs through the note. Asha asks for a Sedan. Five drivers are near the pickup:

![Asha asks for a Sedan](assets/ride-hailing-lld/01-running-example.svg)

Ravi is the nearest free Sedan in a straight line, but Ravi is across the river. Farid gets the first offer because Farid has the shortest drive time. The service supports these actions:

| Action | What it does | Writes? |
|---|---|---|
| `Quote` | Price a trip with the current surge, and hold the price for 5 minutes. | Yes |
| `RequestRide` | Open a ride from a quote and start the search for a driver. | Yes |
| `GoOnline` / `GoOffline` | Put a driver into the search, or take the driver out. | Yes |
| `UpdateLocation` | Keep a driver's newest GPS ping. During a trip, add the distance to the meter. | Yes |
| `AcceptOffer` / `DeclineOffer` | Answer the one open offer that the driver holds. | Yes |
| `Arrive` / `StartTrip` / `EndTrip` | Move the trip forward. `EndTrip` prices the trip and charges the rider. | Yes |
| `CancelByRider` / `CancelByDriver` | End the ride, or send it back to the search. Some states cost a fee. | Yes |
| `Ride` | Return a copy of the ride's state, driver, open offer and fare. | No |

## 3. Glossary

| Term | Meaning in this design |
|---|---|
| Paise | The unit of `Money`. ₹1 is 100 paise, so every amount is an integer. |
| Quote | A price for one trip, with the surge multiplier of that moment. It is valid for 5 minutes. |
| Ride | One trip request, from `RequestRide` to an end state. |
| Offer | A hold on one driver for one ride until `ExpiresAt`. The driver accepts or declines it. |
| Dispatch round | The searches and offers for one ride while the ride is in `Matching`. |
| Candidate | A free driver of the correct car type near the pickup, with a drive time. |
| Skipped driver | A driver who declined, timed out or cancelled a ride. That ride never goes to that driver again. |
| Cell | One square of the city grid, 1 km on each side. |
| Ring | The cells at the same Chebyshev distance from the pickup cell. Ring 0 is the pickup cell, and ring r has 8r cells. |
| Surge multiplier | A factor on the fare when demand is high in a cell, in basis points. 13000 is 1.3x. |
| Meter | The distance that the driver drives during the trip, added up from GPS pings. |
| Free-cancel window | The 2 minutes after assignment in which a rider can cancel with no fee. |
| No-show wait | The 5 minutes that a driver waits at the pickup before a cancel with a fee is allowed. |
| Effect | A call that the service makes after it releases the lock: a push, a search or a charge. |
| Stale timer | A timer callback for an offer that is already closed. It changes nothing. |

## 4. Clarifying Questions

| Question | What it changes |
|---|---|
| Offer to one driver at a time, or to many at once? | One at a time, 15 s each. A ride holds at most one open offer, and a driver holds at most one. |
| Is the best driver the nearest in a straight line? | No. The grid finds candidates by straight line; the maps service ranks them by drive time. This adds the `RouteEstimator` port and a fallback speed. |
| Is the price fixed at request time, or metered? | Metered distance and time, with the surge locked in the quote. A fixed upfront price needs a detour rule; see Extension Points. |
| What happens when no driver accepts? | The round searches again every 5 s until a 2-minute deadline, then the ride ends as `NoDriverFound`. This adds the `Waiting` state. |
| Can a driver cancel after accept? | Yes. The ride goes back to `Matching`, skips that driver, and the deadline starts again. After the no-show wait, the ride ends with a fee. |
| When does a rider cancel cost money? | After the free-cancel window, 2 minutes from assignment. This adds the `Charge` field and the payment path to cancels. |
| Can one rider have two open rides? | No. `Rider.Active` blocks a second request. |
| Do the apps retry requests? | Yes. The quote ID makes `RequestRide` idempotent, the offer and cancel calls are safe to repeat, and the ride ID is the payment key. |
| How much load? | One city: up to 50,000 online drivers with a ping every 4 s, about 12,500 pings per second. One lock per city carries that; see Concurrency Model. |
| Does the service compute surge? | No. A surge job writes one multiplier per cell, and the service reads it. This adds the `SurgePolicy` port. |

**Assumptions:** one city in one process; positions in meters on a city grid, converted from latitude and longitude at the API edge; a maps service gives drive times; the payment provider charges each idempotency key once; one car type for each request.

## 5. Requirements and Use Cases

| Requirement | Primary use case | Observable result |
|---|---|---|
| Price before the request | Asha asks for a Sedan from the pickup to the drop, at 1.3x surge. | A quote of ₹277 for 8.2 km and 24 min, valid for 5 minutes. |
| Offer to the best driver | Asha requests the ride. | Farid gets the offer. Farid is 4 min away, and Ravi is 9 min away across the river. |
| Move on after no answer | Farid does not answer in 15 s. | Farid is free again, and Meena gets the offer. This ride never goes to Farid again. |
| One driver for each ride | Meena accepts. | The ride is `Assigned`. Meena is `OnRide` and gets no other offer. |
| Reject a late accept | Farid taps accept at 15.2 s. | `ErrOfferGone`. The ride does not get two drivers. |
| Run and price the trip | The driver arrives, starts, drives 8.2 km in 24 min, and ends the trip. | The fare is ₹277 at the quote's surge, and the rider is charged once. |
| No driver | Nobody accepts for 2 minutes. | The ride ends as `NoDriverFound`, and Asha can request again. |
| Rider cancel | Asha cancels 3 minutes after assignment. | The driver is free, and Asha pays the ₹50 cancel fee. |
| Driver cancel | Farid cancels on the way to the pickup. | The ride searches again and skips Farid. |
| Safe retry | The rider app sends `RequestRide` two times. | One ride and one search. |

## 6. How We Derive the Entities

**Nouns:** city, rider, quote, car type, ride, pickup, drop, nearby driver, drive time, offer, timer, driver, trip, gps ping, fare, rate card, surge, payment, notification, cancel.

| Noun | Becomes | Reason |
|---|---|---|
| City | Value Object → `Grid` | The service runs one city, so the city is only its grid of cells. No `City` type. |
| Rider | Entity → `Rider` | Has an identity and at most one open ride. The ride holds the trip data, so `Rider` stays small. |
| Quote | Value Object → `Quote` | Immutable price terms. The ride keeps a copy, so a later surge change cannot change the ride. |
| Car type | Attribute → `Quote.Vehicle` | An enum on the quote and on `Driver.Vehicle`. The search filters on it. |
| Ride | Entity → `Ride` | Has an ID and a lifecycle from request to an end state. It owns the open offer and the meter. |
| Pickup | Attribute → `Quote.Pickup` | A `Point` inside the quote. |
| Drop | Attribute → `Quote.Drop` | A `Point` inside the quote. |
| Nearby driver | Interface → `DriverIndex` | A port with a grid implementation. Its data comes from pings and status changes, so it is a derived read model. |
| Drive time | Interface → `RouteEstimator` | A port to the maps service. Tests replace it with a fake. |
| Offer | Value Object → `Offer` | Never changes. A new offer replaces the old one, and the ID lets a late answer or a stale timer see that its offer is closed. |
| Timer | Interface → `Clock` | A port. Production uses `time.AfterFunc`; tests use a fake clock that fires timers on demand. |
| Driver | Entity → `Driver` | Has an identity, a position and a dispatch status that changes over time. |
| Trip | Synonym → `Ride` | The part of the ride from `StartTrip` to `EndTrip`. One name for one concept. |
| GPS ping | Event → `Ping` | An immutable record from the driver app. The service keeps only the newest ping for each driver. |
| Fare | Value Object → `Fare` | Base, distance, time, surge and total in paise. Immutable once computed. |
| Rate card | Interface → `Pricer` | A strategy: per-city prices, airport flat fares and upfront prices are new types. |
| Surge | Interface → `SurgePolicy` | A port. A surge job writes the multipliers; the service only reads them. |
| Payment | Interface → `PaymentGateway` | A port. The provider moves the money; the ride keeps only `Charge` and `Payment`. |
| Notification | Interface → `Notifier` | A port for pushes to the apps, called after the lock is released. |
| Cancel | Attribute → `Ride.State` | A cancel is a transition to `Cancelled` or back to `Matching`. The state and the charge record it. |

`Matcher` comes from a requirement. The rule that picks a driver will change, so it sits behind an interface.

**Responsibilities:** each type that the design keeps, with its one responsibility.

```text
RideService     owns the rides, drivers and riders of one city under one lock; runs both state machines
Ride            one request from quote to end state; holds the open offer, the skipped drivers and the meter
Driver          one driver: car type, position, dispatch status and current ride
Rider           one rider: at most one open ride
Quote           locked price terms: pickup, drop, car type, surge and estimate
Offer           one driver held for one ride until ExpiresAt
Fare            a price breakdown in paise
Rates           the prices for one car type
Route           a road distance and a drive time
Point           a position in meters on the city grid
Grid            cuts the city into cells of one size
Cell            one grid square
Spot            one driver from the index, with the straight-line distance
Candidate       one driver with the drive time to the pickup
Ping            one GPS fix from a driver app
Event           one message for one app
RideView        a read-only copy of a ride
Config          the timers and limits
DriverIndex     finds free drivers of a car type near a point
GridIndex       DriverIndex over a map of cells, with a ring search
Matcher         ranks candidates for a pickup, best first
NearestETA      Matcher: K nearest by straight line, then sorted by drive time
RouteEstimator  gives the road distance and drive time between two points
Pricer          turns a route and a surge into a fare, and gives the cancel fee
RateCard        Pricer with one Rates entry for each car type
SurgePolicy     gives the surge multiplier for a point
SurgeTable      SurgePolicy with one multiplier for each cell
PaymentGateway  charges a rider once for each key
Notifier        sends events to the rider and driver apps
Clock           gives the time and runs timers
RealClock       Clock over the time package
FakeClock       Clock for tests; time moves only on Advance or Jump
```

## 7. Core Types

The full code, with a test for each example in this note, is in [labs/lld/ride-hailing](../../labs/lld/ride-hailing/). Run it with `go test -race ./...`.

### Primitives and Enums

```go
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

// DriverStatus says whether the dispatcher may offer a ride to a driver.
type DriverStatus int

const (
	Offline   DriverStatus = iota // not in the index
	Available                     // may get an offer
	Offered                       // holds one open offer; gets no second offer
	OnRide                        // assigned to one ride, from accept to the end of the ride
)

type PaymentStatus int

const (
	NothingDue PaymentStatus = iota
	Due                      // the charge has not succeeded yet
	Paid
)

type EventKind int

const (
	OfferSent EventKind = iota + 1
	OfferClosed     // the offer expired or the ride was cancelled
	DriverAssigned
	DriverArrived
	TripStarted
	TripEnded
	RideCancelled
	DriverBackedOut // the ride looks for another driver
	NoDriver
)
```

### Value Types

```go
// Point is a position in meters east (X) and north (Y) of the city origin.
// The API edge projects GPS latitude and longitude to a Point. Immutable.
type Point struct{ X, Y int }

// Grid cuts the city into square cells of Size meters. Immutable.
type Grid struct{ Size int }

// Cell is one grid square. Cell{0, 0} holds X and Y in [0, Size). Immutable.
type Cell struct{ X, Y int }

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

// Rates is the price list for one vehicle type, in paise. Immutable.
type Rates struct {
	Base, PerKm, PerMin, Minimum, CancelFee Money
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

// Event is one message for one app. Exactly one of Rider and Driver is set. Immutable.
type Event struct {
	Kind   EventKind
	Ride   RideID
	Rider  RiderID
	Driver DriverID
	Offer  OfferID
}

// RideView is a copy of a ride's public fields. Immutable.
type RideView struct {
	ID      RideID
	State   RideState
	Driver  DriverID // the assigned driver
	Offer   Offer    // the open offer; zero when there is none
	Fare    Fare
	Charge  Money
	Payment PaymentStatus
}

// Config holds the timers and limits. Immutable after NewRideService.
type Config struct {
	OfferTimeout  time.Duration // 15 s: a driver has this long to accept
	RetryInterval time.Duration // 5 s: wait before the next search when no driver is free
	MatchDeadline time.Duration // 2 min: a ride in Matching ends as NoDriverFound after this
	QuoteTTL      time.Duration // 5 min: a quote is valid this long
	FreeCancel    time.Duration // 2 min: a rider may cancel free this long after assignment
	NoShowWait    time.Duration // 5 min: a driver may cancel with a fee after this wait at the pickup
	StaleAfter    time.Duration // 60 s: an Available driver with no ping for this long goes Offline
	ArriveRadius  float64       // 200 m: the distance from the pickup that counts as arrived
}
```

### Interfaces

```go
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
```

### Entities

```go
// Ride is one trip request, from the quote to the payment.
type Ride struct {
	ID      RideID
	Rider   RiderID
	Quote   Quote    // locked terms: pickup, drop, vehicle and surge
	State   RideState
	Driver  DriverID // the assigned driver, from Assigned on
	Fare    Fare
	Charge  Money    // the amount due: the fare or a cancel fee
	Payment PaymentStatus

	offer          *Offer            // the open offer while Matching
	declined       map[DriverID]bool // skipped drivers: this ride never goes to them again
	deadline       time.Time         // Matching ends as NoDriverFound after this
	retryScheduled bool
	assignedAt     time.Time
	arrivedAt      time.Time
	startedAt      time.Time
	meters         float64 // distance driven while OnTrip
}

// Driver is one driver account and its dispatch status.
type Driver struct {
	ID       DriverID
	Vehicle  VehicleType
	Status   DriverStatus
	At       Point
	Ride     RideID    // the ride offered or assigned; empty when Available
	lastSent time.Time // device time of the last ping that was kept
	seen     time.Time // server time of the last ping
}

// Rider is one rider account.
type Rider struct {
	ID     RiderID
	Active RideID // empty when the rider has no open ride
}

// RideService owns every ride, driver and rider in one city. One mutex guards
// all of them, because accept and cancel change a ride and a driver together.
type RideService struct {
	mu      sync.Mutex
	rides   map[RideID]*Ride
	drivers map[DriverID]*Driver
	riders  map[RiderID]*Rider
	quotes  map[string]Quote
	byQuote map[string]RideID // quote ID to ride ID, for safe retries
	seq     int

	cfg     Config
	clock   Clock
	index   DriverIndex
	matcher Matcher
	routes  RouteEstimator
	pricer  Pricer
	surge   SurgePolicy
	pay     PaymentGateway
	notify  Notifier
}
```

## 8. Entity and Communication Diagram

```mermaid
classDiagram
    direction TB
    %% ── Interfaces ──
    class Clock {
        <<interface>>
        +Now() Time
        +AfterFunc(d Duration, f func) void
    }
    class RouteEstimator {
        <<interface>>
        +Estimate(from Point, to Point) (Route, error)
    }
    class DriverIndex {
        <<interface>>
        +Upsert(id DriverID, v VehicleType, at Point, available bool) void
        +Remove(id DriverID) void
        +Nearby(at Point, v VehicleType, k int) []Spot
    }
    class Matcher {
        <<interface>>
        +Rank(pickup Point, v VehicleType, skip map) []Candidate
    }
    class Pricer {
        <<interface>>
        +Price(v VehicleType, r Route, surgeBP int64) Fare
        +CancelFee(v VehicleType) Money
    }
    class SurgePolicy {
        <<interface>>
        +Multiplier(at Point) int64
    }
    class PaymentGateway {
        <<interface>>
        +Charge(key string, rider RiderID, amount Money) error
    }
    class Notifier {
        <<interface>>
        +Notify(e Event) void
    }
    %% ── Concrete classes ──
    class RideService {
        -mu sync.Mutex
        -rides map of RideID to Ride
        -drivers map of DriverID to Driver
        -riders map of RiderID to Rider
        -quotes map of string to Quote
        -cfg Config
        +Quote(rider RiderID, pickup Point, drop Point, v VehicleType) (Quote, error)
        +RequestRide(quoteID string) (RideID, error)
        +GoOnline(id DriverID, at Point) error
        +GoOffline(id DriverID) error
        +UpdateLocation(p Ping) error
        +AcceptOffer(id DriverID, o OfferID) error
        +DeclineOffer(id DriverID, o OfferID) error
        +Arrive(id DriverID, ride RideID) error
        +StartTrip(id DriverID, ride RideID) error
        +EndTrip(id DriverID, ride RideID) (Fare, error)
        +CancelByRider(rider RiderID, ride RideID) error
        +CancelByDriver(id DriverID, ride RideID) error
        +SweepStale() void
        +RetryPayments() void
        +Ride(id RideID) (RideView, error)
    }
    class GridIndex {
        -mu sync.RWMutex
        -grid Grid
        -maxRing int
        -cells map of Cell to drivers
        -where map of DriverID to Cell
        +Upsert(id DriverID, v VehicleType, at Point, available bool) void
        +Remove(id DriverID) void
        +Nearby(at Point, v VehicleType, k int) []Spot
    }
    class NearestETA {
        +Index DriverIndex
        +Routes RouteEstimator
        +K int
        +Speed float64
        +Rank(pickup Point, v VehicleType, skip map) []Candidate
    }
    class RateCard {
        -rates map of VehicleType to Rates
        +Price(v VehicleType, r Route, surgeBP int64) Fare
        +CancelFee(v VehicleType) Money
    }
    class SurgeTable {
        -mu sync.RWMutex
        -grid Grid
        -bp map of Cell to int64
        +Set(c Cell, bp int64) void
        +Multiplier(at Point) int64
    }
    class RealClock {
        +Now() Time
        +AfterFunc(d Duration, f func) void
    }
    class FakeClock {
        -now Time
        -timers list of due callbacks
        +Now() Time
        +AfterFunc(d Duration, f func) void
        +Advance(d Duration) void
        +Jump(d Duration) void
    }
    %% ── Entities ──
    class Ride {
        +ID RideID
        +Rider RiderID
        +Quote Quote
        +State RideState
        +Driver DriverID
        +Fare Fare
        +Charge Money
        +Payment PaymentStatus
        -offer Offer
        -declined map of DriverID to bool
        -deadline Time
        -meters float64
    }
    class Driver {
        +ID DriverID
        +Vehicle VehicleType
        +Status DriverStatus
        +At Point
        +Ride RideID
        -lastSent Time
        -seen Time
    }
    class Rider {
        +ID RiderID
        +Active RideID
    }
    %% ── Value types ──
    class Quote {
        +ID string
        +Rider RiderID
        +Pickup Point
        +Drop Point
        +Vehicle VehicleType
        +SurgeBP int64
        +Estimate Fare
        +ExpiresAt Time
    }
    class Offer {
        +ID OfferID
        +Ride RideID
        +Driver DriverID
        +ExpiresAt Time
    }
    class Fare {
        +Base Money
        +Distance Money
        +Time Money
        +SurgeBP int64
        +Total Money
    }
    class Rates {
        +Base Money
        +PerKm Money
        +PerMin Money
        +Minimum Money
        +CancelFee Money
    }
    class Route {
        +Meters int
        +Duration Duration
    }
    class Point {
        +X int
        +Y int
    }
    class Grid {
        +Size int
        +CellOf(p Point) Cell
    }
    class Cell {
        +X int
        +Y int
    }
    class Spot {
        +Driver DriverID
        +At Point
        +Meters float64
    }
    class Candidate {
        +Driver DriverID
        +ETA Duration
    }
    class Ping {
        +Driver DriverID
        +At Point
        +SentAt Time
    }
    class Event {
        +Kind EventKind
        +Ride RideID
        +Rider RiderID
        +Driver DriverID
        +Offer OfferID
    }
    class RideView {
        +ID RideID
        +State RideState
        +Driver DriverID
        +Offer Offer
        +Fare Fare
        +Payment PaymentStatus
    }
    class Config {
        +OfferTimeout Duration
        +RetryInterval Duration
        +MatchDeadline Duration
        +FreeCancel Duration
        +NoShowWait Duration
        +StaleAfter Duration
    }
    %% ── Realizations ──
    GridIndex ..|> DriverIndex
    NearestETA ..|> Matcher
    RateCard ..|> Pricer
    SurgeTable ..|> SurgePolicy
    RealClock ..|> Clock
    FakeClock ..|> Clock
    %% ── Aggregations ──
    RideService o-- "1" Clock
    RideService o-- "1" DriverIndex
    RideService o-- "1" Matcher
    RideService o-- "1" RouteEstimator
    RideService o-- "1" Pricer
    RideService o-- "1" SurgePolicy
    RideService o-- "1" PaymentGateway
    RideService o-- "1" Notifier
    NearestETA o-- "1" DriverIndex
    NearestETA o-- "1" RouteEstimator
    %% ── Compositions ──
    RideService "1" *-- "*" Ride
    RideService "1" *-- "*" Driver
    RideService "1" *-- "*" Rider
    RideService "1" *-- "1" Config
    Ride "1" *-- "1" Quote : locked copy
    Ride "1" *-- "0..1" Offer : open offer
    Ride "1" *-- "1" Fare
    Quote "1" *-- "1" Fare : estimate
    RateCard "1" *-- "*" Rates
    GridIndex "1" *-- "1" Grid
    SurgeTable "1" *-- "1" Grid
    %% ── Associations ──
    Ride "*" --> "0..1" Driver : Driver ID
    Driver "*" --> "0..1" Ride : Ride ID
    Rider "1" --> "0..1" Ride : Active
    %% ── Dependencies ──
    RideService ..> Ping : UpdateLocation
    RideService ..> Event : Notify
    RideService ..> RideView : Ride
    DriverIndex ..> Spot : Nearby
    Matcher ..> Candidate : Rank
    RouteEstimator ..> Route : Estimate
    Grid ..> Cell : CellOf
    Quote ..> Point : pickup and drop
```

## 9. Design Patterns Used

| Pattern | Where | Why it fits |
|---|---|---|
| Strategy | `Matcher`: `NearestETA` | The rule that picks a driver will change. Dispatch calls `Rank`, then checks each result under the lock, whatever the rule is. |
| Strategy | `Pricer`: `RateCard` | City prices, airport flat fares and upfront prices are new types. `Quote`, `EndTrip` and the cancels call `Price` and `CancelFee` the same way. |
| Adapter | `RouteEstimator`, `PaymentGateway`, `Notifier`, `Clock`, `SurgePolicy` | Each slow or external system is behind one interface. Tests use fakes, and `FakeClock` makes every timer test exact. |
| Observer | `Notifier` | The apps learn about changes. A push runs after the lock, so a failed push cannot undo a state change. |
| Optimistic concurrency | `RideService.dispatch`, `Matcher` | The search reads a copy without the lock and can be stale. The reserve step checks `Available` again under the lock, so the stale result cannot double-book a driver. |

### SOLID in This Design

**Single Responsibility:** `GridIndex` changes when the spatial structure changes; `NearestETA` when the rank rule changes; `RateCard` when prices change; `RideService` when the ride or offer rules change; `Notifier` when push channels change.

**Open/Closed:** a rule that prefers drivers with fewer trips today is a new `Matcher`. An H3 or quadtree index is a new `DriverIndex`. An airport flat fare is a new `Pricer`. `RideService` does not change for any of them.

**Liskov Substitution:** every `Matcher` returns only drivers of the requested car type, best first, and never reserves one; `RideService` checks each result again. Every `DriverIndex.Nearby` returns at most k drivers, nearest first. Every `Pricer` returns a whole-rupee total that is at least the minimum.

**Interface Segregation:** `DriverIndex` has a write side (`Upsert`, `Remove`) for `RideService` and a read side (`Nearby`) for `NearestETA`. If the surge job needs a free-driver count per cell, split it into `DriverWriter` and `DriverFinder`. If cancel rules grow, for example a fee per minute of wait, move `CancelFee` out of `Pricer` into a `CancelPolicy`.

**Dependency Inversion:** `NewRideService` gets every port in a `Deps` struct. No method calls `time.Now`, `time.AfterFunc` or a port constructor. All time comes through `Clock`, which is why the tests can put an accept 1 ms after a deadline.

## 10. Conceptual Foundations

### State machine with guards

A state machine has a finite set of states, a set of events, and a rule for each pair: the next state, or a rejection. A guard is a condition on the event that picks one of two transitions, for example `CancelByRider [more than 2 min after assignment]`. An end state accepts no event that changes it.

The naive model is a set of flags: `isAssigned`, `isCancelled`, `driverID != ""`. Three flags have eight combinations, and only some are legal. Each method must then check the flags in its own way, and a missed check makes "cancelled but still assigned" possible. One enum makes the illegal combinations impossible to store.

In Go, each method is a `switch` on `r.State`. A retry that finds the ride already in the target state returns `nil`. An event in a wrong state returns `ErrWrongState`.

### Reservation with a deadline

An offer has three properties. It is exclusive: one open offer for each ride and for each driver. It has an end time: `ExpiresAt`. It closes exactly one time: by accept, decline, timeout, offline or cancel.

Assignment with no offer gives the ride to a driver who is away from the phone. An offer that only a timer can close fails the other way: Go runs the timer callback on its own goroutine, and that goroutine can run after a 15.2 s accept. So the offer stores its deadline, and `AcceptOffer` compares the clock with it. The timer callback only does the cleanup. It carries the offer ID, and it does nothing when the ride's open offer has a different ID.

### Uniform grid index

The grid cuts the city into square cells of one size. A point belongs to cell `(floor(x / size), floor(y / size))`. Ring r around a cell is the 8r cells at Chebyshev distance r. Each driver is in exactly one cell, so a move is a delete from one map and an insert into another.

A scan of every online driver costs one distance check per driver in the city for each search. The grid reads only the cells near the pickup. A quadtree or H3 fits better when density changes a lot across the city; that is an HLD choice, and here it is a new `DriverIndex`.

`GridIndex` holds two maps. `cells` maps a cell to its drivers, and `where` maps a driver to its cell, so an update finds the old cell in one lookup.

### One lock, effects after unlock

All state of one city is behind one mutex. Each method checks its guards, changes the state, and adds slow work to a list of effects. The effects run after the unlock:

```go
// effects holds calls that must run after the lock is released.
type effects []func()

func (fx *effects) add(f func()) { *fx = append(*fx, f) }

// locked runs fn under the lock, then runs the effects that fn added.
func (s *RideService) locked(fn func(fx *effects) error) error {
	var fx effects
	s.mu.Lock()
	err := fn(&fx)
	s.mu.Unlock()
	for _, f := range fx {
		f()
	}
	return err
}
```

Each state change happens inside one `locked` call. A push, a search or a charge never runs with the lock held, and a method that returns an error adds no effects. `tell(e)` returns a function that calls `Notify(e)`, so a push can be an effect.

## 11. External Inputs

| Signal | Becomes |
|---|---|
| GPS fix from the driver app, every 4 s | `Ping` → `UpdateLocation` |
| Driver taps "go online" or "go offline" | `GoOnline(id, at)` / `GoOffline(id)` |
| Driver taps accept or decline on a pushed offer | `AcceptOffer` / `DeclineOffer` with the `OfferID` from the push |
| Rider confirms the price | `RequestRide(quoteID)` |
| No ping from an `Available` driver for 60 s | `SweepStale` sets the driver `Offline` |
| A timer goroutine runs | `expire(rideID, offerID)` or `retry(rideID)` |

```go
// Ping is one GPS fix from a driver app.
type Ping struct {
	Driver DriverID
	At     Point     // meters on the city grid; the API edge projects latitude and longitude
	SentAt time.Time // device time; compared only with the last ping from the same device
}
```

Pings come over a mobile network, so they can arrive late, two times, or out of order. `UpdateLocation` keeps a ping only if its `SentAt` is after the last kept ping from that device. The compare uses device time against device time, so a wrong phone clock does not matter. During a trip, each kept ping adds the straight line from the last position to the meter:

```go
func (s *RideService) UpdateLocation(p Ping) error {
	return s.locked(func(*effects) error {
		d := s.drivers[p.Driver]
		if d == nil {
			return ErrNotFound
		}
		if d.Status == Offline {
			return ErrWrongState
		}
		if !p.SentAt.After(d.lastSent) {
			return nil // a late or repeated ping: drop it
		}
		if r := s.rides[d.Ride]; r != nil && r.State == OnTrip {
			r.meters += dist(d.At, p.At)
		}
		d.At, d.lastSent, d.seen = p.At, p.SentAt, s.clock.Now()
		s.index.Upsert(d.ID, d.Vehicle, d.At, d.Status == Available)
		return nil
	})
}
```

A phone with no battery sends nothing, so no event says that the driver left. `SweepStale` runs from a ticker and takes `Available` drivers with no ping for `StaleAfter` out of the index. A driver with an open offer is not swept; the offer timer handles that driver.

The adapters are small. `RealClock` wraps `time.Now` and `time.AfterFunc`. In tests, `FakeClock` moves only when the test calls `Advance`, and it runs due timers in time order on the test goroutine. `Jump` moves the time and runs no timer, which models a late timer goroutine. A fake `RouteEstimator` returns fixed drive times, so Ravi is always 9 minutes away.

## 12. State Machine: Ride

![State machine: Ride](assets/ride-hailing-lld/02-ride-state-machine.svg)

| From | Event | Guard | To | Effect |
|---|---|---|---|---|
| [*] | RequestRide | quote not expired; rider has no open ride | Matching | lock the quote; start the dispatch round |
| Matching | AcceptOffer | offer open; now before ExpiresAt | Assigned | driver OnRide; tell rider |
| Matching | search done | match deadline passed | NoDriverFound | free rider; tell rider |
| Matching | CancelByRider | | Cancelled | withdraw the offer; free driver; no fee |
| Assigned | Arrive | driver within 200 m of the pickup | Arrived | tell rider |
| Assigned | CancelByRider | at most 2 min after assignment | Cancelled | free driver; tell driver |
| Assigned | CancelByRider | more than 2 min after assignment | Cancelled | free driver; charge the cancel fee |
| Assigned | CancelByDriver | | Matching | free driver; skip it; restart the deadline; search |
| Arrived | StartTrip | | OnTrip | start the meter; tell rider |
| Arrived | CancelByRider | at most 2 min after assignment | Cancelled | free driver; tell driver |
| Arrived | CancelByRider | more than 2 min after assignment | Cancelled | free driver; charge the cancel fee |
| Arrived | CancelByDriver | waited less than 5 min | Matching | free driver; skip it; restart the deadline; search |
| Arrived | CancelByDriver | waited 5 min or more | Cancelled | free driver; charge the cancel fee |
| OnTrip | EndTrip | | Completed | price from the meter and the quote's surge; free driver; charge |

A cancel during `OnTrip` returns `ErrWrongState`. The driver ends the trip, and the meter sets the fare. Each end state frees the rider, so a new request can start.

`AcceptOffer` is the transition that the concurrency design protects. It checks the offer ID, then the deadline:

```go
func (s *RideService) AcceptOffer(id DriverID, o OfferID) error {
	return s.locked(func(fx *effects) error {
		d := s.drivers[id]
		if d == nil {
			return ErrNotFound
		}
		r := s.rides[d.Ride]
		if r == nil {
			return ErrOfferGone
		}
		if r.Driver == id {
			return nil // a retry of an accept that worked
		}
		if r.offer == nil || r.offer.ID != o {
			return ErrOfferGone
		}
		now := s.clock.Now()
		if !now.Before(r.offer.ExpiresAt) {
			return ErrOfferGone // the timer is late; the deadline is not
		}
		r.offer = nil
		r.State, r.Driver, r.assignedAt = Assigned, id, now
		d.Status = OnRide
		fx.add(s.tell(Event{Kind: DriverAssigned, Ride: r.ID, Rider: r.Rider}))
		return nil
	})
}
```

`CancelByDriver` holds the two guarded rows for `Arrived`. A driver who backs out sends the ride back to the search and does not end it, so the rider keeps the request:

```go
func (s *RideService) CancelByDriver(id DriverID, rideID RideID) error {
	return s.locked(func(fx *effects) error {
		r := s.rides[rideID]
		if r == nil {
			return ErrNotFound
		}
		if r.Driver != id {
			if r.declined[id] {
				return nil // a retry of a cancel that worked
			}
			return ErrNotFound
		}
		d, now := s.drivers[id], s.clock.Now()
		switch {
		case r.State == Cancelled:
			return nil
		case r.State == Arrived && now.Sub(r.arrivedAt) >= s.cfg.NoShowWait:
			r.State = Cancelled
			s.close(r, d)
			s.bill(r, s.pricer.CancelFee(r.Quote.Vehicle), fx)
			fx.add(s.tell(Event{Kind: RideCancelled, Ride: r.ID, Rider: r.Rider}))
		case r.State == Assigned || r.State == Arrived:
			r.State, r.Driver, r.deadline = Matching, "", now.Add(s.cfg.MatchDeadline)
			r.declined[id] = true
			s.free(d)
			fx.add(s.tell(Event{Kind: DriverBackedOut, Ride: r.ID, Rider: r.Rider}))
			fx.add(func() { s.dispatch(r.ID) })
		default:
			return ErrWrongState
		}
		return nil
	})
}
```

Three helpers keep the end of a ride the same on every path. `free` sets the driver `Available` and puts the driver back in the index. `close` frees the driver, if any, and clears `Rider.Active`. `bill` records the amount due and adds the charge as an effect.

## 13. Sub-Component Lifecycle: Dispatch Round

The dispatch round runs inside `Matching`, and it is the most fault-prone part of the design. It is the only part with timers, a time budget, calls to the maps service, and a race against a driver's tap. Each offer can end in four ways, and the rider can cancel at any point.

![Sub-component lifecycle: Dispatch round](assets/ride-hailing-lld/03-dispatch-round.svg)

| From | Event | Guard | To | Effect |
|---|---|---|---|---|
| [*] | RequestRide | | Searching | rank candidates without the lock |
| [*] | CancelByDriver | | Searching | rank candidates without the lock |
| Searching | search done | match deadline passed | Exhausted | ride NoDriverFound; tell rider |
| Searching | search done | a ranked driver is Available and not skipped | Offered | reserve the driver; start the 15 s offer timer; send the offer |
| Searching | search done | no ranked driver is free | Waiting | start the 5 s retry timer |
| Searching | CancelByRider | | Withdrawn | drop the search result |
| Waiting | retry timer | | Searching | rank candidates without the lock |
| Waiting | CancelByRider | | Withdrawn | the retry timer finds the ride closed later |
| Offered | AcceptOffer | now before ExpiresAt | Accepted | ride Assigned |
| Offered | DeclineOffer | | Searching | free the driver; skip it |
| Offered | offer timer | the offer is still open | Searching | free the driver; skip it; tell driver |
| Offered | GoOffline | | Searching | free the driver; skip it |
| Offered | CancelByRider | | Withdrawn | free the driver; tell driver |

The round has no state field of its own. The ride's fields store it:

| Round state | Ride fields |
|---|---|
| Searching | `State == Matching`, `offer == nil`, a `dispatch` call is in progress |
| Waiting | `State == Matching`, `offer == nil`, `retryScheduled` |
| Offered | `State == Matching`, `offer != nil` |

`dispatch` is the `Searching` state in code. It reads the ride under the lock, ranks without the lock, then takes the lock again to decide:

```go
func (s *RideService) dispatch(id RideID) {
	var pickup Point
	var v VehicleType
	var skip map[DriverID]bool
	open := false
	s.locked(func(*effects) error {
		if r := s.rides[id]; r != nil && r.State == Matching && r.offer == nil {
			pickup, v, skip, open = r.Quote.Pickup, r.Quote.Vehicle, maps.Clone(r.declined), true
		}
		return nil
	})
	if !open {
		return
	}
	ranked := s.matcher.Rank(pickup, v, skip) // maps calls; no lock held

	s.locked(func(fx *effects) error {
		r := s.rides[id]
		if r.State != Matching || r.offer != nil {
			return nil // cancelled, or another call made an offer
		}
		if !s.clock.Now().Before(r.deadline) {
			r.State = NoDriverFound
			s.close(r, nil)
			fx.add(s.tell(Event{Kind: NoDriver, Ride: r.ID, Rider: r.Rider}))
			return nil
		}
		for _, c := range ranked {
			if d := s.drivers[c.Driver]; d != nil && d.Status == Available && !r.declined[d.ID] {
				s.offer(r, d, fx)
				return nil
			}
		}
		if !r.retryScheduled { // nobody is free now: search again later
			r.retryScheduled = true
			s.clock.AfterFunc(s.cfg.RetryInterval, func() { s.retry(id) })
		}
		return nil
	})
}
```

`offer`, `expire` and `releaseOffer` are the `Offered` state. The timer is never cancelled. When it fires, `expire` compares the offer ID and does nothing if the offer is closed:

```go
func (s *RideService) offer(r *Ride, d *Driver, fx *effects) {
	o := &Offer{ID: OfferID(s.next("offer")), Ride: r.ID, Driver: d.ID,
		ExpiresAt: s.clock.Now().Add(s.cfg.OfferTimeout)}
	r.offer = o
	d.Status, d.Ride = Offered, r.ID
	s.index.Upsert(d.ID, d.Vehicle, d.At, false)
	s.clock.AfterFunc(s.cfg.OfferTimeout, func() { s.expire(r.ID, o.ID) })
	fx.add(s.tell(Event{Kind: OfferSent, Ride: r.ID, Driver: d.ID, Offer: o.ID}))
}

func (s *RideService) expire(id RideID, o OfferID) {
	s.locked(func(fx *effects) error {
		r := s.rides[id]
		if r == nil || r.offer == nil || r.offer.ID != o {
			return nil // a stale timer: the offer was accepted, declined or withdrawn
		}
		fx.add(s.tell(Event{Kind: OfferClosed, Ride: id, Driver: r.offer.Driver, Offer: o}))
		s.releaseOffer(r, fx)
		return nil
	})
}

// releaseOffer closes the open offer with no assignment: a decline, a timeout,
// or the driver went offline. The driver is free again and the ride searches again.
func (s *RideService) releaseOffer(r *Ride, fx *effects) {
	d := s.drivers[r.offer.Driver]
	r.declined[d.ID] = true
	r.offer = nil
	s.free(d)
	fx.add(func() { s.dispatch(r.ID) })
}
```

### Normal path: Farid accepts

```text
t = 0.0 s  ┌───────────┐  search done [Farid free]   ┌──────────────────────────┐
           │ Searching │ ──────────────────────────▶ │ Offered                  │
           └───────────┘                             │ offer-3 to Farid         │
             Rank: Farid 4 min, Ravi 9 min           │ ExpiresAt = 15.0 s       │
             lock: Farid Available? yes              └────────────┬─────────────┘
             Farid → Offered; index: not available                │
             AfterFunc(15 s, expire(ride-2, offer-3))             │ AcceptOffer(farid, offer-3)
             after unlock: push OfferSent to Farid                │ [6.2 s before 15.0 s]
                                                                  ▼
t = 6.2 s                                                ┌──────────────────────────┐
                                                         │ Accepted                 │
                                                         │ ride-2 Assigned          │
                                                         │ Farid OnRide             │
                                                         └──────────────────────────┘
             after unlock: push DriverAssigned to Asha
t = 15.0 s   expire(ride-2, offer-3): no open offer, so no change
```

### Timeouts, a decline, then the deadline

The round has one time budget, the match deadline, and no limit on the number of offers. The skipped set grows with each closed offer:

```text
t       event                          skipped                 round       ride
0 s     RequestRide                    {}                      Searching   Matching, deadline 120 s
0 s     Rank: Farid, Meena, Ravi       {}                      Offered     offer to Farid
15 s    offer timer                    {farid}                 Searching
15 s    Rank: Meena, Ravi              {farid}                 Offered     offer to Meena
22 s    DeclineOffer(meena)            {farid, meena}          Searching
22 s    Rank: Ravi                     {farid, meena}          Offered     offer to Ravi
37 s    offer timer                    {farid, meena, ravi}    Searching
37 s    Rank: nobody                   {farid, meena, ravi}    Waiting     retry at 42 s
42 s    retry, Rank: nobody            ...                     Waiting     retry at 47 s
...     one retry every 5 s
117 s   retry, Rank: nobody            ...                     Waiting     retry at 122 s
122 s   retry: deadline passed         ...                     Exhausted   NoDriverFound
```

The round checks the deadline only when a search ends, so the ride ends at the first search after 120 s. A driver who comes online at 50 s gets the offer at the 52 s retry.

### Timer and search limits

| Knob | Value | Too low | Too high |
|---|---|---|---|
| `OfferTimeout` | 15 s | Drivers in traffic miss offers, and the round wastes candidates. | The rider waits through each silent driver. |
| `RetryInterval` | 5 s | Many empty searches and maps calls. | A driver who comes online waits for the next retry. |
| `MatchDeadline` | 2 min | Rides end while drivers are about to come free. | The rider waits a long time with no answer. |
| `NearestETA.K` | 10 | After a few skips, the candidate list is empty. | More maps calls for each search. |
| Cell size | 1 km | A sparse area needs many rings. | A dense center puts many drivers in each cell, so each scan checks more distances. |
| `maxRing` | 5 | Riders in sparse areas get no driver. | Drivers 5 km or more away get offers with long pickups. |

### The round in the snapshot

`RideView.Offer` shows the open offer, so the rider app can show "a driver has your request". The skipped set and the deadline stay private to `Ride`. The rider sees only `Matching` until the round ends.

## 14. Why Not the Naive Approach?

### Naive 1: Scan every online driver

```text
input:  50,000 online drivers in the city, 100 ride searches per second
naive:  for each search, compute the distance to every online driver
work:   5,000,000 distance checks per second
        each check reads a driver status that other goroutines change
```

**Fails because:** the work grows with the number of drivers in the whole city. The grid reads only the cells near the pickup: 25 cells up to ring 2, and the drivers in them.

### Naive 2: Rank by straight-line distance

```text
input:  Asha at the pickup
        Ravi   671 m, across the river, 9 min by road over the bridge
        Farid 1500 m, same side,        4 min by road
naive:  offer to Ravi first
result: if Ravi accepts, Asha waits 9 min instead of 4
        if Ravi lets it time out, Asha waits 15 s for nothing
```

**Fails because:** a straight line ignores rivers, one-way streets and traffic. The straight line only picks the K candidates; the drive time ranks them.

### Naive 3: Offer to all nearby drivers at once

```text
input:  Farid, Meena and Ravi get the offer at t = 0
t = 2 s Ravi accepts             → assigned
t = 3 s Farid accepts            → "already taken"
t = 4 s Meena accepts            → "already taken"
```

**Fails because:** if the broadcast reserves all three drivers, other riders lose two of them for nothing. If it reserves nobody, one driver can see offers from several rides and accept two. It also gives the ride to the fastest tap, whatever the drive time.

### Naive 4: Stop at the first ring that holds k drivers

```text
k = 2, cell size 1000 m
ring 0: Ravi 671 m              → 1 found
ring 1: Meena 2062 m            → 2 found, stop
result: Ravi, Meena
missed: Farid 1500 m, in ring 2
```

**Fails because:** a corner of ring r can be farther than the near edge of ring r+1. The stop rule must compare the k-th distance with what the unscanned rings can hold.

## 15. Chosen Algorithm: Visualised

The pickup is inside one cell. A cell in ring r+1 is r+1 cells away along X or Y, so r whole cells lie between the two. Every point in it is at least r × size meters from the pickup. After the scan of rings 0 to r, the search can stop when the k-th nearest found driver is at most r × size away.

![Ring search for k = 2 Sedans](assets/ride-hailing-lld/04-ring-search.svg)

### Case 1: The k-th driver is inside the bound

```text
k = 1, cell size 1000 m
after ring 0:  found Ravi 671      bound 0 × 1000 = 0 m        671 > 0     → next ring
after ring 1:  found Ravi 671      bound 1 × 1000 = 1000 m     671 ≤ 1000  → stop
```

**Result:** Ravi. Every unscanned cell is at least 1000 m away, so no driver there is nearer than Ravi.

### Case 2: The k-th driver is outside the bound

```text
k = 2, cell size 1000 m
after ring 1:  found Ravi 671, Meena 2062               bound 1000 m   2062 > 1000  → next ring
after ring 2:  found Ravi 671, Farid 1500, Meena 2062   bound 2000 m   1500 ≤ 2000  → stop
```

**Result:** Ravi and Farid. Ring 2 held a driver nearer than Meena, the second driver after ring 1.

### Case 3: The ring limit

```text
maxRing = 1, k = 2
after ring 1:  found Ravi 671, Meena 2062   bound 1000 m   2062 > 1000, but no ring 2 → return both
pickup 90 km away from every driver:        found nothing                         → return nothing
```

**Result:** fewer than k drivers, or drivers that are not the true nearest. The limit caps the search cost and the pickup distance. An empty result sends the round to `Waiting`.

### Case 4: Drive time reorders the candidates

```text
from the index, by straight line:     Ravi  671 m    Farid 1500 m    Meena 2062 m
from the maps service, by road:       Ravi  9 min    Farid 4 min     Meena 7 min
offer order:                          Farid, Meena, Ravi
maps service down, 8 m/s fallback:    Ravi  84 s     Farid 188 s     Meena 258 s
```

**Result:** Farid gets the first offer. When the maps service fails, the order falls back to the straight line, which is worse but still gives the rider a driver.

## 16. Chosen Algorithm: Code

```go
// Nearby scans rings of cells around the pickup. It stops when no cell outside
// the scanned rings can hold a driver nearer than the k-th one found.
func (x *GridIndex) Nearby(at Point, v VehicleType, k int) []Spot {
	if k <= 0 {
		return nil
	}
	x.mu.RLock()
	defer x.mu.RUnlock()
	center := x.grid.CellOf(at)
	var found []Spot
	for r := 0; r <= x.maxRing; r++ {
		for _, c := range ring(center, r) {
			for id, e := range x.cells[c] {
				if e.available && e.vehicle == v {
					found = append(found, Spot{id, e.at, dist(at, e.at)})
				}
			}
		}
		sortSpots(found) // by distance, then by driver ID
		// Every cell outside rings 0..r is at least r*Size meters from the pickup.
		if len(found) >= k && found[k-1].Meters <= float64(r*x.grid.Size) {
			return found[:k] // Case 1: the k nearest are final
		}
		// Case 2: fewer than k so far, or ring r+1 can hold a nearer driver
	}
	return found[:min(k, len(found))] // Case 3: the ring limit; can be fewer than k
}

// ring returns the 8r cells at Chebyshev distance r from c. Ring 0 is c.
func ring(c Cell, r int) []Cell {
	if r == 0 {
		return []Cell{c}
	}
	cells := make([]Cell, 0, 8*r)
	for dx := -r; dx <= r; dx++ {
		cells = append(cells, Cell{c.X + dx, c.Y - r}, Cell{c.X + dx, c.Y + r})
	}
	for dy := -r + 1; dy <= r-1; dy++ {
		cells = append(cells, Cell{c.X - r, c.Y + dy}, Cell{c.X + r, c.Y + dy})
	}
	return cells
}
```

```go
// NearestETA ranks drivers by drive time to the pickup. The index finds the K
// nearest drivers by straight line; the maps service gives each drive time.
type NearestETA struct {
	Index  DriverIndex
	Routes RouteEstimator
	K      int     // drivers to send to the maps service
	Speed  float64 // meters per second; used when the maps service fails
}

func (m NearestETA) Rank(pickup Point, v VehicleType, skip map[DriverID]bool) []Candidate {
	var out []Candidate
	for _, s := range m.Index.Nearby(pickup, v, m.K+len(skip)) {
		if skip[s.Driver] {
			continue
		}
		eta := time.Duration(s.Meters / m.Speed * float64(time.Second))
		if r, err := m.Routes.Estimate(s.At, pickup); err == nil {
			eta = r.Duration
		}
		out = append(out, Candidate{s.Driver, eta})
		if len(out) == m.K {
			break
		}
	}
	// Case 4: straight-line order is not drive-time order
	sort.Slice(out, func(i, j int) bool {
		if out[i].ETA != out[j].ETA {
			return out[i].ETA < out[j].ETA
		}
		return out[i].Driver < out[j].Driver
	})
	return out
}
```

`Rank` asks the index for `K + len(skip)` drivers, so skipped drivers do not take places in the top K. The work is the cells up to the stop ring, `(2r + 1)²` of them, plus one distance check for each driver in those cells. The lab compares `Nearby` with a sort of every driver on 300 random cities with negative coordinates.

> [!WARNING]
> Go's integer `/` rounds toward zero, so `-1 / 1000` is `0`. With plain division, cell 0 holds X from -999 to 999 and is 2 km wide. The stop rule is then wrong west and south of the origin. `CellOf` uses a floor division:
>
> ```go
> func floorDiv(a, b int) int {
> 	q := a / b
> 	if a%b != 0 && (a < 0) != (b < 0) {
> 		q--
> 	}
> 	return q
> }
> ```

## 17. Fare Calculation

The quote and the trip end use the same `Price` method. The quote prices the maps route; `EndTrip` prices the meter and the real duration. Both use the surge in the quote.

```text
distance = PerKm  × meters  / 1000        paise, rounded down
time     = PerMin × seconds / 60          paise, rounded down
total    = (Base + distance + time) × SurgeBP / 10000, to the nearest rupee, at least Minimum
```

Asha's trip, with the Sedan rates (base ₹50, ₹14 per km, ₹2 per min, minimum ₹100) and 1.3x surge:

| Line | Calculation | Paise |
|---|---|---:|
| Base | | 5000 |
| Distance | 1400 × 8200 / 1000 | 11480 |
| Time | 200 × 1440 / 60 | 4800 |
| Subtotal | 5000 + 11480 + 4800 | 21280 |
| Surge 1.3x | 21280 × 13000 / 10000 | 27664 |
| Total | to the nearest rupee | 27700 |

```go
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
```

The surge and the round to the rupee happen in one integer division. Two steps, first to the paise and then to the rupee, can round a value up two times. `int64` holds the product: a 1000 km trip at 5x surge is about 10¹³, far below 9 × 10¹⁸.

> [!CAUTION]
> Do not use `float64` for fares. `0.1 + 0.2 != 0.3` in binary floating point, and the receipt lines would not add up to the total.

The quote locks the surge. In the lab's trip test, the surge in the pickup cell goes from 1.3x to 2.0x after `StartTrip`, and the fare stays ₹277. The rider pays the multiplier that the app showed. The fare can still differ from the estimate: it follows the real distance and duration.

## 18. Notification Flow

```mermaid
sequenceDiagram
    participant RA as Rider app
    participant S as RideService
    participant M as NearestETA
    participant X as GridIndex
    participant E as RouteEstimator
    participant N as Notifier
    participant DA as Driver app
    participant P as PaymentGateway
    RA->>S: RequestRide(quote-1)
    Note over S: lock: ride-2 in Matching, unlock
    S->>M: Rank(pickup, Sedan, skip) with no lock
    M->>X: Nearby(pickup, Sedan, K)
    X-->>M: Ravi 671 m, Farid 1500 m
    M->>E: Estimate(driver, pickup) for each
    E-->>M: Ravi 9 min, Farid 4 min
    M-->>S: Farid, Ravi
    Note over S: lock: Farid still Available, so offer-3 to Farid, timer 15 s, unlock
    S->>N: OfferSent(Farid, offer-3)
    N->>DA: push
    DA->>S: AcceptOffer(farid, offer-3)
    Note over S: lock: offer open and before ExpiresAt, so Assigned, unlock
    S->>N: DriverAssigned(Asha)
    DA->>S: EndTrip(farid, ride-2)
    Note over S: lock: fare 27700, Completed, payment Due, unlock
    S->>P: Charge(key ride-2, 27700)
    P-->>S: ok
    Note over S: lock: payment Paid, unlock
```

Every call to `Notifier` and `PaymentGateway` is an effect, so it runs after the unlock. A failed push changes nothing; the app reads the ride state when it reconnects. A failed charge leaves the ride `Due`:

```go
// charge asks the provider for the amount due. The ride ID is the idempotency
// key: a ride has one charge, and a retry cannot charge the rider twice.
func (s *RideService) charge(id RideID) {
	var rider RiderID
	var amount Money
	due := false
	s.locked(func(*effects) error {
		r := s.rides[id]
		rider, amount, due = r.Rider, r.Charge, r.Payment == Due
		return nil
	})
	if !due {
		return
	}
	if err := s.pay.Charge(string(id), rider, amount); err != nil {
		return // still Due; RetryPayments tries again with the same key
	}
	s.locked(func(*effects) error {
		s.rides[id].Payment = Paid
		return nil
	})
}
```

`RetryPayments` runs from a ticker and calls `charge` for each ride that is still `Due`. Two calls for one ride can overlap, for example the first charge and a retry. Both send the key `ride-2`, and the provider charges it once.

> [!NOTE]
> In memory, the effects list is enough. With a database, the process can crash after the commit and before the push or the charge. An outbox row, written in the same transaction as the state change, closes that gap.

## 19. Concurrency Model

```text
 API goroutines, one per request         timer goroutines        ticker goroutines
 RequestRide, AcceptOffer, Cancel...     expire, retry           SweepStale, RetryPayments
          │                                    │                        │
          └────────────────────┬───────────────┴────────────────────────┘
                               ▼
              ┌────────────────────────────────────┐
              │ RideService.mu: one for each city  │  rides, drivers, riders, quotes
              │ check guards, change, add effects  │  held for a few microseconds
              └─────────────────┬──────────────────┘
                                │ Upsert, Remove with mu held (lock order: mu, then index)
                                ▼
              ┌────────────────────────────────────┐
              │ GridIndex.mu: RWMutex              │  Nearby runs with no mu held
              └────────────────────────────────────┘
 after unlock: dispatch searches, maps calls, pushes, charges
```

**Ownership invariant:** only code that holds `RideService.mu` changes `Ride`, `Driver` or `Rider` fields. A driver's `Ride` and that ride's offer or `Driver` always point at each other.

The first hazard is a driver with two rides. Two searches for two rides can both return Farid, because the search runs without the lock. The reserve step in `dispatch` checks `d.Status == Available` again under the lock. The first ride sets Farid to `Offered`; the second sees that and takes its next candidate.

The second hazard is a race between an accept and the offer timer:

![Accept and offer timer on one lock](assets/ride-hailing-lld/05-accept-timer-race.svg)

The lock puts the two calls in an order, and each checks the state that the other left. An accept before `ExpiresAt` wins, and the timer then finds a different open offer, or none. An accept at or after `ExpiresAt` fails even when the timer is late. A rider cancel takes part in the same order: it withdraws the offer, and a later accept gets `ErrOfferGone`.

One lock for each city carries the load. Assume 12,500 pings and about 100 ride events per second. We estimate each lock hold at about 2 µs: a few map writes and one index update. That is about 25 ms of lock time each second, so the lock is busy about 2.5% of the time. The slow parts, maps calls of 50 to 200 ms and the provider calls, never hold it.

Rejected: a lock for each ride and each driver. `AcceptOffer` locks the ride, then the driver. `GoOffline` starts from the driver and must then lock its ride. Two orders can deadlock unless every path takes the locks in one global order. Also, the guard "ride `Matching` and driver `Offered` for it" needs both locks at the same time.

Rejected for this note: one goroutine for each city that owns the state and reads commands from a channel. It is also a single-writer design and equally correct. Each read, timer and reply then becomes a message type, and one slow handler stops every ride in the city. The mutex version is shorter in Go and gives the same order.

The lab's `TestNoDoubleBooking` runs 40 riders and 20 drivers. Drivers accept or decline at random, a quarter of the riders cancel, and the fake clock fires offer timers at the same time. After the run, `checkInvariants` checks the links under the lock. Each `Offered` or `OnRide` driver and its ride must point at each other, and no driver may hold two rides. `TestAcceptCancelTimerRace` runs accept, rider cancel and the timer for one offer 200 times. All tests run with `-race`.

## 20. Key Design Decisions and Rejected Alternatives

### One lock for each city

**Chosen:** one mutex guards every ride, driver and rider in the city; slow work runs as effects after the unlock.

**Rejected: a lock for each ride and each driver.** Accept and offline take the two locks in different orders, which can deadlock. The guards also need both locks together.

**Rejected: a global lock for all cities.** Correct, but every city waits on every other. Cities share no rides, so they need no shared lock.

### The offer deadline is a field; timers are never cancelled

**Chosen:** `Offer.ExpiresAt` decides a late accept. Each timer carries the offer ID, and `expire` ignores it when the open offer has a different ID.

**Rejected: the timer alone closes the offer.** A late timer goroutine lets an accept at 15.2 s succeed after the driver's 15 s were over.

**Rejected: stop the timer on accept.** `Timer.Stop` returns false when the callback has already started, so the callback still needs the ID check. The stop adds code and removes no case.

### Search without the lock, reserve under it

**Chosen:** `Rank` runs with no lock held; the reserve step checks `Available` and the skipped set again under the lock.

**Rejected: search under the lock.** Each search makes up to K maps calls of 50 to 200 ms. Every ride in the city would wait for them.

**Rejected: trust the search result.** Another ride can reserve the driver between the search and the reserve, and the driver would hold two offers.

### One offer at a time, best drive time first

**Chosen:** one open offer for each ride, to the candidate with the shortest drive time, for 15 s.

**Rejected: offer to all candidates at once.** It either holds several drivers for one ride or lets one driver accept two rides.

**Rejected: rank by straight line.** A driver across a river gets the ride and the rider waits longer.

### Lock the surge in the quote, meter the trip

**Chosen:** the ride copies the quote; `EndTrip` prices the meter and the duration at the quote's surge.

**Rejected: the surge at the end of the trip.** The rider pays a multiplier that the app never showed.

**Rejected: a fixed upfront price.** It needs a rule for detours and wrong drop points. It is an extension, as a new `Pricer`.

### A driver cancel sends the ride back to the search

**Chosen:** before the no-show wait, `CancelByDriver` returns the ride to `Matching`, skips that driver and restarts the deadline.

**Rejected: end the ride.** The rider must request again and gets a new quote, perhaps at a higher surge.

**Rejected: keep the deadline.** A driver who backs out at 110 s leaves the rider 10 s for the whole new search.

## 21. Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| Two rides want the same driver at the same time | Both searches can return Farid. The first reserve under the lock sets Farid to `Offered`; the second sees that and takes its next candidate. |
| Accept and the offer timer at the same moment | The lock orders them. An accept before `ExpiresAt` wins and the timer finds no open offer. An accept at or after `ExpiresAt` gets `ErrOfferGone`. |
| The timer goroutine runs late | `AcceptOffer` compares the clock with `ExpiresAt`, so a late timer cannot make the offer last longer. Tested with `FakeClock.Jump`. |
| Rider cancels while the driver taps accept | Cancel first: the accept gets `ErrOfferGone`. Accept first: the ride is `Assigned`, then the cancel frees the driver with no fee inside 2 minutes. |
| The driver app retries an accept after a lost response | `r.Driver == id`, so `AcceptOffer` returns `nil` and changes nothing. |
| The rider app sends `RequestRide` two times | The quote ID maps to the same ride. One ride, one search, one offer. |
| A rider asks for a second ride while one is open | `ErrActiveRide`. |
| A quote older than 5 minutes | `ErrQuoteExpired`. The app asks for a new quote at the current surge. |
| Surge rises during the trip | The fare uses `Quote.SurgeBP`, not the current table. |
| A driver declines and the ride searches again | The ride's skipped set excludes that driver for this ride only. |
| Every candidate declines or times out | The round waits and searches every 5 s until the 2-minute deadline, then ends as `NoDriverFound`. |
| A driver goes offline with an open offer | It counts as a decline. The driver is skipped and the ride searches again. |
| A driver tries to go offline during a ride | `ErrBusy`. The driver must end or cancel the ride first. |
| A driver's phone dies while `Available` | `SweepStale` sets the driver `Offline` after 60 s with no ping, so no ride goes to a silent phone. |
| GPS pings arrive out of order | `UpdateLocation` drops a ping whose `SentAt` is not after the last kept one. The meter adds only kept pings. |
| A driver taps Arrive 1.5 km from the pickup | `ErrTooFar`. The no-show wait does not start. |
| A driver cancels at the pickup before 5 minutes | The ride goes back to `Matching` and skips the driver. After 5 minutes, the rider pays the no-show fee. |
| The payment provider times out | The ride stays `Due`. `RetryPayments` sends the same key, and the provider charges once. |
| The maps service is down | `NearestETA` uses straight line ÷ 8 m/s. `Quote` returns the error, because no price is possible without a route. |
| A pickup west or south of the city origin | `floorDiv` rounds down, so X = -1 is in cell -1, not cell 0. |
| No driver within 5 km | `Nearby` stops at `maxRing`, and the round waits for the next retry. |

## 22. Extension Points

| Extension | What changes |
|---|---|
| Batch assignment for lower total pickup time | A new `BatchDispatcher` collects rides in `Searching` for 1 to 2 s and solves one assignment problem. It reserves each pair through the same `offer` method under the lock. `Ride` and `Driver` do not change. |
| Fairness between drivers | A new `Matcher` that adds a score for drivers with fewer trips today. `RideService` does not change. |
| Upfront fixed price | A new `Pricer` that returns the quote's estimate unless the meter is more than 20% longer than the route. `EndTrip` does not change. |
| Airport flat fares | A new `Pricer` that checks the pickup and drop cells. |
| Ratings | A `Rate` method, legal only in `Completed`, that adds stars to `Driver` and `Rider`. The state machines do not change. |
| Pickup PIN | A guard on `StartTrip`, `[PIN matches]`, and a `PIN` field on `Ride`. |
| H3 or a quadtree for dense centers | A new `DriverIndex`. `NearestETA` and `RideService` do not change. |
| Several cities | One `RideService` for each city, and a router that picks it by pickup. |
| Durable state | Each `locked` block becomes a database transaction, and each effect becomes an outbox row. See the HLD note. |
| Pooled rides | `Driver.Ride` becomes a list with a seat count, and `Matcher` scores detours. This changes the "one ride for each driver" invariant, so it needs a new design. |

## 23. Staff-Level Summary

```text
APPS     rider app, driver app ──► RideService API          one lock for each city; effects after unlock
                                        │
DECIDE   Ride FSM, dispatch round ◄─────┤                    state machines with guards; offer = hold with deadline
                                        │ search with no lock
FIND     NearestETA ──► GridIndex       │                    Strategy; uniform grid, ring stop rule
                   └──► RouteEstimator  │                    Port; drive time, straight-line fallback
PRICE    RateCard, SurgeTable           │                    Strategy; integer paise, surge locked in the quote
                                        ▼
OUTSIDE  Notifier, PaymentGateway, Clock                     Ports; after unlock; ride ID as payment key
```

### Invariants

1. **One ride for each driver.** A driver is `Offered` or `OnRide` for at most one ride, and that ride points back at the driver.
2. **One driver for each ride.** A ride has at most one open offer or one assigned driver, never both.
3. **The deadline decides.** An accept at or after `ExpiresAt` fails, whatever the timer does. A stale timer changes nothing.
4. **No slow call under the lock.** Maps, push and payment calls run after the unlock. The reserve step checks the driver again under the lock.
5. **Locked price terms.** The fare uses the car type and surge from the quote, in integer paise, rounded one time to the rupee.
6. **Once only.** A retried request, accept, cancel or charge changes the state at most one time. The ride ID is the payment key.
7. **Skipped stays skipped.** A driver who declined, timed out or backed out never gets the same ride again.

### Sources

- [Ride Matching HLD](../system-design/ride-matching-hld.md): the distributed version, with sharded location data, batch assignment and the offer store.
- [H3: Uber's hexagonal hierarchical spatial index](https://www.uber.com/blog/h3/): the index that replaces a uniform grid at city scale.
- [Go `time.Timer.Stop`](https://pkg.go.dev/time#Timer.Stop): why a stopped timer can still run its callback.
