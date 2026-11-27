# Storage Families

## 1. Interview Positioning

- Which three separate decisions does a product name such as "Cassandra" make at once?
- Is the workload operational (OLTP) or analytical (OLAP), and why does that decide row vs column layout?
- Which data model fits the dominant access pattern, and what does each family fail at?
- Why is "NoSQL" not a family, and why is wide-column the opposite of columnar?
- When should you leave PostgreSQL, and what named reason justifies it?
- B-tree or LSM: what does the read/write ratio decide that the data model does not?
- How do several stores stay in sync without dual writes?
- Which store is the source of truth, and which ones can be dropped and rebuilt?

## 2. The Problem

Each storage family is fast for one access pattern and slow for others. A wrong pick shows up as a number:

| Workload | Store picked | Result |
|---|---|---|
| `SUM(amount)` over 1 B payments, 200 B per row | Row store (PostgreSQL) | Reads 200 GB to use the 8 GB of `amount`. About 200 s at 1 GB/s. |
| 1 M devices, one reading every 10 s, kept 90 days | One PostgreSQL primary | 100 K inserts/s and 8.6 B new rows per day. Each insert also updates every index on the table. |
| "red running shoes" over 50 M products | `WHERE title LIKE '%red%shoes%'` | A B-tree cannot use a leading wildcard, so every query scans 50 M rows. No typo tolerance, no ranking. |
| Profile page, 500 K point reads/s | Columnar warehouse | Each point read opens every column file. Hundreds of ms to seconds per read, and the warehouse runs few queries at once. |

"What database would you use?" is the interview form of this problem. Answering with a product name fixes three decisions with no stated reason: how records are shaped, how bytes are laid out on disk, and how data spreads across machines. The interviewer then asks about the one you did not consider.

## 3. Alternatives

| Approach | Why it falls short |
|---|---|
| Name a product ("Cassandra") | Picks data model, engine, and distribution together and justifies none of them |
| Choose between "SQL and NoSQL" | NoSQL groups key-value, document, wide-column, and graph stores, which share almost nothing. The label does not predict any property. |
| One database for every access pattern | Works until one pattern dominates. Analytical scans then compete with OLTP for I/O and buffer pool, and `LIKE` searches scan whole tables. |
| Choose by data size ("it is big, so NoSQL") | Size is one input. A PostgreSQL node holds several TB; a key-value store at small scale gives up joins and gets nothing back. |
| Switch families to fix a slow read | A hot read is a cache or index problem. A new family also moves the write path, the data, and the failure modes. |

Starting from relational and leaving it only for a named reason is the right default.

## 4. The Mechanism

The choice is made in five steps. Each step narrows what the step before left open.

### Three decisions inside one product

![Three decisions inside one database product](assets/storage-families/01-three-decisions.svg)

A storage family is a combination of three decisions:

- Data model: the shape of a record and the queries you can ask. Relational rows, key-value pairs, documents, wide-column partitions, column tables, graphs, search documents, time-series points, blobs.
- Storage engine: how bytes are laid out on disk. A B-tree updates fixed-size pages in place. An LSM tree (log-structured merge tree) appends sorted files and merges them later. A column store keeps each column in its own file. An in-memory engine keeps the data in RAM.
- Distribution: how data spreads across machines and survives a machine failure. One node, one leader with followers, several leaders, leaderless quorums, and sharding by key.

The three are independent. In the figure, PostgreSQL and CockroachDB share the relational model and SQL; CockroachDB stores rows in Pebble, an LSM engine, and splits them into ranges replicated by Raft. PostgreSQL and Snowflake both answer SQL, but Snowflake stores columns in files on object storage. A product name hides which of these differences made it fit.

> [!TIP]
> Answer "which database" in three sentences: "The model is X because the access pattern is Y. The engine leans B-tree or LSM because the read/write ratio is Z. Distribution is single-leader or sharded because the scale is N."

### Step 1: operational or analytical

OLTP (online transaction processing) runs many small queries, each on one row or a few, reading or writing all of that row's columns. OLAP (online analytical processing) runs few large queries, each over millions of rows but only a few columns.

| | OLTP | OLAP |
|---|---|---|
| Example | "Show order 8412." "Decrement stock for SKU 42." | "Revenue by region, last quarter." |
| Rows per query | One to a few | Millions, by full scan or a large slice |
| Columns per query | All columns of the row | 2 to 5 of many |
| Latency target | 1 to 10 ms, p99 matters | Seconds to minutes; throughput matters |
| Concurrency | Thousands of small transactions per second | A few heavy queries |
| Writes | Many small inserts and updates | Bulk appends, periodic loads |
| Layout that wins | Row store | Column store |

A query pays for the bytes it reads off disk, and the layout decides which bytes those are.

![Row layout and column layout of one table on disk](assets/storage-families/02-row-vs-column.svg)

A row store writes each row's values next to each other. Reading row 3 is one contiguous read. `SUM(amount)` reads every row and uses one value in four.

A column store writes each column next to each other. `SUM(amount)` reads one contiguous run and uses every byte. A column holds one type of value, so run-length and dictionary encoding compress it, commonly 5 to 10 times and more on low-cardinality columns. Reading row 3 now takes one read per column, then joins the values back into a row.

> [!IMPORTANT]
> OLTP reads few rows and all columns: row store. OLAP reads few columns and all rows: column store.

HTAP (hybrid transactional/analytical processing) keeps a row store for OLTP and a column copy for OLAP inside one product: TiDB with TiFlash replicas, SingleStore, Oracle Database In-Memory, SQL Server columnstore indexes, AlloyDB's columnar engine. It works at small to mid scale. At large scale most teams run the two separately and connect them with change data capture, because the hardware, tuning, and failure handling differ.

### Step 2: match the dominant access pattern to a data model

The access pattern is the query the system runs most often or most critically, written down concretely.

![Example queries and the family each one points to](assets/storage-families/03-access-patterns.svg)

Two naming traps:

- "NoSQL" is not a family. It groups key-value, document, wide-column, and graph stores, which share almost no properties.
- Wide-column and columnar are opposites. Wide-column (Cassandra) is a row-oriented OLTP family that scales out by partition key. Columnar (Snowflake, ClickHouse) is a column-oriented OLAP family.

Cache is missing from the figure on purpose. A cache is a layer in front of a family, never the only copy of data that matters.

Each family below lists what it is built for and what it fails at.

#### Relational

Rows in typed tables, normalized so each fact is stored once and joined back at query time with SQL. The database enforces constraints and ACID transactions across rows and tables, so a debit and its matching credit commit together or not at all. What isolation those transactions give is in [Transaction Isolation and MVCC](../06-consistency/01-transaction-isolation-and-mvcc.md).

| Use when | Avoid when |
|---|---|
| Relationships matter; queries are ad hoc or will change; correctness outranks raw scale; hot data fits one node (up to several TB) | Write rate exceeds one primary and every access is by a single key, so joins and transactions go unused |

Engine and distribution: B-tree. PostgreSQL stores rows in a heap with B-tree indexes beside it; InnoDB stores rows inside a clustered B-tree. One primary takes writes. Scale up first, add read replicas, then shard (Vitess for MySQL, Citus for PostgreSQL). NewSQL systems (Spanner, CockroachDB, TiDB, YugabyteDB) keep SQL and ACID, split data into key ranges, and replicate each range with Paxos or Raft, so writes scale out.

Systems: PostgreSQL, MySQL, SQL Server, Oracle; NewSQL as above.

> [!IMPORTANT]
> Relational is the default. A well-tuned PostgreSQL with read replicas serves most companies. Leave it only for a named scale limit or data shape.

#### Key-value

An opaque value stored under one key. The API is `get`, `put`, `delete`, sometimes with conditional writes. There are no cross-key operations, so the key space partitions cleanly and the store scales out almost linearly.

| Use when | Avoid when |
|---|---|
| Every read uses a known key: sessions, carts, feature flags, idempotency keys, URL mappings | Any query not by exact key: filters, joins, range scans (unless the store keeps keys ordered) |

Engine and distribution: varies by product. DynamoDB stores each partition as a B-tree plus a replication log on three replicas, one of them the leader, elected with Multi-Paxos. DynamoDB places items by a hash of the partition key. Stores built on RocksDB use an LSM.

Systems: DynamoDB, Aerospike, FoundationDB (ordered, with transactions), etcd (small, strongly consistent, for configuration and coordination).

In-memory key-value (Redis, Valkey) and durable key-value (DynamoDB) look alike and have opposite durability contracts. The in-memory family is below.

#### Document

Self-describing nested records (JSON or BSON) addressed by an id. Two documents in one collection can have different fields. The whole object is stored and read as one unit, so "a user with their addresses and settings" is one read with no join.

| Use when | Avoid when |
|---|---|
| Data is a tree read whole: profiles, catalog entries, CMS pages; fields vary per record or change often | Many-to-many relationships and cross-document queries. You either duplicate data and fight update anomalies, or join in application code and fight N+1 queries. |

Engine and distribution: MongoDB uses WiredTiger, a B-tree engine with secondary indexes. A MongoDB replica set has one primary; a sharded cluster splits collections by a chosen shard key (hashed or ranged). Firestore runs on Spanner.

Systems: MongoDB, Couchbase, Amazon DocumentDB, Firestore. PostgreSQL `jsonb` covers many document needs inside a relational database.

Document vs relational is the question "embed or normalize?". If children are always read with the parent, embed them. If they are queried on their own or shared across parents, normalize them. See [Normalization and Denormalization](../03-data-modeling/05-normalization.md).

#### Wide-column

Rows grouped under a partition key, which picks the node. Inside a partition, rows are sorted on disk by clustering columns. Columns are sparse. You design one table per query, not one table per entity.

| Use when | Avoid when |
|---|---|
| Sustained high write rate; data grouped by a key and read as a sorted range (a user's feed, a device's readings); queries known up front; linear growth to petabytes | Ad hoc queries and joins. A query that does not supply the partition key must ask every node. Changing the query pattern later means rewriting the data. |

```sql
-- Query: latest 20 messages in a chat room, newest first
CREATE TABLE messages_by_room (
  room_id  uuid,        -- partition key: picks the node
  sent_at  timestamp,   -- clustering column: sorts rows inside the partition
  msg_id   uuid,
  body     text,
  PRIMARY KEY ((room_id), sent_at, msg_id)
) WITH CLUSTERING ORDER BY (sent_at DESC, msg_id ASC);

-- Messages by user as well? No join exists. Create messages_by_user
-- and write every message to both tables.
```

`msg_id` is in the key so that two messages with the same timestamp do not overwrite each other.

Engine and distribution: LSM (see [LSM Trees](04-lsm-trees.md)). Cassandra and ScyllaDB hash the partition key onto a token ring and replicate leaderlessly. Bigtable and HBase split rows into sorted key ranges, each served by one server at a time. Cassandra 5.0 added storage-attached indexes (SAI), which make some non-key filters practical, but a query that touches every node is still slow.

Systems: Cassandra, ScyllaDB, Bigtable, HBase. DynamoDB's partition key plus sort key gives the same modeling style.

> [!WARNING]
> The partition key decides what is queryable, what is a full scan, and which partitions get hot. Choosing it is the key-design problem in [Index Fundamentals](../03-data-modeling/07-index-fundamentals.md), and getting it wrong is the most common wide-column failure.

#### Columnar (OLAP)

Relational tables and SQL, stored column by column (step 1). Queries run vectorized: each operator processes a batch of column values at a time.

| Use when | Avoid when |
|---|---|
| Aggregations, BI dashboards, ad hoc analytics, reporting over billions of rows | Point reads and single-row updates; frequent small writes; serving as the system of record |

Engine and distribution: column files, append-mostly. Cloud warehouses separate compute from storage: data sits as columnar files on object storage, and compute clusters start on demand. ClickHouse writes immutable sorted parts and merges them in the background, an LSM-like design.

Systems: Snowflake, BigQuery, Redshift, ClickHouse (also low-latency analytics), Apache Druid, Apache Pinot, DuckDB (embedded).

> [!CAUTION]
> A warehouse is a derived store, loaded from the OLTP source of truth by batch ETL or CDC. Writing user-facing transactions directly into it is a category error.

#### In-memory and cache

Key-value in RAM, often with data structures: Redis has lists, sets, sorted sets, hashes, streams, and HyperLogLog. Reads take microseconds on the server; the network round trip dominates.

| Use when | Avoid when |
|---|---|
| Caching hot reads, rate-limit counters, leaderboards (sorted sets), sessions, pub/sub, short-lived coordination state | Being the only copy of data you cannot rebuild; datasets much larger than RAM |

Engine and distribution: hash tables and structures in RAM, with optional snapshots (RDB) and an append-only file (AOF). Redis Cluster splits keys into 16,384 hash slots by CRC16 and assigns slots to primaries. Memcached has no server-side clustering; clients pick a server by consistent hashing.

Systems: Redis, Valkey (the Linux Foundation fork of Redis 7.2), Memcached, Hazelcast.

The hard parts of caching are invalidation and stampede protection, covered in [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md). Redis internals are in [Redis Internals](05-redis-internals.md).

#### Search

Documents indexed into an inverted index: a map from each term to the list of documents that contain it. Queries match terms and rank results by relevance (BM25 by default in Lucene).

| Use when | Avoid when |
|---|---|
| Full-text search, typo tolerance, faceted product search, autocomplete, log search | Being the source of truth; frequent updates to the same documents |

Engine and distribution: Lucene writes immutable segments and merges them in the background. A new document becomes searchable after the next refresh (1 s by default in Elasticsearch), so search is near-real-time. An update writes a new copy and marks the old one deleted. An index is split into shards with replicas, and a query goes to every shard and merges the results.

Systems: Elasticsearch, OpenSearch, Solr, Vespa, Algolia.

A search cluster is a derived index fed from the source of truth. Reindexing after a mapping change is routine work to plan for. Internals are in [Inverted Index](../09-specialized-structures/03-inverted-index.md).

#### Time-series

Measurements keyed by series (a metric name plus labels) and timestamp. Writes append at the current time; old points do not change. Reads scan a time range of one or more series.

| Use when | Avoid when |
|---|---|
| Metrics, monitoring, IoT sensor data, market ticks: a high rate of timestamped points read by recent window, with retention and downsampling | Changing historical points; joins across unrelated series; ad hoc queries by non-time fields; unbounded label values |

Engine and distribution: time-partitioned and LSM-like. Prometheus keeps recent samples in memory with a write-ahead log and cuts 2-hour blocks to disk that are later compacted. Gorilla compression stores timestamps as delta-of-delta and float values as XOR with the previous value, about 1.4 bytes per sample. Data is sharded by series and time window.

Systems: Prometheus, VictoriaMetrics, InfluxDB, TimescaleDB (a PostgreSQL extension). ClickHouse and Druid are also used here.

The reason to pick a time-series database is its built-in retention, downsampling, and compression. A wide-column table can hold the same model.

#### Graph

Nodes and edges, each with properties, queried by traversal.

| Use when | Avoid when |
|---|---|
| Multi-hop queries of variable depth: fraud rings, recommendation paths, data lineage, permission graphs | Fixed one- or two-hop relationships (a foreign key or adjacency table is enough); bulk scans; very high write rates |

The cost of a traversal is the number of edges it follows, not the size of the graph. Neo4j stores direct pointers from each node to its edges ("index-free adjacency"), so each hop is a pointer lookup. In SQL each hop is a join through an index, and a query of unknown depth needs a recursive CTE. Both visit the same edges: friends of friends of friends with 300 friends each is up to 27 M edges in either system.

Engine and distribution: native adjacency storage (Neo4j) or a graph layer on another store (JanusGraph on Cassandra, HBase, or ScyllaDB). Splitting a large graph across machines without cutting many edges is hard, so most graph databases scale reads with replicas and keep the graph on one machine or a few.

Systems: Neo4j, Amazon Neptune, JanusGraph, TigerGraph, Dgraph.

"Users have many posts" needs a foreign key, not a graph database.

#### Object (blob) storage

A key mapped to a large, opaque object over an HTTP API. Objects are written and replaced whole; there is no in-place partial update (S3 Express One Zone allows appends).

| Use when | Avoid when |
|---|---|
| Images, video, backups, data-lake files (Parquet), build artifacts, the origin behind a CDN | Many tiny objects read with low latency; partial updates; queries inside objects without a separate index |

Engine and distribution: objects are split and erasure-coded across disks, racks, and zones. S3 is designed for 11 nines of durability and has had strong read-after-write consistency since December 2020.

Systems: Amazon S3, Google Cloud Storage, Azure Blob Storage, Ceph, MinIO.

> [!TIP]
> Store the bytes in object storage and the metadata and object key in a relational or key-value table. Large blobs inside an OLTP database inflate its WAL, backups, replication traffic, and buffer pool.

#### Other families

- Ledger: an append-only history where each entry includes a hash of the previous one, so tampering is detectable. Use it when "who changed what, when, provably" is a requirement. Amazon QLDB reached end of support in July 2025; the usual replacement is an append-only table with a hash chain in PostgreSQL, or immudb.
- Vector: approximate nearest-neighbor search over embeddings, for semantic search and retrieval-augmented generation. Usually a derived index next to the source of truth. pgvector, Pinecone, Milvus, Weaviate, Qdrant. Background: [word2vec](../../ai/word2vec.md).
- The log as the store: in event sourcing, a durable ordered log (Kafka) is the system of record, and every other store is a view built from it. See [Messaging and Streams](../08-async/01-messaging-and-streams.md).

### Step 3: engine from the read/write ratio

The data model does not pick the engine. The read/write ratio does.

![The RUM trade-off between read, update, and memory overhead](assets/storage-families/04-rum-triangle.svg)

The RUM conjecture (Athanassoulis et al., 2016): an access method has three overheads, read (R), update (U), and memory or space (M), and can minimize at most two of them.

- B-tree: low read and space overhead. Pays on writes: each update rewrites a page in place, which is random I/O. Read-heavy OLTP uses it.
- LSM tree: low write cost, because writes are sequential appends. Pays on reads: a lookup may check several sorted files (Bloom filters skip most of them), and compaction adds background I/O. Write-heavy wide-column and time-series stores use it.
- Hash or in-memory index: fast reads and writes. Pays in RAM, and cannot serve range scans. Caches use it.

The same relational model runs on both engines: PostgreSQL on a B-tree, CockroachDB and TiDB on LSM engines (Pebble, RocksDB). MyRocks puts an LSM engine under MySQL in Percona Server and MariaDB.

How each engine writes and reads, and the amplification numbers, are in [Database Storage Engines](03-database-storage-engines.md) and [LSM Trees](04-lsm-trees.md).

### Step 4: distribution from scale and failure needs

Once data outgrows one machine, or one machine's failure is not acceptable, the family needs a way to spread data.

![Four ways to spread data across machines](assets/storage-families/05-distribution-models.svg)

1. Single leader: one node takes all writes and streams its log to followers, which serve reads that may be stale. One writer gives one order of writes. Write throughput is capped by one machine, and an asynchronous follower promoted after a crash can lose the leader's last writes. PostgreSQL, MySQL, a MongoDB replica set.
2. Multi-leader: one leader per region, each accepting writes and replicating to the others asynchronously. Local writes are fast in every region. Two regions can write the same key at once, so conflicts need a rule: last-write-wins or CRDTs. DynamoDB global tables, CouchDB, multi-region active-active setups.
3. Leaderless quorum: the client or a coordinator writes to W of N replicas and reads from R. When W + R > N, every read set overlaps every write set, so at least one replica read holds the latest acknowledged write. No failover step. Needs read repair and background anti-entropy. Cassandra, ScyllaDB.
4. Sharding: split data by key (hash or range) so capacity and write throughput grow with machine count. Each shard still uses model 1, 2, or 3 inside. Cross-shard joins and transactions are expensive or missing.

Each family has a usual choice: relational is single-leader, wide-column is leaderless and sharded, NewSQL is sharded with a Raft or Paxos group per shard. Each one has exceptions, so say "usually". Replication mechanics and quorum edge cases are in [Replication](../05-scaling-data/01-replication.md); shard keys and rebalancing are in [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md).

### Step 5: the decision procedure

![Decision tree from access pattern to storage family](assets/storage-families/06-decision-tree.svg)

1. Analytical scans and aggregates over millions of rows, with minutes-old data acceptable: columnar warehouse.
2. Otherwise it is OLTP. Multi-row transactions, joins, or queries that will change: relational. Most designs stop here.
3. Every read uses one known key:
   - The value is a large blob (media, files): object storage.
   - Otherwise: key-value.
4. A dominant query shape other than the key:
   - Full-text match and relevance: search.
   - Multi-hop traversal of variable depth: graph.
   - Points appended and read by time window: time-series.
   - Nested records with varying fields, read whole by id: document.
   - Known partition key plus a sorted range, at very high write rates: wide-column.

Two rules sit outside the tree:

- Reads too hot for the chosen family: add a cache in front. Do not switch families.
- Several leaves apply: use several families, one per access pattern, with one source of truth (next step).

Ask these early; each answer can change the result:

| Question | What it changes |
|---|---|
| Read/write ratio and peak QPS? | B-tree vs LSM; one node vs sharded |
| Total data size and hot working-set size? | In memory vs disk; cache size |
| Query shapes fixed and known, or ad hoc? | Wide-column or key-value vs relational |
| Strong consistency, or is stale data acceptable? | Single-leader vs leaderless; where a cache is safe |
| Latency target at p50 and p99? | In memory vs disk; whether replicas can serve reads |
| Can this data be rebuilt from elsewhere? | Cache vs system of record |
| Growth: 10 times in a year, or flat? | Scale up vs shard now |

### Several families in one system

A news feed needs relational tables for users and follows, a cache for timelines, search for posts, and a warehouse for analytics. Using several families on purpose is polyglot persistence. The hard part is keeping the copies consistent.

![Dual writes compared with change data capture](assets/storage-families/07-dual-write-vs-cdc.svg)

The top half of the figure is a dual write: the application writes to the database and then to the search index, in two separate calls.

- No transaction spans the two writes. A crash between them leaves the stores different.
- No order holds across them. Two concurrent updates can land in opposite orders in the two stores.
- When write 1 commits and write 2 times out, the stores stay different until someone notices.

The bottom half is the fix. One store is the source of truth: the only store the application writes for that entity. The database already records every change in order in its log (the PostgreSQL WAL, the MySQL binlog). Change data capture (CDC), for example Debezium publishing to Kafka, turns that log into a stream. Search, cache, warehouse, and graph each consume the stream and build their own view.

- One write path. The database log is already ordered and durable.
- Derived stores can be dropped and rebuilt by replaying the stream from a snapshot.
- A failed consumer falls behind and catches up. It cannot corrupt the source of truth.

When the event needs a different shape from the row, the transactional outbox does the same job: write an event row in the same transaction and publish it from there. Both are covered in [Messaging and Streams](../08-async/01-messaging-and-streams.md); their failure modes are in [Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md).

### Applying the procedure

URL shortener. Writes are `short_code → long_url`; reads are billions per day, always by `short_code`, and entries never change. OLTP, no joins, one known key: key-value. Entries are immutable, so a cache or CDN in front reaches a hit rate near 100%. Click analytics is a different pattern (counting by code and time), so each redirect emits an event into a stream that feeds a time-series or columnar store. At 100 M links of 500 B each (50 GB), one PostgreSQL table would also work; key-value is chosen for predictable latency as reads grow, not because relational fails at this size.

News feed. Users, posts, and follows are relational and queried in many ways: relational is the source of truth. Building a timeline with joins on every app open is too slow, so timelines are precomputed per user into a cache or wide-column table (fan-out on write, in [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md)). "Search posts" is a relevance query: search, fed by CDC. Engagement analytics: columnar warehouse, fed by CDC. One source of truth and three derived stores.

Metrics and observability. Metrics are points appended and read by time window, with retention: time-series. Logs need full-text and faceted search: search. Traces are large, written once, rarely read: object storage, with trace ids and attributes indexed in search.

People you may know. Profiles read by id: key-value or document. Suggestions need friends of friends. If the depth is variable and deep, use a graph database. If it is always two hops, an adjacency table in the relational store plus a batch job is simpler and cheaper. State the depth assumption out loud, because the choice turns on it.

## 5. Logical vs Physical

The logical unit a developer works with is stored as a different physical unit on disk:

| Family | Logical unit | Physical storage |
|---|---|---|
| Relational (PostgreSQL) | Row in a table | Tuple in an 8 KB heap page; indexes are separate B-trees that point to the tuple |
| Relational (MySQL InnoDB) | Row in a table | Entry in a 16 KB leaf page of the clustered B-tree on the primary key |
| Key-value (DynamoDB) | Item, up to 400 KB | Entry in the B-tree of one partition, copied to three replicas in three zones |
| Document (MongoDB) | Document, up to 16 MB | BSON value in a WiredTiger B-tree, compressed per block |
| Wide-column (Cassandra) | Partition of sorted rows | Pieces in several SSTables (immutable sorted files) until compaction merges them |
| Columnar (ClickHouse) | Table column | One compressed file per column in each data part; a sparse index entry per 8,192 rows |
| Columnar (Snowflake) | Table | Micro-partitions of 50 to 500 MB uncompressed, stored column by column on object storage |
| Search (Lucene) | Document | Postings lists in immutable segments; deletes are bits in a per-segment bitmap |
| Time-series (Prometheus) | Series | Compressed chunks in 2-hour blocks on disk; recent samples in memory with a WAL |
| Object (S3) | Object under a key | Erasure-coded fragments across devices and zones; key metadata in a separate index |
| Cache (Redis) | Key | Entry in an in-memory hash table; optional RDB snapshot and AOF file |

The same split applies across stores. One logical entity, such as a product, exists physically in the PostgreSQL row (source of truth), a Redis key (cache), an Elasticsearch document (search), and Parquet files in the warehouse. Only the first is authoritative. The others are copies with lag.

## 6. Variants and Settings

### Settings that change the consistency guarantee

| System | Setting | Default | Effect |
|---|---|---|---|
| PostgreSQL | `synchronous_standby_names`, `synchronous_commit` | Async replication; local commit is durable | With a synchronous standby, a commit waits for the standby, so failover loses no acknowledged write |
| MongoDB | `writeConcern`, `readConcern` | `w: "majority"` (since 5.0), read concern `local` | `local` reads can return data a failover later rolls back; `majority` reads cannot |
| DynamoDB | `ConsistentRead` | `false` (eventually consistent) | `true` reads from the leader replica and costs twice the read capacity |
| DynamoDB global tables | Consistency mode | Multi-region eventual, last-write-wins | Multi-region strong consistency mode (2025) trades write latency for no conflicts |
| Cassandra | Consistency level per query | Drivers default to `LOCAL_ONE` | `LOCAL_QUORUM` for both reads and writes gives W + R > N inside one data center |
| Elasticsearch | `refresh_interval` | 1 s | Lower makes writes visible sooner and costs indexing throughput |
| Redis | `appendonly`, `appendfsync` | AOF off; `everysec` when on | With `everysec`, a crash loses up to about 1 s of writes |
| S3 | None | Strong read-after-write | A read after a successful PUT returns the new object |

### Variants that blur the families

| Variant | What it adds | Cost |
|---|---|---|
| PostgreSQL extensions (`jsonb`, full-text `tsvector`, pgvector, TimescaleDB, PostGIS) | Document, search, vector, time-series, and geo queries in one database | Shares one primary's CPU, I/O, and buffer pool; weaker than a dedicated system at scale |
| NewSQL (Spanner, CockroachDB, TiDB, YugabyteDB) | SQL and ACID with writes that scale out | Each write waits for a consensus round; cross-range transactions need two-phase commit |
| HTAP (TiDB with TiFlash, SingleStore) | OLTP and OLAP in one product | Analytical load and transactional load still compete for the cluster |
| Serverless and managed (DynamoDB on-demand, Aurora, Neon) | No capacity planning; storage separated from compute | Cost per request at steady high load; vendor lock-in |
| Lakehouse table formats (Iceberg, Delta Lake) | Warehouse tables as open files on object storage | Small-file compaction and table maintenance are your job |

## 7. Failure Modes

| Failure | Cause | Metric or alert |
|---|---|---|
| OLTP latency spikes during reports | Analytical queries run on the primary and evict hot pages from the buffer pool | Buffer cache hit ratio; p99 latency during report windows; long-running query count |
| Hot partition | Partition key with skew (a celebrity user, a `null` key) | Per-partition throughput vs median; DynamoDB throttled requests |
| Oversized partition | Partition key without a time bucket, so one partition grows forever | Cassandra partition size above ~100 MB; `nodetool tablestats` max partition |
| Reads slow down after deletes | Cassandra tombstones scanned before compaction removes them | Tombstones per read; warnings at 1,000 and query failure at 100,000 by default |
| Derived stores drift | Dual writes with partial failure | Reconciliation job: row counts and checksums between source and copy |
| Primary disk fills | A stalled CDC consumer holds a PostgreSQL replication slot, so the WAL cannot be removed | Retained WAL bytes per slot; set `max_slot_wal_keep_size` |
| Data lost on cache restart | Cache used as the only copy | Any write path that does not reach a durable store; cache eviction count |
| Search results stale or missing | CDC lag, failed bulk requests, mapping conflicts | Consumer lag in seconds; bulk indexing error rate; source vs index document count |
| Time-series memory blowup | A label with unbounded values (user id, request id) creates millions of series | Active series count; series created per minute |
| Slow object reads | Many small objects, or many requests on one key prefix | S3 503 SlowDown errors; request rate per prefix vs 3,500 PUT and 5,500 GET per second |

> [!WARNING]
> A replication slot with no consumer keeps every WAL segment from the slot's position onward. A CDC connector that stops on a Friday can fill the primary's disk by Monday and stop all writes. Alert on retained WAL and cap it with `max_slot_wal_keep_size`.

## 8. What This Does Not Solve

- The procedure picks a family. It does not design the schema, the partition key, or the indexes. See [Access Patterns and Keys](../03-data-modeling/01-access-patterns-and-keys.md) and [Index Fundamentals](../03-data-modeling/07-index-fundamentals.md).
- It does not make derived stores consistent with the source. They lag, and the design must state how much lag each read path accepts.
- It does not give transactions across families. A write to PostgreSQL and a read from Elasticsearch are never one atomic view.
- It does not remove the need to size and test. "Cassandra scales linearly" holds only with a partition key that spreads load.

Fail open or closed:

| Situation | Choice |
|---|---|
| Source of truth unavailable | Fail closed for writes. Serving reads from replicas or cache is allowed only where stale data is acceptable. |
| Search cluster down | Fail open: hide search or fall back to a limited database query with a strict timeout |
| Cache down | Fail open to the database, with load shedding so the miss traffic does not take the database down too |
| Warehouse or analytics pipeline down | Fail open: the user path does not depend on it; backfill from the log later |
| CDC consumer stopped | Derived stores serve stale data; alert on lag before retention or disk limits are reached |

## 9. Numbers

Row vs column for one aggregate:

```text
Table:        1 B payments, 5 columns, ~200 B per row
Row store:    SUM(amount) reads every row       = 1 B × 200 B = 200 GB
Column store: reads only amount (8 B)           = 1 B × 8 B   =   8 GB
              after ~5x compression             ≈ 1.6 GB
At 1 GB/s:    ~200 s  vs  ~1.6 s
```

Metrics platform sizing:

```text
1 M series × 1 sample / 10 s     = 100 K samples/s
Gorilla compression ≈ 1.37 B/sample
100 K × 1.37 B × 86,400 s        ≈ 11.8 GB/day  ≈ 1.1 TB per 90 days
Same samples as PostgreSQL rows (~50 B each, before indexes) ≈ 430 GB/day
```

Latency and limits worth remembering (order of magnitude, same region):

| Operation | Typical value |
|---|---|
| Redis or Memcached GET | ~0.1 to 0.5 ms, mostly network |
| PostgreSQL indexed point read, page in memory | ~1 ms including network |
| DynamoDB point read | Single-digit ms |
| Cassandra read at `LOCAL_QUORUM` | A few ms at p99 when well modeled |
| Elasticsearch query | 10 to 100 ms |
| S3 Standard first byte | Tens to low hundreds of ms; S3 Express One Zone single-digit ms |
| Warehouse query | Seconds to minutes |
| PostgreSQL / InnoDB page | 8 KB / 16 KB |
| DynamoDB item / MongoDB document max | 400 KB / 16 MB |
| DynamoDB per-partition throughput | 3,000 read units and 1,000 write units per second |
| Redis Cluster hash slots | 16,384 |
| Cassandra partition guideline | Under ~100 MB |
| Elasticsearch shard size guideline | 10 to 50 GB |
| S3 request rate per prefix | 3,500 writes/s and 5,500 reads/s |
| S3 durability design | 11 nines |
| Prometheus block / default retention | 2 h / 15 days |

## 10. Interview Use

Introduce storage choice once the access patterns and scale are on the board, before drawing boxes labeled "DB". Write each access pattern as a concrete query, then derive the family from it.

A spoken frame:

1. "The dominant pattern is reading a room's latest messages by `room_id`, at 200 K writes/s."
2. "That is a known partition key plus a sorted range at a high write rate, so wide-column."
3. "The engine is LSM because writes dominate. Distribution is leaderless and sharded by `room_id`, with `LOCAL_QUORUM` for reads and writes."
4. "Users and memberships stay in PostgreSQL as the source of truth; message search is Elasticsearch fed by CDC."

| Prompt | Families |
|---|---|
| URL shortener | Key-value plus cache or CDN; events to time-series or columnar for click counts |
| News feed | Relational source of truth; timelines in cache or wide-column; search and warehouse via CDC |
| Chat | Wide-column for messages by conversation; relational for users and memberships |
| Metrics and logging | Time-series for metrics; search for logs; object storage for traces |
| Video platform | Object storage for bytes behind a CDN; relational or key-value for metadata |
| Payments or ledger | Relational with serializable or carefully locked transactions; append-only history table |
| Product catalog with search | Document or relational source; search index via CDC |

Questions and answers:

| Question | Weak answer | Strong answer |
|---|---|---|
| "SQL or NoSQL?" | Picks one | NoSQL is four unrelated families. Give the access pattern, then pick the model, engine, and distribution separately. |
| "Why not PostgreSQL for everything?" | "It does not scale" | Often you should. Leave it for a named reason: single-key writes beyond one primary, full-text relevance at scale, deep traversal, petabyte scans. |
| "This read path is slow. Different database?" | Switches to a faster family | A hot read is a cache or index problem. Change families only when the write path or the data shape is wrong. |
| "How does the search index stay in sync?" | The application writes to both | CDC from the database log; the index is a derived view that can be dropped and rebuilt. |
| "Wide-column and columnar, same thing?" | Yes | Opposite. Wide-column is row-oriented OLTP by partition key; columnar is column-oriented OLAP. |
| "B-tree or LSM?" | Names one | Read-heavy with range scans: B-tree. Write-heavy ingestion: LSM, paying read amplification that Bloom filters reduce. |
| "Where do uploaded videos go?" | In the database | Object storage for the bytes, metadata and object key in the database, CDN in front. |

Mistakes that cost points:

- Naming a product before the access pattern that requires it.
- Using a cache or search index as the only copy of data.
- Keeping two stores in sync with dual writes.
- Picking a graph database for a one-hop relationship.
- Choosing a partition key without checking for skew.

## 11. Quick Reference

| Family | Model | Use when | Avoid when | Engine, distribution | Examples |
|---|---|---|---|---|---|
| Relational | Typed tables, joins, ACID | Relationships, transactions, ad hoc queries | Single-key writes beyond one primary | B-tree; single leader, then shard | PostgreSQL, MySQL, Spanner |
| Key-value | Value by one key | Lookups by known key at large scale | Any query not by key | Varies; usually hash partitioned | DynamoDB, Aerospike, FoundationDB |
| Document | Nested records by id | Trees read whole; varying fields | Many-to-many, cross-document queries | B-tree; sharded by shard key | MongoDB, Couchbase, Firestore |
| Wide-column | Partition key plus sorted clustering columns | High write rate, known queries | Ad hoc queries, joins | LSM; leaderless or range-sharded | Cassandra, ScyllaDB, Bigtable |
| Columnar | Tables stored by column | Aggregates over billions of rows | Point reads, OLTP | Column files; compute separate from storage | Snowflake, BigQuery, ClickHouse |
| In-memory | Keys and structures in RAM | Cache, counters, leaderboards, sessions | Only copy of data | RAM; hash slots | Redis, Valkey, Memcached |
| Search | Inverted index | Full-text, fuzzy, faceted search | Source of truth | Immutable segments; shards plus replicas | Elasticsearch, OpenSearch |
| Time-series | Points by series and time | Metrics, IoT, retention | Changing history, high-cardinality labels | Time-partitioned, LSM-like | Prometheus, VictoriaMetrics, TimescaleDB |
| Graph | Nodes and edges | Variable-depth traversal | Fixed shallow relations, scans | Adjacency; hard to shard | Neo4j, Neptune |
| Object | Key to large blob over HTTP | Media, backups, data lake | Tiny objects at low latency | Erasure-coded | S3, GCS, Azure Blob |

```text
1. OLTP or OLAP?                 OLAP -> columnar warehouse
2. OLTP: start at relational;    leave only for a named scale limit or data shape
3. Model from the dominant access pattern (key, range, text, traversal, time)
4. Engine from read/write ratio: read-heavy B-tree, write-heavy LSM, hot+rebuildable RAM
5. Distribution from scale and failure: single leader, multi-leader, quorum, shards
6. Several families -> one source of truth, others derived by CDC; never dual writes
```

```text
W + R > N          read set overlaps write set (leaderless quorum)
RUM                minimize at most two of read, update, memory overhead
row store          few rows, all columns     (OLTP)
column store       few columns, all rows     (OLAP)
```

## 12. Related Notes

- [Write-Ahead Logging and Crash Recovery](02-write-ahead-logging.md) for durable commits and recovery.
- [Database Storage Engines](03-database-storage-engines.md) for heap pages, B-tree indexes, and the buffer pool.
- [LSM Trees](04-lsm-trees.md): the write-optimized engine end to end.
- [Redis Internals](05-redis-internals.md) and [Redis as a Distributed System](06-redis-as-a-distributed-system.md): the in-memory family in depth.
- [Access Patterns and Keys](../03-data-modeling/01-access-patterns-and-keys.md) and [Index Fundamentals](../03-data-modeling/07-index-fundamentals.md): keys, partition keys, and indexes.
- [Normalization and Denormalization](../03-data-modeling/05-normalization.md): embed or normalize.
- [Replication](../05-scaling-data/01-replication.md) and [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md): the distribution step in depth.
- [Transaction Isolation and MVCC](../06-consistency/01-transaction-isolation-and-mvcc.md): what ACID buys.
- [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md): the cache layer, invalidation, stampedes.
- [Messaging and Streams](../08-async/01-messaging-and-streams.md) and [Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md): CDC, outbox, and keeping derived stores correct.
- [Inverted Index](../09-specialized-structures/03-inverted-index.md): the search family's internals.
