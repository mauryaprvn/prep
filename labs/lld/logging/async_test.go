package logging

import (
	"bytes"
	"errors"
	"fmt"
	"strings"
	"sync"
	"testing"
	"time"
)

// gated is an Output whose Write waits until the test opens the gate.
// started gets a value when the writer goroutine is inside Write.
type gated struct {
	mu      sync.Mutex
	buf     bytes.Buffer
	gate    chan struct{}
	started chan struct{}
	syncs   int
	closed  bool
}

func newGated() *gated {
	return &gated{gate: make(chan struct{}), started: make(chan struct{}, 100)}
}

func (g *gated) Write(p []byte) (int, error) {
	select {
	case g.started <- struct{}{}:
	default:
	}
	<-g.gate
	g.mu.Lock()
	defer g.mu.Unlock()
	return g.buf.Write(p)
}
func (g *gated) Sync() error  { g.mu.Lock(); g.syncs++; g.mu.Unlock(); return nil }
func (g *gated) Close() error { g.mu.Lock(); g.closed = true; g.mu.Unlock(); return nil }
func (g *gated) lines() []string {
	g.mu.Lock()
	defer g.mu.Unlock()
	return strings.Split(strings.TrimSpace(g.buf.String()), "\n")
}

func rec(lv Level, msg string) Record {
	return Record{Time: t0, Level: lv, Logger: "app", Msg: msg}
}

func TestAsyncKeepsOrderAndFlushWaits(t *testing.T) {
	out := newGated()
	close(out.gate) // never block
	s := NewAsyncSink(TextEncoder{}, out, 8, Block)
	for i := 0; i < 20; i++ {
		s.Write(rec(Info, fmt.Sprint(i)))
	}
	if err := s.Flush(); err != nil {
		t.Fatal(err)
	}
	lines := out.lines()
	if len(lines) != 20 || !strings.HasSuffix(lines[19], " 19") || out.syncs != 1 {
		t.Fatalf("after Flush: %d lines, %d syncs", len(lines), out.syncs)
	}
	s.Close()
}

func TestDropBelowErrorKeepsErrors(t *testing.T) {
	out := newGated()
	s := NewAsyncSink(TextEncoder{}, out, 2, DropBelowError)
	s.Write(rec(Info, "r1"))
	<-out.started // the writer goroutine holds r1 inside Write
	s.Write(rec(Info, "r2"))
	s.Write(rec(Info, "r3")) // queue: [r2 r3], full
	s.Write(rec(Info, "r4")) // Case 3: dropped
	s.Write(rec(Warn, "r5")) // Case 3: dropped

	errDone := make(chan struct{})
	go func() { s.Write(rec(Error, "e1")); close(errDone) }() // Case 4: waits
	select {
	case <-errDone:
		t.Fatal("Error record did not wait for room")
	case <-time.After(20 * time.Millisecond):
	}
	close(out.gate)
	<-errDone
	s.Close()

	got := strings.Join(out.lines(), "|")
	for _, want := range []string{"r1", "r2", "r3", "e1", "records dropped", "count=2"} {
		if !strings.Contains(got, want) {
			t.Errorf("output lacks %q: %s", want, got)
		}
	}
	if strings.Contains(got, "r4") || s.Dropped() != 2 {
		t.Errorf("dropped %d, output %s", s.Dropped(), got)
	}
}

func TestBlockPolicyLosesNothing(t *testing.T) {
	out := newGated()
	close(out.gate)
	s := NewAsyncSink(TextEncoder{}, out, 1, Block)
	var wg sync.WaitGroup
	for g := 0; g < 8; g++ {
		wg.Add(1)
		go func(g int) {
			defer wg.Done()
			for i := 0; i < 100; i++ {
				s.Write(rec(Debug, fmt.Sprintf("g%d-%d", g, i)))
			}
		}(g)
	}
	wg.Wait()
	s.Close()
	if n := len(out.lines()); n != 800 || s.Dropped() != 0 {
		t.Fatalf("%d lines, %d dropped", n, s.Dropped())
	}
}

func TestCloseDrainsAndRejectsLaterWrites(t *testing.T) {
	out := newGated()
	close(out.gate)
	s := NewAsyncSink(TextEncoder{}, out, 64, Block)
	for i := 0; i < 50; i++ {
		s.Write(rec(Info, "x"))
	}
	if err := s.Close(); err != nil {
		t.Fatal(err)
	}
	if len(out.lines()) != 50 || !out.closed {
		t.Fatalf("Close did not drain: %d lines", len(out.lines()))
	}
	if err := s.Write(rec(Error, "late")); !errors.Is(err, ErrClosed) {
		t.Fatalf("Write after Close: %v", err)
	}
	if err := s.Flush(); !errors.Is(err, ErrClosed) {
		t.Fatalf("Flush after Close: %v", err)
	}
	if err := s.Close(); err != nil {
		t.Fatalf("second Close: %v", err)
	}
}

func TestCloseRacesWithWriters(t *testing.T) {
	out := newGated()
	close(out.gate)
	s := NewAsyncSink(TextEncoder{}, out, 4, Block)
	var wg sync.WaitGroup
	for g := 0; g < 8; g++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for i := 0; i < 200; i++ {
				if s.Write(rec(Info, "x")) != nil { // ErrClosed, never a panic
					return
				}
			}
		}()
	}
	time.Sleep(time.Millisecond)
	s.Close()
	wg.Wait()
}

func TestRegistryEndToEnd(t *testing.T) {
	var buf bytes.Buffer
	reg := NewRegistry(Info,
		NewAsyncSink(JSONEncoder{}, Stream{W: &buf}, 16, Block))
	reg.now = func() time.Time { return t0 }
	log := reg.Logger("api").With(F("req", "r-7"))
	log.Info("start", F("path", "/orders"))
	log.Debug("hidden")
	if err := reg.Flush(); err != nil {
		t.Fatal(err)
	}
	want := `{"time":"2026-10-02T10:00:00Z","level":"INFO","logger":"api","msg":"start","req":"r-7","path":"/orders"}` + "\n"
	if buf.String() != want {
		t.Fatalf("got %s", buf.String())
	}
	reg.Close()
}
