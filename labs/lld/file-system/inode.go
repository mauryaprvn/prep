package filesystem

import "sync"

// dir is a directory inode. FS.mu guards all of its fields.
type dir struct {
	ino     uint64
	parent  *dir            // the directory that holds its one name; the root is its own parent
	entries map[string]node // name → *file or *dir
}

// file is a file inode. mu guards every field except ino.
type file struct {
	ino   uint64
	mu    sync.RWMutex
	data  []byte
	links int // the names that point at this file
	opens int // the handles that are open on this file
}

func (d *dir) info(name string) Info {
	return Info{Name: name, Ino: d.ino, IsDir: true, Links: 1}
}

func (f *file) info(name string) Info {
	f.mu.RLock()
	defer f.mu.RUnlock()
	return Info{Name: name, Ino: f.ino, Size: int64(len(f.data)), Links: f.links}
}

// The four events of the file lifecycle: link, unlink, open and close.
// unlink, open and close return the bytes that the file gives back to the
// FS. The FS takes them off its used count.

func (f *file) link() {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.links++
}

func (f *file) unlink() int64 {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.links--
	return f.freeIfUnused()
}

// open counts one more handle. With trunc, it also drops the content.
func (f *file) open(trunc bool) int64 {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.opens++
	if !trunc {
		return 0
	}
	n := int64(len(f.data))
	f.data = nil
	return n
}

func (f *file) close() int64 {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.opens--
	return f.freeIfUnused()
}

// freeIfUnused drops the content when no name and no handle is left, and
// returns its size. The caller holds f.mu, so of two goroutines that drop
// the last name and close the last handle, exactly one sees both counts at 0.
func (f *file) freeIfUnused() int64 {
	if f.links > 0 || f.opens > 0 {
		return 0
	}
	n := int64(len(f.data))
	f.data = nil
	return n
}
