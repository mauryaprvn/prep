package nongeneric

// LRU orders keys by their last access and evicts the key with the oldest one.
// The map finds a key's node in O(1); the doubly linked list keeps the order.
type LRU struct {
	nodes map[string]*node
	head  node // sentinel: head.next is the most recent key
	tail  node // sentinel: tail.prev is the least recent key
}

// node is one key in the recency list.
type node struct {
	key        string
	prev, next *node
}

func NewLRU() *LRU {
	l := &LRU{nodes: make(map[string]*node)}
	l.head.next = &l.tail
	l.tail.prev = &l.head
	return l
}

// Add puts a new key at the front. Case 1.
func (l *LRU) Add(key string) {
	n := &node{key: key}
	l.nodes[key] = n
	l.pushFront(n)
}

// Access moves a key to the front. Cases 2 and 4.
func (l *LRU) Access(key string) {
	n := l.nodes[key]
	l.unlink(n)
	l.pushFront(n)
}

// Remove takes a key out of the list and the map. Case 6.
func (l *LRU) Remove(key string) {
	l.unlink(l.nodes[key])
	delete(l.nodes, key)
}

// Evict removes and returns the least recent key. Case 5.
func (l *LRU) Evict() (string, bool) {
	key, ok := l.Oldest()
	if ok {
		l.Remove(key)
	}
	return key, ok
}

// Oldest returns the least recent key and changes nothing.
func (l *LRU) Oldest() (string, bool) {
	if len(l.nodes) == 0 {
		return "", false
	}
	return l.tail.prev.key, true
}

func (l *LRU) Len() int { return len(l.nodes) }

// pushFront and unlink are the only code that writes list pointers.
// The sentinels mean neither one checks for nil.

func (l *LRU) pushFront(n *node) {
	n.prev = &l.head
	n.next = l.head.next
	l.head.next.prev = n
	l.head.next = n
}

func (l *LRU) unlink(n *node) {
	n.prev.next = n.next
	n.next.prev = n.prev
}
