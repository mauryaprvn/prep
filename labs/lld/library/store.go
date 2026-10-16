package library

import (
	"sort"
	"sync"
)

// MemoryStore keeps books, copies and members in memory. Its lock guards only
// its maps, and it releases the lock before it returns, so a caller never
// holds it together with a Book or Member lock.
type MemoryStore struct {
	mu        sync.RWMutex
	books     map[ISBN]*Book
	byBarcode map[Barcode]*Book
	members   map[MemberID]*Member
}

func NewMemoryStore() *MemoryStore {
	return &MemoryStore{
		books:     make(map[ISBN]*Book),
		byBarcode: make(map[Barcode]*Book),
		members:   make(map[MemberID]*Member),
	}
}

func (s *MemoryStore) AddBook(b *Book) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if _, ok := s.books[b.Info.ISBN]; ok {
		return ErrExists
	}
	s.books[b.Info.ISBN] = b
	return nil
}

func (s *MemoryStore) AddMember(m *Member) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if _, ok := s.members[m.ID]; ok {
		return ErrExists
	}
	s.members[m.ID] = m
	return nil
}

func (s *MemoryStore) LinkCopy(code Barcode, isbn ISBN) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	b, ok := s.books[isbn]
	if !ok {
		return ErrNoBook
	}
	if _, ok := s.byBarcode[code]; ok {
		return ErrExists
	}
	s.byBarcode[code] = b
	return nil
}

func (s *MemoryStore) Book(isbn ISBN) (*Book, error) {
	s.mu.RLock()
	defer s.mu.RUnlock()
	if b, ok := s.books[isbn]; ok {
		return b, nil
	}
	return nil, ErrNoBook
}

func (s *MemoryStore) BookOf(code Barcode) (*Book, error) {
	s.mu.RLock()
	defer s.mu.RUnlock()
	if b, ok := s.byBarcode[code]; ok {
		return b, nil
	}
	return nil, ErrNoCopy
}

func (s *MemoryStore) Member(id MemberID) (*Member, error) {
	s.mu.RLock()
	defer s.mu.RUnlock()
	if m, ok := s.members[id]; ok {
		return m, nil
	}
	return nil, ErrNoMember
}

// Books returns every book, ordered by ISBN.
func (s *MemoryStore) Books() []*Book {
	s.mu.RLock()
	defer s.mu.RUnlock()
	out := make([]*Book, 0, len(s.books))
	for _, b := range s.books {
		out = append(out, b)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].Info.ISBN < out[j].Info.ISBN })
	return out
}
