# Counters, Top-K and Leaderboards

## 1. Interview trap

A photo on Pixie goes viral and reaches 50,000 views a second. Every view runs `UPDATE photos SET views = views + 1 WHERE id = 123`. The database has CPU to spare, yet those updates queue: each one needs the same row's lock, so they run one at a time. Requests for that photo hold database connections while they wait, the connection pool runs dry, and requests for every other photo start timing out. The same week, the ads team finds that clicks retried by flaky mobile networks were counted twice, and advertisers were billed for them.

The trap is to treat every number as one counter that each event updates. A counting system turns events, such as a view, a like or an ad click, into numbers people read: a photo's view count, the trending photos of the last hour, a creator's rank this week, an advertiser's bill. Recording an event is easy. The design work is in three places: a few keys receive a large share of the writes, events arrive twice or late, and different numbers need different accuracy.

## 2. Dominant invariant

Each event counts once in the number its reader trusts, and no single key's write rate limits the system. Four rules follow from it:

1. Every event is recorded durably, with an ID, before anything is counted. That event log is the source of truth, and every number is derived from it, so any number can be recomputed (section 8).
2. A hot key costs one write per window instead of one per event. The viral photo's 50,000 views a second become one row write a minute (section 12).
3. Each output is as accurate as its reader needs. A view count can lag ten seconds and drift slightly after a crash. An invoice counts every click exactly once after duplicates and fraud are removed (section 14).
4. A retry or a replay never inflates a number that matters. Outputs that need exactness are written per window with an overwrite, so writing the same window twice changes nothing (section 13).

## 3. Recognition signal

You're in this problem when the prompt has these features:

- Events arrive at a high rate: views, likes, clicks, plays, requests, votes.
- A few keys get most of the events, such as a viral photo, a popular video or a big advertiser.
- The answer is a number or a ranking computed from the events, and nobody reads the events themselves.
- Different readers need different accuracy: a display count can be approximate, and a bill can't.

Section 20 lists the prompts that fit and what each one changes.

---

## 4. Requirements

### Functional

- Record views, likes and ad clicks from the apps and the API.
- Show each photo's view and like counts, at most about 10 seconds old.
- Show trending photos: the 100 most viewed in the last hour, refreshed every minute.
- Show a weekly creator leaderboard: the top 100 creators by likes received, and any creator's own rank.
- Give advertisers a dashboard of clicks and spend per ad per minute, about a minute old.
- Produce daily invoices: exact clicks per ad per day, after duplicate and fraud filtering.
- Stop serving an ad once its daily budget is spent.

### Non-functional

- Ingest about 1 million events a second at peak without losing an acknowledged event.
- Never make a user's request wait for a count to update.
- Keep a hot key at 50,000 events a second from slowing any other key.
- Make billing counts exact, auditable, and reproducible from the raw events.
- Keep a count from going backwards on the user's screen.

### What not to build (S4)

- Fraud and bot detection models. The billing path consumes their verdicts as a filter. Section 15 supplies them one input, the IP addresses sending the most views, and the models belong to another team.
- A general analytics engine. Minute rollups go to an OLAP store such as Druid, Pinot or ClickHouse, which already answers slice-and-dice queries.
- Personalised or quality-ranked trending. Trending here is raw view counts. The discovery team ranks on top of it.
- Unique-viewer counts for every photo. Section 9 explains the cost and the cheaper options.
- The payment system. Invoices hand exact daily totals to the ledger, which is bucket B7.

---

## 5. Clarifying questions (S5)

Ask three or four of these, then commit. Each answer changes a specific part of the design.

| Question | What the answer changes |
| --- | --- |
| Which numbers must be exact, and which can be approximate? | Exact numbers, such as billed clicks, need deduplication by event ID, idempotent writes and a batch recount. Display counts can use plain increments and caches. Most designs end up with both paths. |
| What counts as a view: every load, one per user per day, or a minimum watch time? | Every load needs no state. One per user per day needs a set of every (user, photo) pair seen that day, the largest state in the system (section 9). |
| How fresh must each number be? | Seconds means a cache in front of a store fed by the stream. A minute means minute windows. A day means a batch job. |
| How skewed are the keys, and what is the peak rate on one key? | A single key at tens of thousands of events a second rules out updating one row per event (section 12). |
| Do you need ranks, or only the top N? | "Your rank among 50 million" needs an ordered structure such as a Redis sorted set. A top-100 list needs only counts and a final sort. |
| Which windows: all time, last hour, calendar week, per day in which timezone? | Each window kind is separate state, with its own reset or expiry. |
| Can a late or corrected event change a number already published? | Dashboards can re-emit a window. Invoices need versions and a cut-off, after which corrections go on the next invoice. |
| Do you need one global count across regions in real time? | Each region counts its own events, and a global view adds the regions' numbers, lagging by the replication delay. |

---

## 6. Sizing

Pixie has 300M daily users, each viewing about 100 photos a day.

```text
views       300 M users × 100           = 30 B/day ≈ 350 K/s average, ~1 M/s at peak
likes                                      1 B/day ≈  12 K/s
ad clicks                                300 M/day ≈ 3.5 K/s
the viral photo at peak                              50 K views/s, 5% of all traffic
```

One row can't take 50,000 updates a second. Each update holds the row's lock until its transaction commits, so updates to one row run one at a time. A commit that waits for the write-ahead log flush takes on the order of a millisecond, which puts one row at roughly a thousand updates a second. Batching commits raises that to a few thousand, still far short of 50,000. A store spreads writes to many different rows over its partitions, so total volume is easy to scale. Writes concentrated on one row are the problem.

The raw events have to be kept, because they are the source of truth:

```text
events      31.3 B/day × 150 bytes                ≈ 4.7 TB/day
Kafka       7 days × 3 replicas                   ≈ 100 TB of disk
archive     compressed about 5×                   ≈ 0.94 TB/day ≈ 340 TB/year
```

Billed clicks carry real money:

```text
300 M clicks/day × $0.40 average price            = $120 M/day billed
1% counted twice                                   = $1.2 M/day overbilled
```

A one-percent error in a view count goes unnoticed. The same error in clicks means refunds to every advertiser. So the design keeps two accuracy levels apart from the start.

Reads outnumber writes. Every photo shown in a feed displays its counts, so count reads run at several hundred thousand a second or more, and a 10-second cache in front of the counter store serves almost all of them.

---

## 7. Access patterns

| Pattern | Rate | Path | Notes |
| --- | --- | --- | --- |
| Record an event | ~1 M/s peak | app → API → Kafka | the API returns after Kafka acknowledges |
| Read a photo's counts | every photo shown | cache (10 s) → counter store | stale by seconds is fine |
| Update totals | per (photo, minute) | stage 2 → counter store | spread over many rows |
| Read trending | every home feed load | trending store | recomputed every minute |
| Read leaderboard, own rank | per page view | Redis `ZRANGE`, `ZREVRANK` | O(log N) per rank |
| Advertiser dashboard | per refresh | OLAP minute rollups | about a minute old |
| Budget check | every ad served | Redis spend counter, cached for seconds | must not wait for the stream |
| Daily invoice | once a day per advertiser | batch job over the archive | exact |

Recording and reading counts set the scale. Recording is about a million writes a second spread over many partitions. Reading is several hundred thousand a second, almost all served by the cache. Everything else runs per key per minute or less often.

---

## 8. Source of truth

```text
ViewEvent    { event_id, user_id, photo_id, creator_id, ts, region }
LikeEvent    { event_id, user_id, photo_id, creator_id, ts, op: like | unlike }
ClickEvent   { click_id, ad_id, advertiser_id, user_id, ts, price }
Like         { (user_id, photo_id) }                              the likes table
```

Views and clicks have no state of their own: a view happened, and the event log is the only record of it. So the log is their source of truth. Kafka keeps it for seven days, and object storage keeps it for years.

Likes are different, because a like is state a user can undo. The `Like` table, one row per (user, photo), is the source of truth. A like event is emitted only when the insert succeeds, and an unlike only when the delete succeeds, through an outbox or change data capture. A double tap can't produce two likes, because the second insert finds the row already there.

Every number in the next section is derived from these four and can be rebuilt by replaying the log or rerunning the batch job.

---

## 9. Derived views and their freshness

```text
PhotoCount   { photo_id → views, likes }
AdMinute     { (ad_id, minute, region) → clicks, spend }          overwritten per window
Trending     { minute → top 100 (photo_id, views in last hour) }
Leaderboard  { week → sorted set creator_id → likes }
Invoice      { (advertiser_id, day, version) → clicks, amount }   binding once issued
```

| Output | Freshness | Accuracy | Written by | When it can't be updated |
| --- | --- | --- | --- | --- |
| Photo totals | 10 s cache + up to 1 min window | rare overcount after a crash, repaired nightly | increment | show the last value; it is only stale |
| Trending | 1 min | exact over the stream's events | overwrite per minute | keep the previous list |
| Leaderboard | 1 min | exact, with batch markers | Lua batch | keep the previous scores |
| Ad minutes | 1 min | close; late events and fraud missing | overwrite per window | the dashboard shows the last minute |
| Invoices | 1 day | exact after dedup and fraud filters | batch | delay the invoice, never estimate it |

An issued invoice is the one derived record that is never rewritten. The advertiser has received it, so a correction becomes a new version.

Two parts of the system fail closed. If Kafka can't accept events, the API returns errors, because a click accepted without being recorded can never be billed or audited. If the batch job can't finish, the invoice waits. Every output in the table serves its last value when its input stops, and catches up when the input returns.

### Unique views

A "view" here is every load. If product defines a view as one per user per photo per day, the pipeline has to remember every (user, photo) pair seen that day and drop repeats. At 30 billion views a day, mostly distinct pairs, at 16 bytes per pair, that is about 480 GB of state, kept for a day. There are two cheaper definitions:

1. Drop repeats within 30 minutes, which treats a user reloading the same photo as one view. Thirty minutes of views is 625 million pairs, about 10 GB.
2. Count unique viewers only where someone reads them, such as a creator's dashboard, with a [HyperLogLog](../09-specialized-structures/05-hyperloglog.md) sketch per photo per day, which merges across days and regions.

---

## 10. Key design

Each key decides where load lands, so each one is chosen for a reason:

```text
Kafka "views", "likes"   key user_id      spreads a hot photo over every partition
Kafka "clicks"           key click_id     puts duplicates of a click on one task
stage 2 regroup          key photo_id     one task holds a photo's full count
                         key creator_id   for the leaderboard
                         key ad_id        for ad minutes
counter store            photo_id         {views, likes}
ad minutes               (ad_id, minute, region)      one row per window, overwritten
leaderboard              lb:{2026-W48}    a Redis sorted set, a new key each week
synchronous hot counter  rows #0 to #15 for one photo   only where a stream can't be used
```

Views are partitioned by user so that stage 1 never sees a photo's full traffic on one task. Stage 2 is keyed by photo, but by then each photo receives one partial count per stage 1 task per minute, so even the viral photo is a few dozen records a minute.

Clicks are keyed by click ID for a different reason. A retried click carries the same click ID, so it lands on the same task as the original, and that task can drop it with local state.

The counter store is a partitioned key-value store with atomic increments, such as DynamoDB, using `UpdateItem` with `ADD`, or Cassandra counter columns. Each spreads photos over its partitions by `photo_id`. Neither store's increment is idempotent: an increment retried after a timeout may add twice. That is acceptable for display totals and is the reason billed numbers are written differently (section 13).

---

## 11. Baseline architecture

![Apps and the API send events with IDs to Kafka (views and likes keyed by user, clicks by click ID). Stage 1 counts per partition in 1-minute windows and drops duplicate click IDs. Stage 2 regroups by photo, creator or ad and sums per key and minute, feeding four outputs: the counter store with a 10-second read cache, trending over the last 60 minutes, the weekly leaderboard in a Redis sorted set, and ad minutes for the advertiser dashboard. Kafka is copied to object storage, where a daily batch job deduplicates clicks exactly, applies final fraud verdicts and produces invoices, which are reconciled against the stream's ad minutes.](assets/counters-and-analytics/02-pipeline.svg)

Follow one view of photo 123:

1. The app sends the view with an event ID. The API writes it to the `views` topic, keyed by the viewer's user ID, and returns.
2. A stage 1 task adds it to its count for (photo 123, 14:03). When the minute's window closes, the task emits one record: photo 123 had 46,875 views on this task in that minute, about 780 a second.
3. Stage 2 receives that record, regrouped by photo, along with the other 63 tasks' partial counts for photo 123 at 14:03, and sums them: 50,000 × 60 = 3 million views in the minute.
4. Stage 2 adds 3 million to photo 123's total in the counter store and adds the minute to photo 123's last-hour count for trending. The minute's likes go to the creator's leaderboard score.
5. Readers see the new total when their cached copy expires, within 10 seconds.

A click takes the same path with two differences. Stage 1 drops it if its click ID was already seen, and stage 2 writes the ad's minute with an overwrite instead of an increment. Separately, Kafka is copied to object storage, and every night a batch job recounts each ad's clicks from the raw events.

The [stream processing note](../08-async/02-stream-processing.md#6-counting-and-ranking-across-partitions) covers the two-stage pattern in general.

### The 90-second version

Draw the figure above and say:

1. Every event goes to Kafka with an ID. The log is the source of truth: seven days in Kafka, years in object storage.
2. Stage 1 counts per partition per minute. Views are keyed by user, so a viral photo is spread over every task. Clicks are keyed by click ID, so a retried click is dropped.
3. Stage 2 regroups by the counted key and sums, so each key costs one write per minute however popular it is.
4. Display totals are increments behind a 10-second cache. Windowed outputs are overwritten per window, so a replay doesn't change them.
5. Invoices come from a daily batch over the archive with final fraud verdicts, reconciled against the stream every morning.
6. The access pattern that sets the design is a million event writes a second against several hundred thousand count reads. Two failure modes: the hot row, fixed by pre-aggregation, and double counting, fixed by IDs and overwrites. The usual mid-level mistake is keying the topic by photo.

---

## 12. Scaling bottleneck: growing from 10K users to 300M

![Phase 1 at 10K users: UPDATE per view in the request, which breaks at about 1,000 updates a second on a hot row and double counts retries. Phase 2 at 1M users: Redis INCR with a flush every 10 seconds, which loses 1 to 2 seconds on a crash, keeps no event history and still double counts. Phase 3 at 100M users: event log, two-stage stream and daily batch, limited by running in one region. Phase 4 at 300M users in 3 regions: each region counts and the global count is the sum, with other regions' counts seconds late.](assets/counters-and-analytics/07-phases.svg)

### Phase 1: 10K users, one database

The API runs the `UPDATE` in the same request that serves the photo. At 10K users the busiest photo gets a few views a second, and the row lock is never contended. Two things break as Pixie grows. A popular photo's row becomes the queue from section 1. And a client that times out and retries sends the view again, so the count goes up by two, which is harmless for views and wrong for anything billed.

### Phase 2: 1M users, counters in Redis

Pixie's first viral photo reaches 2,000 views a second, past what its row can take. The API now runs `INCR views:photo:123` in Redis, which executes commands one at a time on a single thread and handles on the order of 100,000 simple commands a second. A background job copies each changed counter to the database every 10 seconds. The hot row is gone, and the request no longer waits on the database. Three problems remain:

- A Redis machine crash loses about the last second or two of increments under the default `appendfsync everysec`, as the [Redis persistence note](../13-redis/05-persistence-rdb-and-aof.md) explains. That is acceptable for views and not for clicks.
- Nothing keeps the raw events. When product asks for "trending in the last hour" or "views by country", there is no history to compute them from, and a counting bug can't be repaired.
- Retries still double count, and one key still lives on one Redis shard, so a photo far hotter than 100,000 a second would saturate that shard.

### Phase 3: 100M users, an event log and a stream job

Every event now goes to Kafka first, with an ID assigned where it happens, and the two-stage job from section 11 computes every number from the log. A new number, such as views by country, is a new sink of the same job, and a counting bug is fixed by replaying.

### Phase 4: 300M users in three regions

Each region runs its own Kafka and stream job and counts its own events. Stage 2 in each region writes that region's numbers: a regional total per photo, and ad minutes keyed by (ad, minute, region) with an overwrite. A global count adds the three regions' numbers, and a region sees the other regions' numbers a few seconds late. The archive replicates to one bucket, and the daily billing job reads every region's events from it.

### The hot key on the write side

![Left: 50,000 UPDATEs a second queue for photo 123's row lock, which commits about 1,000 a second, so 49,000 a second join the queue. Right: the views go to the event log, 64 tasks each count about 780 a second, send 64 partial counts a minute, and the row gets one write a minute.](assets/counters-and-analytics/01-hot-row.svg)

The left side of the figure is Phase 1, and the right side is Phase 3. The viral photo's 50,000 views a second are spread over 64 stage 1 tasks, about 780 a second each, because views are partitioned by user. Each task counts in memory and emits one partial count per minute. Stage 2 receives 64 records a minute for photo 123 and makes one write.

This is **pre-aggregation**: count close to the source, then send one number per key per window. It removes the hot key wherever a delay of one window is acceptable. It also limits stage 2's load to the number of stage 1 tasks: a photo with ten times more views still sends 64 records a minute.

Pre-aggregation doesn't reduce the write rate much for the long tail. A photo with one view a minute still costs one write a minute. Those writes land on millions of different rows, and the store spreads them over its partitions.

Some counts can't wait for a stream window. A counter that must be durable inside the request can be split: keep 16 rows for photo 123's count, have each update pick one at random, and read the count as the sum of the 16. Each row takes a sixteenth of the updates, so its lock queue is a sixteenth as long. The read becomes 16 lookups, which the cache absorbs.

| Approach | Fits when | Costs |
| --- | --- | --- |
| Pre-aggregate in the stream | A delay of one window is acceptable | The window's delay; a stream job to run |
| Split counter rows | The write must be durable in the request | N reads per count; choosing N per key |
| Redis `INCR` | Seconds of loss on a crash are acceptable | Durability; one key still lives on one shard |

Pixie pre-aggregates views and leaderboard scores. When a user taps Like, the app adds one to the count it already shows. The durable fact is the row in the `Like` table, and the count catches up through the stream.

### The hot key on the read side

Every reader of the viral photo asks for the same count, and a cache cluster stores each key on one node. A million readers a second asking for `count:photo:123` would all reach that one node. Two fixes, often used together:

1. Each API server keeps the hottest counts in its own memory for a second or two. Reads for the viral photo then cost one cache request per server per second.
2. The cache stores several copies of a hot key, such as `count:photo:123#0` to `#7`, on different nodes, and each reader picks one at random.

A count a second old is still within the 10-second freshness target. The [caching note](../07-read-path/01-caching-and-read-scaling.md#10-hot-keys) covers hot keys in a cache in general.

<details><summary>Check yourself: why are views partitioned by user_id and not photo_id in Kafka?</summary>Partitioning by photo would send all 50,000 views a second of the viral photo to one partition and one stage 1 task, recreating the hot key inside the stream. Partitioning by user spreads them over every partition, and stage 1's partial counts limit what stage 2 receives per photo.</details>
<details><summary>Check yourself: the viral photo gets 10 times more views. How much more load does stage 2 see for it?</summary>None. Stage 2 receives one partial count per stage 1 task per minute for the photo, 64 records a minute, however many views there are. Only stage 1's total load grows, and it is spread over every task.</details>

---

## 13. Counting each event once

![Top: App, API, Kafka, stream job and store in a row, with three points where a click can arrive twice: a lost response makes the app retry (fixed by a click_id made before the first try and dropped by stage 1), the producer retries a write that succeeded (fixed by Kafka's idempotent producer), and the job restarts and re-emits closed windows (fixed by overwriting each window's row). Bottom: window (ad 7, 14:03) closes with 412 clicks and is replayed. The increment row goes 0, 412, 824. The overwrite row goes 0, 412, 412.](assets/counters-and-analytics/03-duplicates-and-replay.svg)

### Where duplicates come from

The top of the figure marks the three places an event can arrive twice:

1. The app sends a click, the API writes it to Kafka, and the response is lost. The app retries, and Kafka gets the click a second time.
2. The API's Kafka producer retries a write that had succeeded. Kafka's idempotent producer, on by default since Kafka 3.0, drops these using a producer ID and sequence numbers.
3. The stream job crashes and restarts from its last checkpoint. Every window it emitted after that checkpoint is emitted again.

The first case needs an ID created before the first attempt. The click handler generates a `click_id` when the user clicks, and the retry reuses it. Stage 1 keeps the click IDs it has seen in the last 24 hours in its keyed state and drops repeats. At 300 million clicks a day and about 50 bytes per entry, that is roughly 15 GB of state, spread over the stage 1 tasks and kept on local disk by RocksDB.

### Overwrite per window instead of incrementing

The third case depends on how stage 2 writes. The bottom of the figure follows ad 7's 14:03 window, which closes with 412 clicks. The job writes it, crashes, and replays it:

```text
increment sink:   clicks[ad 7] += 412            replay → += 412 again → 824
overwrite sink:   clicks[(ad 7, 14:03)] = 412    replay → = 412        → 412
```

The increment changes the stored value every time it runs. The overwrite sets the window's row to the window's count, so running it twice leaves the same value. Flink's checkpoints make the job's own state exact after a restart, but only an idempotent write makes the output exact. Ad minutes are written this way in every region.

Photo totals use increments, because a total spans all time and can't be rewritten per window cheaply. A replay re-sends every window that closed after the last checkpoint. With 1-minute windows and 30-second checkpoints, that is usually one window, so the viral photo's total jumps by a full minute of views, 3 million. For a display count that is tolerable. A nightly job overwrites the totals of every photo that had events that day with the batch recount, so the error doesn't accumulate.

### Late events

A phone that was offline uploads views and clicks hours later. The stream job closes a minute's window when its watermark passes the end of the minute plus 2 minutes. It then accepts late events for another hour and re-emits the corrected window, which the overwrite sink applies safely. Events later than that go to a side output. Trending ignores them, totals add them as increments, and billing doesn't need them, because the batch job reads every event in the archive. The watermark mechanics are in the [stream processing note](../08-async/02-stream-processing.md).

<details><summary>Check yourself: the job crashes and replays five minutes. Which outputs end up wrong?</summary>Only photo totals and anything else written by increment. Ad minutes and trending minutes are overwritten per window, so the replay writes the same values, and leaderboard batches are skipped by their markers. The nightly recount repairs the totals.</details>

---

## 14. Display counts and billed counts

### Two paths

Display counts and billed counts come from the same events and need different guarantees:

| | Display counts | Billed clicks |
| --- | --- | --- |
| Reader | everyone viewing a photo | an advertiser and their finance team |
| Freshness | 10 seconds | dashboard a minute, invoice a day |
| Error tolerated | an overcount after a crash, until the nightly repair | none after filtering |
| Written by | stage 2, increments | stage 2 for the dashboard, batch for the invoice |
| Repaired by | nightly overwrite from the batch | not needed: the batch is the answer |

A design with a fast approximate path and a slow exact path, each serving the reader who needs it, is called the **Lambda architecture**. The alternative, **Kappa**, keeps only the stream and recomputes a past result by replaying the log through the same job. The trade-off has three parts:

1. Kappa has one implementation of the counting logic, where Lambda has two that must agree.
2. Kappa needs the log kept for as long as you might recompute. Pixie keeps Kafka for seven days, so recomputing a past month means reading the archive anyway.
3. An invoice is computed once a day from a fixed set of events, and fraud verdicts arrive hours after the click. A daily batch over the archive matches that schedule.

Pixie uses the stream for display counts, the dashboard and trending, and a batch for invoices.

### Reconciliation

Every morning, a job compares each ad's batch total for yesterday with the sum of the stream's ad minutes. Some difference is expected, because the batch includes very late events and the final fraud verdicts. A difference above 0.1% for any advertiser raises an alert, because it means a duplicate path, a dropped partition or a filter that one side applies and the other doesn't.

> [!NOTE]
> Until 2015, YouTube froze a new video's view count at about 301 while it verified the views, then jumped to the verified number. Every viewer could see the gap between the fast count and the verified one.

### Budget pacing

![Spend against time for a $1,000 budget at $20 a second. Both lines rise together and cross the budget at 50 seconds. Pacing on the stream's ad minutes, a minute late, keeps serving until 110 seconds and spends $2,200. Pacing on a Redis counter a few seconds old stops at 49 seconds with $980 spent.](assets/counters-and-analytics/06-pacing.svg)

An advertiser with a $1,000 daily budget expects the ad to stop near $1,000. At 50 clicks a second and $0.40 a click, the ad spends $20 a second and reaches the budget in 50 seconds. Pacing on the stream's ad minutes learns this a minute late, so the ad keeps serving until about 110 seconds and spends $2,200.

So pacing uses the Phase 2 design. The click handler that records each click also adds its price to a per-ad spend counter in Redis, as an integer number of micro-dollars: `INCRBY spend:ad:7 400000` for a $0.40 click. Repeated floating-point additions drift, and money must add up exactly. Ad servers read the counter, cached for a few seconds, before serving the ad, and stop a little below the budget. A Redis crash loses a second or two of spend, which only moves the moment the ad stops. Pacing decides when to stop showing an ad, and the invoice later decides what is billed.

<details><summary>Check yourself: why not bill directly from the stream's ad minutes?</summary>Fraud verdicts arrive hours after a click, some events arrive later than the stream's allowed lateness, and the stream's results depend on every component having worked. The batch job reads the immutable archive with final verdicts and can be rerun to produce the same invoice, which is what an audit needs.</details>

---

## 15. Trending photos

![Left: photo 88 on stage 2 task 5 when 14:04 closes. Its minute counts run from 13:04 (40) to 14:03 (305). The 13:04 count is dropped and the 14:04 count, 310, is added: sum = 6,410 + 310 − 40 = 6,680. Right: 64 tasks each send a local top 100, which merge into the global top 100.](assets/counters-and-analytics/04-trending-window.svg)

Trending shows the 100 photos with the most views in the last 60 minutes, refreshed every minute. It works in three steps:

1. Each stage 2 task keeps, for every photo it owns that had views in the last hour, the last 60 per-minute counts and their sum.
2. When a minute closes, the task adds the new minute to each sum and subtracts the minute that left the window. For photo 88 in the figure, that is 6,410 + 310 − 40 = 6,680.
3. The task picks its top 100 by sum, and a final step merges the 64 tasks' lists and keeps the top 100.

The merge is exact because stage 2 is partitioned by photo. Each photo's full count is on one task, so a photo in the global top 100 is in its own task's top 100. Merging lists from stage 1 would be wrong: a photo that is 101st on every partition can be first overall. The [Count-Min note](../09-specialized-structures/06-count-min-sketch.md#heavy-hitters-across-servers) works that case.

The state fits. Assume the hour's 1.25 billion views touch 200 million different photos. A counter per photo per minute is 200 million × 60 × 4 bytes = 48 GB at most, about 750 MB per task over 64 tasks, and less in practice, because most photos have views in only a few minutes.

A sketch isn't needed here, because the number of photos is bounded and the counts fit. A sketch fits where keys are unbounded. Pixie's fraud team wants the IP addresses sending the most views per minute, and an attacker controls how many IP addresses appear. Each API server keeps a per-minute Count-Min sketch of views by IP with a list of candidates above a threshold, as the [Count-Min note's pipeline](../09-specialized-structures/06-count-min-sketch.md#8-where-it-sits-in-a-design) describes, and ships them to the fraud team.

<details><summary>Check yourself: trending uses minute windows. Why not merge each minute's top 100 into the hour's top 100?</summary>A photo can be 150th in every minute and still lead the hour, the same failure as merging each server's local list. Summing each photo's last 60 minutes and ranking the sums avoids it.</details>

---

## 16. The weekly leaderboard

![Left: stage 2's batch for task 7 at 14:03 holds creator:42 +12, creator:9 −1 and creator:77 +3. A Lua script sets the marker applied:…:7:14:03 with NX, then runs ZINCRBY for each. The first run changes 3 scores; a replay finds the marker and changes nothing. Right: the rank of a creator with 9,130 likes across four shards. ZCOUNT (9130 +inf returns 1,204, 988, 1,311 and 1,097, a total of 4,600 higher scores, so the rank is 4,601.](assets/counters-and-analytics/05-leaderboard.svg)

The leaderboard ranks 50 million creators by likes received this week. It needs two reads: the top 100, and "your rank" for any creator.

A Redis sorted set does both. Stage 2 regroups like events by creator and emits each creator's net likes per minute, likes minus unlikes. The deltas go into `lb:{2026-W48}` with `ZINCRBY`, and a negative delta lowers the score. Next week starts a new key, and the old one expires after a month.

- The top 100 is `ZRANGE lb:{2026-W48} 0 99 REV WITHSCORES`.
- A creator's rank is `ZREVRANK` plus one. It is O(log N) because each skiplist link records how many members it skips, as the [Redis memory note](../13-redis/03-how-a-key-is-stored-in-memory.md) shows.

At roughly 100 to 150 bytes per member, 50 million creators take about 5 to 7.5 GB, which fits on one Redis node with replicas for reads.

`ZINCRBY` is an increment, so a replayed minute would add the deltas twice. Each stage 2 task sends its minute's deltas as one batch with an ID, (task, minute), and a Lua script applies the batch only if the ID is new:

```lua
-- KEYS[1] = lb:{2026-W48}   KEYS[2] = applied:{2026-W48}:<task>:<minute>
-- ARGV = creator, delta, creator, delta, ...
if redis.call('SET', KEYS[2], 1, 'NX', 'EX', 86400) then
  for i = 1, #ARGV, 2 do
    redis.call('ZINCRBY', KEYS[1], ARGV[i + 1], ARGV[i])
  end
end
```

The `{2026-W48}` hash tag puts both keys in the same slot, which Redis Cluster requires for a script that touches both. A replayed batch finds its marker and changes nothing.

If the leaderboard outgrows one node, shard it by creator:

1. The global top 100 is the merge of each shard's top 100. It is exact because each creator's whole score is on one shard.
2. A creator's global rank is one plus the number of creators with a higher score. Count them on each shard with `ZCOUNT key (9130 +inf` for a score of 9,130, and add the shards' counts. In the figure, 1,204 + 988 + 1,311 + 1,097 = 4,600 higher scores, so the rank is 4,601. Each count is O(log N) on its shard.

<details><summary>Check yourself: why can the sharded leaderboard merge each shard's top 100, when section 15 warns against merging local top lists?</summary>The warning applies when a key's count is split across the lists. Here each creator's whole score lives on one shard, the same reason trending's merge on the photo-keyed stage is exact.</details>

---

## 17. Failure modes

Each incident is named by the symptom you'd see first.

### Requests time out for every photo when one goes viral

Signal: database CPU is low, lock waits and connection-pool waits climb, and the slow queries all update one row.

<details><summary>Cause and fix</summary>Every view updates the same row, and updates to one row run one at a time under its lock. Requests holding connections while they wait exhaust the pool for everyone. Move views to the event log and pre-aggregate per minute (section 12). For a counter that must be written in the request, split it over N rows.</details>

### One stage 1 partition lags while the others are idle

Signal: consumer lag grows on a single partition, and its task's CPU is at 100%.

<details><summary>Cause and fix</summary>The topic is keyed by photo, so the viral photo's events all land on one partition. Key views by user so hot photos spread out, and regroup by photo only after stage 1 has reduced each photo to one partial count per task per minute (section 10).</details>

### One cache node is saturated while the others are idle

Signal: a single node in the cache cluster hits its network or CPU limit, and its slow responses all serve the same key.

<details><summary>Cause and fix</summary>The viral photo's count is one cache key, and every reader asks for it. Keep the hottest counts in each API server's memory for a second or two, or store several copies of the key on different nodes and pick one at random (section 12).</details>

### A photo's count jumps by millions after a deploy

Signal: right after the stream job restarted, several popular photos show a sudden rise that no traffic graph explains. The viral photo jumped by about 3 million.

<details><summary>Cause and fix</summary>The job restarted from its last checkpoint and re-sent the window that closed after it, and photo totals are written by increment, so the viral photo gained one more minute of views. The nightly recount overwrites the totals. If the jump is visible enough to matter, write totals as per-hour rows with an overwrite and sum them on read (section 13).</details>

### Ad invoices are 2% lower than the dashboard

Signal: the morning reconciliation alerts for many advertisers at once, always in the same direction.

<details><summary>Cause and fix</summary>A difference in one direction across many advertisers means a rule that one path applies and the other doesn't. The usual causes are a fraud filter the batch applies and the stream doesn't, or a duplicate path that one side deduplicates and the other doesn't. Compare the two paths' click IDs for one ad and one hour to find the set that differs (section 14).</details>

### The trending list misses a photo that leads overall

Signal: a batch query shows a photo with the most views in the hour, and it never appears on the trending list.

<details><summary>Cause and fix</summary>Trending merges local top-100 lists from a stage that isn't partitioned by photo, or merges per-minute top lists into an hour. Rank each photo's summed last-hour count on the stage keyed by photo (section 15).</details>

### A photo's count goes down when the user refreshes

Signal: users report a count of 1,204 that becomes 1,198 on refresh.

<details><summary>Cause and fix</summary>Two cache copies hold values of different ages, and the refresh hit the older one. Have the app keep the largest count it has shown for each photo and never display a smaller one. Unlikes can lower a like count for real, so apply the rule to views only.</details>

### Every window stops updating

Signal: dashboards are flat at the same minute across all ads and photos, and no errors are logged.

<details><summary>Cause and fix</summary>The watermark is stuck. A partition with no events holds back the watermark for the whole job, so no window closes. Enable idle-source detection, such as <code>withIdleness</code> in Flink, as the stream processing note describes.</details>

---

## 18. What this does not solve

- Exact display counts. A view count can overcount after a crash until the nightly repair, and it lags by up to a minute plus the cache.
- Unique viewers for every photo. Section 9 gives the cost and the cheaper definitions.
- Fake engagement. The pipeline counts what arrives. Bots that view or click are removed only by the fraud verdicts the billing path applies, and display counts include them until a separate cleanup.
- Instant global counts. Each region sees the other regions' numbers a few seconds late.
- Restating an issued invoice. Corrections become a new invoice version, and a cut-off date decides which events can still change an invoice.
- Deleting a user's history cheaply. The archive keeps user IDs for years. An erasure request means rewriting every archive file that contains the user, unless events store a pseudonymous ID from the start and the key that maps it back to the user is deleted on request. Click records needed for billing disputes and audits have their own retention period, which legal sets.

---

## 19. Staff-level tradeoffs

| Question an interviewer asks | A good answer | What a staff answer adds |
| --- | --- | --- |
| Why not `UPDATE ... SET views = views + 1`? | It doesn't scale. | Updates to one row run one at a time under its lock, about a thousand a second; the viral photo needs 50,000. Spread writes scale by partitioning; one row doesn't (section 6). |
| How do you handle the hot key? | Shard the counter. | Pre-aggregate in the stream so the store gets one write per minute, with Kafka keyed by user so no partition is hot. Split rows only for counters written in the request, and cache hot reads in each API server (section 12). |
| How do you avoid double counting? | Deduplicate. | Three sources, three fixes: an ID made before the first attempt for client retries, Kafka's idempotent producer for producer retries, and overwrite-per-window sinks for stream replays (section 13). |
| Lambda or Kappa? | Kappa is simpler. | Display counts come from the stream; invoices come from a daily batch over the archive, because fraud verdicts are late and an audit needs a rerunnable answer. Reconcile the two daily (section 14). |
| How do you get trending? | A heap of the top K. | Rank on the stage keyed by photo, where local top lists merge exactly. Exact counts fit at this scale; keep sketches for unbounded keys such as IPs (section 15). |
| What is a creator's rank among 50 million? | Sort them. | A Redis sorted set: `ZREVRANK` in O(log N), about 5 to 7.5 GB, idempotent batches through a Lua script, and `ZCOUNT` summed over shards if it outgrows one node (section 16). |
| What breaks first at 10×? | The database. | Ingest and the counter store scale by partitions. The click dedup state grows to about 150 GB and the nightly batch to about 10 TB, and the invoice deadline doesn't move (sections 13 and 14). |

### Migration playbook (S1)

Pixie starts from Phase 1's `UPDATE` in the request and reaches the stream design without a pause:

1. Emit events alongside the old update. The API writes each view and click to Kafka with an ID and keeps running the `UPDATE`. Nothing reads the events yet. This is the only step that changes the request path.
2. Archive the log to object storage from day one. Every later step can then be checked against, or rebuilt from, the raw events.
3. Run the stream job in shadow. It writes to new tables that nothing reads.
4. Compare increases, not totals. The old column holds years of counts and the new tables only days, so compare each photo's increase over a day in the old column with the stream's count for the same day. Retries in the old path explain a small gap.
5. Cut display reads over. Set each new total to the old column's value at a cutover time, then add only stream counts for events after that time. A few seconds of events near the cutover may count twice or not at all, which display counts tolerate. Then stop the `UPDATE`.
6. Add new outputs as new sinks. Trending and the leaderboard read the same job's output and change nothing upstream.
7. Run batch invoices in parallel with the old billing for a full billing cycle, reconcile every advertiser, and switch at a month boundary. Billing moves last, because it is the one output where a cutover gap costs money.

### Cost model (S2)

| Item | Driver | Size at 300M users |
| --- | --- | --- |
| Kafka | events/day × bytes × days kept × replicas | about 100 TB of disk |
| Archive | compressed events kept for years | about 340 TB a year; at $23 per TB-month, about $8,000 a month by the end of year one |
| Stream compute | events/s, state size | about 1 M events/s at peak; 15 GB of click state; up to 48 GB of trending state |
| Counter store | photos × bytes per row | 20 B photos × ~50 B ≈ 1 TB, spread writes |
| Redis | leaderboard members, spend counters | 5 to 7.5 GB per weekly key |
| Batch | archive scanned per day | about 1 TB compressed per nightly run |

Kafka and the archive grow with event size, so the event schema is the cheapest place to save: at 150 bytes an event Pixie stores 4.7 TB a day, and every byte added to an event is paid for on every event from then on. Pre-aggregation keeps the counter store and Redis small. The pipeline's cost is small next to a billing error: 1% of clicks counted twice costs $1.2 million a day.

### Team boundaries (S3)

| Team | Owns | Contract |
| --- | --- | --- |
| Event platform | Kafka, schemas, the archive | `record(event)` with an ID; topics keyed as in section 10 |
| Counting | the two-stage stream job, its state and checkpoints | per-key, per-minute counts to each output |
| Counter serving | counter store, cache, read API | `getCounts(photo_ids)` |
| Discovery | trending ranking on top of raw counts | reads the trending list |
| Ads billing | click dedup rules, the batch job, invoices, reconciliation, pacing | `invoice(advertiser, day, version)` to the ledger |
| Fraud | bot and fraud verdicts | verdicts keyed by click ID; per-IP heavy hitters as input |

The event platform team owns the contract every producer depends on: an event with an ID, written to the right topic with the right key. Counting owns the correctness of the per-minute numbers. Ads billing owns the exact path end to end, because its output is money and its auditors need one owner. A product team that wants a new number asks for a new sink and never adds a write to the request path.

---

## 20. Canonical prompts

These prompts are all this problem:

- Design a view counter for YouTube or a likes counter for a social app.
- Design a distributed counter service.
- Design an ad click aggregator.
- Design top K videos, top K requests in the last N minutes, or trending topics.
- Design a real-time game leaderboard, or a leaderboard for Steam.
- Design Amazon's sales rank by category, or frequently viewed products.
- Design web analytics, such as Google Analytics.
- Design a voting system.

| Prompt | What changes |
| --- | --- |
| View or like counter | Hot keys and display freshness; approximate is fine and exact totals settle later. |
| Ad click aggregator | Counts become bills: click IDs, dedup, fraud filtering, a batch recount and reconciliation. |
| Top K or trending | The output is a ranking per window; partition by key before ranking, and use sketches only for unbounded keys. |
| Leaderboard | Rank queries need an ordered structure as well as counts. |
| Web analytics | Each event has many dimensions, so most of the work is OLAP rollups and grouping events into sessions. |
| Voting | One vote per user per item: a unique row or a dedup set runs before the count, like Pixie's `Like` table. |

---

## 21. Drill questions

<details><summary>A photo gets 50,000 views a second. Walk one view from the app to the count a user sees.</summary>The app sends the view with an event ID, and the API writes it to Kafka keyed by user and returns. A stage 1 task counts it in its (photo, minute) window and emits a partial count when the minute closes. Stage 2 sums the 64 partial counts for the photo and adds the minute's total to the counter store. Readers see it when their 10-second cache entry expires.</details>

<details><summary>Why does keying Kafka by user remove the hot partition, and where does the photo's full count come together?</summary>Users are many and each one's traffic is small, so a hot photo's views spread over every partition. The full count comes together in stage 2, keyed by photo, which receives one partial count per stage 1 task per minute instead of every view.</details>

<details><summary>A million readers a second want the viral photo's count. What breaks, and how do you fix it?</summary>The count is one cache key on one cache node, so that node saturates. Keep the hottest counts in each API server's memory for a second or two, or store several copies of the key on different nodes and read one at random.</details>

<details><summary>Name three ways an event gets counted twice, and the fix for each.</summary>A client retry after a lost response: an ID made before the first attempt, deduplicated in stage 1. A producer retry: Kafka's idempotent producer. A stream job replay: sinks that overwrite per window instead of incrementing.</details>

<details><summary>The stream job crashes and replays. Which numbers are wrong afterwards, and by how much?</summary>Only numbers written by increment, here the photo totals. Each gains the windows that closed after the last checkpoint, usually one minute: 3 million for the viral photo. Overwritten outputs stay right, and the nightly recount repairs the totals.</details>

<details><summary>Why are invoices computed by a daily batch and not from the stream?</summary>Fraud verdicts arrive hours late, some events arrive after the stream's allowed lateness, and an audit needs an answer you can rerun from an immutable input. The batch reads the archive with final verdicts. The stream serves the dashboard, and a daily reconciliation compares the two.</details>

<details><summary>An ad with a $1,000 budget spends $2,200. What happened, and why store spend in micro-dollars?</summary>Pacing read the stream's ad minutes, a minute behind. At $20 a second the ad reached its budget at 50 seconds and kept serving until 110. Pace on a Redis counter the click handler increments, read with a cache of a few seconds. Store spend as integer micro-dollars with <code>INCRBY</code>, because repeated floating-point additions drift.</details>

<details><summary>How do you compute trending over the last hour, and why can't you merge per-minute top lists?</summary>On the stage keyed by photo, keep each photo's last 60 minute counts and their sum, rank each task's photos by sum, and merge the tasks' top lists, which is exact because each photo is on one task. A photo can be 150th in every minute and still lead the hour, so per-minute top lists lose it.</details>

<details><summary>When would you use a Count-Min sketch in this design?</summary>Where the keys are unbounded and memory is fixed, such as views per IP address for bot detection, where an attacker controls how many addresses appear. Photos are bounded and their counts fit, so trending uses exact counts.</details>

<details><summary>How do you return a creator's rank among 50 million, and how do you keep replays from inflating scores?</summary>A Redis sorted set per week: <code>ZREVRANK</code> plus one, O(log N). Stage 2 sends each minute's deltas as a batch with an ID, and a Lua script applies the batch only if <code>SET</code> with <code>NX</code> creates its marker.</details>

<details><summary>Product wants "one view per user per day". What does that cost, and what would you offer instead?</summary>Remembering every (user, photo) pair for a day is about 30 billion pairs, roughly 480 GB of state. Dropping repeats within 30 minutes needs about 10 GB, and unique viewers for creator dashboards can use a HyperLogLog sketch per photo per day.</details>

<details><summary>You're moving from UPDATE-per-view to the stream. How do you check the new counts before switching?</summary>Run the stream in shadow and compare each photo's increase over a day in the old column with the stream's count for that day, since the old totals include years the stream never saw. Then set new totals from the old values at a cutover time and add only later events.</details>

### Mistakes that cost points

- Updating one row per event for a key that can go viral.
- Keying the event topic by the counted key, which moves the hot key into the stream.
- Using one accuracy level for display counts and bills.
- Writing a windowed output by increment and calling the pipeline exactly-once.
- Merging local top-K lists from a stage that isn't partitioned by the counted key.
- Reaching for a sketch when exact counts fit, or exact counts when keys are unbounded.
- Pacing budgets on a count that lags by a minute, or storing money as a float.

---

## 22. Quick reference

```text
1  Trap           one counter updated per event: hot row + double-billed retries
2  Invariant      each event counts once in the number its reader trusts; no key's rate is the limit
3  Signal         high event rate, skewed keys, answer is a number, mixed accuracy needs
6  Sizing         30 B views/day ≈ 350 K/s (1 M/s peak); viral photo 50 K/s vs ~1 K/s per row
                  4.7 TB/day of events; 1% double-counted clicks = $1.2 M/day
8  Truth          event log for views and clicks; Like table for likes
9  Derived        totals (increment), trending + ad minutes (overwrite), leaderboard (Lua batch),
                  invoices (batch, versioned); unique per day ≈ 480 GB, per 30 min ≈ 10 GB
10 Keys           Kafka by user (spread), clicks by click_id (dedup), stage 2 by counted key
11 Pipeline       Kafka → stage 1 (per partition, 1 min) → stage 2 (per key) → 4 outputs; archive → batch
12 Bottleneck     UPDATE → Redis INCR → event log + stream → regions
                  write side: 64 tasks → 64 records/min → 1 write/min; read side: local cache, key copies
13 Once           ID before first attempt; idempotent producer; overwrite per window, not increment
                  replay adds the windows since the checkpoint to increments: 3 M for the viral photo
14 Two paths      stream for display + dashboard; batch for invoices; reconcile, alert > 0.1%
                  pacing on a Redis counter in micro-dollars, seconds old
15 Trending       sum last 60 minutes per photo on the photo-keyed stage; merge local top 100s
16 Leaderboard    Redis sorted set per week; ZREVRANK O(log N); Lua batch with SET NX marker
                  sharded: merge top 100s; rank = 1 + Σ ZCOUNT over shards
19 S1-S3          events first, billing last; schema size drives cost; billing owns the exact path
```

---

## 23. Related notes

- Foundations: [Stream Processing](../08-async/02-stream-processing.md) for windows, watermarks, state and the two-stage pattern; [Messaging and Streams](../08-async/01-messaging-and-streams.md) for delivery semantics; [Kafka Topics, Partitions, and the Log](../14-kafka/01-topics-partitions-and-the-log.md) for partitions; [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md) for hot keys in a cache; [Count-Min Sketch](../09-specialized-structures/06-count-min-sketch.md) for heavy hitters with unbounded keys; [HyperLogLog](../09-specialized-structures/05-hyperloglog.md) for unique viewers.
- Redis: [Keys, Values and Commands](../13-redis/01-keys-values-and-commands.md) for sorted sets and a daily leaderboard example; [Memory Layout](../13-redis/03-how-a-key-is-stored-in-memory.md) for skiplist spans; [Persistence](../13-redis/05-persistence-rdb-and-aof.md) for what a crash loses.
- Idempotency: [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md) for IDs created before the first attempt.
- Other problems: [Distributed Rate Limiter](01-distributed-rate-limiter.md) counts per key per window too, with a decision in the request path; [Read-Heavy Feeds](02-read-heavy-feeds.md) for the feed that displays these counts.
- Curriculum: bucket B8 in the [prompt index](../12-curriculum/03-prompt-index.md) and section 9.1 of [Design Problem Patterns](../12-curriculum/04-problem-patterns.md); drill D10 in [Drills](../11-drills/00-overview.md).
