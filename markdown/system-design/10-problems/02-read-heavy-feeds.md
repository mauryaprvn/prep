# Social Media News Feed (X, Instagram, Facebook)

## Understanding the problem

A social media news feed combines recent posts from the accounts a person follows, removes anything that person is not allowed to see, and returns a page in a fraction of a second. Here, Maya opens Pixie, a photo-sharing app, at 10:45. She follows 300 accounts, including Nova (40 million followers), Ben (400 followers), and Priya (2,000 followers). At 10:35, Maya blocked Lee. When Ben reposts Lee's `p903` as `p914`, Pixie must drop `p914` and return Maya's first page (`p915`, `p912`, `p909`, and `p907`) cleanly while serving hundreds of thousands of page loads every second.

![Posts by Nova, Ben, and Priya are merged newest first and filtered against Maya's visibility rules. p914 is hidden because it reposts Lee, whom Maya blocked at 10:35. Her page shows p915, p912, p909, and p907.](assets/read-heavy-feeds/00-overview.svg)

The figure shows three of Maya's 300 followed accounts with a four-post page for clarity. Post names such as `p912` represent unique time-ordered identifiers. Even in this small slice, two competing pressures appear: a single post by Nova must reach 40 million followers without stalling ordinary authors, and every page load by Maya must check her current follows, blocks, mutes, and deletes before showing a post.

> [!NOTE]
> Bound the work of every page load regardless of how many accounts a viewer follows, bound the work of every publish regardless of how many followers its author has, and verify current visibility rules before returning any post.

---

## 1. Requirements and scope

### Functional requirements

- Publish a post with text and attached media, repost an existing post, or delete your own post.
- Read the Following feed, showing every visible post from followed accounts in reverse chronological order.
- Read the Home feed, blending posts from followed accounts with recommended posts from outside the follow list, ordered by relevance.
- Read one account's profile timeline subject to the same visibility rules.
- Follow, unfollow, block, and mute accounts. Private account owners approve or reject incoming follow requests.
- Scroll and refresh the Following feed without duplicate posts or skipped posts while new posts arrive.

### Non-functional requirements

| Requirement | Target or guarantee (assumptions marked) |
| --- | --- |
| Following and later Home pages | p99 under `300 ms` measured at the server entry point, excluding media downloads (assumed). |
| First Home page | p99 under `800 ms` measured at the server entry point because it includes ranking (assumed). |
| New-post freshness | Visible in followers' feeds within `5 seconds` of a confirmed publish at p99 (assumed). Authors see their own new post immediately in the app. |
| Own graph changes | A viewer's own follow, unfollow, block, or mute applies to their very next feed request. |
| Reciprocal block | Once a block request succeeds, neither person sees the other's posts or reposts on their next request. |
| Delete propagation | Once a delete succeeds, the post stops appearing in feeds within `5 seconds`, unless a geographic region is partitioned from the rest of the system (assumed). |
| Degraded behavior | If ranking or recommendations fail or time out, Home falls back to followed accounts' posts newest first. If a viewer's block list cannot be verified, the request fails rather than showing blocked content, and the app keeps displaying its last page. |
| Durability | Confirmed posts survive losing a server or availability zone; losing an entire geographic region may lose the last few seconds of posts (assumed). Confirmed follows, blocks, and mutes survive losing a geographic region, so saving one requires two regions to be available (assumed). |

### Out of scope

| Responsibility | Why it belongs elsewhere |
| --- | --- |
| Recommendation and ranking models | Model features, training pipelines, and scoring iterations change weekly and belong in a dedicated [Recommendation System](15-recommendation-system.md). Pixie calls those services with strict deadlines and enforces visibility independently. |
| Media transcoding and delivery | Large image and video bytes dominate bandwidth and follow different caching rules; [Object Storage](08-object-storage.md) and [Video Streaming](05-video-streaming.md) handle upload processing and CDN delivery. |
| Live feed push over open sockets | Users refresh or reopen the app to check for new posts, so Pixie avoids holding hundreds of millions of persistent connections. |
| Simultaneous global visibility | Followers can see a new post a few seconds apart without hurting the product, removing the need for cross-region read coordination. |
| Ads, comments, search, DMs, and push alerts | Each carries distinct consistency or indexing rules: [Inverted Index](../09-specialized-structures/03-inverted-index.md) covers search, [Realtime Messaging](03-realtime-messaging.md) covers conversations, and [Notification System](10-notification-system.md) covers push alerts. |

Use this design when every viewer gets a personalized combination of many authors' posts, a few accounts have millions of followers, and reads heavily outnumber posts. When every viewer sees the same page, start with [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md).

### Clarifying questions

Ask three or four product questions that materially change fan-out, retention, or consistency before sketching a design:

| Question | Assumed here | How the answer changes the design |
| --- | --- | --- |
| Is the feed reverse chronological, ranked, or both? | Both (Following and Home) | Ranking needs hundreds of candidates per new session; Following needs complete, gap-free pages. |
| Are follows one-way, and is there a cap per viewer? | One-way, capped at `5,000` followed accounts | Caps how many authors one page load must inspect. Mutual capped friendships would also cap how many followers one post can reach. |
| How far back must page loads stay fast? | `7 days` | Sets the hot freshness window that must meet the fast latency target versus older scrollback. |
| How quickly must blocks and deletes take effect? | Immediate on next request for blocks; within `5 seconds` for deletes | Determines whether visibility checks must run on every read rather than trusting pre-assembled feeds. |
| Who can see a post? | Public accounts, or approved followers of private accounts | Custom audience lists (such as close friends) add another per-viewer membership check on every candidate. |
| May a regional outage lose confirmed posts or blocks? | Last few seconds of posts yes; confirmed blocks no | Decides which mutations must wait for cross-region durability before acknowledging the client. |

---

## 2. Back-of-the-envelope sizing

Derive daily volumes, peak request rates, lookup ceilings, fan-out skew, and logical storage directly from the product targets before choosing databases, queues, or caching tiers.

Assume `300 million` daily active users (DAU), each loading `30` feed pages per day (`25` posts per page), and together creating `500 million` posts per day (including replies and reposts). Assume a `3×` peak-to-average multiplier, an average follow list of `300` accounts (like Maya), an average post payload of `1 KB` (text, IDs, and metadata, excluding media bytes), and roughly `3 KB` per active user for follows, blocks, and mutes (`300` IDs × `8 bytes` = `2.4 KB` plus blocks, mutes, and flags).

![Four scale ceilings derived from 300M DAU and 500M daily posts: 312K/s peak page loads vs 18K/s posts, 94M/s naive author lookups vs 10M/s skewed follower deliveries, 3.5B posts in the 7-day window and 183 TB/yr storage, and 7.8M/s post reads with a 900 GB active viewer graph.](assets/read-heavy-feeds/01-problem-sizing.svg)

Use `100,000 seconds/day` for the first-pass mental check and `86,400 seconds/day` for capacity arithmetic ([Back-of-the-Envelope Estimation](../00-estimation/01-back-of-the-envelope-estimation.md) · [Number Sense for Scale](../00-estimation/02-number-sense-for-scale.md)):

```text
Daily posts          500M posts / day
  Mental average     500M / 100,000 s                   = 5K/s    (15K/s at 3× peak)
  Exact average      500M / 86,400 s                    ≈ 5.8K/s
  Exact peak (3×)    5.79K × 3                          ≈ 17.4K/s (plan for 18K/s)

Daily page loads     300M DAU × 30 pages                = 9B pages / day
  Mental average     9B / 100,000 s                     = 90K/s   (270K/s at 3× peak)
  Exact average      9B / 86,400 s                      ≈ 104K/s
  Exact peak (3×)    104.2K × 3                         ≈ 312K/s

Naive read lookups   312K pages/s × 300 authors         ≈ 94M author lookups/s at peak
Post content reads   312K pages/s × 25 posts/page       = 7.8M post reads/s at peak

Logical storage (1 copy, excluding raw media):
  7-day hot window   500M/day × 7 days                  = 3.5B posts (3.5 TB full rows)
  Daily growth       500M × 1 KB                        = 500 GB/day
  Annual growth      500 GB × 365                       ≈ 183 TB/yr (~550 TB/yr at 3 copies)
  Active graph       300M DAU × 3 KB                    = 900 GB
```

### Why average follower counts understate delivery work

Multiplying `500M` daily posts by an average of `200` followers gives `100B` deliveries per day. That shortcut treats every account equally, even though each post requires one delivery per follower of its author and follower counts are heavily skewed. Group daily posts by author follower tier instead (treat these shares as illustrative inputs and measure your own traffic):

| Author's followers | Share of posts | Posts per day | Average followers | Deliveries per day |
| --- | ---: | ---: | ---: | ---: |
| Under 10K | 99.5% | 497.5M | 150 | 75B |
| 10K to 100K | 0.45% | 2.25M | 25K | 56B |
| 100K to 1M | 0.045% | 225K | 250K | 56B |
| Over 1M | 0.005% | 25K | 4M | 100B |
| Total | 100% | 500M | | 287B |

Dividing `287B` deliveries by `86,400` seconds gives `3.3M/s` on average and `10M/s` at `3×` peak, nearly three times the naive `100B/day` estimate. Authors with at least `100K` followers create `0.05%` of posts (`250K/day`) yet produce `54%` of all deliveries (`156B/day`), and a single post from Nova requires `40M` deliveries on its own.

Four design consequences follow directly from these ceilings:

**(1) Direct per-author queries fail at `94M` lookups/s:** Looking up 300 authors per page load against disk-backed indexes collapses long before `18K` posts/s does (Sections 3 and 5).

**(2) Unbounded per-follower delivery fails at `10M` writes/s:** Writing a copy of every post to every follower's feed lets one post by Nova block thousands of ordinary authors behind `40M` writes (Sections 5 and 9).

**(3) `3.5B` posts in 7 days is small enough to rethink read-time merging:** Full post rows consume `183 TB/yr`, yet the 7-day hot window holds `3.5B` post IDs, which affects where candidate merging can live (Section 5).

**(4) Loading `7.8M` posts/s and checking `900 GB` of graph state dominate read work:** Fetching post content, author profiles, and current blocks cleanly on every page makes reads far heavier than writes (Section 7).

---

## 3. Minimal baseline and core feed flow

Start with the smallest working design in a single region: five components with one relational database storing posts, accounts, follows, blocks, and mutes, and object storage holding uploaded media.

![Minimal five-component baseline: Client App uploads media to Object Storage via presigned URL, calls Post and Graph Service to save p912 into Core SQL DB, and calls Feed Service to run a LATERAL join over Maya's 300 followed accounts before returning p915, p912, p909, and p907.](assets/read-heavy-feeds/02-baseline.svg)

**(1) Publish and graph writes:** Ben's app uploads his photo directly to Object Storage using a [presigned URL](../02-identity-and-access/08-presigned-urls.md) so media bytes stay off application servers. Once media processing completes, Ben sends `POST /v1/posts` with the media ID to the Post and Graph Service, which assigns a time-ordered ID (`p912`) and writes the post to Core SQL DB. Follow, block, and mute actions go through the same service.

**(2) Feed request:** At 10:45, Maya's app sends `GET /v1/feed/following` (with her pagination cursor on subsequent pages) to the stateless Feed Service.

**(3) Database merge and visibility filter:** The Feed Service queries Core SQL DB for the newest posts from accounts Maya actively follows, removes blocked, muted, suspended, private, or deleted posts (including checking the original author on reposts such as `p914`), and takes the top 25 visible posts.

**(4) Page response:** The Feed Service returns Maya's page (`p915`, `p912`, `p909`, `p907` in our four-post illustration) along with an opaque cursor for the next page.

### Public API

| Endpoint | Contract |
| --- | --- |
| `POST /v1/posts` | Accepts an `Idempotency-Key`, text, processed media IDs, or a repost target `(orig_author_id, orig_post_id)`. Returns `(author_id, post_id)`. |
| `DELETE /v1/posts/{author_id}/{post_id}` | Returns `204 No Content` once the delete is durable and live views are cleared, or `202 Accepted` if the delete is durable and background cleanup is still retrying. |
| `GET /v1/feed/following` | Returns up to `25` visible posts newest first and a signed cursor. A page may be shorter than `25`. Refresh requests also send `known_top` (the newest ID the app holds) and receive `caught_up: true` once complete. |
| `GET /v1/feed/home` | Returns up to `25` ranked visible posts and a signed cursor for that Home session. |
| `GET /v1/users/{user_id}/posts` | Returns one account's profile posts after the same visibility checks. |
| `PUT` or `DELETE` on `/v1/following/{id}`, `/v1/blocks/{id}`, `/v1/mutes/{id}` | Idempotent mutations. Following a private account creates a pending request until approved. A block or unblock returns `200 OK` once applied for both accounts, or `202 Accepted` while background sync finishes. |
| `POST /v1/impressions` | Records batches of posts displayed on screen (for Home, includes the session ID returned with the page). |

The client generates `Idempotency-Key` before its first publish attempt. If the response drops on a mobile network, retrying with the same key returns the already created post rather than duplicating it; reusing a key with different content returns `409 Conflict` ([Idempotency Tokens](../06-consistency/04-idempotency-tokens.md)). Encode every 64-bit ID as a JSON string from day one, because JavaScript numbers lose integer precision above `2^53`.

### Baseline query and request trace

With primary keys `(user_id, account_id)` on `following` and `(author_id, post_id DESC)` on `posts`, one PostgreSQL query merges candidates for Maya's Following page:

```sql
SELECT p.*
FROM following f
CROSS JOIN LATERAL (
  SELECT * FROM posts
  WHERE author_id = f.account_id AND post_id < :cursor AND state = 'live'
  ORDER BY post_id DESC
  LIMIT 25
) p
WHERE f.user_id = :viewer AND f.state = 'active'
ORDER BY p.post_id DESC
LIMIT 25;
```

The query includes Maya's own account alongside the accounts she follows (in addition, when Maya publishes, her app displays the new post locally right away and keeps it pinned until a feed response includes it, or for up to one minute). Filtering blocks, mutes, private accounts, and repost original authors runs on the returned rows before building the response.

This five-component baseline is simple, strongly consistent, and handles modest traffic cleanly. At `312K` page loads/s, `18K` posts/s, `183 TB/yr`, `94M` author lookups/s, ML ranking for Home, and multi-region failover, concrete bottlenecks force it to evolve. Sections 4 through 8 build Pixie's primary read-time index design one bottleneck at a time, Section 9 develops the hybrid stored-timeline alternative in full, and Section 10 extends the primary design to sharded indexes, hot keys, and multi-region failover.

---

## 4. Deep dive: authoritative post store, sharding, and the event pipeline

### Why one database, random IDs, and dual writes fail

Three failures appear as soon as write volume, storage growth, and downstream read indexes enter the picture:

1. **One database cannot hold `183 TB/yr` or serve `18K` writes/s alongside reads:** Even after moving feed merges off the database, `500 GB/day` of new posts (`~550 TB/yr` at 3 copies) and `18K` peak writes/s exceed one relational primary.
2. **Auto-increment IDs serialize globally, while random UUIDs scatter author timelines:** A single global sequence bottlenecks writes across shards, whereas random UUIDs cannot sort an author's posts chronologically on disk or paginate by ID.
3. **Writing to the database and publishing to a message broker separately loses posts:** If the Post Service commits Ben's `p912` to the database and crashes before publishing the event, `p912` exists on Ben's profile yet never reaches any downstream feed view ([Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md)).

### Post IDs and commit ordering

Pixie assigns every post a 64-bit [Snowflake ID](../05-scaling-data/06-unique-id-generation.md): `41` bits for milliseconds since a custom epoch, `10` bits for the generator machine ID, and `12` bits for a per-millisecond sequence. Sorting descending by `post_id` orders posts newest first across shards without a central counter, apart from small clock differences across machines.

Because the Post Service mints `post_id` before starting the database transaction, a slow transaction can commit *after* a slightly newer ID has already committed and appeared in feeds. Section 6 handles that late-commit race during refreshes.

### Post database and key design

Pixie stores authoritative posts in sharded PostgreSQL or MySQL split into `256` logical shards partitioned by `author_id`. Each logical shard replicates synchronously across availability zones so confirmed posts survive losing a machine or zone.

Sharding by `author_id` instead of `post_id` gives two concrete wins. First, all of an author's state sits on one shard, so publishing `p912` commits three tables in one local ACID transaction with zero distributed coordination. Second, reading Ben's profile (`GET /v1/users/ben/posts`) becomes a single-shard primary-key range scan. Post URLs carry both IDs (`/v1/posts/{author_id}/{post_id}`) so direct post lookups route straight to the author's shard.

![Author-sharded post database on Shard 19 for Ben showing posts, post_idempotency, and post_outbox committed in one ACID transaction. CDC tails the commit log and publishes events plus 1-second heartbeats to Kafka partition 19.](assets/read-heavy-feeds/03-post-store-schema.svg)

**(1) Single-shard atomic commit (`Shard 19`):** One ACID transaction inserts the request receipt in `post_idempotency`, the post row in `posts`, and the change event in `post_outbox`. Because `posts` uses primary key `(author_id, post_id DESC)`, Ben's recent posts stay contiguous on disk.

**(2) Write-ahead log capture:** Change data capture (CDC) tails each shard's commit log (WAL or binlog) in strict commit order rather than polling the outbox table, ensuring a crash after commit never loses an event.

**(3) Partition-per-shard publishing:** CDC publishes each logical shard's outbox rows to a dedicated Kafka partition (`256` partitions for `256` logical shards). Every create and delete for Ben stays strictly ordered inside partition `19`.

**(4) Ordered downstream consumption and heartbeats:** Each post shard writes a lightweight heartbeat row with its current timestamp once per second into the same commit log. Any downstream consumer that reads the `10:45:07` heartbeat on partition `19` knows it has received every write Shard 19 committed before `10:45:07`.

Publishing Ben's `p912` executes one single-shard transaction:

```sql
BEGIN;
  -- 1. Check idempotency key on the author's shard
  SELECT request_hash, post_id FROM post_idempotency
   WHERE author_id = 'ben' AND idem_key = 'k88';
  -- Same hash -> return existing post_id; different hash -> ROLLBACK and return 409.

  -- 2. Save receipt, authoritative post, and outbox event atomically
  --    PK (author_id, idem_key) blocks concurrent duplicate inserts; on conflict,
  --    roll back and re-read post_idempotency to return the winner's post_id or 409.
  INSERT INTO post_idempotency (author_id, idem_key, request_hash, post_id)
       VALUES ('ben', 'k88', '9a4c', 'p912');
  INSERT INTO posts (author_id, post_id, body, media_ids, orig_author_id, orig_post_id, state, version)
       VALUES ('ben', 'p912', 'Sunset', ARRAY['m4'], NULL, NULL, 'live', 1);
  INSERT INTO post_outbox (author_id, outbox_id, post_id, event_type, flags, version)
       VALUES ('ben', 401, 'p912', 'CREATE', 0, 1);
COMMIT;
```

Profile reads run one index range scan on the author's shard:

```sql
SELECT * FROM posts
WHERE author_id = :author AND post_id < :cursor AND state = 'live'
ORDER BY post_id DESC
LIMIT 25;
```

> [!TIP]
> ScyllaDB or Cassandra could absorb far more than `18K` writes/s, yet at Pixie's post rate, committing `posts`, `post_idempotency`, and `post_outbox` in one local relational transaction avoids dual-write repair complexity while keeping profile range scans sequential.

### Post store sizing and trade-offs

At `18K` peak posts/s across `256` logical shards, each logical shard handles roughly `70` publish transactions/s (`~715 GB/yr` per logical shard, 1 copy). Packing `8` to `16` logical shards per physical database primary needs `16` to `32` primaries (`~600` to `1,100` write tx/s each), leaving ample headroom for deletes, profile queries, and older-post fallback reads while keeping shard splits straightforward as storage grows.

CDC delivers at least once: after a relay restart, it can republish an outbox event it already sent. Downstream consumers must therefore treat create and delete events as idempotent.

---

## 5. Deep dive: in-memory recent-post index and read-time merge

### Why database pulls and fanout-on-write both break

Sharding the Post DB solves write throughput and storage growth, yet it leaves the feed read bottleneck untouched. Two classic approaches both break at Pixie's scale:

1. **Fanout on read (pull from the database):** Grouping Maya's `300` followed accounts by shard reduces network round trips, yet the database shards still execute `94M` B-tree index lookups/s at peak (`312K` pages/s × `300` authors).
2. **Fanout on write (push to per-follower timelines):** Pushing each post to every follower's stored timeline requires `10M` inserts/s at peak (Section 2), and a single post from Nova turns into `40M` writes that delay ordinary authors behind it.

The common compromise is a hybrid that pushes posts for small authors and pulls posts for large accounts such as Nova (Section 9 builds that alternative in full). A hybrid is necessary when pulling from an author requires a network hop or disk lookup. Merging recent posts, however, needs only `32` bytes per post, not the `1 KB` post body. Over the `7-day` hot window (`3.5B` posts), that entire metadata set fits inside one server's memory. Moving the `300` author lookups inside one server's RAM lets Pixie pull from *every* author, including Nova, in microseconds with zero per-follower write amplification.

### Index layout and k-way max-heap merge

Every replica of the recent-post index holds all `7` days of recent post entries in memory. Each entry is `32` bytes: `post_id` (`8 B`), `orig_post_id` (`8 B`, zero unless repost), `orig_author_id` (`8 B`, zero unless repost), and `flags` (`8 B`, indicating reply, repost, and metadata bits). Because entries live inside their author's list, they do not repeat `author_id`.

![32-byte index entry strip above an author hash map pointing to oldest-to-newest arrays for Nova, Ben, and Priya. On the right, a binary max-heap starts with p915, p914, and p909, pops p915 and adds p907, returning candidates p915, p914, p912, p909, p907, and p901.](assets/read-heavy-feeds/04-index-merge.svg)

**(1) Per-author sorted lists:** A hash map maps each active `author_id` to an append-ordered array of 32-byte entries (`oldest -> newest`). Accounts with no posts in the last 7 days are omitted. On the first page, each followed author's rightmost entry seeds the merge; on later pages, binary search locates the newest entry strictly below the cursor.

**(2) K-way max-heap merge:** The replica inserts one candidate per active followed account into a binary max-heap ordered by `post_id`. In the figure, the heap begins with `p915`, `p914`, and `p909`. Popping the root (`p915`) emits Nova's post and pushes Nova's next older entry (`p907`). Popping `p914` next pushes Ben's `p912`.

**(3) Candidate output:** The replica repeats until it collects `200` entries for Following or `500` entries for Home. Notice `p914` still appears in the index output because the index holds no per-viewer block state; Section 7's visibility gate removes `p914` before returning the page. Home caps each author at `50` entries so one busy account cannot crowd out the rest of the candidate pool; Following applies no per-author cap because skipping posts violates completeness.

A Go benchmark on one core of an Apple M1 Pro measured this merge over `4M` authors and `61.6M` entries (`2 GB`) using Home's limits (`50` per author, `500` total, roughly one-third of followed accounts quiet):

| Accounts followed | Typical merge time (warm cache) |
| ---: | ---: |
| 300 | ~50 µs |
| 1,000 | ~115 µs |
| 5,000 | ~465 µs |

This benchmark excludes network RPC, serialization, and concurrent writes, and a `140 GB` working set misses CPU caches more often than a `2 GB` test. Use these timings to compare list sizes, and load-test a full `140 GB` replica for provisioning. In one of two cold-start runs without a warm-up pass, merging `300` accounts averaged `779 µs`, so new replicas must run warm-up queries before receiving live traffic.

### Keeping replicas current, snapshots, and older posts

Every index replica consumes *all* `256` Kafka partitions independently rather than sharing a [consumer group](../14-kafka/03-consumer-groups-and-offsets.md), because every replica must hold the complete 7-day dataset. Publishing a post by Ben or Nova does the exact same work: one database commit, one Kafka event, and one in-memory append per replica, regardless of follower count.

Four maintenance rules keep each replica accurate:

- **Idempotent ordered updates:** A late-arriving post inserts at its sorted `post_id` position; a replayed `post_id` is ignored. Each update publishes atomically (for example, via copy-on-write slice swap or lock-free snapshot pointers) so concurrent readers never observe half-written arrays.
- **Delete tombstones:** Deleting a post removes its entry and records a short-lived tombstone ID for at least as long as Kafka replay or snapshot reload could re-deliver the original create event.
- **Rolling 7-day trim and floor:** Every few minutes, a background sweep drops entries older than `7 days` and advances the replica's `floor` (the oldest `post_id` guaranteed covered). Every query response returns that replica's current `floor`.
- **Per-partition lag routing:** Each replica tracks the latest `1-second` heartbeat received on each of the `256` partitions; the minimum across all `256` is its `applied_through` time. The router compares replicas *one partition at a time* and removes a replica from service if any partition lags the freshest replica's same partition by more than `5 seconds`. Comparing only global `applied_through` fails when one shard's CDC halts: that halted partition pins every replica to the same global timestamp and hides a broken replica that is also lagging on another partition.

#### Bootstrapping a new replica

A dedicated non-serving snapshotter replica writes a full `140 GB` memory snapshot to object storage every hour along with its `256` Kafka offsets. A new replica loads the latest snapshot, replays Kafka from those offsets, warms its caches, and joins the serving pool once every partition is within `5 seconds` of the freshest serving replica (or reaches the latest offset on every partition if bootstrapping an empty cluster):

```text
Load snapshot          140 GB ÷ 1 GB/s             = 140 s (~2.3 min)
Replay average hour    21M events ÷ 200K/s         ≈ 105 s (~2 min)
Replay peak hour       62.5M ÷ (200K - 18K)/s      ≈ 343 s (~6 min, including live arrivals)
Replay full 7 days     3.5B ÷ 200K/s               ≈ 5 hours (why hourly snapshots are mandatory)
```

Keep multiple recent snapshots and retain Kafka partitions back to the oldest snapshot you might recover from.

#### Reading posts older than 7 days

When a reader scrolls past the index's `floor` (or follows only quiet accounts), the index returns fewer entries than requested along with its `floor`. The Feed Service groups the viewer's followed accounts by logical post shard and asks each shard for its newest `25` posts below `min(cursor, floor)`. The global newest `25` must lie within those per-shard top `25` sets. Because different replicas trim slightly asynchronously, always use the `floor` returned by the replica that served the request. Enforce a concurrency cap on these database fallback reads and monitor their rate; if too many pages hit the database, extending the in-memory window is cheaper than scaling SQL primaries.

### Index memory and fleet sizing

Size one replica's memory directly from the `3.5B` 7-day post count in Section 2:

```text
Entry array data      3.5B entries × 32 B               = 112 GB
Author hash map       100M active authors × 48 B        ≈   5 GB
Total + 20% slack     117 GB × 1.20                     ≈ 140 GB  (fits on 256 GB host)
```

Replica count is governed by peak page-load throughput rather than memory. Assume load testing shows each replica handles `8,000` requests/s within latency targets (matching the default concurrency limit in X's [published Thunder code](https://github.com/xai-org/x-algorithm/blob/main/thunder/args.rs); always load-test your own hardware and follow-list distribution):

```text
Active peak replicas  ceil(312K / 8K)                   = 39 replicas
Per zone (N-1 zones)  ceil(39 / 2)                      = 20 replicas per zone
Total in 3 zones      20 × 3 zones                      = 60 replicas
Fleet index RAM       60 × 140 GB                       = 8.4 TB
Fleet list appends    60 × 18K posts/s                  ≈ 1.08M in-memory appends/s
```

This single-region estimate assumes every page load reads the index; later Home pages read a saved session list (Section 8), and Section 10 distributes capacity across three regions.

> [!TIP]
> Replicating a compact 32-byte index onto every serving replica turns `94M` remote author lookups/s into one local RPC per page and eliminates celebrity fan-out spikes. The trade-off is duplicating `140 GB` of RAM on every replica until 7-day post volume outgrows one host (Section 10).

---

## 6. Deep dive: gap-free pagination, replica handoff, and late-commit refresh

### Why offsets, shown-post cursors, and unguarded failover lose posts

Even with an accurate recent-post index, four pagination mistakes drop or repeat posts in Following:

1. **Offset pagination (`OFFSET 25`) shifts under arrivals:** If three new posts arrive while Maya reads page 1, `OFFSET 25` returns the bottom three posts of page 1 a second time.
2. **A cursor pointing to the last *shown* post loops forever on hidden stretches:** If the next `200` candidates are muted, blocked, or deleted, returning `last_shown_id` sends the next request back to the exact same `200` hidden entries.
3. **Switching index replicas mid-scroll skips posts:** If Replica A served page 1 and Replica B lags behind A on even one partition, routing page 2 to B moves the cursor past posts B has not yet applied.
4. **Asking for `post_id > known_top` on refresh misses late-committing posts:** Because Snowflake IDs are minted before commit, a post with an older ID can commit after a newer ID already topped Maya's feed.

### Examined-post signed cursor

Pixie's cursor records `last_examined_id` (the oldest candidate ID inspected, even if hidden), alongside `replica_id`, `replica_epoch` (a generation counter incremented on restart), `read_time`, and optional `known_top`. The server HMAC-signs the cursor so clients cannot forge routing metadata.

With four posts per page, Maya's first two requests advance as follows:

| Request | Candidates examined | Posts shown | Next cursor (`last_examined_id`) |
| --- | --- | --- | --- |
| Page 1 | `p915`, `p914` (hidden), `p912`, `p909`, `p907` | `p915`, `p912`, `p909`, `p907` | `p907` |
| Page 2 | `p901`, then older entries | `p901`, then older visible posts | Oldest entry examined on page 2 |

If all `200` candidates returned by the index are hidden, Pixie advances the cursor to the 200th entry and fetches another batch within its request deadline. In a test with `600` consecutive hidden posts at the top of a feed, a last-shown cursor remained stuck after `20` requests, whereas a last-examined cursor filled a 25-post page in `4` iterations. If the request approaches its deadline before filling `25` posts, Pixie returns a short or empty page with the advanced cursor so the app continues cleanly.

### Sticky routing and safe replica handoff

Page 2 routes back to the cursor's `replica_id` whenever that replica is healthy and its `replica_epoch` still matches. Because Replica A retains every entry it held during page 1 (above its floor), continuing on A produces zero gaps.

When Replica A restarts or fails, picking a replacement Replica B requires care. Checking whether `B.applied_through >= A.applied_through` is *not* safe:

![Aligned per-partition progress on Replica A and Replica B. Replica A holds partition 19 up to 10:45:08 and partition 7 at 10:45:02 (applied_through :02). Replica B holds partition 19 at :05 and partition 7 at :04 (applied_through :04), creating a gap on partition 19 even though B reports a newer applied_through time.](assets/read-heavy-feeds/05-replica-handoff.svg)

**(1) Replica A's global timestamp hides faster partitions:** When A served page 1 at `10:45:08`, partition `7` lagged at `10:45:02`, pinning `A.applied_through` to `:02` even though A already held Ben's partition `19` posts up to `:08`.

**(2) Replica B passes the naive check while missing posts:** Replica B's slowest partition is `:04`, so `B.applied_through (:04) >= A.applied_through (:02)`. Yet B's partition `19` is only at `:05`, missing Ben's posts between `:05` and `:08`.

**(3) Safe handoff condition:** Allow B to take over only when `B.applied_through > A.read_time + clock_skew_margin`. Because every entry A could have seen on any partition committed before `A.read_time`, passing `A.read_time` across *all* `256` partitions guarantees B holds every post A saw.

An 8-partition simulation with exaggerated lag (up to `9 seconds`) compared these rules:

| Handoff rule when switching replicas | Pages served | Pages with a gap | Requests refused |
| --- | ---: | ---: | ---: |
| No check | 6,000 | 1,136 | 0 |
| `B.applied_through >= A.applied_through` | 5,809 | 934 | 191 |
| `B.applied_through > A.read_time` | 2,006 | 0 | 3,994 |

Staying sticky on Replica A produced `0` gaps across all `6,000` pages. Because the strict failover rule refuses requests when all replicas lag heavily, use it strictly as a fallback when A is unavailable or restarted. If no replica qualifies, wait briefly and return a retryable error carrying the same cursor. If one shard's CDC stalls completely, sticky sessions continue scrolling while newly disconnected sessions refresh from the top.

### Refreshing across late-committing posts

At 11:10, Priya's `p930` receives its Snowflake ID at `11:10:00` yet takes `9 seconds` to commit. Nova's `p931` gets its ID at `11:10:02` and commits at `11:10:03`. Maya opens Pixie at `11:10:05`, so `p931` becomes her `known_top`.

![Gantt timeline showing Priya's p930 minted at 11:10:00 and committing at 11:10:09, after Nova's p931 commits at 11:10:03. Below, asking only for IDs above p931 misses p930 forever, whereas reading down to 60 seconds before p931 catches p930 and deduplicates by ID.](assets/read-heavy-feeds/06-late-post.svg)

**(1) Out-of-order commit:** `p930` enters Kafka and the index at `11:10:09` with an ID numerically smaller than `p931`.

**(2) Naive refresh stops too early:** Asking for `post_id > p931` at `11:10:20` never inspects below `p931`, skipping `p930` permanently.

**(3) Overlap window catches late commits:** Maya's refresh starts from the newest post and sends `known_top = p931`. Cursors carry `known_top` across pages until the server examines every entry down to `timestamp(p931) - 60 seconds` (`11:09:02`), then returns `caught_up: true`. The client merges responses and deduplicates by `post_id`. After a long break with hundreds of unread posts, the app shows the newest page with a "Show more posts" button and fetches the middle gap only if Maya taps it.

In `4,000` simulated refreshes where `3%` of posts committed `1` to `20 seconds` late, querying strictly above `known_top` missed at least one post in `2,723` refreshes, while a `60-second` overlap window missed `0`.

Keep commit-to-index delay bounded inside that `60-second` overlap: abort and retry a publish transaction with a fresh Snowflake ID if it cannot commit within `10 seconds`, alert when total mint-to-index delay exceeds `30 seconds`, and record posts arriving more than `60 seconds` late as missed-refresh anomalies.

---

## 7. Deep dive: social graph, visibility checks, blocks, and delete caching

### Why unverified index results, naive blocks, and plain caches leak content

Three correctness failures break privacy and moderation if visibility is treated as an afterthought:

1. **The index cannot enforce repost or privacy visibility:** The recent-post index returns `p914` because Maya follows Ben. Without inspecting Ben's repost target (`Lee`'s `p903`) against Maya's current blocks, or verifying whether a previously public author switched to private, Pixie leaks hidden content.
2. **Blocking spans two users on different shards and races with follows:** Maya's block of Lee must update both Maya's and Lee's viewer records. If Lee submits a follow request concurrently without serialization, Lee can end up following Maya *after* Maya blocked him.
3. **Cache-aside misses resurrect deleted posts:** Deleting `p912` and calling `DEL` on cache still allows an in-flight cache miss that read live `p912` a millisecond earlier to overwrite the cache with the deleted post. Even with a cache lease, reading from a lagging database replica refills the cache with the stale live copy.

### Social graph database and key design

Pixie stores the social graph in sharded PostgreSQL or MySQL partitioned by viewer (`user_id`). Grouping `following`, `blocks`, `blocked_by`, `mutes`, `users`, and `graph_outbox` on the viewer's shard ensures Maya's complete viewer record loads in one single-shard query and avoids maintaining or scanning Nova's 40-million-follower list anywhere on the feed path.

![Authoritative social graph sharded by viewer across Maya's Shard and Lee's Shard. Step 1 locks users(maya), saves blocks(maya, lee) v5, deletes following(maya, lee), and writes graph_outbox. Step 2 locks users(lee), conditionally saves blocked_by(lee, maya) v5, and deletes following(lee, maya). Step 3 clears both viewer caches before returning 200 OK.](assets/read-heavy-feeds/07-graph-store-schema.svg)

**(1) Maya's shard transaction (version `v5`):** The Graph Service acquires `SELECT ... FOR UPDATE` on `users(maya)`, saves `blocks(maya, lee)` with monotonic version `v5`, deletes `following(maya, lee)`, and inserts a `graph_outbox` row targeting Lee's shard in one ACID transaction.

**(2) Lee's shard transaction (version-guarded):** On Lee's shard, a second transaction acquires `SELECT ... FOR UPDATE` on `users(lee)`, writes `blocked_by(lee, maya, active=true, v5)` only if `v5` exceeds any stored version, and deletes `following(lee, maya)`. Every incoming follow request (and private-account approval) also locks the follower's `users` row before checking blocks and writing `following`. If Lee's follow runs first, step 2 removes it; if step 2 runs first, the follow is rejected.

**(3) Cache invalidation and status:** Once both shards commit, Pixie invalidates both Maya's and Lee's cached viewer records and returns `200 OK`. If step 2 or cache clearing misses the request deadline, the API returns `202 Accepted` while an outbox worker retries asynchronously, and the app displays the block as pending until confirmed. Unblocking runs the exact same two-shard protocol with a higher version (`v6`) so a delayed `v5` retry can never resurrect a removed block (unblocking does not automatically restore deleted follows).

In an exhaustive interleaving test, splitting the block check from the follow save (and splitting follow removal from block creation) left Lee still following Maya in `4` of `6` possible orders. Locking the user row inside one transaction per shard reduced that to `0` of `2`.

### Four-step visibility gate

> [!IMPORTANT]
> For every repost, run all visibility checks against both the account that reposted it and the original author.

| Check | Data source |
| --- | --- |
| 1. Follow match (Following, and followed-source Home posts): Maya follows the posting/reposting account, or it is her own account. | Viewer record |
| 2. Block and mute check: neither author has an active block with Maya in either direction, and Maya has not muted either author. | Viewer record |
| 3. Account status and privacy: both accounts are active (not suspended); if either is private, Maya must actively follow it (unless it is her own). | Account cache + Viewer record |
| 4. Post state and policy: both the post and any original post are `live` and allowed in Maya's country (and eligible for recommendations if recommended in Home). | Post cache + Account cache |

Checks 1 and 2 run on index candidates *before* Home ranking; all four run on *every* returned page, including pages sliced from a saved Home list. To avoid a second round trip whenever a post fails a check, the Feed Service over-fetches a small buffer (for example, `30` to `35` post IDs for a `25`-post page).

Failure rules stay strict:
- **Viewer record unavailable:** Fail closed and return an error. Serving a stale cached copy could expose an account Maya just blocked.
- **Post or account record unavailable:** In Home, omit that single post and backfill from the next candidate. In Following, return a retryable error instead, because advancing the cursor past an unreadable post could permanently hide a visible post.

### Post hydration, cache leases, and replica-safe deletes

When Ben deletes `p912`, one transaction on Shard 19 marks `p912` as `deleted`, increments its `version`, and appends an outbox row. The Post Service then removes `p912` from the home region's Post Cache. Without coordination, a concurrent cache miss still puts the deleted post back in cache:

![Sequence diagram comparing delete invalidation without a lease versus with a same-slot Lua lease. Without a lease, a concurrent miss reads live p912 before the delete and writes it back after DEL p912. With a lease token t1, DEL p912 cancels t1 so the stale SET is rejected.](assets/read-heavy-feeds/08-delete-and-cache.svg)

A lease (as described in Facebook's [Memcache paper](https://www.usenix.org/system/files/conference/nsdi13/nsdi13-final170_update.pdf)) prevents stale fills. On a cache miss, Redis returns a one-time lease token (`t1`) stored in the same hash slot as the post key (`{post:p912}`). Deleting `p912` executes a single Lua script that removes the value and cancels `t1` atomically. When the slow Feed Server tries to write its stale copy with `t1`, the Lua set script sees `t1` is gone and rejects the write. The Viewer Cache uses the exact same lease mechanism and reads the Graph DB leader on misses.

Leases alone fail if a subsequent cache miss reads a lagging database replica. Two rules close that gap:
- **Author's home region:** Cache misses read the Post DB leader, so any miss after delete commits observes `deleted`.
- **Remote regions:** Cache misses read a local database replica, and cache invalidations fire from local CDC tailing that exact replica's commit log (never directly after the remote leader commits). If a region has multiple replicas, cache misses must read the replica CDC follows or one at least as current.

Exhaustively enumerating every interleaving of misses, deletes, invalidations, and replica lag confirms both rules:

| Cache fill and invalidation strategy | Interleavings that retained deleted post |
| --- | ---: |
| Cache-aside set without a lease | 1 of 10 |
| Lease + read from leader | 0 of 10 |
| Lease + read replica, clear immediately on leader commit | 2 of 40 |
| Lease + read replica, clear via local replica CDC | 0 of 20 |

Each Feed Server also caches very popular posts in its own process memory for at most `1 second` (Section 10). That `1 second` counts inside the `5-second` delete target, so alert whenever regional CDC lag crosses `3 seconds` and keep retrying failed cache deletes. A partitioned region cannot receive normal replication; for urgent legal takedowns, push direct invalidation commands to every reachable region and track per-region acknowledgments. Media deletion and CDN cache purges run on a separate tracked workflow.

Notice that delayed delete propagation in the recent-post index never leaks a deleted post because every page hydrates and verifies current post state through the Post Cache.

### Cache sizing and lookup batching

- **Post and account caches:** At `312K` pages/s × `25` posts = `7.8M` post lookups/s at peak (roughly `10M/s` including over-fetch buffer and repost originals, plus similar counts for author profiles and engagement counters from [Counters and Analytics](13-counters-and-analytics.md)). Batch and pipeline multi-gets grouped by Redis shard to keep p99 hydration under `60 ms`.
- **Viewer cache:** `300M` DAU × `~3 KB` = `900 GB` of working set (`~1.8 TB` with one replica), keyed by `viewer:{user_id}:{epoch}` (Section 10 adds `epoch` for multi-region fencing).

---

## 8. Deep dive: Home ranking, session lists, and seen-post filtering

### Why re-ranking every page and naive impression tracking break Home

Following returns every post chronologically, yet Home faces three extra problems:

1. **Re-ranking on every page scrambles pagination:** Like and comment counts shift every second. Re-running the ML model for page 2 reshuffles scores, repeating posts from page 1 and pushing unread posts above the cursor.
2. **Exact 48-hour seen sets consume terabytes of memory:** Recording exact 64-bit IDs for every post seen by `300M` users over `48 hours` (`~1,500` IDs × `8 B` + hash-set overhead) multiplies memory and lookup cost.
3. **Slow ML or recommendation calls blow the latency target:** Home has `800 ms` at p99, leaving no room for unbounded model inference or synchronous stalls.

### Candidate funnel, ranked session lists, and seen Bloom filters

When Maya opens or refreshes Home, Pixie builds a temporary ranked list for her session in a five-stage funnel, then slices `25` posts at a time as she scrolls:

![Home ranking funnel and per-page serving. Once per session, up to 500 followed index entries and 500 recommendations merge, filter posts older than 48 hours, seen, duplicate, or hidden, pre-score to 500, run the ML ranker with author diversity, and save up to 200 entries for 10 minutes. On every page, Pixie slices 25+ IDs, hydrates posts, and re-runs the visibility gate.](assets/read-heavy-feeds/09-ranked-home.svg)

**(1) Parallel retrieval and pre-filtering:** Pixie queries the recent-post index (`≤500` followed entries, capped at `50` per author) and the Recommendation Service (`≤500` out-of-network entries, with up to `100` reserved in a protected exploration pool) in parallel, imposing a `150 ms` deadline on recommendations. It then discards posts older than `48 hours`, posts failing visibility checks 1 and 2, and posts already marked seen. Duplicate shares of the same original post collapse into one candidate credited to the visible sharers.

**(2) Two-stage scoring and session snapshot:** A fast lightweight pre-scorer (using post age and Maya's interaction affinity with the author) narrows regular candidates to `≤500` while keeping the exploration pool separate. The main ML ranker scores those candidates, applies business rules (such as spacing repeated authors and placing exploration slots), and persists the top `200` entries as a ranked list in Redis with a `10-minute` TTL. Each entry takes `17` bytes: `author_id` (`8 B`), `post_id` (`8 B`), and `source` (`1 B`: `followed` or `recommended`; posts appearing in both are tagged `followed`).

**(3) Per-page hydration and live visibility checks:** Subsequent pages pass `(list_id, pos)` in the cursor, slice the next `25+` entries without re-ranking, hydrate posts and authors, and re-run all four visibility checks. Saving the ranked list caches *order*, never *permission*: if Maya blocks Lee or unfollows Ben after page 1, page 2 drops Lee's posts and drops Ben's `followed`-source posts immediately. If the `10-minute` list expires mid-scroll, Pixie builds a fresh ranked list excluding posts already marked seen.

#### Skipping seen posts with daily rotating Bloom filters

Clients send batched impression events (`POST /v1/impressions`) as posts appear on screen. Pixie records seen `post_id` values in per-user daily [Bloom filters](../09-specialized-structures/01-bloom-filters.md) and checks the last three daily filters (`today`, `yesterday`, `two days ago`) so a `48-hour` lookback stays intact across midnight rollovers.

At `750` posts viewed per day (`30` pages × `25`) and a `1%` target false positive rate (`~9.6` bits per item), each daily filter occupies `~900 bytes` (`7,189` bits). Checking three filters raises the false positive chance to `1 - 0.99^3 ≈ 3%`. Home can safely skip a small fraction of unseen posts; Following requires complete pages and never checks Bloom filters. Power users who scroll thousands of posts per day receive larger filters so their false positive rate stays bounded. Because impression batches lag by a few seconds, the app also sends its recently displayed IDs on refresh. X's [published Home pipeline](https://github.com/xai-org/x-algorithm) applies the same `48-hour` age cutoff and seen-post filter.

### Fallbacks, latency budget, and ranking sizing

| Failure | Graceful behavior |
| --- | --- |
| Recommendations miss `150 ms` deadline | Rank followed accounts' posts only. |
| ML ranker misses `350 ms` deadline | Return followed accounts' posts newest first. |
| Index replica unavailable | Retry another replica; if still failing, Home serves recommendations while Following returns a retryable error. |
| Viewer record unavailable | Fail closed (return error) for both Home and Following. |

Track fallback invocation rates as first-class alerts: degraded Home feeds still return HTTP `200 OK`, so error-rate alarms will not catch a dead ranker. Because ranking happens on demand rather than writing into stored timelines, new ML models can roll out to `1%` of viewers and revert instantly with zero backfill (a benefit [LinkedIn highlighted](https://engineering.linkedin.com/blog/2016/03/followfeed--linkedin-s-feed-made-faster-and-smarter) when moving to read-time assembly).

Now that every serving step is defined, set explicit per-step deadlines (measure end-to-end p99 under load, because per-step p99s do not add linearly):

| Serving step | Following deadline | First Home page deadline |
| --- | ---: | ---: |
| Load viewer record | `15 ms` | `15 ms` |
| Fetch candidates (index ∥ recommendations) | `40 ms` | `150 ms` |
| Filter and rank | `5 ms` | `350 ms` |
| Hydrate posts, authors, and run visibility gate | `60 ms` | `60 ms` |
| Step deadline sum | `120 ms` | `575 ms` |
| Headroom (queuing, GC, retries, network) | `180 ms` | `225 ms` |
| End-to-end server p99 target | `< 300 ms` | `< 800 ms` |

Size ranking compute, session memory, and Bloom filters assuming `1` in `3` page loads initiates a new Home session (`312K / 3 = 104K` new lists/s at peak):

```text
ML scoring rate       104K lists/s × 500 candidates     = 52M scores/s at peak
Live ranked lists     104K lists/s × 600 s (10 min)     = 62.4M live lists
Ranked list payload   62.4M × (200 × 17 B = 3.4 KB)     = 212 GB raw (before overhead/replicas)
Daily Bloom filters   300M DAU × (3 × 900 B = 2.7 KB)   = 810 GB raw (1 copy)
```

Depending on model size, `52M` scores/s is frequently the largest single infrastructure bill in the system. Always measure compute cost per new ranked list.

---

## 9. Deep dive: stored timelines with hybrid push and pull

Pre-materialized per-reader timelines (fanout on write for ordinary authors combined with read-time pull for celebrities) are the main alternative to the recent-post index. Interviewers routinely ask for this design, and it wins for specific workloads.

### Hybrid fan-out layout and Redis key design

Fan-out workers consume Kafka post events and split authors at an empirically tuned follower threshold (here, `100K` followers):

- **Authors under `100K` followers (push):** Workers read the author's follower list (stored in a separate `author_id`-sharded follower table, paged in chunks of `5,000`) and insert the post into each active follower's `timeline:{user_id}` sorted set. Route larger push jobs (for example, `10K` to `100K` followers) onto dedicated Kafka topics or partitions so they do not head-of-line block ordinary users.
- **Authors at or above `100K` followers (pull):** Workers append Nova's post only to one shared list `recent:{nova}`. When Maya loads her feed, the Feed Service merges `timeline:{maya}` with the `recent:{author}` lists of the high-follower accounts she follows, then runs Section 7's visibility gate.

Using Section 2's skewed follower table, authors under `100K` followers generate `131B` inserts/day (`1.5M/s` average, `4.5M/s` peak). Skipping the `40%` of followers who have not opened Pixie in `30` days drops fan-out to `0.9M/s` average and `2.7M/s` peak. Tune the `100K` cutoff by watching three metrics together: longest fan-out job duration, p99 post delivery lag, and p99 count of celebrity `recent:{author}` lists merged per page.

Each stored timeline is a bounded Redis sorted set capped at `800` posts:

```text
key      timeline:{user_id}
member   post_id (8 B big-endian) + author_id (8 B)  [+ 16 B original IDs for reposts]
score    created_at_ms (integer milliseconds)
```

Using a sorted set makes retried worker inserts idempotent. Never store the 64-bit Snowflake `post_id` as the Redis score: Redis scores are IEEE-754 doubles, which lose exact integer precision above `2^53` (a Snowflake ID crosses `2^53` roughly `25 days` after its epoch, and near `2^60` adjacent representable doubles sit `256` apart, causing distinct IDs to collide on score). Store `created_at_ms` as the score (exact for millennia) and place big-endian `post_id` at the start of the member bytes so Redis breaks same-millisecond ties lexicographically by `post_id`.

In Redis's compact [listpack](https://github.com/antirez/listpack/blob/master/listpack.md) encoding, one non-repost entry takes `28 bytes` (`18 B` member + `10 B` score). An `800`-entry timeline occupies `22.4 KB`, which jemalloc rounds to a `24 KB` slab. Across `500M` monthly active users, timelines require `12 TB` primary RAM, or `24 TB` with one replica (excluding repost extras, shared lists, and headroom), compared with `8.4 TB` for Section 5's single-region index.

> [!CAUTION]
> By default, Redis converts a sorted set out of compact listpack format once it exceeds `128` entries (`zset-max-listpack-entries`), inflating memory to more than `100 bytes` per entry ([Redis Memory Layout](../13-redis/03-how-a-key-is-stored-in-memory.md)). Raise `zset-max-listpack-entries` above `800` (plus slack for insert-before-trim) and benchmark CPU because longer listpacks scan linearly on write.

### Closing the four race conditions that lose posts

> [!IMPORTANT]
> Start delivering new posts before backfilling old ones. Overlapping deliveries deduplicate harmlessly inside the sorted set; a gap between backfill and delivery loses posts permanently.

**(1) New follower race (Sam follows Ben while Ben publishes `p912`):**

![Before-and-after swimlane for Sam following Ben concurrently with Ben publishing p912. Copying Ben's posts before saving Sam's follower row misses p912 in 7 of 20 interleavings; saving Sam's follower row first guarantees either fan-out or the leader-backed backfill includes p912 in 0 of 20 misses.](assets/read-heavy-feeds/10-follow-race.svg)

If Pixie backfills Ben's recent posts into `timeline:{sam}` *before* committing Sam into Ben's follower table, `p912` can commit after the backfill while fan-out reads Ben's follower list before Sam is added. Saving Sam's follower row *first* closes the hole: if fan-out missed Sam, fan-out must have read the follower list before Sam's row committed, meaning `p912` had already committed before Sam's backfill began, so reading current state (such as the post shard leader) guarantees the backfill captures `p912`. Exhaustive interleaving checks confirmed `7` of `20` misses when copying first, `10` of `60` when running concurrently, and `0` of `20` when saving the follower row first.

**(2) Returning inactive reader (Sam returns after 30 days away):**
Pixie evicted Sam's timeline after `30 days` of inactivity. Rebuilding it safely uses a state marker (`missing -> building -> ready`) stored in the *same Redis hash slot* as `timeline:{sam}` via hash tag `{sam}`:
1. Set marker to `building`. A Lua script lets fan-out workers append new posts only when the marker is `building` or `ready` (skipping `missing` so a single stray push never makes an empty timeline look populated).
2. Read recent posts from Sam's followed accounts and `ZADD` them into `timeline:{sam}` *without* replacing the key (replacing would wipe posts pushed during step 1).
3. Flip marker to `ready`. Serve Sam via pull while `building`. Delete marker and timeline together on eviction.

Never drive fan-out eligibility from an hourly cached active-user list: a user returning at 10:05 misses new posts until 11:00 (`3` of `6` interleavings missed a post vs `0` of `15` with the same-slot marker).

**(3) Author crossing the 100K threshold (Nova switches between push and pull):**
- **Push to Pull:** Pick a cutover `start_post_id`. First, roll out the config to every Feed Server so all servers read `recent:{nova}` for `post_id >= start_post_id` (remove any unconfirmed server from service). Second, instruct fan-out workers to route `post_id >= start_post_id` exclusively to `recent:{nova}` while still pushing any delayed jobs with `post_id < start_post_id`. Switching workers on *wall-clock time* instead of `post_id` still loses posts when a delayed job writes an older post into `recent:{nova}` where feed servers do not look.
- **Pull to Push:** Workers switch *first* (dual-writing to both followers' timelines and `recent:{nova}`; fence any unconfirmed worker). Once all workers confirm, pick a future `end_post_id`, tell Feed Servers to stop consulting `recent:{nova}` above `end_post_id`, and only after all Feed Servers confirm let workers stop writing to `recent:{nova}`.

Exhaustive two-worker interleaving tests verified every transition:

| Threshold transition | Orders that missed a post |
| --- | ---: |
| Push → Pull, workers switched first | 14 of 420 |
| Push → Pull, feed servers first, workers switch on wall-clock time | 32 of 840 |
| Push → Pull, feed servers first, workers switch on `start_post_id` | 0 of 840 |
| Pull → Push, feed servers switched first | 120 of 672 |
| Pull → Push, workers first, then future `end_post_id` | 0 of 504 |

Persist every historical `[start_post_id, end_post_id]` pull interval for Nova so deep scrollback merges `recent:{nova}` (or Post DB past its cap) whenever a page overlaps a pull interval, deduplicating boundary posts by `post_id`.

**(4) Redis failover losing acknowledged inserts:**
Because Redis replicates asynchronously, promoting a replica can drop recent `ZADD` writes that Kafka workers already committed as processed ([Redis Replication and Failover](../13-redis/07-replication-and-failover.md)). Either replay Kafka from a safe offset preceding the replication window for users on that Redis shard, or clear the shard's `ready` markers so affected users fall back to pull while rebuilding.

### Comparing both designs and industry practice

| Dimension | Recent-post index (Sections 5 to 8) | Hybrid push-pull stored timelines (Section 9) |
| --- | --- | --- |
| Single-region RAM | `8.4 TB` across `60` replicas | `24 TB` (`500M` MAU, 1 replica) + shared lists |
| Peak publish write work | `1.08M` in-memory appends/s across replicas | `2.7M` Redis inserts/s (active) + shared lists |
| Page read work | `1` RPC merging `≤5,000` lists in RAM | `1` timeline read + `1` shared list per followed celebrity |
| Delivery delay source | WAL/CDC/Kafka lag | Fan-out queue backlog and job ahead of it |
| Fast history window | `7 days` globally | `≤800` posts per reader + shared-list retention |
| Regional outage recovery | Fail over to another region's full index | Rebuild timelines or pay `2×` RAM for cross-region copies |
| Correctness state to maintain | Per-partition Kafka offsets and heartbeats | Follower shards, rebuild markers, pull intervals, failover replay |

Choose stored timelines when the in-memory index requires too many replicas to afford, when every item carries per-viewer state (such as read/unread flags in a notification inbox), or when readers routinely scroll months back past the 7-day window and SQL fallback reads cannot carry the load.

Real production feeds reflect these trade-offs:

| Product | Published architecture |
| --- | --- |
| [LinkedIn FollowFeed](https://engineering.linkedin.com/blog/2016/03/followfeed--linkedin-s-feed-made-faster-and-smarter) (2016) | Read-time assembly; tests showed push required `62×` as much data. Each data center holds full recent timeline data. |
| [Facebook Multifeed](https://engineering.fb.com/2015/03/10/production-engineering/serving-facebook-multifeed-efficiency-performance-gains-through-redesign/) (2015) | Leaf servers hold full copies of recent activity in memory (typically `20` shards per copy); aggregators query, filter, and rank. |
| [X Thunder](https://github.com/xai-org/x-algorithm/tree/main/thunder) (published code) | Keeps recent posts in memory (`48 hours` default); catches up with Kafka before reporting ready to serve. |
| [Bluesky](https://jazco.dev/2025/02/19/imperfection/) (2025) | Pushes to stored timelines; above a threshold, accounts following many users retain a sampled fraction `min(limit / follows, 1)`. |

The 2010 [Feeding Frenzy paper](https://sns.cs.princeton.edu/assets/papers/2010-sigmod-silberstein.pdf) captures the per-pair push-versus-pull threshold cleanly:

```text
push when   reader page loads / author posts   >=   cost(1 push) / cost(1 pull)
```

Maya loads `30` pages/day and Ben posts `2` times/day (ratio `15`). At equal push and pull costs (`threshold = 1`), Ben is pushed while a news account posting `100` times/day (ratio `0.3`) is pulled. When an in-memory index makes a pull `50×` cheaper than a push (`threshold = 50`), Ben flips to pull as well. That pair rule excludes RAM footprint, shared batch calls, and race-condition bookkeeping, all of which favor the recent-post index for Pixie.

---

## 10. Deep dive: scaling beyond one server, hot keys, and multi-region failover

### Sharding the recent-post index by author

If post volume grows `5×`, the `7-day` index grows to `~700 GB` and no longer fits on one `256 GB` host (and bootstrap snapshots take `5×` longer). Partition the index by `author_id` across `S` shards (similar to Facebook Multifeed's leaf tier):

- **Scatter-gather reads:** Because Maya follows `300` authors spread across shards, almost every page contacts all `S` shards. Each shard returns its top `200` entries before the cursor (guaranteeing the global top `200` sits in their union). Measure extra network and CPU overhead before sharding; splitting today's `140 GB` across `4` shards saves RAM per host (`35 GB`) at the cost of `4×` RPCs per page.
- **Following vs. Home failure semantics:** If one shard times out, retry another replica of that shard. If it still fails, Home can proceed with the remaining shards, whereas Following must return a retryable error rather than advancing the cursor past that shard's posts.
- **Per-shard cursor and combined floor:** Store `(replica_id, epoch, read_time)` per shard inside the signed cursor and apply Section 6's handoff check independently per shard. Because any post below *any* shard's floor may have been trimmed on that shard, set the merged floor to `max(shard_floors)` and fetch older posts from SQL shards.
- **Tail-latency amplification and hedged requests:** If each shard has an independent `1%` chance of running slow, querying `20` shards raises the chance of a slow page to `1 - 0.99^20 ≈ 18%`. Whenever a shard call passes its typical p95, issue a hedged duplicate to another replica of that shard, capping hedged traffic at `5%` of total load to prevent cascading overload.

### Hot posts and long follow lists

Even though Nova's `40M` followers never hotspot the index (every replica holds a full copy and traffic spreads evenly across `60` replicas), hydrating Nova's viral post still pounds one Redis key in the Post Cache. Adding a `1-second` in-process micro-cache with singleflight request coalescing on every Feed Server bounds Redis load to at most one fetch per second per Feed Server (`1,000` Feed Servers generate at most `~1,000` Redis reads/s for Nova's post whether `10,000` or `10,000,000` viewers load it at once). Engagement counters update through a separate sharded pipeline ([Counters and Analytics](13-counters-and-analytics.md)).

Merging `5,000` followed accounts took `9×` longer than `300` in Section 5's benchmark (`465 µs` vs `50 µs`). Rate-limit every index replica on *both* `requests/s` and `author_lookups/s` so a cluster of `5,000`-follow accounts cannot starve ordinary viewers.

### Multi-region homing and fenced failover

Assign every user a home region that hosts the database leaders for their posts and social graph and serves their feed requests. In the figure below, Ben's home is `us-east` and Maya's home is `ap-northeast`, with a synchronous standby copy of Maya's graph in `ap-southeast`:

![Multi-region deployment across us-east, ap-northeast, and ap-southeast. Ben's post leader in us-east replicates asynchronously to post replicas in both APAC regions, where local CDC and Kafka update each region's 30-replica full index. Maya's graph leader in ap-northeast replicates synchronously to ap-southeast under a 3-region consensus epoch lease.](assets/read-heavy-feeds/11-regions.svg)

**(1) Asynchronous post replication and local indexing:** Ben's `p912` replicates asynchronously from `us-east` to regional Post DB replicas in `ap-northeast` and `ap-southeast`. Each region runs local CDC and Kafka off its own local Post DB replica to update its local full recent-post index. That guarantees `ap-northeast`'s Post DB replica contains `p912` *before* `ap-northeast`'s index exposes it, so local cache misses never fail to find an indexed post. Cross-region bandwidth is modest: `18K` peak posts/s × `200 B` compact events is `3.6 MB/s` per region (`18 MB/s` for `1 KB` full post rows, excluding media).

**(2) Asymmetric durability for posts vs. graph:** Losing `us-east` can lose the last few seconds of Ben's asynchronous posts, matching the NFR. Follow, block, and mute transactions commit synchronously across two regions (`ap-northeast` and `ap-southeast`) before acknowledging success, so losing `ap-northeast` never undoes a confirmed block. Under 2-of-2 synchronous replication, losing the standby (`ap-southeast`) pauses new graph writes until another standby catches up while Maya's feed continues serving reads; upgrading graph shards to a 2-of-3 quorum across three nearby regions keeps graph writes available through any single-region outage at the cost of a third replica or witness.

**(3) Fenced failover (`ap-northeast` -> `ap-southeast`):** When `ap-northeast` fails, move Maya's home region in four fenced steps ([Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md) · [Multi-Region and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md)):
1. A three-region consensus group increments the ownership `epoch` for Maya's graph shard so `ap-southeast` rejects writes from the old `ap-northeast` leader.
2. Wait until the old leader's lease expires (plus clock-skew allowance). Feed servers in `ap-northeast` stop trusting their local Viewer Cache before that lease expires, preventing stale block reads during a split-brain partition.
3. Promote `ap-southeast` as leader and route Maya there with the new `epoch` embedded in her Viewer Cache key (`viewer:maya:{epoch}`) so stale cached records are ignored.
4. Ramp failed-over viewers gradually so cold Viewer Cache misses do not overload `ap-southeast`'s graph database.

Because `ap-southeast` already runs a complete local recent-post index, failover requires zero timeline rebuilds. Before promoting post leaders from `ap-northeast`, wait for the old post leader's write lease to expire so no dual-leader writes split an author's shard. Old Following cursors cannot stay sticky across regions; `ap-southeast` continues a cursor once a local index replica's `applied_through` passes the cursor's `read_time` (or asks the app to refresh if the outage dropped un-replicated posts), while Home starts a fresh ranked list.

#### Multi-region index sizing

To survive losing any one of three regions at full global peak (`312K` pages/s), each surviving region must carry `156K` pages/s (`ceil(156K / 8K) = 20` active replicas). Adding N-1 zone survivability inside each region needs `10` replicas per zone × `3` zones = `30` replicas per region, or `90` replicas globally (`90 × 140 GB = 12.6 TB` RAM). Stored timelines require `24 TB` even if a failed region's timelines rebuild from scratch, or `~48 TB` if replicated across regions for instant failover.

---

## 11. Full evolved architecture and end-to-end lifecycle

Every component motivated across Sections 3 through 10 now composes into three planes separated by ingress, serving/indexing, and durable authority.

![Full three-plane evolved architecture. Plane 1 holds Client Apps, API Gateway, Post Service, Graph Service, and Media Object Store plus CDN. Plane 2 holds Feed Service with Visibility Gate, Recent-Post Index replicas, Leased Redis Caches, Recommendations and ML Ranker, Session and Seen Stores, Snapshotter, and Floor Fallback. Plane 3 holds 256-shard Post DB, CDC plus Kafka, Viewer-Sharded Graph DB, and 3-Region Consensus Lease.](assets/read-heavy-feeds/12-evolved-architecture.svg)

**(1) Publish and graph ingress (Plane 1):** Media uploads bypass API servers via presigned URLs to Object Storage and CDN. `POST /v1/posts` enters the API Gateway and Post Service (minting Snowflake `p912`), while follow/block/mute calls route to the Graph Service.

**(2) Durable commit and ordered stream (Plane 1 → Plane 3 → Plane 2):** The Post Service commits `posts`, `post_idempotency`, and `post_outbox` in one ACID transaction on Ben's shard (`Shard 19`). Local CDC tails the WAL into Kafka partition `19` alongside `1-second` heartbeats, and every Recent-Post Index replica plus the hourly Snapshotter independently consumes all `256` partitions.

**(3) Feed request orchestration (Plane 1 → Plane 2):** Maya's `GET /v1/feed/home` or `/following` hits the stateless Feed Service, which loads her viewer record through the Leased Viewer Cache (failing closed on error).

**(4) Candidate merge and fallback (Plane 2):** The Feed Service sends Maya's `300` followed IDs and signed cursor to one sticky Recent-Post Index replica (merging `140 GB` of 7-day entries in ~50 µs), running Floor Fallback queries to Post DB shards only past `7 days`.

**(5) Home ranking and seen filtering (Plane 2):** For new Home sessions, the Feed Service fetches Recommendations in parallel (`150 ms` cap), filters `>48 h`, blocked, and Bloom-seen posts, scores `≤500` candidates (`52M` scores/s peak), saves up to `200` entries for `10 minutes`, and hydrates each page through Leased Post/Account Caches plus the `1-second` hot-post micro-cache before passing every post through the Visibility Gate (author + original author).

**(6) Multi-region graph fencing (Plane 3):** Graph writes commit synchronously across two regions under the `3-Region Consensus Lease`, fencing regional failover by `epoch` so confirmed blocks never revert.

### Summary of authoritative and derived stores

| Store | Role | Authority | Sharding / key | Consistency & durability | Rebuild / outage impact |
| --- | --- | --- | --- | --- | --- |
| Post DB (`256` logical shards) | `posts`, `post_idempotency`, `post_outbox` | Authoritative | `author_id`; PK `(author_id, post_id DESC)` | Sync across zones; async across regions | Affected shards fail writes & >7d reads; recent feeds keep serving |
| Graph DB (sharded SQL) | `users`, `following`, `blocks`, `blocked_by`, `mutes`, `graph_outbox` | Authoritative | `viewer_id`; PK `(user_id, target_id)` | Sync across zones and `2` regions; `epoch` fenced | Cache misses fail closed; existing cached reads obey lease |
| Recent-Post Index (`60` / `90` replicas) | `7 days` of 32-byte entries (`140 GB`/host) | Derived | Full copy per replica (or `author_id` sharded later) | Eventual (`<5 s`); per-partition heartbeats | Load hourly snapshot + Kafka replay (~8 min) |
| Post & Account Caches (`Redis`) | Post bodies, state, versions, profiles | Derived | `{post_id}` / `{account_id}` with Lua lease slot | Lease-guarded; home reads leader, remote clears via local CDC | Misses fall through to DB leader/local replica |
| Viewer Cache (`Redis`) | Per-viewer follows, blocks, mutes (`900 GB`) | Derived | `viewer:{user_id}:{epoch}` with Lua lease slot | Lease-guarded; reads Graph leader on miss | Fail closed if both cache and Graph DB unreachable |
| Ranked List Store (`Redis`) | `≤200` `(author, post, source)` per Home session (`212 GB`) | Derived | `list:{list_id}` (`10 min` TTL) | Ephemeral session order; visibility re-checked per page | Re-rank on miss, skipping Bloom-seen posts |
| Seen Filters (`Redis`) | `3` rolling daily Bloom filters/user (`810 GB`) | Derived | `seen:{user_id}:{day}` | Eventual (`~3%` combined FPR); Home only | Start empty; minor temporary repeats in Home |

---

## 12. Reliability, evolution, cost, and ownership

### Failure modes and operational runbook

| Observed symptom | First checks | Recovery and prevention |
| --- | --- | --- |
| New posts appear late | Check per-partition lag across every index replica, then CDC and Kafka partition lag. | If one replica lags, eject and replace it. If all replicas lag on one partition, repair that shard's CDC/Kafka path; existing posts continue serving. |
| Every index replica crashes on the same event | Inspect the failing Kafka offset, event schema, and latest index release version. | Roll back a bad index binary immediately. Otherwise quarantine the malformed event, skip it, repair via DB backfill or snapshot rebuild, and canary new releases on one replica first. |
| A deleted post still appears | Compare `version` in Post DB vs Post Cache, check regional CDC delay, and verify the `1 s` feed micro-cache TTL. | Re-run cache invalidation after the local replica applies the delete; audit for any code path writing to cache without a lease token. |
| A blocked account still appears | Inspect both shards' `blocks` / `blocked_by` versions, pending `202` outbox rows, Viewer Cache, and repost original-author checks. | Drain pending outbox jobs to complete both shards, invalidate both viewer caches, and confirm Viewer Cache misses read the Graph leader. |
| Following skips a post | Compare post mint time, commit time, index arrival time, and the cursor's `(replica_id, read_time)`. | Verify whether the post committed `>60 s` late (tune transaction abort threshold) or a failover bypassed `B.applied_through > A.read_time`. |
| Index latency spikes | Check `requests/s` and `author_lookups/s` per replica, recent un-warmed joins, and p99 GC/CPU. | Reduce Home candidate limits first, shed excess traffic, warm new replicas before joining, and never silently truncate Following without advancing the examined cursor. |
| Home quality degrades with zero HTTP errors | Inspect fallback counters (recommendations timeout, ranker timeout, index fallback) by model and app version. | Repair the timed-out downstream service; treat rising fallback rates as paging alerts. |

Run a synthetic canary account in every region that publishes on a fixed cadence and measures end-to-end time until appearance in a follower's feed. In addition, sample Following pages and shadow-compare returned IDs against a direct Post DB merge over a settled historical window using the same viewer record; this catches silent missing-post bugs that latency and error dashboards never show (accounting for concurrent deletes or privacy flips between the two reads).

### Growth stages and live migrations

Adopt each layer only when its measured operational trigger hits, keeping Snowflake post IDs and `Idempotency-Key` from Stage 1 so identifiers never require renumbering:

![Five-stage schematic growth staircase: Stage 1 single PostgreSQL LATERAL join upgrades past 50K lookups/s to Stage 2 outbox, CDC, Kafka, and full in-memory index; past 1 DB primary to Stage 3 sharded post and graph DBs with leased Redis caches; on ranking launch to Stage 4 Home ML ranker, 10-minute session lists, and 3 daily Bloom filters; and past 1 host RAM or global RPO to Stage 5 author-sharded index and 3-region fenced failover.](assets/read-heavy-feeds/13-growth-stages.svg)

1. **Stage 1 → 2 (Introduce recent-post index):** Deploy `post_outbox`, CDC, Kafka, and index replicas in shadow mode while SQL still serves live feeds. Diff index output against SQL merges across a settled window until every discrepancy is explained, then migrate viewers in small cohorts. Once live traffic moves off SQL, remember that the database can no longer survive `94M` lookups/s: roll back bad index releases to the *previous* index fleet (kept warm across one full peak), retaining SQL strictly for `>7-day` floor fallbacks and small audits.
2. **Stage 2 → 3 (Shard posts by author and graph by viewer):** Copy logical shards via logical replication, catch up replication lag, briefly pause writes to the source range, flip shard routing, and resume (clients retry paused publishes safely under `Idempotency-Key`). Add leased Redis caches beside the sharded stores.
3. **Stage 3 → 4 (Launch Home ranking):** Run the ranking funnel in shadow mode logging candidate scores without altering user feeds, then ramp live traffic from `1%` upward while keeping chronological Following as the automatic fallback.
4. **Stage 4 → 5 (Shard the index and expand globally):** Stand up the author-sharded index alongside the full-copy fleet, shadow-compare outputs, shift traffic gradually, and keep the old fleet fed until rollback is no longer needed. For each new region, seed post and graph replicas, build the local full index, and rehearse a full fenced epoch failover before homing users there.

### Cost model

| Component | Primary cost driver | At Pixie's scale | Main optimization lever |
| --- | --- | --- | --- |
| Recent-Post Index | Peak RPS (`8K/host`), follows/req, retention days | `60` hosts (`8.4 TB` 1-reg) · `90` (`12.6 TB` 3-reg) | Drop replies from index or shorten window; shard only when RAM/bootstrap forces it |
| Home Ranking | New lists/s × candidates × model cost | `104K` lists/s × `500` = `52M` scores/s | Stronger cheap pre-filter; shorter candidate count; cache session lists `10 min` |
| Redis Caches & Filters | Page loads, post size, DAU | `7.8M+` post reads/s; `900 GB` viewer; `810 GB` Bloom; `212 GB` lists | Compact binary records, hash-slot batching, `1 s` hot-post micro-cache |
| Post DB & Media | Daily posts, row size, media egress | `183 TB/yr` logical posts (`550 TB` 3×) + CDN | Tier old posts to cheaper storage; serve media from CDN |

```text
cost per 1,000 page loads = hourly cost of feed, index, ranking, and cache fleets
                            ÷ (page loads per hour ÷ 1,000)
```

Trimming the in-memory index from `7 days` to `2 days` cuts each replica from `140 GB` to `44 GB` (total fleet RAM drops from `8.4 TB` to `2.6 TB`). Because replica count is still bound by `8,000` requests/s per host, Pixie still needs `60` replicas: cutting retention saves RAM per host while increasing `>2-day` SQL fallback reads, so compare both bills before shrinking the window.

### Team boundaries

| Team | Owns | Service contract |
| --- | --- | --- |
| Posts | Post Service, `256` Post DB shards, idempotency, outbox, CDC, Post Cache | Retries return identical posts; per-author Kafka order holds; delete status propagates cleanly. |
| Social Graph | Graph Service, viewer-sharded Graph DB, dual-shard blocks, Viewer Cache | Viewer records reflect completed mutations; block `200` vs `202` state is explicit. |
| Index | Recent-Post Index fleet, Snapshotter, per-partition lag routing | `Recent(accounts, before, limit)` returns entries, `floor`, `replica_id`, `epoch`, `read_time`, `applied_through`. |
| Feed | Feed Service, cursors, Home session lists, fallbacks, final Visibility Gate | Every post returned to clients passes all four visibility checks regardless of source. |
| Recommendations & Ranking | Candidate generation, features, ML ranker, Bloom impression store | Responds inside `150 ms` / `350 ms` deadlines; never bypasses Feed visibility checks. |

Keeping the final Visibility Gate strictly inside the Feed team ensures that launching a new recommendation model or external content source can never accidentally expose a blocked, private, or deleted post.

### Key architectural trade-offs

| Chosen design | Viable alternative | Trigger to switch |
| --- | --- | --- |
| Full `7-day` index per replica | Author-sharded index (less RAM/host, more RPCs + tail latency) | 7-day index exceeds one server's RAM or bootstrap takes too long |
| Fail closed when viewer record is unreachable | Serve stale cached viewer record (higher uptime, block-leak risk) | Product policy explicitly tolerates bounded block staleness |
| Sync 2-region graph writes, async post replication | Sync 2-region post replication (slower publishes, lower write availability) | Product cannot lose even a few seconds of posts in a regional failure |
| Persist `200` ranked posts per `10-min` Home session | Re-rank small batches on every scroll (excluding already shown IDs) | Model must adapt in real time to likes/skips from the previous page |

---

## 13. Canonical prompts, quick reference, and check yourself

### Canonical interview variants

| Prompt | How Pixie adapts |
| --- | --- |
| X or Threads | Reposts and reply threads dominate; decide which replies enter feeds and group posts by conversation root ID. |
| Facebook News Feed | Merge posts from friends, groups, and pages; add custom-audience visibility checks alongside blocks and privacy. |
| Instagram | Photos and video dominate bandwidth and CDN work; ephemeral Stories require an expiry check on every read. |
| LinkedIn | A connection's like or comment creates a feed candidate; index engagement activities keyed by the acting connection. |
| Reddit | Index posts by community (`subreddit_id`) rather than author; ranking leans heavily on vote velocity and post age. |
| TikTok For You | Most items come from unfollowed accounts, making out-of-network retrieval and real-time session re-ranking primary over the follow index. |
| Notification inbox | Every item carries per-recipient read/unread state, making per-user stored timelines the right fit ([Notification System](10-notification-system.md)). |

### 90-second recap, key numbers, and interview pacing

Spoken summary: shard authoritative posts by `author_id` across `256` relational shards so publishing commits `posts`, `post_idempotency`, and `post_outbox` in one ACID transaction with a Snowflake `post_id`. CDC tails each shard's commit log into `256` Kafka partitions alongside `1-second` heartbeats. Every Recent-Post Index replica independently consumes all `256` partitions and keeps `7 days` of `32-byte` entries (`140 GB`) grouped by author in RAM, eliminating celebrity fan-out spikes (`Nova`'s `40M` followers require one in-memory append per replica, the same as `Ben`). On a read, the Feed Service loads Maya's viewer record from a viewer-sharded Graph DB via a leased Viewer Cache, merges her `300` followed authors on one sticky index replica via a k-way max-heap (`~50 µs`), and uses examined-post signed cursors, `B.applied_through > A.read_time` failover checks, and a `60-second` refresh overlap for late commits. For Home, it fetches recommendations in parallel (`150 ms` cap), filters `>48 h` and daily Bloom-seen posts, ranks `500` candidates, and saves `200` for `10 minutes`. Every page hydrates posts through lease-guarded caches (home reads leader, remote regions invalidate via local replica CDC) plus a `1-second` hot-post micro-cache, and checks visibility on *both* reposter and original author.

| Parameter | Value in this design |
| --- | --- |
| Traffic | `300M` DAU · `9B` pages/day (`104K/s` avg, `312K/s` peak) · `500M` posts/day (`5.8K/s` avg, `18K/s` peak) |
| Naive ceilings | `94M` DB author lookups/s · `10M` skewed push inserts/s (`0.05%` authors ≥100K drive `54%`) |
| Post DB & Kafka | `256` logical author shards (`183 TB/yr` logical, 1 copy) · `256` Kafka partitions + `1 s` heartbeats |
| Recent-Post Index | `3.5B` × `32 B` + map + slack = `140 GB`/host · `8K` req/s/host · `60` hosts (`8.4 TB` 1-reg) / `90` hosts (`12.6 TB` 3-reg) |
| Caches & Home | `7.8M` post reads/s · `900 GB` Viewer Cache · `104K` Home lists/s (`52M` scores/s, `212 GB` lists) · `810 GB` Bloom filters |
| Stored-timeline alt | `2.7M` active push inserts/s (`<100K` cutoff) · `800`-entry listpacks (`24 KB` slab) · `24 TB` replicated (`500M` MAU) |

Pacing a 45-minute interview (see [Interview and Foundation Layouts](../12-curriculum/05-interview-and-foundation-layouts.md) for a 60-minute variant):
1. **0–4 min:** Scope Following vs. Home, follow cap, 7-day freshness window, block/delete SLAs, and regional RPO.
2. **4–9 min:** Size `312K` reads/s, `18K` posts/s, `94M` naive lookups/s, skewed `10M/s` push fan-out, and `3.5B` 7-day posts.
3. **9–22 min:** Sketch the 5-component baseline, evolve to author-sharded Post DB + outbox/CDC/Kafka + `140 GB` Recent-Post Index + viewer-sharded Graph DB + Visibility Gate.
4. **22–41 min:** Pick two deep dives with the interviewer (index sizing & k-way merge, examined cursors & late-commit overlap, dual-shard blocks & lease-guarded deletes, Home ranking & Bloom filters, or hybrid stored-timeline races).
5. **41–45 min:** Recap trade-offs, failure modes, growth stages, cost levers, and team boundaries.

### Check yourself

Try answering before expanding each block.

1. Nova has `40 million` followers. How many index updates does her post trigger?
<details><summary>Answer</summary>One in-memory append per index replica, identical to Ben's post: `60` appends across a single 3-zone region (`90` across three regions), independent of follower count. Hydrating Nova's popular post can still overload one Post Cache key, which each Feed Server protects with a `1-second` in-process micro-cache and singleflight coalescing.</details>

2. Why does multiplying `500M` posts by `200` average followers drastically understate fanout-on-write load?
<details><summary>Answer</summary>It weights every account equally, whereas each post generates one insert per follower of its author. Grouping by follower tier yields `287B` inserts/day (`10M/s` at peak), with the `0.05%` of posts from authors above `100K` followers driving `54%` of all inserts.</details>

3. Maya follows Ben, who reposts Lee's `p903` as `p914`. Maya blocked Lee. Why must Pixie check both accounts?
<details><summary>Answer</summary>Checking only Ben lets `p914` pass because Maya follows Ben. Checking both the reposter and the original author catches Maya's block on Lee (and catches whether either account is muted, suspended, or became private after the repost).</details>

4. Replica B reports a newer `applied_through` timestamp than Replica A. Why is routing Maya's page 2 to Replica B still unsafe?
<details><summary>Answer</summary>A's `applied_through` reflects only its single slowest partition, so A may have served newer posts from faster partitions that B has not ingested yet. Stay sticky on A while healthy; on failover, route to B only once `B.applied_through > A.read_time + clock_skew_margin`.</details>

5. Priya's `p930` gets its Snowflake ID before Nova's `p931` yet commits `9 seconds` later. Why does a `post_id > p931` refresh miss `p930`?
<details><summary>Answer</summary>Because `p930 < p931`, querying strictly above `known_top = p931` stops before inspecting `p930`. A refresh must scan backward down to `timestamp(p931) - 60 seconds`, return `caught_up: true`, and let the app deduplicate by `post_id`. Transactions taking longer than `10 seconds` abort and re-mint a fresh ID so commits stay inside the overlap window.</details>

6. Why can a cache lease still write a deleted post back into Redis?
<details><summary>Answer</summary>A lease only rejects a reader whose miss occurred *before* invalidation. A brand-new miss arriving *after* invalidation receives a fresh valid lease, and if it reads a lagging database replica that has not applied the delete yet, it caches the old live copy. Home-region misses must read the Post DB leader; remote regions invalidate via local CDC tailing the replica their misses read.</details>

7. Why does Maya's block lock `users(lee)` on Lee's shard in the same transaction that removes Lee's follow?
<details><summary>Answer</summary>Because concurrent follow requests from Lee also lock `users(lee)` before checking blocks and inserting `following(lee, maya)`. Serializing on `users(lee)` ensures either the follow commits first and is immediately deleted by the block, or the block commits first and rejects the follow (`0` of `2` leaked follows vs `4` of `6` unlocked).</details>

8. Cutting the recent-post index from `7 days` to `2 days` shrinks each replica from `140 GB` to `44 GB`. Does the replica count drop?
<details><summary>Answer</summary>No, not if each replica remains capped at `8,000` requests/s: `312K` peak pages/s still requires `60` replicas in a 3-zone region (`2.6 TB` instead of `8.4 TB` RAM). It saves memory per server while pushing more pages onto SQL floor fallbacks.</details>

9. In a stored-timeline design, Sam follows Ben concurrently with Ben publishing `p912`. Why save Sam's follower row before copying Ben's old posts?
<details><summary>Answer</summary>If fan-out misses Sam, it read Ben's follower list before Sam's row committed. Because fan-out runs only after `p912` commits, `p912` is already committed when Sam's backfill reads the Post DB leader afterward, guaranteeing at least one path delivers `p912` (`0` of `20` missed; the sorted set deduplicates overlaps).</details>

10. When moving Nova from push to pull in a stored-timeline design, who switches first and why switch on a `post_id` instead of wall-clock time?
<details><summary>Answer</summary>Feed Servers switch first (removing any server that fails to confirm) so they read `recent:{nova}` from `start_post_id` onward before workers stop pushing. Switching workers on wall-clock time allows a delayed job for an older post (`< start_post_id`) to land only in `recent:{nova}` where Feed Servers do not look for IDs that old (`32` of `840` missed vs `0` of `840` switching on `start_post_id`).</details>

11. Why does Pixie use `created_at_ms` as the Redis sorted-set score instead of the Snowflake `post_id`?
<details><summary>Answer</summary>Redis stores sorted-set scores as IEEE-754 doubles, which lose integer precision above `2^53` (~`25 days` after a Snowflake epoch, with gaps of `256` near `2^60`), causing distinct posts to collide. Millisecond timestamps stay exact, and putting big-endian `post_id` first in the member breaks same-millisecond ties deterministically.</details>

12. When the recent-post index is sharded across `20` author shards, how do you compute the merged `floor`, and why can Following not skip one timed-out shard?
<details><summary>Answer</summary>Use `max(shard_floors)` across all `20` shards because posts older than any single shard's floor may be missing from that shard; fetch older posts from SQL. Following cannot omit a timed-out shard because advancing the examined cursor past that shard's range permanently skips its posts on subsequent pages.</details>

### Mistakes that cost points

- Estimating fanout-on-write with `posts × average followers` instead of bucketing by follower skew.
- Putting the visibility check only on the posting/reposting author and forgetting the original author of a repost.
- Advancing a pagination cursor using the last *shown* post instead of the last *examined* post (infinite loop over hidden stretches).
- Failing over a scrolling user to another index replica based only on `B.applied_through >= A.applied_through` rather than `A.read_time`.
- Refreshing with `post_id > known_top` and missing late-committing Snowflake IDs.
- Invalidating remote-region caches immediately on leader commit instead of via local replica CDC, letting leases cache stale replica reads.
- Storing Snowflake 64-bit IDs as JSON numbers or Redis sorted-set double scores (both break above `2^53`).
- Leaving Redis `zset-max-listpack-entries` at `128` for `800`-post stored timelines (`4×` memory blow-up).
- Treating the database as a live rollback target after the recent-post index takes over `94M` lookups/s.

### Related notes and references

- [Back-of-the-Envelope Estimation](../00-estimation/01-back-of-the-envelope-estimation.md) and [Number Sense for Scale](../00-estimation/02-number-sense-for-scale.md)
- [Indexes, Copies, and Caches](../03-data-modeling/02-indexes-copies-and-caches.md) and [Worked Key Designs](../03-data-modeling/04-worked-key-designs.md)
- [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md), [Multi-Region and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md), and [Unique ID Generation](../05-scaling-data/06-unique-id-generation.md)
- [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md) and [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md)
- [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md), [Pre-Signed URLs](../02-identity-and-access/08-presigned-urls.md), and [Bloom Filters](../09-specialized-structures/01-bloom-filters.md)
- [Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md), [Kafka Topics, Partitions, and the Log](../14-kafka/01-topics-partitions-and-the-log.md), and [Kafka Consumer Groups and Offsets](../14-kafka/03-consumer-groups-and-offsets.md)
- [Redis Memory Layout](../13-redis/03-how-a-key-is-stored-in-memory.md) and [Redis Replication and Failover](../13-redis/07-replication-and-failover.md)
- [Recommendation System](15-recommendation-system.md), [Counters and Analytics](13-counters-and-analytics.md), [Realtime Messaging](03-realtime-messaging.md), [Notification System](10-notification-system.md), [Object Storage](08-object-storage.md), and [Video Streaming](05-video-streaming.md)
- Nishtala et al., [Scaling Memcache at Facebook](https://www.usenix.org/system/files/conference/nsdi13/nsdi13-final170_update.pdf) (NSDI 2013): cache leases and stale-set prevention
- Silberstein et al., [Feeding Frenzy: Selectively Materializing Users' Event Feeds](https://sns.cs.princeton.edu/assets/papers/2010-sigmod-silberstein.pdf) (SIGMOD 2010): push-vs-pull cost ratio
- Facebook Engineering, [Serving Facebook Multifeed: Efficiency, Performance Gains Through Redesign](https://engineering.fb.com/2015/03/10/production-engineering/serving-facebook-multifeed-efficiency-performance-gains-through-redesign/) (2015)
- LinkedIn Engineering, [FollowFeed: LinkedIn's Feed Made Faster and Smarter](https://engineering.linkedin.com/blog/2016/03/followfeed--linkedin-s-feed-made-faster-and-smarter) (2016)
- X Engineering, [x-algorithm / Thunder](https://github.com/xai-org/x-algorithm/tree/main/thunder) (in-memory recent-post store and Home pipeline)
- Bluesky Engineering, [Imperfection](https://jazco.dev/2025/02/19/imperfection/) (2025)
- High Scalability, [The Architecture Twitter Uses to Deal with 150M Active Users](https://highscalability.com/the-architecture-twitter-uses-to-deal-with-150m-active-users/) (2013)
