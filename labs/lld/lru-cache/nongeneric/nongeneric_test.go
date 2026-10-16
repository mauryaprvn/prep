package nongeneric

import (
	"fmt"
	"math/rand"
	"testing"

	"prep/lrucache"
)

func newCache(t *testing.T, policy string, capacity int) *Cache {
	t.Helper()
	p, err := NewPolicy(policy)
	if err != nil {
		t.Fatal(err)
	}
	c, err := New(capacity, p)
	if err != nil {
		t.Fatal(err)
	}
	return c
}

// LeetCode 146, example 1.
func TestLRULeetCode146(t *testing.T) {
	c := newCache(t, "lru", 2)
	c.Put("1", "1")
	c.Put("2", "2")
	steps := []struct{ op, key, want string }{
		{"get", "1", "1"}, {"put", "3", "evict 2"}, {"get", "2", "miss"},
		{"put", "4", "evict 1"}, {"get", "1", "miss"}, {"get", "3", "3"}, {"get", "4", "4"},
	}
	run(t, c, steps)
}

// LeetCode 460, example 1.
func TestLFULeetCode460(t *testing.T) {
	c := newCache(t, "lfu", 2)
	c.Put("1", "1")
	c.Put("2", "2")
	steps := []struct{ op, key, want string }{
		{"get", "1", "1"}, {"put", "3", "evict 2"}, {"get", "2", "miss"}, {"get", "3", "3"},
		{"put", "4", "evict 1"}, {"get", "1", "miss"}, {"get", "3", "3"}, {"get", "4", "4"},
	}
	run(t, c, steps)
}

func run(t *testing.T, c *Cache, steps []struct{ op, key, want string }) {
	t.Helper()
	for _, s := range steps {
		var got string
		if s.op == "get" {
			got = "miss"
			if v, ok := c.Get(s.key); ok {
				got = v
			}
		} else {
			got = "no eviction"
			if k, ok := c.Put(s.key, s.key); ok {
				got = "evict " + k
			}
		}
		if got != s.want {
			t.Fatalf("%s %s = %q, want %q", s.op, s.key, got, s.want)
		}
	}
}

// The generic and the non-generic cache get the same random operations and
// must return the same result for every one.
func TestSameResultsAsGeneric(t *testing.T) {
	for _, name := range []string{"lru", "lfu"} {
		for capacity := 1; capacity <= 5; capacity++ {
			plain := newCache(t, name, capacity)
			gp, _ := lrucache.NewPolicy[string](name)
			gen, _ := lrucache.New[string, string](capacity, gp)

			r := rand.New(rand.NewSource(int64(capacity)))
			for i := 0; i < 20000; i++ {
				k := fmt.Sprint(r.Intn(8))
				var a, b string
				switch r.Intn(3) {
				case 0:
					v := fmt.Sprint(i)
					k1, ok1 := plain.Put(k, v)
					k2, ok2 := gen.Put(k, v)
					a, b = fmt.Sprint(k1, ok1), fmt.Sprint(k2, ok2)
				case 1:
					v1, ok1 := plain.Get(k)
					v2, ok2 := gen.Get(k)
					a, b = fmt.Sprint(v1, ok1), fmt.Sprint(v2, ok2)
				default:
					a, b = fmt.Sprint(plain.Delete(k)), fmt.Sprint(gen.Delete(k))
				}
				if a != b || plain.Len() != gen.Len() {
					t.Fatalf("%s cap %d, step %d: non-generic %q, generic %q", name, capacity, i, a, b)
				}
			}
		}
	}
}
