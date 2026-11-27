# Redis Expiry and Eviction

## 1. Two ways a key leaves memory

[Note 3](03-how-a-key-is-stored-in-memory.md) sized the quiz game's data at about 1.5 GB. That number holds only if old keys leave. Rate-limit counters for past minutes, profiles cached an hour ago, and sessions of players who logged off all have to go, or memory grows until the host runs out.

Redis removes keys in two independent ways:

- **Expiry** removes a key when its deadline passes. The application chose the deadline with `EXPIRE` or `SET ... EX`, so expiry carries out a decision the design already made.
- **Eviction** removes keys when memory reaches a limit. Redis chooses which keys go, guided by a policy. Any key that the policy allows can disappear before its deadline, or without one.

Expiry is part of what the application asked for. Eviction is a decision about which data may vanish without warning, and most Redis incidents involving lost data come from getting that decision wrong.

## 2. Expiry: finding keys whose deadline passed

A deadline is a number in the expires table ([note 3](03-how-a-key-is-stored-in-memory.md#11-the-objects-behind-one-key)). Nothing happens when it passes. Redis has to find the key and delete it, and it does that in two ways.

### 2.1 On access

Every command that looks up a key first checks its deadline. If the deadline has passed, Redis deletes the key and the command behaves as if the key never existed: `GET` returns null and `INCR` starts from 0. This costs one extra comparison per lookup and guarantees that no client ever reads an expired value.

It does nothing for keys nobody reads again. The counter `rl:player:42:1005` is never touched after 10:06, so it would stay in memory forever if lookups were the only way to expire it. About 100,000 such counters go out of use every minute.

### 2.2 In the background

Ten times a second, Redis runs an **active expiry cycle** over the expires table. It walks the table with a cursor, so each run continues where the last one stopped, and it checks keys in batches of 20:

![The active expiry cycle checking batches of 20 keys](assets/expiry-and-eviction/01-active-expiry.svg)

After each batch, Redis looks at the share of checked keys that had expired. Above 10%, expired keys are still common in this part of the table, so it checks another batch. At 10% or below, it stops until the next tick. A run never takes more than 25 ms of each 100 ms tick, so expiry uses at most 25% of the main thread. When a run hits that limit, Redis also runs short extra cycles of up to 1 ms between event loop turns until it catches up.

The 10% rule sets how much expired data stays in memory. Redis keeps working while more than about one key in ten it samples is expired, so in a steady state up to about 10% of the keys with a TTL can be expired but not yet deleted. `INFO stats` reports the current estimate as `expired_stale_perc`.

The game expires about 1,700 counters a second (100,000 a minute), 1,700 profiles a second (1 million cached for 600 seconds), and a few dozen sessions. Spread evenly over time, that is a few hundred keys per tick, and the cycle clears them in well under its 25 ms budget.

### 2.3 Keys that expire together

The budget becomes a problem when many keys share a deadline. Suppose a warm-up job loads all 1 million profiles at 09:00 with `EX 3600`. At 10:00 every batch the cycle checks is 100% expired, so each run uses its full 25 ms, and a quarter of the main thread goes to deleting keys for as long as the backlog lasts. Every client sees the extra latency. The application sees a second effect: every profile read misses at once, and all of those reads go to the database together ([Caching and Read Scaling](../../07-read-path/01-caching-and-read-scaling.md) covers this stampede).

Both effects disappear if the deadlines are spread out. Add random jitter to every TTL, for example `EX` 3,600 plus a random 0 to 600 seconds, so a batch written together expires over ten minutes.

### 2.4 Expiry on replicas

A replica never deletes a key because its deadline passed. When the primary expires a key, it sends a `DEL` to its replicas and writes the `DEL` to its append-only file. Every copy then deletes the same key at the same point in the stream of writes, so replicas stay identical to the primary. Until the `DEL` arrives, a replica hides the expired key from reads but still holds its memory. A promoted replica starts expiring keys itself ([note 7](07-replication-and-failover.md)).

## 3. Eviction: making room at the memory limit

### 3.1 When Redis evicts

`maxmemory` sets the limit. Its default is 0, which means no limit: Redis keeps allocating until the operating system kills the process. Every production instance should set it (section 4 shows how to choose the value).

With a limit set, Redis checks memory before it runs each command. If used memory is over the limit, it evicts keys until it is back under, spending at most about 500 µs per command and continuing in a background timer if that is not enough. Memory held by replication and append-only-file buffers does not count toward the limit, so a slow replica's buffer cannot trigger eviction of data.

If the policy allows nothing to be evicted, Redis cannot make room, and every command that could add memory fails:

```text
redis.internal:6379> SET profile:42 '{...}'
(error) OOM command not allowed when used memory > 'maxmemory'.
```

Reads and deletes still work, so the instance looks healthy to a monitor that only runs `GET` and `PING`.

### 3.2 Choosing a victim by sampling

Exact least-recently-used eviction would keep every key in a list ordered by last access and move a key to the front on every read. For the game's 4.2 million keys, that is two extra pointers per key (about 67 MB) and a list update on every command.

Redis uses the 24 access bits already in each key's `robj` instead ([note 3](03-how-a-key-is-stored-in-memory.md)), and approximates by sampling:

![Eviction by sampling five keys into a pool of sixteen candidates](assets/expiry-and-eviction/02-eviction-pool.svg)

Redis picks 5 random keys (`maxmemory-samples`) and scores each by how good a victim it is, such as how long since its last access. It merges them into a pool of the 16 best candidates seen so far, which survives between rounds, so a good candidate found earlier is not forgotten. Then it evicts the best key in the pool and repeats until memory is under the limit.

The pool lets the approximation stay close to exact LRU even with only 5 samples per round. Raising `maxmemory-samples` to 10 gets closer still, at the cost of more CPU on every write that triggers eviction.

### 3.3 Recency or frequency

The 24 bits hold one of two scores, depending on the policy:

- **LRU** (least recently used) stores the time of the last access, at 1-second resolution. It evicts the key idle the longest.
- **LFU** (least frequently used) stores an 8-bit access counter and a 16-bit time in minutes. The counter grows logarithmically: each access increments it with a probability that falls as it grows, so about a million accesses are needed to reach 255. The counter drops by one for each minute the key goes unread, so a key that was popular yesterday loses its standing. New keys start at 5, so a key written a moment ago is not the first one evicted.

LRU fails on one-off scans. Suppose a nightly analytics job reads every cached profile once. Under LRU, each of those reads makes a cold profile the most recently used, and the profiles that serve real traffic are evicted to make room. Under LFU, one read raises a cold profile's counter by at most one, while the hot profiles keep counters in the hundreds, so the hot set survives. LFU suits a cache with a stable hot set. LRU suits access that shifts quickly, such as the newest content being the most read.

### 3.4 Choosing what may disappear

The **eviction policy** names which keys Redis may evict and how it scores them:

| Policy | May evict | Scores by |
|---|---|---|
| `noeviction` (default) | Nothing; writes fail with `OOM` | |
| `allkeys-lru`, `allkeys-lfu`, `allkeys-random` | Any key | Recency, frequency, or chance |
| `volatile-lru`, `volatile-lfu`, `volatile-random` | Only keys with a TTL | Recency, frequency, or chance |
| `volatile-ttl` | Only keys with a TTL | Nearest deadline first |

The choice depends on what each kind of data costs when it disappears. In the game:

| Data | Cost of losing one key early | Fits an evicting instance? |
|---|---|---|
| Profile cache | One database read | Yes: this is what eviction is for |
| Rate-limit counter | The player gets a fresh quota for the minute | Acceptable, but it weakens the limit |
| Session | The player is logged out mid-match | No |
| Today's leaderboard, if Redis is its only copy | Scores are gone | No |

The `volatile-*` policies look like a way to mix both kinds on one instance: give cache keys a TTL and leave the important keys without one. Sessions break that plan, because they need a TTL too, so `volatile-lru` evicts sessions along with profiles. A `volatile-*` policy on an instance with no TTL keys has nothing to evict and rejects writes like `noeviction`.

The reliable layout is two instances. The cache instance runs `allkeys-lfu`, and every key on it can be rebuilt. The state instance holds sessions and the leaderboard, runs `noeviction`, and has a memory alert at about 80% of `maxmemory`, so someone adds capacity before writes fail. Rate-limit counters can live on either. On the cache instance, eviction occasionally resets a quota, and on the state instance they take memory from sessions.

### 3.5 Freeing large values

Evicting or expiring a key frees its memory on the main thread. For a string or a small hash, that is one or two allocations. For a large key it is one per element: if the game kept full leaderboards for a week, each board expiring at the end of its week would free 2 million skiplist nodes, member strings, and hash entries while every client waits.

`lazyfree-lazy-eviction` and `lazyfree-lazy-expire` make Redis unlink the key at once and free its elements on a background thread, as `UNLINK` does ([note 2](02-command-execution.md)). Both are off by default in Redis 7.x and on by default in Valkey 8.0. Turn them on for any instance that holds large collections.

## 4. Setting maxmemory for the game

`maxmemory` limits `used_memory`, the bytes Redis has allocated for data and its own structures. The process uses more than that, and the host has to hold all of it. For the game's state instance with a `maxmemory` of 2 GB:

```text
maxmemory (used_memory at the limit)                       2.0 GB
allocator fragmentation, ratio ~1.2 (RSS / used_memory)    +0.4 GB
pages copied while a snapshot runs (note 5), ~30% writes   +0.6 GB
client output buffers and the replication backlog          +0.2 GB
operating system and other processes                       +0.5 GB
host RAM needed                                            ~3.7 GB  → a 4 GB host
```

Setting `maxmemory` near the host's RAM leaves no room for the other lines. The instance runs fine until a snapshot runs during heavy writes, and then the kernel kills the process. With snapshots enabled and a write-heavy workload, keep `maxmemory` at about half of host RAM. Without persistence, about three quarters is safe. [Note 5](05-persistence-rdb-and-aof.md) shows where the snapshot's extra memory comes from.

`INFO memory` reports `mem_fragmentation_ratio` (resident memory divided by `used_memory`). A ratio well above 1.5 means the allocator holds many partly empty pages, often after a large deletion. `activedefrag yes` moves live values into fuller pages in the background, using a bounded share of CPU.

## 5. Incidents

### Writes fail with OOM while reads succeed

Clients get `OOM command not allowed` on every SET and HSET. GET and PING work, and the health check stays green.

<details><summary>Cause and fix</summary>Memory reached maxmemory and the policy allows nothing to be evicted: either noeviction, or a volatile-* policy with no keys that have a TTL (section 3.4). Check used_memory against maxmemory and the policy. Add memory or shards, delete what should have expired, and add a health check that writes and an alert at 80% of maxmemory.</details>

### Players are logged out during a traffic spike

During an event, players report being sent back to the login screen. INFO stats shows evicted_keys rising.

<details><summary>Cause and fix</summary>Sessions share an instance with the profile cache under an evicting policy, so a burst of cache writes evicts sessions. A volatile-* policy does not help, because sessions have a TTL. Move sessions to an instance with noeviction (section 3.4).</details>

### Latency rises at the top of every hour

p99 latency climbs for several minutes starting at each full hour, the database's read load spikes at the same moment, and expired_keys jumps in INFO stats.

<details><summary>Cause and fix</summary>A job writes many keys at the same time with the same TTL, so they expire together. The active expiry cycle uses its full 25% of the main thread, and every read of those keys misses at once (section 2.3). Add random jitter to the TTLs.</details>

### The process is killed although maxmemory is set

The kernel log shows the OOM killer ending redis-server during a snapshot. used_memory was below maxmemory.

<details><summary>Cause and fix</summary>maxmemory limits used_memory only. Fragmentation, pages copied during the snapshot, and buffers come on top (section 4). Lower maxmemory to leave that room, or move to a larger host.</details>

## 6. Interview use

- Separate the two mechanisms: expiry carries out deadlines the design chose, and eviction decides which data may vanish when memory runs out.
- Explain expiry as lazy plus active: every lookup checks the deadline, and a background cycle samples keys and keeps the expired share near 10%. Add TTL jitter so keys written together do not expire together.
- State the policy per kind of data, with the cost of losing a key: a cache on `allkeys-lfu`, sessions and Redis-only state on `noeviction` with a memory alert, on separate instances.
- Explain why Redis samples instead of keeping an exact LRU list: no extra pointers per key and no list update per read. Mention LFU for caches that face scans.
- Size the host above `maxmemory`: fragmentation, snapshot copies, and buffers. With snapshots and heavy writes, `maxmemory` is about half of RAM.

## 7. Check yourself

<details><summary>1. The counter rl:player:42:1005 has expired and nobody reads it again. Which mechanism deletes it, and roughly when?</summary>The active expiry cycle, when its cursor reaches the key's slot in the expires table. With the expired share near 10%, that is usually within seconds to minutes. A lookup would have deleted it at once, but nothing looks it up.</details>

<details><summary>2. A batch of 20 sampled keys has 3 expired. Does the cycle check another batch?</summary>Yes. 3 of 20 is 15%, above the 10% threshold. It stops after a batch with 2 or fewer expired, or when it reaches its 25 ms budget.</details>

<details><summary>3. An instance holds only keys without a TTL and runs volatile-lru. What happens at maxmemory?</summary>No key is eligible, so Redis cannot evict anything, and writes fail with OOM as under noeviction.</details>

<details><summary>4. Why can a replica report fewer keys to clients than it holds in memory?</summary>It hides keys whose deadline has passed but does not delete them. It deletes them when the primary's DEL arrives.</details>

<details><summary>5. A nightly job reads all 1 million cached profiles once. Which policy keeps the daytime hot set in memory, and why?</summary>allkeys-lfu. Each scan read raises a cold profile's counter by at most one, while hot profiles keep high counters. Under allkeys-lru, every scanned profile becomes the most recently used, and the hot profiles are evicted first.</details>

## 8. Quick reference

```text
expiry      on access: every lookup checks the deadline
            background: 10 runs/s, batches of 20, repeat above 10% expired, ≤ 25 ms per 100 ms
            steady state: up to ~10% of TTL keys expired but present (expired_stale_perc)
            replicas: never expire on their own; the primary sends DEL
eviction    before each command when used_memory > maxmemory; ~500 µs per command, then a timer
            sample 5 keys into a pool of 16 candidates, evict the best
            LRU: last access, 1 s resolution | LFU: log counter (~1 M hits to saturate), decays 1/min, starts at 5
            noeviction (default) → OOM on writes; volatile-* with no TTL keys → same
large keys  freed on the main thread unless lazyfree-lazy-eviction / -expire (off in Redis 7.x, on in Valkey 8)
sizing      maxmemory ≈ half of RAM with snapshots and heavy writes; ~3/4 without persistence
watch       used_memory / maxmemory | evicted_keys | expired_keys | expired_stale_perc | mem_fragmentation_ratio
```

## 9. Related notes

- [Redis Memory Layout](03-how-a-key-is-stored-in-memory.md): the expires table and the access bits in each `robj`.
- [How Redis Runs Commands](02-command-execution.md): why work on the main thread delays every client.
- [Caching and Read Scaling](../../07-read-path/01-caching-and-read-scaling.md): cache stampedes and TTL jitter in a full cache design.
- [Persistence: RDB and AOF](05-persistence-rdb-and-aof.md): the snapshot memory that `maxmemory` must leave room for.

Sources: Redis 7.4 source for [`expire.c`](https://github.com/redis/redis/blob/7.4.0/src/expire.c), [`evict.c`](https://github.com/redis/redis/blob/7.4.0/src/evict.c), and [`config.c`](https://github.com/redis/redis/blob/7.4.0/src/config.c); Redis docs on [key eviction](https://redis.io/docs/latest/develop/reference/eviction/) and [EXPIRE](https://redis.io/docs/latest/commands/expire/).
