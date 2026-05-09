# Rate Limiter LLD

## Interview Positioning

The LLD problem is about building a clean, testable, extensible rate limiter. Keep the architecture talk brief and focus on:

- Domain model and APIs.
- Algorithm strategies.
- Thread safety.
- Atomic distributed state updates.
- Boundary behavior.
- Testing.
- Extensibility for new policies such as weighted requests and concurrency limits.

The HLD companion note is `../system-design/distributed-rate-limiter-hld.md`.

## Scope

Design a rate limiter component used by an HTTP gateway, service, or SDK.

It should support:

- Per-user, per-IP, per-API-key, per-tenant, per-route, and global keys.
- Multiple algorithms: token bucket, fixed window, sliding window counter, sliding log, and concurrency limit.
- Multiple matching rules per request.
- Weighted cost per request.
- In-memory implementation for single process tests.
- Redis-backed implementation for distributed use.
- Deterministic tests with fake clocks.

## Public API

```go
type RateLimiter interface {
    Check(ctx context.Context, req RequestContext) (Decision, error)
}
```

```go
type RequestContext struct {
    SubjectID string            // user, api key, service, or anonymous id
    TenantID  string
    Route     string            // normalized route template, not raw URL
    Method    string
    IP        string
    Region    string
    Headers   map[string]string
    Claims    map[string]string
    Cost      int64             // default 1
    Now       time.Time         // injectable for tests; production may ignore
}
```

```go
type Decision struct {
    Allowed       bool
    Reason        string
    RuleID        string
    Limit         int64
    Remaining     int64
    RetryAfter    time.Duration
    ResetAt       time.Time
    ShadowOnly    bool
    Headers       map[string]string
}
```

Design choice:

> Return one aggregate decision from `Check`. Internally, evaluate all matching rules and deny if any enforced rule denies.

## Domain Model

```go
type Rule struct {
    ID          string
    Name        string
    Priority    int
    Match       MatchSpec
    Descriptor  DescriptorSpec
    Algorithm   AlgorithmType
    Limit       LimitSpec
    Action      Action
    FailureMode FailureMode
    Enabled     bool
    Shadow      bool
}

type MatchSpec struct {
    Methods []string
    Routes  []string
    Tenants []string
    Claims  map[string]string
}

type DescriptorSpec struct {
    Parts []DescriptorPart
}

type DescriptorPart struct {
    Kind  string // "tenant", "user", "api_key", "ip", "route", "global"
    Value string // literal for global/route-specific dimensions
}

type LimitSpec struct {
    Capacity       int64
    RefillTokens   int64
    RefillInterval time.Duration
    Window         time.Duration
    MaxConcurrency int64
}
```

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
      +Allow(ctx, key, rule, cost, now) RuleDecision
    }
    class StateStore {
      <<interface>>
      +Eval(ctx, op) StoreResult
    }
    class Clock {
      <<interface>>
      +Now() time.Time
    }

    RateLimiter --> RuleMatcher
    RateLimiter --> DescriptorBuilder
    RateLimiter --> Algorithm
    RateLimiter --> DecisionAggregator
    Algorithm --> StateStore
    Algorithm --> Clock
```

The diagram below is a static rendering for PDF export. It shows the same structure with concrete implementation examples for each interface slot.

![Class Design — Strategy Pattern](assets/rate-limiter/06-class-design.svg)

Key design points visible in the diagram:

- `RateLimiter` owns only `Check`. Rule evaluation, descriptor construction, and aggregation are separate collaborators, not inlined methods.
- `Algorithm` is a strategy interface. `TokenBucketLimiter`, `SlidingWindowLimiter`, and `FixedWindowLimiter` are interchangeable implementations with no shared state between them.
- `StateStore` hides whether the backend is Redis or `sync.Map`. Algorithm code never calls `EVAL` directly; it calls a typed store method that enforces atomicity at the boundary.
- `NoopLimiter` always returns allowed. Use it in tests and local dev to remove the limiter from the equation without changing any call site.
- `PolicyResolver` reads the active limit for an identity and tier. It is the only component that talks to a config store or database; algorithm code is policy-agnostic.

## Internal Interfaces

```go
type Algorithm interface {
    Allow(ctx context.Context, key string, rule Rule, cost int64, now time.Time) (RuleDecision, error)
}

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

type DescriptorBuilder interface {
    Build(rule Rule, req RequestContext) (string, error)
}

type Clock interface {
    Now() time.Time
}
```

Storage abstraction:

```go
type Store interface {
    TokenBucket(ctx context.Context, key string, p TokenBucketParams) (BucketResult, error)
    FixedWindow(ctx context.Context, key string, p WindowParams) (WindowResult, error)
    SlidingWindow(ctx context.Context, key string, p WindowParams) (WindowResult, error)
    Acquire(ctx context.Context, key string, p ConcurrencyParams) (LeaseResult, error)
    Release(ctx context.Context, key string, leaseID string) error
}
```

Why use operation-specific store methods instead of a generic `Get/Set`?

- It forces atomicity at the boundary.
- It lets Redis use Lua, SQL use transactions, and in-memory use locks without leaking implementation details.
- It makes race-prone read-check-write code harder to write accidentally.

## Decision Flow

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
    RM-->>RL: rules
    loop each matching rule
        RL->>DB: Build(rule, request)
        DB-->>RL: descriptor key
        RL->>ALG: Allow(key, rule, cost, now)
        ALG->>ST: atomic update/check
        ST-->>ALG: allowed, remaining, retry
        ALG-->>RL: RuleDecision
    end
    RL-->>C: aggregate Decision
```

Aggregation:

```go
func Combine(decisions []RuleDecision) Decision {
    result := Decision{Allowed: true, Remaining: math.MaxInt64}

    for _, d := range decisions {
        if d.Remaining < result.Remaining {
            result.Remaining = d.Remaining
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

In production, choose the denial reason deliberately: first priority, most specific rule, longest retry, or lowest remaining budget. State the choice.

## Descriptor Keys

Never build keys from raw unbounded values without normalization.

This section maps directly to the HLD shared-state design:

```text
Rule.ID + DescriptorBuilder.Build(rule, request) -> Redis/store key
```

The descriptor is the logical subject being limited. The store key is the physical address where that subject's algorithm state lives.

Example:

```text
RequestContext:
  SubjectID = "42"
  Method = "GET"
  Route = "/v1/search"

Rule:
  ID = "r_user_search_100rpm"
  Descriptor.Parts = ["user", "route"]

DescriptorBuilder output before hashing:
  user:42:route:GET_/v1/search

Final store key:
  rl:v1:r_user_search_100rpm:a18f09c2
```

Why include `Rule.ID`?

The same descriptor can have multiple independent limits:

```text
user:42:route:GET_/v1/search -> 100 requests/minute
user:42:route:GET_/v1/search -> 5,000 requests/day
```

Those policies must not share one bucket. The rule ID separates their state.

Why hash the descriptor?

- Keeps keys short and predictable.
- Avoids storing raw PII or long URLs in Redis.
- Prevents unbounded key size from user-controlled input.
- Still allows debug logs to record a sampled, sanitized descriptor separately when needed.

Good:

```text
rl:v1:r_tenant_orders_1kpm:tenant_acme_route_hash
rl:v1:r_user_search_100rpm:user_42_route_hash
rl:v1:r_global_feed_50krps:global_route_hash
```

Bad:

```text
rl:/v1/search?q=unbounded-user-input-and-pii
```

Rules:

- Use route templates, not raw URLs.
- Hash very long values.
- Include rule ID and config version when needed.
- Keep API secrets out of keys. Use API key ID.
- Apply TTL to all request-path state.

## Algorithm 1: Token Bucket

Use for most API rate limits.

State per key:

```text
tokens
last_refill_time
```

Parameters:

```text
capacity       maximum burst
refill_rate    tokens added per interval
interval       refill interval
cost           tokens needed by this request
```

Invariant:

```text
0 <= tokens <= capacity
```

![Token Bucket — mechanics](assets/rate-limiter/03-token-bucket.svg)

The diagram makes the two state fields concrete: `tokens` (current fill level) and `last_refill_ts` (when tokens were last added). On each request, elapsed time since `last_refill_ts` determines how many tokens to add before checking whether `cost` tokens are available. The entire read-refill-consume-write cycle runs inside one Lua script so no two concurrent requests can both see the same pre-consume count.

Go-style in-memory implementation:

```go
type TokenBucketState struct {
    Tokens       int64
    LastRefillAt time.Time
}

type InMemoryTokenBucket struct {
    mu     sync.Mutex
    clock  Clock
    states map[string]TokenBucketState
}

func (b *InMemoryTokenBucket) Allow(
    key string,
    capacity int64,
    refillTokens int64,
    refillInterval time.Duration,
    cost int64,
) RuleDecision {
    b.mu.Lock()
    defer b.mu.Unlock()

    now := b.clock.Now()
    st, ok := b.states[key]
    if !ok {
        st = TokenBucketState{Tokens: capacity, LastRefillAt: now}
    }

    elapsed := now.Sub(st.LastRefillAt)
    intervals := int64(elapsed / refillInterval)
    if intervals > 0 {
        added := intervals * refillTokens
        st.Tokens = min(capacity, st.Tokens+added)
        st.LastRefillAt = st.LastRefillAt.Add(time.Duration(intervals) * refillInterval)
    }

    if cost <= 0 {
        cost = 1
    }

    if st.Tokens >= cost {
        st.Tokens -= cost
        b.states[key] = st
        return RuleDecision{Allowed: true, Remaining: st.Tokens}
    }

    missing := cost - st.Tokens
    intervalsNeeded := divCeil(missing, refillTokens)
    retryAfter := time.Duration(intervalsNeeded) * refillInterval

    b.states[key] = st
    return RuleDecision{
        Allowed:    false,
        Remaining:  st.Tokens,
        RetryAfter: retryAfter,
        ResetAt:    now.Add(retryAfter),
        Reason:     "rate_limit_token_bucket",
    }
}
```

Staff-level details:

- For a single process, use lock striping instead of one global mutex if throughput matters.
- For distributed use, do not use `GET`, compute, then `SET` from the client. That allows double spending under concurrency.
- Prefer integer or fixed-point arithmetic over floats.
- Decide what happens when `cost > capacity`: reject always, allow with debt, or clamp by policy. For public APIs, reject with a clear config error or explicit override.

## Redis Token Bucket

A distributed token bucket must check and update state atomically.

Lua sketch:

```lua
local key = KEYS[1]
local capacity = tonumber(ARGV[1])
local refill_tokens = tonumber(ARGV[2])
local refill_interval_ms = tonumber(ARGV[3])
local cost = tonumber(ARGV[4])
local now_ms = tonumber(ARGV[5])
local ttl_ms = tonumber(ARGV[6])

local bucket = redis.call("HMGET", key, "tokens", "last_refill_ms")
local tokens = tonumber(bucket[1])
local last_refill_ms = tonumber(bucket[2])

if tokens == nil then
  tokens = capacity
  last_refill_ms = now_ms
end

local elapsed = math.max(0, now_ms - last_refill_ms)
local intervals = math.floor(elapsed / refill_interval_ms)

if intervals > 0 then
  tokens = math.min(capacity, tokens + intervals * refill_tokens)
  last_refill_ms = last_refill_ms + intervals * refill_interval_ms
end

local allowed = 0
local retry_after_ms = 0

if tokens >= cost then
  tokens = tokens - cost
  allowed = 1
else
  local missing = cost - tokens
  retry_after_ms = math.ceil(missing / refill_tokens) * refill_interval_ms
end

redis.call("HMSET", key, "tokens", tokens, "last_refill_ms", last_refill_ms)
redis.call("PEXPIRE", key, ttl_ms)

return {allowed, tokens, retry_after_ms}
```

Production refinements:

- Use `EVALSHA` after loading the script.
- Set TTL to at least the time needed to refill from empty to full, plus slack.
- Use Redis server time if client clocks vary materially.
- In Redis Cluster, all keys touched by one script must map to the same slot.
- Add script-level validation for negative time, bad cost, and bad limits.

## Algorithm 2: Fixed Window Counter

Use for coarse quotas where boundary bursts are acceptable.

State:

```text
key = rule + descriptor + floor(now / window)
counter with TTL
```

Redis implementation shape:

```text
INCR key
EXPIRE key window + slack
allow if counter <= limit
```

Caveat:

`INCR` and `EXPIRE` should be atomic for first creation. Use Lua or `MULTI/EXEC`; otherwise a crash between `INCR` and `EXPIRE` can leave a counter without TTL.

Boundary problem:

```text
limit = 100/minute
100 requests at 12:00:59
100 requests at 12:01:00
= 200 requests in roughly 1 second
```

![Fixed Window — Boundary Burst Problem](assets/rate-limiter/01-fixed-window.svg)

Both windows count to 100 independently. An attacker who knows the window boundary can reliably double the effective rate limit in a two-second window. The diagram also highlights that each window counter sits in a separate Redis key with its own TTL, so there is no shared state between windows to detect the cross-boundary burst. This is the core reason to prefer sliding window or token bucket for abuse-control use cases.

This is acceptable for coarse daily quotas, not for strict abuse control.

## Algorithm 3: Sliding Window Counter

Use when fixed-window boundary bursts are too generous but a full timestamp log is too expensive.

State:

```text
current_window_count
previous_window_count
current_window_start
```

Estimate:

```text
elapsed_ratio = elapsed_in_current_window / window_size
weighted_previous = previous_count * (1 - elapsed_ratio)
estimated = current_count + weighted_previous
allow if estimated + cost <= limit
```

Pros:

- O(1) or O(number_of_buckets) memory per key.
- Smooths fixed-window boundary spikes.

Cons:

- Approximate. It assumes traffic was evenly distributed in the previous window.
- Headers are less intuitive because remaining budget is an estimate.

![Sliding Window — Log vs Counter Comparison](assets/rate-limiter/02-sliding-window.svg)

The left panel shows the sliding log: a sorted set of timestamps, pruned on each request to the rolling window. The right panel shows the sliding counter: two scalar counters and a linear-interpolation estimate. The comparison table at the bottom makes the memory and accuracy tradeoff concrete. In most production systems with millions of active keys, the sliding counter is the right default. The sliding log is reserved for low-cardinality, security-sensitive limits such as OTP or login attempts where exact semantics matter more than memory cost.

## Algorithm 4: Sliding Window Log

Use for low-rate, security-sensitive limits.

State:

```text
sorted timestamps per key
```

Redis shape:

```text
ZREMRANGEBYSCORE key -inf now-window
ZCARD key
if count + cost <= limit:
  ZADD key now unique_request_id
PEXPIRE key window + slack
```

Must be one Lua script to avoid races.

Pros:

- Exact "last N seconds" semantics.

Cons:

- Memory grows with requests in the window.
- More expensive than token bucket or fixed counters.

## Algorithm 5: Concurrency Limiter

This limits active work, not request rate.

Use when the resource is harmed by simultaneous work:

- Long-running report generation.
- Payment mutations on the same object.
- Search queries that hold expensive CPU.
- Third-party API calls with concurrent connection limits.

API:

```go
type ConcurrencyLimiter interface {
    Acquire(ctx context.Context, key string, limit int64, ttl time.Duration) (leaseID string, ok bool, err error)
    Release(ctx context.Context, key string, leaseID string) error
}
```

Redis state:

```text
active_count
lease_id -> expiry
```

Staff-level details:

- Use lease TTL so leaked permits eventually return.
- Release should be idempotent.
- If the handler crashes after acquire, TTL cleanup prevents permanent capacity loss.
- Long requests should heartbeat or use a TTL longer than max expected duration.

## Thread Safety

In-memory implementation:

- Use per-key locks, lock striping, or a sharded map.
- Avoid one mutex for all keys at high RPS.
- Cleanup expired state lazily on access plus periodically in a background janitor.
- Use a fake clock in tests.

Redis implementation:

- Treat Redis script as the synchronization primitive.
- Client-side connection pooling must be bounded.
- Use short timeouts. The limiter should not hang the request path.
- Decide per rule whether store errors fail open or fail closed.

## Error Handling

```go
type FailureMode string

const (
    FailOpen   FailureMode = "fail_open"
    FailClosed FailureMode = "fail_closed"
)
```

Policy:

- Fail open for low-risk read traffic when availability is more important.
- Fail closed for login, signup, payment, OTP, expensive writes, or contractual downstream limits.
- If failing open, still apply local emergency limits.
- Always emit metrics on store errors and timeouts.

## Rule Matching

Compile rules before the request path.

Bad:

```text
for every request:
  scan every rule in the database
```

Good:

```text
route -> method -> candidate rule IDs
tenant overrides -> merged plan
plan version -> cached descriptor builders
```

Rule precedence:

1. Emergency block/allow rules.
2. Tenant-specific overrides.
3. Endpoint-specific rules.
4. Subject-specific rules.
5. Global defaults.

## Handling Multiple Rules

Example:

```text
POST /v1/payments
cost = 5

rules:
  tenant: 5000 points/minute
  api key: 1000 points/minute
  endpoint: 200 points/minute
  concurrency: 30 active requests
```

Implementation approach:

```go
func (l *Limiter) Check(ctx context.Context, req RequestContext) (Decision, error) {
    if req.Cost <= 0 {
        req.Cost = 1
    }

    rules := l.matcher.Match(req)
    decisions := make([]RuleDecision, 0, len(rules))
    now := l.clock.Now()

    for _, rule := range rules {
        key, err := l.descriptors.Build(rule, req)
        if err != nil {
            return Decision{Allowed: false, Reason: "bad_descriptor"}, err
        }

        alg := l.algorithms[rule.Algorithm]
        d, err := alg.Allow(ctx, key, rule, req.Cost, now)
        if err != nil {
            d = l.applyFailureMode(rule, err)
        }
        decisions = append(decisions, d)
    }

    return l.aggregator.Combine(decisions), nil
}
```

Important subtlety:

If rule A allows and charges the request, but rule B denies, should A be refunded? Most high-throughput limiters do not refund because distributed refunds add complexity and race risk. They accept small over-counting on denied requests. For billing-grade quota, you need a stricter multi-key transaction or evaluate non-mutating checks before mutating where possible.

## Headers

Build headers from the rule that determined the final response.

```go
func Headers(d Decision) map[string]string {
    h := map[string]string{}
    h["X-RateLimit-Limit"] = strconv.FormatInt(d.Limit, 10)
    h["X-RateLimit-Remaining"] = strconv.FormatInt(max(0, d.Remaining), 10)
    if !d.ResetAt.IsZero() {
        h["X-RateLimit-Reset"] = strconv.FormatInt(d.ResetAt.Unix(), 10)
    }
    if !d.Allowed && d.RetryAfter > 0 {
        h["Retry-After"] = strconv.FormatInt(int64(math.Ceil(d.RetryAfter.Seconds())), 10)
    }
    return h
}
```

For token bucket, `ResetAt` often means "when enough tokens exist for one request of this cost," not "when the full bucket resets." Be clear in the API contract.

## LeetCode-Style Foundations

These are useful warmups, but not the full LLD.

### Logger Rate Limiter

Problem shape: a message can be printed only once every 10 seconds.

Data structure:

```go
type Logger struct {
    nextAllowed map[string]int
}

func (l *Logger) ShouldPrint(ts int, msg string) bool {
    next, ok := l.nextAllowed[msg]
    if ok && ts < next {
        return false
    }
    l.nextAllowed[msg] = ts + 10
    return true
}
```

This teaches per-key cooldown.

### Hit Counter

Problem shape: count hits in the last 300 seconds.

Data structure:

```go
type HitCounter struct {
    times  [300]int
    counts [300]int
}

func (h *HitCounter) Hit(ts int) {
    i := ts % 300
    if h.times[i] != ts {
        h.times[i] = ts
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

This teaches rolling buckets and lazy expiration.

## Edge Cases

| Edge case | Expected handling |
| --- | --- |
| `cost <= 0` | Normalize to 1 or reject config/input. |
| `cost > capacity` | Reject unless policy allows debt. |
| First request for key | Initialize full token bucket or zero counter depending on algorithm. |
| Long idle key | TTL deletes state; next request starts fresh. |
| Time moves backward | Clamp elapsed to zero; prefer monotonic/server time. |
| Multiple rules deny | Choose deterministic reason. |
| Redis timeout | Apply per-rule failure mode. |
| Very long descriptor | Hash and cap length. |
| Missing identity | Fall back to IP/anonymous policy or deny for protected routes. |
| High-cardinality descriptors | TTL, caps, validation, and abuse detection. |
| Duplicate retries | Usually count each retry; idempotency-aware refund is a special feature. |

## Testing Plan

Unit tests:

- Token bucket allows up to capacity immediately.
- Token bucket refills exactly after intervals.
- Token bucket rejects when tokens are insufficient.
- Retry-after is correct for missing tokens.
- Fixed window demonstrates boundary behavior.
- Sliding window counter smooths boundary behavior.
- Sliding log expires old timestamps exactly.
- Concurrency limiter releases permits and expires leaked leases.
- Multiple rules deny if any enforced rule denies.
- Shadow rules do not block.
- Failure mode returns expected decision.

Concurrency tests:

- 100 goroutines compete for 10 tokens; exactly 10 pass for in-memory locked version.
- Redis script under parallel clients does not double-spend.
- Release is idempotent for concurrency leases.

Property tests:

- Tokens never exceed capacity.
- Remaining never goes below zero in response.
- Increasing time cannot reduce available tokens except by request cost.
- Expired windows eventually release memory.

Integration tests:

- Redis Lua script returns expected values.
- Script survives missing keys.
- Script sets TTL.
- Client uses timeouts.
- Fallback behavior triggers on Redis outage.

## Interview Deep Dives

### Why Strategy Pattern?

Different algorithms have different state and semantics. A strategy interface keeps the request path stable while allowing new algorithms to be added without turning `Check` into a large conditional.

### Why Fake Clock?

Rate limiters are time machines with API endpoints. Without a fake clock, tests become slow and flaky.

### Why Atomic Store Methods?

The core race is read-check-write. Two requests can both see the same remaining token and both pass unless the check and mutation are atomic.

### Why Not Refund On Later Rule Deny?

Refunding across multiple descriptors creates a distributed transaction. For abuse protection, slight over-counting is usually acceptable. For billing-grade quotas, design a stricter reservation/commit model.

### How To Extend For New Dimensions?

Add descriptor parts, not new algorithms. For example, per-tenant, per-route, and per-country limits should all become different descriptor keys using the same algorithms.

## Staff-Level Checklist

- Clear public API.
- Rule matching separated from algorithm execution.
- Descriptor construction is normalized and safe.
- Algorithms are strategies.
- Store operations are atomic.
- In-memory version is thread-safe.
- Redis version uses Lua or equivalent.
- TTL and cleanup are part of the design.
- Failure mode is per rule.
- Multiple rules compose deterministically.
- Weighted requests and concurrency limits are supported.
- Tests use fake clocks and concurrency stress.

## Source Notes

- [Redis: Token bucket rate limiter with Redis and Go](https://redis.io/docs/latest/develop/use-cases/rate-limiter/go/) for Lua-based atomic token bucket implementation, response headers, goroutine safety, `EVALSHA`, and failure-mode examples.
- [LeetCode Wiki: Logger Rate Limiter](https://leetcode.doocs.org/en/lc/359/) for the per-key cooldown warmup.
- [LeetCode Wiki: Design Hit Counter](https://leetcode.doocs.org/en/lc/362/) for rolling-window counter warmups.
- [Hello Interview: Design a Distributed Rate Limiter](https://www.hellointerview.com/learn/system-design/problem-breakdowns/distributed-rate-limiter) for algorithm tradeoffs and interview framing.
- [Stripe: Rate limits](https://docs.stripe.com/rate-limits) for practical distinction between rate, endpoint, resource-specific, and concurrency limiters.
- [GitHub: REST API rate limits](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api) for primary/secondary limits, point costs, concurrency constraints, and client-facing limit headers.
- [NGINX: Limiting Access to Proxied HTTP Resources](https://docs.nginx.com/nginx/admin-guide/security-controls/controlling-access-proxied-http/) for leaky bucket behavior at the proxy layer.
- Supplemental interview blogs reviewed: [Medium/GeekCulture: System Design - Design A Rate Limiter](https://medium.com/geekculture/system-design-design-a-rate-limiter-81d200c9d392), [Tech Interview Dot Org: Rate Limiting System LLD](https://www.techinterview.org/post/3233467377/lld-leaky-bucket/), [SystemExperts: Design a Rate Limiter](https://www.systemexperts.io/blog/design-rate-limiter), and [Redis: Build 5 Rate Limiters with Redis](https://redis.io/tutorials/rate-limiting-getting-started/). Prefer Redis and production docs when claims conflict.
