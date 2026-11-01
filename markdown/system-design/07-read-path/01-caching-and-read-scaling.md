# Caching and Read Scaling

Your profile endpoint, `GET /users/{id}`, serves 200,000 reads a second. Each response is 2 KB, so the endpoint pushes 400 MB/s, about 3.2 Gbit/s, and every one of those reads is a query against the primary database. You already checked the plan and the query uses the primary key. There is nothing left to tune inside the query. The database is being asked the same small set of questions a few hundred thousand times a second and answering each one from scratch.

So you put Redis in front of it, and the load collapses. How far it collapses depends entirely on the hit rate:

```text
hit rate   reads that reach the DB (200,000/s total)
99 %       2,000/s
95 %       10,000/s     5x more than at 99 %
90 %       20,000/s
```

Read that table as a sensitivity curve rather than a set of options. Four percentage points of hit rate, the kind of drift nobody notices on a dashboard, is a five-fold increase in database load. And you will have sized the database for cache-hit traffic, because that is the traffic it saw the week after you shipped the cache. So the database falls over before the dashboard looks wrong.

The cache also gives you a second place where the answer lives, which means a second place where the answer can be wrong. It can return the value from before the last write. It can return another tenant's value if you forgot the tenant in the key. It can lose a hot key at the wrong moment and send ten thousand simultaneous readers to the database you just finished downsizing.

That is the real subject here. Caching is not a layer you add; it is a copy you take on responsibility for. Everything between the client and the database is such a copy:

![Layered read path from the client to the source of truth, with typical latency per layer](assets/caching-and-read-scaling/01-layered-read-path.svg)

The store that accepts the write is the **source of truth** (SoT). It is correct by definition, because "correct" means "agrees with it". Every other box in that figure is a **derived copy**: a replica, a cache, a materialized view, a search index, a CDN object, or a copy sitting on the user's device. A derived copy can be stale, it can be evicted, and it can be absent. Design each one for the moment it is wrong, because every one of them eventually is.

For each layer you add, you owe six answers:

1. What does it store?
2. Under which key?
3. Who writes it?
4. Who invalidates it?
5. What happens on a miss?
6. What happens when the layer itself fails?

This note works through the layers in the order you should actually consider them, cheapest first, and answers those six questions for each. By the end you should be able to take any read in a system and say which layers serve it, how stale it may be, and what users see when each layer breaks.

## 1. Fix the query before you add a tier

The first thing to rule out is that you are about to cache a mistake.

An **index** is a separate structure over one or more columns that the database updates inside the same transaction as the row. That transaction boundary is what separates an index from a cache: there is no window in which the index disagrees with the table, so you never reason about index staleness. It turns a scan into a lookup whose cost grows with the logarithm of the table size instead of with the table size.

An index and a cache both make a read faster, which is why they get confused, but they fix different problems. An index reduces the cost of one query. A cache reduces the number of queries. If your endpoint is slow because the plan shows a sequential scan over ten million rows, an index makes it fast and you are finished; there is no second copy and no staleness to manage. If the endpoint is slow because 200,000 clients want the same forty rows, the index is already doing its job perfectly and the database is still performing 200,000 index lookups per second. No index fixes that, and no cache fixes the sequential scan: on the first miss after a restart, the scan comes back.

A **covering index** includes every column the query projects, so the database answers from index pages alone and never touches the row. That is the strongest form of this fix, and it costs you on every write, because each extra column in the index is another thing to maintain and another page to keep in memory.

> [!CAUTION]
> Read the query plan before you add a cache. A missing index is cheaper to fix than a cache tier is to operate, and a cache in front of a bad query only hides it until the first miss storm, at which point you get the bad query and a cold cache at the same time.

An index removes wasted work inside a single query. When the plan is already optimal and the primary is still out of CPU, the next lever is more machines running that same optimal query.

## 2. Read replicas, and the bug they introduce

A **read replica** is an asynchronous copy of the primary that serves reads and accepts no writes from clients. The primary streams its changes to each replica, which applies them in order. See [Replication](../05-scaling-data/01-replication.md) for how that stream works and how replicas are built.

Reach for replicas when the primary is out of CPU or IO and the queries genuinely need the SQL engine: joins, range scans, ad hoc filters, anything where the set of queries is open-ended. Capacity then scales close to linearly. Four replicas serve roughly four times the reads, and that includes reads of one extremely popular row, because every replica holds every row. Hold on to that property, because it is exactly what a cache cluster cannot do, for reasons section 9 gets to.

The limits are elsewhere:

- **Lag.** A replica can be a millisecond behind, or thirty seconds behind under load or behind a long transaction.
- **Cost.** Each replica stores the entire data set, so you pay for a whole database to add read capacity to one hot table.
- **Writes.** A row that is hot for writes is not helped at all. Lock contention stays on the primary.
- **Latency floor.** A replica read is a network hop plus SQL parse, plan and execute, typically 5 to 50 ms. No amount of replicas gets you to one millisecond.

The lag is not an abstract concern, because it produces a specific bug the first week you route reads to replicas. A user edits their display name. The write commits on the primary. Your handler redirects them to their profile page, that `GET` goes to a replica forty milliseconds behind, and they see the old name. They press refresh, hit a different replica, and see the old name again. From their side the save silently failed. This is a **read-your-writes** violation, and it is the default behavior of naive replica routing, not an edge case.

Four ways to fix it, in increasing order of correctness and effort:

| Routing rule | Trade-off |
|---|---|
| Send reads that follow a write to the primary | Simple and correct for that request; spends primary CPU |
| Sticky session: pin the user to the primary for N seconds after any write | Correct for that user; complicates load balancing and connection pooling |
| Lag-aware routing: read the replica's reported lag, fall back to the primary above a threshold | Adapts to lag spikes; lag is reported with its own delay, so the threshold is a guess |
| Position check: read only from a replica at or past the write's log position | Genuinely correct; needs database support, such as `pg_last_wal_replay_lsn()` in PostgreSQL or `WAIT_FOR_EXECUTED_GTID_SET` in MySQL |

The position check is the only one of the four that is correct by construction rather than by timing. The write returns a log position, you carry it in the user's session or a cookie, and a replica may serve that user only once it has replayed past it.

One more replica hazard, because it surprises people during an incident rather than during design. After a failover the new primary is whichever replica was promoted, and the surviving replicas may be ahead of or behind it. Reads can briefly go backwards in time. And if your application cached the primary's address, it keeps writing to a machine that is no longer the primary until DNS or service discovery catches up.

So, replica or cache:

| Situation | Better choice |
|---|---|
| Many different ad hoc or analytical queries | Replica |
| One query shape at 100K QPS | Cache |
| A known set of small, very hot entities | Cache |
| Joins across several tables | Replica |
| Sub-millisecond latency target | Cache, or a local in-process cache |
| Read-after-write is non-negotiable | The primary, and neither of the other two |

A replica gives you the SQL engine on more hardware. It cannot get below about five milliseconds, and it serves one row 200,000 times a second at the same unit cost as 200,000 different rows. To go further you need a copy of the answer rather than a copy of the database.

## 3. Cache-aside, and the race it leaves open

**Cache-aside** (also called lazy loading) is the default. Reach for it unless something specific rules it out. The application checks the cache, reads the database on a miss, and writes what it found back into the cache. The cache sits beside the read path and knows nothing about your database.

The first thing you cache this way is an **object cache**: a key-value map from an entity identity to its serialized value, `user:v3:123` to the bytes of that user.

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

Four decisions in those twenty lines are worth more than the code itself.

**The `v3` is the schema version of the serialized struct, and you need it.** Add a field to `User`, deploy, and the new binary reads bytes written by the old one. A decoder usually accepts that silently: it fills the fields it recognizes and leaves the new one at its zero value. You do not get an error, you get a user whose `plan` is `""` and whose `created_at` is the zero time, for as long as the TTL allows. Do not plan to catch this with decode errors. Bump `user:v3` to `user:v4` when the struct changes, and the new code is then physically unable to read an old value. The cost is one wave of misses after the deploy, which you can see coming and rate-limit.

**Serialization format is a real decision at this QPS.** JSON is easy to debug in `redis-cli` and expensive to parse at 200,000 reads a second. `msgpack` keeps field names, so a text-heavy value barely shrinks. Protobuf drops field names and gets genuinely smaller. Measure with your own payload before you change, because the win depends on the ratio of field names to field values in your data.

**Delete the key on a write, do not set it.** A set stores whatever the writer has in hand, and two concurrent writers can land in either order, leaving the older value in the cache permanently. A delete has no ordering problem: whichever delete lands last, the cache ends up empty and the next reader loads the current row.

**Write the database first, then delete the cache.** The other order, delete then write, fails routinely. Between your delete and your commit there is a window in which a reader misses, reads the old row that is still committed, and fills the cache with it. Your write then lands with nobody left to invalidate it, and the stale value sits there for the full TTL.

Ordering it correctly leaves a narrower race that you cannot remove by ordering:

![The stale-fill race in cache-aside: a slow reader writes an old value after the writer deletes the key](assets/caching-and-read-scaling/03-stale-fill-race.svg)

1. Reader R misses and reads v1 from the database.
2. Writer W commits v2 and deletes the key.
3. R, which was slow, now sets the key to v1.
4. Every subsequent reader gets v1 until the TTL expires.

The window is small, because R has to read before W commits and set after W deletes. It is also exactly the window that widens under load, when reads are slow, which is when you can least afford it. Nothing in the pattern ends this state; only the TTL does. Four ways to close it:

| Fix | How it works |
|---|---|
| Lease | On a miss the cache hands the reader a token. A delete invalidates outstanding tokens, and the cache then rejects a set carrying a dead token, so R's write is dropped. This is how Facebook's memcache does it ([Nishtala et al., NSDI 2013](https://www.usenix.org/conference/nsdi13/technical-sessions/presentation/nishtala)). |
| Versioned set | Store the row version alongside the value and set through a Lua script that overwrites only if the incoming version is higher. R's v1 loses to W's v2 regardless of arrival order. |
| Delayed second delete | Delete again after a delay longer than a typical read. Cheap to implement, and it narrows the window rather than closing it. |
| Short TTL | Bounds how long the stale value survives. Keep this regardless of which of the above you pick. |

The lease and the versioned set are the two that actually close the race, and they differ in where the ordering knowledge lives: the lease puts it in the cache, the versioned set puts it in your data.

> [!WARNING]
> Never fill the cache from a lagging replica right after a write. The replica returns the pre-write row, the cache stores it, and now a stale value is pinned for the full TTL with no writer left to delete it. This is the one case where a longer TTL makes the bug strictly worse. Fill from the primary for keys that were just written, or use a versioned set.

## 4. Who loads the database, and where the write goes

Cache-aside is one point in a space of patterns, and the names for the others are more systematic than they look. Two questions place any of them:

1. On a read miss, who loads the database: your application, or the cache?
2. On a write, does the value go through the cache, around it, or into the cache only, to be flushed later?

![Cache strategies: who loads the database on a miss, and where a write goes](assets/caching-and-read-scaling/04-cache-patterns.svg)

The suffix in each name answers one of those questions:

- `-aside`: the cache sits beside the path. Your application loads the database on a miss.
- `-through`: the cache sits in the path. The cache loads the database on a read miss (read-through), or writes the database before returning (write-through).
- `-around`: the write goes around the cache to the database. The cache fills on the next read.
- `-behind` or `-back`: the cache acknowledges the write immediately and writes the database later.

Three of these carry consequences big enough to decide the design.

**Write-through makes the cache a write dependency.** Every write pays the latency of two systems in series, and a Redis outage becomes a write outage rather than a read slowdown. You buy near-zero staleness after a write. Take that trade only when writes are rare and reads must see them immediately.

**Write-behind acknowledges a write before it is durable.** The cache says yes, the flusher writes the database some time later, and a crash in between loses the write with the client believing it succeeded. This is acceptable for view counts and unacceptable for anything you cannot reconstruct. If you want write-behind for something that matters, put a durable queue between the cache and the database so the pending writes survive the crash, at which point you have rebuilt a write-ahead log and should ask whether you wanted one.

**Stale-while-revalidate returns the old value immediately and refreshes behind the request.** No reader ever waits for the origin, so your p99 stops tracking database latency, and in exchange every reader during the refresh window gets a value that is a few seconds old. For user-facing reads where seconds of staleness are invisible and latency is not, this is usually the right default; section 8 builds it out of a soft TTL.

Refresh-ahead, the remaining one, reloads hot keys on a timer before they expire. It helps when a key is read constantly and hurts when it is not, because you are paying origin load for keys nobody asked for.

| Pattern | Read path | Write path | Stale window | Use when |
|---|---|---|---|---|
| Cache-aside | App reads cache; miss goes to DB and fills | App writes DB, then deletes the key | The stale-fill race, plus the TTL tail | Almost always; the default |
| Read-through | App reads cache; the cache loads on a miss | Same as cache-aside | Same as cache-aside | You have a cache library or service with loader functions |
| Write-through | Same as read-through | App writes cache; cache writes DB synchronously | Near zero after a write | Read-heavy, rare writes, fresh-after-write reads |
| Write-around | Cache fills only on a read | App writes DB only | Until the next miss or TTL | Write-heavy data rarely read soon after a write |
| Write-behind | App reads cache | App writes cache; a flusher writes DB later | The DB trails the cache | Counters and low-value writes, ideally behind a durable queue |
| Refresh-ahead | Cache returns; a refresher reloads hot keys early | Same as the base pattern | Small | Hot keys with a predictable read rate |
| Stale-while-revalidate | Return stale at once; refresh in the background | Same as the base pattern | The grace window | Latency matters more than seconds of freshness |

Topology is a separate axis. Local, distributed and edge are decisions about where the copy lives; the patterns above are decisions about who maintains it. Choose the pattern first.

## 5. What belongs in the key

A cache key is the only thing standing between two values that must not be confused with each other, so it has to carry every dimension the value depends on. Six parts, each of which exists because leaving it out has burned someone:

1. **A namespace for the entity type**, such as `user:`, `doc:`, `feed:`, `acl:`. Without it you cannot invalidate a class of keys, and you cannot tell what a key is when you find it in a memory dump.
2. **The schema version**, as in section 3: `user:v3:123`.
3. **The tenant or region scope** in any multi-tenant system: `tenant:acme:doc:v5:abc`.
4. **Every variant axis the value depends on**: locale, device class, experiment arm, currency. If the response differs by it, the key differs by it.
5. **No plaintext personal data**, because keys appear in logs, in slow-query output, and on monitoring dashboards.
6. **A stable serialization for any derived part.** Sort parameters before hashing them, or the same logical query produces different keys.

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
| `user_123`, no namespace | No way to invalidate a class; collides after a rename |
| `q={raw user query string}` | Whitespace, parameter order and escaping produce different keys for one query |
| A timestamp in the key | Cardinality explodes and the hit rate goes to near zero |
| One key holding everything about a user | The value grows without bound and a one-field update rewrites all of it |
| No tenant prefix | Cross-tenant data leak at the first key collision |

Put a test around that last row. A unit test that asserts every key-building function emits a tenant segment catches in CI what is otherwise found by a customer.

## 6. Lists, query results, and the caches inside your process

Everything so far assumed a point lookup by identity, which is the case the object cache handles perfectly. Most endpoints are not that. `listOrdersByUser`, `search?q=`, `homeFeed(user, cursor)` and `viewCount(video)` each break the object cache in a different way, and four properties of the access pattern tell you which shape to use instead:

1. **Shape match.** Does the read (point, range, ranked, text, aggregate) match what the structure does well? A `GET` is perfect for a point lookup and useless for "ranked top 100".
2. **Reuse.** How many distinct keys exist, and is each read often enough to earn its memory? A key read once is pure overhead.
3. **Change cost.** How much of the cached form does a single change rewrite?
4. **Risk and size.** A permission decision or a 50 MB value changes the answer regardless of latency.

| Access pattern | Cache shape | Bad fit, and why |
|---|---|---|
| Point lookup by ID | Object cache, `user:v3:123` | A materialized view: a whole pipeline to reproduce one `GET` |
| List by owner | IDs in a sorted set plus per-ID hydration from the object cache | One serialized blob: each insert rewrites the entire list |
| Timeline or feed | Precomputed feed (push), or per-source caches merged at read (pull) | Query cache: every viewer at every cursor is a distinct key |
| Search query | A search index, plus a result cache for popular queries only | Object cache: key-value `GET` cannot express ranking or tokenization |
| Aggregate | Counter store, sharded counters, periodic materialization | A live `SUM()` over the transactions table per request |
| Blob or media | CDN with a long TTL and versioned URLs | Redis: wrong cost per MB and wrong shape for a byte stream |
| Leaderboard or top-K | Redis sorted set with periodic materialization | Scan and sort per request, for a result that barely moves |
| Session or profile | Distributed cache keyed by session token | Read replica: SQL latency on the hottest path you have |

### The list cache

A list cache serves `getCommentsForPost(post_id)` or `getFollowers(user_id)`. The tempting implementation is to serialize the list and store it under one key, and it is wrong in a way that gets worse as the product succeeds. Store the list as **IDs in a structure that allows cheap edits of one element**, and keep the bodies in the object cache. One new comment then touches one element, and many lists share a single copy of each body.

| Structure | Order | Page by | Cost of one write | Use when |
|---|---|---|---|---|
| Redis LIST (`LPUSH`/`LRANGE`) | Insertion | Index range | O(1) prepend | Append-only tail: chat, activity |
| Redis ZSET (`ZADD`/`ZRANGE ... BYSCORE REV`) | A score: time or rank | Cursor = last score | O(log n) | Timelines, deduplication, cursor pages |
| JSON array of IDs under one key | Any | In the client | O(n) rewrite | Small lists that rarely change |

```text
Anti-pattern (one blob; write cost grows with list length):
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

The cursor there is inclusive, and the reader drops IDs it already returned at that exact score. The alternative, an exclusive cursor written `(cursor` in Redis, silently skips every comment sharing a timestamp with the last one on the previous page. Two comments posted in the same millisecond are enough to lose one, which is the kind of bug that never reproduces locally.

`ZREVRANGE` and `ZREVRANGEBYSCORE` have been deprecated since Redis 6.2 and still work. New code uses `ZRANGE` with `REV` and `BYSCORE` ([Redis `ZRANGE`](https://redis.io/docs/latest/commands/zrange/)). A sorted-set range read costs O(log n + k) for k returned elements.

Cap the list with `ZREMRANGEBYRANK` or `LTRIM` so a hot thread cannot grow a key without bound, and send deep pages to a database index scan instead; nobody paginates to comment 4,000 often enough to cache it. To invalidate an entire list at once, bump a generation key such as `post:42:comments:gen` rather than issuing thousands of deletes.

### The query-result cache

Here the key is a hash of the normalized query and its parameters, and the value is best stored as row IDs you hydrate from the object cache. Normalization is the entire game: two requests that mean the same thing must produce the same key.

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

Even with perfect normalization, the hit rate is `repeatedQueries / totalQueries`, and that ratio is a property of your users rather than of your code. If `search?q=…&filters=…` is effectively unique per user, the hit rate sits near zero and you have built a cache tier that costs RAM and a network hop and returns nothing. Cache the head of the distribution only: count query frequency with a counter or a Count-Min sketch, cache the top-K with a short TTL of 30 to 60 seconds, and send the long tail to the search index or a replica.

> [!CAUTION]
> A query cache that accepts every query commonly settles at a 2 % hit rate. That is a full cache tier, with its own failure modes and on-call pages, removing 2 % of the load.

### The local in-process cache

A local cache is a bounded map on the application's own heap, almost always LRU (least recently used). The implementation is a hash map plus a doubly linked list: the map gives O(1) lookup, the list keeps recency order so eviction pops the tail in O(1), and every hit moves its node to the head. Use `hashicorp/golang-lru` in Go or Caffeine on the JVM, and set a per-entry TTL as well as a size bound.

Its advantage is that a hit costs microseconds and no network. Its cost is that N instances hold N independent copies, so N instances can return N different answers at the same instant, and no invalidation message reaches all of them atomically. That restricts it to two kinds of value: things that are identical on every instance (configuration, feature flags, decoded JWT public keys), and things where a second or two of disagreement between instances genuinely does not matter. A one-second TTL on a local cache is a legitimate and very effective design, because it bounds the disagreement to one second while removing almost all the load; section 9 uses exactly that for hot keys.

<details><summary>Check yourself: you cache <code>listOrdersByUser(user_id, page)</code> as a serialized JSON page with a 5-minute TTL. A user places an order and does not see it. What are the two separate problems?</summary>
First, invalidation: a new order must invalidate that user's cached pages, and with a page-per-key scheme you do not know how many pages exist, so a targeted delete is unreliable. Bump a generation key for the user instead, or cache page 1 only. Second, shape: a serialized page means the new order rewrites the whole page, and the same order body is duplicated into every cached page it appears on. Store order IDs in a ZSET scored by creation time and hydrate bodies from the object cache, so the insert is one `ZADD`.
</details>

## 7. Invalidation

Every pattern so far has deferred the same question: when a value changes, who removes the old copy, and how long does the old copy survive in the meantime? There are only three mechanisms available, and the families differ in what they require of you.

**Time.** The entry expires on its own after N seconds. You configure nothing else and you learn nothing about writes. The staleness bound is the TTL, unconditionally.

**Event.** Someone who knows about the write removes the entry: the writer itself, or a consumer of a change stream. The staleness bound is the delivery latency of that event, and the failure mode is a lost event, which degrades you back to the TTL.

**Identity.** Nothing is removed at all. The key itself changes, so readers stop asking for the old value and it ages out of memory unreferenced. Schema versions in section 3 and generation keys are both this. Nothing can be "lost", because there is no message; the cost is that the reader must learn the current version before it can build the key.

| Method | Family | Correctness risk | Read cost | Failure mode |
|---|---|---|---|---|
| TTL only | Time | Stale for up to the TTL | None | A hot key expires: stampede (section 8) |
| Delete on write | Event | The stale-fill race | None | A lost delete: stale until the TTL |
| Write-through update | Event | Stale if one of the two writes fails | None; writes slower | A cache outage stops writes |
| Event-driven (CDC or app events) | Event | Correct if delivery is reliable | None | Consumer lag becomes your stale window |
| Versioned key | Identity | A reader holding an old version reads old data | Must learn the version | Old entries occupy memory until eviction |
| Generational key | Identity | None for the class | One extra read per access | A bump causes a mass miss |
| Tag-based purge | Event | Only as good as tag coverage | None | A missing tag: silent staleness |
| CDN purge | Event | Propagation takes seconds to minutes | None | A failed purge: the world serves old content |

Four defaults to start from:

- Start with cache-aside, delete on write, and a TTL as the backstop. Not the TTL as the plan; the TTL as the thing that saves you when the plan fails.
- When many caches in many regions need the same invalidation, move from writer-issued deletes to an event bus, so a writer does not need to know who is caching what.
- For a schema change, bump the version in the key. Never flush the cache to deploy.
- For a shared list with many writers, a generation bump beats targeted deletes, because you cannot enumerate the keys reliably.

Two traps account for most invalidation incidents. The first is a **lost delete**: your database commit succeeded and your `DEL` failed, so you are now stale for the full TTL with nothing left to fix it. Deletes are idempotent, so retry them, and for anything that matters, publish the invalidation on a bus with at-least-once delivery instead of relying on an in-process retry that dies with the pod. The second is a **mass invalidation**: a deploy bumps a version or a script deletes a million keys, and a million misses arrive at the origin inside a second. Stagger it, or bump a generation and let the TTLs of the old generation expire on their own schedule.

### Caching absence

A **negative cache** stores the fact that a key does not exist, so repeated lookups for it stop at the cache. Without one, every request for a deleted user, every enumeration probe walking `/user/1`, `/user/2`, and every password reset for an unknown address is a guaranteed cache miss and a guaranteed database query. An attacker scanning IDs gets a free pass straight to your primary.

```text
on miss:
  v = db.get(k)
  if v is None:
    cache.set("neg:" + k, "MISS", ttl=30s)
    return None
  cache.set(k, v, ttl=300s)
  return v
```

Negative caching belongs in this section because its only real design parameter is an invalidation question: how long may a newly created object stay invisible? That is the negative TTL, so keep it short, 10 to 60 seconds, or delete the negative entry explicitly at creation time.

Two further cautions. Do not let the negative cache leak existence through timing or headers; a 403 must look identical whether the resource exists or not, or the cache has become an enumeration oracle. And a scanner requesting ten million absent keys will fill your cache with junk and evict the hot entries that were earning their keep, so cap the negative keyspace, scope it per client, or put a [Bloom filter](../09-specialized-structures/01-bloom-filters.md) in front of it.

Across all three families, the TTL stayed in the design as the backstop, and so far it has been described as if expiry were free. For an ordinary key it is. For the one key that a hundred thousand clients want, the instant of expiry is the most dangerous moment in the whole read path.

## 8. The herd that arrives when a hot key expires

A **cache stampede** (or thundering herd) happens when a single hot key expires or is deleted and every concurrent reader misses at once. Each one independently decides to query the origin and rebuild the same value.

The size of the herd is not a mystery. It is the read rate multiplied by how long a rebuild takes:

```text
herd = read rate × refill time
50,000 reads/s × 20 ms  = 1,000 concurrent origin queries
50,000 reads/s × 200 ms = 10,000 concurrent origin queries
```

Those two lines are the same key under two conditions, and the second line is why a stampede is not a spike but an escalation. The first thousand queries arrive and the database slows down. A slower database means a longer refill time, which by the formula means a larger herd, which slows the database further. The loop closes on itself, and it closes on an origin you deliberately sized for cache-hit traffic, so it has no headroom to absorb the miss traffic it was never expected to see.

![Origin queries for one hot key with no protection, with per-process singleflight, and with a fleet-wide lock and soft TTL](assets/caching-and-read-scaling/05-stampede.svg)

Take `product:v2:p_42` taking 50,000 reads a second, with a soft TTL of 60 seconds and a hard TTL of 300 seconds:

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

Those three rows are the three levels of protection, and you should know which one you have.

### Singleflight, inside one process

**Singleflight** (request coalescing) lets one goroutine per key run the loader while the others wait on its result.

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

The `context.WithoutCancel` is the subtle part and it bites in production. If the loader runs on the first caller's context, then when that one client disconnects, its cancellation propagates into the shared loader and every waiter fails together. The loader is doing work on behalf of many requests, so it needs a lifetime of its own with its own timeout.

Singleflight reduces the herd by a factor of your concurrency per process, and no further. With 200 application servers you get 200 origin queries instead of 1,000, which is better and is still 200 times more than necessary.

### One rebuilder for the whole fleet

To get to a single query you need a lock that all the processes can see.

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

Two details make this safe rather than merely plausible. The `PX` on the `SetNX` gives the lock a **lease**, so a holder that crashes mid-rebuild does not block every future rebuild of that key forever. And the release is a compare-and-delete in Lua rather than a plain `DEL`, because the holder whose lease already expired must not delete the lock that the next holder has since acquired. A lease bounds the damage from a crashed holder; it does not stop a slow holder from continuing to believe it holds the lock, which is the fencing problem that [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md) covers. For a cache rebuild, two concurrent rebuilds are a wasted query rather than a correctness failure, so the lease is enough here and would not be enough for a write.

### Soft TTL

A lock stops the herd but still makes one reader wait for the rebuild, and if the rebuild is slow, that reader eats the latency. A **soft TTL** removes even that. Store a logical deadline inside the value, shorter than the key's actual TTL in Redis. Past the soft deadline the value is still there and still returned immediately; crossing it only triggers a refresh.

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

Note what Redis knows and does not know here. Redis only ever sees the hard TTL; the soft deadline is a field inside your value that only your code interprets. And a soft TTL on its own makes the stampede worse, not better: without the lock inside `refreshAsync`, every reader past the soft deadline launches its own refresh, and you have traded one herd of blocking readers for one herd of background goroutines. Soft TTL and a rebuild lock are a pair.

### Probabilistic early refresh

The lock approach is reactive: the herd arrives and one member is elected to do the work. **XFetch** avoids the moment entirely by having readers refresh early, each on its own, with a probability that climbs as expiry approaches. Store `delta`, how long the last rebuild took, and the absolute `expiry`, then refresh when `now − delta·β·ln(rand) ≥ expiry` ([Vattani, Chierichetti and Lowenstein, VLDB 2015](https://www.vldb.org/pvldb/vol8/p886-vattani.pdf)).

```go
func shouldRefresh(delta time.Duration, expiry time.Time, beta float64) bool {
	// -ln(rand) is a random positive number. The gap does not depend on now;
	// the time left until expiry gets smaller, so the chance that gap > time left rises.
	gap := time.Duration(float64(delta) * beta * -math.Log(rand.Float64()))
	return time.Now().Add(gap).After(expiry)
}
```

The `delta` term is what makes this clever: a key that is expensive to rebuild gets refreshed earlier, automatically, because the cost of being caught at expiry is higher. Use `β ≈ 1`, and raise it to refresh earlier at the cost of more origin load. No locks and no coordination, in exchange for a probabilistic rather than a guaranteed bound on concurrent rebuilds.

### TTL jitter

Everything above concerns one key. A different herd appears when many keys expire simultaneously, which happens whenever you write many keys at once: a deploy that warms a million entries, a bulk import, or the recovery after an outage. They were written together with the same TTL, so they expire together.

![TTL jitter: keys written together expire at one instant without jitter, and across a window with jitter](assets/caching-and-read-scaling/07-ttl-jitter.svg)

```go
func ttlJitter(base time.Duration) time.Duration {
	// ±10 % jitter: keys written together expire across a window of 20 % of the TTL.
	return base + time.Duration(rand.Int63n(int64(base/5))) - base/10
}
```

A 300-second TTL with ±10 % jitter expires between 270 and 330 seconds, spreading a million simultaneous misses over a minute. This is one line of code and it belongs in your cache wrapper, not in individual call sites, because the call site that forgets it is the one that pages you.

<details><summary>Check yourself: you add singleflight and the origin still sees a spike every five minutes, matching your TTL. What is missing?</summary>
Jitter. Singleflight collapses concurrent misses on <em>one</em> key within <em>one</em> process. The five-minute sawtooth is many different keys expiring in lockstep because they were written in lockstep, and singleflight does nothing across keys. Add jitter to every TTL. If the spike persists, the keys are being rewritten in lockstep too, by a warmer or a batch job, so jitter the writes as well.
</details>

## 9. One key lands on one shard

Section 8 kept assuming a key hot enough that its expiry hurts, without asking what makes a key that hot or what it does to the cache while it is merely being read. Traffic is never uniform. A small number of keys take a large share of reads, and a long tail takes a few reads each.

![Read traffic by key: a few hot keys and a long tail. One hot key stays on one cache shard.](assets/caching-and-read-scaling/08-hot-keys.svg)

In practice the hot keys are a celebrity profile, the metadata of a video that just went viral, a popular short URL, a global feature flag, the top of today's leaderboard, the one product in a launch, or the login route at 9 a.m. on Monday. The pattern is that popularity is bursty and you will not have predicted which key it lands on.

Here is the structural problem. A cache cluster assigns each key to exactly one shard by hashing the key, so every read of a hot key goes to one shard, and that shard spends all its CPU on one key while its peers idle. Adding shards does nothing: the hash still sends that key to one of them. Compare this with the replica set in section 2, where every replica holds every row and so a hot row's reads spread across all of them automatically. That is the one dimension on which replicas beat a cache, and it is worth saying in an interview, because "add more cache shards" is the reflex answer and it is wrong.

Three mitigations carry most of the weight:

**Push the reads above the cache.** If the response is public, a CDN or edge cache absorbs the hot key before it reaches your infrastructure at all, and the hottest keys are very often the most public ones.

**Give each process a one-second local cache.** With 200 instances and a one-second TTL, the shared cache sees at most 200 reads per second for that key regardless of how hot it gets, and the worst staleness any user sees is one second. This is the cheapest effective fix and it needs no coordination.

**Replicate the key.** Write the value to `k#0` through `k#N-1`, placed on different shards because the suffix changes the hash, and have each reader pick one at random. Reads now spread across N shards. The cost is that invalidation must hit all N copies, so this suits values with a long TTL and infrequent writes.

| Other mitigations | How it works | Trade-off |
|---|---|---|
| Redis Cluster replica reads | Replicas serve reads after `READONLY` | Replica reads can lag the primary shard |
| Sharded list | Split a hot list into parts so one update does not invalidate all of it | Reads must merge the parts |
| Pre-warming | Load the known-hot keys before a launch | Requires predicting which keys go hot |
| Dedicated capacity | Move the key to its own instance or service | More operational surface |

### Splitting what changes often from what does not

There is one hot-key pattern that is really a modelling error, and fixing the model removes the problem rather than mitigating it.

![A single blob with a counter is rewritten on every view; split metadata and counter by how often they change](assets/caching-and-read-scaling/09-hot-key-decomposition.svg)

Cache a video as one blob holding its title, description, thumbnail URL and view count, and that blob is invalidated on every single view. At 100 views a second you are rewriting the title 100 times a second, and the title has not changed since upload. The write rate of the whole value is the write rate of its fastest-changing field.

So split by change rate. The metadata goes in an object cache with a TTL of hours. The counter goes somewhere built for counting, and the read endpoint composes the two. That also lets each part take the consistency model it deserves, which matters because counters do not need an exact one:

- **Sharded counter.** N keys per logical counter; writers increment a random shard, readers sum them. This removes the write contention that a single counter key creates, at the cost of N reads.
- **Periodic merge.** Increment in process memory and flush to the central store every few seconds. The best choice at very high write rates, and it loses the in-flight delta on a crash, which for a view count is acceptable.
- **Approximate structures.** HyperLogLog for unique counts and Count-Min sketch for frequencies both give bounded-error answers in fixed small memory, where the exact version needs memory proportional to the data.
- **Periodic materialization.** For a leaderboard or a trending list, a job rebuilds the top-K on a schedule and readers get a snapshot.

The general rule out of all of this: cache the slow-changing part for a long time, store the fast-changing part in something designed for its write rate, and compose at read time.

## 10. Materialized views, when there is no origin to fall back to

Every mechanism so far shares an assumption: on a miss, you can go ask the database. That assumption fails in two ways. Sometimes the rebuild is so expensive that a cold cache is an outage, and sometimes the source of truth cannot answer the query at all, at any cost, because the data is not stored in the shape the read needs.

A **materialized view** is a durable read model, precomputed from the source of truth and stored in the shape of the read. It is not a cache, and the difference is not a matter of degree:

| Aspect | Cache | Materialized view |
|---|---|---|
| Durability | Lossy; it may vanish | Durable and persisted |
| On a miss | Falls back to the origin | There is no fallback; the view *is* the read path |
| Rebuild cost | Low; it refills on misses | Potentially hours |
| Freshness | TTL and invalidation | Projection lag |
| Complexity | Low; a keyspace | High; a pipeline, idempotency, and a schema migration story |

Because there is no fallback, everything about a view is about building it correctly and being able to rebuild it. The usual forms are a CQRS read model built from write-side events, a denormalized table fed by change data capture, a precomputed feed, a rollup table for dashboards, and a search index.

![Event-driven projections: writer, SoT, event bus, and durable read views](assets/caching-and-read-scaling/10-projection-pipeline.svg)

### The projection consumer

A projection reads events in order, applies each to a read store, and records how far it has read.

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

Two rules make that loop safe, and they depend on each other.

**Commit the offset after the write, never before.** Committing first and then applying loses every event in the batch if the process dies in between, and a lost event in a durable view is permanent: there is no TTL to clean up after you and no origin to re-read. Applying first means a crash reprocesses the last batch, which is why the second rule has to hold.

**Make `apply` idempotent and tolerant of reordering.** At-least-once delivery, partition rebalances and your own crash recovery all deliver events more than once. Give every event a monotonic `version`, which can be a log offset, an `updated_at`, or a per-aggregate sequence number, and apply a write only if its version exceeds the version already stored on the row. Then a duplicate is a no-op and an out-of-order arrival loses to the newer data already present.

The schema below is for a home timeline, where the read is "the newest N tweets for user U, paged by cursor":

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

That `WHERE timeline.version < EXCLUDED.version` clause is the idempotency rule expressed in SQL, and it is what lets you replay the entire event log over a live view without corrupting it. Three details in the schema are easy to get wrong: the primary key is `(user_id, tweet_id)` because `ON CONFLICT` requires a unique constraint on exactly those columns; the time ordering lives in a separate index because PostgreSQL does not accept `DESC` inside a `PRIMARY KEY`; and the cursor compares the row value `(ts, tweet_id)` rather than `ts` alone, so two tweets sharing a timestamp do not cause a skipped row at the page boundary.

The trade this makes is deliberate: one tweet-created event becomes thousands of row writes, one per follower, so that every read is a single indexed range scan. You have moved all the work to the write side, where it can be done asynchronously, and left the read path trivial.

### Where the fanout stops working

![Twitter timeline: push for normal authors, pull for celebrities, merged at read](assets/caching-and-read-scaling/14-timeline-push-pull.svg)

Fanout-on-write has a limit, and it is the account with 100 million followers. One tweet becomes 100 million row inserts, which takes minutes, so the fanout queue backs up and every ordinary user's timeline goes stale behind it. The fix is to stop pushing for those accounts: a small number of high-follower authors are excluded from fanout, their tweets are fetched at read time from a per-author cache, and the reader merges the two sources. Reads for those users cost more, there are few enough of them for that to be affordable, and [Read-Heavy Feeds](../10-problems/02-read-heavy-feeds.md) works the design through in full.

### Backfill, rebuild, and schema changes

A view is derived, so you must be able to build one from nothing, and you will need to: for a new view, after a projection bug, and on every schema change. Two ways in:

- **Replay from the log.** If the log retains full history, reset the consumer to offset 0 and apply everything again. Idempotent applies make this safe to do while the view serves live reads.
- **Snapshot and catch up.** If the log does not retain full history, copy a consistent snapshot of the source of truth, record the log offset that snapshot corresponds to, and replay forward from there.

You cannot alter a live multi-terabyte view in place, so build the new one beside the old:

```text
1. Start timeline_v5 (new schema) as a second projection of the same event stream.
2. Backfill it (replay, or snapshot and catch up) while timeline_v4 serves reads.
3. Wait until the v5 consumer lag is about 0.
4. Switch reads from v4 to v5: bump the version in the key or table name.
5. Keep v4 for a rollback window, then drop it.
```

The version segment in table names and keys is doing the same job here that it did in section 3: it lets two read models exist at once so the cutover is a single configuration change and the rollback is the same change in reverse.

A projection's characteristic failure is falling behind rather than breaking. Measure **consumer lag** both in offsets, as `latest offset − committed offset`, and in seconds, as event time against now, because the two tell you different things: offsets tell you how much work is queued, seconds tell you what a user sees. Expose a per-view watermark so the interface can honestly render "data as of 14:32", and alert when the lag exceeds the freshness target for that view. When one partition cannot keep up, repartition the consumer by `user_id`. [Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md) covers the rest of this ground.

Choose a durable view over a cache when the read path must survive a cold cache, when the source of truth cannot answer the query shape at all so a miss has nowhere to go, or when a rebuild from zero is too slow to be an acceptable recovery. A cache can still sit in front of the view for sub-millisecond reads; the two are layers, not alternatives.

## 11. The edge, and the cache you cannot reach

Caching inside your infrastructure still puts your servers in the path of every read. A **CDN** removes even that: a cache at a point of presence near the user answers the request, and your origin never sees it. The cache key is the URL plus whatever request headers the response's `Vary` names, and the whole thing is controlled by HTTP headers rather than by your code ([RFC 9111](https://www.rfc-editor.org/rfc/rfc9111)).

| Header | Meaning |
|---|---|
| `Cache-Control: public, max-age=3600` | Any cache, shared or private, may store it for an hour |
| `Cache-Control: private, max-age=60` | Only the user's own browser may store it |
| `Cache-Control: no-store` | Nothing stores it |
| `Cache-Control: stale-while-revalidate=60` | After `max-age`, serve the stale copy for up to 60 s while revalidating behind the request ([RFC 5861](https://www.rfc-editor.org/rfc/rfc5861)) |
| `Cache-Control: stale-if-error=86400` | Serve the stale copy for up to a day if the origin errors |
| `Cache-Control: max-age=31536000, immutable` | Cache for a year and never revalidate ([RFC 8246](https://www.rfc-editor.org/rfc/rfc8246)); only ever for versioned URLs |
| `ETag: "v-42"` | A validator; the client sends `If-None-Match` and gets a 304 if nothing changed |
| `Vary: Accept-Language, Accept-Encoding` | Adds these request headers to the cache key |
| `Surrogate-Key: doc-42 tenant-acme` | Tags for group purges (Fastly) |

The rules that follow from those headers are short. Anything public and identical for every user gets a long `max-age`. Anything personalized is either `private` or not cached at the edge at all; partitioning the edge key by user is possible and almost never worth it. For authenticated requests, a shared cache will not reuse a response to a request carrying `Authorization` unless the response explicitly permits it with `public`, `s-maxage` or `must-revalidate` (RFC 9111, section 3.5), which is a sensible default you should not override casually. Anything that changes over time gets a versioned URL with `immutable`, so there is nothing to invalidate. And never let a response carrying `Set-Cookie` be stored by a shared cache.

> [!CAUTION]
> The expensive CDN mistake is a personalized response sent with `Cache-Control: public`. The first user's account page is cached at the edge and served to everyone else who asks for that URL. Send `private` or `no-store` on every response whose content depends on who asked, and test it, because nothing in your staging environment will tell you.

Purging, cheapest first: publish a new versioned URL and no purge is needed at all; purge a single URL, which propagates in seconds; purge a surrogate key to drop a related group such as `tenant-acme`; or soft-purge, which marks the object stale but keeps it around so `stale-if-error` can still serve it. Treat purge as best-effort and versioned URLs as the mechanism you actually rely on.

> [!WARNING]
> A 301 is cacheable by default, so a browser that receives one with no `Cache-Control` may cache it for months. A CDN purge does not reach that browser, and no deploy will. If a deleted short URL has to stop working within minutes, send an explicit `max-age` with the 301, or use a 302 or 307 instead.

That last warning generalizes past HTTP: the client cache is the one layer you have no ability to invalidate. Whatever you let a client store, you have committed to serving as correct for that duration.

## 12. Permission decisions, where stale means unsafe

Everything so far treated staleness as a quality problem. For authorization it is a security problem, and the asymmetry between the two directions is what drives the design.

A **stale allow** is a cached "yes" that survives a revoke, and it means someone retains access you believed you removed. A **stale deny** is a cached "no" that survives a grant, and it means someone waits thirty seconds for access they are entitled to. The first is an incident you report; the second is a support ticket. So the cache should be asymmetric: keep allows short and invalidate them on revoke, and let denies live longer where a longer deny TTL actually removes load.

![Permission cache: the ACL cache sits between the app and the authorization service; an invalidation bus sends revokes to every region](assets/caching-and-read-scaling/11-permission-cache.svg)

The key is the decision, one entry per `(tenant, subject, relation, object)`, so that a revoke can target exactly the decisions it invalidates:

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

Four decisions in there matter more than the TTL number. Revokes travel on an invalidation bus to every region, because a revoke that only clears the local region leaves access open everywhere else. A policy version in the key gives you a way to invalidate every decision at once when the rules themselves change rather than the data. Privileged actions skip the cache entirely, which costs you one authorization call on the rare path and removes the stale-allow risk from exactly the operations where it would matter most. And the tenant is in the key, always, because a cached allow that crosses tenants is the single worst bug available in this whole note.

The three mistakes that produce real incidents: a one-hour TTL on permission decisions, so a revoke takes an hour; a local in-process copy of the whole policy bundle with no push invalidation, so each instance expires on its own schedule and nothing can hurry it; and a key without a tenant prefix.

## 13. Freshness per read

The layers are all in place, which means the remaining question is per-endpoint rather than architectural: how fresh does *this* read have to be? Answer it once per access pattern, before choosing a layer, because the answer determines the layer.

Five tiers cover nearly everything:

**Strong read-after-write.** Once the write returns, every reader everywhere sees it. Only the source of truth provides this. Payment status, account balance.

**Read-your-writes.** The writer sees their own write immediately; other readers may lag. Requires primary routing or a position check for that user, as in section 2, and nothing else in the note gives it to you.

**Bounded staleness.** Readers may be behind, by a stated limit. A feed that is five seconds old is correct; a feed that is five minutes old is a bug. This is where most caching lives, and the bound is what you actually have to engineer.

**Eventual.** Readers converge with no stated limit. Follower counts, trending lists.

**Approximate.** The number is an estimate by design and nobody expects otherwise. View counts, "2.1M views".

Those tiers are not a preference. They are a budget, and the design follows from them mechanically:

| Read | Tier | What it forces |
|---|---|---|
| Payment status after checkout | Strong | Read the SoT. Cache terminal states only (succeeded, failed), never `pending` |
| "Did my profile edit save" | Read-your-writes | Primary read after the write, or delete the key before the redirect |
| Home feed | Bounded, seconds | Precomputed timeline in a materialized view |
| Product price | Bounded, seconds | Short TTL plus a purge event on price change |
| Permission revoke | Near-strong | Short-TTL ACL cache, revoke events, SoT check on privileged actions |
| Feature flag change | Bounded, 10 to 60 s | Push or short poll into a local cache |
| Video view count | Approximate | Counter store, eventual merge, no per-increment invalidation |

> [!CAUTION]
> Asking for strong consistency on every read is unaffordable and unnecessary; most reads in a product do not need it. Accepting eventual consistency on every read is the worse error of the two, because money and permissions cannot be eventual and no amount of good engineering elsewhere compensates for getting those two wrong.

## 14. Incidents

Each of these is a symptom you will see on a dashboard or in a ticket, with the signal that identifies it and the section that holds the fix. Read them before an incident rather than during one.

![Failure triage: wrong data, no data, and slow data, each with its own mitigations](assets/caching-and-read-scaling/12-failure-triage.svg)

Name the category first, because it decides who you wake up. Wrong data is a correctness incident. No data is an availability incident. Slow data is a latency incident. The mitigations do not transfer between them.

### Database CPU hits 100 % while the hit rate looks normal

Signal: origin QPS spikes by orders of magnitude for a few seconds; overall hit rate barely moves, because one key out of millions expired.

<details><summary>Cause and fix</summary>
A hot key expired and the herd arrived, as in section 8. The aggregate hit rate hides it completely: one key at 50,000 QPS missing for 200 ms is a rounding error against 200,000 QPS of hits. Add singleflight plus a fleet rebuild lock and a soft TTL for that key class, and alert on origin QPS directly rather than on hit rate. Track hit rate per key class so a single class cannot hide inside the total.
</details>

### Origin QPS spikes in a regular sawtooth

Signal: evenly spaced miss spikes at an interval exactly equal to a configured TTL.

<details><summary>Cause and fix</summary>
Many keys were written together and now expire together, as in section 8. Add jitter to every TTL in the cache wrapper. If the sawtooth survives jitter, something is rewriting the keys in lockstep, such as a warming job on a cron, so jitter the writes too.
</details>

### A user says their edit did not save

Signal: reproduces right after a write and resolves within the replica lag or the TTL.

<details><summary>Cause and fix</summary>
Either the read went to a lagging replica (section 2) or the cache was filled from that replica after the write, which pins the stale value for the full TTL. Route post-write reads to the primary or use a log-position check, and never fill the cache from a replica for a key that was just written.
</details>

### One Redis shard is at 100 % CPU and the others are idle

Signal: per-shard CPU is wildly skewed; the top key is a large fraction of total QPS.

<details><summary>Cause and fix</summary>
A hot key, and more shards will not help, because hashing sends that key to one shard (section 9). Put a one-second local cache in front of it, replicate the key across N suffixed copies, or move the reads to the edge if the response is public.
</details>

### Every endpoint slows down while the cache is up and healthy

Signal: cache p99 climbs to tens or hundreds of milliseconds; cache error rate stays near zero.

<details><summary>Cause and fix</summary>
A slow cache is worse than a missing one, because every request waits for it and then still does the origin read. The fix is a hard client timeout of about 5 ms, treating a timeout as a miss, plus a circuit breaker that stops consulting the cache when timeouts exceed a threshold. Alert on cache p99, not only on cache errors.
</details>

### Hit rate falls off a cliff right after a deploy

Signal: hit rate drops to near zero at the deploy timestamp and recovers over minutes.

<details><summary>Cause and fix</summary>
Expected if the deploy bumped a key version (section 3), which is the correct way to ship a struct change and makes every old entry unreachable at once. The problem is the unthrottled refill. Roll the deploy gradually, pre-warm the top-N keys, and confirm the origin can take the miss rate before you ship. If no version changed, the cache was flushed or restarted instead, and that is a cold-cache incident.
</details>

### A user sees another tenant's data

Signal: one report, unreproducible, with the wrong data belonging to a different customer.

<details><summary>Cause and fix</summary>
A key missing its tenant segment, so two tenants collided on one key (section 5). Stop and treat it as a security incident. Add the tenant prefix, bump the key version so every existing entry is abandoned, and add a test that rejects any key-building function whose output lacks a tenant segment.
</details>

### A revoked user can still open the document

Signal: time between the revoke event and the first 403 matches the ACL cache TTL.

<details><summary>Cause and fix</summary>
The permission cache is doing exactly what it was configured to do (section 12). Shorten the allow TTL to 10 to 60 seconds, publish revoke invalidations to every region, and route privileged actions around the cache entirely. Measure revoke-to-deletion time as an explicit metric.
</details>

### A deleted short URL still resolves for some users

Signal: it works for some clients and not others, and purging the CDN changes nothing for the affected ones.

<details><summary>Cause and fix</summary>
A 301 cached in the browser, which no purge can reach (section 11). Send an explicit `max-age` with every redirect you might later need to retract, or use 302 or 307.
</details>

### The feed shows yesterday's posts

Signal: projection consumer lag, in seconds, exceeds the view's freshness target.

<details><summary>Cause and fix</summary>
The projection is behind rather than broken (section 10). Add consumer parallelism or repartition by `user_id`, and expose the view's watermark so the interface can say how old the data is instead of implying it is current. Alert on lag in seconds against the freshness target, not on lag in offsets.
</details>

### What to measure

| Metric | Why it matters | Typical alert |
|---|---|---|
| Hit rate, per key class | The total hides a regression in one class | A 10 % drop from baseline, per class |
| Origin QPS | The load that actually reaches the database | Any spike, regardless of hit rate |
| Cache p50 and p99 | A slow cache is worse than no cache | p99 above 5 ms for a distributed cache |
| Cache error and timeout rate | Network, cluster and client problems | Above 0.1 % |
| Top-1 key share of QPS | Finds skew before users do | Above a few percent of total |
| Eviction rate | The cache is too small, or full of junk | Sustained high |
| Stale age p99 | Age of the oldest value being served | Above the business limit for that read |
| Rebuild duration | Sets the herd size directly | Tail anomaly |
| Replica lag p99 | Read-your-writes failures | Above the routing threshold |
| Projection lag, in seconds | View drift | Above the view's freshness target |
| CDN hit ratio | Edge effectiveness | A drop from baseline |
| Revoke-to-deletion time | Security exposure window | Above the permission TTL |

## 15. What this does not solve

- A cache does not make a slow query fast. It postpones the slow query until the first miss, and then hands you the slow query and a cold cache simultaneously. Fix the index first.
- A cache does not give you strong consistency, and cache-aside with delete-on-write specifically does not. The stale-fill race in section 3 survives correct ordering; closing it takes a lease or a versioned set, and even then the TTL tail remains. Reads that must be strong go to the source of truth.
- Replicas do not give read-your-writes. Routing or a position check does.
- More cache shards do not fix one hot key, because the hash puts that key on one shard regardless of how many exist.
- A materialized view does not give read-after-write. It lags by the projection lag, always.
- A CDN purge does not reach a browser that already holds a cacheable response. Nothing does.
- A cache is not a system of record. Sessions are the conventional exception: Redis with AOF or replication holds them, the lookup is by token, and a miss falls back to re-authentication rather than to data loss.

When a layer fails you are choosing between serving something possibly wrong and serving nothing. Decide per endpoint, in advance:

| Decision | Choice |
|---|---|
| Cache down, public read | Fail open to the origin, with a hard concurrency cap so you shed load instead of killing the database |
| Authorization service down, read-only action | Serve the cached decision until its TTL, then fail closed |
| Authorization service down, privileged action | Fail closed immediately |
| Config or flag service down | Keep the last known values; new processes fall back to compiled defaults |
| Payment status SoT down | Show "processing". Never synthesize a status |
| Counter service down | Show an approximate or suppressed value |

## 16. In an interview

Bring caching up after you have listed the read patterns and assigned each a freshness tier, never before. "I'd add Redis" as an opening move is a reflex. The same sentence, after you have named the access pattern, its QPS and its freshness budget, is a decision.

> "This read is a point lookup at 200K QPS and a few seconds of staleness is fine. The SoT is the users table. Cache-aside on `user:v3:{id}` with a 10-minute TTL, the write path commits then deletes the key, and singleflight plus a soft TTL protect it when it expires. If Redis is down I fall back to the primary with a concurrency cap."

![The 14-step read-scaling loop with exits at steps 5 and 6](assets/caching-and-read-scaling/13-read-scaling-loop.svg)

That figure is the order to work in, and the two exits are the part people skip:

1. List the read access patterns by name: `getUserById`, `listOrdersByUser`, `searchProducts(q)`, `getFeed(user, cursor)`.
2. Give each one QPS and a latency target, p50 and p99 separately.
3. Give each one a freshness tier.
4. Name the source of truth for each.
5. **Exit:** is an index enough? If yes, stop.
6. **Exit:** are read replicas enough? If yes, stop.
7. Decide what to cache: object, list, query result, aggregate, or decision.
8. Design the key: namespace, version, tenant, variant.
9. Choose the invalidation: TTL, delete on write, events, versioned keys.
10. Design the miss path: coalesce, cap, fall back, fail open or closed.
11. Add stampede protection: singleflight, soft TTL, jitter.
12. Handle hot keys: edge, local L1, replication, split by change rate.
13. Define what "Redis is down" means for each endpoint.
14. Name the metrics and the alert thresholds.

| Question | A good answer | What a staff answer adds |
|---|---|---|
| What happens when this hot key expires? | Singleflight and a soft TTL give one rebuild; others get the stale value | The herd formula, `read rate × refill time`, and the feedback loop that makes it escalate |
| What if Redis is unavailable? | Timeout, circuit breaker, fall back to the origin | A concurrency cap on the fallback, so the origin sheds load rather than dying, and which endpoints fail closed instead |
| How stale can this value be? | The TTL | TTL plus invalidation lag, stated per access pattern, and the metric that proves it |
| Who invalidates this key? | The writer, after the DB write | Plus the event consumer for other regions, and what recovers a lost delete |
| Can this cache serve a stale permission? | Short TTL and revoke events | The allow/deny asymmetry, and privileged actions bypassing the cache |
| A deploy changes the cached struct. Then what? | Bump the key version | Why decode errors will not catch it, and the throttled refill plan |
| What if replica lag hits 30 s? | Route critical reads to the primary | A log-position check, and never filling the cache from a replica post-write |
| Does the cache scale with users or with data? | With traffic | With the hot key class; hot classes need the edge or replication, cold classes stay in the SoT |
| Is the cache ever a system of record? | No | Sessions, with AOF or replication and re-auth on a miss |

Three worked examples that each turn on something different:

**A URL shortener redirect at 100K+ QPS.** The read is a point lookup on a short code, and a deleted code must stop working within minutes. The CDN takes the large majority of reads with a surrogate key per code; Redis holds `short:v1:{code}` with a one-hour TTL behind it; `neg:short:v1:{code}` at 30 seconds stops ID scanners from reaching the database. The interesting parts are that a viral code is a textbook hot key, answered with a one-second local cache in the redirect service, and that the 301 needs an explicit `max-age` or deletion never takes effect in browsers.

**A product detail page.** One page, three freshness tiers: name and images in minutes, price in seconds, stock in near real time. Cache them as three separate keys with three TTLs (`product:meta:v3:{id}` at an hour, `product:price:v2:{id}:{region}` at 30 seconds, `product:stock:v2:{id}:{region}` at 5 seconds) and compose at render. The lesson is that a single cache entry for the page would have to take the shortest TTL of its parts, so the title would be re-fetched every five seconds to keep stock honest.

**Payment status.** The answer is that you do not cache it, and saying so is the strong answer. Terminal states (succeeded, failed) are immutable and may be cached briefly; `pending` must never be cached, because a cached `pending` shown after the payment succeeded is the exact failure users escalate. If clients poll hard, rate-limit server side and push them toward webhooks.

### Drills

Five minutes each. Design only the read path.

| Prompt | Model answer |
|---|---|
| `GET /users/{id}`, 200K QPS, 2 KB, user-initiated edits | Cache-aside `user:v3:{id}`, TTL 10 min, commit then delete, singleflight, primary for post-write reads, p99 under 5 ms |
| `GET /search?q=&filters=&sort=`, 30K QPS, long tail | Search index for everything; result cache for the top 1 % of queries only, keyed on a normalized hash, TTL 60 s; the tail bypasses the cache |
| One short code suddenly takes 100K QPS | CDN with a surrogate key, local cache TTL 1 s, `short:v1:{code}` behind it, singleflight, soft TTL, `stale-if-error` |
| `canRead(user, doc)`, 20K QPS | `acl:v4:{tenant}:{user}:read:{doc}`, TTL 30 s for allows, revoke events to all regions, privileged actions bypass |
| `GET /users/{id}/orders?cursor=`, fresh after checkout | Replica with lag-aware routing; cache page 1 only, TTL 30 s, deleted on order create; deep pages go to the index |
| Top 100 players, near real time during contests | Redis ZSET updated by score events, read with `ZRANGE ... REV`; one globally hot key, so serve it from the CDN and local caches; snapshot for cold start |

## 17. Quick Reference

```text
Read path:   client → client cache → CDN → gateway → local cache → distributed cache → replica → SoT
Each layer:  what, key, writer, invalidator, miss path, failure behavior

Default:     cache-aside + commit then delete + TTL as the backstop
Race left:   slow reader fills the old value after the delete → lease, versioned set, short TTL
Never:       fill the cache from a lagging replica right after a write

Key:         entity:vN:{tenant}:{variant}:{id}    bump vN to change the value shape
Herd:        read rate × refill time               50,000/s × 20 ms = 1,000 queries
Stampede:    singleflight (per process) → lock:{k} SET NX PX (fleet) → soft TTL → XFetch → jitter ±10 %
Hot key:     edge, local L1 (1 s), key copies k#0..k#N-1, split by change rate
Replicas:    spread hot-row reads; no read-your-writes; full data copy each
Views:       durable, no fallback; apply idempotently with a version check; commit offset after apply
CDN:         public + versioned URL + immutable; private on anything personal; 301 needs max-age
Permissions: allows short (10–60 s), invalidate on revoke, privileged actions bypass the cache
```

| Layer | Freshness | What it looks like when it is wrong |
|---|---|---|
| Source of truth | Correct by definition | Not applicable |
| Read replica | Replication lag, ms to tens of seconds | Read-your-writes failures |
| Distributed cache | TTL plus invalidation lag | Stale values, permission leaks, stampedes |
| Local in-process cache | Its own TTL, per instance | N instances disagreeing at once |
| Materialized view | Projection lag, seconds | Drift from the SoT, needing a rebuild |
| CDN | `Cache-Control` plus purge propagation | Old content everywhere, with a long tail |
| Client cache | Whatever headers allowed | Old data on clients that never ask again |

| Setting | Typical value | Trade-off if you raise it |
|---|---|---|
| Object TTL | 5 to 60 min | Higher hit rate, longer stale tail after a lost delete |
| Price or stock TTL | 5 to 30 s | Less origin load, visibly wrong numbers |
| Permission allow TTL | 10 to 60 s | Fewer authz calls, longer revoke exposure |
| Negative TTL | 10 to 60 s | Fewer origin hits for absent keys, longer invisibility after create |
| Local cache TTL for hot keys | 1 to 5 s | Less shared-cache load, more drift between instances |
| Soft / hard TTL | 60 s / 300 s | A wider gap serves stale for longer during an origin outage |
| Rebuild lock lease | 5 s | Must exceed a normal rebuild; too long blocks rebuilds after a crash |
| TTL jitter | ±10 % | Wider spread, less predictable expiry |
| XFetch `β` | 1 | Refreshes earlier, more origin load |
| Cache client timeout | ~5 ms | A slow cache slows every request; too short gives false misses |
| CDN `max-age` / `stale-while-revalidate` | 30 s / 60 to 300 s | Less origin load, older content |

| Latency | Typical |
|---|---|
| Local in-process cache read | Microseconds |
| Distributed cache read, with the network hop | 1 to 5 ms |
| CDN edge hit | 5 to 30 ms |
| Read replica query | 5 to 50 ms |
| Replica lag | Under 1 ms normally, tens of seconds under load |
| Projection lag | Seconds |
| CDN purge propagation | Seconds to minutes |

| Anti-pattern | Fix |
|---|---|
| "Add Redis", with no key or invalidation plan | Work the 14-step loop; name the pattern, the key and the invalidator |
| One `user:{id}` blob containing mutable counters | Split by change rate (section 9) |
| A long TTL on permissions | 10 to 60 s plus revoke events |
| Personalized content with `Cache-Control: public` | `private` or `no-store` |
| A cache for every query | Cache the head of the distribution only |
| No version segment in the key | `user:v3:` style keys |
| Cache filled from a replica after a write | Fill from the primary, or use a versioned set |
| Alerting on hit rate alone | Alert on origin QPS and on hit rate per key class |

## 18. Related Notes

- [Index Fundamentals](../03-data-modeling/07-index-fundamentals.md): the check that comes before any cache.
- [Access Patterns and Keys](../03-data-modeling/01-access-patterns-and-keys.md): key shapes and partition skew.
- [Redis Internals](../04-storage/04-redis-internals.md) and [Redis as a Distributed System](../04-storage/05-redis-as-a-distributed-system.md): data structures, eviction policies, cluster slots, replica reads.
- [Replication](../05-scaling-data/01-replication.md): replica lag, read-your-writes, monotonic reads, failover.
- [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md): why one hot key stays on one shard.
- [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md): why a lock lease alone does not stop a slow holder.
- [Messaging and Streams](../08-async/01-messaging-and-streams.md) and [Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md): the pipelines behind projections and invalidation buses.
- [Bloom Filters](../09-specialized-structures/01-bloom-filters.md): a filter in front of the negative cache.
- [Read-Heavy Feeds](../10-problems/02-read-heavy-feeds.md): the timeline design in full.
