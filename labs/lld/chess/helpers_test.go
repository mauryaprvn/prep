package chess

import (
	"sort"
	"strings"
	"sync"
	"testing"
	"time"
)

// fakeTime is a TimeSource that moves only when a test calls Advance.
type fakeTime struct {
	mu     sync.Mutex
	now    time.Time
	timers []*fakeTimer
}

type fakeTimer struct {
	ft      *fakeTime
	at      time.Time
	f       func()
	stopped bool
	fired   bool
}

func newFakeTime() *fakeTime {
	return &fakeTime{now: time.Date(2026, 10, 3, 12, 0, 0, 0, time.UTC)}
}

func (ft *fakeTime) Now() time.Time {
	ft.mu.Lock()
	defer ft.mu.Unlock()
	return ft.now
}

// AfterFunc never calls f at once, even for d <= 0: Game calls it under its lock.
func (ft *fakeTime) AfterFunc(d time.Duration, f func()) Timer {
	ft.mu.Lock()
	defer ft.mu.Unlock()
	t := &fakeTimer{ft: ft, at: ft.now.Add(d), f: f}
	ft.timers = append(ft.timers, t)
	return t
}

func (t *fakeTimer) Stop() bool {
	t.ft.mu.Lock()
	defer t.ft.mu.Unlock()
	live := !t.stopped && !t.fired
	t.stopped = true
	return live
}

// Advance moves the time forward and runs every live timer that is due, in order.
func (ft *fakeTime) Advance(d time.Duration) {
	ft.mu.Lock()
	ft.now = ft.now.Add(d)
	var due []*fakeTimer
	for _, t := range ft.timers {
		if !t.stopped && !t.fired && !t.at.After(ft.now) {
			t.fired = true
			due = append(due, t)
		}
	}
	ft.mu.Unlock()
	sort.SliceStable(due, func(i, j int) bool { return due[i].at.Before(due[j].at) })
	for _, t := range due {
		t.f()
	}
}

// recorder is a Listener that keeps every snapshot it gets.
type recorder struct {
	mu    sync.Mutex
	snaps []Snapshot
}

func (r *recorder) OnUpdate(s Snapshot) {
	r.mu.Lock()
	defer r.mu.Unlock()
	r.snaps = append(r.snaps, s)
}

func (r *recorder) count() int {
	r.mu.Lock()
	defer r.mu.Unlock()
	return len(r.snaps)
}

var players = [2]PlayerID{"alice", "bob"} // Alice plays White, Bob plays Black

func mustFEN(t testing.TB, fen string) Position {
	t.Helper()
	p, err := ParseFEN(fen)
	if err != nil {
		t.Fatalf("ParseFEN(%q): %v", fen, err)
	}
	return p
}

func newTestGame(t testing.TB, fen string, tc TimeControl, ft *fakeTime) (*Game, *recorder) {
	t.Helper()
	start := Standard{}.Start()
	if fen != "" {
		start = mustFEN(t, fen)
	}
	var ts TimeSource = RealTime{}
	if ft != nil {
		ts = ft
	}
	g := NewGame("g1", players, Standard{}, start, tc, ts)
	rec := &recorder{}
	g.Subscribe(rec)
	if _, err := g.Start(); err != nil {
		t.Fatal(err)
	}
	return g, rec
}

// play submits moves in order, each by the side to move, and fails on any error.
func play(t testing.TB, g *Game, moves string) Snapshot {
	t.Helper()
	var s Snapshot
	for _, m := range strings.Fields(moves) {
		s = g.Snapshot()
		side := White
		if strings.Fields(s.FEN)[1] == "b" {
			side = Black
		}
		var err error
		if s, err = g.Submit(players[side], s.Ply, m); err != nil {
			t.Fatalf("move %s at ply %d: %v", m, s.Ply, err)
		}
	}
	return s
}

func legalUCI(p Position) []string {
	var out []string
	for _, m := range (Standard{}).LegalMoves(p) {
		out = append(out, m.UCI())
	}
	sort.Strings(out)
	return out
}

func contains(list []string, s string) bool {
	for _, x := range list {
		if x == s {
			return true
		}
	}
	return false
}
