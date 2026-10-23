# Food Delivery LLD

## 1. Interview Positioning

- Prices: Spice Route raises a price after Asha pays. What does the refund use?
- Retry: the app sends `Checkout` two times. How many charges?
- Tracks: the food cooks while a courier drives. Is that one state or two?
- Courier: Ravi is 3 minutes away and the food needs 15. Does Ravi get the order?
- Locks: two orders rank at once, and both pick Ravi. Who gets Ravi?
- Decline: Meena declines. Why does the order not go back to Meena?
- Refund: the restaurant rejects a cooked order. What does Asha get back?
- Timeouts: the restaurant never answers. What ends the order?

**Staff signal:** The candidate states each guarantee with its assumptions, and shows the input on which the obvious design fails.

## 2. What Are We Designing?

> Design the order flow of a food delivery service. A customer adds menu items from one restaurant to a cart and checks out. The service copies the prices into order lines, takes the payment and sends the order to the restaurant. The restaurant accepts with a prep time, or rejects. The service assigns a free courier who can pick the food up soonest, and the courier can decline before pickup. The courier picks the food up and delivers it. The customer, the restaurant or the service can cancel, and a refund policy decides the refund. The service sends a notification to each party.

The design is the order flow for one city, in one process. It leaves out search, ratings, coupons, scheduled orders, payouts, and two orders on one courier. The maps service, the payment provider and the push sender are ports. [Ride Hailing LLD](ride-hailing-lld.md) covers a grid search for nearby drivers, and offers with timers.

![The components of the food delivery service](assets/food-delivery-lld/00-components.svg)

One example runs through the note. Asha orders from Spice Route, and three couriers are free:

![Order-1: Asha orders from Spice Route](assets/food-delivery-lld/01-running-example.svg)

| Action | What it does | Writes? |
|---|---|---|
| `AddToCart` / `ClearCart` | Change the cart. The service refuses an item from a second restaurant. | Yes |
| `Checkout` | Copy the prices into an order, charge the customer and send the order to the restaurant. | Yes |
| `SetItem` / `SetOpen` | Change the price or availability of a menu item, or open and close the restaurant. | Yes |
| `Accept` / `Reject` | Start the kitchen track with a prep time, or cancel the order with a full refund. | Yes |
| `MarkReady` | Record that the food waits at the counter. | Yes |
| `GoOnline` / `GoOffline` / `UpdateLocation` | Put a courier into the search, take the courier out, or move the courier. | Yes |
| `Decline` | Give an assigned order back before pickup. | Yes |
| `PickUp` / `Deliver` | Move the food from the counter to the customer. | Yes |
| `CancelByCustomer` | End the order before pickup. The refund policy sets the refund. | Yes |
| `Sweep` | From a ticker: cancel late orders, search again for couriers and retry refunds. | Yes |
| `Order` | Return a copy of the order's state, lines, bill, courier and refund. | No |

## 3. Glossary

| Term | Meaning in this design |
|---|---|
| Paise | The unit of `Money`. ₹1 is 100 paise, so every amount is an integer. |
| Cart | Item IDs and quantities from one restaurant. It holds no prices. |
| Checkout | The call that turns a cart into an order and takes the payment. |
| Checkout key | A key that the app makes for each checkout and sends again on a retry. |
| Order line | A copy of the name and price of one menu item at checkout. It never changes. |
| Bill | The item total, the delivery fee and the total of one order, in paise. |
| Prep time | The cook time that the restaurant gives when it accepts. |
| Ready time | `Order.ReadyAt`: the accept time plus the prep time, then the real time at `MarkReady`. |
| Kitchen track | The states `Placed`, `Preparing` and `Ready`, which the restaurant moves. |
| Courier track | The `Order.Courier` field, which dispatch sets and `Decline` clears. |
| Free courier | A courier in `Available`, within 5 km of the restaurant, that the order did not skip. |
| Pickup time | The later of the courier's arrival at the restaurant and the ready time. |
| Wait | The time that a courier stands at the counter: pickup time minus arrival. |
| Skipped courier | A courier who declined an order. That order never goes to that courier again. |
| Dispatch | One courier search: copy the free couriers, rank them without the lock, reserve one under it. |
| Sweep | A call from a ticker that cancels late orders, runs dispatch again and retries refunds. |
| Party | Who cancels an order: the customer, the restaurant or the system. |
| Refund policy | The rule that gives the refund for the state at cancel time and the party. |
| Effect | A call that the service makes after it releases the lock: a push, a dispatch, a charge or a refund. |

## 4. Clarifying Questions

| Question | What it changes |
|---|---|
| Which price applies when the menu changes? | The price at checkout. The cart holds no prices, and checkout copies them into `OrderLine`. Layer 1. |
| Can one cart hold items from two restaurants? | No. A second restaurant returns `ErrOtherRestaurant`. Layer 1. |
| When does the customer pay? | At checkout, before the restaurant sees the order. This adds `Pending`. Layer 2. |
| Do the apps retry calls? | Yes. The checkout key makes `Checkout` safe to repeat. The other calls return `nil` on a repeat. Layer 2. |
| Must the restaurant accept each order? | Yes, within 5 minutes, with a prep time. This adds `Placed` and `Order.ReadyAt`. Layers 3 and 8. |
| When does the courier search start? | At accept, not at checkout. A rejected order never takes a courier. Layer 4. |
| Which courier gets the order? | The courier with the earliest pickup time, then the shortest wait. Layer 4. |
| Does a courier accept each order? | No. The service assigns, and the courier can decline before pickup. Layer 6. |
| Who can cancel, and what comes back? | The customer, the restaurant and the system. The state and the party decide the refund. Layer 7. |
| How much load? | One city: up to 5,000 online couriers with a location every 5 s, and 20 orders per second at peak. See Concurrency Model. |

**Assumptions:** one city in one process; positions in meters on a city grid; a maps service gives travel times; the payment provider moves money once for each key and gives a clear answer; one courier carries one order; one flat delivery fee.

## 5. Requirements and Use Cases

| Requirement | Primary use case | Observable result |
|---|---|---|
| A cart holds one restaurant | Asha adds 2 Paneer Tikka and 2 Butter Naan from Spice Route, then a Veg Burger from another restaurant. | `ErrOtherRestaurant`. The cart keeps the Spice Route items. |
| Prices fixed at checkout | Spice Route raises Paneer Tikka to ₹200 after Asha checks out. | Order-1 still shows ₹180 a plate and a total of ₹480. |
| Pay before the kitchen | Asha checks out. | The service charges ₹480 with the key `order-1`. The order is `Placed`, and Spice Route gets it. |
| Failed charge | The bank declines the card. | The order is `Cancelled` with no refund. The cart stays, so Asha can try again. |
| Safe retry | The app sends `Checkout` two times with `key-1`. | One order and one charge. |
| Restaurant answer | Spice Route accepts at 12:00 with a 15-minute prep time. | The order is `Preparing` with a ready time of 12:15, and dispatch starts. |
| Best courier | Ravi is 3 min away, Meena 12 min and Farid 20 min. | Meena gets the order. Ravi stays free for an order that is ready sooner. |
| Courier decline | Meena declines. | Ravi gets the order. Order-1 never goes to Meena again. |
| No restaurant answer | Spice Route does not answer for 5 minutes. | The system cancels the order and refunds ₹480. |
| Customer cancel | Asha cancels while the food cooks. | Meena is free, and Asha gets ₹40 back, the delivery fee. |
| Pickup needs food | Meena taps pickup at 12:12. | `ErrNotReady`. After `MarkReady`, the pickup works. |
| Delivery | Meena delivers the food. | The order is `Delivered`, and Meena is free for the next order. |

**Try it yourself:** sketch the classes and their operations, then read on.

## 6. Layer 1: Prices Fixed at Checkout

**Requirement:** Spice Route raises Paneer Tikka to ₹200 after Asha pays ₹480. The bill and any refund still use ₹180.

**First attempt: the order points at the menu items and reads each price when it needs one.**

```text
11:59  Checkout: 2 × ₹180 + 2 × ₹40 + fee ₹40     charge ₹480
12:05  SetItem: Paneer Tikka ₹200
12:06  Asha cancels in Placed: refund from the menu   ₹520
```

**Fails because:** the refund is ₹40 more than the charge, which breaks Prices fixed at checkout.

**Invariant (safety):** after checkout, nothing reads the menu for this order; the bill and every refund use the `OrderLine` copies, in integer paise.

**Smallest change:** the cart holds item IDs and quantities only, and `AddToCart` refuses a second restaurant. Checkout copies the name and price of each item into an immutable `OrderLine` and computes the `Bill` once:

```go
// price copies the current menu price of each cart item into an OrderLine.
func (s *DeliveryService) price(r *Restaurant, cart Cart) ([]OrderLine, Bill, error) {
	items := make([]ItemID, 0, len(cart.Qty))
	for id := range cart.Qty {
		items = append(items, id)
	}
	slices.Sort(items)
	var lines []OrderLine
	var b Bill
	for _, id := range items {
		m, ok := r.Menu[id]
		if !ok || !m.Available {
			return nil, Bill{}, ErrUnavailable
		}
		q := cart.Qty[id]
		lines = append(lines, OrderLine{Item: id, Name: m.Name, Price: m.Price, Qty: q})
		b.Items += m.Price * Money(q)
	}
	b.DeliveryFee = s.cfg.DeliveryFee
	b.Total = b.Items + b.DeliveryFee
	return lines, b, nil
}
```

Asha's bill: 2 × 18000 + 2 × 4000 = 44000 paise of items, plus 4000 paise of delivery fee, is 48000 paise. A cart that stored the price at add time fails too: a cart can stay for days, and checkout then charges a price that the restaurant no longer offers.

> [!CAUTION]
> Do not use `float64` for money. `0.1 + 0.2 != 0.3` in binary floating point, so the order lines would not add up to the total.

> [!IMPORTANT]
> **P1. Copy the prices into the order at checkout.** Holds when the catalog can change after the payment, and a later refund must match the charge.

## 7. Layer 2: Money Moves Once

**Requirement:** the app sends `Checkout` two times with `key-1`, because the first response is lost. One order and one charge. A declined card leaves the cart, so Asha can try again.

**First attempt: charge first, then create the order.**

```text
call 1   Charge ₹480 ok; the response is lost before the order exists
call 2   no order for key-1: Charge ₹480 again; create order-2
result   two charges for one meal
```

**Fails because:** a retry between the charge and the order has nothing to find, which breaks Safe retry.

**Invariant (safety):** one order and one charge for each checkout key; the order ID is the charge key, so the provider moves the money at most once.

**Smallest change:** checkout creates the order in `Pending` and maps the key to it under the lock. The charge runs after the unlock, with the order ID as its key. A second lock moves the order to `Placed`, or to `Cancelled` with no refund:

```go
func (s *DeliveryService) Checkout(cid CustomerID, key string) (OrderID, error) {
	var id OrderID
	var total Money
	fresh := false
	err := s.locked(func(*effects) error {
		if prev, ok := s.byKey[key]; ok {
			id = prev // a retry: same order, no second charge
			return nil
		}
		c := s.customers[cid]
		if c == nil {
			return ErrNotFound
		}
		if c.Cart.Restaurant == "" {
			return ErrEmptyCart
		}
		r := s.restaurants[c.Cart.Restaurant]
		if !r.Open {
			return ErrClosed
		}
		lines, bill, err := s.price(r, c.Cart)
		if err != nil {
			return err
		}
		s.seq++
		id = OrderID(fmt.Sprintf("order-%d", s.seq))
		s.orders[id] = &Order{ID: id, Customer: cid, Restaurant: r.ID, Lines: lines,
			Bill: bill, Drop: c.At, State: Pending, skipped: map[CourierID]bool{}}
		s.byKey[key] = id
		total, fresh = bill.Total, true
		return nil
	})
	if err != nil || !fresh {
		return id, err
	}

	payErr := s.pay.Charge(string(id), cid, total) // no lock held

	err = s.locked(func(fx *effects) error {
		o := s.orders[id]
		if payErr != nil {
			o.State, o.CancelledBy = Cancelled, BySystem // the cart stays, so the customer can retry
			return ErrPaymentFailed
		}
		o.State, o.placedAt = Placed, s.clock.Now()
		s.customers[cid].Cart = Cart{}
		fx.add(s.tell(Event{Kind: OrderPlaced, Order: id, Restaurant: o.Restaurant}))
		return nil
	})
	return id, err
}
```

`locked` runs a function under the one lock, then runs the effects that the function added, such as a push or a dispatch. A method that returns an error adds no effects:

```go
// effects holds calls that must run after the lock is released.
type effects []func()

func (fx *effects) add(f func()) { *fx = append(*fx, f) }

// locked runs fn under the lock, then runs the effects that fn added.
func (s *DeliveryService) locked(fn func(fx *effects) error) error {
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

### Your turn

The bank declines Asha's card. What are the order state, the refund and the cart afterwards?

<details><summary>Answer</summary>The order is Cancelled by the system with a refund of 0, because no money came in. The cart stays, and the app sends a new checkout key on the next try.</details>

> [!IMPORTANT]
> **P2. Write the record before the money moves, and use its ID as the payment key.** Holds when the provider moves money at most once for each key, and the client can retry.

## 8. Layer 3: Two Tracks Meet at Pickup

**Requirement:** Meena taps pickup at 12:12, and the food is ready at 12:15. The pickup fails until `MarkReady`, and only the order's courier can pick up.

**First attempt: one `OrderState` enum for the kitchen and the courier.**

```text
Preparing     PreparingNoCourier, PreparingWithCourier
Ready         ReadyNoCourier, ReadyWithCourier
add Offered   six states; each method handles every pair
```

**Fails because:** each new courier status doubles the states, and each method must handle every pair. The pair grows faster than the rules it holds.

**Invariant (safety):** `PickUp` works only when the order is `Ready` and the caller is the order's courier.

**Smallest change:** two fields. The kitchen track is `Order.State`: `Placed`, `Preparing`, `Ready`, which the restaurant moves. The courier track is `Order.Courier`: dispatch sets it, and `Decline` clears it. Either track can finish first. Only the pickup reads both:

```go
func (s *DeliveryService) PickUp(cid CourierID, id OrderID) error {
	return s.locked(func(fx *effects) error {
		o, c, err := s.courierOrder(cid, id) // ErrNotFound unless o.Courier == cid
		if err != nil {
			return err
		}
		switch o.State {
		case PickedUp:
			return nil // a retry
		case Preparing:
			return ErrNotReady
		case Ready:
		default:
			return ErrWrongState
		}
		o.State, c.Status = PickedUp, Delivering
		fx.add(s.tell(Event{Kind: OrderPickedUp, Order: id, Customer: o.Customer}))
		return nil
	})
}
```

`courierOrder` returns `ErrNotFound` unless `o.Courier == cid`, so a courier who is not the order's courier cannot pick up. State Machine: Order and Sub-Component Lifecycle: Courier hold the full tables.

> [!IMPORTANT]
> **P3. Model two parties that move at the same time as two fields, and join them only in the transition that needs both.** Holds when each track has its own rules, and few transitions read both.

## 9. Layer 4: The Best Courier

**Requirement:** order-1 is ready at 12:15. Ravi is 3 minutes away, Meena 12 and Farid 20. Meena gets the order, and Ravi stays free.

**First attempt: assign the nearest courier.**

```text
input   ready 12:15; Ravi 3 min, Meena 12 min, Farid 20 min
assign  Ravi: arrives 12:03, waits 12 min, picks up 12:15
Meena   would pick up at 12:15 too, with a 3 min wait
```

**Fails because:** every courier who arrives before 12:15 gives the same pickup time, so the nearest courier only adds wait and is lost to an order that is ready sooner. That breaks Best courier.

**Invariant (safety):** the rank puts the earliest pickup time first, and on a tie the shortest wait, where pickup time = max(arrival, ready time).

**Smallest change:** the strategy `Matcher`, with `JustInTime`. Arrival = now + travel time to the restaurant. The trip from the restaurant to Asha is the same for every courier, so the rank ignores it. The search starts at `Accept`, because before accept there is no ready time, and a rejected order would waste a courier:

![Pickup time of each courier for order-1](assets/food-delivery-lld/04-pickup-time.svg)

```go
func (m JustInTime) Rank(pickup Point, readyAt, now time.Time, free []Candidate) []CourierID {
	type scored struct {
		id     CourierID
		pickUp time.Time     // max(arrival, readyAt)
		wait   time.Duration // the courier waits this long at the counter
	}
	all := make([]scored, 0, len(free))
	for _, c := range free {
		arrive := now.Add(m.Routes.TravelTime(c.At, pickup))
		pickUp := arrive
		if readyAt.After(arrive) {
			pickUp = readyAt // the courier waits for the food
		}
		all = append(all, scored{c.Courier, pickUp, pickUp.Sub(arrive)})
	}
	sort.Slice(all, func(i, j int) bool {
		a, b := all[i], all[j]
		if !a.pickUp.Equal(b.pickUp) {
			return a.pickUp.Before(b.pickUp) // Case 1 and Case 3: the earlier pickup wins
		}
		if a.wait != b.wait {
			return a.wait < b.wait // Case 2: on a tie, the shorter wait wins
		}
		return a.id < b.id
	})
	ids := make([]CourierID, len(all))
	for i, s := range all {
		ids[i] = s.id
	}
	return ids
}
```

The cost is one maps call for each free courier and one sort: O(n log n) for n free couriers within 5 km. The courier ID breaks the last tie, so the same input always gives the same rank. When `MarkReady` runs with no courier, the ready time is now, pickup time equals arrival, and the nearest courier wins.

### Your turn

Accept at 12:00, ready at 12:15, Ravi is busy. Meena arrives at 12:12 and Farid at 12:20. Which courier ranks first?

<details><summary>Answer</summary>Meena. Her pickup time is 12:15 with a 3 min wait; Farid's is 12:20 with no wait. Pickup time comes before wait, so the food does not sit for 5 minutes.</details>

> [!IMPORTANT]
> **P4. Rank by the time the work can start, max(arrival, ready time), then by idle time.** Holds when the work has a ready time, and an early arrival only adds wait.

## 10. Layer 5: No Courier Holds Two Orders

**Requirement:** order-1 and order-2 rank at the same time, and both rank Ravi first. Ravi gets one order; the other order takes its next courier.

**First attempt: rank without the lock, then assign the first courier of the rank.**

```text
order-1   copy free couriers; Rank: ravi, meena
order-2   copy free couriers; Rank: ravi, farid
order-1   assign ravi
order-2   assign ravi: Ravi now holds two orders
```

**Fails because:** the rank reads a copy that is stale by the time it returns, which breaks One order for each courier. A rank under the lock is correct but holds the lock for each maps call, 50 to 200 ms.

**Invariant (safety):** a courier in `Assigned` or `Delivering` holds exactly one order, and that order points back at the courier.

**Smallest change:** `dispatch` copies the free couriers under the lock, ranks without it, then reserves under the lock again. The reserve step checks `Available` and the skipped set for each courier of the rank:

```go
func needsCourier(o *Order) bool {
	return (o.State == Preparing || o.State == Ready) && o.Courier == ""
}

// dispatch finds a courier for one order. It ranks without the lock and
// reserves under it, so two orders cannot take one courier.
func (s *DeliveryService) dispatch(id OrderID) {
	var pickup Point
	var readyAt time.Time
	var free []Candidate
	open := false
	s.locked(func(*effects) error {
		if o := s.orders[id]; needsCourier(o) {
			pickup, readyAt, open = s.restaurants[o.Restaurant].At, o.ReadyAt, true
			free = s.candidates(pickup, o.skipped)
		}
		return nil
	})
	if !open {
		return
	}
	ranked := s.match.Rank(pickup, readyAt, s.clock.Now(), free) // maps calls; no lock held

	s.locked(func(fx *effects) error {
		o := s.orders[id]
		if !needsCourier(o) {
			return nil // cancelled, or another call assigned a courier
		}
		for _, cid := range ranked {
			if c := s.couriers[cid]; c.Status == Available && !o.skipped[cid] {
				c.Status, c.Order = Assigned, id
				o.Courier = cid
				fx.add(s.tell(Event{Kind: CourierAssigned, Order: id, Courier: cid}))
				fx.add(s.tell(Event{Kind: CourierAssigned, Order: id, Customer: o.Customer}))
				return nil
			}
		}
		return nil // nobody is free now; Sweep searches again
	})
}

// candidates copies the free couriers near a restaurant. Call it under the lock.
func (s *DeliveryService) candidates(at Point, skip map[CourierID]bool) []Candidate {
	var out []Candidate
	for _, c := range s.couriers {
		if c.Status == Available && !skip[c.ID] && dist(c.At, at) <= s.cfg.MaxDistance {
			out = append(out, Candidate{c.ID, c.At})
		}
	}
	return out
}
```

> [!IMPORTANT]
> **P5. Rank on a copy without the lock, and check again under the lock before you reserve.** Holds when the rank is slow, and the reserve step can read the current state cheaply.

## 11. Layer 6: A Courier Declines

**Requirement:** Meena declines order-1. Ravi gets it, and order-1 never goes to Meena again.

**First attempt: clear `Order.Courier` and run dispatch again.**

```text
12:02  Decline(meena): Courier = ""; dispatch
12:02  Rank: meena, ravi, farid     Meena is still the best
12:02  assign meena                 the same courier, again
```

**Fails because:** nothing in the rank changed, so the order goes back to the courier who declined it, which breaks Courier decline.

**Invariant (safety):** a courier who declined an order never gets that order again.

**Smallest change:** a skipped set on each `Order`. `Decline` clears the courier track, adds the courier to the set, frees the courier and runs dispatch again. `candidates` and the reserve step both read the set:

```go
func (s *DeliveryService) Decline(cid CourierID, id OrderID) error {
	return s.locked(func(fx *effects) error {
		if o := s.orders[id]; o != nil && o.skipped[cid] {
			return nil // a retry
		}
		o, c, err := s.courierOrder(cid, id)
		if err != nil {
			return err
		}
		if o.State != Preparing && o.State != Ready {
			return ErrWrongState
		}
		o.Courier = ""
		o.skipped[cid] = true
		s.free(c)
		fx.add(func() { s.dispatch(id) })
		return nil
	})
}
```

The skipped set belongs to the order, so Meena can still get every other order. When every courier declines, `Sweep` runs dispatch every 30 s, and a courier who comes online later can get the order. A repeat of the decline finds the courier in the set and returns `nil`.

> [!IMPORTANT]
> **P6. Record a refusal on the request, so that the next search excludes it.** Holds when the rank would choose the same candidate again, and the refusal is about one request, not the candidate.

## 12. Layer 7: Cancel and Refund

**Requirement:** Spice Route rejects order-1 while the food cooks: Asha gets ₹480. Asha cancels while the food cooks: Asha gets ₹40. A failed refund call is sent again, and the money moves once.

**First attempt: the refund depends on the state only.**

```text
Preparing   refund = delivery fee              ₹40
Asha cancels      ₹40   correct: the food is cooked
Spice rejects     ₹40   Asha pays ₹440 for a meal that never comes
```

**Fails because:** the party who fails the order decides who pays for it, and a rule by state only ignores the party. That breaks Customer cancel and the restaurant reject.

**Invariant (safety):** one refund for each order, with the key `refund-` plus the order ID, from 0 to `Bill.Total`; the policy reads the state before the cancel.

**Smallest change:** the strategy `RefundPolicy` takes the state and the party. Every cancel path goes through one `cancel` helper that asks the policy first, frees the courier in the same locked step, and sends the refund as an effect:

| State at cancel | Customer cancels | Restaurant or system cancels |
|---|---|---|
| `Pending` | not allowed | ₹0: the charge failed, so no money came in |
| `Placed` | ₹480: the kitchen has not started | ₹480 |
| `Preparing` | ₹40: the food is cooked | ₹480 |
| `Ready` | ₹40: the food is cooked | ₹480, after 20 min with no courier |
| `PickedUp` | not allowed | not allowed |

```go
func (StandardRefund) Refund(st OrderState, by Party, b Bill) Money {
	switch {
	case st == Pending:
		return 0 // the charge did not succeed, so no money came in
	case by != ByCustomer:
		return b.Total // the restaurant or the platform failed the order
	case st == Placed:
		return b.Total // the kitchen has not started
	default:
		return b.DeliveryFee // Preparing or Ready: the food is cooked; the trip did not happen
	}
}
```

```go
// cancel ends an order. It frees the courier and refunds what the policy says.
func (s *DeliveryService) cancel(o *Order, by Party, fx *effects) {
	o.Refund = s.refund.Refund(o.State, by, o.Bill) // the policy reads the state before the cancel
	o.State, o.CancelledBy = Cancelled, by
	if c := s.couriers[o.Courier]; c != nil && c.Order == o.ID {
		s.free(c)
		fx.add(s.tell(Event{Kind: OrderCancelled, Order: o.ID, Courier: c.ID}))
	}
	if o.Refund > 0 {
		o.refundDue = true
		fx.add(func() { s.sendRefund(o.ID) })
	}
	fx.add(s.tell(Event{Kind: OrderCancelled, Order: o.ID, Customer: o.Customer}))
	fx.add(s.tell(Event{Kind: OrderCancelled, Order: o.ID, Restaurant: o.Restaurant}))
}
```

`Reject` and `Sweep` call the same `cancel` with `ByRestaurant` and `BySystem`. A failed refund leaves `refundDue` true, and `Sweep` sends it again with the same key:

```go
// sendRefund asks the provider for the refund. The key is fixed for the order,
// so a retry cannot refund two times.
func (s *DeliveryService) sendRefund(id OrderID) {
	var amount Money
	due := false
	s.locked(func(*effects) error {
		o := s.orders[id]
		amount, due = o.Refund, o.refundDue
		return nil
	})
	if !due {
		return
	}
	if err := s.pay.Refund("refund-"+string(id), amount); err != nil {
		return // still due; Sweep tries again with the same key
	}
	s.locked(func(*effects) error {
		s.orders[id].refundDue = false
		return nil
	})
}
```

### Your turn

`Accept` and `CancelByCustomer` arrive together for order-1 in `Placed`. What are the two possible results?

<details><summary>Answer</summary>The lock runs them one at a time. Cancel first: Cancelled with a refund of ₹480, and Accept gets ErrWrongState. Accept first: Preparing with Meena assigned, then the cancel frees Meena and refunds ₹40.</details>

> [!IMPORTANT]
> **P7. Route every cancel through one helper that frees the held resources and sets the refund in the same locked step.** Holds when several parties can cancel, and each path must leave the same state.

## 13. Layer 8: Timeouts and Retries

**Requirement:** Spice Route does not answer for 5 minutes: the system cancels the order and refunds ₹480. Ready food with no courier for 20 minutes is cancelled the same way.

**First attempt: a `time.AfterFunc` for each order, set at checkout.**

```text
11:59  Placed; timer fires at 12:04
12:03  Accept: Preparing, Meena assigned
12:04  timer: cancel order-1     the food is in the pan
```

**Fails because:** the timer acts on the state at the time it was set, which breaks No restaurant answer. Each callback needs a stale-state check, and a test needs a fake clock that runs timers.

**Invariant (liveness, while the ticker runs):** an order in `Placed` for 5 minutes, or `Ready` with no courier for 20 minutes, ends `Cancelled`; a due refund is sent again until it succeeds.

**Smallest change:** one `Sweep` from a 30 s ticker. It reads the clock and each order's state under the lock, so it always acts on the current state. It also runs dispatch again for orders with no courier, and retries refunds:

```go
// Sweep runs from a ticker, for example every 30 s. It cancels orders that
// waited too long, searches again for orders with no courier, and retries refunds.
func (s *DeliveryService) Sweep() {
	var search, refunds []OrderID
	s.locked(func(fx *effects) error {
		now := s.clock.Now()
		for _, o := range s.orders {
			switch {
			case o.State == Placed && now.Sub(o.placedAt) >= s.cfg.AcceptTimeout:
				s.cancel(o, BySystem, fx)
			case o.State == Ready && o.Courier == "" && now.Sub(o.ReadyAt) >= s.cfg.CourierDeadline:
				s.cancel(o, BySystem, fx)
			case needsCourier(o):
				search = append(search, o.ID)
			case o.refundDue:
				refunds = append(refunds, o.ID)
			}
		}
		return nil
	})
	slices.Sort(search)
	for _, id := range search {
		s.dispatch(id)
	}
	for _, id := range refunds {
		s.sendRefund(id)
	}
}
```

A timeout fires up to one sweep interval late: Spice Route's 5 minutes end between 5:00 and 5:30. In production, the service keeps only open orders in this map, so the scan stays short.

> [!IMPORTANT]
> **P8. Check deadlines from one sweep that reads the current state.** Holds when a late action of one interval is acceptable, and the state can change before a timer fires.

## 14. How We Derive the Entities

**Nouns:** customer, menu item, restaurant, cart, order line, price, payment, order, prep time, free courier, courier, pickup, delivery, refund, refund policy, notification; from the requirements: delivery service, courier choice, just in time, travel time, standard refund, bill, checkout key, clock, real clock, event, position, order view, config.

| Noun | Becomes | Reason |
|---|---|---|
| Order | Entity → `Order` | Has an ID and a lifecycle from checkout to delivery or cancel. It owns the order lines, the bill and the courier link. |
| Courier | Entity → `Courier` | Has an identity, a position and a status that changes. It holds at most one order. |
| Restaurant | Entity → `Restaurant` | Has an identity, an open flag and a menu that changes. |
| Customer | Entity → `Customer` | Has an identity, a delivery address and one cart. |
| Cart | Entity → `Cart` | Its items change with each add. Two carts with the same items belong to two customers, so the customer gives it an identity. |
| Menu item | Entity → `MenuItem` | Has an ID, and the restaurant changes its price and availability. |
| Delivery service | Entity → `DeliveryService` | From "the service assigns a courier": orders and couriers change together. The one entry point owns them under one lock. |
| Order line | Value Object → `OrderLine` | From "copies the prices": a copy of one menu item at checkout. It never changes, so a menu change cannot reach the bill. |
| Bill | Value Object → `Bill` | From "pay before the kitchen": the item total, the delivery fee and the total. Immutable after checkout. |
| Free courier | Value Object → `Candidate` | A copy of one free courier and its position, made under the lock for the matcher. |
| Courier choice | Interface → `Matcher` | From "pick the food up soonest": a strategy that ranks free couriers. The rule will change, so it sits behind an interface. |
| Just in time | Implementation → `JustInTime` | Implements `Matcher`: rank by pickup time, then by wait. |
| Travel time | Interface → `RouteEstimator` | A port to the maps service. Tests replace it with fixed travel times. |
| Refund policy | Interface → `RefundPolicy` | A strategy: the refund for each state and party. A city with other rules gets a new type. |
| Standard refund | Implementation → `StandardRefund` | Implements `RefundPolicy` with the refund table of this note. |
| Payment | Interface → `PaymentGateway` | A port. The provider moves the money; the order keeps only the bill and the refund. |
| Notification | Interface → `Notifier` | A port for pushes to the three apps, called after the lock is released. |
| Clock | Interface → `Clock` | A port. From "no answer for 5 minutes": each timeout reads the time through it, so tests control the time. |
| Real clock | Implementation → `RealClock` | Implements `Clock` over the time package. |
| Event | Event → `Event` | An immutable record that something happened to an order, such as "Spice Route accepted order-1 at 12:00". |
| Position | Value Object → `Point` | Meters on the city grid, for restaurants, customers and couriers. |
| Order view | Value Object → `OrderView` | A read-only copy of an order for the apps. |
| Config | Value Object → `Config` | The delivery fee, the two timeouts and the search radius. |
| Price | Attribute → `OrderLine.Price` | The price that checkout copied from the menu item. |
| Prep time | Attribute → `Order.ReadyAt` | `Accept` adds the prep time to the clock. `MarkReady` replaces the estimate with the real time. |
| Pickup | Attribute → `Order.State` | The transition from `Ready` to `PickedUp`. |
| Delivery | Attribute → `Order.State` | The transition from `PickedUp` to `Delivered`. |
| Refund | Attribute → `Order.Refund` | The amount from the refund policy. The service sends it once with a fixed key. |
| Checkout key | Attribute → `DeliveryService.byKey` | From "safe retry": a map from each checkout key to the order that it made. |

**Responsibilities:** each type that the design keeps, with its one responsibility.

```text
DeliveryService  owns the restaurants, customers, couriers and orders of one city under one lock; runs both state machines
Order            one checkout from the charge to the end state; holds the order lines, the bill, the courier and the skipped couriers
Courier          one courier: position, status and the one order it holds
Restaurant       one kitchen: position, open flag and menu
MenuItem         one dish with its current price and availability
Customer         one customer: delivery address and cart
Cart             item IDs and quantities from one restaurant, with no prices
OrderLine        one menu item as the order bought it
Bill             the item total, delivery fee and total in paise
Point            a position in meters on the city grid
Candidate        one free courier and its position, copied for the matcher
Event            one message for one app
OrderView        a read-only copy of an order
Config           the delivery fee, the timeouts and the search radius
Matcher          ranks free couriers for one pickup, best first
JustInTime       Matcher: earliest pickup time, then shortest wait
RouteEstimator   gives the travel time between two points
RefundPolicy     gives the refund for a state and a party
StandardRefund   RefundPolicy with the refund table of this note
PaymentGateway   charges and refunds once for each key
Notifier         sends events to the customer, restaurant and courier apps
Clock            gives the time
RealClock        Clock over the time package
```

## 15. Core Types

The full code, with a test for each example in this note, is in [labs/lld/food-delivery](../../labs/lld/food-delivery/). Run it with `go test -race ./...`.

### Primitives and Enums

```go
type (
	CustomerID   string
	RestaurantID string
	CourierID    string
	OrderID      string
	ItemID       string
)

// Money is an amount in paise. ₹1 is 100 paise, so every amount is an integer.
type Money int64

type OrderState int

const (
	Pending   OrderState = iota + 1 // the order exists; the charge has not returned yet
	Placed                          // paid; the restaurant has not answered
	Preparing                       // the restaurant accepted and cooks
	Ready                           // the food waits at the counter
	PickedUp                        // the courier carries the food
	Delivered                       // end state
	Cancelled                       // end state; Order.Refund says what went back
)

// CourierStatus says whether the service may assign an order to a courier.
type CourierStatus int

const (
	Offline    CourierStatus = iota // gets no order
	Available                       // may get one order
	Assigned                        // holds one order and drives to the restaurant
	Delivering                      // carries the food of one order
)

// Party says who cancelled an order.
type Party int

const (
	NotCancelled Party = iota
	ByCustomer
	ByRestaurant
	BySystem // a failed charge, no answer from the restaurant, or no courier
)

type EventKind int

const (
	OrderPlaced     EventKind = iota + 1 // to the restaurant
	OrderAccepted                        // to the customer
	CourierAssigned                      // to the courier and the customer
	FoodReady                            // to the courier
	OrderPickedUp                        // to the customer
	OrderDelivered                       // to the customer
	OrderCancelled                       // to each party of the order
)
```

### Value Types

```go
// Point is a position in meters east (X) and north (Y) of the city origin. Immutable.
type Point struct{ X, Y int }

// OrderLine is one menu item as the order bought it: the name and the price
// at checkout. Immutable, so a later menu change cannot change the order.
type OrderLine struct {
	Item  ItemID
	Name  string
	Price Money
	Qty   int
}

// Bill is the price breakdown of an order. Immutable.
type Bill struct {
	Items       Money // the sum of Price × Qty over the lines
	DeliveryFee Money
	Total       Money
}

// Candidate is a free courier and its position, copied under the lock. Immutable.
type Candidate struct {
	Courier CourierID
	At      Point
}

// Event is one message for one app. Exactly one of Customer, Restaurant and
// Courier is set. Immutable.
type Event struct {
	Kind       EventKind
	Order      OrderID
	Customer   CustomerID
	Restaurant RestaurantID
	Courier    CourierID
}

// OrderView is a copy of an order's public fields. Immutable.
type OrderView struct {
	ID          OrderID
	State       OrderState
	Lines       []OrderLine
	Bill        Bill
	Courier     CourierID
	ReadyAt     time.Time
	CancelledBy Party
	Refund      Money
}

// Config holds the fee, the timers and the search radius. Immutable after
// NewDeliveryService.
type Config struct {
	DeliveryFee     Money         // ₹40 for each order
	AcceptTimeout   time.Duration // 5 min: a Placed order with no answer is cancelled
	CourierDeadline time.Duration // 20 min: a Ready order with no courier is cancelled
	MaxDistance     float64       // 5000 m: a courier farther from the restaurant is not a candidate
}
```

### Interfaces

```go
// Clock is called by DeliveryService; implemented by RealClock.
type Clock interface {
	Now() time.Time
}

// PaymentGateway is called by DeliveryService after the lock is released;
// implemented by a payment provider client. The provider moves money at most
// once for each key. An error means that no money moved: the client retries a
// timeout with the same key until it gets a clear answer.
type PaymentGateway interface {
	Charge(key string, c CustomerID, amount Money) error
	Refund(key string, amount Money) error
}

// Notifier is called by DeliveryService after the lock is released;
// implemented by a push sender.
type Notifier interface {
	Notify(e Event)
}

// RouteEstimator is called by JustInTime, outside the lock; implemented by a
// maps client. It never fails: the client falls back to a straight line at 5 m/s.
type RouteEstimator interface {
	TravelTime(from, to Point) time.Duration
}

// Matcher is called by DeliveryService outside the lock; implemented by JustInTime.
// It returns the couriers best first. The input is a copy and can be stale.
type Matcher interface {
	Rank(pickup Point, readyAt, now time.Time, free []Candidate) []CourierID
}

// RefundPolicy is called by DeliveryService under the lock when an order is
// cancelled; implemented by StandardRefund.
type RefundPolicy interface {
	Refund(st OrderState, by Party, b Bill) Money
}
```

### Entities

```go
// MenuItem is one dish on a restaurant's menu. The restaurant can change the
// price or mark the dish unavailable. An order keeps its own copy in OrderLine.
type MenuItem struct {
	ID        ItemID
	Name      string
	Price     Money
	Available bool
}

// Restaurant is one kitchen and its menu.
type Restaurant struct {
	ID   RestaurantID
	At   Point
	Open bool
	Menu map[ItemID]MenuItem
}

// Cart holds item IDs and quantities from one restaurant. It holds no prices.
type Cart struct {
	Restaurant RestaurantID // empty when the cart is empty
	Qty        map[ItemID]int
}

// Customer is one customer account.
type Customer struct {
	ID   CustomerID
	At   Point // the delivery address
	Cart Cart
}

// Courier is one courier and its status.
type Courier struct {
	ID     CourierID
	At     Point
	Status CourierStatus
	Order  OrderID // the order held while Assigned or Delivering
}

// Order is one checkout, from the charge to the delivery or the cancel.
type Order struct {
	ID          OrderID
	Customer    CustomerID
	Restaurant  RestaurantID
	Lines       []OrderLine // frozen at checkout
	Bill        Bill
	Drop        Point // the customer's address at checkout
	State       OrderState
	Courier     CourierID // empty until a courier is assigned
	ReadyAt     time.Time // the estimate while Preparing; the real time from Ready on
	CancelledBy Party
	Refund      Money

	placedAt  time.Time
	skipped   map[CourierID]bool // couriers who declined this order
	refundDue bool               // the refund has not succeeded yet
}

// DeliveryService owns every restaurant, customer, courier and order in one
// city. One mutex guards all of them, because assign, decline and cancel change
// an order and a courier together. No method holds the lock during a call to
// the maps service, the payment provider or the notifier.
type DeliveryService struct {
	mu          sync.Mutex
	restaurants map[RestaurantID]*Restaurant
	customers   map[CustomerID]*Customer
	couriers    map[CourierID]*Courier
	orders      map[OrderID]*Order
	byKey       map[string]OrderID // checkout key to order, for safe retries
	seq         int

	cfg    Config
	clock  Clock
	pay    PaymentGateway
	notify Notifier
	match  Matcher
	refund RefundPolicy
}
```

The implementations of the interfaces are small. Their methods appear in the sections that use them:

```go
// JustInTime ranks couriers by the time they can pick the food up, then by
// how long they wait at the counter.
type JustInTime struct {
	Routes RouteEstimator
}

// StandardRefund gives everything back when the restaurant or the platform
// fails the order. A customer who cancels after the kitchen starts gets only
// the delivery fee back.
type StandardRefund struct{}

// RealClock is the Clock over the time package.
type RealClock struct{}
```

## 16. Entity and Communication Diagram

```mermaid
classDiagram
    direction TB
    %% ── Interfaces ──
    class Clock {
        <<interface>>
        +Now() Time
    }
    class PaymentGateway {
        <<interface>>
        +Charge(key string, c CustomerID, amount Money) error
        +Refund(key string, amount Money) error
    }
    class Notifier {
        <<interface>>
        +Notify(e Event) void
    }
    class RouteEstimator {
        <<interface>>
        +TravelTime(from Point, to Point) Duration
    }
    class Matcher {
        <<interface>>
        +Rank(pickup Point, readyAt Time, now Time, free []Candidate) []CourierID
    }
    class RefundPolicy {
        <<interface>>
        +Refund(st OrderState, by Party, b Bill) Money
    }
    %% ── Concrete classes ──
    class DeliveryService {
        -mu sync.Mutex
        -restaurants map of RestaurantID to Restaurant
        -customers map of CustomerID to Customer
        -couriers map of CourierID to Courier
        -orders map of OrderID to Order
        -byKey map of string to OrderID
        -cfg Config
        +AddRestaurant(id RestaurantID, at Point, items []MenuItem) void
        +AddCustomer(id CustomerID, at Point) void
        +AddCourier(id CourierID) void
        +AddToCart(c CustomerID, r RestaurantID, item ItemID, qty int) error
        +ClearCart(c CustomerID) error
        +Checkout(c CustomerID, key string) (OrderID, error)
        +SetItem(r RestaurantID, m MenuItem) error
        +SetOpen(r RestaurantID, open bool) error
        +Accept(r RestaurantID, o OrderID, prep Duration) error
        +Reject(r RestaurantID, o OrderID) error
        +MarkReady(r RestaurantID, o OrderID) error
        +GoOnline(c CourierID, at Point) error
        +GoOffline(c CourierID) error
        +UpdateLocation(c CourierID, at Point) error
        +Decline(c CourierID, o OrderID) error
        +PickUp(c CourierID, o OrderID) error
        +Deliver(c CourierID, o OrderID) error
        +CancelByCustomer(c CustomerID, o OrderID) error
        +Sweep() void
        +Order(o OrderID) (OrderView, error)
        +CourierStatus(c CourierID) (CourierStatus, OrderID, error)
    }
    class JustInTime {
        +Routes RouteEstimator
        +Rank(pickup Point, readyAt Time, now Time, free []Candidate) []CourierID
    }
    class StandardRefund {
        +Refund(st OrderState, by Party, b Bill) Money
    }
    class RealClock {
        +Now() Time
    }
    %% ── Entities ──
    class Order {
        +ID OrderID
        +Customer CustomerID
        +Restaurant RestaurantID
        +Lines []OrderLine
        +Bill Bill
        +Drop Point
        +State OrderState
        +Courier CourierID
        +ReadyAt Time
        +CancelledBy Party
        +Refund Money
        -placedAt Time
        -skipped map of CourierID to bool
        -refundDue bool
    }
    class Courier {
        +ID CourierID
        +At Point
        +Status CourierStatus
        +Order OrderID
    }
    class Restaurant {
        +ID RestaurantID
        +At Point
        +Open bool
        +Menu map of ItemID to MenuItem
    }
    class MenuItem {
        +ID ItemID
        +Name string
        +Price Money
        +Available bool
    }
    class Customer {
        +ID CustomerID
        +At Point
        +Cart Cart
    }
    class Cart {
        +Restaurant RestaurantID
        +Qty map of ItemID to int
    }
    %% ── Value types ──
    class OrderLine {
        +Item ItemID
        +Name string
        +Price Money
        +Qty int
    }
    class Bill {
        +Items Money
        +DeliveryFee Money
        +Total Money
    }
    class Point {
        +X int
        +Y int
    }
    class Candidate {
        +Courier CourierID
        +At Point
    }
    class Event {
        +Kind EventKind
        +Order OrderID
        +Customer CustomerID
        +Restaurant RestaurantID
        +Courier CourierID
    }
    class OrderView {
        +ID OrderID
        +State OrderState
        +Lines []OrderLine
        +Bill Bill
        +Courier CourierID
        +ReadyAt Time
        +CancelledBy Party
        +Refund Money
    }
    class Config {
        +DeliveryFee Money
        +AcceptTimeout Duration
        +CourierDeadline Duration
        +MaxDistance float64
    }
    %% ── Realizations ──
    JustInTime ..|> Matcher
    StandardRefund ..|> RefundPolicy
    RealClock ..|> Clock
    %% ── Aggregations ──
    DeliveryService o-- "1" Clock
    DeliveryService o-- "1" PaymentGateway
    DeliveryService o-- "1" Notifier
    DeliveryService o-- "1" Matcher
    DeliveryService o-- "1" RefundPolicy
    JustInTime o-- "1" RouteEstimator
    %% ── Compositions ──
    DeliveryService "1" *-- "*" Order
    DeliveryService "1" *-- "*" Courier
    DeliveryService "1" *-- "*" Restaurant
    DeliveryService "1" *-- "*" Customer
    DeliveryService "1" *-- "1" Config
    Restaurant "1" *-- "*" MenuItem
    Customer "1" *-- "1" Cart
    Order "1" *-- "*" OrderLine : frozen copy
    Order "1" *-- "1" Bill
    %% ── Associations ──
    Order "*" --> "1" Customer : Customer ID
    Order "*" --> "1" Restaurant : Restaurant ID
    Order "*" --> "0..1" Courier : Courier ID
    Courier "1" --> "0..1" Order : Order ID
    Cart "*" --> "0..1" Restaurant : one restaurant
    %% ── Dependencies ──
    DeliveryService ..> Event : Notify
    DeliveryService ..> OrderView : Order
    Matcher ..> Candidate : Rank
    RefundPolicy ..> Bill : Refund
    OrderLine ..> MenuItem : copied at checkout
    RouteEstimator ..> Point : TravelTime
```

## 17. Design Patterns Used

| Pattern | Where | Why it fits |
|---|---|---|
| Strategy | `Matcher`: `JustInTime` | The courier rule will change. `dispatch` calls `Rank`, then checks each result under the lock (Layer 4). |
| Strategy | `RefundPolicy`: `StandardRefund` | Refund rules change by city. `cancel` asks the policy for one amount (Layer 7). |
| Adapter | `PaymentGateway`, `Notifier`, `RouteEstimator`, `Clock` | Each external system sits behind one small interface. Tests use fakes, and a fake clock makes each timeout test exact. |
| Value Object | `OrderLine`, `Bill` | The order keeps an immutable copy of the prices (Layer 1). |
| Optimistic concurrency | `DeliveryService.dispatch`, `Matcher` | The rank runs on a copy without the lock; the reserve step checks again under it (Layer 5). |

### SOLID in This Design

**Single Responsibility:** `JustInTime` changes when the courier rule changes; `StandardRefund` when refund rules change; `DeliveryService` when the order or courier states change. `Order` holds data and no rules.

**Open/Closed:** a rule that prefers bike couriers for short trips is a new `Matcher` type. A city that refunds half the item total after the kitchen starts is a new `RefundPolicy` type. `DeliveryService` does not change for either.

**Liskov Substitution:** every `Matcher` returns only couriers from its input, best first, and never reserves one. Every `RefundPolicy` returns an amount from 0 to `Bill.Total`, and 0 for `Pending`. Every `PaymentGateway` moves money at most once for each key.

**Interface Segregation:** `Matcher.Rank` gets a copy and two times, not the service, so a strategy cannot reach the shared state. A wallet that only refunds would split `PaymentGateway` into a `Charger` and a `Refunder`.

**Dependency Inversion:** `NewDeliveryService` gets every port in one struct. No method calls `time.Now`; all time comes through `Clock`, so a test can cancel an order at exactly 5 minutes.

## 18. State Machine: Order

![State machine: Order](assets/food-delivery-lld/02-order-state-machine.svg)

| From | Event | Guard | To | Effect |
|---|---|---|---|---|
| [*] | Checkout | cart not empty; restaurant open; items available | Pending | copy the prices into OrderLines; compute the Bill |
| Pending | charge ok | | Placed | clear the cart; tell the restaurant |
| Pending | charge failed | | Cancelled | keep the cart; refund 0 |
| Placed | Accept | | Preparing | ReadyAt = now + prep; run dispatch; tell the customer |
| Placed | Reject | | Cancelled | refund all |
| Placed | CancelByCustomer | | Cancelled | refund all |
| Placed | Sweep | no answer for 5 min | Cancelled | refund all |
| Preparing | MarkReady | | Ready | ReadyAt = now; tell the courier, or run dispatch if there is none |
| Preparing | Reject | | Cancelled | free the courier; refund all |
| Preparing | CancelByCustomer | | Cancelled | free the courier; refund the delivery fee |
| Ready | PickUp | the caller is the order's courier | PickedUp | courier Delivering; tell the customer |
| Ready | CancelByCustomer | | Cancelled | free the courier; refund the delivery fee |
| Ready | Sweep | no courier for 20 min after ready | Cancelled | refund all |
| PickedUp | Deliver | | Delivered | free the courier; tell the customer |

A cancel in `PickedUp` returns `ErrWrongState`, because the food is on the way. A cancel in `Pending` also returns `ErrWrongState`; the customer waits for the charge result. A repeat of a call that already worked returns `nil` and changes nothing.

## 19. Sub-Component Lifecycle: Courier

![Sub-component lifecycle: Courier](assets/food-delivery-lld/03-courier-lifecycle.svg)

| From | Event | Guard | To | Effect |
|---|---|---|---|---|
| [*] | AddCourier | | Offline | |
| Offline | GoOnline | | Available | record the position |
| Available | GoOffline | | Offline | |
| Available | dispatch | still Available; the order did not skip the courier | Assigned | Order.Courier = courier; tell the courier and the customer |
| Assigned | Decline | order Preparing or Ready | Available | skip the courier for this order; run dispatch again |
| Assigned | order cancelled | | Available | tell the courier |
| Assigned | PickUp | order Ready | Delivering | order PickedUp |
| Delivering | Deliver | | Available | order Delivered |

`GoOffline` in `Assigned` or `Delivering` returns `ErrBusy`. The courier must decline or deliver first, so no order loses its courier without a dispatch.

## 20. Notification Flow

![Order-1, from checkout to courier](assets/food-delivery-lld/05-checkout-to-assign.svg)

Each call to `PaymentGateway`, `Notifier` and `Matcher` runs with no lock held (steps 2, 4, 7, 8 and 10). The order exists in `Pending` before the money moves in step 2; the code is in Layer 2. A failed push changes nothing: the app reads the order with `Order` when it reconnects, so the push is only a hint.

## 21. Concurrency Model

```text
 API goroutines, one per request                     ticker goroutine
 Checkout, Accept, Decline, PickUp, Cancel...        Sweep, every 30 s
          │                                                │
          └──────────────────────┬─────────────────────────┘
                                 ▼
              ┌──────────────────────────────────────┐
              │ DeliveryService.mu: one for the city │  orders, couriers, carts, menus
              │ check guards, change, add effects    │  held for microseconds
              └──────────────────┬───────────────────┘
                                 │ unlock
                                 ▼
          effects: dispatch (Rank, maps calls), Charge, Refund, Notify
          dispatch takes the lock again to reserve one courier
```

**Ownership invariant:** only code that holds `DeliveryService.mu` changes `Order`, `Courier`, `Cart` or `Restaurant` fields. A courier's `Order` and that order's `Courier` always point at each other while the order is open.

One lock for each city carries the load. Assume 1,000 location updates and about 200 other calls per second, at about 2 µs each. Each dispatch also scans 5,000 couriers under the lock, about 100 µs, about 40 times a second. That is about 6.4 ms of lock time each second, so the lock is busy less than 1% of the time.

## 22. Key Design Decisions and Rejected Alternatives

### One lock for each city

**Chosen:** one mutex guards every order, courier, cart and menu in the city; slow calls run as effects after the unlock.

**Rejected: a lock for each order and each courier.** Dispatch locks the order, then the courier; `Decline` starts from the courier. The two can deadlock, and the guards need both locks together.

**Rejected: one goroutine for each city that reads commands from a channel.** Equally correct, but each read becomes a message type, and one slow handler stops every order in the city.

The layers cover the other decisions: copy the prices (Layer 1), create the order before the charge (Layer 2), rank by pickup time from accept (Layer 4), and one sweep instead of a timer for each order (Layer 8).

### Assign, and let the courier decline

**Chosen:** dispatch assigns one courier at once; `Decline` skips that courier.

**Rejected: an offer with a 15 s timer.** It adds a courier status and a race between the accept and the timer. A ride needs it because the rider waits now; a kitchen gives minutes of spare time.

**Rejected: send the order to every free courier.** The fastest tap wins, not the best pickup time, or one courier taps two orders.

## 23. Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| Courier picks up while the customer cancels | Exactly one wins; the other gets `ErrWrongState`. A cancel after pickup is not allowed. |
| An item is out of stock at checkout | `price` returns `ErrUnavailable`, and `Checkout` creates no order. |
| The restaurant is closed | `Checkout` returns `ErrClosed`. |
| A courier tries to go offline with an order | `ErrBusy`. The courier must decline or deliver first. |
| The courier app repeats a decline or a delivery after a lost response | The skipped set, or the `Delivered` state, makes the repeat return `nil`. |
| The travel time is wrong | The food or the courier waits a few minutes. A new `Matcher` can add a margin to each arrival (Layer 4). |

## 24. Extension Points

| Extension | What changes |
|---|---|
| A delivery PIN | A guard on `Deliver`, `[PIN matches]`, and a `PIN` field on `Order`. |
| A grid index for dense cities | A `CourierIndex` port replaces the scan in `candidates`, as in Ride Hailing LLD. `JustInTime` does not change. |
| Several cities | One `DeliveryService` for each city, and a router that picks it by restaurant. |
| Durable state | Each `locked` block becomes a database transaction, and each effect becomes an outbox row. |

## 25. Staff-Level Summary

```text
APPS     customer, restaurant, courier ──► DeliveryService API     one lock for each city; effects after unlock
                                                 │
DECIDE   Order FSM: kitchen track ◄──────────────┤                  enum with guards; PickUp joins both tracks
         Courier FSM: courier track              │ rank, no lock    Optimistic concurrency: reserve checks again
RANK     JustInTime ──► RouteEstimator           │                  Strategy; pickup time = max(arrival, ready time)
MONEY    OrderLine, Bill, StandardRefund         │                  Value Object; Strategy; integer paise
                                                 ▼
OUTSIDE  PaymentGateway, Notifier, Clock                            Ports; after unlock; order ID as payment key
```

### Invariants

1. **Frozen prices.** The bill uses the prices at checkout, in integer paise. No later menu change reaches an order. Safety.
2. **Money once.** One order and one charge for each checkout key, and one refund for each order, each with a fixed key. A refund is never more than the total. Safety.
3. **Pickup joins both tracks.** `PickUp` works only when the order is `Ready` and the caller is the order's courier. Safety.
4. **One order for each courier.** A courier in `Assigned` or `Delivering` holds exactly one order, and that order points back at the courier. Safety.
5. **No slow call under the lock.** Maps, payment and push calls run after the unlock. Safety.
6. **Skipped stays skipped.** A courier who declined an order never gets that order again. Safety.
7. **End states free the courier.** `Delivered` and `Cancelled` leave no courier held. Safety.
8. **Deadlines end orders.** A `Placed` order with no answer, or `Ready` food with no courier, ends `Cancelled`. Liveness, while the ticker runs.

### Sources

- [Ride Hailing LLD](ride-hailing-lld.md): the grid search, offers with timers, and the same one-lock design.
- [Idempotency tokens](../system-design/06-consistency/04-idempotency-tokens.md): why the checkout key and the payment keys make retries safe.

## 26. Practice

### Change One Requirement

For each change, name the first decision and the smallest change. Then open the answers.

1. One courier may carry two orders from one restaurant.
2. Coupons lower the item total.
3. A courier must accept an offer within 15 s.
4. The restaurant can mark one item out of stock after accept, and the customer gets that item's price back.

<details><summary>Answers</summary>1. The first decision is the One order for each courier invariant: Courier.Order becomes a list with a capacity, a new Matcher scores the detour, and dispatch, PickUp and cancel change. 2. A Pricer interface that price calls; Bill gets a discount line, and RefundPolicy reads it, so a refund stays at most the total paid. 3. A new courier status Offered with an end time, as in Ride Hailing LLD; Sweep or a timer moves an expired offer back to dispatch, and Matcher does not change. 4. A new RefundPolicy that reads the order lines, and a partial refund with its own key per line, so Money once still holds.</details>

### Transfer Problem

Give this to someone who has not read this page, or do it yourself in 25 minutes on a blank page.

> Design the booking flow of a home-repair service. A customer picks a job type and a time window and pays a deposit. The service assigns a technician who can start the job soonest; a technician can decline before the visit. Part prices on the job change weekly. The customer, the technician or the service can cancel, and the refund depends on how close the visit is and who cancelled. A job with no technician 2 hours before the window is cancelled.

Write the operations, the owner of each piece of state, the invariants, the method signatures, and one trace of an input on which an obvious design fails.

<details><summary>Answer key: one point each</summary>1. The deposit and part prices are copied into the booking at payment. 2. The booking exists before the charge, and its ID is the payment key. 3. The job state and the technician link are two fields. 4. The rank uses max(arrival, window start), then idle time, not the nearest technician. 5. The rank runs on a copy, and the reserve step checks the technician again under the lock. 6. A decline goes into a skipped set on the booking. 7. One cancel helper asks a refund policy that takes the time to the visit and the party. 8. One sweep cancels bookings with no technician. Where a rule of this note does not apply as it is: a technician can do several jobs in one day, so one booking for each technician becomes a schedule, and the reserve check is an overlap check. A score is a diagnostic. It does not prove that the reader learned the method.</details>

### Rebuild Check

Two days after you read this page, take a blank page and 30 minutes, with no notes. Design the service again: the types, `price`, `Checkout`, `PickUp`, `JustInTime.Rank`, `dispatch`, `Decline`, `cancel` and `Sweep`. Then check the result against each invariant of the Staff-Level Summary, and against your sketch from Try it yourself. Each invariant that your design breaks names the layer to read again.

### Recall Cards

<details><summary>P1. Spice Route raises a price after Asha pays. What does the refund use?</summary>The OrderLine copy from checkout. Counterexample: an order that reads the menu refunds ₹520 on a ₹480 charge.</details>

<details><summary>P2. The app sends Checkout two times with one key. How many charges?</summary>One: the key maps to the order, and the order ID is the charge key. Counterexample: charge first, and a lost response charges twice.</details>

<details><summary>P3. Why two fields for an order and its courier?</summary>Each track has its own rules, and only PickUp reads both. Counterexample: one enum needs a state for each pair.</details>

<details><summary>P4. Ravi is 3 min away, the food needs 15. Who gets the order?</summary>The courier with the earliest pickup time, then the shortest wait: Meena. Counterexample: the nearest courier waits 12 minutes.</details>

<details><summary>P5. Two orders both rank Ravi first. Who gets Ravi?</summary>The first reserve under the lock; the second takes its next courier. Counterexample: assign without a check gives Ravi two orders.</details>

<details><summary>P6. Meena declines. Why does the order not go back to Meena?</summary>The order's skipped set excludes Meena. Counterexample: a plain dispatch again ranks Meena first again.</details>

<details><summary>P7. The restaurant rejects a cooking order. What comes back?</summary>The full ₹480, because the policy reads the party. Counterexample: a refund by state only gives ₹40.</details>

<details><summary>P8. The restaurant never answers. What ends the order?</summary>Sweep, which reads the current state. Counterexample: a timer set at checkout cancels an accepted order.</details>

<details><summary>Invariant: Frozen prices</summary>The bill uses the checkout prices. Counterexample: a cart that stores the add-time price charges a stale price.</details>

<details><summary>Invariant: Money once</summary>One charge for each checkout key and one refund for each order. Counterexample: a refund retry with a new key refunds twice.</details>

<details><summary>Invariant: Pickup joins both tracks</summary>Ready food and the order's courier. Counterexample: PickUp at 12:12 before MarkReady.</details>

<details><summary>Invariant: One order for each courier</summary>A held courier and its order point at each other. Counterexample: a stale rank assigned without a check.</details>

<details><summary>Invariant: No slow call under the lock</summary>Maps, payment and push run after unlock. Counterexample: a rank under the lock holds it for 200 ms of maps calls.</details>

<details><summary>Invariant: Skipped stays skipped</summary>A decline is permanent for that order. Counterexample: dispatch again with no skipped set.</details>

<details><summary>Invariant: End states free the courier</summary>cancel and Deliver free the courier in the same step. Counterexample: a cancel that ends the order but leaves Meena Assigned.</details>

<details><summary>Invariant: Deadlines end orders</summary>Sweep cancels late orders while the ticker runs. Counterexample: no timeout leaves a Placed order open for ever.</details>

## 27. Principles and Where Else They Apply

| Principle | Holds when | Other notes |
|---|---|---|
| P1. Copy the prices into the order at checkout | The catalog can change after the payment, and a later refund must match the charge. | [Movie ticket booking](movie-ticket-booking-lld.md) |
| P2. Write the record before the money moves, and use its ID as the payment key | The provider moves money at most once for each key, and the client can retry. | [Movie ticket booking](movie-ticket-booking-lld.md) |
| P3. Model two parties that move at the same time as two fields | Each track has its own rules, and few transitions read both. | None yet |
| P4. Rank by the time the work can start, then by idle time | The work has a ready time, and an early arrival only adds wait. | None yet |
| P5. Rank on a copy without the lock, and check again under the lock before you reserve | The rank is slow, and the reserve step can read the current state cheaply. | [Ride hailing](ride-hailing-lld.md) |
| P6. Record a refusal on the request, so that the next search excludes it | The rank would choose the same candidate again. | [Ride hailing](ride-hailing-lld.md) |
| P7. Route every cancel through one helper | Several parties can cancel, and each path must leave the same state. | None yet |
| P8. Check deadlines from one sweep that reads the current state | A late action of one interval is acceptable. | [Ride hailing](ride-hailing-lld.md) |

## 28. Evidence

The lab is [labs/lld/food-delivery](../../labs/lld/food-delivery/). `go test -race ./...` passes all 21 tests.

| Claim | Test | Status |
|---|---|---|
| A cart holds one restaurant (Layer 1). | `TestCartHoldsOneRestaurant` | Passes |
| Checkout copies the prices; a later menu change does not reach the order (Layer 1). | `TestCheckoutFreezesPrices` | Passes |
| A closed restaurant or an unavailable item makes no order (Layer 1). | `TestClosedOrUnavailable` | Passes |
| A checkout retry makes one order and one charge, also under concurrent retries (Layer 2). | `TestCheckoutRetryChargesOnce`, `TestConcurrentCheckoutRetries` | Passes |
| A failed charge cancels with no refund and keeps the cart (Layer 2). | `TestFailedChargeKeepsCart` | Passes |
| Pickup needs ready food and the order's courier; delivery frees the courier (Layer 3). | `TestPickUpAndDeliver` | Passes |
| `JustInTime` ranks by pickup time, then wait (Layer 4). | `TestJustInTime` | Passes |
| Accept assigns Meena; ready food gets the nearest courier (Layer 4). | `TestAcceptAssignsJustInTimeCourier`, `TestReadyFoodGetsNearestCourier` | Passes |
| No courier holds two orders under random concurrent calls (Layer 5). | `TestNoCourierHoldsTwoOrders` | Passes |
| A decline skips the courier for that order for ever (Layer 6). | `TestDeclineSkipsCourier` | Passes |
| The refund table by state and party (Layer 7). | `TestStandardRefund`, `TestCustomerCancelRefunds`, `TestRestaurantRejectRefundsAll` | Passes |
| Accept against cancel, and pickup against cancel: exactly one wins (Layer 7). | `TestAcceptCancelRace`, `TestPickUpCancelRace` | Passes |
| A failed refund is sent again with the same key (Layer 7). | `TestRefundRetry` | Passes |
| The accept timeout and the courier deadline cancel with a full refund (Layer 8). | `TestRestaurantTimeout`, `TestNoCourierDeadline` | Passes |
| A courier with an order cannot go offline. | `TestCourierOffline` | Passes |
| The lock is busy less than 1% of the time at the stated load. | None | Not checked |
| The transfer-problem score shows that a reader learned the method. | None | Not checked |
