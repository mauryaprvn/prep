# Design Patterns in Go

A staff-level walkthrough of the classic GoF design patterns adapted to idiomatic
Go. The goal is not to translate Java line by line, but to learn the *intuition*
each pattern captures and how Go's interfaces, first-class functions, and
composition reshape the implementation.

---

## How to Read This Note

Patterns are tools to name a recurring shape, not a checklist to apply. For each
pattern you'll see:

1. **Intuition** - the problem in plain language.
2. **Shape** - a small diagram of who depends on whom.
3. **Go code** - idiomatic, readable, no Java cosplay.
4. **Gotchas** - where the pattern hurts more than it helps.
5. **Differs from** - the cousin patterns it gets confused with.

### Why Go bends the GoF book

Several patterns *exist* primarily to work around limitations Go doesn't have:

| GoF pain point | Go's answer |
|---|---|
| No multiple inheritance | Embedding + small interfaces |
| Verbose anonymous classes | First-class functions and closures |
| Rigid constructors | Variadic functional options |
| Type erasure / generics gaps | Generics (1.18+) and `any` with type switches |
| Manual observer wiring | Channels and goroutines |

That means several patterns (Strategy, Command, Observer, Iterator, Template
Method) collapse into something much smaller in Go. We'll call that out each
time it happens.

### The three families at a glance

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

These patterns hide the messy logic of *constructing* objects so callers get a
ready-to-use value without knowing the concrete type, dependencies, or wiring.

## 1. Singleton

**Intuition:** "There must be exactly one of these in the whole process."
Think: a config registry, a connection pool, a metrics sink.

```mermaid
flowchart LR
    Caller1[Caller A] --> Instance((Singleton))
    Caller2[Caller B] --> Instance
    Caller3[Caller C] --> Instance
```

**Idiomatic Go** uses `sync.Once` so initialization is safe and lazy without
double-checked locking:

```go
package config

import "sync"

type Config struct {
    DSN   string
    Debug bool
}

var (
    once     sync.Once
    instance *Config
)

func Get() *Config {
    once.Do(func() {
        instance = &Config{DSN: loadDSN(), Debug: loadDebug()}
    })
    return instance
}
```

**Gotchas**

- Singletons are global state. They wreck testability: parallel tests share the
  same instance. Prefer dependency injection unless the value is truly process-wide.
- A package-level `var` initialized at import time is also a singleton - cheaper
  but eager. Use `sync.Once` when init has side effects you want lazy.
- Don't expose the pointer if you want to forbid mutation; return a copy or an
  interface with only read methods.

**Differs from**

- *Monostate / package-level vars* - same effect, but no explicit object.
- *Flyweight* - many shared small objects vs. exactly one.

---

## 2. Factory Method

**Intuition:** "Callers want a `Shape`; they shouldn't know whether it's a
`Circle` or a `Square`." A function returns an interface, hiding the concrete
type behind it.

```mermaid
flowchart LR
    Client --> Factory["NewShape(kind)"]
    Factory --> Circle
    Factory --> Square
    Circle -. implements .-> Shape
    Square -. implements .-> Shape
```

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

**Tip to remember:** In Go, *any function that returns an interface* is already
a factory method. You don't need a class hierarchy; you need a constructor.

**Gotchas**

- Don't return a concrete pointer when callers should only see the interface.
  Returning `*circle` re-couples them to the type.
- Avoid string-keyed factories when a typed enum or generic would do; typos
  become runtime errors.

**Differs from** Abstract Factory (next) which produces *families* of related
objects, not one.

---

## 3. Abstract Factory

**Intuition:** "Switch a whole *family* of objects together." A GUI toolkit
that produces matching `Button`, `Menu`, and `Window` for either macOS or
Windows is the canonical example - you don't want a Mac button on a Windows menu.

```mermaid
flowchart TB
    Client --> UIFactory
    UIFactory --> MacFactory[MacFactory]
    UIFactory --> WinFactory[WinFactory]
    MacFactory --> MacButton
    MacFactory --> MacMenu
    WinFactory --> WinButton
    WinFactory --> WinMenu
```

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

**Mental model:** Factory Method = *one* product. Abstract Factory = *kit* of
products that must stay consistent.

**Gotchas**

- Adding a new product type (say `Tooltip`) means changing every factory
  implementation. The interface widens. Use only when the product set is stable.

---

## 4. Builder

**Intuition:** Constructing an object with many optional fields without the
"telescoping constructor" antipattern (`New(a, b, c, d, e, f, g)`).

Go has a famously idiomatic answer: **functional options**. Skip the classic
Director/Builder/Product class hierarchy.

```mermaid
flowchart LR
    Client -- "WithTimeout(5s)" --> Options
    Client -- "WithRetries(3)" --> Options
    Options --> NewServer
    NewServer --> Server
```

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
func WithTLS()           Option          { return func(s *Server) { s.TLS = true } }

func NewServer(addr string, opts ...Option) *Server {
    s := &Server{Addr: addr, Timeout: 30 * time.Second, Retries: 1}
    for _, opt := range opts { opt(s) }
    return s
}

// Usage:
srv := NewServer(":8080", WithTimeout(5*time.Second), WithTLS())
```

**When you really want a classic Builder** (e.g. building a SQL query
incrementally): use a fluent struct that returns itself.

```go
type Query struct{ table, where string; limit int }
func (q *Query) From(t string) *Query   { q.table = t; return q }
func (q *Query) Where(w string) *Query  { q.where = w; return q }
func (q *Query) Limit(n int) *Query     { q.limit = n; return q }
func (q *Query) Build() string { /* ... */ }
```

**Gotchas**

- Functional options balloon when you have 30+ knobs. Group related options
  into a config struct and pass it directly.
- Don't let options panic; validate at `NewServer` time and return `error`.

---

## 5. Prototype

**Intuition:** Cloning an existing configured object is cheaper than rebuilding
one from scratch. Common when an object is expensive to construct (DB query
result, heavy template) but trivial to copy.

```go
type Document struct {
    Title    string
    Sections []string
    Tags     map[string]string
}

func (d *Document) Clone() *Document {
    cp := *d                                    // shallow
    cp.Sections = append([]string{}, d.Sections...)  // deep copy slice
    cp.Tags = maps.Clone(d.Tags)                // deep copy map (Go 1.21+)
    return &cp
}
```

**Gotchas - the deep copy trap**

```mermaid
flowchart LR
    A[original] --> M((shared map))
    B[clone] --> M
    style M fill:#fdd
```

A naive `cp := *original` copies the *header* of slices and maps but not the
backing array. Mutations to `clone.Tags["k"]` will leak into the original.
Always document what `Clone` actually copies.

**Differs from Builder** - Builder constructs from a *spec*; Prototype copies
from an *existing instance*.

---

# Structural Patterns

These patterns are about *composing* small things into bigger things without
locking the design.

## 6. Adapter

**Intuition:** You have an interface the caller expects (`PaymentGateway`), and
a third-party library with a different shape (`StripeClient.Charge(...)`).
Wrap it.

```mermaid
flowchart LR
    Client --> Target[Target interface]
    Target -. implemented by .-> Adapter
    Adapter --> Adaptee[Third-party client]
```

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

**Tip:** Anywhere you write a thin wrapper that exists *just* to satisfy an
interface, you're writing an Adapter.

**Differs from**

- *Facade* - Facade hides a *subsystem* with many parts. Adapter changes the
  *shape* of one thing to match what the caller wants.
- *Decorator* - Decorator preserves the same interface; Adapter translates
  between *different* interfaces.

---

## 7. Bridge

**Intuition:** Avoid an exploding subclass matrix. If you have N shapes and M
renderers, you don't want N×M classes. Split the hierarchy in two and connect
them by composition.

```mermaid
flowchart LR
    subgraph Abstraction
        Shape --> Circle
        Shape --> Square
    end
    subgraph Implementation
        Renderer --> SVGRenderer
        Renderer --> RasterRenderer
    end
    Shape -. holds .-> Renderer
```

```go
type Renderer interface{ DrawCircle(x, y, r float64) }

type svgRenderer struct{}
func (svgRenderer) DrawCircle(x, y, r float64) { /* emit SVG */ }

type rasterRenderer struct{}
func (rasterRenderer) DrawCircle(x, y, r float64) { /* draw pixels */ }

type Circle struct {
    X, Y, R float64
    R0      Renderer // the "bridge"
}
func (c Circle) Draw() { c.R0.DrawCircle(c.X, c.Y, c.R) }
```

**Mental model:** "*Has-a Renderer*" beats "*is-a SVGCircle*". The two axes
(shape, renderer) vary independently.

**Differs from Adapter** - Adapter retrofits an existing incompatible class.
Bridge is a *design choice up front* to split a hierarchy into two.

---

## 8. Composite

**Intuition:** Treat a tree of objects and a single leaf the same way. Files
and folders; UI containers and widgets; expression trees.

```mermaid
flowchart TB
    Folder1[Folder] --> File1[File]
    Folder1 --> Folder2[Folder]
    Folder2 --> File2[File]
    Folder2 --> File3[File]
```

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

The recursion is invisible to the caller: `root.Size()` works whether `root`
is a single file or a deep tree.

**Gotchas**

- Decide if leaves should expose container methods that error out (`Add`,
  `Remove`) or if the interface stays minimal. Minimal interface = cleaner Go.

---

## 9. Decorator

**Intuition:** Add behavior to an object *without* modifying it or
subclassing. Layers wrap the original, each adding a feature.

This is **the most-used pattern in idiomatic Go** because `net/http` middleware
is exactly this.

```mermaid
flowchart LR
    Req --> Logging --> Auth --> RateLimit --> Handler
```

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

// Compose by wrapping outward-in:
h := logging{next: auth{next: rateLimit{next: realHandler{}}}}
```

The Go-standard idiom uses functions, not structs:

```go
type Middleware func(http.Handler) http.Handler

func chain(h http.Handler, mws ...Middleware) http.Handler {
    for i := len(mws) - 1; i >= 0; i-- { h = mws[i](h) }
    return h
}
```

**Tip to remember:** Decorator = *onion*. Each layer keeps the same shape but
adds a flavor.

**Differs from**

- *Proxy* - same shape, but the wrapper controls *access*, not behavior
  enrichment.
- *Adapter* - different shape on each side.
- *Chain of Responsibility* - chain may stop early and not call the next; a
  decorator always calls through (typically).

---

## 10. Facade

**Intuition:** Hide a chaotic subsystem behind a small, friendly API. The
client shouldn't have to know about the eight collaborators inside.

```mermaid
flowchart LR
    Client --> Facade
    Facade --> Auth
    Facade --> Billing
    Facade --> Inventory
    Facade --> Notify
```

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

**Tip:** Most "service" structs in Go that orchestrate two or more repositories
or clients are facades. Naming them `Service` is fine.

**Differs from Adapter** - Adapter changes one thing's *shape*; Facade hides
many things' *complexity*.

---

## 11. Flyweight

**Intuition:** When you'd have millions of nearly-identical objects, split the
state into *intrinsic* (shared) and *extrinsic* (per-instance), and cache the
shared parts.

Classic example: a text editor with millions of `Character` objects - share the
`Font/Glyph` flyweight; keep only `(x, y, charCode)` per character.

```mermaid
flowchart LR
    Char1[Char x=1 y=1] --> Glyph[Glyph 'A' / Arial 12pt]
    Char2[Char x=2 y=1] --> Glyph
    Char3[Char x=3 y=1] --> Glyph
```

```go
type Glyph struct {
    Char    rune
    Font    string
    Size    int
    Bitmap  []byte // expensive
}

var glyphPool = map[string]*Glyph{}
var poolMu    sync.Mutex

func GlyphFor(c rune, font string, size int) *Glyph {
    key := fmt.Sprintf("%c/%s/%d", c, font, size)
    poolMu.Lock(); defer poolMu.Unlock()
    if g, ok := glyphPool[key]; ok { return g }
    g := &Glyph{Char: c, Font: font, Size: size, Bitmap: rasterize(c, font, size)}
    glyphPool[key] = g
    return g
}
```

**Gotchas**

- Flyweights must be *immutable* (or treated as such) once shared. Otherwise
  one client mutates state another relied on.
- In Go, also consider `sync.Pool` for ephemeral reuse; that's a different
  pattern (object pooling) but fills a similar memory-pressure role.

---

## 12. Proxy

**Intuition:** Stand in for the real object, controlling when and how it's
accessed. Four common flavors:

| Flavor | Purpose |
|---|---|
| Virtual | Lazy-load the heavy real object on first use |
| Protection | Authorize the call before forwarding |
| Remote | Forward across a network (gRPC stubs are proxies) |
| Caching | Memoize results |

```mermaid
flowchart LR
    Client --> Proxy
    Proxy -- "lazy / auth / cache" --> Real[RealSubject]
```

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

**Differs from Decorator** - both share the subject's interface, but Proxy
*controls access* (auth, lazy, remote) while Decorator *enriches behavior*
(logging, formatting). A proxy may refuse to call the real object; a decorator
typically delegates.

---

# Behavioral Patterns

These patterns are about *how objects coordinate* - who calls whom, in what
order, and how state and policy flow through the system.

## 13. Chain of Responsibility

**Intuition:** A request walks down a chain. Each handler either deals with
it or passes to the next. Used for: validation pipelines, request middleware,
help-tier escalation, log filters.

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

**Tip:** The Go idiom for this is *also* "middleware". The distinction from
Decorator: a chain link is *allowed to short-circuit*. Decorators are usually
expected to delegate.

**Gotcha:** Forgetting to set the terminal handler leaves the chain dangling
(`a.next == nil`). Either always set a sentinel "default" handler or check for
nil at each step.

---

## 14. Command

**Intuition:** Wrap an action as an object so it can be queued, logged,
undone, or scheduled. Each command knows *what to do* and on *which receiver*.

```mermaid
flowchart LR
    Invoker --> CmdQueue[(queue)]
    CmdQueue --> Cmd1[Cmd: Open]
    CmdQueue --> Cmd2[Cmd: Close]
    Cmd1 --> Receiver
    Cmd2 --> Receiver
```

In Go, a *command is usually just a function*:

```go
type Command func() error

type Queue struct{ cmds []Command }
func (q *Queue) Submit(c Command) { q.cmds = append(q.cmds, c) }
func (q *Queue) Run() error {
    for _, c := range q.cmds { if err := c(); err != nil { return err } }
    return nil
}

// Usage:
q.Submit(func() error { return door.Open() })
q.Submit(func() error { return light.On() })
```

When you need *undo*, use a struct so the command can carry inverse state:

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

**Differs from Strategy** - Strategy *replaces an algorithm* at a single
point. Command *captures a request* so it can be passed around as data.

---

## 15. Iterator

**Intuition:** Walk a collection without exposing how it's stored internally.

Go has two idiomatic answers:

**(a) `range` and the `for` loop** - for built-in types and slices/maps,
nothing more is needed.

**(b) Channel iterators** - for lazy/infinite sequences:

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

for p := range PrimeStream(ctx) { ... }
```

**(c) Pull-style iterator (Go 1.23+ `iter` package):**

```go
func Reverse[T any](s []T) iter.Seq[T] {
    return func(yield func(T) bool) {
        for i := len(s) - 1; i >= 0; i-- {
            if !yield(s[i]) { return }
        }
    }
}
for v := range Reverse([]int{1, 2, 3}) { ... }
```

**Gotcha:** Channel iterators leak goroutines if the consumer breaks early
without cancelling the context. Always plumb a `context` or a "done" channel.

---

## 16. Mediator

**Intuition:** Instead of N components talking to each other (N² edges), they
all talk to a central mediator (N edges). Think: chatroom, air traffic
controller, UI form coordinator.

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
func (u *User) Say(msg string) { u.room.Send(u.Name, msg) }
func (u *User) Receive(from, msg string) { fmt.Printf("%s -> %s: %s\n", from, u.Name, msg) }
```

**Differs from Facade** - Facade is one-way (clients call into the subsystem).
Mediator is *bidirectional* coordination among peers.

---

## 17. Memento

**Intuition:** Snapshot an object's state so it can be restored later, without
the snapshot exposing the object's internals.

```go
type EditorMemento struct{ content string } // opaque token

type Editor struct{ content string }
func (e *Editor) Type(s string)        { e.content += s }
func (e *Editor) Save() EditorMemento  { return EditorMemento{content: e.content} }
func (e *Editor) Restore(m EditorMemento) { e.content = m.content }

// Usage as undo stack:
type History struct{ stack []EditorMemento }
func (h *History) Push(m EditorMemento)   { h.stack = append(h.stack, m) }
func (h *History) Pop() (EditorMemento, bool) {
    if len(h.stack) == 0 { return EditorMemento{}, false }
    top := h.stack[len(h.stack)-1]
    h.stack = h.stack[:len(h.stack)-1]
    return top, true
}
```

**Tip:** Keep the memento type in the *same package* as the originator, with
unexported fields. The history class can hold mementos but can't peek inside.

**Differs from Prototype** - Prototype clones a *whole* live object. Memento
captures *just enough state to restore*.

---

## 18. Observer

**Intuition:** "Tell me when X changes." A subject keeps a list of subscribers
and notifies them on events.

```mermaid
flowchart LR
    Subject -- event --> Sub1[Observer A]
    Subject -- event --> Sub2[Observer B]
    Subject -- event --> Sub3[Observer C]
```

**Classic** (struct registry):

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

**Channels** (the Go-native flavor): an observer is a channel. Publishing is
a fan-out send.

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
        select { case ch <- e: default: /* slow sub, drop */ }
    }
}
```

**Gotchas**

- Slow subscribers can block publish. Use buffered channels and a drop policy,
  or run delivery in goroutines.
- Don't forget to *unsubscribe* - leaked observers retain whatever they
  reference and prevent GC.
- Be explicit about whether delivery is sync or async; that's an API contract.

---

## 19. State

**Intuition:** When an object's behavior depends on its current state, and the
list of states is finite (and growing), replace the giant `switch` with one
type per state.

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
func (Draft) Approve(*Order) State { return Draft{} }      // no-op
func (Draft) Reject(*Order) State  { return Draft{} }

type Submitted struct{}
func (Submitted) Submit(*Order) State  { return Submitted{} } // idempotent
func (Submitted) Approve(*Order) State { return Approved{} }
func (Submitted) Reject(*Order) State  { return Rejected{} }

type Order struct{ state State }
func (o *Order) Submit()  { o.state = o.state.Submit(o) }
func (o *Order) Approve() { o.state = o.state.Approve(o) }
```

**Differs from Strategy** - Strategy: client *picks* the algorithm once.
State: the object *transitions* among states autonomously based on events.
Same shape, opposite ownership of "who decides".

---

## 20. Strategy

**Intuition:** Plug in interchangeable algorithms at runtime: sort order,
pricing rule, compression codec, retry policy.

```mermaid
flowchart LR
    Context --> Strategy
    Strategy --> AlgoA
    Strategy --> AlgoB
    Strategy --> AlgoC
```

```go
type PricingStrategy func(basePrice int, qty int) int

func Flat(p, q int) int     { return p * q }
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

**Tip to remember:** In Go, a *function value* already *is* a strategy.
Promote to interface only when the strategy needs multiple methods or its own
state.

**Gotcha** - don't ship a strategy that hides important configuration the
caller needs (e.g. tax rate). Make it explicit input, not implicit state.

---

## 21. Template Method

**Intuition:** A base algorithm defines the *skeleton*; subclasses fill in the
varying steps. In Java/C++ this uses inheritance heavily.

Go has no inheritance. The idiomatic equivalent is **strategy injection**:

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

Or, if you want the skeleton on a struct, use embedding + hook methods:

```go
type Report struct{ hooks ReportSteps }
func (r Report) Run() (string, error) { /* same skeleton */ }
```

**Tip:** When you reach for Template Method in Go, ask "is this just a struct
of functions?" Usually yes - which is Strategy in disguise.

---

## 22. Visitor

**Intuition:** You want to add a new *operation* across a class hierarchy
without modifying each class. The visitor walks the tree and dispatches on
type.

```mermaid
flowchart LR
    Visitor -- visits --> File
    Visitor -- visits --> Folder
    Visitor -- visits --> Symlink
```

**Classic dispatch** (double dispatch via methods):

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
func (s *SizeVisitor) VisitFile(f *File)     { s.Total += f.Bytes }
func (s *SizeVisitor) VisitFolder(*Folder)   {}
```

**Go-idiomatic shortcut** - if you control the types, a `switch` on type is
often clearer:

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

**When to actually use Visitor in Go:** when the *same set of types* gets many
unrelated operations (size, render, export, validate), and you don't want
each operation tangled inside the node types.

**Gotcha:** Adding a new node type forces every visitor to update. Classic
Visitor is closed to new nodes, open to new operations. If your axis is
"more node types", don't use Visitor.

---

# Pattern Cousins: Visual Cheat Sheet

The hardest part of patterns is telling near-cousins apart. Here are the
common confusions side by side.

```mermaid
flowchart TB
    subgraph "Adapter vs Decorator vs Proxy (same shape, different intent)"
        direction LR
        AD[Adapter<br/>changes interface]
        DC[Decorator<br/>adds behavior]
        PX[Proxy<br/>controls access]
    end
```

| If you need to... | Use |
|---|---|
| Make incompatible APIs talk | Adapter |
| Wrap-in features without changing the type | Decorator |
| Lazy-load, authorize, cache, or remote-stub | Proxy |
| Walk through a chain that may short-circuit | Chain of Responsibility |
| Turn a request into a value you can queue / undo | Command |
| Pick an algorithm at runtime | Strategy |
| Have the object's behavior follow an FSM | State |
| Add operations to a closed type hierarchy | Visitor |
| Snapshot state for undo | Memento |
| Build a complex object step-by-step | Builder |
| Hide a noisy subsystem behind one call | Facade |
| Share lots of small immutable objects | Flyweight |

---

# Anti-Patterns Specific to Go

A few traps that show up when developers translate Java/C# patterns literally.

1. **Big interfaces.** Go interfaces should be small (`io.Reader` is one
   method). A 12-method `IRepository` is a Java tell.
2. **Abstract Factory for everything.** Most "factories" in Go are just
   `NewFoo(...) Foo`. You don't need a hierarchy.
3. **Class-style Builder when functional options would do.** Reach for the
   fluent struct builder only when steps must be ordered or validated
   mid-build.
4. **Implementing Observer with shared slices and no `sync.RWMutex`.** Either
   protect access or switch to channels.
5. **Template Method via embedding hacks.** Embedding does not give you
   virtual dispatch. The base method calling `b.hook()` still binds at compile
   time. Use a `Hook func()` field.
6. **Visitor when a type switch is clearer.** If the types live in your own
   package and there are only two or three operations, a `switch t := n.(type)`
   is more readable.
7. **Premature pattern naming.** Patterns earn their name by *recurring*. The
   first time you see a shape, just write the code. Name it when you see it
   the third time.

---

# A Final Mental Map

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

**Three takeaways for interviews and real systems:**

1. Name the *intent* of the pattern, not just its structure. "I'd use
   Decorator here because I want to add retry behavior without touching the
   client" is a far better answer than "I'd use Decorator."
2. In Go, **composition + small interfaces + first-class functions** absorbs
   half the GoF book. Don't import Java taxonomy when a `func` will do.
3. Patterns are vocabulary, not architecture. The architecture is your
   *boundaries* - which module owns what state, what's read vs. written,
   where the seams are. Patterns are just the local moves you make inside
   those boundaries.
