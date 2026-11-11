# Distributed Rate Limiter

## Interview Positioning

A rate limiter that is correct on one server is wrong on five. Move a `10 uploads/minute` bucket into five API replicas and each replica hands out its own ten, so the limit the product promised is silently `50/minute`. Nothing in the algorithm is broken. The state is in the wrong place.

The design problem is therefore a question about state: which of it must be shared, how exactly it must be shared, and what happens to traffic when the shared store is unreachable. The algorithm is a later and smaller decision. A staff-level answer threads three claims through the hour:

> 1. The limiter's only real state is a few bytes per **(rule, subject)** pair, and that state is written on every request. The workload is an ops-rate problem at request volume, with a storage footprint of a few gigabytes.
> 2. Every state touch is a read-modify-write, so it must be **atomic per key** or two replicas spend the same token. Atomicity is the correctness boundary, and it is drawn inside the store, not in gateway logic.
> 3. Exactness, fail-open behaviour, and region scope are properties of **each rule**, not of the limiter. `POST /login` and `GET /search` want opposite answers, and a design with one global answer is wrong for half its traffic.

**The recognition signal.** You are in this problem when the ask is protection, fairness, or quota enforcement; the per-key state is tiny; and the write rate equals the request rate. That last property rules out an ordinary database and forces an in-memory store with server-side atomic scripts.

Class design, interfaces, and algorithm implementations are in the companion LLD note: [rate-limiter-lld.md](../../lld/rate-limiter-lld.md).

---

## 0. The Trap: One Counter Per User

Name this early, because the single-counter mental model fails in four separate ways and each one is a question an interviewer will ask.

The naive design says: keep a counter per user, increment it on each request, reject above the limit. Four things break it.

| What the naive model assumes | What actually happens | Where this note fixes it |
| --- | --- | --- |
| One process holds the counter | N replicas hold N counters, so the effective limit is `N × intended` | Section 3.5, phase 2 |
| Increment is one step | `GET` then `INCR` is two round trips with a race window; two replicas both read `tokens=1`, both allow | Section 3.5, phase 2 |
| One rule governs a request | A single `GET /search` is governed by global capacity, tenant quota, API-key budget, per-user fairness, and per-IP abuse, all at once | Section 10 |
| A request rate bounds the load | `100 requests/minute` permits 100 simultaneous 30-second queries, which exhausts a connection pool the rate limit never noticed | Section 9 |

The fourth row is the one candidates miss. A rate limit bounds arrivals over time. A concurrency limit bounds work in flight. An endpoint that holds a database connection for seconds needs the second kind, and no setting of the first kind substitutes for it.

> [!IMPORTANT]
> The per-replica over-admission in row one is the single most-asked follow-up in this problem. If you draw a limiter without saying where its state lives, expect the interviewer to add a second replica and wait.

---

## 1. Requirements

### Functional

- **Identify the subject.** Build a limit key from user ID, API key, tenant ID, IP address, device ID, service identity, route, or a combination.
- **Enforce configurable policies**, for example:
  - `100 requests/minute per user`
  - `20 requests/second per IP for /login`
  - `1,000 weighted points/minute per tenant`
  - `200 concurrent requests per API key`
  - `50,000 requests/second of global capacity for an expensive backend`
- **Decide per request**: allow, reject, shadow-reject (log the denial, serve the request), challenge, or delay.
- **Tell the client what happened**: `429 Too Many Requests`, `Retry-After`, the limit, the remaining budget, and the reset time, where exposing those is safe.
- **Change rules without a deploy** of the application services.

### Non-Functional

- **Added latency** under 10 ms at p99 on the common path. The limiter sits in front of every request, so its latency is added to every route's budget.
- **Availability above the system it protects.** A limiter that fails closed on a store timeout converts a cache incident into a full outage.
- **Write throughput equal to request throughput**, multiplied by the number of rules per request. Denied requests still write.
- **Bounded memory.** Idle subjects and expired windows age out without an operator sweeping them.
- **Atomic per key** within one shard. Approximation across regions or local caches is allowed when it is deliberate and its bound is written down.
- **Operable.** Shadow mode, staged enforcement, per-rule metrics, and rollback by config version.

### Explicit Non-Goals (S4: What Not To Build)

- **Historical traffic analytics.** The limiter's state is a few live counters with short TTLs. Querying "how often did tenant acme get throttled last quarter" is a job for the metrics pipeline that consumes the limiter's decision log.
- **Billing-grade global exactness**, unless the interviewer asks for contractual quota enforcement. Section 12 shows what exactness costs and how to buy it for one rule rather than for all of them.
- **Client-side limiting as the defence.** A cooperating SDK with backoff reduces load, and an attacker simply does not use it. Servers enforce.
- **A general policy engine.** Rules match on request attributes and produce limits. Arbitrary business logic in the request path makes rule evaluation unbounded in cost and impossible to cache.
- **Queueing excess work.** Rejecting is cheap and the client can retry. Holding requests converts a rate problem into a memory and timeout problem on the limiter. Internal job systems are the exception, covered in section 9.

---

## 2. Clarifying Questions (S5)

Ask three or four, then commit to assumptions.

| Question | Why it changes the design |
| --- | --- |
| **Are clients authenticated at the point the check runs?** | Decides whether strong per-user and per-tenant limits are possible at all, or whether you are limited to IP and route. |
| **Is the goal abuse prevention, fairness, cost control, or backend protection?** | Abuse prevention fails closed; backend protection usually fails open behind a local limiter. Opposite defaults. |
| **Reject, delay, challenge, or queue?** | Public APIs reject. Login flows challenge. Internal pipelines may delay, which changes the algorithm to a leaky bucket. |
| **Is exact global enforcement required, and for which rules?** | Exact cross-region limits cost a round trip and an availability dependency. The answer is almost never "all of them". |
| **How many rules apply to one request?** | Three rules at 1M RPS is 3M state operations per second, which decides whether descriptors must be batched into one call. |
| **What is the peak RPS and the shape of the key distribution?** | A uniform key distribution shards cleanly. One tenant at 30% of traffic needs hot-key work from day one. |

The authentication question matters most, so settle it first. The limiter can only enforce limits on identities it can verify where the check runs. If the gateway has already validated a JWT, session, or API key, it can build trustworthy subjects and enforce fairness before traffic reaches application code:

```text
Authenticated at the edge:
  user:123          -> 100 requests/minute
  tenant:acme       -> 10,000 requests/minute
  api_key:k_abc     -> 500 requests/minute

Anonymous at the edge:
  ip:203.0.113.7                   -> 60 requests/minute
  ip:203.0.113.7 + route:/login    -> 10 attempts/minute
  global:/signup                   -> 5,000 requests/minute
```

The anonymous keys still earn their place for signup and login abuse and for broad overload protection. They are weaker in both directions: one corporate NAT puts thousands of real users behind a single IP, and a botnet rotates through thousands of IPs to stay under a per-IP limit. Treat IP as a secondary signal, never as the only counting dimension.

---

## 3. Sizing: An Ops-Rate Problem, Not A Storage Problem

Assume a public HTTP API: 1M peak RPS, 100M daily active users, 2 to 5 rules per request (call it 3), a 10 ms p99 budget for the check, and three regions.

**State operations** scale with requests times rules:

```text
1 M RPS x 3 rules = 3 M read-modify-writes/s

one Redis node sustains roughly 100 K EVAL round trips/s
  (simple pipelined GET/SET reaches ~1 M/s, but a Lua
   read-modify-write is a full round trip plus script execution)

3 M / 100 K  =>  ~30 nodes if each rule is its own call
1 M / 100 K  =>  ~10 nodes if all 3 rules ride one call
```

Batching the three rules into a single call is a 3× difference in cluster size, so the first architecture you draw should already do it.

**Latency** is the tighter constraint:

```text
same-region network RTT          ~0.5-1 ms
gateway -> rate limit service    1 hop
rate limit service -> Redis      1 hop
                                 ----
                                 ~2-4 ms with service and script time
budget                           10 ms p99
```

Two sequential hops already spend a third of the budget, and p99 is where retries and tail latency live. That leaves no room for a per-rule round trip or a cross-region check on the request path. Anything that cannot fit must be made local, batched, or asynchronous.

**Memory** is the loose constraint:

```text
~100 B per key (token count, last-refill timestamp, key name, overhead)
10 M concurrently active subjects x 3 rules x 100 B = 3 GB

with a 10-minute idle TTL, inactive subjects never accumulate
```

Three gigabytes across a ten-node cluster is nothing. The cluster exists for operations per second, not for capacity.

> [!IMPORTANT]
> The sizing decides the shape of the design: shard by key so no single node owns the write rate, keep values to a handful of fields, and make every touch one atomic batched call. Storage never enters the argument.

---

## 3.5 Progressive Walkthrough: From One Server To 1M RPS

**Running example: Pixie**, a photo-sharing API with two endpoints, `POST /photos` and `GET /search`. Each phase below grows Pixie's traffic by about an order of magnitude or adds one hostile constraint, exactly one thing breaks, and the next move is forced rather than chosen. Sections 4 to 18 then add the detail each phase skipped.

```mermaid
flowchart LR
    P1[Phase 1<br/>1K users, 50 RPS<br/>one server]
    P2[Phase 2<br/>100K users, 10K RPS<br/>N replicas, one region]
    P3[Phase 3<br/>10M users, 200K RPS<br/>three regions]
    P4[Phase 4<br/>100M DAU, 1M RPS<br/>production]
    P1 --> P2 --> P3 --> P4
```

| Phase | New constraint | What is added | What still breaks after it |
| --- | --- | --- | --- |
| 1 | Any limit at all | In-process token bucket | Cannot survive a second server |
| 2 | N replicas over-admit by N× | Shared state in Redis, one atomic script per check | One region is the availability ceiling |
| 3 | Cross-region latency and partitions | Regional limits for loose rules, quota leases for strict ones | A single hot key still saturates one shard |
| 4 | Skewed keys, rule changes, partial failure | Local prefilter, shard isolation, staged rollout, per-rule failure policy | Nothing structural; this is the staff answer |

### Phase 1: One Server, One Bucket

Pixie launches on one box. Product asks for "no more than 10 photos per minute per user". One rule, one subject dimension, one process.

A **token bucket** holds this. Each user gets a bucket of capacity 10 that gains tokens at 10 per minute. An upload takes one token; an empty bucket returns `429`. Tokens are not added by a background timer. They are computed on access from the elapsed time since the last access, which is why the structure costs `O(1)` memory per user and `O(1)` time per request regardless of how many users are idle.

```mermaid
flowchart LR
    C[Client] --> S[Pixie API server]
    S --> M[(In-process map<br/>user_id to bucket)]
    S --> DB[(Postgres)]
```

```text
on request(user_id):
  bucket = state[user_id] or new Bucket(capacity=10, refill=10/min)
  elapsed = now - bucket.last_access
  bucket.tokens = min(10, bucket.tokens + elapsed * 10/60)
  bucket.last_access = now
  if bucket.tokens >= 1:
    bucket.tokens -= 1
    return ALLOW
  return DENY
```

Capacity and refill rate are two independent settings, and the difference matters later. The refill rate sets the sustained throughput a user gets. The capacity sets how much of an unused allowance they may spend at once. A capacity of 10 with a refill of 10/minute lets a user who has been idle for a minute upload all ten photos in one second and then wait. Lowering capacity to 3 keeps the same long-run rate while smoothing the burst.

A fixed-window counter would also satisfy the stated requirement, and it has a boundary flaw: a user who sends 10 at 11:59:59 and 10 at 12:00:01 sends 20 in two seconds while no window ever recorded more than 10. The token bucket has no such edge because refill is continuous in elapsed time.

The structural lesson is that the algorithm (token bucket) and the subject (`user_id`) are independent choices. That separation survives every phase below even as the storage underneath it changes completely.

**Why phase 2 exists.** Pixie reaches the front page of a newsletter, traffic goes to 10K RPS, and one box cannot serve it. Adding replicas is routine. It also breaks the limit.

### Phase 2: Many Replicas, One Region

With five API replicas, each holding its own map, one user uploads `10 tokens × 5 replicas = 50 photos/minute` before any single bucket runs dry. The load balancer spreads their requests, so each replica sees a fifth of the traffic and applies the full limit to it. The limit promised to product is quietly five times looser, and nothing logs an error.

```mermaid
flowchart LR
    C[Clients] --> LB[Load Balancer]
    LB --> S1[Replica 1<br/>own bucket: 10 tokens]
    LB --> S2[Replica 2<br/>own bucket: 10 tokens]
    LB --> S3[Replica 3<br/>own bucket: 10 tokens]
    S1 -. each enforces 10/min .-> X[(Effective limit<br/>N x 10/min)]
    S2 -.-> X
    S3 -.-> X
```

The fix is to move the bucket out of process so that every replica reads and writes the same bucket for `user:42`. A Redis Cluster is the usual choice, because the per-key state is a few bytes, the access pattern is a point read-modify-write, and the write rate equals the request rate. A disk-backed database would need the same number of writes with durability guarantees nobody asked for.

```mermaid
flowchart LR
    C[Clients] --> LB[Load Balancer]
    LB --> S1[API replica 1]
    LB --> S2[API replica 2]
    LB --> S3[API replica 3]
    S1 -- EVALSHA --> R[(Redis Cluster<br/>rl:v1:r_upload:user:42)]
    S2 -- EVALSHA --> R
    S3 -- EVALSHA --> R
```

Sharing the key is necessary and not sufficient. Writing it as `GET tokens` followed by `DECR` reintroduces the same bug one layer down: two replicas both read `tokens=1`, both decide they may proceed, both decrement, and both allow. The limit is now wrong by the number of requests that happen to interleave rather than by the replica count, which is harder to notice and harder to reproduce.

Refill, check, and decrement have to happen as one indivisible operation at the store. Redis runs Lua scripts single-threaded with no other command interleaved, which makes a script the natural place to draw that boundary:

```lua
-- KEYS[1] = bucket key
-- ARGV    = capacity, refill_per_sec, now_ms, cost, idle_ttl_ms
local cap    = tonumber(ARGV[1])
local rate   = tonumber(ARGV[2])
local now_ms = tonumber(ARGV[3])
local cost   = tonumber(ARGV[4])
local ttl_ms = tonumber(ARGV[5])

local state  = redis.call('HMGET', KEYS[1], 'tokens', 'last_ms')
local tokens = tonumber(state[1]) or cap
local last   = tonumber(state[2]) or now_ms

tokens = math.min(cap, tokens + (now_ms - last) * rate / 1000)

if tokens < cost then
  redis.call('PEXPIRE', KEYS[1], ttl_ms)
  return {0, math.floor(tokens)}
end

redis.call('HSET', KEYS[1], 'tokens', tokens - cost, 'last_ms', now_ms)
redis.call('PEXPIRE', KEYS[1], ttl_ms)
return {1, math.floor(tokens - cost)}
```

Three properties come out of this script, and a later section depends on each of them.

**It is atomic per key.** Every command inside one `EVALSHA` runs with no other client's command between them, so the read-modify-write cannot interleave. The guarantee rests on one condition: the keys the script touches live in one slot, so one script owns every mutation of them. Two rules on two shards are two scripts with no ordering between them, and section 12 picks up what that costs.

**Idle keys expire themselves.** `PEXPIRE` on every path means memory tracks concurrently active subjects, not every subject who ever sent a request. Phase 1's in-process map had the same need and nobody noticed at 1,000 users.

**The deny path does not write.** A client being refused costs one read and a TTL refresh, so a flood of rejected requests does not multiply the write load on the shard that is already under pressure.

> [!WARNING]
> Refresh the TTL on the deny path as well. If only the allow path extends it, a subject under sustained refusal stops touching the key's expiry, the key expires mid-flood, the next request finds no state, and the bucket silently resets to full capacity. The limiter then admits a full burst to exactly the client it was refusing.

`now_ms` arrives from the caller in the script above, which means the refill arithmetic depends on each replica's clock. A replica running two seconds fast grants two seconds of extra tokens on its first touch of every key. Calling `redis.call('TIME')` inside the script instead gives one clock for all callers; scripts replicate their effects rather than their source from Redis 5 onward, so a non-deterministic command inside a script is safe for replicas. Pass the time from the caller only when you need the same script to run against a store without a usable clock.

**Why phase 3 exists.** Pixie launches in Europe and Asia. Every check now crosses the Atlantic to the Redis cluster in `us-east-1`, which adds 80 to 150 ms to requests whose entire budget was 10 ms. A transatlantic partition also means European uploads depend on a link they cannot reach.

### Phase 3: Three Regions

One Redis Cluster in one region is the limiter's availability ceiling and its latency floor. During a partition every European gateway gets a timeout from the limiter and has to choose between admitting unchecked traffic and refusing everything. Both answers are bad, and which one is less bad depends on the rule.

Two mechanisms resolve this, and the choice between them is per rule.

**Independent regional limits**, for rules where bounded overshoot is acceptable. Run one Redis Cluster per region and let each region enforce the full limit against the traffic it sees. The rule `user:42 → 10 uploads/min` becomes 10 per minute in each region the user reaches. For a user pinned to one region by latency-based DNS this is indistinguishable from the exact limit. A roaming user or a distributed attacker can reach `10 × R`, which for three regions is 30 uploads a minute against an abuse rule, and that is usually fine. It is not fine for a quota a customer pays for.

**Quota leasing**, for rules that must hold globally. A central allocator owns the global budget and hands each region a time-bounded slice of it in advance. Europe asks for and receives 1,500 tokens valid for the next 5 seconds, then spends them against its local store with no cross-region call on the request path. It asks for the next lease when its current one is about 70% spent, so renewal overlaps with spending rather than blocking it. Tokens left in an expired lease return to the global pool.

The overshoot is bounded by what is outstanding, not by the number of regions:

```text
global limit            9,000 requests/minute
lease size              1,500 per region per 5 s
regions                 3
worst-case in flight    3 x 1,500 = 4,500 tokens leased but unspent

if the allocator dies, regions spend their current leases and stop.
over-admission is at most 4,500 requests, once, then traffic
falls back to the per-rule failure policy.
```

That number is the point. "Approximate" is a word a business cannot sign off on. "At most 4,500 extra requests during an allocator outage, decreasing if we shorten the lease" is a number they can.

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
    GA[Global allocator<br/>owns the 9,000/min budget]
    GA -. lease 1,500 / 5 s .-> GWUS
    GA -. lease 1,500 / 5 s .-> GWEU
    GA -. lease 1,500 / 5 s .-> GWAP
```

Shortening the lease tightens the bound and raises the allocator's request rate in proportion. A 1-second lease cuts worst-case overshoot to 900 and multiplies allocator traffic by five. That trade is the only dial, and it is per rule.

Notice what did not change in this phase. The algorithm is still a token bucket and the script is the same script. Only the placement of the shared state moved, and the design stopped being one architecture and became a policy per rule.

**Why phase 4 exists.** Pixie signs a national news outlet. Their `tenant:acme:/search` traffic drives thousands of requests per second at a single Redis key, so one shard in each region now carries a slice of traffic that the other shards do not see. At the same time support wants new rules shipped without a deploy, and a botnet has found `POST /signup`.

### Phase 4: Production

The earlier phases treated every key and every rule as equivalent. Real traffic is skewed on both axes: a few keys take most of the volume, a few rules misbehave, and one careless rule rollout refuses legitimate traffic faster than any outage. Five refinements turn the phase 3 design into something operable.

```mermaid
flowchart LR
    C[Clients] --> CDN[CDN / WAF<br/>IP and geo abuse]
    CDN --> GW[Gateway / Envoy<br/>local token buckets<br/>compiled rule cache]
    GW -- common path --> RLS[Rate limit service]
    RLS --> R[(Redis Cluster<br/>hot keys on isolated shards)]
    GW -. store unreachable .-> Local[In-process emergency limiter]
    Config[Versioned rule config] --> GW
    Config --> RLS
    GW --> Metrics[Metrics / audit / shadow log]
    GW --> App[Application services]
```

1. **A local prefilter in front of the global check.** Each gateway runs an in-process bucket sized to a small fraction of the global limit, and only requests that pass it reach the rate limit service. The prefilter is deliberately loose, because its job is to absorb obvious floods before they become load on the limiter itself. Without it the rate limit service saturates first under attack, and it now sits in the path of every request.
2. **Hot-key isolation.** Route predictably hot keys such as `global:/search` and `tenant:acme:*` onto their own shards, so one tenant's traffic cannot starve the shard that also holds a hundred thousand ordinary user keys. Section 11 covers how, and what splitting a key costs in exactness.
3. **Shadow mode and staged enforcement.** A new rule first evaluates and logs without blocking, so you see how much real traffic it would have refused. Then it enforces for 1%, 10%, 50%, 100% of traffic, ramped by tenant or region. Every step is a config version, so rollback is a version change rather than a deploy.
4. **A failure policy per rule.** `GET /search` fails open behind the local prefilter, because a limiter incident should not become a search outage. `POST /login`, `POST /signup`, and `POST /payment` fail closed, because a brief refusal costs less than a credential-stuffing run that nothing counted. Writing this as one global setting means it is wrong for half the routes.
5. **Weighted cost and separated counting.** A GraphQL query that touches six resolvers costs 100 points where `GET /profile` costs 1, so the limit bounds work rather than request count. And the thing counted need not be the thing restricted: count failed `/login` attempts, then refuse the offending identity on every authentication route.

> [!TIP]
> Test your grasp of this phase by removing one of the five and naming the specific failure that follows. If you cannot, the corresponding section below is the one to reread.

---

## 4. Core Entities

| Entity | What it is |
| --- | --- |
| **Request context** | Everything the limiter may match on: method, route template, headers, client IP, auth claims, API key ID, tenant, region, timestamp, and the request's cost. |
| **Rule** | A policy: match conditions, which attributes form the subject, algorithm, limit, window or refill rate, action on breach, and failure behaviour. Identified by a stable ID such as `r_user_search_100rpm`. |
| **Descriptor** | The subject a particular request belongs to under a particular rule, built from the request context. For example `user:42:route:GET_/v1/search`. |
| **Limit state** | The few mutable fields the algorithm keeps for one `(rule, descriptor)` pair: token count and last-refill time, or a window counter, or a set of in-flight leases. |
| **Decision** | `ALLOW`, `DENY`, `SHADOW_DENY`, or `ERROR`, plus the remaining budget, the reset time, and which rule decided. |

The pair that is easy to confuse is rule and descriptor, and the key design in section 7 depends on keeping them apart. The rule says what the limit is. The descriptor says whose it is. Neither alone addresses a bucket.

---

## 5. Access Patterns

| Pattern | Volume | Latency need | Shape |
| --- | --- | --- | --- |
| Check and charge a descriptor | Equals request rate × rules per request | Under 10 ms p99, on the critical path | Point read-modify-write on one small key, atomic |
| Read the rules that match a route | Equals request rate | Microseconds | Served from a compiled in-process cache, never a network call |
| Publish a rule change | A few per day | Seconds | Write to a durable config store, then propagate |
| Emit a decision record | Equals request rate, sampled | None, off the critical path | Fire and forget to the metrics and audit pipeline |
| Answer "what is tenant acme's remaining budget" | Rare, from support tooling | Seconds | Read the key directly, or read it from the metrics pipeline |

Only the first pattern is on the request path, and it is the only one with hard requirements. Everything else is deliberately pushed off that path: rules are cached locally so a config store outage cannot refuse traffic, and decision records go to a pipeline so that logging cannot add latency.

The interface the gateway calls is deliberately narrow:

```text
Check(domain, descriptors[], hits_addend, timestamp) -> {
  overall_code: OK | OVER_LIMIT | ERROR,
  per_descriptor_status[],
  limit_headers,
  reason
}
```

The caller sends already-normalised descriptors and a cost, not request attributes and not business logic. That keeps rule matching deterministic, cacheable, and bounded in cost, and it is why all of a request's descriptors can ride one call. This is the shape Envoy's [global rate limiting](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/other_features/global_rate_limiting.html) service protocol uses, where the gateway builds descriptors from route configuration and one gRPC call carries all of them.

---

## 6. Source Of Truth vs Derived Views

The durable state is the **rule configuration**: which limits exist, what they match, their algorithm and bounds, their failure policy, and the version history of all of that. It is small, read constantly, written rarely, and losing it is a real incident because nobody can reconstruct it from traffic.

The **limit state** in Redis is derived and disposable. If a shard loses its keys, every subject on it starts with a full bucket. The cost is bounded: at most one burst of `capacity` per affected subject, after which the refill rate takes over and the sustained limit holds again. There is no reconciliation to run and nothing to restore.

That asymmetry drives three decisions that would otherwise look arbitrary:

- Redis needs no durability on the request path. Append-only persistence and replication protect against a cold start, not against data loss, so running with relaxed `fsync` is a reasonable choice here where it would not be for a ledger.
- The config store carries the state that cannot be reconstructed, so it gets versioning, review, an audit trail, and a last-known-good cache on every gateway.
- A gateway that cannot read config must keep serving from its cached rules. A gateway that cannot read limit state falls back to the per-rule failure policy. Different stores, different blast radius, different fallbacks.

> [!NOTE]
> Say this out loud in an interview. Candidates usually describe the counters as the system's state and then spend minutes defending Redis durability. Naming the rules as the source of truth and the counters as a cache changes which questions matter.

---

## 7. Key Design

Phase 2 used `rl:v1:r_upload:user:42` without justifying its parts. Each one is there for a reason.

```text
rl:v1:{rule_id}:{descriptor_hash}
```

**The rule ID must be in the key.** The same subject is governed by several rules at once. `user:42` has a search budget and an upload budget, and they are independent counters. Keying on the descriptor alone merges them.

**The descriptor is hashed.** A raw descriptor can carry a tenant name, an email, or an API key fragment, and Redis keys appear in slow logs, `MONITOR` output, key-space notifications, and support screenshots. Hashing bounds the key length and keeps identifiers out of all of those. Keep the mapping one-way and resolve keys back to subjects through the decision log instead.

**The version prefix allows a migration.** Changing the descriptor layout or the state fields under a live rule is otherwise impossible without a flag day. Bumping `v1` to `v2` lets both shapes coexist while traffic moves across.

Two optional prefixes earn their place when they help:

```text
rl:v1:{region}:{rule_id}:{descriptor_hash}     # regional limits, section 12
rl:v1:{tenant_id}:{rule_id}:{descriptor_hash}  # isolate a noisy tenant, section 11
```

An end-to-end trace of one request:

```text
Request                user = 42, GET /v1/search
Matching rule          id = r_user_search_100rpm
                       limit = 100 requests/minute
                       subject = user + route
Descriptor             user:42:route:GET_/v1/search
Redis key              rl:v1:r_user_search_100rpm:a18f09c2
Stored state           tokens = 73
                       last_ms = 1710000000000
```

So `user:42` calling `GET /v1/search` charges exactly that bucket. It does not charge user 99's bucket, the tenant bucket, or the global route bucket unless rules exist that name those subjects too.

The fields stored depend on the algorithm, and all of them are small:

```text
token bucket      tokens, last_ms
fixed window      counter, window_start_ms
sliding counter   current_count, previous_count, current_window_start_ms
concurrency       active_count, lease_id -> expiry set
```

### Choosing the TTL

The TTL is not an arbitrary cleanup number. Expire a key too early and the bucket resets to full capacity, which hands a burst to the subject you were limiting. The floor is the time for an empty bucket to refill completely, because before that point the state still constrains the subject:

```text
refill time = capacity / rate
            = 10 tokens / (10 per minute) = 60 s

TTL = refill time + margin  =>  600 s
```

Above that floor the TTL only trades memory for nothing, so pick a comfortable multiple and stop thinking about it. Section 3's memory arithmetic already showed there is room.

### Multiple keys in one script

A script may only touch keys that live in the same Redis Cluster slot. Batching three of a request's rules into one script therefore needs their keys to hash to one slot, which hash tags provide: the cluster hashes only the substring inside `{}`.

```text
rl:v1:{user:42}:r_user_search_100rpm
rl:v1:{user:42}:r_user_upload_10rpm
```

Both keys now land on one shard, so one script can charge both atomically. The cost is that all of `user:42`'s keys share a shard, which removes the cluster's ability to spread that subject's load. Use hash tags for keys that genuinely must be charged together, and leave unrelated rules on their natural slots to be batched by pipelining instead.

---

## 8. Baseline Architecture

### Where the check runs

| Placement | Strength | Weakness | When to pick it |
| --- | --- | --- | --- |
| **In-process library** | Lowest possible latency, no dependency | Per-instance state over-admits by replica count; every service reimplements policy | As the local prefilter, never as the only enforcement |
| **Dedicated service called by the app** | Rich business context, precise shared state | The hop happens after traffic already reached and occupied an application worker | When the limit depends on data only the application has |
| **API gateway or service mesh** | Refuses traffic before it costs application capacity, one place for policy, native `429` handling | Sees only request-visible context unless auth claims are available there | The default for a public API |
| **CDN or WAF edge** | Stops volumetric abuse near the client, protects the origin link | Little business context, coarse identity | The first layer, for IP, geography, and session abuse |

These four compose; they are not four candidates for one slot. The production design uses the edge for volumetric abuse, the gateway for policy, an in-process prefilter to protect the limiter, and the dedicated service for shared state.

```mermaid
flowchart LR
    Client[Client] --> CDN[CDN / WAF edge]
    CDN --> GW[API gateway / Envoy fleet]
    GW --> Local[Local prefilter<br/>in-process token buckets]
    GW --> RLS[Rate limit service]
    RLS --> Redis[(Redis Cluster)]
    RLS --> ConfigCache[Compiled rule cache]
    Config[Policy config store] --> ConfigCache
    Config --> GW
    RLS --> Metrics[Metrics / logs / audit]
    GW --> App[Application services]
```

Drawn with its implementation details, the same architecture shows slot routing across three shards, the atomic `EVALSHA` call, the in-process fallback when Redis is unreachable, and the full response header set.

![Distributed rate limiter architecture](assets/distributed-rate-limiter-hld/05-distributed-architecture.svg)

Two of those details are easy to skim past. The arrows from the API servers to Redis are labelled `EVALSHA (atomic)`, which is where correctness lives; no amount of gateway logic recovers it if those become a read followed by a write. And the fallback box shows the effective limit during a Redis outage as an independent in-process bucket per server, which is the phase 2 over-admission reintroduced on purpose, for the rules where availability wins.

### The request path

1. The gateway validates enough identity to build trustworthy subjects: a verified JWT, a session, an API key ID, or an mTLS peer identity.
2. It normalises the request into descriptors, one per matching rule, from its compiled rule cache.
3. It evaluates its local prefilter buckets, refusing obvious floods with no network call.
4. It sends all remaining descriptors and the request's cost to the rate limit service in one call.
5. The service runs one atomic script per slot against Redis and collects the per-descriptor results.
6. The gateway allows the request only if every enforced descriptor allowed it, and records any shadow denials without acting on them.
7. On a denial it returns `429` with `Retry-After` and the headers from section 17, naming the rule that decided.

Step 6 is where composition lives, and section 10 covers what "every rule allows it" costs when the rules are not co-located.

---

## 9. Algorithm Choice Per Rule

Phase 1 chose a token bucket for Pixie's uploads because the product wanted a small burst allowed under a fixed average rate. A real system runs mixed rules and chooses per rule.

| Algorithm | State per key | Exactness | Burst behaviour | Use it for |
| --- | --- | --- | --- | --- |
| Fixed window counter | `O(1)`, two fields | Wrong at boundaries by up to 2× | Permits a double burst across the window edge | Coarse daily or monthly quotas where the edge does not matter |
| Sliding window log | `O(requests in window)` | Exact | No boundary effect | Low-rate security limits: OTP, password reset, `/login` |
| Sliding window counter | `O(1)`, three fields | Approximate, error bounded by the previous window's rate | Smoother than fixed window | "N requests in the last minute" semantics at high key counts |
| Token bucket | `O(1)`, two fields | Exact on average rate | Explicit, tunable burst capacity | Most request-rate limits |
| Leaky bucket | `O(1)`, plus a queue if delaying | Smooth output rate | Absorbs or delays a burst instead of refusing it | Shaping traffic into a downstream that cannot absorb spikes |
| Concurrency limiter | `O(requests in flight)` | Exact while release works | Bounds work in flight, not arrivals | Expensive or long-running endpoints, connection pool protection |

The sliding window counter is worth one line of mechanism, because its approximation is often misread as a vague one. It keeps the current window's count, the previous window's count, and the current window's start, then estimates the trailing-minute rate by weighting the previous window by how much of it still falls inside the trailing minute:

```text
15 s into the current minute:
  estimate = previous_count x (45/60) + current_count
```

The error comes from assuming the previous window's requests were spread evenly through it. The bound is the previous window's count, and it holds that in `O(1)` space where the log needs one entry per request.

**The recommended defaults.** Token bucket for most request-rate rules, because products almost always ask for a tunable burst under a fixed average rate. Sliding window counter where the product wrote "N in the last minute" and means it. Sliding log for low-cardinality security limits, where exactness matters and the key count is small enough that storing one entry per request is affordable. Concurrency limiter for expensive endpoints, long-running work, and downstream pool protection.

![Algorithm selection decision tree](assets/distributed-rate-limiter-hld/07-algorithm-decision-tree.svg)

The tree asks three questions in the order that eliminates the most options: whether the output rate must be smooth, which forces a leaky bucket; whether a controlled burst is acceptable, which selects the token bucket; and whether per-key memory is constrained at high key cardinality, which decides between the sliding counter and the sliding log. Fixed window is absent from the recommended path on purpose, and remains a fallback only where implementation simplicity outweighs a documented boundary burst.

### The concurrency limiter is a different mechanism

It is the one entry in the table that does not count arrivals, so it needs its own state and its own failure mode. Acquire adds a lease to a set and refuses when the set is at capacity. Release removes it on completion. The failure is a request that dies after acquiring and never releases, which leaks a slot permanently; one leak at a time eventually refuses all traffic while the backend sits idle. Give every lease a TTL slightly longer than the endpoint's timeout so an orphan expires on its own, and alert on the expiry rate, because a rising orphan count means requests are dying rather than completing.

### GCRA, when one field is better than two

Production limiters often store a single timestamp instead of a token count and a refill time. The **generic cell rate algorithm** keeps the theoretical arrival time of the next permitted request. With an emission interval `T = 1/rate` and a burst tolerance of `capacity × T`, a request of cost `n` is allowed when `TAT - now <= burst_tolerance`, and the allow path sets `TAT = max(now, TAT) + n × T`.

It is the token bucket's arithmetic rearranged, so it enforces the same limit, and it has two practical advantages: one field instead of two, and no floating-point token count to accumulate rounding error across millions of partial refills. It also yields the exact wait time for `Retry-After` directly, as `TAT - burst_tolerance - now`, with no second calculation. Reach for it when the limiter is hot enough that one field per key and exact retry hints are worth the less familiar formulation. Cloudflare's [rate limiting](https://blog.cloudflare.com/counting-things-a-lot-of-different-things/) and the `throttled` family of libraries use it.

---

## 10. Policy Composition

Pixie began with one rule. By phase 4 a single `GET /search` from a signed-in user on a paying tenant is governed by five:

```text
global:/api/search                    50,000 requests/second
tenant:acme:/api/search                2,000 requests/second
api_key:k_123:/api/search                500 requests/minute
user:u_456:/api/search                   100 requests/minute
ip:203.0.113.7:/api/search                60 requests/minute
```

The decision is an `AND`: the request is allowed only if every enforced rule allows it, and the response names the most specific violated rule, because that is the one whose limit the client can act on. Telling a user they hit a global capacity limit tells them nothing they can do.

Three things keep this cheap at 1M RPS instead of a chain of conditionals.

**Compile the match, do not evaluate it per request.** Rules match on route templates and attributes, which means the set of rules applicable to `GET /v1/search` is known when the config version loads, not when the request arrives. Compile the config into a per-route plan once, cache it in the gateway, and a request looks up its plan rather than testing every rule. This keeps rule evaluation `O(rules for this route)` and makes the cost independent of how many rules the organisation has.

**Charge in cost units, not requests.** A GraphQL query that touches six resolvers and a `GET /profile` consume very different backend capacity, so a limit expressed in requests bounds the wrong quantity. Assign each route or query a cost, pass it as the script's `cost` argument, and the same token bucket bounds work. GitHub's REST and GraphQL [rate limits](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api) are a worked example of exactly this, with a points budget and per-query costs.

**Separate what you count from what you restrict.** The counting subject and the mitigation subject need not match. Count failed `/login` attempts per account, then refuse that account on every authentication route, including password reset and OTP verification, because an attacker who is rate limited on one route simply moves to the next. Cloudflare's [advanced rate limiting](https://blog.cloudflare.com/advanced-rate-limiting/) exposes these as separate expressions for this reason.

### Partial charges

A request that is denied by the fifth rule may already have spent a token under the first four. If the rules live on different shards there is no transaction across them, so those tokens are gone.

Most systems accept this, and the reason is specific. The over-charge only occurs on requests that were refused anyway, its size is bounded by the number of rules, and its effect is that a client being throttled is throttled slightly harder than the strictest rule alone requires. For abuse protection that direction of error is harmless. For a paid quota it is not, because a customer paying for 1M requests a day should not lose budget to requests that were never served. Two options recover it: co-locate that rule's keys with a hash tag so one script decides and charges together, or evaluate in cost order and charge the paid quota last.

---

## 11. Scaling Bottleneck: Hot Keys

Pixie's `tenant:acme:/search` key is the phase 3 to phase 4 transition made concrete. Consistent hashing spreads *different* keys across shards. It does nothing for *one* key: every gateway in every region hashing `tenant:acme:/search` arrives at the same slot and therefore the same shard.

Per-user keys spread evenly across the slots, so the cluster's average CPU looks healthy while one shard runs at 90%. Hot keys appear predictably: global capacity limits, large tenants, corporate NAT addresses, API keys shared across a customer's fleet, and the one endpoint everybody calls.

| Option | What it costs |
| --- | --- |
| Give the hot key its own shard | Keeps exactness; needs routing config and operational attention per key |
| Local prefilter in front of the global check | Cuts central load sharply; over-refuses during a burst because each gateway's slice is static |
| Quota leasing to gateways | Cuts central writes to one call per lease; admits up to the outstanding lease total |
| Split the key into N subkeys | Scales writes linearly; exactness becomes approximate unless a second step aggregates |
| Partition a large tenant explicitly | Good for a handful of named customers; adds per-customer config to maintain |

Splitting deserves its arithmetic, because the approximation is not where people expect. Replace `global:/search` with `global:/search:0` through `global:/search:15`, each holding `limit/16`, and route each request to a subkey by hashing the client. Writes now spread over sixteen slots. The error is not in the total, which is still the limit. It is in the distribution: a client hashing to a subkey whose share is exhausted is refused while fifteen other subkeys hold unspent tokens. With uniform traffic the imbalance is small, and with skewed traffic one subkey starves early. Shrink the subkey count, or pick leasing instead, which has the same write reduction and a bound you can state.

The ordering for a staff answer: never split an exact contractual limit unless the business has accepted a stated approximation. For abuse protection, bounded approximation is almost always the right trade. For paid quotas, use leases or a single authoritative shard.

For how Redis Cluster slot ownership, replication, and resharding behave under this load, see [Redis as a distributed system](../04-storage/05-redis-as-a-distributed-system.md).

### The other half of the bottleneck is write volume

Section 3 put the floor at 3M state operations per second. Six things reduce it, in rough order of effect:

- Evaluate local prefilters before any global check, so refused traffic never reaches the store.
- Compile rule match plans so a request touches only its applicable descriptors.
- Batch all of a request's descriptors into one service call, and all same-slot keys into one script.
- Use quota leases for high-volume rules that tolerate a bounded overshoot.
- Keep the deny path write-free, as in section 3.5's script.
- Isolate the predictably hot keys so the rest of the cluster scales on averages.

---

## 12. Consistency Model

Phase 2's script gives strong consistency per key within one region. Phase 3 traded global exactness for latency and availability, and bounded what it gave up. This section states the limits of both precisely.

### Within one region

Per-key state is strongly consistent when every update for that key goes through one shard and one atomic script. The guarantee rests on two conditions: the key maps to one slot, and every mutation path uses the script. Remove either and it fails. A debugging tool that runs `HSET` on a bucket directly, or a second code path that reads and writes without the script, breaks atomicity for that key while the script still looks correct.

Across several rules the decision is not atomic, which is the partial-charge case from section 10. There is no mechanism here that gives it to you cheaply, only the choice to co-locate the keys that matter.

A Redis failover is the one gap worth naming. Replication to a replica is asynchronous, so a primary that fails after acknowledging a script may lose its last writes, and the promoted replica serves slightly stale token counts. The effect is bounded by the replication lag at the moment of failure, usually milliseconds, so the limiter admits a small number of extra requests during a failover. That is the correct trade for this workload, and it is another consequence of the limit state being derived rather than authoritative.

### Across regions

| Design | Added latency | Availability | Exactness | Use when |
| --- | --- | --- | --- | --- |
| One global authority | A cross-region round trip for distant clients | Fails with the link to that region | Strongest | Billing-grade or contractual partner quotas |
| Independent regional limits | None | Each region survives alone | Overshoots by up to the region count | Abuse protection, backend shielding |
| Home region per tenant or user | None for pinned traffic, a round trip for the rest | Fails for the tenants homed in a lost region | Strong within a home partition | Tenant-local APIs where traffic is naturally pinned |
| Quota leasing | None on the common path | Survives an allocator outage for one lease period | Overshoot bounded by outstanding leases | The default at global scale |

Leasing is the default because it is the only row that gives a low-latency common path and a number for its error. The sequence, with its failure behaviour:

1. The allocator grants each region a time-bounded slice of the global budget.
2. The region spends that slice against its local store, with no central write per request.
3. The region reports usage and requests the next lease at around 70% spent, so renewal overlaps with spending.
4. If the allocator is unreachable, the region spends what it holds and then applies the rule's failure policy.

Step 4 is the part to say out loud. A lease does not remove the dependency on the allocator, it converts an outage from immediate to delayed by one lease period, which is enough time for the allocator to recover or be replaced. Shortening the lease tightens the overshoot bound and shortens that grace period at the same time, so the dial trades one safety property against the other.

---

## 13. Migration Playbook (S1)

Adding a limiter to an API that already has traffic is a separate problem from designing one, and it is where real deployments cause outages. The rule you are about to enforce has never been enforced, so nobody knows how much current traffic violates it.

1. **Deploy the limiter in observe-only mode.** Gateways evaluate every rule, emit a decision record, and act on nothing. This is the shadow mode from phase 4, and at this stage it is the whole deployment. It costs the full request-path latency, so it also validates the latency budget against real traffic rather than a load test.
2. **Read the shadow denials per rule before enforcing anything.** The useful number is not the total but the distribution: a rule that would refuse 0.01% of requests spread over many subjects is ready, while one that would refuse 40% of a single large tenant's traffic has the wrong limit or the wrong subject. Expect to change limits at this step.
3. **Enforce for internal and test tenants first.** Real enforcement, real `429` responses, clients you can call.
4. **Ramp by percentage of traffic, per region.** 1%, then 10%, 50%, 100%, holding at each step long enough to see a full traffic cycle including the daily peak. A limit that is comfortable at 02:00 refuses traffic at 20:00.
5. **Watch three signals at every step**: the denial rate per rule, the limiter's own p99 contribution, and support contacts. The third catches what the first two cannot, because a client whose integration breaks files a ticket before your dashboards call it anomalous.
6. **Roll back by config version.** Every step is a version change, so reverting is a config push and not a deploy. Keep the previous version cached on every gateway so a rollback does not depend on the config store being reachable.

Two changes need more care than a new rule.

**Changing a live limit downward.** Doubling a limit is safe to apply at once. Halving one refuses traffic that was legal a second ago, so it goes back through shadow mode and the ramp. Announce it to the clients it affects first, because the well-behaved ones can adapt and the badly-behaved ones were going to file tickets anyway.

**Changing the key shape.** A new descriptor layout or a new state field under a live rule means existing keys are unreadable, and a flag day resets every bucket to full. The version prefix in section 7 is the mechanism: write `v2` keys alongside `v1`, enforce on `v1` while `v2` warms for one full window, then switch enforcement and let `v1` expire by TTL.

---

## 14. Failure Modes

Each incident below is written as the symptom you would actually see first.

### The configured limit is being exceeded by about the replica count

Signal: a subject's observed request rate sits near `limit × replica_count`, and no limiter error is logged.

<details><summary>Cause and fix</summary>The limiter is using per-process state, so each replica enforces the full limit against its share of traffic. This is the phase 2 failure in section 3.5. Move the state to a shared store behind one atomic script. If you intended a local prefilter, size it to a fraction of the limit and keep the global check behind it.</details>

### A client under sustained refusal suddenly gets a full burst through

Signal: a sawtooth in a single subject's allowed requests, with a period equal to the key's TTL.

<details><summary>Cause and fix</summary>The TTL is refreshed only on the allow path, so a continuously refused key stops having its expiry extended, expires, and the next request initialises a full bucket. Refresh the TTL on both paths, as in the script in section 3.5, and set the TTL above the refill time as section 7 describes.</details>

### One Redis node is at 95% CPU while the rest are idle

Signal: a flat cluster-average CPU graph next to one node's saturated graph, and `redis-cli --hotkeys` naming one key.

<details><summary>Cause and fix</summary>A single key carries a disproportionate share of traffic, usually a global capacity limit or a large tenant. Consistent hashing does not help, because the key is one key. Section 11 covers the options; prefer an isolated shard for an exact limit and leasing for anything that tolerates a bounded overshoot.</details>

### Every route's p99 rose by tens of milliseconds at once

Signal: p99 up across unrelated endpoints, `rate_limit.redis_latency_ms` up, no change in application metrics.

<details><summary>Cause and fix</summary>The limiter is on every request path, so its latency is added to every route. The limiter must have a timeout well inside the request's budget and a circuit breaker that stops calling a degraded store, falling through to the per-rule failure policy. A limiter without a timeout converts store latency into site-wide latency.</details>

### Legitimate traffic is refused minutes after a config push

Signal: `rate_limit.denied_total` steps up for one rule, correlated with a change in `rate_limit.config_version`.

<details><summary>Cause and fix</summary>A rule reached enforcement without passing through shadow mode, or its limit was set from an estimate instead of observed traffic. Roll back to the previous config version, then take the rule through the section 13 sequence. Alert on a step change in the denial rate per rule rather than on the total, which hides one rule inside the aggregate.</details>

### Redis memory climbs steadily and never plateaus

Signal: used memory rising linearly with no corresponding rise in active subjects, and key count growing without bound.

<details><summary>Cause and fix</summary>Either keys are written without a TTL, or a rule builds its descriptor from an unbounded attribute such as a raw path, a query string, or a client-supplied header. The second case is also an attack: any caller can mint unlimited keys. Validate descriptor components against an allowlist, use route templates rather than raw paths, cap the key cardinality per rule, and alert when a rule's distinct-key count crosses its budget.</details>

### Total load rose after the limiter started refusing requests

Signal: incoming RPS higher than before enforcement, dominated by clients receiving `429`.

<details><summary>Cause and fix</summary>Clients retry immediately and in step, so refusal became a retry loop. Return `Retry-After` with a real value computed from the bucket state, document exponential backoff with jitter, and refuse the retries cheaply at the edge so they cost a connection rather than a limiter check. Section 17 covers the response contract.</details>

### Everyone in one office building is throttled at once

Signal: many distinct authenticated users refused, all sharing one client IP.

<details><summary>Cause and fix</summary>An IP-based rule is counting a corporate NAT gateway as one client. Prefer an authenticated subject wherever the gateway has one, and keep IP rules for traffic that has no better identity. Section 18 covers which identities to trust.</details>

### Limits are being applied to the wrong subject

Signal: a user's remaining budget drops without matching requests from them, or a per-IP limit never triggers under an obvious flood.

<details><summary>Cause and fix</summary>The gateway is reading a client-supplied `X-Forwarded-For` instead of the value its own trusted proxy appended. Any caller can then choose which bucket to spend, including someone else's. Trust only the hop your infrastructure inserted and parse the chain from the trusted end. Section 18 covers identity.</details>

### The backend connection pool is exhausted while every rate limit shows headroom

Signal: upstream timeouts and pool saturation, with `rate_limit.denied_total` near zero.

<details><summary>Cause and fix</summary>Arrival rate is bounded; work in flight is not. A few hundred slow requests under a generous per-minute limit can hold every connection. Add a concurrency limiter on the expensive endpoints, as section 9 describes, including the lease TTL that prevents orphaned slots.</details>

---

## 15. What This Does Not Solve

- **A distributed attack from many identities.** Per-subject limits are per subject by construction. Ten thousand accounts each staying under their limit sum to ten thousand times the limit, which is why a global capacity rule exists and why the layer above this one is bot detection rather than rate limiting.
- **Fairness between subjects under global pressure.** When a global capacity rule starts refusing, it refuses whoever arrives next. The subject that has been polite all day is refused alongside the one that caused the saturation. Fair queueing solves this and costs per-subject queues in the request path.
- **Any exactness claim that crosses a region boundary without a round trip.** Section 12's table is the complete set of options, and every low-latency row trades exactness for it.
- **Cost control on its own.** A limit bounds requests, and the expensive query still runs within its budget. Weighted cost in section 10 narrows this gap and does not close it; a per-request cost ceiling and query complexity limits are the complement.
- **Protecting the limiter's own dependencies by default.** The limiter guards application capacity. The config store, the allocator, and the limiter fleet each need their own protection, and a limiter that is itself unlimited becomes the attack surface.

The choices that fail open or closed, collected in one place: general read endpoints fail open behind a local prefilter, because a limiter incident should not be a site outage. Authentication, signup, payment, and OTP routes fail closed or challenge, because unlimited attempts are worse than a brief refusal. Rules enforcing a contractual limit against a third party fail closed, because exceeding them has a cost outside the system. None of these is a property of the limiter.

---

## 16. Staff-Level Tradeoffs

| Question an interviewer asks | A good answer | What a staff answer adds |
| --- | --- | --- |
| Where does the limiter run? | At the gateway, so traffic is refused before it costs application capacity. | Names it as four composed layers with different context and different failure behaviour, and says which rules live at each (section 8). |
| Why not keep the counters in the application process? | Per-replica state over-admits by the replica count. | Keeps the local bucket on purpose as a prefilter sized to a fraction of the limit, so the limiter itself survives a flood (section 3.5, phase 4). |
| Why not just one Redis call per check? | It is simple and exact per key. | Costs it: three rules at 1M RPS is 3M operations per second and a 3× cluster, so batching descriptors into one call is part of the design, not a later optimisation (section 3). |
| How do you make it exact across regions? | A single authoritative region, and accept the latency. | Asks which rules need it, applies leasing to the rest, and states the overshoot as a number the business can accept (section 12). |
| What happens when Redis is down? | Fail open with a local limiter. | Makes failure policy a per-rule property and names the routes that fail closed (section 15). |
| What breaks first at scale? | Redis throughput. | One hot key, not aggregate throughput, and distinguishes what consistent hashing does and does not fix (section 11). |
| How do you ship a new rule? | Put it in config and roll it out. | Shadow mode, read the shadow denials to set the limit, ramp by percentage and region, roll back by version (section 13). |
| How much does it cost? | Redis is cheap. | Gives the per-request figure and compares it to the capacity it protects (below). |

### Cost model (S2)

At the section 3 scale, with roughly ten Redis primaries plus replicas and a service fleet sized for 1M RPS:

```text
Redis        10 primaries + 10 replicas, memory-optimised
             20 x ~$0.20/h x 730 h            ~  $2,900/month
Service      1 M RPS / ~25 K RPS per instance = 40 instances
             + headroom => 60 x ~$0.10/h x 730 ~  $4,400/month
                                                 ------------
                                                 ~$7,300/month

1 M RPS  =  ~2.6 x 10^12 requests/month
         =>  ~$3 per billion requests
```

Three dollars per billion requests is a rounding error against the application fleet the limiter protects, where one avoided capacity increment covers it. Cost is therefore never the argument against building this. The arguments are the latency it adds to every request and the dependency it introduces, which is why sections 3 and 14 spend more effort on those.

### Team boundary (S3)

The platform or gateway team owns the mechanism: the limiter fleet, the state store, the algorithm implementations, the latency SLO, and the failure policies available to choose from. Product teams own their own rules as reviewed configuration.

The contract between them is two schemas: which request attributes can form a subject, and what a rule may specify. Everything else is the platform team's to change.

Get this cut wrong in the obvious direction and the failure is predictable. If a product team must file a ticket to adjust its own limit, limits stop being tuned, and the team ships an in-process limiter in its own service instead. That recreates the phase 2 over-admission inside a service nobody is monitoring for it. Self-service rules with a review step and a cardinality budget cost less than the limiters that appear when self-service does not exist.

---

## 17. Client Contract

A refusal is part of the API, so it has to tell a cooperating client what to do.

```http
HTTP/1.1 429 Too Many Requests
Retry-After: 17
RateLimit-Limit: 100
RateLimit-Remaining: 0
RateLimit-Reset: 17
RateLimit-Policy: 100;w=60
X-RateLimit-Limit: 100
X-RateLimit-Remaining: 0
X-RateLimit-Reset: 1710000017
X-RateLimit-Reason: user-rate
```

`Retry-After` is the standard field from RFC 9110 and the one every HTTP client already understands, so it carries the real wait. The unprefixed `RateLimit-*` fields come from the IETF [rate limit headers draft](https://datatracker.ietf.org/doc/draft-ietf-httpapi-ratelimit-headers/), where `Reset` is a delta in seconds and `Policy` describes the window. The `X-` prefixed forms are the widely deployed legacy spelling, where `Reset` is conventionally a Unix timestamp rather than a delta. Emit both while clients migrate, and be explicit about which spelling carries which meaning, because a client that reads a delta as a timestamp waits until 1970 or until 2024 depending on the direction of its mistake.

Four rules for the contract itself.

**Send the headers on success too, not only on `429`.** A client that learns its remaining budget on every response can slow down before it is refused, which is the outcome both sides want. A client that only learns at the point of refusal has no way to avoid refusal.

**Compute `Retry-After` from the state, not from the window.** For a token bucket the honest answer is the time until the next token of this cost is available, which is `(cost - tokens) / rate`, and GCRA in section 9 yields it directly. For a fixed window the answer is the time to the window edge. Returning a fixed constant instead has every refused client retry at the same instant.

**Name the rule that refused, at a useful granularity.** `X-RateLimit-Reason: user-rate` tells a client something it can act on. Returning the global capacity rule tells them nothing, and returning the internal rule ID leaks your policy structure.

**Do not expose a limit that helps an attacker tune traffic.** For an authenticated client's own quota, the numbers are theirs and should be visible. For an anonymous abuse rule on `/login`, publishing the exact threshold and reset tells an attacker precisely how to stay beneath it. Return `429` and `Retry-After` there and nothing further.

---

## 18. Identity And Observability

### Which identity to count

The quality of the subject decides the quality of the limit, so this is a design decision and not plumbing.

- **API key ID**, never the raw secret, so the key never reaches a Redis key, a log, or a metric label.
- **User ID from a verified JWT or session**, verified at the gateway. An unverified claim is a client-chosen bucket.
- **Tenant or account ID** from the same auth context, for quota rules.
- **Service identity from mTLS or SPIFFE** for internal traffic, where the peer certificate is the identity.
- **IP address** as a secondary signal only. One NAT is thousands of users, and a botnet is thousands of IPs, so an IP rule both over-counts real users and under-counts a determined attacker.

`X-Forwarded-For` is client-supplied by default and therefore chooses which bucket to charge. Trust only the entry your own proxy appended, parse the chain from the trusted end inward, and configure the number of trusted hops explicitly rather than taking the leftmost value.

### What to measure

```text
rate_limit.checks_total{rule, route, decision}
rate_limit.denied_total{rule}
rate_limit.shadow_denied_total{rule}
rate_limit.errors_total{rule, cause}
rate_limit.latency_ms             limiter's own contribution
rate_limit.redis_latency_ms
rate_limit.local_rejections_total  prefilter effectiveness
rate_limit.distinct_keys{rule}     cardinality against its budget
rate_limit.config_version
```

Three of these catch incidents; the rest describe steady state. `denied_total` **per rule** catches a bad rollout that the aggregate hides. `distinct_keys` per rule catches the cardinality attack from section 14 before it fills memory. `config_version` makes every other graph interpretable, because a step change in denials next to a version change is a diagnosis rather than a mystery.

Keep `rule` and `route` as the only high-cardinality labels. A metric labelled by user or tenant has as many series as there are subjects, which moves the capacity problem into the metrics pipeline.

Sample decision records with the rule ID, the subject type, the action, the remaining budget, the reset, and the config version. Never log raw API keys, tokens, or personal identifiers. Attach the denial reason to the gateway access log so a support question about one request is answerable without a replay.

Four operational controls are worth building before you need them: shadow mode, an enforcement percentage, per-tenant overrides with an emergency allowlist, and a simulator that replays recent traffic against a proposed rule. The last one turns step 2 of section 13 from a wait into a query.

---

## 19. Mental Models To Carry Out Of This Note

**A key has two halves: rule and descriptor.** The rule says what the limit is, the descriptor says whose it is, and the storage key is a function of both. If you can name both halves for any request, you can answer what gets counted where, and most follow-up questions in this problem reduce to that.

**Local for speed, central for correctness, leases to bound the difference.** A local bucket is fast and over-admits by the replica count. A central store is correct and adds a dependency to every request. A lease is fast on the common path and over-admits by at most what is outstanding, which is a number you choose.

**Exactness, failure behaviour, and region scope are properties of a rule.** They are not properties of the limiter. A design that sets them once for everything is wrong for some of its traffic by construction, and surfacing them per rule is most of what separates a staff answer here.

**The counters are a cache; the rules are the system.** Losing limit state costs one bounded burst. Losing the rule configuration means nobody knows what the limits were.

---

## 20. Canonical Prompts

These interview prompts are all this problem:

- Design a rate limiter for a public API.
- Design an API gateway, where limiting is one of its responsibilities.
- Design per-tenant quota enforcement for a SaaS product with paid tiers.
- Design protection for a login endpoint against credential stuffing.
- Design admission control in front of an expensive machine learning inference service.
- Design fair scheduling of a shared downstream dependency across internal services.
- Design abuse prevention for a signup or messaging endpoint.
- Design cost control for a GraphQL API where query cost varies by orders of magnitude.

The last two drift toward neighbouring problems. Abuse prevention beyond per-subject limits becomes bot detection. GraphQL cost control needs query complexity analysis before the limiter sees a cost. Say where the boundary is instead of stretching this design across it.

---

## 21. Drill Questions

<details><summary>You have five API replicas and a 100 requests/minute per-user limit. A user reports being allowed 500. What is the bug, and what is the fix that does not add a network call to every request?</summary>Per-replica in-process state, so each replica applies the full limit to its fifth of the traffic. The fix with no added call on the common path is to keep a local bucket sized to roughly limit/replicas as a prefilter and put the shared check behind it; traffic under the limit still pays one call, so the only way to avoid it entirely is quota leasing, where the replica spends a locally held slice. Section 3.5, phases 2 and 4.</details>

<details><summary>Why is GET then DECR wrong against a shared Redis, and why does adding a Redis transaction not fix it?</summary>Two callers can both read tokens=1 and both decrement. MULTI/EXEC makes the commands atomic as a group but cannot branch on a value read inside the same transaction, so the decision still happens on the client with a stale read. The fix is a server-side script, where the read, the branch, and the write are one unit. Section 3.5, phase 2.</details>

<details><summary>Your global 50,000 requests/second capacity rule is pinning one Redis node while the rest of the cluster is idle. Give two fixes and the error each introduces.</summary>Split the key into N subkeys each holding limit/N, which spreads writes and refuses clients hashing to an exhausted subkey while others hold tokens. Or lease slices of the global budget to gateways, which reduces writes to one call per lease and admits up to the outstanding lease total. Section 11.</details>

<details><summary>A rule refuses a client continuously. Every ten minutes that client gets a full burst through. Why?</summary>The TTL is refreshed only when a request is allowed, so the key expires under sustained denial and the next request initialises a full bucket. Refresh the TTL on the deny path too, and keep the TTL above the refill time. Section 3.5 and section 7.</details>

<details><summary>A request is governed by five rules and the fifth refuses it. The first four already charged a token. Is that a bug?</summary>Not for abuse protection: the over-charge only affects requests that were refused anyway, it is bounded by the rule count, and it errs toward throttling a client that is already over a limit. It is a bug for a paid quota, where a customer loses budget to unserved requests. Fix it by co-locating that rule's key with a hash tag so one script charges together, or by evaluating the paid quota last. Section 10.</details>

<details><summary>Which rules fail open and which fail closed, and what is wrong with answering "fail open" for all of them?</summary>General read endpoints fail open behind a local prefilter, so a limiter incident is not a site outage. Authentication, signup, payment, and OTP fail closed, because unlimited attempts cost more than a brief refusal. Contractual third-party limits fail closed. A single global answer is wrong for whichever half of the traffic it does not fit. Section 15.</details>

<details><summary>A client is at 10 requests per minute against a 100 per minute limit, and the backend pool is exhausted. What is missing?</summary>A concurrency limit. The rate limit bounds arrivals, and a few hundred slow requests within that rate can hold every connection. Add a lease-based concurrency limiter on the expensive endpoints with a lease TTL above the endpoint timeout, so a request that dies without releasing does not leak the slot permanently. Section 9.</details>

<details><summary>You need to add a 1,000 requests/minute per-tenant limit to a live API. What is the first step, and what number decides the limit?</summary>Deploy it in shadow mode, evaluating and logging without blocking, then read the shadow denials per tenant. The number that decides the limit is the distribution rather than the total: a limit that would refuse a few tenths of a percent spread across many tenants is ready, while one refusing a large share of a single tenant has the wrong value or the wrong subject. Section 13.</details>

<details><summary>Redis memory grows without bound while the active user count is flat. Name two causes and the control for each.</summary>Keys written without a TTL, fixed by setting PEXPIRE on every path. Or a rule building descriptors from an unbounded attribute such as a raw path or a client-supplied header, which also lets any caller mint keys at will; fix it with an allowlist of descriptor components, route templates rather than raw paths, and a per-rule cardinality budget with an alert. Section 14.</details>

<details><summary>Your limiter adds 3 ms at p99 normally. Redis degrades to 200 ms. What should every route's p99 do, and what makes that true?</summary>It should rise by the limiter's timeout, not by 200 ms, and then stop rising as the circuit breaker opens and requests fall through to the per-rule failure policy. That is only true if a timeout well inside the request budget and a breaker exist. Without them the limiter converts store latency into site-wide latency on every route. Section 14.</details>

### Mistakes that cost points

- Describing a limiter without saying where its state lives.
- Reading and then writing the counter instead of one atomic operation.
- Treating rate limiting as one counter per user, with no composition.
- Choosing fail-open or fail-closed once, globally.
- Claiming exact global limits across regions without naming their cost.
- Assuming consistent hashing solves a hot key.
- Omitting TTLs, then having no answer for memory growth.
- Trusting `X-Forwarded-For` as given.
- Conflating a rate limit with a concurrency limit.
- Shipping a new rule straight to full enforcement.

---

## 22. Quick Reference

| Section | The one thing it decides |
| --- | --- |
| 3. Sizing | Ops rate and latency bind; storage does not. Batch a request's rules into one call. |
| 3.5 Walkthrough | In-process bucket, then shared state with an atomic script, then regional limits plus leases, then operability. |
| 7. Key design | `rl:v1:{rule_id}:{descriptor_hash}`; TTL above `capacity / rate`; hash tags only for keys charged together. |
| 8. Architecture | Edge, gateway, local prefilter, rate limit service, store. Composed layers, not alternatives. |
| 9. Algorithms | Token bucket by default; sliding counter for trailing-window semantics; sliding log for low-rate security; concurrency limiter for work in flight. |
| 10. Composition | `AND` across rules, compiled per-route plans, cost units, counting subject separate from mitigation subject. |
| 11. Hot keys | Isolate a shard for exact limits, lease or split for the rest. |
| 12. Consistency | Atomic per key per shard; across regions choose leasing unless a rule needs an authority. |
| 13. Migration | Shadow, read the denials, internal tenants, ramp by percentage and region, roll back by version. |
| 15. Limits | Per-subject limits do not stop a distributed attack and do not give fairness under global pressure. |
| 17. Client contract | `Retry-After` computed from state, headers on every response, name the actionable rule. |

---

## 23. Related Notes

- [Redis as a distributed system](../04-storage/05-redis-as-a-distributed-system.md) for persistence, replication, cluster slot ownership, resharding, and hot-key behaviour in the store this design depends on.
- [Rate limiter LLD](../../lld/rate-limiter-lld.md) for class design, interfaces, and the algorithm implementations.

## 24. References And Further Reading

- [Hello Interview: Design a Distributed Rate Limiter](https://www.hellointerview.com/learn/system-design/problem-breakdowns/distributed-rate-limiter) for interview framing, gateway placement, and staff-level expectations.
- [Redis: token bucket rate limiter with Redis and Go](https://redis.io/docs/latest/develop/use-cases/rate-limiter/go/) for the atomic script pattern and distributed state.
- [Envoy: global rate limiting](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/other_features/global_rate_limiting.html) and [Envoy Gateway: rate limiting](https://gateway.envoyproxy.io/docs/concepts/rate-limiting/) for the descriptor protocol and the local-plus-global pattern.
- [Cloudflare: how we built rate limiting capable of scaling to millions of domains](https://blog.cloudflare.com/counting-things-a-lot-of-different-things/) for edge placement, per-location counting, and GCRA in production.
- [Cloudflare: advanced rate limiting](https://blog.cloudflare.com/advanced-rate-limiting/) for counting dimensions beyond IP and for separating the counting expression from the mitigation expression.
- [Stripe: rate limits](https://docs.stripe.com/rate-limits) for a production example of layered global, endpoint, resource, and concurrency limiters, plus backoff guidance.
- [GitHub: REST API rate limits](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api) for primary and secondary limits, point costs, concurrency limits, and client-facing headers.
- [IETF: RateLimit header fields for HTTP](https://datatracker.ietf.org/doc/draft-ietf-httpapi-ratelimit-headers/) for the standardised header spelling and semantics.
- [NGINX: limiting access to proxied HTTP resources](https://docs.nginx.com/nginx/admin-guide/security-controls/controlling-access-proxied-http/) for leaky-bucket behaviour at a gateway.
