# Movie Ticket Booking System LLD

## Interview Positioning

Movie Ticket Booking (BookMyShow / Fandango / Ticketmaster) reads like a CRUD
catalog — "list movies, pick a seat, pay" — and the shallow candidate models it
that way: a `List<Seat>` on a `Show`, a status flag, an email at the end. A
staff-level interviewer is using the catalog as set dressing. The real exam is on
four axes:

- **Seat-allocation under concurrency.** Fifty thousand people refresh the page
  the instant *Avengers* opening-night seats drop. Two of them tap seat **H7**
  in the same 50ms window. Exactly one must win, the other must get a clean
  "taken", and *neither* may be blocked by a third user who is slowly typing a
  card number. This is a lost-update race wearing a UI.
- **The hold/payment decoupling.** A seat is not booked the instant it is
  selected — it is *held* while the user pays, and the hold must evaporate on its
  own if payment never completes. Conflating "selected", "held", and "booked"
  into one boolean is the single most common failure, and it is what causes
  real-world double-charges and ghost seats.
- **State as a machine, not a flag.** A booking walks Created → SeatsHeld →
  PaymentPending → Confirmed, with three distinct failure exits (expired,
  payment-failed, cancelled) each of which must *release inventory*. A seat has
  its own three-state lifecycle underneath. Flags cannot express "expired holds
  return to available but confirmed ones never do."
- **Pricing and payment as pluggable boundaries.** Weekend surge, premium rows,
  recliner tiers, and three payment providers must not force edits to the
  booking engine. This is where Strategy and an adapter boundary earn their keep.

The staff-level signal is not "I used Redis with a TTL". It is naming the
ownership and the atomicity boundary precisely:

> **The `Show` owns its seat inventory; a seat hold is an atomic, expiring claim
> over a subset of that inventory; payment runs entirely outside the lock; and
> confirmation is the only transition that converts a hold into a permanent
> booking — proven by structure, not by a held database row.**

The shallow answer locks the seat for the duration of the payment. The rigorous
answer holds for *seconds to acquire*, releases the lock immediately, lets a
short TTL guard the payment window, and makes double-booking impossible because
two holds over the same `ShowSeat` cannot both succeed an atomic compare-and-set.

---

## What Are We Designing?

An in-process movie-ticket booking engine that supports:

- Browsing **movies**, the **theaters/cinemas** showing them in a city, and the
  **shows** (showtimes) per theater.
- Rendering a **seat map** per show with each seat's type, price, and live
  status (available / held / booked).
- **Selecting seats** and placing a short-lived **hold** while the user pays.
- **Pricing** the selection through pluggable strategies (seat tier, weekend
  surge, dynamic demand).
- Taking **payment** through a pluggable gateway, then **confirming** the
  booking and issuing tickets.
- **Releasing** held seats automatically when the hold expires, or on explicit
  cancel / payment failure.
- **Notifying** the user on confirmation, expiry, and cancellation through
  pluggable channels.
- Handling **concurrent bookings** so a seat is sold at most once.

Not in scope: the distributed datastore choice, multi-region replication,
recommendation/search ranking, the front-end seat-map renderer, fraud scoring,
refunds accounting, and dynamic-pricing ML. Those are HLD or product concerns.
We design the object model, the seat-hold concurrency mechanism, and the two
state machines that make the engine correct in one process — with the seams
that let it scale out unchanged.

---

## Clarifying Questions

| Question | What it changes |
|---|---|
| Single process or distributed fleet? | Single process means the `SeatLockManager` is a mutex-guarded map with an expiry reaper. Distributed makes it a Redis `SET NX PX` (or Redlock) behind the same interface — the domain does not change. |
| Can a user select multiple seats in one booking? | Yes → the hold must be **all-or-nothing** across N seats. Acquiring 3 of 4 and failing the 4th must roll back the 3. This forces atomic multi-seat acquire, not a per-seat loop. |
| Is the hold duration fixed or configurable? | Configurable per show (high-demand premieres get 5 min, off-peak 10). The TTL lives on the hold, not hardcoded in the engine. |
| What happens to a hold if payment is slow? | The TTL expires it and the seats return to `Available`. The payment callback that arrives *after* expiry must be rejected idempotently, never double-charge or resurrect a sold seat. |
| Is pricing static per seat or dynamic? | Dynamic (surge, weekend, occupancy-based) → pricing must be a `PricingStrategy` computed at hold time and frozen onto the booking, so the user pays the quoted price even if demand spikes mid-payment. |
| Are payments synchronous or callback-based? | Real gateways are async (redirect + webhook). The booking must survive a process restart between "payment initiated" and "callback", so the booking is persisted in `PaymentPending` before the gateway call. |
| Can the same physical seat exist across shows? | Yes. `Seat` is the *physical* layout of a screen (row/col/type); `ShowSeat` is the *bookable inventory* — one per `(show, seat)`. Locking is on `ShowSeat`, never on `Seat`. |
| Must holds survive a crash? | In-process: no (reaper rebuilds from TTLs). Distributed: the TTL lives in Redis, which outlives an app node — that is the whole point of externalising the lock. |
| Is overbooking ever allowed? | Never for assigned-seating cinemas. The invariant is hard: a `ShowSeat` is booked by at most one booking, forever. |
| Do we support seat-type upgrades / blocking aisle pairs? | Out of scope for v1, but `PricingStrategy` and an `AllocationPolicy` seam are where they would land — flagged, not built. |

**Assumptions for this design:** single process with a swap-in distributed lock
seam, multi-seat all-or-nothing holds, per-show configurable TTL, dynamic
pricing frozen at hold time, async (callback) payment with idempotent
confirmation, assigned seating with a hard no-double-book invariant,
notifications dispatched asynchronously.

---

## How We Derive the Entities

Start from the problem-domain nouns and filter hard. The filter step is where
staff-level modeling shows: splitting **Seat** (physical layout) from
**ShowSeat** (per-show inventory), and collapsing **Ticket** into a projection
of a confirmed **Booking**, signals that we model the unit of *contention*
rather than the surface vocabulary.

**Step 1 — Nouns from the problem statement:**

> Movie, theater, cinema, screen, auditorium, show, showtime, seat, seat type,
> seat map, booking, ticket, user, payment, price, hold, lock, city, status,
> notification.

**Step 2 — Filter the nouns.**

| Noun | Keep? | Reason |
|---|---:|---|
| Movie | Yes | Catalog entity: title, language, duration, certification. Pure data, no behaviour. |
| Theater / Cinema | Yes | A venue in a city that owns one or more screens. The search root for "where can I watch X". |
| Screen / Auditorium | Yes | The physical room with a fixed seat layout. Owns `Seat`s. Distinct from the venue. |
| Show / Showtime | **Yes (aggregate root)** | A `(movie, screen, startTime)` screening. **Owns the seat inventory and is the unit of allocation serialization.** The transaction boundary. |
| Seat | Yes (immutable layout) | A physical position `(row, col, type)` in a screen. Shared by every show on that screen. Never locked directly. |
| ShowSeat | **Yes (inventory unit)** | The `(show, seat)` pairing carrying status and frozen price. **The unit of locking and the thing that gets booked.** Derived, but the most important entity in the design. |
| Seat type | Enum + price tier | `Normal / Premium / Recliner`. Drives pricing, not its own entity. |
| Seat map | Query view | The rendered grid of `ShowSeat`s for a show. Not stored; a read projection. |
| Booking | **Yes (aggregate)** | A user's transaction over a set of `ShowSeat`s: amount, status, version, hold reference. The write-side aggregate. |
| Ticket | Collapsed | A confirmed `Booking` projected to a printable/QR artifact. No independent lifecycle. |
| Hold / Lock | **Yes (value + manager)** | A `SeatHold` value (showId, seatIds, userId, expiresAt) plus a `SeatLockManager` that grants it atomically. The concurrency primitive. |
| Payment | Yes (boundary) | An external gateway interaction. Modelled as a `PaymentGateway` adapter, not a stored aggregate; its *result* lives on the booking. |
| Price | Strategy | Computed by `PricingStrategy`, frozen onto `ShowSeat`/`Booking`. Not an entity. |
| User | Yes | Identity: id, name, email/phone for notification. |
| City | Collapsed | A field on `Theater` and a search filter. Not an entity. |
| Status | Enum | `SeatStatus`, `BookingStatus`, `PaymentStatus`. State, not entity. |
| Notification | Yes | An outbound event delivered via channels. Owned by the dispatcher. |

**Step 3 — One responsibility per surviving entity:**

```text
BookingService     -> orchestrate select → hold → price → pay → confirm
ShowRepository     -> load shows and their ShowSeat inventory
BookingRepository  -> persist booking aggregates by id (CAS on version)
SeatLockManager    -> grant/release atomic, expiring holds over ShowSeats
PricingStrategy    -> compute the price of a seat selection for a show
PaymentGateway     -> charge a payment method; report success/failure async
NotificationDispatcher -> deliver booking events via channels, with retry
Clock              -> single source of "now"; injectable for tests; drives TTL
Movie              -> catalog: title, language, duration, certification
Theater            -> venue: name, city, screens
Screen             -> room: physical Seat layout
Show               -> aggregate: movie, screen, startTime, ShowSeat inventory
Seat               -> immutable physical position (row, col, type)
ShowSeat           -> per-show inventory unit: status, frozen price, version
Booking            -> aggregate: user, show, seats, amount, status, hold, version
SeatHold           -> immutable claim: showId, seatIds, userId, expiresAt
User               -> identity: id, name, email, phone
```

---

## Design Patterns Used (and Why)

| Pattern | Where | Why it fits |
|---|---|---|
| **State** | `Booking` (Created→…→Confirmed) and `ShowSeat` (Available→Held→Booked) | Each entity has illegal transitions (a Confirmed booking can't go back to SeatsHeld; a Booked seat can't expire). Encoding transitions as a machine makes illegal moves unrepresentable — a boolean flag cannot. |
| **Strategy** | `PricingStrategy`, `PaymentGateway` | "What does this seat cost" and "how do we charge" each have many valid implementations (flat / weekend-surge / demand; Stripe / Razorpay / wallet). Swapping one must not touch the booking engine. |
| **Repository** | `ShowRepository`, `BookingRepository` | Hides storage. Tests wire in-memory fakes; production swaps SQL/Redis. The domain never sees a query language. |
| **Adapter (Lock)** | `SeatLockManager` | The same interface fronts an in-process mutex+map *and* a Redis `SET NX PX`. The concurrency *contract* is fixed; the *mechanism* is swappable for scale-out. This is the single most important seam. |
| **Observer** | `NotificationDispatcher` | Confirmation, expiry, and cancel events fan out to email/SMS/push without the booking engine knowing how many channels exist. |
| **Command** | hold-expiry as a scheduled `ReleaseHold` | The TTL reaper enqueues a release command keyed by `holdId`; idempotent so a late manual release and the reaper can't double-free. |
| **Optimistic Concurrency** | `ShowSeat.version`, `Booking.version`, CAS on save | Defence-in-depth: even if two requests bypass the per-show stripe (distributed scale-out), the CAS on `ShowSeat.version` aborts the loser. |
| **Singleton (composition root)** | wiring of repos, lock manager, dispatcher | One place constructs concrete implementations and injects them. Not a global; a single composition root. |

### SOLID in This Design

- **SRP.** Each type changes for exactly one reason. `Show` changes when the
  inventory shape changes; `SeatLockManager` changes when the locking mechanism
  changes; `PricingStrategy` changes when pricing rules change;
  `NotificationDispatcher` changes when channels or retry policy change. The
  booking engine changes for none of these.
- **OCP.** Adding weekend surge pricing is a new `PricingStrategy` wired at the
  composition root — zero edits to `BookingService`. Adding a payment provider
  is a new `PaymentGateway`. Moving from one process to a cluster is a new
  `SeatLockManager` implementation. The engine is closed to modification on all
  three axes.
- **LSP.** Every `SeatLockManager` must satisfy: *(1) `Acquire` is atomic and
  all-or-nothing across the requested seats — it grants the entire set or none.
  (2) A granted hold is exclusive until it is released or its `expiresAt`
  passes. (3) `Release` is idempotent on `holdId`.* An implementation that
  grants a partial set, or lets two holds co-exist over one `ShowSeat`, breaks
  the no-double-book invariant. Every `PaymentGateway.Charge` must be idempotent
  on `idempotencyKey`.
- **ISP.** `ShowRepository` is split into `ShowReader` (seat-map and lookup
  queries) and `ShowWriter` (commit booked seats). The pricing path and the UI
  take only `ShowReader`; only confirmation takes `ShowWriter`. This keeps the
  read path structurally unable to mutate inventory.
- **DIP.** `BookingService` never constructs a clock, repository, lock manager,
  pricing strategy, gateway, or dispatcher. All are injected via interfaces at
  construction time. The composition root is the only place that names concrete
  types.

---

## Core Types

### Primitives and Enums

```go
type (
    MovieID   string
    TheaterID string
    ScreenID  string
    ShowID    string
    SeatID    string // physical seat: "R10-C7" within a screen
    BookingID string
    HoldID    string
    UserID    string
    PaymentID string
)

type SeatType uint8

const (
    SeatNormal SeatType = iota
    SeatPremium
    SeatRecliner
)

// SeatStatus is the per-show inventory lifecycle of one ShowSeat.
type SeatStatus uint8

const (
    SeatAvailable SeatStatus = iota
    SeatHeld                  // claimed by a live hold; not yet paid
    SeatBooked                // permanently sold; terminal
)

// BookingStatus is the booking aggregate lifecycle.
type BookingStatus uint8

const (
    BookingCreated        BookingStatus = iota
    BookingSeatsHeld                    // hold acquired, awaiting payment start
    BookingPaymentPending               // gateway charge in flight
    BookingConfirmed                    // paid + seats committed; terminal-success
    BookingExpired                      // hold TTL lapsed; terminal-fail
    BookingPaymentFailed                // gateway declined; terminal-fail
    BookingCancelled                    // user/admin cancelled; terminal-fail
)

type PaymentStatus uint8

const (
    PayInitiated PaymentStatus = iota
    PaySucceeded
    PayFailed
)
```

### Value Types (immutable)

```go
// Money is integer minor-units (paise/cents) to avoid float drift.
type Money struct {
    Amount   int64
    Currency string // "INR", "USD"
}

func (m Money) Add(o Money) Money { return Money{m.Amount + o.Amount, m.Currency} }

// Seat is the immutable physical layout of a position in a screen. It is shared
// by every show on that screen and is NEVER locked or booked directly.
type Seat struct {
    ID   SeatID
    Row  int
    Col  int
    Type SeatType
}

// SeatHold is an immutable, expiring claim over a set of ShowSeats. Granted by
// the SeatLockManager. The TTL is encoded as an absolute instant so expiry is a
// pure comparison against Clock.Now() — no per-hold timer required.
type SeatHold struct {
    ID        HoldID
    ShowID    ShowID
    SeatIDs   []SeatID
    UserID    UserID
    ExpiresAt time.Time // absolute; Held → Available when Now() >= ExpiresAt
}

func (h SeatHold) Expired(now time.Time) bool { return !now.Before(h.ExpiresAt) }
```

### Interfaces

```go
// Clock is the sole source of "now" and the basis for TTL expiry.
// Production wires a wall clock; tests wire a deterministic fake.
type Clock interface {
    Now() time.Time
}

// ShowReader is the read side: seat maps, pricing inputs, lookups.
// Called by the UI, the pricing path, and the conflict-free seat-map render.
type ShowReader interface {
    GetShow(id ShowID) (*Show, error)
    SeatMap(id ShowID) ([]ShowSeatView, error) // status snapshot for rendering
}

// ShowWriter is the write side: commit held seats to Booked. Called only by
// the confirmation path, only after payment succeeds.
type ShowWriter interface {
    CommitBooked(showID ShowID, seatIDs []SeatID, version map[SeatID]uint64) error // CAS per seat
}

// SeatLockManager grants and releases atomic, expiring holds over ShowSeats.
// THE concurrency boundary. In-process: mutex + map + reaper. Distributed:
// Redis SET NX PX. Implementations must honour the LSP contract above.
type SeatLockManager interface {
    Acquire(showID ShowID, seatIDs []SeatID, uid UserID, ttl time.Duration) (SeatHold, error) // all-or-nothing
    Release(holdID HoldID) error // idempotent
    IsHeld(showID ShowID, seatID SeatID) bool
}

// PricingStrategy computes the price of a seat selection for a show. Pure
// function of (show, seats, now). Frozen onto the booking at hold time.
type PricingStrategy interface {
    Price(show *Show, seatIDs []SeatID, now time.Time) (Money, error)
}

// PaymentGateway charges a payment method. Async in reality: Charge initiates,
// the callback resolves. Must be idempotent on idempotencyKey.
type PaymentGateway interface {
    Charge(bookingID BookingID, amount Money, idempotencyKey string) (PaymentID, error)
    Verify(paymentID PaymentID) (PaymentStatus, error)
}

// NotificationChannel is the boundary to one delivery transport. Idempotent on
// the event id; distinguishes transient (retry) from permanent errors.
type NotificationChannel interface {
    Name() string
    Deliver(evt BookingEvent) error
}

// NotificationDispatcher publishes booking events to subscribed channels.
type NotificationDispatcher interface {
    Publish(evt BookingEvent)
}
```

---

## Entity and Communication Diagram

```mermaid
classDiagram
    %% ── Interfaces ─
    class Clock {
        <<interface>>
        +Now() time.Time
    }
    class ShowReader {
        <<interface>>
        +GetShow(id ShowID) Show
        +SeatMap(id ShowID) []ShowSeatView
    }
    class ShowWriter {
        <<interface>>
        +CommitBooked(showID ShowID, seatIDs []SeatID, version map) error
    }
    class SeatLockManager {
        <<interface>>
        +Acquire(showID ShowID, seatIDs []SeatID, uid UserID, ttl Duration) SeatHold
        +Release(holdID HoldID) error
        +IsHeld(showID ShowID, seatID SeatID) bool
    }
    class PricingStrategy {
        <<interface>>
        +Price(show Show, seatIDs []SeatID, now time.Time) Money
    }
    class PaymentGateway {
        <<interface>>
        +Charge(bookingID BookingID, amount Money, key string) PaymentID
        +Verify(paymentID PaymentID) PaymentStatus
    }
    class NotificationChannel {
        <<interface>>
        +Name() string
        +Deliver(evt BookingEvent) error
    }
    class NotificationDispatcher {
        <<interface>>
        +Publish(evt BookingEvent) void
    }

    %% ── Concrete classes ─
    class BookingService {
        -shows ShowReader
        -showW ShowWriter
        -bookings BookingRepository
        -locks SeatLockManager
        -pricing PricingStrategy
        -gateway PaymentGateway
        -dispatcher NotificationDispatcher
        -clock Clock
        +SelectSeats(cmd SelectCmd) (Quote, error)
        +InitiatePayment(bookingID BookingID) error
        +ConfirmPayment(bookingID BookingID, paymentID PaymentID) error
        +Cancel(bookingID BookingID) error
    }
    class InMemoryLockManager {
        -mu sync.Mutex
        -held map~SeatID, SeatHold~
        -clock Clock
        +Acquire(showID ShowID, seatIDs []SeatID, uid UserID, ttl Duration) SeatHold
        +Release(holdID HoldID) error
        +IsHeld(showID ShowID, seatID SeatID) bool
        -reap() void
    }
    class RedisLockManager {
        -rdb RedisClient
        +Acquire(showID ShowID, seatIDs []SeatID, uid UserID, ttl Duration) SeatHold
        +Release(holdID HoldID) error
        +IsHeld(showID ShowID, seatID SeatID) bool
    }
    class WeekendSurgePricing {
        -base map~SeatType, Money~
        -surge float64
        +Price(show Show, seatIDs []SeatID, now time.Time) Money
    }
    class OutboxDispatcher {
        -outbox chan~BookingEvent~
        -channels []NotificationChannel
        +Publish(evt BookingEvent) void
        -worker() void
    }
    class InMemoryShowRepo {
        -mu sync.RWMutex
        -shows map~ShowID, Show~
        +GetShow(id ShowID) Show
        +SeatMap(id ShowID) []ShowSeatView
        +CommitBooked(showID ShowID, seatIDs []SeatID, version map) error
    }

    %% ── Value / domain types ─
    class Movie {
        +ID MovieID
        +Title string
        +Language string
        +Duration time.Duration
    }
    class Theater {
        +ID TheaterID
        +Name string
        +City string
        +ScreenIDs []ScreenID
    }
    class Screen {
        +ID ScreenID
        +TheaterID TheaterID
        +Seats []Seat
    }
    class Show {
        +ID ShowID
        +MovieID MovieID
        +ScreenID ScreenID
        +StartTime time.Time
        +Seats map~SeatID, ShowSeat~
    }
    class Seat {
        +ID SeatID
        +Row int
        +Col int
        +Type SeatType
    }
    class ShowSeat {
        +SeatID SeatID
        +Status SeatStatus
        +Price Money
        +Version uint64
    }
    class Booking {
        +ID BookingID
        +UserID UserID
        +ShowID ShowID
        +SeatIDs []SeatID
        +Amount Money
        +Status BookingStatus
        +HoldID HoldID
        +PaymentID PaymentID
        +Version uint64
    }
    class SeatHold {
        +ID HoldID
        +ShowID ShowID
        +SeatIDs []SeatID
        +UserID UserID
        +ExpiresAt time.Time
    }
    class User {
        +ID UserID
        +Name string
        +Email string
    }
    class BookingEvent {
        +Kind EventKind
        +BookingID BookingID
        +UserID UserID
        +At time.Time
    }

    %% ── Realizations ─
    InMemoryLockManager ..|> SeatLockManager
    RedisLockManager ..|> SeatLockManager
    WeekendSurgePricing ..|> PricingStrategy
    OutboxDispatcher ..|> NotificationDispatcher
    InMemoryShowRepo ..|> ShowReader
    InMemoryShowRepo ..|> ShowWriter

    %% ── Aggregations / dependencies ─
    BookingService o-- "1" ShowReader
    BookingService o-- "1" ShowWriter
    BookingService o-- "1" SeatLockManager
    BookingService o-- "1" PricingStrategy
    BookingService o-- "1" PaymentGateway
    BookingService o-- "1" NotificationDispatcher
    BookingService o-- "1" Clock
    OutboxDispatcher o-- "*" NotificationChannel
    Theater *-- "*" Screen
    Screen *-- "*" Seat
    Show *-- "*" ShowSeat
    BookingService ..> Booking
    BookingService ..> SeatHold
    BookingService ..> Quote
    OutboxDispatcher ..> BookingEvent
```

---

## Conceptual Foundations Needed Before Behavior

### What Is a Seat Hold (and why "selected ≠ booked")

The entire correctness of the system rests on a three-way distinction that the
naive model flattens:

- **Available** — nobody has a claim. Renderable as bookable.
- **Held** — a user has an *exclusive, expiring* claim while they pay. It is not
  sold; if the user vanishes, it must self-heal back to Available.
- **Booked** — permanently sold. Terminal. Never reverts to Available (a refund
  is a *new* inventory event, not a state regression).

A hold has three properties that make it the right primitive:

1. **Atomic and all-or-nothing.** Acquiring seats {H5, H6, H7} either grants all
   three or none. A partial grant would strand seats and corrupt the seat map.
2. **Exclusive.** While held, no other acquire over any of those seats succeeds.
3. **Self-expiring.** The hold carries an absolute `ExpiresAt`. Expiry is a
   comparison, not an event we must remember to fire — so a crashed process or a
   lost timer cannot leak a permanent lock.

**Why not a boolean `isBooked` on the seat?** Because it cannot express "claimed
but not yet paid, and will free itself in 6 minutes." With one boolean you either
mark the seat booked on *selection* (and a user who abandons checkout
permanently kills the seat) or you mark it only on *payment* (and two users both
pass the "is it booked?" check, both pay, and you sell H7 twice). The hold is the
missing third state that closes both holes.

### What Is an Atomic Compare-and-Set, and why it beats "check then write"

The classic double-booking bug is a read-modify-write that is not atomic:

```text
T1: read H7.status == Available   ─┐
T2: read H7.status == Available    │  both read "Available"
T1: write H7.status = Held         │  both proceed
T2: write H7.status = Held        ─┘  H7 held twice → later booked twice
```

The fix is to make "claim H7 only if it is currently Available" a *single
indivisible operation*. In-process that is a mutex around the check-and-set. In
Redis it is `SET seat:H7 <holdId> NX PX 360000` — `NX` ("set if not exists")
makes the existence check and the write one atomic command, and Redis's
single-threaded execution guarantees exactly one of two racing `SET NX` wins.
The CAS on `ShowSeat.version` at commit time is the same idea at the database
layer: defence-in-depth if the lock layer is ever bypassed.

---

## External Inputs to the System

The booking engine has two external boundaries it does not control: the
**payment gateway** (async, may call back twice, may time out) and the **clock**
(drives every TTL). Both are modelled as injected interfaces with in-memory
fakes for tests.

| External signal | Typed software event | Handling |
|---|---|---|
| User taps "select seats" | `SelectCmd{showID, seatIDs, userID}` | `BookingService.SelectSeats` → acquire hold, freeze price, return `Quote`. |
| Gateway success webhook | `ConfirmPayment(bookingID, paymentID)` | Verify with gateway, commit seats, confirm booking — idempotent on `bookingID`. |
| Gateway failure webhook | `PaymentFailed(bookingID)` | Release hold, move booking to `BookingPaymentFailed`. |
| TTL elapses | reaper observes `Now() >= ExpiresAt` | Release hold, move booking (if still pending) to `BookingExpired`, restore seats to Available. |
| User taps "cancel" | `Cancel(bookingID)` | Release hold if held; if already Confirmed, route to refund (out of scope), never silently revert inventory. |

The gateway adapter wraps the real provider SDK and is replaced in tests by a
`FakeGateway` that lets the test script success, decline, timeout, and
duplicate-callback deterministically.

---

## Core State Machine: Booking Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Created : SelectSeats received
    Created --> SeatsHeld : Acquire succeeds / price frozen
    Created --> [*] : Acquire fails [seat taken] / return ErrSeatUnavailable
    SeatsHeld --> PaymentPending : InitiatePayment / gateway.Charge
    SeatsHeld --> Expired : hold TTL lapsed / release seats
    SeatsHeld --> Cancelled : user cancels / release seats
    PaymentPending --> Confirmed : callback success [verified] / CommitBooked + notify
    PaymentPending --> PaymentFailed : callback declined / release seats + notify
    PaymentPending --> Expired : TTL lapsed before callback / release + reject late callback
    Confirmed --> [*]
    Expired --> [*]
    PaymentFailed --> [*]
    Cancelled --> [*]
```

Two invariants the diagram encodes:

- **Every failure exit releases inventory.** `Expired`, `PaymentFailed`, and
  `Cancelled` all run the release path. The only state that *keeps* the seats is
  `Confirmed`, and it does so by converting the hold into a permanent `Booked`
  commit, not by leaving the hold dangling.
- **`Confirmed` is reachable only from `PaymentPending` with a verified
  payment.** There is no edge from `SeatsHeld` straight to `Confirmed` — you
  cannot confirm without going through payment, and you cannot mark
  payment-pending without an active hold.

---

## Sub-Component Lifecycle: ShowSeat and the Hold Reaper

The `ShowSeat` is the most contended object in the system — it is what 50,000
users fight over — so its lifecycle and the reaper that heals expired holds get
their own treatment.

### ShowSeat state machine

```mermaid
stateDiagram-v2
    [*] --> Available
    Available --> Held : Acquire CAS wins
    Held --> Booked : CommitBooked [payment verified]
    Held --> Available : hold released or TTL expired
    Booked --> [*]
```

The asymmetry is the whole point: `Held → Available` is reversible (self-healing)
but `Held → Booked` is one-way. A `Booked` seat has no outgoing edge — it is sold
forever (refunds create new inventory events, they do not walk this machine
backwards).

### Why the reaper is the fault-prone part

A hold's TTL is its safety net, but *something* must turn an expired TTL into an
actual inventory release. Two designs exist and only one is robust:

- **Eager (timer-per-hold):** start a `time.AfterFunc` on each acquire. Simple,
  but a process restart loses every timer and every hold leaks permanently. A
  million live holds is a million goroutines. Rejected.
- **Lazy + sweep (chosen):** expiry is an absolute instant on the hold. Two
  forces collapse it:
  1. **Lazy check on access** — any `Acquire` or `SeatMap` that touches an
     expired hold treats the seat as Available and overwrites the stale entry.
     This means a seat is *never observed as held past its TTL*, even if the
     sweeper is behind.
  2. **Background sweep** — a single reaper goroutine periodically scans for
     `Now() >= ExpiresAt`, releases them, and transitions any still-pending
     booking to `Expired`. This bounds memory; lazy check bounds correctness.

### Reaper normal path (annotated)

```
[hold H acquired]                      [t = T0]   ExpiresAt = T0 + 6m
   seats {H7} → Held
        │
        │  user pays at T0+2m → CommitBooked → {H7} Booked
        │  Release(H) called → map entry for H7 removed
        ▼
[reaper tick at T0+6m]  scans → H already gone → no-op (idempotent)
```

### Reaper expiry/escalation path

```
[hold H acquired]     ExpiresAt = T0 + 6m   booking B = SeatsHeld
   t=T0+1m  InitiatePayment → B = PaymentPending, gateway.Charge sent
   t=T0+6m  reaper tick: Now() >= ExpiresAt
              ├─ Release(H): {H7} Held → Available
              ├─ B PaymentPending → Expired
              └─ emit BookingExpired event
   t=T0+7m  LATE gateway success callback arrives for B
              └─ ConfirmPayment sees B.Status == Expired (terminal)
                 → reject idempotently, trigger auto-refund, DO NOT book H7
```

The late-callback row is the one most candidates miss: payment can succeed
*after* the hold expired and the seat was resold. Confirmation must be guarded
by the booking's terminal state, and a post-expiry success must refund, never
resurrect.

### Tuning knobs

| Knob | Too low | Too high |
|---|---|---|
| Hold TTL | Users get kicked mid-payment; abandoned-cart rate spikes. | Abandoned holds starve inventory; premiere seats look sold-out while nobody pays. 5–10 min is the industry norm. |
| Reaper interval | CPU burns scanning; lock contention with acquirers. | Memory grows with dead holds (bounded only by lazy check); pending bookings linger in `PaymentPending` longer before flipping to `Expired`. |

---

## Why Not a Simple/Naive Approach?

### Naive: check-then-set without atomicity

```text
two users, seat H7, no lock:
  U1: read H7 == Available      U2: read H7 == Available
  U1: set H7 = Booked           U2: set H7 = Booked
  result: H7 sold to BOTH → double charge, one angry customer at the door
```

The read and the write are separated by a window the scheduler can interleave.
This is the textbook lost update. Fatal.

### Naive: hold a database row lock for the whole payment

```text
U1 selects H7 → BEGIN; SELECT ... FOR UPDATE (locks H7 row)
U1 walks away to find their wallet ........ 5 minutes ........
   row lock held the entire time
   DB connection pinned the entire time
   every other user's "is H7 free?" blocks or spins
500 concurrent slow payers → 500 pinned connections → pool exhausted → site down
```

Pessimistic locking across human think-time does not scale. The lock duration is
coupled to the slowest user's typing speed.

### Naive: one global mutex around the whole booking call

```text
200 bookings/sec, each holds the global lock for ~4ms of pricing + I/O
+ the payment call (200–2000ms) inside the lock
→ throughput collapses to <5 bookings/sec; one slow gateway call wedges everyone
```

A single lock makes *different shows* — which never contend — serialize against
each other. The contention boundary is wrong.

### Chosen: short atomic hold, payment outside the lock, per-show serialization

The lock is held only for the *microseconds* of the atomic acquire, then
released. The TTL — not a held lock — guards the multi-minute payment window. The
serialization boundary is the **show**, because two seats in different shows can
never collide, and two seats in the same show collide only through that show's
`ShowSeat` map. Payment runs with no lock held at all.

---

## Chosen Algorithm — Visualised

### All-or-nothing multi-seat acquire

```
request: hold {H5, H6, H7} for show S, ttl 6m

phase 1 — probe all under one critical section:
   ┌─ lock(showStripe[S]) ──────────────────────────┐
   │  H5: Available? ✓   H6: Available? ✓   H7: ✓    │
   │  (any one taken → release nothing, return err)  │
   │  all free → set H5,H6,H7 = Held(holdId, T0+6m)  │
   └─ unlock ────────────────────────────────────────┘
   grant SeatHold{H5,H6,H7, ExpiresAt=T0+6m}
```

The probe and the set happen inside one critical section so no other acquirer
can slip between "all free" and "all held". If H6 is taken, H5 and H7 are left
untouched — we never half-claim.

### Confirm converts hold → booked under CAS

```
seat   pre-commit version   action
H7     v=3 (Held)           CommitBooked if version==3 → v=4 (Booked)
                            if version != 3 → ErrStale → abort, do not book
```

Even if a rogue path mutated H7 between hold and commit, the version CAS catches
it. Confirmation is the *only* writer of `SeatBooked`.

### Per-show striping (the contention map)

```
   Show A stripe ──► [chan acquireReq] ──► worker A (sole writer of A's seats)
   Show B stripe ──► [chan acquireReq] ──► worker B (sole writer of B's seats)
   Show C stripe ──► [chan acquireReq] ──► worker C
        (A, B, C never coordinate — disjoint inventory)
```

---

## Chosen Algorithm — Code

The in-process `SeatLockManager` — the heart of the design. Lock held only for
the check-and-set; nothing slow runs inside it.

```go
type InMemoryLockManager struct {
    mu    sync.Mutex
    held  map[seatKey]SeatHold // key = (showID, seatID) -> live hold
    byID  map[HoldID][]seatKey // holdID -> its seats, for O(1) release
    clock Clock
}

type seatKey struct {
    show ShowID
    seat SeatID
}

var (
    ErrSeatUnavailable = errors.New("seat unavailable")
    ErrHoldNotFound    = errors.New("hold not found")
)

// Acquire is atomic and all-or-nothing. Critical section covers probe + set
// only — no I/O, no payment, no pricing inside the lock.
func (m *InMemoryLockManager) Acquire(showID ShowID, seatIDs []SeatID,
    uid UserID, ttl time.Duration) (SeatHold, error) {

    now := m.clock.Now()
    m.mu.Lock()
    defer m.mu.Unlock()

    // Phase 1: probe every seat. A live (non-expired) hold blocks the acquire.
    for _, sid := range seatIDs {
        k := seatKey{showID, sid}
        if h, ok := m.held[k]; ok && !h.Expired(now) {
            return SeatHold{}, ErrSeatUnavailable // partial-claim impossible: we set nothing
        }
    }

    // Phase 2: all free (or all stale) -> claim the whole set under the lock.
    hold := SeatHold{
        ID:        HoldID(newID()),
        ShowID:    showID,
        SeatIDs:   append([]SeatID(nil), seatIDs...),
        UserID:    uid,
        ExpiresAt: now.Add(ttl),
    }
    keys := make([]seatKey, 0, len(seatIDs))
    for _, sid := range seatIDs {
        k := seatKey{showID, sid}
        m.held[k] = hold // lazy overwrite of any stale (expired) hold
        keys = append(keys, k)
    }
    m.byID[hold.ID] = keys
    return hold, nil
}

// Release is idempotent: releasing an unknown or already-freed hold is a no-op.
func (m *InMemoryLockManager) Release(holdID HoldID) error {
    m.mu.Lock()
    defer m.mu.Unlock()
    keys, ok := m.byID[holdID]
    if !ok {
        return nil // idempotent: reaper and manual cancel can both call this
    }
    for _, k := range keys {
        if h, ok := m.held[k]; ok && h.ID == holdID {
            delete(m.held, k)
        }
    }
    delete(m.byID, holdID)
    return nil
}

// IsHeld respects expiry without mutating: a stale hold reads as not-held.
func (m *InMemoryLockManager) IsHeld(showID ShowID, seatID SeatID) bool {
    m.mu.Lock()
    defer m.mu.Unlock()
    h, ok := m.held[seatKey{showID, seatID}]
    return ok && !h.Expired(m.clock.Now())
}

// reap runs in one goroutine; bounds memory by dropping expired holds.
func (m *InMemoryLockManager) reap() {
    now := m.clock.Now()
    m.mu.Lock()
    defer m.mu.Unlock()
    for id, keys := range m.byID {
        if h, ok := m.held[keys[0]]; ok && h.Expired(now) {
            for _, k := range keys {
                if cur, ok := m.held[k]; ok && cur.ID == id {
                    delete(m.held, k)
                }
            }
            delete(m.byID, id)
        }
    }
}
```

The Redis implementation behind the same interface — one atomic Lua script makes
the multi-seat acquire all-or-nothing across nodes:

```go
// KEYS = seat keys, ARGV[1] = holdId, ARGV[2] = ttlMillis.
// Returns 1 if ALL seats were free and got claimed, 0 if any was taken.
const acquireLua = `
for i = 1, #KEYS do
  if redis.call('EXISTS', KEYS[i]) == 1 then return 0 end
end
for i = 1, #KEYS do
  redis.call('SET', KEYS[i], ARGV[1], 'PX', tonumber(ARGV[2]))
end
return 1`
```

The booking orchestration — note payment runs with **no lock held**:

```go
func (s *BookingService) SelectSeats(cmd SelectCmd) (Quote, error) {
    show, err := s.shows.GetShow(cmd.ShowID)
    if err != nil {
        return Quote{}, err
    }
    // 1. Atomic hold — microseconds. Lock released before we return.
    hold, err := s.locks.Acquire(cmd.ShowID, cmd.SeatIDs, cmd.UserID, holdTTL(show))
    if err != nil {
        return Quote{}, ErrSeatUnavailable
    }
    // 2. Freeze the price at hold time so demand spikes don't change the quote.
    amount, err := s.pricing.Price(show, cmd.SeatIDs, s.clock.Now())
    if err != nil {
        _ = s.locks.Release(hold.ID)
        return Quote{}, err
    }
    // 3. Persist the booking BEFORE any gateway call so a crash is recoverable.
    b := &Booking{
        ID: BookingID(newID()), UserID: cmd.UserID, ShowID: cmd.ShowID,
        SeatIDs: cmd.SeatIDs, Amount: amount, Status: BookingSeatsHeld,
        HoldID: hold.ID, Version: 1,
    }
    if err := s.bookings.Save(b); err != nil {
        _ = s.locks.Release(hold.ID)
        return Quote{}, err
    }
    return Quote{BookingID: b.ID, Amount: amount, ExpiresAt: hold.ExpiresAt}, nil
}

// ConfirmPayment is idempotent and guarded by the booking's terminal state.
func (s *BookingService) ConfirmPayment(bookingID BookingID, pid PaymentID) error {
    b, err := s.bookings.Find(bookingID)
    if err != nil {
        return err
    }
    if b.Status == BookingConfirmed {
        return nil // idempotent: duplicate callback
    }
    if b.Status != BookingPaymentPending {
        // Hold already expired/cancelled -> seat may be resold. Refund, never book.
        return s.refundLateSuccess(b, pid)
    }
    status, err := s.gateway.Verify(pid)
    if err != nil || status != PaySucceeded {
        _ = s.locks.Release(b.HoldID)
        b.Status = BookingPaymentFailed
        _ = s.bookings.Save(b)
        s.dispatcher.Publish(BookingEvent{Kind: EvtPaymentFailed, BookingID: b.ID})
        return ErrPaymentFailed
    }
    // Commit held seats to Booked under per-seat CAS — the only writer of Booked.
    if err := s.showW.CommitBooked(b.ShowID, b.SeatIDs, b.SeatVersions); err != nil {
        return err // stale version -> abort; reconciliation handles the rare race
    }
    _ = s.locks.Release(b.HoldID) // hold's job is done; CommitBooked is durable truth
    b.Status, b.PaymentID = BookingConfirmed, pid
    _ = s.bookings.Save(b)
    s.dispatcher.Publish(BookingEvent{Kind: EvtConfirmed, BookingID: b.ID})
    return nil
}
```

---

## Communication Protocol

The engine has two cross-boundary channels: per-show acquire serialization and
the notification outbox.

### 1. Per-show acquire serialization

Write traffic is partitioned by `ShowID`. Each show has one goroutine consuming a
buffered channel, so all acquires for one show are serial while different shows
run fully parallel. (The `InMemoryLockManager` mutex already serializes
correctly; the stripe exists to keep the critical section *short* and to mirror
the distributed sharding boundary one-to-one.)

```go
type acquireReq struct {
    cmd    SelectCmd
    replyC chan acquireResp
}
type acquireResp struct {
    quote Quote
    err   error
}

const acquireChanCap = 128 // absorbs opening-night bursts per show

func (s *BookingService) submitSelect(cmd SelectCmd) (Quote, error) {
    req := acquireReq{cmd: cmd, replyC: make(chan acquireResp, 1)}
    stripe := s.stripeFor(cmd.ShowID)
    select {
    case stripe.in <- req:
    default:
        return Quote{}, ErrShowOverloaded // explicit backpressure, caller retries
    }
    resp := <-req.replyC
    return resp.quote, resp.err
}

func (st *showStripe) run() {
    for req := range st.in { // sole acquirer for this show
        q, err := st.svc.SelectSeats(req.cmd)
        req.replyC <- acquireResp{quote: q, err: err}
    }
}
```

The send is **non-blocking with explicit backpressure** (`ErrShowOverloaded`): a
stuck caller is far worse than a rejected select — the user can retry, but a
blocked goroutine wedges the stripe. The reply channel is buffered at 1 so the
worker never blocks on a slow caller.

**Why not a single global mutex?** Quantified: 200 selects/sec across all shows,
each ~4µs in the critical section, is fine — but coupling payment latency
(200–2000ms) or even pricing I/O into that lock collapses throughput to single
digits. Striping by `ShowID` confines contention to *within-show*, which is the
actual correctness boundary; two different shows never need to coordinate.

### 2. Notification outbox

```go
func (d *OutboxDispatcher) Publish(evt BookingEvent) {
    select {
    case d.outbox <- evt:
    default:
        d.spill(evt) // durable spill; never block the booking goroutine
    }
}

func (d *OutboxDispatcher) worker() {
    for evt := range d.outbox {
        for _, ch := range d.channels {
            if err := ch.Deliver(evt); err != nil && isTransient(err) {
                d.requeueWithBackoff(evt) // permanent errors -> log + drop
            }
        }
    }
}
```

---

## Notification / Output Flow

```
ConfirmPayment / Expire / Cancel
       │
       └── dispatcher.Publish(BookingEvent)   (non-blocking enqueue)
                  │
                  ▼
              outbox chan
                  │
                  ▼
            dispatcher.worker ──► EmailChannel.Deliver ──► SMTP
                  │             ──► SMSChannel.Deliver   ──► SMS provider
                  │             ──► PushChannel.Deliver  ──► FCM/APNS
                  ▼
            (transient err) requeue with backoff
            (permanent err) drop + log
```

Five rules govern the flow:

1. **Publish never blocks the booking path.** Confirmation returns the moment
   the event is enqueued or spilled.
2. **Delivery is idempotent on `BookingEvent` id.** A retried confirmation event
   must not send two "booking confirmed" SMSes.
3. **Permanent errors are not retried** (invalid number → dead-letter).
4. **The dispatcher never reads the booking repository.** The event carries the
   projected fields (booking id, seats, show, amount), breaking the cycle that
   would make a flaky channel observable to the booking path.
5. **Confirmation, expiry, and cancellation all publish** — the user is told
   when their seats are released, not just when they are booked.

---

## Concurrency Model

```
   Caller goroutine             Per-show stripe (one per ShowID)
   ────────────────            ─────────────────────────────────
   submitSelect(cmd) ──► [chan acquireReq cap=128] ──► run() loop
                                                         │
                                                         ├─ locks.Acquire (µs critical section)
                                                         ├─ pricing.Price   (lock NOT held)
                                                         └─ bookings.Save
                          ── payment runs entirely outside any lock ──
   ConfirmPayment(...) ──► verify ──► showW.CommitBooked (per-seat CAS)
                                       └─ locks.Release
                                              │
                                              ▼
                                    dispatcher.Publish ──► [outbox cap=4096] ──► worker
                                                                                  ├─ Email
                                                                                  ├─ SMS
                                                                                  └─ Push

   Reaper goroutine: periodic sweep of held map; expired holds → released
```

Ownership invariants:

- **A show's `ShowSeat` map is mutated by exactly one stripe goroutine** (and the
  reaper, which only ever *releases*). No two goroutines write the same seat.
- **`SeatBooked` is written only by `CommitBooked`**, only after a verified
  payment, only under per-seat version CAS.
- **The lock is held only for the atomic probe-and-claim** — never across
  pricing, persistence, or payment.

Rejected: a global mutex around `BookingService.SelectSeats`. At 200 req/s with
payment or I/O inside the lock, worst-case lock duration is seconds, throughput
collapses, and unrelated shows starve each other. Striping confines contention
to the real boundary.

---

## Key Design Decisions and Rejected Alternatives

### Decision 1: Split `Seat` (layout) from `ShowSeat` (inventory).

**Chosen:** `Seat` is the immutable physical position shared by every show on a
screen; `ShowSeat` is the per-show bookable unit that carries status and price.

**Rejected: one mutable `Seat` with a status.** A status on the physical seat
would mean a seat booked for the 6pm show appears booked for the 9pm show — they
share the same physical chair. Inventory is per-show, so the lockable unit must
be per-show.

### Decision 2: The hold is a short atomic claim; the TTL guards payment.

**Chosen:** acquire holds the lock for microseconds, releases it, and a
multi-minute TTL on the hold value guards the payment window.

**Rejected: hold a lock/row for the whole payment.** Couples lock duration to
human think-time; exhausts connection pools; one slow user blocks the seat's
neighbours. Does not survive real traffic.

### Decision 3: Payment runs outside any lock; booking is persisted first.

**Chosen:** persist the booking in `SeatsHeld`/`PaymentPending` *before* calling
the gateway, with no lock held during the charge.

**Rejected: charge inside the critical section.** A 2-second gateway call inside
a lock serializes the whole show behind one payer and risks a deadlock if the
gateway calls back synchronously. Persisting first also makes a crash mid-payment
recoverable — the callback re-finds the booking.

### Decision 4: Freeze price at hold time.

**Chosen:** compute and store `Booking.Amount` when the hold is granted.

**Rejected: price at confirmation.** Demand-based surge could change the price
between the quote the user saw and the charge, producing a charge that doesn't
match the displayed amount — a trust and compliance problem.

### Decision 5: Idempotent confirmation guarded by terminal state.

**Chosen:** `ConfirmPayment` is a no-op on already-`Confirmed`, and refunds (not
books) a success that arrives after `Expired`.

**Rejected: blindly book on any success callback.** Gateways deliver duplicate
and late callbacks. Without the guard, a late success resurrects a seat that was
already resold → double-booking via the back door.

### Decision 6: `SeatLockManager` is an interface, not Redis baked in.

**Chosen:** the lock is an injected interface; in-process mutex for one node,
Redis `SET NX PX` for a cluster.

**Rejected: hardcode Redis.** Forces a Redis dependency on unit tests and on
single-node deployments, and couples the domain to a transport. The interface
keeps the *contract* (atomic, exclusive, expiring) stable across both.

---

## Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| Two users tap seat H7 within 50ms | The per-show stripe + atomic `Acquire` serialize them; the first wins the CAS, the second gets `ErrSeatUnavailable`. Redis `SET NX` enforces the same across nodes. |
| User selects {H5,H6,H7}; H6 just got taken | Acquire's probe phase sees H6 held, sets *nothing*, returns `ErrSeatUnavailable`. H5/H7 remain available for others — no partial claim. |
| User holds seats, never pays | Hold TTL lapses; reaper (and lazy check on next access) releases the seats; booking flips `SeatsHeld → Expired`; expiry notification fires. |
| Payment succeeds *after* the hold expired and seat was resold | `ConfirmPayment` sees booking is `Expired` (terminal), routes to `refundLateSuccess`, never books. The reseller keeps the seat. |
| Duplicate success callback | First call confirms; second sees `BookingConfirmed` and returns no-op. Idempotent on `bookingID`. |
| Crash between "charge sent" and "callback" | Booking was persisted as `PaymentPending` before the charge; on restart the callback re-finds it and resolves normally. |
| Gateway times out / declines | `Verify` returns non-success; hold released; booking → `PaymentFailed`; seats available again; user notified. |
| Same user opens two tabs, holds H7 in both | Second acquire over H7 fails — the user's own first hold blocks it. A hold is per-`(show,seat)`, not per-user. |
| Reaper lags behind under load | Lazy expiry check on every `Acquire`/`SeatMap` treats expired holds as free regardless of reaper progress — correctness never depends on reaper timeliness, only memory does. |
| Confirmation's per-seat CAS finds a stale version | `CommitBooked` aborts; the rare reconciliation path re-reads inventory. This is defence-in-depth behind the stripe, exercised only if the lock layer is bypassed. |
| Show sells out during a burst | Acquires return `ErrSeatUnavailable`; the seat map render (read path, `ShowReader`) shows the live booked/held grid; no write contention on reads. |
| Admin cancels a show with live holds | Sweep all holds for the show → release; pending bookings → `Cancelled`; confirmed bookings → refund flow (out of scope); notify all. |

---

## Extension Points

| Extension | What changes |
|---|---|
| Scale to a cluster | Swap `InMemoryLockManager` for `RedisLockManager` (same interface, Lua acquire). Stripes become Redis-keyed; domain untouched. |
| Weekend / demand surge pricing | New `PricingStrategy` impl wired at the composition root. Zero edits to `BookingService`; price is already frozen at hold time. |
| New payment provider | New `PaymentGateway` impl. Confirmation path is provider-agnostic via `Verify`. |
| New notification channel (WhatsApp) | New `NotificationChannel` registered with the dispatcher. No engine changes. |
| Seat-pair / aisle allocation rules | Insert an `AllocationPolicy` strategy between select and acquire (e.g. "no single-seat gaps"). The acquire primitive is unchanged. |
| Refunds & cancellations accounting | New `RefundService` consuming `BookingCancelled`/late-success events. Booking FSM gains no new states; refunds are separate inventory events. |
| Dynamic hold TTL by demand | `holdTTL(show)` becomes a strategy reading live occupancy. The hold value already carries an absolute `ExpiresAt`. |
| Waitlist on sold-out shows | New `Waitlist` subscriber to `BookingExpired`/`BookingCancelled` events that re-offers freed seats. Observer seam already exists. |

---

## Staff-Level Summary

```
   Caller              Domain                         Boundary
   ──────              ──────                         ────────

  SelectCmd ──► BookingService ──► SeatLockManager (Adapter: mutex | Redis SET NX)
                     │                   atomic, all-or-nothing, expiring hold
                     ├──► PricingStrategy (Strategy)  — price frozen at hold time
                     ├──► BookingRepository (CAS on version)
                     │
   PayCallback ─► ConfirmPayment ──► PaymentGateway (Strategy, idempotent)
                     │            └──► ShowWriter.CommitBooked (per-seat CAS) ──► inventory
                     │
                     └──► NotificationDispatcher (Observer)
                                └──► outbox ──► [Email | SMS | Push]

   Reaper ──► sweep expired holds ──► release seats ──► booking → Expired
```

The non-negotiable invariants this design guarantees:

1. **A `ShowSeat` is booked by at most one booking, forever.** Either the atomic
   `Acquire` serializes contenders, or the per-seat version CAS at
   `CommitBooked` aborts the loser. `SeatBooked` has no outgoing transition.
2. **"Selected", "held", and "booked" are three distinct states.** A hold is an
   exclusive, expiring claim; only a verified payment converts it to booked;
   every non-confirm exit releases inventory.
3. **No lock is held across payment.** The critical section covers the
   microsecond probe-and-claim only; the TTL — not a held lock — guards the
   multi-minute payment window.
4. **Expiry is self-healing and access-correct.** A hold past its `ExpiresAt`
   reads as free on the very next access, independent of reaper timeliness; the
   reaper only bounds memory.
5. **Confirmation is idempotent and terminal-state-guarded.** Duplicate
   callbacks are no-ops; a success arriving after expiry refunds and never
   resurrects a resold seat.
6. **Price is frozen at hold time.** The amount charged always equals the amount
   quoted, regardless of demand shifts during payment.

---

## Sources

- [Movie Ticket Booking System — awesome-low-level-design (ashishps1)](https://github.com/ashishps1/awesome-low-level-design/blob/main/problems/movie-ticket-booking-system.md)
- [Movie Ticket Booking (BookMyShow) LLD — Hello Interview](https://www.hellointerview.com/learn/low-level-design/problem-breakdowns/bookmyshow)
- [Design Movie Booking System — AlgoMaster.io](https://algomaster.io/learn/lld/design-movie-booking-system)
- [Design BookMyShow — GeeksforGeeks](https://www.geeksforgeeks.org/design-bookmyshow-a-system-design-interview-question/)
- [How BookMyShow Prevents Double-Booking — Chirag, Medium](https://medium.com/@officialchiragp1605/how-bookmyshow-prevents-double-booking-a-deep-dive-into-distributed-systems-23fe251adfbb)
- [How to Implement a Booking Lock System with Redis — OneUptime](https://oneuptime.com/blog/post/2026-03-31-redis-booking-lock-system/view)
- [How to Model Booking/Reservation Systems in Redis — OneUptime](https://oneuptime.com/blog/post/2026-03-31-redis-how-to-model-bookingreservation-systems-in-redis/view)
- [System Design: The Double Booking Problem — Benjamin Dickman](https://benjamindickman.com/blog/system-design-interview-the-double-booking-problem/)
- [How Ticket Booking Systems Handle 50,000 People Fighting for One Seat — Ajit Singh](https://singhajit.com/ticket-booking-system-design/)
- [Designing a Movie Ticket Booking System like BookMyShow — Tirupati Rao, Medium](https://medium.com/bitbee/designing-a-movie-ticket-booking-system-low-level-design-lld-series-part-7-c532026bd401)
- [Design BookMyShow — LeetCode Discuss](https://leetcode.com/discuss/interview-question/system-design/124803/design-bookmyshow/)
