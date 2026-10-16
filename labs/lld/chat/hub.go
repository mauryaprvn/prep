package chat

import (
	"sync"
	"time"
)

// QueueSize is how many events a device may fall behind before the server
// closes its connection.
const QueueSize = 64

// Conn is the connection of one device. Chats push events into its
// queue; one socket goroutine reads them from Events.
type Conn struct {
	User   UserID
	Device DeviceID

	mu     sync.Mutex // guards closed and each send on queue
	closed bool
	queue  chan Event
}

func newConn(u UserID, d DeviceID) *Conn {
	return &Conn{User: u, Device: d, queue: make(chan Event, QueueSize)}
}

// Events returns the queue. The server closes it when the connection closes.
func (c *Conn) Events() <-chan Event { return c.queue }

// push puts ev in the queue and never waits. A full queue means that the
// device cannot keep up, so push closes the connection. The device syncs
// when it reconnects.
func (c *Conn) push(ev Event) {
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.closed {
		return
	}
	select {
	case c.queue <- ev:
	default:
		c.closeLocked()
	}
}

func (c *Conn) close() {
	c.mu.Lock()
	defer c.mu.Unlock()
	c.closeLocked()
}

func (c *Conn) closeLocked() {
	if !c.closed {
		c.closed = true
		close(c.queue)
	}
}

// Hub maps each user to the open connections of their devices.
type Hub struct {
	mu       sync.RWMutex
	conns    map[UserID]map[DeviceID]*Conn
	lastSeen map[UserID]time.Time
	now      func() time.Time
}

func newHub(now func() time.Time) *Hub {
	return &Hub{
		conns:    make(map[UserID]map[DeviceID]*Conn),
		lastSeen: make(map[UserID]time.Time),
		now:      now,
	}
}

// add registers c. A new connection from the same device replaces the old one.
func (h *Hub) add(c *Conn) {
	h.mu.Lock()
	defer h.mu.Unlock()
	devs := h.conns[c.User]
	if devs == nil {
		devs = make(map[DeviceID]*Conn)
		h.conns[c.User] = devs
	}
	if old := devs[c.Device]; old != nil {
		old.close()
	}
	devs[c.Device] = c
}

// remove unregisters c. It keeps a newer connection of the same device.
func (h *Hub) remove(c *Conn) {
	h.mu.Lock()
	defer h.mu.Unlock()
	devs := h.conns[c.User]
	if devs[c.Device] != c {
		return
	}
	delete(devs, c.Device)
	if len(devs) == 0 {
		delete(h.conns, c.User)
		h.lastSeen[c.User] = h.now()
	}
}

// push sends ev to every connection of u and reports whether u has one.
func (h *Hub) push(u UserID, ev Event) bool {
	h.mu.RLock()
	defer h.mu.RUnlock()
	for _, c := range h.conns[u] {
		c.push(ev)
	}
	return len(h.conns[u]) > 0
}

// presence reports whether u is online, and when their last connection closed.
func (h *Hub) presence(u UserID) (online bool, lastSeen time.Time) {
	h.mu.RLock()
	defer h.mu.RUnlock()
	return len(h.conns[u]) > 0, h.lastSeen[u]
}
