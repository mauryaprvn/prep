# Distributed Rate Limiter

## Interview Positioning

The staff-level answer is not "use Redis and token bucket." That is the starting point.

The stronger answer is:

> Place the limiter at the gateway or service-mesh edge, evaluate layered policies from request descriptors, use local token buckets for cheap burst absorption, use a shared global rate limit service for coordinated enforcement, and make the consistency, failure-mode, hot-key, rollout, and multi-region tradeoffs explicit.

Keep this HLD focused on architecture. Save class design, interfaces, and algorithm code for the LLD note: `../lld/rate-limiter-lld.md`.

## Requirements

### Functional

- Identify the subject being limited: user ID, API key, tenant ID, IP address, device ID, service identity, endpoint, route, or combinations of those.
- Support configurable policies such as:
  - `100 requests/minute per user`
  - `20 requests/second per IP for /login`
  - `1000 weighted points/minute per tenant`
  - `200 concurrent requests per API key`
  - `50,000 requests/second global capacity for an expensive backend`
- Decide per request: allow, reject, shadow-reject, challenge, or optionally throttle/delay.
- Return useful response metadata: `429 Too Many Requests`, `Retry-After`, rate limit reason, limit, remaining budget, and reset time when safe to expose.
- Support rule updates without redeploying application services.

### Non-Functional

- Low latency: target single-digit milliseconds added at p99 for the common path.
- High availability: the limiter should protect the system without becoming the system's easiest outage trigger.
- Scalable writes: every admitted or rejected request may update limiter state.
- Bounded memory: idle clients and expired windows must age out.
- Reasonable correctness: strong per-key atomicity in one shard; deliberate, documented approximation across regions or local caches.
- Operability: shadow mode, canaries, audit logs, per-rule metrics, and safe rollback.

### Explicit Non-Goals

- Long-term analytics over historical traffic.
- Billing-grade exactness across all regions unless the interviewer asks for contractual quota enforcement.
- Client-side rate limiting as the primary defense. Clients may cooperate, but servers must enforce.

## Clarifying Questions

Ask these quickly, then choose assumptions.

| Question | Why it matters |
| --- | --- |
| Are clients authenticated? | Determines whether user/API-key limits are possible at the edge. |
| Is the primary goal abuse prevention, fairness, cost control, or backend protection? | Changes fail-open vs fail-closed behavior and algorithm choice. |
| Do we reject, delay, challenge, or queue excess requests? | Public APIs usually reject; internal job systems may queue. |
| Is exact global enforcement required? | Exact cross-region limits cost latency and availability. |
| How many rules apply per request? | One request may touch per-user, per-IP, endpoint, tenant, and global limits. |
| What is the scale? | 1M RPS with 3 rule checks is a very different write load than 10K RPS. |

Authentication matters because the limiter can only enforce limits on identities it can trust at the point where the check runs. If the gateway has already validated an API key, JWT, session, or service identity, it can build strong descriptors such as `user:123`, `tenant:acme`, or `api_key:k_abc` and enforce fair per-user or per-tenant limits before traffic reaches application services.

If the request is still anonymous at the edge, the limiter mostly has weaker descriptors such as IP address, anonymous cookie, route, or global traffic. Those are useful for login/signup abuse and broad overload protection, but they are less fair and easier to bypass. Many real users may share one NAT IP, while attackers may rotate IPs.

Example:

```text
Authenticated request:
  user:123 -> 100 requests/minute
  tenant:acme -> 10,000 requests/minute
  api_key:k_abc -> 500 requests/minute

Anonymous request:
  ip:203.0.113.7 -> 60 requests/minute
  route:/login + ip:203.0.113.7 -> 10 attempts/minute
  global:/signup -> 5,000 requests/minute
```

## Staff-Level Assumptions

- Public HTTP API with authenticated users and API keys.
- 1M peak RPS globally, 100M daily active users.
- Most requests need 2 to 5 policy checks.
- Rate limit check p99 budget is under 10 ms.
- Slight over-admission is acceptable during failures, but sustained overload is not.
- Multi-region deployment is required.

## Sizing

Everything derives from the assumptions above: 1M peak RPS, ~3 descriptors per request, 10 ms p99 budget.

```text
State ops:  1 M RPS × 3 descriptors = 3 M read-modify-writes/s
            one Redis node sustains ~100 K–1 M ops/s ⇒ 5–30 node cluster on ops alone
            ⇒ batching descriptors into ONE pipelined/Lua call per request is
              not an optimization — it is the design

Latency:    same-region RTT ≈ 1 ms; budget 10 ms p99
            ⇒ at most one or two sequential network hops on the check path
            gateway → rate limit service → Redis already spends the budget;
            anything more (per-descriptor round trips, cross-region checks)
            must be async, batched, or local

Memory:     ~100 B per descriptor (counter/bucket fields + key)
            ~10 M concurrently active users × 3 keys × 100 B ≈ 3 GB total
            ⇒ state is tiny and TTLs keep it bounded
```

The conclusion that shapes everything after: the limiter is an **ops-rate and latency problem, never a storage problem** — shard by descriptor, keep values small, make every touch atomic and batched.

## Progressive Walkthrough — From 1 Server to 1M RPS

> The rest of this HLD presents the finished design. To build intuition, we first grow that design step by step using one running example. Each phase introduces one new constraint, shows what breaks in the previous solution, then evolves the architecture. Skim this section linearly; the deep dives later will then read as elaborations rather than new ideas.

**Running example: Pixie**, a photo-sharing API with two endpoints — `POST /photos` (upload) and `GET /search` (text search). Each phase grows Pixie's traffic and constraints; we let the design react.

```mermaid
flowchart LR
    P1[Phase 1<br/>1K users<br/>50 RPS<br/>1 server]
    P2[Phase 2<br/>100K users<br/>10K RPS<br/>N servers, 1 region]
    P3[Phase 3<br/>10M users<br/>200K RPS<br/>multi-region]
    P4[Phase 4<br/>100M DAU<br/>1M RPS<br/>production-grade]
    P1 --> P2 --> P3 --> P4
```

The cumulative timeline at a glance:

| Phase | Scale | New constraint | Solution added | What breaks if you stop here |
| --- | --- | --- | --- | --- |
| 1 | 1K users, 50 RPS, 1 box | Need any limit at all | In-process token bucket | Cannot scale past one server |
| 2 | 100K users, 10K RPS, N boxes, 1 region | Per-replica buckets over-admit by N× | Shared Redis state + atomic Lua | Single-region availability; one hot shard kills you |
| 3 | 10M users, 200K RPS, 3 regions | Cross-region latency + partitions | Regional limits + quota leasing for global rules | Strict global quotas drift; hot keys still possible |
| 4 | 100M DAU, 1M RPS, paid tiers | Hot keys, noisy tenants, rule changes, partial failure | Local prefilters, dedicated shards, shadow rollouts, fail-open vs fail-closed per rule | Nothing critical — this is the staff answer |

### Phase 1 — One Server, One Bucket (1K users, 50 RPS)

**What we want.** Pixie launches with one EC2 box. Product says "no user should be able to upload more than 10 photos per minute." That is one rule, one identity dimension (`user_id`), one box.

**Simplest correct solution.** A token bucket *inside the process*. Each user gets a bucket of capacity 10 that refills at 10 tokens/minute. Every upload tries to take one token; if zero tokens, return `429`.

```mermaid
flowchart LR
    C[Client] --> S[Pixie API server]
    S --> M[(In-memory map<br/>user_id -> bucket)]
    S --> DB[(Postgres)]
```

Why a token bucket here? Two reasons. (1) `O(1)` memory per user and `O(1)` time per request. (2) It naturally allows a *small* burst (the full bucket) while still capping the long-term rate. A fixed-window counter would also work but lets users double-burst across the minute boundary.

```text
on request(user_id):
  bucket = state[user_id] or new Bucket(cap=10, refill=10/min)
  bucket.refill(now)         # add tokens proportional to elapsed time
  if bucket.tokens >= 1:
    bucket.tokens -= 1
    return ALLOW
  return DENY
```

**What this teaches.** The *algorithm* (token bucket) is decoupled from the *identity* (`user_id`). That separation survives every later phase even as everything around it changes.

**Why we move on.** Pixie hits the front page of a tech newsletter. Traffic jumps to 10K RPS. One box cannot serve that. We add replicas — and immediately a new problem appears.

### Phase 2 — Many Replicas, One Region (100K users, 10K RPS)

**What breaks.** With 5 API replicas each holding their own in-memory map, a single user can upload `10 photos × 5 replicas = 50 photos/minute` before any single replica's bucket runs dry. The limit advertised to product (`10/min`) is silently 5× more permissive. This is the **per-replica over-admission** problem, and it's the single most common rookie mistake in this design.

```mermaid
flowchart LR
    C[Clients] --> LB[Load Balancer]
    LB --> S1[Server 1<br/>own bucket: 10 tokens]
    LB --> S2[Server 2<br/>own bucket: 10 tokens]
    LB --> S3[Server 3<br/>own bucket: 10 tokens]
    S1 -.over-admits.-> X[(Effective limit ≈ N × intended)]
    S2 -.-> X
    S3 -.-> X
```

**Solution: shared state in Redis with atomic Lua.** Move the bucket out of each replica's memory into a Redis Cluster. Every replica reads/writes the *same* bucket for `user:42`. The catch: a naïve `GET tokens; if > 0 then DECR` is two round-trips with a race window. Two replicas can both read `tokens=1`, both decrement, both allow — same bug, different layer. The fix is a Redis Lua script that performs *refill + check + decrement* as one server-side operation.

```mermaid
flowchart LR
    C[Clients] --> LB[Load Balancer]
    LB --> S1[API replica 1]
    LB --> S2[API replica 2]
    LB --> S3[API replica 3]
    S1 -- EVAL Lua --> R[(Redis Cluster<br/>key = rl:r_upload:user:42)]
    S2 -- EVAL Lua --> R
    S3 -- EVAL Lua --> R
```

The Lua script (conceptually):

```text
-- KEYS[1] = bucket key,  ARGV = capacity, refill_per_sec, now_ms, cost
local tokens, last = redis.call('HMGET', KEYS[1], 'tokens', 'last_ms')
tokens = (tokens or capacity)
last   = (last or now_ms)
tokens = min(capacity, tokens + (now_ms - last) * refill_per_sec / 1000)
if tokens >= cost then
  tokens = tokens - cost
  redis.call('HMSET',  KEYS[1], 'tokens', tokens, 'last_ms', now_ms)
  redis.call('PEXPIRE', KEYS[1], idle_ttl_ms)
  return {1, tokens}
end
return {0, tokens}
```

Three properties this gets you for free, all of which matter later:

1. **Atomicity per key.** All Redis commands inside `EVAL` execute without interleaving.
2. **TTL.** Idle users' buckets are reclaimed automatically — memory does not grow with lifetime cumulative users.
3. **Server-side time.** `now_ms` can be the Redis server's clock for the script, avoiding skew across many API replicas. (We revisit this in *Failure Modes*.)

**Why we move on.** Pixie launches in Europe and Asia. Round-tripping every check to a US-east Redis adds 100+ ms to every request — and a single transatlantic partition would now take down upload globally. We have to think regionally.

### Phase 3 — Multi-Region (10M users, 200K RPS, 3 regions)

**What breaks.** A single Redis Cluster in `us-east-1` is the limiter's availability ceiling. Cross-region latency violates our 10 ms p99 budget. Worse, during a partition, all of Europe sees `ERROR` from the limiter — and we have to choose between fail-open (accept overload) or fail-closed (cause an outage).

**Two new ideas enter at this phase:**

- **Regional limits for non-strict rules.** Run one Redis Cluster per region. A `user:42 → 10 uploads/min` rule becomes "10/min *per region the user happens to hit*." For a user pinned to one home region by sticky routing, this is functionally exact. For roaming users, you risk `10 × R` admission worst case — usually fine for abuse protection, not fine for paid quotas.
- **Quota leasing for strict global rules.** A global allocator pre-grants each region a time-bounded slice of the global budget (e.g., "Europe: 1,500 tokens for the next 5 seconds"). Each region spends its lease locally without crossing oceans. Leases are renewed before they run out.

```mermaid
flowchart TB
    subgraph us[us-east-1]
        GWUS[Gateway US] --> RUS[(Redis US)]
    end
    subgraph eu[eu-west-1]
        GWEU[Gateway EU] --> REU[(Redis EU)]
    end
    subgraph ap[ap-south-1]
        GWAP[Gateway AP] --> RAP[(Redis AP)]
    end
    GA[Global Allocator<br/>quota leases]
    GA -. lease 1.5k/5s .-> GWUS
    GA -. lease 1.5k/5s .-> GWEU
    GA -. lease 1.5k/5s .-> GWAP
```

The map of consistency choices reduces to:

| Rule type | Phase-3 choice | Why |
| --- | --- | --- |
| Abuse protection (per-IP, per-user general) | Independent regional limits | Bounded overshoot is acceptable; latency and availability win |
| Paid tier quota (`tenant:acme → 1M req/day`) | Quota leasing | Bounded by outstanding lease, not unbounded; tolerates allocator hiccups |
| Billing-grade contractual quota | Single authoritative region, home-route the tenant | Strong correctness, accept the latency tax |

This is the first phase where the design stops being one architecture and starts being a *policy per rule*. Notice how the algorithm choice (token bucket) didn't change — only the placement of the shared state.

**Why we move on.** Pixie now hosts brands like a national news outlet. Their `tenant:acme:/search` traffic hits a single Redis key thousands of times per second — a **hot key**. Meanwhile, support is asking to ship new rules without a deploy, and a botnet just discovered the signup endpoint.

### Phase 4 — Production-Grade (1M RPS, 100M DAU)

The earlier phases assumed every rule and every key was equal. Production traffic is power-law distributed — a few keys dominate, a few rules misbehave, and one bad rollout can take down the API. Phase 4 is the set of refinements that turn the Phase-3 design into something operable.

```mermaid
flowchart LR
    C[Clients] --> CDN[CDN / WAF<br/>IP & geo abuse]
    CDN --> GW[Gateway / Envoy<br/>local token buckets<br/>compiled rule cache]
    GW -- common path --> RLS[Rate Limit Service]
    RLS --> R[(Redis Cluster<br/>shard-isolated hot keys)]
    GW -. fail-open .-> Local[In-process emergency limiter]
    Config[Versioned Rule Config] --> GW
    Config --> RLS
    GW --> Metrics[Metrics / Audit / Shadow logs]
    GW --> App[Application services]
```

The five refinements layered on top of Phase 3:

1. **Local prefilter + global enforcement (two-stage).** Gateways run an *approximate* in-process bucket sized to a small fraction of the global limit. It cheaply absorbs obvious spikes; only requests that pass the local check hit Redis. This protects the rate limit service itself from becoming the next hot path.
2. **Hot-key isolation.** Move predictably-hot descriptors (e.g., `global:/search`, `tenant:acme:*`) onto dedicated Redis shards via hash tags or routing. Optionally split a single hot key into `N` subkeys, accepting bounded approximation in exchange for write scale.
3. **Shadow mode + staged enforcement.** A new rule first runs in shadow (evaluate, log, never block). Then it enforces for 1% → 10% → 50% → 100% of traffic, ramped per-tenant or per-region. Every step is reversible by config version, no redeploy needed.
4. **Fail-open vs fail-closed *per rule*.** Public read endpoints fail open behind a conservative local limiter (preserve availability). `POST /login`, `POST /signup`, `POST /payment` fail closed (a brief outage is better than letting an attacker through). This is a per-rule property, not a global one.
5. **Multi-dimensional descriptors and weighted cost.** A GraphQL query may cost 100 points; a `GET /profile` costs 1. Counting expressions and mitigation expressions can differ — count failed `/login` attempts, block the offending identity on *all* auth routes.

**Mental check.** If you remove any one of these five, can you describe the specific failure that follows? If yes, you understand why they're in the design. If no, re-read the corresponding deep dive below.

> Phase 4 is also where the architecture diagram from *Recommended Architecture* (next section) becomes the right picture. Read it now with the four-phase journey in mind, and every box on it will map back to a problem we just solved.

## Core Entities

| Entity | Meaning |
| --- | --- |
| Request context | Method, route, headers, IP, auth claims, API key, tenant, region, timestamp, cost. |
| Descriptor | A normalized tuple used as a limit key, such as `tenant=acme, route=/search`. |
| Rule | Policy with match conditions, algorithm, limit, window/refill, action, and failure behavior. |
| Decision | `ALLOW`, `DENY`, `SHADOW_DENY`, `ERROR`, plus remaining budget and reset/retry metadata. |
| Limit state | Per descriptor state: counters, token bucket fields, inflight leases, or sliding-window buckets. |

## High-Level API

The gateway or application asks:

```text
CheckRateLimit(request_context) -> Decision
```

The internal request to the rate limit service can be descriptor-based:

```text
Check(domain, descriptors[], hits_addend, timestamp) -> {
  overall_code: OK | OVER_LIMIT | ERROR,
  per_descriptor_status[],
  limit_headers,
  reason
}
```

The important HLD point: the caller sends normalized descriptors, not arbitrary business logic. Rule matching should be deterministic, fast, and cacheable.

## Placement Options

| Placement | Strengths | Weaknesses | Interview read |
| --- | --- | --- | --- |
| In-process library | Lowest latency, simple for one service | Per-instance state causes global over-admission; every service reimplements policy | Good local guard, not enough for distributed enforcement |
| Dedicated rate limit service from apps | Rich application context, precise global state | Adds network hop after traffic already reached app tier; service dependency on every request | Good when business context is essential |
| API gateway/load balancer/service mesh | Blocks bad traffic before app tier, centralized policy, natural HTTP 429 handling | Limited to request-visible context unless auth claims are available | Default HLD choice for public APIs |
| CDN/WAF edge | Stops abuse close to clients, protects origin | Less business context, privacy and identity challenges | Great first layer for IP/session/API-key abuse |

## Recommended Architecture

This is the Phase-4 picture from the walkthrough above, drawn formally. Read each layer as the answer to the failure that motivated it: local limiter (Phase 2 over-admission absorbed cheaply), rate limit service + Redis (Phase 2 shared state), config cache (Phase 4 staged rollout), CDN/WAF (Phase 4 anonymous abuse), metrics/audit (Phase 4 observability).

Use a layered gateway design.

```mermaid
flowchart LR
    Client[Client] --> CDN[CDN / WAF edge]
    CDN --> GW[API Gateway / Envoy Fleet]
    GW --> Local[Local limiter<br/>cheap token buckets]
    GW --> RLS[Global Rate Limit Service]
    RLS --> Redis[(Redis Cluster / KeyDB / Aerospike)]
    RLS --> ConfigCache[Rule Cache]
    Config[Policy Config Store] --> ConfigCache
    Config --> GW
    RLS --> Metrics[Metrics / Logs / Audit]
    GW --> App[Application Services]
```

The diagram below is a static rendering for PDF export. It annotates each layer with concrete implementation details: Redis Cluster slot routing, Lua script atomicity, in-process fallback on Redis failure, and the full set of rate-limit response headers.

![Distributed Rate Limiter Architecture](assets/distributed-rate-limiter-hld/05-distributed-architecture.svg)

Two points worth noting in the diagram that are easy to miss in the flowchart above:

- The dashed arrows from API servers to Redis are labelled "Lua script (atomic)" — every state mutation is a single `EVAL` call, not a read followed by a write. This is where correctness is enforced, not in the gateway logic.
- The fallback box at the bottom shows the fail-open path. When Redis is unreachable, each API server runs an independent in-process token bucket. The effective limit becomes approximately `limit × server_count` during the outage window. This is acceptable for general APIs; auth and payment endpoints should fail closed instead.

### Request Flow

1. Gateway authenticates or validates enough identity to extract trusted descriptors.
2. Gateway normalizes request into descriptors:
   - `user:{id}`
   - `api_key:{key_id}`
   - `tenant:{tenant_id}:route:{route_template}`
   - `ip:{trusted_client_ip}:route:/login`
   - `global:route:/search`

The descriptor is used to decide which bucket or counter this request should update. A rule says what limit exists, such as `100 requests/minute per user for GET /v1/search`. The descriptor says which specific subject the current request belongs to, such as `user:42:route:GET_/v1/search`.

```text
rule_id + descriptor -> shared state key -> bucket/counter
```

So if `user 42` calls `GET /v1/search`, the request charges user 42's search bucket. It does not charge user 99's bucket, the tenant bucket, or the global route bucket unless separate rules also ask for those descriptors.

In one line:

> A descriptor turns request attributes like user, tenant, IP, route, or API key into a stable identity for the rate-limit bucket.

3. Gateway evaluates local rules first. These reject obvious spikes without a network call.
4. Gateway sends applicable global descriptors to the rate limit service.
5. Rate limit service executes atomic checks against the state store.
6. Gateway allows the request only if every enforced descriptor passes.
7. On deny, gateway returns `429` with `Retry-After` and safe rate-limit headers.

## Algorithm Choices

We picked token bucket as the default back in Phase 1 because Pixie wanted "10 uploads/min with small bursts allowed." That was the right call for one rule. Real systems run mixed workloads — login security (sliding log), search bursts (token bucket), upload concurrency (semaphore) — and the table below is the menu you pick from per rule.

| Algorithm | Memory | Accuracy | Burst behavior | Best use |
| --- | ---: | --- | --- | --- |
| Fixed window counter | O(1) per key | Poor at boundaries | Can allow double bursts across window edge | Simple daily/monthly quotas, coarse limits |
| Sliding window log | O(requests per window) | Exact | No boundary burst | Low-rate security-sensitive limits |
| Sliding window counter | O(1) or O(k) buckets | Approximate | Smoother than fixed window | Per-minute/hour API limits |
| Token bucket | O(1) per key | Good average-rate control | Explicit burst capacity | General API rate limiting |
| Leaky bucket | O(1) plus queue if delaying | Smooth output rate | Smooths or delays bursts | Traffic shaping, upstream smoothing |
| Concurrency limiter | O(active requests) | Exact if acquire/release works | Limits in-flight work, not request rate | Expensive or long-lived operations |

Recommended default:

- Token bucket for most request-rate limits because it allows short bursts while enforcing long-term average rate.
- Sliding window counter when the product wants "N requests in the last minute" semantics.
- Sliding log for low-cardinality, security-sensitive exact windows such as OTP attempts.
- Concurrency limiter for expensive endpoints, long-running work, object locks, or downstream pool protection.

The decision tree below formalizes the selection logic. Use it in interviews when justifying algorithm choice before moving on to architecture.

![Algorithm Selection — Decision Tree](assets/distributed-rate-limiter-hld/07-algorithm-decision-tree.svg)

The tree surfaces the three questions that actually matter in selection order: whether the output rate must be smooth (leaky bucket), whether controlled bursts are acceptable (token bucket), and whether memory per key is constrained at high user cardinality (sliding counter versus sliding log). Fixed window is deliberately absent from the recommended path — it exists as a fallback only when implementation simplicity is the overriding constraint and boundary bursts are documented as acceptable.

## Policy Composition

Phase 1's Pixie had one rule. By Phase 4, a single `GET /search` from a logged-in user on a paying tenant traverses five rules in parallel — global capacity, tenant quota, per-key budget, per-user fairness, per-IP abuse. Policy composition is how the design absorbs that without becoming a tangled `if/else`.

Real systems layer limits. A single request may need all of these:

```text
global:/api/search                      50,000 rps
tenant:acme:/api/search                 2,000 rps
api_key:k_123:/api/search               500 rpm
user:u_456:/api/search                  100 rpm
ip:203.0.113.7:/api/search              60 rpm
```

Decision rule:

> A request is allowed only if every enforced rule allows it. The response reason should identify the most specific or most actionable violated rule.

Staff-level nuance:

- Avoid checking every possible rule. Compile policies into route-level match plans and cache them in the gateway.
- Support weighted cost. A `GET /profile` may cost 1 point while a complex search or GraphQL query costs 10 or 100 points.
- Separate "counting expression" from "mitigation expression." For example, count failed `/login` attempts and block the same identity across all auth routes.

## Shared State Design

Use a low-latency distributed state store such as Redis Cluster for hot request-path state.

The "shared state" is the small piece of mutable limiter data that all gateway replicas must agree on. For example, if the limit is `100 requests/minute for user 42`, every gateway must charge the same bucket for `user 42`; otherwise each gateway would accidentally give that user its own independent quota.

The key is the address of that bucket in Redis.

```text
Redis key -> limiter state for one rule applied to one descriptor
```

Terms:

| Term | Meaning | Example |
| --- | --- | --- |
| Rule ID | Stable ID of the policy being enforced. | `r_user_search_100rpm` |
| Descriptor | The identity/dimension tuple produced from the request. | `user:42:route:GET_/v1/search` |
| Descriptor hash | Short hash of the descriptor to keep keys bounded and avoid raw PII in Redis keys. | `a18f09c2` |
| Key shape | Naming convention for storing limiter state. | `rl:v1:r_user_search_100rpm:a18f09c2` |

End-to-end example:

```text
Request:
  user = 42
  method = GET
  route template = /v1/search

Matching rule:
  id = r_user_search_100rpm
  limit = 100 requests/minute
  descriptor spec = user + route

Descriptor:
  user:42:route:GET_/v1/search

Redis key:
  rl:v1:r_user_search_100rpm:hash(user:42:route:GET_/v1/search)

Stored token-bucket state at that key:
  tokens = 73
  last_refill_ms = 1710000000000
```

The descriptor is the logical rate-limit subject. The Redis key is the physical storage address. The rule ID must be part of the key because the same descriptor may have multiple independent policies.

Example key shapes:

```text
rl:v1:{rule_id}:{descriptor_hash}
rl:v1:{region}:{rule_id}:{descriptor_hash}
rl:v1:{tenant_id}:{rule_id}:{descriptor_hash}
```

The first shape is enough for many systems. The region or tenant prefix is added when it helps with sharding, operational debugging, or isolating noisy tenants.

State examples:

```text
token bucket: tokens, last_refill_ms
fixed window: counter, window_start_ms
sliding counter: current_count, previous_count, current_window_start_ms
concurrency: active_count, lease_set
```

Key rules:

- Use TTLs so inactive keys disappear.
- Use atomic operations for read-modify-write. Redis Lua or equivalent server-side operations prevent double spending tokens.
- Use hash tags or explicit key placement when a script must touch multiple keys in the same Redis Cluster slot.
- Keep request-path writes small and predictable.
- Keep the HLD concept mapped to LLD: `Rule.ID` + `DescriptorBuilder.Build(rule, request)` + optional hash = store key passed to the algorithm.

Redis is the shared coordination point for "how many tokens/counter units are left for this rule and descriptor right now." The rate limit service remains responsible for policy matching, descriptor construction, timeouts, fallbacks, metrics, and safe rollout. For Redis as a distributed system, including persistence, replication, cluster sharding, hot keys, and operational failure modes, use the companion note: [redis-distributed-systems-hld.md](../04-storage/05-redis-as-a-distributed-system.md).

## Scaling Writes

Back-of-envelope:

```text
1M incoming RPS
3 global descriptors/request
= 3M rate-limit state operations/sec before retries and replication
```

Mitigations:

- Evaluate local limits before global checks.
- Compile rule match plans so each request checks only applicable descriptors.
- Batch multiple descriptors into one rate limit service RPC.
- Pipeline or script multiple same-slot updates.
- Use local quota leases for high-volume, low-risk limits.
- Isolate noisy tenants and global hot keys onto dedicated shards.
- Use approximate local prefilters before expensive exact checks.

## Hot Keys

This is the Phase-3-to-Phase-4 transition made concrete. Pixie's `tenant:acme:/search` collapsed onto one shard the moment a national newsroom joined — same descriptor, every gateway in every region targeting the same Redis key. Consistent-hash sharding spreads *different* keys; it does nothing for *one* key.

Hot keys appear for global limits, celebrity tenants, NATed IPs, shared API keys, and popular endpoints.

Redis Cluster spreads many independent descriptor keys well, but one global descriptor still maps to one shard. For example, per-user search keys distribute across the cluster, while `global:GET_/v1/search` can become one overloaded key.

| Option | Tradeoff |
| --- | --- |
| Dedicated shard for the hot key | Preserves correctness but needs operational routing. |
| Local prefilter plus global check | Reduces load, may over-reject during bursts. |
| Quota leasing to gateways | Reduces central writes, allows bounded overshoot until leases expire. |
| Split key into N subkeys | Scales writes but exact global correctness becomes approximate unless a second aggregation step exists. |
| Customer-specific partitioning | Good for large tenants; increases config complexity. |

Staff answer:

> I would not split an exact contractual global limit unless I am willing to accept bounded approximation. For normal abuse protection, bounded approximation is often fine. For paid quotas, I would use leases or a single authoritative shard.

For the deeper Redis-specific explanation of hot keys, read [redis-distributed-systems-hld.md](../04-storage/05-redis-as-a-distributed-system.md).

## Consistency Model

The consistency story is the same story we already built across Phase 1 → 3, restated formally. Phase 2's Lua script gives strong *per-key* consistency in one region. Phase 3's regional limits trade global exactness for availability. Phase 3's quota leases bound the overshoot so that "approximate" stays a number the business can sign off on, not a hand-wave.

### Single Region

- Per-key state is strongly consistent if all updates for that key go through one shard and one atomic script.
- Across multiple independent rules, decision is effectively a small distributed transaction unless all keys are co-located. Most systems accept minor mismatch: one descriptor may be charged even if another later denies.

### Multi-Region

| Design | Latency | Availability | Correctness | Use when |
| --- | --- | --- | --- | --- |
| One global authority | High for distant regions | Lower during network partitions | Strongest | Billing-grade or strict partner quota |
| Independent regional limits | Low | High | Can overshoot by number of regions | Abuse protection and backend shielding |
| User/tenant home region | Low for pinned traffic | Medium | Strong per home partition | Tenant-local APIs |
| Quota leasing | Low common path | High with bounded stale leases | Bounded overshoot | Staff-level default for global scale |

Quota leasing pattern:

1. Global allocator grants each gateway or region a small time-bound budget.
2. Local gateway spends budget without central write per request.
3. Gateway reports usage and renews before budget is exhausted.
4. On allocator failure, gateway uses remaining lease, then falls back to emergency policy.

This reduces global write load while bounding over-admission to outstanding lease size.

## Failure Modes

| Failure | Risk | Mitigation |
| --- | --- | --- |
| Redis unavailable | Fail-open overload or fail-closed outage | Per-rule failure policy; local emergency limiter; short timeouts |
| Rate limit service overloaded | Adds latency to every request | Local first-stage limits, autoscaling, shedding, circuit breaker |
| Config store unavailable | Stale or missing rules | Versioned local rule cache, last-known-good config |
| Bad rule rollout | Blocks legitimate traffic | Shadow mode, canary by tenant/route, staged enforcement percent |
| Clock skew | Wrong refills/windows | Use monotonic time in one process; prefer server-side store time for distributed scripts |
| Retry storm from 429s | More load after rejection | `Retry-After`, exponential backoff guidance, jitter |
| High-cardinality attack | Memory explosion | Descriptor validation, key cardinality caps, TTLs, default deny/challenge for suspicious dimensions |
| Identity spoofing | Wrong subject limited | Trust only authenticated claims and trusted proxy headers |

Fail-open vs fail-closed:

- Public read APIs: often fail open with a conservative local limiter to preserve availability.
- Login, signup, payment, OTP, and write-heavy expensive endpoints: often fail closed or challenge when limiter state is unavailable.
- Internal dependencies with strict partner limits: fail closed if exceeding the limit has contractual or outage impact.

## Security And Identity

Do not blindly use `X-Forwarded-For`. Only trust headers inserted by known proxies. Prefer stable authenticated identities when possible:

- API key ID, not raw secret.
- User ID from verified JWT/session.
- Tenant/account ID from auth context.
- Service identity from mTLS/SPIFFE for internal traffic.
- IP only as an anonymous or secondary signal.

Identity quality decides the rate-limit key. Strong authenticated identity enables fair limits; weak anonymous identity is mostly an abuse-control signal. NAT and mobile networks make IP-only limiting noisy. Distributed attacks can also rotate IPs. Staff-level designs support multiple counting dimensions and weighted rules rather than a single IP counter.

## Observability

Metrics:

- `rate_limit.checks_total{rule, route, decision}`
- `rate_limit.allowed_total`
- `rate_limit.denied_total`
- `rate_limit.shadow_denied_total`
- `rate_limit.errors_total`
- `rate_limit.latency_ms`
- `rate_limit.redis_latency_ms`
- `rate_limit.local_rejections_total`
- `rate_limit.top_keys` sampled, privacy-safe
- `rate_limit.config_version`

Logs and traces:

- Sample decisions with rule ID, descriptor type, action, remaining, reset, and config version.
- Avoid logging raw API keys, tokens, or high-cardinality PII.
- Attach denial reason to gateway access logs.

Operational controls:

- Shadow mode: evaluate and log without blocking.
- Enforcement percentage: apply to 1%, 10%, 50%, 100%.
- Per-tenant overrides and emergency allowlist/blocklist.
- Rule simulator using recent traffic distribution.
- Audit trail for every policy change.

## Response Semantics

Common response:

```http
HTTP/1.1 429 Too Many Requests
Retry-After: 17
X-RateLimit-Limit: 100
X-RateLimit-Remaining: 0
X-RateLimit-Reset: 1710000017
X-RateLimit-Reason: endpoint-rate
```

Notes:

- Expose headers that help well-behaved clients slow down.
- Do not reveal sensitive internal limits if that helps attackers tune traffic.
- For sliding/token algorithms, `reset` is often "next time a request of this cost can pass," not a full quota reset.
- For multiple simultaneous rules, report the rule that caused the denial.

## Staff-Level Deep Dives

### Why Gateway Plus Rate Limit Service?

The gateway blocks excess traffic before application servers spend CPU, database connections, or downstream quota. The external rate limit service provides coordinated state across gateway replicas. Local limits protect the rate limit service itself and absorb abusive bursts.

### Why Not Only Local Limiting?

Local limiting is fast but each gateway sees only its share of traffic. With N gateway replicas, a `100 rpm` rule can accidentally become close to `N * 100 rpm` if each gateway has an independent bucket.

### Why Not Only One Central Redis Call?

It is simple and accurate per key, but every request becomes dependent on central state latency and availability. At very high RPS, global hot keys and multi-rule checks can overload the store. Local guards, batching, and leases make the design production-grade.

### What If Exactness Is Required?

Use a single authority per quota key, home-region routing, or strongly coordinated leases. State clearly that exact cross-region request-by-request limiting reduces availability and increases latency. That is a business tradeoff, not an implementation detail.

### What If Rules Change Often?

Store policies in a versioned config system. Gateways keep a local compiled rule cache. Rollouts are staged:

1. Validate syntax and cardinality risk.
2. Run in shadow mode.
3. Enforce for test tenants.
4. Ramp percentage or regions.
5. Monitor denies, latency, and support signals.
6. Roll back by config version if needed.

## Whiteboard Narrative

Use this order in an interview:

1. Establish requirements and scale.
2. Pick gateway/service-mesh placement.
3. Define descriptors and layered rules.
4. Choose token bucket as default, plus sliding window/concurrency where needed.
5. Draw gateway -> rate limit service -> Redis Cluster.
6. Explain atomic per-key updates and TTL.
7. Add local plus global limiting.
8. Discuss hot keys and write scaling.
9. Discuss multi-region consistency.
10. Discuss failure behavior, rollout, and observability.

## Mental Models To Carry Away

Three pictures that compress the whole HLD into things you can recall in an interview without notes:

1. **Two halves of every key: rule + descriptor.** The rule says *what* the limit is. The descriptor says *who* the request belongs to. The Redis key is just `hash(rule_id, descriptor)`. If you can name both halves for any request, you can answer "what gets counted where?" — which is half the interview.
2. **Local for speed, central for truth, leases for both.** Local buckets are O(memory) but lie at scale. A central store is honest but slow and fragile. Leases are the bridge: locally fast in the common path, centrally accurate in aggregate, bounded in failure.
3. **Per-rule policies, not global ones.** Fail-open vs fail-closed, exact vs approximate, regional vs global — none of these are properties of *the limiter*. They are properties of *the rule*. A staff-level design surfaces this knob and defaults it safely per rule type.

If you remember nothing else from this HLD, those three sentences reconstruct ~80% of the design under interview pressure.

## Common Pitfalls

- Treating rate limiting as one counter per user.
- Ignoring multiple applicable rules.
- Using local in-memory state as the only distributed answer.
- Doing non-atomic read-check-write against Redis.
- Forgetting TTL and memory growth.
- Trusting spoofable IP headers.
- Assuming exact global limits across regions are free.
- Failing open or closed globally instead of making it a per-rule decision.
- Not separating rate limits from concurrency limits.
- Shipping new rules directly to 100% enforcement.

## Source Notes

- [Hello Interview: Design a Distributed Rate Limiter](https://www.hellointerview.com/learn/system-design/problem-breakdowns/distributed-rate-limiter) for interview framing, gateway placement, common algorithms, layered rules, and staff-level expectations.
- [Redis: Token bucket rate limiter with Redis and Go](https://redis.io/docs/latest/develop/use-cases/rate-limiter/go/) for Redis/Lua atomic token bucket behavior and distributed state.
- [Envoy: Global rate limiting](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/other_features/global_rate_limiting.html) and [Envoy Gateway: Rate Limiting](https://gateway.envoyproxy.io/docs/concepts/rate-limiting/) for local plus global enforcement patterns.
- [Cloudflare: How we built rate limiting capable of scaling to millions of domains](https://blog.cloudflare.com/counting-things-a-lot-of-different-things/) for edge placement, centralized state tradeoffs, and per-POP counting.
- [Cloudflare: Advanced Rate Limiting](https://blog.cloudflare.com/advanced-rate-limiting/) for counting dimensions beyond IP and complexity-based limiting.
- [Stripe: Rate limits](https://docs.stripe.com/rate-limits) for practical examples of global, endpoint, resource-specific, and concurrency limiters, plus backoff guidance.
- [GitHub: REST API rate limits](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api) for primary/secondary limits, point costs, concurrency limits, and client-facing headers.
- [NGINX: Limiting Access to Proxied HTTP Resources](https://docs.nginx.com/nginx/admin-guide/security-controls/controlling-access-proxied-http/) for leaky-bucket gateway behavior.
- Supplemental interview blogs reviewed: [Medium/GeekCulture: System Design - Design A Rate Limiter](https://medium.com/geekculture/system-design-design-a-rate-limiter-81d200c9d392), [SystemExperts: Design a Rate Limiter](https://www.systemexperts.io/blog/design-rate-limiter), [AlgoMaster: Design Distributed Rate Limiter](https://algomaster.io/learn/system-design-interviews/design-rate-limiter), and [SystemDesignInterview.io: Design a Rate Limiter](https://www.systemdesigninterview.io/blog/rate-limiter). Prefer the sources above when claims conflict.
