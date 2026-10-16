package fooddelivery

import (
	"fmt"
	"slices"
	"sync"
	"time"
)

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

// Deps holds the ports. NewDeliveryService wires them once; no method creates one.
type Deps struct {
	Clock  Clock
	Pay    PaymentGateway
	Notify Notifier
	Match  Matcher
	Refund RefundPolicy
}

func NewDeliveryService(cfg Config, d Deps) *DeliveryService {
	return &DeliveryService{
		restaurants: map[RestaurantID]*Restaurant{},
		customers:   map[CustomerID]*Customer{},
		couriers:    map[CourierID]*Courier{},
		orders:      map[OrderID]*Order{},
		byKey:       map[string]OrderID{},
		cfg:         cfg,
		clock:       d.Clock,
		pay:         d.Pay,
		notify:      d.Notify,
		match:       d.Match,
		refund:      d.Refund,
	}
}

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

func (s *DeliveryService) tell(e Event) func() { return func() { s.notify.Notify(e) } }

// ---- Setup ----

func (s *DeliveryService) AddRestaurant(id RestaurantID, at Point, items ...MenuItem) {
	s.locked(func(*effects) error {
		r := &Restaurant{ID: id, At: at, Open: true, Menu: map[ItemID]MenuItem{}}
		for _, m := range items {
			r.Menu[m.ID] = m
		}
		s.restaurants[id] = r
		return nil
	})
}

func (s *DeliveryService) AddCustomer(id CustomerID, at Point) {
	s.locked(func(*effects) error {
		s.customers[id] = &Customer{ID: id, At: at}
		return nil
	})
}

func (s *DeliveryService) AddCourier(id CourierID) {
	s.locked(func(*effects) error {
		s.couriers[id] = &Courier{ID: id}
		return nil
	})
}

// ---- Restaurant menu ----

// SetItem adds a menu item or replaces it, for example with a new price.
func (s *DeliveryService) SetItem(id RestaurantID, m MenuItem) error {
	return s.locked(func(*effects) error {
		r := s.restaurants[id]
		if r == nil {
			return ErrNotFound
		}
		r.Menu[m.ID] = m
		return nil
	})
}

func (s *DeliveryService) SetOpen(id RestaurantID, open bool) error {
	return s.locked(func(*effects) error {
		r := s.restaurants[id]
		if r == nil {
			return ErrNotFound
		}
		r.Open = open
		return nil
	})
}

// ---- Cart and checkout ----

// AddToCart changes the quantity of one item. A negative qty removes items.
func (s *DeliveryService) AddToCart(cid CustomerID, rid RestaurantID, item ItemID, qty int) error {
	return s.locked(func(*effects) error {
		c, r := s.customers[cid], s.restaurants[rid]
		if c == nil || r == nil {
			return ErrNotFound
		}
		if m, ok := r.Menu[item]; qty > 0 && (!ok || !m.Available) {
			return ErrUnavailable
		}
		cart := &c.Cart
		if cart.Restaurant != "" && cart.Restaurant != rid {
			return ErrOtherRestaurant // the app asks "replace the cart?", then calls ClearCart
		}
		if cart.Qty == nil {
			cart.Qty = map[ItemID]int{}
		}
		cart.Restaurant = rid
		cart.Qty[item] += qty
		if cart.Qty[item] <= 0 {
			delete(cart.Qty, item)
		}
		if len(cart.Qty) == 0 {
			*cart = Cart{}
		}
		return nil
	})
}

func (s *DeliveryService) ClearCart(cid CustomerID) error {
	return s.locked(func(*effects) error {
		c := s.customers[cid]
		if c == nil {
			return ErrNotFound
		}
		c.Cart = Cart{}
		return nil
	})
}

// Checkout prices the cart, creates the order and charges the customer. The
// app sends a new key for each checkout and the same key on a retry.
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

// ---- Restaurant actions ----

func (s *DeliveryService) restaurantOrder(rid RestaurantID, id OrderID) (*Order, error) {
	o := s.orders[id]
	if o == nil || o.Restaurant != rid {
		return nil, ErrNotFound
	}
	return o, nil
}

// Accept starts the kitchen track and the courier search. prep is the
// restaurant's estimate of the cook time.
func (s *DeliveryService) Accept(rid RestaurantID, id OrderID, prep time.Duration) error {
	return s.locked(func(fx *effects) error {
		o, err := s.restaurantOrder(rid, id)
		if err != nil {
			return err
		}
		switch o.State {
		case Preparing:
			return nil // a retry
		case Placed:
		default:
			return ErrWrongState
		}
		o.State, o.ReadyAt = Preparing, s.clock.Now().Add(prep)
		fx.add(s.tell(Event{Kind: OrderAccepted, Order: id, Customer: o.Customer}))
		fx.add(func() { s.dispatch(id) })
		return nil
	})
}

// Reject cancels the order from the restaurant side: before it accepts, or
// when it cannot cook the order. The customer gets everything back.
func (s *DeliveryService) Reject(rid RestaurantID, id OrderID) error {
	return s.locked(func(fx *effects) error {
		o, err := s.restaurantOrder(rid, id)
		if err != nil {
			return err
		}
		switch o.State {
		case Cancelled:
			return nil
		case Placed, Preparing:
			s.cancel(o, ByRestaurant, fx)
			return nil
		default:
			return ErrWrongState
		}
	})
}

func (s *DeliveryService) MarkReady(rid RestaurantID, id OrderID) error {
	return s.locked(func(fx *effects) error {
		o, err := s.restaurantOrder(rid, id)
		if err != nil {
			return err
		}
		switch o.State {
		case Ready:
			return nil
		case Preparing:
		default:
			return ErrWrongState
		}
		o.State, o.ReadyAt = Ready, s.clock.Now()
		if o.Courier != "" {
			fx.add(s.tell(Event{Kind: FoodReady, Order: id, Courier: o.Courier}))
		} else {
			fx.add(func() { s.dispatch(id) }) // the food waits now, so the nearest courier is best
		}
		return nil
	})
}

// ---- Customer actions ----

func (s *DeliveryService) CancelByCustomer(cid CustomerID, id OrderID) error {
	return s.locked(func(fx *effects) error {
		o := s.orders[id]
		if o == nil || o.Customer != cid {
			return ErrNotFound
		}
		switch o.State {
		case Cancelled:
			return nil // a retry
		case Placed, Preparing, Ready:
			s.cancel(o, ByCustomer, fx)
			return nil
		default:
			return ErrWrongState // Pending: the charge has not returned; PickedUp: the food is on the way
		}
	})
}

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

// ---- Courier actions ----

func (s *DeliveryService) GoOnline(cid CourierID, at Point) error {
	return s.locked(func(*effects) error {
		c := s.couriers[cid]
		if c == nil {
			return ErrNotFound
		}
		if c.Status == Offline {
			c.Status = Available
		}
		c.At = at
		return nil
	})
}

func (s *DeliveryService) GoOffline(cid CourierID) error {
	return s.locked(func(*effects) error {
		c := s.couriers[cid]
		if c == nil {
			return ErrNotFound
		}
		switch c.Status {
		case Assigned, Delivering:
			return ErrBusy // decline or deliver first
		}
		c.Status = Offline
		return nil
	})
}

func (s *DeliveryService) UpdateLocation(cid CourierID, at Point) error {
	return s.locked(func(*effects) error {
		c := s.couriers[cid]
		if c == nil {
			return ErrNotFound
		}
		if c.Status == Offline {
			return ErrWrongState
		}
		c.At = at
		return nil
	})
}

func (s *DeliveryService) courierOrder(cid CourierID, id OrderID) (*Order, *Courier, error) {
	o, c := s.orders[id], s.couriers[cid]
	if o == nil || c == nil || o.Courier != cid {
		return nil, nil, ErrNotFound
	}
	return o, c, nil
}

// Decline gives the order back before pickup. The order never goes to this
// courier again.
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

func (s *DeliveryService) PickUp(cid CourierID, id OrderID) error {
	return s.locked(func(fx *effects) error {
		o, c, err := s.courierOrder(cid, id)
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

func (s *DeliveryService) Deliver(cid CourierID, id OrderID) error {
	return s.locked(func(fx *effects) error {
		o, c, err := s.courierOrder(cid, id)
		if err != nil {
			return err
		}
		switch o.State {
		case Delivered:
			return nil // a retry
		case PickedUp:
		default:
			return ErrWrongState
		}
		o.State = Delivered
		s.free(c)
		fx.add(s.tell(Event{Kind: OrderDelivered, Order: id, Customer: o.Customer}))
		return nil
	})
}

func (s *DeliveryService) free(c *Courier) {
	c.Status, c.Order = Available, ""
}

// ---- Dispatch ----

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

// ---- Reads ----

func (s *DeliveryService) Order(id OrderID) (OrderView, error) {
	var v OrderView
	err := s.locked(func(*effects) error {
		o := s.orders[id]
		if o == nil {
			return ErrNotFound
		}
		v = OrderView{ID: o.ID, State: o.State, Lines: slices.Clone(o.Lines), Bill: o.Bill,
			Courier: o.Courier, ReadyAt: o.ReadyAt, CancelledBy: o.CancelledBy, Refund: o.Refund}
		return nil
	})
	return v, err
}

func (s *DeliveryService) CourierStatus(cid CourierID) (CourierStatus, OrderID, error) {
	var st CourierStatus
	var o OrderID
	err := s.locked(func(*effects) error {
		c := s.couriers[cid]
		if c == nil {
			return ErrNotFound
		}
		st, o = c.Status, c.Order
		return nil
	})
	return st, o, err
}
