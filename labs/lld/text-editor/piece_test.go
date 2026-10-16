package texteditor

import "testing"

// Case 1 and Case 2 of the note: the first key splits the original piece in
// three, and each next key extends the same add piece.
func TestTypingSplitsThenExtends(t *testing.T) {
	e, c := newEditor(fox)
	mustSelect(t, e, 4, 4)

	typeKeys(e, c, "q")
	wantPieces(t, e, "o[0,4) a[0,1) o[4,14)")

	typeKeys(e, c, "uick ")
	wantPieces(t, e, "o[0,4) a[0,6) o[4,14)")
	wantText(t, e, "The quick fox jumps.")
}

// Case 4: a delete keeps the parts of the end pieces outside the range and
// drops the pieces in the middle.
func TestDeleteAcrossPieces(t *testing.T) {
	e, _ := runningExample(t)
	mustSelect(t, e, 4, 14) // "quick fox "
	e.Backspace()
	wantText(t, e, "The jumps.")
	wantPieces(t, e, "o[0,4) o[8,14)")
}

// Case 3: a format splits the pieces at both ends of the range and restyles
// the pieces in it. A second toggle joins them again.
func TestFormatSplitsAndJoins(t *testing.T) {
	e, _ := newEditor(fox)
	mustSelect(t, e, 4, 4)
	e.Type("quick ")
	mustSelect(t, e, 4, 9)

	e.ToggleAttr(Bold)
	wantPieces(t, e, "o[0,4) a[0,5)B a[5,6) o[4,14)")

	e.ToggleAttr(Bold)
	wantPieces(t, e, "o[0,4) a[0,6) o[4,14)")
}

// Case 5: undo puts the old pieces back, so the bold "quick" comes back too.
func TestUndoPutsPiecesBack(t *testing.T) {
	e, _ := runningExample(t)
	mustSelect(t, e, 4, 14)
	e.Backspace()

	e.Undo()
	wantPieces(t, e, "o[0,4) a[0,5)B a[5,6) o[4,14)")
	if got := e.Selection(); got != (Selection{4, 14}) {
		t.Fatalf("selection = %v, want {4 14}", got)
	}
	e.Undo() // the bold
	wantPieces(t, e, "o[0,4) a[0,6) o[4,14)")
	e.Undo() // "quick ", one step
	wantPieces(t, e, "o[0,14)")
	wantText(t, e, fox)
}

// A Delete that leaves two parts of one original piece side by side joins
// them back into one piece.
func TestDeleteJoinsNeighbours(t *testing.T) {
	e, _ := newEditor(fox)
	mustSelect(t, e, 4, 4)
	e.Paste("red ")
	wantPieces(t, e, "o[0,4) a[0,4) o[4,14)")
	mustSelect(t, e, 4, 8)
	e.Delete()
	wantPieces(t, e, "o[0,14)")
}

func TestRunsMergeSameStyle(t *testing.T) {
	e, _ := runningExample(t)
	var got []string
	for text, st := range e.Document().Runs(e.Document().All()) {
		got = append(got, text+"|"+attrs(st.Attrs))
	}
	want := []string{"The |", "quick|B", " fox jumps.|"}
	if len(got) != len(want) {
		t.Fatalf("runs = %q, want %q", got, want)
	}
	for i := range want {
		if got[i] != want[i] {
			t.Fatalf("runs = %q, want %q", got, want)
		}
	}
}

func TestFindAllCountsRunes(t *testing.T) {
	d := NewDocument("née née")
	got := d.FindAll("née")
	if len(got) != 2 || got[0] != (Range{0, 3}) || got[1] != (Range{4, 7}) {
		t.Fatalf("FindAll = %v", got)
	}
}

func TestEmptyDocument(t *testing.T) {
	e, _ := newEditor("")
	e.Type("a")
	wantText(t, e, "a")
	e.Backspace()
	wantText(t, e, "")
	wantPieces(t, e, "")
	e.Backspace() // nothing to remove
	e.Undo()
	wantText(t, e, "a")
}
