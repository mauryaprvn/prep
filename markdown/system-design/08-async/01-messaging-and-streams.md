# Messaging and Streams

## 1. A push timeout after checkout commits

When the customer places order `o-58231`, `checkout` authorizes the card and commits the order to Postgres as `PENDING_RESTAURANT`. It calls `restaurant`, which forwards the order to the kitchen tablet. The first version then waits for `notifications` to send a confirmation push before answering the app. This time the push call times out.

The app sees a checkout error. The order row and the card authorization still exist, and the kitchen already has the order on its tablet. The restaurant can accept it while the customer is deciding whether to try again. If the app retries, `checkout` needs a stable request ID so it can return the existing order instead of creating another one. [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md) shows how to store and reuse that ID.

The first version ran the calls in sequence and waited for each reply. Checkout needed the card approval before saving the order. Waiting for `restaurant` let checkout report a failed tablet handoff right away. The handler sent the placement push as its last step and waited for that result too.

### What the checkout response promises

A successful checkout returns the order ID and `PENDING_RESTAURANT`. The customer sees "Order saved. Waiting for the restaurant." The authorization stays on the request because this product wants to show a card decline immediately. An authorization timeout can leave the outcome unknown, so a retry uses the same payment operation ID and checks the outcome before starting another authorization. [Idempotency Across External Effects](../06-consistency/06-idempotency-for-external-effects.md) traces a lost authorization reply.

With that response, checkout can return after saving the order and let a worker send it to the tablet. The kitchen can accept it later. The push confirmation adds nothing the response doesn't already show. If checkout still needs the tablet handoff and push results before it responds, it can start both calls together after the order commits. Both calls use the saved order.

### How long the request occupies a worker

Assume 150 orders arrive per second at dinner peak, calls run in sequence, and each active request occupies one worker thread. **Little's law** relates the average number of active requests to completion rate and time in service. In steady state the completion rate matches arrivals:

```text
requests in service = completion rate x time in service

healthy:   300 ms authorize + 5 ms commit + 50 ms restaurant + 40 ms push = 395 ms
           150/s x 0.395 s = about 59 threads occupied
```

[Back-of-the-Envelope Estimation](../00-estimation/01-back-of-the-envelope-estimation.md) derives the relationship.

![Checkout's serial calls take 395 ms and occupy about 59 threads at 150 orders per second. A 2 s push timeout brings service time to 2,355 ms, so carrying that arrival rate would require about 353 threads against 256 available.](assets/messaging-and-streams/01-sync-chain.svg)

With the push call stuck until its 2 s deadline, each request occupies a thread for 305 + 50 + 2,000 = 2,355 ms. Carrying 150 requests/s would require 150 x 2.355, about 353 threads. Checkout has 256 across eight pods with 32 threads each. Turning the law around, a full pool completes 256 / 2.355 s, about 109 requests/s, including error responses. About 41 arrivals/s cannot start service at that rate. They queue, get rejected, or run out of time depending on admission and deadlines. Health checks can also fail if they need the same saturated worker pool.

Running the handoff and push in parallel reduces the healthy estimate to `305 ms + max(50 ms, 40 ms) = 355 ms`. At the 2 s push deadline it still takes about 2.305 s and the same pool handles about 111 completions/s. Running the calls in parallel saves the shorter wait. The response still depends on the slow call, and the order is already committed if that call fails.

## 2. Saving the work before returning

### Timeouts and work in memory

A shorter timeout limits the time a request holds a thread. A **circuit breaker** skips calls that keep failing, so they can fail fast. The app can show the saved order when a confirmation push fails. If the kitchen handoff is still a synchronous call, checkout needs somewhere durable to record an unsuccessful attempt so another process can finish the work later.

Checkout can save the order, respond to the app, and let a background thread send it to the restaurant. If checkout crashes before the send, Postgres still has `o-58231`. The job was in memory and is gone.

### Claiming a job from Postgres

Checkout already has a transaction that inserts the order. Add one row to a `jobs` table in that transaction for the kitchen handoff. The committed order is the source of truth for placement. The job says which work a worker still owes. Checkout can return the order ID when both rows commit. If the transaction rolls back, neither row is visible.

![In the first lane checkout commits only the order, then crashes before its background thread sends it. In the second lane the order and kitchen job commit together. After a checkout crash, a worker claims the saved job and sends the order to the tablet.](assets/messaging-and-streams/10-durable-handoff.svg)

Run the same crash again, this time after the two rows commit. A worker finds the job and sends order `o-58231` to the restaurant. The restaurant can store one tablet order per `order_id`, so resending the handoff finds the same record. If the app missed the HTTP response, it can use the same checkout request ID to recover the order ID and current status.

The worker starts a short transaction to claim a job. It locks the row, writes a deadline to `locked_until`, and commits. Commit releases the row lock. The saved deadline gives the worker a 60-second **lease** to call the restaurant. Other workers see the deadline and leave that job alone while the lease is active.

> [!NOTE]
> `FOR UPDATE` locks the selected row until the transaction ends. If worker A has locked job 17, `SKIP LOCKED` lets worker B try job 18 instead of waiting. When B starts another claim after A commits, it skips job 17 while the saved lease is active. [Derived Data: claiming outbox rows](03-derived-data-failure-modes.md#beat-2-the-outbox-publisher-that-still-fails) shows the same claim-and-commit pattern for publishing to Kafka.

```sql
-- Checkout inserts this job in the order transaction.
INSERT INTO jobs (kind, order_id, run_at)
VALUES ('send-to-restaurant', 'o-58231', now());

-- Begin the worker's claim transaction. attempts starts at zero.
WITH next_job AS (
    -- Look for an unfinished handoff whose scheduled time has arrived.
    SELECT id
    FROM jobs
    WHERE kind = 'send-to-restaurant'
      AND done_at IS NULL
      AND run_at <= now()
      -- New jobs have no lease. An expired lease lets a worker retry the job.
      AND (locked_until IS NULL OR locked_until <= now())
    ORDER BY run_at, id
    LIMIT 1
    -- Lock the chosen row. Skip any row another transaction already locked.
    FOR UPDATE SKIP LOCKED
)
-- Save a deadline and a fresh claim number on the locked job.
UPDATE jobs AS job
SET locked_until = now() + interval '60 seconds',
    attempts = job.attempts + 1
FROM next_job
WHERE job.id = next_job.id
RETURNING job.id, job.order_id, job.attempts AS claim_attempt;

-- Commit the claim, then call the restaurant outside the transaction.
-- After the restaurant confirms receipt, finish the job in a new transaction.
UPDATE jobs
SET done_at = now()
WHERE id = $1              -- id returned by the claim
  AND attempts = $2        -- claim_attempt returned by the claim
  AND done_at IS NULL
  AND locked_until > now(); -- finish only while this attempt holds the lease
```

If worker A crashes, its lease expires and worker B can claim the job with a higher `claim_attempt`. If A is merely slow and tries to mark the job done after B claims it, A's completion updates zero rows. The claim number protects the job row. The stable `order_id` protects the restaurant's work when both attempts reach it. The job completes when the restaurant service confirms the handoff. A later restaurant acceptance still has its own deadline.

A worker that encounters a retryable failure can update `run_at` and clear the lease using the same completion guards. Alert on the age of the oldest unfinished handoff so a successful checkout response doesn't hide orders waiting too long. [PostgreSQL locking clause](https://www.postgresql.org/docs/current/sql-select.html#SQL-FOR-UPDATE-SHARE)

For one known worker, a table can be enough. At this peak, one job per order means 150 inserts and about 300 updates per second when each job needs one claim and one completion. The load is in the same database that serves checkout and grows with polling, retries, and cleanup. Those are measurements to check before adding more kinds of work to the table.

### Publishing order facts for independent readers

The kitchen job asks one owner to do work. The platform also wants to record facts that several services can use. When the restaurant accepts an order, dispatch starts matching a courier. Notifications sends a push and order tracking shows the new status. Later, delivery triggers payment capture and loyalty. The tracking team also wants to rebuild its view by reading past facts.

A **message broker** stores messages from **producers** and delivers them to **consumers**. A **topic** is a named destination for those messages. Checkout writes the order row and a second row containing the `OrderPlaced` event in one Postgres transaction. That second row is an **outbox row**, a durable instruction to publish the event. An outbox relay reads the row after commit and sends it to the `order-events` topic. This replaces the kitchen job in the shared event design. The restaurant consumer now starts the handoff when it reads `OrderPlaced`.

Checkout can answer as soon as the database commits, around 305 ms if authorization takes 300 ms and the order-plus-outbox write takes 5 ms. At 150 orders/s that is about 46 active requests in the same model. If the broker is down, the committed outbox row waits for the relay. A broker outage can still delay the kitchen and eventually exhaust the space or time available for pending work. Section 8 shows what the relay retries and how to recover.

The mature design keeps the in-app placement confirmation and uses push for later order updates. It drops the redundant placement push. The trigger for loyalty stays the same. `loyalty` awards points on `Delivered`.

| What can vary independently | What the system has to handle |
|---|---|
| A consumer can be down while checkout continues to accept orders. | The work waits. Measure the age of the oldest pending order against the restaurant acceptance deadline. |
| Consumers can process at different rates. | A consumer that falls behind needs extra capacity to catch up within retention. [Messaging in Production](04-messaging-in-production.md) works through the math. |
| An analytics reader can join without a checkout release. | The event becomes a shared contract. Producers and consumers need a compatible way to change it (section 7). |

## 3. Three broker families

A consumer finishes handling `OrderPlaced` for `o-58231`. Its **acknowledgement**, or **ack**, tells the broker about that delivery. The acknowledgement a producer receives after publishing is a different message, going from broker to producer. Follow the consumer ack in the three rows below and see what another worker or reader can still receive.

![Three OrderPlaced messages in a queue, an append-only log, and a topic with per-subscription acks, before and after one consumer acknowledges o-58231.](assets/messaging-and-streams/02-three-families.svg)

### Queues that delete on ack

The first row shows a queue with workers A and B. A has `o-58231`, B has `o-58250`, and `o-58297` is ready. When A finishes and acknowledges its job, the queue removes that job. B continues with its own job. The workers are **competing consumers** because they share the queue and each job goes to one of them at a time, subject to redelivery on failure.

An SQS worker sends a delete request when it finishes. A RabbitMQ worker sends an acknowledgement.

### Logs

The middle row shows `order-events`, the Kafka topic that holds the platform's order events. Kafka shards the topic into 48 **partitions** so it can spread storage and traffic across brokers. Each partition is its own append-only log. An **offset** is a position in one partition. The figure shows three records from partition 47.

A **consumer group** is a named reader. Its workers divide the topic's partitions among themselves. The `restaurant` group reads `order-events` to send new orders to the tablet. The separate `status-builder` group reads the same topic to build the tracking view. Each group commits its own position for each partition.

In the figure, both groups start at offset `3841600` in partition 47. When `restaurant` finishes handling `OrderPlaced` for `o-58231`, it commits `3841601`, the position it wants to resume from. `status-builder` is still at `3841600` and can read the same record. Kafka keeps the record until retention removes it, so a group can also go back and read it again during that time.

The producer sets the record's key to the `order_id`. In this setup, producers use the same hash and key encoding, and the topic has 48 partitions. The hash of `o-58231` selects partition 47, so both `OrderPlaced` and the later `RestaurantAccepted` for that order are appended there. Other keys can select partition 47 too. The figure shows `o-58250` and `o-58297` among the other orders in the same partition. [Kafka Topics, Partitions, and the Log](../14-kafka/01-topics-partitions-and-the-log.md#choosing-a-partition) walks through how the producer picks the partition.

The platform's peak estimate is 1,200 order events/s across 48 partitions. With evenly distributed traffic, that's about 25 records/s per partition.

### Topics with per-subscription acks

The last row shows a topic with two **subscriptions**, each with its own delivery state. When `restaurant-sub` acknowledges `o-58231`, the same message remains unacknowledged for `notifications-sub`. The broker tracks the message individually for each subscription, so acknowledging one message can leave earlier messages outstanding.

Google Pub/Sub supports this delivery model. Replay depends on retained data and the subscription's ack state. A timestamp seek can replay previously acknowledged messages if topic retention or retention of acknowledged messages is configured. A snapshot saves a subscription's ack state for a later seek. [Pub/Sub replay](https://docs.cloud.google.com/pubsub/docs/replay-overview)

### Where log records live and how they are copied

Kafka stores a partition as segment files. The leader appends to the active segment, and age or size retention can delete entire old segments. **Compaction** removes superseded values for a key over time. Recent segments can still contain multiple values for the same key. The `order-status` topic uses compaction and 30-day age retention. About 60 million live keys at 300 bytes each account for roughly 18 GB before replication and segment overhead.

Sequential appends keep the newest bytes in the operating system's page cache. Several consumer groups can read that cached data. A replay of older segments can require disk reads when the data has left cache. [Kafka Topics, Partitions, and the Log](../14-kafka/01-topics-partitions-and-the-log.md) covers segments, indexes, compaction, and tiered storage.

Each `order-events` partition has three replicas in three zones. The producer sends with `acks=all`, which waits for every in-sync replica, and `min.insync.replicas=2` makes the leader reject a write that fewer than two replicas would hold. `courier-locations` uses `acks=1`, because a lost ping is replaced 4 s later; that setting also turns off the idempotent producer. [Kafka Replication and Failover](../14-kafka/02-replication-and-failover.md) covers in-sync replicas, leader election, and what each setting can lose.

### Broker comparison reference

| Broker | When to use it | How readers track progress | Ordering scope | Replay |
|---|---|---|---|---|
| Apache Kafka | Several services read the same events, or a reader needs to rebuild a view | Each consumer group commits a position per partition | One partition | Seek within retention |
| RabbitMQ | Workers need routed jobs, with options such as retries and priority | Acknowledge each queue delivery. Stream readers track offsets. | One queue or stream. Priority and redelivery can change queue delivery order. | Streams replay retained records. Queues remove acknowledged jobs. |
| Amazon SQS | A worker needs a managed job queue with independent retries | Delete each completed job | FIFO queues order within a message group. Standard queues offer best-effort order. | Completed jobs leave the queue. |
| Google Cloud Pub/Sub | Several subscribers need the same event and acknowledge independently | Acknowledge each message per subscription | One ordering key when enabled and published in one region | Seek using retained messages or a snapshot |
| Amazon Kinesis Data Streams | AWS workloads need a managed stream for ingestion and replay | Consumers checkpoint per shard | One shard. The producer must preserve write order. | Read records still in retention |

## 4. Delivering messages to consumers

### Push and pull

With **push**, the broker initiates delivery to a registered consumer. A RabbitMQ queue delivers to a consumer that has subscribed. A Pub/Sub push subscription sends an HTTP request to the subscriber. The next section uses RabbitMQ as a variant of the Kafka path to show how a broker limits outstanding deliveries.

With **pull**, the consumer asks for records. A Kafka client fetches from a position in its assigned partitions. An SQS client calls `ReceiveMessage`. If the queue is empty, SQS long polling can keep the receive request open for up to 20 seconds so the client can wait for a message without repeatedly asking.

Both models need flow control. A broker can limit how many deliveries a subscriber has outstanding, and a pulling client can limit what it fetches or gives to its application.

### Flow control and prefetch

![Push with a prefetch window of 3, where the broker sends only while fewer than 3 messages are unacked, against pull, where the consumer fetches a batch from an offset when it has room](assets/messaging-and-streams/03-push-pull.svg)

In the top lane, `notifications` reads from a RabbitMQ queue. **Prefetch** caps unacknowledged deliveries for the consumer. With a limit of 3, RabbitMQ sends `o-58231`, `o-58232`, and `o-58233`. The worker is processing the first and has the other two buffered. When it acknowledges the first, RabbitMQ can send `o-58234`. [RabbitMQ consumer prefetch](https://www.rabbitmq.com/docs/consumer-prefetch)

Assume the worker sends one app notification at a time, the push provider takes 20 ms, and the broker round trip takes 2 ms. With prefetch 1, the worker spends about 22 ms per delivery, so it handles about 45/s. With the next delivery buffered, it can start immediately after the current push and reach about 50/s. A larger buffer can leave work waiting on one worker while another is idle, and a crash can make every unacknowledged delivery eligible for redelivery.

In the bottom lane, the Kafka client fetches records starting at offset 3867423 of partition 47 and buffers them. The application asks for records with `poll()`, which can return some of that buffered data. `max.poll.records` limits how many records one poll returns across assigned partitions. The Kafka client uses separate byte-based limits for broker fetches. Reading a record leaves it on the broker for the other groups. [Kafka consumer configuration](https://kafka.apache.org/44/configuration/consumer-configs/)

Pub/Sub's pull libraries can limit outstanding messages or bytes. Pub/Sub push subscriptions adjust the number of concurrent delivery requests as the endpoint succeeds or fails. [Pub/Sub flow control](https://docs.cloud.google.com/pubsub/docs/flow-control) [Pub/Sub push delivery](https://docs.cloud.google.com/pubsub/docs/push)

### Per-message leases and cumulative offsets

Flow control limits how much work a consumer can take at once. If the consumer stops with work still outstanding, the broker's record of progress determines what gets delivered again.

![SQS makes the unfinished receipt job available when its lease expires. Kafka resumes from the group's saved position and may read later records again, including ones that already finished.](assets/messaging-and-streams/04-lease-vs-offset.svg)

#### SQS keeps a lease for each job

When a worker receives a job from `receipt-emails`, SQS hides it for a while. This is the job's **lease**, called the **visibility timeout** in SQS. The worker sends the receipt and deletes the job. If it stops before deleting the job, another worker can receive it after the lease expires. Other receipt jobs can still be delivered.

In [Workflow Engine as a Service](../10-problems/11-workflow-engine-as-a-service.md), a worker also polls a queue and gets a lease for one task. If the lease expires, the engine can give the task to another worker. On completion, the engine records the result in workflow history and advances the workflow. [Workflow engine task leases](../10-problems/11-workflow-engine-as-a-service.md#task-lease-semantics)

A shorter lease makes a crashed worker's job available sooner. It can also expire while a slow worker is still sending, so the worker can extend it and the send needs to be safe to repeat. SQS can move a job that keeps failing to a **dead-letter queue** (DLQ) for investigation. [SQS visibility timeout](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-visibility-timeout.html) [Messaging in Production](04-messaging-in-production.md)

#### Kafka saves one position per group and partition

For each partition of `order-events`, the `notifications` group saves the offset it will resume from. A commit is **cumulative** because it marks all earlier records in that partition as handled. Kafka keeps the records for other groups and for replay.

Suppose the consumer handles two orders in parallel. The push for the earlier record is still running when the later push succeeds. The group keeps its committed offset at the earlier record. If the consumer crashes, its replacement starts there and can read the later record again, even though its push already succeeded. [Kafka Consumer Groups and Offsets](../14-kafka/03-consumer-groups-and-offsets.md#6-parallelism-inside-a-partition)

> [!NOTE]
> A leased queue fits jobs that should finish and retry independently. A retained log fits multiple readers that need their own positions and the ability to replay. A slow job in SQS delays its own completion. A slow record in Kafka can hold back the group's saved position for the whole partition.

### Competing consumers and partition ownership

In the SQS `receipt-emails` queue, workers pull whichever jobs are ready. Worker A can send the receipt for `o-58231` while worker B takes the job for `o-58250`. Add another worker and it can pull another ready job from the same queue.

In a standard Kafka consumer group, each partition goes to one consumer at a time. If `notifications-3` is assigned partition 47, it reads that partition for the `notifications` group. Other members of the group get other partitions. The separate `restaurant` group can read partition 47 at the same time using its own offset.

A consumer can read several partitions. Once 48 consumers in `notifications` each have one of the topic's 48 partitions, a 49th consumer has no partition to read and sits idle.

If `notifications-3` crashes, Kafka reassigns partition 47 to another member of the group. This reassignment is a **rebalance**. The new owner resumes from the group's committed offset, so it can read a record again if the old owner crashed after sending the push and before committing. [Kafka Consumer Groups and Offsets](../14-kafka/03-consumer-groups-and-offsets.md#5-rebalancing)

### Head-of-line blocking

A slow item at the front can make later work wait. That's **head-of-line blocking**. In this example, the wait happens inside the `notifications` consumer.

1. `dispatch` publishes `CourierAssigned` for `o-58231`. Kafka appends it to partition 47 of `order-events`.
2. The `notifications` consumer reads the record and calls the push provider. It sends one push at a time, and this call is slow.
3. While that call is still running, Kafka appends another event to partition 47, this time for `o-58250`. The consumer has to wait to send this order's push, even if its Kafka client has already fetched the record.

The broker can keep accepting records for partition 47 while these pushes wait. Other consumer groups read at their own positions. The delay shows up as unfinished work for `notifications`.

A consumer can give different orders to different internal workers. Then the push for `o-58250` can run while the push for `o-58231` is still waiting. Later pushes for `o-58231` still wait for its worker. The group's committed offset stays at the earliest unfinished record so a replacement consumer can resume there. [Kafka Consumer Groups and Offsets](../14-kafka/03-consumer-groups-and-offsets.md#6-parallelism-inside-a-partition)

With SQS standard, a slow receipt ties up the worker sending it. Other workers can pull other ready jobs. SQS FIFO can hold back later receives for the same message group while the current batch is in flight. [SQS FIFO delivery logic](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/FIFO-queues-understanding-logic.html)

### Delay, priority, and expiry

| | Deliver later | Priority | Expiry |
|---|---|---|---|
| SQS | Up to 15 min per queue, or per message on a standard queue | None; separate queues, polled high first | Retention, 60 s to 14 days per queue |
| RabbitMQ | No core delay; a TTL with a dead-letter exchange can delay. The delayed-message plugin is archived, unreplicated, and loses messages with its node | Classic queues up to 255 levels, single digits recommended; quorum queues 32 levels since 4.3 | Per-message and per-queue TTL |
| Kafka | None per record; a consumer pauses until a record is due (retry topics, [Kafka Delivery Guarantees](../14-kafka/04-delivery-guarantees.md)) | None; separate topics | Retention per topic; per-record expiry is consumer logic |
| Pub/Sub | None; a retry backoff of 10 to 600 s between redeliveries | None | Subscription retention, 10 min to 31 days |

A log has no priority because a consumer reads in offset order, so urgent work goes on its own topic with its own consumers. A log has no per-record expiry either, so `notifications` applies its own: it compares each record's `occurred_at` with a TTL per type and skips `CourierArriving` older than 2 minutes, `RestaurantAccepted` and `CourierAssigned` older than 10 minutes, and `Delivered` older than 60 minutes. A skipped record costs a read and no push call, which [Messaging in Production](04-messaging-in-production.md) uses to drain a backlog after an outage.

Priority depends on prefetch. RabbitMQ can reorder only the messages still in the queue, so with a large prefetch a high-priority message waits behind low-priority messages already sitting in a consumer's buffer.

### Large payloads

Compare the configured limit on the route before choosing to send the body. Kafka's broker setting applies to a record batch. Kinesis' large-record option uses burst capacity. [Kafka topic configuration](https://kafka.apache.org/44/configuration/topic-configs/) [Kinesis large records](https://docs.aws.amazon.com/streams/latest/dev/large-records.html)

| System | Default maximum message |
|---|---|
| Kafka | 1,048,588 bytes (`message.max.bytes`) |
| SQS | 1 MiB |
| Pub/Sub | 10 MB |
| Kinesis | 1 MiB by default, configurable up to 10 MiB for intermittent records |
| RabbitMQ 4.x | 16 MiB |

Large messages cost more than the limit suggests. They take broker memory and replication traffic, reduce how many records fit in a producer's batch, and hold a partition while a consumer reads them. The **claim check** pattern stores the body in object storage and sends a reference. The receipt job for `o-58231` carries the key `receipts/o-58231.pdf`, and the email worker reads the PDF from the bucket. The producer writes the object before it publishes the reference, the object must outlive the message's retention and any replay window, and a lifecycle rule removes objects whose publish failed.

### Request and reply over a broker

A requester can publish a message that carries a reply-to address and a correlation ID, and the responder publishes its answer to that address. RabbitMQ's direct reply-to sends replies straight to the requester's channel without storing them, so a reply is lost if the requester disconnects, and the requester must retry on timeout. When the caller waits for the answer anyway, as `checkout` waits for the authorization, a synchronous call is simpler: the broker adds two hops, a queue that can back up, and replies that arrive after the caller has given up. Request-reply over a broker fits work whose answer can come much later, for a caller that is not holding a user's request open.

## 5. Ordering

A broker keeps messages in the order it received them, within a scope it defines. Whether consumers see events in the order they happened depends on two things: the scope, and whether arrival order matches the order in which the events occurred.

### What each system promises

| System | Order holds within | Condition |
|---|---|---|
| Kafka | A partition | Stable key bytes, partitioner, and partition count place a key in one partition |
| Kinesis | A shard | Partition key selects a shard. Producer API and retries affect write order |
| SQS | A message group ID in FIFO queues | Standard queues offer best-effort order. With FIFO, later receives for the group wait for its in-flight batch. |
| Pub/Sub | An ordering key | Every message for the key is published in one region and the subscription enables ordering; a redelivery also redelivers the later messages for that key |
| RabbitMQ | A queue, as stored | Several consumers, prefetch, and requeues change the processing order; single active consumer keeps one reader |

In the Pub/Sub variant of the platform, ordering key `order_id` means that all four producers of an order's events must publish to the same region.

### Events for one order

Checkout commits the order and its `OrderPlaced` outbox row together. The relay publishes the event after that commit. The restaurant consumer makes the order visible on the tablet. When the kitchen accepts, restaurant publishes `RestaurantAccepted`. Dispatch can start matching a courier while the restaurant prepares the food.

| Event | Producer | When it happens |
|---|---|---|
| `OrderPlaced` | Checkout | The order is saved as `PENDING_RESTAURANT`. |
| `RestaurantAccepted` | Restaurant | The kitchen agrees to prepare it. |
| `FoodReady` | Restaurant | The kitchen reports that the food is ready. |
| `CourierAssigned` | Dispatch | A courier is assigned. A later reassignment has its own sequence number. |
| `CourierArriving` | Dispatch | The courier is approaching the pickup. |
| `PickedUp` | Dispatch | The courier picks up the food. |
| `Delivered` | Dispatch | The courier finishes the delivery. |
| `PaymentCaptured` | Payments | The processor confirms capture after delivery. |

`FoodReady` and `CourierAssigned` can arrive in either order. `status-builder` reads all types and builds the customer's tracking view. Notifications pushes four updates, for acceptance, assignment, arrival, and delivery. Payments and loyalty both act on `Delivered`. These readers advance independently. Analytics can join later using its own group.

### How order breaks

![Restaurant relays FoodReady late, so it arrives after CourierArriving. In a second example, notifications quarantines an unreadable RestaurantAccepted and sends the CourierAssigned push first.](assets/messaging-and-streams/05-order-breaks.svg)

The top panel is the platform's normal case. Four services write events for one `order_id`, and partition 47 records them in arrival order. The tablet produced `FoodReady` at 19:51:06, and the `restaurant` service relayed it at 19:51:14. `CourierArriving` happened at 19:51:10, and `dispatch` published it at once. Partition 47 holds `CourierArriving` at offset 3885098 and `FoodReady` about 100 records later, at 3885198. No broker setting can fix this, because the broker never saw the events happen.

In the bottom panel a consumer breaks the order itself. A tablet on app v5.2 at `r-7781` sends `prep_minutes` as the string `"15"`, and `notifications` cannot deserialize the `RestaurantAccepted` at 3856398 (19:32:02). Waiting and retrying the same bytes would produce the same error. The consumer saves the raw record in its dead-letter topic, the Kafka equivalent of a dead-letter queue, then continues. At 19:39:23 it pushes "Courier assigned" for the `CourierAssigned` at 3867423, even though the acceptance push was skipped. Later records pass the failed one, so a repaired or retried push needs a rule. `notifications` drops it only if its TTL, counted from `occurred_at`, has passed (10 minutes for `RestaurantAccepted` and `CourierAssigned`), or if a later `assignment_seq` from the same producer has superseded it, as when a reassignment replaces a `CourierAssigned`. Otherwise it sends the push, even after later pushes for the order. [Messaging in Production](04-messaging-in-production.md) explains this group's retry and redrive policy.

Routing, retries, and consumer execution can each change the order a reader sees.

1. Producer retries without idempotence. A producer with several batches in flight retries a failed batch after a later batch succeeded, and the retried batch lands behind it. Kafka's idempotent producer numbers batches per partition and keeps them in order. `courier-locations` uses `acks=1`, which turns idempotence off, so two pings from `c-1207` can swap. Each ping carries a per-device `ping_seq`, and a consumer drops a ping older than the last one it applied.
2. Several producers for one key, as in the top panel.
3. A change in partition count. Growing `order-events` from 48 to 64 partitions moves `o-58232` from partition 30 to 62. Records written before the change sit on 30 and records written after it on 62, and a consumer of 62 can process the new ones first. [Kafka Topics, Partitions, and the Log](../14-kafka/01-topics-partitions-and-the-log.md) shows the hashing.
4. Failover with asynchronous replication. Records that a leader acknowledged before its followers copied them are missing after a failover, so consumers see later events for a key without the earlier ones. When a mirrored cluster in another region takes over, records not yet mirrored arrive later than newer ones, or never ([Messaging in Production](04-messaging-in-production.md)).
5. A retry topic or DLQ that moves a record aside, as in the bottom panel.
6. Parallel processing inside a consumer. A thread pool that is not keyed by order runs two events for `o-58231` at once, and the later one can finish first.
7. Two topics. Order exists only inside one partition of one topic. If `dispatch` wrote `CourierAssigned` to its own topic, `status-builder` could see it before `OrderPlaced`. All eight event types share `order-events`, keyed by `order_id`, for this reason.

### Defences in the consumer

Every event carries `stage`, the lifecycle step from 1 (`OrderPlaced`) to 8 (`PaymentCaptured`), and `CourierAssigned` also carries `assignment_seq`. A first attempt treats `stage` as one version number for the whole order: `status-builder` keeps the highest stage it has applied and skips any event with a lower one. The top panel shows why that fails. `FoodReady` (stage 3, from `restaurant`) and `CourierArriving` (stage 5, from `dispatch`) come from different producers and race. The late `FoodReady` would be skipped, and the order would never record that the food was ready, although the event carries a real fact. One version number works only when one writer advances it; with four producers per key, the numbers from different producers are not comparable.

`status-builder` therefore merges facts into the order's state and rejects only the transitions that must be monotonic:

```text
on event e for order o:
  if e.event_id in seen[o]: skip                       # duplicate delivery
  state[o].fields[e.type] = e                          # each producer owns its own fields
  if e.type == CourierAssigned and e.assignment_seq <= state[o].assignment_seq: keep the newer courier
  if state[o].delivery_status == Delivered and e moves it back: reject
  state[o].display = furthest step recorded            # what the order page shows
  seen[o].add(e.event_id)
```

The checks that stay are each scoped to one producer's sequence or one field. `assignment_seq` orders `dispatch`'s own `CourierAssigned` events, so a reassignment `:3` replaces `:2` and a late `:2` cannot replace `:3`. The delivery status only moves forward, so nothing takes an order back from `Delivered`. In the top panel, `CourierArriving` sets the courier fields and `FoodReady` sets `food_ready_at` when it arrives 4 s later; the order page keeps showing "courier arriving", the furthest step, and the preparation time is still recorded. Deduplication is by `event_id` (section 6), never by comparing stages.

A **resequencing buffer** holds an event until the events before it arrive, then releases them in order. It needs contiguous numbers from one source, such as `ping_seq` from one device, so it can tell a gap from a step that never happens. It costs memory per key and latency up to its timeout, and after the timeout it must act without the missing event. Sorting by `occurred_at` is weaker than both, because clocks on tablets, phones, and servers disagree by more than the seconds between two events of one order.

### What order costs

When the work for one key has to run serially, the key's throughput is limited by one worker's rate. A record that keeps failing can block later work for that key. Moving it aside gives later records a chance to pass it.

Consider a 12-partition dispatch pool serving one metro area. The platform uses other pools for other areas. A matcher does one job at a time in this pool, so 500 ms of work limits a partition to 2 orders/s and the whole pool to 24 orders/s before skew. When the stadium zone `z-114` reaches 3 orders/s during a concert, its jobs alone add at least one to partition 9's queue every second. Spare capacity on other partitions cannot take that key. [Messaging in Production](04-messaging-in-production.md) compares splitting the zone and reserving couriers atomically with matching in batches.

Select the smallest ordering scope that protects the effect. The app tracking projection can handle late facts with a merge rule, while two concurrent matchers can give one courier two jobs unless they coordinate. Managed services can also impose a throughput limit per ordering scope. Check those quotas after you pick the scope.

## 6. Delivery guarantees and duplicates

### Where the ack sits

A consumer reads a message, processes it, and acks it. If it acks first and crashes during processing, the message is gone, which is **at-most-once** delivery. If it processes first and crashes before the ack, the broker delivers the message again, which is **at-least-once**. No third position exists, because processing and the ack are writes to two systems. They become one atomic write only when both live in one system: a Kafka transaction that writes output records and input offsets together, or a database transaction that stores the result and the consumer's offset in the same commit.

### Where duplicates come from

![The path of OrderPlaced o-58231 from checkout's outbox to restaurant's database, with the point where each kind of duplicate starts and what catches it](assets/messaging-and-streams/06-duplicate-sources.svg)

The figure follows `OrderPlaced` for `o-58231` from `checkout`'s outbox to the row in `restaurant`'s database that the tablet reads:

1. Relay retry: the outbox relay published, then crashed before it marked the row sent.
2. Producer retry: the broker wrote the batch, the ack was lost, and the producer sent the batch again.
3. Rebalance: partition 47 moved to another consumer before the last offset commit.
4. Crash before the ack: the consumer committed its own write, then crashed before committing the offset.
5. Replay: an operator reset the group's offset, seeked a Pub/Sub subscription to an earlier time, or redrove a DLQ.
6. Lease expiry, on queues: a job ran longer than its lease and a second worker took it (section 4).

Brokers add two more. SQS standard can, rarely, return a message after it was deleted, if a server holding a copy was unavailable during the delete. Pub/Sub can deliver a message twice when its publisher retried, and the copies have different message IDs.

### What each system removes

Kafka's **idempotent producer** numbers its batches per partition. If the broker wrote a batch and its acknowledgement was lost, it can recognize a retry of that batch. A relay that calls send again for the same outbox event is making a separate application send. A restarted consumer can also read the same stored record twice. Both cases still use the stable business `event_id`.

A Kafka **transaction** can group output records with input offsets. `status-builder` writes to `order-status` and commits its `order-events` offsets in one transaction. If it crashes before commit and the transaction aborts, the input offset stays where it was and a `read_committed` consumer sees none of that transaction's output. The processor also has to restore its application state when it restarts. [Kafka Delivery Guarantees](../14-kafka/04-delivery-guarantees.md) follows that transaction through a crash.

Pub/Sub's **exactly-once delivery** guarantees that a message is not redelivered after a successful ack. It applies to pull subscriptions whose subscribers connect in the same region, and it raises publish-to-subscribe latency. A publisher retry still creates a copy with a new message ID, because the broker treats each publish as a new message.

SQS FIFO drops a message whose deduplication ID it has seen within the last 5 minutes, which removes producer retries inside that window. A consumer whose lease expires still receives the message again.

Each of these ends at the broker. Writing the order for the tablet, sending a push notification, and capturing a card all happen outside it, so the consumer must make its own effect safe to repeat.

### Idempotent consumers

An **idempotent** consumer leaves the same state after processing a message twice as after processing it once. Four techniques, cheapest first:

1. Natural idempotence. `status-builder` sets the field owned by the event's type (`CourierArriving` sets the courier-arriving time) and shows the furthest step recorded, so applying `CourierArriving` twice leaves the same state. Assignments repeat safely, and increments do not.
2. A dedup table written in the same transaction as the effect. `loyalty` awards points for `Delivered`:

   ```sql
   WITH first_delivery AS (
       INSERT INTO processed_events (event_id)
       VALUES ('o-58231:Delivered:1')
       ON CONFLICT (event_id) DO NOTHING
       RETURNING event_id
   )
   INSERT INTO points AS existing (customer_id, balance)
   SELECT $1, $2 FROM first_delivery
   ON CONFLICT (customer_id)
   DO UPDATE SET balance = existing.balance + EXCLUDED.balance;
   ```

   The loyalty database has unique constraints on `event_id` and `customer_id` in the two tables. The first delivery inserts a marker and creates or increments the balance in one statement. A duplicate produces no row from `first_delivery`, so the points balance stays as it was. Keep the marker through the longest supported replay or redrive window. Seven days of retention on `order-events` sets a lower bound for a group that can replay the whole topic.
3. A conditional write with a version owned by one writer. `UPDATE deliveries SET status = 'delivered' WHERE order_id = 'o-58231' AND status <> 'delivered'` applies once and turns a repeated `Delivered` into a no-op. It is the monotonic-transition rule written as SQL ([Concurrency Control](../06-consistency/02-concurrency-control.md)).
4. An idempotency key on the downstream call. A push notification or a card capture cannot share a transaction with the consumer's database. `payments` sends the capture for `o-58231` with an idempotency key derived from the order, and the card processor returns the first result for a repeat. [Idempotency Across External Effects](../06-consistency/06-idempotency-for-external-effects.md) covers claiming, calling, and recovering such operations.

### Choosing event_id

A dedup check catches only the copies that share an ID, so the way the ID is built decides what gets caught. The platform builds it from the `order_id`, the event type, and a sequence number per type, such as `o-58231:CourierAssigned:2`.

| `event_id` built from | The relay publishes a row twice | `c-1207` is assigned, replaced, then assigned again |
|---|---|---|
| A random UUID made at publish time | New ID each time: the copy is missed | New IDs: correct |
| A UUID stored in the outbox row | Same ID: caught | New rows, new IDs: correct |
| A hash of order, type, and courier | Same ID: caught | The third assignment repeats the first ID and is dropped |
| `order_id`, type, sequence per type | Same ID: caught | `:1`, `:2`, `:3`: correct |

An ID can fail in two ways: it treats a copy as new, or it treats a new fact as a copy. SQS FIFO's content-based deduplication hashes the message body, so two real messages with identical bodies inside its 5-minute window collapse into one. A customer who taps "place order" twice creates two orders, each with its own `OrderPlaced:1`. That duplicate starts before the outbox, and an idempotency key on the checkout request catches it ([Idempotency Tokens](../06-consistency/04-idempotency-tokens.md)).

### Stating the guarantee

State the effect and its boundary. Loyalty uses the event ID and the balance update in one Postgres transaction, so retrying a recorded event cannot add the points again. Payments uses one stable key for the logical capture and records the result. If the processor may have captured the payment but the reply was lost, payments retries with the same key or looks up the result under the provider's contract. If the key has expired and the result is still uncertain, the operation needs reconciliation before another capture. [Idempotency Across External Effects](../06-consistency/06-idempotency-for-external-effects.md)

## 7. Designing events and topics

### Commands and events

A **command** asks one service to do something, such as `SendReceiptEmail` for `o-58231`. It has one owner and the owner can refuse it. The receipt worker receives that command from the `receipt-emails` queue. An **event** records a fact that has already happened, such as `Delivered`. Payments and loyalty both read that fact from `order-events`. Queue or log is a transport choice that depends on what the owners need to receive, retry, and replay. Commands are named in the imperative and events in the past tense.

A command written as an event couples its producer to one consumer and hides that coupling. If `dispatch` published `NotifyCustomerCourierArriving` to `order-events` for `notifications` alone, `dispatch` would change whenever the notification changed, and every other consumer would read a message meant for one service.

### Four ways to use events

![Event notification sends only the order ID and each consumer calls checkout back; event-carried state transfer sends the order's data and each consumer keeps a copy](assets/messaging-and-streams/07-notification-vs-state.svg)

1. **Event notification**: the event carries an ID, and consumers call the producer for details (left panel). Three consumers calling back for every order put 450 reads per second on `checkout` at peak, `checkout` must be up while they process, and each call returns the order as it is now, which may differ from the order when the event happened.
2. **Event-carried state transfer**: the event carries the data its consumers need (right panel). Consumers keep their own copies and never call back, so `checkout` can be down. Each copy is stale until the next event, so consumers need a merge rule such as the one `status-builder` uses (section 5). The delivery address is now stored by `analytics` as well as `checkout`, and a deletion request has to reach every copy ([Messaging in Production](04-messaging-in-production.md) covers the data lifecycle).
3. **Event sourcing**: a service stores its state as its history of events and rebuilds the current state by replaying them. Every event schema must stay readable for as long as the events are kept, a mistake is corrected with a new event, rebuilding takes longer as the history grows, and queries on current state need a separately built view. The platform does not event-source `checkout`; it stores the order row and publishes events about it.
4. **CQRS** (command query responsibility segregation): writes go to one model and reads to another built from the events. `order-tracking` serves the order page from `order-status`, which `status-builder` derives from `order-events`. The read side lags the writes, so a customer who has just placed an order might not find it there yet; the app shows the confirmation from `checkout`'s response instead of reading it back.

### Granularity

A coarse `OrderUpdated` event that lists changed fields makes every consumer work out what happened (a reassignment, or an address fix?) and delivers every change to every consumer. One event per business fact that a consumer acts on, such as `CourierAssigned`, names the intent. Events finer than that split one business change across several messages, and no consumer can tell when it has seen all of them.

### One topic per event type or one per entity

A topic per type (`courier-assigned`, `delivered`, and so on) lets each consumer subscribe to what it needs and gives each topic one schema. A topic per entity stream puts all eight types for an order on `order-events`, keyed by `order_id`. A single topic puts the types on one append sequence per order while routing is stable. `status-builder` can follow one input and rebuild its view from it. A design with separate topics could also fold updates with a deterministic merge, but it would have multiple positions to track and would need to define when it had caught up. The cost falls on consumers that read and discard most records: `payments` acts on 150 of the 1,200 records per second at peak. The `type` header lets it skip a record without deserializing the value, and a topic with eight record types needs the subject naming described below.

### The envelope

Every `order-events` record wraps its payload in the same envelope. The second `CourierAssigned` for `o-58231`, after a reassignment:

```text
key       o-58231
headers   type            CourierAssigned
          traceparent     00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01
value     event_id        o-58231:CourierAssigned:2
          type            CourierAssigned
          schema_version  3
          stage           4
          assignment_seq  2
          occurred_at     2026-11-27T19:44:00.412Z
          producer        dispatch
          courier_id      c-1207
```

`event_id` is the deduplication key, `assignment_seq` orders `dispatch`'s own assignments, `stage` tells the order page which step is furthest, `occurred_at` feeds the TTL checks in `notifications` and end-to-end latency, and `producer` shows which of the four services wrote a record. `type` is also a header so the consumer can filter before decoding the value. The `traceparent` header carries trace context so the reader can connect its work with the producer's operation.

### Compatibility and deploy order

Producers and consumers deploy separately, so a schema registry checks each new schema version against earlier versions before a producer can use it:

| Mode | Allowed changes | Checked against | Deploy first |
|---|---|---|---|
| `BACKWARD` (default) | Delete fields, add optional fields | The latest version | Consumers |
| `FORWARD` | Add fields, delete optional fields | The latest version | Producers |
| `FULL` | Add or delete optional fields | The latest version | Either |
| `BACKWARD_TRANSITIVE`, `FORWARD_TRANSITIVE`, `FULL_TRANSITIVE` | As the mode without the suffix | Every earlier version | As the mode without the suffix |
| `NONE` | Anything | Nothing | No safe order |

Use a transitive mode where consumers read old records. `order-tracking` rebuilds from `order-status`, which keeps records for 30 days, so it reads values written under older schemas and needs `BACKWARD_TRANSITIVE`.

The registry checks compatibility per **subject**. The default strategy names one subject per topic (`order-events-value`), which allows one schema per topic. `order-events` carries eight record types, so its producers use `TopicRecordNameStrategy`, which names each subject from the topic and the fully qualified record name, for example `order-events-com.fooddelivery.order.CourierAssigned`, and each type evolves separately.

### Unvalidated JSON from restaurant

`restaurant` publishes plain JSON without the registry. When tablet app v5.2 sent `prep_minutes` as `"15"`, `restaurant` relayed it and `notifications` failed on every `RestaurantAccepted` from those tablets. With an Avro schema that declares `prep_minutes` as an integer, `restaurant`'s serializer would have refused to encode the record, so the error would have appeared in the service that could fix it, and the record would never have reached `order-events`. [Messaging in Production](04-messaging-in-production.md) covers classifying and redriving such records.

### Internal events leaking into a public contract

A topic that other teams read is a contract. If `analytics` reads raw change events from `checkout`'s `orders` table, a column rename in `checkout` breaks `analytics`, and every internal status value becomes an input that another team depends on. Keep internal topics, which one team owns and changes freely, apart from public topics with a registered schema and a compatibility mode, and publish public events from the outbox, where the producer chooses their shape. A field in a public event is hard to remove later, because consumers its producer has never heard of may depend on it.

## 8. Writing to the database and publishing

`checkout` must save the order and publish `OrderPlaced`. Written as two separate steps, a crash between them leaves one without the other:

```text
db.insert(order o-58231)              -- commits
broker.publish(OrderPlaced o-58231)   -- the pod crashes first: the order exists, and no service hears of it
```

Publishing first fails the other way: the event announces an order whose insert then fails. The database and the broker share no transaction, so no order of the two calls is safe. This is the **dual write**, and four designs avoid it:

![Four ways to write the order and publish OrderPlaced: an outbox read by a polling relay, an outbox read by CDC, raw CDC of the orders table, and listen to yourself](assets/messaging-and-streams/08-publish-options.svg)

The order and its outbox row commit in the same Postgres transaction. Suppose checkout dies after commit and the client retries. The saved request ID identifies the existing order. The relay can find the committed event whether or not the first HTTP response reached the app.

With a **polling relay**, a separate process queries unsent rows. It sends the record, waits for the broker's publish acknowledgement, and marks the row sent. A crash after the broker accepted the record and before the mark can send the row again. Both sends carry the same `event_id`, so the consumer can recognize the repeat.

With **change data capture** (CDC), Debezium reads committed changes from the database's write-ahead log (WAL). Its outbox router turns the row insert into a Kafka record on `order-events`, keyed by the row's aggregate ID, here `o-58231`. The figure's transaction can insert and delete the outbox row because the router works from the logged insert and filters the delete. [Debezium outbox example](https://debezium.io/blog/2019/02/19/reliable-microservices-data-exchange-with-the-outbox-pattern/)

The connector's replication slot tracks the position from which it needs to resume. If the connector stops, Postgres can retain enough WAL to fill the disk. If the slot is lost and the needed WAL has been removed, a table snapshot cannot recover the outbox rows that were already deleted. Recovering that interval requires another source, such as a retained outbox or a way to reconcile the published events against business rows. [PostgreSQL logical decoding](https://www.postgresql.org/docs/current/logicaldecoding-explanation.html)

Raw CDC publishes every row change of `orders` to a topic such as `checkout.public.orders`, with the columns as stored. It needs no application change, and it passes every schema migration on to the consumers.

Listen to yourself publishes the event first and lets the service's own consumer write the database. There is one write, to the broker, but the order row exists only after that consumer catches up, so a read right after the publish can miss it, and every check that could reject the order must run before the publish.

| Design | Event shape | Extra parts | Fits when |
|---|---|---|---|
| Outbox, polling relay | Chosen by the service | A relay process, an index on unsent rows, cleanup of sent rows | Moderate rates, no CDC running |
| Outbox, read by CDC | Chosen by the service | A CDC connector and a replication slot | CDC already runs, or polling load is too high |
| Raw CDC of business tables | The table's columns | A CDC connector and a replication slot | Internal feeds that accept the table's shape: search index, warehouse, cache invalidation |
| Listen to yourself | Chosen by the service | The service consumes its own topic | The write can be validated before publishing, and nobody reads it back at once |

[Distributed Transactions](../06-consistency/03-distributed-transactions.md) covers the outbox and inbox mechanics, and [Derived Data: Failure Modes and Repair](03-derived-data-failure-modes.md) covers relays that publish out of commit order and repairing views that drift.

## 9. Event chains across services

![Choreography starts from OrderPlaced and services react to each other's facts. In the workflow variant the workflow owns the eight-minute acceptance timer, then waits for Delivered before asking payments to capture.](assets/messaging-and-streams/09-choreography-orchestration.svg)

In **choreography**, each service reacts to a fact and decides what it must do. The restaurant consumer acts on `OrderPlaced`, makes the order visible on the tablet, and publishes `RestaurantAccepted` when the kitchen accepts. Dispatch starts finding a courier while the restaurant prepares the food. Dispatch publishes `Delivered` after the delivery, and payments captures the card. Loyalty can subscribe to `Delivered` and award points independently.

If `RestaurantAccepted` never arrives, the successful HTTP response still says the order was saved. The tracking view can show the latest stage it received. To answer why the order is stuck, support needs the time the order was placed, the restaurant handoff attempt, and the deadline for a decision. Trace IDs can join work that ran. Detecting a missing step takes a timer or a check on pending state.

In **orchestration**, a durable workflow sends commands and records their outcomes. In this variant, it sends `SendToRestaurant` and waits up to eight minutes from order placement. After acceptance it sends `AssignCourier`, then waits for the `Delivered` event before sending `CapturePayment`. The other consumers can still subscribe to facts for push notifications, tracking, and loyalty.

Suppose the workflow records that the deadline expired before it received acceptance. It records cancellation and starts operations to cancel the kitchen handoff and release the card authorization. If the kitchen's acceptance reply arrives afterward, the workflow keeps its cancellation decision and makes sure the kitchen is told to stop. If the kitchen has already started preparing food, that is a compensation the restaurant team has to handle. If a command's outcome is uncertain, the workflow can retry using the same operation ID or ask the owning service for its result.

A workflow engine such as Temporal stores the history needed to reconstruct the workflow and its timers after a crash. A worker that called an outside system can still crash before it reports completion. The repeated operation needs the same idempotency safeguards as a consumer. Keep ownership with the service that can establish the fact. For example, payments knows whether the provider captured the card, and the workflow knows whether it is still waiting for that result. [Temporal event history](https://docs.temporal.io/encyclopedia/event-history) [Distributed Transactions](../06-consistency/03-distributed-transactions.md) [Workflow Engine as a Service](../10-problems/11-workflow-engine-as-a-service.md)

## 10. Choosing a system

Specify what the caller needs to know before you choose a transport. For checkout the response needs the card decision and a saved order ID. The tablet handoff must be recoverable, the latest status has to be rebuildable, and a receipt email has independent retries.

1. Does the caller need the answer to continue? Call synchronously. The authorization stays a call.
2. Who needs to read it? One owner can consume a command from a table or a queue. For a fact read by several owners, use a log or a topic with independent subscriptions.
3. Does any reader need to replay history or rebuild state from it? Use a retained log or configure Pub/Sub retention and seek.
4. Does any reader need order? Choose the smallest key and the system's scope for it: a Kafka partition, an SQS FIFO message group, or a Pub/Sub ordering key.
5. Does each message need its own retry, delay, and DLQ, with no order? Use a queue (SQS, a RabbitMQ quorum queue), or Kafka share groups where Kafka already runs.
6. Check the rate and size limits per partition, shard, or ordering key.
7. Decide who runs it.

The Postgres job in section 2 is enough for a single restaurant worker if the database has headroom. A dedicated broker queue can give that worker independent retry and scaling controls. The retained log fits when restaurant, dispatch, notifications, payments, loyalty, and status tracking need independent reads of shared facts. A workflow can use the same transport while owning an acceptance deadline.

The platform uses the following paths.

| Flow | System | Why |
|---|---|---|
| `order-events` | Kafka, 48 partitions | Seven consumer groups (`notifications`, `payments`, `restaurant`, `loyalty`, `status-builder`, `dispatch`, `analytics`) advance independently. `status-builder` replays, and routing is by `order_id`. |
| `order-status` | Kafka, compaction and 30-day retention | `order-tracking` rebuilds from recent orders' latest statuses |
| `courier-locations` | Kafka, 12 partitions, `acks=1` | 50,000 records/s at peak; `analytics` reads 6 hours of history; a lost ping is replaced within 4 s |
| `dispatch-requests` | Kafka, keyed by `zone_id` | Each matching pool can use one serial matcher per partition, with a key for the zone |
| `receipt-emails` | SQS standard with `receipt-emails-dlq` | Independent jobs with their own retries; no order or replay needed |

In a Pub/Sub variant of the event fan-out, the platform uses a topic `order-events` with subscriptions `notifications-sub`, `payments-sub`, and `restaurant-sub`, and ordering key `order_id`. Each subscription tracks its own acknowledgements. Distinct ordering keys can make progress independently while the subscriber and provider have spare capacity. The producers of an order's events must publish in the same region for ordered delivery. The tracking team still needs a rebuildable status store, and replay requires configuring retention.

The broker comparison in section 3 covers delivery and replay. Check who will run the broker and what they pay for. Managed services can handle patching, disks, and failover. Storage, requests, and traffic between zones still affect the bill. [Messaging in Production](04-messaging-in-production.md) estimates those costs for this workload.

### When not to add a broker

- The caller needs the result, as `checkout` needs the authorization.
- One consumer handles work that is written with a business row at low rates. A table queue is enough, and it is already an outbox.
- A reader needs to see its own write at once. Events reach views after a delay.
- Two services exchange requests and responses, and none of the work can wait.

## 11. Interview use

- State what checkout returns. The app gets the saved order ID and `PENDING_RESTAURANT`. Later the restaurant decides whether it can fulfill the order.
- Show the first failure after commit. A missing HTTP response can leave a saved order, so a retry uses the same request ID. A required kitchen handoff needs a durable job or outbox row.
- Name the requirement that led to the transport. `status-builder` replays shared order facts, so the platform uses a log. Receipt emails need independent retries, so the platform uses a queue.
- State the order scope and the key: "Ordered per `order_id` within a partition. Four services write the key, so consumers merge each producer's facts and dedupe on `event_id`; only the delivery status is forced forward."
- State the guarantee with its boundary: "At-least-once delivery, dedup on `event_id` in the consumer's transaction, and an idempotency key on the card capture."
- Name the dual write and its fix: "The order and the outbox row commit together, and a relay or CDC publishes the row."
- Say what each decoupling costs: a backlog to watch, a contract with unknown readers, and a flow that no single service shows.

## 12. Recall drill

Write each answer, then open it.

<details><summary>1. Checkout takes 395 ms at 150 orders/s. What changes when it waits 2 s for the push deadline?</summary>About 59 threads are occupied on average in steady state. At 2.355 s, the offered work would need about 353 threads. With 256 threads the pool completes about 109 requests/s, including errors. The excess queues, is rejected, or expires depending on admission and deadlines.</details>

<details><summary>2. What does an ack do in each of the three broker families?</summary>A delete-on-ack queue deletes the message. A log deletes nothing; the group's offset moves and retention removes records later. A topic with per-subscription acks marks the message done for that subscription only.</details>

<details><summary>3. A receipt worker is still sending when the job's lease expires. What can happen to that job and to the other jobs?</summary>Another worker can receive the same job, while other jobs remain available independently. An active worker can extend its lease. The send still needs to be safe to repeat.</details>

<details><summary>4. A Kafka consumer finishes a later record while an earlier record on the same partition is still running. Where does its replacement resume after a crash?</summary>The group keeps its committed offset at the earlier unfinished record. The replacement starts there and can read the later record again. Committing beyond the earlier record would skip unfinished work on restart.</details>

<details><summary>5. The push for o-58231 is slow. What happens to the next event on partition 47?</summary>Kafka can append it while the push is running. A consumer that sends one push at a time waits to handle it. A worker pool keyed by order can handle a different order sooner, and the group still commits only up to its earliest unfinished record.</details>

<details><summary>6. FoodReady (stage 3) arrives after CourierArriving (stage 5). Why must status-builder not skip it as a lower stage?</summary>The two events come from different producers that race, so their stages are not a version order. Skipping would lose the food-ready fact. status-builder records FoodReady in its own field, keeps showing the furthest step, dedupes on event_id, and rejects only transitions that must be monotonic, such as moving an order back from Delivered.</details>

<details><summary>7. Which duplicates does Kafka's idempotent producer remove?</summary>A producer retry after a lost ack, within one producer session, because the broker drops a batch whose sequence number it has already written. Redeliveries after a consumer crash, a rebalance, or a replay are new reads of a record written once.</details>

<details><summary>8. Why is a hash of order, type, and courier a bad event_id for CourierAssigned?</summary>A courier assigned, replaced, and assigned again produces the same hash twice, so the third assignment is dropped as a copy of the first. A per-type sequence number gives it a new ID.</details>

<details><summary>9. Pub/Sub exactly-once delivery is on for payments-sub. Can payments still process a Delivered twice?</summary>Yes. A publisher retry creates a copy with a new message ID, a seek redelivers acked messages, and the guarantee covers only pull subscribers connected in the same region. The capture still needs an idempotency key.</details>

<details><summary>10. What does one topic buy status-builder when it reads eight event types for an order?</summary>It has one input and a shared append order for records routed to the same partition. Business events can still arrive out of order. Consumers that need only some types still fetch the topic and can use the type header to skip decoding the rest.</details>

<details><summary>11. Which compatibility mode does order-status need, and why?</summary>BACKWARD_TRANSITIVE. order-tracking rebuilds from 30 days of records written under older schemas, so each new schema must read every earlier version, which consumers deploy first.</details>

<details><summary>12. checkout inserts the order, then publishes OrderPlaced, and crashes between the two. What breaks, and what are two fixes?</summary>The order exists and no service hears of it. Write an outbox row in the order's transaction and publish it with a polling relay or with CDC.</details>

<details><summary>13. In the choreographed lifecycle, RestaurantAccepted never arrives for an order. Who notices?</summary>An expected event needs a timer or a check on pending state. The workflow variant starts an eight-minute timer at placement. If the timeout wins, it records cancellation and starts kitchen cancellation and authorization release.</details>

<details><summary>14. With prefetch 1, a 20 ms push call, and a 2 ms broker round trip, what is one consumer's throughput?</summary>About 45 messages/s (1 ÷ 22 ms). With a few messages prefetched, the round trip overlaps the work and the consumer reaches 50/s.</details>

<details><summary>15. Checkout committed o-58231 and lost its HTTP reply. It also restarted before sending the order to the tablet. What does the app retry return, and how does the kitchen still receive the order?</summary>The same checkout request ID resolves to the saved order and its current status. A Postgres job inserted in the order transaction survives the restart. The worker claims it and sends o-58231 to the restaurant, which uses that order ID for a repeat-safe handoff. The kitchen still has to accept the order.</details>

## 13. Related notes

- [Kafka Topics, Partitions, and the Log](../14-kafka/01-topics-partitions-and-the-log.md): partitions, key hashing, segments, retention, and compaction.
- [Kafka Replication and Failover](../14-kafka/02-replication-and-failover.md): replicas, `acks`, `min.insync.replicas`, and leader election.
- [Kafka Consumer Groups and Offsets](../14-kafka/03-consumer-groups-and-offsets.md): the poll loop, commits, lag, and rebalancing.
- [Kafka Delivery Guarantees](../14-kafka/04-delivery-guarantees.md): the idempotent producer, transactions, retry topics, and share groups.
- [Messaging in Production](04-messaging-in-production.md): sizing, overload, lag, retries and DLQs, hot keys, multi-region, and anti-patterns.
- [Stream Processing](02-stream-processing.md): windows, watermarks, and state built on these logs.
- [Derived Data: Failure Modes and Repair](03-derived-data-failure-modes.md): outbox relays, drift, reconciliation, and backfills.
- [Distributed Transactions](../06-consistency/03-distributed-transactions.md): two-phase commit, the outbox and inbox, and sagas.
- [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md) and [Idempotency Across External Effects](../06-consistency/06-idempotency-for-external-effects.md): duplicate requests and calls to outside systems.
- [Redis Streams and Work Queues](../13-redis/06-streams-and-work-queues.md): consumer groups and pending entries in Redis.
- [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md): hash partitioning and hot keys in general.

Sources: Amazon SQS docs for [message quotas](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/quotas-messages.html), [visibility timeout](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-visibility-timeout.html), [ChangeMessageVisibility](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/APIReference/API_ChangeMessageVisibility.html), [DeleteMessage](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/APIReference/API_DeleteMessage.html), [long polling](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-short-and-long-polling.html), [dead-letter queues](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-dead-letter-queues.html), [FIFO delivery logic](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/FIFO-queues-understanding-logic.html), and [FIFO deduplication](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/FIFO-queues-exactly-once-processing.html); [Kinesis Data Streams quotas](https://docs.aws.amazon.com/streams/latest/dev/service-sizes-and-limits.html); Google Cloud Pub/Sub docs for [subscription properties](https://docs.cloud.google.com/pubsub/docs/subscription-properties), [lease management](https://docs.cloud.google.com/pubsub/docs/lease-management), [flow control](https://docs.cloud.google.com/pubsub/docs/flow-control), [push subscriptions](https://docs.cloud.google.com/pubsub/docs/push), [ordering](https://docs.cloud.google.com/pubsub/docs/ordering), [exactly-once delivery](https://docs.cloud.google.com/pubsub/docs/exactly-once-delivery), [replay](https://docs.cloud.google.com/pubsub/docs/replay-overview), and [quotas](https://docs.cloud.google.com/pubsub/quotas); RabbitMQ 4.4 docs for [confirms and prefetch](https://www.rabbitmq.com/docs/confirms), [consumers](https://www.rabbitmq.com/docs/consumers), [quorum queues](https://www.rabbitmq.com/docs/quorum-queues), [priority](https://www.rabbitmq.com/docs/priority), [streams](https://www.rabbitmq.com/docs/streams), [direct reply-to](https://www.rabbitmq.com/docs/direct-reply-to), and [limits](https://www.rabbitmq.com/docs/limits), and the archived [delayed-message exchange](https://github.com/rabbitmq/rabbitmq-delayed-message-exchange); Apache Kafka 4.4 [producer](https://kafka.apache.org/44/configuration/producer-configs/), [consumer](https://kafka.apache.org/44/configuration/consumer-configs/), and [broker](https://kafka.apache.org/44/configuration/broker-configs/) configuration and the [4.4.0 release announcement](https://kafka.apache.org/blog/2026/10/22/apache-kafka-4.4.0-release-announcement/); Confluent Schema Registry docs for [compatibility](https://docs.confluent.io/platform/current/schema-registry/fundamentals/schema-evolution.html) and [subject name strategies](https://docs.confluent.io/platform/current/schema-registry/fundamentals/serdes-develop/index.html); Debezium's [outbox event router](https://debezium.io/documentation/reference/stable/transformations/outbox-event-router.html) and [outbox pattern post](https://debezium.io/blog/2019/02/19/reliable-microservices-data-exchange-with-the-outbox-pattern/); PostgreSQL [SELECT locking clause](https://www.postgresql.org/docs/current/sql-select.html); Martin Fowler, [What do you mean by "Event-Driven"?](https://martinfowler.com/articles/201701-event-driven.html); Confluent, [the listen-to-yourself pattern](https://developer.confluent.io/courses/microservices/the-listen-to-yourself-pattern/).
