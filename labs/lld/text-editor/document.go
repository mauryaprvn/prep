package texteditor

import (
	"io"
	"slices"
)

// Document is the piece table that the editor changes. Its reads are
// public. Its edits are not: they go through Editor, so that the history
// holds each edit and each Listener receives its Delta. A Document is not safe for
// concurrent use; give other goroutines a Snapshot.
type Document struct{ pieceTable }

// NewDocument returns a document that holds text in its original buffer.
func NewDocument(text string) *Document {
	d := &Document{pieceTable{orig: []rune(text)}}
	if n := len(d.orig); n > 0 {
		d.pieces = []piece{{src: original, len: n}}
		d.size = n
	}
	return d
}

// Open reads a plain-text file into a new document.
func Open(r io.Reader) (*Document, error) {
	b, err := io.ReadAll(r)
	if err != nil {
		return nil, err
	}
	return NewDocument(string(b)), nil
}

// Snapshot returns a frozen copy of the text. It copies the piece list,
// which is O(pieces), and shares the two buffers.
func (d *Document) Snapshot() Snapshot {
	t := d.pieceTable
	t.pieces = slices.Clone(d.pieces)
	t.add = d.add[:len(d.add):len(d.add)] // an append on the copy cannot write into the shared array
	return Snapshot{t}
}

// Change is one edit of the piece list: at index at, the pieces out became
// the pieces in. It is immutable. Its inverse puts out back, so undo and redo
// are the same code for each kind of edit.
type Change struct {
	at      int
	out, in []piece
	delta   Delta
}

func (c Change) inverse() Change {
	d := c.delta
	return Change{at: c.at, out: c.in, in: c.out, delta: Delta{At: d.At, Removed: d.Inserted, Inserted: d.Removed}}
}

// noop reports whether c changes nothing, for example bold on bold text.
func (c Change) noop() bool { return slices.Equal(c.out, c.in) }

// apply puts c into the piece list. It is the only code that changes pieces.
func (d *Document) apply(c Change) {
	d.pieces = slices.Replace(d.pieces, c.at, c.at+len(c.out), c.in...)
	d.size += c.delta.Inserted - c.delta.Removed
}

// replace returns the Change that puts text, in style st, in place of r.
// It appends text to the add buffer, where no piece shows it until apply.
func (d *Document) replace(r Range, text string, st Style) Change {
	var mid []piece
	if text != "" {
		n := len(d.add)
		d.add = append(d.add, []rune(text)...)
		mid = []piece{{src: added, start: n, len: len(d.add) - n, style: st}}
	}
	return d.splice(r, mid)
}

// format returns the Change that gives the text in r the style fn returns.
func (d *Document) format(r Range, fn func(Style) Style) Change {
	mid := d.cover(r) // Case 3: copies of the pieces in r, cut at both ends
	for k := range mid {
		mid[k].style = fn(mid[k].style)
	}
	return d.splice(r, mid)
}

// splice returns the Change that puts the pieces mid in place of the text in
// r. It keeps the parts of the end pieces that lie outside r. It also takes
// one neighbour at each side and joins the pieces that one piece can hold,
// so that typed text extends one piece.
func (d *Document) splice(r Range, mid []piece) Change {
	i, off := d.find(r.Start)
	j, endOff := d.find(r.End)
	if endOff > 0 {
		j++ // the piece that holds r.End keeps its tail
	}
	lo, hi := max(i-1, 0), min(j+1, len(d.pieces))

	in := slices.Clone(d.pieces[lo:i]) // the left neighbour
	if off > 0 {
		in = append(in, d.pieces[i].cut(0, off)) // Case 1: r starts inside a piece; keep its head
	}
	in = append(in, mid...) // Case 4: the pieces inside r are not copied, so they drop out
	if endOff > 0 {
		last := d.pieces[j-1]
		in = append(in, last.cut(endOff, last.len)) // Cases 1 and 4: keep the tail after r
	}
	in = append(in, d.pieces[j:hi]...) // the right neighbour

	inserted := 0
	for _, p := range mid {
		inserted += p.len
	}
	return Change{
		at:    lo,
		out:   slices.Clone(d.pieces[lo:hi]),
		in:    join(in), // Case 2: a typed rune joins the piece on its left
		delta: Delta{At: r.Start, Removed: r.Len(), Inserted: inserted},
	}
}

// join merges each pair of neighbours that one piece can hold. It reuses ps.
func join(ps []piece) []piece {
	out := ps[:0]
	for _, p := range ps {
		if n := len(out); n > 0 && out[n-1].joins(p) {
			out[n-1].len += p.len
			continue
		}
		out = append(out, p)
	}
	return out
}
