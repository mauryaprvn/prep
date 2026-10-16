package filesystem

import "strings"

// split returns the names of an absolute path: "/home//alice/" is
// [home alice], and "/" has no names.
func split(path string) ([]string, error) {
	if !strings.HasPrefix(path, "/") {
		return nil, ErrInvalid
	}
	return strings.FieldsFunc(path, func(r rune) bool { return r == '/' }), nil
}

// walk starts at the root and follows names, one map lookup for each name.
// The caller holds fsys.mu.
func (fsys *FS) walk(names []string) (node, error) {
	var n node = fsys.root
	for _, name := range names {
		d, ok := n.(*dir)
		if !ok {
			return nil, ErrNotDir // Case 2: a file in the middle of the path
		}
		if n, ok = d.lookup(name); !ok {
			return nil, ErrNotExist // Case 2: no entry has the name
		}
	}
	return n, nil // Case 1
}

// lookup returns the node that name points at. "." is d, and ".." is the
// parent of d. The root is its own parent, so "/.." is "/".
func (d *dir) lookup(name string) (node, bool) {
	switch name {
	case ".":
		return d, true
	case "..":
		return d.parent, true
	}
	n, ok := d.entries[name]
	return n, ok
}

// resolve returns the node that path names. The caller holds fsys.mu.
func (fsys *FS) resolve(path string) (node, error) {
	names, err := split(path)
	if err != nil {
		return nil, err
	}
	return fsys.walk(names)
}

// resolveParent returns the directory that holds the last name of path,
// and that name. Each call that adds, moves or removes a name starts here.
// The caller holds fsys.mu.
func (fsys *FS) resolveParent(path string) (*dir, string, error) {
	names, err := split(path) // "/home//alice/" → [home alice]
	if err != nil {
		return nil, "", err
	}
	if len(names) == 0 {
		return nil, "", ErrInvalid // "/" is not an entry of any directory
	}
	last := names[len(names)-1]
	if last == "." || last == ".." {
		return nil, "", ErrInvalid
	}
	n, err := fsys.walk(names[:len(names)-1])
	if err != nil {
		return nil, "", err
	}
	d, ok := n.(*dir)
	if !ok {
		return nil, "", ErrNotDir
	}
	return d, last, nil
}

// contains reports whether x is d or lies below d. It walks up the parent
// pointers from x to the root, so it costs O(depth), whatever the size of
// the subtree of d.
func (d *dir) contains(x *dir) bool {
	for {
		if x == d {
			return true
		}
		if x == x.parent {
			return false // x is the root
		}
		x = x.parent
	}
}

// base returns the last name of a path, or "/" for the root.
func base(names []string) string {
	if len(names) == 0 {
		return "/"
	}
	return names[len(names)-1]
}

// join adds a name to a directory path.
func join(dirPath, name string) string {
	if strings.HasSuffix(dirPath, "/") {
		return dirPath + name
	}
	return dirPath + "/" + name
}
