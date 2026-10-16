package nongeneric

import "sync"

// Cache holds up to capacity key-value pairs. Keys and values are strings.
// When it is full, the policy chooses the key that leaves. Cache is safe for
// concurrent use.
type Cache struct {
	mu       sync.Mutex
	capacity int
	items    map[string]string
	policy   EvictionPolicy
}

func New(capacity int, policy EvictionPolicy) (*Cache, error) {
	if capacity < 1 {
		return nil, ErrCapacity
	}
	if policy == nil {
		return nil, ErrNoPolicy
	}
	return &Cache{capacity: capacity, items: make(map[string]string, capacity), policy: policy}, nil
}

// Get returns the value of key and records an access.
func (c *Cache) Get(key string) (string, bool) {
	c.mu.Lock()
	defer c.mu.Unlock()
	v, ok := c.items[key]
	if ok { // Case 2: a hit is an access. Case 3: a miss changes nothing.
		c.policy.Access(key)
	}
	return v, ok
}

// Put stores value under key. When the cache was full, it returns the evicted key and true.
func (c *Cache) Put(key, value string) (evicted string, ok bool) {
	c.mu.Lock()
	defer c.mu.Unlock()
	if _, found := c.items[key]; found { // Case 4: replace; the size does not change
		c.items[key] = value
		c.policy.Access(key)
		return "", false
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
func (c *Cache) Delete(key string) bool {
	c.mu.Lock()
	defer c.mu.Unlock()
	if _, found := c.items[key]; !found {
		return false
	}
	delete(c.items, key)
	c.policy.Remove(key)
	return true
}

func (c *Cache) Len() int {
	c.mu.Lock()
	defer c.mu.Unlock()
	return len(c.items)
}
