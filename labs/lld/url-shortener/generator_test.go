package urlshortener

import (
	"bytes"
	"sync"
	"testing"
)

func TestEncode(t *testing.T) {
	for n, want := range map[uint64]Code{
		0: "0000000", 61: "000000Z", 62: "0000010", 1_000_000: "0004c92", Space - 1: "ZZZZZZZ",
	} {
		if got := encode(n); got != want {
			t.Errorf("encode(%d) = %s, want %s", n, got, want)
		}
	}
}

func TestScrambleExample(t *testing.T) {
	for id, want := range map[uint64]Code{1_000_000: "ZiKOg2Q", 1_000_001: "BCtC8qL", 1_000_002: "dWcq0OG"} {
		if got := encode(scramble(id)); got != want {
			t.Errorf("id %d: got %s, want %s", id, got, want)
		}
	}
}

// 62^3 has the same prime factors as 62^7, so mul is a bijection there too.
// Check every value: no two ids share an output.
func TestPermuteIsABijection(t *testing.T) {
	const small = 62 * 62 * 62
	seen := make([]bool, small)
	for id := uint64(0); id < small; id++ {
		v := permute(id, mul, small)
		if seen[v] {
			t.Fatalf("id %d repeats output %d", id, v)
		}
		seen[v] = true
	}
}

func TestCounterReservesOnlyWhenEmpty(t *testing.T) {
	blocks := NewMemoryBlocks(0)
	g := NewCounterGenerator(blocks, 10)
	for range 25 {
		if _, err := g.Next(); err != nil {
			t.Fatal(err)
		}
	}
	if blocks.Calls() != 3 { // ids 0-9, 10-19, 20-29
		t.Fatalf("reserved %d blocks", blocks.Calls())
	}
}

// 50 goroutines empty many small blocks at once. The lock is held during
// Reserve, so no block is reserved twice or wasted.
func TestCounterConcurrentRefill(t *testing.T) {
	blocks := NewMemoryBlocks(0)
	g := NewCounterGenerator(blocks, 7)
	var mu sync.Mutex
	seen := map[Code]bool{}
	var wg sync.WaitGroup
	for range 50 {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for range 100 {
				c, err := g.Next()
				if err != nil {
					t.Error(err)
					return
				}
				mu.Lock()
				if seen[c] {
					t.Errorf("duplicate %s", c)
				}
				seen[c] = true
				mu.Unlock()
			}
		}()
	}
	wg.Wait()
	if want := (5000 + 6) / 7; blocks.Calls() != want {
		t.Fatalf("reserved %d blocks, want %d", blocks.Calls(), want)
	}
}

func TestCounterStopsAtSpace(t *testing.T) {
	g := NewCounterGenerator(NewMemoryBlocks(Space-2), 10)
	for range 2 {
		if _, err := g.Next(); err != nil {
			t.Fatal(err)
		}
	}
	if _, err := g.Next(); err != ErrExhausted {
		t.Fatalf("got %v, want ErrExhausted", err)
	}
}

func TestRandomGenerator(t *testing.T) {
	g := RandomGenerator{}
	for range 1000 {
		c, err := g.Next()
		if err != nil {
			t.Fatal(err)
		}
		if len(c) != CodeLen {
			t.Fatalf("code %q", c)
		}
		for i := 0; i < len(c); i++ {
			if !isBase62(c[i]) {
				t.Fatalf("code %q", c)
			}
		}
	}
	// The same random bytes give the same code: collisions are possible,
	// so Create must rely on Insert and retry.
	a, _ := RandomGenerator{Rand: bytes.NewReader(bytes.Repeat([]byte{7}, 64))}.Next()
	b, _ := RandomGenerator{Rand: bytes.NewReader(bytes.Repeat([]byte{7}, 64))}.Next()
	if a != b {
		t.Fatalf("%s != %s", a, b)
	}
}
