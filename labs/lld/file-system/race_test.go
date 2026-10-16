package filesystem

import (
	"fmt"
	"sync"
	"testing"
	"time"
)

// Many goroutines read, write, move and remove at once. Run with -race.
// When they stop and every handle is closed, the used count must equal the
// content that names reach.
func TestConcurrentUse(t *testing.T) {
	fsys := New(1 << 30)
	must(t, fsys.MkdirAll("/a/b"))
	must(t, fsys.Mkdir("/c"))
	var wg sync.WaitGroup
	run := func(f func()) {
		wg.Add(1)
		go func() {
			defer wg.Done()
			f()
		}()
	}

	for i := range 4 { // writers: one log each, through a handle
		h, err := fsys.OpenFile(fmt.Sprintf("/a/b/log%d", i), Create|Append)
		must(t, err)
		run(func() {
			for range 300 {
				h.Write(make([]byte, 100))
			}
			h.Close()
		})
	}
	run(func() { // mover: /a/b goes back and forth while the writers write
		for i := range 300 {
			if i%2 == 0 {
				fsys.Rename("/a/b", "/c/b")
			} else {
				fsys.Rename("/c/b", "/a/b")
			}
		}
	})
	run(func() { // a loop check that races the mover
		for range 300 {
			fsys.Rename("/a", "/c/b/a")
			fsys.Rename("/c", "/a/b/c")
		}
	})
	run(func() { // linker and remover
		for i := range 300 {
			p := fmt.Sprintf("/x%d", i)
			fsys.WriteFile(p, make([]byte, 50))
			fsys.Link(p, p+".bak")
			fsys.Remove(p)
			if i%2 == 0 {
				fsys.Remove(p + ".bak")
			}
		}
	})
	for range 2 { // readers
		run(func() {
			for range 300 {
				fsys.Stat("/a/b/log0")
				fsys.ReadDir("/")
				fsys.Find("/", Files)
			}
		})
	}
	wg.Wait()

	if got, want := used(fsys), reachable(fsys); got != want {
		t.Fatalf("used %d, reachable %d", got, want)
	}
	checkTree(t, fsys)
}

// checkTree fails when a directory is reached twice, or when the parent
// pointer of a directory is not the directory that holds its name.
func checkTree(t *testing.T, fsys *FS) {
	seen := map[*dir]bool{}
	var visit func(d *dir)
	visit = func(d *dir) {
		if seen[d] {
			t.Fatalf("dir %d is reached twice", d.ino)
		}
		seen[d] = true
		for name, n := range d.entries {
			if c, ok := n.(*dir); ok {
				if c.parent != d {
					t.Fatalf("%s: parent is dir %d, want %d", name, c.parent.ino, d.ino)
				}
				visit(c)
			}
		}
	}
	visit(fsys.root)
}

// A long write holds only the lock of its own file. Calls on other names
// go on, and so does a rename of the file that is written.
func TestWriteDoesNotBlockTheTree(t *testing.T) {
	fsys, _ := example(t)
	n, err := fsys.resolve("/logs/app.log")
	must(t, err)
	f := n.(*file)
	f.mu.Lock() // a write of the logger, in the middle of its copy
	defer f.mu.Unlock()

	done := make(chan struct{})
	go func() {
		defer close(done)
		fsys.Stat("/home/alice/notes.txt")
		fsys.ReadDir("/home")
		fsys.Mkdir("/tmp")
		fsys.Rename("/logs/app.log", "/logs/app.log.1") // no file lock: the inode does not change
	}()
	select {
	case <-done:
	case <-time.After(time.Second):
		t.Fatal("a namespace call waited for a write")
	}
}
