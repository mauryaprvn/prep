package texteditor

import (
	"iter"
	"strings"
	"unicode/utf8"
)

// source names the buffer that a piece points into.
type source uint8

const (
	original source = iota // the loaded file; never changes
	added                  // every inserted rune; only appended to
)

// piece is a run of text in one buffer, with one style. It is a value: an
// edit makes new pieces and never changes a piece in the list.
type piece struct {
	src   source
	start int // the index of the first rune in the buffer
	len   int
	style Style
}

// cut returns the part [from, to) of p.
func (p piece) cut(from, to int) piece {
	p.start += from
	p.len = to - from
	return p
}

// joins reports whether q starts where p ends, in the same buffer and with
// the same style, so that one piece can hold both.
func (p piece) joins(q piece) bool {
	return p.src == q.src && p.start+p.len == q.start && p.style == q.style
}

// pieceTable is the text: two buffers and the pieces that put them in
// order. Document edits it, and Snapshot is a frozen copy. Both use these
// read methods. A range given to a read must be inside [0, Len()].
type pieceTable struct {
	orig   []rune  // the loaded file
	add    []rune  // every inserted rune, in the order the user typed them
	pieces []piece // the text is these pieces, in this order
	size   int     // the sum of the piece lengths
}

// Len returns the number of runes in the text.
func (t pieceTable) Len() int { return t.size }

// All returns the range of the whole text.
func (t pieceTable) All() Range { return Range{0, Pos(t.size)} }

func (t pieceTable) runes(p piece) []rune {
	if p.src == original {
		return t.orig[p.start : p.start+p.len]
	}
	return t.add[p.start : p.start+p.len]
}

// find returns the index of the piece that holds the rune at p, and the
// offset of p in that piece. For p == Len() it returns len(pieces), 0.
func (t pieceTable) find(p Pos) (i, off int) {
	n := int(p)
	for i, pc := range t.pieces {
		if n < pc.len {
			return i, n
		}
		n -= pc.len
	}
	return len(t.pieces), 0
}

// cover returns new pieces that hold exactly the text in r.
func (t pieceTable) cover(r Range) []piece {
	var out []piece
	i, off := t.find(r.Start)
	for left := r.Len(); left > 0; i, off = i+1, 0 {
		p := t.pieces[i]
		n := min(p.len-off, left)
		out = append(out, p.cut(off, off+n))
		left -= n
	}
	return out
}

// Slice returns the text in r.
func (t pieceTable) Slice(r Range) string {
	var b strings.Builder
	for _, p := range t.cover(r) {
		for _, c := range t.runes(p) {
			b.WriteRune(c)
		}
	}
	return b.String()
}

// String returns the whole text.
func (t pieceTable) String() string { return t.Slice(t.All()) }

// StyleAt returns the style of the rune at p. p must be less than Len().
func (t pieceTable) StyleAt(p Pos) Style {
	i, _ := t.find(p)
	return t.pieces[i].style
}

// Runs yields the text in r as runs: the longest spans with one style.
func (t pieceTable) Runs(r Range) iter.Seq2[string, Style] {
	return func(yield func(string, Style) bool) {
		var b strings.Builder
		var cur Style
		for _, p := range t.cover(r) {
			if b.Len() > 0 && p.style != cur {
				if !yield(b.String(), cur) {
					return
				}
				b.Reset()
			}
			cur = p.style
			for _, c := range t.runes(p) {
				b.WriteRune(c)
			}
		}
		if b.Len() > 0 {
			yield(b.String(), cur)
		}
	}
}

// FindAll returns each place where query occurs, in order, with no overlaps.
func (t pieceTable) FindAll(query string) []Range {
	if query == "" {
		return nil
	}
	text, n := t.String(), Pos(utf8.RuneCountInString(query))
	var found []Range
	var at Pos // the rune position of text[i:]
	for i := 0; ; {
		j := strings.Index(text[i:], query)
		if j < 0 {
			return found
		}
		at += Pos(utf8.RuneCountInString(text[i : i+j]))
		found = append(found, Range{at, at + n})
		at += n
		i += j + len(query)
	}
}

// Snapshot is a frozen copy of the text. Any goroutine can read it while the
// editor goes on with edits: the editor never writes a buffer index that a
// Snapshot can see, and the Snapshot has its own copy of the piece list.
type Snapshot struct{ pieceTable }
