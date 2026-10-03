package ratelimiter

import (
	"fmt"
	"hash/maphash"
	"math/rand"
	"testing"
	"time"
)

// Sweep removes only entries that equal a new entry. A copy that is swept
// before every request must decide exactly like a copy that is never swept.
func TestSweepChangesNoDecision(t *testing.T) {
	for _, f := range factories {
		t.Run(f.name, func(t *testing.T) {
			rng := rand.New(rand.NewSource(4))
			swept, kept := f.make(t), f.make(t)
			now := t0
			removed := 0
			for i := 0; i < 20000; i++ {
				key := fmt.Sprint("k", rng.Intn(4))
				now = now.Add(time.Duration(rng.Int63n(int64(8 * time.Second))))
				cost := 1 + rng.Int63n(5)
				removed += swept.(Sweeper).Sweep(now)
				got, want := take(t, swept, key, cost, now), take(t, kept, key, cost, now)
				if got != want {
					t.Fatalf("step %d: swept got %+v, kept got %+v", i, got, want)
				}
			}
			if removed == 0 {
				t.Fatal("the test never removed an entry")
			}
		})
	}
}

func TestSweepRemovesIdleKeys(t *testing.T) {
	b := newBucket(t) // idle time is 10 × 200 ms = 2 s
	for i := range 100 {
		take(t, b, fmt.Sprint("ip", i), 1, t0)
	}
	if n := b.Sweep(t0.Add(1999 * ms)); n != 0 {
		t.Fatalf("removed %d entries before the idle time", n)
	}
	if n := b.Sweep(t0.Add(2 * time.Second)); n != 100 || b.table.Len() != 0 {
		t.Fatalf("removed %d, left %d", n, b.table.Len())
	}
}

// When a shard is full, new keys share the shard's overflow entry.
func TestFullShardSharesOverflow(t *testing.T) {
	b := must(NewTokenBucket(3, time.Second, shardCount)) // one key for each shard
	var same []string                                     // three keys in the same shard
	for i := 0; len(same) < 3; i++ {
		k := fmt.Sprint("ip", i)
		if maphash.String(b.table.seed, k)%shardCount == maphash.String(b.table.seed, "ip0")%shardCount {
			same = append(same, k)
		}
	}
	take(t, b, same[0], 3, t0)                                       // own entry
	wantResult(t, take(t, b, same[1], 3, t0), true, 0, 0)            // overflow entry
	wantResult(t, take(t, b, same[2], 1, t0), false, 0, time.Second) // the same overflow entry
	if b.table.Len() != 1 {
		t.Fatalf("Len = %d, want 1", b.table.Len())
	}
}

// A client that sends a million distinct keys cannot grow the table past its cap.
func TestKeyCap(t *testing.T) {
	b := must(NewTokenBucket(10, time.Second, 6400))
	for i := range 1_000_000 {
		b.Take(fmt.Sprint("ip", i), 1, t0)
	}
	if n := b.table.Len(); n > 6400 {
		t.Fatalf("Len = %d, cap is 6400", n)
	}
}
