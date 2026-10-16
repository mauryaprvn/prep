// Package texteditor is the lab for markdown/lld/text-editor-lld.md: a piece
// table that holds styled text, an undo history, and an Editor that one
// goroutine owns while other goroutines read Snapshots.
package texteditor

import (
	"errors"
	"time"
)

// Pos is a place between two runes. 0 is before the first rune, and Len()
// is after the last one.
type Pos int

// Range is the half-open span [Start, End) of the text.
type Range struct{ Start, End Pos }

func (r Range) Len() int    { return int(r.End - r.Start) }
func (r Range) Empty() bool { return r.Start == r.End }

// Selection is what the user selected. Anchor stays where the selection
// started, and Head moves with the caret. An empty selection is a caret.
type Selection struct{ Anchor, Head Pos }

// Caret returns an empty selection at p.
func Caret(p Pos) Selection { return Selection{p, p} }

// Range returns the selected span, with Start <= End.
func (s Selection) Range() Range {
	return Range{min(s.Anchor, s.Head), max(s.Anchor, s.Head)}
}

// Attr is a set of character attributes.
type Attr uint8

const (
	Bold Attr = 1 << iota
	Italic
	Underline
)

// Style is the character format of a run of text. It is an immutable value:
// two runs have the same format when their Styles are ==.
type Style struct {
	Attrs Attr
	Font  string // "" is the default font
	Size  int    // points; 0 is the default size
}

// Delta tells a Listener what one change did: Removed runes at At became
// Inserted runes. A format change has Removed == Inserted and the same text.
type Delta struct {
	At       Pos
	Removed  int
	Inserted int
}

// Map moves p so that it points at the same text after the change. A place
// inside the removed text moves to the same offset in the new text, or to
// its end. A place at At stays before the inserted text.
func (d Delta) Map(p Pos) Pos {
	switch {
	case p <= d.At:
		return p
	case p >= d.At+Pos(d.Removed):
		return p + Pos(d.Inserted-d.Removed)
	}
	return d.At + min(p-d.At, Pos(d.Inserted))
}

// TypingPause ends an undo step: a key typed after a pause this long or
// longer starts a new step.
const TypingPause = time.Second

// ErrRange is returned for a position outside [0, Len()].
var ErrRange = errors.New("position outside the text")
