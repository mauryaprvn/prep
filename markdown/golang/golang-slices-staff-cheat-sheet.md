# Go Slices Staff-Level Cheat Sheet

> Interview thesis: a slice is a small descriptor copied by value, while its backing array is shared by reference. Most slice bugs come from forgetting which one changed.

## 60-Second Answer

A Go slice is not an array. It is a descriptor with:

- a pointer to the first visible element,
- a length, which is the visible range,
- a capacity, which is the appendable range before allocation is required.

Passing a slice to a function copies the descriptor. Mutating elements changes the shared backing array. Reslicing or appending changes only the local descriptor unless the new slice is returned or stored somewhere visible.

![Go slice header and backing array aliasing](assets/golang-slices-staff-cheat-sheet/slice-header-and-aliasing.svg)

## Core Operations

| Operation | Meaning | Staff-level edge |
| --- | --- | --- |
| `var s []T` | Nil slice, `len=0`, `cap=0`. | Usually fine for append/range; may encode differently than empty in APIs. |
| `s := []T{}` | Empty non-nil slice. | Use when the API contract requires empty, not null. |
| `make([]T, n)` | Length and capacity are `n`; elements are zeroed. | Writes by index are valid for `0 <= i < n`. |
| `make([]T, 0, n)` | Length `0`, capacity `n`. | Good builder pattern when final size is known or bounded. |
| `s[a:b]` | New descriptor over the same array. | Capacity starts at `a` and usually extends to the original capacity. |
| `s[a:b:c]` | Full slice expression. | Sets capacity to `c-a`; use `s[:len(s):len(s)]` to cap-clamp before append. |
| `append(s, x)` | Returns a new descriptor. | Always assign the result. Allocation is conditional. |
| `copy(dst, src)` | Copies `min(len(dst), len(src))` elements. | Safe with overlapping slices; returns the count copied. |
| `clear(s)` | Zeros every visible element. | Essential when removed pointer elements should stop retaining objects. |
| `slices.Clone(s)` | Copies visible elements. | Use to break ownership and to release a large hidden backing array. |
| `slices.Clip(s)` | Equivalent to reducing capacity to length. | Limits future append aliasing; it does not copy or shrink the actual array. |

## Append Aliasing

The spec-level rule is simple:

- If the existing capacity is enough, `append` reuses the backing array.
- If capacity is not enough, `append` allocates a new backing array and copies existing elements.
- The exact growth size is a runtime implementation detail; do not build logic around it.

```go
base := []int{10, 20, 30, 40}

a := base[:2]       // len=2, cap=4
b := append(a, 99)  // reuses base's backing array

fmt.Println(b)    // [10 20 99]
fmt.Println(base) // [10 20 99 40]
```

Cap-clamp when a subslice must not overwrite the caller's backing array:

```go
base := []int{10, 20, 30, 40}

a := base[:2:2]     // len=2, cap=2
b := append(a, 99)  // forced allocation

fmt.Println(b)    // [10 20 99]
fmt.Println(base) // [10 20 30 40]
```

Use a real clone when you need ownership, not just append isolation:

```go
owned := slices.Clone(input)
```

## Function Semantics

This is the common interview trap:

```go
func addWrong(xs []int) {
    xs = append(xs, 7)
}

func addRight(xs []int) []int {
    return append(xs, 7)
}
```

`addWrong` may mutate the backing array, but the caller's slice header still has the old length. If the function changes length or capacity, return the new slice. Use `*[]T` only when the API truly needs in-place header mutation; returning `[]T` is usually clearer.

Element mutation is different:

```go
func normalize(xs []int) {
    for i := range xs {
        if xs[i] < 0 {
            xs[i] = 0
        }
    }
}
```

Here the descriptor copy is fine because every write targets the shared backing array inside the original visible length.

## Nil Versus Empty

For most slice algorithms, nil and empty behave the same:

```go
var a []int
b := []int{}

fmt.Println(len(a), cap(a)) // 0 0
fmt.Println(len(b), cap(b)) // 0 0

a = append(a, 1) // ok
b = append(b, 1) // ok
```

They differ when identity or wire format matters:

| Question | Nil slice | Empty slice |
| --- | --- | --- |
| `s == nil` | `true` | `false` |
| `reflect.DeepEqual(nilSlice, emptySlice)` | `false` | `false` |
| Legacy `encoding/json` output | `null` | `[]` |
| Best use | Unknown, absent, no allocation needed | Contract says "present but empty" |

Interview answer: nil is the natural zero value and is usually preferred internally. At API boundaries, choose based on the contract and keep it consistent.

## Deletion Patterns

Ordered delete:

```go
func deleteOrdered[T any](s []T, i int) []T {
    copy(s[i:], s[i+1:])

    var zero T
    s[len(s)-1] = zero // avoid retaining pointers in the removed tail

    return s[:len(s)-1]
}
```

Unordered delete when element order does not matter:

```go
func deleteUnordered[T any](s []T, i int) []T {
    last := len(s) - 1
    s[i] = s[last]

    var zero T
    s[last] = zero

    return s[:last]
}
```

Filter in place:

```go
func filterInPlace[T any](s []T, keep func(T) bool) []T {
    out := s[:0]
    for _, x := range s {
        if keep(x) {
            out = append(out, x)
        }
    }
    clear(s[len(out):])
    return out
}
```

Modern Go also has `slices.Delete`, `slices.Compact`, and related helpers. Prefer them when they express intent clearly; still understand the underlying retention and aliasing behavior.

## Memory Retention

A tiny subslice can keep a huge array alive:

```go
func firstKB(file []byte) []byte {
    return file[:1024] // retains the entire file backing array
}
```

Copy the visible data when returning or storing a small piece of a large buffer:

```go
func firstKBOwned(file []byte) []byte {
    return slices.Clone(file[:1024])
}
```

For long-lived queues over pointer-heavy data, repeatedly doing `q = q[1:]` can retain old elements and the old array. Prefer a ring buffer, periodically compact, and clear popped slots when references matter:

```go
item := q[0]
var zero *Job
q[0] = zero
q = q[1:]
```

## Range Traps

Range over a slice copies each element into the loop variable:

```go
for _, user := range users {
    user.Active = true // modifies the copy, not users[i]
}
```

Use indexes for element mutation:

```go
for i := range users {
    users[i].Active = true
}
```

For pointer slices, the pointer value is copied but still points to the object:

```go
for _, user := range users {
    user.Active = true // ok if users is []*User
}
```

Do not assume `range` will see elements appended during the loop. The range expression is evaluated before the loop starts, so the iteration length is based on the original slice header.

Go 1.22 changed loop variables so each iteration gets new variables, which fixes a classic closure-capture footgun. That does not change the slice element-copy rule above: `user` is still a copy when ranging over `[]User`.

## Concurrency

Slices are not concurrency-safe containers:

- Concurrent reads are fine only if the slice and backing array are immutable.
- Concurrent append, reslice, or element mutation needs synchronization.
- Returning an internal slice gives callers access to your backing array.

Snapshot before exposing internal state:

```go
type Store struct {
    mu   sync.RWMutex
    keys []string
}

func (s *Store) Add(key string) {
    s.mu.Lock()
    defer s.mu.Unlock()

    s.keys = append(s.keys, key)
}

func (s *Store) Keys() []string {
    s.mu.RLock()
    defer s.mu.RUnlock()

    return slices.Clone(s.keys)
}
```

## API Design Rules

| Situation | Good default | Why |
| --- | --- | --- |
| Function appends to input | Return `[]T`. | Caller needs the new header. |
| Store input for later | `slices.Clone(input)`. | Prevent caller mutation and hidden retention. |
| Return internal data | Clone or document immutable ownership. | Avoid leaking the backing array. |
| Build result with known size | `make([]T, 0, n)`. | Fewer allocations without exposing junk length. |
| Need exact output length immediately | `make([]T, n)` and assign by index. | Avoid append bookkeeping. |
| Hand out a subslice for read-only use | Consider `s[:len(s):len(s)]`. | Prevent append from overwriting beyond visible length. |
| Release a large hidden array | Clone the small visible slice. | Clipping capacity alone is not enough. |

## Interview Prompts And Answers

**Why does `append` return a slice?**

Because append may allocate a new backing array and therefore must return a new descriptor. Even when it reuses the backing array, the length changes, and the caller's old descriptor is unchanged.

**Why can a slice be nil but still usable?**

The nil slice is the zero descriptor. `len`, `cap`, `range`, and `append` all work on it. That makes nil slices good internal defaults.

**When should you use `copy` instead of `append`?**

Use `copy` when the destination already exists or when you need predictable in-place movement, such as ordered deletion. Use `append` when building a new logical sequence.

**How do you prevent append from mutating a caller's array?**

Use a full slice expression to cap-clamp if you only need append isolation, or clone if you need independent ownership.

**What is the staff-level answer to "are slices pass by reference"?**

No. A slice descriptor is passed by value. The descriptor contains a pointer to shared storage, so element mutations are shared but descriptor mutations are not.

## Final Checklist

- Did I return the result of `append`?
- Do I know whether this slice owns its backing array?
- Could a subslice retain a much larger array?
- Could append through one alias overwrite data visible through another alias?
- Should nil and empty be distinguished at this API boundary?
- Did I zero removed pointer elements or use modern `slices` helpers?
- Is this slice immutable, cloned, or protected before crossing goroutines?
- Am I relying on exact capacity growth? If yes, the design is wrong.

## Official References

- [Go specification: built-in `append`, `copy`, and `clear`](https://go.dev/ref/spec#Appending_and_copying_slices)
- [Go blog: Go Slices: usage and internals](https://go.dev/blog/slices-intro)
- [Go standard library: package `slices`](https://pkg.go.dev/slices)
- [Go standard library: legacy `encoding/json`](https://pkg.go.dev/encoding/json)
- [Go 1.22 release notes: loop variable changes](https://go.dev/doc/go1.22)
