# Redis Internals

> [!NOTE]
> This note predates the Redis series in the folder above and covers the same ground in two long notes. For study, start with [Redis Keys, Values, and Commands](../01-keys-values-and-commands.md).

## 1. Interview Positioning

- How does one Redis process run 100,000 or more commands per second, and what does one slow command do to every other client?
- What do I/O threads run in parallel, and what stays on one thread?
- How is one key stored in memory, and how many bytes does it cost before the value?
- When does a hash, set, sorted set, or list switch from a listpack to a hashtable, skiplist, or quicklist?
- Why does a sorted set keep both a dict and a skiplist?
- How does a stream track entries that a consumer group delivered but nobody acknowledged?
- How is a key deleted when its TTL passes, and how is that different from eviction at `maxmemory`?
- What do RDB and AOF cost in latency and memory, and how much does a restart lose under each?
- How much memory do 50 million sessions need?
- Which commands are unsafe in a request path?

This note covers one Redis process. Cluster slots, hash tags, replication, failover, multi-region, and fleet-level patterns are in [Redis as a Distributed System](11-redis-as-a-distributed-system.md).

## 2. The Problem

A web tier needs shared per-key state on every request: a session, a rate-limit counter, a leaderboard rank. A relational database serves it like this:

```text
request budget                      50 ms p99, 5 state reads per request
indexed read, same zone             ~1 ms (network, parse, plan, buffer pool)
committed write                     1 to 5 ms (WAL fsync, row lock held until commit)
one counter row, every request      row lock serializes updates: at 1 ms per commit, ~1,000 updates/s
rank of one player in 10 M scores   SELECT COUNT(*) WHERE score > 9130 reads up to 10 M index entries
```

The counter row caps throughput, and the rank query grows with the table. An in-memory structure answers the same questions in microseconds: an `INCR` is well under a microsecond of CPU, and a skiplist finds a rank among 10 M members in a few dozen comparisons.

Keeping data in RAM as data structures creates three new limits, and section 4 handles each:

- One thread runs every command, so one slow command delays all clients.
- RAM is finite, so per-key overhead, encodings, expiry, and eviction decide what fits.
- RAM is lost on restart, so persistence decides how much a restart loses.

## 3. Alternatives

| Approach | What it gives | Why it falls short |
|---|---|---|
| A map inside each app process | ~100 ns reads, no network hop | Not shared: 50 instances hold 50 different counters. Lost on deploy. Memory is paid once per instance. |
| Relational database | Durable, indexed, transactional | Millisecond writes, hot-row lock contention, rank and top-K queries that scan |
| Memcached | Multithreaded, simple, same latency class | Strings only (plus `INCR` and CAS). No lists, sorted sets, or streams. No persistence or built-in replication. |
| Multithreaded Redis-protocol servers (Dragonfly, KeyDB) | Uses every core in one process | Separate codebases with their own compatibility gaps and operational history |

Redis keeps data in shared memory as typed structures and runs commands on one thread, so a command needs no locks and is atomic by construction.

## 4. The Mechanism

### One thread runs every command

![Command path in one Redis process](assets/redis-internals/01-command-path.svg)

The main thread runs an event loop over `epoll` or `kqueue` (see [Single-Threaded Servers](../../01-request-path/02-single-threaded-servers.md)). For each ready socket it reads bytes, parses RESP into an argument array, finds the command in the command table, checks ACL and arity, runs the command against the keyspace, and appends the reply to the client's output buffer.

Because nothing else runs between the first and last step of a command:

- `INCR`, `HINCRBY`, `ZADD`, `LMOVE` are atomic without locks.
- `MULTI`/`EXEC`, Lua scripts (`EVAL`), and functions (`FCALL`, 7.0+) run as one unit.
- `KEYS *` over 10 M keys runs for about 0.4 s (about 40 ms per million keys), and every other client waits that long.

> [!IMPORTANT]
> A Redis command is fast only when the number of elements it touches is small. A command that touches N elements blocks every client on that process for as long as N elements take.

I/O threads (`io-threads N`, Redis 6.0+) read sockets, parse requests, and write replies in parallel. The main thread still executes the commands one at a time. Redis 8.0 and Valkey 8.0 both reworked I/O threading and report large throughput gains on many-core hosts; atomicity does not change.

Other threads and processes never reorder commands. The main thread hands them work:

- bio threads: AOF `fsync`, `close()` of replaced files, and lazy free (`UNLINK`, `FLUSHALL ASYNC`, and the `lazyfree-lazy-*` options).
- A forked child: RDB snapshots, AOF rewrites, and the RDB for a replica full sync.

### Round trips and pipelining

With commands this cheap, the network dominates:

```text
10,000 GETs, one per round trip, RTT 0.2 ms     = 10,000 × 0.2 ms = 2,000 ms
10,000 GETs pipelined, 100 per batch            = 100 round trips  ≈ 20 ms
MGET with 100 keys, 100 calls                   ≈ the same 20 ms
```

Pipelining also saves server CPU: one `read()` returns many commands and one `write()` sends many replies, and syscalls are most of the server's cost for small commands. `MGET` is one atomic command; a pipeline is many commands that other clients' commands can interleave with.

### What a command costs

Time complexity is not the whole cost. Count four things:

| Cost | Example | Why it matters |
|---|---|---|
| Lookup | `GET k`, `HGET h f`, `ZSCORE z m` | Small when the key and field are bounded |
| Traversal | `LRANGE`, `SMEMBERS`, `ZRANGE`, `HGETALL` | Walks N elements on the main thread |
| Mutation | `ZADD`, `HSET`, `XADD` | Allocates and may update two structures (sorted set) |
| Output | A 5 MB reply | Builds and buffers the reply; the client output buffer grows |

Commands to keep out of request paths, and what to use instead:

| Command | Problem | Use instead |
|---|---|---|
| `KEYS pattern` | Scans the whole keyspace | `SCAN` with `MATCH` and `COUNT`, from a maintenance job |
| `HGETALL`, `SMEMBERS`, `LRANGE 0 -1` on a big key | O(N) work and an O(N) reply | `HMGET`, `HSCAN`, `SSCAN`, bounded `LRANGE` |
| `DEL` of a key with millions of elements | Freeing every element is O(N) | `UNLINK`, which frees in a bio thread |
| `FLUSHALL` | Synchronous free of everything | `FLUSHALL ASYNC` |
| `SAVE` | Writes the RDB on the main thread | `BGSAVE` |
| A script that loops over many keys | Blocks like one long command | Bounded batches; `busy-reply-threshold` (5 s) only lets you kill it |
| `SORT`, `ZUNIONSTORE`, `SINTER` on large inputs | Work scales with all inputs | Precompute, or run on a replica |

`SCAN` returns every key that exists for the whole iteration at least once, may return a key twice, and treats `COUNT` as a hint.

### The keyspace

The next limit is finding a key fast and knowing what each key costs.

![How one key is stored](assets/redis-internals/02-keyspace.svg)

Each logical database is a dict: an array of buckets, each a chain of `dictEntry` nodes. A `dictEntry` points to the key, an SDS string (length-prefixed, binary safe), and to the value, a `robj` (Redis object). The `robj` records the public type, the internal encoding, 24 bits of LRU or LFU data for eviction, a reference count, and a pointer to the payload. A key with a TTL gets a second `dictEntry` in the expires dict, which points to the same key string and holds the deadline in Unix milliseconds.

Before the payload, each key costs about 50 to 90 bytes plus the key bytes, and a TTL adds about 30 bytes. One million keys holding 10-byte values spend more memory on overhead than on data.

Two details change the number:

- Integer values 0 to 9999 share preallocated objects, except when `maxmemory` is set with an LRU or LFU policy, because those policies need a per-object access field.
- Valkey 8.0 embeds the key in the main dictionary entry and Valkey 8.1 replaces the dict with a more compact hash table, which cuts this overhead.

The dict doubles its bucket array when entries reach the bucket count. Rehashing is incremental: each dict operation moves one bucket, and a timer moves more for up to 1 ms per tick (`activerehashing yes`), so no single command pays O(N). During the rehash both arrays exist. A dict with 100 M keys has 2^27 buckets (1 GB of pointers) and allocates 2^28 (2 GB) to grow. Since 6.2, Redis delays the expand when it would push memory past `maxmemory`, and it avoids resizing while a fork child runs.

### Compact encodings for small values

Grouping many small values inside one key removes per-key overhead. Redis stores small collections as one listpack.

![Listpack bytes and a quicklist of listpacks](assets/redis-internals/03-listpack-quicklist.svg)

A listpack is one allocation: a 4-byte total size, a 2-byte element count, the entries, and an end byte `0xFF`. Each entry holds an encoding byte with its type and length, the data (small integers are stored in 1 to 9 bytes), and `backlen`, the entry's own size, so a reader can walk backwards from the tail. There are no pointers.

Listpack replaced ziplist in Redis 7.0. Ziplist entries stored the previous entry's size, so growing one entry could change the size of the next and force a rewrite of every entry after it.

Lookup in a listpack is a linear scan. With at most 128 short entries in a few KB of contiguous memory, the scan stays around a microsecond, and the memory saving is large:

```text
hash with 100 fields, 8-byte names, 10-byte values
listpack:   100 × (8 + 10 + ~4 bytes of encoding and backlen)      ≈ 2.2 KB
hashtable:  100 × (dictEntry 24 + two SDS of 16 + bucket 8 to 16)  ≈ 7 KB
```

A large list is a quicklist: a doubly linked list of nodes, each holding one listpack of at most 8 KB (`list-max-listpack-size -2`). `LPUSH` and `RPOP` change only the end nodes. `LINDEX` and `LRANGE` in the middle walk nodes.

### Encoding thresholds

![Encoding conversions and their thresholds](assets/redis-internals/04-encoding-thresholds.svg)

`OBJECT ENCODING key` shows the current form and `MEMORY USAGE key` shows the bytes. The thresholds keep each linear scan short. When a collection crosses one, Redis converts it to the large encoding in a single O(N) step.

- A hash, set, or sorted set does not convert back when it shrinks. A restart that loads an RDB file rebuilds the compact form if the value fits again.
- A list converts back to a single listpack when it shrinks to half the limit (7.2+).
- Before 7.2, small lists were always quicklists and sets had no listpack form; `OBJECT ENCODING` on 7.0 shows `quicklist` for every list.

> [!CAUTION]
> Raising `hash-max-listpack-entries` to thousands saves memory but turns every `HGET` and `HSET` on those keys into a scan of thousands of entries. Measure `usec_per_call` in `INFO commandstats` before and after.

Instagram used this trade in 2011 to map 300 M photo IDs to user IDs: it grouped IDs into hashes of about 1,000 fields (`photo_id / 1000` as the key) with the compact threshold raised to match, and reported about a quarter of the memory of one key per ID ([write-up](https://instagram-engineering.com/storing-hundreds-of-millions-of-simple-key-value-pairs-in-redis-1091ae80f74c)).

### Large encodings by type

Past the thresholds, each type uses a structure that matches its commands.

#### Strings

| Encoding | When | Note |
|---|---|---|
| `int` | The value parses as a 64-bit signed integer | `INCR` updates it in place |
| `embstr` | 44 bytes or less | Object and string in one 64-byte allocation; any write converts it to `raw` |
| `raw` | Longer, or modified by `APPEND` or `SETRANGE` | Separate SDS allocation |

A string is binary safe and holds up to 512 MB. It backs object caches (`user:v3:42`), counters (`INCRBY`), idempotency markers (`SET idem:{id} 1 NX PX 86400000`), bitmaps, and lock tokens.

- A multi-MB value blocks the main thread while it is copied into the reply, written to the AOF, and sent to replicas.
- A serialized object in one string is rewritten in full to change one field. If fields change separately, use a hash.

#### Hashes

`HSET`, `HGET`, `HINCRBY`, and `HDEL` are O(1) on a hashtable and a scan of at most 128 entries on a listpack. `HGETALL`, `HKEYS`, and `HVALS` are O(N).

Since Redis 7.4 each field can have its own TTL: `HEXPIRE`, `HPEXPIRE`, `HTTL`, `HPERSIST`. Redis 8.0 adds `HGETEX`, `HSETEX`, and `HGETDEL`. A small hash with field TTLs uses the `listpackex` encoding. Expired fields are removed on access and by the active expiry cycle. Valkey added hash field expiration in 9.0. On older versions, fields that need separate lifetimes must be separate keys.

Questions for every hash key:

```text
How many fields can it hold at p99, and who deletes them?
Does the whole hash expire, or do fields need their own TTL?
Can one tenant or one popular object make this key hot?
```

#### Lists

`LPUSH`, `RPUSH`, `LPOP`, `RPOP` are O(1). `LINDEX`, `LSET`, and `LINSERT` are O(N). `LRANGE start stop` is O(start + count).

`BLPOP` and `BLMOVE` park the client until an element arrives, so idle workers do not poll. A list queue loses a job if the worker crashes after the pop. `LMOVE ready processing` (6.2+, replacing `RPOPLPUSH`) keeps the job in a processing list until the worker removes it with `LREM`; a watchdog moves stale items back. That is the retry state a stream consumer group keeps for you.

#### Sets

A set of integers is an `intset`: a sorted array of 2-, 4-, or 8-byte integers searched by binary search. A small set of strings is a listpack (7.2+). A large set is a hashtable with no values. `SADD`, `SREM`, and `SISMEMBER` are O(1) on a hashtable. `SMEMBERS` is O(N). `SINTER` is O(N × M) in the worst case, where N is the smallest set and M the number of sets.

#### Sorted sets

![A sorted set in skiplist encoding: dict plus skiplist](assets/redis-internals/05-zset-skiplist.svg)

A large sorted set keeps two structures over the same member strings. The dict maps member to score, so `ZSCORE` is O(1) and `ZADD` finds an existing member at once. The skiplist orders members by (score, member), with ties broken by member bytes. Each link stores a span, the number of level-0 nodes it skips, so the sum of spans on a search path is the rank.

| Command | Cost | Structure used |
|---|---|---|
| `ZSCORE`, `ZMSCORE` | O(1) | dict |
| `ZADD`, `ZINCRBY`, `ZREM` | O(log N) | dict, then skiplist unlink and insert |
| `ZRANK` | O(log N) | skiplist spans |
| `ZRANGE ... LIMIT`, `ZRANGEBYSCORE` | O(log N + M) | skiplist, then walk level 0 |
| `ZREMRANGEBYSCORE` | O(log N + M) | skiplist |

Each member costs about 80 to 100 bytes plus the member string: the skiplist node with its level array, the `dictEntry`, and a bucket slot.

| Pattern | Key shape | Commands | Risk |
|---|---|---|---|
| Leaderboard | `z:rank:{game}:{day}` | `ZADD`, `ZRANGE ... REV`, `ZRANK` | One global board is one hot key |
| Delay queue | `z:due:{shard}` | `ZADD` with due time, `ZRANGE BYSCORE`, `ZREM` | Two workers claim the same item unless claim and remove are one script |
| Sliding-window rate limit | `z:rl:{user}` | `ZREMRANGEBYSCORE`, `ZADD`, `ZCARD` | One member per request: memory grows with the limit |
| Recency list | `z:seen:{user}` | `ZADD`, `ZREMRANGEBYRANK` | Unbounded unless trimmed on every write |

A sorted set is one key, so it lives on one shard and one thread. Sharding a leaderboard by region or bucket and merging top-K is in [Redis as a Distributed System](11-redis-as-a-distributed-system.md).

#### Streams

![Stream storage and consumer group state](assets/redis-internals/06-stream-consumer-group.svg)

A stream stores entries in a radix tree keyed by entry ID (`<milliseconds>-<sequence>`). Each leaf is a listpack node that holds up to 100 entries or 4 KB (`stream-node-max-entries`, `stream-node-max-bytes`). The first entry in a node is a master entry with the field names; later entries with the same fields store only their values and ID deltas. `XADD` is O(1) and `XRANGE` is O(log N + M). With `*`, the server assigns an ID from its clock and keeps IDs increasing even if the clock steps back.

A consumer group adds state inside the same key:

- `last_delivered_id`: `XREADGROUP ... >` returns entries after it and advances it.
- The pending entries list (PEL): one row per delivered, unacknowledged entry, with owner, idle time, and delivery count.
- `XACK` deletes a row. `XAUTOCLAIM` (6.2+) moves rows idle longer than a limit to another consumer and adds 1 to their delivery count.
- `XINFO GROUPS` reports pending count and, since 7.0, lag.

Delivery is at least once, so handlers must be idempotent. When the delivery count passes a limit, copy the entry to a dead-letter stream and `XACK` it.

> [!WARNING]
> `XADD` without `MAXLEN` or `MINID` grows the stream until memory runs out. Trim on every `XADD` with `MAXLEN ~ N`; the `~` lets Redis drop whole nodes only. Trimming ignores the PEL, so an unacknowledged entry can be trimmed; `XAUTOCLAIM` then returns its ID in a list of deleted IDs (7.0+).

A stream fits bounded, Redis-local work queues. For replay over days, many partitions, or retention larger than RAM, see [Messaging and Streams](../../08-async/01-messaging-and-streams.md).

#### Bitmaps, HyperLogLog, geo, and modules

| Type | Built on | Answers | Cost and limit |
|---|---|---|---|
| Bitmap | String | "Did user N do X today?" | `SETBIT` at offset 2^32 − 1 allocates 512 MB; sparse high IDs waste memory |
| HyperLogLog | String | "About how many distinct items?" | At most 12 KB per key, 0.81% standard error, no membership test |
| Geo | Sorted set with a 52-bit geohash score | "Which points are within 5 km?" | `GEOSEARCH` is O(N + log M); no routing |
| Bloom, cuckoo, count-min, top-k | Module | "Probably seen before?" | False positives. Bundled in Redis 8; Valkey ships `valkey-bloom` |
| JSON, search, time series | Module | Documents and secondary indexes | Bundled in Redis 8; a separate install elsewhere |

Pick the smallest structure that answers the question:

```text
exact membership           set
dense integer IDs, flags   bitmap
approximate distinct count HyperLogLog
radius lookup              geo
order by score, rank       sorted set
ordered work with retries  stream
```

See [Bloom Filters](../../09-specialized-structures/01-bloom-filters.md) and [Geospatial Indexing](../../09-specialized-structures/02-geospatial-indexing.md).

### Expiry and eviction

Every structure above lives in RAM. Two mechanisms delete keys to keep it bounded.

![Expiry and eviction](assets/redis-internals/07-expiry-eviction.svg)

Expiry is driven by time. `EXPIRE`, `PEXPIRE`, `EXPIREAT`, `SET ... EX`, and `GETEX` write an absolute deadline into the expires dict. A key is deleted in one of two ways:

- Lazy: every access checks the deadline first. An expired key is deleted and the command sees no key.
- Active: 10 times a second (`hz 10`), Redis tests 20 keys that have a TTL, deletes the expired ones, and repeats while more than 10% of the tested keys were expired, up to 25% of CPU time for that cycle. `active-expire-effort` (1 to 10) raises these limits.

So at most about 10% of TTL keys sit in memory past their deadline under default settings. The primary sends a `DEL` (or `UNLINK`) to replicas and the AOF when it expires a key; a replica hides expired keys from reads but never deletes them on its own.

> [!WARNING]
> `SET` without `KEEPTTL` removes an existing TTL. A cache refresh written as `SET k v` turns an expiring key into a permanent one. `INCR`, `HSET`, and `LPUSH` keep the TTL.

Eviction is driven by memory. When `used_memory` exceeds `maxmemory`, each write first evicts until memory is under the limit:

1. Sample `maxmemory-samples` keys (default 5) from each database, from all keys or only keys with a TTL depending on the policy.
2. Insert them into a pool of the 16 best candidates seen so far, ranked by idle time, LFU count, or remaining TTL.
3. Delete the best candidate and repeat.

| Policy | Evicts | Typical use |
|---|---|---|
| `noeviction` (default) | Nothing; writes get `-OOM` | Data that must not disappear silently |
| `allkeys-lru` | Least recently used, any key | General cache |
| `allkeys-lfu` | Least frequently used, any key | Cache with a stable hot set |
| `allkeys-random` | Random key | Uniform access |
| `volatile-lru`, `volatile-lfu`, `volatile-random` | Same, only keys with a TTL | Mixed instance where keys without TTL must stay |
| `volatile-ttl` | Key closest to its deadline | TTL already encodes value |

LRU and LFU are approximate. The LRU field is a 24-bit clock with 1-second resolution. The LFU field holds a 16-bit time in minutes and an 8-bit logarithmic counter: with `lfu-log-factor 10`, about a million hits saturate it at 255. The counter drops by one for every `lfu-decay-time` minutes (default 1) the key sits idle, and new keys start at 5 so they are not evicted at once. More samples bring the result closer to exact LRU and cost more CPU per write; 10 is close to exact.

> [!CAUTION]
> With a `volatile-*` policy and no keys that have a TTL, Redis has nothing to evict and rejects writes like `noeviction`.

Eviction policy is part of the data contract:

| Use | Policy |
|---|---|
| Pure cache | `allkeys-lfu` or `allkeys-lru`, TTL with jitter on every key |
| Sessions where a loss logs the user out | `noeviction`, memory alarms, TTL on every key |
| Rate-limit counters | TTL on every key; a separate instance from the cache |
| Locks and leases | Never on an instance that evicts |

Freeing a large evicted or expired value is O(N) on the main thread unless `lazyfree-lazy-eviction` and `lazyfree-lazy-expire` are on. They are off by default in Redis 7.x; Valkey 8.0 turns the `lazyfree-lazy-*` options on by default.

`maxmemory` is compared against used memory minus replication and AOF buffers, and it does not include fork copy-on-write or fragmentation. Set it well below host RAM (section 9).

### Persistence

Expiry and eviction keep memory bounded. A restart still loses everything in it. Persistence decides how much a restart loses and how long it takes. It does not cover failover: writes that never reached the promoted replica are gone, whatever the old primary wrote to disk.

#### RDB snapshots

![RDB snapshot with fork and copy-on-write](assets/redis-internals/08-fork-copy-on-write.svg)

`BGSAVE` forks. The child writes the dataset as it was at the fork into a temp file and renames it to `dump.rdb`. The parent keeps serving. Two costs:

- `fork()` copies the page table on the main thread: about 10 ms per GB of memory on modern Linux, worse on some VMs. `INFO` reports `latest_fork_usec`.
- Copy-on-write: each page the parent writes during the save is copied, so a write-heavy instance can need up to twice its memory. `INFO` reports `rdb_last_cow_size`. Transparent huge pages make each copy 2 MB instead of 4 KB; disable THP.

The default save points in Redis 7 are `save 3600 1 300 100 60 10000`: snapshot after 1 change in an hour, 100 in 5 minutes, or 10,000 in a minute. A restart loses everything since the last snapshot. With `stop-writes-on-bgsave-error yes` (the default), a failed `BGSAVE` makes Redis reject writes until a save succeeds.

#### AOF

![AOF files, rewrite, and fsync](assets/redis-internals/09-aof-multipart.svg)

With `appendonly yes`, Redis appends each write command to the AOF and replays the file at restart. Commands are logged as deterministic effects: a relative `EXPIRE` becomes `PEXPIREAT`, `SPOP` becomes `SREM`, and scripts propagate as the commands they ran (the only mode since 7.0).

`appendfsync` sets the loss bound. With `everysec` (default), a bio thread calls `fsync` once a second. If an `fsync` takes longer than 2 seconds, the main thread waits before the next write, so the loss bound stays near 2 s (`aof_delayed_fsync` counts these stalls).

The log grows with every write, so Redis rewrites it. Since 7.0 the AOF is a directory (`appenddirname`) with a manifest, one base file, and one or more incremental files. At a rewrite the parent starts a new incr file and the child writes a new base from the fork; when the child finishes, a manifest rename switches to the new set and the old files are deleted. With `aof-use-rdb-preamble yes` (default) the base is in RDB format, so loading it is fast. `auto-aof-rewrite-percentage 100` and `auto-aof-rewrite-min-size 64mb` trigger a rewrite when the AOF doubles past 64 MB.

| Mode | Restart loses | Restart time | Cost |
|---|---|---|---|
| None | Everything | Instant, empty | None |
| RDB | Changes since the last snapshot (minutes) | Fast load | Fork and copy-on-write at each save |
| AOF `everysec` | About 1 s, at most about 2 s | Base load plus replay of the incr files | Disk writes per command, rewrite forks |
| AOF `always` | Nothing acknowledged | Same as above | An `fsync` per loop turn adds disk latency to every write |
| RDB + AOF | AOF bound; Redis loads the AOF | Same as AOF | Both |

> [!WARNING]
> A primary with persistence off that restarts automatically comes back empty, and its replicas then sync the empty dataset. Either enable persistence or stop the process from restarting by itself.

## 5. Logical vs Physical

| Logical | Physical |
|---|---|
| Database 0 to 15 (`SELECT`) | One dict and one expires dict per database; Cluster mode allows only database 0 (Valkey 9.0 lifts this) |
| A key | A `dictEntry` and an SDS string, plus an expires entry if it has a TTL |
| A value of type T | A `robj` with an encoding: `int`, `embstr`, `raw`, `listpack`, `listpackex`, `quicklist`, `intset`, `hashtable`, `skiplist`, `stream` |
| A TTL | An absolute Unix time in milliseconds in the expires dict |
| A hash field TTL (7.4+) | Per-field expiry metadata inside the hash value |
| A consumer group | Cursor, PEL radix tree, and consumer list inside the stream value |
| Durable state | `dump.rdb`; `appendonlydir/` with a manifest, a base file, and incr files |
| The server | Main thread, optional I/O threads, bio threads, and a fork child during saves |

### Key design

A key name carries ownership, version, shard unit, and lifetime:

```text
<domain>:<version>:<scope>:<id>:<purpose>

user:v3:profile:42
rate:v1:{user42}:2026-05-26T10:05
cart:v2:{user42}:items
session:v1:<sha256 of token>
```

The part in `{...}` is the hash tag: in Cluster mode only it decides the slot, so keys with the same tag can be used together in one multi-key command or script. Its rules and risks are in the distributed note.

| Question | Example answer |
|---|---|
| Who owns the namespace? | The identity service owns `session:*` |
| Which schema version? | `user:v3:*` can coexist with `user:v2:*` during a migration |
| What is the TTL? | Profile cache 10 minutes plus jitter |
| What is the shard unit? | `{user42}` keeps one user's cart keys together |
| What is the maximum cardinality? | One session per device token |
| How is it deleted or migrated? | New version prefix, old keys expire |

| Smell | Problem |
|---|---|
| No version | Readers cannot tell old and new value shapes apart |
| Raw user input or raw tokens in the key | Unbounded cardinality; secrets in logs and `MONITOR` output |
| One global key for global state | One hot key on one thread |
| Tenant missing from the key | Isolation and per-tenant deletion become scans |
| No TTL on ephemeral keys | Memory grows until eviction or `-OOM` |

One object can be stored three ways:

| Layout | Read | Write | Memory |
|---|---|---|---|
| One string with serialized JSON | One `GET` | Rewrite the whole value | One key overhead |
| One hash | `HGET` of single fields | `HSET` of single fields; field TTL on 7.4+ | One key overhead; listpack while small |
| One key per field | `MGET` | `SET` per field; TTL per field on any version | Key overhead per field |

## 6. Variants and Settings

### Distributions

| Distribution | License | What differs |
|---|---|---|
| Redis 7.2 and earlier | BSD-3 | Base that Valkey forked from |
| Redis 7.4 | RSALv2 or SSPLv1 | Hash field TTL |
| Redis 8.x | RSALv2, SSPLv1, or AGPLv3 | New I/O threading; JSON, search, time series, and probabilistic types bundled; `HGETEX`, `HSETEX` |
| Valkey 8.x, 9.x | BSD-3, Linux Foundation fork of 7.2.4 (2024) | 8.0 I/O threads rework, embedded keys, lazyfree on by default; 8.1 new hash table; 9.0 hash field TTL |
| Amazon MemoryDB | Managed | Writes go to a multi-AZ transaction log before the reply, so acknowledged writes survive a node loss |
| Dragonfly, KeyDB | Own licenses | Multithreaded servers speaking the Redis protocol |

### Settings that matter

| Setting | Default | Trade-off |
|---|---|---|
| `maxmemory` | 0 (no limit) | Without it the kernel OOM killer decides. Leave room for fork, buffers, fragmentation. |
| `maxmemory-policy` | `noeviction` | Data contract; see the eviction table |
| `maxmemory-samples` | 5 | Higher is closer to exact LRU/LFU, more CPU per write |
| `lfu-log-factor`, `lfu-decay-time` | 10, 1 | How fast LFU counters grow and decay |
| `hz`, `active-expire-effort` | 10, 1 | Faster expiry and timers for more CPU |
| `io-threads` | 1 | Socket I/O on more cores; commands stay on one thread |
| `hash-max-listpack-entries` / `-value` | 128 / 64 | Memory vs O(N) scan cost; same for `zset-` and `set-max-listpack-*` |
| `set-max-intset-entries` | 512 | Integer set size before hashtable |
| `list-max-listpack-size`, `list-compress-depth` | -2 (8 KB), 0 | Node size; LZF compression of middle nodes |
| `stream-node-max-bytes`, `-entries` | 4096, 100 | Stream node size |
| `save` | `3600 1 300 100 60 10000` | Snapshot frequency vs fork frequency |
| `appendonly`, `appendfsync` | `no`, `everysec` | Loss bound vs disk latency |
| `auto-aof-rewrite-percentage`, `-min-size` | 100, 64mb | Rewrite frequency |
| `lazyfree-lazy-eviction`, `-expire`, `-server-del`, `-user-del` | `no` (Redis 7.x) | Free large values in a bio thread |
| `activedefrag` | `no` | Reclaims fragmented memory with background CPU |
| `slowlog-log-slower-than`, `slowlog-max-len` | 10000 µs, 128 | What counts as slow |
| `latency-monitor-threshold` | 0 (off) | Records latency events above N ms |
| `busy-reply-threshold` | 5000 ms | After this, other clients get `-BUSY` from a running script |
| `client-output-buffer-limit` | normal unlimited; replica 256mb 64mb 60; pubsub 32mb 8mb 60 | Disconnects slow readers before they use all memory |

## 7. Failure Modes

| Failure | Cause | Metric or alert |
|---|---|---|
| Every client's latency spikes together | One slow command: `KEYS`, `HGETALL` on a big key, `DEL` of a big key, a long script | `SLOWLOG GET`, `LATENCY LATEST`, `usec_per_call` in `INFO commandstats`, `blocked_clients` |
| Writes fail with `-OOM` | `noeviction`, or `volatile-*` with no TTL keys, at `maxmemory` | `used_memory` / `maxmemory`, `errorstat_OOM` |
| Sessions or locks disappear | They share an evicting instance with cache keys | `evicted_keys`; misses on keys that should exist |
| Memory well above live data | Expired keys not yet collected; allocator fragmentation | `expired_stale_perc`, `mem_fragmentation_ratio`, `allocator_frag_ratio` |
| Latency spike at each snapshot | `fork()` on a large RSS; THP on | `latest_fork_usec`, `rdb_last_bgsave_time_sec` |
| Process killed during a save | Copy-on-write doubles memory; `maxmemory` too close to RAM | `rdb_last_cow_size`, `aof_last_cow_size`, RSS vs host RAM |
| Writes stall for seconds | AOF `fsync` waits on a slow or shared disk | `aof_delayed_fsync`, log line "Asynchronous AOF fsync is taking too long" |
| All writes rejected after a disk error | `stop-writes-on-bgsave-error` after a failed `BGSAVE` | `rdb_last_bgsave_status:err` |
| Memory jumps as the keyspace grows | Dict rehash allocates the doubled bucket array | `used_memory_overhead` step changes |
| CPU climbs after a config change | Listpack thresholds raised; each access scans more | `usec_per_call` per command |
| Stream memory grows without limit | No `MAXLEN` or `MINID`; consumers stuck | `XLEN`, pending count and lag in `XINFO GROUPS` |
| A client is disconnected or memory spikes | Large replies or a slow Pub/Sub reader | `client_recent_max_output_buffer`, `omem` in `CLIENT LIST` |
| Restart takes minutes | Loading tens of GB from RDB or AOF | `loading_eta_seconds`; time a restart before you rely on it |
| App threads pile up when Redis is slow | Client with no timeout and unbounded retries | Client p99 and pool wait time |

Client settings that prevent the last row:

| Setting | Rule |
|---|---|
| Timeout | Shorter than the request budget, for example 50 ms for a cache read |
| Retries | Bounded, with jitter, and only for idempotent commands |
| Pools | Separate pools for request traffic, blocking commands (`BLPOP`, `XREADGROUP BLOCK`), Pub/Sub, and admin scans |
| Batching | `MGET` or pipelines of 10 to 100 commands; very large pipelines inflate buffers and tail latency |
| Fallback | A circuit breaker and a defined degraded mode: read through to the source, serve stale, fail open, or fail closed |

Diagnosis by symptom:

| Symptom | First checks |
|---|---|
| Latency spike | `SLOWLOG`, big replies, `latest_fork_usec`, `aof_delayed_fsync`, CPU saturation |
| Memory spike | New key pattern, big values (`redis-cli --bigkeys`, `--memkeys`), fragmentation, client buffers |
| Evictions | Which key prefix; expected cache churn or a misplaced session store |
| Hot key | `redis-cli --hotkeys` (needs an LFU policy); read-hot or write-hot |

## 8. What This Does Not Solve

- Durability of acknowledged writes. `everysec` loses about a second at a crash, and replication is asynchronous, so failover can drop acknowledged writes. `WAIT` and `WAITAOF` (7.2+) shrink the window but do not make a majority commit.
- Queries. Core Redis has no secondary indexes, joins, or range scans over values. Build index keys by hand or use the search module.
- A hot or big key. One key lives on one thread of one process. Neither I/O threads nor Cluster split it.
- Data larger than RAM.
- Rollback. `MULTI`/`EXEC` runs the queued commands together; a command that fails at runtime does not undo the others.
- Safe locks. A lock key with a TTL can expire while a paused client still acts on it. Downstream systems must check a fencing token ([Consensus, Leases, and Fencing](../../06-consistency/05-consensus-leases-and-fencing.md)).

Name the role Redis plays, because each role fails differently:

| Role | Source of truth | When Redis is down or loses data |
|---|---|---|
| Cache | Database, object store, service | Fail open: read through to the source, with load shedding |
| Derived view (leaderboard, counters) | Event log or database | Rebuild from the source; serve stale or empty meanwhile |
| Ephemeral state (session, presence) | Often Redis itself | Product decision: users sign in again, presence resets |
| Rate-limit ledger | Redis | Choose: fail open protects availability, fail closed protects the backend |
| Coordination (lock, lease, dedupe) | Usually another system | Fail closed, and fence the resource |

Patterns for each role (cache-aside, sessions, rate limiters, leaderboards, locks) are in [Redis as a Distributed System](11-redis-as-a-distributed-system.md) and [Caching and Read Scaling](../../07-read-path/01-caching-and-read-scaling.md).

## 9. Numbers

Memory for 50 M sessions, each a 6-field hash of about 200 bytes with a 24-hour TTL, on Redis 7.x:

```text
per key
  bucket slot                         ~12 B   (8 B per slot, load factor 0.5 to 1)
  dictEntry                            24 B
  key SDS: 3 + 40 (prefix + token digest) + 1 = 44   → 48 B (allocator size class)
  robj                                 16 B
  listpack value ~220 B                → 224 B
  expires dictEntry + bucket slot     ~36 B
  total                              ≈ 360 B

50 M × 360 B                         = 18 GB  used_memory; set maxmemory ~20 GB for growth
× 1.2 fragmentation                  ≈ 22 GB  RSS
+ copy-on-write if 30% of pages change during a save   ≈ 6.5 GB
+ client and replication buffers     ≈ 1 GB
peak RSS during a save               ≈ 30 GB → a 32 GB host leaves 2 GB for the OS;
                                       use a 48 GB host, or two shards of ~10 GB data
```

Throughput of one process (rough, hardware-dependent):

```text
main-thread time per small command        ~5 to 10 µs including read/write syscalls
one process, no pipelining                ~100 K to 200 K ops/s
pipelined batches of 16 or more           ~1 M ops/s
with I/O threads on 8 cores               several times the single-thread number (vendor benchmarks)
client-observed latency in one zone       ~0.2 to 0.5 ms, mostly network
```

| Constant | Value |
|---|---|
| Per-key overhead | 50 to 90 B plus key bytes; about 30 B more with a TTL |
| `embstr` limit | 44 B |
| Maximum string | 512 MB |
| Compact thresholds | 128 entries and 64 B (hash, sorted set, set); 512 (intset) |
| List node | 8 KB |
| Stream node | 4 KB or 100 entries |
| Skiplist | Level probability 1/4, at most 32 levels |
| HyperLogLog | 12 KB per key, 0.81% standard error |
| Bitmap | Highest offset 2^32 − 1 (512 MB) |
| Active expiry | 10 cycles/s, 20 keys per test, repeat above 10% expired, 25% CPU cap |
| Eviction | 5 samples, pool of 16 candidates |
| `fork()` | ~10 ms per GB |
| AOF `everysec` loss | ~1 s, at most ~2 s |
| `KEYS` | ~40 ms per million keys |
| Slow log threshold | 10 ms |
| Script busy threshold | 5 s |
| Keys per instance | Up to 2^32 |

## 10. Interview Use

Introduce Redis when the access pattern is by key, the working set fits in RAM, each command touches a bounded number of elements, and the role tolerates the persistence and replication model. Do not use it as the only store for money, orders, or inventory.

A spoken frame:

1. Role: "Redis holds a cache of product pages; Postgres is the source of truth."
2. Structure: "A hash per product with under 128 fields of at most 64 bytes, so it stays a listpack."
3. Commands: "`HMGET` of five fields per request; no `HGETALL`, no `KEYS`."
4. Memory: "2 M products × ~600 B ≈ 1.2 GB, `allkeys-lfu`, TTL 10 minutes with jitter."
5. Failure: "If Redis is slow, a 20 ms timeout and read-through to Postgres with load shedding."

| Prompt | Redis part |
|---|---|
| URL shortener | Cache `code → url` with TTL; database is the source of truth |
| Rate limiter | Per-identity counter or sorted-set window with TTL, one Lua script per decision, explicit fail-open or fail-closed |
| Leaderboard | Sorted set per partition, `ZRANK` in O(log N), global top-K merged from partitions |
| Presence | Keys with a short TTL refreshed by heartbeat; accept a TTL-length delay |
| Job queue | Stream with a consumer group, `MAXLEN ~`, `XAUTOCLAIM`, a dead-letter stream |
| Session store | Hash per session, `noeviction` on its own instance, AOF `everysec` |
| Seat or stock reservation | Lua decrement plus TTL holds ([Scarce Resource Reservation](../../10-problems/07-scarce-resource-reservation.md)) |

Mistakes that cost points:

- "Redis is single-threaded" with no mention of I/O threads, bio threads, or the fork child.
- An O(N) command on a key whose N grows with users.
- Sizing memory as keys × value size, without per-key overhead, fragmentation, and fork headroom.
- Calling AOF durable without naming the `fsync` policy and the replication gap.
- Putting locks or sessions on an instance that evicts.

Prompts to practice:

1. A product page cache has a 98% hit rate, but p99 spikes every 10 minutes. List the internal causes and the metric for each.
2. A session store starts evicting. What do users see, and which settings change?
3. Memory is 40% higher than the sum of `MEMORY USAGE` over all keys. Where is the rest?
4. A stream's pending count keeps growing. Which commands and metrics do you check?
5. Size an instance for 200 M keys with 30-byte keys and integer values.

## 11. Quick Reference

```text
execution   one main thread runs commands; I/O threads move bytes; bio threads fsync/close/free; fork child saves
atomic      one command, MULTI/EXEC, a Lua script or function
slow        anything O(N) on a big key; KEYS; DEL of a big key (use UNLINK); SAVE
pipeline    10,000 GETs at 0.2 ms RTT: 2 s one by one, ~20 ms in batches of 100
```

```text
type        small (compact)        large                 converts when
string      int / embstr           raw                   > 44 B or modified
hash        listpack               hashtable             > 128 fields or > 64 B
set         intset / listpack      hashtable             > 512 ints; > 128 or > 64 B
zset        listpack               skiplist + dict       > 128 members or > 64 B
list        listpack               quicklist             > 8 KB (back at half)
stream      radix tree of listpack nodes (4 KB or 100 entries each)
```

| Command | Cost |
|---|---|
| `GET`, `SET`, `INCR`, `HGET`, `HSET`, `SADD`, `SISMEMBER`, `ZSCORE` | O(1) |
| `ZADD`, `ZREM`, `ZRANK` | O(log N) |
| `ZRANGE`, `ZRANGEBYSCORE`, `XRANGE` | O(log N + M) |
| `LPUSH`, `RPOP`, `XADD` | O(1) |
| `LINDEX`, `LRANGE` deep in a list | O(N) |
| `HGETALL`, `SMEMBERS`, `KEYS`, `DEL` of a collection | O(N) |

```text
expiry      lazy on access + active 10/s (20 keys, repeat > 10%, 25% CPU)
eviction    on write above maxmemory: sample 5 per db, pool of 16, delete best
policies    noeviction | allkeys-{lru,lfu,random} | volatile-{lru,lfu,random,ttl}
trap        SET without KEEPTTL clears the TTL
```

```text
RDB         fork + copy-on-write; ~10 ms/GB fork; up to 2x memory; loses since last save
AOF         everysec: ~1 s (≤ 2 s); always: none; 7.0+ manifest + base + incr files
both        restart loads the AOF
no persist  auto-restart comes back empty and empties its replicas
```

```text
diagnose    SLOWLOG GET | LATENCY DOCTOR | INFO commandstats | INFO memory | INFO persistence
keys        OBJECT ENCODING k | MEMORY USAGE k | redis-cli --bigkeys | --memkeys | --hotkeys
memory      MEMORY DOCTOR | MEMORY STATS
```

## 12. Related Notes

- [Redis as a Distributed System](11-redis-as-a-distributed-system.md): Cluster slots and hash tags, replication and `WAIT`, failover, hot keys across shards, cache-aside, sessions, rate limiters, leaderboards, locks.
- [Single-Threaded Servers](../../01-request-path/02-single-threaded-servers.md): the event loop Redis runs.
- [Caching and Read Scaling](../../07-read-path/01-caching-and-read-scaling.md): cache patterns, stampedes, invalidation.
- [Access Patterns and Keys](../../03-data-modeling/01-access-patterns-and-keys.md): key choice in general.
- [Write-Ahead Logging and Crash Recovery](../../04-storage/02-write-ahead-logging.md) for WAL and `fsync` in a disk-first database.
- [Messaging and Streams](../../08-async/01-messaging-and-streams.md): when a log broker replaces a Redis stream.
- [Consensus, Leases, and Fencing](../../06-consistency/05-consensus-leases-and-fencing.md): why a Redis lock needs a fencing token.
- [Bloom Filters](../../09-specialized-structures/01-bloom-filters.md) and [Geospatial Indexing](../../09-specialized-structures/02-geospatial-indexing.md).

Sources:

- Redis docs: [Data types](https://redis.io/docs/latest/develop/data-types/), [OBJECT ENCODING](https://redis.io/docs/latest/commands/object-encoding/), [Memory optimization](https://redis.io/docs/latest/operate/oss_and_stack/management/optimization/memory-optimization/), [Key eviction](https://redis.io/docs/latest/develop/reference/eviction/), [EXPIRE](https://redis.io/docs/latest/commands/expire/), [Persistence](https://redis.io/docs/latest/operate/oss_and_stack/management/persistence/), [Latency diagnosis](https://redis.io/docs/latest/operate/oss_and_stack/management/optimization/latency/), [Pipelining](https://redis.io/docs/latest/develop/using-commands/pipelining/), [Streams](https://redis.io/docs/latest/develop/data-types/streams/).
- Source: [`server.h`](https://github.com/redis/redis/blob/unstable/src/server.h), [`dict.c`](https://github.com/redis/redis/blob/unstable/src/dict.c), [`listpack.c`](https://github.com/redis/redis/blob/unstable/src/listpack.c), [`quicklist.c`](https://github.com/redis/redis/blob/unstable/src/quicklist.c), [`t_zset.c`](https://github.com/redis/redis/blob/unstable/src/t_zset.c), [`t_stream.c`](https://github.com/redis/redis/blob/unstable/src/t_stream.c), [`expire.c`](https://github.com/redis/redis/blob/unstable/src/expire.c), [`evict.c`](https://github.com/redis/redis/blob/unstable/src/evict.c), [`aof.c`](https://github.com/redis/redis/blob/unstable/src/aof.c).
- [Valkey](https://valkey.io/) release notes for 8.0, 8.1, and 9.0.
