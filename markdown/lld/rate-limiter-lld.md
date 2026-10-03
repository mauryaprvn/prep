# Rate Limiter LLD

> Design a rate limiter for an HTTP API. Each client gets a limit by API key, tenant or IP address. Some requests cost more than others. A request over a limit gets HTTP 429 and the time to retry. Support token bucket, fixed window, sliding log and sliding window.

## 1. Interview Positioning

What the interviewer grades:

- Two numbers for each limit: a burst (capacity) and a rate (one token for each interval). "100 per minute" alone does not say which.
- Refill, check and charge for one key in one atomic step. With two steps, two requests can spend one token.
- Lazy refill from a timestamp, in whole intervals. There is no timer for each key and no float drift.
- An algorithm for each rule: token bucket by default, sliding log for small exact limits, fixed window for calendar quotas.
- Several rules on one request. All must allow, and a denied request leaves no charge on any rule.
- Memory that clients cannot grow without limit. Sweep only state that equals a new entry, and cap the keys in each shard.
- A Retry-After that is enough, for a client IP that the client cannot fake.

**Staff signal:** A strong answer states what one key can get in any time T, capacity + T / interval, and shows that races, refunds and sweeps never raise it.

## 2. What Are We Designing?

The rate limiter is a library inside one API process. A middleware calls `Limiter.Allow` once for each request, before the handler. The limiter checks the request against a list of rules and returns one decision. Figure 1 shows the running example: Acme's API with four rules, and a search from API key `k1`. Limits that several instances share need a remote store. That store sits behind the same `Algorithm` interface, and [the HLD note](../system-design/distributed-rate-limiter-hld.md) covers it.

![Allow for a search from key k1](assets/rate-limiter-lld/01-request-path.svg)

| Action | What it does | Writes? |
|---|---|---|
| `Limiter.Allow` | Find the rules for a request, charge each one, return one decision. | Yes |
| `Middleware.Wrap` | Build a `Request` from HTTP, call `Allow`, write the headers, send 429 on a denial. | No |
| `Limiter.Reload` | Replace all rules in one step. | Yes |
| `Limiter.Sweep` | Remove the state of keys that equals a new entry. | Yes |

The running example uses these rules. A search on `/v1/search` costs 5 tokens; other routes cost 1.

| Rule | Applies to | Counts by | Algorithm | Limit |
|---|---|---|---|---|
| `login-ip` | `/login` | client IP | `SlidingLog` | 5 in any minute |
| `per-key` | every route | API key | `TokenBucket` | bursts of 10, then 5 per second |
| `per-tenant` | every route | tenant | `TokenBucket` | bursts of 20, then 10 per second |
| `daily-quota` | every route | API key | `FixedWindow` | 10,000 for each UTC day |

## 3. Glossary

| Term | Meaning in this design |
|---|---|
| Rule | One limit: which requests it applies to, what it counts by, and its algorithm. |
| Key | The string that a rule counts by, such as an API key or an IP address. Each key has its own state. |
| Cost | The number of tokens that one request uses. A search costs 5. |
| Token | One unit of allowance. A request passes when its key has as many tokens as its cost. |
| Capacity | The most tokens that a token bucket holds. It is also the largest burst. |
| Interval | The time to earn one token. 200 ms gives 5 tokens per second. |
| Window | A time range that counts tokens. A fixed window starts at fixed times; a sliding window ends now. |
| Charge | Take tokens from a key for one request. |
| Refund | Give a charge back after a later rule denies the same request. |
| Decision | The result for one request: allowed or denied, the limit, the tokens left, and the wait. |
| Retry-After | The wait before the same request can pass. The HTTP header has the same name. |
| Dry run | A rule that reports a denial but never denies. |
| Fail open | When a rule's store fails, the rule allows the request. Fail closed denies it. |
| Shard | One of the 64 parts of a `Table`. Each shard has its own mutex. |
| Idle time | How long an entry can go unseen before its state equals the state of a new entry. |
| Overflow entry | The entry that new keys share when their shard is full. |

## 4. Clarifying Questions

| Question | What it changes |
|---|---|
| One process, or many instances that share a limit? | One process here. A shared limit is an `Algorithm` backed by Redis; `Limiter` does not change. |
| Are bursts allowed? | Yes. `TokenBucket` has a capacity for the burst and an interval for the rate. No burst means capacity 1. |
| Do all requests cost the same? | No. `Request.Cost` holds the cost, and every algorithm charges it in one step. |
| What do we count by? | API key, tenant, IP or everything. `Rule.Key` returns the key, so each dimension is one more rule. |
| Can one request match several rules? | Yes. Every rule must allow it. A denied request gets a refund from the rules that charged it. |
| Over the limit: reject, or wait in a queue? | Reject with 429 and Retry-After. A queue holds a goroutine and a connection for each request in it. |
| What if the store for a rule fails? | `Rule.FailOpen` decides for each rule. Login and payment rules fail closed; public reads fail open. |
| Must the limit be exact? | `TokenBucket` and `SlidingLog` are exact. `SlidingWindow` estimates with two counters for each key. |
| How many keys? | Clients choose them, for example with many IP addresses. `Table` caps the keys and sweeps idle ones. |
| Can rules change while the process runs? | Yes. `Reload` replaces the whole list. A rule that keeps its `Algo` keeps its state. |
| Does a daily quota reset at midnight? | Yes. `FixedWindow` starts each window at a fixed time, which is what a quota needs. |

**Assumptions:** one process; the router gives route templates; authentication runs before the limiter and sets the API key and tenant; our load balancer appends the client address to `X-Forwarded-For`; the clock is `time.Now`, with its monotonic reading.

## 5. Requirements and Use Cases

| Requirement | Primary use case | Observable result |
|---|---|---|
| A burst, then a steady rate | Key `k1` sends 12 requests at 09:00:00. | 10 pass. The 11th gets 429 with Retry-After 1. |
| Weighted cost | `k1` sends a search with 10 tokens in its bucket. | The search passes. `X-RateLimit-Remaining` is 5. |
| An exact wait | `k1` is empty at 09:00:00.000 and sends a search at .730. | 429. The limiter computes a wait of 270 ms; the header says 1 s. |
| Several rules | Keys `k1` and `k2` used the tenant's 20 tokens. Then `k3` sends a search. | 429 from `per-tenant`. `k3` still has all 10 of its tokens. |
| Login attempts | One IP sends 6 logins in 5 seconds. | Logins 1 to 5 pass. The 6th waits 55 s. |
| Daily quota | `k1` makes its 10,001st call of the UTC day. | 429 until 00:00 UTC. |
| Store failure | The store behind a shared rule times out. | A fail-open rule lets the request pass. A fail-closed rule gives 503 and refunds earlier charges. |
| Dry run | A stricter rule ships with `DryRun`. | Requests pass. Each denial that it would make is a `WouldDeny` event. |
| Memory bound | A client sends from a million IP addresses. | The table holds at most its key cap. New keys share overflow entries. |
| Concurrent requests | 200 goroutines send for `k1` at the same instant. | Exactly 10 pass. |
| A fake client IP | A client sets `X-Forwarded-For: 1.2.3.4`. | The limiter counts the address that the load balancer saw. |

## 6. How We Derive the Entities

**Nouns:** rate limiter, api, client, limit, request, api key, ip address, tenant, cost, retry time, algorithm, token bucket, fixed window, sliding log, sliding window, key state, clock, store, alert, response header.

| Noun | Becomes | Reason |
|---|---|---|
| Rate limiter | Entity → `Limiter` | One for each process. It holds the rules from one `Reload` to the next, and the middleware calls only it. |
| API | Attribute → `Request.Route` | The API matters only as route templates that rules match. |
| Client | Attribute → `Rule.Key` | The limiter never sees a client. It sees a key for one: an API key, a tenant or an IP. |
| Limit | Entity → `Rule` | A limit has an ID, applies to some requests, counts by one key, and has one algorithm. |
| Request | Value Object → `Request` | The fields that rules match on and count by. The middleware builds it once. |
| API key | Attribute → `Request.APIKey` | One field. `ByAPIKey` returns it as the key. |
| IP address | Attribute → `Request.IP` | `ClientIP` sets it, and `ByIP` turns it into a key. |
| Tenant | Attribute → `Request.Tenant` | Authentication sets it from the API key. |
| Cost | Attribute → `Request.Cost` | A number on the request. Each algorithm charges it in one step. |
| Retry time | Derived → `Result.RetryAfter` | The algorithm computes it from the key's state at the time of the denial. Nothing stores it. |
| Algorithm | Interface → `Algorithm` | A strategy: each limit shape is one type behind `Take`. A Redis store is one more type, so it is also the port. |
| Token bucket | Entity → `TokenBucket` | One strategy. It owns the state of every key for one rule, from its constructor until a `Reload` drops it. |
| Fixed window | Entity → `FixedWindow` | One strategy, with a count for each key and each calendar window. |
| Sliding log | Entity → `SlidingLog` | One strategy, with a timestamp for each token in the last window. |
| Sliding window | Entity → `SlidingWindow` | One strategy, with two window counts for each key. |
| Key state | Entity → `Table` | The state of every key for one algorithm, in locked shards. It decides when to sweep and when the key cap applies. |
| Clock | Attribute → `Limiter.now` | A function field. Tests pass a fake clock. |
| Store | Synonym → `Algorithm` | A remote store is one more `Algorithm`. Nothing above it changes. |
| Alert | Interface → `Observer` | A port: metrics code receives denials and store errors. It never changes a decision. |
| Response header | Derived → `Decision` | `writeHeaders` computes the headers from a decision. |

**Responsibilities:** each type that the design keeps, with its one responsibility.

```text
Limiter        finds the rules for a request, charges all of them or none, returns one Decision
Rule           one limit: which requests, which key, which algorithm, dry run, fail mode
Request        the fields that rules match on and count by
Decision       allowed or denied, the tightest limit, the tokens left, the wait
Result         what one algorithm decides for one key
Event          a denial, a dry-run denial or a store error, for the Observer
Algorithm      checks and charges one key in one atomic step
Sweeper        removes idle state that equals a new entry
Observer       receives the events that operators must see
TokenBucket    bursts up to the capacity, then one token for each interval
FixedWindow    a count for each key and each calendar window
SlidingLog     a timestamp for each token in the last window; exact
SlidingWindow  an estimate from the current and the previous window counts
Table          the state of every key in 64 locked shards, with a key cap and sweeps
Middleware     HTTP request to Request; Decision to headers and status code
```

## 7. Core Types

The full code, with a test for each example in this note, is in [labs/lld/rate-limiter](../../labs/lld/rate-limiter/). Run it with `go test -race ./...`.

### Primitives and Enums

```go
// Outcome names an event that the Observer receives.
type Outcome int

const (
	Denied     Outcome = iota // an enforced rule denied the request
	WouldDeny                 // a dry-run rule would have denied it
	StoreError                // Take failed; the rule's FailOpen decided
)

const shardCount = 64 // shards in each Table
```

### Value Types

```go
// Request holds the fields that rules match on and count by.
// The HTTP adapter builds it once for each request. Immutable after that.
type Request struct {
	Route  string // route template, such as "/v1/search"; never the raw path
	Method string
	APIKey string // set after authentication; empty for an anonymous caller
	Tenant string
	IP     string // from ClientIP; never read straight from X-Forwarded-For
	Cost   int64  // tokens this request uses; 0 means 1
}

// Result is what one Algorithm decides for one key. Immutable.
type Result struct {
	Allowed    bool
	Remaining  int64         // what the key can still take now
	RetryAfter time.Duration // set when denied: the wait before the same cost can pass
}

// Decision is what Limiter.Allow returns for one request. Immutable.
type Decision struct {
	Allowed    bool
	RuleID     string // the rule that denied; when allowed, the rule with the least remaining
	Limit      int64  // Limit() of that rule; 0 when no enforced rule applied
	Remaining  int64
	RetryAfter time.Duration // set when denied
}

// Event is one outcome for one rule that operators must see. Immutable.
type Event struct {
	RuleID  string
	Key     string
	Outcome Outcome
	Err     error // set for StoreError
}
```

### Interfaces

```go
// Algorithm is called by Limiter; implemented by TokenBucket, FixedWindow, SlidingLog and SlidingWindow.
// Take checks and charges in one atomic step. The caller keeps cost at or below Limit().
type Algorithm interface {
	Take(key string, cost int64, now time.Time) (Result, error)
	// Refund gives back a charge that Take made with the same now. It is best effort.
	Refund(key string, cost int64, now time.Time)
	// Limit is the largest cost that one Take can ever allow.
	Limit() int64
}

// Sweeper is called by Limiter.Sweep; implemented by every in-memory Algorithm.
// Sweep removes only state that equals a new entry, so no decision changes.
type Sweeper interface {
	Sweep(now time.Time) int
}

// Observer is called by Limiter after a decision, with no lock held; implemented by metrics or logging code.
// Observe must not block, because it runs on the request path.
type Observer interface {
	Observe(e Event)
}
```

### Entities

```go
// Rule is one limit. Rules do not change after NewLimiter or Reload.
type Rule struct {
	ID       string
	Match    func(Request) bool   // nil matches every request
	Key      func(Request) string // which caller to count; "" means the rule does not apply
	Algo     Algorithm            // a pointer that no other rule holds
	DryRun   bool                 // report WouldDeny, but allow
	FailOpen bool                 // when Take fails: true allows, false denies
}

// Limiter checks each request against its rules. It holds no lock: the rules
// are an immutable snapshot, and each Algorithm guards its own state.
type Limiter struct {
	rules    atomic.Pointer[[]Rule]
	now      func() time.Time
	observer Observer
}

// TokenBucket allows bursts up to capacity and adds one token each interval.
// "Bursts of 10, then 5 per second" is NewTokenBucket(10, 200*time.Millisecond, n).
type TokenBucket struct {
	capacity int64
	every    time.Duration
	table    *Table[bucket]
}

// bucket is the state of one key.
type bucket struct {
	tokens int64
	last   time.Time // tokens is exact at last; time after last is not added yet
}

// FixedWindow, SlidingLog and SlidingWindow have the same shape:
// a limit, a window, and a Table of their own state type (section 15).
type FixedWindow struct {
	limit  int64
	window time.Duration
	table  *Table[counter]
}

// Table holds the state of every key for one Algorithm. A key hashes to one
// of 64 shards, and each shard has its own mutex, so two keys wait on each
// other only when they share a shard.
type Table[S any] struct {
	seed     maphash.Seed // random for each process, so a client cannot aim keys at one shard
	shards   [shardCount]shard[S]
	maxKeys  int           // for each shard; after that, new keys share the shard's overflow entry
	idle     time.Duration // an entry not seen for this long equals a new entry
	newState func(now time.Time) S
}

// Middleware runs the Limiter before the next handler.
type Middleware struct {
	Limiter *Limiter
	Build   func(*http.Request) Request // reads route, API key, tenant, client IP and cost
}
```

`SlidingLog` holds a `*Table[[]int64]` and `SlidingWindow` a `*Table[pair]`. Each rule owns its own `Algo`, so two rules never share a key's state.

## 8. Entity and Communication Diagram

```mermaid
classDiagram
    direction LR
    %% ── Interfaces ──
    class Algorithm {
        <<interface>>
        +Take(key string, cost int64, now time.Time) (Result, error)
        +Refund(key string, cost int64, now time.Time) void
        +Limit() int64
    }
    class Sweeper {
        <<interface>>
        +Sweep(now time.Time) int
    }
    class Observer {
        <<interface>>
        +Observe(e Event) void
    }
    %% ── Concrete classes ──
    class Limiter {
        -rules atomic.Pointer
        -now func
        -observer Observer
        +Allow(req Request) (Decision, error)
        +Reload(rules []Rule) error
        +Sweep() int
        +RunSweeper(ctx context.Context, every time.Duration) void
    }
    class Rule {
        +ID string
        +Match func
        +Key func
        +Algo Algorithm
        +DryRun bool
        +FailOpen bool
    }
    class TokenBucket {
        -capacity int64
        -every time.Duration
        -table Table
        +Take(key string, cost int64, now time.Time) (Result, error)
        +Refund(key string, cost int64, now time.Time) void
        +Limit() int64
        +Sweep(now time.Time) int
    }
    class FixedWindow {
        -limit int64
        -window time.Duration
        -table Table
        +Take(key string, cost int64, now time.Time) (Result, error)
        +Refund(key string, cost int64, now time.Time) void
        +Limit() int64
        +Sweep(now time.Time) int
    }
    class SlidingLog {
        -limit int64
        -window time.Duration
        -table Table
        +Take(key string, cost int64, now time.Time) (Result, error)
        +Refund(key string, cost int64, now time.Time) void
        +Limit() int64
        +Sweep(now time.Time) int
    }
    class SlidingWindow {
        -limit int64
        -window time.Duration
        -table Table
        +Take(key string, cost int64, now time.Time) (Result, error)
        +Refund(key string, cost int64, now time.Time) void
        +Limit() int64
        +Sweep(now time.Time) int
    }
    class Table~S~ {
        -seed maphash.Seed
        -shards array of 64 shards
        -maxKeys int
        -idle time.Duration
        -newState func
        -do(key string, now time.Time, fn func) Result
        +Sweep(now time.Time) int
        +Len() int
    }
    class Middleware {
        +Limiter *Limiter
        +Build func
        +Wrap(next http.Handler) http.Handler
    }
    %% ── Value types ──
    class bucket {
        +tokens int64
        +last time.Time
    }
    class Request {
        +Route string
        +Method string
        +APIKey string
        +Tenant string
        +IP string
        +Cost int64
    }
    class Result {
        +Allowed bool
        +Remaining int64
        +RetryAfter time.Duration
    }
    class Decision {
        +Allowed bool
        +RuleID string
        +Limit int64
        +Remaining int64
        +RetryAfter time.Duration
    }
    class Event {
        +RuleID string
        +Key string
        +Outcome Outcome
        +Err error
    }
    %% ── Realizations ──
    TokenBucket ..|> Algorithm
    FixedWindow ..|> Algorithm
    SlidingLog ..|> Algorithm
    SlidingWindow ..|> Algorithm
    TokenBucket ..|> Sweeper
    FixedWindow ..|> Sweeper
    SlidingLog ..|> Sweeper
    SlidingWindow ..|> Sweeper
    %% ── Aggregations and compositions ──
    Limiter "1" *-- "*" Rule : snapshot
    Limiter o-- "1" Observer
    Rule o-- "1" Algorithm
    Middleware o-- "1" Limiter
    TokenBucket "1" *-- "1" Table : Table of bucket
    FixedWindow "1" *-- "1" Table : Table of counter
    SlidingLog "1" *-- "1" Table : Table of timestamps
    SlidingWindow "1" *-- "1" Table : Table of pair
    Table "1" *-- "*" bucket : one for each key
    %% ── Dependencies ──
    Limiter ..> Request : reads
    Limiter ..> Decision : returns
    Algorithm ..> Result : returns
    Observer ..> Event : receives
```

## 9. Design Patterns Used

| Pattern | Where | Why it fits |
|---|---|---|
| Strategy | `Algorithm`: `TokenBucket`, `FixedWindow`, `SlidingLog`, `SlidingWindow` | Each limit shape has different state and a different wait formula. `Limiter.Allow` calls `Take` and does not know which one runs. |
| Observer | `Observer` | A dry run or a fail-open rule is useless if nobody sees it. The limiter reports; metrics code decides what to do. |
| Adapter | `Middleware` | HTTP headers, status codes and proxy rules stay out of `Limiter`. |

### SOLID in This Design

**Single Responsibility:** `Limiter` changes when the rules for several limits change (order, refund, fail mode). Each `Algorithm` changes with its own arithmetic. `Table` changes with the memory policy. `Middleware` changes with HTTP conventions.

**Open/Closed:** a Redis token bucket or a GCRA limiter is a new type behind `Algorithm`. A limit for each country is a new `Rule.Key` function. `Limiter`, `Table` and `Middleware` do not change.

**Liskov Substitution:** every `Algorithm` must check and charge in one atomic step. A denial must carry a `RetryAfter` that is enough. A `Refund` with the same `now` must undo its `Take`. `TestRetryAfterIsEnough` and `TestRefundLeavesNoTrace` run against all four types.

**Interface Segregation:** `Sweeper` is separate from `Algorithm`, because a Redis algorithm keeps no local state; Redis TTLs remove it. A concurrency limit needs `Release` with a lease ID after the handler. That belongs on its own interface, not on `Algorithm`.

**Dependency Inversion:** `Limiter` holds `Algorithm` and `Observer` interfaces and a `now` function, all passed to `NewLimiter`. The caller builds the rules. `Allow` creates no dependency.

## 10. Conceptual Foundations

### Rate and burst

A limit has two numbers. The rate is how many tokens a key earns over a long time. The burst is how many requests can pass at one instant. "100 per minute" can mean 100 at 09:00:00, or one request every 600 ms. A token bucket sets the two numbers apart: the capacity is the burst, and one token arrives each interval.

![Tokens of key k1 over three seconds](assets/rate-limiter-lld/02-rate-and-burst.svg)

```text
tokens a key can get in any time T  ≤  capacity + T / interval
per-key over 10 s                   ≤  10 + 10 s / 200 ms = 60
```

`TestTokenBucketLongRunRate` sends a request every 10 ms for 10 seconds, and exactly 60 pass.

### Lazy refill

No timer adds tokens. When a request arrives, the bucket adds the tokens that it earned since `last`. It adds whole intervals only, and moves `last` forward by those intervals, not to `now`:

![Refill and wait for a search at 09:00:00.730](assets/rate-limiter-lld/03-lazy-refill.svg)

```text
n      = ⌊(now − last) / interval⌋            whole tokens earned
tokens = min(capacity, tokens + n)
last   = last + n × interval                  the part of an interval after it stays
wait   = (cost − tokens) × interval − (now − last)
```

All four values are integers in nanoseconds, so nothing drifts. If `last` moved to `now`, every request would throw away the part of an interval since the last token. A client that sends every 150 ms would then never earn a token at a 200 ms interval.

> [!NOTE]
> `golang.org/x/time/rate` keeps tokens as `float64` and holds one bucket. This design needs a bucket for each key, so it keeps two integer fields per key in a `Table`.

### Check and charge in one step

The state of a key changes in three steps: refill, check, charge. If another request runs between the check and the charge, two requests spend one token:

```text
k1 holds 1 token
g1: read tokens = 1      g2: read tokens = 1
g1: 1 ≥ 1, allow         g2: 1 ≥ 1, allow
g1: write tokens = 0     g2: write tokens = 0       two requests passed on one token
```

The three steps run under one shard lock, in `Table.do`. A Redis algorithm runs them in one Lua script, for the same reason. `TestTokenBucketNoDoubleSpend` starts 100 goroutines on one key with a stopped clock, and exactly 10 pass.

### Idle state that a sweep can remove

Keys come from clients, so the tables grow with every new IP address. Each algorithm has an idle time. After it, the state of an unseen key equals the state of a new key, so removal changes no decision:

| Algorithm | Idle time | Why the old state equals a new one |
|---|---|---|
| `TokenBucket` | capacity × interval | Any bucket refilled to capacity, and a new bucket starts full. |
| `FixedWindow` | window | The window that held the count ended. |
| `SlidingLog` | window | Every timestamp left the window. |
| `SlidingWindow` | 2 × window | Both counts belong to windows that ended. |

For `per-key` the idle time is 10 × 200 ms = 2 s. `TestSweepChangesNoDecision` sweeps one copy of each algorithm before every request and never sweeps a second copy. After 20,000 random requests the two copies agree on every result.

## 11. External Inputs

The limiter meets the outside world at HTTP. The middleware turns each request into a `Request`, and each decision into a status code and headers:

| HTTP input | Field | Rule |
|---|---|---|
| Route template from the router, such as `/v1/users/{id}` | `Request.Route` | Never the raw path: `/v1/users/42` and `/v1/users/43` are one route. |
| API key, after authentication | `Request.APIKey` | Empty for an anonymous caller, so key rules skip it. |
| Tenant of the API key | `Request.Tenant` | Set by authentication, never by a header the client writes. |
| `RemoteAddr` and `X-Forwarded-For` | `Request.IP` | `ClientIP` reads the header only from trusted proxies, from the right. |
| Cost table for each route | `Request.Cost` | A search costs 5; other routes cost 1. |

| Result of `Allow` | Response |
|---|---|
| Allowed | The next handler runs. `X-RateLimit-Limit` and `X-RateLimit-Remaining` show the tightest rule. |
| Denied | 429 with `Retry-After` in whole seconds, rounded up. |
| `ErrCostTooHigh` | 400. No wait lets a cost of 11 pass a bucket of 10. |
| `ErrUnavailable` | 503. A fail-closed rule lost its store. |

```go
func (m Middleware) Wrap(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		d, err := m.Limiter.Allow(m.Build(r))
		writeHeaders(w.Header(), d)
		switch {
		case errors.Is(err, ErrUnavailable): // a fail-closed rule lost its store
			http.Error(w, "rate limiter unavailable", http.StatusServiceUnavailable)
		case err != nil: // ErrCostTooHigh or ErrInvalidCost: a retry cannot pass
			http.Error(w, err.Error(), http.StatusBadRequest)
		case !d.Allowed:
			http.Error(w, "rate limit exceeded", http.StatusTooManyRequests)
		default:
			next.ServeHTTP(w, r)
		}
	})
}

func writeHeaders(h http.Header, d Decision) {
	if d.Limit > 0 {
		h.Set("X-RateLimit-Limit", strconv.FormatInt(d.Limit, 10))
		h.Set("X-RateLimit-Remaining", strconv.FormatInt(max(0, d.Remaining), 10))
	}
	if !d.Allowed && d.RetryAfter > 0 {
		// Retry-After holds whole seconds. Round up: a client that retries early gets another 429.
		secs := (d.RetryAfter + time.Second - 1) / time.Second
		h.Set("Retry-After", strconv.FormatInt(int64(secs), 10))
	}
}
```

The client IP is the input that a client can fake. Each proxy appends the address that it got the request from, so only the right end of `X-Forwarded-For` comes from our own load balancer:

```text
client 203.0.113.7 sends               X-Forwarded-For: 1.2.3.4          (fake)
load balancer 10.0.0.2 appends its peer X-Forwarded-For: 1.2.3.4, 203.0.113.7
server sees RemoteAddr 10.0.0.2, a trusted proxy
  read from the right: 203.0.113.7 is not trusted → the client
  the left entry 1.2.3.4 is whatever the client wrote
```

```go
func ClientIP(r *http.Request, trusted []netip.Prefix) string {
	peer, err := netip.ParseAddrPort(r.RemoteAddr)
	if err != nil {
		return ""
	}
	addr := peer.Addr().Unmap()
	if !isTrusted(addr, trusted) {
		return addr.String() // a direct client: its header means nothing
	}
	hops := strings.Split(strings.Join(r.Header.Values("X-Forwarded-For"), ","), ",")
	for i := len(hops) - 1; i >= 0; i-- {
		a, err := netip.ParseAddr(strings.TrimSpace(hops[i]))
		if err != nil {
			break // entries left of a bad entry cannot be trusted
		}
		addr = a.Unmap()
		if !isTrusted(addr, trusted) {
			return addr.String()
		}
	}
	return addr.String()
}
```

`ByIP` then turns the address into a key. It keys an IPv6 address by its /64, because one host often holds a whole /64. A key for each IPv6 address would give that host 2^64 buckets.

## 12. Why Not the Naive Approach?

### Naive 1: A counter for each fixed window

```text
limit: 5 per minute, one counter for each clock minute
09:00:59.0  5 requests → window 09:00, count 5     all pass
09:01:00.0  5 requests → window 09:01, count 5     all pass
            10 requests passed in one second
```

**Fails because:** the counter resets at a fixed time, so a client gets up to 2 × limit across a boundary. It is still the right algorithm for a calendar quota, such as `daily-quota`, because the business wants that reset.

### Naive 2: A timestamp log for every key

```text
1,000,000 API keys × a limit of 100 per minute × 8 bytes = 800 MB of timestamps
the same keys in a token bucket: 1,000,000 × 32 bytes    =  32 MB, plus the map
```

**Fails because:** memory grows with the limit, not with the number of keys. The log is exact, so `login-ip` uses it, with a limit of 5.

### Naive 3: A ticker that refills every bucket

```text
1,000,000 keys, a token every 200 ms
the ticker visits every key 5 times a second → 5,000,000 updates/s
it takes all 64 shard locks every 200 ms, also for keys with no traffic
```

**Fails because:** the cost grows with the number of keys, not with the number of requests. Lazy refill does the same arithmetic only when a request for that key arrives.

### Naive 4: Queue requests until a token arrives

```text
rate 5/s, a client sends 1,000 requests at once
request 1,000 waits 1,000 / 5 = 200 s in the queue
each waiting request holds a goroutine and an open connection
the client times out at 30 s, so the server works for clients that left
```

**Fails because:** a queue moves the overload into memory and latency. An API rejects at once and sends `Retry-After`, so the client decides when to come back.

### Naive 5: Charge each rule and keep the charges on a denial

```text
k1 and k2 used the tenant's 20 tokens; per-tenant earns 1 token each 100 ms
09:00:00.0  k3 search: per-key 10 → 5, per-tenant denies      k3 keeps the charge
09:00:00.1  k3 search: per-key  5 → 0, per-tenant denies      k3 keeps the charge
09:00:00.5  the tenant has 5 tokens again; k3 search: per-key denies
            k3 has 0 tokens and never got one response
```

**Fails because:** a denial by a later rule still spends tokens on the earlier rules. `Allow` refunds them, so a denied request costs nothing.

## 13. Chosen Algorithm: Visualised

The chosen algorithm is a token bucket with lazy refill. The cases use `per-key`: capacity 10, interval 200 ms.

### Case 1: A new key

```text
09:00:00.000  Take(k1, 1)    no entry for k1
              new entry: tokens 10, last .000
              10 ≥ 1 → tokens 9
```

**Result:** allowed, 9 left. A new key needs no setup call. Its first request creates it full.

### Case 2: Enough tokens

```text
09:00:00.000  tokens 9, last .000
              Take(k1, 5)    refill: now = last, n = 0
              9 ≥ 5 → tokens 4
```

**Result:** allowed, 4 left. One request takes its whole cost in one step.

### Case 3: Not enough tokens

```text
09:00:00.000  tokens 0, last .000                       (k1 used its burst)
09:00:00.730  Take(k1, 5)
              refill: n = ⌊730 / 200⌋ = 3 → tokens 3, last = .600 (not .730)
              3 < 5 → 2 tokens short
              next token at .800, the one after it at 1.000
              wait = 2 × 200 − (730 − 600) = 270 ms
```

**Result:** denied, 3 left, `RetryAfter` 270 ms. The denial charges nothing. One nanosecond before .730 + 270 ms the same request still fails; at that time it passes.

### Case 4: A long idle time

```text
09:00:00.000  tokens 0, last .000
10:00:00.000  Take(k1, 1)
              n = 3,600,000 / 200 = 18,000 ≥ 10 − 0 → tokens 10, last = 10:00:00.000
              10 ≥ 1 → tokens 9
```

**Result:** allowed, 9 left. The bucket stops at the capacity. Time while full earns nothing, so `last` moves to `now`.

### Case 5: A refund

```text
09:00:00.000  per-key Take(k3, 5): tokens 10 → 5
              per-tenant denies the same request
              Refund(k3, 5): tokens = min(10, 5 + 5) = 10
```

**Result:** `k3` holds 10 tokens again. The `min` keeps a refund at or below the capacity.

## 14. Chosen Algorithm: Code

```go
func (b *TokenBucket) Take(key string, cost int64, now time.Time) (Result, error) {
	return b.table.do(key, now, func(s *bucket) Result { return b.take(s, cost, now) }), nil
}

// take runs with the shard lock held.
func (b *TokenBucket) take(s *bucket, cost int64, now time.Time) Result {
	b.refill(s, now)
	// Case 2: enough tokens.
	if s.tokens >= cost {
		s.tokens -= cost
		return Result{Allowed: true, Remaining: s.tokens}
	}
	// Case 3: the next token arrives at last+every, then one more each interval.
	wait := time.Duration(cost-s.tokens)*b.every - now.Sub(s.last)
	return Result{Remaining: s.tokens, RetryAfter: wait}
}

func (b *TokenBucket) refill(s *bucket, now time.Time) {
	if !now.After(s.last) {
		return // this request read the clock before the request that set last
	}
	n := int64(now.Sub(s.last) / b.every) // whole tokens earned since last
	// Case 4: enough time passed to fill the bucket. Time while full earns nothing.
	if n >= b.capacity-s.tokens {
		s.tokens, s.last = b.capacity, now
		return
	}
	s.tokens += n
	s.last = s.last.Add(time.Duration(n) * b.every) // keep the part of an interval not yet earned
}

func (b *TokenBucket) Refund(key string, cost int64, now time.Time) {
	b.table.do(key, now, func(s *bucket) Result {
		s.tokens = min(b.capacity, s.tokens+cost) // Case 5: give the tokens back, never above capacity
		return Result{}
	})
}
```

Case 1 is in the constructor. `Table` calls `newState` for a key that has no entry:

```go
b.table = newTable(maxKeys, time.Duration(capacity)*every, func(now time.Time) bucket {
	return bucket{tokens: capacity, last: now} // Case 1: a new key starts full
})
```

The test `n >= b.capacity-s.tokens` does not compute `s.tokens + n`. After a long idle time `n` can be close to the `int64` maximum, and the sum would wrap to a negative number.

The guard `!now.After(s.last)` handles a request that read the clock first but got the lock second. Without it, `last` would move back in time, and the next refill would add tokens for time that it already counted. `TestTokenBucketLateClockAddsNothing` checks this case.

## 15. Window Algorithms

The three other strategies count tokens in windows. Each one fits a rule that the token bucket does not.

![The boundary burst under three window algorithms](assets/rate-limiter-lld/04-window-boundary.svg)

| Algorithm | State for each key | Exact? | Burst at a boundary | Use for |
|---|---|---|---|---|
| `TokenBucket` | 2 fields | Yes | Up to capacity, by design | The default for keys and tenants |
| `FixedWindow` | 2 fields | Yes, for each calendar window | Up to 2 × limit | Daily or monthly quotas |
| `SlidingLog` | 8 bytes for each token | Yes | None | Small limits: logins, one-time codes |
| `SlidingWindow` | 3 fields | No, an estimate | Small | Per-minute limits with many keys |

### FixedWindow: a count for each calendar window

```go
func (f *FixedWindow) Take(key string, cost int64, now time.Time) (Result, error) {
	return f.table.do(key, now, func(s *counter) Result {
		if start := now.Truncate(f.window); start.After(s.start) {
			s.start, s.count = start, 0 // a new window: the count starts again
		}
		if s.count+cost <= f.limit {
			s.count += cost
			return Result{Allowed: true, Remaining: f.limit - s.count}
		}
		return Result{Remaining: f.limit - s.count, RetryAfter: s.start.Add(f.window).Sub(now)}
	}), nil
}
```

`Truncate` counts from the zero time in UTC, so a 24-hour window starts at 00:00 UTC. `Refund` lowers the count only when `now` falls in the stored window. If a later request rolled the window, the charge left with the old window already.

### SlidingLog: a timestamp for each token

The log keeps the Unix nanoseconds of each token, sorted. `Take` drops the entries older than one window, then counts the rest:

```go
s := trim(*log, t-int64(l.window)) // drop entries that left the window
n := int64(len(s))
if n+cost <= l.limit {
	// insert cost copies of t in sorted order; usually at the end
	return Result{Allowed: true, Remaining: l.limit - n - cost}
}
// cost fits when the oldest n+cost-limit entries have left. Entry e leaves at e+window.
e := s[n+cost-l.limit-1]
return Result{Remaining: l.limit - n, RetryAfter: time.Duration(e + int64(l.window) - t)}
```

For `login-ip`, attempts at 09:00:00, :01, :02, :03 and :04 fill the log. A sixth attempt at :05 needs the :00 entry to leave, at 09:01:00, so it waits 55 s. A request that read the clock late goes in at its sorted place, so the log stays in order.

### SlidingWindow: two counts and an estimate

![Estimate for a sliding window at 09:01:15](assets/rate-limiter-lld/05-sliding-estimate.svg)

The last minute covers all of the current window and part of the previous one. The estimate assumes that the previous window's requests were spread evenly:

```text
estimate = current + previous × (1 − elapsed / window)
         = 3 + 8 × (1 − 15 / 60) = 3 + 6 = 9          limit 10: a cost of 1 fits
next request: 4 + 6 = 10                               denied
wait until 8 × (1 − e / 60) ≤ 10 − 4 − 1 = 5  →  e = 22.5 s  →  RetryAfter 7.5 s
```

```go
w.roll(s, now) // a new window moves curr to prev; two or more windows clear both
elapsed := max(0, now.Sub(s.start))
weight := 1 - float64(elapsed)/float64(w.window) // share of the previous window still inside
est := float64(s.curr) + float64(s.prev)*weight
if est+float64(cost) <= float64(w.limit) {
	s.curr += cost
	return Result{Allowed: true, Remaining: int64(float64(w.limit) - est - float64(cost))}
}
```

Cloudflare measured this estimate on 400 million requests from 270,000 sources: 0.003% of requests got the wrong decision. The estimate uses `float64` because it is approximate anyway; the token bucket stays in integers because it is exact.

## 16. Rule Evaluation

`Allow` runs in two passes. The check pass finds the rules that apply and rejects a cost that no wait can satisfy. Nothing changes in it. The charge pass calls `Take` on each rule in order. On the first denial, it refunds the rules that it charged, in reverse order.

```mermaid
sequenceDiagram
    participant M as Middleware
    participant L as Limiter
    participant K as per-key TokenBucket
    participant T as per-tenant TokenBucket
    participant O as Observer
    M->>L: Allow(k3, tenant acme, cost 5)
    Note over L: check pass: login-ip skips, per-key, per-tenant, daily-quota apply
    L->>K: Take("k3", 5, now)
    K-->>L: allowed, 5 left
    L->>T: Take("acme", 5, now)
    T-->>L: denied, RetryAfter 500 ms
    L->>K: Refund("k3", 5, now)
    L->>O: Observe(per-tenant, Denied)
    L-->>M: Decision{denied, per-tenant, RetryAfter 500 ms}
    Note over M: 429, Retry-After 1
```

```text
k1 and k2 used the tenant's 20 tokens at 09:00:00.000; a search costs 5
Allow(k3) at 09:00:00.000
  check   login-ip     route is not /login        skip
          per-key      key k3,   5 ≤ 10           keep
          per-tenant   key acme, 5 ≤ 20           keep
          daily-quota  key k3,   5 ≤ 10,000       keep
  charge  per-key      k3: 10 → 5                 charged
          per-tenant   acme: 0 tokens             denied, wait 5 × 100 ms = 500 ms
  refund  per-key      k3: 5 → 10
  result  429 from per-tenant; daily-quota was never charged
```

```go
// Allow decides one request. It charges every rule that applies, or none.
func (l *Limiter) Allow(req Request) (Decision, error) {
	if req.Cost == 0 {
		req.Cost = 1
	}
	if req.Cost < 0 {
		return Decision{}, ErrInvalidCost
	}
	rules := *l.rules.Load()
	now := l.now() // one time for every rule, so a Refund matches its Take

	// Check: find the rules that apply. Nothing changes yet.
	steps := make([]step, 0, len(rules))
	for i := range rules {
		r := &rules[i]
		if r.Match != nil && !r.Match(req) {
			continue
		}
		key := r.Key(req)
		if key == "" {
			continue
		}
		if req.Cost > r.Algo.Limit() && !r.DryRun {
			return Decision{RuleID: r.ID, Limit: r.Algo.Limit()}, ErrCostTooHigh // no wait helps
		}
		steps = append(steps, step{r, key})
	}

	// Charge: take from each rule in order. If one denies, refund the rules already charged.
	d := Decision{Allowed: true}
	charged := make([]step, 0, len(steps))
	for _, s := range steps {
		res, err := s.rule.Algo.Take(s.key, req.Cost, now)
		if err != nil {
			l.observer.Observe(Event{RuleID: s.rule.ID, Key: s.key, Outcome: StoreError, Err: err})
			if s.rule.FailOpen || s.rule.DryRun {
				continue
			}
			l.refund(charged, req.Cost, now)
			return Decision{RuleID: s.rule.ID, Limit: s.rule.Algo.Limit()},
				fmt.Errorf("%w: rule %s: %w", ErrUnavailable, s.rule.ID, err)
		}
		if !res.Allowed {
			if s.rule.DryRun {
				l.observer.Observe(Event{RuleID: s.rule.ID, Key: s.key, Outcome: WouldDeny})
				continue
			}
			l.refund(charged, req.Cost, now)
			l.observer.Observe(Event{RuleID: s.rule.ID, Key: s.key, Outcome: Denied})
			return Decision{RuleID: s.rule.ID, Limit: s.rule.Algo.Limit(),
				Remaining: res.Remaining, RetryAfter: res.RetryAfter}, nil
		}
		charged = append(charged, s)
		if !s.rule.DryRun && (d.RuleID == "" || res.Remaining < d.Remaining) {
			d.RuleID, d.Limit, d.Remaining = s.rule.ID, s.rule.Algo.Limit(), res.Remaining
		}
	}
	return d, nil
}
```

`now` is read once, so every `Refund` gets the time of its `Take`. A window algorithm needs that time to find the window or the log entries of the charge.

A refund is not a lock. Between `Take` and `Refund`, another request for `k3` sees 5 tokens instead of 10, and it can get a denial that it would not get otherwise. The error goes one way only: a refund can cause an extra denial, never an extra pass. `x/time/rate` makes the same trade in `Reservation.Cancel`.

> [!IMPORTANT]
> A dry-run rule is charged like any other rule and refunded with them. Its counts then match what the rule would see if it were enforced.

Put the rule that denies most often first. The charge pass then stops before it touches the other rules, and there is less to refund.

## 17. Notification Flow

```mermaid
sequenceDiagram
    participant C as Client
    participant M as Middleware
    participant L as Limiter
    participant K as per-key TokenBucket
    participant G as global Algorithm on Redis
    participant O as Observer
    C->>M: GET /v1/items, key k1
    M->>L: Allow(req)
    L->>K: Take("k1", 1, now)
    K-->>L: allowed
    L->>G: Take("*", 1, now)
    G-->>L: error: i/o timeout
    L->>O: Observe(global, StoreError)
    alt global.FailOpen
        L-->>M: Decision{allowed}
        M-->>C: 200
    else fail closed
        L->>K: Refund("k1", 1, now)
        L-->>M: ErrUnavailable
        M-->>C: 503
    end
```

The limiter tells two audiences about a decision. The client reads the status code and the headers on every response, so a well-behaved client slows down before it gets a 429. Operators read `Observer` events: each enforced denial, each dry-run denial, and each store error.

`Observe` runs on the request path, after every lock is released. It must not block. A metrics implementation adds to a counter; a log implementation sends to a buffered channel and counts what it drops. An `Observer` that waits on the network adds its latency to every request that a rule denies.

A fail-open rule with no `StoreError` alert is a limit that is off with nobody aware of it. Alert when the rate of `StoreError` events goes above zero for a fail-open rule.

## 18. Concurrency Model

```text
 HTTP goroutines (any number)                     sweeper goroutine (one)
 ┌────────────────────────────────────────────┐   ┌────────────────────────────────┐
 │ Allow                                      │   │ each minute: Limiter.Sweep     │
 │   rules.Load()             atomic, no lock │   │   for each rule's Table:       │
 │   for each rule: Algo.Take                 │   │     lock shard 0, scan, unlock │
 │     Table.do: lock the shard of the key    │   │     lock shard 1, scan, unlock │
 │       refill, check, charge                │   │     ...                        │
 │     unlock                                 │   └────────────────────────────────┘
 │   on a denial: Algo.Refund, same lock      │     the sweeper and Allow use the same
 │   Observer.Observe         no lock         │     64 locks, one shard at a time
 └────────────────────────────────────────────┘
 admin goroutine: Reload → rules.Store(new snapshot), no lock
```

![Keys hashed to 64 shards](assets/rate-limiter-lld/06-sharded-table.svg)

`Table.do` is the only place that touches the state of a key. It finds the shard, creates a missing entry or uses the overflow entry, and runs the algorithm's function under the lock:

```go
type shard[S any] struct {
	mu       sync.Mutex
	keys     map[string]*entry[S]
	overflow *entry[S]
}

type entry[S any] struct {
	state S
	seen  time.Time // the latest now that touched the entry
}

// do runs fn on the state of key, with the shard lock held. fn must not block.
func (t *Table[S]) do(key string, now time.Time, fn func(s *S) Result) Result {
	sh := &t.shards[maphash.String(t.seed, key)%shardCount]
	sh.mu.Lock()
	defer sh.mu.Unlock()
	e := sh.keys[key]
	if e == nil {
		if len(sh.keys) < t.maxKeys {
			e = &entry[S]{state: t.newState(now)}
			sh.keys[key] = e
		} else {
			if sh.overflow == nil {
				sh.overflow = &entry[S]{state: t.newState(now)}
			}
			e = sh.overflow // the shard is full: new keys share one entry
		}
	}
	if now.After(e.seen) {
		e.seen = now
	}
	return fn(&e.state)
}
```

| State | Writers | Readers | Guard |
|---|---|---|---|
| `Limiter.rules` | `Reload` | `Allow`, `Sweep` | `atomic.Pointer`; a stored snapshot never changes |
| The state of one key | `Take`, `Refund` | `Take` | the mutex of its shard |
| A shard's `keys` and `overflow` | `Table.do`, `Sweep` | `Len` | the mutex of the shard |
| Capacity, interval, window, limit | the constructor, once | every call | immutable after the constructor |

No goroutine holds two shard locks at the same time. `Allow` takes and releases each rule's lock in turn, so there is no lock order to break. The sweeper holds one shard for one scan; requests for the other 63 shards continue.

The shard comes from `maphash` with a seed that each process picks at random. A client that knows the hash function still cannot choose keys that all land in one shard.

`BenchmarkTake` on an Apple M1 Pro:

| Goroutines | Keys | Time for each `Take` |
|---:|---|---:|
| 1 | one | 24 ns |
| 8 | one, so one mutex | 139 ns |
| 8 | one for each goroutine | 8.4 ns |

The middle row is what one global mutex gives every key: about 7 million `Take` calls a second for the whole process. With shards, 8 goroutines on different keys reach about 118 million a second.

**Ownership invariant:** the state of a key is read and written only by the goroutine that holds the mutex of its shard; `Limiter` owns no mutable state.

**Concurrency patterns:**

- Copy-on-write, in `Limiter`, `Limiter.Reload`: `Reload` stores a new slice with one atomic write. Requests read it with no lock, and no request sees half of a rule change.
- Lock striping, in `Table`: one mutex for all keys makes every request wait on every other request. 64 shards let different keys run at the same time.

## 19. Key Design Decisions and Rejected Alternatives

### Token bucket as the default algorithm

**Chosen:** `TokenBucket` for keys and tenants; a window algorithm only where its shape fits the rule.

**Rejected: fixed window everywhere.** A client gets up to twice the limit across a window boundary.

**Rejected: sliding log everywhere.** Memory grows with the limit: 800 MB for a million keys at 100 a minute.

### Lazy refill in whole intervals

**Chosen:** compute the tokens earned since `last` when a request arrives, and move `last` by whole intervals.

**Rejected: a ticker that refills every bucket.** Its cost grows with the number of keys, and it takes every shard lock on each tick.

**Rejected: `float64` tokens.** Rounding adds up over millions of refills, and an exact `RetryAfter` needs an integer.

### Refund on a denial

**Chosen:** charge rules in order; on a denial, refund the charged rules in reverse order.

**Rejected: keep the charges.** A denied request still uses tokens on the earlier rules (Naive 5).

**Rejected: lock every rule's key, then check and charge.** Keys of one request sit in different tables and maybe in Redis, so it needs a global lock order across stores.

### State for each key in 64 shards

**Chosen:** `Table` with a mutex and a map for each shard, picked by a seeded hash.

**Rejected: one mutex for all keys.** Every request waits on every other: 139 ns for each `Take` at 8 goroutines, against 8.4 ns.

**Rejected: a mutex for each key.** The mutexes need a map, and that map needs its own lock.

**Rejected: `sync.Map` with an atomic state.** A bucket has two fields, so a change needs a compare-and-swap loop on a pointer, with an allocation on each `Take`.

### Sweep only state that equals a new entry; overflow at the cap

**Chosen:** `Sweep` removes entries unseen for the idle time. At the cap, new keys in a full shard share its overflow entry.

**Rejected: evict the least recently used key when full.** An attacker sends from new addresses until its own empty bucket is evicted. Its next request then gets a full bucket.

**Rejected: deny every new key at the cap.** One attacker with many addresses then blocks every new user.

### Reject with Retry-After

**Chosen:** 429 at once, with a `Retry-After` that is enough.

**Rejected: queue the request until a token arrives.** Each request in the queue holds a goroutine and a connection, and clients time out before their turn.

### Fail mode for each rule

**Chosen:** `Rule.FailOpen`, set for each rule, with a `StoreError` event either way.

**Rejected: one fail mode for the whole limiter.** A store failure then either turns off login protection or blocks every public read.

## 20. Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| 200 goroutines send for one key at the same instant | `Table.do` runs refill, check and charge under one lock. Exactly 10 pass in `TestConcurrentAllow`. |
| A request reads the clock, then gets the lock after a later request | `refill` adds nothing for a time before `last`. The wait grows by the gap. |
| NTP moves the wall clock back by an hour | `time.Now` carries a monotonic reading, and `Sub` and `After` use it. A refill does not see the step. |
| The wall clock moves back across a window start | `FixedWindow` keeps the newer window, because it resets only when a start is after the stored one. |
| A request costs 11 on a bucket of 10 | The check pass returns `ErrCostTooHigh` before any charge. The client gets 400, not a wait that never ends. |
| Cost 0, or a negative cost | 0 counts as 1. A negative cost returns `ErrInvalidCost`. |
| An anonymous request | `ByAPIKey` returns "", so key rules skip it. Add an IP rule or a `Global` rule for anonymous routes. |
| The second of two rules denies | The first rule gets a refund. `TestDeniedRequestLeavesNoCharge` checks the tokens after it. |
| A refund arrives after the window rolled | `FixedWindow.Refund` changes nothing. The charge left with the old window. |
| The store of a rule times out | `FailOpen` allows and emits `StoreError`. Fail closed refunds the earlier charges and returns 503. |
| A new rule in dry run would deny | `WouldDeny` event; the request passes. The rule's counts match an enforced rule, because it gets refunds too. |
| A client sends from a million IP addresses | Each shard caps its keys. New keys share the overflow entry, and `TestKeyCap` holds the table at its cap. |
| A client picks keys that hash to one shard | The `maphash` seed is random for each process, so the client cannot compute the shard. |
| A client moves through addresses in its IPv6 /64 | `ByIP` keys IPv6 by /64. |
| A client writes `X-Forwarded-For` | `ClientIP` reads it only from a trusted proxy, and from the right. |
| A client retries at once after a 429 | Each retry gets 429. A denial charges nothing, so the retries do not push the wait further out. |
| The wait is 270 ms | `Retry-After: 1`. A header of 0 would bring the client back before the token exists. |
| Rules change while requests run | `Reload` stores a new snapshot. A request that started finishes on the old rules. |
| A tenant moves to a larger plan | `Reload` with a new `Algo` for `per-tenant` and the old `Algo` for the other rules. Only the tenant's state starts again. |
| Two rules share one `Algo` | `Reload` returns `ErrInvalidRule`. Both rules would count into the same key state. |
| A sweep runs while requests run | It holds one shard at a time. A key that it removed comes back as a new entry, which is the same state. |
| The process restarts | All state is gone, and every key starts full. A limit that must survive a restart needs a store-backed `Algorithm`. |
| A route has an ID in the path | The router gives the template `/v1/users/{id}`. With the raw path, each user ID would be a new route. |

## 21. Extension Points

| Extension | What changes |
|---|---|
| Limits shared by many instances | A `RedisTokenBucket` that implements `Algorithm` with one Lua script for each `Take`. `Limiter` does not change. See the HLD note for placement and scale. |
| A limit on requests in progress | A new `ConcurrencyLimiter` interface with `Acquire` and `Release(lease)`. It is not an `Algorithm`, because `Release` runs after the handler. |
| One timestamp for each key | A `GCRA` type that implements `Algorithm`. Its state is one `int64`, so a compare-and-swap can replace the shard lock. |
| A cost known only after the handler | Charge an estimate with `Take`; after the handler, call `Refund` or `Take` for the difference. |
| A calendar day in the tenant's time zone | `FixedWindow` gets a start function in place of `Truncate`. |
| A limit for each plan | One `Rule` for each plan, with `Match` on the plan of the tenant. `Limiter` does not change. |
| Rules from a config service | A loader builds `[]Rule` and calls `Reload`. It passes the old `Algo` for each rule ID that did not change. |
| Block lists | A `Rule` whose `Algorithm` denies keys on a list, with no `RetryAfter`. Put it first, so it stops the charge pass early. |
| Per-rule metrics | An `Observer` that counts events by `RuleID` and `Outcome`. |

## 22. Staff-Level Summary

```text
HTTP      Middleware ──► Limiter.Allow                 Adapter: ClientIP from the right, 429 + Retry-After
                            │
RULES                       ├─► rules.Load()           copy-on-write snapshot; Reload swaps it
                            ├─► check pass             Match, Key, cost ≤ Limit; nothing changes
                            └─► charge pass            Compensation: Refund in reverse on a denial
                                    │
ALGORITHM                   Algorithm.Take             Strategy: TokenBucket, FixedWindow,
                                    │                            SlidingLog, SlidingWindow
STATE                       Table.do                   Lock striping: 64 shards, seeded hash
                                    │                  refill, check, charge under one lock
                            Sweep, key cap             lossless sweep; overflow entry at the cap

EVENTS    Limiter ──► Observer                         Denied, WouldDeny, StoreError; no lock held
```

### Invariants

1. **All or nothing.** A request is charged on every rule that applies, or on none.
2. **One step for each key.** Refill, check and charge for one key run under one shard lock, or in one Lua script.
3. **Bounded tokens.** A key never holds more than its capacity, and in any time T it gets at most capacity + T / interval.
4. **Enough wait.** After `RetryAfter`, the same cost passes if no other request takes the tokens first.
5. **Lossless sweep.** Removal of idle state never changes a decision.
6. **Bounded memory.** A table never holds more keys than its cap; new keys in a full shard share its overflow entry.
7. **One rule set for each request.** A request uses one rule snapshot from start to end.

### Sources

- [Cloudflare: How we built rate limiting capable of scaling to millions of domains](https://blog.cloudflare.com/counting-things-a-lot-of-different-things/): the sliding window estimate and its measured error.
- [Stripe: Scaling your API with rate limiters](https://stripe.com/blog/rate-limiters): token buckets for each user, concurrency limits, and when to fail open.
- [`golang.org/x/time/rate`](https://pkg.go.dev/golang.org/x/time/rate): a Go token bucket for one key, and `Reservation.Cancel` as a refund.
- [Go `time` package: monotonic clocks](https://pkg.go.dev/time#hdr-Monotonic_Clocks): which operations use the monotonic reading, and that `Truncate` removes it.
- [RFC 6585, section 4](https://www.rfc-editor.org/rfc/rfc6585#section-4) and [RFC 9110, section 10.2.3](https://www.rfc-editor.org/rfc/rfc9110#section-10.2.3): status 429 and the `Retry-After` header in seconds.
- [MDN: X-Forwarded-For, Selecting an IP address](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/X-Forwarded-For#selecting_an_ip_address): a trusted proxy list, read from the right.
- [GitHub: Rate limits for the REST API](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api): the `x-ratelimit-*` headers on every response.
