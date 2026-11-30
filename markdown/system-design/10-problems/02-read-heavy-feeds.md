# News Feed (Twitter, Instagram, LinkedIn)

Maya opens Pixie, a photo-sharing app, and sees a page of recent posts from the 300 accounts she follows, newest first. That page is her **home timeline**. Pixie has to build it in well under a second for 300M people a day, while the same people publish 500M posts a day.

![Maya's home timeline built from the posts of ben, priya and nova](assets/read-heavy-feeds/01-home-timeline.svg)

The post store keeps each author's posts together, in the order they were written. Maya's timeline is a merge of the posts of everyone she follows: take the newest few from each author, sort them by time, and return the top of the list. The figure shows three of Maya's 300 authors. ben has 400 followers and priya has 2,000. nova has 40 million.

The merge can happen at two times. **Fanout on read** (pull) runs it when Maya opens the app. **Fanout on write** (push) does the work ahead of time: when ben posts, a worker adds the post's id to the stored timeline of each of his followers, so Maya's read is a single lookup. Push suits ben and fails for nova (section 10), and a pushed copy goes out of date when a reader blocks its author or the author deletes the post (section 11).

Posts in this note are named p912, p915 and so on. Each name stands for a 64-bit id that sorts by creation time (section 8).

---

## 1. The trap, the invariant, and the recognition signal

### The trap

The usual first answer uses one strategy for every account. "Push every post to every follower" works for ben: one post, 400 small writes. For nova, one post means 40 million writes. That job occupies the whole fanout tier for about half a minute (section 4), and every other author's posts wait behind it. "Pull at read time" fails in the other direction: every page load merges 300 authors, and page loads outnumber posts 18 to 1.

Three more groups of users break a single rule:

- Inactive users. Pushing to someone who hasn't opened the app in months writes to a timeline nobody reads. Twitter's 2013 design kept no cached timeline for users who hadn't logged in for 30 days.
- Readers who block or unfollow, and authors who delete. A pushed copy of a post stays in a stored timeline after the reader blocks its author or the author deletes it. A design that serves the stored timeline as it is shows posts it must not show.
- Ranking. If the stored timeline holds the final display order, every change to the ranking model means rewriting every stored timeline.

### The invariant

A home-timeline read does a bounded amount of work, whoever the reader follows. A post causes a bounded amount of write work, however many followers its author has. Stored timelines may lag behind the post store, but every post a reader sees must pass the visibility rules as they stand at the moment of the read.

Bounding both costs decides the fanout strategy for each author. Checking visibility at read time turns the stored timeline into a list of candidates, which the read path filters against the social graph.

### The recognition signal

The prompt asks for a page assembled from many producers' content, the follow graph is skewed (a few accounts have millions of followers), and reads far outnumber writes. Words such as feed, timeline, activity stream or "posts from people I follow" point here. If one producer writes for many readers, as on a news site, the problem is caching. If each message has a single reader, it's [Realtime Messaging](03-realtime-messaging.md).

---

## 2. Requirements

### Functional

- Publish a post with text and media references. The author sees it immediately.
- Read the home timeline: posts from followed accounts, paged, newest first or ranked.
- Read a profile timeline: one author's posts, newest first.
- Follow and unfollow. A follow brings in the account's recent posts, and an unfollow hides them.
- Delete a post. It disappears from every timeline.
- Block and mute. The account's posts stop appearing on the reader's next page load.
- Scroll without duplicates or gaps while new posts arrive.

### Non-functional

- Home timeline p99 under 300 ms at the server, not counting media bytes.
- The author sees their own post right after the ack.
- A normal author's post reaches followers' timelines within 5 seconds at p50 and one minute at p99. Twitter's 2013 target was 5 seconds.
- Reads stay up when fanout falls behind. A timeline may be a minute stale; it may not be unavailable.
- Posts and follow edges are never lost. Stored timelines can be lost and rebuilt.
- Blocks, unfollows and deletes take effect on the next read.

### What not to build (S4)

- The same timeline for two readers at the same instant. Two followers can see ben's post a few seconds apart. Preventing that would put coordination between readers on the write path, and no product requirement asks for it.
- Exact ordering across authors. Post ids sort by time to within a few milliseconds, which is enough for a feed.
- Training the ranking model. This design serves ranking (candidates, scoring, hydration) and calls the model through a `rank()` API.
- Media storage and delivery. Posts hold media references. The bytes live in [Object Storage](08-object-storage.md) behind a CDN.
- Search over posts. That needs an [inverted index](../09-specialized-structures/03-inverted-index.md), a different structure with different keys.
- Notifications such as "ben liked your post". [Notification System](10-notification-system.md) designs delivery. Its in-app inbox is a small feed built the way this note describes.
- Direct messages. A message has one reader, so there is no fanout choice to make.

---

## 3. Clarifying questions (S5)

Ask three or four of these, then commit to a design.

| Question | What the answer changes |
| --- | --- |
| How skewed is the follow graph, and are follows one-way or mutual? | One-way follows with accounts at tens of millions of followers force a pull path for those accounts. A mutual friend graph with a cap (Facebook caps friends at 5,000) bounds the push cost, so push can cover every account. |
| Chronological or ranked? | Chronological is a sorted merge. Ranked adds a scoring stage to the read path and changes pagination (section 12). |
| How fresh must a follower's view be? | Seconds lets fanout run asynchronously behind a queue. Sub-second delivery to every follower would put fanout inside the post request. |
| Soft delete, or hard delete for legal requests? | A soft delete is a tombstone plus a read-time filter. A legal deletion also needs a job that scrubs caches and backups. |
| Can posts be edited? | Edits make the post body mutable, so the post cache needs invalidation. Stored timelines don't change, because they hold ids. |
| One region or several? | Several regions give each user a home region and make every timeline cache local to a region (section 13). |
| How far back can a user scroll? | A cap such as 800 entries keeps the cache bounded. Older pages fall back to the slow pull path. |

---

## 4. Sizing

The assumptions: 300M daily active users, 500M posts a day including replies and reposts, 30 page loads per user per day, and 200 followers per account on average. A day has 86,400 seconds, and the peak is about 3 times the average.

```text
Posts       500M / 86,400 s          ≈ 6K/s average, 18K/s peak
Page loads  300M × 30 = 9B a day     ≈ 104K/s average, 300K/s peak
```

Twitter reported 300K timeline reads a second and about 6K writes a second in 2013, so the assumptions are in a realistic range.

### Push against pull

Push pays once per follower per post. Pull pays once per followee per page load. The average follower count equals the average followee count, because every follow edge counts once on each side.

```text
Push   500M posts × 200 followers       = 100B timeline inserts a day ≈ 1.2M/s
Pull   9B page loads × 200 followees    = 1.8T author reads a day     ≈ 21M/s
```

Pull does 18 times as many operations, the same factor by which page loads outnumber posts, and every one of them sits inside a user's page load. Push does its inserts after the author already has the ack.

### One celebrity post

```text
nova   1 post × 40M followers   = 40M inserts
       40M / 1.2M per second    ≈ 33 s of the whole fanout tier's average capacity
```

Twitter's 2013 talk reported that a tweet could take up to 5 minutes to reach Lady Gaga's 31M followers. Section 10 removes this case from the push path.

### Timeline cache memory

```text
entries   800 per user (the cap Twitter used)
entry     ~30 bytes: a 16-byte member (post id + author id) and a score, compactly encoded (section 8)
per user  800 × 30 B = 24 KB
users     timelines kept for users active in the last 30 days, assume 500M
total     500M × 24 KB = 12 TB per copy; 3 copies = 36 TB
nodes     at ~100 GB of usable memory each, about 360 nodes
```

### Hydration and the post store

Hydration fetches the text, media URLs and counters for the posts on a page. At 25 posts a page that's 300K × 25 = 7.5M post lookups a second at peak. A post cache serves almost all of them, because most posts on a page are from the last day.

The post store grows by 500M × ~1 KB = 500 GB a day before replication, about 180 TB a year. Media bytes are stored elsewhere.

---

## 5. Access patterns

| Operation | Average rate | Path | Latency target |
| --- | --- | --- | --- |
| Read home timeline | 104K/s | feed service → social graph, timeline cache, celebrity cache → post cache | p99 300 ms |
| Publish a post | 6K/s | post service → post store → fanout queue | ack in 100 ms |
| Fan out a post | 1.2M inserts/s before filtering | fanout workers → timeline cache | seconds |
| Read profile timeline | ~10K/s (assumed) | post store, one author's partition | p99 200 ms |
| Follow or unfollow | ~1K/s (assumed) | social graph, then a backfill job | next read |
| Block, mute, delete | low | social graph or post store, then a read-time check | next read |

Two rows set the capacity: home-timeline reads set the latency budget, and fanout inserts set the write throughput. The rest are small by comparison.

---

## 6. Source of truth

Two stores hold data that Pixie cannot recompute:

```text
User        { user_id, handle, home_region, follower_count, is_celebrity }
Post        { post_id, author_id, body, media_refs[], created_at, deleted }
FollowEdge  { follower_id, followee_id, state: active | pending, created_at }
Block, Mute { user_id, target_id, created_at }
```

The **post store** holds every post. A deleted post stays as a **tombstone**, a row with `deleted = true`, so every reader of the store can tell "deleted" from "not yet replicated". The **social graph** holds follow edges, blocks and mutes. A follow request to a private account stays `pending` until the account approves it. The `following` and `followers` lists in section 8 hold active edges only.

Losing either store loses user data. Everything else in the design is computed from these two and can be rebuilt.

---

## 7. Derived views: how the home timeline is built

### Pulling or pushing ben's post

![Fanout on read compared with fanout on write for ben's post and Maya's read](assets/read-heavy-feeds/02-pull-vs-push.svg)

With pull (left), ben's post is a single append to his own posts, and nothing else is stored. Each time Maya opens the app, the feed service reads the recent posts of all 300 accounts she follows and merges them. With push (right), each user has a stored timeline, a list of post ids. When ben posts, a fanout worker inserts p912 into the timelines of his 400 followers, and Maya's read becomes one range read of `timeline:maya`.

Section 4 put numbers on both: 1.2M inserts a second for push against 21M author reads a second for pull, with pull's work inside the page load. Push is the default, and the stored timeline is the main derived view. It holds ids, never post text. A copy of the text in 400 timelines would multiply memory by the follower count, and an edit would have to reach all 400 copies.

### The derived views

![The post store and social graph as the source of truth, with four derived views below them](assets/read-heavy-feeds/03-truth-and-derived.svg)

- The **timeline cache** holds `timeline:{user}`, the newest 800 post ids for each active user, written by fanout workers.
- The **celebrity cache** holds the newest posts of each account above a follower threshold. Section 10 explains why those accounts are pulled.
- The **post cache** holds post bodies by id for hydration. It fills from the post store on a miss.
- The **feature store** holds per-post and per-pair signals that ranking reads (section 12).

When a derived view disagrees with the post store and the social graph, the derived view is wrong. Three rules follow from that. A lost timeline is rebuilt from posts and follow edges. You can change a derived view's format by building the new one beside the old one, without migrating either source store. And the read path checks blocks, unfollows and deletes against the source stores on every read (section 11), because the stored timeline only records what was true when fanout wrote it.

---

## 8. Key design

### Post id

A post id is a 64-bit **Snowflake** id: 41 bits of milliseconds since a chosen epoch (about 69 years of range), 10 bits of machine id, and 12 bits of sequence, so one machine can issue 4,096 ids per millisecond. Sorting by id sorts by creation time, to within the clock skew between machines, and generating ids needs no central counter.

### Post store

```sql
CREATE TABLE posts (
  post_id     bigint PRIMARY KEY,
  author_id   bigint,
  body        text,
  media_refs  list<text>,
  created_at  timestamp,
  deleted     boolean
);

CREATE TABLE posts_by_author (
  author_id  bigint,
  month      int,        -- bounds the size of one author's partition
  post_id    bigint,
  PRIMARY KEY ((author_id, month), post_id)
) WITH CLUSTERING ORDER BY (post_id DESC);
```

`posts` serves hydration, which looks posts up by id. `posts_by_author` serves the profile timeline and the pull path: one partition per author per month, read newest first. The month caps how large one author's partition can grow; a profile read that runs past the start of a month continues in the previous month's partition. Both tables are written on every post. This is the wide-row layout of Cassandra or ScyllaDB, where each write is an append to an [LSM tree](../04-storage/04-lsm-trees.md), which suits 18K posts a second at peak.

### Timeline cache

Each user's timeline is a Redis sorted set:

```text
key      timeline:{user_id}
member   post id + author id, packed into 16 bytes   (written p912:ben in this note)
score    created_at in milliseconds
```

A fanout worker inserts with `ZADD` and trims with `ZREMRANGEBYRANK`:

```text
ZADD timeline:maya 1795862467000 p912:ben
ZREMRANGEBYRANK timeline:maya 0 -801        # drop everything below the newest 800
```

- A sorted set ignores a `ZADD` of a member that's already there with the same score, so a retried fanout job changes nothing (section 9). Posts that reach a worker out of order still land in time order.
- The author id sits in the member so the read path can check blocks, mutes and unfollows without fetching a single post (section 11). Twitter's timeline entries carried the tweet id, the author's user id and 4 bytes of flags for the same reason.
- The score is the creation time, not the post id. A sorted-set score is a double, which holds integers exactly only up to 2^53. Snowflake ids are near 2^60, where neighbouring doubles are 256 apart, so posts whose ids differ by less than 256 would get the same score. A millisecond timestamp, about 1.8 × 10^12, fits exactly.

> [!CAUTION]
> Redis stores a sorted set of up to 128 members as a compact listpack and converts it to a skiplist plus a hash table above that (`zset-max-listpack-entries`, see [How a key is stored in memory](../13-redis/03-how-a-key-is-stored-in-memory.md)). An 800-entry timeline with the default setting costs about 120 bytes per entry instead of about 30, so 12 TB per copy becomes close to 50 TB. Raise the limit to 1,000 on the timeline cache instances. A listpack insert scans the set, which at 800 entries takes microseconds.

### Social graph in both directions

| Key | Answers | Read by | Sharded by |
| --- | --- | --- | --- |
| `following:{user}` | Whom does this user follow? | the read path: celebrity pulls and the visibility check | follower id |
| `followers:{user}` | Who follows this user? | fanout workers | followee id |

Push walks the graph from author to followers, and pull walks it from reader to followees, so the design needs both directions. Each follow writes both. Write the `following` row synchronously, because it belongs to the user who acted and the visibility check reads it on their next page load. Update the `followers` row from a change event; if it lags, the new follower misses a few seconds of fanout, and the follow backfill (section 11) covers the gap.

Every query on the graph is one hop. Adjacency lists in a sharded relational or key-value store, with a cache in front, answer all of them. Facebook's TAO has this shape. A graph database adds multi-hop traversal that the feed never uses.

### Celebrity cache

```text
key    recent:{author_id}       Redis list, newest first, members as in the timeline
       LPUSH recent:nova p915:nova
       LTRIM recent:nova 0 99   # keep the newest 100
```

Each feed server also holds the set of celebrity ids in memory. Even a million ids at 8 bytes each is 8 MB, and a job refreshes the set as follower counts change.

### Technology choices

| Store | Requirement from the sections above | Choice | Alternative |
| --- | --- | --- | --- |
| Post store | 18K writes/s at peak, appends and tombstones, ~180 TB a year, reads by id and by author newest first | Cassandra or ScyllaDB | Sharded MySQL, which held Twitter's tweets for years; DynamoDB |
| Social graph | One-hop lists in both directions, read-your-writes for a user's own edges | Sharded MySQL or Postgres with a cache | Any key-value store holding both directions |
| Timeline cache | 36 TB of capped sorted sets, idempotent insert, range read by score | Redis Cluster | Memcached with ordering in the application, which loses the idempotent insert |
| Celebrity cache | Small lists, each read by millions of followers | Redis, plus an in-process cache on each feed server | |
| Fanout queue | Durable, partitioned, replayable, with separate lanes | Kafka | SQS or Pub/Sub |
| Post cache | 7.5M lookups/s at peak, by id | Memcached or Redis | |

---

## 9. Baseline architecture: fanout on write

This first version pushes every post to every follower. Section 10 changes it for celebrities and inactive users.

![Baseline architecture: write path, stores and read path](assets/read-heavy-feeds/04-baseline-architecture.svg)

### Write path

1. The post service assigns a Snowflake id, writes both post tables, and acks the author.
2. It publishes `PostCreated(post_id, author_id, created_at)` to Kafka. The publish goes through a transactional outbox or change data capture on the post store ([Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md)). A plain "insert, then publish" loses the event when the service crashes between the two steps, and the post never reaches anyone's timeline.
3. A fanout worker reads `followers:{author}` in pages of 1,000, groups the followers by timeline-cache shard, and sends one pipeline per shard with a `ZADD` and a trim for each follower.
4. The worker commits its Kafka offset after every pipeline succeeds. If it crashes first, another worker replays the job, and the replayed `ZADD`s change nothing. At-least-once delivery plus an idempotent insert gives each post exactly one entry per timeline.

An author with 30K followers produces a 30K-insert job. The worker splits any job over 5,000 followers into chunks of 5,000, each its own message, so several workers share the load and a retry repeats at most 5,000 inserts.

### Read path

The feed service reads the newest entries of `timeline:{me}`, filters them (section 11), and hydrates one page from the post cache. It also reads the viewer's own newest posts from `posts_by_author`, so an author sees a new post right after the ack, before fanout reaches their own timeline.

This version works for ben and priya and fails for nova.

---

## 10. Scaling bottleneck: celebrities and inactive readers

![Inserts per post for four authors on a log scale, with fanout tier time](assets/read-heavy-feeds/05-fanout-cost.svg)

A post costs one insert per follower, and follower counts span five orders of magnitude. The average load is fine at 1.2M inserts a second. The largest jobs cause the trouble. nova's 40M inserts take the whole tier 33 seconds at its average rate, and every author whose posts sit behind that job in the queue waits too. The pushed copies also cost memory: 40M × 30 bytes is 1.2 GB of timeline cache for one post, most of it in timelines whose owners won't open the app before the post drops below the 800-entry cap.

### Pushing below a threshold, pulling above it

The fanout worker checks the author's follower count against a threshold, say 100K:

- Below the threshold, it pushes as in section 9.
- At or above it, it pushes nothing. It appends the post to `recent:{author}` in the celebrity cache.

On the read side, the feed service intersects `following:{reader}` with its in-memory set of celebrity ids, reads `recent:{c}` for each match, and merges those posts with the pushed timeline.

![Write path for ben's post and nova's post](assets/read-heavy-feeds/06-write-path.svg)

Steps 1 and 2 are the same for every post: the post store write and the ack, then the queued event. At step 3 the worker checks the follower count. nova is above the threshold, so the post goes to `recent:nova` and the job ends. ben is below it, so the worker reads his 400 followers (step 4), keeps the 230 who were active in the last 30 days (step 5), and inserts p912 into those 230 timelines (step 6).

The read side pays one list read per followed celebrity. A typical user follows a handful of them. Every follower of nova reads the same `recent:nova` list, so it stays in the cache and in each feed server's process cache, and each pull is a memory read.

### Choosing the threshold

A threshold set too high leaves push jobs that are too large. At 100K followers, the largest job takes about 83 ms of the tier's average capacity, which keeps propagation within the 5-second target. A threshold set too low moves the work to reads: a user who follows 150 accounts above the threshold does 150 pulls per page, and the read path is back to the cost of pull.

Two sets of metrics guide it. The duration of the largest fanout job and p99 propagation lag tell you to lower the threshold. The p99 number of pulled accounts per read tells you to raise it. Keep the threshold in runtime config; during a fanout backlog, lowering it moves write work onto reads within minutes (section 14).

An account whose follower count hovers near 100K would switch strategies every few days. Flag accounts at 100K and clear the flag at 80K. A switch in either direction needs care:

- When ben becomes a celebrity, posts already pushed stay in timelines and also appear in `recent:ben`. The read path removes duplicates by post id (section 11).
- When an account drops back below 80K, its recent posts were never pushed. The flag carries a "pull until" date a few days ahead, and readers keep pulling the account until its pushed posts have filled in.

### Skipping inactive readers

The fanout worker drops followers who haven't been active in the last 30 days. Activity lives in a bitmap with one bit per user id: a billion users fit in 125 MB, small enough for every worker to hold in memory and reload every hour. In the figure, 230 of ben's 400 followers are active, so his post costs 230 inserts.

When an inactive user comes back, their timeline is missing or stale. The feed service runs the pull merge once: it reads `posts_by_author` for each followee, merges the newest 800 posts, writes them into the timeline cache, and serves the first page from the result. The user is active again, so fanout covers them from then on. Only that first page load pays for the hundreds of range reads.

---

## 11. The read path

![Read path for Maya: pushed ids and pulled celebrity posts merged, filtered and hydrated](assets/read-heavy-feeds/07-read-path.svg)

The figure follows one page load for Maya with a page size of 4:

1. The feed service reads the newest candidates from her stored timeline: `ZRANGE timeline:maya +inf -inf BYSCORE REV LIMIT 0 200 WITHSCORES`. It reads more than a page so that it can still fill the page after the filter drops some candidates, and so that ranking (section 12) has candidates to choose from.
2. It loads `following:maya` and her mute list, intersects `following:maya` with the celebrity set (nova and kai), and reads `recent:nova` and `recent:kai`.
3. It merges both sources by time and removes duplicates by post id. A post can come from both sources after its author crosses the threshold.
4. It checks every candidate:
   - The author is in `following:maya`. This one check covers an unfollow, a pending request to a private account, and a block in either direction, because a block removes the follow edge.
   - The author isn't in Maya's mute list.
   - The post isn't in the recent-deletes set, which holds the ids of posts deleted in the last 7 days.
5. It sorts the survivors by time, or ranks them, takes the page, and records a cursor.
6. It hydrates the 4 posts on the page with one multi-get to the post cache. If a post comes back as a tombstone that the recent-deletes set missed, the service drops it and takes the next candidate.

Each check in step 4 is a hash-set lookup, so filtering 200 candidates takes well under a millisecond. Steps 1 to 5 move only ids, authors and times; text and media are fetched once, for the page.

### Why the check runs on every read

Fanout pushed p903 at 10:30, when Maya still followed lee. She blocked lee at 10:35, so the stored copy was correct when written and is wrong now. Removing it on the block would mean finding every timeline that holds any of lee's posts, and no index maps an author to the timelines that contain their posts. A delete is the same problem at a larger scale: a post from an author with 30K followers sits in up to 30K timelines. The read-time check costs one lookup per candidate and is correct from the next read. When the feed service drops a stale id, it can also remove it with `ZREM`, so stored timelines clean themselves up over time.

The check reads whichever copy of `following:maya` the feed service reaches. Maya's block is her own write, so she needs read-your-writes on her own edges: the feed service reads them from the leader of her graph shard, or from a cache that the block request updates before it returns. Replica lag then delays only other users' changes, such as an account that blocked Maya a second ago.

> [!NOTE]
> A [Bloom filter](../09-specialized-structures/01-bloom-filters.md) can replace the recent-deletes set when deletes are frequent. A false positive would hide a live post, so a hit is confirmed against the post store before the post is dropped.

### Latency budget

| Step | Work | Budget |
| --- | --- | --- |
| Graph reads | `following:maya` and mutes, from cache | 5 ms |
| Stored timeline | one `ZRANGE` | 3 ms |
| Celebrity pulls | in-process cache, Redis on a miss | 3 ms |
| Merge and filter | in memory, a few hundred items | 1 ms |
| Ranking (ranked feed only) | one call to the ranking service | 50 to 100 ms |
| Hydration | one multi-get of 25 ids | 10 ms |

A chronological page needs about 25 ms of server work and a ranked page about 120 ms, which leaves room under the 300 ms p99 for queueing and slow replicas.

### Pagination with a cursor

![Offset pagination repeats p18 after p21 arrives; cursor pagination continues at p17](assets/read-heavy-feeds/08-cursor-pagination.svg)

Page 1 showed p20, p19 and p18. Then p21 arrived at the top. A page 2 request by offset ("skip 3, take 3") now skips p21, p20 and p19 and returns p18 a second time. Every new post at the top shifts the list down by one, so offsets drift while the user scrolls.

A **cursor** names the last item served: `(10:41, p18)`. Page 2 asks for items older than the cursor:

```text
ZRANGE timeline:maya 1795862467000 -inf BYSCORE REV LIMIT 0 26 WITHSCORES
```

The query includes the cursor's own score, because another post can share p18's millisecond. Members with the same score come back in reverse byte order, which is post-id order because the post id fills the first 8 bytes of the member. The feed service skips the ones at or above p18 before taking the page. The celebrity pulls apply the same cursor, so both sources continue from the same point. Scrolling past the 800th entry falls back to the pull merge over `posts_by_author`, which is slow and rare.

### Follow and unfollow

When Maya follows ben, a background job copies ben's newest 20 posts into `timeline:maya` with their original timestamps as scores, so they land in time order among the posts already there. Following a celebrity needs no job, because the next read pulls their recent list. An unfollow takes effect through the check in step 4 on the next read, and a background job can remove the stored ids later.

---

## 12. Ranked feeds

A ranked feed adds one stage to the read path:

```text
candidates (steps 1 to 4) → score each candidate → take a page → hydrate
```

The feed service sends Maya's id and about 500 candidate ids to the ranking service. The ranking service reads features such as how often Maya interacts with the author, the post's age and its engagement so far, and returns a score per candidate. A chronological feed is the same pipeline with the score set to the creation time.

Storage doesn't change. The timeline cache still holds ids ordered by time, and fanout, the post store and the graph are untouched. Switching from chronological to ranked is a deploy of the read path: you can enable it per user, compare cohorts, and turn it off in config. If the stored timeline held the ranked order instead, every model change would mean rewriting 500M timelines.

Ranking changes pagination. Scores change between requests as posts collect engagement, so a `(score, id)` cursor can skip or repeat posts. Rank the candidate set once per session instead, store the ordered list of about 500 ids under a session key with a short TTL, and page through it by position. A pull-to-refresh or the end of the list starts a new ranked session.

Ranking is the most expensive stage per request. Cap the candidate set at a few hundred, and serve the page in time order when the ranking call times out.

> [!NOTE]
> Ranking narrows the gap between push and pull. A ranked read already scores hundreds of candidates, so gathering them at read time adds a smaller fraction to its cost. Facebook has described its News Feed backend, Multifeed, as aggregating candidates at read time from servers that index each user's recent activity.

---

## 13. Multiple regions

![Two regions: ben's post replicates to ap-northeast, where fanout writes Maya's timeline](assets/read-heavy-feeds/09-regions.svg)

Each user has a home region, and their reads go there. Their timeline lives in that region's cache, and the leader for their graph rows lives there too.

When ben, homed in us-east, posts, the post store replicates the post to every region asynchronously, and change data capture on each region's replica publishes a local `PostCreated` event. Each region's fanout workers insert only into the timelines of followers homed in that region. The follower lists are stored per region (`followers:{author}:{region}`), so a worker reads only its own region's followers. Replication delays ben's post on its way to Maya by hundreds of milliseconds to a few seconds, within the propagation target.

Maya's block is written to her graph rows in ap-northeast, and her reads are served in ap-northeast, so read-your-writes holds without any coordination between regions.

When a region fails, its users move to another region, where they have no timelines. There are two ways to handle that:

- Rebuild timelines with the pull merge on each user's first read, at a rate the post store can absorb. This costs nothing extra in normal operation and makes the first minutes after failover slow.
- Replicate timelines to a standby region. Failover is fast, and the timeline cache memory doubles.

---

## 14. Failure modes

### Followers see new posts minutes late

Check consumer lag per Kafka partition and per lane, the sizes of the largest fanout jobs in the last hour, and latency on the timeline-cache shards. The usual causes are an account that crossed the threshold before the flag job ran, a slow cache shard that slows every worker writing to it, and a traffic spike.

Reads keep working, because the feed service serves what is already stored. Users see older timelines. Lower the threshold in config, move large jobs to their own lane, and add workers.

<details><summary>Why does one large author delay unrelated authors?</summary>A Kafka partition is consumed in order by one worker. A 3M-follower job blocks every author whose events hash to the same partition until it finishes. Chunking large jobs into 5,000-follower messages and giving large authors their own lane keeps that delay inside the lane.</details>

### A deleted post still appears for some users

Check whether the id is in the recent-deletes set, whether the post cache still holds the body without the deleted flag, and when the post was deleted. One sequence produces this: the delete reached the post store, but the post-cache invalidation failed, so hydration kept getting the old body from the cache. The recent-deletes set would have caught it, but the post was deleted more than 7 days ago and still sits in the timelines of users who rarely open the app.

Drive post-cache invalidation from change data capture on the post store, so a failed invalidation is retried until it succeeds. Then size the recent-deletes window from how long an id can stay in a timeline that is still being read.

### A user sees a post from an account they blocked a moment ago

Check where the feed service read `following:{user}`: a replica, another region, or a cache that the block request didn't update. Read a user's own edges from the leader or a cache the block writes through, and serve each user from their home region.

### Posts repeat while scrolling

The cause is offset pagination, a cursor on the score alone, or a celebrity pull that ignores the cursor. Use a `(score, post id)` cursor and apply it to both sources.

### Read latency jumps after a timeline-cache shard fails

Redis Cluster promotes a replica within seconds. If a shard's data is lost, every user on it needs a pull rebuild at once, and the rebuilds overload the post store. Limit rebuilds to a fixed rate. While a user waits, serve a reduced page built from their celebrity pulls and the recent posts of the accounts they interact with most.

### One celebrity's list gets millions of reads a second

`recent:nova` lives on one Redis shard. An in-process cache with a 1-second TTL on each feed server limits that shard to one read per server per second for the key, whatever the number of followers. Read replicas for the shard add headroom.

### A post never reaches any follower

The post service wrote the post and crashed before it published `PostCreated`. Compare recent rows in the post store with the events in Kafka to confirm. Publish through a transactional outbox or change data capture so an event exists for every committed post.

---

## 15. Migration playbook (S1)

1. Launch with pull from one database. It's correct, and at a few thousand users it's fast enough.
2. Add the timeline cache and fanout. Keep serving from pull while push builds timelines in the background, compare first pages for a sample of users, and move cohorts to push as the match rate reaches your bar. The pull merge stays as the rebuild path.
3. Separate celebrities. Deploy the read side first: readers pull `recent:{author}` for flagged accounts, and duplicates from posts that were also pushed are removed. Then flag accounts in batches, largest first. In the other order, flagged accounts' posts would vanish until readers start pulling.
4. Skip inactive readers. Deploy the lazy rebuild first, turn the filter on at 90 days, and shorten the window to 30 days while you watch rebuild load.
5. Add ranking. Score in shadow, enable per cohort, and fall back to time order on any ranking error.
6. Add regions. Replicate the post store and graph, assign home regions, and move users region by region, rebuilding their timelines in the new region before switching their reads.
7. Change the timeline format, such as adding the author id to members. Have fanout write both the old and new key names, backfill active users with the pull merge, switch reads, then drop the old keys. Neither source store changes.

Each step keeps the previous path available as a fallback. Only step 6 changes how the source stores are deployed.

---

## 16. Staff-level tradeoffs

### Cost model (S2)

| Component | What drives its cost | At this note's numbers |
| --- | --- | --- |
| Timeline cache | active users × 800 entries × bytes per entry × copies | 36 TB, about 360 nodes. The default encoding would need about 4 times as much. |
| Fanout tier | posts/s × active followers of authors below the threshold | about 0.7M inserts/s on average after the 30-day filter, about 2M/s at peak |
| Read tier | page loads × cache operations per page | 300K pages/s at peak × about 30 cache operations (1 timeline read, a few pulls, 25 hydration lookups) = 9M operations/s |
| Ranking | page loads × candidates scored | 300K calls/s at peak × 500 candidates, the most compute per request |
| Pull for comparison | page loads × followees | 300K × 200 = 60M range reads/s at peak against the post store |

Most of the spend is cache memory and ranking compute. Four settings move it:

- The 800-entry cap scales cache memory linearly.
- The 30-day window trades cache memory and fanout inserts against rebuild load when users return.
- The celebrity threshold trades fanout tier load against pulls per read.
- The candidate count trades ranking compute against feed quality.

### Team boundaries (S3)

| Service | Owns | Contract |
| --- | --- | --- |
| Post service | post lifecycle, post store, outbox | `createPost`, `getPost`, `deletePost`; emits `PostCreated` and `PostDeleted` |
| Social graph service | follows, blocks, mutes, both directions | `follow`, `block`, `mute`, `getFollowing`, `getFollowers` |
| Fanout service | queue consumers, celebrity flags, active-user bitmap, timeline cache writes | consumes `PostCreated` and follow events |
| Feed service | read assembly, visibility check, pagination, hydration | `getHomeTimeline(user, cursor)`, `getProfileTimeline(author, cursor)` |
| Ranking service | features and models | `rank(viewer, candidates[]) → scores[]` |

The post and graph services own the source of truth, and the fanout and feed services own derived views. Ranking sits behind one narrow call, so the ranking team ships models without touching storage or fanout. The visibility check belongs to the feed service, which reads the graph service's data, so a change to block rules is a change in one team's code.

### Consistency per store

| Store | Consistency | When it fails |
| --- | --- | --- |
| Post store | read-your-writes for the author; replicas converge in seconds | Posting fails. Reads continue from caches. |
| Social graph, a user's own edges | read-your-writes from the leader or a write-through cache | Follows and blocks fail. Reads use the last cached edges. |
| Social graph, followers lists | eventual, fed by change events | Fanout misses new followers for seconds; the follow backfill covers it. |
| Timeline cache | eventual, behind fanout | Serve what's stored; rebuild by pull. |
| Celebrity cache | eventual, seconds | Read `posts_by_author` directly. |
| Fanout queue | at-least-once | The idempotent insert absorbs redelivery. |
| Ranking and features | eventual | Serve in time order. |

A stale timeline delays a post by seconds. A stale block shows a post from someone the reader blocked, which breaks the product's safety promise. That difference is why a user's own edges get read-your-writes while every derived view may lag.

---

## 17. Canonical prompts

- Design the Twitter or X home timeline. One-way follows and accounts with over 100M followers make the pull path for celebrities mandatory.
- Design the Facebook News Feed. Friendships are mutual and capped at 5,000, but pages and groups have large followings. The feed is heavily ranked, which favours gathering candidates at read time.
- Design the Instagram feed. It's ranked, and hydration returns media URLs that point at a CDN.
- Design the LinkedIn feed. Connections and follows both feed candidates, and ranking weighs professional relevance.
- Design an activity feed or notification inbox. The structure is the same with much smaller fanout.

---

## 18. Drill questions

1. Trace ben's post and nova's post through the write path. Where do they diverge?
<details><summary>Answer</summary>Both are written to the post store, acked, and published as PostCreated through the outbox. At the fanout worker, ben is below the threshold: the worker reads followers:ben, keeps the 230 active followers, and runs ZADD and a trim on each timeline. nova is above it: the worker appends the post to recent:nova and stops. Followers see ben's post in their stored timeline and nova's through the pull at read time.</details>

2. Maya blocked lee at 10:35, and lee's 10:30 post is in her stored timeline. Why doesn't she see it?
<details><summary>Answer</summary>The block removed lee from following:maya. On every read, step 4 drops candidates whose author is not in following:maya. The feed service reads Maya's own edges from the leader or a write-through cache, so her block applies on her very next page load.</details>

3. How do you choose the celebrity threshold, and what goes wrong if it's too high or too low?
<details><summary>Answer</summary>Too high leaves push jobs so large that they delay propagation for everyone queued behind them. Too low makes readers pull many accounts per page, which turns reads back into fanout on read. Watch the largest job's duration and p99 propagation lag on one side, and the p99 count of pulled accounts per read on the other. Keep it in runtime config, with hysteresis (flag at 100K, clear at 80K).</details>

4. The fanout queue is 10 minutes behind. What do users see, and what do you change first?
<details><summary>Answer</summary>Reads work, and timelines are up to 10 minutes stale for posts from non-celebrity authors. Celebrity posts are current, because they are pulled. Lower the threshold so fewer posts are pushed, move large jobs to a separate lane, then add workers. Check whether one shard of the timeline cache is slow, because that slows every worker that writes to it.</details>

5. Why is the sorted-set score the creation time and not the post id?
<details><summary>Answer</summary>Scores are doubles, exact for integers only up to 2^53. Snowflake ids are near 2^60, where adjacent doubles are 256 apart, so nearby ids would share a score and a score-based cursor would skip posts. A millisecond timestamp is about 1.8 × 10^12 and fits exactly. The post id stays in the member for tie-breaking.</details>

6. Size the timeline cache. Which two settings change the answer most?
<details><summary>Answer</summary>500M active users × 800 entries × about 30 bytes is 12 TB per copy and 36 TB with 3 copies, about 360 nodes at 100 GB each. The entry cap scales it linearly, and the sorted-set encoding changes bytes per entry by about 4 times. The 30-day activity window sets how many users have a timeline at all.</details>

7. You move from a chronological feed to a ranked one. What changes in storage, and what changes in pagination?
<details><summary>Answer</summary>Storage doesn't change: the timeline cache still holds ids ordered by time. The read path adds a scoring call. Pagination moves from a (score, id) cursor to a ranked list stored per session and paged by position, because scores shift between requests.</details>

8. When is pull alone the right design?
<details><summary>Answer</summary>When the product is small enough that the merge is cheap (the launch phase), when reads are not much more frequent than posts, or when the feed is heavily ranked and already scores a large candidate set on each read.</details>

9. An account drops below the threshold. What breaks if fanout just starts pushing its new posts?
<details><summary>Answer</summary>Its posts from the last few days were never pushed. If readers stop pulling it the moment the flag clears, those posts vanish from timelines. Keep pulling it until a pull-until date a few days out, by which time its pushed posts have filled in.</details>

10. A post is deleted for legal reasons. How do you make sure it never appears again?
<details><summary>Answer</summary>Tombstone it in the post store, add its id to the recent-deletes set, and invalidate its post-cache entry, which together hide it on the next read. Hydration drops any tombstone, as a backstop. A scrub job then removes the id from timelines it can find and purges the body from caches and backups. Correct display never depends on the scrub finishing.</details>

### Mistakes that cost points

- Using one fanout strategy for every account.
- Storing follow edges in one direction only.
- Serving the stored timeline without a visibility check.
- Paginating by offset.
- Copying post bodies into timelines.
- Using a 64-bit post id as a sorted-set score.
- Publishing the fanout event outside a transaction with the post write.

---

## 19. Quick reference

The 90-second answer: posts and follow edges are the source of truth, and every timeline is a derived list of ids. Push each post into followers' timelines in Redis, because page loads outnumber posts 18 to 1. Skip followers inactive for 30 days, and push nothing for authors above about 100K followers; readers pull those authors' recent posts from a shared cache and merge them in. On every read, filter candidates against the reader's own follows, mutes and recent deletes, sort or rank, paginate with a cursor, and hydrate only the page.

| Item | Value |
| --- | --- |
| Page loads | 104K/s average, 300K/s peak |
| Posts | 6K/s average, 18K/s peak |
| Push inserts | 1.2M/s before filtering, about 0.7M/s after |
| Timeline entry | 16-byte member, time score, about 30 bytes |
| Timeline cap | 800 entries |
| Timeline cache | 12 TB per copy, 36 TB with 3 copies |
| Celebrity threshold | flag at 100K, clear at 80K, runtime config |
| Inactive window | 30 days |
| Read budget | about 25 ms chronological, about 120 ms ranked, p99 target 300 ms |
| Propagation | p50 5 s, p99 1 min |

---

## 20. Related notes and references

- [Access Patterns and Keys](../03-data-modeling/01-access-patterns-and-keys.md) and [Indexes, Copies and Caches](../03-data-modeling/02-indexes-copies-and-caches.md): the timeline as a precomputed copy keyed for one read.
- [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md): hot keys on one shard and in-process caches.
- [Redis in a System Design](../13-redis/09-redis-in-a-system-design.md) and [Redis Cluster](../13-redis/08-redis-cluster.md): sorted sets, sharding, and failover for the timeline cache.
- [Messaging and Streams](../08-async/01-messaging-and-streams.md), [Messaging in Production](../08-async/04-messaging-in-production.md), and [Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md): partitions, consumer lag, the outbox and idempotent projectors.
- [Multi-Region and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md): home regions and failover.
- [Notification System](10-notification-system.md): writes into an inbox that is a small feed.
- Raffi Krikorian, "Timelines at Scale" (Twitter, 2013), summarized in [The Architecture Twitter Uses to Deal with 150M Active Users](http://highscalability.com/blog/2013/7/8/the-architecture-twitter-uses-to-deal-with-150m-active-users.html): the 800-entry cap, 3 Redis copies, the 30-day active window, and Lady Gaga's 5-minute fanout.
- Martin Kleppmann, *Designing Data-Intensive Applications*, chapter 1: the Twitter timeline as the example of fanout and derived data.
