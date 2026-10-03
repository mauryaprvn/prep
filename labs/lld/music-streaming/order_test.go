package musicstreaming

import (
	"fmt"
	"testing"
	"time"
)

func ctxOf(ids ...string) Context {
	c := Context{Ref: ContextRef{PlaylistContext, "pl-1"}}
	for _, id := range ids {
		c.Tracks = append(c.Tracks, track(id, 3*time.Minute))
	}
	return c
}

func ids(items ...Item) string {
	s := ""
	for _, it := range items {
		s += string(it.Track.ID)
	}
	return s
}

// The order must play the queue first and keep the cursor on the context.
func TestQueuePlaysFirstAndCursorStays(t *testing.T) {
	o := NewPlayOrder(ctxOf("A", "B", "C", "D", "E"), 1, false, RepeatOff, &scriptRand{})
	o.Add(track("X", time.Minute))
	o.Add(track("Y", time.Minute))
	if got := fmt.Sprint(o.UpNext(10)); got != "[X Y C D E]" {
		t.Fatalf("up next %s", got)
	}
	x, _ := o.Next()
	y, _ := o.Next()
	c, _ := o.Next()
	if ids(x, y, c) != "XYC" {
		t.Fatalf("got %s, want XYC", ids(x, y, c))
	}
}

func TestEndOfOrder(t *testing.T) {
	o := NewPlayOrder(ctxOf("A", "B"), 1, false, RepeatOff, &scriptRand{})
	if _, ok := o.Next(); ok {
		t.Fatal("RepeatOff must end after the last track")
	}
	o = NewPlayOrder(ctxOf("A", "B"), 1, false, RepeatAll, &scriptRand{})
	if a, ok := o.Next(); !ok || a.Track.ID != "A" {
		t.Fatal("RepeatAll must start the context again")
	}
}

// With shuffle and RepeatAll, each cycle is a permutation, and a new cycle
// never starts with the track that ended the old one.
func TestShuffleCycles(t *testing.T) {
	o := NewPlayOrder(ctxOf("A", "B", "C", "D", "E"), 0, true, RepeatAll, newLockedRand(7))
	played := []TrackID{o.Current().Track.ID}
	for range 5*200 - 1 {
		it, _ := o.Next()
		played = append(played, it.Track.ID)
	}
	for c := 0; c < 200; c++ {
		seen := map[TrackID]bool{}
		for _, id := range played[c*5 : c*5+5] {
			if seen[id] {
				t.Fatalf("cycle %d plays %s twice: %v", c, id, played[c*5:c*5+5])
			}
			seen[id] = true
		}
		if c > 0 && played[c*5] == played[c*5-1] {
			t.Fatalf("cycle %d starts with the track that ended cycle %d", c, c-1)
		}
	}
}

// Case 3 and Case 4: a shuffle toggle keeps the current track and the queue.
func TestShuffleToggle(t *testing.T) {
	r := &scriptRand{vals: []int{1, 2, 0}} // the draws give E, A, D, C
	o := NewPlayOrder(ctxOf("A", "B", "C", "D", "E"), 1, false, RepeatOff, r)
	o.Add(track("X", time.Minute))
	o.SetShuffle(true)
	if o.Current().Track.ID != "B" || fmt.Sprint(o.UpNext(10)) != "[X E A D C]" {
		t.Fatalf("shuffle on: current %s, up next %v", o.Current().Track.ID, o.UpNext(10))
	}
	o.SetShuffle(false)
	if o.Current().Track.ID != "B" || fmt.Sprint(o.UpNext(10)) != "[X C D E]" {
		t.Fatalf("shuffle off: current %s, up next %v", o.Current().Track.ID, o.UpNext(10))
	}
}

// Case 5: Previous walks the play order. From a queue item it goes back to
// the cursor track, and the queue item does not come back.
func TestPreviousWalksTheOrder(t *testing.T) {
	o := NewPlayOrder(ctxOf("A", "B", "C"), 1, false, RepeatOff, &scriptRand{})
	o.Add(track("X", time.Minute))
	o.Next() // X
	if b, ok := o.Previous(); !ok || b.Track.ID != "B" {
		t.Fatalf("from X, Previous gave %s", b.Track.ID)
	}
	if a, ok := o.Previous(); !ok || a.Track.ID != "A" {
		t.Fatalf("from B, Previous gave %s", a.Track.ID)
	}
	if _, ok := o.Previous(); ok {
		t.Fatal("at the first track of the cycle, Previous must report false")
	}
	if fmt.Sprint(o.UpNext(10)) != "[B C]" {
		t.Fatalf("X must not come back: %v", o.UpNext(10))
	}
}

func TestRepeatOneRepeatsOnlyOnTrackEnd(t *testing.T) {
	o := NewPlayOrder(ctxOf("A", "B"), 0, false, RepeatOne, &scriptRand{})
	if a, _ := o.Ended(); a.Track.ID != "A" {
		t.Fatal("a track end must repeat the track")
	}
	if b, _ := o.Next(); b.Track.ID != "B" {
		t.Fatal("a skip must move on")
	}
}

// draws lists every sequence of Fisher-Yates draws for m items: one value in
// [0, i] for i = m-1 down to 1.
func draws(m int) [][]int {
	out := [][]int{{}}
	for i := m - 1; i >= 1; i-- {
		var next [][]int
		for _, d := range out {
			for j := 0; j <= i; j++ {
				next = append(next, append(append([]int{}, d...), j))
			}
		}
		out = next
	}
	return out
}

// Every draw sequence gives a different permutation, so each permutation of
// the other tracks has the same chance.
func TestShuffledIsUniform(t *testing.T) {
	count := map[string]int{}
	seqs := draws(4) // 4 tracks after the current one: 4 x 3 x 2 = 24 sequences
	for _, d := range seqs {
		count[fmt.Sprint(shuffled(5, 2, &scriptRand{vals: d}))]++
	}
	if len(count) != 24 || len(seqs) != 24 {
		t.Fatalf("%d sequences gave %d permutations; want 24 and 24", len(seqs), len(count))
	}
	for p, n := range count {
		if n != 1 || p[1] != '2' {
			t.Fatalf("permutation %s: count %d", p, n)
		}
	}
}

// naiveShuffle swaps each position with any position. It makes n^n equally
// likely draw sequences, and n! does not divide n^n, so it cannot be uniform.
func naiveShuffle(s []string, r Rand) {
	for i := range s {
		j := r.IntN(len(s))
		s[i], s[j] = s[j], s[i]
	}
}

func TestNaiveShuffleIsBiased(t *testing.T) {
	count := map[string]int{}
	for a := range 3 {
		for b := range 3 {
			for c := range 3 {
				s := []string{"A", "B", "C"}
				naiveShuffle(s, &scriptRand{vals: []int{a, b, c}})
				count[s[0]+s[1]+s[2]]++
			}
		}
	}
	want := map[string]int{"ABC": 4, "ACB": 5, "BAC": 5, "BCA": 5, "CAB": 4, "CBA": 4}
	if fmt.Sprint(count) != fmt.Sprint(want) {
		t.Fatalf("got %v, want %v", count, want)
	}
}
