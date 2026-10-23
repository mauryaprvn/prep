# Redis as a Distributed System

## Interview Positioning

The staff-level Redis answer is not "Redis is an in-memory cache."

The stronger answer is:

> Redis is a low-latency in-memory data structure server. In production it becomes a distributed system through sharding, replication, failover, persistence, client routing, memory management, and operational controls. Redis is excellent for tiny, latency-sensitive state, but every design must explicitly choose its consistency, durability, availability, and memory tradeoffs.

Use this note when an HLD discussion depends on Redis for caching, rate limiting, sessions, counters, leaderboards, queues, locks, feature flags, or ephemeral coordination.

## What Redis Is Good At

Redis works best when the workload has these properties:

- Small objects.
- Key-based access.
- High read/write volume.
- Tight latency budget.
- Data can be partitioned by key.
- Atomic updates are usually single-key or same-slot.
- Memory is bounded with TTLs, eviction, or explicit cleanup.

Common production uses:

| Use case | Why Redis fits | Main risk |
| --- | --- | --- |
| Cache-aside/read-through cache | Avoids repeated DB reads and keeps p99 low. | Cache stampede, stale data, hot keys, memory blowup. |
| Rate limiter | Atomic counters/token buckets with TTLs. | Hot global counters and correctness during failover. |
| Sessions/auth state | Fast lookup with expiration. | Durability and failover loss if sessions are critical. |
| Counters/leaderboards | Native numeric ops and sorted sets. | Big sorted sets, hot keys, and memory growth. |
| Feature flags/config cache | Low-latency reads with simple keys. | Staleness and propagation semantics. |
| Lightweight queues/streams | Lists and Streams support producer/consumer patterns. | Not a replacement for Kafka/Pulsar when durable ordered event log semantics are required. |
| Distributed locks | Single-key atomic set with expiry can coordinate short tasks. | Lock safety is subtle under partitions, pauses, and failover. |

Avoid Redis as the default choice when:

- You need complex ad hoc queries over large datasets.
- You need strict cross-key transactions across shards.
- You need billing-grade durability with near-zero data loss and Redis is the only system of record.
- Values are huge or unbounded.
- Traffic is dominated by one or a few hot keys.
- The workload is an analytical scan rather than key lookup.

## Progressive Walkthrough — From 1K Users to 200M

The rest of this note is dense with individual mechanisms (hash slots, Lua, AOF, hot keys, active-active). Before pulling them apart, walk one product from a Friday-night launch to a global rollout. Same product, four scales. Each phase states what we want, the simplest correct Redis design at that scale, and the *single thing that breaks* and forces the next phase. Every downstream section — sharding, replication, persistence, hot keys, multi-region — first appears here as the answer to a concrete pain.

> **Why Pixie Chat?** Same fictional company as the [distributed-rate-limiter](../10-problems/01-distributed-rate-limiter.md), [object-storage](../10-problems/08-object-storage.md), [ride-matching](../10-problems/04-ride-matching.md), and [notification-system](../10-problems/10-notification-system.md) walkthroughs — this time launching a group-chat product. Behind the scenes, **Pixie Chat** needs everything Redis is famous for: **caching** hot user/channel lookups, a **rate limiter** on the send API, a **session store** for auth tokens, **counters** for unread badges, and a **leaderboard** of trending channels. If you can defend Pixie Chat's Redis stack at 200M users, you can defend most Redis HLD prompts.

| Phase | Scale | Users | Peak RPS | New Problem | New Move |
| --- | --- | ---: | ---: | --- | --- |
| **1 — MVP** | Garage | 1K | ~50 | "reads hit Postgres every time; profile page is slow" | one Redis, cache-aside, TTL |
| **2 — First Wave** | Startup | 100K | ~5K | node restart evicts the cache; primary reboot kills the app | primary+replica, Sentinel, persistence choice, dedicated session cluster |
| **3 — Viral** | Product-market fit | 10M | ~100K | one Redis primary saturates; hot key on `#general` melts one shard | Redis Cluster (16,384 slots), Lua rate limiter, hash tags, hot-key mitigations |
| **4 — Global** | Scale-up | 200M | ~5M | one region can't serve Europe at 20 ms; a global counter can't shard | multi-region topology, sharded counters, quota leases, blast-radius isolation, active-active or DB-as-source |

### Phase 1 — Garage MVP (1K users, ~50 RPS)

**What we want.** A user opens a channel; we look up their profile and the channel metadata (name, description, last-active) and render. That is 2–4 Postgres round trips per page load. P50 needs to be under 100 ms; if Redis dies overnight we shrug and rely on Postgres.

**Simplest correct design.** A single Redis node on the same VM as the app (or a $10/mo managed instance). Cache-aside pattern: read Redis, on miss read Postgres, populate Redis with a 5-minute TTL. That is the entire Redis surface.

```mermaid
flowchart LR
    Client["Pixie Chat client"] --> App["App server (Go)"]
    App -->|"1. GET profile:42"| R[("Redis (single node)")]
    R -.->|"miss"| App
    App -->|"2. SELECT ... FROM users"| PG[("Postgres")]
    PG --> App
    App -->|"3. SETEX profile:42 300 {json}"| R
    App --> Client
```

**Why this is fine for now.** 1K users × 10 keys × 200 bytes ≈ 2 MB — fits in Redis's default memory. ~50 RPS fits one CPU core. Read-after-write on a single Redis node is trivially strong (single-threaded event loop, one shard).

**What breaks.**

1. **Restart empties the cache.** A deploy or kernel patch reboots the Redis process; every profile page hits Postgres for the next hour. At 50 RPS this is a hiccup — at 5K RPS it will topple Postgres.
2. **Node loss is data loss.** No replica means a disk crash takes both the cache and any *session tokens* we start putting there. As soon as any Redis key becomes user-facing state, "one node" is insufficient.
3. **No isolation.** Sessions, cache, rate-limit counters — all one keyspace, one eviction policy, one blast radius.

> **The lesson Phase 1 teaches.** "Redis in front of Postgres, cache-aside, TTL" is the *kernel* of every Redis deployment. What's missing is **survivability** (a replica so a reboot doesn't lose everything) and **workload isolation** (sessions ≠ cache ≠ rate-limit counters). Phase 2 fixes both.
>
> **→ Later sections that formalize this phase:** [`## Cache Patterns`](#cache-patterns) proves cache-aside is the correct default; [`## Low Latency Design`](#low-latency-design) sets the P99 budget.

### Phase 2 — First Wave (100K users, ~5K RPS)

**What we want.** Survive one node loss with no user-visible impact. Add a **login session store** (5-minute idle expiry) and a **rate limiter** (100 messages/min per user). Stay under 100 ms P99. If a background job resets Redis, the app should not fall over.

**New moves — three, each pointed at one Phase 1 pain.**

| Symptom | Move | Section that proves it |
| --- | --- | --- |
| Reboot empties cache; Postgres stampede | **Primary + replica** (async replication); replica warms from RDB snapshot on start | [`## Replication`](#replication), [`## Persistence Story`](#persistence-story) |
| Primary crash halts the app | **Sentinel** (3 sentinels, quorum=2) monitors, elects, and updates client's known primary | [`### Sentinel Failover`](#sentinel-failover) |
| Sessions & cache share an eviction policy | **Two clusters**: `cache-cluster` (allkeys-lru, no persistence) and `state-cluster` (noeviction, AOF everysec) for sessions + rate-limit counters | [`## Memory Management`](#memory-management) |

```mermaid
flowchart TB
    App["App tier (x4)"] -->|"cache reads/writes"| CachePrim[("cache-cluster primary")]
    App -->|"session + rate-limit"| StatePrim[("state-cluster primary")]
    CachePrim -->|"async"| CacheRep[("cache replica")]
    StatePrim -->|"async"| StateRep[("state replica")]
    StatePrim -.->|"AOF everysec"| Disk[("Disk (AOF + RDB)")]
    subgraph Sentinels["Sentinel quorum (3)"]
      S1["s1"]
      S2["s2"]
      S3["s3"]
    end
    Sentinels -.->|"monitor + promote"| CachePrim
    Sentinels -.->|"monitor + promote"| StatePrim
```

**The two clusters, and why.** This is the single most important design move at this phase.

| Cluster | Data | Eviction | Persistence | If lost | Why separated |
| --- | --- | --- | --- | --- | --- |
| `cache-cluster` | profiles, channel metadata, hot lookups | **allkeys-lru** | none | cold miss → Postgres | evictions are *expected*; a stampede is a caching problem |
| `state-cluster` | sessions, rate-limit tokens, unread counts | **noeviction** | **AOF everysec + RDB** | users logged out; limits reset | evictions here would silently log users out or bypass the limiter |

Junior designs put everything in one Redis. Staff designs **separate what may vanish from what must not** before scale forces the split.

**The atomic rate limiter — the pattern that survives to Phase 4.** Do not do `GET → compute → SET`; two concurrent requests race and both pass. Use Lua for a single atomic script:

```lua
-- KEYS[1] = "rl:user:42:msg", ARGV[1] = now_ms, ARGV[2] = window_ms, ARGV[3] = limit
local count = redis.call("INCR", KEYS[1])
if count == 1 then redis.call("PEXPIRE", KEYS[1], ARGV[2]) end
if count > tonumber(ARGV[3]) then return {0, count} end
return {1, count}
```

One command, atomic on the shard's event loop. This *is* the "server-side atomic mutation with TTL" that makes Redis the standard rate-limit substrate.

**Why this works for 100K users.** ~5K RPS × ~1 KB values ≈ 5 MB/s of network — one gigabit link handles it 20×. Two clusters × two nodes each × ~4 GB RAM = ~$300/mo. Sentinel failover is 5–30 s of degraded writes, acceptable for a chat product.

**What breaks.**

1. **One primary caps writes.** At 5K RPS we're fine; at 100K RPS the single-threaded event loop saturates.
2. **Sequential/global keys emerge.** As channels grow, `channel:general:members` becomes a set of 500K users — a **big key**. And `counter:trending:global` becomes a **hot key** — every impression increments the same integer, all requests hit one shard.
3. **The rate-limit key `rl:api:/v1/send` is one string on one shard.** As soon as `/v1/send` accepts 20K RPS, that shard burns.
4. **Session cluster fills up.** noeviction + AOF works until 100M keys × 200 bytes = 20 GB, which won't fit one node's RAM.

> **The lesson Phase 2 teaches.** Replication buys survivability cheaply. Sentinel automates failover for a *single* dataset. Splitting cache from state is free correctness. But the moment one key becomes hot or the dataset outgrows one primary, no amount of replication saves you — you need to *shard*. Phase 3 introduces Redis Cluster.
>
> **→ Later sections that formalize this phase:** [`## Persistence Story`](#persistence-story) (why AOF everysec, not always), [`### Sentinel Failover`](#sentinel-failover) (why quorum is odd), [`## Memory Management`](#memory-management) (why separate clusters).

### Phase 3 — Viral (10M users, ~100K RPS)

**What we want.** Sustain 100K RPS across the API, most of which touches Redis (rate limit + session + cache + counter). Contain hot keys before they contain us. Keep P99 under 20 ms. Support atomic multi-key ops for "delete user + all their sessions".

**New moves — six of them, each pointed at one symptom of Phase 2.**

| Symptom | Move | Section that proves it |
| --- | --- | --- |
| One primary at write ceiling | **Redis Cluster**: 16,384 hash slots across N primaries; each primary owns a slot range and has its own replica; failover votes are per-primary quorum | [`## Sharding And Hash Slots`](#sharding-and-hash-slots), [`### Redis Cluster Failover`](#redis-cluster-failover) |
| Client doesn't know where to send `GET k` | **Cluster-aware client**: caches `slot → node` map; follows `MOVED`/`ASK` redirects; refreshes on resharding | [`## Client Routing`](#client-routing) |
| Need `MULTI/EXEC` across a user's keys | **Hash tags**: `session:{user:42}:token`, `session:{user:42}:refresh` share a slot via `{user:42}` | [`### Hash Tags`](#hash-tags) |
| `counter:trending:global` melts one shard | **Sharded counter**: `counter:trending:global:0..63` across many keys; sum in background | [`### Mitigate Write Hot Keys`](#mitigate-write-hot-keys) |
| `homepage:config` read by every user | **Local in-process cache + N read-replicas of the value key** (`homepage:config:0..7`) | [`### Mitigate Read Hot Keys`](#mitigate-read-hot-keys) |
| `channel:general:members` big-key latency | **Split by page**: `channel:general:members:page:0..N`; use `SSCAN`, never `SMEMBERS` on the hot path | [`## Big Keys`](#big-keys) |

```mermaid
flowchart TB
    Client["Pixie Chat client"] --> LB["Cluster-aware smart client"]
    LB -->|"slot map (cached)"| SlotMap["16,384 slots -> primaries"]
    LB -->|"CRC16(k) % 16384 = slot 1282 -> A"| PA[("Primary A -- slots 0..5460")]
    LB -->|"slot 9911 -> B"| PB[("Primary B -- slots 5461..10922")]
    LB -->|"slot 14200 -> C"| PC[("Primary C -- slots 10923..16383")]
    PA -->|"async"| RA[("Replica A1 (other AZ)")]
    PB -->|"async"| RB[("Replica B1 (other AZ)")]
    PC -->|"async"| RC[("Replica C1 (other AZ)")]
    PA -.->|"MOVED reply on wrong shard"| LB
    subgraph HotFixes["Hot-key mitigations"]
      direction LR
      SC["sharded counter: counter:trending:global:0..63"]
      RR["read-replica keys: homepage:config:0..7"]
      LC["local L1 cache (2 s TTL)"]
    end
```

**The atomic multi-key trick.** Rate-limit tokens for a single user must be atomic across sub-limits (`per-minute`, `per-day`, `burst-bucket`). Naming them:

```text
rl:{user:42}:min
rl:{user:42}:day
rl:{user:42}:burst
```

All three keys hash to the same slot because Redis Cluster hashes **only what's inside `{ }`**. One Lua script atomically reads, refills, and decrements all three. **Rule: the `{ }` becomes hot if you overuse it.** Never `{global}`; never `{shard}`. Group only *what must be atomic together*.

**The hot-key playbook, worked example.** Say `counter:trending:global` receives 200K INCRs/sec — twice one shard's ceiling. Two dimensions of fix:

- **Read hot** (feed reads it 1M/sec): local cache with 1–2 s TTL + `counter:trending:global:replica:0..7` (write to all 8; readers hit a random one) → each replica takes ~125K reads/sec.
- **Write hot** (200K INCRs/sec): shard the counter into `counter:trending:global:shard:0..63`. Each `INCR` picks a random shard; a background job SUMs the 64 shards every 10 s and stores the total under `counter:trending:global:total` (approximate, but bounded stale). The counter is no longer *exact at request time* — a product tradeoff that must be explicit.

**Why this holds at 10M users.** 6 primaries × 16 GB = 96 GB RAM; slot map ~16 KB per client; failover budgeted at <30 s. `MOVED` redirects during resharding cost one extra RTT per stale slot — clients refresh their map and it heals. Rate-limit shard split absorbs the `/v1/send` traffic.

**What breaks.**

1. **Europe reads over a transatlantic link.** London → us-east-1 is 80 ms RTT. Even a 1 ms Redis GET becomes 82 ms wall clock. Regional Redis is now mandatory.
2. **A single deploy of a bad Lua script can freeze every shard for seconds.** Blast radius = the whole cluster. A per-workload split (limits vs sessions vs cache) is no longer optional.
3. **The sharded counter's approximate total is fine for "trending"** but not for **quota** (e.g., "1M free API calls per month"). Approximation can't defend a contractual limit; we need **quota leasing** — an authoritative shard hands out 1000-request leases to app servers, who deplete locally and refill.
4. **AOF fork under load** on the busiest shard causes 200 ms latency spikes every rewrite. Persistence tuning is now a P99 concern.

> **The lesson Phase 3 teaches.** Redis Cluster shards the *keyspace*, not any individual key — so the two enemies that survive sharding are the **hot key** and the **big key**, and the fixes for both are data-model changes, not infra. And every shared cluster has an implicit *blast radius*: one bad script, one bad key design, one bad deploy affects every workload sharing that cluster. Phase 4 attacks both.
>
> **→ Later sections that formalize this phase:** [`## Sharding And Hash Slots`](#sharding-and-hash-slots), [`## Hot Keys`](#hot-keys), [`## Big Keys`](#big-keys), [`## Rate Limiter Pattern`](#rate-limiter-pattern), [`## Consistency Model`](#consistency-model).

### Phase 4 — Global Scale (200M users, ~5M RPS, multi-region)

**What we want.** Sub-20 ms P99 in every continent. Survive a full region loss. A single bad script or bad tenant cannot take down the fleet. Exact global quotas (contractual limits) must be defended — approximate is no longer acceptable. And every mechanism must degrade gracefully when a piece fails.

**New moves — each engineered against a Phase 3 break.**

| Break | Engineered Response | Section |
| --- | --- | --- |
| Transatlantic latency | **Regional Redis Clusters** with **home-region routing** by user/tenant; cross-region async replication for warm standby | [`## Multi-Region Redis`](#multi-region-redis) |
| Cluster blast radius = whole product | **Workload-isolated clusters**: `rate-limit-cluster`, `session-cluster`, `cache-cluster`, `queue-cluster`, `feature-flag-cluster` — each with independent capacity, SLO, and eviction policy | [`## Memory Management`](#memory-management), [`### Cache Vs System Of Record`](#cache-vs-system-of-record) |
| Contractual global quota, approximate not OK | **Quota leasing**: one authoritative shard owns the counter; gateways lease 1000-req chunks, deplete locally, refill; bounded overshoot ≤ lease size | [`### Mitigate Hot Global Rate Limits`](#mitigate-hot-global-rate-limits) |
| Region loss = data loss on non-cache | **DB-as-source-of-truth pattern**: durable DB (Spanner/CockroachDB) holds the truth; regional Redis clusters are per-region derived caches, refilled from CDC | [`## Multi-Region Redis`](#multi-region-redis) |
| AOF fork spikes P99 | **Persistence isolation**: put persistence on replicas only; primaries stay latency-clean; RDB from replica → S3 for backup | [`## Persistence Story`](#persistence-story) |
| One bad Lua script kills the shard | **Script budgets + slowlog alerts + kill switches** per workload; scripts version-pinned; feature-flagged rollout | [`## Observability`](#observability) |
| Deploy connection storm | **Proxy tier** (Envoy/Twemproxy) in front to bound client connections; jittered client reconnects | [`## Client Routing`](#client-routing) |

```mermaid
flowchart TB
    subgraph US["us-east-1 (primary for US users)"]
      direction TB
      GWU["Gateway (owns lease)"]
      RLU[("rate-limit-cluster")]
      SU[("session-cluster")]
      CU[("cache-cluster")]
      QU[("queue-cluster")]
      GWU --> RLU
      GWU --> SU
      GWU --> CU
      GWU --> QU
    end
    subgraph EU["eu-west-1 (primary for EU users)"]
      direction TB
      GWE["Gateway"]
      RLE[("rate-limit-cluster")]
      SE[("session-cluster")]
      CE[("cache-cluster")]
      QE[("queue-cluster")]
      GWE --> RLE
      GWE --> SE
      GWE --> CE
      GWE --> QE
    end
    subgraph AUTH["Global Authority (Spanner/CockroachDB)"]
      DB[("Durable DB (source of truth)")]
      QA[("quota authority (1 shard)")]
    end
    RLU -.->|"lease 1000 tokens"| QA
    RLE -.->|"lease 1000 tokens"| QA
    CU -.->|"CDC refill"| DB
    CE -.->|"CDC refill"| DB
    SU -.->|"async replicate"| SE
    SE -.->|"async replicate"| SU
    Client_US["US user"] --> GWU
    Client_EU["EU user"] --> GWE
    Client_US -.->|"failover"| GWE
```

**Where the guarantees come from, written out.**

- **Latency**: users are pinned to their home region by consistent-hashing on `user_id`; ~5 ms Redis GET locally instead of 80 ms across an ocean.
- **Survivability**: DB owns the truth. Session-cluster async replicates cross-region so a region loss = users re-authenticate at worst, not lost sessions.
- **Exactness for contractual limits**: quota authority is one Redis shard globally; gateways lease `min(1000, remaining/N_gateways)` tokens at a time; overshoot bounded by *sum of active leases* — a defensible number in a compliance conversation.
- **Blast-radius bound**: a bad Lua deploy to `rate-limit-cluster` never touches `session-cluster`. A memory blowup in `cache-cluster` doesn't evict user sessions. Independent SLOs, independent runbooks, independent oncall rotation.

**The two nuances staff candidates name.**

1. **Active-active Redis exists but conflict resolution is not free.** CRDT-based active-active Redis products auto-merge writes, but only for data types where merge semantics fit (counters yes, arbitrary JSON no). Prefer *async replicate + home-region routing* until the product truly requires cross-region writes on the same key.
2. **Regional Redis is a derived cache, not a global truth.** Any correctness-sensitive value (subscription tier, quota, ban list) reads through the DB or through the quota authority; Redis accelerates but never *is* the answer.

> **The lesson Phase 4 teaches.** At global scale, Redis is a **latency substrate under a durable authority** — not a database. The four levers that turn Phase 3's cluster into an *actual* 200M-user platform are **workload isolation, home-region routing, quota leasing, and DB-as-source-of-truth**. Everything in [`## Multi-Region Redis`](#multi-region-redis) and [`## Design Recipes`](#design-recipes) is one of those four.

### Carrying it forward

If you take only one picture from this walkthrough into the rest of the note, take this:

```text
Phase 1: one Redis + cache-aside                    → Phase 2: primary+replica + Sentinel + split cache/state
Phase 2: single-primary ceiling + hot keys emerging → Phase 3: Redis Cluster + hash tags + hot/big-key playbook + Lua
Phase 3: shared cluster blast radius + region latency → Phase 4: workload-isolated clusters + regional Redis + quota leases + DB as truth
```

Each arrow is one section in the rest of this note. The progression also gives you a clean interview answer to "walk me through your Redis design": **start at Phase 1, justify each move by what broke, and you arrive at Phase 4 without having memorized it.**

---

## Staff-Level Requirements

### Functional

- Store and retrieve values by key.
- Support data structures such as strings, hashes, sets, sorted sets, lists, streams, and bitmaps.
- Expire keys with TTL.
- Perform atomic increments, counters, and conditional updates.
- Route requests across shards.
- Replicate data to survive node failure.
- Optionally persist data to disk for restart or disaster recovery.

### Non-Functional

| Requirement | Staff-level framing |
| --- | --- |
| Low latency | Keep common operations in memory, local to the region, with minimal network round trips. |
| High throughput | Spread many independent keys across shards; pipeline/batch when possible. |
| Availability | Use replicas, failover, client retries, and degraded-mode behavior. |
| Consistency | Be explicit: primary commands are serialized per shard, replicas are asynchronous, failover can lose acknowledged writes. |
| Durability | Choose no persistence, RDB, AOF, or hybrid based on RPO/RTO and whether Redis is cache or source-of-truth. |
| Bounded memory | TTLs, eviction policy, key design, value size limits, and memory monitoring are part of the design. |
| Operability | Monitor latency, memory, evictions, hot keys, slow commands, replication lag, failovers, and client errors. |

## Core Architecture

```mermaid
flowchart LR
    App[Application services] --> Client[Redis client / proxy]
    Client --> SlotMap[Cluster slot map / routing]
    SlotMap --> P1[Primary shard 1]
    SlotMap --> P2[Primary shard 2]
    SlotMap --> P3[Primary shard 3]

    P1 --> R1[Replica 1A]
    P2 --> R2[Replica 2A]
    P3 --> R3[Replica 3A]

    P1 --> D1[(AOF/RDB disk)]
    P2 --> D2[(AOF/RDB disk)]
    P3 --> D3[(AOF/RDB disk)]

    Monitor[Monitoring / alerting] --> P1
    Monitor --> P2
    Monitor --> P3
```

Request flow:

1. Application asks the Redis client for a key.
2. Cluster-aware client maps the key to a hash slot.
3. Client sends the command to the primary that owns the slot.
4. Primary executes the command in its event loop.
5. Primary replies to the client and asynchronously replicates to replicas.
6. Persistence layer writes snapshots or append-only records depending on configuration.

The main HLD point:

> Redis Cluster scales by distributing keys, not by making one key infinitely scalable.

## Deployment Models

| Model | What it gives | When to use |
| --- | --- | --- |
| Single Redis node | Simplest, fastest local setup. | Dev, tests, tiny non-critical workloads. |
| Primary + replica | Read scaling and failover target. | Small production cache with one shard. |
| Sentinel-managed Redis | Monitoring, leader election, automatic failover for non-cluster deployments. | One logical dataset that fits on one primary. |
| Redis Cluster | Horizontal sharding plus replication/failover. | Large production workloads with many keys. |
| Client-side sharding/proxy | Application or proxy distributes keys across independent Redis nodes. | Legacy systems, special routing, or teams that want custom control. |
| Managed Redis | Provider handles nodes, failover, patching, backups, metrics. | Most product teams unless Redis operations are core competency. |

Staff nuance:

- Sentinel gives high availability for a single shard; it does not shard data.
- Redis Cluster shards data; it also has its own failover model.
- Managed Redis often hides control-plane complexity, but the application still owns key design, hot-key risk, durability choice, and fallback behavior.

## Sharding And Hash Slots

> **From the walkthrough:** Phase 2 hits the single-primary write ceiling and the emerging hot key. This section is the mechanism Phase 3 reaches for — 16,384 slots so the cluster can move *some* slots to a new node instead of rebalancing every key. See also [Consistent Hashing](../../markdown/system-design/data-structures-for-scale/consistent-hashing.md) for how this differs from the ring approach.

Redis Cluster uses hash-slot sharding, not classic consistent hashing.

Redis Cluster partitions the keyspace into 16,384 hash slots. Each primary node owns a subset of slots. A key maps to one slot, and the slot maps to one primary.

```text
key -> CRC16(key) % 16384 -> slot -> primary node
```

Example:

```text
user:1:profile -> slot 1282 -> primary A
user:2:profile -> slot 9911 -> primary B
user:3:profile -> slot 4420 -> primary C
```

The key idea is that Redis does not hash a key directly to a node. It hashes the key to a fixed slot number, then the cluster maps that slot to a node.

```text
classic consistent hashing:
  key -> hash ring position -> node

Redis Cluster:
  key -> one of 16,384 slots -> node that currently owns that slot
```

This slot layer makes rebalancing easier to reason about. When a new primary is added, Redis can move specific slots from old nodes to the new node.

```text
before:
  node A owns slots 0-5000
  node B owns slots 5001-10000
  node C owns slots 10001-16383

after adding node D:
  move some slots from A/B/C to D
```

The keys inside moved slots migrate with those slots. Clients learn the new `slot -> node` mapping and route future commands to the right primary.

Interview phrasing:

> Redis Cluster uses hash-slot based sharding. It hashes each key with CRC16 into one of 16,384 slots, and each primary owns a subset of slots. This is different from classic consistent hashing, although both distribute keys across nodes.

Why this satisfies scale:

- Millions of independent keys spread across primaries.
- Adding nodes lets the cluster move slots to new primaries.
- Clients can route directly to the right node after learning the slot map.

What it does not solve:

- One hot key still maps to one slot and one primary.
- Multi-key operations across different slots are restricted.
- Rebalancing slots moves data and can affect latency if done carelessly.

### Cluster Membership Vs Slot Replication

Redis Cluster membership is across all Redis nodes in the cluster, not just the nodes that hold a particular slot.

Important distinction:

```text
Cluster membership != failover voting quorum
```

- Cluster membership includes primaries and replicas.
- Failover voting quorum is based on primary nodes.
- Replicas are cluster members and can become failover candidates, but they do not count as voting primaries for quorum.

Example topology:

```text
All nodes are cluster members:
  A, A1, B, B1, C, C1

Node    Role      Owns slots       Replicates
----    ----      ----------       ----------
A       primary   0-5000           -
A1      replica   -                A

B       primary   5001-10000       -
B1      replica   -                B

C       primary   10001-16383      -
C1      replica   -                C
```

Read this as:

- `A`, `B`, and `C` are primaries. Each owns a subset of the 16,384 hash slots.
- `A1` is a replica of `A`, so it copies all data for slots `0-5000`.
- `B1` is a replica of `B`, so it copies all data for slots `5001-10000`.
- `C1` is a replica of `C`, so it copies all data for slots `10001-16383`.

A replica normally follows one primary node and copies that primary's whole dataset. It is not usually "replica for slot 10 from A and replica for slot 9000 from B." Redis Cluster is organized around primary nodes and their replicas, not independent replica groups per individual slot.

Also, a node's role is normally:

```text
primary node -> owns some hash slots
replica node -> replicates one primary node
```

A node is not typically primary for one group of slots and replica for another group at the same time in the standard Redis Cluster role model.

Mental model:

```text
Data plane:
  each primary owns slots
  each replica copies one primary's slots

Control plane:
  all primaries participate in cluster-wide membership and failover decisions
```

So Redis Cluster is not a collection of independent Raft groups per slot. It is one cluster-wide membership system with many slot owners. Replicas provide data copies for a primary, while primaries across the cluster vote on ownership changes.

### Hash Tags

Redis Cluster supports hash tags. The substring inside `{...}` decides the slot.

```text
cart:{user42}:items
cart:{user42}:total
cart:{user42}:coupon
```

These keys live in the same slot, so same-slot multi-key operations become possible.

Use hash tags carefully:

- Good: co-locate a small set of keys that must be updated together.
- Bad: put too many keys under the same tag, such as `{global}`, and create a hot slot.

## Client Routing

In Redis Cluster, the client should be cluster-aware:

- It keeps a map of hash slots to nodes.
- It sends commands directly to the node that owns the slot.
- If the cluster replies `MOVED`, the client refreshes its slot map.
- During resharding, the client may receive temporary redirects and retry safely.

Alternative: use a proxy such as Twemproxy, Envoy-based Redis proxying, or a managed service endpoint.

Tradeoff:

- Cluster-aware clients avoid an extra network hop and understand redirects.
- Proxies centralize routing and reduce connection explosion, but add another moving part and may limit Redis feature support.

## Execution Model

Each Redis shard is best understood as a single-threaded command executor over in-memory data. Modern Redis can use extra threads for networking or background work, but command execution on a shard is still serialized enough that one slow command can hurt others.

Implications:

- Single commands are atomic on one shard.
- Lua scripts are atomic on one shard.
- Slow commands block other commands on that shard.
- Big keys and long scripts create p99 latency spikes.
- Horizontal scale comes from more shards and better key distribution, not from parallelizing one key.

Use command complexity as part of HLD:

```text
GET small value        good
INCR counter          good
ZADD/ZRANGE bounded   good if set size is controlled
HGETALL huge hash      dangerous
KEYS *                dangerous in production
long Lua loop          dangerous
```

## Replication

> **From the walkthrough:** Phase 1 lost the whole cache on reboot. Phase 2 added a replica so a primary reboot is a failover, not a stampede. This section is what "replica" really costs — asynchronous, so an ack'd write can vanish under failover.

Redis replication is primary-to-replica. The primary accepts writes and streams changes to replicas.

Important behavior:

- Replication is asynchronous by default.
- A replica can serve reads, but those reads may be stale.
- If a primary fails before a write reaches a replica, that write can be lost after failover.
- Partial resynchronization reduces full-copy cost after short network issues.

Staff-level answer:

> Redis replication improves availability and read scalability, but it does not make writes strongly durable by default.

Use replicas for:

- Failover targets.
- Read-heavy workloads that tolerate staleness.
- Backups or analytics off the request path.

Be careful with:

- Read-after-write requirements.
- Counters and rate limiters read from replicas.
- Locks read from replicas.
- Any path that assumes a write acknowledged by the primary must survive failover.

## Failover

### Redis Cluster Failover

Redis Cluster can promote a replica when a primary fails. The cluster needs enough healthy primary nodes to agree on failure and promote a replacement.

If there are `N` primaries, failover authorization requires a primary-node majority:

```text
quorum = floor(N / 2) + 1
```

Example:

```text
Primaries: A, B, C
Replicas:  A1, B1, C1

Cluster members = 6
Voting primaries = 3
Failover quorum = floor(3 / 2) + 1 = 2
```

So if `A` fails, `A1` is a candidate to replace `A`, but the vote count is based on primaries such as `B` and `C`, not all six nodes.

This can feel surprising because the other primaries do not hold the failed primary's data. They are not voting on the contents of the failed slots. They are voting on cluster configuration: whether the old primary is considered failed and whether one of its replicas may take ownership of those slots.

```text
Replicas of failed primary:
  provide the candidate data copy
  Redis prefers eligible/fresher replicas

Healthy primaries across the cluster:
  provide cluster-wide failover authority
  vote so only one replica gets ownership in a failover epoch
```

This separates the data plane from the control plane:

```text
Replica A1 knows Primary A's data.
Primaries B and C help decide whether A1 may own A's slots.
```

Design points:

- Place primaries and replicas across availability zones.
- Avoid putting a primary and its replica on the same host/rack/AZ.
- Ensure clients handle reconnects and redirects.
- Add jittered retries and timeouts so failover does not cause a request storm.

Failure mode:

```text
client writes to primary
primary acknowledges
primary dies before replica receives write
replica is promoted
acknowledged write may be missing
```

That is acceptable for caches and many rate limiters. It may be unacceptable for money movement, inventory, or legal audit records.

### Sentinel Failover

Redis Sentinel is used with non-cluster Redis deployments. Sentinels monitor primaries and replicas, decide when a primary is down, elect a new primary, and notify clients.

Use Sentinel when:

- The dataset fits on one primary.
- You need automatic failover but not sharding.

Use Redis Cluster when:

- Dataset or throughput needs horizontal sharding.

## Consistency Model

### Within One Primary

Redis serializes commands on one shard. This means:

- `INCR key` is atomic.
- `SET key value NX EX 10` is atomic.
- Lua script updates are atomic while the script runs.
- Transactions with `MULTI/EXEC` execute as a serialized batch.

This is why Redis is attractive for rate limiters, counters, and short-lived coordination.

### Across Replicas

Replicas are eventually consistent with the primary.

If the application reads from replicas:

- Reads can be stale.
- A just-written value may not appear yet.
- After failover, a promoted replica may not have the latest acknowledged writes.

### Across Shards

Redis Cluster does not provide general distributed transactions across slots.

If you need atomic multi-key operations:

- Keep keys in the same hash slot with a hash tag.
- Keep the operation bounded and small.
- Or move the transaction to a database designed for cross-partition consistency.

Staff phrasing:

> Redis gives strong atomicity for one key or one slot, not arbitrary distributed serializability across the whole cluster.

## Persistence Story

Redis can run with no persistence, RDB snapshots, AOF, or both. The right answer depends on whether Redis is a cache, derived state store, or primary state store.

### No Persistence

Use when Redis is purely a cache and all data can be rebuilt from a source of truth.

Pros:

- Fast restarts.
- No disk write overhead.
- Simple failure model: cache loss is expected.

Cons:

- Full cache cold start after restart.
- Downstream database may be hit by a thundering herd.

Mitigations:

- Warm cache gradually.
- Use request coalescing.
- Add jittered TTLs.
- Protect the source database with circuit breakers and fallbacks.

### RDB Snapshots

RDB creates point-in-time snapshots.

Pros:

- Compact backup file.
- Good for disaster recovery and warm restart.
- Lower continuous write overhead than always-fsync AOF.

Cons:

- Can lose writes since the last snapshot.
- Forking and copy-on-write during snapshot can affect memory and latency.

Use when:

- Losing several minutes of Redis state is acceptable.
- You want periodic backups for cache warmup or derived state.

### AOF

AOF logs write commands to disk. It can be configured with different fsync policies.

Common policies:

```text
appendfsync always    strongest but slowest
appendfsync everysec  common compromise, around one second of data at risk
appendfsync no        fastest but depends on OS flush behavior
```

Pros:

- Better recovery point than snapshots.
- Human-readable-ish command log before rewrite.
- Useful when Redis stores important but not absolutely critical state.

Cons:

- More disk IO.
- AOF rewrite needs operational headroom.
- Still not the same as a consensus-backed transactional database.

### RDB + AOF

Common production choice for persistent Redis:

- RDB gives compact base snapshots.
- AOF gives more recent operation replay.

Design requirements:

- Define RPO: how much data can be lost.
- Define RTO: how long recovery can take.
- Test restore regularly.
- Monitor AOF rewrite, disk space, fork latency, and replication lag.

### Cache Vs System Of Record

For staff-level interviews, say this clearly:

> Redis persistence can make Redis recoverable, but it does not automatically make Redis the right primary database for critical records.

Use Redis as source of truth only when:

- Data model is key-based.
- RPO/RTO are explicitly accepted.
- Persistence, backups, failover, and restore drills are part of the design.
- You understand asynchronous replication data-loss windows.
- The business can tolerate Redis's consistency model.

For orders, payments, inventory, legal audit logs, or billing ledgers, use a durable database as source of truth and Redis as cache, accelerator, counter, or derived index.

## Low Latency Design

Redis helps latency because data is in memory and commands are small. The system still needs careful design.

Good practices:

- Keep Redis in the same region as callers.
- Use persistent connections and bounded connection pools.
- Pipeline independent commands.
- Use `MGET`/batched APIs when keys are on the same shard or the client can parallelize.
- Store compact values.
- Keep values below a known size budget.
- Avoid slow commands on the request path.
- Prefer `SCAN` over `KEYS`, and keep scanning off critical paths.
- Use timeouts shorter than the caller's SLA.

Latency killers:

- Big keys.
- `HGETALL` on huge hashes.
- Long `ZRANGE`/`LRANGE` responses.
- Large Lua scripts.
- Fork pressure from persistence under memory pressure.
- Eviction storms.
- Connection storms during deploys or failover.
- Cross-region Redis calls.

Interview p99 answer:

> The median Redis command may be sub-millisecond, but p99 is controlled by network hops, command size, key distribution, persistence side effects, failover, and client behavior.

## Throughput And Scaling

Redis Cluster scales throughput when keys are well distributed.

Scaling levers:

| Lever | Helps | Watch out |
| --- | --- | --- |
| Add shards | More write capacity for independent keys. | Resharding, slot balance, more operations complexity. |
| Add replicas | More stale-read capacity and failover targets. | Replication lag and read-after-write issues. |
| Pipeline commands | Reduces round-trip overhead. | Can increase tail latency if batches are too large. |
| Compress/pack values | Reduces memory and network bytes. | CPU cost and complexity. |
| Client-side caching/local cache | Removes repeated Redis reads. | Invalidation and staleness. |
| Dedicated clusters by workload | Isolates blast radius. | More operational overhead. |
| Proxies | Reduce client connections and centralize routing. | Extra hop and feature compatibility. |

Capacity planning checklist:

- Peak RPS by command type.
- Read/write ratio.
- Average and p99 value size.
- Key cardinality.
- Hot key distribution.
- Memory overhead, not just payload size.
- Replication factor.
- Persistence mode.
- Network bandwidth.
- Failover headroom.

## Hot Keys

> **From the walkthrough:** Phase 3's `counter:trending:global` melts one shard because 16,384-slot sharding shards the *keyspace*, not any individual key. The two-dimensional playbook below — split read fan-out, split write fan-out — is what Phase 3 uses to survive Pixie Chat going viral.

A hot key is a key that receives disproportionate traffic.

Examples:

```text
homepage:config
global:rate_limit:/search
celebrity:user:profile
flash_sale:inventory:item123
leaderboard:global
```

Why it hurts:

- One key maps to one shard.
- One shard's event loop must process all commands for that key.
- Replicas help reads only if stale reads are acceptable.
- Writes to one hot key cannot be distributed without changing the data model.

### Detect Hot Keys

Use:

- Redis latency and command stats.
- Top key sampling through the application.
- `SLOWLOG` for slow operations.
- Keyspace sampling in non-critical tooling.
- Per-key metrics in the service layer for known logical keys.
- Provider hot-key diagnostics if using managed Redis.

Do not run expensive scans on the production request path.

### Mitigate Read Hot Keys

Options:

- Local in-process cache with short TTL.
- CDN/edge cache for public values.
- Request coalescing: one miss triggers one Redis fetch while others wait.
- Read replicas if staleness is acceptable.
- Duplicate the value across N keys and randomly read one.

Example:

```text
homepage:config:replica:0
homepage:config:replica:1
homepage:config:replica:2
homepage:config:replica:3
```

The write path updates all replicas. Reads spread across them.

Tradeoff:

- Read load spreads.
- Writes become more expensive.
- Readers can see temporarily inconsistent copies.

### Mitigate Write Hot Keys

Options:

- Sharded counters.
- Quota leasing.
- Dedicated shard.
- Batch writes.
- Move aggregation off the request path.
- Change the product semantics to avoid one global mutable value.

Sharded counter example:

```text
counter:video123:shard:0
counter:video123:shard:1
...
counter:video123:shard:63
```

Each request increments one shard. A background job sums shards for the exact total.

Tradeoff:

- Write throughput scales.
- Reads are approximate or require summing many shards.
- The counter is no longer a single exact value at request time.

### Mitigate Hot Global Rate Limits

Use one of these:

- Dedicated authoritative shard for exact global limit.
- Quota leasing to app servers or gateways for bounded overshoot.
- Split global limit into regional or tenant-level budgets.
- Local prefilter to protect Redis before exact global check.
- N sub-buckets for approximate global limiting.

Staff answer:

> If the limit is contractual, preserve exactness with one authority or bounded leases. If the limit is for overload protection, approximate sharding is often acceptable.

## Big Keys

A big key stores too much data under one Redis key.

Examples:

```text
hash:user_events:42 with millions of fields
set:all_active_users with tens of millions of members
string:large_json_blob:tenant with multi-MB values
```

Problems:

- Slow network transfer.
- Slow deletion.
- Memory fragmentation.
- Latency spikes for commands touching the whole object.
- Replication and persistence overhead.

Mitigations:

- Split big keys by time, tenant, shard, or page.
- Use bounded lists/sets with trimming.
- Store large blobs in object storage or a database, not Redis.
- Use `UNLINK` instead of blocking delete when appropriate.
- Avoid full-object reads such as huge `HGETALL`.
- Track object size in application metrics.

## Memory Management

> **From the walkthrough:** Phase 2's single most important move was splitting cache from state so that "evictions are expected" (cache) and "evictions silently log users out" (sessions) never share a policy. Phase 4 fully generalizes this — one cluster per workload — because the blast radius of *any* memory misconfiguration is the whole cluster.

Memory is Redis's product surface. Treat it as a first-class requirement.

Controls:

- `maxmemory` limit.
- Eviction policy.
- TTLs on ephemeral keys.
- Compact value encoding.
- Key cardinality limits.
- Separate clusters for workloads with different eviction tolerance.

Eviction policies matter:

| Policy family | Meaning | Use when |
| --- | --- | --- |
| noeviction | Return errors when memory is full. | Data must not disappear silently. |
| allkeys-lru/lfu | Evict from all keys based on recency/frequency. | General cache. |
| volatile-lru/lfu | Evict only keys with TTL. | Mixed persistent and cache data. |
| volatile-ttl | Evict keys closest to expiry. | TTL-driven cache semantics. |
| allkeys-random/volatile-random | Random eviction. | Rarely the best default. |

Staff-level point:

> If Redis stores both cache data and important state in the same cluster, eviction policy becomes a correctness risk.

Prefer separate clusters:

```text
cache cluster      -> eviction allowed
rate limit cluster -> TTL cleanup, no silent eviction if it weakens enforcement
session cluster    -> persistence and eviction policy chosen for user experience
```

## Cache Patterns

### Cache-Aside

```text
read:
  value = redis.get(key)
  if miss:
    value = database.get(id)
    redis.set(key, value, ttl)
  return value

write:
  database.update(id, value)
  redis.del(key)
```

Pros:

- Simple.
- Redis can be lost and rebuilt.
- Application controls cache semantics.

Cons:

- Miss path hits database.
- Concurrent misses can stampede.
- Invalidation is hard.

Mitigations:

- Jitter TTLs.
- Request coalescing.
- Negative caching for known misses.
- Stale-while-revalidate for read-heavy data.
- Backpressure when DB is stressed.

### Write-Through / Write-Behind

Write-through updates cache and database synchronously. Write-behind queues writes from cache to database asynchronously.

Use carefully:

- Write-through increases write latency but keeps cache warm.
- Write-behind can lose data if the queue/cache fails before flushing.

For interviews, default to cache-aside unless the use case demands stronger cache freshness.

## Rate Limiter Pattern

> **From the walkthrough:** Phase 2 introduced the atomic Lua rate-limit script; Phase 3 wrapped it in hash-tagged multi-key atomicity per user; Phase 4 wrapped *that* in quota leasing so a contractual global limit stays exact without one authoritative shard being the ceiling. This section is the Phase 2 kernel; see [distributed-rate-limiter-hld.md](../10-problems/01-distributed-rate-limiter.md) for the full HLD.

Redis is common for rate limiting because it supports atomic counters and TTLs.

Example state:

```text
key = rl:v1:r_user_search_100rpm:hash(user:42:route:GET_/v1/search)
value = tokens, last_refill_ms
ttl = time_to_full_refill + slack
```

Use Lua or server-side functions so this happens atomically:

```text
read tokens
refill based on time
check cost
decrement if allowed
set TTL
return allowed, remaining, retry-after
```

Do not do this:

```text
GET tokens
compute in app
SET tokens
```

Two concurrent requests can read the same token count and both pass.

## Distributed Locks

Redis can implement short leases:

```text
SET lock:key random_token NX PX 30000
```

Safe release must check the token before deleting:

```text
if redis.get(lock_key) == random_token:
    redis.del(lock_key)
```

Staff-level caution:

- Locks need TTLs to avoid deadlock.
- Clients can pause longer than the TTL and still think they hold the lock.
- Failover can lose lock state.
- Redlock-style multi-node locking has tradeoffs and debate.
- For critical correctness, prefer database transactions, consensus systems, or explicit fencing tokens.

Redis locks are reasonable for:

- Best-effort de-duplication.
- Short background tasks.
- Cache rebuild coordination.

They are risky for:

- Money movement.
- Inventory correctness.
- External side effects without fencing.

## Queues And Streams

Redis supports lists and Streams for queue-like workloads.

Use Redis queues when:

- Jobs are short-lived.
- Throughput is moderate.
- Losing or replaying a small number of jobs is acceptable, or persistence is configured.
- You need simple worker queues close to application state.

Use Kafka/Pulsar/SQS-style systems when:

- You need long retention.
- You need replay by many independent consumers.
- You need durable ordered event logs.
- Backlog can grow very large.
- Cross-region disaster recovery is central.

Staff answer:

> Redis can be a queue, but do not accidentally design Kafka out of Redis lists.

## Multi-Region Redis

> **From the walkthrough:** Phase 4 pins users to their home region because 80 ms transatlantic RTT dominates a 1 ms Redis GET. This section names the four patterns and which one to reach for by default (spoiler: **DB-as-source-of-truth + regional Redis caches**).

Most Redis OSS designs are regional:

```text
region A app -> region A Redis
region B app -> region B Redis
```

Use regional Redis for:

- Caches.
- Local rate limiting.
- Session caches with region affinity.
- Derived data that can be rebuilt.

Cross-region options:

| Pattern | Tradeoff |
| --- | --- |
| Independent regional caches | Lowest latency, weak global consistency. |
| Home-region routing by user/tenant | Stronger per-user consistency, operational routing complexity. |
| Async cross-region replication/CDC | Better warm standby, stale remote reads. |
| Active-active Redis products | Conflict semantics must fit data type and business rules. |
| Durable DB as source + regional Redis caches | Common staff-level default. |

For strict global correctness, use a durable database or consensus-backed service as the authority, then cache derived values in Redis.

## Failure Modes And Mitigations

| Failure | What happens | Mitigation |
| --- | --- | --- |
| Redis node down | Requests fail or redirect during failover. | Replicas, failover, client retries with jitter, degraded mode. |
| Primary loses acknowledged write | Replica promoted before receiving latest write. | Accept for cache, use AOF/WAIT where helpful, or use durable DB for critical data. |
| Hot key | One shard overloaded. | Local cache, replicate reads, shard counters, quota leases, dedicated shard. |
| Big key | Slow commands and memory spikes. | Split keys, bound collections, avoid full-object reads, use `UNLINK`. |
| Cache stampede | Many misses hit DB at once. | Request coalescing, TTL jitter, stale-while-revalidate, warmup. |
| Memory full | Evictions or write errors. | maxmemory policy, alerts, workload isolation, capacity planning. |
| Wrong eviction policy | Important data disappears. | Separate cache and state clusters; choose noeviction or TTL policies carefully. |
| Slow command | Event loop blocked for other clients. | Avoid `KEYS`, huge ranges, long scripts; use slowlog and command budgets. |
| AOF/RDB pressure | Fork, disk, or rewrite causes latency. | Memory headroom, disk monitoring, rewrite alerts, restore testing. |
| Replication lag | Stale reads and risky failover. | Monitor lag, read from primary when needed, avoid replica reads for correctness. |
| Connection storm | Deploy/failover creates too many connections. | Connection pools, proxies, jitter, circuit breakers. |
| Resharding issue | MOVED/ASK redirects and latency spikes. | Cluster-aware clients, controlled slot moves, traffic-aware migration. |
| Bad key design | Cross-slot errors or hot slots. | Key reviews, hash tags only where needed, cardinality analysis. |

## Observability

Minimum metrics:

- Command latency p50/p95/p99 by command.
- Operation rate by command.
- Memory used, memory fragmentation, and allocator overhead.
- Evicted keys.
- Expired keys.
- Keyspace hits/misses.
- Connected clients.
- Blocked clients.
- Network input/output.
- Replication lag.
- Failover count and role changes.
- AOF/RDB rewrite status and duration.
- Slowlog count.
- Hot key indicators.
- Error counts: timeouts, MOVED loops, OOM, READONLY, connection resets.

Operational tools:

- `INFO` for server, memory, stats, replication, persistence.
- `SLOWLOG` for slow commands.
- Latency monitor for latency spikes.
- Application-level per-logical-key sampling.
- Synthetic probes for read/write health.
- Backup and restore drills.

Alert examples:

```text
p99 Redis latency > 20 ms for 5 minutes
memory used > 80%
evicted_keys increasing on non-cache cluster
replication lag > 2 seconds
connected_clients near maxclients
AOF rewrite failed
cluster slots not fully covered
hot key receives > 20% of shard QPS
```

## How Organizations Use Redis

### GitHub

GitHub has used Redis for both transient and persistent platform data. Their public engineering posts are useful because they show the maturation path: Redis is powerful, but persistent Redis data can become operationally difficult at large scale. GitHub later moved persistent data out of Redis so Redis could focus on transient use cases, and their API rate limiter uses sharded/replicated Redis with client-side sharding and Lua scripts for atomic updates.

Interview lesson:

> Redis can start as "just a cache" and become critical infrastructure. Staff engineers separate transient acceleration from durable system-of-record responsibilities before operations become painful.

### Stripe / Brandur

Stripe's rate-limiter writeup uses Redis as a coordination point for request limiting and discusses Lua scripts for atomicity and different limiter types.

Interview lesson:

> Redis is a good fit when the operation is a tiny atomic mutation with TTL. It is less about caching and more about fast shared coordination.

### Uber

Uber's CacheFront work describes using Redis heavily as part of a large-scale distributed cache in front of storage systems. The important pattern is integration: cache-aside alone is not enough at massive scale; teams need standardized libraries, invalidation, partitioning, metrics, and guardrails.

Interview lesson:

> Large organizations do not just "add Redis." They build cache platforms around Redis with ownership, routing, invalidation, observability, and abuse prevention.

### Slack

Slack has written about using Redis in job queue infrastructure and eventually introducing Kafka in front of Redis-backed job queues to absorb bursts and decouple producers from workers.

Interview lesson:

> Redis can power queues, but queue durability, backlog isolation, replay, and burst absorption may require a log or broker in front of or instead of Redis.

### Twitter Twemproxy

Twitter's Twemproxy was built to proxy and shard traffic across Redis and Memcached nodes while reducing client connection pressure.

Interview lesson:

> At scale, client connection management and routing become part of the Redis architecture, not an implementation footnote.

### Instagram

Instagram's Redis writeup focused on memory efficiency for huge numbers of simple key-value pairs. They packed multiple logical values into hashes to reduce per-key overhead.

Interview lesson:

> Redis memory cost is not just payload bytes. Key count, object overhead, and encoding strategy can dominate.

### HUMAN Security

HUMAN's Redis migration writeups discuss blue-green Redis migration, persistent Redis clusters, and operations around shared-memory-style workloads.

Interview lesson:

> Mature Redis operations include migrations, parallel clusters, validation, rollback plans, and careful persistence handling.

## Design Recipes

### Cache For Product Reads

Use:

- Cache-aside.
- TTL with jitter.
- Local request coalescing.
- Redis Cluster by high-cardinality key.
- DB as source of truth.
- Separate cache cluster with eviction enabled.

Avoid:

- Strict correctness from cache.
- Huge serialized objects.
- Global hot keys.

### Session Store

Use:

- TTL on every session.
- AOF or RDB+AOF if losing sessions is painful.
- Primary reads for immediately updated sessions.
- Separate cluster from disposable cache.

Decide:

- Is logout immediate globally?
- Can users be asked to log in again after Redis disaster?
- What is the RPO/RTO?

### Rate Limiter

Use:

- One key per rule and descriptor.
- Lua or server-side functions.
- TTL for inactive buckets.
- Local prefilter for protection.
- Hot-key mitigation for global rules.

Avoid:

- Client-side read-check-write.
- Replica reads for enforcement.
- One global key at massive RPS without a scaling plan.

### Leaderboard

Use:

- Sorted set per leaderboard partition.
- Bounded leaderboards or periodic compaction.
- Shard by game/region/season.

Avoid:

- One global sorted set for every user forever.
- Expensive rank scans on request path.

## Staff-Level Whiteboard Narrative

Use this order:

1. State Redis's role: cache, coordination store, session store, queue, or source-of-truth candidate.
2. Define correctness expectations: stale reads, write loss, RPO/RTO.
3. Pick deployment model: single shard plus Sentinel, Redis Cluster, managed Redis, or separate clusters by workload.
4. Explain sharding with hash slots and why key design matters.
5. Explain replication and failover with asynchronous data-loss window.
6. Choose persistence mode based on whether data is rebuildable.
7. Discuss memory management and eviction.
8. Discuss hot keys and big keys.
9. Add client behavior: pooling, pipelining, timeouts, redirects, retries.
10. Add observability and runbooks.

## Common Pitfalls

- Calling Redis "distributed" without explaining sharding and replication.
- Assuming replicas make writes strongly durable.
- Reading correctness-sensitive data from replicas.
- Using Redis as primary DB without defining RPO/RTO.
- Forgetting that one hot key maps to one shard.
- Using hash tags too broadly and creating hot slots.
- Running `KEYS *` or huge range reads in production.
- Storing large JSON blobs as a cache default.
- Mixing evictable cache data with non-evictable state.
- Forgetting TTLs for ephemeral keys.
- Ignoring client connection storms during deploys and failover.
- Treating Redis queues as Kafka.
- Using locks without fencing or failure semantics.

## Source Notes

- [Redis Docs: Redis Cluster Specification](https://redis.io/docs/latest/operate/oss_and_stack/reference/cluster-spec/) for hash slots, client redirects, failover, and cluster consistency behavior.
- [Redis Docs: Redis Persistence](https://redis.io/docs/latest/operate/oss_and_stack/management/persistence/) for RDB, AOF, fsync policies, rewrites, and durability tradeoffs.
- [Redis Docs: Replication](https://redis.io/docs/latest/operate/oss_and_stack/management/replication/) for asynchronous replication, partial resynchronization, and replica behavior.
- [Redis Docs: Sentinel](https://redis.io/docs/latest/operate/oss_and_stack/management/sentinel/) for monitoring, notification, and automatic failover in non-cluster deployments.
- [Redis Docs: Pipelining](https://redis.io/docs/latest/develop/using-commands/pipelining/) for round-trip reduction and throughput.
- [Redis Docs: Latency](https://redis.io/docs/latest/operate/oss_and_stack/management/optimization/latency/) for latency diagnosis, intrinsic latency, and slow-operation effects.
- [Redis Docs: Eviction](https://redis.io/docs/latest/develop/reference/eviction/) for maxmemory and eviction policies.
- [Redis Docs: Lua scripting](https://redis.io/docs/latest/develop/programmability/eval-intro/) for server-side atomic logic.
- [Redis Docs: Transactions](https://redis.io/docs/latest/develop/using-commands/transactions/) for `MULTI`, `EXEC`, and optimistic locking.
- [GitHub Engineering: Moving persistent data out of Redis at GitHub](https://github.blog/engineering/infrastructure/moving-persistent-data-out-of-redis-at-github/) for Redis operational maturity and persistence boundaries.
- [GitHub Engineering: How we scaled the GitHub API with a sharded, replicated rate limiter in Redis](https://github.blog/engineering/infrastructure/how-we-scaled-github-api-sharded-replicated-rate-limiter-redis/) for Redis-backed distributed rate limiting with Lua and sharding.
- [Brandur: Scaling a High-traffic Rate Limiting Stack with Redis Cluster](https://brandur.org/redis-cluster) and [Rate Limiting, Cells, and GCRA](https://brandur.org/rate-limiting) for Redis-backed limiter patterns.
- [Uber Engineering: How Uber Serves Over 40 Million Reads Per Second from Online Storage Using an Integrated Cache](https://www.uber.com/en-US/blog/how-uber-serves-over-40-million-reads-per-second-using-an-integrated-cache/) for large-scale Redis-backed caching platform patterns.
- [Slack Engineering: Scaling Slack's job queue](https://slack.engineering/scaling-slacks-job-queue/) for Redis queues and why Kafka was added for burst absorption.
- [Twitter Twemproxy](https://github.com/twitter/twemproxy) for Redis/Memcached proxying, sharding, and connection management.
- [Instagram Engineering mirror: Storing hundreds of millions of simple key-value pairs in Redis](https://itman.in/how-to-store-hundreds-of-millions-of-simple-key-value-pairs-in-redis/) for memory overhead and packing strategies.
- [HUMAN Security: Seamlessly Scaling Redis](https://www.humansecurity.com/tech-engineering-blog/seamlessly-scaling-redis-from-blue-green-deployments-to-persistent-data-clusters-part-1/) for Redis cluster operations, persistence, and migration patterns.
