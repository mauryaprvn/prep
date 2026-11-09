# Access Patterns and Keys

A chat product stores every message in one table. The primary key is `message_id`, a UUIDv4, and the table holds 10 billion rows spread over 64 hash partitions.

The product then asks for the obvious screen: the last 50 messages in a channel. Each `message_id` hashes independently, so one channel's messages are scattered over all 64 partitions. The read has to ask every partition for its newest messages in that channel and merge the answers, and it finishes only when the slowest partition replies. If a single partition answers within 10 ms 99% of the time, the chance that all 64 do is `0.99 ^ 64 = 0.53`. Nearly half of all requests wait for somebody's p99, so one partition's p99 has become the request's p50. Growing to 256 partitions to hold more data takes that to `0.99 ^ 256 = 0.08`.

No faster database fixes this, and neither does a cache or more shards. The key does not match the query. `(channel_id, ts, message_id)` does: partition by `channel_id`, sort by `(ts, message_id)` inside the partition, and the read touches one partition and walks 50 adjacent rows. This note is the method that produces that key before the table exists, in the order the decisions have to be made.

## 1. Writing a requirement as an access pattern

A product requirement is written for people:

> Show a user the last 50 messages in a channel, so they can pick up the conversation where they left off.

You cannot design a key from "so they can pick up the conversation". Rewrite each requirement in a fixed form that contains only the parts a key is made of:

> Given X, return Y, ordered by Z, with consistency C and latency L.

**Given X** is what the caller holds at query time: a `user_id`, a `channel_id`, a cursor. The key is built from X, because X is the only thing the caller can supply. **Return Y** is the fields that come back, and it decides how many stores the read touches: a small Y fits in a cache, a Y containing a video means an object store. **Ordered by Z** is the order the result needs, and "any order" is a real answer and the cheapest one, so say it when it is true. **Consistency C** is what the caller may see relative to recent writes, such as read-your-writes or eventual within a second. **Latency L** is the budget. The same sentence with p99 under 2 s instead of p99 under 50 ms describes a different system.

The message-history requirement becomes:

> Given a `channel_id` and an optional cursor, return the last 50 messages ordered by timestamp descending, read-your-writes for the sender and eventual within about 1 s for everyone else, p99 under 50 ms.

![A product requirement rewritten as an access pattern, and the key it implies](assets/access-patterns-and-keys/02-access-pattern-formula.svg)

Every part of the key is now visible in the sentence: partition by `channel_id` because that is X, sort by `(ts, message_id)` because that is Z, paginate with a cursor because the result is a page rather than a set. No database has been chosen yet, and none needs to be.

Write one of these per pattern, and resist merging them. "List a user's messages" and "get a message by id" read the same table, but they have a different X, a different order and a different latency budget. A single query shape that tries to serve both serves neither well, and that compromise is much more expensive to undo once the key exists.

Common requirements translate like this:

| Requirement | Access pattern | Key shape it implies |
|---|---|---|
| Get a user's profile | `GET user BY user_id` | PK = `user_id` |
| List a user's posts | `GET posts WHERE author_id = ? ORDER BY created_at DESC LIMIT N` | partition = `author_id`, sort = `created_at DESC` |
| Home feed | `GET top-N posts visible to viewer_id, ranked` | precomputed `feed[viewer_id]` list |
| Send a channel message | `APPEND (channel_id, ts, msg)` | partition = `channel_id`, sort = `ts` |
| Page after a cursor | `GET WHERE channel_id = ? AND (ts, id) < cursor LIMIT N` | same key; cursor = last `(ts, id)` |
| Reserve inventory | `DECREMENT stock[sku] IF stock >= qty` | conditional write on `sku` |
| Get payment by idempotency key | `GET payment WHERE idem_key = ?` | unique index on `(customer_id, idem_key)` |
| Search products by keyword | `SEARCH text + facets` | inverted index |
| Count views per video | `INCR counter[video_id]` (eventual) | sharded counter |

Three things in that table are worth saying out loud, because each one costs money later if you miss it now. Two patterns on one entity often need two keys: "a user's posts" wants `(author_id, created_at)` and "a post by id" wants `post_id`, and at scale those are two physical layouts rather than one. A pattern can need a different store and not merely a different key, because keyword search with relevance ranking and facets is an inverted index and nothing else serves it. And some rows are not rows at all: a sharded counter is several rows plus a sum, a precomputed feed is a fan-out writer, and "count views" is a small distributed system that looks like a single column until you build it.

Quantify each pattern while you write it. Record read QPS, write QPS, payload size and latency budget. "List a user's posts" at 100 QPS is one B-tree index on one database. The same sentence at 1 million QPS is a fan-out pipeline, a per-viewer timeline and a cache. The sentence did not change; the system it implies did.

> [!IMPORTANT]
> Every index, materialized view and cache must serve a listed access pattern. If you cannot name the query an index serves, drop it. It charges every write for as long as it exists.

## 2. The order the remaining decisions come in

Once the patterns are written and quantified, the rest of the modeling decisions have a fixed order, and it is the same order for a URL shortener, a chat product, a payment system and a ticketing system:

```text
1.  Entities             what nouns exist, and what is each one's lifecycle?
2.  Access patterns      every read and every write, with a QPS class
3.  Invariants           what must always be true (uniqueness, balance >= 0, idempotency)
4.  Classify R/W         read-heavy, write-heavy, or mixed; latency budget
5.  Source of truth      for each fact, which store owns it?
6.  Primary keys         how is one row addressed?
7.  Secondary indexes    only for listed access patterns
8.  Partition keys       what spreads writes and keeps each common read on one partition?
9.  Sort keys            what order does the query need inside a partition?
10. Hot keys             which key values get the most traffic? mitigate now
11. Denormalization      copy read-path data on purpose, with a repair path
12. Cache strategy       what is cached, who fills it, who invalidates it, what TTL
13. Consistency          per access pattern, not per system
14. Retention/migration  TTL, archival, deletion across stores, online schema change
```

![The fourteen decisions grouped into four phases](assets/access-patterns-and-keys/01-pipeline-loop.svg)

The grouping in the figure is the reason the order holds. The first four decisions read the product and nothing else. The fifth assigns ownership of each fact. Six through nine decide how a fact is addressed, and they are the ones that are expensive to change afterwards. The last five handle load, copies and time.

Each step depends on the ones above it, which is why skipping is costly rather than merely untidy. Without the access patterns from step 2, the primary key in step 6 is a guess that the first production query will expose. Without the ownership decision in step 5, the copies you make in step 11 quietly become a second source of truth, and when the two disagree nobody can say which is right.

This note covers steps 1 through 10, which produce the keys. [Indexes, Copies, and Caches](02-indexes-copies-and-caches.md) covers step 7 and steps 11 to 12, and [Consistency, Lifecycle, and Tenancy](03-consistency-lifecycle-and-tenancy.md) covers steps 13 and 14.

In a design review or an interview, name the step you are on ("step 8: the partition key for `messages`"). When the discussion wanders, that one phrase puts everyone back on the same open question.

## 3. Classifying the relationship between two entities

Before you can choose a key for an entity, you need to know how it refers to its neighbours, because that decides whether a query reads one partition or many.

![The relationship shapes and the key each one needs](assets/access-patterns-and-keys/03-relationship-shapes.svg)

**One-to-one.** A `user` and a `user_profile`. Usually one table. Split them when the halves have different write rates, different access controls or different lifecycles, such as a hot login table and a cold marketing-preferences table.

**One-to-many.** A `user` and their `posts`, which you can store in two ways. Under a **reference**, each post carries `author_id`, and "list this user's posts, newest first" uses an index on `(author_id, created_at)`; posts stay readable by `post_id` or by hashtag without touching `users`. Under an **embed**, the user row carries a short list such as `recent_posts = [post1, post2, post3]`, and "user with latest posts" becomes a single key read. The embed charges every post insert for a write to the user row, and the list has to stay bounded, because a DynamoDB item is capped at 400 KB and an unbounded embedded list eventually fails that limit. Reference is the default. Embed only when a read cannot afford the join and the list has a fixed maximum size.

**Many-to-many.** A user follows another user, stored as a join entity:

```sql
CREATE TABLE follows (
  follower_id  BIGINT,
  followee_id  BIGINT,
  created_at   TIMESTAMPTZ,
  PRIMARY KEY (follower_id, followee_id)
);
```

One row answers two questions on a single node: "who do I follow?" reads by `follower_id`, "who follows me?" reads by `followee_id`. On a partitioned store each direction needs its own partition key, so the same edge is stored twice, as two tables or as one table plus a global secondary index. Either way the write path updates both copies, in one transaction where the store offers one, or by writing a single copy and deriving the other from a change stream.

**Hierarchical.** Comment threads, org charts, file trees. Three encodings, each cheap at a different operation:

| Encoding | Read a subtree | Move a node | Insert a leaf |
|---|---|---|---|
| Adjacency list (`parent_id`) | one recursive query in SQL (`WITH RECURSIVE`); one round trip per level in a key-value store | cheap: update one row | cheap: one row |
| Materialized path (`/root/a/b/c`) | one prefix range scan | rewrite the path of every descendant | cheap: one row |
| Closure table (one row per ancestor-descendant pair) | one indexed lookup | delete and reinsert pairs for the whole subtree | one row per ancestor (depth + 1 rows) |

Choose by the dominant read. Users who load "the whole thread under this post" want a path or a closure table. Users who expand one level at a time are served by an adjacency list, and the extra machinery of the other two buys nothing.

**Time-series.** Sensors, metrics, events. Partition by entity plus a time bucket and sort by time inside the partition: `partition = (sensor_id, hour_bucket), sort = ts`. Leave the bucket out and a busy sensor's partition grows without limit until it exceeds what one node can hold or compact.

**Immutable events against mutable state.** An **event log** is append-only, such as `order_events(order_id, seq, type, payload)`, and it can be replayed, audited and used to rebuild state. A **state table** such as `orders(order_id, status, total, ...)` holds the current value and serves cheap point reads. Many systems keep both, with the events as the source of truth and the state table as a projection built from them. The log answers "what happened?" and the state table answers "what is true now?", and a system that needs both answers needs both shapes.

**Large blobs.** Videos, images, attachments. Bytes go in an object store, metadata in the database, and the database key becomes part of the object key:

```text
videos table:   video_id -> row { ..., s3_key }
object store:   s3://bucket/videos/{video_id}/master.mp4
```

The repeated `video_id` is what links them: a row says where the bytes are, an object path says which row owns it. Sears, van Ingen and Gray measured the cut-off in [To BLOB or Not To BLOB](https://www.microsoft.com/en-us/research/publication/to-blob-or-not-to-blob-large-object-storage-in-a-database-or-a-filesystem/) (Microsoft Research, MSR-TR-2006-45): objects under 256 KB performed better inside the database, objects over 1 MB performed better in the file system, and in between the read/write ratio and the overwrite rate decided. Those numbers come from SQL Server and NTFS, so treat them as a starting point rather than a rule for every engine. For direct client uploads, see [Pre-Signed URLs](../02-identity-and-access/07-presigned-urls.md).

**Counters and aggregates.** A view count on a popular video is one row taking thousands of writes per second, and every one of them contends for that row whatever the database underneath. A **sharded counter** splits it into `views(video_id, shard_id 0..N-1, count)`, where each write picks a random shard and the read sums N rows: writes spread N ways, reads cost N rows. An **approximate structure** answers one specific question for a fraction of the space, so pick the one that matches the question. HyperLogLog estimates the number of distinct items, such as unique viewers, and Redis's implementation uses up to 12 KB with a 0.81% standard error; Count-Min Sketch estimates how often each key occurs across many keys and can only over-count. A **stream plus window** writes each view as an event, aggregates per minute elsewhere and folds the result into a total, which serves a recent rate and a long-term total at once. See [Stream Processing](../08-async/02-stream-processing.md).

**Permissions.** Keep authorization data out of resource tables. A common model is the relation tuple `(subject, relation, object)` from Google's [Zanzibar](https://research.google/pubs/pub48190/) paper, owned by an authorization service that the resource model queries: "can this principal do this action on this resource?". Put permission columns inside every resource table instead and each change to the permission rules becomes a schema change in every one of them.

Run each pair of entities through these shapes. Most candidate keys disappear before you write one down.

## 4. Choosing a source of truth for each fact

You now know the shapes. The next question is which store owns each fact, and it has to be answered before any copy exists.

A **source of truth** is the one store whose value is correct by definition. A **projection**, also called a derived view, is a copy built from the source of truth to serve one access pattern, and the test for a projection is that you could delete it and rebuild it. Most production systems end up with three to five stores: a database that owns the truth, a search index for full-text queries, a cache for hot reads, an object store for blobs, and a log that carries changes between them. Each one exists because some access pattern needed a shape the others serve badly.

![Storage families by the query shape each serves, and which can own truth](assets/access-patterns-and-keys/04-storage-shape-map.svg)

| Store | Serves cheaply | Serves poorly | Source of truth? |
|---|---|---|---|
| Relational (Postgres, MySQL) | multi-row transactions, constraints, joins | very large full-text search, blobs, very high-ingest time series | yes |
| Key-value (DynamoDB, Redis as a database) | single-key reads and writes at scale | ad-hoc queries, joins | yes, when patterns are simple and the store is durable |
| Wide-column (Cassandra, Bigtable, ScyllaDB) | high-rate appends and range scans inside a partition | cross-partition transactions, ad-hoc queries | yes, for append-heavy data |
| Document (MongoDB, Firestore) | one entity as a nested document, flexible schema | joins, multi-document transactions at scale | sometimes |
| Search index (Elasticsearch, OpenSearch) | full-text, facets, relevance ranking | being the only copy, read-after-write consistency | no: projection only |
| Graph (Neo4j, Neptune) | multi-hop traversals | global aggregates, sharding very large graphs | sometimes; often a projection |
| Object store (S3, GCS) | cheap durable storage of large objects | low-latency small reads, queries on content | yes, for blobs |
| Cache (Redis, Memcached) | sub-millisecond reads | durability | almost never |
| Event log (Kafka, Kinesis) | ordered, durable, replayable streams | random reads by key, ad-hoc queries | yes, for events, within retention |
| Columnar warehouse (BigQuery, ClickHouse) | scans and aggregates over many rows | point reads and updates at OLTP rates | usually derived from OLTP |

The last two columns are the ones that decide designs. A search index is built asynchronously, can be rebuilt from its source, and changes its mapping as queries change. Make it the only copy of the product catalog and a mapping change that requires a reindex has nothing to reindex from, which turns a routine job into a data-loss incident.

A cache fails the same way for a different reason. Redis in front of a database speeds up reads; Redis as the only copy loses data on eviction, on `FLUSHALL`, and on a failover that happens before the last writes reached the replica. Use a cache to speed up reads of the truth rather than to hold it.

For each pattern, name the shape it needs and the store that serves that shape most cheaply. Where two patterns want different shapes, they probably want different stores, and one of them is a projection. Write the conclusion as one sentence you can defend: "Postgres is the source of truth for the catalog; the Elasticsearch index is a projection for keyword search, rebuilt from Postgres by the reindex job." For the families in depth, see [Storage Families](../04-storage/01-storage-families.md).

## 5. The five words for keys, and what each database calls them

Ownership is settled, so the keys can be chosen. Five terms carry the rest of this note, and three of them are routinely used to mean each other.

A **primary key** names one row uniquely. A table has exactly one, the database enforces it as not null and not duplicated, and changing a row's primary key means creating a different row. A **secondary key**, usually called a secondary index, is another way to find a row: a lookup path rather than an identity, not necessarily unique, droppable and rebuildable without losing data. A **composite key** is a primary or secondary key made of two or more columns whose combination is unique, such as `PRIMARY KEY (tenant_id, resource_id)`, where many tenants may each have `resource_id = 7`. A **partition key** is the part of the key that decides which partition, and so which node, holds the row; on a single-node database there is no partition key. A **sort key**, also called a clustering key or range key, is the part that orders rows inside one partition.

```text
PRIMARY KEY: identity (exactly one per table, enforced)
  single column:   PRIMARY KEY (id)
  composite:       PRIMARY KEY (tenant_id, id)       still one primary key, two columns

SECONDARY KEY: lookup path (any number, optional, droppable)
  single column:   INDEX (email)
  composite:       INDEX (author_id, created_at)
  unique:          UNIQUE INDEX (email)               uniqueness without being the primary key
```

Each database names these differently, and the differences are where the bugs live:

| Database | Primary key | Secondary key | Composite key |
|---|---|---|---|
| Postgres / MySQL | `PRIMARY KEY (id)` | `CREATE INDEX`, `CREATE UNIQUE INDEX` | `PRIMARY KEY (a, b)` or `INDEX (a, b)` |
| DynamoDB | partition key alone, or partition key + sort key | GSI (own partition key), LSI (same partition key, different sort key) | the primary key is composite when a sort key is defined |
| Cassandra / ScyllaDB | `PRIMARY KEY ((partition cols), clustering cols)` | secondary indexes exist (SAI in Cassandra 5.0), but the usual answer is a second table | `PRIMARY KEY ((a, b), c, d)`: `(a, b)` is a composite partition key |
| MongoDB | `_id` (`ObjectId` by default) | `createIndex({field: 1})` | compound index: `createIndex({a: 1, b: -1})` |
| Redis | the key string (`user:123`) | none built in; maintain extra keys or sorted sets | built into the string: `user:{tenant}:{id}` |
| Bigtable / HBase | row key (one sorted byte string) | none built in; second table or CDC projection | built into the row key: `tenant#user#ts` |
| Elasticsearch | document `_id` | every indexed field is searchable | multi-field queries, not keys |
| S3 / GCS | object key (the full path) | none; list by prefix only | built into the path: `videos/{video_id}/{rendition}.mp4` |
| Spanner / CockroachDB | `PRIMARY KEY (...)` | `CREATE INDEX`; Spanner can interleave an index in a parent table | `PRIMARY KEY (a, b)`; interleaving uses the parent's key as a prefix |

> [!WARNING]
> In DynamoDB, "the PK is `user_id`" usually means only the partition key. Once a sort key is defined the primary key is `(partition_key, sort_key)`, and two items sharing a partition key with different sort keys are different rows.

> [!WARNING]
> In Cassandra, `PRIMARY KEY (a, b, c)` makes only `a` the partition key; `b` and `c` are clustering columns. To partition by `(a, b)` you must write `PRIMARY KEY ((a, b), c)`.

One more distinction belongs here, because it is assumed from section 7 onwards. A Postgres index is a B-tree on the same node, updated inside the same transaction as the row. A DynamoDB GSI is a second copy of the data with its own partition key, updated asynchronously. They share a name and almost nothing else, and [Indexes, Copies, and Caches](02-indexes-copies-and-caches.md) is where that difference gets its own section.

## 6. Choosing the primary key

The primary key picks out one row. It also decides whether IDs can be generated without coordination, whether your URLs leak business volume, and how the primary-key index behaves once the table outgrows memory.

**Natural or synthetic.** A natural key comes from the data: an email address, an ISBN, a slug. Natural values change, collide and get reused, and every foreign key pointing at one has to change with it. Keep natural identifiers as ordinary columns with unique indexes, and make the primary key **synthetic**: an opaque generated value with no business meaning, which therefore never needs to change and can be pointed at permanently.

Which synthetic scheme you pick is a trade between order, coordination and what the value reveals:

| Scheme | Time-sortable | Generated without coordination | Guessable | Size |
|---|---|---|---|---|
| Auto-increment | yes | no: one sequence per database, or per-shard ranges | yes: the next value is `n + 1` | 8 bytes |
| UUIDv4 | no | yes | not by construction (122 random bits) | 16 bytes |
| UUIDv7 | yes (48-bit millisecond timestamp first) | yes | timestamp is readable; the rest is random or a counter | 16 bytes |
| ULID | yes (48-bit millisecond timestamp first) | yes | timestamp is readable; 80 random bits | 16 bytes, 26 characters as text |
| Snowflake | yes | needs a unique `worker_id` per generator | timestamp, worker and sequence are all readable | 8 bytes |
| KSUID | yes (32-bit second timestamp first) | yes | timestamp is readable; 128 random bits | 20 bytes |

Auto-increment is fine for a single primary database and nothing else. Shard the system and every shard has to draw from a shared sequence or be handed its own range or step, which MySQL does with `auto_increment_increment` and `auto_increment_offset`. It also leaks volume: `/orders/1042` tells a visitor roughly how many orders you have taken.

UUIDv4 needs no coordination and has no order, and the missing order is what costs you. Each insert lands at a random position in the primary-key B-tree, so once the index is larger than memory, inserts read random pages from disk and split pages across the whole tree. RFC 9562, which standardizes UUIDv7, gives exactly this index locality as the reason for defining a time-ordered UUID.

UUIDv7, ULID, Snowflake and KSUID all put a timestamp in the leading bits, so new rows land at the right edge of the tree and a range scan on `id` is also a range scan on time. Snowflake packs `(timestamp, worker_id, sequence)` into 64 bits so it still fits a `BIGINT`, and pays for that with worker-ID assignment and with having to handle a clock that steps backwards.

> [!NOTE]
> Time-ordered IDs turn the newest key range into a write hot spot on a range-partitioned store such as Bigtable, HBase, Spanner or CockroachDB, because every insert goes to the last range. Hash-partitioned stores do not have this problem. On a range-partitioned store, put a high-cardinality value such as the tenant or user ahead of the time-ordered ID.

**Composite or single column.** `PRIMARY KEY (tenant_id, resource_id)` enforces uniqueness within a tenant, turns "list everything for tenant X" into one range scan on a range-ordered index, and hands you a natural partition key. Reach for it when the common unit of access is "everything belonging to one parent".

**Public or internal.** The ID in a URL does not have to be the ID used in joins. Keep an internal ID such as a Snowflake or ULID for foreign keys and indexes, and a short opaque public ID such as base62 `abc123xyz` for URLs and API responses, mapped by a unique index. You can then change the internal representation without breaking URLs, and sequential internal IDs stop leaking volume.

**Enumeration.** If a URL reads `/orders/1042`, somebody will try `/orders/1043`. The actual fix is authorizing every read against the requesting principal. Random bits in the ID are the second line: they make a hole in that authorization harder to exploit by walking IDs, and they are not a substitute for it.

> [!CAUTION]
> No UUID is a secret. RFC 9562 section 8 says implementations should not assume UUIDs are hard to guess and must not use them as security capabilities, meaning identifiers whose possession grants access. UUIDv7 and ULID also reveal their creation time. A share link that grants access needs a separate random token from a cryptographic generator, or a signed URL.

## 7. Choosing the partition key

The primary key gives identity. On a partitioned store, the partition key decides placement, and through placement it decides which queries are cheap.

It settles three things at once. It picks the partition, by hashing the key or by comparing it to range boundaries, and each partition lives on a node. It decides which queries read one partition and which read many, because a query that supplies the partition key goes to exactly one and any other query is the scatter-gather from the opening. And it decides where hot spots appear, because the key value that attracts the most traffic takes its partition with it.

![Partition keys from coarse to fine, with the mitigations for a hot key](assets/access-patterns-and-keys/05-partition-key-spectrum.svg)

The figure's two ends are both wrong in the same way. A coarse key such as `country` keeps related rows together and has about 200 values, so `US` takes most of the traffic. A fine key such as `(user_id, hour_bucket)` spreads writes evenly, and now "list this user's history" reads one partition per hour. The key you want serves the most common read from a single partition while keeping any one partition inside its limits, and there is almost always a trade to name rather than a clean win.

Check each candidate against five properties. Does it have the cardinality to spread over the cluster, where `country` has 200 values and `user_id` has millions? Is it skewed, with one value far larger or busier than the rest, such as a celebrity account, the `support@` mailbox, the `null` tenant or today's date? Do writes spread across nodes or pile onto one? Does the common read fit in one partition? And how many queries are left that must read many?

**Hash and range partitioning make a key prefix mean different things.** On a hash-partitioned store such as DynamoDB or Cassandra, the whole partition key is hashed, so the shape of the key is the shape of the placement. With `partition = tenant_id, sort = document_id`, each tenant lands in one partition, "list tenant T's documents" is one read, and your largest tenant is your hottest partition. With `partition = (tenant_id, document_id)`, every document hashes separately, load spreads perfectly, and that same list becomes scatter-gather or needs a second table keyed by tenant.

On a range-partitioned store such as Bigtable, HBase, Spanner or CockroachDB, a key beginning `tenant_id#` keeps each tenant in a contiguous range, and the store can split a busy range into smaller ranges by load. One tenant's rows can therefore be both together and spread over several nodes, which is the best of the two behaviours above. A single hot row still cannot be split, because there is no boundary to split it on.

For the mechanics of hashing, rebalancing and routing, see [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md).

### Mitigations for a hot key

Each of these buys relief at a stated price, so pick by which price your read path can pay.

**Salt the key.** Add a bucket number: `partition = (celebrity_id, bucket)` with `bucket = hash(post_id) % 16` turns one partition into 16. Every read must now query all 16 buckets and merge, so use it only where reads can afford that fan-out, and only for keys you know are hot.

**Bucket by time.** Add `hour_bucket` or `day_bucket` to the partition key for time-ordered data. Each partition is bounded, and load moves to a fresh partition every period. Reading the whole history now crosses many partitions.

**Lead with the tenant.** In a multi-tenant system `tenant_id` belongs in every key anyway, and the figure's note on it is the hash-versus-range difference above: as a whole hash partition key it puts one tenant in one partition, and as a range-store prefix it keeps the tenant contiguous while letting the store split a busy range by load.

**Replicate a hot read key.** For a key read far more often than it changes, keep N copies (`post:42#r0` through `post:42#r7`), read a random one and update all of them on write. Read load splits N ways and every update costs N writes.

> [!WARNING]
> A partition has hard ceilings, and adaptive capacity does not remove them. In DynamoDB each partition delivers at most 3,000 read capacity units and 1,000 write capacity units per second. Adaptive capacity can isolate a single busy item into its own partition, and that item is still capped at 3,000 RCU and 1,000 WCU. A key that needs more has to be salted or buffered.

Three hot keys appear in almost every system, so look for them by name. The `null` tenant collects every unowned row into one partition, which is an argument for making `tenant_id` non-null and giving unowned rows their own explicit scheme. Today's date collects every current write in a date-partitioned table. And the largest customer is a fact you can look up today: find the biggest tenant, user or channel, compute its partition's size and request rate under peak load, and decide before the key is committed rather than after.

**Region in the key.** Putting `region` first, as in `(region, tenant_id, ...)`, lets the routing layer send each request to the region that owns the row. The key alone does not place data in a region; that needs a per-region deployment or a database feature that pins key ranges to locations, such as CockroachDB's `REGIONAL BY ROW` tables. Adding region to the key later is a full re-partition, which is why it is worth deciding now even if the answer is "one region". See [Multi-Region and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md).

## 8. Choosing the sort key

The partition key gets the row to the right partition. The sort key decides where it sits among its neighbours, which is what makes a range read, a page of results or a time window one sequential read instead of a filter over everything in the partition.

Most sort keys are implementing "newest first", and there are two ways to get it. Sort by `ts` ascending and query `ORDER BY ts DESC LIMIT N`, which most engines serve by reading the index backwards. Or store a reverse timestamp, `MAX_TS - ts`, so the newest row is physically first, which is what you do in stores that only scan forward, such as Bigtable and HBase row keys.

**The tie-breaker is not optional.** Two messages can share a timestamp. Ask for "the next 50 older than this cursor" and they come back in an arbitrary order, so across two pages one message can appear twice or vanish. Make the sort key a total order by appending the row ID:

```sql
SELECT * FROM messages
WHERE channel_id = $1
  AND (ts, message_id) < ($2, $3)        -- cursor from the last row of the previous page
ORDER BY ts DESC, message_id DESC
LIMIT 50;
```

`(ts, message_id)` is unique, the cursor carries both values, and each page continues exactly where the last one stopped. This is **keyset pagination**, also called cursor pagination.

**Why `OFFSET` is the wrong tool.** `LIMIT 50 OFFSET 10000` still computes the 10,000 skipped rows and throws them away; the Postgres documentation states that rows skipped by `OFFSET` still have to be computed inside the server. Page 200 therefore costs 200 times page 1, while keyset pagination costs one index seek plus 50 rows at any depth. `OFFSET` pages also shift under concurrent inserts, so a reader can see the same row on two pages, which is the same bug the tie-breaker fixed arriving by a different route.

**Compound sort keys.** `sort = (status, priority, due_at)` makes "open tickets by priority, then due date" one range scan. The order only works when the query fixes the leading columns, so you cannot range over `due_at` without fixing `status` first. Column order in a compound sort key is therefore a design decision with the same leftmost-prefix rule that governs composite B-tree indexes, which [Composite and Covering Indexes](08-composite-and-covering-indexes.md) works through in detail.

Sort keys carry three other patterns worth recognizing. A time range, where `partition = sensor_id, sort = ts` makes `WHERE sensor_id = ? AND ts BETWEEN a AND b` one sequential read. A prefix, where a string sort key such as `/team/eng/proj/widget` turns "everything under `/team/eng/`" into one range scan, which is the materialized-path encoding from section 3. And grouping, where prefixing the sort key with a field such as `status#ts` clusters each status into a contiguous run inside the partition.

The partition key and the sort key together are the physical layout: which partition a row is in, and where it sits inside it. Any pattern that this layout cannot serve from one partition needs a second copy of the data ordered differently, which is a secondary index, and that is where the next note starts.

<details><summary>Check yourself: your `messages` table is partitioned by `channel_id`. Product asks for "search my messages across all channels". What does that cost, and what do you propose?</summary>
It is scatter-gather over every partition, with the tail-latency arithmetic from the opening: the request waits for the slowest partition, so the p99 of one partition becomes roughly the p50 of the request. Section 7's key cannot serve it, because the query does not supply `channel_id`. The options are a second copy keyed by `(user_id, ts)`, which is a global secondary index or a second table and costs a write per message, or a search index if the requirement is really keyword relevance rather than a chronological list. Say which pattern you are serving before choosing, because those two answers have different keys.</details>

<details><summary>Check yourself: a teammate proposes <code>PRIMARY KEY (created_at, order_id)</code> for an orders table on CockroachDB. What breaks?</summary>
CockroachDB is range-partitioned, so a key beginning with a timestamp puts every insert at the right edge of the last range, and that single range is one node. The table takes the entire write load on one node no matter how many you run. Put a high-cardinality column first, such as `(customer_id, created_at, order_id)`, or hash-shard the leading column. On a hash-partitioned store the same key would be fine, which is why this question cannot be answered without naming the store.</details>

## Incidents

### One channel's reads are slow and every partition looks healthy

Signal: p99 on the list endpoint tracks the slowest partition's p99 rather than the median; per-node CPU is even.

<details><summary>Cause and fix</summary>The query does not supply the partition key, so it fans out to every partition and waits for the slowest, as the opening computes. Nothing is overloaded, which is why the per-node metrics look fine. The fix is a key or a second copy of the data keyed by what the query actually supplies (sections 7 and 8), not more capacity.</details>

### One partition throttles while the table has spare capacity

Signal: throttled reads or writes concentrated on a single key or partition; total consumed capacity well under what is provisioned.

<details><summary>Cause and fix</summary>A hot key: a celebrity account, the largest tenant, today's date bucket or `tenant_id = null` (section 7). Per-partition ceilings apply whatever the table-level provisioning says. Salt the key, bucket it by time, or replicate the hot read key, and pick between those by which cost the read path can absorb.</details>

### Inserts slow down steadily as a table grows

Signal: insert latency climbing with table size; buffer-pool or cache hit rate falling; heavy random read I/O on a write-only workload.

<details><summary>Cause and fix</summary>A random primary key, usually UUIDv4, on a table whose primary-key index has outgrown memory (section 6). Every insert lands at a random leaf and has to fetch that page from disk first. Move to UUIDv7 or ULID for new tables. On an existing table this is a primary-key change, so it is an expand-and-contract migration rather than an `ALTER`.</details>

### A page of results repeats or skips a row

Signal: users report seeing the same item twice while scrolling; reproducible in tests when two rows share a timestamp.

<details><summary>Cause and fix</summary>A sort key with no tie-breaker, or `OFFSET` pagination under concurrent inserts (section 8). Rows with equal sort values come back in an arbitrary order, so the page boundary is not stable. Add the row ID to the sort key and paginate on the pair with a cursor.</details>

### A partition grows until writes to it fail

Signal: partition-size warnings (Cassandra's `partition_size_warn_threshold`), or `ItemCollectionSizeLimitExceededException` on a DynamoDB table with a local secondary index.

<details><summary>Cause and fix</summary>Time-ordered data partitioned by entity alone, or one tenant far larger than the rest, so a partition grows without any bound (section 3). Add a time bucket to the partition key for new data. Existing data has to be rewritten into the new key, because a partition key cannot be changed in place.</details>

## What this does not solve

**Capacity.** A spread key divides the total load across partitions, and the traffic sets that total. Enough partitions, nodes and IOPS still have to exist to absorb it, so the key decides whether the load is survivable and the capacity plan decides whether you are carrying it.

**A second access dimension.** A row sits in the partition its key hashes or ranges to, and it sits there once. One ordering therefore reads a single partition, and any other is the scatter-gather from the opening. Serving a second dimension means a second copy, as a global secondary index or a second table, and that copy charges a write per row and lags behind the base table.

**Authorization.** A tenant in the key decides which rows a query can reach, which removes a class of cross-tenant bug. The key carries no identity, so whether this principal may read this row is a separate check on the request. [Consistency, Lifecycle, and Tenancy](03-consistency-lifecycle-and-tenancy.md) covers where that check belongs.

**ID entropy.** Random bits stop one ID being derived from another: `/orders/1042` leaks your order volume and a UUIDv4 does not. An ID that is known reaches the same row whoever holds it, so possession of an ID must never grant access.

**The order of the decisions.** Each section ends in a choice with a stated cost, and the order changes only what you know when you reach the next one: you choose the partition key against a primary key that is already fixed, and the sort key against a partition key that is already fixed. The costs themselves stay.

## Interview Use

Bring this up immediately after requirements and estimates, before drawing a single service box. Write the access patterns in the "Given X, return Y" form, then propose the keys, then let the architecture follow from them.

| Question | A good answer | What a staff answer adds |
|---|---|---|
| What is your partition key, and why? | Names the key and the read it serves from one partition. | States its cardinality, names the largest value, computes that partition's size and request rate at peak, and gives the mitigation if it does not fit. |
| What is the first hot key in this design? | Identifies a plausible hot key. | Names it before being asked, usually a celebrity, a flagship product, a large channel, today's bucket or `tenant_id = null`, and picks a mitigation with its read-side cost. |
| Which query becomes cross-partition at scale? | Finds one. | Quantifies the tail cost with `0.99 ^ N`, then decides explicitly whether to accept it or to add a second copy keyed differently. |
| Why that ID scheme? | Picks a sortable ID and says it is sortable. | Connects it to the index: random IDs fragment the B-tree once it exceeds memory, and time-ordered IDs create a write hot spot on a range-partitioned store. |
| How do you paginate? | Keyset pagination with a cursor. | Adds the tie-breaker and explains that `OFFSET` both costs more with depth and shifts under concurrent inserts. |

The frame to say out loud: "The main read is X, given Y, ordered by Z, p99 under L. So the partition key is A and the sort key is B, with C as the tie-breaker. The source of truth is D. The first hot key is E, and I mitigate it with F."

Mistakes that cost points: choosing a database before the access patterns exist; a partition key with a few hundred distinct values; a sort key with no tie-breaker; `OFFSET` pagination on a deep list; treating a UUID as a secret; and proposing a key without naming the largest value it will ever hold.

## Quick Reference

```text
access pattern
  Given X, return Y, ordered by Z, with consistency C and latency L
  plus read QPS, write QPS, payload size
  X becomes the partition key. Z becomes the sort key.

the order of the decisions
  entities -> access patterns -> invariants -> R/W class -> source of truth
  -> primary key -> indexes -> partition key -> sort key -> hot keys
  -> denormalization -> cache -> consistency -> retention/migration

relationship shapes
  1:1        one table, unless lifecycles differ
  1:N        reference by default; embed only when bounded and read-critical
  N:M        join entity; two copies on a partitioned store
  tree       adjacency / materialized path / closure, chosen by the dominant read
  series     partition = (entity, time bucket), sort = ts
  blob       bytes in the object store, metadata in the database
  counter    sharded rows, or HLL for distinct, or CMS for frequency

ids
  internal   UUIDv7 / ULID / Snowflake: sortable, no coordination
  public     short base62, mapped by a unique index
  UUIDv4     no order: fragments the primary-key B-tree past memory
  no UUID is a secret (RFC 9562 §8)

partition key
  cardinality, skew, write spread, read locality, cross-partition cost
  hash store:  the whole key is hashed; prefix gives no locality
  range store: a prefix is contiguous and splittable by load
  hot key:     salt (read fan-out N) / time bucket / write-time fan-out / replicas
  DynamoDB:    3,000 RCU and 1,000 WCU per partition, item 400 KB

sort key
  always add a tie-breaker: (ts, id), never ts alone
  keyset pagination: WHERE (ts, id) < cursor -- constant cost at any depth
  OFFSET: computes and discards the skipped rows, and shifts under inserts
  compound sort keys obey the leftmost-prefix rule

scatter-gather tail
  P(all N partitions under their p99) = 0.99^N
  N = 16 -> 0.85     N = 64 -> 0.53     N = 256 -> 0.08
```

## Related Notes

- [Indexes, Copies, and Caches](02-indexes-copies-and-caches.md): the second copy of the data, in all three of its forms, and what each costs per write.
- [Consistency, Lifecycle, and Tenancy](03-consistency-lifecycle-and-tenancy.md): per-pattern consistency, retention and deletion, online schema change, and the tenant in the key.
- [Worked Key Designs](04-worked-key-designs.md): this method applied end to end to eight products.
- [Normalization](05-normalization.md): which key owns which fact, and the anomalies that follow when none does.
- [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md): how the store turns a partition key into placement, and what rebalancing costs.
- [Storage Families](../04-storage/01-storage-families.md): the stores in section 4, in depth.
