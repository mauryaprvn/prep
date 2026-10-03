package urlshortener

import "sync"

// LinkStore is called by Shortener; implemented by MemoryStore.
// In a database, Code is the primary key, and a deleted link keeps its row.
type LinkStore interface {
	// Insert saves l if no link has l.Code, in any status. Otherwise it
	// returns ErrCodeTaken. The check and the write are one atomic step.
	Insert(l Link) error
	// Get returns the link for c, or ErrNotFound.
	Get(c Code) (Link, error)
	// Update runs fn on the current link and saves the result if fn returns
	// nil. No other write to c runs between the read and the save.
	Update(c Code, fn func(*Link) error) error
}

// MemoryStore keeps links in a map. Readers share the lock; writers hold it
// for one map operation and never for I/O.
type MemoryStore struct {
	mu    sync.RWMutex
	links map[Code]Link
}

func NewMemoryStore() *MemoryStore { return &MemoryStore{links: make(map[Code]Link)} }

func (s *MemoryStore) Insert(l Link) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if _, taken := s.links[l.Code]; taken { // a tombstone also counts
		return ErrCodeTaken
	}
	s.links[l.Code] = l
	return nil
}

func (s *MemoryStore) Get(c Code) (Link, error) {
	s.mu.RLock()
	defer s.mu.RUnlock()
	l, ok := s.links[c]
	if !ok {
		return Link{}, ErrNotFound
	}
	return l, nil
}

func (s *MemoryStore) Update(c Code, fn func(*Link) error) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	l, ok := s.links[c]
	if !ok {
		return ErrNotFound
	}
	if err := fn(&l); err != nil {
		return err // nothing saved
	}
	s.links[c] = l
	return nil
}
