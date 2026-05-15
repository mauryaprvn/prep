# LRU Cache LLD

## Interview Positioning

The interviewer is not testing whether you can recite "HashMap plus doubly linked
list". That answer is the floor — leetcode-grade. At staff level the test is:

- Can you turn a vague "design an LRU cache" prompt into a **typed public API**
  that a library consumer would happily import?
- Do you understand why **two data structures must be mutated together as one
  atomic step**, and what that implies for locking?
- Can you make the eviction policy **pluggable** without leaking list internals
  through the interface (Strategy, OCP)?
- Do you know when a single `sync.Mutex` stops scaling, and what the next
  defensible step is (sharded cache) — quantified, not hand-waved?
- Can you cleanly compose **TTL, stats, eviction listeners, and loading**
  without bloating the core type? (Decorator + Observer.)

A shallow answer ships one struct with a mutex. A staff-level answer ships an
interface, a default implementation, and a clear extension story for TTL,
sharding, eviction callbacks, and alternative policies — with the **lock-scope
invariant** stated explicitly.

---

## What Are We Designing?

A bounded, in-process key-value cache with **O(1) Get and Put** that evicts the
least recently used entry when full. It must be safe for concurrent use, support
generics over key and value types, allow alternative eviction policies, and
compose cleanly with TTL, statistics, and eviction callbacks.

Out of scope: distributed cache coherence, persistence, replication, RPC
surface. Those are HLD concerns and belong in `../system-design/`.

---

## Clarifying Questions

| Question | What it changes |
| --- | --- |
| Capacity bound: item count or bytes? | Bytes-based requires a `Weigher[V]` function and changes the eviction loop from "if len > cap" to "while bytes > cap". |
| Single-process only, or sharded for high QPS? | Single mutex is fine to ~1M ops/sec; beyond that we need a sharded cache (N independent shards, hashed by key). |
| TTL required? | Adds an `expiresAt` field on `Entry` and a lazy-expiry check in `Get`; optionally a background janitor goroutine. |
| Pluggable eviction policy (LFU, ARC, LRU-K)? | Drives Strategy pattern: `Policy` interface with `OnAccess` / `OnInsert` / `Evict` hooks; default impl is LRU. |
| Need eviction callback (write-back, metrics)? | Adds an `EvictionListener[K,V]` invoked **outside the lock** to avoid deadlocks and slow callbacks holding the cache. |
| `Get` on miss: error or `(zero, false)`? | Idiomatic Go: `(V, bool)`. Errors are reserved for system failures, not control flow. |
| Does `Put` on an existing key refresh recency? | Yes — `Put` semantically counts as access. State this in the contract; reviewers always probe it. |
| Does `Peek` (read without affecting recency) need to exist? | If yes, add a separate method; do not overload `Get` with a flag — that violates ISP. |

**Assumptions for the rest of this note**: count-bounded capacity, generic
`Cache[K comparable, V any]`, single-process with a configurable shard count
(default 1 = simple mutex), optional TTL, pluggable policy with LRU as default,
optional eviction listener, `Get` returns `(V, bool)`, `Put` refreshes recency,
`Peek` is a separate read-only method.

---

## How We Derive the Entities

Nouns from the problem: *cache, key, value, entry, capacity, eviction,
recency, access order, hash map, linked list, node, policy, expiry, listener,
stats*.

| Noun | Keep? | Reason |
| --- | --- | --- |
| Cache | ✅ | The public facade — implements `Cache[K,V]`. |
| Key, Value | ✅ as type parameters | Generic; not entities of their own. |
| Entry | ✅ | The unit of storage — pairs `(key, value, metadata)` and embeds the recency-list node. Single owning struct so the map and list point to the same memory. |
| Capacity | ❌ → field | A scalar configuration value, not an entity. Lives on `Cache`. |
| Eviction | ❌ → operation | A verb performed by the `Policy`. |
| Recency / Access order | ✅ → DoublyLinkedList | A data structure with its own invariants (head = most recent, tail = least). Encapsulated inside `lruPolicy`, not exposed. |
| Hash map | ❌ → field | Standard `map[K]*Entry`; no need to wrap it. |
| Node | ❌ → merged into Entry | Two heap allocations per insert is wasteful. Embed list pointers directly in `Entry`. Staff-level optimisation. |
| Policy | ✅ | Strategy interface. Default impl owns the DLL. Swappable for LFU, ARC, LRU-K. |
| Expiry / TTL | ✅ → decorator + field | `expiresAt` on `Entry`; lazy check on `Get`. A janitor goroutine is optional and added as a decorator. |
| Listener | ✅ | Observer for evictions. Called outside the lock. |
| Stats | ✅ → decorator | Hits, misses, evictions. Wrapped as a `Cache` decorator so the core stays single-purpose. |
| Clock | ✅ | Injectable for deterministic TTL tests — same pattern as the rate-limiter note. |

Surviving entities and their **single-sentence responsibilities**:

- `Cache[K,V]` — public facade; coordinates lookup, policy callbacks, and listener notification under the correct lock scope.
- `Entry[K,V]` — the in-cache record holding key, value, optional `expiresAt`, and embedded prev/next pointers for the recency list.
- `Policy[K,V]` — strategy that decides which entry to evict and how access reorders state.
- `lruPolicy[K,V]` — default `Policy`; owns a sentinel-bounded doubly linked list and provides O(1) move-to-head / pop-tail.
- `EvictionListener[K,V]` — observer called outside the lock when an entry is removed.
- `Clock` — `Now() time.Time`; production wraps `time.Now`, tests use a frozen clock.
- `StatsCache[K,V]` — decorator that records hits / misses / evictions.
- `ShardedCache[K,V]` — decorator that hashes the key into N independent caches.

---

## Design Patterns Used (and Why)

| Pattern | Where | Why it fits |
| --- | --- | --- |
| Strategy | `Policy[K,V]` interface | Eviction is the one thing most likely to change (LRU → LFU → ARC → LRU-K). Isolating it keeps `Cache` closed for modification, open for extension. |
| Composite struct (Entry holds list pointers) | `Entry[K,V]` | Avoids the two-allocation, two-indirection cost of a separate `Node` struct. The map and the list both point to the same heap object, so the move-to-head step is O(1) without a second lookup. |
| Decorator | `StatsCache`, `LoadingCache`, `ShardedCache`, `TTLCache` | Cross-cutting concerns wrap the core. The core stays single-purpose; users compose only what they need. |
| Observer | `EvictionListener` | Eviction is an event the cache emits; listeners (metrics, write-back, audit) subscribe without coupling. |
| Facade | `Cache[K,V]` interface | Users see `Get / Put / Peek / Delete / Len` — never `Policy`, `Entry`, or list internals. |
| Builder | `NewCache[K,V](opts ...Option)` | Many optional knobs (capacity, TTL, policy, listener, shards, clock). A variadic functional-options builder beats a constructor with eight parameters. |
| Sentinel nodes | inside `lruPolicy` | Head and tail sentinels eliminate every `if head == nil` / `if tail == nil` branch in insert/remove. Code shrinks ~40%. |

### SOLID in This Design

- **SRP** — Each type has one reason to change:
  - `Cache[K,V]` only changes if the public contract changes.
  - `lruPolicy` only changes if the recency-tracking algorithm changes.
  - `StatsCache` only changes if the metric set changes.
  - `ShardedCache` only changes if the sharding function changes.
- **OCP** — Adding LFU requires writing one new `Policy` implementation; zero
  lines change in `Cache`, `Entry`, or any decorator. Same for adding a Redis
  backend (new `Cache` implementation, same interface).
- **LSP** — Every `Policy` implementation must guarantee: `OnAccess` and
  `OnInsert` complete in O(1) amortised; `Evict` returns the entry the policy
  selects for removal **without** removing it from the map (the cache owns the
  map). Substituting LRU for LFU must not change correctness of `Cache`'s
  callers, only their hit ratio.
- **ISP** — `Policy` is deliberately split from `Cache`. Resist the urge to add
  `Policy.Get` / `Policy.Put` — that pushes the map into the policy and forces
  every alternative policy to re-implement map operations. The policy only
  observes; the cache stores.
- **DIP** — `Cache` depends on the `Policy` and `Clock` **interfaces**, not on
  `lruPolicy` or `time.Now`. Wiring happens in `NewCache`; no `new(lruPolicy)`
  appears inside business logic.

---

## Core Types

### Primitives and Configuration

```go
// Option configures a Cache at construction. Functional options keep
// NewCache's signature stable as new knobs are added.
type Option[K comparable, V any] func(*config[K, V])

type config[K comparable, V any] struct {
    capacity int
    policy   Policy[K, V]
    ttl      time.Duration         // 0 == disabled
    clock    Clock
    listener EvictionListener[K, V]
    shards   int                   // 1 == unsharded
}

func WithCapacity[K comparable, V any](n int) Option[K, V] { /* ... */ }
func WithTTL[K comparable, V any](d time.Duration) Option[K, V] { /* ... */ }
func WithPolicy[K comparable, V any](p Policy[K, V]) Option[K, V] { /* ... */ }
func WithListener[K comparable, V any](l EvictionListener[K, V]) Option[K, V] { /* ... */ }
func WithShards[K comparable, V any](n int) Option[K, V] { /* ... */ }
func WithClock[K comparable, V any](c Clock) Option[K, V] { /* ... */ }
```

### Value Types (immutable to the outside)

```go
// Entry is the in-cache record. Fields are unexported because the list
// pointers are an implementation detail of lruPolicy. Callers never see Entry.
type Entry[K comparable, V any] struct {
    key       K
    value     V
    expiresAt time.Time     // zero == no expiry
    prev      *Entry[K, V]
    next      *Entry[K, V]
}

// EvictionReason tells listeners why an entry left the cache.
// A typed enum, not a string, because callers branch on it.
type EvictionReason int

const (
    ReasonCapacity EvictionReason = iota // cache was full; LRU evicted
    ReasonExpired                        // TTL elapsed
    ReasonExplicit                       // caller invoked Delete
    ReasonReplaced                       // Put overwrote an existing key
)
```

### Interfaces

```go
// Cache is the public facade. Implemented by lruCache, StatsCache,
// ShardedCache, LoadingCache. Callers depend only on this interface.
type Cache[K comparable, V any] interface {
    Get(key K) (V, bool)         // updates recency
    Peek(key K) (V, bool)        // does not update recency
    Put(key K, value V)          // refreshes recency; may evict
    Delete(key K) bool           // returns whether key was present
    Len() int
    Purge()
}

// Policy decides eviction order. Implemented by lruPolicy (default),
// lfuPolicy, arcPolicy. Called by lruCache while holding the cache lock.
//
// Contract: every method MUST be O(1) amortised. Implementations must not
// touch the map — the cache owns it. Implementations must not call back
// into Cache — that would invert the dependency.
type Policy[K comparable, V any] interface {
    OnInsert(e *Entry[K, V])              // entry just added
    OnAccess(e *Entry[K, V])              // entry was Get'd
    OnRemove(e *Entry[K, V])              // entry being deleted; unhook it
    Evict() *Entry[K, V]                  // pick a victim and unhook it
    Len() int
}

// Clock is the time source. Production: realClock{} (wraps time.Now).
// Tests: a frozen clock advanced explicitly.
type Clock interface {
    Now() time.Time
}

// EvictionListener is the observer hook. Invoked OUTSIDE the cache lock so a
// slow listener cannot block other callers and so a listener that re-enters
// the cache (e.g. write-back to a slower store) cannot deadlock.
type EvictionListener[K comparable, V any] interface {
    OnEvict(key K, value V, reason EvictionReason)
}
```

---

## Entity and Communication Diagram

![Facade + Strategy + Decorators — every cross-cutting concern is a wrapper](assets/lru-cache/05-class-design.svg)

```mermaid
classDiagram
    %% ── Interfaces ─
    class Cache~K,V~ {
      <<interface>>
      +Get(K) (V, bool)
      +Peek(K) (V, bool)
      +Put(K, V) void
      +Delete(K) bool
      +Len() int
      +Purge() void
    }
    class Policy~K,V~ {
      <<interface>>
      +OnInsert(Entry) void
      +OnAccess(Entry) void
      +OnRemove(Entry) void
      +Evict() Entry
      +Len() int
    }
    class Clock {
      <<interface>>
      +Now() time.Time
    }
    class EvictionListener~K,V~ {
      <<interface>>
      +OnEvict(K, V, EvictionReason) void
    }

    %% ── Core concrete ─
    class lruCache~K,V~ {
      -mu sync.Mutex
      -items map~K~Entry
      -capacity int
      -ttl time.Duration
      -policy Policy
      -clock Clock
      -listener EvictionListener
      +Get(K) (V, bool)
      +Peek(K) (V, bool)
      +Put(K, V) void
      +Delete(K) bool
      +Len() int
      +Purge() void
    }
    class lruPolicy~K,V~ {
      -head Entry
      -tail Entry
      -size int
      +OnInsert(Entry) void
      +OnAccess(Entry) void
      +OnRemove(Entry) void
      +Evict() Entry
      +Len() int
    }

    %% ── Decorators ─
    class StatsCache~K,V~ {
      -inner Cache
      -hits atomic.Uint64
      -misses atomic.Uint64
      -evictions atomic.Uint64
      +Get(K) (V, bool)
      +Put(K, V) void
      +Stats() Stats
    }
    class ShardedCache~K,V~ {
      -shards Cache
      -hash func(K) uint64
      +Get(K) (V, bool)
      +Put(K, V) void
    }
    class LoadingCache~K,V~ {
      -inner Cache
      -loader func(K) (V, error)
      -inflight singleflight.Group
      +Get(K) (V, error)
    }

    %% ── Value types ─
    class Entry~K,V~ {
      +key K
      +value V
      +expiresAt time.Time
      +prev Entry
      +next Entry
    }

    %% ── Realizations ─
    Cache <|.. lruCache
    Cache <|.. StatsCache
    Cache <|.. ShardedCache
    Cache <|.. LoadingCache
    Policy <|.. lruPolicy

    %% ── Aggregations / dependencies ─
    lruCache o-- "1" Policy : injected
    lruCache o-- "1" Clock : injected
    lruCache o-- "0..1" EvictionListener : optional
    lruCache *-- "*" Entry : owns
    lruPolicy --> "*" Entry : threads via prev/next
    StatsCache o-- "1" Cache : wraps
    ShardedCache *-- "*" Cache : owns shards
    LoadingCache o-- "1" Cache : wraps
```

The diagram captures three layers: the facade (`Cache`), the strategy
(`Policy`), and the cross-cutting decorators. Note that `Entry` is **composed**
by `lruCache` (the cache owns its lifetime) and merely **referenced** by
`lruPolicy` through prev/next pointers — the policy never allocates or frees
entries.

---

## Conceptual Foundation: Why a HashMap *and* a Doubly Linked List?

![Two indexes, one record — the central LRU insight](assets/lru-cache/01-shared-entry-two-views.svg)

The core insight is that LRU needs **two access paths to the same record**:

1. **By key** — for `Get(key)` and `Put(key, ...)`. Requires O(1) lookup → hash map.
2. **By recency order** — for `Evict()` to find the least recent entry. Requires
   O(1) insertion, O(1) removal from the middle, and O(1) access to both ends →
   doubly linked list with sentinels.

Three properties make this combination work:

- **Shared identity.** The map's value type is `*Entry`, not `V`. The list
  threads the same `*Entry` instances. One heap object, two indexes — no
  synchronisation between them is needed because they point at the same memory.
- **O(1) unlink.** Because every map hit hands the cache a pointer to the
  entry, the cache can splice it out of the list in constant time without
  walking. A singly linked list would require an O(n) scan to find the
  predecessor.
- **O(1) tail access.** The tail sentinel makes "the LRU entry" a single
  pointer dereference (`tail.prev`). No traversal, no extra bookkeeping.

The alternative — a balanced BST keyed by last-access time — gives O(log n) for
both lookup and eviction. That's worse on every operation and harder to write
correctly. We reject it.

---

## Why Not a Simple/Naive Approach?

![Why the three naive alternatives all fail on one hot operation](assets/lru-cache/04-why-not-naive.svg)

### Naive: Just a HashMap with a `lastAccess` timestamp

```
ops: Put(A,1), Put(B,2), Put(C,3), Get(A), Put(D,4)  // cap=3, must evict B
```

Eviction step requires finding the minimum `lastAccess` across all entries —
**O(n)**. With 1M entries that's 1M comparisons per eviction. On a hot cache,
evictions can run at insert frequency. Unacceptable.

### Naive: HashMap + slice/array ordered by recency

```
ops: Get(B)  // B is at index 7
move-to-head: shift indices 0..6 down by one, write B at 0
              → O(n) memcpy
```

Move-to-front on a slice is **O(n)**. A 1M-entry cache moves up to 1M pointers
on every `Get` hit. The whole point of an LRU is that `Get` is hot, so this is
the worst possible place for an O(n) cost.

### Naive: HashMap + singly linked list

```
list:  HEAD → A → B → C → D → NIL
                     ^
                  remove C
```

To unlink C in a singly linked list you need the predecessor (B). With only a
forward pointer you scan from HEAD until `node.next == C` — **O(n)**.

### Chosen: HashMap + Doubly Linked List with Sentinels

Every operation — lookup, move-to-head, evict-tail, insert-at-head, delete — is
**O(1)**. The sentinels eliminate null-checks. The map and list share `*Entry`,
so we never search twice.

---

## Chosen Algorithm — Visualised

![Get hit — unlink and insert-after-head in 6 pointer writes](assets/lru-cache/02-get-move-to-head.svg)

![Put at capacity — evict tail.prev, then insert at head](assets/lru-cache/03-put-eviction.svg)

```
Initial cache (capacity 3, currently 2 entries):

      MRU                   LRU
  HEAD ⇄ [A] ⇄ [B] ⇄ TAIL
  map:   { A:•, B:• }
```

### Case 1: `Get(A)` — hit, move to head

```
Before:  HEAD ⇄ [A] ⇄ [B] ⇄ TAIL          (A already at head)
After:   HEAD ⇄ [A] ⇄ [B] ⇄ TAIL          (no-op, but still O(1) safe)

Before:  HEAD ⇄ [B] ⇄ [A] ⇄ TAIL          (A in middle)
Step:    unlink A:   B.next = TAIL,  TAIL.prev = B
         insert A:   A.prev = HEAD, A.next = B, HEAD.next = A, B.prev = A
After:   HEAD ⇄ [A] ⇄ [B] ⇄ TAIL
```

### Case 2: `Get(X)` — miss

```
Return zero value and false. No structural change.
```

### Case 3: `Put(C, 3)` with spare capacity

```
Before:  HEAD ⇄ [A] ⇄ [B] ⇄ TAIL          (size 2, cap 3)
Step:    allocate Entry{C, 3}
         insert at head:  HEAD ⇄ [C] ⇄ [A] ⇄ [B] ⇄ TAIL
         map: { A:•, B:•, C:• }
After:   size = 3
```

### Case 4: `Put(D, 4)` at full capacity — evict tail

```
Before:  HEAD ⇄ [C] ⇄ [A] ⇄ [B] ⇄ TAIL    (size 3, cap 3)
Step 1:  victim = TAIL.prev = B
Step 2:  unlink victim:  A.next = TAIL, TAIL.prev = A
Step 3:  delete map[B.key]
Step 4:  insert D at head
After:   HEAD ⇄ [D] ⇄ [C] ⇄ [A] ⇄ TAIL    (B evicted)
         listener.OnEvict(B.key, B.value, ReasonCapacity)   // OUTSIDE lock
```

### Case 5: `Put(A, 99)` — existing key

```
Before:  HEAD ⇄ [B] ⇄ [A] ⇄ TAIL
Step 1:  found in map → update A.value = 99
Step 2:  move A to head
After:   HEAD ⇄ [A] ⇄ [B] ⇄ TAIL
         listener.OnEvict(A.key, oldValue, ReasonReplaced)  // OUTSIDE lock
```

### Case 6: `Get(E)` where E has expired

```
TTL check happens at the start of Get:
   if now.After(entry.expiresAt) {
       removeLocked(entry)                                // unlink + map delete
       deferListener(ReasonExpired, entry.key, entry.value)
       return zero, false
   }
```

Expiry is **lazy**: a TTL'd entry that nobody reads sits in the cache until it
is the LRU victim. That's intentional — it avoids a background goroutine for
the common case. A janitor decorator is offered for cases where memory pressure
matters more than simplicity.

---

## Chosen Algorithm — Code

The Policy implementation. Sentinels collapse all edge cases.

```go
type lruPolicy[K comparable, V any] struct {
    head Entry[K, V]   // sentinel; head.next is the MRU entry
    tail Entry[K, V]   // sentinel; tail.prev is the LRU entry
    size int
}

func newLRUPolicy[K comparable, V any]() *lruPolicy[K, V] {
    p := &lruPolicy[K, V]{}
    p.head.next = &p.tail
    p.tail.prev = &p.head
    return p
}

func (p *lruPolicy[K, V]) OnInsert(e *Entry[K, V]) {
    p.insertAfterHead(e)
    p.size++
}

func (p *lruPolicy[K, V]) OnAccess(e *Entry[K, V]) {
    p.unlink(e)
    p.insertAfterHead(e)
}

func (p *lruPolicy[K, V]) OnRemove(e *Entry[K, V]) {
    p.unlink(e)
    p.size--
}

func (p *lruPolicy[K, V]) Evict() *Entry[K, V] {
    if p.size == 0 {
        return nil
    }
    victim := p.tail.prev
    p.unlink(victim)
    p.size--
    return victim
}

func (p *lruPolicy[K, V]) Len() int { return p.size }

// insertAfterHead and unlink are the only two routines that touch list
// pointers. Concentrating pointer arithmetic in two places is the single
// biggest correctness lever in this design.

func (p *lruPolicy[K, V]) insertAfterHead(e *Entry[K, V]) {
    e.prev = &p.head
    e.next = p.head.next
    p.head.next.prev = e
    p.head.next = e
}

func (p *lruPolicy[K, V]) unlink(e *Entry[K, V]) {
    e.prev.next = e.next
    e.next.prev = e.prev
    e.prev = nil // help GC and catch double-unlink bugs
    e.next = nil
}
```

The cache. Lock scope is the staff-level signal — narrow, and explicit.

```go
type lruCache[K comparable, V any] struct {
    mu       sync.Mutex
    items    map[K]*Entry[K, V]
    capacity int
    ttl      time.Duration
    policy   Policy[K, V]
    clock    Clock
    listener EvictionListener[K, V]   // may be nil
}

func (c *lruCache[K, V]) Get(key K) (V, bool) {
    var zero V

    c.mu.Lock()
    e, ok := c.items[key]
    if !ok {
        c.mu.Unlock()
        return zero, false
    }
    if c.expired(e) {
        c.removeLocked(e)
        k, v := e.key, e.value
        c.mu.Unlock()
        c.notify(k, v, ReasonExpired)        // OUTSIDE the lock
        return zero, false
    }
    c.policy.OnAccess(e)
    v := e.value
    c.mu.Unlock()
    return v, true
}

func (c *lruCache[K, V]) Put(key K, value V) {
    var (
        evictedKey   K
        evictedValue V
        evictedReason EvictionReason
        notify       bool
    )

    c.mu.Lock()
    if e, ok := c.items[key]; ok {
        evictedKey, evictedValue, evictedReason, notify = e.key, e.value, ReasonReplaced, c.listener != nil
        e.value = value
        if c.ttl > 0 {
            e.expiresAt = c.clock.Now().Add(c.ttl)
        }
        c.policy.OnAccess(e)
        c.mu.Unlock()
        if notify {
            c.listener.OnEvict(evictedKey, evictedValue, evictedReason)
        }
        return
    }

    if c.policy.Len() >= c.capacity {
        victim := c.policy.Evict()
        delete(c.items, victim.key)
        evictedKey, evictedValue, evictedReason, notify = victim.key, victim.value, ReasonCapacity, c.listener != nil
    }

    e := &Entry[K, V]{key: key, value: value}
    if c.ttl > 0 {
        e.expiresAt = c.clock.Now().Add(c.ttl)
    }
    c.items[key] = e
    c.policy.OnInsert(e)
    c.mu.Unlock()

    if notify {
        c.listener.OnEvict(evictedKey, evictedValue, evictedReason)
    }
}

func (c *lruCache[K, V]) Peek(key K) (V, bool) {
    var zero V
    c.mu.Lock()
    defer c.mu.Unlock()
    e, ok := c.items[key]
    if !ok || c.expired(e) {
        return zero, false
    }
    return e.value, true
}

func (c *lruCache[K, V]) Delete(key K) bool {
    c.mu.Lock()
    e, ok := c.items[key]
    if !ok {
        c.mu.Unlock()
        return false
    }
    c.removeLocked(e)
    k, v := e.key, e.value
    notify := c.listener != nil
    c.mu.Unlock()
    if notify {
        c.listener.OnEvict(k, v, ReasonExplicit)
    }
    return true
}

func (c *lruCache[K, V]) removeLocked(e *Entry[K, V]) {
    delete(c.items, e.key)
    c.policy.OnRemove(e)
}

func (c *lruCache[K, V]) expired(e *Entry[K, V]) bool {
    return c.ttl > 0 && c.clock.Now().After(e.expiresAt)
}

func (c *lruCache[K, V]) notify(k K, v V, r EvictionReason) {
    if c.listener != nil {
        c.listener.OnEvict(k, v, r)
    }
}
```

**Why is `Get` under a write-equivalent lock and not an `RWMutex.RLock`?**
Because `Get` mutates the recency list. A read-write mutex would be a
correctness bug: two concurrent `Get`s would race on `policy.OnAccess`.
`RWMutex` only helps when reads are genuinely read-only — they aren't here.

---

## Concurrency Model

![Lock scope timeline — capture (k, v, reason), unlock, then notify](assets/lru-cache/06-lock-scope-timeline.svg)

```
            ┌──────────────────────────────────────────────────────┐
            │  caller goroutines (N)                               │
            │     Get / Put / Delete                               │
            └──────────────┬───────────────────────────────────────┘
                           │
                           ▼ acquire mu (Lock)
            ┌──────────────────────────────────────────────────────┐
            │  critical section — sole writer of map + DLL         │
            │     map lookup / insert / delete                     │
            │     policy.OnAccess / OnInsert / OnRemove / Evict    │
            │     capture (k, v, reason) into local variables      │
            └──────────────┬───────────────────────────────────────┘
                           │
                           ▼ release mu (Unlock)
            ┌──────────────────────────────────────────────────────┐
            │  post-lock side effects                              │
            │     listener.OnEvict(k, v, reason)                   │
            └──────────────────────────────────────────────────────┘
```

The single ownership invariant: **the cache's `map[K]*Entry` and the policy's
linked list are written by exactly one goroutine at a time — the one holding
`c.mu`.**

### Why not RWMutex?

Every `Get` calls `policy.OnAccess`, which is a write to the linked list. Two
parallel `RLock`-protected `Get`s would race on `unlink`/`insertAfterHead`.
Using `RWMutex` would either be incorrect (data race) or require dropping the
recency update on read, which makes it not-LRU. Reject.

### Why not a per-key lock?

Per-key locks don't help: every operation also writes the **global** recency
list. There is no per-key data structure to protect — the recency order is
inherently global.

### When the single mutex stops scaling: sharding

![ShardedCache — N independent caches, hashed by key, no shared mutex](assets/lru-cache/07-sharded-cache.svg)

At ~1M ops/sec on a single core's mutex, we hit contention. The fix is **N
independent caches, hashed by key**.

```
                  ┌─────────── ShardedCache ───────────┐
                  │   hash(key) % N                    │
                  │     ├── shard[0]: lruCache(cap/N)  │
                  │     ├── shard[1]: lruCache(cap/N)  │
                  │     │      ...                     │
                  │     └── shard[N-1]: lruCache(cap/N)│
                  └────────────────────────────────────┘
```

```go
type ShardedCache[K comparable, V any] struct {
    shards []Cache[K, V]
    hash   func(K) uint64
}

func (s *ShardedCache[K, V]) shardFor(k K) Cache[K, V] {
    return s.shards[s.hash(k)%uint64(len(s.shards))]
}

func (s *ShardedCache[K, V]) Get(k K) (V, bool)   { return s.shardFor(k).Get(k) }
func (s *ShardedCache[K, V]) Put(k K, v V)        { s.shardFor(k).Put(k, v) }
func (s *ShardedCache[K, V]) Delete(k K) bool     { return s.shardFor(k).Delete(k) }
func (s *ShardedCache[K, V]) Len() int {
    n := 0
    for _, sh := range s.shards { n += sh.Len() }
    return n
}
```

Sharding cost: `Len()` is now O(N) shards and is not a snapshot — it can be
stale if writes happen during iteration. Document this. The hit-ratio cost of
sharding is typically <1% even at N=64 because each shard sees a roughly
uniform key sample.

Tuning: shards = `runtime.NumCPU()` is a good default; doubling to 2× NumCPU
helps under bursty contention.

---

## Communication Protocol — Eviction Listener

The listener is the only interaction across the lock boundary. The protocol:

- The listener interface is **synchronous from the cache's perspective**, but
  invoked **outside the critical section**. The cache captures the
  `(key, value, reason)` triple into stack locals while holding the lock,
  unlocks, then calls `listener.OnEvict`.
- The cache **never** calls the listener while holding the lock. Two reasons:
  - **Deadlock**: a listener that writes through to a backing store and then
    re-reads the cache (`cache.Get`) would deadlock on `c.mu`.
  - **Latency**: a slow listener (network write-back) would block every other
    cache op for the duration of the I/O. Holding a lock across I/O is a
    well-known anti-pattern.
- A listener that needs to be asynchronous wraps itself: it pushes the event
  onto a buffered channel and returns immediately. The cache stays oblivious.

```go
type AsyncListener[K comparable, V any] struct {
    events chan evictEvent[K, V]
}

func (a *AsyncListener[K, V]) OnEvict(k K, v V, r EvictionReason) {
    select {
    case a.events <- evictEvent[K, V]{k, v, r}:
    default: // drop on overflow; metrics count drops
    }
}
```

---

## Key Design Decisions and Rejected Alternatives

### Decision: Single combined struct (`Entry`) holding list pointers

**Chosen:** Embed `prev`/`next` directly in `Entry`. The map and list share one
heap allocation per cache entry.

**Rejected: separate `Node` struct wrapping `Entry`.** Doubles allocations,
doubles pointer-chasing on every `Get`. Costs ~24 bytes per entry and an extra
cache miss. Indefensible at scale.

**Rejected: `container/list` from the standard library.** It allocates a `list.Element`
per insert, hides pointers behind an opaque type, and forces an `interface{}`
boxing of the value (pre-generics) or an extra indirection (post-generics).
Hand-rolling the DLL is ~30 lines and erases all three costs.

### Decision: Lazy TTL expiry by default

![TTL flow — lazy expiry on Get/Peek; rejected alternatives side-by-side](assets/lru-cache/08-ttl-lazy-expiry.svg)

**Chosen:** Check `expiresAt` on `Get` and `Peek`. No background goroutine.

**Rejected: eager expiry via janitor goroutine.** Adds a goroutine per cache
plus a wakeup interval to tune. For caches with high churn, lazy expiry is free
because LRU will evict expired entries quickly anyway. Offer the janitor as an
opt-in decorator for memory-pressure-sensitive use cases.

**Rejected: per-entry timer (`time.AfterFunc`).** One timer per entry is
catastrophic — 1M timers shred the runtime timer heap. Not viable.

### Decision: Listener invoked outside the lock

**Chosen:** Capture the eviction tuple under lock; release; then call listener.

**Rejected: listener inside lock.** Deadlock if the listener calls back into
the cache; tail-latency disaster if the listener does I/O. Both are realistic
listener behaviours (write-back, metrics export).

### Decision: `RWMutex` rejected in favour of `Mutex`

**Chosen:** Plain `sync.Mutex`.

**Rejected: `sync.RWMutex` with `Get` taking RLock.** Incorrect — `Get`
mutates the recency list. Using `RWMutex` either races on the list or silently
drops recency updates on reads, which defeats the cache.

### Decision: Sharded cache as a decorator, not a builtin mode

**Chosen:** `ShardedCache[K,V]` wraps N `Cache[K,V]` instances behind the same
interface. Default deployment is one shard (no decorator).

**Rejected: shards baked into `lruCache`.** Bloats the core type, forces every
test through sharding logic, complicates `Peek`/`Delete` semantics. The
decorator approach keeps `lruCache` minimal and lets callers opt into
contention reduction only when measured.

### Decision: Stats as a decorator, not a built-in field

**Chosen:** `StatsCache[K,V]` wraps a `Cache[K,V]` and increments
`atomic.Uint64` counters around delegated calls.

**Rejected: stats fields on `lruCache`.** Forces every consumer to pay the
atomic-increment cost (which is non-trivial under heavy contention). Adds
fields that 80% of users don't need. Pure SRP violation.

---

## Edge Cases the Interviewer Will Probe

| Scenario | Handling |
| --- | --- |
| `capacity == 0` at construction | Reject in `NewCache`; return an error. A zero-capacity LRU is a no-op cache and almost always a config bug. |
| `Put` of an existing key when cache is at capacity | Update in place and move to head; **no eviction**. The size doesn't change. Common interview gotcha — candidates often evict needlessly. |
| Two goroutines `Get` the same key concurrently | Serialised by `c.mu`. Both see the same value; one of them ends up with the entry at head, the other is a no-op move. No race. |
| Listener panics | The cache must not deadlock or leak the mutex. Because the listener runs **after** `Unlock`, a panic propagates up without holding the lock. A `defer recover()` wrapper around `OnEvict` is a sensible default for production listeners; the cache itself stays panic-transparent. |
| TTL hit at the moment of `Get` | Lazy-removed inside `Get` under the lock; listener fires with `ReasonExpired` after unlock; caller sees `(zero, false)`. |
| `Delete` of an absent key | Returns `false`, no listener fire. Idempotent. |
| `Purge` while concurrent ops in flight | `Purge` acquires `c.mu`, walks the list, fires listeners after unlock. Concurrent ops queue. Document that `Purge` is O(n) and serialised. |
| Iteration / snapshot for tests | Provide `Keys()` and `Snapshot()` methods that copy under the lock. Iterating live data is unsafe — never expose the internal map. |
| Generic key type that is a pointer (e.g. `*User`) | Allowed (it is `comparable`). Document that the cache compares pointer identity, not deep equality — usually footgun territory. |
| Eviction listener that re-enters the cache | Safe by construction — listener runs after `Unlock`. The re-entrant `Get` acquires the lock fresh. |
| Sharded cache `Len` during writes | Reports a non-snapshot sum. Acceptable; document as eventually consistent across shards. |

---

## Extension Points

| Extension | What changes |
| --- | --- |
| Add **LFU** policy | New `lfuPolicy` implementing `Policy[K,V]`. Internally a frequency map + doubly linked list of frequency buckets (the O(1) LFU paper). Zero changes to `Cache`, `Entry`, `Stats`, `Sharded`. |
| Add **ARC** (Adaptive Replacement Cache) | Same — new `Policy` implementation. ARC needs two ghost lists; they live entirely inside the policy. |
| Add **bytes-based capacity** | Add `WithWeigher[V](func(V) int64)` option; `Put` evicts in a loop `for totalBytes > cap { evict }`. Affects `lruCache` only. |
| Add **loading cache** | `LoadingCache[K,V]` decorator with a `loader func(K) (V, error)` and a `singleflight.Group` to coalesce concurrent misses for the same key. |
| Add **write-back** semantics | An `EvictionListener` that pushes evicted (key, value) into a write queue draining to a backing store. Listener-only change; cache untouched. |
| Add **persistence** (snapshot on shutdown) | A `Snapshotter` that calls `cache.Keys()` and serialises. New file; no cache code change. |
| Add **eager TTL janitor** | A `TTLJanitor` decorator that runs `time.Ticker` calling `Peek` on a sample of keys. Composed externally; not in core. |
| Add **distributed cache** (Redis-backed) | New `redisCache[K,V]` implementing `Cache[K,V]`. Same public interface; callers swap one constructor. (This crosses into HLD; the LLD contract is what makes the swap clean.) |

Every extension above is a **strict addition** — no existing type changes. That
is the OCP test, and this design passes it.

---

## Staff-Level Summary

```
   ┌───────────────────────────────────────────────────────────────┐
   │ Public facade:   Cache[K,V] interface       (Facade)          │
   │                                                                │
   │   ┌─────────────────────┐    ┌───────────────────────────┐    │
   │   │ Decorators (opt-in) │ →  │ Core: lruCache            │    │
   │   │  StatsCache         │    │  ├── map[K]*Entry         │    │
   │   │  ShardedCache       │    │  ├── policy: Policy       │    │
   │   │  LoadingCache       │    │  │     (Strategy)         │    │
   │   │  TTLJanitor         │    │  ├── clock: Clock         │    │
   │   └─────────────────────┘    │  └── listener (Observer)  │    │
   │                              └────────────┬──────────────┘    │
   │                                           │                    │
   │                              ┌────────────▼──────────────┐    │
   │                              │ lruPolicy: sentinel DLL   │    │
   │                              │  head ⇄ ... ⇄ tail        │    │
   │                              └───────────────────────────┘    │
   └───────────────────────────────────────────────────────────────┘

       Lock scope: c.mu held only across map + policy mutation.
       Listener and I/O always run after Unlock.
```

### Invariants the interviewer will check

1. **Single ownership of state.** `c.items` (the map) and `c.policy`'s linked
   list are mutated only by the goroutine currently holding `c.mu`. No
   other code path writes them.
2. **Map and list agree.** For every key `k` in `c.items`, the entry
   `c.items[k]` is exactly one node in the policy's linked list. There are no
   orphan entries and no orphan list nodes.
3. **Bounded size.** `len(c.items) == c.policy.Len() <= c.capacity` after every
   public operation returns.
4. **O(1) per public op.** `Get`, `Peek`, `Put`, `Delete` are O(1) amortised
   under the default `lruPolicy`. Sharded variant is O(1) plus one hash.
5. **No I/O under lock.** The `EvictionListener` is never invoked while `c.mu`
   is held. Any blocking work the listener does cannot stall the cache.
6. **Recency on access.** `Get` (and `Put` of an existing key) moves the entry
   to the MRU position before returning. `Peek` does not.
7. **Lazy correctness of TTL.** An entry past its `expiresAt` is never returned
   by `Get` or `Peek`; the first access after expiry removes it and notifies
   listeners with `ReasonExpired`.

The signal a staff-level interviewer is looking for, in one line: **"the map
and list are two views of the same `*Entry`, held under one mutex, with the
listener always invoked after Unlock — and the policy is an interface so we
can swap in LFU tomorrow."** If you can say that and defend the lock scope,
the rest follows.
