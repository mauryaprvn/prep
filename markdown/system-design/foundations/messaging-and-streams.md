# Messaging And Streams From First Principles

A staff-level tutorial that derives the messaging and streaming landscape — queues, topics, logs, partitions, delivery semantics, stream processing, and production patterns — from a single problem: two services should not have to be online at the same time, going at the same speed, to talk to each other.

The goal is not to memorize Kafka configs. It is to build a mental model where, given a new system you have never seen, you can predict its trade-offs from the shape of its abstractions, and discuss it at staff depth in an interview.

## Journey Map

| # | Beat | What you walk away with |
|---|------|-------------------------|
| 1 | The coupling problem | Why synchronous calls fail at scale |
| 2 | The broker as a seam | What a message broker actually buys you |
| 3 | Two primitive shapes: queue vs topic | The point-to-point / pub-sub split |
| 4 | The log beneath both | Why one append-only file unifies the field |
| 5 | Partitioning the log | How a single log scales horizontally |
| 6 | Consumer groups, offsets, rebalancing | How readers share work without coordinating |
| 7 | Delivery semantics | At-most-once, at-least-once, exactly-once |
| 8 | Idempotency | The actual way exactly-once is built in practice |
| 9 | Event contracts and schema evolution | How events stay safe when many teams depend on them |
| 10 | Backpressure, retries, DLQs, poison pills | Surviving slow and broken consumers |
| 11 | Ordering pitfalls | Head-of-line blocking and key-level parallelism |
| 12 | The landscape | Kafka, RabbitMQ, SQS, Kinesis, Pulsar — when to pick what |
| 13 | Retention cost and tiered storage | Why replay history is powerful but not free |
| 14 | Stream processing primitives | Stateless, stateful, windows, watermarks |
| 15 | Production patterns | Outbox, CDC, event sourcing, dual-write |
| 16 | Failure modes and operational gotchas | What breaks in production, and how to spot it |
| 17 | Interview framing | When to introduce messaging, staff signals, sizing math |
| 18 | Quick reference | One page to revisit before an interview |

---

## 1. The Coupling Problem

Picture the smallest possible distributed system: two services, `Checkout` and `Inventory`. A user clicks **Buy**. `Checkout` calls `Inventory` over HTTP to decrement stock, waits for `200 OK`, then returns to the user.

This works beautifully on a whiteboard. It works less beautifully on a Tuesday afternoon when `Inventory` is doing a long GC pause.

```mermaid
sequenceDiagram
    participant U as User
    participant C as Checkout
    participant I as Inventory (slow)
    U->>C: POST /buy
    C->>I: POST /decrement
    Note over I: GC pause...<br/>800ms
    I-->>C: 200 OK
    C-->>U: 200 OK (1.1s)
```

One slow call is fine. The problem is what happens *to `Checkout`* while it waits.

Every request to `Checkout` holds a thread, a connection, a database transaction, and a slot in some upstream load balancer's connection pool. When `Inventory` slows from 20ms to 800ms, `Checkout`'s in-flight request count grows by 40x for the *same* arrival rate. Threads pile up. Memory grows. The load balancer's health checks start timing out. `Checkout` is now sick — not because anything is wrong with `Checkout`, but because it borrowed `Inventory`'s availability.

This is the cascading failure pattern. A single slow dependency drags every upstream caller down with it.

```mermaid
flowchart LR
    A[User traffic<br/>steady] --> B[Checkout<br/>threads pile up]
    B --> C[Inventory<br/>slow]
    B -. health checks fail .-> D[Load balancer<br/>marks Checkout unhealthy]
    D --> E[Users see 503<br/>on a healthy service]
```

Notice the perverse outcome: the user sees an error from `Checkout`, even though `Checkout`'s own code, database, and machines are healthy. Synchronous calls couple **availability**, **latency**, and **throughput** between independently-owned services. If `Inventory`'s SLO is 99.9% and `Checkout`'s SLO is 99.9%, the composite is at best 99.8%. Add a third hop and you are at 99.7%. Microservice architectures with synchronous fan-out are how you build a system that is *less* reliable than its components.

There are two honest ways to break the coupling:

1. Make the call optional — the caller proceeds without the callee's answer.
2. Move the call onto something that can hold the request for the callee until the callee is ready.

The first is fire-and-forget. The second is a *message broker*. Both share a deeper move: the caller and callee stop needing to be **online at the same time, going at the same speed**. That decoupling — in time, in rate, in availability — is what the rest of this guide is about.

> **Invariant introduced.** A synchronous call assumes the callee is up, fast, and has capacity *right now*. A message-based call assumes only that something durable accepts the message *now* and the callee will read it *eventually*.

## 2. The Broker As A Seam

Drop a box between `Checkout` and `Inventory`. Call it a broker. `Checkout` writes a message to the broker and returns to the user immediately. `Inventory` reads the message from the broker when it is ready, at its own pace.

```mermaid
sequenceDiagram
    participant U as User
    participant C as Checkout
    participant B as Broker
    participant I as Inventory
    U->>C: POST /buy
    C->>B: enqueue(decrement, sku=42)
    B-->>C: ack (durable)
    C-->>U: 200 OK (30ms)
    Note over I: independent loop
    I->>B: poll
    B-->>I: decrement, sku=42
    I->>I: process
    I->>B: ack (offset commit)
```

Look at what this seam quietly buys you.

**Temporal decoupling.** `Inventory` can be down for ten minutes. `Checkout` keeps accepting orders. Messages accumulate in the broker. When `Inventory` comes back, it drains the backlog. The user-visible failure mode of `Inventory` changes from *"orders fail"* to *"stock updates are stale"*. That is almost always a better failure mode to own.

**Rate decoupling (buffering).** Traffic is bursty. `Checkout` might see 10,000 orders in one second and 100 in the next. `Inventory` only needs to process at the *average* rate, not the *peak* rate. The broker absorbs the burst. This is the same idea as a shock absorber in a car: the wheel (producer) takes the bump at speed, the chassis (consumer) sees a smoothed force.

**Throughput decoupling.** Consumers can be scaled independently from producers. If `Inventory` is slow, you add more `Inventory` workers without touching `Checkout`. The broker hands different messages to different workers.

**Topology decoupling.** Producers do not know who consumes their messages. Tomorrow you add a `FraudCheck` service that also wants to see every order. You add it as a second reader on the broker. `Checkout` does not learn it exists, does not get redeployed, does not even get a config change.

But the seam is not free. You have just added a new piece of infrastructure that must itself be highly available and durable. If the broker loses messages, the seam becomes the failure. So the broker has to do exactly three things very well:

| Job | Why it matters |
|-----|----------------|
| **Accept** writes quickly | Producer latency is a user-visible cost; if `enqueue` is slow, you defeated the purpose. |
| **Durably store** until read | A crash between accept and deliver loses real business state. |
| **Hand off** to consumers without losing or duplicating | Delivery guarantees are the whole game. |

Every messaging system you will ever evaluate — Kafka, RabbitMQ, SQS, Kinesis, NATS, Pulsar — is making different bets on those three jobs. The rest of this guide is, in a sense, a tour of those bets.

Before we can talk about bets, though, we need to ask: when a message lands in the broker, who is supposed to read it? The answer splits the whole field in two.

## 3. Two Primitive Shapes: Queue vs Topic

Imagine a message arrives at the broker. Two natural reading patterns exist, and they are *not* refinements of each other — they are different shapes.

**Shape one: the queue (point-to-point).** The message has *one* logical recipient: whichever worker is free. After that worker processes it, the message is *gone* from the broker. Multiple workers might be subscribed, but each message goes to exactly one of them. This is how you parallelize work — five `Inventory` workers behind a queue split the load, each picking up the next message.

**Shape two: the topic (publish/subscribe).** The message has *many* logical recipients, each of whom independently cares. `Inventory` wants to know about the order to decrement stock. `FraudCheck` wants to know to score the buyer. `Analytics` wants to know to update a dashboard. Each subscriber sees *its own copy* of the message and tracks its own progress.

```text
QUEUE (point-to-point)              TOPIC (pub/sub)
-----------------------             ----------------------
producer --> [ m m m ] --> worker   producer --> [ m m m ] --+--> Inventory
                                                             |
                                                             +--> FraudCheck
one message, one consumer                                    |
delete after ack                                             +--> Analytics

                                    one message, many consumers
                                    each consumer tracks its own position
```

The split is about *intent*, not implementation:

| Property | Queue | Topic |
|----------|-------|-------|
| Recipients per message | Exactly one consumer | Each subscriber gets a copy |
| Purpose | Distribute work | Broadcast facts |
| Message lifecycle | Delivered, then deleted | Retained, possibly re-read |
| Adding a consumer | Steals work from peers | Adds an independent reader |
| Mental verb | "Do this once" | "Be aware that this happened" |

Most teams confuse the two at least once. They use a queue to broadcast (so the second subscriber starves the first), or a topic to distribute work (so every worker does the same job five times). The first question to ask of any messaging design is **"is this work, or is this a fact?"** Work goes on a queue. Facts go on a topic.

> **Interview gotcha.** When asked "should this be a queue or a topic?", do not answer with a vendor name. Answer with the recipient count. *"Each order needs to be charged exactly once and only by the payments service — that is a queue. Each order also needs to update three downstream views — that is a topic."* Staff signal is recognizing that one event can fan out to both at once.

The lifecycle column is where things start getting interesting. A queue *deletes* a message after the one consumer acks it. A topic *retains* the message so future subscribers can read it too. But how long? Forever? Until disk fills up? Until every current subscriber has read it?

That question — "what do we do with the bytes after they are delivered?" — turns out to have a surprisingly powerful answer that quietly unifies both shapes. We are about to discover the log.

## 4. The Log Beneath Both

Here is the move that makes the whole field click. Forget the words *queue* and *topic* for a moment. Imagine the simplest possible broker: an append-only file.

```text
offset:   0     1     2     3     4     5     6     7     8
file:   [ m0 ][ m1 ][ m2 ][ m3 ][ m4 ][ m5 ][ m6 ][ m7 ][ m8 ] ...
                                                              ^
                                                          next write
```

Producers append to the end. That is the only write operation. Each appended record gets a monotonically increasing **offset** — a number that is its permanent address in the log.

Consumers read forward from some offset they remember. That is the only read operation. The broker does not track who has read what. *Each consumer remembers its own offset.* When a consumer wants the next message, it says "give me records from offset 42 onward." When it has processed up to offset 99, it stores the number 99 somewhere — its own little bookmark.

That is the entire data model. An ordered, immutable sequence of bytes with integer addresses, written at one end, read forward at any speed by any number of independent readers.

```text
                 producer
                    |
                    v append
        [ m0 m1 m2 m3 m4 m5 m6 m7 m8 ] -->
         ^              ^         ^
         |              |         |
       reader A       reader B   reader C
       offset=0       offset=4   offset=7
       (replaying)    (lagging)  (live)
```

Now look at what this single primitive gives you for free:

**It is a queue.** Run one consumer group with one worker. It reads each message exactly once in order, advances its offset, and never sees the message again. Point-to-point, achieved.

**It is a topic.** Run many independent consumer groups. Each tracks its own offset. Every group sees every message. Pub/sub, achieved.

**It is replayable.** Reset your offset to zero and you re-read history. A new analytics service launched today can see every order from last year. A bug in your consumer code that corrupted state? Fix the code, reset offset, replay. *This is impossible in a delete-on-ack queue.* The log retains the messages whether or not anyone has read them; readership is just bookmarks on the side.

**It is durable by construction.** Append-only files are the easiest data structure to make crash-safe. Write, fsync, done. No indexes to corrupt, no in-place updates, no rebalancing trees. This is the same insight LSM trees use; it is the same insight write-ahead logs use; it is the same insight ledger systems use. The log is the most boring, hardest-to-screw-up storage primitive we know.

**It separates storage from delivery.** A traditional queue couples *"the message exists"* with *"someone has not consumed it yet"*. The log severs that link. A message's existence is decided by the *retention policy* of the log (keep 7 days, keep 1TB, keep forever, keep the last value per key). A message's *deliveredness* is a private fact of each consumer. This is why Kafka can be a queue, a topic, a database changelog, and an event store all at once — it is a log with different conventions layered on top.

> **Staff insight.** Kafka, Kinesis, Pulsar, and the changelogs inside Postgres, MySQL, and DynamoDB are *all* variations on this log. RabbitMQ, ActiveMQ, and SQS are *not* — they are queues that delete on ack. Both designs are valid. The log is more general; the delete-on-ack queue is simpler and cheaper for "fire one task at one worker" workloads. Knowing which family a system belongs to predicts almost every other property of it.

The log makes one assumption that, if it broke, would sink the whole design: *the log is ordered*. m3 always comes after m2. Always. Forever. That ordering is the bedrock that consumer offsets, replay, and exactly-once processing all rest on.

So the log is wonderful. But there is one tiny problem: a single append-only file lives on a single disk on a single machine. One disk, one CPU. The moment our system needs to ingest more than one machine can write, the log has to break apart — *without losing the ordering that made it useful in the first place*. That tension drives the next idea.

## 5. Partitioning The Log

One log on one machine maxes out somewhere around the write throughput of one disk (give or take, hundreds of MB/s of sequential writes on a good NVMe). For a real system — a payments stream, a click log, a CDC feed off a busy database — you need to write much more than that. So you do the obvious thing: split the log.

A **topic** in Kafka (or Kinesis "stream", or Pulsar "topic") is not one log. It is *N* independent logs, called **partitions**. Each partition lives on a specific broker (with replicas elsewhere for durability), is appended to independently, and is read independently.

```text
Topic "orders"  (4 partitions)

partition 0:  [ o0  o4  o8  o12 ... ]   ── broker A
partition 1:  [ o1  o5  o9  o13 ... ]   ── broker B
partition 2:  [ o2  o6  o10 o14 ... ]   ── broker C
partition 3:  [ o3  o7  o11 o15 ... ]   ── broker A
```

Now we can write four times as fast — at the cost of one critical property we have to be very careful about.

**Ordering is per-partition, not per-topic.** Inside partition 2, you are guaranteed `o2 < o6 < o10 < o14`. Across partitions, *no* ordering guarantee exists. The broker does not promise that `o3` (partition 3) happened before `o4` (partition 0); they are on different machines and were appended at slightly different real-world times.

This sounds like a small caveat. It is the single most important design decision in any partitioned-log system. *Whatever you put on the same partition stays ordered. Whatever you split across partitions can arrive in any order.*

So the question becomes: how does the producer decide which partition a message goes to? Three options:

1. **Round-robin / random.** Maximum write parallelism, zero ordering. Use this for things that genuinely have no ordering relationship — independent log lines, metrics samples, anonymous click events.
2. **By key (hash partition).** The producer attaches a **partition key** to each message. The broker computes `partition = hash(key) % N`. All messages with the same key land on the same partition, so they are mutually ordered. This is what you almost always want.
3. **Explicit partition.** The producer picks the partition number directly. Use this when you are doing something exotic (manual rebalancing, replaying a known partition) and know the cost.

The partition key is the heart of partition design. **Pick the key that names the ordering domain.**

| What is ordered | Partition key | Why |
|-----------------|---------------|-----|
| Updates to a user's cart | `user_id` | All cart events for one user land in one partition, in real order |
| Order events for a customer | `customer_id` | A `CREATED → PAID → SHIPPED` sequence for one order stays in order |
| Changes to a database row | primary key | CDC streams replay correctly per row |
| Per-device telemetry | `device_id` | Sensor readings stay monotonic |
| Bank account transactions | `account_id` | Critical: balance computation must see operations in order |

> **Interview gotcha.** "How do you guarantee end-to-end ordering of events?" is a trap question — *you do not, and you should not want to.* You guarantee ordering inside one ordering domain (one user, one order, one row, one account), and you make that domain the partition key. Global ordering across a partitioned log requires a single partition, which collapses your write throughput to one machine. The staff answer is to identify the smallest domain that actually needs order.

Partitioning introduces one other quiet hazard: **hot partitions**. If 0.1% of your keys produce 50% of the traffic (a power-user, a viral product, the `null` key from a bug), one partition runs hot while the others idle. Hot partitions are the single most common cause of "Kafka is slow" pages in production. Mitigations:

- Compose keys: `user_id + bucket(timestamp, 10min)` if a single user is the hot key but per-bucket ordering is acceptable.
- Salt keys: prepend a small random prefix and accept that ordering breaks (only do this when ordering is genuinely optional).
- Detect early: per-partition byte-rate dashboards should alert when one partition is more than ~3x the median.

There is a less obvious second consequence of partitioning, which we will run into immediately when we talk about consumers. If a topic has 12 partitions, and you have 8 consumers in a group, who reads which partition? Who decides? What happens when one consumer crashes? That is where the next layer of the model lives.

## 6. Consumer Groups, Offsets, and Rebalancing

A partitioned topic on its own is just storage. Real systems read with **consumer groups** — a coordinated set of processes that collectively consume a topic, with each partition exclusively owned by exactly one member of the group at a time.

This sentence packs the whole model. Read it twice. The key clause is *"each partition exclusively owned by exactly one member."*

```text
Topic "orders" — 6 partitions

Consumer group "billing" (3 consumers)

   p0 ──┐
   p1 ──┼── consumer-1
   p2 ──┘

   p3 ──┐
   p4 ──┘── consumer-2

   p5 ─────  consumer-3
```

Three consequences fall out immediately, and you should commit them to memory because they govern almost every operational decision you will make:

1. **Parallelism is capped by partition count.** If a topic has 6 partitions, the *maximum* useful consumer count in one group is 6. Add a seventh and it sits idle. This is why partition count is a capacity-planning decision made up front: you cannot easily increase it later without breaking key-to-partition mapping.
2. **Per-partition order is preserved end-to-end.** Inside one partition, one consumer thread processes records in order. So if your partition key is `customer_id`, a consumer sees all events for one customer in the order they happened, even across many consumers in the group.
3. **Multiple groups read the same partitions independently.** A second consumer group `analytics` will *also* read all 6 partitions, splitting them across its own members, tracking its own offsets. The `billing` group and the `analytics` group never see or coordinate with each other.

```text
Topic "orders"
 partitions p0..p5
       │
       ├──► consumer group "billing"     (3 consumers, owns p0..p5 among them)
       │      tracks offsets per partition
       │
       └──► consumer group "analytics"   (6 consumers, one per partition)
              tracks its own offsets, independent of billing
```

**Offsets are state.** Each consumer group remembers, per partition, "the next offset to read." That state is durable somewhere — in Kafka, it lives in a special internal topic (`__consumer_offsets`); in Kinesis it lives in DynamoDB via the KCL; in SQS the analog is the in-flight visibility timeout. Whoever owns the offset owns the truth of "where this consumer group is."

A consumer commits its offset *after* it has processed the message. This is the single most consequential choice in the consumer loop, and it is the door through which all delivery-semantics arguments enter (next beat).

```python
# canonical consumer loop — the order matters
while True:
    records = consumer.poll(timeout=1.0)
    for record in records:
        process(record)          # might fail
    consumer.commit()            # only if every process() succeeded
```

If you commit *before* processing, a crash loses the message (at-most-once). If you commit *after* processing and crash between, the message is re-delivered (at-least-once). There is no third option without help; we will get to that in the next beat.

**Rebalancing** is what happens when group membership changes — a consumer joined, a consumer crashed, a consumer's heartbeat stopped. The group coordinator (a broker) reassigns partitions to surviving members. During the rebalance, the *entire group* pauses consumption (in classic Kafka rebalance protocol; newer "cooperative" protocols only pause the affected partitions). For a few seconds, no one is reading.

```mermaid
sequenceDiagram
    participant C1 as consumer-1<br/>owns p0,p1,p2
    participant C2 as consumer-2<br/>owns p3,p4
    participant C3 as consumer-3<br/>owns p5
    participant GC as group<br/>coordinator
    C3-xGC: heartbeat stops (crash)
    Note over GC: detects session timeout
    GC->>C1: revoke p0,p1,p2 — stop consuming
    GC->>C2: revoke p3,p4 — stop consuming
    Note over C1,C2: pause (the "stop the world" rebalance)
    GC->>C1: assign p0,p1,p2,p3
    GC->>C2: assign p4,p5
    C1->>C1: resume from committed offsets
    C2->>C2: resume from committed offsets
```

Rebalances are the most common source of production weirdness:

- A consumer that GCs for longer than the session timeout (default 10–45s) gets kicked out — the broker thinks it crashed.
- A deployment that rolls one pod at a time triggers a rebalance per pod (`N` deploys = `N` rebalances = `N` brief consumption pauses). Use static membership or cooperative rebalancing to flatten this.
- A consumer that takes too long to process one batch can blow past `max.poll.interval.ms`, causing the coordinator to evict it mid-work, *before* it commits.

> **Staff signal.** When describing consumer-group design in an interview, name the failure modes: session timeout, max poll interval, rebalance cost. Mention partition count as a capacity decision and as a hard cap on parallelism. Mention that adding a partition later changes the key-to-partition mapping and breaks per-key order during the transition. These details separate "I read the Kafka tutorial" from "I have operated this."

With offsets and groups in place, we now have to confront the question that has been lurking for two beats. We have said "commit after processing means at-least-once" and "commit before means at-most-once." What do these phrases actually mean, and is there a real way to get exactly-once? That is the most misunderstood topic in this whole field, so it gets its own beat.

## 7. Delivery Semantics

When the docs say "this system provides exactly-once semantics," they are doing one of three things:

1. Lying.
2. Telling the truth about a narrow, specific operation, which you will misread as a general guarantee.
3. Defining the boundary so carefully that they have, in fact, told the truth.

The phrase "exactly-once" is the dragon at the center of every messaging discussion. Let us slay it properly, because *exactly-once is what your boss wants you to claim, at-least-once is what your system actually does, and idempotency is what you actually build*.

There are three delivery semantics. They describe what happens between a producer's write and a consumer's processing of that write, across crashes and retries.

```text
                  AT-MOST-ONCE             AT-LEAST-ONCE            EXACTLY-ONCE
                  -----------             --------------            ------------
on success:       delivered once          delivered once            delivered once
on crash:         maybe lost              delivered again           delivered (logically) once
duplicates?       never                   yes                       no
implementation:   ack before processing   ack after processing      processing + storage are
                                                                    atomically committed together
```

**At-most-once.** The consumer commits the offset *before* processing the message. If processing crashes, the offset is already advanced — the message is gone, never re-delivered. Use this only when losing a message is cheaper than processing it twice (some metrics pipelines, low-value telemetry, fire-and-forget logs).

**At-least-once.** The consumer commits the offset *after* processing. If processing succeeds but the commit fails (crash, network blip), the next poll re-reads the message and processes it again. *Duplicates are normal.* This is the default mode of essentially every production system you will encounter. SQS, Kafka without transactions, Kinesis, RabbitMQ with auto-ack off — all at-least-once.

**Exactly-once.** This requires that *the processing of the message and the recording of "I processed this message" happen atomically*. Either both happen or neither does. In a distributed system, this is provably impossible across arbitrary side effects — you cannot atomically "send an email" and "commit the offset" because the email service and the broker are different systems with no shared transaction. So "exactly-once" is always exactly-once within some *boundary* — typically when the side effect of processing is a write to a system that can participate in a transaction with the broker, or when the side effect is idempotent (which is just at-least-once dressed up).

Kafka's "exactly-once semantics" (EOS) is the cleanest real example. It works because Kafka brokers offer transactions: producer writes, offset commits, and other Kafka writes can be wrapped in one atomic transaction. So a stream processor that reads from topic A and writes to topic B can do `{read offset, write to B, commit offset}` atomically. Exactly-once, *but only when the side effect lives in the same Kafka cluster*. The moment you also send an email or write to MySQL, you are back in at-least-once territory for that side effect.

```mermaid
flowchart TB
    A[Message arrives] --> B{What ack timing?}
    B -- before processing --> C[at-most-once<br/>crash loses message]
    B -- after processing --> D[at-least-once<br/>crash duplicates message]
    B -- transactionally with side effect --> E[exactly-once<br/>only within a shared txn boundary]

    style E stroke-dasharray:5 5
```

The dotted box is doing a lot of work. Exactly-once across two unrelated systems requires two-phase commit, which has its own availability and complexity costs that almost no production system pays. So in practice, the playbook is:

1. **Pick at-least-once** as the default delivery semantics.
2. **Make every consumer idempotent.** That is, processing the same message twice produces the same end state as processing it once.
3. **Use exactly-once only inside one boundary** where the broker offers it (Kafka transactions for Kafka-to-Kafka, database transactions for outbox-to-DB).

Step 2 is the move that turns at-least-once into something the business can rely on. It deserves the next beat.

> **Interview gotcha.** When someone asks "does your system give exactly-once?", the staff-grade answer is: *"The broker gives at-least-once. The consumer is idempotent on `event_id`, so the observable end-state is exactly-once even when the broker re-delivers."* This is the truth, and it tells the interviewer you know that the guarantee lives in your code, not in a checkbox in a vendor's UI.

## 8. Idempotency: The Practical Workaround

If exactly-once is mostly a marketing word and the broker re-delivers on every crash, every retry, every rebalance, then the entire correctness of your system depends on one property of your consumer code: **processing the same message twice has the same effect as processing it once**. That property is idempotency, and it is the real workhorse of production messaging.

A non-idempotent consumer is a time bomb. Consider the difference:

```python
# NOT idempotent — re-delivery doubles the user's balance
def on_credit(event):
    db.execute("UPDATE accounts SET balance = balance + ? WHERE id = ?",
               event.amount, event.account_id)

# idempotent — re-delivery is a no-op
def on_credit(event):
    db.execute("""
        INSERT INTO ledger (event_id, account_id, amount)
        VALUES (?, ?, ?)
        ON CONFLICT (event_id) DO NOTHING
    """, event.event_id, event.account_id, event.amount)
```

The first one is the bug your post-mortem will be about. The second one is correct under any number of redeliveries, in any order, with any concurrency. The difference is one column: `event_id`, a stable identifier the producer puts on every message it emits.

There are three flavors of idempotent design, in increasing order of effort:

**1. Natural idempotency (the gift).** Some operations are idempotent without any work. `SET balance = 100` is naturally idempotent: running it twice ends in the same state as running it once. `UPDATE user SET email = ?` is naturally idempotent on the same input. If your domain can be modeled as state mutations, prefer it.

**2. Dedup table (the workhorse).** Add an `event_id` to every event. The consumer's first action on each event is to check a dedup table — "have I processed `event_id = 0xabc...` before?" If yes, skip. If no, process and insert into the dedup table. To prevent races between the check and the work, do both in one transaction.

```sql
BEGIN;
INSERT INTO processed_events (event_id) VALUES (?);  -- fails if dup
-- ... do the actual work ...
COMMIT;
```

The dedup table grows forever, so you also need a retention policy on it (TTL by date, or by offset position). The TTL has to exceed the maximum re-delivery window of the broker, otherwise you can dedupe an old event that arrives late.

**3. Idempotency keys at the API edge.** When the producer is doing a side effect against an external API (a payment, an email send), the *external API* needs to be idempotent too. Standard pattern: the producer attaches an `Idempotency-Key` HTTP header (Stripe popularized this). The external service stores `{key → result}` and returns the same result on retries. This pushes the dedup all the way to the system of record for the side effect.

```mermaid
flowchart LR
    A[Broker re-delivers<br/>same event] --> B[Consumer]
    B --> C{event_id seen?}
    C -- yes --> D[skip]
    C -- no --> E[record event_id +<br/>do work atomically]
    E --> F[Side effect:<br/>idempotent by key]
```

The single most important question to ask of a producer is **"what does the `event_id` mean?"** The answer determines what counts as a duplicate.

- If `event_id = uuid()` at *publish* time, two re-publishes of the "same" business event are different IDs. The dedup catches broker re-deliveries but not producer-side double-fires.
- If `event_id = hash(business_key + occurrence)` — for example, `hash(order_id + "PAID")` — then both broker re-deliveries *and* producer re-publishes collapse to the same ID. This is almost always what you want.

> **Interview gotcha.** Whenever an interviewer pushes on "what happens if the network blips between processing and ack-ing", the answer is *not* "we use transactions everywhere." The answer is: "the broker re-delivers, the consumer sees a duplicate `event_id`, the dedup table rejects it, observable behavior is unchanged." Staff signal is naming the dedup table, its retention, and the choice of stable `event_id`.

Idempotency closes the loop on delivery semantics. Before we ask whether consumers can keep up, one more contract problem appears: can every consumer safely understand the event in the first place?

## 9. Event Contracts And Schema Evolution

Idempotency makes retries safe. It does not make events understandable.

That sounds like a small distinction until the system has twenty producers, eighty consumers, three languages, two mobile apps, and a warehouse pipeline that replays last month's data every morning. At that point, the event is no longer just a blob in Kafka. It is an API contract with worse failure modes than a normal API, because old events remain in the log and new consumers may read them years later.

Every durable event has two contracts:

| Layer | What it defines | Why it matters |
|-------|-----------------|----------------|
| **Envelope** | Metadata around the event | Lets infrastructure route, dedupe, trace, authorize, and replay safely |
| **Payload** | Domain fact carried by the event | Lets consumers understand the business meaning without depending on producer internals |

A good envelope is boring and consistent:

```json
{
  "event_id": "order-123:paid:v1",
  "event_type": "OrderPaid",
  "schema_version": 3,
  "producer": "payments-service",
  "occurred_at": "2026-05-22T10:15:30Z",
  "partition_key": "order-123",
  "trace_id": "8f2c...",
  "tenant_id": "tenant-a"
}
```

Each field earns its place. `event_id` supports idempotency. `event_type` tells the consumer what happened. `schema_version` tells the decoder how to read it. `occurred_at` supports event-time processing. `partition_key` explains the ordering domain. `producer` and `trace_id` make incidents debuggable. `tenant_id` matters for authorization, quotas, and blast-radius analysis.

The payload should describe a domain fact, not a database row mutation, unless this is explicitly a CDC topic. Compare the two:

```text
// leaky physical event
{"table":"orders","op":"u","columns":{"status":"PAID","updated_at":"..."}}

// domain event
{"order_id":"order-123","payment_id":"pay-789","amount_cents":4999,"currency":"USD"}
```

The first is useful for replication and analytics, but it exposes the producer's storage shape. The second is better as an inter-service contract because it says what happened in the business. This is the same reason CDC is powerful but dangerous as a service boundary: it gives consumers facts cheaply, but the facts are physical unless you deliberately publish a domain event.

For a small system, JSON plus discipline is fine. For a large system, discipline is not enough. You need a schema registry.

A **schema registry** stores named, versioned schemas for events and enforces compatibility rules before producers can publish incompatible data. Avro and Protobuf are the common formats; the format matters less than the enforcement. The registry prevents a producer from casually changing `amount_cents` from integer to string and turning every downstream consumer into a poison-pill generator.

The compatibility modes are the practical vocabulary:

| Mode | What it protects | Typical use |
|------|------------------|-------------|
| **Backward compatible** | New consumers can read old events | Add optional fields, keep old data readable |
| **Forward compatible** | Old consumers can read new events | Avoid breaking consumers during producer rollout |
| **Full compatible** | Both old and new consumers can read both shapes | Inter-service topics with many independent teams |
| **None** | Nothing | Private scratch topics, never shared contracts |

The safest default for shared business events is full compatibility, or backward compatibility with a deliberate rollout plan. Required-field additions, type changes, field renames, and semantic changes should be treated as breaking changes. The trap is thinking "the schema still parses" means "the event means the same thing." It does not. Changing `OrderPaid` from "payment authorized" to "money captured" can break consumers even if every field name stays identical.

A staff-level event contract names ownership, not just shape:

| Contract question | Staff answer |
|-------------------|--------------|
| Who owns this topic? | One team owns schema, compatibility, retention, and deprecation |
| What is the source of truth? | Event log, outbox table, business database, or external system |
| Is replay safe? | Consumers are idempotent and side effects have dedup keys |
| What is retained? | Hot retention, cold retention, deletion policy, compliance constraints |
| What data is forbidden? | Raw credentials, high-risk PII, large blobs, and secrets |
| How is it deprecated? | New version published, consumers migrated, old topic frozen, then removed |

> **Staff signal.** When a system has many producers and consumers, say: "The topic is an API. I would define an envelope, publish Avro or Protobuf schemas through a registry, enforce full or backward compatibility, assign topic ownership, and make replay safety part of the contract." That sentence is more useful than naming Kafka one more time.

Now the next failure mode becomes obvious. If the event contract is wrong, the consumer may not merely lag. It may crash on the same record forever. That takes us to backpressure, retries, and poison messages.

## 10. Backpressure, Retries, DLQs, and Poison Pills

A broker accepts messages at the rate the producer writes. A consumer drains messages at the rate the consumer can process. When the producer rate exceeds the consumer rate for any sustained period, the gap between "latest offset" and "consumer's committed offset" grows. That gap has a name: **lag**.

```text
partition log:  [ o0  o1  o2  ...  o998  o999 ]
                          ^                    ^
                      consumer's            latest written
                      committed offset      (the head)
                      = 100

                  lag = 999 - 100 = 899 messages behind
```

Lag is the most important number on any streaming dashboard. It is the *time machine* of the system: low lag means consumers are near-real-time, growing lag means trouble is brewing, flat-but-non-zero lag means the consumer is keeping up at a slight delay, and a lag spike during a deploy is normal. Lag in *messages* is a starting point, but lag in *time* — "how stale is the freshest record the consumer has processed?" — is the number you should actually alert on. A consumer that is 1M records behind on a low-traffic topic might be 4 hours stale; the same number on a fire-hose topic might be 30 seconds.

The way the broker handles lag splits the field again.

**Log-based brokers (Kafka, Kinesis, Pulsar).** Lag is fine. Records sit in the log until retention kicks in, regardless of whether anyone has read them. A slow consumer means lag, not back-pressure on the producer. The risk is data loss only if lag exceeds retention — your consumer falls so far behind that records age out before they are read.

**Queue brokers (RabbitMQ, ActiveMQ).** Lag is the queue depth. The broker holds the un-acked messages in memory or on disk, and at some point it pushes back: either it spills to disk and slows down, or it refuses new writes, or it OOMs. RabbitMQ has explicit flow control and memory alarms that block publishers when consumers cannot keep up.

This difference shapes how you reason about back-pressure:

| Broker family | Slow consumer effect | Pressure on producer | Retention bound |
|---------------|----------------------|----------------------|-----------------|
| Log (Kafka)   | Lag grows | None until disk fills | Time or bytes — records age out |
| Queue (Rabbit/SQS) | Queue depth grows | Eventually backpressure or refuse writes | Messages live until acked or TTL |

A failing consumer is not just slow — it is wrong. It throws an exception on a specific message and cannot make progress. If you naively re-try forever, the broker re-delivers the same broken message in a tight loop. That message is a **poison pill** — a record the consumer cannot process, blocking every record behind it on the same partition.

The standard mitigation is the **dead-letter queue (DLQ)** — a separate topic (or queue) the consumer dumps a message into after some number of failed attempts. The main consumer moves on. An operator can inspect the DLQ later, fix the bug, and replay.

```mermaid
flowchart LR
    A[main topic<br/>'orders'] --> B[consumer]
    B -- success --> C[commit offset]
    B -- transient error<br/>retry N times --> B
    B -- still failing after N --> D[DLQ topic<br/>'orders.dlq']
    D --> E[ops investigation<br/>fix, replay]
```

There are three retry shapes you will see:

**1. In-process retry with backoff.** The consumer retries the same message a few times (with exponential backoff) before giving up. Cheap, but blocks the partition while retrying. Good for transient errors (database connection blip).

**2. Retry topic.** The consumer publishes the failed message to a *separate* topic with a delay, freeing the main partition. A delayed-retry consumer reads from the retry topic after, say, 30 seconds. You can chain retry topics with increasing delays (5s, 30s, 5min, 1hr) before the DLQ. This is the standard pattern for Kafka where in-broker delays do not exist.

**3. Visibility timeout (SQS-style).** The broker hands the message to a consumer with a visibility timeout (say, 30s). If the consumer does not ack in 30s, the broker re-makes the message visible to *some* consumer. After N failed deliveries, SQS automatically moves the message to a configured DLQ. This is cleaner than the retry-topic dance, and it is one of the reasons SQS is so pleasant for plain task queues.

```mermaid
flowchart TB
    subgraph SQS["SQS-style queue (visibility timeout)"]
        M["message<br/>receiveCount=0"] -->|deliver| C1[consumer A]
        C1 -. crash, no ack .-> M2["message back to queue<br/>receiveCount=1"]
        M2 -->|deliver| C2[consumer B]
        C2 -. fails .-> M3["receiveCount=2"]
        M3 -->|deliver| C3[consumer C]
        C3 -. fails, hits max .-> DLQ[DLQ]
    end
```

**Poison pills hide in surprising places.** The most common ones in practice:

- **Schema mismatch.** Producer rolled out a new field shape; consumer deserialization throws. Every record after the rollout is a poison pill until you redeploy the consumer.
- **Bad partition data.** A specific `customer_id` triggers a bug (null in a "shouldn't be null" field), and *every* event for that customer poisons the consumer that owns that partition. Head-of-line blocking on the next beat.
- **External dependency down.** Consumer calls a payment API; API is 500-ing. Every message looks like a failure. Distinguishing this from a poison pill (a single bad message) matters — you do not want to DLQ a million good messages because Stripe is having an outage. The retry logic should differentiate "infra error: keep retrying for hours" from "data error: DLQ after N attempts".

> **Staff signal.** When asked about consumer reliability, name three failure modes (transient, poison, dependency outage) and three retry shapes (in-process, retry-topic, visibility-timeout). Mention that DLQs need their own monitoring — a silent, growing DLQ is a half-finished design, because nobody is reading it.

DLQ design also exposes a subtle ordering question: when you DLQ message `o42` and process `o43`, you have committed offset 43 *without* having truly handled `o42`. For a downstream system that depends on per-key order, this might be wrong. For most domains it is fine — the bad record is parked, the rest of the stream flows. But it is worth naming the trade-off explicitly. Which is the perfect bridge to the next gotcha.

## 11. Ordering Pitfalls: Head-of-Line Blocking

Order is the most-promised, least-understood property in messaging. We have already met one form of it: per-partition order. Now meet the dark side: one slow record in one partition stalls every record behind it.

This is **head-of-line blocking**. The consumer is single-threaded per partition by design (because otherwise per-partition order would break). So if record `o42` takes 30 seconds to process — slow API, big payload, retry loop — then `o43`, `o44`, `o45` all wait, even if they would have processed in 10ms each.

```text
partition p2:  [ o40 ][ o41 ][ o42 slow ][ o43 ][ o44 ][ o45 ]
                  ^      ^         ^         |
                  done   done   processing   stalled (waiting for o42)
                                                  stalled
                                                         stalled
```

This is fine if everything is fast. It is catastrophic when one tenant, one key, one bad message gums up a partition for minutes while the rest of the topic flows freely. From the consumer's perspective, lag on `p2` is growing while `p0`, `p1`, `p3` are healthy. The fix is rarely "make consumers faster"; the fix is one of:

**1. More partitions, finer keys.** Spread the work across more partitions so that one slow key only affects one. If `customer_id` is the partition key and one whale customer dominates, change the key to `customer_id + product_id` (assuming per-product-per-customer order is acceptable). Smaller ordering domains = fewer victims when one stalls.

**2. Parallelize within a partition by sub-key.** A single consumer reads the partition in order but dispatches work to a *pool* of workers, hashed by some sub-key (a second identifier inside the message). Order is preserved *per sub-key*, parallelism is recovered. The Confluent "parallel consumer" pattern is exactly this. You give up strict per-partition order for per-sub-key order, which is usually what your domain actually needs.

```text
partition p2 (one consumer thread reading in order)
   │
   ▼ dispatch by sub-key (e.g. order_id)
 ┌──────────────────────────┐
 │ worker pool              │
 │  order=A → worker 1       │
 │  order=B → worker 2       │
 │  order=C → worker 3       │
 │  order=A → worker 1 (in order)
 └──────────────────────────┘
```

**3. Skip and DLQ aggressively.** Decide in advance how long a single message is allowed to take. If it exceeds, DLQ it, commit, move on. This is the right answer when the cost of stalling the partition exceeds the cost of one record landing in a DLQ.

**4. Accept the trade-off and document it.** Sometimes head-of-line blocking is the correct behavior — you *want* a stuck order to stall its own customer's stream because re-ordering would corrupt state. Make this a deliberate decision, not a hidden assumption.

A subtler ordering pitfall: **order across topics is undefined**. If `Checkout` writes `OrderCreated` to topic A and `PaymentRequested` to topic B for the same order, a downstream consumer reading both topics has no built-in guarantee that it sees `OrderCreated` first. Even if `OrderCreated` was published one millisecond earlier, network paths and consumer scheduling are independent. This is where teams introduce "happens-before" mistakes that surface as flaky tests for months. The fix is to either:

- Put both events on the *same* topic, same partition key. They share a partition; order is preserved.
- Make the consumer order-tolerant — buffer until the prerequisite arrives, or model state machines that accept events out of order ("ignore PaymentRequested if OrderCreated not yet seen, re-process when it arrives").

A third pitfall lives at the producer: **producer retries can reorder**. If a producer sends `m1`, the broker is slow to ack, the producer times out and retries, then `m2` was sent meanwhile and was acked first, the broker can persist them as `m2, m1`. Kafka's idempotent producer fixes this by attaching a sequence number per partition, but you have to *enable* it (`enable.idempotence=true`) and accept slightly higher latency. Plenty of production Kafka setups have this turned off and quietly suffer occasional reordering on the wire that they attribute to "weirdness."

> **Interview gotcha.** When discussing "ordered delivery," always name three levels: per-partition (the broker promises it), per-key (you achieve it by choosing partition key), and global (you cannot have it at scale, and asking for it is a smell). Then name head-of-line blocking as the cost of per-partition order, and idempotent producers as the cost of producer retries. This is what staff-level ordering hygiene sounds like.

We have now talked enough about the abstractions that we can tell vendor stories without confusion. Time to put the major systems on one table and explain when each one is the right tool.

## 12. The Landscape: Kafka, RabbitMQ, SQS, Kinesis, Pulsar

You have built enough mental scaffolding to read this table without it being a dump of trivia. Each row is a system; each column is a property; the differences are explained by the choices each system made on the primitives we just walked through.

| | **Kafka** | **RabbitMQ** | **SQS** | **Kinesis** | **Pulsar** |
|---|---|---|---|---|---|
| Family | Log | Queue (AMQP) | Queue | Log | Log + Queue (hybrid) |
| Ordering | Per partition | Per queue (FIFO if single consumer) | Per FIFO queue / per group ID | Per shard | Per partition |
| Retention | Time/size based, retains after read | Deletes on ack | 14 day max, deletes on ack | 24h default, up to 365 days | Time/size based; tiered to long-term storage |
| Replay | Yes (reset offset) | No (gone after ack) | No (gone after delete) | Yes (within retention) | Yes |
| Throughput | Very high | Medium | Medium (high with batching) | High | Very high |
| Latency (p99) | 5–50 ms | sub-ms to 10 ms | tens of ms (it's HTTP) | ~70 ms | low ms |
| Delivery | At-least-once; exactly-once intra-cluster | At-least-once | At-least-once (standard) / FIFO mode | At-least-once | At-least-once; exactly-once with txns |
| Consumer model | Pull (consumer groups) | Push (smart broker) | Long-poll pull | Pull (KCL) | Pull or push |
| Ops cost | High (ZK/KRaft, partitions, ISR) | Medium | Zero (managed) | Zero (managed) | High (BookKeeper + brokers) |
| Best fit | Streams, CDC, event sourcing, high-throughput pipelines | RPC-ish task fan-out, complex routing, low-latency RPC | Background jobs, decoupling in AWS, "send and forget" | AWS-native streams when you do not want Kafka ops | Multi-tenant streams, geo-replication, queue+stream in one system |

The crucial framing for staff-level interviews: do **not** memorize this table as facts to recite. Memorize the *families* and the *consequences*.

**Log family (Kafka, Kinesis, Pulsar).** Append-only partitions, retention by time/size, consumers track offsets, replay is free. Use when you need stream processing, replay, multiple independent consumers of the same data, or to be the system of record for events.

**Queue family (RabbitMQ, SQS).** Delete on ack, "deliver each message to one worker," routing intelligence in the broker. Use when you have *task work* — a job to be done by one worker, no replay needed, and the consumer is the only one that cares.

**Hybrid (Pulsar, sometimes Kafka with patterns).** Tries to give you both. Useful in multi-tenant or geo-distributed setups where you want to pay for one piece of infra.

Decision rubric — when you are asked "what would you use here?":

```mermaid
flowchart TB
    Q[Need messaging] --> A{multi-consumer<br/>or replay?}
    A -- yes --> B{operating cost matters?}
    A -- no --> C{managed AWS or own ops?}
    B -- low ops --> D[Kinesis]
    B -- own it --> E[Kafka]
    C -- managed --> F[SQS]
    C -- routing complexity --> G[RabbitMQ]
    B -- multi-tenant /<br/>geo --> H[Pulsar]
```

A few opinionated heuristics that age well:

- **Kafka is the right answer about 60% of the time** in modern back-ends because event sourcing, CDC, analytics, and microservice fan-out all want a log. The cost is real operational complexity.
- **SQS is the right answer for "I have a task and one worker should do it."** If you do not need replay, multiple consumers, or ordering, you almost never need Kafka. The pull toward Kafka is often architectural vanity.
- **RabbitMQ wins when routing is rich** — header-based routing, topic patterns, RPC-style request/reply with a reply queue, low single-digit ms latency. It is a fantastic middleware that has been quietly running banks for two decades.
- **Kinesis wins when you are all-in on AWS** and Kafka ops feel like an own-goal. MSK exists (managed Kafka on AWS) but is still notably more work than Kinesis.
- **Pulsar wins multi-tenant, geo, and very-long-retention scenarios** because BookKeeper separates serving from storage. It also loses some maturity battles to Kafka in tooling.

> **Interview gotcha.** "Why did you pick Kafka here?" The bad answer: "It is the industry standard." The good answer: "We needed three downstream services to consume the same stream independently, with the ability to replay a year of history for analytics. That points to the log family. Within the log family, we picked Kafka over Kinesis because we wanted retention beyond 365 days and exactly-once semantics for the stream-processing topology." Staff signal is naming the *property* that forced the choice, not the brand.

## 13. Retention Cost And Tiered Storage

Replay sounds free because the API is simple: reset the offset and read again. The bytes are not free.

This is the cost model that should run in your head any time someone asks for long retention:

```text
storage = ingest_rate * retention_window * replication_factor
```

At 10 MB/s, seven days of retention is:

```text
10 MB/s * 604800 seconds = about 6 TB raw
with replication factor 3 = about 18 TB of cluster disk
```

At the same ingest rate, thirty days is about 26 TB raw, or about 78 TB with replication factor 3. That is before index overhead, compaction overhead, spare capacity, cross-region replication, backups, and the fact that brokers need free disk to survive spikes. "Keep 30 days in Kafka" is not a line item. It is an infrastructure decision.

The design move is to separate retention by temperature:

| Tier | Where it lives | Optimized for | Trade-off |
|------|----------------|---------------|-----------|
| **Hot** | Broker local disk | Low-latency consumers and recent replay | Expensive, capacity-sensitive |
| **Warm** | Broker-managed remote/object storage | Long replay window at lower cost | Slower reads, more network dependency |
| **Cold** | Data lake or archive storage | Compliance, offline backfill, analytics | Not a normal consumer replay path |

Tiered storage keeps recent segments on broker disks and moves older segments to cheaper object storage such as S3 or an equivalent blob store. Kafka tiered storage, Pulsar's separated storage model, and managed cloud stream retention features are all versions of the same idea: keep brokers small enough to serve live traffic, but keep history somewhere cheaper.

Tiered storage changes the trade-off, not the invariant. You still need to answer:

| Question | Why it matters |
|----------|----------------|
| How far back can consumers replay from the broker API? | Determines whether backfills are self-service or require data engineering help |
| How slow is old replay allowed to be? | Remote storage reads can be much slower than hot partition reads |
| Who pays for replay storms? | A new consumer reprocessing 30 days can saturate brokers, object storage, and downstream databases |
| What is the deletion policy? | Retention may be constrained by compliance, PII, or customer deletion requests |
| Is the log the source of truth? | Replayable history is not the same thing as event sourcing |

That last line is a common interview trap. If you can replay seven days of Kafka events, you have replayable event history. You do **not** automatically have event sourcing. In event sourcing, the event log is the source of truth for business state, and current state is a projection. Many Kafka pipelines are not event-sourced at all; the source of truth is still Postgres, and Kafka is a distribution log.

> **Staff signal.** When asked about replay, add the cost sentence: "Replay is bounded by retention, and retention is a storage bill. I would keep recent data hot on brokers, push older segments to tiered object storage if long backfills matter, and protect the cluster from replay storms with quotas or isolated backfill consumers." That is the difference between saying "Kafka can replay" and designing a system that survives replay.

So far the consumer has been "a process that reads a message and does a thing." That is fine for queues. But once you have a log, a much richer style of computing becomes possible — *stream processing*, where the consumer treats the stream as a never-ending input table and continuously produces outputs. That world has its own primitives.

## 14. Stream Processing Primitives

A consumer that reads a record, calls an API, and commits is a **stateless** consumer. It treats each record in isolation. A consumer that counts events per minute, joins two streams, or maintains a leaderboard is **stateful** — it has to remember things between records. Stream processing is the discipline of building stateful consumers that are correct under retries, lateness, and failures.

Modern stream processors — Kafka Streams, Flink, Spark Structured Streaming, ksqlDB — all expose roughly the same primitive vocabulary. Knowing the words gives you the model.

**Stateless transforms.** `map`, `filter`, `flatMap`. These are pure functions per record; they need no memory. Re-running is trivial.

**Aggregations and joins (stateful).** "Count clicks per user per minute." "Join orders with shipments on `order_id` within 24 hours." The processor maintains an internal **state store** keyed by something — typically the partition key — that holds intermediate results. The state store is *itself* backed by a changelog topic so it can be rebuilt on failure (this is how Kafka Streams achieves fault tolerance — state is just a materialized view of a compacted topic).

**Windowing.** Aggregations over infinite streams need bounds. A window says "aggregate the records that fall in this slice of time." The three flavors you will be quizzed on:

```text
TUMBLING (non-overlapping, fixed)        HOPPING / SLIDING (overlapping)
[ 12:00 — 12:05 ][ 12:05 — 12:10 ]...    [ 12:00 — 12:05 ]
                                              [ 12:01 — 12:06 ]
each event in exactly one window                  [ 12:02 — 12:07 ]
                                         each event in multiple windows

SESSION (gap-defined, variable length)
[ ev ev ev ][gap >30s][ ev ev ev ev ]
   one session              another session
window closes after inactivity gap
```

Choosing a window is a domain choice. "Hourly billing" → tumbling. "5-minute rolling click-rate alarm" → hopping with overlap. "Per-user-session funnel" → session window keyed by user.

**Event time vs processing time.** This is the trap nobody talks about until it bites. Two clocks exist in a streaming pipeline:

- **Event time:** the timestamp inside the record, set by the producer ("when the click actually happened").
- **Processing time:** the wall-clock time at which the consumer happens to see the record.

These drift. A mobile client uploads a 3-hour-old batch of events because the user was on a plane. The processor sees those events *now* but their event time is hours ago. Should they go in the *current* window (processing-time semantics — easy, sometimes wrong) or the *3-hour-old* window (event-time semantics — correct, harder)?

Event-time is almost always what you want for correctness. It introduces a question: when do we "close" a window if late events might still arrive? You cannot wait forever (you want to emit results), but if you close too early you drop the late events.

**Watermarks** are how stream processors answer this. A watermark of "12:05" means *"the processor believes it has seen all events with event-time ≤ 12:05"*. When the watermark passes the end of a window, the window fires. Late events arriving after the watermark have a few configurable fates:

- Dropped (simple, lossy).
- Routed to a side output (a "late data" stream).
- Window is re-opened, recomputed, and emits an update (most correct, most complex).

```mermaid
flowchart LR
    A[event time 12:03<br/>arrives at 12:04] --> W[Window<br/>12:00 — 12:05]
    B[event time 12:04<br/>arrives at 12:06] --> W
    C[watermark<br/>reaches 12:05] --> F[Fire window output]
    D[event time 12:04<br/>arrives at 12:10] --> L{Late!}
    L -- drop --> X[lost]
    L -- side output --> S[late stream]
    L -- update --> U[re-emit window result]
```

**Stream-table duality.** A stream is a log of changes; a table is the current state. Each can be derived from the other:

- Stream → Table: replay the log, applying each change. The "current view" emerges.
- Table → Stream: capture each change as it happens. The log emerges.

This is the same idea CDC uses (table → stream of row changes) and the same idea event-sourcing uses (stream of events → table of current state). Kafka Streams formalizes it with `KStream` (the log) and `KTable` (the materialized view). Many real-world problems become trivial once you see them through this lens: "I want a real-time leaderboard" is *"a KTable keyed by player, aggregating the KStream of score events."*

**Compacted topics.** A normal Kafka topic retains records by time. A *compacted* topic retains the *latest record per key*. It is a stream encoding of a table — the log of "current values." Run compaction on a topic of `(user_id, profile)` records, and the topic itself becomes the user-profile database, replayable into any consumer that wants its own materialized copy. This is the substrate of Kafka Streams' state stores and of most "topic-as-source-of-truth" designs.

> **Staff signal.** When describing a stream-processing pipeline, name *event time*, *watermarks*, *the state backend*, and *what happens to late events*. Engineers who learned streams from a tutorial only know "tumbling vs sliding"; engineers who have shipped a Flink job know that watermarks are where the bugs live.

The primitives are abstract. They show up in real production patterns that have names — outbox, CDC, event sourcing, CQRS — and those patterns are what an interviewer will want you to draw on a whiteboard. That is the next beat.

## 15. Production Patterns: Outbox, CDC, Event Sourcing, CQRS

Four patterns come up in essentially every staff-level system-design interview that touches messaging. They are all answers to one underlying problem: **how do I atomically update my database and emit an event?**

That sentence sounds harmless. It is the deepest hole in distributed systems. It is called the **dual-write problem** and you will hit it the second time you ever try to integrate a database with a message broker.

```python
# the dual-write bug
def place_order(order):
    db.insert(order)                       # 1. write to DB
    broker.publish("OrderCreated", order)  # 2. publish event
    # what happens if step 2 fails after step 1 succeeds?
    # or step 1 commits and the process crashes before step 2?
    # → DB has the order, no one downstream knows it exists
    # → state diverges, silently, forever
```

You cannot atomically write to two different systems. They have no shared transaction. Reversing the order does not help — you might publish an event for an order that never persisted. The bug is structural, not a coding mistake. The patterns below are the four well-known ways out.

### 15.1 Transactional Outbox

The cleanest, most common, most "boring" solution. **Write the event to the same database, in the same transaction, as the business data.** Then a separate process tails that table and publishes the events to the broker.

```mermaid
flowchart LR
    A[Service] -- one DB transaction --> B[(DB)]
    B -- "orders table<br/>outbox table" --> B
    P[Outbox poller<br/>or CDC reader] -- reads new outbox rows --> B
    P --> K[Broker / Kafka]
    K --> C[Consumers]
```

```sql
BEGIN;
  INSERT INTO orders (...) VALUES (...);
  INSERT INTO outbox (event_id, topic, payload, status)
       VALUES (gen_uuid(), 'OrderCreated', '{...}', 'PENDING');
COMMIT;
```

The transaction guarantees: order and outbox row are persisted together, or neither is. A separate worker polls `outbox WHERE status = 'PENDING'`, publishes to the broker, and marks `status = 'SENT'`. If the worker crashes between publish and mark, the next poll re-sends — at-least-once delivery downstream, which is fine because consumers are idempotent on `event_id`.

The trade-off: the outbox table is hot — every transactional write touches it. Index `status` carefully, batch the polling, archive old rows. Some teams skip the polling and use **CDC** (next pattern) to tail the outbox table directly, which removes the need for a custom poller.

### 15.2 Change Data Capture (CDC)

Instead of writing events explicitly, *let the database itself be the event source*. Most modern databases write a transaction log (Postgres WAL, MySQL binlog, MongoDB oplog, DynamoDB streams). A CDC tool — Debezium is the canonical one — reads that log and publishes each row change as an event to Kafka.

```mermaid
flowchart LR
    A[Service] -- normal writes --> B[(Postgres)]
    B -- WAL --> D[Debezium]
    D --> K[Kafka topic<br/>per table]
    K --> C[Consumers]
```

Power: zero application code change. Every existing service that writes to the database produces events for free. Order is preserved per row (you partition the Kafka topic by primary key).

Cost: the events you emit reflect the *physical schema*, not the *domain*. A consumer subscribing to `users` CDC sees raw column changes, including ones it does not care about (`last_login_at` updated 50 times an hour). Schema migrations on the DB ripple to consumers immediately, with no API contract in between. CDC works best as an *infrastructure* feed (replicating to a data warehouse, building a read replica in a different shape) rather than as an inter-service API.

The combo move: **CDC the outbox table.** Application writes business event into the outbox in a transaction. Debezium tails the outbox table from the WAL. You get atomic write semantics from the transaction *and* you avoid running a polling worker. This is the dominant production pattern for "I have a relational DB and need to emit events reliably."

### 15.3 Event Sourcing

Step further: **do not store current state. Store the events that led to it.** The system of record becomes an append-only log of facts; current state is a *projection* you can rebuild at any time by replaying.

```text
events log:  [ AccountOpened(a1) ][ Deposited(a1, 100) ][ Withdrew(a1, 30) ]
                       │                    │                     │
                       └──────► project ────┴─────────────────────┘
                                          ▼
                              { a1: balance=70 }   (current state, derived)
```

Wins:

- **Audit by construction.** Every state change is a permanent record. Compliance teams love event-sourced systems.
- **Time travel.** Replay to any past timestamp.
- **Multiple views from one source.** Build a read model for the API, another for analytics, another for ML, all from the same log.
- **Bug fixes are replayable.** Found a bug in the projection? Fix the code, drop the read model, replay the log. The truth is intact.

Costs:

- **Schema evolution is harder.** Old events live forever in the log. You must be able to deserialize them in five years. Upcasters, versioned events, and discipline are required.
- **Mental model is foreign.** Many engineers think in terms of mutable rows; events feel inverted.
- **Queries on current state need projections.** "Get the user by email" cannot be answered from the log directly; you need a projection.

Event sourcing pairs naturally with Kafka (especially with compacted topics, which can also store latest-value materializations) and with stream processors that maintain projections continuously.

### 15.4 CQRS (Command Query Responsibility Segregation)

**Reads and writes use different models.** Writes go to a normalized, transactional write store (often event-sourced, often relational). Reads go to one or more denormalized, query-optimized read stores (Elasticsearch for search, a read-replica for browsing, a cache for hot data, a graph DB for relationships). A stream — usually CDC or the event log — keeps the read models in sync with the write store.

```mermaid
flowchart LR
    U[User] -- command/write --> S[Service]
    S -- writes --> W[(Write store /<br/>event log)]
    W -- stream / CDC --> P["Projector(s)"]
    P --> R1[(Search index)]
    P --> R2[(Read replica)]
    P --> R3[(Cache)]
    U -- query/read --> R1
    U -- query/read --> R2
    U -- query/read --> R3
```

The bet is: read models are eventually consistent with the write model (typically milliseconds to seconds of lag), and that is fine for the vast majority of UI use cases. You gain freedom to model each read store for its own query shape, scale them independently, and rebuild them at will from the write model. You lose strong read-your-writes guarantees unless you take extra steps (read from the write store after a write, or attach an event version the client polls until visible).

CQRS is rarely an application-wide architecture. It is usually applied to one bounded context where reads heavily outnumber writes and query patterns are diverse — a product catalog, a search-heavy listing page, a complex dashboard.

### 15.5 The Four-In-A-Row

These patterns are not alternatives. A real system uses several at once:

```mermaid
flowchart LR
    S[Service] -- txn write --> DB[(Postgres<br/>+ outbox)]
    DB -- WAL --> CDC[Debezium]
    CDC --> K[Kafka topics]
    K --> ES[(Search index)]
    K --> RD[(Read replica)]
    K --> AN[(Warehouse)]
    K --> EX[Other service]
```

This is the "modern boring backend": Postgres for transactional truth, an outbox table for the events that other systems care about, Debezium reading the WAL into Kafka, and many independent consumers materializing whatever read shape they need. Each piece is well-understood. Together they solve the dual-write problem cleanly.

> **Interview gotcha.** When asked "how do you emit an event when an order is placed?", do not jump to "publish to Kafka." Walk through the dual-write problem first, then propose transactional outbox. Mention that CDC is the alternative when you do not want a polling worker. This is a fast, reliable way to flash staff signal: you know *why* the outbox exists, not just that it does.

The patterns are clean on a whiteboard. Production is not. The next beat is a tour of how these systems actually fail, because half of staff-level signal in this domain is naming failure modes by the time the interviewer is done drawing the happy path.

## 16. Failure Modes And Operational Gotchas

Production messaging fails in patterns. You have seen most of them already in pieces; this beat consolidates them as a reference you can scan before a system-design round.

### 16.1 Broker-Side Failures

**Replication and ISR (Kafka).** Each partition has a leader and N followers. Followers that are caught up are in the **In-Sync Replica set (ISR)**. A write is "committed" only when the ISR has acked it. The producer config `acks` controls how strict this is:

| `acks` | Behavior | Risk |
|--------|----------|------|
| `0` | Fire and forget, no broker ack | Lose data on any broker failure |
| `1` | Leader acks; followers may not have it yet | Lose data if leader dies before replicating |
| `all` (or `-1`) | Full ISR acks | Safest; bounded latency cost |

The trap: `acks=all` with `min.insync.replicas=1` is *equivalent to `acks=1`* — only one replica needs to ack. The pair `acks=all, min.insync.replicas=2` is the actual durable config most teams want (in a 3-replica setup). Get this wrong and "we set acks=all" turns into a data-loss post-mortem.

**Unclean leader election.** If all ISR replicas die, Kafka by default refuses to elect a non-ISR replica (you lose availability). If `unclean.leader.election.enable=true`, Kafka elects an out-of-date replica (you gain availability, lose data). This is the classic CAP-style trade-off, made config-explicit. The right default is `false`. Document and own the decision.

**Cluster split brain.** Two brokers both think they are leader for a partition during a network partition. Modern Kafka (KRaft) and Kinesis avoid this through Raft-like consensus, but older ZooKeeper-coordinated setups had famous incidents. Pulsar pushes coordination into BookKeeper and pays for it with operational depth.

### 16.2 Producer-Side Failures

**Lost in flight.** Producer crashes after computing the message but before the broker acks. With `acks=all` and a retry-on-failure setup, the producer retries when it restarts — but if the application crashed mid-business-logic, the event may never be re-emitted. The transactional outbox pattern fixes this by making the event part of the same database transaction as the business write.

**Producer-side reordering.** Without `enable.idempotence=true`, producer retries can reorder messages on the same partition. We covered this in the ordering beat — every Kafka producer in production should have idempotence on. The cost is negligible.

**Schema drift.** Producer rolls out a new field. Consumers compiled against the old schema either ignore it (safe) or fail to deserialize (poison pill). Schema registries (Confluent Schema Registry, Apicurio) enforce compatibility modes:

| Compatibility | Producer can | Consumer can read |
|---------------|--------------|-------------------|
| BACKWARD | Add optional fields, remove fields | New consumer reads old data |
| FORWARD | Add required fields, remove optional | Old consumer reads new data |
| FULL | Add optional fields only | Either direction |
| NONE | Anything | At your own risk |

The default for inter-service topics should be FULL or BACKWARD. NONE-mode topics produce middle-of-the-night pages with high reliability.

### 16.3 Consumer-Side Failures

**Lag spikes during deploys.** Every consumer rebalance pauses consumption. A rolling deploy of 10 pods triggers 10 rebalances. Mitigations:

- **Cooperative rebalancing** (Kafka 2.4+): only the affected partitions pause, not the whole group.
- **Static membership** (`group.instance.id`): a restarted pod re-joins with the same identity, no rebalance needed if it returns within `session.timeout.ms`.

**Stuck consumers.** A consumer with a long-running message hits `max.poll.interval.ms` and is evicted. The replacement consumer re-reads the message and hits the same problem. Lag grows forever; no progress. The fix is to either bound message processing time (timeout + DLQ) or raise the poll interval — never silently.

**Offset commit lost.** Consumer processes message `o42`, crashes before commit. On restart, the new owner of that partition re-reads from offset 41. `o41` is re-processed (already done). `o42` is re-processed (already done). Idempotency saves you. Without idempotency, you do `o41`'s side effect twice. This is *the* reason consumers must be idempotent.

**Cross-partition state divergence.** Stateful consumer maintains a count per user. User's partition assignment changes during a rebalance. The new owner reads from the committed offset — but the in-memory state was on the *old* owner, not transferred. State stores (Kafka Streams, Flink) solve this by backing state with a changelog topic; the new owner replays the changelog to rebuild state before resuming. If you build a custom stateful consumer, this rebuild is your responsibility, and it is easy to forget.

### 16.4 The Lurking Capacity Failures

**Hot partitions.** Already covered. Worth re-naming because they cause 30% of "Kafka is slow" pages.

**Disk full on a broker.** Retention is by time *and* size; whichever comes first wins. Spike in traffic + size cap → retention shrinks dynamically → consumers that were 2 hours behind suddenly see records aging out under them → silent data loss. Alert on time-based retention falling below your worst-case consumer lag.

**Backlog after extended consumer outage.** Consumer down for 12 hours. Topic accumulated 12 hours of records. When the consumer comes back, it tries to drain that backlog at 100% CPU for hours, while *also* keeping up with live traffic. If you sized for steady-state, the consumer never catches up. Capacity planning for streams should always account for *recovery throughput*, often 3–5x steady-state.

**Cross-region replication lag.** Multi-region Kafka (MirrorMaker 2, Confluent Cluster Linking, Kinesis cross-region) introduces replication lag that is *not* the same as consumer lag. A failover to the secondary region may reveal that the secondary is 30 minutes behind on certain partitions. Always monitor replication lag separately and define an RPO you have actually measured.

### 16.5 The Silent DLQ

A growing DLQ that nobody reads is the equivalent of a UNIX log file with errors going to it for years. The DLQ is not a fix — it is a *deferral*. Every DLQ needs:

- An alert when its depth crosses a threshold.
- A dashboard showing depth over time.
- A documented owner.
- A replay procedure (and a tested one, not a runbook nobody has executed).

Half of "Kafka in production is hard" is that DLQs accumulate uninvestigated junk for months until a real incident, at which point nobody knows what to do with them.

> **Staff signal.** Failure-mode fluency is the single biggest separator at staff level. When you draw a messaging diagram, narrate two failure modes for each box: broker (replication, leader election), producer (lost in flight, schema), consumer (rebalance, stuck, offset). Then state the operational signal that would catch each: lag in time, replication lag, DLQ depth, partition byte rate. Interviewers grade this fluency higher than any architectural detail.

With the failure modes in hand, we can put the whole thing into the shape an interviewer sees: a few sentences during a 45-minute system design round.

## 17. Interview Framing

A system design interview rarely says "design Kafka." It says "design a notification system," "design a ride-matching pipeline," "design a fraud detection service," "design a billing system." Messaging shows up because most non-trivial systems need a seam. The skill is knowing *when* to introduce it, *what* to say, and *which* signals to flash.

### 17.1 When To Introduce Messaging

In any HLD discussion, listen for these phrases — they are messaging triggers:

- "Multiple downstream systems care about the same event." → topic / log.
- "We need to absorb bursts." → queue or log as buffer.
- "We need to decouple service A from service B's availability." → broker as seam.
- "We need to replay history." → log with retention.
- "We need to process the stream continuously." → stream processor.
- "We need to keep two systems in sync." → CDC or outbox.
- "Many teams publish or consume this event." → schema registry and topic ownership.
- "We need long backfills." → retention cost, tiered storage, and replay quotas.
- "Best-effort, fire and forget" → SQS-style queue, or fire-and-forget broker.

If the interviewer hands you a problem with any of these, you should be drawing a broker on the board within the first 10 minutes. Conversely — if the problem is *just* "API in, response out," and there is genuinely no second consumer or async work, do not contrive messaging. Forcing Kafka into a CRUD service is a negative signal.

### 17.2 The Five-Sentence Framing

When you reach for messaging in an interview, frame it in this order. Each sentence flashes a different staff signal.

1. **Decoupling.** "I want to put a broker between `Checkout` and `Inventory` so that an `Inventory` outage does not take down checkout." (You understand the *why*.)
2. **Shape.** "Since multiple services care about `OrderCreated` — `Inventory`, `Fulfillment`, `Analytics` — this is a log-family topic, not a point-to-point queue." (You distinguish family by recipient count.)
3. **Choice.** "I would pick Kafka here over SQS because we need multi-consumer fan-out and a 30-day replay window for the analytics backfill." (You picked by property, not brand.)
4. **Keys and ordering.** "I'd partition by `order_id` so all events for one order stay in order; throughput-wise, we expect 5k orders/sec, and a 12-partition topic gives us 12-way consumer parallelism." (You name the ordering domain and partition count.)
5. **Semantics.** "Delivery is at-least-once; consumers dedup on `event_id` so the observable end state is exactly-once. The DLQ is alerted at depth > 100." (You named the actual guarantee.)

Five sentences. Cover all five and you have produced a staff-quality messaging slice in any interview. Add a CDC/outbox sentence if the problem involves a database write that has to emit events.

For heavier staff-level rounds, add two more sentences when the interviewer keeps pressing:

6. **Contract.** "This topic is an API, so we will publish Avro or Protobuf schemas through a registry, enforce backward/full compatibility, and assign a topic owner." (You know producer-consumer evolution is a design problem.)
7. **Retention.** "Replay is bounded by retention; 30 days at this ingest rate costs X TB with replication, so older segments move to tiered object storage and backfills run under quota." (You know replay is not free.)

### 17.3 Sizing Math For Streams

A staff interviewer often pushes on capacity. Two numbers anchor everything:

- **Throughput per partition.** A reasonable rule of thumb: a Kafka partition handles 5–20 MB/s of writes (depending on record size, replication, and disk) and a single-consumer thread processes a few thousand records/sec in real consumer code. Throughput-bound? Add partitions. CPU-bound? Add consumers (up to partition count).

- **Storage = throughput × retention.** A topic at 10 MB/s with 7-day retention is `10 MB/s × 604800 s ≈ 6 TB`. With replication factor 3, that is 18 TB of cluster disk. Multiply by partition count? No — partitions share the topic's total throughput, not multiply it.

The 30-second back-of-envelope for messaging in a system design:

```text
Workload:
    1M orders / day  ≈  12 orders/s avg, 100/s peak (8x burst)
    each ~2 KB                 → 200 KB/s peak

Topic design:
    "orders"  partitions = ceil(peak / partition_throughput)
              = ceil(100 / 50) = 2 partitions for headroom, round to 4 (future)

Retention:
    7 days for replay  = 200 KB/s × 604800 s = 120 GB
    × replication 3    = 360 GB on cluster

Consumers:
    Inventory   1 group, 4 consumers (= partitions)
    Analytics   1 group, 2 consumers (lower throughput tolerance)
    FraudCheck  1 group, 4 consumers

Failure modes called out:
    - hot partition if one customer dominates → consider composite key
    - DLQ on fraud failures, alert at depth > 50
    - acks=all, min.insync.replicas=2
```

You will rarely need more math than this in an interview. Three numbers — peak rate, record size, retention — produce partition count, storage, and consumer count.

### 17.4 The S1–S5 Staff Signals For Messaging

A condensed version of what to flash during the discussion:

| Signal | What it looks like in messaging |
|--------|----------------------------------|
| **S1 — Scope** | Bounded the problem: which events, which consumers, what SLAs |
| **S2 — Invariants** | Named per-partition ordering, at-least-once delivery, idempotency requirement, and event contract |
| **S3 — Trade-offs** | Picked log vs queue *consciously*, named the cost of retention and replay |
| **S4 — Failure modes** | Listed broker, producer, consumer failures; named operational signal for each |
| **S5 — Evolution** | Named partition count limits, schema compatibility, topic deprecation, replay procedure, capacity for recovery |

Hitting four of these in 30 minutes is a strong staff-grade discussion. Hitting all five with a working back-of-envelope and a hand-drawn outbox+CDC pattern puts you firmly above the bar.

### 17.5 Common Interview Problems And Their Shape

| Problem | Messaging shape | Key insight |
|---------|-----------------|-------------|
| Notification system | Topic `notifications` fanned to email/push/SMS workers | Each channel is its own consumer group; per-user partition for ordering |
| Newsfeed / activity feed | Event log + per-user materialized timeline (CQRS) | Fan-out on write vs fan-out on read; messaging is the seam |
| Ride matching | Stream of driver locations + stream of ride requests → join in stream processor | Event time, geospatial windowing |
| Real-time analytics | CDC from app DB → Kafka → stream processor → OLAP store | Outbox vs CDC, late events, watermarks |
| Distributed rate limiter | Counter updates via Redis or stream of usage events | Mostly *not* messaging — but a usage event topic enables billing |
| Payment processing | Outbox in payments DB → Kafka → ledger and downstream consumers | Idempotency on `payment_id`, exactly-once is a lie — make consumers idempotent |
| Order workflow | State machine driven by topic events; saga pattern | Long-running workflow as a sequence of events; compensating actions |

### 17.6 The Three Things To Never Do In An Interview

1. **Do not claim exactly-once without explaining what bounds it.** The instant you say "we'll just use exactly-once," a staff interviewer mentally docks you a point. Always say "at-least-once with idempotent consumers" or "transactional within the Kafka cluster boundary."

2. **Do not pick a vendor before naming the property.** "We'll use Kafka" → "We need replay and multi-consumer fan-out, which points to the log family; Kafka is our pick because [reason]." Same answer, completely different signal.

3. **Do not draw arrows between services without naming the seam.** Every arrow on a system design board is either a sync RPC (with its coupling) or an async event (with its delivery semantics). Be explicit about which, every time.

Ready for the final piece: a one-page reference you can re-scan before a round.

## 18. Quick Reference

A condensed page to revisit when the rest of this guide is too long.

### Mental Model Stack

```text
                                          ┌─────────────────────────┐
                                          │  STREAM PROCESSING      │
                                          │  windows, state, joins  │
                                          └────────────┬────────────┘
                                                       │
                                          ┌────────────▼────────────┐
                                          │  EVENT CONTRACTS         │
                                          │  schema, ownership       │
                                          └────────────┬────────────┘
                                                       │
                                          ┌────────────▼────────────┐
                                          │  CONSUMER GROUPS         │
                                          │  offsets, rebalancing    │
                                          └────────────┬────────────┘
                                                       │
                                          ┌────────────▼────────────┐
                                          │  PARTITIONS              │
                                          │  scaling + ordering      │
                                          └────────────┬────────────┘
                                                       │
                                          ┌────────────▼────────────┐
                                          │  THE LOG                 │
                                          │  append-only + offsets   │
                                          └────────────┬────────────┘
                                                       │
                                          ┌────────────▼────────────┐
                                          │  BROKER (seam)           │
                                          │  durable, async          │
                                          └────────────┬────────────┘
                                                       │
                                          ┌────────────▼────────────┐
                                          │  THE COUPLING PROBLEM    │
                                          │  why messaging exists    │
                                          └─────────────────────────┘
```

### Vocabulary You Should Be Able To Define In One Sentence

- **Broker** — a process that durably accepts messages from producers and hands them to consumers, decoupling them in time and rate.
- **Topic / Stream** — a named, ordered sequence of records, optionally partitioned for parallelism.
- **Partition** — one independent append-only log inside a topic; the unit of ordering and parallelism.
- **Offset** — the integer address of a record inside a partition; consumers track the next offset to read.
- **Consumer group** — a set of consumers that collectively read a topic, with each partition owned by exactly one member.
- **At-least-once** — a delivered message may be re-delivered after a crash; consumers must be idempotent.
- **Idempotency** — processing the same message twice has the same effect as processing it once.
- **Event contract** — the shared API of a topic: envelope, payload schema, semantics, owner, retention, and replay rules.
- **Schema registry** — a system that stores versioned event schemas and enforces compatibility between producers and consumers.
- **Tiered storage** — keeping recent log segments on broker disks and older segments in cheaper object storage.
- **Replay** — resetting or starting offsets so a consumer can re-read retained history.
- **Outbox** — a database table written in the same transaction as business data, drained by a separate publisher.
- **CDC** — change data capture; turning a database's transaction log into a stream of row-change events.
- **DLQ** — dead-letter queue; a side-channel for messages a consumer cannot process.
- **Watermark** — the stream processor's belief about how far event-time has progressed; gates window emission.
- **ISR** — in-sync replica set; the followers of a partition that are caught up with the leader.

### Delivery Semantics Cheat Box

```text
at-most-once   = commit before processing    (lose on crash)
at-least-once  = commit after processing     (duplicate on crash) ← default
exactly-once   = transactional commit         (only within one boundary)

real-world rule: at-least-once + idempotent consumers = effective exactly-once
```

### Event Contract Cheat Box

```text
shared topic = API contract, not just bytes

must name:
  owner, event_id meaning, partition_key, schema version,
  compatibility mode, PII policy, retention, replay safety

large system default:
  Avro/Protobuf + schema registry + backward/full compatibility
```

### Ordering Cheat Box

```text
global ordering        → impossible at scale; don't ask for it
per-partition ordering → broker promises it (within one partition)
per-key ordering       → you achieve it by partitioning on the key

head-of-line blocking  → one slow record stalls its partition behind it
fix: smaller keys, sub-key parallelism, or DLQ-and-skip
```

### Retention Cheat Box

```text
storage = ingest_rate * retention_window * replication_factor

7 days at 10 MB/s, RF=3  -> about 18 TB cluster disk
30 days at 10 MB/s, RF=3 -> about 78 TB cluster disk

hot retention  -> broker disk, fast replay, expensive
cold retention -> object storage/data lake, slower replay, cheaper

replayable history != event sourcing
event sourcing means the event log is the source of truth
```

### Family Decision Cheat Box

```text
Multi-consumer or replay needed?
  yes → LOG family   (Kafka, Kinesis, Pulsar)
  no  → QUEUE family (SQS, RabbitMQ)

In AWS without ops team?
  log:   Kinesis
  queue: SQS

Need rich routing / RPC-style?
  → RabbitMQ

Default for "I have an event others care about":
  → Kafka with transactional outbox + idempotent consumers
```

### The Five-Sentence Interview Frame

1. **Why messaging:** decoupling reason.
2. **Shape:** queue vs topic, by recipient count.
3. **Choice:** vendor by property, not brand.
4. **Keys and ordering:** partition key + partition count + parallelism.
5. **Semantics:** at-least-once + idempotency + DLQ.

Staff add-ons:
6. **Contract:** schema registry + compatibility + owner.
7. **Retention:** replay window + storage cost + tiered strategy.

### Numbers To Remember

| Property | Ballpark |
|----------|----------|
| Kafka partition write throughput | 5–20 MB/s |
| Kafka end-to-end p99 latency | 5–50 ms |
| SQS end-to-end latency | tens of ms |
| Consumer thread throughput | a few k records/s (depends on work) |
| Reasonable rebalance pause | seconds (cooperative) to tens of seconds (eager) |
| 7 days at 10 MB/s, RF=3 | about 18 TB cluster disk |
| 30 days at 10 MB/s, RF=3 | about 78 TB cluster disk |
| Default Kafka retention | 7 days |
| Default SQS visibility timeout | 30 s |
| Default SQS message retention | 4 days (max 14) |
| Default Kinesis retention | 24 h (extendable to 365 days) |

### Final Heuristic

If you remember one thing from this guide, remember this: **the broker exists to break the time, rate, and availability coupling between services**. Everything else — partitions, offsets, consumer groups, semantics, stream processing, outboxes — is a refinement of that one move. When you can derive every detail of any messaging system back to that root, you are reasoning about it the way a staff engineer does.

---

**Related notes in this repo:**

- `markdown/system-design/data-modeling-and-key-design.md` — partitioning principles transfer one-for-one to stream partition keys.
- `markdown/system-design/lsm-trees.md` — the log-as-storage philosophy that powers Kafka's persistence layer.
- `markdown/system-design/foundations/redis-distributed-systems-hld.md` — a different kind of distributed log primitive.
- `markdown/system-design/multi-region-and-disaster-recovery.md` — replication, RPO, and the multi-region messaging story.
