package filesystem

import (
	"bytes"
	"io"
	"testing"
)

// The log rotation flow of the note, step by step.
func TestLogRotation(t *testing.T) {
	fsys, logger := example(t)

	// The rotator renames the log. The logger's handle points at file 9,
	// not at the name, so its next write goes to app.log.1.
	must(t, fsys.Rename("/logs/app.log", "/logs/app.log.1"))
	_, err := logger.Write(make([]byte, 20*KB))
	must(t, err)
	if got := stat(t, fsys, "/logs/app.log.1"); got.Ino != 9 || got.Size != 60*KB {
		t.Fatalf("app.log.1: %+v, want file 9 with 60 KB", got)
	}
	if got := used(fsys); got != 82*KB {
		t.Fatalf("used %d, want 82 KB", got)
	}

	// The rotator removes app.log.1. The file has no name, but the logger
	// still holds it open: the 60 KB stay in use.
	must(t, fsys.Remove("/logs/app.log.1"))
	if got := used(fsys); got != 82*KB {
		t.Fatalf("used %d after remove, want 82 KB", got)
	}
	if got := reachable(fsys); got != 22*KB {
		t.Fatalf("reachable %d, want 22 KB", got)
	}

	// The disk is full of a file that no name reaches: Alice cannot add
	// 20 KB to her notes.
	alice, err := fsys.OpenFile("/home/alice/notes.txt", Append)
	must(t, err)
	defer alice.Close()
	_, err = alice.Write(make([]byte, 20*KB))
	wantErr(t, err, ErrNoSpace)

	// The last close frees the content.
	must(t, logger.Close())
	if got := used(fsys); got != 22*KB {
		t.Fatalf("used %d after close, want 22 KB", got)
	}

	// The logger opens app.log again: a new file.
	logger, err = fsys.OpenFile("/logs/app.log", Create|Append)
	must(t, err)
	defer logger.Close()
	if got := stat(t, fsys, "/logs/app.log"); got.Ino != 10 || got.Size != 0 {
		t.Fatalf("new app.log: %+v, want an empty file 10", got)
	}

	// Now Alice's write fits.
	_, err = alice.Write(make([]byte, 20*KB))
	must(t, err)
	if got := used(fsys); got != 42*KB || reachable(fsys) != 42*KB {
		t.Fatalf("used %d, reachable %d, want 42 KB", got, reachable(fsys))
	}
}

// The three states of a file: linked, orphan, freed.
func TestFileStates(t *testing.T) {
	fsys := New(100 * KB)
	h, err := fsys.OpenFile("/a", Create)
	must(t, err)
	_, err = h.Write(make([]byte, 10*KB))
	must(t, err)

	must(t, fsys.Link("/a", "/b"))
	must(t, fsys.Remove("/a")) // links 2 → 1: still linked
	if used(fsys) != 10*KB {
		t.Fatal("freed with a name left")
	}
	must(t, fsys.Remove("/b")) // links 0, opens 1: orphan
	if used(fsys) != 10*KB {
		t.Fatal("freed with a handle open")
	}
	must(t, h.Close()) // opens 0: freed
	if used(fsys) != 0 {
		t.Fatalf("used %d after the last close, want 0", used(fsys))
	}
	wantErr(t, h.Close(), ErrClosed)
	_, err = h.Write([]byte("x"))
	wantErr(t, err, ErrClosed)

	// With no handle open, the last name frees the content at once.
	must(t, fsys.WriteFile("/c", make([]byte, 5*KB)))
	must(t, fsys.Remove("/c"))
	if used(fsys) != 0 {
		t.Fatal("not freed")
	}
}

// A write that does not fit changes nothing.
func TestNoSpace(t *testing.T) {
	fsys, logger := example(t)
	_, err := logger.Write(make([]byte, 39*KB))
	wantErr(t, err, ErrNoSpace)
	if got := stat(t, fsys, "/logs/app.log").Size; got != 40*KB {
		t.Fatalf("size %d, want 40 KB", got)
	}
	if got := used(fsys); got != 62*KB {
		t.Fatalf("used %d, want 62 KB", got)
	}
	_, err = logger.Write(make([]byte, 38*KB)) // exactly fills the disk
	must(t, err)
}

// Each handle has its own offset. Append writes at the end, so two
// appenders never write over each other.
func TestHandles(t *testing.T) {
	fsys := New(100 * KB)
	a, err := fsys.OpenFile("/log", Create|Append)
	must(t, err)
	b, err := fsys.OpenFile("/log", Append)
	must(t, err)
	r, err := fsys.OpenFile("/log", 0)
	must(t, err)

	for _, w := range []struct {
		h *Handle
		s string
	}{{a, "a1 "}, {b, "b1 "}, {a, "a2 "}} {
		_, err := w.h.Write([]byte(w.s))
		must(t, err)
	}
	got, err := io.ReadAll(r)
	must(t, err)
	if string(got) != "a1 b1 a2 " {
		t.Fatalf("log = %q", got)
	}

	// Seek past the end, then write: the gap is zeros.
	_, err = r.Seek(12, io.SeekStart)
	must(t, err)
	_, err = r.Write([]byte("z"))
	must(t, err)
	data, err := fsys.ReadFile("/log")
	must(t, err)
	if want := append([]byte("a1 b1 a2 \x00\x00\x00"), 'z'); !bytes.Equal(data, want) {
		t.Fatalf("log = %q, want %q", data, want)
	}
	if used(fsys) != 13 {
		t.Fatalf("used %d, want 13", used(fsys))
	}
	for _, h := range []*Handle{a, b, r} {
		must(t, h.Close())
	}
}

func TestOpenErrors(t *testing.T) {
	fsys, _ := example(t)
	_, err := fsys.OpenFile("/home/alice", 0)
	wantErr(t, err, ErrIsDir)
	_, err = fsys.OpenFile("/home/alice/todo.txt", 0)
	wantErr(t, err, ErrNotExist)
	_, err = fsys.OpenFile("/home/alice/notes.txt/x", Create)
	wantErr(t, err, ErrNotDir)
	_, err = fsys.OpenFile("/", Create)
	wantErr(t, err, ErrInvalid)
}

// Trunc gives the old content back at once.
func TestTrunc(t *testing.T) {
	fsys, _ := example(t)
	must(t, fsys.WriteFile("/home/alice/photos/cat.jpg", []byte("small")))
	if got := used(fsys); got != 42*KB+5 {
		t.Fatalf("used %d, want 42 KB + 5", got)
	}
}
