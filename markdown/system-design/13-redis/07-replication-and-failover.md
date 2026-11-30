# Redis Replication and Failover

## 1. A second copy on another machine

[Note 5](05-persistence-rdb-and-aof.md) protects the quiz game's state instance against a restart: the process comes back and loads its files. It does not help when the host dies. The disk may be gone with it, and even if it survives, replacing the host and loading the files takes many minutes, during which no player can log in.

**Replication** keeps a second copy of the data on another machine, ready to take over. One server, the **primary**, accepts all writes. One or more **replicas** connect to it and apply the same writes in the same order. A replica is read-only by default.

| Command | Does | Reply |
|---|---|---|
| `REPLICAOF host port` | makes this server a replica: it discards its data and copies the primary's | `OK` |
| `REPLICAOF NO ONE` | stops replicating; this server becomes a primary | `OK` |
| `ROLE` | reports this server's role and replication offset | `master` or `slave`, with the offset |

## 2. Copying writes to a replica

### 2.1 The replication stream

The primary runs each write command, replies to the client, and then appends the command to a **replication stream** that it sends to every replica. Each replica applies the commands in order. Expired keys reach replicas as `DEL`s from this stream ([note 4](04-expiry-and-eviction.md#24-expiry-on-replicas)), so every copy changes in the same order. Two values identify a position in the stream:

| Value | Identifies | Changes when |
|---|---|---|
| **Replication ID** | one history of the dataset, as a random 40-character ID | a server becomes a primary and starts a new history |
| **Offset** | the number of bytes of stream produced so far in that history | every write the primary sends |

The pair names one exact version of the data. Each replica reports its offset to the primary once a second, which is how the primary knows how far behind each replica is.

### 2.2 Reconnecting: partial or full resync

A replica that loses its connection for a few seconds has missed part of the stream. The primary keeps the most recent part in the **backlog**, a ring buffer of `repl-backlog-size` bytes. On reconnect, the replica sends its replication ID and next offset, and the primary decides how to catch it up:

![A reconnecting replica gets a partial or a full resync](assets/replication-and-failover/01-psync.svg)

The primary replies `+CONTINUE` only if the replica's replication ID matches its own history and the offset is still in the backlog; otherwise it replies `+FULLRESYNC` and sends a snapshot, then the writes that arrived during the transfer. A **full resync** costs a fork on the primary ([note 5](05-persistence-rdb-and-aof.md#22-the-cost-of-a-fork)), a transfer of the whole dataset (straight over the socket by default since 7.0), and a load on the replica, during which the replica serves no reads. The backlog decides how long a disconnect can last and still resync partially. The game's state instance sends about 40,000 writes a second at about 50 bytes each, so about 2 MB/s:

| Backlog | Covers a disconnect of |
|---|---|
| 1 MB (default) | about 0.5 s |
| 120 MB | about 60 s |

<details><summary>Predict: a replica reconnects after 3 seconds with the default backlog. Partial or full resync?</summary>Full. 3 seconds is about 6 MB of stream, and the backlog holds only the last 1 MB, so the replica's offset is no longer in it.</details>

A full resync can also fail to finish. While the snapshot transfers and loads, the primary buffers the new writes for that replica, and it drops the replica when that buffer breaks `client-output-buffer-limit replica 256mb 64mb 60`:

![During a full resync the primary buffers 2 MB/s of new writes for the replica; the buffer passes the 64 MB soft limit at 32 s and the replica is dropped at 92 s, before a 100 s transfer and load finishes, so it starts over](assets/replication-and-failover/02-resync-loop.svg)

A transfer plus load that takes longer than about 90 seconds never finishes: the replica is dropped, starts another full resync, and the primary forks again. Raise the limit for large datasets. Redis 8.0 sends the snapshot and the new writes on separate connections by default, so the replica holds the buffer instead of the primary; Valkey 8.0 offers the same with `dual-channel-replication-enabled yes`.

## 3. What asynchronous replication loses

The primary replies to the client before any replica has the write. That makes writes fast, because no write waits for the network, and it opens a gap:

![A write acknowledged by the primary and lost when a replica is promoted](assets/replication-and-failover/03-lost-write.svg)

The worker was told player 42's 900 points were saved, but the promoted replica never received them. Persistence on the old primary does not change this, because the new primary is the one serving traffic. The gap is the **replication lag**: usually well under a millisecond on a quiet local network, and seconds when the replica is slow or the link is congested. `INFO replication` on the primary shows each replica's offset next to the primary's own.

### 3.1 Waiting for replicas

| Command | Does | Reply |
|---|---|---|
| `WAIT numreplicas timeout-ms` | blocks until that many replicas have this connection's writes, or the timeout passes | how many replicas have them |
| `WAITAOF numlocal numreplicas timeout-ms` | the same, for writes fsynced to the AOF locally and on replicas (Redis 7.2+) | how many fsynced them |

After the scoring script, the worker runs `WAIT 1 100`. If it returns 1, a replica has the points, and a failover promotes the replica with the largest offset, so the points survive any single failure. Each `WAIT` adds a round trip to the replicas, about a millisecond inside one region, so the game uses it once per scored match and not on every rate-limit `INCR`.

<details><summary>Predict: WAIT 1 100 returns 0. Is the write lost?</summary>Not necessarily. It is on the primary and may reach a replica a moment later. It is lost only if the primary fails before any replica receives it. WAIT reports the state; it does not undo the write.</details>

> [!CAUTION]
> `WAIT` does not undo anything on timeout, and it does not stop Redis from promoting a replica that lacks the write. It narrows the loss window for the writes that matter; an acknowledged write can still be lost.

### 3.2 Reading from replicas

Replicas can serve reads, which spreads load, but a replica's data trails the primary by the replication lag. A player who buys a shield and then refreshes the shop can read the balance from a replica that has not applied the purchase yet. Reads that must see the caller's own writes go to the primary. Reads that tolerate a second of staleness, such as other players' leaderboard pages, can go to replicas.

## 4. Automatic failover with Sentinel

A replica does not promote itself. Without automation, someone has to notice the dead primary, run `REPLICAOF NO ONE` on a replica, and point every client at it. **Sentinel** automates that. It is a separate process (port 26379) that watches the primary and replicas. Run at least three Sentinels in different zones:

![Sentinel detects a dead primary, elects a leader, and promotes a replica](assets/replication-and-failover/04-sentinel-failover.svg)

A Sentinel marks the primary **subjectively down** after `down-after-milliseconds` (30 s by default) without a valid reply, and **objectively down** once `quorum` Sentinels agree. The failover itself needs a leader elected by a majority of all Sentinels, whatever the quorum says, so a minority cut off by a partition can never fail over. To choose the replica, the leader skips replicas that were disconnected too long, then prefers the lowest `replica-priority` (0 means never promote), then the largest offset, so the replica with the most data wins.

<details><summary>Predict: five Sentinels run with quorum 2. Two of them, cut off from the other three, see the primary as down. Can they fail it over?</summary>No. Two Sentinels can mark the primary objectively down, but a failover needs a leader elected by a majority of all five, which is three votes.</details>

Writes fail from the moment the primary dies until clients reconnect to the new one:

| `down-after-milliseconds` | Writes fail for about | Trade-off |
|---|---|---|
| 30,000 (default) | 35 s | few false failovers |
| 5,000 | 10 s | more false failovers when the network is slow |

The extra seconds are the election, the promotion, and the client reconnect. A planned failover does not need this path: `SENTINEL FAILOVER` (or `FAILOVER`, Redis 6.2+) pauses writes on the primary, waits until the replica's offset matches, and then swaps roles, so no acknowledged write is lost.

## 5. Two primaries at once

A partition can isolate the old primary together with some app servers. The Sentinels on the majority side see the primary as down and promote a replica, and the old primary keeps accepting writes from the app servers on its side:

![A partition leaves two primaries accepting writes until the network heals](assets/replication-and-failover/05-two-primaries.svg)

When the network heals, Sentinel turns the old primary into a replica of the new one. Becoming a replica means discarding its data and copying the new primary's, so every write it accepted alone disappears: session updates and scores from the isolated app servers. Two settings bound how long the isolated primary keeps accepting writes:

| Setting | Effect |
|---|---|
| `min-replicas-to-write 1` | the primary rejects writes with `NOREPLICAS` unless at least 1 replica is connected and current |
| `min-replicas-max-lag 10` | a replica counts as current if it reported its offset within the last 10 seconds |

An isolated primary therefore stops accepting writes about 10 seconds after it loses its replicas, and loses at most those 10 seconds of writes instead of the whole partition. The cost: if every replica fails at once, the primary also stops taking writes.

> [!IMPORTANT]
> Redis replication is asynchronous and failover does not use consensus on writes. An acknowledged write can be lost in the replication gap or on an isolated primary. Data that must survive every failover needs a durable source of truth elsewhere, or a service built for it, such as Amazon MemoryDB, which writes each command to a multi-zone log before replying.

Locks are the clearest case. A lock acquired on the old primary during a partition, or lost in the replication gap, can be acquired again by a second client on the new primary, and both clients then hold it. [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md) shows why the protected resource has to check a fencing token.

## 6. Laying out the game's deployment

The state instance runs one primary and two replicas in three zones, with three Sentinels, one per zone, as in the section 4 figure. A zone failure leaves a majority of Sentinels and at least one replica to promote, and `min-replicas-to-write 1` bounds what an isolated primary can accept.

Persistence goes where it costs least. Running AOF and snapshots on the replicas, and none on the primary, keeps forks and fsync stalls off the server that takes writes.

> [!WARNING]
> A primary with no persistence must never restart by itself. It would come back empty, its replicas would copy the empty dataset, and every copy would be gone. Disable its automatic restart, and let Sentinel promote a replica instead.

The app also needs a plan for the 10 to 35 seconds of a failover, decided before it happens:

| Use | While the primary is unreachable | Why |
|---|---|---|
| Profile cache | Read the database, with a limit on concurrent reads | The database holds the truth; the limit stops a stampede |
| Rate limit | Fall back to a local per-server limit | A loose limit for 30 seconds is better than rejecting every answer |
| Session check | Accept a signed session token, or reject | An unchecked session lets a revoked login through |
| Scoring workers | Pause and retry; jobs wait in the stream until the new primary serves | Nothing is lost that was acknowledged before the failure |

## 7. Incidents

### Replicas repeat full resyncs and never catch up

Replica logs show a full resync starting every few minutes, and the primary forks each time. Replicas never reach online.

<details><summary>Cause and fix</summary>The replica's buffer on the primary passes the client-output-buffer-limit for replicas during the transfer and load, so the primary drops it and it starts over (section 2.2). Raise the limit, enlarge the backlog so short disconnects resync partially, or use the separate-connection replication in Valkey 8 or Redis 8.</details>

### Every replica is empty after the primary restarted

A supervisor restarted the primary after a crash. Minutes later the primary and both replicas report 0 keys.

<details><summary>Cause and fix</summary>The primary had persistence off and restarted automatically, so it came back empty and the replicas copied the empty dataset (section 6). Enable persistence on the primary, or disable its automatic restart and let Sentinel promote a replica.</details>

### Writes acknowledged during an outage are missing afterwards

After a network incident, some score updates and session changes that clients saw succeed are gone.

<details><summary>Cause and fix</summary>Either the old primary accepted writes while isolated and discarded them when it rejoined as a replica (section 5), or writes in the replication gap were lost when a replica was promoted (section 3). Set min-replicas-to-write and min-replicas-max-lag to bound the first, use WAIT for the writes that matter, and keep data that must survive in a durable store.</details>

### A failover takes over half a minute

The primary's host died. Writes failed for 35 seconds before traffic recovered.

<details><summary>Cause and fix</summary>down-after-milliseconds is at its 30-second default, and the election, promotion, and client reconnect add a few seconds (section 4). Lower it to a few seconds if the network is stable, and check that clients learn the new address from Sentinel instead of waiting for their connections to time out.</details>

### A player sees an old coin balance right after a purchase

The purchase succeeded, but the shop page shows the old balance for a moment.

<details><summary>Cause and fix</summary>The page read from a replica that had not yet applied the purchase (section 3.2). Read from the primary after a write by the same player.</details>

## 8. Interview use

- Describe replication as one asynchronous stream: the primary replies first and sends the write after, and replicas track their position as a replication ID plus offset.
- Size the backlog from the write rate and the longest disconnect, and know why a full resync can loop.
- State the loss windows plainly: the replication gap on failover, and an isolated primary's writes after a partition. Name the limits: `WAIT` narrows the first, `min-replicas-to-write` bounds the second, and neither makes Redis consensus-based.
- Walk through Sentinel: subjective and objective down, majority election, replica choice by priority and offset, client discovery. Give the failover time from `down-after-milliseconds`.
- Decide each use's behavior while Redis is unreachable, and put data that must survive every failure in a durable store.

## 9. Recall drill

Write each command or answer, then open it.

<details><summary>1. Make this server a replica of 10.0.1.5 on port 6379.</summary><code>REPLICAOF 10.0.1.5 6379</code></details>

<details><summary>2. Promote a replica by hand.</summary><code>REPLICAOF NO ONE</code></details>

<details><summary>3. How far behind is each replica?</summary><code>INFO replication</code> on the primary: each replica's offset next to <code>master_repl_offset</code>.</details>

<details><summary>4. Wait up to 100 ms for one replica to have this connection's writes.</summary><code>WAIT 1 100</code></details>

<details><summary>5. Wait until the write is fsynced locally and on one replica.</summary><code>WAITAOF 1 1 100</code></details>

<details><summary>6. Size the backlog for 60-second disconnects at 2 MB/s.</summary><code>CONFIG SET repl-backlog-size 120mb</code></details>

<details><summary>7. Make an isolated primary stop accepting writes after about 10 seconds.</summary><code>min-replicas-to-write 1</code> and <code>min-replicas-max-lag 10</code></details>

<details><summary>8. Ask a Sentinel for the current primary of mymaster.</summary><code>SENTINEL GET-MASTER-ADDR-BY-NAME mymaster</code></details>

<details><summary>9. Swap the primary for maintenance without losing a write.</summary><code>SENTINEL FAILOVER mymaster</code>, or <code>FAILOVER</code> on the primary.</details>

<details><summary>10. Why does Sentinel prefer the replica with the largest offset?</summary>That replica has applied the most of the old primary's stream, so promoting it loses the fewest acknowledged writes.</details>

## 10. Related notes

- [Redis Persistence: RDB and AOF](05-persistence-rdb-and-aof.md): restart protection, and the fork a full resync uses.
- [Redis Cluster](08-redis-cluster.md): replication and failover per shard, without Sentinel.
- [Replication](../05-scaling-data/01-replication.md): synchronous, asynchronous, and quorum replication in general.
- [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md): why a lock on an asynchronously replicated store needs a fencing token.

Sources: Redis docs on [replication](https://redis.io/docs/latest/operate/oss_and_stack/management/replication/), [Sentinel](https://redis.io/docs/latest/operate/oss_and_stack/management/sentinel/), [WAIT](https://redis.io/docs/latest/commands/wait/), and [WAITAOF](https://redis.io/docs/latest/commands/waitaof/); [`redis.conf`](https://github.com/redis/redis/blob/7.4.0/redis.conf) and [`sentinel.conf`](https://github.com/redis/redis/blob/7.4.0/sentinel.conf) for the defaults; Redis 8.0 [`config.c`](https://github.com/redis/redis/blob/8.0.0/src/config.c) for `repl-rdb-channel`; Valkey 8.0 [`valkey.conf`](https://github.com/valkey-io/valkey/blob/8.0.0/valkey.conf).
