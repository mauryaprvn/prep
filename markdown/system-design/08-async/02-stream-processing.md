# Stream Processing

Prerequisite: [Messaging And Streams](01-messaging-and-streams.md) (logs, partitions, consumer groups, delivery semantics).

| Consumer type | Remembers between records | Example | Hard part |
|---|---|---|---|
| Stateless | Nothing | Filter, map, enrich from a static table | None beyond at-least-once |
| Stateful | Counts, joins, sessions | Clicks per user per minute; join orders with payments | Keeping state correct across crashes, rebalances, and late data |

Kafka Streams, Flink, Spark Structured Streaming, and ksqlDB all use the vocabulary below.

## 1. State lives next to the partition

A stateful operator keeps a local store (RocksDB or memory) keyed by the same key the input is partitioned on. All events for one user go to one partition, so one task holds all of that user's state and no cross-machine lookup is needed.

```text
input topic "clicks" (key = user_id)
  p0 ──► task 0 ──► local store { u1: 14, u7: 3, ... }
  p1 ──► task 1 ──► local store { u2: 9,  u4: 21, ... }
```

> [!IMPORTANT]
> To join or aggregate on a different key, the processor first repartitions: it writes records to an internal topic keyed by the new key, then reads that topic. Every key change costs one extra write and read of the data.

### Recovering state after a crash or rebalance

When partition p1 moves to another machine, the new owner has no local store. Two designs:

| Engine | How state survives | Recovery cost |
|---|---|---|
| Kafka Streams | Every store update is also written to a compacted changelog topic. The new owner replays the changelog. | Proportional to state size; standby replicas (`num.standby.replicas`) keep a warm copy to skip the replay |
| Flink | Periodic checkpoints copy all operator state and input offsets to object storage. On failure every operator restores the last checkpoint and inputs rewind to its offsets. | Download the checkpoint, then reprocess records since it |

A hand-written stateful consumer that keeps a counter in memory has neither. After a rebalance the new owner starts from the committed offset with empty state and produces wrong totals.

### Exactly-once inside the processor

Flink takes consistent checkpoints by sending barrier markers through the stream (the Chandy-Lamport snapshot method). Each operator saves its state when the barrier passes, so the saved state of all operators matches one point in the input. With a transactional sink (Kafka transactions, or an idempotent upsert), output is committed only when a checkpoint completes, so a restore does not produce visible duplicates.

Kafka Streams uses Kafka transactions directly (`processing.guarantee=exactly_once_v2`): the output records, changelog updates, and input offsets commit together.

Both stop at the sink. Writing to an external API from inside the job is at-least-once.

## 2. Event time and processing time

| Clock | Set by | Example |
|---|---|---|
| Event time | Producer, stored in the record | When the user tapped "buy" |
| Processing time | The processor's wall clock when it sees the record | When the record reached the job |

They differ. A phone offline on a flight uploads 3 hours of events at once. Counted by processing time, those events land in the current minute and create a false spike. Counted by event time, they land in the minutes they happened, which is correct but means those minutes can no longer be treated as finished when the wall clock passes them.

Use event time for anything a person reads as "what happened when": billing, analytics, alerts on user behavior. Use processing time only for operational metrics about the pipeline itself.

## 3. Windows

An aggregation over an endless stream needs a bounded slice of time.

```text
TUMBLING: fixed, non-overlapping           HOPPING: fixed size, overlapping
[12:00-12:05)[12:05-12:10)[12:10-12:15)     [12:00-12:05)
each event in exactly one window              [12:01-12:06)
                                                [12:02-12:07)
                                            each event in size/advance windows

SESSION: closes after a gap of inactivity
[ ev ev ev ] gap > 30 min [ ev ev ev ev ]
  session 1                  session 2      (per key; length varies)
```

| Window | Use for |
|---|---|
| Tumbling | Hourly billing, per-minute counts |
| Hopping (size 5 min, advance 1 min) | Rolling rate for an alert, updated every minute |
| Sliding (Flink, Kafka Streams) | Rolling rate re-evaluated per event, bounded by the time difference between events |
| Session | User sessions, funnels |

A hopping window of size 5 and advance 1 puts each event in 5 windows, so it costs 5 times the state of a tumbling window.

## 4. Watermarks and late data

With event time, the processor must decide when a window is complete. A watermark is the processor's estimate that no more events older than time T will arrive. When the watermark passes the end of a window, the window emits its result.

The usual watermark is "largest event time seen minus a fixed allowed delay":

```text
max event time seen = 12:07:30, allowed delay = 2 min
watermark = 12:05:30  → window [12:00, 12:05) fires
```

```mermaid
flowchart LR
    A[event time 12:03<br/>arrives 12:04] --> W[window 12:00 to 12:05]
    B[event time 12:04<br/>arrives 12:06] --> W
    C[watermark passes 12:05] --> F[window emits result]
    D[event time 12:04<br/>arrives 12:10] --> L{late}
    L -- drop --> X[lost]
    L -- side output --> S[late-data stream]
    L -- allowed lateness --> U[window re-emits updated result]
```

The allowed delay trades latency against completeness. A 2-minute delay means every result is at least 2 minutes old. A 10-second delay drops more late events.

> [!WARNING]
> A watermark advances only as fast as the slowest input partition. One idle partition (no events) holds the watermark back and no window ever fires. Configure idle-source detection (`withIdleness` in Flink) so idle partitions are skipped.

Choose a policy for late events per output:

- Drop: acceptable for dashboards.
- Side output to a correction stream: for billing, where a separate job reconciles.
- Allowed lateness: the window keeps its state for longer and re-emits an updated result, so downstream consumers must accept updates (upsert by window key).

## 5. Streams and tables

A stream is a log of changes. A table is the current value per key. Each converts to the other:

- Stream to table: apply each change in order. A `GROUP BY` over a stream produces a table that updates continuously.
- Table to stream: emit each change as it happens. CDC does this to a database table.

Kafka Streams names the two `KStream` and `KTable`. A compacted topic stores a table as a stream: it keeps the latest record per key, so a new consumer reads it from offset 0 and builds the table.

| Join | State kept | Example |
|---|---|---|
| Stream-stream | Both sides, for the join window | Order and payment events within 24 h |
| Stream-table | The table side only | Enrich each click with the user's current country |
| Table-table | Both tables | Two CDC feeds joined into one read model |

A stream-table join uses the table's value at processing time, not at the event's time. Replaying old events joins them with today's table unless the table is versioned.

## 6. Choosing an engine

| | Kafka Streams | Flink | Spark Structured Streaming |
|---|---|---|---|
| Runs as | A library inside your service | A separate cluster (or managed service) | A Spark cluster |
| Input and output | Kafka only | Many sources and sinks | Many sources and sinks |
| State recovery | Changelog topics, standby replicas | Checkpoints to object storage | Checkpoints |
| Latency | Per record | Per record | Micro-batches, typically 100 ms and up |
| Fits | Kafka-to-Kafka services owned by an app team | Large state, event time, complex joins, many sources | Teams already on Spark; unified batch and stream code |

## 7. Interview use

Name four things when you describe a streaming job: the key it is partitioned by, event time vs processing time, the watermark delay and what happens to late events, and where state is checkpointed.

| Prompt | Streaming part |
|---|---|
| Real-time analytics dashboard | Event-time tumbling windows, drop late data, results to an OLAP store |
| Fraud scoring | Stream-table join with user profile; stream-stream join of card events within minutes |
| Top-K trending | Per-partition counts in hopping windows, then a global merge of each partition's top K |
| Ad click billing | Event-time windows with a correction stream for late clicks; exactly-once to the billing sink |

## Related notes

- [Messaging And Streams](01-messaging-and-streams.md): logs, partitions, delivery semantics.
- [Bloom Filters](../09-specialized-structures/01-bloom-filters.md): approximate state when exact state is too large.
