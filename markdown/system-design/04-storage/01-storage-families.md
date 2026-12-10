# Storage Families

## 1. Storing a payment and its receipt

Checkout records payment `p18` for `$40` and marks order `701` paid. Both changes must commit together. Store the payment and order as rows in one database so a transaction can enforce that rule. A support agent who opens `p18` needs the committed amount, so the first design can read it from the same database by payment ID.

The customer also downloads a PDF receipt. Store the PDF under an object key and keep that reference in the receipt record for `p18`. The database decides which receipt is current. The object store serves the PDF identified by the reference.

A report sums payments for one merchant. Start with the same payment table. A query that reads too many rows may need an index to reach the relevant rows. A report that regularly scans most of the table may benefit from a copy organized for scanning amounts. Estimate how many rows each read touches and specify how soon a correction must appear. Those two facts help choose between improving the existing read path and maintaining another one.

These choices belong to four separate layers of a storage system:

| Layer | What it decides | Example in checkout |
| --- | --- | --- |
| **Data model** | The records and operations available to the application. | Relational tables for orders and payments, or an object key for a PDF. |
| **Storage engine** | The pages, indexes, and sorted files that implement those operations. | PostgreSQL's B-tree and heap, or an LSM engine's memtable and SSTables. |
| **Storage interface** | How a caller addresses stored bytes. | Block volumes, filesystem paths, or object keys and byte ranges. |
| **Distribution** | Which machines own each slice of data and which hold replicas. | A primary database replicating to a standby, or shards split by merchant. |

Because these layers are independent, one data model can run on different engines, interfaces, and replication schemes. A relational database can store tables in files on a block volume and replicate them to another machine. [Database Storage Engines](03-database-storage-engines.md) · [Replication](../05-scaling-data/01-replication.md)

## 2. Choosing a model for application records

| Payment ID | Merchant | Paid at | Amount (USD) | Receipt note |
| --- | ---: | --- | ---: | --- |
| `p18` | 42 | 09:02 | 40 | red shoes |
| `p17` | 42 | 09:02 | 7 | blue shoes |
| `p16` | 42 | 09:01 | 12 | red coat |
| `p19` | 99 | 09:03 | 25 | shoe laces |

An **access pattern** specifies the inputs, the data to read or change, and the expected result. Fetching `p18` supplies an ID. Listing merchant 42's latest two payments supplies a merchant, a sort order, and a limit. Recording a payment also has to update its order in the same commit. [Access Patterns and Keys](../03-data-modeling/01-access-patterns-and-keys.md)

### Relational tables

Checkout needs payment `p18` and order `701` to commit together, and support looks up `p18` by ID.

![A B-tree on payment ID finds p18 in a leaf and follows its address to slot 1 of heap page 1842.](assets/storage-families/21-relational-layout.svg)

**(1)** PostgreSQL's **B-tree** is an ordered index. A lookup follows the index down to the entry for `p18`, where it finds row address `(1842, 1)`.

**(2)** PostgreSQL stores table rows in pages in an area called the **heap**. Page 1842, slot 1 holds the row, including merchant 42 and amount 40. InnoDB can store that row in the leaf of its primary-key index. The application still queries a relational table in both cases. [Database Storage Engines](03-database-storage-engines.md#8-how-other-storage-engines-organize-the-same-work)

Model orders and payments as records with stable primary keys. A foreign key identifies the order related to a payment, and a query can join to the order by that reference. When a processor confirms `p18`, a transaction can insert the payment and mark order `701` paid together. A unique confirmation key prevents recording a duplicate, while locking the order or conditionally changing its state serializes competing confirmations. Any charge at the processor has its own idempotency boundary. [PostgreSQL transactions](https://www.postgresql.org/docs/18/tutorial-transactions.html) · [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md)

Choose a relational store when shared rules need constraints and transactions or when several joins and filters read the same facts. An extra index speeds up a lookup at the cost of updating that index on every matching write, and large scans remain bounded by how many table pages they read. [Index Fundamentals](../03-data-modeling/07-index-fundamentals.md)

### Key-value storage

When callers already know the exact key they want, such as `receipt:p18`, a key-value store skips joins and schema lookups.

![A lookup for receipt:p18 misses the memtable, checks a relevant sorted file, and follows its block index to the value.](assets/storage-families/22-key-value-layout.svg)

**(1)** The caller supplies the full key `receipt:p18`. In the illustrated RocksDB-style engine, the in-memory table of recent writes, called a **memtable**, misses. A sorted file called an **SSTable** covers the key. A **Bloom filter** can rule out a file if the key is definitely absent; here it returns a possible match.

**(2)** The file's index selects block 4, where the engine finds `receipt:p18`. The range and separator labels abbreviate the shared `receipt:` prefix. [RocksDB overview](https://github.com/meta/rocksdb/wiki/RocksDB-Overview) · [LSM point lookups](04-lsm-trees.md#5-skipping-files-with-bloom-filters)

Choose the key layout from the reads it must support. A hash-partitioned store locates a known key such as `receipt:p18`. An ordered local engine such as RocksDB can also seek to a key and scan forward across a range. A distributed service can combine both ideas: DynamoDB routes by partition key and queries items for merchant 42 in sort-key order, for example by encoding time and payment ID in the sort key. That gives the same partition-local range pattern as the wide-column example below. If `merchant_id` lives only inside the opaque value, finding merchant 42's receipts requires a scan or a separate read path. [DynamoDB sort-key queries](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Query.KeyConditionExpressions.html)

Single-key **conditional inserts** let a key-value store claim a retry or deduplication key only if it is absent, so at most one competing worker wins. If the business change cannot commit in the same atomic operation, handle crashes after the claim with an explicit recovery flow. Adding a secondary index can also change freshness: in DynamoDB, a strongly consistent base-table read sees a committed write immediately while an asynchronously updated global secondary index can still omit it. [DynamoDB conditional writes](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Expressions.ConditionExpressions.html) · [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md) · [Checking when the new index sees a commit](../03-data-modeling/02-indexes-copies-and-caches.md#checking-when-the-new-index-sees-a-commit)

### Document storage

A receipt carries a total alongside a small list of line items (`items.sku`) that checkout writes and displays together.

![A nested SKU index finds receipt p18. Its total and embedded line item share one document boundary.](assets/storage-families/23-document-layout.svg)

**(1)** An index on `items.sku` includes entries for values inside the document's item array, so `shoe-red` leads directly to receipt `p18`. **(2)** The item and total live inside one record, so a MongoDB single-document update changes both atomically and readers observe one document version. [MongoDB embedding](https://www.mongodb.com/docs/manual/data-modeling/embedding/) · [Multikey indexes](https://www.mongodb.com/docs/manual/core/indexes/index-types/index-multikey/) · [Atomicity](https://www.mongodb.com/docs/manual/core/write-operations-atomicity/)

Choose a document boundary when nested data stays bounded and is usually read or updated together. Storing every receipt for a merchant inside one document breaks that rule: the array grows without bound, concentrates unrelated writes on one record, adds multikey index entries on every append, enlarges document rewrites, and runs into MongoDB's 16 MiB BSON size cap. Keep shared facts such as inventory under one authority, and verify the replica write concern and read concern needed for callers to see recent writes. [MongoDB write concern](https://www.mongodb.com/docs/manual/reference/write-concern/) · [Read concern](https://www.mongodb.com/docs/manual/reference/read-concern/) · [BSON document limit](https://www.mongodb.com/docs/manual/reference/limits/#mongodb-limit-BSON-Document-Size)

If PostgreSQL already owns the receipt, keep shared columns such as `order_id` relational and store the variable line-item payload in `jsonb` with a GIN index for containment queries. Test a dedicated document store when nested queries or updates dominate and sharding by receipt spreads writes across nodes, while accounting for the joins and foreign-key checks that move into application code. [PostgreSQL JSON indexing](https://www.postgresql.org/docs/current/datatype-json.html#JSON-INDEXING) · [MongoDB sharding](https://www.mongodb.com/docs/manual/sharding/)

### Wide-column storage

Merchant 42's dashboard asks for its latest two payments under sustained write volume.

![Merchant 42 routes to its replica set. Within the partition the rows are ordered by paid_at and payment_id, so the latest two are p18 and p17.](assets/storage-families/24-wide-column-layout.svg)

**(1)** In a Cassandra-style table keyed by `((merchant_id), paid_at, payment_id)`, the **partition key** `merchant_id` routes the query to one partition's replicas. **(2)** The **clustering columns** order rows within that partition. In descending order by time and ID, merchant 42's first two records are `p18` and `p17`, while merchant 99 routes elsewhere. The engine buffers writes in memory, flushes sorted files, and merges them through **compaction**, so a read may reconcile memory and multiple files. [Cassandra key design](https://cassandra.apache.org/doc/latest/cassandra/developing/data-modeling/data-modeling_rdbms.html) · [Cassandra storage engine](https://cassandra.apache.org/doc/latest/cassandra/architecture/storage-engine.html) · [LSM Trees](04-lsm-trees.md)

![PostgreSQL seeks a merchant index and fetches two rows. Cassandra routes by merchant ID and reads two rows in clustering order. Both return p18, then p17.](assets/storage-families/15-payment-read-paths.svg)

PostgreSQL serves the same request with an index ordered by `(merchant_id, paid_at DESC, payment_id DESC)`. Add a second query for "latest by payer" and PostgreSQL maintains a payer index on each write. In the Cassandra layout, keeping that read within one partition requires a separate payer-keyed table maintained as a derived copy of the merchant-keyed table.

Because all of merchant 42's writes land on one partition, a busy merchant can saturate that partition's size or write rate. Splitting the partition key with a time bucket and a hash-derived write shard spreads writes across partitions, at the cost of reading the top candidates from each shard in the current bucket and merging them on reads. [Checking size, skew and hot keys](../03-data-modeling/01-access-patterns-and-keys.md#7-checking-size-skew-and-hot-keys) works through the bucket sizing, shard-count math, and cross-shard merge rules.

Choose a wide-column layout when known partition-local ranges and sustained writes dominate. Measure p99 on the busiest partition while compaction and anti-entropy repair run: deletes and TTL expirations leave **tombstones** that range reads must scan past until compaction safely removes them after repair syncs lagging replicas. Verify both the quorum consistency level and whether replicas flush commit logs to disk before replying. [Tombstones and snapshots](04-lsm-trees.md#7-tombstones-and-snapshots) · [Deletes, and the value that comes back](../05-scaling-data/05-leaderless-replication.md#10-deletes-and-the-value-that-comes-back)

### Scaling beyond one relational writer

Start checkout on one relational primary, and change the store or topology only when measured load exposes a specific limit. If checkout writes grow 20×, separate write-path bottlenecks (CPU, storage I/O, WAL flush waits, or lock contention on one hot row) from operational limits on multi-terabyte tables (vacuum progress, schema-change locking, and restore duration). [Write-Ahead Logging](02-write-ahead-logging.md) · [Vacuuming the heap](03-database-storage-engines.md#vacuuming-the-heap-and-its-indexes)

| What limits checkout | Change to test | Impact on `p18` and order `701` |
| --- | --- | --- |
| Read queries crowd the primary. | Fix query plans or indexes; offload reads that tolerate replica lag. | The primary still commits both rows together and handles every write. |
| Multi-TB tables miss maintenance or restore windows. | Partition the table by time or prune old rows. | Both rows keep one database transaction, and one writer still handles all writes. |
| Independent merchants saturate one writer. | Shard SQL by `merchant_id` if the busiest merchant fits on one shard. | Both rows route to merchant 42's shard for one local commit. A lookup by payment ID now needs a shard route or fan-out. |
| Atomic writes must span shards. | Test distributed SQL (such as Spanner) or sharded SQL with two-phase commit (such as Vitess) against the p99 budget. | The database commits across shards by coordinating replicated shard groups, which raises commit latency as participants and network distance grow. |
| Users in distant regions need local low-latency writes. | Compare single-region primary, cross-region consensus, and multi-leader or leaderless multi-DC writes. | Cross-region consensus preserves strict invariants at higher commit RTT; local multi-region writes lower latency and require conflict resolution. |
| Known key and range patterns dominate, and single-store atomics cover the write rule. | Test a partitioned key-value or wide-column store under peak load and background compaction. | Keep related changes inside a supported atomic scope (for example, DynamoDB single-region `TransactWriteItems`), or model an explicit workflow whose intermediate states are acceptable. |

A shard key also bounds database constraints: a processor confirmation ID that must be unique across all merchants needs cross-shard enforcement once rows split by `merchant_id`. [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md#12-transactions-that-cross-shards) · [Distributed Transactions](../06-consistency/03-distributed-transactions.md) · [Multi-Region and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md) · [Multi-Leader Replication](../05-scaling-data/04-multi-leader-replication.md)

## 3. Adding an index, a copy, or another store

The **authoritative write** decides the current state. For `p18`, the payment database accepts or rejects a correction. Evaluate every secondary read path separately by the rows it touches and the maximum staleness it can tolerate.

| Change | Use it when | Check before making the choice |
| --- | --- | --- |
| Add an index in the source | The same engine can serve the operation with a better route to the data. | Extra write work and visibility on the actual read path. |
| Add a derived copy | The read needs a different layout or independent capacity. | Freshness target, durable change delivery, delete handling, and rebuild from the source. |
| Change the authoritative store | The current store has a measured limit on the core workload. | Which write rules still hold, where coordination moves, and the live backfill and cutover plan ([Resharding without downtime](../05-scaling-data/02-partitioning-and-sharding.md#14-resharding-without-downtime)). |

### Following a correction into a report

Before noon, merchant 42's three payments sum to `40 + 7 + 12 = 59`. At 12:00, the primary database corrects `p18` from 40 to 35, bringing the total to 54. If the application tries to send a second write directly to the reporting warehouse and crashes right after the primary commit, the correction is durable in the source while the warehouse silently stays stuck at 59.

![The source commits p18 version 2 at 12:00 and the application crashes. A durable change lets the warehouse update the total from 59 to 54 at 12:05, four minutes past the deadline.](assets/storage-families/34-payment-correction-replay.svg)

**(1)** Avoid application dual-writes by capturing committed changes durably from the source, either via log-based **change data capture (CDC)** or a **transactional outbox** table updated in the same commit as `p18`.

**(2)** The warehouse applies `p18` version 2 at 12:05. Making that apply idempotent by version (and retaining versioned delete markers long enough to reject replayed older writes) lets retries and replays converge on 54.

Every derived copy introduces a freshness contract tracked by its **watermark**, the latest source position through which all relevant changes are visible without gaps. If the report requires every correction within one minute, the warehouse misses its 12:01 deadline and the service must fall back to a fresher path or report the total as unavailable. If the replay window expires, rebuild the copy from a source snapshot paired with its log position. The exact same contract governs a payer-keyed Cassandra table, a search index, or a vector index. For the full outbox, CDC, idempotent-projector, and backfill mechanics, see [Copying a fact next to the read](../03-data-modeling/02-indexes-copies-and-caches.md#4-copying-a-fact-next-to-the-read), [Transactional Outbox](../06-consistency/03-distributed-transactions.md#15-the-transactional-outbox), and [Derived Data: Failure Modes and Repair](../08-async/03-derived-data-failure-modes.md).

Lag can also appear inside one database system: a PostgreSQL standby can flush a commit record to disk and still serve the older value until replay applies it. Check separately what a write waits for, what survives a crash, and when the chosen read path reflects the commit. [Standby flush and replay](02-write-ahead-logging.md#73-when-the-primary-acknowledges-the-client) · [PostgreSQL synchronous commit modes](https://www.postgresql.org/docs/current/runtime-config-wal.html#GUC-SYNCHRONOUS-COMMIT)

## 4. Reading the same facts in a different shape

Each layout below serves a different query shape. When used as a derived copy, the payment table still owns the original record and the copy carries the freshness contract from Section 3.

### Columnar analytics

The wide-column layout groups a merchant's rows so a reader can fetch the latest few payments. A columnar file groups values from the same field across many rows so a report can sum November's amounts without reading unrelated columns.

![A Parquet file contains October and November row groups. Footer metadata lets the reader skip October and locate the amount chunk in November.](assets/storage-families/25-columnar-layout.svg)

**(1)** A Parquet **row group** covers a batch of records, and each field occupies its own **column chunk**. Footer metadata lets the reader inspect date statistics and skip the October row group entirely.

**(2)** Once the reader confirms all rows in the November group qualify, it fetches only the amount chunk by key and byte range from object storage. A group straddling the boundary reads the date chunk too. [Parquet file format](https://parquet.apache.org/docs/file-format/)

![Scanning full rows uses 200 GB of payload versus 8 GB for amounts alone. Bar lengths use the same scale.](assets/storage-families/16-payment-scan-bytes.svg)

Across one billion qualifying payments, scanning 200 B per full row reads 200 GB of payload versus 8 GB for an 8 B amount column, a 25× reduction in uncompressed bytes before compression, read plans, and caches. Start with a covering index when the source database can absorb the scan; move to a columnar copy when recurring queries scan many rows and only a few fields. [PostgreSQL index-only scans](https://www.postgresql.org/docs/18/indexes-index-only-scans.html)

#### Applying corrections to columnar files

Because Parquet files are immutable, applying `p18`'s correction from 40 to 35 requires a table format such as Iceberg to publish a new consistent **snapshot** of files for readers:

| Write mode | How the new snapshot serves the correction | Where the work goes |
| --- | --- | --- |
| Copy-on-write | Rewrite the affected data file and publish the replacement in the snapshot. | The writer re-encodes untouched rows in the file, while readers scan the replacement directly. |
| Merge-on-read | Write the updated row plus delete metadata hiding the old row, and publish both together. | Readers merge deletes during scans until background compaction consolidates the files. |

Batch small corrections whenever the freshness budget permits so scans do not open thousands of tiny files. When a workload requires frequent, low-latency analytical upserts, test a real-time analytics engine such as Pinot, which accepts updates into mutable real-time segments backed by a primary-key index instead of rewriting immutable Parquet files on every edit. [Iceberg write modes](https://iceberg.apache.org/docs/latest/configuration/) · [Pinot upserts](https://docs.pinot.apache.org/manage-data/data-import/upsert-and-dedup/upsert)

### Text search

Support wants to search merchant 42's free-text receipt notes for words or phrases such as `red shoes`.

![The postings lists for red and shoes intersect at p18. The old red-shoes version is searchable before refresh. After refresh, the blue-shoes version is visible and p18 leaves that intersection.](assets/storage-families/26-text-index-layout.svg)

**(1)** An **inverted index** maps normalized terms to sorted lists of matching document IDs (`red → p16, p18` and `shoes → p17, p18`). Intersecting the lists returns `p18`, and stored term positions distinguish exact phrases from separate words.

**(2)** Editing `p18` to "blue shoes" writes a new indexed entry in a **segment** and hides the old one on the next refresh; later merges reclaim obsolete entries. For a separate search service, freshness includes both change delivery and index refresh. [Inverted Index](../09-specialized-structures/03-inverted-index.md#11-adding-updating-and-merging-documents)

Start with a native database full-text index when simple matching and ranking suffice. Add a dedicated search service when custom relevance tuning, multi-language analysis, or isolated search capacity justifies maintaining a derived copy. In Elasticsearch, cap dynamic field mappings because turning arbitrary user keys into mapped fields bloats cluster state and exhausts JVM heap. Always enforce current authoritative permissions and deletion state so a stale search entry cannot expose a revoked or deleted record. [Elasticsearch mapping explosion](https://www.elastic.co/docs/troubleshoot/elasticsearch/mapping-explosion)

### Vector search

A customer searches for `sneakers` and expects receipts tagged `red shoes`, even though the strings share no tokens.

![An illustrative HNSW graph has a sparse layer above a denser layer. An example with four vector distances shows that filtering the global top two can miss the second nearest eligible record.](assets/storage-families/27-vector-layout.svg)

**(1)** An embedding model represents each note as a numeric vector so similar meanings land nearby. An approximate nearest-neighbor graph such as **HNSW** descends from sparse upper layers into a denser layer to avoid scoring every vector. **(2)** In the example, taking the global top two (`A`, `B`) and then filtering to project `Y` leaves only `B`, missing `D` and dropping recall@2 to 50%.

Start with **pgvector** (PostgreSQL's vector extension) when similarity search must share the same transaction view as relational metadata filters; a selective filter often leaves few enough rows to score them exactly without an approximate graph. Always measure **recall** (the fraction of true nearest neighbors returned) against exact search under realistic metadata filters, and track which source text version each vector came from.

Move to a dedicated vector store when corpus memory or query load outgrows the transactional database. Size memory early:

```text
100 million vectors × 1,536 dimensions × 4 B = 614.4 GB raw vectors (before graph links or replicas)
```

When raw vectors exceed your RAM budget, test **quantization** (storing fewer bits per dimension) or disk-backed ANN such as DiskANN, and recheck filtered recall. For HNSW traversal, quantization sizing, and filtered-search strategies, see [Combining keyword and vector search](../09-specialized-structures/03-inverted-index.md#15-combining-keyword-and-vector-search) and [Vector Search Internals](../../ai/ai-foundations/vector-search-internals.md).

### Time-series storage

Operations records `payment_count` per merchant every ten seconds to alert on spikes and expire raw history after 90 days.

![A metric and merchant label identify series 74. The 11:35 to 12:35 query overlaps a chunk in the persisted block and data in the recent head.](assets/storage-families/28-time-series-layout.svg)

**(1)** A **series** is identified by a metric name plus its label set, so `payment_count{merchant="42"}` resolves to series 74. **(2)** Samples for one series are packed into compressed time **chunks**. A query from 11:35 to 12:35 skips the 08:00 to 10:00 block and reads only overlapping chunks from the 10:00 to 12:00 block and Prometheus's in-memory ingestion **head**. [Prometheus data model](https://prometheus.io/docs/concepts/data_model/) · [Prometheus local storage](https://prometheus.io/docs/prometheus/latest/storage/)

Choose a time-series store when append-heavy measurements, time-window scans, and age-based block expiry dominate. Control **series cardinality**, the number of distinct metric-and-label combinations: putting a `request_id` label on 1,000 requests/s creates 3.6 million new series every hour and blows up index memory. With bounded cardinality, estimate compressed payload before indexes and replicas:

```text
1,000,000 series × (86,400 s / 10 s) = 8.64 billion samples/day
8.64 billion × 1.4 B compressed      ≈ 12.1 GB/day
90 days of compressed payload        ≈ 1.09 TB
```

**Downsampling** replaces old raw chunks with coarser summaries so expired raw blocks can be dropped cleanly. Pick the aggregation from the question you still need to answer:

| Six samples in a minute | Minute average | Minute maximum |
| --- | ---: | ---: |
| 10%, 10%, 10%, 10%, 10%, 100% | 25% | 100% |

Averages capture sustained utilization while hiding spikes; maximums preserve peaks while hiding spike duration and start time.

### Graph storage

Fraud analysis traces accounts (`A`, `B`, `C`, `D`) connected by transfers or shared payment instruments across two or more hops.

![Outgoing adjacency lists lead from A to B and C, then from both to D. D points back to already visited A. The rings mark one and two hops from A.](assets/storage-families/29-graph-layout.svg)

**(1)** An **adjacency record** stores a node's outgoing edges directly. **(2)** Starting from `A`, expansion visits `B` and `C`, reaches `D` once without duplicating it, and skips the cycle back to visited `A`. A relational edge table indexed by source implements the same traversal, while a graph engine lays out edges for direct pointer-like expansion. [Neo4j store formats](https://neo4j.com/docs/operations-manual/current/database-internals/store-formats/)

Start with an indexed relational edge table for followers, direct reports, or bounded one- or two-hop lookups, and use a single recursive SQL query for shallow chains such as org trees. Test a dedicated graph store only when frequent variable-depth traversals miss latency or resource budgets in SQL. Always bound depth and fan-out: at 300 fresh neighbors per hop, the third hop expands to 27 million candidate paths regardless of how fast each edge lookup runs. [PostgreSQL recursive queries](https://www.postgresql.org/docs/current/queries-with.html#QUERIES-WITH-RECURSIVE)

Watch snapshot consistency across hops as well. Running each hop as a separate Read Committed query while concurrent transactions rewrite edges can stitch together a path that never existed in any committed state. Run multi-hop traversals on a single snapshot when path validity matters. [Transaction Isolation and MVCC](../06-consistency/01-transaction-isolation-and-mvcc.md)

## 5. Choosing where current state and history live

Some workloads separate fast current state from durable history. Caches speed up repeated reads without owning the source record, event logs preserve an ordered replayable stream of state changes, and ledgers record the immutable movements behind every balance.

### In-memory stores and caches

Hot lookups for `receipt:p18` hit the same few records repeatedly and can tolerate brief staleness.

![A RAM key maps to a cached payment amount, source version, and expiry. A miss goes to the authoritative store and may refill the cache.](assets/storage-families/30-cache-layout.svg)

**(1)** A RAM lookup for `receipt:p18` returns 40 from source version 1 without touching the database. Until the entry expires or is invalidated, hits can reflect an older version after a source update. **(2)** On a miss, the application reads the source and may populate the entry, while memory pressure can evict entries at any time.

Choose a cache when repeated reads concentrate on a working set and stale reads fit the freshness contract. Size the backing database for cold restarts and correlated expirations. An in-memory store can also serve specialized structures such as Redis sorted sets; if you let it hold authoritative state, verify what survives a process crash, power loss, or asynchronous replica failover under its persistence settings. [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md) · [Redis sorted sets](https://redis.io/docs/latest/develop/data-types/sorted-sets/) · [Redis persistence](../13-redis/05-persistence-rdb-and-aof.md)

### Event logs

Multiple downstream consumers need every payment and correction in order, plus the ability to replay history into a new read model.

![A partition contains offsets 100, 101, and 102 in order. A snapshot includes offset 101. Recovery replays the correction at 102 and the next append can use 103.](assets/storage-families/31-event-log-layout.svg)

**(1)** A retained log appends events to ordered **partitions** stored as segment files; route an entity's events to one partition when ordering matters, tracked by sequential **offsets**. **(2)** Recovery loads a snapshot through offset 101 (amount 40), replays offset 102 (correction to 35), and builds a queryable **projection**.

Choose an event log when ordered history, fan-out to independent consumers, and replay are first-class operations. Because a log serves sequential scans rather than random lookups by payment ID, applications query materialized projections instead. Make database projections replay-safe by committing the state change and consumer offset together (or applying events idempotently), and retain log segments past the oldest usable snapshot. Unlike a database engine's WAL, which recycles once local crash recovery finishes, a business event log keeps history for downstream consumers. [Kafka Topics, Partitions, and the Log](../14-kafka/01-topics-partitions-and-the-log.md#5-retention-and-replay) · [Delivery Guarantees](../14-kafka/04-delivery-guarantees.md#4-where-exactly-once-stops-payments)

### Ledgers

Moving money between accounts requires an immutable audit trail explaining how every balance reached its current value.

![Transfer t7 groups a minus-40 entry for A and a plus-40 entry for B in one commit. Balances become 60 and 40.](assets/storage-families/32-ledger-layout.svg)

**(1)** Transfer `t7` appends balanced double-entry rows (`−40` on account A, `+40` on account B in the same currency) under one stable transfer ID so retries remain idempotent. Later corrections append reversal or adjustment entries instead of overwriting history.

**(2)** Account A moves from 100 to 60 and B from 0 to 40. When a balance gates spending limits, enforce the balance check and the ledger entries in the same atomic transaction, while allowing reporting views to lag.

Choose a ledger model (commonly built on a transactional relational store or a dedicated ledger engine) when the system must prove every movement behind a balance and enforce zero-sum invariants. When tamper evidence is required, link entries with a hash chain anchored to a protected external checkpoint. [Payments and Ledgers](../10-problems/14-payments-and-ledgers.md#6-double-entry-accounting-for-engineers) · [Consistency, Lifecycle, and Tenancy](../03-data-modeling/03-consistency-lifecycle-and-tenancy.md)

## 6. Addressing stored bytes

Below the database and application layers, software asks a storage interface for raw bytes. A database engine asks a filesystem for offsets in a table file, the filesystem maps those offsets to logical blocks on a volume, and receipt downloads fetch objects or byte ranges by key.

| Storage interface | Address supplied by the caller | Operation it makes available |
| --- | --- | --- |
| Block | Volume and logical block number | Read or write a range of blocks. |
| File | Path, then a byte offset within the open file | Open, read, update, and rename files through a directory hierarchy. |
| Object | Bucket and key, optionally a version and byte range | Publish a complete payload and retrieve it by identity. |

### Block storage

![A volume with 4 KiB logical blocks. An 8 KiB database page spans blocks 200 and 201. An aligned 4 KiB write selects block 201.](assets/storage-families/18-block-layout.svg)

**(1)** A logical block is the addressable unit on the volume. Here an 8 KiB database page spans logical blocks 200 and 201 while the volume manages physical placement underneath.

**(2)** A caller can write 4 KiB to block 201, whereas a database flushing a dirty page writes both blocks. Application changes, engine page writes, and device writes can differ in size, and durability still depends on flushing to persistent media before acknowledging success. [Write-Ahead Logging and Crash Recovery](02-write-ahead-logging.md)

Choose a block volume when a host needs a local filesystem or a database engine needs direct block I/O. Size operations per second and byte throughput separately: 10,000 random 4 KiB reads/s move only **39 MiB/s** yet demand **10,000 IOPS**, whereas 39 reads of 1 MiB move the same bytes with a fraction of the operations (before caching and request merging). [Database buffer pool](03-database-storage-engines.md#32-which-page-visits-need-a-storage-read)

In cloud deployments, distinguish **local NVMe** from **network-attached block storage**. Local NVMe serves I/O without a network hop, but on platforms such as EC2 instance-store data vanishes on stop or termination, so only systems with application-level replication (such as Cassandra or Kafka) should rely on it. A network volume such as EBS survives host replacement and reattaches within the same availability zone, bounded by both volume and VM network I/O limits. Disaggregated managed databases such as Aurora separate stateless compute nodes from a dedicated replicated storage layer. Evaluate each option by how fast it recovers after a host or zone failure. [EC2 instance-store lifetime](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/instance-store-lifetime.html) · [EBS volume performance](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-performance.html) · [Aurora storage](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/Aurora.Overview.StorageReliability.html)

### File storage

![Directory entries resolve receipts/p18.pdf to inode 88. File blocks 0 to 3 map onto volume blocks 300 to 303, and byte offset 8,192 selects block 302.](assets/storage-families/19-file-layout.svg)

**(1)** In ext4, opening `receipts/p18.pdf` resolves the directory entry to **inode** 88, which holds metadata and block pointers. Because the name lives in the directory entry, renaming within one filesystem updates only that entry without copying file bytes.

**(2)** An **extent** maps a contiguous run of file blocks to volume blocks. With 4 KiB blocks, byte offset 8,192 lands at file block 2, mapped here to volume block 302. [Linux ext4 directory entries](https://docs.kernel.org/filesystems/ext4/directory.html) · [Extent trees](https://docs.kernel.org/filesystems/ext4/ifork.html)

Choose file storage for software that opens paths, seeks, appends, or renames files. Use shared network filesystems (such as NFS or EFS) when multiple machines must share a directory tree, such as batch workers reading inputs and publishing outputs by path, while testing metadata latency and concurrent locking on the actual mount.

Before placing a database on a shared mount, verify its durability and locking requirements. PostgreSQL supports NFS only with a hard mount and synchronous exports so `fsync` reaches stable storage, which means a network outage stalls database I/O; keep one active database owner per data directory and measure commit p99 under load. [PostgreSQL filesystem requirements](https://www.postgresql.org/docs/current/creating-cluster.html#CREATING-CLUSTER-FILE-SYSTEMS)

### Object storage

![A receipt record points to verified object version o81. Object metadata maps it to an extent. A range request selects the second 4 KiB of that object.](assets/storage-families/20-object-layout.svg)

**(1)** The receipt row for `p18` points to a verified object identity addressed by bucket, key, and optional version ID. Internally, the object service can pack payloads into larger storage extents while callers work strictly with object offsets.

**(2)** A `GET` for bytes 4,096 through 8,191 reads 4 KiB starting 36 KiB into extent `E7` when the object begins at 32 KiB. Clients use a PDF or video container index to request only the ranges they need. [S3 object reads](https://docs.aws.amazon.com/AmazonS3/latest/API/API_GetObject.html) · [Video Files and Encoding](05-video-files-and-encoding.md)

Choose object storage for immutable payloads such as receipts, media, backups, and analytical files, while keeping frequently queried or updated fields in a record store. Because S3 `PutObject` replaces the whole object, editing a single field requires uploading a new payload. [S3 object writes](https://docs.aws.amazon.com/AmazonS3/latest/API/API_PutObject.html)

![The application uploads a new receipt, verifies the completed object, then publishes its version in the receipt database.](assets/storage-families/33-object-publication-sequence.svg)

**(1)** Upload the replacement PDF to a unique key and verify its completed identity and checksum.

**(2)** Commit the new object reference in the receipt row using a guarded update that requires the row to still hold the expected prior version, preventing a slower upload from overwriting a newer publication. Until that commit succeeds, readers keep seeing the old receipt.

If the database commit times out, read the authoritative receipt row: if it points to the new version, publication succeeded; if it still holds the expected old version, retry the same guarded update. Asynchronous cleanup reclaims unpublished uploads once no in-flight attempt can publish them. When an object key itself acts as the sole pointer, S3 supports single-key conditional writes (`If-None-Match: *` to create only if absent, or `If-Match` with an ETag to replace conditionally). Here the receipt row owns the pointer, so the database transaction decides which PDF is current. [Object Storage](../10-problems/08-object-storage.md) · [S3 conditional writes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes.html)

## 7. Comparing storage choices

### Latency and storage cost

Size the **hot** working set by what must stay fast, such as active payment pages or a vector index. Keep older receipts that still need immediate downloads in a **warm** tier, and move rarely read backups or exports to a **cold** archive only when restore times meet recovery targets. Price stored bytes, replicas, request volume, and restore or transfer bandwidth together. [Back-of-the-envelope estimation](../00-estimation/01-back-of-the-envelope-estimation.md) · [Disaster recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md)

The table below gives rough starting points for small reads under light load in US dollar examples; use measured p99 and current regional pricing for production designs.

| Tier | Rough read latency | Cost to estimate |
| --- | --- | --- |
| RAM | Sub-ms in-process; adds a network hop for a remote cache. | If a `$500/month` node yields 100 GB usable for an index, budget `$5/GB-month` per copy plus rebuild headroom. |
| Local NVMe | Around 0.1 ms at low queue depth. | Added instance cost divided by usable local capacity, multiplied by the replica count needed to survive host loss. |
| Network block SSD | Around 1 ms for a small I/O. | EBS gp3 around `$0.08/GiB-month`, plus provisioned IOPS and throughput above baseline. |
| Standard object storage | Tens to hundreds of ms to first byte on a small remote GET. | Around `$0.023/GB-month`, plus PUT, GET, LIST request fees and data transfer charges. |
| Archive object storage | Minutes to hours for restores, depending on class. | Lower per-GB storage paired with retrieval fees, minimum retention windows, and minimum billable object sizes. |

Request fees often dominate storage fees for tiny objects:

```text
10,000,000 objects × 2 KB = 20 GB
  Storage at $0.023/GB-month  ≈  $0.46/month
  10M PUTs at $0.005 / 1,000  = $50.00 to load
  Bundled 1,000 records/file  = 10,000 PUTs ≈ $0.05 to load
```

Bundling also cuts the number of files a full scan must open. If callers mostly fetch or delete individual 2 KB records, compare a key-value or row store against the overhead of maintaining a bundle-offset index. Check burst request rates too, because S3 can return `503 Slow Down` while scaling prefixes to a higher request rate. [EBS pricing](https://aws.amazon.com/ebs/pricing/) · [S3 pricing](https://aws.amazon.com/s3/pricing/) · [S3 request performance](https://docs.aws.amazon.com/AmazonS3/latest/userguide/optimizing-performance.html)

### Access patterns and failure checks

Match the operation to the simplest starting store. Before introducing a new storage family, name the exact requirement the current store misses and the failure mode the new store adds.

| Operation | First design to test | Failure or mistake to check |
| --- | --- | --- |
| Commit a payment and update its order | Relational transaction; shard only if independent writes outgrow one primary. | A hot row serializes writes even when fleet capacity is available. |
| Find a receipt by ID | Existing primary-key read or key-value lookup. | A hot key overloads its owner; an asynchronous secondary index can miss a recent commit. |
| Edit one bounded receipt and its line items | SQL columns plus `jsonb` when joins are needed; test a document store for sharded nested workloads. | Putting every receipt in one document creates a hot record that keeps growing past size limits. |
| Read the latest payments for a known merchant | Composite SQL index or partition key plus sort key; test wide-column at sustained write load. | One partition absorbs a hot merchant's writes; tombstones and repair can raise p99. |
| Sum amounts across months of payments | Covering index for narrow reads; columnar copy for large recurring scans. | Small files add request overhead; a fast scan can still serve a stale total. |
| Rank receipts by words or phrases | Native full-text index; add a search service for stronger ranking or isolated capacity. | Unbounded mapped fields exhaust heap; refresh adds delay after delivery. |
| Rank receipts by meaning under a metadata filter | Exact search on a selective subset or pgvector; size a dedicated index if recall or latency misses target. | Post-filtering a global top-k drops eligible matches; vector RAM exceeds node budgets. |
| Query recent measurements and expire old data | Time-series store when ingest, range reads, and age expiry dominate. | Putting a high-cardinality ID in a label creates millions of series. |
| Walk relationships | Indexed edge table for bounded hops; test a graph store for frequent multi-hop queries. | High-degree nodes explode path counts; separate reads can mix snapshots. |
| Reuse hot results | Cache the working set if brief staleness is acceptable. | A cold cache can overload the source; async replica promotion can drop an acknowledged write. |
| Replay how state changed | Retained event log ordered by the entity key that needs order. | Replay fails if retention drops segments after the last usable snapshot. |
| Account for every balance change | Double-entry ledger commits under one atomic transfer ID. | Posting debit and credit separately can leave an unbalanced transfer. |
| Serve bytes through a volume, path, or key | Block for engine I/O, shared file for common directories, object for immutable payloads and ranges. | Local disks vanish with the host; shared mounts stall on network faults; early pointer commits expose unreadable objects. |

Compare candidate stores under the same workload with background work running (compaction, vacuum, repair, refresh), and track the dominant unit for each operation: IOPS, scan bytes, compaction bandwidth, edges visited, or copy lag.

### Interview drills

<details><summary>Checkout writes grow 20×. One merchant is slow and the others are fine. Will sharding by merchant fix it?</summary>Check whether that merchant's independent writes exceed one shard's capacity or whether many transactions contend on one row. Sharding by merchant still sends all of that merchant's load to one shard. If a write rule serializes updates on one shared balance or order, adding shards leaves the same lock contention. Split independent work only where the write rule allows it.</details>

<details><summary>The warehouse still shows 59 at 12:02. After restart the consumer receives p18 version 2 twice. What do you check?</summary>Compare the correction's source log position against the consumer's durable checkpoint and the report's visible watermark. If version 2 has not been applied, replay it. Because apply checks the incoming version, applying version 2 twice still leaves one row at 35 and a total of 54. While the warehouse misses its one-minute deadline, route to a fresher source or return the report as unavailable.</details>

<details><summary>Merchant history is fast. A new query needs the latest two payments by payer. What changes?</summary>The input changed from merchant ID to payer ID. An index ordered by payer and time gives the existing relational store a direct route, while the partitioned wide-column store needs a separate payer-keyed derived table. Compare the write overhead of maintaining both paths, the busiest payer, and whether the payer view must see every acknowledged payment immediately.</details>

<details><summary>In 90 seconds, draw the checkout commit, the warehouse report, and the receipt download. Which store decides each result?</summary>Put the payment row, order row, and receipt reference in the source database so payment and order commit together. Draw committed changes feeding the warehouse through CDC or an outbox, and label its freshness deadline. Draw the receipt reference pointing to the PDF key in object storage. The source database owns the payment amount and decides which PDF version is current.</details>

<details><summary>Two workers upload different replacement PDFs for the same receipt. One publishes first. What happens to the second worker's update?</summary>Both workers expected the same prior reference. The first commit changes that reference, so the second worker's guarded update fails because the receipt row no longer points to the expected version.</details>
