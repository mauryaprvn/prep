package lrucache

import (
	"fmt"
	"strings"
)

// EvictionPolicy is called by Cache; implemented by LRU and LFU.
// It tracks keys only, never values, and chooses the key that leaves a full cache.
// Cache calls Add only for a new key, and Access and Remove only for a key it holds.
type EvictionPolicy[K comparable] interface {
	Add(key K)        // a new key entered the cache
	Access(key K)     // Get found the key, or Put replaced its value
	Remove(key K)     // Delete took the key out
	Evict() (K, bool) // choose a victim, forget it, return it; false when empty
}

// NewPolicy turns a policy name from the input into a policy.
func NewPolicy[K comparable](name string) (EvictionPolicy[K], error) {
	switch strings.ToLower(name) {
	case "lru":
		return NewLRU[K](), nil
	case "lfu": // the LFU follow-up adds this case
		return NewLFU[K](), nil
	}
	return nil, fmt.Errorf("%w %q: use lru or lfu", ErrUnknownPolicy, name)
}
