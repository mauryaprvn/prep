package musicstreaming

import (
	"errors"
	"fmt"
	"sync"
	"testing"
)

// The playlist holds B two times. Maya and Ravi each remove one B at the same
// time. With entry IDs, each removes the entry that they saw.
func TestRemoveByEntryID(t *testing.T) {
	store := NewPlaylistStore()
	id := store.Create(maya, "Road Trip", true)
	var e []EntryID
	for _, tr := range []TrackID{"A", "B", "C", "B"} {
		x, err := store.Add(id, maya, tr)
		if err != nil {
			t.Fatal(err)
		}
		e = append(e, x)
	}
	var wg sync.WaitGroup
	for _, r := range []struct {
		by    UserID
		entry EntryID
	}{{maya, e[3]}, {ravi, e[1]}} {
		wg.Add(1)
		go func() {
			defer wg.Done()
			if err := store.Remove(id, r.by, r.entry); err != nil {
				t.Error(err)
			}
		}()
	}
	wg.Wait()
	got, _ := store.Tracks(id)
	if fmt.Sprint(got) != "[A C]" {
		t.Fatalf("got %v, want [A C]", got)
	}
	p, _ := store.Get(id)
	if err := store.Remove(id, maya, e[1]); err != nil {
		t.Fatal(err)
	}
	if q, _ := store.Get(id); q.Version != p.Version {
		t.Fatal("a second remove of one entry must change nothing")
	}
}

func TestOnlyEditorsEdit(t *testing.T) {
	store := NewPlaylistStore()
	id := store.Create(maya, "Private", false)
	if _, err := store.Add(id, ravi, "A"); !errors.Is(err, ErrForbidden) {
		t.Fatalf("Ravi on a private playlist: %v", err)
	}
	if _, err := store.Add(id, maya, "A"); err != nil {
		t.Fatal(err)
	}
}
