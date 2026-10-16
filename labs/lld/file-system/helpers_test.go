package filesystem

import (
	"bytes"
	"errors"
	"testing"
)

const KB = 1024

// example builds the running example of the note. It returns the handle
// that the logger holds open on /logs/app.log.
//
//	/                        dir 1
//	├── home/                dir 2
//	│   ├── alice/           dir 3
//	│   │   ├── notes.txt    file 6, 2 KB
//	│   │   └── photos/      dir 7
//	│   │       └── cat.jpg  file 8, 20 KB
//	│   └── bob/             dir 4
//	│       └── shared.txt   file 6: a second name of notes.txt
//	└── logs/                dir 5
//	    └── app.log          file 9, 40 KB, open in the logger
func example(t testing.TB) (*FS, *Handle) {
	t.Helper()
	fsys := New(100 * KB)
	must(t, fsys.MkdirAll("/home/alice"))
	must(t, fsys.Mkdir("/home/bob"))
	must(t, fsys.Mkdir("/logs"))
	must(t, fsys.WriteFile("/home/alice/notes.txt", bytes.Repeat([]byte("n"), 2*KB)))
	must(t, fsys.Mkdir("/home/alice/photos"))
	must(t, fsys.WriteFile("/home/alice/photos/cat.jpg", make([]byte, 20*KB)))
	must(t, fsys.Link("/home/alice/notes.txt", "/home/bob/shared.txt"))
	logger, err := fsys.OpenFile("/logs/app.log", Create|Append)
	must(t, err)
	_, err = logger.Write(make([]byte, 40*KB))
	must(t, err)
	return fsys, logger
}

func must(t testing.TB, err error) {
	t.Helper()
	if err != nil {
		t.Fatal(err)
	}
}

func wantErr(t testing.TB, err, want error) {
	t.Helper()
	if !errors.Is(err, want) {
		t.Fatalf("err = %v, want %v", err, want)
	}
}

func stat(t testing.TB, fsys *FS, path string) Info {
	t.Helper()
	info, err := fsys.Stat(path)
	must(t, err)
	return info
}

func used(fsys *FS) int64 {
	u, _ := fsys.Usage()
	return u
}

// reachable adds up the size of each file that a name reaches, once for
// each inode. With no handle open, it must equal the used count.
func reachable(fsys *FS) int64 {
	fsys.mu.RLock()
	defer fsys.mu.RUnlock()
	seen := map[*file]bool{}
	var sum int64
	var visit func(n node)
	visit = func(n node) {
		switch n := n.(type) {
		case *file:
			if !seen[n] {
				seen[n] = true
				sum += n.info("").Size
			}
		case *dir:
			for _, c := range n.entries {
				visit(c)
			}
		}
	}
	visit(fsys.root)
	return sum
}
