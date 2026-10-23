# Ride Hailing Service LLD

## 1. Interview Positioning

- Search: the city has 50,000 online drivers. How many does one search read?
- Stop rule: ring 1 already holds two drivers. Can the search stop?
- Rank: Ravi is 671 m away, across a river. Does Ravi get the first offer?
- Offer: Farid taps accept at 15.2 s, and the timer goroutine has not run. Who decides?
- Locks: two rides search at once, and both pick Farid. Who gets Farid?
- No driver: nobody is free now. When does the ride end?
- Cancel: Farid backs out on the way to the pickup. What happens to Asha's ride?
- Price: the surge goes from 1.3x to 2.0x during the trip. What does Asha pay?

**Staff signal:** The candidate states each guarantee with its assumptions, and shows the input on which the obvious design fails.

## 2. What Are We Designing?

> Design a ride hailing service for one city. A rider gets a quote for a car type, then requests a ride from a pickup to a drop. The service offers the ride to one nearby driver at a time, shortest drive time first, and each offer has a 15-second timer. The driver accepts, picks the rider up and drives to the drop. The service meters the trip from GPS pings, computes the fare from a rate card and the surge, takes the payment and sends notifications. A rider or a driver can cancel.

The design is the core of the service for one city, in one process. It leaves out ratings, pooled rides, scheduled rides and driver payouts. The maps service and the payment provider are ports. The distributed version is in [Ride Matching HLD](../system-design/10-problems/04-ride-matching.md).

![The components of the ride hailing service](assets/ride-hailing-lld/00-components.svg)

One example runs through the note. Asha asks for a Sedan. Five drivers are near the pickup:

![Asha asks for a Sedan](assets/ride-hailing-lld/01-running-example.svg)

| Action | What it does | Writes? |
|---|---|---|
| `Quote` | Price a trip with the current surge, and hold the price for 5 minutes. | Yes |
| `RequestRide` | Open a ride from a quote and start the search for a driver. | Yes |
| `GoOnline` / `GoOffline` | Put a driver into the search, or take the driver out. | Yes |
| `UpdateLocation` | Keep a driver's newest GPS ping. On a trip, add the distance to the meter. | Yes |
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
| How many drivers, and how many searches? | One city: up to 50,000 online drivers with a ping every 4 s, and 100 searches a second. Layers 1 and 2. |
| Is the best driver the nearest in a straight line? | No. The grid finds candidates by straight line; the maps service ranks them by drive time. Layer 3. |
| Offer to one driver at a time, or to many at once? | One at a time, 15 s each. A ride holds at most one open offer, and a driver holds at most one. Layer 4. |
| What happens when no driver accepts? | The round searches again every 5 s until a 2-minute deadline, then the ride ends as `NoDriverFound`. Layer 6. |
| Can a driver cancel after accept? | Yes. The ride goes back to `Matching` and skips that driver; after the no-show wait, it ends with a fee. Layer 7. |
| When does a rider cancel cost money? | After the free-cancel window, 2 minutes from assignment. Layer 7. |
| Is the price fixed at request time, or metered? | Metered distance and time, with the surge locked in the quote. Layer 8. |
| Can one rider have two open rides? | No. `Rider.Active` blocks a second request. |
| Do the apps retry requests? | Yes. The quote ID makes `RequestRide` idempotent, the offer and cancel calls are safe to repeat, and the ride ID is the payment key. |
| Does the service compute surge? | No. A surge job writes one multiplier per cell, and the service reads it through `SurgePolicy`. |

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

**Try it yourself:** sketch the classes and their operations, then read on.

## 6. Layer 1: Find Nearby Drivers

**Requirement:** Asha stands at the pickup. The search finds the free Sedans near her, out of 50,000 drivers, 100 times a second.

**First attempt: compute the distance to every online driver.**

```text
drivers    50,000 online in the city
searches   100 per second
work       5,000,000 distance checks per second
```

**Fails because:** the work grows with the drivers of the whole city, not with the drivers near the pickup. That breaks Offer to the best driver at the stated load.

**Invariant (safety):** each online driver is in exactly one cell of `GridIndex`, the cell of the last kept ping, with its car type and whether it is free.

**Smallest change:** a uniform grid. A point belongs to cell `(floor(x / size), floor(y / size))`. `cells` maps a cell to its drivers, and `where` maps a driver to its cell, so a move is one delete and one insert:

```go
func (g Grid) CellOf(p Point) Cell {
	return Cell{floorDiv(p.X, g.Size), floorDiv(p.Y, g.Size)}
}

func (x *GridIndex) Upsert(id DriverID, v VehicleType, at Point, available bool) {
	x.mu.Lock()
	defer x.mu.Unlock()
	c := x.grid.CellOf(at)
	if old, ok := x.where[id]; ok && old != c {
		x.drop(id, old)
	}
	if x.cells[c] == nil {
		x.cells[c] = make(map[DriverID]gridEntry)
	}
	x.cells[c][id] = gridEntry{at, v, available}
	x.where[id] = c
}
```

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

A quadtree or H3 fits better when density changes a lot across the city; here it is a new `DriverIndex`.

> [!IMPORTANT]
> **P1. Index by position, so that a search reads only the cells near the point.** Holds when searches are local and the index update is cheaper than a scan.

## 7. Layer 2: The Ring Stop Rule

**Requirement:** with k = 2, the search returns the two nearest free Sedans, Ravi and Farid, and reads as few cells as it can.

**First attempt: scan rings outward, and stop at the first ring after which k drivers are found.**

```text
k = 2, cell size 1000 m
ring 0   Ravi 671 m              1 found
ring 1   Meena 2062 m            2 found: stop
missed   Farid 1500 m, in ring 2
```

**Fails because:** a corner of ring r can be farther than the near edge of ring r+1, so the search returns Meena instead of Farid. That breaks Offer to the best driver.

**Invariant (safety):** `Nearby` returns the k nearest free drivers within `maxRing`, in distance order.

**Smallest change:** a cell in ring r+1 has r whole cells between it and the pickup cell, so every point in it is at least r × size meters away. After rings 0 to r, the search stops when the k-th nearest driver is at most r × size away:

![Ring search for k = 2 Sedans](assets/ride-hailing-lld/04-ring-search.svg)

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
			return found[:k] // the k nearest are final
		}
		// fewer than k so far, or ring r+1 can hold a nearer driver
	}
	return found[:min(k, len(found))] // the ring limit; can be fewer than k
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

The work is the cells up to the stop ring, `(2r + 1)²` of them, plus one distance check for each driver in them. `maxRing` caps the cost; past it the result can hold fewer than k drivers, and an empty result sends the round to `Waiting`.

### Your turn

k = 1, cell size 1000 m. After ring 0 the search has Ravi at 671 m. After ring 1 it still has Ravi. When does it stop?

<details><summary>Answer</summary>After ring 1. After ring 0 the bound is 0 m and 671 is more than 0, so it scans ring 1. After ring 1 the bound is 1000 m and 671 is at most 1000, so no unscanned cell can hold a nearer driver.</details>

> [!IMPORTANT]
> **P2. Stop a ring search only when the k-th result is within the distance that the unscanned rings cannot beat.** Holds when cells are squares of one size and the distance is a straight line.

## 8. Layer 3: Rank by Drive Time

**Requirement:** Farid gets the first offer. Farid is 4 minutes away by road, and Ravi is 9 minutes away across the river.

**First attempt: offer to the nearest driver in a straight line.**

```text
Ravi    671 m    across the river: 9 min over the bridge
Farid  1500 m    same side: 4 min
offer   Ravi first: Asha waits 9 min, or 15 s for nothing
```

**Fails because:** a straight line ignores rivers, one-way streets and traffic. That breaks Offer to the best driver.

**Invariant (safety):** the candidates go out in drive-time order, then by driver ID; when the maps service fails, by straight line at 8 m/s.

**Smallest change:** the strategy `Matcher`, with `NearestETA`. The straight line picks the K candidates, and the maps service ranks them. `Rank` asks for `K + len(skip)` drivers, so skipped drivers do not take places in the top K:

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
	// straight-line order is not drive-time order
	sort.Slice(out, func(i, j int) bool {
		if out[i].ETA != out[j].ETA {
			return out[i].ETA < out[j].ETA
		}
		return out[i].Driver < out[j].Driver
	})
	return out
}
```

The lab compares `Nearby` with a sort of every driver on 300 random cities with negative coordinates.

> [!IMPORTANT]
> **P3. Find candidates with a cheap measure, and rank them with the true cost.** Holds when the cheap measure keeps the best answers in the candidate set, and the true cost is too slow for every item.

## 9. Layer 4: An Offer With a Deadline

**Requirement:** Farid does not answer in 15 s: Farid is free again and Meena gets the offer. Farid taps accept at 15.2 s: `ErrOfferGone`.

**First attempt: the offer timer alone closes the offer.**

```text
0.0 s    offer to Farid; AfterFunc(15 s)
15.0 s   the timer is due; its goroutine has not run yet
15.2 s   AcceptOffer: the offer is still open: Farid assigned
15.3 s   the timer runs and closes nothing
```

**Fails because:** the Go runtime can run a timer callback late, so the length of the offer depends on the scheduler. That breaks Reject a late accept.

**Invariant (safety):** an accept at or after `ExpiresAt` fails, whatever the timer does, and a stale timer changes nothing.

**Smallest change:** the `Offer` stores `ExpiresAt`, and `AcceptOffer` compares the clock with it. The timer carries the offer ID and only cleans up; it does nothing when the ride's open offer has a different ID:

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

![Accept and offer timer on one lock](assets/ride-hailing-lld/05-accept-timer-race.svg)

The lock orders the accept and the timer. In case A, the accept at 14.9 s wins, and the timer finds no open offer. In case B, the timer is late, but the accept at 15.2 s is past `ExpiresAt` and gets `ErrOfferGone`.

A decline, a timeout and `GoOffline` all close the offer through `releaseOffer`, which adds the driver to the ride's skipped set. A stop of the timer on accept adds nothing: `Timer.Stop` returns false when the callback has already started.

### Your turn

Farid accepts at 6.2 s. The timer for that offer fires at 15.0 s. What does `expire` do?

<details><summary>Answer</summary>Nothing. The ride has no open offer, or an offer with a different ID, so expire returns at once.</details>

> [!IMPORTANT]
> **P4. Store a reservation's deadline as data, and let the timer only clean up.** Holds when timers can run late or after the reservation closed, and the accept path can read the clock.

## 10. Layer 5: No Driver Holds Two Rides

**Requirement:** two rides search at the same time, and both rank Farid first. Farid gets one offer; the other ride takes its next candidate.

**First attempt: rank without the lock, then offer to the first driver of the rank.**

```text
ride-1   Rank: farid, meena
ride-2   Rank: farid, ravi
ride-1   offer to farid
ride-2   offer to farid: Farid holds two offers
```

**Fails because:** the rank reads a copy that is stale when it returns, which breaks One driver for each ride. A rank under the lock is correct, but each search makes up to K maps calls of 50 to 200 ms with the lock held.

**Invariant (safety):** a driver is `Offered` or `OnRide` for at most one ride, and that ride points back at the driver.

**Smallest change:** `dispatch` reads the ride under the lock, ranks without it, then reserves under the lock again. The reserve step checks `Available` and the skipped set for each candidate. `locked` runs a function under the one lock, then the effects that it added, such as a push or a search:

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

> [!IMPORTANT]
> **P5. Rank on a copy without the lock, and check again under the lock before you reserve.** Holds when the rank is slow, and the reserve step can read the current state cheaply.

## 11. Layer 6: The Match Deadline

**Requirement:** nobody accepts for 2 minutes: the ride ends as `NoDriverFound`. A driver who comes online at 50 s gets the offer.

**First attempt: end the ride when a search finds no free driver.**

```text
0 s     offer to Farid
15 s    timeout; offer to Meena
22 s    decline; offer to Ravi
37 s    timeout; Rank: nobody: NoDriverFound
50 s    Karan comes online, 600 m away
```

**Fails because:** a search finds the drivers of one moment, and drivers come free all the time, which breaks No driver. A ride that searches with no limit fails the other way: Asha waits for ever.

**Invariant (liveness, while timers run):** a ride in `Matching` gets an offer, or ends as `NoDriverFound` at the first search after its deadline.

**Smallest change:** a round with one time budget, `deadline`, and no limit on the number of offers. When nobody is free, `dispatch` starts a 5 s retry timer, and `retry` clears `retryScheduled` and calls `dispatch` again. The reserve step in `dispatch` (Layer 5) checks the deadline first.

The skipped set grows with each closed offer. After 37 s, retries run at 42 s, 47 s and so on; Karan gets the offer at the 52 s retry. Without Karan, the retry at 122 s finds the deadline passed and ends the ride.

> [!IMPORTANT]
> **P6. Give a retry loop a time budget, not a count.** Holds when new candidates arrive over time, and the user cares how long the wait is.

## 12. Layer 7: Cancels

**Requirement:** Farid cancels on the way to the pickup: the ride searches again and skips Farid. Asha cancels 3 minutes after assignment: she pays ₹50. A driver who waits 5 minutes at the pickup can cancel with a fee.

**First attempt: any driver cancel ends the ride.**

```text
0:00    Farid assigned; quote at 1.3x
1:30    Farid cancels: ride Cancelled
1:31    Asha requests again: a new quote at 2.0x
```

**Fails because:** the rider must request again and gets a new quote, perhaps at a higher surge, for a cancel that was not hers. That breaks Driver cancel.

**Invariant (safety):** a driver cancel before the no-show wait returns the ride to `Matching`, skips that driver and restarts the deadline; every end state frees the driver and the rider.

**Smallest change:** `CancelByDriver` holds the two guarded rows for `Arrived`. `free` sets the driver `Available` and puts it back in the index; `close` frees the driver and clears `Rider.Active`; `bill` records the amount due and adds the charge as an effect:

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

The deadline restarts at the cancel. If it did not, a driver who backs out at 110 s would leave Asha 10 s for the whole new search. `CancelByRider` charges the cancel fee only after the 2-minute free-cancel window. `Arrive` checks that the driver is within 200 m of the pickup, so the no-show wait cannot start early.

> [!IMPORTANT]
> **P7. When the provider fails, return the request to the search; when the requester fails, end it with a fee.** Holds when the party who fails can be named, and a new search keeps the old terms.

## 13. Layer 8: The Fare

**Requirement:** Asha's quote is ₹277 at 1.3x surge. The surge rises to 2.0x after `StartTrip`; the fare stays ₹277 for 8.2 km and 24 min.

**First attempt: price the trip with the surge at the end of the trip.**

```text
Quote      1.3x: ₹277
StartTrip  surge table: 2.0x
EndTrip    price at 2.0x: ₹426
```

**Fails because:** the rider pays a multiplier that the app never showed. That breaks Run and price the trip.

**Invariant (safety):** the fare uses the car type and surge from the quote, in integer paise, rounded one time to the rupee.

**Smallest change:** the ride copies the quote. The quote and `EndTrip` use the same `Price` method: the quote prices the maps route, and `EndTrip` prices the meter and the real duration, both at `Quote.SurgeBP`:

```text
distance = PerKm  × meters  / 1000        paise, rounded down
time     = PerMin × seconds / 60          paise, rounded down
total    = (Base + distance + time) × SurgeBP / 10000
           to the nearest rupee, at least Minimum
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

The surge and the round to the rupee happen in one integer division. Two steps, first to the paise and then to the rupee, can round a value up two times. `int64` holds the product: a 1000 km trip at 5x surge is about 10¹³.

> [!CAUTION]
> Do not use `float64` for fares. `0.1 + 0.2 != 0.3` in binary floating point, and the receipt lines would not add up to the total.

> [!IMPORTANT]
> **P8. Copy the price terms that the user saw into the order, and meter only the quantities.** Holds when the rate can change during the service, and the user agreed to a rate, not a total.

## 14. How We Derive the Entities

**Nouns:** grid, rider, quote, car type, ride, pickup, drop, driver index, matcher, route estimator, offer, clock, driver, trip, ping, fare, pricer, rate card, surge policy, payment gateway, notifier, cancel; from the requirements: ride service, grid index, nearest ETA, route, rates, surge table, real clock, fake clock, point, cell, spot, candidate, event, ride view, config.

| Noun | Becomes | Reason |
|---|---|---|
| Ride | Entity → `Ride` | Has an ID and a lifecycle from request to an end state. It owns the open offer and the meter. |
| Driver | Entity → `Driver` | Has an identity, a position and a dispatch status that changes over time. |
| Rider | Entity → `Rider` | Has an identity and at most one open ride. The ride holds the trip data, so `Rider` stays small. |
| Ride service | Entity → `RideService` | From "the service offers the ride to one driver at a time": the rides, the drivers and the riders of one city change together. The one entry point owns them under one lock and runs both state machines. |
| Offer | Value Object → `Offer` | Never changes. A new offer replaces the old one, and the ID lets a late answer or a stale timer see that its offer is closed. |
| Quote | Value Object → `Quote` | Immutable price terms. The ride keeps a copy, so a later surge change cannot change the ride. |
| Matcher | Interface → `Matcher` | From "shortest drive time first": a strategy that ranks the candidates for a pickup. The rule that picks a driver will change, so it sits behind an interface. |
| Nearest ETA | Implementation → `NearestETA` | Implements `Matcher`: the K nearest drivers by straight line, then sorted by drive time. |
| Candidate | Value Object → `Candidate` | One driver with the drive time to the pickup. `Matcher` returns them best first. |
| Driver index | Interface → `DriverIndex` | From "one nearby driver at a time": a port that finds free drivers of a car type near a point. Its data comes from pings and status changes, so it is a derived read model. |
| Grid index | Implementation → `GridIndex` | Implements `DriverIndex` over a map of cells, with a ring search. |
| Spot | Value Object → `Spot` | One driver from the index, with the straight-line distance. |
| Route estimator | Interface → `RouteEstimator` | From "shortest drive time first": a port to the maps service. Tests replace it with a fake. |
| Route | Value Object → `Route` | A road distance and a drive time from the maps service. |
| Ping | Event → `Ping` | From "GPS pings": an immutable record from the driver app. The service keeps only the newest ping for each driver. |
| Fare | Value Object → `Fare` | Base, distance, time, surge and total in paise. Immutable once computed. |
| Pricer | Interface → `Pricer` | From "computes the fare from a rate card and the surge": a strategy. Per-city prices, airport flat fares and upfront prices are new types. |
| Rate card | Implementation → `RateCard` | Implements `Pricer` with one `Rates` entry for each car type. |
| Rates | Value Object → `Rates` | The prices for one car type: base, per km, per minute, the minimum and the cancel fee. |
| Surge policy | Interface → `SurgePolicy` | From "the surge": a port. A surge job writes the multipliers; the service only reads them. |
| Surge table | Implementation → `SurgeTable` | Implements `SurgePolicy` with one multiplier for each cell. |
| Clock | Interface → `Clock` | From "a 15-second timer": a port that gives the time and runs timers. |
| Real clock | Implementation → `RealClock` | Implements `Clock` with `time.Now` and `time.AfterFunc`. |
| Fake clock | Implementation → `FakeClock` | Implements `Clock` for tests. Time moves only on `Advance` or `Jump`, and due timers run in time order. |
| Payment gateway | Interface → `PaymentGateway` | From "takes the payment": a port. The provider moves the money; the ride keeps only `Charge` and `Payment`. |
| Notifier | Interface → `Notifier` | From "sends notifications": a port for pushes to the apps, called after the lock is released. |
| Event | Event → `Event` | One thing that happened to a ride, such as an offer or an accept, sent as one message to one app. |
| Ride view | Derived → `RideView` | A read-only copy of a ride, built on each read. |
| Config | Value Object → `Config` | The timers and limits, fixed at start. |
| Grid | Value Object → `Grid` | From "one city": the service runs one city, so the city is only its grid of cells. No `City` type. |
| Cell | Value Object → `Cell` | One grid square. `GridIndex` and `SurgeTable` key their maps by it. |
| Point | Value Object → `Point` | A position in meters on the city grid. |
| Car type | Attribute → `Quote.Vehicle` | An enum on the quote and on `Driver.Vehicle`. The search filters on it. |
| Pickup | Attribute → `Quote.Pickup` | A `Point` inside the quote. |
| Drop | Attribute → `Quote.Drop` | A `Point` inside the quote. |
| Trip | Attribute → `Ride.State` | The part of the ride in the state `OnTrip`, from `StartTrip` to `EndTrip`. The meter runs only then. |
| Cancel | Attribute → `Ride.State` | A cancel is a transition to `Cancelled` or back to `Matching`. The state and the charge record it. |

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

## 15. Core Types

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

// GridIndex holds the last position of every online driver, by cell.
// RideService may hold its own lock when it calls GridIndex. GridIndex never
// calls RideService, so the two locks cannot deadlock.
type GridIndex struct {
	mu      sync.RWMutex
	grid    Grid
	maxRing int
	cells   map[Cell]map[DriverID]gridEntry
	where   map[DriverID]Cell
}

// NearestETA ranks drivers by drive time to the pickup. The index finds the K
// nearest drivers by straight line; the maps service gives each drive time.
type NearestETA struct {
	Index  DriverIndex
	Routes RouteEstimator
	K      int     // drivers to send to the maps service
	Speed  float64 // meters per second; used when the maps service fails
}

// RateCard prices a route for each vehicle type.
type RateCard map[VehicleType]Rates

// SurgeTable holds one multiplier for each cell. A pricing job writes it about
// once a minute; RideService only reads it.
type SurgeTable struct {
	mu   sync.RWMutex
	grid Grid
	bp   map[Cell]int64
}

type RealClock struct{}

// FakeClock moves only when a test calls Advance or Jump. Advance runs due
// timers in time order, on the caller's goroutine, with no lock held.
type FakeClock struct {
	mu     sync.Mutex
	now    time.Time
	seq    int
	timers []fakeTimer
}
```

## 16. Entity and Communication Diagram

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

## 17. Design Patterns Used

| Pattern | Where | Why it fits |
|---|---|---|
| Strategy | `Matcher`: `NearestETA` | The rule that picks a driver will change. Dispatch calls `Rank`, then checks each result under the lock (Layer 3). |
| Strategy | `Pricer`: `RateCard` | City prices, airport flat fares and upfront prices are new types (Layer 8). |
| Adapter | `RouteEstimator`, `PaymentGateway`, `Notifier`, `Clock`, `SurgePolicy` | Each slow or external system is behind one interface. Tests use fakes, and `FakeClock` makes every timer test exact. |
| Optimistic concurrency | `RideService.dispatch`, `Matcher` | The search reads a copy without the lock; the reserve step checks `Available` again under it (Layer 5). |

### SOLID in This Design

**Single Responsibility:** `GridIndex` changes when the spatial structure changes; `NearestETA` when the rank rule changes; `RateCard` when prices change; `RideService` when the ride or offer rules change.

**Open/Closed:** a rule that prefers drivers with fewer trips today is a new `Matcher` type. An H3 index is a new `DriverIndex` type. An airport flat fare is a new `Pricer` type. `RideService` does not change for any of them.

**Liskov Substitution:** every `Matcher` returns only drivers of the requested car type, best first, and never reserves one. Every `DriverIndex.Nearby` returns at most k drivers, nearest first. Every `Pricer` returns a whole-rupee total that is at least the minimum.

**Interface Segregation:** `DriverIndex` has a write side (`Upsert`, `Remove`) for `RideService` and a read side (`Nearby`) for `NearestETA`. If the surge job needs a count of free drivers per cell, split it into `DriverWriter` and `DriverFinder`.

**Dependency Inversion:** `NewRideService` gets every port in a `Deps` struct. No method calls `time.Now` or `time.AfterFunc`; all time comes through `Clock`, so the tests can put an accept 1 ms after a deadline.

## 18. External Inputs

| Signal | Becomes |
|---|---|
| GPS fix from the driver app, every 4 s | `Ping` → `UpdateLocation` |
| Driver taps "go online" or "go offline" | `GoOnline(id, at)` / `GoOffline(id)` |
| Driver taps accept or decline on a pushed offer | `AcceptOffer` / `DeclineOffer` with the `OfferID` from the push |
| Rider confirms the price | `RequestRide(quoteID)` |
| No ping from an `Available` driver for 60 s | `SweepStale` sets the driver `Offline` |
| A timer goroutine runs | `expire(rideID, offerID)` or `retry(rideID)` |

Pings come over a mobile network, so they can arrive late, two times, or out of order. `UpdateLocation` keeps a ping only if its `SentAt` is after the last kept ping from that device, so a wrong phone clock does not matter. On a trip, each kept ping adds the straight line from the last position to the meter.

A phone with no battery sends nothing. `SweepStale` runs from a ticker and takes `Available` drivers with no ping for `StaleAfter` out of the index. `FakeClock` moves only on `Advance`; `Jump` moves the time and runs no timer, which models a late timer goroutine.

## 19. State Machine: Ride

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

## 20. Sub-Component Lifecycle: Dispatch Round

![Sub-component lifecycle: Dispatch round](assets/ride-hailing-lld/03-dispatch-round.svg)

The round has no state field of its own; the ride's fields store it.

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

## 21. Notification Flow

![Ride-2, from request to payment](assets/ride-hailing-lld/06-request-to-payment.svg)

Every call to `Notifier` and `PaymentGateway` is an effect, so it runs after the unlock (steps 8, 11 and 13). A failed push changes nothing; the app reads the ride state when it reconnects. A failed charge in step 13 leaves the ride `Due`. The ride ID is the idempotency key, so a ride has one charge.

`RetryPayments` runs from a ticker and calls `charge` for each ride that is still `Due`. Two calls for one ride can overlap, for example the first charge and a retry. Both send the key `ride-2`, and the provider charges it once.

## 22. Concurrency Model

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

One lock for each city carries the load. Assume 12,500 pings and about 100 ride events per second, at about 2 µs each: about 25 ms of lock time each second, so the lock is busy about 2.5% of the time. The maps calls and the provider calls never hold it.

## 23. Key Design Decisions and Rejected Alternatives

### One lock for each city

**Chosen:** one mutex guards every ride, driver and rider in the city; slow work runs as effects after the unlock.

**Rejected: a lock for each ride and each driver.** `AcceptOffer` locks the ride, then the driver; `GoOffline` starts from the driver. The two can deadlock, and the guards need both locks together.

**Rejected: one goroutine for each city that reads commands from a channel.** Equally correct, but each read, timer and reply becomes a message type, and one slow handler stops every ride in the city.

The layers cover the other decisions: the grid (Layer 1), the stop rule (Layer 2), drive time (Layer 3), the deadline as a field (Layer 4), the reserve check (Layer 5), the time budget (Layer 6), the driver cancel (Layer 7), and the surge in the quote (Layer 8).

### One offer at a time

**Chosen:** one open offer for each ride, to the candidate with the shortest drive time, for 15 s.

**Rejected: offer to all candidates at once.** If the broadcast reserves all of them, other riders lose drivers for nothing. If it reserves none, one driver can accept two rides, and the fastest tap wins whatever the drive time.

## 24. Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| Rider cancels while the driver taps accept | Cancel first: the accept gets `ErrOfferGone`. Accept first: the ride is `Assigned`, then the cancel frees the driver with no fee inside 2 minutes. |
| The driver app retries an accept after a lost response | `r.Driver == id`, so `AcceptOffer` returns `nil` and changes nothing. |
| The rider app sends `RequestRide` two times | The quote ID maps to the same ride. One ride, one search, one offer. |
| A rider asks for a second ride while one is open | `ErrActiveRide`. |
| A quote older than 5 minutes | `ErrQuoteExpired`. The app asks for a new quote at the current surge. |
| A driver goes offline with an open offer | It counts as a decline. The driver is skipped and the ride searches again. |
| A driver tries to go offline during a ride | `ErrBusy`. The driver must end or cancel the ride first. |
| A driver's phone dies while `Available` | `SweepStale` sets the driver `Offline` after 60 s with no ping, so no ride goes to a silent phone. |
| GPS pings arrive out of order | `UpdateLocation` drops a ping whose `SentAt` is not after the last kept one. The meter adds only kept pings. |
| A driver taps Arrive 1.5 km from the pickup | `ErrTooFar`. The no-show wait does not start. |
| The payment provider times out | The ride stays `Due`. `RetryPayments` sends the same key, and the provider charges once. |
| The maps service is down | `NearestETA` uses straight line ÷ 8 m/s. `Quote` returns the error, because no price is possible without a route. |

## 25. Extension Points

| Extension | What changes |
|---|---|
| Fairness between drivers | A new `Matcher` that adds a score for drivers with fewer trips today. `RideService` does not change. |
| Airport flat fares | A new `Pricer` that checks the pickup and drop cells. |
| Ratings | A `Rate` method, legal only in `Completed`, that adds stars to `Driver` and `Rider`. The state machines do not change. |
| Pickup PIN | A guard on `StartTrip`, `[PIN matches]`, and a `PIN` field on `Ride`. |
| H3 or a quadtree for dense centers | A new `DriverIndex`. `NearestETA` and `RideService` do not change. |
| Several cities | One `RideService` for each city, and a router that picks it by pickup. |
| Durable state | Each `locked` block becomes a database transaction, and each effect becomes an outbox row. See the HLD note. |

## 26. Staff-Level Summary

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

1. **One ride for each driver.** A driver is `Offered` or `OnRide` for at most one ride, and that ride points back at the driver. Safety.
2. **One driver for each ride.** A ride has at most one open offer or one assigned driver, never both. Safety.
3. **The deadline decides.** An accept at or after `ExpiresAt` fails, whatever the timer does. A stale timer changes nothing. Safety.
4. **Nearest first.** `Nearby` returns the k nearest free drivers within `maxRing`. Safety.
5. **No slow call under the lock.** Maps, push and payment calls run after the unlock. Safety.
6. **Locked price terms.** The fare uses the car type and surge from the quote, in integer paise, rounded one time to the rupee. Safety.
7. **Once only.** A retried request, accept, cancel or charge changes the state at most one time. The ride ID is the payment key. Safety.
8. **Skipped stays skipped.** A driver who declined, timed out or backed out never gets the same ride again. Safety.
9. **A round ends.** A ride in `Matching` gets an offer or ends as `NoDriverFound` after its deadline. Liveness, while timers run.

### Sources

- [Ride Matching HLD](../system-design/10-problems/04-ride-matching.md): the distributed version, with sharded location data, batch assignment and the offer store.
- [H3: Uber's hexagonal hierarchical spatial index](https://www.uber.com/blog/h3/): the index that replaces a uniform grid at city scale.
- [Go `time.Timer.Stop`](https://pkg.go.dev/time#Timer.Stop): why a stopped timer can still run its callback.

## 27. Practice

### Change One Requirement

For each change, name the first decision and the smallest change. Then open the answers.

1. Two riders who go the same way can share one car.
2. The fare is fixed at the quote, unless the trip is 20% longer than the route.
3. The service batches rides for 2 s and assigns them together to cut total pickup time.
4. The city center has 20 times the driver density of the edges.

<details><summary>Answers</summary>1. The first decision is the One ride for each driver invariant: Driver.Ride becomes a list with a seat count, and Matcher scores detours; this is a new design. 2. A new Pricer that returns the quote's estimate unless the meter passes 1.2 times the route; EndTrip does not change. 3. A BatchDispatcher collects rides in Searching and solves one assignment problem, then reserves each pair through the same offer method under the lock, so One ride for each driver still holds. 4. A new DriverIndex such as a quadtree or H3, so a dense cell does not hold thousands of drivers; NearestETA and RideService do not change.</details>

### Transfer Problem

Give this to someone who has not read this page, or do it yourself in 25 minutes on a blank page.

> Design the dispatch of a city ambulance service. A call comes in with a location and a priority. The service offers the call to one free ambulance at a time, shortest drive time first; a crew must confirm within 20 s. A high-priority call with no confirmed crew after 3 minutes goes to the supervisor. Crews send GPS every 5 s, and some areas lie across a river with two bridges.

Write the operations, the owner of each piece of state, the invariants, the method signatures, and one trace of an input on which an obvious design fails.

<details><summary>Answer key: one point each</summary>1. A spatial index reads only the cells near the call. 2. The ring search stops only when the k-th result is within the bound that the unscanned rings cannot beat. 3. The candidates are ranked by drive time, not straight line. 4. Each offer stores its deadline, and a late confirm fails. 5. The rank runs without the lock, and the reserve step checks the crew again under it. 6. The round has a time budget, and the end sends the call to the supervisor. 7. A crew that cancels sends the call back to the search and is skipped. Where a rule of this note does not apply as it is: a high-priority call can take an ambulance that is already on a low-priority call, so one ride for each driver becomes a preemption rule, and the skipped set must not exclude the only crew in range for ever. A score is a diagnostic. It does not prove that the reader learned the method.</details>

### Rebuild Check

Two days after you read this page, take a blank page and 30 minutes, with no notes. Design the service again: the types, `GridIndex.Nearby`, `NearestETA.Rank`, `dispatch`, `offer`, `expire`, `AcceptOffer`, `CancelByDriver` and `RateCard.Price`. Then check the result against each invariant of the Staff-Level Summary, and against your sketch from Try it yourself. Each invariant that your design breaks names the layer to read again.

### Recall Cards

<details><summary>P1. How many drivers does one search read?</summary>Only the drivers in the cells near the pickup. Counterexample: a scan of 50,000 drivers costs 5 million checks a second.</details>

<details><summary>P2. Ring 1 already holds two drivers. Can the search stop?</summary>Only if the second is within 1 × size. Counterexample: Meena at 2062 m, while Farid at 1500 m is in ring 2.</details>

<details><summary>P3. Does the nearest driver get the first offer?</summary>No: the maps drive time ranks the K nearest. Counterexample: Ravi is 671 m away and 9 min by road.</details>

<details><summary>P4. Farid accepts at 15.2 s before the timer runs. Who decides?</summary>ExpiresAt: the accept fails. Counterexample: a timer that alone closes the offer lets the accept through.</details>

<details><summary>P5. Two rides both rank Farid first. Who gets Farid?</summary>The first reserve under the lock. Counterexample: an offer with no check gives Farid two offers.</details>

<details><summary>P6. Nobody is free now. When does the ride end?</summary>At the first search after the 2-minute deadline. Counterexample: an end at the first empty search misses a driver at 50 s.</details>

<details><summary>P7. Farid backs out on the way. What happens?</summary>The ride returns to Matching, skips Farid and restarts the deadline. Counterexample: an end to the ride forces a new quote.</details>

<details><summary>P8. The surge rises during the trip. What does Asha pay?</summary>The quote's surge on the metered trip. Counterexample: the end-of-trip surge charges ₹426.</details>

<details><summary>Invariant: One ride for each driver</summary>A held driver and its ride point at each other. Counterexample: a stale rank used with no check.</details>

<details><summary>Invariant: One driver for each ride</summary>One open offer or one driver, never both. Counterexample: a broadcast to three drivers.</details>

<details><summary>Invariant: The deadline decides</summary>The accept compares the clock with ExpiresAt. Counterexample: a late timer goroutine.</details>

<details><summary>Invariant: Nearest first</summary>The ring stop rule with the r × size bound. Counterexample: a stop at the first ring with k drivers.</details>

<details><summary>Invariant: No slow call under the lock</summary>Maps and payment run after unlock. Counterexample: a search under the lock holds it for 200 ms.</details>

<details><summary>Invariant: Locked price terms</summary>The quote's surge, integer paise, one round to the rupee. Counterexample: float64 receipt lines that do not add up.</details>

<details><summary>Invariant: Once only</summary>The quote ID and the ride ID are keys. Counterexample: a retried request opens a second ride.</details>

<details><summary>Invariant: Skipped stays skipped</summary>The ride's skipped set. Counterexample: Farid is still the nearest and gets the ride he declined.</details>

<details><summary>Invariant: A round ends</summary>The deadline ends a round with no driver. Counterexample: a search with no limit and Asha waits for ever.</details>

## 28. Principles and Where Else They Apply

| Principle | Holds when | Other notes |
|---|---|---|
| P1. Index by position, so that a search reads only the cells near the point | Searches are local, and the index update is cheaper than a scan. | None yet |
| P2. Stop a ring search only when the k-th result is within the bound of the unscanned rings | Cells are squares of one size, and the distance is a straight line. | None yet |
| P3. Find candidates with a cheap measure, and rank them with the true cost | The cheap measure keeps the best answers in the candidate set. | [Food delivery](food-delivery-lld.md) |
| P4. Store a reservation's deadline as data, and let the timer only clean up | Timers can run late or after the reservation closed. | [Movie ticket booking](movie-ticket-booking-lld.md) |
| P5. Rank on a copy without the lock, and check again under the lock before you reserve | The rank is slow, and the reserve step can read the current state cheaply. | [Food delivery](food-delivery-lld.md) |
| P6. Give a retry loop a time budget, not a count | New candidates arrive over time, and the user cares how long the wait is. | [Food delivery](food-delivery-lld.md) |
| P7. When the provider fails, return the request to the search | The party who fails can be named, and a new search keeps the old terms. | None yet |
| P8. Copy the price terms that the user saw into the order, and meter only the quantities | The rate can change during the service. | [Food delivery](food-delivery-lld.md) |

## 29. Evidence

The lab is [labs/lld/ride-hailing](../../labs/lld/ride-hailing/). `go test -race ./...` passes all 23 tests.

| Claim | Test | Status |
|---|---|---|
| `CellOf` rounds down for negative coordinates (Layer 1). | `TestCellOfNegative` | Passes |
| The ring search returns the k nearest and stops at the ring limit (Layer 2). | `TestNearbyCases` | Passes |
| `Nearby` matches a sort of every driver on 300 random cities (Layer 2). | `TestNearbyMatchesBruteForce` | Passes |
| The rank follows drive time, skips drivers and falls back to a straight line (Layer 3). | `TestRankByDriveTime` | Passes |
| An offer timeout and a decline move on to the next driver (Layer 4). | `TestOfferTimeoutMovesOn`, `TestDeclineMovesOn` | Passes |
| An accept after the deadline fails before the timer runs (Layer 4). | `TestAcceptAfterDeadlineBeforeTimer` | Passes |
| Accept, rider cancel and the timer for one offer: one result (Layer 4). | `TestAcceptCancelTimerRace` | Passes |
| No driver holds two rides under random concurrent calls (Layer 5). | `TestNoDoubleBooking` | Passes |
| A ride with no driver ends as `NoDriverFound` at the deadline (Layer 6). | `TestNoDriverFound` | Passes |
| A rider cancel while offered frees the driver; a late cancel pays the fee (Layer 7). | `TestRiderCancelWhileOffered`, `TestRiderCancelFee` | Passes |
| A driver who backs out is skipped and the deadline restarts; a no-show ends with a fee (Layer 7). | `TestDriverBacksOut`, `TestNoShow` | Passes |
| Arrive far from the pickup is rejected (Layer 7). | `TestArriveTooFar` | Passes |
| The fare and the surge table (Layer 8). | `TestFare`, `TestSurgeTable` | Passes |
| Out-of-order pings are dropped, and the meter adds kept pings (Layer 8). | `TestPingOrderAndMeter` | Passes |
| The happy path from request to payment. | `TestHappyPath` | Passes |
| A request is idempotent, and a rider has one open ride. | `TestRequestIdempotentAndOneOpenRide` | Passes |
| A failed charge is retried with the same key and charged once. | `TestPaymentRetryChargesOnce` | Passes |
| `GoOffline` and `SweepStale` take drivers out of the search. | `TestGoOffline`, `TestSweepStale` | Passes |
| The lock is busy about 2.5% of the time at the stated load. | None | Not checked |
| The transfer-problem score shows that a reader learned the method. | None | Not checked |
