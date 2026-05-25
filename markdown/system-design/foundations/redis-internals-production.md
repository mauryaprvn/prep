# Redis Internals And Production Systems

Redis is easy to under-explain. "It is an in-memory cache" is true in the same way "Postgres stores rows" is true. It names the surface, not the system.

A stronger staff-level answer is:

> Redis is a single-threaded, in-memory data structure server whose production behavior is determined by command shape, object encodings, memory policy, persistence mode, replication lag, shard ownership, and client fallback behavior.

Use this note as a companion to [Redis As A Distributed System HLD](redis-distributed-systems-hld.md). That note is the HLD view. This one is the inside-out tutorial: what happens inside a shard, why each data type has the performance profile it has, and how production teams use Redis without accidentally turning it into a fragile database.

## Scope And Version Caveat

Redis evolves. Encoding names, thresholds, and newer data types differ by version and by Redis OSS versus Redis Stack or managed offerings. The interview-safe core is still strings, hashes, lists, sets, sorted sets, streams, bitmaps, HyperLogLog, geospatial indexes, expiration, eviction, persistence, replication, Sentinel, and Cluster.

The right habit is to speak in contracts:

| Contract | Stable idea | Version-sensitive detail |
| --- | --- | --- |
| String | Binary-safe value, counter, bitmap backing | `int`, `embstr`, `raw` encoding thresholds |
| Hash | Field-value map under one key | Compact listpack versus hashtable promotion |
| List | Ordered sequence with fast edge ops | Quicklist and listpack layout |
| Set | Unique membership | Integer compact set versus hashtable |
| Sorted set | Member uniqueness plus score order | Compact listpack versus dict plus skiplist |
| Stream | Append-only-ish log with consumer group state | Radix-tree and listpack internals |
| Persistence | Restart and recovery contract | RDB/AOF rewrite mechanics and fsync policy |
| Cluster | 16,384 slot ownership | Client, proxy, and managed-service behavior |

The unspoken truth: when a system design answer says "put it in Redis" but never names the contract, the answer is unfinished. Redis can be a cache, derived view, ephemeral state store, rate-limit ledger, stream, or coordination helper. Each role has a different failure mode.

## Journey Map

This tutorial walks the system the way a command walks Redis.

```text
client command
  -> event loop
  -> command dispatch
  -> keyspace dictionary
  -> Redis object
  -> internal encoding
  -> memory policy
  -> optional persistence
  -> optional replication
  -> optional cluster routing
  -> production pattern
```

Keep three questions in your head:

| Question | Why it matters |
| --- | --- |
| What is the access pattern? | Redis is fast when the command shape matches the data structure. |
| What is the correctness contract? | Cache, lock, session, queue, and counter do not fail the same way. |
| What happens under memory pressure, failover, or hot keys? | Production Redis failures are often design failures, not Redis failures. |

---

## Beat 1. The Product Surface Is Not The Engine

The usual Redis diagram is a box between an app and a database. That drawing hides the most important thing: Redis is not a dumb key-value blob store. It is a server that exposes data structure operations over the network.

The distinction matters. `GET user:42` and `ZRANGE leaderboard 0 10 WITHSCORES` are both Redis commands, but the first is a string lookup and the second is an ordered traversal over a sorted set. They stress different internal structures, allocate different memory, and produce different latency tails.

The staff-level framing starts here:

> Redis gives you low latency by keeping the working set in memory and by serializing each shard's command execution. It gives you useful semantics by making common data-structure mutations atomic inside that shard. It does not make bad access patterns cheap.

![Redis command execution path](./assets/redis-internals-production/01-command-path.svg)

The main event loop receives socket readiness, parses RESP frames, checks command metadata, executes the command against the in-memory keyspace, and queues replies. Background work helps with disk I/O, lazy freeing, close operations, and persistence, but logical command execution for one shard is still ordered through the main path.

That model explains both Redis's strength and its sharp edge.

| Design consequence | What it means in production |
| --- | --- |
| Single-shard command execution is serialized | A single command observes a clean before and after state. |
| Commands should be short | One huge command can delay unrelated clients on the same shard. |
| Network round trips matter | Pipelining can be as important as raw server speed. |
| Background work is not infinite | Forks, rewrites, lazy free, and replicas still consume CPU, memory, and I/O. |

This is why a good Redis design is not "Redis is O(1)." It is "the common command path is short, bounded, and avoids moving too many bytes."

---

## Beat 2. The Core Invariant: One Shard, One Ordered Mutation Stream

Inside one Redis primary, commands run in a deterministic order. If client A sends `INCR counter` and client B sends `EXPIRE counter 60`, Redis executes one before the other. That gives a powerful local invariant:

> For one key on one primary, Redis can make small state transitions atomic without a distributed transaction.

That invariant is why Redis is popular for counters, rate limiters, leaderboards, locks, queues, idempotency markers, and sessions. These use cases often need tiny atomic changes, not complex queries.

But the invariant has boundaries:

| Boundary | Practical effect |
| --- | --- |
| Same shard | Cross-slot operations in Cluster are restricted unless keys share a hash tag. |
| Main thread | Long commands, large values, or slow scripts block other work on that shard. |
| Primary-local acknowledgment | Replicas are normally asynchronous, so failover can lose recently acknowledged writes. |
| Memory resident data | Memory overhead and eviction policy are part of correctness. |

A Redis design should state the invariant out loud:

```text
For key rate:{user_id}:{minute}, Redis is allowed to be the short-window
counter because the rate-limit decision is per user, per window, and can
fail closed during Redis outage.
```

That sentence is better than "use Redis for rate limiting" because it names key shape, scope, time boundary, and failure behavior.

---

## Beat 3. The Keyspace Is A Dictionary Of Object Headers

At the top of Redis's data model is a dictionary. The key is a binary-safe string. The value is a Redis object header pointing to the actual payload.

The public command API says "hash" or "sorted set." The internal encoding may be compact for small values and expanded for large values. That is why two hashes with the same command surface can behave differently once one crosses a size threshold.

![Redis keyspace and object encodings](./assets/redis-internals-production/02-keyspace-object-encoding.svg)

The object header is small but important. Conceptually it carries:

| Field | Why it exists |
| --- | --- |
| Type | String, list, hash, set, sorted set, stream, and so on. |
| Encoding | The chosen internal representation. |
| Pointer | Where the actual payload lives. |
| LRU/LFU metadata | Used by approximate eviction policies. |
| Reference/flags metadata | Used for object lifecycle and optimization. |

The key point is promotion. Redis stores small objects compactly to save memory and improve locality. When the object grows, Redis promotes to a representation with better asymptotic behavior.

Examples:

| Public type | Compact path | Expanded path | Design implication |
| --- | --- | --- | --- |
| String | Integer or embedded string | Raw SDS allocation | Tiny counters are extremely cheap. Huge values still hurt. |
| Hash | Listpack | Hashtable | Small object maps are memory efficient. Large maps need per-field overhead. |
| Set | Integer set | Hashtable | Numeric membership can be compact. Mixed strings promote. |
| Sorted set | Listpack | Dict plus skiplist | Small leaderboards are compact. Big ranked sets pay for two indexes. |
| List | Quicklist nodes with listpacks | More quicklist nodes | Edge ops stay good; wide scans are still wide scans. |
| Stream | Radix tree plus listpack entries | More tree/listpack nodes plus group state | Consumer groups add delivery metadata. |

Production takeaway:

> The Redis memory bill is not just payload bytes. It is key bytes, object headers, allocator overhead, data structure nodes, replication buffers, client buffers, and copy-on-write during fork.

If your estimate says "10 million sessions times 1 KB equals 10 GB," it is incomplete. You still need overhead, fragmentation, replica memory, headroom, and fork headroom.

---

## Beat 4. Strings Are The Universal Primitive

Redis strings are binary-safe byte arrays. They back normal values, counters, bitmaps, and many serialized application objects.

Common production shapes:

| Shape | Example key | Command pattern | Risk |
| --- | --- | --- | --- |
| Object cache | `user:v3:42` | `GET`, `SETEX`, `MGET` | Stale data, oversized serialized blobs |
| Counter | `views:{video_id}` | `INCRBY` | Hot key on celebrity content |
| Idempotency marker | `idem:{request_id}` | `SET NX PX` | TTL too short or retry after expiry |
| Bitmap | `active:2026-05-26` | `SETBIT`, `BITCOUNT` | Large sparse offset can allocate surprising memory |
| Lock token | `lock:{resource}` | `SET token NX PX` | No fencing token, unsafe under pauses/failover |

Internally, Redis strings use SDS, a simple dynamic string representation that stores length metadata with the byte buffer. The important system-design property is binary safety: Redis does not care whether the value is UTF-8, JSON, MessagePack, a protobuf blob, or a bitmap.

The production choice is not "can Redis store this value?" It can. The choice is "will this value stay small, bounded, and cheap to move?"

Bad string smells:

| Smell | Why it hurts |
| --- | --- |
| Multi-MB values | They block command execution, replication, persistence rewrite, and network output. |
| Whole-object rewrite for tiny field change | `SET user_blob` rewrites the full blob instead of changing one field. |
| No schema version in key or value | Migrations become read-time guesswork. |
| Cache key misses tenant or auth scope | Cross-tenant or permission leaks become possible. |

Use strings for simple, bounded values. Use hashes when partial field access matters. Use streams when you need ordered event consumption. Use a real database when you need durable queries over many attributes.

---

## Beat 5. Hashes Are Object Caches With A Trap Door

A Redis hash is a field-value map under one top-level key:

```text
HSET user:42 name "Asha" plan "pro" region "iad"
HGET user:42 plan
```

Hashes are excellent for small objects when you need partial reads and writes. A profile cache, feature-flag map, per-tenant config, or per-resource metadata object is often a good fit.

The trap door is `HGETALL`. It feels harmless during development and turns dangerous when the hash grows.

| Good pattern | Why it works |
| --- | --- |
| `HGET user:42 plan` | Bounded field read. |
| `HMGET user:42 plan region status` | Bounded multi-field read. |
| `HINCRBY quota:{tenant} used 1` | Atomic field counter under one key. |
| Small hash with TTL | Efficient object-shaped cache. |

| Risky pattern | Why it fails |
| --- | --- |
| Giant hash per tenant | One key becomes a hot, unshardable object. |
| `HGETALL` in request path | Latency grows with field count and byte size. |
| User-controlled field cardinality | Memory grows without a natural cap. |
| Hash as a table replacement | No secondary indexes, no query planner, no relational constraints. |

Hash key design should answer:

```text
How many fields can this key contain at p99?
Who deletes fields?
Does the whole hash expire, or do fields need separate lifetimes?
Can this key become hot for one tenant or one celebrity object?
```

Redis does not support per-field TTL in the core hash abstraction. If fields need independent lifetimes, use separate keys, accept cleanup logic, or choose another store.

---

## Beat 6. Lists Are Edge-Optimized, Not A General Queue Platform

Redis lists are ordered sequences. Operationally, they are great at pushing and popping near the ends:

```text
LPUSH work:queue job1
BRPOP work:queue 5
```

Internally, modern Redis lists are represented as quicklists: a linked sequence of nodes, each containing a compact listpack. This gives locality inside each pack while avoiding one allocation per element.

![Redis list encoding with quicklist and listpack](./assets/redis-internals-production/03-quicklist-listpack.svg)

The design implication is simple:

| Operation shape | Fit |
| --- | --- |
| Push/pop at head or tail | Good |
| Blocking pop for simple workers | Useful |
| Keep a short recent-items list | Good |
| Scan large ranges repeatedly | Poor |
| Track ack/retry/dead-letter state | Streams or a broker fit better |

Lists are fine for simple work queues when the loss and retry semantics are acceptable. They are not Kafka. They are not a durable event log with partition assignment, replay policy, retention semantics, and consumer offsets.

A production list queue needs a recovery story. The older `BRPOPLPUSH` pattern moves a job from a ready list to a processing list so a watchdog can requeue abandoned work. That can work for small systems. For most modern Redis designs, Streams are the better native primitive because consumer groups make pending delivery state explicit.

---

## Beat 7. Sorted Sets Are Two Indexes Wearing One API

A sorted set gives you unique members ordered by score:

```text
ZADD leaderboard:daily 9130 alice
ZRANGE leaderboard:daily 0 9 REV WITHSCORES
ZRANK leaderboard:daily alice
```

For large sorted sets, Redis keeps two structures:

| Structure | Purpose |
| --- | --- |
| Dictionary | Find a member and its score quickly. |
| Skiplist | Traverse by score order and rank. |

![Redis sorted set internal model](./assets/redis-internals-production/04-zset-skiplist.svg)

That dual structure is why sorted sets are so useful. A leaderboard needs both "what is Alice's score?" and "who are the top 10?" A delay queue needs both "insert this item at due timestamp" and "give me the earliest due items."

Practical patterns:

| Pattern | Key shape | Core commands | Risk |
| --- | --- | --- | --- |
| Leaderboard | `z:rank:{game}:{day}` | `ZADD`, `ZREVRANGE`, `ZRANK` | Huge hot global board |
| Delay queue | `z:due:{shard}` | `ZADD`, `ZRANGEBYSCORE`, `ZREM` | Claim race without atomic script |
| Recency feed | `z:seen:{user}` | `ZADD`, `ZREMRANGEBYRANK` | Per-user memory growth |
| Top-K candidates | `z:candidates:{tenant}` | `ZINCRBY`, trim by rank | Write hot tenant |

Common production move: shard the leaderboard by natural partition first, then materialize global top-K periodically.

```text
z:rank:{game}:{region}:{day}
z:rank:global:{game}:{day}     # derived, not updated on every write
```

The mistake is to treat one sorted set as infinitely scalable. A single sorted set lives on one shard. If a write-heavy global ranking key gets all traffic, Cluster cannot split that one key for you.

---

## Beat 8. Streams Are Logs Plus Delivery Metadata

Redis Streams are the native answer when a list queue stops being enough. A stream stores ordered entries with IDs. Consumer groups add delivery state: which entries have been delivered, which are pending acknowledgment, and which consumer owns them.

![Redis Streams and consumer groups](./assets/redis-internals-production/05-stream-consumer-groups.svg)

The mental model:

| Concept | What it means |
| --- | --- |
| Stream entry | An ID plus field-value pairs. |
| Consumer group | A named consumption view over the stream. |
| Last delivered ID | The group's progress cursor for new messages. |
| PEL | Pending Entries List, meaning delivered but not acknowledged. |
| Claiming | Moving old pending messages to another consumer for retry. |
| Trimming | Bounding stream length or approximate length. |

Streams are useful for:

| Use case | Fit |
| --- | --- |
| Small event pipelines | Good when Redis is already in the stack and retention is bounded. |
| Async task dispatch | Good when retry and pending state are needed. |
| Audit-grade event log | Usually wrong if Redis is the only durable store. |
| High-volume multi-day replay | Kafka, Pulsar, Kinesis, or durable log systems usually fit better. |

The production trap is retention. `XADD` is easy. Forgetting to trim is also easy. Every stream design needs:

```text
retention policy
max stream length or age
dead-letter behavior
consumer idle timeout
idempotent handler
backpressure policy
observability for pending count and lag
```

Streams make retry state visible. They do not remove the need for idempotent consumers.

---

## Beat 9. Sets, Bitmaps, HyperLogLog, And Geo Are Specialized Compression Tricks

Redis has several types that are best understood as "small answers to specific questions."

| Type | Question it answers | Example | Watch out |
| --- | --- | --- | --- |
| Set | "Is this member present?" | `SISMEMBER banned:{tenant} user42` | Big sets are memory-heavy. |
| Bitmap | "Did ID N do X?" | daily active users by numeric ID | Sparse high offsets allocate memory. |
| HyperLogLog | "Approximately how many unique items?" | unique visitors per day | Approximate only, not membership. |
| Geo | "Which points are near this point?" | nearby drivers or stores | Not a full routing or geospatial engine. |
| Bloom/Cuckoo filters in Redis Stack | "Probably present?" | cache penetration defense | False positives and module dependency. |

The system-design move is to pair each with the question:

```text
Need exact membership? Set.
Need dense numeric flags? Bitmap.
Need approximate cardinality? HyperLogLog.
Need radius lookup? Geo.
Need ordered score? Sorted set.
```

Do not use a sorted set when a set is enough. Do not use a set when a HyperLogLog estimate is enough. Redis cost is mostly memory, and the cheapest correct structure usually wins.

---

## Beat 10. Command Complexity Is A Latency Budget

Redis command docs list time complexity, but production latency depends on byte volume, allocation, reply size, networking, persistence, replication, and contention with other commands.

Think in four cost buckets:

| Cost | Example | Why it matters |
| --- | --- | --- |
| Lookup cost | `GET k`, `HGET h f` | Usually small if key and field are bounded. |
| Traversal cost | `LRANGE`, `SMEMBERS`, `ZRANGE` | Moves many elements through one event loop. |
| Mutation cost | `ZADD`, `HSET`, `XADD` | Allocates memory and may update multiple structures. |
| Output cost | Returning MBs of data | Blocks reply generation and client output buffers. |

Interview phrasing:

> Redis is low latency when each command has a bounded CPU path and bounded reply size. The danger commands are the ones that hide an unbounded loop behind a friendly name.

Production rules:

| Rule | Why |
| --- | --- |
| Avoid `KEYS` in production request paths. | It scans the full keyspace. |
| Use `SCAN` carefully. | It spreads work over calls but still consumes server work. |
| Bound `LRANGE`, `ZRANGE`, `HSCAN`, and `SSCAN`. | Pagination is a correctness feature for latency. |
| Keep Lua/scripts/functions short. | They are atomic because they block other commands. |
| Prefer `MGET` or pipelining over chatty loops. | One RTT per key kills p99. |
| Separate hot, mutable, and large values. | One key can dominate the shard. |

The brutal truth: if your code fetches 10,000 IDs from Redis and then fetches 10,000 objects one at a time, Redis is not your bottleneck. Your command shape is.

---

## Beat 11. Expiration Is Not Eviction

Redis can delete a key because its TTL expired, or because memory pressure forced eviction. Those are different contracts.

![Redis expiration and eviction paths](./assets/redis-internals-production/06-expiration-eviction.svg)

Expiration is time-based. Redis stores expire times separately from the keyspace. It removes expired keys passively when they are touched and actively by sampling keys with TTLs. This avoids scanning every key every millisecond.

Eviction is memory-based. When `maxmemory` is reached, Redis applies the configured policy.

| Policy family | Meaning | Typical use |
| --- | --- | --- |
| `noeviction` | Return errors on writes after memory limit | Redis as critical state where loss is worse than failure |
| `allkeys-lru` / `allkeys-lfu` | Evict from all keys by approximate recency/frequency | General cache |
| `volatile-lru` / `volatile-lfu` | Evict only keys with TTL | Mixed keyspace where persistent keys must survive |
| `allkeys-random` / `volatile-random` | Random candidates | Simple workloads with uniform value |
| `volatile-ttl` | Prefer keys near expiry | TTL-driven caches |

Staff-level rule:

> Eviction policy is part of the data contract. If Redis stores sessions and cache entries in the same instance, the eviction policy can become a security and availability decision.

Examples:

| Use case | Safer policy |
| --- | --- |
| Pure cache | `allkeys-lfu` or `allkeys-lru` with TTLs and jitter |
| Session store where losing session logs user out | `noeviction`, capacity alarms, explicit TTL cleanup |
| Rate limiter counters | TTL on every key, separate instance or strict namespace |
| Feature flags/config cache | Local fallback plus short TTL; avoid eviction sharing with noisy keys |

Separate Redis instances or logical deployments by correctness class when possible. A cache tier and a lock/session tier should not casually share memory pressure.

---

## Beat 12. Persistence Is A Recovery Contract

Redis persistence answers: "If this process restarts, how much data can I recover, and how long will it take?"

It does not answer: "Can I never lose an acknowledged write under failover?" That is a replication and consensus question, not just a disk question.

![Redis persistence paths](./assets/redis-internals-production/07-persistence-paths.svg)

Redis has two main persistence families:

| Mode | What happens | Strength | Cost |
| --- | --- | --- | --- |
| RDB snapshot | A child process writes a point-in-time snapshot | Compact, fast restart, good backups | Can lose changes since last snapshot |
| AOF | Append write commands to append-only files | Better recovery point objective | More disk I/O, fsync tradeoffs, rewrite complexity |
| RDB + AOF | Use both | Common durable Redis mode | More operational moving parts |
| No persistence | Memory only | Best for disposable cache | Full data loss on restart |

AOF fsync policy controls the tradeoff:

| Fsync policy | Meaning | Production read |
| --- | --- | --- |
| `always` | fsync every write | Stronger local durability, higher latency |
| `everysec` | fsync roughly every second | Common compromise |
| `no` | let OS flush | Fast, weaker recovery bound |

Fork matters. RDB snapshots and AOF rewrites commonly involve forked children. The child sees a consistent memory view, while the parent keeps serving writes. Copy-on-write means changed pages must be copied, so write-heavy workloads during fork can temporarily increase memory usage.

Capacity planning should include:

```text
dataset memory
+ allocator fragmentation
+ replication backlog
+ client output buffers
+ fork copy-on-write headroom
+ failover/rewrite overhead
+ reserved OS memory
```

If Redis is just a cache, no persistence may be correct. If Redis is a session store, persistence may reduce restart pain but still needs replication and product-level behavior for lost sessions. If Redis is the only store for money, orders, or inventory, you are probably carrying a risk that Redis was not chosen to carry.

---

## Beat 13. Replication Is Asynchronous Unless You Prove Otherwise

Redis replication is leader-follower. A primary receives writes, executes them, and streams the write stream to replicas. Replicas acknowledge offsets, can serve reads if configured, and can be promoted during failover.

![Redis asynchronous replication and failover risk](./assets/redis-internals-production/08-replication-backlog-failover.svg)

The default client acknowledgment is primary-local. That means:

```text
client sees OK
primary has the write
replica may not have it yet
primary dies
replica promoted
write may disappear
```

That is acceptable for many Redis use cases. It is not acceptable for all of them.

| Workload | Replication loss impact |
| --- | --- |
| Cache entry | Usually fine; source of truth can refill. |
| Rate limiter counter | Usually tolerable if design can fail closed or absorb tiny drift. |
| Session | User may be logged out or lose recent session changes. |
| Lock | Dangerous if clients assume strong ownership. |
| Payment ledger | Not acceptable as sole source of truth. |

`WAIT` can ask Redis to wait until a number of replicas acknowledge writes, reducing the window. It is still not the same as a consensus commit with a majority log and fencing. Speak precisely.

Production read scaling with replicas also has a consistency cost:

| Pattern | Risk |
| --- | --- |
| Read from primary | Lower staleness, less read scale. |
| Read from replica | More read scale, possible stale reads. |
| Read-your-writes required | Need primary reads, session stickiness, version checks, or another design. |

Replication lag is not a metric to glance at. It is part of the correctness envelope.

---

## Beat 14. Cluster Shards The Keyspace, Not Your Mental Model

Redis Cluster partitions keys into 16,384 hash slots. A key maps to a slot. A primary owns slots. Replicas follow primaries. Clients learn the slot map and route commands directly.

![Redis Cluster hash slots and hash tags](./assets/redis-internals-production/09-cluster-slots-hash-tags.svg)

The core formula:

```text
slot = CRC16(key) % 16384
```

Hash tags let you force related keys into the same slot:

```text
cart:{user42}:items
cart:{user42}:total
cart:{user42}:coupon
```

Only the text inside `{...}` is hashed, so these keys can participate in same-slot multi-key operations.

Use hash tags for small transactional groups. Do not use them as a comfort blanket.

| Good hash tag | Bad hash tag |
| --- | --- |
| `{user42}` for one user's cart keys | `{global}` for all carts |
| `{tenant123}` for bounded tenant state | `{all}` to make cross-key ops easy |
| `{order987}` for one order workflow | `{leaderboard}` for every score |

Cluster failure modes to remember:

| Failure | What happens |
| --- | --- |
| Client slot cache stale | Server replies `MOVED` or `ASK`; client updates routing. |
| Slot resharding | Keys move; latency can spike if done carelessly. |
| Hot key | One slot and one primary get hammered. Cluster cannot split one key. |
| Cross-slot multi-key command | Rejected unless keys share a hash tag. |
| Primary failure | Replica promotion can lose writes not replicated. |

Cluster is a scaling tool for many independent keys. It is not a cure for bad cardinality, global counters, giant hashes, or one celebrity key.

---

## Beat 15. Production Redis Is Usually One Of Five Contracts

When a team says "we use Redis," ask which contract it owns.

![Production Redis usage patterns](./assets/redis-internals-production/10-production-patterns.svg)

| Contract | Redis role | Source of truth | Failure posture |
| --- | --- | --- | --- |
| Cache | Lossy derived copy | Database, object store, service API | Miss, refill, degrade, or serve stale |
| Derived view | Fast precomputed state | Event log or database | Rebuild from source if corrupt |
| Small ephemeral state | Session, presence, idempotency marker | Sometimes Redis itself | Product decision for loss |
| Atomic counter/rate limit | Short-window ledger | Redis or event log | Fail open or fail closed explicitly |
| Coordination helper | Lock, lease, dedupe gate | Usually another durable system | Requires fencing and expiry discipline |

The same Redis cluster should not casually mix contracts with different correctness. A pure cache can evict. A lock key cannot be evicted without changing coordination safety. A stream with pending work has different monitoring than a product metadata cache.

### Cache-Aside

Read path:

```text
v = redis.get(key)
if v exists:
    return v

v = db.get(id)
redis.set(key, serialize(v), ttl + jitter)
return v
```

Write path:

```text
db.update(id, patch)
redis.delete(key)
```

Production additions:

| Addition | Why |
| --- | --- |
| TTL jitter | Avoid synchronized expiry waves. |
| Singleflight/coalescing | Avoid stampede on hot miss. |
| Negative caching | Avoid repeated misses for absent IDs. |
| Versioned keys | Avoid delete races and schema migration pain. |
| Stale fallback | Keep serving if origin is briefly down, when business allows. |

### Sessions

Session keys need explicit lifetime and loss behavior:

```text
session:{token_hash} -> user_id, scopes, expiry, auth_version
```

Decide:

| Question | Why it changes the design |
| --- | --- |
| Is Redis the source of truth for sessions? | If yes, persistence and eviction policy matter. |
| Is logout/revocation strict? | Permission caches must fail closed or version-check. |
| Can users be logged out on failover? | Product may accept this, but say it. |
| Are tokens hashed in keys? | Raw tokens in Redis keys and logs are a security smell. |

### Rate Limiters

Simple fixed-window counter:

```text
key = rate:{user_id}:{epoch_minute}
count = INCR key
if count == 1:
    EXPIRE key 120
allow if count <= limit
```

Better versions use Lua/functions to make increment, TTL, and decision atomic. Sliding-window counters or token buckets reduce boundary spikes. The staff signal is not the algorithm name. It is handling hot keys, failover drift, and fail-open versus fail-closed.

| Design choice | Consequence |
| --- | --- |
| Per-user key | Scales by user cardinality. |
| Global key | Hot key risk. |
| Fail open | Protects availability, weakens abuse control. |
| Fail closed | Protects backend, can block good users. |
| Local pre-limit plus Redis global limit | Reduces Redis QPS, adds approximation. |

### Leaderboards

Sorted sets are natural for leaderboards, but one global sorted set can become a hot object.

Production design:

```text
z:rank:{game}:{region}:{day}
z:rank:{game}:global:{day}       # derived periodically
```

Use regional or bucketed boards for write scale. Materialize global top-K asynchronously. Store authoritative scoring events elsewhere if scores are important.

### Streams And Background Work

Streams are good for bounded, Redis-local async work:

```text
XADD jobs:{shard} * type email user_id 42
XREADGROUP GROUP workers c1 COUNT 10 BLOCK 5000 STREAMS jobs:{shard} >
XACK jobs:{shard} workers 1710-0
```

Production checklist:

| Item | Reason |
| --- | --- |
| Trim policy | Prevent unbounded memory. |
| Pending count alert | Detect stuck consumers. |
| Idle claim policy | Retry abandoned work. |
| Idempotent handler | At-least-once delivery can duplicate. |
| Dead-letter stream | Avoid infinite poison-message loops. |

### Locks

The common single-instance lock:

```text
SET lock:{resource} random_token NX PX 30000
```

Release only if token matches. Use a Lua script for compare-and-delete.

But a lock without a fencing token does not protect an external resource from a paused or partitioned client. For real coordination, the downstream system should reject stale owners using a monotonically increasing fencing token.

Interview sentence:

> Redis can coordinate short-lived best-effort work. For correctness-critical ownership, I need expiry, unique tokens, fencing, and a clear story for failover and process pauses.

---

## Beat 16. Client Behavior Is Part Of The System

Redis is often fast enough that client mistakes dominate.

| Client choice | Production consequence |
| --- | --- |
| One command per network round trip | Latency explodes under loops. |
| No timeout | Threads pile up during Redis stalls. |
| Infinite retry | Turns a blip into a storm. |
| No circuit breaker | App keeps hammering a sick cache. |
| Shared connection for blocking command | Blocks unrelated traffic. |
| Giant pipeline | Improves throughput but can inflate tail latency and buffers. |

Use separate clients or pools for:

| Traffic class | Why |
| --- | --- |
| Normal request path | Needs tight timeout and low latency. |
| Blocking stream/list consumers | Can wait without starving request traffic. |
| Admin scans and maintenance | Should not share p99-critical pool. |
| Pub/Sub | Dedicated long-lived behavior. |

Timeouts should be shorter than the user-facing request budget. Retries should be bounded, jittered, and aware of whether the command is idempotent.

Pipelining is a throughput tool, not a correctness tool:

```text
bad:
  for id in ids:
      redis.get("user:" + id)     # one RTT each

better:
  pipeline GET user:1, GET user:2, ...

often better:
  MGET user:1 user:2 ...
```

The best Redis client code is boring: explicit timeouts, bounded retries, bounded payloads, separate pools, and metrics per command family.

---

## Beat 17. Observability Starts With The Command, Not The Node

Redis dashboards often show CPU and memory first. That is necessary but not sufficient. You need to know which command shapes create the load.

| Signal | What it tells you |
| --- | --- |
| p50/p95/p99 command latency | Whether user-facing budget is at risk. |
| Slow log | Which commands exceeded threshold. |
| Commandstats | Which commands dominate CPU/time. |
| Keyspace hits/misses | Cache usefulness and stampede risk. |
| Evicted keys | Memory policy is actively changing data. |
| Expired keys | TTL cleanup volume. |
| Used memory and fragmentation | Capacity and allocator behavior. |
| Client output buffers | Slow clients or huge replies. |
| Replication lag | Staleness and failover risk. |
| Rejected connections / blocked clients | Saturation or bad client behavior. |
| Big keys and hot keys | Bad key design or skew. |
| Fork time and copy-on-write memory | Persistence and rewrite risk. |

Operational commands and tools to know:

| Tool | Use |
| --- | --- |
| `INFO` | Broad server, memory, replication, commandstats, keyspace metrics. |
| `SLOWLOG` | Find commands crossing latency threshold. |
| `LATENCY DOCTOR` / latency monitoring | Diagnose latency events. |
| `MEMORY USAGE` | Inspect per-key memory cost. |
| `MEMORY DOCTOR` | Coarse memory-health hints. |
| `redis-cli --bigkeys` | Sample large keys. |
| `redis-cli --hotkeys` | Find hot keys when LFU policy supports sampling. |
| `SCAN` family | Incremental keyspace inspection, not a free operation. |

Runbooks should be written by symptom:

| Symptom | First questions |
| --- | --- |
| Latency spike | Which command spiked? Big reply? Fork? AOF fsync? CPU saturation? |
| Memory spike | New key cardinality? Big values? Fragmentation? Replica/client buffers? |
| Evictions | Which namespace? Expected cache churn or correctness bug? |
| Replica lag | Network, disk, huge commands, slow replica, or backlog too small? |
| Hot key | Read hot or write hot? Can it be local-cached, sharded, or precomputed? |

If your dashboard cannot answer "which key pattern and command caused this?", it is a node dashboard, not a Redis production dashboard.

---

## Beat 18. Key Design Is The System Design

Redis key names are not cosmetic. They encode ownership, sharding, TTL policy, migration, and observability.

A production key usually needs:

```text
<domain>:<schema_version>:<scope>:<id>:<purpose>
```

Examples:

```text
user:v3:profile:42
rate:v1:{user42}:2026-05-26T10:05
cart:v2:{user42}:items
feed:v5:{user42}:home:page:0
session:v1:sha256:<token_digest>
```

Good key design answers:

| Question | Example answer |
| --- | --- |
| Who owns this namespace? | Identity service owns `session:*`. |
| What is the schema version? | `user:v3:*` can coexist with `user:v2:*`. |
| What is the TTL contract? | Profile cache 10 minutes plus jitter. |
| What is the shard unit? | `{user42}` co-locates one user's cart. |
| What is max cardinality? | At most one active session per device token. |
| How do we delete or migrate it? | Versioned keys plus async cleanup. |

Bad key design smells:

| Smell | Why it hurts |
| --- | --- |
| No version | Schema migrations become dangerous. |
| Raw user input in key | Cardinality, privacy, and injection-like naming problems. |
| Global key for global state | Hot key and single-shard limit. |
| Tenant omitted | Isolation and deletion become hard. |
| TTL missing on ephemeral keys | Memory leak. |
| Hash tag too broad | Hot slot in Cluster. |

In interviews, key design is where you prove you understand sharding and failure. In production, it is where future you either thanks you or pays interest.

---

## Beat 19. Memory Modeling Beats Hope

A Redis sizing estimate should not stop at payload.

Start with:

```text
number_of_keys
average key length
average value size
data structure overhead
ttl metadata for expiring keys
replication backlog
client buffers
allocator fragmentation
copy-on-write headroom
replica factor
growth headroom
```

Example: 50 million session keys.

| Component | Rough reasoning |
| --- | --- |
| Key bytes | Long prefixes and token digests add up. |
| Value bytes | Serialized session payload, not just user ID. |
| Object/key overhead | Dict entries, object headers, SDS headers. |
| TTL metadata | Session keys almost always expire. |
| Fragmentation | Allocator behavior under churn. |
| Replica factor | One replica roughly doubles dataset memory. |
| Fork headroom | Persistence rewrite can require extra memory. |

The design move is to reduce multiplicative waste:

| Move | Effect |
| --- | --- |
| Short but readable prefixes | Saves memory without destroying operability. |
| Store compact values | Reduces memory and network output. |
| Split hot mutable fields | Avoid whole-object rewrites. |
| Cap per-user lists | Prevents unbounded growth. |
| Use approximate structures where valid | HyperLogLog can replace huge exact sets for counts. |
| Separate workloads | Prevent cache churn from evicting sessions or locks. |

Memory is not just cost. In Redis, memory pressure becomes latency, evictions, failed writes, fork pain, and failover risk.

---

## Beat 20. A Staff-Level Design Checklist

Use this checklist whenever Redis appears in an HLD.

| Check | Staff-level answer |
| --- | --- |
| Role | Is Redis cache, derived view, small state store, stream, or coordination helper? |
| Source of truth | Can Redis lose this data? If yes, how is it rebuilt? |
| Key shape | What is the namespace, version, tenant, shard unit, and TTL? |
| Data type | Why string/hash/zset/stream/etc. instead of another type? |
| Command path | Are all request-path commands bounded in CPU and reply size? |
| Hot keys | What happens if one user, tenant, product, or celebrity object gets 100x traffic? |
| Memory | What is max cardinality, value size, overhead, and eviction policy? |
| Expiration | Who sets TTL, how is jitter applied, and what if cleanup lags? |
| Persistence | Is restart recovery needed? What RPO/RTO is acceptable? |
| Replication | Can acknowledged writes be lost on failover? Does that matter? |
| Cluster | Are multi-key operations same-slot? Are hash tags too broad? |
| Client behavior | Timeouts, retries, pooling, pipelining, and circuit breakers? |
| Degraded mode | If Redis is slow or down, fail open, fail closed, serve stale, or bypass? |
| Observability | Which metrics prove correctness, not just node health? |

The best Redis answer is calm about what Redis does not solve. It does not replace durable transactional storage. It does not split one hot key. It does not make unbounded reads safe. It does not remove the need for idempotency. It does not turn async replication into consensus.

That honesty is the difference between a senior answer and a staff answer.

---

## Beat 21. Interview Whiteboard Narrative

If you have 90 seconds, draw this:

```text
app
  -> cluster-aware Redis client
  -> slot owner primary
  -> event loop
  -> keyspace dict
  -> object encoding
  -> reply
        |
        +-> async replica
        +-> AOF/RDB depending on persistence
```

Then say:

> I use Redis when my access pattern is key-based, the working set fits in memory, commands are bounded, and the correctness contract tolerates Redis's replication and persistence model. Within one shard, Redis gives atomic data-structure operations. Across shards and failover, I need explicit design for hash tags, replication lag, lost writes, and degraded mode.

Then tie it to the prompt:

| Prompt | Redis answer |
| --- | --- |
| URL shortener | Cache `short_code -> long_url` with TTL or write-through invalidation. Source of truth remains DB. |
| Rate limiter | Per-identity counters or token buckets with TTL, Lua for atomic decision, fail-open/closed policy. |
| News feed | Cache feed pages or per-user sorted sets, but source events live elsewhere. Handle fanout and hot users. |
| Leaderboard | Sorted sets by partition, derived global top-K, authoritative score events elsewhere. |
| Presence | Short TTL heartbeats, tolerate false offline/online windows. |
| Job queue | Streams with consumer groups only if retention and throughput fit. Otherwise use a durable broker. |
| Distributed lock | `SET NX PX` only for short best-effort locks; use fencing for correctness-critical resources. |

Close with the production caveat:

> My biggest Redis risks are hot keys, big keys, unbounded commands, memory pressure, stale replica reads, and ambiguous source-of-truth ownership.

---

## Practice Prompts

1. Design a rate limiter for 50 million users and 2 million requests per second. Which keys are hot? What happens if Redis fails?
2. A product page cache has 98 percent hit rate but p99 spikes every 10 minutes. Diagnose likely causes and fixes.
3. A leaderboard has 500 million score updates per day. How do you partition writes and still serve global top 100?
4. A session store on Redis starts evicting keys. What product behavior do users see, and what architecture change prevents it?
5. A stream consumer group has growing pending entries. What metrics and commands do you inspect?
6. A Redis Cluster migration caused cross-slot errors. Explain hash tags, slot maps, and how to fix key design.
7. A lock built on Redis caused duplicate workers after failover. Explain the failure and redesign with fencing.

## Source Notes

- Redis docs: [Data types](https://redis.io/docs/latest/develop/data-types/), [OBJECT ENCODING](https://redis.io/docs/latest/commands/object-encoding/), [Pipelining](https://redis.io/docs/latest/develop/using-commands/pipelining/), [Transactions](https://redis.io/docs/latest/develop/using-commands/transactions/), [Lua scripting](https://redis.io/docs/latest/develop/programmability/eval-intro/), [Streams](https://redis.io/docs/latest/develop/data-types/streams/).
- Redis operations docs: [Persistence](https://redis.io/docs/latest/operate/oss_and_stack/management/persistence/), [Replication](https://redis.io/docs/latest/operate/oss_and_stack/management/replication/), [Sentinel](https://redis.io/docs/latest/operate/oss_and_stack/management/sentinel/), [Cluster specification](https://redis.io/docs/latest/operate/oss_and_stack/reference/cluster-spec/), [Eviction](https://redis.io/docs/latest/develop/reference/eviction/), [Latency diagnosis](https://redis.io/docs/latest/operate/oss_and_stack/management/optimization/latency/).
- Redis source map for internals: [`src/server.h`](https://github.com/redis/redis/blob/unstable/src/server.h), [`src/ae.c`](https://github.com/redis/redis/blob/unstable/src/ae.c), [`src/networking.c`](https://github.com/redis/redis/blob/unstable/src/networking.c), [`src/dict.c`](https://github.com/redis/redis/blob/unstable/src/dict.c), [`src/sds.c`](https://github.com/redis/redis/blob/unstable/src/sds.c), [`src/listpack.c`](https://github.com/redis/redis/blob/unstable/src/listpack.c), [`src/quicklist.c`](https://github.com/redis/redis/blob/unstable/src/quicklist.c), [`src/t_hash.c`](https://github.com/redis/redis/blob/unstable/src/t_hash.c), [`src/t_zset.c`](https://github.com/redis/redis/blob/unstable/src/t_zset.c), [`src/t_stream.c`](https://github.com/redis/redis/blob/unstable/src/t_stream.c).
