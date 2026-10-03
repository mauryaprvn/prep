package ratelimiter

import (
	"errors"
	"fmt"
	"slices"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

func allow(t *testing.T, l *Limiter, req Request) Decision {
	t.Helper()
	return must(l.Allow(req))
}

func TestAllowReportsTheTightestRule(t *testing.T) {
	a := newAcme(t)
	c := newClock()
	l := must(NewLimiter(a.rules, c.now, nil))
	// A search costs 5: per-key 10 → 5, per-tenant 20 → 15, daily 10,000 → 9,995.
	d := allow(t, l, Request{Route: "/v1/search", APIKey: "k1", Tenant: "acme", Cost: 5})
	if !d.Allowed || d.RuleID != "per-key" || d.Limit != 10 || d.Remaining != 5 {
		t.Fatalf("got %+v", d)
	}
}

// Figure 7 in the note: per-key allows, per-tenant denies, per-key gets its tokens back.
func TestDeniedRequestLeavesNoCharge(t *testing.T) {
	a := newAcme(t)
	c := newClock()
	l := must(NewLimiter(a.rules, c.now, nil))
	for _, k := range []string{"k1", "k2"} { // two keys use the tenant's 20 tokens
		allow(t, l, Request{Route: "/v1/search", APIKey: k, Tenant: "acme", Cost: 10})
	}
	d := allow(t, l, Request{Route: "/v1/search", APIKey: "k3", Tenant: "acme", Cost: 5})
	if d.Allowed || d.RuleID != "per-tenant" || d.RetryAfter != 500*ms {
		t.Fatalf("got %+v", d)
	}
	// k3 still holds all 10 tokens, and the daily quota was not charged.
	wantResult(t, take(t, a.perKey, "k3", 10, c.now()), true, 0, 0)
	wantResult(t, take(t, a.daily, "k3", 1, c.now()), true, 9_999, 0)
}

func TestLoginRuleCountsByIP(t *testing.T) {
	a := newAcme(t)
	c := newClock()
	l := must(NewLimiter(a.rules, c.now, nil))
	login := Request{Route: "/login", Method: "POST", IP: "203.0.113.7"} // anonymous: no key rules apply
	for range 5 {
		if d := allow(t, l, login); !d.Allowed || d.RuleID != "login-ip" {
			t.Fatalf("got %+v", d)
		}
		c.advance(time.Second)
	}
	d := allow(t, l, login)
	if d.Allowed || d.RetryAfter != 55*time.Second { // the first attempt, at 09:00:00, leaves at 09:01:00
		t.Fatalf("got %+v", d)
	}
	// Another address is a different key.
	if d := allow(t, l, Request{Route: "/login", IP: "198.51.100.9"}); !d.Allowed {
		t.Fatalf("got %+v", d)
	}
}

func TestNoRuleApplies(t *testing.T) {
	a := newAcme(t)
	l := must(NewLimiter(a.rules, newClock().now, nil))
	d := allow(t, l, Request{Route: "/health"}) // no key, no tenant, not /login
	if !d.Allowed || d.Limit != 0 || d.RuleID != "" {
		t.Fatalf("got %+v", d)
	}
}

func TestCostAboveLimitChangesNothing(t *testing.T) {
	a := newAcme(t)
	c := newClock()
	l := must(NewLimiter(a.rules, c.now, nil))
	_, err := l.Allow(Request{Route: "/v1/export", APIKey: "k1", Tenant: "acme", Cost: 11})
	if !errors.Is(err, ErrCostTooHigh) {
		t.Fatalf("error %v", err)
	}
	wantResult(t, take(t, a.perTenant, "acme", 20, c.now()), true, 0, 0)
	if _, err := l.Allow(Request{APIKey: "k1", Cost: -1}); !errors.Is(err, ErrInvalidCost) {
		t.Fatalf("error %v", err)
	}
}

func TestDryRunReportsButAllows(t *testing.T) {
	strict := must(NewTokenBucket(1, time.Second, 100))
	loose := must(NewTokenBucket(100, time.Second, 100))
	rec := &recorder{}
	l := must(NewLimiter([]Rule{
		{ID: "new-limit", Key: ByAPIKey, Algo: strict, DryRun: true},
		{ID: "per-key", Key: ByAPIKey, Algo: loose},
	}, newClock().now, rec))
	for range 3 {
		if d := allow(t, l, Request{APIKey: "k1"}); !d.Allowed || d.RuleID != "per-key" {
			t.Fatalf("got %+v", d)
		}
	}
	if got := rec.outcomes(); !slices.Equal(got, []Outcome{WouldDeny, WouldDeny}) {
		t.Fatalf("events %v", got)
	}
}

// flaky is a remote Algorithm whose store is down.
type flaky struct{ refunds atomic.Int64 }

func (f *flaky) Take(string, int64, time.Time) (Result, error) {
	return Result{}, errors.New("dial tcp 10.0.0.5:6379: i/o timeout")
}
func (f *flaky) Refund(string, int64, time.Time) { f.refunds.Add(1) }
func (f *flaky) Limit() int64                    { return 100 }

func TestStoreFailure(t *testing.T) {
	for _, failOpen := range []bool{true, false} {
		t.Run(fmt.Sprint("FailOpen=", failOpen), func(t *testing.T) {
			local := must(NewTokenBucket(10, time.Second, 100))
			rec := &recorder{}
			c := newClock()
			l := must(NewLimiter([]Rule{
				{ID: "per-key", Key: ByAPIKey, Algo: local},
				{ID: "global", Key: Global, Algo: &flaky{}, FailOpen: failOpen},
			}, c.now, rec))
			d, err := l.Allow(Request{APIKey: "k1"})
			if failOpen {
				if err != nil || !d.Allowed {
					t.Fatalf("got %+v, %v", d, err)
				}
				wantResult(t, take(t, local, "k1", 1, c.now()), true, 8, 0)
			} else {
				if !errors.Is(err, ErrUnavailable) || d.Allowed || d.RuleID != "global" {
					t.Fatalf("got %+v, %v", d, err)
				}
				wantResult(t, take(t, local, "k1", 10, c.now()), true, 0, 0) // per-key was refunded
			}
			if got := rec.outcomes(); !slices.Equal(got, []Outcome{StoreError}) {
				t.Fatalf("events %v", got)
			}
		})
	}
}

func TestReloadValidates(t *testing.T) {
	b := must(NewTokenBucket(10, time.Second, 100))
	for name, rules := range map[string][]Rule{
		"duplicate id": {{ID: "a", Key: ByIP, Algo: b}, {ID: "a", Key: ByIP, Algo: must(NewTokenBucket(1, time.Second, 1))}},
		"shared algo":  {{ID: "a", Key: ByIP, Algo: b}, {ID: "b", Key: ByAPIKey, Algo: b}},
		"missing key":  {{ID: "a", Algo: b}},
		"missing algo": {{ID: "a", Key: ByIP}},
		"missing id":   {{Key: ByIP, Algo: b}},
	} {
		if _, err := NewLimiter(rules, nil, nil); !errors.Is(err, ErrInvalidRule) {
			t.Fatalf("%s: error %v", name, err)
		}
	}
}

func TestReloadKeepsStateOfReusedAlgo(t *testing.T) {
	a := newAcme(t)
	c := newClock()
	l := must(NewLimiter(a.rules, c.now, nil))
	allow(t, l, Request{APIKey: "k1", Cost: 10})
	// The tenant moves to a larger plan. per-key keeps its Algo, so k1 stays empty.
	rules := slices.Clone(a.rules)
	rules[2].Algo = must(NewTokenBucket(200, 10*time.Millisecond, 100_000))
	if err := l.Reload(rules); err != nil {
		t.Fatal(err)
	}
	if d := allow(t, l, Request{APIKey: "k1"}); d.Allowed || d.RuleID != "per-key" {
		t.Fatalf("got %+v", d)
	}
}

// 200 goroutines, one key, a stopped clock: exactly 10 pass, under -race.
func TestConcurrentAllow(t *testing.T) {
	a := newAcme(t)
	l := must(NewLimiter(a.rules, newClock().now, nil))
	var allowed atomic.Int64
	var wg sync.WaitGroup
	for range 200 {
		wg.Add(1)
		go func() {
			defer wg.Done()
			if d, _ := l.Allow(Request{APIKey: "k1", Tenant: "acme"}); d.Allowed {
				allowed.Add(1)
			}
		}()
	}
	wg.Wait()
	if allowed.Load() != 10 {
		t.Fatalf("allowed %d, want 10", allowed.Load())
	}
}

func TestReloadDuringTraffic(t *testing.T) {
	a := newAcme(t)
	l := must(NewLimiter(a.rules, newClock().now, nil))
	stop := make(chan struct{})
	var wg sync.WaitGroup
	for i := range 8 {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for {
				select {
				case <-stop:
					return
				default:
					l.Allow(Request{APIKey: fmt.Sprint("k", i), Tenant: "acme"})
				}
			}
		}()
	}
	for range 200 {
		rules := slices.Clone(a.rules)
		rules[2].Algo = must(NewTokenBucket(20, 100*time.Millisecond, 100_000))
		if err := l.Reload(rules); err != nil {
			t.Fatal(err)
		}
		l.Sweep()
	}
	close(stop)
	wg.Wait()
}
