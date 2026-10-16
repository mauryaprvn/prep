package filesystem

import (
	"slices"
	"testing"
)

func TestExampleTree(t *testing.T) {
	fsys, _ := example(t)
	for path, ino := range map[string]uint64{
		"/": 1, "/home": 2, "/home/alice": 3, "/home/bob": 4, "/logs": 5,
		"/home/alice/notes.txt": 6, "/home/alice/photos": 7,
		"/home/alice/photos/cat.jpg": 8, "/logs/app.log": 9,
		"/home/bob/shared.txt": 6,
	} {
		if got := stat(t, fsys, path).Ino; got != ino {
			t.Errorf("%s: ino %d, want %d", path, got, ino)
		}
	}
	if got := used(fsys); got != 62*KB {
		t.Fatalf("used %d, want 62 KB", got)
	}
}

// Case 1: one map lookup for each name.
func TestWalk(t *testing.T) {
	fsys, _ := example(t)
	info := stat(t, fsys, "/home/alice/notes.txt")
	want := Info{Name: "notes.txt", Ino: 6, Size: 2 * KB, Links: 2}
	if info != want {
		t.Fatalf("got %+v, want %+v", info, want)
	}
	if got := stat(t, fsys, "//home///alice/"); got.Ino != 3 || got.Name != "alice" {
		t.Fatalf("repeated slashes: got %+v", got)
	}
}

// Case 2: "." and ".." and the two errors of a walk.
func TestWalkDotsAndErrors(t *testing.T) {
	fsys, _ := example(t)
	if got := stat(t, fsys, "/home/bob/../alice/./notes.txt").Ino; got != 6 {
		t.Fatalf("dots: ino %d, want 6", got)
	}
	if got := stat(t, fsys, "/..").Ino; got != 1 {
		t.Fatalf("/..: ino %d, want 1", got)
	}
	_, err := fsys.Stat("/home/alice/notes.txt/x")
	wantErr(t, err, ErrNotDir)
	// ".." follows the parent pointer of a directory, so a file before it
	// fails. path.Clean would turn this path into /home/alice.
	_, err = fsys.Stat("/home/alice/notes.txt/..")
	wantErr(t, err, ErrNotDir)
	_, err = fsys.Stat("/home/carol/x")
	wantErr(t, err, ErrNotExist)
	_, err = fsys.Stat("home/alice")
	wantErr(t, err, ErrInvalid)
}

func TestReadDirSorted(t *testing.T) {
	fsys, _ := example(t)
	must(t, fsys.Mkdir("/home/alice/books"))
	list, err := fsys.ReadDir("/home/alice")
	must(t, err)
	var names []string
	for _, info := range list {
		names = append(names, info.Name)
	}
	if want := []string{"books", "notes.txt", "photos"}; !slices.Equal(names, want) {
		t.Fatalf("ReadDir = %v, want %v", names, want)
	}
	_, err = fsys.ReadDir("/home/alice/notes.txt")
	wantErr(t, err, ErrNotDir)
}

func TestMkdir(t *testing.T) {
	fsys, _ := example(t)
	wantErr(t, fsys.Mkdir("/home/alice"), ErrExist)
	wantErr(t, fsys.Mkdir("/home/carol/docs"), ErrNotExist)
	wantErr(t, fsys.Mkdir("/"), ErrInvalid)
	wantErr(t, fsys.Mkdir("/home/.."), ErrInvalid)

	must(t, fsys.MkdirAll("/home/carol/docs"))
	must(t, fsys.MkdirAll("/home/carol/docs")) // exists: not an error
	if !stat(t, fsys, "/home/carol/docs").IsDir {
		t.Fatal("docs is not a directory")
	}
	wantErr(t, fsys.MkdirAll("/home/alice/notes.txt/x"), ErrNotDir)
}
