# Kafka Replication and Failover

## 1. Three copies of partition 47

This note continues the food-delivery platform from [Kafka Topics, Partitions, and the Log](01-topics-partitions-and-the-log.md), where Kafka's partitioner places order `o-58231` in partition 47 of `order-events`. [Replication](../05-scaling-data/01-replication.md) covers leader-follower replication in general. This note follows one partition through Kafka's version of it.

Kafka replicates each partition on its own. `order-events` has replication factor 3, so each of its 48 partitions has three **replicas**: copies of the same log on three brokers. One replica is the **leader**. It takes every write for the partition and, by default, serves every read. The other two are **followers**. They copy the leader's log with the same records at the same offsets.

The cluster's six brokers sit in three zones, and each broker sets `broker.rack` to its zone. When a topic is created, Kafka spreads each partition's replicas across min(racks, replication factor) racks, so every `order-events` partition has one replica per zone. Partition 47's **replica list** is `[3, 5, 1]`: broker 3 in `az-b`, broker 5 in `az-c`, broker 1 in `az-a`. The first broker in the list is the **preferred leader**, the replica that Kafka moves leadership back to after a failure.

![Partition 47 has replicas on broker 3 (leader, az-b), broker 5 (az-c) and broker 1 (az-a); checkout's produce request goes to broker 3, the followers fetch the record, and broker 3 acknowledges once both have it](assets/replication-and-failover/01-replica-placement.svg)

Followers pull. Each follower sends the leader a **fetch request**, the same request a consumer sends, naming the next offset it needs, and appends the records that come back. Pulling lets each follower take records at its own pace and in batches, as a consumer does. Each fetch also tells the leader how far that follower has got: a fetch from 3,841,601 means the follower holds everything before that offset. In step 4 broker 3 learns that both followers hold offset 3,841,600, and only then, in step 5, does it answer `checkout`. Step 2 checks the ISR, the set of replicas the leader waits for, which sections 2 and 3 explain.

Losing a whole zone removes one replica of every partition and leaves two. If `az-b` goes, brokers 3 and 4 go with it, the 16 partitions they led get new leaders in the other two zones (section 4), and each partition keeps the two replicas that `order-events` needs to go on accepting writes (section 3).

## 2. What followers copy and what consumers can read

### Log-end offset and high watermark

Two offsets describe a partition's progress. A replica's **log-end offset** (LEO) is the offset its next record will get, one past its last record. The leader's **high watermark** (HW) is the lowest log-end offset among the **in-sync replicas** (ISR), the replicas the leader currently waits for, as the leader last heard them in fetch requests. Normally all three replicas are in the ISR; the next subsection gives the rules for leaving it. Every record below the high watermark is on every in-sync replica, and Kafka calls it **committed**.

At the dinner peak `order-events` receives 1,200 records per second, about 25 per second in each partition, so the replicas differ by a few records at any moment. This is partition 47 at about 19:22 on a Friday:

![Partition 47 logs on brokers 3, 5 and 1: the leader holds offsets up to 3,841,611, broker 5 up to 3,841,609, broker 1 up to 3,841,607, so the high watermark is 3,841,608 and consumers read offsets below it](assets/replication-and-failover/02-leo-and-high-watermark.svg)

Broker 3 has appended up to 3,841,611. Broker 5's last fetch asked for 3,841,610 and broker 1's for 3,841,608, so the high watermark is 3,841,608. Consumers read only offsets below the high watermark, whatever `acks` the producer used, so no consumer reads a record that a failover to an in-sync replica can remove (section 4). With `acks=1` the producer can therefore hear that a record is written before any consumer can read it. Section 5 shows the elections that break the guarantee. Followers learn the high watermark from the leader's fetch responses, so a follower's copy of it trails the leader's by one fetch. Transactions add a second limit for `read_committed` consumers, the last stable offset, covered in [Kafka Delivery Guarantees](04-delivery-guarantees.md).

### Which replicas are in sync

A follower stays in the ISR while two conditions hold:

| Condition | Checked by | Follower is removed when |
|---|---|---|
| Its broker keeps a session with the controller | the controller | no heartbeat for `broker.session.timeout.ms`, 9 s by default (heartbeats go every 2 s) |
| It keeps up with the leader | the leader | it has not reached the leader's log-end offset within `replica.lag.time.max.ms`, 30 s by default |

The controller (section 6) stores the ISR in the cluster metadata. The leader asks it to add or remove a follower, and a removal takes effect only after the controller has recorded it. Until then the leader keeps waiting for the old ISR: the controller may elect any replica in the ISR it has recorded, so the leader stops waiting for a follower only once that follower can no longer be elected. A removed follower keeps fetching and rejoins once its log-end offset reaches the high watermark, provided its broker is not shutting down and not **fenced**. The controller fences a broker that has lost its session: a fenced broker leads no partition and sits in no ISR until it registers again.

The leader waits for every ISR member, so the slowest one sets the latency of every `acks=all` write. A follower that is alive but stuck, on a stalled disk for example, holds those writes for up to 30 s, until the leader removes it. The producer's `request.timeout.ms` is also 30 s by default, and the producer docs advise keeping it above `replica.lag.time.max.ms`, so that a slow ISR removal does not make producers resend, and possibly duplicate, their records. A majority protocol such as Raft commits once two of three replicas have a record and does not wait for the slowest. Kafka waits for the slowest member so that the controller can elect any ISR member (section 4).

### Reading from a follower in the same zone

Consumers fetch from the leader unless the brokers are configured otherwise. A `notifications` consumer in `az-a` reading partition 47 then pulls every record from broker 3 in `az-b`, across zones, while broker 1 in its own zone holds the same records. **Follower fetching** (KIP-392, Kafka 2.4) lets it read from broker 1:

- each broker sets `broker.rack`, and the brokers set `replica.selector.class=org.apache.kafka.common.replica.RackAwareReplicaSelector`;
- the consumer sets `client.rack=az-a`;
- the leader answers the consumer's fetch with a **preferred read replica**, an in-sync replica in the consumer's rack, or the leader itself if it is in that rack, and the consumer sends its next fetches there.

Broker 1 serves records only below the high watermark it knows, so records reach these consumers slightly later than they reach consumers of the leader: by the time the leader takes to pass broker 1 the new high watermark. The leader offers only ISR members, so a consumer is never sent to a follower that has fallen behind. Producers still write to the leader in whatever zone it is in, and the leader's followers copy every record into the other two zones. [Messaging in Production](../08-async/04-messaging-in-production.md) computes what that cross-zone traffic costs.

## 3. Choosing what a write waits for

### acks and min.insync.replicas

The producer's `acks` setting decides when the leader answers:

| `acks` | Leader answers after | Record lost if the leader dies right after answering |
|---|---|---|
| `0` | nothing; the producer does not wait for an answer | yes, and the producer never learns of a failure |
| `1` | the leader has appended the record to its own log | yes, unless a follower fetched it first |
| `all` (default since 3.0) | every replica in the current ISR has it, so the high watermark has passed it | no, while one ISR replica survives |

`acks=all` waits for the replicas in the ISR at that moment. If brokers 5 and 1 drop out of the ISR, the ISR is `[3]`, and `acks=all` waits for broker 3 alone, which is the same as `acks=1`. `min.insync.replicas` prevents that: the leader accepts an `acks=all` write only while the ISR has at least that many members. The default is 1. `order-events` sets 2, so every record it acknowledges is on at least two brokers in two zones.

### The ISR shrinking below min.insync.replicas

On another evening two of partition 47's followers fail one after the other:

![The ISR of partition 47 shrinks from 3, 5, 1 to 3, 5 to 3; with min.insync.replicas 2, acks=all writes are accepted in the first two states and rejected with NOT_ENOUGH_REPLICAS in the third, and the high watermark stops at 4,274,800](assets/replication-and-failover/03-isr-shrink.svg)

1. A network fault in `az-a` stops broker 1's fetches at 4,261,200. For 30 s the leader still waits for broker 1, so `acks=all` writes to partition 47 stall. Then the leader removes it. With the ISR at `[3, 5]`, writes resume, each acknowledged once brokers 3 and 5 have it, and over the next 9 minutes or so (13,600 records at 25 per second) the high watermark advances to 4,274,800.
2. Broker 5's disk stalls. Broker 3 keeps appending the writes that arrive, 750 records over the next 30 s up to offset 4,275,549, and acknowledges none of them, because broker 5 never fetches them. Then the leader removes broker 5.
3. The ISR is `[3]`, below 2. The leader rejects each new `acks=all` write with `NOT_ENOUGH_REPLICAS` before appending it. Since Kafka 3.7 the leader also stops advancing the high watermark while the ISR is below `min.insync.replicas`, so the 750 records from step 2 stay above it. Their producers time out, retry, and are rejected like the rest. A write already appended when the ISR shrinks can instead fail with `NOT_ENOUGH_REPLICAS_AFTER_APPEND`. The figure marks broker 5 as ELR, an eligible leader replica, which section 5 explains.

Both errors are retriable. The producer keeps retrying until `delivery.timeout.ms` (2 minutes by default) and then fails the send. `checkout` writes each `OrderPlaced` to its outbox table first, so an event that cannot be published stays there and goes out once the ISR recovers. Only partition 47 refuses writes; the other 47 partitions take them as usual, and consumers still read everything below 4,274,800.

With replication factor 3 and `min.insync.replicas=2`, a partition keeps taking writes with one follower out of the ISR and refuses them when a second leaves, so it never acknowledges a record held by one broker. Setting `min.insync.replicas=3` would refuse writes whenever any one follower is out.

### Why courier-locations uses acks=1

`courier-locations` carries 50,000 pings per second at peak, and each courier's next ping replaces the last one 4 s later. Its producers use `acks=1`. The leader answers once the ping is in its own log, a slow follower never delays a ping, and `min.insync.replicas` does not apply, so writes continue even when the ISR is down to the leader. A ping that the leader acknowledged and then lost before any follower fetched it is gone, and the courier's next ping takes its place.

`acks=1` has a second effect. The idempotent producer, on by default since 3.0 (KIP-679), requires `acks=all`. With `acks=1` and `enable.idempotence` left unset, the producer turns idempotence off without an error; setting `enable.idempotence=true` together with `acks=1` fails with a `ConfigException`. Without idempotence the broker cannot recognize a resent batch, and with up to 5 requests in flight per connection, a batch that fails and is retried can land after a later batch that succeeded. Pings for `c-1207` can then arrive out of order or twice. Consumers defend with the per-device `ping_seq`: they drop any ping whose `ping_seq` is not higher than the last one applied for that courier. [Kafka Delivery Guarantees](04-delivery-guarantees.md) shows how sequence numbers prevent both problems when idempotence is on.

### Whether an acknowledged write can disappear

With `acks=all`, `min.insync.replicas=2`, and unclean election off, an acknowledged `order-events` record is on at least two brokers in two zones, and only an ISR member can become leader. The record can still be lost in three ways:

- Every broker holding it loses it. Kafka acknowledges a record once it is in the brokers' page cache, without forcing it to disk, because an fsync on every write costs two to three orders of magnitude in throughput, according to the design docs. Two brokers that lose power together, before their page cache reaches disk, lose the record. With one replica per zone, that takes a power loss in two zones at once.
- An unclean election (section 5) makes a replica that lacks it the leader.
- The ISR is down to the leader alone, and the leader loses power and restarts without its unflushed records (section 5).

With `acks=1`, any leader failure can lose records the producer was told were written.

## 4. Broker 3 loses power

At about 19:22 that Friday, broker 3's host loses power with partition 47 in the state shown in section 2. Broker 3 leads 8 of the 48 `order-events` partitions; this section follows partition 47.

### Detecting the failure and electing broker 5

Broker 3 stops sending heartbeats. The active controller fences it after `broker.session.timeout.ms`, 9 s by default. Until then broker 3 is still partition 47's leader in the metadata, and the partition accepts no writes.

When it fences broker 3, the controller removes broker 3 from every ISR it belonged to and gives each partition broker 3 led a new leader: the first broker in the replica list that is in the ISR and not fenced. For partition 47 that is broker 5, and the ISR becomes `[5, 1]`.

### Leader epochs

Each leader change starts a new **leader epoch**, a number that increases by one each time the partition gets a new leader. Broker 5 leads in epoch 8. A leader stamps its epoch on every record batch it appends, and each replica keeps a small file, `leader-epoch-checkpoint`, that maps each epoch to the first offset written in it. Broker 3 led epoch 7 from offset 3,701,417, and epoch 8 starts at broker 5's log-end offset, 3,841,610. Fetch requests carry the epoch the sender believes is current, and a leader rejects an older one with `FENCED_LEADER_EPOCH`, so a follower or consumer that missed the change finds out at its next request. [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md) shows the same number used as a fencing token in other systems.

### Truncating to the new leader's log

![Before: broker 3 leads partition 47 in epoch 7 with high watermark 3,841,608. After: broker 5 leads in epoch 8 starting at 3,841,610, and broker 3 returns and deletes offsets 3,841,610 and 3,841,611, which no producer was told were written](assets/replication-and-failover/04-failover-truncation.svg)

`o-58231`'s `OrderPlaced` at 3,841,600 is below the old high watermark, so all three replicas hold it and nothing in this failover touches it. The records at risk are the ones above the high watermark. Broker 5 holds 3,841,608 and 3,841,609, which were neither committed nor acknowledged. As leader it keeps them, and they become committed once broker 1 has fetched them. Broker 1's log ends at 3,841,608, inside broker 5's epoch 7 range, so broker 1 keeps all of its log and fetches from 3,841,608.

When broker 3 restarts, its log ends with 3,841,610 and 3,841,611 in epoch 7, records the new leader never received. Broker 3 asks broker 5 where epoch 7 ends, and broker 5 answers 3,841,610, the first offset of epoch 8. Broker 3 deletes everything from 3,841,610 on and fetches broker 5's records from there, so its log matches the leader's again. Broker 3 lost power, so the tail of its log that was still in the page cache may also be gone; the same fetch copies it back. It rejoins the ISR once its log-end offset reaches the high watermark. Since Kafka 2.8 the follower sends its last epoch inside each fetch request and the leader returns the divergence point in the fetch response, instead of the separate `OffsetsForLeaderEpoch` request; the truncation point is the same.

Before Kafka 0.11, a returning replica truncated to its own high watermark instead. A follower's high watermark trails the leader's, so a replica could delete committed records and then be elected leader, which lost them on every replica. KIP-101 replaced that rule with the epoch lookup. [Replication](../05-scaling-data/01-replication.md) shows the general case: two histories with the same offsets, told apart by a history number.

<details><summary>Predict: partition 47's producers used acks=1 instead. Which acknowledged records does this failover lose?</summary>With acks=1 broker 3 acknowledged 3,841,608 to 3,841,611 as soon as it appended them. 3,841,608 and 3,841,609 survive on broker 5. 3,841,610 and 3,841,611 are deleted when broker 3 truncates, and their producers, told the writes succeeded, never resend them.</details>

### What producers and consumers see

Requests already sent to broker 3 get no reply, because a host without power sends no TCP reset. A producer waits up to `request.timeout.ms` (30 s) for each, then refreshes its metadata, finds broker 5, and resends. The controller elects broker 5 after 9 s, but a producer with requests in flight to broker 3 may take up to 30 s to start using it. With idempotence on, the resent batches for 3,841,608 and 3,841,609 carry the same producer ID and sequence numbers as the copies broker 5 already holds, so broker 5 acknowledges them without appending them again. The batches that held 3,841,610 and 3,841,611 are new to broker 5 and get new offsets after whatever other producers sent in the meantime. Whatever broker 5 appends first in epoch 8 takes offsets 3,841,610 and 3,841,611, so on every replica those offsets can now name different records than they did on broker 3. Four services write events for `o-58231`, so their relative order in the partition can change; [Messaging and Streams](../08-async/01-messaging-and-streams.md) covers the per-field merge and `event_id` dedup that consumers use against this.

Consumers never read 3,841,608 or later from broker 3, because those offsets were above the high watermark. A consumer reconnecting to broker 5 checks its position against the epoch of the last record it read (KIP-320). It asks where epoch 7 ends, gets 3,841,610, sees that its position is not past that offset, and continues.

Once broker 3 is back in the ISR, the controller's leader balance check, run every 300 s by default, moves leadership back to broker 3 as the preferred leader, in epoch 9. No records are copied for that move.

A planned restart avoids most of this. Controlled shutdown, on by default, has the broker ask the controller to move leadership of its partitions to other ISR members before it stops, which keeps each partition unavailable for a few milliseconds, and the broker flushes its logs so it restarts without log recovery.

## 5. When every in-sync replica is lost

### No replica left in the ISR

Return to the third state of section 3's figure: ISR `[3]`, high watermark 4,274,800, broker 5 out of the ISR with its log ending at 4,274,800, and broker 1 out at 4,261,200. Now broker 3 loses power.

```text
partition 47    min.insync.replicas=2    high watermark 4,274,800

replica    log ends at    holds every acknowledged record?
broker 3   4,275,550      yes, unless records still in its page cache were lost with the power
broker 5   4,274,800      yes: removed when the ISR fell below 2, after which the HW stopped
broker 1   4,261,200      no: missing the 13,600 acknowledged records 4,261,200 to 4,274,799
```

Kafka without eligible leader replicas elects only ISR members, and the only one is broker 3. Partition 47 has no leader, accepts no writes, and serves no reads until broker 3 returns. If broker 3's disk is lost, it never returns.

Waiting for broker 3 can also lose data. Broker 3 lost power, so records that were in its page cache and not yet on disk are gone from its log, including records acknowledged while the ISR was `[3, 5]`. When broker 3 restarts, the controller elects it as the last ISR member, and broker 5 truncates its own copy to match broker 3's shorter log, deleting the last copies of those records. KIP-966 names this the "last replica standing" problem.

### Unclean leader election

`unclean.leader.election.enable=true` lets the controller elect a replica outside the ISR when no ISR member is available. The default has been `false` since Kafka 0.11. The controller takes the first live replica in the replica list without comparing logs. For partition 47 that is broker 5 if it is up, which happens to hold every acknowledged record. Suppose broker 5 is down too. The controller elects broker 1, which starts a new epoch at 4,261,200. The 13,600 acknowledged records are gone, and new writes reuse their offsets. When brokers 3 and 5 return they truncate to broker 1's log. A consumer that had read past 4,261,200 detects the truncation from the leader epoch (KIP-320): with an `auto.offset.reset` policy it resets to the divergence point, and without one `poll()` throws `LogTruncationException`. Either way, offsets it already processed now name different records.

In KRaft, enabling the setting dynamically takes effect at the next periodic unclean election check, 5 minutes by default; `kafka-leader-election.sh --election-type unclean` runs one at once. Keep it off for `order-events`. `courier-locations` can turn it on for its own topic: a leaderless partition stops tracking every courier in it, while a lost stretch of pings is replaced within 4 s.

### Eligible leader replicas

The 3.7 rule from section 3 makes a safe choice possible. Once the ISR is below `min.insync.replicas`, the high watermark stops, so a replica removed at the moment the ISR fell below the minimum holds every record below the high watermark, and the high watermark cannot move past it. The controller keeps such replicas as the partition's **eligible leader replicas** (ELR), KIP-966. Broker 5 joined the ELR when its removal took the ISR from 2 members to 1. Broker 1 was removed while the ISR still had 2 members and the high watermark kept moving past its log end, so it is not eligible.

| Election policy | Partition 47 after broker 3 loses power |
|---|---|
| ISR only, unclean off | no leader until broker 3 returns, possibly without its unflushed acknowledged records |
| Unclean on | broker 5 if it is up, broker 1 if not, losing 13,600 acknowledged records |
| ELR on | broker 5 at once if it is up, or as soon as it returns; broker 1 is never eligible |

With ELR on, the controller elects an ISR member if there is one, then an unfenced ELR member, then the last known leader once it is unfenced. A broker that registers after an unclean shutdown, which a power loss is, is removed from the ELR, so the controller never elects a returning broker 3 that may have lost records. KIP-966 describes this as tolerating `min.insync.replicas` minus 1 unclean shutdowns.

ELR shipped as a preview in 4.0 and is on by default for clusters created on 4.1 or later. A cluster upgraded from earlier versions turns it on with the feature `eligible.leader.replicas.version=1`, which `kafka-features.sh describe` shows. With ELR on, `min.insync.replicas` is set at cluster level instead of per broker, topic overrides such as `order-events`' 2 still apply, and changing a topic's value clears its ELR state. The part of KIP-966 that would replace unclean election with a log comparison is not in 4.4.

## 6. The controller and KRaft

The controller decides which replica leads each partition and who is in its ISR. In KRaft mode it runs as a quorum. The platform runs three controller nodes, 101 to 103, one per zone and separate from the six brokers. They replicate a single-partition log, `__cluster_metadata`, with Raft (KIP-595):

![Three KRaft controllers, one per zone, replicate the __cluster_metadata log with Raft; the active controller writes one batch that moves partition 47 to broker 5 in epoch 8 and fences broker 3, and the live brokers fetch and apply it](assets/replication-and-failover/05-controller-quorum.svg)

One controller is the **active controller**, the Raft leader. It handles broker registrations and heartbeats, ISR change requests, topic creation, and reassignments, and records each decision in the metadata log. A record counts once a majority of the three controllers has it. The other two are hot standbys: they replicate the log and keep the same metadata in memory. Brokers fetch the log from the active controller and apply each record in order, so broker 5 learns that it leads partition 47 in epoch 8 by reading record 88,412. A broker keeps its copy of the metadata on disk and on restart fetches only the records it is missing.

Broker 3's failure reached the log as one batch: a record for each partition that had broker 3 in its ISR, starting with partition 47 at 88,412, followed by the record that fences broker 3.

### Controller failover

If the active controller fails, a standby that gets no fetch response from it for `controller.quorum.fetch.timeout.ms` (2 s) starts an election, and wins with 2 of the 3 votes. It already holds the metadata in memory, so it serves as soon as it is elected. Three controllers survive one failure, including the loss of a zone; five survive two.

While no controller is active, existing leaders keep serving produce and fetch requests with the metadata they have. Nothing that needs a metadata change can happen: no leader elections, no new topics, and no ISR changes. An ISR removal takes effect only once the controller records it (section 2), so a follower that fails during that time stalls `acks=all` writes on its partitions until a controller is back, and a broker that fails leaves the partitions it led without a leader.

The cluster runs two replication protocols. Raft replicates the metadata, with a majority for each record. The partitions replicate by ISR, and the controller's Raft log decides who is in each ISR and who leads. [Replication](../05-scaling-data/01-replication.md) covers consensus replication, and [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md) covers Raft itself.

### ZooKeeper's removal

Before KRaft, the metadata lived in ZooKeeper, and one broker acted as controller. A newly elected controller loaded the full cluster state from ZooKeeper before it could act, and it pushed changes to brokers in requests that a broker could miss (KIP-500). KRaft became production-ready in 3.3 (KIP-833), and Kafka 4.0 removed ZooKeeper mode. A ZooKeeper cluster has to migrate to KRaft on a 3.x release before it can upgrade to 4.x.

## 7. Adding a seventh broker

The platform adds broker 7 in `az-a`. A new broker receives replicas of new topics only; existing replicas move to it only through a **reassignment**, a plan that gives some partitions a new replica list.

### Which replicas move

Each partition keeps one replica per zone, so `az-a` always holds 48 `order-events` replicas, one per partition. Spread evenly over brokers 1, 2, and 7, that is 16 each:

```text
order-events replicas per broker   (replication factor 3, one per zone, 48 per zone)

          az-a                     az-b             az-c
before    1: 24   2: 24            3: 24   4: 24    5: 24   6: 24
after     1: 16   2: 16   7: 16    3: 24   4: 24    5: 24   6: 24
moved     8 from broker 1 and 8 from broker 2, to broker 7
```

Brokers 3 to 6 keep their load. The operations docs advise the same number of brokers in each rack: to relieve every broker, add brokers three at a time, one per zone. Leadership is a separate choice. Listing broker 7 first in some replica lists makes it the preferred leader for about 7 partitions (48 ÷ 7), and moving leadership copies no data.

`kafka-reassign-partitions.sh --generate` proposes a fresh layout for the topics it is given, which can move far more than these 16 replicas. A plan written for this move lists only the 16 partitions and their new replica lists.

### How one replica moves

For each of the 16 partitions, the controller adds broker 7 to the replica set, so the partition briefly has four replicas. Broker 7 fetches from the leader starting at the oldest offset the leader still keeps, like any follower, and joins the ISR once it reaches the high watermark. The controller then removes the old replica on broker 1 or 2, which deletes its copy; if the old replica was the leader, another replica takes over first. Producers and consumers keep using the leader throughout, and `acks=all` does not wait for broker 7 until it is in the ISR. With ELR on, a reassignment completes only while the ISR has at least `min.insync.replicas` members.

### Time at a 50 MB/s throttle

`kafka-reassign-partitions.sh --execute --throttle 50000000` caps replication for the moving replicas at 50 MB/s per broker, on the sending side (each partition's leader) and the receiving side (broker 7). All 16 copies land on broker 7, so its limit decides the time:

```text
data to copy           16 replicas × 2.3 GB                          = 36.8 GB
copy time              36,800 MB ÷ 50 MB/s                           = 736 s, about 12 minutes
new writes meanwhile   16/48 of 1,200 records/s × 1 KB, at peak     ≈ 0.4 MB/s
```

Retention deletes whole segments, so a replica actually holds 2.3 to 3.4 GB ([Kafka Topics, Partitions, and the Log](01-topics-partitions-and-the-log.md)); at 3.4 GB the move copies 54.4 GB and takes about 18 minutes. The new writes are small next to 50 MB/s, so each new replica catches up. A throttle below a partition's write rate never lets its new replica reach the high watermark, and the move never finishes. The same layout moves `courier-locations` replicas too: its 12 partitions put 12 replicas in each zone, so broker 7 takes 4, at up to 18 GB each, which adds 72 GB and about 24 minutes. Each copy comes from the partition's leader, often in another zone. Run `--verify` once the move is done: it removes the throttle, which otherwise keeps limiting any of those replicas that later falls behind.

## 8. Incidents

### Producers on order-events fail with NotEnoughReplicasException

Some `checkout` sends fail after two minutes of retries, all to the same few partitions. Every broker reports healthy.

<details><summary>Cause and fix</summary>Those partitions have fewer than 2 replicas in the ISR, so the leader rejects acks=all writes (section 3). kafka-topics.sh --describe --under-min-isr-partitions lists them. Find why the followers left: a stalled disk, a broker that keeps losing its controller session, or a reassignment throttle left in place that holds back a follower catching up after a restart (section 7). The outbox holds the unpublished events until the ISR recovers.</details>

### Produce latency on a third of the partitions rises to seconds

`acks=all` latency jumps from milliseconds to several seconds on 16 of the 48 partitions, then recovers 30 s later.

<details><summary>Cause and fix</summary>One broker follows all 16 (each broker holds 24 replicas and leads 8) and was slow but alive. The leaders waited for it until replica.lag.time.max.ms removed it from the ISR (section 2). Look for the broker common to those partitions and check its disk and network. Lowering replica.lag.time.max.ms shortens the stall and makes the ISR change more often.</details>

### Writes stall for 30 s after a broker's host dies

The controller logs new leaders 9 s after the power loss, but producers keep failing to write to those partitions for 30 s.

<details><summary>Cause and fix</summary>Requests sent to the dead broker get no reply and no TCP reset, so each producer waits request.timeout.ms (30 s) before it refreshes metadata and finds the new leader (section 4). Expect a hard failure to stall writes for up to request.timeout.ms, and size upstream timeouts and outbox alerts for it.</details>

### Courier pings arrive out of order after a failover

Right after a `courier-locations` leader moved, the `analytics` heatmap shows couriers jumping back to earlier positions, and some pings appear twice.

<details><summary>Cause and fix</summary>acks=1 turned idempotence off, so retried batches landed after later ones and some landed twice (section 3). Consumers must drop pings whose ping_seq is not higher than the last applied for that courier.</details>

### Partition 47 has no leader after a broker died

kafka-topics.sh --describe shows partition 47 with no leader and ISR `[3]`, and broker 3 is down.

<details><summary>Cause and fix</summary>Broker 3 was the last ISR member when it died, and the cluster has ELR off, or its ELR member is fenced too (section 5). Bring broker 3 back if its disk survived. If availability matters more than the acknowledged records it may have lost, run an unclean election and plan to reconcile from the producers' side. Enable ELR on clusters upgraded from 3.x.</details>

## 9. Interview use

- Describe Kafka replication per partition: one leader, followers that pull with fetch requests, the ISR as the set the leader waits for, and the high watermark as the point below which records are committed and readable.
- Answer "what does acks=all mean" with "every member of the current ISR", then add `min.insync.replicas=2` with replication factor 3 so that an acknowledged record is on two brokers in two zones.
- Give the cost of the ISR model: the slowest in-sync follower sets write latency until `replica.lag.time.max.ms` removes it, while a majority protocol would not wait for it.
- Walk through a failover with offsets: detection by missed heartbeats, election of the first in-sync replica, a new leader epoch, the old leader deleting its unacknowledged tail, producers resending and the idempotent producer deduplicating.
- Name the cases that lose acknowledged writes: `acks=1`, unclean election, a power loss across two zones before the page cache reaches disk, and the last replica standing, and how ELR (on by default for new clusters since 4.1) addresses the last two.
- Compute a reassignment from replica sizes and the throttle, and explain why one new broker relieves only its own zone.

## 10. Recall drill

Write each answer, then open it.

<details><summary>1. What is the high watermark, and who can read past it?</summary>The lowest log-end offset among the in-sync replicas, as the leader knows them. No consumer reads at or past it, whatever acks the producer used.</details>

<details><summary>2. When does a follower leave the ISR?</summary>When its broker misses heartbeats for broker.session.timeout.ms (9 s), or when it has not reached the leader's log-end offset within replica.lag.time.max.ms (30 s).</details>

<details><summary>3. ISR [3] and min.insync.replicas=1. What does acks=all wait for?</summary>Broker 3 alone, the same as acks=1.</details>

<details><summary>4. ISR [3] and min.insync.replicas=2. What happens to a new acks=all write?</summary>The leader rejects it with NOT_ENOUGH_REPLICAS before appending it, and since 3.7 the high watermark stops advancing.</details>

<details><summary>5. What does acks=1 do to the idempotent producer?</summary>It turns it off if enable.idempotence is unset, and fails with a ConfigException if enable.idempotence=true is set explicitly.</details>

<details><summary>6. Broker 5 starts epoch 8 at 3,841,610. Broker 3 returns with records up to 3,841,611 in epoch 7. What does it delete?</summary>3,841,610 and 3,841,611: everything from the offset where epoch 7 ends on the new leader.</details>

<details><summary>7. Which replica does the controller elect when the leader fails?</summary>The first broker in the replica list that is in the ISR and not fenced.</details>

<details><summary>8. Which replicas join the ELR?</summary>Replicas removed from the ISR while the removal takes it below min.insync.replicas. The high watermark stops at that point, so they hold every record below it.</details>

<details><summary>9. Three controllers, one per zone. One zone fails. Can the cluster still elect partition leaders?</summary>Yes. Two of three controllers are a majority, so the quorum elects an active controller and keeps writing metadata.</details>

<details><summary>10. Broker 7 joins az-a. How many order-events replicas move, and how long at a 50 MB/s throttle?</summary>16 replicas, 8 each from brokers 1 and 2: 36.8 GB, about 736 s.</details>

## 11. Settings

| Setting | Set on | Default | Changes the design when |
|---|---|---|---|
| `acks` | producer | `all` | `1` lets a leader failure lose acknowledged records and turns idempotence off |
| `min.insync.replicas` | topic or cluster | 1 | 2 with replication factor 3 keeps every acknowledged record on two brokers |
| `unclean.leader.election.enable` | topic or cluster | `false` | `true` restores availability after the ISR is lost, at the cost of acknowledged records |
| `replica.selector.class` with `client.rack` | broker, consumer | leader only | `RackAwareReplicaSelector` and a rack on each consumer let consumers read from a follower in their zone |

## 12. Related notes

- [Kafka Topics, Partitions, and the Log](01-topics-partitions-and-the-log.md): partitions, offsets, and segments, which this note replicates.
- [Kafka Consumer Groups and Offsets](03-consumer-groups-and-offsets.md): how consumers track their position across a failover.
- [Kafka Delivery Guarantees](04-delivery-guarantees.md): the idempotent producer that deduplicates resent batches, and transactions.
- [Messaging and Streams](../08-async/01-messaging-and-streams.md): how log brokers compare with queues, and the ordering defences.
- [Messaging in Production](../08-async/04-messaging-in-production.md): cross-zone traffic cost, sizing, and multi-region replication.
- [Replication](../05-scaling-data/01-replication.md): synchronous, asynchronous, and consensus replication in general.
- [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md): Raft, and epochs as fencing tokens.
- [Redis Replication and Failover](../13-redis/07-replication-and-failover.md): the same questions for an asynchronously replicated store.

Sources: Kafka 4.4 docs on [design and replication](https://kafka.apache.org/44/design/design/), [basic operations](https://kafka.apache.org/44/operations/basic-kafka-operations/) (rack awareness, reassignment, throttling, controlled shutdown), [eligible leader replicas](https://kafka.apache.org/44/operations/eligible-leader-replicas/), [KRaft](https://kafka.apache.org/44/operations/kraft/), [upgrade notes](https://kafka.apache.org/44/getting-started/upgrade/), and the [broker](https://kafka.apache.org/44/configuration/broker-configs/), [producer](https://kafka.apache.org/44/configuration/producer-configs/), and [consumer](https://kafka.apache.org/44/configuration/consumer-configs/) configs; [KIP-101](https://cwiki.apache.org/confluence/display/KAFKA/KIP-101+-+Alter+Replication+Protocol+to+use+Leader+Epoch+rather+than+High+Watermark+for+Truncation), [KIP-320](https://cwiki.apache.org/confluence/display/KAFKA/KIP-320%3A+Allow+fetchers+to+detect+and+handle+log+truncation), [KIP-392](https://cwiki.apache.org/confluence/display/KAFKA/KIP-392%3A+Allow+consumers+to+fetch+from+closest+replica), [KIP-497](https://cwiki.apache.org/confluence/display/KAFKA/KIP-497%3A+Add+inter-broker+API+to+alter+ISR), [KIP-500](https://cwiki.apache.org/confluence/display/KAFKA/KIP-500%3A+Replace+ZooKeeper+with+a+Self-Managed+Metadata+Quorum), [KIP-595](https://cwiki.apache.org/confluence/display/KAFKA/KIP-595%3A+A+Raft+Protocol+for+the+Metadata+Quorum), [KIP-833](https://cwiki.apache.org/confluence/display/KAFKA/KIP-833%3A+Mark+KRaft+as+Production+Ready), [KIP-679](https://cwiki.apache.org/confluence/display/KAFKA/KIP-679%3A+Producer+will+enable+the+strongest+delivery+guarantee+by+default), and [KIP-966](https://cwiki.apache.org/confluence/display/KAFKA/KIP-966%3A+Eligible+Leader+Replicas); the [Kafka 4.0 release announcement](https://kafka.apache.org/blog/2025/03/18/apache-kafka-4.0.0-release-announcement/); [KAFKA-10554](https://issues.apache.org/jira/browse/KAFKA-10554) for truncation in the fetch response; Kafka 4.1 source for [leader election](https://github.com/apache/kafka/blob/4.1.0/metadata/src/main/java/org/apache/kafka/controller/PartitionChangeBuilder.java) and [preferred read replicas](https://github.com/apache/kafka/blob/4.1.0/core/src/main/scala/kafka/server/ReplicaManager.scala).
