# Movie Ticket Booking LLD

## 1. Interview Positioning

- Hold: two users click B5 at the same moment. Who gets it, and what stops a half hold?
- Price: when is the price of a seat fixed?
- Expiry: how do the seats of an unpaid hold come back after 10 minutes?
- Pay: where does the card charge run, and what stops a second charge?
- Deadline: what happens when the hold time ends during a charge?
- Keys: which payment key does a retry send after a decline, and after a timeout?
- Retry: the response to a hold is lost. What does the second request get?

**Staff signal:** The candidate states each guarantee with its assumptions, and shows the input on which the obvious design fails.

## 2. What Are We Designing?

> Design a movie ticket booking system. Users find the shows of a movie in a city, see the seat map of a show, pick seats and pay. The system keeps the picked seats for the user for a few minutes while they pay. Two users must never book the same seat. Pricing sets the price of a seat from its seat type and the day of the show.

The design is the seat booking core for many shows: holds, payments, expiry and the seat map. The movie catalog is read data, and the card provider and notifications are adapters. It leaves out the search index, the theater admin tools and refunds of a confirmed booking.

![The components of movie ticket booking](assets/movie-ticket-booking-lld/00-components.svg)

One show is the running example. Show S1 is Dune on Saturday at 19:00, on a screen with 24 seats. At 18:00, Alice and Bob ask for seats at the same moment:

![Show S1 at 18:00: two holds at the same moment](assets/movie-ticket-booking-lld/01-seat-map.svg)

| Action | What it does | Writes? |
|---|---|---|
| `Shows` | List the shows of a movie in a city, earliest first. | No |
| `SeatMap` | Return each seat of a show as free, held or booked. | No |
| `Hold` | Keep all the requested seats for 10 minutes, or none of them. | Yes |
| `Pay` | Charge the frozen price of a held booking and confirm it. | Yes |
| `Cancel` | Give the seats of a held booking back. | Yes |
| `Expire` | Mark the holds whose time ended as expired, so users can be told. | Yes |

## 3. Glossary

| Term | Meaning in this design |
|---|---|
| Show | One screening of one movie on one screen at one start time. It owns the seats for that screening. |
| Booking | The request of one user for seats of one show, from `Hold` to its end state. |
| Hold | A booking in the state `Held`. It keeps its seats until `HeldUntil`. |
| Keep | A booking keeps a seat when it is `Held` before `HeldUntil`, `Paying`, or `Confirmed`. |
| Frozen price | The amount of a booking, set at hold time. Later price changes do not change it. |
| Claim | Set a booking to `Paying` under the show lock. After that, no second payment or cancel can start. |
| Payment key | The booking ID and the count of declined attempts, such as `alice-1/0`. The provider charges at most once for one key. |
| Lazy expiry | A hold past `HeldUntil` counts as free on the next call. The state changes to `Expired` when a call sees it. |

## 4. Clarifying Questions

| Question | What it changes |
|---|---|
| Can a user book several seats in one request? | Yes, up to 10. The hold is all or nothing, so one lock covers every seat of the request. Layer 1. |
| Can the price change after the hold? | No. The booking freezes its amount at hold time. Layer 2. |
| How long does a hold keep the seats? | 10 minutes, as a `HeldUntil` time on the booking. Layer 3. |
| What if the hold time ends during a charge? | The seats stay kept until the charge result arrives. Layer 5. |
| Can the user try another card after a decline? | Yes, inside the hold time, with a new payment key. Layer 6. |
| What if the provider times out? | The result is unknown. A retry sends the same key, so the provider charges at most once. Layer 6. |
| How many users want one show at once? | Thousands on a first night. Each hold takes the show lock for about a microsecond, and other shows have their own locks. |

**Assumptions:** one process holds every show in memory; money is in integer paise; the client makes each booking ID and sends the same ID on a retry; the card provider supports an idempotency key.

## 5. Requirements and Use Cases

| Requirement | Primary use case | Observable result |
|---|---|---|
| Find shows | Alice searches for Dune in Pune. | Shows S1 and S2, earliest first. |
| Show the seat map | Alice opens S1 at 18:00. | C4 and C5 are booked, A2 and A3 are held, the rest are free. |
| Hold all or nothing | Alice asks for B4 and B5. Bob asks for B5 and B6 at the same moment. | Alice keeps both seats until 18:10. Bob gets `ErrTaken` for B5, and B6 stays free. |
| Price by tier and day | Alice holds B4 and C4 for a Saturday show. | ₹250 plus ₹400: the base prices plus ₹50 each for a weekend. |
| Expire an unpaid hold | Alice does not pay. Carol asks for B4 at 18:10. | Carol gets B4. A later `Pay` by Alice returns `ErrExpired`. |
| Pay and confirm | Alice pays at 18:04. | One charge of ₹500 with key `alice-1/0`. The booking is `Confirmed`. |
| One charge per booking | The app sends `Pay` 20 times at once. | One charge. The other calls get `ErrPaying`. |
| Keep seats during a charge | Alice pays at 18:09:59, and the charge takes a minute. | Bob cannot take B4 at 18:10:30. Alice's booking is confirmed. |
| Retry a decline | The first card is declined. Alice tries again. | The second charge has the key `alice-1/1`. The seats stay kept. |
| Safe retry | The response to Alice's hold is lost, and the app sends it again. | The app gets the first booking back. |
| Cancel a hold | Alice cancels before she pays. | B4 and B5 are free at once. |

**Try it yourself:** sketch the classes and their operations, then read on.

## 6. Layer 1: Hold All or Nothing

**Requirement:** Alice asks for B4 and B5, and Bob asks for B5 and B6 at the same moment. Alice gets both seats, Bob gets `ErrTaken`, and B6 stays free.

**First attempt: a status flag on each seat, read and then set.**

```text
B5 is free.
t1   Alice reads B5.status   Free
t2   Bob reads B5.status     Free
t3   Alice sets B5.status    Held(alice-1)
t4   Bob sets B5.status      Held(bob-1)
```

**Fails because:** both users see "seats held", and two tickets name B5, which breaks Hold all or nothing. The read and the write are two steps, and another request runs between them. A lock for each seat fixes one seat, but Alice can lock B4 while Dev locks B5 in the other order, and both wait for ever.

**Invariant (safety):** at any time, at most one booking keeps a seat, and a hold keeps every requested seat or changes nothing. This assumes one process owns each show.

**Smallest change:** the aggregate `Show` with one `sync.Mutex` over its seats and bookings. `Hold` checks every seat before it writes any seat, so a refused hold changes nothing:

```go
// Teaching version: Layers 3 and 7 add the retry and the expired holder.
func (s *Show) Hold(id BookingID, user UserID, seats []SeatID, now time.Time) (Booking, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if err := s.check(id, user, seats); err != nil { // no seats, too many, unknown or repeated
		return Booking{}, err
	}
	var taken []SeatID
	for _, seat := range seats {
		if h := s.holder[seat]; h != nil && h.holds(now) {
			taken = append(taken, seat)
		}
	}
	if len(taken) > 0 { // one seat is kept, so the show changes nothing
		return Booking{}, &TakenError{Seats: taken}
	}
	b := &Booking{ID: id, User: user, Show: s.Info.ID, State: Held, HeldUntil: now.Add(HoldFor)}
	for _, seat := range seats {
		s.holder[seat] = b
		b.Seats = append(b.Seats, seat)
		b.Amount += s.pricing.Price(s.Info, s.layout[seat]) // Layer 2
	}
	s.bookings[id] = b
	return b.copy(), nil
}
```

`Hold` returns `b.copy()`, never the pointer, so a caller in another goroutine never reads a booking that the show changes. No rule ties two shows together, so each show has its own lock, and holds on S2 never wait for S1.

### Your turn

Alice keeps B5. Dev asks for B5 and B6 a moment later. What does the show change?

<details><summary>Answer</summary>Nothing. The check finds B5 kept, so Hold returns ErrTaken with [B5] before it writes any seat. B6 stays free.</details>

> [!IMPORTANT]
> **P1. One lock per aggregate: check everything, then apply.** Holds when one change touches several parts of one aggregate, and no rule ties two aggregates together.

## 7. Layer 2: Price by Tier and Day

**Requirement:** Alice holds B4 (Regular) and C4 (Premium) for a Saturday show. She pays ₹250 plus ₹400, the base prices plus ₹50 each for a weekend.

**First attempt: compute the price at payment time.**

```text
18:00   Alice holds B4; the screen shows ₹250
18:02   the theater raises Regular to ₹300
18:04   Alice pays; the charge is ₹300
```

**Fails because:** Alice pays a price that she never saw, which breaks Price by tier and day as the user sees it.

**Invariant (safety):** the amount of a booking never changes after the hold.

**Smallest change:** the strategy `Pricing`, implemented by `TierPricing`, and the field `Booking.Amount`, which `Hold` sets once (the line marked Layer 2 above):

```go
// Price gives the base price of the tier, plus an extra amount for a weekend show.
func (p TierPricing) Price(show ShowInfo, seat Seat) Money {
	price := p.Base[seat.Tier]
	if d := show.Start.Weekday(); d == time.Saturday || d == time.Sunday {
		price += p.Weekend
	}
	return price
}
```

`Show` calls `Pricing` under its lock, so a `Pricing` must make no I/O.

> [!IMPORTANT]
> **P2. Freeze the value that the user agreed to, at the moment they agree.** Holds when the input of the value can change between the agreement and the payment.

## 8. Layer 3: Expire an Unpaid Hold

**Requirement:** Alice does not pay. At 18:10, Carol asks for B4 and gets it. A later `Pay` by Alice returns `ErrExpired`.

**First attempt: a timer for each hold that frees the seats.**

```text
18:00:00     Alice holds B4; time.AfterFunc(10m, free B4)
18:09:59.9   Alice pays; the charge starts
18:10:00     the timer fires and frees B4
18:10:00.2   Carol holds B4
18:10:01     the charge succeeds; B4 has two owners
```

**Fails because:** the timer and the payment race, which breaks the one owner rule of Layer 1. With 10,000 open holds the process also keeps 10,000 timers, and a restart loses them all.

**Invariant (safety):** a `Held` booking keeps its seats only while `now < HeldUntil`. No timer decides this, so no timer can race with a payment.

**Smallest change:** the deadline is data. `holds` compares it with the clock on each call, and `expire` records the change when a call sees an old hold:

```go
// holds reports whether b keeps its seats at time now.
func (b *Booking) holds(now time.Time) bool {
	switch b.State {
	case Paying, Confirmed: // Layer 5: Paying ignores the deadline
		return true
	case Held:
		return now.Before(b.HeldUntil)
	}
	return false
}

// expire moves a Held booking whose time ended to Expired and frees its seats.
func (s *Show) expire(b *Booking, now time.Time) {
	if b.State == Held && !now.Before(b.HeldUntil) {
		b.State = Expired
		s.release(b) // deletes a seat from holder only when it still points at b
	}
}
```

`Hold` calls `expire` on the old holder of each requested seat before it takes the seat, and `StartPay` and `Cancel` call it on their own booking. `Show.Expire` walks all bookings so that the service can send "your hold expired" messages, but correctness does not depend on it.

> [!IMPORTANT]
> **P3. Store a deadline as data, and compare it with the clock on each read.** Holds when every reader goes through one owner that can read the clock, and a late cleanup only delays messages.

## 9. Layer 4: Pay Outside the Lock

**Requirement:** Alice pays for B4 and B5 at 18:04. One charge of ₹500 runs, and the booking becomes `Confirmed`. Twenty `Pay` calls at once give one charge.

**First attempt: keep the show lock during the card charge.**

```text
18:04:00   Alice: lock S1, Charge(₹500); the provider is slow
18:04:01   2,000 users of S1 call Hold and SeatMap: all wait
18:04:30   the provider times out; the lock is released
```

**Fails because:** the lock is held for 30 seconds, not a microsecond, so one slow card stops every user of the show. Without the lock and with no claim, two `Pay` calls both see `Held` and both charge, which breaks One charge per booking.

**Invariant (safety):** no call to another system runs under `Show.mu`, and at most one charge is in progress for a booking.

**Smallest change:** the state `Paying` as a claim. `StartPay` sets it under the lock, `BookingService.Pay` charges with no lock held, and `FinishPay` records the result under the lock again:

![Alice and Bob hold seats, then Alice pays](assets/movie-ticket-booking-lld/03-hold-and-pay.svg)

```go
// Pay charges a Held booking and confirms it. The show lock is held to claim
// the booking and to record the result, never during Charge.
func (s *BookingService) Pay(showID ShowID, id BookingID) (Booking, error) {
	show, err := s.shows.Get(showID)
	if err != nil {
		return Booking{}, err
	}
	b, claimed, err := show.StartPay(id, s.clock.Now()) // 1. claim, under the lock
	if err != nil || !claimed {
		return b, err // ErrPaying, ErrExpired, or the Confirmed booking of a retry
	}
	key := fmt.Sprintf("%s/%d", b.ID, b.Attempt) // Layer 6
	chargeErr := s.payments.Charge(key, b.Amount) // 2. charge, with no lock
	b = show.FinishPay(id, chargeErr, s.clock.Now()) // 3. record, under the lock
	if chargeErr != nil {
		return b, chargeErr
	}
	s.notifier.Notify(b.User, "booking confirmed", b.ID)
	return b, nil
}
```

`Pay` holds the show lock two times, for about a microsecond each (steps 8 and 11 of the figure), and never during `Charge` (step 9). `Show` has no `Payments` field, so it cannot charge under its lock. The notification runs after the lock, and its failure does not change the booking.

> [!IMPORTANT]
> **P4. Claim under the lock, call outside it, and record the result under it again.** Holds when the claim stops every change that conflicts, until the result is recorded.

## 10. Layer 5: Keep Seats During a Charge

**Requirement:** Alice pays at 18:09:59, and the charge takes a minute. Bob cannot take B4 at 18:10:30, and Alice's booking is confirmed.

**First attempt: the deadline also applies to a `Paying` booking.**

```text
18:09:59   Alice: StartPay, Charge starts
18:10:00   B4 counts as free: now >= HeldUntil
18:10:30   Bob holds B4
18:11:00   the charge succeeds; Alice paid for a seat that Bob keeps
```

**Fails because:** money moves for seats that another user keeps, which breaks Keep seats during a charge.

**Invariant (safety):** a `Paying` booking keeps its seats until its charge result is recorded. **Liveness:** that result arrives, while the provider adapter has its own timeout.

**Smallest change:** `holds` returns true for `Paying` at any time (the case marked Layer 5 above). `FinishPay` confirms a successful charge, and applies the deadline only after a failed one:

```go
// FinishPay, under the show lock, after a failed charge:
if isDeclined(chargeErr) {
	b.Attempt++ // Layer 6
}
b.State = Held
s.expire(b, now) // the hold time can end during the charge
```

> [!IMPORTANT]
> **P5. A record that waits for another system keeps its resources until the result is recorded.** Holds when the call to the other system has its own timeout, so the wait ends.

## 11. Layer 6: Payment Key per Attempt

**Requirement:** Alice's first card is declined. She tries another card, and the second charge uses the key `alice-1/1`. After a timeout, a retry must not charge two times.

**First attempt: the booking ID is the payment key.**

```text
key          charge                      provider result
alice-1      card 1                      declined
alice-1      card 2 (new card)           declined: the stored result
```

**Fails because:** the provider stores the result for each key, errors too, so the new card never gets tried. That breaks Retry a decline. The opposite fix, a new key for every try, breaks the other case: after a timeout the first charge may have succeeded, and a new key charges again.

**Invariant (safety):** a retry after an unknown result reuses the payment key, and only a definite decline makes a new key.

**Smallest change:** the field `Booking.Attempt`, which `FinishPay` raises only for a decline, and the key `<booking ID>/<Attempt>` in `Pay`:

| Charge result | `Attempt` | Next key | Why |
|---|---|---|---|
| Declined | + 1 | `alice-1/1` | The same key returns the old decline for the new card. |
| Timeout or other error | same | `alice-1/0` | The charge may have succeeded. The same key returns that result and does not charge again. |

### Your turn

Alice's first try times out. Her retry is declined. What is the key of each charge, and of the next one?

<details><summary>Answer</summary>The first try uses alice-1/0. The timeout leaves Attempt at 0, so the retry also uses alice-1/0. That retry is declined, so Attempt becomes 1, and the next charge uses alice-1/1.</details>

> [!IMPORTANT]
> **P6. Change an idempotency key only when the earlier result is known to have failed.** Holds when the provider stores the result for each key, errors too.

## 12. Layer 7: Safe Retry of a Hold

**Requirement:** the response to Alice's hold is lost, and the app sends the hold again. The app gets the first booking back.

**First attempt: the server makes each booking ID.**

```text
18:00:00   Hold([B4, B5])   server makes s-17: Held
18:00:00   response         lost
18:00:05   Hold([B4, B5])   B4 and B5 kept by s-17: ErrTaken
```

**Fails because:** Alice gets an error for her own seats and no booking ID to pay with, which breaks Safe retry.

**Invariant (safety):** one booking ID makes at most one booking, and a retry gets that booking back.

**Smallest change:** `HoldRequest.Booking` comes from the client, and `Hold` returns the saved booking for an ID that it has seen. This replaces the Layer 1 version:

```go
	if b, ok := s.bookings[id]; ok { // a retry of a hold that already succeeded
		return b.copy(), nil
	}
```

> [!IMPORTANT]
> **P7. The client names each request, so a retry applies once.** Holds when the client keeps the name until it gets a reply, and the server keeps each name longer than the longest retry.

## 13. How We Derive the Entities

**Nouns:** movie, city, show, seat map, seat, user ID, pricing, seat type; from the requirements: booking, hold, booking service, show store, memory store, show info, hold request, taken error, tier pricing, money, payments, notifier, clock, timer.

| Noun | Becomes | Reason |
|---|---|---|
| Show | Entity → `Show` | Layer 1: the aggregate with one lock over its seats and bookings. Without it, two holds can share a seat. |
| Booking | Entity → `Booking` | Layers 1 to 6: an ID and a lifecycle from `Held` to its end state. Without it, nothing carries the deadline, the frozen price or the claim. |
| Hold | Attribute → `Booking.State` | A hold is a booking in the state `Held`. A separate type would split one lifecycle in two. |
| Seat | Value Object → `Seat` | Layout data that never changes. Whether a seat is free belongs to the show. |
| Seat map | Derived → `Show.SeatMap` | Computed on each read from the bookings and the time. It is never stored. |
| Booking service | Entity → `BookingService` | Layer 4: the charge and the message run outside the show lock. Without it, `Show` must call the provider. |
| Show store | Interface → `ShowStore` | A port that finds a show by ID and lists shows by movie and city. |
| Memory store | Implementation → `MemoryStore` | Implements `ShowStore`: shows in memory. |
| Show info | Value Object → `ShowInfo` | The catalog data of a show: movie, theater, city, screen and start time. |
| Hold request | Value Object → `HoldRequest` | Layer 7: what a client sends, with a client-made booking ID. Without the ID, a retry fails on its own seats. |
| Taken error | Value Object → `TakenError` | Layer 1: the error that lists the requested seats that another booking keeps. |
| Pricing | Interface → `Pricing` | Layer 2: a strategy. Prices change more often than code. |
| Tier pricing | Implementation → `TierPricing` | Implements `Pricing`: a price for each tier, plus an extra amount on a weekend. |
| Money | Value Object → `Money` | `int64` paise, with no identity. |
| Payments | Interface → `Payments` | Layer 4: a port to the card provider, called with no lock held. |
| Notifier | Interface → `Notifier` | Layer 4: a port. A failed message must not undo a booking. |
| Clock | Interface → `Clock` | Layer 3: a port that gives the current time. Tests set it to check deadlines. |
| Timer | Attribute → `Booking.HeldUntil` | Layer 3: the deadline is data that each call compares with the clock. |
| Seat type | Attribute → `Seat.Tier` | A `Tier` value that `Pricing` reads. |
| User ID | Value Object → `UserID` | Identity only. Accounts and login are out of scope. |
| Movie | Attribute → `ShowInfo.Movie` | A catalog name. |
| City | Attribute → `ShowInfo.City` | A search filter for `Find`. |

**Responsibilities:** each type that the design keeps, with its one responsibility.

```text
BookingService  find the show, read the clock, charge and notify outside the show lock
Show            keep the seats and bookings of one show under one lock
Booking         record one user's seats, frozen amount, state and deadline
ShowStore       find a show by ID, and the shows of a movie in a city
MemoryStore     keep shows in memory
Pricing         give the price of one seat for one show
TierPricing     price a seat by its tier, plus an extra amount on a weekend
Payments        charge an amount at most once for each key
Notifier        tell a user about a booking
Clock           give the current time; tests use a fake
ShowInfo        hold the catalog data of a show
Seat            hold the ID and tier of one seat
HoldRequest     carry a client's hold: show, booking ID, user, seats
TakenError      list the requested seats that another booking keeps
Money           hold an amount in integer paise
UserID          name one user; accounts are out of scope
```

## 14. Core Types

The full code, with a test for each example in this note, is in [labs/lld/movie-booking](../../labs/lld/movie-booking/). Run it with `go test -race ./...`.

### Primitives and Enums

```go
type (
	ShowID    string
	SeatID    string // "B4": row letter and number
	BookingID string // made by the client; a retry sends the same ID
	UserID    string
)

// Money is an amount in paise. ₹250 is 25000.
type Money int64

// Tier is the price class of a seat in the screen layout.
type Tier uint8
const (
	Regular Tier = iota
	Premium
)

type BookingState uint8
const (
	Held      BookingState = iota // seats kept for the user until HeldUntil
	Paying                        // a charge is in progress; the seats stay kept
	Confirmed                     // paid; the seats are sold
	Expired                       // the hold time ended before a payment
	Cancelled                     // the user gave the seats back before a payment
)

// SeatStatus is what the seat map shows for one seat. It is derived on read.
type SeatStatus uint8
const (
	SeatFree SeatStatus = iota
	SeatHeld
	SeatBooked
)

const (
	MaxSeats = 10               // seats in one booking
	HoldFor  = 10 * time.Minute // how long a hold keeps its seats
)
```

### Value Types

```go
// Seat is one seat of the screen layout. Immutable.
type Seat struct {
	ID   SeatID
	Tier Tier
}

// ShowInfo is the catalog data of one show. Immutable after creation.
type ShowInfo struct {
	ID      ShowID
	Movie   string
	City    string
	Theater string
	Screen  string
	Start   time.Time
}

// HoldRequest is what a client sends to BookingService.Hold.
type HoldRequest struct {
	Show    ShowID
	Booking BookingID
	User    UserID
	Seats   []SeatID
}

// TakenError lists the requested seats that another booking keeps.
// errors.Is(err, ErrTaken) is true for it.
type TakenError struct{ Seats []SeatID }
```

### Interfaces

```go
// Pricing is called by Show.Hold; implemented by TierPricing.
type Pricing interface {
	Price(show ShowInfo, seat Seat) Money
}

// Payments is called by BookingService.Pay with no lock held; implemented by a provider adapter.
// A definite refusal returns ErrDeclined; any other error means the result is unknown.
type Payments interface {
	Charge(key string, amount Money) error
}

// Notifier is called by BookingService after the show lock is released; implemented by a push or email sender.
type Notifier interface {
	Notify(user UserID, event string, id BookingID)
}

// ShowStore is called by BookingService; implemented by MemoryStore.
type ShowStore interface {
	Get(id ShowID) (*Show, error)
	Find(movie, city string) []ShowInfo
}

// Clock is called by BookingService; implemented by a wall clock and by a fake in tests.
type Clock interface {
	Now() time.Time
}
```

### Entities

```go
// Show is the aggregate root for the seats of one show. Every change to its
// seats and bookings goes through its methods, under its one lock.
type Show struct {
	mu       sync.Mutex
	Info     ShowInfo
	layout   map[SeatID]Seat
	holder   map[SeatID]*Booking // the last booking that took each seat; it may have expired
	bookings map[BookingID]*Booking
	pricing  Pricing
}

// Booking is the claim of one user on seats of one show. Show guards it; callers get copies.
type Booking struct {
	ID        BookingID
	User      UserID
	Show      ShowID
	Seats     []SeatID
	Amount    Money // frozen at hold time
	State     BookingState
	HeldUntil time.Time
	Attempt   int // payment attempts that the provider declined; part of the payment key
}

// BookingService is the entry point. It calls other systems outside the show lock.
type BookingService struct {
	shows    ShowStore
	payments Payments
	notifier Notifier
	clock    Clock
}

// TierPricing gives the base price of each tier, plus an extra amount on a weekend.
type TierPricing struct {
	Base    map[Tier]Money
	Weekend Money
}

// MemoryStore keeps shows in memory.
type MemoryStore struct {
	mu    sync.RWMutex
	shows map[ShowID]*Show
}
```

## 15. Entity and Communication Diagram

```mermaid
classDiagram
    direction LR
    %% ── Interfaces ──
    class Pricing {
        <<interface>>
        +Price(show ShowInfo, seat Seat) Money
    }
    class Payments {
        <<interface>>
        +Charge(key string, amount Money) error
    }
    class Notifier {
        <<interface>>
        +Notify(user UserID, event string, id BookingID) void
    }
    class ShowStore {
        <<interface>>
        +Get(id ShowID) (*Show, error)
        +Find(movie string, city string) []ShowInfo
    }
    class Clock {
        <<interface>>
        +Now() time.Time
    }
    %% ── Concrete classes ──
    class BookingService {
        -shows ShowStore
        -payments Payments
        -notifier Notifier
        -clock Clock
        +Shows(movie string, city string) []ShowInfo
        +SeatMap(id ShowID) (map, error)
        +Hold(req HoldRequest) (Booking, error)
        +Pay(show ShowID, id BookingID) (Booking, error)
        +Cancel(show ShowID, id BookingID) (Booking, error)
    }
    class Show {
        -mu sync.Mutex
        +Info ShowInfo
        -layout map of SeatID to Seat
        -holder map of SeatID to Booking
        -bookings map of BookingID to Booking
        -pricing Pricing
        +Hold(id BookingID, user UserID, seats []SeatID, now Time) (Booking, error)
        +StartPay(id BookingID, now Time) (Booking, bool, error)
        +FinishPay(id BookingID, chargeErr error, now Time) Booking
        +Cancel(id BookingID, now Time) (Booking, error)
        +SeatMap(now Time) map
        +Expire(now Time) []Booking
    }
    class MemoryStore {
        -mu sync.RWMutex
        -shows map of ShowID to Show
        +Get(id ShowID) (*Show, error)
        +Find(movie string, city string) []ShowInfo
    }
    class TierPricing {
        +Base map of Tier to Money
        +Weekend Money
        +Price(show ShowInfo, seat Seat) Money
    }
    %% ── Entities with all-public fields ──
    class Booking {
        +ID BookingID
        +User UserID
        +Show ShowID
        +Seats []SeatID
        +Amount Money
        +State BookingState
        +HeldUntil Time
        +Attempt int
    }
    %% ── Value types ──
    class Seat {
        +ID SeatID
        +Tier Tier
    }
    class ShowInfo {
        +ID ShowID
        +Movie string
        +City string
        +Theater string
        +Screen string
        +Start Time
    }
    class HoldRequest {
        +Show ShowID
        +Booking BookingID
        +User UserID
        +Seats []SeatID
    }
    class TakenError {
        +Seats []SeatID
        +Error() string
    }
    %% ── Realizations ──
    TierPricing ..|> Pricing
    MemoryStore ..|> ShowStore
    %% ── Aggregations and compositions ──
    BookingService o-- "1" ShowStore
    BookingService o-- "1" Payments
    BookingService o-- "1" Notifier
    BookingService o-- "1" Clock
    MemoryStore o-- "*" Show
    Show o-- "1" Pricing
    Show "1" *-- "1" ShowInfo
    Show "1" *-- "*" Seat : layout
    Show "1" *-- "*" Booking
    %% ── Dependencies ──
    BookingService ..> HoldRequest : Hold input
    Show ..> TakenError : Hold returns
```

## 16. Design Patterns Used

| Pattern | Where | Why it fits |
|---|---|---|
| Aggregate | `Show` | One hold changes several seats and adds a booking. With one owner and one lock, no reader sees half a hold (Layer 1). |
| Strategy | `Pricing`: `TierPricing` | Theaters change prices more often than code. A demand rule or a matinee rate is a new type (Layer 2). |
| Repository | `ShowStore`: `MemoryStore` | The service finds a show by ID and does not know whether it lives in memory or in a database. |

### SOLID in This Design

**Single Responsibility:** `Show` changes when the seat rules change. `BookingService` changes when the order of calls to other systems changes. `TierPricing` changes when prices change. A `Payments` adapter changes when the card provider changes.

**Open/Closed:** a demand rule adds a `DemandPricing` type that implements `Pricing`. A second card provider adds a `Payments` adapter. `Show` and `BookingService` do not change.

**Liskov Substitution:** every `Pricing` returns a price of zero or more and makes no I/O, because `Show` calls it under the lock. Every `Payments` charges at most once for one key, and returns `ErrDeclined` only for a definite refusal. Every `ShowStore` returns the same `*Show` for one ID, because the lock lives in it.

**Interface Segregation:** `Pricing`, `Payments`, `Notifier` and `Clock` have one method each. `ShowStore` has a write path (`Get`) and a search path (`Find`). If search gets filters for date, language and format, move `Find` to its own `Catalog` interface.

**Dependency Inversion:** `NewBookingService` receives the store, the payments adapter, the notifier and the clock. `NewShow` receives its `Pricing`. No business method calls `time.Now()` or a card SDK directly.

## 17. State Machine: Booking

![State machine: Booking](assets/movie-ticket-booking-lld/02-booking-state-machine.svg)

| From | Event | Guard | To | Effect |
|---|---|---|---|---|
| [*] | Hold | every seat free | Held | keep the seats; freeze the price; HeldUntil = now + 10 min |
| Held | Pay | now < HeldUntil | Paying | claim; unlock; Charge(key, Amount) |
| Held | Hold time ends | now ≥ HeldUntil | Expired | free the seats; the next call that sees it records the change |
| Held | Cancel | | Cancelled | free the seats |
| Paying | Charge succeeds | | Confirmed | notify the user |
| Paying | Charge fails | now < HeldUntil | Held | Attempt + 1 if declined; return the error |
| Paying | Charge fails | now ≥ HeldUntil | Expired | free the seats; return the error |
| Paying | Pay or Cancel | | Paying | return ErrPaying |
| Confirmed | Pay | | Confirmed | return the booking; no Charge |
| Confirmed | Cancel | | Confirmed | return ErrConfirmed |
| Expired | Pay or Cancel | | Expired | return ErrExpired |
| Cancelled | Pay | | Cancelled | return ErrCancelled |
| Cancelled | Cancel | | Cancelled | no change |

`Hold` with a kept seat returns `ErrTaken` and makes no booking. Only `Expired` and `Cancelled` free seats (Layer 3), and only a `Paying` booking waits for another system (Layers 4 and 5).

## 18. Concurrency Model

```text
 users of show S1               users of show S2              sweeper
 (a goroutine per request)      (a goroutine per request)     (a tick each minute)
   │ Hold, Pay, Cancel, SeatMap   │ Hold, Pay, Cancel, SeatMap   │ Expire
   ▼                              ▼                              ▼
 BookingService     holds no lock; reads the clock; looks up the show
   │                              │
   ▼                              ▼
 ┌───────────────────────┐   ┌───────────────────────┐
 │ Show S1  sync.Mutex   │   │ Show S2  sync.Mutex   │   independent: no lock order
 │ holder, bookings      │   │ holder, bookings      │
 └───────────┬───────────┘   └───────────────────────┘
             │ Pay only: claim, then unlock
             ▼
   Payments.Charge   1 to 30 s, no lock held
             │
             ▼ lock S1, record the result, unlock
```

A first night can bring 2,000 calls each second to one show. `BenchmarkHoldTaken` in the lab gives about 0.2 µs for a refused hold, so the lock is busy for a small part of each second. `MemoryStore` uses a `sync.RWMutex` only for its map of shows, and releases it before any show lock. In a database, one conditional `UPDATE ... WHERE status = 'Free' OR (status = 'Held' AND held_until <= now())` on the seat rows of a show replaces `Show.mu`; commit only if the row count equals the number of seats.

**Ownership invariant:** only a goroutine that holds `Show.mu` reads or writes the seats and bookings of that show. No goroutine calls `Payments` or `Notifier` while it holds a show lock, and no goroutine holds two show locks.

## 19. Key Design Decisions and Rejected Alternatives

### One lock per show

**Chosen:** each `Show` has a `sync.Mutex` over its seats and bookings. A hold checks every seat, then writes every seat.

**Rejected: a status flag read and then set.** Two requests both read Free and both write Held. Layer 1.

**Rejected: a lock per seat.** Two requests lock seats in opposite orders and wait for ever, and a reader can see half a hold. Layer 1.

### The deadline is data

**Chosen:** `HeldUntil` on the booking, compared with the clock on every call.

**Rejected: a timer for each hold.** The timer races with a payment, and timers do not survive a restart. Layer 3.

### Charge outside the lock, with a claim

**Chosen:** `StartPay` sets `Paying`, `BookingService` calls `Charge` with no lock, and `FinishPay` records the result.

**Rejected: keep the lock during `Charge`.** One slow card stops every user of the show. Layer 4.

### Paying keeps the seats past the deadline

**Chosen:** `holds` returns true for `Paying` at any time; the adapter's timeout limits the wait.

**Rejected: the deadline also applies during `Paying`.** A charge that succeeds after the deadline takes money for seats that another user keeps. Layer 5.

## 20. Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| The provider timed out, the charge succeeded, and the hold then expired | Money moved, but the seats are free. A reconciliation job reads the result of the provider for each `Expired` booking with a payment row and refunds it. |
| Pay again after a confirmation | `StartPay` returns the `Confirmed` booking with `claimed = false`. No second charge, no second notification. |
| The seat map is stale | The map shows B5 free, but `Hold` checks again under the lock and returns `ErrTaken`. |
| A request names 11 seats, an unknown seat, or one seat two times | `check` returns `ErrInvalid` before any change. |
| The sweeper is late or stopped | Holds stay correct, because every call compares `HeldUntil` with the clock. Only the "hold expired" messages are late. |

## 21. Extension Points

| Extension | What changes |
|---|---|
| Cancel a confirmed booking with a refund | `Booking` gets a `Refunded` state. A `RefundPolicy` strategy gives the amount, and `Payments` gets `Refund(key, amount)`. |
| A queue for a first night | A waiting room in front of `BookingService` that lets in a fixed number of users each second. `Show` does not change. |
| Many processes | `Show` moves to database rows; the conditional `UPDATE` of section 18 replaces `Show.mu`. |

## 22. Staff-Level Summary

```text
INPUT    client: Shows, SeatMap, Hold, Pay, Cancel          sweeper: Expire (optional)
              │                                                   │
              ▼                                                   ▼
SERVICE  BookingService      no lock; reads Clock; Repository: ShowStore
              │
              ▼
CORE     Show                Aggregate: one mutex per show, no I/O
              │              Booking: Held → Paying → Confirmed; Held → Expired | Cancelled
              └──►  Pricing  Strategy: TierPricing, called at hold time only
              │
              │ Pay: claim under the lock, then unlock
              ▼
OUTPUT   Payments.Charge(key)   no lock held; key = booking ID + declined attempts
         Notifier.Notify        port; after the unlock
```

### Invariants

1. **One owner per seat.** At any time, at most one booking keeps a seat. Safety.
2. **All or nothing.** A hold keeps every requested seat or changes nothing. Safety.
3. **Deadline as data.** A `Held` booking keeps its seats only while `now < HeldUntil`, with no timer. Safety.
4. **Paying pins the seats.** A `Paying` booking keeps its seats until the charge result is recorded, and accepts no second payment or cancel. Liveness, while the provider adapter has a timeout.
5. **Short lock.** Every change to seats and bookings happens under `Show.mu`, and no call to another system runs under it. Safety.
6. **One charge per attempt.** A retry after an unknown result reuses the payment key; only a definite decline makes a new key. Safety.
7. **Frozen price.** The amount of a booking never changes after the hold. Safety.

### Sources

- [awesome-low-level-design: Movie Ticket Booking System](https://github.com/ashishps1/awesome-low-level-design/blob/main/problems/movie-ticket-booking-system.md): the common interview requirements.
- [Stripe: Idempotent requests](https://docs.stripe.com/api/idempotent_requests): a provider stores the result for a key, errors too, which is why a decline needs a new key.
- [PostgreSQL: Read Committed isolation](https://www.postgresql.org/docs/current/transaction-iso.html#XACT-READ-COMMITTED): how a second writer rechecks the `WHERE` of a conditional update.

## 23. Practice

### Change One Requirement

For each change, name the first decision and the smallest change. Then open the answers.

1. A confirmed booking can be cancelled for a refund up to 2 hours before the show.
2. No booking may leave one empty seat between two kept seats.
3. Shows run on many processes.
4. Prices rise as the show fills.

<details><summary>Answers</summary>1. The first decision is the refund amount. A Refunded state in Booking, a RefundPolicy strategy, and Payments.Refund with its own key; Frozen price and One charge per attempt still hold. 2. A SeatRule that Show.Hold calls under the lock after the free check, so All or nothing still holds. 3. The first decision is where the lock lives: a conditional UPDATE on the seat rows of one show replaces Show.mu, and a unique key on bookings(id) replaces the retry map. One owner per seat still holds. 4. A DemandPricing type that reads the share of kept seats; Show passes it in, and Hold still freezes the amount, so Frozen price holds.</details>

### Transfer Problem

Give this to someone who has not read this page, or do it yourself in 25 minutes on a blank page.

> Design the slot booking of a vaccine centre. Each centre has 40 slots per hour. A user picks one slot for each of up to 4 family members and has 5 minutes to confirm with an OTP from the health ID provider, which can take 20 seconds. Two users must never get one slot. A slot that is not confirmed in time goes back. The app retries a request when the network drops.

Write the operations, the owner of each piece of state, the invariants, the method signatures, and one trace of an input on which an obvious design fails.

<details><summary>Answer key: one point each</summary>1. One lock per centre and hour; a request for 4 slots checks all of them, then writes all of them. 2. The 5-minute hold is a deadline on the request, compared with the clock on each call; no timer. 3. The OTP check runs outside the lock after a claim state, and the claim keeps the slots past the deadline until the result arrives. 4. The client makes the request ID, so a retry returns the first hold. 5. The trace: two users read a free slot and both write it, or a timer frees slots during an OTP check. Where a rule of this note does not apply as it is: a slot has no price, so nothing is frozen, and an OTP has no idempotency key, so a retry after a timeout asks for a new OTP rather than reuse a key. A score is a diagnostic. It does not prove that the reader learned the method.</details>

### Rebuild Check

Two days after you read this page, take a blank page and 30 minutes, with no notes. Design the booking core again: the types, `Show.Hold`, `holds`, `StartPay`, `FinishPay` and `BookingService.Pay`. Then check the result against each invariant of the Staff-Level Summary, and against your sketch from Try it yourself. Each invariant that your design breaks names the layer to read again.

### Recall Cards

<details><summary>P1. Two users ask for B5 at once. What stops two owners?</summary>One mutex per show; Hold checks every seat, then writes. Counterexample: a flag read and then set lets both read Free and both write Held.</details>

<details><summary>P2. When is the price of a booking fixed?</summary>At hold time, in Booking.Amount. Counterexample: a price at payment time charges ₹300 for a seat shown at ₹250.</details>

<details><summary>P3. How do the seats of an unpaid hold come back?</summary>HeldUntil is data, and each call compares it with the clock. Counterexample: a timer frees B4 while Alice's charge runs, and B4 gets two owners.</details>

<details><summary>P4. Where does the card charge run?</summary>Outside the show lock, after a Paying claim under it; the result is recorded under it again. Counterexample: a charge under the lock makes 2,000 users wait 30 s.</details>

<details><summary>P5. The hold time ends during a charge. Who keeps the seats?</summary>The Paying booking, until the result is recorded. Counterexample: with the deadline applied, Bob holds B4 and Alice's charge then succeeds.</details>

<details><summary>P6. Which key does a retry send?</summary>The same key after a timeout; a new key only after a definite decline. Counterexample: the booking ID alone returns the old decline for a new card.</details>

<details><summary>P7. The response to a hold is lost. What does the retry get?</summary>The first booking, because the client made the booking ID. Counterexample: with server IDs, the retry gets ErrTaken on its own seats.</details>

<details><summary>Invariant: One owner per seat</summary>At most one booking keeps a seat. Counterexample: two requests that read B5 as free both write it.</details>

<details><summary>Invariant: All or nothing</summary>A hold keeps every requested seat or changes nothing. Counterexample: a hold that writes B6 before it finds B5 kept leaves B6 taken for no booking.</details>

<details><summary>Invariant: Deadline as data</summary>A Held booking keeps its seats only while now < HeldUntil. Counterexample: 10,000 timers are lost on a restart.</details>

<details><summary>Invariant: Paying pins the seats</summary>A Paying booking keeps its seats until its result is recorded. Counterexample: a Paying booking that expires lets a second user take seats that the first one paid for.</details>

<details><summary>Invariant: Short lock</summary>No call to another system runs under Show.mu. Counterexample: a slow provider under the lock stops every user of the show.</details>

<details><summary>Invariant: One charge per attempt</summary>A retry after an unknown result reuses the key. Counterexample: a new key after a timeout can charge two times.</details>

<details><summary>Invariant: Frozen price</summary>The amount never changes after the hold. Counterexample: a price change at 18:02 changes what Alice pays at 18:04.</details>

## 24. Principles and Where Else They Apply

| Principle | Holds when | Other notes |
|---|---|---|
| P1. One lock per aggregate: check everything, then apply | One change touches several parts of one aggregate, and no rule ties two aggregates together. | [Splitwise](splitwise-expense-sharing-lld.md): one lock per group. [Chat application](chat-application-lld.md): one mutex per chat. |
| P2. Freeze the value that the user agreed to, at the moment they agree | The input of the value can change between the agreement and the payment. | None yet |
| P3. Store a deadline as data, and compare it with the clock on each read | Every reader goes through one owner that can read the clock, and a late cleanup only delays messages. | None yet |
| P4. Claim under the lock, call outside it, and record the result under it again | The claim stops every change that conflicts, until the result is recorded. | None yet |
| P5. A record that waits for another system keeps its resources until the result is recorded | The call to the other system has its own timeout. | None yet |
| P6. Change an idempotency key only when the earlier result is known to have failed | The provider stores the result for each key, errors too. | None yet |
| P7. The client names each request, so a retry applies once | The client keeps the name until it gets a reply, and the server keeps each name longer than the longest retry. | [Chat application](chat-application-lld.md): client message ID. [Splitwise](splitwise-expense-sharing-lld.md): expense ID. |

## 25. Evidence

The lab is [labs/lld/movie-booking](../../labs/lld/movie-booking/). `go test -race ./...` passes all 17 tests.

| Claim | Test | Status |
|---|---|---|
| Alice keeps B4 and B5, and Bob's hold for B5 and B6 changes nothing (Layer 1). | `TestAllOrNothing` | Passes |
| 300 concurrent holds for random seat pairs never put one seat in two bookings (Layer 1). | `TestConcurrentHolds` | Passes |
| A hold with no seats, too many seats, an unknown seat or a repeated seat is rejected (Layer 1). | `TestHoldValidation` | Passes |
| The amount is the tier price plus the weekend extra, set at hold time (Layer 2). | `TestPricing` | Passes |
| A price change after the hold does not change the amount (Layer 2). | None | Not checked |
| An expired hold is free for the next hold, and a late `Pay` returns `ErrExpired` (Layer 3). | `TestExpiredHoldIsFree` | Passes |
| The sweeper gives the same seat map as lazy expiry (Layer 3). | `TestSweeperAgreesWithLazyExpiry` | Passes |
| A paid booking is confirmed with one charge and one notification (Layer 4). | `TestPayConfirms` | Passes |
| 20 concurrent `Pay` calls give one charge (Layer 4). | `TestConcurrentPay` | Passes |
| `Pay` or `Cancel` during a charge returns `ErrPaying` (Layer 4). | `TestPayDuringPay` | Passes |
| A `Paying` booking keeps its seats past the deadline (Layer 5). | `TestPayingKeepsSeatsPastDeadline` | Passes |
| A decline after the deadline expires the booking (Layer 5). | `TestDeclineAfterDeadlineExpires` | Passes |
| A decline makes a new key for the next card (Layer 6). | `TestDeclineThenNewCard` | Passes |
| A timeout keeps the key for the retry (Layer 6). | `TestTimeoutKeepsKey` | Passes |
| A repeated booking ID returns the first booking (Layer 7). | `TestHoldRetry` | Passes |
| Shows, the seat map and cancel behave as the Action table says. | `TestFindShows`, `TestSeatMap`, `TestCancel` | Passes |
| A refused hold takes about 0.2 µs. | `BenchmarkHoldTaken` is a benchmark, not a test. | Not checked |
| The transfer-problem score shows that a reader learned the method. | None | Not checked |
