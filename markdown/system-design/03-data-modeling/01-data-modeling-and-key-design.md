# Data Modeling and Key Design

A walkthrough of the discipline that sits underneath every distributed system, built one beat at a time. Each beat does one thing — sets up a problem, introduces one concept, or anchors an idea with a concrete example — and then stops, ready for the next move.

## The Failure That Wears A Costume

Most system-design failures I have watched at staff-level interviews are not what they look like.

They look like scaling failures. The candidate sketches a service, the interviewer pushes on load, and within a minute someone has said *"we'll shard it"* or *"we'll put a cache in front."* The diagram grows. The arrows multiply. By the end there is a queue, a cache, a read replica, a search index, and a quiet sense that nothing has actually been answered.

What was missing was never throughput. It was two sentences the candidate could not yet write down:

> *What is the key?*
> *What is the query?*

Until those two sentences exist — concretely, for the specific product in front of you — every infrastructure decision is guesswork. Sharding *what* by *which key*? Caching *what shape*, addressed *how*? You cannot answer those questions by naming a database. You answer them by modeling the data.

That is what this article is about: earning the right to reach for Cassandra, or Redis, or Elasticsearch, by first doing the unglamorous work that every one of those choices silently assumes you have already done.

The discipline has a shape, and the shape only runs in one direction:

> Product requirements → access patterns → entities and invariants → source of truth → keys → indexes, denormalization, caches → consistency and lifecycle → services and scaling.

The arrows do not flow backwards. The moment you start from *"I'll use DynamoDB and Redis,"* you have committed to answers for steps you skipped. Sometimes the answers are the right ones. Usually they are not, and the system pays for it later — at a scale where the fix is no longer a one-week migration.

So we are going to walk that pipeline from the top. The next move is to make the first arrow real: how do you turn an English product requirement into the kind of sentence the data layer can actually be designed against?

## What An Access Pattern Actually Looks Like

A product requirement is written for humans. It sounds like:

> *Show a user the last 50 messages in a channel, so they can pick up the conversation where they left off.*

That sentence is doing useful work — for designers, for product reviews, for a roadmap. It is doing almost no work for a data layer. The data layer cannot consume *"so they can pick up the conversation."* It needs the same idea rewritten in a more demanding form:

> **Given X, return Y, ordered by Z, with consistency C and latency L.**

That is the shape of an **access pattern**. Every word in it earns its place:

- **Given X** — what input the caller has in hand at query time. A `user_id`. A `channel_id`. A cursor. If you cannot name X, you cannot pick a key, because the key is *the thing the caller arrives with*.
- **Return Y** — what fields actually need to come back. Not "the message row" — the *fields*. Sometimes Y is small enough to live in a cache; sometimes it pulls a blob from object storage. The shape of Y silently decides how many stores get touched.
- **Ordered by Z** — what ordering, if any, the result must respect. *"Most recent first"* is an ordering. *"Highest score first"* is an ordering. *"Any order"* is also an ordering, and it is the cheapest one to satisfy — say so explicitly when it is true.
- **Consistency C** — what the caller is allowed to see relative to recent writes. *"Read your own writes"* is a contract. *"Eventual within a few seconds"* is a contract. *"Whatever, this is a leaderboard"* is also a contract. Pick one per pattern, not one for the whole system.
- **Latency L** — the budget. *p99 under 50 ms* and *p99 under 2 seconds* are different systems with the same English description.

Apply the shape to the message-history requirement and the sentence rewrites itself:

> Given a `channel_id` and an optional cursor, return the last 50 messages ordered by timestamp descending, read-your-writes for the sender and eventual within ~1 s for everyone else, p99 under 50 ms.

That second sentence is the one the data layer can be designed against. The key shape *falls out of it* — partition by `channel_id`, sort by `ts` descending, paginate with a cursor — without anyone yet having said the word *"Cassandra."* Pick the database after the access pattern is on the page, not before.

This is also why *"list the user's messages"* and *"get a message by id"* are not the same access pattern, even though they touch the same table. Different X, different Y, different ordering, different latency budget — different design. Treating them as one access pattern is how people end up with a single overgrown query that serves nobody well.

![From English requirement to access pattern — the formula and a filled-in example](assets/data-modeling-and-key-design/02-access-pattern-formula.svg)

The reader now has the sentence shape. The next move is to see what falls out of it at scale: a translation table that turns a dozen common product requirements into their access-pattern form, and from there into the key shape the storage layer needs.

## A Catalog Of Common Translations

The shape *"Given X, return Y, ordered by Z..."* is general. The patterns you actually meet in real systems are not. A small catalog of common translations covers most of what a typical interview or design doc throws at you.

Read the table sideways: take a requirement, find the row, read the access pattern, read the implied key shape. Watch how the key shape *changes* with the wording — that is the whole point.

| Requirement (English) | Access pattern (engineer) | Implied key shape |
|---|---|---|
| Get a user's profile | `GET user by user_id` | PK = `user_id` |
| List a user's posts | `GET posts WHERE author_id = ? ORDER BY created_at DESC LIMIT N` | PK = `author_id`, SK = `created_at DESC` |
| Home feed | `GET top-N posts visible to viewer_id, ranked` | Precomputed `feed[viewer_id]` list |
| Send a channel message | `APPEND (channel_id, ts, msg)` | PK = `channel_id`, SK = `ts` |
| Paginate messages after cursor | `GET WHERE channel_id=? AND ts > cursor LIMIT N` | Same PK/SK; cursor = last `ts` |
| Reserve inventory | `DECREMENT stock[sku] IF stock ≥ qty` | Atomic CAS on `sku` |
| Get payment by idempotency key | `GET payment WHERE idem_key = ?` | Unique index on `idem_key` |
| Fetch video metadata | `GET video by video_id` | PK = `video_id`; bytes in object store |
| Search products by keyword | `SEARCH text + facets` | Inverted index (search engine) |
| Count views per video | `INCR counter[video_id]` (eventual) | Sharded counter |

Three things are worth noticing about that table.

First, two access patterns that share an entity often do not share a key. *"Get a user's posts"* needs `(author_id, created_at)` because the answer is ordered and bounded. *"Get a post by id"* needs `post_id`. Same data, two access shapes — and at scale, often two physical layouts.

Second, an access pattern can demand a different *store*, not just a different *key*. *"Search products by keyword"* cannot be served by your OLTP database no matter how cleverly you index it; the access shape itself requires an inverted index. The translation is telling you where the data has to live, not just how to label it.

Third, some entries — `INCR counter`, the atomic decrement, the precomputed feed — quietly imply machinery that does not exist for free. A sharded counter is not a column; a fan-out feed is a write pipeline. The English requirement said *"count views"*; the access pattern is telling you to plan for a small distributed system.

Three rules emerge that hold for every system you will ever design.

**No pattern, no index.** Every index — every secondary key, every materialized view, every cache — must point at a real, listed access pattern. Indexes added "to be safe" rot. They cost writes for as long as they exist and confuse readers about what the table is actually for. If you cannot name the query an index serves, delete the index.

**Quantify every pattern.** *"List a user's posts"* at 100 QPS is a B-tree index on a single replica. The same access pattern at 1 million QPS is a fan-out write pipeline, a per-viewer materialized timeline, and a cache in front. Same English, different system. Until each pattern carries a read QPS, a write QPS, a payload size, and a latency budget, you have not finished translating it.

**One pattern can demand one store.** Trying to satisfy "search by keyword with facets and ranking" inside your OLTP database is a recipe for a slow primary and a corrupted source of truth. Some access shapes require their own store, with its own consistency story and its own rebuild plan. Naming the second store early is much cheaper than retrofitting it.

With the sentence shape and these three rules in hand, the design loop has a starting position. The next move is to lay out the rest of the loop — what comes after access patterns, in what order, and why those arrows only flow one way.

## The Loop That Runs Every Time

Once access patterns are written down and quantified, the rest of the design follows a predictable order. The same order works for a URL shortener, a chat product, a payment processor, and a ticketing system. Once you have it in your hands, you stop guessing what to think about next.

```
1.  Entities             — what nouns exist? what's their lifecycle?
2.  Access patterns      — list every read and every write, with QPS class
3.  Invariants           — what MUST be true (uniqueness, balance ≥ 0, idempotency)
4.  Classify R/W         — read-heavy vs write-heavy vs mixed; latency budget
5.  Source of truth      — for each fact, which store owns it?
6.  Primary keys         — one row addressable how?
7.  Secondary indexes    — only for access patterns you actually have
8.  Partition keys       — what spreads writes AND localizes reads?
9.  Sort keys            — what natural ordering does the query need?
10. Hot keys             — which keys will get hammered? mitigate now
11. Denormalization      — duplicate read-path data deliberately
12. Cache strategy       — what's cached, who invalidates, what TTL
13. Consistency          — per access pattern, not global
14. Retention/migration  — TTL, archival, online schema change
```

![The fourteen-step loop — four phases that run the same way for every system](assets/data-modeling-and-key-design/01-pipeline-loop.svg)

Read the list once, then notice the structure: it walks from *what the product needs* (steps 1–4), to *who owns each fact* (step 5), to *how each fact is addressed* (steps 6–9), to *what survives contact with scale* (steps 10–14). Every step depends on the answers from the steps above it. Skip step 2 and your step-6 primary key is a guess. Skip step 5 and your step-11 denormalization will quietly create two sources of truth that disagree.

The order matters more than the items. The items are a checklist; the order is the actual design discipline.

A small tip that pays off in interviews and design reviews: **say out loud which step you are on.** When the discussion drifts — and it will — *"I'm on step 8, picking a partition key for `messages`"* relocates everyone in a sentence. It signals you are running a process, not improvising one, which is the loudest signal you can give that you have done this before.

The rest of the article walks the loop one step at a time. Steps 1 through 4 are mostly about reading the product carefully — work you have just learned to do. The interesting design starts at step 1's deeper companion: it is not enough to *list* entities. The shape of the relationships between them silently fixes the shape of the keys.

## The Shape Of The Relationship Is The Shape Of The Key

Entities do not live in isolation. A `user` writes `posts`. A `post` gathers `comments`. A `user` follows another `user`. The way an entity points at another entity is not decoration — it is the part of the data model that decides whether a query is fast or slow, cheap or expensive, single-partition or scatter-gather. Walk through the relationship shapes one at a time.

![Relationship shapes — each one dictates the key shape, the table count, and the access cost](assets/data-modeling-and-key-design/03-relationship-shapes.svg)

**One-to-one.** A `user` and a `user_profile`. Most of the time, this should just be one table. Splitting it earns its keep only when the two halves have genuinely different write frequencies, different access controls, or different lifecycles — for instance, a hot login table and a cold marketing-preferences table. If none of those apply, inline.

**One-to-many.** A `user` and their `posts`. Two implementations, and the choice is a *read pattern* decision:

- **Reference.** Each post carries `author_id`. Queries like *"list this user's posts, newest first"* run against a `(author_id, created_at)` index. Posts can also be queried independently — by post id, by hashtag, by anything — without involving `users` at all.
- **Embed.** The user row carries a small list — say, `user.recent_posts = [post1, post2, post3]`. Reads of the "user with their latest posts" hot path become a single key fetch. Updates get harder (every post insert touches the user row), and the list cannot grow without bound.

Reference is the safe default. Embed exists for the read patterns where you cannot afford a join.

**Many-to-many.** A `user` follows another `user`. You need a join entity:

```
follows(
  follower_id,    -- PK part 1
  followee_id,    -- PK part 2
  created_at
)
```

The trap here is subtle and costs people the interview: *one row, two questions*. *"Who do I follow?"* keys on `follower_id`. *"Who follows me?"* keys on `followee_id`. The same logical edge has to be addressable from both ends, which in a distributed store almost always means **two physical tables** (or one table with a secondary index that is itself a second physical layout). The relationship is symmetric in concept and asymmetric in access — and the access wins.

**Hierarchical.** Threads, org charts, file trees, comment chains. Three encodings, each with its own bias:

| Encoding | Read subtree | Move node | Insert leaf |
|---|---|---|---|
| Adjacency list (`parent_id`) | slow (N round trips) | cheap | cheap |
| Materialized path (`/root/a/b/c`) | fast (prefix scan) | expensive | cheap |
| Closure table (ancestor→descendant rows) | fast | expensive | expensive |

Pick the one that matches the dominant read. If users mostly load *"the whole thread under this post,"* paths or closure tables earn their cost. If users mostly traverse one level at a time, adjacency list is fine.

**Time-series.** Sensors, metrics, events. *Always* partition by entity plus a time bucket, sort by time within the partition. `PK = (sensor_id, hour_bucket), SK = ts`. The time bucket is not optional — without it, a busy sensor's partition grows without bound and eventually no longer fits on one node.

**Immutable events versus mutable state.** This is a per-entity decision, and it is one of the most consequential in the system:

- **Event log.** Append-only. `orders_events(order_id, seq, type, payload)`. Replayable, auditable, reconstructible from scratch.
- **Mutable state.** Snapshot of the current value. `orders(order_id, status, total, ...)`. Cheap point reads.

A very common production pattern is *both*: events are the source of truth, and the mutable table is a projection rebuilt from them. The event log answers *"what happened?"*; the mutable table answers *"what is true right now?"*.

**Large blobs.** Videos, images, attachments. The rule is short: **the database never sees the bytes.** Metadata lives in the OLTP store; bytes live in an object store. The DB key is part of the object key:

```
videos table:    video_id → row { ..., s3_key }
object store:    s3://bucket/videos/{video_id}/master.mp4
```

That repeated `video_id` is the bridge between the two stores, and it is the whole reason this pattern is so cheap.

**Counters and aggregates.** Counters look like ordinary columns and behave like landmines. A view count on a popular video updated thousands of times a second is a single hot row — a lock contention hot spot regardless of which database you chose. Three escapes:

- **Sharded counter.** `views(video_id, shard_id 0..N, count)`; sum on read. Trades a fast write path for a slightly more expensive read.
- **Approximate counter** (HyperLogLog, Count-Min Sketch). When ±2% is fine, the structure is orders of magnitude cheaper.
- **Stream plus tumbling window.** Write events into a stream; aggregate per-minute counts in a separate store. Lets you serve both real-time and historical views without one undermining the other.

**Permissions.** Authorization data and resource data are two different models, and they want to be kept apart. Authorization is most cleanly expressed as a triple — `(subject, relation, object)`, à la Google Zanzibar — owned by an authorization service. The resource model carries its own keys and its own access patterns and references the authorization service for "can this principal act on this resource?" Joining permissions directly into the resource model looks like a shortcut and turns into a nightmare the first time permission semantics change.

The relationship-shape view is what makes "design the data model" tractable: instead of staring at a blank canvas, ask of each pair of entities, *which of these shapes is this?* The answer rules out half the possible keys before you have written one down.

With shapes in mind, the next decision is the one the loop puts at step 5: for each fact in the system, *which store owns it?*

## Pick The Store From The Access Shape, Not The Logo

Real systems are not built on one database. A typical production system has three to five stores in it: an OLTP database that owns the truth, a search index that owns full-text queries, a cache that owns hot reads, an object store that owns blobs, and an event log that propagates change between them. Each one is there because some access shape demanded it.

![Storage families positioned by access shape and write pattern, with their source-of-truth status](assets/data-modeling-and-key-design/04-storage-shape-map.svg)

The trick to picking storage well is to stop memorizing products and start memorizing **shapes**. Every database is good at one or two access shapes and bad at others; the marketing is mostly noise. Internalize the table:

| Store | Best at | Bad at | Good source of truth? |
|---|---|---|---|
| **Relational (Postgres, MySQL)** | Multi-row transactions, constraints, complex joins | Full-text search, time-series at scale, blob storage | Yes |
| **Key-value (DynamoDB, Redis-as-DB)** | Single-key point reads/writes at scale | Ad-hoc queries, joins | Yes, if patterns are simple |
| **Wide-column (Cassandra, Bigtable, ScyllaDB)** | High-throughput append + range scan inside a partition | Random updates, cross-partition transactions | Yes, for append-heavy |
| **Document (Mongo, Firestore)** | Schema-flexible nested per-entity docs | Cross-document transactions, joins | Sometimes |
| **Search index (Elasticsearch, OpenSearch)** | Full-text, faceting, ranking | Source of truth, real-time consistency | **No — projection only** |
| **Graph (Neo4j, Neptune)** | Multi-hop traversal, "shortest path" | Aggregates, billions of edges | Sometimes; often a projection |
| **Object store (S3, GCS)** | Cheap durable storage for large blobs | Low-latency record reads, queries on content | Yes, for blobs |
| **Cache (Redis, Memcached)** | Sub-ms lookups, ephemeral state | Durability | **Almost never** |
| **Event log (Kafka, Kinesis)** | Ordered, durable, replayable streams | Random reads, ad-hoc queries | Yes, for events |

Two columns in that table are the load-bearing ones: *bad at* and *good source of truth*. Anyone can tell you what a database is good at — its docs do that on the homepage. The interesting part is what it gives up to be good at that thing, and whether the data living inside it is allowed to be the canonical answer or only a derived view.

A search index is the classic example. Elasticsearch is fantastic for *"find products matching `red running shoes` filtered by brand and price, ranked by relevance."* It is a disaster as a source of truth, because the index is built asynchronously, can be rebuilt from somewhere else, and changes its mapping over time as your queries evolve. If the only copy of your product catalog lives in Elasticsearch, the first reindex will keep you up at night. Treat it as a **projection** of the real catalog and you can rebuild it whenever you want.

The cache is the same idea in another costume. Redis as a hot read cache in front of the OLTP store is sensible; Redis as the only place the data lives is one accidental `FLUSHALL` away from a postmortem. Use a cache to *accelerate* truth, not to *be* truth.

Once you internalize the shape-to-store mapping, the storage decision becomes mechanical. For each access pattern: *what shape is this?* and *which store handles that shape cheapest?* If two patterns demand different shapes, they probably belong in different stores, and one of them is a projection of the other. That sentence — *"X is the source of truth; Y is a projection for pattern P"* — is the staff-level signal the rest of the design will lean on.

Source of truth in hand, the next step in the loop is the part of the design where most of the load-bearing decisions get quietly made: the keys themselves. Before we can talk about partition keys, sort keys, or secondary indexes, three pieces of vocabulary need to be pinned down — because they get conflated constantly, even by experienced engineers, and the confusion costs interviews.

## Three Words: Primary, Secondary, Composite

Three terms get fused in casual conversation: **primary key**, **secondary key**, **composite key**. They are not interchangeable. Define each one out loud before going further.

**Primary key.** The one identifier that names a row uniquely and forever. Every table or collection has exactly one. The database itself enforces it — not null, not duplicated. If you change a row's primary key, you have not edited a row; you have created a new one. *Example*: `user_id = 01HQ...` for the `users` table.

**Secondary key** (alternate key, secondary index). Any *additional* way to find a row that is not the primary key. It is a lookup path, not an identity. May or may not be unique. Built on top of the table; can be dropped and rebuilt without losing data. *Example*: an index on `users.email` so `WHERE email = ?` is fast. The primary key is still `user_id`; email is just another route to the same row.

**Composite key.** A key — primary *or* secondary — made of two or more columns combined, where the *combination* is unique, not the individual parts. *Example*: `PRIMARY KEY (tenant_id, resource_id)`. Many tenants share the same `resource_id`, but `(tenant, resource)` together is unique.

```
   PK ─── identity (one per row, enforced)
   │
   ├── single column:    PRIMARY KEY (id)
   └── composite:        PRIMARY KEY (tenant_id, id)        ← still ONE PK,
                                                              just multi-column

   SK ─── lookup path (any number, optional, droppable)
   │
   ├── single column:    INDEX (email)
   ├── composite:        INDEX (author_id, created_at)
   └── unique:           UNIQUE INDEX (email)               ← uniqueness without
                                                              being the PK
```

The confusing part is that every database uses these three ideas, but each calls them something slightly different. The vocabulary varies more than the concepts:

| Database | Primary key | Secondary key | Composite key |
|---|---|---|---|
| **Postgres / MySQL** | `PRIMARY KEY (id)` — one per table | `CREATE INDEX`, `CREATE UNIQUE INDEX` | `PRIMARY KEY (a, b)` or `INDEX (a, b)` |
| **DynamoDB** | Partition key alone, or partition + sort key together | **GSI** (own partitioning), **LSI** (same partition) | The PK *is* composite when you define both partition + sort |
| **Cassandra / ScyllaDB** | `PRIMARY KEY (partition_key, clustering_cols...)` | Limited; usually build a second table | `PRIMARY KEY ((a, b), c, d)` — `(a,b)` is composite partition |
| **MongoDB** | `_id` (`ObjectId` by default) | `createIndex({field: 1})` | Compound index: `createIndex({a: 1, b: -1})` |
| **Redis** | The key string itself (`user:123`) | None native; emulate with extra keys | Compose into the key: `user:{tenant}:{id}` |
| **Bigtable / HBase** | Row key (a single byte string) | None native; second table or CDC projection | Compose into the row key: `tenant#user#ts` |
| **Elasticsearch** | `_id` of the document | Every field indexed; no "key" concept | Multi-field queries; not really keys |
| **S3 / GCS** | Object key (the full path) | None — list by prefix only | Composed via path: `videos/{video_id}/{rendition}.mp4` |
| **Spanner / CockroachDB** | `PRIMARY KEY (...)` | `CREATE INDEX`, including interleaved | `PRIMARY KEY (a, b)`; interleaving uses leading prefix |

Three subtle traps in that table earn their own warning:

1. **DynamoDB's "primary key" is often composite.** When someone says *"the PK is `user_id`,"* they may mean only the partition key. The *full* primary key in DynamoDB is `(partition_key, sort_key)` when a sort key is defined. Two items with the same partition key but different sort keys are *different rows*.
2. **Cassandra's `PRIMARY KEY` syntax has two parentheses for a reason.** `PRIMARY KEY ((a, b), c)` — the outer `(a, b)` is the composite *partition* key (it decides which node holds the row), and `c` is the clustering column (it decides ordering inside the partition). Beginners write `PRIMARY KEY (a, b, c)` and accidentally make only `a` the partition key.
3. **A secondary index in DynamoDB or Cassandra is not free in the way a Postgres index is.** In a relational database it is a B-tree co-located with the data. In a distributed key-value or wide-column store, a GSI is essentially *a second copy of the table partitioned differently*, with its own write cost and (often) eventual consistency. Treat it as a projection, not a cheap add-on.

With those three words pinned down, the next move is to focus on the most important of them: the primary key. Its purpose is small — name a row, uniquely, forever — and the way you name it shapes everything from sharding to security.

## Choosing The Primary Key

A primary key has one job: pick a row out of the table. Yet the *kind* of key you pick decides whether your system can shard, whether your URLs leak information, and whether your indexes degrade as the table grows.

The first axis is **natural versus synthetic**.

A **natural key** is derived from the data: an email address, an ISBN, a slug. It feels meaningful. It also rots. Emails change. ISBNs collide. Slugs need to be regenerated. Worse, every foreign key elsewhere in the system points at this changeable value, so any update touches half the database. Natural identifiers belong in the system, but they belong as *columns with unique indexes*, not as primary keys.

A **synthetic key** is an opaque identifier you generate: a UUID, a ULID, a Snowflake, an auto-incrementing integer. It carries no business meaning and never changes. Foreign keys can point at it forever. **Default to synthetic.**

The next decision is which *flavor* of synthetic. The choice is not aesthetic — different schemes have different properties:

```
                  Sortable?   Distributed?    Predictable?    Size
Auto-increment    yes         NO (central)    YES (bad)       8B
UUIDv4            no          yes             no              16B
UUIDv7 / ULID     yes         yes             no              16B
Snowflake (64b)   yes         yes             partial         8B
KSUID             yes         yes             no              20B
```

Three observations:

- **Auto-increment** is fine for a single primary database. It is fatal for a sharded system, because every shard would have to coordinate to assign the next value. It also leaks volume — `/orders/1042` tells every visitor roughly how many orders the company has processed.
- **UUIDv4** solves the distributed-generation problem but throws away locality. Random inserts fragment a B-tree's leaf pages, so writes get slower as the table grows.
- **UUIDv7, ULID, Snowflake** are the modern default. Each packs a timestamp into the leading bits, so IDs sort roughly by creation time. Inserts touch the rightmost B-tree pages, indexes stay healthy, and any range scan by `id` is also a range scan by time.

Snowflake specifically packs `(timestamp, worker_id, sequence)` into 64 bits. That fits in a normal `BIGINT` column and is the smallest sortable distributed ID you can get away with.

The third decision is **composite or single-column**. Composite primary keys do real work in real systems. `PRIMARY KEY (tenant_id, resource_id)` accomplishes three things at once: it enforces uniqueness *within a tenant*, it lets "list everything for tenant X" be a single range scan, and it makes sharding by tenant the trivial fall-out of the schema. Use composite primary keys liberally when the natural unit of access is "everything belonging to one parent."

The fourth, often forgotten, decision is **public versus internal**. The ID a user sees in their URL bar and the ID your database joins on do not have to be the same thing:

- **Internal ID.** A Snowflake or ULID, used everywhere inside the system — foreign keys, joins, indexes.
- **Public ID.** A short, opaque base62 string — `abc123xyz` — that appears in URLs and API responses.

Map between them with a single unique index. The split costs you almost nothing and gives you three properties for free: you can change the internal representation later without breaking URLs, you stop leaking volume to anyone watching IDs increment, and you make scraping enumeration much harder. Which leads to the security note that any primary key design has to acknowledge.

Predictable IDs are an enumeration risk. If your URL is `/orders/1042`, anyone can type `/orders/1043` and probe whether it exists. There are two fixes, and you should always do both:

- **Authorize every read** against the requesting principal. This is the real fix.
- **Use unguessable IDs** (ULID, UUIDv7) so that even if authorization has a bug, the attacker cannot iterate. This is the second line of defense.

Authorization closes the door. Unguessable IDs mean the attacker cannot find the doorknob.

Primary key design decides identity. It does not yet decide *where each row physically lives* in a distributed store. That is the next step, and it is the single most important decision in the whole loop.

## Partition Key — Where Scalability Lives

Pick a partition key wrong and no amount of caching, sharding tricks, or hardware will save the system. Pick it right and most scaling problems quietly do not happen. It is the highest-leverage decision in the article.

The partition key determines three things at once:

1. **Where each row lives.** The store hashes (or ranges) the partition key and uses the result to pick a node.
2. **Which queries are single-partition** (fast) **and which are scatter-gather** (slow).
3. **Where your hot spots will appear.** Skewed partition keys produce skewed load — always.

The decision sits between two opposing forces:

```
                READ LOCALITY                       WRITE DISTRIBUTION
                "I want my data
                 close together"                    "I want load spread evenly"

   coarse PK    ───────────────●─────────────       ●──────────────────────  fine PK
   (e.g.        good range scans                    bad scans, no hotspots
   user_id)     hot user → hotspot                  (e.g. (user_id, hour))
```

![Partition-key spectrum with the hot-key playbook — salt, time-bucket, lead with tenant_id, move load to write](assets/data-modeling-and-key-design/05-partition-key-spectrum.svg)

A coarse partition key — say, `country` — gives you nice locality (all rows for a country live together) but terrible distribution (200 countries, billions of rows; one partition has half your traffic). A fine partition key — say, `(user_id, hour_bucket)` — distributes writes beautifully but turns *"list this user's history"* into a fan-out across many partitions.

The right answer is the partition key that satisfies your *most common* access pattern with a single-partition read while spreading load enough that no single partition becomes the bottleneck. There is rarely a clean win; usually there is a tradeoff to name.

Five properties are worth checking against any candidate partition key:

- **Cardinality.** Enough distinct values to spread across the cluster? `country` has ~200 → terrible. `user_id` has millions → great.
- **Skew.** Is one value disproportionately large? Justin Bieber. The `support@company.com` user. The `null` tenant. The `today` date.
- **Write distribution.** Will writes spread across nodes, or hammer one?
- **Read locality.** Does the common query fit one partition?
- **Cross-partition cost.** How many queries need to span partitions? Each one is a scatter-gather.

When the obvious partition key has a hot spot you cannot live with, there is a small playbook:

**Salt the key.** Append a hash bucket to the partition key. Before: `PK = celebrity_id` — all writes go to one node. After: `PK = (celebrity_id, bucket)` where `bucket = hash(post_id) % 16`. Writes spread across 16 partitions. The cost is that *reads must query all 16 buckets and merge*, so this only works when reads can tolerate the fan-out.

**Bucket by time.** Add `hour_bucket` or `day_bucket` to the partition key for time-series-like entities. Two payoffs: each partition is bounded in size (it cannot grow forever), and load spreads across time. The cost is that *"give me the whole history"* has to scan many partitions.

**Add a tenant dimension.** Multi-tenant systems should almost always lead with `tenant_id`. `(tenant_id, user_id)` distributes per-tenant load across many partitions, gives you natural per-tenant locality, and makes the authorization invariant — *every query filters by tenant* — a structural property of the key, not a runtime check.

**Move load from read to write.** Sometimes the right fix is not at the partition layer at all. If "everyone reads the celebrity's feed" creates one hot read partition, *fan out on write*: push each new post into every follower's inbox at write time. The hot read becomes many cool writes. This is the trick that makes social feeds scale — and we will revisit it in the worked examples.

A few production realities that the playbook hides:

- **The `null` tenant is the most common hot key in SaaS.** If `tenant_id` is nullable, every unowned row collides in one partition. Either make it non-null or handle the null case explicitly.
- **The `today` date is the most common hot key in any system that partitions by date.** All current writes go to one partition. Mitigate with a salt bucket, or sub-shard by hour, or do not partition on raw date.
- **Region in the partition key has a second job.** `(region, tenant_id, ...)` is a residency mechanism, not just a sharding choice. EU rows physically live on EU nodes; cross-region foreign keys become a code smell.

The staff-level move in an interview is this: **name the hot key before the interviewer asks.** Once you have proposed a partition key, immediately walk through who the largest tenant, the biggest user, the most popular channel will be and what the partition looks like under that load. If it falls over, propose a mitigation in the same breath.

Partition key in hand, the row lives somewhere predictable. What we still owe a reader is *order*: within a partition, in what sequence do the rows come back?

## Sort Key — Ordering Inside The Partition

The sort key decides the physical order of rows within a partition. That ordering is what makes range scans, pagination, and time-window queries cheap. The partition key got the row to the right node; the sort key arranges it so the right read pattern is a single sequential scan.

For most systems, the sort key is some flavor of *"recent first."* Two implementations are equivalent in effect:

- Sort by `ts` ascending, query with `ORDER BY ts DESC LIMIT N`.
- Sort by `(MAX_TS - ts)` ascending — *reverse timestamp* — so the newest row is physically first.

Pick whichever the storage engine makes cheap. The behavior is the same.

The single most important detail of sort keys, the one that catches almost every first-pass design, is the **tie-breaker**. Two messages can share the same timestamp. A pagination query like *"give me the next 50 older than `cursor_ts`"* must produce a stable order across calls, or it will skip rows or duplicate them when timestamps collide. The fix is to make the sort key composite:

```sql
SELECT * FROM messages
WHERE channel_id = ?
  AND (ts, message_id) < (cursor_ts, cursor_id)
ORDER BY ts DESC, message_id DESC
LIMIT 50;
```

The `(ts, message_id)` pair gives a total order. The cursor encodes both. Pagination becomes deterministic.

This is also why **offset pagination is wrong at scale**. `LIMIT 50 OFFSET 10000` does not magically skip 10,000 rows — the database scans and discards them, every time. Use a cursor that encodes the last `(sort_key)` you saw and ask for "items after this." The query becomes constant-time per page regardless of how deep the user has scrolled.

Sort keys can also be **compound** for richer ordering: `SK = (status, priority, due_at)` lets *"open tickets by priority, then due date"* be a single range scan. The catch is that the ordering only works when queries fix the prefix — you cannot jump straight to `due_at` without filtering `status` first. The order of columns in a compound sort key is itself a design decision.

A few patterns sort keys do especially well:

- **Time-range queries.** `PK = sensor_id, SK = ts` makes `WHERE sensor_id=? AND ts BETWEEN a AND b` a single sequential read. Time-series storage exists mostly to make this one query cheap.
- **Prefix queries.** A string sort key like `/team/eng/proj/widget` supports scanning "everything under `/team/eng/`" as a range scan. Useful for tree-shaped resources and hierarchical paths.
- **Reverse access.** Append `ZZZZ - status` to a sort key when you want a different field's values clustered without changing the partition.

The sort key works in service of the partition key. The two together form the *physical layout* of a row: where it lives and where it sits on disk relative to its siblings. Together they handle the access patterns that fit one partition. The access patterns that *do not* fit one partition need their own mechanism — and that mechanism has a write cost most candidates fail to name.

## Secondary Indexes Are Projections With A Write Tax

An index is a **projection of the table, reorganized for a different access pattern**. That is the whole mental model. Everything else falls out of it.

The five common kinds:

| Index | Where it lives | Scope | Cost |
|---|---|---|---|
| **Local secondary (LSI)** | Same partition as base | Inside one partition | Cheap; consistent with base |
| **Global secondary (GSI)** | Independently partitioned | Cross-partition | Eventual; extra storage |
| **Covering** | Same as base, plus extra columns | Avoids base lookup | Faster reads; more storage |
| **Inverted** | Term → doc list | Search | Async; not source of truth |
| **Filtered / partial** | Only matching rows | Niche queries | Cheap if selective |

Five rules govern indexes, and missing any one of them is a real production bug waiting to happen.

**Every index must serve a listed access pattern.** Speculative indexes rot. They cost writes for as long as they exist. If you cannot point at the query an index serves, drop it.

**An index is not a source of truth.** It is a projection of one. You can rebuild any index from the base table, and you sometimes will — when the access pattern changes, when the sharding changes, when an index gets corrupted. The base table is the truth; the index is a derived view.

**Write amplification equals the number of indexes touched per write.** Five indexes on a hot table means every insert does six writes, and every update potentially does eleven (rewrite the row plus rewrite the matching index entry on each of five indexes). This is a budget. Quantify it.

**Backfill is the hardest part.** Adding an index to a 10 TB table is not a `CREATE INDEX` away — it is an online migration with dual-writes, a backfill job, validation, and a switchover. Plan all of those before promising the access pattern.

**Index staleness is silent.** In a distributed store, a GSI is asynchronously updated from the base table. A read against the index can return a value that is out of date by some bounded amount. If the access pattern needs strong consistency, the index is not the right mechanism — go through the base table.

One special case deserves its own paragraph because it is structurally unlike the others: the **inverted index** that powers search. A normal index maps row ID → column value, sorted. An inverted index maps each *token* in the corpus to the list of documents that contain it:

```
"laptop"  → [doc_42, doc_88, doc_103]
"red"     → [doc_42, doc_91]
query "red laptop" → intersect → [doc_42]
```

Search engines are not B-trees with extra features. They are an entirely different data structure shaped to a different access pattern. This is why you cannot make Postgres "do search" by adding the right index — the access shape demands a different organization of the bytes. Treat the search index as a projection of the OLTP store, kept current by a stream of change events, and never let it be the only copy of anything.

Indexes accelerate read patterns. They are also expensive enough that you cannot have one per pattern at scale. The next move is to face that head-on: when reads outrun what indexes alone can deliver, the answer is to *duplicate the data on purpose*.

## Denormalization Is A Decision, Not Sloppiness

Normalization minimizes duplication. *"Each fact lives in exactly one place."* It is the right default — for transactional integrity, for storage cost, for the sanity of anyone reading the schema.

Denormalization deliberately violates that rule to make a read pattern faster. *"Each fact lives in one canonical place — and a copy lives next to the read."* It is not laziness. It is an explicit tradeoff, and the cost is real maintenance.

A few common shapes of denormalization that turn up everywhere:

- **Embed display fields.** A `comment` row carries `author_name` and `author_avatar_url` so rendering a comment list does not require joining `users`. Saves a join on every page load; costs a small repair job when a user renames themselves.
- **Materialized view.** A `user_stats(user_id, post_count, follower_count)` row maintained by a stream consumer. The aggregate is precomputed; reads are constant-time.
- **Precomputed timeline.** `home_feed(viewer_id, post_id, score)` populated by a fan-out worker on every post. The home page becomes a single key lookup.
- **Read model (CQRS).** A separate order-summary view, shaped for the listing page, distinct from the order entity used by the write side.
- **Reverse-direction copy.** A `follows` relationship stored as *both* `following(user_id, followee_id)` and `followers(user_id, follower_id)`. Same edge, two physical copies, because both access directions need to be cheap.

The costs are not hypothetical. Three of them must be planned before the design is honest:

**Staleness.** When the author renames themselves, every `comment.author_name` that was copied at write time is now wrong until something repairs it. Bound the staleness in seconds and decide whether the UI exposes it.

**Repair jobs.** Every denormalized fact needs a way back to consistency. Either an event-driven projection (the canonical write emits an event, consumers update the copies) or a scheduled reconciliation (a background job re-derives the copy from the source). One of those *must* exist. A denormalization without a repair mechanism is a bug.

**Single source of truth.** If `users.name` and `comments.author_name` are both written *by application code*, you have created two sources of truth that will eventually disagree. The discipline is: one place is canonical, and the copies are *only* written by code that consumes change events from the canonical place. Anything else is asking for the system to silently drift.

Normalization wins when updates are frequent, reads are rare, strong consistency is required across the copies, or the storage cost dominates. Denormalization wins when reads dominate the workload, staleness is tolerable, and the join would otherwise be on the hot path.

The staff-level signal is to name both the canonical source and the repair path *in the same sentence*. *"`users` is the source of truth for the name; `comments.author_name` is updated by a stream consumer of the `user_updated` event, with a daily reconciliation job."* That one sentence answers every follow-up question an interviewer is about to ask.

Indexes and denormalization make reads fast at the cost of write amplification. Caching makes reads even faster, at the cost of *consistency*. The shape of that tradeoff — and the key design that lives at its center — is the next step.

## Caching, And The Six Questions Every Cache Owes You

A cache is a **fast, lossy projection of the source of truth, addressable by key.** Three words in that sentence matter equally.

*Fast* — that is the whole reason it exists.
*Lossy* — values can be stale, missing, evicted, or wiped without warning.
*Addressable by key* — every cache entry has a name, and the way you name it shapes whether the cache helps you or hurts you.

The key is a first-class design artifact. Convention matters more than cleverness:

```
object:<entity>:v<version>:<id>          → user:v3:123
list:<scope>:<query-sig>                 → feed:user:123:p1
neg:<entity>:<id>                        → neg:user:99999          (negative cache)
tenant:<tenant_id>:<rest>                → tenant:acme:user:v3:123
```

Three pieces are always worth including:

- **Entity type** — `user`, `feed`, `flag`. Lets you reason about, and clear, a whole class.
- **Schema version** — `v3`. A deploy that changes the shape of cached values bumps the version, and the old keys age out naturally without a manual flush.
- **Scope** — `tenant_id`, `region`, `user_id`. Prevents the worst class of cache bugs: serving one tenant's data to another tenant because the key did not distinguish them.

The harder part is not the key. It is owning the consistency story. For every cache in your system, you owe an answer to six questions:

1. **What is cached?** A row? A list? A computed aggregate? The shape decides everything else.
2. **Who writes it?** Read-through (filled on miss)? Write-through (filled on the write path)? An async builder that rebuilds on a schedule?
3. **Who invalidates it?** TTL? Explicit invalidation on a write event? Version bump on deploy?
4. **How stale can it be?** Bound the staleness in seconds. *"Bounded by TTL of 60 s"* is an answer. *"Eventually consistent"* is not.
5. **What happens on a miss?** Recompute from where? At what latency? Will misses survive a stampede?
6. **What happens when the cache is down?** Graceful degradation, or cascade failure?

A cache without all six answers is a cache that will hurt you in production. Each of the answers has standard playbooks behind it:

- **Read-through with TTL.** Miss → load from DB → set with TTL → return. Simple. Hardest with hot keys (stampede on expiry).
- **Cache-aside.** Application explicitly fills the cache. Same idea, app-controlled. Default for most services.
- **Write-through.** Every write hits the cache and the DB. Strong but slow; the write path waits for both.
- **Write-behind.** Write hits the cache, flushes to the DB asynchronously. Fast but risky — durability depends on the cache.
- **Stale-while-revalidate.** Serve the stale value, refresh in the background. Great for hot data with loose freshness needs.

The pathological failure mode of a TTL-based cache is the **stampede**: a hot key expires at midnight, and ten thousand concurrent requests all miss simultaneously, all hit the database, and all rebuild the same value. Three mitigations, used together:

- **Singleflight (request coalescing).** Only one rebuild for a key is in flight at a time; the rest wait on its result.
- **Soft TTL with background refresh.** Refresh proactively before the hard expiry, so popular keys are rebuilt while the previous version is still being served.
- **TTL jitter.** Add a random offset to expiries. Ten thousand keys that all expire at exactly midnight is an outage; ten thousand keys that expire within a five-minute window is a non-event.

![Cache stampede and the three layered mitigations — singleflight, soft TTL with background refresh, TTL jitter, plus negative caching](assets/data-modeling-and-key-design/07-cache-stampede.svg)

One subtlety worth its own paragraph: **negative caching**. When `GET /users/{id}` for missing IDs is common — scrapers, broken clients, fuzzing — caching the *not-found* answer for a short TTL is what stops the cache from being a thin layer in front of a doomed database. Without it, every miss is a DB hit, and the database becomes the rate-limiting layer for traffic that should not have existed in the first place.

A cache changes what *fast* means. It does not change what *true* means. The next move is to be precise about that: what each access pattern needs to see, and what tools enforce it.

## Consistency Is Per Access Pattern, Not Per System

*"How consistent is this system?"* is the wrong question. The right question is, *"how consistent is this access pattern?"*, and the answer is almost always different from the answer for some other pattern in the same system.

A useful mental spectrum:

```
  strong         linearizable          serializable txn
   ▲             read-your-writes      session consistency
   │             bounded staleness     monotonic reads
   │             eventual              best-effort
   ▼
  weak / approximate
```

Real systems straddle this spectrum. In a payment processor, *"insert a charge with this idempotency key"* must be linearizable — two concurrent retries cannot both succeed. *"List my historical charges for analytics"* can lag by minutes; nobody cares. *"Trending merchants this week"* is statistical — ±5 % is fine. Three patterns, three consistency stories, one system.

A short catalog of cases where strong consistency is *not optional*:

| Use case | Why |
|---|---|
| Uniqueness (email, idempotency key) | Two writers must not both succeed |
| Money / balance | Double-debit is unacceptable |
| Inventory reservation | Seat 12A goes to exactly one buyer |
| Permission grant / revoke at the boundary | Revoke must actually revoke |

Whenever any of these shows up in a design, the consistency story is the first thing to nail down. The toolbox is well-understood; the trick is reaching for the *right* tool.

**Unique constraint or unique index.** The cheapest mechanism. The database itself rejects a duplicate. Use it wherever applicable — it costs almost nothing and prevents a whole class of race conditions.

**Idempotency key.** The client generates a key, the server stores it alongside the result. Retries return the cached result instead of re-processing. The mechanism is a unique constraint on `(customer_id, idem_key)`.

**Optimistic locking.** The row has a `version` column. Updates are conditional: `UPDATE ... WHERE id = ? AND version = ?`. If the version moved underneath you, the write fails and the client retries.

**Compare-and-swap.** An atomic primitive for single-key state. *"Set the seat to `held` only if it is currently `available`."*

**Transactions.** Multi-row atomicity within one database. Use them for invariants that span rows.

**Reservations with TTL.** Hold a resource for N seconds; auto-release on timeout. The pattern for seat booking, shopping carts, distributed locks.

**Ledger.** Append-only entries with the balance as a derived projection. Never directly update a balance — append entries and let the balance fall out. This is what makes money systems auditable and reconcilable.

**Reconciliation jobs.** Periodic scans that detect drift between projections and source of truth, and either alert or repair. The safety net for every denormalized fact in the system.

The other major axis is **exact versus approximate**. Some things must be exact (money, votes once counted). Many things can be approximate without anyone noticing — view counts, trending lists, leaderboards beyond the top hundred, distinct-user counts on a dashboard. Picking *approximate* deliberately unlocks enormous scaling wins: sharded counters, HyperLogLog, Count-Min Sketch all become available. State the choice explicitly. *"View count is approximate; we never claim it is exact, and we tolerate ~1 % drift in exchange for sub-ms writes."* That sentence is the staff-level signal.

The mistake people make is uniformity: *"everything is strongly consistent"* (you cannot afford it), or *"everything is eventual"* (some of those things will quietly violate invariants). Pick per access pattern, name the invariant being protected, and name the mechanism protecting it.

Consistency decides what the *current* state of the system looks like. The next decision is the one that decides what the state looks like *over time* — retention, lifecycle, and what happens when the schema you designed two years ago no longer fits.

## Time, Retention, And The Lifecycle Of A Schema

Most schemas live for years. Time and lifecycle decisions are part of the data model, not an operational afterthought.

Three timestamps that almost every row should carry, and they are not the same thing:

- **`created_at`** — when the row was inserted into the database. Database wall-clock time. Useful for debugging and audit.
- **`updated_at`** — when the row last changed. Maintained by a trigger or by the application on every write.
- **`event_time`** — when the *real-world thing* the row represents actually happened. May lag `created_at` by minutes (mobile clients) or weeks (back-fills).

For analytics and time-series, `event_time` is the only honest answer to *"when did this happen?"* — `created_at` reflects ingestion latency, not reality. Choose deliberately.

Then there is **retention**. Few systems can keep all data forever, and even ones that can usually should not. Three mechanisms:

- **Database-level TTL.** DynamoDB, Cassandra, Redis can expire rows automatically at a stored timestamp. The cheapest option when available.
- **Application-level TTL.** A background sweeper job deletes rows past their expiry. Necessary when the database does not support TTL natively.
- **Object-store lifecycle.** S3 transitions objects to cold tiers and eventually deletes them. The right mechanism for cold blobs.

The harder retention question is **soft delete versus hard delete**:

| | Soft delete (`deleted_at`) | Hard delete |
|---|---|---|
| Reversible | Yes, within retention window | No |
| Index impact | Must filter in every query | Clean |
| GDPR sufficient | No (data still present) | Yes (eventually required) |
| Audit | Preserves history | Loses it |

Production systems typically use *both*: soft delete for some window (a recycle bin, the chance to undo a misclick), then hard delete via a background job that also emits a `deleted` event so downstream projections — search index, cache, warehouse — can cascade the deletion.

That cascade is the part people forget. **A delete in the OLTP store is not a delete in the system.** Every projection that holds a copy of the data must hear about the deletion, or you will leak deleted content from a search index or a cache months after the user thought it was gone.

GDPR makes this worse, because *"right to be forgotten"* requires hard deletion across every store that touched the user's data. The hardest of those is almost always the event log — by design, immutable. Two workable strategies:

- **Crypto-shredding.** PII is encrypted per-user with a key held in a separate store. To forget a user, you delete the key, rendering the PII in the event log unrecoverable. The events remain; the personal data does not.
- **Short PII retention.** Topics that carry PII have a short, aggressive retention; long-term storage holds only de-identified data. Costs some replay capability.

The other lifecycle question every long-lived schema faces is **how to change it without downtime**. The pattern is the same for every type of change worth knowing:

- **Additive changes** — a new nullable column — are essentially free. Old code ignores the column; new code uses it.
- **Renames** are not safe online. You cannot rename `email` to `email_address` atomically across a fleet of servers.
- **Type changes** have the same problem.

The pattern for the second two cases is identical and worth memorizing:

1. **Add** the new column (or table) alongside the old.
2. **Dual-write** — application writes to both for every change.
3. **Backfill** — a background job copies historical data into the new column.
4. **Switch reads** — application reads from the new column.
5. **Validate** for a period; both stores still being written.
6. **Drop** the old column.

![Online schema migration — six reversible steps from add through drop, with the application serving traffic throughout](assets/data-modeling-and-key-design/08-online-schema-migration.svg)

Every step is reversible. None of them require a maintenance window. The whole sequence may take days or weeks, and that is fine — the system is correct and serving traffic throughout.

Time, retention, and schema evolution are the dull parts of a data model. They are also where most production accidents live. State the retention policy out loud, name the deletion path across every store, and have a migration pattern in your head before the interviewer asks.

The model so far has been single-tenant. Most real systems are not. The last loop step before the worked examples is the one that turns every previous decision sideways — multi-tenancy.

## Multi-Tenancy Is A Key Decision, Not A Filter

Multi-tenant SaaS is the default shape of most modern applications. The data of many customers — *tenants* — coexists in the same physical system. Get the modeling wrong and you have either a noisy-neighbor outage or, worse, a tenant boundary that leaks.

The single most important rule: **`tenant_id` belongs in the key, not in the `WHERE` clause.**

![Multi-tenancy: tenant_id in the primary key is structural protection; tenant_id in the WHERE clause is a runtime check that can be forgotten](assets/data-modeling-and-key-design/09-tenancy-key-vs-where.svg)

Treating tenancy as a filter looks the same in development:

```sql
SELECT * FROM documents WHERE id = ? AND tenant_id = ?
```

But filter-based tenancy is a runtime check. If a single code path forgets the filter — a new feature, an admin tool, a debugging endpoint — the system happily returns another tenant's data. There is no structural protection.

Treating tenancy as part of the key turns the same check into a structural property:

```
PRIMARY KEY (tenant_id, document_id)
```

The document literally cannot be addressed without the tenant. *"Get document `X`"* is not a valid query; *"get document `X` belonging to tenant `T`"* is. The whole class of cross-tenant bugs becomes impossible to express. Enforce this at the data-access layer once, and every feature inherits the protection.

Tenancy also drives storage isolation, and the choice of isolation level is a real architectural decision:

| Approach | Pro | Con | When |
|---|---|---|---|
| **Shared table** | Cheap, single set of migrations | Noisy neighbor, blast radius spans tenants | SaaS with many small tenants |
| **Schema or DB per tenant** | Operational isolation, easy per-tenant ops | Many migrations to apply | Enterprise customers, mid-size tenants |
| **Cluster or region per tenant** | Hard isolation, residency control | Expensive ops at scale | Compliance-heavy, very large tenants |

Real systems usually mix: shared tables for free-tier customers, isolated databases or clusters for enterprise. The split point is a business decision dressed up as an architecture decision.

The other recurring problem is the **noisy tenant**. One customer suddenly does a hundred times their normal traffic — an unannounced load test, a viral moment, a runaway script — and starves everyone else. Three mitigations stack:

- **Per-tenant quotas and rate limits.** Hard limits before traffic hits the data layer.
- **`tenant_id` as the partition key prefix.** Damage localizes to that tenant's shard instead of taking down the cluster.
- **Dedicated capacity for the largest tenants.** Move the elephant out of the shared pasture; isolate ops for the customers who would otherwise dominate it.

For systems with regional or jurisdictional requirements, **region is part of the key path**: `(region, tenant_id, ...)`. EU rows physically live on EU nodes, requests route to the right region, cross-region foreign keys become a structural code smell. Adding region after the fact is a re-shard.

A few smaller security details that fall out of the same discipline:

- **Use unguessable IDs.** Even with authorization, predictable IDs let an attacker map out the existence of resources by probing.
- **Authorize every read.** Especially for cross-tenant admin tools; tenancy in the key is structural defense, not authorization.
- **Never leak existence.** Returning *"not found"* versus *"not authorized"* with different timing signals leaks whether a resource exists.

For sensitive writes — anything that moves money, changes permissions, or touches PII — an **audit log** is its own table or topic, append-only, separately retained. Who did what, when, and what the before/after state was. It is not part of the application path; it is a separate substrate the regulator (or future-you debugging an incident) can rely on.

With multi-tenancy in place, every step of the loop has been walked: from access patterns to entity shapes to source of truth, primary keys, partition keys, sort keys, indexes, denormalization, caching, consistency, lifecycle, and tenancy. The next move is to see all of this in motion on real systems. Eight worked examples follow, each running the loop start to finish on a familiar product — so the pattern stops being abstract and starts being a checklist you can run from memory.

## Worked Example: URL Shortener

The smallest interesting system. *"`POST /shorten(long_url) → short_code`. `GET /{short_code} → 301 long_url`."* Roughly a hundred reads for every write. The redirect's p99 has to stay under 50 ms.

Three access patterns cover the product:

- `GET url BY short_code` — extremely high QPS.
- `INSERT url(short_code, long_url, owner_id)` — low QPS.
- `LIST urls BY owner_id` — rare; admin-style.

For the source of truth, either a relational database or a key-value store works. Both store a row keyed by `short_code`. At very high read volume, DynamoDB or a similar managed KV is simpler than running Postgres replicas.

The schema is short:

```
urls
  short_code   STRING  PK          -- base62-encoded snowflake
  long_url     TEXT
  owner_id     ULID
  created_at   TIMESTAMP
  expires_at   TIMESTAMP NULL

owner_urls_idx (GSI)
  PK = owner_id
  SK = created_at DESC
```

The interesting key decision is the **`short_code`** itself. It is simultaneously the public-facing identifier and the primary key, which is unusual — most systems split these. Generating it from a hash of the URL is tempting and wrong (collisions, plus re-shortening should yield distinct codes). The right move is to generate a snowflake, base62-encode it, and use that. The code is short, distributed, and sortable; the partition key naturally hash-distributes the load.

Partitioning is straightforward: hash by `short_code`. No skew, no hot partitions by design.

Caching is where almost all of the performance comes from. `code:v1:{short_code} → long_url` with a long TTL, populated read-through. At a hundred-to-one read ratio, the cache handles 99 % of redirects and the database barely sees the traffic.

The hot key in this system is a single viral link. One link can take 100,000 QPS, and one cache key handling that is asking for trouble. The mitigation is layered: CDN-level caching of the redirect (it is literally an HTTP 301; the edge can serve it without any backend at all), plus replication of the hot key across multiple cache nodes if needed.

Consistency is generous — eventual is fine. Even a one-second-stale redirect is acceptable.

The failure mode worth naming: cache down means the database sees the full read load. Plan capacity for that, or add a small in-process LRU on each redirect server so a regional cache outage degrades rather than fails.

The staff-level move is to refuse a tempting shortcut. *"Auto-incremented IDs converted to base62"* is a common bad answer — it produces nice short codes but **leaks volume**. Competitors can read the total number of URLs ever created off your sequential IDs. Snowflake or a randomized scheme avoids it. Also worth raising: short codes are a billable namespace — branded codes like `acme/sale` need their own reservation table and conflict rules, which is a different design altogether.

## Worked Example: Twitter-Style Follow Graph And Timeline

A step up in complexity. Users follow each other asymmetrically. The home timeline shows the most recent or most-ranked tweets from followees. Some users have a hundred million followers — *the Bieber problem*.

The access patterns multiply:

- `GET tweet BY tweet_id`
- `LIST tweets BY author_id ORDER BY ts DESC`
- `LIST home_timeline(viewer_id) ORDER BY rank DESC LIMIT 50`
- `LIST followers(user_id)`, `LIST following(user_id)`
- `INSERT tweet`
- `FOLLOW(a, b)`, `UNFOLLOW(a, b)`

Source of truth: tweets and follow edges in durable storage. Cassandra or Bigtable for tweets (the access shape is append plus range scan inside a partition — exactly what wide-column was built for). A KV store works for follow edges.

The schemas are where the design language earns its keep:

```
tweets                       (wide-column)
  PK = author_id
  SK = (ts DESC, tweet_id)
  cols: text, media_ids, reply_to_id, ...

follow_edges                 (two tables, on purpose)
  following:  PK = follower_id,  SK = followee_id
  followers:  PK = followee_id,  SK = follower_id

home_timeline                (cache + durable backing)
  PK = viewer_id
  SK = score DESC
  cols: tweet_id, author_id, reason
```

Tweet IDs are snowflakes — sortable and distributed. The follow edges live in **two physically separate tables** because both directions need to be cheap: *"who do I follow?"* keys on `follower_id`, *"who follows me?"* keys on `followee_id`. Same logical edge, two access shapes, two physical layouts.

The home timeline is the heart of the system, and it lives mostly in a cache (a Redis sorted set of `tweet_id` keyed by score) with a durable backing store for cold users.

Now the interesting part: **fan-out on write versus fan-out on read**. For a median user with a few hundred followers, *fan-out on write* is correct: every tweet writes into each follower's home timeline immediately. Reads become a single key lookup. The total write work is modest because the median follower count is small.

For Bieber's hundred million followers, *fan-out on write* is fatal. Each tweet would generate a hundred million writes. The system would never catch up. For celebrities, the answer is *fan-out on read*: their tweets stay in their own author timeline, and at read time the home-timeline builder merges in recent tweets from any celebrity the viewer follows.

![Fan-out on write vs read — median users push at write time, celebrities pull at read time, with a tunable threshold between them](assets/data-modeling-and-key-design/06-fanout-write-vs-read.svg)

The split is hybrid, and **the staff-level signal is naming the threshold explicitly**: *"users with more than ~10,000 followers are read-fan-out; the rest are write-fan-out, and the threshold is tunable per workload."* The hybrid is the design; the threshold is the dial.

Partitioning falls out: tweets by `author_id`, timeline by `viewer_id`, edges by the leading direction key. Cassandra naturally puts each author's tweets on one partition, which is what *"list tweets by author"* needs.

Consistency is mostly eventual — the home timeline tolerates lag of a few seconds. Follow and unfollow are *strong*, because an unfollow followed by a privacy-sensitive read needs to honor the revoke immediately.

The failure mode: the fan-out worker queue backs up under a spike, and timelines lag. Operate against an explicit SLO — *"posts visible to followers within 60 s at the 99th percentile"* — and alert on queue lag breaking it.

The staff move here, beyond naming the hybrid threshold, is the follow-graph key design. *"Listing followers of a celebrity"* is a contiguous range scan on the `followers` table partitioned by `followee_id`; without that second physical table, it would be a global query against the entire `follows` set, which never scales.

## Worked Example: Slack-Style Channel Messages

Channels with members. Append messages, paginate backwards, support edit and delete, plus reactions, threads, and search. The access shapes are familiar from the chat example we have been using all article.

The access patterns:

- `INSERT message into channel`
- `LIST messages WHERE channel_id = ? AND ts < cursor LIMIT 50` (back-pagination)
- `LIST messages WHERE channel_id = ? AND ts > last_seen` (delta on reconnect)
- `LIST channels WHERE workspace_id = ? AND member_id = ?`
- `EDIT message`, `DELETE message`
- `SEARCH messages WHERE workspace_id = ? AND text MATCHES q`

Source of truth: wide-column (Cassandra) for messages — append plus range scan inside a partition is its bread and butter. A search index (Elasticsearch) is a *projection* for search, kept current by an event stream.

The schemas:

```
messages
  PK = (workspace_id, channel_id)
  SK = (ts DESC, message_id)
  cols: sender_id, text, edited_at, deleted_at, thread_id, reactions{}

channel_members
  PK = (workspace_id, channel_id)
  SK = user_id

user_channels
  PK = (workspace_id, user_id)
  SK = channel_id                 -- reverse index, denormalized

search_index (Elasticsearch)
  doc per message: workspace_id, channel_id, text, sender_id, ts
```

Two design moves are worth noting. The partition key is **`(workspace_id, channel_id)`** — a composite. That keeps a workspace's data physically co-located (useful for residency and per-tenant operations) while spreading across channels within the workspace. Single-channel scans stay on one partition, which is exactly what pagination needs.

The sort key is `(ts DESC, message_id)` — note the **`message_id` tie-breaker**. Two messages can share a timestamp in a busy channel. Without the tie-breaker, the pagination cursor cannot produce a stable order, and users would see duplicated or skipped messages when scrolling.

The hot key is `#general` in a huge workspace — a channel that everyone in a 50,000-person company belongs to. Mitigations layer:

- A cache of the last 100 messages per channel (`channel:last100:v1:{channel_id}`), updated on each send. Channel switch becomes instant.
- Burst rate limiting per channel to keep the write fan-out manageable.
- For the truly extreme case, sub-partition by time bucket: `PK = (workspace_id, channel_id, day_bucket)`.

Consistency: read-your-writes for the sender (return only after the durable write succeeds), eventual within ~1 s for everyone else. Search lags by some seconds and that is fine if the UX is honest about it.

The interesting failure mode is **edits and deletes versus search**. A delete of a message must remove it from the primary store, propagate via an event, and remove it from the search index. If you delete the row before the event is consumed, the search index has an orphan it cannot find. Solution: tombstone the delete (mark `deleted_at` and emit a `deleted` event), make search projection updates idempotent, and let the projection close the loop.

## Worked Example: YouTube-Style Video Metadata And Blobs

A different shape entirely: large blobs alongside small metadata. Users upload videos (gigabytes), the system transcodes to multiple resolutions, and viewers stream them globally. Metadata includes title, description, owner, tags, view counts, like counts.

Access patterns:

- `GET video metadata by video_id`
- `LIST videos by channel_id ORDER BY published_at DESC`
- `INCR view_count(video_id)` — *very* hot
- `STREAM video bytes` — CDN, not database
- `SEARCH videos by text, tags, filters`

Source of truth splits across stores by access shape, exactly the pattern we have been building toward:

- **Metadata** in a relational or document store.
- **Bytes** in an object store. The database never sees a video byte.
- **View counts** in a sharded counter, with a cold projection back into metadata.

The schemas:

```
videos
  PK = video_id (snowflake)
  channel_id, title, desc, tags[], status,
  master_s3_key, duration_s, created_at, published_at

renditions
  PK = (video_id, rendition)        -- 1080p, 720p, 480p, ...
  cols: s3_key, codec, bitrate, status

view_counts_sharded
  PK = (video_id, shard_id 0..63)
  cols: count

videos_by_channel  (GSI)
  PK = channel_id, SK = published_at DESC

search_index (Elasticsearch)
  doc per video
```

The cross-store **bridge** is the convention `s3://vids/{video_id}/{rendition}.mp4`. The database key is embedded in the object-store key path, so a metadata row tells you exactly where the bytes live. Partition the videos table by `video_id` for uniform distribution.

Caching has two parts. Metadata gets a normal Redis cache. *Bytes* never go through origin to the viewer; the CDN absorbs the read load. That is the only way streaming video economics work.

The hot key is a viral video — one `video_id` taking a million view-count increments per second. A naive `UPDATE videos SET views = views + 1 WHERE id = ?` is a lock contention disaster. The fix is the **sharded counter** we covered earlier: 64 logical shards spread the writes across partitions, each handling ~15 k/sec, and an aggregator computes the visible total every few seconds.

Consistency: strong for owner-edits on metadata. Approximate for view count — *"1.2M views"* with a slight lag is the contract, and we say so.

The failure mode worth designing for is the view-count aggregator falling behind. The user-visible count appears frozen. Alert on aggregator lag, and consider degrading the UI to coarser granularity ("1.2M") instead of exact counts so the freeze is invisible.

The staff-level move is the one that protects the system from itself: **never store the binary in the database**. It bloats backups, slows everything, and forfeits the parallelism object stores give for free. The DB stores only the pointer. A related discipline: keep an immutable *master* rendition forever — re-transcoding from master is cheaper than asking creators to re-upload.

## Worked Example: Payment Idempotency And Ledger

Money. The system charges a card, the same request can be retried by clients with bad networks, and a double-charge is unacceptable. Full audit is required. Every cent must reconcile.

Access patterns:

- `POST /charge` with `Idempotency-Key: K` — if `K` has been seen, return the prior result; otherwise process.
- `GET payment BY payment_id`
- `LIST payments BY customer_id ORDER BY ts DESC`
- `GET balance BY account_id` — derived.

Source of truth has *two parts*, and the distinction matters:

- A `payments` table — relational, transactional. The user-facing answer to *"what happened?"*.
- A `ledger_entries` table — append-only. The accounting truth, where the balance is derived from.

The schemas:

```
payments
  payment_id        ULID PK
  idem_key          TEXT
  customer_id       ULID
  amount_cents      BIGINT
  currency          CHAR(3)
  status            ENUM('pending','succeeded','failed')
  result_json       JSONB
  created_at, updated_at
  UNIQUE(customer_id, idem_key)              -- the critical invariant

ledger_entries (append-only)
  entry_id    ULID PK
  account_id  ULID
  payment_id  ULID
  delta_cents BIGINT
  posted_at   TIMESTAMP
  type        ENUM(...)
  -- balance(account_id) = SUM(delta_cents)

accounts (snapshot for fast reads)
  account_id   PK
  balance_cents (cached aggregate, eventually consistent)
  as_of_entry_id
```

`payment_id` is an internal ULID. The unique constraint **`UNIQUE(customer_id, idem_key)`** is the enforcement mechanism for idempotency. Without it — relying on application logic to check "have I seen this key?" — two concurrent retries can both pass the check and both insert. The database refuses the second one structurally.

Partitioning is by `customer_id` for both payments and the ledger. Per-customer history lives in one partition, which is what *"list my payments"* needs.

Caching deserves a careful answer: **generally do not cache money**. Cache `balance(account_id)` only with explicit "as of" semantics: *"this balance reflects entries through `entry_id = X`."* The UI should always show pending transactions separately, because they are not in the balance yet.

The hot key is the high-volume customer — a marketplace platform processing millions of transactions a day. Mitigations: dedicated tables or per-tenant capacity for the largest accounts, and partition the ledger as `(account_id, year_month)` so a single account's history is bounded per partition.

Consistency is **strong**, top to bottom. The idempotency check and the payment insert must run in one transaction. Ledger entries are durable before the response returns.

The failure mode that defines the system: the service crashes after charging the card but before writing the row. The pattern is the *write-ahead* approach. Insert a `pending` row first inside a transaction. *Only* call the payment processor if the row insert succeeded. On a retry, look up by `idem_key`, see the `pending` state, query the processor for the prior attempt's outcome, and write the final state. **Never call the processor twice for the same key.**

The staff-level move is to keep the projection honest: **ledger is the source of truth; balance is a projection.** Reconciliation jobs run hourly to detect drift between the projected balance and the sum of ledger entries. Critically, **the projection is never directly writable** — every change to balance happens by appending a ledger entry. Allow direct writes to balance and you have two sources of truth, and the system silently goes wrong.

## Worked Example: Ticketmaster-Style Seat Reservation

Fixed inventory. A venue has seats. Users browse a map, *hold* a seat for five minutes, then check out. At sale open, a hundred thousand concurrent users compete for ten thousand seats. A seat must go to exactly one buyer.

Access patterns:

- `GET seat_map BY event_id`
- `RESERVE(event_id, seat_id, user_id, TTL = 5 min)` — must be atomic.
- `RELEASE(event_id, seat_id, user_id)`
- `PURCHASE(event_id, seat_id, user_id)` — converts the hold to a sale.
- `LIST holds BY user_id`

Source of truth has to support **strong consistency on the seat record**. Either a relational database with transactions, or a strongly-consistent KV (Spanner, DynamoDB with transactions). What the choice is matters less than the property it provides.

The schema:

```
seats
  PK = (event_id, seat_id)
  state          ENUM('available','held','sold')
  held_by        ULID NULL
  held_until     TIMESTAMP NULL
  sold_to        ULID NULL
  version        INT                  -- optimistic lock

holds (TTL index)
  PK = hold_id
  event_id, seat_id, user_id, expires_at
```

`(event_id, seat_id)` is a composite primary key with `event_id` as the partition key — all seats for a single event co-locate. Sub-partition by section for genuinely massive events (`(event_id, section)`) so the load spreads while seat-level operations within a section stay co-located.

Caching is a subtlety here. The *seat map structure* — which sections exist, where they are, the visual layout — is cached aggressively because it never changes. *Live seat state* must come from the source of truth on every read. Cache live state and users will see "available" for a seat that was sold five seconds ago, which is the worst possible UX.

The hot key is the *event itself* at sale open — a hundred thousand users competing for the same partition. Throughput is not the bottleneck; **contention is**. The mitigations stack:

- **A waiting room at the front door.** Queue users; limit concurrent attempts.
- **A token-bucket rate limit per event.**
- **CAS on the seat row.** `UPDATE seats SET state='held' WHERE PK=? AND state='available'`. A conditional write returns 0 or 1; on 0, the client retries with a different seat or surfaces a polite "this seat just went."

Consistency: linearizable on seat updates. Eventual on analytics.

The failure mode is the client that crashes mid-hold. The hold persists until its TTL expires. Two layers of safety: a sweeper job releases expired holds, *and* the seat-map endpoint treats expired holds as released at read time. Belt and suspenders — neither alone is sufficient.

The staff-level move is the one that resists a tempting wrong answer: **do not use Redis as the source of truth, even though it is fast**. Redis is fine as a front-line throttle or queue, but the seat fact lives in a durable, transactional store. Money-adjacent state needs primary-grade durability and replication semantics, not "mostly consistent if nothing crashes."

## Worked Example: Product Search

A different problem entirely. A hundred million products. Search by keyword plus filters (category, price range, brand, rating) plus sort, with p99 under 200 ms.

Access patterns:

- `SEARCH(query_text, filters{}, sort, page) → products[]`
- `GET product BY product_id` — after the user clicks through.
- `LIST products BY seller_id` — admin.

This is the canonical case where **the source of truth and the access shape live in different stores**. Products live in a relational or document store. Elasticsearch (or similar) is a *projection* for search.

The schemas:

```
products (Postgres / DocStore — source of truth)
  product_id ULID PK
  title, description, brand_id, category_id, price_cents, currency,
  inventory_status, attributes JSON, created_at, updated_at, version

product_search (Elasticsearch — projection)
  _id = product_id
  fields:
    title (analyzed), description (analyzed),
    brand_id (keyword), category_id (keyword),
    price_cents (numeric), rating (numeric), in_stock (bool),
    embeddings[] (dense vector if semantic search is in scope)
```

`product_id` is the bridge. The search document's `_id` equals the database primary key. Updates flow one direction: write to the OLTP store, emit a `product_updated` event, consumer updates the search document.

Partitioning is mostly automatic. The search engine handles its own shard topology by hashing `_id`. Pick the shard count based on index size — the common rule of thumb is to keep each shard under about 50 GB.

Caching has two layers. Query results for popular queries can be cached briefly: `q:v1:{hash(query+filters)}` with a short TTL. The most common searches absorb a huge fraction of the load. Individual product pages are cached separately: `product:v1:{id}`.

The hot keys are trending products on launch day. Cache them aggressively; consider keeping a "popular products" list pinned in memory at the application layer.

Consistency: search is **eventual** (lag of seconds is normal). The product page from the source of truth is strong.

Failure modes worth designing for: indexing lag means newly added products are not searchable for a moment — alert when lag exceeds 60 s. Indexing breaks entirely — fall back to category listing pages until the projection is repaired.

The staff-level move is to refuse one specific anti-pattern: **never use the search index as truth**. It can be rebuilt from the source at any time, and you *will* need to rebuild it — mapping changes, sharding changes, schema additions, version upgrades. The rebuild plan is part of the design: shadow index, validate, atomically switch the alias, drop the old. Treating search as truth makes that plan impossible.

## Worked Example: Rate Limiter Counters

The last example is the case where almost every previous rule is suspended. *"Maximum 100 requests per minute per API key."* Hundreds of thousands of API keys. Sub-millisecond decisions. Slight inaccuracy is acceptable.

Access pattern:

- `CHECK_AND_INC(api_key, ts) → allowed | denied`

Source of truth: **Redis**. This is the case where a cache *is* the truth, because the data is ephemeral and we tolerate small inaccuracies if Redis fails.

The schema is logical:

```
rate_limit:{api_key}:{minute_bucket}    INT (TTL = 2 minutes)
```

Or as a token bucket:

```
rate_limit:{api_key}    HASH {tokens, last_refill_ts}
```

The key is `api_key` plus a time bucket. The bucket choice is the algorithm choice:

- **Fixed window** — simple; suffers a double-spike at the bucket boundary.
- **Sliding window** — smoother; more bookkeeping.
- **Token bucket** — best for burst tolerance; the right default for API rate limits.

Partitioning is by hash on `api_key`. Redis cluster distributes naturally. Co-locate the key with its TTL so the whole record expires together.

Caching is not a concern here — *this is the cache*.

The hot key is the abusive API key generating millions of requests per minute. Mitigations:

- **Local in-process counter** that flushes to Redis every N requests. Small drift acceptable.
- **Deny at the edge** when the counter says blocked — no database call, no application logic.
- **Replicate the rate-limit decision** for the worst offenders across multiple Redis shards. Rare; reserved for the top-N abusers.

Consistency is explicitly **approximate**. We accept ±5 % inaccuracy in exchange for sub-millisecond latency, and we document it.

The failure mode is Redis down. Two choices, and which one is right is a product decision:

- **Fail-open.** Allow traffic, alert. Right for read endpoints, where blocking real users to enforce a soft limit is worse than letting some abuse through.
- **Fail-closed.** Deny traffic. Right for sensitive endpoints — payments, auth, write paths — where allowing unlimited traffic is worse than serving 503s.

The staff-level move here is the one that pre-empts the interviewer's *"is this accurate?"* question. **State the algorithm and the precision you are trading away.** *"Fixed-window with one-minute buckets; we lose ~1 % precision at burst edges, and that is acceptable for this product."* Pretending the rate limit is exact is what marks a junior answer; naming the slop is the staff signal.

The eight worked examples cover most of the access shapes you will see: a point read at scale (URL shortener), a hybrid feed (Twitter), an append plus range scan (Slack), metadata plus blobs (YouTube), strong-consistency money (Payments), strong-consistency contention (Ticketmaster), search projection (Product Search), and cache-as-truth (Rate Limiter). The same loop runs through every one of them; only the answers change.

The remaining material in this article is the toolkit you carry into the design itself — a small set of decision trees for the choices that come up over and over, and a final cheat sheet that compresses the whole loop into something memorable.

## Decision Trees For The Choices That Come Up Every Time

Every design produces a handful of choices that look hard but answer to short trees. Once these are internalized, you stop deliberating and start *picking*. That speed is what frees attention for the parts of the design that actually need thinking.

**SQL or NoSQL?**

```
Multi-row transactions or complex constraints required?
├── Yes → SQL.
└── No → Do queries fit one entity by key, with predictable shape?
        ├── Yes → KV / wide-column / document (NoSQL).
        └── No  → Are queries ad-hoc / analytical?
                  ├── Yes → SQL or a warehouse.
                  └── No  → You probably need both.
```

**Key-value or wide-column?**

```
Need range scans inside a partition (timeline, messages, time-series)?
├── Yes → Wide-column.
└── No  → Pure point lookups?
         ├── Yes → KV.
         └── No  → Wide-column (more flexible).
```

**Cache or materialized view?**

```
Result computed from many sources / heavy join?
├── Yes → Materialized view (durable, projection-backed).
└── No  → Hot point read with tolerable staleness?
         ├── Yes → Cache.
         └── No  → Just hit the database; you do not need either yet.
```

**Search index or database index?**

```
Query is "find rows matching ranked criteria, ordered by relevance"?
├── Yes → Search engine (inverted index).
└── No  → Database index.

Full-text, fuzzy match, faceting, or scoring?
├── Yes → Search engine.
└── No  → Database index.
```

**Event log or mutable table?**

```
Need history, replay, audit, or multiple downstream projections?
├── Yes → Event log as source of truth; mutable tables are projections.
└── No  → Mutable table is fine.

Is the entity inherently a stream of facts (orders, payments, audits)?
├── Yes → Event log + projection.
└── No  → Mutable table.
```

**Object store or database blob?**

```
Blob > ~100 KB? Accessed via HTTP/CDN? Write-once-read-many?
├── Yes → Object store; DB holds the pointer.
└── No  → Inline in DB is OK.
```

**Normalize or denormalize?**

```
Read pattern dominates and the join is on the hot path?
├── Yes → Denormalize. Plan invalidation and repair.
└── No  → Updates frequent or invariants matter? Normalize.
```

These trees are not exhaustive; they are the ones whose answers come up most often. Each one is a place where a thirty-second decision saves an hour of debate.

## What An Interviewer Is Actually Listening For

Once a design is on the whiteboard, the questions that come back are remarkably predictable. They are not testing knowledge of any specific database — they are testing whether you understand the design well enough to *defend it*. A short catalog, with the kind of two-sentence answer that signals you have done this work before.

- **What is the first hot key in this system?** Almost always: a celebrity user, a flagship product, a popular channel, the `today` time bucket, or `tenant_id = null`. Naming it first is the move.
- **Which of your queries becomes cross-partition at scale?** Find one. Acknowledge the scatter-gather cost. Decide whether to live with it or denormalize.
- **What does each index cost you on writes?** Every write to the base table writes to every index. With four GSIs, every write does five IOs. Quantify it.
- **What happens if the cache has stale permission data?** Authorization should not be cached, or must be invalidated on revoke. Best: re-check at the source of truth for every privileged action.
- **How do you migrate this schema online?** Add new column → backfill → dual-write → switch reads → drop old. Each step reversible.
- **After denormalization, what is the source of truth?** One place — usually the normalized table or the event log. The denormalized copy is read-only-from-the-app and rebuilt from the source.
- **How do you repair a failed projection?** Re-consume the event log from a checkpoint, or rebuild from a base table snapshot. The projection must be idempotent.
- **What must be strongly consistent here, exactly?** Name the invariant: *"no two payments share an idem_key,"* *"balance never goes negative,"* *"seat assigned to ≤ 1 buyer."*
- **What if your event consumer is down for 30 minutes?** Lag accumulates. SLO defines acceptable lag. Consumer catches up; projections lag the source of truth but recover.
- **What if you need to add a region tomorrow?** Region must be in the key path. Otherwise: massive resharding.
- **How do you handle a tenant doing 100× normal traffic?** Per-tenant quota; tenant-prefixed partition key localizes blast radius; optionally dedicate capacity.
- **What is the cardinality of your partition key?** Should be high — millions or more. If it is under a thousand, redesign.
- **What is your write amplification?** Quantify it. *"Each tweet causes 1 write to `tweets`, fan-out to ~500 followers' timelines, 1 search doc, 1 event log entry = ~503 writes."*
- **What happens if Redis is wiped?** Cold start: database sees full load. Plan capacity, or warm the cache from a snapshot.
- **How do you delete a user under GDPR?** Hard-delete in OLTP; tombstone or crypto-shred in the event log; cascade to search index, cache, projections, warehouse, backups within the retention SLA.
- **What is your repair job for stale denormalized fields?** Periodic reconciliation: scan source, compare with projection, fix mismatches. Or full rebuild from the event log.
- **How does this design handle a 10× traffic spike?** Identify which component breaks first. Often the hot partition, then the cache, then the projection consumer. Each needs an answer.
- **What is the failure mode if your event log is unavailable?** Writes to the source of truth may still succeed, but projections diverge. Define whether writes block or proceed. Either is valid — name which.
- **Why is this not a transaction across services?** Distributed transactions are operationally expensive. Sagas plus idempotency plus compensating actions are the norm. Name the saga steps.
- **What is the consistency model your users actually experience?** Read-your-writes for own actions, eventual for others' actions, strong only for invariants like money. Be specific.

Notice the through-line: every question is asking the same thing, in different costume. *Do you understand what you just designed, or did you copy a pattern?* The answer is always to **name the invariant, name the mechanism, name the failure mode** — in that order, in two sentences.

## Rapid-Fire Drills

Twenty common modeling problems, in their most compressed form. Each is a sketch, not a full design — enough to fix the pattern in mind. Use them as flash cards.

1. **Pastebin.** `pastes(paste_id PK, content_s3_key, created_at, expires_at, owner_id NULL)`. View counter via sharded `paste_views(paste_id, shard_id, count)`. `paste_id = base62(snowflake)`; partition by hash. DB TTL on `expires_at`.

2. **Geo-nearby restaurants.** `restaurants(restaurant_id PK, name, geohash, lat, lng, ...)` with an index on `geohash` (or S2 cell). Search by geohash prefix.

3. **Inbox / DM.** `messages(PK = conversation_id, SK = (ts, message_id))` with `conversation_id = sorted_concat(user_a, user_b)`. `user_conversations(PK = user_id, SK = last_ts DESC)` for the inbox view.

4. **News-feed reader (RSS).** `subscriptions(user_id PK, feed_id SK)`. `feed_items(feed_id PK, published_at DESC SK)`. `read_state(user_id, item_id, read_at)`. No fan-out; merge on read because N is small.

5. **E-commerce cart.** `carts(user_id PK, item_id SK, qty, added_at)` with TTL. Strong consistency on quantity via CAS on a `version` column.

6. **Hotel booking.** `room_inventory(hotel_id, date, room_type, count)` with transactional decrement. `reservations(reservation_id PK, hotel_id, room_type, check_in, check_out, user_id)`.

7. **IoT sensor metrics.** Wide-column `metrics(PK = (sensor_id, day_bucket), SK = ts, value)`. Roll-ups to `metrics_hourly` and `metrics_daily`. TTL raw at 30 days.

8. **Notification system.** `notifications(notif_id PK, user_id, type, payload, status, scheduled_at)`. `notif_dedupe(user_id, dedupe_key)` UNIQUE. `user_notif_index(user_id PK, scheduled_at DESC SK)`.

9. **Comment threads.** `comments(post_id PK, comment_id SK)` for top-level. Materialized path for subtree queries; `parent_id` for adjacency. Pick encoding by dominant read.

10. **Stock ticker.** Live in Redis `quote:{symbol}`. Historical wide-column `ohlc(PK = (symbol, granularity), SK = ts)`. Strong on exchange writes; eventual for charts.

11. **MFA token store.** `mfa(user_id PK, factor_type SK, secret_encrypted, status, created_at)`. Encrypted at rest with per-tenant keys. Audit table on every read and write.

12. **URL crawler queue.** `urls(url_hash PK, status, last_crawled_at, next_due_at)` with `url_hash = sha256(url)`. Index on `next_due_at`. Per-host rate limit via Redis.

13. **Multiplayer match state.** Live state in Redis `match:{match_id}`. Summary `matches(match_id PK, players[], outcome, started_at, ended_at)` to durable store on completion. Tick log to event stream for replays.

14. **Subscription billing.** `subscriptions(sub_id PK, customer_id, plan_id, status, current_period_end)`. `invoices(invoice_id PK, customer_id, period_start, period_end, amount, status)` with `UNIQUE(customer_id, period_start)`. Ledger pattern for the money entries.

15. **Feature flags.** `flags(tenant_id, flag_name) PK, default, rules JSON`. `flag_overrides(tenant_id, user_id, flag_name) PK, value`. Cache key includes a `rev` so config changes invalidate cleanly.

16. **Photo album sharing.** `albums(album_id PK, owner_id, ...)`, `photos(album_id PK, photo_id SK, s3_key)`, `album_shares(album_id, principal_id, role)`. Bytes in S3, thumbnails as separate keys. Authorize every access.

17. **Job scheduler (cron at scale).** `jobs(job_id PK, owner_id, schedule, payload, next_run_at)`. Hot dispatch table: `job_runs_due(PK = minute_bucket, SK = job_id)` so the scheduler scans one bucket per minute.

18. **Audit log.** Append-only `audit(PK = (tenant_id, day_bucket), SK = (ts, audit_id))`. GSIs on `actor_id` and `resource_id` for *"who touched X?"*. Long retention; cold-tier after 90 days.

19. **Search history.** `search_history(user_id PK, query_hash SK, last_searched_at)`. Upsert on each search. List by `last_searched_at DESC`. Small Redis zset per user works too.

20. **Distributed lock service.** Logical KV `lock:{resource} → {owner, lease_until}`. Acquire via CAS (set if not exists). Heartbeat to extend the lease. **Fencing token** returned with each acquisition so out-of-order writes from a previously-expired holder are rejected.

Each of these collapses to a single sentence in an interview, and the sentence is always the same shape: *"PK is X, SK is Y, partition by Z, index on W for pattern P, hot key is V, consistency is C."* Practice them until that sentence falls out automatically.

## The Cheat Sheet

The full loop, compressed to the page you carry into the interview:

```
THE LOOP
  entities → access patterns → invariants → R/W class → SoT
  → PK → indexes → partition → sort → hot keys → denorm
  → cache → consistency → retention/migration

KEYS
  Internal: ULID/Snowflake (sortable, distributed)
  Public:   short opaque ID, mapped via unique index
  Composite: (tenant_id, resource_id) almost always
  Partition: high cardinality, no skew, locality for hot reads

STORAGE BY SHAPE
  Point R/W by key, simple shapes              → KV
  Append + range inside partition              → Wide-column
  Multi-row txn / constraints / joins          → SQL
  Per-entity flexible nested doc               → Document
  Full-text + facets + ranking                 → Search (projection!)
  Many-hop traversal                           → Graph
  Large blobs                                  → Object store (DB holds pointer)
  Ephemeral, sub-ms                            → Cache (NOT truth)
  Replayable propagation, audit                → Event log

CACHE — answer all 6
  what / who writes / who invalidates / staleness / miss / down

CONSISTENCY — pick per pattern
  Strong:    money, uniqueness, reservations, revokes
  RYW:       your own actions
  Eventual:  others' actions, search, feeds
  Approx:    counters, trending, leaderboards

HOT KEY PLAYBOOK
  Identify (celebrity, today, null, top-100)
  Mitigate: salt the key, sub-shard, time-bucket,
            fan-out on write vs read, dedicated capacity,
            CDN/edge cache, per-tenant quota

DENORM RULES
  Read pattern dominates? + staleness tolerable? → denorm
  Always: 1 source of truth + repair job + invalidation path

EVERY HOT TABLE NEEDS
  partition key with good cardinality, no skew
  sort key with tie-breaker
  index per access pattern, no more
  TTL or retention plan
  online migration plan

THINGS YOU MUST NAME OUT LOUD
  source of truth per fact
  primary key + reasoning
  partition key + cardinality
  hot key + mitigation
  cache key + TTL + invalidation
  one invariant + how it's enforced
  one failure mode + degradation path
  one migration path
```

## The Thing The Interviewer Is Actually Grading

One final piece of judgment to leave with.

The interviewer is not grading your knowledge of databases. They have read the same blog posts you have, and the brand names that sound impressive on a whiteboard impress no one with five years of experience watching candidates choose Cassandra for problems Postgres solves in twenty lines.

What they are grading is whether you can **reason about a system you have never seen before** by starting from access patterns, naming invariants, and making tradeoffs explicit. Every follow-up question is the same question wearing different clothes: *do you understand what you just designed, or did you copy a pattern?*

Memorize the loop, not the answers. The loop runs the same way on a URL shortener, a chat app, a payment processor, a ticketing system, and the thing your interviewer just invented on the spot. Walk it slowly. Name the source of truth. Name the partition key. Name the hot key before they ask. Name the consistency level per pattern. Name the failure mode and the recovery path.

The article ends here, but the discipline does not. The next system you design is the practice.












