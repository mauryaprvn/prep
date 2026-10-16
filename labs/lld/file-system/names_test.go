package filesystem

import (
	"bytes"
	"testing"
)

// Case 3: a second name for one file.
func TestLink(t *testing.T) {
	fsys, _ := example(t)
	if got := stat(t, fsys, "/home/bob/shared.txt"); got.Ino != 6 || got.Links != 2 {
		t.Fatalf("shared.txt: %+v, want ino 6 with 2 links", got)
	}
	// A write through one name shows through the other.
	must(t, fsys.WriteFile("/home/bob/shared.txt", []byte("hello")))
	got, err := fsys.ReadFile("/home/alice/notes.txt")
	must(t, err)
	if string(got) != "hello" {
		t.Fatalf("notes.txt = %q, want hello", got)
	}
	wantErr(t, fsys.Link("/home/alice", "/home/bob/alice"), ErrIsDir)
	wantErr(t, fsys.Link("/home/alice/notes.txt", "/home/bob/shared.txt"), ErrExist)
}

// Case 4: a rename moves one entry and the subtree comes along.
func TestRenameMovesSubtree(t *testing.T) {
	fsys, _ := example(t)
	must(t, fsys.Rename("/home/alice/photos", "/home/bob/photos"))
	if got := stat(t, fsys, "/home/bob/photos/cat.jpg").Ino; got != 8 {
		t.Fatalf("cat.jpg: ino %d, want 8", got)
	}
	// The parent pointer moved too: ".." of photos is now bob.
	if got := stat(t, fsys, "/home/bob/photos/..").Ino; got != 4 {
		t.Fatalf("photos/..: ino %d, want 4 (bob)", got)
	}
	_, err := fsys.Stat("/home/alice/photos")
	wantErr(t, err, ErrNotExist)
}

// Case 5: a directory cannot move into its own subtree.
func TestRenameIntoItself(t *testing.T) {
	fsys, _ := example(t)
	wantErr(t, fsys.Rename("/home", "/home/bob/old"), ErrInvalid)
	wantErr(t, fsys.Rename("/home", "/home/old"), ErrInvalid)
	wantErr(t, fsys.Rename("/", "/x"), ErrInvalid)
	if got := stat(t, fsys, "/home/bob").Ino; got != 4 {
		t.Fatal("the tree changed")
	}
	must(t, fsys.Rename("/home/alice", "/home/alice")) // the same name: no change
}

// Case 6: the rules for a rename over a name that exists.
func TestRenameOver(t *testing.T) {
	fsys, _ := example(t)
	must(t, fsys.Mkdir("/home/bob/empty"))
	must(t, fsys.WriteFile("/home/bob/draft.txt", []byte("new")))

	wantErr(t, fsys.Rename("/home/bob/draft.txt", "/home/alice/photos"), ErrIsDir)
	wantErr(t, fsys.Rename("/home/alice/photos", "/home/bob/draft.txt"), ErrNotDir)
	wantErr(t, fsys.Rename("/home/bob/empty", "/home/alice/photos"), ErrNotEmpty)
	wantErr(t, fsys.Rename("/home/alice/photos", "/home/alice/photos/cat.jpg/x"), ErrNotDir)

	// Two names of one file: nothing happens, and both names stay.
	must(t, fsys.Rename("/home/alice/notes.txt", "/home/bob/shared.txt"))
	if got := stat(t, fsys, "/home/alice/notes.txt").Links; got != 2 {
		t.Fatalf("links %d, want 2", got)
	}

	// A file over a file: the old target loses one name.
	must(t, fsys.Rename("/home/bob/draft.txt", "/home/alice/notes.txt"))
	if got := stat(t, fsys, "/home/alice/notes.txt").Ino; got != 11 {
		t.Fatalf("notes.txt: ino %d, want 11 (draft)", got)
	}
	if got := stat(t, fsys, "/home/bob/shared.txt"); got.Ino != 6 || got.Links != 1 {
		t.Fatalf("shared.txt: %+v, want file 6 with 1 link", got)
	}

	// A directory over an empty directory.
	must(t, fsys.Rename("/home/alice/photos", "/home/bob/empty"))
	if got := stat(t, fsys, "/home/bob/empty/cat.jpg").Ino; got != 8 {
		t.Fatal("photos did not replace empty")
	}
}

// A rename over a name is the safe way to replace content: a reader that
// opens the name gets the old file or the new one, never a missing or a
// half-written file.
func TestAtomicReplace(t *testing.T) {
	fsys, _ := example(t)
	reader, err := fsys.OpenFile("/home/alice/notes.txt", 0)
	must(t, err)
	must(t, fsys.WriteFile("/home/alice/notes.tmp", []byte("version 2")))
	must(t, fsys.Rename("/home/alice/notes.tmp", "/home/alice/notes.txt"))

	got, err := fsys.ReadFile("/home/alice/notes.txt")
	must(t, err)
	if string(got) != "version 2" {
		t.Fatalf("new reader: %q", got)
	}
	old := make([]byte, 2*KB)
	n, err := reader.Read(old)
	must(t, err)
	if !bytes.Equal(old[:n], bytes.Repeat([]byte("n"), 2*KB)) {
		t.Fatal("the reader that opened first lost the old content")
	}
}

// Case 7: Remove drops one name; the content goes with the last name.
func TestRemove(t *testing.T) {
	fsys, _ := example(t)
	must(t, fsys.Remove("/home/alice/notes.txt"))
	if got := stat(t, fsys, "/home/bob/shared.txt").Links; got != 1 {
		t.Fatalf("links %d, want 1", got)
	}
	if got := used(fsys); got != 62*KB {
		t.Fatalf("used %d, want 62 KB: shared.txt still names the file", got)
	}
	must(t, fsys.Remove("/home/bob/shared.txt"))
	if got := used(fsys); got != 60*KB {
		t.Fatalf("used %d, want 60 KB", got)
	}
	wantErr(t, fsys.Remove("/home/alice/photos"), ErrNotEmpty)
	wantErr(t, fsys.Remove("/home/alice/notes.txt"), ErrNotExist)
	wantErr(t, fsys.Remove("/"), ErrInvalid)
}

// RemoveAll drops one name for each file below the path. A file with a
// name outside the subtree keeps its content.
func TestRemoveAll(t *testing.T) {
	fsys, _ := example(t)
	must(t, fsys.RemoveAll("/home/alice"))
	if got := stat(t, fsys, "/home/bob/shared.txt"); got.Links != 1 || got.Size != 2*KB {
		t.Fatalf("shared.txt: %+v", got)
	}
	if got := used(fsys); got != 42*KB {
		t.Fatalf("used %d, want 42 KB: cat.jpg is gone", got)
	}
	must(t, fsys.RemoveAll("/home/alice")) // gone: not an error
	must(t, fsys.RemoveAll("/nope/x"))
}
