// Package nongeneric is the cache from the parent package with string keys and
// string values instead of type parameters. The logic is the same line for line;
// TestSameResultsAsGeneric checks that both give the same results.
package nongeneric

import (
	"errors"
	"fmt"
	"strings"
)

var (
	ErrCapacity      = errors.New("capacity must be at least 1")
	ErrNoPolicy      = errors.New("policy must not be nil")
	ErrUnknownPolicy = errors.New("unknown policy")
)

// EvictionPolicy is called by Cache; implemented by LRU and LFU.
// It tracks keys only, never values, and chooses the key that leaves a full cache.
// Cache calls Add only for a new key, and Access and Remove only for a key it holds.
type EvictionPolicy interface {
	Add(key string)        // a new key entered the cache
	Access(key string)     // Get found the key, or Put replaced its value
	Remove(key string)     // Delete took the key out
	Evict() (string, bool) // choose a victim, forget it, return it; false when empty
}

// NewPolicy turns a policy name from the input into a policy.
func NewPolicy(name string) (EvictionPolicy, error) {
	switch strings.ToLower(name) {
	case "lru":
		return NewLRU(), nil
	case "lfu": // the LFU follow-up adds this case
		return NewLFU(), nil
	}
	return nil, fmt.Errorf("%w %q: use lru or lfu", ErrUnknownPolicy, name)
}
