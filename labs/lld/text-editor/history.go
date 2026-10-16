package texteditor

import "time"

// stepKind says which edits may join an open step.
type stepKind uint8

const (
	single  stepKind = iota // paste, cut, format, replace all: never extended
	typing                  // Type
	erasing                 // Backspace and Delete
)

// step is one undo step: the changes of one user action, in order, and the
// selection before and after them.
type step struct {
	id            int
	kind          stepKind
	changes       []Change
	before, after Selection
	last          time.Time // when the last change joined the step
}

// History holds the undo and redo stacks of steps.
type History struct {
	undo, redo []*step
	open       *step // the top undo step while more keys of its kind may join it
	ids        int   // the last step id given out
}

// record stores changes as a new step, or adds them to the open step when
// the user goes on with the same kind of edit without a pause.
func (h *History) record(kind stepKind, changes []Change, before, after Selection, now time.Time) {
	h.redo = nil
	if s := h.open; s != nil && s.kind == kind && now.Sub(s.last) < TypingPause {
		s.changes = append(s.changes, changes...)
		s.after, s.last = after, now
		return
	}
	h.ids++
	s := &step{id: h.ids, kind: kind, changes: changes, before: before, after: after, last: now}
	h.undo = append(h.undo, s)
	h.open = nil
	if kind != single {
		h.open = s
	}
}

// close ends the open step, so that the next edit starts a new one.
func (h *History) close() { h.open = nil }

// popUndo moves the top undo step to the redo stack and returns it.
func (h *History) popUndo() (*step, bool) {
	h.open = nil
	if len(h.undo) == 0 {
		return nil, false
	}
	s := h.undo[len(h.undo)-1]
	h.undo = h.undo[:len(h.undo)-1]
	h.redo = append(h.redo, s)
	return s, true
}

// popRedo moves the top redo step back to the undo stack and returns it.
func (h *History) popRedo() (*step, bool) {
	h.open = nil
	if len(h.redo) == 0 {
		return nil, false
	}
	s := h.redo[len(h.redo)-1]
	h.redo = h.redo[:len(h.redo)-1]
	h.undo = append(h.undo, s)
	return s, true
}

// version returns the id of the top undo step. It names the state of the
// text when no step is open. 0 is the text as loaded.
func (h *History) version() int {
	if len(h.undo) == 0 {
		return 0
	}
	return h.undo[len(h.undo)-1].id
}
