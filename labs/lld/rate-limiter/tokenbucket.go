package ratelimiter

import (
	"math"
	"time"
)

// TokenBucket allows bursts up to capacity and adds one token each interval.
// "Bursts of 10, then 5 per second" is NewTokenBucket(10, 200*time.Millisecond, n).
type TokenBucket struct {
	capacity int64
	every    time.Duration
	table    *Table[bucket]
}

// bucket is the state of one key.
type bucket struct {
	tokens int64
	last   time.Time // tokens is exact at last; time after last is not added yet
}

func NewTokenBucket(capacity int64, every time.Duration, maxKeys int) (*TokenBucket, error) {
	if capacity <= 0 || every <= 0 || maxKeys <= 0 || capacity > math.MaxInt64/int64(every) {
		return nil, ErrInvalidConfig
	}
	b := &TokenBucket{capacity: capacity, every: every}
	// After capacity intervals with no request, any bucket is full again,
	// which is the state of a new key. So that is the idle time.
	b.table = newTable(maxKeys, time.Duration(capacity)*every, func(now time.Time) bucket {
		return bucket{tokens: capacity, last: now} // Case 1: a new key starts full
	})
	return b, nil
}

func (b *TokenBucket) Limit() int64 { return b.capacity }

func (b *TokenBucket) Take(key string, cost int64, now time.Time) (Result, error) {
	return b.table.do(key, now, func(s *bucket) Result { return b.take(s, cost, now) }), nil
}

// take runs with the shard lock held.
func (b *TokenBucket) take(s *bucket, cost int64, now time.Time) Result {
	b.refill(s, now)
	// Case 2: enough tokens.
	if s.tokens >= cost {
		s.tokens -= cost
		return Result{Allowed: true, Remaining: s.tokens}
	}
	// Case 3: the next token arrives at last+every, then one more each interval.
	wait := time.Duration(cost-s.tokens)*b.every - now.Sub(s.last)
	return Result{Remaining: s.tokens, RetryAfter: wait}
}

func (b *TokenBucket) refill(s *bucket, now time.Time) {
	if !now.After(s.last) {
		return // this request read the clock before the request that set last
	}
	n := int64(now.Sub(s.last) / b.every) // whole tokens earned since last
	// Case 4: enough time passed to fill the bucket. Time while full earns nothing.
	if n >= b.capacity-s.tokens {
		s.tokens, s.last = b.capacity, now
		return
	}
	s.tokens += n
	s.last = s.last.Add(time.Duration(n) * b.every) // keep the part of an interval not yet earned
}

func (b *TokenBucket) Refund(key string, cost int64, now time.Time) {
	b.table.do(key, now, func(s *bucket) Result {
		s.tokens = min(b.capacity, s.tokens+cost) // Case 5: give the tokens back, never above capacity
		return Result{}
	})
}

func (b *TokenBucket) Sweep(now time.Time) int { return b.table.Sweep(now) }
