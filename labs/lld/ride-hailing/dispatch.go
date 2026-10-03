package ridehailing

import "maps"

// dispatch offers the ride to the best free driver. The search runs without
// the lock, because it calls the maps service. The reservation runs under the
// lock and checks the driver again, because the search result can be stale.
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
	ranked := s.matcher.Rank(pickup, v, skip)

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

func (s *RideService) retry(id RideID) {
	s.locked(func(*effects) error {
		if r := s.rides[id]; r != nil {
			r.retryScheduled = false
		}
		return nil
	})
	s.dispatch(id)
}

// offer reserves d for r until the offer expires. The timer is never
// cancelled: expire ignores it when the offer is already closed.
func (s *RideService) offer(r *Ride, d *Driver, fx *effects) {
	o := &Offer{ID: OfferID(s.next("offer")), Ride: r.ID, Driver: d.ID,
		ExpiresAt: s.clock.Now().Add(s.cfg.OfferTimeout)}
	r.offer = o
	d.Status, d.Ride = Offered, r.ID
	s.index.Upsert(d.ID, d.Vehicle, d.At, false)
	s.clock.AfterFunc(s.cfg.OfferTimeout, func() { s.expire(r.ID, o.ID) })
	fx.add(s.tell(Event{Kind: OfferSent, Ride: r.ID, Driver: d.ID, Offer: o.ID}))
}

// expire runs when an offer's timer fires.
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
