# Kafka Consumer Groups and Offsets

## 1. One consumer reading partition 47

The `loyalty` service awards points when an order is delivered. It reads `order-events`, where every event for `o-58231` is written to partition 47 in the order the broker appends it ([Kafka Topics, Partitions, and the Log](01-topics-partitions-and-the-log.md)). A Kafka consumer pulls: it asks a broker holding the partition for records from an offset onward, and the broker keeps no per-record state about who read what. The consumer tracks two numbers for each partition it reads:

- The **position** is the offset of the next record `poll` will return. It lives in the consumer's memory and moves forward each time `poll` returns records.
- The **committed offset** is a position the consumer has saved in Kafka. A consumer that restarts, or a different consumer that takes over the partition, starts reading there.

The consumer runs a loop around `poll`:

```text
subscribe(topic "order-events", group "loyalty")
loop:
    records = poll(timeout 1 s)          # at most max.poll.records (500); position moves past them
    for r in records:
        if r.header("type") == "Delivered":
            award_points(r)              # one database transaction
    commit(position of each partition)   # partition 47 -> 3906128
```

`loyalty` acts on one of the 8 event types and skips the rest by reading the `type` header without deserializing the value. A skipped record still moves the position, so `loyalty` reads all 1,200 records per second at the dinner peak, about 25 per second on each of the 48 partitions. At 20:05:12 its consumer for partition 47 is in this state:

```text
order-events partition 47, loyalty's consumer, 20:05:12

offset  ... 3906119 | 3906120 ... 3906127 | 3906128 ... 3906139 | 3906140
                    ^ committed offset    ^ position            ^ end offset (high watermark)
        processed   returned by the last  not fetched yet       the end of what
        and saved   poll, being processed                       consumers can read
```

The eight records between the committed offset and the position are the ones a crash would read again or skip, depending on when the loop commits (section 3). The twelve between the position and the end are waiting, and section 4 measures that gap. The end offset is the partition's high watermark, which [Kafka Replication and Failover](02-replication-and-failover.md) explains.

`poll` also keeps the consumer in its group. The time between two `poll` calls is limited by `max.poll.interval.ms`, and a loop that takes longer loses its partitions (section 5.4).

## 2. Consumer groups

Consumers that share a `group.id` form a **consumer group**. The group's members split the topic's partitions so that each partition has exactly one owner in the group, and the group keeps one committed offset per partition. Seven groups read `order-events` (`notifications`, `payments`, `restaurant`, `loyalty`, `status-builder`, `dispatch`, and `analytics`), and each one reads every record without affecting the others:

![Three consumer groups read order-events partition 47; payments has committed 3,906,124, notifications 3,906,131, and status-builder 3,906,138, each stored in its own partition of __consumer_offsets](assets/consumer-groups-and-offsets/01-three-groups.svg)

`payments` is 16 records from the end of partition 47 and `status-builder` is 2, and neither number affects the other, because each group reads at its own position and commits its own offsets. A new group adds read load on the brokers and a few offset records; producers do not know which groups exist. Inside `notifications`, 12 consumers own 4 partitions each, and a 49th consumer would own nothing, because ownership is per partition ([Messaging and Streams](../08-async/01-messaging-and-streams.md) covers that cap). The figure gives `status-builder` 4 consumers, an assumption for this note.

### The group coordinator and `__consumer_offsets`

Each group is managed by one broker, its **group coordinator**. Committed offsets live in an internal topic, `__consumer_offsets`, which has 50 partitions and replication factor 3 by default. A hash of the group name picks one partition: `notifications` maps to partition 24, `payments` to 13, `status-builder` to 12, and `loyalty` also to 24. The broker that leads a group's partition is its coordinator, so `notifications` and `loyalty` share one.

The coordinator tracks the group's members and their heartbeats, runs rebalances (section 5), and stores each commit as a record in its partition with the key (group, topic, partition) and the offset as the value. It answers the commit only after the replicas of that partition have the record, so a committed offset survives the coordinator's failure. It also keeps the latest offset per key in memory to answer reads, and compaction removes the older records for each key ([Kafka Topics, Partitions, and the Log](01-topics-partitions-and-the-log.md)).

When the broker leading partition 24 fails, another replica becomes leader ([Kafka Replication and Failover](02-replication-and-failover.md)) and loads partition 24 into memory before it serves as coordinator. Until it finishes, `notifications` and `loyalty` cannot commit or rebalance. Their fetches go to the brokers holding the `order-events` partitions, so reading continues.

### Committed offsets expire

Once a group has no members, the coordinator deletes its committed offsets after `offsets.retention.minutes`, which defaults to 10,080 minutes (7 days) since Kafka 2.0 (KIP-186). Since Kafka 2.1 (KIP-211), the clock starts when the group becomes empty, so an active group keeps its offsets however rarely it commits. A group that starts with no committed offset for a partition begins where `auto.offset.reset` says:

| Value | Starts at |
|---|---|
| `latest` (default) | the end offset: everything already in the partition is skipped |
| `earliest` | the oldest record still retained |
| `by_duration:P1D` (Kafka 4.0+, KIP-1106) | the first record written in the last day |
| `none` | nowhere: the consumer fails, and an operator chooses an offset |

The same setting applies when a committed offset points at a record that retention has already deleted. Suppose the `loyalty` team scales the group to zero for a migration:

```text
day 0 22:00  loyalty scaled to 0; the group is empty; partition 47 committed at 3906120
day 7 22:00  offsets.retention.minutes has passed; the coordinator deletes loyalty's offsets
day 8 09:00  loyalty starts with no committed offset on any partition
             latest:   starts at the end; 8 days of deliveries get no points, and nothing fails
             earliest: starts at the oldest retained record, about day 1 09:00
             none:     the consumer stops; an operator picks a timestamp to start from
```

`order-events` keeps 7 days of records, so after 8 days `loyalty`'s old offset 3906120 would have been deleted by retention even if the offset had survived, and `auto.offset.reset` would decide in the same way. For `loyalty` and `payments`, the reset setting decides the outcome: with `none` or `by_duration`, a missing offset stops or rewinds the consumer, and with `latest` it skips records without an error. Offset expiry alone causes a loss when the topic keeps records longer than 7 days. A group reading `order-status`, which keeps 30 days, would lose its position after two empty weeks while its records were still there. [Messaging in Production](../08-async/04-messaging-in-production.md) covers resetting offsets by timestamp.

> [!WARNING]
> `latest` also skips records on new partitions. After `order-events` grows from 48 to 64 partitions, producers write to the new partitions before the group discovers them, and a consumer that then starts at the end never reads those first records. The Kafka 4.4 documentation suggests `by_duration` with a duration longer than discovery takes: about 5 s with the consumer protocol, over 5 minutes with the classic one (section 5).

## 3. Committing offsets

### 3.1 The committed offset is the next record to read

After processing records up to 3906127, the consumer commits 3906128, the offset of the next record it wants. Committing 3906127 instead makes every restart and rebalance process one record again.

### 3.2 Auto-commit

`enable.auto.commit` is `true` by default. Every `auto.commit.interval.ms` (5 s), the client commits the position after the records that `poll` has already returned to the application. If the loop finishes each batch before it calls `poll` again, a crash loses nothing and repeats up to 5 s of records: on partition 47 at the peak, up to about 125 records, of which about 16 are `Delivered`, so 16 orders get points twice unless the handler detects the repeat.

If the loop hands records to other threads and calls `poll` again before they finish, the next automatic commit can cover records still in progress, and a crash loses them. Auto-commit is at-least-once only for a loop that processes each batch before the next `poll`.

### 3.3 What a crash repeats or loses

With `enable.auto.commit=false`, the application commits when it chooses. Each lane of the figure is one commit order for `loyalty`'s batch 3906120 to 3906127, which contains `o-58231`'s `Delivered` at 3906123:

![Crash points for loyalty's batch 3,906,120 to 3,906,127: committing after processing repeats points after crash B, committing before processing loses o-58231's points after crash D, and an offset stored in the same database transaction leaves no gap](assets/consumer-groups-and-offsets/02-commit-crash-points.svg)

In the top lane, the database transaction commits first and the offset second. A crash at A loses nothing, because nothing was written and the next owner reads 3906120 to 3906127 again. A crash at C loses nothing either. A crash at B leaves `o-58231`'s points in the database while Kafka still holds 3906120, so the next owner awards them again. The middle lane swaps the two commits and turns the repeat into a loss: after crash D, Kafka holds 3906128, and no consumer ever processes 3906123.

Because the database and Kafka commit separately, there is always a moment when one commit is done and the other is not, in either order. A commit can also fail without a crash: a consumer that has just lost the partition in a rebalance gets an error when it commits, which leaves the same state as crash B. Two designs close the gap at B. The handler can record each `event_id` in the same database transaction and skip an event it has seen ([Messaging and Streams](../08-async/01-messaging-and-streams.md) covers idempotent consumers). Or the offset itself can move into the database, as in the bottom lane.

### 3.4 Storing the offset in the database transaction

`loyalty` keeps a table with one row per partition and updates it in the transaction that awards the points:

```sql
BEGIN;
INSERT INTO points (order_id, event_id, points) VALUES ('o-58231', 'o-58231:Delivered:1', 40);
UPDATE loyalty_offsets SET next_offset = 3906128
 WHERE topic = 'order-events' AND kafka_partition = 47 AND next_offset = 3906120;
-- 0 rows updated: another consumer already moved this partition; ROLLBACK
COMMIT;
```

The points and the offset commit together or not at all, so crashes E and F in the figure lose nothing and repeat nothing. When the consumer is assigned a partition, its rebalance listener reads `loyalty_offsets` and seeks to the stored offset before any record of that partition is returned. The `next_offset = 3906120` condition lets only one transaction move the row past 3906120. If a consumer that the group has removed is still running, its transaction and the new owner's both expect 3906120; the one that commits second updates 0 rows, rolls back, and re-reads the row before it continues.

Kafka's committed offset is no longer where the consumer resumes. `loyalty` still commits it after each database commit so that lag tools (section 4) see progress, and an operator who resets offsets with Kafka's tools has to reset the table as well. The design works only when the effect is a write to a database the consumer can include in one transaction. A push notification or a card capture happens outside it, so `notifications` and `payments` rely on idempotency keys at the provider ([Idempotency Across External Effects](../06-consistency/06-idempotency-for-external-effects.md)). When the output is another Kafka topic, as for `status-builder`, a Kafka transaction commits the output records and the input offsets together ([Kafka Delivery Guarantees](04-delivery-guarantees.md)).

## 4. Measuring lag

A group's **lag** on a partition is the end offset minus its committed offset. The figure shows `payments` on partition 47 at the moment of figure 1:

![Lag for payments on partition 47: 16 records measured from the committed offset, 8 from the fetch position; 5,000 records of lag is 200 seconds at the dinner peak and about 22 minutes at the daily average rate](assets/consumer-groups-and-offsets/03-lag-partition-47.svg)

Two numbers measure the same partition. The committed lag of 16 is computed outside the consumer from the group's committed offsets; `kafka-consumer-groups.sh --describe` prints it per partition as `LAG`, next to `CURRENT-OFFSET` (the committed offset) and `LOG-END-OFFSET`. The consumer's own `records-lag` metric is 8, because it starts from the position; the monitoring documentation says of these consumer metrics that they are "based on current offset and not committed offset". The consumer's metric leaves out the 8 records it has fetched and not finished, and a consumer that has crashed reports nothing at all, so lag alerts read committed offsets from outside the consumer. A `read_committed` consumer's end is the last stable offset instead of the high watermark ([Kafka Delivery Guarantees](04-delivery-guarantees.md)).

Lag is per partition. A sum over the group hides one stuck partition among 48 healthy ones, so dashboards show the largest per-partition lag.

### Converting lag to time

An offset lag says how many records wait, and the question an operator asks is how old the oldest one is. Dividing by the current rate answers it only if the rate has not changed. The lower panel of the figure takes 5,000 records of lag on partition 47: at the dinner peak of 25 records per second they took 200 s to arrive, and at the daily average of 185 / 48 = 3.85 records per second they took about 1,300 s, or 22 minutes. Dividing a backlog built at the peak by the average rate makes it look 6.5 times older than it is.

The **time lag** is the current time minus the timestamp of the record at the committed offset, so a monitor either reads that record's timestamp or estimates it. Kafka Lag Exporter keeps a table of (end offset, time) samples per partition and interpolates the time at which the end offset equalled the committed offset. [Messaging in Production](../08-async/04-messaging-in-production.md) sets alerts on time lag and acts on them.

## 5. Rebalancing

A **rebalance** changes which member owns which partitions. While a partition changes owner, nobody processes it, and the new owner starts from the committed offset, so records the old owner processed without committing are processed again.

### 5.1 What starts a rebalance

- A member joins: a new pod, or a restarted pod with a new member ID.
- A member leaves: a clean shutdown sends a leave request, and a crash is noticed when heartbeats stop for the session timeout (45 s by default).
- A member goes longer than `max.poll.interval.ms` (5 minutes) between two `poll` calls.
- The subscription changes: partitions are added to a subscribed topic, or a new topic matches a pattern subscription.

Kafka 4.4 has two protocols for plain consumer groups, chosen by `group.protocol`. In the **classic protocol** (the default), each client sends a heartbeat every 3 s, and one member of the group, the leader, computes the assignment. In the **consumer protocol** (KIP-848, generally available since Kafka 4.0, opt-in with `group.protocol=consumer`), the client heartbeats every 5 s, a broker setting, and the coordinator computes the assignment with a server-side assignor (`uniform` by default).

### 5.2 Three rebalance protocols on one change

Before dinner, `payments` grows from 8 consumers to 12. Each old member goes from 6 partitions to 4, so 16 partitions move to the new pods and 32 keep their owner:

![payments grows from 8 to 12 consumers: under eager rebalancing all 48 partitions stop until SyncGroup; under cooperative rebalancing only the 16 moving partitions stop, between two rebalances; under the consumer protocol each moving pair stops briefly at a different time with no group-wide barrier](assets/consumer-groups-and-offsets/04-rebalance-protocols.svg)

In an **eager** rebalance, the top lane, every member revokes all its partitions, commits their offsets, and sends a request to rejoin. The coordinator waits until every member has rejoined, for up to the rebalance timeout, which the Java client sets to `max.poll.interval.ms`. A member rejoins only from inside `poll`, so the group waits for the member with the longest batch still in progress. Then the leader computes the assignment and a SyncGroup round delivers it. All 48 partitions stop, including the 32 that end up with their old owner. With `RangeAssignor`, more than 16 partitions can change owner, because it assigns by member order without regard to the previous assignment.

> [!CAUTION]
> A classic consumer on default settings rebalances eagerly. In Kafka 4.4 the default `partition.assignment.strategy` lists `RangeAssignor` before `CooperativeStickyAssignor`, and the group uses the first one every member supports. Moving to cooperative takes a rolling restart with `RangeAssignor` removed from the list.

A **cooperative** rebalance (KIP-429, Kafka 2.4), the middle lane, keeps partitions in place while the group rejoins. Each member reports the partitions it owns, the assignor withholds the 16 that must move, and their owners revoke them when the first rebalance ends and rejoin immediately. A second rebalance assigns them to the new pods. The 32 that stay never stop; since Kafka 2.5, their owners keep fetching and processing during both rebalances. The barrier remains: offsets cannot be committed while a rebalance is in progress, and a member slow to rejoin delays both rounds.

The consumer protocol, the bottom lane, has no barrier. When the new pods' first heartbeats arrive, the coordinator raises the group's epoch and computes a target assignment. Each old owner learns from its next heartbeat response that it must give up 2 partitions; it commits, revokes them, and reports the revocation in a heartbeat. The coordinator gives a partition to its new owner only after the old owner has released it, and the new owner learns of it from its own next heartbeat. Each pair stops from its owner's revocation until that heartbeat, a few seconds with the 5 s interval, at a different moment for each owner. Members whose assignment does not change take no part. A classic group migrates without downtime through a rolling restart with `group.protocol=consumer`: the group converts when the first such member joins, provided its classic assignor stores no custom metadata. From then on the broker's settings apply, and the client's `partition.assignment.strategy`, `session.timeout.ms`, and `heartbeat.interval.ms` are not used.

`analytics` is a Kafka Streams application, which assigns tasks instead of partitions. It uses a third broker-side protocol, the Streams rebalance protocol (KIP-1071, `group.protocol=streams`), generally available with a limited feature set since Kafka 4.2. A Streams group cannot migrate from classic online.

### 5.3 Static membership

A rolling deploy restarts every `notifications` pod. Each restart is a leave and a join, so a dynamic member causes two rebalances per pod. With **static membership** (KIP-345, Kafka 2.3), each pod sets `group.instance.id` to a name that survives restarts, such as its StatefulSet name `notifications-7`. When a static member shuts down, the classic protocol sends no leave request, and the consumer protocol sends a leave heartbeat with member epoch -2, which marks the departure as temporary. In both cases the coordinator keeps its 4 partitions assigned to it until the session timeout expires. If the pod is back within 45 s, it gets the same partitions and no rebalance happens. Its 4 partitions wait while it restarts: a 30 s restart leaves about 750 records waiting on each of them (25 per second for 30 s), and the other 44 partitions are untouched.

A static member that does not come back holds its partitions unread for the full session timeout. The consumer protocol limits that timeout with `group.consumer.max.session.timeout.ms`, 60 s by default; the classic protocol allows up to 30 minutes (`group.max.session.timeout.ms`). A restart longer than the timeout rebalances anyway.

### 5.4 Batches that outlast `max.poll.interval.ms`

A full `poll` returns 500 records. One in 8 is `Delivered`, so `payments` gets about 62 captures per full batch, about 3 s of work at 50 ms per call. Suppose the card processor slows down and every call waits for a 5 s client timeout:

```text
62 captures x 5 s = 310 s per batch
max.poll.interval.ms = 300 s
```

The consumer misses the deadline and leaves the group (a static member stops heartbeating and is removed when the session timeout expires). Its partitions go to another member, which starts from the last committed offset, repeats the captures the first consumer already made, and takes the same 310 s. The first consumer's commit fails because it no longer owns the partitions. Lag grows on those partitions while the same records are processed over and over.

Raising `max.poll.interval.ms` delays the detection of a stuck consumer and, in the classic protocol, lets a slow member hold up every rebalance for longer, because it is also the rebalance timeout. Bounding the work per `poll` removes the cause: a smaller `max.poll.records` (50 records hold about 6 captures, 30 s at the timeout), a circuit breaker that pauses consumption when the processor fails ([Messaging in Production](../08-async/04-messaging-in-production.md)), or processing on other threads while the loop keeps calling `poll` (section 6).

### 5.5 Rebalances during a rolling deploy

`notifications` has 12 pods. On the classic protocol with eager rebalancing and dynamic members, replacing one pod causes two rebalances, each stopping all 48 partitions and waiting for the slowest member, so one deploy stops the whole group 24 times. If pods restart faster than rebalances complete, each restart extends the current rebalance or starts the next one, and the group can spend the whole deploy rebalancing while lag grows on every partition. This run of back-to-back rebalances is often called a rebalance storm. Static membership removes the rebalances for restarts shorter than the session timeout, and cooperative rebalancing or the consumer protocol limits each remaining one to the partitions that move.

## 6. Parallelism inside a partition

One owner processes a partition in order, so a slow record delays every record behind it ([Messaging and Streams](../08-async/01-messaging-and-streams.md) describes this head-of-line blocking). `notifications` makes a 20 ms push call per record, so one partition processed one record at a time handles 50 records per second. A **key-ordered worker pool** processes several records of one partition at once: the polling thread sends each record to worker `hash(order_id) mod 8`, and each worker processes its own queue in order. Two events for one order always reach the same worker in offset order, and events for different orders run in parallel.

The offset the consumer can commit is the lowest offset not yet finished:

```text
notifications, partition 47, 8 workers

offset   3906131    3906132  3906133  3906134    3906135  3906136  3906137    3906138
order    o-58231    other    other    o-58231    other    other    other      other
worker   w3         w1       w6       w3         w0       w5       w1         w2
state    in flight  done     done     queued     done     done     in flight  done
                                      (waits behind 3906131 on w3)

commit 3906131, the lowest offset not finished
a crash now repeats 3906132, 3906133, 3906135, 3906136, and 3906138, which finished above it
```

Committing 3906139 because most records are done would lose 3906131, 3906134, and 3906137 if the consumer crashed. The cost of the rule is the repeated pushes after a crash. Confluent's Parallel Consumer reduces it by encoding which offsets above the committed one have finished into the commit's metadata field, which the broker limits to 4 KB per partition (`offset.metadata.max.bytes`), so a restart skips them. The polling thread caps the records in flight per partition, pauses the partition when the cap is reached, and keeps calling `poll`, which returns nothing for paused partitions but keeps the consumer within `max.poll.interval.ms`. Before a partition is revoked, the consumer lets that partition's in-flight records finish, or abandons them, and commits the lowest unfinished offset. [Messaging in Production](../08-async/04-messaging-in-production.md) shows how 20 pushes in flight per partition change the partition count `notifications` needs, and why the design keeps 48.

Work with no per-key order, such as one receipt email per delivered order, does not need partition ownership at all. A **share group** (KIP-932, production-ready since Kafka 4.2) lets many consumers read one partition, acknowledges each record separately, and delivers a record again when its lock expires; [Kafka Delivery Guarantees](04-delivery-guarantees.md) covers it with `receipt-senders`.

## 7. Incidents

### Every notification stalls when one pod restarts

During a deploy, push latency for all orders rises for several seconds about twice per pod. Consumer logs show partitions revoked and assigned on every pod, including pods that were not restarted.

<details><summary>Cause and fix</summary>The group uses the classic protocol with the default assignor list, so it rebalances eagerly, and the pods are dynamic members, so each restart is a leave and a join (sections 5.2 and 5.5). Set group.instance.id per pod so restarts within the session timeout cause no rebalance, and move to the consumer protocol with group.protocol=consumer, or to CooperativeStickyAssignor, so a rebalance stops only the partitions that move.</details>

### payments processes the same records again and again

During a slowdown at the card processor, lag on six partitions rises steadily. Logs show the same order IDs captured several times, members leaving the group, and offset commits failing.

<details><summary>Cause and fix</summary>A full batch takes longer than max.poll.interval.ms, so the consumer is removed before it commits, and each new owner restarts from the same committed offset and exceeds the same limit (section 5.4). Lower max.poll.records so a batch fits well inside the limit at the slowest expected call time, add a circuit breaker, or process on other threads with pause and resume. The processor's idempotency key keeps the repeated captures from charging twice.</details>

### loyalty awarded no points for a week

After a migration, loyalty restarts and reports zero lag within seconds. Customers whose orders were delivered during the freeze have no points.

<details><summary>Cause and fix</summary>The group was empty for longer than offsets.retention.minutes, so its committed offsets were deleted, and auto.offset.reset=latest started it at the end (section 2). The same happens when someone changes group.id. Set auto.offset.reset=none or by_duration for groups where skipping is wrong, and replay the missed period by timestamp.</details>

### Some customers get double points after a crash

A loyalty pod was killed by the out-of-memory killer. Afterwards a few dozen orders show two points rows each.

<details><summary>Cause and fix</summary>The pod died after its database commit and before its offset commit (crash B in section 3.3), or within the auto-commit interval. Store the offset in the same database transaction as the points (section 3.4), or record event_id with a unique constraint in that transaction.</details>

### Notifications arrive late at night and the lag alert does not fire

Push notifications arrive about 20 minutes late in the early morning. The lag alert, set at 5,000 records on any partition, never fires then, although at the dinner peak it fires within a few minutes of a slowdown.

<details><summary>Cause and fix</summary>An offset threshold is a different delay at each rate. 5,000 records arrive in 200 s at the peak of 25 per second, and take more than 22 minutes at any rate below the daily average of 3.85 per second (section 4). Alert on time lag per partition: the age of the record at the committed offset.</details>

## 8. Interview use

- Name the two numbers per partition: the position in the consumer's memory and the committed offset in `__consumer_offsets`, and say that the committed offset is the next record to read.
- For a crash between the database write and the offset commit, say that the record is processed again, then close the gap with a dedup key or with the offset stored in the same transaction.
- Say that auto-commit is at-least-once only when each batch finishes before the next `poll`.
- Measure lag per partition from committed offsets, and convert it to time from the timestamp of the record at the committed offset.
- Explain why a deploy stalls a group: eager rebalancing is the classic default, and each dynamic pod restart is two rebalances. Fix it with static membership and cooperative rebalancing or the consumer protocol.
- Keep each batch inside `max.poll.interval.ms` by bounding the work per `poll`, not by raising the limit.
- For more parallelism than partitions, use a key-ordered pool that commits the lowest unfinished offset, or a share group when order does not matter.

## 9. Recall drill

Write each answer, then open it.

<details><summary>1. The consumer has finished offset 3906127 on partition 47. Which offset does it commit?</summary>3906128, the next offset it wants to read.</details>

<details><summary>2. Which broker is the coordinator for the payments group?</summary>The leader of __consumer_offsets partition 13, the partition the hash of "payments" picks out of 50.</details>

<details><summary>3. A group has been empty for 8 days and restarts with default settings. Where does it start reading?</summary>At the end of each partition: its offsets expired after 7 days, and auto.offset.reset defaults to latest.</details>

<details><summary>4. With auto-commit on, the loop hands records to a thread pool and polls again at once. What can a crash do?</summary>Lose records: the automatic commit covers everything poll returned, including records the pool has not finished.</details>

<details><summary>5. The end offset of partition 47 is 3906140, payments has committed 3906124, and its position is 3906132. What are the committed lag and the consumer's records-lag?</summary>16 and 8.</details>

<details><summary>6. 5,000 records of lag at 3.85 records per second: how old is the oldest record?</summary>Unknown from those numbers. If the rate was 3.85 the whole time, about 22 minutes; if the records arrived at the 25 per second peak, 200 s. Read the timestamp of the record at the committed offset.</details>

<details><summary>7. payments grows from 8 to 12 consumers. How many partitions stop under eager, cooperative, and consumer-protocol rebalancing?</summary>Eager: all 48 until SyncGroup. Cooperative: the 16 that move, between the two rebalances. Consumer protocol: the same 16, each pair briefly at a different time, with no barrier.</details>

<details><summary>8. A static member's pod takes 70 s to restart under the consumer protocol with default broker settings. What happens?</summary>The session timeout (45 s) expires first, the member is removed, and its partitions are reassigned in a rebalance.</details>

<details><summary>9. In a key-ordered pool, 3906131 is in flight and 3906132 to 3906138 are done. What can be committed, and what does a crash repeat?</summary>3906131. A crash repeats every finished record above it, 3906132 to 3906138, unless their completion was recorded in the commit metadata.</details>

## 10. Settings

| Setting | Default | Changes the design when |
|---|---|---|
| `enable.auto.commit` | `true` | the loop processes records on other threads, or a crash must not repeat 5 s of records |
| `auto.offset.reset` | `latest` | skipping records after an expiry, a new `group.id`, or new partitions is wrong: use `none` or `by_duration` |
| `max.poll.interval.ms` | 300000 (5 min) | a batch can take longer; it is also the classic rebalance timeout |
| `max.poll.records` | 500 | the slowest expected batch would exceed `max.poll.interval.ms` |
| `group.instance.id` | none | restarts should not rebalance; set it per pod |
| `group.protocol` | `classic` | rebalances should not stop the whole group: `consumer` (4.0+) |
| `offsets.retention.minutes` (broker) | 10080 (7 days) | a group can sit empty longer than this |

## 11. Related notes

- [Messaging and Streams](../08-async/01-messaging-and-streams.md): pull delivery, cumulative offsets against per-message acks, head-of-line blocking, and idempotent consumers in general.
- [Kafka Topics, Partitions, and the Log](01-topics-partitions-and-the-log.md): partitions, offsets, and compaction of `__consumer_offsets`.
- [Kafka Replication and Failover](02-replication-and-failover.md): the high watermark and what happens when a coordinator's broker fails.
- [Kafka Delivery Guarantees](04-delivery-guarantees.md): transactions that commit offsets with output records, and share groups.
- [Messaging in Production](../08-async/04-messaging-in-production.md): alerting on lag, offset resets and replays, and sizing consumers.
- [Idempotency Across External Effects](../06-consistency/06-idempotency-for-external-effects.md): idempotency keys for pushes and card captures.
- [Redis Streams and Work Queues](../13-redis/06-streams-and-work-queues.md): the same problem with a pending entries list instead of an offset.

Sources: Kafka 4.4 documentation for [consumer configs](https://kafka.apache.org/44/configuration/consumer-configs/), [broker configs](https://kafka.apache.org/44/configuration/broker-configs/), [the consumer rebalance protocol](https://kafka.apache.org/44/operations/consumer-rebalance-protocol/), [the Streams rebalance protocol](https://kafka.apache.org/44/streams/developer-guide/streams-rebalance-protocol/), [monitoring](https://kafka.apache.org/44/operations/monitoring/), [basic operations](https://kafka.apache.org/44/operations/basic-kafka-operations/), [distribution](https://kafka.apache.org/44/implementation/distribution/), and the [`KafkaConsumer` javadoc](https://kafka.apache.org/44/javadoc/org/apache/kafka/clients/consumer/KafkaConsumer.html); [`GroupCoordinatorService.partitionFor`](https://github.com/apache/kafka/blob/trunk/group-coordinator/src/main/java/org/apache/kafka/coordinator/group/GroupCoordinatorService.java); KIPs [62](https://cwiki.apache.org/confluence/display/KAFKA/KIP-62%3A+Allow+consumer+to+send+heartbeats+from+a+background+thread), [186](https://cwiki.apache.org/confluence/display/KAFKA/KIP-186%3A+Increase+offsets+retention+default+to+7+days), [211](https://cwiki.apache.org/confluence/display/KAFKA/KIP-211%3A+Revise+Expiration+Semantics+of+Consumer+Group+Offsets), [345](https://cwiki.apache.org/confluence/display/KAFKA/KIP-345%3A+Introduce+static+membership+protocol+to+reduce+consumer+rebalances), [429](https://cwiki.apache.org/confluence/display/KAFKA/KIP-429%3A+Kafka+Consumer+Incremental+Rebalance+Protocol), [848](https://cwiki.apache.org/confluence/display/KAFKA/KIP-848%3A+The+Next+Generation+of+the+Consumer+Rebalance+Protocol), [932](https://cwiki.apache.org/confluence/display/KAFKA/KIP-932%3A+Queues+for+Kafka), [1071](https://cwiki.apache.org/confluence/display/KAFKA/KIP-1071%3A+Streams+Rebalance+Protocol), and [1106](https://cwiki.apache.org/confluence/spaces/KAFKA/pages/327978036/KIP-1106+Add+duration+based+offset+reset+option+for+consumer+clients); the [Apache Kafka 4.2.0 release announcement](https://kafka.apache.org/blog/2026/02/17/apache-kafka-4.2.0-release-announcement/); [Confluent Parallel Consumer](https://github.com/confluentinc/parallel-consumer); [Kafka Lag Exporter](https://github.com/seglo/kafka-lag-exporter).
