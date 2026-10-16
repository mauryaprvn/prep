package texteditor

import (
	"io"
	"slices"
	"time"
)

// Listener is called by Editor after each change; implemented by views,
// the word count and the autosave flag. It runs on the editor goroutine, so
// it must return fast and must not call the Editor.
type Listener interface {
	Changed(d Delta)
}

// Editor is the one entry point for a UI. It owns the document, the
// selection, the undo history and the listeners. One goroutine owns an
// Editor. Other goroutines read a Snapshot.
type Editor struct {
	doc       *Document
	sel       Selection
	pending   *Style // the style for the next text typed at the caret; nil: take it from the text
	hist      History
	saved     int // the history version of the last save
	listeners []Listener
	now       func() time.Time
}

// NewEditor returns an editor for doc with the caret at 0.
func NewEditor(doc *Document, now func() time.Time) *Editor {
	return &Editor{doc: doc, now: now}
}

// Document returns the document for reads.
func (e *Editor) Document() *Document { return e.doc }

// Selection returns the current selection.
func (e *Editor) Selection() Selection { return e.sel }

// Subscribe adds l to the listeners.
func (e *Editor) Subscribe(l Listener) { e.listeners = append(e.listeners, l) }

// Select moves the caret or the selection. It ends the open undo step.
func (e *Editor) Select(s Selection) error {
	if !e.valid(s.Anchor) || !e.valid(s.Head) {
		return ErrRange
	}
	e.sel, e.pending = s, nil
	e.hist.close()
	return nil
}

// Type puts text in place of the selection, in the typing style. Keys typed
// one after another without a pause join one undo step.
func (e *Editor) Type(text string) { e.insert(typing, text) }

// Paste puts text in place of the selection as an undo step of its own.
func (e *Editor) Paste(text string) { e.insert(single, text) }

func (e *Editor) insert(kind stepKind, text string) {
	r := e.sel.Range()
	if text == "" && r.Empty() {
		return
	}
	c := e.doc.replace(r, text, e.typingStyle(r))
	e.commit(kind, Caret(r.Start+Pos(c.delta.Inserted)), c)
}

// Backspace removes the selection, or the rune before the caret.
func (e *Editor) Backspace() {
	r := e.sel.Range()
	if r.Empty() {
		if r.Start == 0 {
			return
		}
		r.Start--
	}
	e.commit(erasing, Caret(r.Start), e.doc.replace(r, "", Style{}))
}

// Delete removes the selection, or the rune after the caret.
func (e *Editor) Delete() {
	r := e.sel.Range()
	if r.Empty() {
		if int(r.End) == e.doc.Len() {
			return
		}
		r.End++
	}
	e.commit(erasing, Caret(r.Start), e.doc.replace(r, "", Style{}))
}

// Copy returns the selected text.
func (e *Editor) Copy() string { return e.doc.Slice(e.sel.Range()) }

// Cut removes the selection as one undo step and returns its text.
func (e *Editor) Cut() string {
	r := e.sel.Range()
	if r.Empty() {
		return ""
	}
	text := e.doc.Slice(r)
	e.commit(single, Caret(r.Start), e.doc.replace(r, "", Style{}))
	return text
}

// Format gives the selection the style that fn returns, as one undo step.
// At a caret it sets the style of the text typed next.
func (e *Editor) Format(fn func(Style) Style) {
	r := e.sel.Range()
	if r.Empty() {
		st := fn(e.typingStyle(r))
		e.pending = &st
		e.hist.close()
		return
	}
	e.commit(single, e.sel, e.doc.format(r, fn))
}

// ToggleAttr turns a off when the whole selection has it, and on otherwise.
func (e *Editor) ToggleAttr(a Attr) {
	on := !e.allHave(e.sel.Range(), a)
	e.Format(func(s Style) Style {
		if on {
			s.Attrs |= a
		} else {
			s.Attrs &^= a
		}
		return s
	})
}

// allHave reports whether each rune in r has a. At a caret it checks the
// typing style.
func (e *Editor) allHave(r Range, a Attr) bool {
	if r.Empty() {
		return e.typingStyle(r).Attrs&a != 0
	}
	for _, st := range e.doc.Runs(r) {
		if st.Attrs&a == 0 {
			return false
		}
	}
	return true
}

// ReplaceAll puts with in place of each match of query, as one undo step,
// and returns the number of matches.
func (e *Editor) ReplaceAll(query, with string) int {
	found := e.doc.FindAll(query)
	if len(found) == 0 {
		return 0
	}
	before, caret := e.sel, e.sel.Head
	changes := make([]Change, 0, len(found))
	// From the last match to the first: an edit never moves a match before it.
	for _, r := range slices.Backward(found) {
		c := e.doc.replace(r, with, e.doc.StyleAt(r.Start))
		e.apply(c)
		changes = append(changes, c)
		caret = c.delta.Map(caret)
	}
	e.sel, e.pending = Caret(caret), nil
	e.hist.record(single, changes, before, e.sel, e.now())
	return len(found)
}

// Undo reverts the last step and puts back the selection from before it.
func (e *Editor) Undo() bool {
	s, ok := e.hist.popUndo()
	if !ok {
		return false
	}
	for _, c := range slices.Backward(s.changes) {
		e.apply(c.inverse()) // Case 5: put the old pieces back, last change first
	}
	e.sel, e.pending = s.before, nil
	return true
}

// Redo applies the last undone step again.
func (e *Editor) Redo() bool {
	s, ok := e.hist.popRedo()
	if !ok {
		return false
	}
	for _, c := range s.changes {
		e.apply(c)
	}
	e.sel, e.pending = s.after, nil
	return true
}

// Snapshot returns a frozen copy of the text for another goroutine.
func (e *Editor) Snapshot() Snapshot { return e.doc.Snapshot() }

// Save writes the text with x and marks this version as saved. It ends the
// open step first, so that the next key makes the text modified again.
func (e *Editor) Save(w io.Writer, x Exporter) error {
	e.hist.close()
	if err := x.Export(w, e.doc.Snapshot()); err != nil {
		return err
	}
	e.saved = e.hist.version()
	return nil
}

// Modified reports whether the text differs from the last save. An undo back
// to the saved step makes it false again.
func (e *Editor) Modified() bool { return e.hist.version() != e.saved }

// commit applies c, records it, and moves the selection to after.
func (e *Editor) commit(kind stepKind, after Selection, c Change) {
	if c.noop() {
		return
	}
	before := e.sel
	e.apply(c)
	e.sel = after
	e.hist.record(kind, []Change{c}, before, after, e.now())
}

// apply changes the document and tells each listener.
func (e *Editor) apply(c Change) {
	e.doc.apply(c)
	for _, l := range e.listeners {
		l.Changed(c.delta)
	}
}

// typingStyle returns the style for text typed in place of r: the pending
// style, else the style of the first selected rune, else the style of the
// rune before the caret.
func (e *Editor) typingStyle(r Range) Style {
	switch {
	case e.pending != nil:
		return *e.pending
	case !r.Empty():
		return e.doc.StyleAt(r.Start)
	case r.Start > 0:
		return e.doc.StyleAt(r.Start - 1)
	case e.doc.Len() > 0:
		return e.doc.StyleAt(0)
	}
	return Style{}
}

func (e *Editor) valid(p Pos) bool { return p >= 0 && int(p) <= e.doc.Len() }
