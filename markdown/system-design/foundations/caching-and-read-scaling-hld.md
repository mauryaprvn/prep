# Caching and Read Scaling

A reusable system design building block for senior and staff interviews. The goal is not to memorize "use Redis" or "add a CDN" but to design a complete, defensible read path for high-QPS systems, including consistency, invalidation, and failure modes.

Treat caching as a **consistency and failure-mode design problem**, not as a performance optimization you bolt on after the system is built.

---

## 1. Mental Model

A read-scaling system serves **the same facts** through **multiple derived layers**. Each derived layer trades freshness for latency or cost. The source of truth (SoT) is the only authoritative copy; everything else is a projection, copy, or summary that can be wrong, stale, evicted, or rebuilt.

Read scaling is the art of choosing **how many layers**, **how stale each may be**, and **what happens when a layer fails or lies**.

### The Layered Read Path

![Layered read path: client → client cache → CDN → gateway → app-local cache → distributed cache → replica → SoT, with a materialized view fed by SoT events](assets/caching-and-read-scaling/layered-read-path.svg)

Reads flow left to right on miss; writes land in the SoT first; invalidations and events fan out from there. Latency grows by roughly an order of magnitude the deeper a miss falls, so most QPS should die in the first three or four boxes.

Every layer must answer: **what is cached, under what key, who writes it, who invalidates it, and what happens on miss or failure?**

### Layer Vocabulary

| Layer | What it is | Freshness | Failure if it lies |
| --- | --- | --- | --- |
| **Source of truth** | The single authoritative store: relational DB, document store, event log. Writes go here first. | Always correct by definition. | N/A — it defines truth. |
| **Read replica** | A near-real-time async copy of the SoT for the same logical schema. | Bounded staleness (replication lag, typically ms to seconds). | Read-after-write violations; stale reads. |
| **Cache** | A lossy, evictable copy of derived values keyed for fast lookup, usually in RAM. | Stale until TTL or invalidation. | Wrong answers; permission leaks; thundering herd on miss. |
| **Materialized view** | A durable precomputed read model derived from the SoT, often via events. | Lagging by projection lag (typically seconds). | Drift between view and SoT; rebuild required. |
| **CDN** | A globally distributed cache of HTTP/object responses at the edge. | Controlled by `Cache-Control` and purges. | Old responses served worldwide; long invalidation tail. |
| **Search index** | A specialized read model optimized for text/keyword/range queries. | Lagging by indexing pipeline. | Wrong search results; missing or duplicated docs. |
| **Client cache** | A copy on the user's device (browser cache, app DB, in-memory). | Whatever you tell it. Hardest to invalidate. | Old data shown on stale clients indefinitely. |

A staff-level interviewer is listening for: *"Why this layer? What does it solve that the layer below doesn't? What does it break that the layer below doesn't break?"*

---

## 2. The Core Read-Scaling Loop

Use this loop in **every** HLD that involves reads. It is the reusable spine.

1. **List the read access patterns.** Concrete shapes: `getUserById`, `listOrdersByUser`, `searchProducts(q)`, `getFeed(user, cursor)`.
2. **Quantify QPS and latency target.** Per pattern, not in aggregate. p50 and p99 separately.
3. **Identify the freshness requirement.** Per pattern. Payment status is not feed metadata.
4. **Identify the source of truth.** Which store owns the write. Where the "real" version lives.
5. **Decide if indexes are enough.** Many "scaling" problems are really missing indexes.
6. **Decide if read replicas are enough.** If the bottleneck is CPU on the primary, not RAM, replicas may beat a cache.
7. **Decide what to cache.** Object, list, query result, aggregate, rendered HTML, derived permission decision.
8. **Design the cache key.** Namespace, version, tenant, locale, variant.
9. **Choose TTL and invalidation strategy.** TTL, explicit delete, event-driven, versioned key.
10. **Handle cache miss.** Coalesce, fall back, rebuild, fail closed or open.
11. **Handle cache stampede.** Singleflight, soft TTL, jitter, refresh-ahead.
12. **Handle hot keys.** Edge cache, local cache, replication, separation of hot+mutable from hot+immutable.
13. **Handle cache failure.** What does "Redis down" look like for this endpoint?
14. **Define observability and SLOs.** Hit rate, miss rate, origin QPS, stale age, lag.

If you walk through these 14 questions, you will produce a defensible read path for almost any HLD prompt.

![14-step read-scaling loop with decision exits at steps 5 and 6](assets/caching-and-read-scaling/read-scaling-loop.svg)

Steps 5 and 6 are exit gates: if an index or a replica already meets the requirement, you stop there. Steps 7–14 only run when the cheaper layers are insufficient.

---

## 3. Access Pattern First

Cache design starts with **what the application asks for**, not with what storage you have. Each pattern has a natural cache shape.

| Pattern | Example | Natural cache shape | Bad fit |
| --- | --- | --- | --- |
| **Point lookup by ID** | `getUser(123)` | Object cache, `user:v3:123` | Materialized view (overkill) |
| **List by owner/parent** | `listOrdersByUser(123, limit=20)` | List cache or paged cache; or list of IDs + per-ID hydration | Single huge serialized blob |
| **Timeline / feed** | `homeFeed(user, cursor)` | Precomputed feed (push), or per-source caches + merge (pull) | Query cache (cardinality explodes) |
| **Search query** | `search("blue running shoes", filter, sort)` | Search index (Elasticsearch, OpenSearch); result cache for popular queries | Object cache (no shape match) |
| **Aggregate read** | `viewCount(video)`, `revenueToday(tenant)` | Counter store, sharded counters, periodic materialization | Live SQL on transactions table |
| **Blob / media read** | `videoSegment(id, range)`, `image(id, size)` | CDN with long TTL and versioned URLs | Redis (size and cost wrong) |
| **Permission check** | `canUserReadDoc(user, doc)` | Small TTL ACL cache, with event-driven invalidation on revoke | Long-TTL cache (security risk) |
| **Configuration lookup** | `featureFlag(user, flag)` | Local in-process cache with push or short poll | Per-request DB read |
| **Leaderboard / top-K** | `topPlayersToday()` | Sorted-set in Redis, periodic materialization | Full scan on every request |
| **Session / profile read** | `session(token)`, `me()` | Distributed cache keyed by session token | Read replica (cold and slow) |

### Why each fit works — and why the bad fit fails

The "natural shape" is never arbitrary. Four properties of the access pattern decide it. Name the property out loud and the layer chooses itself:

1. **Shape match** — does the read's shape (point, range, ranked, text, fold) match what the structure is *good* at? A `GET` is great at point lookups, terrible at "ranked top 100."
2. **Cardinality / reuse** — how many distinct keys exist, and is the same key read often enough to earn its slot? Caches pay off only when reuse is high; high-cardinality reads get a near-zero hit rate.
3. **Mutation rate vs invalidation cost** — how often does the value change, and how expensive is each change to apply to the cached form? Cheap if one write touches one entry; ruinous if one write rewrites a whole blob.
4. **Consistency / cost** — freshness and security needs, plus value size. Security-sensitive or large values change the answer regardless of latency.

- **Point lookup by ID** — one key → one value is *exactly* a hash map: O(1), and the same `user:123` is read constantly (high reuse). A materialized view is overkill because there is no shape mismatch to bridge — you would build a pipeline to reproduce what a single `GET` already does.
- **List by owner/parent** — reads want "items under X"; writes append or remove one item. Caching a **list of IDs** lets a one-item change touch the list cheaply (push/remove one element) and hydrate bodies from the object cache. A single serialized blob forces deserialize → mutate → rewrite the *entire* list on every insert: write amplification that grows with list length.
- **Timeline / feed** — the read shape (merged, ranked, per-viewer) does not match the write shape (one author posts once). That mismatch is the whole reason a precomputed view exists. A query-result cache fails because every viewer at every cursor is a distinct query — cardinality explodes and hit rate collapses.
- **Search query** — results depend on tokenization, ranking, and filters that a key-value `GET` cannot express; you need an inverted index. An object cache has no shape match at all. A result cache helps only for the *popular head* of queries (Zipfian), so it sits **in front of** the index, not in place of it.
- **Aggregate read** — the value is a fold over many rows that changes continuously. A counter / sharded-counter store makes the increment O(1) and the read cheap. Live `SUM()` on the transactions table per request rescans rows the SoT was never shaped to serve at read QPS.
- **Blob / media read** — values are large (KB–MB) and immutable once published, so the win is serving bytes close to the user with a long TTL behind a versioned URL — a CDN. Redis is wrong on **size** (RAM cost per MB) and **shape** (a byte stream, not a small keyed value).
- **Permission check** — correctness, not latency, dominates: a stale *allow* after a revoke is a security incident. A short-TTL cache with revoke-driven invalidation bounds that exposure to seconds; a long-TTL cache turns a revoke into an hours-long hole.
- **Configuration / feature flag** — tiny dataset, read on nearly every request, identical across replicas, rarely changes. A local in-process cache removes the network hop entirely; a per-request DB read adds a round-trip to almost every request for data that almost never changes.
- **Leaderboard / top-K** — the read is "ordered top N," which is exactly a sorted set's strength (`ZREVRANGE` is O(log n + k)). A full scan + sort per request is O(n log n) over the whole population for a result that barely moves between reads.
- **Session / profile read** — looked up by an opaque token on every authenticated request, must be sub-ms, and is shared across all app instances — a distributed cache keyed by token. A read replica is *cold* for this (a random token is unlikely to be in its working set) and adds SQL latency to the hottest path in the system.

**Interview signal:** name the pattern first ("this is a fanout-on-write feed read"), then say which of the four properties forces the layer ("the read shape doesn't match the write shape, so a precomputed view"). Candidates who jump to "Redis" before naming the pattern get marked down.

---

## 4. Read Scaling Layers

Each layer below has a precise role. Mixing them up is the most common staff-level interview failure.

### 4.1 Database Index

- **Definition:** A secondary data structure on a table column or columns enabling sublinear lookup.
- **Use when:** Query plans show full scans; selective predicates; sorted ranges.
- **Good at:** Point lookups, range scans, ORDER BY + LIMIT.
- **Bad at:** Helping when the working set is bigger than RAM; not a substitute for caching when QPS is huge but data is small.
- **Consistency:** Strong (same transaction as the row).
- **Failure mode:** Index bloat, write amplification, hot index pages.
- **Common mistake:** Adding a cache before checking if a missing index would solve the problem at 100x less operational cost.

### 4.2 Covering Index

- **Definition:** An index that contains all columns required by the query, so the engine never visits the row.
- **Use when:** Hot read patterns can be served entirely from index pages.
- **Good at:** Eliminating row fetches; turning a query into an index-only scan.
- **Bad at:** Wide projections, JOIN-heavy queries.
- **Common mistake:** Indexing everything; covering indexes are expensive to write.

### 4.3 Read Replica

- **Definition:** An asynchronous, near-real-time copy of the primary DB serving read traffic.
- **Use when:** Read throughput exceeds primary CPU/IO budget but the data shape and queries are unchanged.
- **Good at:** Off-loading expensive analytical reads, scaling raw read QPS for queries the SoT understands.
- **Bad at:** Read-after-write within ms; very low-latency point lookups under contention.
- **Consistency:** Bounded staleness; lag varies from <1 ms to seconds.
- **Failure mode:** Lag spike, replication break, replica promotion confusion.
- **Common mistake:** Treating replicas as a fix for hot keys. A hot row is hot on every replica.

### 4.4 Object Cache

- **Definition:** Key-to-serialized-value map (Redis, Memcached) keyed by entity ID.
- **Use when:** High-QPS point lookups on stable entities (`user:123`, `product:abc`).
- **Good at:** Sub-millisecond reads; reducing primary load 10x to 1000x.
- **Bad at:** Complex multi-row queries; anything that depends on global ordering.
- **Consistency:** Whatever you build — depends on invalidation.
- **Common mistake:** Assuming the cache is a system of record.
- **Implementation:** A single string key holding a serialized struct. The choice that actually matters at high QPS is the **serialization format**: JSON is debuggable but fat and slow to parse; `msgpack`/protobuf are 2–5× smaller and faster, which directly cuts network bytes and CPU on the hot path. The version segment in the key (`user:v3:`) is what lets you change that struct shape without ever deserializing an old blob into new code.

```go
// Cache-aside object read with explicit serialization + TTL-as-safety-net.
func GetUser(ctx context.Context, id int64) (*User, error) {
	key := fmt.Sprintf("user:v3:%d", id)
	if b, err := rdb.Get(ctx, key).Bytes(); err == nil {
		var u User
		if err := msgpack.Unmarshal(b, &u); err == nil {
			return &u, nil // hit
		}
		// decode failure (old shape) → treat as miss, reload, overwrite
	}
	u, err := db.LoadUser(ctx, id) // miss → source of truth
	if err != nil {
		return nil, err
	}
	b, _ := msgpack.Marshal(u)
	rdb.Set(ctx, key, b, 10*time.Minute) // TTL bounds staleness; it is not the freshness plan
	return u, nil
}
```

### 4.5 List Cache

- **Definition:** A cached collection (often a list of IDs) for a parent/owner query.
- **Use when:** `getCommentsForPost(post_id)`, `getFollowers(user_id)`.
- **Good at:** Pre-paginated reads when invalidation is rare.
- **Bad at:** High-churn lists with random inserts in the middle.
- **Common mistake:** Caching the entire list blob and rewriting it on every insert.
- **Implementation — what the simple data structure actually is:** Do **not** store the rendered list. Store a **list of IDs** in a structure that supports cheap single-element edits, and keep the item bodies in the object cache (§4.4). One write then touches one element instead of rewriting the world, and many lists can reference the same body without duplicating it.

Pick the structure by how the list is ordered:

| Structure | Order | Page by | Single-write cost | Use when |
| --- | --- | --- | --- | --- |
| Redis **LIST** (`LPUSH`/`LRANGE`) | insertion | index range | O(1) prepend | append-only tail (chat, activity) |
| Redis **ZSET** (`ZADD`/`ZREVRANGEBYSCORE`) | a score (ts, rank) | cursor = last score | O(log n) | timelines, dedup, cursor paging |
| Plain JSON array of IDs under one key | any | client-side | O(n) rewrite | small, rarely-changing lists only |

```text
Anti-pattern (one blob — write amplification grows with list length):
  SET post:42:comments  <JSON of all 5,000 comments>
  new comment ⇒ GET(deserialize 5,000) → append → SET(reserialize 5,000)

Better (IDs in a ZSET + bodies in the object cache):
  write a new comment c on post 42:
    SET   comment:v1:{c.id}  <body>                       # body stored once
    ZADD  post:42:comments:ids  {c.ts}  {c.id}            # O(log n): touches ONE element
    ZREMRANGEBYRANK post:42:comments:ids 0 -(N+1)         # cap to newest N (bound memory)

  read a page (newest first, cursor = last timestamp seen):
    ids   = ZREVRANGEBYSCORE post:42:comments:ids  (cursor  -inf  LIMIT 0 n)
    bodies= MGET comment:v1:{id1} comment:v1:{id2} ...    # one round-trip hydrates the page
```

- **One write touches one element** (`ZADD` is O(log n)), never the whole list.
- **Bodies live once** in the object cache; the list holds only IDs, so a comment shared across views is stored once.
- **Cap the length** (`ZREMRANGEBYRANK`/`LTRIM`) so a hot list can't grow unbounded; deep pages fall back to a DB index scan.
- **Invalidation:** append/remove the single ID, or bump a generational key `post:42:comments:gen` to drop the whole cached index in one move (see §8).

### 4.6 Query-Result Cache

- **Definition:** Key is a hash of the (normalized) query and parameters; value is the result set.
- **Use when:** A small number of expensive, repeated queries dominate (homepage, dashboard).
- **Bad at:** High-cardinality queries (every search is different).
- **Common mistake:** Caching every query and ending up with a 2% hit rate and a wasted cache tier.
- **Implementation — what it concretely is:** A key/value entry where the **key is a deterministic hash of the query plus its parameters** and the value is the serialized result (prefer a list of row IDs + hydrate, same as the list cache, so you don't duplicate entity bodies). The entire correctness of this cache rests on **normalization**: two requests that *mean* the same thing must hash to the same key, or you get cache misses for queries that are logically identical.

```go
// Equivalent queries must collide to ONE key, or the hit rate is near zero.
func queryKey(sql string, params map[string]any) string {
	h := sha1.New()
	io.WriteString(h, normalizeSQL(sql))     // lowercase + collapse whitespace
	io.WriteString(h, "|")
	io.WriteString(h, canonicalJSON(params)) // SORTED keys + sorted array values
	return "q:v7:" + hex.EncodeToString(h.Sum(nil))
}
// normalize so these map to the same key:
//   filters={color:[red,blue]}  ==  filters={color:[blue,red]}
//   "SELECT *  FROM p"          ==  "select * from p"
```

Why high cardinality kills it: `hitRate ≈ repeatedQueries / totalQueries`. If `search?q=…&filters=…` is unique per user, the hit rate is ≈ 0 and you've paid RAM plus a network hop for nothing. The fix is to **cache only the head**: count query frequency (a plain counter or a Count-Min sketch), cache the top-K hot queries with a short TTL (30–60s), and let the long tail bypass the cache straight to the search index or replica.

### 4.7 Materialized View

- **Definition:** A durable, precomputed read model derived from the SoT, often via an event stream.
- **Use when:** The shape of the read does not match the shape of the writes (e.g., timeline, leaderboard).
- **Good at:** Stable, predictable read latency; surviving cache failure; CQRS systems.
- **Bad at:** Strong read-after-write; large rebuild cost.
- **Common mistake:** Conflating materialized views with caches. Views are durable; caches are lossy.

### 4.8 Search Index

- **Definition:** Inverted index optimized for text, keyword, geo, and range queries (Elasticsearch, OpenSearch, Vespa).
- **Use when:** Search, log analysis, structured filter+sort over large corpora.
- **Bad at:** Strong consistency; transactional ownership of data.
- **Common mistake:** Using ES as the source of truth.

### 4.9 CDN / Edge Cache

- **Definition:** Geographically distributed HTTP/object cache at network POPs.
- **Use when:** Static or near-static content; large blobs; public unauthenticated reads.
- **Bad at:** Personalized responses without good cache key partitioning.
- **Common mistake:** Caching `Set-Cookie` responses; serving personalized content from a shared edge object.

### 4.10 Client / Browser Cache

- **Definition:** Cache on the user device, controlled by HTTP headers or the application.
- **Use when:** Static assets; offline UX; reducing repeat fetches.
- **Bad at:** Invalidation. You may never reach the client again.
- **Common mistake:** Long max-age on mutable resources without versioned URLs.

### 4.11 Local In-Process Cache

- **Definition:** A per-instance map (LRU/LFU) inside the application process.
- **Use when:** Very hot small datasets (feature flags, hot config, tiny ACL maps).
- **Good at:** Near-zero latency, no network hop.
- **Bad at:** Coordinated invalidation across many replicas; capacity.
- **Common mistake:** Caching mutable per-user data locally and watching N replicas serve N different answers.
- **Implementation:** The classic structure is an **LRU = hash map + doubly linked list**: the map gives O(1) lookup; the list orders entries by recency so eviction pops the tail in O(1). Each `get`/`set` moves the touched node to the head. In practice you reach for a library (`hashicorp/golang-lru`, Caffeine on the JVM) rather than hand-rolling it, and add a per-entry TTL so even hot entries refresh. The hard part is never the data structure — it's that each replica holds its *own* copy, so use it only for values that are identical across replicas (config, flags) or where a few seconds of per-replica drift is acceptable.

---

## 5. Cache Taxonomy

The pattern decides who reads, who writes, and who invalidates. These are the names interviewers expect you to use precisely. The whole taxonomy fits on one map: **strategy** (who reads/writes through the cache, and when) is one axis; **topology** (where the cache physically lives) is an orthogonal axis. Most candidates blur the two — keep them separate.

![Cache pattern taxonomy map: read strategies (cache-aside, read-through), write strategies (write-through, write-around, write-behind), freshness add-ons (refresh-ahead, SWR), and a suffix decoder; topology shown as an orthogonal axis](assets/caching-and-read-scaling/cache-patterns-map.svg)

### How to recall which is which (interview mnemonics)

The names are not arbitrary — the **suffix encodes the behavior**, so you can re-derive any pattern under pressure instead of memorizing a table:

- **`-aside`** → the cache sits *beside* the path. The **app** does the work: checks the cache, loads from the DB on a miss, and fills the cache. (Cache-**aside**.)
- **`-through`** → the cache sits *in* the path. The **cache** talks to the DB. On reads that's **read-through** (cache loads on miss); on writes that's **write-through** (cache writes to DB synchronously).
- **`-around`** → the write goes *around* the cache, straight to the DB. The cache only catches up on the next read. (Write-**around**.)
- **`-behind` / `-back`** → the cache **acks first**, and the DB is written *behind* it, asynchronously. Fastest writes, but a crash before flush loses data. (Write-**behind**.)
- **Freshness add-ons** layer on top of any of the above: **refresh-ahead** = refresh hot keys *before* TTL expiry (kills the expiry stampede); **SWR** = serve *stale now*, refresh in the background within a grace window.

Two questions disambiguate every pattern in an interview: **(1) On a read miss, who loads the DB — the app (`-aside`) or the cache (`-through`)? (2) On a write, does it go through the cache (write-through), around it (write-around), or get acked before the DB (write-behind)?** Topology (local / distributed / CDN) is a separate decision you make *after* picking the strategy.

### 5.1 Cache-Aside (Lazy Loading)

```text
Read:
  app -> cache.get(k)
  if hit: return
  if miss:
    v = db.get(k)
    cache.set(k, v, ttl)
    return v

Write:
  app -> db.put(k, v)
  app -> cache.delete(k)     # or set, but delete is safer
```

- **Consistency:** Eventually consistent. There's a window between DB write and cache delete where readers may repopulate stale.
- **Invalidation:** Delete on write + TTL safety net.
- **Use when:** Most general-purpose reads. Default starting point.
- **Don't use when:** You cannot tolerate any stale read.

![Cache-aside read and write flows](assets/caching-and-read-scaling/cache-aside.svg)

### 5.2 Read-Through

```text
Read:
  app -> cache.get(k)
  cache, on miss, loads from db itself and stores
  return
```

- **Consistency:** Same as cache-aside, but the cache layer owns the load. Cleaner app code.
- **Use when:** You have a cache library or service that supports loader functions.

### 5.3 Write-Through

```text
Write:
  app -> cache.set(k, v) -> cache writes to db synchronously
  return success only after both succeed
```

- **Consistency:** Cache and DB stay in step at write time.
- **Cost:** Every write pays for two systems; write latency grows.
- **Use when:** Read-heavy with rare writes and you need cache-fresh-after-write semantics.
- **Risk:** Cache becomes a write dependency; cache outage = write outage.

### 5.4 Write-Around

```text
Write:
  app -> db.put(k, v)
  cache is not touched on write; on next read it loads
```

- **Consistency:** Stale until next miss-and-load. Combine with TTL or invalidation.
- **Use when:** Write-heavy patterns where most writes are not immediately read.

### 5.5 Write-Behind (Write-Back)

```text
Write:
  app -> cache.set(k, v) -> returns immediately
  background flusher persists to db asynchronously
```

- **Consistency:** Cache is ahead of DB; durability risk if cache crashes before flush.
- **Use when:** Counters, low-criticality writes, or with a durable queue between cache and DB.
- **Avoid for:** Money, audit logs, anything you cannot reconstruct.

### 5.6 Refresh-Ahead

- **Definition:** Cache proactively refreshes hot keys before TTL expires.
- **Use when:** Hot keys with predictable access; you want to avoid stampedes on expiry.
- **Cost:** Extra origin load for keys that may not be re-read.

### 5.7 Stale-While-Revalidate (SWR)

```text
Read:
  v = cache.get(k)
  if fresh: return v
  if stale-but-within-grace:
    return v immediately
    background: refresh from origin
  if expired beyond grace:
    block, fetch from origin, set
```

- **Consistency:** Bounded staleness for the grace window.
- **Use when:** User-facing latency must be tight and small staleness is acceptable.
- **Failure mode pair:** `stale-if-error` extends grace when origin is down.

![SWR timeline: fresh band, stale-with-grace band, expired band](assets/caching-and-read-scaling/swr-timeline.svg)

### 5.8 Local LRU Cache

- **Definition:** Bounded in-process map with LRU/LFU eviction.
- **Use when:** Hottest small set per process; e.g., recent N tokens, decoded JWTs, feature flag values.

### 5.9 Distributed Cache

- **Definition:** Sharded, networked cache cluster (Redis Cluster, Memcached pool).
- **Use when:** Shared state across many app instances; cache too large for a single node.
- **Failure mode:** Hot shard, cross-slot keys, resharding latency, cluster partitions.

### 5.10 CDN Cache

- **Definition:** HTTP-aware edge cache governed by request URL and headers.
- **Use when:** Public, cacheable HTTP responses; large blobs; static assets.
- **Invalidation:** Purge API, surrogate keys, versioned URLs.

### Comparison

| Pattern | Reader path | Writer path | Stale window | Best fit |
| --- | --- | --- | --- | --- |
| Cache-aside | App reads cache; miss → DB → fill | DB then delete cache | Brief, plus TTL tail | Default |
| Read-through | App reads cache; cache loads on miss | Same as cache-aside | Same | Clean code |
| Write-through | Same as read-through | App writes cache → DB (sync) | Near zero on write | Read-fresh-after-write |
| Write-around | Cache only filled on read | App writes DB only | Until next miss/TTL | Write-heavy |
| Write-behind | App reads cache | App writes cache → async DB | DB lags cache | Counters, throughput-critical |
| Refresh-ahead | Cache returns; refresher pre-warms | Same as below pattern | Small | Hot, predictable keys |
| SWR | Returns stale instantly, refreshes async | Same as below pattern | Bounded grace | User-facing latency-sensitive |

---

## 6. Cache Key Design

A bad key design quietly destroys the cache. A good key is **explicit about scope, version, tenancy, locale, and variant**.

### Key Shape Rules

1. **Namespace prefix.** Identifies the entity type. `user:`, `doc:`, `feed:`, `search:`.
2. **Schema version.** Lets you ship breaking changes without flushing: `user:v3:123`.
3. **Tenant / region scope** for multi-tenant systems: `tenant:acme:doc:v5:abc`.
4. **Variant axes** when the value differs by locale, device, or experiment: `product:v2:locale=en-US:device=mobile:abc`.
5. **No PII in plain text** when keys may be logged.
6. **Stable serialization** for derived parts (sort keys in queries before hashing).

### Concrete Examples

```text
# Object cache
user:v3:{user_id}
tenant:{tenant_id}:doc:v5:{doc_id}

# List cache (paginated)
feed:v2:user:{user_id}:page:{cursor}
post:{post_id}:comments:v1:page:{cursor}

# Query-result cache (deterministic hash)
search:v7:{sha1(query_norm + filters_norm + sort_norm)}

# Negative cache (the lookup returned not-found)
neg:user:{user_id}

# Permission cache (one decision)
acl:v4:{tenant_id}:{subject}:{relation}:{object}

# Configuration / feature flag (small, mass-cached)
flag:v9:{flag_name}:{user_segment_hash}

# Regional / variant
product:v2:region=us-east:locale=en-US:device=mobile:{product_id}

# Generational invalidation (bump generation to evict whole class)
user:v3:gen:{generation_id}:{user_id}
```

### Key Anti-Patterns

| Anti-pattern | Why it hurts |
| --- | --- |
| `user_123` (no namespace) | Cannot bulk-invalidate by class; collisions on rename. |
| `q={raw user query string}` | Whitespace, order, escaping cause cache misses for equivalent queries. |
| Key includes a timestamp | Cardinality explodes; near-zero hit rate. |
| One key for "everything for this user" | Becomes huge; partial updates rewrite the world. |
| Forgetting tenant prefix | Cross-tenant data leak the first time a key collides. |

**Interview signal:** when you write a cache key on the whiteboard, narrate the version, tenant, variant, and invalidation plan in the same breath.

---

## 7. Freshness and Consistency

Not all reads deserve the same consistency. The freshness requirement is **per access pattern**, not per system.

### Consistency Tiers

| Tier | What it means | Example reads |
| --- | --- | --- |
| **Strong read-after-write** | After write returns, every reader sees the new value. | Payment status, account balance, "did my comment post" |
| **Read-your-writes** | The writer sees their own writes; others may briefly lag. | Profile update for the editing user, draft document |
| **Bounded staleness** | Readers may be stale up to a known bound (e.g., 5s). | Feed timeline, search index, view count |
| **Eventual consistency** | Readers converge eventually; no time bound promised. | Like counts, follower count, "trending" |
| **Approximate reads** | The number is an estimate by design. | YouTube view count, X follower count rounded |

![Freshness vs cost: example reads placed on consistency tiers](assets/caching-and-read-scaling/freshness-cost.svg)

### Examples Mapped

| Read | Required tier | Implication |
| --- | --- | --- |
| Payment status after checkout | Strong | Read from SoT or read-after-write replica; cache only by ID + version, or skip cache |
| Profile edit "did it save" | Read-your-writes | Sticky to primary or cache invalidation before redirect |
| Home feed | Bounded staleness (seconds) | Precomputed timeline, materialized view |
| Video view count | Approximate | Counter store, eventual merge, no cache invalidation per increment |
| Product price | Strong-ish (within seconds) | Short TTL + event-driven purge on price change |
| Permission revoke | Near-strong | Short TTL ACL cache + event-driven invalidation; re-check SoT on privileged actions |
| Feature flag change | Bounded staleness (10s-60s) | Pubsub push or short poll to local cache |

**Common mistake:** treating every read as needing strong consistency. Strong consistency is expensive and unnecessary for 90% of reads. Stronger mistake: treating every read as eventually consistent. Money and permissions cannot be.

---

## 8. Cache Invalidation

"There are only two hard things in Computer Science: cache invalidation and naming things." — Phil Karlton.

### Methods

| Method | How it works | Correctness risk | Op complexity | Latency impact | Failure mode |
| --- | --- | --- | --- | --- | --- |
| **TTL only** | Entry expires after N seconds | Stale up to TTL | Trivial | None | Hot key expiry → stampede |
| **Explicit delete on write** | Writer deletes key after DB write | Race between DB commit and delete | Low | None | Lost delete → stale until TTL |
| **Write-through update** | Writer sets new value in cache | Stale only if write fails between systems | Medium | +write latency | Cache outage blocks writes |
| **Event-driven invalidation** | DB CDC or app event → invalidation consumer purges keys | Strong if event delivery is reliable | High | Bounded by event lag | Consumer lag → stale window |
| **Versioned keys** | Bump a version embedded in the key on write | None: old key is unreachable | Low | None | Old entries linger in memory until evicted |
| **Generational keys** | Global generation token; reads use it; bumping it invalidates everything for a class | None | Low | One extra read per access | Generation bump = mass miss |
| **Tag-based invalidation** | Cache supports tags; purge all keys with a tag | Depends on tag coverage | High; not all caches support | None | Forgotten tag → undetected staleness |
| **CDN purge** | API call invalidates URL or surrogate key on all POPs | Bounded by purge propagation (seconds to minutes) | High | None | Purge failure → world serves old |
| **Negative-cache TTL** | Cache the not-found result for short TTL | Stale after object creation | Low | None | Newly created object invisible for TTL |

### Pattern Rule of Thumb

- Default: **cache-aside + delete on write + TTL safety net.**
- For multi-region, multi-cache: add an **event-driven invalidation bus** so writers don't need to know all readers.
- For mass schema changes: **bump the schema version in the key**.
- For shared lists with many writers: **generational keys** beat targeted deletes.

### Pitfalls

- **Lost invalidation.** If your delete fails after the DB write commits, you serve stale until TTL. Make the delete idempotent and retried, or use TTL + event bus.
- **Order of operations.** `delete cache → write DB` can lose if another reader repopulates the old value during the gap. Prefer `write DB → delete cache`, and accept a tiny race that TTL closes.
- **Cache stampede on invalidation burst.** Mass-invalidating millions of keys after a deploy can DDoS the origin. Use generational keys or staggered TTLs.

---

## 9. Stampede and Thundering Herd

A **cache stampede** is what happens when a single hot key expires (or is invalidated) and a flood of concurrent readers all miss simultaneously, each independently rebuilding the value from the origin. The origin sees an instantaneous N× spike, may degrade, may fail, and the herd may not recover quickly because rebuilds get slower as origin slows.

### Why It Is Dangerous

- The hotter the key, the larger the herd.
- Origin systems are usually scaled for cache-hit traffic, not cache-miss traffic.
- Failure cascades: a slow origin makes every rebuild slow, makes every coalescing window longer, makes the cache fill slower, makes more readers miss.

### Mitigations

| Technique | How it works |
| --- | --- |
| **Singleflight / request coalescing** | Only one process per key fetches from origin; others wait on the same in-flight result. |
| **Per-key rebuild lock** | A short distributed lock on `lock:{k}` ensures one fetcher across the fleet. Others either wait or return last-known-good. |
| **Soft TTL vs hard TTL** | Soft TTL: serve cached value but trigger async refresh. Hard TTL: must refresh before serving. Soft < hard ensures one rebuild per soft-TTL window. |
| **Probabilistic early refresh (XFetch)** | Each reader probabilistically refreshes early as TTL approaches, smoothing the spike. |
| **TTL jitter** | Add randomness to TTLs so a million keys set together do not expire together. |
| **Refresh-ahead** | Background job refreshes hot keys before expiry. |
| **Stale-if-error** | Serve stale when origin is unavailable. |
| **Negative caching with short TTL** | Prevents "miss storm" for non-existent keys. |

![TTL jitter: without jitter, simultaneously-set keys all expire in a cliff; with jitter, expiry is spread over a window](assets/caching-and-read-scaling/ttl-jitter.svg)

### Concrete Flow: Viral Product Page

Initial state: `cache["product:v2:p_42"]` holds the full product, TTL 300s, with 50,000 QPS hitting that one key. At `t=0` the key expires.

![Origin QPS without protection vs with singleflight + soft TTL](assets/caching-and-read-scaling/stampede-comparison.svg)

```text
Without protection:
  50,000 concurrent reads -> DB primary
  DB CPU -> 100%, latency -> seconds
  app pool exhaustion, cascading failure

With singleflight + soft TTL:
  Reader 1 takes lock:product:v2:p_42 (5s lease)
  Readers 2..50,000 see soft-TTL stale and return immediately
  Reader 1 fetches DB, writes cache, releases lock
  DB sees ~1 query instead of 50,000
```

### Implementations

**1. In-process singleflight (one origin call per process).** This collapses all concurrent misses for the same key *within one process* into a single loader call; everyone else blocks and shares the result.

```go
var g singleflight.Group // golang.org/x/sync/singleflight

func GetProduct(ctx context.Context, id string) (*Product, error) {
	key := "product:v2:" + id
	if b, err := rdb.Get(ctx, key).Bytes(); err == nil {
		return decode(b), nil // hit
	}
	// Only one goroutine per key runs the loader; duplicates wait on it.
	v, err, _ := g.Do(key, func() (any, error) {
		p, err := db.LoadProduct(ctx, id)
		if err != nil {
			return nil, err
		}
		rdb.Set(ctx, key, encode(p), ttlJitter(5*time.Minute))
		return p, nil
	})
	if err != nil {
		return nil, err
	}
	return v.(*Product), nil
}
```

Limitation: singleflight is per-process. With N app servers you can still get up to N concurrent origin calls. For fleet-wide coalescing you need a shared lock.

**2. Fleet-wide coalescing with a Redis lock.** One rebuilder across the whole fleet via `SET NX PX`; everyone else serves last-known-good (or briefly waits).

```go
func rebuildOnce(ctx context.Context, key string, load func() ([]byte, error)) ([]byte, error) {
	lockKey, token := "lock:"+key, randToken()
	ok, _ := rdb.SetNX(ctx, lockKey, token, 5*time.Second).Result() // PX 5s lease
	if !ok {
		// someone else is rebuilding → return stale if we have it, else brief retry
		if b, err := rdb.Get(ctx, key).Bytes(); err == nil {
			return b, nil
		}
		time.Sleep(50 * time.Millisecond)
		return rdb.Get(ctx, key).Bytes()
	}
	defer releaseLock(ctx, lockKey, token) // Lua: GET==token then DEL (free only our own lock)
	b, err := load()
	if err != nil {
		return nil, err
	}
	rdb.Set(ctx, key, b, ttlJitter(5*time.Minute))
	return b, nil
}
```

The two subtle details: the **`PX` lease** auto-frees the lock if the holder crashes mid-rebuild, and the **compare-and-delete release** (a Lua script checking the token before `DEL`) stops a slow holder whose lease already expired from deleting a *newer* holder's lock.

**3. Soft TTL vs hard TTL (serve-stale, refresh-async).** Embed a logical freshness deadline inside the value, shorter than the Redis key's TTL. Past the soft deadline you return the stale value *immediately* and kick off one background rebuild (guarded by the lock above). The hard TTL is only the eviction backstop.

```go
type Entry struct {
	Val     []byte
	SoftTTL time.Time // logical freshness deadline, e.g. now+60s; hard TTL on the key is longer
}

func Get(ctx context.Context, key string) []byte {
	e := load(key) // hard TTL >> soft TTL, so the key is still present when soft-expired
	if time.Now().Before(e.SoftTTL) {
		return e.Val // fresh
	}
	go refreshAsync(ctx, key) // stale: serve now, ONE rebuilder rebuilds in the background
	return e.Val
}
```

**4. Probabilistic early refresh (XFetch).** Instead of every reader refreshing at the exact expiry (a cliff), each reader refreshes *early* with a probability that climbs as expiry approaches — so one unlucky reader re-warms the key ahead of the herd, with **no lock or coordination**. Store `delta` (how long the last recompute took) and the absolute `expiry`; refresh when `now − delta·β·ln(rand) ≥ expiry`.

```go
func shouldRefresh(delta time.Duration, expiry time.Time, beta float64) bool {
	// ln(rand()) is negative; the gap grows as now → expiry, so refresh probability rises.
	gap := time.Duration(float64(delta) * beta * -math.Log(rand.Float64()))
	return time.Now().Add(gap).After(expiry)
}
```

`delta` makes expensive-to-recompute keys refresh earlier (the gap is riskier); `β ≈ 1`, raise it above 1 to refresh more eagerly.

**5. TTL jitter.** The cheapest mitigation of all: never set a fixed TTL on keys written together (a deploy that warms a million keys, a bulk import). Spread expiry across a window so they don't all fall off the cliff in the same second.

```go
func ttlJitter(base time.Duration) time.Duration {
	// ±10% jitter → keys set together expire spread over a ~20%-of-TTL window.
	return base + time.Duration(rand.Int63n(int64(base/5))) - base/10
}
```

**Interview signal:** when discussing any hot read, proactively name stampede protection. Don't wait to be asked. Reach for singleflight first (cheapest), add a distributed lock when N processes each miss, and combine soft TTL + jitter so the key never expires in lockstep across the fleet.

---

## 10. Hot Keys and Skew

Even with great caching, traffic is rarely uniform. A few keys carry an enormous fraction of traffic.

![Read traffic by key follows a power-law: top 10 keys carry >50% of QPS, long tail is collectively small](assets/caching-and-read-scaling/skew-distribution.svg)

### Where Hot Keys Come From

- Celebrity profile (1 in 100M users with 1% of profile reads).
- Viral video metadata.
- Popular short URL (`bit.ly/<viral>`).
- Global config or feature flag.
- Today's leaderboard top entries.
- Top product during a launch / Black Friday.
- "Login" route at 9 AM Monday.

### Why It Breaks Read Scaling

- A single cache shard owns the key. Adding nodes doesn't help.
- A single replica may not absorb the load.
- The hot key dominates CPU on whichever node owns it.

### Mitigations

| Mitigation | How it works | Tradeoff |
| --- | --- | --- |
| **CDN / edge caching** | Hot public reads served at the edge. Origin sees a tiny fraction. | Only works for public, cacheable responses. |
| **Cache replication** | Replicate the hot key to N cache nodes; client picks one. | Manual; need invalidation fanout. |
| **Local in-process cache** | Each app instance holds the value for short TTL (e.g., 1s). | N stale copies, but bounded. |
| **Sharded list cache** | Break a hot list into shards (`feed:user:X:shard:0..N`) so updates don't invalidate the whole list. | More complex reads. |
| **Pre-warming** | Push hot keys into cache before launch. | Requires predicting which keys are hot. |
| **Read-through collapse** | Coalesce reads inside the cache library so one origin fetch fans out. | Latency for waiters. |
| **Dedicated capacity** | Move a hot key to a dedicated cache instance or even its own service. | Operational overhead. |
| **Separate hot immutable from hot mutable** | Video title/thumbnail rarely change (cache long); view count changes constantly (counter store). | More moving parts. |

### Pattern: Decompose a Hot Object

![Bad: single blob with mutable counters invalidates everything on every view. Good: separate slow-changing metadata from fast-changing counter](assets/caching-and-read-scaling/hot-key-decomposition.svg)

The bad design rewrites the entire blob on every view; the good design lets the slow-changing metadata stay cached for a day while the fast-changing counter lives in its own store with its own consistency model.

---

## 11. Read Replicas

Replicas are not caches. They are **the same schema and query model as the primary**, just lagged.

### When Replicas Help

- The bottleneck is **primary CPU** or **IO**, not RAM or working-set size.
- Queries are complex (joins, ranges) and need the SQL engine.
- You can tolerate seconds of staleness for most reads.

### When Replicas Do Not Help

- The bottleneck is the same hot row across all replicas. (A hot row is hot everywhere.)
- You need sub-millisecond latency.
- You need read-after-write within the replication lag window.

### Routing Decisions

| Decision | Tradeoff |
| --- | --- |
| Route reads by user session (sticky) | Read-your-writes for the writer; complicates rebalancing. |
| Send writes-then-reads to primary | Burns primary CPU; simpler correctness. |
| Lag-aware routing (check replica lag, fall back to primary) | More logic, but adaptive. |
| Use a transaction ID / LSN check ("read at >= LSN written") | Bounded staleness + correctness; needs DB support. |

### Failover Considerations

- Promotion creates a **new primary**; some replicas may be ahead, others behind.
- Application must handle stale replica reads for a brief window post-failover.
- If you cache the primary endpoint host, you need fast DNS or service discovery refresh.

### Replica vs Cache: When Each Wins

| Situation | Better choice |
| --- | --- |
| Many distinct ad-hoc analytical queries | Replica |
| One query pattern repeated 100K QPS | Cache |
| Pre-known set of small entities, hot | Cache |
| Lots of joins | Replica |
| Sub-millisecond latency requirement | Cache (or local cache) |
| Read-after-write is critical | Primary (not replica, not cache) |

**Common mistake:** "add a replica" is the lazy answer when the real fix is an index or a small cache.

---

## 12. Materialized Views and Read Models

A **materialized view** is a durable read model precomputed from the SoT. Unlike a cache, it is part of the system's design, not a performance shim.

### Cache vs Materialized View

| Aspect | Cache | Materialized view |
| --- | --- | --- |
| Durability | Lossy; assume it can vanish | Durable, persisted |
| Rebuild cost | Cheap; just refill | Can be very expensive |
| Latency under miss | Origin fallback works | No "origin" — the view *is* the read path |
| Consistency | Bounded by TTL/invalidation | Bounded by projection lag |
| Complexity | Lower; mostly key/value | Higher; pipeline, idempotency, schema evolution |

### Common Materialized View Patterns

- **CQRS read model**: events from the write side build optimized read tables.
- **Event-driven projection**: CDC stream feeds an indexer or denormalized table.
- **Precomputed feed**: Twitter/Instagram timeline assembled by a writer fanout job.
- **Aggregate table**: hourly/daily rollups for dashboards.
- **Search index**: Elasticsearch built off CDC.

![Event-driven projections: writer → SoT → event bus → multiple projections → durable read views](assets/caching-and-read-scaling/materialized-view-pipeline.svg)

The cache equivalent of this picture would have ephemeral nodes that can be wiped at any moment. Here, the projections are durable, so the read path is independent of the SoT's availability for the views it serves.

### Building a Projection (Practically)

A projection is a small, stateful stream consumer: read events in order, fold each into a read-optimized store, and record how far you've consumed. The skeleton is always the same.

```go
// Consume tweet-created events; fold each into per-follower timeline rows.
func (p *TimelineProjection) Run(ctx context.Context) error {
	for {
		batch := p.consumer.Poll(ctx, 500)             // ordered within a partition
		for _, ev := range batch.Events {
			if err := p.apply(ctx, ev); err != nil {   // idempotent (see below)
				return err                             // crash → reprocess from last commit
			}
		}
		p.consumer.Commit(batch.LastOffset())          // commit AFTER applying (at-least-once)
	}
}
```

Two non-negotiable rules sit behind that loop:

1. **Commit the offset only after the write succeeds.** Commit-then-apply loses events on a crash. Apply-then-commit means a crash *reprocesses* the last batch — which is safe *because applies are idempotent* (next rule).
2. **`apply` must be idempotent and tolerate out-of-order and duplicate events.** At-least-once delivery and partition rebalances guarantee you will see the same event twice. The fix is a **version-checked (conditional) upsert**: every event carries a monotonic `version` (a log offset, an `updated_at`, or a per-aggregate sequence), and the write only lands if it is newer than what the row already holds.

```sql
-- The read-model row carries the version it was last written from.
-- Older/duplicate events become no-ops; newer ones win. This makes replays safe.
INSERT INTO timeline (user_id, tweet_id, author, ts, version)
VALUES ($1, $2, $3, $4, $5)
ON CONFLICT (user_id, tweet_id) DO UPDATE
  SET author = EXCLUDED.author, ts = EXCLUDED.ts, version = EXCLUDED.version
  WHERE timeline.version < EXCLUDED.version;   -- last-write-wins by version
```

The Redis equivalent for a ZSET-backed timeline is the same idea: keep the applied `version` in a parallel hash and skip the `ZADD` unless the incoming version is greater (a small Lua script makes the check-and-write atomic).

### The Read-Model Schema

The whole point is that the **read model is shaped like the read**, not like the writes. For a home timeline the read is "user U's most recent N tweets, paged by cursor," so the projection writes one row per `(follower, tweet)` — fanning a single tweet-created event out to thousands of follower rows on the *write* side so each *read* is one indexed range scan:

```sql
CREATE TABLE timeline (
  user_id  BIGINT,        -- the follower; the read is always "by user_id"
  tweet_id BIGINT,
  author   BIGINT,
  ts       TIMESTAMPTZ,
  version  BIGINT,
  PRIMARY KEY (user_id, ts DESC, tweet_id)   -- read = WHERE user_id=? AND ts<cursor LIMIT n
);
```

That denormalization is the trade: writes get expensive (fanout), reads get trivial and predictable. For celebrities the fanout is too costly, so fall back to pull-and-merge at read time (§19.3).

### Backfill and Rebuild

Because the view is *derived*, you must be able to rebuild it from zero — for a brand-new view, a projection bug fix, or a schema change. Two mechanisms:

- **Replay from the log.** If the event log retains full history, reset the consumer to offset 0 and re-fold every event. Idempotent applies make this safe to run even while the live view keeps serving.
- **Snapshot + catch-up.** When the log doesn't retain full history, dump a consistent snapshot of the SoT into the new view, record the log offset *as of* the snapshot, then replay events from that offset to close the gap.

### Schema Evolution (blue-green projections)

You cannot mutate a live multi-terabyte view in place. The pattern is **build the new version alongside the old one**:

```text
1. Stand up timeline_v5 (new schema) as a second projection off the same event stream.
2. Backfill it (replay or snapshot+catch-up) while timeline_v4 keeps serving reads.
3. Wait until v5's consumer lag ≈ 0 (it has caught up to the live tail).
4. Flip reads from v4 → v5 by bumping the version in the key / table name (§6).
5. Keep v4 for a rollback window, then drop it.
```

This is exactly why the **version segment in keys and table names matters** (§6): it lets you run two read models concurrently and cut over atomically.

### Lag and Observability

A projection's defining failure mode is **falling behind**, so the signal that matters is **consumer lag** = `latest log offset − committed offset`, ideally also expressed in wall-clock time (event timestamp vs now). Surface a per-view watermark ("data as of T") so the UI can render `last_updated`, alert when lag exceeds the freshness SLA, and parallelize the consumer (partition by `user_id`) when a single partition can't keep up with write volume.

### When Caches Are Too Fragile

- The read path **must** stay up even when the cache is cold.
- The miss path would crush the SoT (the SoT cannot answer this query shape at all).
- Cold start latency would be unacceptable (e.g., feed rebuild from scratch on every cache loss).

In these cases, a durable read model is the right answer. The cache may still sit in front of the view for sub-millisecond reads.

---

## 13. CDN and Edge Caching

CDNs are caches that live close to the user. They are governed by HTTP semantics, not arbitrary keys.

### HTTP Cache Headers

| Header | Meaning |
| --- | --- |
| `Cache-Control: public, max-age=3600` | Cacheable by anyone for 1 hour |
| `Cache-Control: private, max-age=60` | Cacheable only by the user's browser |
| `Cache-Control: no-store` | Never cache (sensitive responses) |
| `Cache-Control: stale-while-revalidate=60` | Serve stale for up to 60s while refreshing |
| `Cache-Control: stale-if-error=86400` | Serve stale up to 24h if origin errors |
| `ETag: "v-42"` | Strong validator; clients send `If-None-Match`; 304 if same |
| `Vary: Accept-Language, Accept-Encoding` | Cache key partitioned by header values |
| `Surrogate-Key: doc-42 tenant-acme` | Tag for grouped purges (Fastly-style) |

### Cacheability Rules

- **Public + idempotent**: cache hard.
- **Personalized**: either don't cache at the edge, or partition the cache key by user (rare, expensive).
- **Authenticated**: only cache if `Vary: Authorization` is correct and you really want per-user edge entries.
- **Mutable**: combine versioned URLs (`/static/app.7f3a2c.js`) with `Cache-Control: max-age=31536000, immutable`.

### Purge / Invalidation

- **Versioned URLs**: cheapest; just stop linking to the old URL.
- **Purge by URL**: targeted, propagation in seconds.
- **Purge by surrogate key**: cleanest for groups of related objects (e.g., `tenant-acme`).
- **Soft purge**: marks as stale but keeps for `stale-if-error`.

### Examples

| System | What is edge-cached | Key design | Invalidation |
| --- | --- | --- | --- |
| YouTube video segments | DASH/HLS chunks | Versioned URL per segment | Immutable; new versions on re-encode |
| Profile images | JPEG / WebP | URL contains content hash | Immutable; replace by new hash |
| Product page HTML (mostly static) | Public HTML | URL + `Vary: locale` | Purge on price change; short TTL fallback |
| URL shortener redirect | 301/302 location | URL key = short code | Long TTL; surrogate key per code; explicit purge on deletion |
| API responses (public listings) | JSON list | URL + filter params | `Cache-Control: max-age=30, stale-while-revalidate=60` |

### Personalized vs Public

The single largest CDN mistake is shipping a personalized response with a public cache directive. The next user gets your account page. **Always pair `Cache-Control: private` with auth-bearing responses, or scope `Vary` carefully.**

---

## 14. Negative Caching

Negative caching = remembering that a key does **not** exist, so repeated lookups don't pound the origin.

### When to Use

- Frequent lookups for missing entities (deleted users, scanned IDs, password reset for unknown email).
- Brute-force enumeration attempts (`/user/1`, `/user/2`, ... probing).
- Public 404s.

### How

```text
on miss:
  v = db.get(k)
  if v is None:
    cache.set("neg:" + k, "MISS", ttl=30s)
    return None
  cache.set(k, v, ttl=300s)
  return v
```

### Risks

- **Newly created object is invisible** for the negative TTL window. Either keep TTL short (10s-60s) or invalidate negative entries on create.
- **404 vs 403**: don't reveal existence via cache timing or headers. A 403 should look the same whether the resource exists or not.
- **Enumeration amplification**: even with negative caching, a scanner asking for 10M nonexistent keys fills your cache with junk and evicts hot entries. Cap negative cache size, scope by IP, or front with a Bloom filter.

---

## 15. Permission and Security Caches

Permission caches are where caching meets the security team. Get them wrong and you leak data or grant access you've already revoked.

### The Core Tension

- Reading permissions on every privileged action is expensive at scale.
- Stale permission decisions can be a **security incident**.

### Stale Allow vs Stale Deny

- **Stale allow** (cached "yes" after revoke) is the dangerous direction. User keeps access after you removed it.
- **Stale deny** (cached "no" after grant) is annoying but not unsafe.

Design asymmetrically. Cache **denies** longer, **allows** shorter, and **invalidate allows on revoke**.

### Patterns

| Pattern | Use case |
| --- | --- |
| **Short TTL (10s-60s) ACL cache** | Read-heavy systems where seconds of staleness is tolerable |
| **Event-driven invalidation on revoke** | Pubsub or invalidation bus pushes deletes to all cache regions |
| **Policy versioning** | Embed policy version in the cache key; bumping invalidates all decisions |
| **Re-check SoT for privileged actions** | Anything destructive or financial bypasses cache |
| **Tenant isolation in cache keys** | Always prefix by tenant; never cache cross-tenant decisions |
| **Subject + relation + object key** | `acl:v4:{tenant}:{user}:read:{doc}` |

### Concrete Flow: Document Access

![Permission cache: ACL cache between app and authz service, invalidation bus propagates revokes to every region](assets/caching-and-read-scaling/permission-cache-flow.svg)

```text
Read /doc/abc by user u_77 in tenant_acme:

1. Check acl:v4:acme:u_77:read:abc
   - hit "ALLOW" -> serve
   - hit "DENY"  -> 403
   - miss -> call authz service -> SoT
2. Cache decision with TTL=30s
3. Listen to permission events; on "revoke u_77 read abc",
   publish invalidate -> delete acl:v4:acme:u_77:read:abc in all regions

For destructive actions (delete, share-with-public):
   bypass cache; always re-check.
```

### Common Mistakes

- Long TTL on permission decisions (1 hour). Revoke takes 1 hour to apply.
- Caching the entire policy bundle locally without push-based invalidation.
- Forgetting tenant prefix; a user in tenant B inherits a cached allow from tenant A.

---

## 16. Counter and Aggregate Reads

Counters and aggregates have a different shape than entities. Caching them naively causes stampedes and write contention.

### Patterns

| Pattern | How it works | Use case |
| --- | --- | --- |
| **Sharded counters** | N shards per logical counter; readers sum, writers pick a shard | YouTube view count, post likes |
| **Periodically merged counters** | Local in-process increments, flushed every Ns to a central store | High-QPS counters where exact value is not required per ms |
| **Approximate counters** | HyperLogLog, Count-Min Sketch | Unique visitors, top-K under memory bounds |
| **Top-K materialization** | Periodic job rebuilds the top-K from the SoT | Leaderboards, trending lists |
| **Leaderboard caching** | Sorted set (Redis ZSET) with periodic snapshot for cold start | Top players today |

### Cost vs Freshness

| Use case | Freshness need | Approach |
| --- | --- | --- |
| Money totals | Strong | SoT, no approximate counter |
| Like count on a post | Approximate | Sharded counter, eventual merge |
| Trending topics | Bounded staleness (minutes) | Stream-aggregated; periodic materialization |
| Daily revenue dashboard | Bounded (minute) | Aggregate table built from events |

### Separating Hot Immutable from Hot Mutable

The single biggest counter mistake is bundling the counter into the entity cache.

- Cache the entity (title, image) for hours.
- Store the counter separately, mutable, possibly approximate.
- Compose them at read time.

This prevents the mutable counter from invalidating the immutable metadata 100× per second.

---

## 17. Failure Modes

You will be asked: "what happens when [X] fails?" Have an answer ready for each.

| Failure | What happens by default | Mitigation | Degraded behavior |
| --- | --- | --- | --- |
| **Cache cold** (deploy / restart) | Miss storm to origin | Pre-warm; gradual rollout; SWR with stale-if-error from previous cache | Higher latency for warming window |
| **Cache down** (Redis cluster unreachable) | App falls back to origin; origin is crushed | Circuit breaker on cache; local cache; serve stale from local | Reduced QPS; some users see errors |
| **Cache slow** (latency spike to 200ms) | Often worse than cache down — every request waits | Hard timeout on cache (e.g., 5ms) and fall back to origin or stale | Slight origin pressure |
| **Cache returns stale** (invalidation missed) | Users see old data | TTL safety net; event bus retry; observability on stale age | Users see stale up to TTL |
| **Invalidation event lost** | Stale until TTL | Idempotent retries; periodic full sweep; version-based keys make it harmless | Bounded staleness |
| **Replica lag spike** (30 seconds) | Read-after-write violations; old data | Lag-aware routing; route latency-critical to primary; readyz checks | Stale reads for affected users |
| **CDN serves old content** | Worldwide stale view | Purge + versioned URLs; emergency cache busting | Old content until purge propagates |
| **Hot key expires** | Stampede | Singleflight; soft TTL; jitter | Briefly degraded latency |
| **Projection consumer falls behind** | Read model lag | Backpressure on writes; parallelize consumer; alert on lag | Stale view |
| **Redis resharding** | Latency spikes; some reads error | Client retries with backoff; cluster slot map refresh; reduce key migrations during peak | Brief errors |

### Failure Categories Mental Model

- **Wrong data** (stale, mis-tenanted, leaked permissions): correctness incident.
- **No data** (cache down, miss storm): availability incident.
- **Slow data** (cache slow, replica lag): latency incident.

![Failure triage: wrong vs missing vs slow, each with its own mitigation family](assets/caching-and-read-scaling/failure-triage.svg)

Each calls for a different mitigation. Staff-level answers name the category before proposing the fix.

---

## 18. Observability

You cannot operate a caching layer you cannot see. Without these signals, the cache is a black box that quietly drifts.

### Metrics That Matter

| Metric | Why it matters | Typical alert |
| --- | --- | --- |
| **Hit rate** | Primary efficiency signal | Drop > 10% from baseline |
| **Hit rate by key class** | Aggregate hides per-class regressions | Anomaly per class |
| **Miss rate** | Tied to origin load | Spike → likely stampede |
| **Origin QPS** | What the cache is actually shielding | Spike → cache health regression |
| **DB fallback QPS** | What the cache is *not* shielding | Same as above |
| **Cache latency (p50, p99)** | Slow cache is worse than no cache | p99 > 5 ms for distributed cache |
| **Cache error rate** | Network, cluster, timeout | > 0.1% |
| **Hot-key distribution** | Find skew before users do | Top-1 key > X% of QPS |
| **Eviction rate** | Cache too small or pollution | Sustained high eviction |
| **Memory usage / fragmentation** | Sizing | > 80% sustained |
| **Stale age (p99)** | How old is the oldest served value | Exceeds business tolerance |
| **Replica lag (p99)** | Read-after-write violations | > N seconds |
| **Projection lag** | Materialized view drift | > N seconds |
| **CDN hit ratio** | Edge effectiveness | Drop from baseline |
| **Rebuild duration** | Time to refill on miss | Tail anomaly |

### Dashboards

- **Cache overview**: hit rate, miss rate, eviction, memory, errors, by region.
- **Key-class breakdown**: per `user:`, `feed:`, `acl:`, etc.
- **Hot keys**: top-N by QPS, top-N by latency.
- **Origin pressure**: DB QPS, p99 latency, queue depth.
- **Lag**: replica, projection, CDN purge.

### Alerts (Staff-Level Set)

- Hit rate drop from baseline (warns of regression or stampede).
- Origin QPS spike (regardless of cache hit rate).
- Cache p99 latency above SLO.
- Replica lag above tolerance for any cohort.
- Stale age exceeding business SLA.
- Hot-key concentration above threshold.

---

## 19. Worked Examples

Each example shows the full read-path decision in the structure the rubric expects. These are the templates to internalize.

### 19.1 URL Shortener Redirect Path (`bit.ly/abc`)

- **Access pattern**: point lookup by short code; >100K QPS; possibly viral spikes; mostly public.
- **Freshness**: bounded staleness acceptable (~minutes); a deleted short code should stop redirecting within minutes.
- **Source of truth**: relational table `(short_code, long_url, owner, deleted_at)`.
- **Layers**:
  - CDN: cache the 301/302 response at edge with surrogate key per code.
  - Distributed cache (Redis): `short:v1:{code}` → `{long_url, status}`.
  - DB: short_code primary key.
- **Keys**:
  - `short:v1:{code}` → `{url, owner, status}` TTL 1 hour.
  - `neg:short:v1:{code}` → TTL 30s for unknown codes.
- **Invalidation**: on delete or edit, delete cache key + purge CDN surrogate key.
- **Miss flow**: edge miss → app → Redis miss → DB → fill Redis → respond with cacheable headers.
- **Stampede**: viral code → singleflight on `lock:short:v1:{code}`; soft TTL on Redis; CDN absorbs most QPS.
- **Hot-key risk**: viral short code. Mitigated by CDN; local in-process cache in the redirect service (TTL 1s) as a second line.
- **Failure modes**: Redis down → fall back to DB with rate limit; DB down → serve CDN stale (`stale-if-error`).
- **Staff tradeoff**: "a redirect is essentially an immutable read; CDN does the heavy lifting; the app-tier cache is mostly a buffer for purges in flight."

![URL shortener read path: CDN absorbs ~95% of QPS; Redis is the buffer; DB is rarely touched](assets/caching-and-read-scaling/url-shortener-flow.svg)

### 19.2 Product Detail Page

- **Access pattern**: object read by product ID; high QPS; many fields (price, stock, name, images).
- **Freshness**: price = seconds; stock = near-real-time; name/images = minutes.
- **Source of truth**: product DB; inventory service; pricing service.
- **Layers**:
  - CDN: page HTML or API JSON with `max-age=30, stale-while-revalidate=120`.
  - Distributed cache:
    - `product:meta:v3:{id}` (name, images, description) TTL 1h.
    - `product:price:v2:{id}:{region}` TTL 30s.
    - `product:stock:v2:{id}:{region}` TTL 5s.
  - Read replica for less-hot products.
- **Invalidation**: price change event → invalidate price keys + CDN purge; meta change → invalidate meta key; stock decrement → write-through.
- **Stampede**: refresh-ahead on top-1% products; TTL jitter; singleflight on miss.
- **Hot-key risk**: launch product. Pre-warm; edge-cache hard; separate hot mutable (stock) from hot immutable (meta).
- **Failure modes**: pricing service down → SWR returns last good price for grace window; stock service down → show "limited availability"; never block the page on the slowest dependency.
- **Staff tradeoff**: "I deliberately decompose the page so that the part that changes every second doesn't invalidate the part that changes every day."

### 19.3 Twitter Home Timeline

- **Access pattern**: per-user timeline read, paged, very high QPS.
- **Freshness**: bounded staleness (seconds); not strong.
- **Source of truth**: tweet store + follow graph.
- **Layers**:
  - Materialized view (precomputed timeline) per user — push model for users with normal follow count.
  - Pull model for celebrities (compute on read, merge top tweets from followed-celebs).
  - Distributed cache: `timeline:v4:user:{user_id}:page:{cursor}` TTL 60s.
- **Invalidation**: new tweet → fanout writer appends to follower timelines; bumps `gen:user:{user_id}`.
- **Miss flow**: cache miss → read materialized view; further miss → compute hybrid timeline.
- **Stampede**: per-user keys are not globally hot; mostly OK. Watch celebrity follower fanout.
- **Hot-key risk**: not in reads; in writes during celebrity tweets. Fanout pipeline backpressure.
- **Failure modes**: cache down → serve from view (slightly slower); view consumer lag → readers see slightly stale feed, surfaced as `last_updated`.
- **Staff tradeoff**: "hybrid push/pull avoids the celebrity fanout disaster; the cache is in front of a durable materialized view, so cache loss is recoverable."

![Twitter timeline hybrid: push for normal authors, pull for celebrities, merge at read](assets/caching-and-read-scaling/twitter-push-pull.svg)

### 19.4 YouTube Video Metadata and Playback

- **Access pattern**: metadata read (title, channel, length); playback segment reads.
- **Freshness**: metadata = minutes; view count = approximate; playback segments = immutable.
- **Source of truth**: video DB; counter store; object storage for media.
- **Layers**:
  - CDN: video segments cached at edge with versioned URLs (`segment-007.v3.mp4`); cache headers `immutable`.
  - Distributed cache: `video:meta:v2:{id}` TTL 1h; `video:counter:{id}` mutable, sharded.
  - DB read replicas for less-hot videos.
- **Invalidation**: metadata change → delete meta key; new encode → new versioned URL (no purge).
- **Stampede**: viral video → singleflight on meta key; counter has its own stampede story (sharded, eventual).
- **Hot-key risk**: a #1 trending video on a single shard. Replicate to several cache shards; rely heavily on CDN for segments.
- **Failure modes**: counter down → display "many views"; meta down → SWR from cache or serve from view.
- **Staff tradeoff**: "the media path and metadata path have totally different freshness budgets; they live in different layers with different invalidation strategies."

### 19.5 Slack Channel History

- **Access pattern**: paginated reverse-chronological reads; per-channel; bursty when a user opens a channel.
- **Freshness**: near-real-time for active channels; bounded for older history.
- **Source of truth**: message store, append-only.
- **Layers**:
  - Distributed cache: hot pages `channel:v2:{cid}:page:{cursor}` TTL 60s for tail; older pages cached longer.
  - Local in-process cache for very-hot active channels.
- **Invalidation**: new message → invalidate latest page key, or use generational cursor.
- **Miss flow**: cache miss → message store with `(cid, ts < cursor)` index.
- **Stampede**: company-wide announcement channel → singleflight + soft TTL.
- **Hot-key risk**: `#general` in a 50K-employee tenant. Replicate hot tail across cache shards; very short TTL combined with push-on-new-message.
- **Failure modes**: cache down → degrade to direct message store reads with rate limit; store slow → show partial history with retry banner.
- **Staff tradeoff**: "older history is essentially immutable, so cache it long; the live tail needs push-style invalidation."

### 19.6 API Gateway Configuration Lookup

- **Access pattern**: per-request lookup of route config; very high QPS; small dataset.
- **Freshness**: bounded staleness (seconds); deploys must propagate.
- **Source of truth**: config service (etcd/Consul/internal).
- **Layers**:
  - Local in-process cache: full config snapshot per gateway instance.
  - Pubsub or watch for changes.
- **Invalidation**: push notification on change; periodic full reload as safety net.
- **Miss flow**: local cache miss only on cold start.
- **Stampede**: not on reads (local); on reload events, fleet-wide reload → serialize fetches with jitter.
- **Hot-key risk**: every request is a hot read; that's why it's local.
- **Failure modes**: config service down → keep serving last known config; do not fail closed unless explicit.
- **Staff tradeoff**: "gateway config is a textbook local cache + push invalidation; reading it remotely per request would melt the gateway."

### 19.7 Feature Flag Evaluation

- **Access pattern**: per-request per-flag evaluation; very high QPS.
- **Freshness**: 10s-60s acceptable.
- **Source of truth**: feature flag service.
- **Layers**:
  - SDK-local in-process cache, refreshed via push or streaming.
  - Optional regional cache in front of the flag service.
- **Invalidation**: streaming update or short poll.
- **Miss flow**: cold start fetches snapshot; subsequent reads local.
- **Stampede**: a kill-switch flip → fleet-wide refresh → use streaming + jitter.
- **Hot-key risk**: every flag is hot; local cache neutralizes.
- **Failure modes**: flag service down → serve last known values; new processes fall back to compiled defaults.
- **Staff tradeoff**: "no flag evaluation should ever block on a network call in the request path."

### 19.8 Permission Check for Shared Documents

- **Access pattern**: per-action authorization check on `(subject, relation, object)`.
- **Freshness**: revocation must apply within seconds.
- **Source of truth**: authorization service (Zanzibar-like or RBAC store).
- **Layers**:
  - Distributed cache: `acl:v4:{tenant}:{subject}:{relation}:{object}` TTL 30s, short by design.
  - Optional local cache TTL 5s for very hot subjects.
- **Invalidation**: revoke event → publish invalidate to all cache regions; for high-risk actions, skip cache entirely.
- **Miss flow**: ask authorization service, which may itself have its own indexes.
- **Stampede**: a public-share toggle on a popular doc → singleflight per key.
- **Hot-key risk**: a shared doc viewed by thousands.
- **Failure modes**: authorization service down → fail closed for privileged actions; serve stale for read-only.
- **Staff tradeoff**: "stale allow is dangerous; stale deny is annoying; we tune asymmetrically and force destructive paths to bypass cache."

### 19.9 Leaderboard / Top-K

- **Access pattern**: read top 100 players for a board; high QPS.
- **Freshness**: minute-level acceptable; near-real-time during contest moments.
- **Source of truth**: score events.
- **Layers**:
  - Redis sorted set as live top-K (small enough to fit).
  - Periodic snapshot to durable store for cold start.
  - CDN cache of the public leaderboard page with very short TTL.
- **Invalidation**: writes update the sorted set; reads paginate.
- **Stampede**: every player refreshing → CDN + short TTL + SWR.
- **Hot-key risk**: leaderboard itself is a single key. Replicate or shard by leaderboard ID.
- **Failure modes**: Redis cluster down → rebuild from snapshot; freeze updates briefly.
- **Staff tradeoff**: "top-K is the canonical case for an in-memory sorted structure; we trade exactness during contention for predictable read latency."

### 19.10 Payment Status Read

- **Access pattern**: poll or webhook-followed read for transaction `tx_id`.
- **Freshness**: strong — user must see correct status.
- **Source of truth**: payment service / transaction store.
- **Layers**:
  - No general cache; transaction status is one of the few reads where caching is dangerous.
  - Optionally cache only **terminal** statuses (success, failed) for short TTL, never `pending`.
- **Invalidation**: on terminal transition, write-through or explicit set.
- **Miss flow**: SoT read.
- **Stampede**: client polling → server-side rate limit; webhooks preferred.
- **Hot-key risk**: per-tx, low; per-merchant during checkout spike, yes.
- **Failure modes**: SoT down → display "processing", do not invent a status.
- **Staff tradeoff**: "for money, the cache is more of a liability than an asset; we cache only after the state is terminal."

---

## 20. Decision Trees

### 20.1 Index vs Cache

```
Is the query slow because of plan/IO?
  yes -> add/repair index first
  no  -> are we re-reading the same small set of answers?
           yes -> cache
           no  -> we may need a different store (search index, view)
```

### 20.2 Cache vs Read Replica

```
Is the bottleneck primary CPU on diverse queries?
  yes -> read replica
  no  -> is one shape of query 80%+ of reads?
           yes -> cache that shape
           no  -> consider both
```

### 20.3 Cache vs Materialized View

```
Can we tolerate cold-cache origin pressure?
  yes -> cache is fine
  no  -> the origin cannot answer this query shape -> materialized view
```

### 20.4 CDN vs Origin Cache

```
Is the response public and uniform across users?
  yes -> CDN
  no  -> can we partition cleanly by tenant/region/locale?
           yes -> CDN with Vary or per-tenant key
           no  -> origin cache
```

### 20.5 TTL vs Explicit Invalidation

```
Is staleness within minutes acceptable?
  yes -> TTL only
  no  -> can we observe writes (CDC, events)?
           yes -> event-driven invalidation + TTL safety net
           no  -> short TTL + targeted purge
```

### 20.6 Cache-Aside vs Write-Through

```
Are writes rare and reads need fresh-after-write?
  yes -> write-through (accept cache as write dependency)
  no  -> cache-aside
```

### 20.7 Stale-While-Revalidate vs Strict Freshness

```
Is the read on a user-facing latency-critical path?
  yes -> SWR with bounded grace
  no  -> block on refresh
```

### 20.8 Local vs Distributed Cache

```
Is the value the same for all replicas and rarely changes?
  yes -> local in-process cache
  no  -> is the value per-entity and shared?
           yes -> distributed cache
           no  -> consider both with local as L1
```

### 20.9 Query Cache vs Object Cache

```
Is the result set determined by query shape with high reuse?
  yes -> query-result cache
  no  -> cache the underlying entities (object cache)
```

---

## 21. Interview Rubric

Score yourself or a candidate out of 5 per row.

| Dimension | What "5" looks like |
| --- | --- |
| **Access pattern clarity** | Names every read pattern, QPS and latency per pattern. |
| **Freshness requirements** | Explicit per-pattern tier (strong, read-your-writes, bounded, eventual, approximate). |
| **Source-of-truth separation** | Never conflates SoT with cache or view; says "the SoT is X". |
| **Cache key design** | Namespace, version, tenant, variant; collision-free; invalidation-friendly. |
| **Invalidation plan** | TTL + delete-on-write + event-driven where needed; handles lost events. |
| **Miss path** | Bounded; coalesced; degrades gracefully. |
| **Stampede protection** | Singleflight, soft TTL, jitter mentioned proactively. |
| **Hot-key mitigation** | Names the hot key, picks edge/local/replication. |
| **Failure behavior** | Specific story for cache down, slow, stale, lost invalidation. |
| **Security/permission correctness** | Stale-allow vs stale-deny; revoke semantics; tenant isolation. |
| **Observability** | Hit rate by class, origin QPS, lag, hot-key distribution, stale age. |

A staff-level answer scores 4+ across the board. A senior answer scores 3-4. Below that, the answer is implementation, not design.

---

## 22. Drills

Solve each in 5-10 minutes. Design **only the read path and caching strategy**, not the whole system. Compact model answers follow each.

### Drill 1 — User Profile Read at 200K QPS

Design the read path for `GET /users/{id}` at 200K QPS, 2KB payload, profile changes are user-initiated.

> **Model answer:** Cache-aside with `user:v3:{id}` TTL 10m. Edit → write DB → delete key. Singleflight on miss. Read replica as fallback. p99 < 5ms.

### Drill 2 — Friend List for Feed Composition

`GET /users/{id}/friends` returning IDs. Read 50K QPS, friends grow over weeks.

> **Model answer:** List cache `friends:v2:user:{id}` TTL 5m. On add/remove → delete; or use generational key `friends:v2:gen:{user}:list` and bump generation per write.

### Drill 3 — Product Search

`GET /search?q=&filters=&sort=` 30K QPS, long tail.

> **Model answer:** Search index (Elasticsearch). Front with query-result cache only for top-1% queries (zipfian). `search:v7:{hash(query_norm + filters + sort)}` TTL 60s. Singleflight. Bypass cache for very long-tail.

### Drill 4 — Viral URL Shortener Redirect

>100K QPS one short code suddenly.

> **Model answer:** Edge CDN absorbs ~95%. App tier: local cache TTL 1s + distributed cache `short:v1:{code}` TTL 1h. Singleflight on DB miss. Soft TTL. Stale-if-error.

### Drill 5 — Feature Flag Evaluation in Microservice

Every request evaluates 10 flags; 10K QPS per pod.

> **Model answer:** SDK-local in-process cache; full snapshot. Streaming or short poll. No remote call in request path. Stampede on flip → jittered fetch + backoff. Fall back to last known on outage.

### Drill 6 — Order History Page

`GET /users/{id}/orders?cursor=` paginated, 5K QPS, fresh-on-checkout required.

> **Model answer:** Read replica with lag-aware routing; cache page-1 only `orders:v2:user:{id}:page:1` TTL 30s with delete on order create. Deeper pages skip cache.

### Drill 7 — Permission Check for Document Read

`canRead(user, doc)` 20K QPS.

> **Model answer:** Distributed ACL cache `acl:v4:{tenant}:{user}:read:{doc}` TTL 30s. Event-driven invalidation on revoke. Bypass for destructive actions. Asymmetric TTL: shorter for allow, longer for deny if needed.

### Drill 8 — News Site Homepage HTML

Public, mostly static, 100K QPS at peak.

> **Model answer:** CDN with `max-age=30, stale-while-revalidate=300, stale-if-error=86400`. Origin generates a single cacheable page. Purge on editorial update.

### Drill 9 — Daily Active User Count for Dashboard

Real-time-ish DAU for an admin panel.

> **Model answer:** HyperLogLog in Redis. Read every 30s. Aggregate table snapshot for cold start. No per-read DB scan.

### Drill 10 — Per-User Recommendation Feed

`GET /recs/{user}` 50K QPS, personalized.

> **Model answer:** Materialized view of per-user recs, updated by ML pipeline. Cache `recs:v3:user:{id}` TTL 5m. Cold user → fallback to popular list. SWR for low-latency UX.

### Drill 11 — Stock Ticker Page

Price refresh expected to be seconds-fresh.

> **Model answer:** WebSocket push for live updates; HTTP fallback `price:v2:{symbol}` TTL 1s; CDN with `max-age=1, stale-while-revalidate=5`. Last-known on origin failure.

### Drill 12 — Slack Channel Tail

100 most recent messages, high churn for active channels.

> **Model answer:** Cache `channel:v2:{cid}:tail` updated by message-write fanout. Local cache for very hot channels TTL 5s. Older pages via DB index.

### Drill 13 — Twitter Mentions Tab

`GET /mentions/{user}` second-fresh.

> **Model answer:** Materialized view of mentions per user; cache page 1 TTL 30s; push on new mention to bump generation key.

### Drill 14 — Top-K Players in a Game

Top 100 by score.

> **Model answer:** Redis ZSET maintained on score events. Read `ZREVRANGE`. CDN cache the public page TTL 30s. Snapshot to S3 for cold start.

### Drill 15 — Mobile App Bootstrap Config

Each launch reads ~50 KB of config.

> **Model answer:** CDN with `Cache-Control: public, max-age=300`. ETag-based conditional GET. App falls back to bundled defaults on offline.

### Drill 16 — Public Profile Image

Avatar of every user, varied sizes.

> **Model answer:** CDN with versioned URLs `/avatar/{user}/{hash}.jpg`. Image proxy for size variants. Long immutable TTL. New upload → new hash.

### Drill 17 — Internal Service Catalog Lookup

`GET /service/{name}` 5K QPS, near-static.

> **Model answer:** Local in-process cache TTL 60s. Etcd watch for push invalidation. Last known on etcd outage.

### Drill 18 — Multi-Region Document Read

User in EU reads doc owned by US tenant.

> **Model answer:** Regional cache `doc:v3:eu-west:{tenant}:{doc_id}` TTL 5m. Invalidation bus replicates deletes across regions. Origin in US accepts cross-region read with reasonable latency budget; consider regional replicas.

### Drill 19 — Notifications Unread Count

Badge count on UI.

> **Model answer:** Counter store per user; pubsub push to client; cache `notif:count:v1:{user}` TTL 30s with write-through on read of notifications page. Approximate is acceptable.

### Drill 20 — Paginated Comment Thread Under a Viral Post

10M page views on one post.

> **Model answer:** Edge cache for public anonymous reads. App-tier `post:{id}:comments:v1:page:{cursor}` with TTL 60s + SWR. Singleflight per page. New comments → invalidate first page only; older pages stable.

---

## 23. Staff-Level Follow-Up Questions

The interviewer is testing whether your design holds under pressure. Have an answer ready for each.

| Question | Stand-up answer |
| --- | --- |
| **What happens when this hot key expires?** | Singleflight + soft TTL means one rebuild; readers see stale during rebuild; jitter on TTL so it doesn't expire in lockstep with neighbors. |
| **What if Redis is unavailable?** | App tier circuit-breaks on cache after 5ms timeout, falls back to origin with concurrency caps; local cache absorbs hottest reads. Errors are isolated to a fraction of traffic. |
| **How stale can this value be?** | Bounded by TTL + invalidation lag. For this read, 5s is fine. For permission, 30s with event-driven invalidation cuts the tail. |
| **Who invalidates this key?** | The writer on the SoT side, plus an event consumer for cross-region. Lost invalidations are recovered by TTL or by version bumping. |
| **Can this cache serve stale permissions?** | Yes for stale-deny, never for stale-allow on revoke. Revoke events synchronously delete the key; destructive actions skip cache entirely. |
| **How do you prevent cache stampede?** | Per-key rebuild lock or singleflight; soft TTL + async refresh; probabilistic early refresh; TTL jitter so keys don't expire in herds. |
| **What is your cache warmup strategy?** | Pre-warm hot keys at startup using a list of top-N from analytics; gradual rollout under load balancer; SWR uses last-good values during warmup. |
| **What happens after a deploy changes the cached schema?** | The cache key version is bumped (`user:v3` → `user:v4`). Old entries are unreachable; they expire naturally. Origin pressure is brief and bounded. |
| **How do you know the cache is helping?** | Hit rate per key class, origin QPS, p99 latency, stale age, eviction rate. Alert on hit-rate regression and origin spikes. |
| **What if replica lag is 30 seconds?** | Lag-aware router falls back to primary for read-your-writes; LSN check on critical reads; cache TTL exceeds lag, so cache reads remain valid. |
| **Does your cache scale with users or with data?** | With key class. Hot key class needs replication or edge caching; cold key class lives on disk in the SoT. |
| **What's the blast radius if the cache returns garbage?** | Cache is keyed by version; deploy of a new serializer = new version. We never deserialize old shapes into new code. |
| **How do you keep tenants from leaking through the cache?** | Every key starts with a tenant prefix; tenant ID is part of any signed token used to read; we have a fuzzer that probes for missing prefixes in CI. |
| **What if CDN purge fails?** | Versioned URLs are the primary mechanism. Purge is best-effort. On a critical content change, we issue a new URL and update references. |
| **Is your cache a system of record for anything?** | No — except sessions, where the cache is durable enough (Redis with AOF or replication) and the lookup is by token. Even then, we have a fallback identity check on misses. |

---

## 24. Final Cheat Sheet

### Mental Model
- Read scaling = the same fact served through layers with different freshness, latency, cost.
- Each layer answers: **what, key, writer, invalidator, miss path, failure mode**.

### The 14-Step Loop
1. Read patterns → 2. QPS / latency → 3. Freshness → 4. SoT → 5. Index? → 6. Replica? → 7. What to cache → 8. Key design → 9. TTL / invalidation → 10. Miss path → 11. Stampede → 12. Hot keys → 13. Failure → 14. Observability.

### Pattern → Layer
- Point lookup → object cache.
- List by owner → list cache or generational keys.
- Search → search index + result cache for hot queries.
- Aggregate → counter store, sharded, approximate.
- Timeline → materialized view + cache.
- Blob → CDN.
- Permission → short-TTL ACL cache + event invalidation.
- Config / flag → local in-process cache + push.

### Cache Patterns
- Default: **cache-aside + delete on write + TTL safety net**.
- Latency critical: **stale-while-revalidate**.
- Hot, predictable: **refresh-ahead**.
- Read-fresh-after-write: **write-through**.
- Counter / throughput: **write-behind** (with durable queue).

### Key Design
- `entity:vN:{tenant}:{variant}:{id}`.
- Bump version to invalidate a class.
- Include locale/region/device when output differs.
- Never put raw user input in keys; normalize and hash.

### Freshness Tiers
- Strong (payment, balance) → SoT, no cache.
- Read-your-writes (profile edit) → primary or post-write invalidate.
- Bounded staleness (feed, search) → cache + TTL.
- Eventual (likes, view count) → counter, approximate.

### Stampede Kit
- Singleflight per key.
- Soft TTL < hard TTL.
- TTL jitter.
- Probabilistic early refresh.
- `stale-if-error` and SWR.

### Hot-Key Kit
- Edge cache.
- Local L1 with short TTL.
- Cache replication.
- Separate hot mutable (counter) from hot immutable (metadata).

### Failure Stories
- Cache cold → pre-warm + SWR.
- Cache down → circuit-break + origin fallback + local L1.
- Cache slow → hard timeout + fallback.
- Lost invalidation → TTL safety net + version bump.
- Replica lag → lag-aware routing.
- CDN stale → versioned URLs + purge.

### Observability Set
- Hit rate (overall and per class).
- Origin QPS / DB fallback QPS.
- Cache p99 latency, error rate.
- Hot-key distribution.
- Eviction rate.
- Stale age (p99).
- Replica lag, projection lag.

### Permission Cache Rules
- TTL short (10s-60s).
- Asymmetric: invalidate allow on revoke; deny may live longer.
- Tenant prefix in key.
- Destructive actions bypass cache.

### Anti-Patterns
- "Add Redis" without a key or invalidation plan.
- One huge `user:{id}` blob holding mutable counters.
- Long TTL on permissions.
- Personalized content with `Cache-Control: public`.
- Caching every query (low hit rate, wasted tier).
- No version in key (cannot ship schema changes).

### The Staff-Level One-Liner
> "I designed the read path per access pattern. Each pattern has a freshness budget; the cache is one of several derived layers; keys are versioned, tenant-scoped, and invalidated by both TTL and write events; the miss path is coalesced and bounded; hot keys are mitigated at the edge and locally; and every failure mode has a degraded but defined behavior."
