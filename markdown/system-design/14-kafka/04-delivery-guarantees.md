# Kafka Delivery Guarantees

## 1. Where Kafka loses or repeats a record

A record on `order-events` passes through several hand-offs before its effect is complete: from the producer to the partition leader, from the leader to its followers, from a consumer's processing to its committed offset, and from the consumer to whatever it changes outside Kafka, such as a card capture or a push notification. [Messaging and Streams](../08-async/01-messaging-and-streams.md) lists the ways any broker loses or repeats a message. On Kafka and the food-delivery platform, those cases and the mechanisms that remove them are:

| Hand-off | What goes wrong | Effect | What Kafka offers | Where |
|---|---|---|---|---|
| Producer to leader | The response is lost and the producer resends the batch | Duplicate | The idempotent producer drops the resend | Section 2 |
| Producer to leader | The producer process restarts, or the application calls send again after the producer gave up | Duplicate | Nothing: the resend looks new to the broker, so consumers deduplicate by `event_id` | Section 2 |
| Leader to followers | The leader fails before followers copy a record it acknowledged with `acks=1` | Loss | `acks=all` with `min.insync.replicas=2` | [K2](02-replication-and-failover.md) |
| Consumer to offset | The offset is committed before processing finishes, then the consumer crashes | Loss | Commit after processing | [K3](03-consumer-groups-and-offsets.md) |
| Consumer to offset | The consumer crashes after processing and before the commit | Duplicate | Transactions, when the output is a Kafka topic | Section 3 |
| Consumer to offset | A rebalance moves the partition while the old owner is still running | Duplicate, or a stale write after a newer one | Fencing by group metadata (KIP-447) | Section 3 |
| Consumer to offset | A transaction aborts and the application keeps its fetch position | Loss | The application seeks back to the committed offset | Section 3 |
| Consumer to an outside system | `payments` crashes after the card capture and before the commit | Second charge | Nothing inside Kafka; an idempotency key at the processor | Section 4 |
| Consumer to a retry topic | A failing record moves aside while later records for the same order proceed | Reordering | The per-field merge and `event_id` dedup ([M1](../08-async/01-messaging-and-streams.md)) | Section 5 |
| Share-group lock | The lock expires while the consumer is still working on the record | Duplicate | Renew the lock; make the side effect idempotent | Section 6 |
| Retention | Records are deleted before a lagging group reads them | Loss | Retention longer than the worst lag | [M2](../08-async/04-messaging-in-production.md) |

Kafka removes a duplicate only where both ends of the hand-off are inside one Kafka cluster: a producer's resend into a partition, and a step that reads from Kafka and writes back to Kafka. Every other row stays at-least-once or needs code in the application, so the consumers on the platform still deduplicate by `event_id`. Kafka's documentation uses "exactly-once" for those two cases, and section 4 shows where the guarantee ends.

## 2. The idempotent producer

### Producer IDs and sequence numbers

`dispatch` writes `CourierAssigned` for `o-58231` to `order-events` partition 47, whose leader is broker 3 ([Kafka Replication and Failover](02-replication-and-failover.md)). The producer groups records for one partition into a **record batch**, and the batch header carries the fields the leader uses to recognize a resend:

```text
producerId     83017   assigned to the producer process when it starts (the InitProducerId request)
producerEpoch  0       raised when a newer copy of the same producer must be told apart from an older one
baseSequence   412     sequence number of the batch's first record; each partition counts from 0
recordsCount   3       so the batch holds sequence numbers 412, 413, and 414
```

For each producer ID, the leader of each partition keeps a **producer state entry**: the current epoch and, for the last five batches it appended, their sequence ranges and offsets. The leader appends a batch only if the batch's first sequence number is one more than the last sequence number in the entry.

![dispatch sends batch seq 412 to 414 to the leader of partition 47 and the response is lost; with idempotence off the resend is appended again at 3,867,426 to 3,867,428; with the idempotent producer the leader finds 412 to 414 in the producer state entry and replies with 3,867,422](assets/delivery-guarantees/01-idempotent-retry.svg)

The first send of batch 412 to 414 lands at offsets 3,867,422 to 3,867,424, and the response is lost. The producer cannot tell whether the leader appended the batch, so it sends the same batch again. With idempotence off, the leader appends the three records a second time at 3,867,426 to 3,867,428, and `notifications` sends the "courier assigned" push for `o-58231` twice. With idempotence on, the leader finds 412 to 414 in the entry for producer 83017, appends nothing, and answers with offset 3,867,422, the position of the first copy.

The same check keeps records in order within a partition. The producer can have up to five requests in flight on one connection. If batch 412 to 414 fails and the next batch, 415 to 417, reaches the leader first, the last sequence number in the entry is still 411, so the leader rejects 415 with `OUT_OF_ORDER_SEQUENCE_NUMBER`, and the producer resends both batches in sequence order. The limit of five requests in flight matches the five batches the leader remembers for each producer and partition. `kafka-transactions.sh describe-producers --topic order-events --partition 47` lists the producer IDs, epochs, and last sequence numbers that the leader holds.

### When the producer is idempotent

The Java producer turns idempotence on by default (since Kafka 3.0) when no other setting conflicts with it. Idempotence needs `acks=all`, `retries` above 0, and at most five requests in flight. A conflicting setting turns idempotence off without an error, unless `enable.idempotence=true` is set explicitly, in which case the producer refuses to start. `courier-locations` uses `acks=1`, so its producers have no deduplication, and consumers order pings by `ping_seq` instead ([Kafka Replication and Failover](02-replication-and-failover.md)).

### Duplicates the producer cannot detect

A producer state entry belongs to one producer ID, and a producer ID belongs to one run of a producer process. The leader recognizes only a resend of a batch it has already seen from that ID:

- A restarted producer gets a new producer ID. If `checkout`'s outbox relay crashes after it sends a row and before it marks the row as sent, the new process sends the row again under a new ID, and partition 47 holds the event twice.
- The producer stops retrying a batch after `delivery.timeout.ms` (2 minutes by default) and reports the send as failed. If the application then calls send again, the records get new sequence numbers, and the leader treats them as new records.
- The leader forgets a producer ID that has not written to the partition for `producer.id.expiration.ms` (1 day by default), so it cannot match a very late resend either.

The relay's resend carries the same `event_id`, because it comes from the same outbox row, so a consumer that deduplicates by `event_id` drops it ([Messaging and Streams](../08-async/01-messaging-and-streams.md)).

## 3. Transactions in status-builder

### 3.1 A stale write after a rebalance

`status-builder` reads every event on `order-events` and writes the latest status of each order to `order-status`, keyed by `order_id`. `order-status` has 12 partitions. The positive murmur2 hash of `o-58231` modulo 48 is 47, and because 12 divides 48, the same hash modulo 12 is 47 modulo 12, which is 11, so the order's status goes to partition 11. `order-status` is compacted, so for each key the log eventually keeps only the last record ([Kafka Topics, Partitions, and the Log](01-topics-partitions-and-the-log.md)), and `order-tracking` rebuilds its view from the topic when it starts. `status-builder` runs four instances, `status-builder-0` to `status-builder-3`, each owning 12 of the 48 `order-events` partitions, and `status-builder-0` owns partition 47.

Without transactions, `status-builder` is an at-least-once consumer. When a partition changes owner while the previous owner is still running, the previous owner can write an old status after the new owner's newer one:

```text
group status-builder, order-events p47, committed offset 3,885,050

19:51:10  status-builder-0 (member epoch 17) reads CourierArriving for o-58231 at 3,885,098,
          queues status stage 5 for order-status p11, and its host pauses for 50 s
          before the request leaves
19:51:40  dispatch appends PickedUp for o-58231 at 3,885,848
19:51:55  no heartbeat for the session timeout (45 s): the group coordinator gives p47
          to status-builder-1 (member epoch 18)
19:51:56  status-builder-1 resumes at 3,885,050, rereads 3,885,098 and 3,885,848,
          and writes stage 5, then stage 6, to p11
19:52:00  status-builder-0 resumes; its queued stage 5 record is appended to p11 after stage 6,
          and compaction will keep it as the latest status of o-58231
```

`order-status` has a single writer, `status-builder`, so `order-tracking` can compare the stage values on it, unlike stages on `order-events`, where four producers race. A running `order-tracking` therefore ignores the late record because its stage is lower than the one it already applied, but a restarted `order-tracking` reads only what compaction kept. Kafka calls an instance that keeps writing after its partitions moved a **zombie**. A transaction stops the zombie's write from becoming visible, and it makes a batch of output records and the input offsets one atomic unit.

### 3.2 One transaction, step by step

A transactional producer has a **`transactional.id`**, a name that stays the same across restarts of one instance: `status-builder-0` for instance 0. Its **transaction coordinator** is the broker that leads one partition of the internal `__transaction_state` topic (50 partitions by default), chosen from the hash of the ID. The **group coordinator**, which stores the group's committed offsets, is chosen the same way from the group name among the partitions of `__consumer_offsets`:

```text
transactional.id  status-builder-0  ->  leader of __transaction_state partition 3    (abs(hashCode) mod 50)
group             status-builder    ->  leader of __consumer_offsets partition 12    (abs(hashCode) mod 50)
```

When `status-builder-0` starts, it sends `InitProducerId` with its `transactional.id`. The coordinator returns producer ID 91442 with a new epoch, and aborts any transaction a previous run of `status-builder-0` left open. After that, each transaction covers one batch of input from partition 47. This one becomes T4 in figure 2:

```text
1. poll      order-events p47, offsets 3,867,410 to 3,867,441; the fetch position is now 3,867,442
2. produce   status records with PID 91442, epoch 5121, to order-status p11 (o-58231 at 52,310,417,
             o-58297 at 52,310,420) and other partitions; the first write to each partition
             adds that partition to the transaction
3. offsets   TxnOffsetCommit to the group coordinator: p47 -> 3,867,442, sent with the group
             metadata (member ID, member epoch 17); stored as pending until the transaction ends
4. commit    EndTxn: the coordinator writes PrepareCommit to __transaction_state p3, which fixes
             the outcome; then it writes a COMMIT marker to every partition in the transaction
             (order-status p11 and the others, and __consumer_offsets p12); then CompleteCommit
```

A **marker** is a control record in a batch of its own. It takes an offset in the partition, and consumers never return it to the application. If the coordinator fails after PrepareCommit, the next coordinator for partition 3 reads the decision from `__transaction_state` and finishes writing the markers. With `transaction.version=2` and a 4.0+ producer, the coordinator also raises the producer epoch when the transaction ends, so T4's markers carry epoch 5122, and the next transaction writes with 5122 (section 3.7).

### 3.3 Fencing an old instance

A restart of the same instance is fenced by epoch. When `status-builder-0`'s pod restarts, the new process sends `InitProducerId` with the same `transactional.id`. The coordinator raises the epoch, aborts the transaction the old process left open, and from then on the coordinator and every partition leader reject requests from producer 91442 at the older epoch. Each instance keeps a stable `transactional.id` so that a restart ends its predecessor's open transaction at once, instead of after `transaction.timeout.ms` (60 seconds by default) while `read_committed` readers wait.

The rebalance in section 3.1 needs a second fence, because `status-builder-1` has a different `transactional.id` and cannot raise `status-builder-0`'s epoch. Since KIP-447 (brokers 2.5 and later), the producer sends the consumer's group metadata with the offsets, and the group coordinator compares the member epoch (the generation, under the classic rebalance protocol) with the group's current one. Replaying section 3.1 with transactions:

- At 19:52:00, `status-builder-0`'s stage 5 record is appended to p11 inside its open transaction.
- It then sends offsets for p47 with member epoch 17. The group is at member epoch 18, so the coordinator rejects the commit, and the producer has to abort.
- The abort marker hides the stage 5 record from `read_committed` readers, and the log cleaner ignores aborted records when it picks the latest value of a key.

If `status-builder-0` had sent its offsets before the rebalance, `status-builder-1` would find them pending when it fetches the committed offset for p47. The fetch returns the retriable error `UNSTABLE_OFFSET_COMMIT` until that transaction commits or aborts, so the new owner starts from an offset that matches whichever output became visible. Kafka 4.0 removed the older `sendOffsetsToTransaction` form that took only a group name, so a 4.x producer always sends the group metadata.

While the zombie's transaction stays open, its records hold back `read_committed` readers of every partition it wrote, here for the 50 seconds of the pause, and at most for `transaction.timeout.ms`.

### 3.4 Markers and the last stable offset

![order-status partition 11 with records from transactions T1 to T4 and three markers; the LSO is 52,310,417 and the high watermark 52,310,421; read_committed receives 410, 412, and 415, while read_uncommitted receives every data record up to the high watermark](assets/delivery-guarantees/02-markers-and-lso.svg)

A transaction's records sit in the partition among other producers' records, and nothing in them says how the transaction ended until its marker arrives. The leader tracks the **last stable offset** (LSO): the first offset of the oldest transaction still open on the partition, or the high watermark if none is open. In the figure, T4 opened at 52,310,417, so the LSO is 52,310,417.

A consumer with `isolation.level=read_committed` reads only below the LSO and drops records of aborted transactions. The fetch response lists the aborted transactions by producer ID and first offset, and that list is what lets the consumer drop T2's records at 411 and 414. A consumer with the default `read_uncommitted` reads up to the high watermark and receives every data record, aborted and open ones included. Neither receives markers, so the offsets the application sees skip 413, 416, and 419. `order-tracking` must set `read_committed`; with the default, it would apply the zombie's aborted stage 5 record from section 3.1.

A `read_committed` reader sees a record only after its transaction commits. `status-builder` commits every 100 ms (an assumption that matches the Kafka Streams default under exactly-once), so `order-tracking` trails it by about that much. An open transaction also holds back committed records of other producers that come after it: T3 committed at 419, but its record at 418 waits behind T4.

A transaction whose producer dies holds the LSO until the coordinator aborts it at `transaction.timeout.ms`. A **hanging transaction** is worse: a transactional write lands on a partition after the coordinator has already finished the transaction it belonged to, so no marker will ever follow it. The LSO stops at that write, `read_committed` readers stop with it, and the cleaner cannot compact past it. The first part of KIP-890 (Kafka 3.6 for data partitions, 3.7 for `__consumer_offsets`) makes the leader check with the coordinator that a partition is in an ongoing transaction before it accepts a transactional write. `kafka-transactions.sh find-hanging` finds the remaining cases, and `kafka-transactions.sh abort` ends one.

### 3.5 After an abort

An abort discards the transaction's output and its pending offsets, and it leaves the consumer where it was. The consumer's fetch position stays at 3,867,442. If `status-builder-0` begins the next transaction and polls, it continues from 3,867,442, and the events from 3,867,410 to 3,867,441 never produce committed output. After an abort, the application must seek each assigned partition back to its committed offset and discard any state it built during the aborted transaction. The 4.4 documentation states this. Jepsen's 2024 analysis lost records until it added the rewind, and the Kafka team considers the behavior intended (KAFKA-17582, still open).

### 3.6 Kafka Streams in analytics

`analytics` is a Kafka Streams application, and `processing.guarantee=exactly_once_v2` gives it the protocol from sections 3.2 to 3.5 without writing it by hand. Streams runs one transactional producer per stream thread, sends offsets with the group metadata, sets its consumers to `read_committed`, and writes its state-store changelogs and the repartition topic `analytics-orders-by-restaurant-repartition` in the same transactions as its output. Under exactly-once it commits every 100 ms by default (30 seconds under at-least-once). After an abort it rewinds to the committed offsets and restores its state stores, which is the step section 3.5 asks a plain application to write. `exactly_once_v2` needs brokers 2.5 or newer.

### 3.7 What Jepsen found, and what Kafka 4.0 changed

Before Kafka 4.0, a producer kept the same epoch across all its transactions, and its requests carried no transaction number. A delayed request from one transaction could therefore act on the next transaction of the same producer. Jepsen's analysis of Bufstream 0.1.0 (November 2024) also ran its tests against Kafka, with the Java client 3.8.0. Under process pauses it observed aborted reads, lost writes, and torn transactions in Kafka itself, and it concluded that "the Kafka transaction protocol is fundamentally broken and must be revised." The ticket it filed, KAFKA-17754, includes this sequence from a Kafka committer:

| Step | One epoch for all transactions | `transaction.version=2` with a 4.0+ producer |
|---|---|---|
| 1 | `EndTxn(commit, epoch 42)` times out and stays in flight | The same |
| 2 | A retried `EndTxn(commit, 42)` commits transaction 1 | The retry commits transaction 1, and the epoch becomes 43 |
| 3 | Transaction 2 starts at epoch 42 and writes records | Transaction 2 starts at epoch 43 and writes records |
| 4 | The delayed `EndTxn(commit, 42)` arrives and commits transaction 2's records written so far | The delayed request carries epoch 42, older than 43, and is rejected |
| 5 | The client aborts transaction 2, but part of it is already visible | The client aborts transaction 2, and none of it is visible |

The second part of KIP-890 (Kafka 4.0) raises the producer epoch on every commit or abort, so a producer ID and an epoch identify exactly one transaction, and any request left over from an earlier transaction carries an older epoch. It also adds a partition to the transaction on the partition's first write, which removes a round trip. The `transaction.version` feature controls it: level 2 is enabled when a cluster's upgrade to 4.0 is finalized, and only producers from client 4.0 on use it. An older producer on a 4.x cluster still runs the old protocol, protected only by the verification from part 1. When the epoch reaches 32,767, the coordinator gives the producer a new producer ID with epoch 0.

As of November 2026, these points remain unresolved:

- KAFKA-17754 was marked resolved on 12 August 2026 with the comment that KIP-890 and its follow-ups should resolve it. It lists no fix version, the reporter has not confirmed the fix, and Jepsen has published no Kafka re-test.
- KAFKA-20547 reported duplicates from a Kafka Streams `exactly_once_v2` application on 3.9.1, traced to a delayed transactional offset commit landing in the next transaction. It was closed in September 2026 as a duplicate of KAFKA-17754, so pre-4.0 clients remain exposed.
- Consumers do not rewind after an abort (section 3.5).
- Jepsen observed write cycles resembling G0 at `read_committed`, and Kafka's documentation does not say whether they are allowed. No ticket tracks this.

> [!IMPORTANT]
> On a 4.x cluster, check that `kafka-features.sh describe` shows `transaction.version` at level 2 and that every transactional producer, Kafka Streams included, runs client 4.0 or later. Otherwise the pre-4.0 protocol and its anomalies still apply.

## 4. Where exactly-once stops: payments

`payments` captures the card when it reads `Delivered`. A capture is an HTTP call to the card processor, so it happens outside Kafka:

```text
group payments, order-events p47, committed offset 3,906,100

20:05:11.20  poll returns Delivered for o-58231 at 3,906,123
20:05:11.26  capture call to the card processor (50 ms): the card is charged
20:05:11.27  the pod is killed during a deploy; 3,906,124 is never committed
20:05:41     the new owner of p47 starts at 3,906,100 and reads 3,906,123 again
20:05:41.05  second capture call: a second charge, unless the processor recognizes it
```

A Kafka transaction covers records and offsets in one Kafka cluster, so it cannot make the capture and the offset commit one unit. Storing the offset in the `payments` database ([Kafka Consumer Groups and Offsets](03-consumer-groups-and-offsets.md)) makes the offset atomic with a database row, and the processor is still outside that transaction. Kafka 4.4 also lists a `transaction.two.phase.commit.enable` setting (KIP-939), which lets a Kafka transaction take part in a two-phase commit run by an external coordinator such as a database. A card processor's API does not take part in two-phase commit, so it does not help here.

The capture becomes safe to repeat when it carries a durable identity derived from the business fact. An order has one capture, so `capture:o-58231` works. `payments` records the operation before the call and sends that identity as the processor's idempotency key, and the second call returns the first result. The claim, call, and record steps, timeouts with an unknown outcome, and the processor's replay window are in [Idempotency Across External Effects](../06-consistency/06-idempotency-for-external-effects.md). During the 20-minute card-processor outage, captures wait in the log and drain afterwards ([Messaging in Production](../08-async/04-messaging-in-production.md)); each retried capture reuses its key, so the drain cannot charge a card twice.

## 5. Failed records on Kafka: the retry chain

A consumer group commits one offset per partition, and that offset covers everything before it, so `notifications` cannot acknowledge 3,885,099 while 3,885,098 is unfinished. A record that keeps failing leaves two choices: retry it in place, which stops every later record on the partition, or move it to another topic and commit past it. `notifications` moves it, through a chain of topics that belongs to its group alone:

```text
order-events.notifications.retry-1m    each record waits 1 minute before the next attempt
order-events.notifications.retry-10m   each record waits 10 minutes
order-events.notifications.dlq         permanent failures, and records that ran out of attempts; nothing reads it automatically
```

Writing the record back to `order-events` would deliver it again to every group, `payments` included. A chain per group, as in Uber's design, retries only the group that failed. In this example each retry topic has 6 partitions and keeps `order_id` as the key, so `o-58231` lands on partition 5 of each (47 modulo 6).

![CourierArriving for o-58231 gets a push-provider 503 at 19:51:10, moves to retry-1m partition 5 offset 20,413 and then retry-10m offset 3,077, and is dropped at 20:02:10 because its TTL has passed; the poison RestaurantAccepted from a v5.2 tablet goes straight to the dlq at offset 912; below, the retry-1m consumer pauses partition 5 until the head record is due](assets/delivery-guarantees/03-retry-chain.svg)

The figure follows two failures. At 19:51:10 the push provider answers `503` for `CourierArriving` of `o-58231` at offset 3,885,098, a transient failure. `notifications` writes the record's key, value, and headers to `retry-1m`, adds its own headers (attempt number, original topic, partition, and offset, and the error), and commits past 3,885,098. At 19:52:10 the provider answers `503` again, and the record moves to `retry-10m`. When it is due at 20:02:10, `CourierArriving`'s 2-minute TTL, counted from `occurred_at`, has passed, so `notifications` drops the push and commits.

Kafka has no per-record delivery delay, so the retry consumer builds one by pausing. Every record in `retry-1m` waits the same minute, and records are appended in the order they failed, so the record at the head of a partition is always the next one due. At 19:51:40 the consumer reads 20,413, sees that it is due at 19:52:10, pauses partition 5, seeks back to 20,413, and resumes at 19:52:10. One topic per delay keeps this rule true; a topic that mixed delays would need a record behind the head to go first.

The poison record takes a shorter path. Tablet app v5.2, released at 18:30 just before the dinner peak, sends `prep_minutes` as the string `"15"`; restaurant `r-7781`'s tablet runs it, and `restaurant` relays the event unchanged. At 19:32:02 `notifications` fails to deserialize `RestaurantAccepted` for `o-58231` at offset 3,856,398. A deserialization error fails the same way on every attempt, so `notifications` writes the raw key, value, and headers straight to `order-events.notifications.dlq` (partition 5, offset 912) and commits past 3,856,398. It forwards raw bytes because deserializing is the step that failed, so it has no object to serialize again. [Messaging in Production](../08-async/04-messaging-in-production.md) classifies failures as transient or permanent and covers alerting and redrive.

Moving a record aside lets later events for the same order be pushed first. `notifications` drops a retried push only if its TTL from `occurred_at` has passed or a later `assignment_seq` from the same producer has superseded it, so a re-sent `CourierAssigned:3` that arrives after `CourierArriving` is still sent ([Messaging in Production](../08-async/04-messaging-in-production.md), section 4.5).

## 6. Share groups: receipt-senders

### Why receipts need a different consumer

`receipt-email-jobs` holds one job per delivered order, 150 per second at peak, on 6 partitions with no key. Assume a send to the email provider takes about 200 ms; then 150 jobs/s × 0.2 s keeps 30 sends in flight. A consumer group gives each partition to one consumer, so at most 6 consumers read the topic, and at one send at a time they manage 6 × 5 = 30 sends/s, a fifth of the peak. Receipts need no order, and one slow send should not delay the others. A **share group** (KIP-932: preview in Kafka 4.1, production-ready in 4.2) lets any number of consumers read the same partitions and acknowledges each record on its own. The share group `receipt-senders` runs 30 consumers over the 6 partitions.

### Record states and locks

![Record states in receipt-senders and receipt-email-jobs partition 2 with SPSO 88,412 and SPEO 88,418](assets/delivery-guarantees/04-share-group-states.svg)

For each share group, the leader of each partition tracks the **in-flight records**: the offsets from the **share-partition start offset** (SPSO) to the **share-partition end offset** (SPEO), each with a state and a **delivery count**. A fetch moves Available records to Acquired, adds 1 to each one's delivery count, and locks them to the fetching consumer for `share.record.lock.duration.ms` (30 seconds by default). The consumer then answers per record:

| Answer | Effect |
|---|---|
| Accept | Acknowledged |
| Release | Available again for another delivery |
| Reject | Archived; never delivered again |
| Renew (Kafka 4.2, KIP-1222) | Restarts the lock within the same delivery attempt; there is no limit on renewals |
| No answer before the lock expires | Same as release |

A release, or an expired lock, on the fifth delivery (`share.delivery.count.limit`, 5 by default) archives the record instead. The SPSO moves forward past records at the front that are acknowledged or archived, so in the figure it stays at 88,412 while rs-07 holds that record. A share coordinator stores the states and delivery counts in the internal topic `__share_group_state`, so they survive a broker failover.

The in-flight window is bounded: the leader stops handing out new records once the window spans 2,000 offsets (`group.share.partition.max.record.locks`), while records already inside it can still be redelivered. One record stuck at the SPSO therefore stalls its partition. At 150 jobs/s over 6 partitions, the window grows by 25 offsets per second and reaches 2,000 in 80 seconds, while a record whose lock expires five times holds the SPSO for 5 × 30 = 150 seconds. A consumer that keeps renewing its lock holds the SPSO for as long as it renews, which KIP-1222 warns can block the partition.

> [!WARNING]
> A share group delivers at least once. If rs-03's lock on a job expires while its send is still running, another consumer sends the same receipt, and rs-03's later acknowledgement fails with `InvalidRecordStateException`. Keep the lock longer than the slowest send, renew it for slow sends, and pass an idempotency key to the email provider if a duplicate receipt matters ([Idempotency Across External Effects](../06-consistency/06-idempotency-for-external-effects.md)).

A share group gives no order, even within a partition, because a redelivered record goes to whichever consumer fetches next. It reads transactional records as `read_uncommitted` unless the group sets `share.isolation.level=read_committed`.

### The share-group DLQ (Kafka 4.4)

Kafka 4.4 adds a dead-letter topic for share groups (KIP-1191), enabled once the cluster's `share.version` feature is at level 2. A rejected record, or one archived at the delivery limit, is written to the topic named by the group setting `errors.deadletterqueue.topic.name`. The name must start with the cluster's prefix (`dlq.` by default), so `receipt-senders` uses `dlq.receipt-senders`. Unless the cluster auto-creates DLQ topics (off by default), you create the topic and set `errors.deadletterqueue.group.enable=true` on it.

By default the DLQ record holds only headers: `__dlq.errors.topic`, `__dlq.errors.partition`, `__dlq.errors.offset`, `__dlq.errors.group`, `__dlq.errors.delivery.count`, and `__dlq.errors.message`. It has no key and no value. To resend a job, a redrive tool reads the original record from `receipt-email-jobs` at that offset, and `receipt-email-jobs` keeps records for 1 day, so a DLQ entry older than a day points at a deleted record. Set `errors.deadletterqueue.copy.record.enable=true` on the group to copy the key, value, and headers as well. The broker does not write the DLQ record atomically with the state change, so in rare cases a record appears in the DLQ twice. If the write fails with an error the broker does not retry, it archives the record anyway and logs the error, and that record has no DLQ entry.

### Choosing a share group, a consumer group, or SQS

| | Consumer group | Share group | SQS standard queue ([M1](../08-async/01-messaging-and-streams.md)'s `receipt-emails`) |
|---|---|---|---|
| Unit handed out | Partition | Record | Message |
| Useful consumers | At most one per partition (6) | Not bounded by partitions | Not bounded |
| Order | Per partition | None | None |
| Acknowledgement | Committed offset, covering everything before it | Per record: accept, release, reject, renew | Delete per message |
| Redelivery | From the committed offset after a crash or rebalance | When the lock expires (30 s default) | When the visibility timeout expires (60 s here) |
| Delivery limit and DLQ | Built by the application (section 5) | Count limit 5; DLQ topic from 4.4 | `maxReceiveCount=5` to `receipt-emails-dlq` |
| Per-message delay | None | None | Up to 15 minutes |
| Other readers of the same records | Every group reads every record | Every group reads every record | One queue per reader (SNS for fan-out) |

A share group fits when the jobs already live in Kafka or other groups also read them, each job is independent, and no job needs a delay. Keep a consumer group wherever per-key order matters, as for `notifications` and `payments`. SQS fits a path that does not otherwise touch Kafka, or one that needs per-message delays.

## 7. Incidents

### payments captured the card for o-58231 twice

The processor shows two captures for `o-58231` 30 seconds apart. Both came from `payments`, and a deploy was running at the time.

<details><summary>Cause and fix</summary>A pod was killed after the capture call and before the offset commit, so the new owner of partition 47 read Delivered again and called the processor again. No Kafka setting covers a call to an outside system. Record a capture operation per order and send it as the processor's idempotency key (section 4). Refund the second capture as its own operation.</details>

### order-tracking stops showing new statuses

Customers' order pages stop updating. The high watermark of `order-status` partition 11 keeps rising, `status-builder` reports no errors, and `order-tracking`'s lag on partition 11 grows.

<details><summary>Cause and fix</summary>The LSO of partition 11 is stuck behind an open or hanging transaction, and order-tracking reads read_committed, so it waits at the LSO. If an instance died, the coordinator aborts its transaction after transaction.timeout.ms. If the LSO stays stuck longer, run kafka-transactions.sh find-hanging --topic order-status --partition 11 and end the transaction it reports with kafka-transactions.sh abort. Check that every producer runs client 4.0 or later and that transaction.version is 2 (sections 3.4 and 3.7).</details>

### Some orders never get a status after an error burst

After a minute of `TRANSACTION_ABORTABLE` errors in `status-builder`, a few hundred orders on several partitions have no entry in `order-status`, and no errors were logged for them.

<details><summary>Cause and fix</summary>Each aborted transaction discarded its output, and the application kept polling from its fetch position, so the input records of those transactions were skipped. After every abort, seek each assigned partition to its committed offset and drop state built during the transaction (section 3.5). Replay the affected range to repair the topic.</details>

### A restarted order-tracking shows orders moving backwards

After a restart, `order-tracking` shows "courier arriving" for orders that the running instances showed as "picked up".

<details><summary>Cause and fix</summary>order-tracking reads order-status with the default isolation.level, read_uncommitted, so it applied a record from an aborted zombie transaction (section 3.1). Set isolation.level=read_committed. If status-builder does not use transactions, a zombie's write is committed, and compaction keeps it; add transactions with group-metadata fencing (section 3.3).</details>

### Duplicate receipt emails during the dinner peak

Some customers get two receipts. The `receipt-senders` logs show `InvalidRecordStateException` on acknowledgements, and the email provider's latency rose above 30 seconds at the same time.

<details><summary>Cause and fix</summary>Sends ran longer than the 30-second acquisition lock, so the records became available again and a second consumer sent them. Renew the lock during slow sends, raise share.record.lock.duration.ms within the broker's maximum, and send an idempotency key to the provider (section 6).</details>

### The DLQ entry cannot be redriven

An engineer tries to resend receipt jobs from `dlq.receipt-senders`. The DLQ records have headers but no value, and reading `receipt-email-jobs` at the recorded offsets returns nothing for entries older than a day.

<details><summary>Cause and fix</summary>By default the share-group DLQ stores only the source topic, partition, offset, group, delivery count, and error, and the source records expired under the 1-day retention. Set errors.deadletterqueue.copy.record.enable=true on the group, or redrive within the source topic's retention (section 6).</details>

## 8. Interview use

- Answer "is exactly-once real?" with its scope: Kafka gives exactly-once for a producer's retries into a partition (the idempotent producer, within one producer session) and for read-process-write between Kafka topics (transactions with `read_committed` readers). Any effect outside the cluster is at-least-once delivery made safe by an idempotent effect.
- Explain the idempotent producer with its state: producer ID, epoch, per-partition sequence numbers, and the leader's memory of five batches. Then say what it misses: a restarted producer and an application-level resend.
- For "why did payments charge twice?", walk the timeline: capture, crash before the commit, redelivery from the committed offset. The fix is a durable operation identity sent as the processor's idempotency key.
- Name both fences for a consume-transform-produce app: the epoch for a restart with the same `transactional.id`, and the group's member epoch (KIP-447) for a rebalance.
- Mention the costs of transactions: `read_committed` readers wait for the commit interval and stop behind an open or hanging transaction, and an abort does not rewind the consumer.
- Know the versions: KIP-890 part 2 needs Kafka 4.0 with `transaction.version=2` and 4.0 producers; Jepsen's 2024 findings were reported against the older protocol, and no re-test has been published.
- For "can Kafka be a job queue?": since 4.2, share groups give per-record acknowledgement, locks, delivery counts, and, from 4.4, a DLQ topic. There is no order, no per-message delay, and the in-flight window per partition is bounded.

## 9. Recall drill

Write each answer, then open it.

<details><summary>1. The producer's response for batch seq 412 to 414 is lost and it resends. What does an idempotent leader do?</summary>It finds 412 to 414 among the last five batches for that producer ID on the partition, appends nothing, and replies with the offset of the first copy.</details>

<details><summary>2. Why is max.in.flight.requests.per.connection capped at 5 for idempotence?</summary>The leader keeps the sequence ranges of only the last five batches per producer and partition, so it could not recognize a resend of an older batch.</details>

<details><summary>3. checkout's outbox relay restarts and resends a row. Does the idempotent producer drop the duplicate?</summary>No. The new process has a new producer ID. Consumers drop it by event_id, which the resend shares with the original.</details>

<details><summary>4. Which broker coordinates transactions for status-builder-0?</summary>The leader of __transaction_state partition 3, which is abs(hashCode("status-builder-0")) mod 50.</details>

<details><summary>5. At which step is a transaction's commit decided?</summary>When the coordinator writes PrepareCommit to __transaction_state. The markers and CompleteCommit follow, and a new coordinator finishes them after a failure.</details>

<details><summary>6. A zombie status-builder-0 sends offsets with member epoch 17; the group is at 18. What happens to its output?</summary>The group coordinator rejects the offset commit, the producer aborts, and read_committed readers never see the output.</details>

<details><summary>7. The LSO of a partition is 52,310,417 and the high watermark 52,310,421. Up to which offset does a read_committed consumer read?</summary>Up to 52,310,416, skipping records of aborted transactions and markers. A read_uncommitted consumer reads up to 52,310,420.</details>

<details><summary>8. A transaction aborts. Where does the consumer's next poll start?</summary>At its current fetch position, after the records of the aborted transaction. The application must seek back to the committed offset.</details>

<details><summary>9. Why does the retry-1m consumer pause a whole partition when the head record is not yet due?</summary>Every record in the topic waits the same delay and records are appended in failure order, so no record behind the head is due earlier.</details>

<details><summary>10. A share-group consumer's lock on a record expires on the fifth delivery. What happens?</summary>The record is archived and, on Kafka 4.4 with share.version=2 and a DLQ topic configured, written to the DLQ, by default as headers only.</details>

## 10. Settings

| Setting | Applies to | Default | Changes the design when |
|---|---|---|---|
| `enable.idempotence` | Producer | `true` if no setting conflicts | `acks=1` turns it off silently, as on `courier-locations`; set it explicitly to fail fast |
| `transactional.id` | Producer | Unset | Keep it stable per instance (`status-builder-0`) so a restart aborts the old instance's transaction at once |
| `transaction.timeout.ms` | Producer | 60 s (broker cap `transaction.max.timeout.ms`, 15 min) | It bounds how long a dead instance's transaction stalls `read_committed` readers |
| `isolation.level` | Consumer | `read_uncommitted` | Any reader of a transactional topic, such as `order-tracking`, needs `read_committed` |
| `share.record.lock.duration.ms` | Share group | 30 s (broker maximum for groups 60 s) | It must exceed the slowest job, or the consumer renews |
| `share.delivery.count.limit` | Share group | 5 (2 to 10) | Attempts before a record is archived and sent to the DLQ |
| `errors.deadletterqueue.copy.record.enable` | Share group | `false` | Redrive needs the record's data after the source topic's retention |

## 11. Related notes

- [Messaging and Streams](../08-async/01-messaging-and-streams.md): delivery semantics, sources of duplicates, and idempotent consumers in general.
- [Kafka Replication and Failover](02-replication-and-failover.md): `acks`, `min.insync.replicas`, and why `acks=1` turns idempotence off.
- [Kafka Consumer Groups and Offsets](03-consumer-groups-and-offsets.md): commit timing, rebalances, and storing offsets with the result.
- [Messaging in Production](../08-async/04-messaging-in-production.md): failure classification, DLQ ownership and redrive, and outage drains.
- [Idempotency Across External Effects](../06-consistency/06-idempotency-for-external-effects.md): idempotency keys for the card processor and the email provider.
- [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md): fencing by epoch in general.

Sources: Kafka 4.4 documentation on [message delivery semantics and transactions](https://kafka.apache.org/44/design/design/), the [transaction protocol](https://kafka.apache.org/44/operations/transaction-protocol/), the [record batch format](https://kafka.apache.org/44/implementation/message-format/), [upgrade notes](https://kafka.apache.org/44/getting-started/upgrade/), and the [producer](https://kafka.apache.org/44/configuration/producer-configs/), [consumer](https://kafka.apache.org/44/configuration/consumer-configs/), [broker](https://kafka.apache.org/44/configuration/broker-configs/), [group](https://kafka.apache.org/44/configuration/group-configs/), and [Streams](https://kafka.apache.org/44/streams/developer-guide/config-streams/) configuration; [KIP-98](https://cwiki.apache.org/confluence/display/KAFKA/KIP-98+-+Exactly+Once+Delivery+and+Transactional+Messaging), [KIP-447](https://cwiki.apache.org/confluence/display/KAFKA/KIP-447%3A+Producer+scalability+for+exactly+once+semantics), [KIP-890](https://cwiki.apache.org/confluence/display/KAFKA/KIP-890%3A+Transactions+Server-Side+Defense), [KIP-932](https://cwiki.apache.org/confluence/display/KAFKA/KIP-932%3A+Queues+for+Kafka), [KIP-939](https://cwiki.apache.org/confluence/display/KAFKA/KIP-939%3A+Support+Participation+in+2PC), [KIP-1191](https://cwiki.apache.org/confluence/display/KAFKA/KIP-1191%3A+Dead-letter+queues+for+share+groups), and [KIP-1222](https://cwiki.apache.org/confluence/display/KAFKA/KIP-1222%3A+Acquisition+lock+timeout+renewal+in+share+consumer+explicit+mode); the [Kafka release announcements](https://kafka.apache.org/blog/releases/); Kafka 4.4.0 source for [producer state](https://github.com/apache/kafka/blob/4.4.0/storage/src/main/java/org/apache/kafka/storage/internals/log/ProducerAppendInfo.java), the [log cleaner](https://github.com/apache/kafka/blob/4.4.0/storage/src/main/java/org/apache/kafka/storage/internals/log/Cleaner.java), and the [share partition](https://github.com/apache/kafka/blob/4.4.0/core/src/main/java/kafka/server/share/SharePartition.java); [KAFKA-17754](https://issues.apache.org/jira/browse/KAFKA-17754), [KAFKA-17582](https://issues.apache.org/jira/browse/KAFKA-17582), and [KAFKA-20547](https://issues.apache.org/jira/browse/KAFKA-20547); Jepsen's [Bufstream 0.1.0 analysis](https://jepsen.io/analyses/bufstream-0.1.0); Confluent's [Transactions in Apache Kafka](https://www.confluent.io/blog/transactions-apache-kafka/); Uber's [reliable reprocessing with Kafka](https://www.uber.com/blog/reliable-reprocessing/); and the AWS [SQS delay queues](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-delay-queues.html) documentation.
