# Messaging and Streams

## 1. Interview Positioning

- Why does a synchronous call between two services lower the availability of both?
- Is this work for one worker, or a fact that several services react to?
- How does a log serve as both a queue and a topic, and what does replay cost?
- What does the partition key decide, and what breaks when you add partitions?
- Where does exactly-once hold, and what do you build instead outside that boundary?
- How do you write to a database and publish an event without losing either?
- How many partitions and consumers does a workload need, and how long does recovery take?
- How do you detect and handle slow consumers, poison messages, and lag that outgrows retention?

## 2. The Problem

`Checkout` calls `Inventory` over HTTP to decrement stock and waits for `200 OK` before answering the user.

![Synchronous call from Checkout to a slow Inventory](assets/messaging-and-streams/01-sync-coupling.svg)

Every waiting request holds a thread, a connection, a database transaction, and a load-balancer slot. By Little's law, requests in flight equal arrival rate times latency:

```text
in_flight = arrival_rate × latency

1,000 req/s × 20 ms  =    20 requests in flight
1,000 req/s × 800 ms =   800 requests in flight   (Inventory in a GC pause)
```

The arrival rate did not change. `Checkout` now needs 40 times the threads. When it runs out, its own health checks time out and the load balancer removes a service whose code and database are healthy.

![Cascade from a slow Inventory to a healthy Checkout](assets/messaging-and-streams/02-cascade-failure.svg)

Availability multiplies along a synchronous chain. Two services at 99.9% give at most 99.8%; three give 99.7%. A synchronous call couples availability, latency, and throughput between services that different teams own and deploy.

> [!IMPORTANT]
> A synchronous call needs the callee to be up, fast, and have spare capacity at the moment of the call. An asynchronous call needs only that something durable accepts the message now and that the callee reads it later.

## 3. Alternatives

| Approach | What it fixes | Why it is not enough on its own |
|---|---|---|
| Timeouts, retries, circuit breaker | Caller fails fast instead of piling up threads | The work still fails while the callee is down. Retries add load to a struggling callee. |
| Fire-and-forget (send, do not wait) | Caller latency | A crash or network drop loses the request. Nothing stores it. |
| Database table as a queue | Durable, transactional with business writes | Works up to a point (see below). Polling load, table bloat, and one database's write rate set the ceiling. |
| Two-phase commit across services | Atomic update in both services | Every participant must be up for any commit. A coordinator crash blocks participants holding locks. |
| Message broker | Durable hand-off, caller and callee decoupled in time and rate | Adds a system that must itself be durable and available |

A table used as a queue is the right first design at low volume, and many production systems run on it:

```sql
-- worker claims one job; SKIP LOCKED lets many workers poll without blocking each other
BEGIN;
SELECT id, payload FROM jobs
WHERE status = 'ready' AND run_at <= now()
ORDER BY run_at
FOR UPDATE SKIP LOCKED
LIMIT 1;
-- do the work, then:
UPDATE jobs SET status = 'done' WHERE id = $1;
COMMIT;
```

It fails at scale for three reasons. Every worker polls, so idle workers still load the database. Each `UPDATE` writes a new row version, so the table needs constant vacuuming. Fan-out to a second consumer needs a second status column or a second table. A broker removes all three.

## 4. The Mechanism

Each layer of the mechanism exists because the layer below it hits a limit:

| Layer | What it adds | Limit that forces the next layer |
|---|---|---|
| Synchronous call | Caller gets an answer now | Caller inherits the callee's latency and availability |
| Broker | Durable hand-off; caller and callee run at different times and rates | Who reads a message, and what happens to it after? |
| Log | One ordered, retained file serves queues, topics, and replay | One file is bounded by one disk and one machine |
| Partitions | N logs, written and read in parallel | Order now holds only inside one partition |
| Consumer groups | Partitions split across readers, offsets as progress | Crashes and rebalances cause re-delivery |
| Idempotent consumers | Re-delivery becomes harmless | Writing to a database and publishing are still two writes |
| Outbox / CDC | One transaction drives both | |

### The broker

`Checkout` writes a message to the broker and returns. `Inventory` reads it when it is ready.

![Checkout and Inventory with a broker between them](assets/messaging-and-streams/03-broker-as-seam.svg)

The broker decouples four things:

- Time. `Inventory` can be down for ten minutes. `Checkout` keeps taking orders, and the user-visible failure changes from "orders fail" to "stock counts are stale".
- Rate. `Checkout` sees 10,000 orders in one second and 100 in the next. `Inventory` processes at the average rate while the broker holds the backlog.
- Scale. Consumers are added without touching producers.
- Topology. A new `FraudCheck` service reads the same messages. `Checkout` does not change or redeploy.

The broker must do three jobs well, and every broker makes different trade-offs on them:

| Job | Failure if done badly |
|---|---|
| Accept writes fast | Producer latency returns, and with it the coupling |
| Store durably until read | A crash between accept and delivery loses business state |
| Hand off to consumers | Lost or duplicated work |

### Queue vs topic

A message has either one intended recipient or many.

```text
QUEUE (point-to-point)              TOPIC (publish/subscribe)
producer --> [ m m m ] --> worker   producer --> [ m m m ] --+--> Inventory
                                                             +--> FraudCheck
one message, one consumer                                    +--> Analytics
deleted after ack                   one message, every subscriber gets a copy
```

| Property | Queue | Topic |
|---|---|---|
| Recipients per message | One worker | Every subscriber |
| Purpose | Distribute work | Announce a fact |
| After delivery | Deleted | Retained, can be re-read |
| Adding a consumer | Takes work from existing workers | Adds an independent reader |

Ask "is this work or a fact?" Charging an order exactly once is work and goes on a queue. "Order created", which three services react to, is a fact and goes on a topic. One event often needs both.

A common bug is using the wrong shape: a queue used to broadcast (the second subscriber takes messages from the first), or a topic used to distribute work (every worker does every job).

### The log

The simplest durable broker is an append-only file:

```text
offset:   0     1     2     3     4     5     6     7     8
file:   [ m0 ][ m1 ][ m2 ][ m3 ][ m4 ][ m5 ][ m6 ][ m7 ][ m8 ] ...
         ^              ^                       ^
       reader A       reader B               reader C
       offset=0       offset=4               offset=7
       (replaying)    (behind)               (current)
```

Producers append. Each record gets an offset, a permanent integer address. Each consumer stores the offset it has reached; the broker does not track who read what.

This one structure gives:

- A queue: one consumer group reads each record once.
- A topic: several groups each keep their own offset and each sees every record.
- Replay: reset an offset to re-read history. A new analytics service reads last year's orders. A consumer with a bug is fixed and replays. A delete-on-ack queue cannot do this.
- Retention separate from delivery: how long a record exists is set by the retention policy (7 days, 1 TB, forever, latest value per key). Whether it was delivered is each consumer's own offset.

Kafka, Kinesis, Pulsar, and database write-ahead logs (Postgres WAL, MySQL binlog) are logs. RabbitMQ and SQS are queues that delete on ack. Which family a system belongs to predicts most of its other properties.

### Partitions

One log is limited by one machine's disk and network. A Kafka topic is N independent logs called partitions, each on a different broker with replicas on others.

```text
Topic "orders" (4 partitions)
partition 0:  [ o0  o4  o8  o12 ... ]   broker A
partition 1:  [ o1  o5  o9  o13 ... ]   broker B
partition 2:  [ o2  o6  o10 o14 ... ]   broker C
partition 3:  [ o3  o7  o11 o15 ... ]   broker A
```

> [!IMPORTANT]
> Order holds inside one partition and nowhere else. `o2 < o6 < o10` is guaranteed. Nothing is guaranteed between `o3` and `o4`.

The producer chooses the partition:

1. Round-robin or sticky batching when records have no ordering relationship (log lines, metrics).
2. `hash(key) % N` when records with the same key must stay in order. This is the usual case.
3. An explicit partition number, for tooling and manual repair.

Choose the key that names the smallest unit that needs order:

| What must stay ordered | Partition key |
|---|---|
| Events of one order (`CREATED → PAID → SHIPPED`) | `order_id` |
| Changes to one database row (CDC) | primary key |
| Transactions on one bank account | `account_id` |
| Readings from one device | `device_id` |

Global order across a partitioned topic needs a single partition, which limits throughput to one machine. Ask for order per key, never globally.

Hot partitions appear when a few keys carry most of the traffic: a large customer, a viral product, or a `null` key from a bug. Fixes:

- Compose the key (`customer_id + product_id`) when order is only needed at the finer grain.
- Salt the key with a random suffix when order is not needed for that key at all.
- Alert when one partition's byte rate exceeds about 3 times the median.

> [!WARNING]
> Adding partitions changes `hash(key) % N`, so existing keys move to new partitions. Records for one key can then be split across two partitions, and order for that key breaks during the change. Choose the partition count up front with headroom.

### Consumer groups and offsets

A consumer group is a set of processes that share a topic. Each partition belongs to exactly one member of the group at a time.

```text
Topic "orders", 6 partitions

group "billing" (3 consumers)          group "analytics" (6 consumers)
  consumer-1: p0 p1 p2                   one partition each
  consumer-2: p3 p4                      own offsets, independent of billing
  consumer-3: p5
```

Consequences:

1. Useful parallelism in one group is capped at the partition count. A seventh consumer on six partitions is idle.
2. One partition is read by one thread in order, so per-key order survives end to end.
3. Groups do not coordinate with each other. Each stores its own offsets (in Kafka, in the internal `__consumer_offsets` topic; with Kinesis KCL, in DynamoDB).

The consumer commits its offset after processing:

```python
while True:
    records = consumer.poll(timeout=1.0)
    for record in records:
        process(record)       # may fail
    consumer.commit()         # commit only after every record succeeded
```

Commit before processing and a crash loses the batch. Commit after and a crash between processing and commit re-delivers the batch. Delivery semantics, below, covers this choice.

#### Rebalancing

When a member joins, leaves, or misses heartbeats, the group coordinator (a broker) reassigns partitions.

![Eager rebalance after consumer-3 crashes](assets/messaging-and-streams/04-consumer-rebalance.svg)

| Protocol | Who pauses | Notes |
|---|---|---|
| Eager (original) | The whole group, shown above | Every member gives up all partitions, then all are reassigned |
| Cooperative incremental (Kafka 2.4+) | Only the partitions that move | Client-side; needs extra rounds |
| Server-side protocol, KIP-848 (GA in Kafka 4.0) | Only the partitions that move | Broker computes assignments; no group-wide barrier |

Common causes of unwanted rebalances:

- A GC pause longer than `session.timeout.ms` (45 s default) makes the coordinator think the consumer died.
- Processing one batch takes longer than `max.poll.interval.ms` (5 min default). The consumer is removed before it commits, and the next owner re-processes the same batch and can hit the same limit.
- A rolling deploy of N pods causes N rebalances. Static membership (`group.instance.id`) lets a restarted pod rejoin with its old assignment if it returns within the session timeout.

### Head-of-line blocking

One partition is processed by one thread in order. If record `o42` takes 30 s (slow API, retry loop), records `o43` onward wait even if each takes 10 ms. Lag grows on that partition while others are healthy.

```text
partition p2:  [ o40 ][ o41 ][ o42 slow ][ o43 ][ o44 ][ o45 ]
                 done   done   processing  waiting waiting waiting
```

Fixes, in order of preference:

1. Finer keys and more partitions, so a slow key blocks fewer other keys.
2. Dispatch by sub-key inside the consumer. One thread reads the partition in order and hands records to a worker pool by `hash(order_id)`. Order holds per `order_id`, and the partition makes progress in parallel. Offsets are committed only up to the lowest record not yet finished. Confluent's Parallel Consumer implements this.
3. Bound the time per record. Past the limit, send the record to a DLQ (section 7) and move on.
4. Accept the block when re-ordering would corrupt state, and document that choice.

#### Share groups: queue semantics on Kafka

Kafka 4.2 made share groups (KIP-932, "Queues for Kafka") production-ready. Members of a share group read from the same partitions concurrently. The broker tracks each record's state (available, acquired, acknowledged) and delivery count, as SQS does.

| | Consumer group | Share group |
|---|---|---|
| Unit of assignment | Partition | Record |
| Max useful consumers | Partition count | Not bounded by partitions |
| Order | Per partition | None |
| Ack | Offset commit (everything before offset N) | Per record, with redelivery after a lock timeout |
| Use for | Ordered event processing | Independent jobs, where head-of-line blocking is the problem |

Share groups remove the partition cap for work that does not need order. The queue vs topic choice above now becomes a choice of consumer type on the same Kafka topic.

### Replication and durability

Each partition has a leader and followers. Followers that have caught up form the in-sync replica set (ISR). A write is committed when every ISR member has it. See [Replication From First Principles](../05-scaling-data/01-replication.md) for the general model.

| Producer `acks` | Broker answers after | Data lost when |
|---|---|---|
| `0` | Nothing; no answer | Any failure |
| `1` | Leader writes it | Leader dies before a follower copies it |
| `all` | Every ISR member has it | The whole ISR is lost |

> [!WARNING]
> `acks=all` waits for the current ISR, and the ISR can shrink to the leader alone. With `min.insync.replicas=1`, `acks=all` then gives the durability of `acks=1`. Use replication factor 3 with `min.insync.replicas=2`; the leader rejects writes when fewer than 2 replicas are in sync.

That rejection is a deliberate choice of consistency over availability. A second one: if every ISR member is lost, `unclean.leader.election.enable=false` (the default) keeps the partition offline rather than electing a stale replica that would drop committed records.

A deposed leader that comes back cannot accept writes. Every leader change increments a leader epoch; followers and clients reject requests from an older epoch. This is the fencing pattern from [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md). Since Kafka 4.0, cluster metadata and controller election run on KRaft (Raft inside Kafka); ZooKeeper is removed.

Cross-region replication (MirrorMaker 2, Confluent Cluster Linking) is asynchronous. Its lag is separate from consumer lag, and it sets the RPO of a regional failover. Measure it per partition. See [Multi-Region Design and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md).

### Delivery semantics

![Ack placement and the three delivery semantics](assets/messaging-and-streams/05-delivery-semantics.svg)

| Semantics | Implementation | On crash |
|---|---|---|
| At-most-once | Commit offset, then process | Message lost |
| At-least-once | Process, then commit | Message processed again |
| Exactly-once | Processing result and offset commit in one transaction | Neither or both |

At-least-once is the default for Kafka without transactions, SQS, Kinesis, and RabbitMQ with manual acks. Use at-most-once only when losing a record is cheaper than processing it twice (sampled metrics, debug logs).

Exactly-once needs the side effect and the offset commit in one transaction. That is possible only when both live in one system. An email send and a Kafka offset commit cannot share a transaction.

Kafka's exactly-once (EOS) covers read-from-Kafka, write-to-Kafka pipelines and has three parts:

1. Idempotent producer. The broker deduplicates retries by producer ID and per-partition sequence number. On by default since Kafka 3.0, with `max.in.flight.requests.per.connection` up to 5. It also stops retries from reordering records.
2. Transactions. Output records and the input offset commit are written atomically (`sendOffsetsToTransaction`).
3. `isolation.level=read_committed` on downstream consumers, so they skip records from aborted transactions. Without it, they see uncommitted output.

Any side effect outside that Kafka cluster (a database write, an HTTP call) is at-least-once. The practical rule:

1. Use at-least-once delivery.
2. Make every consumer idempotent.
3. Use transactions only inside one system: Kafka transactions for Kafka-to-Kafka, a database transaction for outbox-to-database.

### Idempotent consumers

Processing the same message twice must give the same end state as processing it once.

```python
# not idempotent: a redelivery credits the account twice
def on_credit(event):
    db.execute("UPDATE accounts SET balance = balance + ? WHERE id = ?",
               event.amount, event.account_id)

# idempotent: a redelivery hits the unique key and does nothing
def on_credit(event):
    db.execute("""
        INSERT INTO ledger (event_id, account_id, amount)
        VALUES (?, ?, ?)
        ON CONFLICT (event_id) DO NOTHING
    """, event.event_id, event.account_id, event.amount)
```

![Idempotent consumer with a dedup store](assets/messaging-and-streams/06-idempotency-loop.svg)

Three ways to get idempotency, cheapest first:

1. Natural idempotency. `SET status = 'SHIPPED'` gives the same result when run twice. Model state as assignments rather than increments where the domain allows it.
2. Dedup table. Insert `event_id` into `processed_events` and do the work in the same database transaction. A duplicate `event_id` fails the insert and rolls back the work. Expire rows after a period longer than the longest possible redelivery delay (retention plus retry delays); a shorter TTL lets a late duplicate through.
3. Idempotency key on the downstream API. For side effects in another system (a payment, an email), send an `Idempotency-Key` header; the receiver stores `key → result` and returns the stored result on retry. See [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md).

What `event_id` is decides which duplicates are caught:

| `event_id` | Catches broker redelivery | Catches producer publishing twice |
|---|---|---|
| `uuid()` generated at publish | Yes | No, each publish gets a new ID |
| Derived from the business fact, e.g. `hash(order_id, "PAID")` | Yes | Yes |

### Writing to a database and publishing an event

```python
def place_order(order):
    db.insert(order)                       # 1
    broker.publish("OrderCreated", order)  # 2
    # crash between 1 and 2: the order exists and nobody downstream knows
    # swap the order: the event exists for an order that was never saved
```

The database and the broker share no transaction, so no ordering of the two calls is safe. This is the dual-write problem.

#### Transactional outbox

Write the event to an `outbox` table in the same transaction as the business row. A separate relay publishes outbox rows.

![Transactional outbox](assets/messaging-and-streams/08-outbox-pattern.svg)

```sql
BEGIN;
  INSERT INTO orders (...) VALUES (...);
  INSERT INTO outbox (event_id, topic, key, payload)
       VALUES (:event_id, 'orders.events', :order_id, '{...}');
COMMIT;
```

The relay can crash after publishing and before marking the row sent, so it publishes again. Delivery downstream is at-least-once, which idempotent consumers handle. Index the unsent rows, publish in batches, and delete or archive sent rows.

#### Change data capture (CDC)

A CDC tool such as Debezium reads the database's replication log (Postgres WAL, MySQL binlog) and publishes each row change, keyed by primary key.

```mermaid
flowchart LR
    A[Service] -- writes --> B[(Postgres)]
    B -- WAL --> D[Debezium]
    D --> K[Kafka topic per table]
    K --> C[Consumers]
```

CDC needs no application change, but its events are the physical schema: every column change, including ones no consumer cares about, and every migration reaches consumers with no contract in between. Use raw CDC for infrastructure feeds (warehouse loads, search indexes). For events other services depend on, run CDC on the outbox table: the application controls the event shape, the transaction gives atomicity, and Debezium replaces the polling relay.

#### Event sourcing and CQRS

These two are not fixes for the dual write. They change what is stored and how it is read.

- Event sourcing stores the events as the source of truth and derives current state by replaying them. There is only one write, to the log, so the dual write does not arise. Costs: events must stay readable for years (versioned schemas, upcasters), and every query on current state needs a projection.
- CQRS uses one model for writes and separate read models (search index, cache, denormalized tables), updated from the event stream or CDC. Reads lag writes by milliseconds to seconds. Read-your-writes needs extra work: read from the write store right after a write, or return a version the client waits for.

Apply CQRS to one bounded area with many reads and varied query shapes (a catalog, a dashboard), not to a whole system.

```mermaid
flowchart LR
    S[Service] -- txn write --> DB[(Postgres + outbox)]
    DB -- WAL --> CDC[Debezium]
    CDC --> K[Kafka]
    K --> ES[(Search index)]
    K --> AN[(Warehouse)]
    K --> EX[Other services]
```

A multi-step business process across services (reserve stock, charge card, ship) runs as a saga of these events with compensating steps. See [Distributed Transactions](../06-consistency/03-distributed-transactions.md).

## 5. Logical vs Physical

| Logical | Physical |
|---|---|
| Topic | A name plus N partitions spread across brokers |
| Partition | A directory of segment files on the leader broker, copied to each follower |
| Record | An entry in a compressed record batch inside a segment file |
| Offset | The record's position in the partition; found through the sparse offset index |
| Consumer group progress | One record per (group, partition) in the compacted `__consumer_offsets` topic |
| Consumer group membership | State held by the group coordinator, one broker chosen by hashing the group ID |
| Outbox | A table in the service's own database, read by a relay or by CDC |
| SQS message | A copy stored redundantly across availability zones, hidden while in flight, deleted on ack |

### Physical layout of a log

A Kafka partition on disk is a directory of segment files:

```text
orders-3/
  00000000000000000000.log        records, offsets 0 .. 1,048,575
  00000000000000000000.index      sparse map: offset -> byte position
  00000000000000000000.timeindex  sparse map: timestamp -> offset
  00000000000001048576.log        active segment, appends go here
  ...
```

- A read for offset N binary-searches the segment file names, then the sparse index, then scans a few KB.
- Retention deletes whole closed segments, which is a file delete, not a per-record operation.
- Compaction (`cleanup.policy=compact`) rewrites closed segments to keep only the latest record per key. A record with a null value (a tombstone) deletes the key. A compacted topic is a table stored as a log.

### Why a log broker is fast

| Mechanism | Effect |
|---|---|
| Sequential appends only | Disk and SSD sequential write speed, no random I/O on the write path |
| OS page cache instead of a broker cache | Recent records are read from memory; the broker heap stays small |
| Zero-copy (`sendfile`) | Bytes go from page cache to socket without passing through user space |
| Batching and compression per batch | One request carries thousands of records; compression works across records |
| Consumers read sequentially | A caught-up consumer reads from page cache; a replaying consumer reads disk sequentially |

## 6. Variants and Settings

### Choosing a system

| | Kafka | Pulsar | Kinesis | Pub/Sub | SQS | RabbitMQ |
|---|---|---|---|---|---|---|
| Family | Log | Log, with queue subscriptions | Log | Topic with per-subscription acks | Queue | Queue |
| Order | Per partition | Per partition or key | Per shard | Per ordering key | FIFO queues, per message group ID | Per queue, with one consumer |
| Replay | Yes, within retention | Yes | Yes, within retention | Seek to a time or snapshot | No | No (streams plugin aside) |
| Retention | Time or size; tiered storage (production-ready in 3.9) | Tiered storage | 24 h default, up to 365 days | Up to 31 days | 4 days default, max 14 | Until acked |
| Operations | Self-run or managed (MSK, Confluent) | Brokers plus BookKeeper | Managed | Managed | Managed | Self-run or managed |

Kafka now covers most of what used to separate it from the others: tiered storage keeps long history in object storage, and share groups give queue semantics. KIP-1150 (diskless topics, accepted March 2026) plans topics that write directly to object storage, as WarpStream and others already do, which trades a few hundred ms of latency for lower cross-zone replication cost.

Pick by the property the design needs:

1. Do several independent consumers need the same records, or does anyone need replay? Use a log (Kafka, Kinesis, Pulsar) or Pub/Sub.
2. Is it one job for one worker, with no replay? Use a queue (SQS, RabbitMQ, or Kafka share groups if Kafka already runs).
3. Do you need routing by header or pattern, or sub-millisecond latency? Use RabbitMQ.
4. Do you have no team to run brokers? Use the managed service of your cloud (SQS, Kinesis, Pub/Sub, Event Hubs).
5. Under about 1,000 jobs per second, already on Postgres, and no fan-out? A table queue with `SKIP LOCKED` is enough.

### Kafka settings that matter

| Setting | Default | Recommended | Why |
|---|---|---|---|
| `acks` (producer) | `all` (since 3.0) | `all` | Wait for the in-sync replicas |
| `min.insync.replicas` (topic) | 1 | 2 with replication factor 3 | Makes `acks=all` mean two copies |
| `enable.idempotence` (producer) | `true` (since 3.0) | `true` | Dedupes retries, keeps per-partition order |
| `unclean.leader.election.enable` | `false` | `false` | Never elect a replica missing committed records |
| `retention.ms` / `retention.bytes` | 7 days / unlimited | Longer than worst consumer lag | Records are deleted unread otherwise |
| `cleanup.policy` | `delete` | `compact` for keyed state topics | Keeps the latest value per key |
| `isolation.level` (consumer) | `read_uncommitted` | `read_committed` with transactions | Hides aborted transactional output |
| `session.timeout.ms` / `max.poll.interval.ms` | 45 s / 5 min | Larger than worst GC pause / batch time | Avoids false evictions and rebalances |
| `group.instance.id` (consumer) | unset | Set per pod | Static membership: restarts do not rebalance |

### Schema evolution

Producers and consumers deploy separately, so every topic needs a compatibility rule, enforced by a schema registry (Confluent Schema Registry, Apicurio).

| Mode | Allowed changes | Guarantees | Deploy first |
|---|---|---|---|
| BACKWARD | Delete fields, add optional fields | New consumers read old records | Consumers |
| FORWARD | Add fields, delete optional fields | Old consumers read new records | Producers |
| FULL | Add or delete optional fields | Both directions | Either |
| NONE | Anything | Nothing | |

Use BACKWARD or FULL for topics between teams. Use the `_TRANSITIVE` variants when consumers replay old data, because they check against every earlier version, not only the last one.

### Other message features

| Need | Mechanism |
|---|---|
| Deliver later | SQS delay (max 15 min) or EventBridge Scheduler; RabbitMQ delayed-message plugin; on Kafka, retry/delay topics or a scheduler service with a time-indexed store |
| Priority | Separate queues per priority, consumers poll high first. Logs have no priority. |
| Large payloads | Claim check: store the body in object storage, send the key. Kafka's default max message size is about 1 MB; SQS allows 1 MiB (raised from 256 KB in 2025). |
| Request and reply | Reply-to queue plus correlation ID (RabbitMQ). Use only when the caller can wait; otherwise call synchronously. |
| Fan-out to millions of devices | Not a broker topic per user. Use a push or connection service fed from the topic. See the notification and realtime messaging buckets. |

## 7. Failure Modes

| Failure | Cause | Metric or alert |
|---|---|---|
| Consumer falls behind | Slow processing, too few consumers, hot partition | Lag in time per partition |
| Records deleted unread | Lag exceeds retention, or a size cap shortens retention | Retention in time vs worst consumer lag |
| Hot partition | Skewed key, `null` key bug | Per-partition byte rate vs median |
| Rebalance storm | GC pauses, slow batches, rolling deploys | Rebalance count and duration per group |
| Partition blocked | Poison record retried forever | Age of the oldest unacked record; consumer error rate |
| Silent data loss on broker failure | `acks=1`, or `min.insync.replicas=1` | Under-replicated partitions; ISR shrink events |
| Producer blocks or throws | Broker slow or unavailable, buffer full | `send()` latency, buffer-exhausted errors |
| Failover loses recent records | Async cross-region replication lag | Replication lag per partition (sets RPO) |
| DLQ fills unnoticed | No owner, no alert | DLQ depth and age |

### Lag

Lag is the distance between the latest offset and the group's committed offset.

```text
partition:  [ o0  o1  o2  ...  o998  o999 ]
                  ^ committed = 100       ^ latest = 999
lag = 899 records
```

Alert on lag in time (age of the oldest unprocessed record), not in records. One million records is 30 s on a busy topic and 4 hours on a quiet one.

| Broker family | Slow consumer causes | Pressure on producer | Data loss when |
|---|---|---|---|
| Log (Kafka, Kinesis) | Lag | None | Lag exceeds retention; records are deleted unread |
| Queue (RabbitMQ, SQS) | Queue depth | RabbitMQ blocks publishers at its memory or disk alarm; SQS has no limit on depth | Messages exceed their TTL or max retention (SQS: 14 days) |

> [!CAUTION]
> Kafka retention applies by time and by size, whichever is hit first. A traffic spike with a size cap shortens effective retention, and a consumer that was 2 hours behind starts losing records. Alert when retention measured in time falls below the worst consumer lag.

### Backpressure on the producer

When the broker or network is slower than the producer, the Kafka producer fills its local buffer (`buffer.memory`, 32 MB default) and then blocks `send()` for up to `max.block.ms` (60 s default) before throwing. The application must decide what that means: block the request thread, return 503 to the client, or drop low-value events. Choose per topic; an audit event and a click event need different answers.

### Scaling consumers and catching up

Autoscale consumers on lag in time (for example with KEDA). The maximum is the partition count for consumer groups. Size for recovery, not steady state: after a 12-hour outage the consumer must process the backlog and live traffic together. Plan for 3 to 5 times steady-state throughput.

### Retries, poison pills, and DLQs

A poison pill is a record the consumer can never process. Retrying it forever blocks its partition.

```mermaid
flowchart LR
    A[main topic<br/>orders] --> B[consumer]
    B -- success --> C[commit offset]
    B -- transient error,<br/>retry with backoff --> B
    B -- still failing after N tries --> D[DLQ topic<br/>orders.dlq]
    D --> E[owner investigates,<br/>fixes, replays]
```

Three retry designs:

| Design | How | Cost |
|---|---|---|
| In-process retry with backoff | Retry the same record a few times | Blocks the partition while retrying |
| Retry topics | Publish the failed record to `orders.retry.30s`, then `.5m`, then the DLQ | Frees the partition; order for that key is lost |
| Visibility timeout (SQS) | Unacked message reappears after the timeout; after `maxReceiveCount` deliveries it moves to the DLQ | Built in; no ordering in standard queues |

![SQS visibility timeout and redrive to a DLQ](assets/messaging-and-streams/07-sqs-visibility-timeout.svg)

Classify the failure before retrying:

- Schema mismatch: the producer shipped a new shape and deserialization fails for every new record. Fix the consumer; do not DLQ the whole stream.
- Bad data for one key: one record or one customer's records fail. DLQ them; the rest flow.
- Dependency outage: the payment API returns 500 for every record. Pause consumption and retry for hours. Sending a million good records to the DLQ is the wrong response.

Sending `o42` to the DLQ and committing `o43` means later events for that key are processed without `o42`. For per-key state machines, either park every later record for that key too or make the consumer tolerate the gap.

> [!WARNING]
> A DLQ nobody reads loses data slowly. Give each DLQ an owner, a depth alert, and a replay procedure that has been run at least once.

## 8. What This Does Not Solve

- It does not make the end-to-end operation faster. It moves work out of the request path. The user now sees stale data instead of a slow response, and the design must say how stale is acceptable.
- It does not remove the dependency on `Inventory`. If `Inventory` stays down, lag grows until retention or a business deadline is hit.
- It does not give exactly-once side effects. Idempotency does.
- It does not order events across keys, partitions, or topics. A consumer of `OrderCreated` on one topic and `PaymentRequested` on another can see them in either order. Put them on one topic with the same key, or make the consumer accept either order.
- It does not replace a database. A compacted topic is a key-value table without secondary indexes or ad hoc queries.

Fail open or closed:

| Situation | Choice |
|---|---|
| Broker rejects writes (ISR below minimum) for an audit or payment event | Fail closed: reject the user request, or write to the outbox and publish later |
| Broker rejects writes for an analytics click | Fail open: drop or buffer locally |
| Consumer cannot reach a dependency | Pause and retry; do not DLQ the stream |
| Schema registry unreachable | Producers use cached schemas; block only new schema registrations |

## 9. Numbers

Partition count is the larger of what the write rate needs and what the slowest consumer group needs:

```text
partitions = max( peak_write_MBps / per_partition_MBps,
                  peak_records_per_s / per_consumer_records_per_s )  × headroom
```

A Kafka partition sustains roughly 10 MB/s of writes (it varies with record size, compression, and replication). A consumer thread's rate depends on its work, from tens of records per second (calls an external API) to tens of thousands (in-memory transform).

```text
Workload:     1 M orders/day ≈ 12/s average, 100/s peak; 2 KB each

Write rate:   100/s × 2 KB = 200 KB/s peak  → far below 10 MB/s; writes need 1 partition

Consumers:    FraudCheck calls an API, 50 ms per record → 20 records/s per consumer
              peak 100/s ÷ 20 = 5 consumers
              × 3 for catching up after an outage = 15 consumers
Partitions:   16  (consumer rate sets the count, not write rate)

Storage:      average rate for storage, peak rate for throughput
              12/s × 2 KB × 604,800 s (7 days) ≈ 14.5 GB
              × replication factor 3            ≈ 44 GB

Recovery:     12 h outage → 12/s × 43,200 s ≈ 520 K records backlog
              15 consumers × 20/s = 300/s, minus 12/s live = 288/s net
              520 K ÷ 288/s ≈ 30 min to catch up

Durability:   RF 3, min.insync.replicas = 2, acks = all
```

| Number | Value |
|---|---|
| Kafka partition write rate | ~10 MB/s |
| Kafka end-to-end p99 | 5 to 50 ms |
| SQS latency | tens of ms |
| Kafka default retention | 7 days |
| Kafka `session.timeout.ms` / `max.poll.interval.ms` | 45 s / 5 min |
| Kafka max message size (default) | ~1 MB |
| SQS visibility timeout / retention | 30 s default / 4 days default, 14 max |
| SQS max message size | 1 MiB |
| Kinesis retention | 24 h default, up to 365 days |

## 10. Interview Use

Introduce a broker when you hear:

- several systems react to the same event (topic or log),
- bursts the downstream cannot absorb (queue or log as buffer),
- the caller must not depend on the callee's availability,
- replay, backfill, or rebuilding a read model,
- keeping a second store in sync with the database (outbox or CDC).

Do not add a broker to a request-response API with one consumer and no async work.

State the messaging part of a design in five sentences:

1. Why: "A broker between `Checkout` and `Inventory` so an `Inventory` outage does not fail checkout."
2. Shape: "`OrderCreated` has three consumers, so it is a topic on a log."
3. System: "Kafka, because we need multi-consumer reads and a 30-day replay for backfills."
4. Key and count: "Keyed by `order_id` for per-order order; 16 partitions, set by the fraud consumer's rate."
5. Guarantee: "At-least-once delivery, consumers dedupe on `event_id`, outbox on the producer side, DLQ with an owner and an alert."

| Prompt | Messaging shape |
|---|---|
| Notification system | Topic per event type; one consumer group per channel (email, push, SMS); idempotency key per notification |
| News feed | Post events fan out to per-user timelines on write, except for accounts with many followers |
| Payments | Outbox in the payments database; consumers idempotent on `payment_id`; ledger as the source of truth |
| Real-time analytics | CDC or events into Kafka, stream processor with event-time windows, results to an OLAP store |
| Order workflow | Saga over events with compensations, or a workflow engine |

Mistakes that cost points:

- Claiming exactly-once without naming its boundary.
- Naming a product before the property that requires it.
- Drawing an arrow between services without saying whether it is a synchronous call or an event.

## 11. Quick Reference

```text
at-most-once   commit, then process        crash loses the record
at-least-once  process, then commit        crash repeats the record   (default)
exactly-once   one transaction             only inside one system
rule: at-least-once + idempotent consumer + outbox
```

```text
order:  per partition (broker guarantees)
        per key       (you choose the key)
        global        (one partition; does not scale)
cost of per-partition order: head-of-line blocking
```

Terms:

- Offset: a record's integer position in one partition.
- Consumer group: consumers sharing a topic, one owner per partition.
- Share group: consumers sharing records of the same partitions, with per-record acks.
- ISR: the replicas that have caught up with the leader.
- Outbox: a table written in the business transaction and published by a relay.
- CDC: turning a database's replication log into a stream of row changes.
- DLQ: where records that keep failing are parked for an owner to fix and replay.

## 12. Related Notes

- [Stream Processing](02-stream-processing.md): windows, watermarks, and state built on these logs.
- [Data Modeling and Key Design](../03-data-modeling/01-data-modeling-and-key-design.md): choosing keys, which carries over to partition keys.
- [LSM Trees](../04-storage/03-lsm-trees.md): the same append-only storage idea inside a database.
- [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md): hash partitioning and hot keys in general.
- [Distributed Transactions](../06-consistency/03-distributed-transactions.md): sagas and why 2PC is avoided.
