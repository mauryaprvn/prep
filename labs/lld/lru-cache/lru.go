package lrucache

// LRU orders keys by their last access and evicts the key with the oldest one.
// The map finds a key's node in O(1); the doubly linked list keeps the order.
type LRU[K comparable] struct {
	nodes map[K]*node[K]
	head  node[K] // sentinel: head.next is the most recent key
	tail  node[K] // sentinel: tail.prev is the least recent key
}

// node is one key in the recency list.
type node[K comparable] struct {
	key        K
	prev, next *node[K]
}

func NewLRU[K comparable]() *LRU[K] {
	l := &LRU[K]{nodes: make(map[K]*node[K])}
	l.head.next = &l.tail
	l.tail.prev = &l.head
	return l
}

// Add puts a new key at the front. Case 1.
func (l *LRU[K]) Add(key K) {
	n := &node[K]{key: key}
	l.nodes[key] = n
	l.pushFront(n)
}

// Access moves a key to the front. Cases 2 and 4.
func (l *LRU[K]) Access(key K) {
	n := l.nodes[key]
	l.unlink(n)
	l.pushFront(n)
}

// Remove takes a key out of the list and the map. Case 6.
func (l *LRU[K]) Remove(key K) {
	l.unlink(l.nodes[key])
	delete(l.nodes, key)
}

// Evict removes and returns the least recent key. Case 5.
func (l *LRU[K]) Evict() (K, bool) {
	key, ok := l.Oldest()
	if ok {
		l.Remove(key)
	}
	return key, ok
}

// Oldest returns the least recent key and changes nothing.
func (l *LRU[K]) Oldest() (K, bool) {
	if len(l.nodes) == 0 {
		var zero K
		return zero, false
	}
	return l.tail.prev.key, true
}

func (l *LRU[K]) Len() int { return len(l.nodes) }

// pushFront and unlink are the only code that writes list pointers.
// The sentinels mean neither one checks for nil.

func (l *LRU[K]) pushFront(n *node[K]) {
	n.prev = &l.head
	n.next = l.head.next
	l.head.next.prev = n
	l.head.next = n
}

func (l *LRU[K]) unlink(n *node[K]) {
	n.prev.next = n.next
	n.next.prev = n.prev
}
