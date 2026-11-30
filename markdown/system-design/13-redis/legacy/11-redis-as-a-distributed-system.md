# Redis as a Distributed System

> [!NOTE]
> This note predates the Redis series in the folder above and covers the same ground in two long notes. For study, start with [Redis Keys, Values, and Commands](../01-keys-values-and-commands.md).

## 1. The prompt

> "Design the Redis layer for a chat product with 200 million users in two regions. It caches profiles and channels, stores login sessions, and enforces a send limit per user. Redis calls must stay under 2 ms at p99, and the product must survive the loss of a zone and of a region."

This note builds the answer in eight versions, from one node to two regions. Each version fixes what broke in the one before it. This is where it ends:

![Redis for a chat product in two regions](assets/redis-as-a-distributed-system/00-final-architecture.svg)

Try these before you read. Each one is answered in the version named after it.

1. A primary acknowledged a write and then died. Is the write on the replica that replaced it? (v1, v4)
2. Five Sentinels run with `quorum 2`. How many must be reachable to fail over? (v2)
3. Why 16,384 slots, and what does `{user:42}` inside a key do? (v3)
4. What is the difference between a `MOVED` and an `ASK` reply? (v3)
5. One key gets 600,000 reads per second. Does adding shards help? (v5)
6. Can a Redis lock guard a payment? (v6)

Everything here applies to Redis 7.x and 8.x and to Valkey 8, which forked from Redis 7.2 and keeps the same replication, Sentinel, and Cluster protocols. Single-node internals (encodings, data-type costs, expiry and eviction algorithms, memory layout) are in [Redis Internals](10-redis-internals.md).

## 2. v0: One node with cache-aside

![Cache-aside on one Redis node](assets/redis-as-a-distributed-system/01-cache-aside.svg)

At launch the product has 1,000 users and about 50 requests per second. Each page reads a profile and a channel from Postgres. One Redis node in front of Postgres serves them with cache-aside:

1. `GET user:42`. On a hit, return it.
2. On a miss, read Postgres.
3. `SET user:42 <json> EX 300`, so a missed invalidation lasts at most 5 minutes.
4. On a write, update Postgres first, then `DEL user:42`.

Delete on write instead of setting the new value: two writers that each `SET` can finish in the opposite order to their database commits and leave the older value cached. The delete has one remaining race (a slow reader puts back a value it read before the update), and the TTL bounds it. Stampede protection, TTL jitter, and the other cache patterns are in [Caching and Read Scaling](../../07-read-path/01-caching-and-read-scaling.md).

```text
1,000 users × 10 keys × 200 B  ≈ 2 MB of data
50 req/s                       ≈ 0.05% of one node's capacity
```

### Atomic operations on one node

One Redis node runs commands one at a time on a single main thread. Newer versions add I/O threads for socket reads and writes, but command execution stays serial. That gives four atomic tools:

| Tool | Atomic unit | Use for |
|---|---|---|
| Single command (`INCR`, `SET k v NX PX 10000`, `ZADD`) | one command | counters, locks, leaderboards |
| `MULTI` / `EXEC` | a queued batch; no rollback if one command fails | a few writes that must apply together |
| `WATCH` + `MULTI` / `EXEC` | optimistic check-and-set; `EXEC` returns nil if a watched key changed | read-modify-write with retry |
| Lua script (`EVAL`) or function (`FCALL`, 7.0+) | the whole script | read, decide, write in one step |

The send limit uses a script. A `GET`, a check in the app, then a `SET` lets two concurrent requests read the same count and both pass.

```lua
-- KEYS[1] = rl:{user:42}:send    ARGV[1] = window_ms    ARGV[2] = limit
local n = redis.call("INCR", KEYS[1])
if n == 1 then redis.call("PEXPIRE", KEYS[1], ARGV[1]) end
if n > tonumber(ARGV[2]) then return {0, n} end
return {1, n}
```

Stripe and GitHub both run their API limiters as scripts on sharded Redis ([Brandur: Scaling a rate limiting stack with Redis Cluster](https://brandur.org/redis-cluster); [GitHub: sharded, replicated rate limiter](https://github.blog/engineering/infrastructure/how-we-scaled-github-api-sharded-replicated-rate-limiter-redis/)). The full limiter design, with token buckets and GCRA, is in [Distributed Rate Limiter](../../10-problems/01-distributed-rate-limiter.md).

> [!WARNING]
> A script blocks the whole node while it runs. After `busy-reply-threshold` (5 s by default) other clients get `BUSY` errors. `SCRIPT KILL` works only if the script has not written yet; otherwise the only exit is `SHUTDOWN NOSAVE`. Keep scripts bounded: no loops over unbounded collections.

`EVALSHA` sends only the script's hash. A node that has not seen the script, such as a new primary after a failover, replies `NOSCRIPT`, and the client must resend the body. Functions (`FUNCTION LOAD`) are stored in RDB and AOF and replicated, so they avoid this.

The same single thread makes one slow command a latency problem for every client of the node. `KEYS *`, `HGETALL` or `SMEMBERS` on a large collection, `DEL` of a large key, and unbounded `ZRANGE` belong off the request path; use `SCAN`, `HSCAN`, `UNLINK`, and bounded ranges. The cost of each command is in [Redis Internals](10-redis-internals.md).

> [!CAUTION]
> Breaks when: the node restarts or dies. The cache comes back empty and every request falls through to Postgres, and any state stored only in Redis is gone. Keep a second copy.

## 3. v1: A replica and a persistence choice

![Replica reconnect: partial or full resync](assets/redis-as-a-distributed-system/02-psync.svg)

At 100,000 users and 5,000 requests per second, a cold cache sends 5,000 queries per second to Postgres for minutes. A replica keeps a warm copy.

The primary executes each write, replies to the client, and then appends the write to one replication stream that every replica reads. Two values identify where a replica is in that stream:

- Replication ID: a random 40-character ID for one history of the dataset. A new ID starts when a node becomes a primary.
- Offset: the number of bytes of the stream produced so far.

The pair (replication ID, offset) names one exact dataset version. A reconnecting replica sends `PSYNC <replid> <offset+1>`, and the primary answers in one of two ways, as the figure shows:

- `+CONTINUE`: the offset is still in the backlog, a ring buffer of the most recent stream bytes (`repl-backlog-size`). The primary sends only the missing bytes.
- `+FULLRESYNC`: the offset is too old. The primary forks, writes an RDB snapshot (straight to the socket by default since 7.0), sends it, and then streams the writes that arrived meanwhile.

The default backlog is 1 MB, which covers a fraction of a second at real write rates. Size it for the longest disconnect you want to survive without a full sync:

```text
backlog = write bytes/s × longest disconnect
5 MB/s × 60 s = 300 MB
```

PSYNC2 (Redis 4.0+) keeps partial resync working across a failover. A promoted replica keeps the old replication ID as `replid2`, together with the offset at which it switched, so the other replicas of the old primary can continue from the new primary without a snapshot. A replica that restarts from its own RDB file also keeps its ID and offset.

During a full sync the primary buffers new writes for that replica, limited by `client-output-buffer-limit replica 256mb 64mb 60`. If the snapshot takes longer than the buffer allows, the primary drops the replica, which starts another full sync, and the cycle repeats. Raise the limit, or use Valkey 8's dual-channel replication or the similar change in Redis 8, which send the snapshot and the new writes on separate connections so the replica holds the buffer instead of the primary.

### What async replication loses

The primary replies before any replica has the write. If the primary dies in that gap and a replica is promoted, the acknowledged write is gone. v4 shows the exact window.

`WAIT numreplicas timeout` blocks until that many replicas acknowledge the writes sent so far on the connection, and returns the count. `WAITAOF numlocal numreplicas timeout` (7.2+) waits until the writes are fsynced to AOF on the primary and on that many replicas. Neither command rolls a write back on timeout, and neither changes how a new primary is chosen, so they make loss less likely but do not make Redis a consensus system.

Replicas also serve reads. Those reads lag the primary, so a user can save a profile and then read the old one from a replica. Read from the primary when the caller just wrote.

### Persistence

Replication protects against losing a machine. Persistence protects against losing every process at once, such as a full restart.

| Mode | Data lost on restart | Cost |
|---|---|---|
| None | everything | none |
| RDB snapshot every N minutes | writes since the last snapshot | one fork per snapshot |
| AOF, `appendfsync everysec` | about 1 s of writes | background fsync each second; a fork for each rewrite |
| AOF, `appendfsync always` | none on this node | an fsync per event-loop cycle; much lower write throughput |
| RDB + AOF (`aof-use-rdb-preamble yes`, the default) | about 1 s; faster load | both |

A fork copies the process page tables, which pauses the main thread for about 10 to 15 ms per GB of memory on modern VMs, so a 20 GB node stalls for roughly 200 to 300 ms. While the child runs, every page the parent writes is copied, which can approach twice the memory under heavy writes. Disable transparent huge pages, keep memory headroom, and keep primaries in the 10 to 25 GB range. A common layout runs persistence only on replicas so the primary never forks for a rewrite.

> [!WARNING]
> A primary with persistence off that restarts automatically comes back empty. Its replicas then sync to the empty dataset and delete their copies. If the primary has no persistence, stop its supervisor from restarting it, and let failover promote a replica instead.

Persistence on a node does not stop the failover loss above. The promoted replica never received the write, whatever the old primary had on disk.

> [!CAUTION]
> Breaks when: the primary dies at 3 a.m. The replica stays a replica until someone runs `REPLICAOF NO ONE` on it and repoints every client. Automate the promotion.

## 4. v2: Automatic failover with Sentinel

![Sentinel failover across three zones](assets/redis-as-a-distributed-system/03-sentinel-failover.svg)

Sentinel is a separate process (port 26379) that watches a primary and its replicas, promotes a replica when the primary fails, and tells clients the new address. Run at least three Sentinels in separate zones.

The failover in the figure runs in this order:

1. Each Sentinel pings the primary. No valid reply for `down-after-milliseconds` marks it subjectively down (SDOWN) for that Sentinel. When `quorum` Sentinels agree, it is objectively down (ODOWN).
2. A Sentinel asks the others to elect it as leader for this failover. It needs votes from a majority of all Sentinels, whatever `quorum` says.
3. The leader picks a replica: it skips replicas disconnected too long, then prefers the lowest `replica-priority` (0 means never promote), then the largest replication offset, then the smallest run ID. It sends `REPLICAOF NO ONE` to that replica.
4. It repoints the other replicas to the new primary and publishes `+switch-master`.
5. Clients ask any Sentinel (`SENTINEL get-master-addr-by-name chat-cache`) or subscribe to `+switch-master`, and check `ROLE` after connecting.

`quorum` only decides when a failure is detected. With 5 Sentinels and `quorum 2`, two Sentinels can declare the primary down, but a failover still needs 3 reachable Sentinels to elect a leader. A minority partition of Sentinels can never fail over.

```text
failover time ≈ down-after-milliseconds + election + promotion
default 30 s  → about 35 s of failed writes
tuned 5 s     → about 10 s, with more false failovers on a slow network
```

### Writes accepted by an isolated primary

If the network isolates the old primary with some of its clients, the majority side promotes a replica, and both nodes accept writes for a while. When the network heals, Sentinel turns the old primary into a replica of the new one, and it discards everything it accepted alone. Bound that window:

```text
min-replicas-to-write 1
min-replicas-max-lag 10
```

The primary refuses writes with `NOREPLICAS` unless at least one replica has acknowledged within the last 10 s. An isolated primary stops accepting writes about 10 s after it loses its replicas. The cost: if every replica dies, the primary also stops taking writes.

### Separate cache from state

Sessions and rate limits now join the cache. They need a different eviction policy and a different durability setting, so they get a separate deployment:

| Deployment | Data | `maxmemory-policy` | Persistence | If lost |
|---|---|---|---|---|
| `chat-cache` | profiles, channel metadata | `allkeys-lru` or `allkeys-lfu` | none | cold misses on Postgres |
| `chat-state` | sessions, send-limit counters | `noeviction` | AOF `everysec` | users log in again; limits reset |

With one shared instance, a memory spike from the cache evicts sessions and logs users out, and an eviction of a limit counter lets a user send past the limit. `noeviction` makes writes fail with `OOM` when memory is full, which an alert catches; silent eviction gives no signal. Each key in `chat-state` still has a TTL, so memory stays bounded. How each eviction policy chooses a victim is in [Redis Internals](10-redis-internals.md).

GitHub moved persistent data out of Redis into MySQL so that Redis held only transient data and could be operated as a cache ([GitHub: Moving persistent data out of Redis](https://github.blog/engineering/infrastructure/moving-persistent-data-out-of-redis-at-github/)). The same split applies here: anything that must survive goes to the database, and Redis holds copies or short-lived state.

> [!CAUTION]
> Breaks when: one primary is too small. At 10 million users the session data and the write rate both pass what one node holds:
> `100 M sessions × ~300 B ≈ 30 GB`, and `150,000 writes/s` on a single command thread. Shard the keyspace.

## 5. v3: Redis Cluster: hash slots and routing

![Key to slot to primary](assets/redis-as-a-distributed-system/04-hash-slots.svg)

Redis Cluster splits the keyspace into 16,384 hash slots. Each primary owns a set of slots, and each key belongs to exactly one slot:

```text
slot = CRC16(key) mod 16384          (the XMODEM variant of CRC16)
CLUSTER KEYSLOT user:42:profile  →  9133
```

The slot layer separates two decisions. Hashing a key to a slot never changes. Assigning a slot to a node changes when nodes are added or removed, and only the keys in the moved slots migrate. Hashing straight to nodes would remap keys on every change in node count; consistent hashing and its alternatives are compared in [Partitioning and Sharding](../../05-scaling-data/02-partitioning-and-sharding.md).

Why 16,384: every heartbeat between nodes carries a bitmap of the sender's slots. 16,384 bits is 2 KB, and 65,536 slots would make it 8 KB per message. Clusters are meant to stay under about 1,000 primaries, so 16,384 slots still give each primary at least 16.

### Hash tags

If a key has a `{` followed later by a `}`, and the first such pair encloses at least one character, only the text between them is hashed. `cart:{user:42}:items` and `cart:{user:42}:total` both hash `user:42` and land in slot 15880, as the figure shows. Only keys in one slot can be used together in one command, transaction, or script; any other combination fails with `CROSSSLOT`.

```text
rl:{user:42}:min    rl:{user:42}:day    rl:{user:42}:burst   one script updates all three
```

Group only what must be atomic together, and keep each group small. `{global}` or `{tenant:big}` puts a whole workload in one slot on one primary. Some clients split a cross-slot `MGET` into one request per slot; that works, but it is no longer atomic.

### Membership, ownership, and the cluster bus

Every node, primary or replica, is a cluster member. Each node opens a second port (data port + 10000 by default, `cluster-port`) for the cluster bus. Every second, each node pings a few random nodes, plus any node it has not heard from in half of `cluster-node-timeout`. Each ping carries the sender's slot bitmap, its `configEpoch`, and gossip about some other nodes, so every node learns the full slot map within a few seconds.

| Concept | Who | What it means |
|---|---|---|
| Membership | every node | appears in `CLUSTER NODES`, gossips on the bus |
| Slot ownership | primaries only | serves reads and writes for its slots |
| Replication | each replica follows one primary | copies that primary's whole dataset, all its slots |
| Failover vote | primaries that own slots | authorize one replica to take a failed primary's slots (v4) |

A replica is not a replica of individual slots, and a node is never primary for some slots and replica for others. The cluster is one membership group with many slot owners, not one consensus group per slot.

### Routing: MOVED and ASK

A cluster-aware client keeps the slot map in memory, computes the slot for each key, and sends the command straight to the owner, with no proxy hop. When a slot moves, the map goes stale, and the node that receives the command corrects the client.

![Redirects while slot 9133 moves from B to D](assets/redis-as-a-distributed-system/05-moved-ask.svg)

Moving slot 9133 from B to D runs in four steps:

1. `CLUSTER SETSLOT 9133 IMPORTING <B>` on D, and `CLUSTER SETSLOT 9133 MIGRATING <D>` on B.
2. Repeat `CLUSTER GETKEYSINSLOT 9133 100` on B, then `MIGRATE` those keys to D, until the slot is empty.
3. `CLUSTER SETSLOT 9133 NODE <D>` on D, B, and the other primaries.
4. Gossip spreads the new owner.

During step 2, B still serves keys it holds. For a key already copied to D, B replies `-ASK 9133 D`. The client sends `ASKING` and then the command to D, for that one request only, and keeps its slot map. D rejects commands for an importing slot without the `ASKING` prefix. A multi-key command whose keys are split between B and D fails with `TRYAGAIN`.

After step 3, B replies `-MOVED 9133 D` to every request for the slot. The client writes `9133 → D` into its map, or reloads the whole map with `CLUSTER SHARDS` (7.0+; `CLUSTER SLOTS` before that). `redis-cli --cluster reshard` and `rebalance` run these steps. `MIGRATE` serializes each key and blocks both nodes while it does, so one large key stalls both for the whole transfer (v5). Valkey 9.0 adds atomic slot migration, which copies a whole slot through replication and switches the owner in one step, so clients see no `ASK` replies during the copy.

Client settings that matter in a cluster:

| Setting | Why |
|---|---|
| Pipeline independent commands | 100 `GET`s cost about one round trip instead of 100; group them per node |
| Follow at most about 5 redirects per command | a wrong map can otherwise loop |
| Refresh the map on `MOVED` and on connection errors, with a rate limit | a failover moves slots without warning |
| Send `READONLY` on replica connections | without it a replica answers `MOVED` to its primary |
| Command timeout below the caller's budget, for example 50 ms | a stalled shard must not hold request threads |
| Bounded connection pool per node, jittered reconnect | 2,000 app pods × 12 nodes × 4 connections is already 96,000 connections |

A proxy (Envoy's Redis filter, or a managed endpoint) replaces the client logic and caps connection counts, at the cost of one more hop and some unsupported commands. Twitter built Twemproxy to cut connection counts to Memcached and Redis ([twemproxy](https://github.com/twitter/twemproxy)); it shards over independent nodes and does not speak the Cluster protocol.

### Pub/Sub and Streams on a cluster

Classic `PUBLISH` in a cluster is broadcast to every node over the bus, so its cost grows with the number of nodes. Sharded Pub/Sub (`SPUBLISH`, `SSUBSCRIBE`, 7.0+) hashes the channel name to a slot and stays on that shard. Both deliver at most once: a subscriber that is disconnected misses the message.

A Stream is one key, so it lives on one shard; spread throughput across several stream keys. Streams keep messages and track consumer groups, but they share Redis's async replication and memory limits. Slack put Kafka in front of its Redis job queues to absorb bursts that Redis memory could not hold ([Slack: Scaling Slack's job queue](https://slack.engineering/scaling-slacks-job-queue/)). Long retention and replay belong in a log; see [Messaging and Streams](../../08-async/01-messaging-and-streams.md).

### Choosing a deployment

| Model | Shards | Failover by | Use when |
|---|---|---|---|
| One node | 1 | nobody | development, a disposable cache |
| Primary, replicas, Sentinel | 1 | Sentinels | data and writes fit one primary |
| Redis Cluster | 3 to about 1,000 primaries | the primaries themselves (v4) | data or writes exceed one primary |
| Independent nodes behind a sharding proxy (Twemproxy) or client-side sharding | many | each node separately | legacy setups; no resharding or cross-node features |
| Managed (ElastiCache, MemoryDB, Memorystore, Azure Managed Redis, Redis Cloud) | either | the provider | the default unless running Redis is your team's job |

```text
sizing chat-state: 30 GB data ÷ 10 GB per primary  → 3 primaries (headroom to 25 GB each)
                   150,000 writes/s ÷ ~60,000 per primary → 3 primaries
                   2 replicas each, in the other two zones → 9 nodes
```

What Cluster does not solve:

- A hot key or a big key: it still sits on one primary (v5).
- Transactions across slots: only hash-tagged keys can be used together.
- Lost writes on failover: replication is still async (v4).
- Distance: every node is in one region (v7).

> [!CAUTION]
> Breaks when: a primary fails. Cluster mode has no Sentinels. The cluster itself must notice the failure and pick which replica takes the slots.

## 6. v4: Cluster failover and the lost-write window

![Redis Cluster failover after primary B is cut off](assets/redis-as-a-distributed-system/06-cluster-failover-timeline.svg)

The figure follows a partition that cuts primary B off from A and C:

1. A and C get no reply from B for `cluster-node-timeout` (15 s by default) and flag it `PFAIL`.
2. Gossip carries the flags. When a majority of slot-owning primaries flag B within a window of twice the timeout, a node marks B `FAIL` and broadcasts it.
3. Each replica of B waits `500 ms + random(0..500 ms) + rank × 1000 ms`. Rank 0 is the replica with the largest replication offset, so the most up-to-date replica asks first.
4. The replica increments the cluster's `currentEpoch` and asks every primary for a vote. Each primary votes once per epoch. With 2 of 3 votes, B1 takes a new `configEpoch`, claims B's slots, and announces them.
5. Clients that hit B1 get answers; clients that hit other nodes get `MOVED` to B1.

A replica disconnected from its primary for more than `node-timeout × cluster-replica-validity-factor` (10 by default) does not try, because its data is too old. Set the factor to 0 to always allow it.

On the other side of the partition, B cannot reach a majority of primaries. After `cluster-node-timeout` it stops accepting writes and replies `CLUSTERDOWN`. Writes it accepted before that never reach B1 and are lost when B rejoins as B1's replica. That window is about `cluster-node-timeout`. `min-replicas-to-write` shortens it in the same way as with Sentinel.

Planned maintenance does not need this path. `CLUSTER FAILOVER`, run on a replica, pauses clients on the primary, waits until the replica's offset matches, and then swaps roles with no lost writes. Sentinel has `SENTINEL FAILOVER` for the same purpose.

### Placement and settings

| Setting or rule | Effect |
|---|---|
| At least 3 primaries | a majority must survive one failure |
| No zone holds half or more of the primaries | otherwise one zone outage removes the majority and nothing can fail over |
| A replica in a different zone from its primary | one zone loss leaves a copy of every slot |
| `cluster-require-full-coverage yes` (default) | if any slot has no owner, the whole cluster rejects commands; set `no` to keep serving the other slots |
| `cluster-allow-reads-when-down no` (default) | set `yes` to let replicas serve stale reads during an outage |
| `cluster-migration-barrier 1` (default) | a primary that lost all replicas borrows one from a primary that has more |

### Consistency model

| Scope | Guarantee |
|---|---|
| One key, or one slot with hash tags, on its primary | commands run one at a time; `INCR`, `SET NX`, scripts, and `MULTI` / `EXEC` are atomic |
| Reads from replicas | stale by the replication lag |
| Keys in different slots | no transactions; `CROSSSLOT` |
| Across a failover | acknowledged writes in the lag window can disappear; not linearizable |
| With `WAIT` | fewer lost writes in practice; still not a consensus commit |

If acknowledged writes must survive failover, Redis OSS cannot promise it. AWS MemoryDB writes each command to a multi-zone transaction log before replying, so a failover keeps acknowledged writes, at the cost of single-digit-millisecond writes. Otherwise keep the record in a database and use Redis as a copy.

### When Redis is unreachable

Each use needs a decision for the 15 s of a failover, made before it happens:

| Use | Behaviour while Redis is down | Why |
|---|---|---|
| Cache | fail open: read the database, with a concurrency limit | the database is the record; the limit stops a stampede |
| Send limit | fail open to a local per-process limit | blocking all sends is worse than a loose limit for 15 s |
| Abuse or fraud limit | fail closed | letting traffic through is the attack |
| Session check | fall back to a signed token or the database, or fail closed | an unchecked session lets a revoked login through |
| Lock | fail closed: do not run the job | two runners is the failure the lock exists to stop |

> [!CAUTION]
> Breaks when: one key gets more traffic than one primary can serve. A key lives in one slot on one primary, so adding shards does nothing for it.

## 7. v5: Hot keys and big keys

![Spreading one hot key over three primaries](assets/redis-as-a-distributed-system/07-hot-keys.svg)

`config:home` is read on every page view, 600,000 times per second, and one primary serves about 100,000 simple commands per second. `likes:v9` on a viral message takes 200,000 increments per second. Both fixes in the figure turn one key into several keys in different slots.

### Read-hot keys

1. Local cache in each app process with a 1 s TTL. This removes most reads. Redis client-side caching makes it exact: after `CLIENT TRACKING ON`, the server remembers which keys each connection read and pushes an invalidation when one changes (RESP3, or a redirect to a Pub/Sub connection on RESP2). Broadcast mode (`BCAST PREFIX config:`) sends invalidations for every key under a prefix and keeps no per-key memory on the server.
2. N copies, `config:home:0` to `config:home:2`. Readers pick one at random; the writer sets all of them. Each copy lands in a different slot, and readers can see two versions for a moment.
3. Replica reads with `READONLY`. Each replica adds read capacity for that shard, with stale reads.

### Write-hot keys

1. Sharded counter: `INCR likes:v9:r` with `r = rand(0..63)`, and a job that sums the 64 keys every second into `likes:v9:total`. Each key takes about 3,100 increments per second, and readers see a total up to 1 s old. The keys have no hash tag, so they spread across slots.
2. Batching: each app process adds locally and sends `INCRBY likes:v9 <n>` every 100 ms, which turns 200,000 commands into about 10 per second per process.
3. A product change, such as showing "10K+" instead of an exact count.

The exact value is now computed later than the write. Say so when you propose it.

### Big keys

A big key holds a large value or a large collection: a 5 MB JSON string, a set of 2 million channel members, a sorted set of every player. Reading it whole blocks the node, deleting it with `DEL` blocks the node, replicating and migrating it moves the whole thing at once, and all its memory sits on one shard.

| Fix | Example |
|---|---|
| Split by time, page, or bucket | `members:{ch9}:0` to `members:{ch9}:63`, or `events:u42:2026-10-28` |
| Bound the collection | `LPUSH` then `LTRIM 0 999`; `ZREMRANGEBYRANK` to keep the top 10,000 |
| Read in pieces | `SSCAN`, `HSCAN`, `ZRANGE` with a limit instead of `SMEMBERS` or `HGETALL` |
| Delete in the background | `UNLINK`, or the `lazyfree-lazy-*` settings |
| Store large blobs elsewhere | object storage or the database; Redis keeps an ID or a summary |

A working budget: values under 10 KB and collections under 10,000 elements, unless you have measured otherwise.

### Leaderboards

A sorted set gives `ZADD` and rank queries in O(log N), so a leaderboard per game and season is one key. One sorted set of 100 million players is several GB on one shard and is both big and hot. Partition it, for example by region: the global top 100 is a merge of each partition's top 100, and a player's global rank is the sum of `ZCOUNT key (score +inf` over the partitions.

### Finding hot and big keys

| Tool | Finds | Note |
|---|---|---|
| `redis-cli --hotkeys` | most-accessed keys | needs an LFU `maxmemory-policy` |
| `redis-cli --bigkeys`, `--memkeys` | largest keys by element count, by bytes | scans the keyspace; run against a replica |
| `MEMORY USAGE key`, `OBJECT FREQ key` | one key's size, access frequency | |
| Per-shard ops/s and CPU | one shard at 100% while the others idle | the usual first signal |
| App-side sampling of key names | which logical key is hot | cheapest to keep on all the time |

Managed services add their own hot-key metrics.

> [!CAUTION]
> Breaks when: a feature needs Redis to be correct, not only fast. A lock that guards a payment, or a quota sold in a contract, must hold through process pauses and failovers, and v4 showed that failover can lose acknowledged writes.

## 8. v6: Locks, fencing, and exact quotas

### A lock on one primary

```text
SET lock:job7 <random-token> NX PX 10000      acquire with a 10 s lease
```

```lua
-- release only your own lock
if redis.call("GET", KEYS[1]) == ARGV[1] then return redis.call("DEL", KEYS[1]) end
return 0
```

The random token stops a client from releasing a lock that expired and was taken by someone else. The lease stops a crashed holder from blocking everyone. Two failures remain:

- Failover: the primary acknowledges the `SET`, dies before replicating it, and the promoted replica has no lock, so a second client acquires it.
- Pauses: the holder stops for longer than the lease (a GC pause, a VM migration, a slow disk), the lease expires, a second client acquires the lock, and the first client wakes up and continues as if it still held it.

### Fencing tokens

![A paused lock holder and a fencing token](assets/redis-as-a-distributed-system/08-fencing-token.svg)

A fencing token handles the pause. The lock service returns a number that increases with every grant. The client sends it with each write, and the storage rejects any token smaller than the largest it has seen. In the figure, client 1 wakes with token 33 after client 2 wrote with 34, and storage rejects the write.

The token must never go backward. A Redis `INCR` counter can, because a failover can lose the last increments and hand out the same number twice. Take tokens from a consensus store, such as an etcd revision or a ZooKeeper zxid, or from a database sequence.

### Redlock

Redlock acquires the same lock on a majority of 5 independent Redis primaries within a time shorter than the lease. Martin Kleppmann showed that it depends on bounded pauses, network delay, and clock drift, and that it produces no fencing token, so it is not safe when the lock protects correctness ([How to do distributed locking](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html)). Antirez replied that the timing assumptions are reasonable in practice ([Is Redlock safe?](http://antirez.com/news/101)). For an interview, the useful split is by purpose:

| Lock purpose | If two holders overlap | Use |
|---|---|---|
| Efficiency: one worker rebuilds a cache entry, one sends a digest email | duplicate work | a single-primary Redis lock |
| Correctness: charge a card, decrement inventory, write a ledger | wrong data | consensus store or database transaction, with fencing tokens checked by the storage |

Leases, fencing, and consensus are covered in [Consensus, Leases, and Fencing](../../06-consistency/05-consensus-leases-and-fencing.md).

### Exact global limits

A per-user limit has many keys and spreads across slots. A global limit, such as 1,000,000 API calls per month for a tenant or 50,000 sends per second for the whole product, is one key on one primary.

| Need | Approach | Error |
|---|---|---|
| Overload protection | N sub-buckets, each with limit / N; or local limits per gateway | approximate; uneven traffic hits one sub-bucket's limit early |
| Contractual, under ~50,000 checks/s | one authoritative key, Lua check-and-decrement | exact while the primary lives; a failover can lose recent decrements |
| Contractual, high rate | quota leases | units stranded on a crashed gateway go unused |

A quota lease works like this: a gateway takes 1,000 units from the authority in one atomic `DECRBY` (only if at least 1,000 remain), spends them locally, and asks again when it runs low. The authority sees one call per 1,000 requests. The limit is never exceeded while the authority is consistent. If the authority fails over and loses recent grants, it can grant those units twice, so contractual quotas keep the authority in a database, or accept and report that bound.

> [!CAUTION]
> Breaks when: users are on another continent. A London request to a Redis in Virginia pays about 80 ms of round trip for a command that takes 0.1 ms. Run Redis in each region.

## 9. v7: Two regions

![Redis for a chat product in two regions](assets/redis-as-a-distributed-system/00-final-architecture.svg)

```text
in-zone round trip          0.1 to 0.3 ms
cross-zone round trip       about 0.5 to 1 ms
US east to EU west          about 70 to 90 ms
one page, 3 Redis calls     0.6 ms in region, about 250 ms across the Atlantic
```

Each user has a home region chosen by `user_id` or tenant, and the app tier sends that user's traffic there. Each region runs its own `chat-cache` and `chat-state` clusters. The database is the source of truth across regions; Redis in each region holds data derived from it or state that can be lost.

A change data capture (CDC) consumer reads the database's change log in each region and deletes the cache keys for changed rows. That covers writes made in the other region, which the local app never sees. Uber's CacheFront invalidates its Redis cache from the MySQL change stream in the same way ([Uber: How Uber serves over 40 million reads per second using an integrated cache](https://www.uber.com/en-US/blog/how-uber-serves-over-40-million-reads-per-second-using-an-integrated-cache/)).

Redis OSS and Valkey have no multi-region write replication. The options:

| Option | Writes | Conflicts | Use for |
|---|---|---|---|
| Independent regional clusters, database as truth, CDC invalidation | each region, for its own copy | none: Redis is derived | caches (the default) |
| Home-region routing | only in the user's home region | none | sessions, per-user limits |
| One-way cross-region replica (a replica over the WAN, ElastiCache Global Datastore) | one region | none; promoting the far side loses its lag | warm standby for a region failover |
| Active-Active with CRDTs (Redis Enterprise, Redis Cloud, Azure Managed Redis) | every region | merged per type: counters add, strings last-write-wins, sets keep adds | counters and sessions written in any region |

CRDT merges keep every region converging, but they cannot enforce an invariant across regions. Two regions can each accept the last unit of a global quota, or both create the same username. Keep those checks in a database with consensus.

When a region fails, its users move to the other region. Their cache entries are cold there, so throttle the database or warm the hottest keys first. Their sessions exist only in the failed region, so they log in again unless sessions are also written to the database. Their send limits start from zero, which is acceptable for overload protection. Multi-region failover in general is in [Multi-Region and Disaster Recovery](../../05-scaling-data/03-multi-region-and-disaster-recovery.md).

## 10. Incidents

Signals to export:

| Signal | Source | Alert when |
|---|---|---|
| Command latency p99 per command | client metrics; `LATENCY DOCTOR`; `SLOWLOG` | p99 over 2 ms for 5 min |
| Ops/s and CPU per shard | `INFO stats`, host metrics | one shard over 70% CPU, or 3× the median shard |
| `used_memory` vs `maxmemory`, `mem_fragmentation_ratio` | `INFO memory` | over 80%; fragmentation over 1.5 |
| `evicted_keys` | `INFO stats` | any eviction on a state cluster |
| Replication lag (primary offset minus replica offset) | `INFO replication` | over 1 MB or 2 s |
| `sync_full`, `sync_partial_err` | `INFO stats` | any full sync outside a deploy |
| `latest_fork_usec`, `rdb_last_bgsave_status`, `aof_last_bgrewrite_status` | `INFO persistence`, `INFO stats` | fork over 200 ms; any failed save |
| `cluster_state`, `cluster_slots_ok` | `CLUSTER INFO` | state not `ok`; slots_ok below 16384 |
| `connected_clients`, `rejected_connections` | `INFO clients`, `INFO stats` | near `maxclients`; any rejection |
| Client errors: timeouts, `MOVED` loops, `OOM`, `READONLY`, `CLUSTERDOWN` | client metrics | any sustained rate |

Read the symptom, guess the cause, then open the answer.

### Postgres saturates seconds after a Redis restart

Cache hit rate drops to 0 and database CPU reaches 100%.

<details><summary>Cause and fix</summary>The only Redis node restarted empty and every request missed at once. Keep a replica to fail over to (v1, v2), and protect the database with request coalescing and rate-limited refills (v0 and the caching note).</details>

### Replicas repeat full syncs and never catch up

`sync_full` climbs every few minutes; the replica's link goes up and down.

<details><summary>Cause and fix</summary>The snapshot takes longer than the replica output buffer allows, so the primary drops the replica and it starts over. Or the backlog is the 1 MB default and every short disconnect needs a full sync. Raise `client-output-buffer-limit replica`, size `repl-backlog-size` for the longest disconnect, or use dual-channel replication (v1).</details>

### Every replica is empty after the primary restarted

Key count goes to 0 on all nodes at the same second.

<details><summary>Cause and fix</summary>The primary had persistence off and a supervisor restarted it; the replicas synced to its empty dataset. Do not auto-restart a primary without persistence; let failover promote a replica (v1).</details>

### p99 latency spikes on one shard every few minutes

Spikes match `latest_fork_usec` and AOF rewrites or RDB saves.

<details><summary>Cause and fix</summary>Each fork pauses the main thread about 10 to 15 ms per GB, and copy-on-write adds memory pressure. Keep primaries small, disable transparent huge pages, and move persistence to replicas (v1).</details>

### Writes acknowledged during an outage are missing afterwards

Users report saved changes lost; the logs show a failover in that minute.

<details><summary>Cause and fix</summary>The old primary was isolated with some clients and kept accepting writes (under Sentinel until the partition healed, under Cluster until `cluster-node-timeout` passed), then rejoined as a replica and dropped them. Set `min-replicas-to-write 1` and `min-replicas-max-lag 10`, and keep records that must survive in a database (v2, v4).</details>

### Users are logged out after a cache memory alert

Session misses spike together with `evicted_keys`.

<details><summary>Cause and fix</summary>Sessions shared an instance with the cache, and `allkeys-lru` evicted them. Move sessions to a separate deployment with `noeviction` and TTLs on every key (v2).</details>

### `CROSSSLOT` errors after moving to Cluster

Scripts and `MULTI` blocks that worked on one node fail.

<details><summary>Cause and fix</summary>The keys in one command hash to different slots. Add a hash tag to the keys that must be updated together, and pass every key through `KEYS` in scripts (v3).</details>

### Timeouts on two shards during a resharding

Latency rises on the source and the target; `ASK` replies and `TRYAGAIN` errors appear.

<details><summary>Cause and fix</summary>`MIGRATE` of a large key blocks both nodes until it finishes, and multi-key commands fail while their keys are split. Split big keys before resharding, move slots in small batches at quiet hours, or use atomic slot migration (v3, v5).</details>

### The whole cluster rejects commands after one shard is lost

`cluster_state:fail`, `CLUSTERDOWN` on every node, `cluster_slots_ok` below 16384.

<details><summary>Cause and fix</summary>A primary and all its replicas were down, often because they shared a zone, so some slots had no owner, and `cluster-require-full-coverage yes` stopped every slot. Place replicas in other zones, and set full coverage to `no` if partial service is better than none (v4).</details>

### One shard at 100% CPU while the others idle

Ops/s on that shard is several times the median; one key dominates `--hotkeys`.

<details><summary>Cause and fix</summary>A hot key, or a hash tag that groups too much into one slot. Add a local cache or copies for reads, and sharded counters or batching for writes (v5).</details>

### Every command on a shard returns `BUSY`

The shard stops answering for seconds; the slow log shows `EVALSHA` or `FCALL`.

<details><summary>Cause and fix</summary>A script looped over a large collection and passed `busy-reply-threshold`. Bound every script, test with production-sized data, and use `SCRIPT KILL` if it has not written yet (v0).</details>

### Connections spike to `maxclients` after a failover

`rejected_connections` rises, and the new primary's CPU is busy with connection setup.

<details><summary>Cause and fix</summary>Every app process reconnected at the same moment with an unbounded pool. Cap pools per node, add jittered backoff to reconnects, and consider a proxy to bound connections (v3).</details>

## 11. Interview Use

Bring this note in when a design uses Redis for anything a user would notice losing: sessions, rate limits, locks, counters, leaderboards, or a cache in front of a database that cannot take the miss traffic.

| The interviewer asks | Good answer | Staff answer adds |
|---|---|---|
| "How does Redis Cluster shard?" | Hash slots | CRC16 mod 16,384; clients cache the slot map; `MOVED` and `ASK`; hash tags for atomic groups; a hot key still sits on one primary |
| "What happens when a primary dies?" | A replica is promoted | Majority of primaries vote after `cluster-node-timeout`; writes in that window are lost; `min-replicas-to-write` bounds it; `WAIT` is not consensus |
| "Sentinel or Cluster?" | Cluster for scale | Sentinel when one primary holds the data; `quorum` detects, a majority of Sentinels authorizes; Cluster needs no Sentinels |
| "Can Redis be the database here?" | Yes, with AOF | Only if the RPO and the failover loss window are accepted; otherwise the database is the record and Redis a copy, or MemoryDB |
| "One key gets 500K req/s." | Add replicas | Local cache with client tracking or copies for reads; sharded counters or batching for writes; say what becomes approximate |
| "Use a Redis lock for this?" | `SET NX PX` with a token | Fine for efficiency; for correctness, fencing tokens from a consensus store, checked by the storage; the Redlock debate |
| "Two regions?" | Replicate Redis | Regional clusters, home-region routing, CDC invalidation, database as truth; CRDT Active-Active only for mergeable types |

| Problem | What this note supplies |
|---|---|
| [Distributed Rate Limiter](../../10-problems/01-distributed-rate-limiter.md) | Lua check-and-decrement, hash tags per user, hot global limits, quota leases |
| [Read-Heavy Feeds](../../10-problems/02-read-heavy-feeds.md) | Cache-aside, hot keys, big lists |
| [Realtime Messaging](../../10-problems/03-realtime-messaging.md) | Sharded Pub/Sub, sessions, presence keys with TTLs |
| [Ride Matching](../../10-problems/04-ride-matching.md) | Geo sets per cell, hot cells, regional clusters |
| [Scarce Resource Reservation](../../10-problems/07-scarce-resource-reservation.md) | Why a Redis counter is not the inventory record; fencing |

Mistakes that cost points:

- Calling Redis "distributed" without naming sharding, replication, and the failover loss window.
- Reading rate-limit counters or locks from replicas.
- Putting sessions and cache in one instance with an eviction policy.
- Using hash tags so broadly that one slot holds a whole tenant or the whole product.
- A Redis lock guarding money with no fencing token.
- Redis lists or Pub/Sub used as a durable event log.

## 12. Cheat card

```text
v0 one node      cache-aside: GET, miss → DB → SET EX; write DB then DEL      → restart = empty
                 single thread: INCR, SET NX, MULTI, Lua atomic; BUSY after 5 s
v1 replica       async stream; replid + offset; PSYNC → CONTINUE or FULLRESYNC  → no auto promote
                 backlog = bytes/s × outage (default 1 MB); fork ≈ 10-15 ms/GB
                 persistence off + auto-restart wipes replicas; WAIT ≠ consensus
v2 Sentinel      ≥3 in 3 zones; quorum detects, majority authorizes             → one primary too small
                 min-replicas-to-write 1 / max-lag 10 bounds split-brain loss
                 cache (allkeys-lru, no persistence) ≠ state (noeviction, AOF)
v3 Cluster       slot = CRC16(key) mod 16384; {tag} hashes only the tag         → who promotes?
                 MOVED = update map; ASK = ASKING + one request; TRYAGAIN
                 bus = port+10000; 2 KB slot bitmap per ping; READONLY for replicas
v4 failover      node-timeout 15 s → PFAIL → majority → FAIL                     → one key > one shard
                 replica delay 500 ms + rand + rank × 1 s; majority of primaries vote
                 lost-write window ≈ node-timeout; no zone with ≥ half the primaries
v5 hot/big keys  reads: L1 + CLIENT TRACKING, copies; writes: shard counter, batch → needs correctness
                 values < 10 KB, collections < 10K; UNLINK; SCAN family
v6 locks/quota   SET NX PX + token, compare-and-delete; fencing from etcd/ZK/DB  → other continent
                 Redlock: no fencing token, not for correctness; leases for exact high-rate quotas
v7 two regions   home region; regional clusters; DB is truth; CDC → DEL
                 CRDT Active-Active merges types, cannot enforce invariants
```

## 13. Related Notes

- [Redis Internals](10-redis-internals.md): data-type encodings, command costs, expiry and eviction algorithms, memory layout.
- [Caching and Read Scaling](../../07-read-path/01-caching-and-read-scaling.md): cache patterns, invalidation, stampede protection, hot keys at the cache layer.
- [Replication](../../05-scaling-data/01-replication.md): leader-follower replication, ack positions, and failover in general.
- [Partitioning and Sharding](../../05-scaling-data/02-partitioning-and-sharding.md): hash vs range partitioning, consistent hashing, resharding.
- [Multi-Region and Disaster Recovery](../../05-scaling-data/03-multi-region-and-disaster-recovery.md): home regions, RPO and RTO, region failover.
- [Consensus, Leases, and Fencing](../../06-consistency/05-consensus-leases-and-fencing.md): why a lock needs consensus and fencing tokens.
- [Messaging and Streams](../../08-async/01-messaging-and-streams.md): when a durable log replaces Redis lists, Streams, or Pub/Sub.
- [WebSockets and Server-Sent Events](../../01-request-path/03-websockets-and-sse.md): Redis Pub/Sub as the bus between realtime servers.
- [Distributed Rate Limiter](../../10-problems/01-distributed-rate-limiter.md): the full limiter design built on v0 and v6.
- Redis docs: [Cluster specification](https://redis.io/docs/latest/operate/oss_and_stack/reference/cluster-spec/), [Replication](https://redis.io/docs/latest/operate/oss_and_stack/management/replication/), [Sentinel](https://redis.io/docs/latest/operate/oss_and_stack/management/sentinel/), [Persistence](https://redis.io/docs/latest/operate/oss_and_stack/management/persistence/), [Client-side caching](https://redis.io/docs/latest/develop/reference/client-side-caching/), [Latency](https://redis.io/docs/latest/operate/oss_and_stack/management/optimization/latency/).
