# Go Generics

Go version: 1.27. Features added after Go 1.21 are marked with their version.

## 1 The problem generics solve

Prices are stored as whole cents in an `int`, and discount rates as `float64`. Adding up a slice of each takes two functions with the same body:

```go
func SumInts(xs []int) int {
    var total int
    for _, x := range xs {
        total += x
    }
    return total
}

func SumFloats(xs []float64) float64 {
    var total float64
    for _, x := range xs {
        total += x
    }
    return total
}
```

Only the type names differ. An `int64` balance needs a third copy, and a bug fixed in one copy must be fixed in all of them.

Before Go 1.18 the usual way to avoid the copies was to accept `any` (the empty interface, `interface{}` in older code) and check the real type at run time:

```go
func SumAny(xs []any) float64 {
    var total float64
    for _, x := range xs {
        switch v := x.(type) {
        case int:
            total += float64(v)
        case float64:
            total += v
        default:
            panic(fmt.Sprintf("SumAny: unsupported type %T", x))
        }
    }
    return total
}
```

This version has its own problems:

1. A `[]int` is not a `[]any`. The caller must copy every element into a new `[]any` first.
2. The result is always `float64`, even when the inputs were `int`.
3. The compiler no longer catches mistakes. A slice of strings compiles and then panics at run time.

Generics give a third option. You write the function once, with a placeholder where the type name would go, and the compiler fills in the placeholder at each call:

```go
func Sum[T int | float64](xs []T) T {
    var total T
    for _, x := range xs {
        total += x
    }
    return total
}
```

```go
cents := []int{499, 1250, 99}
rates := []float64{0.5, 0.25}

fmt.Println(Sum(cents)) // T is int:     same as Sum[int](cents),     prints 1848
fmt.Println(Sum(rates)) // T is float64: same as Sum[float64](rates), prints 0.75
```

Neither call names a type. The compiler reads `T` from the argument: `cents` is a `[]int` and the parameter is `[]T`, so `T` is `int`. The form in the comments writes the same type out in square brackets.

One body serves both types. `Sum(cents)` returns an `int` and `Sum(rates)` returns a `float64`, with no conversion and no type assertion. `Sum([]string{"a"})` is a compile error instead of a panic.

## 2 A first generic function

### 2.1 Type parameters and type arguments

A value parameter such as `xs` stands for a value the caller supplies later. A type parameter stands for a type the caller supplies later. Type parameters go in square brackets between the function name and the value parameters.

![Parts of a generic function declaration and call](assets/golang-generics-tutorial/anatomy.svg)

Every type parameter has a constraint after its name, which says which types it may be. In `Sum[T int | float64]`, `T` may be `int` or `float64`. After the brackets, `T` is used like any type name: `xs []T` is a slice of `T`, the result is a `T`, and `var total T` declares a `T`.

The type that replaces `T` in one call is the type argument: `int` in `Sum(cents)`, `float64` in `Sum(rates)`. The words match value parameters: the parameter is the name in the declaration, and the argument is what the caller passes.

Type parameters are usually single capital letters: `T` by default, `K` and `V` for map keys and values, `E` for slice elements, and `S` for a slice type. Longer names help when a function has several type parameters.

### 2.2 Instantiation

A generic function on its own has no complete type, so it cannot be used as a value:

```go
f := Sum // cannot use generic function Sum without instantiation
```

`f` could be a `func([]int) int` or a `func([]float64) float64`, and nothing says which. Square brackets answer that. `Sum[int]` is `Sum` with `T` set to `int`, and it is an ordinary function, the same as `SumInts` from section 1:

```go
fmt.Printf("%T\n", Sum[int])     // func([]int) int
fmt.Printf("%T\n", Sum[float64]) // func([]float64) float64

sumInts := Sum[int]         // a func([]int) int
fmt.Println(sumInts(cents)) // 1848
```

Replacing type parameters with type arguments is called instantiation. `Sum[int](cents)` does two steps, read left to right: `Sum[int]` instantiates and produces a function, and `(cents)` calls it. Square brackets take types and produce a function. Parentheses take values and call it.

Instantiation also checks the type argument against the constraint. `Sum[string]` stops the build before any call runs:

```text
string does not satisfy int | float64 (string missing in int | float64)
```

### 2.3 Type inference

`Sum(cents)` leaves out `[int]`. The compiler matches the argument's type, `[]int`, against the parameter's type, `[]T`, finds `T = int`, and compiles the call as `Sum[int](cents)`. Both steps from section 2.2 still happen, but the first one is not written.

This is type inference, and it is why most calls to generic functions look like ordinary calls. Section 7 gives the exact rules and the cases that still need brackets.

## 3 Constraints

### 3.1 Why the constraint is needed

Go has a constraint that allows every type, named `any`. Using it in `Sum` breaks the body:

```go
func Sum[T any](xs []T) T {
    var total T
    for _, x := range xs {
        total += x
    }
    return total
}
```

```text
invalid operation: operator + not defined on total (variable of type T constrained by any)
```

It fails even if every call in the program passes a `[]int`. The compiler checks a generic body once, when it reads the declaration, and does not wait to see which types callers use. At that point the only thing it knows about `T` is the constraint. `any` includes structs, maps, and functions, and none of those support `+`.

Each call gets a separate check: is the type argument allowed by the constraint? The two checks meet only at the constraint.

![Where the compiler checks a constraint](assets/golang-generics-tutorial/two-checks.svg)

> [!IMPORTANT]
> If a generic function compiles, it compiles for every type argument its constraint allows. A caller can never cause a type error inside the body. The only error a caller can get is at their own call site, saying their type does not satisfy the constraint.

So a constraint has two jobs. It limits the types a caller may pass, and it decides which operations the body may use. A wider constraint accepts more types and allows fewer operations. `any` accepts every type, so the body can do only what every Go type supports: declare variables of type `T`, assign and copy them, pass and return them, take their address, and store them in slices, map values, and channels.

### 3.2 Constraints are interfaces

Every constraint is an interface type. The `int | float64` inside the brackets is shorthand for `interface{ int | float64 }`. To reuse a constraint, give the interface a name:

```go
type Number interface {
    int | int64 | float64
}

func Sum[T Number](xs []T) T {
    var total T
    for _, x := range xs {
        total += x
    }
    return total
}
```

Before Go 1.18 an interface could only list methods. Now it can also list types. Types joined with `|` form a union.

An interface describes a set of types, called its type set. The type set of `Number` is `int`, `int64`, and `float64`. The type set of `fmt.Stringer` is every type with a `String() string` method. The type set of `any` is every type. With type sets, the check from section 3.1 becomes one rule:

> [!IMPORTANT]
> An operation on a value of type `T` is allowed only if every type in `T`'s type set supports it.

![The body may use only operations that every type in the type set supports](assets/golang-generics-tutorial/type-set-shared-ops.svg)

Try it with `Number`. Add `string` to the union, and `Sum` still compiles, because strings support `+` (it joins them): `Sum([]string{"a", "b"})` returns `"ab"`. Add `bool`, and the body stops compiling, even though nothing calls `Sum` with a `bool`. One type without the operation removes it for all of them.

### 3.3 Underlying types and `~`

Go lets you define a new type from an existing one:

```go
type Celsius float64
type UserID int64
```

`Celsius` is a new type. Its underlying type is `float64`, so it is stored the same way and supports the same operators. But `Celsius` and `float64` are different types, and a `Celsius` needs a conversion before it can be used as a `float64`.

> [!NOTE]
> Go has no operator overloading. `Celsius` gets the built-in `float64` `+`, and you cannot change what it does. Both operands must have the same type:
>
> ```go
> var a, b Celsius = 20, 1.5
> var x float64 = 1.5
> _ = a + b          // OK: Celsius + Celsius
> _ = a + 1.5        // OK: the untyped constant becomes Celsius
> _ = a + x          // error: mismatched types Celsius and float64
> _ = a + Celsius(x) // OK after a conversion
> ```
>
> A struct type has no arithmetic underlying type, so `+` on it does not compile. Write a method such as `func (a Money) Add(b Money) Money` instead.

`time.Duration` is defined on `int64`, and many programs define their IDs the same way. The `Number` constraint rejects all of them:

```go
temps := []Celsius{21.5, 23.0}
Sum(temps)
```

```text
Celsius does not satisfy Number (possibly missing ~ for float64 in Number)
```

The error message names the fix. In a union, a plain type name means exactly that type. A type name with `~` in front means every type whose underlying type is that type:

```go
type Number interface {
    ~int | ~int64 | ~float64
}
```

The type set of `Number` now includes `float64`, `Celsius`, `UserID`, `time.Duration`, and any type defined later on top of `int`, `int64`, or `float64`. `Sum(temps)` compiles and returns a `Celsius`.

![float64 in a union means one type; ~float64 means every type with underlying type float64](assets/golang-generics-tutorial/tilde-family.svg)

The type after `~` must be its own underlying type. `~float64` is valid. `~Celsius` is not, and the compiler says `invalid use of ~ (underlying type of Celsius is float64)`.

> [!TIP]
> In a constraint that other people will use, put `~` on every type unless you have a reason to reject defined types. Otherwise the first caller with a `type UserID int64` cannot use your function.

### 3.4 Where constraint interfaces can appear

An interface that contains a union or a `~` term can only be used as a constraint. You cannot declare a variable with it:

```go
var n Number
// cannot use type Number outside a type constraint: interface contains type constraints
```

Such a variable would be meaningless. One `Number` variable could hold an `int` and another a `float64`, and `a + b` between them has no defined result. Inside a generic function the problem does not arise, because every value of type `T` in one call has the same type.

Interfaces that list only methods, such as `fmt.Stringer` or `io.Reader`, work both ways: as ordinary types for variables and parameters, and as constraints.

A union also cannot contain an interface that has methods:

```go
type ReadOrWrite interface {
    io.Reader | io.Writer
}
// cannot use io.Reader in union (io.Reader contains methods)
```

Unions list types like `int` and `string`. To require methods, list the methods in the interface body. Section 8 covers that.

## 4 Built-in constraints

Three ready-made constraints cover most code. Their type sets are nested: each one is inside the one before it, and each step inward allows the body more operations.

![Type sets of the built-in constraints](assets/golang-generics-tutorial/constraint-rings.svg)

### 4.1 `any`

`any` allows every type. It is an alias for `interface{}`, added in Go 1.18. Use it when the body only stores and moves values without looking inside them: containers, functions that transform slices, and channel helpers.

### 4.2 `comparable`

`comparable` is built into the language. Its type set is every type that supports `==` and `!=`. You need it whenever the body compares values of type `T` or uses them as map keys:

```go
func Contains[T comparable](xs []T, target T) bool {
    for _, x := range xs {
        if x == target {
            return true
        }
    }
    return false
}
```

Booleans, numbers, strings, pointers, channels, and interface types are comparable. Structs and arrays are comparable when all their fields or elements are. Slices, maps, and functions are not, so `Contains` rejects a `[][]int` with `[]int does not satisfy comparable`.

> [!WARNING]
> Since Go 1.20, `any` and other interface types satisfy `comparable`, so `Contains` accepts a `[]any`. When both interface values hold slices, the comparison panics at run time:
>
> ```go
> var a, b any = []int{1}, []int{1}
> Contains([]any{a}, b) // panic: runtime error: comparing uncomparable type []int
> ```
>
> A `map[any]bool` panics the same way on such a key. Generics add no new kind of failure here.

### 4.3 `cmp.Ordered`

`cmp.Ordered` is in the `cmp` package, added in Go 1.21. Its type set is every type that supports `<`, `<=`, `>`, and `>=`: integers, floats, and strings. Its definition:

```go
type Ordered interface {
    ~int | ~int8 | ~int16 | ~int32 | ~int64 |
        ~uint | ~uint8 | ~uint16 | ~uint32 | ~uint64 | ~uintptr |
        ~float32 | ~float64 |
        ~string
}
```

Every entry has `~`, so defined types like `Celsius` and `time.Duration` satisfy it.

```go
func Max[T cmp.Ordered](a, b T) T {
    if a > b {
        return a
    }
    return b
}
```

Go 1.21 also added the built-in functions `min` and `max`, so real code does not need this function. It is here because it is the shortest function that needs `<` or `>`.

The same package has two generic helpers built on `Ordered`: `cmp.Compare(a, b)` returns -1, 0, or +1, and `cmp.Less(a, b)` reports `a < b`. Section 6.6 passes `cmp.Less` as a value.

Older code often imports `golang.org/x/exp/constraints` for `constraints.Ordered`, `constraints.Integer`, and `constraints.Float`. That package existed before `cmp`. In new code, use `cmp.Ordered`, and when you need a narrower set such as only integers, write the union yourself.

## 5 More than one type parameter

A function can have several type parameters, separated by commas. `Map` applies a function to every element of a slice and collects the results:

```go
func Map[T, U any](xs []T, f func(T) U) []U {
    out := make([]U, 0, len(xs))
    for _, x := range xs {
        out = append(out, f(x))
    }
    return out
}
```

`[T, U any]` is short for `[T any, U any]`. `T` is the element type of the input slice and `U` is the element type of the output slice. They are independent, so they can be the same type or different types:

```go
names := []string{"go", "rust", "zig"}
lengths := Map(names, func(s string) int { return len(s) })
// lengths is []int{2, 4, 3}
```

Type parameters can have different constraints. `Keys` returns the keys of any map:

```go
func Keys[K comparable, V any](m map[K]V) []K {
    keys := make([]K, 0, len(m))
    for k := range m {
        keys = append(keys, k)
    }
    return keys
}
```

`K` must be `comparable`, because Go only allows comparable types as map keys. With `K any`, the compiler reports `invalid map key type K (missing comparable constraint)`. `V` can be anything.

`Reduce` combines a slice into one value. The accumulator type `A` is separate from the element type `T`, so you can, for example, add up the lengths of a slice of strings:

```go
func Reduce[T, A any](xs []T, init A, step func(A, T) A) A {
    acc := init
    for _, x := range xs {
        acc = step(acc, x)
    }
    return acc
}

totalLen := Reduce(names, 0, func(n int, s string) int { return n + len(s) })
// totalLen is 9
```

In each of these functions, every type parameter links at least two places in the signature. In `Map`, `T` links the input slice to the input of `f`, and `U` links the output of `f` to the result. Section 12 uses this as a test for whether a type parameter is needed at all.

## 6 Generic types

### 6.1 Declaring a generic type

Types can have type parameters too. Here is a stack that can hold any element type:

```go
type Stack[T any] struct {
    items []T
}
```

The type parameter list comes right after the type name, as it does after a function name. Any kind of type declaration can be generic:

```go
type Pair[K comparable, V any] struct {
    Key K
    Val V
}

type Set[T comparable] map[T]struct{}

type Predicate[T any] func(T) bool
```

Using a generic type always requires type arguments. Go does not infer them for types, not even from a composite literal:

```go
var s Stack[int]               // fine
var s Stack                    // cannot use generic type Stack[T any] without instantiation
s := Stack{items: []int{1, 2}} // same error
```

### 6.2 Methods on generic types

A method on a generic type repeats the type parameter names in the receiver, without constraints. The constraints come from the type declaration.

```go
func (s *Stack[T]) Push(v T) {
    s.items = append(s.items, v)
}

func (s *Stack[T]) Pop() (T, bool) {
    if len(s.items) == 0 {
        var zero T
        return zero, false
    }
    last := s.items[len(s.items)-1]
    s.items = s.items[:len(s.items)-1]
    return last, true
}

func (s *Stack[T]) Len() int {
    return len(s.items)
}
```

The names in the receiver are local to each method. `func (s *Stack[E]) Push(v E)` is also valid, although using the same name everywhere is easier to read. If a method does not use the type parameter, you can write `_`: `func (s *Stack[_]) Len() int`.

Once instantiated, the stack works like any other type:

```go
var undo Stack[string]
undo.Push("type hello")
undo.Push("delete word")

action, ok := undo.Pop() // "delete word", true
```

`action` is a `string`, not an `any`, so no type assertion is needed.

### 6.3 The zero value of `T`

`Pop` on an empty stack has to return some value of type `T`. The obvious attempt does not compile:

```go
return nil, false // cannot use nil as T value in return statement
```

`T` might be `int`, and `nil` is not a valid `int`. To get the zero value of whatever `T` is, declare a variable and leave it unassigned:

```go
var zero T
return zero, false
```

For `Stack[int]` this returns `0`, for `Stack[string]` it returns `""`, and for `Stack[*User]` it returns `nil`. You may also see `*new(T)` used as an expression with the same value.

### 6.4 Each instantiation is a separate type

`Stack[int]` and `Stack[string]` are two unrelated types. So are `Stack[int]` and `Stack[any]`, even though an `int` can be stored in an `any`:

```go
var a Stack[int]
var b Stack[any] = a
// cannot use a (variable of struct type Stack[int]) as Stack[any] value in variable declaration
```

This is the same rule that stops a `[]int` from being used as a `[]any`. An `int` and an `any` are stored differently in memory, so turning one stack into the other would mean converting every element, and Go never does that implicitly. If you need one stack that holds values of different types, instantiate it with an interface type, such as `Stack[any]` or `Stack[Shape]`.

### 6.5 Constructor functions

A type that contains a map needs the map created before use, so it usually comes with a constructor. Here is a cache that is safe to use from several goroutines:

```go
type Cache[K comparable, V any] struct {
    mu   sync.Mutex
    data map[K]V
}

func NewCache[K comparable, V any]() *Cache[K, V] {
    return &Cache[K, V]{data: make(map[K]V)}
}

func (c *Cache[K, V]) Get(key K) (V, bool) {
    c.mu.Lock()
    defer c.mu.Unlock()
    v, ok := c.data[key]
    return v, ok
}

func (c *Cache[K, V]) Set(key K, value V) {
    c.mu.Lock()
    defer c.mu.Unlock()
    c.data[key] = value
}
```

`NewCache` takes no arguments, so there is nothing to infer the type arguments from (section 7.3). The caller writes them:

```go
sessions := NewCache[string, int]()
sessions.Set("alice", 42)
id, ok := sessions.Get("alice") // 42, true
```

Before generics, a cache like this stored values as `any`, and every `Get` needed a type assertion such as `v.(int)`.

### 6.6 Ordering elements: a constraint or a function

A priority queue has to order its elements. `cmp.Ordered` gives `<` for numbers and strings, but a constraint cannot say "order tasks by their `Priority` field". A constraint only describes which types are allowed and which built-in operations they have. When the order depends on the caller, take a comparison function and store it in the type:

```go
type Heap[T any] struct {
    items []T
    less  func(a, b T) bool
}

func NewHeap[T any](less func(a, b T) bool) *Heap[T] {
    return &Heap[T]{less: less}
}

func (h *Heap[T]) Len() int { return len(h.items) }

func (h *Heap[T]) Push(v T) {
    h.items = append(h.items, v)
    i := len(h.items) - 1
    for i > 0 {
        parent := (i - 1) / 2
        if !h.less(h.items[i], h.items[parent]) {
            break
        }
        h.items[i], h.items[parent] = h.items[parent], h.items[i]
        i = parent
    }
}

func (h *Heap[T]) Pop() (T, bool) {
    if len(h.items) == 0 {
        var zero T
        return zero, false
    }
    top := h.items[0]
    last := len(h.items) - 1
    h.items[0] = h.items[last]
    h.items = h.items[:last]
    for i := 0; ; {
        best, l, r := i, 2*i+1, 2*i+2
        if l < last && h.less(h.items[l], h.items[best]) {
            best = l
        }
        if r < last && h.less(h.items[r], h.items[best]) {
            best = r
        }
        if best == i {
            break
        }
        h.items[i], h.items[best] = h.items[best], h.items[i]
        i = best
    }
    return top, true
}
```

The heap code never looks inside a `T`. It only stores, swaps, and passes values to `less`, so `T any` is enough. The caller decides what "less" means:

```go
type Task struct {
    Name     string
    Priority int
}

tasks := NewHeap(func(a, b Task) bool { return a.Priority < b.Priority })
tasks.Push(Task{"deploy", 2})
tasks.Push(Task{"page on-call", 0})
next, _ := tasks.Pop() // {page on-call 0}

maxInts := NewHeap(func(a, b int) bool { return a > b }) // largest on top
```

`NewHeap` infers `T` from the parameter types of the function literal. For types that already have `<`, a second constructor builds `less` from the constraint:

```go
func NewMinHeap[T cmp.Ordered]() *Heap[T] {
    return NewHeap(cmp.Less[T])
}

minInts := NewMinHeap[int]()
```

`cmp.Less[T]` is a `func(x, y T) bool`, which matches the `less` parameter, so `NewHeap` infers its own `T` from it. The standard library splits the same way: `slices.Sort` requires `cmp.Ordered`, and `slices.SortFunc` takes a comparison function. Section 8.3 shows a third design, a constraint that requires a `Compare` method.

### 6.7 Generic methods (Go 1.27)

Since Go 1.27 a method can declare its own type parameters, in square brackets after the method name. The receiver's type parameters stay available. This `Map` turns a `Stack[T]` into a `Stack[U]`:

```go
func (s *Stack[T]) Map[U any](f func(T) U) *Stack[U] {
    out := &Stack[U]{}
    for _, v := range s.items {
        out.Push(f(v))
    }
    return out
}

var langs Stack[string]
langs.Push("go")
langs.Push("rust")
lengths := langs.Map(func(s string) int { return len(s) }) // *Stack[int] holding 2, 4
```

The compiler infers `U` from the argument, as it does for a function. Like a generic function, a generic method must be instantiated before it is used as a value:

```go
m := langs.Map      // cannot use generic function langs.Map without instantiation
m := langs.Map[int] // func(func(string) int) *Stack[int]
```

Generic methods have no part in interfaces. An interface method cannot declare type parameters (`interface method must have no type parameters`), and a generic method never satisfies an interface method, even when one instantiation has the right signature:

```go
type IntMapper interface {
    Map(f func(string) int) *Stack[int]
}

var _ IntMapper = &langs
// *Stack[string] does not implement IntMapper (wrong type for method Map)
//     have Map[U any](func(string) U) *Stack[U]
//     want Map(func(string) int) *Stack[int]
```

The reason is how Go compiles generic code (section 11): every instantiation is generated when the program is built. A call through an interface can reach a method defined in any package, with any type argument. The compiler cannot know that set while building, so it cannot generate the code ahead of time.

> [!NOTE]
> Before Go 1.27 this was `syntax error: method must have no type parameters`, so older code writes these as package-level functions, such as `func MapStack[T, U any](s *Stack[T], f func(T) U) *Stack[U]`. A module whose `go.mod` says `go 1.26` or lower still gets an error: `generic method requires go1.27 or later`.

### 6.8 Generic type aliases (Go 1.24)

A type alias gives an existing type a second name. It does not create a new type. Since Go 1.24, an alias can have type parameters:

```go
type Set[T comparable] = map[T]struct{}

s := Set[string]{"go": {}} // s has type map[string]struct{}
```

Aliases are mostly useful when you move a type from one package to another and want old code to keep compiling. For your own new types, use a normal type declaration, which lets you add methods.

## 7 How type inference works

### 7.1 Inferring from the arguments

For each argument whose parameter type mentions a type parameter, the compiler matches the argument's type against the parameter's type, part by part. For `Map(names, fn)`:

- `names` is a `[]string` and the parameter is `[]T`, so `T` is `string`.
- `fn` is a `func(string) int` and the parameter is `func(T) U`, so `T` is `string` again, and `U` is `int`.

The two answers for `T` agree, so inference succeeds. If they disagree, the call does not compile:

```go
var c Celsius = 30
var f float64 = 25
Max(c, f)
// cannot use f (variable of type float64) as Celsius value in argument to Max
```

The first argument fixed `T` as `Celsius`, and a `float64` is not a `Celsius`. Go does not pick a common type for you. Convert one argument yourself: `Max(c, Celsius(f))`.

### 7.2 Untyped constants

A constant like `40` or `2.5` has no fixed type until it is used. When an untyped constant is passed for a type parameter, and another argument has a real type, the real type wins:

```go
Max(c, 40) // T is Celsius, and 40 becomes Celsius(40)
```

When all the arguments for a type parameter are untyped constants, Go (since 1.21) chooses the type the same way it would for an expression such as `1 + 2.5`. `Max(1, 2.5)` therefore infers `float64` and returns `2.5`.

### 7.3 What inference cannot see

Inference looks only at the arguments of the call and at the constraints (section 7.5). It never looks at where the result goes:

```go
func Zero[T any]() T {
    var zero T
    return zero
}

var n int = Zero() // in call to Zero, cannot infer T
n := Zero[int]()   // fine
```

`Zero` has no arguments, so the compiler has nothing to match. The fact that the result is stored in an `int` variable does not count. You must write the type argument.

`errors.AsType` (Go 1.26) is a standard library function of this kind. It is declared as `func AsType[E error](err error) (E, bool)`, and `E` appears only in the results, so every call writes it:

```go
if pe, ok := errors.AsType[*fs.PathError](err); ok {
    fmt.Println(pe.Path)
}
```

### 7.4 Supplying some type arguments

Type arguments are matched to type parameters in order. You may supply the first few and let inference find the rest. `Convert` changes a slice of one number type into another:

```go
func Convert[To, From Number](xs []From) []To {
    out := make([]To, len(xs))
    for i, x := range xs {
        out[i] = To(x)
    }
    return out
}

cents := []int{499, 1250}
asFloats := Convert[float64](cents) // To is float64 (given), From is int (inferred)
```

`To` appears only in the result, so inference can never find it. `From` appears in the argument. Because `To` comes first in the list, the caller can supply it alone. If the order were `[From, To Number]`, the caller would have to write both: `Convert[int, float64](cents)`.

> [!TIP]
> Put the type parameters that cannot be inferred first in the list, so callers can supply only those.

Partial type arguments work only in a call. `f := Convert[float64]` does not compile, because nothing tells the compiler what `From` is.

### 7.5 Inferring from a constraint

Here is a function that multiplies every element of a slice:

```go
func Scale[E Number](s []E, factor E) []E {
    out := make([]E, len(s))
    for i, v := range s {
        out[i] = v * factor
    }
    return out
}
```

It works for `[]float64`. Now suppose your code defines a named slice type with a method:

```go
type Prices []float64

func (p Prices) Total() float64 {
    var t float64
    for _, x := range p {
        t += x
    }
    return t
}
```

```go
p := Prices{10, 20}
Scale(p, 2).Total()
// Scale(p, 2).Total undefined (type []float64 has no field or method Total)
```

The compiler matched `Prices` against `[]E`. The underlying type of `Prices` is `[]float64`, so `E` is `float64`, and the result type `[]E` is plain `[]float64`. The `Prices` type, and its `Total` method, were lost.

The fix is to add a type parameter for the slice type itself:

```go
func Scale[S ~[]E, E Number](s S, factor E) S {
    out := make(S, len(s))
    for i, v := range s {
        out[i] = v * factor
    }
    return out
}
```

`S ~[]E` means "`S` is any type whose underlying type is a slice of `E`". Inference now runs in steps:

![Inferring S and E for Scale(p, 2)](assets/golang-generics-tutorial/scale-inference.svg)

Step 2 is the new part: it finds one type parameter, `E`, from another type parameter's constraint. The result type is `S`, which is `Prices`, so `Scale(p, 2).Total()` compiles and returns `60`.

The `slices` package uses this form in almost every function. For example, `slices.Clone` is declared as `func Clone[S ~[]E, E any](s S) S`.

### 7.6 Assigning a generic function to a function type

There is one case where the destination does help. When an uninstantiated generic function is assigned to a target whose function type is known, the compiler infers the type arguments from that function type. Since Go 1.21 this works for variables, return values, and function arguments. Go 1.27 extends it to every assignment, including struct fields, slice and map elements in composite literals, and channel sends:

```go
var sumFloats func([]float64) float64 = Sum // T is float64

ops := map[string]func([]int) int{
    "sum": Sum, // T is int (Go 1.27)
}
```

This works because `Sum` is not being called here. The compiler matches the function's own type against the target type. It still does not use the destination of a call's result, as section 7.3 showed.

## 8 Constraints that require methods

### 8.1 A constraint made of methods

So far the constraints have listed types. A constraint can also list methods, like a normal interface. This function joins anything that can describe itself as a string:

```go
func JoinAll[T fmt.Stringer](xs []T, sep string) string {
    parts := make([]string, len(xs))
    for i, x := range xs {
        parts[i] = x.String()
    }
    return strings.Join(parts, sep)
}
```

```go
type Level int

func (l Level) String() string {
    switch l {
    case 0:
        return "debug"
    case 1:
        return "info"
    case 2:
        return "warn"
    }
    return "error"
}

levels := []Level{0, 2, 3}
fmt.Println(JoinAll(levels, ", ")) // debug, warn, error
```

You could write a non-generic version, `func JoinAll(xs []fmt.Stringer, sep string) string`. The difference shows up at the call site. A `[]Level` is not a `[]fmt.Stringer`, so a caller of the non-generic version must first copy the levels into a new `[]fmt.Stringer`. The generic version accepts `[]Level` directly. Inside the generic body, each `x` still has type `Level`, not an interface type.

### 8.2 Types and methods in one constraint

A constraint can list both types and methods. Each line in the interface is a separate requirement, and a type must meet all of them:

```go
type IntStringer interface {
    ~int
    String() string
}
```

A type is in this type set only if its underlying type is `int` and it has a `String() string` method. `Level` qualifies. Plain `int` does not, because it has no methods: `int does not satisfy IntStringer (missing method String)`.

Because every type in the set is an integer with a `String` method, the body can use both integer operators and the method:

```go
func Next[T IntStringer](x T) string {
    return (x + 1).String()
}

Next(Level(0)) // "info"
```

### 8.3 Constraints with their own type parameters

A constraint is an interface, and interfaces can be generic. This lets a constraint mention another type parameter:

```go
type Keyed[K comparable] interface {
    Key() K
}

func IndexBy[T Keyed[K], K comparable](items []T) map[K]T {
    m := make(map[K]T, len(items))
    for _, item := range items {
        m[item.Key()] = item
    }
    return m
}
```

Read the signature as: `T` is a type with a `Key` method, `K` is the type that method returns, and `K` can be a map key.

```go
type User struct {
    Email string
    Name  string
}

func (u User) Key() string { return u.Email }

byEmail := IndexBy([]User{{Email: "ann@example.com", Name: "Ann"}})
// byEmail has type map[string]User
```

Inference finds both type arguments from one slice. The argument gives `T = User`. The constraint `Keyed[K]` requires a method `Key() K`, and `User.Key` returns `string`, so `K = string`.

A type parameter can also appear in its own constraint. This is how you say "`T` must be able to compare itself with another `T`":

```go
type Comparer[T any] interface {
    Compare(other T) int
}

func MaxOf[T Comparer[T]](xs []T) T {
    best := xs[0]
    for _, x := range xs[1:] {
        if x.Compare(best) > 0 {
            best = x
        }
    }
    return best
}
```

```go
type Version struct{ Major, Minor int }

func (v Version) Compare(o Version) int {
    if v.Major != o.Major {
        return v.Major - o.Major
    }
    return v.Minor - o.Minor
}

MaxOf([]Version{{1, 4}, {2, 0}, {1, 9}}) // {2 0}
```

`T Comparer[T]` means `Version` must have `Compare(other Version) int`. A method `Compare(other any) int` would not match.

> [!NOTE]
> Since Go 1.26 a generic type may also refer to itself in its own type parameter list, so `type Comparer[T Comparer[T]] interface { Compare(other T) int }` compiles. Before Go 1.26 it did not.

### 8.4 Methods with pointer receivers

Suppose you want to parse a list of strings into values, and each value type knows how to parse itself:

```go
type Setter interface {
    Set(raw string) error
}

type Port struct {
    Number int
}

func (p *Port) Set(raw string) error {
    n, err := strconv.Atoi(raw)
    p.Number = n
    return err
}
```

`Set` has a pointer receiver, because it must change the `Port`. A first attempt at the generic function:

```go
func ParseAll[T Setter](raws []string) ([]T, error) {
    out := make([]T, len(raws))
    for i, raw := range raws {
        if err := out[i].Set(raw); err != nil {
            return nil, err
        }
    }
    return out, nil
}
```

`ParseAll[Port]` does not compile: `Port does not satisfy Setter (method Set has pointer receiver)`. The `Set` method belongs to `*Port`, not `Port`.

> [!WARNING]
> `ParseAll[*Port]` compiles and then panics. `make([]T, n)` with `T = *Port` creates a slice of `nil` pointers, and `Set` writes through `nil`.

The function needs to store `Port` values but call `Set` on `*Port` values. That takes two type parameters, one for the value type and one for its pointer type:

```go
type SetterPtr[T any] interface {
    *T
    Set(raw string) error
}

func ParseAll[T any, PT SetterPtr[T]](raws []string) ([]T, error) {
    out := make([]T, len(raws))
    for i, raw := range raws {
        if err := PT(&out[i]).Set(raw); err != nil {
            return nil, err
        }
    }
    return out, nil
}

ports, err := ParseAll[Port]([]string{"80", "443"})
// ports is []Port{{80}, {443}}
```

Read `SetterPtr[T]` one line at a time. The line `*T` says the type set contains only the pointer type `*T`. The line `Set(raw string) error` says that pointer type must have a `Set` method. So `PT` can only be `*T`, and only when `*T` has `Set`.

![ParseAll with T = *Port versus T = Port and PT = *Port](assets/golang-generics-tutorial/pointer-method-pattern.svg)

In the body, `out` is a `[]T`, so each element is a real `Port` value, not a `nil` pointer. `&out[i]` has type `*T`. The conversion `PT(&out[i])` is allowed because `PT`'s type set contains only `*T`, and the result has the `Set` method.

The caller writes only `ParseAll[Port]`. The compiler infers `PT` from its constraint, the same way it inferred `E` in section 7.5: the only type `SetterPtr[Port]` allows is `*Port`.

## 9 What the body can do with a value of type `T`

Each row applies the rule from section 3.2 to one kind of operation: an operation is allowed only if it is valid for every type in the type set.

| Operation on `x` of type `T` | Allowed when | Example |
| --- | --- | --- |
| Operators such as `+`, `<`, `==` | every type in the set supports the operator | `Sum`, section 3 |
| Conversion `U(x)` | every type in the set converts to `U` | `To(x)` in `Convert`, section 7.4 |
| `len(x)` | every type in the set supports `len` | `~string` and `~[]byte` in one union |
| Indexing `x[i]` | every type supports indexing with the same element type | `~string` and `~[]byte` give a `byte` |
| `range`, `make`, `append` | every type in the set has the same underlying type | `S ~[]E` in `Scale`, section 7.5 |
| Method call `x.M()` | the constraint lists `M` | `x.String()`, section 8.1 |
| Field access `x.f` | never | |
| Type assertion or type switch | never on `x` directly; convert to `any` first | `any(x).(type)` |
| Embedding `T` in a struct | never | |

The conversion row in practice: in `Convert`, `To(x)` compiles because every type in `Number` converts to every other type in `Number`. With a `fmt.Stringer` constraint, `int(x)` fails with `cannot convert x (variable of type T constrained by fmt.Stringer) to type int`, because a struct with a `String` method cannot become an `int`.

Field access is not allowed, even when every type in the set has the field:

```go
type Dog struct{ Name string }
type Cat struct{ Name string }

func NameOf[T Dog | Cat](x T) string {
    return x.Name // x.Name undefined (type T has no field or method Name)
}
```

If you need data from inside a value, require a method in the constraint, such as `GetName() string`.

A type assertion or type switch on `x` fails with `cannot use type assertion on type parameter value x`. Convert the value to `any` first:

```go
func Describe[T any](x T) string {
    switch v := any(x).(type) {
    case int:
        return "an int"
    case string:
        return "the string " + v
    default:
        return "something else"
    }
}
```

This works, but a generic function full of type switches usually wants to be several ordinary functions, or an interface method.

A few more limits. A struct cannot embed a type parameter: `type Wrapper[T any] struct{ T }` fails with `embedded field type cannot be a (pointer to a) type parameter`. A function literal cannot have type parameters, so generic functions and methods are declared at package level. Declaring a non-generic type inside a generic function is allowed, and that type can use `T` in its fields.

## 10 Generics in the standard library

Before writing a generic helper, check whether the standard library already has it.

The `slices` package (Go 1.21) works on slices of any element type: `Contains`, `Index`, `Sort`, `SortFunc`, `BinarySearch`, `Max`, `Min`, `Reverse`, `Compact`, `Equal`, `Clone`, and more. The `maps` package (Go 1.21) has `Clone`, `Copy`, `Equal`, and `DeleteFunc`. The `cmp` package has `Ordered`, `Compare`, and `Less`.

```go
ids := []int{42, 7, 19}
slices.Sort(ids)                         // ids is [7 19 42]
i, found := slices.BinarySearch(ids, 19) // 1, true

counts := map[string]int{"go": 3, "rust": 1}
keys := slices.Sorted(maps.Keys(counts)) // [go rust] (Go 1.23)
```

Other generic APIs:

- `sync/atomic.Pointer[T]` (Go 1.19) is a typed atomic pointer, replacing `atomic.Value` and its type assertions.
- `sync.OnceValue` (Go 1.21) runs a function once and returns its typed result on every later call.
- `errors.AsType[E]` (Go 1.26) is the typed version of `errors.As` (section 7.3).
- `(*rand.Rand).N` in `math/rand/v2` (Go 1.27) is a generic method that returns a random value of the argument's integer type.

The `iter` package (Go 1.23) defines iterators as generic function types:

```go
type Seq[V any] func(yield func(V) bool)
```

A `Seq[V]` is a function that calls `yield` once for each value, and stops early if `yield` returns `false`. Since Go 1.23 a `for range` loop can run over such a function. `maps.Keys` in the example above returns an `iter.Seq[string]`, and `slices.Sorted` collects it into a sorted slice. You can give the `Stack` from section 6 an iterator that walks from top to bottom:

```go
func (s *Stack[T]) All() iter.Seq[T] {
    return func(yield func(T) bool) {
        for i := len(s.items) - 1; i >= 0; i-- {
            if !yield(s.items[i]) {
                return
            }
        }
    }
}

for action := range undo.All() {
    fmt.Println(action)
}
```

## 11 How Go compiles generic code

A compiler has two basic ways to turn a generic function into machine code. C++ templates generate a separate copy for every type argument. That code is fast, but builds are slower and binaries grow. Java generics compile one copy that works on `Object`, and values are boxed into objects. That gives one copy, but it loses type information at run time and pays for boxing.

Go's approach is in between. It groups type arguments by GC shape and compiles one copy per shape. Two types have the same shape when they have the same underlying type, or when both are pointer types. You can see the result in a compiled binary. For a program that calls `Sum` with `int64`, `time.Duration`, `UserID`, and `int`, and `First` with `*User` and `*Order`, the symbol table (`go tool nm`) contains:

```text
main.Sum[go.shape.int64]
main.Sum[go.shape.int]
main.First[go.shape.*uint8]
```

`int64`, `time.Duration`, and `UserID` share one copy because their underlying type is `int64`. `int` gets its own copy, even though it is also 8 bytes on a 64-bit machine, because it is a different underlying type. All pointer types share one copy.

![One compiled copy per GC shape](assets/golang-generics-tutorial/shape-stencils.svg)

A shared copy sometimes needs to know the real type argument. For example, it may need to convert a `T` to an interface, or call a method on it. So every call also passes a hidden argument called a dictionary, which holds that information: type descriptors and the addresses of the methods to call.

This design has practical effects:

- Values of type `T` are not boxed. `Sum[int]` adds real `int` values, so generic code is usually faster than the `[]any` version from section 1.
- Calling a method on `T` goes through the dictionary. When `T` is a pointer or interface type, this can be slower than calling the same method through a plain interface, and it can stop the compiler from inlining the call. Generic code is not automatically faster than interface code.
- The Go team treats the grouping as an implementation detail and may change it. If a generic function is on a hot path, benchmark it rather than reasoning from the rules above.

## 12 When to use generics

Start with concrete code. When a second type needs exactly the same code, generics become worth considering. Writing generic code for a single type adds type parameters that mean nothing to the reader.

Generics fit when the code is the same for every type and only the type of the data changes. Containers such as stacks, heaps, caches, and sets are the clearest case. So are helpers that work on slices, maps, and channels, and any function where the caller should get back the same type they passed in.

Interfaces fit when different types need to do different things. If circles and squares each compute their area in their own way, that is an interface with an `Area` method. Interfaces are also the right choice when one slice must hold values of different types, because a generic slice holds only one type per instantiation. And they are the right choice when code outside your package supplies new types while the program runs, such as plugins or handlers registered at startup.

To check whether a type parameter is needed, count the places in the signature that use it. In `func Print[T any](x T)`, `T` appears once, and `func Print(x any)` behaves the same for every caller, so the non-generic version is better. In `func First[T any](xs []T) T`, `T` links the slice to the result, and removing it would force callers to use a type assertion.

A generic function whose body is mostly a type switch over `any(x)` is a sign that the code does not treat all types the same way. Write separate functions, or use an interface with a method.

## 13 Common compiler errors

| Error message | Cause | Fix |
| --- | --- | --- |
| `operator + not defined on x (variable of type T constrained by any)` | The constraint does not guarantee the operation for every type. | Use a narrower constraint, such as a union with `~` or `cmp.Ordered`. |
| `X does not satisfy C (possibly missing ~ for float64 in C)` | `X` is a defined type and the union lists exact types. | Add `~` to the types in the constraint. |
| `[]int does not satisfy comparable` | The type argument cannot be compared with `==`. | Use a comparable type, or change the function so it does not compare. |
| `invalid operation: x == target (incomparable types in type set)` | The body uses `==` and the constraint is `any`. | Constrain the type parameter with `comparable`. |
| `in call to F, cannot infer T` | `T` appears only in the result, or in no argument. | Write the type argument: `F[int]()`. |
| `cannot use f (variable of type float64) as Celsius value in argument to Max` | Two arguments gave different types for the same type parameter. | Convert one argument to the other's type. |
| `cannot use generic function F without instantiation` | A generic function or method was used as a value before its types were known. | Instantiate it (`F[int]`), or assign it to a target with a function type. |
| `cannot use generic type Stack[T any] without instantiation` | A generic type was used without type arguments. | Write them: `Stack[int]`. |
| `cannot use nil as T value in return statement` | `nil` is not valid for every possible `T`. | Declare `var zero T` and return `zero`. |
| `cannot use type Number outside a type constraint: interface contains type constraints` | An interface with a union was used as a variable or parameter type. | Use it only in square brackets, or use a method-only interface for values. |
| `cannot use io.Reader in union (io.Reader contains methods)` | A union listed an interface that has methods. | List methods in the interface body instead of in a union. |
| `invalid map key type K (missing comparable constraint)` | A type parameter used as a map key is constrained by `any`. | Constrain it with `comparable`. |
| `Port does not satisfy Setter (method Set has pointer receiver)` | Only `*Port` has the method the constraint requires. | Use the two-parameter pointer pattern from section 8.4. |
| `x.Name undefined (type T has no field or method Name)` | Fields cannot be accessed on a type parameter. | Add a method to the constraint and call it. |
| `interface method must have no type parameters` | An interface method declared its own type parameters. | Interface methods cannot be generic. Put the type parameter on the interface type, or use a concrete type. |
| `does not implement I (wrong type for method M)` with `have M[U any](...)` | A generic method was expected to satisfy an interface method. | Generic methods never implement interface methods. Add a non-generic method with the exact signature. |
| `generic method requires go1.27 or later` | The module's `go.mod` sets a language version below 1.27. | Raise the `go` line in `go.mod` to `1.27`, or use a package-level generic function. |

## 14 Exercises

1. Write `Filter`, which returns the elements of a slice for which `keep` returns `true`: `func Filter[T any](xs []T, keep func(T) bool) []T`.
2. This function does not compile. Explain why, and fix it.

   ```go
   func Last[T any](xs []T) T {
       if len(xs) == 0 {
           return nil
       }
       return xs[len(xs)-1]
   }
   ```

3. Given `type Score int` and `Max` from section 4.3, which of these calls compile? `Max(Score(3), 5)`, `Max(Score(3), int(5))`, `Max(3, 5.5)`.
4. Add `Add` and `Has` methods to `type Set[T comparable] map[T]struct{}`.
5. Why must `Keys` in section 5 use `K comparable` instead of `K any`, even though its body never uses `==`?
6. This function does not compile. Explain why, and fix it.

   ```go
   func Index[T any](xs []T, target T) int {
       for i, x := range xs {
           if x == target {
               return i
           }
       }
       return -1
   }
   ```

7. Write `GroupBy`, which groups the elements of a slice by a key: `func GroupBy[T any, K comparable](xs []T, key func(T) K) map[K][]T`. Group `[]string{"go", "zig", "rust", "c"}` by length.
8. Using `Heap` from section 6.6, write `TopK[T any](xs []T, k int, less func(a, b T) bool) []T`, which returns the `k` largest elements, largest first, in O(n log k) time.
9. In Go 1.27, `Stack[T]` has the generic method `Map[U any]` from section 6.7. Can a `*Stack[string]` be stored in a variable of type `interface{ Map(func(string) int) *Stack[int] }`? Why?

### Solutions

1. Build a new slice and append the elements to keep:

   ```go
   func Filter[T any](xs []T, keep func(T) bool) []T {
       var out []T
       for _, x := range xs {
           if keep(x) {
               out = append(out, x)
           }
       }
       return out
   }
   ```

2. `nil` is not a valid value for every `T`; if `T` is `int`, returning `nil` makes no sense. Return the zero value instead, and also report whether a value was found:

   ```go
   func Last[T any](xs []T) (T, bool) {
       if len(xs) == 0 {
           var zero T
           return zero, false
       }
       return xs[len(xs)-1], true
   }
   ```

3. `Max(Score(3), 5)` compiles: `T` is `Score` and the untyped constant `5` becomes a `Score`. `Max(Score(3), int(5))` does not compile, because the arguments give `T` two different types. `Max(3, 5.5)` compiles with `T = float64` and returns `5.5`.
4. The methods use the map directly. A map type's methods do not need a pointer receiver to add entries:

   ```go
   type Set[T comparable] map[T]struct{}

   func (s Set[T]) Add(v T) { s[v] = struct{}{} }

   func (s Set[T]) Has(v T) bool {
       _, ok := s[v]
       return ok
   }
   ```

5. The parameter type `map[K]V` is only valid when `K` is comparable, because Go compares keys to look them up. The compiler checks the signature against the constraint just as it checks the body.
6. `any` includes slices, maps, and functions, which do not support `==`, so the compiler reports `invalid operation: x == target (incomparable types in type set)`. Change the constraint to `T comparable`. The standard library version is `slices.Index`.
7. Append each element to the slice for its key. A missing key reads as a `nil` slice, and `append` to `nil` works:

   ```go
   func GroupBy[T any, K comparable](xs []T, key func(T) K) map[K][]T {
       groups := make(map[K][]T)
       for _, x := range xs {
           k := key(x)
           groups[k] = append(groups[k], x)
       }
       return groups
   }

   byLen := GroupBy([]string{"go", "zig", "rust", "c"}, func(s string) int { return len(s) })
   // map[1:[c] 2:[go] 3:[zig] 4:[rust]]
   ```

8. Keep a heap of at most `k` elements with the smallest of them on top. When it grows past `k`, pop the smallest. At the end it holds the `k` largest, and popping returns them smallest first, so fill the result from the back:

   ```go
   func TopK[T any](xs []T, k int, less func(a, b T) bool) []T {
       h := NewHeap(less)
       for _, x := range xs {
           h.Push(x)
           if h.Len() > k {
               h.Pop()
           }
       }
       out := make([]T, h.Len())
       for i := len(out) - 1; i >= 0; i-- {
           out[i], _ = h.Pop()
       }
       return out
   }

   TopK([]int{5, 1, 9, 3, 7}, 2, cmp.Less[int]) // [9 7]
   ```

9. No. A generic method never satisfies an interface method, even though `Map[int]` has the signature the interface asks for. The compiler reports `*Stack[string] does not implement ... (wrong type for method Map)`. Interface calls can reach any type in any package, and the compiler cannot generate `Map` for every type argument such a call might use.

## Summary

The syntax in one place:

```go
// Generic function: type parameters in square brackets, each with a constraint.
func Map[T, U any](xs []T, f func(T) U) []U

// Calls: type arguments inferred, or written out.
Map(names, strings.ToUpper)
Map[string, string](names, strings.ToUpper)

// Named constraint: a union of types. ~ includes defined types.
type Number interface{ ~int | ~int64 | ~float64 }

// Constraint with a method, and with a type and a method together.
func JoinAll[T fmt.Stringer](xs []T, sep string) string
type IntStringer interface{ ~int; String() string }

// Generic type, a method on it, and a generic method (Go 1.27).
type Stack[T any] struct{ items []T }
func (s *Stack[T]) Push(v T)
func (s *Stack[T]) Map[U any](f func(T) U) *Stack[U]

// A generic type always takes written type arguments.
var s Stack[int]

// Zero value of T.
var zero T

// Keep the caller's named slice type: S is the slice, E its element.
func Scale[S ~[]E, E Number](s S, factor E) S

// Call a pointer-receiver method while storing values of T.
func ParseAll[T any, PT interface{ *T; Set(string) error }](raws []string) ([]T, error)

// Type switch on a value of type T.
switch v := any(x).(type) { /* ... */ }
```

The rules:

- A constraint is an interface that describes a type set. The body may use only operations that every type in that set supports. The compiler checks the body once against the constraint, and each call's type argument against the constraint.
- In a union, `float64` means exactly `float64`, while `~float64` means every type whose underlying type is `float64`. Constraints meant for others should use `~`.
- `any`, `comparable`, and `cmp.Ordered` are nested type sets, and each narrower one allows more operations. Comparing interface values under `comparable` can still panic at run time.
- Inference uses the arguments and the constraints, never the destination of a call's result. Put type parameters that cannot be inferred first.
- Generic types need type arguments wherever they are used. Each instantiation is a separate type.
- When the order or behavior depends on the caller, store a function such as `less func(a, b T) bool`. Use `cmp.Ordered` when built-in `<` is enough.
- Since Go 1.27 methods can declare type parameters, but generic methods never implement interface methods, and interface methods cannot be generic.
- Pointer-receiver methods need the `[T any, PT interface{ *T; M() }]` pattern.
- Go compiles one copy of a generic function per GC shape and passes a dictionary with the real type's details. Generic code avoids boxing, but it is not automatically faster than interface code.
- Use generics when only the type of the data changes, interfaces when behavior changes, and concrete code when there is one type.
