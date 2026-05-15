# Design Patterns in Go - Staff-Level Tutorial

A pattern is just a **recurring shape in a class diagram**. If you can recognize the
shape, you've recognized the pattern. Once you've seen "*implements `I` and holds
an `I`*" enough times, your eyes catch Decorator before the code finishes
loading.

This note teaches patterns the way an experienced reviewer reads code: starting
from the **structural fingerprint** (the UML skeleton), then naming what that
shape unlocks, then collapsing it to idiomatic Go.

---

## 1. The Structural Fingerprint Framework

Almost every pattern can be reduced to three questions:

1. **Does the wrapper share an interface with the wrapped?** (same shape vs. translation)
2. **What does it hold a reference to?** (same interface, different interface, list, nothing)
3. **What does it return?** (the wrapped result, a new state, self, a clone)

Memorize this table. It is the entire pattern catalog compressed into 12 lines:

| Recognition rule (skeleton) | Pattern |
|---|---|
| `Wrapper implements I` **AND** `holds I` **AND** delegates | **Decorator** |
| `Wrapper implements I` **AND** `holds I` **AND** *gates* the call (auth, lazy, remote, cache) | **Proxy** |
| `Wrapper implements I` **AND** `holds I` **AND** *may stop* the chain | **Chain of Responsibility** |
| `Wrapper implements I` **AND** `holds []I` | **Composite** (aggregate) or **Observer** (broadcast) |
| `Wrapper implements I` **AND** `holds J` (different type) | **Adapter** |
| `Abstraction holds Impl` where both are interfaces with their own subclasses | **Bridge** |
| `func New(...) I` (returns interface, hides concrete) | **Factory Method** |
| `interface Factory { NewA() A; NewB() B }` (returns *multiple* interfaces) | **Abstract Factory** |
| `func(*T) Option` applied in `New(opts ...Option)` | **Builder** (functional options) |
| `interface { Clone() Same }` (method returns same type) | **Prototype** |
| Method `Op() State` returns **next state** of same interface | **State** |
| `Context holds Strategy` where Strategy has *one* method | **Strategy** |
| `Skeleton method calls injected hooks` | **Template Method** |
| `Node.Accept(v Visitor)` calls back `v.VisitConcrete(this)` (double dispatch) | **Visitor** |
| `Peers hold *Mediator`, never each other | **Mediator** |
| `Subject holds []Observer`, fires `OnEvent` | **Observer** |
| `interface Command { Execute() }` (request as object) | **Command** |
| `interface Iterator { Next() (T, bool) }` | **Iterator** |
| `Memento` opaque type returned by `Save()`, accepted by `Restore()` | **Memento** |
| `Pool map[Key]*T` returning shared immutable instances | **Flyweight** |
| `sync.Once` + package-level pointer | **Singleton** |
| Single struct holding *N unrelated* subsystem clients | **Facade** |

If you can read code and immediately answer "what does this struct *implement*,
what does it *hold*, what does it *return*?" - patterns become a vocabulary, not
a memorization task.

---

## 2. How Go Bends the GoF Book

Several patterns exist primarily because Java/C++ lack features Go has built-in:

| GoF pain point | Go's structural answer | Patterns it collapses |
|---|---|---|
| No multiple inheritance | Embedding + small interfaces | Template Method, Decorator |
| Verbose anonymous classes | First-class functions, closures | Command, Strategy, Observer |
| Telescoping constructors | Variadic functional options | Builder |
| Type erasure | Generics (1.18+) + type switches | Visitor (shrinks to type switch) |
| Manual observer wiring | Channels + goroutines | Observer (becomes pub/sub) |

The patterns themselves don't disappear - their *shape* does. A `func` is still a
Strategy; a closure is still a Command. The fingerprint moves from class diagram
to type signature.

```mermaid
flowchart LR
    subgraph Creational["Creational - how objects are made"]
        C1[Singleton]
        C2[Factory Method]
        C3[Abstract Factory]
        C4[Builder]
        C5[Prototype]
    end
    subgraph Structural["Structural - how objects are composed"]
        S1[Adapter]
        S2[Bridge]
        S3[Composite]
        S4[Decorator]
        S5[Facade]
        S6[Flyweight]
        S7[Proxy]
    end
    subgraph Behavioral["Behavioral - how objects collaborate"]
        B1[Chain of Responsibility]
        B2[Command]
        B3[Iterator]
        B4[Mediator]
        B5[Memento]
        B6[Observer]
        B7[State]
        B8[Strategy]
        B9[Template Method]
        B10[Visitor]
    end
```

**Mnemonic:** Creational = *birth*, Structural = *skeleton*, Behavioral = *talk*.

---

# Creational Patterns

Patterns that hide the messy logic of *constructing* objects.

## 3. Singleton

**Skeleton:**

```mermaid
classDiagram
    class Config {
        -instance: *Config $
        -once: sync.Once $
        +Get() *Config $
    }
    note for Config "package-level vars guarded by sync.Once"
```

**Recognition rule:** *Package-level pointer + `sync.Once` that creates it on first
read.*

**What this skeleton buys you:** A guaranteed single instance with lazy, race-free
initialization. The `sync.Once` is the *only* reason to write this in Go - if
you don't need laziness, a plain `var = newConfig()` is the same thing eagerly.

```go
package config

import "sync"

type Config struct{ DSN string; Debug bool }

var (
    once     sync.Once
    instance *Config
)

func Get() *Config {
    once.Do(func() { instance = &Config{DSN: loadDSN(), Debug: loadDebug()} })
    return instance
}
```

**Production callouts**

- `database/sql`'s default driver registry, `expvar.Publish`, `log.Default()` -
  all package-level singletons.
- A Kubernetes controller's `clientset` is *often* singleton-per-process; the
  cost of two informers running side-by-side is real (double watch + cache).

**Failure modes**

- **Test parallelism:** singletons inject global state into `t.Parallel()` and
  corrupt counters / mocks. Default to dependency injection; reach for singleton
  only when "two of these in one process is meaningless or catastrophic"
  (process-wide cache, signal handler, prometheus default registry).
- **Init-order traps:** if `Get()` is called from another package's `init()`,
  the order depends on import graph. Document the dependency explicitly or
  initialize from `main()`.
- **Hidden state for race detector:** if the singleton holds mutable state,
  every reader needs a mutex. The `sync.Once` only protects creation, not use.

**Differs from**

- *Flyweight* - many shared immutables, keyed by identity. Singleton is exactly
  one, keyed by nothing.
- *Monostate* - all instances share the same fields; no enforced uniqueness.
  Rare in Go.

---

## 4. Factory Method

**Skeleton:**

```mermaid
classDiagram
    class Shape {
        <<interface>>
        +Area() float64
    }
    class Circle
    class Square
    Circle ..|> Shape
    Square ..|> Shape
    class NewShape {
        <<function>>
        +NewShape(kind, dim) Shape
    }
    NewShape ..> Circle : creates
    NewShape ..> Square : creates
    NewShape ..> Shape : returns
```

**Recognition rule:** *A function (or method) that **returns an interface**, while
internally choosing a concrete type the caller never names.*

**What this skeleton buys you:** Callers depend only on the interface; the
constructor becomes the single seam where the concrete choice lives. Swap the
implementation behind it (test fake, in-mem variant, sharded version) without
touching call sites.

```go
type Shape interface{ Area() float64 }

type circle struct{ R float64 }
func (c circle) Area() float64 { return math.Pi * c.R * c.R }

type square struct{ Side float64 }
func (s square) Area() float64 { return s.Side * s.Side }

func NewShape(kind string, dim float64) (Shape, error) {
    switch kind {
    case "circle": return circle{R: dim}, nil
    case "square": return square{Side: dim}, nil
    default:       return nil, fmt.Errorf("unknown shape %q", kind)
    }
}
```

**Tip:** In Go, *any function that returns an interface* is already a factory
method. There is no class hierarchy required - Go callers consume the seam, not
the taxonomy.

**Staff-level subtleties**

- Returning a *concrete pointer* (`*circle`) leaks the type and breaks the
  seam. Return the interface even if the package has only one implementation -
  it future-proofs callers.
- String keys are runtime-typed; prefer a typed enum (`type Kind int`) so
  unknown shapes are a compile error, not a 4 AM page.
- For test isolation, factories often take a `clock`, `randSource`, or
  `idGen` so that the seam is also a *time/randomness boundary*.

**Differs from Abstract Factory:** Factory Method returns *one* product. Abstract
Factory returns a *family* (button + menu + dialog) that must be consistent.

---

## 5. Abstract Factory

**Skeleton:**

```mermaid
classDiagram
    class UIFactory {
        <<interface>>
        +NewButton() Button
        +NewMenu() Menu
    }
    class MacFactory
    class WinFactory
    MacFactory ..|> UIFactory
    WinFactory ..|> UIFactory
    class Button { <<interface>> }
    class Menu { <<interface>> }
    MacFactory ..> MacButton : creates
    MacFactory ..> MacMenu : creates
    WinFactory ..> WinButton : creates
    WinFactory ..> WinMenu : creates
    MacButton ..|> Button
    WinButton ..|> Button
    MacMenu ..|> Menu
    WinMenu ..|> Menu
```

**Recognition rule:** *One interface whose methods return **multiple** distinct
product interfaces.* The factory's role is to keep the family **internally
consistent** (no Mac button on a Windows menu).

```go
type Button interface{ Render() string }
type Menu   interface{ Render() string }

type UIFactory interface {
    NewButton() Button
    NewMenu()   Menu
}

type macFactory struct{}
func (macFactory) NewButton() Button { return macButton{} }
func (macFactory) NewMenu()   Menu   { return macMenu{} }

type winFactory struct{}
func (winFactory) NewButton() Button { return winButton{} }
func (winFactory) NewMenu()   Menu   { return winMenu{} }

func FactoryFor(os string) UIFactory {
    if os == "darwin" { return macFactory{} }
    return winFactory{}
}
```

**Production callouts**

- `database/sql` is an abstract factory: a `driver.Driver` returns a `Conn`
  which returns `Stmt`s and `Tx`s. Switch from Postgres to MySQL by swapping
  the driver, and *all* the products switch together.
- Cloud SDK clients (`aws.Config` → `s3.Client` + `ec2.Client` + ...) form a
  loose abstract factory keyed on region/credentials.

**Failure mode:** *open-closed asymmetry.* Adding a new product (a Tooltip) means
modifying *every* factory implementation. Abstract Factory is *closed* to new
products but *open* to new families - the opposite tradeoff from Visitor.

**Differs from**

- *Factory Method* - one product vs. a family.
- *Builder* - Builder produces *one configured* product step-by-step; Abstract
  Factory swaps the whole product line atomically.

---

## 6. Builder

**Skeleton (functional options - the Go-idiomatic form):**

```mermaid
classDiagram
    class Server {
        +Addr: string
        +Timeout: Duration
        +Retries: int
    }
    class Option {
        <<type alias>>
        func(*Server)
    }
    class New {
        <<function>>
        +NewServer(addr, opts...) *Server
    }
    New ..> Server : creates
    New ..> Option : applies
    Option ..> Server : mutates
```

**Recognition rule:** *A variadic `opts ...Option` where `Option = func(*T)`. The
constructor applies each option to a zero-defaulted struct.*

**What this skeleton buys you:** Optional, named, order-independent configuration
without the telescoping-constructor antipattern (`New(a, b, c, d, e, f, g)`) and
without exposing the internal struct fields publicly.

```go
type Server struct {
    Addr    string
    Timeout time.Duration
    Retries int
    TLS     bool
}

type Option func(*Server)

func WithTimeout(d time.Duration) Option { return func(s *Server) { s.Timeout = d } }
func WithRetries(n int) Option           { return func(s *Server) { s.Retries = n } }
func WithTLS()                  Option   { return func(s *Server) { s.TLS = true } }

func NewServer(addr string, opts ...Option) *Server {
    s := &Server{Addr: addr, Timeout: 30 * time.Second, Retries: 1} // defaults
    for _, opt := range opts { opt(s) }
    return s
}

// Usage:
srv := NewServer(":8080", WithTimeout(5*time.Second), WithTLS())
```

**Classic fluent Builder skeleton:**

```mermaid
classDiagram
    class QueryBuilder {
        -table: string
        -where: string
        -limit: int
        +From(t) *QueryBuilder
        +Where(w) *QueryBuilder
        +Limit(n) *QueryBuilder
        +Build() string
    }
    QueryBuilder --> QueryBuilder : returns self
```

**Recognition rule:** *Every mutating method returns `*Self`*. Use this when steps
must be ordered, validated mid-build, or produce intermediate snapshots (SQL
builders, protobuf message builders).

```go
type Query struct{ table, where string; limit int }
func (q *Query) From(t string)  *Query { q.table = t; return q }
func (q *Query) Where(w string) *Query { q.where = w; return q }
func (q *Query) Limit(n int)    *Query { q.limit = n; return q }
func (q *Query) Build() string { /* assemble */ }
```

**Production callouts**

- `google.golang.org/grpc`'s `Dial(opts...)`, `prometheus.NewCounterOpts`,
  `aws-sdk-go-v2`'s `LoadDefaultConfig(opts...)` - all functional options.
- `strings.Builder` is the fluent kind, used purely for performance (no
  allocation per concat).

**Staff-level subtleties**

- Functional options balloon past ~10 knobs. At that point a `Config` struct +
  `NewFromConfig(cfg)` is more honest, and you can validate the whole config
  in one place.
- Options shouldn't panic. Validate at `New` time and return `error`.
- Don't combine the two styles in the same API - pick one. Half-fluent,
  half-option APIs surprise readers.

---

## 7. Prototype

**Skeleton:**

```mermaid
classDiagram
    class Cloneable~T~ {
        <<interface>>
        +Clone() T
    }
    class Document {
        +Title: string
        +Sections: []string
        +Tags: map
        +Clone() *Document
    }
    Document ..|> Cloneable
    Document --> Document : returns deep copy
```

**Recognition rule:** *A method named `Clone()` returning the **same type** as the
receiver.*

**What this skeleton buys you:** Object creation by copy when the object is
expensive to build from scratch but cheap to duplicate (parsed templates, JIT
code, pre-warmed connection objects).

```go
type Document struct {
    Title    string
    Sections []string
    Tags     map[string]string
}

func (d *Document) Clone() *Document {
    cp := *d                                          // shallow header copy
    cp.Sections = append([]string{}, d.Sections...)   // deep copy slice
    cp.Tags     = maps.Clone(d.Tags)                  // deep copy map (Go 1.21+)
    return &cp
}
```

**The deep-copy trap (visual):**

```mermaid
flowchart LR
    A[original] --> M((shared map))
    B[naive clone] --> M
    style M fill:#fdd
```

A naive `cp := *original` copies the *header* of slices/maps but not the
backing storage. Mutations to `clone.Tags["k"]` leak into the original. Decide
explicitly: *deep, shallow, or shared-by-design* - and document it on the
method.

**Production callouts**

- `proto.Clone` (protobuf) - canonical example, used heavily where messages are
  mutated downstream of validation.
- `text/template` parses once, *clones* per request for thread-safe rendering.
- `*time.Time` values; `slices.Clone` (Go 1.21+).

**Differs from Builder:** Builder constructs from a *spec*. Prototype copies from
an *existing instance*.

---

# Structural Patterns

Patterns that compose small things into bigger things without locking the
design.

## 8. Adapter

**Skeleton:**

```mermaid
classDiagram
    class PaymentGateway {
        <<interface>>
        +Pay(cents, cur) (txID, error)
    }
    class StripeClient {
        +Charge(req) (res, error)
    }
    class StripeAdapter {
        -c: *StripeClient
        +Pay(cents, cur) (txID, error)
    }
    StripeAdapter ..|> PaymentGateway : implements target
    StripeAdapter --> StripeClient : holds DIFFERENT type
```

**Recognition rule:** *Implements interface `Target` **AND** holds an
incompatible type `Adaptee`*. The two surfaces don't share an interface - the
adapter is the translation layer.

```go
type PaymentGateway interface {
    Pay(amountCents int, currency string) (txID string, err error)
}

type stripeAdapter struct{ c *stripe.Client }

func (a stripeAdapter) Pay(amount int, cur string) (string, error) {
    res, err := a.c.Charge(stripe.ChargeReq{Amount: int64(amount), Currency: cur})
    if err != nil { return "", err }
    return res.ID, nil
}
```

**Production callouts**

- `io.Reader` adapters: `bufio.NewReader(net.Conn)` adapts a net stream into a
  buffered reader. Half of `io` is adapters.
- `database/sql/driver` adapts vendor protocols (pq, mysql) to a uniform
  `Driver` interface.
- `http.HandlerFunc` adapts a plain function to the `http.Handler` interface.

**Staff-level subtleties**

- **Lossy adapters** are dangerous. If `Charge` returns "partial success" but
  `Pay` only has `(string, error)`, you've thrown away a state the caller
  needed. Either widen the target or refuse to adapt.
- An adapter is an excellent place to enforce *units, formats, and timezones*
  - everything that touches the boundary gets normalized.

**Differs from**

| | Adapter | Facade | Decorator |
|---|---|---|---|
| Wrapped side has the same interface as the wrapper? | No (different) | No (many things) | Yes (same) |
| Purpose | Translate | Hide complexity | Add behavior |

---

## 9. Bridge

**Skeleton:**

```mermaid
classDiagram
    class Shape {
        -r: Renderer
        +Draw()
    }
    class Circle
    class Square
    Circle --|> Shape : extends/embeds
    Square --|> Shape
    class Renderer {
        <<interface>>
        +DrawCircle(x, y, r)
    }
    class SVGRenderer
    class RasterRenderer
    SVGRenderer ..|> Renderer
    RasterRenderer ..|> Renderer
    Shape o--> Renderer : bridge (holds DIFFERENT interface)
```

**Recognition rule:** *Two parallel hierarchies (`Shape×Renderer`) where one
holds a reference to the other's interface*. The "bridge" is the composition
edge that prevents a Cartesian explosion of subclasses (NxM → N+M).

**What this skeleton buys you:** Two axes of variation can grow independently.
Add a shape: no renderer changes. Add a renderer: no shape changes.

```go
type Renderer interface{ DrawCircle(x, y, r float64) }

type svgRenderer struct{}
func (svgRenderer) DrawCircle(x, y, r float64) { /* emit SVG */ }

type rasterRenderer struct{}
func (rasterRenderer) DrawCircle(x, y, r float64) { /* pixels */ }

type Circle struct {
    X, Y, R float64
    R0      Renderer // the bridge
}
func (c Circle) Draw() { c.R0.DrawCircle(c.X, c.Y, c.R) }
```

**Production callouts**

- `log/slog` Handler: a `*slog.Logger` (abstraction) holds a `slog.Handler`
  (implementation - JSON, text, custom). Same logger surface, swappable
  backend.
- `database/sql.DB` (abstraction) over `driver.Conn` (implementation).

**Differs from Adapter:** Adapter is *retrofit*; Bridge is *up-front design*
choice to split a hierarchy in two before it explodes.

---

## 10. Composite

**Skeleton:**

```mermaid
classDiagram
    class Node {
        <<interface>>
        +Size() int64
    }
    class File {
        +Bytes: int64
        +Size() int64
    }
    class Folder {
        -Children: []Node
        +Size() int64
    }
    File ..|> Node
    Folder ..|> Node
    Folder o--> Node : holds []Node (RECURSIVE)
```

**Recognition rule:** *Implements `I` **AND** holds `[]I`*. The `[]I` is what makes
it recursive - a Folder is a Node *and* contains Nodes.

**What this skeleton buys you:** Uniform traversal: clients write `root.Size()`
without caring if `root` is a single file or a 1-million-node tree.

```go
type Node interface{ Size() int64 }

type File struct{ Bytes int64 }
func (f File) Size() int64 { return f.Bytes }

type Folder struct{ Children []Node }
func (f Folder) Size() int64 {
    var total int64
    for _, c := range f.Children { total += c.Size() }
    return total
}
```

**Production callouts**

- `context.Context` - every derived context holds a parent `Context` and
  *is* a `Context`. Cancel/values propagate through the recursive structure.
- React/SwiftUI/HTML DOM trees, AST nodes in `go/ast`.

**Staff-level subtleties**

- *Transparent vs safe composite*: do leaves expose `Add/Remove` and panic, or
  is the interface minimal? Idiomatic Go favors **minimal** - keep `Node` to
  `Size()`, and let only `Folder` expose mutation.
- For huge trees, expose an iterator (or a `Walk(func(Node) error)` callback)
  so callers don't have to allocate full subtrees in memory.

**Differs from Observer:** Same skeleton (`[]I`), different intent. Composite
**aggregates** (one method call fans out and *reduces*); Observer **broadcasts**
(one event call fans out for *side effects*).

---

## 11. Decorator

**Skeleton:**

```mermaid
classDiagram
    class Handler {
        <<interface>>
        +Serve(Request) Response
    }
    class RealHandler
    class Logging {
        -next: Handler
        +Serve(Request) Response
    }
    class Auth {
        -next: Handler
        +Serve(Request) Response
    }
    RealHandler ..|> Handler
    Logging ..|> Handler : SAME interface
    Auth ..|> Handler : SAME interface
    Logging o--> Handler : holds SAME interface
    Auth o--> Handler : holds SAME interface
```

**Recognition rule:** *Implements `I` **AND** holds `I` **AND** delegates to the
held `I`*. Same shape in and out - that's what makes layers stackable.

```mermaid
flowchart LR
    Req --> Logging --> Auth --> RateLimit --> Handler
```

**What this skeleton buys you:** Open/closed at runtime. New behavior is a *new
wrapper struct*, not a change to the existing types. Composes by nesting.

```go
type Handler interface{ Serve(req Request) Response }

type logging struct{ next Handler }
func (l logging) Serve(req Request) Response {
    log.Println("in:", req.ID)
    resp := l.next.Serve(req)
    log.Println("out:", req.ID)
    return resp
}

type auth struct{ next Handler }
func (a auth) Serve(req Request) Response {
    if !req.Authenticated { return Response{Status: 401} }
    return a.next.Serve(req)
}

h := logging{next: auth{next: rateLimit{next: realHandler{}}}}
```

**The Go-native form** is a function-of-functions (middleware), which is the
same skeleton with the struct field implicit in a closure:

```go
type Middleware func(http.Handler) http.Handler

func chain(h http.Handler, mws ...Middleware) http.Handler {
    for i := len(mws) - 1; i >= 0; i-- { h = mws[i](h) }
    return h
}
```

**Production callouts (Decorator is the most-used pattern in Go)**

- `net/http` middleware everywhere.
- `io` is a Decorator stack: `bufio.NewReader(gzip.NewReader(http.Response.Body))`.
  Every layer is "implements Reader, holds Reader".
- gRPC interceptors, `context.WithTimeout / WithValue / WithCancel`.
- `database/sql.DB.WithContext` and tracing wrappers.

**Staff-level subtleties**

- **Order matters**, and it's not commutative: `logging(auth(h))` logs auth
  failures; `auth(logging(h))` logs nothing on 401. Document the chain order.
- **Allocation per request:** struct decorators are cheap; closure middleware
  may allocate captures. Profile before assuming either is "free."
- **Visibility:** stack traces nest one frame per layer. Useful for debug,
  noisy in panics - consider `errors.Wrap`-style layering instead of recursive
  middleware for pure error annotation.

**Differs from**

- *Proxy* - same skeleton, but Proxy may *refuse* to call the wrapped object
  (auth, lazy, remote). Decorator always delegates.
- *Adapter* - different interfaces on the two sides; Decorator preserves the
  interface.
- *Chain of Responsibility* - link may stop early; Decorator usually delegates.

---

## 12. Facade

**Skeleton:**

```mermaid
classDiagram
    class OrderService {
        -auth: AuthClient
        -billing: BillingClient
        -inventory: InventoryClient
        -notify: NotifyClient
        +PlaceOrder(userID, sku) error
    }
    OrderService --> AuthClient : holds DIFFERENT
    OrderService --> BillingClient : holds DIFFERENT
    OrderService --> InventoryClient : holds DIFFERENT
    OrderService --> NotifyClient : holds DIFFERENT
```

**Recognition rule:** *One struct holding **N unrelated** subsystem clients,
exposing a small task-shaped API.* The clients don't share an interface, and
the Facade doesn't implement any of theirs.

```go
type OrderService struct {
    auth      AuthClient
    billing   BillingClient
    inventory InventoryClient
    notify    NotifyClient
}

func (s *OrderService) PlaceOrder(userID, sku string) error {
    if err := s.auth.Check(userID); err != nil { return err }
    if err := s.inventory.Reserve(sku); err != nil { return err }
    if err := s.billing.Charge(userID, priceOf(sku)); err != nil {
        s.inventory.Release(sku)
        return err
    }
    s.notify.OrderConfirmed(userID, sku)
    return nil
}
```

**Production callouts**

- Almost every `Service` struct in a layered Go app.
- AWS SDK service clients: an `s3.Client` is a facade over signing + http +
  retry + serialization subsystems.

**Staff-level subtleties**

- A Facade is the natural place to put **distributed coordination concerns**:
  compensating actions, the orchestration of two-phase commits, the saga
  step ordering. Don't push those into the subsystems.
- Resist the temptation to widen the facade into a god-object. If it accrues
  unrelated methods (`PlaceOrder`, `ResetPassword`, `GenerateReport`), split.

**Differs from Adapter:** Adapter translates *one* incompatible interface.
Facade hides *many* collaborators behind a task-shaped API.

---

## 13. Flyweight

**Skeleton:**

```mermaid
classDiagram
    class Glyph {
        +Char: rune
        +Font: string
        +Bitmap: []byte
        <<immutable>>
    }
    class GlyphPool {
        -pool: map~Key,*Glyph~
        +GlyphFor(c, font, size) *Glyph
    }
    GlyphPool o--> Glyph : shares
    class Char1
    class Char2
    class Char3
    Char1 --> Glyph : refers
    Char2 --> Glyph : refers
    Char3 --> Glyph : refers
```

**Recognition rule:** *A pool keyed by intrinsic state, returning **shared
immutable** instances. Per-instance state stays outside the pooled object.*

**What this skeleton buys you:** Memory savings when you'd otherwise allocate
millions of near-identical objects.

```go
type Glyph struct {
    Char, Font string
    Size int
    Bitmap []byte // expensive
}

var (
    glyphPool = map[string]*Glyph{}
    poolMu    sync.Mutex
)

func GlyphFor(c rune, font string, size int) *Glyph {
    key := fmt.Sprintf("%c/%s/%d", c, font, size)
    poolMu.Lock(); defer poolMu.Unlock()
    if g, ok := glyphPool[key]; ok { return g }
    g := &Glyph{Char: string(c), Font: font, Size: size, Bitmap: rasterize(c, font, size)}
    glyphPool[key] = g
    return g
}
```

**Production callouts**

- `regexp.MustCompile` results, cached and reused.
- Interned strings (Go's compiler interns short strings).
- `sync.Pool` is **related but distinct** - it's *object pooling for reuse of
  ephemeral allocations*, not shared identity. Don't confuse them.

**Staff-level subtleties**

- Flyweights **must be immutable** post-publication. Any mutable field is a
  race waiting to happen across users.
- Unbounded pools become memory leaks. Decide on an eviction policy (LRU,
  TTL) or cap the pool.

---

## 14. Proxy

**Skeleton (identical to Decorator):**

```mermaid
classDiagram
    class Image {
        <<interface>>
        +Display()
    }
    class RealImage {
        +Display()
    }
    class LazyImage {
        -path: string
        -real: *RealImage
        +Display()
    }
    RealImage ..|> Image
    LazyImage ..|> Image : SAME interface
    LazyImage --> RealImage : may create / gate access
```

**Recognition rule:** *Same skeleton as Decorator - **implements `I` and holds
`I`** - but the wrapper **controls access** to the wrapped object (lazy, auth,
remote, cache) rather than enriching its behavior.* The held reference may
even be `nil` until needed.

```go
type Image interface{ Display() }

type realImage struct{ path string; data []byte }
func newRealImage(path string) *realImage {
    return &realImage{path: path, data: loadFromDisk(path)}
}
func (r *realImage) Display() { /* render r.data */ }

type lazyImage struct {
    path string
    real *realImage
}
func (l *lazyImage) Display() {
    if l.real == nil { l.real = newRealImage(l.path) }
    l.real.Display()
}
```

**Four flavors (memorize):**

| Flavor | What the proxy adds |
|---|---|
| **Virtual** | Lazy construction (defer expensive init) |
| **Protection** | Authorization gate before forwarding |
| **Remote** | Network hop - gRPC stubs are remote proxies |
| **Caching** | Memoize results |

**Production callouts**

- gRPC client stubs - the client struct *is* a remote proxy with the same
  interface as the server.
- `http.RoundTripper` chains - caching, retry, and circuit-breaker layers.
- `k8s.io/client-go`'s lazy informers.

**Distinguishing rule of thumb:**
*Decorator and Proxy have the **same UML**. The difference is intent: Decorator
asks "what extra do I add **around** the call?"; Proxy asks "should I make
this call **at all**, and if so, **how**?"*

---

# Behavioral Patterns

Patterns about *how objects collaborate* - who calls whom, in what order, how
state flows.

## 15. Chain of Responsibility

**Skeleton:**

```mermaid
classDiagram
    class Handler {
        <<interface>>
        +Handle(req) (resp, error)
        +SetNext(h)
    }
    class Validator {
        -next: Handler
    }
    class Authz {
        -next: Handler
    }
    class Cache {
        -next: Handler
    }
    Validator ..|> Handler
    Authz ..|> Handler
    Cache ..|> Handler
    Validator --> Handler : next (may STOP)
    Authz --> Handler : next (may STOP)
    Cache --> Handler : next (may STOP)
```

**Recognition rule:** *Same skeleton as Decorator, **but each link may
short-circuit** - reject, return cached, return error - without calling
`next`.*

```mermaid
flowchart LR
    Req --> H1[Validator] --> H2[Authz] --> H3[Cache] --> H4[Backend]
    H1 -. reject .-> X1((stop))
    H2 -. reject .-> X2((stop))
    H3 -. hit .-> X3((return))
```

```go
type Handler interface {
    Handle(req *Request) (*Response, error)
    SetNext(Handler)
}

type base struct{ next Handler }
func (b *base) SetNext(h Handler) { b.next = h }

type authz struct{ base }
func (a *authz) Handle(req *Request) (*Response, error) {
    if !req.User.Allowed { return nil, ErrForbidden }
    if a.next == nil { return &Response{}, nil }
    return a.next.Handle(req)
}
```

**Production callouts**

- HTTP middleware that 401s on missing auth is literally CoR.
- Logging pipelines (filter → enrich → sink), where filters drop entries.
- Event-bus filter chains.

**Staff-level subtleties**

- **Dangling-tail trap:** `a.next == nil` at the last link must be intentional.
  Either always set a sentinel "default" handler or guard at every link.
- The chain is **stateful order**: rearranging links changes the response,
  which means tests must cover ordering, not just per-link behavior.

**Differs from Decorator:** Decorator is *expected to delegate*; CoR is
*expected to sometimes stop*. Same wire, different contract.

---

## 16. Command

**Skeleton:**

```mermaid
classDiagram
    class Command {
        <<interface>>
        +Execute() error
        +Undo() error
    }
    class MoveCmd {
        -robot: *Robot
        -from, to: Point
    }
    class OpenCmd {
        -door: *Door
    }
    MoveCmd ..|> Command
    OpenCmd ..|> Command
    class Invoker {
        -queue: []Command
    }
    Invoker o--> Command : holds many
    MoveCmd --> Robot : receiver
    OpenCmd --> Door : receiver
```

**Recognition rule:** *An action wrapped as an object (or function) with a
fixed `Execute()` signature, decoupled from when and where it runs.*

In Go, **a command is usually just a `func() error`**:

```go
type Command func() error

type Queue struct{ cmds []Command }
func (q *Queue) Submit(c Command) { q.cmds = append(q.cmds, c) }
func (q *Queue) Run() error {
    for _, c := range q.cmds { if err := c(); err != nil { return err } }
    return nil
}

q.Submit(func() error { return door.Open() })
q.Submit(func() error { return light.On() })
```

Promote to a struct when you need **undo** or **introspection**:

```go
type Command interface {
    Do()   error
    Undo() error
}

type MoveCmd struct {
    Robot *Robot
    From, To Point
}
func (m *MoveCmd) Do()   error { return m.Robot.MoveTo(m.To) }
func (m *MoveCmd) Undo() error { return m.Robot.MoveTo(m.From) }
```

**Production callouts**

- Kubernetes controllers' workqueue: items are *commands* (reconcile requests)
  consumed by worker goroutines.
- `database/sql.Tx` stmt objects - each statement is a command queued in a tx.
- Cobra CLI's `*cobra.Command` - literally named.

**Staff-level subtleties**

- **Replayability:** if commands persist (event sourcing), they must be
  deterministic given their captured state. Beware closures over mutable
  pointers.
- **Idempotency:** a command may be retried by the invoker. Either make
  `Execute` idempotent or attach an idempotency key.

**Differs from Strategy:** Strategy *replaces an algorithm* at a single point
(swap the pricing rule). Command *captures a request* you can queue, log,
serialize, and undo.

---

## 17. Iterator

**Skeleton:**

```mermaid
classDiagram
    class Iterator~T~ {
        <<interface>>
        +Next() (T, bool)
    }
```

**Recognition rule:** *A method returning `(value, ok)` advancing through a
collection.* In Go 1.23+, the canonical form is the **push iterator**
`iter.Seq[T] = func(yield func(T) bool)`.

Go's three idiomatic flavors:

**(a) `range` for built-in collections** - usually sufficient.

**(b) Channel iterator** - lazy or infinite:

```go
func PrimeStream(ctx context.Context) <-chan int {
    out := make(chan int)
    go func() {
        defer close(out)
        for n := 2; ; n++ {
            if isPrime(n) {
                select {
                case out <- n:
                case <-ctx.Done(): return
                }
            }
        }
    }()
    return out
}
for p := range PrimeStream(ctx) { /* ... */ }
```

**(c) `iter.Seq` (Go 1.23+)** - push iterator with no goroutine:

```go
func Reverse[T any](s []T) iter.Seq[T] {
    return func(yield func(T) bool) {
        for i := len(s) - 1; i >= 0; i-- {
            if !yield(s[i]) { return }
        }
    }
}
for v := range Reverse([]int{1, 2, 3}) { /* ... */ }
```

**Staff-level subtlety: choosing the flavor**

| Flavor | Cost | Use when |
|---|---|---|
| `range` over slice/map/chan | Free | Built-in collection |
| Channel iterator | Goroutine + chan ops per item | Producer/consumer cross goroutine boundary |
| `iter.Seq` | Function call per item | In-process traversal, generics-friendly |

**Gotcha:** channel iterators **leak goroutines** if the consumer `break`s
without cancelling. Always plumb a `ctx`.

---

## 18. Mediator

**Skeleton:**

```mermaid
classDiagram
    class ChatRoom {
        -users: map~string,User~
        +Send(from, msg)
    }
    class User {
        -room: *ChatRoom
        +Say(msg)
        +Receive(from, msg)
    }
    ChatRoom o--> User : holds many
    User --> ChatRoom : back-ref
    note for User "Users do NOT hold each other"
```

**Recognition rule:** *Peers hold a back-reference to one **Mediator**; peers
never reference each other directly.* N² peer edges collapse to N.

```mermaid
flowchart TB
    subgraph Without Mediator
        A1 <--> B1
        A1 <--> C1
        A1 <--> D1
        B1 <--> C1
        B1 <--> D1
        C1 <--> D1
    end
    subgraph With Mediator
        M((Mediator))
        A2 --- M
        B2 --- M
        C2 --- M
        D2 --- M
    end
```

```go
type ChatRoom struct{ users map[string]*User }

func (r *ChatRoom) Send(from, msg string) {
    for name, u := range r.users {
        if name != from { u.Receive(from, msg) }
    }
}

type User struct{ Name string; room *ChatRoom }
func (u *User) Say(msg string)            { u.room.Send(u.Name, msg) }
func (u *User) Receive(from, msg string)  { fmt.Printf("%s -> %s: %s\n", from, u.Name, msg) }
```

**Production callouts**

- An event bus / message broker is a Mediator at scale.
- `sync.Cond` is a tiny mediator between goroutines around a shared predicate.

**Differs from Facade:** Facade is *unidirectional* (clients → subsystem).
Mediator is *bidirectional* coordination among peers; peers call **into** the
mediator and the mediator calls **back**.

---

## 19. Memento

**Skeleton:**

```mermaid
classDiagram
    class Originator {
        -content: string
        +Save() Memento
        +Restore(Memento)
    }
    class Memento {
        -content: string
        <<opaque>>
    }
    class Caretaker {
        -history: []Memento
    }
    Originator ..> Memento : creates / consumes
    Caretaker o--> Memento : stores
    note for Memento "Fields unexported; only Originator can peek"
```

**Recognition rule:** *An opaque token returned by `Save()` and consumed by
`Restore()`. The token's fields are unexported; only the originator's package
can read them.*

```go
type EditorMemento struct{ content string } // package-private fields

type Editor struct{ content string }
func (e *Editor) Type(s string)            { e.content += s }
func (e *Editor) Save() EditorMemento      { return EditorMemento{content: e.content} }
func (e *Editor) Restore(m EditorMemento)  { e.content = m.content }
```

**Production callouts**

- `database/sql.Tx` savepoints (logical mementos).
- Editor undo stacks; `go/scanner.State`-style checkpoints.

**Staff-level subtlety:** Big mementos eat memory. For long undo histories,
prefer **command-based undo** (store inverse commands) over **state-based
undo** (store snapshots). Command-undo is O(actions) memory; memento is
O(actions × state size).

**Differs from Prototype:** Prototype clones an entire live object for *new
use*; Memento captures a frozen snapshot for *eventual restore*.

---

## 20. Observer

**Skeleton:**

```mermaid
classDiagram
    class Observer {
        <<interface>>
        +OnEvent(e)
    }
    class Subject {
        -obs: []Observer
        +Subscribe(Observer)
        +Publish(Event)
    }
    Subject o--> Observer : holds many
    class ObsA
    class ObsB
    ObsA ..|> Observer
    ObsB ..|> Observer
```

**Recognition rule:** *Same skeleton as Composite (`holds []I`), but events
flow **outbound** rather than calls flowing inbound.* Composite reduces;
Observer broadcasts.

```go
type Observer interface{ OnEvent(e Event) }

type Subject struct {
    mu  sync.RWMutex
    obs []Observer
}
func (s *Subject) Subscribe(o Observer) {
    s.mu.Lock(); defer s.mu.Unlock(); s.obs = append(s.obs, o)
}
func (s *Subject) Publish(e Event) {
    s.mu.RLock(); defer s.mu.RUnlock()
    for _, o := range s.obs { o.OnEvent(e) }
}
```

**Channel-based Observer (the Go-native flavor):**

```go
type Broker struct {
    mu   sync.RWMutex
    subs []chan Event
}
func (b *Broker) Subscribe() <-chan Event {
    ch := make(chan Event, 16)
    b.mu.Lock(); b.subs = append(b.subs, ch); b.mu.Unlock()
    return ch
}
func (b *Broker) Publish(e Event) {
    b.mu.RLock(); defer b.mu.RUnlock()
    for _, ch := range b.subs {
        select { case ch <- e: default: /* drop slow sub */ }
    }
}
```

**Production callouts**

- Kubernetes informers' `AddEventHandler`.
- `signal.Notify(ch, syscall.SIGTERM)` - the runtime is the subject.
- Prometheus' `prometheus.Collector` notifications.

**Staff-level subtleties (these matter in design reviews)**

- **Slow-subscriber problem:** synchronous Publish blocks on the slowest
  observer. Pick a policy explicitly: drop, buffer, block. Document it.
- **Unsubscribe is mandatory** for long-running subjects. Otherwise observers
  pin references and prevent GC.
- **Reentrancy:** an observer that publishes while handling can deadlock. Hold
  the lock only while *snapshotting* the slice, then dispatch unlocked.
- **Delivery semantics:** at-least-once vs at-most-once vs exactly-once. Be
  explicit; in-memory observers usually give at-most-once under back-pressure.

---

## 21. State

**Skeleton:**

```mermaid
classDiagram
    class State {
        <<interface>>
        +Submit(*Order) State
        +Approve(*Order) State
        +Reject(*Order) State
    }
    class Draft
    class Submitted
    class Approved
    class Rejected
    Draft ..|> State
    Submitted ..|> State
    Approved ..|> State
    Rejected ..|> State
    Draft ..> Submitted : returns
    Submitted ..> Approved : returns
    Submitted ..> Rejected : returns
    note for State "Methods return State (same interface)"
```

**Recognition rule:** *Interface methods return the **same interface** they're
defined on.* The object *replaces itself* with its next state.

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> Submitted: submit()
    Submitted --> Approved: approve()
    Submitted --> Rejected: reject()
    Approved --> [*]
    Rejected --> Draft: revise()
```

```go
type State interface {
    Submit(o *Order) State
    Approve(o *Order) State
    Reject(o *Order) State
}

type Draft struct{}
func (Draft) Submit(*Order) State  { return Submitted{} }
func (Draft) Approve(*Order) State { return Draft{} }
func (Draft) Reject(*Order) State  { return Draft{} }

type Submitted struct{}
func (Submitted) Submit(*Order) State  { return Submitted{} }
func (Submitted) Approve(*Order) State { return Approved{} }
func (Submitted) Reject(*Order) State  { return Rejected{} }

type Order struct{ state State }
func (o *Order) Submit()  { o.state = o.state.Submit(o) }
func (o *Order) Approve() { o.state = o.state.Approve(o) }
```

**Staff-level subtleties**

- States are usually **stateless flyweights** - one instance per state, shared
  across all entities. Don't allocate per-transition.
- Forbidden transitions: return the **same state** for no-ops, or a dedicated
  `Invalid` state, or an `(State, error)` pair. Pick one and stay consistent.
- For complex FSMs, generate the table; for trivial ones, keep it inline. A
  `map[stateKind]map[eventKind]stateKind` is sometimes clearer than 10 types.

**Differs from Strategy:** **Same UML** (context holds an interface). The
difference is *who chooses*: Strategy = caller picks once. State = object
transitions itself based on events.

---

## 22. Strategy

**Skeleton:**

```mermaid
classDiagram
    class Strategy {
        <<interface>>
        +Algo(...) ...
    }
    class Context {
        -s: Strategy
    }
    class AlgoA
    class AlgoB
    Context o--> Strategy : holds (ONE method)
    AlgoA ..|> Strategy
    AlgoB ..|> Strategy
    note for Context "Context does NOT implement Strategy"
```

**Recognition rule:** *Context **holds** a Strategy (but does not implement it)
and delegates to it.* The strategy usually has *one* primary method.

**In Go, the strategy is often just a function value:**

```go
type PricingStrategy func(basePrice, qty int) int

func Flat(p, q int) int { return p * q }
func BulkDiscount(p, q int) int {
    if q >= 10 { return p * q * 90 / 100 }
    return p * q
}

type Cart struct {
    price PricingStrategy
}
func (c *Cart) Total(items []Item) int {
    var t int
    for _, it := range items { t += c.price(it.UnitPrice, it.Qty) }
    return t
}
```

**Production callouts**

- `sort.Slice(s, func(i, j int) bool { ... })` - the less-func is a strategy.
- `http.Client.Transport` (an interface) - swap real network for a fake.
- `tls.Config.GetCertificate` - strategy for certificate selection at
  handshake time.

**Differs from State:** see above (same UML, opposite ownership).

**Differs from Template Method:** Strategy *replaces the whole algorithm*;
Template Method *fills in steps* of a fixed skeleton.

---

## 23. Template Method

**Skeleton:**

```mermaid
classDiagram
    class ReportSteps {
        +Fetch: func() ([]Row, error)
        +Process: func([]Row) []Row
        +Format: func([]Row) string
    }
    class Report {
        -steps: ReportSteps
        +Run() (string, error)
    }
    Report --> ReportSteps : holds hooks
    note for Report "Run() defines the SKELETON; hooks fill the gaps"
```

**Recognition rule:** *A method that hard-codes the **sequence of steps**, with
each step delegated to an injected hook (function field, interface method, or
override).*

Go has no inheritance, so the **idiomatic form is hook injection**:

```go
type ReportSteps struct {
    Fetch    func() ([]Row, error)
    Process  func([]Row) []Row
    Format   func([]Row) string
}

func RunReport(s ReportSteps) (string, error) {
    raw, err := s.Fetch();        if err != nil { return "", err }
    rows  := s.Process(raw)
    return s.Format(rows), nil
}
```

**Production callouts**

- `testing.T.Run` is a template method: setup → test func → teardown.
- `http.Server.Serve` calls `Listener.Accept` then a per-conn handler -
  skeleton + hook.

**Staff-level subtleties**

- **Embedding does not give virtual dispatch in Go.** `func (b Base) Run() { b.step1() }`
  *always* calls `Base.step1`, even if an embedder defined its own `step1`. If
  you reach for "Java-style Template Method via embedding," you'll find Go
  bites you. Use **function fields** instead.
- When Template Method and Strategy converge ("hooks are just strategies"),
  prefer the one that names the structure better. If there are 3+ correlated
  hooks, Template Method; if there's 1 hook, Strategy.

---

## 24. Visitor

**Skeleton:**

```mermaid
classDiagram
    class Node {
        <<interface>>
        +Accept(v Visitor)
    }
    class Visitor {
        <<interface>>
        +VisitFile(*File)
        +VisitFolder(*Folder)
    }
    class File {
        +Accept(v Visitor)
    }
    class Folder {
        +Accept(v Visitor)
    }
    File ..|> Node
    Folder ..|> Node
    File ..> Visitor : v.VisitFile(this)
    Folder ..> Visitor : v.VisitFolder(this)
    class SizeVisitor
    class PrintVisitor
    SizeVisitor ..|> Visitor
    PrintVisitor ..|> Visitor
```

**Recognition rule:** *Double dispatch - `Node.Accept(v)` calls back
`v.VisitConcrete(this)`.* The visitor interface has **one method per concrete
node type**; adding a new node means widening every visitor.

```go
type Visitor interface {
    VisitFile(*File)
    VisitFolder(*Folder)
}

type Node interface{ Accept(v Visitor) }

func (f *File)   Accept(v Visitor) { v.VisitFile(f) }
func (f *Folder) Accept(v Visitor) {
    v.VisitFolder(f)
    for _, c := range f.Children { c.Accept(v) }
}

type SizeVisitor struct{ Total int64 }
func (s *SizeVisitor) VisitFile(f *File)   { s.Total += f.Bytes }
func (s *SizeVisitor) VisitFolder(*Folder) {}
```

**The Go shortcut:** if you control the node types, a `switch t := n.(type)`
is usually clearer than the double-dispatch dance:

```go
func Size(n Node) int64 {
    switch t := n.(type) {
    case *File:   return t.Bytes
    case *Folder:
        var s int64
        for _, c := range t.Children { s += Size(c) }
        return s
    }
    return 0
}
```

**Production callouts**

- `go/ast` walking - the `ast.Walk(v, node)` API is classic visitor.
- protobuf reflection (`protoreflect`) - a visitor over the schema.

**Open/closed trade-off (memorize):**

|  | Add a new operation | Add a new node type |
|---|---|---|
| **Visitor** | Easy - new visitor struct | Hard - every visitor updates |
| **Type switch** | Hard - every site updates | Easy - one case |

Pick Visitor when **operations grow faster than types** (the AST case). Pick
type switch when types grow.

---

# 25. Cousin-Pattern Disambiguation (Visual)

Hardest part of patterns: telling near-cousins apart. Side-by-side:

### Same skeleton, different intent

```mermaid
flowchart TB
    subgraph Decorator
        D1[Wrapper] -- holds I --> D2[Wrapped]
        D1 -. always delegates .-> D2
    end
    subgraph Proxy
        P1[Wrapper] -- holds I --> P2[Wrapped]
        P1 -. gates / lazy .-> P2
    end
    subgraph ChainOfResponsibility
        C1[Wrapper] -- next I --> C2[Wrapped]
        C1 -. may short-circuit .-> C2
    end
```

All three are "**implements `I` and holds `I`**". Distinguish by the **call
discipline**:

- Decorator **always** calls `next` (enriches).
- Proxy **may not** call `next` (gates).
- CoR **may stop** at the link (filters).

### State vs Strategy

```mermaid
flowchart LR
    subgraph Strategy
        Ctx1[Context] -- holds --> Strat[Strategy]
        Client -. picks .-> Strat
    end
    subgraph State
        Ctx2[Context] -- holds --> St[State]
        St -. returns next .-> St
    end
```

Both are "**context holds an interface**". Distinguish by *who chooses*:

- Strategy: **caller** picks the algorithm.
- State: **object** transitions itself.

### Composite vs Observer

Both are "**holds `[]I`**". Distinguish by *flow direction*:

- Composite: caller-in, aggregation flows up.
- Observer: subject-out, events flow down to subscribers.

### Adapter vs Facade vs Bridge

```mermaid
flowchart TB
    subgraph Adapter["Adapter (1 incompatible thing → translate)"]
        A1[Adapter] -- implements --> Target
        A1 -- holds --> Adaptee
    end
    subgraph Facade["Facade (N unrelated things → simplify)"]
        F1[Facade]
        F1 --> Sub1
        F1 --> Sub2
        F1 --> Sub3
    end
    subgraph Bridge["Bridge (2 parallel hierarchies)"]
        Abs[Abstraction] -- holds --> Impl[Implementor]
    end
```

| | Adapter | Facade | Bridge |
|---|---|---|---|
| How many wrapped things | 1 | N | 1 (but interface-typed) |
| Wrapped shares interface | No | No | Yes (interface) |
| Purpose | Translate shapes | Hide complexity | Decouple two axes |
| Retro vs prospective | Retrofit | Either | Up-front design |

---

# 26. How Patterns Combine in Real Systems

Staff-level understanding shows up in **how patterns layer**. A real service
isn't "a decorator" - it's a small graph of patterns.

| Combination | Where you see it |
|---|---|
| **Decorator + Factory Method** | HTTP middleware stack constructed by a factory (`NewServerWithMiddleware`) |
| **Strategy + Factory** | Pluggable algorithms selected by config (`NewCompressor("gzip")`) |
| **Composite + Visitor** | AST + walker. `go/ast.Walk` is exactly this |
| **Composite + Iterator** | DOM-style tree with a flat traversal API |
| **Command + Memento** | Undo stack: each command pushes a memento before applying |
| **State + Flyweight** | FSMs where state objects are shared singletons (no per-entity allocation) |
| **Observer + Mediator** | Event bus - the bus is a Mediator that observers subscribe to |
| **Adapter + Facade** | "Anti-corruption layer" wrapping a legacy service with a clean API |
| **Builder + Prototype** | Build a template once, clone-and-tweak per request |
| **Proxy + Singleton** | A process-wide remote client (gRPC stub) with a single shared connection |
| **Chain of Responsibility + Strategy** | Each link picks its own algorithm (caching strategy, retry policy) |

### Worked example: a request pipeline

```mermaid
flowchart LR
    Req --> F[NewServer<br/>Factory]
    F --> M1[Logging<br/>Decorator]
    M1 --> M2[Auth<br/>CoR - may 401]
    M2 --> M3[Cache<br/>Proxy - may return early]
    M3 --> M4[Retry<br/>Strategy chosen by route]
    M4 --> Handler
    Handler --> Subs[Observer<br/>fan-out audit log]
```

In ~50 lines of real code you've used Factory, Decorator, CoR, Proxy,
Strategy, and Observer. Naming them helps reviewers - but the architecture is
your **module boundaries**, not the patterns inside them.

---

# 27. Go-Specific Anti-Patterns

1. **Big interfaces.** `io.Reader` is one method. A 12-method `IRepository` is
   a Java tell. Interfaces should be small and *consumer-side*.
2. **Abstract Factory for everything.** Most "factories" in Go are just
   `NewFoo(...) Foo`. A package of `func NewX() Iface` is enough.
3. **Class-style Builder when functional options would do.** Reach for the
   fluent struct builder only when steps must be **ordered** or validated
   mid-build (SQL builders, fluent assertions).
4. **Shared-slice Observer without a mutex.** Either lock or use channels;
   a `[]Observer` mutated from multiple goroutines is a data race.
5. **Template Method via embedding.** Embedding does **not** give virtual
   dispatch. `(Base).Run` calling `b.step1()` always binds to
   `Base.step1`, even from an embedder. Use **function fields**.
6. **Visitor when a type switch is clearer.** If types live in your package
   and you have ≤3 operations, `switch t := n.(type)` is more readable.
7. **Premature pattern naming.** Patterns earn names by *recurring*. First
   sighting: write the code. Third sighting: name it.
8. **Singleton for testability convenience.** Globals make `t.Parallel()`
   unsafe. Default to DI; reserve singletons for "two-of is meaningless".

---

# 28. Final Mental Map

```mermaid
mindmap
  root((Design Patterns))
    Creational
      Singleton
      Factory Method
      Abstract Factory
      Builder
      Prototype
    Structural
      Adapter
      Bridge
      Composite
      Decorator
      Facade
      Flyweight
      Proxy
    Behavioral
      Chain of Responsibility
      Command
      Iterator
      Mediator
      Memento
      Observer
      State
      Strategy
      Template Method
      Visitor
```

### Three takeaways

1. **Read patterns by their skeleton, not their name.** Three questions:
   *what does it implement, what does it hold, what does it return?* Decorator,
   Proxy, CoR all answer the first two identically - the third (and the
   call discipline) tells them apart.

2. **In Go, half the GoF book collapses** into small interfaces, first-class
   functions, and composition. A `func` is a Strategy. A closure is a Command.
   A struct holding the interface it implements is a Decorator. Don't
   import Java taxonomy when a `func` will do.

3. **Patterns are vocabulary, not architecture.** Architecture is your
   *boundaries* - module ownership, state location, where the seams are.
   Patterns are the local moves you make inside those boundaries. Use them
   to name what's there; don't reach for one before there's a reason.
