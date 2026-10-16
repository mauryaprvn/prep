package filesystem

import (
	"errors"
	"io"
	"maps"
	"slices"
	"sync"
	"sync/atomic"
)

// FS is an in-memory file system. It is safe for concurrent use.
type FS struct {
	mu       sync.RWMutex // the namespace lock: guards every dir, and next
	root     *dir
	next     uint64 // the last inode number given out
	capacity int64
	used     atomic.Int64 // the bytes of the files that are not freed
}

// New returns an empty file system that holds up to capacity bytes.
func New(capacity int64) *FS {
	root := &dir{ino: 1, entries: map[string]node{}}
	root.parent = root
	return &FS{root: root, next: 1, capacity: capacity}
}

// newIno gives out the next inode number. The caller holds fsys.mu for writing.
func (fsys *FS) newIno() uint64 {
	fsys.next++
	return fsys.next
}

// Mkdir makes the directory path. Its parent must exist.
func (fsys *FS) Mkdir(path string) error {
	fsys.mu.Lock()
	defer fsys.mu.Unlock()
	parent, name, err := fsys.resolveParent(path)
	if err != nil {
		return pathErr("mkdir", path, err)
	}
	if _, ok := parent.entries[name]; ok {
		return pathErr("mkdir", path, ErrExist)
	}
	parent.entries[name] = &dir{ino: fsys.newIno(), parent: parent, entries: map[string]node{}}
	return nil
}

// MkdirAll makes path and each missing directory above it, as mkdir -p does.
// A directory that exists is not an error.
func (fsys *FS) MkdirAll(path string) error {
	fsys.mu.Lock()
	defer fsys.mu.Unlock()
	names, err := split(path)
	if err != nil {
		return pathErr("mkdir", path, err)
	}
	d := fsys.root
	for _, name := range names {
		n, ok := d.lookup(name)
		if !ok {
			n = &dir{ino: fsys.newIno(), parent: d, entries: map[string]node{}}
			d.entries[name] = n
		}
		if d, ok = n.(*dir); !ok {
			return pathErr("mkdir", path, ErrNotDir)
		}
	}
	return nil
}

// OpenFile opens the file at path and returns a handle at offset 0. With
// Create, it makes the file when the name is free.
func (fsys *FS) OpenFile(path string, flag Flag) (*Handle, error) {
	lock, unlock := fsys.mu.RLock, fsys.mu.RUnlock
	if flag&Create != 0 {
		lock, unlock = fsys.mu.Lock, fsys.mu.Unlock // Create may add an entry
	}
	lock()
	defer unlock()

	parent, name, err := fsys.resolveParent(path)
	if err != nil {
		return nil, pathErr("open", path, err)
	}
	var f *file
	switch n := parent.entries[name].(type) {
	case *file:
		f = n
	case *dir:
		return nil, pathErr("open", path, ErrIsDir)
	case nil:
		if flag&Create == 0 {
			return nil, pathErr("open", path, ErrNotExist)
		}
		f = &file{ino: fsys.newIno(), links: 1}
		parent.entries[name] = f
	}
	fsys.release(f.open(flag&Trunc != 0))
	return &Handle{fsys: fsys, f: f, append: flag&Append != 0}, nil
}

// ReadFile returns the content of the file at path.
func (fsys *FS) ReadFile(path string) ([]byte, error) {
	h, err := fsys.OpenFile(path, 0)
	if err != nil {
		return nil, err
	}
	defer h.Close()
	return io.ReadAll(h)
}

// WriteFile makes the file at path, or empties it, and writes data. It is
// not atomic: a reader can see the empty file. Write a temp file and Rename
// it over path for an atomic replace.
func (fsys *FS) WriteFile(path string, data []byte) error {
	h, err := fsys.OpenFile(path, Create|Trunc)
	if err != nil {
		return err
	}
	_, err = h.Write(data)
	return errors.Join(err, h.Close())
}

// Stat describes the entry at path.
func (fsys *FS) Stat(path string) (Info, error) {
	fsys.mu.RLock()
	defer fsys.mu.RUnlock()
	names, err := split(path)
	if err != nil {
		return Info{}, pathErr("stat", path, err)
	}
	n, err := fsys.walk(names)
	if err != nil {
		return Info{}, pathErr("stat", path, err)
	}
	return n.info(base(names)), nil
}

// ReadDir lists the entries of the directory at path, sorted by name.
func (fsys *FS) ReadDir(path string) ([]Info, error) {
	fsys.mu.RLock()
	defer fsys.mu.RUnlock()
	n, err := fsys.resolve(path)
	if err != nil {
		return nil, pathErr("readdir", path, err)
	}
	d, ok := n.(*dir)
	if !ok {
		return nil, pathErr("readdir", path, ErrNotDir)
	}
	out := make([]Info, 0, len(d.entries))
	for _, name := range slices.Sorted(maps.Keys(d.entries)) {
		out = append(out, d.entries[name].info(name))
	}
	return out, nil
}

// Link gives the file at oldpath one more name, newpath, as ln does.
func (fsys *FS) Link(oldpath, newpath string) error {
	fsys.mu.Lock()
	defer fsys.mu.Unlock()
	n, err := fsys.resolve(oldpath)
	if err != nil {
		return pathErr("link", oldpath, err)
	}
	f, ok := n.(*file)
	if !ok {
		return pathErr("link", oldpath, ErrIsDir) // a directory has exactly one name
	}
	parent, name, err := fsys.resolveParent(newpath)
	if err != nil {
		return pathErr("link", newpath, err)
	}
	if _, ok := parent.entries[name]; ok {
		return pathErr("link", newpath, ErrExist)
	}
	f.link() // Case 3
	parent.entries[name] = f
	return nil
}

// Rename moves the name oldpath to newpath, as mv does. It moves one entry,
// so a directory takes its whole subtree along. When newpath exists, Rename
// replaces it in the same step: newpath never goes missing.
func (fsys *FS) Rename(oldpath, newpath string) error {
	fsys.mu.Lock()
	defer fsys.mu.Unlock()

	from, oldName, err := fsys.resolveParent(oldpath)
	if err != nil {
		return pathErr("rename", oldpath, err)
	}
	n, ok := from.entries[oldName]
	if !ok {
		return pathErr("rename", oldpath, ErrNotExist)
	}
	to, newName, err := fsys.resolveParent(newpath)
	if err != nil {
		return pathErr("rename", newpath, err)
	}
	d, isDir := n.(*dir)
	if isDir && d.contains(to) {
		return pathErr("rename", newpath, ErrInvalid) // Case 5: into its own subtree
	}
	if old, ok := to.entries[newName]; ok {
		if old == n {
			return nil // Case 6: two names of one file, or the same name
		}
		if err := canReplace(n, old); err != nil {
			return pathErr("rename", newpath, err) // Case 6
		}
		fsys.drop(old) // Case 6: the old target loses this name
	}
	delete(from.entries, oldName) // Case 4: move one entry
	to.entries[newName] = n
	if isDir {
		d.parent = to
	}
	return nil
}

// canReplace applies the POSIX rules: a file replaces a file, and a
// directory replaces an empty directory.
func canReplace(n, old node) error {
	_, isDir := n.(*dir)
	oldDir, oldIsDir := old.(*dir)
	switch {
	case isDir && !oldIsDir:
		return ErrNotDir
	case !isDir && oldIsDir:
		return ErrIsDir
	case oldIsDir && len(oldDir.entries) > 0:
		return ErrNotEmpty
	}
	return nil
}

// Remove removes the name path: a file, or an empty directory, as rm and
// rmdir do.
func (fsys *FS) Remove(path string) error {
	fsys.mu.Lock()
	defer fsys.mu.Unlock()
	parent, name, err := fsys.resolveParent(path)
	if err != nil {
		return pathErr("remove", path, err)
	}
	n, ok := parent.entries[name]
	if !ok {
		return pathErr("remove", path, ErrNotExist)
	}
	if d, ok := n.(*dir); ok && len(d.entries) > 0 {
		return pathErr("remove", path, ErrNotEmpty)
	}
	delete(parent.entries, name) // Case 7
	fsys.drop(n)
	return nil
}

// RemoveAll removes path and every name below it, as rm -r does. A path
// that does not exist is not an error.
func (fsys *FS) RemoveAll(path string) error {
	fsys.mu.Lock()
	defer fsys.mu.Unlock()
	parent, name, err := fsys.resolveParent(path)
	if errors.Is(err, ErrNotExist) {
		return nil
	}
	if err != nil {
		return pathErr("removeall", path, err)
	}
	n, ok := parent.entries[name]
	if !ok {
		return nil
	}
	delete(parent.entries, name)
	fsys.drop(n)
	return nil
}

// drop removes one name of n, after the caller deleted its entry. A file
// loses a link. A directory drops each name below it, so a file that also
// has a name outside the subtree keeps its content. The caller holds
// fsys.mu for writing.
func (fsys *FS) drop(n node) {
	switch n := n.(type) {
	case *file:
		fsys.release(n.unlink()) // Case 7
	case *dir:
		for _, child := range n.entries {
			fsys.drop(child)
		}
	}
}

// Usage returns the bytes in use and the capacity, as df does. The bytes of
// a removed file that a handle still holds are in use.
func (fsys *FS) Usage() (used, capacity int64) {
	return fsys.used.Load(), fsys.capacity
}

// reserve takes n bytes of space, or returns ErrNoSpace. It takes no lock:
// the compare-and-swap retries when another write took space first.
func (fsys *FS) reserve(n int64) error {
	for {
		used := fsys.used.Load()
		if used+n > fsys.capacity {
			return ErrNoSpace
		}
		if fsys.used.CompareAndSwap(used, used+n) {
			return nil
		}
	}
}

// release gives back n bytes of space.
func (fsys *FS) release(n int64) {
	if n > 0 {
		fsys.used.Add(-n)
	}
}
