package lrucache

import (
	"errors"
	"fmt"
	"math/rand"
	"slices"
	"sync"
	"testing"
)

func newCache(t *testing.T, policy string, capacity int) *Cache[string, string] {
	t.Helper()
	p, err := NewPolicy[string](policy)
	if err != nil {
		t.Fatal(err)
	}
	c, err := New[string, string](capacity, p)
	if err != nil {
		t.Fatal(err)
	}
	return c
}

func TestNewRejectsBadInput(t *testing.T) {
	if _, err := New[string, string](0, NewLRU[string]()); !errors.Is(err, ErrCapacity) {
		t.Fatalf("capacity 0: err = %v", err)
	}
	if _, err := New[string, string](2, nil); !errors.Is(err, ErrNoPolicy) {
		t.Fatalf("nil policy: err = %v", err)
	}
}

// LeetCode 146, example 1.
func TestLRUCacheLeetCode146(t *testing.T) {
	c := newCache(t, "lru", 2)
	c.Put("1", "1")
	c.Put("2", "2")
	mustGet(t, c, "1", "1")
	mustEvict(t, c, "3", "2")
	mustMiss(t, c, "2")
	mustEvict(t, c, "4", "1")
	mustMiss(t, c, "1")
	mustGet(t, c, "3", "3")
	mustGet(t, c, "4", "4")
}

// LeetCode 460, example 1.
func TestLFUCacheLeetCode460(t *testing.T) {
	c := newCache(t, "lfu", 2)
	c.Put("1", "1")
	c.Put("2", "2")
	mustGet(t, c, "1", "1")
	mustEvict(t, c, "3", "2") // 1 has frequency 2, 2 has 1
	mustMiss(t, c, "2")
	mustGet(t, c, "3", "3")
	mustEvict(t, c, "4", "1") // tie at 2; 1 is the least recent
	mustMiss(t, c, "1")
	mustGet(t, c, "3", "3")
	mustGet(t, c, "4", "4")
}

func TestPutPresentKeyNeverEvicts(t *testing.T) {
	for _, p := range []string{"lru", "lfu"} {
		c := newCache(t, p, 2)
		c.Put("a", "1")
		c.Put("b", "2")
		if k, evicted := c.Put("a", "9"); evicted {
			t.Fatalf("%s: replace evicted %q", p, k)
		}
		mustGet(t, c, "a", "9")
		if c.Len() != 2 {
			t.Fatalf("%s: Len = %d", p, c.Len())
		}
	}
}

// With add-then-evict, LFU would evict c itself: c is the only key at frequency 1.
func TestPutEvictsBeforeItAdds(t *testing.T) {
	c := newCache(t, "lfu", 2)
	c.Put("a", "1")
	c.Put("b", "2")
	c.Get("a")
	c.Get("b") // a:2, b:2
	mustEvict(t, c, "c", "a")
	mustGet(t, c, "c", "c")
}

// Delete empties LFU's bucket 1, so minFreq is unknown until Put c sets it to 1.
func TestDeleteThenRefill(t *testing.T) {
	victim := map[string]string{"lru": "b", "lfu": "c"}
	for _, p := range []string{"lru", "lfu"} {
		c := newCache(t, p, 2)
		c.Put("a", "1")
		c.Put("b", "2")
		c.Get("b") // LRU order: b a. LFU: a:1, b:2
		if !c.Delete("a") || c.Delete("a") {
			t.Fatalf("%s: Delete should report true, then false", p)
		}
		c.Put("c", "3") // LRU order: c b. LFU: b:2, c:1
		mustEvict(t, c, "d", victim[p])
	}
}

func TestConcurrentUseKeepsMapAndPolicyInStep(t *testing.T) {
	for _, p := range []string{"lru", "lfu"} {
		c := newCache(t, p, 16)
		var wg sync.WaitGroup
		for g := 0; g < 8; g++ {
			wg.Add(1)
			go func(seed int64) {
				defer wg.Done()
				r := rand.New(rand.NewSource(seed))
				for i := 0; i < 5000; i++ {
					k := fmt.Sprint(r.Intn(40))
					switch r.Intn(3) {
					case 0:
						c.Put(k, k)
					case 1:
						c.Get(k)
					default:
						c.Delete(k)
					}
				}
			}(int64(g))
		}
		wg.Wait()

		keys := make([]string, 0, len(c.items))
		for k := range c.items {
			keys = append(keys, k)
		}
		got := drain(c.policy)
		slices.Sort(keys)
		slices.Sort(got)
		if len(keys) > 16 || !slices.Equal(keys, got) {
			t.Fatalf("%s: map keys %v, policy keys %v", p, keys, got)
		}
	}
}

func mustGet(t *testing.T, c *Cache[string, string], k, want string) {
	t.Helper()
	if v, ok := c.Get(k); !ok || v != want {
		t.Fatalf("Get(%q) = %q, %v; want %q", k, v, ok, want)
	}
}

func mustMiss(t *testing.T, c *Cache[string, string], k string) {
	t.Helper()
	if v, ok := c.Get(k); ok {
		t.Fatalf("Get(%q) = %q; want a miss", k, v)
	}
}

// mustEvict puts k (value k) and checks which key left.
func mustEvict(t *testing.T, c *Cache[string, string], k, victim string) {
	t.Helper()
	if got, ok := c.Put(k, k); !ok || got != victim {
		t.Fatalf("Put(%q) evicted %q, %v; want %q", k, got, ok, victim)
	}
}
