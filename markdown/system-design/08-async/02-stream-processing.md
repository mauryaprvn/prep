# Stream Processing

The food-delivery app records each search. When the backend receives a search for ramen, it writes the record to Kafka's `search-events` topic. The record carries a search ID, a user ID, the query, and when the search happened. The producer uses `user_id` as the Kafka key so a reader can follow one user's searches together.

Analytics wants two outputs from that same topic. The first is a count of searches for each user in each five-minute window. Later, the app needs a list of trending queries across users. A **stream processor** reads records as they arrive, updates the state needed for a computation, and writes a result another service can read. The [Messaging and Streams](01-messaging-and-streams.md) tutorial covers how Kafka stores records and how consumers track progress.

## 1. Counting searches on the partition that holds them

A processor that removes blank queries can make that decision from one record. The filter is **stateless**. Counting searches is **stateful** because the result for the next search depends on the count accumulated from earlier records. Each task runs a copy of the counting step, or **operator**, on its assigned partition.

![The search-events topic sends user u1's two ramen searches at offsets 40 and 41 to partition p0. Task A increments local count u1, 12:00 from one to two. Task B reads p1 and holds the separate count for u2.](assets/stream-processing/01-state-by-partition.svg)

Both searches use `u1` as the Kafka key. The producer hashes that key and sends both records to `p0`. Task A reads those records. It uses the user ID and start of the five-minute window as the key in its local state store. The first search, at 12:01, creates the count for `(u1, 12:00)` with value 1. The second search, at 12:03, reads that same entry and increments it to 2. Task B reads partition `p1` and keeps the counts for its users. Each task can update its own store in memory or on the worker's disk without a call to another machine.

That works because the input partitioning uses the same user ID that the count needs. If the processor needs a total per search term, two partitions can both have searches for `ramen`. Each task has only its share of that term's count. Section 6 follows what happens when the job has to bring those counts together.

### Restoring the count after a worker stops

After Task A handles offset 41, its local count is 2. It commits 42 as the offset it will read next. Suppose the worker dies and another machine takes over `p0`. If the new task resumes at 42 with empty state, the next search in that window creates a count of 1. It needs to restore the count of 2 that goes with that input position.

- **Kafka Streams** writes changes to a logged state store to a Kafka **changelog** topic. A replacement task reads the changelog to restore the store, then resumes consuming. A standby can keep a copy of the store warm so the replacement has less to restore. [Kafka Streams state and recovery](https://kafka.apache.org/44/streams/architecture/)
- **Flink** periodically saves a **checkpoint** containing the operators' state and positions in replayable sources. On recovery it restores the checkpoint and reads the inputs again from the saved positions. The checkpoint storage is reachable by replacement workers. [Flink fault tolerance](https://nightlies.apache.org/flink/flink-docs-stable/docs/learn-flink/fault_tolerance/)

> [!NOTE]
> In Flink, checkpoints cover all the operators that take part in the job. Checkpoint barriers mark the cut through the input streams. For an aligned checkpoint, an operator with multiple inputs waits for the barrier on each input before taking its snapshot. [Flink checkpointing](https://nightlies.apache.org/flink/flink-docs-stable/docs/ops/state/checkpoints/)

### Making the output safe to repeat

Suppose the job writes the second search's result and crashes before recording that it handled the input. The engine can read the search again. What a dashboard sees depends on how the output write is tied to recovery.

Kafka Streams can commit the Kafka output, state-store changelog, and input offsets in one transaction. If the transaction aborts, an output consumer using `read_committed` doesn't see that write. The processor can retry the input. With Flink, a transactional sink can tie visible output to completed checkpoints. Both approaches depend on using sources and sinks that support the guarantee. [Kafka Streams processing guarantees](https://kafka.apache.org/44/streams/core-concepts/) [Flink end-to-end guarantees](https://nightlies.apache.org/flink/flink-docs-stable/docs/learn-flink/fault_tolerance/#exactly-once-end-to-end)

Another option is to write the **current total** to the output table. Writing 2 twice for `(u1, 12:00)` leaves the row at 2. Sending “add 1” twice increments it twice. If older writes can arrive after newer ones, the table also needs to reject stale versions. A call to an outside API needs its own retry identity. The push provider in the messaging tutorial has a separate retry contract. [Idempotency Across External Effects](../06-consistency/06-idempotency-for-external-effects.md)

The search ID handles a different duplicate. If the app uploads one search twice and Kafka stores two records, both are inputs to the processor. A count that should include the search only once needs to remember the search ID long enough to recognize the repeat.

## 2. Choosing which clock a search belongs to

A third search from `u1`, this time for `salad`, happened at 12:04. The phone stored it while offline, and the processor received it at 12:08. The record now has two relevant times.

| Clock | Example | Use it for |
|---|---|---|
| Event time | The search happened at 12:04. The producer includes that timestamp in the record. | Count searches in the period when people made them. |
| Processing time | The processor handles the record at 12:08 on its own clock. | Measure when the job actually did work, such as its current processing rate. |

With event time, the third search belongs in the same five-minute window as the first two. With processing time it lands in the next window. The analytics team chooses event time because the dashboard should show when people searched. A producer timestamp still needs a trusted meaning. If device clocks are unreliable and the product measures when the backend received a request, the backend can stamp that time itself.

Using event time leaves a question unanswered. At 12:05 on the wall clock, the processor may still be missing searches from before 12:05. It needs a rule for when to publish the count and what to do when another search arrives later.

## 3. Putting records into windows

A **window** is the time interval over which the processor computes a result. The count for `u1` uses the window `[12:00, 12:05)`. The bracket includes 12:00, and the parenthesis excludes 12:05. The searches at 12:01, 12:03, and 12:04 belong in this window. A search at exactly 12:05 belongs in the next one.

### Choosing the window for the question

| Question | Window | How the same searches fit |
|---|---|---|
| How many searches happened in each five-minute block? | **Tumbling** | Blocks meet at their boundaries. Each search is counted once. |
| How many searches happened in the last five minutes, refreshed every minute? | **Hopping** | A new five-minute window starts each minute. The 12:04 search belongs to five overlapping windows. |
| How many searches happened in the preceding five minutes whenever a new search arrives? | **Per-event rolling count** | Each search can trigger a result for the interval ending at its event time. |
| How many searches happened during one visit? | **Session** | Searches for a user stay in the same session while gaps between them are short enough. An idle gap starts a new session. |

A simple hopping implementation updates every overlapping window when a record arrives. Pre-aggregating smaller time buckets and combining them can share that work. For sessions, a late event can bridge the gap between two previously separate sessions. If the job still accepts corrections, it may have to merge those sessions and replace results it already published. [Flink window behavior](https://nightlies.apache.org/flink/flink-docs-stable/docs/dev/datastream/operators/windows/)

Each shape defines which events belong together. The processor still needs a rule for when it has seen enough of those events to produce a result.

## 4. Using watermarks to publish and correct a window

The processor has counted two searches from `u1` in `[12:00, 12:05)`. The dashboard needs a number soon enough to be useful, even though the phone could upload another search from that window later. A **watermark** tells the operator how far event time has progressed based on the input it has seen. The operator uses it as a signal to publish eligible windows.

![Two early searches for u1 produce count two. An event stamped 12:07:30 on the same input advances the example watermark past 12:05, and the job publishes count two. The 12:04 search is processed late and replaces the count with three while the state is kept. Further watermark progress to the cleanup cutoff ends ordinary corrections.](assets/stream-processing/02-watermark-and-late-search.svg)

### Publishing the first count

Use a Flink-style example with one active input. Allow the watermark to trail the newest observed event timestamp by roughly two minutes. When a search stamped 12:07:30 arrives, the watermark advances to about 12:05:30 and passes the end of `[12:00, 12:05)`. The operator publishes `(u1, 12:00) = 2`.

The event that advanced the watermark can belong to a different user on the same input. It advances event time for the task and contributes only to its own user's window. [Flink watermark generation](https://nightlies.apache.org/flink/flink-docs-stable/docs/dev/datastream/event-time/generating_watermarks/)

The watermark delay is a policy for when to produce that first result. Giving events more time to arrive before publishing can improve that first count. With this rule, publication depends on newer event timestamps arriving. A watermark can stall while wall time keeps advancing.

### Correcting a result that is already visible

The search stamped 12:04 arrives after the dashboard shows 2. It still belongs to the earlier window. Suppose the job allows two more minutes of event-time progress after the window ends. This **allowed lateness** keeps state until the watermark reaches the cleanup cutoff around 12:07.

When the late search is processed at 12:08 on the wall clock, the watermark is still near 12:05:30, so the job changes the count from 2 to 3. The processor updates the same output row `(u1, 12:00)`. The dashboard now reads 3. Keeping the state longer accepts more corrections and uses more state storage.

Once the watermark reaches the cleanup cutoff, the operator can discard that window's state. A later arrival for the same window goes to the chosen late-data policy. For a dashboard, the processor can drop it and count how many records it drops. A billing pipeline can send it to a separate correction path or reconcile from the raw event log. A result that must be final needs a defined cutoff and a policy for events that miss it. [Flink allowed lateness and late firings](https://nightlies.apache.org/flink/flink-docs-stable/docs/dev/datastream/operators/windows/#allowed-lateness)

### When a watermark stops moving

A Flink operator that reads several inputs uses the lowest watermark among its active inputs. Suppose one downstream operator receives both partitions. `p0` has advanced to 12:05 and `p1` is still at 12:02. The operator is at 12:02, so its 12:05 window waits. Inspect per-input progress and lag. A backed-up input still owes records, while a genuinely idle input can be marked idle so it no longer holds back the combined watermark. If the idle input returns with old events, those events follow the same late-data policy. [Flink idle-source handling](https://nightlies.apache.org/flink/flink-docs-stable/docs/dev/datastream/event-time/generating_watermarks/#dealing-with-idle-sources)

## 5. Reading results and joining streams with tables

The raw `search-events` stream stores facts. Each record represents a search. The dashboard reads a table of counts. Its row key is `(user_id, window_start)`, and the row holds the latest count for that window. The sequence of output records for `(u1, 12:00)` can contain both 2 and 3. A table consumer applies those as replacements for the same row.

Those replacements form the table's **changelog**. A Kafka topic configured for compaction eventually removes older values for each key. A reader can rebuild the retained table by starting at the earliest available offset and applying replacements and deletions in each partition's log order. [Kafka log compaction and tombstones](../14-kafka/01-topics-partitions-and-the-log.md#6-compaction-on-order-status)

### Joining a search with a profile

Suppose analytics wants the user's city on each search. A stream-table join reads one search record, looks up its `user_id` in the profiles table, and emits the search with the city attached. The profiles table can stay current by applying profile changes.

Which profile version should the job use? Suppose the profile said Mumbai at 12:04. The user changes it to Pune before the search is processed. Looking up the current table returns Pune. If the report needs the city as of the search, the job needs retained, timestamped profile versions and a lookup as of 12:04. It also needs a policy for late profile updates and missing history. Replaying the search against the current profile can produce a different answer from the original run. [Kafka Streams join semantics](https://kafka.apache.org/44/streams/developer-guide/dsl-api/#joining)

To match the platform's `Delivered` and `PaymentCaptured` streams, a task keeps recent records from both sides by `order_id` so whichever arrives first can wait for its match. The join window bounds how long it keeps unmatched records.

To combine two tables into a read model, the job keeps the latest row on each side, and an update on either side can change the joined row. For a join using local state, route both inputs so matching keys reach the same task.

## 6. Counting and ranking across partitions

The app now wants the top search terms in `[12:00, 12:05)`. The input is still keyed by user to keep each user's activity together. Searches for `ramen` can come from users in different partitions. Each task can count its local searches, and a second step must bring the counts for each query together.

### Count locally, then regroup by query

| Input partition | Ramen | Tacos | Pizza | Salad | Local leader |
|---|---:|---:|---:|---:|---|
| `p0` | 2 | 3 | 0 | 1 | Tacos |
| `p1` | 3 | 0 | 4 | 0 | Pizza |
| Total across partitions | 5 | 3 | 4 | 1 | Ramen |

For a final result, each input task emits one partial count per query and window after its late-data cutoff. The task for `p0` emits `(p0, ramen, 12:00) = 2`. The task for `p1` emits `(p1, ramen, 12:00) = 3`. The job **repartitions** these partials by query, so both ramen partials reach the same downstream task. That task adds 2 and 3 to get 5.

Repartitioning moves records between tasks so work for the new key meets in one place. In Kafka Streams that can mean writing and reading an internal Kafka topic. Sending partials instead of raw searches reduces the traffic when a query repeats often within a partition. A rare query may still cost one message for one search. [Kafka Streams repartitioning](https://kafka.apache.org/44/streams/developer-guide/dsl-api/#grouping)

The final-only version should add each source's partial once. A transaction that includes input progress and the output partial can handle a processor retry. The receiver can also deduplicate using a stable partial ID.

If you want provisional totals, keep the latest version per `(source partition, query, window)`. For example, if a correction changes `p0`'s ramen partial from 2 to 3, replace 2 with 3. The total becomes 6. Adding the new partial on top of the old one would give 8.

### Rank after each query has a complete count

If the input tasks sent only their local winner, the final task would see tacos and pizza. It would miss ramen, the actual winner. Rank after the repartition, when each query has its full count on one task.

For the final result, the ranker needs to know all contributing partitions have closed the same window. The job can carry that event-time progress through each stage or send explicit completion markers. A missing partial by itself could mean zero searches or a task that still has work to send.

For a finalized window, each downstream task can send its highest `K` queries. The final task merges those lists and picks the highest `K` using the same tie rule, such as alphabetical order for equal counts. A query below rank `K` on its own task already has at least `K` queries ahead of it globally. [Count-Min Sketch](../09-specialized-structures/06-count-min-sketch.md#heavy-hitters-across-servers) shows what changes for approximate counts.

### When one key or too many keys become expensive

With final-only partials, the downstream task for a popular query receives at most one partial from each input partition per window. That keeps its input rate tied to the partition count rather than the raw search rate. If the raw input itself has a hot key, a pure count can split that key into buckets, count each bucket separately, and sum the buckets. Do this where the calculation depends only on the sum. A join or ordered state machine needs a different plan for keeping related records together.

If the problem is too many distinct query keys in the state store, a [Count-Min Sketch](../09-specialized-structures/06-count-min-sketch.md) can estimate counts in bounded memory. Tasks can merge sketches that use the same dimensions and hashes by adding their counters. The job still needs a way to discover candidate query strings. A sketch can answer a count question for a key you give it.

## 7. Choosing an engine

The search job needs keyed state, a way to resume its inputs after a crash, and a way to correct window results at its sink. Start with those requirements and the system your team already runs.

| Engine | Where it runs | What fits this design |
|---|---|---|
| Kafka Streams | A library in an application connected to Kafka | Kafka input and Kafka output, with local state restored from changelogs and an app team that owns deployment. |
| Flink | A stream-processing runtime, often run as a managed service or cluster | Jobs that need coordinated checkpoints, explicit event-time handling, or several sources and sinks. |
| Spark Structured Streaming | A Spark job, commonly using micro-batches | A team already on Spark whose pipeline can process each batch within its freshness target. |

Check the actual source and sink before promising end-to-end delivery. Checkpointing restores the engine's state. The sink's transaction or retry protocol determines what the application sees after a crash. [Kafka Streams concepts](https://kafka.apache.org/44/streams/core-concepts/) [Flink fault tolerance](https://nightlies.apache.org/flink/flink-docs-stable/docs/learn-flink/fault_tolerance/) [Spark Structured Streaming](https://spark.apache.org/docs/latest/streaming/index.html)

## 8. Interview use

For the trending panel, draw the raw topic, local counts, repartition, final ranking, and the store the app reads. Name the key at each stage and say what can be rebuilt from the raw log. Define how fresh a displayed result should be, whether it can change after publication, and how far back a replay must reach. A delayed dashboard can show its last value. Billing needs a rule about final results and corrections.

If the dashboard stalls, check whether input records are arriving, whether the watermark is advancing, and whether the sink has applied the last result. These observations distinguish an idle source from a busy processor or a delayed write. If an aggregation changes, you can replay retained inputs into a separate result table, compare one window end to end, and switch readers once the new job is caught up. [Derived Data: Failure Modes and Repair](03-derived-data-failure-modes.md) covers validation and cutover.

### Check yourself

<details><summary>1. The task resumes from offset 42 with an empty store. What goes wrong?</summary>The count of 2 came from records before 42, so replaying from 42 alone misses those searches. Restore the state that belongs to the saved input position, or rebuild both from a sufficiently early point in the log.</details>

<details><summary>2. The dashboard shows 2, and the 12:04 search arrives after the watermark crosses 12:05. When can the dashboard show 3?</summary>When the window still accepts late events, update the same output row to 3. After cleanup, follow the chosen correction or drop policy.</details>

<details><summary>3. Why do the local winners tacos and pizza miss the global winner?</summary>Each input task has only part of ramen's count. Once you regroup by query and sum the partials, ramen has 5, ahead of pizza's 4 and tacos' 3. Rank locally only after that regrouping.</details>

<details><summary>4. A processor writes a result and crashes before it records progress. What makes a retry safe?</summary>A compatible transactional sink can keep output and progress consistent. An idempotent sink can accept the same versioned window total again. An outside effect such as an email needs its own idempotency protocol.</details>

## Related notes

- [Messaging and Streams](01-messaging-and-streams.md) covers delivery, ordering, and where a replacement consumer resumes.
- [Kafka Consumer Groups and Offsets](../14-kafka/03-consumer-groups-and-offsets.md) follows offset commits and rebalances.
- [Derived Data: Failure Modes and Repair](03-derived-data-failure-modes.md) covers replay, reconciliation, and backfills.
- [Count-Min Sketch](../09-specialized-structures/06-count-min-sketch.md) covers approximate per-key counts and merging candidates.
- [Counters, Top-K and Leaderboards](../10-problems/13-counters-and-analytics.md) applies the two-stage design to views, trending, and ad billing.
