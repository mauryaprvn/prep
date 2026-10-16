# Parking Lot LLD

## 1. Interview Positioning

- Fit: a car arrives, and a large spot is nearer than a medium one. Which spot does it get?
- Speed: how does the lot find the nearest free spot fast after spots come back?
- Entrances: two cars enter at once, and one spot is free. What stops two tickets for it?
- Fee: how do free minutes, started hours and a daily cap turn into one number?
- Window: a driver pays and leaves 30 minutes later. What is due?
- Pay: where does the card charge run, and what stops a second charge?
- Exit: when does a spot become free again?

**Staff signal:** The candidate states each guarantee with its assumptions, and shows the input on which the obvious design fails.

## 2. What Are We Designing?

> Design a parking lot with several floors. Motorcycles, cars and trucks come in through several entrances at the same time. Each spot has a size: small, medium or large. The lot gives each vehicle the nearest free spot that fits and prints a ticket. Display boards show the free spots on each floor. The entrance reads the plate of each vehicle. Before a vehicle leaves, a payment covers its fee, which comes from an hourly rate with a daily cap.

The design is the software core of one lot: spot choice, tickets, fees and payments. Lane hardware and display boards call it through small adapters, and a lane opens its barrier only when the call returns no error. It leaves out barrier and printer control, reservations, and several lots behind one service, which is an HLD problem.

![The components of the parking lot](assets/parking-lot-lld/00-components.svg)

One visit is the running example:

![One visit: enter 10:00, pay 12:50, exit 13:05](assets/parking-lot-lld/01-one-visit.svg)

| Action | What it does | Writes? |
|---|---|---|
| `Enter` | Give the vehicle the nearest free spot that fits, and open a ticket. | Yes |
| `Due` | Return what a ticket owes now. | No |
| `Pay` | Charge what a ticket owes now. | Yes |
| `Exit` | Close the ticket and free its spot, if nothing is due. | Yes |
| `TicketFor` | Find the open ticket of a plate, for a lost ticket. | No |
| `Free` | Return the free spots per floor and size, for display boards. | No |

## 3. Glossary

| Term | Meaning in this design |
|---|---|
| Spot | A space for one vehicle. It has an ID, a floor, a size and a rank. |
| Fit | A spot fits a vehicle when the spot size is the smallest size for that vehicle type, or larger. |
| Rank | A fixed number for each spot in the layout. A lower rank is nearer to the entrance. |
| Ticket | The record of one visit, from `Enter` to `Exit`. |
| Open ticket | A ticket that is not `Closed`. A plate has at most one open ticket. |
| Fee | The price of the whole stay, from entry to a given time. `Pricing` calculates it. |
| Due | What a ticket owes now: the fee minus the amount paid. It is zero inside the exit window. |
| Started hour | An hour of the stay that has begun. The fee counts it as a full hour. |
| Daily cap | The maximum fee for one 24-hour period. |
| Exit window | The 15 minutes after a payment. In this time, the vehicle can leave with nothing due. |
| Claim | Set a ticket to `Paying` under the lock. After that, no second payment or exit can start. |

## 4. Clarifying Questions

| Question | What it changes |
|---|---|
| Can a car take a large spot? | Yes, but only when no medium spot is free. Layer 1. |
| What does "nearest" mean? | A fixed `Rank` for each spot, lower floors first. A distance per entrance changes only the `Allocator`. |
| Does a truck need more than one spot? | No, one large spot holds one truck. If yes, the `Allocator` must find adjacent free spots in one row. |
| How many entrances and exits? | Several, at the same time. One lock covers the check and the take of a spot. Layer 3. |
| How is the fee calculated? | Free minutes, then each started hour at a rate per vehicle type, with a daily cap. Layer 4. |
| How long can a driver take to leave after a payment? | 15 minutes, the exit window. After it, `Exit` asks for the rest of the fee. Layer 5. |
| Where do drivers pay? | At a pay station, in a phone app, or at the exit lane. All three call `Pay`, so two calls can race on one ticket. Layer 6. |
| What if the driver loses the ticket? | The entrance read the plate. `TicketFor` finds the ticket, and the fee uses the real entry time. |
| Does the lot know which spot a vehicle really uses? | Not in the base design, which has no spot sensors. The assigned spot is the record. |

**Assumptions:** one lot in one process; money in integer paise; the entrance reads every plate and vehicle type; a lane opens its barrier only when the call returns no error.

## 5. Requirements and Use Cases

| Requirement | Primary use case | Observable result |
|---|---|---|
| Keep large spots for trucks | A car arrives. Large F0-4 (rank 4) and medium F1-2 (rank 102) are free. | The car gets F1-2. F0-4 stays free for a truck. |
| Assign the nearest spot that fits | A motorcycle arrives. Small spots F0-1 (rank 1) and F1-1 (rank 101) are free. | It gets F0-1 and a ticket. |
| Reject when no spot fits | A truck arrives, and no large spot is free. | `Enter` returns `ErrFull`. Cars still enter. |
| Two entrances at once | Two cars enter at the same moment, and one medium spot is free. | One car gets it. The other car gets a large spot or `ErrFull`. |
| Pay the fee | A car stays 2 h 50 m. | `Pay` charges ₹150 for three started hours. |
| Exit inside the window | The car pays at 12:50 and leaves at 13:05. | `Exit` succeeds. Nothing more is due. |
| Exit after the window | The car pays at 12:50 and leaves at 13:20. | `Exit` returns `ErrDue` with ₹50. |
| One charge for one amount | The app and the pay station pay one ticket at the same time. | One charge. The other call gets `ErrPaying`. |
| Lost ticket | The driver lost the ticket. | `TicketFor(plate)` returns the ticket. The fee uses the real entry time. |
| Show free spots | A board refreshes. | Free spots per floor and size. The read changes nothing. |

**Try it yourself:** sketch the classes and their operations, then read on.

## 6. Layer 1: Keep Large Spots for Trucks

**Requirement:** a car arrives. Large F0-4 (rank 4) and medium F1-2 (rank 102) are free. The car gets F1-2, and F0-4 stays free for a truck.

**First attempt: the nearest free spot of any size that fits.**

```text
free: F0-4 (L, 4), F1-2 (M, 102), F1-3 (M, 103), F1-4 (L, 104)
car A     F0-4
car B     F1-2
truck C   F1-4
truck D   ErrFull; F1-3 (M) stays empty
```

**Fails because:** a car took a large spot while a medium spot was free, so the lot refuses truck D. That breaks Keep large spots for trucks. Best fit on the same input parks all four: A → F1-2, B → F1-3, C → F0-4, D → F1-4.

**Invariant (safety):** `Take` gives the smallest size that fits, and the lowest rank within that size.

**Smallest change:** the table `minSize` from each `VehicleType` to its smallest `SpotSize`, and an `Allocator` whose `Take` tries sizes from `minSize[v]` upward:

```go
var minSize = [...]SpotSize{Motorcycle: Small, Car: Medium, Truck: Large}

// Take removes and returns the nearest free spot of the smallest size that fits v.
func (a *NearestFit) Take(v VehicleType) (Spot, bool) {
	for size := minSize[v]; size < numSizes; size++ {
		h := &a.free[size] // Layer 2: one heap of free spots per size
		if h.Len() == 0 {
			continue // no free spot of this size; try the next size up
		}
		s := heap.Pop(h).(Spot) // the nearest free spot of the smallest size
		a.isFree[s.ID] = false
		a.counts[floorSize{s.Floor, s.Size}]--
		return s, true
	}
	return Spot{}, false // no size that fits has a free spot
}
```

A vehicle type is an enum and a table entry, not a subclass: the fit rule is one lookup, and a new type adds one value and one entry.

### Your turn

Every small spot is taken. A motorcycle arrives, and medium F1-2 and large F0-4 are free. Which spot does it get?

<details><summary>Answer</summary>F1-2. Take starts at Small, finds that heap empty, and pops the nearest Medium spot before it looks at Large.</details>

> [!IMPORTANT]
> **P1. Give each request the smallest resource that fits, before the nearest one.** Holds when larger resources also serve smaller requests, and the larger requests have fewer resources that fit them.

## 7. Layer 2: The Nearest Free Spot, Fast

**Requirement:** a motorcycle arrives, and small spots F0-1 (rank 1) and F1-1 (rank 101) are free. It gets F0-1, in O(log n), also after many spots came back.

**First attempt: a free list in release order.**

```text
medium spots freed:  F1-3 at 09:00, then F0-2 at 09:30
queue:               F1-3, F0-2
10:00 car A          F1-3 on floor 1, though F0-2 on floor 0 is free
```

**Fails because:** the release order has no relation to distance, which breaks Assign the nearest spot that fits. A scan of all spots finds the nearest one, but costs O(n) for each `Enter`, and a sorted slice costs O(n) for each `Release`.

**Invariant (safety):** each free spot is in exactly one heap, the heap of its own size, and no spot is in a heap two times.

**Smallest change:** `NearestFit` keeps one min-heap of free spots for each size, ordered by rank and then by ID, so the same input always gives the same spot. `Release` pushes a spot back into the heap of its own size:

![Free spots of the running example, one heap per size](assets/parking-lot-lld/02-free-heaps.svg)

```go
// Release puts s back in the heap of its own size.
// A spot that is unknown or already free is ignored, so no spot is in a heap twice.
func (a *NearestFit) Release(s Spot) {
	if !a.known[s.ID] || a.isFree[s.ID] {
		return
	}
	a.isFree[s.ID] = true
	a.counts[floorSize{s.Floor, s.Size}]++
	heap.Push(&a.free[s.Size], s)
}

func (h spotHeap) Less(i, j int) bool {
	if h[i].Rank != h[j].Rank {
		return h[i].Rank < h[j].Rank
	}
	return h[i].ID < h[j].ID
}
```

`spotHeap` also has the four other methods of `container/heap`: `Len`, `Swap`, `Push` and `Pop`. `Take` checks at most three heaps and pops from one: O(log n). `Release` pushes once: O(log n). `counts` changes with each `Take` and `Release`, so `Free` gives the board numbers without a scan.

> [!IMPORTANT]
> **P2. Keep free resources in a priority queue keyed by the order in which you hand them out.** Holds when the order is a fixed key of each resource, and resources come back in any order.

## 8. Layer 3: Two Entrances at Once

**Requirement:** two cars enter at the same moment, and one medium spot is free. One car gets it, and the other gets a large spot or `ErrFull`.

**First attempt: a free flag on each spot, read and then set.**

```text
F1-2 is the only free medium spot. No large spot is free.
t1   entrance A reads F1-2.free   true
t2   entrance B reads F1-2.free   true
t3   entrance A takes F1-2; prints T3
t4   entrance B takes F1-2; prints T4
```

**Fails because:** two tickets name F1-2, which breaks Two entrances at once. The read and the write are two steps, and another entrance runs between them. A lock for each spot guards one flag, but `Enter` also changes the ticket table and the plate index.

**Invariant (safety):** a spot is in its free heap, or exactly one open ticket holds it, never both; and a plate has at most one open ticket.

**Smallest change:** the aggregate `Lot` with one `sync.Mutex` over the allocator, the ticket table and the plate index:

```go
// Enter gives v the nearest free spot that fits and opens a ticket.
func (l *Lot) Enter(v Vehicle) (Ticket, error) {
	if v.Plate == "" || !v.Type.valid() {
		return Ticket{}, ErrInvalid
	}
	l.mu.Lock()
	defer l.mu.Unlock()
	if _, inside := l.byPlate[v.Plate]; inside {
		return Ticket{}, ErrInside
	}
	spot, ok := l.alloc.Take(v.Type)
	if !ok {
		return Ticket{}, ErrFull
	}
	l.seq++
	t := &Ticket{ID: TicketID(fmt.Sprintf("T%d", l.seq)), Vehicle: v, Spot: spot,
		EnteredAt: l.clock.Now(), State: Active}
	l.tickets[t.ID] = t
	l.byPlate[v.Plate] = t.ID // TicketFor reads it for a lost ticket
	return *t, nil
}
```

`Enter` returns a copy of the ticket, so the caller cannot change the ticket that the lot keeps. `NearestFit` is not safe for concurrent use; `Lot` calls it only under its lock.

> [!IMPORTANT]
> **P3. One lock per aggregate: check everything, then apply.** Holds when one change touches several parts of one aggregate, and the aggregate gets few writes per second.

## 9. Layer 4: The Tariff

**Requirement:** a car stays 2 h 50 m and pays ₹150 for three started hours. A stay of 15 minutes or less is free, and one day costs at most ₹300.

**First attempt: the rate times the full hours of the stay.**

```text
stay        full hours   fee     wanted
10 min      0            ₹0      ₹0
2 h 50 m    2            ₹100    ₹150, three started hours
26 h        26           ₹1300   ₹400, one day capped, then 2 hours
```

**Fails because:** the stay of 2 h 50 m loses a started hour, and the stay of 26 hours ignores the cap. That breaks Pay the fee.

**Invariant (safety):** the fee is zero inside the free minutes, counts each started hour, caps each 24-hour period, and never decreases as the stay grows.

**Smallest change:** the strategy `Pricing`, implemented by `Tariff`. It works on elapsed time in integer paise:

![Car fee by length of stay](assets/parking-lot-lld/05-fee-steps.svg)

```go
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
```

The lab tariff is ₹20 an hour for a motorcycle, ₹50 for a car and ₹100 for a truck, with daily caps of ₹100, ₹300 and ₹600. A stay of 16 minutes is one started hour, ₹50: the fee does not subtract the free minutes. `out.Sub(in)` uses elapsed time, so a stay across a daylight saving change counts the right hours.

### Your turn

A car stays 7 hours. What is the fee?

<details><summary>Answer</summary>₹300. Seven started hours at ₹50 is ₹350, which is above the daily cap of ₹300.</details>

> [!IMPORTANT]
> **P4. Round a duration up to whole billed units, then cap each period.** Holds when the tariff charges for each started unit, and the cap belongs to a fixed period.

## 10. Layer 5: What a Ticket Owes

**Requirement:** a car enters at 10:00 and pays ₹150 at 12:50. It can leave by 13:05 with nothing due; at 13:20, `Exit` asks for ₹50.

**First attempt: after a payment, a late exit pays a new fee from `PaidAt`.**

```text
10:00   enter
12:10   pay ₹150: the fee for three started hours
12:40   exit; the window ended at 12:25
        fee from 12:10 to 12:40: one started hour, ₹50
        stay 2 h 40 m: still three started hours, ₹150 paid
```

**Fails because:** the driver pays ₹50 for an hour that the first payment covered, which breaks Exit after the window.

**Invariant (safety):** due is the fee of the whole stay minus the amount paid, and zero inside the exit window. This assumes that `Pricing` never decreases as the stay grows.

**Smallest change:** the fields `Ticket.Paid` and `Ticket.PaidAt`, and `Lot.due`, which the lot computes when a lane asks and never stores:

```go
// due is what t owes at now: the fee for the whole stay minus what was paid.
// For exitWithin after a payment, it is zero. The caller holds the lock.
func (l *Lot) due(t *Ticket, now time.Time) Money {
	if t.State == Paid && now.Sub(t.PaidAt) <= l.exitWithin {
		return 0
	}
	return max(0, l.pricing.Fee(t.Vehicle, t.EnteredAt, now)-t.Paid)
}
```

One formula covers a first payment, a top-up after the window, and a free stay. In the visit, at 13:20 the fee for 3 h 20 m is ₹200 and ₹150 is paid, so ₹50 is due. At 13:05 the fee is also ₹200, but the window holds it.

> [!IMPORTANT]
> **P5. Compute what is owed from the whole history, minus what was paid.** Holds when the price of the history never decreases as it grows.

## 11. Layer 6: Pay Outside the Lock

**Requirement:** the app and the pay station pay ticket T1 at the same time. One charge runs, and the other call gets `ErrPaying`. No lane waits for the card network.

**First attempt: keep the lot lock during the card charge.**

```text
12:50:00   pay station: lock, Charge(₹150); the provider is slow
12:50:01   entrance A: Enter waits
12:50:02   exit lane: Exit waits
12:50:30   the provider times out; every lane waited 30 s
```

**Fails because:** one slow card stops every lane of the lot. Without the lock and with no claim, two callers both read "due ₹150" and both charge, which breaks One charge for one amount.

**Invariant (safety):** a `Paying` ticket accepts no second payment and no exit, no call to another system runs under `Lot.mu`, and a retry of one amount reuses its payment key.

**Smallest change:** the state `Paying` as a claim. `Pay` sets it under the lock, calls `Charge` with no lock, and records the result under the lock again:

![Two payments for ticket T1](assets/parking-lot-lld/06-pay-flow.svg)

```go
func (l *Lot) Pay(id TicketID) (Money, error) {
	l.mu.Lock() // 1. claim, under the lock
	t, err := l.open(id)
	if err == nil && t.State == Paying {
		err = ErrPaying
	}
	if err != nil {
		l.mu.Unlock()
		return 0, err
	}
	amount := l.due(t, l.clock.Now())
	if amount == 0 {
		l.mu.Unlock()
		return 0, nil
	}
	before := t.State
	t.State = Paying
	key := fmt.Sprintf("%s/%d", t.ID, t.Paid) // the same for a retry of this payment
	l.mu.Unlock()

	err = l.payments.Charge(key, amount) // 2. charge, with no lock

	l.mu.Lock() // 3. record, under the lock
	defer l.mu.Unlock()
	if err != nil {
		t.State = before
		return 0, err
	}
	t.Paid += amount
	t.PaidAt = l.clock.Now()
	t.State = Paid
	return amount, nil
}
```

The code reads `t` after step 2 without a new lookup. This is safe, because no other call changes a `Paying` ticket. The key is the ticket ID and the amount paid before this charge: `T1/0` for the first payment, `T1/15000` for a top-up. A timeout is not a decline: `Pay` restores the old state, and the retry sends the same key, so the provider charges at most once.

> [!IMPORTANT]
> **P6. Claim under the lock, call outside it, and record the result under it again.** Holds when the claim stops every change that conflicts, until the result is recorded.

## 12. Layer 7: Exit Frees the Spot

**Requirement:** the car pays at 12:50 and leaves at 13:05. Its spot is free again only after `Exit`.

**First attempt: free the spot at payment.**

```text
12:50   T1 pays; F1-2 goes back to the free heap
12:55   a new car enters; Take(Car) gives F1-2
12:56   the new car finds the first car still in F1-2
```

**Fails because:** after a payment the car stands in the spot for up to 15 more minutes, so `Enter` gives one spot to two cars. That breaks the one vehicle per spot rule of Layer 3.

**Invariant (safety):** only `Exit` returns a spot to the `Allocator`, and only one time per ticket.

**Smallest change:** `Exit` is the one path to `Closed`, and the one caller of `Release`:

```go
// Exit closes the ticket and frees its spot when nothing is due.
// With ErrDue it returns the amount due, so the exit lane can ask for it.
func (l *Lot) Exit(id TicketID) (Money, error) {
	l.mu.Lock()
	defer l.mu.Unlock()
	t, err := l.open(id) // ErrNoTicket, or ErrClosed for a second exit
	if err != nil {
		return 0, err
	}
	if t.State == Paying {
		return 0, ErrPaying
	}
	if d := l.due(t, l.clock.Now()); d > 0 {
		return d, ErrDue
	}
	t.State = Closed
	l.alloc.Release(t.Spot)
	delete(l.byPlate, t.Vehicle.Plate)
	return 0, nil
}
```

> [!IMPORTANT]
> **P7. Free a resource when it is given back, not when it is paid for.** Holds when the payment and the physical release happen at different times.

## 13. How We Derive the Entities

**Nouns:** lot, floor, motorcycle, car, truck, entrance, spot, size, vehicle, ticket, plate, payments, fee, hourly rate, daily cap; from the requirements: allocator, nearest fit, count, pricing, tariff, clock.

| Noun | Becomes | Reason |
|---|---|---|
| Lot | Entity → `Lot` | Layer 3: the aggregate root with one lock over tickets and free spots. Without it, two entrances can take one spot. |
| Ticket | Entity → `Ticket` | Layers 3 to 7: an ID and a lifecycle `Active`, `Paying`, `Paid`, `Closed`. Without it, nothing carries the entry time or the claim. |
| Spot | Value Object → `Spot` | Layout data that never changes. The `Allocator` keeps whether a spot is free. |
| Allocator | Interface → `Allocator` | Layer 1: a strategy that chooses a free spot for a vehicle type and takes it back at exit. |
| Nearest fit | Implementation → `NearestFit` | Implements `Allocator`: one min-heap of free spots for each size (Layer 2). |
| Vehicle | Value Object → `Vehicle` | A plate and a type, with no behaviour. |
| Payments | Interface → `Payments` | Layer 6: a port to the card or cash system, called with no lock held. |
| Pricing | Interface → `Pricing` | Layer 4: a strategy that gives the fee of a whole stay. |
| Tariff | Implementation → `Tariff` | Implements `Pricing`: free minutes, a rate for each started hour, and a daily cap. |
| Clock | Interface → `Clock` | A port that gives the current time. Tests set it to check fees. |
| Fee | Derived → `Lot.due` | Layer 5: computed from the entry time, the current time and the tariff. Never stored ahead of a payment. |
| Count | Derived → `Count` | A read model of the free spots per floor and size. A board reads it from `Lot.Free`. |
| Size | Attribute → `Spot.Size` | A `SpotSize` value: `Small`, `Medium` or `Large`. |
| Floor | Attribute → `Spot.Floor` | A floor only groups spots. A `Floor` class would have no behaviour. |
| Entrance | Attribute → `Spot.Rank` | "Nearest" is a distance from the entrance, and the layout stores it as a rank. |
| Plate | Attribute → `Vehicle.Plate` | The key for a lost ticket, and for one open ticket per plate. |
| Hourly rate | Attribute → `Tariff.PerHour` | One amount for each vehicle type. |
| Daily cap | Attribute → `Tariff.DailyCap` | One amount for each vehicle type. |
| Motorcycle | Attribute → `Vehicle.Type` | A `VehicleType` value. A subclass adds no behaviour, because the fit rule is a lookup in `minSize`. |
| Car | Attribute → `Vehicle.Type` | A `VehicleType` value, for the same reason as a motorcycle. |
| Truck | Attribute → `Vehicle.Type` | A `VehicleType` value, for the same reason as a motorcycle. |

**Responsibilities:** each type that the design keeps, with its one responsibility.

```text
Lot         own the tickets and the free spots under one lock; run Enter, Pay and Exit
Ticket      record one visit: vehicle, spot, entry time, amount paid, state
Allocator   choose a free spot for a vehicle type, and take it back at exit
NearestFit  keep free spots in one heap per size; give the nearest spot of the smallest size
Pricing     give the fee of a whole stay
Tariff      calculate a fee from free minutes, started hours and a daily cap
Payments    charge an amount once for each key
Clock       give the current time; tests use a fake
Vehicle     hold a plate and a vehicle type
Spot        hold layout data: ID, floor, size, rank
Count       hold the free spots of one size on one floor
```

## 14. Core Types

The full code, with a test for each example in this note, is in [labs/lld/parking-lot](../../labs/lld/parking-lot/). Run it with `go test -race ./...`.

### Primitives and Enums

```go
// VehicleType decides the smallest spot size that holds a vehicle.
type VehicleType uint8
const (
	Motorcycle VehicleType = iota
	Car
	Truck
)

// SpotSize is the size of a spot. A spot holds every vehicle whose smallest size is the same or smaller.
type SpotSize uint8
const (
	Small SpotSize = iota
	Medium
	Large
	numSizes
)

// TicketState is the lifecycle of one visit.
type TicketState uint8
const (
	Active TicketState = iota // vehicle inside, nothing paid
	Paying                    // a Charge call is in progress; no second payment or exit
	Paid                      // paid through PaidAt
	Closed                    // vehicle left; the spot is free again
)

// Money is an amount in paise. ₹50 is 5000.
type Money int64

type SpotID string
type TicketID string
```

### Value Types

```go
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
```

### Interfaces

```go
// Allocator is called by Lot under its lock; implemented by NearestFit.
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
```

### Entities

```go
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

// NearestFit keeps one min-heap of free spots for each size, ordered by Rank.
// It is not safe for concurrent use: Lot calls it under its lock.
type NearestFit struct {
	free   [numSizes]spotHeap
	known  map[SpotID]bool
	isFree map[SpotID]bool
	counts map[floorSize]int
}

// Tariff charges each started hour, with free minutes and a cap per 24 hours.
type Tariff struct {
	FreeFor  time.Duration // a stay of this length or less is free
	PerHour  map[VehicleType]Money
	DailyCap map[VehicleType]Money
}
```

## 15. Entity and Communication Diagram

```mermaid
classDiagram
    direction LR
    %% ── Interfaces ──
    class Allocator {
        <<interface>>
        +Take(v VehicleType) (Spot, bool)
        +Release(s Spot) void
        +Free() []Count
    }
    class Pricing {
        <<interface>>
        +Fee(v Vehicle, in Time, out Time) Money
    }
    class Payments {
        <<interface>>
        +Charge(key string, amount Money) error
    }
    class Clock {
        <<interface>>
        +Now() Time
    }
    %% ── Concrete classes ──
    class Lot {
        -mu sync.Mutex
        -alloc Allocator
        -pricing Pricing
        -payments Payments
        -clock Clock
        -exitWithin Duration
        -tickets map of TicketID to Ticket
        -byPlate map of string to TicketID
        -seq int
        +Enter(v Vehicle) (Ticket, error)
        +Due(id TicketID) (Money, error)
        +Pay(id TicketID) (Money, error)
        +Exit(id TicketID) (Money, error)
        +TicketFor(plate string) (TicketID, error)
        +Free() []Count
    }
    class NearestFit {
        -free heaps of Spot, one per size
        -known map of SpotID to bool
        -isFree map of SpotID to bool
        -counts map of floor and size to int
        +Take(v VehicleType) (Spot, bool)
        +Release(s Spot) void
        +Free() []Count
    }
    class Tariff {
        +FreeFor Duration
        +PerHour map of VehicleType to Money
        +DailyCap map of VehicleType to Money
        +Fee(v Vehicle, in Time, out Time) Money
    }
    %% ── Entities with all-public fields ──
    class Ticket {
        +ID TicketID
        +Vehicle Vehicle
        +Spot Spot
        +EnteredAt Time
        +Paid Money
        +PaidAt Time
        +State TicketState
    }
    %% ── Value types ──
    class Vehicle {
        +Plate string
        +Type VehicleType
    }
    class Spot {
        +ID SpotID
        +Floor int
        +Size SpotSize
        +Rank int
    }
    class Count {
        +Floor int
        +Size SpotSize
        +Free int
    }
    %% ── Realizations ──
    NearestFit ..|> Allocator
    Tariff ..|> Pricing
    %% ── Aggregations and compositions ──
    Lot o-- "1" Allocator
    Lot o-- "1" Pricing
    Lot o-- "1" Payments
    Lot o-- "1" Clock
    Lot "1" *-- "*" Ticket
    NearestFit "1" *-- "*" Spot : free spots
    Ticket "1" *-- "1" Vehicle
    Ticket "1" *-- "1" Spot : copy of its spot
    %% ── Dependencies ──
    Allocator ..> Count : Free returns
    Lot ..> Count : Free returns
    Pricing ..> Vehicle : Fee reads Type
```

## 16. Design Patterns Used

| Pattern | Where | Why it fits |
|---|---|---|
| Strategy | `Allocator`: `NearestFit` | The spot rule differs between lots: nearest per entrance, or some large spots kept for trucks. `Lot` calls `Take` and does not change (Layers 1 and 2). |
| Strategy | `Pricing`: `Tariff` | Prices change more often than code. A night rate or a monthly pass is a new type (Layer 4). |
| Aggregate | `Lot` | One `Enter` changes the free heap, the ticket table and the plate index. With one owner and one lock, a reader never sees half of a change (Layer 3). |
| Value Object | `Vehicle`, `Spot`, `Count` | They never change after creation, so a copy is safe to give to another goroutine. |

### SOLID in This Design

**Single Responsibility:** `NearestFit` changes when the rule for spot choice changes. `Tariff` changes when prices change. `Lot` changes when the ticket rules change. A payment adapter changes when the card provider changes.

**Open/Closed:** a lot that keeps two large spots for trucks adds a `KeepForTrucks` allocator that wraps `NearestFit`. A night rate adds a `Pricing` type. `Lot` does not change.

**Liskov Substitution:** every `Allocator` returns only a free spot that fits, and never returns a spot two times without a `Release` between. Every `Pricing` returns a fee of zero or more that never decreases as `out` grows; `Lot.due` depends on this. Every `Payments` charges at most once for one key.

**Interface Segregation:** `Pricing`, `Payments` and `Clock` have one method each. `Allocator` has a write side (`Take`, `Release`) and a read side (`Free`). If reports such as occupancy history join it, split the read side into its own interface.

**Dependency Inversion:** `NewLot` receives the `Allocator`, `Pricing`, `Payments` and `Clock`. `Lot` never calls `time.Now()` or a card SDK directly. The lot is not a Singleton: tests build many lots with fake clocks, in parallel.

## 17. State Machine: Ticket

![State machine: Ticket](assets/parking-lot-lld/03-ticket-state-machine.svg)

| From | Event | Guard | To | Effect |
|---|---|---|---|---|
| [*] | Enter | a free spot fits | Active | take the spot; open the ticket |
| Active | Pay | due > 0 | Paying | claim; unlock; Charge(key, due) |
| Active | Pay | due = 0 | Active | return 0; no Charge |
| Active | Exit | due = 0 (free minutes) | Closed | free the spot |
| Active | Exit | due > 0 | Active | return ErrDue with the amount |
| Paying | Charge succeeds | | Paid | add to Paid; set PaidAt |
| Paying | Charge fails | no earlier payment | Active | return the error |
| Paying | Charge fails | earlier payment | Paid | return the error |
| Paying | Pay or Exit | | Paying | return ErrPaying |
| Paid | Pay | due > 0 (window over) | Paying | claim; unlock; Charge(key, due) |
| Paid | Pay | due = 0 | Paid | return 0; no Charge |
| Paid | Exit | due = 0 | Closed | free the spot |
| Paid | Exit | due > 0 (window over) | Paid | return ErrDue with the amount |
| Closed | Pay or Exit | | Closed | return ErrClosed |

`Enter` with no free spot that fits returns `ErrFull` and opens no ticket. Only `Exit` frees a spot (Layer 7), and only a `Paying` ticket waits for another system (Layer 6).

## 18. Concurrency Model

```text
 entrance lanes       pay stations, app        exit lanes          display boards
       │ Enter               │ Due, Pay               │ Exit               │ Free
       ▼                     ▼                        ▼                    ▼
 ┌───────────────────────────────────────────────────────────────────────────────┐
 │ Lot   one sync.Mutex guards: Allocator heaps and counts, tickets, byPlate       │
 │       each hold: map and heap work only, about 1 µs; no I/O                     │
 └──────────────────────────────┬────────────────────────────────────────────────┘
                                │ Pay only: claim, then unlock
                                ▼
                     Payments.Charge   1 to 3 s, no lock held
                                │
                                ▼ lock, record the result, unlock
```

![Lock scope of Pay, with a second payment and an entrance](assets/parking-lot-lld/04-pay-lock-scope.svg)

In the figure, the pay station holds `Lot.mu` for about a microsecond on each side of a 1.6 s charge. A second payment for T1 gets `ErrPaying`, and an entrance gets a spot with no wait.

Each lane runs in its own goroutine and calls `Lot` directly. A lane admits about one vehicle each 6 seconds, so ten lanes and five pay stations make fewer than 5 calls each second, and each call holds the lock for about a microsecond. In a database, `SELECT ... WHERE free AND size >= $1 ORDER BY size, rank LIMIT 1 FOR UPDATE SKIP LOCKED` replaces the heaps and the lock, and two entrances skip each other's locked rows.

**Ownership invariant:** only a goroutine that holds `Lot.mu` writes spot or ticket state. No goroutine calls another system while it holds `Lot.mu`.

## 19. Key Design Decisions and Rejected Alternatives

### One lock for the whole lot

**Chosen:** one `sync.Mutex` in `Lot` guards the free heaps, the tickets and the plate index.

**Rejected: a lock per spot.** It guards one flag, but `Enter` also changes the ticket table and the plate index. Layer 3.

**Rejected: an actor goroutine that owns the lot.** Every call becomes a message and a reply channel. A mutex held for a microsecond gives the same order with less code.

### Smallest size first, then the nearest spot

**Chosen:** `NearestFit` checks sizes from `minSize[v]` upward, and pops the lowest rank from the first heap that is not empty.

**Rejected: the nearest spot of any size that fits.** Cars take the large spots, and the lot refuses trucks. Layer 1.

**Rejected: a sorted scan of all spots.** Correct, but O(n) for each `Enter`; the heap stays O(log n) for an airport lot of 50,000 spots. Layer 2.

### Charge outside the lock, with a claim

**Chosen:** `Pay` sets `Paying` under the lock, calls `Charge` without it, and records the result under it again.

**Rejected: keep the lock during `Charge`.** Every lane waits for each card. Layer 6.

### The fee covers the whole stay

**Chosen:** due is `Fee(EnteredAt, now)` minus `Paid`, and zero inside the exit window.

**Rejected: a separate fee from `PaidAt` for a late exit.** It charges again for an hour that the first payment covered. Layer 5.

### Free the spot at exit

**Chosen:** only `Exit` calls `Release`.

**Rejected: free the spot at payment.** `Enter` can give the spot to a second car while the first one still stands in it. Layer 7.

### Plain data for vehicles, floors and the lot

**Chosen:** `VehicleType` is an enum with the `minSize` table, a floor is `Spot.Floor`, and `NewLot` builds a lot from its parts.

**Rejected: `Car`, `Truck` and `Motorcycle` subclasses with a `CanFit` method.** They hold no state and one rule each.

**Rejected: a Singleton `ParkingLot`.** A global instance shares state between tests.

## 20. Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| A truck arrives when only small and medium spots are free | `Enter` returns `ErrFull`. Cars and motorcycles still enter. |
| The same plate enters two times | `Enter` returns `ErrInside`. An attendant checks for a misread or a copied plate. |
| A stay inside the free minutes | `due` is zero, so `Exit` closes the ticket without a payment. |
| The card is declined | `Pay` restores the old state. `Exit` still returns `ErrDue`. |
| The provider times out, and the driver tries again | The retry has the same key, `T1/0`, so the provider charges at most once. |
| `Exit` during a charge | `Exit` returns `ErrPaying`. The barrier stays closed until the charge result arrives. |
| One ticket is used at the exit two times | The second `Exit` returns `ErrClosed`. |
| A lost ticket | `TicketFor(plate)` finds it. The fee uses the real entry time. |
| A bug calls `Release` two times for one spot | `NearestFit` ignores a spot that is already free. No spot is in a heap twice. |
| A driver takes a ticket, then backs out of the entrance | The spot stays taken. An attendant calls `Exit`; inside the free minutes, nothing is due. |
| A vehicle uses a spot other than its assigned spot | The base design cannot see it. Spot sensors are an extension. |

## 21. Extension Points

| Extension | What changes |
|---|---|
| The nearest spot to each entrance | `NearestFit` keeps one heap per entrance and size, and skips a spot that `isFree` marks as taken. `Lot.Enter` passes the entrance. |
| Keep some large spots for trucks | A `KeepForTrucks` type wraps an `Allocator` and refuses a car the last two large spots. |
| Chargers for electric vehicles | `Spot` gets a `Charger` field and `Vehicle` a `NeedsCharger` field. A new `Allocator` keeps charger spots in their own heaps. |
| Trucks that need adjacent spots | A new `Allocator` finds a run of adjacent free spots in one row, and `Ticket` holds a list of spots. |
| Night rates and monthly passes | A new `Pricing` type. It reads `in` and `out` for the time of day, and `Vehicle.Plate` for a pass. |
| Spot sensors | A sensor event moves `Ticket.Spot` to the spot that the vehicle really uses. |
| A restart without data loss | `Lot` saves tickets through a Repository; section 18 names the query. |

## 22. Staff-Level Summary

```text
INPUT    entrance lanes    pay stations, app    exit lanes    display boards
              │ Enter           │ Due, Pay          │ Exit         │ Free (poll)
              ▼                 ▼                   ▼              ▼
CORE     Lot          Aggregate: one mutex, about 1 µs a hold, no I/O
              │       Ticket state machine: Active → Paying → Paid → Closed
              ├──►  Allocator   Strategy: NearestFit, one min-heap per size
              ├──►  Pricing     Strategy: Tariff, started hours and a daily cap
              └──►  Clock       a fake in tests
              │ Pay: claim under the lock, then unlock
              ▼
OUTPUT   Payments.Charge(key)   no lock held; key = ticket ID + amount paid before
```

### Invariants

1. **One vehicle per spot.** A spot is in its free heap, or exactly one open ticket holds it. Never both. Safety.
2. **Best fit.** `Take` gives the smallest size that fits, and the lowest rank within that size. Safety.
3. **Short lock.** Every change to spots and tickets happens under `Lot.mu`, and no call to another system runs under it. Safety.
4. **One charge per amount.** A `Paying` ticket accepts no second payment and no exit, and a retry reuses the payment key. Safety.
5. **Whole-stay fee.** Due is the fee of the whole stay minus the amount paid, and zero inside the exit window. Safety.
6. **Exit frees the spot.** Only `Exit` returns a spot to the `Allocator`, and only one time per ticket. Safety.
7. **One open ticket per plate.** `byPlate` holds each plate at most once. Safety.

### Sources

- [Hello Interview: Parking Lot](https://www.hellointerview.com/learn/low-level-design/problem-breakdowns/parking-lot): the scope, and the questions that an interviewer expects.
- [awesome-low-level-design: Parking Lot](https://github.com/ashishps1/awesome-low-level-design/blob/main/problems/parking-lot.md): the common requirements, and the Singleton and subclass design that this note rejects.
- [PostgreSQL: the locking clause](https://www.postgresql.org/docs/current/sql-select.html#SQL-FOR-UPDATE-SHARE): `FOR UPDATE SKIP LOCKED` from section 18.
- [Go: container/heap](https://pkg.go.dev/container/heap): the heap interface that `NearestFit` uses.

## 23. Practice

### Change One Requirement

For each change, name the first decision and the smallest change. Then open the answers.

1. Each entrance has its own "nearest" order.
2. Electric cars need a spot with a charger.
3. A night rate applies from 22:00 to 06:00.
4. The lot keeps the last two large spots for trucks.

<details><summary>Answers</summary>1. The first decision is the heap key. NearestFit keeps one heap per entrance and size, and Lot.Enter passes the entrance; Best fit still holds for each entrance. 2. Spot gets a Charger field and Vehicle a NeedsCharger field, and a new Allocator keeps charger spots in their own heaps; One vehicle per spot still holds. 3. A new Pricing type reads the time of day from in and out; it must still never decrease as out grows, so Whole-stay fee still holds. 4. A KeepForTrucks type wraps the Allocator and refuses a car when two or fewer large spots are free; Lot does not change.</details>

### Transfer Problem

Give this to someone who has not read this page, or do it yourself in 25 minutes on a blank page.

> Design the locker bank of a train station. Lockers are small, medium or large, in rows nearest the gate first. A traveller picks a size, gets the nearest locker that fits, and pays per started 6 hours, at most ₹400 per day. They pay at a kiosk or in an app, and the locker opens only when nothing is due. Two kiosks serve travellers at the same time, and the card network is slow at rush hour.

Write the operations, the owner of each piece of state, the invariants, the method signatures, and one trace of an input on which an obvious design fails.

<details><summary>Answer key: one point each</summary>1. The smallest size that fits first, then the nearest locker; one heap of free lockers per size. 2. One lock over the free heaps and the open rentals; check and take in one step. 3. The fee rounds up to started 6-hour blocks and caps each day; due is the fee of the whole rental minus what was paid. 4. The charge runs outside the lock after a claim state, with a key that a retry reuses. 5. A locker goes back to its heap only when the traveller closes it empty, not at payment. Where a rule of this note does not apply as it is: the traveller picks the size, so a large locker is never given for a small bag by fit; the rule of best fit applies only when the picked size is full. An exit window is not needed if the locker opens at the moment of payment. A score is a diagnostic. It does not prove that the reader learned the method.</details>

### Rebuild Check

Two days after you read this page, take a blank page and 30 minutes, with no notes. Design the lot core again: the types, `NearestFit.Take`, `Lot.Enter`, `Tariff.Fee`, `Lot.due`, `Lot.Pay` and `Lot.Exit`. Then check the result against each invariant of the Staff-Level Summary, and against your sketch from Try it yourself. Each invariant that your design breaks names the layer to read again.

### Recall Cards

<details><summary>P1. A car arrives; a large spot is nearer than a medium one. Which does it get?</summary>The medium one: the smallest size that fits comes first. Counterexample: the nearest spot of any size lets cars fill the large spots, and a truck gets ErrFull.</details>

<details><summary>P2. How does the lot find the nearest free spot fast?</summary>One min-heap of free spots per size, ordered by rank. Counterexample: a free list in release order gives F1-3 on floor 1 while F0-2 on floor 0 is free.</details>

<details><summary>P3. Two entrances, one free spot. What stops two tickets?</summary>One mutex over the allocator, tickets and plate index. Counterexample: two entrances read the flag as free and both take F1-2.</details>

<details><summary>P4. What is the fee for a car that stays 2 h 50 m?</summary>₹150: three started hours at ₹50, under the ₹300 daily cap. Counterexample: full hours only give ₹100.</details>

<details><summary>P5. Paid ₹150 at 12:10, leaves at 12:40. What is due?</summary>Nothing: the whole stay is still three started hours. Counterexample: a new fee from PaidAt charges ₹50 for an hour already paid.</details>

<details><summary>P6. Where does the card charge run?</summary>Outside the lot lock, after a Paying claim under it. Counterexample: a charge under the lock makes every lane wait 30 s for one slow card.</details>

<details><summary>P7. When does a spot become free?</summary>At Exit, never at payment. Counterexample: a spot freed at 12:50 goes to a new car while the first car still stands in it.</details>

<details><summary>Invariant: One vehicle per spot</summary>A spot is free or held by exactly one open ticket. Counterexample: a flag read and then set gives one spot two tickets.</details>

<details><summary>Invariant: Best fit</summary>Take gives the smallest size that fits, then the lowest rank. Counterexample: truck D gets ErrFull while a medium spot stays empty.</details>

<details><summary>Invariant: Short lock</summary>No call to another system runs under Lot.mu. Counterexample: Charge under the lock stops every lane.</details>

<details><summary>Invariant: One charge per amount</summary>A Paying ticket accepts no second payment, and a retry reuses the key. Counterexample: two callers read due ₹150 and both charge.</details>

<details><summary>Invariant: Whole-stay fee</summary>Due is the whole-stay fee minus Paid, zero in the window. Counterexample: a fee from PaidAt charges for an hour already paid.</details>

<details><summary>Invariant: Exit frees the spot</summary>Only Exit releases a spot, once per ticket. Counterexample: Release at payment double-books the spot for 15 minutes.</details>

<details><summary>Invariant: One open ticket per plate</summary>byPlate holds each plate at most once. Counterexample: a misread plate that enters two times would get two tickets and two spots.</details>

## 24. Principles and Where Else They Apply

| Principle | Holds when | Other notes |
|---|---|---|
| P1. Give each request the smallest resource that fits, before the nearest one | Larger resources also serve smaller requests, and the larger requests have fewer resources that fit them. | None yet |
| P2. Keep free resources in a priority queue keyed by the order in which you hand them out | The order is a fixed key of each resource, and resources come back in any order. | None yet |
| P3. One lock per aggregate: check everything, then apply | One change touches several parts of one aggregate, and the aggregate gets few writes per second. | [Splitwise](splitwise-expense-sharing-lld.md), [Movie ticket booking](movie-ticket-booking-lld.md), [Chat application](chat-application-lld.md) |
| P4. Round a duration up to whole billed units, then cap each period | The tariff charges for each started unit, and the cap belongs to a fixed period. | None yet |
| P5. Compute what is owed from the whole history, minus what was paid | The price of the history never decreases as it grows. | None yet |
| P6. Claim under the lock, call outside it, and record the result under it again | The claim stops every change that conflicts, until the result is recorded. | [Movie ticket booking](movie-ticket-booking-lld.md): the `Paying` claim. |
| P7. Free a resource when it is given back, not when it is paid for | The payment and the physical release happen at different times. | None yet |

## 25. Evidence

The lab is [labs/lld/parking-lot](../../labs/lld/parking-lot/). `go test -race ./...` passes all 20 tests.

| Claim | Test | Status |
|---|---|---|
| Best fit: a car takes a medium spot before a nearer large one, then the next size up, then no spot (Layer 1). | `TestNearestFitCases` | Passes |
| A motorcycle falls through the sizes in rank order (Layers 1 and 2). | `TestMotorcycleFallsThroughSizes` | Passes |
| A second `Release` of one spot does not put it in a heap twice (Layer 2). | `TestReleaseTwiceDoesNotDuplicate` | Passes |
| `Free` gives the counts per floor and size (Layer 2). | `TestFreeCounts` | Passes |
| 300 cars through many entrances share no spot among 120 that fit (Layer 3). | `TestEntrancesNeverShareASpot` | Passes |
| The same plate cannot enter two times, and an invalid vehicle is rejected (Layer 3). | `TestSamePlateTwice`, `TestInvalidVehicle` | Passes |
| A truck gets `ErrFull` while cars still enter (Layer 1). | `TestFullForTrucksOnly` | Passes |
| The tariff table: free minutes, started hours, daily cap (Layer 4). | `TestTariff`, `TestFreeMinutes` | Passes |
| A longer stay never costs less (Layer 4). | `TestTariffNeverDecreases` | Passes |
| The visit: enter 10:00, pay 12:50, leave 13:05 (Layer 5). | `TestVisit` | Passes |
| After the window, `Exit` asks for the rest (Layer 5). | `TestExitWindowExpires` | Passes |
| A late exit inside the paid hours owes nothing (Layer 5). | `TestLateExitInsidePaidHours` | Passes |
| A second payment waits on the claim, and the lot lock stays free during `Charge` (Layer 6). | `TestPayingBlocksSecondPaymentNotTheLot` | Passes |
| Concurrent payments of one ticket give one charge (Layer 6). | `TestOneChargePerDue` | Passes |
| A declined card restores the state, and a retry pays (Layer 6). | `TestDeclinedCardThenRetry` | Passes |
| `Exit` before payment returns `ErrDue`, and a second `Exit` returns `ErrClosed` (Layer 7). | `TestExitBeforePaying`, `TestTicketUsedTwice` | Passes |
| A lost ticket is found by plate (Layer 3). | `TestLostTicket` | Passes |
| The transfer-problem score shows that a reader learned the method. | None | Not checked |
