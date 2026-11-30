# Redis Streams and Work Queues

## 1. A queue that loses jobs

In [note 1](01-keys-values-and-commands.md#7-lists-a-queue-of-scoring-jobs), the quiz game queued scoring jobs on a list. The app server pushes `match:901` with `LPUSH`, and a worker takes it with `BRPOP`. `BRPOP` removes the job from Redis before the worker starts on it, so a worker that crashes halfway through takes the job with it. Match 901 is never scored, and its ten players never get their points.

A queue for work that must happen needs four things that `BRPOP` does not give:

- A job stays in Redis until a worker confirms it finished.
- If a worker dies, another worker gets its jobs.
- A job that fails every time is set aside instead of retried forever.
- The team can see how far behind the workers are.

The figure shows the same crash under the three designs this note builds:

![Worker w3 crashes while scoring match:901: with BRPOP the job is gone; with BLMOVE it waits in w3's processing list for a reaper you build; with a stream it stays in the consumer group's pending list for XAUTOCLAIM](assets/streams-and-work-queues/01-crash-three-queues.svg)

## 2. Keeping a job until the worker confirms

The smallest change keeps the list and adds a second one:

| Command | Does | Reply |
|---|---|---|
| `BLMOVE src dst RIGHT LEFT timeout` | takes the oldest job from `src` and pushes it onto `dst` in one atomic step, waiting up to `timeout` seconds (Redis 6.2+) | the job, or nil after the timeout |
| `LREM key 1 value` | removes one copy of the job | number removed |

Worker w3 runs `BLMOVE jobs:scoring jobs:processing:w3 RIGHT LEFT 5`, scores the match, then runs `LREM jobs:processing:w3 1 match:901`. If w3 crashes before the `LREM`, `match:901` is still in `jobs:processing:w3`, as in the middle column of the figure. Something has to notice and move it back, and the list records neither when w3 took the job nor how many times it has failed. The team has to build a reaper process, a hash of pickup times, and a retry counter, and keep all three consistent with the lists.

The reaper also cannot tell a dead worker from a slow one. If it moves back a job that w3 is still scoring, a second worker scores the same match. That case comes back in section 4, because no queue design avoids it.

## 3. Streams: an append-only log

A **stream** is an append-only log: reading an entry does not remove it, and each reader keeps track of how far it has read. Redis keeps the delivery and acknowledgment bookkeeping inside the stream key itself.

| Command | Does | Reply |
|---|---|---|
| `XADD key [MAXLEN ~ n] * field value [field value ...]` | appends an entry; `*` lets Redis assign the ID | the new entry's ID |
| `XRANGE key start end [COUNT n]` | reads entries between two IDs (`-` and `+` for the ends) | the entries |
| `XLEN key` | counts entries | integer |

`XADD jobs:scoring * match 901` returns an **ID** such as `1764238560123-0`, of the form `<milliseconds>-<sequence>`: the server's clock time, and a counter for entries added in the same millisecond. A second `XADD` in the same millisecond returns `1764238560123-1`. IDs only increase. If the clock steps backwards, Redis keeps the last ID's milliseconds and increments the sequence, so the order of IDs is the order of `XADD`s. An entry is a small field-value map, so a job can carry more than one field.

A stream stores entries compactly. Like the lists in [note 3](03-how-a-key-is-stored-in-memory.md#52-lists-a-linked-list-of-listpacks), it groups them into listpacks, here of up to 100 entries or 4 KB, and finds the right listpack through a radix tree keyed by ID:

![A stream as a radix tree of listpack nodes, each with a master entry](assets/streams-and-work-queues/02-stream-storage.svg)

The first entry of each node is a **master entry** that holds the field names and the node's first ID. A later entry with the same fields stores only a flag, the difference between its ID and the master ID, and its values, so a stream of `match <id>` jobs costs a few bytes per entry, not a key per job.

## 4. Consumer groups

A **consumer group** shares a stream's entries among workers, so each entry goes to one worker, and it remembers which entries are still unfinished:

| Command | Does | Reply |
|---|---|---|
| `XGROUP CREATE key group $ MKSTREAM` | creates the group once; `$` starts it at the end of the stream, `MKSTREAM` creates a missing stream | `OK` |
| `XREADGROUP GROUP group consumer [COUNT n] [BLOCK ms] STREAMS key >` | hands out up to n entries no other consumer has received | the entries |
| `XACK key group id [id ...]` | marks entries as finished | number acknowledged |

Each worker reads under its own consumer name, such as `XREADGROUP GROUP scorers w3 COUNT 2 BLOCK 5000 STREAMS jobs:scoring >`. The group keeps its state inside the stream key:

![A consumer group's last-delivered ID and pending entries list over the stream](assets/streams-and-work-queues/03-consumer-group.svg)

| State | Holds | Changed by |
|---|---|---|
| **Last-delivered ID** | the newest entry handed out | `XREADGROUP ... >` delivers entries after it and moves it forward, so each entry goes to exactly one consumer |
| **Pending entries list** (PEL) | one record per delivered, unacknowledged entry: its consumer, delivery time, and delivery count | a delivery adds a record; `XACK` deletes it |
| Consumers | the names that have read through the group | the first read under a new name |

In the figure, w3 asked for two entries and received 901 and 902, and w5 received 903. w3 acknowledged 901, then crashed while scoring 902, so 902's record stays in the PEL, owned by w3 and growing older.

<details><summary>Predict: the next consumer runs XREADGROUP ... COUNT 2 ... >. Which entries does it get?</summary>904 and 905, the two oldest entries after the last-delivered ID. Pending entry 902 is not returned by >. Only XAUTOCLAIM, or a read with ID 0 by w3, returns it.</details>

### 4.1 Recovering a crashed worker's jobs

Another worker takes over jobs that have been pending too long:

| Command | Does | Reply |
|---|---|---|
| `XAUTOCLAIM key group consumer min-idle-ms start [COUNT n]` | moves entries idle longer than `min-idle-ms` to `consumer` and adds 1 to each one's delivery count | the next cursor, the claimed entries, and the IDs of entries that were trimmed (7.0+) |
| `XREADGROUP GROUP group consumer STREAMS key 0` | returns this consumer's own pending entries instead of new ones | the entries |

`XAUTOCLAIM jobs:scoring scorers w5 60000 0-0 COUNT 10` walks the PEL from the start and moves 902 to w5. A cursor of `0-0` in the reply means it walked the whole PEL. Each worker runs it every few seconds alongside its normal reads. A worker that restarts under the same name can read its own pending entries with ID `0`.

The idle limit has to be longer than the slowest normal job, because the PEL cannot tell a slow consumer from a dead one, any more than the reaper in section 2 could.

<details><summary>Predict: the idle limit is 60 seconds, and one match takes 90 seconds to score. What happens?</summary>Another worker claims the entry while the first is still working, so the match is scored twice unless the handler gives the same result when it runs twice.</details>

> [!IMPORTANT]
> A consumer group delivers each entry at least once. A crash after the work but before `XACK`, or a claim of a slow job, delivers it again, so the handler must give the same result when it runs twice.

For scoring, the handler records the match as scored in the same atomic step that adds the points, so a second run sees the record and stops:

```lua
-- KEYS[1] = scored-matches set, KEYS[2] = today's board; ARGV[1] = match, then player/points pairs
if redis.call('SADD', KEYS[1], ARGV[1]) == 0 then
  return 0                      -- already scored: do nothing
end
for i = 2, #ARGV, 2 do
  redis.call('ZINCRBY', KEYS[2], ARGV[i + 1], ARGV[i])
end
return 1
```

The script runs as one unit ([note 2](02-command-execution.md#33-lua-scripts)), so no crash can leave points added without the match marked, or the reverse. The worker sends `XACK` after the script returns. If it crashes between the two, the next delivery runs the script, which returns 0, and the worker acknowledges then.

### 4.2 Jobs that fail every time

A job whose data breaks the handler fails on every delivery. Each claim raises its delivery count, so the worker checks the count when it claims and moves the job aside after a limit:

![Entry 902 fails on every delivery; XAUTOCLAIM passes it between workers and raises its delivery count until the sixth delivery exceeds the limit of 5 and it moves to the dead-letter stream](assets/streams-and-work-queues/04-dead-letter.svg)

The **dead-letter stream** `jobs:scoring:dead` keeps the job, the error, and the original ID for someone to inspect, and the `XACK` stops the retries.

### 4.3 Measuring how far behind

`XINFO GROUPS jobs:scoring` reports two backlogs, and each one points to a different problem:

| Metric | Counts | Growing means | Fix |
|---|---|---|---|
| Lag (Redis 7.0+) | entries added that no consumer has received: 904 to 906 in the figure | workers are too few or too slow | add workers |
| Pending | entries delivered but not acknowledged | workers take jobs and do not finish them: they crash, hang, or fail | fix the workers; `XPENDING jobs:scoring scorers` shows who holds what, and for how long |

<details><summary>Predict: lag is 50,000 and pending is 20. What do you change?</summary>Add workers or speed them up. The workers finish what they take, but too few entries are being taken.</details>

## 5. Bounding the stream

Acknowledging an entry removes it from the PEL, not from the stream. Entries stay until something trims them, and a stream that is never trimmed grows until memory runs out. Trim on every write:

| Command | Keeps |
|---|---|
| `XADD jobs:scoring MAXLEN ~ 100000 * match 903` | about the newest 100,000 entries |
| `XADD jobs:scoring MINID ~ 1764152160000 * match 903` | entries with IDs from that millisecond on, so the last 24 hours |

The `~` lets Redis trim only whole nodes, and without it every trimming `XADD` rewrites part of the oldest node. The game ends about 200,000 matches a day, and each entry takes a few tens of bytes, so a day of jobs is a few megabytes.

<details><summary>Predict: why can XADD with MAXLEN ~ 100000 leave 100,060 entries?</summary>The ~ lets Redis remove only whole nodes. It removes nodes while the stream stays above the target, and the node it would have to split stays intact.</details>

> [!WARNING]
> Trimming ignores the PEL. An entry that is still pending can be trimmed, and the job is then gone. `XAUTOCLAIM` lists such IDs in the third part of its reply, so the worker can log them. Size `MAXLEN` far beyond the oldest pending entry, and alert on the age of the oldest pending entry, not only on the count.

## 6. Choosing between a list, a stream, and a log broker

A stream is one Redis key, so it lives on one Redis process and uses that process's single command thread ([note 2](02-command-execution.md)). Its retention is bounded by RAM, and its durability is the instance's: about a second of entries on a machine crash under AOF `everysec` ([note 5](05-persistence-rdb-and-aof.md)), plus whatever a failover drops ([note 7](07-replication-and-failover.md)).

Ordering is the other difference. A consumer group hands each new entry to whichever consumer asks next, so two entries for the same match can run at the same time on two workers, and the later one can finish first. A broker such as Kafka splits a topic into partitions and gives each partition to one consumer, so entries with the same key are processed in order. With Redis you get the same effect by splitting work across several streams by key, such as `jobs:scoring:{0}` to `jobs:scoring:{7}` chosen by match ID, each read by one consumer.

| | List with `BLMOVE` | Stream with a consumer group | Kafka topic |
|---|---|---|---|
| A crashed worker's jobs | Your reaper moves them back | `XAUTOCLAIM` after an idle limit | The partition moves to another consumer, which resumes from the last committed offset |
| Retry count | You build it | Delivery count in the PEL | You build it |
| Backlog metrics | Your own | Lag and pending in `XINFO GROUPS` | Consumer lag per partition |
| Order for one key | Single consumer only | Not kept across consumers | Kept within a partition |
| Retention and replay | Gone once removed | Until trimmed; bounded by RAM | Days on disk; replay from any offset |
| Throughput limit | One Redis core | One Redis core per stream | Partitions across many brokers |

A stream fits work queues and short event feeds that live inside a Redis deployment you already run. A broker fits when the log must survive for days, be replayed, or carry more than one Redis core can handle ([Messaging and Streams](../08-async/01-messaging-and-streams.md)).

## 7. Incidents

### The pending count grows while lag stays near zero

XINFO GROUPS shows pending rising every minute. Lag is close to 0 and workers look busy.

<details><summary>Cause and fix</summary>Workers take entries and never acknowledge them: they crash, hang, or hit an error path that skips XACK. Run XPENDING to see which consumers hold entries and for how long, check that every worker runs XAUTOCLAIM, and check that failures go to the dead-letter stream (sections 4.1 to 4.3).</details>

### The same match is scored twice

Some players get double points for one match. The logs show two workers finishing the same entry a few seconds apart.

<details><summary>Cause and fix</summary>The XAUTOCLAIM idle limit is shorter than the slowest scoring job, so a busy worker's entry was claimed by another, and the handler is not idempotent. Raise the limit above the slowest job and make the handler record the match as scored in the same script that adds the points (section 4.1).</details>

### Stream memory grows without limit

used_memory rises steadily, and MEMORY USAGE jobs:scoring keeps growing although every entry is acknowledged.

<details><summary>Cause and fix</summary>XACK removes entries from the PEL, not from the stream. Add MAXLEN ~ or MINID ~ to every XADD (section 5).</details>

### A scoring job disappears

A match is never scored. Its entry is not in the stream, not in the PEL, and not in the dead-letter stream.

<details><summary>Cause and fix</summary>The entry was trimmed while still pending, because MAXLEN was smaller than the backlog during an outage. XAUTOCLAIM reported its ID as deleted. Raise MAXLEN well above the worst backlog, log deleted IDs from XAUTOCLAIM, and alert on the age of the oldest pending entry (section 5).</details>

## 8. Interview use

- Start from the failure: `BRPOP` loses a job when the worker crashes, so the job must stay until the worker acknowledges it.
- Describe the consumer group's state: a last-delivered ID that hands out new entries, and a PEL with owner, delivery time, and delivery count for each unfinished entry.
- Say "at least once" and design for it: an idle limit above the slowest job, an idempotent handler, and a dead-letter stream after N deliveries.
- Separate the two backlogs: lag means add workers, pending means fix the workers.
- Bound the stream with `MAXLEN ~` and know that trimming can drop pending entries.
- Name the limits that point to a broker: one Redis core per stream, retention in RAM, no per-key order across consumers.

## 9. Recall drill

Write each command or answer, then open it.

<details><summary>1. Create the scorers group so that it receives only new jobs, creating the stream if it does not exist.</summary><code>XGROUP CREATE jobs:scoring scorers $ MKSTREAM</code></details>

<details><summary>2. Worker w3 reads up to 10 new jobs, waiting up to 5 seconds.</summary><code>XREADGROUP GROUP scorers w3 COUNT 10 BLOCK 5000 STREAMS jobs:scoring &gt;</code></details>

<details><summary>3. w3 finished entry 1764238560123-0.</summary><code>XACK jobs:scoring scorers 1764238560123-0</code></details>

<details><summary>4. w5 takes over up to 10 jobs idle for more than a minute.</summary><code>XAUTOCLAIM jobs:scoring scorers w5 60000 0-0 COUNT 10</code></details>

<details><summary>5. w3 restarts and wants its own unfinished jobs back.</summary><code>XREADGROUP GROUP scorers w3 STREAMS jobs:scoring 0</code></details>

<details><summary>6. Which consumers hold pending jobs, and how long have the oldest 10 been idle?</summary><code>XPENDING jobs:scoring scorers</code> for the summary, <code>XPENDING jobs:scoring scorers - + 10</code> for each entry's consumer, idle time, and delivery count.</details>

<details><summary>7. Read lag and pending for every group.</summary><code>XINFO GROUPS jobs:scoring</code></details>

<details><summary>8. Append match 903 and keep about the newest 100,000 entries.</summary><code>XADD jobs:scoring MAXLEN ~ 100000 * match 903</code></details>

<details><summary>9. A worker using BLMOVE crashes after scoring the match but before LREM. What happens to the job, and what does that require of the handler?</summary>The job stays in the worker's processing list until a reaper moves it back, and then another worker scores it again. The handler has to give the same result when it runs twice.</details>

## 10. Related notes

- [Redis Keys, Values, and Commands](01-keys-values-and-commands.md): the list queue this note replaces.
- [How Redis Runs Commands](02-command-execution.md): Lua scripts for the idempotent handler.
- [Redis Persistence: RDB and AOF](05-persistence-rdb-and-aof.md): how many entries a crash can lose.
- [Messaging and Streams](../08-async/01-messaging-and-streams.md): log brokers, partitions, and delivery guarantees in general.

Sources: Redis docs on [streams](https://redis.io/docs/latest/develop/data-types/streams/), [XAUTOCLAIM](https://redis.io/docs/latest/commands/xautoclaim/), [XPENDING](https://redis.io/docs/latest/commands/xpending/), and [XINFO GROUPS](https://redis.io/docs/latest/commands/xinfo-groups/); Redis 7.4 source for [`t_stream.c`](https://github.com/redis/redis/blob/7.4.0/src/t_stream.c) and [`stream.h`](https://github.com/redis/redis/blob/7.4.0/src/stream.h), and [`redis.conf`](https://github.com/redis/redis/blob/7.4.0/redis.conf).
