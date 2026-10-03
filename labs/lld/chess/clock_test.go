package chess

import (
	"errors"
	"testing"
	"time"
)

var blitz = TimeControl{Base: 3 * time.Minute, Increment: 2 * time.Second}

func TestGameClockArithmetic(t *testing.T) {
	t0 := time.Date(2026, 10, 3, 12, 0, 0, 0, time.UTC)
	c := NewGameClock(blitz)
	c.Start(White, t0)
	c.Press(t0.Add(10 * time.Second)) // White used 10 s
	if got := c.Left(White, t0.Add(30*time.Second)); got != 2*time.Minute+52*time.Second {
		t.Fatalf("White left = %v, want 2m52s", got)
	}
	if got := c.Left(Black, t0.Add(30*time.Second)); got != 2*time.Minute+40*time.Second {
		t.Fatalf("Black left = %v, want 2m40s: 20 s used so far", got)
	}
	if want := t0.Add(10*time.Second + 3*time.Minute); !c.Deadline().Equal(want) {
		t.Fatalf("deadline = %v, want %v", c.Deadline(), want)
	}
	if c.Flag(c.Deadline().Add(-time.Nanosecond)) {
		t.Fatal("flagged before the deadline")
	}
	if !c.Flag(c.Deadline()) || c.state != ClockFlagged || c.left[Black] != 0 {
		t.Fatal("must flag at the deadline")
	}
	c.Stop(t0.Add(time.Hour))
	if c.state != ClockFlagged {
		t.Fatal("Stop must not hide a flag")
	}
}

func TestIncrementInSnapshot(t *testing.T) {
	ft := newFakeTime()
	g, _ := newTestGame(t, "", blitz, ft)
	ft.Advance(10 * time.Second)
	s := play(t, g, "e2e4")
	if s.Left[White] != 2*time.Minute+52*time.Second || s.Left[Black] != 3*time.Minute {
		t.Fatalf("left = %v", s.Left)
	}
	if want := ft.Now().Add(3 * time.Minute); !s.Deadline.Equal(want) {
		t.Fatalf("deadline = %v, want %v", s.Deadline, want)
	}
}

func TestFlagTimerEndsTheGame(t *testing.T) {
	ft := newFakeTime()
	g, rec := newTestGame(t, "", blitz, ft)
	play(t, g, "e2e4")
	ft.Advance(3*time.Minute - time.Millisecond)
	if g.Snapshot().Status != Active {
		t.Fatal("over before the deadline")
	}
	ft.Advance(time.Millisecond) // Black's deadline: the timer fires
	s := g.Snapshot()
	if s.Result != WhiteWins || s.Reason != Timeout || s.Left[Black] != 0 {
		t.Fatalf("got %v %v left %v", s.Result, s.Reason, s.Left)
	}
	if rec.count() != 3 { // Start, e2e4, timeout
		t.Fatalf("notifications = %d, want 3", rec.count())
	}
}

func TestLateMoveLosesBeforeTheTimerRuns(t *testing.T) {
	ft := newFakeTime()
	g, _ := newTestGame(t, "", blitz, ft)
	ft.mu.Lock()
	ft.now = ft.now.Add(3*time.Minute + time.Millisecond) // past the deadline; the timer has not run yet
	ft.mu.Unlock()
	s, err := g.Submit("alice", 0, "e2e4")
	if !errors.Is(err, ErrNotActive) || s.Reason != Timeout || s.Result != BlackWins {
		t.Fatalf("err = %v, got %v %v", err, s.Result, s.Reason)
	}
	if s.Ply != 0 {
		t.Fatal("the late move was applied")
	}
}

func TestTimeoutAgainstALoneKingIsADraw(t *testing.T) {
	ft := newFakeTime()
	g, _ := newTestGame(t, "4k3/8/8/8/8/8/p7/4K3 b - - 0 1", blitz, ft)
	ft.Advance(blitz.Base) // Black runs out; White has only its king
	if s := g.Snapshot(); s.Result != Draw || s.Reason != TimeoutVsInsufficientMaterial {
		t.Fatalf("got %v %v", s.Result, s.Reason)
	}
}

func TestStaleTimerDoesNothing(t *testing.T) {
	ft := newFakeTime()
	g, rec := newTestGame(t, "", blitz, ft)
	ft.Advance(time.Minute)
	play(t, g, "e2e4")
	before := g.Snapshot()
	g.onTimer(0) // the ply-0 timer fired late, after White's move
	after := g.Snapshot()
	if after.Version != before.Version || after.Status != Active || rec.count() != 2 {
		t.Fatalf("stale timer changed the game: %+v", after)
	}
}

func TestEndStopsTheClock(t *testing.T) {
	ft := newFakeTime()
	g, _ := newTestGame(t, "", blitz, ft)
	ft.Advance(5 * time.Second)
	g.Resign("alice")
	ft.Advance(10 * time.Minute)
	s := g.Snapshot()
	if s.Reason != Resignation || s.Left[White] != blitz.Base-5*time.Second || !s.Deadline.IsZero() {
		t.Fatalf("got %v left %v deadline %v", s.Reason, s.Left, s.Deadline)
	}
}
