package ratelimiter

import (
	"sync"
	"testing"
	"time"
)

// t0 is 09:00:00 UTC, the start of every example in the note.
var t0 = time.Date(2026, 10, 2, 9, 0, 0, 0, time.UTC)

type clock struct {
	mu sync.Mutex
	t  time.Time
}

func newClock() *clock { return &clock{t: t0} }

func (c *clock) now() time.Time {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.t
}

func (c *clock) advance(d time.Duration) {
	c.mu.Lock()
	defer c.mu.Unlock()
	c.t = c.t.Add(d)
}

// must panics on an error. Go cannot pass t beside a call that returns two values.
func must[T any](v T, err error) T {
	if err != nil {
		panic(err)
	}
	return v
}

func take(t *testing.T, a Algorithm, key string, cost int64, now time.Time) Result {
	t.Helper()
	return must(a.Take(key, cost, now))
}

func wantResult(t *testing.T, got Result, allowed bool, remaining int64, retryAfter time.Duration) {
	t.Helper()
	if got.Allowed != allowed || got.Remaining != remaining || got.RetryAfter != retryAfter {
		t.Fatalf("got %+v, want allowed=%v remaining=%d retryAfter=%v", got, allowed, remaining, retryAfter)
	}
}

// acme holds the four rules of the running example in the note.
type acme struct {
	perKey, perTenant *TokenBucket
	loginIP           *SlidingLog
	daily             *FixedWindow
	rules             []Rule
}

func newAcme(t *testing.T) *acme {
	t.Helper()
	a := &acme{
		loginIP:   must(NewSlidingLog(5, time.Minute, 100_000)),
		perKey:    must(NewTokenBucket(10, 200*time.Millisecond, 100_000)),
		perTenant: must(NewTokenBucket(20, 100*time.Millisecond, 100_000)),
		daily:     must(NewFixedWindow(10_000, 24*time.Hour, 100_000)),
	}
	a.rules = []Rule{
		{ID: "login-ip", Match: OnRoute("/login"), Key: ByIP, Algo: a.loginIP},
		{ID: "per-key", Key: ByAPIKey, Algo: a.perKey},
		{ID: "per-tenant", Key: ByTenant, Algo: a.perTenant},
		{ID: "daily-quota", Key: ByAPIKey, Algo: a.daily},
	}
	return a
}

type recorder struct {
	mu     sync.Mutex
	events []Event
}

func (r *recorder) Observe(e Event) {
	r.mu.Lock()
	defer r.mu.Unlock()
	r.events = append(r.events, e)
}

func (r *recorder) outcomes() []Outcome {
	r.mu.Lock()
	defer r.mu.Unlock()
	var out []Outcome
	for _, e := range r.events {
		out = append(out, e.Outcome)
	}
	return out
}
