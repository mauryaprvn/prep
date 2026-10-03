package urlshortener

import (
	"errors"
	"sync"
	"sync/atomic"
	"time"
)

// ClickStore is called by ClickCounter.Flush, outside its lock; implemented by MemoryClicks.
// AddClicks adds every count in the batch, or none of them.
type ClickStore interface {
	AddClicks(batch map[Code]int64) error
}

// ClickCounter counts clicks in memory and writes them to a ClickStore in
// batches. Record holds the lock for one map update. Flush holds it only to
// swap the map; the store write runs after the unlock.
type ClickCounter struct {
	mu         sync.Mutex
	pending    map[Code]int64
	maxPending int // distinct codes kept between flushes; bounds the memory
	store      ClickStore
	dropped    atomic.Int64

	stop     chan struct{}
	done     chan struct{}
	once     sync.Once
	closeErr error // set by run before done closes
}

// NewClickCounter starts one flusher goroutine. every = 0 turns off the timer;
// the caller then calls Flush.
func NewClickCounter(store ClickStore, maxPending int, every time.Duration) *ClickCounter {
	c := &ClickCounter{
		pending:    make(map[Code]int64),
		maxPending: maxPending,
		store:      store,
		stop:       make(chan struct{}),
		done:       make(chan struct{}),
	}
	go c.run(every)
	return c
}

func (c *ClickCounter) Record(code Code) {
	c.mu.Lock()
	defer c.mu.Unlock()
	if _, ok := c.pending[code]; !ok && len(c.pending) >= c.maxPending {
		c.dropped.Add(1) // a new code when the map is full: count the loss, never wait
		return
	}
	c.pending[code]++
}

// Flush writes the pending counts. If the store fails, the counts go back
// into the map, so the next Flush writes them.
func (c *ClickCounter) Flush() error {
	c.mu.Lock()
	batch := c.pending
	c.pending = make(map[Code]int64, len(batch))
	c.mu.Unlock()

	if len(batch) == 0 {
		return nil
	}
	err := c.store.AddClicks(batch) // no lock held: Record keeps going
	if err != nil {
		c.mu.Lock()
		for code, n := range batch {
			if _, ok := c.pending[code]; ok || len(c.pending) < c.maxPending {
				c.pending[code] += n
			} else {
				c.dropped.Add(n)
			}
		}
		c.mu.Unlock()
	}
	return err
}

// Dropped returns the clicks lost because the map was full.
func (c *ClickCounter) Dropped() int64 { return c.dropped.Load() }

// Close stops the timer and writes what is left. Call it after the HTTP
// server stops, so no Record arrives after the last Flush.
func (c *ClickCounter) Close() error {
	c.once.Do(func() { close(c.stop) })
	<-c.done
	return c.closeErr
}

func (c *ClickCounter) run(every time.Duration) {
	defer close(c.done)
	var tick <-chan time.Time // nil: never fires
	if every > 0 {
		t := time.NewTicker(every)
		defer t.Stop()
		tick = t.C
	}
	for {
		select {
		case <-tick:
			c.Flush() // a failed batch stays pending for the next tick
		case <-c.stop:
			c.closeErr = c.Flush()
			return
		}
	}
}

var errStoreDown = errors.New("click store down")

// MemoryClicks is an in-memory ClickStore for tests.
type MemoryClicks struct {
	mu     sync.Mutex
	counts map[Code]int64
	fail   int // the next fail calls to AddClicks return errStoreDown
}

func NewMemoryClicks() *MemoryClicks { return &MemoryClicks{counts: make(map[Code]int64)} }

func (m *MemoryClicks) AddClicks(batch map[Code]int64) error {
	m.mu.Lock()
	defer m.mu.Unlock()
	if m.fail > 0 {
		m.fail--
		return errStoreDown
	}
	for code, n := range batch {
		m.counts[code] += n
	}
	return nil
}

// FailNext makes the next n calls to AddClicks fail.
func (m *MemoryClicks) FailNext(n int) {
	m.mu.Lock()
	defer m.mu.Unlock()
	m.fail = n
}

func (m *MemoryClicks) Count(c Code) int64 {
	m.mu.Lock()
	defer m.mu.Unlock()
	return m.counts[c]
}
