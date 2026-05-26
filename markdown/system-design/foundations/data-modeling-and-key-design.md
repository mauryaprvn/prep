# Data Modeling and Key Design — A Staff-Level Lesson

This lesson is long on purpose. Read it linearly the first time, then use sections 16–20 as your interview kit.

---

## 1. Mental Model — Why Data Modeling Is The Center

Almost every system design failure I've seen at staff-level interviews is a **data modeling failure dressed up as a scaling failure**. People say "shard it" or "cache it" before they can answer: *what is the key, and what is the query?*

The pipeline you must internalize:

```
Product requirements
       │
       ▼
Access patterns  (read shapes + write shapes + their frequencies)
       │
       ▼
Entities & invariants  (what must always be true)
       │
       ▼
Source of truth  (who owns each fact)
       │
       ▼
Keys (primary, partition, sort)
       │
       ▼
Indexes + denormalization + caches  (derived from access patterns)
       │
       ▼
Consistency + retention + migration
       │
       ▼
Services, queues, scaling
```

The arrows only flow downward. If you start from "I'll use Cassandra and Redis," you're solving the wrong problem.

| Concept | Detail |
|---|---|
| **Definition** | Data modeling is the act of translating product behavior into key-addressable storage shapes. |
| **Example** | "Show a user's last 50 messages in a channel" → `(channel_id, ts DESC)` key shape. |
| **When to use** | Always, before any architecture diagram. |
| **Common mistake** | Picking a database before listing access patterns. |
| **Interview signal** | You name 5 access patterns before naming any database. |

---

## 2. The Core Loop — 14 Steps You Run Every Time

Run this loop in order. It works for URL shorteners, Slack, Stripe, and Ticketmaster. Same loop.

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

**Interview tip:** When you get stuck mid-design, name the step you're on. ("I'm on step 8 — picking a partition key for `messages`.") This signals discipline.

---

## 3. Access Pattern First — Extracting Queries From Requirements

An **access pattern** is a sentence of the form: *"Given X, return Y, ordered by Z, with consistency C and latency L."* Until you can write the sentence, you can't pick a key.

Practice translation table:

| Requirement (English) | Access pattern (engineer) | Implied key shape |
|---|---|---|
| Get a user's profile | `GET user by user_id` | PK = `user_id` |
| List posts by a user | `GET posts WHERE author_id = ? ORDER BY created_at DESC LIMIT N` | PK = `author_id`, SK = `created_at DESC` |
| Home feed | `GET top-N posts visible to viewer_id, ranked` | precomputed `feed[viewer_id]` list |
| Send message to channel | `APPEND (channel_id, ts, msg)` | PK = `channel_id`, SK = `ts` |
| Fetch messages after cursor | `GET WHERE channel_id=? AND ts > cursor LIMIT N` | same PK/SK; cursor = last `ts` |
| Reserve inventory | `DECREMENT stock[sku] IF stock ≥ qty` | atomic CAS on `sku` |
| Get payment by idempotency key | `GET payment WHERE idem_key = ?` | unique index on `idem_key` |
| Fetch video metadata | `GET video by video_id` | PK = `video_id`; blob in object store |
| Search products by keyword + filters | `SEARCH text + facets` | inverted index (search engine) |
| Count views per video | `INCR counter[video_id]` (eventual) | sharded counter |

Three discipline rules:

1. **No pattern → no index.** Every index must point at a pattern. Speculative indexes rot.
2. **Quantify each pattern.** Read QPS, write QPS, payload size, latency budget. "List posts by user" at 100 QPS is different from 1M QPS.
3. **One pattern can require one store.** Search-with-filters does not belong in your primary OLTP store.

| Concept | Detail |
|---|---|
| **Definition** | An access pattern is the *operation contract* the data layer must satisfy. |
| **Example** | `read: messages by (channel_id, ts > cursor), p99 < 50ms, ~10k QPS`. |
| **When to use** | Step 2 of every design. |
| **Common mistake** | Listing entities but not queries. Entities don't tell you about keys. |
| **Interview signal** | You distinguish "list" from "get by id" and quantify both. |

---

## 4. Entity And Relationship Modeling

The shape of the relationship dictates the shape of the key.

### One-to-one

`user ←→ user_profile`. Two tables only if you have a real reason (different write frequency, different access control, different lifecycle). Otherwise inline.

### One-to-many

`user → posts`. Two patterns:
- **Reference**: `posts.author_id = user_id` (normalized; good if posts are queried independently).
- **Embed**: `user.recent_posts = [post1, post2]` (denormalized; good for "get user with N latest posts" hot path).

### Many-to-many

`user ↔ user (follow)`, `user ↔ org`. You need a **join entity**:

```
follows (
  follower_id,   -- PK part 1
  followee_id,   -- PK part 2
  created_at
)
```

Critical: you almost always need **two indexes** — "who do I follow" and "who follows me." Same entity, two access patterns, two key orderings.

### Hierarchical (trees, threads, org charts)

Three encodings:
- **Adjacency list**: `parent_id` column. Simple writes; deep reads = N round trips.
- **Materialized path**: store `/root/a/b/c` as a string. Fast subtree scans (prefix query). Painful moves.
- **Closure table**: row per ancestor-descendant pair. Fast queries; O(depth) writes.

| Encoding | Read subtree | Move node | Insert leaf |
|---|---|---|---|
| Adjacency list | slow | cheap | cheap |
| Path | fast (prefix) | expensive | cheap |
| Closure | fast | expensive | expensive |

### Time-series

Always **partition by entity + time bucket**, sort by time. Example: metrics `(metric_id, hour_bucket)` PK, `(ts)` SK. Time buckets bound partition size.

### Immutable events vs mutable state

Decide per entity:
- **Event log**: append-only. `orders_events(order_id, seq, type, payload)`. Replayable, auditable.
- **Mutable state**: current snapshot. `orders(order_id, status, total, …)`. Cheap reads.

Common pattern: both. Events are source of truth; state is a projection.

### Large blobs + metadata

Never store blobs in your OLTP DB. Pattern:
- Metadata row in DB: `video_id, owner_id, title, s3_key, status, ...`
- Bytes in object store: `s3://bucket/videos/{video_id}/master.mp4`

The DB key (`video_id`) is part of the object-store key. That's the bridge.

### Counters and aggregates

Counters are not normal columns. Hot counter on a single row = lock contention. Use:
- **Sharded counter**: `views(video_id, shard_id, count)`; sum on read.
- **Approximate counter** (HyperLogLog) when ±2% is fine.
- **Stream + tumbling window** (`views_per_minute`) when you need both real-time and historical.

### Permissions / relationship graphs

Two layers:
- **Authorization data model**: who has what role on what resource. Often a (subject, relation, object) triple, à la Google Zanzibar.
- **Resource data model**: the actual resource.

Keep them separate. Joining permissions into your resource model causes nightmares when permissions change semantics.

---

## 5. Storage Choice By Access Pattern

Don't memorize products; memorize **access shapes**.

| Store | Best at | Bad at | Access pattern fit | Should not be used for | Good as SoT? |
|---|---|---|---|---|---|
| **Relational (Postgres/MySQL)** | Multi-row transactions, complex joins, constraints | Full-text search, huge fan-out reads | OLTP, normalized entities, financial invariants | Search, time-series at scale, blob storage | Yes |
| **Key-value (DynamoDB, Redis-as-DB)** | Single-key point reads/writes at scale | Ad-hoc queries, joins | "Get/put by ID," session, idempotency | Reporting, multi-entity transactions | Yes if patterns are simple |
| **Wide-column (Cassandra, Bigtable, ScyllaDB)** | High-throughput append + range scan on a partition | Random updates, transactions | Time-series, feeds, messages | Anything needing strong cross-partition consistency | Yes for append-heavy |
| **Document (Mongo, Firestore)** | Schema-flexible nested objects per entity | Cross-document transactions, joins | Per-entity rich docs, varying shape | Heavy relational integrity | Sometimes |
| **Search index (Elasticsearch, OpenSearch)** | Full-text, faceted filtering, ranking | Source of truth, real-time consistency | "Search by keyword + filters + sort" | The system's only copy of data | **No.** Projection only. |
| **Graph (Neo4j, Neptune)** | Traversal queries, "shortest path," 3+ hop joins | Aggregates, billions of edges | Social graph traversal, fraud rings | Bulk analytics | Sometimes; often a projection of an event log |
| **Object store (S3, GCS)** | Cheap, durable, parallel reads of large blobs | Low-latency random updates, queries on content | Videos, images, backups, parquet | Anything needing < 50ms reads of small records | Yes for blobs |
| **Cache (Redis, Memcached)** | Sub-ms lookups, ephemeral state | Durability, source-of-truth claims | Hot reads, rate limits, leaderboards | Anything that must survive a flush | **No** (with rare exceptions) |
| **Event log (Kafka, Kinesis)** | Ordered, durable, replayable streams | Random reads, ad-hoc queries | Cross-service propagation, CDC, audit | Synchronous point reads | Yes for events |

Reading guide: in a real system you usually have **3–5 of these together**: one OLTP (truth), one search (projection), one cache (hot reads), one object store (blobs), one event log (propagation).

| Concept | Detail |
|---|---|
| **Definition** | A storage choice is a commitment about what access shapes are fast and what shapes are slow. |
| **Example** | Cassandra for `messages by (channel_id, ts)` is fast; the same Cassandra is slow for "messages mentioning @alice." |
| **When to use** | Match each access pattern to the cheapest store that satisfies it. |
| **Common mistake** | Forcing all access patterns into one store. |
| **Interview signal** | You say "X is the source of truth; Y is a projection for pattern P." |

---

## 6. Primary Key Design

### 6.0 Key Vocabulary (pin these down before going further)

Three terms get conflated constantly in interviews. Define each one out loud.

**Primary key (PK).** The one identifier that names a row uniquely and forever. Every table/collection has exactly one PK. The database itself enforces it: not null, not duplicated. If you change the PK, you've created a new row. *Example*: `user_id = 01HQ...` for the `users` table.

**Secondary key (a.k.a. secondary index, alternate key).** Any *additional* way to find a row that isn't the primary key. It's a lookup path, not an identity. May or may not be unique. Built on top of the table; can be dropped and rebuilt without losing data. *Example*: an index on `users.email` so `WHERE email=?` is fast. The PK is still `user_id`; email is just another route to the same row.

**Composite key.** A key (primary *or* secondary) made of **two or more columns combined**, where the *combination* is unique, not the individual parts. *Example*: `PRIMARY KEY (tenant_id, resource_id)` — many tenants share the same `resource_id` value, but `(tenant, resource)` together is unique.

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
   └── unique:           UNIQUE INDEX (email)               ← enforces uniqueness
                                                              without being the PK
```

### How they're represented across databases

The vocabulary varies more than the concepts. Same idea, different syntax.

| Database | Primary key | Secondary key | Composite key |
|---|---|---|---|
| **PostgreSQL / MySQL** | `PRIMARY KEY (id)` — one per table | `CREATE INDEX`, `CREATE UNIQUE INDEX` | `PRIMARY KEY (a, b)` or `INDEX (a, b)` |
| **DynamoDB** | "Partition key" alone, or "partition key + sort key" together = PK | **GSI** (Global Secondary Index, own partitioning) and **LSI** (Local Secondary Index, same partition as base) | PK *is* composite when you define both partition + sort key |
| **Cassandra / ScyllaDB** | `PRIMARY KEY (partition_key, clustering_cols...)` | Secondary index (limited; usually build a second table) | `PRIMARY KEY ((a, b), c, d)` — `(a,b)` is composite partition key, `c,d` are clustering |
| **MongoDB** | `_id` (auto-generated `ObjectId` unless you set it) | `db.coll.createIndex({field: 1})` | Compound index: `createIndex({a: 1, b: -1})` |
| **Redis** | The key string itself (`user:123`) | No native concept; emulate with extra keys or RediSearch | Compose into the key string: `user:{tenant}:{id}` |
| **Bigtable / HBase** | Row key (a single string/byte array) | None native; build a second table or use a CDC projection | Compose into the row key: `tenant#user#ts` |
| **Elasticsearch / OpenSearch** | `_id` of the document | Every field is indexed by default; no "secondary key" concept | Multi-field queries; not really "keys" |
| **S3 / GCS (object store)** | Object key (the full path-like string) | None — list by prefix only | Composed via key path: `videos/{video_id}/{rendition}.mp4` |
| **Spanner / CockroachDB** | `PRIMARY KEY (...)` | `CREATE INDEX`, including interleaved | `PRIMARY KEY (a, b)`; interleaving uses leading prefix |

Three subtle traps worth naming:

1. **DynamoDB's "primary key" is often composite.** When people say "the PK is `user_id`" they may mean just the partition key. The full PK in DynamoDB is `(partition_key, sort_key)` if sort key exists. Items with the same partition key but different sort keys are *different rows*.
2. **Cassandra's `PRIMARY KEY` syntax has two parentheses.** `PRIMARY KEY ((a, b), c)` — the outer `(a, b)` is the composite partition key (decides which node holds the row), `c` is the clustering column (decides ordering inside the partition). Beginners write `PRIMARY KEY (a, b, c)` and accidentally make only `a` the partition key.
3. **A "secondary index" in DynamoDB or Cassandra is much more expensive than in Postgres.** In an SQL DB it's a B-tree inside the same shard. In a distributed KV/wide-column store, a GSI is essentially a *second copy of the table* partitioned differently, with its own write cost and (often) eventual consistency. Treat it as a projection, not free.

| Concept | Detail |
|---|---|
| **Definition** | PK = identity. SK = lookup path. Composite = multi-column version of either. |
| **Example** | `payments` has PK=`payment_id`, unique SK on `idem_key`, and `LIST by customer` uses a composite index `(customer_id, created_at)`. |
| **When to use** | PK always. SK when an access pattern requires non-PK lookup. Composite when uniqueness or query order spans more than one column. |
| **Common mistake** | Calling a non-unique index a "key"; assuming a Dynamo GSI is free; conflating partition key with primary key in Cassandra. |
| **Interview signal** | You distinguish identity from lookup path, and name the write/storage cost of each secondary index. |

---

### Natural vs synthetic

- **Natural key**: derived from data (email, ISBN, slug). Pro: meaningful. Con: changes break references; uniqueness assumed but rarely true.
- **Synthetic key**: opaque ID generated by you (UUID, Snowflake, auto-increment). Pro: stable, opaque, no leakage. Default to this.

Rule: **synthetic PKs internally; natural keys live as columns with unique indexes** (for lookup), not as primary keys.

### ID schemes compared

```
                  Sortable    Distributed     Predictable     Size
Auto-increment    yes         NO (central)    YES (bad)       8B
UUIDv4            no          yes             no              16B
UUIDv7 / ULID     yes         yes             no              16B
Snowflake (64b)   yes         yes             partial         8B
KSUID             yes         yes             no              20B
```

- **Auto-increment**: fine for single primary, fatal for sharded systems. Also leaks volume ("there are ~5M users").
- **UUIDv4**: random, distributed, but bad for index locality (B-trees fragment on random inserts).
- **UUIDv7 / ULID / Snowflake**: time-prefixed, sortable, distributed. **Modern default.**
- **Snowflake** packs `(timestamp || worker_id || seq)` into 64 bits. Sortable and small.

### Composite keys

A composite PK like `(tenant_id, resource_id)` does three things at once: ensures uniqueness inside a tenant, supports "list by tenant" range scans, and makes sharding by tenant trivial. Use them liberally.

### Public ID vs internal ID

- **Internal ID**: integer or snowflake, used in foreign keys and indexes.
- **Public ID**: short opaque base62 string shown to users (`abc123xyz`).

Map between them with a unique index. This protects you from leaking volume, enumeration, and lets you change internal representation later.

### Security note on predictable IDs

If your URL is `/orders/1042`, anyone can type `/orders/1043`. Two fixes:
- Authorize every read against the requesting user (always do this).
- Use unguessable IDs (UUIDv7, ULID) so enumeration is impractical even if authorization has a bug. Defense in depth.

| Concept | Detail |
|---|---|
| **Definition** | The primary key identifies one logical row uniquely and forever. |
| **Example** | `posts(post_id ULID PK, author_id, …)`. |
| **When to use** | Always. Every entity has a PK. |
| **Common mistake** | Using email as PK; using auto-increment in a sharded system. |
| **Interview signal** | You distinguish internal vs public ID and pick a time-ordered scheme with reasoning. |

---

## 7. Partition Key Design — Where Scalability Lives

The partition key is **the single most important decision** in a large system. It determines:
1. Where each row lives.
2. Which queries are single-partition (fast) and which are scatter-gather (slow).
3. Where your hot spots will appear.

### The two forces

```
                READ LOCALITY                       WRITE DISTRIBUTION
                "I want my data
                 close together"                    "I want load spread evenly"

   coarse PK    ───────────────●─────────────       ●──────────────────────  fine PK
   (e.g.        good range scans                    bad scans, no hotspots
   user_id)     hot user → hotspot                  (e.g. (user_id, hour))
```

A good partition key balances both. Tradeoffs are explicit:

| Property | What to check |
|---|---|
| **Cardinality** | Are there enough distinct values? `country` has ~200 → terrible. `user_id` has millions → great. |
| **Skew** | Is one value 50% of traffic? Justin Bieber, the support@company.com user, the `null` tenant. |
| **Write distribution** | Will writes spread across the cluster? |
| **Read locality** | Does my common query fit one partition? |
| **Cross-partition queries** | How many do I need? Each one = scatter-gather. |

### Hot partition mitigations

A. **Salting / hash prefix**: append `hash(x) % N` to the key.
- Before: `PK = celebrity_id` → all writes to one node.
- After: `PK = (celebrity_id, bucket)` where `bucket = hash(post_id) % 16`.
- **Cost**: reads now must query all 16 buckets and merge. **Use only when reads can tolerate it.**

B. **Time-bucketing**: include `hour_bucket` or `day_bucket` in the PK. Bounds partition size and spreads load over time.

C. **Composite partition key**: `(tenant_id, user_id)` distributes per-tenant load across many partitions.

D. **Write-side fan-out**: instead of "everyone reads celebrity's feed," push posts into each follower's inbox. The hot read becomes many cool writes.

### Tenant isolation

Multi-tenant systems should make `tenant_id` the leading partition key component. Three benefits:
- Per-tenant locality (one tenant's data is co-located).
- Authorization invariant (all queries filter by `tenant_id`).
- Migration unit (move one tenant without touching others).

### Regional locality

`region_id` as a key prefix lets you route to the right region and keeps data residency simple. Pattern: `(region, tenant_id, resource_id)`.

| Concept | Detail |
|---|---|
| **Definition** | The partition key decides which physical shard owns a row. |
| **Example** | `messages` partitioned by `channel_id`; one channel = one partition. |
| **When to use** | Every distributed store. |
| **Common mistake** | Choosing `created_at` as partition key (everyone writes to "today"). |
| **Interview signal** | You name the hot key *before* the interviewer does. |

---

## 8. Sort Key And Query Shape

Inside a partition, the sort key orders rows. It controls range scans, pagination, and time queries.

### Recent-first feeds

Two equivalent patterns:
- Sort by `ts` ascending, query `ORDER BY ts DESC LIMIT N`.
- Sort by `(MAX_TS - ts)` ascending — "reverse timestamp." Lets the latest row always be the first key.

### Cursor pagination

Never use offset for large lists; offset re-scans skipped rows. Use a cursor that encodes `(ts, id)`:

```sql
SELECT * FROM messages
WHERE channel_id = ?
  AND (ts, message_id) < (cursor_ts, cursor_id)
ORDER BY ts DESC, message_id DESC
LIMIT 50;
```

The `(ts, message_id)` tie-breaker is critical: when two messages share `ts`, you must still produce a stable order or pagination skips/duplicates rows.

### Compound sort keys

`SK = (status, priority, due_at)` lets you ask "open tickets by priority, then due date" in one scan. The ordering only works if you query the prefix in order — you can't jump to "due_at" without filtering `status` first.

### Time-range queries

`PK = (sensor_id), SK = ts` makes `WHERE sensor_id=? AND ts BETWEEN a AND b` a single range read. Beautiful.

### Prefix queries

If your SK is a string like `/team/eng/proj/widget`, you can scan all `/team/eng/*`. Useful for hierarchical/file-tree resources.

| Concept | Detail |
|---|---|
| **Definition** | The sort key orders items inside a partition for range access. |
| **Example** | `messages(PK=channel_id, SK=(ts, message_id))`. |
| **When to use** | Whenever you need ordering, ranges, or pagination. |
| **Common mistake** | Forgetting the tie-breaker; using offset pagination. |
| **Interview signal** | You write a cursor query with a composite SK on the whiteboard. |

---

## 9. Secondary Indexes

An index is a **projection of the table organized for a different access pattern**. It has a cost: every write to the base table writes to every index.

### Types

| Index | Lives on | Scope | Cost |
|---|---|---|---|
| **Local secondary (LSI)** | Same partition as base | Inside one partition | Cheap; same consistency as base |
| **Global secondary (GSI)** | Separate partitioning | Cross-partition | Eventual consistency typical; extra storage |
| **Covering index** | Stores extra columns | Avoids base-table lookup | Faster reads; more storage |
| **Inverted index** | Term → doc list | Search | Built async; not source of truth |
| **Filtered / partial** | Only matching rows | Niche queries | Cheap if selective |

### Rules

1. **Every index must serve a listed access pattern.** No speculative indexes.
2. **Index ≠ source of truth.** It's a projection. You can drop and rebuild it (and you sometimes will).
3. **Write amplification = number of indexes that the write touches.** 5 indexes on a hot table = 5x the write IO. This is a real budget.
4. **Backfill is hard.** Adding an index to a 10TB table requires either online migration or a derived projection.
5. **Stale indexes** can serve incorrect data after schema changes; verify the index reflects the latest column on rebuild.

### Inverted index intuition

For text search, you don't index rows by ID; you index *tokens* to lists of doc IDs.

```
"laptop"  → [doc_42, doc_88, doc_103]
"red"     → [doc_42, doc_91]
query "red laptop" → intersect → [doc_42]
```

This is why search engines aren't B-trees. Different access shape, different structure.

| Concept | Detail |
|---|---|
| **Definition** | An index reorganizes data for a non-PK access pattern. |
| **Example** | GSI on `payments.idem_key` to dedupe requests. |
| **When to use** | Once an access pattern shows up at scale. |
| **Common mistake** | Adding indexes "to be safe," doubling write cost. |
| **Interview signal** | You name the access pattern an index serves and acknowledge the write cost. |

---

## 10. Denormalization — A Read Optimization, Not Sloppiness

Normalization minimizes duplication. Denormalization **deliberately duplicates** to make a read pattern fast. It's not laziness; it's a design choice with a maintenance cost.

### Common denorm patterns

| Pattern | Example | Why |
|---|---|---|
| **Embed display fields** | `comment.author_name`, `comment.author_avatar` | Avoid join on every render |
| **Materialized view** | `user_stats(user_id, post_count, follower_count)` | Aggregate kept current via stream |
| **Precomputed timeline** | `home_feed(viewer_id, post_id, score)` | Fan-out on write makes read O(1) |
| **Read model** (CQRS) | Order summary view distinct from order write model | Different shape from write side |
| **Reverse index row** | `followers(user_id, follower_id)` *and* `following(user_id, followee_id)` | Both directions needed |

### Costs you must name

- **Staleness**: when the author renames themselves, `comment.author_name` lies until repaired.
- **Repair jobs**: you need a background job that rebuilds projections when they drift.
- **Event-driven projections**: changes to the source of truth emit events; projections consume them. Now you have a streaming dependency.
- **Two sources of truth pitfall**: if both `users.name` and `comments.author_name` are written independently, you have a bug. Only one is truth; the other is a copy.

### When normalization wins

- Updates are frequent and reads are rare.
- Strong consistency required across the copies.
- Storage cost matters more than read latency.
- The "join" is small (e.g., 1:1 fetch of metadata by ID).

| Concept | Detail |
|---|---|
| **Definition** | Storing the same fact in two places to make one read pattern cheap. |
| **Example** | Storing `author_name` on each comment to avoid joining `users` on render. |
| **When to use** | Read pattern dominates and staleness is tolerable. |
| **Common mistake** | Denormalizing without a repair mechanism. |
| **Interview signal** | You name the source of truth and the repair path simultaneously. |

---

## 11. Caching And Key Design

A cache is a **read optimization with a consistency liability**. Treat the key as a first-class design artifact.

### Cache key conventions

```
object:<entity>:v<version>:<id>          → user:v3:123
list:<scope>:<query-sig>                 → feed:user:123:p1
neg:<entity>:<id>                        → neg:user:99999    (negative cache)
tenant:<tenant_id>:<rest>                → tenant:acme:user:v3:123
```

Always include:
- **Entity type** (`user`, `feed`).
- **Schema version** (`v3`) so deploys can invalidate cleanly with no manual flush.
- **Scope** (tenant_id) if multi-tenant — prevents leaks across tenants.

### For every cache, answer these 6 questions

1. **What is cached?** Object? List? Computed result?
2. **Who writes it?** Read-through? Write-through? Async builder?
3. **Who invalidates it?** Time? Event? Explicit on write?
4. **How stale can it be?** Bound the staleness in seconds.
5. **What happens on miss?** Recompute from where? Latency?
6. **What happens if cache is down?** Graceful degradation? Cascade failure?

If you can't answer all six, your cache is going to hurt you in production.

### Patterns

- **Read-through with TTL**: simple. Miss → load from DB → set with TTL → return. Risk: stampede.
- **Cache-aside**: app fills cache. Same pattern, app-controlled.
- **Write-through**: every write hits cache and DB. Strong but slow.
- **Write-behind**: write to cache, flush to DB later. Fast but risky.
- **Stale-while-revalidate**: serve stale, async refresh. Great for hot data with loose consistency.

### Stampede protection

When a hot key expires, 10k requests hammer the DB. Mitigations:
- **Singleflight / request coalescing**: only one rebuild in flight per key.
- **Soft TTL**: refresh in background before hard expiry.
- **Jitter on TTLs**: spread expiries so 10k keys don't all expire at once.

### Negative caching

If `GET /users/{id}` for missing IDs is common (scrapers, broken clients), cache the "not found" result with a short TTL. Otherwise every miss is a DB hit.

| Concept | Detail |
|---|---|
| **Definition** | A fast, lossy projection of the source of truth, addressable by key. |
| **Example** | `user:v3:123 → {name, avatar}` with 5-minute TTL, refreshed on user-update event. |
| **When to use** | Read latency dominates and bounded staleness is acceptable. |
| **Common mistake** | Treating cache as truth; no invalidation plan; no stampede guard. |
| **Interview signal** | You write cache keys with version + scope and bound staleness explicitly. |

---

## 12. Consistency And Invariants

Consistency is not a global setting; it's a **per-access-pattern decision**.

```
Spectrum of guarantees

  strong         linearizable          serializable txn
   ▲             read-your-writes      session consistency
   │             bounded staleness     monotonic reads
   │             eventual              best-effort
   ▼
  weak / approximate
```

### Where strong consistency is mandatory

| Use case | Why |
|---|---|
| **Uniqueness** (email, idempotency_key) | Two writers must not both succeed |
| **Money / balance** | Double-debit is unacceptable |
| **Inventory reservation** | Seat 12A goes to exactly one buyer |
| **Permission grant/revoke at boundary** | Revoke must actually revoke |

### Tools

- **Unique constraint / unique index**: cheapest mechanism. Use whenever applicable.
- **Idempotency key**: client-generated key stored with the result. Re-runs return cached result.
- **Optimistic locking**: row has a `version` column; update `WHERE version = ?`. Reject if mismatched.
- **Compare-and-swap (CAS)**: atomic primitive for single-key state.
- **Transactions**: multi-row atomicity inside one DB.
- **Reservations + TTL**: hold a resource for N seconds; auto-release on timeout (seat booking).
- **Ledger**: append-only entries; balance is a derived projection. Never update a balance directly.
- **Reconciliation jobs**: detect drift between projections and source of truth; alert or repair.

### Exact vs approximate

Some things must be exact (money, votes once counted). Others can be approximate (view counts, trending lists, leaderboards beyond top-100). Picking "approximate" unlocks huge scaling wins (sharded counters, HyperLogLog, Count-Min Sketch). State the choice explicitly.

| Concept | Detail |
|---|---|
| **Definition** | Consistency = the contract about what a reader sees relative to recent writes. |
| **Example** | "Payment status is read-after-write consistent for the payer; eventual for analytics." |
| **When to use** | Pick per access pattern. |
| **Common mistake** | "Everything is strongly consistent" — too expensive. Or "everything eventual" — wrong. |
| **Interview signal** | You scope consistency to one pattern and justify it. |

---

## 13. Time, Retention, And Lifecycle

Most schemas live for years. Time and lifecycle are part of the schema.

### Three timestamps

- **`created_at`**: when the row was inserted. Database time.
- **`updated_at`**: when the row last changed. Triggered.
- **`event_time`**: when the real-world thing happened. May lag the others.

Use event_time for time-series and analytics. Use created_at for debugging. They are different.

### TTL

- DB-level TTL (DynamoDB, Cassandra, Redis): row vanishes after timestamp.
- App-level TTL: background sweep job.
- Object-store lifecycle: S3 transitions to cold tier and eventually deletes.

### Soft vs hard delete

| | Soft delete (`deleted_at`) | Hard delete |
|---|---|---|
| Reversible | Yes (within retention) | No |
| Index impact | Filter out in every query | Clean |
| GDPR | Insufficient on its own | Required eventually |
| Audit | Preserves history | Loses it |

Common production pattern: **soft delete for N days, then hard delete via background job + emit "deleted" event to downstream projections.**

### GDPR / Right-to-be-forgotten

You need a deletion plan **across all stores**. PII in your OLTP, search index, cache, event log, backups, and analytics warehouse all need a deletion path. The hardest one is usually the event log (immutable by design). Strategies: encrypt PII per-user and delete the key (crypto-shredding), or set short retention on PII topics.

### Schema evolution

- **Additive changes** (new nullable column) are easy.
- **Renames** are not safe online; instead add a new column, dual-write, backfill, switch reads, drop old.
- **Type changes**: same dual-write strategy.
- **Online migrations** require: version markers, dual-read / dual-write, backfill, validation, switchover, cleanup. Plan all six.

| Concept | Detail |
|---|---|
| **Definition** | Lifecycle decisions are part of the data model. |
| **Example** | `messages` retained 90 days hot, archived to S3 after, deletable on request. |
| **When to use** | Always. State retention even if "indefinite." |
| **Common mistake** | Forgetting deletes propagate to projections and the event log. |
| **Interview signal** | You name the migration pattern (dual-write + backfill + switch). |

---

## 14. Multi-Tenancy And Security

### Tenant_id is part of every key

- Composite PK: `(tenant_id, resource_id)`.
- Partition key prefix: forces per-tenant locality.
- Authorization invariant: every query has `WHERE tenant_id = $current_tenant`. Enforce at a data-access layer, not per-route.

### Shared table vs isolated DB

| Approach | Pro | Con | When |
|---|---|---|---|
| **Shared table** | Cheap, easy ops | Noisy neighbor, blast radius | Many small tenants, SaaS |
| **Shared DB / schema per tenant** | Some isolation, still one engine | More migrations | Mid-size enterprise |
| **DB per tenant** | Hard isolation, per-region | Expensive ops at scale | Compliance-heavy, large tenants |

Often you mix: shared for free tier, isolated for enterprise.

### Noisy tenant

One tenant suddenly does 100× normal traffic and starves everyone. Mitigations: per-tenant quotas / rate limits, partition key includes tenant so impact is localized to their shard, optionally route big tenants to dedicated capacity.

### Data residency

If EU users must stay in EU, region must be in the key path: `(region, tenant, ...)`. Cross-region foreign keys are a code smell.

### Avoiding ID enumeration

- Use unguessable IDs (ULID/UUID).
- Authorize every read.
- Never return "user not found" vs "not authorized" with different timings — that leaks existence.

### Auditability

Sensitive writes need an audit log: who, what, when, before/after. Audit log is its own table/topic, append-only, separately retained.

| Concept | Detail |
|---|---|
| **Definition** | Multi-tenancy = a data model where every row is owned by exactly one tenant, enforced at the key level. |
| **Example** | `PK = (tenant_id, doc_id)`; can never read another tenant's row without an explicit cross-tenant API. |
| **When to use** | Any SaaS. |
| **Common mistake** | Tenant_id as a filter column, not a key prefix → leaks possible if a bug forgets the filter. |
| **Interview signal** | You make `tenant_id` part of the key, not just the query. |

---

## 15. Worked Examples

For each system: **requirements → access patterns → source of truth → schema → keys → indexes → partitioning → caching → hot keys → consistency → failure mode → staff-level tradeoff.**

### 15.1 URL Shortener

**Requirements.** `POST /shorten(long_url) → short_code`. `GET /{short_code} → 301 long_url`. ~100:1 read:write ratio. p99 redirect < 50ms.

**Access patterns.**
- `GET url BY short_code` (very high QPS)
- `INSERT url(short_code, long_url, owner_id)` (low QPS)
- `LIST urls BY owner_id` (rare)

**Source of truth.** Relational or KV. Both work. KV (DynamoDB) is simpler at scale.

**Schema.**

```
urls
  short_code   STRING  PK     -- e.g. base62 of snowflake
  long_url     TEXT
  owner_id     ULID
  created_at   TIMESTAMP
  expires_at   TIMESTAMP NULL

owner_urls_idx (GSI)
  PK = owner_id
  SK = created_at DESC
```

**Keys.** `short_code` is both the public ID and the PK. Generate it from a sharded counter or snowflake then base62-encode. Avoid hash(long_url) because collisions and because re-shortening should yield distinct codes if the user wants.

**Partitioning.** Partition by `short_code` (hash). Naturally uniform.

**Caching.** `code:v1:{short_code} → long_url`, TTL 24h, populated on read-through. Redirect endpoint serves from cache 99% of the time.

**Hot keys.** Viral link → one cache key gets 100k QPS. Mitigations: CDN-level cache on the redirect (it's literally HTTP); replicate the hot key across multiple cache nodes.

**Consistency.** Eventual is fine. Even a 1-second-stale redirect is acceptable.

**Failure mode.** Cache down → DB sees full load. Capacity plan the DB for this. Or add a stampede-resistant layer (in-process LRU on each redirect server).

**Staff-level tradeoff.** Don't use auto-incremented IDs converted to base62 — they leak total URLs created and let competitors estimate volume. Use snowflake or a randomized scheme. Also: think about whether short codes are reserved/billable namespace.

---

### 15.2 Twitter-style Follow Graph + Timeline

**Requirements.** Users follow each other (asymmetric). Home timeline = recent tweets from followees, ranked. Some users have 100M followers (Bieber problem).

**Access patterns.**
- `GET tweet by tweet_id`
- `LIST tweets by author_id ORDER BY ts DESC`
- `LIST home_timeline(viewer_id) ORDER BY rank DESC LIMIT 50`
- `LIST followers(user_id)`, `LIST following(user_id)`
- `INSERT tweet`
- `FOLLOW(a, b)`, `UNFOLLOW(a, b)`

**Source of truth.** Tweets + follow edges in durable storage (Cassandra/Bigtable for tweets; KV for follow edges).

**Schemas.**

```
tweets                       (wide-column)
  PK = author_id
  SK = (ts DESC, tweet_id)
  cols: text, media_ids, reply_to_id, …

follow_edges                 (wide-column or KV)
  following table:
    PK = follower_id, SK = followee_id
  followers table (reverse):
    PK = followee_id, SK = follower_id

home_timeline                (cache + durable backing)
  PK = viewer_id
  SK = score DESC
  cols: tweet_id, author_id, reason
```

**Keys.** Tweet IDs are snowflake (sortable + distributed). Follow edges have **two tables** for two access directions — denormalized on purpose.

**Partitioning.** Tweets by `author_id`. Timeline by `viewer_id`. Edges by both directions, partitioned by the leading key.

**Caching.** `timeline:v1:{viewer_id}` is the entire feed for active users in Redis (zset of tweet_ids by score). Cold users build on demand.

**Hot keys.** Bieber has 100M followers. **Don't fan-out on write for him** — that's 100M writes per tweet. Hybrid model:
- **Most users**: fan-out on write. Posting writes into each follower's timeline (cheap because median user has < 1000 followers).
- **Celebrities**: fan-out on read. Their tweets stay in their own author timeline; readers merge their followees' celebrity-tweets at read time.

The split threshold (e.g., follower_count > 10k) is itself a tunable.

**Consistency.** Eventual for timeline. Strong for follow/unfollow (so unfollowed users don't see the user's protected tweets).

**Failure mode.** Fan-out worker queue backs up → timelines stale. Operate with a clear SLO ("posts visible to followers within 60s p99") and alert when the queue lag breaks it.

**Staff-level tradeoff.** State the hybrid explicitly and the threshold. Naming the threshold (and that it's tunable) is the staff signal. Also: the follow graph itself needs careful key design — partition by leading key on each table, so listing followers of a celebrity is a contiguous scan, not a global query.

---

### 15.3 Slack-style Channel Messages

**Requirements.** Channels with members. Append messages. Read recent + paginate backwards. Edit/delete. Reactions and threads.

**Access patterns.**
- `INSERT message into channel`
- `LIST messages WHERE channel_id = ? AND ts < cursor LIMIT 50` (back-pagination)
- `LIST messages WHERE channel_id = ? AND ts > last_seen` (delta on reconnect)
- `LIST channels WHERE workspace_id = ? AND member_id = ?`
- `EDIT message`, `DELETE message`
- `SEARCH messages WHERE workspace_id = ? AND text MATCHES q`

**Source of truth.** Wide-column (Cassandra) is ideal for the append + range scan pattern.

**Schema.**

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
  SK = channel_id      -- reverse index, denorm

search_index (Elasticsearch)
  doc per message, fields: workspace_id, channel_id, text, sender_id, ts
```

**Keys.** Snowflake for `message_id`. SK includes `message_id` as tie-breaker for collisions on `ts`.

**Partitioning.** By `(workspace_id, channel_id)`. A busy channel is one partition. Very busy channels (#general in a 50k-user workspace) become hot.

**Caching.** `channel:last100:v1:{channel_id}` for instant load on channel switch. Updated on every send (and burst-rate-limited for crazy channels).

**Hot keys.** #general in huge workspaces. Mitigations: split the read path (only the last N from cache), apply send rate limits per channel, and consider sub-partitioning by time bucket: `PK = (workspace_id, channel_id, day_bucket)`.

**Consistency.** Sender's own message is read-your-writes (return after the durable write). Other readers see eventual within ~1s, which is fine.

**Failure mode.** Search index lags behind primary → recent messages not searchable for a minute. Acceptable. Display this UX honestly if it matters.

**Staff-level tradeoff.** Edits and deletes interact with search. Mutating a message means: (1) update primary, (2) emit event, (3) projection updates search. If you delete before search consumes the event, you have an orphan. Solve with tombstones in the event log and idempotent projection updates.

---

### 15.4 YouTube-style Video Metadata + Blobs

**Requirements.** Upload large video. Transcode to multiple resolutions. Stream globally. Metadata: title, description, owner, tags, views, likes.

**Access patterns.**
- `GET video metadata by video_id`
- `LIST videos by channel_id ORDER BY published_at DESC`
- `INCR view_count(video_id)` (very hot)
- `STREAM video bytes` (CDN, not DB)
- `SEARCH videos by text/tags/filters`

**Source of truth.**
- Metadata: relational (Postgres) or document store.
- Bytes: object store (S3) — the DB never sees a video byte.
- View counts: sharded counter, with a cold projection back to metadata.

**Schemas.**

```
videos (Postgres or DynamoDB)
  PK = video_id (snowflake)
  channel_id, title, desc, tags[], status, master_s3_key, duration_s,
  created_at, published_at

renditions
  PK = (video_id, rendition)        -- 1080p, 720p, 480p…
  cols: s3_key, codec, bitrate, status

view_counts_sharded
  PK = (video_id, shard_id 0..63)
  cols: count

videos_by_channel  (GSI)
  PK = channel_id, SK = published_at DESC

search_index (Elasticsearch)
  doc per video
```

**Keys.**
- DB key: `video_id`.
- Object store key: `s3://vids/{video_id}/{rendition}.mp4`. Notice the DB PK is embedded in the object path — that's the bridge between stores.

**Partitioning.** Videos by `video_id`. Sharded counters fan out hot writes. Object store partitions implicitly by key prefix; if you have viral patterns, randomize the leading character of the key (e.g., `s3://vids/{first2-hex-of-hash}/{video_id}/...`) to avoid S3 prefix hot spots (less important now but still good hygiene).

**Caching.** Metadata cache + CDN for bytes. Bytes are never served from origin to end-user; CDN absorbs the load.

**Hot keys.** A viral video. View counter for one video at 1M/sec. Sharded counter (64 shards) reduces per-shard load to 15k/sec. Aggregate cold path computes the visible count every few seconds.

**Consistency.** Metadata: strong for owner-edits. View count: approximate; we never claim it's exact.

**Failure mode.** Counter aggregator falls behind → view count appears frozen. Alert and degrade UI to "1.2M views" granularity instead of exact.

**Staff-level tradeoff.** **Never store the binary in the database.** It bloats backups, slows everything, and forfeits parallelism the object store gives for free. The DB stores the *pointer* (s3_key) only. Also: keep an immutable "master" rendition and never delete it — re-transcoding is cheaper than re-uploading.

---

### 15.5 Payment Idempotency + Ledger

**Requirements.** Charge a card. Same request retried by client must not double-charge. Full audit. Exact money.

**Access patterns.**
- `POST /charge` with `Idempotency-Key: K` → if K seen, return prior result; else process.
- `GET payment BY payment_id`
- `LIST payments BY customer_id ORDER BY ts DESC`
- `GET balance BY account_id` (derived)

**Source of truth.**
- `payments` table (relational, transactional).
- `ledger_entries` append-only.

**Schemas.**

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
  delta_cents BIGINT          -- positive or negative
  posted_at   TIMESTAMP
  type        ENUM(...)
  -- balance(account_id) = SUM(delta_cents)

accounts (snapshot for fast reads)
  account_id   PK
  balance_cents (cached aggregate, eventually consistent)
  as_of_entry_id
```

**Keys.** `payment_id` is internal ULID. The compound `UNIQUE(customer_id, idem_key)` is the **enforcement mechanism for idempotency**. Without that unique index, two concurrent retries can both insert.

**Partitioning.** By `customer_id` for both payments and ledger entries. Per-customer history is one partition.

**Caching.** Generally don't cache money. Cache `balance(account_id)` only with explicit "as_of" semantics ("this balance reflects entries through entry_id=…"). UI shows pending separately.

**Hot keys.** A high-volume customer (a marketplace platform). Mitigations: tenancy split, dedicated tables for very large accounts, ledger partitioned by `(account_id, year_month)` to bound partition size.

**Consistency.** Strong. The idempotency check and payment insert must be in one transaction. Ledger entries are append-only and durable before returning success.

**Failure mode.** Service crashes after charging the card but before writing the row. Pattern: write `pending` row first inside a transaction; only call the PSP if the row insert succeeds; on retry, look up by `idem_key`, see `pending`, query the PSP for the prior attempt's status, then write the final state. Never call the PSP twice for the same key.

**Staff-level tradeoff.** Ledger is the source of truth; balance is a projection. Reconciliation jobs run hourly to detect drift. Never let the projection become writable directly — that creates two sources of truth and the system silently goes wrong.

---

### 15.6 Ticketmaster-style Seat Reservation

**Requirements.** A venue has fixed seats. Users browse a seat map, "hold" a seat for 5 minutes, then check out. Surge to 100k concurrent users at sale open. A seat may go to exactly one buyer.

**Access patterns.**
- `GET seat_map BY event_id`
- `RESERVE(event_id, seat_id, user_id, TTL=5min)` (must be atomic)
- `RELEASE(event_id, seat_id, user_id)`
- `PURCHASE(event_id, seat_id, user_id)` (converts hold to sold)
- `LIST holds BY user_id`

**Source of truth.** Relational with transactions, OR a strongly-consistent KV (Spanner, DynamoDB with transactions). The point is: **strong consistency on the seat record is mandatory.**

**Schema.**

```
seats
  PK = (event_id, seat_id)
  state          ENUM('available','held','sold')
  held_by        ULID NULL
  held_until     TIMESTAMP NULL
  sold_to        ULID NULL
  version        INT      -- optimistic lock

holds (TTL index)
  PK = hold_id
  event_id, seat_id, user_id, expires_at
```

**Keys.** Composite `(event_id, seat_id)`. `event_id` is the partition key — a single event's seats co-locate.

**Partitioning.** By `event_id`. One huge event = one hot partition. Mitigation for the **really** big events: sub-shard by section (`(event_id, section)`) — seat-level operations within a section stay co-located, and load is spread across sections.

**Caching.** Cache the **read-only seat map** aggressively — it's only "which sections exist," not seat state. Live seat state must come from the source of truth (otherwise users see "available" for a sold seat).

**Hot keys.** Sale open at noon. 100k users trying to grab one of 10k seats. Throughput is fine; **contention is the problem**. Mitigations:
- Queue at the front door (waiting room) to limit concurrency.
- Use a token-bucket per event.
- CAS on the seat row: `UPDATE seats SET state='held' WHERE PK=? AND state='available'`. Conditional write returns 0/1; client retries with a different seat or message.

**Consistency.** Linearizable on the seat update. Eventual for analytics.

**Failure mode.** Client crashes during hold → hold persists until TTL. A sweeper job releases expired holds; **also enforce TTL at read time** (when serving the seat map, treat expired holds as released). Belt and suspenders.

**Staff-level tradeoff.** Don't use Redis as source of truth even though it's fast — durability and replication semantics for money-adjacent state must be primary-grade. Redis can be a **front line throttle/queue**, but the seat fact lives in a durable, transactional store.

---

### 15.7 Product Search

**Requirements.** Search a catalog of 100M products by keyword + filters (category, price range, brand, rating) + sort. Sub-200ms p99.

**Access patterns.**
- `SEARCH(query_text, filters{}, sort, page) → products[]`
- `GET product BY product_id` (after click-through)
- `LIST products BY seller_id` (admin)

**Source of truth.** Relational/document store for products. Elasticsearch (or similar) is a **projection** for search.

**Schemas.**

```
products (Postgres / DocStore — SoT)
  product_id ULID PK
  title, description, brand_id, category_id, price_cents, currency,
  inventory_status, attributes JSON, created_at, updated_at, version

product_search (Elasticsearch — projection)
  _id = product_id
  fields:
    title (analyzed), description (analyzed),
    brand_id (keyword), category_id (keyword),
    price_cents (numeric), rating (numeric), in_stock (bool),
    embeddings[] (dense vector if you do semantic)
```

**Keys.** `product_id` everywhere. The search doc `_id` equals the DB PK. Updates flow: DB write → emit `product_updated` event → consumer updates search doc.

**Partitioning.** Search engine handles its own shard topology by hashing `_id`. Choose the number of shards based on index size (rule of thumb: shard ≤ 50GB).

**Caching.** Cache **query results** for popular queries (`q:v1:{hash(query+filters)}`), short TTL. Often the LP of common searches is a huge win. Also cache the product page render (`product:v1:{id}`).

**Hot keys.** Trending products on launch day. Cache them aggressively; consider materialized "popular products" lists pinned in memory.

**Consistency.** Search is eventual (lag ~seconds). Product page from SoT is strong.

**Failure mode.** Indexing lag → newly added product not searchable. Acceptable but bounded; alert on lag > 60s. Indexing breaks entirely → fall back to category-listing pages (degraded UX) until repaired.

**Staff-level tradeoff.** **Never use the search index as truth.** It can be rebuilt from the DB at any time — and you will need to rebuild it (mapping changes, sharding changes, schema additions). The rebuild plan is part of the design: shadow index, validate, switch alias, drop old.

---

### 15.8 Rate Limiter Counters

**Requirements.** "Max 100 requests per minute per API key." Hundreds of thousands of API keys. Must be cheap, fast, accurate enough.

**Access patterns.**
- `CHECK_AND_INC(api_key, ts) → allowed | denied`

**Source of truth.** Redis (or similar) is fine **here** — the counter is ephemeral and we tolerate small inaccuracy if Redis fails.

**Schemas (logical).**

```
rate_limit:{api_key}:{minute_bucket}    INT (TTL = 2 minutes)
```

Or token-bucket form:

```
rate_limit:{api_key}    HASH {tokens, last_refill_ts}
```

**Keys.** `api_key + bucket`. The bucket choice determines algorithm: fixed-window (simpler, can double-spike at boundary), sliding-window (smoother, more bookkeeping), token bucket (best for burst tolerance).

**Partitioning.** Hash on `api_key`. Redis cluster distributes naturally. Co-locate the key with its TTL so the whole record expires together.

**Caching.** N/A — this *is* the cache.

**Hot keys.** One abusive key generating millions of requests per minute. Mitigations:
- Local in-process counter that flushes to Redis every N requests (small drift acceptable).
- Drop/deny at the edge when the counter says blocked — no DB call.
- For very hot keys, replicate the rate limit decision across multiple Redis shards (rare, only for top-N abusers).

**Consistency.** Approximate. We accept ±5% inaccuracy in exchange for sub-ms latency. Document this.

**Failure mode.** Redis down → fail-open (allow traffic, alert) or fail-closed (deny traffic). Decide per product. Stripe-like systems usually fail-closed for sensitive endpoints, open for read endpoints.

**Staff-level tradeoff.** State the algorithm (fixed-window vs sliding-window vs token bucket) and the precision you're trading away. Naming "we lose ~1% precision at burst edges and that's acceptable" is the staff signal — not pretending it's exact.

---

## 16. Decision Trees

### 16.1 SQL vs NoSQL

```
Multi-row transactions or complex constraints required?
├── Yes → SQL.
└── No → Do queries fit one entity by key, with predictable shape?
        ├── Yes → KV / wide-column / doc (NoSQL).
        └── No  → Are queries ad-hoc / analytical?
                  ├── Yes → SQL or a warehouse.
                  └── No  → Reconsider; you probably need both.
```

### 16.2 Key-value vs Wide-column

```
Need range scans inside a partition (timeline, messages, time-series)?
├── Yes → Wide-column.
└── No  → Pure point lookups?
         ├── Yes → KV.
         └── No  → Wide-column (more flexible).
```

### 16.3 Cache vs Materialized View

```
Result computed from many sources / heavy join?
├── Yes → Materialized view (durable, projection-backed).
└── No  → Hot point read with tolerable staleness?
         ├── Yes → Cache.
         └── No  → Just hit the DB; you don't need either yet.
```

### 16.4 Search Index vs Database Index

```
Query is "find rows matching ranked criteria, ordered by relevance"?
├── Yes → Search engine (inverted index).
└── No  → Database index.

Query has full-text, fuzzy match, faceting, or scoring?
├── Yes → Search engine.
└── No  → Database index.
```

### 16.5 Event Log vs Mutable Table

```
Do you need history, replay, audit, or multiple downstream projections?
├── Yes → Event log as SoT; mutable tables are projections.
└── No  → Mutable table is fine.

Is the entity inherently a stream of facts (orders, payments, audits)?
├── Yes → Event log + projection.
└── No  → Mutable table.
```

### 16.6 Object Store vs Database Blob

```
Blob > ~100KB? Or accessed via HTTP/CDN? Or write-once-read-many?
├── Yes → Object store; DB holds the pointer.
└── No  → Inline in DB is OK.
```

### 16.7 Normalized vs Denormalized

```
Read pattern dominates and join is on the hot path?
├── Yes → Denormalize. Plan invalidation/repair.
└── No  → Updates are frequent or invariants matter? Normalize.
```

---

## 17. Interview Rubric

Score yourself 0–3 per dimension. Staff bar is averaging ≥ 2 with no zeros.

| Dimension | 0 — Missing | 1 — Surface | 2 — Solid | 3 — Staff |
|---|---|---|---|---|
| Entity identification | Skips entities | Lists nouns | Lists with lifecycle | Names invariants per entity |
| Access patterns | Doesn't enumerate | Lists a few | Lists with QPS and latency | Quantified, prioritized, mapped to keys |
| Source of truth | Unclear | One store for all | Picks per entity | Per fact, with projections named |
| Key design | Random | PK chosen | PK + composite | Internal/public, sortable, no leak |
| Partitioning | Default sharding | Names PK | Discusses skew | Names hot key + mitigation |
| Indexing | None | Adds indexes | Justifies each | Calls out write amplification |
| Caching | Unspecified | Adds Redis | Names keys + TTL | Stampede, invalidation, failure mode |
| Consistency | Says "strong" | Per service | Per access pattern | Names invariants + mechanism |
| Hot keys | Ignores | Mentions risk | Has mitigation | Quantifies and has fallback |
| Failure recovery | None | Mentions retries | Names degradation path | Names repair jobs + SLO |
| Operability | None | Mentions ops | Migration plan | Online migration + rollback |

---

## 18. Drills

For each drill: design only data model + key design. Model answers are compact.

**1. Pastebin.** Anonymous paste, 1-day–forever TTL, view counter.
- Schema: `pastes(paste_id PK, content_s3_key, created_at, expires_at, owner_id NULL)`. View counter via sharded `paste_views(paste_id, shard_id, count)`.
- PK: `paste_id` = base62(snowflake). Partition by hash(`paste_id`). TTL: index on `expires_at` for sweeper or DB TTL.

**2. Geo nearby restaurants.** Find restaurants within 2 km.
- Schema: `restaurants(restaurant_id PK, name, geohash, lat, lng, …)` with index on `geohash` (or quadtree/S2 cell). Partition by region. Search by geohash prefix.

**3. Inbox / DM.** 1:1 messages.
- Schema: `messages(PK=(conversation_id), SK=(ts, message_id))`. `conversation_id = sorted_concat(user_a, user_b)`. Per-user `user_conversations(PK=user_id, SK=last_ts DESC)` denorm for inbox list.

**4. News feed reader (RSS).** User subscribes to N feeds; latest items.
- Schema: `subscriptions(user_id PK, feed_id SK)`. `feed_items(feed_id PK, published_at DESC SK)`. Per-user `read_state(user_id, item_id, read_at)`. No fan-out; merge on read because N is small (~hundreds).

**5. E-commerce cart.** Cart per user, items with quantity, expiring.
- Schema: `carts(user_id PK, item_id SK, qty, added_at)` with TTL on items. Cart total computed live. Strong consistency on quantity (CAS via `version`).

**6. Hotel booking.** Rooms, dates, reservations; no double-booking.
- Schema: `room_inventory(hotel_id, date, room_type, count)` with CAS-decrement. `reservations(reservation_id PK, hotel_id, room_type, check_in, check_out, user_id)`. Unique constraint or transactional decrement ensures no oversell. Date partitioning by month.

**7. IoT sensor metrics.** 1M sensors, 1 sample/sec, 30-day retention.
- Schema: wide-column `metrics(PK=(sensor_id, day_bucket), SK=ts, value)`. Day bucket bounds partition size. Roll up to `metrics_hourly` and `metrics_daily` for long-range queries. TTL raw at 30 days.

**8. Notification system.** Multi-channel (email, push), dedupe.
- Schema: `notifications(notif_id PK, user_id, type, payload, status, scheduled_at)`. `notif_dedupe(user_id, dedupe_key)` UNIQUE so the same event isn't sent twice. `user_notif_index(user_id PK, scheduled_at DESC SK)`.

**9. Comment threads.** Reddit-style nested comments.
- Schema: `comments(post_id PK, comment_id SK)` for top-level scan. Materialized path `path TEXT` for subtree queries. `parent_id` for adjacency. Pick path encoding if subtree scan is common; adjacency if not.

**10. Stock ticker.** Live quotes, historical OHLC.
- Schema: live in Redis `quote:{symbol}` (1-tick freshness). Historical wide-column `ohlc(PK=(symbol, granularity), SK=ts)`. Strong consistency on writes from exchange feed; eventual for chart views.

**11. Multi-factor token store.** TOTP secrets per user.
- Schema: `mfa(user_id PK, factor_type SK, secret_encrypted, status, created_at)`. Encrypted-at-rest with per-tenant key. Audit table on every read/write.

**12. URL crawler queue.** Scheduling and dedupe.
- Schema: `urls(url_hash PK, status, last_crawled_at, next_due_at)`. Index on `next_due_at` for scheduler. `url_hash = sha256(url)` for dedupe + uniform partitioning. Per-host rate limit via Redis token bucket.

**13. Multiplayer game match state.** 60 ticks/sec ephemeral state, durable summary.
- Schema: live state in Redis `match:{match_id}` (HASH). On match end, write summary `matches(match_id PK, players[], outcome, started_at, ended_at)` to durable store. Tick log to event stream if replays needed.

**14. Subscription / billing.** Plans, customer subscriptions, invoices.
- Schema: `customers`, `plans`, `subscriptions(sub_id PK, customer_id, plan_id, status, current_period_end)`. `invoices(invoice_id PK, customer_id, period_start, period_end, amount, status)` with `UNIQUE(customer_id, period_start)`. Ledger pattern for actual money entries.

**15. Feature flags.** Per-tenant, per-user, evaluated 10k QPS.
- Schema: `flags(tenant_id, flag_name) PK, default, rules JSON`. `flag_overrides(tenant_id, user_id, flag_name) PK, value`. Aggressively cached (`flag:v{rev}:tenant:user:name`) with version bump on config change to invalidate.

**16. Photo album sharing.** Albums, photos, ACLs.
- Schema: `albums(album_id PK, owner_id, …)`, `photos(album_id PK, photo_id SK, s3_key)`, `album_shares(album_id, principal_id, role)`. Photo bytes in S3, thumbnails as separate keys. Authorization checked at every access.

**17. Job scheduler (cron at scale).** Run N million scheduled jobs.
- Schema: `jobs(job_id PK, owner_id, schedule, payload, next_run_at)`. Hot table: `job_runs_due(PK=minute_bucket, SK=job_id)` so scheduler scans one bucket per minute. Update `next_run_at` after run.

**18. Audit log.** Immutable, per-tenant, queryable.
- Schema: append-only `audit(PK=(tenant_id, day_bucket), SK=(ts, audit_id))`. Index on actor_id and resource_id (GSI) for "who touched X?" queries. Long retention; cold-tier after 90 days.

**19. Shopping search history.** Recent queries per user, dedupe within 24h.
- Schema: `search_history(user_id PK, query_hash SK, last_searched_at)`. On new search, upsert. List with `ORDER BY last_searched_at DESC`. Could also keep a small Redis zset per user.

**20. Distributed lock service.** Acquire/release locks at scale.
- Schema (logical KV): `lock:{resource} → {owner, lease_until}`. Acquire via CAS: set if not exists, else fail. Heartbeat to extend lease. Fencing token returned with each acquisition so out-of-order writes from a previously-expired holder are rejected.

---

## 19. Staff-Level Follow-Ups (Interviewer Voice)

When you've sketched a design, expect questions like these. Practice answering each in 2–3 sentences.

1. **What is the first hot key in this system?** (Almost always: a celebrity user, a flagship product, a popular channel, the `today` time bucket, or `tenant_id=null`.)
2. **Which of your queries becomes cross-partition at scale?** (Find one. Acknowledge the scatter-gather cost.)
3. **What does this index cost you on writes?** (Each write to the base table = a write to each index. With 4 GSIs, every write does 5 IOs.)
4. **What happens if the cache has stale permission data?** (Authorization must not be cached, or must be invalidated on revoke. Best: re-check at the SoT for every privileged action.)
5. **How do you migrate this schema online?** (Add new column → backfill → dual-write → switch reads → drop old. Each step is reversible.)
6. **After denormalization, what is the source of truth?** (One place — usually the normalized table or the event log. The denormalized copy is read-only-from-the-app and rebuilt from the source.)
7. **How do you repair a failed projection?** (Re-consume the event log from a checkpoint, or rebuild from a base table snapshot. The projection must be idempotent and reproducible.)
8. **What must be strongly consistent here, exactly?** (Name the invariant: "no two payments share an idem_key," "balance never goes negative," "seat assigned to ≤ 1 buyer.")
9. **What if your event consumer is down for 30 minutes?** (Lag accumulates. SLO defines acceptable lag. Consumer catches up; projections lag the SoT but recover.)
10. **What if you need to add a region tomorrow?** (Region must be in the key path. Otherwise: massive resharding.)
11. **How do you handle a tenant doing 100× normal traffic?** (Per-tenant quota; tenant-prefixed partition key localizes blast radius; optionally dedicate capacity.)
12. **What is the cardinality of your partition key?** (Should be high — millions or more. If it's <1000, redesign.)
13. **What's your write amplification?** (Quantify it. "Each tweet causes 1 write to `tweets`, fan-out to ~500 followers' timelines, 1 search doc, 1 event log entry = ~503 writes.")
14. **What happens if Redis is wiped?** (Cold start: DB sees full load. Plan capacity for cold start, or warm cache from a snapshot.)
15. **How do you delete a user under GDPR?** (Hard-delete in OLTP; tombstone or crypto-shred in event log; cascade to search index, cache, projections, warehouse, backups within retention SLA.)
16. **What's your repair job for stale denormalized fields?** (Periodic reconciliation: scan source, compare with projection, fix mismatches. Or full rebuild from event log.)
17. **How does this design handle a 10× traffic spike?** (Identify which component breaks first. Often the hot partition, then the cache, then the projection consumer. Each needs an answer.)
18. **What's the failure mode if your event log is unavailable?** (Writes to the SoT may still succeed, but projections diverge. Define if SoT writes block or proceed. Either is valid — name which.)
19. **Why is this not a transaction across services?** (Distributed transactions are operationally expensive. Sagas + idempotency + compensating actions are the norm. Name the saga steps.)
20. **What's the consistency model your users actually experience?** (Read-your-writes for own actions, eventual for others' actions, strong only for invariants like money. Be specific.)

---

## 20. Final Cheat Sheet (memorize this)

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

---

**One final piece of staff-level judgment.** The interviewer is not grading your knowledge of databases. They're grading whether you can *reason about a system you've never seen before* by starting from access patterns, naming invariants, and making tradeoffs explicit. Memorize the loop, not the answers. Every question in section 19 is asking the same thing: "do you understand what you just designed, or did you copy a pattern?"
