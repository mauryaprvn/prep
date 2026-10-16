package texteditor

import (
	"fmt"
	"strings"
	"testing"
	"time"
)

// The running example of the note: the file "The fox jumps.".
const fox = "The fox jumps."

// fakeClock gives the editor a time that only the test moves.
type fakeClock struct{ t time.Time }

func (c *fakeClock) now() time.Time       { return c.t }
func (c *fakeClock) wait(d time.Duration) { c.t = c.t.Add(d) }
func newClock() *fakeClock                { return &fakeClock{t: time.Date(2026, 10, 7, 9, 0, 0, 0, time.UTC)} }
func newEditor(text string) (*Editor, *fakeClock) {
	c := newClock()
	return NewEditor(NewDocument(text), c.now), c
}

// typeKeys types s one rune at a time, 100 ms apart, as a person does.
func typeKeys(e *Editor, c *fakeClock, s string) {
	for _, r := range s {
		c.wait(100 * time.Millisecond)
		e.Type(string(r))
	}
}

// dump shows the piece list: buffer, [start, end) and attributes.
// "o[0,4) a[0,5)B" is "The " from the original buffer, then "quick" in bold
// from the add buffer.
func dump(t pieceTable) string {
	parts := make([]string, len(t.pieces))
	for i, p := range t.pieces {
		b := "o"
		if p.src == added {
			b = "a"
		}
		parts[i] = fmt.Sprintf("%s[%d,%d)%s", b, p.start, p.start+p.len, attrs(p.style.Attrs))
	}
	return strings.Join(parts, " ")
}

func attrs(a Attr) string {
	var b strings.Builder
	for _, x := range []struct {
		a Attr
		s string
	}{{Bold, "B"}, {Italic, "I"}, {Underline, "U"}} {
		if a&x.a != 0 {
			b.WriteString(x.s)
		}
	}
	return b.String()
}

func mustSelect(t *testing.T, e *Editor, from, to Pos) {
	t.Helper()
	if err := e.Select(Selection{from, to}); err != nil {
		t.Fatal(err)
	}
}

func wantText(t *testing.T, e *Editor, want string) {
	t.Helper()
	if got := e.Document().String(); got != want {
		t.Fatalf("text = %q, want %q", got, want)
	}
}

func wantPieces(t *testing.T, e *Editor, want string) {
	t.Helper()
	if got := dump(e.Document().pieceTable); got != want {
		t.Fatalf("pieces = %s, want %s", got, want)
	}
}

// checkTable checks the piece table invariants: no empty piece, no two
// neighbours that one piece could hold, and a size equal to the sum of lengths.
func checkTable(t *testing.T, d *Document) {
	t.Helper()
	sum := 0
	for i, p := range d.pieces {
		if p.len <= 0 {
			t.Fatalf("piece %d is empty: %s", i, dump(d.pieceTable))
		}
		if i > 0 && d.pieces[i-1].joins(p) {
			t.Fatalf("pieces %d and %d should be one: %s", i-1, i, dump(d.pieceTable))
		}
		sum += p.len
	}
	if sum != d.size {
		t.Fatalf("size = %d, pieces hold %d", d.size, sum)
	}
}

// recorder is a Listener that keeps every Delta.
type recorder struct{ deltas []Delta }

func (r *recorder) Changed(d Delta) { r.deltas = append(r.deltas, d) }
