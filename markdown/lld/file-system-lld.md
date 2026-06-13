# File System LLD

## Interview Positioning

"Design a file system" looks like a data-structure question — *it's a tree, draw
a tree* — and a candidate who stops there has shown the floor. That's LeetCode 588
("Design In-Memory File System"): a `map[string]*Node`, a path split, done. The
staff-level test is what sits on top of the tree:

- Can you model files and directories so that **one set of operations works
  uniformly on both** (Composite), instead of branching on type everywhere?
- Is **path resolution** a clean, total function — `.`, `..`, `//`, trailing
  slashes, absolute vs relative, symlink hops with a loop budget — or a pile of
  string hacks that break on `/a/../../b`?
- What is the **concurrency model for a mutable tree**? A single global lock is
  correct but serialises unrelated subtrees. The moment you go finer-grained,
  `move(src, dst)` needs **two locks** and you have invented a deadlock. Can you
  name the hazard and the lock-ordering fix?
- Do you separate **the open file (a cursor) from the file's bytes (an inode)**,
  and **the name from the object** (dentry vs inode) — the two splits that make
  handles, hard links, and clean renames fall out for free?
- Is the **content layer an interface**, so the same tree works over RAM today
  and a disk or object store tomorrow (Strategy + DIP)?

A shallow answer ships a `Node` struct with a children map and a recursive
`find`. A staff-level answer ships a path resolver that is a total function, a
content interface the tree never looks inside, and a locking story with the
`move` deadlock named and killed by a global lock order — the same way Linux
serialises cross-directory rename with one per-superblock mutex.

---

## What Are We Designing?

An **in-memory, thread-safe hierarchical file system**: a single rooted tree of
directories and files, addressed by string paths, supporting the operations a
shell needs —

- `mkdir` (with and without `-p`), `create`/`open`, `read`/`write` at arbitrary
  offsets, `ls`, `stat`, `rm` (file and recursive), `mv`/rename, `ln -s`
  (symbolic links), and recursive `search`/walk.

It must resolve paths correctly (relative, `.`, `..`, symlinks), be safe under
concurrent callers, keep file content behind an interface so the backing store
is swappable, and expose a small path-based facade so callers never touch the
tree directly.

**Out of scope** (these are OS / HLD concerns, not LLD):

- On-disk block allocation, free-space bitmaps, the superblock, journaling, and
  crash recovery.
- Page cache, write-back, and `fsync` durability semantics.
- Distribution, replication, and network protocols (NFS, S3). The content
  interface is the seam where those plug in, but their internals belong in
  `../system-design/`.

---

## Clarifying Questions

| Question | What it changes |
| --- | --- |
| Absolute paths only, or relative paths with a current working directory? | Relative paths need a `cwd` anchor and `..`/`.` resolution. It turns `resolve` from "split and index" into a stateful tree walk. |
| In-memory only, or persisted to a disk/remote store? | Drives a `Storage` interface for file bytes (Strategy). In-memory is a growable buffer; disk wraps `*os.File`; remote wraps an object store. The tree never changes. |
| Single-threaded, or concurrent readers and writers? | This is the whole locking model. Single-threaded → no locks. Concurrent → a tree lock at minimum, and a `move` deadlock to defuse if we go per-node. |
| Symbolic links? Hard links? | Symlinks add a `Symlink` node + hop-budgeted resolution + loop detection. Hard links force the **inode/dentry split** (one object, many names, refcount) and forbid linking directories. |
| Permissions and ownership? | Adds `uid/gid/mode` to metadata and an access-check pass before every op. Cleanly a decorator/middleware over the facade, not a change to the tree. |
| Max file size / streaming writes? | A single `[]byte` is fine to a point; large/sparse files want a chunked block list or an `io.ReaderAt`-style content backend. The `Storage` interface hides the choice. |
| Case-sensitive names? Name length / charset limits? | Decides whether the children-map key is the raw name or a normalised form, and what `Create` rejects. |
| `ls` ordering — insertion, sorted, or unspecified? | A `map[string]Node` gives O(1) lookup but no order; if `ls` must be sorted we sort on read or keep an auxiliary ordered index. |
| Must `move` across directories be atomic? | Yes for POSIX `rename`. Under fine-grained locks this is the two-lock section; under a global lock it's free. |

**Assumptions for the rest of this note**: a single rooted tree; paths are
absolute or relative to a per-handle `cwd`; in-memory content behind a `Storage`
interface (default = growable buffer); concurrent access with a tree-level
`sync.RWMutex` as the correct default and per-node locking documented as the
scale path; symbolic links supported with a hop budget; hard links and
permissions treated as extensions; `ls` sorted on read; names are
case-sensitive, non-empty, and may not be `.` or `..`.

---

## How We Derive the Entities

Nouns from the problem: *file system, file, directory, path, name, content
(bytes), block, metadata, permission, owner, symbolic link, hard link, mount,
inode, directory entry, handle, offset, user, root.*

| Noun | Keep? | Reason |
| --- | --- | --- |
| File system | ✅ `FileSystem` | The public facade. Owns the root and turns path strings into tree operations. Callers see only this. |
| Directory | ✅ `Directory` | A `Node` that contains other nodes — the **composite**. Owns a `name → Node` map. |
| File | ✅ `File` | A `Node` that contains bytes — the **leaf**. Owns a `Storage`, not a raw slice. |
| Symbolic link | ✅ `Symlink` | A third `Node` whose payload is a target *path string*, resolved lazily during a walk. |
| Node / component | ✅ `Node` | The Composite interface that `File`, `Directory`, `Symlink` all satisfy, so traversal and `stat` are uniform. |
| Path | ✅ `Path` (value type) | A parsed, immutable path — `{absolute, segments}`. Parsing once, up front, keeps `resolve` clean. |
| Name | ❌ → field | A node's name is a field on the node (and the key in its parent's map). Not an entity. |
| Content / bytes | ✅ `Storage` | An **interface**, not a `[]byte`. This is the seam for in-memory vs disk vs remote (Strategy + DIP). |
| Block | ❌ → inside `Storage` | Chunking is an implementation detail of a `Storage` backend, invisible to the tree. |
| Metadata | ✅ `Metadata` (value type) | Size, mode, mtime — read often, copied into `Stat`. |
| Inode | ◐ → the node itself (split out for hard links) | In the core design the `Node` *is* the inode. The **dentry/inode split** is introduced as a decision when hard links are required. |
| Directory entry (dentry) | ◐ → the parent's map edge | In the core design, the `(name → Node)` pair in a directory's map *is* the dentry. Made explicit only for hard links. |
| Handle / open file | ✅ `Handle` | The **open file description**: a cursor (`offset`) + `flag` over a `File`. Separating it from the file is what lets two readers hold independent offsets. |
| Offset | ❌ → field on `Handle` | The cursor lives on the handle, never on the file. |
| Permission / owner / user | ❌ → metadata + extension | `mode`/`uid` on `Metadata`; the *check* is a facade decorator, deferred to extensions. |
| Mount | ❌ → extension | Grafting another `FileSystem` at a path is an extension point, not core. |
| Clock | ✅ `Clock` | Injectable time source for deterministic `mtime` in tests — same pattern as the cache/rate-limiter notes. |

Surviving entities and their **single-sentence responsibilities**:

- `FileSystem` — public facade; parses a path, resolves it against the tree under
  the correct lock, and performs the requested namespace or content operation.
- `Node` — Composite interface; lets the resolver treat files, directories, and
  symlinks uniformly for `name`, `parent`, `type`, and `stat`.
- `Directory` — composite node; owns a `map[string]Node` of children and is the
  only node type the resolver may descend into.
- `File` — leaf node; owns a `Storage` for its bytes and nothing else.
- `Symlink` — leaf node; holds a target path string the resolver expands lazily.
- `Path` — immutable parsed path (`absolute` flag + cleaned `segments`).
- `Storage` — interface over a file's bytes: random-access read/write, truncate,
  size. Default impl is an in-memory growable buffer.
- `Handle` — open file description; a `(File, offset, flag)` triple that advances
  its own cursor on `Read`/`Write`.
- `Metadata` / `Stat` — value types carrying mode, size, and mtime.
- `Clock` — `Now() time.Time`; production wraps `time.Now`, tests freeze it.

---

## Design Patterns Used (and Why)

| Pattern | Where | Why it fits |
| --- | --- | --- |
| **Composite** | `Node` ← `File`, `Directory`, `Symlink` | The defining pattern. A directory contains nodes that may themselves be directories. Modelling leaf and container under one interface means `stat`, traversal, and recursive delete are written once, not branched per type. |
| **Facade** | `FileSystem` | Callers say `fs.Create("/a/b.txt")`, never "resolve the parent, assert it's a directory, insert into its map". The tree, the resolver, and the locks stay hidden. |
| **Strategy** | `Storage` interface | File bytes are the thing most likely to change backend (RAM → disk → S3 → chunked). Isolating them behind an interface keeps `File` and the tree closed for modification. |
| **Iterator / Visitor** | recursive walk for `search`, `du`, recursive `rm` | A `Visitor` decouples "what to do at each node" (size accumulation, name match, deletion) from "how to traverse the tree", so new tree-wide operations need zero changes to `Node`. |
| **Builder (functional options)** | `New(opts ...Option)` | Optional knobs — clock, default storage factory, case sensitivity, symlink hop budget — without an eight-argument constructor. |
| **Decorator** | permission checks, metrics, read-only mounts | Cross-cutting policy wraps the `FileSystem` interface; the core stays single-purpose. |
| **Observer** | `Watch(path)` → channel of `FileEvent` | The inotify analogue. Mutations emit events to subscribers without the tree knowing who is listening. |

### SOLID in This Design

- **SRP** — Each type changes for one reason:
  - `FileSystem` changes only if the public path-based contract changes.
  - `Directory` changes only if the child-indexing strategy changes.
  - `memStorage` changes only if the in-memory byte layout changes.
  - The path resolver changes only if path *grammar* changes (a new segment kind
    like `~`).
- **OCP** — A disk-backed file is a new `Storage` implementation; zero lines change
  in `File`, `Directory`, or the resolver. A new tree-wide query (find-by-mtime)
  is a new `Visitor`; the tree is untouched. Permissions are a decorator over
  `FileSystem`; the core is untouched.
- **LSP** — Every `Node` implementation must answer `Name`, `Parent`, `Type`, and
  `Stat` without side effects, and only `*Directory` may be descended into — the
  resolver enforces this with a type assertion and returns `ErrNotDir` otherwise,
  so substituting any node where a directory is expected fails *loudly*, never
  silently. Every `Storage` must make `WriteAt` past EOF zero-fill the gap, so the
  tree can rely on sparse-write semantics regardless of backend.
- **ISP** — `Storage` is exactly random-access I/O (`ReadAt`, `WriteAt`,
  `Truncate`, `Size`) — it is intentionally *not* given `Name()` or `Stat()`,
  which belong to `Node`. Resist bolting directory operations onto `Node`
  (`AddChild`, `Children`); those live only on `*Directory`, so a `File` never
  carries methods it must panic on.
- **DIP** — `FileSystem` depends on the `Storage`, `Clock`, and `Node` *interfaces*.
  A `File` is handed a `Storage` at construction; no method calls
  `new(memStorage)` inside business logic. Wiring happens in `New` / `Create`.

---

## Core Types

### Primitives, Enums, and Errors

```go
// NodeType tags each node so the resolver can branch without reflection.
type NodeType uint8

const (
    FileNode NodeType = iota
    DirNode
    SymlinkNode
)

// Flag controls how a Handle is opened (bitmask, combinable).
type Flag int

const (
    O_RDONLY Flag = 1 << iota
    O_WRONLY
    O_RDWR
    O_APPEND // every Write seeks to end first
    O_CREATE // create if absent
    O_TRUNC  // truncate to zero on open
)

// Sentinel errors. Named constants, not fmt.Errorf strings, because callers
// branch on them (errors.Is) — the same way os.IsNotExist is used in real code.
var (
    ErrNotFound     = errors.New("fs: no such file or directory")
    ErrExists       = errors.New("fs: file exists")
    ErrNotDir       = errors.New("fs: not a directory")
    ErrIsDir        = errors.New("fs: is a directory")
    ErrNotEmpty     = errors.New("fs: directory not empty")
    ErrInvalidPath  = errors.New("fs: invalid path")
    ErrInvalidName  = errors.New("fs: invalid name")
    ErrTooManyLinks = errors.New("fs: too many levels of symbolic links")
    ErrInvalidMove  = errors.New("fs: cannot move a directory inside itself")
)

const maxSymlinkHops = 40 // Linux uses 40; the budget makes resolve a total function
```

### Value Types (immutable to callers)

```go
// Metadata is per-node bookkeeping. Mutated only under the tree lock.
type Metadata struct {
    Mode    uint32    // permission bits; unused by core ops, read by the perms decorator
    Size    int64     // bytes for a file; 0 for a directory
    ModTime time.Time
}

// Stat is the read-only snapshot returned to callers. A copy, never a pointer
// into the live tree — callers must not be able to mutate the FS by holding it.
type Stat struct {
    Name    string
    Type    NodeType
    Size    int64
    Mode    uint32
    ModTime time.Time
}

// DirEntry is one row of an `ls`. Name + type is enough to render; callers
// Stat() individually if they want sizes.
type DirEntry struct {
    Name string
    Type NodeType
}

// Path is a parsed, immutable path. Parse once at the API boundary so the
// resolver never touches raw strings.
//
//   "/a//b/./c" -> {absolute:true,  segments:["a","b","c"]}
//   "../x"      -> {absolute:false, segments:["..","x"]}   // ".." kept for the walk
type Path struct {
    absolute bool
    segments []string
}
```

### Interfaces

```go
// Node is the Composite component. Implemented by *File, *Directory, *Symlink.
// The resolver and Visitors depend only on this. The unexported setters seal
// the interface: only this package can implement Node, so no external type can
// inject a broken node into the tree.
type Node interface {
    Name() string
    Parent() *Directory
    Type() NodeType
    Stat() Stat
    setName(string)         // rename: O(1), touches one field
    setParent(*Directory)   // re-parent on move
}

// Storage is the bytes behind a File (Strategy). Implemented by memStorage
// (default), and could be diskStorage, chunkedStorage, s3Storage. The tree
// never looks inside. WriteAt past EOF MUST zero-fill the gap (sparse writes).
type Storage interface {
    ReadAt(p []byte, off int64) (n int, err error)
    WriteAt(p []byte, off int64) (n int, err error)
    Truncate(size int64) error
    Size() int64
}

// FileSystem is the public facade. Callers depend only on this interface, so a
// permission-checking decorator or a read-only mount is a drop-in wrapper.
type FileSystem interface {
    Mkdir(path string, recursive bool) error
    Create(path string) (*Handle, error)        // create+truncate, open O_RDWR
    Open(path string, flag Flag) (*Handle, error)
    Remove(path string, recursive bool) error
    Move(oldPath, newPath string) error          // rename / mv
    List(path string) ([]DirEntry, error)        // ls (sorted)
    Stat(path string) (Stat, error)
    Symlink(target, linkPath string) error
    ReadFile(path string) ([]byte, error)
    WriteFile(path string, data []byte) error
}

// Clock is the injectable time source for deterministic mtime in tests.
type Clock interface{ Now() time.Time }
```

### Concrete Nodes (embedding shares the common fields)

```go
// base holds the fields every node has. Embedding it into File/Directory/Symlink
// gives them Name/Parent/setName/setParent for free — idiomatic Go Composite.
type base struct {
    name   string
    parent *Directory // nil only for the root
    meta   Metadata
}

func (b *base) Name() string            { return b.name }
func (b *base) Parent() *Directory      { return b.parent }
func (b *base) setName(s string)        { b.name = s }
func (b *base) setParent(d *Directory)  { b.parent = d }

type File struct {
    base
    content Storage // the only file-specific state
}

func (f *File) Type() NodeType { return FileNode }
func (f *File) Stat() Stat {
    return Stat{f.name, FileNode, f.content.Size(), f.meta.Mode, f.meta.ModTime}
}

type Directory struct {
    base
    children map[string]Node // name -> child; the dentry table
}

func (d *Directory) Type() NodeType { return DirNode }
func (d *Directory) Stat() Stat {
    return Stat{d.name, DirNode, 0, d.meta.Mode, d.meta.ModTime}
}

type Symlink struct {
    base
    target string // path the link points at, resolved lazily
}

func (s *Symlink) Type() NodeType { return SymlinkNode }
func (s *Symlink) Stat() Stat {
    return Stat{s.name, SymlinkNode, int64(len(s.target)), s.meta.Mode, s.meta.ModTime}
}
```

Two design choices to call out before the diagram, because reviewers always probe
them:

1. **A node stores its own `name` and `parent`.** The name is *also* the key in
   the parent's children map — that is denormalisation. It buys O(1) "what is my
   path?" (walk parents up) for `pwd`, events, and error messages, and it makes
   rename **O(1)**: flip one `name` field. The rejected alternative — storing the
   full path string on each node — makes rename **O(subtree)** because every
   descendant's stored path must be rewritten.
2. **`File` owns a `Storage`, never a `[]byte`.** The tree cannot see bytes; it
   only knows a file has a size. That single indirection is what makes the
   in-memory → disk → remote swap a one-line constructor change.

---

## Entity and Communication Diagram

![Composite tree behind a Facade, with content behind a Strategy interface](assets/file-system/05-class-design.svg)

```mermaid
classDiagram
    %% ── Interfaces ─
    class FileSystem {
      <<interface>>
      +Mkdir(string, bool) error
      +Create(string) (Handle, error)
      +Open(string, Flag) (Handle, error)
      +Remove(string, bool) error
      +Move(string, string) error
      +List(string) ([]DirEntry, error)
      +Stat(string) (Stat, error)
      +Symlink(string, string) error
    }
    class Node {
      <<interface>>
      +Name() string
      +Parent() Directory
      +Type() NodeType
      +Stat() Stat
    }
    class Storage {
      <<interface>>
      +ReadAt([]byte, int64) (int, error)
      +WriteAt([]byte, int64) (int, error)
      +Truncate(int64) error
      +Size() int64
    }
    class Clock {
      <<interface>>
      +Now() time.Time
    }

    %% ── Concrete facade ─
    class fileSystem {
      -mu sync.RWMutex
      -root Directory
      -clock Clock
      -newStorage func() Storage
      +Mkdir(string, bool) error
      +Create(string) (Handle, error)
      +Move(string, string) error
      -resolve(Path, bool) (Node, error)
    }

    %% ── Composite nodes ─
    class base {
      -name string
      -parent Directory
      -meta Metadata
      +Name() string
      +Parent() Directory
    }
    class Directory {
      -children map~string~Node
      +Type() NodeType
      +Stat() Stat
    }
    class File {
      -content Storage
      +Type() NodeType
      +Stat() Stat
    }
    class Symlink {
      -target string
      +Type() NodeType
      +Stat() Stat
    }

    %% ── Storage + handle ─
    class memStorage {
      -mu sync.RWMutex
      -data []byte
      +ReadAt([]byte, int64) (int, error)
      +WriteAt([]byte, int64) (int, error)
      +Truncate(int64) error
      +Size() int64
    }
    class Handle {
      -file File
      -offset int64
      -flag Flag
      +Read([]byte) (int, error)
      +Write([]byte) (int, error)
      +Seek(int64, int) (int64, error)
      +Close() error
    }

    %% ── Realizations ─
    FileSystem <|.. fileSystem
    Node <|.. File
    Node <|.. Directory
    Node <|.. Symlink
    Storage <|.. memStorage

    %% ── Composition / aggregation / association ─
    fileSystem *-- "1" Directory : owns root
    fileSystem o-- "1" Clock : injected
    Directory *-- "*" Node : owns children
    File *-- "1" Storage : owns content
    Symlink ..> Node : resolves to
    File --|> base
    Directory --|> base
    Symlink --|> base
    Handle --> "1" File : cursor over
    Handle ..> fileSystem : locks via
```

Three layers read off the diagram: the **facade** (`fileSystem`), the **Composite
tree** (`Directory` *owns* its children; `File` *owns* its `Storage`), and the
**content strategy** (`memStorage` behind `Storage`). A `Handle` merely *points
at* a `File` — association, not ownership — which is the seam that lets many
handles share one file's bytes.

---

## Conceptual Foundation: Composite, and Why the Tree Is the Whole Game

![A directory contains nodes; some are files (leaves), some are directories (composites)](assets/file-system/01-composite-tree.svg)

A file system is the textbook **Composite**: a structure where a container and a
leaf expose the *same* interface, so client code recurses without asking "is this
a file or a folder?". Three properties make Composite the right tool here:

1. **Uniform interface.** `Stat`, "what is your name", "who is your parent" are
   answered identically by a 4 KB file and a directory of 10,000 entries. The
   resolver and every Visitor lean on this.
2. **Recursive containment.** A `Directory`'s children are `Node`s, and a child
   may itself be a `Directory`. The type is *self-referential*, which is exactly
   what lets `rm -rf` and `du` be one recursive function instead of a special case
   per depth.
3. **Single distinguished operation.** Only `*Directory` can *contain*. The
   resolver's one job at each step is "assert the current node is a directory,
   then index its map". Everything else is uniform.

Why not model a directory as `map[string][]byte` for files and a separate
`map[string]map[...]` for subdirectories? Because then *every* operation branches
on "is this a file or a directory", the nesting type becomes unwriteable (Go has
no infinitely-nested map type), and recursion is impossible. Composite collapses
all of that into one `Node` interface and one `children map[string]Node`.

### Path Resolution Is the Core Algorithm

Everything the facade does begins with **turn a path string into a node**.
`Create` resolves the parent directory; `Stat` resolves the target; `Move`
resolves both. Get resolution right — as a *total function* over every weird path
a shell can produce — and the rest of the file system is bookkeeping. Get it
wrong and `/a/../../b` escapes the root or a symlink loop hangs the process. The
two algorithm sections below are devoted to it.

---

## External Inputs: the Storage Boundary

A file's bytes are the file system's boundary with the outside world — RAM today,
a disk or an object store tomorrow. We model that boundary as the `Storage`
interface (above) and keep the tree on the near side of it. This is the file-system
analogue of a hardware adapter: production wraps the real backend, tests wrap an
in-memory fake.

| Backend | `Storage` implementation | Notes |
| --- | --- | --- |
| In-memory (default) | `memStorage` — a growable `[]byte` | Zero-fills sparse writes. The fake used in tests *is* the production default. |
| Local disk | `diskStorage` — wraps `*os.File` | `ReadAt`/`WriteAt`/`Truncate` map 1:1 to the syscalls. |
| Large / sparse files | `chunkedStorage` — `map[int64][]byte` of fixed blocks | Allocates only written blocks; reads of holes return zeros. |
| Remote object store | `s3Storage` — range GETs, multipart PUTs | Crosses into HLD; the LLD contract is what makes it a drop-in. |

The default backend, with the sparse-write rule the interface promises:

```go
// memStorage is a growable in-memory byte buffer. Its own RWMutex guards data
// so that file CONTENT I/O is independent of the tree's NAMESPACE lock — writing
// /a/big.bin does not block creating /b/small.txt. (See Concurrency Model.)
type memStorage struct {
    mu   sync.RWMutex
    data []byte
}

func NewMemStorage() *memStorage { return &memStorage{} }

func (m *memStorage) Size() int64 {
    m.mu.RLock()
    defer m.mu.RUnlock()
    return int64(len(m.data))
}

func (m *memStorage) ReadAt(p []byte, off int64) (int, error) {
    m.mu.RLock()
    defer m.mu.RUnlock()
    if off >= int64(len(m.data)) {
        return 0, io.EOF
    }
    n := copy(p, m.data[off:])
    if n < len(p) {
        return n, io.EOF
    }
    return n, nil
}

func (m *memStorage) WriteAt(p []byte, off int64) (int, error) {
    m.mu.Lock()
    defer m.mu.Unlock()
    end := off + int64(len(p))
    if end > int64(len(m.data)) {
        // grow and zero-fill the gap: a write at offset 100 into an empty file
        // yields a 100-byte hole of zeros, per the Storage contract (sparse).
        grown := make([]byte, end)
        copy(grown, m.data)
        m.data = grown
    }
    return copy(m.data[off:], p), nil
}

func (m *memStorage) Truncate(size int64) error {
    m.mu.Lock()
    defer m.mu.Unlock()
    if size <= int64(len(m.data)) {
        m.data = m.data[:size]
    } else {
        grown := make([]byte, size)
        copy(grown, m.data)
        m.data = grown
    }
    return nil
}
```

---

## Sub-Component Lifecycle: the File Handle (open file description)

![Two handles, two offsets, one inode's bytes — the read/write cursor is not on the file](assets/file-system/03-handle-vs-inode.svg)

The most error-prone modelling choice in a file system is *where the read/write
cursor lives*. Put `offset` on the `File` and two readers of the same file stomp
each other's position. The correct model — and what every real OS does — is an
**open file description**: a small object that points at the file's inode and
carries its *own* cursor and open flags.

```go
type Handle struct {
    fs     *fileSystem
    file   *File
    offset int64
    flag   Flag
    closed bool
}
```

This is the same "separate the view from the record" move as the LRU note's
entry/index split: the **`File` is the bytes** (the record); the **`Handle` is a
view** (offset + flags). Lifecycle:

```
Open(path, flag)
   │  resolve path -> *File (create if O_CREATE; truncate if O_TRUNC)
   ▼
[ OPEN ]  offset = 0   (or Size() if O_APPEND)
   │
   ├── Read(p)   ──▶  n = file.content.ReadAt(p, offset);  offset += n
   ├── Write(p)  ──▶  (O_APPEND? offset = Size());
   │                  n = file.content.WriteAt(p, offset); offset += n; touch mtime
   ├── Seek(d,w) ──▶  offset = base(w) + d   (Start/Current/End)
   ▼
Close()  ──▶  closed = true; further ops return ErrClosed
```

```go
func (h *Handle) Write(p []byte) (int, error) {
    if h.closed || h.flag&(O_WRONLY|O_RDWR) == 0 {
        return 0, ErrInvalidPath // wrong mode
    }
    if h.flag&O_APPEND != 0 {
        h.offset = h.file.content.Size() // append always lands at EOF
    }
    n, err := h.file.content.WriteAt(p, h.offset)
    h.offset += int64(n)
    h.fs.touch(h.file) // updates mtime under the tree lock
    return n, err
}

func (h *Handle) Read(p []byte) (int, error) {
    if h.closed || h.flag&(O_RDONLY|O_RDWR) == 0 {
        return 0, ErrInvalidPath
    }
    n, err := h.file.content.ReadAt(p, h.offset)
    h.offset += int64(n)
    return n, err
}

func (h *Handle) Seek(offset int64, whence int) (int64, error) {
    switch whence {
    case io.SeekStart:
        h.offset = offset
    case io.SeekCurrent:
        h.offset += offset
    case io.SeekEnd:
        h.offset = h.file.content.Size() + offset
    }
    return h.offset, nil
}
```

Note the locking split that falls out of this design: `Read`/`Write` touch
`file.content`, which has *its own* lock (`memStorage.mu`). They take the tree
lock only to bump `mtime`. So large file I/O does not serialise against directory
operations — the single most important concurrency win, and it comes for free
from putting bytes behind `Storage`.

---

## Why Not a Simple/Naive Approach?

![Slice children make every path segment an O(n) scan; the map makes it O(1)](assets/file-system/04-why-not-naive.svg)

Three naive choices each die on one hot operation.

### Naive 1: children as a slice `[]Node`

```
resolve /usr/local/bin/go   (4 segments)
  at /usr        : scan usr's   children for "local"  -> O(c1)
  at /usr/local  : scan local's children for "bin"    -> O(c2)
  ...
```

Every path segment becomes a linear scan of that directory's children. A path of
depth *d* through directories of width *w* costs **O(d·w)**. Resolution is the
hottest operation in the whole system — it precedes *every* call — so this is the
worst possible place for a scan. A `map[string]Node` makes each segment **O(1)**;
total resolution is **O(d)**, the unavoidable minimum (you must visit each
component). We keep an ordered view only for `ls`, computed on read.

### Naive 2: store the full path string on each node

```
node{ path: "/a/b/c.txt", ... }
rename /a  ->  /z
  must rewrite "/a/..." to "/z/..." on EVERY descendant   -> O(subtree)
```

Denormalising the *whole path* onto each node makes rename catastrophic: moving a
directory near the root rewrites millions of strings. Storing only `name +
parent` makes rename **O(1)** (flip one `name`, repoint one `parent`); the full
path is reconstructed on demand by walking parents up — O(depth), and only when
someone actually asks.

### Naive 3: one global mutex around every operation, content included

```
goroutine A: write 1 GB to /logs/huge.bin   (holds the lock for the whole write)
goroutine B: ls /etc                          (blocks behind A for seconds)
```

A single lock that covers *both* the tree shape *and* file bytes means a slow
content write freezes unrelated metadata reads. The fix is to **separate the
namespace lock from content locks**: the tree's `RWMutex` guards shape (create,
move, delete, lookup); each file's `Storage` guards its own bytes. Now A's write
and B's `ls` never contend.

### Chosen

`map[string]Node` children (O(1) per segment), `name + parent` per node (O(1)
rename), and a **two-tier lock** — one `RWMutex` for the namespace, one lock per
file's content. Path resolution is O(depth), rename is O(1), and content I/O runs
concurrently with metadata operations.

---

## Chosen Algorithm — Path Resolution, Visualised

![Resolving /usr/../etc/./hosts: the cursor advances, '..' pops to the parent](assets/file-system/02-path-resolution-walk.svg)

Resolution walks the tree one segment at a time from a start node (root for
absolute paths, `cwd` for relative). The parser has already dropped `""` (from
`//`, leading/trailing `/`) and `.`, but **keeps `..`** because `..` is *positional*
— it depends on where the walk currently is.

```
tree:           /
                ├── usr/
                └── etc/
                    └── hosts   (file)

resolve "/usr/../etc/./hosts"
parser -> absolute, segments = ["usr", "..", "etc", "hosts"]   ('.' dropped)

cursor                 segment     action
──────                 ───────     ──────
/                      "usr"       descend  -> /usr
/usr                   ".."        pop      -> /        (cur = cur.parent)
/                      "etc"       descend  -> /etc
/etc                   "hosts"     descend  -> /etc/hosts   (final)
                                   ── return /etc/hosts ──
```

### The cases the walk must get right

**Case A — `..` at the root stays at root.** `resolve("/..")` and
`resolve("/../../x")` must not crash or escape. Guard: if `cur.Parent() == nil`,
`..` is a no-op. This is why the root's `parent` is `nil`, not itself.

```
/        ".."   ->  parent is nil  ->  stay at /     (no escape above root)
```

**Case B — descending into a non-directory is an error.** `resolve("/etc/hosts/x")`
where `hosts` is a file:

```
/etc/hosts   "x"   ->  cur is a *File, not *Directory  ->  ErrNotDir
```

**Case C — a missing component.** `resolve("/etc/nope")`:

```
/etc   "nope"   ->  children["nope"] absent  ->  ErrNotFound
```

**Case D — a symlink in the middle of the path** is expanded *before* continuing.
`/link/file` where `link -> /real/dir`:

```
/link    is a *Symlink (target "/real/dir")   not final  -> expand
         resolve "/real/dir" (++hops)          -> /real/dir
         cur = /real/dir
/real/dir "file"  -> descend -> /real/dir/file
```

**Case E — symlink loop.** `a -> b`, `b -> a`. Each expansion increments a hop
counter shared across the whole resolution; crossing `maxSymlinkHops` returns
`ErrTooManyLinks`. This is what makes resolution **total** — it always terminates.

```
a -> b -> a -> b -> ...   hops: 1,2,3,...,41  ->  ErrTooManyLinks
```

**Case F — the final component and `followFinal`.** `Stat` of a symlink should
describe the *link* (`lstat`); `Open` should follow it (`stat`). One boolean,
`followFinal`, decides whether the last segment's symlink is expanded.

---

## Chosen Algorithm — Path Resolution, Code

Parsing is deliberately separate from walking — parse once at the API boundary,
walk against the tree.

```go
func ParsePath(s string) (Path, error) {
    if s == "" {
        return Path{}, ErrInvalidPath
    }
    p := Path{absolute: strings.HasPrefix(s, "/")}
    for _, seg := range strings.Split(s, "/") {
        switch seg {
        case "", ".":
            // "" comes from "//", leading/trailing "/"; "." is the current dir.
            // Both are no-ops for navigation, so drop them now.
        default:
            p.segments = append(p.segments, seg) // keep "..", resolve while walking
        }
    }
    return p, nil
}
```

The walk. `hops` is passed by pointer so the budget is shared across recursive
symlink expansions — a loop that bounces through ten links still shares one
counter.

```go
// resolve turns a parsed path into a node. followFinal decides whether a
// trailing symlink is dereferenced (Open: true / stat) or returned as-is
// (Symlink/lstat: false). Caller already holds fs.mu.
func (fs *fileSystem) resolve(p Path, followFinal bool) (Node, error) {
    start := Node(fs.root)
    // (relative paths would start from the handle's cwd instead of root)
    hops := 0
    return fs.walk(start, p.segments, followFinal, &hops)
}

func (fs *fileSystem) walk(start Node, segs []string, followFinal bool, hops *int) (Node, error) {
    cur := start
    for i, seg := range segs {
        if seg == ".." {
            if parent := cur.Parent(); parent != nil {
                cur = parent // Case A: nil parent (root) makes ".." a no-op
            }
            continue
        }

        dir, ok := cur.(*Directory) // Case B: only directories can be descended
        if !ok {
            return nil, ErrNotDir
        }
        next, ok := dir.children[seg] // Case C: O(1) lookup, absent -> not found
        if !ok {
            return nil, ErrNotFound
        }

        isFinal := i == len(segs)-1
        if link, ok := next.(*Symlink); ok && (!isFinal || followFinal) {
            *hops++ // Case E: shared budget makes resolution terminate
            if *hops > maxSymlinkHops {
                return nil, ErrTooManyLinks
            }
            tp, err := ParsePath(link.target)
            if err != nil {
                return nil, err
            }
            origin := Node(dir) // relative target: resolve from the link's directory
            if tp.absolute {
                origin = fs.root
            }
            if next, err = fs.walk(origin, tp.segments, true, hops); err != nil {
                return nil, err // Case D: expand the link, then continue
            }
        }
        cur = next
    }
    return cur, nil
}
```

`resolveParent` is the helper every *mutating* op uses: it resolves all but the
last segment (which may not exist yet) and returns the parent directory plus the
final name.

```go
func (fs *fileSystem) resolveParent(p Path) (*Directory, string, error) {
    if len(p.segments) == 0 {
        return nil, "", ErrInvalidPath // refers to root; root has no parent to mutate
    }
    name := p.segments[len(p.segments)-1]
    if name == "." || name == ".." {
        return nil, "", ErrInvalidName
    }
    parent, err := fs.walk(fs.root, p.segments[:len(p.segments)-1], true, new(int))
    if err != nil {
        return nil, "", err
    }
    dir, ok := parent.(*Directory)
    if !ok {
        return nil, "", ErrNotDir
    }
    return dir, name, nil
}
```

### Create and Mkdir

```go
func (fs *fileSystem) Create(path string) (*Handle, error) {
    p, err := ParsePath(path)
    if err != nil {
        return nil, err
    }
    fs.mu.Lock()
    defer fs.mu.Unlock()

    dir, name, err := fs.resolveParent(p)
    if err != nil {
        return nil, err
    }
    if existing, ok := dir.children[name]; ok {
        f, ok := existing.(*File) // Create on an existing dir is an error
        if !ok {
            return nil, ErrIsDir
        }
        _ = f.content.Truncate(0) // Create truncates an existing file
        return &Handle{fs: fs, file: f, flag: O_RDWR}, nil
    }
    f := &File{
        base:    base{name: name, parent: dir, meta: Metadata{Mode: 0o644, ModTime: fs.clock.Now()}},
        content: fs.newStorage(), // DIP: injected factory, not new(memStorage)
    }
    dir.children[name] = f
    dir.meta.ModTime = fs.clock.Now()
    return &Handle{fs: fs, file: f, flag: O_RDWR}, nil
}

// Mkdir with recursive==true is `mkdir -p`: create every missing ancestor.
func (fs *fileSystem) Mkdir(path string, recursive bool) error {
    p, err := ParsePath(path)
    if err != nil {
        return err
    }
    fs.mu.Lock()
    defer fs.mu.Unlock()

    if recursive {
        cur := fs.root
        for _, seg := range p.segments {
            if seg == ".." {
                if cur.parent != nil {
                    cur = cur.parent
                }
                continue
            }
            child, ok := cur.children[seg]
            if !ok {
                nd := &Directory{
                    base:     base{name: seg, parent: cur, meta: Metadata{Mode: 0o755, ModTime: fs.clock.Now()}},
                    children: map[string]Node{},
                }
                cur.children[seg] = nd
                cur = nd
                continue
            }
            d, ok := child.(*Directory)
            if !ok {
                return ErrNotDir // a path component exists but is a file
            }
            cur = d
        }
        return nil
    }

    dir, name, err := fs.resolveParent(p)
    if err != nil {
        return err // non-recursive mkdir requires the parent to already exist
    }
    if _, ok := dir.children[name]; ok {
        return ErrExists
    }
    dir.children[name] = &Directory{
        base:     base{name: name, parent: dir, meta: Metadata{Mode: 0o755, ModTime: fs.clock.Now()}},
        children: map[string]Node{},
    }
    return nil
}
```

### Move — the cycle check (the locking story comes next)

Under the single namespace lock, `Move` is logically simple: resolve the source,
resolve the destination's parent, **reject moving a directory into its own
subtree**, then re-point three fields.

```go
func (fs *fileSystem) Move(oldPath, newPath string) error {
    op, err := ParsePath(oldPath)
    if err != nil {
        return err
    }
    np, err := ParsePath(newPath)
    if err != nil {
        return err
    }

    fs.mu.Lock()
    defer fs.mu.Unlock()

    src, err := fs.resolve(op, false) // do not follow a trailing symlink; move the link itself
    if err != nil {
        return err
    }
    srcParent := src.Parent()
    if srcParent == nil {
        return ErrInvalidMove // cannot move the root
    }
    dstDir, newName, err := fs.resolveParent(np)
    if err != nil {
        return err
    }

    // Cycle check: moving a directory into itself or a descendant would detach a
    // ring from the tree (mv /a /a/b/c). Walk dstDir's ancestors; src must not be
    // among them, and dstDir must not be src.
    if src.Type() == DirNode {
        for d := dstDir; d != nil; d = d.parent {
            if d == src {
                return ErrInvalidMove
            }
        }
    }

    if victim, ok := dstDir.children[newName]; ok {
        // POSIX rename overwrite rules: file->file ok; dir target must be empty.
        if d, ok := victim.(*Directory); ok && len(d.children) > 0 {
            return ErrNotEmpty
        }
    }

    delete(srcParent.children, src.Name()) // detach from old parent
    src.setName(newName)                    // O(1) rename — one field
    src.setParent(dstDir)                    // O(1) re-parent — one field
    dstDir.children[newName] = src           // attach to new parent
    return nil
}
```

### Remove — recursive, post-order

```go
func (fs *fileSystem) Remove(path string, recursive bool) error {
    p, err := ParsePath(path)
    if err != nil {
        return err
    }
    fs.mu.Lock()
    defer fs.mu.Unlock()

    dir, name, err := fs.resolveParent(p)
    if err != nil {
        return err
    }
    target, ok := dir.children[name]
    if !ok {
        return ErrNotFound
    }
    if d, ok := target.(*Directory); ok && len(d.children) > 0 && !recursive {
        return ErrNotEmpty // rmdir on a non-empty dir without -r
    }
    // Deleting the map edge detaches the whole subtree; Go's GC reclaims it.
    // No manual post-order walk is needed for memory — but a Visitor is used
    // if we must fire a Deleted event per descendant (see Notification Flow).
    delete(dir.children, name)
    dir.meta.ModTime = fs.clock.Now()
    return nil
}
```

A subtle, teachable point: in a GC language, recursive delete needs **no
post-order traversal for reclamation** — unlinking the subtree root makes the
whole subtree unreachable. You only walk it if you must *observe* each node
(emit events, decrement hard-link refcounts, flush a disk backend). That is the
Visitor's job, not the core's.

### Tree-wide queries via a Visitor

`search`, `du`, and "find by mtime" are all the same traversal with a different
action — the Iterator/Visitor pattern keeps them out of `Node`:

```go
type Visitor interface {
    Visit(path string, n Node) error
}

func (fs *fileSystem) Walk(root string, v Visitor) error {
    p, err := ParsePath(root)
    if err != nil {
        return err
    }
    fs.mu.RLock()
    defer fs.mu.RUnlock()
    start, err := fs.resolve(p, true)
    if err != nil {
        return err
    }
    return fs.walkRec(root, start, v)
}

func (fs *fileSystem) walkRec(path string, n Node, v Visitor) error {
    if err := v.Visit(path, n); err != nil {
        return err
    }
    if d, ok := n.(*Directory); ok {
        for _, name := range sortedKeys(d.children) { // deterministic order
            if err := fs.walkRec(path+"/"+name, d.children[name], v); err != nil {
                return err
            }
        }
    }
    return nil
}
```

`du` is then a Visitor that sums `Stat().Size`; `search` is a Visitor that
collects paths whose name matches a glob. Adding "find files modified today" is a
new Visitor and **zero** changes to the tree — the OCP test.

---

## Concurrency Model

![Tree lock guards shape; per-file locks guard bytes; lock-coupling lets subtrees proceed in parallel](assets/file-system/07-lock-granularity.svg)

The file system has two independent kinds of mutable state, and the central
concurrency decision is to lock them **separately**:

1. **The namespace** — the *shape* of the tree: which nodes exist, their names,
   their parents, the children maps. Guarded by `fileSystem.mu` (a `sync.RWMutex`).
2. **File content** — the *bytes* inside each file. Guarded by that file's own
   `Storage` lock (`memStorage.mu`).

```
            ┌──────────────────────── callers (N goroutines) ─────────────────────┐
            │   Create  Mkdir  Move  Remove  List  Stat        Read  Write         │
            └───────────────┬──────────────────────────────────┬───────────────────┘
                            │ namespace ops                     │ content ops
                            ▼                                   ▼
            ┌───────────────────────────────┐   ┌───────────────────────────────────┐
            │ fileSystem.mu (RWMutex)       │   │ per-file memStorage.mu (RWMutex)  │
            │  RLock: resolve, List, Stat   │   │  RLock: ReadAt                    │
            │  Lock:  Create/Mkdir/Move/Rm  │   │  Lock:  WriteAt, Truncate         │
            └───────────────────────────────┘   └───────────────────────────────────┘
```

The ownership invariant: **the tree's shape is mutated only by a goroutine holding
`fs.mu` for writing; a file's bytes are mutated only by a goroutine holding that
file's `content` lock.** A `Write` takes the *content* lock for the bytes and the
*namespace* lock only briefly to bump `mtime` — so a one-second write of a huge
file never blocks `ls` of another directory.

This is the defensible **default**: a single `RWMutex` over the namespace is
trivially correct (no deadlocks, readers parallel), and content is already
independent. Ship this unless told the namespace itself is the bottleneck.

### When the namespace lock is the bottleneck: per-node locking

A single namespace lock serialises *every* tree mutation — `Create /a/x` blocks
`Create /b/y` even though they touch disjoint subtrees. The scale step is a
`sync.RWMutex` **per directory**, with **hand-over-hand (lock coupling)** during
the walk:

```
RLock(root)
for each segment:
    child = cur.children[seg]
    RLock(child)
    RUnlock(cur)        // release the parent only AFTER the child is held
    cur = child
```

Coupling lets two resolutions through disjoint subtrees run fully in parallel:
they never hold a common lock except briefly at shared ancestors. Reads scale
with tree width.

### The hazard this introduces: the `move` two-lock deadlock

![Two moves grabbing parents in opposite orders deadlock; a global lock order breaks the cycle](assets/file-system/06-move-deadlock.svg)

`move` is the one operation that must hold **two** directory locks at once — the
source parent (to detach) and the destination parent (to attach). The instant two
`move`s run concurrently in opposite directions, you have a classic
lock-ordering deadlock:

```
goroutine 1: move /a/x -> /b      locks A, then waits for B
goroutine 2: move /b/y -> /a      locks B, then waits for A
                                  ── cycle: A→B and B→A — DEADLOCK ──
```

The fix is a **global lock order**: never acquire two node locks except in a
fixed total order. Give every node a monotonic id at creation and always lock the
lower id first.

```go
func lockTwo(a, b *Directory) {
    if a == b {
        a.mu.Lock() // same directory: rename within it — one lock only
        return
    }
    if a.id < b.id { // global order by creation id breaks every cycle
        a.mu.Lock()
        b.mu.Lock()
    } else {
        b.mu.Lock()
        a.mu.Lock()
    }
}
```

With a total order, no cycle can form: every goroutine that wants both A and B
grabs `min(A,B)` first, so one of them always proceeds. This is the same
discipline as ordered lock acquisition in a bank-transfer problem — and it is the
single most important concurrency point in the whole design.

### The honest staff-level answer: serialise rename with one lock

Lock coupling and `rename` interact badly: while you walk hand-over-hand toward a
node, a concurrent `rename` can **detach the very node you are about to lock**,
or move it to a different parent, invalidating the path you resolved. Getting the
ordering provably correct across an arbitrarily-restructuring tree is genuinely
hard. **Linux doesn't even try**: cross-directory `rename` takes a single
per-filesystem mutex (`s_vfs_rename_mutex`), serialising *all* such renames, and
also locks the two directories in inode-number order. The reusable lesson: when
fine-grained ordering against a mutating tree becomes intractable, **a single
coarse lock on the rare, dangerous operation** (rename is rare; lookups are hot)
is the correct, shippable engineering answer — not a cleverer ordering scheme.

| Concurrency strategy | Read scaling | Write scaling | Deadlock risk | When to use |
| --- | --- | --- | --- | --- |
| Single namespace `RWMutex` + per-file content lock | Parallel reads | Serial namespace writes | None | **Default.** Correct, simple, content I/O already parallel. |
| Per-directory locks + lock coupling | Scales with width | Scales for disjoint subtrees | High — needs global order *and* a rename lock | Read-heavy, wide trees, measured namespace contention. |
| Per-directory locks, no ordering | — | — | **Guaranteed eventual deadlock** | Never. The trap candidates fall into. |

---

## Notification / Output Flow: Watch (the inotify analogue)

Mutations emit typed events to subscribers — the Observer pattern, the file-system
analogue of `inotify`. The tree does not know who is watching.

```go
type EventType uint8

const (
    Created EventType = iota
    Modified
    Removed
    Moved
)

type FileEvent struct {
    Type EventType
    Path string
    To   string // populated for Moved
}

// Watch returns a channel of events under a path subtree. Events are sent on a
// buffered channel; on overflow the oldest is dropped and an Overflow event is
// queued — never block a namespace mutation on a slow watcher.
func (fs *fileSystem) Watch(path string) (<-chan FileEvent, func(), error)
```

The protocol mirrors the LRU note's eviction-listener rule: **capture the event
under the lock, deliver it after `Unlock`.** A `Create` records
`FileEvent{Created, "/a/b"}` into a local while holding `fs.mu`, releases the
lock, then performs a non-blocking send to each watcher. A slow or dead watcher
can never stall the tree, and a watcher that re-enters the file system (e.g. to
`Stat` the new file) cannot deadlock because the lock is already released.

---

## Key Design Decisions and Rejected Alternatives

### Decision: Composite with a sealed `Node` interface

**Chosen:** `File`, `Directory`, `Symlink` embed a shared `base` and satisfy a
`Node` interface that carries unexported setters, so only this package can
implement it.

**Rejected: a single struct with a `NodeType` tag and all fields present.** A
`File` would carry a nil `children` map and a `Directory` a nil `Storage` — fields
that must never be touched for the wrong type, enforced only by discipline. The
interface makes "a file cannot have children" a *type* guarantee, and the type
assertion in `resolve` turns a misuse into a loud `ErrNotDir`.

**Rejected: an open (exported-method) `Node` interface.** Anyone could implement
`Node` and inject a node whose `Parent()` lies or whose `setName` corrupts the
tree. Unexported methods seal the interface to this package.

### Decision: name + parent per node, never a stored full path

**Chosen:** Each node stores its own `name` and a `parent` pointer.

**Rejected: store the absolute path string on each node.** Rename of a
near-root directory becomes O(subtree) — rewrite every descendant's string.
Name + parent makes rename O(1) and reconstructs the full path on demand
(O(depth)) only when asked.

**Rejected: store only the parent, compute name by scanning the parent's map.**
"What is my name?" becomes O(siblings). Denormalising the name costs one field
and one write on rename — cheap insurance.

### Decision: file bytes behind a `Storage` interface

**Chosen:** `File.content` is a `Storage`; the tree never sees a `[]byte`.

**Rejected: `File.data []byte`.** Welds the file system to in-memory storage.
Disk, chunked, sparse, and remote backends would each require changing `File`.
The interface makes them drop-in (OCP) and makes content I/O independently
lockable.

### Decision: separate namespace lock from content locks

**Chosen:** One `RWMutex` for tree shape; each file's `Storage` guards its own
bytes.

**Rejected: one global mutex over everything.** A multi-second write to one file
freezes metadata reads of unrelated files. Splitting the locks lets `Write
/logs/huge.bin` and `ls /etc` run concurrently — the highest-value concurrency
decision, and it costs nothing because `Storage` already owns its bytes.

### Decision: single namespace `RWMutex` as default, per-node coupling as the documented upgrade

**Chosen:** Ship the single namespace lock. Document per-directory locking +
lock-coupling + a global lock order (and a serialised rename) as the scale path.

**Rejected: per-node locks from day one.** Premature: it introduces the `move`
deadlock and the rename-vs-coupling race for a contention problem most file
systems never hit. Add it when the namespace lock is *measured* to be the
bottleneck, not before.

### Decision: open file description (`Handle`) holds the cursor

**Chosen:** `offset` and `flag` live on `Handle`; the `File` holds only bytes.

**Rejected: `offset` on `File`.** Two readers of the same file would share and
corrupt one cursor. The handle/inode split is exactly how real kernels model
open files and is what makes concurrent readers independent.

### Decision (extension): inode/dentry split for hard links

**Chosen for the hard-link extension:** introduce an explicit `Inode` (id, type,
content/children, **link count**) referenced by `Dentry` `(name → inode)` pairs.
A hard link is a second dentry pointing at the same inode; `Remove` decrements the
count and frees the inode only at zero.

**Rejected: hard links in the name+parent model.** A node with a single `name`
and single `parent` *cannot* have two names — the core model structurally forbids
hard links. They require lifting that assumption, which is why they are an
extension, not core. Directories still may not be hard-linked (it would create
cycles and break `..`), exactly as POSIX mandates.

---

## Edge Cases the Interviewer Will Probe

| Scenario | Handling |
| --- | --- |
| `mv /a /a/b/c` (move a dir into its own subtree) | Cycle check walks `dstDir`'s ancestors; if `src` is among them, return `ErrInvalidMove`. Without this the subtree becomes a detached ring — the classic file-system corruption bug. |
| `..` past the root (`/../../x`) | `cur.Parent() == nil` makes `..` a no-op at root. Resolution stays inside the tree; never panics, never escapes. |
| Two goroutines `Create` the same path concurrently | Serialised by `fs.mu`. The first inserts; the second finds the name present. With "create-exclusive" semantics the second gets `ErrExists`; with `Create` (truncate) it truncates. Defined either way. |
| `rm` a non-empty directory without `recursive` | `len(children) > 0 && !recursive` → `ErrNotEmpty`, matching `rmdir`. |
| Symlink loop `a→b→a` | Shared hop counter crosses `maxSymlinkHops` → `ErrTooManyLinks`. Resolution is total — it always terminates. |
| `Write` at an offset past EOF | `Storage.WriteAt` zero-fills the gap (sparse file). The contract is part of the interface, so every backend behaves identically. |
| Reading a file opened `O_WRONLY` (or vice versa) | `Handle` checks `flag` and returns an error before touching content. Mode is enforced at the handle, not the inode. |
| Delete a file that still has open handles | The dentry is removed so the name resolves to nothing, but each `Handle` holds a `*File` pointer, so its bytes survive until the last handle closes — Unix "unlink while open" semantics, free from GC + the handle reference. |
| Rename onto an existing target | File→file overwrites; dir target must be empty (`ErrNotEmpty`) — POSIX `rename` rules. |
| Path with `//`, trailing `/`, or `.` segments | The parser drops `""` and `.` up front, so `"/a//b/."` resolves identically to `"/a/b"`. |
| Case sensitivity / name validation | Map key is the raw (or normalised) name; `Create`/`Mkdir` reject `""`, `.`, `..`, and `/`-containing names with `ErrInvalidName`. |
| Concurrent `Move` of two subtrees (per-node locking) | Resolved by the global lock order in `lockTwo` (lower id first); cross-directory rename additionally serialised by one rename mutex. No cycle can form. |
| Hard-link count reaches zero (extension) | `Remove` decrements the inode's link count; the inode (and its `Storage`) is freed only when the count hits zero *and* no handles remain. |

---

## Extension Points

| Extension | What changes |
| --- | --- |
| **Permissions / ACLs** | A `permFS` decorator implementing `FileSystem`: checks `uid/gid` against `Metadata.Mode` before delegating. Zero changes to the tree. |
| **Hard links** | Introduce `Inode` + `Dentry` with a link count (see the design decision). `Remove` decrements; free at zero. Files only — never directories. |
| **Mount points** | A `mountTable map[*Directory]FileSystem`; the resolver, on hitting a mount root, hands the rest of the path to the mounted `FileSystem`. The Composite makes the graft seamless. |
| **Disk / remote backend** | New `Storage` implementation (`diskStorage` over `*os.File`, `s3Storage` over range requests). One constructor swap; `File` and the tree untouched. |
| **Quotas** | A `Visitor` that sums subtree size, plus a check in `Create`/`Write`. The accounting is a decorator; the tree is untouched. |
| **Snapshots / copy-on-write** | Make `Directory.children` and `File.content` copy-on-write; a snapshot is a frozen root pointer. Reads share structure; the first write to a node clones it. |
| **Journaling / undo** | Wrap mutations as `Command` objects (`CreateCmd`, `MoveCmd`) with `Do`/`Undo`; append to a log before applying. Enables replay and transactional rollback. |
| **Watch / inotify** | Already sketched — the Observer `Watch(path)` channel. New subscribers need no tree change. |
| **Sorted `ls` at O(1)** | Swap a directory's `map[string]Node` for an order-statistics structure (e.g. a B-tree) if `ls` of huge directories must be sorted without an O(n log n) sort on every call. |

Every row is a **strict addition** — a new `Storage`, a new `Visitor`, a new
decorator, or a new node type. No existing type is modified. That is the OCP test,
and the design passes it.

---

## Staff-Level Summary

![The inode/dentry split: two names, one inode, refcount = 2 — what hard links require](assets/file-system/08-inode-dentry-hardlink.svg)

```
   ┌──────────────────────────────────────────────────────────────────────┐
   │ Facade:       FileSystem interface          (path-in, node-out)       │
   │   decorators: permFS · readOnlyFS · metricsFS                         │
   ├──────────────────────────────────────────────────────────────────────┤
   │ Resolver:     ParsePath → walk (.,..,symlink hops)   total function   │
   ├──────────────────────────────────────────────────────────────────────┤
   │ Tree:         Directory ─owns→ {Node}        (Composite)              │
   │                 File · Directory · Symlink                            │
   │               guarded by fs.mu (namespace RWMutex)                    │
   ├──────────────────────────────────────────────────────────────────────┤
   │ Content:      File ─owns→ Storage            (Strategy)               │
   │                 memStorage · diskStorage · s3Storage                  │
   │               each guarded by its OWN lock (content ≠ namespace)      │
   ├──────────────────────────────────────────────────────────────────────┤
   │ Views:        Handle ─points→ File  (offset+flags, the open file)     │
   │               Watcher ←events  (Observer) · Visitor (du/search/walk)  │
   └──────────────────────────────────────────────────────────────────────┘

   Lock order for two-node ops (move): always lower inode id first.
   Cross-directory rename serialised by one mutex (the Linux discipline).
```

### Invariants the interviewer will check

1. **The tree is a tree.** Following `parent` pointers from any node terminates at
   the root; the directory graph has no cycles. `Move`'s ancestor check is what
   preserves this — a directory can never be moved inside itself.
2. **Dentry ↔ node agreement.** For every directory `d` and name `n` in
   `d.children`, the child's `parent == d` and `name == n`. Create, Move, and
   Remove are the only writers, and each maintains it.
3. **Resolution is total.** `resolve` returns on every input — a node, or a typed
   error — and always terminates, because `..` cannot escape root and symlink hops
   are bounded by `maxSymlinkHops`.
4. **Namespace vs content lock separation.** Tree shape is mutated only under
   `fs.mu`; a file's bytes only under that file's `Storage` lock. The two never
   block each other, so content I/O runs concurrently with metadata ops.
5. **Two-node ops are deadlock-free.** Any operation needing two node locks
   acquires them in a global order (lower id first); cross-directory rename is
   additionally serialised. No lock cycle can form.
6. **The cursor is on the handle.** A `File`'s bytes have no position; every
   `Handle` owns its `offset`, so concurrent readers and an unlink-while-open
   reader all see correct, independent behaviour.

The one-line signal a staff interviewer wants to hear: **"It's a Composite tree
behind a path resolver that's a total function; the namespace lock and the
per-file content locks are separate so big writes don't block `ls`; and the only
two-lock operation — `move` — is made deadlock-free by a global lock order, the
same way Linux serialises rename."** If you can say that and defend the `move`
cycle check and the lock order, the rest is bookkeeping.
