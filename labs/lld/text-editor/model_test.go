package texteditor

import (
	"math/rand"
	"slices"
	"strings"
	"testing"
	"time"
)

// cell is one rune of the model text, with its style.
type cell struct {
	r  rune
	st Style
}

func modelOf(e *Editor) []cell {
	var out []cell
	for text, st := range e.Document().Runs(e.Document().All()) {
		for _, r := range text {
			out = append(out, cell{r, st})
		}
	}
	return out
}

// TestRandomEditsMatchModel runs random edits, undos and redos, and checks
// the piece table against a slice of styled runes after each one. Each edit
// is its own step (the clock moves past TypingPause), so the model keeps one
// state per step. At the end, undo of every step must give the loaded text.
func TestRandomEditsMatchModel(t *testing.T) {
	for seed := range int64(200) {
		rng := rand.New(rand.NewSource(seed))
		e, c := newEditor("ab\ncd")
		states := [][]cell{modelOf(e)} // states[k] is the text after k steps
		at := 0                        // the step that the editor shows now

		for range 60 {
			c.wait(TypingPause)
			n := Pos(e.Document().Len())
			a, b := Pos(rng.Intn(int(n)+1)), Pos(rng.Intn(int(n)+1))
			if err := e.Select(Selection{a, b}); err != nil {
				t.Fatal(err)
			}
			before := e.hist.version()
			undoRedo := false
			switch rng.Intn(8) {
			case 0:
				e.Type(string(rune('x' + rng.Intn(3))))
			case 1:
				e.Paste("pq\nr")
			case 2:
				e.Backspace()
			case 3:
				e.Delete()
			case 4:
				e.ToggleAttr(Attr(1 << rng.Intn(3)))
			case 5:
				e.ReplaceAll(string(rune('a'+rng.Intn(4))), "Z")
			case 6:
				if e.Undo() {
					at--
				}
				undoRedo = true
			case 7:
				if e.Redo() {
					at++
				}
				undoRedo = true
			}
			if !undoRedo && e.hist.version() != before {
				states = append(states[:at+1], modelOf(e))
				at++
			}
			checkTable(t, e.Document())
			if got := modelOf(e); !slices.Equal(got, states[at]) {
				t.Fatalf("seed %d: text %q, model %q", seed, text(got), text(states[at]))
			}
		}
		for e.Undo() {
		}
		if got := e.Document().String(); got != "ab\ncd" {
			t.Fatalf("seed %d: after every undo, text = %q", seed, got)
		}
		checkTable(t, e.Document())
	}
}

func text(cs []cell) string {
	rs := make([]rune, len(cs))
	for i, c := range cs {
		rs[i] = c.r
	}
	return string(rs)
}

func BenchmarkTypeInMiddleOfLargeDocument(b *testing.B) {
	big := make([]rune, 1<<20)
	for i := range big {
		big[i] = 'a' + rune(i%26)
	}
	e := NewEditor(NewDocument(string(big)), time.Now)
	if err := e.Select(Caret(1 << 19)); err != nil {
		b.Fatal(err)
	}
	b.ResetTimer()
	for range b.N {
		e.Type("x")
	}
}

// manyPieces returns an editor whose text is about 10,000 pieces: 5,000
// single keys typed at places far apart, each of which splits a piece.
func manyPieces(b *testing.B) *Editor {
	e := NewEditor(NewDocument(strings.Repeat("ab", 10_000)), time.Now)
	for i := range 5_000 {
		if err := e.Select(Caret(Pos(i * 4))); err != nil {
			b.Fatal(err)
		}
		e.Type("x")
	}
	if n := len(e.Document().pieces); n < 10_000 {
		b.Fatalf("%d pieces", n)
	}
	return e
}

// A key that extends a piece: the cost is the walk to find the piece.
func BenchmarkTypeWith10kPieces(b *testing.B) {
	e := manyPieces(b)
	if err := e.Select(Caret(Pos(e.Document().Len() / 2))); err != nil {
		b.Fatal(err)
	}
	e.Type("y")
	b.ResetTimer()
	for range b.N {
		e.Type("y")
	}
}

// A key after a caret jump splits a piece, so the piece list grows by two.
// Each round is one such key and its undo.
func BenchmarkJumpTypeUndoWith10kPieces(b *testing.B) {
	e := manyPieces(b)
	mid := Caret(Pos(e.Document().Len()/2 + 1))
	b.ResetTimer()
	for range b.N {
		e.Select(mid)
		e.Type("y")
		e.Undo()
	}
}

// The editor goroutine pays this for each autosave: a copy of the piece list.
func BenchmarkSnapshotWith10kPieces(b *testing.B) {
	e := manyPieces(b)
	b.ResetTimer()
	for range b.N {
		_ = e.Snapshot()
	}
}
