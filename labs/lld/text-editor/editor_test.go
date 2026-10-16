package texteditor

import (
	"errors"
	"strings"
	"testing"
)

// runningExample builds the state of the note's first figure: "quick " typed
// after "The ", then "quick" made bold. The selection is still "quick".
func runningExample(t *testing.T) (*Editor, *fakeClock) {
	t.Helper()
	e, c := newEditor(fox)
	mustSelect(t, e, 4, 4)
	typeKeys(e, c, "quick ")
	mustSelect(t, e, 4, 9)
	e.ToggleAttr(Bold)
	wantText(t, e, "The quick fox jumps.")
	wantPieces(t, e, "o[0,4) a[0,5)B a[5,6) o[4,14)")
	return e, c
}

func TestTypingIsOneStep(t *testing.T) {
	e, c := newEditor(fox)
	mustSelect(t, e, 4, 4)
	typeKeys(e, c, "quick ")
	e.Undo()
	wantText(t, e, fox)
	if got := e.Selection(); got != Caret(4) {
		t.Fatalf("selection = %v, want the caret at 4", got)
	}
}

func TestPauseStartsNewStep(t *testing.T) {
	e, c := newEditor(fox)
	mustSelect(t, e, 4, 4)
	typeKeys(e, c, "quick ")
	c.wait(TypingPause)
	typeKeys(e, c, "red ")
	wantText(t, e, "The quick red fox jumps.")
	e.Undo()
	wantText(t, e, "The quick fox jumps.")
}

func TestCaretMoveStartsNewStep(t *testing.T) {
	e, c := newEditor(fox)
	mustSelect(t, e, 4, 4)
	typeKeys(e, c, "quick ")
	mustSelect(t, e, 0, 0)
	typeKeys(e, c, ">")
	e.Undo()
	wantText(t, e, "The quick fox jumps.")
}

func TestBackspaceAfterTypingIsNewStep(t *testing.T) {
	e, c := newEditor(fox)
	mustSelect(t, e, 4, 4)
	typeKeys(e, c, "quixk")
	e.Backspace()
	e.Backspace()
	typeKeys(e, c, "ck ")
	wantText(t, e, "The quick fox jumps.")
	e.Undo() // "ck "
	wantText(t, e, "The quifox jumps.")
	e.Undo() // both backspaces
	wantText(t, e, "The quixkfox jumps.")
	e.Undo() // "quixk"
	wantText(t, e, fox)
}

func TestRedoAndNewEditClearsRedo(t *testing.T) {
	e, c := runningExample(t)
	e.Undo()
	e.Redo()
	wantPieces(t, e, "o[0,4) a[0,5)B a[5,6) o[4,14)")
	e.Undo()
	mustSelect(t, e, 0, 0)
	typeKeys(e, c, "A")
	if e.Redo() {
		t.Fatal("redo after a new edit")
	}
}

func TestToggleBoldOnMixedSelection(t *testing.T) {
	e, _ := runningExample(t)
	mustSelect(t, e, 0, 9) // "The quick": part bold
	e.ToggleAttr(Bold)
	wantPieces(t, e, "o[0,4)B a[0,5)B a[5,6) o[4,14)")
	e.ToggleAttr(Bold) // all bold now, so it turns off
	wantPieces(t, e, "o[0,4) a[0,6) o[4,14)")
}

func TestBoldOnBoldIsNoStep(t *testing.T) {
	e, _ := runningExample(t)
	e.Format(func(s Style) Style { s.Attrs |= Bold; return s })
	e.Undo() // undoes the toggle in runningExample, not a no-op step
	wantPieces(t, e, "o[0,4) a[0,6) o[4,14)")
}

func TestPendingStyleAtCaret(t *testing.T) {
	e, c := newEditor(fox)
	mustSelect(t, e, 4, 4)
	e.ToggleAttr(Italic)
	typeKeys(e, c, "sly ")
	wantPieces(t, e, "o[0,4) a[0,4)I o[4,14)")
	mustSelect(t, e, 18, 18) // a caret move drops the pending style
	typeKeys(e, c, "!")
	wantPieces(t, e, "o[0,4) a[0,4)I o[4,14) a[4,5)")
}

func TestTypingTakesStyleOnTheLeft(t *testing.T) {
	e, c := runningExample(t)
	mustSelect(t, e, 9, 9) // after the bold "quick"
	typeKeys(e, c, "er")
	wantPieces(t, e, "o[0,4) a[0,5)B a[6,8)B a[5,6) o[4,14)")
}

func TestReplaceAllIsOneStep(t *testing.T) {
	e, _ := newEditor("a cat, a cat, a cat")
	mustSelect(t, e, 19, 19)
	n := e.ReplaceAll("cat", "tiger")
	if n != 3 {
		t.Fatalf("ReplaceAll = %d, want 3", n)
	}
	wantText(t, e, "a tiger, a tiger, a tiger")
	if got := e.Selection(); got != Caret(25) {
		t.Fatalf("caret = %v, want 25", got)
	}
	e.Undo()
	wantText(t, e, "a cat, a cat, a cat")
}

func TestReplaceKeepsStyleOfMatch(t *testing.T) {
	e, _ := runningExample(t)
	e.ReplaceAll("quick", "slow")
	wantText(t, e, "The slow fox jumps.")
	wantPieces(t, e, "o[0,4) a[6,10)B a[5,6) o[4,14)")
}

func TestModifiedFollowsUndo(t *testing.T) {
	e, c := newEditor(fox)
	if e.Modified() {
		t.Fatal("modified after load")
	}
	mustSelect(t, e, 4, 4)
	typeKeys(e, c, "quick")
	var out strings.Builder
	if err := e.Save(&out, PlainText{}); err != nil {
		t.Fatal(err)
	}
	if e.Modified() || out.String() != "The quickfox jumps." {
		t.Fatalf("after save: modified %v, file %q", e.Modified(), out.String())
	}
	// Save closed the open step, so this key starts a new step.
	typeKeys(e, c, " ")
	if !e.Modified() {
		t.Fatal("not modified after a key")
	}
	e.Undo()
	if e.Modified() {
		t.Fatal("modified after undo back to the saved text")
	}
	e.Undo()
	if !e.Modified() {
		t.Fatal("not modified after undo past the save")
	}
}

func TestCutCopyPaste(t *testing.T) {
	e, _ := newEditor(fox)
	mustSelect(t, e, 4, 8)
	if got := e.Copy(); got != "fox " {
		t.Fatalf("Copy = %q", got)
	}
	if got := e.Cut(); got != "fox " {
		t.Fatalf("Cut = %q", got)
	}
	wantText(t, e, "The jumps.")
	mustSelect(t, e, 10, 10)
	e.Paste(" fox")
	wantText(t, e, "The jumps. fox")
	e.Undo()
	e.Undo()
	wantText(t, e, fox)
}

func TestSelectionBackwards(t *testing.T) {
	e, c := newEditor(fox)
	mustSelect(t, e, 7, 4) // dragged from after "fox" to before it
	typeKeys(e, c, "cat")
	wantText(t, e, "The cat jumps.")
}

func TestSelectOutsideText(t *testing.T) {
	e, _ := newEditor(fox)
	if err := e.Select(Caret(15)); !errors.Is(err, ErrRange) {
		t.Fatalf("Select(15) = %v, want ErrRange", err)
	}
	if err := e.Select(Caret(-1)); !errors.Is(err, ErrRange) {
		t.Fatalf("Select(-1) = %v, want ErrRange", err)
	}
}

func TestListenerHearsEachChange(t *testing.T) {
	e, c := newEditor(fox)
	var rec recorder
	e.Subscribe(&rec)
	mustSelect(t, e, 4, 4)
	typeKeys(e, c, "ab")
	mustSelect(t, e, 4, 6)
	e.ToggleAttr(Bold)
	e.Undo()
	want := []Delta{{4, 0, 1}, {5, 0, 1}, {4, 2, 2}, {4, 2, 2}}
	if len(rec.deltas) != len(want) {
		t.Fatalf("deltas = %v, want %v", rec.deltas, want)
	}
	for i := range want {
		if rec.deltas[i] != want[i] {
			t.Fatalf("deltas = %v, want %v", rec.deltas, want)
		}
	}
}

// A second view keeps its own caret and maps it through each Delta.
type view struct{ caret Pos }

func (v *view) Changed(d Delta) { v.caret = d.Map(v.caret) }

func TestDeltaMapKeepsOtherCaret(t *testing.T) {
	e, c := newEditor(fox)
	v := &view{caret: 8} // before "jumps"
	e.Subscribe(v)
	mustSelect(t, e, 4, 4)
	typeKeys(e, c, "quick ")
	if v.caret != 14 {
		t.Fatalf("caret after insert = %d, want 14", v.caret)
	}
	mustSelect(t, e, 10, 16) // "fox ju"
	e.Backspace()
	if v.caret != 10 {
		t.Fatalf("caret after delete = %d, want 10", v.caret)
	}
	e.Undo()
	if v.caret != 10 {
		t.Fatalf("caret after undo = %d, want 10: the undo inserts at it", v.caret)
	}
}

func TestDeltaMap(t *testing.T) {
	d := Delta{At: 4, Removed: 3, Inserted: 5}
	for _, tc := range []struct{ in, want Pos }{
		{2, 2}, {4, 4}, {5, 5}, {6, 6}, {7, 9}, {10, 12},
	} {
		if got := d.Map(tc.in); got != tc.want {
			t.Errorf("Map(%d) = %d, want %d", tc.in, got, tc.want)
		}
	}
	del := Delta{At: 4, Removed: 3}
	if got := del.Map(6); got != 4 {
		t.Errorf("delete: Map(6) = %d, want 4", got)
	}
}

func TestSnapshotDoesNotChange(t *testing.T) {
	e, c := runningExample(t)
	snap := e.Snapshot()
	mustSelect(t, e, 0, 20)
	e.Backspace()
	typeKeys(e, c, "Gone.")
	if got := snap.String(); got != "The quick fox jumps." {
		t.Fatalf("snapshot = %q", got)
	}
}
