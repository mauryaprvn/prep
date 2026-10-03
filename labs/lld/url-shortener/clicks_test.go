package urlshortener

import (
	"errors"
	"sync"
	"testing"
	"time"
)

func TestClicksAddUp(t *testing.T) {
	store := NewMemoryClicks()
	c := NewClickCounter(store, 100, 0)
	for range 3 {
		c.Record("ZiKOg2Q")
	}
	c.Record("go-tips")
	if err := c.Flush(); err != nil {
		t.Fatal(err)
	}
	if store.Count("ZiKOg2Q") != 3 || store.Count("go-tips") != 1 {
		t.Fatalf("counts %d %d", store.Count("ZiKOg2Q"), store.Count("go-tips"))
	}
	if err := c.Close(); err != nil {
		t.Fatal(err)
	}
}

// The store fails once. The batch goes back into the map, merges with new
// clicks, and the next Flush writes the sum.
func TestFailedFlushKeepsCounts(t *testing.T) {
	store := NewMemoryClicks()
	c := NewClickCounter(store, 100, 0)
	defer c.Close()
	c.Record("ZiKOg2Q")
	c.Record("ZiKOg2Q")
	store.FailNext(1)
	if err := c.Flush(); !errors.Is(err, errStoreDown) {
		t.Fatalf("got %v", err)
	}
	c.Record("ZiKOg2Q")
	if err := c.Flush(); err != nil {
		t.Fatal(err)
	}
	if n := store.Count("ZiKOg2Q"); n != 3 {
		t.Fatalf("count %d", n)
	}
}

func TestFullMapDropsNewCodes(t *testing.T) {
	store := NewMemoryClicks()
	c := NewClickCounter(store, 2, 0)
	defer c.Close()
	c.Record("a")
	c.Record("b")
	c.Record("c") // a third code: dropped and counted
	c.Record("a") // a known code still counts
	c.Flush()
	if store.Count("a") != 2 || store.Count("c") != 0 || c.Dropped() != 1 {
		t.Fatalf("a=%d c=%d dropped=%d", store.Count("a"), store.Count("c"), c.Dropped())
	}
}

// 8 goroutines record while the timer flushes every millisecond and the
// store fails now and then. After Close, no click is lost.
func TestConcurrentRecordAndFlush(t *testing.T) {
	store := NewMemoryClicks()
	c := NewClickCounter(store, 100, time.Millisecond)
	codes := []Code{"a", "b", "c", "d", "e"}
	var wg sync.WaitGroup
	for g := range 8 {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for i := range 10_000 {
				c.Record(codes[(g+i)%len(codes)])
				if i%2500 == 0 {
					store.FailNext(1)
				}
			}
		}()
	}
	wg.Wait()
	store.FailNext(0)
	if err := c.Close(); err != nil {
		t.Fatal(err)
	}
	var total int64
	for _, code := range codes {
		total += store.Count(code)
	}
	if total != 80_000 || c.Dropped() != 0 {
		t.Fatalf("total %d, dropped %d", total, c.Dropped())
	}
}

// go test -bench Record -run ^$ : the cost that every redirect pays.
func BenchmarkRecord(b *testing.B) {
	c := NewClickCounter(NewMemoryClicks(), 100_000, 0)
	defer c.Close()
	b.RunParallel(func(pb *testing.PB) {
		for pb.Next() {
			c.Record("ZiKOg2Q")
		}
	})
}
