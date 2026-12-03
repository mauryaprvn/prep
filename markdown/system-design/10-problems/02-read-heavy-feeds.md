# Social Media News Feed (X, Instagram, Facebook)

Maya opens Pixie, a photo-sharing app, at 10:45. She follows 300 accounts. Pixie has to find their recent posts, leave out anything she isn't allowed to see, and return the first page in under a second. At peak, it does this 300,000 times a second.

![Posts by nova, ben and priya are merged newest first. p914 is dropped because it reposts lee, whom Maya blocked. Her page is p915, p912, p909 and p907.](assets/read-heavy-feeds/01-home-feed.svg)

The figure shows three of the 300 accounts. ben has 400 followers, priya has 2,000 and nova has 40 million. Maya's page is a merge of their posts, newest first. `p914` is left out because in it ben reposted `p903` by lee, an account Maya blocked at 10:35. Names such as `p912` stand for 64-bit ids that sort by creation time (section 4).

## 1. When to build the page

**Fanout on read** (pull) does the merge when Maya opens the app. **Fanout on write** (push) works ahead of time. When an author posts, workers add the post's id to a stored timeline for each follower, and Maya's page is one lookup in her own timeline.

Each has an expensive case. With push, one post by nova becomes 40 million writes, and other authors' posts wait behind them. With pull from a database, each of Maya's page loads needs 300 index lookups. The usual answer is a hybrid that pushes posts from most authors and pulls from accounts like nova. Section 10 shows how to build one without losing posts.

A hybrid makes sense when pulling from an author means a database or network read. Merging needs only a few bytes for each post, though, and section 3 shows that a week of those entries fits in one server's memory. The 300 lookups then happen inside one process, so Pixie can pull from every author, including nova.

> [!IMPORTANT]
> Limit the work for each page load, whoever the viewer follows, and for each post, however many followers its author has. Copies used to find posts can be a few seconds late. Before returning a post, check that this viewer is allowed to see it, using current follows, blocks and mutes. Section 2 sets how quickly a delete must apply.

Use this design when each page combines posts from many authors, a few accounts have millions of followers, and reads far outnumber posts. If everyone sees the same page, start with [caching](../07-read-path/01-caching-and-read-scaling.md). If each message belongs to a conversation, use [Realtime Messaging](03-realtime-messaging.md).

## 2. Requirements

### Functional requirements

- Publish a post with text and media, repost another post, or delete your own.
- Read **Following**, which shows every visible post from followed accounts, newest first.
- Read **Home**, which ranks posts from followed accounts together with recommended posts.
- Read one account's profile.
- Follow, unfollow, block and mute accounts. The owner of a private account approves its followers.
- Scroll through Following without repeats or gaps while new posts arrive.

### Non-functional requirements

| Requirement | Target |
| --- | --- |
| Following, and Home after its first page | p99 under 300 ms at the server, not counting media. |
| First Home page | p99 under 800 ms, because it includes ranking. |
| New posts | In followers' feeds within 5 s of the commit at p99. The app shows authors their own posts right away. |
| The viewer's own follow, unfollow, block or mute | Applies to their next request. |
| A block by someone else | Once the request succeeds, it applies to both people's next requests. |
| Deletes | Once the request succeeds, the post stops appearing within 5 s, unless a region is cut off. |
| Failures | If ranking or recommendations fail, Home shows followed accounts' posts, newest first. If the viewer's blocks can't be read, the request fails and the app keeps its last page. |
| Durability | Confirmed posts survive losing a zone, but losing a region can lose the last few seconds of them. Confirmed follows, blocks and mutes survive losing a region, so saving one needs two regions to be available. |

### Clarifying questions (S5)

| Ask | Assume here | What the answer changes |
| --- | --- | --- |
| Is the feed ranked, newest first, or both? | Both | Ranking needs hundreds of candidates for each new list. Newest first needs complete pages. |
| Are follows one-way, and is there a limit? | One-way, up to 5,000 accounts | This limits the work for a pull. If friendships were mutual and capped, the cap would also limit the work for a push. |
| How far back must pages be fast? | 7 days | It sets how many days of posts stay in memory. |
| How soon must blocks and deletes apply? | The targets above | It decides which checks run on every request. |
| Who can see a post? | Everyone, or the followers of a private account | A close-friends list adds a check against the authors who have added this viewer. |
| What can a region failure lose? | A few seconds of posts, but no confirmed blocks | It decides which writes wait for another region. |

### Out of scope (S4)

- How posts are recommended and ranked. This design calls those services with a deadline and handles failures. [Recommendation System](15-recommendation-system.md) covers how they work.
- Ads, comments, [search](../09-specialized-structures/03-inverted-index.md), direct messages and [push notifications](10-notification-system.md).
- Media processing and delivery. [Object Storage](08-object-storage.md) and [Video Streaming](05-video-streaming.md) cover these.
- Updating an open feed live. The app checks for posts when it opens or someone refreshes, so it doesn't need a permanent connection.
- Showing a new post to every follower at the same instant. Feeds can be a few seconds apart, so reads don't need to coordinate.

## 3. Sizing (S2)

Assume 300M people use Pixie each day. They each load 30 pages, and together they create 500M posts, including replies and reposts. Peak traffic is about three times the average. The average page load comes from someone who follows 300 accounts, like Maya.

```text
posts        500M / 86,400 s        ≈ 6K/s on average, 18K/s at peak
page loads   300M × 30 = 9B a day   ≈ 104K/s on average, 300K/s at peak
```

### Pulling from a database

At peak, 300K page loads × 300 authors is 90M author lookups a second. Grouping them by shard reduces network calls, but the database still has to search its index for each author.

### Pushing to every follower

If each account had 200 followers, 500M posts would need 100B inserts a day. That estimate gives every account the same weight, but each post needs one insert for every follower of its author. Group posts by their author's follower count instead. These groups are an example, so measure your own:

| Author's followers | Share of posts | Posts a day | Average followers | Inserts a day |
| --- | ---: | ---: | ---: | ---: |
| Under 10K | 99.5% | 497.5M | 150 | 75B |
| 10K to 100K | 0.45% | 2.25M | 25K | 56B |
| 100K to 1M | 0.045% | 225K | 250K | 56B |
| Over 1M | 0.005% | 25K | 4M | 100B |

The total is 287B inserts a day, or 3.3M/s on average and 10M/s at peak. Authors with at least 100K followers make 0.05% of the posts but need 54% of the inserts. A push design needs another way to deliver their posts.

### Keeping recent posts in memory

To merge posts, Pixie needs each post's id and flags, such as whether it's a reply. For a repost, it also needs the original post's id and author. Together, those fields take 32 bytes. Each author has one list, so entries don't need to repeat the author's id.

```text
entries      500M a day × 7 days           = 3.5B
entry data   3.5B × 32 bytes               = 112 GB
author map   100M recent authors × 48 B    ≈ 5 GB
index        117 GB + 20% for list growth  ≈ 140 GB
```

This **recent-post index** fits on a server with 256 GB of memory. Each replica holds the whole index, so a page load needs one call to one replica.

The number of replicas depends on page loads. Assume a load test shows that each one can handle 8,000 requests a second within its latency target. That's the default limit in X's [published code](https://github.com/xai-org/x-algorithm/blob/main/thunder/args.rs) for a similar store. It's a setting in the code and may differ from what X runs, so test your own servers.

```text
replicas needed at peak           300K / 8K      = 38
replicas per zone (2 of 3 left)   38 / 2         = 19
replicas in 3 zones               19 × 3         = 57
index memory                      57 × 140 GB    ≈ 8 TB
list updates at peak              57 × 18K/s     ≈ 1M/s
```

This assumes every page load reads the index, but later Home pages use a saved list (section 9). It also puts all the traffic in one region. Section 11 splits it across three.

### Loading the rest of the page

| Work | Estimate |
| --- | --- |
| Posts | 25 a page is 7.5M cache lookups a second at peak. Author profiles and like counts need similar numbers of lookups. Group them by cache shard. |
| Follows, blocks and mutes | 300 account ids take 2.4 KB. At about 3 KB for each person, one copy for all daily users takes 900 GB. |
| Ranking | If one in three page loads starts a new list, ranking 500 posts for each takes 50M scores a second at peak. |
| Post storage | 500M posts × 1 KB is 500 GB a day, or about 180 TB a year for each copy. This doesn't include media. |

Ranking could cost the most, depending on the model, so measure its cost for each new list.

## 4. API and data model

### API

| Endpoint | What it does |
| --- | --- |
| `POST /v1/posts` | Takes an `Idempotency-Key`, plus text and processed media ids, or the post being reposted. Returns the author and post ids. |
| `DELETE /v1/posts/{author_id}/{post_id}` | Returns 204 once the delete is saved and removed from the home region's post cache. If it's saved but the cache can't be updated, returns 202 while a worker retries. |
| `GET /v1/feed/following` · `GET /v1/feed/home` | Returns up to 25 posts and a signed cursor for the next page. A page can be short. A Following refresh also sends `known_top`, the newest post id the app already has. The response says when the refresh has caught up. |
| `GET /v1/users/{user_id}/posts` | Returns one account's posts after the same visibility checks. |
| `PUT` or `DELETE` on `/v1/following/{id}`, `/v1/blocks/{id}` or `/v1/mutes/{id}` | Sending the same request again changes nothing. Following a private account asks its owner for approval. A block or unblock returns 200 once it's complete for both people. Until then it returns 202, and a worker keeps trying. |
| `POST /v1/impressions` | Records posts that appeared on screen, in batches. For Home, each event includes the list id returned with its page. |

The app creates the idempotency key before its first attempt. If the reply is lost, retrying with the same key returns the same post. Reusing the key with different content returns 409. [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md)

Send ids as JSON strings. JavaScript can't represent every integer above 2^53, and these ids soon pass that.

### Source of truth and keys

| Record | Sharded by | Key and contents |
| --- | --- | --- |
| Post | Author | `(author_id, post_id)`: text, media ids, original author and post for a repost, state and version |
| Post request | Author | `(author_id, idempotency_key)`: a hash of the request and the post id |
| Post outbox | Author | Changes that need to be published |
| Follow | Follower | `(user_id, account_id)`: pending or active |
| Block | Person who blocked | `blocks(user_id, target_id)`: active and version |
| Copy of the block | Person who was blocked | `blocked_by(user_id, blocker_id)`: active and version |
| Mute | Viewer | `(user_id, target_id)` |
| Graph outbox | Person who blocked | Block changes to apply to the other person's shard |
| Account | Account | Profile, whether it's private, and whether it's active or suspended |

Both the post and graph databases use sharded PostgreSQL or MySQL. Sharding posts by author lets one transaction save the post, its request and its outbox row. It also lets a profile page read one range:

```sql
SELECT * FROM posts
WHERE author_id = :author AND post_id < :cursor AND state = 'live'
ORDER BY post_id DESC
LIMIT 25;
```

Post links include both ids, so opening a post goes straight to the author's shard. ScyllaDB or Cassandra could also handle 18K posts a second. At this rate, saving those three rows in one transaction matters more to Pixie than extra write capacity.

Sharding the graph by viewer keeps Maya's follows, mutes, blocks and the blocks against her on one shard. Together they make up her **viewer record**. The feed doesn't need a list of nova's 40 million followers.

### Post ids

A post id is a [Snowflake id](../05-scaling-data/06-unique-id-generation.md): 41 bits of milliseconds since a custom epoch, 10 bits for the machine and 12 bits for a sequence. Sorting by id sorts by creation time, apart from differences between machine clocks. The id is created before the transaction commits, so a slow commit can add an older post after newer ones have appeared in feeds. Section 7 handles this.

### Derived data

| Copy | What it holds | How it's replaced |
| --- | --- | --- |
| Recent-post index | The last 7 days of entries, grouped by author | Load a snapshot and replay newer events |
| Post cache | Post contents, state and version | Read the post database |
| Viewer cache | Each viewer's record | Read the graph database |
| Ranked lists | The ordered posts for one Home session | Rank again |
| Seen filters | Posts each viewer has already seen | Start empty, so some posts may repeat |

[Counters and Analytics](13-counters-and-analytics.md) covers like and view counts.

## 5. High-level design

![Posts are saved with an outbox row, then published through change data capture and Kafka to every index replica. The feed service combines the viewer record, index and recommendations, then ranks, loads and checks the page.](assets/read-heavy-feeds/02-architecture.svg)

### Publishing a post

1. The app uploads media directly to object storage using a [presigned URL](../02-identity-and-access/08-presigned-urls.md). After processing finishes, it sends the post with the media ids.
2. The post service creates an id. On the author's shard, one transaction saves the request, post and outbox row. It replies after the commit is safe in two zones.
3. **Change data capture** (CDC) reads each shard's commit log in order and publishes the outbox row to Kafka. Pixie has 256 logical post shards and one Kafka partition for each, so each author's changes stay in order. CDC can send a change again after a restart.
4. Every index replica reads all 256 partitions and adds the new entry to its author's list. Adding it again has no effect. The replicas don't share a [consumer group](../14-kafka/03-consumer-groups-and-offsets.md), because each one needs every post.

Posts by ben and nova take the same path. Each needs one transaction, one event and one entry in each replica, however many followers the author has. Saving the outbox row with the post also means a crash can't save the post and lose its event. [Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md)

### Reading a feed

These numbers match the lower half of the figure.

1. The feed service loads Maya's viewer record.
2. It sends the accounts she follows to one index replica, which returns up to 200 entries for Following or 500 for Home. For Home, the feed service asks for recommendations at the same time.
3. It uses the viewer record to remove posts Maya can't see. Home then ranks the rest, and Following keeps them newest first.
4. It loads the posts and their authors from cache, checks their current state, and returns the page. If a check removes a post, the next candidate takes its place.

Maya's own account is part of the index lookup too. When she publishes, the app adds her post straight away and keeps it until a response includes it, or for up to a minute. Her other devices get it through the feed.

### Latency budget

| Step | Following | First Home page |
| --- | ---: | ---: |
| Load the viewer record | 15 ms | 15 ms |
| Get candidates | 40 ms | 150 ms |
| Filter and rank | 5 ms | 350 ms |
| Load and check posts | 60 ms | 60 ms |
| Total | 120 ms | 575 ms |
| Left for queuing, retries and other overhead | 180 ms | 225 ms |

These are deadlines for each step. Measure p99 for the whole request, because you can't add up each step's p99. For Home, the index and recommendation calls run in parallel, and recommendations that miss the 150 ms deadline are left out.

## 6. Reading recent posts from memory

![A map points to each author's list. The heap starts with p915, p914 and p909. After taking p915, it adds nova's next post, p907. The merged order is p915, p914, p912, p909, p907 and p901.](assets/read-heavy-feeds/03-index-merge.svg)

### Merging the lists

Each replica has a hash map from author id to a list of entries, ordered from oldest to newest. New posts usually go at the end. To build Maya's page, the replica does the following:

1. Look up each account she follows. Skip accounts with no recent posts.
2. Find each author's newest entry before the cursor. On the first page it's the last entry, and on later pages a binary search finds it.
3. Put these entries in a max-heap ordered by post id.
4. Take the newest entry and replace it with the same author's next older one. Repeat until there are enough entries.

In the figure, the heap starts with `p915`, `p914` and `p909`. After taking `p915`, it adds nova's next post, `p907`. The next entry it takes is `p914`, which brings in ben's `p912`. The index returns `p914` too, and the visibility check in section 8 removes it.

Home takes at most 50 entries from each author, so one busy account can't fill the candidate list. Following can't have that limit, because it would skip posts.

A Go test on one core of an Apple M1 Pro measured this merge with 4M authors and 61.6M entries (2 GB). It used Home's limits of 50 entries from each author and 500 in total. About one in three followed accounts had no recent posts. After a warm-up pass, the typical times were:

| Accounts followed | Time to merge |
| ---: | ---: |
| 300 | about 50 µs |
| 1,000 | about 115 µs |
| 5,000 | about 465 µs |

The test doesn't include network calls, encoding or new posts arriving. A 140 GB index will also miss the CPU caches more often. Use these times to compare list sizes, and load-test a full replica to plan capacity. In one of two runs without a warm-up pass, merging 300 accounts took 779 µs on average, so warm up new replicas before they serve traffic.

### Keeping each replica current

- If a post arrives late, insert it in id order. If its id is already there, ignore it.
- For a delete, remove the entry and remember its id for at least as long as the index or log could bring it back. A replayed create event then can't restore it.
- Every few minutes, remove entries more than 7 days old. Return the oldest covered id, called the **floor**, with each response.
- Make each update appear all at once, so a reader never sees part of a change.

The router also needs to know how current each replica is. Each post shard writes a heartbeat row with its current time once a second. CDC reads the commit log in order, so a replica that reads the 10:45:07 heartbeat already has everything that shard committed before it. The replica's **applied-through time** is the oldest of its latest heartbeats across all partitions. Section 7 uses this when another replica takes over a scroll.

The router compares replicas one partition at a time. It stops using a replica if any partition is more than 5 seconds behind the same partition on the most current replica. If CDC stops for one shard, that partition falls behind everywhere by the same amount. The replicas keep serving, and an alert reports the delay. Comparing only applied-through times would miss this problem, because the stopped partition sets the same time for every replica. It would hide a replica that's also behind on another partition.

### Starting a replica

A replica that doesn't serve traffic saves a snapshot every hour, along with its offset in each partition. A new replica loads the snapshot, replays the log from those offsets and warms its index. It joins once every partition is within 5 seconds of the most current serving replica. If none is serving, it must first reach the latest offset in every partition.

Loading 140 GB at 1 GB/s takes 140 seconds. If it can apply 200K events a second, replaying an average hour (21M events) takes about 2 minutes. A peak hour (65M events) takes about 6, including posts that arrive during the replay. Replaying all 7 days would take about 5 hours. Keep several snapshots, and keep the log back to the oldest one you might need.

### Reading posts older than 7 days

The index can return fewer posts than requested because it has reached its floor. The feed service then gets older posts from the database. It groups Maya's followed accounts by shard and asks each shard for its newest 25 posts before the cursor, with ids below the floor. The newest 25 across all shards must be in those results. Each replica can have a different floor, so use the one returned with that response.

This can need an index lookup for each followed account, so limit how many of these reads run at once. Someone who follows a few quiet accounts may need one on their first page. Track how often page loads need older posts. If it happens often, keep more days in memory if you can afford it.

## 7. Paging while posts arrive

### Moving past hidden posts

An offset such as "skip 4" repeats posts when new ones arrive at the top. Pixie's cursor stores the last post id it examined, even if that post was hidden. With four posts on each page, Maya's requests look like this:

| Request | Posts examined | Posts returned | Next cursor |
| --- | --- | --- | --- |
| First page | `p915`, `p914`, `p912`, `p909`, `p907` | `p915`, `p912`, `p909`, `p907` | `p907` |
| Next page | `p901`, then older posts | `p901`, then older visible posts | The last post examined |

Suppose none of the 200 entries from the index can be shown. Pixie moves the cursor to the 200th entry and tries again. If the cursor held the last post shown, it wouldn't move, and the next request would get the same 200 entries.

In a test with 600 hidden posts at the top, a cursor on the last shown post still hadn't passed them after 20 requests. A cursor on the last examined post filled a page of 25 in four. If Pixie can't fill the page before its deadline, it returns a short or empty page with the new cursor, and the app keeps going.

### Continuing on another replica

Replicas can be at different points in the log. Suppose replica A has a post that should appear on Maya's next page, but B doesn't have it yet. If B serves that page, the cursor moves past the post and she never sees it.

The cursor therefore also stores which replica served the page, a number that changes when that replica restarts, and the time the read finished. The next page goes back to the same replica, which still has everything it had before. If that replica is unavailable or has restarted, another can take over only when its applied-through time is later than that read, plus an allowance for clock differences. Everything A had was committed before its read finished, so B has it too.

Comparing the replicas' applied-through times isn't enough. A's time follows its slowest partition, and A may have newer posts from the others. B can report a later time and still be missing one of them.

A test with eight partitions compared these rules. The replicas could be up to 9 seconds behind, much more than normal:

| Rule for using another replica | Pages served | Pages with a gap | Requests refused |
| --- | ---: | ---: | ---: |
| No rule | 6,000 | 1,136 | 0 |
| B's applied-through time is at least A's | 5,809 | 934 | 191 |
| B's applied-through time is at least the previous read time | 2,006 | 0 | 3,994 |

Staying on the same replica left no gaps in 6,000 pages. The last rule refuses many requests when replicas are far behind, so use it only when the original replica isn't available. If no replica is current enough, wait briefly, then return an error the app can retry with the same cursor. If one partition's CDC has stopped, no replica can pass the read time until it recovers. Viewers on a replica that stays up can keep scrolling, and the others can refresh.

### Refreshing the feed

![priya's p930 gets its id at 11:10:00 but commits at 11:10:09. Asking only for ids above p931 misses it. Reading down to 60 seconds before p931 finds it.](assets/read-heavy-feeds/04-late-post.svg)

Later, at 11:10, priya's `p930` gets its id but takes 9 seconds to commit. `p931`, created 2 seconds after it, commits first and becomes the top post in Maya's app. If her next refresh asks only for ids above `p931`, it can never return `p930`.

The refresh starts at the newest post and sends `known_top=p931`. The app follows the cursors until the server has examined everything down to 60 seconds before `p931`. The cursors carry `known_top`, so the server knows when it gets there and returns `caught_up: true`. The app adds any posts it doesn't have, using their ids to avoid duplicates. After a long break, it can show the first page with a **Show more posts** button, and load the rest of the missing posts when Maya taps it.

In 4,000 simulated refreshes, 3% of posts took 1 to 20 seconds to commit. Asking only for newer ids missed at least one post in 2,723 refreshes. Reading back 60 seconds missed none, because no post was more than 20 seconds late.

Choose this overlap based on the longest delay between creating an id and adding its post to the index. To keep that delay short, a post transaction should roll back and start again with a new id if it isn't ready to commit within 10 seconds. The commit and CDC can still be slow, so alert when the total delay passes 30 seconds. A post more than 60 seconds late may not appear until the app reloads that part of the feed. Track these posts as missed by the refresh.

## 8. Checking who can see a post

> [!IMPORTANT]
> For a repost, check both the account that reposted it and the original author.

| Check | Where the data comes from |
| --- | --- |
| In Following, and for Home posts from followed accounts, Maya follows the account that posted or reposted it, or it's her own. | Viewer record |
| Neither author has a block with Maya in either direction, and she hasn't muted either one. | Viewer record |
| Both accounts are active. If either is private, Maya must follow it, unless it's her own. | Account and viewer records |
| The post and any original are live and allowed in Maya's country. If Home recommended the post, it and its author must still be allowed in recommendations. | Post and account records |

Maya follows ben, who reposted lee's `p903` as `p914`. Checking only ben would let the post through, even though she blocked lee. People can't repost from a private account, but an account can become private later. The third check covers that.

The first two checks run on candidates before ranking. All four run on every page, including pages from a saved ranked list. Load a few extra posts with each page, so most pages don't need a second read when a check removes something.

If the viewer record can't be read, return an error. Using an old copy could show Maya an account she's just blocked. If a post or account record can't be read, leave out that post. If it's in Following, return an error instead, because the cursor would move past a post Maya may be allowed to see.

### Blocking an account

![Maya's block first changes her shard, saving the block and removing her follow of lee. A second transaction saves the copy on lee's shard and removes lee's follow of Maya. Both viewer caches are cleared before success.](assets/read-heavy-feeds/05-block.svg)

When Maya blocks lee, each person's shard needs to change:

1. One transaction on Maya's shard saves the block with a new version. It also removes her follow of lee and adds an outbox row for lee's shard.
2. One transaction on lee's shard saves `blocked_by(lee, maya)` if its version is newer, and removes lee's follow of Maya.
3. Pixie removes both cached viewer records and returns 200.

If step 2 or 3 doesn't finish in time, the API returns 202 and a worker keeps trying. Until it succeeds, lee may still see Maya's posts, so the app shows the block as pending. Unblocking follows the same steps with a higher version, so a late retry can't bring the old block back. It doesn't restore either follow.

lee might try to follow Maya during the block. Checking for a block and saving the follow happen in one transaction on lee's shard. That transaction and step 2 both start by locking lee's user row. If the follow goes first, step 2 removes it. If step 2 goes first, the follow is refused. Maya's follows and the first step use her user row the same way. Approving a follow request locks the follower's row too, and it only changes a request that's still pending.

With a separate check and save, and separate steps to remove the follow and save the block, lee still followed Maya in 4 of the 6 possible orders. With one transaction for each action, neither order left a follow.

### Deleting a post

When ben deletes `p912`, one transaction marks it as deleted, raises its version and adds an outbox row. The post service then removes `p912` from the cache in ben's home region. Feed servers could still save an old copy:

![Without a lease, a feed server reads p912 as live, ben deletes it, and the server saves the old copy. With a lease, the delete invalidates the server's token, so the cache refuses the old copy.](assets/read-heavy-feeds/06-delete-and-cache.svg)

1. A feed server doesn't find `p912` in the cache, so it reads the live post from the database.
2. ben's delete commits, and the post service removes `p912` from the cache.
3. The feed server saves its old copy, so the deleted post is back in the cache.

A **lease** prevents this. When a key isn't in the cache, the cache gives a reader a one-time token. The reader needs that token to save the value. Removing the key also cancels its token, so the cache refuses the old copy. Facebook's [Memcache paper](https://www.usenix.org/system/files/conference/nsdi13/nsdi13-final170_update.pdf) describes this method. In Redis, keep the value and token in the same hash slot. One script can then check the token and save the value, and another can remove both. The viewer cache uses leases too and reads from the graph database's leader after a miss.

A lease can't help if the database copy itself is old. In the author's home region, a cache miss reads from the post database's leader. Other regions read from a local replica, which may not have the delete yet. Their caches are cleared by CDC from that replica's commit log, so the replica has already applied the delete. If a region has several replicas, cache misses must read the one that CDC follows, or one that's at least as current. Clearing a cache right after the leader commits would be too soon, because the next miss could read the old post and get a valid lease to save it.

Checking every possible order of these steps gave these results:

| How the cache is filled and cleared | Orders that kept the deleted post |
| --- | ---: |
| Save without a lease | 1 of 10 |
| Use a lease and read the leader | 0 of 10 |
| Read a replica, and clear the cache after the leader commits | 2 of 40 |
| Read a replica, and clear the cache after the replica applies the delete | 0 of 20 |

Each feed server also keeps very popular posts in its own memory for up to one second. That second counts toward the 5-second target. Keep retrying failed cache updates, and alert if a region's CDC is more than 3 seconds behind. A region that's cut off can't receive deletes. For an urgent legal removal, contact each region directly and track which ones have confirmed it. The media service removes files and clears the CDN separately. Track that work until it's done too.

A delayed delete in the index doesn't expose the post, because every page checks the post record. That check is only as current as the post cache, so the steps above still matter.

## 9. Ranking Home

![Home combines 500 index entries with up to 500 recommendations, removes duplicate, hidden and seen posts, and selects up to 500 to rank. It saves the best 200 and checks visibility again on each page.](assets/read-heavy-feeds/07-ranked-home.svg)

### Building and saving the list

1. Get up to 500 posts from followed accounts and up to 500 recommended posts. Up to 100 of the recommended posts are in a separate exploration pool.
2. Remove posts that are more than 48 hours old, that Maya can't see, or that she's already seen. If several accounts shared the same post, keep one copy and credit the accounts Maya can see.
3. Use a fast score to choose up to 500 posts to rank. It could use post age and how often Maya interacts with the author. Keep the exploration pool separate, so this step doesn't remove it.
4. Rank those posts with the main model.
5. Apply rules such as limiting how often the same author appears, and fill any exploration slots. Save up to 200 posts as a **ranked list**, with each post's author id, post id and source.

The source is followed or recommended. On later pages, Pixie applies the follow check only to followed posts. If Maya unfollows ben, his followed posts disappear, but recommended posts from other accounts don't. If a post came from both, save it as followed so that unfollowing its author still removes it.

Scores change as posts get likes and comments. Ranking again for each page could move posts between pages, so some would repeat and others would be missed. The cursor instead holds the saved list's id and Maya's position in it. The list lasts 10 minutes, and refreshing starts a new one. If it expires while Maya is scrolling, Pixie creates another without the posts she's seen.

With 100K new lists a second at peak, 10 minutes of lists is 60M. Each holds 200 posts at 17 bytes each: two 8-byte ids and one byte for the source. That's 3.4 KB for each list, or about 204 GB for all of them before overhead and replicas.

Saving the order and source doesn't save permission to see the posts. If Maya blocks lee after the first page, the checks on the next page still remove lee's posts.

### Skipping posts Maya has seen

The app reports posts that appear on screen. Pixie adds their ids to a daily [Bloom filter](../09-specialized-structures/01-bloom-filters.md) for each viewer. Three daily filters cover the 48 hours of posts that Home can use.

For 750 posts a day (30 pages × 25 posts) and 1% false positives, each filter takes about 900 bytes. Three take 2.7 KB, or about 810 GB for 300M viewers. A false positive can hide a post Maya hasn't seen. Checking all three raises that chance to about 3%. Home can skip a few posts, but Following can't, so it doesn't use these filters. Use larger filters for people who see more posts. Otherwise the false positive rate rises.

Reports can take a few seconds to reach the filter, so the app also sends recently seen ids when it refreshes. X's [published Home pipeline](https://github.com/xai-org/x-algorithm) also removes posts more than 48 hours old, along with posts already seen or served.

### When something is slow

| Problem | What Pixie does |
| --- | --- |
| Recommendations miss their deadline | Rank posts from followed accounts. |
| Ranking misses its deadline | Show followed accounts' posts, newest first. |
| The index is unavailable | Try another replica. If that fails, Home uses recommendations, and Following returns an error the app can retry. |
| The viewer record can't be read | Return an error. |

Count how often Pixie uses each fallback. The page may look normal to Maya, so request errors won't reveal the problem.

A new model can start with 1% of viewers and be turned off without rebuilding any timelines. LinkedIn [gave this as one reason](https://engineering.linkedin.com/blog/2016/03/followfeed--linkedin-s-feed-made-faster-and-smarter) for building its feeds at read time.

## 10. Storing a timeline for each reader

Stored timelines are the main alternative to the recent-post index. An interviewer may ask you to design them, and they fit some workloads better.

### Combining push and pull

Fanout workers push posts by authors with fewer than 100K followers into `timeline:{user}`. For larger accounts, they add posts to one shared list, such as `recent:{nova}`. When Maya opens her feed, Pixie merges her stored timeline with the shared lists of the large accounts she follows. It then applies the same checks as in section 8.

In the section 3 example, authors below 100K followers need 131B inserts a day. That's 1.5M/s on average and 4.5M/s at peak. If 40% of followers haven't opened the app for 30 days and don't have a stored timeline, this falls to 0.9M/s on average and 2.7M/s at peak. Pixie still needs a separate list of each account's followers. Split it across shards, and let workers process up to 5,000 followers at a time. Put large jobs on separate Kafka partitions, so they don't hold up small ones.

Choose the 100K limit by testing. If it's too high, large jobs delay other posts. If it's too low, each page needs too many shared lists. Watch the longest fanout job, the p99 delivery delay and the p99 number of shared lists read for each page.

Each stored timeline is a Redis sorted set with up to 800 posts:

```text
key      timeline:{user_id}
member   post id + author id, 16 bytes; reposts add the original's two ids
score    creation time in milliseconds
```

Adding the same member again doesn't create a duplicate, so a worker can retry an insert safely. Don't use the post id as the score. Redis stores scores as doubles, which can't represent every integer above 2^53. A Snowflake id passes 2^53 about 25 days after its epoch. Near 2^60, doubles are 256 apart, so different ids can get the same score. A time in milliseconds fits exactly. Put the post id first in the member, with its most significant byte first. Posts with the same time then sort by id.

In Redis's compact [listpack](https://github.com/antirez/listpack/blob/master/listpack.md) format, a post without a repost takes 28 bytes: 18 for its member and 10 for its score. A list of 800 takes about 22.4 KB, and the memory allocator rounds that up to 24 KB. For 500M monthly users, that's about 12 TB, or 24 TB with one replica. Reposts add 16 bytes each, and this total excludes other overhead and spare capacity. The index in section 3 uses 8 TB for the same traffic.

> [!CAUTION]
> By default, Redis stops using the compact format when a sorted set has more than 128 members. Each entry then takes over 100 bytes ([Redis Memory Layout](../13-redis/03-how-a-key-is-stored-in-memory.md)). Raise `zset-max-listpack-entries` above 800, with room for an insert before the trim. Measure CPU use, because each insert then scans a longer list.

### Avoiding missed posts

> [!IMPORTANT]
> Start delivering new posts before you copy old ones. A post may arrive both ways, but the sorted set keeps only one copy.

**A new follower.** Sam starts following ben just as ben publishes `p912`:

![If Pixie copies ben's old posts before saving Sam's follower row, p912 can be missed by both the copy and fanout. Saving the row first means at least one of them includes p912.](assets/read-heavy-feeds/08-follow-race.svg)

If Pixie copies ben's posts before adding Sam to ben's follower list, `p912` can commit after the copy. Fanout can then read the follower list before Sam is added. Neither step delivers the post to Sam.

Add Sam to the list before copying the posts. If fanout doesn't see Sam, it must have read the list before Sam was added. Fanout reads the list only after `p912` commits, so the copy will include `p912`. Both reads must use current data, such as the shard's leader. Copying first missed the post in 7 of 20 possible orders. Running the two steps independently missed it in 10 of 60. Adding Sam first missed it in none of 20.

**A returning reader.** Pixie removed Sam's timeline after 30 days away, so it has to rebuild it:

1. Mark the timeline as `building`. From now on, fanout adds new posts to it.
2. Read older posts by the accounts Sam follows.
3. Add those posts to the sorted set without replacing it.
4. Mark it as `ready`. Until then, build Sam's pages with pull.

Keep the marker in the same Redis hash slot as the timeline, and use one script to check the marker and insert a post. If the marker is missing, fanout skips the insert, so a timeline with one new post can't look complete. If the rebuild replaced the set, it would erase posts added in the meantime. Remove the marker and timeline together, so an old `ready` marker can't make a missing timeline look complete.

Don't choose recipients from a list of active users that workers reload each hour. If Sam returned at 10:05, fanout could skip new posts until 11:00, even after the rebuild. That missed the new post in 3 of 6 possible orders. The marker method missed it in none of 15.

**An account that moves to pull.** When nova passes 100K followers, choose a post id where the **pull period** starts. Then switch in this order:

1. Each feed server starts reading `recent:{nova}` for posts from that id onwards, as well as stored timelines. Take any server that doesn't confirm the change out of service.
2. Workers add posts from that id onwards only to `recent:{nova}`. They still push older posts, even if those jobs run late. A worker that doesn't have the change yet can keep pushing, because feed servers read both places.

If workers switch first, feed servers that haven't changed miss nova's new posts. Switching at a time can also miss posts. A late job could add an older post only to `recent:{nova}`, where feed servers don't look for posts that old.

To move nova back to push, the workers go first:

1. Every worker starts pushing her posts and keeps adding them to `recent:{nova}`. Stop any worker that doesn't confirm the change.
2. After they've all confirmed, choose a future post id where the pull period ends. Feed servers stop using the list for posts from that id onwards. Once they've all confirmed, workers can stop adding posts from that id onwards to the list.

These are the results of checking every possible order, with two workers and each read split into two steps:

| Switch | Orders that missed a post |
| --- | ---: |
| To pull, workers first | 14 of 420 |
| To pull, feed servers first, with workers switching at a time | 32 of 840 |
| To pull, feed servers first, with workers switching at a post id | 0 of 840 |
| Back to push, feed servers first | 120 of 672 |
| Back to push, workers first, then a future post id | 0 of 504 |

Save the first post id and end id of every pull period. When a page overlaps one, read those posts from the shared list or the post database. Stopping after a few days isn't enough, because a reader who follows few accounts may have a timeline that goes back months. The shared list is also limited, so use the database when a page goes past its oldest entry. Remove duplicates, because a post near either end may be in both places.

**A Redis failover.** A promoted replica may be missing recent inserts that workers have already marked as finished. Find a point in the Kafka log before any of those inserts could have been lost. Replay from there for readers on that shard. If you can't find a safe point, mark its timelines as not ready and rebuild them. Until the repair finishes, build their pages with pull. [Redis Replication and Failover](../13-redis/07-replication-and-failover.md)

### Choosing a design

| | Recent-post index | Stored timelines with push and pull |
| --- | --- | --- |
| Main memory in one region | 8 TB across 57 replicas | 24 TB, plus overhead and shared lists |
| Work for new posts | 1M list updates/s across all replicas at peak | 2.7M inserts/s at peak, plus shared lists |
| Work for a page | One call that searches up to 5,000 authors' lists in memory | One timeline read, plus a shared list for each large account followed |
| What can delay a post | The log and each replica's update | The queue and the job ahead of it |
| History before using the database | 7 days | Up to 800 posts per reader, plus the shared lists' history |
| After losing a region | Use another region's full index | Rebuild timelines, or pay to keep copies |
| Extra data to keep correct | Each replica's position in the log | Follower lists, rebuild markers, pull periods and inserts lost in a failover |

Choose stored timelines when:

- the index needs too many servers to be affordable
- each reader needs their own data on each item, such as whether a notification has been read
- people often read far back, and the database can't handle those reads

These products use different designs:

| Product | Published design |
| --- | --- |
| [LinkedIn](https://engineering.linkedin.com/blog/2016/03/followfeed--linkedin-s-feed-made-faster-and-smarter) (2016) | Builds feeds at read time. In its tests, push needed 62 times as much data. Every data centre has all the timeline data. |
| [Facebook](https://engineering.fb.com/2015/03/10/production-engineering/serving-facebook-multifeed-efficiency-performance-gains-through-redesign/) (2015) | Usually has 20 in-memory servers in each full copy of recent activity. Other servers query, combine, filter and rank it. |
| [X](https://github.com/xai-org/x-algorithm/tree/main/thunder) (published code, checked in December 2026) | Keeps recent posts in memory, for 48 hours by default. When set to serve traffic, it catches up with Kafka before reporting that it's ready. |
| [Bluesky](https://jazco.dev/2025/02/19/imperfection/) (2025) | Pushes to stored timelines. Above a set limit, accounts that follow more people keep a smaller share of inserts: `min(limit / accounts followed, 1)`. |

The 2010 [Feeding Frenzy paper](https://sns.cs.princeton.edu/assets/papers/2010-sigmod-silberstein.pdf) has a rule for choosing between push and pull for each reader and author. It applies to feeds that show recent posts from each author:

```text
push when   reader's page loads / author's posts  >=  cost of one push / cost of one pull
```

Maya loads 30 pages a day and ben posts twice, so their ratio is 15. If a push and a pull cost the same, the limit is 1, so ben's posts should be pushed. For a news account that posts 100 times a day, the ratio is 0.3, so its posts should be pulled.

If the in-memory index made each pull 50 times cheaper than a push, the limit would be 50. ben's posts would then be pulled too. Push could still be cheaper for an account that posts once a month, with a ratio of about 900. This rule leaves out memory, shared calls and keeping the extra data correct. For Pixie, those favor the index.

## 11. Scaling and regions

### When the index is too large for one server

With five times as many posts, the 7-day index would need about 700 GB if the author map also grew five times. Split it by author into several shards. Maya follows 300 accounts, so almost every page would call every shard. Splitting today's index into four shards would use about 35 GB on each server, but each page would need four calls. Measure the extra CPU and network cost first.

For Following, each shard returns its newest 200 entries before the cursor. The newest 200 overall must be among them. If one shard doesn't reply, try another replica of that shard. If that also fails, return an error the app can retry. Otherwise the cursor could move past that shard's posts. Home can leave out a shard that misses its deadline.

Keep the replica and read time for each shard in the cursor, and check each shard using the rule from section 7. Posts below any shard's floor may be missing from that shard, so use the highest floor as the limit for the combined result. Read all older posts from the database.

More shards also make slow pages more common. If each call has a 1% chance of being slow, independently of the others, a page that uses 20 shards has an 18% chance of waiting for at least one (`1 − 0.99^20`). Once a call takes longer than its usual p95, send it to another replica too. Limit these extra calls to 5% of traffic, so they don't overload slow servers.

### Busy posts and long follow lists

nova's posts don't create a busy author list, because every replica has a copy and readers are spread across them. Loading her post can still overload one cache key. If each feed server keeps the post in memory for one second and combines requests that arrive at the same time, 1,000 feed servers make about 1,000 reads a second for that post. The number of readers doesn't change that. Her post's counts are updated separately, as described in [Counters and Analytics](13-counters-and-analytics.md).

Merging 5,000 accounts took about nine times as long as 300 in the test, 465 µs compared with 50 µs. Limit both the requests a replica handles and the accounts it looks up each second. Otherwise, a few people with long lists could slow everyone else down.

### Using several regions

![Maya's viewer record is in ap-northeast, with a synchronous copy in ap-southeast. Post changes from us-east reach each region's post replica before its local CDC updates a full index.](assets/read-heavy-feeds/09-regions.svg)

Each user has a **home region**, which has the leaders for their post and graph data and serves their feed. The figure shows Maya in ap-northeast and ben in us-east.

Each region has a full index. ben's `p912` is copied to the post database in ap-northeast, and CDC from that local database updates the local index. The local database therefore has the post before the index does. At peak, 18K post events a second × 200 bytes is 3.6 MB/s to send to each region, not counting full posts or media.

If any two of three regions must handle the peak, each needs capacity for 150K page loads a second. That's 19 replicas. To lose a zone as well, each region needs 10 in each of its three zones, or 30 in total. Across three regions, 90 replicas use 12.6 TB. Stored timelines would still use about 24 TB if a failed region's timelines were rebuilt, and about 48 TB if each region's timelines were also copied elsewhere.

Posts are copied to other regions asynchronously. If a region fails, the last few seconds of confirmed posts may be lost. Follow, block and mute transactions commit in two regions before they succeed. When Maya blocks lee, both shards' transactions wait for a second region. This makes blocks slower, and they can't finish if the second region is down. In return, losing one region can't undo a confirmed block.

If ap-southeast fails, Maya's graph changes can't finish until another region has a complete copy. Her feed keeps working. If ap-northeast fails, move Maya to ap-southeast:

1. A consensus group with members in all three regions raises the ownership number, or **epoch**, for Maya's graph data. ap-southeast then refuses changes from the old epoch. The old leader can't commit anything else without that copy.
2. Wait until the old leader's lease ends, allowing for clock differences. Feed servers in ap-northeast must stop using its graph data and viewer cache by then, so they can't keep serving old blocks. [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md)
3. Make the ap-southeast copy the new leader. Send Maya's requests there, with the new epoch in her viewer-cache key so old records aren't reused.
4. Let viewers back in gradually, because their first requests read the graph database. Reads can start now, but new graph changes wait until another region has a complete copy.

ap-southeast already has a full index, so it doesn't need to rebuild any timelines. Posts are different, because the old post leader can commit without a second region. Before ap-southeast takes over posts whose home was ap-northeast, wait until that leader's write lease has ended. [Multi-Region and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md)

A new region can't use cursors from the old one, because each stores an old index replica and read time. Following can continue when a local replica's applied-through time passes the previous read. If the region's failure lost posts, the app has to refresh instead. Home starts a new ranked list.

## 12. Failures and recovery

| Problem | What to check | What to do |
| --- | --- | --- |
| New posts appear late | Each partition's progress on every replica, then its CDC and Kafka delays | If one replica is behind, replace it. If all replicas are behind on the same partition, fix its CDC or Kafka path. Existing posts still load. |
| Every replica stops at the same event | The event's offset, format and index version | Roll back if the new version caused it. Otherwise, save the event for repair and skip it. Use its id to add the post from the database, or rebuild the index from a snapshot. Release new versions to one replica first. |
| A deleted post still appears | Its versions in the database and cache, regional CDC delay and in-process cache | Clear the cache again after the local replica applies the delete. Check whether something is saving without a lease. |
| A blocked account still appears | Both block records, any 202 response, the viewer cache and a repost's original author | Finish the block on both shards and clear both viewer records. Check that cache misses read the leader. |
| Following skips a post | When it committed, when it was indexed, and the cursor's replica and read time | Check whether the post arrived more than 60 seconds late or a different replica was used too early. |
| Index requests slow down | Requests and account lookups per replica, warm-up status and p99 | Reduce Home's candidates first, reject extra requests and add warm replicas. Don't shorten Following's results without moving its cursor correctly. |
| Home gets worse without errors | How often each fallback is used | Fix the service that's missing its deadline. Compare results by model and app version. |

Use a test account in each region to publish a post regularly. Measure how long it takes to appear in a follower's feed. For a sample of Following pages, compare the ids with a database merge. Use the same viewer record and a range of older posts that every region has applied. This can find missing posts that latency and error rates won't show. Investigate each difference, because someone may have deleted a post or changed their privacy between the two reads.

## 13. Rollout, cost and ownership

### Growing the system (S1)

Start with one PostgreSQL database and build each page when someone asks for it. The primary keys on `following` and `posts` support this query:

```sql
SELECT p.*
FROM following f
CROSS JOIN LATERAL (
  SELECT * FROM posts
  WHERE author_id = f.account_id AND post_id < :cursor
  ORDER BY post_id DESC
  LIMIT 25
) p
WHERE f.user_id = :viewer AND f.state = 'active'
ORDER BY p.post_id DESC
LIMIT 25;
```

This finds candidates, and the checks in section 8 still apply. Include Maya's own account in the same way as the accounts she follows. Then grow in this order, when each change is needed:

1. When these lookups become too expensive, add the outbox, CDC and index. Compare index results with the database for a range both have applied. Explain every difference, then move viewers over in small groups.
2. When one database can't keep up, move posts and graph data into shards. Copy one logical shard, catch up on its changes, block writes to the old copy and switch. [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md)
3. Add Home ranking. Test it without showing the results, then give it to a small group of viewers. Keep newest first as a fallback.
4. If the index gets too large or takes too long to start, build a sharded version beside it. Compare both, move viewers gradually, and keep the old one updated so you can switch back.
5. Add regions. Copy the data, build each index and test a failover before moving people to a new home region.

After the index takes over, the database can't handle all 90M author lookups a second at peak. To roll back an index version, use the previous index, and keep it running until the new one has handled a peak. Keep the database path for older posts and small comparisons.

### What drives the cost (S2)

| Cost | What increases it | How to reduce it |
| --- | --- | --- |
| Index | Peak requests, accounts per request and days kept | Keep fewer days or leave out replies. More shards use less memory per server but more calls. |
| Ranking | New lists × posts ranked × model cost | Filter more posts first, or rank fewer. |
| Caches | Page loads, post size and active viewers | Use smaller records and group lookups by shard. Keep busy posts in memory briefly. |
| Post database and media | Posts, file sizes and downloads | Move old posts to cheaper storage and keep media in a CDN. |

```text
cost per 1,000 page loads = hourly cost of feed, index, ranking and cache servers
                            / page loads per hour × 1,000
```

Cutting the index from 7 days to 2 reduces each replica from 140 GB to 44 GB. With 57 replicas, the total falls from 8 TB to about 2.5 TB. Pixie still needs 57 replicas if each one can handle only 8,000 requests a second, so this mainly saves memory. Compare that with the cost of more database reads for older posts.

### Team responsibilities (S3)

| Team | What it runs | What other teams can rely on |
| --- | --- | --- |
| Posts | Posts, requests, outbox, CDC and post cache | Retries return the same post. Each author's events stay in order. Delete status is clear. |
| Social graph | Follows, blocks, mutes and viewer records | Viewer records include completed changes. Block status is clear. |
| Index | Index replicas, snapshots and routing information | `Recent(accounts, before, limit)` returns entries, the floor, replica id, restart number, read time and applied-through time. |
| Feed | Pages, cursors, fallbacks and final visibility checks | Every returned post has passed the checks in section 8. |
| Recommendations and ranking | Candidates, features and models | It responds before the deadline, and the feed team still decides who can see each post. |

The feed team checks visibility for every source, so adding a recommendation source can't skip those checks.

### Main tradeoffs

| Choice | Alternative | When to change it |
| --- | --- | --- |
| A full index on every replica | Split it by author, which uses less memory per server but needs several calls for each page | The index no longer fits, or new replicas take too long to start |
| Return an error if the viewer record can't be read | Use an old viewer record, which might ignore a recent block | The product allows that risk for a stated time |
| Graph changes wait for a second region, but posts don't | Also wait for posts, so publishing is slower and needs both regions | Losing a few seconds of posts is no longer acceptable |
| Save 200 ranked posts for each Home list | Rank smaller groups while the viewer scrolls, excluding posts already shown | The model needs to respond to what the viewer just did |

## 14. Canonical prompts

| Prompt | What changes |
| --- | --- |
| X or Threads | Reposts and replies matter more. Decide which replies to include, and group posts from the same conversation. |
| Facebook News Feed | Posts come from friends, groups and pages. Custom audiences need their own visibility check. |
| Instagram | Photos and videos make media delivery a larger part of the work. Stories need an expiry check on every read. |
| LinkedIn | A connection's comment or like can make a post a candidate. Store that activity in the index by the person who did it. |
| Reddit | Index posts by community. Ranking also needs vote counts and post age. |
| TikTok's For You | Most posts come from accounts the viewer doesn't follow, so recommendations matter more than the followed-account index. |
| Notification inbox | Each person needs their own read status, so a stored list for each recipient fits well. [Notification System](10-notification-system.md) |

## 15. Interview drill

Try the question before reading the answers below. For a 45-minute drill, spend 4 minutes on scope, 5 on the data and API, 13 on the main design, 19 on one or two deep dives and 4 on a recap. Start the deep dives with the index size and merge, or the visibility checks. Follow the interviewer's lead if they choose another topic. The [interview layout](../12-curriculum/05-interview-and-foundation-layouts.md) has a 60-minute version.

<details><summary>Draw and explain the design in 90 seconds.</summary>Save a post and its outbox row in one transaction on the author's shard. CDC sends the change through Kafka to every index replica. Each replica keeps 7 days of small entries in memory, grouped by author. To build a page, load the viewer record and merge followed authors' entries in one replica. For Home, add recommendations and save a ranked list. Check every post before returning it. Two important failures are a replica falling behind, which can cause gaps between pages, and an old cache write that brings back a deleted post. A common mistake is to check only the person who reposted something, and not its original author.</details>

<details><summary>nova has 40 million followers. How many index updates does her post need?</summary>One in each replica, the same as ben's. In this design, that's 57 updates in one region. The number of followers doesn't change it. Loading nova's popular post can still overload one cache key, so feed servers briefly keep a copy in memory.</details>

<details><summary>Why is 500M posts × 200 followers too low an estimate for push?</summary>It gives every account the same weight, but posts from accounts with more followers need more inserts. Count posts by their author's followers. In the example, the total is 287B inserts a day. Authors with at least 100K followers make 0.05% of the posts and need 54% of the inserts.</details>

<details><summary>Maya follows ben, who reposts lee. She blocked lee. Why must Pixie check both accounts?</summary>Maya follows ben, so checking only ben would show the repost. lee is the original author, and Maya's block must hide lee's post too. Pixie also checks that both accounts and posts are active and visible to her.</details>

<details><summary>Replica B's applied-through time is later than A's. Can B serve Maya's next page?</summary>Not based on that alone. A's time follows its slowest partition, so A may have newer posts from other partitions that B doesn't have. Stay on A if it's available and hasn't restarted. Otherwise, B's applied-through time must be later than the previous page's read time, plus an allowance for clock differences.</details>

<details><summary>A post gets its id before p931 but commits after p931 appears. Why can a refresh miss it?</summary>If the refresh asks only for ids above p931, it skips the older id. Start at the newest post and read down to 60 seconds before p931. Remove duplicates by id. Posts more than 60 seconds late can still be missed, so measure and alert on the delay.</details>

<details><summary>Why can a cache lease still save a deleted post?</summary>A lease rejects a reader who started before the key was removed. A later reader can get a new lease, then read an old post from a lagging replica. In the home region, read the leader. In other regions, clear the cache after the local replica applies the delete.</details>

<details><summary>Sam follows ben while ben publishes. In a push design, why add Sam to the follower list first?</summary>If fanout misses Sam, it read the list before Sam was added. ben's post had already committed by then, so the copy that follows will include it. Both reads need current data. Fanout and the copy might both add the post, but the sorted set keeps only one copy.</details>

<details><summary>You keep 2 days of posts instead of 7. What happens to the replica count?</summary>Each replica uses about 44 GB instead of 140 GB. If its limit is still 8,000 requests a second, Pixie still needs 57 replicas. The change mainly saves memory, but more pages may need the database for older posts. Measure both costs.</details>

<details><summary>When would you use stored timelines instead?</summary>Use them when the index needs too many servers to be affordable, each item needs its own state for each reader, or people often read far back and the database can't handle those reads. Include the cost of memory and inserts, plus the work to keep follower lists, rebuilds and pull periods correct.</details>

<details><summary>You move nova to pull in a push design. Who changes first, and how do workers decide where each post goes?</summary>Feed servers start reading her shared list first, and any that don't confirm leave service. Workers then use the post id: posts before the start id are still pushed, and later ones go only to the list. If workers switched at a time, a late job could put an older post where feed servers don't look. To go back, every worker starts pushing before anyone chooses the end id.</details>

## 16. Related notes

- [Indexes, Copies, and Caches](../03-data-modeling/02-indexes-copies-and-caches.md) introduces push and pull, and [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md) covers busy keys.
- [Kafka Topics, Partitions, and the Log](../14-kafka/01-topics-partitions-and-the-log.md) explains the order of events. [Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md) covers outboxes, replay and repair.
- [Unique ID Generation](../05-scaling-data/06-unique-id-generation.md) explains Snowflake ids and clock problems.
- [The Architecture Twitter Uses to Deal with 150M Active Users](https://highscalability.com/the-architecture-twitter-uses-to-deal-with-150m-active-users/) (2013) describes timelines of up to 800 entries in Redis. A post could take up to 5 minutes to reach all 31 million of Lady Gaga's followers.
