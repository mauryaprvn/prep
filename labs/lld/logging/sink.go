package logging

import (
	"errors"
	"sync"
)

// SyncSink encodes and writes on the caller's goroutine, under one lock.
// Use it for stderr, tests, and outputs that are fast and never block.
type SyncSink struct {
	mu     sync.Mutex
	enc    Encoder
	out    Output
	buf    []byte // reused under mu, so a write allocates nothing
	closed bool
}

func NewSyncSink(enc Encoder, out Output) *SyncSink {
	return &SyncSink{enc: enc, out: out}
}

func (s *SyncSink) Write(r Record) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.closed {
		return ErrClosed
	}
	s.buf = s.enc.Encode(s.buf[:0], r)
	_, err := s.out.Write(s.buf) // one record, one Write call
	return err
}

func (s *SyncSink) Flush() error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.closed {
		return ErrClosed
	}
	return s.out.Sync()
}

func (s *SyncSink) Close() error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.closed {
		return nil
	}
	s.closed = true
	return errors.Join(s.out.Sync(), s.out.Close())
}
