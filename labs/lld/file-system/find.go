package filesystem

import (
	"maps"
	"path"
	"slices"
)

// Find returns the path of each entry at or below root that match accepts,
// in name order, as find does. A file with two names below root shows up
// twice, once for each name.
func (fsys *FS) Find(root string, match Filter) ([]string, error) {
	fsys.mu.RLock()
	defer fsys.mu.RUnlock()
	names, err := split(root)
	if err != nil {
		return nil, pathErr("find", root, err)
	}
	n, err := fsys.walk(names)
	if err != nil {
		return nil, pathErr("find", root, err)
	}
	var found []string
	var visit func(p, name string, n node)
	visit = func(p, name string, n node) {
		if match(p, n.info(name)) {
			found = append(found, p)
		}
		d, ok := n.(*dir)
		if !ok {
			return
		}
		for _, child := range slices.Sorted(maps.Keys(d.entries)) {
			visit(join(p, child), child, d.entries[child]) // Case 8
		}
	}
	visit(root, base(names), n)
	return found, nil
}

// NameMatch accepts an entry whose name matches a shell pattern, such as
// "*.txt", as find -name does. A bad pattern accepts nothing.
func NameMatch(pattern string) Filter {
	return func(_ string, info Info) bool {
		ok, err := path.Match(pattern, info.Name)
		return ok && err == nil
	}
}

// LargerThan accepts a file of more than n bytes, as find -size +n does.
func LargerThan(n int64) Filter {
	return func(_ string, info Info) bool { return !info.IsDir && info.Size > n }
}

// Files accepts files and skips directories, as find -type f does.
func Files(_ string, info Info) bool { return !info.IsDir }

// And accepts an entry that each filter accepts.
func And(filters ...Filter) Filter {
	return func(p string, info Info) bool {
		for _, f := range filters {
			if !f(p, info) {
				return false
			}
		}
		return true
	}
}
