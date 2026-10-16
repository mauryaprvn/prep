package filesystem

import (
	"slices"
	"testing"
)

// Case 8: Find walks the subtree in name order.
func TestFind(t *testing.T) {
	fsys, _ := example(t)
	got, err := fsys.Find("/home", And(Files, NameMatch("*.txt")))
	must(t, err)
	// File 6 shows up twice: Find returns names, and it has two.
	want := []string{"/home/alice/notes.txt", "/home/bob/shared.txt"}
	if !slices.Equal(got, want) {
		t.Fatalf("Find = %v, want %v", got, want)
	}

	got, err = fsys.Find("/", LargerThan(10*KB))
	must(t, err)
	want = []string{"/home/alice/photos/cat.jpg", "/logs/app.log"}
	if !slices.Equal(got, want) {
		t.Fatalf("Find = %v, want %v", got, want)
	}

	got, err = fsys.Find("/home/alice/", func(string, Info) bool { return true })
	must(t, err)
	want = []string{"/home/alice/", "/home/alice/notes.txt", "/home/alice/photos", "/home/alice/photos/cat.jpg"}
	if !slices.Equal(got, want) {
		t.Fatalf("Find = %v, want %v", got, want)
	}

	_, err = fsys.Find("/home/carol", Files)
	wantErr(t, err, ErrNotExist)
	if got, _ := fsys.Find("/", NameMatch("[")); len(got) != 0 {
		t.Fatalf("a bad pattern matched %v", got)
	}
}
