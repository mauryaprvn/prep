# Parking Lot LLD

## Interview Positioning

Parking Lot LLD looks simple, but strong interviewers use it to test whether the
candidate can keep a clean domain model while handling real operational concerns:

- concurrent entry gates racing for the same last spot,
- spot compatibility between vehicle types and spot types,
- ticket and payment state transitions,
- external hardware boundaries,
- allocation and pricing strategies that must evolve independently.

The staff-level signal is not having many classes. It is naming the ownership
boundaries clearly: **inventory owns spot state, tickets own customer/session
state, allocation only chooses candidates, and payment never runs while holding an
inventory lock**.

---

## What Are We Designing?

A software system for a multi-level parking lot:

- Vehicles enter through one of many entry gates.
- The system assigns a compatible available spot and issues a ticket.
- Optional spot sensors confirm whether a vehicle actually occupied or vacated a
  spot.
- Vehicles pay at a kiosk, mobile app, or exit gate.
- The exit gate opens only after a valid paid or exempt ticket.
- Admins can mark spots, floors, gates, or the whole lot out of service.

Not in scope: license-plate-recognition accuracy, physical gate firmware,
distributed database design, revenue accounting, long-term analytics, and mobile
app UX. Those belong either to hardware integration or HLD.

---

## Clarifying Questions

| Question | What it changes |
|---|---|
| Is this a single lot process or a distributed service? | Single process means in-memory repositories are acceptable for LLD. Distributed service needs persistence, leases, and service APIs. |
| Do tickets assign a specific spot or only a spot type? | Specific spot requires reservation state and stale-reservation cleanup. Type-only assignment can keep a count per spot type. |
| Are spot sensors available? | With sensors, `Reserved -> Occupied -> Available` is event-driven. Without sensors, occupancy is inferred from ticket lifecycle. |
| What vehicle and spot types exist? | Determines the compatibility matrix and whether allocation needs ordered fallback. |
| Can users pre-book spots? | Adds reservations independent of entry gates and changes allocation from "now" to time-window inventory. |
| How is pricing calculated? | Flat, hourly, tiered, lost-ticket, event pricing, EV charging, and discounts are separate pricing strategies. |
| Can payment happen before reaching the exit gate? | If yes, the spot must remain occupied after payment until the vehicle actually exits. |
| How many entry and exit gates? | Drives concurrency model and idempotency requirements. |

**Assumptions for this design:** one parking lot process, multiple floors, multiple
entry and exit gates, assigned spots, spot sensors available but not trusted as
the only source of truth, hourly pricing, and no advance booking.

---

## How We Derive the Entities

Start from problem-domain nouns, then filter. In an LLD interview, this step shows
that you model software responsibilities rather than physical objects blindly.

**Step 1 - Nouns from the problem statement:**

> Parking lot, floor, spot, vehicle, driver, gate, ticket, payment, kiosk, sensor,
> display, admin, receipt, rate, reservation.

**Step 2 - Filter the nouns.**

| Noun | Keep? | Reason |
|---|---:|---|
| Parking lot | Config / facade | The public facade can be `ParkingService`; topology is configuration. |
| Floor | Yes | Groups spots, gates, and admin status. Useful for inventory partitioning. |
| Spot | Yes | Core resource with state: available, reserved, occupied, out of service. |
| Vehicle | Yes, value type | Captures plate, vehicle type, and attributes such as EV or accessibility permit. |
| Driver | No | No identity or behavior required unless accounts/subscriptions are in scope. |
| Gate | Yes | External boundary with commands and sensor events. |
| Ticket | Yes | Customer session and billing anchor. |
| Payment | Yes | State and receipt from external payment flow. |
| Kiosk | Adapter | A kiosk is an input/output channel, not business logic. |
| Sensor | Adapter/event source | Converts hardware readings into typed events. |
| Display | Output sink | Shows assigned spot, fee, errors, and gate status. |
| Admin | Actor only | Admin actions become commands, such as `MarkSpotOutOfService`. |
| Receipt | Yes, value type | Immutable proof of payment. |
| Rate | Strategy input | Pricing rule, not a mutable domain object. |
| Reservation | Yes | Temporary hold on a spot before occupancy is confirmed. |

**Step 3 - One responsibility per surviving entity:**

```text
ParkingService  -> orchestrate entry, payment, exit, and admin commands
SpotInventory   -> own spot states and enforce one-ticket-per-spot
AllocationPolicy -> order candidate spots for a vehicle and gate
TicketRepository -> persist and retrieve ticket state
PricingPolicy   -> calculate fee from ticket and time
PaymentGateway  -> authorize or capture money through an external provider
GateController  -> command physical gates and publish gate events
SpotSensorAdapter -> translate spot hardware signals into occupancy events
Ticket          -> represent one parking session
Spot            -> represent one physical parking resource
Receipt         -> immutable result of a successful payment
```

---

## Design Patterns Used (and Why)

| Pattern | Where | Why it fits |
|---|---|---|
| State Machine | `Spot`, `Ticket`, `GateController` | These objects have legal transitions. An FSM prevents bugs such as releasing an occupied spot immediately after payment. |
| Strategy | `AllocationPolicy`, `PricingPolicy` | Nearest-spot, first-available, reserved-tenant, event pricing, and lost-ticket pricing vary independently. |
| Repository | `TicketRepository`, `SpotInventory` | Separates business orchestration from storage and locking details. |
| Adapter | `PaymentGateway`, `GateController`, `SpotSensorAdapter` | Hardware and payment providers are external systems; tests replace them with fakes. |
| Facade | `ParkingService` | Entry gates, exit gates, kiosks, and admin tools use one coherent API instead of touching internals. |
| Snapshot / Value Object | `AvailabilitySnapshot`, `Ticket`, `Receipt` | Allocation can score a stable view without holding locks across slow work. |
| Idempotency Key | entry and payment requests | Gate terminals retry; duplicate requests should return the same ticket or receipt, not allocate twice or charge twice. |

### SOLID in This Design

**Single Responsibility** - `SpotInventory` changes when spot-state rules or
locking change. `AllocationPolicy` changes when assignment behavior changes.
`PricingPolicy` changes when billing rules change. `PaymentGateway` changes when
provider integration changes. `ParkingService` changes only when orchestration
workflow changes.

**Open / Closed** - adding EV-priority allocation means implementing a new
`AllocationPolicy` and injecting it. Adding event-day pricing means implementing
a new `PricingPolicy`. Adding a new payment provider means implementing
`PaymentGateway`. Existing workflow code remains stable.

**Liskov Substitution** - every `AllocationPolicy` must return candidate spots
without mutating inventory. Every `PricingPolicy` must be deterministic for a
ticket and timestamp. Every `PaymentGateway` must honor idempotency keys. The
service can substitute real and fake implementations safely because these
contracts are precise.

**Interface Segregation** - gate operations are not mixed with spot sensors or
payment calls. `GateController` opens barriers; `SpotSensorAdapter` publishes
occupancy; `PaymentGateway` handles money. A future "camera" interface should
not be bolted onto `GateController`.

**Dependency Inversion** - high-level workflows depend on interfaces. Business
logic never constructs a Stripe client, PLC driver, or database connection inside
the method that issues a ticket. Wiring happens at construction time.

---

## Core Types

### Primitives and Enums

```go
type LotID string
type FloorID string
type SpotID string
type GateID string
type TicketID string
type PaymentID string
type LicensePlate string

type VehicleType int

const (
    Motorcycle VehicleType = iota
    Car
    Truck
)

type SpotType int

const (
    MotorcycleSpot SpotType = iota
    CompactSpot
    LargeSpot
    EVSpot
    AccessibleSpot
)

type SpotStatus int

const (
    SpotAvailable SpotStatus = iota
    SpotReserved
    SpotOccupied
    SpotOutOfService
)

type TicketStatus int

const (
    TicketIssued TicketStatus = iota      // spot reserved, vehicle not confirmed parked
    TicketActive                          // vehicle is parked
    TicketPaymentDue                      // exit requested, fee quoted
    TicketPaid                            // payment complete, still may be inside lot
    TicketClosed                          // vehicle exited, spot released
    TicketExpired                         // reservation expired before parking
    TicketLost                            // lost-ticket workflow
    TicketVoided                          // admin cancellation
)

type GateState int

const (
    GateIdle GateState = iota
    GateOpening
    GateOpen
    GateClosing
    GateFault
)
```

### Value Types (Immutable)

```go
type Money struct {
    Currency string
    Cents    int64
}

// Vehicle is immutable request data captured at entry.
type Vehicle struct {
    Plate               LicensePlate
    Type                VehicleType
    NeedsEVCharging     bool
    HasAccessiblePermit bool
}

// Spot is a point-in-time view. Mutations go through SpotInventory.
type Spot struct {
    ID       SpotID
    FloorID  FloorID
    Type     SpotType
    Status   SpotStatus
    Distance map[GateID]int // precomputed walking/driving cost from each gate
}

// Ticket is immutable outside TicketRepository. Updates create a new version.
type Ticket struct {
    ID           TicketID
    Vehicle      Vehicle
    EntryGateID  GateID
    ExitGateID   GateID
    SpotID       SpotID
    Status       TicketStatus
    PaymentID    PaymentID
    PaidAmount   Money
    IssuedAt     time.Time
    ParkedAt     time.Time
    PaymentDueAt time.Time
    PaidAt       time.Time
    ClosedAt     time.Time
    Version      int64
}

// Reservation is the temporary claim SpotInventory creates for a ticket.
type Reservation struct {
    TicketID TicketID
    SpotID   SpotID
    HoldUntil time.Time
}

type FeeQuote struct {
    TicketID   TicketID
    Amount     Money
    CalculatedAt time.Time
    ValidUntil time.Time
}

type Receipt struct {
    TicketID  TicketID
    PaymentID PaymentID
    Amount    Money
    PaidAt    time.Time
}

type EntryRequest struct {
    GateID         GateID
    Vehicle        Vehicle
    IdempotencyKey string
    RequestedAt    time.Time
}

type ExitRequest struct {
    GateID         GateID
    TicketID       TicketID
    PaymentToken   string
    IdempotencyKey string
    RequestedAt    time.Time
}
```

### Interfaces

```go
// ParkingService is the facade used by entry gates, exit gates, kiosks, and admin tools.
type ParkingService interface {
    OpenTicket(ctx context.Context, req EntryRequest) (Ticket, error)
    ConfirmParked(ctx context.Context, ticketID TicketID, spotID SpotID, at time.Time) error
    Quote(ctx context.Context, ticketID TicketID, at time.Time) (FeeQuote, error)
    PayAndAuthorizeExit(ctx context.Context, req ExitRequest) (Receipt, error)
    ConfirmExited(ctx context.Context, ticketID TicketID, gateID GateID, at time.Time) error
    MarkSpotOutOfService(ctx context.Context, spotID SpotID, reason string) error
}

// SpotInventory owns all mutable spot state and reservation expiry.
type SpotInventory interface {
    Snapshot() AvailabilitySnapshot
    Reserve(ctx context.Context, candidate SpotCandidate, ticketID TicketID, holdUntil time.Time) (Reservation, error)
    Occupy(ctx context.Context, spotID SpotID, ticketID TicketID, at time.Time) error
    Release(ctx context.Context, spotID SpotID, ticketID TicketID, at time.Time) error
    MarkOutOfService(ctx context.Context, spotID SpotID, reason string) error
}

// AllocationPolicy orders candidates. It never mutates inventory.
type AllocationPolicy interface {
    CandidateOrder(snapshot AvailabilitySnapshot, req AllocationRequest) []SpotCandidate
}

// TicketRepository owns ticket persistence, version checks, and idempotent request lookup.
type TicketRepository interface {
    FindByEntryIdempotencyKey(ctx context.Context, key string) (Ticket, bool, error)
    SaveIssued(ctx context.Context, ticket Ticket, idempotencyKey string) error
    Get(ctx context.Context, id TicketID) (Ticket, error)
    Update(ctx context.Context, ticket Ticket, expectedVersion int64) error
}

// PricingPolicy calculates a deterministic fee for a ticket at a point in time.
type PricingPolicy interface {
    Quote(ticket Ticket, at time.Time) (FeeQuote, error)
}

// PaymentGateway hides the external payment provider.
type PaymentGateway interface {
    Charge(ctx context.Context, amount Money, paymentToken string, idempotencyKey string) (PaymentID, error)
}

// GateController commands physical barriers and publishes gate events.
type GateController interface {
    Open(ctx context.Context, gateID GateID, reason string) error
    State(gateID GateID) GateState
}

// Clock and IDGenerator keep tests deterministic.
type Clock interface {
    Now() time.Time
}

type IDGenerator interface {
    NewTicketID() TicketID
}
```

---

## Entity and Communication Diagram

```mermaid
classDiagram
    %% Interfaces
    class ParkingService {
        <<interface>>
        +OpenTicket(context.Context, EntryRequest) Ticket
        +ConfirmParked(context.Context, TicketID, SpotID, time.Time) void
        +Quote(context.Context, TicketID, time.Time) FeeQuote
        +PayAndAuthorizeExit(context.Context, ExitRequest) Receipt
        +ConfirmExited(context.Context, TicketID, GateID, time.Time) void
        +MarkSpotOutOfService(context.Context, SpotID, string) void
    }

    class SpotInventory {
        <<interface>>
        +Snapshot() AvailabilitySnapshot
        +Reserve(context.Context, SpotCandidate, TicketID, time.Time) Reservation
        +Occupy(context.Context, SpotID, TicketID, time.Time) void
        +Release(context.Context, SpotID, TicketID, time.Time) void
        +MarkOutOfService(context.Context, SpotID, string) void
    }

    class AllocationPolicy {
        <<interface>>
        +CandidateOrder(AvailabilitySnapshot, AllocationRequest) SpotCandidate[]
    }

    class TicketRepository {
        <<interface>>
        +FindByEntryIdempotencyKey(context.Context, string) Ticket
        +SaveIssued(context.Context, Ticket, string) void
        +Get(context.Context, TicketID) Ticket
        +Update(context.Context, Ticket, int64) void
    }

    class PricingPolicy {
        <<interface>>
        +Quote(Ticket, time.Time) FeeQuote
    }

    class PaymentGateway {
        <<interface>>
        +Charge(context.Context, Money, string, string) PaymentID
    }

    class GateController {
        <<interface>>
        +Open(context.Context, GateID, string) void
        +State(GateID) GateState
    }

    %% Concrete classes
    class parkingService {
        -inventory SpotInventory
        -allocator AllocationPolicy
        -tickets TicketRepository
        -pricing PricingPolicy
        -payments PaymentGateway
        -gates GateController
        -clock Clock
        -ids IDGenerator
        +OpenTicket(context.Context, EntryRequest) Ticket
        +ConfirmParked(context.Context, TicketID, SpotID, time.Time) void
        +Quote(context.Context, TicketID, time.Time) FeeQuote
        +PayAndAuthorizeExit(context.Context, ExitRequest) Receipt
        +ConfirmExited(context.Context, TicketID, GateID, time.Time) void
        +MarkSpotOutOfService(context.Context, SpotID, string) void
    }

    class inMemorySpotInventory {
        -mu sync.RWMutex
        -spots map~SpotID~spotRecord
        -index AvailabilityIndex
        +Snapshot() AvailabilitySnapshot
        +Reserve(context.Context, SpotCandidate, TicketID, time.Time) Reservation
        +Occupy(context.Context, SpotID, TicketID, time.Time) void
        +Release(context.Context, SpotID, TicketID, time.Time) void
        +MarkOutOfService(context.Context, SpotID, string) void
    }

    class nearestCompatiblePolicy {
        +CandidateOrder(AvailabilitySnapshot, AllocationRequest) SpotCandidate[]
    }

    class hourlyPricingPolicy {
        -hourlyRate Money
        -lostTicketFee Money
        +Quote(Ticket, time.Time) FeeQuote
    }

    %% Value types
    class Ticket {
        +TicketID ID
        +Vehicle Vehicle
        +GateID EntryGateID
        +GateID ExitGateID
        +SpotID SpotID
        +TicketStatus Status
        +PaymentID PaymentID
        +Money PaidAmount
        +time.Time IssuedAt
        +time.Time ParkedAt
        +time.Time PaidAt
        +time.Time ClosedAt
        +int64 Version
    }

    class Spot {
        +SpotID ID
        +FloorID FloorID
        +SpotType Type
        +SpotStatus Status
    }

    class Receipt {
        +TicketID TicketID
        +PaymentID PaymentID
        +Money Amount
        +time.Time PaidAt
    }

    ParkingService <|.. parkingService
    SpotInventory <|.. inMemorySpotInventory
    AllocationPolicy <|.. nearestCompatiblePolicy
    PricingPolicy <|.. hourlyPricingPolicy

    parkingService o-- "1" SpotInventory
    parkingService o-- "1" AllocationPolicy
    parkingService o-- "1" TicketRepository
    parkingService o-- "1" PricingPolicy
    parkingService o-- "1" PaymentGateway
    parkingService o-- "1" GateController

    parkingService ..> Ticket
    parkingService ..> Receipt
    inMemorySpotInventory --> "*" Spot
```

---

## Conceptual Foundation: Resource Allocation With Reservation

Parking spots are finite resources. The central invariant is:

```text
At any instant, a spot can be assigned to at most one active ticket.
```

The naive approach is to decrement a count for `CompactSpot` when a car enters
and increment it when a car exits. That works only if the system does not assign
specific spots. Once a ticket says "go to B2-143", the software must prevent
another gate from issuing the same spot.

The reservation model has three properties:

1. **Candidate selection is read-only.** Allocation picks an ordered list from a
   snapshot. It may be stale.
2. **Reservation is the atomic mutation.** Inventory validates that the selected
   spot is still available and transitions it to `Reserved`.
3. **Reservations expire.** If the driver never parks or the gate workflow fails,
   a background sweeper returns the spot to `Available`.

This separates a slow, policy-heavy scoring step from the short critical section
that actually mutates spot ownership.

---

## External Inputs and Outputs

| Physical or external signal | Software event or command | Owner |
|---|---|---|
| Vehicle detected at entry gate | `EntryRequest` | Entry kiosk adapter |
| Ticket printed or displayed | `TicketIssued` notification | Parking service |
| Spot sensor becomes occupied | `SpotOccupiedEvent` | Spot sensor adapter |
| Spot sensor becomes empty | `SpotVacatedEvent` | Spot sensor adapter |
| User scans ticket at payment kiosk | `Quote(ticketID)` | Kiosk adapter |
| Payment provider authorizes charge | `PaymentID` | Payment gateway adapter |
| Vehicle detected at exit gate | `ExitRequest` | Exit kiosk adapter |
| Barrier opens or closes | `GateStateChanged` | Gate controller |
| Admin disables a spot | `MarkSpotOutOfService` | Admin API |

```go
type SpotSensorEvent struct {
    SpotID   SpotID
    Occupied bool
    At       time.Time
    SourceID string
}

type GateEvent struct {
    GateID GateID
    State  GateState
    At     time.Time
}
```

Adapters convert unreliable physical signals into typed events. The core domain
does not poll hardware directly. It receives commands or events and then asks the
owning component, such as `SpotInventory`, to validate the transition.

---

## Spot Lifecycle

The spot lifecycle is the most important state machine. A payment event alone
does not release a spot; the vehicle may still be sitting there. Release happens
after exit confirmation or after a trusted vacancy event reconciles with a closed
ticket.

```mermaid
stateDiagram-v2
    [*] --> Available
    Available --> Reserved: reserve(ticket) / set holdUntil
    Reserved --> Occupied: spotOccupied [same ticket] / mark parked
    Reserved --> Available: reservationExpired / clear ticket
    Reserved --> Available: ticketVoided / clear ticket
    Occupied --> Available: exitConfirmed [not disabled] / release spot
    Occupied --> Occupied: adminDisable / mark outOfServiceAfterRelease
    Occupied --> OutOfService: exitConfirmed [disabled] / release ticket
    Available --> OutOfService: adminDisable / block allocation
    OutOfService --> Available: adminEnable [sensor empty] / return to pool
```

Normal path:

```text
+-----------+  reserve(ticket)   +----------+  sensor occupied   +----------+
| Available | -----------------> | Reserved | -----------------> | Occupied |
+-----------+                    +----------+                    +----------+
      ^                                                               |
      |                         exit confirmed                        |
      +---------------------------------------------------------------+
```

Error path:

```text
t=10:00  Gate A reserves spot B2-143 for ticket T1, holdUntil=10:10
t=10:03  Ticket printer fails; service keeps T1 retriable
t=10:10  No occupied sensor event, no valid ticket confirmation
t=10:11  Reservation sweeper transitions B2-143 Reserved -> Available
```

Tuning knobs:

| Knob | Too low | Too high |
|---|---|---|
| Reservation TTL | Legit drivers lose assigned spots while navigating. | Inventory is artificially exhausted after failed entries. |
| Sensor debounce | A brief sensor flicker releases occupied spots. | Real vacancies take too long to re-enter inventory. |
| Out-of-service recovery policy | Broken spots are reused too early. | Capacity remains lower than reality. |

---

## Ticket Lifecycle

Tickets capture the customer/session state. A ticket can be paid while the spot is
still occupied. That distinction is a common interview probe.

```mermaid
stateDiagram-v2
    [*] --> Issued
    Issued --> Active: confirmParked / set parkedAt
    Issued --> Expired: reservationExpired / release spot
    Active --> PaymentDue: quoteAtKioskOrExit / calculate fee
    PaymentDue --> Paid: paymentAuthorized / store paymentID
    Paid --> Closed: exitConfirmed / set closedAt
    Active --> Lost: lostTicketReported / use lost-ticket pricing
    Lost --> Paid: paymentAuthorized / store paymentID
    Paid --> PaymentDue: paymentGraceExpired [vehicle still inside] / recalculate fee
    PaymentDue --> Active: cancelExit / keep parked
```

Key invariant:

```text
TicketClosed implies SpotAvailable or SpotOutOfService.
TicketPaid does not imply SpotAvailable.
```

This is why `PayAndAuthorizeExit` and `ConfirmExited` are separate service
methods.

---

## Gate Lifecycle

Gate logic should be isolated from ticket and inventory logic. The parking service
commands the gate; the gate controller owns barrier state and fault handling.

```mermaid
stateDiagram-v2
    [*] --> Idle
    Idle --> Opening: openCommand [ticket valid] / start motor
    Opening --> Open: openLimitSwitch / stop motor
    Open --> Closing: vehiclePassed / start close timer
    Closing --> Idle: closedLimitSwitch / stop motor
    Opening --> Fault: motorTimeout / stop motor
    Closing --> Fault: obstructionTimeout / stop motor
    Fault --> Idle: technicianReset / clear fault
```

Gate failures do not corrupt business state. If an exit gate fails after payment,
the ticket remains `Paid`; the user can retry at another exit gate until the
payment grace window expires.

---

## Why Not a Simple Approach?

### Naive Approach 1: Scan Every Spot at Entry

```text
Entry request -> for each floor -> for each spot -> pick first available
```

Concrete failure:

```text
Lot: 20 floors * 500 spots = 10,000 spots
Gates: 8 entry gates
Rush: 100 cars/minute

Every entry request scans up to 10,000 spots.
If the scan runs under one global lock, all gates serialize.
If the scan runs without a lock, two gates can pick the same spot.
```

The issue is not only Big O. The issue is holding the wrong lock around the wrong
work.

### Naive Approach 2: Keep Only Counts Per Spot Type

```text
compactAvailable = 12
entry gate decrements count and prints "compact"
driver searches manually
```

This avoids double-assigning a specific spot because it does not assign one, but
it fails the stronger requirement: the system cannot guide the driver, cannot
support spot sensors cleanly, cannot reserve accessible or EV spots precisely,
and cannot answer "which spot is occupied by ticket T1?"

### Naive Approach 3: Release Spot Immediately After Payment

```text
10:00 driver pays at kiosk
10:01 system releases spot
10:02 another driver receives same spot
10:05 original driver is still loading bags
```

Payment settles money. It does not prove physical vacancy. Release must be tied
to exit confirmation or reconciled vacancy.

---

## Chosen Allocation Algorithm - Visualized

Use a two-step algorithm:

1. `AllocationPolicy` creates an ordered candidate list from a snapshot.
2. `SpotInventory.Reserve` tries to atomically reserve candidates until one
   succeeds.

Compatibility matrix:

| Vehicle request | Candidate spot order |
|---|---|
| Motorcycle | Motorcycle, Compact, Large |
| Car | Compact, Large |
| Car with EV charging | EV |
| Car with accessible permit | Accessible, Compact, Large |
| Truck | Large |

Candidate ordering can be nearest-to-entry, nearest-to-elevator, floor-priority,
tenant-priority, or a weighted combination.

Example:

```text
Request: Car at EntryGate E1
Policy: nearest compatible spot

Available candidates from snapshot:

Spot     Type       Floor  Distance(E1)  Compatible
B1-011   Compact    B1     24            yes
B1-014   EV         B1     18            no, EV held for EV unless overflow allowed
B2-101   Compact    B2     12            yes
B2-140   Large      B2     9             yes

Candidate order:
1. B2-101  Compact  distance 12
2. B1-011  Compact  distance 24
3. B2-140  Large    distance 9   // larger fallback after exact type
```

Concurrency race:

```text
Gate E1 snapshot says B2-101 is available
Gate E2 snapshot says B2-101 is available

E1 Reserve(B2-101, T1) -> success, B2-101 becomes Reserved(T1)
E2 Reserve(B2-101, T2) -> ErrSpotUnavailable
E2 tries next candidate -> success or no capacity
```

The policy is allowed to be stale because inventory is authoritative.

---

## Chosen Allocation Algorithm - Code

```go
type AllocationRequest struct {
    GateID  GateID
    Vehicle Vehicle
    At      time.Time
}

type SpotCandidate struct {
    SpotID SpotID
    Type   SpotType
    FloorID FloorID
    Score  int
    Version int64 // copied from inventory snapshot for stale-candidate detection
}

type AvailabilitySnapshot struct {
    CandidatesByType map[SpotType][]SpotCandidate
}

type nearestCompatiblePolicy struct {
    overflowToLarger bool
}

func (p nearestCompatiblePolicy) CandidateOrder(
    snapshot AvailabilitySnapshot,
    req AllocationRequest,
) []SpotCandidate {
    types := compatibleSpotTypes(req.Vehicle, p.overflowToLarger)
    out := make([]SpotCandidate, 0)

    for _, spotType := range types {
        candidates := append([]SpotCandidate(nil), snapshot.CandidatesByType[spotType]...)
        sort.Slice(candidates, func(i, j int) bool {
            if candidates[i].Score == candidates[j].Score {
                return candidates[i].SpotID < candidates[j].SpotID
            }
            return candidates[i].Score < candidates[j].Score
        })
        out = append(out, candidates...)
    }
    return out
}

func compatibleSpotTypes(v Vehicle, overflow bool) []SpotType {
    if v.Type == Motorcycle {
        if overflow {
            return []SpotType{MotorcycleSpot, CompactSpot, LargeSpot}
        }
        return []SpotType{MotorcycleSpot}
    }

    if v.Type == Truck {
        return []SpotType{LargeSpot}
    }

    if v.HasAccessiblePermit {
        return []SpotType{AccessibleSpot, CompactSpot, LargeSpot}
    }

    if v.NeedsEVCharging {
        return []SpotType{EVSpot}
    }

    return []SpotType{CompactSpot, LargeSpot}
}
```

```go
func (s *parkingService) OpenTicket(ctx context.Context, req EntryRequest) (Ticket, error) {
    if existing, ok, err := s.tickets.FindByEntryIdempotencyKey(ctx, req.IdempotencyKey); err != nil {
        return Ticket{}, err
    } else if ok {
        return existing, nil
    }

    now := s.clock.Now()
    ticketID := s.ids.NewTicketID()
    candidates := s.allocator.CandidateOrder(s.inventory.Snapshot(), AllocationRequest{
        GateID:  req.GateID,
        Vehicle: req.Vehicle,
        At:      now,
    })

    holdUntil := now.Add(10 * time.Minute)

    for _, candidate := range candidates {
        reservation, err := s.inventory.Reserve(ctx, candidate, ticketID, holdUntil)
        if errors.Is(err, ErrSpotUnavailable) {
            continue
        }
        if err != nil {
            return Ticket{}, err
        }

        ticket := Ticket{
            ID:          ticketID,
            Vehicle:     req.Vehicle,
            EntryGateID: req.GateID,
            SpotID:      reservation.SpotID,
            Status:      TicketIssued,
            IssuedAt:    now,
        }

        if err := s.tickets.SaveIssued(ctx, ticket, req.IdempotencyKey); err != nil {
            _ = s.inventory.Release(ctx, reservation.SpotID, ticketID, now)
            return Ticket{}, err
        }

        if err := s.gates.Open(ctx, req.GateID, "entry ticket issued"); err != nil {
            // Keep the ticket and reservation. The user can retry opening the gate
            // with the same idempotency key, or the reservation will expire.
            return ticket, err
        }

        return ticket, nil
    }

    return Ticket{}, ErrLotFull
}
```

The important detail is the compensation point. If ticket persistence fails after
reservation, release the spot. If gate opening fails after ticket persistence,
do not delete the ticket because the physical system may still complete the open
command or the user may retry.

---

## Payment and Exit Flow

```go
func (s *parkingService) PayAndAuthorizeExit(
    ctx context.Context,
    req ExitRequest,
) (Receipt, error) {
    ticket, err := s.tickets.Get(ctx, req.TicketID)
    if err != nil {
        return Receipt{}, err
    }

    if ticket.Status == TicketPaid {
        return Receipt{
            TicketID:  ticket.ID,
            PaymentID: ticket.PaymentID,
            Amount:    ticket.PaidAmount,
            PaidAt:    ticket.PaidAt,
        }, nil
    }

    if ticket.Status != TicketActive && ticket.Status != TicketPaymentDue && ticket.Status != TicketLost {
        return Receipt{}, ErrInvalidTicketState
    }

    quote, err := s.pricing.Quote(ticket, req.RequestedAt)
    if err != nil {
        return Receipt{}, err
    }

    paymentID, err := s.payments.Charge(ctx, quote.Amount, req.PaymentToken, req.IdempotencyKey)
    if err != nil {
        return Receipt{}, err
    }

    paid := ticket
    paid.Status = TicketPaid
    paid.ExitGateID = req.GateID
    paid.PaymentID = paymentID
    paid.PaidAmount = quote.Amount
    paid.PaidAt = req.RequestedAt

    if err := s.tickets.Update(ctx, paid, ticket.Version); err != nil {
        // Payment succeeded but local state update failed. Because Charge is
        // idempotent, retrying with the same key must not double-charge.
        return Receipt{}, err
    }

    if err := s.gates.Open(ctx, req.GateID, "payment authorized"); err != nil {
        return Receipt{}, err
    }

    return Receipt{
        TicketID:  paid.ID,
        PaymentID: paymentID,
        Amount:    quote.Amount,
        PaidAt:    paid.PaidAt,
    }, nil
}

func (s *parkingService) ConfirmExited(
    ctx context.Context,
    ticketID TicketID,
    gateID GateID,
    at time.Time,
) error {
    ticket, err := s.tickets.Get(ctx, ticketID)
    if err != nil {
        return err
    }
    if ticket.Status != TicketPaid {
        return ErrInvalidTicketState
    }

    closed := ticket
    closed.Status = TicketClosed
    closed.ExitGateID = gateID
    closed.ClosedAt = at

    if err := s.tickets.Update(ctx, closed, ticket.Version); err != nil {
        return err
    }
    return s.inventory.Release(ctx, ticket.SpotID, ticket.ID, at)
}
```

Do not hold an inventory lock during `PaymentGateway.Charge`. External calls are
slow and can fail independently. The only critical sections are ticket version
updates and spot transitions.

---

## Communication Protocol

The system can be implemented synchronously at the facade while still treating
hardware as event-driven:

```text
Entry gate adapter
    -> ParkingService.OpenTicket
        -> TicketRepository idempotency lookup
        -> AllocationPolicy candidate order
        -> SpotInventory Reserve
        -> TicketRepository SaveIssued
        -> GateController Open
    <- Ticket with assigned spot

Spot sensor adapter
    -> ParkingService.ConfirmParked(ticketID, spotID)
        -> SpotInventory Occupy
        -> TicketRepository Update(TicketActive)

Exit gate adapter
    -> ParkingService.PayAndAuthorizeExit
        -> PricingPolicy Quote
        -> PaymentGateway Charge
        -> TicketRepository Update(TicketPaid)
        -> GateController Open

Exit loop sensor
    -> ParkingService.ConfirmExited
        -> TicketRepository Update(TicketClosed)
        -> SpotInventory Release
```

For a single-process interview design, method calls are enough. If the interviewer
pushes on distributed deployment, the same boundaries map to APIs and durable
events, but that is HLD.

---

## Concurrency Model

Expected races:

| Race | Protection |
|---|---|
| Two entry gates reserve the same spot | `SpotInventory.Reserve` validates and mutates under per-spot or shard lock. |
| Entry request retries after timeout | Entry idempotency key returns the same issued ticket. |
| Payment terminal retries after network timeout | Payment idempotency key prevents double charge. |
| Spot sensor says empty while ticket is active | Reconcile as anomaly; do not release unless ticket is paid/closed or admin confirms. |
| Admin disables a spot while it is occupied | Mark as `OutOfServiceAfterRelease` or block future allocation without evicting current vehicle. |
| Payment succeeds but local ticket update fails | Retry with same payment idempotency key; provider returns same `PaymentID`. |

Recommended ownership:

```text
parkingService        -> stateless orchestration
TicketRepository      -> ticket version checks and idempotency
SpotInventory         -> spot locks, status transitions, availability index
GateController        -> gate FSM and hardware timeouts
PaymentGateway        -> external payment idempotency
```

Avoid one global lot mutex. Use either:

- per-spot locks, simple and precise;
- floor-level shard locks, easier index maintenance;
- single-threaded inventory event loop, simplest reasoning for one process.

For interviews, per-spot or floor-shard locks are usually enough. The key is that
allocation scoring must not hold the mutation lock while sorting candidates.

---

## Key Design Decisions and Rejected Alternatives

| Decision | Chosen | Rejected | Why |
|---|---|---|---|
| Assign specific spot | Yes | Count-only inventory | Needed for guidance, sensors, admin, and precise release. |
| Release spot on payment | No | Immediate release | Payment does not prove the vehicle left. |
| Allocation mutates inventory | No | Strategy reserves directly | Keeps policies testable and avoids policy code owning locks. |
| Spot sensors are authoritative | No | Trust every sensor edge | Sensors flicker; ticket state must validate release. |
| Pricing inside ticket | No | Ticket calculates fee | Pricing changes frequently and should be a strategy. |
| One huge service class | No | `ParkingLotManager` with all methods | Hides state ownership and makes concurrency ambiguous. |

---

## Edge Cases the Interviewer Will Probe

| Edge case | Expected handling |
|---|---|
| Lot becomes full between snapshot and reserve | `Reserve` returns `ErrSpotUnavailable`; try next candidate; eventually `ErrLotFull`. |
| Driver enters but never parks | reservation expires; ticket becomes `Expired`; spot returns to available. |
| Driver parks in the wrong spot | sensor event conflicts with reservation; flag violation and avoid corrupting the reserved spot. |
| Driver loses ticket | issue lost-ticket flow using plate search if available, otherwise charge lost-ticket fee. |
| Payment succeeds but gate fails | ticket remains `Paid`; retry gate open or use another exit before grace expires. |
| Driver pays but waits inside for an hour | after grace window, transition `Paid -> PaymentDue` and recalculate incremental fee. |
| Spot sensor says empty while unpaid ticket is active | mark anomaly; do not release automatically. |
| Admin disables an available spot | transition `Available -> OutOfService`; remove from index. |
| Admin disables an occupied spot | keep current ticket valid, prevent future allocation after release. |
| Motorcycle lot full but compact spots exist | policy decides whether overflow is allowed; compatibility matrix makes it explicit. |
| EV spots empty but normal cars waiting | policy decides whether EV spots are protected or allowed as overflow under high occupancy. |
| Duplicate entry request from same gate | idempotency key returns same ticket. |

---

## Extension Points

| Requirement | Extension |
|---|---|
| Advance booking | Add `BookingRepository` and make allocation consider time-window reservations. |
| Subscriptions or monthly passes | Add `EntitlementService` before pricing and payment. |
| Dynamic pricing | Swap `PricingPolicy` with occupancy/time/event-aware implementation. |
| License plate recognition | Add `VehicleIdentificationAdapter`; keep `Vehicle` as value input. |
| Valet mode | Add a different allocation policy and ticket workflow. |
| Multi-lot operator | Move from in-process repositories to service APIs; keep domain contracts stable. |
| Fraud detection | Observe ticket/payment events; do not put fraud rules inside inventory. |
| Electric charging billing | Add charging session state and pricing component, not fields on every ticket workflow. |

---

## Interview Delivery Order

In a 45-minute LLD interview, present in this order:

1. Clarify scope: assigned spot, sensors, payment timing, vehicle types.
2. State the core invariant: one active ticket per spot; payment does not release
   the spot.
3. Draw entities: `ParkingService`, `SpotInventory`, `AllocationPolicy`,
   `TicketRepository`, `PricingPolicy`, `PaymentGateway`, `GateController`.
4. Draw spot and ticket state machines.
5. Explain allocation: snapshot for scoring, atomic reserve for ownership.
6. Walk entry and exit flows.
7. Discuss concurrency and idempotency.
8. Finish with edge cases and extensions.

Avoid spending the first 20 minutes enumerating classes like `Floor`, `Panel`,
`Button`, and `Display`. Those are useful only after state ownership is clear.

---

## Staff-Level Summary

A strong Parking Lot LLD is built around a few invariants:

- `SpotInventory` is the only owner of mutable spot state.
- `AllocationPolicy` orders candidates but never reserves them.
- `Ticket` tracks the parking session; `Payment` tracks money; neither substitutes
  for physical vacancy.
- Entry and payment workflows must be idempotent because gates and terminals retry.
- External hardware is behind adapters and feeds typed events into the domain.
- Locks are short and local to inventory or ticket version updates; no external
  payment or hardware call happens while holding an inventory lock.

The design stays small, but every boundary has a reason. That is what separates a
senior/staff answer from a pile of classes.
