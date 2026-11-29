# Messaging in Production

Prerequisite: [Messaging and Streams](01-messaging-and-streams.md) for the broker families, ordering, and delivery semantics, and the Kafka series from [Kafka Topics, Partitions, and the Log](../14-kafka/01-topics-partitions-and-the-log.md) to [Kafka Delivery Guarantees](../14-kafka/04-delivery-guarantees.md) for the mechanisms this note operates.

## 1. Sizing a pipeline

The food-delivery platform writes `order-events` at 1,200 records per second at the dinner peak, 1 KB each, which is 1.2 MB/s. One partition accepts that write rate, so writes do not set the partition count. The consumers do. A consumer group reads each partition with at most one member ([Kafka Consumer Groups and Offsets](../14-kafka/03-consumer-groups-and-offsets.md)), so the slowest group's per-consumer rate decides how many partitions the topic needs.

### 1.1 Partitions from the slowest consumer group

Each group's matching rate divided by what one consumer handles gives the consumers it needs at peak. Each group then needs headroom on top, because a group that exactly matches its arrival rate never shrinks a backlog (section 1.5):

```text
group           matching at peak       per consumer               at peak    x3 for catch-up
notifications   600/s (4 types)        50/s (20 ms push, serial)  12         36
payments        150/s (Delivered)      20/s (50 ms capture)        8         24
```

`notifications` needs 36 partitions, and the topic has 48 because adding partitions later moves keys: after growing to 64, `o-58232` moves from partition 30 to 62 while its earlier events stay in 30 ([Kafka Topics, Partitions, and the Log](../14-kafka/01-topics-partitions-and-the-log.md) shows the hash; section 6.1 gives the procedure). Choosing the count once for expected growth avoids that migration.

### 1.2 Async I/O inside a consumer

A `notifications` consumer that sends one push at a time spends 20 ms waiting per record. A consumer that keeps 20 pushes in flight per partition, with a key-ordered worker pool so two events for one `order_id` never run at once ([Kafka Consumer Groups and Offsets](../14-kafka/03-consumer-groups-and-offsets.md)), handles 20 / 0.020 s = 1,000 pushes per second per partition. The 600/s peak and the 1,800/s catch-up rate would fit on 2 partitions.

The design keeps 48 partitions anyway:

- The count is hard to change later, so it is set for growth.
- `payments` reads the same topic and needs 24 partitions for its own catch-up unless it also adopts a pool, and the card processor may not accept that many concurrent calls.
- A partition is the unit of failure. A stuck call, a poison record, or a crashed consumer stalls 1 of 48 partitions; with 2 partitions it stalls half of all orders, and every rebalance moves half the load.
- The pool commits only up to the lowest unfinished offset. A crash re-sends every push after that offset, so more in-flight work means more duplicates per crash, and each must be caught by `event_id`.

The pool stays useful for drains. When 48 consumers at 50/s cannot drain a backlog fast enough, raising in-flight pushes per consumer adds capacity without touching the partition count, up to the push provider's rate limit.

### 1.3 Storage

Storage uses the average rate over the retention period. Throughput uses the peak rate.

```text
order-events       185/s x 1 KB x 604,800 s (7 days)   ≈ 112 GB of records
                   x RF 3                              ≈ 336 GB on disk, about 2.3 GB per partition replica
courier-locations  0.83 MB/s per partition x 21,600 s  ≈ 18 GB per partition, under the 20 GB retention.bytes cap
                   12 partitions x 3 replicas x 20 GB  = 720 GB worst case
order-status       60 M live keys x 300 bytes          ≈ 18 GB, x RF 3 ≈ 54 GB plus segments not yet compacted
```

Retention is also a recovery budget. A `courier-locations` consumer that stops for more than 6 hours loses data, while an `order-events` consumer has 7 days.

### 1.4 Cross-zone traffic

Brokers 1 to 6 sit in three zones with one replica of each partition per zone. Assume producers and consumers are spread evenly across the zones. AWS charges $0.01/GB in each direction for traffic between zones in a region, so every gigabyte that crosses costs $0.02. Three flows cross:

- A producer reaches the partition leader in another zone 2 times in 3.
- The leader sends each record to 2 followers, both in other zones.
- Each consumer group fetches every record from the leader, so 2 in 3 fetches cross. Consumers filter on the `type` header in the client, so a group that wants one event type still fetches all of `order-events`.

```text
order-events, per day (16 GB written)
  producers       16 GB x 2/3                  ≈  11 GB
  replication     16 GB x 2                    =  32 GB
  7 groups        16 GB x 7 x 2/3              ≈  75 GB
  total                                        ≈ 118 GB  ≈ $2.40 per day

courier-locations, per hour at peak (10 MB/s = 36 GB)
  producers 24 GB + replication 72 GB + 2 groups (dispatch, analytics) 48 GB  = 144 GB ≈ $2.90 per hour
```

At this platform's size the bill is small. It grows with bytes times fan-out: a cluster taking 1 GB/s with three consumer groups moves about 400 TB across zones per day, roughly $8,000. Consumers that fetch from a follower in their own zone (`client.rack` with a rack-aware `replica.selector.class`, since Kafka 2.4; mechanism in [Kafka Replication and Failover](../14-kafka/02-replication-and-failover.md)) remove the consumer share. Replication traffic remains, since the cross-zone copies are what let the data survive a zone failure.

### 1.5 Recovery time after an outage

A consumer that stops for a while returns to a backlog and must process it while live records keep arriving:

```text
drain time = backlog / (consumer capacity - live arrival rate)
```

![Payments drains 180,000 queued captures in 545 seconds; notifications drains 720,000 matching records in 191 seconds because expired pushes are skipped, in three phases](assets/messaging-in-production/01-outage-drains.svg)

The top lane is the card processor failing for 20 minutes at peak. `payments` pauses (section 4.3), and `Delivered` records queue at 150/s, so 180,000 captures wait. Captures are never dropped. With 24 consumers at 20/s, the group processes 480/s, of which 150/s is live traffic, leaving 330/s for the backlog: 180,000 / 330 ≈ 545 s, about 9 minutes. With the 8 consumers that peak traffic alone needs, the net rate is 10/s and the drain takes 18,000 s, 5 hours.

The bottom lane is the push provider failing for 20 minutes at peak. `notifications` also pauses, and 600 matching records per second queue up, 720,000 in all. A push is useless after its TTL, measured from `occurred_at`: `CourierArriving` 2 minutes, `RestaurantAccepted` and `CourierAssigned` 10 minutes, `Delivered` 60 minutes. The consumer skips an expired record without calling the provider.

The calculation assumes:

- Each of the four types keeps arriving at 150/s through the drain.
- All 48 consumers are running when the provider recovers, because autoscaling on lag added them during the outage (section 3.4). Capacity is 48 x 50 = 2,400 pushes/s.
- A skipped record costs nothing next to a 20 ms push. At the fastest point the group reads 16 seconds of records per second: 19,200 records/s across 48 consumers, 400 records/s and 400 KB/s each.
- The provider accepts 2,400 pushes/s as soon as it is back.

When the breaker closes, the oldest unread record is 20 minutes old, so only `Delivered` pushes are still valid. The phases follow from the age of the record at the head of the group:

```text
phase  head age        sends                         event time read per second   duration
1      20 to 10 min    Delivered (150/s)             2,400 / 150 = 16 s           40 s
2      10 to 2 min     + RestaurantAccepted,         2,400 / 450 = 5.3 s          111 s
                         CourierAssigned (450/s)
3      under 2 min     all four (600/s)              2,400 / 600 = 4 s            40 s
```

In each phase the head age falls by (event time read per second - 1) seconds per second, so phase 1 takes (1,200 - 600) / 15 = 40 s. The group is caught up 191 s after recovery. It sends 458,000 pushes and skips 377,000: all 180,000 `CourierArriving` pushes from the outage, 4,600 more that occurred after recovery while the group was still over 2 minutes behind, and 96,000 each of `RestaurantAccepted` and `CourierAssigned` from the first 10 min 40 s of the outage. Every `Delivered` push is sent, up to 20 minutes late.

Without TTLs, the same group would push all 720,000 records at a net 1,800/s and finish in 400 s. The difference is the 377,000 expired pushes that the TTL version never sends.

With 12 consumers, capacity equals live arrival. Without TTLs the backlog never shrinks. With TTLs the group reaches 2 minutes behind after 27 minutes and stays there until the peak ends, so every `CourierArriving` push arrives at the edge of its TTL or not at all. Capacity has to cover live traffic plus the drain, which is why section 1.1 multiplies the peak consumer count by 3.

## 2. Bursts and sustained overload

### 2.1 A burst against a rate that never comes down

`dispatch-requests` is keyed by `zone_id`, and one matcher per partition matches a zone's orders one at a time so two orders cannot take the same courier. Matching takes 500 ms, so a matcher handles 2 orders per second. Zone `z-114`, the stadium district, peaks at 1 order/s and reaches 3 orders/s during a concert, all on partition 9 (section 5 explains why). This section counts `z-114` alone on that partition; any other zone hashed there makes the waits longer.

![Orders waiting on dispatch-requests partition 9: a 20-minute surge peaks at 1,200 orders and clears by 40 minutes; a surge that does not end reaches 3,600 orders at 60 minutes](assets/messaging-in-production/02-burst-and-overload.svg)

During the surge, 3 orders arrive and 2 leave each second, so the backlog grows by 1 order per second. If the surge lasts 20 minutes, 1,200 orders are waiting when it ends. Arrivals fall back to 1/s, the matcher drains 2 - 1 = 1 order/s, and the queue is empty 20 minutes later.

If the surge does not end, the backlog grows by 3,600 orders every hour and never drains. The wait of a newly arrived order is the backlog divided by the rate it drains at:

```text
wait = backlog / service rate = 3,600 orders / 2 per s = 1,800 s at the 60-minute mark
```

The wait grows by 30 minutes per hour. Little's law ([Back-of-the-Envelope Estimation](../00-estimation/01-back-of-the-envelope-estimation.md)) gives the same relation. A broker can hold the backlog, and each order it holds adds half a second to the wait of every order behind it. When arrival exceeds service for longer than the work stays useful, only more capacity or less work brings the wait down.

### 2.2 Stale work

Most queued work loses value with age. A courier match 30 minutes late goes to an order the customer has likely cancelled, and a 20-minute-old `CourierArriving` push is wrong. Processing stale work spends capacity that fresh work needed, so the backlog lasts longer. Three ways to stop doing it:

- Drop at dequeue. Give each message a deadline, check it before doing the work, and skip it when expired, as `notifications` does with its TTLs.
- Prefer fresh work. The [AWS Builders' Library article on queue backlogs](https://builder.aws.com/content/3EuRcgkTP1MI0c7zM8W6HL3WIqA/avoiding-insurmountable-queue-backlogs) notes that real-time systems built on FIFO queues "prefer LIFO-ish behavior": move the old backlog to a separate queue and serve new arrivals first, then work through the backlog with spare capacity.
- Drop superseded work. A consumer of `courier-locations` that finds two pings for `c-1207` in one batch needs only the higher `ping_seq`.

### 2.3 What bounds a backlog

None of the three systems pushes back on a producer because a consumer is slow:

| System | Backlog limit | What happens at the limit |
|---|---|---|
| Kafka | Retention per partition, by time and by bytes | The oldest segments are deleted whether a group has read them or not (section 3.3) |
| SQS | Unlimited count; retention 4 days by default, 14 at most; about 120,000 in-flight messages on a standard queue | Expired messages are deleted; at the in-flight cap, short polls return `OverLimit` and long polls return nothing |
| Pub/Sub | Subscription retention, 7 days by default (10 minutes to 31 days) | Messages may be discarded after retention; unacked messages kept over 24 hours cost extra |

The broker stores the excess until a retention limit turns it into data loss. The consumer side has to detect overload from lag (section 3) and decide what to drop or delay.

### 2.4 Backpressure, shedding, and failing open or closed

**Backpressure** slows the producer when the next stage cannot keep up, so the queue between them stays bounded. Kafka's producer has a local buffer (`buffer.memory`, 32 MiB by default). When the brokers accept records more slowly than the application sends them, the buffer fills, and `send()` blocks for up to `max.block.ms` (60 s by default) before it throws. The application then decides what a full buffer means, and the answer differs by event class.

`checkout` never meets that decision on the order path. It writes the order and an outbox row in one database transaction, and a relay publishes the row later ([Distributed Transactions](../06-consistency/03-distributed-transactions.md)). If Kafka slows, the outbox table grows in Postgres and orders keep being accepted. The outbox is the bounded, durable buffer, and its size is a metric to alert on.

**Load shedding** rejects low-value work at the entrance so high-value work keeps its capacity. Google's SRE book tags each request with a criticality from `CRITICAL_PLUS` to `SHEDDABLE`, and an overloaded server rejects the lower classes first. The same ranking decides how each event class fails:

| Event class | When the pipeline cannot keep up | Reason |
|---|---|---|
| `order-events` from `checkout` | Fail closed only if the database is down; otherwise the outbox holds events until the relay can publish | A lost event is a lost order, push, or capture |
| Captures in `payments` | Pause and queue; never drop | Revenue; the card is already authorized |
| Pushes in `notifications` | Drop each one past its TTL | A late push is wrong information |
| `courier-locations` pings | Fail open: drop at the producer when the buffer is full | The next ping replaces it 4 s later |
| `analytics` | Let lag grow and recompute later | No user waits on it |

## 3. Lag

### 3.1 Offset lag against time lag

**Offset lag** is the log-end offset minus the group's committed offset for one partition, and **time lag** is the age of the oldest record the group has not processed. The same offset lag means seconds on a busy partition and hours on a quiet one ([Kafka Consumer Groups and Offsets](../14-kafka/03-consumer-groups-and-offsets.md) converts between them), so alert on time lag. Pub/Sub reports it per subscription as `subscription/oldest_unacked_message_age_by_region`, and SQS as `ApproximateAgeOfOldestMessage`. Kafka has no broker metric for it. The consumer can export the `occurred_at` of the last record it finished, or a lag exporter can estimate time from offsets.

> [!NOTE]
> On an SQS standard queue whose `maxReceiveCount` is above 3, a message received 3 or more times moves to the back of the queue, and `ApproximateAgeOfOldestMessage` then reports the next message instead. A repeatedly failing message therefore stops raising the age metric, so watch the receive counts and the DLQ as well.

### 3.2 Lag per partition

Alert on the worst partition's lag. Twenty minutes into the concert surge, `dispatch-requests` has 1,200 orders of lag, all on partition 9 (figure in section 5). A sum spread over 12 partitions reads as a moderate backlog; the maximum shows one partition where the newest order waits 10 minutes.

Two partitions with the same lag can need different fixes. If the committed offset still advances, the consumer is slower than arrivals: a hot key or a slow dependency. If it has not moved for minutes, the consumer is stuck on one record: a poison record or a hung call (section 4.7). An idle partition whose consumer has died shows zero lag, so also alert on a group with fewer members than expected.

### 3.3 Lag longer than retention

A courier-app release sends a ping every 1 s instead of every 4 s, so `courier-locations` grows 4x:

![One courier-locations partition after the release: the oldest record kept falls from 6 hours to 1.7 hours, and analytics, 2 hours behind, starts losing records about 93 minutes after the release](assets/messaging-in-production/03-lag-and-retention.svg)

Each partition now takes 3.3 MB/s instead of 0.83 MB/s. Before the release a partition held 6 hours of pings, 18 GB, so `retention.ms` decided what was deleted. It reaches the 20 GB `retention.bytes` cap 13 minutes after the release, and from then on the broker deletes the oldest segments to stay under 20 GB. At 3.3 MB/s, 20 GB holds 1.7 hours of pings.

```text
retention in time, τ seconds after the release (13 min ≤ τ ≤ 1.7 h):
  new pings      3.33 MB/s x τ
  old pings      (20,000 MB - 3.33τ) / 0.833 MB/s  seconds of history
  oldest kept    τ + 24,000 - 4τ = 24,000 - 3τ seconds
analytics is 2 h (7,200 s) behind:  24,000 - 3τ = 7,200  →  τ = 5,600 s ≈ 93 min
```

From 93 minutes after the release, the broker deletes segments `analytics` has not read. When the group's position falls below the partition's first offset, the consumer applies `auto.offset.reset`. Kafka Streams sets it to `earliest`, so `analytics` jumps to the oldest record still kept and carries on. The deleted pings are gone, and the only trace is a log line about an offset reset.

The signal is retention in time (now minus the timestamp of a partition's first record) against the worst group's lag. Page when the lag exceeds half the retention in time. The fixes, fastest first: raise `retention.bytes` if the disks have room (12 x 3 x the new cap), roll back the ping interval, cap the courier ingest's produce rate with a client quota (section 5.4), and add `analytics` capacity.

### 3.4 Autoscaling on lag

Scale a group on lag, and know the scaler's limits. KEDA's Kafka scaler uses offset lag summed across partitions and by default never runs more replicas than the topic has partitions, because extra consumers in a group sit idle. For `notifications` the cap is 48. Its `excludePersistentLag` option ignores partitions whose offset has not moved since the last check, so a stuck partition does not add pods that cannot help it.

Every scale event changes group membership and starts a rebalance, which pauses some or all partitions. An autoscaler that adds and removes pods every minute keeps the group rebalancing, so use a stabilization window longer than a rebalance.

### 3.5 Throttling a catch-up

A consumer that recovers at full speed moves its backlog onto whatever it writes to. Suppose `loyalty` is down for an hour at peak, leaving 540,000 `Delivered` records, and its database can take 600 point-award writes per second with live traffic using 150. If 48 consumers drain at full speed, the database slows down for every loyalty read. A token bucket in the consumer that caps catch-up at the database's spare 450 writes/s drains the backlog in 540,000 / 450 = 1,200 s, 20 minutes, with the database still responsive. Size the cap from the database's spare capacity.

## 4. Retries and failed messages

### 4.1 Classifying the failure

The right action depends on why a record failed, and the failures in this platform fall into four classes:

| Class | Example | How it shows | Action |
|---|---|---|---|
| Bad schema or bad producer release | Tablet app v5.2 sends `prep_minutes` as the string `"15"`; `restaurant` relays its JSON unchecked, and `notifications` fails to decode every `RestaurantAccepted` from v5.2 tablets | One error class (decode or validation) on many records from one producer version, starting at a release | Retrying never helps. Send each failure to the DLQ so the partition keeps moving, alert the producer team, then fix the consumer or roll back the release and redrive |
| Bad data for one key | One order whose record breaks a rule in the consumer | Rare, one key at a time | Retry a few times, then DLQ; decide what happens to that key's later records (section 4.5) |
| Dependency outage | The push provider returns 503 for every call | Error rate near 100% across keys and types; timeouts and 5xx | Pause the group (section 4.3). Sending good records to the DLQ is the wrong response |
| Throttling | The provider returns 429 | Rate-limit responses | Lower the send rate and the in-flight count; honour `Retry-After` |

Use error types and error rates together. A decode error is permanent for that record. A 503 is transient for the record but, when every record gets one, it describes the dependency.

### 4.2 Backoff, jitter, and retry budgets

Retry a transient failure after a delay that doubles each attempt, up to a cap, with random jitter so that thousands of clients that failed together do not retry together. Limit how many retries you send:

- Per request: the SRE book uses at most three attempts.
- Per client: retry only while retries are under 10% of requests (SRE book), or draw retries from a token bucket, which the AWS SDKs have done since 2016.

The limits exist because retries multiply. The [Builders' Library article on retries](https://builder.aws.com/content/3EumjoZascWd1oZiEgL8ORlv3qE/timeouts-retries-and-backoff-with-jitter) works through a stack five services deep where each layer retries three times: the database at the bottom sees 243 times the load. A **retry storm** is that multiplication arriving at a dependency that is already failing, which keeps it from recovering. Retry at one layer. If the `notifications` consumer retries, the push client inside it should not retry three more times per call.

### 4.3 Pausing consumption

A **circuit breaker** per dependency counts recent failures. When the failure rate crosses a threshold, it opens, and the consumer stops taking records instead of failing each one. After a wait, it lets one probe call through, and it closes when the probe succeeds. Each system needs its own way to stop:

- Kafka: pause the assigned partitions and keep calling `poll()`, and commit nothing past the last success. A consumer that sleeps inside its poll loop instead is removed from the group after `max.poll.interval.ms` (5 minutes by default), and the rebalance hands its partitions to consumers that fail the same way ([Kafka Consumer Groups and Offsets](../14-kafka/03-consumer-groups-and-offsets.md)).
- SQS: stop calling `ReceiveMessage`. A worker that keeps receiving and failing makes every message visible again after the 60 s visibility timeout of `receipt-emails`, and after 5 receives (`maxReceiveCount=5`) SQS moves it to `receipt-emails-dlq`. A 20-minute email-provider outage with workers still receiving would move every queued receipt to the DLQ.
- Pub/Sub: stop pulling. Nacked or expired messages count as delivery attempts toward the dead-letter limit, which is 5 at minimum.

On recovery, ramp up. The provider is also receiving every other client's backlog, so start with a low in-flight limit and raise it while calls succeed.

### 4.4 Where a failed record waits

| Approach | Where the record waits | Blocks the partition or queue | Order for that key | Cost |
|---|---|---|---|---|
| In-place retry before committing | In consumer memory | Yes | Kept | Stalls 1 of 48 partitions; fine for seconds, not minutes |
| Retry topics: `order-events.notifications.retry-1m`, `.retry-10m`, `.dlq` | In a separate topic whose consumer waits until each record is due | No | Lost: later records for the key pass the failed one | Extra topics and consumers per group; Kafka mechanics in [Kafka Delivery Guarantees](../14-kafka/04-delivery-guarantees.md) |
| Lease expiry (SQS visibility timeout, Pub/Sub ack deadline) | In the queue, invisible until the lease ends | No (SQS FIFO blocks its message group) | None on SQS standard | Built in; the delivery count detects poison records |

Retry delays must fit inside the work's deadline. A `CourierArriving` push is past its 2-minute TTL before it leaves `retry-10m`, and so is a `RestaurantAccepted` push with its 10-minute TTL. For `notifications`, the 10-minute retry topic only ever delivers `Delivered` pushes.

### 4.5 What a skipped record does to later records for its key

When `o-58231:RestaurantAccepted:1` waits in a retry topic, the main consumer moves on, and later events for `o-58231` run first. The cost depends on the consumer:

- `status-builder` merges each fact into its own field of the order's status, deduplicating by `event_id` and rejecting only transitions that would move a monotonic field backwards. The late `RestaurantAccepted` fills its own field, and the status ends up complete.
- `notifications` drops a retried push only if its TTL, counted from `occurred_at`, has passed, or if a later `assignment_seq` from the same producer has superseded it. A `RestaurantAccepted` retried within its 10 minutes is still sent.
- `dispatch` turns `RestaurantAccepted` into a matching request. If that record sits in a DLQ, the order never gets a courier. Its DLQ pages immediately and is redriven within minutes.
- `payments` turns `Delivered` into a capture. A record in its DLQ is an uncaptured card until someone redrives it, which must happen before the authorization expires.

A consumer that cannot tolerate a gap has two options. It can retry in place and accept the stalled partition, or it can park the key: record `o-58231` as blocked and send that key's later records to the same retry path until the first one succeeds. Parking keeps order for that key and costs a lookup per record.

### 4.6 DLQ ownership and redrive

![The notifications consumer pauses on a provider outage, moves transient failures through retry-1m and retry-10m, sends permanent failures straight to the DLQ, and the DLQ owner lists, purges, or merges records back into retry-1m](assets/messaging-in-production/04-retry-and-dlq.svg)

Each consumer group gets its own retry chain and DLQ, as in [Uber's design](https://www.uber.com/blog/reliable-reprocessing/), so a failure in `notifications` never makes `payments` reprocess a capture. A record that fails a permanent check skips the retry topics, because waiting cannot fix a decode error. Every DLQ record carries what the owner needs to fix and replay it: original topic, partition, offset, key, error class, stack trace, attempt count, and first-failure time, in headers.

The team that owns the consumer owns its DLQ. Alert on depth above zero for groups where a skip costs money or an order (`dispatch`, `payments`), on arrival rate for groups where single failures are expected (`notifications`), and on the age of the oldest record for all of them. Uber's post lists the tooling a DLQ needs: list its contents, purge them, and merge them back for reprocessing. A merge publishes the records into the first retry topic, so redriven records do not compete with live traffic.

Before a redrive, ship the fix and rate-limit the merge. Consumers must be idempotent, because some records may have partly succeeded before they failed. Redriven pushes still pass the TTL check, so the v5.2 `RestaurantAccepted` records, hours old by the time the fix ships, are skipped as expired. For `notifications` those pushes are lost either way. A redrive recovers work that does not expire, such as a capture or a matching request.

SQS redrives from the DLQ back to the source queue with the console or `StartMessageMoveTask`. A message moved to a standard queue's DLQ keeps its original enqueue time, so a DLQ with the same retention as its source deletes messages early. Set `receipt-emails-dlq` to 14 days. Pub/Sub counts forwarded messages in `subscription/dead_letter_message_count`, and you redrive by reading the dead-letter subscription and republishing.

> [!WARNING]
> A DLQ nobody reads loses data slowly. Give each one an owner, an alert, and a redrive procedure that has been run at least once.

### 4.7 Detecting a poison record by delivery count

A **poison record** fails every time it is processed. Queues with per-message leases count deliveries for you: SQS reports `ApproximateReceiveCount` and moves the message after `maxReceiveCount`, and Pub/Sub forwards after 5 to 100 delivery attempts (the count is approximate and can reset).

A Kafka consumer group keeps no per-record count, because the only state is the committed offset. A record that crashes the process (an out-of-memory error on a huge payload, a panic in a decoder) is not committed, so the restarted consumer reads it and crashes again. Catch failures per record so one record cannot kill the process, and before processing, persist the offset being attempted; after N restarts on the same offset, write that record to the DLQ and move on. Share groups count deliveries per record ([Kafka Delivery Guarantees](../14-kafka/04-delivery-guarantees.md)).

## 5. Hot keys and noisy neighbours

### 5.1 Why more partitions do not help a serial key

![Lag per partition of dispatch-requests 20 minutes into the surge: partition 9 has 1,200 orders waiting and the other 11 are idle](assets/messaging-in-production/05-hot-zone-lag.svg)

Every `z-114` record has the key `z-114`, so the partitioner sends all of them to partition 9 ([Kafka Topics, Partitions, and the Log](../14-kafka/01-topics-partitions-and-the-log.md)). Growing the topic to 24 partitions moves `z-114` to some other partition, still one. Adding consumers leaves the extras idle. The limit comes from the rule that one zone is matched by one matcher at a time, which the partitioning enforces. Splitting the key across partitions with a random suffix would let two matchers assign the same courier. For stateless work, salting a hot key is fine ([Stream Processing](02-stream-processing.md) covers it for stream jobs).

### 5.2 Fixing the hot zone

Two fixes change how matching works:

- Smaller zones. Split `z-114` into three sub-zones, each a key with its own serial matcher, for 6 orders/s in total. Check that the new keys hash to different partitions. Couriers near a sub-zone border are candidates in two zones, so two matchers can pick the same courier; the assignment becomes a conditional write that reserves `c-1207` only if the courier is still free, and the loser matches again.
- Batch matching per zone per second. The matcher collects all `z-114` orders that arrived in the last second and assigns the batch in one run. If a run for three orders costs about the same 500 ms as a run for one, because finding candidate couriers and their travel times dominates, capacity no longer depends on the order rate, and a batch can assign couriers better than three separate runs. Each order waits up to 1 s more before matching starts.

### 5.3 Spillover per tenant

Other zones that hash to partition 9 wait behind `z-114`'s backlog although their own traffic is normal. That is a **noisy neighbour**: one tenant's load raises latency for tenants that share its resources. Spillover, described in the Builders' Library article, keeps the neighbours fast without fixing `z-114` itself:

![Matcher 9 checks a per-zone budget; z-114 orders beyond 1 per second go to a spillover partition that the same matcher reads only when the main partition is empty](assets/messaging-in-production/06-spillover.svg)

Matcher 9 keeps a token bucket per zone. Orders within budget are matched in arrival order. `z-114` orders beyond 1 per second go to partition 9 of `dispatch-requests.spillover`, and matcher 9 reads that partition only when the main one is empty. Other zones now wait only behind budgeted work. Because the same matcher reads both inputs, `z-114` orders are still matched one at a time, so the courier rule holds; they are matched slightly out of arrival order.

### 5.4 Tenancy, quotas, and fairness

A topic or queue per tenant isolates tenants and multiplies partitions, each with a cost ([Kafka Topics, Partitions, and the Log](../14-kafka/01-topics-partitions-and-the-log.md)); a topic per user is an anti-pattern (section 10). A shared topic is cheap and couples everyone. A common middle is a shared topic for the long tail and dedicated topics or partitions for the few largest tenants.

Kafka **quotas** cap a client by `client.id` or user: produce and fetch bytes per second, and the share of broker request time. A client over its quota gets delayed responses. A quota on the courier ingest's `client.id` stops the 1-second-ping release from shrinking every partition's retention in time (section 3.3), and a fetch quota on a backfill keeps it from starving live consumers (section 6.4).

SQS fair queues apply fairness inside one standard queue. The producer sets `MessageGroupId` to a tenant ID; when one tenant has many more in-flight messages than the others, SQS returns the other tenants' messages first. Consumers do not change, and on a standard queue the group ID does not order anything.

**Shuffle sharding** assigns each tenant to a small random subset of a fixed set of queues. AWS Lambda hashes each customer to a few of its queues and enqueues into the least loaded. With 8 queues and 2 per tenant there are 28 pairs, so a noisy tenant shares both of its queues with only about 1 in 28 other tenants. It suits work without per-key order, such as receipt emails; a `dispatch` zone must stay on one serial matcher.

## 6. Changing a running pipeline

### 6.1 Adding partitions

Growing `order-events` from 48 to 64 partitions moves 5 of the 6 sample keys: `o-58231` stays on 47, `o-58232` moves from 30 to 62, `o-58235` from 35 to 3, because the partition is the key's hash modulo the partition count. Three things break:

- Order across the change. `o-58232`'s earlier events are in partition 30, its later ones in 62. If 62's consumer is less behind, it applies `CourierAssigned` before 30's consumer applies `RestaurantAccepted`. The per-field merge protects `status-builder`; a consumer that applies events as a sequence applies them out of order.
- Records in new partitions skipped. A group still on the default `auto.offset.reset=latest` can skip records written to the new partitions before it discovers them ([Kafka Consumer Groups and Offsets](../14-kafka/03-consumer-groups-and-offsets.md)).
- Stream jobs. `analytics` keeps state per input partition, so a new count breaks its partition-to-state mapping, and the job needs a reset and rebuild.

The procedure:

1. Set `auto.offset.reset=earliest` on every group that reads the topic.
2. For each group, confirm it tolerates reordering, or plan a drain for it.
3. To drain, pause the outbox relay, wait until every group reaches zero lag on all 48 partitions, add the partitions, and resume the relay. `checkout` keeps accepting orders, because they wait in the outbox.
4. Expect a rebalance in every group, and rebuild `analytics`.

The alternative is a new topic with 64 partitions: the relay switches to it at one point, consumers finish the old topic, then read the new one from the start.

### 6.2 Consumer deploys and rebalances

A rolling deploy of 12 `notifications` pods changes group membership 12 times. Under the classic eager protocol each change stops every consumer in the group. Cooperative assignment, the KIP-848 protocol (`group.protocol=consumer`, GA in Kafka 4.0), and static membership with `group.instance.id` reduce or remove those stops ([Kafka Consumer Groups and Offsets](../14-kafka/03-consumer-groups-and-offsets.md)). The deploy itself should let in-flight pushes finish and commit when partitions are revoked.

Canary a consumer by running one pod of the new version in the group. It receives a few partitions of real traffic. Watch its error rate by event type and its DLQ rate, and roll back before the rest of the pods change. Records the canary fails go to the DLQ and can be redriven.

### 6.3 Replays and offset resets by timestamp

A `loyalty` bug awards zero points from 18:00 to 20:00 on 27 November. After the fix ships, stop every `loyalty` consumer (the tool requires the group to be inactive) and move its offsets back:

```text
kafka-consumer-groups.sh --bootstrap-server broker1:9092 --group loyalty --topic order-events \
  --reset-offsets --to-datetime 2026-11-27T18:00:00.000 --execute
```

The broker finds the first offset at or after that time in each partition through its time index. Everything after it is delivered again, including records `loyalty` handled correctly, so the award must be idempotent on `event_id`. Reset only the group that needs it; resetting `notifications` would push two hours of stale notifications, minus the ones the TTL drops.

Pub/Sub seeks a subscription to a timestamp, which replays acknowledged messages only if the topic retains messages or the subscription retains acknowledged ones; seeking also resets delivery-attempt counts. An SQS message is deleted when processed, so SQS cannot replay. If you may need replay, use a log or archive the messages elsewhere.

### 6.4 Backfills on a separate group

A new consumer that needs seven days of history starts as its own group at the earliest offset, so live groups are untouched. Seven days of `order-events` is about 112 M records. At a rate limit of 5,000 records/s the backfill takes 22,400 s, about 6.2 hours. Old records are read from disk instead of the page cache ([Kafka Topics, Partitions, and the Log](../14-kafka/01-topics-partitions-and-the-log.md)), which competes with live consumers' reads, so give the backfill's `client.id` a fetch quota: 5,000 records/s x 1 KB is 5 MB/s. When the backfill group reaches the end of the log, it keeps running as the live consumer. Rebuilding a derived view this way is covered in [Derived Data: Failure Modes and Repair](03-derived-data-failure-modes.md).

### 6.5 Migrating to another broker

DoorDash moved its task processing from RabbitMQ and Celery to Kafka without downtime. Its [Kafka Summit talk](https://www.slideshare.net/slideshow/doordash-using-kafka-to-replace-rabbitmq-and-eliminate-task-processing-outages/240237983) describes keeping the same task interface and wrapping Celery's task decorator so each submission could be routed to either system. Tasks moved as soon as the Celery features they used were ported, and RabbitMQ's task load fell 80% a week after the first release. Each task went to one broker at a time, and the old workers drained what was already in RabbitMQ.

Dual publishing is the other migration shape: the producer writes every event to both brokers, and consumers move one group at a time. A moving consumer starts on the new broker from a point slightly before it stopped on the old one and drops duplicates by `event_id`. Publishing to two brokers is a dual write ([Messaging and Streams](01-messaging-and-streams.md)), so both publishes should come from one outbox row, retried until each succeeds. Stop the old publish after the last group has moved.

Schema changes during a rollout follow the compatibility rules and deploy order in [Messaging and Streams](01-messaging-and-streams.md).

## 7. Multi-region

Region B runs a standby cluster fed by MirrorMaker 2 (MM2), which consumes from the active cluster and produces to the standby. The copy is asynchronous, so the standby is always behind.

![MirrorMaker 2 copies order-events partition 47 from cluster a to a.order-events in cluster b with different offsets; the checkpoint translates the notifications group's offset 3,905,000 to 312,401, so after failover 99 records repeat and 40 never arrived](assets/messaging-in-production/07-two-regions.svg)

### 7.1 Data lost on failover

Records that region A accepted but MM2 had not yet copied are missing from B. The recovery point objective (RPO) is therefore the mirror lag at the moment of failure; MM2 reports it per partition as `replication-latency-ms` and `record-age-ms`. In the figure, partition 47 is 40 records behind, 1.6 s at 25 records/s; the same lag on all 48 partitions leaves about 1,900 `order-events` records missing. They are lost if region A never returns, and they need reconciling if it does. Strategy for regional failover in general is in [Multi-Region and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md).

### 7.2 Active-passive, active-active, and topic names

MM2's default replication policy names a copied topic `{source}.{topic}`, so with cluster aliases `a` and `b`, region B holds `a.order-events`. In active-passive, only A takes writes. In active-active, both regions take writes and MM2 runs both flows; because a remote topic's name records its origin, MM2 does not copy `a.order-events` back to `a`, and no loop forms when both flows share one configuration. A policy that keeps topic names unchanged gives up that protection and suits one-way copies such as migrations.

Active-active brings back the multi-producer ordering problem across regions. If two regions write events for `o-58231`, its events sit in `order-events` and `a.order-events` in region B, and nothing orders one topic against the other. Give each key one writer: assign every order a home region, for example by the restaurant's city, and have all four producers write that order's events there. Failover moves the home.

| Shape | Writes | Consumers in B | Cost |
|---|---|---|---|
| Active-passive | Region A only | Idle until failover; offsets translated from A | Standby capacity sits unused; RPO is the mirror lag |
| Active-active, one writer per key | Both regions, each key in its home region | Consume local and remote topics | Routing by home region; failover moves homes |

### 7.3 Where consumers resume

Offsets in `a.order-events` do not equal those in `order-events`: the copy began at a different point, and retries or transaction markers make the numbering drift. MM2 records the mapping. At least every 100 records (`offset.lag.max`), it writes an offset-sync, for example upstream 3,904,900 = downstream 312,400. Every 60 seconds, it reads each group's committed offsets in A and writes a checkpoint to `a.checkpoints.internal` in B, translating each offset to just after the last offset-sync at or before it. The `notifications` group committed 3,905,000 in A, and the checkpoint says 312,401.

After failover, `notifications` in B starts at 312,401 and repeats 99 records it had already handled. The Kafka docs give the expected repeat count as the partition count times `offset.lag.max`, about 48 x 100 = 4,800 records for `order-events`. The checkpoint can also be up to 60 seconds older than A's last commit. `sync.group.offsets.enabled` (off by default) writes translated offsets into B's `__consumer_offsets` every 60 seconds, so a group can start there without reading checkpoints, at the cost of up to another minute. Each minute at peak is up to 72,000 more records per group.

`notifications` therefore needs its record of sent pushes, keyed by `event_id`, readable in region B. Without it, failover resends a minute or two of pushes, about 36,000 per minute at peak.

Cluster Linking, part of Confluent Server and Confluent Cloud and not Apache Kafka, copies a topic with identical offsets, so a committed offset means the same record in both clusters and needs no translation. The copy is still asynchronous, so the RPO question stays the same. A standby group's committed offsets can also expire while it has no members ([Kafka Consumer Groups and Offsets](../14-kafka/03-consumer-groups-and-offsets.md)).

## 8. Observing an async system

### 8.1 End-to-end latency and freshness

Each consumer records now minus `occurred_at` for every record it finishes, as a histogram per event type. That number covers the outbox relay, the broker, the group's lag, and the processing itself. The gap between `occurred_at` and the Kafka record timestamp, which the producer sets when it sends, isolates the relay's delay. Host clocks synchronised by NTP differ by milliseconds, small next to these delays.

A freshness SLO states the user's view as a target over a window, for example "99% of `CourierArriving` pushes are sent within 30 s of `occurred_at`" and "the order page shows a status at most 10 s old for 99.9% of reads". The first is measured by `notifications`; the second by `order-tracking`, from the newest `occurred_at` it has applied.

### 8.2 Following one order through the pipeline

Every record carries `traceparent` (W3C Trace Context) as a header. The producer writes its current trace ID and span ID there, and the consumer starts its span from it, so one trace shows `checkout`, the relay, `order-events`, `dispatch`, `dispatch-requests`, and matcher 9 for `o-58231`. The record key `order_id` is the **correlation ID** that groups all of an order's events in logs and queries. A **causation ID** names the event that caused this one. The shared envelope has no such field, so causation lives in the trace; if you need it in the data, add `causation_id` holding the triggering event's `event_id`, such as `o-58231:RestaurantAccepted:1` on the matching request it produced.

### 8.3 Failures and the signals that show them

| Failure | Signal | Alert on |
|---|---|---|
| Consumer falling behind | Time lag per partition per group | Worst partition above the freshness target |
| Records deleted unread | Retention in time per partition against the worst group's lag | Lag above half the retention in time |
| Poison record or bad deploy | Consumer error rate by event type and producer version; DLQ depth and age of its oldest record | Error-rate step after a release; DLQ depth above zero for `dispatch` and `payments` |
| Stuck partition | Committed offset unchanged while the log-end offset grows | No commit progress for N minutes |
| Broker durability | Under-min-ISR partitions; produce errors by error code | Any partition under `min.insync.replicas` |
| Rebalance storm | Rebalance rate and duration per group | More than a few per hour outside deploys |
| Producer pressure | `send()` latency, buffer exhaustion, outbox table size and age | Outbox age above a minute |
| Mirror lag | MM2 `replication-latency-ms` per partition | Above the RPO the business accepted |
| Dependency outage | Breaker state per dependency | Breaker open |

## 9. Data lifecycle

Retention sets both cost and exposure. `order-events` keeps 336 GB on disk for 7 days, and tiered storage can move older segments to object storage. A record can outlive `retention.ms` by up to a segment's time span, because the broker deletes whole segments ([Kafka Topics, Partitions, and the Log](../14-kafka/01-topics-partitions-and-the-log.md)). Count that span in any deletion promise.

Event-carried state copies personal data into every consumer that stores it. If `OrderPlaced` carries the delivery address and phone number, copies end up in each consumer's database, the retry topics and DLQs, the mirror in region B, tiered storage, and any data lake fed from the topic. An erasure request under GDPR ([Articles 12 and 17](https://eur-lex.europa.eu/eli/reg/2016/679/oj)) must be carried out without undue delay, and the controller has a month to respond, so each copy needs a deletion path:

- Short retention on the raw log, with current state in a compacted topic. Raw events age out after retention plus a segment's span, and the compacted topic is where deletion is explicit.
- Tombstones on compacted topics. A record with key `o-58231` and a null value tells the cleaner to drop older values for that key in `order-status`. The cleaner never touches the active segment, so a value waits until its segment rolls; the 4.4 docs state that a compacted topic rolls at the smaller of `segment.ms` and `max.compaction.lag.ms`, so setting the latter to a day bounds the wait. The tombstone stays for `delete.retention.ms` (1 day by default) so consumers see the delete. Mechanism in [Kafka Topics, Partitions, and the Log](../14-kafka/01-topics-partitions-and-the-log.md).
- Crypto-shredding. Encrypt personal fields with a per-customer key held in a key service, and delete the key on erasure. Every copy, including the mirror and backups, becomes unreadable at once. Consumers that decrypted and stored plaintext still hold it and must delete it themselves on a `CustomerErased` event, and every consumer now depends on the key service, so cache keys and plan for its outage.

Keep personal data out of keys and headers. Keys appear in logs, metrics, partition assignment, and compaction, and an erasure cannot rewrite them.

## 10. Anti-patterns

| Pattern | What goes wrong | Instead |
|---|---|---|
| A queue used to broadcast | Each message goes to one consumer, so the second service gets half the events | A topic or log with one subscription or group per service |
| A topic used to share work across many workers | Parallelism stops at the partition count; one slow record stalls its partition | A queue, a share group, or a key-ordered pool |
| Request-reply over a broker on a user-facing path | The user waits on two queue hops and a consumer's lag | A synchronous call with a timeout |
| A command disguised as an event (`SendPushRequested`) | Many consumers can act on what one owner should do, and nobody owns failures | A command on a queue with one owner; events state facts |
| A topic per user or per order | Millions of partitions, each costing broker memory and failover time | Shared topics keyed by the ID |
| Thousands of partitions "for later" | Broker memory, open files, slower elections, longer end-to-end latency | Size from consumer rates with headroom for growth (section 1) |
| Auto-commit before processing | A crash after the commit loses the record | Commit after processing, or in the same transaction |
| Infinite in-place retry | One poison record stops its partition forever | Bounded retries, then a retry topic or DLQ (section 4) |
| A DLQ nobody reads | Records fail quietly until someone notices missing work | An owner, an alert, a tested redrive (section 4.6) |
| An unbounded queue hiding overload | Latency grows without limit; work goes stale | Alert on age, shed or drop stale work (section 2) |
| Large payloads in records | Batches and replication slow down; limits reject them | Store the payload in object storage and send its key |
| A consumer making slow synchronous calls with no bound | The poll interval expires, rebalances follow, the backlog grows | Timeouts, a breaker, and a bounded in-flight pool |
| Producers and consumers sharing a database | Schema changes and load couple the services the broker was meant to separate | Each service owns its store; events carry what consumers need |
| A log used as a queryable database | No secondary indexes or ad hoc queries; reads scan partitions | Materialize a view into a database |
| Events used for read-your-writes | The user's next read races the consumer's lag | Read from the source, or wait for the version written |
| No schema contract | One producer release breaks every consumer that cannot parse it (v5.2 tablets broke `notifications`) | A schema registry with compatibility checks at the producer |
| Dual writes to a database and a broker | One write succeeds and the other fails | Outbox or CDC, as in [Messaging and Streams](01-messaging-and-streams.md) |
| Ordering by timestamp, or order assumed across topics | Clocks and topics do not order events | Per-key order in one topic and a per-field merge, as in [Messaging and Streams](01-messaging-and-streams.md) |

## 11. Incidents

### Lag on one partition only

`dispatch-requests` partition 9 shows 1,200 orders of lag at 21:20. The other 11 partitions are near zero, and the group has all its members.

<details><summary>What to check, and the fix</summary>Check whether partition 9's committed offset is still moving. Here it advances at 2 orders/s while z-114 sends 3/s: a hot key on a serial consumer (sections 2.1 and 5). If the offset had stopped, the matcher would be stuck on one record, a poison record or a hung call (section 4.7). For the hot key, adding partitions or consumers does nothing. Split the zone or batch its matching, and use spillover so other zones on partition 9 stop waiting.</details>

### The DLQ fills after a deploy

`order-events.notifications.dlq` receives about 40 records a minute starting at 18:35. Every record is a `RestaurantAccepted` with a decode error. No `notifications` deploy happened today.

<details><summary>What to check, and the fix</summary>Group the DLQ records by producer and app version. All come from tablet app v5.2, released at 18:30 just before the dinner peak, which sends prep_minutes as a string; restaurant relays it without schema validation. Classify it as a bad producer release (section 4.1): keep routing to the DLQ so partitions move, ask the tablet team to roll back, make the consumer accept both forms, and redrive. The redriven pushes will be past their 10-minute TTL and skipped, which is correct for pushes.</details>

### Duplicate captures after a rebalance

A consumer that misses `max.poll.interval.ms` during a slow processor call loses its partitions, and the new owner repeats every capture since the last commit ([Kafka Consumer Groups and Offsets](../14-kafka/03-consumer-groups-and-offsets.md)). Kafka's exactly-once stops at the card processor, so the capture needs an idempotency key ([Kafka Delivery Guarantees](../14-kafka/04-delivery-guarantees.md)).

### A backlog that takes five hours to drain

After a 20-minute card-processor outage, the `payments` lag dashboard estimates five hours to catch up.

<details><summary>What to check, and the fix</summary>Count consumers. The group runs 8, sized for peak traffic alone: 8 x 20/s = 160/s against 150/s live leaves 10/s for the 180,000 queued captures, 18,000 s. Scale to 24 (or up to 48, the partition count) for a 545-second drain, and keep catch-up headroom in the autoscaler's minimum during peak hours (section 1.5).</details>

### A replay overloads the database

An engineer resets `loyalty` to 18:00 to fix a points bug. Within a minute, the loyalty database's p99 read latency goes from 5 ms to 900 ms, and the customer app's points page times out.

<details><summary>What to check, and the fix</summary>All 48 loyalty consumers are replaying as fast as Kafka returns records, and every record is a database write. Cap the replay with a token bucket sized to the database's spare capacity (section 3.5), or run the replay as a separate group with its own rate limit while the live group continues (section 6.4).</details>

### Records deleted unread after a traffic spike

`analytics` heatmaps for 19:00 to 19:30 have holes. Its logs show offset resets on `courier-locations` partitions at about 20:35. The courier app shipped a release at 19:00.

<details><summary>What to check, and the fix</summary>Compare each partition's retention in time with the group's lag. The release pings every second, so 20 GB of retention.bytes holds 1.7 hours, and analytics, 2 hours behind, fell off the end about 93 minutes after the release (section 3.3). Raise retention.bytes if disk allows, roll back the ping interval, put a produce quota on the courier ingest, and alert on lag against retention in time.</details>

### Consumer pods in a restart loop while lag climbs

Two `notifications` pods restart every few minutes. Lag climbs on partitions 12 and 31, and the restarts began after a large `Delivered` record arrived.

<details><summary>What to check, and the fix</summary>Check the crash logs for the partition and offset being processed. Both pods die on the same offset, which is not committed, so each restart reads the poison record again (section 4.7). Catch errors per record, persist the offset being attempted, and after N crashes on one offset send it to the DLQ and continue. If no offset repeats, check whether the liveness probe kills pods while a long catch-up batch keeps the poll loop busy.</details>

## 12. Interview use

- Size from the consumers: "Peak matching traffic is 600/s at 50/s per consumer, so 12 consumers; times 3 for catch-up is 36, and I'd take 48 partitions because adding them later moves keys."
- Give the drain arithmetic for an outage: backlog over capacity minus live rate. "Twenty minutes of captures is 180,000; 24 consumers net 330/s, so about 9 minutes."
- Classify failures before choosing a retry design: bad release, bad data for one key, dependency outage. Say that a dependency outage pauses the consumer and never fills the DLQ.
- Alert on time lag per partition and on lag against retention in time. Say why offset lag misleads.
- For a hot key on a serial consumer, say that partitions do not help and change the work: smaller keys, batching, or spillover for the neighbours.
- For multi-region, state the RPO as mirror lag, give each key one writer, and say where consumers resume and how many records repeat.

## 13. Recall drill

<details><summary>1. Why does a group with exactly enough consumers for peak traffic never drain a backlog?</summary>Its capacity equals the live arrival rate, so the net drain rate is zero. Drain time is backlog divided by (capacity minus live rate).</details>

<details><summary>2. After the 20-minute push outage, which pushes are still valid when the breaker closes, and why does the drain take 191 s instead of 400 s?</summary>Only Delivered (60-minute TTL); the oldest record is 20 minutes old. Expired records are skipped without a push, so in the first 40 s the group reads 16 s of records per second, and it never pushes the 377,000 expired records.</details>

<details><summary>3. Why alert on time lag instead of offset lag?</summary>The user feels time lag, and the same offset lag is seconds on a busy partition and hours on a quiet one.</details>

<details><summary>4. courier-locations quadruples. When does analytics, 2 hours behind, start losing records?</summary>About 93 minutes after the release, when retention in time (24,000 - 3τ seconds) falls below 7,200 s. It settles at 1.7 hours.</details>

<details><summary>5. Why must an SQS consumer stop receiving during a dependency outage?</summary>Each failed receive counts toward maxReceiveCount. With a 60 s visibility timeout and maxReceiveCount=5, every message reaches the DLQ after about 5 minutes of failing receives.</details>

<details><summary>6. Which notifications pushes can the retry-10m topic still deliver?</summary>Only Delivered. CourierArriving (2 minutes) and RestaurantAccepted or CourierAssigned (10 minutes) are past their TTL by the time they leave it.</details>

<details><summary>7. Why does growing dispatch-requests to 24 partitions not help z-114?</summary>Every z-114 record has the same key, so it hashes to one partition and one serial matcher. Split the zone, batch matching, or use spillover to protect other zones.</details>

<details><summary>8. What two hazards does adding partitions to order-events create for consumers?</summary>Keys move, so an order's later events can be applied before earlier ones in the old partition; and groups with auto.offset.reset=latest can skip records written to the new partitions before they discover them (metadata refresh every 5 minutes by default).</details>

<details><summary>9. After an MM2 failover, about how many order-events records does each group repeat from offset-sync spacing alone?</summary>Partition count x offset.lag.max = 48 x 100 = 4,800, plus up to a checkpoint interval (60 s) of commits.</details>

<details><summary>10. What must notifications have in region B so that failover does not resend pushes?</summary>Its record of sent pushes keyed by event_id. Without it, the repeated records after offset translation, up to a minute or two of traffic, are pushed again.</details>

## 14. Related notes

- [Messaging and Streams](01-messaging-and-streams.md): broker families, ordering, delivery semantics, event design, and the outbox choice.
- [Kafka Topics, Partitions, and the Log](../14-kafka/01-topics-partitions-and-the-log.md): key hashing, segments, retention, compaction, and the cost of a partition.
- [Kafka Replication and Failover](../14-kafka/02-replication-and-failover.md): ISR, `acks`, follower fetching, and adding a broker.
- [Kafka Consumer Groups and Offsets](../14-kafka/03-consumer-groups-and-offsets.md): commits, lag measurement, rebalancing, and key-ordered pools.
- [Kafka Delivery Guarantees](../14-kafka/04-delivery-guarantees.md): transactions, the retry-topic chain on Kafka, and share groups.
- [Derived Data: Failure Modes and Repair](03-derived-data-failure-modes.md): drift, reconciliation, and backfilling a read model.
- [Stream Processing](02-stream-processing.md): state per partition and hot keys in stream jobs.
- [Distributed Transactions](../06-consistency/03-distributed-transactions.md): outbox and inbox mechanics.
- [Idempotency Across External Effects](../06-consistency/06-idempotency-for-external-effects.md): idempotency keys for the card processor and push provider.
- [Multi-Region and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md): regional failover strategy.
- [Notification System](../10-problems/10-notification-system.md): provider failover and per-channel isolation as a design problem.

Sources: AWS Builders' Library on [queue backlogs](https://builder.aws.com/content/3EuRcgkTP1MI0c7zM8W6HL3WIqA/avoiding-insurmountable-queue-backlogs) and [timeouts, retries, and backoff with jitter](https://builder.aws.com/content/3EumjoZascWd1oZiEgL8ORlv3qE/timeouts-retries-and-backoff-with-jitter); Google SRE book, [Handling Overload](https://sre.google/sre-book/handling-overload/); Uber, [Building Reliable Reprocessing and Dead Letter Queues with Apache Kafka](https://www.uber.com/blog/reliable-reprocessing/) (2018); DoorDash, [Kafka Summit 2020 talk](https://www.slideshare.net/slideshow/doordash-using-kafka-to-replace-rabbitmq-and-eliminate-task-processing-outages/240237983); Apache Kafka 4.4 docs for [geo-replication](https://kafka.apache.org/44/operations/geo-replication-cross-cluster-data-mirroring/), [MirrorMaker configs](https://kafka.apache.org/44/configuration/mirrormaker-configs/), [producer](https://kafka.apache.org/44/configuration/producer-configs/), [consumer](https://kafka.apache.org/44/configuration/consumer-configs/), and [topic](https://kafka.apache.org/44/configuration/topic-configs/) configs, [Streams defaults](https://kafka.apache.org/44/streams/developer-guide/config-streams/), and [operations](https://kafka.apache.org/44/operations/basic-kafka-operations/); Amazon SQS docs for [message quotas](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/quotas-messages.html), [queue quotas](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/quotas-queues.html), [dead-letter queues](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-dead-letter-queues.html), and [fair queues](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-fair-queues.html); Google Cloud Pub/Sub docs for [subscription properties](https://docs.cloud.google.com/pubsub/docs/subscription-properties), [dead-letter topics](https://docs.cloud.google.com/pubsub/docs/handling-failures), [replay](https://docs.cloud.google.com/pubsub/docs/replay-overview), and [monitoring](https://docs.cloud.google.com/pubsub/docs/monitoring); Confluent docs for [Cluster Linking](https://docs.confluent.io/platform/current/multi-dc-deployments/cluster-linking/index.html); KEDA [Apache Kafka scaler](https://keda.sh/docs/2.18/scalers/apache-kafka/); AWS [EC2 data transfer pricing](https://aws.amazon.com/ec2/pricing/on-demand/).
