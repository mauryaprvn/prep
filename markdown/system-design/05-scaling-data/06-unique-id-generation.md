# Unique ID Generation

A posts service keeps every post in a `posts` table whose primary key is `post_id BIGINT`. The column is an identity column, so while the table lives in one PostgreSQL database each insert takes its `post_id` from a counter the database keeps. This note follows that service as it grows to 16 database shards and 40 application servers that accept 50,000 posts a second at peak. Once no single database sees every insert, something else has to keep the IDs distinct.

The service wants four properties from `post_id`:

1. Unique across all shards for the life of the system.
2. Fits in a signed 64-bit integer, because the column is `BIGINT` and other services store it as an `int64`.
3. Sorts roughly by creation time, because the feed pages with `WHERE post_id < :cursor ORDER BY post_id DESC`, as in [Read-Heavy Feeds](../10-problems/02-read-heavy-feeds.md).
4. Costs no network round trip per ID when a post is created.

## 1. One database and one counter

### How a sequence hands out values

A PostgreSQL identity column is backed by a **sequence**, a small database object that holds a 64-bit counter. Each insert calls `nextval`, which increments the counter and returns the new value. Two sessions that call `nextval` at the same moment get different values, because the increment is atomic inside the database.

`nextval` runs outside the inserting transaction. If the transaction aborts, the value it took isn't given back, so the table ends up with gaps: posts 100 and 102 exist, and 101 belonged to an aborted insert. A crash can also skip values, so a sequence never gives gapless numbering.

A sequence created with `CACHE 20` gives each session 20 values at a time, to save trips to the shared counter. Session A takes 1 to 20 and session B takes 21 to 40, so B's first insert gets 21 while A is still on 2. The values stay distinct, and their order across sessions no longer matches the order of the inserts.

MySQL's InnoDB `AUTO_INCREMENT` also loses values on rollback and keeps the gaps. Before MySQL 8.0 the counter lived only in memory, and after a restart InnoDB set it from `MAX(id)` in the table. If the newest posts had been deleted, a restart gave their IDs to new posts. MySQL 8.0 writes the counter's maximum to the redo log each time it changes, so a restart continues from where it was.

### Allocation order differs from commit order

A search indexer copies new posts into the search index. It remembers the highest `post_id` it has read and polls for anything above it. Two posts are created at the same time:

![Timeline from 09:30:00.000 to .400. T1 takes post ID 101 at .000 and commits at .300 after writing photo rows. T2 takes 102 at .020 and commits at .060. The search indexer polls post_id > 100 at .100, sees 102 and sets its cursor to 102. At .400 it polls post_id > 102 and sees nothing, so 101, which became visible at .300, is never read.](assets/unique-id-generation/01-allocation-vs-commit-order.svg)

T1 takes 101 at 09:30:00.000 and spends 300 ms writing photo rows before it commits. T2 takes 102 at .020 and commits at .060. At .100 the indexer reads `post_id > 100`, finds 102, and moves its cursor to 102. Post 101 commits at .300, and every later poll asks for `post_id > 102`, so 101 never reaches the search index.

The sequence orders values by when `nextval` was called, and readers see rows in the order their transactions commit. A consumer that must see every row reads the database's change log instead, as described for change data capture in [Messaging and Streams](../08-async/01-messaging-and-streams.md), because the log is in commit order.

> [!WARNING]
> `WHERE id > :last_seen` skips any row whose transaction took its ID before the row at `:last_seen` and committed after it. Nothing reports the skipped row.

### What breaks with more than one database

The posts table is then split across 16 databases. If each shard keeps its own identity column, shard 3 and shard 7 both start at 1, and both create a post 5001. A share link `/p/5001` no longer names one post.

The shard can't be chosen by `post_id` either. Routing an insert by a hash of `post_id` needs the ID before the insert, and the shard's sequence only produces it during the insert, so the service needs an ID it can create before it knows which database the row goes to.

One database has a smaller version of the same problem. With asynchronous replication, a failover can lose the last writes the old primary accepted, as [Replication](01-replication.md) describes, and with them the sequence advances that went with those writes. The new primary can hand out some of those values again. If post 9001 had already been sent to a cache or a Kafka topic before the failover, 9001 now names two different posts.

## 2. Splitting the number space between servers

Flickr solved the cross-shard problem in 2010 with **ticket servers**, MySQL databases whose only job is to hand out IDs. Each holds a table `Tickets64` with an auto-increment `id` column and a unique `stub` column, and an application gets an ID with two statements:

```sql
REPLACE INTO Tickets64 (stub) VALUES ('a');
SELECT LAST_INSERT_ID();
```

`REPLACE` deletes the row with stub `'a'` and inserts it again, so the table always holds one row while its auto-increment counter keeps rising. Flickr ran two ticket servers, both with `auto-increment-increment = 2`. The one with `auto-increment-offset = 1` handed out odd numbers and the one with offset 2 handed out even numbers. Applications alternated between them and used whichever was up.

With N servers, server `k` issues `k`, `k + N`, `k + 2N`, and so on. No two servers can produce the same number, and no server talks to another.

The scheme still puts a database round trip and a write on the path of every ID, 50,000 a second at the service's peak. The counters also drift apart. If the odd server takes more traffic, it reaches 900,001 while the even server is at 700,000, so IDs stop sorting by creation time across servers. Growing to three servers changes N, and the new layout has to start above every value already handed out.

## 3. Handing out blocks of IDs

The round trip per ID goes away if each server takes many IDs at once. One database holds an allocator table with a row per ID space:

```sql
CREATE TABLE id_blocks (name TEXT PRIMARY KEY, next_id BIGINT NOT NULL);

-- take the next 1,000 IDs
UPDATE id_blocks SET next_id = next_id + 1000
WHERE name = 'post'
RETURNING next_id - 1000 AS block_start;
```

The `UPDATE` takes a row lock, so two servers that run it at once are serialized and get different blocks. Each server keeps the start and end of its block in memory and hands out IDs from it under a local mutex, with no network call.

![An allocator table id_blocks with one row, post, next_id 2001. Server A's update moves next_id to 3001 and returns block 2001-3000. Server B's update moves it to 4001 and returns 3001-4000. A's second update, made when 10% of its block is used, returns 4001-5000. Server A shows current block 2001-3000 with next ID 2101 and next block 4001-5000. Server B shows current block 3001-4000 with next ID 3061. Below, posts in creation order get IDs 2098 (A), 3058 (B), 3059 (B), 2099 (A), 3060 (B), 2100 (A).](assets/unique-id-generation/02-block-allocation.svg)

The row starts at `next_id = 2001`. Server A's update moves it to 3001 and returns 2001, so A owns 2001 to 3000. Server B's update moves it to 4001, and B owns 3001 to 4000. When A has used 10% of its block, it fetches the next one, 4001 to 5000, in the background, so it never waits on the allocator when the current block runs out. Meituan's Leaf ID service uses the same 10% trigger.

PostgreSQL can serve as the allocator without a table: a sequence created with `INCREMENT BY 1000` returns the start of a new block on each `nextval`.

### Sizing the block

A block has to last as long as the allocator might be unavailable. At 50,000 posts a second over 40 servers, each server uses 1,250 IDs a second. To keep working through a 5-minute allocator outage, a server needs 1,250 × 300 = 375,000 IDs in hand, so it takes blocks of that size and prefetches at 10%.

A server that crashes loses the unused part of its block, which leaves a gap of up to 375,000 values. The 63 bits of a positive `BIGINT` hold about 2.5 × 10^13 blocks of that size, so the gaps never come close to using up the space.

### What the IDs say about order

Inside one server the IDs increase. Across servers they sort by block. The strip at the bottom of the figure shows posts in creation order: A's 2098, then B's 3058 and 3059, then A's 2099. Sorted by ID, every post from A's block comes before every post from B's, whatever time each was created, and the feed's `ORDER BY post_id DESC` would show a post from an hour ago above one from a second ago. Block allocation gives compact IDs and doesn't depend on any clock, and it gives up property 3.

> [!IMPORTANT]
> The allocator row must not lose an update on failover. If the allocator database fails over to a replica that never received A's update, the new primary hands 2001 to 3000 to another server while A is still using them, and both servers issue the same IDs.

The allocator needs synchronous replication or a store built on consensus, such as etcd, even when the posts database doesn't. A lost post write loses one row. A lost allocator update duplicates every ID in a block.

<details><summary>Server A restarts after issuing 2001 to 2140 from its block. What does it do next, and what happens to 2141 to 3000?</summary>It runs the allocator UPDATE again and gets whatever block is next, for example 5001 to 6000. The values 2141 to 3000 are never issued and remain a gap. A can't resume at 2141, because it kept its position only in memory, and the posts table can't tell it how far it got: the IDs it issued are spread over 16 shards, and some belonged to inserts that hadn't committed when it crashed.</details>

## 4. Building the ID from time, worker and sequence

Twitter's Snowflake (2010) packs three fields into a 64-bit integer: a millisecond timestamp, the ID of the process that made it, and a counter for IDs made in the same millisecond. The process ID is called the **worker ID**. Two IDs from different workers differ in their worker bits, and two IDs from the same worker differ in their timestamp or their sequence. So the IDs are unique as long as two conditions hold:

1. No two running generators share a worker ID (section 5).
2. A worker never uses the same timestamp and sequence twice (section 6).

Neither condition needs a network call per ID, and because the timestamp is in the high bits, the IDs sort by creation time.

### The layout, with one ID

The service uses Twitter's split: 1 sign bit, 41 bits of milliseconds, 10 bits of worker ID and 12 bits of sequence. Its timestamp counts from a custom epoch of 2024-01-01 00:00:00 UTC, which is 1,704,067,200,000 ms after the Unix epoch.

![The 64 bits of post ID 384999358980050949. Bit 63 is the sign bit, 0. Bits 62 to 22 are the timestamp, 91,791,000,123 ms after 2024-01-01, which is 2026-11-28 09:30:00.123 UTC. Bits 21 to 12 are worker 37. Bits 11 to 0 are sequence 5, the sixth ID in that millisecond. Encode: id = t << 22 | worker << 12 | sequence. Decode: t = id >> 22, worker = (id >> 12) & 1023, sequence = id & 4095. 41 bits of ms cover 69.7 years, ending 2093-09-06; 10 bits allow 1,024 generators; 12 bits allow 4,096 IDs per ms per worker.](assets/unique-id-generation/03-snowflake-layout.svg)

Worker 37 creates a post at 2026-11-28 09:30:00.123 UTC, the sixth post it has created in that millisecond. The timestamp field holds 1,795,858,200,123 − 1,704,067,200,000 = 91,791,000,123 ms. The sequence starts at 0 in each millisecond, so the sixth post gets 5. Shifting each field into place and combining them gives 384,999,358,980,050,949. Decoding shifts the fields back out, so any service can read when and where an ID was made without a lookup.

### Generating IDs

```go
package snowflake

import (
	"fmt"
	"sync"
	"time"
)

const (
	epochMs      = 1704067200000 // 2024-01-01T00:00:00Z
	workerBits   = 10
	sequenceBits = 12
	maxWorker    = 1<<workerBits - 1   // 1023
	maxSequence  = 1<<sequenceBits - 1 // 4095
	timeShift    = workerBits + sequenceBits
)

type Generator struct {
	mu       sync.Mutex
	worker   int64
	lastMs   int64
	sequence int64
}

func New(worker int64) (*Generator, error) {
	if worker < 0 || worker > maxWorker {
		return nil, fmt.Errorf("worker %d outside 0..%d", worker, maxWorker)
	}
	return &Generator{worker: worker, lastMs: -1}, nil
}

func (g *Generator) Next() (int64, error) {
	g.mu.Lock()
	defer g.mu.Unlock()

	now := time.Now().UnixMilli() - epochMs
	if now < g.lastMs {
		return 0, fmt.Errorf("clock moved back %d ms", g.lastMs-now)
	}
	if now == g.lastMs {
		g.sequence = (g.sequence + 1) & maxSequence
		if g.sequence == 0 { // 4,096 IDs already issued in this millisecond
			for now <= g.lastMs {
				now = time.Now().UnixMilli() - epochMs
			}
		}
	} else {
		g.sequence = 0
	}
	g.lastMs = now
	return now<<timeShift | g.worker<<sequenceBits | g.sequence, nil
}

func Decode(id int64) (created time.Time, worker, sequence int64) {
	return time.UnixMilli(id>>timeShift + epochMs),
		id >> sequenceBits & maxWorker,
		id & maxSequence
}
```

The mutex makes reading and updating `lastMs` and `sequence` one step for every goroutine in the process. A call in a new millisecond resets the sequence to 0. A call in the same millisecond increments it, and if the increment wraps to 0, all 4,096 values are used, so the call spins until the clock reaches the next millisecond. A call that finds the clock behind `lastMs` returns an error, and section 6 shows a version that keeps issuing instead.

### What the field widths allow

41 bits of milliseconds cover 2^41 ms, or 69.7 years, so this epoch lasts until September 2093. Counting from the Unix epoch would have spent 54 of those years before the service existed and run out in September 2039, so Snowflake-style layouts count from an epoch of their own. The 10 worker bits allow 1,024 generators at once. The 12 sequence bits allow 4,096 IDs per worker per millisecond, 4.1 million a second. At the service's peak each server issues 1.25 IDs per millisecond, so the sequence rarely passes 1 and the spin loop almost never runs.

The top bit stays 0. PostgreSQL's `BIGINT` and Java's `long` are signed, and an ID with the top bit set would be negative and sort before every older ID.

Each bit moved from the worker field to the sequence halves the number of workers and doubles the IDs each worker can make per millisecond. Two published layouts:

| Field | Twitter Snowflake (2010) | Discord |
| --- | --- | --- |
| Timestamp | 41 bits, ms since 2010-11-04 01:42:54.657 UTC | 42 bits, ms since 2015-01-01 00:00:00 UTC |
| Machine | 5 bits datacenter, 5 bits worker | 5 bits worker, 5 bits process |
| Sequence | 12 bits | 12 bits |
| Top bit | always 0 | part of the timestamp |

Discord uses the top bit for time and treats its IDs as unsigned. Its API returns every ID as a string, for the reason section 10 explains.

<details><summary>A service peaks at 10 million IDs a second spread over 8 machines. Does the 41/10/12 layout fit? What would you change at 40 million a second on the same 8 machines?</summary>At 10 million a second each machine issues 1.25 million a second, or 1,250 per millisecond, under the 4,096 limit, and the fleet uses 8 of the 1,024 worker IDs. At 40 million each machine needs 5,000 per millisecond, so every millisecond would fill and the generator would spin. Move bits from the worker field to the sequence: 7 worker bits (128 workers) and 15 sequence bits (32,768 per millisecond). Running several generator processes per machine, each with its own worker ID, also works.</details>

## 5. Assigning worker IDs

The worker ID is the only part of a Snowflake ID that needs coordination, and the IDs are unique only if no two running generators hold the same one at the same time.

| Method | Unique when | Fails when |
| --- | --- | --- |
| A config value per host | an operator assigns each value once | an autoscaler starts copies of one image, all carrying the same value |
| Kubernetes StatefulSet ordinal (`posts-0` to `posts-39`) | all pods belong to one StatefulSet in one cluster | a second cluster or region runs the same StatefulSet and also has `posts-3`; reserve datacenter bits, as Twitter's 5 + 5 split does |
| A hash of the hostname into 10 bits | never guaranteed | two of 40 pods share a value with probability 53% |
| A lease from etcd, ZooKeeper or a database row | the holder stops issuing before its lease ends | a holder pauses past the end of its lease, shown below |

Hashing the hostname gives each pod a random value out of 1,024, which makes worker assignment a birthday problem. Forty pods form 780 pairs, each pair collides with chance 1/1,024, and the chance that at least one pair collides is 1 − e^(−780/1,024) ≈ 53%. Meituan's Leaf avoids this by giving each host a ZooKeeper persistent sequential node and using the node's sequence number as the worker ID, so a host that restarts gets the same ID back.

### A paused process and its lease

A lease gives a process a worker ID for a fixed time, 10 s here, and the process renews it before it runs out. When a process dies, its lease expires and the ID becomes free for a new process. A process that stops without dying breaks this:

![Two timelines over 30 seconds. Without a deadline: process A issues IDs until 4 s, is paused from 4 s to 19 s, then resumes and issues again. The lease on worker 37 is held by A until 10 s and by B from 12 s. Process B issues from 12 s. From 19 s to 24 s A and B both put worker 37 and the same timestamps into IDs. With a deadline: A's deadline is 9 s; when it resumes at 19 s it sees 19 s is past 9 s and stops. B issues from 13 s, 12 s plus a 1 s margin. An ID that A built at 3.999 s and returned after the pause carries 3.999 s, which B never issues.](assets/unique-id-generation/04-worker-lease-overlap.svg)

Process A holds worker 37 on a lease that ends at 10 s. At 4 s it stops for 15 s, because of a long garbage-collection pause or because its VM is frozen during live migration, and it can't renew. The lease service sees the lease expire at 10 s, and at 12 s process B acquires worker 37 and starts issuing. At 19 s A resumes. It doesn't know any time has passed, so it keeps issuing with worker 37. From 19 s to 24 s, A and B both put worker 37 and the current millisecond into their IDs, and the first ID each makes in a millisecond has sequence 0, so they produce identical IDs.

The fix uses the timestamp each ID already carries. A records the time it sent its last renewal, 0 s, and computes a deadline: that time plus the 10 s TTL, minus a 1 s margin for clock skew, which gives 9 s. Before it puts a timestamp into an ID, it compares that timestamp with the deadline and refuses to issue past it. When A resumes at 19 s, its clock reads 19 s, which is past 9 s, so it stops and asks for a new lease. B, after acquiring worker 37 at 12 s, waits out the same 1 s margin and issues only timestamps from 13 s on.

The comparison has to use the same clock reading that goes into the ID. A pause anywhere inside `Next` then causes no duplicate: an ID that A built at 3.999 s and returned after the pause carries 3.999 s, and B never issues a timestamp below 13 s. The embedded timestamp keeps the two holders' IDs apart, the job a fencing token does for a storage write in [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md). The margin has to exceed the clock skew between A and B; that note covers what leases do when it doesn't.

### Where a duplicate shows up

If posts are sharded by `post_id`, two posts with the same ID hash to the same shard, and the primary key rejects the second insert with a duplicate-key error. The failure is visible, and the service can retry the post with a new ID. If posts are sharded by `user_id`, the two posts belong to different users and land on different shards. Both inserts succeed, and nothing reports a problem until a lookup by `post_id` finds two rows or a cache returns the wrong post.

## 6. When the clock moves backwards

`Next` refuses to issue when the clock reads earlier than `lastMs`, because the timestamps between the clock's reading and `lastMs` were already used, with sequences starting at 0. A wall clock moves backwards in several ordinary ways. NTP corrects small offsets by running the clock slightly slow until it is right, but `ntpd` steps the clock in one jump when the offset exceeds 128 ms. A VM restored from a snapshot can resume with a clock behind the one it stopped with. An operator can set the clock by hand.

![Three graphs of ID timestamp against true time from .300 to .900, with the wall clock dashed: it rises to .500, drops to .300, and rises again. No check: the worker issues timestamps .300 to .500 a second time. Refuse until past .500: no IDs between true time .500 and .700. Stay at .500 until past it: the timestamp holds at .500 from true time .500 to .700 and then follows the clock, so IDs stay unique and increasing.](assets/unique-id-generation/05-clock-step-back.svg)

Worker 37 issues about one ID per millisecond, and its clock steps back 200 ms at 09:30:00.500.

With no check, the worker reissues every timestamp from .300 to .500. In each of those milliseconds the first ID gets sequence 0 again, which repeats the ID it issued 200 ms earlier. The check in `Next` prevents this.

Refusing until the clock passes .500 keeps every ID unique, and the worker issues nothing for 200 ms. Twitter's original Snowflake did this: it raised an error and rejected requests until the clock passed the last timestamp it had used. Leaf waits up to twice the offset when the clock is at most 5 ms behind and raises an error otherwise. Refusing suits steps of a few milliseconds. A 200 ms step means 200 ms of failed post creations on that server.

Staying at .500 means the worker keeps issuing IDs with the last timestamp it used and counts up the sequence. It issues about 200 IDs in those 200 ms, which fit in sequence numbers 0 to 4,095 of millisecond .500. If the sequence fills, the worker moves its timestamp to .501 without waiting for the clock. IDs stay unique and increasing, and their timestamps run ahead of the wall clock until it catches up. The change to `Next` replaces the error and the spin loop:

```go
	now := time.Now().UnixMilli() - epochMs
	if behind := g.lastMs - now; behind > 0 {
		if behind > maxLeadMs { // for example 1,000
			return 0, fmt.Errorf("clock %d ms behind last issued ID", behind)
		}
		now = g.lastMs // stay in the last millisecond issued
	}
	if now == g.lastMs {
		g.sequence = (g.sequence + 1) & maxSequence
		if g.sequence == 0 {
			now++ // millisecond full: move to the next one without waiting
		}
	} else {
		g.sequence = 0
	}
	g.lastMs = now
```

`maxLeadMs` bounds how far the IDs' timestamps can run ahead of the clock. A backward step of seconds usually means something is wrong with the host, and IDs whose timestamps are minutes in the future would sort above posts created after them on other servers, so past the bound the generator refuses.

### Restarts lose `lastMs`

`lastMs` lives in memory. Suppose worker 37 issues IDs up to 09:30:00.500, the clock steps back 200 ms, and the process restarts at true time .600 with its clock reading .400. The new process starts with no `lastMs`, issues timestamps .400 to .500 again with sequences from 0, and repeats IDs the old process issued. The check inside `Next` can't see this.

The fix is to record a high-water mark outside the process before using it. Every 3 s, the generator writes "I may issue timestamps up to now + 3 s" to durable storage, such as its lease record or a local file, and never issues past the value written. On startup it reads the value and waits until its clock passes it. A restart costs at most 3 s of waiting, and no timestamp is reused across processes. Leaf does something weaker: each node writes its current time to ZooKeeper every 3 s and refuses to start if its clock is behind the recorded time. That catches large backward steps, and a step smaller than the reporting interval passes the check.

> [!TIP]
> Go's `time.Now()` carries a monotonic clock reading, and `time.Since(start)` uses it, so the result never goes backwards within one process. A generator can compute its timestamp as the start time plus `time.Since(start)` and ignore steps to the wall clock while the process runs. This doesn't help across restarts, and it keeps whatever error the wall clock had at startup.

## 7. Random IDs: UUIDv4, UUIDv7 and ULID

A random ID needs no worker ID, and it doesn't need the clock to be unique. Each generator picks bits at random, and two generators produce the same ID only by chance. That chance follows the birthday bound: among `n` IDs with `b` random bits, the probability that any two are equal is close to

```text
p ≈ 1 − e^(−n² / 2^(b+1))
```

| ID | Random bits | IDs generated | Chance of any duplicate |
| --- | --- | --- | --- |
| UUIDv4 | 122 | 10^12 | 9.4 × 10^-14 |
| UUIDv4 | 122 | 10^15 | 9.4 × 10^-8 |
| Random positive `BIGINT` | 63 | 10^8 | 5.4 × 10^-4 |
| Random positive `BIGINT` | 63 | 10^9 | 5.3% |

A random 63-bit ID has a 5% chance of a duplicate by a billion rows, a count the posts service would reach in under six hours at its peak rate. A Snowflake ID uses the same 63 bits and never collides, because the worker and sequence fields make it unique by construction. Random IDs are safe at any realistic count only at about 128 bits.

A **UUID** is 128 bits. Version 4, defined with the other versions in [RFC 9562](https://www.rfc-editor.org/rfc/rfc9562.html), uses 6 bits to mark the version and variant and fills the other 122 at random.

### The random source sets the real number of bits

The table assumes every bit comes from a good random source. Until late 2015, V8's `Math.random` used an algorithm called MWC1616, which produced only 2^32 distinct values per call and, from a badly chosen starting state, repeated its whole sequence in fewer than 40 million calls. IDs built from it collided far sooner than their length suggested, and a public report of such collisions led V8 to replace it with xorshift128+ in Chrome 49. The same failure appears on servers when a VM is cloned or a process forks after seeding a random generator in user space: both copies continue the same sequence. Draw IDs from the operating system's source, as `crypto/rand` in Go and `uuid.uuid4()` in Python do.

### UUIDv4 in a database

A UUIDv4 primary key takes 16 bytes against 8 for a `BIGINT`. In InnoDB every secondary index entry stores the primary key, so each secondary index also grows by 8 bytes per row. As text a UUID takes 36 characters, so store it in PostgreSQL's `uuid` type or MySQL's `BINARY(16)`. Its random value also places each insert at a random position in the primary-key B-tree. Once the index is larger than memory, inserts read random pages and split pages across the whole tree, which [Composite and Covering Indexes](../03-data-modeling/08-composite-and-covering-indexes.md) covers in detail. Section 8 shows the store where that randomness helps.

### UUIDv7: a timestamp in front of the random bits

UUIDv7, also defined in RFC 9562, puts a 48-bit Unix timestamp in milliseconds in the first bits:

```text
 48 bits      4 bits  12 bits  2 bits  62 bits
 unix_ts_ms | ver   | rand_a | var   | rand_b
```

UUIDv7 values sort by millisecond, so inserts append to the right edge of a B-tree as Snowflake IDs do, and each value still carries 74 random bits. Within one millisecond their order is random unless the generator uses one of the methods in RFC 9562 section 6.2: a counter in `rand_a` (Method 1), random bits incremented as a counter (Method 2), or extra clock precision in `rand_a` (Method 3). PostgreSQL 18 adds a `uuidv7()` function that fills those bits with a sub-millisecond timestamp.

The clock plays a smaller part here than in a Snowflake ID. If a UUIDv7 generator's clock steps back 200 ms, it reuses timestamps, and the 74 random bits keep a duplicate as unlikely as before. At 50 IDs per millisecond, the chance of any duplicate within one millisecond is 6.5 × 10^-20, and over a year of milliseconds it is 2 × 10^-9. The step breaks the IDs' order and leaves them unique, because a UUIDv7's uniqueness rests on its random bits, while a Snowflake ID's rests on the clock.

### ULID

A **ULID** has the same structure: a 48-bit millisecond timestamp followed by 80 random bits, written as 26 characters of Crockford's base32. The text form sorts in the same order as the timestamps, so ULIDs kept as strings, or used as object storage keys that are listed in byte order, still come out in creation order. In its monotonic mode, a generator that sees the same millisecond twice adds 1 to the previous random part instead of drawing a new one, and fails if that addition overflows.

<details><summary>Why is a random 63-bit ID unsafe at a billion posts, when a Snowflake ID in the same 63 bits is safe for trillions?</summary>A random ID is unique only by chance, and the chance of a duplicate grows with the square of the count: 5.3% at a billion. A Snowflake ID is unique by construction: different workers differ in the worker bits, and one worker never repeats a timestamp and sequence pair. Its 63 bits are spent on structure, so no count makes a duplicate likely as long as the two conditions in section 4 hold.</details>

## 8. Where the ID's order meets the storage layout

Each store decides where an insert goes from the key, so the same ID order costs different things in different stores.

![A grid of three storage layouts by two ID types, each showing where 1,000 new posts land across four leaf pages, ranges or nodes. One B-tree (Postgres, InnoDB): time-ordered IDs put all 1,000 on the last page, which stays in memory; random IDs put 250 on each page, and each insert reads and may split a random page. Range-partitioned (Spanner, CockroachDB, Bigtable): time-ordered IDs put all 1,000 in the newest range, one busy node; random IDs spread 250 per range. Hash-partitioned (Cassandra, DynamoDB): both ID types spread 250 per node.](assets/unique-id-generation/07-insert-placement.svg)

In one B-tree, such as a PostgreSQL index or an InnoDB table, a time-ordered key lands on the rightmost leaf page. That page stays in memory, fills and splits, and the tree grows at its right edge. A UUIDv4 key lands on a random leaf, so in a large table each insert first reads a page from disk.

A range-partitioned store, such as Spanner, CockroachDB or Bigtable, assigns each contiguous key range to one node. New time-ordered keys are larger than every existing key, so they all fall in the last range, and one node takes every insert while the others take none. Spanner's schema guide recommends against a monotonically increasing first key column on a table with a high write rate, and lists as alternatives a UUIDv4, a hash of the key as a leading shard column, another column in front such as `PRIMARY KEY (user_id, post_id)`, or a bit-reversed sequence. A bit-reversed sequence takes the next sequence value and reverses its bits, so 1, 2 and 3 become 2^62, 2^61 and 2^62 + 2^61 and land in different ranges. Spanner provides it as the `bit_reversed_positive` sequence kind.

A hash-partitioned store, such as Cassandra or DynamoDB, places each row by the hash of its partition key. Time-ordered and random IDs spread the same way, and ID order only matters for the sort order inside one partition.

### Taking a Snowflake ID modulo the shard count

A hand-written router that sends a post to shard `post_id % 16` uses the ID's lowest 4 bits, which are the lowest 4 bits of the sequence. At 1.25 IDs per millisecond per worker, most milliseconds see one ID, and 57% of IDs have sequence 0, so shard 0 takes more than half of all posts. Hash the ID before taking the remainder, or use one of the placement schemes in [Partitioning and Sharding](02-partitioning-and-sharding.md).

<details><summary>Posts move to Spanner and keep Snowflake IDs as the primary key. What happens, and how can you keep Snowflake IDs without the problem?</summary>Every new ID is larger than every existing key, so all inserts go to the last key range and one server takes the whole write load. Put a column in front of the ID: either a shard column computed as a hash of <code>post_id</code> modulo a fixed count, with <code>PRIMARY KEY (shard_id, post_id)</code>, or <code>PRIMARY KEY (user_id, post_id)</code> if reads come by user. A lookup by <code>post_id</code> alone recomputes the shard column from the ID in the first case and needs a secondary index in the second. Bit-reversing the stored ID also spreads inserts, at the cost of the ID's time order in the key.</details>

## 9. What a time-ordered ID promises about order

IDs from one worker increase strictly, as long as the worker handles backward clock steps as section 6 describes. IDs from different workers are ordered by different clocks:

![Worker 3's clock is 800 ms fast and worker 9's is correct. Post P is created on worker 3 at true time 09:30:00.000 and gets ID timestamp 09:30:00.800. A bot reads P and replies 500 ms later; reply R is created on worker 9 and gets ID timestamp 09:30:00.500. ORDER BY post_id puts R (timestamp .500) before P (timestamp .800).](assets/unique-id-generation/06-clock-skew-inversion.svg)

Worker 3's clock runs 800 ms fast. Post P is created on worker 3 at true time 09:30:00.000 and gets an ID with timestamp .800. A bot reads P and replies 500 ms later. The reply R is created on worker 9, whose clock is correct, and gets timestamp .500, so sorted by `post_id`, R comes before P. Two workers' IDs are ordered only to within the skew between their clocks. Twitter's Snowflake promised IDs ordered to within a second and aimed for tens of milliseconds, a bound that holds only while NTP keeps every server close to true time.

Snowflake IDs also skip values. Worker 37's next ID after `384999358980050949` may come 3 ms later, about 12.6 million values higher, and almost none of the values between them are ever issued. A gap between two IDs doesn't mean a post is missing, and a reader can't detect a lost post from the IDs it holds. [Realtime Messaging](../10-problems/03-realtime-messaging.md) uses a dense sequence per conversation so that a client can detect a missing message.

As in section 1, an ID is assigned before its transaction commits, so a post can become visible after posts with larger IDs. The feed tolerates this: a reader paging with `post_id < :cursor` sees the late post on its next refresh. A consumer that must see every post reads the change log.

An order with none of these three limits needs a single writer that assigns positions, such as a counter in the conversation's row or an offset in a log. A time-ordered ID serves display and pagination, where a post out of place by a few hundred milliseconds changes nothing the reader acts on.

## 10. The ID as part of the API contract

Once an ID leaves the service, in a URL, an API response or another team's table, its size, encoding and meaning are fixed.

### JSON numbers and JavaScript

JavaScript stores every number as a 64-bit float, which holds integers exactly only up to 2^53. A Snowflake ID is the timestamp times 2^22 plus the smaller fields, so it passes 2^53 once the timestamp passes 2^31 ms, 24.9 days after the epoch. The example ID 384,999,358,980,050,949 is about 43 times 2^53. Floats near it are 64 apart, so a browser that parses it from JSON gets 384,999,358,980,050,944, and the next ID worker 37 issued in that millisecond, `...950`, parses to the same number, so the web app shows two posts with one ID.

Twitter's API added an `id_str` field next to each numeric `id` to avoid this rounding, and Discord's API returns every ID as a string. Send 64-bit IDs as JSON strings from the first version of an API, because changing the type later breaks every client. [Read-Heavy Feeds](../10-problems/02-read-heavy-feeds.md) shows the same limit in Redis sorted-set scores, which are also doubles.

### What the ID reveals

A sequential ID reveals volume. A competitor who creates a post on Monday and another on Friday learns from the difference how many posts were created in between. It also makes enumeration easy: if one endpoint forgets an authorization check, requests for `/p/5001`, `/p/5002` and onwards read every post in order. A Snowflake ID or a UUIDv7 reveals when it was created, and a Snowflake ID also reveals which worker made it.

RFC 9562 says UUIDs must not be used as security capabilities, identifiers whose possession alone grants access, and the same holds for any ID: check authorization on every read. A share link or password-reset token that does grant access needs its own 128 random bits from a secure source, stored apart from the primary key.

### Text forms

Base62 writes a 63-bit ID in at most 11 characters, since 62^11 ≈ 5.2 × 10^19 exceeds 2^63. [Worked Key Designs](../03-data-modeling/04-worked-key-designs.md) uses this for a URL shortener.

### Changing the layout later

Other systems store the IDs and sort by them, so a new layout must keep every new ID larger than every old one. Moving bits between the worker and sequence fields keeps that order, because the timestamp field doesn't move. Moving the epoch later or changing the timestamp width shifts every new value and can put new IDs below old ones.

## 11. Choosing a scheme

| Requirement | Scheme | Cost |
| --- | --- | --- |
| IDs used only inside one database | identity column or sequence | the database must create the ID; values follow allocation order, which differs from commit order |
| 64-bit, no clock dependence, order not needed | block allocation | creation-time order across servers; the allocator must replicate synchronously |
| 64-bit, sorted by creation time, no call per ID | Snowflake-style | needs unique worker IDs, backward-clock handling and a restart high-water mark |
| No coordination, sorted by time, 128 bits acceptable | UUIDv7 or ULID | twice the key size; order within a millisecond needs a counter method |
| Inserts spread across a range-partitioned store | UUIDv4, bit-reversed sequence or hash prefix | locality in a B-tree; time order in the key |
| Exact, gap-free order within a conversation or account | counter in that entity's row or partition | one writer per entity |
| A handle that grants access | 128 random bits from a secure source | must be stored apart from the key and treated as a secret |

The posts service uses Snowflake IDs with worker IDs from leases, the stay-at-last-millisecond policy capped at 1 s, a high-water mark for restarts, sharding by a hash of `post_id`, and IDs sent as JSON strings.

## 12. Incidents

### Duplicate-key errors after scaling out

Signal: inserts into `posts` start failing with duplicate primary keys a few minutes after the deployment grows from 20 to 40 pods. The failures come from a few pairs of pods.

<details><summary>Cause and fix</summary><p>Worker IDs come from a hash of the pod name into 10 bits. With 40 pods the chance that two share a value is 53%, against 17% with 20 pods, so the scale-out made a collision likely. Two pods with the same worker ID issue identical IDs in any millisecond in which both issue sequence 0. Assign worker IDs from leases or StatefulSet ordinals, as section 5 describes. Posts are sharded by <code>post_id</code>, so the duplicates reached the same shard and failed visibly. With sharding by <code>user_id</code> they would have been stored without any error.</p></details>

### Two posts open the same page in the web app

Signal: clicking a post in the browser sometimes opens a different post created at almost the same moment. The mobile apps and the API return the right post.

<details><summary>Cause and fix</summary><p>The API returns <code>post_id</code> as a JSON number. The browser parses it into a 64-bit float, and at the IDs' size floats are 64 apart, so neighbouring IDs from one worker round to the same number (section 10). Return IDs as strings, and keep the numeric field only until old clients have moved.</p></details>

### The search index is missing posts

Signal: about one post in 10,000 exists in the database and never appears in search. Most of the missing posts have photos.

<details><summary>Cause and fix</summary><p>The indexer polls <code>WHERE post_id &gt; :cursor</code>. Posts with photos hold their transaction open while photo rows are written, so they commit after posts that took larger IDs, and the cursor has already passed them (section 1). Feed the indexer from change data capture, which delivers rows in commit order, or re-read a window below the cursor on each poll and skip rows already indexed.</p></details>

### Replies appear above the posts they answer

Signal: in threads sorted by ID, a bot's replies sometimes appear above their parent post. Every affected parent was created on the same server.

<details><summary>Cause and fix</summary><p>That server's clock runs hundreds of milliseconds fast, so its IDs carry later timestamps than IDs made at the same moment on other servers (section 9). Fix the server's time synchronization and alert on clock offset per host. If replies must always follow their parents, sort threads by a per-thread counter that the application assigns.</p></details>

### Shard 0 takes most of the writes

Signal: after the move to 16 shards, shard 0 receives 57% of new posts and the other fifteen share the rest.

<details><summary>Cause and fix</summary><p>The router uses <code>post_id % 16</code>, which reads the sequence bits, and most IDs have sequence 0 (section 8). Route by a hash of the ID. Rows already placed by the old rule stay where they are until resharding moves them.</p></details>

### Post creation fails on one server for 200 ms

Signal: one server returns errors for every post created in a 200 ms window. Its logs show `clock moved back 200 ms`, and the host's NTP log shows a step at the same time.

<details><summary>Cause and fix</summary><p>The generator refuses to issue while the clock is behind its last timestamp (section 6). The refusal prevented duplicates, and it turned a clock step into failed requests. Switch to staying at the last millisecond with a cap on the lead, and configure NTP to slew rather than step on hosts that run generators.</p></details>

## 13. Interview Use

| Question | A good answer | What a staff answer adds |
| --- | --- | --- |
| Why not the database's auto-increment? | One database creates every ID. After sharding, each shard's counter repeats the others' values. | The ID is often needed before the shard is chosen. Allocation order differs from commit order, so an `id > cursor` poller misses rows. |
| Design a unique ID generator: 64-bit, time-sorted, over 10,000 a second | Snowflake: 41 bits of ms since a custom epoch, 10 bits of worker, 12 bits of sequence. 4,096 IDs per ms per worker for 69.7 years. | Uniqueness rests on unique worker IDs and no reused timestamps, so name the lease policy, the clock policy and the restart high-water mark. Send IDs as JSON strings. |
| How are worker IDs assigned? | Config, StatefulSet ordinals, or a lease from ZooKeeper or etcd. | A holder paused past its lease issues duplicates unless it checks each ID's timestamp against a deadline and the new holder waits a skew margin. Hashing hostnames collides: 53% at 40 pods. |
| What if the clock goes backwards? | Refuse until the clock passes the last timestamp. | Refusing turns a step into errors. Staying at the last millisecond keeps IDs unique and increasing, with a cap on the lead. A restart loses `lastMs`, so persist a high-water mark ahead of use. |
| Why not UUIDs? | 128 bits, and random inserts into a B-tree. | UUIDv7 restores B-tree locality. Random IDs are the right choice on a range-partitioned store. 63 random bits reach 5% collision odds at 10^9 IDs. |
| Are the IDs ordered? | Roughly by time. | Strictly within one worker, and within clock skew across workers. They have gaps and don't follow commit order. An exact order needs a single writer. |
| Block allocation or Snowflake? | Blocks are compact and need no clock. Snowflake IDs sort by time. | The allocator must replicate synchronously. Block size comes from the per-server rate times the outage to tolerate: 375,000 here. |

## 14. Quick Reference

```text
1  database counter  sequence / AUTO_INCREMENT: distinct, gaps on rollback and crash
                     CACHE > 1: out of order across sessions; MySQL < 8.0 reused IDs after restart
                     allocation order ≠ commit order: WHERE id > cursor skips late commits
                     sharded: per-shard counters repeat; the ID is needed before the shard
2  split space       server k issues k, k+N, k+2N  (Flickr: two servers, odd and even)
                     round trip per ID; counters drift, so no time order; N is fixed
3  blocks            UPDATE ... next_id = next_id + size RETURNING; issue from memory
                     prefetch at 10%; size = rate × outage (1,250/s × 300 s = 375,000)
                     allocator replicates synchronously; order only within one server
4  snowflake         0 | 41 ms since custom epoch | 10 worker | 12 sequence
                     id = t<<22 | w<<12 | s; 69.7 years; 1,024 workers; 4,096/ms/worker
                     Unix epoch would end 2039; a 2024 epoch ends 2093
5  worker IDs        config, StatefulSet ordinal (+ datacenter bits), lease
                     hostname hash into 10 bits: 53% collision at 40 pods
                     lease: issue only timestamps < renewal sent + TTL − margin
                     new holder waits the margin; duplicate on one shard → PK error,
                     on different shards → silent
6  clock back        ntpd steps > 128 ms, VM restore, manual set
                     refuse: errors for the step | stay at lastMs: unique, increasing, cap lead
                     restart loses lastMs: persist a high-water mark ahead, wait past it
7  random            p ≈ 1 − e^(−n²/2^(b+1)); UUIDv4 122 bits: 9.4e-14 at 1e12
                     63 random bits: 5.3% at 1e9; the random source sets the real bits
                     UUIDv7: 48 ms | ver | 12 rand_a | var | 62 rand_b; clock affects order only
                     ULID: 48 ms + 80 random, 26 chars of Crockford base32
8  storage           B-tree: time-ordered appends; random reads random pages
                     range-partitioned: time-ordered → newest range takes every insert
                       fix: UUIDv4, bit-reversed sequence, hash prefix, another column first
                     hash-partitioned: any ID spreads; never id % 2^k on a Snowflake
9  order             strict per worker; within clock skew across workers; gaps; not commit order
10 contract          JSON strings (2^53 passed 24.9 days after the epoch); sign bit 0
                     IDs reveal volume, time, worker; authorize every read; base62 ≤ 11 chars
```

## 15. Related Notes

- [Access Patterns and Keys](../03-data-modeling/01-access-patterns-and-keys.md): the comparison of UUIDv4, UUIDv7, ULID and Snowflake keys in an ordered index.
- [Composite and Covering Indexes](../03-data-modeling/08-composite-and-covering-indexes.md): why a random primary key fragments a clustered index.
- [Partitioning and Sharding](02-partitioning-and-sharding.md): range and hash placement, hot shards, and the problem with modulo.
- [Replication](01-replication.md): the lost tail on asynchronous failover that can reissue sequence values.
- [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md): lease expiry, clock skew, paused processes and fencing tokens.
- [Read-Heavy Feeds](../10-problems/02-read-heavy-feeds.md): Snowflake post IDs, cursor pagination, and IDs as Redis scores.
- [Realtime Messaging](../10-problems/03-realtime-messaging.md): a dense sequence per conversation, for gap detection.
- [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md): random UUIDs as request keys generated by the client.
- [Worked Key Designs](../03-data-modeling/04-worked-key-designs.md): base62 short codes from Snowflake IDs.
