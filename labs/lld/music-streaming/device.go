package musicstreaming

import "time"

// Connect puts a device online. A device that comes back is Online, not Active.
func (s *Service) Connect(u UserID, dev DeviceID, name string) error {
	return s.locked(u, func(ss *Session, now time.Time, fx *effects) error {
		d := ss.devices[dev]
		if d == nil {
			d = &Device{ID: dev, Name: name}
			ss.devices[dev] = d
		}
		d.Online, d.seen = true, now
		s.changed(ss, now, fx) // the device gets the current state
		return nil
	})
}

// Heartbeat tells the session that the device is still there. An offline
// device gets ErrUnknownDevice and must Connect again.
func (s *Service) Heartbeat(u UserID, dev DeviceID) error {
	return s.locked(u, func(ss *Session, now time.Time, _ *effects) error {
		d, err := ss.device(dev)
		if err != nil {
			return err
		}
		d.seen = now
		return nil
	})
}

// Disconnect puts a device offline at once, for example when the app closes.
func (s *Service) Disconnect(u UserID, dev DeviceID) error {
	return s.locked(u, func(ss *Session, now time.Time, fx *effects) error {
		d, err := ss.device(dev)
		if err != nil {
			return nil // already offline
		}
		s.drop(ss, d, now, fx)
		s.changed(ss, now, fx)
		return nil
	})
}

// SweepDevices runs from a ticker. It puts each device with no heartbeat for
// DeviceTimeout offline.
func (s *Service) SweepDevices() {
	s.mu.RLock()
	all := make([]*Session, 0, len(s.sessions))
	for _, ss := range s.sessions {
		all = append(all, ss)
	}
	s.mu.RUnlock()
	for _, ss := range all {
		s.with(ss, func(ss *Session, now time.Time, fx *effects) error {
			lost := false
			for _, d := range ss.devices {
				if d.Online && now.Sub(d.seen) > s.cfg.DeviceTimeout {
					s.drop(ss, d, d.seen, fx)
					lost = true
				}
			}
			if lost {
				s.changed(ss, now, fx)
			}
			return nil
		})
	}
}

// drop puts a device offline. If it was the active device, the play clock
// stops at time at, when the session last heard from the device, and the
// session pauses.
func (s *Service) drop(ss *Session, d *Device, at time.Time, fx *effects) {
	d.Online = false
	if ss.active != d.ID {
		return
	}
	ss.active = ""
	if ss.state == Playing || ss.state == Buffering {
		s.checkpoint(ss, at, fx)
		ss.state, ss.reason = Paused, DeviceLost
	}
}

// Transfer makes another online device the active device. The new device
// loads the current play at the current position.
func (s *Service) Transfer(u UserID, dev, to DeviceID) error {
	return s.locked(u, func(ss *Session, now time.Time, fx *effects) error {
		if _, err := ss.device(dev); err != nil {
			return err
		}
		target, err := ss.device(to)
		if err != nil {
			return err
		}
		if ss.active == target.ID {
			return nil
		}
		s.checkpoint(ss, now, fx)
		ss.active = target.ID
		if ss.state == Playing {
			ss.state = Buffering // the play clock waits for the new device
		}
		s.changed(ss, now, fx)
		return nil
	})
}

// Report applies an event from the active device. An event from another
// device, or about an old play, gets ErrStale and changes nothing.
func (s *Service) Report(u UserID, ev DeviceEvent) error {
	return s.locked(u, func(ss *Session, now time.Time, fx *effects) error {
		d, err := ss.device(ev.Device)
		if err != nil {
			return err
		}
		if ss.active != d.ID || ss.state == Idle || ev.Play != ss.play {
			return ErrStale
		}
		d.seen = now // an event also shows that the device is there
		switch {
		case ev.Kind == BufferReady && ss.state == Buffering:
			ss.state, ss.since, ss.failures = Playing, now, 0
		case ev.Kind == BufferEmpty && ss.state == Playing:
			s.checkpoint(ss, now, fx)
			ss.state = Buffering
		case ev.Kind == TrackEnded && (ss.state == Playing || ss.state == Buffering):
			s.checkpoint(ss, now, fx)
			_, ok := ss.order.Ended()
			s.advance(ss, ok)
		case ev.Kind == LoadFailed && ss.state == Buffering:
			ss.failures++
			if ss.failures >= s.cfg.MaxLoadFailures {
				ss.state, ss.reason = Paused, TooManyFailures
			} else {
				_, ok := ss.order.Next() // not a user skip
				s.advance(ss, ok)
			}
		default:
			return nil // a legal event that changes nothing in this state
		}
		s.changed(ss, now, fx)
		return nil
	})
}
