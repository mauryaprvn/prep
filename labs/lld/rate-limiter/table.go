package ratelimiter

import (
	"hash/maphash"
	"sync"
	"time"
)

const shardCount = 64 // shards in each Table

// Table holds the state of every key for one Algorithm. A key hashes to one
// of 64 shards, and each shard has its own mutex, so two keys wait on each
// other only when they share a shard.
type Table[S any] struct {
	seed     maphash.Seed // random for each process, so a client cannot aim keys at one shard
	shards   [shardCount]shard[S]
	maxKeys  int           // for each shard; after that, new keys share the shard's overflow entry
	idle     time.Duration // an entry not seen for this long equals a new entry
	newState func(now time.Time) S
}

type shard[S any] struct {
	mu       sync.Mutex
	keys     map[string]*entry[S]
	overflow *entry[S]
}

type entry[S any] struct {
	state S
	seen  time.Time // the latest now that touched the entry
}

func newTable[S any](maxKeys int, idle time.Duration, newState func(time.Time) S) *Table[S] {
	t := &Table[S]{
		seed:     maphash.MakeSeed(),
		maxKeys:  max(1, (maxKeys+shardCount-1)/shardCount),
		idle:     idle,
		newState: newState,
	}
	for i := range t.shards {
		t.shards[i].keys = make(map[string]*entry[S])
	}
	return t
}

// do runs fn on the state of key, with the shard lock held. fn must not block.
func (t *Table[S]) do(key string, now time.Time, fn func(s *S) Result) Result {
	sh := &t.shards[maphash.String(t.seed, key)%shardCount]
	sh.mu.Lock()
	defer sh.mu.Unlock()
	e := sh.keys[key]
	if e == nil {
		if len(sh.keys) < t.maxKeys {
			e = &entry[S]{state: t.newState(now)}
			sh.keys[key] = e
		} else {
			if sh.overflow == nil {
				sh.overflow = &entry[S]{state: t.newState(now)}
			}
			e = sh.overflow // the shard is full: new keys share one entry
		}
	}
	if now.After(e.seen) {
		e.seen = now
	}
	return fn(&e.state)
}

// Sweep removes every entry not seen for idle. Such an entry equals a new
// one, so the removal changes no decision. It locks one shard at a time.
func (t *Table[S]) Sweep(now time.Time) int {
	removed := 0
	for i := range t.shards {
		sh := &t.shards[i]
		sh.mu.Lock()
		for k, e := range sh.keys {
			if now.Sub(e.seen) >= t.idle {
				delete(sh.keys, k)
				removed++
			}
		}
		if sh.overflow != nil && now.Sub(sh.overflow.seen) >= t.idle {
			sh.overflow = nil
		}
		sh.mu.Unlock()
	}
	return removed
}

// Len returns the number of keys with their own entry.
func (t *Table[S]) Len() int {
	n := 0
	for i := range t.shards {
		sh := &t.shards[i]
		sh.mu.Lock()
		n += len(sh.keys)
		sh.mu.Unlock()
	}
	return n
}
