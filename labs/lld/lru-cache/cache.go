package lrucache

import (
	"errors"
	"sync"
)

var (
	ErrCapacity      = errors.New("capacity must be at least 1")
	ErrNoPolicy      = errors.New("policy must not be nil")
	ErrUnknownPolicy = errors.New("unknown policy")
)

// Cache holds up to capacity key-value pairs. When it is full, the policy
// chooses the key that leaves. Cache is safe for concurrent use.
type Cache[K comparable, V any] struct {
	mu       sync.Mutex
	capacity int
	items    map[K]V
	policy   EvictionPolicy[K]
}

func New[K comparable, V any](capacity int, policy EvictionPolicy[K]) (*Cache[K, V], error) {
	if capacity < 1 {
		return nil, ErrCapacity
	}
	if policy == nil {
		return nil, ErrNoPolicy
	}
	return &Cache[K, V]{capacity: capacity, items: make(map[K]V, capacity), policy: policy}, nil
}

// Get returns the value of key and records an access.
func (c *Cache[K, V]) Get(key K) (V, bool) {
	c.mu.Lock()
	defer c.mu.Unlock()
	v, ok := c.items[key]
	if ok { // Case 2: a hit is an access. Case 3: a miss changes nothing.
		c.policy.Access(key)
	}
	return v, ok
}

// Put stores value under key. When the cache was full, it returns the evicted key and true.
func (c *Cache[K, V]) Put(key K, value V) (evicted K, ok bool) {
	c.mu.Lock()
	defer c.mu.Unlock()
	if _, found := c.items[key]; found { // Case 4: replace; the size does not change
		c.items[key] = value
		c.policy.Access(key)
		return evicted, false
	}
	if len(c.items) == c.capacity { // Case 5: evict first, then add (LFU needs this order)
		if evicted, ok = c.policy.Evict(); ok {
			delete(c.items, evicted)
		}
	}
	c.items[key] = value // Case 1
	c.policy.Add(key)
	return evicted, ok
}

// Delete removes key and reports whether it was there. Case 6.
func (c *Cache[K, V]) Delete(key K) bool {
	c.mu.Lock()
	defer c.mu.Unlock()
	if _, found := c.items[key]; !found {
		return false
	}
	delete(c.items, key)
	c.policy.Remove(key)
	return true
}

func (c *Cache[K, V]) Len() int {
	c.mu.Lock()
	defer c.mu.Unlock()
	return len(c.items)
}
