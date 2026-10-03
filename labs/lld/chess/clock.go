package chess

import "time"

// TimeSource is called by Game; implemented by RealTime and, in tests, fakeTime.
// It gives the time and starts the flag timer.
type TimeSource interface {
	Now() time.Time
	AfterFunc(d time.Duration, f func()) Timer
}

// Timer is called by Game to stop an old flag timer; implemented by *time.Timer.
type Timer interface {
	Stop() bool
}

// RealTime is the production TimeSource: time.Now and time.AfterFunc.
type RealTime struct{}

func (RealTime) Now() time.Time                            { return time.Now() }
func (RealTime) AfterFunc(d time.Duration, f func()) Timer { return time.AfterFunc(d, f) }

// ClockState is the lifecycle state of a GameClock.
type ClockState uint8

const (
	ClockReady   ClockState = iota // both sides have the base time; no time runs
	ClockRunning                   // the time of one side runs
	ClockFlagged                   // the running side reached zero
	ClockStopped                   // the game ended another way; both times are frozen
)

// GameClock tracks the time of both sides. It reads no time itself: Game reads
// the time once for each action and passes it in, so one action sees one instant.
type GameClock struct {
	state     ClockState
	inc       time.Duration
	left      [2]time.Duration // time left for each side at the start of its current turn
	running   Color            // the side whose time runs; NoColor unless ClockRunning
	turnStart time.Time
}

func NewGameClock(tc TimeControl) *GameClock {
	return &GameClock{inc: tc.Increment, left: [2]time.Duration{tc.Base, tc.Base}, running: NoColor}
}

// Start runs side's time from now.
func (c *GameClock) Start(side Color, now time.Time) {
	c.state, c.running, c.turnStart = ClockRunning, side, now
}

// Left returns the time side has at now. Only the running side's time goes down.
func (c *GameClock) Left(side Color, now time.Time) time.Duration {
	if c.state != ClockRunning || side != c.running {
		return c.left[side]
	}
	return max(c.left[side]-now.Sub(c.turnStart), 0)
}

// Deadline returns the instant the running side reaches zero.
func (c *GameClock) Deadline() time.Time {
	return c.turnStart.Add(c.left[c.running])
}

// Flag moves the clock to ClockFlagged when the running side has no time left at now.
// It returns false and changes nothing when time is left.
func (c *GameClock) Flag(now time.Time) bool {
	if c.state != ClockRunning || c.Left(c.running, now) > 0 {
		return false
	}
	c.left[c.running], c.state = 0, ClockFlagged
	return true
}

// Press ends the running side's turn: charge the time used, add the increment,
// and run the other side. Game calls Flag first, so the side still has time left.
func (c *GameClock) Press(now time.Time) {
	side := c.running
	c.left[side] += c.inc - now.Sub(c.turnStart)
	c.running, c.turnStart = side.Other(), now
}

// Stop freezes both times when the game ends by any reason except time.
func (c *GameClock) Stop(now time.Time) {
	if c.state == ClockRunning {
		c.left[c.running] = c.Left(c.running, now)
	}
	if c.state != ClockFlagged {
		c.state, c.running = ClockStopped, NoColor
	}
}
