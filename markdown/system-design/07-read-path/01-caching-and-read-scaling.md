# Caching and Read Scaling

Say your profile endpoint, `GET /users/{id}`, takes 200,000 reads a second. Each response is about 2 KB, so that's 400 MB/s, roughly 3.2 Gbit/s, and every read is a primary-key lookup on the primary database. There's nothing left to tune in the query. The database answers the same small set of questions a few hundred thousand times a second and does the full work every time.

So you put Redis in front of it, and the database now sees only the misses.

<details><summary>Predict: the cache's hit rate drops from 99 % to 95 %. How many more reads reach the database?</summary>
Five times as many. At 99 % the database gets 1 % of 200,000/s, which is 2,000/s. At 95 % it gets 10,000/s, and at 90 % it gets 20,000/s. On a hit-rate graph the drop from 99 to 95 looks small.
</details>

> [!IMPORTANT]
> Once the cache ships, you size the database for miss traffic. A few points of hit rate can then overload it while the hit-rate graph still looks fine.

The cache is also a second copy of the data, and a copy can be wrong in ways the database can't. It can return the value from before the last write, or another tenant's value if the key left out the tenant. Every layer between the client and the database can hold such a copy:

![Layered read path from the client to the source of truth, with typical latency per layer](assets/caching-and-read-scaling/01-layered-read-path.svg)

The store that accepts the write is the **source of truth** (SoT). It's correct by definition, since "correct" means "agrees with the SoT". Every other box is a **derived copy**: a replica, a cache, a materialized view, a search index, a CDN object, or a copy on the user's device. Any derived copy can be stale, evicted, or missing.

For each layer you add, answer six questions. Here are the answers for the Redis cache in front of `GET /users/{id}`:

| Question | Redis cache for `GET /users/{id}` |
|---|---|
| What does it store? | The serialized `User`, about 2 KB |
| Under which key? | `user:v3:{id}` |
| Who writes it? | The reader, after a miss |
| Who invalidates it? | The writer, after the commit |
| What happens on a miss? | Read the primary, then fill the key |
| What happens when the layer is down? | Read the primary, with a concurrency cap |

## 1. How fresh each read must be

Give each read a freshness tier before you pick a layer. The tier rules layers out: a read that must be strong can't come from any derived copy.

| Tier | Guarantee | Who can serve it | Example |
|---|---|---|---|
| Strong read-after-write | Once the write returns, every reader sees it | Only the SoT | Payment status, account balance |
| Read-your-writes | The writer sees their own write at once; other readers may lag | The primary, or a replica that has replayed past the write (section 3) | "Did my profile edit save?" |
| Bounded staleness | Readers lag by at most a stated limit | A cache or view whose bound you engineer | A feed 5 s old is fine; 5 min old is a bug |
| Eventual | Readers converge, with no stated limit | Any derived copy | Follower counts, trending lists |
| Approximate | An estimate by design | Counters and sketches | "2.1M views" |

Most caching sits in the bounded tier, and the bound is whatever your TTL and your invalidation add up to.

> [!CAUTION]
> Strong consistency on every read costs too much, and most reads don't need it. Eventual consistency on every read is the worse mistake, because money and permissions can't be eventual.

## 2. Indexes and query plans

Before you add a copy, make sure the query itself isn't the problem.

An **index** is a separate structure over one or more columns. It turns a scan into a lookup whose cost grows with the logarithm of the table size. The database updates it in the same transaction as the row, so it can't go stale. A **covering index** also includes every column the query selects, so the database answers from the index pages and never reads the row. Each extra column costs more work on every write.

<details><summary>Predict: 200,000 clients a second read the same forty rows, each by primary key. Does another index help?</summary>
No. The index already makes each lookup cheap. The cost is the number of lookups, and only running fewer queries (a cache) or running them on more machines (replicas) reduces that.
</details>

| | Index | Cache |
|---|---|---|
| Fixes | One expensive query, such as a scan over ten million rows | One cheap query run 200,000 times a second |
| Kept current by | The database, in the same transaction as the row | Your code, plus a TTL |
| Can be stale | No | Yes |
| After a restart | Still there | Empty, so the first misses run the query again |

> [!CAUTION]
> Read the query plan before you add a cache. A cache in front of a slow query hides it until the first miss storm, and then you have the slow query and a cold cache at the same time.

Once the plan is as good as it gets and the primary is still out of CPU, run the same query on more machines.

## 3. Read replicas and read-your-writes

A **read replica** is an asynchronous copy of the primary that serves reads and doesn't accept writes from clients. The primary streams its changes to each replica, and the replica applies them in order. [Replication](../05-scaling-data/01-replication.md) covers how that stream works.

Replicas fit when the queries need the SQL engine: joins, range scans, ad hoc filters, any workload where you can't list the queries ahead of time. Four replicas handle about four times the reads, even for one very popular row, because every replica has every row. A cache cluster can't spread one key that way (section 10).

| Limit | Why |
|---|---|
| Lag | A millisecond behind normally; thirty seconds under load or behind a long transaction |
| Cost | Each replica stores the whole data set, even when only one table is hot |
| Write-hot rows | Lock contention stays on the primary |
| Latency floor | A network hop plus parse, plan and execute: 5 to 50 ms |

The lag causes a bug you'll probably hit in the first week. A user changes their display name and the write commits on the primary. Your handler redirects them to their profile, that `GET` lands on a replica forty milliseconds behind, and they see the old name. They refresh, hit another replica, and see the old name again. This is a **read-your-writes** violation, and plain replica routing produces it by default.

| Fix | How | Correct while | Cost |
|---|---|---|---|
| Primary after a write | Send the read that follows a write to the primary | That one request only | Primary CPU |
| Sticky session | Pin the user to the primary for N seconds after any write | Lag stays under N seconds | Complicates load balancing and connection pooling |
| Lag-aware routing | Skip replicas whose reported lag is over a threshold | Lag stays under the threshold, and the reported lag itself arrives late | The threshold is a guess |
| Log-position check | The write returns its log position, which you keep in the session; a replica serves that user only after replaying past it | Always | Needs database support, such as `pg_last_wal_replay_lsn()` in PostgreSQL or `WAIT_FOR_EXECUTED_GTID_SET` in MySQL |

Failover adds two more problems. The new primary is whichever replica got promoted, and the other replicas may be ahead of it or behind it, so reads can briefly go backwards in time. And an application that cached the old primary's address keeps writing to it until DNS or service discovery catches up.

| Situation | Better choice |
|---|---|
| Many different ad hoc or analytical queries | Replica |
| One query shape at 100K QPS | Cache |
| A known set of small, very hot entities | Cache |
| Joins across several tables | Replica |
| Sub-millisecond latency target | Cache, or a local in-process cache |
| Read-after-write is non-negotiable | The primary, and neither of the other two |

A replica still runs SQL for every read. To get below about five milliseconds, you store the answer itself, keyed by what was asked.

## 4. Cache-aside

**Cache-aside**, also called lazy loading, is where you start unless you have a reason not to. The application checks the cache first. On a miss it reads the database and writes the result into the cache. The cache sits beside the read path and knows nothing about the database.

The usual first use is an **object cache**: a key-value map from an entity's ID to its serialized value, so `user:v3:123` holds the bytes for user 123.

![Cache-aside read and write paths](assets/caching-and-read-scaling/02-cache-aside.svg)

The figure's cache steps are three Redis commands. The fourth checks a key by hand:

| Command | Does | Reply |
|---|---|---|
| `GET user:v3:123` | Reads the cached bytes | The value, or nil on a miss |
| `SET user:v3:123 <bytes> EX 600` | Stores the value with a 10-minute TTL | `OK` |
| `DEL user:v3:123` | Drops the key after a write | `1`, or `0` if it was already gone |
| `TTL user:v3:123` | Shows the seconds left | `-2` if the key is missing, `-1` if it has no TTL |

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

> [!IMPORTANT]
> On a write, commit to the database first, then delete the key. Delete it; don't set the new value.

<details><summary>Predict: why delete the key instead of setting the new value?</summary>
A set stores whatever the writer has in hand. When two writers race, their sets can land in either order and leave the older value in the cache until the TTL. Two deletes can also land in either order, but the key ends up empty either way, and the next reader loads the current row.
</details>

<details><summary>Predict: what goes wrong if you delete the key first and then commit?</summary>
Between your delete and your commit, a reader misses, reads the old row (still the committed one), and puts it back in the cache. Then your write commits, nothing deletes the key again, and the old value stays for the full TTL.
</details>

> [!WARNING]
> Bump the version in the key, `user:v3` to `user:v4`, whenever the cached struct changes. Most decoders read old bytes without an error: they fill the fields they recognize and leave a new field at its zero value, so users get `plan = ""` until the TTL runs out. With a new version the new code can't read an old value at all. You get one wave of misses after the deploy, which you can plan for and throttle.

The serialization format matters at 200,000 reads a second. JSON is easy to read in `redis-cli` and expensive to parse. `msgpack` keeps the field names, so a text-heavy value barely shrinks, while Protobuf drops them and comes out smaller. Measure with your own payloads before you switch.

### The stale-fill race

Getting the order right still leaves a smaller race, and no ordering removes it:

![The stale-fill race in cache-aside: a slow reader writes an old value after the writer deletes the key](assets/caching-and-read-scaling/03-stale-fill-race.svg)

R has to read before W commits and write after W deletes, so the window is small. It widens when reads slow down, which happens under load. Once R's write lands, nothing in cache-aside removes it before the TTL.

| Fix | How it works | Closes the race? |
|---|---|---|
| Lease | On a miss the cache gives the reader a token. A delete invalidates outstanding tokens, and the cache rejects a set that carries a dead token, so R's late write is dropped. Facebook's memcache works this way ([Nishtala et al., NSDI 2013](https://www.usenix.org/conference/nsdi13/technical-sessions/presentation/nishtala)) | Yes |
| Versioned set | Store the row version with the value, and set through a Lua script that overwrites only a lower version, so R's v1 loses to W's v2 in either order | Yes |
| Delayed second delete | Delete the key again after a delay longer than a typical read | No: a read slower than the delay still gets through |
| Short TTL | Limits how long a stale value survives | No, but keep one with any fix |

A lease keeps the ordering information in the cache, and a versioned set keeps it in your data.

> [!WARNING]
> Don't fill the cache from a lagging replica right after a write. The replica returns the row from before the write, the cache stores it, and no writer is left to delete it, so it stays stale for the full TTL. For keys that were just written, fill from the primary or use a versioned set.

## 5. Cache patterns

Cache-aside is one of several named patterns. Each one answers two questions. On a read miss, does your application load the database, or does the cache? On a write, does the value go through the cache, around it, or only into it, to reach the database later? The suffix in each name gives the answer.

![Cache strategies: who loads the database on a miss, and where a write goes](assets/caching-and-read-scaling/04-cache-patterns.svg)

<details><summary>Predict: Redis goes down. What happens to reads and writes under cache-aside, and under write-through?</summary>
Under cache-aside, reads miss and go to the database, so they get slower, and writes still commit. A <code>DEL</code> that failed during the outage leaves a stale key until its TTL if Redis kept its data. Under write-through, every write waits on the cache, so writes stop.
</details>

Write-through puts the cache on every write, so each write waits on two systems in a row. In return, reads see a write almost at once. That's worth it when writes are rare and reads must see them right away.

> [!CAUTION]
> Write-behind acknowledges a write before it's durable. The cache says yes, a flusher writes the database later, and a crash in between loses a write the client saw succeed. Use it for data you can rebuild, such as view counts, or put a durable queue between the cache and the database.

Stale-while-revalidate returns the old value at once and refreshes it in the background, so your p99 stops following database latency. For user-facing reads it's usually the right default. Section 9 builds it from a soft TTL.

| Pattern | Read path | Write path | Stale window | Use when |
|---|---|---|---|---|
| Cache-aside | App reads cache; miss goes to DB and fills | App writes DB, then deletes the key | The stale-fill race, plus the TTL tail | Almost always; the default |
| Read-through | App reads cache; the cache loads on a miss | Same as cache-aside | Same as cache-aside | You have a cache library or service with loader functions |
| Write-through | Same as read-through | App writes cache; cache writes DB synchronously | Near zero after a write | Read-heavy, rare writes, fresh-after-write reads |
| Write-around | Cache fills only on a read | App writes DB only | Until the next miss or TTL | Write-heavy data rarely read soon after a write |
| Write-behind | App reads cache | App writes cache; a flusher writes DB later | The DB trails the cache | Counters and low-value writes, ideally behind a durable queue |
| Refresh-ahead | Cache returns; a refresher reloads hot keys early | Same as the base pattern | Small | Hot keys with a predictable read rate |
| Stale-while-revalidate | Return stale at once; refresh in the background | Same as the base pattern | The grace window | Latency matters more than seconds of freshness |

## 6. Cache keys

The key is the only thing that keeps two different values apart, so it has to include everything the value depends on.

> [!IMPORTANT]
> Build keys as `entity:vN:{tenant}:{variant}:{id}`. If the response changes with something, the key has to change with it.

| Part | Example | Without it |
|---|---|---|
| Namespace | `user:`, `doc:`, `acl:` | You can't invalidate a class of keys, or tell what a key is in a memory dump |
| Schema version | `user:v3:` | Old bytes decode silently into the new struct (section 4) |
| Tenant or region | `tenant:acme:` | Two tenants share a key, and one sees the other's data |
| Every variant | Locale, device class, experiment arm, currency | One user gets another user's variant |
| No plaintext personal data | An ID or a hash, not an email address | The address shows up in logs, slow-query output and dashboards |
| Stable serialization | Parameters sorted before hashing | One logical query produces many keys |

| Cache | Key shape |
|---|---|
| Object | `user:v3:{user_id}`, `tenant:{tenant_id}:doc:v5:{doc_id}` |
| Paginated list | `feed:v2:user:{user_id}:page:{cursor}` |
| Query result | `search:v7:{sha1(query_norm + filters_norm + sort_norm)}` |
| Absence | `neg:user:{user_id}` |
| Permission decision | `acl:v4:{tenant_id}:{subject}:{relation}:{object}` |
| Feature flag | `flag:v9:{flag_name}:{user_segment_hash}` |
| Regional variant | `product:v2:region=us-east:locale=en-US:device=mobile:{product_id}` |
| Generation | `user:v3:gen:{generation_id}:{user_id}`; bump the generation to drop a whole class |

| Anti-pattern | Why it fails |
|---|---|
| `user_123`, no namespace | No way to invalidate a class; collides after a rename |
| `q={raw user query string}` | Whitespace, parameter order and escaping produce different keys for one query |
| A timestamp in the key | Cardinality explodes and the hit rate goes to near zero |
| One key holding everything about a user | The value grows without bound and a one-field update rewrites all of it |
| No tenant prefix | Cross-tenant data leak at the first key collision |

Write a test for the last row. A unit test that checks every key-building function emits a tenant segment catches in CI what a customer would otherwise report.

## 7. Lists, query results, and absence

So far every read has been a point lookup by ID. `listOrdersByUser`, `search?q=`, `homeFeed(user, cursor)` and `viewCount(video)` each break the object cache in a different way. Pick a cache shape from four things: the shape of the read (point, range, ranked, text search or aggregate), how often each distinct key is read again, how much of the value one change rewrites, and the risk and size of the value.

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

A list cache serves calls like `getCommentsForPost(post_id)`. If you serialize the whole list under one key, every insert rewrites all of it. Store the IDs in a structure where one element changes cheaply, and keep the bodies in the object cache:

![Caching a list of comments: one blob rewritten on every insert, compared with a sorted set of IDs and bodies in the object cache](assets/caching-and-read-scaling/05-list-cache.svg)

A new comment `c_919` on post 42, and two page reads:

| Command | Does | Reply |
|---|---|---|
| `SET comment:v1:c_919 <body>` | Stores the body once | `OK` |
| `ZADD post:42:comments:ids 1700000007310 c_919` | Adds one ID, scored by time, in O(log n) | `1`, the number of new members |
| `ZREMRANGEBYRANK post:42:comments:ids 0 -1001` | Keeps only the newest 1,000 | The number removed |
| `ZRANGE post:42:comments:ids +inf -inf BYSCORE REV LIMIT 0 20` | Reads the first page, newest first | Up to 20 IDs |
| `ZRANGE post:42:comments:ids <cursor> -inf BYSCORE REV LIMIT 0 20` | Reads the next page, from the last score returned downward | Up to 20 IDs, including any already returned at that score |
| `MGET comment:v1:c_919 comment:v1:c_918 …` | Fetches the page's bodies in one round trip | The values, with nil for any evicted body |

> [!WARNING]
> Page with an inclusive cursor and drop the IDs you already returned at that score. An exclusive cursor, `(1700000001044`, skips every comment that shares the last score on the previous page. In the figure, `c_917` and `c_916` share a score, and an exclusive cursor after `c_917` would never return `c_916`.

`ZREVRANGE` and `ZREVRANGEBYSCORE` have been deprecated since Redis 6.2, though they still work. New code uses `ZRANGE` with `REV` and `BYSCORE` ([Redis `ZRANGE`](https://redis.io/docs/latest/commands/zrange/)). A sorted-set range read costs O(log n + k) for k returned elements.

| Structure | Order | Page by | Cost of one write | Use when |
|---|---|---|---|---|
| Redis LIST (`LPUSH`/`LRANGE`, `LTRIM` to cap) | Insertion | Index range | O(1) prepend | Append-only tail: chat, activity |
| Redis ZSET (`ZADD`/`ZRANGE ... BYSCORE REV`) | A score: time or rank | Cursor = last score | O(log n) | Timelines, deduplication, cursor pages |
| JSON array of IDs under one key | Any | In the client | O(n) rewrite | Small lists that rarely change |

Send deep pages to a database index scan, since nobody pages to comment 4,000 often enough to make caching it worthwhile. To invalidate a whole list, bump a generation key such as `post:42:comments:gen` instead of issuing thousands of deletes.

### The query-result cache

Here the key is a hash of the normalized query and its parameters. Store row IDs as the value and hydrate them from the object cache. Normalization decides the hit rate, because two requests that mean the same thing have to produce the same key.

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

Even with perfect normalization, the hit rate is `repeated queries / total queries`, and that ratio depends on your users, not your code. If `search?q=…&filters=…` is close to unique per user, the hit rate stays near zero. Cache only the popular queries: count query frequency with a counter or a [Count-Min sketch](../09-specialized-structures/06-count-min-sketch.md), cache the top-K for 30 to 60 seconds, and send the long tail to the search index or a replica.

> [!CAUTION]
> A query cache that stores every query can end up with a hit rate around 2 %. You then run a whole cache tier, with its own failure modes and on-call pages, to take 2 % of the load off the database.

### Caching absence

A **negative cache** stores the fact that a key doesn't exist. Without one, a request for a deleted user, an enumeration probe walking `/user/1`, `/user/2`, or a password reset for an unknown address is always a miss and always a database query, so a scanner gets every request through to your primary. The read path checks `neg:user:123` before it goes to the database, and a miss writes one of two keys:

| The database lookup | Command |
|---|---|
| Found the row | `SET user:v3:123 <bytes> EX 300` |
| Found nothing | `SET neg:user:123 1 EX 30` |

The negative TTL is how long a newly created object can stay invisible. Keep it to 10 to 60 seconds, or delete the negative key when the object is created.

> [!WARNING]
> A scanner asking for ten million absent IDs fills the cache with negative keys and evicts the hot entries. Cap the negative keyspace, scope it per client, or put a [Bloom filter](../09-specialized-structures/01-bloom-filters.md) in front of it. Also make a 403 look the same whether or not the resource exists, or the cache tells a scanner which IDs exist.

<details><summary>Check yourself: you cache <code>listOrdersByUser(user_id, page)</code> as a serialized JSON page with a 5-minute TTL. A user places an order and does not see it. What are the two separate problems?</summary>
First, invalidation: a new order has to invalidate that user's cached pages, and with one key per page you don't know how many pages exist, so a targeted delete is unreliable. Bump a generation key for the user instead, or cache page 1 only. Second, shape: with a serialized page, the new order rewrites the whole page, and the same order body is copied into every cached page it appears on. Store order IDs in a ZSET scored by creation time and hydrate the bodies from the object cache, so the insert is one <code>ZADD</code>.
</details>

## 8. Invalidation

When a value changes, something has to remove the old copy, and the old copy lives until it does. There are three families of methods:

| Family | How the old copy goes away | Stale for |
|---|---|---|
| Time | The entry expires after N seconds; the cache never hears about writes | Up to the whole TTL |
| Event | Something that knows about the write deletes the entry: the writer, or a consumer of a change stream | Until the event arrives; a lost event leaves it until the TTL |
| Identity | The key changes, so readers stop asking for the old value and it ages out of memory | No message to lose, but readers must learn the current version to build the key |

| Method | Family | Correctness risk | Read cost | Failure mode |
|---|---|---|---|---|
| TTL only | Time | Stale for up to the TTL | None | A hot key expires: stampede (section 9) |
| Delete on write | Event | The stale-fill race | None | A lost delete: stale until the TTL |
| Write-through update | Event | Stale if one of the two writes fails | None; writes slower | A cache outage stops writes |
| Event-driven (CDC or app events) | Event | Correct if delivery is reliable | None | Consumer lag becomes your stale window |
| Versioned key | Identity | A reader holding an old version reads old data | Must learn the version | Old entries occupy memory until eviction |
| Generational key | Identity | None for the class | One extra read per access | A bump causes a mass miss |
| Tag-based purge | Event | Only as good as tag coverage | None | A missing tag: silent staleness |
| CDN purge | Event | Propagation takes seconds to minutes | None | A failed purge: the world serves old content |

> [!IMPORTANT]
> Start with cache-aside, delete on write, and a TTL as the backstop. The delete keeps values fresh, and the TTL limits how long a failed delete leaves a value stale.

Move to an event bus once many caches in many regions need the same invalidation, so the writer doesn't need to know who caches what. For a schema change, bump the key version instead of flushing the cache. For a shared list with many writers, bump a generation, because you can't reliably list every key.

| Mistake | What happens | Fix |
|---|---|---|
| Lost delete | The commit succeeded and the `DEL` failed, so the value stays stale for the full TTL | Retry, since deletes are idempotent. For data that matters, publish the invalidation on a bus with at-least-once delivery, because an in-process retry dies with the pod |
| Mass invalidation | A deploy bumps a version or a script deletes a million keys, and a million misses reach the origin within a second | Stagger it, or bump a generation and let the old entries expire on their own TTLs |

Every method here keeps a TTL as the backstop. For an ordinary key, expiry costs nothing. For a key that a hundred thousand clients want, expiry sends all of them to the database at once.

## 9. Cache stampedes

A **cache stampede**, or thundering herd, happens when one hot key expires or is deleted and every concurrent reader misses at once. Each reader goes to the origin and rebuilds the same value. The number of readers that pile up is the read rate times the refill time.

<details><summary>Predict: <code>product:v2:p_42</code> takes 50,000 reads a second and its refill takes 20 ms. How many queries reach the database when it expires?</summary>
About 1,000: 50,000/s × 0.02 s. Those queries slow the database, and if a refill now takes 200 ms, the herd becomes 50,000/s × 0.2 s = 10,000.
</details>

![Origin queries for one hot key with no protection, with per-process singleflight, and with a fleet-wide lock and soft TTL](assets/caching-and-read-scaling/06-stampede.svg)

A slower database means a longer refill, which means a bigger herd, which slows the database further. And you sized this database for the miss traffic of a working cache, so it has no spare capacity for this. The figure's three panels are the three fixes below, in the order you'd add them.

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

> [!WARNING]
> Don't run the shared loader on the first caller's context. If that client disconnects, its cancellation reaches the loader, and every request waiting on it fails too. `context.WithoutCancel` plus a timeout gives the loader a lifetime of its own.

Singleflight coalesces only within one process, so 200 application servers send 200 queries instead of 1,000.

### One rebuilder for the whole fleet

To get down to one query, take a lock that every process can see:

| Command | Does | Reply |
|---|---|---|
| `SET lock:product:v2:p_42 <token> NX PX 5000` | Takes the lock if no one holds it, with a 5-second lease | `OK`, or nil if it's taken |
| `EVAL "if redis.call('GET', KEYS[1]) == ARGV[1] then return redis.call('DEL', KEYS[1]) end return 0" 1 lock:product:v2:p_42 <token>` | Releases the lock only if your token still holds it | `1` if released, `0` if not |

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

The lease means a holder that crashes mid-rebuild doesn't block rebuilds of that key forever. The release compares the token because a holder whose lease already expired mustn't delete the lock the next holder has since taken. A holder paused by GC can't tell that its lease ran out, which is the fencing problem in [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md). For a cache rebuild, two rebuilders at once only waste a query, so the lease is enough. It wouldn't be enough for a write.

### Soft TTL

The lock stops the herd, but the reader that holds it still waits for the whole rebuild. A **soft TTL** removes that wait. You store a logical deadline inside the value, shorter than the key's real TTL in Redis. Past the soft deadline the value is still returned at once, and the read also starts a refresh.

![Soft TTL and hard TTL: fresh, stale with background refresh, and expired](assets/caching-and-read-scaling/07-soft-hard-ttl.svg)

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

> [!WARNING]
> A soft TTL without the lock inside `refreshAsync` makes the stampede worse. Every reader past the soft deadline starts its own refresh, and you've swapped a herd of blocked readers for a herd of background goroutines.

### Probabilistic early refresh

**XFetch** refreshes before expiry, so there's no herd to wait for. Each reader decides on its own to refresh early, with a probability that rises as expiry gets closer. Store `delta`, how long the last rebuild took, and the absolute `expiry`, then refresh when `now − delta·β·ln(rand) ≥ expiry` ([Vattani, Chierichetti and Lowenstein, VLDB 2015](https://www.vldb.org/pvldb/vol8/p886-vattani.pdf)).

```go
func shouldRefresh(delta time.Duration, expiry time.Time, beta float64) bool {
	// -ln(rand) is a random positive number. The gap does not depend on now;
	// the time left until expiry gets smaller, so the chance that gap > time left rises.
	gap := time.Duration(float64(delta) * beta * -math.Log(rand.Float64()))
	return time.Now().Add(gap).After(expiry)
}
```

A key that's slow to rebuild gets refreshed earlier, and that's the key where a rebuild at expiry costs most. Start with `β ≈ 1`; raising it refreshes earlier and adds origin load. XFetch needs no lock, but it only makes concurrent rebuilds unlikely.

### TTL jitter

Keys written at the same moment with the same TTL expire at the same moment. That happens whenever you write many keys at once: a deploy that warms a million entries, a bulk import, the recovery after an outage.

![TTL jitter: keys written together expire at one instant without jitter, and across a window with jitter](assets/caching-and-read-scaling/08-ttl-jitter.svg)

```go
func ttlJitter(base time.Duration) time.Duration {
	// ±10 % jitter: keys written together expire across a window of 20 % of the TTL.
	return base + time.Duration(rand.Int63n(int64(base/5))) - base/10
}
```

With ±10 % jitter, a 300-second TTL expires between 270 and 330 seconds, so a million misses spread over a minute. Put the jitter in your cache wrapper so that no call site can forget it.

<details><summary>Check yourself: you add singleflight and the origin still sees a spike every five minutes, matching your TTL. What is missing?</summary>
Jitter. Singleflight collapses concurrent misses on <em>one</em> key within <em>one</em> process. The five-minute spikes are many different keys expiring together because they were written together, and singleflight does nothing across keys. Add jitter to every TTL. If the spike persists, something is rewriting the keys together as well, such as a warmer or a batch job, so jitter the writes too.
</details>

## 10. Hot keys

The key from section 9 causes trouble even while it sits in the cache. A few keys get a large share of the reads: a celebrity's profile, a video that just went viral, a popular short URL, a global feature flag, the one product in a launch. You usually can't predict which key it will be.

<details><summary>Predict: one key takes 30 % of all reads, and its cache shard is at 100 % CPU. You double the number of shards. What happens to that shard?</summary>
Nothing changes. The cluster hashes each key to exactly one shard, so every read of that key still lands on one shard while the new shards sit idle. Read replicas don't have this problem, because every replica holds every row.
</details>

![Read traffic by key: a few hot keys and a long tail. One hot key stays on one cache shard.](assets/caching-and-read-scaling/09-hot-keys.svg)

| Fix | How | Cost | Use when |
|---|---|---|---|
| Edge cache | The CDN answers before the request reaches you | Works for public responses only | The response is public, which the hottest keys often are |
| Local cache, 1 s TTL | Each process keeps the key for one second | Up to 1 s stale; instances can disagree | The default: with 200 instances the shared cache sees at most 200 reads a second for the key |
| Key copies | Write `k#0` to `k#N-1`; the suffix changes the hash, and each reader picks a copy at random | Invalidation must reach all N copies | Long TTL, rare changes |
| Replica reads | Redis Cluster serves reads from replica shards after `READONLY` | Reads can lag the primary shard | Lag is acceptable |
| Split a hot list | Store the list in parts, so one update touches one part | Every read merges the parts | One very large list |
| Pre-warm | Load known-hot keys before a launch | You have to predict them | Planned launches |
| Own instance | Move the key to a dedicated instance or service | One more thing to operate | Nothing else is enough |

### The local in-process cache

A local cache is a bounded map on the application's heap, usually LRU (least recently used). A hash map gives O(1) lookup, and a doubly linked list keeps the keys in recency order, so a hit moves its node to the head and eviction pops the tail. In Go, `hashicorp/golang-lru` gives you this. On the JVM, Caffeine uses W-TinyLFU, which also weighs how often a key is read. Set a per-entry TTL as well as a size limit.

A hit takes microseconds, but N instances hold N copies that can disagree, and no invalidation reaches all of them at once. Keep a local cache for values that are the same on every instance, such as configuration, feature flags and JWT public keys, and for values where a second of disagreement doesn't matter. A one-second TTL caps the disagreement at a second and still removes almost all the load.

### Splitting a value by how often it changes

![A single blob with a counter is rewritten on every view; split metadata and counter by how often they change](assets/caching-and-read-scaling/10-hot-key-decomposition.svg)

Say you cache a video as one blob holding its title, thumbnail and view count. Every view changes the count and invalidates the blob, so at 100 views a second you rewrite a title that hasn't changed since upload 100 times a second. A value is rewritten as often as its fastest-changing field. Split it: the metadata goes in the object cache for hours, the counter goes in a store built for counting, and the read endpoint combines them. Counters rarely need exact consistency, so you can pick a looser model for the counter:

| Counter model | How | Cost |
|---|---|---|
| Sharded counter | Writers `INCR` one of N keys at random; readers sum them | N reads per lookup |
| Periodic merge | Increment in process memory and flush to the central store every few seconds | A crash loses the unflushed delta, which is fine for a view count |
| Approximate | [HyperLogLog](../09-specialized-structures/05-hyperloglog.md) for unique counts, [Count-Min sketch](../09-specialized-structures/06-count-min-sketch.md) for frequencies | Bounded error, in a small fixed amount of memory |
| Periodic materialization | A job rebuilds the top-K on a schedule | Readers see a snapshot |

## 11. Materialized views

Everything so far assumes you can go to the database on a miss. Sometimes you can't. The rebuild may be so expensive that a cold cache amounts to an outage, or the SoT may be unable to answer the query at all, because the data isn't stored in the shape the read needs.

A **materialized view** is a durable read model, computed ahead of time from the SoT and stored in the shape of the read.

| | Cache | Materialized view |
|---|---|---|
| Storage | Memory, evictable | Durable |
| On a miss | Read the origin | There's no origin behind it; the view is the read path |
| Rebuild | Refills on misses | Hours, from the log or a snapshot |
| Freshness | TTL plus invalidation lag | Projection lag |
| Comes with | A keyspace | A pipeline, idempotency rules and a schema-migration plan |

Common forms are a CQRS read model built from write-side events, a denormalized table fed by change data capture, a precomputed feed, a rollup table for dashboards, and a search index.

![Event-driven projections: writer, SoT, event bus, and durable read views](assets/caching-and-read-scaling/11-projection-pipeline.svg)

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

> [!IMPORTANT]
> Commit the offset after applying the batch, never before. If the process dies between a commit and the apply, those events are lost, and a durable view has no TTL and no origin to repair it. Applying first means a crash replays the batch, so the apply step must handle seeing an event twice.

Give every event a monotonic `version`, such as a log offset, an `updated_at`, or a per-aggregate sequence number, and apply a write only if its version is higher than the one stored on the row. A duplicate then does nothing, and an event that arrives late loses to the newer data. Here's a home timeline, where the read is "the newest N tweets for user U, paged by cursor":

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

| Detail | Why |
|---|---|
| `WHERE timeline.version < EXCLUDED.version` | Duplicates and older events do nothing, so you can replay the whole log over a live view |
| `PRIMARY KEY (user_id, tweet_id)` | `ON CONFLICT` needs a unique constraint on exactly those columns |
| A separate `timeline_by_time` index | PostgreSQL doesn't accept `DESC` inside a `PRIMARY KEY` |
| The cursor compares `(ts, tweet_id)` | Two tweets with the same timestamp don't cause a skipped row at the page boundary |

One tweet-created event becomes one row write per follower, and in return every read is a single indexed range scan.

### Where fanout stops working

![Home timeline: push for normal authors, pull for celebrities, merged at read](assets/caching-and-read-scaling/12-timeline-push-pull.svg)

An account with 100 million followers turns one tweet into 100 million inserts. That takes minutes and backs up the fanout queue, so every ordinary user's timeline goes stale behind it. High-follower authors are therefore left out of fanout. Their tweets are read from a per-author cache at read time and merged with the precomputed timeline. [Read-Heavy Feeds](../10-problems/02-read-heavy-feeds.md) works through the full design.

### Rebuilds and schema changes

You'll rebuild a view from nothing for a new view, after a projection bug, and on every schema change. If the log keeps full history, reset the consumer to offset 0 and replay; the idempotent apply makes this safe while the view serves reads. If it doesn't, take a consistent snapshot of the SoT, record the log offset it corresponds to, and replay forward from there. For a schema change, you build the new view beside the old one:

1. Start `timeline_v5` (new schema) as a second projection of the same event stream.
2. Backfill it while `timeline_v4` serves reads.
3. Wait until the v5 consumer lag is about 0.
4. Switch reads from v4 to v5 by changing the table name in configuration.
5. Keep v4 for a rollback window, then drop it.

The version in the table name does the same job as the version in the cache key in section 4: the cutover is one configuration change, and so is the rollback.

A projection usually fails by falling behind, so measure **consumer lag** in two units:

| Lag in | Computed as | Tells you |
|---|---|---|
| Offsets | Latest offset − committed offset | How much work is queued |
| Seconds | Now − event time of the last applied event | How old the data a user sees is |

Alert on lag in seconds against the view's freshness target, and expose a per-view watermark so the interface can show "data as of 14:32". When one partition can't keep up, repartition the consumer by `user_id`. [Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md) covers the other ways a projection fails.

Pick a view over a cache when the read path has to survive a cold cache, when the SoT can't answer the query shape at all, or when rebuilding from zero takes too long to count as recovery. You can still put a cache in front of the view.

## 12. CDN and client caches

Every cache so far still sends each read to your servers. A **CDN** answers from a point of presence near the user, and your origin never sees the request. The cache key is the URL plus the request headers the response names in `Vary`, and HTTP headers control everything else ([RFC 9111](https://www.rfc-editor.org/rfc/rfc9111)).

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

Give public responses that are the same for every user a long `max-age`, and serve content that changes at a versioned URL with `immutable`, so each change gets a new URL and nothing needs invalidating. Mark personalized responses `private`, or keep them off the edge. A shared cache won't reuse a response to a request carrying `Authorization` unless the response allows it with `public`, `s-maxage` or `must-revalidate` (RFC 9111, section 3.5). Leave that default in place. Never let a shared cache store a response carrying `Set-Cookie`.

> [!CAUTION]
> The costly CDN mistake is a personalized response sent with `Cache-Control: public`. The edge caches the first user's account page and serves it to everyone else who requests that URL. Send `private` or `no-store` on every response whose content depends on who asked, and test it, because your staging environment won't show you the problem.

| Purge | Takes effect | Use when |
|---|---|---|
| Publish a new versioned URL | At once; nothing to purge | Wherever you can |
| Purge one URL | Seconds | One object changed |
| Purge a surrogate key | Seconds | A related group changed, such as everything tagged `tenant-acme` |
| Soft purge | Seconds | You want `stale-if-error` to keep serving the old copy if the origin fails |

Purges are best-effort, so rely on versioned URLs where you can.

> [!WARNING]
> A 301 is cacheable by default, so a browser that receives one with no `Cache-Control` may cache it for months. A CDN purge doesn't reach that browser, and neither does a deploy. If a deleted short URL has to stop working within minutes, send an explicit `max-age` with the 301, or use a 302 or 307 instead.

The 301 is one case of a wider rule: you can't invalidate a client's cache. Whatever you let a client store, you've agreed to treat as correct for as long as you let the client keep it.

## 13. Permission caches

For authorization, a stale value can be a security hole, and the direction of the staleness changes the cost:

| Stale value | What happens | Cost | TTL |
|---|---|---|---|
| Stale allow: a cached "yes" outlives a revoke | Someone keeps access you removed | An incident you may have to report | Short, 10 to 60 s, and deleted on revoke |
| Stale deny: a cached "no" outlives a grant | Someone waits for access they're entitled to | A support ticket | Can be longer, to take load off the authorization service |

![Permission cache: the ACL cache sits between the app and the authorization service; an invalidation bus sends revokes to every region](assets/caching-and-read-scaling/13-permission-cache.svg)

The key is one decision, `(tenant, subject, relation, object)`, so a revoke can target exactly the decisions it invalidates:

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

| Rule | Why |
|---|---|
| Revokes go out on a bus to every region | A revoke that clears only the local region leaves access open everywhere else |
| A policy version in the key | Bumping it drops every decision at once when the rules change, as opposed to the data |
| Privileged actions skip the cache | One authorization call on a rare path removes the stale-allow risk where it would do the most damage |
| The tenant is always in the key | A cached allow that crosses tenants shows one customer's documents to another |

Most incidents here come from a one-hour TTL on decisions, from a local copy of the whole policy bundle with no push invalidation, or from a key with no tenant prefix.

## 14. Incidents

![Failure triage: wrong data, no data, and slow data, each with its own mitigations](assets/caching-and-read-scaling/14-failure-triage.svg)

Wrong data is a correctness incident, no data is an availability incident, and slow data is a latency incident. Work out which one you have first, because it decides who you wake up, and a fix for one kind doesn't help the others.

### Database CPU hits 100 % while the hit rate looks normal

Signal: origin QPS spikes by orders of magnitude for a few seconds; overall hit rate barely moves, because one key out of millions expired.

<details><summary>Cause and fix</summary>
A hot key expired and the herd arrived, as in section 9. The overall hit rate hides it: one key at 50,000 QPS missing for 200 ms barely registers against 200,000 QPS of hits. Add singleflight plus a fleet rebuild lock and a soft TTL for that key class, and alert on origin QPS directly instead of on hit rate. Track hit rate per key class so a single class can't hide inside the total.
</details>

### Origin QPS spikes in a regular sawtooth

Signal: evenly spaced miss spikes at an interval exactly equal to a configured TTL.

<details><summary>Cause and fix</summary>
Many keys were written together and now expire together, as in section 9. Add jitter to every TTL in the cache wrapper. If the sawtooth survives jitter, something is rewriting the keys together, such as a warming job on a cron, so jitter the writes too.
</details>

### A user says their edit did not save

Signal: reproduces right after a write and resolves within the replica lag or the TTL.

<details><summary>Cause and fix</summary>
Either the read went to a lagging replica (section 3), or the cache was filled from that replica after the write, which keeps the stale value for the full TTL. Route post-write reads to the primary or use a log-position check, and never fill the cache from a replica for a key that was just written.
</details>

### One Redis shard is at 100 % CPU and the others are idle

Signal: per-shard CPU is wildly skewed; the top key is a large fraction of total QPS.

<details><summary>Cause and fix</summary>
A hot key. More shards won't help, because hashing sends that key to one shard (section 10). Put a one-second local cache in front of it, replicate the key across N suffixed copies, or move the reads to the edge if the response is public.
</details>

### Every endpoint slows down while the cache is up and healthy

Signal: cache p99 climbs to tens or hundreds of milliseconds; cache error rate stays near zero.

<details><summary>Cause and fix</summary>
A slow cache is worse than a missing one, because every request waits for it and then still does the origin read. Set a hard client timeout of about 5 ms and treat a timeout as a miss, and add a circuit breaker that stops consulting the cache when timeouts pass a threshold. Alert on cache p99, not only on cache errors.
</details>

### Hit rate drops to near zero right after a deploy

Signal: hit rate drops at the deploy timestamp and recovers over minutes.

<details><summary>Cause and fix</summary>
This is expected if the deploy bumped a key version (section 4). That's the right way to ship a struct change, and it makes every old entry unreachable at once. The problem is refilling with no throttle. Roll the deploy out gradually, pre-warm the top-N keys, and confirm the origin can take the miss rate before you ship. If no version changed, the cache was flushed or restarted instead, and you're dealing with a cold-cache incident.
</details>

### A user sees another tenant's data

Signal: one report, unreproducible, with the wrong data belonging to a different customer.

<details><summary>Cause and fix</summary>
A key is missing its tenant segment, so two tenants collided on one key (section 6). Stop and treat it as a security incident. Add the tenant prefix, bump the key version so every existing entry is abandoned, and add a test that rejects any key-building function whose output lacks a tenant segment.
</details>

### A revoked user can still open the document

Signal: time between the revoke event and the first 403 matches the ACL cache TTL.

<details><summary>Cause and fix</summary>
The permission cache is doing what it was configured to do (section 13). Shorten the allow TTL to 10 to 60 seconds, publish revoke invalidations to every region, and route privileged actions around the cache. Track revoke-to-deletion time as its own metric.
</details>

### A deleted short URL still resolves for some users

Signal: it works for some clients and not others, and purging the CDN changes nothing for the affected ones.

<details><summary>Cause and fix</summary>
A 301 is cached in the browser, where no purge can reach it (section 12). Send an explicit <code>max-age</code> with every redirect you might later need to retract, or use 302 or 307.
</details>

### The feed shows yesterday's posts

Signal: projection consumer lag, in seconds, exceeds the view's freshness target.

<details><summary>Cause and fix</summary>
The projection is behind (section 11). Add consumer parallelism or repartition by <code>user_id</code>, and expose the view's watermark so the interface can say how old the data is instead of implying it's current. Alert on lag in seconds against the freshness target, not on lag in offsets.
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

### When a layer is down

When a layer fails, you're choosing between serving something that might be wrong and serving nothing. Make that choice per endpoint, ahead of time:

| Failure | Choice |
|---|---|
| Cache down, public read | Fail open to the origin, with a hard concurrency cap so you shed load instead of killing the database |
| Authorization service down, read-only action | Serve the cached decision until its TTL, then fail closed |
| Authorization service down, privileged action | Fail closed immediately |
| Config or flag service down | Keep the last known values; new processes fall back to compiled defaults |
| Payment status SoT down | Show "processing". Never synthesize a status |
| Counter service down | Show an approximate or suppressed value |

## 15. Interview use

Bring up caching after you've listed the read patterns and given each one a QPS and a freshness tier. Opening with "I'd add Redis" sounds like a reflex. The same sentence, said after you've named the access pattern, its QPS and its freshness budget, is a design decision.

> "This read is a point lookup at 200K QPS and a few seconds of staleness is fine. The SoT is the users table. Cache-aside on `user:v3:{id}` with a 10-minute TTL, the write path commits then deletes the key, and singleflight plus a soft TTL protect it when it expires. If Redis is down I fall back to the primary with a concurrency cap."

![Designing a read path in 14 steps, with exits at steps 5 and 6](assets/caching-and-read-scaling/15-read-path-steps.svg)

Steps 5 and 6 are the ones people skip. Step 3 decides most of the rest:

| Read | Tier | What it forces |
|---|---|---|
| Payment status after checkout | Strong | Read the SoT. Cache terminal states only (succeeded, failed), never `pending` |
| "Did my profile edit save" | Read-your-writes | Primary read after the write, or delete the key before the redirect |
| Home feed | Bounded, seconds | Precomputed timeline in a materialized view |
| Product price | Bounded, seconds | Short TTL plus a purge event on price change |
| Permission revoke | Near-strong | Short-TTL ACL cache, revoke events, SoT check on privileged actions |
| Feature flag change | Bounded, 10 to 60 s | Push or short poll into a local cache |
| Video view count | Approximate | Counter store, eventual merge, no per-increment invalidation |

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

### Worked examples

| Problem | It turns on | Design |
|---|---|---|
| URL shortener redirect at 100K+ QPS | A deleted code must stop working within minutes, and a viral code is a hot key | CDN with a surrogate key per code; `short:v1:{code}` in Redis for an hour; `neg:short:v1:{code}` for 30 s to stop ID scanners; a one-second local cache in the redirect service; an explicit `max-age` on the 301 |
| Product detail page | One page has three freshness tiers | Three keys combined at render: `product:meta:v3:{id}` for an hour, `product:price:v2:{id}:{region}` for 30 s, `product:stock:v2:{id}:{region}` for 5 s. One entry for the page would need the shortest TTL and refetch the title every 5 s |
| Payment status | It's in the strong tier | Don't cache it, and say so. Cache terminal states briefly, never `pending`. If clients poll hard, rate-limit on the server and push them toward webhooks |

### Design drills

Five minutes each. Design only the read path.

| Prompt | Model answer |
|---|---|
| `GET /users/{id}`, 200K QPS, 2 KB, user-initiated edits | Cache-aside `user:v3:{id}`, TTL 10 min, commit then delete, singleflight, primary for post-write reads, p99 under 5 ms |
| `GET /search?q=&filters=&sort=`, 30K QPS, long tail | Search index for everything; result cache for the top 1 % of queries only, keyed on a normalized hash, TTL 60 s; the tail bypasses the cache |
| One short code suddenly takes 100K QPS | CDN with a surrogate key, local cache TTL 1 s, `short:v1:{code}` behind it, singleflight, soft TTL, `stale-if-error` |
| `canRead(user, doc)`, 20K QPS | `acl:v4:{tenant}:{user}:read:{doc}`, TTL 30 s for allows, revoke events to all regions, privileged actions bypass |
| `GET /users/{id}/orders?cursor=`, fresh after checkout | Replica with lag-aware routing; cache page 1 only, TTL 30 s, deleted on order create; deep pages go to the index |
| Top 100 players, near real time during contests | Redis ZSET updated by score events, read with `ZRANGE ... REV`; one globally hot key, so serve it from the CDN and local caches; snapshot for cold start |

## 16. Recall drill

Write the answer before you open it.

<details><summary>1. Cache <code>user:v3:123</code> for 10 minutes, then drop it after a write.</summary>
<code>SET user:v3:123 &lt;bytes&gt; EX 600</code>, then commit the write to the database and <code>DEL user:v3:123</code>, retrying the delete if it fails.
</details>

<details><summary>2. How many queries does a hot key's expiry send to the database at 50,000 reads/s with a 20 ms refill?</summary>
<code>read rate × refill time</code> = 1,000. If the refill slows to 200 ms, 10,000.
</details>

<details><summary>3. Take a fleet-wide rebuild lock with a 5-second lease, and release it safely.</summary>
<code>SET lock:product:v2:p_42 &lt;token&gt; NX PX 5000</code>. Release with a Lua script that runs <code>DEL</code> only if <code>GET</code> still returns your token.
</details>

<details><summary>4. A 300-second TTL with ±10 % jitter expires when?</summary>
Between 270 and 330 seconds: <code>base + rand(0, base/5) − base/10</code>.
</details>

<details><summary>5. Read the newest 20 comments of post 42, then their bodies.</summary>
<code>ZRANGE post:42:comments:ids +inf -inf BYSCORE REV LIMIT 0 20</code>, then <code>MGET comment:v1:&lt;id&gt; …</code>. For the next page, pass the last score as the start and drop the IDs already returned at that score.
</details>

<details><summary>6. Keep only the newest 1,000 IDs in <code>post:42:comments:ids</code>.</summary>
<code>ZREMRANGEBYRANK post:42:comments:ids 0 -1001</code>
</details>

<details><summary>7. Write the general key shape.</summary>
<code>entity:vN:{tenant}:{variant}:{id}</code>
</details>

<details><summary>8. Which <code>Cache-Control</code> for a personalized account page, and for a versioned JavaScript bundle?</summary>
<code>private, max-age=60</code> or <code>no-store</code> for the account page. <code>public, max-age=31536000, immutable</code> for the bundle.
</details>

<details><summary>9. Which two <code>Cache-Control</code> directives let a CDN serve a stale copy during a refresh and during an origin failure?</summary>
<code>stale-while-revalidate=60</code> and <code>stale-if-error=86400</code>.
</details>

<details><summary>10. Fix read-your-writes in a way that doesn't depend on timing.</summary>
A log-position check: keep the write's log position in the session and read from a replica only after it has replayed past it, using <code>pg_last_wal_replay_lsn()</code> in PostgreSQL or <code>WAIT_FOR_EXECUTED_GTID_SET</code> in MySQL.
</details>

<details><summary>11. Write the XFetch refresh condition.</summary>
Refresh when <code>now − delta·β·ln(rand) ≥ expiry</code>, with <code>β ≈ 1</code> and <code>delta</code> the last rebuild time.
</details>

<details><summary>12. What TTL and invalidation does a cached permission allow get?</summary>
10 to 60 seconds, deleted in every region on revoke, and privileged actions skip the cache.
</details>

## 17. Settings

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

## 18. Related notes

- [Index Fundamentals](../03-data-modeling/07-index-fundamentals.md): the check that comes before any cache.
- [Access Patterns and Keys](../03-data-modeling/01-access-patterns-and-keys.md): key shapes and partition skew.
- [Redis Keys, Values, and Commands](../13-redis/01-keys-values-and-commands.md): the sorted-set, string and hash commands used here.
- [Redis Expiry and Eviction](../13-redis/04-expiry-and-eviction.md): how Redis expires keys and which keys it evicts when memory is full.
- [Redis Cluster](../13-redis/08-redis-cluster.md): hash slots, and why a cluster can't spread one hot key.
- [Redis in a System Design](../13-redis/09-redis-in-a-system-design.md): locks, fencing tokens and Redis's other roles in a design.
- [Replication](../05-scaling-data/01-replication.md): replica lag, read-your-writes, monotonic reads, failover.
- [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md): why one hot key stays on one shard.
- [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md): why a lock lease alone does not stop a slow holder.
- [Messaging and Streams](../08-async/01-messaging-and-streams.md) and [Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md): the pipelines behind projections and invalidation buses.
- [Bloom Filters](../09-specialized-structures/01-bloom-filters.md): a filter in front of the negative cache.
- [Read-Heavy Feeds](../10-problems/02-read-heavy-feeds.md): the timeline design in full.
