# Storage Families

> Foundation node **F3** in the staff system design curriculum (`adr.md`).
> Depends on **F1 — Data contracts**. Feeds **F5 — Storage internals**, **F6 — Replication and partitioning**, **F8 — Caching**.
>
> Sister notes — this one is about *choosing*, those are about *mechanics*:
> [Database Storage Engines](02-database-storage-engines.md) · [LSM Trees](03-lsm-trees.md) · [Index Design](../03-data-modeling/03-index-design.md) · [Transaction Isolation and MVCC](../06-consistency/01-transaction-isolation-and-mvcc.md)

---

## The interview moment

Twenty minutes into a system design round, the interviewer leans in and asks:

> "What database would you use here?"

The weak answer is a noun. *"I'd use Cassandra."* In one word you have silently made three separate decisions — a data model, a storage engine, a distribution strategy — and justified none of them. The interviewer cannot tell whether you reasoned your way there or pattern-matched a blog post.

The strong answer is a derivation. You name the access patterns, show which property dominates, and let the family fall out of that. The product name comes *last*, as a label on a conclusion — not first, as a guess.

This note is the derivation. It is not a database catalog; it is the decision procedure that turns access patterns into a defensible storage choice, and the vocabulary to defend it under follow-up fire.

### Journey map

| Beat | What it gives you |
|------|-------------------|
| 1 · Three axes | Why "pick a database" is really three independent decisions |
| 2 · The first fork | OLTP vs OLAP — and why it decides row vs column |
| 3 · The landscape | A map of every family on one picture |
| 4 · The families | Ten families, each as a *sweet spot / anti-pattern* card |
| 5 · The engine axis | RUM — why the same data model rides different engines |
| 6 · The distribution axis | Single-leader, multi-leader, leaderless, sharded |
| 7 · The decision tree | The procedure, top to bottom |
| 8 · Polyglot persistence | Using many families safely — CDC, not dual writes |
| 9 · Worked examples | The procedure applied to four canonical prompts |
| 10 · Drills | Interview questions and the shape of a good answer |

---

## Beat 1 — "Pick a database" is three questions wearing one coat

A storage family is not one decision. It is a bundle of **three orthogonal axes**, and a product name picks all three at once — which is exactly why naming a product hides your reasoning.

![Three-axis decomposition](assets/storage-families/01-three-axis-decomposition.svg)

**Axis 1 — Data model.** How records are *shaped* and what query surface you get: relational rows, opaque key-value blobs, nested documents, wide partitioned rows, columnar tables, graph nodes-and-edges, search documents, time-series points. This is the axis interviewers think they are asking about.

**Axis 2 — Storage engine.** How bytes actually hit disk: a **B-Tree** (update pages in place, read-optimized) or an **LSM tree** (append to a log, compact later, write-optimized), or an in-memory structure, or a column-store. This axis is *cross-cutting* — the same data model can ride any engine.

**Axis 3 — Distribution.** How the system scales and survives failure: single-node, single-leader replication, multi-leader, leaderless quorum, or sharded across all of the above.

The reason this decomposition matters: **the axes are independent.** The proof is two systems that share a data model and disagree on everything else:

- **PostgreSQL** = relational · B-Tree · single-leader. Joins and ACID, scale-up first.
- **Snowflake** = relational (same SQL!) · column-store · disaggregated/sharded. Analytical scans over object storage.

Same data model. Opposite engines. Opposite workloads. If you only think in data models, you cannot tell these apart — and the interviewer will find the gap.

Likewise, one data model spans engines: **MySQL** ships InnoDB (a B-Tree engine) *and* MyRocks (an LSM engine) under byte-identical SQL. The data model did not change; the write/read tradeoff did.

> **Staff move.** When asked "what database," answer in three parts: *"The model is X because the access pattern is Y; the engine leans B-Tree/LSM because the read/write ratio is Z; distribution is single-leader/sharded because the scale is N."* Three sentences, three axes, zero hand-waving.

---

## Beat 2 — The first fork: OLTP vs OLAP

Before any family is chosen, one question splits the entire landscape in half: **is this an operational workload or an analytical one?** Get this fork wrong and every later decision is wrong.

![OLTP vs OLAP](assets/storage-families/07-oltp-vs-olap.svg)

- **OLTP — online transaction processing.** Many small, concurrent operations, each touching *one row or a few* but *all of that row's columns*. "Show me order 8412." "Decrement this inventory." Latency is measured in milliseconds and p99 is the number that matters.
- **OLAP — online analytical processing.** Few large queries, each touching *millions of rows* but only *a handful of columns*. "Total revenue by region, last quarter." Throughput matters; a query taking ten seconds is fine.

This fork decides **physical layout**, and layout decides cost, because a query pays for the bytes it must drag off disk.

![Row store vs column store](assets/storage-families/03-row-vs-column.svg)

A **row-store** keeps each row's columns physically together. Reading one whole row is one block read — perfect for OLTP. But `SUM(amount)` must still touch every block, dragging four columns off disk to use one. Three-quarters of the I/O is wasted.

A **column-store** keeps each column physically together. `SUM(amount)` reads exactly one block and uses every byte of it — and because a column holds a single data type, run-length and dictionary encoding crush it 5–20×. The price is symmetric: fetching one whole row now means touching every column file and stitching the row back together.

> **The rule.** OLTP touches *few rows, all columns* → **row-store**. OLAP touches *few columns, all rows* → **column-store**. "Can't I have one database that does both?" — that is HTAP, and it works at small-to-mid scale; at large scale most shops still split the two and connect them with a change-data pipeline, because the hardware, tuning, and failure profiles genuinely diverge.

The deep mechanics of pages, heap files, and the B-Tree vs LSM write path live in [Database Storage Engines](02-database-storage-engines.md). This note stays at the selection layer.

---

## Beat 3 — The landscape

With the OLTP/OLAP fork understood, here is the whole field on one map.

![The storage family landscape](assets/storage-families/02-family-landscape.svg)

Five **general-purpose** families sit on a read/write map — positioned by query shape (point lookup → range → full-scan aggregate) and by write rate / horizontal scale. Four **shape-specialized** families do not belong on that map at all: you pick Search, Graph, Time-Series, or Object storage because your *data has that shape*, not because of where you land in a read/write quadrant.

Note what is deliberately missing: **cache.** A cache is a *layer* you put in front of a family, never a source of truth and never a destination on this map. We come back to that in Beat 4.

Two naming traps to disarm before going further:

- **"NoSQL" is not a family.** It is a marketing negation that lumps key-value, document, wide-column, and graph together. They share almost nothing. Never say "I'd use a NoSQL database" — it is as vague as "I'd use a non-Italian restaurant."
- **"Wide-column" ≠ "columnar."** Wide-column (Cassandra) is a *row-oriented OLTP* family that scales horizontally. Columnar (Snowflake, ClickHouse) is a *column-oriented OLAP* family. The words look alike and mean opposite things. Interviewers probe this exact confusion.

---

## Beat 4 — The families

Each family below is a card: the **data model**, the **invariant it optimizes**, its **sweet spot**, its **anti-pattern** (the workload it quietly fails at), its **engine and distribution defaults**, and **representative systems**. Read the anti-pattern lines as carefully as the sweet-spot lines — knowing when *not* to pick a family is the staff signal.

### 4.1 Relational

- **Model.** Rows in typed, named tables. Data is *normalized* — facts live once — and *joined* back together at query time. The query surface is SQL: declarative, ad-hoc, optimizer-planned.
- **Optimizes.** Referential integrity plus **ACID transactions spanning multiple rows and tables**. The database, not your application, guarantees that money debited from one row is credited to another.
- **Sweet spot.** Relationships matter; query shapes are unknown or evolving (an analyst will ask something tomorrow you cannot predict today); correctness outranks raw scale; the hot dataset is up to tens of TB.
- **Anti-pattern.** Write throughput far beyond a single leader, when access is purely single-key. You *can* shard a relational DB, but you are then paying join and transaction complexity you no longer use — a key-value store would have been simpler.
- **Engine / distribution.** B-Tree by default (InnoDB, PostgreSQL heap + B-Tree indexes). Single-leader replication; scale *up* first, then read replicas, then manual sharding (Vitess, Citus). The **NewSQL** generation (Spanner, CockroachDB, TiDB, YugabyteDB) keeps SQL and ACID but replaces single-leader with consensus-replicated shards to scale writes out.
- **Systems.** PostgreSQL, MySQL, SQL Server, Oracle; NewSQL: Spanner, CockroachDB, TiDB.

> **Staff note.** "Relational" does not mean "unscalable." A well-tuned PostgreSQL with read replicas serves the overwhelming majority of companies forever. Relational is the **default**, and in an interview the *burden of proof is on leaving it* — name the specific scale or shape that breaks it before you reach for something else.

### 4.2 Key-Value

- **Model.** An opaque value addressed by exactly one key. The full API is essentially `get`, `put`, `delete`.
- **Optimizes.** O(1) access by key with **predictable latency at any scale**. Because there are no cross-key operations, the data partitions trivially.
- **Sweet spot.** Access is *always* by a known key: session stores, user preference blobs, feature flags, shopping carts, idempotency keys, simple high-throughput lookups.
- **Anti-pattern.** Any query that is not "by this exact key." No joins, no ad-hoc filters, no range scans (unless it is an *ordered* KV store). Bolt secondary indexes onto a KV store and you have reinvented a worse database.
- **Engine / distribution.** Hash, LSM, or B-Tree underneath; in-memory (Redis) or durable on disk (DynamoDB, RocksDB). Distribution by consistent hashing — leaderless or sharded — and it scales out almost linearly *because* it refuses to do joins.
- **Systems.** DynamoDB, Redis (as a durable store), Riak, Aerospike, FoundationDB, etcd (small, consistent).

> **Staff note.** A KV store's scalability *is* its limitation: it scales precisely because it will not do the expensive things. Separate **in-memory KV** (a cache — Beat 4.6) from **durable KV** (a system of record — DynamoDB). They feel similar and have opposite durability contracts.

### 4.3 Document

- **Model.** Self-describing, nested records — JSON / BSON trees — keyed by an id. Schema is flexible: two documents in one collection can differ in shape.
- **Optimizes.** **Aggregate locality.** The whole object is stored, read, and written as one unit, so loading "a user with their addresses and settings" is a single read with no joins.
- **Sweet spot.** Data that is naturally a tree and is accessed *whole*: user profiles, product catalog entries, CMS pages, event payloads. Schema that varies per record or evolves fast.
- **Anti-pattern.** Heavily relational data with many cross-document queries. You will either embed-and-duplicate (and fight update anomalies) or join in application code (and fight N+1). Many-to-many relationships and cross-document analytics are not its strength.
- **Engine / distribution.** B-Tree or LSM with secondary indexes; sharded by document key.
- **Systems.** MongoDB, Couchbase, Amazon DocumentDB, Firestore.

> **Staff note.** "Document vs relational" is really the question **embed or normalize?** — and the access pattern answers it. If entity A is *always* read together with its children, embed them in one document. If A's children are queried independently or shared across parents, normalize them into their own collection/table. Document databases simply *nudge* you toward embedding; they do not make the tradeoff disappear. See [Normalization and Denormalization](../03-data-modeling/02-normalization-and-denormalization.md).

### 4.4 Wide-Column

- **Model.** Rows grouped under a **partition key**; within a partition, rows are sorted by **clustering columns**; columns are sparse. A table is designed *per query*, not per entity.
- **Optimizes.** Queries that match the partition key (and optionally a clustering-column range) are fast **at any scale**; the system grows linearly by adding nodes.
- **Sweet spot.** Very high, sustained write throughput; time-ordered or naturally-grouped data within a partition (a user's activity feed, a device's readings); query patterns that are *known up front*; petabyte-scale linear growth.
- **Anti-pattern.** Ad-hoc queries, joins, and any access the partition key did not anticipate — those become full-cluster scans. Changing the query pattern later means *rewriting the data*.
- **Engine / distribution.** **LSM** (write-optimized — see [LSM Trees](03-lsm-trees.md)). Partition key → consistent hashing → leaderless (Cassandra, ScyllaDB) or range-sharded (Bigtable, HBase).
- **Systems.** Cassandra, ScyllaDB, Bigtable, HBase. DynamoDB single-table design is wide-column thinking in disguise.

```text
Query-first modeling — you write the table FOR the query:

  Query: "latest 20 messages in a chat room, newest first"

  CREATE TABLE messages_by_room (
    room_id    uuid,        -- partition key  → which node
    sent_at    timestamp,   -- clustering key → sorted on disk, DESC
    msg_id     uuid,
    body       text,
    PRIMARY KEY (room_id, sent_at)
  ) WITH CLUSTERING ORDER BY (sent_at DESC);

  Need messages BY USER too?  There is no join. You create a
  second table, messages_by_user, and write every message twice.
```

> **Staff note.** The **partition key choice is the entire design.** It decides hot partitions, what is queryable, and what is a full scan. Picking it is exactly the key-design problem from [Index Design](../03-data-modeling/03-index-design.md) — and getting it wrong is the most common wide-column failure.

### 4.5 Columnar / Analytical (OLAP)

- **Model.** Relational tables, SQL surface — but stored **column by column** (Beat 2).
- **Optimizes.** Scanning a few columns across billions of rows cheaply, via aggressive compression and vectorized, batch-at-a-time execution.
- **Sweet spot.** Aggregations, BI dashboards, ad-hoc analytics, data warehousing, large-scale reporting.
- **Anti-pattern.** Point reads or updates of single rows (every column file must be touched), and high-frequency small writes. It is not an OLTP database and must never be your system of record.
- **Engine / distribution.** Column-store, append-mostly; modern warehouses *disaggregate* compute from storage, keeping data as columnar files on object storage and spinning compute up on demand.
- **Systems.** Snowflake, BigQuery, Redshift, ClickHouse (also serves low-latency analytics), Apache Druid, DuckDB (embedded).

> **Staff note.** The warehouse is **always a derived store.** It is loaded from the OLTP source of truth by ETL or CDC; it is never the primary. If your design writes user-facing transactions directly into a columnar warehouse, you have made a category error.

### 4.6 In-Memory / Cache

- **Model.** Mostly key-value, but RAM-resident — and often with rich structures (Redis: lists, sets, sorted sets, hashes, streams, HyperLogLog).
- **Optimizes.** Microsecond access. The working set fits in RAM; durability is optional and best-effort.
- **Sweet spot.** Caching hot reads, rate-limiter counters, leaderboards (sorted sets), session storage, pub/sub, ephemeral coordination state.
- **Anti-pattern.** Being the source of truth for data you cannot afford to lose and cannot rebuild. Datasets larger than RAM (the cost-per-GB cliff is steep).
- **Engine / distribution.** In-memory structures, optional snapshot / append-only-file persistence; sharded by consistent hashing (Redis Cluster).
- **Systems.** Redis, Memcached, Hazelcast.

> **Staff note.** A cache is a **layer, not a system of record.** It holds data that is either reconstructable from a source of truth or genuinely ephemeral. The hard parts of caching are *invalidation* and *stampede protection*, not the store itself — those live in [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md). In an interview, never let a cache be the only copy of something that matters.

### 4.7 Search

- **Model.** Documents indexed into an **inverted index** (term → list of documents containing it); queried by terms, with relevance scoring.
- **Optimizes.** "Find documents that match X, ranked by relevance" — fast even over full text, with typo tolerance and faceting.
- **Sweet spot.** Full-text search, fuzzy matching, faceted product search, autocomplete, and log/observability search.
- **Anti-pattern.** Being a source of truth. It is near-real-time (not immediately consistent), has no real multi-document transactions, and is update-costly. Treat it as a primary DB and you will lose data.
- **Engine / distribution.** Immutable inverted-index segments (Lucene under Elasticsearch/Solr); sharded and replicated, with scatter-gather across shards at query time.
- **Systems.** Elasticsearch, OpenSearch, Solr, Algolia, Vespa.

> **Staff note.** A search cluster is a **derived index**, fed from a source of truth by CDC. Reindexing — after a mapping change or a relevance-tuning pass — is a routine operation you should plan for, not an emergency. Mechanics live in [Inverted Index — Staff Interview Prep](../09-specialized-structures/03-inverted-index.md).

### 4.8 Time-Series

- **Model.** Measurements keyed by **(series identity, timestamp)**, append-mostly and effectively immutable once written.
- **Optimizes.** Writes that are append-only at "now"; reads that are time-range scans within a series; and a built-in lifecycle — downsampling old data and expiring it on a retention policy.
- **Sweet spot.** Metrics, application/infra monitoring, IoT sensor data, financial ticks — anything that is a firehose of timestamped points queried mostly by recent time window.
- **Anti-pattern.** Mutating historical points, joining across series, or querying by non-time dimensions ad hoc.
- **Engine / distribution.** LSM-like and time-partitioned, with heavy time-aware compression (delta-of-delta on timestamps, columnar blocks on values). Sharded by series and time window.
- **Systems.** Prometheus, InfluxDB, TimescaleDB (a PostgreSQL extension), VictoriaMetrics; ClickHouse and Druid are frequently used here too.

> **Staff note.** A time-series database is essentially **an LSM with the key shape and the data lifecycle baked in.** Retention and downsampling are first-class features, not bolt-ons — that is the whole reason to choose one over a generic LSM store.

### 4.9 Graph

- **Model.** Nodes and edges, each with properties; queried by **traversal** rather than by lookup.
- **Optimizes.** Following a relationship is roughly O(1) per hop — "index-free adjacency" — *regardless of how large the whole graph is*. Depth, not size, is the cost.
- **Sweet spot.** Variable-depth, multi-hop relationship questions: friends-of-friends, fraud-ring detection, recommendation paths, data lineage, permission/access graphs.
- **Anti-pattern.** Bulk analytic scans, very high write throughput, and — bluntly — *shallow, fixed-depth relationships*. Partitioning a giant graph across machines is a genuinely hard, often unsolved problem.
- **Engine / distribution.** Adjacency storage; native engines (Neo4j) versus graph layers over another store (JanusGraph on Cassandra). Graph partitioning is the hard limit.
- **Systems.** Neo4j, Amazon Neptune, JanusGraph, TigerGraph, Dgraph.

> **Staff note.** The bar for a *dedicated* graph database is high. "Users have many posts" is not a graph problem — it is a foreign key. Reach for a graph database only when the traversal depth is **variable and deep** (a SQL recursive join would explode into an unknown number of self-joins). Many "graph-ish" needs are served fine by an adjacency table inside PostgreSQL.

### 4.10 Object / Blob Storage

- **Model.** Key → large, opaque blob, over an HTTP API. Metadata is stored separately.
- **Optimizes.** Effectively unbounded capacity, extreme durability (eleven nines), very low cost per GB. Objects are immutable — you replace, you do not patch.
- **Sweet spot.** Media (images, video), backups and archives, data-lake files (Parquet), static web assets, large build artifacts, and the bytes behind a CDN.
- **Anti-pattern.** Low-latency reads of many tiny objects (per-object overhead dominates), in-place partial updates, and querying *inside* objects (you need a separate index for that).
- **Engine / distribution.** Distributed and erasure-coded across machines and racks — this is not a "B-Tree vs LSM" question at all.
- **Systems.** Amazon S3, Google Cloud Storage, Azure Blob Storage, MinIO; Ceph on-prem.

> **Staff note.** The canonical pattern: **store the blob in object storage, store its metadata and object key in a relational or KV database.** Never put large blobs in your OLTP database — they bloat the buffer pool and wreck the cache hit rate for everything else.

### 4.11 Specialized families (know they exist)

- **Ledger / immutable.** An append-only, cryptographically verifiable history. Use for audit and compliance where "who changed what, when, provably" is the requirement. *Amazon QLDB.*
- **Vector.** Approximate-nearest-neighbor search over embedding vectors, for semantic similarity and retrieval-augmented generation. Increasingly a derived index sitting *alongside* a source of truth. *pgvector, Pinecone, Milvus, Weaviate.* (Embeddings background: [word2vec](../../ai/word2vec.md).)
- **The log as a store.** A durable, ordered message log (Kafka) can *be* the system of record — event sourcing, where the log is truth and every other store is a materialized view derived from it. See [Messaging and Streams](../08-async/01-messaging-and-streams.md).

---

## Beat 5 — The engine axis: RUM, and why one model rides many engines

The data model is what the interviewer asks about. The **storage engine** is what separates two products that share a model — and there is a clean law governing it.

![The RUM conjecture](assets/storage-families/04-rum-triangle.svg)

The **RUM conjecture**: a storage structure carries three overheads — **R**ead, **U**pdate, and **M**emory (space) — and you can minimize at most *two*. Optimize the third away and one of the first two gets worse.

- A **B-Tree** minimizes read overhead and space overhead — few I/Os per lookup, tight on-disk footprint — and *pays in random-write cost*. It is the read-optimized default; relational OLTP lives here.
- An **LSM tree** minimizes update overhead and keeps space reasonable — writes are cheap sequential appends — and *pays in read amplification* (a read may probe several levels; bloom filters soften this). Write-heavy families — wide-column, time-series — live here.
- A **hash / in-memory index** minimizes read and update overhead — fast both ways — and *pays in memory* and in weak range-scan support. Caches live here.

This is why **the engine axis is orthogonal to the data model.** MySQL ships InnoDB (a B-Tree) and MyRocks (an LSM) under identical SQL: same relational model, opposite point on the RUM triangle, chosen by whether the workload is read-heavy or write-heavy.

> **Interview compression.** "Read-heavy → B-Tree. Write-heavy → LSM. Latency-critical and reconstructable → in-memory. The data model does not pick this for you; the read/write ratio does." The full write-path and read-path mechanics are in [Database Storage Engines](02-database-storage-engines.md) and [LSM Trees](03-lsm-trees.md).

---

## Beat 6 — The distribution axis: scaling and surviving failure

The third axis: once the data outgrows one machine, or one machine's failure becomes unacceptable, *how* is the data spread?

![Distribution models](assets/storage-families/08-distribution-models.svg)

1. **Single-leader replication.** All writes go to one leader; followers replicate asynchronously and serve (possibly stale) reads. One writer means clean ordering and easy reasoning. The cost: write throughput is capped by one machine, and failover — promoting a follower — risks losing the leader's unreplicated tail. *PostgreSQL, MySQL, MongoDB.*
2. **Multi-leader replication.** Several leaders, typically one per region, each accepting writes and replicating to the others asynchronously. Local writes are fast everywhere. The cost: two regions can write the same key concurrently, so you *must* resolve conflicts (last-write-wins, or CRDTs). *Multi-region active-active.*
3. **Leaderless / quorum.** No leader. A client or coordinator writes to, and reads from, a quorum of replicas; when `W + R > N` the read set is guaranteed to overlap the write set, so reads see the latest acknowledged write. No failover step, tunable consistency — but it needs read-repair and anti-entropy. *DynamoDB, Cassandra, Riak.*
4. **Sharding / partitioning.** Orthogonal to the other three: split the data by key (hash or range) across shards so total capacity and write throughput grow with machine count. Each shard *still* runs model 1, 2, or 3 internally. The cost is paid at the seams — cross-shard joins and cross-shard transactions are expensive or unavailable.

Each family has a **default** here — relational leans single-leader, wide-column leans leaderless-and-sharded — but the axis is genuinely independent, which is the whole point of NewSQL: relational model, sharded-with-consensus distribution. The CAP tradeoffs and replication mechanics are developed in **F6** ([Multi-Region Design and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md), [Redis as a Distributed System](05-redis-as-a-distributed-system.md)).

> **The one-liner per family.** Relational → single-leader, scale up then shard. KV / wide-column → consistent-hash sharding, leaderless. Document → sharded by document key. Columnar → disaggregated compute/storage. Search / time-series → sharded + replicated. The family's *typical* distribution is part of choosing it — but say "typical," because every default has an exception.

---

## Beat 7 — The decision tree

Now assemble the three axes into one procedure. Walk it top-down; every branch is an access-pattern question, and no product is named until a leaf.

![The storage family decision tree](assets/storage-families/05-decision-tree.svg)

1. **Analytical workload?** Scans and aggregates over millions of rows, batch freshness acceptable → **columnar / OLAP warehouse**. Done.
2. **Otherwise it is OLTP. Multi-row transactions, joins, ad-hoc SQL?** Relationships matter and query shapes are not fixed → **relational**. This is the default; you should land here unless a later question pulls you off.
3. **Accessed only by one known key?**
   - **Yes, and the value is a large opaque blob** (files, media) → **object / blob storage**.
   - **Yes, value is normal-sized** → **key-value**.
   - **No — there is a dominant secondary query shape.** Match the *shape*:
     - Full-text match and relevance → **search**
     - Multi-hop, variable-depth traversal → **graph**
     - Append-only points queried by time window → **time-series**
     - Nested, flexible-schema records read whole by id → **document**
     - Massive scale with a known key + clustered range → **wide-column**

Two rules that override the tree:

- **Reads too hot for the chosen family?** Add a **cache layer** in front. Do *not* switch families — a hot-read problem is a caching problem.
- **The tree lands you on several leaves at once?** That is expected. That is **polyglot persistence**, not indecision — Beat 8.

The clarifying questions that actually change the answer, ask them early:

| Ask | Because it flips |
|-----|------------------|
| Read/write ratio and absolute QPS? | B-Tree vs LSM; single-node vs sharded |
| Total data size, and *hot* working-set size? | In-memory vs disk; cache sizing |
| Query shapes — fixed and known, or ad-hoc? | Wide-column/KV vs relational |
| Consistency need — strong, or is stale OK? | Single-leader vs leaderless; cache safety |
| Latency target (p50 *and* p99)? | In-memory vs disk; replica reads |
| Durability — can this data be rebuilt? | Cache vs system of record |
| Growth — 10× in a year, or flat? | Scale-up-able vs must-be-sharded now |

---

## Beat 8 — Polyglot persistence: many families, one truth

The decision tree usually lands a real system on **several** families: a feed system wants relational for the social graph, a cache for hot timelines, search for "find a post," and a warehouse for analytics. Using multiple families deliberately is **polyglot persistence**. The danger is not having many stores — it is keeping them in sync.

![Polyglot persistence and CDC](assets/storage-families/06-polyglot-cdc.svg)

**The dual-write trap.** The naive approach: the application writes to the primary database *and* to the search index itself, with two separate calls. This is broken, and not occasionally:

- The two writes are not in one transaction — a crash between them leaves the stores disagreeing.
- There is no ordering — two concurrent updates can land in opposite orders in the two stores.
- A partial failure (write #1 commits, write #2 times out) means the stores **drift silently, and stay drifted forever**.
- Retrying is not safe without extra idempotency machinery.

**The fix: one write, one ordered log.** Designate exactly one **source of truth** — the family the decision tree gave you for the core entity. The application writes *only* there. That store already has an ordered, durable record of every change: its write-ahead log. **Change Data Capture** (Debezium → Kafka) turns that log into a stream, and every other store — search, cache, warehouse, graph — is a *consumer* that derives its own view from it.

Why this is the staff-grade answer:

- **One write path.** The WAL is already the system's ordered, durable truth; you are reusing it, not inventing a second one.
- **Derived stores are disposable.** Drop the search index and rebuild it by replaying the log. Every non-primary store is a cache of the log.
- **Failure stays local.** A consumer that falls over simply *lags*, then catches up. It can never corrupt the source of truth.

> **Staff framing.** Say it explicitly in the interview: *"This store is the source of truth. These three are derived projections, kept current by CDC off the primary's log. I am not doing dual writes."* That one sentence signals you have run this in production.

---

## Beat 9 — Worked examples

The procedure, applied. Each example states the access patterns, then derives the families.

### URL shortener

*Patterns:* write a `(short code → long URL)` mapping; read it billions of times, always by the short code; reads vastly outnumber writes; an analytics count per code is nice-to-have.

*Derivation.* Not analytical → OLTP. No joins, no transactions, accessed only by one known key → **key-value** for the mapping. Reads are extreme and the value is tiny and immutable → put a **cache** (or CDN) in front; cache hit rate approaches 100% because entries never change. Click analytics is a different shape — high-volume counter aggregation — so it is a *separate* path: emit an event per redirect into a stream, aggregate into a **time-series or columnar** store. Two families, cleanly split by access pattern, not one database stretched over both.

### News feed

*Patterns:* users, posts, and a follow graph; render a per-user timeline fast; full-text "search posts"; product analytics on engagement.

*Derivation.* The social graph and posts are relational, transactional, ad-hoc-queried → **relational** is the source of truth. Timelines are read on every app open and are expensive to compute by join → precompute them and store per-user in a **cache or wide-column** store (the push/fan-out model from [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md)). "Search posts" is a text-relevance shape → **search**, a derived index fed by CDC. Engagement analytics → **columnar warehouse**, also derived. One source of truth, three derived stores, all kept current off the primary's log.

### Metrics & observability platform

*Patterns:* a firehose of timestamped metrics; high-cardinality log lines; large trace payloads; dashboards over recent windows; strict retention.

*Derivation.* Metrics are append-only points queried by time window with downsampling and retention → **time-series**. Logs need full-text and faceted search → **search**. Traces are large, mostly written-then-rarely-read blobs → **object storage**, with their metadata indexed in search. Three shape-specialized families, each chosen because the *data has that shape* — none of them is a "default database" decision.

### "People you may know" (social graph)

*Patterns:* user profiles read by id; suggestions that need friends-of-friends — variable-depth traversal.

*Derivation.* Profiles by id → **key-value** or **document**. The suggestion query is multi-hop traversal of unknown depth → if depth is genuinely variable and deep, a **graph** database; if it is reliably two hops, an **adjacency table in the relational store** plus a batch job is simpler and cheaper. State the depth assumption out loud — it is the hinge of the decision, and naming it is the staff signal.

---

## Beat 10 — Interview drills

Practice prompts. For each: the question, the trap, and the shape of a strong answer.

**D1 — "SQL or NoSQL for this?"**
*Trap:* treating "NoSQL" as one thing. *Strong answer:* reject the framing. "NoSQL is four unrelated families. Tell me the access pattern and I will pick relational, key-value, document, wide-column, or graph — and justify the engine and distribution separately."

**D2 — "Why not just use Postgres for everything?"**
*Strong answer:* "Often you should — it is the default and it stretches further than people think (JSONB, full-text, `pgvector`, time-partitioning, read replicas). I leave it for a *named, specific* reason: write throughput beyond a single leader with single-key access, or a genuinely different data shape like deep graph traversal or petabyte log search. Absent that reason, Postgres."

**D3 — "This read path is too slow. Different database?"**
*Trap:* switching families to fix a hot read. *Strong answer:* "A hot-read problem is a caching problem, not a family problem. I add a cache layer, fix invalidation and stampede, and keep the source of truth where it is. I would only change families if the *write* path or the *data shape* were wrong."

**D4 — "How do you keep your search index in sync with your database?"**
*Strong answer:* "Not with dual writes — those drift on partial failure. The database is the source of truth; I capture its change log with CDC and the search index consumes that stream. The index becomes a derived projection I can drop and rebuild by replaying the log."

**D5 — "Wide-column and columnar — same thing?"**
*Strong answer:* "Opposite things. Wide-column (Cassandra) is row-oriented OLTP that scales horizontally — partition key plus clustering columns, query-first modeling. Columnar (Snowflake) is column-oriented OLAP — few columns over billions of rows, heavy compression. The names collide; the workloads are mirror images."

**D6 — "B-Tree or LSM?"**
*Strong answer:* "Read/write ratio decides it. Read-heavy OLTP with range scans → B-Tree: low read amplification, in-place updates. Write-heavy ingestion — events, logs, metrics → LSM: writes become cheap sequential appends, at the cost of read amplification that bloom filters soften. RUM conjecture — you optimize two of read, update, memory; never all three."

**D7 — "Where do you store user-uploaded videos?"**
*Strong answer:* "The video bytes go in object storage — cheap, durable, immutable, HTTP range reads, CDN-frontable. The metadata and the object key go in the relational or KV store. Large blobs never go in the OLTP database; they would wreck the buffer pool."

---

## Cheat sheet

| Family | One-line model | Sweet spot | Anti-pattern | Examples |
|--------|----------------|------------|--------------|----------|
| **Relational** | Normalized typed tables, joined in SQL | Relationships, transactions, ad-hoc queries | Single-key writes beyond one leader | PostgreSQL, MySQL, Spanner |
| **Key-Value** | Opaque value by one key | Single-key lookups at massive scale | Any non-key query | DynamoDB, Redis, Riak |
| **Document** | Nested flexible-schema records by id | Tree-shaped data read as a whole | Cross-document joins, analytics | MongoDB, Couchbase, Firestore |
| **Wide-Column** | Partition key + clustering range | Write-heavy, known queries, linear scale | Ad-hoc queries, joins | Cassandra, Bigtable, ScyllaDB |
| **Columnar** | Relational tables stored by column | OLAP aggregations over billions of rows | Point reads/updates, OLTP | Snowflake, BigQuery, ClickHouse |
| **In-Memory** | RAM-resident KV + structures | Caching, counters, leaderboards, sessions | Sole copy of unrebuildable data | Redis, Memcached |
| **Search** | Inverted index, ranked by relevance | Full-text, fuzzy, faceted search | Source of truth, heavy updates | Elasticsearch, Solr |
| **Time-Series** | Points by (series, time), append-only | Metrics, IoT, monitoring; retention | Mutating history, non-time queries | Prometheus, InfluxDB, Timescale |
| **Graph** | Nodes + edges, queried by traversal | Variable-depth multi-hop traversal | Shallow fixed relationships, scans | Neo4j, Neptune, JanusGraph |
| **Object / Blob** | Key → large opaque blob over HTTP | Media, backups, data-lake files | Many tiny low-latency objects | S3, GCS, Azure Blob |

**The procedure in five lines.** (1) OLTP or OLAP? — the first fork. (2) For OLTP, start at relational; leave it only for a named reason. (3) Match the data model to the *dominant* access pattern. (4) Pick the engine from the read/write ratio (B-Tree vs LSM), not the model. (5) Pick distribution from scale and failure needs — and expect to use several families, wired with CDC, not dual writes.

---

## Glossary

- **Storage family** — a bundle of {data model, storage engine, distribution model}. Naming a product fixes all three at once.
- **Data model** — how records are shaped and what query surface you get (relational, KV, document, …).
- **Storage engine** — how bytes hit disk: B-Tree, LSM, in-memory, column-store. Orthogonal to the data model.
- **OLTP / OLAP** — operational workload (few rows, all columns) vs analytical workload (few columns, all rows).
- **Row-store / column-store** — physical layout co-locating a whole row, vs co-locating a whole column.
- **RUM conjecture** — a structure can minimize at most two of Read, Update, Memory overhead.
- **Write / read / space amplification** — bytes (or I/Os) actually paid per logical byte written, read, or stored.
- **Partition key / clustering key** — the key that selects a node/shard, and the key that sorts rows within it.
- **Single-leader / multi-leader / leaderless** — replication topologies; who may accept writes.
- **Quorum (W + R > N)** — read and write sets overlap, so a read sees the latest acknowledged write.
- **Sharding / partitioning** — splitting data by key across machines; orthogonal to replication topology.
- **Source of truth** — the one authoritative store for an entity; all other copies are derived from it.
- **Polyglot persistence** — deliberately using multiple storage families in one system.
- **Change Data Capture (CDC)** — streaming a database's change log so other stores can derive views from it.
- **Dual-write trap** — an application writing to two stores itself; drifts silently on partial failure.
- **HTAP** — hybrid transactional/analytical processing; one system serving both OLTP and OLAP.
- **NewSQL** — relational model and ACID, with consensus-replicated sharding for horizontal write scale.
- **Index-free adjacency** — graph property: traversing one edge is O(1) regardless of total graph size.

---

## Where to read more

- [Database Storage Engines](02-database-storage-engines.md) — pages, heap files, B-Tree, LSM, WAL, buffer pool, MVCC.
- [LSM Trees](03-lsm-trees.md) — the write-optimized engine, end to end.
- [Index Design](../03-data-modeling/03-index-design.md) — key design, selectivity, composite and covering indexes.
- [Transaction Isolation and MVCC](../06-consistency/01-transaction-isolation-and-mvcc.md) — what "ACID" actually buys.
- [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md) — the cache layer, invalidation, stampede.
- [Inverted Index — Staff Interview Prep](../09-specialized-structures/03-inverted-index.md) — the search family's internals.
- [Messaging and Streams](../08-async/01-messaging-and-streams.md) — the log as a store; CDC plumbing.
- [Multi-Region Design and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md) — distribution and CAP in depth.
