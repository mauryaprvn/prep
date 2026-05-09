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

| Algorithm | Memory/key | Burst | Accuracy | Store method | Use when |
| --- | --- | --- | --- | --- | --- |
| Token Bucket | O(1) | Yes — up to capacity | Exact avg rate | `TokenBucket()` | Default for most APIs |
| Fixed Window | O(1) | Yes — 2× at boundary | Poor at boundaries | `FixedWindow()` | Coarse daily/monthly quotas |
| Sliding Window Counter | O(1) | Minimal | ~99.997% | `SlidingWindow()` | Per-minute API limits, no burst |
| Sliding Window Log | O(reqs in window) | None | Exact | `SlidingWindow()` | OTP / login (low cardinality) |
| Concurrency Limiter | O(active leases) | N/A | Exact | `Acquire/Release` | Expensive or long-lived work |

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
    SubjectID string            // user ID, API key ID, or service identity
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
    Limit      int64         // limit of the binding rule
    Remaining  int64         // remaining budget after this request
    RetryAfter time.Duration // set only when Allowed == false
    ResetAt    time.Time     // next window start or next refill point
    ShadowOnly bool          // true → would have denied, but not enforced
    Headers    map[string]string
}
```

> **Design choice**: Return one aggregate `Decision` from `Check`. Internally, evaluate every matching rule and deny if any enforced rule denies. Shadow rules evaluate and log but never block.

---

## Domain Model

```go
// AlgorithmType selects the rate limiting algorithm for a rule.
type AlgorithmType string

const (
    AlgorithmTokenBucket   AlgorithmType = "token_bucket"
    AlgorithmFixedWindow   AlgorithmType = "fixed_window"
    AlgorithmSlidingWindow AlgorithmType = "sliding_window" // counter variant
    AlgorithmSlidingLog    AlgorithmType = "sliding_log"
    AlgorithmConcurrency   AlgorithmType = "concurrency"
)

// FailureMode controls what happens when the backing store is unavailable.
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
      +Check(ctx, req) Decision
    }
    class RuleMatcher {
      +Match(req) []Rule
    }
    class DescriptorBuilder {
      +Build(rule, req) string
    }
    class DecisionAggregator {
      +Combine([]RuleDecision) Decision
    }
    class Algorithm {
      <<interface>>
      +Allow(ctx, key, rule, cost, now) (RuleDecision, error)
    }
    class Store {
      <<interface>>
      +TokenBucket(ctx, key, TokenBucketParams) BucketResult
      +FixedWindow(ctx, key, WindowParams) WindowResult
      +SlidingWindow(ctx, key, WindowParams) WindowResult
      +Acquire(ctx, key, ConcurrencyParams) LeaseResult
      +Release(ctx, key, leaseID)
    }
    class Clock {
      <<interface>>
      +Now() time.Time
    }

    RateLimiter --> RuleMatcher
    RateLimiter --> DescriptorBuilder
    RateLimiter --> Algorithm
    RateLimiter --> DecisionAggregator
    Algorithm --> Store
    Algorithm --> Clock
```

![Class Design — Strategy Pattern](assets/rate-limiter/06-class-design.svg)

Key design points:

- `RateLimiter.Check` orchestrates; it does not contain algorithm logic. Rule matching, descriptor construction, algorithm dispatch, and aggregation are separate collaborators.
- `Algorithm` is a strategy interface. Swapping from in-memory to Redis, or from token bucket to sliding window, does not change `Check`.
- `Store` uses **operation-specific methods**, not a generic `Get/Set`. This makes it structurally impossible to write a racy read-then-write from the caller. The store implementation owns the atomic boundary.
- `Clock` is injectable. Every implementation receives `now time.Time` rather than calling `time.Now()` directly, which makes tests deterministic without real timers.

---

## Internal Interfaces

```go
// Algorithm is the strategy interface. Each implementation handles one algorithm
// for both in-memory and Redis backends.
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

```go
// Store abstracts over Redis Lua scripts (distributed) and sync.Map (in-process).
// Each method is atomic end-to-end — no caller can split a read from its write.
type Store interface {
    TokenBucket(ctx context.Context, key string, p TokenBucketParams) (BucketResult, error)
    FixedWindow(ctx context.Context, key string, p WindowParams) (WindowResult, error)
    SlidingWindow(ctx context.Context, key string, p WindowParams) (WindowResult, error)
    Acquire(ctx context.Context, key string, p ConcurrencyParams) (LeaseResult, error)
    Release(ctx context.Context, key string, leaseID string) error
}
```

> **Why operation-specific methods?** It forces atomicity at the API boundary. Redis uses Lua, SQL uses transactions, in-memory uses per-key mutexes — all without the caller knowing which backend is in use. A generic `Eval(script)` would leak Redis semantics into every algorithm implementation.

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
    }

    return l.aggregator.Combine(decisions), nil
}
```

```go
func (l *Limiter) applyFailureMode(rule Rule, err error) RuleDecision {
    log.Error("rate limiter store error", "rule", rule.ID, "err", err)
    metrics.Inc("rl.store_error", "rule", rule.ID)
    if rule.FailureMode == FailClosed {
        return RuleDecision{Allowed: false, Reason: "store_error_fail_closed", RuleID: rule.ID}
    }
    // FailOpen: allow the request, but still emit metrics so the outage is visible.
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
    participant ST as Store

    C->>RL: Check(request)
    RL->>RM: Match(request)
    RM-->>RL: []Rule
    loop each matching rule
        RL->>DB: Build(rule, request)
        DB-->>RL: store key
        RL->>ALG: Allow(ctx, key, rule, cost, now)
        ALG->>ST: atomic read-modify-write
        ST-->>ALG: BucketResult / WindowResult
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
        // Track the tightest remaining budget across all passing rules.
        if d.Remaining < result.Remaining {
            result.Remaining = d.Remaining
            result.Limit = d.Remaining // caller updates Limit from rule after the loop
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

**Why hash the descriptor?**

- Keeps keys short and predictable in Redis memory.
- Avoids storing raw PII or unbounded user input in Redis keys.
- Prevents key injection attacks via user-controlled route parameters.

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

**State** (two fields, stored as a Redis hash):

```text
tokens         int64   — current fill level
last_refill_ms int64   — Unix milliseconds; updated to server time on each refill
```

**Parameters** (from `rule.Limit`):

```text
Capacity        int64           — maximum tokens; also maximum burst
RefillTokens    int64           — tokens added per RefillInterval
RefillInterval  time.Duration   — refill cadence, e.g. time.Second
```

**Invariant**: `0 ≤ tokens ≤ Capacity`

![Token Bucket — mechanics](assets/rate-limiter/03-token-bucket.svg)

The diagram shows discrete interval-based refill: the algorithm calculates how many complete `RefillInterval` periods have elapsed since `last_refill_ms`, adds `intervals × RefillTokens` (capped at `Capacity`), then checks whether `cost` tokens are available. The entire cycle is one atomic operation.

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

// Allow implements Algorithm. It extracts parameters from rule.Limit and uses
// the injected now rather than calling time.Now() directly.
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

> **Staff-level notes**:
> - Use lock striping (shard the mutex map by key hash) at high RPS; one global mutex serialises all keys.
> - `cost > Capacity` should be rejected at configuration validation time, not silently allowed or silently rejected.
> - For distributed use, the in-memory implementation is a local fallback only. It does not coordinate across processes.

### Redis Implementation (Lua Script)

```lua
-- KEYS[1] = store key
-- ARGV: capacity, refill_tokens, refill_interval_ms, cost, now_ms, ttl_ms
local capacity          = tonumber(ARGV[1])
local refill_tokens     = tonumber(ARGV[2])
local refill_interval   = tonumber(ARGV[3])
local cost              = tonumber(ARGV[4])
local now_ms            = tonumber(ARGV[5])
local ttl_ms            = tonumber(ARGV[6])

local bucket       = redis.call("HMGET", KEYS[1], "tokens", "last_refill_ms")
local tokens       = tonumber(bucket[1])
local last_refill  = tonumber(bucket[2])

-- Initialise on first access.
if tokens == nil then
    tokens      = capacity
    last_refill = now_ms
end

-- Discrete interval refill — mirrors the Go implementation.
local elapsed   = math.max(0, now_ms - last_refill)
local intervals = math.floor(elapsed / refill_interval)
if intervals > 0 then
    tokens      = math.min(capacity, tokens + intervals * refill_tokens)
    last_refill = last_refill + intervals * refill_interval
end

local allowed        = 0
local retry_after_ms = 0

if tokens >= cost then
    tokens  = tokens - cost
    allowed = 1
else
    local missing    = cost - tokens
    retry_after_ms   = math.ceil(missing / refill_tokens) * refill_interval
end

redis.call("HMSET", KEYS[1], "tokens", tokens, "last_refill_ms", last_refill)
redis.call("PEXPIRE", KEYS[1], ttl_ms)

return {allowed, tokens, retry_after_ms}
```

Production refinements:

- Load the script once with `SCRIPT LOAD`; call it with `EVALSHA` to avoid resending the script body on every request.
- Set `ttl_ms` to at least `capacity / refill_tokens × refill_interval + slack` so a fully-drained bucket can always refill before the key expires.
- Pass `now_ms` from the Redis server clock (`TIME` command) rather than the client clock to avoid skew between gateway replicas.
- In Redis Cluster, all keys touched by a single script must hash to the same slot. Use hash tags `{user:42}` when a script needs multiple keys.

---

## Algorithm 2: Fixed Window Counter

**Use for**: coarse daily or monthly quotas where a 2× boundary burst is acceptable.

**State**: one counter per `(rule, descriptor, window_id)` triple.

```text
key   = rl:v1:{rule_id}:{descriptor_hash}:{floor(now_unix / window_seconds)}
value = integer counter
TTL   = window_duration + slack
```

**Redis shape** (must be atomic — use Lua or `MULTI/EXEC`):

```lua
local count = redis.call("INCR", KEYS[1])
if count == 1 then
    redis.call("PEXPIRE", KEYS[1], tonumber(ARGV[1])) -- ttl_ms
end
return count
```

> Issuing `INCR` and `EXPIRE` as separate commands risks leaving a counter without a TTL if the process crashes between them.

![Fixed Window — Boundary Burst Problem](assets/rate-limiter/01-fixed-window.svg)

Both windows count independently. 100 requests at 12:00:59 and 100 at 12:01:00 both pass because each window sees a fresh counter. There is no shared state to detect the cross-boundary burst. Prefer sliding window or token bucket for abuse-control use cases.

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

The diagram shows both variants side-by-side with the formula variable names matching this document exactly.

---

## Algorithm 4: Sliding Window Log

**Use for**: security-sensitive, low-cardinality limits (OTP attempts, login rate, password resets).

**State**: a Redis sorted set of request timestamps per key.

**Redis shape** (single Lua script):

```lua
local window_ms = tonumber(ARGV[1])
local cost      = tonumber(ARGV[2])
local limit     = tonumber(ARGV[3])
local now_ms    = tonumber(ARGV[4])
local ttl_ms    = tonumber(ARGV[5])

redis.call("ZREMRANGEBYSCORE", KEYS[1], "-inf", now_ms - window_ms)
local count = tonumber(redis.call("ZCARD", KEYS[1]))

if count + cost <= limit then
    redis.call("ZADD", KEYS[1], now_ms, now_ms .. "-" .. math.random())
    redis.call("PEXPIRE", KEYS[1], ttl_ms)
    return {1, limit - count - cost}
else
    return {0, 0}
end
```

**Pros**: exact "last N seconds" semantics — no approximation.

**Cons**: memory grows with the number of requests in the window. At 100 req/min per user with 1M users, that is up to 100M sorted set entries. Only viable at low cardinality or low rate.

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

```go
// ConcurrencyAlgorithm implements Algorithm using Store.Acquire and Store.Release.
type ConcurrencyAlgorithm struct {
    store Store
    clock Clock
}

func (c *ConcurrencyAlgorithm) Allow(
    ctx context.Context,
    key string,
    rule Rule,
    cost int64,
    now time.Time,
) (RuleDecision, error) {
    leaseTTL := 30 * time.Second // must exceed max expected request duration
    result, err := c.store.Acquire(ctx, key, ConcurrencyParams{
        Limit:    rule.Limit.MaxConcurrency,
        LeaseTTL: leaseTTL,
    })
    if err != nil {
        return RuleDecision{}, err
    }
    if !result.Acquired {
        return RuleDecision{
            Allowed:   false,
            RuleID:    rule.ID,
            Remaining: 0,
            Reason:    "concurrency_limit_reached",
        }, nil
    }
    // Caller must call store.Release(ctx, key, result.LeaseID) after the handler returns.
    return RuleDecision{
        Allowed:   true,
        RuleID:    rule.ID,
        Remaining: result.Remaining,
    }, nil
}
```

> **Staff-level notes**:
> - Lease TTL prevents permanent capacity loss if the handler crashes before releasing.
> - `Release` must be idempotent — double-releasing should not return extra capacity.
> - Long handlers should heartbeat the lease TTL rather than setting an arbitrarily long TTL upfront.
> - The lease ID returned by `Acquire` must be stored in the request context and passed to `Release` in a deferred call.

---

## Thread Safety

### In-Memory Store

```go
// Use a sharded mutex map to reduce lock contention at high RPS.
// Sharding by key hash means only requests for the same key contend.
type ShardedStore struct {
    shards [256]shard
}

type shard struct {
    mu     sync.Mutex
    states map[string]any
}

func (s *ShardedStore) shard(key string) *shard {
    h := fnv.New32a()
    h.Write([]byte(key))
    return &s.shards[h.Sum32()%256]
}
```

Additional practices:

- Expire stale state lazily on access, plus a background janitor goroutine to bound memory.
- Never hold a shard lock while calling external I/O.

### Redis Store

- The Lua script is the synchronisation primitive — Redis executes it atomically on a single thread.
- Bound the connection pool. An unbounded pool can exhaust Redis file descriptors under burst.
- Set a tight dial and read timeout. A slow Redis should not stall the HTTP request path.
- Per-rule `FailureMode` decides what happens on timeout — never apply a single global policy.

---

## Error Handling

```go
type FailureMode string

const (
    FailOpen   FailureMode = "fail_open"
    FailClosed FailureMode = "fail_closed"
)
```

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
// Key point: all rules are evaluated before Combine is called.
// There is no short-circuit on first denial at the loop level —
// this ensures all rules are charged (or attempted), which gives
// accurate remaining counts for all dimensions.
```

---

## Response Headers

```go
// Headers builds the standard rate-limit response headers from the aggregate Decision.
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
    nextAllowed map[string]int // message → next allowed timestamp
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
    times  [300]int // second timestamp for slot i
    counts [300]int // hit count for that second
}

func (h *HitCounter) Hit(ts int) {
    i := ts % 300
    if h.times[i] != ts { // new second — reset the slot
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
| Long idle key | TTL deletes state; next request starts fresh — this is correct behaviour. |
| Clock moves backward | Clamp `elapsed = max(0, elapsed)`. Prefer Redis server time for distributed. |
| Multiple rules deny | Return the denial from the highest-priority rule. |
| Store timeout | Apply per-rule `FailureMode`. |
| Very long descriptor | Hash and cap at a fixed length in `DescriptorBuilder`. |
| Missing identity | Fall back to IP-based policy, or deny for protected routes. |
| High-cardinality attack | Validate descriptor parts; cap total key count per tenant. |
| Retries counted separately | Each retry is a separate request and consumes cost. Idempotency-aware refunds are a separate feature. |

---

## Testing Plan

### Unit Tests

- Token bucket: allows exactly `Capacity` requests immediately, then rejects.
- Token bucket: refills exactly `RefillTokens` after one `RefillInterval`.
- Token bucket: `RetryAfter` equals `⌈missing / RefillTokens⌉ × RefillInterval`.
- Fixed window: demonstrates 2× boundary burst when tested across a window boundary.
- Sliding window counter: boundary burst is smoothed to ≤ limit.
- Sliding log: timestamps outside the window are excluded.
- Concurrency limiter: `Acquire` fails when active count equals `MaxConcurrency`.
- Concurrency limiter: expired leases free capacity without an explicit `Release`.
- Multiple rules: denied if any enforced rule denies; shadow rules do not block.
- `applyFailureMode`: `FailOpen` allows; `FailClosed` denies.

### Concurrency Tests

- 100 goroutines each call `Allow` with 1 token against a bucket of capacity 10. Exactly 10 succeed.
- Same test against Redis Lua script — verify no double-spend under parallel clients.
- `Release` is idempotent: releasing the same lease ID twice does not return extra capacity.

### Property Tests

- `tokens` after any sequence of operations is always in `[0, Capacity]`.
- `Remaining` in any `Decision` is always ≥ 0.
- Advancing `now` can only increase `tokens`, never decrease it (absent a request).
- Expired window keys are eventually removed from memory.

### Integration Tests

- Redis Lua script returns correct `{allowed, tokens, retry_after_ms}` tuple.
- Script handles a missing key (first access) identically to a zeroed key.
- Script sets TTL; key disappears after TTL elapses.
- Store timeout triggers `applyFailureMode` rather than panicking.
- Fallback in-process limiter activates when Redis is unavailable.

---

## Interview Deep Dives

### Why the Strategy Pattern?

Algorithm semantics differ significantly in state shape, atomicity requirements, and retry behaviour. A strategy interface keeps `Check` stable as algorithms are added or swapped. The alternative — a large `switch` inside `Check` — becomes unmaintainable and makes unit testing harder.

### Why Injectable Clock?

Rate limiters are time-sensitive. Real-time tests are slow and non-deterministic. Passing `now time.Time` to every `Allow` call allows tests to fast-forward time without goroutine sleeps or real timers.

### Why Atomic Store Methods?

The fundamental race is read-check-write. Without atomicity:

```
goroutine A: reads tokens = 1  ← both read the same value
goroutine B: reads tokens = 1
goroutine A: tokens >= 1 → writes tokens = 0
goroutine B: tokens >= 1 → writes tokens = 0  ← double spend
```

The Store interface makes it structurally impossible to write this split from the caller layer.

### Why Not Refund on Later Rule Denial?

A refund across two independently stored descriptors is a distributed transaction. The cost: two-phase commit, rollback logic, and potential deadlocks. For abuse protection, minor over-counting on the first rule is acceptable. For billing-grade quotas, use a reservation/commit model.

### How to Extend for New Key Dimensions?

Add a new `DescriptorPart.Kind`, not a new algorithm. Per-country or per-device limits use the same algorithms with different key construction. The algorithm is independent of what is being counted.

---

## Staff-Level Checklist

- [ ] Public API is a single `Check` method returning an aggregate `Decision`.
- [ ] `AlgorithmType` constants are defined; `Rule.Algorithm` references them.
- [ ] Rule matching is compiled into a route-level plan — no per-request DB scans.
- [ ] `DescriptorBuilder` hashes long values; no PII or raw user input in Redis keys.
- [ ] `Algorithm` is a strategy interface; `Check` dispatches via `algorithms[rule.Algorithm]`.
- [ ] `Store` uses operation-specific methods; no caller can split a read from its write.
- [ ] In-memory store uses per-key or sharded locks, not one global mutex.
- [ ] Redis store uses Lua scripts loaded via `EVALSHA`.
- [ ] Every store key has a TTL.
- [ ] `FailureMode` is per-rule, not a global setting.
- [ ] `ConcurrencyAlgorithm` wraps `Store.Acquire/Release`, not a separate interface.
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
