# Redis in a System Design

## 1. Naming the role Redis plays

Notes 1 to 8 kept returning to one question: what happens when this key is lost? Eviction ([note 4](04-expiry-and-eviction.md#34-choosing-what-may-disappear)), persistence ([note 5](05-persistence-rdb-and-aof.md#4-choosing-persistence-for-each-instance)), and failover ([note 7](07-replication-and-failover.md#3-what-asynchronous-replication-loses)) each lose data under different conditions, and the right setting depends on what the lost data costs. In a design, answer that question once per kind of data by naming the **role** Redis plays for it:

| Role | Source of truth | When Redis loses the data | The quiz game's example |
|---|---|---|---|
| Cache | The database or a service | One slower read; protect the database from a flood of misses | `profile:42` |
| Derived view | An event log or the database | Rebuild from the source; serve stale or empty meanwhile | The leaderboard, if each scored round is first recorded in the database |
| Ephemeral state | Redis itself | A product decision: users log in again, presence resets | `session:9f2c` |
| Rate-limit ledger | Redis itself | Quotas reset; choose to fail open or fail closed | `rl:player:42:1005` |
| Coordination | Usually another system | Two holders at once; the protected resource must check | A lock on a rebuild job |

The role sets everything else. A cache goes on an `allkeys-lfu` instance with no persistence. Ephemeral state goes on a `noeviction` instance with AOF and replicas. A derived view needs a rebuild path. Coordination that protects correctness needs fencing (section 4). A design that says "we put it in Redis" without the role leaves every one of those choices unmade.

## 2. Caching a database read

The most common role is a cache in front of a database. In **cache-aside**, the app server reads Redis first and the database on a miss:

```text
read     GET profile:42 → miss → SELECT … FROM players WHERE id = 42 → SET profile:42 <json> EX 600+jitter
write    UPDATE players … WHERE id = 42 → commit → DEL profile:42
```

Deleting the key after the commit, instead of writing the new value, avoids writing a value computed from a transaction that later rolls back, and the next read loads the committed row. The pattern still has a race: a reader that loaded the old row before the update can write it back after the `DEL`, so the stale value survives until its TTL. The TTL is what bounds staleness, so keep it as short as the database can afford.

A hot key that expires sends every concurrent reader to the database at once. Spread TTLs with jitter ([note 4](04-expiry-and-eviction.md#23-keys-that-expire-together)), and let one request per process rebuild a missing key while the others wait for it. [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md) covers the race, stampede protection, negative caching, and invalidation from the database's change log in full.

## 3. Rate limiting

The fixed-window counter from [note 1](01-keys-values-and-commands.md#4-strings-cached-profiles-and-counters) allows a burst at the window boundary. A player can send 10 answers at 10:05:59 and 10 more at 10:06:00, 20 answers in two seconds under a limit of 10 per minute. A **token bucket** removes the boundary: each player has a bucket of up to 10 tokens that refills at 10 per minute, and each answer spends one.

The bucket needs a read, a calculation, and a write as one unit, so it runs as a script ([note 2](02-command-execution.md#33-lua-scripts)):

```lua
-- KEYS[1] = bucket hash; ARGV[1] = capacity, ARGV[2] = refill per second, ARGV[3] = cost
local cap, rate, cost = tonumber(ARGV[1]), tonumber(ARGV[2]), tonumber(ARGV[3])
local t = redis.call('TIME')                                   -- the server's clock, not the app's
local now = tonumber(t[1]) + tonumber(t[2]) / 1e6
local b = redis.call('HMGET', KEYS[1], 'tokens', 'ts')
local tokens = math.min(cap, (tonumber(b[1]) or cap) + (now - (tonumber(b[2]) or now)) * rate)
local allowed = tokens >= cost
if allowed then tokens = tokens - cost end
redis.call('HSET', KEYS[1], 'tokens', tokens, 'ts', now)
redis.call('EXPIRE', KEYS[1], math.ceil(cap / rate) * 2)        -- an idle bucket deletes itself
return allowed and 1 or 0
```

```text
EVALSHA <sha> 1 tb:{player:42} 10 0.1667 1     → 1 allowed, 0 rejected
```

The bucket stores two fields instead of one counter, and it uses the server's clock, so app servers with skewed clocks cannot refill it early. One player's bucket is one key, so in a cluster each player's limit lives on one shard and the load spreads across all of them.

A limit shared by everyone, such as 50,000 match creations per second across the whole game, is one key on one primary, and every check goes through it. Gateways can take quota in batches instead: each takes 1,000 units with one atomic decrement and spends them locally, so the shared key sees one call per 1,000 requests. [Distributed Rate Limiter](../10-problems/01-distributed-rate-limiter.md) designs the full limiter, including the other algorithms, multi-region limits, and what to do when Redis is unreachable.

## 4. Locks and leases

### 4.1 A lock on one primary

Every second, one worker rebuilds the global top 10 from the regional boards ([note 8](08-redis-cluster.md#61-hot-keys)). If every worker did it, the work would run dozens of times a second. A lock lets one worker run it:

```text
SET lock:top10 <random token> NX PX 5000     → OK: this worker holds the lock for 5 seconds
                                               (nil): another worker holds it
```

```lua
-- release only your own lock
if redis.call('GET', KEYS[1]) == ARGV[1] then return redis.call('DEL', KEYS[1]) end
return 0
```

`NX` makes the acquisition atomic ([note 1](01-keys-values-and-commands.md#4-strings-cached-profiles-and-counters)). The expiry, called a **lease**, frees the lock if the holder crashes. The random token stops a worker from deleting a lock that expired and was taken by another worker. Two failures remain:

- A failover can lose the lock. The primary acknowledges the `SET` and dies before replicating it, and the promoted replica has no lock, so a second worker acquires it ([note 7](07-replication-and-failover.md#3-what-asynchronous-replication-loses)).
- A pause can outlast the lease. The holder stops for longer than 5 seconds (a garbage-collection pause, a VM migration, a slow disk), the lease expires, a second worker acquires the lock, and the first worker resumes believing it still holds it.

For the top-10 rebuild, either failure means the work runs twice for a moment, which costs nothing.

### 4.2 Fencing tokens

Now suppose the lock guards something that must happen once: paying out the prize pool of a tournament. Two holders would pay twice. The fix has to work at the resource being protected, because the client cannot know that its lease has expired:

![A paused lock holder's late write rejected by its fencing token](assets/redis-in-a-system-design/01-fencing-token.svg)

With each grant, the lock service hands out a **fencing token**, a number that increases with every grant. The client sends the token with every write, and the payment service rejects any token lower than the highest it has seen. Worker 1 pauses holding token 33, worker 2 acquires the lock with token 34 and pays, and when worker 1 wakes and sends its payment with 33, the service rejects it.

The token must never go backwards. A Redis `INCR` can, because a failover can lose the last increments and hand out the same number twice. Take tokens from a store that commits through consensus, such as an etcd revision, a ZooKeeper transaction ID, or a database sequence ([Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md)).

### 4.3 Redlock

**Redlock** acquires the same lock on a majority of five independent Redis primaries within less than the lease time. Martin Kleppmann argued that its safety depends on bounded pauses, network delays, and clock drift, and that it produces no fencing token, so it is not safe when a lock protects correctness ([How to do distributed locking](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html)). Salvatore Sanfilippo replied that the timing assumptions hold in practice ([Is Redlock safe?](http://antirez.com/news/101)). In a design, split locks by what happens when two holders overlap:

| Lock purpose | If two holders overlap | Use |
|---|---|---|
| Efficiency: one worker rebuilds a view, one sends a digest email | Duplicate work | A single-primary Redis lock |
| Correctness: pay out a prize, decrement stock, write a ledger | Wrong data | A database transaction, or a consensus store with fencing tokens checked by the resource |

## 5. Two regions

The game launches in Europe and the US. A London player using a Redis server in Virginia pays a transatlantic round trip on every command:

```text
round trip inside a zone          0.1 to 0.3 ms
US east to EU west                about 70 to 90 ms
one answer: HGET + INCR + reply   under 1 ms in-region; about 160 ms across the Atlantic
```

Each region therefore runs its own Redis, and each player has a **home region**, chosen at signup, that serves their sessions and rate limits:

![Two regions, each with its own Redis clusters, sharing a database](assets/redis-in-a-system-design/02-two-regions.svg)

The database is the source of truth across regions, replicated by the database's own mechanism ([Multi-Region and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md)). Each region's profile cache is filled from its local database copy. A change data capture consumer in each region reads the database's change log and deletes the cache keys for changed rows, so an edit made in the US also clears the stale profile in Europe.

Redis OSS and Valkey have no built-in replication with writes in several regions. The options:

| Option | Where writes go | Conflicts | Fits |
|---|---|---|---|
| Independent regional clusters, database as truth, invalidation from the change log | Each region, for its own copy | None: Redis holds derived data | Caches (the default) |
| Home-region routing | Only the player's home region | None | Sessions, per-player limits |
| One-way replica in another region (ElastiCache Global Datastore) | One region | None; promoting the far side loses its lag | A warm standby for a region failure |
| Active-active with CRDTs (Redis Enterprise, Redis Cloud, Azure Managed Redis) | Every region | Merged by type: counters add, sets keep adds, strings take the last write | Counters and sets written in any region |

Merging keeps every region converging, but it cannot enforce a rule that spans regions. Two regions can each accept the last unit of a global quota, or both register the same username. Keep those checks in a database that commits through consensus.

When a region fails, its players move to the other region. Their cache entries are cold there, so throttle the database or warm the hottest keys first. Their sessions existed only in the failed region, so they log in again unless sessions are also written to the database.

## 6. Interview use

### 6.1 Seven decisions for every Redis component

When Redis enters a design, walk through the same seven decisions. Each one comes from a note in this series:

1. **Role**: cache, derived view, ephemeral state, ledger, or coordination, and where the truth lives (section 1).
2. **Type and key**: which structure, which key name, and which keys must share a hash tag ([note 1](01-keys-values-and-commands.md), [note 8](08-redis-cluster.md#3-keys-that-must-live-together-hash-tags)).
3. **Commands and their N**: what runs on the request path and how many elements each touches ([note 2](02-command-execution.md#4-one-slow-command-delays-every-client)).
4. **Memory**: keys × (100 to 150 B + key + value), encodings kept compact on purpose ([note 3](03-how-a-key-is-stored-in-memory.md)).
5. **Lifetime**: TTLs with jitter, and the eviction policy for the instance ([note 4](04-expiry-and-eviction.md)).
6. **Durability**: persistence mode, replicas, and the writes a failover can lose ([note 5](05-persistence-rdb-and-aof.md), [note 7](07-replication-and-failover.md)).
7. **Failure behavior**: what the app does while Redis is unreachable, decided in advance ([note 7](07-replication-and-failover.md#6-laying-out-the-games-deployment)).

A spoken version for the game's profile cache: "Redis is a cache in front of Postgres. Each profile is a JSON string under `profile:<id>`, read with one `GET`. About 1 million profiles at 360 bytes is 360 MB. Keys expire after 10 minutes plus jitter, on an `allkeys-lfu` instance with no persistence. If Redis is down, reads go to Postgres with a concurrency limit."

### 6.2 Design problems that use Redis

| Problem | The Redis part |
|---|---|
| [Distributed Rate Limiter](../10-problems/01-distributed-rate-limiter.md) | A token bucket per identity in one script; hash tags for multi-key rules; batch leases for shared limits; fail open or closed |
| [Read-Heavy Feeds](../10-problems/02-read-heavy-feeds.md) | Cache-aside, bounded lists per user, hot keys |
| [Realtime Messaging](../10-problems/03-realtime-messaging.md) | Sessions, presence keys with short TTLs, sharded Pub/Sub between servers |
| [Ride Matching](../10-problems/04-ride-matching.md) | Geo sets per cell, hot cells, regional clusters |
| [Scarce Resource Reservation](../10-problems/07-scarce-resource-reservation.md) | Why Redis can't be the only record of who has a seat, and how it can limit traffic |

### 6.3 Mistakes that cost points

- Saying "Redis is single-threaded" without naming I/O threads, background threads, and the fork child, or saying it is multi-threaded without saying commands still run one at a time.
- An O(N) command on a key whose N grows with users.
- Sizing memory as keys × value size.
- Sessions or locks on an instance that evicts.
- Calling AOF durable without naming the fsync policy and the failover gap.
- Reading rate-limit counters or locks from replicas.
- A Redis lock guarding money with no fencing token.
- A Redis list or Pub/Sub channel used as a durable event log.

## 7. The series on one page

```text
1 keys       one flat keyspace; string, hash, list, set, sorted set; SET clears TTL unless KEEPTTL
2 execution  one thread runs every command → each command atomic; sequences need MULTI or Lua
             cost = elements touched + bytes returned; pipeline to save round trips
3 memory     ~100-150 B per key + key + value; listpack while small; sorted set = skiplist + hash table
4 expiry     lazy on access + active cycle (batches of 20, ≤ 25% CPU); eviction samples into a pool of 16
             cache: allkeys-lfu; state: noeviction + alert; maxmemory ≈ half of RAM with snapshots
5 disk       RDB: fork + copy-on-write, ~10 ms/GB pause; AOF everysec: ≤ ~2 s lost on a machine crash
6 streams    consumer groups: last-delivered ID + pending list; at least once → idempotent handlers; trim
7 replicas   asynchronous; replication ID + offset; failover loses the gap; WAIT narrows it
             Sentinel: quorum detects, majority elects; min-replicas-to-write bounds split brain
8 cluster    16,384 slots by CRC16; hash tags; MOVED / ASK; primaries vote; one key = one primary
9 design     name the role; cache-aside with TTL; token bucket in Lua; fencing for correctness locks;
             a home region per user, the database as truth across regions
```

## 8. Check yourself

<details><summary>1. A design stores shopping carts only in Redis with allkeys-lru and no persistence. Which role is that, and what is wrong?</summary>Carts are ephemeral state with Redis as the source of truth, but the instance is configured as a cache: eviction can drop carts under memory pressure, and a restart loses all of them. Put carts on a noeviction instance with AOF and replicas, or store them in the database and cache them.</details>

<details><summary>2. Why does the token bucket script read the time with redis.call('TIME') instead of taking it from the app server?</summary>App servers' clocks differ. A server whose clock runs ahead would refill buckets early. One clock, the Redis server's, keeps every refill consistent.</details>

<details><summary>3. Worker 1 holds a Redis lock with a 5-second lease and pauses for 8 seconds. What protects the prize payout?</summary>Nothing in Redis. Worker 2 can acquire the lock after 5 seconds. The payment service must reject worker 1's late request by its fencing token, which must come from a store that never hands out a token twice.</details>

<details><summary>4. Two regions run active-active Redis with CRDTs. Can they enforce "at most 1,000 prizes in total"?</summary>No. Each region can accept the last prizes before the merge, and the merged counter then exceeds the limit. An invariant across regions needs a single authority, such as a database that commits through consensus.</details>

## 9. Related notes

- [Redis Keys, Values, and Commands](01-keys-values-and-commands.md), the start of this series.
- [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md): cache-aside races, stampedes, and invalidation in full.
- [Distributed Rate Limiter](../10-problems/01-distributed-rate-limiter.md): the full limiter design.
- [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md): why correctness locks need consensus and fencing.
- [Multi-Region and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md): home regions, recovery point and time objectives, region failover.
- [Messaging and Streams](../08-async/01-messaging-and-streams.md): when a durable log replaces Redis.

Sources: Redis docs on [distributed locks](https://redis.io/docs/latest/develop/clients/patterns/distributed-locks/) and [Lua scripting](https://redis.io/docs/latest/develop/programmability/eval-intro/); Martin Kleppmann, [How to do distributed locking](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html); Salvatore Sanfilippo, [Is Redlock safe?](http://antirez.com/news/101).
