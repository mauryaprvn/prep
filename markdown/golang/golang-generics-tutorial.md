# Go Generics

Audience: senior and staff interviews
Language: Go 1.22+ (version notes flag anything newer)
Goal: one mental model — a constraint names a set of types, and the body may only do what every type in that set can do. Every rule of the feature falls out of that sentence.

## 1. You have used generics since day one

`[]T`, `map[K]V`, and `chan T` are types with type-sized blanks in them. You never wrote a separate map implementation per key type; you fill in the blanks and the compiler builds the concrete type. Before Go 1.18 only the built-ins could do this. Generics let you declare your own blanks.

The problem they solve: you need `Min` for `int`, for `float64`, for `time.Duration`. The pre-1.18 options:

- **Copy-paste.** `MinInt`, `MinFloat64`, `MinDuration`. Three bodies, one logic, drift over time.
- **`any` + assertions.** One body, but the caller casts the result back, wrong types surface at runtime instead of compile time, and every `int` gets boxed into an interface value.
- **Code generation.** Correct and fast, but the build grows a second moving part.

With a type parameter:

```go
func Min[T int | int64 | float64](a, b T) T {
    if a < b {
        return a
    }
    return b
}

x := Min(3, 5)      // T = int, inferred from the arguments
y := Min(2.5, 7.0)  // T = float64
```

Read `[T int | int64 | float64]` as: *this function has a blank named `T`, and a caller may fill it with any one of these three types.* The call site stays fully typed — `x` is an `int`, no assertion, no boxing. And there is no `T` at runtime: the compiler resolves every blank at compile time (§11 shows what it actually emits).

(Since Go 1.21 `min` and `max` are built in. The example survives because it is the smallest function that needs an operator.)

## 2. The one rule the whole feature runs on

Loosen the constraint to `any` and try arithmetic:

```go
func Double[T any](x T) T {
    return x + x
    // invalid operation: operator + not defined on x
    // (variable of type T constrained by any)
}
```

Every caller you have today might pass `int`, and this still refuses to compile. That is the rule:

> **The body is type-checked once, against the constraint — not against whatever callers pass.** If the constraint doesn't guarantee an operation, the body can't use it.

The constraint is a contract with two sides. The caller's side: "my type is in your set." The body's side: "I only use what everyone in the set can do." (C++ templates work the other way — each expansion is checked separately and can fail deep inside library code. A Go generic function that compiles, compiles for every legal caller.)

Anatomy, for the record:

```go
func Identity[T any](x T) T { return x }
//           └ type parameter list: name T, constraint any

a := Identity[string]("hi") // explicit instantiation
b := Identity(42)           // inferred: T = int
```

`any` is the loosest constraint — it admits every type, and therefore guarantees almost nothing: assign, copy, return. That's the whole menu.

**Recall:** the constraint is the body's whole world.

## 3. Buying operations: put types in the interface

`Double` died because `any` guarantees no `+`. You buy operations by naming types. Since 1.18 an interface can hold types, not just methods:

```go
type Number interface {
    int | int64 | float64
}

func Sum[T Number](xs []T) T {
    var total T
    for _, x := range xs {
        total += x // legal: every member of the set has +
    }
    return total
}
```

An interface used this way is called a **constraint**, and the types it admits are its **type set**. For every operation in the body, the compiler asks one question: *can every member of the set do this?*

Run the experiment:

- Add `string` to the union → `Sum` still compiles. `+` means concatenation there, but it exists.
- Add `bool` to the union → `Sum` breaks. One member without `+`, and the operation is gone for everyone.

![The body may use only what every member can do](assets/golang-generics-tutorial/type-set-shared-ops.svg)

Two boundaries to know:

- An interface with types in it is constraint-only. `var n Number` is a compile error ("interface contains type constraints"); it can never be a value's type.
- A union can't contain interfaces that have methods: `io.Reader | io.Writer` doesn't compile. Unions are for data types.

**Recall:** every operation in the body has to pass the vote — all members, or it's out.

## 4. `~`: let the family in, not just the one type

`Number` admits `float64` but rejects this:

```go
type Celsius float64

var temps []Celsius
Sum(temps) // Celsius does not satisfy Number
           // (possibly missing ~ for float64 in Number)
```

`Celsius` is a *defined type*. It is built on `float64` — same representation, same operators — but it is not `float64`, and type sets are exact by default. The fix is one character:

```go
type Number interface {
    ~int | ~int64 | ~float64
}
```

`~float64` reads: *any type whose underlying type is `float64`* — `float64` itself, `Celsius`, and every type anyone defines on top of it later.

![tilde admits the family](assets/golang-generics-tutorial/tilde-family.svg)

Two rules:

- The type after `~` must be an underlying type itself — a predeclared type or a type literal. `~float64` is legal; `~Celsius` is not.
- Constraints you publish should use `~` unless you truly mean the exact type. Ship an exact union and the first user with `type UserID int64` files the bug.

This is why the standard library's ordered constraint works for `time.Duration` (defined on `int64`):

```go
// package cmp (Go 1.21)
type Ordered interface {
    ~int | ~int8 | /* ...all the integers... */ | ~float32 | ~float64 | ~string
}
```

So the `Min` from §1, written the way you'd ship it:

```go
import "cmp"

func Min[T cmp.Ordered](a, b T) T {
    if a < b {
        return a
    }
    return b
}
```

**Recall:** bare `float64` = exactly float64. `~float64` = everything built on float64. Libraries use `~`.

## 5. The three constraints you never write yourself

These cover most real signatures; you compose the rest from them.

| Constraint | Since | Type set | Reach for it when |
| --- | --- | --- | --- |
| `any` | 1.18 | every type | the body only moves values around: containers, `Map`, channels |
| `comparable` | 1.18 | types with `==` / `!=` | anything that becomes a map key or gets deduplicated |
| `cmp.Ordered` | 1.21 | `~`integers, `~`floats, `~`strings | anything with `<`: min, max, sort, clamp |

`comparable` details that come up in interviews:

- Slices, maps, and functions are not comparable. Structs and arrays are comparable iff all their fields/elements are.
- It is the constraint of every generic map key: `func Keys[K comparable, V any](m map[K]V) []K`.
- Since Go 1.20, interface types satisfy `comparable` — `Keys` accepts a `map[any]int` — but the comparison can still panic at runtime if the dynamic values aren't comparable, exactly as map-key panics always could. Compile-time satisfaction, runtime risk.

`golang.org/x/exp/constraints` (`constraints.Signed`, `constraints.Float`, …) predates `cmp` and still appears in older codebases. New code: `cmp.Ordered` covers the common case.

## 6. A second blank, and what inference can see

Every function so far had one type parameter. A transformation needs two — input type and output type:

```go
func Map[T, U any](xs []T, f func(T) U) []U {
    out := make([]U, len(xs))
    for i, x := range xs {
        out[i] = f(x)
    }
    return out
}

lengths := Map([]string{"go", "rust"}, func(s string) int { return len(s) })
// T = string (from xs), U = int (from f) — both inferred
```

Inference in three sentences. The compiler infers type arguments **from the function's arguments** — the values you pass in. It does not infer from a call's return position: a parameter that appears only in the return type must be supplied. When inference fails, instantiate explicitly and move on:

```go
func Make[T any]() []T { return nil }

s := Make()      // cannot infer T — nothing to look at
s := Make[int]() // fine
```

Explicit type arguments fill the parameter list left to right, and you may stop early: `Map[string]` supplies `T` and leaves `U` inferred. So order your type parameters — **the ones inference can't reach go first**:

```go
func Parse[Out any, In ~string](raw In) (Out, error)

cfg, err := Parse[Config](raw) // Out supplied, In inferred from raw
```

(Go 1.21+ nugget: assigning an *uncalled* generic function to a typed variable also drives inference — `var f func(int) int = Identity` works. Calls still don't get this.)

**Recall:** Go infers from what you pass in, never from what you want back.

## 7. Generic types: `Stack[T]`

A type can take type parameters too:

```go
type Stack[T any] struct {
    data []T
}

func (s *Stack[T]) Push(x T) { s.data = append(s.data, x) }

func (s *Stack[T]) Pop() (T, bool) {
    var zero T
    if len(s.data) == 0 {
        return zero, false
    }
    n := len(s.data) - 1
    x := s.data[n]
    s.data = s.data[:n]
    return x, true
}

s := &Stack[int]{}
s.Push(1)
v, ok := s.Pop() // v is int — no assertion
```

Three trapdoors, all interview regulars:

1. **`var zero T` is how you say "the zero value" without knowing the type.** `return nil, false` doesn't compile — `T` might be `int`, and `nil` is not an int. (`*new(T)` is the same thing as an expression; `var` reads better.)
2. **`Stack[int]` and `Stack[string]` are two unrelated types.** The instantiation is part of the type's identity. You can't assign one to the other, and no `[]Stack[…]` holds both. One container with mixed element types → you want an interface element (`Stack[Shape]`), not more generics.
3. **Methods cannot declare new type parameters.**

```go
func (s *Stack[T]) MapTo[U any](f func(T) U) *Stack[U] // compile error
```

A method's type parameters are exactly its receiver's. If methods could add their own, checking whether `Stack[int]` satisfies some interface could require conjuring new method instantiations at runtime. The escape hatch is always the same — make it a package-level function:

```go
func StackMap[T, U any](s *Stack[T], f func(T) U) *Stack[U]
```

**Recall:** methods inherit the receiver's brackets; they can never open their own.

## 8. Constraints that demand behavior

Everything so far constrained what `T` *is*. A constraint can instead demand what `T` *can do* — ordinary methods — and constraints can take type parameters themselves:

```go
type Keyed[K comparable] interface {
    Key() K
}

func IndexBy[T Keyed[K], K comparable](xs []T) map[K]T {
    m := make(map[K]T, len(xs))
    for _, x := range xs {
        m[x.Key()] = x
    }
    return m
}
```

Read the signature inside-out: *`T` is any type that knows its own key, `K` is that key's type, and `K` must be usable as a map key.* Pass a `[]User` where `User` has `Key() string`, and the compiler infers `T = User`, `K = string` from the one argument.

You *can* mix a union and a method in one constraint, but it rarely means anything — `int` has no methods, so a union of primitives plus a method set usually intersects to the empty set. In practice a constraint is one or the other: a type set (operators) or a method set (behavior).

## 9. Concrete, interface, or generic

The decision, in the order to check:

1. **One concrete type today, no credible second?** Write concrete code. Generality nobody uses is just surface area.
2. **Callers vary in *behavior*?** ("each shape draws itself") — interface. Still Go's polymorphism tool, and it is a runtime extension point: types you've never heard of can plug in.
3. **Callers vary only in the *type flowing through*, logic identical?** — generics. Containers, algorithms, slice/map helpers.
4. **The interface version forces assertions or boxing at every call site?** — strong push toward generics; removing that tax is exactly what they're for.

One more separator that decides real designs: an interface value is heterogeneous — a `[]Shape` holds circles and squares side by side. A generic container is homogeneous — one `T` per instantiation. Mixed values in one collection → interface.

Anti-patterns reviewers flag:

- **A type parameter that links nothing.** In `func Do[T any](x T)`, if replacing `T` with `any` changes nothing for callers, do that. `T` earns its place by tying things together: two parameters, a parameter and a return, a container and its element.
- **One-type parameterization.** `UserService[T User]` with no second `T` in sight is indirection with nothing varying.
- **Generics where a plugin interface belongs.** Generics are resolved at compile time. If code you don't compile — other teams, plugins — must supply the types, you still want an interface.

**Recall:** interfaces when behavior varies, generics when only the type varies, concrete when nothing varies.

## 10. The patterns worth having in your fingers

Check the standard library first: `slices` and `maps` (1.21) already ship `Sort`, `Contains`, `Index`, `Clone`, `Equal`, and friends. Rolling your own in an interview is fine; shipping your own is a smell.

**Filter / Reduce** — the shape of most slice helpers:

```go
func Filter[T any](xs []T, keep func(T) bool) []T {
    out := xs[:0:0] // zero-cap view of xs: first append allocates, xs is never written
    for _, x := range xs {
        if keep(x) {
            out = append(out, x)
        }
    }
    return out
}

func Reduce[T, A any](xs []T, init A, step func(A, T) A) A {
    acc := init
    for _, x := range xs {
        acc = step(acc, x)
    }
    return acc
}
```

**Typed cache** — the classic pre-generics pain, solved:

```go
type Cache[K comparable, V any] struct {
    mu sync.RWMutex
    m  map[K]V
}

func NewCache[K comparable, V any]() *Cache[K, V] {
    return &Cache[K, V]{m: make(map[K]V)}
}

func (c *Cache[K, V]) Get(k K) (V, bool) {
    c.mu.RLock()
    defer c.mu.RUnlock()
    v, ok := c.m[k]
    return v, ok
}

func (c *Cache[K, V]) Set(k K, v V) {
    c.mu.Lock()
    defer c.mu.Unlock()
    c.m[k] = v
}
```

The standard motivating example: the pre-generics version either boxed every value as `any` and paid an assertion on every read, or was copy-pasted per value type.

**Clamp** — the constrained-numeric shape:

```go
func Clamp[T cmp.Ordered](x, lo, hi T) T {
    if x < lo {
        return lo
    }
    if x > hi {
        return hi
    }
    return x
}
```

**Result[T]** — for pipelines and channels, where `(T, error)` can't travel as one value:

```go
type Result[T any] struct {
    Value T
    Err   error
}

results := make(chan Result[Order])
```

Keep it at the plumbing layer. At API boundaries, `(T, error)` returns remain idiomatic; a codebase where every function returns `Result[T]` is fighting the language.

**Iterators (1.23)** — the standard library's flagship generic type. `iter.Seq[V]` is nothing exotic, just a named generic function type:

```go
// package iter
type Seq[V any] func(yield func(V) bool)

func Evens(n int) iter.Seq[int] {
    return func(yield func(int) bool) {
        for i := 0; i < n; i += 2 {
            if !yield(i) {
                return
            }
        }
    }
}

for v := range Evens(10) { /* 0 2 4 6 8 */ } // range over a function, 1.23+
```

## 11. What the compiler actually emits

C++ compiles one copy of a template per type — fast code, slow builds, binary bloat. Java erases generics down to `Object` — one copy, but everything is boxed and cast. Go picked a midpoint: **one copy per shape**.

Two types share a shape when they look identical to the machine: same size, same pointer layout. `int`, `int64`, and `time.Duration` are all 8-byte integers → one compiled copy serves all three. Every pointer type is one machine word → all `*T` share a single copy. Alongside, each call passes a hidden **dictionary** describing the concrete type — its type descriptor, its method table — for the moments the shared copy needs the details.

![one copy per shape](assets/golang-generics-tutorial/shape-stencils.svg)

What this means in practice:

- Generic code beats `any` + assertions on value types: an `int` flows as an `int`, never boxed into an interface. This is the common hot-path win.
- Generic code is *not* automatically faster than interface code. Method calls through the dictionary are an extra indirection and can block inlining; occasionally the interface version wins.
- The Go team explicitly reserves the right to change the implementation. Benchmark before believing.

If a profile shows the dictionary hurting in one hot loop: hand-write the specialization for the one or two types that matter, keep the generic path for the rest.

**Recall:** one copy per shape, plus a dictionary of details — between C++ (copy per type) and Java (one erased copy).

## 12. Compile-error decoder

| Error says | It means | Fix |
| --- | --- | --- |
| `operator + not defined on x (… constrained by any)` | the constraint doesn't guarantee the operation | tighten it: a `~` union or `cmp.Ordered` |
| `cannot infer T` | `T` isn't reachable from the arguments (often return-only) | instantiate: `Make[int]()` |
| `MyID does not satisfy Number (possibly missing ~ for int64 …)` | exact union, defined type knocking | add `~` — the compiler tells you where |
| `interface contains type constraints` | using a type-set interface as a value type | constraints constrain; use a method interface as the value type |
| `method must have no type parameters` | a method tried to declare its own `[U any]` | lift it to a package-level function |
| `cannot use io.Reader in union` | interfaces with methods can't be union members | behavior belongs in a method set, not a union |
| `cannot use generic function Min without instantiation` | naming a generic func without fixing `T` | `f := Min[int]` (or assign to a typed variable, 1.21+) |

## 13. Version timeline

| Go | What arrived |
| --- | --- |
| 1.18 | type parameters, type sets, `~`, `any`, `comparable` |
| 1.20 | interface types satisfy `comparable` (comparison may still panic) |
| 1.21 | `cmp`, `slices`, `maps` packages; `min`/`max` builtins; stronger inference |
| 1.23 | `iter.Seq[V]`, `iter.Seq2[K, V]`, range-over-func |
| 1.24 | generic type aliases: `type Set[T comparable] = map[T]struct{}` |

## 14. Rapid-fire answers

- **What is a constraint, really?** An interface naming a set of types. The body may only use operations every member supports.
- **What does `~int` do?** Admits every type whose underlying type is `int`, not just `int` itself. Publish constraints with `~`.
- **Why can't methods have their own type parameters?** Interface satisfaction would need new method instantiations conjured at runtime. Escape hatch: package-level generic function.
- **Generics vs interfaces?** Interfaces: behavior varies, runtime plug-in point, heterogeneous collections. Generics: same logic over different types, no boxing or assertions.
- **Like C++ templates? Like Java generics?** Neither. One compiled copy per *shape* (size + pointer layout) plus a runtime dictionary — between C++'s copy-per-type and Java's single erased copy.
- **Zero value of `T`?** `var zero T`.
- **Can a constraint be a variable's type?** Not if it contains type elements — those interfaces are constraint-only.
- **Special-case one type inside a generic body?** `switch any(x).(type)` works — and is usually a sign the function wants to be an interface method or two functions.
- **Does `Stack[int]` convert to `Stack[any]`?** No. Different instantiations are unrelated types.
- **When would you *not* use generics?** One concrete type; behavior-based variation; plugin boundaries; any time the type parameter doesn't link two things in the signature.

## 15. The card

1. A constraint names a set of types; the body may use only what every member can do.
2. `~T` = the family built on `T`; bare `T` = exactly `T`. Libraries use `~`.
3. `any` moves values, `comparable` keys maps, `cmp.Ordered` sorts — you rarely write other constraints.
4. Inference reads arguments, never the return you want. Uninferable parameters go first.
5. `var zero T`; `Stack[int]` ≠ `Stack[string]`; methods can't open new brackets.
6. Interfaces for varying behavior, generics for varying types, concrete for one type.
7. One compiled copy per shape + a dictionary. Faster than boxing, not free — benchmark.

Read next, in order: the generics section of the Go 1.18 release notes; `go doc cmp` and `go doc slices` (the best-scoped generic APIs to imitate); the Type Parameters Proposal after a week of writing generic code — by then it explains itself.
