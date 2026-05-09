# Rate Limiter — Staff-Level LLD Guide

> **Goal**: Design and implement a production-grade, extensible, distributed rate limiter. Know *why* each decision exists, not just *what* to build.

---

## 1. Mental Model First

A rate limiter answers one binary question for every incoming request:

```
Is this key (user / IP / API key / tenant) allowed to make a request right now?
```

It enforces a **policy**: `N requests per window W` for a given **key**, using a **storage backend** to coordinate state across processes.

Three orthogonal axes you control:

| Axis | Options |
|---|---|
| **Algorithm** | Fixed Window, Sliding Log, Sliding Counter, Token Bucket, Leaky Bucket |
| **Key space** | Per-user, per-IP, per-API-key, per-tenant, per-endpoint |
| **Storage** | In-memory (single node), Redis (distributed), hybrid |

---

## 2. The Five Algorithms

### 2.1 Fixed Window Counter

The simplest. Divide time into fixed windows. Count requests per window. Reject when count exceeds limit.

```
Window: [12:00:00 — 12:01:00]  Counter: 97
Window: [12:01:00 — 12:02:00]  Counter: 0  ← reset on boundary
```

**Redis ops**: `INCR key` + `EXPIRE key windowSize` (set TTL only on first request)

![Fixed Window — Boundary Burst Problem](assets/rate-limiter/01-fixed-window.svg)

**The boundary burst problem**: A client sends 100 requests at 12:00:59 and 100 more at 12:01:00. Both windows count 100 independently → **200 requests pass in ~2 seconds** against a "100/min" limit.

| | |
|---|---|
| **Memory** | O(1) per key |
| **Accuracy** | ±100% at boundary |
| **When to use** | Simple internal quotas where boundary bursts are acceptable |

---

### 2.2 Sliding Window Log

Store a **sorted set of timestamps** for every request. On each new request, prune entries older than `now − window`, count remaining, compare to limit.

```
Redis sorted set for user:abc:
  ZADD  rl:user:abc <now_ms> <uuid>
  ZREMRANGEBYSCORE rl:user:abc 0 <now_ms - window_ms>
  count = ZCARD rl:user:abc
```

![Sliding Window Algorithms Compared](assets/rate-limiter/02-sliding-window.svg)

| | |
|---|---|
| **Memory** | O(requests in window) per key — can be large |
| **Accuracy** | Exact |
| **When to use** | Small user base; exact enforcement required (e.g., financial APIs) |

---

### 2.3 Sliding Window Counter ⭐

A practical approximation. Keep counters for the **previous** and **current** fixed windows. Estimate the count in the rolling window using linear interpolation:

```
t_elapsed = time elapsed into current window
t_window  = window duration

estimate = prev_count × (1 - t_elapsed/t_window) + curr_count
```

**Example**: Limit = 100/min, prev = 72, curr = 38, 40% into current window:
```
estimate = 72 × 0.6 + 38 = 43.2 + 38 = 81.2  ← allow
```

| | |
|---|---|
| **Memory** | O(1) per key (two counters + timestamp) |
| **Accuracy** | ~99.997% (error bounded by < 0.003%) |
| **When to use** | High-scale APIs; default when token bucket burst is undesirable |

---

### 2.4 Token Bucket ⭐ (Most Common Default)

A bucket holds up to `capacity` tokens. Tokens refill at `refill_rate` per second. Each request consumes one token. If the bucket is empty → reject.

![Token Bucket](assets/rate-limiter/03-token-bucket.svg)

**State** (two fields, stored atomically in Redis):
```
tokens        float64   // current token count
last_refill   int64     // unix nanoseconds
```

**On each request** (in a Lua script):
```lua
local now        = tonumber(ARGV[1])
local capacity   = tonumber(ARGV[2])
local refill_rate= tonumber(ARGV[3])  -- tokens per nanosecond

local state = redis.call('HMGET', KEYS[1], 'tokens', 'last_refill')
local tokens      = tonumber(state[1]) or capacity
local last_refill = tonumber(state[2]) or now

-- Refill
local elapsed = now - last_refill
local new_tokens = math.min(capacity, tokens + elapsed * refill_rate)

if new_tokens >= 1 then
  redis.call('HMSET', KEYS[1], 'tokens', new_tokens - 1, 'last_refill', now)
  redis.call('EXPIRE', KEYS[1], 3600)
  return 1  -- allowed
else
  redis.call('HMSET', KEYS[1], 'tokens', new_tokens, 'last_refill', now)
  return 0  -- rejected
end
```

| | |
|---|---|
| **Memory** | O(1) per key |
| **Allows burst** | Yes, up to `capacity` |
| **Used by** | Amazon, Stripe, GitHub |
| **When to use** | Default for most public-facing APIs |

---

### 2.5 Leaky Bucket

Requests enter a **FIFO queue**. The queue drains at a fixed rate. If the queue is full → reject. Guarantees a perfectly smooth **output** rate regardless of bursty input.

![Leaky Bucket](assets/rate-limiter/04-leaky-bucket.svg)

**Key insight**: Token bucket limits the *input* rate (with burst). Leaky bucket limits the *output* rate (no burst).

| | |
|---|---|
| **Smooth output** | Yes, always |
| **Burst** | No |
| **Adds latency** | Yes (queuing delay) |
| **When to use** | Outbound traffic shaping, downstream service protection |

---

### 2.6 Algorithm Selection Guide

![Algorithm Decision Tree](assets/rate-limiter/07-algorithm-decision-tree.svg)

**Quick reference table**:

| Algorithm | Memory | Burst | Accuracy | Redis ops |
|---|---|---|---|---|
| Fixed Window | O(1) | Yes (boundary) | Boundary burst | INCR, EXPIRE |
| Sliding Log | O(reqs) | No | Exact | ZADD, ZREMRANGE, ZCARD |
| Sliding Counter | O(1) | Partial | ~99.997% | GET×2, SET×2 |
| Token Bucket | O(1) | Yes (controlled) | Exact | HMGET, HMSET (Lua) |
| Leaky Bucket | O(queue) | No | Exact | LPUSH, LLEN |

---

## 3. Class Design (LLD)

Strategy pattern: swap algorithms and storage backends independently.

![Class Design — Strategy Pattern](assets/rate-limiter/06-class-design.svg)

### 3.1 Core Interface

```go
// RateLimiter is the single entry point for all rate limiting decisions.
type RateLimiter interface {
    // Allow returns true if the request is within the rate limit for key.
    // key format: "user:<id>", "ip:<addr>", "api:<key>:<endpoint>"
    Allow(ctx context.Context, key string) (bool, error)

    // Status returns the current state without consuming a token.
    Status(ctx context.Context, key string) (RLStatus, error)

    // Reset clears the rate limit state for key (admin use).
    Reset(ctx context.Context, key string) error
}

type RLStatus struct {
    Limit     int
    Remaining int
    ResetAt   time.Time
    RetryAfter time.Duration  // only set when rejected
}
```

### 3.2 Storage Abstraction

```go
// StateStore abstracts Redis vs in-memory, enabling testing without Redis.
type StateStore interface {
    Get(ctx context.Context, key string) ([]byte, error)
    Set(ctx context.Context, key string, val []byte, ttl time.Duration) error
    // Eval runs a Lua script atomically. Critical for correctness.
    Eval(ctx context.Context, script string, keys []string, args ...any) (any, error)
}
```

### 3.3 Token Bucket Implementation

```go
type TokenBucketLimiter struct {
    capacity   int
    refillRate float64 // tokens per second
    store      StateStore
}

func (t *TokenBucketLimiter) Allow(ctx context.Context, key string) (bool, error) {
    now := time.Now().UnixNano()
    result, err := t.store.Eval(ctx, tokenBucketLua,
        []string{"rl:" + key},
        now, t.capacity, t.refillRate/1e9, // convert to tok/ns
    )
    if err != nil {
        return false, err
    }
    return result.(int64) == 1, nil
}
```

### 3.4 Policy Resolver (multi-tier limits)

```go
type Policy struct {
    Limit     int
    Window    time.Duration
    Algorithm AlgorithmType
}

type PolicyResolver interface {
    // Resolve returns the rate limit policy for a given identity + tier.
    // E.g., free tier: 100/min, paid: 1000/min, internal: unlimited
    Resolve(ctx context.Context, userID, tier string) Policy
}
```

### 3.5 HTTP Middleware

```go
func RateLimitMiddleware(limiter RateLimiter, resolver PolicyResolver) func(http.Handler) http.Handler {
    return func(next http.Handler) http.Handler {
        return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
            key := extractKey(r)  // user ID, API key, or IP
            
            status, _ := limiter.Status(r.Context(), key)
            
            // Always set headers so clients can self-throttle
            w.Header().Set("X-RateLimit-Limit",     strconv.Itoa(status.Limit))
            w.Header().Set("X-RateLimit-Remaining", strconv.Itoa(status.Remaining))
            w.Header().Set("X-RateLimit-Reset",     strconv.FormatInt(status.ResetAt.Unix(), 10))

            allowed, err := limiter.Allow(r.Context(), key)
            if err != nil {
                // Fail-open: allow request, log the error
                log.Error("rate limiter error", "err", err)
                next.ServeHTTP(w, r)
                return
            }
            if !allowed {
                w.Header().Set("Retry-After", strconv.Itoa(int(status.RetryAfter.Seconds())))
                http.Error(w, `{"error":"rate limit exceeded"}`, http.StatusTooManyRequests)
                return
            }
            next.ServeHTTP(w, r)
        })
    }
}
```

---

## 4. Distributed Design

![Distributed Architecture](assets/rate-limiter/05-distributed-architecture.svg)

### 4.1 Why Redis + Lua Scripts

The core problem is **read-modify-write atomicity**:

```
Thread A: reads tokens = 1  ← both pass the check
Thread B: reads tokens = 1  ←
Thread A: writes tokens = 0
Thread B: writes tokens = 0  ← both consumed 1 token, but only 1 was available!
```

**Solution**: A Lua script executes atomically on a single Redis thread. No locks needed.

```
Redis guarantees: scripts are atomic — no other command runs between lines.
```

Alternative: Redis transactions (`WATCH` / `MULTI` / `EXEC`) — but Lua is cleaner and faster.

### 4.2 Key Design

```
rl:{user_id}              # per-user limit
rl:{ip_addr}              # per-IP limit (DDoS protection)
rl:{api_key}:{endpoint}   # per-endpoint limit
rl:{tenant}:global        # tenant-wide budget
```

**Sharding**: Redis Cluster hashes keys to slots. All state for a key lives on one shard — atomicity is preserved per key. Cross-key transactions require `{hash tags}` if needed.

### 4.3 Failure Modes

| Scenario | Fail-Open | Fail-Closed |
|---|---|---|
| Redis unreachable | Allow request, log error | Reject with 503 |
| Redis timeout | Fall back to local in-memory limiter | Reject |
| **Use when** | General APIs, UX-sensitive | Auth endpoints, payments |

```go
allowed, err := redisLimiter.Allow(ctx, key)
if err != nil {
    // Fall back to local token bucket (each instance tracks independently)
    allowed, _ = localFallback.Allow(ctx, key)
    metrics.Inc("rate_limiter.fallback")
}
```

**Risk of fail-open fallback**: Each API server enforces independently → effective limit becomes `N × server_count`. Acceptable for non-security-critical APIs; document the trade-off.

### 4.4 Clock Skew

In distributed systems, server clocks can drift. For window-based algorithms:
- Use **wall-clock-aligned windows**: `floor(ts / window) * window` — all nodes agree on boundaries
- NTP synchronization keeps drift < 1ms in practice
- For token bucket, drift means slightly more/fewer tokens refilled — typically negligible

### 4.5 Multi-Region

Two strategies:

**Centralized Redis** (simpler, single source of truth):
- Route all rate limit checks to a primary Redis region
- Add ~5–15ms latency per request for cross-region calls
- Fails if primary region goes down

**Local counters with periodic sync** (complex, eventually consistent):
- Each region tracks a local counter
- Sync periodically via a message bus
- Effective limit: `N/region_count` per region, or gossip-based convergence
- Used by large-scale systems (Envoy's global rate limiting, Lyft's ratelimit service)

---

## 5. HTTP Contract

Every response (allowed or rejected) should include rate limit headers:

```http
# Every response
X-RateLimit-Limit: 100
X-RateLimit-Remaining: 23
X-RateLimit-Reset: 1715000060

# On rejection (HTTP 429)
Retry-After: 12
Content-Type: application/json
{"error": "rate limit exceeded", "retry_after_seconds": 12}

# IETF draft standard (newer, prefer for new APIs)
RateLimit: limit=100, remaining=23, reset=12
RateLimit-Policy: 100;w=60
```

---

## 6. Staff-Level Design Dimensions

These are the questions that separate staff from senior:

### 6.1 Extensibility axes

1. **Algorithm is pluggable** via `RateLimiter` interface
2. **Storage is pluggable** via `StateStore` interface
3. **Policy is dynamic** via `PolicyResolver` (load from DB, feature flags, etc.)
4. **Key extraction is pluggable** (user ID, API key, IP, composite)

### 6.2 Observability

```go
// Every Allow() call should emit:
metrics.Histogram("rl.latency_ms", elapsed)
metrics.Counter("rl.allowed",   labels{key_type, algorithm})
metrics.Counter("rl.rejected",  labels{key_type, algorithm})
metrics.Counter("rl.error",     labels{error_type})
metrics.Counter("rl.fallback",  labels{reason})
```

Trace the rate limiter decision in distributed tracing so you can diagnose false positives.

### 6.3 Correctness invariants

| Invariant | How enforced |
|---|---|
| No TOCTOU race | Lua atomic scripts in Redis |
| No double-counting on retry | Idempotency key in request; skip re-check if same req ID |
| Limit changes take effect quickly | TTL-based state naturally expires; re-read policy on each request |
| Warm-up / cold start | Bucket starts full; or ramp up over first N seconds |

### 6.4 Common pitfalls

| Pitfall | Fix |
|---|---|
| Rate limiting authenticated + unauthenticated users with same IP key | Separate key spaces: `authed:{user_id}` vs `unauthed:{ip}` |
| Reverse proxy adds `X-Forwarded-For` — multiple IPs in header | Extract rightmost untrusted IP, or use `X-Real-IP` |
| Forgetting to set `Retry-After` | Always set it on 429 so clients can back off |
| Using `SET … EX` instead of Lua for token bucket | Race condition — HMGET then HMSET is not atomic |
| Fixed window on a global clock, not per-user | Users can burst at boundary collectively |
| Storing sliding log without TTL on sorted set | Memory leak — sorted set grows unbounded |

---

## 7. Interview Framework (Staff Level)

Work through this order in the interview:

### Step 1: Clarify requirements (3 min)
```
- What are we rate limiting? (API endpoint, user, IP, tenant?)
- What's the limit? (requests per second? per minute? per day?)
- Should bursts be allowed?
- Single node or distributed?
- What happens on Redis failure? (fail-open or fail-closed?)
- Do different users/tiers have different limits?
```

### Step 2: Pick and justify algorithm (2 min)
```
"For a general-purpose public API I'd default to token bucket:
 it allows controlled bursts matching real traffic patterns,
 uses O(1) state, and is production-proven at Amazon and Stripe.
 If we need strict no-burst enforcement (e.g., financial SLA),
 I'd use sliding window counter instead."
```

### Step 3: Data model + Redis ops (5 min)
- Show the key schema
- Show the Lua script (or explain why Lua is needed)
- Explain the TTL strategy

### Step 4: Class design (5 min)
- Draw the interface + implementations
- Show strategy pattern for algorithm + storage

### Step 5: Failure modes (3 min)
- Fail-open vs fail-closed decision
- Local fallback design
- Observability

### Step 6: Scalability (3 min)
- Redis Cluster for horizontal scale
- Multi-region trade-offs
- Clock skew handling

---

## 8. Practice Problems

### Problem 1 — Design `RateLimiter` class (LLD)
Design an extensible `RateLimiter` class supporting token bucket and sliding window, backed by Redis, with middleware integration. Must be thread-safe and testable without Redis.

**Expected output**: Interface + two implementations + StateStore + middleware code.

### Problem 2 — Distributed correctness
*"Two API server instances share one Redis. A user sends 2 simultaneous requests that would both just fit under the limit. How do you guarantee exactly one passes?"*

**Answer**: Lua atomic script. Both requests hash to same Redis shard. Script runs sequentially on Redis's single thread — one wins, one loses.

### Problem 3 — Tenant-aware rate limiting
Design a multi-tenant SaaS where:
- Free tier: 100 req/min
- Pro tier: 1000 req/min
- Enterprise: custom limit from DB
- All tiers: global burst not to exceed 10× their limit

**Answer**: PolicyResolver reads tier config (cache with 30s TTL). Key = `{tenant}:{endpoint}`. Token bucket capacity = 10× limit, refill rate = limit/60.

### Problem 4 — Fail-safe under Redis outage
*"Redis goes down for 30 seconds. How does your rate limiter behave?"*

**Answer**: Each API server falls back to an in-memory token bucket with `capacity / server_count` tokens. Logs every fallback. On Redis recovery, resets the in-memory state and continues from Redis. Accept that during outage, effective limit is approximate.

### Problem 5 — Rate limiting across microservices
*"Service A calls Service B calls Service C. Each has its own rate limiter. A burst at the client causes cascading 429s. How do you fix this?"*

**Answer**: 
1. Use a **centralized rate limiter sidecar** (like Envoy + Lyft ratelimit) so one decision is made per request, not one per hop
2. Implement **exponential backoff with jitter** in all service clients
3. Consider **bulkhead** limits per caller identity, not just global limits

---

## 9. Quick Reference Card

```
┌─────────────────────────────────────────────────────────────┐
│  RATE LIMITER CHEAT SHEET                                   │
├─────────────────────────────────────────────────────────────┤
│  Default pick    → Token Bucket (burst allowed, O(1))       │
│  No burst needed → Sliding Window Counter (O(1), accurate)  │
│  Exact accuracy  → Sliding Window Log (O(reqs), costly)     │
│  Smooth output   → Leaky Bucket (no burst, add latency)     │
├─────────────────────────────────────────────────────────────┤
│  Atomicity       → Lua script in Redis (never INCR+EXPIRE   │
│                    separately for non-fixed-window)         │
│  Race condition  → read-modify-write must be atomic         │
│  Fail-open       → allow + log (general APIs)               │
│  Fail-closed     → reject 503 (auth, payments)              │
├─────────────────────────────────────────────────────────────┤
│  Key format      → rl:{type}:{id}[:{endpoint}]             │
│  HTTP 429        → always include Retry-After header        │
│  Headers         → X-RateLimit-{Limit,Remaining,Reset}     │
│  Multi-region    → centralized Redis OR eventual consistency│
└─────────────────────────────────────────────────────────────┘
```
