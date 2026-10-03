package chess

import (
	"errors"
	"sync"
	"testing"
	"time"
)

// Two clients race for ply 0 with different moves, and each sends its move many
// times. Exactly one move applies, and only once.
func TestConcurrentSubmitsApplyOneMove(t *testing.T) {
	g, rec := newTestGame(t, "", TimeControl{}, nil)
	var wg sync.WaitGroup
	errs := make(chan error, 100)
	for i := 0; i < 50; i++ {
		for _, m := range []string{"e2e4", "d2d4"} {
			wg.Add(1)
			go func(m string) {
				defer wg.Done()
				_, err := g.Submit("alice", 0, m)
				errs <- err
			}(m)
		}
	}
	wg.Wait()
	close(errs)
	stale := 0
	for err := range errs {
		switch {
		case err == nil:
		case errors.Is(err, ErrStalePly):
			stale++
		default:
			t.Fatalf("unexpected error %v", err)
		}
	}
	if s := g.Snapshot(); s.Ply != 1 || stale != 50 || rec.count() != 2 {
		t.Fatalf("ply = %d, stale = %d, notifications = %d", s.Ply, stale, rec.count())
	}
}

type doneListener chan Snapshot

func (d doneListener) OnUpdate(s Snapshot) {
	if s.Status == Over {
		d <- s
	}
}

// The flag timer runs on its own goroutine with real time.
func TestRealTimerFlagsUnderRace(t *testing.T) {
	g := NewGame("g3", players, Standard{}, Standard{}.Start(), TimeControl{Base: 30 * time.Millisecond}, RealTime{})
	done := make(doneListener, 1)
	g.Subscribe(done)
	g.Start()
	go func() {
		for i := 0; i < 20; i++ {
			g.Snapshot() // readers race with the timer goroutine
		}
	}()
	select {
	case s := <-done:
		if s.Reason != Timeout || s.Result != BlackWins {
			t.Fatalf("got %v %v", s.Result, s.Reason)
		}
	case <-time.After(2 * time.Second):
		t.Fatal("the flag timer did not end the game")
	}
}
