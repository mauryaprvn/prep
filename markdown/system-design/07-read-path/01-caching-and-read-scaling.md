# Caching and Read Scaling

Say your profile endpoint, `GET /users/{id}`, takes 200,000 reads a second. Each response is about 2 KB, so that's 400 MB/s, roughly 3.2 Gbit/s, and every read is a query on the primary database. You've already looked at the plan. It's a primary-key lookup, and there's nothing left to tune in the query itself. The database is answering the same small set of questions a few hundred thousand times a second and doing the full work every time.

So you put Redis in front of it. How much load that takes off the database depends on the hit rate:

```text
hit rate   reads that reach the DB (200,000/s total)
99 %       2,000/s
95 %       10,000/s     5x more than at 99 %
90 %       20,000/s
```

Dropping from 99 % to 95 % looks like a small wobble on a hit-rate graph, and it sends five times as many queries to the database. That wouldn't matter if the database still had its old capacity, but by then it usually doesn't. Once the cache ships, the database only sees miss traffic, so that's the load you size it for. A few points of hit rate can then push it over the edge while the hit-rate graph still looks fine.

The cache is also a second copy of the data, and a copy can be wrong in ways the database can't. It can hand out the value from before the last write, or another tenant's value if the key left out the tenant. When a hot key expires, ten thousand readers can miss at the same moment and all go to the database you just downsized.

Redis isn't the only copy, either. Every layer between the client and the database can hold one:

![Layered read path from the client to the source of truth, with typical latency per layer](assets/caching-and-read-scaling/01-layered-read-path.svg)

The store that accepts the write is the **source of truth** (SoT). It's correct by definition, since "correct" just means "agrees with the SoT". Every other box in the figure is a **derived copy**: a replica, a cache, a materialized view, a search index, a CDN object, or a copy on the user's device. Any derived copy can be stale, evicted, or missing, and sooner or later each of them will be.

So for each layer you add, you should be able to say what it stores, under which key, who writes it, who invalidates it, what happens on a miss, and what happens when the layer itself goes down.

## 1. Fix the query before you add a tier

Before any of that, make sure the query isn't the problem.

An **index** is a separate structure over one or more columns. It turns a scan into a lookup whose cost grows with the logarithm of the table size instead of with the table size. The database updates it in the same transaction as the row, so the index can never disagree with the table and you never have to think about it going stale. A cache gets no such guarantee.

People mix up indexes and caches because both make reads faster, but they fix different problems. An index makes one query cheaper. A cache means fewer queries run at all. If the plan shows a sequential scan over ten million rows, add the index and you're done: there's no second copy and nothing to go stale. If 200,000 clients want the same forty rows, the index is already doing its job, and the database still runs 200,000 index lookups a second. No index helps with that. A cache can't fix the sequential scan either, because the scan runs again on the first miss after a restart.

A **covering index** goes one step further. It includes every column the query selects, so the database answers from the index pages and never reads the row. You pay for it on every write, since each extra column is more index to update and more pages to keep in memory.

> [!CAUTION]
> Read the query plan before you add a cache. A missing index costs less to fix than a cache tier costs to run, and a cache in front of a bad query only hides it until the first miss storm. Then you have the bad query and a cold cache at the same time.

Once the plan is as good as it gets and the primary is still out of CPU, the next step is to run that same query on more machines.

## 2. Read replicas, and the bug they introduce

A **read replica** is an asynchronous copy of the primary that serves reads and doesn't accept writes from clients. The primary streams its changes to each replica, and the replica applies them in order. [Replication](../05-scaling-data/01-replication.md) covers how that stream works and how replicas get built.

Replicas are the right tool when the primary is short on CPU or IO and the queries need the SQL engine: joins, range scans, ad hoc filters, any workload where you can't list the queries ahead of time. Read capacity grows almost linearly. Four replicas handle about four times the reads, and that holds even for one very popular row, because every replica has every row. A cache cluster can't do that, and section 9 shows why.

Replicas have real limits, though. A replica can be a millisecond behind the primary, or thirty seconds behind under load or behind a long transaction. Each one stores the whole data set, so adding read capacity for one hot table means paying for an entire database. Rows that are hot for writes get no help, because the lock contention stays on the primary. And a replica read is still a network hop plus parse, plan and execute, typically 5 to 50 ms, so no number of replicas gets you to one millisecond.

The lag causes a bug you'll probably hit in the first week of sending reads to replicas. A user changes their display name and the write commits on the primary. Your handler redirects them to their profile, that `GET` lands on a replica forty milliseconds behind, and they see the old name. They refresh, hit a different replica, and see the old name again. As far as they can tell, the save didn't work. This is a **read-your-writes** violation, and plain replica routing produces it by default.

The simplest fix is to send any read that follows a write to the primary. That's correct for that request and costs primary CPU. A sticky session goes further and pins the user to the primary for N seconds after any write. It's correct for that user, but it complicates load balancing and connection pooling. Lag-aware routing reads each replica's reported lag and falls back to the primary above a threshold. It adapts to lag spikes, but the lag figure itself arrives late, so the threshold is a guess.

The first option only covers the request right after the write, and the other two are correct only while the lag stays under N seconds or under the threshold. A position check doesn't depend on timing. The write returns its log position, you keep that position in the user's session or a cookie, and a replica can serve that user only after it has replayed past it. This needs support from the database, such as `pg_last_wal_replay_lsn()` in PostgreSQL or `WAIT_FOR_EXECUTED_GTID_SET` in MySQL, and it's the most work of the four.

Failover brings its own trouble, and you usually find it during an incident. After a failover the new primary is whichever replica got promoted, and the other replicas may be ahead of it or behind it, so reads can briefly go backwards in time. If your application cached the old primary's address, it also keeps writing to a machine that's no longer the primary until DNS or service discovery catches up.

When you're choosing between a replica and a cache, it usually splits like this:

| Situation | Better choice |
|---|---|
| Many different ad hoc or analytical queries | Replica |
| One query shape at 100K QPS | Cache |
| A known set of small, very hot entities | Cache |
| Joins across several tables | Replica |
| Sub-millisecond latency target | Cache, or a local in-process cache |
| Read-after-write is non-negotiable | The primary, and neither of the other two |

A replica is the same SQL engine on more hardware. It won't get below about five milliseconds, and serving one row 200,000 times a second costs it as much as serving 200,000 different rows. To get past that, you store the answer itself, keyed by what was asked, so most reads never reach SQL at all.

## 3. Cache-aside, and the race it leaves open

**Cache-aside**, also called lazy loading, is where you start unless you have a specific reason not to. The application checks the cache first. On a miss it reads the database and writes the result back into the cache. The cache sits beside the read path and knows nothing about your database.

The usual first use is an **object cache**: a key-value map from an entity's ID to its serialized value, so `user:v3:123` holds the bytes for user 123.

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

A few choices in that code need explaining.

Start with the `v3` in the key. It's the schema version of the serialized struct, and you need it. Say you add a field to `User` and deploy. The new binary now reads bytes the old binary wrote, and most decoders accept that without complaint: they fill in the fields they recognize and leave the new one at its zero value. There's no error. You just get users whose `plan` is `""` and whose `created_at` is the zero time, for as long as the TTL allows. Decode errors won't catch this, so bump `user:v3` to `user:v4` whenever the struct changes, and the new code can no longer read an old value at all. You get one wave of misses after the deploy, but you know it's coming and can rate-limit it.

The serialization format matters at this QPS too. JSON is easy to read in `redis-cli` and expensive to parse 200,000 times a second. `msgpack` keeps the field names, so a text-heavy value barely shrinks. Protobuf drops field names and comes out smaller. How much you save depends on the ratio of field names to field values in your payload, so measure with your own data before you switch.

On a write, the code deletes the key instead of setting the new value. A set stores whatever the writer has in hand, and when two writers race, their sets can land in either order and leave the older value in the cache for good. Deletes don't have that problem. Whichever one lands last, the key ends up empty and the next reader loads the current row.

It also writes the database first and deletes the cache second. If you do it the other way round, you'll see stale values regularly. Between your delete and your commit there's a gap in which a reader misses, reads the old row (still the committed one), and puts it back in the cache. Then your write commits, nothing deletes the key again, and the stale value stays for the full TTL.

Getting the order right still leaves a smaller race, and no ordering removes this one:

![The stale-fill race in cache-aside: a slow reader writes an old value after the writer deletes the key](assets/caching-and-read-scaling/03-stale-fill-race.svg)

1. Reader R misses and reads v1 from the database.
2. Writer W commits v2 and deletes the key.
3. R, which was slow, now sets the key to v1.
4. Every subsequent reader gets v1 until the TTL expires.

For this to happen, R has to read before W commits and write after W deletes, so the window is small. It gets wider when reads slow down, though, and reads slow down under load, which is when you can least afford stale data. Once R's write lands, nothing in cache-aside fixes it. The stale value stays until the TTL runs out.

Two techniques close the race. The first is a **lease**. On a miss, the cache gives the reader a token. A delete invalidates any outstanding tokens, and the cache rejects a set that carries a dead token, so R's late write is dropped. Facebook's memcache works this way ([Nishtala et al., NSDI 2013](https://www.usenix.org/conference/nsdi13/technical-sessions/presentation/nishtala)). The second is a **versioned set**. You store the row version with the value and set through a Lua script that overwrites only if the incoming version is higher, so R's v1 loses to W's v2 whichever arrives first. The difference between them is where the ordering information lives: with a lease it's in the cache, and with a versioned set it's in your data.

Two cheaper measures narrow the window without closing it. A delayed second delete deletes the key again after a delay longer than a typical read. It's easy to build, and a read slower than the delay still gets through. A short TTL limits how long a stale value can survive, and you keep one whichever fix you choose.

> [!WARNING]
> Don't fill the cache from a lagging replica right after a write. The replica returns the row from before the write, the cache stores it, and no writer is left to delete it, so it stays stale for the full TTL. A longer TTL makes this worse. For keys that were just written, fill from the primary or use a versioned set.

## 4. Who loads the database, and where the write goes

Cache-aside is one of several named patterns, and the names follow a scheme. Each pattern answers two questions. On a read miss, does your application load the database, or does the cache? And on a write, does the value go through the cache, around it, or only into the cache, to be written to the database later?

![Cache strategies: who loads the database on a miss, and where a write goes](assets/caching-and-read-scaling/04-cache-patterns.svg)

The suffix in each name gives the answer:

- `-aside`: the cache sits beside the path. Your application loads the database on a miss.
- `-through`: the cache sits in the path. The cache loads the database on a read miss (read-through), or writes the database before returning (write-through).
- `-around`: the write goes around the cache to the database. The cache fills on the next read.
- `-behind` or `-back`: the cache acknowledges the write immediately and writes the database later.

Most of the differences are small. Three of them can decide a design.

Write-through puts the cache on every write. Each write waits on two systems in a row, and a Redis outage stops writes, where with cache-aside it would only slow reads down. In return, reads see a write almost immediately. That trade is worth it when writes are rare and reads must see them right away.

Write-behind acknowledges a write before it's durable. The cache says yes, a flusher writes the database some time later, and a crash in between loses the write while the client believes it succeeded. That's fine for view counts and not fine for anything you can't reconstruct. If you want write-behind for data that matters, put a durable queue between the cache and the database so pending writes survive a crash. At that point you've built a write-ahead log, and it's worth asking whether you wanted one.

Stale-while-revalidate returns the old value straight away and refreshes it in the background. No reader waits on the origin, so your p99 stops following database latency. The cost is that everyone who reads during the refresh gets a value a few seconds old. For user-facing reads, where a few seconds of staleness goes unnoticed and slow pages don't, this is usually the right default. Section 8 builds it from a soft TTL.

Refresh-ahead reloads hot keys on a timer before they expire. That helps for a key read constantly. For a key read rarely, you're spending origin queries on values nobody asked for.

| Pattern | Read path | Write path | Stale window | Use when |
|---|---|---|---|---|
| Cache-aside | App reads cache; miss goes to DB and fills | App writes DB, then deletes the key | The stale-fill race, plus the TTL tail | Almost always; the default |
| Read-through | App reads cache; the cache loads on a miss | Same as cache-aside | Same as cache-aside | You have a cache library or service with loader functions |
| Write-through | Same as read-through | App writes cache; cache writes DB synchronously | Near zero after a write | Read-heavy, rare writes, fresh-after-write reads |
| Write-around | Cache fills only on a read | App writes DB only | Until the next miss or TTL | Write-heavy data rarely read soon after a write |
| Write-behind | App reads cache | App writes cache; a flusher writes DB later | The DB trails the cache | Counters and low-value writes, ideally behind a durable queue |
| Refresh-ahead | Cache returns; a refresher reloads hot keys early | Same as the base pattern | Small | Hot keys with a predictable read rate |
| Stale-while-revalidate | Return stale at once; refresh in the background | Same as the base pattern | The grace window | Latency matters more than seconds of freshness |

Where the copy lives (in the process, in a distributed cache, at the edge) is a separate decision. These patterns decide who keeps the copy up to date. Settle the pattern first, then pick where the copy goes.

## 5. What belongs in the key

The key is the only thing keeping two different values apart in the cache, so it has to include everything the value depends on. Each part of a good key prevents a specific bug:

1. A namespace for the entity type, such as `user:`, `doc:`, `feed:`, `acl:`. Without it you can't invalidate a whole class of keys, and you can't tell what a key is when you find it in a memory dump.
2. The schema version, as in section 3: `user:v3:123`.
3. The tenant or region scope in any multi-tenant system: `tenant:acme:doc:v5:abc`.
4. Every variant the value depends on: locale, device class, experiment arm, currency. If the response changes with it, the key has to change with it.
5. No plaintext personal data, because keys show up in logs, slow-query output and monitoring dashboards.
6. A stable serialization for any derived part. Sort parameters before you hash them, or the same logical query produces different keys.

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

Put together, the shape is `entity:vN:{tenant}:{variant}:{id}`.

| Anti-pattern | Why it fails |
|---|---|
| `user_123`, no namespace | No way to invalidate a class; collides after a rename |
| `q={raw user query string}` | Whitespace, parameter order and escaping produce different keys for one query |
| A timestamp in the key | Cardinality explodes and the hit rate goes to near zero |
| One key holding everything about a user | The value grows without bound and a one-field update rewrites all of it |
| No tenant prefix | Cross-tenant data leak at the first key collision |

Write a test for the last row. A unit test that checks every key-building function emits a tenant segment catches in CI what a customer would otherwise report.

## 6. Lists, query results, and the caches inside your process

So far every read has been a point lookup by ID, which the object cache handles well. Plenty of endpoints aren't like that. `listOrdersByUser`, `search?q=`, `homeFeed(user, cursor)` and `viewCount(video)` each break the object cache in a different way.

To pick a cache shape for one of them, start with the shape of the read: point, range, ranked, text search or aggregate. A `GET` is ideal for a point lookup and useless for "ranked top 100". Then look at reuse, meaning how many distinct keys exist and whether each is read often enough to earn its memory. A key read once is pure overhead. Ask how much of the cached value a single change forces you to rewrite. Finally, check risk and size, because a permission decision or a 50 MB value changes the answer whatever the latency looks like.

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

A list cache serves calls like `getCommentsForPost(post_id)` or `getFollowers(user_id)`. If you serialize the whole list under one key, every insert rewrites all of it, and that gets worse as the list grows. Store the list as IDs in a structure where you can change one element cheaply, and keep the bodies in the object cache. A new comment then touches one element, and many lists share one copy of each body.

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

The cursor is inclusive, and the reader drops any IDs it already returned at that exact score. An exclusive cursor, written `(cursor` in Redis, looks simpler, but it skips every comment that shares a timestamp with the last one on the previous page. Two comments posted in the same millisecond are enough to lose one, and you're unlikely to see that in local testing.

`ZREVRANGE` and `ZREVRANGEBYSCORE` have been deprecated since Redis 6.2, though they still work. New code uses `ZRANGE` with `REV` and `BYSCORE` ([Redis `ZRANGE`](https://redis.io/docs/latest/commands/zrange/)). A sorted-set range read costs O(log n + k) for k returned elements.

Cap the list with `ZREMRANGEBYRANK` or `LTRIM` so a hot thread can't grow a key without bound, and send deep pages to a database index scan. Nobody pages to comment 4,000 often enough to make caching it worthwhile. To invalidate a whole list at once, bump a generation key such as `post:42:comments:gen` instead of issuing thousands of deletes.

### The query-result cache

Here the key is a hash of the normalized query and its parameters. Store row IDs as the value and hydrate them from the object cache. Normalization decides the hit rate: two requests that mean the same thing have to produce the same key.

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

Even with perfect normalization, the hit rate is `repeatedQueries / totalQueries`, and that ratio depends on your users, not your code. If `search?q=…&filters=…` is close to unique per user, the hit rate stays near zero, and you've built a cache tier that costs RAM and a network hop and gives almost nothing back. So cache only the popular queries. Count query frequency with a counter or a Count-Min sketch, cache the top-K with a short TTL of 30 to 60 seconds, and send the long tail to the search index or a replica.

> [!CAUTION]
> A query cache that stores every query can end up with a hit rate around 2 %. You're then running a whole cache tier, with its own failure modes and on-call pages, to take 2 % of the load off the database.

### The local in-process cache

A local cache is a bounded map on the application's own heap. The common eviction policy is LRU (least recently used), built from a hash map plus a doubly linked list. The map gives O(1) lookup, the list keeps keys in recency order so eviction pops the tail in O(1), and every hit moves its node to the head. In Go, `hashicorp/golang-lru` gives you this. On the JVM, Caffeine uses W-TinyLFU instead, which also weighs how often a key is read. Whichever you use, set a per-entry TTL as well as a size limit.

A hit takes microseconds and never touches the network. The catch is that N instances hold N separate copies, which can return N different answers at the same moment, and no invalidation message reaches all of them at once. So keep a local cache for values that are identical on every instance (configuration, feature flags, decoded JWT public keys) and for values where a second or two of disagreement between instances doesn't matter. A one-second TTL works well here. It caps the disagreement at one second and still removes almost all the load, and section 9 uses it for hot keys.

<details><summary>Check yourself: you cache <code>listOrdersByUser(user_id, page)</code> as a serialized JSON page with a 5-minute TTL. A user places an order and does not see it. What are the two separate problems?</summary>
First, invalidation: a new order has to invalidate that user's cached pages, and with one key per page you don't know how many pages exist, so a targeted delete is unreliable. Bump a generation key for the user instead, or cache page 1 only. Second, shape: with a serialized page, the new order rewrites the whole page, and the same order body is copied into every cached page it appears on. Store order IDs in a ZSET scored by creation time and hydrate the bodies from the object cache, so the insert is one `ZADD`.
</details>

## 7. Invalidation

Every pattern so far has put off one question: when a value changes, who removes the old copy, and how long does the old copy live until then? There are three basic ways to handle it.

The simplest is time. The entry expires on its own after N seconds. You configure nothing else and the cache never hears about writes, so a value can be stale for the whole TTL.

The second is an event. Something that knows about the write removes the entry: the writer itself, or a consumer reading a change stream. Staleness is then bounded by how long the event takes to arrive. If the event is lost, you're back to waiting for the TTL.

The third is identity. Nothing gets removed. The key changes instead, so readers stop asking for the old value and it ages out of memory with nothing pointing at it. The schema version from section 3 works this way, and so do generation keys. There's no message to lose, but the reader has to learn the current version before it can build the key.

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

In practice, start with cache-aside, delete on write, and a TTL as the backstop. The delete keeps values fresh, and the TTL limits how long a value stays stale when a delete fails. Once many caches in many regions need the same invalidation, move from deletes issued by the writer to an event bus, so the writer doesn't need to know who's caching what. For a schema change, bump the version in the key; never flush the cache to deploy. For a shared list with many writers, bump a generation instead of doing targeted deletes, because you can't reliably list every key.

Most invalidation incidents come from one of two mistakes. The first is a **lost delete**: the database commit succeeded and the `DEL` failed, so the value is stale for the full TTL and nothing is going to fix it. Deletes are idempotent, so retry them. For anything that matters, publish the invalidation on a bus with at-least-once delivery, because an in-process retry dies with the pod. The second is a **mass invalidation**: a deploy bumps a version or a script deletes a million keys, and a million misses reach the origin within a second. Stagger it, or bump a generation and let the old generation's TTLs expire on their own schedule.

### Caching absence

A **negative cache** stores the fact that a key doesn't exist, so repeated lookups for it stop at the cache. Without one, a request for a deleted user, an enumeration probe walking `/user/1`, `/user/2`, or a password reset for an unknown address is always a cache miss and always a database query. An attacker scanning IDs gets every request through to your primary.

```text
on miss:
  v = db.get(k)
  if v is None:
    cache.set("neg:" + k, "MISS", ttl=30s)
    return None
  cache.set(k, v, ttl=300s)
  return v
```

Negative caching sits in this section because its one real setting is an invalidation question: how long can a newly created object stay invisible? That's the negative TTL. Keep it short, 10 to 60 seconds, or delete the negative entry when the object is created.

Watch two more things. Don't let the negative cache leak existence through timing or headers. A 403 has to look the same whether the resource exists or not, or the cache becomes an enumeration oracle. And a scanner asking for ten million absent keys will fill the cache with junk and evict the hot entries, so cap the negative keyspace, scope it per client, or put a [Bloom filter](../09-specialized-structures/01-bloom-filters.md) in front of it.

All three approaches keep the TTL as a backstop, and so far expiry has looked free. For an ordinary key it is. For a key that a hundred thousand clients want, expiry sends all of them to the database at once.

## 8. The herd that arrives when a hot key expires

A **cache stampede**, or thundering herd, happens when one hot key expires or is deleted and every concurrent reader misses at once. Each of them goes to the origin on its own and rebuilds the same value.

The number of readers that pile up is the read rate times the rebuild time:

```text
herd = read rate × refill time
50,000 reads/s × 20 ms  = 1,000 concurrent origin queries
50,000 reads/s × 200 ms = 10,000 concurrent origin queries
```

Both lines are the same key, and the second is where the first leads. The first thousand queries slow the database down. A slower database means a longer refill time, which means a bigger herd, which slows the database further. And you sized this database for the traffic it gets while the cache is working, so it has no spare capacity for miss traffic on this scale.

![Origin queries for one hot key with no protection, with per-process singleflight, and with a fleet-wide lock and soft TTL](assets/caching-and-read-scaling/05-stampede.svg)

Take `product:v2:p_42` at 50,000 reads a second. Here's one expiry with no protection, with singleflight, and with a fleet-wide lock plus a soft TTL (60 seconds soft, 300 seconds hard, as described under Soft TTL below):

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

### Singleflight, inside one process

**Singleflight**, or request coalescing, lets one goroutine per key run the loader while the others wait for its result.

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

Look at the `context.WithoutCancel` call. Without it, the loader runs on the first caller's context, so when that one client disconnects, its cancellation reaches the shared loader and every waiting request fails with it. The loader works on behalf of many requests, so it gets its own lifetime and its own timeout.

Singleflight only coalesces requests within one process. With 200 application servers you get 200 origin queries instead of 1,000. That's an improvement, and it's still 199 more than you need.

### One rebuilder for the whole fleet

To get down to a single query, you need a lock every process can see.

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

The `PX` on the `SetNX` gives the lock a **lease**, so a holder that crashes mid-rebuild doesn't block rebuilds of that key forever. The release is a compare-and-delete in Lua, not a plain `DEL`, because a holder whose lease already expired mustn't delete the lock the next holder has since taken.

The lease has a gap. It expires on the Redis clock, and a holder paused by GC or a slow query can't tell that its lease ran out, so it carries on as if it still held the lock. That's the fencing problem covered in [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md). For a cache rebuild, two rebuilds at once only waste a query, so the lease is enough here. It wouldn't be enough for a write.

### Soft TTL

The lock stops the herd, but one reader still waits for the whole rebuild, which hurts when the rebuild is slow. A **soft TTL** removes that wait. You store a logical deadline inside the value, shorter than the key's real TTL in Redis. After the soft deadline the value is still there and still returned right away; the read just also starts a refresh.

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

Redis only knows about the hard TTL. The soft deadline is a field in your value that only your code reads. A soft TTL without the lock inside `refreshAsync` makes the stampede worse: every reader past the soft deadline starts its own refresh, and you've swapped a herd of blocked readers for a herd of background goroutines. Always pair a soft TTL with a rebuild lock.

### Probabilistic early refresh

The lock waits for the herd to arrive and then picks one reader to do the work. **XFetch** refreshes before expiry instead. Each reader decides on its own to refresh early, with a probability that rises as expiry gets closer. Store `delta`, how long the last rebuild took, and the absolute `expiry`, then refresh when `now − delta·β·ln(rand) ≥ expiry` ([Vattani, Chierichetti and Lowenstein, VLDB 2015](https://www.vldb.org/pvldb/vol8/p886-vattani.pdf)).

```go
func shouldRefresh(delta time.Duration, expiry time.Time, beta float64) bool {
	// -ln(rand) is a random positive number. The gap does not depend on now;
	// the time left until expiry gets smaller, so the chance that gap > time left rises.
	gap := time.Duration(float64(delta) * beta * -math.Log(rand.Float64()))
	return time.Now().Add(gap).After(expiry)
}
```

The `delta` term means a key that's slow to rebuild gets refreshed earlier, which is what you want, since getting caught at expiry costs more for that key. Start with `β ≈ 1`. Raising it refreshes earlier and adds origin load. XFetch needs no locks or coordination, but it only makes concurrent rebuilds unlikely, so its bound on them is probabilistic.

### TTL jitter

All of that is about one key. You get a different herd when many keys expire together, and that happens whenever you write a lot of keys at once: a deploy that warms a million entries, a bulk import, the recovery after an outage. Keys written at the same moment with the same TTL expire at the same moment.

![TTL jitter: keys written together expire at one instant without jitter, and across a window with jitter](assets/caching-and-read-scaling/07-ttl-jitter.svg)

```go
func ttlJitter(base time.Duration) time.Duration {
	// ±10 % jitter: keys written together expire across a window of 20 % of the TTL.
	return base + time.Duration(rand.Int63n(int64(base/5))) - base/10
}
```

With ±10 % jitter, a 300-second TTL expires somewhere between 270 and 330 seconds, so a million misses that would have landed together spread over a minute. Put the jitter in your cache wrapper so that no call site can forget it.

<details><summary>Check yourself: you add singleflight and the origin still sees a spike every five minutes, matching your TTL. What is missing?</summary>
Jitter. Singleflight collapses concurrent misses on <em>one</em> key within <em>one</em> process. The five-minute spikes are many different keys expiring together because they were written together, and singleflight does nothing across keys. Add jitter to every TTL. If the spike persists, something is rewriting the keys together as well, such as a warmer or a batch job, so jitter the writes too.
</details>

## 9. One key lands on one shard

Section 8 assumed a key hot enough that its expiry hurts. That key causes trouble even while it's sitting in the cache. Read traffic isn't uniform: a few keys get a large share of the reads, and a long tail of keys get a few reads each.

![Read traffic by key: a few hot keys and a long tail. One hot key stays on one cache shard.](assets/caching-and-read-scaling/08-hot-keys.svg)

Typical hot keys are a celebrity's profile, the metadata of a video that just went viral, a popular short URL, a global feature flag, the top of today's leaderboard, the one product in a launch, or the login route at 9 a.m. on Monday. Popularity comes in bursts, and you usually can't predict which key it'll hit.

A cache cluster assigns each key to exactly one shard by hashing the key. Every read of a hot key goes to that shard, which spends all its CPU on one key while the other shards sit idle. Adding shards doesn't help, since the hash still sends the key to one of them. Replicas from section 2 don't have this problem: every replica holds every row, so reads of a hot row spread across all of them. That's the one case where replicas beat a cache. It's worth pointing out in an interview, because "add more cache shards" is the answer most people give, and it doesn't work.

Three fixes cover most cases.

If the response is public, move the reads up to a CDN or edge cache, which absorbs the hot key before it reaches your infrastructure. The hottest keys are very often public ones.

Otherwise, give each process a local cache with a one-second TTL. With 200 instances, the shared cache sees at most 200 reads a second for that key however hot it gets, and no user sees a value more than a second stale. It's the cheapest fix that works, and it needs no coordination.

The third option is to replicate the key. Write the value to `k#0` through `k#N-1`; the suffix changes the hash, so the copies land on different shards. Each reader picks one at random, and the reads spread across N shards. Invalidation now has to hit all N copies, so this suits values with a long TTL that rarely change.

A few other options fit narrower cases. Redis Cluster can serve reads from replica shards after `READONLY`, but those reads can lag the primary shard. You can split a hot list into parts so one update doesn't invalidate the whole thing, at the cost of merging the parts on every read. You can pre-warm known-hot keys before a launch, if you can predict which ones they are. Or you can move the key to its own instance or service, which gives you one more thing to operate.

### Splitting what changes often from what does not

Some hot keys come from how the value was modelled, and remodelling it makes the problem go away.

![A single blob with a counter is rewritten on every view; split metadata and counter by how often they change](assets/caching-and-read-scaling/09-hot-key-decomposition.svg)

Say you cache a video as one blob holding its title, description, thumbnail URL and view count. Every view changes the count, so every view invalidates the blob. At 100 views a second you're rewriting the title 100 times a second, and the title hasn't changed since upload. A value has to be rewritten as often as its fastest-changing field changes.

So split the value by how often each part changes. The metadata goes in the object cache with a TTL of hours. The counter goes in a store built for counting, and the read endpoint combines the two. Counters rarely need exact consistency, and once the counter is on its own you can pick a looser model for it:

- A sharded counter spreads one logical counter over N keys. Writers increment a random shard and readers sum them, which removes the write contention on a single counter key at the cost of N reads.
- A periodic merge increments in process memory and flushes to the central store every few seconds. It's the best choice at very high write rates. It loses the in-flight delta on a crash, which is acceptable for a view count.
- Approximate structures, HyperLogLog for unique counts and Count-Min sketch for frequencies, give answers with bounded error in a small fixed amount of memory, where the exact version needs memory proportional to the data.
- Periodic materialization suits a leaderboard or a trending list: a job rebuilds the top-K on a schedule and readers get a snapshot.

## 10. Materialized views, when there is no origin to fall back to

Everything so far assumes that on a miss you can go ask the database. Sometimes you can't. The rebuild may be so expensive that a cold cache amounts to an outage, or the source of truth may be unable to answer the query at any cost, because the data isn't stored in the shape the read needs.

A **materialized view** is a durable read model, computed ahead of time from the source of truth and stored in the shape of the read. Unlike a cache, it's persisted, and there's no origin behind it to fall back to: the view is the read path. A cache refills cheaply on misses, while rebuilding a view can take hours. A cache stays fresh through TTLs and invalidation, and a view is as fresh as its projection lag allows. A cache is a keyspace, and a view comes with a pipeline, idempotency rules and a plan for schema migrations.

With no fallback, most of the work goes into building the view correctly and being able to rebuild it. Common forms are a CQRS read model built from write-side events, a denormalized table fed by change data capture, a precomputed feed, a rollup table for dashboards, and a search index.

![Event-driven projections: writer, SoT, event bus, and durable read views](assets/caching-and-read-scaling/10-projection-pipeline.svg)

### The projection consumer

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

The loop commits the offset after applying the batch, never before. If it committed first and the process died before applying, every event in that batch would be lost, and in a durable view a lost event stays lost: there's no TTL to clean up after you and no origin to re-read. Applying first means a crash reprocesses the last batch, so the apply step has to cope with seeing the same event twice.

That's why `apply` has to be idempotent and has to tolerate reordering. At-least-once delivery, partition rebalances and your own crash recovery all deliver events more than once. Give every event a monotonic `version`, such as a log offset, an `updated_at`, or a per-aggregate sequence number, and apply a write only if its version is higher than the one already stored on the row. A duplicate then does nothing, and an event that arrives out of order loses to the newer data already there.

Here's a schema for a home timeline, where the read is "the newest N tweets for user U, paged by cursor":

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

The `WHERE timeline.version < EXCLUDED.version` clause is the idempotency rule written in SQL, and it lets you replay the entire event log over a live view without corrupting it. Some other details in the schema are easy to get wrong. The primary key is `(user_id, tweet_id)` because `ON CONFLICT` needs a unique constraint on exactly those columns. The time ordering lives in a separate index because PostgreSQL doesn't accept `DESC` inside a `PRIMARY KEY`. And the cursor compares the row value `(ts, tweet_id)` instead of `ts` alone, so two tweets with the same timestamp don't cause a skipped row at the page boundary.

This design spends work on writes to save work on reads. One tweet-created event becomes thousands of row writes, one per follower, and in return every read is a single indexed range scan. The expensive part runs asynchronously on the write side.

### Where the fanout stops working

![Twitter timeline: push for normal authors, pull for celebrities, merged at read](assets/caching-and-read-scaling/14-timeline-push-pull.svg)

Fanout-on-write breaks down for an account with 100 million followers. One tweet becomes 100 million row inserts, which takes minutes, so the fanout queue backs up and every ordinary user's timeline goes stale behind it. The fix is to stop pushing for those accounts. A small number of high-follower authors are left out of fanout, their tweets are fetched at read time from a per-author cache, and the reader merges the two sources. Those reads cost more, but there are few enough such authors that it's affordable. [Read-Heavy Feeds](../10-problems/02-read-heavy-feeds.md) works through the full design.

### Backfill, rebuild, and schema changes

A view is derived, so you have to be able to build one from nothing, and you'll need to: for a new view, after a projection bug, and on every schema change. If the log keeps full history, replay it: reset the consumer to offset 0 and apply everything again. Because the applies are idempotent, you can do this while the view serves live reads. If the log doesn't keep full history, take a consistent snapshot of the source of truth, record the log offset the snapshot corresponds to, and replay forward from there.

You can't alter a live multi-terabyte view in place, so you build the new one beside the old one:

```text
1. Start timeline_v5 (new schema) as a second projection of the same event stream.
2. Backfill it (replay, or snapshot and catch up) while timeline_v4 serves reads.
3. Wait until the v5 consumer lag is about 0.
4. Switch reads from v4 to v5: bump the version in the key or table name.
5. Keep v4 for a rollback window, then drop it.
```

The version in the table name does the same job as the version in the cache key in section 3. Two read models can exist at once, so the cutover is a single configuration change and a rollback is the same change in reverse.

The usual way a projection fails is by falling behind. Measure **consumer lag** in two units. In offsets, `latest offset − committed offset` tells you how much work is queued. In seconds, event time compared with now tells you how old the data a user sees is. Expose a per-view watermark so the interface can show "data as of 14:32", and alert when the lag passes that view's freshness target. When one partition can't keep up, repartition the consumer by `user_id`. [Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md) covers the other ways a projection fails.

Pick a durable view over a cache when the read path has to survive a cold cache, when the source of truth can't answer the query shape at all, or when rebuilding from zero takes too long to count as recovery. You can still put a cache in front of the view for sub-millisecond reads.

## 11. The edge, and the cache you cannot reach

Every cache so far runs inside your infrastructure, so every read still reaches your servers. A **CDN** answers the request from a point of presence near the user, and your origin never sees it. The cache key is the URL plus whichever request headers the response names in `Vary`, and you control all of it with HTTP headers ([RFC 9111](https://www.rfc-editor.org/rfc/rfc9111)).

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

Give public responses that are the same for every user a long `max-age`. Personalized responses should be `private` or skip the edge entirely. You can partition the edge key by user, but it's almost never worth it. For authenticated requests, a shared cache won't reuse a response to a request carrying `Authorization` unless the response explicitly allows it with `public`, `s-maxage` or `must-revalidate` (RFC 9111, section 3.5). That's a sensible default, so don't override it without a good reason. Content that changes over time goes at a versioned URL with `immutable`: each change gets a new URL, so there's nothing to invalidate. And never let a shared cache store a response carrying `Set-Cookie`.

> [!CAUTION]
> The costly CDN mistake is a personalized response sent with `Cache-Control: public`. The edge caches the first user's account page and serves it to everyone else who requests that URL. Send `private` or `no-store` on every response whose content depends on who asked, and test it, because your staging environment won't show you the problem.

When you do need to purge, the cheapest option is to publish a new versioned URL, which needs no purge at all. Next is purging a single URL, which propagates in seconds. A surrogate-key purge drops a related group such as everything tagged `tenant-acme`. A soft purge marks the object stale but keeps it, so `stale-if-error` can still serve it. Purges are best-effort, so rely on versioned URLs where you can.

> [!WARNING]
> A 301 is cacheable by default, so a browser that receives one with no `Cache-Control` may cache it for months. A CDN purge doesn't reach that browser, and neither does a deploy. If a deleted short URL has to stop working within minutes, send an explicit `max-age` with the 301, or use a 302 or 307 instead.

The 301 is one case of a wider problem: you have no way to invalidate a client's cache. Whatever you let a client store, you've agreed to treat as correct for as long as you let the client keep it.

## 12. Permission decisions, where stale means unsafe

Up to now a stale value meant a worse experience for the user. For authorization a stale value can be a security hole, and the direction of the staleness changes the cost a lot.

A **stale allow** is a cached "yes" that outlives a revoke, so someone keeps access you thought you'd removed. A **stale deny** is a cached "no" that outlives a grant, so someone waits thirty seconds for access they're entitled to. The first is an incident you may have to report. The second is a support ticket. So make the cache asymmetric: keep allows short and delete them on revoke, and let denies live longer where that takes load off the authorization service.

![Permission cache: the ACL cache sits between the app and the authorization service; an invalidation bus sends revokes to every region](assets/caching-and-read-scaling/11-permission-cache.svg)

The key is the decision, one entry per `(tenant, subject, relation, object)`, so a revoke can target exactly the decisions it invalidates:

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

Several things in that flow matter more than the TTL value. Revokes go out on an invalidation bus to every region, because a revoke that clears only the local region leaves access open everywhere else. A policy version in the key lets you invalidate every decision at once when the rules change, as opposed to the data. Privileged actions skip the cache entirely. That costs one authorization call on a rare path and removes the stale-allow risk from the operations where it would do the most damage. And the tenant is always in the key, because a cached allow that crosses tenants shows one customer's documents to another.

Real incidents here usually come from a one-hour TTL on permission decisions, so a revoke takes an hour to apply; from a local in-process copy of the whole policy bundle with no push invalidation, so each instance expires on its own schedule and nothing can speed it up; or from a key without a tenant prefix.

## 13. Freshness per read

With the layers covered, the remaining question is about each endpoint: how fresh does this particular read need to be? Answer it for each access pattern before you choose a layer, because the answer decides the layer.

Most reads fall into one of five tiers:

**Strong read-after-write.** Once the write returns, every reader everywhere sees it. Only the source of truth gives you this. Payment status and account balance need it.

**Read-your-writes.** The writer sees their own write immediately, and other readers may lag. You get it from primary routing or a position check for that user, as in section 2. Nothing else in this note provides it.

**Bounded staleness.** Readers can be behind, but only by a stated limit. A feed five seconds old is correct; a feed five minutes old is a bug. Most caching lives here, and you have to engineer the bound yourself.

**Eventual.** Readers converge, with no stated limit on how long it takes. Follower counts and trending lists are fine at this tier.

**Approximate.** The number is an estimate by design and nobody expects otherwise, as with "2.1M views".

Once a read has a tier, most of the design follows:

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
> Strong consistency on every read costs too much, and most reads in a product don't need it. Eventual consistency on every read is the worse mistake, though, because money and permissions can't be eventual, and good engineering elsewhere won't make up for getting those two wrong.

## 14. Incidents

![Failure triage: wrong data, no data, and slow data, each with its own mitigations](assets/caching-and-read-scaling/12-failure-triage.svg)

Work out which kind of failure you have first, because it decides who you wake up. Wrong data is a correctness incident, no data is an availability incident, and slow data is a latency incident. A fix for one kind doesn't help with the others.

### Database CPU hits 100 % while the hit rate looks normal

Signal: origin QPS spikes by orders of magnitude for a few seconds; overall hit rate barely moves, because one key out of millions expired.

<details><summary>Cause and fix</summary>
A hot key expired and the herd arrived, as in section 8. The overall hit rate hides it: one key at 50,000 QPS missing for 200 ms barely registers against 200,000 QPS of hits. Add singleflight plus a fleet rebuild lock and a soft TTL for that key class, and alert on origin QPS directly instead of on hit rate. Track hit rate per key class so a single class can't hide inside the total.
</details>

### Origin QPS spikes in a regular sawtooth

Signal: evenly spaced miss spikes at an interval exactly equal to a configured TTL.

<details><summary>Cause and fix</summary>
Many keys were written together and now expire together, as in section 8. Add jitter to every TTL in the cache wrapper. If the sawtooth survives jitter, something is rewriting the keys together, such as a warming job on a cron, so jitter the writes too.
</details>

### A user says their edit did not save

Signal: reproduces right after a write and resolves within the replica lag or the TTL.

<details><summary>Cause and fix</summary>
Either the read went to a lagging replica (section 2), or the cache was filled from that replica after the write, which keeps the stale value for the full TTL. Route post-write reads to the primary or use a log-position check, and never fill the cache from a replica for a key that was just written.
</details>

### One Redis shard is at 100 % CPU and the others are idle

Signal: per-shard CPU is wildly skewed; the top key is a large fraction of total QPS.

<details><summary>Cause and fix</summary>
A hot key. More shards won't help, because hashing sends that key to one shard (section 9). Put a one-second local cache in front of it, replicate the key across N suffixed copies, or move the reads to the edge if the response is public.
</details>

### Every endpoint slows down while the cache is up and healthy

Signal: cache p99 climbs to tens or hundreds of milliseconds; cache error rate stays near zero.

<details><summary>Cause and fix</summary>
A slow cache is worse than a missing one, because every request waits for it and then still does the origin read. Set a hard client timeout of about 5 ms and treat a timeout as a miss, and add a circuit breaker that stops consulting the cache when timeouts pass a threshold. Alert on cache p99, not only on cache errors.
</details>

### Hit rate falls off a cliff right after a deploy

Signal: hit rate drops to near zero at the deploy timestamp and recovers over minutes.

<details><summary>Cause and fix</summary>
This is expected if the deploy bumped a key version (section 3). That's the right way to ship a struct change, and it makes every old entry unreachable at once. The problem is refilling with no throttle. Roll the deploy out gradually, pre-warm the top-N keys, and confirm the origin can take the miss rate before you ship. If no version changed, the cache was flushed or restarted instead, and you're dealing with a cold-cache incident.
</details>

### A user sees another tenant's data

Signal: one report, unreproducible, with the wrong data belonging to a different customer.

<details><summary>Cause and fix</summary>
A key is missing its tenant segment, so two tenants collided on one key (section 5). Stop and treat it as a security incident. Add the tenant prefix, bump the key version so every existing entry is abandoned, and add a test that rejects any key-building function whose output lacks a tenant segment.
</details>

### A revoked user can still open the document

Signal: time between the revoke event and the first 403 matches the ACL cache TTL.

<details><summary>Cause and fix</summary>
The permission cache is doing what it was configured to do (section 12). Shorten the allow TTL to 10 to 60 seconds, publish revoke invalidations to every region, and route privileged actions around the cache. Track revoke-to-deletion time as its own metric.
</details>

### A deleted short URL still resolves for some users

Signal: it works for some clients and not others, and purging the CDN changes nothing for the affected ones.

<details><summary>Cause and fix</summary>
A 301 is cached in the browser, where no purge can reach it (section 11). Send an explicit `max-age` with every redirect you might later need to retract, or use 302 or 307.
</details>

### The feed shows yesterday's posts

Signal: projection consumer lag, in seconds, exceeds the view's freshness target.

<details><summary>Cause and fix</summary>
The projection is behind (section 10). Add consumer parallelism or repartition by `user_id`, and expose the view's watermark so the interface can say how old the data is instead of implying it's current. Alert on lag in seconds against the freshness target, not on lag in offsets.
</details>

### What to measure

| Metric | Why it matters | Typical alert |
|---|---|---|
| Hit rate, per key class | The total hides a regression in one class | A 10 % drop from baseline, per class |
| Origin QPS | The load that reaches the database | Any spike, regardless of hit rate |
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

- A cache doesn't make a slow query fast. The slow query comes back on the first miss, now with a cold cache in front of it, so fix the index first.
- Cache-aside with delete-on-write isn't strongly consistent. The stale-fill race in section 3 survives correct ordering, closing it takes a lease or a versioned set, and the TTL tail remains even then. Reads that must be strong go to the source of truth.
- Replicas on their own break read-your-writes. You need the routing or the position check from section 2.
- Adding cache shards won't fix one hot key, because the hash puts that key on a single shard however many there are.
- A materialized view always trails the source of truth by the projection lag, so it can't give read-after-write.
- Once a browser holds a cacheable response, nothing on the server side reaches it, CDN purge included.
- A cache isn't a system of record. Sessions are the usual exception: Redis with AOF or replication holds them, the lookup is by token, and a miss sends the user back to sign in instead of losing data.

When a layer fails, you're choosing between serving something that might be wrong and serving nothing. Make that choice per endpoint, ahead of time:

| Decision | Choice |
|---|---|
| Cache down, public read | Fail open to the origin, with a hard concurrency cap so you shed load instead of killing the database |
| Authorization service down, read-only action | Serve the cached decision until its TTL, then fail closed |
| Authorization service down, privileged action | Fail closed immediately |
| Config or flag service down | Keep the last known values; new processes fall back to compiled defaults |
| Payment status SoT down | Show "processing". Never synthesize a status |
| Counter service down | Show an approximate or suppressed value |

## 16. In an interview

Bring up caching after you've listed the read patterns and given each one a freshness tier. Opening with "I'd add Redis" sounds like a reflex. The same sentence, said after you've named the access pattern, its QPS and its freshness budget, is a design decision.

> "This read is a point lookup at 200K QPS and a few seconds of staleness is fine. The SoT is the users table. Cache-aside on `user:v3:{id}` with a 10-minute TTL, the write path commits then deletes the key, and singleflight plus a soft TTL protect it when it expires. If Redis is down I fall back to the primary with a concurrency cap."

![The 14-step read-scaling loop with exits at steps 5 and 6](assets/caching-and-read-scaling/13-read-scaling-loop.svg)

Work through the steps in this order. People tend to skip the exits at steps 5 and 6:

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

Three worked examples, each hinging on a different point:

**A URL shortener redirect at 100K+ QPS.** The read is a point lookup on a short code, and a deleted code has to stop working within minutes. The CDN takes most of the reads, with a surrogate key per code. Behind it, Redis holds `short:v1:{code}` with a one-hour TTL, and `neg:short:v1:{code}` at 30 seconds stops ID scanners from reaching the database. Two details matter. A viral code is a textbook hot key, so the redirect service keeps a one-second local cache. And the 301 needs an explicit `max-age`, or deleting a code never takes effect in browsers.

**A product detail page.** One page has three freshness tiers: name and images can be minutes old, price seconds, and stock close to real time. Cache them as three separate keys with three TTLs (`product:meta:v3:{id}` at an hour, `product:price:v2:{id}:{region}` at 30 seconds, `product:stock:v2:{id}:{region}` at 5 seconds) and combine them at render. A single cache entry for the whole page would need the shortest TTL of its parts, so you'd re-fetch the title every five seconds to keep the stock count accurate.

**Payment status.** Don't cache it, and say so. Terminal states (succeeded, failed) never change and can be cached briefly. Never cache `pending`, because showing a cached `pending` after the payment succeeded is exactly the failure users escalate. If clients poll hard, rate-limit on the server and push them toward webhooks.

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

## 17. Quick reference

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
- [Redis Internals](../04-storage/05-redis-internals.md) and [Redis as a Distributed System](../04-storage/06-redis-as-a-distributed-system.md): data structures, eviction policies, cluster slots, replica reads.
- [Replication](../05-scaling-data/01-replication.md): replica lag, read-your-writes, monotonic reads, failover.
- [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md): why one hot key stays on one shard.
- [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md): why a lock lease alone does not stop a slow holder.
- [Messaging and Streams](../08-async/01-messaging-and-streams.md) and [Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md): the pipelines behind projections and invalidation buses.
- [Bloom Filters](../09-specialized-structures/01-bloom-filters.md): a filter in front of the negative cache.
- [Read-Heavy Feeds](../10-problems/02-read-heavy-feeds.md): the timeline design in full.
