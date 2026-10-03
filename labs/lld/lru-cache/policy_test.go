package lrucache

import (
	"slices"
	"testing"
)

// drain evicts every key and returns them in eviction order.
func drain(p EvictionPolicy[string]) []string {
	var out []string
	for {
		k, ok := p.Evict()
		if !ok {
			return out
		}
		out = append(out, k)
	}
}

func TestLRUEvictsLeastRecent(t *testing.T) {
	l := NewLRU[string]()
	l.Add("a")
	l.Add("b")
	l.Add("c")
	l.Access("a") // order, most recent first: a c b
	if got, want := drain(l), []string{"b", "c", "a"}; !slices.Equal(got, want) {
		t.Fatalf("eviction order %v, want %v", got, want)
	}
	if l.Len() != 0 {
		t.Fatalf("Len = %d after drain", l.Len())
	}
}

func TestLRURemoveFromMiddle(t *testing.T) {
	l := NewLRU[string]()
	for _, k := range []string{"a", "b", "c"} {
		l.Add(k)
	}
	l.Remove("b")
	if got, want := drain(l), []string{"a", "c"}; !slices.Equal(got, want) {
		t.Fatalf("eviction order %v, want %v", got, want)
	}
}

func TestLFUEvictsLowestFrequency(t *testing.T) {
	f := NewLFU[string]()
	f.Add("a")
	f.Add("b")
	f.Add("c")
	f.Access("a")
	f.Access("a") // a:3
	f.Access("c") // c:2, b:1
	if got, want := drain(f), []string{"b", "c", "a"}; !slices.Equal(got, want) {
		t.Fatalf("eviction order %v, want %v", got, want)
	}
}

func TestLFUTieGoesToLeastRecent(t *testing.T) {
	f := NewLFU[string]()
	f.Add("a")
	f.Add("b")
	f.Access("b")
	f.Access("a") // both at 2; b reached 2 first, so b is the least recent in bucket 2
	if got, want := drain(f), []string{"b", "a"}; !slices.Equal(got, want) {
		t.Fatalf("eviction order %v, want %v", got, want)
	}
}

func TestLFUNewKeyIsTheFirstVictim(t *testing.T) {
	f := NewLFU[string]()
	f.Add("a")
	f.Access("a")
	f.Access("a") // a:3, minFreq 3
	f.Add("b")    // b:1, minFreq back to 1
	if k, _ := f.Evict(); k != "b" {
		t.Fatalf("evicted %q, want the new key b", k)
	}
}

// Remove can empty the bucket at minFreq. The next Evict must still find the
// lowest frequency, here 3, not the stale 1.
func TestLFURemoveLastKeyAtMinFreq(t *testing.T) {
	f := NewLFU[string]()
	f.Add("a")
	for i := 0; i < 4; i++ {
		f.Access("a") // a:5
	}
	f.Add("c")
	f.Access("c")
	f.Access("c") // c:3
	f.Add("b")    // b:1, minFreq 1
	f.Remove("b") // bucket 1 is empty; minFreq unknown
	if got, want := drain(f), []string{"c", "a"}; !slices.Equal(got, want) {
		t.Fatalf("eviction order %v, want %v", got, want)
	}
}

func TestLFUReAddStartsAtOne(t *testing.T) {
	f := NewLFU[string]()
	f.Add("a")
	f.Access("a")
	f.Access("a")
	f.Remove("a")
	f.Add("b")
	f.Access("b") // b:2
	f.Add("a")    // back at 1, history gone
	if k, _ := f.Evict(); k != "a" {
		t.Fatalf("evicted %q, want a (frequency 1)", k)
	}
}

func TestNewPolicy(t *testing.T) {
	for _, name := range []string{"lru", "LRU", "lfu", "Lfu"} {
		if _, err := NewPolicy[string](name); err != nil {
			t.Fatalf("NewPolicy(%q): %v", name, err)
		}
	}
	if _, err := NewPolicy[string]("fifo"); err == nil {
		t.Fatal("NewPolicy(fifo) returned no error")
	}
}
