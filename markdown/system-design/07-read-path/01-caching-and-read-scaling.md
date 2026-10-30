# Caching and Read Scaling

## 1. Interview Positioning

- Which read layer does each access pattern need: index, replica, cache, materialized view, search index, or CDN?
- How fresh must each read be, and which reads must never come from a cache?
- What does a cache key contain, and how does a schema change reach the cache without a flush?
- Why does cache-aside delete the key after the DB write, and which race is still left?
- What happens when a hot key expires at 50,000 reads per second, and how do you limit the origin to one rebuild?
- Why does a hot key overload one cache shard, and how do you spread it?
- When does a durable materialized view replace a cache?
- Which `Cache-Control` directives make a CDN safe for public data and unsafe for personalized data?
- How long can a revoked permission stay allowed in a cache?
- What happens to each endpoint when Redis is down, slow, or wrong?

## 2. The Problem

A profile endpoint, `GET /users/{id}`, receives 200,000 reads per second. Each response is 2 KB. That is 400 MB/s (about 3.2 Gbit/s) of response data, and every read is a query on the primary database.

A cache in front of the database takes most of the load. The hit rate decides what is left:

```text
hit rate   reads that reach the DB (200,000/s total)
99 %       2,000/s
95 %       10,000/s     5x more than at 99 %
90 %       20,000/s
```

A drop from 99 % to 95 % is a small change on a dashboard and a 5x load increase on the database. The database is sized for cache-hit traffic, so it fails before the dashboard looks wrong.

The cache also adds new ways to fail. It can return an old value after a write. It can return another tenant's value if the key has no tenant. It can lose a hot key, and then thousands of readers query the database at the same time.

> [!IMPORTANT]
> The source of truth (SoT) is the only correct copy. Every other layer (replica, cache, view, index, CDN, client) is a derived copy that can be stale, evicted, or wrong. Design each layer for the moment it is wrong.

## 3. Alternatives

| Approach | What it fixes | Why it is not enough on its own |
|---|---|---|
| Larger primary database | More CPU and memory for every query | Cost grows faster than load; one machine has a ceiling |
| Add an index | Removes full scans; often the fix | Does not reduce the number of queries; no help at 100,000+ reads/s of the same row |
| Read replicas | More machines for the same SQL | Replication lag breaks read-after-write; every replica stores the full data set |
| Cache every query | Fast hits for repeated queries | High-cardinality queries give a near-zero hit rate; the tier costs RAM and a network hop for nothing |
| CDN for everything | Edge hits with no origin load | Only for public, cacheable HTTP responses; personalized data leaks if cached as public |
| Long TTLs with no invalidation | Simple; high hit rate | Stale for the full TTL; a revoked permission stays allowed for the full TTL |

## 4. The Mechanism

Each layer removes one limit and adds one risk.

| Layer | What it adds | New risk |
|---|---|---|
| Index | Sublinear lookup in the SoT | Write cost; index pages compete for memory |
| Read replica | More machines for the same queries | Lag; read-after-write failures |
| Cache | Sub-millisecond reads of copied values | Stale values; stampedes; hot keys |
| Materialized view | A durable read model in the shape of the read | Projection lag; rebuild cost |
| CDN and client cache | Reads that never reach your servers | Slow or impossible invalidation |

### The layered read path

![Layered read path from the client to the source of truth, with typical latency per layer](assets/caching-and-read-scaling/01-layered-read-path.svg)

A read goes left to right until a layer can answer it. Writes go to the SoT first. Invalidations and events go out from the SoT to the other layers. The deeper layers are slower, so most reads must stop in the first three or four boxes.

Every layer must answer six questions:

1. What does it store?
2. Under which key?
3. Who writes it?
4. Who invalidates it?
5. What happens on a miss?
6. What happens when the layer fails?

| Layer | What it is | Freshness | Failure when it is wrong |
|---|---|---|---|
| Source of truth | The authoritative store: relational DB, document store, or event log. Writes go here first. | Correct by definition. | Not applicable. |
| Read replica | An asynchronous copy of the SoT with the same schema. | Replication lag, usually milliseconds to seconds. | Read-after-write failures; stale reads. |
| Cache | A lossy, evictable copy of values, keyed for fast lookup, usually in RAM. | Stale until TTL or invalidation. | Wrong answers; permission leaks; stampede on a miss. |
| Materialized view | A durable, precomputed read model, often built from events. | Projection lag, usually seconds. | Drift from the SoT; a rebuild is necessary. |
| CDN | A distributed cache of HTTP responses at edge locations (POPs). | `Cache-Control` and purges. | Old responses everywhere; a long invalidation tail. |
| Search index | A read model for text, keyword, geo, and range queries. | Index pipeline lag. | Wrong results; missing or duplicate documents. |
| Client cache | A copy on the device: browser cache, app database, memory. | Whatever the headers or app allow. | Old data on clients that never ask again. |

### Step 1: fix the query before you cache it

Many read problems are missing indexes. An index is a separate structure on one or more columns that gives sublinear lookup. It is strongly consistent because the database updates it in the same transaction as the row.

| Structure | Good at | Bad at | Cost |
|---|---|---|---|
| Index | Point lookups, range scans, `ORDER BY ... LIMIT` | Lookups where the index itself does not fit in memory; huge QPS on a small data set | Write amplification; index bloat; hot index pages |
| Covering index | Index-only scans: the query reads only index pages, never the row | Wide projections; queries with many joins | Each extra column makes writes and the index larger |

> [!CAUTION]
> Check the query plan before you add a cache. A missing index costs less to fix than a cache tier costs to operate, and the cache only hides the slow query until the first miss storm.

### Step 2: read replicas

A read replica is an asynchronous copy of the primary that serves reads. Use replicas when the primary runs out of CPU or IO, and the queries need the SQL engine: joins, ranges, ad hoc filters.

Replicas add capacity linearly. Four replicas serve about four times the reads. This includes reads of one hot row, because every replica holds every row. The limits are elsewhere:

- Lag. A replica can be milliseconds behind, or seconds behind under load. A user who writes and then reads from a replica can see the old value.
- Cost. Each replica stores the full data set, so you pay for the whole database to scale one hot table.
- Writes. Replicas do not help a row that is hot for writes. Lock contention stays on the primary.
- Latency. A replica query costs a network hop plus SQL execution, often 5 to 50 ms. It cannot meet a sub-millisecond target.

Route reads with one of these rules:

| Routing rule | Trade-off |
|---|---|
| Sticky session: route a user to the primary after a write | Read-your-writes for that user; complicates load balancing |
| Send reads that follow a write to the primary | Simple and correct; uses primary CPU |
| Lag-aware routing: check replica lag, fall back to the primary | More logic; adapts to lag spikes |
| Position check: read only from a replica at or past the write's LSN (log sequence number) | Correct read-your-writes; needs database support, such as `pg_last_wal_replay_lsn()` in PostgreSQL or `WAIT_FOR_EXECUTED_GTID_SET` in MySQL |

After a failover, a replica becomes the new primary. Other replicas can be ahead of it or behind it, so reads can go back in time for a short period. If the application caches the primary's address, it needs fast DNS or service-discovery refresh.

| Situation | Better choice |
|---|---|
| Many different ad hoc analytical queries | Replica |
| One query pattern at 100K QPS | Cache |
| A known set of small, hot entities | Cache |
| Many joins | Replica |
| Sub-millisecond latency target | Cache, or a local cache |
| Read-after-write is critical | Primary (not a replica, not a cache) |

### Step 3: cache-aside

Cache-aside (also called lazy loading) is the default cache. The application checks the cache, reads the database on a miss, and fills the cache. The first use is an object cache: a key-value map (Redis, Memcached) from an entity ID to its serialized value, such as `user:123` or `product:abc`.

![Cache-aside read and write paths](assets/caching-and-read-scaling/02-cache-aside.svg)

```go
// Cache-aside object read with explicit serialization and a TTL as a safety net.
func GetUser(ctx context.Context, id int64) (*User, error) {
	key := fmt.Sprintf("user:v3:%d", id)
	if b, err := rdb.Get(ctx, key).Bytes(); err == nil {
		var u User
		if err := msgpack.Unmarshal(b, &u); err == nil {
			return &u, nil // hit
		}
		// corrupt or unreadable value: treat as a miss and overwrite it
	}
	u, err := db.LoadUser(ctx, id) // miss: read the source of truth
	if err != nil {
		return nil, err
	}
	b, _ := msgpack.Marshal(u)
	rdb.Set(ctx, key, b, 10*time.Minute) // the TTL limits staleness; it is not the freshness plan
	return u, nil
}

// Write path: write the DB first, then delete the key.
func UpdateUser(ctx context.Context, u *User) error {
	if err := db.SaveUser(ctx, u); err != nil {
		return err
	}
	return rdb.Del(ctx, fmt.Sprintf("user:v3:%d", u.ID)).Err() // retry on failure
}
```

The version segment in `user:v3:123` is the schema version of the cached struct. A decoder often reads an old shape into a new struct with no error and fills the new fields with zero values. Do not depend on decode errors. Bump the version (`user:v3` → `user:v4`) when the struct changes, and the new code never reads an old value.

The serialization format matters at high QPS. JSON is easy to debug but large and slow to parse. `msgpack` keeps field names, so text-heavy values shrink only a little. Protobuf drops field names and is smaller. Measure with your own payload before you change format.

Delete the key on a write. Do not set it. A set from two concurrent writers can store the older value last. A delete makes the next reader load the current value.

Write the database first, then delete the cache. The other order, `delete cache → write DB`, fails often: a reader can miss in the gap, read the old row, and fill the cache with it before the write lands.

`write DB → delete cache` still has one race:

![The stale-fill race in cache-aside: a slow reader writes an old value after the writer deletes the key](assets/caching-and-read-scaling/03-stale-fill-race.svg)

1. Reader R misses and reads v1 from the database.
2. Writer W writes v2 to the database and deletes the key.
3. R, which was slow, sets the key to v1.
4. Every reader gets v1 until the TTL expires.

The window is small because R must read before W's write and set after W's delete. It happens under load, and the TTL is the only thing that ends it. Close the race with one of these:

| Fix | How it works |
|---|---|
| Lease | On a miss, the cache gives the reader a lease token. A delete cancels the token. The cache rejects a set with a cancelled token. Memcache at Facebook uses this ([Nishtala et al., NSDI 2013](https://www.usenix.org/conference/nsdi13/technical-sessions/presentation/nishtala)). |
| Versioned set | Store the row version with the value. A Lua script sets the key only if the new version is greater. |
| Delayed second delete | Delete again after a short delay longer than a typical read. Cheap; it narrows the window but does not close it. |
| Short TTL | Limits how long the stale value lives. Always keep it as the safety net. |

> [!WARNING]
> Do not fill the cache from a lagging replica after a write. The replica can return the old row, and the cache then keeps that old row for the full TTL. A longer TTL makes this worse. Fill from the primary for keys that were just written, or use a versioned set.

### Step 4: name the cache pattern

![Cache strategies: who loads the database on a miss, and where a write goes](assets/caching-and-read-scaling/04-cache-patterns.svg)

The suffix in each name tells you the behavior:

- `-aside`: the cache is beside the path. The application loads the database on a miss.
- `-through`: the cache is in the path. The cache loads the database on a read miss (read-through), or writes the database before it returns (write-through).
- `-around`: the write goes around the cache, to the database. The cache fills on the next read.
- `-behind` or `-back`: the cache acknowledges the write first and writes the database later. A crash before the flush loses the write.

Two questions identify every pattern:

1. On a read miss, who loads the database: the application (`-aside`) or the cache (`-through`)?
2. On a write, does the value go through the cache, around it, or into the cache only, with a later flush (`-behind`)?

Topology (local, distributed, CDN) is a separate decision. Make it after you choose the strategy.

| Pattern | Read path | Write path | Stale window | Use when | Do not use when |
|---|---|---|---|---|---|
| Cache-aside | App reads cache; miss → DB → fill | App writes DB, then deletes the key | Small race, plus the TTL tail | Most reads; the default | No stale read is acceptable |
| Read-through | App reads cache; the cache loads on a miss | Same as cache-aside | Same as cache-aside | A cache library or service with loader functions | The loader cannot reach the SoT |
| Write-through | Same as read-through | App writes cache; cache writes DB synchronously; success only after both | Near zero after a write | Read-heavy, rare writes, fresh-after-write reads | A cache outage must not stop writes |
| Write-around | Cache fills only on a read | App writes DB only | Until the next miss or TTL | Write-heavy data that is rarely read soon after a write | Readers need the new value at once |
| Write-behind (write-back) | App reads cache | App writes cache; a background flusher writes DB later | The DB is behind the cache | Counters, low-value writes, or with a durable queue between cache and DB | Money, audit logs, anything you cannot rebuild |
| Refresh-ahead | Cache returns; a refresher reloads hot keys before the TTL ends | Same as the base pattern | Small | Hot keys with a predictable access rate | Most keys are not read again (wasted origin load) |
| Stale-while-revalidate (SWR) | Return the stale value at once; refresh in the background | Same as the base pattern | The grace window | User-facing reads where latency matters more than seconds of staleness | Strict freshness |

Write-through makes the cache a write dependency: a cache outage is a write outage. Every write pays for two systems, so write latency increases.

### Step 5: design the key

A key states its scope: namespace, schema version, tenant, variant, and ID.

1. Namespace prefix for the entity type: `user:`, `doc:`, `feed:`, `search:`, `acl:`.
2. Schema version, to ship a new value shape with no flush: `user:v3:123`.
3. Tenant or region scope in multi-tenant systems: `tenant:acme:doc:v5:abc`.
4. Variant axes when the value changes by locale, device, or experiment: `product:v2:locale=en-US:device=mobile:abc`.
5. No PII in plain text, because keys appear in logs and metrics.
6. Stable serialization for derived parts: sort query parameters before you hash them.

```text
# Object cache
user:v3:{user_id}
tenant:{tenant_id}:doc:v5:{doc_id}

# List cache (paginated)
feed:v2:user:{user_id}:page:{cursor}
post:{post_id}:comments:v1:page:{cursor}

# Query-result cache (deterministic hash)
search:v7:{sha1(query_norm + filters_norm + sort_norm)}

# Negative cache (the lookup returned not found)
neg:user:{user_id}

# Permission cache (one decision)
acl:v4:{tenant_id}:{subject}:{relation}:{object}

# Configuration or feature flag (small, read by every instance)
flag:v9:{flag_name}:{user_segment_hash}

# Regional or variant
product:v2:region=us-east:locale=en-US:device=mobile:{product_id}

# Generational invalidation (bump the generation to drop a whole class)
user:v3:gen:{generation_id}:{user_id}
```

The general shape is `entity:vN:{tenant}:{variant}:{id}`.

| Anti-pattern | Why it fails |
|---|---|
| `user_123` (no namespace) | You cannot invalidate a class; collisions after a rename |
| `q={raw user query string}` | Whitespace, order, and escaping give different keys for the same query |
| Key includes a timestamp | Cardinality explodes; the hit rate goes to near zero |
| One key for "everything about this user" | The value grows large; a small update rewrites all of it |
| No tenant prefix | Cross-tenant data leak at the first key collision |

### Step 6: lists and query results

Each access pattern has a cache shape. Four properties of the pattern choose it:

1. Shape match. Does the read shape (point, range, ranked, text, aggregate) match what the structure does well? A `GET` is fast for a point lookup and useless for "ranked top 100".
2. Reuse. How many distinct keys exist, and is each key read often enough to earn its memory? A key that is read once gives no benefit.
3. Change cost. How often does the value change, and how much of the cached form does one change rewrite?
4. Risk and size. A security-sensitive value or a large value changes the answer, whatever the latency.

| Pattern | Example | Cache shape | Bad fit, and why |
|---|---|---|---|
| Point lookup by ID | `getUser(123)` | Object cache, `user:v3:123`. One key, one value, read constantly. | Materialized view: a pipeline that reproduces one `GET` |
| List by owner | `listOrdersByUser(123, limit=20)` | List of IDs plus per-ID hydration from the object cache | One serialized blob: each insert rewrites the whole list |
| Timeline or feed | `homeFeed(user, cursor)` | Precomputed feed (push), or per-source caches merged at read (pull) | Query cache: every viewer at every cursor is a new key |
| Search query | `search("blue running shoes", filter, sort)` | Search index (Elasticsearch, OpenSearch, Vespa); a result cache for the popular queries only | Object cache: a key-value `GET` cannot express ranking or tokenization |
| Aggregate | `viewCount(video)`, `revenueToday(tenant)` | Counter store, sharded counters, periodic materialization | Live `SUM()` on the transactions table for each request |
| Blob or media | `videoSegment(id, range)`, `image(id, size)` | CDN with a long TTL and versioned URLs | Redis: wrong size (RAM per MB) and wrong shape (a byte stream) |
| Permission check | `canUserReadDoc(user, doc)` | Short-TTL ACL cache with invalidation on revoke | Long-TTL cache: a revoke stays open for hours |
| Configuration | `featureFlag(user, flag)` | Local in-process cache with push or a short poll | A database read on every request for data that rarely changes |
| Leaderboard or top-K | `topPlayersToday()` | Redis sorted set, periodic materialization | Full scan and sort for each request: O(n log n) for a result that rarely moves |
| Session or profile | `session(token)`, `me()` | Distributed cache keyed by the session token | Read replica: SQL latency on the hottest path in the system |

#### List cache

A list cache serves reads such as `getCommentsForPost(post_id)` and `getFollowers(user_id)`. Do not store the rendered list. Store a list of IDs in a structure that allows cheap edits of one element, and keep the bodies in the object cache. One write then changes one element, and many lists share one copy of each body.

| Structure | Order | Page by | Cost of one write | Use when |
|---|---|---|---|---|
| Redis LIST (`LPUSH`/`LRANGE`) | Insertion | Index range | O(1) prepend | Append-only tail (chat, activity) |
| Redis ZSET (`ZADD`/`ZRANGE ... BYSCORE REV`) | A score (time, rank) | Cursor = last score | O(log n) | Timelines, deduplication, cursor pages |
| JSON array of IDs under one key | Any | In the client | O(n) rewrite | Small lists that rarely change |

```text
Anti-pattern (one blob; write amplification grows with list length):
  SET post:42:comments  <JSON of all 5,000 comments>
  new comment ⇒ GET (decode 5,000) → append → SET (encode 5,000)

Better (IDs in a ZSET, bodies in the object cache):
  write a new comment c on post 42:
    SET   comment:v1:{c.id}  <body>                       # body stored once
    ZADD  post:42:comments:ids  {c.ts}  {c.id}            # O(log n): changes ONE element
    ZREMRANGEBYRANK post:42:comments:ids 0 -(N+1)         # keep only the newest N

  read a page (newest first, cursor = last timestamp returned):
    ids    = ZRANGE post:42:comments:ids  cursor  -inf  BYSCORE REV LIMIT 0 n
    ids    = ids minus the IDs already returned at score == cursor
    bodies = MGET comment:v1:{id1} comment:v1:{id2} ...   # one round trip for the page
```

The cursor is inclusive, and the reader drops IDs it already returned at that score. An exclusive cursor, `(cursor`, skips every comment with the same timestamp as the last one on the page.

`ZREVRANGE` and `ZREVRANGEBYSCORE` are deprecated since Redis 6.2. They still work. New code uses `ZRANGE` with `REV` and `BYSCORE` ([Redis `ZRANGE`](https://redis.io/docs/latest/commands/zrange/)). A sorted-set range read is O(log n + k).

Cap the list (`ZREMRANGEBYRANK` or `LTRIM`) so a hot list cannot grow without limit. Deep pages go to a database index scan. To invalidate the whole list in one step, bump a generation key such as `post:42:comments:gen`.

#### Query-result cache

The key is a deterministic hash of the normalized query and its parameters. The value is the result, best stored as row IDs that you hydrate from the object cache. Normalization decides the hit rate: two requests with the same meaning must produce the same key.

```go
// Equivalent queries must produce ONE key, or the hit rate is near zero.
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

`hitRate ≈ repeatedQueries / totalQueries`. If `search?q=…&filters=…` is different for each user, the hit rate is near 0, and the cache costs RAM and a network hop for nothing. Cache only the head. Count query frequency with a counter or a Count-Min sketch. Cache the top-K queries with a short TTL (30 to 60 s). Send the long tail to the search index or a replica.

> [!CAUTION]
> A query cache for every query often ends with a 2 % hit rate. That is a full cache tier that saves 2 % of the load.

#### Local in-process cache

A local cache is a bounded map inside the application process, usually LRU (least recently used). LRU is a hash map plus a doubly linked list. The map gives O(1) lookup. The list keeps recency order, so eviction removes the tail in O(1). Use a library such as `hashicorp/golang-lru` in Go or Caffeine on the JVM, and add a per-entry TTL.

Each instance holds its own copy, so N instances can return N different values. Use a local cache only for values that are the same on every instance (configuration, flags, decoded JWTs). It also fits values where a few seconds of drift between instances is acceptable.

### Step 7: invalidation

> "There are only two hard things in Computer Science: cache invalidation and naming things." (Phil Karlton)

| Method | How it works | Correctness risk | Operations cost | Read cost | Failure mode |
|---|---|---|---|---|---|
| TTL only | The entry expires after N seconds | Stale for up to the TTL | Trivial | None | A hot key expires: stampede |
| Delete on write | The writer deletes the key after the DB write | The stale-fill race | Low | None | A lost delete: stale until the TTL |
| Write-through update | The writer sets the new value in the cache | Stale if one of the two writes fails | Medium | None; writes are slower | A cache outage stops writes |
| Event-driven | CDC or an application event goes to a consumer that deletes keys | Correct if event delivery is reliable | High | None | Consumer lag: a stale window |
| Versioned key | The key contains the entity version; a write bumps it | Readers that use an old version number read old data | Low | The reader must learn the current version (from the parent object or one extra read) | Old entries stay in memory until eviction |
| Generational key | A generation token for a class; bump it to drop the whole class | None for the class | Low | One extra read per access | A bump causes a mass miss |
| Tag-based | The cache stores tags; purge all keys with a tag | Only as good as tag coverage | High; not every cache supports tags | None | A missing tag: silent staleness |
| CDN purge | An API call purges a URL or surrogate key on all POPs | Purge propagation, seconds to minutes | High | None | A failed purge: the world serves old content |
| Negative-cache TTL | Cache "not found" for a short TTL | A new object is invisible for the TTL | Low | None | A created object stays missing for the TTL |

Rules of thumb:

- Default: cache-aside, delete on write, and a TTL as the safety net.
- Many regions or many caches: add an event-driven invalidation bus, so writers do not need to know every reader.
- A schema change: bump the schema version in the key.
- Shared lists with many writers: generational keys work better than targeted deletes.

Traps:

- A lost delete. If the delete fails after the commit, the cache is stale until the TTL. Retry the delete (it is idempotent), or publish it on an event bus.
- A mass invalidation. Millions of deletes after a deploy send millions of misses to the origin. Use generational keys or spread the TTLs.

### Step 8: stampede protection

A cache stampede (thundering herd) happens when a hot key expires or is deleted, and many concurrent readers miss at the same time. Each one queries the origin and rebuilds the same value.

The size of the herd is the read rate multiplied by the time to refill the key:

```text
herd = read rate × refill time
50,000 reads/s × 20 ms  = 1,000 concurrent origin queries
50,000 reads/s × 200 ms = 10,000 concurrent origin queries
```

The second line is why a stampede gets worse with time. The first 1,000 queries slow the database, a slower refill makes a larger herd, and the herd slows the database more. The origin is sized for cache-hit traffic, so it cannot absorb the miss traffic.

![Origin queries for one hot key with no protection, with per-process singleflight, and with a fleet-wide lock and soft TTL](assets/caching-and-read-scaling/05-stampede.svg)

Example: `cache["product:v2:p_42"]` holds a product with a soft TTL of 60 s and a hard TTL of 300 s. 50,000 reads per second go to that one key. At `t=0` the soft TTL passes.

```text
No protection (hard TTL expires):
  every reader in the refill window misses → 1,000+ queries on the DB primary
  DB CPU → 100 %, latency → seconds, app pools fill up, failure spreads

Singleflight in each process:
  one query per app server → 200 servers = 200 DB queries

Fleet lock + soft TTL:
  reader 1 takes lock:product:v2:p_42 (5 s lease) and rebuilds
  every other reader gets the soft-expired value at once
  reader 1 writes the cache and releases the lock
  the DB gets 1 query
```

| Technique | How it works |
|---|---|
| Singleflight (request coalescing) | One goroutine per key per process queries the origin; the others wait for its result. |
| Per-key rebuild lock | A short distributed lock on `lock:{k}` gives one rebuilder for the fleet. Other readers wait or return the last good value. |
| Soft TTL and hard TTL | Past the soft TTL, return the cached value and start one background refresh. The hard TTL is the eviction limit. Soft TTL needs a lock or singleflight; alone, every reader past the soft TTL starts a refresh. |
| Probabilistic early refresh (XFetch) | Each reader refreshes early with a probability that rises as expiry gets near. |
| TTL jitter | Random TTL spread, so keys set together do not expire together. |
| Refresh-ahead | A background job refreshes hot keys before they expire. |
| `stale-if-error` | Return the stale value when the origin fails. |
| Negative cache with a short TTL | Stops a miss storm for keys that do not exist. |

#### Singleflight in one process

```go
var g singleflight.Group // golang.org/x/sync/singleflight

func GetProduct(ctx context.Context, id string) (*Product, error) {
	key := "product:v2:" + id
	if b, err := rdb.Get(ctx, key).Bytes(); err == nil {
		return decode(b), nil // hit
	}
	// Only one goroutine per key runs the loader; the others wait for it.
	v, err, _ := g.Do(key, func() (any, error) {
		// Do not use the first caller's ctx: if that caller cancels, every waiter fails.
		lctx, cancel := context.WithTimeout(context.WithoutCancel(ctx), 2*time.Second)
		defer cancel()
		p, err := db.LoadProduct(lctx, id)
		if err != nil {
			return nil, err
		}
		rdb.Set(lctx, key, encode(p), ttlJitter(5*time.Minute))
		return p, nil
	})
	if err != nil {
		return nil, err
	}
	return v.(*Product), nil
}
```

Singleflight works inside one process. With N application servers, up to N queries reach the origin. For one query across the fleet, you need a shared lock.

#### One rebuilder for the fleet

```go
func rebuildOnce(ctx context.Context, key string, load func() ([]byte, error)) ([]byte, error) {
	lockKey, token := "lock:"+key, randToken()
	ok, _ := rdb.SetNX(ctx, lockKey, token, 5*time.Second).Result() // SET NX PX 5000
	if !ok {
		// another reader rebuilds: return the stale value if there is one, else retry once
		if b, err := rdb.Get(ctx, key).Bytes(); err == nil {
			return b, nil
		}
		time.Sleep(50 * time.Millisecond)
		return rdb.Get(ctx, key).Bytes()
	}
	defer releaseLock(ctx, lockKey, token) // Lua: DEL only if GET == token
	b, err := load()
	if err != nil {
		return nil, err
	}
	rdb.Set(ctx, key, b, ttlJitter(5*time.Minute))
	return b, nil
}
```

`SET NX PX` takes the lock with a lease. The `PX` lease frees the lock if the holder crashes during the rebuild. The release is a compare-and-delete in Lua: it deletes the lock only if it still holds this reader's token. Without it, a slow holder whose lease expired can delete the lock of the next holder.

#### Soft TTL

Store a logical deadline inside the value, shorter than the Redis TTL. Past that deadline, return the old value at once and start one guarded refresh.

![Soft TTL and hard TTL: fresh, stale with background refresh, and expired](assets/caching-and-read-scaling/06-soft-hard-ttl.svg)

```go
type Entry struct {
	Val     []byte
	SoftTTL time.Time // logical deadline, for example now+60s; the key's hard TTL is longer
}

func Get(ctx context.Context, key string) []byte {
	e := load(key) // hard TTL >> soft TTL, so the key is still present after the soft deadline
	if time.Now().Before(e.SoftTTL) {
		return e.Val // fresh
	}
	go refreshAsync(ctx, key) // refreshAsync takes lock:{key} first, so only ONE refresh runs
	return e.Val
}
```

#### Probabilistic early refresh (XFetch)

Each reader decides on its own to refresh early. The probability rises as expiry gets near, so one reader usually refreshes the key before the herd arrives, with no lock. Store `delta` (the time the last rebuild took) and the absolute `expiry`. Refresh when `now − delta·β·ln(rand) ≥ expiry` ([Vattani, Chierichetti, Lowenstein, VLDB 2015](https://www.vldb.org/pvldb/vol8/p886-vattani.pdf)).

```go
func shouldRefresh(delta time.Duration, expiry time.Time, beta float64) bool {
	// -ln(rand) is a random positive number. The gap does not depend on now;
	// the time left until expiry gets smaller, so the chance that gap > time left rises.
	gap := time.Duration(float64(delta) * beta * -math.Log(rand.Float64()))
	return time.Now().Add(gap).After(expiry)
}
```

A large `delta` makes a slow-to-rebuild key refresh earlier. Use `β ≈ 1`; a value above 1 refreshes earlier.

#### TTL jitter

Never give one fixed TTL to keys that you write together, for example in a deploy that warms a million keys or in a bulk import. Spread the expiry across a window.

![TTL jitter: keys written together expire at one instant without jitter, and across a window with jitter](assets/caching-and-read-scaling/07-ttl-jitter.svg)

```go
func ttlJitter(base time.Duration) time.Duration {
	// ±10 % jitter: keys written together expire across a window of 20 % of the TTL.
	return base + time.Duration(rand.Int63n(int64(base/5))) - base/10
}
```

For a 300 s TTL, the keys expire between 270 s and 330 s.

### Step 9: hot keys

Traffic is not uniform. A few keys get a large share of reads, and a long tail of keys gets few reads each.

![Read traffic by key: a few hot keys and a long tail. One hot key stays on one cache shard.](assets/caching-and-read-scaling/08-hot-keys.svg)

Hot keys come from:

- A celebrity profile, for example 1 user in 100M that gets 1 % of profile reads.
- Metadata of a viral video.
- A popular short URL (`bit.ly/<viral>`).
- Global configuration or a feature flag.
- The top entries of today's leaderboard.
- The top product during a launch or Black Friday.
- The login route at 9 AM on Monday.

A cache cluster places each key on one shard. More shards do not help a single key: the shard that owns it takes all its reads and spends all its CPU on it. A database replica set is different: every replica has every row, so replicas share the reads of a hot row.

| Mitigation | How it works | Trade-off |
|---|---|---|
| CDN or edge cache | Hot public reads stop at the edge; the origin sees a small fraction | Only for public, cacheable responses |
| Key replication | Copy the hot key to N keys (`k#0..k#N-1`) on different shards; each reader picks one at random | You must invalidate all N copies |
| Replica reads | Redis Cluster replicas serve reads after `READONLY` | Replica reads can lag |
| Local in-process cache | Each app instance holds the value for a short TTL, for example 1 s | N stale copies, but the staleness has a limit |
| Sharded list | Split a hot list into parts (`feed:user:X:shard:0..N`) so one update does not invalidate all of it | Reads must merge the parts |
| Pre-warming | Load the hot keys into the cache before a launch | You must predict which keys will be hot |
| Read coalescing | The cache library merges concurrent misses into one origin fetch | Waiters get extra latency |
| Dedicated capacity | Move the hot key to its own cache instance or service | More operations work |
| Split immutable from mutable | A video title changes rarely (long TTL); its view count changes all the time (counter store) | More parts to compose |

![A single blob with a counter is rewritten on every view; split metadata and counter by how often they change](assets/caching-and-read-scaling/09-hot-key-decomposition.svg)

A blob that holds both the title and the view count changes on every view, so the whole blob is invalidated 100 times per second. Split it. The metadata stays cached for a day. The counter lives in its own store with its own consistency model, and the read endpoint composes the two.

### Step 10: materialized views

A materialized view is a durable read model, precomputed from the SoT. The read path depends on it, so it must be durable and rebuildable. Use one when the read shape does not match the write shape, for example a timeline or a leaderboard.

| Aspect | Cache | Materialized view |
|---|---|---|
| Durability | Lossy; it can disappear | Durable, persisted |
| Rebuild cost | Low; it refills on misses | Can be very high |
| On a miss | Falls back to the origin | No origin: the view is the read path |
| Freshness | TTL and invalidation | Projection lag |
| Complexity | Lower; key-value | Higher; pipeline, idempotency, schema changes |

Common forms:

- A CQRS read model: write-side events build read tables.
- An event-driven projection: a CDC stream feeds an indexer or a denormalized table.
- A precomputed feed: a fanout job builds each user's timeline (Twitter, Instagram).
- An aggregate table: hourly or daily rollups for dashboards.
- A search index: Elasticsearch, built from CDC.

![Event-driven projections: writer, SoT, event bus, and durable read views](assets/caching-and-read-scaling/10-projection-pipeline.svg)

The projections are durable, so the reads they serve still work when the SoT is down.

#### A projection consumer

A projection reads events in order, applies each one to a read store, and records how far it has read.

```go
// Consume tweet-created events; apply each one to per-follower timeline rows.
func (p *TimelineProjection) Run(ctx context.Context) error {
	for {
		batch := p.consumer.Poll(ctx, 500)             // ordered within a partition
		for _, ev := range batch.Events {
			if err := p.apply(ctx, ev); err != nil {   // idempotent (see below)
				return err                             // crash → reprocess from the last commit
			}
		}
		p.consumer.Commit(batch.LastOffset())          // commit AFTER apply (at-least-once)
	}
}
```

Two rules make this safe:

1. Commit the offset only after the write succeeds. Commit-then-apply loses events on a crash. Apply-then-commit processes the last batch again after a crash, which is safe because `apply` is idempotent.
2. Make `apply` idempotent and tolerant of duplicate and out-of-order events. At-least-once delivery and partition rebalances can deliver an event twice. Every event carries a monotonic `version` (a log offset, an `updated_at`, or a per-aggregate sequence), and the write applies only if it is newer than the row.

The read model has the shape of the read. A home timeline read is "the newest N tweets for user U, paged by cursor", so the projection writes one row per `(follower, tweet)`. One tweet-created event becomes thousands of follower rows on the write side, and each read is one indexed range scan.

```sql
CREATE TABLE timeline (
  user_id  BIGINT      NOT NULL,   -- the follower; every read is "by user_id"
  tweet_id BIGINT      NOT NULL,
  author   BIGINT      NOT NULL,
  ts       TIMESTAMPTZ NOT NULL,
  version  BIGINT      NOT NULL,
  PRIMARY KEY (user_id, tweet_id)  -- identity of a row; the target of ON CONFLICT
);
-- read: WHERE user_id = $1 AND (ts, tweet_id) < ($2, $3) ORDER BY ts DESC, tweet_id DESC LIMIT $4
CREATE INDEX timeline_by_time ON timeline (user_id, ts DESC, tweet_id DESC);

-- Older or duplicate events do nothing; newer events win. Replays are safe.
INSERT INTO timeline (user_id, tweet_id, author, ts, version)
VALUES ($1, $2, $3, $4, $5)
ON CONFLICT (user_id, tweet_id) DO UPDATE
  SET author = EXCLUDED.author, ts = EXCLUDED.ts, version = EXCLUDED.version
  WHERE timeline.version < EXCLUDED.version;
```

The primary key is `(user_id, tweet_id)`, because `ON CONFLICT` needs a unique constraint on exactly those columns. PostgreSQL does not accept `DESC` inside a `PRIMARY KEY` clause, so the time order goes in a separate index. The row-value cursor `(ts, tweet_id)` does not skip rows with the same timestamp.

For a ZSET timeline in Redis, keep the applied `version` in a hash beside the ZSET. A Lua script does the check and the `ZADD` as one atomic step.

Writes are expensive (fanout), and reads are simple and predictable. For celebrities, the fanout is too large, so the system merges their tweets at read time (see the worked examples in section 10).

#### Backfill, rebuild, and schema changes

A view is derived, so you must be able to build it from zero: for a new view, a projection bug fix, or a schema change.

- Replay from the log. If the log keeps the full history, reset the consumer to offset 0 and apply every event again. Idempotent applies make this safe while the live view serves reads.
- Snapshot and catch up. If the log does not keep the full history, copy a consistent snapshot of the SoT into the new view. Record the log offset at the snapshot, and replay events from that offset.

You cannot change a live multi-terabyte view in place. Build the new version beside the old one:

```text
1. Start timeline_v5 (new schema) as a second projection of the same event stream.
2. Backfill it (replay, or snapshot and catch up) while timeline_v4 serves reads.
3. Wait until the v5 consumer lag is about 0.
4. Switch reads from v4 to v5: bump the version in the key or table name.
5. Keep v4 for a rollback window, then drop it.
```

The version segment in keys and table names lets two read models run at the same time and lets you switch in one step.

A projection usually fails because it gets behind the log. Measure consumer lag as `latest log offset − committed offset`, and also in seconds (event time against now). Show a per-view watermark ("data as of T") so the UI can render `last_updated`. Alert when lag exceeds the freshness target. Partition the consumer by `user_id` when one partition cannot keep up.

Use a durable view instead of a cache when:

- The read path must stay up when the cache is cold.
- The SoT cannot answer this query shape at all, so a miss has no fallback.
- A rebuild after cache loss is too slow, for example a feed rebuilt from zero.

A cache can still sit in front of the view for sub-millisecond reads.

### Step 11: CDN and HTTP caching

A CDN is a cache near the user. HTTP headers control it, and its key is the URL plus the `Vary` headers ([RFC 9111](https://www.rfc-editor.org/rfc/rfc9111)).

| Header | Meaning |
|---|---|
| `Cache-Control: public, max-age=3600` | Any cache can store it for 1 hour |
| `Cache-Control: private, max-age=60` | Only the user's browser can store it |
| `Cache-Control: no-store` | No cache stores it (sensitive responses) |
| `Cache-Control: stale-while-revalidate=60` | After `max-age` ends, serve the stale copy for up to 60 s while it revalidates in the background ([RFC 5861](https://www.rfc-editor.org/rfc/rfc5861)) |
| `Cache-Control: stale-if-error=86400` | Serve the stale copy for up to 24 h if the origin returns an error |
| `Cache-Control: max-age=31536000, immutable` | Cache for 1 year and do not revalidate ([RFC 8246](https://www.rfc-editor.org/rfc/rfc8246)); only for versioned URLs |
| `ETag: "v-42"` | Strong validator; the client sends `If-None-Match`, and the server returns 304 if nothing changed |
| `Vary: Accept-Language, Accept-Encoding` | The cache key includes these request headers |
| `Surrogate-Key: doc-42 tenant-acme` | Tags for group purges (Fastly) |

Rules:

- Public and the same for every user: cache with a long TTL.
- Personalized: do not cache at the edge, or partition the key by user (rare and expensive).
- Authenticated: a shared cache does not reuse a response to a request with an `Authorization` header unless the response says `public`, `s-maxage`, or `must-revalidate` (RFC 9111, section 3.5). Add `Vary: Authorization` only if you want one edge entry per user.
- Changes over time: use versioned URLs (`/static/app.7f3a2c.js`) with `Cache-Control: max-age=31536000, immutable`.
- Never cache a response with `Set-Cookie` at a shared cache.

> [!CAUTION]
> The largest CDN mistake is a personalized response with `Cache-Control: public`. The next user gets your account page. Send `Cache-Control: private` (or `no-store`) on every response that depends on who asks.

Purge methods, cheapest first:

- Versioned URLs. Publish a new URL and stop the links to the old one. No purge is needed.
- Purge by URL. Targeted; propagates in seconds.
- Purge by surrogate key. Purges a group of related objects, for example `tenant-acme`.
- Soft purge. Marks the object stale but keeps it, so `stale-if-error` can still serve it.

| System | What the edge caches | Key | Invalidation |
|---|---|---|---|
| Video segments | DASH or HLS segments | Versioned URL per segment | Immutable; a new encode gets new URLs |
| Profile images | JPEG or WebP | URL contains a content hash | Immutable; a new upload gets a new hash |
| Product page HTML (mostly static) | Public HTML | URL plus `Vary: locale` | Purge on price change; short TTL as fallback |
| URL shortener redirect | 301 or 302 with a `Location` | Short code in the URL | Explicit `max-age`; surrogate key per code; purge on delete |
| Public API listings | JSON list | URL plus filter parameters | `Cache-Control: max-age=30, stale-while-revalidate=60` |

> [!WARNING]
> Browsers cache a 301 with no `Cache-Control` for a long time, because 301 is cacheable by default. A CDN purge does not reach those browsers. If a deleted short URL must stop within minutes, send an explicit `max-age` with the 301, or use 302 or 307.

### Step 12: negative caching

A negative cache stores the fact that a key does not exist, so repeated lookups for it do not reach the origin. Use it for deleted users, scanned IDs, password resets for unknown email addresses, public 404s, and enumeration probes (`/user/1`, `/user/2`, ...).

```text
on miss:
  v = db.get(k)
  if v is None:
    cache.set("neg:" + k, "MISS", ttl=30s)
    return None
  cache.set(k, v, ttl=300s)
  return v
```

Risks:

- A new object is invisible for the negative TTL. Keep the TTL short (10 to 60 s), or delete the negative entry on create.
- Do not show existence through timing or headers. A 403 must look the same whether the resource exists or not.
- A scanner that asks for 10M keys that do not exist fills the cache with junk and evicts hot entries. Cap the negative cache size, scope it by client IP, or put a Bloom filter in front.

### Step 13: permission caches

A stale permission decision can be a security incident. A permission check on every request is expensive at scale. The cache design must handle both facts.

- A stale allow (a cached "yes" after a revoke) is dangerous. The user keeps access you removed.
- A stale deny (a cached "no" after a grant) is an inconvenience. It is not unsafe.

Design the cache asymmetrically: keep allows short, invalidate allows on revoke, and let denies live longer if that helps.

| Pattern | Use |
|---|---|
| Short-TTL ACL cache (10 to 60 s) | Read-heavy systems where seconds of staleness are acceptable |
| Event-driven invalidation on revoke | A pub/sub or invalidation bus sends deletes to the caches in every region |
| Policy version in the key | Bump the version to invalidate every decision |
| Recheck the SoT for privileged actions | Destructive or financial actions skip the cache |
| Tenant in every key | Never cache a decision across tenants |
| Subject, relation, object key | `acl:v4:{tenant}:{user}:read:{doc}` |

![Permission cache: the ACL cache sits between the app and the authorization service; an invalidation bus sends revokes to every region](assets/caching-and-read-scaling/11-permission-cache.svg)

```text
Read /doc/abc by user u_77 in tenant_acme:

1. Check acl:v4:acme:u_77:read:abc
   - hit "ALLOW" -> serve
   - hit "DENY"  -> 403
   - miss -> call the authz service (SoT)
2. Cache the decision with TTL=30s
3. On the event "revoke u_77 read abc",
   publish an invalidation -> delete acl:v4:acme:u_77:read:abc in all regions

For destructive actions (delete, share-with-public):
   skip the cache; always check the SoT.
```

Common mistakes:

- A 1-hour TTL on permission decisions. A revoke then takes 1 hour.
- A local copy of the whole policy bundle with no push invalidation.
- A key with no tenant prefix. A user in tenant B gets a cached allow from tenant A.

### Step 14: counters and aggregates

A counter changes much more often than the entity it belongs to. A counter inside an entity cache invalidates the entity on every increment.

| Pattern | How it works | Use |
|---|---|---|
| Sharded counter | N shards per logical counter; a writer picks a shard; a reader sums them | View counts, likes |
| Periodic merge | Increment in process memory; flush to a central store every N seconds | High-QPS counters where the exact value at each millisecond does not matter |
| Approximate counter | HyperLogLog (unique counts), Count-Min sketch (frequencies) | Unique visitors; top-K with limited memory |
| Top-K materialization | A periodic job rebuilds the top-K from the SoT | Leaderboards, trending lists |
| Leaderboard cache | Redis sorted set, with a periodic snapshot for cold start | Top players today |

Cache the entity (title, image) for hours. Store the counter separately; it can be approximate. Compose them at read time.

### Freshness tiers

Set freshness per access pattern.

| Tier | Meaning | Examples |
|---|---|---|
| Strong read-after-write | After a write returns, every reader sees it | Payment status, account balance, "did my comment post" |
| Read-your-writes | The writer sees the write at once; others can lag | The editor's own profile update, a draft document |
| Bounded staleness | Readers can be stale up to a known limit, for example 5 s | Feed timeline, search results, product price |
| Eventual | Readers converge, with no time limit | Follower count, "trending" |
| Approximate | The value is an estimate by design | View count, like count, rounded follower count |

| Read | Tier | What it means for the design |
|---|---|---|
| Payment status after checkout | Strong | Read the SoT. Cache only terminal states (succeeded, failed), never `pending`. |
| Profile edit "did it save" | Read-your-writes | Read the primary after a write, or delete the key before the redirect |
| Home feed | Bounded (seconds) | Precomputed timeline in a materialized view |
| Video view count | Approximate | Counter store, eventual merge, no invalidation per increment |
| Product price | Bounded (seconds) | Short TTL and a purge event on price change |
| Permission revoke | Near-strong | Short-TTL ACL cache, invalidation on revoke, SoT check for privileged actions |
| Feature flag change | Bounded (10 to 60 s) | Push or short poll to a local cache |

> [!CAUTION]
> Strong consistency for every read costs too much, and most reads do not need it. Eventual consistency for every read is worse: money and permissions cannot be eventual.

## 5. Logical vs Physical

| Logical idea | Physical form |
|---|---|
| Object cache entry | One Redis string key, `user:v3:123`, that holds `msgpack` bytes, with a TTL |
| Schema version | A segment in the key name (`v3`); old keys stay until eviction or TTL |
| List cache | A Redis ZSET of IDs (`post:42:comments:ids`) plus one string key per body |
| Generation | A small Redis key whose value is part of every key in the class |
| Soft TTL | A timestamp field inside the cached value; Redis knows only the hard TTL |
| Rebuild lock | A Redis key `lock:{k}` set with `SET NX PX`, released by a Lua compare-and-delete |
| Lease (memcache) | A token the cache returns on a miss; the cache rejects a set with an old token |
| Local cache | A hash map and a linked list in each process's heap |
| Negative entry | A key such as `neg:user:{user_id}` with the value `MISS` and a short TTL |
| Permission decision | One key per (subject, relation, object), value `ALLOW` or `DENY` |
| Materialized view | Database rows (`timeline`) plus a committed consumer offset |
| CDN object | An HTTP response stored at each POP, keyed by URL and the `Vary` headers, tagged with surrogate keys |
| Client cache | The browser HTTP cache or an app database on the device |

## 6. Variants and Settings

| Setting | Typical value | Trade-off |
|---|---|---|
| Object TTL | 5 to 60 min | Longer: higher hit rate, longer stale tail after a lost delete |
| Price or stock TTL | 5 to 30 s | Shorter: fresher, more origin load |
| Permission TTL | 10 to 60 s for allows | Shorter: faster revoke, more authz calls |
| Negative TTL | 10 to 60 s | Longer: fewer origin hits for missing keys, longer invisibility after create |
| Local cache TTL for hot keys | 1 to 5 s | Longer: less load on the shared cache, more drift between instances |
| Soft TTL / hard TTL | For example 60 s / 300 s | A larger gap allows stale reads for longer during an origin outage |
| Rebuild lock lease | 5 s | Must exceed a normal rebuild; too long blocks rebuilds after a crash |
| TTL jitter | ±10 % | More jitter spreads expiry more and makes TTLs less predictable |
| XFetch `β` | 1 | Above 1 refreshes earlier and adds origin load |
| Cache client timeout | About 5 ms | Too long: a slow cache slows every request; too short: false misses |
| Query cache scope | Top-K queries, TTL 30 to 60 s | A larger K uses more memory for a lower hit rate on each extra key |
| CDN `max-age` / `stale-while-revalidate` | 30 s / 60 to 300 s for public lists | Longer: less origin load, older content |

## 7. Failure Modes

| Failure | Cause | What users see | Mitigation | Metric or alert |
|---|---|---|---|---|
| Cold cache | Deploy, restart, new region | Higher latency during warm-up | Pre-warm the top-N keys; gradual rollout; SWR from the old cache | Hit rate; origin QPS during deploys |
| Cache down | Redis cluster unreachable | Errors if the origin cannot take the load | Circuit breaker on the cache; local cache; origin fallback with a concurrency cap | Cache error rate; origin QPS |
| Cache slow | Latency spike to 200 ms | Every request waits; often worse than a cache that is down | Hard timeout on the cache (about 5 ms), then the origin or a stale value | Cache p99 above 5 ms |
| Stale value after a write | Lost delete; the stale-fill race | Old data until the TTL | TTL as a safety net; retried deletes; leases or versioned sets | Stale age p99 |
| Stale value from a lagging replica | The cache was filled from a replica after a write | Old data for the full TTL | Fill from the primary after writes; versioned set | Replica lag p99; stale age |
| Invalidation event lost | Bus or consumer failure | Old data until the TTL | Idempotent retries; periodic sweep; versioned keys | Consumer lag; dead letters |
| Replica lag spike (30 s) | Load or a long transaction on the replica | Read-after-write failures | Lag-aware routing; send critical reads to the primary | Replica lag above N seconds |
| CDN serves old content | Failed or slow purge | Old content worldwide | Versioned URLs; purge; emergency cache bust | CDN purge latency; CDN hit ratio |
| Hot key expires | Fixed TTL on a hot key | Latency spike; origin overload | Singleflight, lock, soft TTL, jitter | Origin QPS spike; miss-rate spike |
| Hot shard | One key gets a large share of reads | Latency on that shard only | Key replication, local cache, edge cache | Per-shard CPU; top-1 key share of QPS |
| Projection falls behind | Write volume above consumer throughput | Stale view | Parallelize the consumer; backpressure; alert on lag | Projection lag above the freshness target |
| Redis resharding | Slot migration | Latency spikes; some errors | Client retries with backoff; slot-map refresh; no migrations at peak | `MOVED`/`ASK` rate; cache errors |
| Stale permission allow | Long TTL; missed revoke event | Access after a revoke | Short TTL; revoke invalidation; SoT check for privileged actions | Time from revoke to delete |
| Cross-tenant value | Key without a tenant | Another tenant's data | Tenant prefix in every key; a CI test that rejects keys with no prefix | Key-format check failures |

Name the category before you name the fix:

![Failure triage: wrong data, no data, and slow data, each with its own mitigations](assets/caching-and-read-scaling/12-failure-triage.svg)

- Wrong data (stale, wrong tenant, leaked permission): a correctness incident.
- No data (cache down, miss storm): an availability incident.
- Slow data (slow cache, replica lag): a latency incident.

Observability:

| Metric | Why it matters | Typical alert |
|---|---|---|
| Hit rate | Main efficiency signal | Drop of more than 10 % from baseline |
| Hit rate per key class | The total hides a regression in one class | Anomaly per class |
| Miss rate | Tracks origin load | Spike: probable stampede |
| Origin QPS and DB fallback QPS | The load that still reaches the origin | Spike, whatever the hit rate |
| Cache latency p50 and p99 | A slow cache is worse than no cache | p99 above 5 ms for a distributed cache |
| Cache error rate | Network, cluster, timeouts | Above 0.1 % |
| Hot-key distribution | Finds skew before users do | Top-1 key above X % of QPS |
| Eviction rate | Cache too small, or junk entries | High for a sustained period |
| Memory use and fragmentation | Sizing | Above 80 % for a sustained period |
| Stale age p99 | Age of the oldest value served | Above the business limit |
| Replica lag p99 | Read-after-write failures | Above N seconds |
| Projection lag | View drift | Above N seconds |
| CDN hit ratio | Edge effectiveness | Drop from baseline |
| Rebuild duration | Time to refill a key; sets the herd size | Tail anomaly |

| Dashboard | Panels |
|---|---|
| Cache overview | Hit rate, misses, evictions, memory, errors, per region |
| Per key class | `user:`, `feed:`, `acl:` |
| Hot keys | Top-N by QPS and by latency |
| Origin pressure | DB QPS, p99, queue depth |
| Lag | Replica, projection, CDN purge |

## 8. What This Does Not Solve

- A cache does not make a slow query fast. It hides the query until the first miss storm. Fix the index first.
- A cache does not give strong consistency. Cache-aside with delete-on-write still has the stale-fill race. Reads that must be strong go to the SoT.
- Replicas do not give read-your-writes. You need routing or a position check.
- More cache shards do not fix one hot key. You need key replication, a local cache, or the edge.
- A materialized view does not give read-after-write. It lags by the projection lag.
- A CDN purge does not reach browsers that already hold a cacheable response.
- A cache is not a system of record. Sessions are the usual exception. Redis with AOF or replication holds them, the lookup is by token, and a miss falls back to an identity check.

Fail open or fail closed:

| Decision | Choice |
|---|---|
| Cache down on a public read | Fail open to the origin, with a concurrency cap |
| Authorization service down, read-only action | Serve the cached decision until the TTL (fail open, limited) |
| Authorization service down, privileged action | Fail closed |
| Configuration or flag service down | Keep the last known values; new processes use compiled defaults |
| Payment status SoT down | Show "processing"; never invent a status |
| Counter service down | Show an approximate value ("many views") |

## 9. Numbers

| Quantity | Value |
|---|---|
| Local in-process cache read | Microseconds |
| Distributed cache read (Redis, Memcached) | 1 to 5 ms with the network hop; alert at p99 above 5 ms |
| Read replica query | 5 to 50 ms |
| CDN edge hit | 5 to 30 ms |
| Replica lag | Under 1 ms to seconds; 30 s during spikes |
| Projection lag | Seconds |
| CDN purge propagation | Seconds to minutes |
| Object cache effect on the primary | 10x to 1000x less load |

Capacity math:

```text
origin load      = total reads × (1 − hit rate)
                   200,000/s × (1 − 0.99) = 2,000/s
                   200,000/s × (1 − 0.95) = 10,000/s

stampede herd    = read rate × refill time
                   50,000/s × 20 ms  = 1,000 concurrent origin queries
                   50,000/s × 200 ms = 10,000

bandwidth        = 200,000/s × 2 KB = 400 MB/s ≈ 3.2 Gbit/s

jitter window    = 300 s ± 10 % → 270 s to 330 s
```

## 10. Interview Use

Introduce caching after you list the read patterns and their freshness tiers.

Spoken frame:

> "This read is a point lookup at 200K QPS, and a few seconds of staleness is fine. The SoT is the users table. I use cache-aside with `user:v3:{id}` and a 10-minute TTL. A write updates the DB and then deletes the key. Singleflight and a soft TTL protect the hot keys. If Redis is down, I fall back to the DB with a concurrency cap."

### The read-scaling loop

![The 14-step read-scaling loop with exits at steps 5 and 6](assets/caching-and-read-scaling/13-read-scaling-loop.svg)

1. List the read access patterns: `getUserById`, `listOrdersByUser`, `searchProducts(q)`, `getFeed(user, cursor)`.
2. Give QPS and latency targets per pattern. Give p50 and p99 separately.
3. Give the freshness tier per pattern. Payment status is not feed metadata.
4. Name the SoT: which store owns the write.
5. Decide if an index is enough.
6. Decide if read replicas are enough. If the primary runs out of CPU on varied queries, replicas can beat a cache.
7. Decide what to cache: object, list, query result, aggregate, rendered HTML, or a permission decision.
8. Design the key: namespace, version, tenant, locale, variant.
9. Choose TTL and invalidation: TTL, explicit delete, events, versioned keys.
10. Design the miss path: coalesce, fall back, rebuild, fail open or closed.
11. Add stampede protection: singleflight, soft TTL, jitter, refresh-ahead.
12. Handle hot keys: edge, local cache, replication, split hot-mutable from hot-immutable.
13. Define cache failure: what does "Redis down" mean for this endpoint?
14. Define observability and SLOs: hit rate, miss rate, origin QPS, stale age, lag.

Steps 5 and 6 are exits. If an index or a replica meets the need, stop there.

### Decision rules

| Question | Yes | No |
|---|---|---|
| Is the query slow because of the plan or IO? | Add or fix an index | Same small set of answers read again and again? Yes: cache. No: another store (search index, view) |
| Does the primary run out of CPU on varied queries? | Read replica | One query shape is 80 %+ of reads? Yes: cache that shape. No: consider both |
| Can the origin survive a cold cache? | Cache | The origin cannot answer this shape: materialized view |
| Is the response public and the same for all users? | CDN | Clean partition by tenant, region, or locale? Yes: CDN with `Vary` or a per-tenant key. No: origin cache |
| Is staleness of minutes acceptable? | TTL only | Can you observe writes (CDC, events)? Yes: events plus a TTL. No: short TTL and targeted purge |
| Rare writes, and reads need fresh-after-write? | Write-through | Cache-aside |
| Is the read user-facing and latency-critical? | SWR with a limited grace window | Block on refresh |
| Is the value the same on every instance, and rarely changed? | Local in-process cache | Per-entity and shared? Yes: distributed cache. No: both, with local as L1 |
| Is the result set fixed by the query shape, with high reuse? | Query-result cache | Cache the entities (object cache) |

### Worked examples

| System | Pattern and freshness | Layers and keys | Invalidation | Stampede and hot keys | Failure behavior |
|---|---|---|---|---|---|
| URL shortener redirect (`bit.ly/abc`) | Point lookup by code; >100K QPS; viral spikes; a deleted code stops within minutes. SoT: `(short_code, long_url, owner, deleted_at)` | CDN caches the redirect with a surrogate key per code; Redis `short:v1:{code}` → `{url, owner, status}` TTL 1 h; `neg:short:v1:{code}` TTL 30 s; DB primary key on the code | On delete or edit: delete the key and purge the surrogate key; explicit `max-age` on the 301 | Singleflight on `lock:short:v1:{code}`; soft TTL; CDN takes about 95 % of reads (example); local cache TTL 1 s in the redirect service | Redis down: DB with a rate limit. DB down: CDN `stale-if-error` |
| Product detail page | Object by ID; price in seconds, stock near real time, name and images in minutes. SoT: product DB, inventory service, pricing service | CDN `max-age=30, stale-while-revalidate=120`; `product:meta:v3:{id}` TTL 1 h; `product:price:v2:{id}:{region}` TTL 30 s; `product:stock:v2:{id}:{region}` TTL 5 s; replica for less-hot products | Price event: delete price keys and purge the CDN. Meta change: delete the meta key. Stock: write-through | Refresh-ahead on the top 1 % of products; jitter; singleflight; pre-warm launch products | Pricing down: SWR returns the last price during grace. Stock down: "limited availability". Never block the page on the slowest dependency |
| Twitter home timeline | Per-user paged read, very high QPS, seconds of staleness. SoT: tweet store and follow graph | Push: materialized timeline per user for normal authors. Pull: celebrity tweets merged at read. Cache `timeline:v4:user:{user_id}:page:{cursor}` TTL 60 s | A new tweet: fanout appends to follower timelines and bumps `gen:user:{user_id}` | Per-user keys are not globally hot. The hot spot is the write fanout for celebrities | Cache down: read the view. Consumer lag: slightly stale feed, shown as `last_updated` |
| YouTube metadata and playback | Metadata in minutes; view count approximate; segments immutable. SoT: video DB, counter store, object storage | CDN segments with versioned URLs (`segment-007.v3.mp4`) and `immutable`; `video:meta:v2:{id}` TTL 1 h; `video:counter:{id}` sharded | Metadata change: delete the meta key. New encode: new URLs, no purge | Singleflight on the meta key; replicate the #1 trending video's key to several shards | Counter down: "many views". Meta down: SWR or the view |
| Slack channel history | Paged, newest first, bursty on channel open. SoT: append-only message store | `channel:v2:{cid}:page:{cursor}` TTL 60 s for the tail, longer for old pages; local cache for very hot channels | New message: delete the latest page, or bump a generational cursor | `#general` in a 50K-employee tenant: replicate the tail across shards; short TTL plus push on new message | Cache down: read the store with a rate limit. Store slow: partial history with a retry banner. Miss: index on `(cid, ts < cursor)` |
| API gateway route config | Lookup per request; very high QPS; small data set. SoT: etcd, Consul, or a config service | Full config snapshot in each gateway process | Watch or pub/sub push; periodic full reload as a safety net | Reload events: serialize fetches with jitter | Config service down: keep the last config; fail closed only if explicit |
| Feature flags | Per-request evaluation; 10 to 60 s staleness | SDK in-process cache, streaming updates; optional regional cache | Streaming or short poll | Kill-switch flip: streaming plus jitter | Flag service down: last known values; new processes use compiled defaults |
| Document permission check | `(subject, relation, object)`; revoke within seconds. SoT: Zanzibar-style or RBAC store | `acl:v4:{tenant}:{subject}:{relation}:{object}` TTL 30 s; optional local cache TTL 5 s | Revoke event: delete in every region; high-risk actions skip the cache | Public-share toggle on a popular doc: singleflight per key | Authz down: fail closed for privileged actions; stale reads for read-only |
| Leaderboard (top 100) | Minute-level freshness; near real time during contests. SoT: score events | Redis sorted set; periodic snapshot to a durable store; CDN with a very short TTL | Score writes update the sorted set | The board is one hot key: replicate it, or serve it from the CDN and local caches. Sharding by board ID does not split one board | Redis down: rebuild from the snapshot; pause updates briefly |
| Payment status | Read for `tx_id`; strong. SoT: transaction store | No general cache. Cache terminal states only, short TTL, never `pending` | Terminal transition: write-through or explicit set | Client polling: server-side rate limit; prefer webhooks. Hot per merchant at checkout peaks | SoT down: "processing"; never invent a status |

![Twitter timeline: push for normal authors, pull for celebrities, merged at read](assets/caching-and-read-scaling/14-timeline-push-pull.svg)

### Follow-up questions

| Question | Answer |
|---|---|
| What happens when this hot key expires? | Singleflight and a soft TTL give one rebuild; readers get the stale value during it; jitter stops neighbor keys from expiring at the same time. |
| What if Redis is unavailable? | A 5 ms timeout and a circuit breaker on the cache; fall back to the origin with a concurrency cap; a local cache takes the hottest reads. |
| How stale can this value be? | The TTL plus the invalidation lag. 5 s for this read. 30 s for permissions, with revoke events to cut the tail. |
| Who invalidates this key? | The writer on the SoT side, plus an event consumer for other regions. The TTL or a version bump recovers lost invalidations. |
| Can this cache serve stale permissions? | Stale deny, yes. Stale allow after a revoke, no: the revoke event deletes the key, and destructive actions skip the cache. |
| What is the warm-up plan? | Pre-warm the top-N keys from analytics; gradual rollout behind the load balancer; SWR serves last-good values. |
| A deploy changes the cached schema. Then what? | Bump the key version (`user:v3` → `user:v4`). Old entries are unreachable and expire. Origin load rises briefly. |
| How do you know the cache helps? | Hit rate per key class, origin QPS, p99, stale age, eviction rate. Alert on hit-rate drops and origin spikes. |
| What if replica lag is 30 s? | Route read-your-writes to the primary; position check on critical reads; never fill the cache from a replica right after a write. A long TTL does not help: it keeps a stale fill longer. |
| Does the cache scale with users or with data? | With the hot key class. Hot classes need replication or the edge; cold classes stay in the SoT. |
| What if the cache returns bad bytes? | The key carries the serializer version. A new serializer gets a new version, so new code never reads old bytes. |
| How do tenants stay apart in the cache? | A tenant prefix on every key, the tenant ID in the signed token, and a CI test that rejects keys without a prefix. |
| What if a CDN purge fails? | Versioned URLs are the main mechanism; purge is best-effort. For a critical change, publish a new URL. |
| Is the cache a system of record for anything? | Only sessions, with AOF or replication, and an identity check on a miss. |

### Drills

Design only the read path in 5 to 10 minutes.

| # | Prompt | Model answer |
|---|---|---|
| 1 | `GET /users/{id}`, 200K QPS, 2 KB, user-initiated edits | Cache-aside `user:v3:{id}` TTL 10 min; write DB then delete; singleflight; replica as fallback; p99 < 5 ms |
| 2 | `GET /users/{id}/friends` (IDs), 50K QPS, changes over weeks | List cache `friends:v2:user:{id}` TTL 5 min; delete on add or remove, or generational key `friends:v2:gen:{user}:list` |
| 3 | `GET /search?q=&filters=&sort=`, 30K QPS, long tail | Search index; result cache only for the top 1 % of queries (Zipfian), `search:v7:{hash(query_norm + filters + sort)}` TTL 60 s; singleflight; long tail skips the cache |
| 4 | One short code suddenly gets >100K QPS | CDN takes about 95 %; local cache TTL 1 s; `short:v1:{code}` TTL 1 h; singleflight; soft TTL; `stale-if-error` |
| 5 | 10 flags per request, 10K QPS per pod | SDK in-process snapshot; streaming or short poll; no network call in the request path; jitter and backoff on a flip; last known values on outage |
| 6 | `GET /users/{id}/orders?cursor=`, 5K QPS, fresh after checkout | Replica with lag-aware routing; cache page 1 only, `orders:v2:user:{id}:page:1` TTL 30 s, delete on order create; deep pages skip the cache |
| 7 | `canRead(user, doc)`, 20K QPS | `acl:v4:{tenant}:{user}:read:{doc}` TTL 30 s; revoke events; skip for destructive actions; shorter TTL for allow than deny |
| 8 | News homepage HTML, public, 100K QPS at peak | CDN `max-age=30, stale-while-revalidate=300, stale-if-error=86400`; one cacheable page; purge on editorial update |
| 9 | Near-real-time DAU for an admin panel | HyperLogLog in Redis, read every 30 s; aggregate table snapshot for cold start; no DB scan per read |
| 10 | `GET /recs/{user}`, 50K QPS, personalized | ML pipeline writes a materialized view; `recs:v3:user:{id}` TTL 5 min; cold users get a popular list; SWR |
| 11 | Stock ticker, prices fresh in seconds | WebSocket push; HTTP fallback `price:v2:{symbol}` TTL 1 s; CDN `max-age=1, stale-while-revalidate=5`; last known on origin failure |
| 12 | Slack: 100 newest messages, high churn | `channel:v2:{cid}:tail` updated by the message-write fanout; local cache TTL 5 s for very hot channels; older pages from the DB index |
| 13 | `GET /mentions/{user}`, fresh in seconds | Materialized view of mentions per user; cache page 1 TTL 30 s; a new mention bumps the generation key |
| 14 | Top 100 players by score | Redis ZSET updated by score events; read with `ZRANGE ... REV` (`ZREVRANGE` before Redis 6.2); CDN TTL 30 s; snapshot to S3 for cold start |
| 15 | Mobile bootstrap config, about 50 KB per launch | CDN `Cache-Control: public, max-age=300`; ETag conditional GET; bundled defaults offline |
| 16 | Avatars in many sizes | Versioned URLs `/avatar/{user}/{hash}.jpg`; image proxy for sizes; long `immutable` TTL; new upload, new hash |
| 17 | `GET /service/{name}`, 5K QPS, near static | Local cache TTL 60 s; etcd watch for push invalidation; last known on etcd outage |
| 18 | EU user reads a doc owned by a US tenant | Regional cache `doc:v3:eu-west:{tenant}:{doc_id}` TTL 5 min; invalidation bus copies deletes across regions; cross-region origin read within a latency budget; consider regional replicas |
| 19 | Unread notification badge | Counter per user; push to the client; `notif:count:v1:{user}` TTL 30 s; when the user opens the notifications page, write the new count (0) through to the cache; approximate is acceptable |
| 20 | Comment thread under a viral post, 10M views | Edge cache for anonymous reads; `post:{id}:comments:v1:page:{cursor}` TTL 60 s with SWR; singleflight per page; a new comment invalidates page 1 only |

### Rubric

Score each row out of 5. A staff answer scores 4 or more in every row; a senior answer scores 3 to 4. Below that, the answer is implementation, not design.

| Dimension | What a 5 looks like |
|---|---|
| Access patterns | Every read pattern, with QPS and latency per pattern |
| Freshness | A tier per pattern: strong, read-your-writes, bounded, eventual, approximate |
| SoT separation | Never treats a cache or view as the SoT; names the SoT |
| Key design | Namespace, version, tenant, variant; no collisions; easy to invalidate |
| Invalidation | TTL, delete on write, events where needed; a plan for lost events |
| Miss path | Limited, coalesced, degrades cleanly |
| Stampede | Singleflight, soft TTL, jitter, without a prompt |
| Hot keys | Names the hot key; picks edge, local, or replication |
| Failure | A specific plan for cache down, slow, stale, and lost invalidation |
| Permissions | Stale allow vs stale deny; revoke; tenant isolation |
| Observability | Hit rate per class, origin QPS, lag, hot-key distribution, stale age |

## 11. Quick Reference

```text
Read path:   client → client cache → CDN → gateway → local cache → distributed cache → replica → SoT
Each layer:  what, key, writer, invalidator, miss path, failure

Default:     cache-aside + delete after DB write + TTL safety net
Race left:   slow reader fills old value after the delete → lease, versioned set, short TTL
Never:       fill the cache from a lagging replica right after a write

Key:         entity:vN:{tenant}:{variant}:{id}    bump vN to change shape
Herd:        read rate × refill time               50,000/s × 20 ms = 1,000
Stampede:    singleflight (per process) → lock:{k} SET NX PX (fleet) → soft TTL → XFetch → jitter ±10 %
Hot key:     edge, local L1 (1 s), key copies k#0..k#N-1, split mutable from immutable
Replicas:    split hot-row reads; do not give read-your-writes; full copy each
Views:       durable; apply idempotently with a version check; commit offset after apply
CDN:         public + versioned URL + immutable; private on anything personal; 301 needs max-age
Permissions: allow short (10–60 s), invalidate on revoke, privileged actions skip the cache
```

| Pattern | Layer |
|---|---|
| Point lookup | Object cache |
| List by owner | List of IDs (ZSET) plus object cache, or generational keys |
| Search | Search index plus a result cache for hot queries |
| Aggregate | Counter store, sharded or approximate |
| Timeline | Materialized view plus cache |
| Blob | CDN |
| Permission | Short-TTL ACL cache plus revoke events |
| Config or flag | Local in-process cache plus push |

| Anti-pattern | Fix |
|---|---|
| "Add Redis" with no key or invalidation plan | Walk the 14-step loop |
| One `user:{id}` blob with mutable counters | Split metadata and counter |
| Long TTL on permissions | 10 to 60 s and revoke events |
| Personalized content with `Cache-Control: public` | `private` or `no-store` |
| A cache for every query | Cache only the head |
| No version in the key | `user:v3:` style keys |
| Cache filled from a replica after a write | Fill from the primary, or a versioned set |

> "I designed the read path per access pattern. Each pattern has a freshness budget. The cache is one of several derived layers. Keys are versioned and tenant-scoped, and both TTLs and write events invalidate them. The miss path is coalesced and limited. The edge and local caches take the hot keys. Every failure mode has a defined degraded behavior."

## 12. Related Notes

- [Index Design](../03-data-modeling/03-index-design.md): the index check before any cache.
- [Data Modeling and Key Design](../03-data-modeling/01-data-modeling-and-key-design.md): key shapes, and the cache stampede in key design.
- [Redis Internals](../04-storage/04-redis-internals.md) and [Redis as a Distributed System](../04-storage/05-redis-as-a-distributed-system.md): data structures, eviction, cluster slots, replica reads.
- [Replication](../05-scaling-data/01-replication.md): replica lag, read-your-writes, monotonic reads, failover.
- [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md): why one hot key stays on one shard.
- [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md): why a lock lease alone does not stop a slow holder.
- [Messaging and Streams](../08-async/01-messaging-and-streams.md) and [Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md): the event pipelines behind projections and invalidation buses.
- [Bloom Filters](../09-specialized-structures/01-bloom-filters.md): a filter in front of the negative cache.
- [Read-Heavy Feeds](../10-problems/02-read-heavy-feeds.md): the timeline design in full.
