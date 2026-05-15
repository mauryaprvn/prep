# Go Generics: A Staff-Level Tutorial

> Thesis: generics in Go are not templates. They are a way to write one function or type that is parameterized by a *set of types*, where the set is defined by an interface. Once you internalize "constraint = type set", everything else is mechanical.

This tutorial is layered. Each section assumes the previous one. Read top to bottom; do not skip.

---

## 1. The Problem Generics Solve

Before generics, the only way to write code that worked over many types was:

1. **Copy-paste per type.** `MinInt`, `MinFloat64`, `MinDuration`. Cheap to read, expensive to maintain, impossible to compose.
2. **`interface{}` (now `any`) plus type assertions.** One function body, but you lose static type checking and pay boxing costs on every call.
3. **Code generation.** `go generate` plus templates. Works, but the build pipeline gets a new moving part.

The 1.18 generics design is the third option turned into a language feature. The compiler stamps out a typed implementation for you, and the call site stays statically typed.

```go
// Pre-generics: works, but the caller has to type-assert and you box every int.
func MaxAny(a, b any) any {
    if a.(int) > b.(int) { return a }
    return b
}

// With generics: one body, statically typed, no boxing.
func Max[T int | float64](a, b T) T {
    if a > b { return a }
    return b
}
```

Notice what you did *not* get: there is no `T` floating at runtime. The compiler reasons about `T` at compile time and emits code (or shape-shared code) the runtime can execute directly.

---

## 2. The Minimal Generic Function

A generic function has two new pieces compared to a normal function: a **type parameter list** in square brackets, and a **constraint** for each parameter.

```go
func Identity[T any](x T) T {
    return x
}

n := Identity[int](42)       // explicit
s := Identity("hello")       // inferred: T = string
```

Anatomy:

- `[T any]` — the type parameter list. `T` is the name, `any` is the constraint.
- `any` — the constraint that admits every type. It is an alias for `interface{}` since 1.18.
- Inside the body, `T` is an opaque type. You can only do operations the constraint permits. For `any`, that means: assign, compare to nil if it is a pointer-like, pass around. You **cannot** `x + x` here, because `any` does not promise `+`.

That last point is the one beginners trip on. The constraint defines the *contract* between the function body and every type that may be substituted in. If the constraint does not promise an operation, the body cannot use it.

---

## 3. Constraints Are Type Sets

A constraint is an interface. But starting in 1.18, interfaces can list *types* directly, not just methods. That list defines a **type set**: the set of concrete types that satisfy the interface.

```go
type Number interface {
    int | int32 | int64 | float32 | float64
}

func Sum[T Number](xs []T) T {
    var total T
    for _, x := range xs { total += x }
    return total
}
```

Inside `Sum`, `T` could be any type in the union. The compiler permits `+=` because **every** type in the set supports `+`. If you added `string` to the union, the body would still compile (string has `+`). If you added `bool`, it would not.

Mental model: **the body of a generic function must type-check against the intersection of capabilities of all types in the set.**

### Built-in constraints worth knowing

| Constraint | Where | Type set |
| --- | --- | --- |
| `any` | builtin | everything |
| `comparable` | builtin | types usable with `==` and `!=` (most types except slices, maps, funcs, and structs/arrays containing them) |
| `cmp.Ordered` | `cmp` (1.21+) | integers, floats, strings — anything with `<` |
| `constraints.Signed` etc. | `golang.org/x/exp/constraints` | numeric families before `cmp.Ordered` existed |

For new code, prefer `cmp.Ordered` over the `x/exp/constraints` package when you only need ordering.

---

## 4. The `~` Approximation Operator

This is the part that most short tutorials skip and that you will hit within a week of real use.

```go
type Celsius float64

var temps []Celsius
// Sum(temps) // compile error if Number lists `float64`, not `~float64`
```

`Celsius` is not `float64`; it is a *defined type* whose underlying type is `float64`. By default, type sets are exact. `~float64` reads as "any type whose **underlying type** is `float64`", which lets defined types in.

Rule of thumb: **use `~` in library constraints**. Use exact unions only when you really mean "this exact named type and no aliases".

```go
type Number interface {
    ~int | ~int32 | ~int64 | ~float32 | ~float64
}
```

`cmp.Ordered` is already defined with `~`, which is why it Just Works for `time.Duration`, `Celsius`, etc.

---

## 5. Multiple Type Parameters and Inference

You can declare more than one type parameter, and they can depend on each other.

```go
func Map[T, U any](xs []T, f func(T) U) []U {
    out := make([]U, len(xs))
    for i, x := range xs {
        out[i] = f(x)
    }
    return out
}

lengths := Map([]string{"a", "bb"}, func(s string) int { return len(s) })
// T inferred as string from xs, U inferred as int from f's return type.
```

Inference rules in one paragraph: the compiler tries to infer each type parameter from the function arguments. It cannot infer a parameter that appears only in the return type. It cannot generally infer through arbitrary expressions. When inference fails the error is usually clear, and you fall back to explicit instantiation: `Map[string, int](...)`.

A common pattern: **put the type parameter that is hardest to infer last, and the one that comes from arguments first.** That maximizes the cases where the caller can elide some parameters.

---

## 6. Generic Types

A type can have type parameters too.

```go
type Stack[T any] struct {
    data []T
}

func (s *Stack[T]) Push(x T)  { s.data = append(s.data, x) }
func (s *Stack[T]) Pop() (T, bool) {
    var zero T
    if len(s.data) == 0 { return zero, false }
    n := len(s.data) - 1
    x := s.data[n]
    s.data = s.data[:n]
    return x, true
}

s := &Stack[int]{}
s.Push(1); s.Push(2)
v, _ := s.Pop() // v is int, no assertion
```

Three details worth internalizing:

1. **Methods cannot add new type parameters.** `func (s *Stack[T]) MapTo[U any](...)` is illegal. The set of type parameters on a method is exactly the set on the receiver. This is a deliberate restriction; it keeps method dispatch tractable. The escape hatch is to make the operation a top-level function: `func StackMap[T, U any](s *Stack[T], f func(T) U) *Stack[U]`.
2. **`var zero T`** is the canonical way to get the zero value of an unknown type. There is no `nil` for an arbitrary `T`.
3. **Instantiation is part of the type.** `Stack[int]` and `Stack[string]` are distinct types. You cannot assign one to the other, and a `[]Stack[any]` cannot hold both.

---

## 7. Constraints That Carry Methods

A constraint can mix method sets and type sets. This is how you write a generic that needs both an operation (like `<`) *and* a method.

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

Note `Keyed[K]` is itself parameterized. Constraints compose. You can think of `IndexBy` as: "for any `T` that knows its own `K`-typed key, give me a map by key".

Mixing type sets and methods in one constraint is legal but rarely useful — methods constrain to types that declared those methods, and primitive types in a union do not have methods. Keep these two styles separate in practice.

---

## 8. When Should You Reach for Generics?

Generics are not the default tool. The decision tree I use, in order:

1. **Is there exactly one concrete type today, and no realistic second one?** Don't use generics. Write the concrete code.
2. **Is the variation behavioral, not structural?** (e.g., "this thing knows how to render itself"). Use an interface, not a type parameter. Interfaces are still the right tool for polymorphism of behavior.
3. **Is the variation in the *types of values flowing through the function*, with the same logic each time?** This is the generics sweet spot: containers, algorithms, slice/map utilities, functional operators, result/option types.
4. **Would the interface version force allocations or assertions at every call site?** Strong signal to switch to generics — you keep the type-erasure-free property.

Anti-patterns you will see in code review:

- **`func Do[T any](x T) { ... }`** with no relation between `T` and the body. If the body only uses `any` operations, the function gains nothing over `func Do(x any)` except surface area.
- **Generic for the sake of generic.** A `Set[T comparable]` is fine; a `UserService[T User]` parameterized over one type is just an indirection.
- **Generics replacing interface-based plugins.** Interfaces give you a runtime extension point; generics do not. If a third party will plug in a type your code does not know about, you usually still want an interface.

---

## 9. The Useful Real-World Patterns

These are the shapes that pay for themselves. Memorize them.

### Slice helpers

```go
func Filter[T any](xs []T, keep func(T) bool) []T {
    out := xs[:0:0] // new backing array, preserves nil-vs-empty? No — produces empty.
    for _, x := range xs {
        if keep(x) { out = append(out, x) }
    }
    return out
}

func Reduce[T, A any](xs []T, init A, step func(A, T) A) A {
    acc := init
    for _, x := range xs { acc = step(acc, x) }
    return acc
}
```

The standard library covers most of these in `slices` and `maps` (1.21+). Use those before rolling your own.

### Result / Option

```go
type Result[T any] struct {
    Value T
    Err   error
}

func Ok[T any](v T) Result[T]       { return Result[T]{Value: v} }
func Fail[T any](e error) Result[T] { return Result[T]{Err: e} }
```

Useful in pipelines and channels. Do not let it metastasize into your whole codebase — Go's idiomatic `(T, error)` return is still preferred at API boundaries.

### Typed key-value cache

```go
type Cache[K comparable, V any] struct {
    mu sync.RWMutex
    m  map[K]V
}

func (c *Cache[K, V]) Get(k K) (V, bool) {
    c.mu.RLock(); defer c.mu.RUnlock()
    v, ok := c.m[k]
    return v, ok
}
```

The win here is real: a pre-generics version had to either box values as `any` (lose type safety, pay assertion cost on every read) or be copy-pasted per value type.

### Constrained numeric

```go
func Clamp[T cmp.Ordered](x, lo, hi T) T {
    if x < lo { return lo }
    if x > hi { return hi }
    return x
}
```

---

## 10. Performance Notes (Brief)

The Go compiler currently uses **GC shape stenciling**: it generates one machine-code body per *shape* of `T`, not per type. All pointer-sized types share one stencil; same-shaped structs share one stencil. Inside the stencil, operations on `T` go through a per-call dictionary.

Practical implications:

- Generic code is **not** always faster than the `any` equivalent, and is sometimes a hair slower because of the dictionary indirection.
- Generic code is almost always faster than `any` + type assertion on hot paths because it avoids boxing of value types.
- Do not assume; benchmark. The Go team has explicitly said the implementation can change.

If you have a *very* hot inner loop and benchmarks say the dictionary indirection hurts, the escape hatch is to write the specialization by hand for the one or two types that matter, and keep the generic version for the rest.

---

## 11. Common Compile Errors and What They Mean

| Error fragment | Cause | Fix |
| --- | --- | --- |
| `T does not support operator +` | Constraint admits a type without `+`. | Tighten the constraint to a numeric union or `cmp.Ordered`-like. |
| `cannot infer T` | `T` only appears in return type, or inference is blocked by a literal. | Instantiate explicitly: `Foo[int](...)`. |
| `MyType does not satisfy Number` (where `MyType` is `type MyType int`) | Constraint uses exact `int`, not `~int`. | Add `~` in the constraint. |
| `interface contains type constraints` (when using it as a value type) | You tried to use a constraint interface as a regular interface. | Constraint interfaces with type sets cannot be used as values; only as constraints. |
| `method must have no type parameters` | Adding type parameters to a method. | Move it to a top-level generic function. |

---

## 12. Mental Model Recap

Hold these five sentences and you will reason about any generics code you read:

1. A type parameter is a placeholder; a constraint is the contract telling the compiler what the body may assume about it.
2. A constraint is an interface, and its **type set** is the source of truth.
3. `~T` means "underlying type is T", and you almost always want it in library constraints.
4. Methods inherit their receiver's type parameters; they cannot add new ones.
5. Use generics for type-flow, interfaces for behavior-flow, and concrete code when there is only one type today.

---

## Appendix: Reading List in Order

- The 1.18 release notes — generics section.
- `go doc cmp` and `go doc slices` — the standard library is the canonical example of well-scoped generic APIs.
- The "Type Parameters Proposal" (design doc) — read after you've used generics for a week; it then explains itself.
