package ratelimiter

import (
	"fmt"
	"math/rand"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

const ms = time.Millisecond

func newBucket(t *testing.T) *TokenBucket {
	return must(NewTokenBucket(10, 200*ms, 1000)) // bursts of 10, then 5 per second
}

func TestTokenBucketBurstThenRate(t *testing.T) {
	b := newBucket(t)
	// Case 1 and Case 2: a new key starts full, so a burst of 10 passes.
	for i := int64(1); i <= 10; i++ {
		wantResult(t, take(t, b, "k1", 1, t0), true, 10-i, 0)
	}
	// Case 3: the 11th waits for the next token.
	wantResult(t, take(t, b, "k1", 1, t0), false, 0, 200*ms)
	wantResult(t, take(t, b, "k1", 1, t0.Add(200*ms)), true, 0, 0)
}

// The numbers of figure 4 and Case 3 in the note.
func TestTokenBucketKeepsThePartialInterval(t *testing.T) {
	b := newBucket(t)
	take(t, b, "k1", 10, t0) // empty at 09:00:00.000

	// At .730, three whole intervals passed. last moves to .600, not to .730.
	wantResult(t, take(t, b, "k1", 5, t0.Add(730*ms)), false, 3, 270*ms)
	// The 130 ms that were not yet a token still count: at 1.000 the bucket holds 5.
	wantResult(t, take(t, b, "k1", 5, t0.Add(1000*ms)), true, 0, 0)
}

func TestTokenBucketIdleCapsAtCapacity(t *testing.T) {
	b := newBucket(t)
	take(t, b, "k1", 10, t0)
	// Case 4: an hour earns 18,000 tokens, but the bucket holds 10.
	wantResult(t, take(t, b, "k1", 1, t0.Add(time.Hour)), true, 9, 0)
	wantResult(t, take(t, b, "k1", 10, t0.Add(time.Hour)), false, 9, 200*ms)
}

func TestTokenBucketRefundCapsAtCapacity(t *testing.T) {
	b := newBucket(t)
	take(t, b, "k1", 4, t0)
	b.Refund("k1", 4, t0) // Case 5
	wantResult(t, take(t, b, "k1", 10, t0), true, 0, 0)
	b.Refund("k1", 50, t0)
	wantResult(t, take(t, b, "k1", 1, t0), true, 9, 0)
}

func TestTokenBucketLateClockAddsNothing(t *testing.T) {
	b := newBucket(t)
	take(t, b, "k1", 10, t0.Add(1000*ms))
	// A goroutine that read the clock at .500 gets the lock second. It must not move last back.
	wantResult(t, take(t, b, "k1", 1, t0.Add(500*ms)), false, 0, 700*ms)
	wantResult(t, take(t, b, "k1", 1, t0.Add(1200*ms)), true, 0, 0)
	wantResult(t, take(t, b, "k1", 1, t0.Add(1200*ms)), false, 0, 200*ms)
}

// Over any time T, a key gets at most capacity + T/every tokens.
func TestTokenBucketLongRunRate(t *testing.T) {
	b := newBucket(t)
	allowed := 0
	for at := time.Duration(0); at <= 10*time.Second; at += 10 * ms {
		if take(t, b, "k1", 1, t0.Add(at)).Allowed {
			allowed++
		}
	}
	if allowed != 10+50 {
		t.Fatalf("allowed %d in 10 s, want 60", allowed)
	}
}

// RetryAfter is exact: one nanosecond earlier is still denied.
func TestTokenBucketRetryAfterIsExact(t *testing.T) {
	rng := rand.New(rand.NewSource(1))
	b := newBucket(t)
	now := t0
	for i := 0; i < 2000; i++ {
		key := fmt.Sprint("k", rng.Intn(5))
		now = now.Add(time.Duration(rng.Int63n(int64(300 * ms))))
		cost := 1 + rng.Int63n(10)
		r := take(t, b, key, cost, now)
		if r.Allowed {
			continue
		}
		if r.RetryAfter <= 0 {
			t.Fatalf("denied with RetryAfter %v", r.RetryAfter)
		}
		if take(t, b, key, cost, now.Add(r.RetryAfter-1)).Allowed {
			t.Fatalf("allowed 1 ns before RetryAfter %v", r.RetryAfter)
		}
		if !take(t, b, key, cost, now.Add(r.RetryAfter)).Allowed {
			t.Fatalf("denied at RetryAfter %v", r.RetryAfter)
		}
		now = now.Add(r.RetryAfter)
	}
}

// 100 goroutines on one key with a stopped clock: exactly capacity pass.
func TestTokenBucketNoDoubleSpend(t *testing.T) {
	b := newBucket(t)
	var allowed atomic.Int64
	var wg sync.WaitGroup
	for range 100 {
		wg.Add(1)
		go func() {
			defer wg.Done()
			if r, _ := b.Take("k1", 1, t0); r.Allowed {
				allowed.Add(1)
			}
		}()
	}
	wg.Wait()
	if allowed.Load() != 10 {
		t.Fatalf("allowed %d, want 10", allowed.Load())
	}
}

func TestTokenBucketConfig(t *testing.T) {
	for _, c := range []struct {
		capacity int64
		every    time.Duration
	}{{0, ms}, {10, 0}, {1 << 62, time.Hour}} {
		if _, err := NewTokenBucket(c.capacity, c.every, 10); err != ErrInvalidConfig {
			t.Fatalf("NewTokenBucket(%d, %v) error %v", c.capacity, c.every, err)
		}
	}
}

func BenchmarkTake(b *testing.B) {
	bucket, _ := NewTokenBucket(1<<40, time.Nanosecond, 1<<20)
	now := t0
	b.Run("one key", func(b *testing.B) {
		b.RunParallel(func(pb *testing.PB) {
			for pb.Next() {
				bucket.Take("k1", 1, now)
			}
		})
	})
	b.Run("many keys", func(b *testing.B) {
		var id atomic.Int64
		b.RunParallel(func(pb *testing.PB) {
			key := fmt.Sprint("k", id.Add(1)) // one key for each goroutine
			for pb.Next() {
				bucket.Take(key, 1, now)
			}
		})
	})
}
