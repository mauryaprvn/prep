# Kafka Topics, Partitions, and the Log

## 1. A record on `order-events`

This note starts the Kafka series and uses the food-delivery platform from [Messaging and Streams](../08-async/01-messaging-and-streams.md). When a customer places order `o-58231`, `checkout` writes the order and an outbox row in one transaction, and its outbox relay sends one record to the topic `order-events`. A **topic** is a named stream of records, and a **record** is the unit a producer writes and a consumer reads. Once the broker has stored it, the record holds:

```text
topic       order-events
partition   47                          chosen by the producer from the key (section 2)
offset      3,841,600                   assigned by the partition's leader when it appends the record
timestamp   2026-11-27T19:22:10.402Z    CreateTime: set by the producer when it sent the record
key         o-58231                     7 bytes of UTF-8
headers     type         OrderPlaced
            traceparent  00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01
value       about 1 KB of Avro: event_id o-58231:OrderPlaced:1, type OrderPlaced, schema_version,
            stage 1, occurred_at 2026-11-27T19:22:10.311Z, producer checkout,
            restaurant r-7781, the card authorization ID
```

The broker treats the key and the value as byte arrays and never parses them. The key decides the partition (section 2), and on a compacted topic it also decides which records replace each other (section 6). **Headers** are name and value pairs that a consumer can read without deserializing the value: `notifications` reads the `type` header and skips the four event types it sends no push for. [Messaging and Streams](../08-async/01-messaging-and-streams.md) explains the envelope fields inside the value.

The **offset** is the record's position in its partition. Each partition has one **leader**, the broker that accepts writes for it (section 2). The leader assigns offsets in append order, starting at 0 when the partition is created, and never reuses one. An offset names a record only together with its partition, so offset 3,841,600 of partition 46 is a different record. Offsets can skip numbers, because compaction removes records (section 6) and transactions write marker records ([Kafka Delivery Guarantees](04-delivery-guarantees.md)), so a consumer must not assume that the next record is offset + 1.

Each topic picks one of two **timestamp types** with `message.timestamp.type`. `CreateTime`, the default, keeps the timestamp the producer set; `LogAppendTime` replaces it with the broker's clock at append. Kafka uses this record timestamp, not `occurred_at` in the value, for the time index, time-based retention, and seeks by time (sections 3 and 5). Under `CreateTime` the broker rejects a record stamped more than one hour ahead of its own clock (`message.timestamp.after.max.ms`, one hour by default since Kafka 4.0 and unlimited before), because one record with a future timestamp would keep its whole segment from expiring. Old timestamps are accepted.

### Record batches

A producer groups the records it sends to one partition into a **record batch**, and the broker writes the batch to disk as it arrived. The batch header is 61 bytes: the base offset, the first and largest timestamps, the compression codec, the leader epoch ([Kafka Replication and Failover](02-replication-and-failover.md)), and the producer ID, epoch, and sequence number that the idempotent producer uses ([Kafka Delivery Guarantees](04-delivery-guarantees.md)). Each record inside stores its offset and timestamp as small deltas from the header.

A batch holds what one producer sent to one partition within `linger.ms` (5 ms by default since Kafka 4.0), up to `batch.size` (16 KB). At the dinner peak `order-events` takes 1,200 records/s across 48 partitions, 25 per partition per second, which is one record every 40 ms on average. Those 25 are split among four producing services and their instances, so one relay instance sends a record to partition 47 much less often than once per 5 ms window. The batch that carries `o-58231`'s `OrderPlaced` holds just this one record.

## 2. Partitions and keys

A **partition** is one ordered, append-only log, and a topic is a set of partitions. `order-events` has 48, spread over the six brokers in three zones:

![The producer hashes key o-58231 to partition 47 and sends it to broker 3, which leads partition 47; the 48 partitions are spread over six brokers in three zones, eight leaders per broker, with followers of 47 on brokers 5 and 1](assets/topics-partitions-and-the-log/01-partitions-on-brokers.svg)

### Choosing a partition

The producer picks the partition for each record:

1. A record that names a partition goes there. Tools and repair scripts use this.
2. A record with a key goes to murmur2 of the key's bytes, made positive, modulo the partition count. `o-58231` hashes to 659,928,047, which is 47 mod 48.
3. A record with no key goes to a sticky partition. Since Kafka 3.3 the producer sends keyless records to one partition until `batch.size` bytes have gone there, then picks another, favouring partitions whose brokers have short send queues.

The producer then sends the batch to the partition's **leader**, the one broker that appends records for that partition. For partition 47 that is broker 3, and brokers 5 and 1 hold follower copies in the other two zones; [Kafka Replication and Failover](02-replication-and-failover.md) follows how they keep up.

The partition depends on the key's bytes and on the client's hash function, and the broker accepts whatever partition a producer names. Two producers that agree on `order_id` can still disagree on the partition. A key written by an Avro serializer starts with a schema-registry prefix, so its bytes differ from the plain UTF-8 string and so does its partition. librdkafka, the C library under the Python, Go, and .NET clients, uses a CRC32 hash by default (`partitioner=consistent_random`), and only `murmur2_random` matches the Java producer. Four services write events for every order, so all four must send the same key bytes through the same hash. If `restaurant` moved to a librdkafka client with the default partitioner, its `FoodReady` for `o-58231` would land in another partition, and no broker or consumer would report an error.

### Order inside one partition

The leader appends batches in the order they arrive, so the offsets give each partition one order, and consumers read in offset order. Partition 47 at the dinner peak:

```text
order-events-47                                          about 25 records/s
offset       key       type                 producer
3,841,600    o-58231   OrderPlaced          checkout
3,841,601    o-58250   FoodReady            restaurant
3,841,602    o-58297   CourierArriving      dispatch
...
3,856,398    o-58231   RestaurantAccepted   restaurant    about 10 minutes later
...
3,906,123    o-58231   Delivered            dispatch      about 43 minutes after OrderPlaced
```

Records of different orders interleave. Every record of `o-58231` is in partition 47, in the order the leader received them, whichever service sent them. Nothing orders a record in partition 47 against one in partition 46. Because four producers write for one key, arrival order can differ from the order in which the events happened, and [Messaging and Streams](../08-async/01-messaging-and-streams.md) covers the per-field merge and `event_id` dedup that consumers use against that.

A record without a key loses this order. If a `restaurant` release sent `FoodReady` with a null key, the sticky partitioner would spread those records over all 48 partitions. The consumer of partition 47 would see every event of `o-58231` except `FoodReady`, which some other consumer would process at its own pace.

### One key, one partition

`dispatch-requests` is keyed by `zone_id` and has 12 partitions. murmur2 of `z-114` is 95,392,917, which is 9 mod 12, so every matching request for the stadium district lands on partition 9. The one matcher that owns partition 9 handles them one at a time at 2 orders/s. `z-113` and `z-121` also hash to 9 and wait behind `z-114` during a concert. A different partition count would move `z-114` to another partition, but still to exactly one. [Messaging in Production](../08-async/04-messaging-in-production.md) covers the fixes.

### Adding partitions

A topic's partition count can grow and can never shrink. Growing `order-events` from 48 to 64 creates partitions 48 to 63, empty, and leaves every existing record where it is. Each producer learns the new count at its next metadata refresh, at most `metadata.max.age.ms` (5 minutes) later, and from then on hashes keys mod 64:

![Six order keys mapped to partitions with 48 and with 64 partitions: only o-58231 keeps partition 47; o-58232 moves from 30 to 62, leaving its earlier records in partition 30 while new records go to partition 62](assets/topics-partitions-and-the-log/02-keys-48-to-64.svg)

| Key | 48 partitions | 64 partitions |
|---|---|---|
| `o-58231` | 47 | 47 |
| `o-58232` | 30 | 62 |
| `o-58233` | 27 | 59 |
| `o-58234` | 3 | 19 |
| `o-58235` | 35 | 3 |
| `o-58236` | 13 | 45 |

A key keeps its partition only when its hash leaves the same remainder mod 48 and mod 64, which is true for one hash in four. Doubling to 96 keeps half, because a key in partition p either stays or moves to p + 48. A key that moves has its history split:

- Its earlier records stay in the old partition and its new records go to the new one. The consumer of partition 62 can process `o-58232`'s `FoodReady` while the consumer of partition 30 has not yet reached `RestaurantAccepted`.
- Producer instances refresh their metadata at different moments, so for up to five minutes some send `o-58232` to 30 and others to 62, and its events alternate between the two partitions.
- A group with `auto.offset.reset=latest` can skip the first records written to a new partition ([Kafka Consumer Groups and Offsets](03-consumer-groups-and-offsets.md)).
- On a compacted topic, the key's last value from before the change stays in the old partition (section 6).

For these reasons `notifications` sized `order-events` at 48 partitions instead of the 36 that its catch-up headroom required. [Messaging in Production](../08-async/04-messaging-in-production.md) gives the procedure for growing a live topic.

### What a partition costs

Each partition adds work in several places, whether or not it carries traffic:

- Brokers keep three files for each segment of each replica, a log and two indexes (section 3), and memory-map the indexes. The Kafka docs size the file-descriptor limit as partitions × (partition size / segment size), and warn that 50,000 partitions on one broker need 100,000 memory-map areas, above the usual Linux default of about 65,535.
- Followers fetch every partition they replicate, and a record becomes readable only after the in-sync followers have copied it ([Kafka Replication and Failover](02-replication-and-failover.md)). More partitions between the same brokers means more fetch work for each record to wait behind.
- When a broker fails, every partition it led needs a new leader. Broker 3 leads 8 partitions of `order-events`; a broker that leads thousands takes longer to fail over.
- A producer keeps one open batch per partition, so the same traffic over more partitions makes smaller batches, more header overhead, and weaker compression (section 4). A consumer buffers fetched data for each partition assigned to it.

In 2018, with ZooKeeper, the Kafka project advised at most about 4,000 partitions per broker and 200,000 per cluster; the cluster limit came from the ZooKeeper-based controller, which KRaft has since replaced. Amazon MSK recommends at most 1,000 partition replicas on an `m5.large` broker and 4,000 on `m5.4xlarge` and larger. The platform's five topics and `__consumer_offsets` (50 partitions by default) add up to 140 partitions, 420 replicas, and 70 replicas per broker, before the retry, DLQ, and Kafka Streams internal topics. This platform is far below those limits, so consumer parallelism and key movement set its partition counts; [Messaging in Production](../08-async/04-messaging-in-production.md) does the sizing.

## 3. The partition on disk

Each replica of a partition is a directory under the broker's `log.dirs`, named after the topic and partition. Broker 3's copy of partition 47 holds a log split into **segments**. Each segment is a `.log` file of record batches, named with the offset of its first record padded to 20 digits, plus two index files with the same name. The newest segment is the **active segment**: the leader appends only there, and the closed segments behind it never change again except through compaction (section 6). The figure assumes about 1 KB per record on disk, so a 1 GiB segment holds about 1.05 million records, and the average rate of 185 records/s over 48 partitions, which is 333 MB per partition per day:

![The directory order-events-47 holds two closed 1 GiB segments and the active segment, each with an offset index and a time index; a fetch for offset 2,928,650 picks the segment with base offset 2,481,437, binary-searches its offset index to byte 457,955,502, and reads forward one batch](assets/topics-partitions-and-the-log/03-segment-lookup.svg)

The leader **rolls** the active segment, closing it and starting a new file named with the next offset, when the segment reaches `segment.bytes` (1 GiB by default) or has been open for `segment.ms` (7 days). Partition 47 fills a gigabyte in about 3.2 days, so size rolls it. A partition with little traffic rolls only on time, and that matters because retention and compaction act on closed segments only (sections 5 and 6).

### Finding one offset

`analytics` asks broker 3 for partition 47 from offset 2,928,650. The broker takes three steps:

1. It picks the segment with the largest base offset at or below the target. The base offsets of all segments are in memory, so this is a search over three numbers, and the answer is 2,481,437.
2. It subtracts the base offset to get the relative offset 447,213 and binary-searches that segment's **offset index**. The index is sparse: one 8-byte entry (a 4-byte relative offset and a 4-byte byte position) for about every 4 KB of batches (`index.interval.bytes`). A full segment's index has 262,144 entries in 2 MiB, so the search takes 18 steps in memory. The largest entry at or below the target is 447,212, at byte 457,955,502.
3. It reads the `.log` file from that byte, skips the batch at 447,212, and sends from the batch holding 447,213 onward, up to the fetch's size limit.

The broker sends whole batches, so a fetch that starts in the middle of a multi-record batch also returns the records before the requested offset, and the consumer drops them.

The **time index** maps timestamps to offsets in the same way, with 12-byte entries of an 8-byte timestamp and a 4-byte relative offset. The broker adds a time index entry next to an offset index entry only when the batch's largest timestamp is higher than the last entry's, and adds a final entry when the segment rolls, so the last entry holds the segment's newest timestamp. The active segment's two indexes are preallocated at 10 MiB (`segment.index.bytes`) and trimmed to their real size when it rolls. The other files hold producer state for the idempotent producer (`.snapshot`, [Kafka Delivery Guarantees](04-delivery-guarantees.md)), the offset at which each leader epoch began (`leader-epoch-checkpoint`, [Kafka Replication and Failover](02-replication-and-failover.md)), and the topic ID (`partition.metadata`).

## 4. Sequential appends, the page cache, and zero copy

### Appending to the page cache

The leader appends each batch to the end of the active segment with an ordinary file write. The write lands in the **page cache**, the kernel's in-memory copy of file pages, and the kernel writes the dirty pages to disk in the background. Kafka does not call `fsync` after each write by default (`flush.messages` and `flush.ms` are unlimited). A record survives a broker crash because other brokers hold copies of it ([Kafka Replication and Failover](02-replication-and-failover.md)), and a broker that crashed checks its newest segment, truncates it at the last valid batch, and catches up from the leader. Each partition's writes go to the end of one file, so the disk sees sequential writes. A database, by contrast, must `fsync` its log before it acknowledges a commit ([Write-Ahead Logging and Crash Recovery](../04-storage/02-write-ahead-logging.md)).

### Reading from the page cache

Kafka keeps no record cache on the JVM heap. Reads go through the page cache, which holds the most recently written and read file pages in whatever memory the heap leaves free. A consumer that keeps up asks for records written moments ago, which are still in memory, and the disks see almost no reads.

How far a consumer can fall behind and still read from memory depends on the page cache size and the write rate into it. Followers write their copies through the page cache too, so every replica counts. Assume brokers with 64 GB of RAM leave about 50 GB for the page cache, and that `status-builder` writes one 300-byte record to `order-status` for each event it reads:

```text
writes per broker at peak    (1.2 MB/s order-events + 10 MB/s courier-locations + 0.36 MB/s order-status)
                             × 3 replicas / 6 brokers ≈ 5.8 MB/s
page cache window            50 GB / 5.8 MB/s ≈ 8,600 s ≈ 2.4 hours of peak writes
```

A consumer within about two hours of the end reads from memory. A replay of yesterday reads from disk.

### Zero copy

To serve a fetch, the broker finds the byte range (section 3) and calls `sendfile`, which makes the kernel copy those bytes from the page cache straight to the socket. The record bytes never enter the JVM, and since the batch on disk is the batch the producer sent, the broker has nothing to re-encode. On a TLS listener the bytes must be encrypted in user space, so Kafka does not use `sendfile` there and copies each fetched batch through the JVM.

### Batching and compression

The producer compresses each batch as a whole (`compression.type`, off by default), the broker stores it compressed (the topic's default `compression.type=producer` keeps the producer's codec), and the consumer decompresses it. Compression finds repeated bytes across records, so it depends on batch size. An `order-events` batch holds one record (section 1) and gains little. `courier-locations` receives about 4,200 pings/s per partition at peak. If the ingest tier ran ten producer instances, each would collect about two pings per partition in 5 ms; a 50 ms linger would collect about 20, at the cost of 50 ms more delay per ping.

### A consumer reading old segments

A replay reads segments that left the page cache long ago, so the broker reads them from disk, and the pages it loads push out pages that caught-up consumers still need. The replay also blocks the broker's network threads: they call `sendfile`, and when the bytes are not in memory the call waits until the disk delivers them. Every other response queued on that thread waits, including acknowledgements to producers, so a replay by `analytics` can show up as produce latency for `checkout`. KAFKA-7504 describes this and proposes reading the pages into memory from a request-handler thread first; the issue is still open. Run large replays at a limited rate, give brokers more memory or SSDs, or serve old data from tiered storage, which reads remote segments on separate threads (section 7).

## 5. Retention and replay

With `cleanup.policy=delete`, the default, Kafka removes data one closed segment at a time. Every 5 minutes (`log.retention.check.interval.ms`) the broker walks each partition's segments from the oldest:

- By time, it deletes a segment once the segment's newest timestamp, the last entry of its time index, is older than `retention.ms`, and stops at the first segment that has not expired.
- By size, it deletes the oldest segments while the partition would still hold at least `retention.bytes` without them. The limit applies to each partition, not to the topic.

Retention is therefore a lower bound. The oldest segment of partition 47 holds records back to 2026-11-20, but its newest record is from 2026-11-23 17:36, so the whole segment stays until 2026-11-30 17:36. Each partition holds between 7 and about 10.2 days, 2.3 to 3.4 GB per replica, instead of the 2.3 GB that 7 days alone would suggest. A partition that rolls only on `segment.ms` keeps records up to 14 days old. Smaller segments make deletion more precise and cost more files.

`courier-locations` sets both limits. Each of its partitions takes about 0.83 MB/s at peak, so 6 hours is about 18 GB, under the 20 GB `retention.bytes`, and time deletes first. The size limit caps one copy of the topic at 12 × 20 GB = 240 GB. A release that quadruples the ping rate fills 20 GB in about 1.7 hours instead, and a consumer further behind than that loses records it never read; [Messaging in Production](../08-async/04-messaging-in-production.md) works through that incident.

### Replaying

Reading does not delete anything, so a consumer can read any offset from the partition's **log start offset** (1,432,861 for partition 47) to its end. A consumer group replays by moving its position to a stored offset, to the beginning, or to a time. A seek by time sends a `ListOffsets` request, and the broker answers from the time index: it skips segments whose newest timestamp is older than the target, binary-searches the time index of the first segment that is not, and scans forward to the earliest offset stamped at or after the target. Under `CreateTime`, the clocks of four producers stamp `order-events`, so timestamps inside a partition do not always increase; a few records after the returned offset can carry earlier stamps. A consumer that asks for an offset below the log start offset gets `OFFSET_OUT_OF_RANGE` and falls back to `auto.offset.reset` ([Kafka Consumer Groups and Offsets](03-consumer-groups-and-offsets.md)).

## 6. Compaction on `order-status`

`status-builder` folds `order-events` into one status per order on `order-status`, keyed by `order_id`, and `order-tracking` rebuilds its in-memory view from that topic when it starts. Only the newest status of each order matters, so the topic uses compaction: with `cleanup.policy=compact`, Kafka keeps at least the newest record for each key and removes older ones. `order-status` has 12 partitions, and since 12 divides 48, `o-58231` lands in partition 47 mod 12 = 11, together with `o-58235`:

![Compaction of order-status partition 11: the cleaner maps each key in the dirty section to its latest offset, then recopies the log keeping only records whose offset is the latest for their key; offsets keep their values, the tombstone for o-31834 stays for delete.retention.ms, and the active segment is not touched](assets/topics-partitions-and-the-log/04-compaction.svg)

### How the cleaner works

A **cleaner** thread (`log.cleaner.threads`, 1 by default) picks the log with the largest share of **dirty** bytes, the closed segments written since its last pass, once that share reaches `min.cleanable.dirty.ratio` (0.5). The active segment is never part of a pass. A pass on partition 11:

1. Reads the dirty section and builds an **offset map** from each key to its latest offset there. Each entry takes 24 bytes, so the default 128 MiB buffer at its 0.9 load factor holds about 5 million keys, and a dirty section with more distinct keys takes several passes.
2. Recopies the log from its start through the end of the dirty section into new segment files, skipping every record whose key has a later offset in the map, and merges small neighbouring segments up to `segment.bytes`.
3. Swaps the new segments in for the old ones.

Surviving records keep their offsets and their order. The map covers only the dirty section, but step 2 also recopies the clean section, so an old record there goes too when the map holds a later record for its key.

### Tombstones

A record with a key and a null value is a **tombstone**, which tells the cleaner to remove every earlier record for that key. A deletion request for order `o-31834` becomes the tombstone at 52,051,402 ([Messaging in Production](../08-async/04-messaging-in-production.md) covers the request process). The cleaner removes the earlier `DELIVERED` on its next pass and keeps the tombstone for `delete.retention.ms` (1 day) after that pass, so a consumer reading the topic in that window sees the deletion. A later pass removes the tombstone itself.

### What a reader sees

`order-tracking` reads each partition from its log start offset to the end and applies records in order, so a later record for a key replaces an earlier one. A reader that starts at the beginning sees at least the final record of every key, in the order they were written, and it also sees older values still in the dirty section or the active segment, which the replace rule handles. Startup reads more than the 18 GB of live statuses: cleaning starts only once dirty bytes reach half the log, so a partition can hold up to about twice its live data, and `order-tracking` may read up to about 36 GB before its view is current.

A reader that stops partway for longer than `delete.retention.ms` can miss a tombstone. It applied the old value before stopping, the cleaner removed the tombstone while it was away, and when it resumes it reads past that offset and keeps the deleted key.

### Why removed records stay readable for days

The cleaner never touches the active segment, so an overwritten status or a tombstoned order stays readable at least until its segment rolls. Partition 11 takes about 400 MB per day at the average rate, with one record per event as assumed in section 4, so a 1 GiB segment rolls about every 2.7 days, and then the pass still waits for the dirty ratio. `max.compaction.lag.ms` (unlimited by default) sets a deadline: once a record has waited that long, the broker rolls the active segment if needed and the log becomes eligible for cleaning whatever its dirty ratio. The docs describe the deadline as best effort. A topic that must remove deleted keys within a set time needs it.

### Compact and delete

`order-status` uses `cleanup.policy=compact,delete` with `retention.ms` of 30 days. Compaction keeps one record per order, and time retention deletes whole segments whose newest record is older than 30 days, so an order that has not changed for 30 days drops out of the topic. At 2 million orders a day that leaves about 60 million keys, 18 GB at 300 bytes each. Retention still works per segment: the cleaner merges segments, so an old order that shares a merged segment with newer records stays until the newest of them expires.

Adding partitions hurts a compacted topic more than a plain one. Growing `order-status` from 12 to 16 partitions would move `o-58231` from partition 11 to 15. Its last status before the change would stay in partition 11, and no later record for the key would ever arrive there to replace it. `order-tracking` would read two statuses for the order, and the one it keeps would depend on which partition it read last. With 30-day retention the stale copy expires after a month; on a topic with only `compact`, it stays.

### `__consumer_offsets`

Kafka stores consumer groups' committed offsets in an internal compacted topic, `__consumer_offsets`, which has 50 partitions by default. Each commit is a record keyed by group, topic, and partition, so compaction keeps the latest commit for each, and an expired group's offsets are removed with tombstones. [Kafka Consumer Groups and Offsets](03-consumer-groups-and-offsets.md) covers the coordinator that writes them.

## 7. Tiered storage and diskless topics

### Tiered storage

**Tiered storage** (KIP-405) keeps recent segments on broker disks and moves closed segments to an object store such as S3. It was early access in Kafka 3.6 and became production-ready in 3.9. A broker enables it with `remote.log.storage.system.enable` and a plugin that implements `RemoteStorageManager` for your store; Apache Kafka ships no production plugin. A topic opts in with `remote.storage.enable=true`. Then `retention.ms` and `retention.bytes` bound the data in both tiers, and `local.retention.ms` and `local.retention.bytes` bound what stays on the brokers.

Suppose `order-events` kept 90 days for replays and backfills instead of 7, with one day locally:

![Tiered storage for order-events partition 47 with 90-day retention: the leader copies each closed segment to the object store, which holds about 28 segments; brokers keep only the active segment and the newest closed segment until it is a day old; a replay of old offsets is served from the object store by separate read threads](assets/topics-partitions-and-the-log/05-tiered-storage.svg)

After the active segment rolls, the leader copies the closed segment and its indexes to the object store and records the copy in an internal metadata topic. Once a segment is uploaded and its newest record is older than `local.retention.ms`, each replica deletes its local copy. A fetch for an offset below the local log start offset is served from the object store on a separate pool of remote-read threads, so a replay does not block a network thread on a disk read.

```text
whole topic, 90 days    185 records/s × 1 KB × 86,400 s × 90 ≈ 1.44 TB
without tiering         1.44 TB × 3 replicas ≈ 4.3 TB of broker disk
with tiering            1.44 TB in the object store, which keeps its own redundancy
                        + per replica at most the active segment and one closed segment, about 2 GiB
                          × 144 replicas ≈ 290 GiB of broker disk
```

The segment size bounds the local data more than `local.retention.ms` does. A segment can be uploaded only after it closes, and partition 47 takes 3.2 days to fill one, so each replica holds up to about 4 days of data even with one day of local retention. Lower `segment.bytes` or `segment.ms` to keep less on the brokers. Smaller local logs also make reassignment and recovery faster, because a new replica copies only the local part ([Kafka Replication and Failover](02-replication-and-failover.md)).

Compacted topics cannot use tiered storage, so `order-status` stays on broker disks. Since 3.9 a topic can turn tiered storage off again (KIP-950). Kafka 4.4 adds `remote.copy.lag.ms` and `remote.copy.lag.bytes`, which postpone the upload so that a segment spends less time stored in both tiers (KIP-1241).

### Diskless topics

A classic topic pays for replication between zones: two followers in other zones copy every record the leader appends. **Diskless topics** (KIP-1150) would have brokers write record data straight to object storage and drop broker-to-broker replication. The Kafka project accepted KIP-1150, a high-level proposal, on 2 March 2026. The design itself is in KIP-1163 (core) and KIP-1164 (coordinator), which are still under discussion, and no Apache Kafka release, 4.4 included, ships diskless topics. Kafka-compatible systems such as WarpStream already work this way.

The KIP-1163 draft describes the produce path:

1. Any broker accepts a produce request for a diskless partition and buffers batches from many partitions together, for up to 250 ms or 4 MiB.
2. It uploads the buffer to the object store as one object.
3. It sends the batches' locations to the diskless coordinator, which assigns offsets in each partition and stores the assignment.
4. After the coordinator commits, the broker acknowledges every producer whose batches were in the object.

The draft targets a median produce latency of about 500 ms and a p99 of 1 to 2 seconds, mostly from the buffering and the upload. On this platform `courier-locations` would be the candidate: it carries most of the cluster's replicated bytes, and a location one second older still serves dispatch, which gets a ping every 4 seconds. [Messaging in Production](../08-async/04-messaging-in-production.md) prices the cross-zone traffic.

## 8. Incidents

### Produce latency on broker 3 rises while `analytics` replays

During an `analytics` backfill of last week's `order-events`, the p99 of `checkout`'s produce requests to broker 3 rises from milliseconds to hundreds of milliseconds, and the broker's disk reads climb from almost zero.

<details><summary>Cause and fix</summary>The replay reads segments that are no longer in the page cache. A network thread blocks in sendfile while the disk reads them, and every response queued on that thread waits, produce responses included (section 4, KAFKA-7504). The replay also pushes out pages that caught-up consumers need. Limit the replay's rate with a client quota, run it off-peak, add memory or faster disks, or move old data to tiered storage, whose remote reads run on separate threads.</details>

### One order's events arrive on two partitions after a `restaurant` rewrite

After `restaurant` moved from the Java client to a Python service, consumers of `order-events` sometimes handle an order's `FoodReady` before its `RestaurantAccepted`, and the two records are in different partitions.

<details><summary>Cause and fix</summary>The Python client uses librdkafka, whose default partitioner hashes keys with CRC32, so the same order_id lands in a different partition than the Java producers choose (section 2). Set partitioner=murmur2_random and check that the key serializer writes the same UTF-8 bytes. Records already written to the wrong partitions stay there, so consumers rely on the per-field merge and event_id dedup (Messaging and Streams) until those orders finish.</details>

### A tombstoned key is still readable two days later

A deletion request wrote a tombstone for `o-31834` to `order-status`. Two days later a check that reads partition 11 from the beginning still finds its old `DELIVERED` record.

<details><summary>Cause and fix</summary>The tombstone sits in the active segment, which the cleaner never touches. Partition 11 rolls about every 2.7 days, and after the roll the log waits until its dirty ratio reaches 0.5 (section 6). Set max.compaction.lag.ms, and if needed segment.ms, to the deletion deadline.</details>

### `order-tracking` shows old statuses after `order-status` grew

After `order-status` grew from 12 to 16 partitions, `order-tracking` instances that restart show some orders at an earlier status, and different instances disagree.

<details><summary>Cause and fix</summary>The keys that moved left their last status from before the change in the old partition, where nothing replaces it, so a rebuilding reader holds two values for those orders and keeps whichever partition it read last (section 6). Do not add partitions to a compacted state topic. Create a new topic with the new count, rebuild it from order-events with status-builder, and move readers to it.</details>

### Disk use on `order-events` exceeds what 7 days predicts

Each `order-events` replica uses up to about 3.4 GB instead of the 2.3 GB that 7 days of records take, and a consumer can still read records from 10 days ago.

<details><summary>Cause and fix</summary>Retention deletes whole segments, and only once a segment's newest record is past retention.ms. A 1 GiB segment on partition 47 spans about 3.2 days, so the oldest one keeps records up to about 10.2 days old (section 5). Lower segment.bytes or segment.ms if retention must be tighter. If one segment never expires, look for a record with a future timestamp; since 4.0 the broker rejects timestamps more than an hour ahead.</details>

## 9. Interview use

- Say who sets each part of a record: the producer picks the partition from the key, the leader assigns the offset, and under `CreateTime` the producer sets the timestamp.
- State the ordering rule with its mechanism: order holds within a partition, and a key always maps to one partition through murmur2 of its bytes mod N, as long as every producer uses the same bytes and the same hash.
- Explain why the partition count is chosen up front: growing 48 to 64 moves three keys in four, splits each moved key's history across two partitions, and leaves stale values in compacted topics.
- Name what a partition costs: files and memory maps on brokers, replication fetch work, leader elections on failover, and smaller producer batches. Give the scale: this platform has 70 replicas per broker against guidance in the thousands.
- Explain why Kafka is fast: appends go to the end of a file in the page cache with no per-write `fsync`, durability comes from replicas, fetches use `sendfile` except under TLS, and producers compress whole batches. Add the limit: a replay of segments that are no longer in memory blocks network threads.
- Describe retention as whole-segment deletion by the newest timestamp, with `retention.bytes` per partition, so data lives at least as long as configured.
- Describe compaction as the latest record per key with tombstones kept for `delete.retention.ms`, and say why deletion lags: the active segment is never cleaned.
- Separate tiered storage (production-ready since 3.9, not for compacted topics) from diskless topics (a high-level KIP accepted in 2026, not in any release as of 4.4).

## 10. Recall drill

Answer each, then open it.

<details><summary>1. Which partition of order-events does o-58231 go to, and which component decides?</summary>Partition 47. The producer computes murmur2 of the key's UTF-8 bytes, clears the sign bit, and takes the result mod 48: 659,928,047 mod 48 = 47.</details>

<details><summary>2. order-events grows from 48 to 64 partitions. What share of keys keeps its partition, and what share would keep it at 96?</summary>About a quarter at 64, because the remainders mod 48 and mod 64 agree for one hash in four. Half at 96, because each key either stays in p or moves to p + 48.</details>

<details><summary>3. A Java producer and a Python producer both write order_id keys to order-events. What must match?</summary>The key bytes and the hash. The Python client uses librdkafka, so it needs partitioner=murmur2_random and a serializer that writes the same UTF-8 string.</details>

<details><summary>4. Trace a fetch for offset 2,928,650 on partition 47.</summary>Pick segment 2,481,437 (largest base offset at or below the target), binary-search its offset index for relative offset 447,213, find the entry for 447,212 at byte 457,955,502, read one batch forward, and send from the batch holding 447,213.</details>

<details><summary>5. retention.ms is 7 days. Can a consumer read a 9-day-old record on order-events?</summary>Yes, if the record's segment also holds a record younger than 7 days. Retention deletes a segment only when its newest record has expired.</details>

<details><summary>6. courier-locations has retention.bytes of 20 GB and 12 partitions. What is the most one copy of the topic can hold?</summary>About 240 GB, because the limit applies per partition, plus up to one segment per partition while the next deletion is pending.</details>

<details><summary>7. A tombstone for a key was written an hour ago. Why can the key's old value still be read next week?</summary>The cleaner skips the active segment, which rolls only at segment.bytes or segment.ms, and then waits for the dirty ratio to reach min.cleanable.dirty.ratio. max.compaction.lag.ms sets a deadline.</details>

<details><summary>8. Why can't order-status use tiered storage?</summary>Tiered storage does not support compacted topics.</details>

<details><summary>9. Can you create a diskless topic on Kafka 4.4?</summary>No. KIP-1150 was accepted on 2 March 2026, but the implementing KIPs (1163 and 1164) are still under discussion and no release ships the feature.</details>

## 11. Settings

| Setting | Default | Design answer it changes |
|---|---|---|
| `retention.ms` | 7 days | How far back consumers can replay; must exceed the worst consumer lag |
| `retention.bytes` | unlimited | A per-partition cap, so the topic cap is this times the partition count |
| `segment.bytes` | 1 GiB | How precisely retention and tiering act, and how many files a partition needs |
| `segment.ms` | 7 days | When a quiet partition's active segment rolls, and with it when deletion and compaction can start |
| `cleanup.policy` | `delete` | `compact` keeps the latest record per key; `compact,delete` adds time or size retention |
| `delete.retention.ms` | 1 day | How long a reader has to see a tombstone |
| `min.cleanable.dirty.ratio` | 0.5 | How often the cleaner runs, and that a compacted log can reach about twice its live size |
| `max.compaction.lag.ms` | unlimited | A deadline for removing overwritten and deleted records |
| `message.timestamp.type` | `CreateTime` | Whose clock drives retention and seeks by time |
| `remote.storage.enable`, `local.retention.ms` | `false`, same as `retention.ms` | Whether old segments move to object storage, and how much stays on brokers |
| `partitioner` (librdkafka clients) | `consistent_random` | Must be `murmur2_random` to place keys where Java producers do |

## 12. Related notes

- [Messaging and Streams](../08-async/01-messaging-and-streams.md): broker families, ordering defences, and the event envelope.
- [Kafka Replication and Failover](02-replication-and-failover.md): followers, the high watermark, and what happens when broker 3 fails.
- [Kafka Consumer Groups and Offsets](03-consumer-groups-and-offsets.md): the poll loop, committed offsets, and `auto.offset.reset`.
- [Kafka Delivery Guarantees](04-delivery-guarantees.md): producer IDs and sequence numbers, transactions, and markers.
- [Messaging in Production](../08-async/04-messaging-in-production.md): sizing partitions, hot keys, retention racing lag, and data deletion.
- [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md): hash and range partitioning in general.
- [Write-Ahead Logging and Crash Recovery](../04-storage/02-write-ahead-logging.md): a database log that must `fsync` before a commit.
- [LSM Trees](../04-storage/04-lsm-trees.md): compaction that merges files sorted by key, where Kafka's keeps offset order.

Sources: Apache Kafka 4.4 docs for [design](https://kafka.apache.org/44/design/design/) (persistence, efficiency, compaction), [the message format](https://kafka.apache.org/44/implementation/message-format/), [the log](https://kafka.apache.org/44/implementation/log/), [topic configs](https://kafka.apache.org/44/configuration/topic-configs/), [broker configs](https://kafka.apache.org/44/configuration/broker-configs/), [producer configs](https://kafka.apache.org/44/configuration/producer-configs/), [hardware and OS](https://kafka.apache.org/44/operations/hardware-and-os/), and [tiered storage](https://kafka.apache.org/44/operations/tiered-storage/); [KIP-33](https://cwiki.apache.org/confluence/display/KAFKA/KIP-33+-+Add+a+time+based+log+index) (time index), [KIP-794](https://cwiki.apache.org/confluence/display/KAFKA/KIP-794%3A+Strictly+Uniform+Sticky+Partitioner) (keyless partitioning), [KIP-1150](https://cwiki.apache.org/confluence/display/KAFKA/KIP-1150%3A+Diskless+Topics) and [KIP-1163](https://cwiki.apache.org/confluence/display/KAFKA/KIP-1163%3A+Diskless+Core) (diskless topics); release announcements for [3.6](https://kafka.apache.org/blog/2023/10/10/apache-kafka-3.6.0-release-announcement/), [3.9](https://kafka.apache.org/blog/2024/11/06/apache-kafka-3.9.0-release-announcement/), and [4.4](https://kafka.apache.org/blog/2026/10/22/apache-kafka-4.4.0-release-announcement/); [KAFKA-7504](https://issues.apache.org/jira/browse/KAFKA-7504) (blocking `sendfile`); [librdkafka configuration](https://github.com/confluentinc/librdkafka/blob/master/CONFIGURATION.md); the Kafka blog post [Apache Kafka Supports 200K Partitions Per Cluster](https://blogsarchive.apache.org/kafka/entry/apache-kafka-supports-more-partitions) (2018); [Amazon MSK best practices](https://docs.aws.amazon.com/msk/latest/developerguide/bestpractices.html); [Aiven on KIP-1150's acceptance](https://aiven.io/blog/kip-1150-accepted-and-the-road-ahead).
