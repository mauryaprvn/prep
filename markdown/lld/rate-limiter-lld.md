# Rate Limiter LLD

The HLD companion (architecture, placement, multi-region, scaling) is at `../system-design/distributed-rate-limiter-hld.md`.

## Interview Positioning

Keep architecture talk brief. Interviewers at staff level expect depth on:

- Domain model and public API shape.
- Algorithm strategies and their tradeoffs.
- Atomicity in both in-memory and distributed implementations.
- Thread safety.
- Failure modes and extensibility.

---

## Scope

Design a rate limiter used by an HTTP gateway, service SDK, or middleware layer. It must support:

- Per-user, per-IP, per-API-key, per-tenant, per-route, and global key spaces.
- Five algorithms: token bucket, fixed window, sliding window counter, sliding log, concurrency limiter.
- Multiple rules matching a single request, each evaluated independently.
- Weighted request cost (a search might cost 10 points; a health check costs 1).
- In-memory backend for single-process and tests; Redis backend for distributed use.
- Deterministic tests via an injectable clock.

---

## Quick Reference

| Algorithm | Memory/key | Burst | Accuracy | Use when |
| --- | --- | --- | --- | --- |
| Token Bucket | O(1) | Yes — up to capacity | Exact avg rate | Default for most APIs |
| Fixed Window | O(1) | Yes — 2× at boundary | Poor at boundaries | Coarse daily/monthly quotas |
| Sliding Window Counter | O(1) | Minimal | ~99.997% | Per-minute API limits, no burst |
| Sliding Window Log | O(reqs in window) | None | Exact | OTP / login (low cardinality) |
| Concurrency Limiter | O(active leases) | N/A | Exact | Expensive or long-lived work |

---

## Public API

```go
// RateLimiter is the single entry point. Check evaluates all matching rules
// and returns one aggregate Decision. It never panics; errors trigger the
// per-rule FailureMode.
type RateLimiter interface {
    Check(ctx context.Context, req RequestContext) (Decision, error)
}
```

```go
// RequestContext carries all request-visible dimensions. Build it once at the
// gateway boundary; pass it through without mutation.
type RequestContext struct {
    SubjectID string
    TenantID  string
    Route     string            // normalised route template — never a raw URL
    Method    string
    IP        string
    Region    string
    Headers   map[string]string
    Claims    map[string]string // verified JWT claims
    Cost      int64             // tokens to consume; 0 is normalised to 1
    Now       time.Time         // injectable for tests; zero → real clock
}
```

```go
// Decision is the aggregate result across all matched rules.
type Decision struct {
    Allowed    bool
    Reason     string        // which rule caused the denial, e.g. "user_search_100rpm"
    RuleID     string
    Limit      int64
    Remaining  int64
    RetryAfter time.Duration
    ResetAt    time.Time
    ShadowOnly bool
    Headers    map[string]string
    Leases     []Lease       // concurrency leases acquired; each must be Released after the handler
}

// Lease is returned by the concurrency limiter. The caller must pass LeaseID
// to the matching Algorithm's Release method in a deferred call.
type Lease struct {
    RuleID  string
    Key     string
    LeaseID string
}
```

> **Design choice**: Return one aggregate `Decision` from `Check`. Internally, evaluate every matching rule and deny if any enforced rule denies. Shadow rules evaluate and log but never block.

---

## Domain Model

```go
type AlgorithmType string

const (
    AlgorithmTokenBucket   AlgorithmType = "token_bucket"
    AlgorithmFixedWindow   AlgorithmType = "fixed_window"
    AlgorithmSlidingWindow AlgorithmType = "sliding_window" // counter variant
    AlgorithmSlidingLog    AlgorithmType = "sliding_log"
    AlgorithmConcurrency   AlgorithmType = "concurrency"
)

type FailureMode string

const (
    FailOpen   FailureMode = "fail_open"   // allow the request; log the error
    FailClosed FailureMode = "fail_closed" // deny with 503; safer for auth/payment
)

type Rule struct {
    ID          string
    Name        string
    Priority    int           // lower number = higher priority
    Match       MatchSpec
    Descriptor  DescriptorSpec
    Algorithm   AlgorithmType
    Limit       LimitSpec
    FailureMode FailureMode
    Enabled     bool
    Shadow      bool          // evaluate without enforcing
}

type MatchSpec struct {
    Methods []string
    Routes  []string          // route templates, e.g. "/v1/search"
    Tenants []string
    Claims  map[string]string // required JWT claim values
}

type DescriptorSpec struct {
    Parts []DescriptorPart
}

// DescriptorPart defines one dimension of the rate-limit key.
// Kind is one of: "tenant", "user", "api_key", "ip", "route", "global".
type DescriptorPart struct {
    Kind  string
    Value string // literal override; empty → extract from RequestContext
}

// LimitSpec holds algorithm parameters. Not all fields are used by every algorithm.
type LimitSpec struct {
    Capacity       int64         // token bucket: max tokens; also max burst
    RefillTokens   int64         // token bucket: tokens added per RefillInterval
    RefillInterval time.Duration // token bucket: refill cadence, e.g. time.Second
    Window         time.Duration // fixed/sliding window size
    MaxConcurrency int64         // concurrency limiter: max simultaneous requests
}
```

---

## Component Diagram

```mermaid
classDiagram
    class RateLimiter {
      <<interface>>
      +Check(ctx, req) Decision
    }
    class Limiter {
      -matcher RuleMatcher
      -descriptors DescriptorBuilder
      -algorithms map~AlgorithmType~Algorithm
      -aggregator DecisionAggregator
      -clock Clock
      +Check(ctx, req) Decision
    }
    class Algorithm {
      <<interface>>
      +Allow(ctx, key, rule, cost, now) RuleDecision
    }
    class InMemoryTokenBucket {
      -mu sync.Mutex
      -states map~string~TokenBucketState
      +Allow(...)
    }
    class InMemoryFixedWindow {
      -mu sync.Mutex
      -windows map~string~fixedWindowState
      +Allow(...)
    }
    class InMemorySlidingWindow {
      -mu sync.Mutex
      -windows map~string~slidingWindowState
      +Allow(...)
    }
    class InMemorySlidingLog {
      -mu sync.Mutex
      -logs map~string~int64Slice
      +Allow(...)
    }
    class InMemoryConcurrencyLimiter {
      -mu sync.Mutex
      -active map~string~leaseMap
      +Allow(...)
      +Release(key, leaseID)
    }

    RateLimiter <|.. Limiter
    Limiter --> Algorithm : dispatches via algorithms map
    Algorithm <|.. InMemoryTokenBucket
    Algorithm <|.. InMemoryFixedWindow
    Algorithm <|.. InMemorySlidingWindow
    Algorithm <|.. InMemorySlidingLog
    Algorithm <|.. InMemoryConcurrencyLimiter
```

![Class Design — Strategy Pattern](assets/rate-limiter/06-class-design.svg)

Key design points:

- `RateLimiter.Check` orchestrates; it does not contain algorithm logic. Rule matching, descriptor construction, algorithm dispatch, and aggregation are separate collaborators.
- `Algorithm` is a strategy interface. Each implementation is **self-contained**: in-memory variants embed a `sync.Mutex` and a state map; Redis variants embed a Redis client and run a single Lua script via `EVALSHA`. No shared store abstraction is needed — the atomic boundary is owned by the implementation, not declared in an interface.
- `Clock` is injectable. Every implementation receives `now time.Time` rather than calling `time.Now()` directly, which makes tests deterministic without real timers.

---

## Internal Interfaces

```go
// Algorithm is the strategy interface. Each implementation handles one algorithm.
// In-memory and Redis are separate implementations of the same interface.
type Algorithm interface {
    Allow(ctx context.Context, key string, rule Rule, cost int64, now time.Time) (RuleDecision, error)
}

// RuleDecision is the per-rule result before aggregation.
type RuleDecision struct {
    Allowed    bool
    RuleID     string
    Remaining  int64
    RetryAfter time.Duration
    ResetAt    time.Time
    Reason     string
    ShadowOnly bool
    LeaseID    string // non-empty only when concurrency limiter acquired a lease
}

type RuleMatcher interface {
    Match(req RequestContext) []Rule
}

// DescriptorBuilder turns a Rule + RequestContext into a stable store key.
// Implementations must hash or truncate long values to keep keys bounded.
type DescriptorBuilder interface {
    Build(rule Rule, req RequestContext) (string, error)
}

type Clock interface {
    Now() time.Time
}
```

> **Why no shared Store interface?** Each algorithm has different atomicity requirements: token bucket needs a hash read-modify-write; fixed window needs a single atomic counter; sliding log needs a sorted set with trim+add+count. Forcing these into one interface either leaks algorithm semantics into the store or requires the lowest common denominator. Each implementation owns its atomic boundary — a mutex for in-memory, a Lua script (EVALSHA) for Redis.

---

## Limiter Struct and Check

```go
// Limiter is the concrete implementation of RateLimiter.
type Limiter struct {
    matcher     RuleMatcher
    descriptors DescriptorBuilder
    algorithms  map[AlgorithmType]Algorithm
    aggregator  DecisionAggregator
    clock       Clock
}

func (l *Limiter) Check(ctx context.Context, req RequestContext) (Decision, error) {
    if req.Cost <= 0 {
        req.Cost = 1
    }
    if req.Now.IsZero() {
        req.Now = l.clock.Now()
    }

    rules := l.matcher.Match(req)
    decisions := make([]RuleDecision, 0, len(rules))
    keys := make([]string, 0, len(rules))

    for _, rule := range rules {
        key, err := l.descriptors.Build(rule, req)
        if err != nil {
            return Decision{Allowed: false, Reason: "bad_descriptor"}, err
        }
        alg := l.algorithms[rule.Algorithm]
        d, err := alg.Allow(ctx, key, rule, req.Cost, req.Now)
        if err != nil {
            d = l.applyFailureMode(rule, err)
        }
        decisions = append(decisions, d)
        keys = append(keys, key)
    }

    result := l.aggregator.Combine(decisions)

    // Collect concurrency leases — caller must Release each after the handler returns.
    for i, d := range decisions {
        if d.LeaseID != "" {
            result.Leases = append(result.Leases, Lease{
                RuleID:  d.RuleID,
                Key:     keys[i],
                LeaseID: d.LeaseID,
            })
        }
    }

    return result, nil
}
```

```go
func (l *Limiter) applyFailureMode(rule Rule, err error) RuleDecision {
    log.Error("rate limiter store error", "rule", rule.ID, "err", err)
    metrics.Inc("rl.store_error", "rule", rule.ID)
    if rule.FailureMode == FailClosed {
        return RuleDecision{Allowed: false, Reason: "store_error_fail_closed", RuleID: rule.ID}
    }
    return RuleDecision{Allowed: true, Reason: "store_error_fail_open", RuleID: rule.ID}
}
```

---

## Decision Aggregation

```mermaid
sequenceDiagram
    participant C as Caller
    participant RL as RateLimiter
    participant RM as RuleMatcher
    participant DB as DescriptorBuilder
    participant ALG as Algorithm

    C->>RL: Check(request)
    RL->>RM: Match(request)
    RM-->>RL: []Rule
    loop each matching rule
        RL->>DB: Build(rule, request)
        DB-->>RL: store key
        RL->>ALG: Allow(ctx, key, rule, cost, now)
        note right of ALG: atomic read-modify-write<br/>owned by implementation
        ALG-->>RL: RuleDecision
    end
    RL-->>C: aggregate Decision
```

```go
// Combine returns the most restrictive decision across all rules.
// It short-circuits on the first enforced denial to preserve the denial reason.
func (agg DecisionAggregator) Combine(decisions []RuleDecision) Decision {
    result := Decision{Allowed: true, Remaining: math.MaxInt64}

    for _, d := range decisions {
        if d.Remaining < result.Remaining {
            result.Remaining = d.Remaining
            result.ResetAt = d.ResetAt
        }
        if !d.Allowed && !d.ShadowOnly {
            return Decision{
                Allowed:    false,
                RuleID:     d.RuleID,
                Reason:     d.Reason,
                Remaining:  d.Remaining,
                RetryAfter: d.RetryAfter,
                ResetAt:    d.ResetAt,
            }
        }
    }

    return result
}
```

> **Denial reason strategy**: In production, choose deliberately — first by priority, then by most specific rule, then by longest `RetryAfter`. Whichever strategy you choose, state it explicitly; interviewers will ask.

> **No refund on later denial**: If rule A allows and charges, then rule B denies, rule A is not refunded. Distributed refunds require a distributed transaction. For abuse protection, minor over-counting is acceptable. For billing-grade quotas, design a reservation/commit model or evaluate non-mutating checks first.

---

## Descriptor Keys

The descriptor is the **logical identity** of a rate-limit bucket. The store key is its **physical address in Redis**.

```text
Rule.ID + DescriptorBuilder.Build(rule, request) → Redis store key
```

Example:

```text
RequestContext:  SubjectID="42", Method="GET", Route="/v1/search"
Rule:            ID="r_user_search_100rpm", Descriptor.Parts=["user","route"]

DescriptorBuilder raw output:   user:42:route:GET_/v1/search
Final store key (after hash):   rl:v1:r_user_search_100rpm:a18f09c2
```

**Why include `Rule.ID` in the key?** The same descriptor can have multiple independent policies:

```text
user:42:route:GET_/v1/search  →  100 requests/minute   (rule A)
user:42:route:GET_/v1/search  →  5,000 requests/day    (rule B)
```

Rule A and B must not share a bucket. The rule ID separates their state.

Key hygiene rules:

| Do | Don't |
| --- | --- |
| Use route templates: `/v1/search` | Use raw URLs: `/v1/search?q=user-input` |
| Use API key ID | Use the raw API secret |
| Hash long or high-cardinality values | Let keys grow unbounded |
| Always set a TTL | Leave keys without expiry |

---

## Algorithm 1: Token Bucket

**Use for**: most public API rate limits. Default choice.

**State** (two fields, stored as a Redis hash or in-memory struct):

```text
tokens         int64   — current fill level
last_refill_ms int64   — Unix milliseconds; updated on each refill
```

**Parameters** (from `rule.Limit`):

```text
Capacity        int64           — maximum tokens; also maximum burst
RefillTokens    int64           — tokens added per RefillInterval
RefillInterval  time.Duration   — refill cadence, e.g. time.Second
```

**Invariant**: `0 ≤ tokens ≤ Capacity`

![Token Bucket — mechanics](assets/rate-limiter/03-token-bucket.svg)

The diagram shows discrete interval-based refill: calculate how many complete `RefillInterval` periods have elapsed since `last_refill_ms`, add `intervals × RefillTokens` (capped at `Capacity`), then check whether `cost` tokens are available. The entire cycle is one atomic operation.

### In-Memory Implementation

```go
type TokenBucketState struct {
    Tokens       int64
    LastRefillAt time.Time
}

type InMemoryTokenBucket struct {
    mu     sync.Mutex
    states map[string]TokenBucketState
}

func (b *InMemoryTokenBucket) Allow(
    ctx context.Context,
    key string,
    rule Rule,
    cost int64,
    now time.Time,
) (RuleDecision, error) {
    p := rule.Limit
    if cost <= 0 {
        cost = 1
    }

    b.mu.Lock()
    defer b.mu.Unlock()

    st, ok := b.states[key]
    if !ok {
        st = TokenBucketState{Tokens: p.Capacity, LastRefillAt: now}
    }

    // Discrete interval refill — integer arithmetic, no float drift.
    elapsed := now.Sub(st.LastRefillAt)
    if elapsed < 0 {
        elapsed = 0 // clamp: clock moved backward
    }
    intervals := int64(elapsed / p.RefillInterval)
    if intervals > 0 {
        st.Tokens = min(p.Capacity, st.Tokens+intervals*p.RefillTokens)
        st.LastRefillAt = st.LastRefillAt.Add(time.Duration(intervals) * p.RefillInterval)
    }

    if st.Tokens >= cost {
        st.Tokens -= cost
        b.states[key] = st
        return RuleDecision{Allowed: true, Remaining: st.Tokens, RuleID: rule.ID}, nil
    }

    missing := cost - st.Tokens
    intervalsNeeded := divCeil(missing, p.RefillTokens)
    retryAfter := time.Duration(intervalsNeeded) * p.RefillInterval
    b.states[key] = st

    return RuleDecision{
        Allowed:    false,
        RuleID:     rule.ID,
        Remaining:  st.Tokens,
        RetryAfter: retryAfter,
        ResetAt:    now.Add(retryAfter),
        Reason:     "token_bucket_exhausted",
    }, nil
}

// divCeil returns ⌈a/b⌉ for positive integers without floating-point.
func divCeil(a, b int64) int64 {
    return (a + b - 1) / b
}
```

### Redis Implementation

`RedisTokenBucket` embeds a `redis.Client` and calls `EVALSHA` with a pre-loaded Lua script that performs the same read-refill-deduct cycle atomically on a single Redis thread, returning `{allowed, remaining_tokens, retry_after_ms}`.

> **Staff-level notes**:
> - Use lock striping (shard the mutex map by key hash) at high RPS; one global mutex serialises all keys.
> - `cost > Capacity` should be rejected at configuration validation time, not silently allowed or silently rejected.
> - For distributed use, pass the Redis server clock (`TIME` command) as `now_ms` to avoid skew between gateway replicas.

---

## Algorithm 2: Fixed Window Counter

**Use for**: coarse daily or monthly quotas where a 2× boundary burst is acceptable.

**State**: one counter per `(rule, descriptor, window_id)` triple.

```text
key   = rl:v1:{rule_id}:{descriptor_hash}:{floor(now_unix / window_seconds)}
value = integer counter
TTL   = window_duration + slack
```

![Fixed Window — Boundary Burst Problem](assets/rate-limiter/01-fixed-window.svg)

Both windows count independently. 100 requests at 12:00:59 and 100 at 12:01:00 both pass because each window sees a fresh counter. There is no shared state to detect the cross-boundary burst. Prefer sliding window or token bucket for abuse-control use cases.

### In-Memory Implementation

```go
type fixedWindowState struct {
    count   int64
    resetAt time.Time
}

type InMemoryFixedWindow struct {
    mu      sync.Mutex
    windows map[string]fixedWindowState
}

func (f *InMemoryFixedWindow) Allow(
    ctx context.Context,
    key string,
    rule Rule,
    cost int64,
    now time.Time,
) (RuleDecision, error) {
    p := rule.Limit
    // Encode the window start in the key so each window gets a distinct entry.
    windowStart := now.Truncate(p.Window)
    wKey := fmt.Sprintf("%s:%d", key, windowStart.Unix())
    resetAt := windowStart.Add(p.Window)

    f.mu.Lock()
    defer f.mu.Unlock()

    st := f.windows[wKey]
    if st.count+cost <= p.Capacity {
        st.count += cost
        f.windows[wKey] = st
        return RuleDecision{
            Allowed:   true,
            RuleID:    rule.ID,
            Remaining: p.Capacity - st.count,
            ResetAt:   resetAt,
        }, nil
    }
    return RuleDecision{
        Allowed:    false,
        RuleID:     rule.ID,
        Remaining:  max(0, p.Capacity-st.count),
        RetryAfter: resetAt.Sub(now),
        ResetAt:    resetAt,
        Reason:     "fixed_window_exhausted",
    }, nil
}
```

### Redis Implementation

`RedisFixedWindow` calls `EVALSHA` with a script that issues `INCR` on the window key and `PEXPIRE` only on first write (count == 1), returning the new counter. Combining `INCR` and `PEXPIRE` in a script prevents leaving a counter without a TTL if the process crashes between two separate commands.

---

## Algorithm 3: Sliding Window Counter

**Use for**: per-minute or per-hour API limits without the memory cost of the log.

**State**: two counters — current window and previous window.

```text
current_window_count    int64
previous_window_count   int64
current_window_start    int64  (Unix ms)
```

**Estimate**:

```text
elapsed_ratio     = elapsed_in_current_window / window_size
weighted_previous = previous_count × (1 − elapsed_ratio)
estimated         = current_count + weighted_previous
allow if estimated + cost ≤ limit
```

**Pros**:
- O(1) memory per key.
- Eliminates the fixed-window boundary burst by blending windows.

**Cons**:
- Approximate (~0.003% error). Assumes traffic was evenly distributed in the previous window.
- `X-RateLimit-Remaining` is an estimate, not an exact count.

![Sliding Window — Log vs Counter Comparison](assets/rate-limiter/02-sliding-window.svg)

### In-Memory Implementation

```go
type slidingWindowState struct {
    prevCount   int64
    currCount   int64
    windowStart time.Time
}

type InMemorySlidingWindow struct {
    mu      sync.Mutex
    windows map[string]slidingWindowState
}

func (sw *InMemorySlidingWindow) Allow(
    ctx context.Context,
    key string,
    rule Rule,
    cost int64,
    now time.Time,
) (RuleDecision, error) {
    p := rule.Limit
    windowStart := now.Truncate(p.Window)

    sw.mu.Lock()
    defer sw.mu.Unlock()

    st := sw.windows[key]
    if windowStart.After(st.windowStart) {
        if windowStart.Equal(st.windowStart.Add(p.Window)) {
            st.prevCount = st.currCount // exactly one window elapsed — carry forward
        } else {
            st.prevCount = 0 // gap larger than one window — previous fully expired
        }
        st.currCount = 0
        st.windowStart = windowStart
    }

    elapsed := now.Sub(windowStart)
    elapsedRatio := float64(elapsed) / float64(p.Window)
    weightedPrev := float64(st.prevCount) * (1 - elapsedRatio)
    estimated := int64(float64(st.currCount) + weightedPrev)

    if estimated+cost <= p.Capacity {
        st.currCount += cost
        sw.windows[key] = st
        return RuleDecision{
            Allowed:   true,
            RuleID:    rule.ID,
            Remaining: p.Capacity - estimated - cost,
            ResetAt:   windowStart.Add(p.Window),
        }, nil
    }
    return RuleDecision{
        Allowed:    false,
        RuleID:     rule.ID,
        Remaining:  0,
        RetryAfter: p.Window - elapsed,
        ResetAt:    windowStart.Add(p.Window),
        Reason:     "sliding_window_exhausted",
    }, nil
}
```

### Redis Implementation

`RedisSlidingWindow` stores `curr_count` and `prev_count` as two fields in a Redis hash. A single `EVALSHA` atomically reads both fields, applies the weighted formula, increments `curr_count` if allowed, and sets `PEXPIRE`, returning the allowed flag and estimated remaining.

---

## Algorithm 4: Sliding Window Log

**Use for**: security-sensitive, low-cardinality limits (OTP attempts, login rate, password resets).

**State**: a sorted set of request timestamps per key (Redis) or a sorted slice (in-memory).

**Pros**: exact "last N seconds" semantics — no approximation.

**Cons**: memory grows with the number of requests in the window. At 100 req/min per user with 1M users, that is up to 100M sorted set entries. Only viable at low cardinality or low rate.

### In-Memory Implementation

```go
type InMemorySlidingLog struct {
    mu   sync.Mutex
    logs map[string][]int64 // sorted ascending by Unix milliseconds
}

func (sl *InMemorySlidingLog) Allow(
    ctx context.Context,
    key string,
    rule Rule,
    cost int64,
    now time.Time,
) (RuleDecision, error) {
    p := rule.Limit
    nowMs := now.UnixMilli()
    cutoff := now.Add(-p.Window).UnixMilli()

    sl.mu.Lock()
    defer sl.mu.Unlock()

    log := sl.logs[key]
    // Evict timestamps outside the window (slice is sorted ascending).
    i := sort.Search(len(log), func(i int) bool { return log[i] > cutoff })
    log = log[i:]

    if int64(len(log))+cost <= p.Capacity {
        for j := int64(0); j < cost; j++ {
            log = append(log, nowMs)
        }
        sl.logs[key] = log
        return RuleDecision{
            Allowed:   true,
            RuleID:    rule.ID,
            Remaining: p.Capacity - int64(len(log)),
        }, nil
    }

    sl.logs[key] = log

    // RetryAfter: time until the oldest in-window entry falls out.
    retryAfter := time.Duration(0)
    if len(log) > 0 {
        retryAfter = time.UnixMilli(log[0]).Add(p.Window).Sub(now)
        if retryAfter < 0 {
            retryAfter = 0
        }
    }
    return RuleDecision{
        Allowed:    false,
        RuleID:     rule.ID,
        Remaining:  0,
        RetryAfter: retryAfter,
        ResetAt:    now.Add(retryAfter),
        Reason:     "sliding_log_exhausted",
    }, nil
}
```

### Redis Implementation

`RedisSlidingLog` calls `EVALSHA` with a script that atomically runs `ZREMRANGEBYSCORE` (evict expired entries), `ZCARD` (count), `ZADD` if allowed, and `PEXPIRE`, returning `{allowed, remaining}`.

---

## Algorithm 5: Concurrency Limiter

**Use for**: limiting active in-flight work, not request rate.

| Rate limiter | Limits | Example |
| --- | --- | --- |
| Token/window/log | Requests per time unit | 100 req/min |
| Concurrency limiter | Simultaneous open requests | 30 active |

When to prefer it over rate limiting:

- Long-running report generation (each holds CPU or DB connections).
- Payments or mutations on the same object (prevent concurrent overwrites).
- External API calls with a connection pool limit.

### In-Memory Implementation

```go
type leaseEntry struct {
    expiry time.Time
}

type InMemoryConcurrencyLimiter struct {
    mu     sync.Mutex
    active map[string]map[string]leaseEntry // store key → leaseID → expiry
}

func (c *InMemoryConcurrencyLimiter) Allow(
    ctx context.Context,
    key string,
    rule Rule,
    cost int64,
    now time.Time,
) (RuleDecision, error) {
    const leaseTTL = 30 * time.Second

    c.mu.Lock()
    defer c.mu.Unlock()

    leases := c.active[key]
    if leases == nil {
        leases = make(map[string]leaseEntry)
        c.active[key] = leases
    }

    // Evict expired leases — prevents permanent capacity loss on crash.
    for id, e := range leases {
        if now.After(e.expiry) {
            delete(leases, id)
        }
    }

    limit := rule.Limit.MaxConcurrency
    if int64(len(leases)) >= limit {
        return RuleDecision{
            Allowed:   false,
            RuleID:    rule.ID,
            Remaining: 0,
            Reason:    "concurrency_limit_reached",
        }, nil
    }

    leaseID := newLeaseID()
    leases[leaseID] = leaseEntry{expiry: now.Add(leaseTTL)}

    return RuleDecision{
        Allowed:   true,
        RuleID:    rule.ID,
        Remaining: limit - int64(len(leases)),
        LeaseID:   leaseID,
    }, nil
}

// Release removes a lease after the handler returns. Idempotent.
func (c *InMemoryConcurrencyLimiter) Release(key, leaseID string) {
    c.mu.Lock()
    defer c.mu.Unlock()
    delete(c.active[key], leaseID)
}

func newLeaseID() string {
    b := make([]byte, 16)
    _, _ = rand.Read(b)
    return hex.EncodeToString(b)
}
```

### Redis Implementation

`RedisConcurrencyLimiter` calls `EVALSHA` with a script that atomically checks active lease count against the limit, increments and stores the lease ID if allowed, and sets `PEXPIRE`. `Release` runs a script that removes the lease ID only if present (idempotent).

> **Staff-level notes**:
> - `Release` must be called in a `defer` so it runs even if the handler panics. The lease ID comes from `Decision.Leases`.
> - Long handlers should heartbeat the lease TTL rather than setting an arbitrarily large value upfront.
> - `Release` is idempotent — releasing an already-expired or already-released lease ID is a no-op.

---

## Thread Safety

### In-Memory Algorithms

Each algorithm struct embeds its own `sync.Mutex`. For high-RPS services, replace the single mutex with a **sharded mutex map** so only requests for the same key contend:

```go
type ShardedMutexMap struct {
    shards [256]struct {
        sync.Mutex
        states map[string]any
    }
}

func (s *ShardedMutexMap) shard(key string) *struct {
    sync.Mutex
    states map[string]any
} {
    h := fnv.New32a()
    h.Write([]byte(key))
    return &s.shards[h.Sum32()%256]
}
```

Additional practices:
- Expire stale state lazily on access, plus a background janitor goroutine to bound memory.
- Never hold a shard lock while calling external I/O.

### Redis Implementations

- The Lua script (via `EVALSHA`) is the synchronisation primitive — Redis executes it atomically on a single thread.
- Bound the connection pool; an unbounded pool can exhaust Redis file descriptors under burst.
- Set a tight dial and read timeout. A slow Redis must not stall the HTTP request path.
- Per-rule `FailureMode` decides what happens on timeout — never apply a single global policy.

---

## Error Handling

| Endpoint class | Recommended mode | Reason |
| --- | --- | --- |
| Public read APIs | `fail_open` | Availability > strict limiting during outage |
| Login, OTP, signup | `fail_closed` | A limiter outage must not become an auth bypass |
| Payment, expensive writes | `fail_closed` | Contractual or downstream impact |
| Internal health checks | `fail_open` | Never block observability |

When failing open, still apply an emergency local limit (in-process token bucket) to prevent a Redis outage from becoming an uncontrolled traffic amplification.

---

## Rule Matching

Compile rules before the request path. Scanning the database on every request is not acceptable.

```text
Bad:   for every request → scan all rules in DB
Good:  route + method → candidate rule IDs (compiled match plan, cached)
       tenant overrides → merged into the plan
       plan version → invalidated on rule change
```

Rule precedence (evaluate in this order, deny on first enforced denial):

1. Emergency block / allow overrides.
2. Tenant-specific rules.
3. Endpoint-specific rules.
4. Subject-specific rules (user, API key, IP).
5. Global defaults.

---

## Handling Multiple Rules

A single `POST /v1/payments` with `cost = 5` may match all of:

```text
tenant:acme          5,000 points/minute
api_key:k_123        1,000 points/minute
route:/v1/payments   200 points/minute
concurrency          30 active requests
```

All four rules are evaluated. The request is denied if any enforced rule denies.

```go
// The full Check loop is shown in "Limiter Struct and Check" above.
// All rules are evaluated before Combine is called — no short-circuit at the loop level.
// This ensures all rules are charged (or attempted), giving accurate remaining counts
// for all dimensions.
```

---

## Response Headers

```go
func Headers(d Decision) map[string]string {
    h := map[string]string{}
    h["X-RateLimit-Limit"]     = strconv.FormatInt(d.Limit, 10)
    h["X-RateLimit-Remaining"] = strconv.FormatInt(max(0, d.Remaining), 10)
    if !d.ResetAt.IsZero() {
        h["X-RateLimit-Reset"] = strconv.FormatInt(d.ResetAt.Unix(), 10)
    }
    if !d.Allowed && d.RetryAfter > 0 {
        secs := int64(math.Ceil(d.RetryAfter.Seconds()))
        h["Retry-After"] = strconv.FormatInt(secs, 10)
    }
    return h
}
```

Always set headers on every response — not just 429s. Well-behaved clients read `X-RateLimit-Remaining` and self-throttle before hitting the limit.

> For token bucket, `X-RateLimit-Reset` is "when enough tokens exist for one request of this cost," not "when the bucket is full." State this clearly in your API contract.

---

## LeetCode-Style Foundations

These warmups are useful if an interviewer wants to see algorithm fundamentals before the full LLD.

### Logger Rate Limiter (LeetCode 359)

Problem: a message may be printed at most once every 10 seconds.

```go
type Logger struct {
    nextAllowed map[string]int
}

func (l *Logger) ShouldPrint(ts int, msg string) bool {
    if next, ok := l.nextAllowed[msg]; ok && ts < next {
        return false
    }
    l.nextAllowed[msg] = ts + 10
    return true
}
```

Teaches: per-key cooldown, lazy expiry.

### Design Hit Counter (LeetCode 362)

Problem: count hits in the last 300 seconds.

```go
// Circular buffer — O(1) time and O(300) space regardless of hit volume.
type HitCounter struct {
    times  [300]int
    counts [300]int
}

func (h *HitCounter) Hit(ts int) {
    i := ts % 300
    if h.times[i] != ts {
        h.times[i]  = ts
        h.counts[i] = 0
    }
    h.counts[i]++
}

func (h *HitCounter) GetHits(ts int) int {
    total := 0
    for i := 0; i < 300; i++ {
        if ts-h.times[i] < 300 {
            total += h.counts[i]
        }
    }
    return total
}
```

Teaches: rolling buckets, lazy expiration via slot reuse.

---

## Edge Cases

| Edge case | Correct handling |
| --- | --- |
| `cost <= 0` | Normalise to 1 in `Check` before dispatching. |
| `cost > Capacity` | Reject at rule validation time. Never silently allow. |
| First request for key | Token bucket initialises to full; window counter initialises to 0. |
| Long idle key | TTL deletes state; next request starts fresh — correct behaviour. |
| Clock moves backward | Clamp `elapsed = max(0, elapsed)`. Prefer Redis server time for distributed. |
| Multiple rules deny | Return the denial from the highest-priority rule. |
| Store timeout | Apply per-rule `FailureMode`. |
| Very long descriptor | Hash and cap at a fixed length in `DescriptorBuilder`. |
| Missing identity | Fall back to IP-based policy, or deny for protected routes. |
| High-cardinality attack | Validate descriptor parts; cap total key count per tenant. |
| Retries counted separately | Each retry is a separate request and consumes cost. |

---

## Testing Plan

### Unit Tests

- Token bucket: allows exactly `Capacity` requests immediately, then rejects.
- Token bucket: refills exactly `RefillTokens` after one `RefillInterval`.
- Token bucket: `RetryAfter` equals `⌈missing / RefillTokens⌉ × RefillInterval`.
- Fixed window: demonstrates 2× boundary burst when tested across a window boundary.
- Sliding window counter: boundary burst is smoothed to ≤ limit.
- Sliding log: timestamps outside the window are excluded.
- Concurrency limiter: `Allow` fails when active count equals `MaxConcurrency`.
- Concurrency limiter: expired leases free capacity without an explicit `Release`.
- Multiple rules: denied if any enforced rule denies; shadow rules do not block.
- `applyFailureMode`: `FailOpen` allows; `FailClosed` denies.

### Concurrency Tests

- 100 goroutines each call `Allow` with 1 token against a bucket of capacity 10. Exactly 10 succeed.
- `Release` is idempotent: releasing the same lease ID twice does not return extra capacity.

### Property Tests

- `tokens` after any sequence of operations is always in `[0, Capacity]`.
- `Remaining` in any `Decision` is always ≥ 0.
- Advancing `now` can only increase `tokens`, never decrease it (absent a request).

### Integration Tests

- Redis script returns correct tuple on first access (missing key treated as zeroed).
- Script sets TTL; key disappears after TTL elapses.
- Store timeout triggers `applyFailureMode` rather than panicking.
- Fallback in-process limiter activates when Redis is unavailable.

---

## Interview Deep Dives

### Why the Strategy Pattern?

Algorithm semantics differ significantly in state shape, atomicity requirements, and retry behaviour. A strategy interface keeps `Check` stable as algorithms are added or swapped. The alternative — a large `switch` inside `Check` — becomes unmaintainable and makes unit testing harder.

### Why Injectable Clock?

Rate limiters are time-sensitive. Real-time tests are slow and non-deterministic. Passing `now time.Time` to every `Allow` call allows tests to fast-forward time without goroutine sleeps or real timers.

### Why Each Algorithm Owns Its Atomic Boundary?

The fundamental race is read-check-write. Without atomicity:

```
goroutine A: reads tokens = 1  ← both read the same value
goroutine B: reads tokens = 1
goroutine A: tokens >= 1 → writes tokens = 0
goroutine B: tokens >= 1 → writes tokens = 0  ← double spend
```

A shared Store interface that exposes generic `Get/Set` makes it structurally easy to write this race from the caller layer. By making the atomic boundary internal to each implementation (mutex or Lua), the race is impossible from the outside.

### Why Not Refund on Later Rule Denial?

A refund across two independently stored keys is a distributed transaction. The cost: two-phase commit, rollback logic, and potential deadlocks. For abuse protection, minor over-counting on the first rule is acceptable. For billing-grade quotas, use a reservation/commit model.

### How to Extend for New Key Dimensions?

Add a new `DescriptorPart.Kind`, not a new algorithm. Per-country or per-device limits use the same algorithms with different key construction. The algorithm is independent of what is being counted.

---

## Staff-Level Checklist

- [ ] Public API is a single `Check` method returning an aggregate `Decision`.
- [ ] `AlgorithmType` constants are defined; `Rule.Algorithm` references them.
- [ ] Rule matching is compiled into a route-level plan — no per-request DB scans.
- [ ] `DescriptorBuilder` hashes long values; no PII or raw user input in Redis keys.
- [ ] `Algorithm` is a strategy interface; `Check` dispatches via `algorithms[rule.Algorithm]`.
- [ ] Each `Algorithm` implementation owns its atomic boundary (mutex or Lua script).
- [ ] No shared `Store` interface with algorithm-named methods.
- [ ] All five algorithms have in-memory implementations: `InMemoryTokenBucket`, `InMemoryFixedWindow`, `InMemorySlidingWindow`, `InMemorySlidingLog`, `InMemoryConcurrencyLimiter`.
- [ ] In-memory implementations use per-key or sharded mutexes, not one global mutex.
- [ ] Redis implementations call `EVALSHA`; Lua script loaded once at startup.
- [ ] Every Redis key has a TTL.
- [ ] `FailureMode` is per-rule, not a global setting.
- [ ] `ConcurrencyLimiter.Release` is called in a deferred function after the handler returns.
- [ ] `Release` is idempotent.
- [ ] Clock is injectable; all tests pass a fake `time.Time`.
- [ ] Concurrency tests verify no double-spend under parallel goroutines.
- [ ] Shadow rules evaluate without blocking — `ShadowOnly: true` in `RuleDecision`.
- [ ] `Retry-After` is set on every 429 response.

---

## Source Notes

- [Redis: Token bucket rate limiter with Redis and Go](https://redis.io/docs/latest/develop/use-cases/rate-limiter/go/) — Lua atomics, `EVALSHA`, goroutine safety, failure-mode examples.
- [LeetCode 359: Logger Rate Limiter](https://leetcode.doocs.org/en/lc/359/) — per-key cooldown warmup.
- [LeetCode 362: Design Hit Counter](https://leetcode.doocs.org/en/lc/362/) — rolling-window circular buffer.
- [Hello Interview: Design a Distributed Rate Limiter](https://www.hellointerview.com/learn/system-design/problem-breakdowns/distributed-rate-limiter) — algorithm tradeoffs and interview framing.
- [Stripe: Rate limits](https://docs.stripe.com/rate-limits) — real-world distinction between rate, endpoint, resource-specific, and concurrency limiters.
- [GitHub: REST API rate limits](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api) — primary/secondary limits, point costs, concurrency constraints.
- [NGINX: Limiting Access to Proxied HTTP Resources](https://docs.nginx.com/nginx/admin-guide/security-controls/controlling-access-proxied-http/) — leaky-bucket proxy layer behaviour.
