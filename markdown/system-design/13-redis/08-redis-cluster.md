# Redis Cluster

## 1. When one primary is not enough

The quiz game grows tenfold, to 20 million daily players. Each answer still costs an `HGET` for the session and an `INCR` for the rate limit, so the state instance now has to handle about 800,000 commands per second at peak. [Note 2](02-command-execution.md#2-one-thread-for-every-connection) put one Redis process at roughly 100,000 to 200,000 small commands per second, because commands run on one thread. Memory grows too, to about 12 GB, and a primary that large pauses for over 100 ms on every fork ([note 5](05-persistence-rdb-and-aof.md#22-the-cost-of-a-fork)).

Replicas do not fix this: every write still goes through the one primary. The keys have to be split across several primaries, each owning a part of the keyspace. That raises three questions this note answers: how a key is assigned to a primary, how a client finds that primary, and what happens when a primary fails without Sentinel watching it.

## 2. Hash slots

**Redis Cluster** splits the keyspace into 16,384 **hash slots**. Every key belongs to exactly one slot, computed from its name, and every slot belongs to exactly one primary:

```text
slot = CRC16(key) mod 16384

CLUSTER KEYSLOT rl:player:42:1005   → 6277
CLUSTER KEYSLOT session:9f2c        → 16257
```

![Keys hash to slots, and slots map to primaries](assets/redis-cluster/01-hash-slots.svg)

The slot sits between the key and the server so that the two assignments change at different rates. A key's slot never changes. A slot's owner changes when primaries are added or removed, and then only the keys in the moved slots migrate. Hashing keys straight to servers, as in `hash(key) mod N`, would move almost every key when N changes ([Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md) compares the schemes).

The number 16,384 comes from the heartbeat. Every node regularly sends every other node a bitmap of the slots it owns. 16,384 bits is 2 KB per message, while 65,536 slots would make it 8 KB. Clusters are meant to stay under about 1,000 primaries, so 16,384 slots still give each one at least 16.

## 3. Keys that must live together: hash tags

A command, transaction, or script that touches several keys can run only if all the keys are in the same slot, because one primary has to run it atomically ([note 2](02-command-execution.md#3-running-several-commands-as-one-unit)). Otherwise the cluster rejects it:

```text
redis-cluster> EVALSHA <scoring script> 2 scored:2026-11-27 lb:daily:2026-11-27 901 player:42 900
(error) CROSSSLOT Keys in request don't hash to the same slot
```

The scoring script from [note 6](06-streams-and-work-queues.md#41-recovering-a-crashed-workers-jobs) touches the set of scored matches (slot 862) and the day's leaderboard (slot 16042), so it worked on one instance and fails in the cluster.

A **hash tag** fixes this. If a key contains `{`, followed later by `}` with at least one character between them, Redis hashes only the text inside the braces. Keys that share a tag share a slot:

```text
lb:{2026-11-27}            → slot 4284   the day's leaderboard
lb:{2026-11-27}:scored     → slot 4284   the matches already scored that day
coins:{player:42}          → slot 14691
powerups:{player:42}       → slot 14691  the shield purchase script from note 2 works again
```

Choose tags for what must be atomic together, and keep each group small. A tag shared by too much, such as `{global}` or one tag for a huge tenant, puts the whole workload in one slot on one primary, which removes the reason for having a cluster.

Some clients split a cross-slot `MGET` into one request per slot and merge the replies. That works, but the result is no longer one atomic read.

## 4. How a client finds the right primary

A cluster-aware client loads the slot map (`CLUSTER SHARDS`, Redis 7.0+), computes each key's slot, and sends the command straight to the owner, with no proxy in between. When a slot moves, the client's map goes stale, and the node that receives the command corrects the client.

### 4.1 Moving a slot

Adding a fourth primary D means moving some slots to it. Moving slot 6277 from B to D:

![Redirects while slot 6277 moves from B to D](assets/redis-cluster/02-moved-ask.svg)

1. D marks the slot as importing from B, and B marks it as migrating to D.
2. B sends the slot's keys to D in batches with `MIGRATE`, until the slot is empty.
3. Every primary records D as the owner, and the change spreads to all nodes.

During step 2, B still serves the keys it holds. For a key already moved, B replies `-ASK 6277 D`. The client sends that one command to D, prefixed with `ASKING`, and keeps its map unchanged, because the move is not finished. A multi-key command whose keys are split between B and D fails with `TRYAGAIN`, and the client retries a moment later. After step 3, B replies `-MOVED 6277 D` to every request for the slot, and the client updates its map.

`MIGRATE` serializes each key and blocks both nodes while it does. A large key stalls both nodes for the whole transfer (section 6.2). Valkey 9.0 adds atomic slot migration, which copies a whole slot through replication and switches the owner in one step, so clients see no `ASK` replies during the copy.

### 4.2 Client settings

| Setting | Why |
|---|---|
| Group pipelined commands by node | A pipeline goes to one node, so 100 `GET`s on 3 primaries become 3 pipelines |
| Follow at most about 5 redirects per command | A wrong map can otherwise loop |
| Refresh the map on `MOVED` and on connection errors, with a rate limit | A failover moves slots without warning |
| A bounded connection pool per node, with jittered reconnects | 2,000 app processes × 9 primaries × 4 connections is 72,000 connections |

A proxy, such as a managed endpoint or Envoy's Redis filter, can do the routing instead and cap the number of connections, at the cost of one more network hop.

## 5. Failover without Sentinel

A cluster has no Sentinels. Every node, primary or replica, talks to the others on a second port (the data port plus 10,000), called the **cluster bus**. Each node pings a few others every second, and each ping carries the sender's slot bitmap and gossip about other nodes, so every node learns the full slot map within seconds. The primaries also detect failures and vote on failovers:

![Cluster failover after primary B is cut off from A and C](assets/redis-cluster/03-cluster-failover.svg)

1. A and C get no reply from B for `cluster-node-timeout` (15 s by default) and each flags it as possibly failed.
2. Gossip carries the flags. When a majority of the primaries flag B, one of them marks B failed and tells every node.
3. Each replica of B waits a short random delay, plus one second for each replica that has a larger replication offset, so the most up-to-date replica asks first.
4. That replica asks every primary for a vote. Each primary votes once per failover round. With votes from a majority of primaries, replica B1 takes over B's slots and announces it.
5. Clients that reach B1 get answers, and clients that ask other nodes get `MOVED` to B1.

On the other side of the partition, B cannot reach a majority of primaries. After `cluster-node-timeout`, it stops accepting writes and replies with `CLUSTERDOWN`. Writes it accepted before then never reach B1 and are lost when B rejoins as B1's replica. This is the same loss as an isolated primary under Sentinel ([note 7](07-replication-and-failover.md#5-two-primaries-at-once)), with a window of about `cluster-node-timeout`. `min-replicas-to-write` shortens it the same way.

The placement rules follow from the majority vote:

- Run at least three primaries, so a majority survives the loss of one.
- No zone may hold half or more of the primaries, or one zone outage removes the majority and nothing can fail over.
- Put each replica in a different zone from its primary, so one zone outage leaves a copy of every slot.

By default, if any slot has no live owner, the whole cluster rejects commands (`cluster-require-full-coverage yes`). Setting it to `no` lets the other slots keep serving while one shard is down, which most applications prefer.

## 6. Hot keys and big keys

A cluster cannot split the load of one key. A key lives in one slot on one primary, and every command on it runs on that primary's single thread, however many primaries the cluster has.

### 6.1 Hot keys

The game's leaderboard page shows the global top 10 on every visit. At 50,000 views per second, `ZRANGE ... 0 9 REV` on one sorted set saturates one primary while the others idle. The board is also large: 20 million members at about 113 bytes each is about 2.3 GB on that one shard ([note 3](03-how-a-key-is-stored-in-memory.md#51-sorted-sets-a-skiplist-and-a-hash-table)).

Splitting the board by region spreads both the reads and the memory. Each region's board is a separate key without a shared tag, so the boards land on different primaries:

![The global leaderboard computed from regional boards](assets/redis-cluster/04-partitioned-leaderboard.svg)

- The global top 10 is the merge of each region's top 10, because any player in the global top 10 is in their own region's top 10. A job computes it once a second and stores it in a small key that app servers cache in their own memory for a second, so the page costs almost nothing.
- A player's global rank is 1 plus the number of players with a higher score across all regions: one `ZCOUNT board (score +inf` per region, summed. With three regions that is three O(log N) calls.

A write-hot key needs a different split. A global "answers today" counter incremented on every answer takes 400,000 `INCR`s a second on one key. Splitting it into 64 keys, `answers:today:0` to `answers:today:63`, with each app server incrementing a random one, spreads them across primaries at about 6,000 a second each. A job sums the 64 keys every second for display, so the total shown is up to a second old.

### 6.2 Big keys

A big key holds a large value or a large collection. Reading it whole blocks its primary ([note 2](02-command-execution.md#4-one-slow-command-delays-every-client)), deleting it blocks the primary unless lazy freeing is on, replicating and migrating it moves it in one piece, and all its memory sits on one shard. During a reshard, `MIGRATE` of a 2.3 GB board would stall the source and target for the whole copy.

Split big keys by time, region, or bucket; bound collections with `LTRIM` or `ZREMRANGEBYRANK`; read them with `SCAN`-family commands; and store large blobs in object storage with only an ID in Redis. A working budget is values under 10 KB and collections under 10,000 elements unless you have measured otherwise. `redis-cli --bigkeys` and `--memkeys` find the largest keys, `--hotkeys` finds the most used ones under an LFU policy, and a single shard at 100% CPU while the others idle is the usual first sign of a hot key.

### 6.3 Streams and Pub/Sub

A stream is one key, so it lives on one shard. [Note 6](06-streams-and-work-queues.md#6-choosing-between-a-list-a-stream-and-a-log-broker) already split the scoring jobs into `jobs:scoring:{0}` to `jobs:scoring:{7}`, and in a cluster those land on different primaries (slots 13907, 9842, and so on), which spreads the job load too.

Classic `PUBLISH` sends every message to every node over the cluster bus, so its cost grows with the cluster size. Sharded Pub/Sub (`SPUBLISH` and `SSUBSCRIBE`, Redis 7.0+) hashes the channel name to a slot and keeps the message on that shard.

## 7. Sizing the game's cluster

At 10× scale, CPU sets the size, not memory:

```text
commands       800,000/s at peak
per primary    measure (say 150,000/s); plan for 60% of it → 90,000/s
primaries      800,000 / 90,000 ≈ 9
memory         ~12 GB / 9 ≈ 1.3 GB per primary: short forks, plenty of headroom
replicas       2 per primary, in the other two zones → 27 nodes, 3 zones
```

The profile cache runs as a separate cluster under `allkeys-lfu`, for the reasons in [note 4](04-expiry-and-eviction.md#34-choosing-what-may-disappear).

| Deployment | Shards | Failover by | Use when |
|---|---|---|---|
| One primary, replicas, Sentinel | 1 | Sentinels | Data and writes fit one primary |
| Redis Cluster | 3 to about 1,000 primaries | The primaries' vote | Data or commands exceed one primary |
| Managed service (ElastiCache, MemoryDB, Memorystore, Azure, Redis Cloud) | Either | The provider | The default unless running Redis is your team's job |

A cluster does not change what one key can do, does not allow transactions across slots, and does not stop replication from losing writes on failover.

## 8. Incidents

### CROSSSLOT errors after moving to Cluster

Scripts and MULTI blocks that worked on one instance fail with CROSSSLOT.

<details><summary>Cause and fix</summary>Their keys hash to different slots (section 3). Add a hash tag so the keys that must be atomic together share a slot, such as lb:{2026-11-27} and lb:{2026-11-27}:scored. Keep each tag's group small.</details>

### Timeouts on two shards during a reshard

While slots move to a new primary, requests to two shards time out for seconds at a time.

<details><summary>Cause and fix</summary>MIGRATE is copying a large key, which blocks both the source and the target for the whole transfer (sections 4.1 and 6.2). Split large keys before resharding, and reshard during low traffic.</details>

### The whole cluster rejects commands after one shard is lost

A primary and its only replica both fail. Every command on every shard returns CLUSTERDOWN.

<details><summary>Cause and fix</summary>With cluster-require-full-coverage yes, a slot without an owner stops the whole cluster (section 5). Set it to no so the other shards keep serving, and keep each replica in a different zone from its primary.</details>

### One shard at 100% CPU while the others idle

Latency rises on one shard only, and that shard's CPU is pinned.

<details><summary>Cause and fix</summary>One key is hot, and a cluster cannot spread one key (section 6.1). Find it with redis-cli --hotkeys or app-side sampling. Cache read-hot keys in app memory or split them, and split write-hot counters across many keys.</details>

## 9. Interview use

- Explain the two-level mapping: key to slot by CRC16 mod 16,384, which never changes, and slot to primary, which changes during a reshard and moves only those slots' keys.
- Use hash tags for the keys a script or transaction must touch together, and keep the groups small.
- Describe routing: the client caches the slot map, `MOVED` updates it, and `ASK` redirects one command while a slot is moving.
- Describe failover: primaries detect failure by gossip and vote; the replica with the largest offset asks first; an isolated primary stops after `cluster-node-timeout`, and the writes it took in that window are lost.
- Name what a cluster does not fix: one hot or big key still lives on one primary. Offer the fixes: cache, split by region, sharded counters.
- Size by CPU as well as memory.

## 10. Check yourself

<details><summary>1. A cluster grows from 3 to 4 primaries. Do the slots of existing keys change?</summary>No. A key's slot depends only on its name. Some slots move to the new primary, and only the keys in those slots migrate.</details>

<details><summary>2. Do lb:{2026-11-27}:scored and lb:{2026-11-28} share a slot?</summary>No. Only the text inside the braces is hashed, and 2026-11-27 and 2026-11-28 are different tags.</details>

<details><summary>3. A client sends GET to B for a key in slot 6277 while the slot is moving to D, and the key is already on D. What happens, and does the client update its map?</summary>B replies ASK 6277 D. The client sends ASKING and the GET to D for this one command and keeps its map, because B still owns the slot until the move finishes.</details>

<details><summary>4. Why is the global top 10 the merge of each region's top 10?</summary>A player in the global top 10 has at most 9 players above them overall, so at most 9 above them in their own region, which puts them in that region's top 10.</details>

<details><summary>5. Primary B is partitioned from A and C for 40 seconds with the default timeout. What happens to writes sent to B?</summary>B accepts them for about 15 seconds, then rejects them with CLUSTERDOWN. Meanwhile a replica of B is promoted on the majority side. When the partition heals, B becomes a replica and the writes it accepted alone are lost.</details>

## 11. Quick reference

```text
slots          16,384; slot = CRC16(key) mod 16384; CLUSTER KEYSLOT key
hash tag       only the text in the first {…} is hashed; multi-key commands need one slot, else CROSSSLOT
routing        client caches the map (CLUSTER SHARDS); MOVED → update the map; ASK → ASKING + one command
reshard        IMPORTING / MIGRATING, MIGRATE in batches (blocks both nodes per key), SETSLOT NODE
bus            data port + 10,000; gossip pings carry slot bitmaps
failover       no reply for cluster-node-timeout (15 s) → majority marks FAIL → replica with largest offset asks → majority vote
isolated       a minority-side primary rejects writes with CLUSTERDOWN after the timeout; writes before that are lost
placement      ≥ 3 primaries; no zone with half of them; replicas in other zones; cluster-require-full-coverage no
not fixed      one hot or big key; transactions across slots; lost writes on failover
hot keys       app-memory cache, replicas, split by region; write-hot counters split into N keys
```

## 12. Related notes

- [Redis Replication and Failover](07-replication-and-failover.md): the replication stream and loss windows each shard inherits.
- [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md): hash, range, and consistent-hashing schemes in general.
- [How Redis Runs Commands](02-command-execution.md): the one-thread limit that makes a hot key hot.
- [Redis in a System Design](09-redis-in-a-system-design.md): roles, locks, and multi-region layouts.

Sources: Redis docs on [scaling with Redis Cluster](https://redis.io/docs/latest/operate/oss_and_stack/management/scaling/) and the [cluster specification](https://redis.io/docs/latest/operate/oss_and_stack/reference/cluster-spec/); [`redis.conf`](https://github.com/redis/redis/blob/7.4.0/redis.conf) for the defaults.
