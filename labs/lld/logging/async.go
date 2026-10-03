package logging

import (
	"errors"
	"sync"
	"sync/atomic"
	"time"
)

// Overflow says what Write does when the queue is full.
type Overflow int

const (
	Block          Overflow = iota // wait for room; no record is lost
	DropBelowError                 // drop Debug, Info and Warn; Error still waits
)

// entry is one item on the queue: an encoded record or a flush marker.
type entry struct {
	buf   *[]byte    // encoded record; nil for a flush marker
	flush chan error // non-nil for a flush marker; gets the Sync result
}

// AsyncSink encodes on the caller's goroutine and writes on its own
// writer goroutine. The writer goroutine is the only one that calls out.
type AsyncSink struct {
	enc    Encoder
	out    Output
	policy Overflow
	queue  chan entry

	mu     sync.RWMutex // Write and Flush hold it to read; Close holds it to write
	closed bool

	done     chan struct{} // closed when the writer goroutine exits
	closeErr error         // set by the writer goroutine before done
	dropped  atomic.Int64  // drops not reported yet
	total    atomic.Int64  // all drops since start
	failed   atomic.Int64  // Output.Write errors
	pool     sync.Pool
}

// NewAsyncSink starts the writer goroutine. size is the queue capacity.
func NewAsyncSink(enc Encoder, out Output, size int, policy Overflow) *AsyncSink {
	s := &AsyncSink{
		enc:    enc,
		out:    out,
		policy: policy,
		queue:  make(chan entry, size),
		done:   make(chan struct{}),
	}
	s.pool.New = func() any { b := make([]byte, 0, 512); return &b }
	go s.run()
	return s
}

func (s *AsyncSink) Write(r Record) error {
	s.mu.RLock()
	defer s.mu.RUnlock()
	if s.closed { // Case 5
		return ErrClosed
	}
	// Encode now, on the caller's goroutine: the bytes are a snapshot of
	// every field value at the moment of the call.
	bp := s.pool.Get().(*[]byte)
	*bp = s.enc.Encode((*bp)[:0], r)
	e := entry{buf: bp}

	select {
	case s.queue <- e: // Case 1: room in the queue
		return nil
	default:
	}
	if s.policy == DropBelowError && r.Level < Error { // Case 3
		s.dropped.Add(1)
		s.total.Add(1)
		s.put(bp)
		return nil
	}
	s.queue <- e // Case 2 (Block) and Case 4 (Error under DropBelowError)
	return nil
}

// Flush returns after every record queued before the call is written and
// out.Sync has run. The marker travels the same FIFO queue as records.
func (s *AsyncSink) Flush() error {
	ack := make(chan error, 1)
	s.mu.RLock()
	if s.closed {
		s.mu.RUnlock()
		return ErrClosed
	}
	s.queue <- entry{flush: ack}
	s.mu.RUnlock()
	return <-ack
}

// Close stops new writes, waits for the queue to drain, then syncs and
// closes the output. A second Close returns nil.
func (s *AsyncSink) Close() error {
	s.mu.Lock() // waits until no Write or Flush is inside a send
	if s.closed {
		s.mu.Unlock()
		<-s.done
		return nil
	}
	s.closed = true
	close(s.queue) // safe: every sender holds RLock, and none does now
	s.mu.Unlock()
	<-s.done
	return s.closeErr
}

// Dropped is the number of records dropped since start.
func (s *AsyncSink) Dropped() int64 { return s.total.Load() }

// Failed is the number of Output.Write calls that returned an error.
func (s *AsyncSink) Failed() int64 { return s.failed.Load() }

func (s *AsyncSink) run() {
	defer close(s.done)
	for e := range s.queue { // ends when Close closes the queue and it is empty
		if e.flush != nil {
			s.reportDrops()
			e.flush <- s.out.Sync()
			continue
		}
		s.write(*e.buf)
		s.put(e.buf)
		s.reportDrops()
	}
	s.reportDrops()
	s.closeErr = errors.Join(s.out.Sync(), s.out.Close())
}

func (s *AsyncSink) write(b []byte) {
	if _, err := s.out.Write(b); err != nil {
		s.failed.Add(1)
	}
}

// reportDrops writes one Warn record for drops since the last report, so a
// reader of the log sees the gap and its size.
func (s *AsyncSink) reportDrops() {
	n := s.dropped.Swap(0)
	if n == 0 {
		return
	}
	r := Record{Time: time.Now(), Level: Warn, Logger: "logging",
		Msg: "records dropped: queue full", Fields: []Field{F("count", n)}}
	s.write(s.enc.Encode(nil, r))
}

func (s *AsyncSink) put(bp *[]byte) {
	if cap(*bp) <= 64<<10 { // do not keep one huge record's buffer forever
		s.pool.Put(bp)
	}
}
