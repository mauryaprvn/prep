package fooddelivery

import "time"

// Clock is called by DeliveryService; implemented by RealClock.
type Clock interface {
	Now() time.Time
}

// RealClock is the Clock over the time package.
type RealClock struct{}

func (RealClock) Now() time.Time { return time.Now() }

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
