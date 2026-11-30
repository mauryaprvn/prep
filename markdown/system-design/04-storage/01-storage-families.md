# Storage Families

## 1. Access patterns, grouping, and copies

An application fetches payment 3 by ID to show its amount, status, and timestamp on a receipt. Those fields together form one **record**. A monthly report sums the amount across many payment records. The receipt and report use the same data, but need different parts of it. An **access pattern** specifies the input to an operation and the result it needs: an ID returns one payment; a month returns a total.

![The same payments grouped by row and by column](assets/storage-families/02-row-vs-column.svg)

In the figure, the row layout groups payment 3's fields together. The column layout groups the amounts, so `SUM(amount)` can read 12, 7, and 40 for a total of 59 without needing the status values. Grouping affects which bytes a read needs to examine. It does not decide how many physical disk reads the operation performs.

The database usually transfers bytes in units called **pages** or **blocks**. A page can contain several records or part of a column. Reading one field may require loading its containing page, and a page already cached in memory may require no disk read. The figure shows grouping, with these physical transfer details omitted.

The receipt also needs to find payment 3. An **index** stores selected field values in a searchable structure. Given `payment_id = 3`, the engine can search an index on `payment_id` and follow the matching entry to the record, instead of testing every payment. The report still needs many amounts, so that one-record shortcut does not remove its scan. Maintaining an index adds work whenever a relevant value changes.

The **data model** defines what the application can represent and query. A payments table with named columns is one model. The **storage engine** implements reads and writes: it arranges the table's bytes, maintains its indexes, and loads the pages needed by an operation. The same table and query can be implemented by different engines.

**Distribution** determines which machines hold the records. A second machine can hold a **replica**, a copy of the payments. After machine A changes payment 3 from `paid` to `refunded`, machine B may still hold `paid` while the update is being copied. A read sent to B during that interval can return the older status. The system must specify whether a successful write reply waits for B and which machine serves the following read. Copy placement and those read/write rules affect the result independently of row or column grouping.

The receipt is a small transactional access pattern, often labelled **OLTP** (online transaction processing). The report is an analytical access pattern, often labelled **OLAP** (online analytical processing). A product can need both. For the receipt, the first requirement is a store that can locate and update an individual payment.

## 2. Storing application records

### Relational tables and transactions

A relational database stores records in tables with named, typed columns. For the payment example, use these two table shapes. A **primary key** uniquely identifies one row; here those keys are `order_id` and `payment_id`.

```text
orders(order_id, total_due, payment_status)
payments(payment_id, order_id, request_token, amount, status)
```

A receipt query can find payment 3 and **join** its `order_id` to the matching orders row to obtain the amount due. A join combines matching rows using a stated condition. PostgreSQL and MySQL are examples of relational databases.

Now record a payment processor's confirmation for order 42. The processor has already confirmed the charge of 40. Its confirmation carries a stable token, `confirm-17`, which is reused if delivery of the same confirmation is retried. The database must record the payment and mark the order paid together.

| State | Order 42 | Payment for `(42, confirm-17)` |
| --- | --- | --- |
| Before | `total_due = 40`, `payment_status = awaiting` | absent |
| After commit | `total_due = 40`, `payment_status = paid` | payment 3, amount 40, status `paid` |
| If the operation aborts | unchanged: `awaiting` | absent |

A **transaction** groups these database changes into one all-or-nothing result. **Commit** makes the group take effect; **rollback** cancels it. If recording the payment succeeds internally but updating the order fails, aborting the transaction leaves neither change committed. A separate read must not see an uncommitted half of this group. [PostgreSQL transactions](https://www.postgresql.org/docs/18/tutorial-transactions.html)

Concurrent confirmations also need a rule. One PostgreSQL implementation uses this sequence in a transaction:

1. Lock order 42 with `SELECT ... FOR UPDATE`. Another transaction trying to change that same order must wait until this transaction ends.
2. Look for `(order_id = 42, request_token = confirm-17)`. If already recorded, end this transaction without changes and return the stored payment result.
3. Otherwise require `payment_status = awaiting`, insert the payment, and set the order to `paid`. Reject a different confirmation that tries to pay an already-paid order.
4. Commit, then reply with the recorded result.

Require a database uniqueness constraint on `(order_id, request_token)` and non-null values for both fields. It prevents two rows for the same confirmation. Taking the order lock before checking state makes competing confirmations for that order take turns. If the commit succeeds but the reply is lost, retrying the same token finds the recorded result. The payment processor needs its own retry rule for charging; this transaction records its confirmation. [Row locks](https://www.postgresql.org/docs/18/explicit-locking.html#LOCKING-ROWS) · [Unique constraints](https://www.postgresql.org/docs/18/ddl-constraints.html#DDL-CONSTRAINTS-UNIQUE-CONSTRAINTS)

In a deployment with one write **leader**, that machine accepts the writes for these records and sends changes to replicas. A new receipt read of committed data on the leader can see the payment after commit. A read continuing an older transaction view, or a read from a lagging replica, can show an older state. Route the immediate receipt to a read that can observe the commit. The durability and failover settings determine which failures the acknowledged result survives, as section 4 explains.

The payment insert also maintains the lookup by payment ID and the unique confirmation-token index. A report scanning many payments competes for memory and disk work with those writes. Moving reports or other reads to replicas can remove read work from the leader when the results may lag. Every write still reaches the same leader, so additional replicas alone do not divide its write load.

**Partitioning** gives different groups of records different owners. Keeping each order and its payments on the same partition keeps this transaction local. A transaction spanning owners needs coordination between them. If measured write load exceeds one leader's capacity, compare a larger machine with partitioning; also measure any new cross-partition transaction cost.

### Key-value lookups

A key-value lookup supplies a complete key and returns the value stored under it. Keep the payment confirmation from the previous example:

```text
key    confirmation:42:confirm-17
value  {order_id: 42, payment_id: 3, amount: 40, state: recorded}
```

The key names this one confirmation. `order_id` inside the value is a field; it does not automatically provide a query for all confirmations of order 42.

In a simple partitioned deployment, a **hash function** deterministically converts the complete key into a number. For an illustrative 16-partition layout, `hash(key) mod 16` selects a partition. Suppose this key selects partition 7 and the routing table assigns partition 7 to machine B. A get or put for this full key goes to B. The partition's read/write rules then determine which copies participate. A different key containing the same order ID can select another partition.

The store also needs the right write operation. Suppose two workers receive the same confirmation and both perform a get before an ordinary put. Both can observe an absent key and decide to process it. A **conditional insert** combines “is this key absent?” and “store this value” as one atomic operation: no competing insert can pass the same absence check in between.

| Ordered outcome for one absent key | Worker A | Worker B | Stored state |
| --- | --- | --- | --- |
| A's conditional insert takes effect first | claims key with `{state: pending, owner: A}` | waiting or concurrent | A's pending claim |
| B's conditional insert is evaluated next | owns claim | fails the absence condition | A's claim remains |

Either worker can win. At most one succeeds while the claim remains present. DynamoDB supports this with a conditional `PutItem`, for example `attribute_not_exists(pk)` when `pk` is the item's primary-key attribute. [DynamoDB conditional writes](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Expressions.ConditionExpressions.html)

This one-key claim is only one part of **idempotency**, making retries produce the same logical result. A worker can crash after claiming and before completing the payment record. Record the business change and its result in one supported transaction, or define recovery and pass the stable token to the external action. An unfinished claim is not a completed payment. Retain the completed result for the supported retry window; deleting it permits a later claim to succeed again.

To list confirmations with input `order_id = 42`, maintain another mapping or index from order ID to confirmation keys. Each insert, edit, and deletion must maintain that representation too. A prefix inside a hashed key is insufficient unless the chosen store explicitly supports the required prefix query. If many requests target one complete key, moving other keys to more partitions leaves that key's work concentrated on its owner.

DynamoDB's **global secondary index** (GSI) is an alternate index with its own key, such as `order_id`. DynamoDB maintains it asynchronously. That creates two read paths after a successful write of the value above:

| Read begun after the write succeeds, with no later write | Permitted result |
| --- | --- |
| Base-table `GetItem` for the complete key with `ConsistentRead = true` | The recorded confirmation |
| `Query` on the GSI for order 42 | May temporarily omit the new confirmation |

A **strongly consistent read** reflects completed writes on the scope that the service promises. An **eventually consistent read** can return an older state while changes propagate; after propagation it reflects the change. The label alone supplies no maximum lag. In this single-Region DynamoDB example, base-table strong reads support the immediate confirmation lookup, while the GSI supports the alternate query with possible lag. Choose the path from the required result after success. [DynamoDB read consistency](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/HowItWorks.ReadConsistency.html) · [GSI maintenance](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GSI.html)

### Documents and nested records

A product page needs a title and two variants together. Store them in one nested **document**, a record whose fields can themselves hold records or arrays:

```json
{
  "_id": 17,
  "title": "Walking shoes",
  "variants": [
    {"sku": "shoe-blue-42", "colour": "blue", "size": 42},
    {"sku": "shoe-red-42", "colour": "red", "size": 42}
  ]
}
```

An ID lookup can return that entire value in either a key-value or document store. A document store also understands the nested fields. In MongoDB, `variants.sku` names the SKU field inside the variants array. An index on that path creates entries for the SKU values that lead back to the document:

```javascript
db.products.createIndex({"variants.sku": 1});
db.products.find({"variants.sku": "shoe-blue-42"});
```

This query supplies a SKU rather than product ID 17. It can use the nested-field index to find matching product documents. Changing an indexed SKU also changes its index entry. An opaque key-value value would need another explicitly maintained access path for this query. [MongoDB array-field indexes](https://www.mongodb.com/docs/manual/core/indexes/index-types/index-multikey/)

**Embedding** keeps the variants inside their product. It fits when that list has a known practical bound and the page usually reads or changes it with the title. An indefinitely growing reviews array would enlarge the document and concentrate unrelated review writes on the same record. Separate review records can grow and be queried independently. PostgreSQL's `jsonb`, a column type storing queryable JSON values, can also hold nested product fields alongside relational tables. [MongoDB embedding choices](https://www.mongodb.com/docs/manual/data-modeling/best-practices/)

Shared stock needs its own owner. Suppose product page 17 and campaign page 88 both display SKU `shoe-blue-42`. Keep one authoritative inventory record keyed by that SKU. The page copies can show a cached availability count while background updates refresh them:

| State | Authoritative available count | Page 17 display | Page 88 display |
| --- | ---: | ---: | ---: |
| Before reservation | 1 | 1 | 1 |
| After reservation, while display updates lag | 0 | 1 | 1 |

A purchase atomically decrements the authoritative count only if enough stock remains. Two purchases racing for the last item cannot both pass that condition. The second must fail or wait according to the purchase contract, even if its page still displays 1. Use the stable retry-token rule for reservations too. Updating each page copy separately would leave several competing stock facts.

MongoDB updates to one document are atomic: changing its title and a variant in one update exposes the complete old or new document, with no partially applied fields. Coordinating separate inventory and order documents requires a supported transaction or an explicit recovery protocol. Embedding determines the boundary of that single-document update. [MongoDB atomicity](https://www.mongodb.com/docs/manual/core/read-isolation-consistency-recency/)

For a title edit, ask two further questions. **Durability** specifies which failures the accepted edit survives; MongoDB's **write concern** requests the required replica acknowledgements and journaling behavior, where a journal records changes for crash recovery. For the following read, **read concern** selects which data states are eligible, and read routing selects the member that serves them. A secondary can still have the old title while replication catches up. The immediate edit-confirmation read needs a path that can observe the write; a stale-tolerant product listing may use a lagging secondary. Section 4 develops the copy and acknowledgement rules. [Write concern](https://www.mongodb.com/docs/manual/reference/write-concern/) · [Read concern](https://www.mongodb.com/docs/manual/reference/read-concern/)

In a sharded deployment, the **shard key** determines which partition owns a document. Supplying the necessary shard-key values can target the responsible owners; an indexed field query without those values can still need several owners. Choose the document boundary for facts that are read and changed together, then check the actual transaction, acknowledgement, and read behavior. Many-to-many facts or shared constraints are reasons to compare a relational design.

### Wide-column partitions and sorted ranges

A chat room's message history keeps growing, while a request usually needs only its newest entries. Store messages as separate rows grouped by room instead of loading one growing room document. Define “newest” for this example as descending order of `(sent_at, msg_id)`.

In a Cassandra-style table, the **partition key** groups rows and selects their placement. **Clustering columns** determine the rows' order inside that partition. The full **primary key** includes both: `((room_id), sent_at, msg_id)`. The inner parentheses identify the partition-key part. Here each message ID is stable and unique across the chat service; short labels such as `m17` stand in for those IDs.

| Partition: `room_id` | `sent_at`, descending | `msg_id`, descending on a time tie | Other stored fields |
| --- | --- | --- | --- |
| 42 | 12:00:02 | m18 | sender 7, body `Thanks` |
| 42 | 12:00:02 | m17 | sender 5, body `Ready` |
| 42 | 12:00:01 | m16 | sender 5, body `Joining` |
| 99 | 12:00:03 | m19 | sender 5, body `Hello` |

The **coordinator** is the Cassandra node that receives the client's request and contacts the appropriate replicas. A request with `room_id = 42` and limit 2 lets it identify the replicas owning room 42 and read the first two rows in that partition's order: m18, then m17. Room 99's later timestamp does not enter this room-scoped read. Unlike the previous hash-key example, the placement hash uses only the partition key, room 42; the rest of the full key selects a row inside that group. [Cassandra key and clustering roles](https://cassandra.apache.org/doc/latest/cassandra/developing/cql/ddl.html)

The service assigns `sent_at` when it first processes a send and reuses it on retry. The message ID resolves an equal timestamp into a stable order. Servers with different clocks can assign timestamps that disagree with real-world send order; the ID only resolves equal stored timestamps. Keep the room, timestamp, and message ID fixed when retrying the same send. Changing any full-key field can target another row.

The term **wide-column** describes this partitioned, ordered row model. The **columnar** layout in section 1 groups values from a column for analytical scans. These terms describe different storage choices; the row model alone does not specify how the engine lays out bytes on disk.

Now ask for sender 5's recent messages across rooms. Room placement supplies no direct route from only that sender ID. A second table can partition by sender and sort by the same timestamp and message ID. Message m17 would have these two keys:

```text
room-oriented table    ((42), 12:00:02, m17) -> sender 5, body Ready
sender-oriented table  ((5),  12:00:02, m17) -> room 42,  body Ready
```

Each send now maintains two representations, and editing or deleting m17 must reach both. Updating them asynchronously can leave the sender view with an old body after the room view changes. Decide which copy owns the message and how failed or delayed updates recover. A supported secondary index is another candidate for the sender query, with its own read cost, update work, and visibility behavior. The benefit is a direct route for each required input; the cost is maintaining and checking those extra routes. [Cassandra query-oriented modelling](https://cassandra.apache.org/doc/latest/cassandra/developing/data-modeling/data-modeling_rdbms.html)

#### Writing and recovering m17 on one replica

The coordinator sends a **mutation**, a change to stored data, to a replica responsible for room 42. Follow one replica, A, while it edits the body of `(42, 12:00:02, m17)` from `Ready` to `Ready now`. The row key stays fixed.

Cassandra stores an internal write timestamp with each changed field, or **cell**. In this example the old body has timestamp 100 and the edit has timestamp 200. These are shortened internal timestamp values used to compare versions. The row's `sent_at = 12:00:02` orders messages in the room; the body's internal timestamp selects between edits to that same row.

Before the edit, A has an immutable sorted file, F0, containing `m17: body=Ready, timestamp=100`. A handles the new mutation in two places:

1. Append the row key, changed value and timestamp to its **commit log**, a local sequence of changes used for crash recovery.
2. Apply the change to a **memtable**, an in-memory table that can serve current reads. It now contains `m17: body=Ready now, timestamp=200`.

The log supports replay after a restart; the memtable supports queries. Appending a log record can leave bytes in volatile memory or operating-system buffers. Forcing the log to durable storage with an operation such as `fsync` makes recovery independent of those buffers, assuming the storage device honors the flush and remains intact.

| Local acknowledgement choice | When A may reply | Power-loss consequence |
| --- | --- | --- |
| Periodic commit-log sync | After accepting the change, possibly before the next forced log flush | An unflushed change can be lost |
| Batch or group commit-log sync | After the relevant log data is forced to durable storage | The intact log can recover the change even if the memtable is lost |

Waiting for durable storage adds flush latency; group mode can share flush work among writes. Cassandra's default periodic mode can acknowledge before that step. Counting a replica's reply therefore needs a separate statement about its sync mode. [Cassandra commit-log sync configuration](https://cassandra.apache.org/doc/latest/cassandra/managing/configuration/cass_yaml_file.html)

A **flush** writes the sorted entries of a memtable into a new immutable file, an **SSTable**. After a completed flush, A has both F0 with the old body and F1 with the new body. A read checks the relevant memory and files and reconciles versions of each field. For these two body values, timestamp 200 wins over 100, so the result is `Ready now` even while F0 remains.

**Compaction** reads existing sorted files and writes replacement sorted files. For F0 and F1, it compares the two versions of m17 and writes the retained body at timestamp 200 into F2. The engine can then retire those input files. This background rewrite consumes disk bandwidth and temporary space; an edit does not require modifying an existing immutable file in place.

If A restarts before the memtable was flushed, it rebuilds the missing in-memory changes by replaying retained commit-log records. When a log segment's changes have all reached completed SSTables, that segment can be recycled. The log's recovery role and the sorted files' query role explain why a read can see a new value before a memtable flush, while power-loss survival still depends on forced persistence. [Cassandra local storage engine](https://cassandra.apache.org/doc/latest/cassandra/architecture/storage-engine.html) · [Timestamp reconciliation](https://cassandra.apache.org/doc/latest/cassandra/architecture/dynamo.html)

#### Acknowledging and reading three replicas

A **replication factor** of three means three replicas hold this partition. In this one-data-centre example, hashing room 42 produces a **token**, a number the placement map uses to find replicas A, B, and C. The coordinator can contact all three even when it is a different node.

For the edit to m17, the coordinator sends the same mutation, `body=Ready now, timestamp=200`, to all three. With write consistency `LOCAL_QUORUM`, it waits for a majority of the local replicas: two out of three. Suppose A and B apply the edit and reply while C still has `body=Ready, timestamp=100`. The write may succeed after the two replies; C can catch up later.

![Editing m17 across three replicas, with the log, memtable and sorted files inside A shown separately](assets/storage-families/10-cassandra-write-path.svg)

The blue replicas have replied for this write. Whether their replies waited for forced log storage depends on the sync mode from the previous stage. Two periodic-sync acknowledgements can still precede both forced log flushes. Losing power on those machines can then lose their unflushed changes even though the coordinator counted two replies.

Now read m17 at `LOCAL_QUORUM`. The coordinator needs replies covering two local replicas. If B returns the body at 200 and C returns the body at 100, it reconciles the versions and returns `Ready now` at 200. Conceptually this compares the returned field versions; an implementation can exchange digests first and fetch data when they differ. A one-replica read that reaches only C can still return `Ready` at 100.

Under this fixed three-replica membership, every set of two includes A or B, so every two-replica read encounters the accepted version 200 in this example. Selecting the higher internal timestamp then produces the new body. This conclusion assumes the shown completed write, no competing higher-timestamp value, and retention of the acknowledged state on those replicas. [Cassandra replica and consistency rules](https://cassandra.apache.org/doc/latest/cassandra/architecture/dynamo.html#tunable-consistency)

With one replica unavailable, the other two can satisfy these operations. With only one able to answer, `LOCAL_QUORUM` cannot return success: the client receives an unavailable error or timeout according to what the coordinator knows and how replies progress. Waiting for the required second reply also increases latency when that replica is slow. A write timeout can occur after some replicas applied the change, so retry the same intended mutation and message identity instead of assuming the write never happened.

Version timestamps impose another limit. After the edit at 200 succeeds, a later real-world edit to `body=Done` may carry timestamp 150 because its client's clock is behind. Comparing 150 with 200 retains `Ready now` at 200, even if the later edit also receives two acknowledgements. This rule orders stored field versions by their timestamps; it cannot derive real-time edit order from reply counts. Likewise, the absence-check-and-insert requirement from the key-value example still needs an atomic conditional operation. Waiting for two normal write replies does not couple a prior absence check to the write.

#### Deleting messages and measuring background work

Delete the whole message `(42, 12:00:02, m17)` after its body reached internal timestamp 200. Cassandra writes a **tombstone**, a timestamped deletion marker, for that row. Use timestamp 300 for the example. It follows the write path through the recovery log, memtable, and a later SSTable.

An existing file still contains the body at 200. A read reconciling that value with the row tombstone at 300 suppresses the old message. Removing only the current memory entry would leave the old file value available to return. A later write at a higher timestamp can create a newer version, so an application requiring final deletion must also reject attempts to recreate the message.

For a latest-two read in the existing room order:

| Candidate row | Versions encountered | Action |
| --- | --- | --- |
| m18 at 12:00:02 | live body | first result |
| m17 at 12:00:02 | body at 200; row tombstone at 300 | suppress and continue |
| m16 at 12:00:01 | live body | second result |

The query must consider these three logical rows to return two live messages; physical work can be greater when versions span files. Many deleted rows can require scanning many markers, and their versions may be spread across several files.

Now suppose A and B have the tombstone while C was offline and still holds the old body at 100. If A and B discard all deletion state too early, comparison with C can copy that old body back: nothing remaining says it was deleted. **Repair** compares replicas and transfers missing versions, including deletion markers. Operations must bring missed deletions to affected replicas, or rebuild stale replicas from current data, before those old values can return to service. [Cassandra repair](https://cassandra.apache.org/doc/latest/cassandra/managing/operating/repair.html)

Cassandra retains tombstones for a configured grace period and removes eligible markers during compaction together with the older local data they suppress. The repair schedule and handling of long outages must fit that retention window. Increasing or decreasing a grace setting alone does not establish that an offline copy has learned the deletion. [Tombstone retention and compaction](https://cassandra.apache.org/doc/latest/cassandra/managing/operating/compaction/tombstones.html)

For a slow room-history read, inspect the work the query performed:

| Observation | Measurement and reason |
| --- | --- |
| Few live results after many deletes | Tombstones scanned and SSTables touched per read show how much discarded data was examined |
| File rewrites fall behind | Pending compactions are queued background merges; compare their growth with disk bandwidth and temporary-space headroom |
| One owner is saturated while cluster averages look healthy | Measure bytes and request rate for the busiest partition and its replicas |
| Some reads are much slower than typical reads | p99 latency is the time within which 99% of measured requests complete; compare it under the expected reads, writes and background work |

Measure partition size and hot-owner traffic using the intended retention and deletion workload. A large partition, a busy partition, and a backlog of file rewrites can require different changes; there is no universal safe partition size derived from the family name.

## 3. Scans, search, and other specialised access paths

### Columnar analytics

Return to the payments report from section 1: sum amounts for November 2026. Let `paid_at` store the payment time used by this report. First consider a table containing exactly one billion payments, all from that month. Assume 200 uncompressed payload bytes per complete row and an 8-byte amount. Before accounting for indexes, compression or storage overhead, reading every full row examines 200 GB, while reading only the amount values examines 8 GB. These use decimal GB, where 1 GB is one billion bytes.

```text
row payload       10⁹ payments × 200 B = 200 GB
amount payload    10⁹ payments ×   8 B =   8 GB
```

The 25× payload-byte ratio explains the grouping advantage for this scan. Elapsed time also depends on filtering, compression, memory, CPU and storage throughput. The receipt still needs several fields from one payment, so a columnar engine must locate and assemble those fields for that read.

Now add surrounding months to the stored history. A columnar engine can keep minimum/maximum dates for each block of rows. **Pruning** uses those bounds to skip blocks that cannot match `paid_at >= 2026-11-01 AND paid_at < 2026-12-01`:

| Block's date range | Work for the November query |
| --- | --- |
| October 1–31 | skip: every date is before the lower bound |
| November 1–20 | scan needed amount values: dates all qualify |
| November 21–December 5 | inspect dates to filter boundary-crossing rows, then aggregate matching amounts |
| December 6–31 | skip: every date is beyond the upper bound |

The mixed block can require date-column reads as well as amount reads, so the original 8 GB calculation cannot simply be reused for arbitrary history. Compression can reduce stored bytes further. For example, repeated status values can use compact encodings, and the engine can sum a batch of amount values together instead of fetching complete records one by one. [Column metadata and pruning in Snowflake](https://docs.snowflake.com/en/user-guide/tables-clustering-micropartitions)

A row store can also avoid unrelated fields using a **covering index**, an index containing all fields the query needs. An index containing `paid_at` and `amount` is a candidate for this report. PostgreSQL can still need table-page checks to determine which rows belong to the query's read view. Compare the actual selected paths rather than assume every row-store report reads full rows. [PostgreSQL index-only scans](https://www.postgresql.org/docs/18/indexes-index-only-scans.html)

Large scans and aggregates often suit column grouping. The write cost depends on the engine. If it stores immutable data parts, repeated small edits can create new data and later merge/rewrite work. Batching inserts can reduce per-batch overhead in such an implementation. Measure the actual update frequency and background work; the family name does not specify one write algorithm.

A **warehouse** is an analytical store. A **derived** warehouse copy receives changes from authoritative payments rather than deciding the current payment fact itself. Suppose the source commits an amount correction from 40 to 35 at 12:00. Until ingestion applies it, the warehouse can still total the old 40. In the opening three-payment sample, that means 59 instead of 54.

A report can state “all source changes through 11:59 have been applied.” It must advance that cutoff past 12:00 only after the correction and all earlier relevant changes have arrived. An isolated recent event does not prove the earlier history is complete. The cutoff describes source-change progress, separately from the November business-date filter.

Keep reporting in the transactional system if it meets its target without harming transaction p99. A separate columnar copy can isolate scan work when reports accept its stated lag, while adding ingestion, correction and recovery work. Measure scan bytes, report latency, transaction latency and completed-copy progress before choosing the extra system.

### Term search and searchable versions

A room-history lookup supplies a room ID; text search supplies words. Start a separate, live-message example before any deletion: m17 has body `Red shoes arrived` at source edit version 6. These application edit counters identify source changes; they are separate from Cassandra's internal field timestamps.

A **search document** is the representation the index stores for searching, such as message ID, body, room ID and source version. The authoritative message can remain a relational row. For this example, **text analysis** lowercases words and splits on spaces, producing these records:

| Message | Body | Room |
| --- | --- | --- |
| m17 | `Red shoes arrived` | 42 |
| m18 | `Blue shoes delayed` | 42 |
| m19 | `Red coat arrived` | 99 |

An **inverted index** maps each term to matching message IDs. Its term-to-ID lists include:

```text
red    -> m17, m19
shoes  -> m17, m18
blue   -> m18
coat   -> m19
```

For a query requiring both `red` AND `shoes`, intersect the two lists: only m17 qualifies. With `red` OR `shoes`, their union contains m17, m18 and m19. Apply filters such as a requested room, then **rank** remaining candidates into a useful order. An illustrative ranking rule could put two-term matches before one-term matches; production relevance rules need representative queries and expected results. Text analysis and query semantics must agree about the terms being matched.

A copied room/permission filter can narrow candidates. Current authoritative permission and deletion state must control whether a result body or snippet is returned. If membership of room 42 was revoked while the index lagged, an old matching search document cannot grant that access.

Now edit live m17 to `Blue shoes arrived` at source version 7. A **shard** is a partition of the search index. A Lucene-style shard groups searchable entries into **segments** whose main term data is immutable. Replacing an indexed body adds a new entry and marks the old entry deleted in the new search view:

1. The source commits version 7. Search may still have version 6 because the change has not reached it.
2. Search accepts the replacement. A query using the existing published view can still return version 6.
3. A **refresh** makes the new view available to searches. It includes version 7 in segment B and hides version 6 in segment A. The AND query for `red shoes` now omits m17.
4. A later segment **merge** reclaims obsolete entries and combines data. Version 7 remains searchable; waiting for this cleanup was unnecessary for visibility.

![A live m17 edit moves from red-shoes version 6 to blue-shoes version 7 after refresh; a later segment merge reclaims the old entry](assets/storage-families/12-search-segments.svg)

The figure shows segment contents in the three published views; the accepted-before-refresh interval occurs between its first two panels. Source commit, index acceptance, refresh and reclamation are different events. Many edits therefore add indexing and merge work even when the visible record count is stable. A query across multiple shards must also gather and combine candidates. [Lucene 10.3.1 segments](https://lucene.apache.org/core/10_3_1/core/org/apache/lucene/index/package-summary.html) · [Elasticsearch refresh](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/refresh-parameter)

A relational store can maintain a text index alongside authoritative rows. PostgreSQL, for example, supports indexed full-text queries and ranking. Try that path when it meets relevance and latency targets under normal write load. A separate search service such as Elasticsearch or OpenSearch provides independent search capacity, while adding a maintained copy, ingestion lag and recovery work. Choose it for a measured requirement the simpler path misses. [PostgreSQL text search](https://www.postgresql.org/docs/18/textsearch-controls.html) · [Text-search indexes](https://www.postgresql.org/docs/18/textsearch-indexes.html)

### Vector retrieval

A support search should find “the remote peer closed the connection” when a user asks about “connection reset.” An **embedding model** maps text into an array of numbers, a **vector**. Its training can place related descriptions near one another. Store document vectors and produce the query vector with compatible model/version settings, dimensions and a chosen distance rule.

For arithmetic only, use these illustrative two-number vectors and query `[0, 0]`. They are not outputs of a real language model. Choose Euclidean distance: square the coordinate differences, add them and take the square root.

| Record | Vector | Distance from `[0, 0]` | Project |
| --- | --- | ---: | --- |
| A | `[1, 0]` | 1 | X |
| B | `[0, 2]` | 2 | Y |
| C | `[3, 0]` | 3 | X |
| D | `[0, 4]` | 4 | Y |

An exact unfiltered top-two query returns A and B. An **exact** scan compares every eligible vector under the selected metric. An **approximate nearest-neighbor index** can examine fewer candidates, trading query work against the chance of missing a true nearest result.

Suppose an approximate query examines A/C and returns those two. **Recall@2** against the exact top two is the number of exact neighbors retrieved divided by two: only A matches, so recall is `1/2 = 50%`. This measures retrieval of nearest vectors. Whether A/B are useful answers to the person's question is a separate model/relevance evaluation using labelled queries. A perfect geometric search over poor embeddings can still return poor answers.

Filtering changes the eligible population. If the user can see only project Y, the exact permitted top two are B and D. Retrieving the global top two A/B and then discarding X leaves only B; D never entered that small result set. Compare index-supported filtering with searching more candidates until enough permitted results are found. Measure latency and recall against the exact result under the same filter, plus the fraction of candidates that survive it. Return bodies under the authoritative permission/deletion rule from term search. [pgvector exact/approximate search and filters](https://github.com/pgvector/pgvector)

An edit also changes the retrieval representation. If source body version 7 is paired with a vector still computed from version 6, a query may miss the new meaning even when the displayed body is current. Store the source version with the vector, recompute after changes, and define when the updated vector becomes queryable. The application must prevent an older recomputation from overwriting a vector for a newer source version.

**pgvector** is a PostgreSQL extension that stores and searches vectors alongside other columns. When the body and its matching vector are ready, a transaction can update them together. If vector generation runs later, the same database still has a lag interval to manage. A separate vector service, such as [Milvus](https://milvus.io/docs/overview.md), can provide independent query/index capacity while adding the copy-maintenance and recovery work already seen with term search. Compare both against corpus size, update rate, filtered recall and permitted freshness.

### Time-series ranges and retention

A **time series** groups repeated measurements under one identity: a metric name plus named dimensions, or **labels**. A **sample** is a timestamp/value pair in that series:

```text
series   cpu_usage{host="web-7"}
samples  (12:00:00, 0.20), (12:00:10, 0.35)
```

The values are CPU fractions, 20% then 35%. Changing the value adds a sample to the same series. Changing `host` changes its identity. A query for web-7's last hour selects that identity and its samples within the requested interval. [Prometheus series identity](https://prometheus.io/docs/concepts/data_model/)

The number of distinct identities is **series cardinality**. If a per-core metric tracks 100 hosts with exactly eight cores each, all combinations give 800 series. Adding a unique request ID as a label can instead create a fresh identity per request. At 1,000 new IDs/s, one hour introduces 3.6 million identities. Recently receiving samples and still retaining old samples are different conditions, so track active series and retained/changing identities. Investigating the failed request by ID usually needs a separately searchable request record; that question differs from plotting a host's CPU over time.

![An illustrative web-7 query selects time chunks in an older block and the recent head, excluding earlier data](assets/storage-families/11-time-series-chunks.svg)

A **chunk** holds a compressed group of samples for one series. In this Prometheus example, a block index finds the matching series and its chunks for the interval. The illustrative 11:35–12:35 query combines chunks from the 10:00–12:00 block with recent samples in the **head**, the current ingestion area. These displayed boundaries are schematic, not a universal flush schedule. A **write-ahead log** (WAL) records recent changes for recovery, like the commit log already taught; ordinary range queries use the head/chunks rather than scanning that log. [Prometheus local storage](https://prometheus.io/docs/prometheus/latest/storage/)

Retention removes eligible old blocks. For a policy retaining raw samples for 90 days, a query beyond that interval needs another retained representation. Block-level removal can be coarser than an exact per-sample deadline. **Downsampling** replaces detailed measurements with coarser summaries. A configured summarization job might retain one-minute summaries longer:

| Six ten-second CPU samples within a minute | One-minute average | One-minute maximum |
| --- | ---: | ---: |
| 10%, 10%, 10%, 10%, 10%, 100% | 25% | 100% |

The average is useful for sustained load but hides the brief peak; the maximum preserves its height but loses exact timing and intermediate values. Once raw samples expire, neither summary reconstructs them. Choose and compute summaries before deleting the detail they require. Product-specific retention and summarization features vary.

For a larger deployment, assume a fixed set of one million series sampled continuously every ten seconds, with no missed samples. That produces 100,000 samples/s and 8.64 billion samples/day. The compressed 1.4 B/sample below is an average over many samples, not a fractional byte allocated to one observation.

| Assumed sample payload | Per day | 90 days |
| --- | ---: | ---: |
| 1.4 B/sample compressed average | 12.1 GB | 1.09 TB |
| 50 B/sample row representation | 432 GB | 38.9 TB |

These decimal-unit estimates omit indexes, series metadata, head/WAL storage, replicas and rewrite headroom. Measure actual compression and identity churn before provisioning. Recent-data crash survival depends on persistence and replication settings; the age-retention policy answers a different question. A wide-column time-range table can serve similar queries, while a time-series engine can supply specialised chunking, retention and summaries. Compare that benefit with the need for frequent historical corrections or joins on business records.

### Graph traversal

A dependency query asks which services A requires, directly or indirectly. A **node** represents a service, and a directed **edge** `A → B` means “A depends on B.” Use this small graph:

| From | To |
| --- | --- |
| A | B |
| A | C |
| B | D |
| C | D |
| D | A |

One **hop** follows one edge. A's outgoing **degree**, the number of outgoing edges, is two. To return distinct dependencies reachable from A, excluding A itself, expand one distance level at a time:

1. Start with A already visited. Its first-hop neighbors are B and C.
2. Expand B/C. Both reach D; add D once to the visited set and result.
3. Expand D. It reaches already-visited A, so stop that branch.

The result is B/C/D. The visited set prevents repeated expansion of shared nodes and cycles for this distinct-node query. A query requesting paths instead needs its own repetition and length rules. Set maximum depth, edge visits and elapsed time; a result-count limit alone cannot bound work spent seeking an absent target. If a budget is exceeded, mark the result incomplete or fail rather than label it a complete dependency set.

If the question is “which services are affected by changing D?”, follow the edges in reverse to find dependants. The relational representation `edges(from_id, to_id)` can support outgoing lookups with an index beginning in `from_id`, and reverse lookups with one beginning in `to_id`. A recursive query repeats those lookups. A graph store such as Neo4j exposes nodes/relationships and can locate neighboring edges through its adjacency structures. [Neo4j graph concepts](https://neo4j.com/docs/getting-started/appendix/graphdb-concepts/)

Compare both implementations on the same direction, filters, result, and stopping rule. Count edges examined and network trips when neighbors cross partitions. If every expansion reaches 300 fresh neighbors, the third hop alone can consider `300³ = 27 million` paths before pruning. A faster route to each next edge still leaves that expansion work. Graph storage becomes a candidate when variable-depth relationship traversal is central and measurements justify its layout and operating cost.

The traversal also needs a read-time contract. Isolate a smaller graph initially containing only `A → B` and `B → D`. One transaction replaces those edges with `A → C` and `B → E`. Separate hop reads can see old `A → B`, then new `B → E`, reporting E as reachable from A even though neither committed graph contains that path.

A **snapshot** fixes the committed edge view used for the whole traversal. In PostgreSQL, one ordinary recursive SELECT uses a statement snapshot; several separate SELECTs at its default Read Committed isolation can instead observe successive committed states. A Repeatable Read transaction can keep their read view fixed. Check the corresponding supported boundary in a graph candidate. A deployment-impact query may require a complete snapshot result; an exploratory recommendation may accept a documented mixed-time result. [PostgreSQL 18 read snapshots](https://www.postgresql.org/docs/18/transaction-iso.html)

### Object storage

An object store addresses file-like byte objects by a bucket and key. In an S3 general-purpose bucket `media-prod`, `videos/42/u9/master.mp4` is one complete key. The slashes group names by prefix; they do not create filesystem directories. A GET retrieves the video's bytes. A request with `Range: bytes=0-1023` retrieves its first 1,024 bytes, assuming the object is longer. Finding a scene or querying a JSON field inside an object requires a parser or separate access path. [S3 object names](https://docs.aws.amazon.com/AmazonS3/latest/userguide/object-keys.html) · [Object/range reads](https://docs.aws.amazon.com/AmazonS3/latest/API/API_GetObject.html)

Like a key-value store, the lookup starts from a key. The useful choice here is an interface and cost model suited to whole media, backups and analytical files or byte ranges. The application can keep a video's title, access policy and publication state in a database while object storage serves its bulk bytes. Replacing the video can publish a new uniquely named object rather than mutate those database fields inside the video.

For video 42, upload attempt `u9` has a unique destination key. The application owns this publication sequence:

| Stage | Object state | Database state and reader behavior |
| --- | --- | --- |
| Allocate upload | no completed object yet | store video42/u9 as `pending`; withhold publication |
| Complete upload | full object stored at the unique key | keep `pending` |
| Verify | check expected identity, size/checksum and required content validation | keep `pending` until checks pass |
| Publish | verified object remains at the same key/version | transaction conditionally marks the intended pending attempt `ready`; authorised readers may obtain its identity |

Publication must name the same verified bytes: pin an object version or verify a final object the uploader cannot overwrite. A multipart part's success alone is insufficient for this sequence; the object upload must be completed. If object creation succeeds but the publish transaction fails, keep it unpublished and retry verification/publication with the same upload identity. Alternatively, first mark the pending attempt `abandoned` so it cannot later publish, then delete its unreferenced unique object. An already-ready attempt must fail that abandonment condition. Publishing metadata before a completed, verified object would expose a link whose bytes are unavailable. A shared video ID does not make the database and object writes one transaction.

Object-store durability can use replication, erasure coding, or both. Erasure coding adds redundant fragments so the object can be reconstructed despite some lost fragments. That concerns failure survival. In S3, after a complete successful PUT, a later direct object read returns the written object, assuming no intervening overwrite or deletion. This direct read-after-write guarantee does not commit the separate database row. [S3 consistency](https://docs.aws.amazon.com/AmazonS3/latest/userguide/Welcome.html#ConsistencyModel)

A **content delivery network** (CDN) caches/distributes objects nearer readers. It can serve previously cached bytes after an origin key is overwritten. Publishing each video revision under a unique object identity lets the new metadata select the new bytes while old cached versions remain separately named. If using object version IDs, ensure the download and cache keys include the intended version identity. [CloudFront versioned content](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/UpdatingExistingObjects.html)

Measure **first-byte latency**, the wait before response bytes start arriving, separately from transfer throughput, the byte rate while data moves. Per-request connection, routing and lookup work can dominate many tiny fetches; transfer volume dominates large files once sustained transfer starts. Reuse through a CDN can reduce origin requests, while bursts still need testing against the actual key distribution, throttling and cache behavior. [S3 performance considerations](https://docs.aws.amazon.com/AmazonS3/latest/userguide/optimizing-performance.html)

### In-memory databases and caches

A **cache** holds a replaceable copy used to avoid repeating work at an authoritative source. After checking room access, a request for `room:42:recent` can use this flow:

| Cache state | Request action | Result |
| --- | --- | --- |
| Entry absent: a **miss** | query the message source, then fill the cache | return that source page |
| Entry present: a **hit** | reuse the cached page | avoid another source query |
| New message commits after fill | an existing entry can still be hit | return older history until refresh/removal |
| Entry expires or is removed | the next request misses | fetch from the source again |

**Hit rate** is hits divided by all cache lookups. For sequential requests K/K/K without removal between them, one miss then two hits gives 2/3. Three first-time keys K1/K2/K3 give 0/3 even if every value is immutable. The **working set** is data repeatedly used within the relevant period; size its resident keys/values plus metadata overhead against available RAM.

**Expiry** removes an entry after its configured lifetime, or TTL. **Eviction** removes entries under the cache's capacity policy, possibly before expiry. Neither deletes the source record. A 30-second TTL measures residence after fill; it does not prove the source data used for that fill was current. Suppose browsing room history accepts eventual updates, while the sender's immediate confirmation must use the fresh source read already taught. The cache serves the first contract, and writes/permission decisions keep their authoritative path.

A burst of 1,000 misses for one key can otherwise issue 1,000 identical source queries. **Request coalescing** shares one in-flight fetch among waiters for that key, within a bounded wait. Coalescing inside each app server can still produce one fetch per server. Unrelated key misses still require their distinct source-lookup work. Limit source work and waiting; reject excess requests, called **load shedding**, when the budget is exhausted. Test source p99 during cache loss rather than assuming misses are cheap.

An in-memory store can also own the data. Redis provides structured operations: a **sorted set** holds unique members with numeric scores and maintains their order. If A has 10 and B has 12, updating A's score to 13 makes a highest-first range return A/B. The server updates one member's position instead of the application fetching and sorting every member on each read. [Redis sorted-set updates](https://redis.io/docs/latest/commands/zadd/)

If this score is authoritative, losing RAM requires a recovery plan:

| Persisted state before a crash | Recovery of A after its accepted 10→13 update |
| --- | --- |
| Only an earlier RDB snapshot containing 10 | restore 10; later changes are absent |
| AOF recovery history including a durably flushed 13 update | replay that update and recover 13 |
| The 13 update was still before the required durable-flush boundary | accepted state may be lost |

**RDB** is Redis's point-in-time snapshot format. **AOF**, its append-only recovery file, records mutations for replay. Choose their persistence policy using the same forced-storage boundary as the earlier log lesson. A local recovery file also does not determine a promoted replica's state: Redis replication is asynchronous by default, so failover can expose a copy missing an accepted update. Specify accepted loss, persistence, replication and promotion behavior together. [Redis persistence](https://redis.io/docs/latest/operate/oss_and_stack/management/persistence/) · [Redis replication](https://redis.io/docs/latest/operate/oss_and_stack/management/replication/)

### Event logs and replay

In **event sourcing**, accepted business events are authoritative and the application derives current state from them. For order 42, a retained log can contain:

| Partition position | Event ID and fact | Projection after applying it |
| --- | --- | --- |
| 100 | e1: created with item I7 | item I7; status `created` |
| 101 | e2: payment confirmed, 40 | retain item; paid 40; status `paid` |
| 102 | e3: shipped with tracking T9 | retain item/payment; tracking T9; status `shipped` |

A **projection** is the maintained query representation in the last column. **Replay** applies retained events again to rebuild it. Appending position 102 can succeed while the projection has applied only through 101, so a status read can still say `paid`.

This retained business history has a different retention purpose from engine WAL/commit logs, which can recycle recovery records once data files persist them. In Kafka, each partition has ordered positions, or **offsets**. Keep an order's events on one partition under stable key routing; other orders can interleave, and separate partitions have no shared total order. Event timestamps do not replace that append order. The command handler must enforce legal transitions using a supported conditional append or serialised per-order writer; a broker's ordering alone does not validate them. [Kafka partitioned event logs](https://kafka.apache.org/41/getting-started/introduction/)

Define append success through the configured replication and acknowledgement policy. Kafka's `acks=all` waits for the current in-sync replica set, the caught-up copies counted by the service. Minimum-copy and promotion rules still matter: an in-sync set of one remains one copy. Replicated acceptance and forced local-disk storage are separate, as in the earlier log example. [Kafka acknowledgement settings](https://kafka.apache.org/41/configuration/producer-configs/#acks)

A consumer processes this partition in order. In one database transaction, apply an unseen stable event ID, record that it was applied, and advance the **checkpoint**, the last fully applied partition position. After a crash, replaying e2 finds its recorded identity and skips its effect. Commit state, deduplication record and checkpoint together so a crash cannot save only one of them. External side effects need their own idempotency boundary.

A snapshot through position 101 stores the full order state there. Retaining events after 101 lets replay add tracking T9 from 102. If creation/payment events have expired and no matching snapshot remains, event 102 cannot reconstruct the missing item/payment facts. Retention must preserve the promised reconstruction path.

### Ledgers and audit history

A ledger retains the entries explaining a balance. For a simplified transfer of 40 units from A to B, define negative as value leaving an account and positive as value entering it:

| Operation | Account | Signed movement |
| --- | --- | ---: |
| t7 | A | -40 |
| t7 | B | +40 |

The two movements sum to zero in the same unit. Commit both entries atomically under stable operation ID t7, using the transaction and duplicate-token rule already taught. A retry must return t7's result rather than append another transfer. A correction adds reversing/new entries so the earlier history remains inspectable.

A current-balance record answers “how much now?”; retained entries answer “which movements produced it?” Compute the balance from entries or maintain it in the same supported transaction. A separate asynchronous balance projection can lag.

Append-only application permissions preserve the intended write rule. Tamper evidence needs an additional check. A **hash chain** includes the previous record's digest in each next digest, so editing an earlier record changes later digests. Verify against a protected checkpoint held outside the history's rewrite authority; someone able to rewrite both history and its only checkpoint can recompute a matching chain. This audit control is a separate requirement from fast balance lookup or replica durability.

## 4. Choosing storage for chat history

A chat service needs to append messages and fetch the latest 20 messages that a member can see in a room. Order them by `sent_at` and then by a stable `msg_id`. An acknowledged send must survive the node failure the service promises to tolerate. A retry with the same message ID must never create a second message. The sender needs a read path that can retrieve an acknowledged message immediately. If more than 20 newer messages have arrived, the sender needs to fetch it by ID instead of relying on the first page. Treat room membership as authoritative when deciding who may read.

### Start with an indexed relational table

Store one row per message and enforce a unique message ID within its agreed scope. A PostgreSQL B-tree on `(room_id, sent_at DESC, msg_id DESC)` can seek to the room and return rows in the requested order. Keeping the body in the table lets the index stay smaller, at the cost of fetching each selected row from the table.

```sql
CREATE UNIQUE INDEX messages_id ON messages (msg_id);
CREATE INDEX messages_recent
    ON messages (room_id, sent_at DESC, msg_id DESC);

SELECT msg_id, sent_at, body
FROM messages
WHERE room_id = $1
ORDER BY sent_at DESC, msg_id DESC
LIMIT 20;
```

The planner can use the index for ordering without a separate sort. Retrying the same send returns its stored message/locator instead of generating another timestamp. The API must bind the stable ID to that same send. Measure p99 with the index, WAL and replicas active. [PostgreSQL indexes and ordering](https://www.postgresql.org/docs/18/indexes-ordering.html)

| Engine/access structure | Read work | Write cost to include |
| --- | --- | --- |
| B-tree: sorted entries in pages | descend to the room's range, then follow ordered entries | table and affected index pages, including splits |
| LSM: the memtable/files already traced | reconcile relevant runs and merge a range | log/flush work plus sustained compaction |
| Hash index | locate an exact key; it does not maintain this range order | maintaining the hash structure |

This local hash index is distinct from hashing a partition key to choose replica owners. In PostgreSQL an ordinary index lookup can fetch the body from the heap, the table's row storage. In InnoDB a secondary entry instead supplies the primary key used to reach the row in the primary index. Compare the actual route and working set rather than assign one disk-read count to a family.

### Acknowledge, fail over, and read the send

Assume local durable WAL is enabled and PostgreSQL has one required synchronous standby S, configured through `synchronous_standby_names`. The leader accepts a message; the immediate sender read uses a fresh committed-data view on the leader or a replica known to have applied that commit.

| Commit mode in this configuration | What success waits for at S | Can a fresh read on S still be old? |
| --- | --- | --- |
| `synchronous_commit = on` | durable WAL flush | yes, until S replays the change |
| `remote_apply` | durable WAL plus replay | the required commit is now applied |

Promotion must select a replica containing the acknowledged log, and recovery must apply that log before serving the new leader's reads. Promoting some other lagging copy can lose the promise. If required S cannot respond, these writes wait or fail within configured timeouts; relaxing the requirement changes the failure contract. `remote_apply` also adds replay waiting to write latency. [PostgreSQL 18 synchronous commit](https://www.postgresql.org/docs/18/runtime-config-wal.html#GUC-SYNCHRONOUS-COMMIT)

### Express the same lookup in Cassandra

Here the partition key supplies the read route, and clustering columns supply the order within that partition. The Cassandra schema below expresses the same descending room-range requirement. Validate timestamp precision and ID comparison when moving data between stores. The application checks membership before issuing either lookup.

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

The question mark is a bind marker for a prepared CQL statement. The queries express the same room/order/limit access pattern. PostgreSQL seeks through a secondary index and can fetch message bodies from its heap. Cassandra routes to replicas of the room partition and can reconcile entries from memory and multiple SSTables on those replicas. This candidate relies on immutable full-key retries. A schema whose primary key contains room/time does not independently enforce global message-ID uniqueness; additional mapping/conditional coordination can change the decision. Estimate the busiest partition before choosing it. [Cassandra CQL SELECT](https://cassandra.apache.org/doc/latest/cassandra/developing/cql/dml.html)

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

Choose the write acknowledgement and the read route from the required failure and freshness cases. Test the sender's read immediately after acknowledgement while a replica is down. For the partitioned design, return the message locator with the send response so the sender can address that row without querying all shards.

A history merge that receives an error from one shard cannot certify a complete latest-20 result. If the product permits partial history, mark it explicitly. Otherwise return an error or retry within the request budget. Measure p99 history latency with the expected shard fan-out and replicas under load, as well as write headroom during compaction. The reason to switch is a measured limit that the new design relieves at an acceptable read and operating cost.

If the comparison favours moving existing history, backfill the target by room and time window, replicate in-flight changes from a known position, and compare recent pages and deletion state before routing reads over. Keep a single authority for writes until cutover and define how to recover the old path if the switch fails.

### Add search and reporting where their workloads justify it

First test a source-local text index; split out search when relevance or measured isolation/capacity needs justify another maintained copy. Current source membership/deletion state controls returned bodies and snippets.

For reporting, compare a suitable replica or daily counts with a derived columnar store. Publish its last complete source interval; reporting lag need not stop message sends.

### Follow an edit into the search index

The message store owns body/version; membership records own access. **Change data capture** (CDC) reads committed source changes, such as through PostgreSQL logical decoding. A **transactional outbox** instead records the change and its event in the same source transaction, with a relay publishing afterward. Separate source/index calls can leave a committed edit unindexed, or an index timeout can hide a successful index write.

For this failure trace, restart the live search example with source and index both at edit version 6:

![A committed edit reaches search, then a delayed retry arrives after a newer version](assets/storage-families/09-search-edit-versions.svg)

Version 7's index request times out, version 8 later succeeds, then retry 7 arrives. Use a stable document ID and a source-version condition so 7 cannot overwrite 8. Elasticsearch external versioning supports this ordering; refresh still controls search visibility. [Elasticsearch index API](https://www.elastic.co/docs/api/elasticsearch/operation/operation-index)

A delete needs retained logical deletion/version state across the supported replay window. For example, keep `{id: m17, version: 9, deleted: true}` as an indexed record excluded from results, and reject older events against version 9. Native deleted-document version bookkeeping eventually expires; it is insufficient by itself for an arbitrarily delayed replay. Purge the logical marker only after its replay-safety condition is met. [Elasticsearch delete retention](https://www.elastic.co/docs/api/elasticsearch/operation/operation-delete)

To build or recover search, load a source snapshot tied to change position P, then replay after P. An unrelated snapshot/start position can miss changes during loading. If required history expires, take a new matching snapshot instead of claiming a complete replay. Monitor applied-source lag against the freshness budget, rejected updates, and retained source WAL: a stalled PostgreSQL replication slot can retain disk until a configured limit invalidates it. Keep a defined fallback/disable path for search and one authority for message writes. [PostgreSQL logical decoding](https://www.postgresql.org/docs/18/logicaldecoding-explanation.html)

## 5. Comparing candidates in a review

Record the operation's input, result order, required atomic rule, acceptable staleness and failure behavior. Add peak work, busiest-key traffic, retained bytes, working-set RAM and p99 target. Compare the present store, an added access path, and a separate store against those same requirements.

| Required operation | Candidate already examined | Limiting check |
| --- | --- | --- |
| Change related facts together | relational transaction | constraints, concurrent writers and cross-partition coordination |
| Fetch/claim a complete key | key-value operations | atomic condition and consistency of the actual read path |
| Read/change bounded nested facts | document record | shared-fact authority and update boundary |
| Fetch a partition's sorted range | wide-column table | hot/oversized partitions and maintained alternate routes |
| Aggregate selected columns | columnar layout | selected scan bytes, edits and copied-data cutoff |
| Find/rank words | term index | source-to-index lag, refresh and authoritative access checks |
| Find nearest numeric representations | vector index | recall under the same filter; postfiltering can omit eligible neighbors |
| Read measurements by series/time | time-series layout | identity count, retained detail and summary loss |
| Follow variable-depth relationships | graph or indexed edges | direction, traversal budget and snapshot scope |
| Fetch file bytes/ranges | object store | publication across metadata/object boundaries and cache identity |
| Reuse derived hot results | cache | reuse rate, allowed staleness and source capacity during misses |
| Rebuild state from ordered facts | retained event log | ordering scope, checkpoint and snapshot/suffix retention |
| Explain balances/audit history | ledger entries | atomic balanced writes, retry identity and protected audit reference |

### Settings that change the result after success

| Deployment | Choice to verify | Distinction already derived |
| --- | --- | --- |
| PostgreSQL | `synchronous_commit`, `synchronous_standby_names`, promotion policy | remote flush versus replay; only the required copies were awaited |
| MongoDB | write concern, read concern and read preference | acknowledgement, eligible data state and serving member are separate; a majority label alone does not establish a latest read |
| DynamoDB | `ConsistentRead` and table versus GSI route | a strong table read does not make an alternate GSI read strong |
| Cassandra | read/write consistency and commit-log sync | replica replies, timestamp reconciliation and forced persistence are separate |
| Elasticsearch | refresh behavior and source-version/deletion policy | accepted indexing, searchable visibility and replay safety differ |
| Redis | persistence/flush and replica/promotion policy | locally recoverable history does not establish a promoted copy's state |

These are deployment checks, not portable defaults. Verify the supported combination and failure behavior in the version being evaluated. [MongoDB read concerns](https://www.mongodb.com/docs/manual/reference/read-concern/) · [DynamoDB read paths](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/HowItWorks.ReadConsistency.html) · [Elasticsearch refresh](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/refresh-parameter)

Measure the work that could change the choice: the hottest owner, scanned files/markers, background rewrites, copy lag, source traffic during cache misses and retained recovery history. Healthy cluster averages can hide a saturated partition.

If the authority cannot meet its write contract, fail or retry within its budget; a timeout can still require an idempotent retry. A derived search/reporting outage can degrade only the reads whose contract permits it. Return partial results or older data explicitly, and retain a tested reconstruction path. Every added representation needs an owner for its updates, deletions and recovery.

## 6. Marketplace storage exercise

A marketplace reads product pages by ID, offers ranked text search, and aggregates months of sales. Inventory must never go negative. A price edit must take effect at checkout as soon as the edit is acknowledged. Search can lag up to 30 seconds. Sketch the first deployment and explain which path you would split out first. Name two failures the design must handle and one measurement that could change your decision.

<details><summary>Compare with a worked answer</summary>
<p>Start with authoritative product prices, inventory, and orders in a relational database. Checkout reads the current price and reserves stock under a transaction or conditional update that enforces nonnegative inventory. Define the concurrency rule for an edit and checkout that overlap. A checkout that starts after the edit is acknowledged uses the edited price. A product page can read the same store by ID. A document model is plausible for the product page when variants are nested and bounded, but the stock reservation still needs a store and operation that enforce its rule.</p>
<p>Try indexed search in the database and measure relevance and load. If search needs independent capacity, build a derived index with a 30-second freshness budget. Search can show an older displayed price within that budget. Checkout reads the authoritative price and handles any discrepancy explicitly. If indexing exceeds the 30-second budget, use a fresh-enough bounded fallback or disable search; serving older results requires an explicitly relaxed product contract. If a checkout response is lost, retry with the same operation token instead of reserving stock again.</p>
<p>Compare reporting on a replica with loading a columnar store. Measure how many bytes typical reports scan and whether running them raises transactional p99 latency. Choose one change at a time and draw the authoritative write path and its derived reads. A common mistake is letting checkout accept the price returned by search.</p>
</details>

Related notes cover [access patterns and keys](../03-data-modeling/01-access-patterns-and-keys.md), [index fundamentals](../03-data-modeling/07-index-fundamentals.md), [indexes, copies, and caches](../03-data-modeling/02-indexes-copies-and-caches.md), [write-ahead logging and recovery](02-write-ahead-logging.md), [transaction isolation](../06-consistency/01-transaction-isolation-and-mvcc.md), and the [Redis series](../13-redis/01-keys-values-and-commands.md).
