# Storage Families

## 1. How a database locates data

An application fetches a payment by ID to show a receipt. The receipt needs the amount, status, and timestamp from one record. A monthly report sums the amount across many payments. Both operations use the same data. The receipt benefits from finding one row quickly. The report benefits from reading the amount column without fetching the other fields in every row.

![The same payments grouped by row and by column](assets/storage-families/02-row-vs-column.svg)

In the figure, the row layout groups the fields of payment 3. The column layout groups the three amounts, so `SUM(amount)` can read those values together. Real engines read pages or blocks and can reuse cached data. The figure shows which values are grouped, rather than a count of physical I/O requests.

The **data model** defines the records and relationships the application works with. The **storage engine** controls how the database finds, reads, and updates those records. The **distribution** controls which machines hold each piece and which copies must participate in an operation. PostgreSQL and CockroachDB both present relational tables. PostgreSQL normally stores rows in a heap and can find them through a B-tree index. CockroachDB stores keys in an LSM-based engine and replicates ranges of keys across machines. A columnar warehouse can also present relational tables and SQL while grouping values by column on disk. [CockroachDB storage layer](https://www.cockroachlabs.com/docs/stable/architecture/storage-layer)

![Model, engine, and distribution across four database products](assets/storage-families/01-three-decisions.svg)

PostgreSQL and CockroachDB in the figure share a relational model. They differ in how they lay out data and place writes. Snowflake shows how a relational interface can serve analytical scans from a column layout. Cassandra's partition and clustering keys describe which rows to group and order. That use of **wide-column** is separate from the **columnar** layout in the warehouse row. The umbrella term **NoSQL** covers several models, so ask for the query and guarantees a product provides.

The receipt is a small **transactional** access pattern, often called OLTP. The report is an **analytical** access pattern, often called OLAP. A workload can need both. The data model, on-disk layout, and placement each affect a different part of the cost.

## 2. Storing application records

### Relational tables and transactions

A relational database stores facts in tables with typed columns. A receipt can fetch the payment by `payment_id` and join it to the order by `order_id`. An index can locate a small set of matching rows. A transaction groups changes so they finish together, and constraints enforce rules such as a unique payment attempt per order and request token. This is a useful starting point when the application has facts that must change together or when the queries on those facts will evolve. PostgreSQL and MySQL are examples.

The costs depend on the access paths you maintain. Adding an index for a new lookup can avoid a scan, but each relevant write must update that index. A report that reads most of the table can still compete with short transactions for I/O and memory. If a single write leader reaches its limit, read replicas can absorb suitable reads. Increasing write capacity may require partitioning and deciding which transactions must stay within one partition. Distributed relational systems such as Spanner and CockroachDB preserve SQL and transactions while distributing data. Coordination across locations and partitions adds latency.

In PostgreSQL, a secondary index entry normally points to a row version in a separate heap. In MySQL's InnoDB, the clustered primary-key index stores the row in its leaf pages. A secondary index stores the primary key and uses it to reach the row. That makes a wide InnoDB primary key more expensive when several secondary indexes repeat it. [PostgreSQL index-only scans](https://www.postgresql.org/docs/current/indexes-index-only-scans.html) · [InnoDB clustered and secondary indexes](https://dev.mysql.com/doc/refman/8.4/en/innodb-index-types.html)

Scale one leader while it has headroom. Add replicas when suitable reads are the limit, and split write ownership when the leader cannot sustain the write workload. Vitess and Citus are examples of distributing MySQL and PostgreSQL workloads. Test the joins and transactions that cross shard boundaries before committing to the shard key.

### Key-value lookups

A typical key-value operation supplies a complete key, such as `session:9f2c`, and retrieves the stored value. Hash partitioning can send that lookup directly to the partition responsible for the key. This is useful for sessions, URL mappings, and idempotency records when the caller already knows what to fetch. For idempotency, check that the store can claim the key only if absent and retain the outcome for the retry window. A fast lookup alone cannot enforce that rule.

Looking up every session belonging to a user needs an additional access path unless all the user's sessions are already grouped under a key. Some services also support secondary indexes, ordered keys, or transactions. Compare the operations and guarantees a candidate provides. DynamoDB and FoundationDB, for example, offer different query and transaction capabilities under a key-value-oriented interface. A single key receiving most requests can still overload its serving partition.

| Candidate | Good starting point | Cost or limit to test |
| --- | --- | --- |
| DynamoDB | Managed known-key traffic with conditional writes and explicitly modelled access paths | Hot keys, index maintenance, and consistency of each read path |
| FoundationDB | Ordered key ranges and transactions on keys | The application or a layer builds the record and index model |
| Redis | Memory-resident values and atomic data-structure operations | RAM cost, eviction, and persistence if a key holds authoritative data |

A DynamoDB table read can request strong consistency where supported. A global secondary index read is eventually consistent, so an alternate lookup through that index can lag a successful table write. Compare the exact read path. [DynamoDB read consistency](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/HowItWorks.ReadConsistency.html) · [FoundationDB data modelling](https://apple.github.io/foundationdb/data-modeling.html)

### Documents and nested records

A product document might hold a title and a bounded list of variants. A read by `product_id` can fetch the fields needed for the product page from one record. A document database such as MongoDB also understands the fields inside that record and can index selected paths. An opaque key-value store can serve the same page by ID. The need to query or update fields independently is a reason to compare richer database capabilities.

Embedding works well when nested data is bounded and usually read and changed with its parent. If inventory for a SKU is shared across many pages, embedding the inventory count in each document creates several copies to update. Keep the inventory fact in an authoritative record and derive any display copies from it. PostgreSQL with `jsonb` is another candidate when most of the workload uses relational constraints and only some fields need a flexible shape. [Normalization and Denormalization](../03-data-modeling/05-normalization.md)

MongoDB stores BSON documents. In a WiredTiger deployment, documents and indexes occupy storage pages, so saving a nested object avoids a join but still incurs I/O and index maintenance. A replica set has a primary for writes. Sharded queries can target shards when they supply the relevant shard-key fields.

For an accepted write that must survive failover, consider the write concern and durability configuration. For a subsequent read, choose its read concern and routing separately. Many-to-many relationships and predicates spanning several documents are reasons to compare a relational design, especially when the same facts must change together. [WiredTiger](https://www.mongodb.com/docs/manual/core/wiredtiger/) · [MongoDB shard keys](https://www.mongodb.com/docs/manual/core/sharding-shard-key/) · [MongoDB read concern](https://www.mongodb.com/docs/manual/reference/read-concern/)

### Wide-column partitions and sorted ranges

In a Cassandra-style table, the **partition key** groups rows and determines placement. **Clustering columns** order the rows within a partition. A table for chat history can group by `room_id` and order by `sent_at` and `msg_id`. Given a room ID, the coordinator can route the read to the replicas for that partition and retrieve its newest entries in order. The message ID gives rows with the same timestamp a stable order and distinct keys.

Given only `sender_id`, the same table provides no direct route to all messages from that sender. A second table grouped by sender can serve that query. Each message now needs a second maintained representation, and edits and deletions need to reach both. A secondary index can be a candidate if it serves the required query at the expected scale. Cassandra and ScyllaDB use partition-oriented models. Bigtable also serves ordered key ranges, with a different placement and replication design. [Cassandra data modelling](https://cassandra.apache.org/doc/latest/cassandra/developing/data-modeling/data-modeling_rdbms.html) · [Cassandra primary keys and clustering order](https://cassandra.apache.org/doc/latest/cassandra/developing/cql/ddl.html)

#### A message through Cassandra's replicas and files

![A Cassandra write from the partition key to three replicas and through a replica's commit log, memtable, flush, and compaction](assets/storage-families/10-cassandra-write-path.svg)

The coordinator hashes the partition key to a **token**, a position used to find the replica set. The example uses replication factor three in one data centre. A write is sent to all three replicas. Each replica records the mutation in its commit log and updates an in-memory table, or **memtable**. A flush writes an immutable sorted file, called an **SSTable**.

A read may combine data from a memtable and several files. Compaction merges files and rewrites data in the background. This is why a sustained insert workload can suit Cassandra, and why disk headroom and compaction affect tail latency. [Cassandra replication](https://cassandra.apache.org/doc/latest/cassandra/architecture/dynamo.html) · [Cassandra storage engine](https://cassandra.apache.org/doc/latest/cassandra/architecture/storage-engine.html)

With `LOCAL_QUORUM` in this example, the coordinator needs two local acknowledgements. A read at the same level needs two local replica responses, so its response set overlaps an acknowledged write's set under stable membership. With one replica unavailable, two can still respond. With only one available, the operation cannot reach quorum. The overlap alone does not establish linearizable behaviour under concurrent writes or timestamp conflicts. Decide separately what the commit-log sync policy must guarantee on power loss. [Cassandra tunable consistency](https://cassandra.apache.org/doc/latest/cassandra/architecture/dynamo.html#tunable-consistency)

For a known partition key and small sorted range, measure partition sizes, requests to the hottest replicas, and how many SSTables each read touches. A delete writes a **tombstone**, a marker that suppresses older data. Reads crossing many deletes can scan many markers before finding enough live rows. Track tombstones scanned and pending compactions. Benchmark partition sizes against the workload before settling on an operating limit. Cassandra 5.0's storage-attached indexes (SAI) can support additional predicates. A query lacking the partition key can still contact many nodes, so test fan-out and selectivity. [Cassandra tombstones](https://cassandra.apache.org/doc/latest/cassandra/managing/operating/compaction/tombstones.html) · [Cassandra SAI](https://cassandra.apache.org/doc/latest/cassandra/developing/cql/indexing/sai/sai-overview.html)

Cassandra and ScyllaDB expose similar query-oriented models. Bigtable and HBase organise rows by ordered key ranges, so prefixes and steadily increasing row keys affect which range gets the writes. DynamoDB's partition and sort key can serve a similar application query through a managed interface. Compare replica placement, consistency, and operations separately from the query shape. [Bigtable schema design](https://cloud.google.com/bigtable/docs/schema-design) · [HBase data model](https://hbase.apache.org/book.html#datamodel)

## 3. Scans, search, and other specialised access paths

### Columnar analytics

A columnar engine can read only the columns needed for a report. For one billion payments at 200 bytes per row, an illustrative full row scan touches 200 GB of row data. Reading just an 8-byte amount column touches 8 GB of uncompressed values. This comparison assumes a full scan with no covering index, pruning, or compression and omits storage overhead. A suitable index can narrow the row-store scan. A columnar engine can also skip groups excluded by filters and compress values of the same type together.

This layout suits large scans and aggregates. An individual record read may instead need to find and assemble values from several columns. If reports meet their target on the transactional database, a separate warehouse adds another copy to maintain. If reports interfere with writes and can accept lag, a derived columnar store can isolate their I/O and compute. ClickHouse, Snowflake, and BigQuery are examples. Hybrid systems can maintain a column representation alongside a transactional one when both workloads need the same data.

Column stores can compress repeated values and execute a filter or aggregate over a batch of values at a time. Appending a large batch tends to suit this layout. Replacing one field repeatedly may trigger more work, such as writing new parts and merging them later. Check the implementation and test update frequency alongside scan performance.

| Layout example | Where it fits | What to compare |
| --- | --- | --- |
| ClickHouse MergeTree | Sustained ingestion and interactive analytics | Sorted parts, pruning by sort key, background merges |
| Snowflake or BigQuery | Managed warehouse with a separate analytical workload | Bytes scanned, compute isolation, and ingestion freshness |
| DuckDB | Local or embedded analytical queries over files | Host memory and concurrency needs |
| TiDB with TiFlash | Transactional tables with a columnar replica for analytics | Replica freshness and resource contention |

An open table format such as Iceberg can organise analytical files in object storage and record which files make up a table snapshot. The query engine, ingestion path, and file maintenance still need explicit ownership. [ClickHouse MergeTree](https://clickhouse.com/docs/engines/table-engines/mergetree-family/mergetree) · [TiFlash](https://docs.pingcap.com/tidb/stable/tiflash-overview/) · [Iceberg table format](https://iceberg.apache.org/spec/)

### Search and vector retrieval

An **inverted index** maps analysed terms to the documents that contain them. A search for `red shoes` can find the candidate documents from their term lists, apply filters, then rank the matching results. PostgreSQL supports indexed full-text search and ranking, and `pg_trgm` can support similarity and leading-wildcard searches. A dedicated search engine such as Elasticsearch or OpenSearch becomes a candidate when required relevance, query latency, or isolation is hard to achieve alongside transactions. It adds index maintenance and a delay before a committed source edit becomes searchable. [Inverted Index](../09-specialized-structures/03-inverted-index.md) · [PostgreSQL text search and ranking](https://www.postgresql.org/docs/current/textsearch-controls.html) · [PostgreSQL text search indexes](https://www.postgresql.org/docs/current/textsearch-indexes.html) · [PostgreSQL trigram indexes](https://www.postgresql.org/docs/current/pgtrgm.html)

![How an edit adds a search document to a new segment, hides the old version, and is later merged](assets/storage-families/12-search-segments.svg)

A Lucene-style shard writes immutable **segments**. Editing a message adds an indexed replacement and marks the old version deleted in the index. After a refresh, searches use the new view, and later merging can reclaim old entries. Many edits can therefore consume indexing and merge bandwidth. A search targeting several shards also has to gather and combine their results. Facets, typo tolerance, and autocomplete can justify a dedicated index when their relevance or latency targets require it. Size the write path as well as the query path. [Lucene index architecture](https://lucene.apache.org/core/10_3_1/core/org/apache/lucene/index/package-summary.html) · [Elasticsearch near-real-time search](https://www.elastic.co/docs/manage-data/data-store/near-real-time-search)

A **vector index** serves a different operation. Given an embedding, it finds nearby embeddings, often with an approximate search that exchanges some recall for lower query cost. Compare the fraction of relevant results found, latency at the expected corpus size and filter selectivity, and how quickly new or deleted items are reflected. An extension such as pgvector can keep this access path with the source records. A separate index can give it its own capacity and scaling at the cost of synchronisation.

For example, plain keyword search can retrieve a message containing the name of an error. An embedding index can find messages that describe the same symptom in different words. Measure relevance using labelled queries and test the required permission filters. pgvector and Milvus are two starting points with different operating models. [Embedding background](../../ai/word2vec.md)

### Time-series ranges and retention

A time-series store groups samples by series and time. For CPU utilisation on one host, it can locate that series and read only chunks covering the requested hour. A wide-column table keyed by device and time can serve a similar range query. A time-series engine becomes more attractive when the workload also needs automatic retention, compression of neighbouring samples, or precomputed summaries at coarser intervals. Prometheus, VictoriaMetrics, and TimescaleDB serve different variants of this workload.

Each distinct label combination can form a separate series. Adding `request_id` as a metric label may create a new series for every request, increasing the amount of metadata and the work of cross-series queries. Estimate active series count as well as samples per second. High-cardinality records that must remain individually searchable may fit a log or analytical store better.

![A host's recent samples in memory, older blocks on disk, and a one-hour query over two sources](assets/storage-families/11-time-series-chunks.svg)

In the Prometheus example, recent samples live in an in-memory head and are backed by a write-ahead log. Older samples are written into time blocks with an index and compressed chunks. The query for one host over the last hour uses the current head and the block covering the earlier portion of the hour. A retention policy removes old blocks, and compaction can combine blocks. Other designs may partition by series or time and support different update and query models. A workload with frequent corrections of old records or arbitrary joins across business facts should also consider a transactional or analytical store. [Prometheus local storage](https://prometheus.io/docs/prometheus/latest/storage/)

For a retention estimate, one million series sampled every ten seconds produce 100,000 samples/s, or 8.64 billion samples/day. The two formats below are illustrative assumptions. Measure actual compression and account for indexes, replicas, compaction headroom, and the retention policy when sizing a deployment.

| Assumed bytes per sample | Per day | 90 days |
| --- | ---: | ---: |
| 1.4 B compressed sample payload | 12.1 GB | 1.09 TB |
| 50 B stored row before indexes | 432 GB | 38.9 TB |

### Graph traversal

A graph database stores nodes and edges and can follow relationships from a starting node. A lineage query might follow each downstream dependency until it reaches a target or hits a traversal bound. Neo4j is one example. A relational adjacency table with an index can often serve shallow, predictable lookups. Compare the candidates when variable-depth paths are both common and central to the product. Even with fast edge access, a node with many neighbours can expand the search quickly. Use expected degree, depth, and result limits when testing traversal cost.

A native graph layout can locate neighbours from adjacency information. The relational version can store edges in `edges(from_id, to_id)`, index `from_id`, and use a recursive query for a variable-depth traversal. Compare the number of candidate edges, filters, and network trips for the same query. If each hop can reach 300 fresh neighbours, a naive traversal can consider up to 27 million third-hop paths before pruning. A graph engine can reduce the cost of finding the next edges. The application still needs a stopping rule and a plan for traversals that cross partitions.

### Object storage

An object store such as S3 stores bytes under a key. Fetching `videos/42/master.mp4` retrieves the object or a range of it. Object storage fits large media, backups, and analytical files. Querying fields inside the bytes needs a reader or a separate index, and updating individual fields usually needs a different representation. The object store can own the video bytes while a relational table owns the title and access policy. A shared ID connects the facts, so the application needs a lifecycle for uploads and deletions.

Object stores may use replication, erasure coding, or both for durability. Erasure coding stores fragments with redundancy so some fragments can be lost and the object can still be reconstructed. Durability concerns whether bytes survive failures. A read-after-write guarantee answers whether the next reader can see the successful write. For example, S3 provides strong read-after-write consistency for object PUTs. That still leaves the application's metadata update as a separate operation.

For many small objects, measure request and first-byte latency separately from transfer throughput. Repeated requests may benefit from a CDN; watch throttling under the workload's request distribution. [S3 consistency](https://docs.aws.amazon.com/AmazonS3/latest/userguide/Welcome.html#ConsistencyModel) · [S3 performance](https://docs.aws.amazon.com/AmazonS3/latest/userguide/optimizing-performance.html)

### In-memory databases and caches

A **cache** is a role. A Redis entry keyed by `room:42:recent` can save repeated reads against the database if requests reuse that key and the result can tolerate the chosen freshness policy. Size it using the working set and measure hit rate. Data being immutable makes expiry simpler but does not guarantee that the next request will hit. If the cache is lost or evicted, the source must be able to handle the resulting misses or the application must shed load.

A deployment using an in-memory database as the authoritative store has a different contract and must specify persistence and acceptable loss. [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md)

Use a Redis sorted set to update one score and fetch the top ten without sorting all players on every read. An atomic increment can serve a rate limiter if the design also sets and enforces the counter's expiry. Memcached is a simpler candidate when the requirement is to fetch an opaque cached value and lose it safely. Evaluate memory use, eviction policy, and the result of miss traffic reaching the origin.

Redis can write snapshots (RDB) and an append-only file (AOF). A snapshot trades smaller periodic recovery points for loss of changes since the last snapshot if it is the only persistence. AOF's flush policy trades write cost against potential loss. Redis Cluster assigns keys to slots, and multi-key operations that need one slot constrain key placement. Co-locating too many hot keys can concentrate traffic. [Redis persistence](https://redis.io/docs/latest/operate/oss_and_stack/management/persistence/) · [Redis Cluster specification](https://redis.io/docs/latest/operate/oss_and_stack/reference/cluster-spec/) · [Redis as a Distributed System](06-redis-as-a-distributed-system.md)

### Durable logs and ledgers

A durable event log can own the sequence of events from which current state is rebuilt. This fits workloads that need replay and can retain the history or snapshots required for recovery. It incurs extra work when current state must be queried or projected. An append-only ledger preserves ordered accounting entries or an audit history. When tamper evidence is a requirement, design it explicitly. A hash chain can help detect changes if you can verify the chain against a trusted reference. An ordinary mutable balance table serves a different operation. [Messaging and Streams](../08-async/01-messaging-and-streams.md)

In event sourcing, a retained stream such as Kafka can store order events keyed by order ID, while a projection serves the current status. Verify that retention and replay can reconstruct the state you promise to recover. In a payments ledger, keep immutable debit and credit entries and enforce the balancing rule in the authoritative write. An audited record of past entries and a fast lookup of the current balance serve separate needs.

## 4. Engines, placement, and read guarantees

### Index maintenance and compaction

A **B-tree** maintains sorted index entries in pages. A lookup descends through the tree and a range read can continue through neighbouring entries. An insert can update the pages for the table and each affected index. The cost depends on how much of the working set is cached, where writes land, and how often the engine must persist changes.

An **LSM tree** collects writes in memory and flushes sorted runs to disk. **Compaction** merges those runs in the background. This can handle scattered writes efficiently, but keeping up with compaction consumes disk bandwidth and rewrites data. A point lookup may check multiple runs, and a sorted range read may need to merge results from them. Compare the read shape, write distribution, and sustained work after compaction starts. [Database Storage Engines](03-database-storage-engines.md) · [LSM Trees](04-lsm-trees.md)

A hash index can route a known-key lookup without walking sorted entries, but it does not maintain order for a range scan. Across all three choices, trade-offs include bytes read for one operation, update and background write work, and the memory or space needed to support them. The read/write ratio is a starting measurement. The shape of reads, concentration of writes, and space budget determine which trade-off matters.

### Partitioning and replication

**Partitioning** splits data across machines by key. **Replication** keeps copies of each partition so reads or writes can continue under the failures the system is designed to tolerate. Splitting messages by room puts each room's history together. Keeping replicas makes that partition available during some node failures. Copying a hot partition by itself does not divide its writes among independent partitions.

With a leader per partition, writes follow that leader. A follower can lag. With multiple writable regions, local writes can be faster, and concurrent updates need a conflict rule. In a leaderless design, a coordinator can send reads and writes to several replicas and wait for a specified number of responses. When the read and write sets are drawn from the same fixed membership of `N` replicas and `R + W > N`, the sets overlap. The read still needs a rule for selecting versions. Specify the failure and concurrent-write cases before choosing a consistency setting. [Replication](../05-scaling-data/01-replication.md) · [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md)

| Placement choice | What it helps | Cost or failure to test |
| --- | --- | --- |
| One leader per partition | One authority orders writes for that partition | Write capacity per leader and possible data loss if a lagging replica is promoted |
| Multiple writable regions | Accept local writes in several regions | Conflicts on the same key and visibility across regions |
| Leaderless replicas | A coordinator can gather replies from several replicas | Latency of the required replies, version reconciliation, and replica repair |
| Sharding | Spread distinct partition keys and grow capacity | Hot keys, skew, and coordination across shards |

Each shard can have its own replicas. For reads across regions, specify how stale a result may be and whether users must see their own writes after moving between regions. A managed service can remove some infrastructure tasks while leaving partitioning, backup recovery, quotas, and cost with the team.

State what success means at each interface. Acknowledging a write after a replica has durably stored it and making it visible to a query on that replica are different steps. In PostgreSQL with synchronous standbys, `synchronous_commit = on` waits for the required synchronous standbys to flush the write-ahead log (WAL) to durable storage. With `remote_apply`, it also waits for those standbys to replay the change so queries there can see the commit. Waiting at a later step can raise write latency or make progress depend on more components. [PostgreSQL synchronous commit modes](https://www.postgresql.org/docs/current/runtime-config-wal.html#GUC-SYNCHRONOUS-COMMIT)

## 5. Choosing storage for chat history

A chat service needs to append messages and fetch the latest 20 messages that a member can see in a room. Order them by `sent_at` and then by a stable `msg_id`. An acknowledged send must survive the node failure the service promises to tolerate. A retry with the same message ID must never create a second message. The sender needs a read path that can retrieve an acknowledged message immediately. If more than 20 newer messages have arrived, the sender needs to fetch it by ID instead of relying on the first page. Treat room membership as authoritative when deciding who may read.

### Start with an indexed relational table

Store one row per message and enforce a unique message ID within its agreed scope. A PostgreSQL B-tree on `(room_id, sent_at DESC, msg_id DESC)` can seek to the room and return rows in the requested order. Keeping the body in the table lets the index stay smaller, at the cost of fetching each selected row from the table.

```sql
CREATE INDEX messages_recent
    ON messages (room_id, sent_at DESC, msg_id DESC);

SELECT msg_id, sent_at, body
FROM messages
WHERE room_id = $1
ORDER BY sent_at DESC, msg_id DESC
LIMIT 20;
```

The index can serve the ordering without a separate sort if the planner chooses that path. Measure the p99 read and write latency with the index, WAL and replicas active, using the expected write mix and retained data. For a deployment using a read replica, send the author's immediate read to a path that can observe the committed write. Verify the write acknowledgement and failover policy separately. [PostgreSQL indexes and ordering](https://www.postgresql.org/docs/current/indexes-ordering.html)

### Express the same lookup in Cassandra

Here the partition key supplies the read route, and clustering columns supply the order within that partition. The Cassandra schema below uses the same sort order as the PostgreSQL query. The application checks membership before issuing either lookup.

```sql
CREATE TABLE messages_by_room (
    room_id uuid,
    sent_at timestamp,
    msg_id uuid,
    body text,
    PRIMARY KEY ((room_id), sent_at, msg_id)
) WITH CLUSTERING ORDER BY (sent_at DESC, msg_id DESC);

SELECT msg_id, sent_at, body
FROM messages_by_room
WHERE room_id = ?
LIMIT 20;
```

The question mark is a bind marker for a prepared CQL statement. The two queries can return the same results even though they get there differently. PostgreSQL seeks through a secondary index and can fetch message bodies from its heap. Cassandra routes to replicas of the room partition and can reconcile entries from memory and multiple SSTables on those replicas. Use the simple Cassandra schema to understand the read path. Estimate the busiest partition before choosing it for production. [Cassandra CQL SELECT](https://cassandra.apache.org/doc/latest/cassandra/developing/cql/dml.html)

### Size the busiest room

At an illustrative 200,000 inserts/s service-wide, first measure where writes land and whether the primary is already saturated. Consider two deployments with that same total. If the busiest room receives 20 inserts/s, a 15-minute slice at 500 stored bytes/message holds about 9 MB. If it receives 2,000 inserts/s, the slice holds about 900 MB. Those estimates exclude replication and secondary indexes.

```text
15 minutes = 900 seconds
20 inserts/s    × 900 s × 500 bytes =   9 MB
2,000 inserts/s × 900 s × 500 bytes = 900 MB
```

If the relational database meets the target with headroom, keep the simpler design. If a write leader saturates, compare partitioning the relational store with a partition-oriented store. Relational sharding can keep per-room transactions local when the relevant facts share a shard. A Cassandra-style table is another candidate when writes are independent and room-scoped reads dominate. It gives up relational joins and shared constraints across tables. In either design, hashing only `room_id` moves a hot room to a particular partition and leaves its load concentrated there.

![One time bucket for room 42 shown with and without write shards](assets/storage-families/08-room-partitions.svg)

A **time bucket** makes each period a separate partition. This limits retained data per partition and routes every new write for the room to the current bucket. A **write shard** spreads writes within that bucket. Derive it from a stable message ID. Keep the message ID, room and ordering timestamp fixed on retry so the same send targets the same row. If the API accepts retries that can change those fields, it needs a separate durable mapping from the retry token to the original row.

In the figure, eight shards average 250 writes/s and 112.5 MB each under an ideal even split at the hot-room rate. They are a candidate to test. Check skew and physical replica placement. Several logical shards may still share a machine.

In a Cassandra-style layout the partition key becomes `(room_id, bucket_start, shard)` and the clustering order remains `(sent_at DESC, msg_id DESC)`. To retrieve the latest 20, read up to 20 from each shard in the newest time bucket, merge by timestamp and ID, and stop once you have 20. If there are fewer, visit older buckets until the limit or retention boundary.

This assumes the bucket comes from the same immutable timestamp used for ordering. With eight shards, the latest bucket can require eight reads and up to 160 candidate rows. For subsequent pages, carry both sort fields in the cursor and apply the same cutoff to each relevant shard. [Access Patterns and Keys](../03-data-modeling/01-access-patterns-and-keys.md)

Choose the write acknowledgement and the read route from the required failure and freshness cases. Test the author's read immediately after acknowledgement while a replica is down. For the partitioned design, return the message locator with the send response so the sender can address that row without querying all shards.

A history merge that receives an error from one shard cannot certify a complete latest-20 result. If the product permits partial history, mark it explicitly. Otherwise return an error or retry within the request budget. Measure p99 history latency with the expected shard fan-out and replicas under load, as well as write headroom during compaction. The reason to switch is a measured limit that the new design relieves at an acceptable read and operating cost.

If the comparison favours moving existing history, backfill the target by room and time window, replicate in-flight changes from a known position, and compare recent pages and deletion state before routing reads over. Keep a single authority for writes until cutover and define how to recover the old path if the switch fails.

### Add search and reporting where their workloads justify it

For frequent message-text queries, an inverted index can spare the engine from testing every body. If PostgreSQL still owns messages, start by testing its full-text search against the required relevance and p99 latency while normal writes continue. Consider a separate search index if it can satisfy requirements the current service misses, or if indexing and searches need independent capacity. Authorise results against current membership and message visibility before returning bodies or snippets. A lagging search document is unsuitable as the authority for a permission or deletion decision.

Reporting on room activity needs a different read. For a small workload, query a replica or maintain daily counts if those results meet the reporting needs. If analysts regularly scan many days and filter by several dimensions, send the required facts to a columnar store. The transactional path can continue if the warehouse falls behind. Report users need to know the last complete interval.

### Follow an edit into the search index

The message store owns the body and its version. Membership records own access. The search document is a **projection**, a copy arranged to serve search that can be rebuilt from authoritative state and retained changes. If the application writes the message store and the search index in separate calls, the source can commit while the search request times out. The index may have applied the change before its reply was lost.

**Change data capture** (CDC) streams committed changes from the source log. With a transactional outbox, a source transaction records the data change and its event together, and a relay publishes the event afterward. For a PostgreSQL source, a relay can consume changes from logical decoding or publish a transactional outbox. If Cassandra owns messages, choose and test that source's capture path for replay, deletes, and source versions. The two write paths need their own correctness and recovery checks.

The consumer may see a retry after it applied the original update, so index using a stable document ID and compare the source version before replacing the stored copy. [Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md)

![A committed edit reaches search, then a delayed retry arrives after a newer version](assets/storage-families/09-search-edit-versions.svg)

In the figure, search initially has version 6 of message `m17`. The source commits version 7 while search can still return 6. The search write for 7 times out, and version 8 later reaches search. The delayed retry of 7 must leave 8 in place. Elasticsearch can enforce this ordering with external versioning. Search visibility still depends on a refresh. Handle deletes with the same ordering rule, retaining a version or deletion marker for as long as an older event can be replayed. [Elasticsearch index API](https://www.elastic.co/docs/api/doc/elasticsearch/v8/operation/operation-index)

To launch search, take a source snapshot consistent with a known change-stream position. Load the snapshot, then apply changes after that position. Compare sampled versions and deletions with the source, track lag against the freshness budget, and try representative queries before shifting search traffic. Keep the original read route or a scoped fallback during rollout. If a consumer falls behind the retained history, start from a new snapshot and position. Monitor both search lag and the source cost of maintaining the stream. A stalled PostgreSQL replication slot can retain WAL and consume disk.

Set an alert threshold and plan for a fresh snapshot if a retention cap invalidates the slot. Give the database and search owners an agreed lag budget, a recovery procedure, and a way to disable search independently of sending messages.

## 6. Comparing candidates in a review

Start by naming the operation, its inputs, its required result, and what must be true after success. Eliminate designs that cannot enforce that rule or meet the required visibility. For the remaining candidates, compare the work on the read path and the write path, including added indexes, replicas, copies, and background jobs. Name the most likely bottleneck, what you would measure, and what would change your recommendation.

Before picking a product, record the peak read and write rates, the share handled by the busiest key, and the hot working set. Name the required result order, acceptable staleness, p99 latency target, and what counts as a successful write during failure. Then compare growing the current store, adding an access path, and moving the workload. The simplest design that meets the measured target is a useful baseline.

### Records and physical layouts

These examples map an application record to one concrete implementation. Engine and placement choices vary by product and deployment.

| Application unit | Example layout | Consequence for a lookup |
| --- | --- | --- |
| SQL row | Heap row reached through a B-tree in PostgreSQL, clustered-index leaf in InnoDB | A secondary lookup has a different final hop |
| Key-value item | DynamoDB item routed by partition key | Direct route with the required key. An alternate lookup needs its own access path. |
| Nested document | BSON document and field indexes in MongoDB's WiredTiger | Index selected paths to read or update matching documents |
| Sorted partition | Cassandra rows across memtables and SSTables at the replicas | Route by partition key and reconcile records when reading |
| Analytical table | ClickHouse data parts or Snowflake micro-partitions with column data | Read selected columns and skip parts that predicates exclude |
| Search document | Terms and postings in Lucene segments | Find candidate IDs, then filter, rank, and combine results |
| Time series | Prometheus head and compressed chunks in time blocks | Read only matching series and intervals |
| In-memory key | Redis value, with optional RDB snapshots or AOF | Fetch from memory and recover according to the persistence policy |
| Object | Bytes addressed by an object key | Fetch an object or byte range. Fields inside the object need another access path. |

### Use and avoid by family

| Family and examples | Use when | Poor fit or limit to test |
| --- | --- | --- |
| Relational · PostgreSQL, MySQL, Spanner | Joins, transactions, changing queries | Saturated write leader, costly cross-shard work |
| Key-value · DynamoDB, FoundationDB | Known-key reads and conditional updates | Hot keys, new predicates, atomic operations outside the product's supported scope |
| Document · MongoDB, Couchbase | Bounded nested records read and changed together | Many-to-many links, independent child access |
| Wide-column · Cassandra, ScyllaDB, Bigtable | Known partition and sorted range, heavy ingestion | Ad hoc joins and filters, hot or oversized partitions |
| Columnar · ClickHouse, Snowflake, BigQuery, DuckDB | Scan and aggregate selected columns | Repeated small updates, latency-sensitive single-record reads |
| Search · Elasticsearch, OpenSearch, Lucene | Terms, relevance, facets, autocomplete | Freshness after updates, especially if reads need authoritative state |
| Vector · pgvector, Milvus | Nearest neighbours with measured recall and filters | Exact match or exhaustive results, expensive low-selectivity filters |
| Time-series · Prometheus, VictoriaMetrics, TimescaleDB | Series and time windows, rollups, retention | High cardinality, unrelated joins, frequent historical changes |
| Graph · Neo4j, Neptune | Variable-depth traversal is central to the workload | Shallow fixed hops, unbounded fan-out |
| Object · S3, GCS, Azure Blob | Whole objects or byte ranges, media, backups, analytical files | Many tiny low-latency reads, structured field access |
| In-memory or cache · Redis, Valkey, Memcached | Hot values, bounded working set, data-structure operations | Eviction, costly misses, durability requirements beyond configuration |
| Durable log · Kafka | Replay an event history and maintain projections | Frequent current-state queries without a projection |
| Ledger · relational append-only journal | Preserve and verify accounting or audit history | A mutable current balance queried by itself does not serve historical verification |

### Settings that change the contract

| Product | Setting or choice | Effect to verify |
| --- | --- | --- |
| PostgreSQL | `synchronous_commit` and `synchronous_standby_names` | Whether acknowledgement waits for local flush, remote flush, or remote replay, and what happens when the required standby is unavailable |
| MongoDB | `writeConcern` and `readConcern` | Which writes are acknowledged by a majority and which committed data a read can observe |
| DynamoDB | `ConsistentRead` or the global-table consistency mode | Which paths support strong reads and whether the design needs cross-Region strong consistency |
| Cassandra | Read and write consistency levels and commit-log sync policy | How many local responses success needs and when a write is durable on a replica |
| Elasticsearch | `refresh_interval` or `refresh=wait_for` for an indexing request | How long an indexed write can take to become searchable and what waiting does to the write path |
| Redis | `appendonly` and `appendfsync` | Recovery and potential data loss after a crash, versus per-write persistence cost |

Compare the consistency level and durability for the specific deployment. These settings answer different questions. Check defaults and supported combinations against the version and topology you plan to run. [MongoDB write concern](https://www.mongodb.com/docs/manual/reference/write-concern/) · [DynamoDB global tables](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GlobalTables.html) · [Elasticsearch refresh parameter](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/refresh-parameter)

### Diagnose the design under load

| Symptom | Check first |
| --- | --- |
| Cassandra room history slows after deletion or expiry | Tombstones scanned, SSTables touched per read, and pending compactions |
| Reports coincide with a spike in transactional p99 | Scan I/O, query concurrency, and buffer-cache hit rate during the report window |
| Writes throttle while cluster averages look healthy | Traffic and bytes on the busiest partition and its replicas |
| Search results are stale or missing | Consumer lag, refresh delay, rejected bulk items, mapping conflicts, and source-to-index versions |
| The primary loses disk space while CDC stalls | WAL retained by each slot. Verify restart and snapshot procedures against the retention budget. |
| Cache outage overloads the source | Origin requests and p99 during misses. Test request coalescing and load shedding. |
| Metrics storage grows faster than samples per second | Active series and rate of new label combinations |
| Object reads slow under a burst | First-byte latency, request distribution, and throttling responses |

If the authoritative store cannot accept writes under its configured guarantees, fail the write. Serve from an older copy only where the read contract allows it. A search outage can hide search or fall back to a bounded database query if the source has headroom. If reporting is late, expose the latest complete interval. A primary write and a derived-store read are separate operations, so define their freshness contract explicitly.

### Transfer the decision to other workloads

| Workload | Two plausible paths | What decides |
| --- | --- | --- |
| URL redirect at 100 million links | Indexed relational table or durable key-value store | 500 B per link is about 50 GB before indexes and replicas. Measure peak redirect traffic, key reuse, and atomic creation. Cache hit rate depends on the traffic distribution. |
| News feed | Indexed joins at read time or precomputed per-user timelines | Measure fan-out and read latency. Precomputation adds work on writes and can lag. Posts remain authoritative in their own store. |
| Observability | One analytical system or time-series metrics plus searchable logs and object-stored traces | Separate range/rollup, text filtering, and trace fetch by ID. Retention and label cardinality affect cost. |
| Recommendations | Indexed adjacency table or graph store | Check traversal depth and degrees, and whether results must reflect recent changes or can be computed in batches. |

## 7. Marketplace storage exercise

A marketplace reads product pages by ID, offers ranked text search, and aggregates months of sales. Inventory must never go negative. A price edit must take effect at checkout as soon as the edit is acknowledged. Search can lag up to 30 seconds. Sketch the first deployment and explain which path you would split out first. Name two failures the design must handle and one measurement that could change your decision.

<details><summary>Compare with a worked answer</summary>
<p>Start with authoritative product prices, inventory, and orders in a relational database. Checkout reads the current price and reserves stock under a transaction or conditional update that enforces nonnegative inventory. Define the concurrency rule for an edit and checkout that overlap. A checkout that starts after the edit is acknowledged uses the edited price. A product page can read the same store by ID. A document model is plausible for the product page when variants are nested and bounded, but the stock reservation still needs a store and operation that enforce its rule.</p>
<p>Try indexed search in the database and measure relevance and load. If search needs independent capacity, build a derived index with a 30-second freshness budget. Search can show an older displayed price within that budget. Checkout reads the authoritative price and handles any discrepancy explicitly. If indexing falls behind, flag or disable stale search results according to the product contract. If a checkout response is lost, retry with the same operation token instead of reserving stock again.</p>
<p>Compare reporting on a replica with loading a columnar store. Measure how many bytes typical reports scan and whether running them raises transactional p99 latency. Choose one change at a time and draw the authoritative write path and its derived reads. A common mistake is letting checkout accept the price returned by search.</p>
</details>

Related notes cover [access patterns and keys](../03-data-modeling/01-access-patterns-and-keys.md), [index fundamentals](../03-data-modeling/07-index-fundamentals.md), [indexes, copies, and caches](../03-data-modeling/02-indexes-copies-and-caches.md), [write-ahead logging and recovery](02-write-ahead-logging.md), [transaction isolation](../06-consistency/01-transaction-isolation-and-mvcc.md), and [Redis internals](05-redis-internals.md).
