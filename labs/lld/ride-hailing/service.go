package ridehailing

import (
	"fmt"
	"math"
	"sync"
	"time"
)

// Ride is one trip request, from the quote to the payment.
type Ride struct {
	ID      RideID
	Rider   RiderID
	Quote   Quote // locked terms: pickup, drop, vehicle and surge
	State   RideState
	Driver  DriverID // the assigned driver, from Assigned on
	Fare    Fare
	Charge  Money // the amount due: the fare or a cancel fee
	Payment PaymentStatus

	offer          *Offer            // the open offer while Matching
	declined       map[DriverID]bool // drivers that this ride must not get again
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
// No method holds the lock during a call to the maps service, the payment
// provider or the notifier.
type RideService struct {
	mu      sync.Mutex
	rides   map[RideID]*Ride
	drivers map[DriverID]*Driver
	riders  map[RiderID]*Rider
	quotes  map[string]Quote
	byQuote map[string]RideID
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

// Deps holds the ports. NewRideService wires them once; no method creates one.
type Deps struct {
	Clock   Clock
	Index   DriverIndex
	Matcher Matcher
	Routes  RouteEstimator
	Pricer  Pricer
	Surge   SurgePolicy
	Pay     PaymentGateway
	Notify  Notifier
}

func NewRideService(cfg Config, d Deps) *RideService {
	return &RideService{
		rides: make(map[RideID]*Ride), drivers: make(map[DriverID]*Driver),
		riders: make(map[RiderID]*Rider), quotes: make(map[string]Quote), byQuote: make(map[string]RideID),
		cfg: cfg, clock: d.Clock, index: d.Index, matcher: d.Matcher, routes: d.Routes,
		pricer: d.Pricer, surge: d.Surge, pay: d.Pay, notify: d.Notify,
	}
}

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

func (s *RideService) next(prefix string) string {
	s.seq++
	return fmt.Sprintf("%s-%d", prefix, s.seq)
}

func (s *RideService) tell(e Event) func() { return func() { s.notify.Notify(e) } }

// ---- Drivers ----

func (s *RideService) AddDriver(id DriverID, v VehicleType) {
	s.locked(func(*effects) error {
		if s.drivers[id] == nil {
			s.drivers[id] = &Driver{ID: id, Vehicle: v}
		}
		return nil
	})
}

func (s *RideService) GoOnline(id DriverID, at Point) error {
	return s.locked(func(*effects) error {
		d := s.drivers[id]
		if d == nil {
			return ErrNotFound
		}
		if d.Status != Offline {
			return nil
		}
		d.Status, d.At, d.seen = Available, at, s.clock.Now()
		s.index.Upsert(id, d.Vehicle, at, true)
		return nil
	})
}

// GoOffline removes the driver from the search. An open offer counts as a decline.
func (s *RideService) GoOffline(id DriverID) error {
	return s.locked(func(fx *effects) error {
		d := s.drivers[id]
		if d == nil {
			return ErrNotFound
		}
		switch d.Status {
		case OnRide:
			return ErrBusy
		case Offered:
			s.releaseOffer(s.rides[d.Ride], fx)
		}
		d.Status = Offline
		s.index.Remove(id)
		return nil
	})
}

// UpdateLocation keeps the newest ping from each device. While the driver is
// OnTrip, each kept ping adds the straight line from the last position to the meter.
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

// SweepStale takes Available drivers offline when their app sent no ping for
// StaleAfter. A ticker calls it every few seconds.
func (s *RideService) SweepStale() {
	s.locked(func(*effects) error {
		now := s.clock.Now()
		for _, d := range s.drivers {
			if d.Status == Available && now.Sub(d.seen) > s.cfg.StaleAfter {
				d.Status = Offline
				s.index.Remove(d.ID)
			}
		}
		return nil
	})
}

// ---- Riders ----

// Quote prices a trip and holds the price for QuoteTTL. It calls the maps
// service before it takes the lock.
func (s *RideService) Quote(rider RiderID, pickup, drop Point, v VehicleType) (Quote, error) {
	route, err := s.routes.Estimate(pickup, drop)
	if err != nil {
		return Quote{}, err
	}
	surge := s.surge.Multiplier(pickup)
	q := Quote{Rider: rider, Pickup: pickup, Drop: drop, Vehicle: v, SurgeBP: surge,
		Estimate: s.pricer.Price(v, route, surge)}
	s.locked(func(*effects) error {
		q.ID = s.next("quote")
		q.ExpiresAt = s.clock.Now().Add(s.cfg.QuoteTTL)
		s.quotes[q.ID] = q
		return nil
	})
	return q, nil
}

// RequestRide opens a ride from a quote. The quote ID is the idempotency key:
// a retry with the same quote returns the same ride and starts no second search.
func (s *RideService) RequestRide(quoteID string) (RideID, error) {
	var id RideID
	err := s.locked(func(fx *effects) error {
		if id = s.byQuote[quoteID]; id != "" {
			return nil
		}
		q, ok := s.quotes[quoteID]
		if !ok {
			return ErrNotFound
		}
		now := s.clock.Now()
		if now.After(q.ExpiresAt) {
			return ErrQuoteExpired
		}
		rider := s.rider(q.Rider)
		if rider.Active != "" {
			return ErrActiveRide
		}
		r := &Ride{ID: RideID(s.next("ride")), Rider: q.Rider, Quote: q, State: Matching,
			declined: make(map[DriverID]bool), deadline: now.Add(s.cfg.MatchDeadline)}
		s.rides[r.ID], s.byQuote[quoteID], rider.Active = r, r.ID, r.ID
		id = r.ID
		fx.add(func() { s.dispatch(r.ID) })
		return nil
	})
	return id, err
}

func (s *RideService) rider(id RiderID) *Rider {
	if s.riders[id] == nil {
		s.riders[id] = &Rider{ID: id}
	}
	return s.riders[id]
}

// ---- Offers ----

// AcceptOffer assigns the driver to the ride. It returns ErrOfferGone when the
// offer is closed, also when the deadline passed and the timer has not run yet.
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

// DeclineOffer frees the driver and sends the ride to the next driver.
// A decline of a closed offer changes nothing.
func (s *RideService) DeclineOffer(id DriverID, o OfferID) error {
	return s.locked(func(fx *effects) error {
		d := s.drivers[id]
		if d == nil {
			return ErrNotFound
		}
		if r := s.rides[d.Ride]; r != nil && r.offer != nil && r.offer.ID == o {
			s.releaseOffer(r, fx)
		}
		return nil
	})
}

// ---- Trip ----

// assigned returns the ride and its assigned driver.
func (s *RideService) assigned(id DriverID, rideID RideID) (*Ride, *Driver, error) {
	r, d := s.rides[rideID], s.drivers[id]
	if r == nil || d == nil || r.Driver != id {
		return nil, nil, ErrNotFound
	}
	return r, d, nil
}

func (s *RideService) Arrive(id DriverID, rideID RideID) error {
	return s.locked(func(fx *effects) error {
		r, d, err := s.assigned(id, rideID)
		switch {
		case err != nil:
			return err
		case r.State == Arrived:
			return nil
		case r.State != Assigned:
			return ErrWrongState
		case dist(d.At, r.Quote.Pickup) > s.cfg.ArriveRadius:
			return ErrTooFar
		}
		r.State, r.arrivedAt = Arrived, s.clock.Now()
		fx.add(s.tell(Event{Kind: DriverArrived, Ride: r.ID, Rider: r.Rider}))
		return nil
	})
}

func (s *RideService) StartTrip(id DriverID, rideID RideID) error {
	return s.locked(func(fx *effects) error {
		r, _, err := s.assigned(id, rideID)
		switch {
		case err != nil:
			return err
		case r.State == OnTrip:
			return nil
		case r.State != Arrived:
			return ErrWrongState
		}
		r.State, r.startedAt, r.meters = OnTrip, s.clock.Now(), 0
		fx.add(s.tell(Event{Kind: TripStarted, Ride: r.ID, Rider: r.Rider}))
		return nil
	})
}

// EndTrip prices the trip from the meter and the locked surge, frees the
// driver, and charges the rider after the lock is released.
func (s *RideService) EndTrip(id DriverID, rideID RideID) (Fare, error) {
	var fare Fare
	err := s.locked(func(fx *effects) error {
		r, d, err := s.assigned(id, rideID)
		switch {
		case err != nil:
			return err
		case r.State == Completed:
			fare = r.Fare
			return nil
		case r.State != OnTrip:
			return ErrWrongState
		}
		route := Route{Meters: int(math.Round(r.meters)), Duration: s.clock.Now().Sub(r.startedAt)}
		r.Fare = s.pricer.Price(r.Quote.Vehicle, route, r.Quote.SurgeBP)
		r.State = Completed
		s.close(r, d)
		s.bill(r, r.Fare.Total, fx)
		fx.add(s.tell(Event{Kind: TripEnded, Ride: r.ID, Rider: r.Rider}))
		fare = r.Fare
		return nil
	})
	return fare, err
}

// ---- Cancel ----

// CancelByRider ends the ride. It is free while Matching and for FreeCancel
// after assignment. After that it costs the cancel fee.
func (s *RideService) CancelByRider(rider RiderID, rideID RideID) error {
	return s.locked(func(fx *effects) error {
		r := s.rides[rideID]
		if r == nil || r.Rider != rider {
			return ErrNotFound
		}
		switch r.State {
		case Cancelled, NoDriverFound:
			return nil
		case OnTrip, Completed:
			return ErrWrongState // the driver ends the trip instead
		case Matching:
			if o := r.offer; o != nil {
				r.offer = nil
				s.free(s.drivers[o.Driver])
				fx.add(s.tell(Event{Kind: OfferClosed, Ride: r.ID, Driver: o.Driver, Offer: o.ID}))
			}
			r.State = Cancelled
			s.close(r, nil)
		case Assigned, Arrived:
			r.State = Cancelled
			s.close(r, s.drivers[r.Driver])
			if s.clock.Now().Sub(r.assignedAt) > s.cfg.FreeCancel {
				s.bill(r, s.pricer.CancelFee(r.Quote.Vehicle), fx)
			}
			fx.add(s.tell(Event{Kind: RideCancelled, Ride: r.ID, Driver: r.Driver}))
		}
		return nil
	})
}

// CancelByDriver ends the driver's part in the ride. After NoShowWait at the
// pickup, the ride ends and the rider pays the cancel fee. Before that, the
// ride goes back to Matching and is never offered to this driver again.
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

// ---- Shared steps, called with the lock held ----

// free makes a driver Available and visible to the search again.
func (s *RideService) free(d *Driver) {
	d.Status, d.Ride = Available, ""
	s.index.Upsert(d.ID, d.Vehicle, d.At, true)
}

// close ends the hold that a finished ride has on its driver and its rider.
func (s *RideService) close(r *Ride, d *Driver) {
	if d != nil {
		s.free(d)
	}
	s.riders[r.Rider].Active = ""
}

// bill records an amount due and charges it after the lock is released.
func (s *RideService) bill(r *Ride, amount Money, fx *effects) {
	r.Charge, r.Payment = amount, Due
	fx.add(func() { s.charge(r.ID) })
}

// ---- Payment ----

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

// RetryPayments charges every ride that is still Due. A ticker calls it.
func (s *RideService) RetryPayments() {
	var due []RideID
	s.locked(func(*effects) error {
		for id, r := range s.rides {
			if r.Payment == Due {
				due = append(due, id)
			}
		}
		return nil
	})
	for _, id := range due {
		s.charge(id)
	}
}

// ---- Reads ----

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

func (s *RideService) Ride(id RideID) (RideView, error) {
	var v RideView
	err := s.locked(func(*effects) error {
		r := s.rides[id]
		if r == nil {
			return ErrNotFound
		}
		v = RideView{ID: r.ID, State: r.State, Driver: r.Driver, Fare: r.Fare, Charge: r.Charge, Payment: r.Payment}
		if r.offer != nil {
			v.Offer = *r.offer
		}
		return nil
	})
	return v, err
}

func (s *RideService) DriverStatus(id DriverID) (DriverStatus, RideID, error) {
	var st DriverStatus
	var ride RideID
	err := s.locked(func(*effects) error {
		d := s.drivers[id]
		if d == nil {
			return ErrNotFound
		}
		st, ride = d.Status, d.Ride
		return nil
	})
	return st, ride, err
}
