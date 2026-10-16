package fooddelivery

import (
	"errors"
	"math"
	"time"
)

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

var (
	ErrNotFound        = errors.New("not found")
	ErrWrongState      = errors.New("not allowed in this state")
	ErrClosed          = errors.New("restaurant is closed")
	ErrUnavailable     = errors.New("item is not available")
	ErrOtherRestaurant = errors.New("cart holds items from another restaurant")
	ErrEmptyCart       = errors.New("cart is empty")
	ErrPaymentFailed   = errors.New("payment failed")
	ErrNotReady        = errors.New("food is not ready")
	ErrBusy            = errors.New("courier holds an order")
)

func dist(a, b Point) float64 {
	return math.Hypot(float64(a.X-b.X), float64(a.Y-b.Y))
}
