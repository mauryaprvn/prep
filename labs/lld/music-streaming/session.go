package musicstreaming

import (
	"sync"
	"time"
)

// Session is the playback of one user. Its mutex guards every field
// except user, which never changes.
type Session struct {
	mu      sync.Mutex
	user    User
	devices map[DeviceID]*Device
	active  DeviceID // the device that plays the audio; empty when none

	state    PlayerState
	reason   PauseReason
	shuffle  bool
	repeat   RepeatMode
	order    *PlayOrder    // nil when Idle
	play     PlayID        // the current play; empty when Idle
	offset   time.Duration // the position when the play clock last stopped or moved
	since    time.Time     // when the play clock last started; used only in Playing
	listened time.Duration // listened time of the current play, up to since
	counted  bool          // the current play went to PlayLog
	failures int           // load failures in a row
	skips    []time.Time   // user skips in the last SkipWindow, oldest first
	plays    int           // plays started; makes PlayIDs
	version  int64
}

// Device is one app of one user.
type Device struct {
	ID     DeviceID
	Name   string
	Online bool
	seen   time.Time // server time of the last connect, heartbeat or event
}

// device returns the device if it is connected.
func (ss *Session) device(id DeviceID) (*Device, error) {
	d := ss.devices[id]
	if d == nil || !d.Online {
		return nil, ErrUnknownDevice
	}
	return d, nil
}

// current checks that dev is connected and that play is the current play.
func (ss *Session) current(dev DeviceID, play PlayID) (*Device, error) {
	d, err := ss.device(dev)
	if err != nil {
		return nil, err
	}
	if ss.state == Idle {
		return nil, ErrWrongState
	}
	if play != ss.play {
		return nil, ErrStale
	}
	return d, nil
}

// claim makes d the active device when the user has none.
func (ss *Session) claim(d *Device) {
	if ss.active == "" {
		ss.active = d.ID
	}
}

func (ss *Session) status(d *Device) DeviceStatus {
	switch {
	case !d.Online:
		return Offline
	case ss.active == d.ID:
		return Active
	default:
		return Online
	}
}

func (ss *Session) duration() time.Duration { return ss.order.Current().Track.Duration }

// position is the position of the current play at now. The play clock runs
// only in Playing, so no timer moves it.
func (ss *Session) position(now time.Time) time.Duration {
	if ss.state != Playing {
		return ss.offset
	}
	return min(ss.offset+max(0, now.Sub(ss.since)), ss.duration())
}

// allowSkip records a user skip at now if the plan allows one more skip in
// the sliding window.
func (ss *Session) allowSkip(now time.Time) bool {
	p := ss.user.Plan
	if p.SkipLimit == 0 {
		return true
	}
	cut := now.Add(-p.SkipWindow)
	i := 0
	for i < len(ss.skips) && !ss.skips[i].After(cut) {
		i++
	}
	ss.skips = ss.skips[i:]
	if len(ss.skips) >= p.SkipLimit {
		return false
	}
	ss.skips = append(ss.skips, now)
	return true
}

func (ss *Session) idle() {
	ss.order, ss.play, ss.offset = nil, "", 0
	ss.state, ss.reason = Idle, NoReason
}
