# File System LLD

## 1. Interview Positioning

- Names: what does a move of a directory with 10,000 files cost?
- Links: how does one file get two names, so that a write through one shows through the other?
- Rename: what stops a move of a directory into its own subtree, and what makes a replace atomic?
- Lifetime: the rotator removes a log that the logger still writes. What happens to the bytes?
- Handles: what does a handle point at, so that a rename does not break it?
- Space: two writers race for the last 10 KB. What keeps the used space under the capacity?
- Locks: does a 10 MB write block `ls` and `mv`?

**Staff signal:** The candidate states each guarantee with its assumptions, and shows the input on which the obvious design fails.

## 2. What Are We Designing?

> Design an in-memory file system. A path such as `/home/alice/notes.txt` names each directory and file. The file system makes directories, creates files, reads and writes their content, lists a directory, and renames, moves and removes files and directories. A file can have more than one name: a hard link. `OpenFile` returns a handle, which reads and writes at its own offset. A file that is removed while a handle is open stays usable through that handle until it closes. The file system has a capacity in bytes. `Find` lists the paths under a directory that match a filter. The file system is safe for concurrent use.

The design is the core of a Unix-like file system that lives in memory, in one process. It leaves out disks and blocks, crash recovery, permissions, symbolic links, a working directory and timestamps.

![The components of the file system](assets/file-system-lld/00-components.svg)

The caller calls `FS` for each path operation and reads and writes through a `Handle`. Layers 1 to 8 derive each box. One example runs through the note: the tree has six directories and three files, and a logger holds `/logs/app.log` open.

![The example tree: names in directories, content in files](assets/file-system-lld/01-example-tree.svg)

| Action | What it does | Writes? |
|---|---|---|
| `Mkdir` / `MkdirAll` | Make one directory, or each directory of a path that does not exist, as `mkdir -p` does. | Yes |
| `OpenFile` | Open a file and return a `Handle`. With `Create`, make the file when the name is free. | Yes |
| `Handle.Write` | Write at the offset of the handle, or at the end with `Append`. | Yes |
| `Link` | Give a file one more name, as `ln` does. | Yes |
| `Rename` | Move a name to a new path, as `mv` does. Replace the target in the same step. | Yes |
| `Remove` / `RemoveAll` | Remove a file or an empty directory, or a whole subtree, as `rm -r` does. | Yes |
| `Handle.Close` | Close the handle. At the last close of a removed file, free its content. | Yes |
| `Stat` / `ReadDir` | Describe one name, or list the entries of a directory sorted by name. | No |
| `Handle.Read` | Read from the offset of the handle. | No |
| `Find` | Return the paths under a directory that match a `Filter`, as `find` does. | No |
| `Usage` | Return the used space and the capacity, as `df` does. | No |

## 3. Glossary

| Term | Meaning in this design |
|---|---|
| Path | A string such as `/home/alice/notes.txt`: names with a `/` between them, from the root. |
| Name | One part of a path, such as `alice`. A name lives only in the directory that holds it. |
| Entry | A name in a directory and the inode that it points at. |
| Inode | A file or a directory without its name. The type `node` is an inode. |
| Root | The directory `/`. It is its own parent. |
| Walk | The lookup of a path: one map lookup for each name, from the root. |
| Link | One name of a file. A hard link is a second link. |
| Handle | An open file: a pointer to the inode and an offset. |
| Offset | The place in the content where the next read or write of a handle starts. |
| Orphan | A file with no name and at least one open handle. |
| Freed | A file whose content is dropped, and whose size is off the used space. |
| Namespace lock | The lock `FS.mu`. It guards every directory. |
| File lock | The lock `file.mu`. It guards the content and the two counts of one file. |
| Used space | The bytes of every file that is not freed, orphans included: `FS.used`. |
| Filter | A rule that `Find` asks about each entry. |

## 4. Clarifying Questions

| Question | What it changes |
|---|---|
| What does a path look like? | Absolute, with `/` between names. `.`, `..` and repeated slashes are allowed. Each walk starts at the root. Layer 1. |
| Hard links? | Yes for files, no for directories. Then each directory has exactly one parent, and the directories form a tree. Layers 2 and 3. |
| Must a rename be atomic? | Yes, as POSIX says. A reader finds the old file or the new one at the target path. Layer 3. |
| What happens to an open file that is removed? | The Unix rule: the handle keeps its file, and the content goes at the last close. Layer 4. |
| What does a write do when the space runs out? | It writes nothing and returns `ErrNoSpace`. Layer 6. |
| How many callers at once? | Many goroutines. Walks run in parallel, and a large write must not stop them. Layer 7. |
| Symbolic links? | Not in the base design; see Extension Points. |
| How large is a directory? | Up to about 10,000 entries. A map gives an O(1) lookup, and `ReadDir` sorts the names on each call. |

**Assumptions:** one process; absolute paths; hard links for files only; no symbolic links, permissions or timestamps; a capacity of 100 KB in the examples.

## 5. Requirements and Use Cases

| Requirement | Primary use case | Observable result |
|---|---|---|
| Walk by name | `Stat("/home/alice/notes.txt")` | File 6, 2 KB, 2 links, after three map lookups. |
| Cheap move | `Rename("/home/alice/photos", "/home/bob/photos")` | `cat.jpg` is under `bob`. A directory of 10,000 files moves as fast as one file. |
| Hard link | `Link("/home/alice/notes.txt", "/home/bob/shared.txt")` | A write through one name shows through the other. `Stat` shows 2 links. |
| No loops | `Rename("/home", "/home/bob/old")` | `ErrInvalid`, and the tree does not change. |
| Atomic replace | Alice writes `notes.tmp`, then renames it over `notes.txt`. | A new reader gets the new content. A handle that was open before still reads the old content. |
| Delete while open | The rotator removes `app.log.1` while the logger writes to it. | The logger's writes go on. `Usage` counts the bytes until the logger closes. |
| Handles survive a rename | The rotator renames `app.log` while the logger writes through a handle. | The writes go to the renamed file. |
| Space limit | A write needs 20 KB, and 18 KB are free. | `ErrNoSpace`. The file and `Usage` do not change. |
| Writes do not block the tree | A goroutine writes 10 MB while others call `Stat` and `Rename`. | The other calls do not wait. |
| Find | `Find("/home", And(Files, NameMatch("*.txt")))` | `/home/alice/notes.txt` and `/home/bob/shared.txt`. |

**Try it yourself:** sketch the classes and their operations, then read on.

## 6. Layer 1: Names in Directories

**Requirement:** `Stat("/home/alice/notes.txt")` finds file 6 in three map lookups, and a move of `photos` with 10,000 files costs the same as a move of one file.

**First attempt: one map from the full path to a node.**

```text
store     "/home/alice/photos/p00001.jpg" -> content   10,000 keys
mv        each key under /home/alice/photos/: delete, insert
cost      10,000 rewrites: 1.2 ms in the lab
ls /home  scan all N keys for "/home/<name>"
```

**Fails because:** a move costs O(subtree), an `ls` costs O(all names), and a reader can see a move half done. That breaks Cheap move. Go's `testing/fstest.MapFS` uses this layout, which suits small read-only test trees.

**Invariant (safety):** a name exists only as a key in the map of its directory, and no inode stores a name or a path.

**Smallest change:** the inode interface `node`, implemented by `dir` and `file`. A `dir` maps names to nodes, and a walk does one map lookup per name:

```go
// walk starts at the root and follows names. The caller holds fsys.mu.
func (fsys *FS) walk(names []string) (node, error) {
	var n node = fsys.root
	for _, name := range names {
		d, ok := n.(*dir)
		if !ok {
			return nil, ErrNotDir // a file in the middle of the path
		}
		if n, ok = d.lookup(name); !ok {
			return nil, ErrNotExist
		}
	}
	return n, nil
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
```

`resolveParent` walks all but the last name and returns that directory and the last name, for each call that adds, moves or removes a name. A move changes two entries and one parent pointer, so the lab moves 10,000 files in 0.38 µs.

### Your turn

What does a walk of `/home/alice/notes.txt/..` return, and why not `/home/alice`?

<details><summary>Answer</summary>ErrNotDir. The walk reaches notes.txt, which is a file, and .. needs a directory before it. path.Clean would turn the path into /home/alice and hide the error.</details>

> [!IMPORTANT]
> **P1. Store a name in the container that holds it, not in the thing that it names.** Holds when a thing can move or have several names, and a lookup goes one level at a time.

## 7. Layer 2: Hard Links

**Requirement:** `Link("/home/alice/notes.txt", "/home/bob/shared.txt")`. A write through one name shows through the other, and `Stat` shows 2 links.

**First attempt: the name in the node, and the children in a slice.**

```text
node     {name: "notes.txt", data, parent}
link     one node, two names: a node has one name field
copy     a second node for shared.txt: writes do not show through
lookup   scan 10,000 children of photos for "p09999.jpg"
```

**Fails because:** a name field allows one name per file, so a hard link needs a copy, and the copies drift apart. That breaks Hard link. A slice also makes each step of the walk O(entries).

**Invariant (safety):** `file.links` equals the number of entries that point at the file, and a directory has exactly one name.

**Smallest change:** `Link` adds one more entry for a file that exists and raises `file.links`; it refuses a directory:

```go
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
	f.link() // links + 1, under f.mu
	parent.entries[name] = f
	return nil
}
```

A file keeps no pointer to a directory, because it has no single parent. A directory keeps `parent`, so `..` has one answer.

> [!IMPORTANT]
> **P2. Let many entries point at one record, and count them on the record.** Holds when the record must stay one thing under every name, and the last name decides its end.

## 8. Layer 3: Rename

**Requirement:** `Rename("/home", "/home/bob/old")` returns `ErrInvalid`, and the tree does not change. A rename over `notes.txt` replaces it in one step.

**First attempt: rename moves the entry with no check of the target.**

```text
mv /home /home/bob/old
from   dir 1 entries["home"] = dir 2; delete it
to     dir 4 (bob, under dir 2): entries["old"] = dir 2
after  dir 1 has no "home"; dir 2 holds bob, bob holds dir 2: a loop
```

**Fails because:** the moved directory now holds itself, and nothing reaches it from the root. That breaks No loops. A rename in two lock holds, delete then insert, breaks Atomic replace: a reader in between finds no `notes.txt`.

**Invariant (safety):** the directories form a tree, and one hold of `FS.mu` covers the loop check, the replace and the move, so a reader sees the old tree or the new one.

**Smallest change:** `Rename` holds the namespace lock once. `contains` walks up from the new parent, so the loop check costs O(depth), and `canReplace` applies the POSIX rules:

![Two renames: a move, and a move into its own subtree](assets/file-system-lld/02-rename.svg)

```go
	d, isDir := n.(*dir)
	if isDir && d.contains(to) {
		return pathErr("rename", newpath, ErrInvalid) // into its own subtree
	}
	if old, ok := to.entries[newName]; ok {
		if old == n {
			return nil // two names of one file, or the same name
		}
		if err := canReplace(n, old); err != nil {
			return pathErr("rename", newpath, err)
		}
		fsys.drop(old) // the old target loses this name (Layer 4)
	}
	delete(from.entries, oldName) // move one entry
	to.entries[newName] = n
	if isDir {
		d.parent = to
	}
	return nil
```

```go
// contains reports whether x is d or lies below d, by a walk up from x.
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
```

`canReplace` lets a file replace a file and a directory replace an empty directory; otherwise it returns `ErrIsDir`, `ErrNotDir` or `ErrNotEmpty`. A safe save writes a temp file and renames it over the old one.

> [!IMPORTANT]
> **P3. Check a move against the ancestors of its target, by a walk up.** Holds when each node has one parent, so the walk up is O(depth).

## 9. Layer 4: Delete While Open

**Requirement:** the logger holds `app.log` open and writes to it all day. The rotator removes the file. The logger's writes go on, and `Usage` counts the bytes until the logger closes.

**First attempt: remove frees the content at once.**

```text
logger    open app.log, write 40 KB            used 62 KB
rotator   rm app.log: free 40 KB now            used 22 KB
logger    write 20 KB through the same handle
          the write fails, or 20 KB go uncounted
```

**Fails because:** a name and a handle are two references to one file. If the content goes with the first, the other breaks or the used space is wrong. That breaks Delete while open.

**Invariant (safety):** a file keeps its content while `links` > 0 or `opens` > 0, and frees it exactly once, when both reach 0.

**Smallest change:** two counts on `file`, both under `file.mu`. `unlink` and `close` each take one count down, and `freeIfUnused` frees the content when both are 0:

```go
func (f *file) unlink() int64 {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.links--
	return f.freeIfUnused()
}

func (f *file) close() int64 {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.opens--
	return f.freeIfUnused()
}

// freeIfUnused drops the content when no name and no handle is left, and
// returns its size. The caller holds f.mu, so exactly one goroutine sees both counts at 0.
func (f *file) freeIfUnused() int64 {
	if f.links > 0 || f.opens > 0 {
		return 0
	}
	n := int64(len(f.data))
	f.data = nil
	return n
}
```

`file` does not know the `FS`: it returns a byte count, and the caller takes it off the used space. `Remove` deletes one entry and calls `drop`, which unlinks a file or every file below a directory, so a file with a name outside the subtree keeps its content. `Handle.Close` checks `closed` first, so a second close cannot take `opens` down two times.

![Log rotation while the logger writes](assets/file-system-lld/04-log-rotation.svg)

In steps 4 to 7 of the figure, `Usage` reports 82 KB while the names reach only 22 KB. This is a known production incident: `df` says the disk is full, and `du` finds much less, until the program closes the old log.

> [!IMPORTANT]
> **P4. Free a shared resource only when the last reference of every kind is gone.** Holds when references of different kinds can end in any order, and one lock covers all the counts.

## 10. Layer 5: Handles

**Requirement:** the rotator renames `app.log` to `app.log.1` while the logger writes through its handle. The writes go to the renamed file. Two appenders never write over each other.

**First attempt: a handle keeps the path and walks it for each read and write.**

```text
logger    h = Open("/logs/app.log")
rotator   rename app.log -> app.log.1
logger    h.Write: walk /logs/app.log: ErrNotExist
          or, after a new app.log appears, writes into the wrong file
```

**Fails because:** a rename breaks the handle, and each write takes the namespace lock and pays for a walk. That breaks Handles survive a rename.

**Invariant (safety):** a handle reads and writes the inode it opened, whatever happens to its names, and an `Append` write starts at the end of the file under the file lock.

**Smallest change:** `Handle` holds a `*file` and its own offset, and no path. `Write` takes only `file.mu`:

```go
func (h *Handle) Write(p []byte) (int, error) {
	if h.closed {
		return 0, ErrClosed
	}
	f := h.f
	f.mu.Lock()
	defer f.mu.Unlock()
	if h.append {
		h.off = int64(len(f.data)) // under f.mu, so two appends never get one offset
	}
	end := h.off + int64(len(p))
	if grow := end - int64(len(f.data)); grow > 0 {
		if err := h.fsys.reserve(grow); err != nil { // Layer 6
			return 0, err
		}
		f.data = append(f.data, make([]byte, grow)...)
	}
	copy(f.data[h.off:], p)
	h.off = end
	return len(p), nil
}
```

Two handles on one file have two offsets. One goroutine uses a `Handle` at a time; open one handle for each goroutine.

> [!IMPORTANT]
> **P5. Let a handle point at the object, not at its name.** Holds when names can change while the handle is open, and the object outlives its names.

## 11. Layer 6: The Space Limit

**Requirement:** the capacity is 100 KB and 90 KB are used. Two writers to two files each need 10 KB. One succeeds, and the other gets `ErrNoSpace` with no change.

**First attempt: load the used space, check it, then add.**

```text
writer A   load used = 90 KB; 90 + 10 <= 100: OK
writer B   load used = 90 KB; 90 + 10 <= 100: OK
A, B       used += 10 each: 110 KB with a capacity of 100 KB
```

**Fails because:** the two writes hold two different file locks, so nothing orders the check and the add. That breaks Space limit. A short write, as POSIX allows, would make each caller loop on a short count.

**Invariant (safety):** `FS.used` equals the content of every file that is not freed, orphans included, and never passes the capacity. A write changes all of its bytes or none.

**Smallest change:** `reserve` takes the new bytes with a compare and swap before the write changes the file:

```go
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
```

A mutex for one integer would add a third lock to the lock order of Layer 7.

### Your turn

90 KB are used of 100 KB. Writer A needs 6 KB and writer B needs 6 KB, at once. What happens?

<details><summary>Answer</summary>One compare and swap wins and moves used to 96 KB. The other one fails its swap, loads 96 KB, finds 96 + 6 > 100, and returns ErrNoSpace without a change to its file.</details>

> [!IMPORTANT]
> **P6. Reserve a shared budget with one atomic step before you change anything.** Holds when the budget is one number, and the writers hold no common lock.

## 12. Layer 7: Writes Do Not Block the Tree

**Requirement:** a goroutine writes 10 MB to `app.log` while others call `Stat`, `ReadDir` and a `Rename` of `app.log` itself. The other calls do not wait.

**First attempt: one mutex for the whole file system.**

```text
t=0 ms        writer: lock; copy 10 MB
t=0-0.5 ms    Stat, ReadDir, Rename: wait for the lock
all day       a logger slows every walk of the tree
```

**Fails because:** a write to one file blocks every path operation, which breaks Writes do not block the tree. A lock for each directory helps walks, but a rename across two directories must lock both in a safe order, and the loop check needs a tree that does not change during the check.

**Invariant (safety):** `FS.mu` comes before `file.mu`, a goroutine holds at most one `file.mu`, and a handle never takes `FS.mu`.

**Smallest change:** two lock levels. `FS.mu`, a readers-writer lock, guards every directory: walks share it, and a change of names takes it alone. `file.mu` guards the content and the counts of one file; a namespace call takes it after `FS.mu`, and a handle takes only it:

```text
 Stat, ReadDir, Find, OpenFile     ──► FS.mu.RLock ──┐  many readers at once
 Mkdir, Link, Rename, Remove       ──► FS.mu.Lock  ──┤  one writer at a time
                                                     └─► then file.mu of one file
 Handle.Read                       ──► file.mu.RLock      no FS.mu
 Handle.Write, Handle.Close        ──► file.mu.Lock       no FS.mu
                                         └─► FS.used: compare and swap, no lock
```

`Remove` shows the order: it takes `FS.mu`, deletes the entry, and `drop` then takes the lock of each file that loses a name:

```go
func (fsys *FS) Remove(path string) error {
	fsys.mu.Lock() // lock 1: the namespace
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
	delete(parent.entries, name)
	fsys.drop(n) // lock 2: file.mu of each file, one at a time, in unlink
	return nil
}
```

No code takes `FS.mu` while it holds a `file.mu`, and no code holds two file locks at once, so the two locks cannot deadlock. A namespace call costs under 1 µs, so one namespace lock allows more than a million changes each second. Linux uses a lock for each directory, plus one rename lock for each file system for the cross-directory case.

> [!IMPORTANT]
> **P7. Split a lock by what changes together, and keep one order between the parts.** Holds when the slow work touches one part only, and no call needs two inner locks.

## 13. Layer 8: Find (optional)

**Requirement:** `Find("/home", And(Files, NameMatch("*.txt")))` returns `/home/alice/notes.txt` and `/home/bob/shared.txt`, in a stable order.

**First attempt: the filter may call the `FS`, for example `Stat` on each path.**

```text
Find      FS.mu.RLock; visit /home/alice/notes.txt
writer    Rename waits for FS.mu.Lock
filter    Stat: FS.mu.RLock again; it waits behind the writer
Rename    waits for Find; Find waits for its own filter
```

**Fails because:** Go's `RWMutex` blocks a new reader when a writer waits, so the second `RLock` in one goroutine deadlocks. That breaks Find.

**Invariant (safety):** a `Filter` sees only a path and an `Info`, and never calls the `FS`.

**Smallest change:** `Filter` is a func type over a path and an `Info`, and small funcs such as `NameMatch`, `Files` and `LargerThan` combine with `And`. `Find` walks the subtree under the read lock and sorts the names of each directory:

```go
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
```

`find -type f -name '*.log' -size +1M` is `And(Files, NameMatch("*.log"), LargerThan(1 << 20))`. `Find` returns names, so file 6 shows up two times. A caller that wants the content of each match opens the paths after `Find` returns, with no lock held.

> [!IMPORTANT]
> **P8. A callback that runs under a lock must not call back into the owner of that lock.** Holds when the lock is not reentrant, or a writer that waits blocks new readers.

## 14. How We Derive the Entities

**Nouns:** file system, path, directory, file, content, name, hard link, handle, offset, capacity, filter; from the requirements: node, info.

| Noun | Becomes | Reason |
|---|---|---|
| File system | Entity → `FS` | The one stateful entry point. It owns the root, the namespace lock and the used space (Layers 6 and 7). |
| Node | Interface → `node` | Layer 1: a name and the thing it names must be apart. A directory entry points at a `node`, which `dir` and `file` implement. |
| Directory | Entity → `dir` | Layer 1: an inode number and a map of entries that changes. Without it, a move rewrites every path. |
| File | Entity → `file` | Layer 4: an inode number, content and two counts that change. |
| Path | Derived → `FS.walk` | Layer 1: no inode stores its path. The walk reads a path one name at a time. |
| Name | Attribute → `dir.entries` | A key in the map of the directory that holds it. |
| Hard link | Attribute → `dir.entries` | Layer 2: one more entry that names a file. Each name of a file is a link, so the design has no link type. |
| Handle | Entity → `Handle` | Layer 5: each handle has its own offset and open state. |
| Offset | Attribute → `Handle.off` | The place of the next read or write. |
| Content | Attribute → `file.data` | The bytes of the file. |
| Filter | Interface → `Filter` | Layer 8: a strategy, held as a func type. |
| Capacity | Attribute → `FS.capacity` | Layer 6: an `int64` that `New` sets. |
| Info | Value Object → `Info` | What a caller sees of one name, such as its size and whether it is a directory. |

**Responsibilities:** each type that the design keeps, with its one responsibility.

```text
FS      run each path operation under the namespace lock; keep the used space
node    be what a directory entry points at: a file or a directory
dir     map each name to an inode; know its one parent
file    hold the content; count its names and its open handles
Handle  read and write one file at its own offset
Info    describe one name to a caller
Filter  decide whether Find returns a path
```

## 15. Core Types

The full code, with a test for each example in this note, is in [labs/lld/file-system](../../labs/lld/file-system/). Run it with `go test -race ./...`.

### Primitives and Enums

```go
// Flag says how OpenFile opens a file. Flags combine with |.
type Flag uint8

const (
	Create Flag = 1 << iota // make the file when the name is free
	Trunc                   // empty the file when it opens
	Append                  // put each Write at the end of the file
)

// The errors. Each FS method wraps them in an *fs.PathError, so a caller
// tests them with errors.Is.
var (
	ErrNotExist = fs.ErrNotExist // no entry has the name
	ErrExist    = fs.ErrExist    // the name is taken
	ErrInvalid  = fs.ErrInvalid  // a bad path, or a directory moved into itself
	ErrClosed   = fs.ErrClosed   // the handle is closed
	ErrNotDir   = errors.New("not a directory")
	ErrIsDir    = errors.New("is a directory")
	ErrNotEmpty = errors.New("directory not empty")
	ErrNoSpace  = errors.New("no space left")
)
```

### Value Types

```go
// Info describes one name. It is an immutable copy: a later change to the
// file does not change an Info that a caller holds.
type Info struct {
	Name  string
	Ino   uint64 // the inode number; all names of one file have the same Ino
	IsDir bool
	Size  int64 // the length of the content; 0 for a directory
	Links int   // the number of names of a file; 1 for a directory
}
```

### Interfaces

```go
// node is called by the walk, Stat, ReadDir and Find; implemented by *file
// and *dir. A directory entry points at a node: an inode.
type node interface {
	info(name string) Info
}

// Filter is called by FS.Find; implemented by NameMatch, LargerThan, Files,
// And, or any func of this type. It must not call the FS, because Find runs
// it while it holds the namespace lock.
type Filter func(path string, info Info) bool
```

### Entities

```go
// FS is an in-memory file system. It is safe for concurrent use.
type FS struct {
	mu       sync.RWMutex // the namespace lock: guards every dir, and next
	root     *dir
	next     uint64 // the last inode number given out
	capacity int64
	used     atomic.Int64 // the bytes of the files that are not freed
}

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

// Handle is an open file. It points at the inode, not at a path.
// One goroutine uses a Handle at a time.
type Handle struct {
	fsys   *FS
	f      *file
	off    int64 // where the next Read or Write starts
	append bool
	closed bool
}
```

## 16. Entity and Communication Diagram

```mermaid
classDiagram
    direction LR
    %% ── Interfaces ──
    class node {
        <<interface>>
        +info(name string) Info
    }
    class Filter {
        <<interface>>
        +func(path string, info Info) bool
    }
    %% ── Concrete classes ──
    class FS {
        -mu sync.RWMutex
        -root *dir
        -next uint64
        -capacity int64
        -used atomic.Int64
        +Mkdir(path string) error
        +MkdirAll(path string) error
        +OpenFile(path string, flag Flag) (*Handle, error)
        +ReadFile(path string) ([]byte, error)
        +WriteFile(path string, data []byte) error
        +Stat(path string) (Info, error)
        +ReadDir(path string) ([]Info, error)
        +Link(oldpath string, newpath string) error
        +Rename(oldpath string, newpath string) error
        +Remove(path string) error
        +RemoveAll(path string) error
        +Find(root string, match Filter) ([]string, error)
        +Usage() (int64, int64)
        -walk(names []string) (node, error)
        -resolveParent(path string) (*dir, string, error)
        -drop(n node) void
        -reserve(n int64) error
        -release(n int64) void
    }
    class dir {
        -ino uint64
        -parent *dir
        -entries map[string]node
        +info(name string) Info
        -lookup(name string) (node, bool)
        -contains(x *dir) bool
    }
    class file {
        -ino uint64
        -mu sync.RWMutex
        -data []byte
        -links int
        -opens int
        +info(name string) Info
        -link() void
        -unlink() int64
        -open(trunc bool) int64
        -close() int64
        -freeIfUnused() int64
    }
    class Handle {
        -fsys *FS
        -f *file
        -off int64
        -append bool
        -closed bool
        +Read(p []byte) (int, error)
        +Write(p []byte) (int, error)
        +Seek(offset int64, whence int) (int64, error)
        +Close() error
    }
    %% ── Value types ──
    class Info {
        +Name string
        +Ino uint64
        +IsDir bool
        +Size int64
        +Links int
    }
    %% ── Realizations ──
    dir ..|> node
    file ..|> node
    %% ── Compositions, aggregations and associations ──
    FS *-- "1" dir : root
    dir o-- "*" node : entries
    dir --> "1" dir : parent
    Handle "*" --> "1" file : f
    Handle "*" --> "1" FS : fsys
    %% ── Dependencies ──
    FS ..> Handle : OpenFile returns
    FS ..> Info : returns
    FS ..> Filter : Find calls
    node ..> Info : returns
    Filter ..> Info : reads
```

`dir o-- node` is an aggregation, not a composition: a file with two names belongs to two directories.

## 17. Design Patterns Used

| Pattern | Where | Why it fits |
|---|---|---|
| Composite | `node`, `dir`, `file` | A `dir` is a `node` and holds nodes. `Stat`, `ReadDir` and `Find` ask any node for its `Info`, and only the walk must tell a directory from a file (Layer 1). |
| Specification | `Filter`, `NameMatch`, `LargerThan`, `Files`, `And` | Each rule tests one entry, and `And` combines rules (Layer 8). |
| Value Object | `Info` | `Stat`, `ReadDir` and `Find` return copies, so a later write does not change an `Info` that a caller holds. |

### SOLID in This Design

**Single Responsibility:** `dir` changes when the storage of names changes, for example a B-tree for very large directories. `file` changes when the storage of content changes. `Handle` changes when the read and write rules change. `FS` changes when a path operation is added.

**Open/Closed:** a new search rule is an `And` of the filters that exist, or one new `Filter` func; `Find` does not change. A new inode kind, such as a symbolic link, implements `node`, and `Stat` and `ReadDir` work with it with no change; only the walk gets one new case.

**Liskov Substitution:** every `node` returns an `Info` whose `Ino` is its own inode number and whose `IsDir` is true only for a directory. Every `Filter` gives the same answer for the same input, returns fast, and never calls the `FS`.

**Interface Segregation:** `node` has one method. Methods that only a directory needs, such as `lookup`, stay on `dir`. `Filter` sees only a path and an `Info`; a content search such as grep opens each path after `Find` returns.

**Dependency Inversion:** callers depend on `FS`, `Handle`, `Info` and `Filter` only; `node`, `dir` and `file` are unexported. Memory is the only storage, so the base design has no port. A disk enters as a `BlockStore` interface; see Extension Points.

## 18. State Machine: File Inode

A file has three states. No field stores the state: the two counts give it (Layer 4).

![State machine: a file inode](assets/file-system-lld/03-file-states.svg)

| From | Event | Guard | To | Effect |
|---|---|---|---|---|
| [*] | `Create` | | Linked | links = 1 |
| Linked | `Link` | | Linked | links + 1 |
| Linked | `Open` | | Linked | opens + 1 |
| Linked | `Close` | | Linked | opens − 1 |
| Linked | `Unlink` | links > 1 | Linked | links − 1 |
| Linked | `Unlink` | last link, opens > 0 | Orphan | links = 0; keep the content |
| Linked | `Unlink` | last link, opens = 0 | Freed | give back the content |
| Orphan | `Read` or `Write` | | Orphan | the handle works as before |
| Orphan | `Close` | opens > 1 | Orphan | opens − 1 |
| Orphan | `Close` | last handle | Freed | give back the content |

`Unlink` is the event of `Remove`, of `RemoveAll` for each file below the path, and of a `Rename` over a file. An orphan never gets a new handle, because `OpenFile` needs a name.

## 19. Concurrency Model

```text
 caller goroutines, any number
   path operations     ──► FS.mu (RW) ──► then one file.mu: the counts, or the size for Stat
   handle operations   ──► one file.mu only
   space               ──► FS.used: compare and swap, no lock
 lock order: FS.mu first, then one file.mu. A handle never takes FS.mu.
```

`TestConcurrentUse` runs writers, a mover, a loop check, a linker and readers at once under `go test -race`. At the end, the used space equals the content that names reach, and each directory has the right parent. `TestWriteDoesNotBlockTheTree` holds the lock of `app.log`, and `Stat`, `ReadDir`, `Mkdir` and a rename of `app.log` itself still return.

**Ownership invariant:** the fields of each `dir` and `FS.next` change only under the write lock of `FS.mu`. Each field of a `file` except `ino` changes only under its `file.mu`. `FS.used` changes only by an atomic add or a compare and swap. One goroutine uses a `Handle` at a time.

**Concurrency patterns:**

- Readers-writer lock, in `FS` and `file`: walks run in parallel, reads of one file run in parallel, and a change waits for them.
- Lock order, in `FS` and `file`: the namespace lock always comes before a file lock.

## 20. Key Design Decisions and Rejected Alternatives

### Names live in directories

**Chosen:** each directory maps names to inodes. No inode stores its name or its path.

**Rejected: a map from the full path to a node.** A move rewrites each key below the moved directory. Layer 1.

**Rejected: a name field in each node.** A hard link then needs a copy, and the copies drift apart. Layer 2.

### A directory has exactly one parent

**Chosen:** `Link` refuses a directory, and `Rename` refuses a move into the subtree of the moved directory.

**Rejected: hard links to directories.** `..` then has more than one answer, and `RemoveAll` and `Find` need a visited set to stop at a loop.

**Rejected: a loop check that walks down the moved subtree.** It costs O(subtree); the walk up costs O(depth). Layer 3.

### Two counts decide when the content goes

**Chosen:** `file.links` and `file.opens`, both under `file.mu`.

**Rejected: free the content at the last name.** An open handle then fails, or it writes bytes that the used space does not count. Layer 4.

**Rejected: leave it to the garbage collector.** The file system cannot know when, so `Usage` and `ErrNoSpace` would be wrong.

### One namespace lock and one lock for each file

**Chosen:** `FS.mu` for the tree and `file.mu` for each file, always in that order.

**Rejected: one mutex for everything.** A 10 MB write holds it, and every walk waits. Layer 7.

**Rejected: one lock for each directory.** A rename must lock two directories in order and still needs a stable tree for the loop check. Layer 7.

### A write is all or nothing

**Chosen:** `Write` reserves all new bytes with a compare and swap before it changes the file.

**Rejected: a short write, as POSIX allows.** Each caller must loop on a short count, and a log line can end half written. Layer 6.

## 21. Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| A path that does not start with `/` | `split` returns `ErrInvalid`. The design has no working directory. |
| `//home///alice/` | `split` drops the empty names, so the walk sees `/home/alice`. |
| `Mkdir("/")` or `Remove("/")` | `resolveParent` returns `ErrInvalid`, because the root is not an entry of any directory. |
| `mv /a/b /a` | `/a` is a directory that is not empty, so `Rename` returns `ErrNotEmpty`. |
| A rename between two names of one file | No change. Both names stay, as POSIX says. |
| A rename over a file that a handle holds open | The old file loses one link and can become an orphan. The handle still reads the old content. |
| `WriteFile` gets `ErrNoSpace` | `Trunc` already emptied the file. A safe save writes a temp file and renames it. |
| A `Seek` past the end, then a `Write` | The gap fills with zeros, and the zeros count in the used space. |
| `Find` over a million names | It holds the read lock for the whole walk, and writers wait for it. A walk in batches is an extension. |
| `ReadDir` of a directory with 10,000 entries | It sorts the names on each call, O(k log k). |

## 22. Extension Points

| Extension | What changes |
|---|---|
| Symbolic links | A new `symlink` type implements `node` and holds a target path. `walk` follows it with a hop count and returns an error after 40 hops, as Linux does. |
| Permissions | `dir` and `file` get mode bits and an owner. `walk` checks the search bit of each directory for the caller. |
| Working directory | A `Proc` type holds a `cwd *dir`. A relative path starts the walk there. |
| Per-directory locks | `dir` gets its own lock. The walk takes the locks hand over hand, and a rename across directories takes one rename lock first. |
| Large files | `file.data` becomes a list of fixed-size pages. A write past the end adds pages and copies no old content. |
| Persistence | A `BlockStore` interface under `file` holds the pages, and a journal makes each change of names atomic on disk. |
| `io/fs` support | An adapter implements `fs.FS` on top of `FS`, so `fs.WalkDir` and `http.FileServer` work with it. |

## 23. Staff-Level Summary

```text
CALLERS    goroutines with paths and handles
             │ Mkdir, Link, Rename, Remove,              │ Read, Write, Seek, Close
             │ Stat, ReadDir, Find, OpenFile             │
             ▼                                           ▼
NAMESPACE  FS under FS.mu (readers-writer lock)        Handle: offset, no path
           walk, resolveParent, loop check               │
           Find with a Filter (Specification)            │
             │ dir.entries: name → node (Composite)      │
             ▼                                           ▼
INODES     dir: entries, parent           file under file.mu: content, links, opens
                                             │ reserve, release
                                             ▼
SPACE      FS.used: compare and swap, no lock
```

### Invariants

1. **A name is an entry.** A name exists only as a key in the map of its directory. No inode stores a name or a path. Safety.
2. **The directories form a tree.** Each directory except the root has exactly one parent, and that parent holds its name. Safety.
3. **Content lives while referenced.** A file keeps its content while `links` > 0 or `opens` > 0, and frees it exactly once, when both reach 0. Safety.
4. **The used space is exact.** `FS.used` equals the content of every file that is not freed, orphans included, and never passes the capacity. Safety.
5. **A rename is one step.** One hold of `FS.mu` covers the loop check, the replace and the move. Safety.
6. **Locks have one order.** `FS.mu` comes before `file.mu`, a goroutine holds at most one `file.mu`, and a handle never takes `FS.mu`. Safety.

### Sources

- [POSIX rename()](https://pubs.opengroup.org/onlinepubs/9699919799/functions/rename.html): the replace rules, the loop error and the atomic replace.
- [Linux unlink(2)](https://man7.org/linux/man-pages/man2/unlink.2.html): a file stays while a process holds it open.
- [Linux path_resolution(7)](https://man7.org/linux/man-pages/man7/path_resolution.7.html): the walk, `.` and `..`, and the limit on symbolic links.
- [Linux kernel: directory locking](https://docs.kernel.org/filesystems/directory-locking.html): locks for each directory, and the rename lock for each file system.
- [Go testing/fstest.MapFS](https://pkg.go.dev/testing/fstest#MapFS): a map from path to file, the layout that Layer 1 rejects.

## 24. Practice

### Change One Requirement

For each change, name the first decision and the smallest change. Then open the answers.

1. Add symbolic links.
2. Add a working directory and relative paths.
3. Files grow to many gigabytes.
4. Directories hold a million entries, and callers page through them.

<details><summary>Answers</summary>1. The first decision is where the walk follows a link: a symlink type implements node, and walk follows it with a hop count that stops at 40; The directories form a tree still holds, because a symlink is not a hard link. 2. A Proc type holds cwd *dir, and a relative path starts the walk there; A name is an entry still holds. 3. file.data becomes a list of fixed-size pages, so a write past the end copies no old content; Content lives while referenced still holds. 4. dir.entries becomes a B-tree, so ReadDir pages in name order without a sort; A name is an entry still holds.</details>

### Transfer Problem

Give this to someone who has not read this page, or do it yourself in 25 minutes on a blank page.

> Design the tag tree of a photo app. A user files photos under nested albums such as `Trips/2026/Goa`, and one photo can appear in several albums. Albums can be renamed and moved under other albums, and the app shows the photo count of each album. A photo removed from its last album goes to "Recently deleted", but a photo that the editor has open stays editable until the editor closes. Each user has a storage quota, and several devices sync changes at once.

Write the operations, the owner of each piece of state, the invariants, the method signatures, and one trace of an input on which an obvious design fails.

<details><summary>Answer key: one point each</summary>1. An album maps names to children; no photo stores its album path, so a move of an album changes one entry. 2. A photo in several albums is one record with a count of the albums that hold it. 3. A move of an album checks the ancestors of the new parent, so an album cannot move into itself. 4. A photo leaves when it is in no album and no editor holds it open. 5. The quota is one number reserved with an atomic step before an upload. 6. One lock for the album tree, and one for each photo, always in that order. Where a rule of this note does not apply as it is: a photo that leaves its last album goes to Recently deleted and is not freed, so the end of a photo is a state change with a timer for the final delete, not a free at the last close. A score is a diagnostic. It does not prove that the reader learned the method.</details>

### Rebuild Check

Two days after you read this page, take a blank page and 30 minutes, with no notes. Design the core again: the types, `walk`, `Link`, `Rename` with `contains`, `file.unlink` and `freeIfUnused`, `Handle.Write` and `reserve`. Then check the result against each invariant of the Staff-Level Summary, and against your sketch from Try it yourself. Each invariant that your design breaks names the layer to read again.

### Recall Cards

<details><summary>P1. What does a move of a directory with 10,000 files cost?</summary>Two map entries and one parent pointer, because names live in directories. Counterexample: a map from full path to node rewrites 10,000 keys.</details>

<details><summary>P2. How does one file get two names?</summary>Two entries point at one file, and file.links counts them. Counterexample: a name field in the node forces a copy that drifts apart.</details>

<details><summary>P3. What stops mv /home /home/bob/old?</summary>contains walks up from the new parent and finds the moved directory. Counterexample: without the check, /home holds itself and nothing reaches it.</details>

<details><summary>P4. The rotator removes a log that the logger still writes. What happens?</summary>The file becomes an orphan and keeps its bytes until the last handle closes. Counterexample: a free at the last name breaks the handle or hides 20 KB from Usage.</details>

<details><summary>P5. Why does a handle survive a rename?</summary>It points at the inode, not at a path. Counterexample: a handle that walks its path fails with ErrNotExist after the rename.</details>

<details><summary>P6. Two writers race for the last 10 KB. What happens?</summary>reserve uses a compare and swap, so one wins and the other gets ErrNoSpace. Counterexample: load then add lets both pass and uses 110 KB of 100.</details>

<details><summary>P7. Does a 10 MB write block ls?</summary>No: it holds only its file lock; the namespace lock guards the tree. Counterexample: one mutex makes every walk wait for the copy.</details>

<details><summary>P8. Why must a Filter not call Stat?</summary>Find holds the read lock, and a second RLock waits behind a writer that waits. Counterexample: Find, a Rename and the Filter wait for each other for ever.</details>

<details><summary>Invariant: A name is an entry</summary>Names live only in directory maps. Counterexample: a path stored in a node goes stale on a move.</details>

<details><summary>Invariant: The directories form a tree</summary>One parent per directory. Counterexample: a hard link to a directory gives .. two answers.</details>

<details><summary>Invariant: Content lives while referenced</summary>Freed once, when links and opens are both 0. Counterexample: two Close calls on one handle free the file while another handle reads it.</details>

<details><summary>Invariant: The used space is exact</summary>FS.used matches the content of every file not freed. Counterexample: an orphan freed early leaves Usage too low.</details>

<details><summary>Invariant: A rename is one step</summary>One lock hold covers check, replace and move. Counterexample: delete then insert lets a reader find no notes.txt.</details>

<details><summary>Invariant: Locks have one order</summary>FS.mu before file.mu; one file lock at most. Counterexample: a handle that takes FS.mu under its file lock can deadlock with Remove.</details>

## 25. Principles and Where Else They Apply

| Principle | Holds when | Other notes |
|---|---|---|
| P1. Store a name in the container that holds it, not in the thing that it names | A thing can move or have several names, and a lookup goes one level at a time. | None yet |
| P2. Let many entries point at one record, and count them on the record | The record must stay one thing under every name, and the last name decides its end. | None yet |
| P3. Check a move against the ancestors of its target, by a walk up | Each node has one parent, so the walk up is O(depth). | None yet |
| P4. Free a shared resource only when the last reference of every kind is gone | References of different kinds can end in any order, and one lock covers all the counts. | None yet |
| P5. Let a handle point at the object, not at its name | Names can change while the handle is open, and the object outlives its names. | None yet |
| P6. Reserve a shared budget with one atomic step before you change anything | The budget is one number, and the writers hold no common lock. | None yet |
| P7. Split a lock by what changes together, and keep one order between the parts | The slow work touches one part only, and no call needs two inner locks. | [Library management](library-management-lld.md): book lock first, member lock second. |
| P8. A callback that runs under a lock must not call back into the owner of that lock | The lock is not reentrant, or a writer that waits blocks new readers. | None yet |

## 26. Evidence

The lab is [labs/lld/file-system](../../labs/lld/file-system/). `go test -race ./...` passes all 21 tests.

| Claim | Test | Status |
|---|---|---|
| The example tree has the inode numbers of the figure (Layer 1). | `TestExampleTree` | Passes |
| A walk does one map lookup per name (Layer 1). | `TestWalk` | Passes |
| `.`, `..` and the two errors of a walk (Layer 1). | `TestWalkDotsAndErrors` | Passes |
| `ReadDir` sorts, and `Mkdir` and `MkdirAll` follow their rules. | `TestReadDirSorted`, `TestMkdir` | Passes |
| A link is a second name, and a write shows through both (Layer 2). | `TestLink` | Passes |
| A rename moves one entry, and the subtree comes along (Layer 3). | `TestRenameMovesSubtree` | Passes |
| A directory cannot move into its own subtree (Layer 3). | `TestRenameIntoItself` | Passes |
| The rules for a rename over a name that exists, and the atomic replace (Layer 3). | `TestRenameOver`, `TestAtomicReplace` | Passes |
| Remove drops one name, and `RemoveAll` keeps a file with a name outside (Layer 4). | `TestRemove`, `TestRemoveAll` | Passes |
| The three states of a file: linked, orphan, freed (Layer 4). | `TestFileStates` | Passes |
| The log rotation flow, step by step (Layers 4 and 5). | `TestLogRotation` | Passes |
| Each handle has its own offset, and appenders never overlap (Layer 5). | `TestHandles` | Passes |
| Open errors and `Trunc`. | `TestOpenErrors`, `TestTrunc` | Passes |
| A write that does not fit changes nothing (Layer 6). | `TestNoSpace` | Passes |
| A long write blocks only its own file (Layer 7). | `TestWriteDoesNotBlockTheTree` | Passes |
| Concurrent writers, movers, linkers and readers leave an exact used space and a correct tree (Layers 3, 4, 6 and 7). | `TestConcurrentUse` | Passes |
| `Find` walks the subtree in name order (Layer 8). | `TestFind` | Passes |
| A move costs 0.38 µs for 10,000 files, a path map 1.2 ms, and a 10 MB write about 0.5 ms. | `BenchmarkRenameDir`, `BenchmarkRenameFlatMap`, `BenchmarkWrite10MB` are benchmarks, not tests. | Not checked |
| A `Filter` that calls the `FS` can deadlock (Layer 8). | None | Not checked |
| The transfer-problem score shows that a reader learned the method. | None | Not checked |
