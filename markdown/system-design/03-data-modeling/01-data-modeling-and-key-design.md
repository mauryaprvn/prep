# Data Modeling and Key Design

## 1. Interview Positioning

- How do you turn a product sentence into an access pattern that a key can serve?
- For each fact, which store is the source of truth, and which stores hold projections of it?
- What is the difference between a primary key, a secondary key, a composite key, a partition key, and a sort key, and how does each database name them?
- Which ID scheme fits a table, and what does each scheme leak or cost?
- What does the partition key decide, and where is the first hot key?
- Why does pagination need a tie-breaker, and why is `OFFSET` slow on deep pages?
- What does each secondary index cost per write, and when is it stale?
- When do you copy data next to the read, and what keeps the copy correct?
- What does a cache owe you before you add it?
- Which access patterns need strong consistency, and which mechanism protects each invariant?
- How do you delete data from every store, and how do you change a schema with no downtime?
- How do you keep one tenant's rows away from another tenant, both for security and for load?

## 2. The Problem

A chat product stores messages in one table:

```text
messages
  message_id   UUIDv4   PRIMARY KEY
  channel_id
  sender_id
  ts
  body
```

The product requirement is "show the last 50 messages in a channel". The table has 10 billion rows on 64 hash partitions, and the partition key is `message_id`.

A channel's messages are spread over all 64 partitions, because each `message_id` hashes independently. The read must ask all 64 partitions for their newest messages in that channel, then merge. The request finishes only when the slowest partition answers. If each partition answers within 10 ms 99% of the time, the chance that all 64 answer within 10 ms is:

```text
0.99 ^ 64 = 0.526
```

So 47% of requests wait for at least one partition's p99 latency. The p99 of a single partition becomes roughly the p50 of the request. Adding partitions to handle more data makes this worse: at 256 partitions, `0.99 ^ 256 = 0.076`.

The table also has these problems:

- No index serves `(channel_id, ts)`. A database without that index scans every row of the partition.
- `ts` alone does not give a stable order. Two messages with the same timestamp come back in any order, so page 2 can repeat or skip a message from page 1.
- UUIDv4 keys insert at random positions in the primary-key B-tree. Once the index is larger than memory, most inserts read a page from disk first.

None of these are fixed by a faster database, a cache, or more shards. They come from a key that does not match the query. The fix is a key `(channel_id, ts, message_id)`: partition by `channel_id`, sort by `(ts, message_id)` inside the partition. Then the read touches one partition and reads 50 adjacent rows.

The rest of this note is the method that produces that key before the table exists.

## 3. Alternatives

| Approach | What it gets right | Why it falls short |
|---|---|---|
| Pick the database first ("DynamoDB and Redis") | Fast start | Every product forces a key shape. The choice is made before the access patterns that should decide it are known. |
| One normalized table, add indexes as slow queries appear | Correct and simple at small scale | Each new index costs every write. On a sharded store, an index that does not include the partition key turns a read into scatter-gather. |
| Shard and cache later | Defers work | Sharding needs a partition key, and a cache needs a key and an invalidation rule. Both come from the data model. Changing a partition key later is a full data migration. |
| Denormalize everything for read speed | Fast reads | Each copy needs a repair path. Without one, copies drift from the source and nobody can say which copy is correct. |
| Strong consistency everywhere | Simple to reason about | Costs latency and availability on patterns that do not need it, such as view counts and search. |

## 4. The Mechanism

### Step 1: write each requirement as an access pattern

A product requirement is written for people:

> Show a user the last 50 messages in a channel, so they can pick up the conversation where they left off.

A key cannot be designed from "so they can pick up the conversation". Rewrite each requirement in this form:

> **Given X, return Y, ordered by Z, with consistency C and latency L.**

- **Given X**: the input the caller has at query time, such as a `user_id`, a `channel_id`, or a cursor. The key is built from X, because X is what the caller can supply.
- **Return Y**: the fields that come back. Y decides how many stores the read touches. A small Y can live in a cache; a Y that includes a video means an object store.
- **Ordered by Z**: the order the result needs. "Any order" is also an answer, and it is the cheapest one. State it when it is true.
- **Consistency C**: what the caller may see relative to recent writes. Examples: read-your-writes, eventual within 1 s, approximate. Choose one per pattern.
- **Latency L**: the budget, such as p99 under 50 ms. The same sentence with p99 under 2 s is a different system.

The message-history requirement becomes:

> Given a `channel_id` and an optional cursor, return the last 50 messages ordered by timestamp descending, read-your-writes for the sender and eventual within about 1 s for everyone else, p99 under 50 ms.

![From a product requirement to an access pattern, with the resulting key](assets/data-modeling-and-key-design/02-access-pattern-formula.svg)

The key comes from that sentence: partition by `channel_id`, sort by `(ts, message_id)` descending, paginate with a cursor. No database has been chosen yet.

"List a user's messages" and "get a message by id" are two access patterns, even though they read the same table. They have a different X, a different order, and a different latency budget. One query shape that tries to serve both serves neither well.

#### Common translations

| Requirement | Access pattern | Key shape it implies |
|---|---|---|
| Get a user's profile | `GET user BY user_id` | PK = `user_id` |
| List a user's posts | `GET posts WHERE author_id = ? ORDER BY created_at DESC LIMIT N` | partition = `author_id`, sort = `created_at DESC` |
| Home feed | `GET top-N posts visible to viewer_id, ranked` | Precomputed `feed[viewer_id]` list |
| Send a channel message | `APPEND (channel_id, ts, msg)` | partition = `channel_id`, sort = `ts` |
| Page after a cursor | `GET WHERE channel_id = ? AND (ts, id) < cursor LIMIT N` | Same key; cursor = last `(ts, id)` |
| Reserve inventory | `DECREMENT stock[sku] IF stock >= qty` | Conditional write on `sku` |
| Get payment by idempotency key | `GET payment WHERE idem_key = ?` | Unique index on `(customer_id, idem_key)` |
| Fetch video metadata | `GET video BY video_id` | PK = `video_id`; bytes in an object store |
| Search products by keyword | `SEARCH text + facets` | Inverted index |
| Count views per video | `INCR counter[video_id]` (eventual) | Sharded counter |

Three things follow from the table:

- Two patterns on one entity often need two keys. "A user's posts" needs `(author_id, created_at)`. "A post by id" needs `post_id`. At scale these are often two physical layouts.
- A pattern can need a different store, not only a different key. Keyword search with relevance ranking and facets needs an inverted index.
- Some rows imply a pipeline. A sharded counter is several rows and a sum. A precomputed feed is a fan-out writer. "Count views" is a small distributed system.

These give three rules:

> [!IMPORTANT]
> Every index, materialized view, and cache must serve a listed access pattern. If you cannot name the query an index serves, drop the index. It costs every write for as long as it exists.

- Quantify every pattern. Record read QPS, write QPS, payload size, and latency budget. "List a user's posts" at 100 QPS is one B-tree index on one database. At 1 million QPS it is a fan-out pipeline, a per-viewer timeline, and a cache.
- Name a second store early when a pattern needs one. Adding a search index or a timeline store later means a backfill and a dual-write migration.

### Step 2: run the loop in order

After the access patterns are written and quantified, the remaining decisions follow a fixed order. The same order works for a URL shortener, a chat product, a payment system, and a ticketing system.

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

![The fourteen-step loop in four phases](assets/data-modeling-and-key-design/01-pipeline-loop.svg)

Steps 1 to 4 read the product. Step 5 assigns ownership. Steps 6 to 9 decide how each fact is addressed. Steps 10 to 14 handle load, copies, and time. Each step depends on the steps above it. Without step 2, the primary key in step 6 is a guess. Without step 5, the copies made in step 11 become a second source of truth that disagrees with the first.

In an interview or a design review, name the step you are on ("step 8: the partition key for `messages`"). When the discussion moves around, this tells everyone which decision is open.

### Step 3: classify each relationship

The way one entity refers to another decides whether a query reads one partition or many.

![Relationship shapes and the key each one needs](assets/data-modeling-and-key-design/03-relationship-shapes.svg)

**One-to-one.** A `user` and a `user_profile`. Usually one table. Split it only when the halves have different write rates, different access controls, or different lifecycles, for example a hot login table and a cold marketing-preferences table.

**One-to-many.** A `user` and their `posts`. Two ways to store it:

- **Reference.** Each post carries `author_id`. "List this user's posts, newest first" uses an index on `(author_id, created_at)`. Posts can also be read by `post_id` or by hashtag without touching `users`.
- **Embed.** The user row carries a short list, such as `recent_posts = [post1, post2, post3]`. "User with latest posts" becomes one key read. Every post insert now also writes the user row, and the list must stay bounded. A DynamoDB item is limited to 400 KB, so an unbounded embedded list eventually fails.

Reference is the default. Embed when a read cannot afford a join and the embedded list has a fixed maximum size.

**Many-to-many.** A user follows another user. Store a join entity:

```sql
CREATE TABLE follows (
  follower_id  BIGINT,
  followee_id  BIGINT,
  created_at   TIMESTAMPTZ,
  PRIMARY KEY (follower_id, followee_id)
);
```

One row answers two questions. "Who do I follow?" reads by `follower_id`. "Who follows me?" reads by `followee_id`. On a partitioned store, each direction needs its own partition key, so the same edge is stored twice: two tables, or one table plus a global secondary index (which is a second copy, see step 9). The write path must update both copies. Do it in one transaction where the store supports it, or write one copy and derive the other from a change stream.

**Hierarchical.** Comment threads, org charts, file trees.

| Encoding | Read a subtree | Move a node | Insert a leaf |
|---|---|---|---|
| Adjacency list (`parent_id`) | One recursive query in SQL (`WITH RECURSIVE`); one round trip per level in a key-value store | Cheap: update one row | Cheap: one row |
| Materialized path (`/root/a/b/c`) | One prefix range scan | Rewrite the path of every descendant | Cheap: one row |
| Closure table (one row per ancestor-descendant pair) | One indexed lookup | Delete and reinsert pairs for the whole subtree | One row per ancestor (depth + 1 rows) |

Choose by the dominant read. If users load "the whole thread under this post", use a path or a closure table. If users expand one level at a time, an adjacency list is enough.

**Time-series.** Sensors, metrics, events. Partition by entity plus a time bucket, and sort by time inside the partition: `partition = (sensor_id, hour_bucket), sort = ts`. Without the bucket, a busy sensor's partition grows with no limit and eventually exceeds what one node holds or compacts efficiently.

**Immutable events versus mutable state.** Decide per entity:

- **Event log.** Append-only: `order_events(order_id, seq, type, payload)`. Can be replayed, audited, and used to rebuild state.
- **Mutable state.** The current value: `orders(order_id, status, total, ...)`. Cheap point reads.

Many systems keep both. The events are the source of truth, and the state table is a projection built from them. The log answers "what happened?"; the state table answers "what is true now?".

**Large blobs.** Videos, images, attachments. Put the bytes in an object store and the metadata in the database. The database key is part of the object key:

```text
videos table:   video_id -> row { ..., s3_key }
object store:   s3://bucket/videos/{video_id}/master.mp4
```

The repeated `video_id` links the two stores. A row tells you where the bytes are, and an object path tells you which row owns it. Sears, van Ingen, and Gray measured this split in "To BLOB or Not To BLOB" (Microsoft Research, MSR-TR-2006-45): objects under 256 KB performed better in the database, objects over 1 MB performed better in the file system, and between those sizes the read/write ratio and overwrite rate decided. That study used SQL Server and NTFS. Treat the numbers as a starting point, not a rule for every engine. For direct client uploads, see [Pre-Signed URLs](../02-identity-and-access/07-presigned-urls.md).

**Counters and aggregates.** A view count on a popular video, updated thousands of times per second, is one row. Every update takes that row's lock or conflicts on it, whatever the database. Three options:

- **Sharded counter.** `views(video_id, shard_id 0..N-1, count)`. Each write picks a random shard. The read sums N rows. Writes spread N ways; reads cost N rows.
- **Approximate structure.** Use these only for the question each one answers. HyperLogLog estimates the number of distinct items (unique viewers), not a total count. Redis's HyperLogLog uses up to 12 KB and has a standard error of 0.81%. Count-Min Sketch estimates how often each key occurs (views per video across many videos) and can only over-count.
- **Stream plus window.** Write each view as an event to a log, aggregate counts per minute in a separate store, and periodically add the result to the total. This serves both a recent rate and a long-term total. See [Stream Processing](../08-async/02-stream-processing.md).

**Permissions.** Keep authorization data apart from resource data. One common model is a relation tuple `(subject, relation, object)`, as described in Google's Zanzibar paper, owned by an authorization service. The resource model keeps its own keys and asks the authorization service "can this principal do this action on this resource?". If permission columns live inside every resource table, each change to permission rules is a schema change in every resource table.

For each pair of entities, ask which of these shapes it is. The answer removes most candidate keys before you write one.

### Step 4: choose a source of truth for each fact

A **source of truth** is the one store whose value is correct by definition. A **projection** (also called a derived view) is a copy built from the source of truth for one access pattern; it can be deleted and rebuilt.

Most production systems have three to five stores: a database that owns the truth, a search index for full-text queries, a cache for hot reads, an object store for blobs, and a log that carries changes between them. Each one exists because an access pattern needed it.

![Storage families by query shape, with source-of-truth status](assets/data-modeling-and-key-design/04-storage-shape-map.svg)

| Store | Serves cheaply | Serves poorly | Source of truth? |
|---|---|---|---|
| Relational (Postgres, MySQL) | Multi-row transactions, constraints, joins | Very large full-text search, blob storage, time-series at very high ingest | Yes |
| Key-value (DynamoDB, Redis as a database) | Single-key reads and writes at scale | Ad-hoc queries, joins | Yes, when patterns are simple and the store is durable |
| Wide-column (Cassandra, Bigtable, ScyllaDB) | High-rate appends and range scans inside a partition | Cross-partition transactions, ad-hoc queries | Yes, for append-heavy data |
| Document (MongoDB, Firestore) | One entity as a nested document with a flexible schema | Joins, multi-document transactions at scale | Sometimes |
| Search index (Elasticsearch, OpenSearch) | Full-text, facets, relevance ranking | Being the only copy, read-after-write consistency | No: projection only |
| Graph (Neo4j, Neptune) | Multi-hop traversals | Global aggregates, sharding very large graphs | Sometimes; often a projection |
| Object store (S3, GCS) | Cheap durable storage of large objects | Low-latency small reads, queries on content | Yes, for blobs |
| Cache (Redis, Memcached) | Sub-millisecond reads | Durability | Almost never |
| Event log (Kafka, Kinesis) | Ordered, durable, replayable streams | Random reads by key, ad-hoc queries | Yes, for events, within retention |
| Columnar warehouse (BigQuery, ClickHouse) | Scans and aggregates over many rows | Point reads and updates at OLTP rates | Usually derived from OLTP |

The "serves poorly" and "source of truth?" columns matter most. A search index is built asynchronously, can be rebuilt from the source, and changes its mapping as queries change. If the only copy of the product catalog is in Elasticsearch, a mapping change that needs a reindex has nothing to reindex from. Treat it as a projection and the rebuild is a routine job.

A cache follows the same rule. Redis in front of a database speeds up reads. Redis as the only copy of data loses that data on eviction, on `FLUSHALL`, or on a failover before the last writes reached the replica. Use a cache to speed up reads of the truth, not to hold it. The [rate limiter](#rate-limiter-counters) below is the deliberate exception.

For each access pattern, ask what shape it is and which store serves that shape most cheaply. If two patterns need different shapes, they likely need different stores, and one is a projection of the other. State it as one sentence: "X is the source of truth; Y is a projection for pattern P, rebuilt from X by R."

For the families in more depth, see [Storage Families](../04-storage/01-storage-families.md).

### Step 5: name the keys

Five key terms are used throughout the rest of this note.

- **Primary key.** The identifier that names one row uniquely. Each table has exactly one. The database enforces it: not null, not duplicated. Changing a row's primary key means creating a new row. Example: `user_id = 01HQ...` in `users`.
- **Secondary key** (secondary index, alternate key). Another way to find a row. It is a lookup path, not an identity. It may or may not be unique. It can be dropped and rebuilt without losing data. Example: an index on `users.email`.
- **Composite key.** A primary or secondary key made of two or more columns, where the combination is unique. Example: `PRIMARY KEY (tenant_id, resource_id)`. Many tenants can have `resource_id = 7`; each `(tenant, resource)` pair is unique.
- **Partition key.** The part of the key that decides which partition (and so which node) holds the row. In a single-node database, there is no partition key.
- **Sort key** (clustering key, range key). The part of the key that orders rows inside one partition.

```text
PRIMARY KEY: identity (exactly one per table, enforced)
  single column:   PRIMARY KEY (id)
  composite:       PRIMARY KEY (tenant_id, id)       still one primary key, two columns

SECONDARY KEY: lookup path (any number, optional, droppable)
  single column:   INDEX (email)
  composite:       INDEX (author_id, created_at)
  unique:          UNIQUE INDEX (email)               uniqueness without being the primary key
```

Each database uses these ideas under different names:

| Database | Primary key | Secondary key | Composite key |
|---|---|---|---|
| Postgres / MySQL | `PRIMARY KEY (id)` | `CREATE INDEX`, `CREATE UNIQUE INDEX` | `PRIMARY KEY (a, b)` or `INDEX (a, b)` |
| DynamoDB | Partition key alone, or partition key + sort key | GSI (own partition key), LSI (same partition key, different sort key) | The primary key is composite when a sort key is defined |
| Cassandra / ScyllaDB | `PRIMARY KEY ((partition cols), clustering cols)` | Secondary indexes exist (SAI in Cassandra 5.0) but the usual answer is a second table | `PRIMARY KEY ((a, b), c, d)`: `(a, b)` is a composite partition key |
| MongoDB | `_id` (`ObjectId` by default) | `createIndex({field: 1})` | Compound index: `createIndex({a: 1, b: -1})` |
| Redis | The key string (`user:123`) | None built in; maintain extra keys or sorted sets | Built into the string: `user:{tenant}:{id}` |
| Bigtable / HBase | Row key (one byte string, sorted) | None built in; second table or CDC projection | Built into the row key: `tenant#user#ts` |
| Elasticsearch | Document `_id` | Every indexed field is searchable | Multi-field queries, not keys |
| S3 / GCS | Object key (the full path) | None; list by prefix only | Built into the path: `videos/{video_id}/{rendition}.mp4` |
| Spanner / CockroachDB | `PRIMARY KEY (...)` | `CREATE INDEX` (Spanner can interleave an index in a parent table) | `PRIMARY KEY (a, b)`; interleaving uses the parent's key as a prefix |

> [!WARNING]
> In DynamoDB, "the PK is `user_id`" often means only the partition key. When a sort key is defined, the primary key is `(partition_key, sort_key)`, and two items with the same partition key and different sort keys are different rows.

> [!WARNING]
> In Cassandra, `PRIMARY KEY (a, b, c)` makes only `a` the partition key; `b` and `c` are clustering columns. Write `PRIMARY KEY ((a, b), c)` to partition by `(a, b)`.

A secondary index in DynamoDB or Cassandra is not the same object as a Postgres index. A Postgres index is a B-tree on the same node, updated in the same transaction as the row. A DynamoDB GSI is a second copy of the data with its own partition key, updated asynchronously (step 9).

### Step 6: choose the primary key

A primary key picks out one row. The kind of key also decides whether IDs can be generated without coordination, whether URLs leak business volume, and how the primary-key index behaves as the table grows.

**Natural or synthetic.** A natural key comes from the data: an email address, an ISBN, a slug. Natural values change (people change email addresses) and can collide or be reused. Every foreign key that points at a natural key must change with it. Keep natural identifiers as columns with unique indexes. Use a **synthetic key** (an opaque generated value such as a UUID, ULID, Snowflake, or auto-increment integer) as the primary key. It has no business meaning and never changes, so foreign keys can point at it permanently.

**Which synthetic scheme.**

| Scheme | Time-sortable | Generated without coordination | Guessable | Size |
|---|---|---|---|---|
| Auto-increment | Yes | No: one sequence per database (or per-shard ranges) | Yes: next value is `n + 1` | 8 bytes |
| UUIDv4 | No | Yes | Not by construction (122 random bits) | 16 bytes |
| UUIDv7 | Yes (48-bit millisecond timestamp first) | Yes | Timestamp is readable; the rest is random or a counter | 16 bytes |
| ULID | Yes (48-bit millisecond timestamp first) | Yes | Timestamp is readable; 80 random bits (monotonic mode increments them within one millisecond) | 16 bytes, 26 characters as text |
| Snowflake | Yes | Needs a unique `worker_id` per generator | Timestamp, worker, and sequence are readable | 8 bytes |
| KSUID | Yes (32-bit second timestamp first) | Yes | Timestamp is readable; 128 random bits | 20 bytes |

- Auto-increment works for one primary database. On a sharded system, every shard must draw from a shared sequence or be given its own range or step (MySQL's `auto_increment_increment` and `auto_increment_offset` do the second). It also leaks volume: `/orders/1042` tells a visitor about how many orders exist.
- UUIDv4 needs no coordination but has no order. Each insert lands at a random place in the primary-key B-tree. When the index is larger than memory, inserts read random pages from disk and split pages across the whole tree. RFC 9562, which defines UUIDv7, gives better database index locality as a reason for time-ordered UUIDs.
- UUIDv7, ULID, and Snowflake put a timestamp in the leading bits, so IDs sort roughly by creation time. New rows go to the right edge of the B-tree, and a range scan on `id` is also a range scan on time. Snowflake packs `(timestamp, worker_id, sequence)` into 64 bits, so it fits a `BIGINT`. The cost is assigning unique worker IDs and handling clock steps backwards on a generator.

> [!NOTE]
> Time-ordered IDs make the newest key range a write hot spot on a range-partitioned store (Bigtable, HBase, Spanner, CockroachDB): all inserts go to the last range. Hash-partitioned stores do not have this problem. On range-partitioned stores, put a high-cardinality value (tenant, user) before the time-ordered ID.

**Composite or single column.** `PRIMARY KEY (tenant_id, resource_id)` enforces uniqueness inside a tenant, makes "list everything for tenant X" one range scan on a range-ordered index, and gives a natural partition key for sharding by tenant. Use a composite primary key when the common unit of access is "everything that belongs to one parent".

**Public or internal.** The ID in a URL does not have to be the ID used in joins:

- **Internal ID.** A Snowflake or ULID used in foreign keys, joins, and indexes.
- **Public ID.** A short opaque string, such as base62 `abc123xyz`, used in URLs and API responses.

Map one to the other with a unique index. This lets you change the internal representation without breaking URLs, and it stops sequential internal IDs from leaking volume.

**Enumeration.** If a URL is `/orders/1042`, anyone can try `/orders/1043`. Two defenses, used together:

- Authorize every read against the requesting principal. This is the actual fix.
- Use IDs with enough random bits (UUIDv4, or the random part of UUIDv7 or ULID) so that a bug in authorization is harder to exploit by walking IDs.

> [!CAUTION]
> Do not treat any UUID as a secret. RFC 9562 (section 8) says implementations should not assume UUIDs are hard to guess and must not use them as security capabilities, that is, identifiers whose possession grants access. UUIDv7 and ULID also reveal creation time. A share link that grants access needs a separate random token from a cryptographic generator, or a signed URL.

### Step 7: choose the partition key

The primary key gives identity. On a partitioned store, the **partition key** decides where each row lives. It decides three things:

1. **Placement.** The store hashes the partition key (hash partitioning) or compares it to range boundaries (range partitioning) to pick a partition, and each partition lives on a node.
2. **Which queries read one partition and which read many.** A query that supplies the partition key goes to one partition. Any other query is scatter-gather, with the tail-latency cost shown in section 2.
3. **Where hot spots appear.** If one key value gets most of the traffic, its partition gets most of the traffic.

![Partition key choices from coarse to fine, and mitigations for a hot key](assets/data-modeling-and-key-design/05-partition-key-spectrum.svg)

A coarse partition key such as `country` keeps related rows together but has about 200 values. One partition (`US`) takes most of the traffic. A fine partition key such as `(user_id, hour_bucket)` spreads writes evenly, but "list this user's history" now reads one partition per hour. Choose the key that serves the most common read from one partition while keeping any single partition below its limits. There is usually a trade-off to name, not a clean win.

Check each candidate partition key against these properties:

- Cardinality. Enough distinct values to spread over the cluster? `country` has about 200; `user_id` has millions.
- Skew. Is one value much larger or busier than the rest? A celebrity account, the `support@` mailbox, the `null` tenant, today's date.
- Write distribution. Do writes spread across nodes, or concentrate on one?
- Read locality. Does the common query fit in one partition?
- Cross-partition cost. How many queries must read many partitions?

**Hash versus range partitioning changes what a key prefix means.** On a hash-partitioned store (DynamoDB, Cassandra), the whole partition key is hashed:

- `partition = tenant_id`, `sort = document_id` puts each tenant in one partition. "List tenant T's documents" reads one partition, and the largest tenant is the hottest partition.
- `partition = (tenant_id, document_id)` hashes each document separately. Load spreads, and "list tenant T's documents" becomes scatter-gather or needs a second table keyed by tenant.

On a range-partitioned store (Bigtable, HBase, Spanner, CockroachDB), a key that starts with `tenant_id#` keeps each tenant in a contiguous key range. The store can split a busy range into smaller ranges by load, so one tenant's rows can be both together and spread over several nodes. A single hot row still cannot be split.

For hash and range partitioning, rebalancing, and routing in depth, see [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md). *Designing Data-Intensive Applications* (1st edition), chapter 6, covers the same material, including hot spots and secondary indexes on partitioned data.

#### Mitigations for a hot key

**Salt the key.** Add a bucket number to the partition key. Before: `partition = celebrity_id`, so every write goes to one partition. After: `partition = (celebrity_id, bucket)` with `bucket = hash(post_id) % 16`. Writes spread over 16 partitions. Every read must query all 16 buckets and merge, so use this only where reads can pay that cost, and only for keys known to be hot.

**Bucket by time.** Add `hour_bucket` or `day_bucket` to the partition key for time-ordered data. Each partition has a bounded size, and load moves to a new partition each period. "The whole history" now scans many partitions.

**Add a tenant dimension.** In a multi-tenant system, `tenant_id` belongs in every key, for isolation (step 14). Whether it is the whole partition key or only a prefix is the hash-versus-range decision above.

**Move work from read time to write time.** If many users read a value that is computed from many rows, compute it once at write time. A home timeline is the standard case: for most authors, each new post is written into each follower's timeline, so each read is one key lookup. The [timeline example](#follow-graph-and-home-timeline) shows where this stops working: an author with 100 million followers.

**Replicate a hot read key.** For a key that is read far more often than it changes, keep N copies (`post:42#r0` to `post:42#r7`), read a random copy, and update all copies on write. Read load splits N ways; each update costs N writes.

> [!WARNING]
> A partition has hard limits. In DynamoDB each partition delivers at most 3,000 read capacity units and 1,000 write capacity units per second. Adaptive capacity can move a single busy item into its own partition, but that item is still capped at 3,000 RCU and 1,000 WCU. A key that needs more must be salted or buffered.

Hot keys that appear in most systems:

- The `null` tenant. If `tenant_id` is nullable, every unowned row shares one partition. Make it non-null, or give unowned rows their own explicit key scheme.
- Today's date. In a table partitioned by date, every current write goes to one partition. Salt it, bucket by hour, or do not partition on the raw date.
- The largest customer. Find the biggest tenant, user, or channel before you commit to a key, and compute its partition's size and request rate.

**Region in the key.** Putting `region` first (`(region, tenant_id, ...)`) lets the routing layer send each request to the region that owns the row. The key alone does not place data in a region. That needs either a separate deployment per region or a database feature that pins key ranges to locations, such as CockroachDB's `REGIONAL BY ROW` tables. Adding region to the key later is a full re-partition. See [Multi-Region and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md).

In an interview, after you propose a partition key, name the largest tenant, user, or channel, describe its partition under peak load, and give the mitigation if it does not fit.

### Step 8: choose the sort key

The partition key gets the row to the right partition. The **sort key** orders rows inside it, so a range read, a page of results, or a time window is one sequential read.

Most sort keys implement "newest first". Two equivalent options:

- Sort by `ts` ascending and query `ORDER BY ts DESC LIMIT N`. Most engines can read an index backwards.
- Sort by `(MAX_TS - ts)` ascending, a reverse timestamp, so the newest row is physically first. This is useful in stores that only scan forward, such as Bigtable and HBase row keys.

**The tie-breaker.** Two messages can share a timestamp. A query "the next 50 older than `cursor_ts`" then returns them in any order, and across two pages one message can appear twice or not at all. Make the sort key unique by adding the row ID:

```sql
SELECT * FROM messages
WHERE channel_id = $1
  AND (ts, message_id) < ($2, $3)        -- cursor from the last row of the previous page
ORDER BY ts DESC, message_id DESC
LIMIT 50;
```

`(ts, message_id)` is a total order. The cursor holds both values, so each page continues exactly after the previous one. This is **keyset pagination** (also called cursor pagination).

**Why `OFFSET` is slow.** `LIMIT 50 OFFSET 10000` still reads the 10,000 skipped rows and discards them. The Postgres documentation states that rows skipped by `OFFSET` "still have to be computed inside the server". Page 200 costs 200 times page 1. With keyset pagination, every page is an index seek plus 50 rows, whatever its depth. `OFFSET` pages also shift when rows are inserted between requests, so a reader can see a row twice.

**Compound sort keys.** `sort = (status, priority, due_at)` makes "open tickets by priority, then due date" one range scan. The order only works when the query fixes the leading columns: you cannot range over `due_at` alone without fixing `status` first. Column order in a compound sort key is a design decision. The same leftmost-prefix rule applies to composite B-tree indexes; see [Index Design](03-index-design.md).

Sort keys also serve these patterns:

- Time ranges. `partition = sensor_id, sort = ts` makes `WHERE sensor_id = ? AND ts BETWEEN a AND b` one sequential read.
- Prefixes. A string sort key such as `/team/eng/proj/widget` lets "everything under `/team/eng/`" be one range scan. This is the materialized-path encoding from step 3.
- Grouping by another field. Prefix the sort key with a field to cluster rows by it, for example `status#ts`, so each status is a contiguous range inside the partition.

The partition key and sort key together are the physical layout of a row: which partition it is in, and where it sits next to its neighbors. Patterns that do not fit one partition need a secondary index.

### Step 9: add secondary indexes, each with its write cost

A secondary index is a **projection of the table, ordered for a different access pattern**. It is a derived copy, and it has the cost and staleness of a derived copy.

| Index | Where it lives | Scope | Cost |
|---|---|---|---|
| Local secondary (DynamoDB LSI, document-partitioned index) | Same partition as the base rows | Inside one partition | Updated with the base row; DynamoDB LSIs support strongly consistent reads |
| Global secondary (DynamoDB GSI, term-partitioned index) | Partitioned by its own key | Across partitions | Extra storage and write capacity; in DynamoDB, updated asynchronously |
| Covering | Same structure as another index, plus extra columns | Avoids reading the base row | Faster reads, more storage |
| Inverted | Term to list of documents | Full-text search | Usually built asynchronously in a separate engine |
| Partial / filtered | Only rows matching a predicate | Selective queries | Small when the predicate is selective |

*Designing Data-Intensive Applications* (1st edition, chapter 6) calls the local kind "partitioning secondary indexes by document" and the global kind "by term". A local index needs a scatter-gather read when the query does not include the partition key. A global index makes that read a single-partition lookup, but one base write may update index entries on other partitions.

Rules for indexes:

- Each index serves a listed access pattern. Indexes added "to be safe" cost every write and confuse readers about what the table is for.
- An index is not a source of truth. It can be rebuilt from the base table, and sometimes must be: when the access pattern changes, when the partitioning changes, or when an index is corrupted.
- Count the write cost. With five secondary indexes, an insert writes the row plus five index entries: six writes. An update that changes an indexed column must remove the old index entry and add a new one, so in the worst case it touches 1 + 2 × 5 = 11 entries. In DynamoDB, changing a GSI key attribute costs two index writes, a delete and a put. In Postgres, an update that cannot be done as a heap-only tuple (HOT) inserts a new entry in every index, and `VACUUM` removes the old ones later.
- Building an index on a large table is an operation. Inside one Postgres database, `CREATE INDEX CONCURRENTLY` builds without blocking writes, but it takes two table scans and waits for older transactions. If it fails, it leaves an `INVALID` index that is ignored by queries but still costs every write; drop it and retry. A DynamoDB GSI added to an existing table is backfilled by the service. A new projection in another store, such as a search index, needs the dual-write and backfill sequence in step 13.
- Know when an index is stale. DynamoDB updates GSIs asynchronously; AWS documents that changes normally propagate "within a fraction of a second" but can take longer, and GSIs support only eventually consistent reads. Postgres, MySQL, Spanner, and CockroachDB update their secondary indexes in the same transaction as the row. If a pattern needs to read its own write through a DynamoDB GSI, read the base table instead.

> [!WARNING]
> A DynamoDB GSI with too little write capacity throttles writes to the base table. AWS documents that a table write succeeds only if the table and all its GSIs have enough write capacity. Provision each GSI's write capacity at least equal to the table's.

> [!WARNING]
> A DynamoDB table with an LSI limits each partition key value to 10 GB across the table and its LSIs. Above that, writes to that key fail with `ItemCollectionSizeLimitExceededException`. LSIs must also be defined when the table is created. Use a GSI when an item collection can grow without limit.

**The inverted index.** A B-tree index maps a column value to rows, in sorted order. An inverted index maps each token in a body of text to the documents that contain it:

```text
"laptop"  -> [doc_42, doc_88, doc_103]
"red"     -> [doc_42, doc_91]
query "red laptop" -> intersect -> [doc_42]
```

Postgres has an inverted index: a GIN index on a `tsvector` column supports full-text search, and is enough for moderate search inside the primary database. A dedicated search engine is the better choice when you need relevance tuning, language analyzers, facets over large result sets, or search load kept off the primary database. In that case, the search index is a projection of the source of truth, kept current by change events, and never the only copy. See [Inverted Index](../09-specialized-structures/03-inverted-index.md).

For index types, column order, and query planning, see [Index Design](03-index-design.md).

### Step 10: copy data next to the read, with a repair path

Normalization stores each fact in one place. It is the right default for correctness, storage, and readability. **Denormalization** stores a copy of a fact next to a read that needs it, so the read avoids a join or a second lookup. It is a trade-off with an ongoing maintenance cost.

Common forms:

- Embedded display fields. A `comment` row carries `author_name` and `author_avatar_url`, so a comment list renders without joining `users`.
- Materialized view. `user_stats(user_id, post_count, follower_count)`, maintained by a stream consumer. Reads are one row.
- Precomputed timeline. `home_feed(viewer_id, post_id, score)`, filled by a fan-out worker on each post. The home page is one key read.
- Read model (CQRS). A separate order-summary table shaped for the order list page, distinct from the order entity on the write side.
- Reverse-direction copy. `following(user_id, followee_id)` and `followers(user_id, follower_id)`: one edge stored twice so both directions are one partition read.

Each copy has three costs that the design must state:

- Staleness. When an author renames themselves, every copied `comment.author_name` is wrong until something updates it. State the bound in seconds and decide whether the UI shows the old value during that time.
- A repair path. Every copy needs a way back to the source value: an event-driven update (the source write emits an event and a consumer updates the copies), a scheduled reconciliation job that recomputes the copy, or both. A copy without a repair path is a bug that has not been reported yet.
- One writer. If application code writes both `users.name` and `comments.author_name`, a crash between the two writes leaves them different, and nothing says which is correct. Only the source of truth is written by request code. Copies are written only by the consumer of the source's change events.

Normalize when updates are frequent, reads are rare, the copies must always agree, or storage cost dominates. Denormalize when reads dominate, bounded staleness is acceptable, and the join is on the hot path.

State the source and the repair path in one sentence: "`users` is the source of truth for the name; `comments.author_name` is updated by a consumer of `user_updated` events, and a daily job reconciles mismatches."

To write to the source and publish the change event without losing either, use a transactional outbox or change data capture; see [Messaging and Streams](../08-async/01-messaging-and-streams.md). For what goes wrong with derived copies and how to repair them, see [Derived Data: Failure Modes and Repair](../08-async/03-derived-data-failure-modes.md). For normal forms and when to break them, see [Normalization and Denormalization](02-normalization-and-denormalization.md).

### Step 11: design cache keys and the cache's contract

A cache is a fast copy of source-of-truth data, addressed by key, that can lose any entry at any time. Entries can be stale, evicted, or wiped.

The cache key is part of the design. Use a fixed convention:

```text
object:<entity>:v<version>:<id>        user:v3:123
list:<scope>:<query-signature>         feed:user:123:p1
neg:<entity>:<id>                      neg:user:99999          (negative cache: "not found")
tenant:<tenant_id>:<rest>              tenant:acme:user:v3:123
```

Include three parts:

- Entity type (`user`, `feed`, `flag`), so a whole class of entries can be found and cleared.
- Schema version (`v3`). A deploy that changes the cached value's shape bumps the version. Old entries are never read again and expire by TTL, with no manual flush.
- Scope (`tenant_id`, `region`, `user_id`). A key without the tenant can serve one tenant's data to another.

Before adding a cache, answer six questions:

1. **What is cached?** A row, a list, or a computed aggregate.
2. **Who writes it?** Filled on a miss (cache-aside or read-through), on the write path (write-through), or by a background builder.
3. **Who invalidates it?** TTL, an explicit delete on a write event, or a version bump.
4. **How stale can it be?** A number: "bounded by a 60 s TTL". "Eventually consistent" is not a number.
5. **What happens on a miss?** Where is the value recomputed, at what latency, and what happens when many requests miss at once?
6. **What happens when the cache is down?** Does the database have capacity for the full read load, or does the service shed load?

The fill and write strategies:

| Strategy | How it works | Trade-off |
|---|---|---|
| Cache-aside | Application reads the cache; on a miss, reads the database and sets the cache | Default for most services. A delete-then-stale-set race can put an old value back; use short TTLs or versioned values |
| Read-through | The cache library or proxy loads from the database on a miss | Same behavior as cache-aside, with loading moved out of application code |
| Write-through | Each write updates the database and the cache | Cache stays warm for written keys. The two writes are not atomic: if the cache write fails, the entry is stale until TTL |
| Write-behind | Write goes to the cache; the database is updated asynchronously | Fast writes. Writes acknowledged but not yet flushed are lost if the cache node fails |
| Stale-while-revalidate | Serve the stale value and refresh in the background | Good for hot data with loose freshness needs |

**Cache stampede.** A hot key expires. Ten thousand concurrent requests miss at the same moment, all query the database, and all rebuild the same value.

![Cache stampede on one hot key, and the mitigations](assets/data-modeling-and-key-design/07-cache-stampede.svg)

The mitigations address different parts of the problem:

- Singleflight (request coalescing). Only one rebuild per key runs at a time; other requests wait for its result. This limits database load for one hot key.
- Soft TTL with background refresh. Refresh a popular entry before it expires, while the old value is still served. Readers do not wait for the rebuild.
- TTL jitter. Add a random offset to each TTL. 10,000 keys set at the same time with a fixed TTL all expire together; with a 5-minute jitter window, they expire at about 33 per second. Jitter does not help a single hot key.

**Negative caching.** When requests for missing IDs are common (scrapers, broken clients), cache the "not found" result for a short TTL. Without it, every such request reaches the database. Delete the negative entry when the row is created, or the new row is invisible until the TTL ends.

For cache placement, invalidation, hot keys, and CDNs in depth, see [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md).

### Step 12: choose consistency per access pattern

"How consistent is this system?" has no single answer. Ask how consistent each access pattern must be.

```text
stronger
  linearizable           a read sees every write that completed before it started
  serializable           transactions behave as if run one at a time
  ------------------------------------------------------------------
  read-your-writes       a client sees its own writes
  monotonic reads        a client never sees older data after newer data
  bounded staleness      reads lag by at most a stated time
  eventual               replicas converge if writes stop
  approximate            the value has a stated error
weaker
```

Linearizability is about single objects and real-time order; serializability is about transactions. They are different guarantees, and a system can provide one without the other. For isolation levels, see [Transaction Isolation and MVCC](../06-consistency/01-transaction-isolation-and-mvcc.md).

One system needs several levels. In a payment system, "insert a charge with this idempotency key" must reject a concurrent duplicate. "List my past charges for analytics" can lag by minutes. "Trending merchants this week" is statistical, and ±5% is fine.

Cases where strong consistency is required:

| Use case | Invariant |
|---|---|
| Uniqueness (email, idempotency key) | Two concurrent writers cannot both succeed |
| Money and balances | No double debit; balance never below its limit |
| Inventory reservation | Seat 12A goes to exactly one buyer |
| Permission revoke at the enforcement point | A revoke takes effect for the next check |

The mechanisms, from cheapest:

- Unique constraint or unique index. The database rejects the duplicate. Use it wherever it fits.
- Idempotency key. The client sends a key with each request; the server stores the key with the result and returns the stored result on a retry. The mechanism underneath is a unique constraint on `(customer_id, idem_key)`. See [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md).
- Optimistic locking. The row has a `version` column, and updates are conditional: `UPDATE ... WHERE id = ? AND version = ?`. If another writer changed the row, zero rows update and the client re-reads and retries.
- Conditional write (compare-and-set). Set a single key's state only if it currently has an expected value: "set the seat to `held` only if it is `available`".
- Transactions. Atomic changes to several rows in one database, for invariants that span rows.
- Reservations with TTL. Hold a resource for N seconds and release it on timeout. Used for seats, carts, and leases.
- Ledger. Append entries and derive the balance from them. Never update a balance in place. This makes money systems auditable and reconcilable.
- Reconciliation jobs. Scan for drift between projections and the source of truth, then alert or repair.

For these mechanisms in depth, see [Concurrency Control](../06-consistency/02-concurrency-control.md).

**Exact or approximate.** Money and counted votes must be exact. View counts, trending lists, leaderboards past the top 100, and distinct-user counts on dashboards can be approximate, which allows sharded counters, buffered increments, HyperLogLog, and Count-Min Sketch. State the choice: "View count is approximate. It may lag by up to 10 s and may under-count by the events lost if a buffering node crashes."

Two common errors: making everything strongly consistent (unaffordable at scale) and making everything eventual (some invariants break silently). For each pattern, name the invariant and the mechanism that protects it.

### Step 13: plan time, retention, deletion, and schema change

Schemas live for years. Time and lifecycle are part of the data model.

**Three timestamps.** They mean different things:

- **`created_at`**: when the row was inserted, by database clock. Useful for debugging and audit.
- **`updated_at`**: when the row last changed. Set by a trigger or by every write path.
- **`event_time`**: when the real-world event happened. It can be minutes behind `created_at` (an offline mobile client) or weeks behind (a backfill).

For analytics and time series, use `event_time`. `created_at` includes ingestion delay.

**Retention mechanisms.**

- Database TTL. DynamoDB, Cassandra, and Redis can expire rows at a stored time. DynamoDB deletes expired items in a background process, which can take a day or more after expiry. Until then the items still appear in reads, queries, and scans; filter on the expiry attribute in reads that must not see them.
- Application sweeper. A background job deletes rows past their expiry, where the database has no TTL.
- Object lifecycle rules. S3 and GCS move objects to colder storage classes and then delete them.

**Soft delete or hard delete.**

| | Soft delete (`deleted_at`) | Hard delete |
|---|---|---|
| Reversible | Yes, within the retention window | No (except from backups) |
| Index and query impact | Every query must filter deleted rows; use partial indexes `WHERE deleted_at IS NULL` | None |
| Meets erasure requests (GDPR) | No: data is still present | Yes, once every copy is gone |
| Audit | Keeps history | Loses it unless logged elsewhere |

Many systems use both: soft delete for a window (undo, recycle bin), then a background hard delete that also emits a `deleted` event.

> [!IMPORTANT]
> A delete in the source of truth is not a delete in the system. Every projection that holds a copy (search index, caches, warehouse, other services) must receive the deletion, or deleted content keeps appearing in search results months later.

The right to erasure under GDPR needs deletion in every store that holds the user's data, within a stated time. The event log is the hardest, because it is append-only by design. Two approaches:

- **Crypto-shredding.** Encrypt each user's personal data with a per-user key kept in a separate store. To forget the user, delete the key. The events remain; the personal data in them cannot be decrypted.
- **Short retention for personal data.** Topics that carry personal data have short retention; long-term storage holds only de-identified data. This limits how far back you can replay.

Backups also contain the data. State how long backups are kept and how erasure applies to them.

**Changing a schema with no downtime.**

- Adding a nullable column is cheap in current databases. In Postgres, `ADD COLUMN` with no default or with a non-volatile default stores the default in table metadata and does not rewrite the table. A volatile default such as `clock_timestamp()` rewrites the whole table and its indexes.
- Renaming a column is instant as DDL in Postgres, but it breaks every running application instance that still uses the old name. A fleet cannot switch names at one instant.
- Changing a column's type usually rewrites the table and has the same fleet problem.

> [!WARNING]
> Even an instant `ALTER TABLE` takes an `ACCESS EXCLUSIVE` lock in Postgres. If a long transaction holds a lock on the table, the `ALTER` waits, and every query that arrives after it queues behind the `ALTER`. Set `lock_timeout` (for example, a few seconds) on migration sessions and retry, so a blocked migration fails instead of stopping all traffic.

For renames and type changes, use expand and contract:

1. **Add** the new column or table next to the old one.
2. **Dual-write.** The application writes both on every change.
3. **Backfill.** A background job copies existing rows into the new column, in batches.
4. **Switch reads** to the new column, still writing both.
5. **Validate.** Compare old and new for a period; both are still written.
6. **Drop** the old column, after the application stops writing it.

![Online schema migration in six steps](assets/data-modeling-and-key-design/08-online-schema-migration.svg)

Dual-write must start before the backfill. If the backfill runs first, rows changed during the backfill are missing from the new column. Each step is a separate deploy, and the old and new application versions must both work at every step. Steps 1 to 5 can be rolled back; step 6 cannot, so take a backup first. The whole sequence can take days or weeks while the system serves traffic.

### Step 14: put the tenant in every key

In a multi-tenant system, many customers (tenants) share the same physical stores. A modeling error shows up as either a noisy neighbor or a cross-tenant data leak.

The usual first defense is a filter in every query:

```sql
SELECT * FROM documents WHERE id = $1 AND tenant_id = $2;
```

This is a runtime check. A new feature, an admin tool, or a debug endpoint that forgets `AND tenant_id = $2` returns another tenant's row.

![The same forgotten tenant filter against three designs](assets/data-modeling-and-key-design/09-tenancy-key-vs-where.svg)

Make the tenant part of the key: `PRIMARY KEY (tenant_id, document_id)`. What this blocks depends on the store:

- In SQL, a query `WHERE document_id = 'doc-7'` still runs, using the index if it can and scanning otherwise, and returns `doc-7` from every tenant. The composite key enforces per-tenant uniqueness and makes per-tenant scans cheap; it does not reject the query.
- In DynamoDB and Cassandra, `GetItem` and `Query` require the partition key, and Cassandra rejects a query that would scan all partitions unless it says `ALLOW FILTERING`. A `Scan` with a filter still reads every tenant.
- In the data-access layer, if every repository method takes a `tenantID` and there is no method without it, a forgotten filter does not compile. This protects the code that uses the layer; raw SQL and scans bypass it.
- In the database, Postgres row-level security adds a policy predicate to every query from the application role. The request sets the tenant once per session or transaction (for example `SET app.tenant_id = ...`), and the policy `USING (tenant_id = current_setting('app.tenant_id')::uuid)` filters every query. Superusers and roles with `BYPASSRLS` always bypass policies; table owners bypass them unless the table has `FORCE ROW LEVEL SECURITY`. Run the application as a separate role.

Use the tenant in the key and a tenant-required data-access layer everywhere. Add row-level security where a leak would be severe. A tenant in the key is a structural defense, not authorization: still authorize each request against the principal.

**Isolation levels for storage.**

| Approach | Advantage | Cost | Fits |
|---|---|---|---|
| Shared tables | Cheap; one schema to migrate | Noisy neighbors; one incident affects all tenants | Many small tenants |
| Schema or database per tenant | Per-tenant operations (backup, restore, move) | Many migrations to run; connection and catalog overhead | Enterprise and mid-size tenants |
| Cluster or region per tenant | Strong isolation; residency control | High operational cost per tenant | Large or compliance-bound tenants |

Many systems mix these: shared tables for the free tier, dedicated databases or clusters for the largest customers. The cut-off is a business decision with an architecture cost.

**Noisy tenants.** One tenant sends 100 times its normal traffic (a load test, a launch, a runaway script) and slows everyone else. Mitigations, applied together:

- Per-tenant quotas and rate limits before requests reach the data layer. See [Distributed Rate Limiter](../10-problems/01-distributed-rate-limiter.md).
- Partition key choice. With `tenant_id` as the whole partition key (hash store) or a key prefix (range store), the tenant's load lands on its own partitions; whether that isolates or concentrates the damage depends on the hash-versus-range choice in step 7.
- Dedicated capacity for the largest tenants: their own tables, databases, or clusters.

Other security details from the same discipline:

- Use IDs with random bits in URLs (step 6), as a second line of defense.
- Authorize every read, including admin tools.
- Do not reveal existence. Return the same response (usually `404`) for "does not exist" and "exists but you cannot see it", with similar timing.
- Audit log. For writes that move money, change permissions, or touch personal data, write an append-only audit record (who, what, when, before and after) to its own table or topic, with its own retention.

### Key designs for eight products

The same loop produces different keys for different products. Each example below states the access patterns, the source of truth, the keys, the hot key, the consistency level, and the main failure.

#### URL shortener

`POST /shorten(long_url) -> short_code` and `GET /{short_code} -> redirect`. About 100 reads per write. Redirect p99 under 50 ms.

Access patterns:

- `GET url BY short_code`: very high QPS.
- `INSERT url(short_code, long_url, owner_id)`: low QPS.
- `LIST urls BY owner_id`: rare, for the owner's dashboard.

Source of truth: a relational database or a key-value store, keyed by `short_code`. At very high read rates a managed key-value store is simpler to operate than database replicas.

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

`short_code` is both the public ID and the primary key, which is unusual. A hash of the long URL is a poor choice: hashes truncated to a short length collide, and two users shortening the same URL may need different codes (for separate analytics). Two workable options:

- base62 of a Snowflake. Unique with no lookup. A 64-bit Snowflake needs up to 11 base62 characters, because `62^11 ≈ 5.2 × 10^19` is larger than `2^63 ≈ 9.2 × 10^18`. It reveals creation time.
- Random 7-character base62. `62^7 ≈ 3.5 × 10^12` codes. Insert with a uniqueness check (conditional put) and retry on collision. Shorter, and reveals nothing.

Partition by hash of `short_code`; there is no skew by key design.

Cache `code:v1:{short_code} -> long_url` with a long TTL, filled on read. At 100:1 reads, the cache serves nearly all redirects.

Hot key: one viral link at 100,000 QPS. Serve the redirect from the CDN, which can cache an HTTP redirect with no backend call, and replicate the hot cache key if needed. Choose the status code deliberately: browsers cache a `301` permanently, so later clicks never reach your servers and click analytics stop; a `302` or `307` keeps every click visible at the cost of more traffic.

Consistency: eventual is fine. A redirect that is one second stale is acceptable.

Failure: if the cache is down, the database receives the full read load. Plan database capacity for that case, or add a small in-process LRU cache on each redirect server so a cache outage degrades latency instead of failing requests.

Avoid sequential auto-increment codes: they reveal the total number of URLs created and let anyone walk every link. Branded codes such as `acme/sale` are a separate namespace with their own reservation table and conflict rules.

#### Follow graph and home timeline

Users follow each other one-directionally. The home timeline shows the newest or highest-ranked posts from followed accounts. A few accounts have 100 million followers.

Access patterns:

- `GET tweet BY tweet_id`
- `LIST tweets BY author_id ORDER BY ts DESC`
- `LIST home_timeline(viewer_id) ORDER BY rank DESC LIMIT 50`
- `LIST followers(user_id)`, `LIST following(user_id)`
- `INSERT tweet`, `FOLLOW(a, b)`, `UNFOLLOW(a, b)`

Source of truth: tweets and follow edges in durable storage. A wide-column store fits tweets (append plus range scan inside a partition). A key-value store fits edges.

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

Tweet IDs are Snowflakes: sortable and generated without coordination. Each edge is in two tables because each direction needs its own partition key. The home timeline lives mostly in a cache (a Redis sorted set of `tweet_id` by score), with a durable store for users whose timeline is not cached.

**Fan-out on write or on read.** For an author with a few hundred followers, write each new tweet into each follower's timeline when it is posted. Reads become one key lookup, and total write work is small because most accounts have few followers. For an author with 100 million followers, the same approach is 100 million timeline writes per tweet. For those authors, keep tweets only in the author timeline, and have the timeline builder merge recent tweets from followed high-follower accounts at read time.

![Fan-out on write and fan-out on read for a home timeline](assets/data-modeling-and-key-design/06-fanout-write-vs-read.svg)

The design is a hybrid with an explicit threshold, for example "authors with more than about 10,000 followers use read-time merge". The threshold is a tuned setting chosen from the write budget and the read latency budget, not a published constant.

Partitioning follows: tweets by `author_id`, timeline by `viewer_id`, edges by the leading direction key. All of one author's tweets sit in one partition, which is what "list tweets by author" needs.

Consistency: the home timeline tolerates a few seconds of lag. Follow and unfollow need read-your-writes for the actor, and a block or privacy change must apply on the next read.

Failure: the fan-out queue backs up during a spike, and timelines lag. Set an SLO, such as "posts visible to followers within 60 s at p99", and alert on consumer lag against it.

"List followers of a celebrity" is a range scan on the `followers` table, partitioned by `followee_id`. Without that second table, it is a query over every edge in the system. For the full design, see [Read-Heavy Feeds](../10-problems/02-read-heavy-feeds.md).

#### Channel messages

Channels with members. Append messages, page backwards, edit, delete, reactions, threads, and search.

Access patterns:

- `INSERT message into channel`
- `LIST messages WHERE channel_id = ? AND (ts, id) < cursor LIMIT 50` (scroll back)
- `LIST messages WHERE channel_id = ? AND ts > last_seen` (catch up on reconnect)
- `LIST channels WHERE workspace_id = ? AND member_id = ?`
- `EDIT message`, `DELETE message`
- `SEARCH messages WHERE workspace_id = ? AND text MATCHES q`

Source of truth: a wide-column store for messages. A search index is a projection, updated from change events.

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

The partition key `(workspace_id, channel_id)` puts each channel in one partition, so paging a channel is a single-partition read. On a hash-partitioned store, a workspace's channels are spread over the cluster, not stored together; `workspace_id` in the key scopes every access to one workspace and keeps IDs unique per workspace. On a range-partitioned store, the same key prefix would also keep a workspace contiguous.

The sort key `(ts DESC, message_id)` includes the tie-breaker. In a busy channel, two messages share a timestamp, and without `message_id` the cursor cannot give a stable order.

Hot key: `#general` in a 50,000-person workspace. Mitigations:

- Cache the last 100 messages per channel (`channel:last100:v1:{channel_id}`), updated on each send, so switching to a channel is one cache read.
- Rate-limit sends per channel to bound write and delivery fan-out.
- For very large channels, add a time bucket: `partition = (workspace_id, channel_id, day_bucket)`, which bounds partition size.

Consistency: read-your-writes for the sender (acknowledge only after the durable write), eventual within about 1 s for others. Search lags by seconds; the UI should not promise otherwise.

Failure: edits and deletes reaching search out of order. If an older "edit" event is applied after the "delete" event, the search document reappears. Keep a tombstone (`deleted_at`) in the source, emit a `deleted` event, and make search updates idempotent and version-checked: write each document with the source row's version as an external version, so the search index rejects any update older than the one it has. For delivery to online clients, see [Realtime Messaging](../10-problems/03-realtime-messaging.md).

#### Video metadata and blobs

Users upload videos of several gigabytes, the system transcodes them into several resolutions, and viewers stream them worldwide. Metadata includes title, description, owner, tags, view count, and like count.

Access patterns:

- `GET video metadata BY video_id`
- `LIST videos BY channel_id ORDER BY published_at DESC`
- `INCR view_count(video_id)`: very hot
- `STREAM video bytes`: CDN, not database
- `SEARCH videos BY text, tags, filters`

Source of truth is split by access shape:

- Metadata in a relational or document store.
- Bytes in an object store.
- View counts in a sharded counter, periodically copied into the metadata row.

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

The object path `s3://vids/{video_id}/{rendition}.mp4` embeds the database key, so a metadata row locates its bytes. Partition `videos` by `video_id`.

Caching: metadata in a normal cache. Video bytes reach viewers from the CDN, not from the origin.

Hot key: a viral video receiving, say, 1 million view events per second. `UPDATE videos SET views = views + 1 WHERE id = ?` serializes on one row. With 64 counter shards, each shard takes about 15,600 increments per second, which is still high for one row. In practice, buffer increments (in memory per server, or in a stream aggregated per second) and add batched totals to the shards. An aggregator sums the shards every few seconds for display.

Consistency: strong for the owner's edits to metadata. Approximate for views: "1.2M views", a few seconds behind, is the contract, and the product states it.

Failure: the view-count aggregator falls behind and the visible count stops moving. Alert on aggregator lag. Showing a rounded value ("1.2M") hides small delays.

Keep the binary out of the database. Video bytes in database rows make backups, replication, and restores slow and expensive, and give up the parallel transfer that object stores provide. Keep the original upload (the master) permanently: transcoding again from the master is cheaper than asking creators to upload again. For the full design, see [Video Streaming](../10-problems/05-video-streaming.md) and [Object Storage](../10-problems/08-object-storage.md).

#### Payments with idempotency and a ledger

The system charges a card. Clients on bad networks retry the same request. A double charge is unacceptable. Every cent must reconcile.

Access patterns:

- `POST /charge` with `Idempotency-Key: K`: if `K` was seen, return the stored result; otherwise process.
- `GET payment BY payment_id`
- `LIST payments BY customer_id ORDER BY ts DESC`
- `GET balance BY account_id`: derived.

The source of truth has two parts:

- `payments`, relational and transactional: the answer to "what happened to this request?".
- `ledger_entries`, append-only: the accounting record from which balances are derived.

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

`UNIQUE (customer_id, idem_key)` enforces idempotency. If application code checks "have I seen this key?" and then inserts, two concurrent retries can both pass the check and both insert. The constraint makes the database reject the second insert.

Store a hash of the request parameters with the key. If a retry arrives with the same key and different parameters, return an error instead of the stored result. Stripe's API behaves this way, and it also prunes keys after they are at least 24 hours old, so a key reused after that is a new request. Choose and document your own retention window.

Partition both `payments` and the ledger by `customer_id` (or `account_id`), so one customer's history is one partition.

Caching: do not cache money for decisions. A displayed balance can be cached with explicit "as of" meaning: "this balance includes entries up to `entry_id = X`". Show pending transactions separately, because they are not in the balance yet.

Hot key: a marketplace platform account with millions of transactions per day. Give the largest accounts dedicated capacity, and partition the ledger as `(account_id, year_month)` so one account's history is bounded per partition.

Consistency: strong throughout. The idempotency check and the payment insert are one transaction. Ledger entries are durable before the response returns.

Failure: the service crashes after the card processor charged the card but before the result was saved. Write ahead:

1. In one transaction, insert the `pending` row (this claims the idempotency key).
2. Call the processor only if that insert succeeded, and pass a processor-side idempotency key derived from `payment_id`.
3. On a retry, find the row by `idem_key`. If it is still `pending`, ask the processor for the outcome of that `payment_id` (or repeat the call with the same processor-side key, which the processor deduplicates), then write the final state.

The processor-side key is what makes a repeated call safe. Without it, never call the processor a second time for the same payment.

The ledger is the source of truth; the balance is a projection. Reconciliation runs hourly to compare the stored balance with the sum of ledger entries. The balance is never written directly: every change is a new ledger entry. If code can write the balance, there are two sources of truth. For the full mechanism, see [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md).

#### Seat reservation

A venue has fixed seats. Users view a seat map, hold a seat for 5 minutes, then pay. At sale start, 100,000 users compete for 10,000 seats. Each seat goes to exactly one buyer.

Access patterns:

- `GET seat_map BY event_id`
- `RESERVE(event_id, seat_id, user_id, TTL = 5 min)`: must be atomic
- `RELEASE(event_id, seat_id, user_id)`
- `PURCHASE(event_id, seat_id, user_id)`: converts the hold to a sale
- `LIST holds BY user_id`

Source of truth: a store with atomic conditional writes on the seat record, such as a relational database or a strongly consistent key-value store (Spanner, DynamoDB conditional writes or transactions). The property matters more than the product.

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

`(event_id, seat_id)` with `event_id` as the partition key puts all seats of one event together. For very large events, partition by `(event_id, section)`, so load spreads while operations inside one section stay together.

Caching: cache the seat map's structure (sections, layout), which does not change. Read live seat state from the source of truth. A cached "available" for a seat that sold five seconds ago sends users into failed checkouts.

Hot key: the event itself at sale start. The limit is contention on the same rows, not raw throughput. Mitigations:

- A waiting room in front: admit users in batches, limiting concurrent attempts.
- A rate limit per event.
- A conditional write per seat. The hold must succeed if the seat is available or its hold has expired, because the sweeper may not have run yet:

```sql
UPDATE seats
SET state = 'held', held_by = $user, held_until = now() + interval '5 minutes'
WHERE event_id = $event AND seat_id = $seat
  AND (state = 'available' OR (state = 'held' AND held_until < now()));
-- 1 row: the hold is yours.  0 rows: offer another seat.
```

Consistency: linearizable per seat. Analytics can be eventual.

Failure: a client crashes during a hold. The hold remains until it expires. Two things together handle it: a sweeper releases expired holds, and both the seat-map read and the conditional write above treat an expired hold as available. Without the read-time and write-time checks, a stalled sweeper blocks seats; without the sweeper, `state` stays wrong in reports.

Do not make Redis the source of truth for seats, even though it is fast. Redis can be the waiting-room queue or a throttle. The seat state belongs in a durable, replicated, transactional store. For the full design, see [Scarce-Resource Reservation](../10-problems/07-scarce-resource-reservation.md).

#### Product search

100 million products. Search by keyword plus filters (category, price range, brand, rating) plus sort, with p99 under 200 ms.

Access patterns:

- `SEARCH(query_text, filters{}, sort, page) -> products[]`
- `GET product BY product_id`: after a click
- `LIST products BY seller_id`: seller dashboard

The source of truth and the search shape live in different stores. Products live in a relational or document store. A search engine holds a projection.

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

`product_id` links the two: the search document's `_id` is the database primary key. Updates go one way: write the database, emit `product_updated`, and a consumer updates the search document using `version` so an older update cannot overwrite a newer one.

Partitioning: the search engine routes documents to shards by hashing `_id`. Choose the number of primary shards from index size. Elastic's guidance is shards of roughly 10 to 50 GB and at most about 200 million documents each.

Caching: cache results of popular queries briefly (`q:v1:{hash(query + filters)}` with a short TTL); a small set of queries is usually a large share of traffic. Cache product pages separately (`product:v1:{id}`).

Hot key: a trending product on launch day. Cache it, and consider keeping a short "popular products" list in application memory.

Consistency: search is eventual (seconds of lag). The product page reads the source of truth.

Failures: indexing lag means new products are not searchable for a while; alert when lag exceeds, for example, 60 s. If indexing stops entirely, fall back to category listing pages from the database until the projection is repaired.

Never treat the search index as the source of truth. It must be rebuildable, because mapping changes, shard count changes, and engine upgrades all require a reindex. The rebuild plan is part of the design: build a new index alongside the old one, validate it, switch the alias atomically, then delete the old index. For the search data structures, see [Inverted Index](../09-specialized-structures/03-inverted-index.md) and [Search Autocomplete](../10-problems/06-search-autocomplete.md).

#### Rate limiter counters

"At most 100 requests per minute per API key." Hundreds of thousands of keys. Decisions in under a millisecond. Small inaccuracy is acceptable.

Access pattern:

- `CHECK_AND_INC(api_key, ts) -> allowed | denied`

Source of truth: Redis. This is the deliberate case where a cache holds the only copy, because the data lives for a minute and the product accepts losing it if Redis fails.

```text
rate_limit:{api_key}:{minute_bucket}    INT   (TTL = 2 minutes)
```

or, for a token bucket:

```text
rate_limit:{api_key}    HASH {tokens, last_refill_ts}
```

The key is `api_key`, plus a time bucket for window algorithms. The algorithm decides the key:

- **Fixed window.** One counter per key per minute. Simple. A client can send 100 requests at 00:59.9 and 100 more at 01:00.1: 200 requests in 0.2 s, twice the limit, with no violation of either window.
- **Sliding window.** Weights the previous window's count, or keeps timestamps. Smooths the boundary at the cost of more state or computation.
- **Token bucket.** Allows a burst up to bucket size, then a steady refill rate. A common default for API limits.

Partition by hash of `api_key`; Redis Cluster places each key in one of 16,384 hash slots. Keep each counter in one key so the TTL expires the whole record together, and update it atomically (`INCR` with `EXPIRE`, or a Lua script for a token bucket).

Hot key: an abusive key sending millions of requests per minute. Mitigations:

- A local counter in each server that syncs to Redis every N requests or every few milliseconds. The limit becomes approximate.
- Deny at the edge once a key is known to be over its limit, with no Redis call.
- Spread the worst keys over several Redis keys or shards, and sum on check.

Consistency: approximate, and documented. State the error: "fixed one-minute windows, so a client can briefly reach twice the limit across a window boundary".

Failure: Redis is unavailable. Two choices, decided by the product:

- **Fail open.** Allow traffic and alert. Fits read endpoints, where blocking real users is worse than some abuse.
- **Fail closed.** Deny traffic. Fits sensitive endpoints (login, payments, expensive writes), where unlimited traffic is worse than errors.

For the full design, see [Distributed Rate Limiter](../10-problems/01-distributed-rate-limiter.md).

These eight cover the common access shapes: point reads at scale (URL shortener), a hybrid feed (timeline), append and range scan (channel messages), metadata plus blobs (video), strongly consistent money (payments), strongly consistent contention (seats), a search projection (product search), and short-lived counters in a cache (rate limiter).

## 5. Logical vs Physical

The data model is logical: entities, keys, and relationships. Each store turns it into physical placement differently.

| Logical concept | Postgres | MySQL InnoDB | DynamoDB | Cassandra | Redis Cluster | Bigtable / HBase |
|---|---|---|---|---|---|---|
| Primary key | Unique B-tree index; rows live in a separate heap | Clustered index: rows are stored in primary-key order | Partition key hashed to a partition; sort key orders items inside it | Partition key hashed to a token; clustering columns order rows inside the partition | Key string; CRC16 of the key (or its `{hash tag}`) mod 16,384 picks the slot | Row key; rows sorted by key and split into tablets/regions by range |
| Secondary index | Separate B-tree pointing to heap tuples | B-tree whose leaves hold the primary key | GSI: second table, own partitions, asynchronous; LSI: same partition | Second table (usual), or a node-local index | Extra keys or sorted sets you maintain | Second table or projection |
| Partition | None on one node; declarative partitioning or a sharding layer for many | Same | Managed by the service; split by size and by load | Token ranges on a hash ring, replicated | 16,384 slots spread over primaries | Key ranges split by size and load |

Distinctions that matter:

- One logical edge, two physical rows. A follow is one fact; `following` and `followers` are two physical rows that must agree.
- One logical tenant, many physical partitions. With `partition = (tenant_id, doc_id)` in a hash store, a tenant has no single physical location.
- Logical ordering versus physical ordering. `ORDER BY ts DESC` in SQL is a query request. A sort key in a wide-column store is the order on disk. A query that needs a different order needs a different table or index.
- Source of truth versus projection. Postgres rows and Kafka topics (within retention) are sources of truth. A GSI, a search document, and a cache entry are projections: losing them costs time to rebuild, not data.
- Primary key versus physical row location. In InnoDB, a secondary index lookup reads the secondary B-tree, then the clustered index by primary key. In Postgres, it reads the index, then the heap page. Wide primary keys make every InnoDB secondary index larger, because each secondary entry stores the primary key. See [Database Storage Engines](../04-storage/02-database-storage-engines.md).

## 6. Variants and Settings

### ID schemes

| Scheme | Choose when | Avoid when |
|---|---|---|
| Auto-increment | One database, internal IDs only | IDs are public, or the system will shard |
| UUIDv4 | IDs from many sources; order not needed | Large B-tree tables with heavy inserts |
| UUIDv7 / ULID | Default for new distributed tables | The creation time must stay private |
| Snowflake | Need 64-bit IDs (BIGINT columns, compact indexes) | You cannot assign unique worker IDs reliably |
| Random public token | Short public IDs, share links | Internal joins (use an internal ID) |

### Choosing a store

**SQL or NoSQL?**

```text
Multi-row transactions or complex constraints required?
├── Yes -> SQL.
└── No  -> Do queries fit one entity by key, with a predictable shape?
          ├── Yes -> Key-value, wide-column, or document.
          └── No  -> Are queries ad-hoc or analytical?
                    ├── Yes -> SQL or a warehouse.
                    └── No  -> Likely both: SQL as the source, NoSQL as a projection.
```

**Key-value or wide-column?**

```text
Range scans inside a partition (timeline, messages, time series)?
├── Yes -> Wide-column (or a key-value store with sort keys, such as DynamoDB).
└── No  -> Only point lookups?
          ├── Yes -> Key-value.
          └── No  -> Wide-column.
```

**Cache or materialized view?**

```text
Result computed from many sources or a heavy join?
├── Yes -> Materialized view (durable, rebuilt from the source).
└── No  -> Hot point read with tolerable staleness?
          ├── Yes -> Cache.
          └── No  -> Read the database; neither is needed yet.
```

**Search engine or database index?**

```text
Relevance ranking, fuzzy matching, analyzers, or facets over large results?
├── Yes -> Search engine, as a projection.
└── No  -> Database index (Postgres GIN full-text covers simple keyword search).
```

**Event log or mutable table?**

```text
Need history, replay, audit, or several downstream projections?
├── Yes -> Event log as the source of truth; tables are projections.
└── No  -> Is the entity a stream of facts (orders, payments, audit records)?
          ├── Yes -> Event log plus projection.
          └── No  -> Mutable table.
```

**Object store or database column?**

```text
Object larger than about 256 KB to 1 MB, served over HTTP/CDN, or written once and read many times?
├── Yes -> Object store; the database holds the key.
└── No  -> A database column is fine.
```

**Normalize or denormalize?**

```text
Reads dominate and the join is on the hot path?
├── Yes -> Denormalize, with a stated staleness bound and a repair path.
└── No  -> Normalize.
```

### Tenancy isolation

See the table in step 14. The settings that matter: whether `tenant_id` is the whole partition key or a prefix, whether row-level security is on, and the size threshold at which a tenant moves to dedicated storage.

### Cache settings

| Setting | Effect |
|---|---|
| TTL | Upper bound on staleness when invalidation fails |
| TTL jitter window | Spreads expiry of keys set together |
| Soft TTL | When background refresh starts, before hard expiry |
| Negative-cache TTL | How long a "not found" is served; keep short |
| Key version | Bump to discard all entries of an old shape on deploy |

## 7. Failure Modes

| Failure | Cause | How to detect it |
|---|---|---|
| Hot partition | Low-cardinality or skewed partition key; celebrity user; today's date; `null` tenant | Per-partition request rate and throttling (DynamoDB `ThrottledRequests`, CloudWatch Contributor Insights for top keys); per-node CPU skew |
| Unbounded partition | No time bucket on time-ordered data; one huge tenant or channel | Partition size metrics; Cassandra partition-size warnings (`partition_size_warn_threshold`); DynamoDB `ItemCollectionSizeLimitExceededException` on tables with LSIs |
| Scatter-gather on a hot path | Query does not include the partition key | Fan-out count per request; p99 latency rising with partition count |
| Stale read from a GSI or replica | Asynchronous index or replica | Read-after-write failures in tests; replica lag; index propagation lag |
| Base-table writes throttled by a GSI | GSI under-provisioned for write capacity | Throttled writes on the table while table capacity is unused |
| Denormalized copies drift | Consumer down or lagging; dual writes from request code | Reconciliation mismatch count; consumer lag |
| Cache stampede | Hot key expires; many keys share a TTL | Cache miss rate and database QPS spiking together |
| Stale cache after a write | Delete-then-set race; failed invalidation | Sampled comparison of cache and source values |
| Cross-tenant data exposure | Query without the tenant filter; cache key without the tenant | Audit logs; tests that run every endpoint as two tenants; row-level security policy violations |
| Duplicate side effect on retry | Idempotency check in code instead of a unique constraint | Duplicate charges or orders in reconciliation; unique-violation rate |
| Pagination skips or repeats rows | Sort key without a tie-breaker; `OFFSET` with concurrent inserts | Client reports; tests with equal timestamps |
| Deep pages slow | `OFFSET` pagination | Latency by page depth |
| Migration stops all traffic | `ALTER TABLE` waits for a lock and blocks queries behind it | Lock-wait metrics; `pg_stat_activity` showing queries waiting on the migration |
| Invalid index left behind | Failed `CREATE INDEX CONCURRENTLY` | `\d` shows `INVALID`; `pg_index.indisvalid = false` |
| Deleted data still visible | Delete event not consumed by a projection | Orphan count: documents in the projection with no source row |
| Hot single item exceeds partition limit | One key above 1,000 WCU (DynamoDB) | Throttling on one key while table capacity is unused |

## 8. What This Does Not Solve

- A good key does not remove the need for capacity. A well-spread key still needs enough partitions, nodes, and IOPS for total load.
- A partition key cannot serve two independent orderings. A second access dimension needs a second index or table, with its write cost and staleness.
- Composite keys do not authorize. A tenant in the key prevents some bugs; it does not decide whether a principal may read a row.
- IDs with random bits are not secrets. Possession of an ID must never grant access.
- Denormalization does not remove the source of truth. It adds copies that need repair.
- A cache does not make the database optional. When the cache is cold or down, the database receives the full load, unless the service sheds load by design.
- Choosing consistency per pattern does not provide it. Each strong pattern still needs a mechanism: a constraint, a conditional write, or a transaction.
- Online schema change does not make a change compatible. Old and new application versions must both work at every step; the process only makes that possible.
- What fails open and what fails closed:
  - Fail open: rate-limit checks on read endpoints, view counters, search (fall back to listings), caches (fall back to the database if capacity allows).
  - Fail closed: idempotency checks for payments, seat holds, permission checks, rate limits on login and payment endpoints, tenant scoping.

## 9. Numbers

```text
Scatter-gather tail
  P(all N partitions under their p99) = 0.99^N
  N = 16  -> 0.85     N = 64 -> 0.53     N = 256 -> 0.08

Index write amplification (5 secondary indexes)
  insert:                     1 row + 5 index entries = 6 writes
  update changing all indexed columns: up to 1 + 2 x 5 = 11 entry changes
  DynamoDB GSI key change:    2 index writes (delete + put)

Fan-out on write
  author with 500 followers:        500 timeline writes per post
  author with 100,000,000:   100,000,000 timeline writes per post
  example per-post write budget: 1 post + ~500 timelines + 1 search doc + 1 log entry = ~503 writes

Sharded counter
  1,000,000 increments/s / 64 shards = 15,625 per shard per second

TTL jitter
  10,000 keys over a 300 s window = ~33 expiries per second

Public ID length (base62)
  62^7  = 3.5 x 10^12    (7 characters)
  62^11 = 5.2 x 10^19    (a 64-bit Snowflake fits in 11 characters)

Fixed-window rate limit
  limit 100/min -> up to 200 requests within 0.2 s across a boundary
```

Constants worth remembering (check current documentation before relying on them):

| Constant | Value | Source |
|---|---|---|
| DynamoDB per-partition throughput | 3,000 RCU and 1,000 WCU per second | AWS DynamoDB developer guide |
| DynamoDB item size | 400 KB, including attribute names | AWS DynamoDB service quotas |
| DynamoDB LSI item collection | 10 GB per partition key value | AWS DynamoDB developer guide |
| DynamoDB indexes per table | 20 GSIs (default quota), 5 LSIs | AWS DynamoDB developer guide |
| Elasticsearch shard size | about 10 to 50 GB, at most about 200M documents | Elastic "Size your shards" |
| Redis HyperLogLog | up to 12 KB, 0.81% standard error | Redis documentation |
| Redis Cluster slots | 16,384 | Redis Cluster specification |
| UUIDv7 layout | 48-bit ms timestamp, 4-bit version, 74 random/counter bits, 2-bit variant | RFC 9562 |
| Blob placement | under 256 KB: database; over 1 MB: file/object store (SQL Server/NTFS study) | Sears, van Ingen, Gray, MSR-TR-2006-45 |

## 10. Interview Use

**When to introduce it.** Immediately after requirements and estimates, before drawing services. Write the access patterns in the "Given X, return Y..." form, then propose keys.

**Spoken frame.**

> "The main read is X, given Y, ordered by Z, p99 under L. So the partition key is A and the sort key is B, with C as the tie-breaker. The source of truth is D; E is a projection for pattern P, rebuilt from D. The first hot key is F; I mitigate it with G. H must be strongly consistent, enforced by a unique constraint on I. Everything else can be eventual."

**Questions interviewers ask, with the short answer.**

- What is the first hot key? Usually a celebrity, a flagship product, a large channel, today's time bucket, or `tenant_id = null`. Name it before you are asked.
- Which query becomes cross-partition at scale? Name one, state the scatter-gather cost, and decide whether to accept it or add a second table.
- What does each index cost per write? One extra write per index per insert; up to two per index when an indexed column changes.
- What happens if a cache holds stale permission data? Do not cache authorization decisions for privileged actions, or invalidate on revoke; recheck at the source for sensitive operations.
- How do you change this schema online? Add, dual-write, backfill, switch reads, validate, drop. Dual-write starts before the backfill.
- After denormalization, what is the source of truth? One place, usually the normalized table or the event log. Copies are written only by consumers of its changes.
- How do you repair a projection? Replay the event log from a checkpoint, or rebuild from a snapshot of the source. Projection updates must be idempotent.
- What repairs stale denormalized fields? A periodic reconciliation job: scan the source, compare with the copy, fix mismatches, and report the mismatch count. Or rebuild the copy from the event log.
- What must be strongly consistent, exactly? Name the invariant: "no two payments share an `idem_key`", "balance never below zero", "a seat has at most one buyer".
- What if the event consumer is down for 30 minutes? Lag grows; projections are stale but recover when the consumer catches up, as long as lag stays within log retention. The SLO defines acceptable lag.
- What if you add a region tomorrow? Region must be in the routing key. Otherwise it is a re-partition.
- What if one tenant sends 100 times its normal traffic? Per-tenant quotas, tenant-aware partition keys, and dedicated capacity for the largest tenants.
- What is the cardinality of your partition key? Millions or more. Under about a thousand values, redesign.
- What is your write amplification? Count it: "each post writes 1 row, about 500 timelines, 1 search document, and 1 log entry".
- What happens if Redis is wiped? Cold start: the database takes the full read load. Plan capacity, or warm the cache before taking traffic.
- How do you delete a user under GDPR? Hard delete in the source; crypto-shred or expire in the event log; cascade to search, caches, projections, and the warehouse; state backup retention.
- How does the design handle 10 times the traffic? Name what breaks first: usually the hot partition, then the cache, then the projection consumers.
- What if the event log is unavailable? Writes to the source can succeed, but projections stop updating. With an outbox, events wait in the database and nothing is lost; say whether writes block or continue.
- Why not a transaction across services? Cross-service transactions couple availability and are operationally expensive. Use a saga with idempotent steps and compensating actions, and name the steps. See [Distributed Transactions](../06-consistency/03-distributed-transactions.md).
- What consistency do users experience? Read-your-writes for their own actions, eventual for others' actions, strong only for invariants such as money and inventory.

Each question asks whether you understand the design you drew. Answer with the invariant, the mechanism, and the failure mode.

**Practice sketches.** Each is a key design in compressed form. Say each one as: "PK is X, sort key is Y, partition by Z, index on W for pattern P, hot key is V, consistency is C."

1. **Pastebin.** `pastes(paste_id PK, content_s3_key, created_at, expires_at, owner_id NULL)`. Views in `paste_views(paste_id, shard_id, count)`. `paste_id` = random base62. Partition by hash. Database TTL on `expires_at`.
2. **Nearby restaurants.** `restaurants(restaurant_id PK, name, geohash, lat, lng, ...)` with an index on `geohash` (or an S2 or H3 cell). Query the cell prefix and its neighbors. See [Geospatial Indexing](../09-specialized-structures/02-geospatial-indexing.md).
3. **Direct messages.** `messages(partition = conversation_id, sort = (ts, message_id))` with `conversation_id = sorted_concat(user_a, user_b)`. `user_conversations(partition = user_id, sort = last_ts DESC)` for the inbox.
4. **RSS reader.** `subscriptions(user_id, feed_id)`. `feed_items(partition = feed_id, sort = published_at DESC)`. `read_state(user_id, item_id, read_at)`. Merge at read time, because each user follows few feeds.
5. **Shopping cart.** `carts(partition = user_id, sort = item_id, qty, added_at)` with TTL. Conditional updates on a `version` column for quantity.
6. **Hotel booking.** `room_inventory(hotel_id, date, room_type, count)` with a transactional conditional decrement per night. `reservations(reservation_id PK, hotel_id, room_type, check_in, check_out, user_id)`.
7. **IoT metrics.** `metrics(partition = (sensor_id, day_bucket), sort = ts, value)`. Roll up to `metrics_hourly` and `metrics_daily`. Raw data TTL 30 days.
8. **Notifications.** `notifications(notif_id PK, user_id, type, payload, status, scheduled_at)`. `notif_dedupe(user_id, dedupe_key)` unique. `user_notif_index(partition = user_id, sort = scheduled_at DESC)`. See [Notification System](../10-problems/10-notification-system.md).
9. **Comment threads.** `comments(partition = post_id, sort = comment_id)`. Materialized path for subtree reads, `parent_id` for one level at a time; choose by the dominant read.
10. **Stock ticker.** Latest quote in Redis `quote:{symbol}`. History in `ohlc(partition = (symbol, granularity), sort = ts)`. Strong for exchange writes; eventual for charts.
11. **MFA secrets.** `mfa(partition = user_id, sort = factor_type, secret_encrypted, status, created_at)`. Encrypted at rest with per-tenant keys. Audit record on every read and write.
12. **Crawler frontier.** `urls(url_hash PK, status, last_crawled_at, next_due_at)` with `url_hash = sha256(url)`. Index on `next_due_at`. Per-host rate limit in Redis.
13. **Multiplayer match.** Live state in Redis `match:{match_id}`. On completion, a summary row `matches(match_id PK, players[], outcome, started_at, ended_at)` in durable storage. Tick log to a stream for replays.
14. **Subscription billing.** `subscriptions(sub_id PK, customer_id, plan_id, status, current_period_end)`. `invoices(invoice_id PK, customer_id, period_start, period_end, amount, status)` with `UNIQUE (customer_id, period_start)`. Ledger for money entries.
15. **Feature flags.** `flags(PK = (tenant_id, flag_name), default, rules JSON)`. `flag_overrides(PK = (tenant_id, user_id, flag_name), value)`. Cache key includes a revision number so config changes invalidate cleanly.
16. **Shared photo albums.** `albums(album_id PK, owner_id, ...)`, `photos(partition = album_id, sort = photo_id, s3_key)`, `album_shares(album_id, principal_id, role)`. Bytes and thumbnails in object storage under separate keys. Authorize every access.
17. **Cron at scale.** `jobs(job_id PK, owner_id, schedule, payload, next_run_at)`. Due list: `job_runs_due(partition = minute_bucket, sort = job_id)`, so the dispatcher reads one bucket per minute. Salt the bucket if one minute holds too many jobs.
18. **Audit log.** Append-only `audit(partition = (tenant_id, day_bucket), sort = (ts, audit_id))`. Indexes on `actor_id` and `resource_id` for "who touched X?". Long retention; cold storage after 90 days.
19. **Search history.** `search_history(partition = user_id, sort = query_hash, last_searched_at)`. Upsert on each search; list by `last_searched_at DESC` through an index. A small Redis sorted set per user also works.
20. **Lock service.** `lock:{resource} -> {owner, lease_until, token}`. Acquire with set-if-not-exists, extend with heartbeats. Return an increasing fencing token with each grant, and have the protected resource reject writes with an older token. See [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md).

## 11. Quick Reference

```text
THE LOOP
  entities -> access patterns -> invariants -> R/W class -> source of truth
  -> primary key -> indexes -> partition key -> sort key -> hot keys
  -> denormalization -> cache -> consistency -> retention/migration

ACCESS PATTERN
  Given X, return Y, ordered by Z, with consistency C and latency L.
  + read QPS, write QPS, payload size

KEYS
  Internal:  UUIDv7 / ULID / Snowflake (sortable, no coordination)
  Public:    short opaque ID, mapped via unique index; never a secret
  Composite: (tenant_id, resource_id) in multi-tenant systems
  Partition: high cardinality, no skew, common read on one partition
  Sort:      always ends with a unique tie-breaker

STORE BY SHAPE
  Point read/write by key                -> key-value
  Append + range scan inside partition   -> wide-column
  Multi-row transactions / constraints   -> SQL
  Nested per-entity documents            -> document
  Full-text + facets + ranking           -> search engine (projection)
  Many-hop traversal                     -> graph
  Large objects                          -> object store (database holds key)
  Sub-ms, losable                        -> cache (not the source of truth)
  Replay, audit, propagation             -> event log

CACHE: ANSWER ALL SIX
  what / who writes / who invalidates / staleness bound / miss path / cache down

CONSISTENCY PER PATTERN
  Strong:      money, uniqueness, reservations, revokes
  RYW:         a user's own actions
  Eventual:    others' actions, search, feeds
  Approximate: counters, trending, leaderboards

HOT KEY MITIGATIONS
  salt the key, time bucket, hash vs range choice for tenant prefix,
  move work to write time, replicate hot read keys, CDN/edge cache,
  per-tenant quota, dedicated capacity

DENORMALIZATION
  one source of truth + one writer + staleness bound + repair path

EVERY HOT TABLE NEEDS
  partition key with cardinality and no skew
  sort key with tie-breaker
  one index per listed access pattern
  retention plan and delete cascade
  online migration plan

NAME OUT LOUD
  source of truth per fact
  primary key and why
  partition key and its cardinality
  first hot key and its mitigation
  cache key, TTL, invalidation
  one invariant and the mechanism enforcing it
  one failure mode and the degradation path
  one migration path
```

| Mechanism | Guarantees | Does not solve | Fails how |
|---|---|---|---|
| Unique constraint | No duplicate value | Ordering, cross-row invariants | Unique violations surface to callers |
| Conditional write / version column | No lost update on one row | Multi-row invariants | Conflict rate rises under contention |
| Composite key with tenant | Per-tenant uniqueness and scans | Authorization; queries without the key | Raw queries still cross tenants |
| Row-level security | Database filters every app-role query | Wrong tenant set in the session; superuser access | Policy mistakes return too much or nothing |
| GSI (DynamoDB) | Query by another key | Read-your-writes | Lag; base-table throttling |
| Cache | Fast reads | Freshness, durability | Stampede, stale values, cold start |
| Sharded counter | Spreads write load | Exact real-time reads | Aggregator lag |
| Expand and contract migration | No downtime | Incompatible application versions | Missed rows if backfill precedes dual-write |

## 12. Related Notes

- [Normalization and Denormalization](02-normalization-and-denormalization.md): normal forms and when copies are safe.
- [Index Design](03-index-design.md): which index serves a query, column order, and query planning.
- [SQL Queries](04-sql-queries.md) and [REST API Design](05-rest-api-design.md): the queries and endpoints built on these keys, including cursor pagination in APIs.
- [Storage Families](../04-storage/01-storage-families.md) and [Database Storage Engines](../04-storage/02-database-storage-engines.md): how each store lays out keys on disk.
- [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md): hash and range partitioning, routing, rebalancing, local and global indexes.
- [Replication](../05-scaling-data/01-replication.md) and [Multi-Region and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md).
- [Transaction Isolation and MVCC](../06-consistency/01-transaction-isolation-and-mvcc.md), [Concurrency Control](../06-consistency/02-concurrency-control.md), [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md).
- [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md).
- [Messaging and Streams](../08-async/01-messaging-and-streams.md) and [Derived Data: Failure Modes and Repair](../08-async/03-derived-data-failure-modes.md).
- [Inverted Index](../09-specialized-structures/03-inverted-index.md) and [Geospatial Indexing](../09-specialized-structures/02-geospatial-indexing.md).

### Sources

- Martin Kleppmann, *Designing Data-Intensive Applications*, 1st edition (O'Reilly, 2017): chapter 2 (data models), chapter 3 (storage and indexes), chapter 6 (partitioning, hot spots, secondary indexes by document and by term).
- RFC 9562, *Universally Unique IDentifiers (UUIDs)*, 2024: UUIDv7 layout, index locality, section 8 security considerations. https://www.rfc-editor.org/rfc/rfc9562
- PostgreSQL documentation: `ALTER TABLE` notes (fast `ADD COLUMN`, rewrites, locks), `CREATE INDEX CONCURRENTLY`, `LIMIT` and `OFFSET`, row security policies, text search with GIN. https://www.postgresql.org/docs/current/
- Amazon DynamoDB developer guide: global secondary indexes (asynchronous propagation, write throttling, key-change cost), local secondary indexes (10 GB item collections, strongly consistent reads), partition key design and adaptive capacity (3,000 RCU / 1,000 WCU per partition), service quotas (400 KB items). https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/
- Apache Cassandra documentation: CQL `SELECT` and `ALLOW FILTERING`. https://cassandra.apache.org/doc/latest/
- Redis documentation: HyperLogLog and Count-Min Sketch. https://redis.io/docs/latest/develop/data-types/probabilistic/
- Elastic, "Size your shards". https://www.elastic.co/docs/deploy-manage/production-guidance/optimize-performance/size-shards
- Stripe API reference, "Idempotent requests". https://docs.stripe.com/api/idempotent_requests
- Russell Sears, Catharine van Ingen, Jim Gray, "To BLOB or Not To BLOB: Large Object Storage in a Database or a Filesystem?", Microsoft Research MSR-TR-2006-45, 2006. https://arxiv.org/abs/cs/0701168
- Ruoming Pang et al., "Zanzibar: Google's Consistent, Global Authorization System", USENIX ATC 2019.
