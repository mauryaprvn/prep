package urlshortener

import (
	"crypto/rand"
	"io"
	"math/big"
	"sync"
)

// Generator is called by Shortener.Create; implemented by CounterGenerator and RandomGenerator.
// Next proposes a code. LinkStore.Insert decides whether the code is free.
type Generator interface {
	Next() (Code, error)
}

// BlockSource is called by CounterGenerator when its block is used up; implemented by MemoryBlocks.
// Reserve returns the first id of a range of n ids that no other caller gets.
// In a database it is one statement on one row:
//
//	UPDATE sequences SET next = next + $1 WHERE name = 'links' RETURNING next - $1
type BlockSource interface {
	Reserve(n uint64) (first uint64, err error)
}

// CounterGenerator hands out ids from a reserved block, then scrambles and
// encodes them. Each id comes from exactly one block, so generated codes
// never repeat across goroutines, instances or restarts.
type CounterGenerator struct {
	mu        sync.Mutex
	blocks    BlockSource
	blockSize uint64
	next, end uint64 // ids in [next, end) are reserved and unused
}

func NewCounterGenerator(blocks BlockSource, blockSize uint64) *CounterGenerator {
	return &CounterGenerator{blocks: blocks, blockSize: blockSize}
}

func (g *CounterGenerator) Next() (Code, error) {
	g.mu.Lock()
	defer g.mu.Unlock()
	// Case 2: the block is used up. The lock stays held during Reserve, so
	// exactly one caller reserves; the others wait for its block.
	if g.next == g.end {
		first, err := g.blocks.Reserve(g.blockSize)
		if err != nil {
			return "", err
		}
		g.next, g.end = first, first+g.blockSize
	}
	// Case 1: take the next id from memory.
	id := g.next
	if id >= Space { // the counter must never wrap: a wrapped id repeats a code
		return "", ErrExhausted
	}
	g.next++
	return encode(scramble(id)), nil
}

// RandomGenerator draws a uniform value in [0, Space) from a CSPRNG.
// Codes cannot be guessed, but two calls can return the same code.
type RandomGenerator struct {
	Rand io.Reader // crypto/rand.Reader in production
}

func (g RandomGenerator) Next() (Code, error) {
	r := g.Rand
	if r == nil {
		r = rand.Reader
	}
	n, err := rand.Int(r, new(big.Int).SetUint64(Space)) // uniform: no modulo bias
	if err != nil {
		return "", err
	}
	return encode(n.Uint64()), nil
}

// MemoryBlocks is an in-memory BlockSource for tests and a single process.
type MemoryBlocks struct {
	mu    sync.Mutex
	next  uint64
	calls int
}

func NewMemoryBlocks(first uint64) *MemoryBlocks { return &MemoryBlocks{next: first} }

func (m *MemoryBlocks) Reserve(n uint64) (uint64, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	first := m.next
	m.next += n
	m.calls++
	return first, nil
}

// Calls returns how many blocks were reserved.
func (m *MemoryBlocks) Calls() int {
	m.mu.Lock()
	defer m.mu.Unlock()
	return m.calls
}
