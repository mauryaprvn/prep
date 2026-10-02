package splitwise

import "sync"

// GroupStore finds a group by ID. A database version loads the group's rows
// inside a transaction instead of returning a shared pointer.
type GroupStore interface {
	Get(id string) (*Group, error)
}

type MemoryStore struct {
	mu     sync.RWMutex
	groups map[string]*Group
}

func NewMemoryStore(groups ...*Group) *MemoryStore {
	s := &MemoryStore{groups: make(map[string]*Group)}
	for _, g := range groups {
		s.groups[g.ID] = g
	}
	return s
}

func (s *MemoryStore) Get(id string) (*Group, error) {
	s.mu.RLock()
	defer s.mu.RUnlock()
	g, ok := s.groups[id]
	if !ok {
		return nil, ErrNotFound
	}
	return g, nil
}
