package filesystem

import (
	"fmt"
	"strings"
	"testing"
)

// The cost of a rename does not depend on the size of the subtree.
func BenchmarkRenameDir(b *testing.B) {
	for _, files := range []int{1, 10_000} {
		b.Run(fmt.Sprintf("files=%d", files), func(b *testing.B) {
			fsys := New(1 << 30)
			must(b, fsys.MkdirAll("/home/alice/photos"))
			must(b, fsys.Mkdir("/home/bob"))
			for i := range files {
				must(b, fsys.WriteFile(fmt.Sprintf("/home/alice/photos/p%05d.jpg", i), nil))
			}
			paths := [2]string{"/home/alice/photos", "/home/bob/photos"}
			b.ResetTimer()
			for i := range b.N {
				must(b, fsys.Rename(paths[i%2], paths[(i+1)%2]))
			}
		})
	}
}

// Naive 1 of the note: one map from the full path to the content. A
// rename of a directory rewrites the key of every name below it.
type flatFS map[string][]byte

func (m flatFS) rename(from, to string) {
	for k, v := range m {
		if k == from || strings.HasPrefix(k, from+"/") {
			delete(m, k)
			m[to+strings.TrimPrefix(k, from)] = v
		}
	}
}

func BenchmarkRenameFlatMap(b *testing.B) {
	for _, files := range []int{1, 10_000} {
		b.Run(fmt.Sprintf("files=%d", files), func(b *testing.B) {
			m := flatFS{"/home/alice/photos": nil, "/home/bob": nil}
			for i := range files {
				m[fmt.Sprintf("/home/alice/photos/p%05d.jpg", i)] = nil
			}
			paths := [2]string{"/home/alice/photos", "/home/bob/photos"}
			b.ResetTimer()
			for i := range b.N {
				m.rename(paths[i%2], paths[(i+1)%2])
			}
		})
	}
}

func BenchmarkStat(b *testing.B) {
	fsys, _ := example(b)
	b.ReportAllocs()
	for range b.N {
		if _, err := fsys.Stat("/home/alice/photos/cat.jpg"); err != nil {
			b.Fatal(err)
		}
	}
}

// How long one write of 10 MB holds the lock of its file.
func BenchmarkWrite10MB(b *testing.B) {
	fsys := New(1 << 30)
	data := make([]byte, 10<<20)
	b.SetBytes(int64(len(data)))
	for range b.N {
		h, err := fsys.OpenFile("/big", Create|Trunc)
		must(b, err)
		_, err = h.Write(data)
		must(b, err)
		must(b, h.Close())
	}
}
