# Worked Key Designs

Knowing the method is not the same as having used it. The three notes before this one give you a sequence: write the access patterns, pick a source of truth for each fact, choose the primary key, the partition key and the sort key, count what each copy costs, and decide consistency per pattern. Applying that sequence under time pressure is a separate skill, and the only way to get it is to have done it before.

Eight products follow. They were chosen because between them they cover the access shapes almost every system is built from: point reads at enormous scale, a hybrid feed, append-and-scan, metadata beside blobs, strongly consistent money, strongly consistent contention, a search projection, and short-lived counters that live in a cache on purpose.

Each one states the access patterns, the source of truth, the keys, the hot key and its mitigation, the consistency level per pattern, and the failure that actually happens in production. Read one, cover the page, and try to produce the keys yourself before reading the next.

## 1. URL shortener: point reads at scale

`POST /shorten(long_url) -> short_code`, then `GET /{short_code} -> redirect`, at roughly 100 reads per write, with redirect p99 under 50 ms.

The access patterns are lopsided, which is the whole character of the design:

- `GET url BY short_code`, at very high QPS
- `INSERT url(short_code, long_url, owner_id)`, at low QPS
- `LIST urls BY owner_id`, rarely, for the owner's dashboard

A relational database or a key-value store keyed by `short_code` owns the truth. At very high read rates the managed key-value store is simpler to operate than a fleet of read replicas, and the access pattern is a single-key read, so you give up nothing by choosing it.

```text
urls
  short_code   STRING  PK          -- base62 of a Snowflake, or random
  long_url     TEXT
  owner_id     ULID
  created_at   TIMESTAMP
  expires_at   TIMESTAMP NULL

owner_urls_idx (GSI)
  partition = owner_id
  sort      = created_at DESC
```

`short_code` is both the public identifier and the primary key, which goes against the usual advice to separate them, and here it is right: the code is the whole product. Generating it has two workable answers and one trap. Hashing the long URL is the trap, because hashes truncated to a short length collide, and two users shortening the same URL may legitimately need different codes for separate analytics. Base62 of a Snowflake is unique with no lookup, at up to 11 characters, since `62^11 ≈ 5.2 × 10^19` has to cover `2^63 ≈ 9.2 × 10^18`, and it reveals creation time. A random 7-character code gives `62^7 ≈ 3.5 × 10^12` possibilities, needs a uniqueness check on insert and a retry on collision, and reveals nothing.

Avoid sequential auto-increment codes entirely. They tell any visitor how many URLs you have ever created and let anyone walk every link you host.

Partition by hash of `short_code`, which has no skew by construction. Cache `code:v1:{short_code} -> long_url` with a long TTL, filled on read; at 100:1 reads to writes the cache serves nearly every redirect.

The hot key is one viral link taking 100,000 QPS. Serve it from the CDN, which can cache an HTTP redirect without touching your backend at all. Pick the status code deliberately, because it decides what you can measure: browsers cache a `301` permanently, so later clicks never reach you and your click analytics stop, while a `302` or `307` keeps every click visible and costs you the traffic.

Eventual consistency is fine throughout, because a redirect that is a second stale harms nobody.

The failure is the cache going down and handing the database the full read load. Either provision the database for that or add a small in-process LRU cache on each redirect server, so a cache outage degrades latency instead of failing requests.

Everything here was decided by one dominant read. The next design has two reads that want opposite things.

## 2. Follow graph and home timeline: the hybrid

Users follow each other in one direction, the home timeline shows the newest or highest-ranked posts from followed accounts, and a few accounts have 100 million followers. That last clause is the design.

- `GET tweet BY tweet_id`
- `LIST tweets BY author_id ORDER BY ts DESC`
- `LIST home_timeline(viewer_id) ORDER BY rank DESC LIMIT 50`
- `LIST followers(user_id)`, `LIST following(user_id)`
- `INSERT tweet`, `FOLLOW(a, b)`, `UNFOLLOW(a, b)`

Tweets and follow edges are the source of truth. A wide-column store suits tweets, which are appends followed by range scans inside a partition, and a key-value store suits edges.

```text
tweets                       (wide-column)
  partition = author_id
  sort      = (ts DESC, tweet_id)
  cols: text, media_ids, reply_to_id, ...

follow edges                 (two tables, on purpose)
  following:  partition = follower_id,  sort = followee_id
  followers:  partition = followee_id,  sort = follower_id

home_timeline                (cache, with durable backing)
  partition = viewer_id
  sort      = score DESC
  cols: tweet_id, author_id, reason
```

The edge is stored twice because each direction needs its own partition key, which is the many-to-many shape from [Access Patterns and Keys](01-access-patterns-and-keys.md) meeting a partitioned store. Without the `followers` table, "list the followers of this celebrity" is a query over every edge in the system. Tweet IDs are Snowflakes: sortable, and generated without coordination.

The timeline itself is the fan-out decision from [Indexes, Copies, and Caches](02-indexes-copies-and-caches.md), and here is where the numbers land. An author with 500 followers costs 500 timeline writes per post, which is cheap for a single-lookup read. An author with 100 million followers costs 100 million writes per post, and a celebrity posting four times an hour would dominate the write load of the entire system. So the design is a hybrid with an explicit threshold, somewhere around 10,000 followers: below it, fan out on write; above it, keep the post in the author's timeline and let the timeline builder merge those few accounts in at read time. The threshold is tuned from your write budget and your read latency budget, not taken from anyone's blog post.

Partitioning follows the reads: tweets by `author_id`, timelines by `viewer_id`, edges by whichever direction leads the key. All of an author's tweets land in one partition, which is exactly what "list tweets by author" needs.

The timeline tolerates a few seconds of lag. Follow and unfollow need read-your-writes for the person doing it, and a block or a privacy change has to apply on the very next read, which makes it one of the few strong requirements in a feed system.

The failure is the fan-out queue backing up during a spike, leaving timelines minutes behind. Set an SLO you can alert on, such as "posts visible to followers within 60 s at p99", and alert on consumer lag against it rather than on the queue depth. For the full design, see [Read-Heavy Feeds](../10-problems/02-read-heavy-feeds.md).

That design copies data forward to make reads cheap. The next one keeps a single ordered copy and lives or dies by its sort key.

## 3. Channel messages: append and scan

Channels with members. Append messages, page backwards, edit, delete, react, thread and search.

- `INSERT message into channel`
- `LIST messages WHERE channel_id = ? AND (ts, id) < cursor LIMIT 50`, scrolling back
- `LIST messages WHERE channel_id = ? AND ts > last_seen`, catching up on reconnect
- `LIST channels WHERE workspace_id = ? AND member_id = ?`
- `EDIT message`, `DELETE message`
- `SEARCH messages WHERE workspace_id = ? AND text MATCHES q`

A wide-column store owns the messages. The search index is a projection fed by change events.

```text
messages
  partition = (workspace_id, channel_id)
  sort      = (ts DESC, message_id)
  cols: sender_id, text, edited_at, deleted_at, thread_id, reactions{}

channel_members
  partition = (workspace_id, channel_id)
  sort      = user_id

user_channels                     -- reverse copy, for "my channels"
  partition = (workspace_id, user_id)
  sort      = channel_id

search_index (Elasticsearch)
  one document per message: workspace_id, channel_id, text, sender_id, ts
```

`(workspace_id, channel_id)` puts each channel in one partition, so paging is a single-partition read. On a hash-partitioned store the workspace's channels are spread across the cluster rather than stored together, and `workspace_id` is in the key to scope every access to one workspace and keep IDs unique within it. On a range-partitioned store the same prefix would also keep a workspace contiguous, which is the difference the earlier note warned about.

The sort key `(ts DESC, message_id)` carries its tie-breaker. In a busy channel two messages share a timestamp routinely, and without `message_id` the cursor has no stable order to continue from.

The hot key is `#general` in a 50,000-person workspace. Cache the last 100 messages per channel under `channel:last100:v1:{channel_id}`, updated on each send, so opening a channel is one cache read. Rate-limit sends per channel to bound both the write rate and the delivery fan-out. For genuinely enormous channels, add a time bucket, `partition = (workspace_id, channel_id, day_bucket)`, which bounds the partition at the cost of making "scroll back far enough" cross partitions.

Consistency splits by who is reading: read-your-writes for the sender, which means acknowledging only after the durable write, and eventual within about a second for everyone else. Search lags by seconds, and the UI should not imply otherwise.

The failure worth designing for is edits and deletes reaching search out of order. Apply an old "edit" after a "delete" and the message reappears in search results after a user deleted it. Keep a tombstone in the source, emit a `deleted` event, and make search updates idempotent and version-checked by writing each document with the source row's version as an external version, so the index rejects any update older than what it already holds. For delivery to connected clients, see [Realtime Messaging](../10-problems/03-realtime-messaging.md).

All three designs so far keep their data in a database. The next one cannot.

## 4. Video metadata and blobs: two stores, one key

Users upload videos of several gigabytes, the system transcodes them into several resolutions, and viewers stream them worldwide. Metadata covers title, description, owner, tags, view count and likes.

- `GET video metadata BY video_id`
- `LIST videos BY channel_id ORDER BY published_at DESC`
- `INCR view_count(video_id)`, very hot
- `STREAM video bytes`, served by the CDN and never by the database
- `SEARCH videos BY text, tags, filters`

The source of truth splits three ways by access shape: metadata in a relational or document store, bytes in an object store, and view counts in a sharded counter that is periodically folded into the metadata row.

```text
videos
  PK = video_id (Snowflake)
  channel_id, title, desc, tags[], status,
  master_s3_key, duration_s, created_at, published_at

renditions
  PK = (video_id, rendition)        -- 1080p, 720p, 480p, ...
  cols: s3_key, codec, bitrate, status

view_counts_sharded
  PK = (video_id, shard_id 0..63)
  cols: count

videos_by_channel (GSI)
  partition = channel_id, sort = published_at DESC

search_index (Elasticsearch)
  one document per video
```

The object path `s3://vids/{video_id}/{rendition}.mp4` embeds the database key, which is what links the two stores in both directions: a row locates its bytes, and an object path names the row that owns it.

Keep the binary out of the database. Video bytes in rows make backups, replication and restores slow and expensive, and they give up the parallel transfer an object store provides. Keep the original master upload permanently, because transcoding again from the master is far cheaper than asking creators to upload again.

The hot key is a viral video taking a million view events per second. `UPDATE videos SET views = views + 1` serializes on one row, and even 64 counter shards leave about 15,600 increments per second per shard, which is still a lot for one row. So buffer increments in memory per server or in a stream aggregated per second, and add batched totals to the shards, with an aggregator summing the shards every few seconds for display.

Consistency is strong for the owner's edits and approximate for views. The product states the contract: "1.2M views", a few seconds behind.

The failure is the aggregator falling behind and the visible count freezing. Alert on aggregator lag, and note that displaying a rounded value hides small delays for free. For the full designs, see [Video Streaming](../10-problems/05-video-streaming.md) and [Object Storage](../10-problems/08-object-storage.md).

Everything so far has tolerated staleness somewhere. The next two cannot tolerate it anywhere.

## 5. Payments: idempotency and a ledger

The system charges a card. Clients on bad networks retry the same request. A double charge is unacceptable, and every cent has to reconcile.

- `POST /charge` with `Idempotency-Key: K`: if `K` was seen, return the stored result, otherwise process
- `GET payment BY payment_id`
- `LIST payments BY customer_id ORDER BY ts DESC`
- `GET balance BY account_id`, which is derived

The source of truth has two parts, and keeping them separate is the design. `payments` is relational and transactional, and answers "what happened to this request?". `ledger_entries` is append-only, and is the accounting record that balances are derived from.

```text
payments
  payment_id        ULID PK
  idem_key          TEXT
  request_hash      BYTEA                       -- hash of the request parameters
  customer_id       ULID
  amount_cents      BIGINT
  currency          CHAR(3)
  status            ENUM('pending','succeeded','failed')
  result_json       JSONB
  created_at, updated_at
  UNIQUE (customer_id, idem_key)                -- the idempotency invariant

ledger_entries (append-only)
  entry_id    ULID PK
  account_id  ULID
  payment_id  ULID
  delta_cents BIGINT
  posted_at   TIMESTAMP
  type        ENUM(...)
  -- balance(account_id) = SUM(delta_cents)

accounts (snapshot for fast reads)
  account_id     PK
  balance_cents  -- derived from ledger_entries
  as_of_entry_id
```

`UNIQUE (customer_id, idem_key)` is the whole idempotency mechanism, and it has to be the constraint rather than a check in code. Application code that asks "have I seen this key?" and then inserts loses the race: two concurrent retries both pass the check and both insert. The constraint makes the database reject the second one, which is the pattern from [Consistency, Lifecycle, and Tenancy](03-consistency-lifecycle-and-tenancy.md).

Store a hash of the request parameters alongside the key, so that a retry arriving with the same key and different parameters gets an error instead of somebody else's stored result. Stripe's API behaves this way and prunes keys once they are at least 24 hours old, after which a reused key is a new request. Pick your own retention window and document it.

Partition both tables by `customer_id` or `account_id`, so one customer's history is one partition.

Do not cache money for decisions. A displayed balance can be cached if it carries its meaning with it: "this balance includes entries up to `entry_id = X`". Show pending transactions separately, because they are not in the balance yet.

The hot key is a marketplace platform account with millions of transactions a day. Give the largest accounts dedicated capacity and partition the ledger as `(account_id, year_month)`, so one account's history is bounded per partition.

Consistency is strong throughout. The idempotency check and the payment insert are one transaction, and ledger entries are durable before the response returns.

The failure that defines the design is crashing after the processor charged the card and before the result was saved. Write ahead, in this order:

1. In one transaction, insert the `pending` row, which claims the idempotency key.
2. Call the processor only if that insert succeeded, passing a processor-side idempotency key derived from `payment_id`.
3. On a retry, find the row by `idem_key`. If it is still `pending`, ask the processor for the outcome of that `payment_id`, or repeat the call with the same processor-side key, which the processor deduplicates, then write the final state.

The processor-side key is what makes step 3 safe. Without one, never call the processor a second time for the same payment.

The ledger is the source of truth and the balance is a projection, so reconciliation runs hourly comparing the stored balance against the sum of entries. The balance is never written directly: every change is a new entry. The moment code can write a balance, there are two sources of truth for the same number. See [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md).

Payments need strong consistency across rows that different customers rarely share. The next design needs it on rows that a hundred thousand people want at once.

## 6. Seat reservation: strong consistency under contention

A venue has fixed seats. Users view a seat map, hold a seat for five minutes, then pay. At sale start, 100,000 users compete for 10,000 seats, and each seat goes to exactly one buyer.

- `GET seat_map BY event_id`
- `RESERVE(event_id, seat_id, user_id, TTL = 5 min)`, which must be atomic
- `RELEASE(event_id, seat_id, user_id)`
- `PURCHASE(event_id, seat_id, user_id)`, converting the hold to a sale
- `LIST holds BY user_id`

The source of truth needs atomic conditional writes on the seat record: a relational database, or a strongly consistent key-value store such as Spanner or DynamoDB with conditional writes. The property is what matters here, not the product.

```text
seats
  PK = (event_id, seat_id)
  state          ENUM('available','held','sold')
  held_by        ULID NULL
  held_until     TIMESTAMP NULL
  sold_to        ULID NULL
  version        INT                  -- optimistic lock

holds (with TTL)
  PK = hold_id
  event_id, seat_id, user_id, expires_at
```

`(event_id, seat_id)` with `event_id` leading puts all of an event's seats together. For very large events, partition by `(event_id, section)` so load spreads while operations within a section stay local.

Cache the seat map's structure, meaning sections and layout, which never changes. Read live seat state from the source of truth every time. A cached "available" for a seat that sold five seconds ago sends a user into a checkout that is going to fail.

The hot key is the event itself at sale start, and the limit is contention on the same rows rather than raw throughput, which is why extra capacity does not help. Put a waiting room in front to admit users in batches, rate-limit per event, and make the hold a single conditional write that also handles expiry:

```sql
UPDATE seats
SET state = 'held', held_by = $user, held_until = now() + interval '5 minutes'
WHERE event_id = $event AND seat_id = $seat
  AND (state = 'available' OR (state = 'held' AND held_until < now()));
-- 1 row: the hold is yours.  0 rows: offer another seat.
```

The `held_until < now()` clause is there because the sweeper may not have run yet, and a seat whose hold expired two seconds ago must be sellable now.

Consistency is linearizable per seat. Analytics on top can be eventual.

The failure is a client crashing mid-hold, leaving the seat held until expiry. Two things together handle it: a sweeper that releases expired holds, and the expiry checks at both read time and write time shown above. Without the checks, a stalled sweeper blocks seats that are logically free; without the sweeper, `state` stays wrong in every report.

Redis is not the source of truth for seats, however fast it is. It can be the waiting-room queue or the throttle. Seat state belongs in a durable, replicated, transactional store. See [Scarce-Resource Reservation](../10-problems/07-scarce-resource-reservation.md).

The last two designs are the opposite case: one where the authoritative store cannot serve the query at all, and one where the cache is allowed to be the only copy.

## 7. Product search: a projection that must be rebuildable

100 million products, searched by keyword plus filters on category, price range, brand and rating, plus a sort, with p99 under 200 ms.

- `SEARCH(query_text, filters{}, sort, page) -> products[]`
- `GET product BY product_id`, after a click
- `LIST products BY seller_id`, for the seller dashboard

The source of truth and the search shape live in different stores, because no single store serves both well. Products live in a relational or document store, and a search engine holds a projection.

```text
products (Postgres or document store: source of truth)
  product_id ULID PK
  title, description, brand_id, category_id, price_cents, currency,
  inventory_status, attributes JSON, created_at, updated_at, version

product_search (Elasticsearch: projection)
  _id = product_id
  fields:
    title (analyzed), description (analyzed),
    brand_id (keyword), category_id (keyword),
    price_cents (numeric), rating (numeric), in_stock (bool),
    embedding (dense vector, if semantic search is in scope)
```

`product_id` links them: the search document's `_id` is the database primary key. Updates travel one way only. Write the database, emit `product_updated`, and let a consumer update the search document using `version`, so a slow older update cannot overwrite a newer one.

The search engine routes documents to shards by hashing `_id`, and you choose the number of primary shards from the index size. Elastic's guidance is shards of roughly 10 to 50 GB holding at most about 200 million documents each.

Cache the results of popular queries briefly under `q:v1:{hash(query + filters)}`, because a small set of queries is usually a large share of traffic, and cache product pages separately under `product:v1:{id}`. The hot key is a trending product on launch day, which the product-page cache handles, possibly with a short popular-products list held in application memory.

Search is eventual, with seconds of lag. The product page reads the source of truth, so a click from a stale result still shows current data.

The failures are indexing lag and indexing stopping. Alert when lag exceeds something like 60 s, and if indexing stops entirely, fall back to category listing pages served from the database until the projection is repaired.

Never treat the search index as the source of truth, because mapping changes, shard-count changes and engine upgrades all require a reindex, and a reindex needs a source. Make the rebuild plan part of the design: build a new index alongside the old one, validate it, switch the alias atomically, then delete the old index. See [Inverted Index](../09-specialized-structures/03-inverted-index.md) and [Search Autocomplete](../10-problems/06-search-autocomplete.md).

Every design so far has kept its truth in a durable store. The last one deliberately does not.

## 8. Rate limiter counters: the cache as the only copy

"At most 100 requests per minute per API key", across hundreds of thousands of keys, deciding in under a millisecond, with small inaccuracy acceptable.

- `CHECK_AND_INC(api_key, ts) -> allowed | denied`

Redis is the source of truth here, which contradicts the rule from the earlier notes, and the contradiction is deliberate and bounded: the data lives for a minute, and the product accepts losing it if Redis fails. That sentence is what makes the exception legitimate. Without it, this is the mistake the rule exists to prevent.

```text
rate_limit:{api_key}:{minute_bucket}    INT   (TTL = 2 minutes)
```

or, for a token bucket:

```text
rate_limit:{api_key}    HASH {tokens, last_refill_ts}
```

The key is the API key plus a time bucket for window algorithms, and the algorithm decides the key shape. A **fixed window** keeps one counter per key per minute and is the simplest thing that works, with a known flaw: a client can send 100 requests at 00:59.9 and 100 more at 01:00.1, so 200 requests land within 0.2 s while neither window is violated. A **sliding window** weights the previous window's count or keeps timestamps, smoothing that boundary for more state or computation. A **token bucket** allows a burst up to the bucket size and then refills at a steady rate, and is the common default for public API limits.

Partition by hash of `api_key`; Redis Cluster places each key in one of 16,384 hash slots. Keep each counter in a single key so the TTL expires the whole record together, and update it atomically with `INCR` plus `EXPIRE`, or with a Lua script for a token bucket.

The hot key is an abusive client sending millions of requests a minute. Keep a local counter in each server that syncs to Redis every N requests or every few milliseconds, accepting that the limit becomes approximate. Deny at the edge once a key is known to be over, with no Redis call at all. And spread the worst keys over several Redis keys or shards, summing on check.

Consistency is approximate and documented: "fixed one-minute windows, so a client can briefly reach twice the limit across a window boundary".

The failure is Redis being unavailable, and the answer is a product decision rather than a technical one. Fail open, allowing traffic and alerting, which suits read endpoints where blocking real users is worse than some abuse. Or fail closed, denying traffic, which suits login, payments and expensive writes where unlimited traffic is worse than errors. See [Distributed Rate Limiter](../10-problems/01-distributed-rate-limiter.md).

## 9. Twenty more, in compressed form

Say each of these out loud in one breath, in the form "PK is X, sort key is Y, partition by Z, index on W for pattern P, the hot key is V, consistency is C". The point is the speed, not the detail.

1. **Pastebin.** `pastes(paste_id PK, content_s3_key, created_at, expires_at, owner_id NULL)`. Views in `paste_views(paste_id, shard_id, count)`. `paste_id` is random base62. Partition by hash. Database TTL on `expires_at`.
2. **Nearby restaurants.** `restaurants(restaurant_id PK, name, geohash, lat, lng, ...)` with an index on `geohash`, or an S2 or H3 cell. Query the cell prefix and its neighbours. See [Geospatial Indexing](../09-specialized-structures/02-geospatial-indexing.md).
3. **Direct messages.** `messages(partition = conversation_id, sort = (ts, message_id))` with `conversation_id = sorted_concat(user_a, user_b)`. `user_conversations(partition = user_id, sort = last_ts DESC)` for the inbox.
4. **RSS reader.** `subscriptions(user_id, feed_id)`, `feed_items(partition = feed_id, sort = published_at DESC)`, `read_state(user_id, item_id, read_at)`. Merge at read time, because each user follows few feeds.
5. **Shopping cart.** `carts(partition = user_id, sort = item_id, qty, added_at)` with a TTL, and conditional updates on a `version` column for quantity changes.
6. **Hotel booking.** `room_inventory(hotel_id, date, room_type, count)` with a transactional conditional decrement per night, plus `reservations(reservation_id PK, hotel_id, room_type, check_in, check_out, user_id)`.
7. **IoT metrics.** `metrics(partition = (sensor_id, day_bucket), sort = ts, value)`, rolled up into `metrics_hourly` and `metrics_daily`, with raw data on a 30-day TTL.
8. **Notifications.** `notifications(notif_id PK, user_id, type, payload, status, scheduled_at)`, `notif_dedupe(user_id, dedupe_key)` unique, `user_notif_index(partition = user_id, sort = scheduled_at DESC)`. See [Notification System](../10-problems/10-notification-system.md).
9. **Comment threads.** `comments(partition = post_id, sort = comment_id)`. Materialized path for subtree reads, `parent_id` for one level at a time, chosen by the dominant read.
10. **Stock ticker.** The latest quote in Redis as `quote:{symbol}`, history in `ohlc(partition = (symbol, granularity), sort = ts)`. Strong for exchange writes, eventual for charts.
11. **MFA secrets.** `mfa(partition = user_id, sort = factor_type, secret_encrypted, status, created_at)`, encrypted at rest with per-tenant keys, with an audit record on every read and write.
12. **Crawler frontier.** `urls(url_hash PK, status, last_crawled_at, next_due_at)` with `url_hash = sha256(url)`, an index on `next_due_at`, and a per-host rate limit in Redis.
13. **Multiplayer match.** Live state in Redis as `match:{match_id}`; on completion, a summary row `matches(match_id PK, players[], outcome, started_at, ended_at)` in durable storage, with the tick log going to a stream for replays.
14. **Subscription billing.** `subscriptions(sub_id PK, customer_id, plan_id, status, current_period_end)` and `invoices(invoice_id PK, customer_id, period_start, period_end, amount, status)` with `UNIQUE (customer_id, period_start)`, plus a ledger for the money entries.
15. **Feature flags.** `flags(PK = (tenant_id, flag_name), default, rules JSON)` and `flag_overrides(PK = (tenant_id, user_id, flag_name), value)`. The cache key includes a revision number so a config change invalidates cleanly.
16. **Shared photo albums.** `albums(album_id PK, owner_id, ...)`, `photos(partition = album_id, sort = photo_id, s3_key)`, `album_shares(album_id, principal_id, role)`. Bytes and thumbnails in object storage under separate keys. Authorize every access.
17. **Cron at scale.** `jobs(job_id PK, owner_id, schedule, payload, next_run_at)` plus a due list `job_runs_due(partition = minute_bucket, sort = job_id)`, so the dispatcher reads one bucket per minute. Salt the bucket if one minute holds too many jobs.
18. **Audit log.** Append-only `audit(partition = (tenant_id, day_bucket), sort = (ts, audit_id))`, with indexes on `actor_id` and `resource_id` for "who touched X?". Long retention, cold storage after 90 days.
19. **Search history.** `search_history(partition = user_id, sort = query_hash, last_searched_at)`, upserted on each search and listed by `last_searched_at DESC` through an index. A small Redis sorted set per user also works.
20. **Lock service.** `lock:{resource} -> {owner, lease_until, token}`, acquired with set-if-not-exists and extended with heartbeats. Return an increasing fencing token with each grant, and have the protected resource reject writes carrying an older token. See [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md).

## What this does not solve

**The scope of an entry.** Each entry settles the data model: the access patterns, the source of truth, the keys and the consistency level per pattern. The request path, the deployment, the capacity plan and the operational story stay open, and the notes in `10-problems/` carry those through.

**The numbers.** The 10,000-follower threshold, the 64 counter shards and the 60-second indexing-lag alert follow from the traffic each example assumes. Your traffic produces different ones, so they are starting points to tune.

**Reuse on the next product.** The value of each design is the chain from the access pattern to the key, and the keys are the end of that chain. A product whose reads differ even slightly needs the chain run again, so keys recited without it produce the wrong model.

## Interview Use

These are the shapes interviewers reach for, so recognizing which one you are in is most of the speed advantage. A link shortener and a rate limiter are both "one key, enormous read rate" and diverge only on durability. A timeline and a search index are both "a projection that can be rebuilt" and diverge on who maintains it.

| Question | A good answer | What a staff answer adds |
|---|---|---|
| Design the data model for a URL shortener. | A table keyed by `short_code`, with a cache in front. | Chooses the code generation scheme with its trade-off, rejects hashing the URL and sequential codes with reasons, puts the viral link on the CDN, and picks the redirect status code by what it does to analytics. |
| How does the timeline scale to a celebrity? | Mentions fan-out on write and its cost. | Computes both write budgets, sets an explicit threshold, runs the hybrid, and names timeline lag with an SLO and the metric that catches it. |
| How do you prevent a double charge? | An idempotency key. | Puts a unique constraint underneath it, stores the request hash to reject mismatched retries, and sequences the processor call so a crash mid-charge is recoverable with a processor-side key. |
| 100,000 users want 10,000 seats. | A conditional write per seat. | Identifies contention rather than throughput as the limit, handles expired holds in the same conditional write, adds a waiting room, and refuses to put seat state in Redis. |
| Why not put search in Postgres? | Says a search engine is better at relevance. | Keeps Postgres as the source of truth, treats the index as a rebuildable projection with a versioned one-way update path, and names the alias swap as the rebuild mechanism. |

Mistakes that cost points: making the search index or the cache the only copy without the bounded justification the rate limiter has; fan-out on write with no threshold; an idempotency check in application code; caching live seat or balance state; and reciting keys without naming the access pattern that produced them.

## Quick Reference

```text
URL shortener      PK short_code (random base62 or base62 Snowflake)
                   cache + CDN; 301 kills analytics, 302/307 keeps them
timeline           tweets by author_id; edges stored twice; timeline by viewer_id
                   hybrid fan-out with a follower threshold
channel messages   partition (workspace_id, channel_id), sort (ts DESC, message_id)
                   tie-breaker mandatory; search updates version-checked
video              metadata in a database, bytes in object storage, path embeds the key
                   sharded counters + buffering; views are approximate, and stated
payments           UNIQUE (customer_id, idem_key) is the mechanism
                   append-only ledger; balance derived; never written directly
seats              PK (event_id, seat_id); one conditional write that also clears
                   expired holds; linearizable per seat; Redis is not the store
product search     Postgres owns it, Elasticsearch projects it, version-gated updates
                   rebuild = new index, validate, swap alias, delete old
rate limiter       Redis IS the source of truth, for one minute, by agreement
                   fixed window can double the limit across a boundary
                   decide fail-open or fail-closed per endpoint

the shapes
  point read at scale      cache + CDN, hot key is one item
  hybrid feed              threshold between write-time and read-time work
  append + range scan      partition by the container, sort by (ts, id)
  metadata + blobs         two stores, one key, bytes never in the database
  money                    constraint + append-only ledger + reconciliation
  contention               conditional write; contention, not throughput, is the limit
  search                   rebuildable projection, one-way versioned updates
  short-lived counters     the cache may own it, if you can state the loss
```

## Related Notes

- [Access Patterns and Keys](01-access-patterns-and-keys.md): the method these eight apply.
- [Indexes, Copies, and Caches](02-indexes-copies-and-caches.md): fan-out, projections and the cache contract used throughout.
- [Consistency, Lifecycle, and Tenancy](03-consistency-lifecycle-and-tenancy.md): the idempotency and conditional-write mechanisms behind designs 5 and 6.
- [Read-Heavy Feeds](../10-problems/02-read-heavy-feeds.md), [Scarce-Resource Reservation](../10-problems/07-scarce-resource-reservation.md), [Distributed Rate Limiter](../10-problems/01-distributed-rate-limiter.md): the full designs these sketches point at.
