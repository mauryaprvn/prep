package ratelimiter

import (
	"fmt"
	"math/rand"
	"testing"
	"time"
)

// Naive 1 in the note: 10 requests pass in one second under "5 per minute".
func TestFixedWindowBoundaryBurst(t *testing.T) {
	f := must(NewFixedWindow(5, time.Minute, 1000))
	for range 5 {
		if !take(t, f, "ip", 1, t0.Add(59*time.Second)).Allowed {
			t.Fatal("denied at 09:00:59")
		}
	}
	for range 5 {
		if !take(t, f, "ip", 1, t0.Add(60*time.Second)).Allowed {
			t.Fatal("denied at 09:01:00")
		}
	}
	wantResult(t, take(t, f, "ip", 1, t0.Add(61*time.Second)), false, 0, 59*time.Second)
}

func TestFixedWindowRefundOnlyInItsWindow(t *testing.T) {
	f := must(NewFixedWindow(5, time.Minute, 1000))
	take(t, f, "k", 5, t0.Add(59*time.Second))
	take(t, f, "k", 2, t0.Add(60*time.Second)) // a later request rolls the window
	f.Refund("k", 5, t0.Add(59*time.Second))   // the old window is gone, so nothing changes
	wantResult(t, take(t, f, "k", 3, t0.Add(60*time.Second)), true, 0, 0)
}

func TestSlidingLogBoundary(t *testing.T) {
	l := must(NewSlidingLog(5, time.Minute, 1000))
	for range 5 {
		take(t, l, "ip", 1, t0.Add(59*time.Second))
	}
	// The five entries at 09:00:59 leave at 09:01:59.
	wantResult(t, take(t, l, "ip", 1, t0.Add(60*time.Second)), false, 0, 59*time.Second)
	wantResult(t, take(t, l, "ip", 1, t0.Add(119*time.Second)), true, 4, 0)
}

func TestSlidingLogRetryAfterWithCost(t *testing.T) {
	l := must(NewSlidingLog(5, time.Minute, 1000))
	for i := range 5 {
		take(t, l, "k", 1, t0.Add(time.Duration(i)*10*time.Second)) // :00 :10 :20 :30 :40
	}
	// A cost of 3 needs the three oldest to leave; the third leaves at 09:01:20.
	wantResult(t, take(t, l, "k", 3, t0.Add(45*time.Second)), false, 0, 35*time.Second)
	wantResult(t, take(t, l, "k", 3, t0.Add(80*time.Second)), true, 0, 0)
}

func TestSlidingLogLateClockKeepsOrder(t *testing.T) {
	l := must(NewSlidingLog(3, time.Minute, 1000))
	take(t, l, "k", 1, t0.Add(10*time.Second))
	take(t, l, "k", 1, t0.Add(5*time.Second)) // read the clock first, got the lock second
	take(t, l, "k", 1, t0.Add(20*time.Second))
	// The oldest entry is :05, so a slot opens at 09:01:05.
	wantResult(t, take(t, l, "k", 1, t0.Add(30*time.Second)), false, 0, 35*time.Second)
	l.Refund("k", 1, t0.Add(5*time.Second))
	wantResult(t, take(t, l, "k", 1, t0.Add(30*time.Second)), true, 0, 0)
}

// Figure 6 in the note: 8 in the previous minute, 3 so far, 15 s into the minute.
func TestSlidingWindowEstimate(t *testing.T) {
	w := must(NewSlidingWindow(10, time.Minute, 1000))
	wantResult(t, take(t, w, "k", 8, t0.Add(30*time.Second)), true, 2, 0)
	// At 09:01:10 the estimate is 8 × 50/60 ≈ 6.67, so 3 more fit.
	wantResult(t, take(t, w, "k", 3, t0.Add(70*time.Second)), true, 0, 0)
	at := t0.Add(75 * time.Second)
	// estimate = 3 + 8 × (1 − 15/60) = 9
	wantResult(t, take(t, w, "k", 1, at), true, 0, 0)
	// estimate = 4 + 6 = 10. With room 10 − 4 − 1 = 5, it waits until 8 × (1 − e/60) ≤ 5: e = 22.5 s.
	wantResult(t, take(t, w, "k", 1, at), false, 0, 7500*ms)
	wantResult(t, take(t, w, "k", 1, at.Add(7500*ms)), true, 0, 0)
}

func TestSlidingWindowSmoothsTheBoundary(t *testing.T) {
	w := must(NewSlidingWindow(5, time.Minute, 1000))
	take(t, w, "ip", 5, t0.Add(59*time.Second))
	// estimate = 0 + 5 × (1 − 0/60) = 5: the burst at 09:01:00 is denied.
	if take(t, w, "ip", 1, t0.Add(60*time.Second)).Allowed {
		t.Fatal("the boundary burst passed")
	}
	// Figure 4: at 09:01:30 the estimate is 5 × 0.5 = 2.5, so 2 pass. The log would deny them.
	at := t0.Add(90 * time.Second)
	for i := range 2 {
		if !take(t, w, "ip", 1, at).Allowed {
			t.Fatalf("request %d at 09:01:30 denied", i+1)
		}
	}
	if take(t, w, "ip", 1, at).Allowed {
		t.Fatal("a third request at 09:01:30 passed")
	}
}

type factory struct {
	name string
	make func(t *testing.T) Algorithm
}

// Small limits, so random traffic gets denials.
var factories = []factory{
	{"TokenBucket", func(t *testing.T) Algorithm { return must(NewTokenBucket(5, 3*time.Second, 1000)) }},
	{"FixedWindow", func(t *testing.T) Algorithm { return must(NewFixedWindow(5, 10*time.Second, 1000)) }},
	{"SlidingLog", func(t *testing.T) Algorithm { return must(NewSlidingLog(5, 10*time.Second, 1000)) }},
	{"SlidingWindow", func(t *testing.T) Algorithm { return must(NewSlidingWindow(5, 10*time.Second, 1000)) }},
}

// After a denial, the same cost passes once RetryAfter has passed.
func TestRetryAfterIsEnough(t *testing.T) {
	for _, f := range factories {
		t.Run(f.name, func(t *testing.T) {
			rng := rand.New(rand.NewSource(2))
			a := f.make(t)
			now := t0
			for i := 0; i < 3000; i++ {
				key := fmt.Sprint("k", rng.Intn(3))
				now = now.Add(time.Duration(rng.Int63n(int64(2 * time.Second))))
				cost := 1 + rng.Int63n(5)
				r := take(t, a, key, cost, now)
				if r.Allowed {
					continue
				}
				if r.RetryAfter <= 0 {
					t.Fatalf("step %d: denied with RetryAfter %v", i, r.RetryAfter)
				}
				if !take(t, a, key, cost, now.Add(r.RetryAfter)).Allowed {
					t.Fatalf("step %d: denied again after RetryAfter %v", i, r.RetryAfter)
				}
				now = now.Add(r.RetryAfter)
			}
		})
	}
}

// A Take and its Refund at the same time leave no trace: a twin that never
// saw the pair gives the same results afterwards.
func TestRefundLeavesNoTrace(t *testing.T) {
	for _, f := range factories {
		t.Run(f.name, func(t *testing.T) {
			rng := rand.New(rand.NewSource(3))
			a, twin := f.make(t), f.make(t)
			now := t0
			for i := 0; i < 5000; i++ {
				key := fmt.Sprint("k", rng.Intn(3))
				now = now.Add(time.Duration(rng.Int63n(int64(3 * time.Second))))
				cost := 1 + rng.Int63n(5)
				if rng.Intn(3) == 0 {
					if take(t, a, key, cost, now).Allowed {
						a.Refund(key, cost, now)
					}
					continue
				}
				got, want := take(t, a, key, cost, now), take(t, twin, key, cost, now)
				if got != want {
					t.Fatalf("step %d: got %+v, twin got %+v", i, got, want)
				}
			}
		})
	}
}
