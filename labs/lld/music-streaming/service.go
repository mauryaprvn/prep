package musicstreaming

import (
	"cmp"
	"fmt"
	"slices"
	"sync"
	"time"
)

// Service owns one Session for each user. Each session has its own lock,
// because two users share no playback state.
type Service struct {
	mu       sync.RWMutex // guards the sessions map only
	sessions map[UserID]*Session

	cfg       Config
	clock     Clock
	rnd       Rand
	catalog   Catalog
	playlists Playlists
	access    Access
	notify    Notifier
	log       PlayLog
}

// Deps holds the ports. NewService gets all of them; no method creates one.
type Deps struct {
	Clock     Clock
	Rand      Rand
	Catalog   Catalog
	Playlists Playlists
	Access    Access
	Notifier  Notifier
	PlayLog   PlayLog
}

func NewService(cfg Config, d Deps) *Service {
	return &Service{
		sessions: map[UserID]*Session{},
		cfg:      cfg, clock: d.Clock, rnd: d.Rand, catalog: d.Catalog,
		playlists: d.Playlists, access: d.Access, notify: d.Notifier, log: d.PlayLog,
	}
}

func (s *Service) AddUser(u User) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.sessions[u.ID] == nil {
		s.sessions[u.ID] = &Session{user: u, devices: map[DeviceID]*Device{}}
	}
}

// effects holds calls that must run after the session lock is released.
type effects []func()

func (fx *effects) add(f func()) { *fx = append(*fx, f) }

func (s *Service) session(u UserID) *Session {
	s.mu.RLock()
	defer s.mu.RUnlock()
	return s.sessions[u]
}

// locked runs fn under the session lock of u, then runs the effects that fn added.
func (s *Service) locked(u UserID, fn func(ss *Session, now time.Time, fx *effects) error) error {
	ss := s.session(u)
	if ss == nil {
		return ErrNotFound
	}
	return s.with(ss, fn)
}

func (s *Service) with(ss *Session, fn func(ss *Session, now time.Time, fx *effects) error) error {
	var fx effects
	ss.mu.Lock()
	err := fn(ss, s.clock.Now(), &fx)
	ss.mu.Unlock()
	for _, f := range fx {
		f()
	}
	return err
}

// Play starts the track at position start of an album or a playlist.
func (s *Service) Play(u UserID, dev DeviceID, ref ContextRef, start int) error {
	ss := s.session(u)
	if ss == nil {
		return ErrNotFound
	}
	ctx, idx, err := s.resolve(ss.user, ref, start) // catalog calls; no lock held
	if err != nil {
		return err
	}
	return s.with(ss, func(ss *Session, now time.Time, fx *effects) error {
		d, err := ss.device(dev)
		if err != nil {
			return err
		}
		ss.claim(d)
		s.checkpoint(ss, now, fx)
		ss.order = NewPlayOrder(ctx, idx, ss.shuffle, ss.repeat, s.rnd)
		ss.failures = 0
		s.start(ss)
		s.changed(ss, now, fx)
		return nil
	})
}

func (s *Service) Pause(u UserID, dev DeviceID) error {
	return s.locked(u, func(ss *Session, now time.Time, fx *effects) error {
		if _, err := ss.device(dev); err != nil {
			return err
		}
		switch ss.state {
		case Idle:
			return ErrWrongState
		case Paused:
			return nil
		}
		s.checkpoint(ss, now, fx)
		ss.state, ss.reason = Paused, ByUser
		s.changed(ss, now, fx)
		return nil
	})
}

// Resume asks the active device to play from the frozen position. The play
// clock starts when the device reports BufferReady.
func (s *Service) Resume(u UserID, dev DeviceID) error {
	return s.locked(u, func(ss *Session, now time.Time, fx *effects) error {
		d, err := ss.device(dev)
		if err != nil {
			return err
		}
		switch ss.state {
		case Idle:
			return ErrWrongState
		case Playing, Buffering:
			return nil
		}
		ss.claim(d)
		ss.state, ss.reason, ss.failures = Buffering, NoReason, 0
		s.changed(ss, now, fx)
		return nil
	})
}

func (s *Service) Seek(u UserID, dev DeviceID, play PlayID, pos time.Duration) error {
	return s.locked(u, func(ss *Session, now time.Time, fx *effects) error {
		if _, err := ss.current(dev, play); err != nil {
			return err
		}
		if pos < 0 || pos >= ss.duration() {
			return ErrBadPosition
		}
		s.checkpoint(ss, now, fx)
		ss.offset = pos
		s.changed(ss, now, fx)
		return nil
	})
}

// Next skips the play named by play. A second Next for the same play gets
// ErrStale, so two devices that press Next together skip one track.
func (s *Service) Next(u UserID, dev DeviceID, play PlayID) error {
	return s.locked(u, func(ss *Session, now time.Time, fx *effects) error {
		d, err := ss.current(dev, play)
		if err != nil {
			return err
		}
		if !ss.allowSkip(now) {
			return ErrSkipLimit
		}
		ss.claim(d)
		s.checkpoint(ss, now, fx)
		_, ok := ss.order.Next()
		s.advance(ss, ok)
		s.changed(ss, now, fx)
		return nil
	})
}

// Previous restarts the current track after RestartAfter. Before that, it
// goes back one track in the play order. It is never a skip.
func (s *Service) Previous(u UserID, dev DeviceID, play PlayID) error {
	return s.locked(u, func(ss *Session, now time.Time, fx *effects) error {
		d, err := ss.current(dev, play)
		if err != nil {
			return err
		}
		ss.claim(d)
		s.checkpoint(ss, now, fx)
		if ss.offset > s.cfg.RestartAfter {
			ss.offset = 0 // the same play, from the start
		} else if _, ok := ss.order.Previous(); ok {
			s.start(ss)
		} else {
			ss.offset = 0 // the first track of the cycle
		}
		s.changed(ss, now, fx)
		return nil
	})
}

// AddToQueue puts a track at the end of the user queue.
func (s *Service) AddToQueue(u UserID, dev DeviceID, id TrackID) error {
	ss := s.session(u)
	if ss == nil {
		return ErrNotFound
	}
	t, ok := s.catalog.Tracks([]TrackID{id})[id] // no lock held
	if !ok {
		return ErrNotFound
	}
	if err := s.access.Check(ss.user, t); err != nil {
		return err
	}
	return s.with(ss, func(ss *Session, now time.Time, fx *effects) error {
		if _, err := ss.device(dev); err != nil {
			return err
		}
		if ss.state == Idle {
			return ErrWrongState
		}
		ss.order.Add(t)
		s.changed(ss, now, fx)
		return nil
	})
}

func (s *Service) SetShuffle(u UserID, dev DeviceID, on bool) error {
	return s.locked(u, func(ss *Session, now time.Time, fx *effects) error {
		if _, err := ss.device(dev); err != nil {
			return err
		}
		if ss.shuffle == on {
			return nil
		}
		ss.shuffle = on
		if ss.order != nil {
			ss.order.SetShuffle(on)
		}
		s.changed(ss, now, fx)
		return nil
	})
}

func (s *Service) SetRepeat(u UserID, dev DeviceID, m RepeatMode) error {
	return s.locked(u, func(ss *Session, now time.Time, fx *effects) error {
		if _, err := ss.device(dev); err != nil {
			return err
		}
		if ss.repeat == m {
			return nil
		}
		ss.repeat = m
		if ss.order != nil {
			ss.order.SetRepeat(m)
		}
		s.changed(ss, now, fx)
		return nil
	})
}

// State returns a copy of the user's playback.
func (s *Service) State(u UserID) (StateView, error) {
	var v StateView
	err := s.locked(u, func(ss *Session, now time.Time, _ *effects) error {
		v = s.view(ss, now)
		return nil
	})
	return v, err
}

// resolve builds the context for ref without the session lock. start is a
// position in the album or the playlist. The returned index is its position
// in the context, which holds only the tracks that the user may play.
func (s *Service) resolve(u User, ref ContextRef, start int) (Context, int, error) {
	var ids []TrackID
	switch ref.Kind {
	case AlbumContext:
		a, err := s.catalog.Album(AlbumID(ref.ID))
		if err != nil {
			return Context{}, 0, err
		}
		ids = a.Tracks
	case PlaylistContext:
		var err error
		if ids, err = s.playlists.Tracks(PlaylistID(ref.ID)); err != nil {
			return Context{}, 0, err
		}
	default:
		return Context{}, 0, ErrNotFound
	}
	if start < 0 || start >= len(ids) {
		return Context{}, 0, ErrNotFound
	}
	found := s.catalog.Tracks(ids)
	ctx, idx := Context{Ref: ref}, -1
	for i, id := range ids {
		t, ok := found[id]
		err := ErrNotFound
		if ok {
			err = s.access.Check(u, t)
		}
		if err != nil {
			if i == start {
				return Context{}, 0, err
			}
			continue // the track does not go into the context
		}
		if i == start {
			idx = len(ctx.Tracks)
		}
		ctx.Tracks = append(ctx.Tracks, t)
	}
	return ctx, idx, nil
}

// checkpoint moves the time since the play clock started into the position
// and the listened time, then counts the play once it reaches CountAfter.
// It changes nothing unless the state is Playing.
func (s *Service) checkpoint(ss *Session, t time.Time, fx *effects) {
	if ss.state != Playing {
		return
	}
	run := max(0, min(t.Sub(ss.since), ss.duration()-ss.offset))
	ss.offset += run
	ss.listened += run
	ss.since = t
	if !ss.counted && ss.listened >= s.cfg.CountAfter {
		ss.counted = true
		e := PlayEvent{User: ss.user.ID, Play: ss.play, Track: ss.order.Current().Track.ID,
			Context: ss.order.Context().Ref, Listened: ss.listened}
		fx.add(func() { s.log.Record(e) })
	}
}

// start begins a new play of the current item from position 0. The play
// waits in Buffering until the active device reports BufferReady.
func (s *Service) start(ss *Session) {
	ss.plays++
	ss.play = PlayID(fmt.Sprintf("play-%d", ss.plays))
	ss.offset, ss.listened, ss.counted = 0, 0, false
	ss.state, ss.reason = Buffering, NoReason
}

// advance starts the new current item, or goes Idle when the order ended.
func (s *Service) advance(ss *Session, ok bool) {
	if ok {
		s.start(ss)
	} else {
		ss.idle()
	}
}

// changed adds 1 to the version and pushes a copy of the state to every
// online device after the unlock.
func (s *Service) changed(ss *Session, now time.Time, fx *effects) {
	ss.version++
	v := s.view(ss, now)
	for _, d := range ss.devices {
		if d.Online {
			id := d.ID
			fx.add(func() { s.notify.Push(ss.user.ID, id, v) })
		}
	}
}

func (s *Service) view(ss *Session, now time.Time) StateView {
	v := StateView{
		Version: ss.version, State: ss.state, Reason: ss.reason, Device: ss.active,
		PositionAt: now, Shuffle: ss.shuffle, Repeat: ss.repeat,
	}
	if ss.order != nil {
		v.Context = ss.order.Context().Ref
		v.Track = ss.order.Current().Track.ID
		v.Play = ss.play
		v.Position = ss.position(now)
		v.UpNext = ss.order.UpNext(s.cfg.UpNextLen)
	}
	for _, d := range ss.devices {
		v.Devices = append(v.Devices, DeviceView{d.ID, d.Name, ss.status(d)})
	}
	slices.SortFunc(v.Devices, func(a, b DeviceView) int { return cmp.Compare(a.ID, b.ID) })
	return v
}
