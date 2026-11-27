# Redis Keys, Values, and Commands

## 1. Sharing state across app servers

A quiz game runs 50 app servers behind a load balancer. The load balancer sends each request to the least busy server, so one player's requests spread across many servers. Two pieces of per-player state have to look the same from every server:

- A rate limit. A player can submit at most 10 answers per minute, which stops scripted players from flooding a match.
- A session. After login, every request carries a token, and the server has to find out which player the token belongs to.

Suppose each app server keeps a counter per player in its own memory. Player 42 sends 30 answers in one minute, and the load balancer spreads them over about 30 servers. Each server counts 1 or 2, no server reaches 10, and the limit never fires. Sessions break the same way: the server that handled the login holds the session, and the next request lands on a server that has never seen the token.

The counter has to live in one place that all 50 servers reach over the network. The game's database could hold it, but each answer would then be a committed transaction that writes a [WAL record](../02-write-ahead-logging.md) and later a data page, for a counter that is useless after 60 seconds. At a peak of 40,000 answers per second, that is 40,000 durable commits per second spent on throwaway state.

**Redis** is a server process that keeps all of its data in RAM and answers requests over TCP. An app server opens a connection (port 6379 by default), sends a command such as "add 1 to this counter", and reads back the result.

Keeping data in RAM raises two questions that later notes answer: how much data fits ([note 3](03-how-a-key-is-stored-in-memory.md) and [note 4](04-expiry-and-eviction.md)), and what survives a restart ([note 5](05-persistence-rdb-and-aof.md)). This note covers what you can store and the commands that read and change it.

## 2. Sending a command and reading the reply

### 2.1 A first session with redis-cli

`redis-cli` is the command-line client that ships with Redis. It sends each line you type as a command and prints the reply:

```text
$ redis-cli -h redis.internal -p 6379
redis.internal:6379> SET profile:42 "Asha"
OK
redis.internal:6379> GET profile:42
"Asha"
redis.internal:6379> GET profile:99
(nil)
```

A command is a name followed by its arguments. Command names are case-insensitive, and keys and values are compared byte for byte, so `Profile:42` is a different key. `GET` of a missing key returns a null reply, which `redis-cli` prints as `(nil)`.

Each section below starts with the syntax of its commands. A lowercase word is a placeholder, `[ ]` marks an optional part, `|` separates alternatives, `...` means the part can repeat, and the text after `→` is the reply.

### 2.2 What travels over the connection

Client and server exchange messages in **RESP** (the Redis serialization protocol). A client sends every command as an array of length-prefixed strings:

![The bytes of SET profile:42 Asha and its reply](assets/keys-values-and-commands/02-request-reply.svg)

The server reads exactly the number of bytes each `$n` announces, so keys and values are **binary safe**: a value can hold `\r\n`, an image, or a protobuf message. The first byte of a reply gives its type: `+` for a status such as `OK`, `-` for an error, `:` for an integer, `$` for a string (`$-1` is null), and `*` for an array.

A client library writes and parses RESP for you. In Go, `go-redis` returns the null reply as the error `redis.Nil`:

```go
name, err := rdb.Get(ctx, "profile:42").Result()
if err == redis.Nil {
	// missing key: read the database
} else if err != nil {
	// timeout or server error
}
```

> [!CAUTION]
> Code that treats every error as "missing" turns a Redis timeout into a cache miss, and during an outage every request falls through to the database. Check for `redis.Nil` separately.

## 3. Keys and value types

A Redis server holds one flat collection of keys, called the **keyspace**. There are no tables or schemas, and the colon in `profile:42` is a naming convention that Redis does not interpret. Each key holds one value, and the value has a **type**, set by the first command that creates the key. The game uses all five core types:

![The game's keys with their types and values](assets/keys-values-and-commands/03-keyspace-types.svg)

```text
TYPE key                 → string, hash, list, set, zset, or none
EXISTS key [key ...]     → how many of the keys exist
DEL key [key ...]        → how many keys were deleted
```

A write such as `HSET`, `LPUSH`, `SADD`, or `ZADD` on a missing key creates it with that type, and a collection key disappears when its last element is removed. A command of the wrong type fails and changes nothing:

```text
redis.internal:6379> LPUSH profile:42 x
(error) WRONGTYPE Operation against a key holding the wrong kind of value
```

The key name is the only index Redis has, so it has to say what the key holds and who owns it. The game uses `<kind>:<id>` with a suffix where needed: `rl:player:42:1005` is player 42's counter for the minute starting 10:05. Three rules keep a keyspace manageable:

- Add a version when the value's shape changes (`profile:v2:42`), so old and new readers can run side by side while old keys expire.
- Put the owner in the name, so deleting one player's data targets known keys instead of scanning the keyspace.
- Never put raw tokens or raw user input in a key, because keys appear in logs and admin tools. The session key is `session:<SHA-256 of the token>`.

> [!NOTE]
> A server has 16 numbered databases (`SELECT 3`), but Redis Cluster supports only database 0, so most teams use database 0 and separate data with prefixes or separate instances.

## 4. Strings: cached profiles and counters

A **string** is a sequence of bytes of up to 512 MB: text, JSON, or digits that `INCR` treats as a 64-bit integer.

```text
SET key value [EX seconds] [NX | XX] [KEEPTTL]   → OK, or null if NX or XX blocked the write
GET key                                          → the value, or null
MGET key [key ...]                               → the values, with null for missing keys
INCR key | INCRBY key n                          → the new value; a missing key counts as 0
```

`EX` sets a TTL (section 5), `NX` writes only if the key is missing, and `XX` only if it exists. The game uses strings three ways: a cached profile, the per-minute answer counter, and a marker that drops a retried request:

```text
redis.internal:6379> SET profile:42 '{"name":"Asha","level":7}' EX 600
OK
redis.internal:6379> INCR rl:player:42:1005
(integer) 1
redis.internal:6379> INCR rl:player:42:1005
(integer) 2
redis.internal:6379> SET seen:req:7f3a 1 NX EX 300
OK
redis.internal:6379> SET seen:req:7f3a 1 NX EX 300
(nil)
```

The app server compares each `INCR` reply with the limit and rejects the answer at 11. The minute is part of the key, so 10:06 starts a fresh counter at `rl:player:42:1006`. The second `SET ... NX` returns null because the request ID is already recorded, so the server skips the retry. The check and the write are one command, so two servers that receive the same retry cannot both see the key as missing ([note 2](02-command-execution.md) explains why).

### Gotchas

1. `SET` without `KEEPTTL` drops the key's TTL. A refresh job that runs `SET profile:42 <json>` on a key written with `EX 600` leaves `TTL profile:42` at -1, and the profile never expires. Write the refresh as `SET ... EX 600`.
2. A JSON string is rewritten in full to change one field. Raising Asha's level means `GET`, parse, change, and `SET` the whole value, and two servers doing that at once overwrite each other. Store fields that change separately in a hash (section 6).

## 5. Expiring keys

A **time to live (TTL)** makes Redis delete a key at a deadline. Redis stores the deadline as an absolute Unix time in milliseconds, so the TTL counts down whether or not anyone reads the key.

```text
EXPIRE key seconds [NX]    → 1 if the TTL was set, 0 if not (missing key, or NX and a TTL exists)
TTL key                    → seconds left; -1 if the key has no TTL; -2 if the key does not exist
PERSIST key                → 1 if a TTL was removed
```

```text
redis.internal:6379> EXPIRE rl:player:42:1005 60
(integer) 1
redis.internal:6379> TTL rl:player:42:1005
(integer) 58
```

`EXPIREAT key unix-time` sets an absolute deadline instead, and `EXPIRE ... NX` (Redis 7.0+) sets a TTL only on a key that has none. Commands that change a value in place, such as `INCR`, `HSET`, and `LPUSH`, keep the TTL.

### Gotchas

1. Setting the TTL in a second command. The limiter runs `INCR` and then, when the reply is 1, `EXPIRE rl:player:42:1005 60`. An app server that crashes between the two leaves a counter that never expires. The limit still works, because the next minute uses a new key, but each crash leaks a key. [Note 2](02-command-execution.md) sends both as one unit.
2. Reading -1 and -2 as the same thing. `TTL motd` returning -1 means the key exists forever, which usually points at a missing `EX`. -2 means the key is gone.

Redis does not delete every expired key the moment its deadline passes. [Note 4](04-expiry-and-eviction.md) shows how expired keys are found and what happens when memory fills first.

## 6. Hashes: the session

A **hash** stores field-value pairs under one key. Each value is a string, so a hash cannot nest a list or another hash. The session's fields change separately and expire together, which fits a hash:

```text
HSET key field value [field value ...]   → how many fields were added (0 if all existed)
HGET key field | HMGET key field ...     → the value or values, null for missing fields
HINCRBY key field n                      → the new value
HGETALL key                              → every field and value
```

```text
redis.internal:6379> HSET session:9f2c player_id 42 name Asha match 901
(integer) 3
redis.internal:6379> EXPIRE session:9f2c 86400
(integer) 1
redis.internal:6379> HSET session:9f2c match 902
(integer) 0
redis.internal:6379> HMGET session:9f2c player_id match
1) "42"
2) "902"
```

The second `HSET` returns 0 because `match` already existed: it replaced the value and added no field.

The same session could be one JSON string or one string key per field:

| Layout | Read one field | Change one field | Keys per session |
|---|---|---|---|
| One string holding JSON | `GET`, then parse the whole value | Rewrite the whole value | 1 |
| One hash | `HGET` | `HSET` or `HINCRBY` | 1 |
| One string key per field | `GET session:9f2c:name` | `SET` that key | 1 per field |

JSON fits the profile cache, which is always read and written whole. A key per field costs per-key memory ([note 3](03-how-a-key-is-stored-in-memory.md)) and helps only when fields need separate TTLs on a server without `HEXPIRE`.

### Gotchas

1. Expecting a TTL per field. `EXPIRE` applies to the whole hash. Per-field TTLs (`HEXPIRE`) exist only on Redis 7.4+ and Valkey 9.0+, so on older servers a field that needs its own lifetime must be its own key.
2. Calling `HGETALL` on a hash that grows. It returns every field, so a hash with 100,000 fields costs 100,000 fields of work and reply on every call. Read named fields with `HMGET`.

## 7. Lists: a queue of scoring jobs

A **list** is an ordered sequence of strings with O(1) push and pop at both ends. When a match ends, the app server pushes a scoring job, and workers pop jobs:

```text
LPUSH key element [element ...]   → the new length (RPUSH adds at the right end)
RPOP key                          → the element, or null if the list is empty (LPOP from the left)
BRPOP key timeout                 → the key and element, or null after timeout seconds
LRANGE key start stop             → elements by index; 0 is the left end, -1 the right end
LTRIM key start stop              → OK; keeps only that range
```

```text
redis.internal:6379> LPUSH jobs:scoring match:901 match:902
(integer) 2
redis.internal:6379> BRPOP jobs:scoring 5
1) "jobs:scoring"
2) "match:901"
```

`LPUSH` adds at the left and `BRPOP` takes from the right, so the oldest job comes out first, and each job goes to exactly one worker. `BRPOP` makes an idle worker wait on its connection for up to 5 seconds instead of polling. Redis keeps serving other clients while it waits ([note 2](02-command-execution.md)).

### Gotchas

1. Losing jobs on a crash. `BRPOP` removes the job before the worker scores it, so a worker that crashes mid-job loses it. [Note 6](06-streams-and-work-queues.md) keeps each job until a worker confirms it.
2. Letting a list grow. A "recent matches" list needs a trim on every push, or it grows with the player's history: `LPUSH recent:player:42 match:901` followed by `LTRIM recent:player:42 0 19` keeps 20 entries. `LRANGE 0 -1` on a long list walks every element.

## 8. Sets: who answered a question

A **set** holds unique strings in no order. Each question accepts one answer per player, and `SADD` reports whether the member is new:

```text
SADD key member [member ...]   → how many members were new
SISMEMBER key member           → 1 or 0
SCARD key                      → the number of members
SMEMBERS key                   → every member
```

```text
redis.internal:6379> SADD answered:901:q7 player:42
(integer) 1
redis.internal:6379> SADD answered:901:q7 player:42
(integer) 0
```

Reply 1 means this is player 42's first answer, and reply 0 rejects the repeat. `SADD` checks and inserts in one command, so a separate `SISMEMBER` first is unnecessary and would let two servers both see "not a member".

### Gotchas

1. Calling `SMEMBERS` on a large set. It returns every member, so use `SCARD` for the count and `SSCAN` to walk a big set in steps.
2. Forgetting the TTL on per-match sets. Each match creates a set per question, and the sets are useless once the match is scored. Give each one a TTL when it is created.

## 9. Sorted sets: the daily leaderboard

The game shows the top 10 players of the day and each player's rank among 2 million. In SQL, a rank is a count of higher scores:

```sql
SELECT COUNT(*) FROM daily_scores WHERE day = '2026-11-27' AND score > 9130;
```

An index on `(day, score)` finds the start, but the count still reads every entry above 9130, so the player ranked 1,000,000th costs a million index reads per page view. A **sorted set** keeps unique members ordered by a numeric score and returns a rank in O(log N):

```text
ZADD key score member [score member ...]     → how many members were added
ZINCRBY key n member                         → the new score
ZRANGE key start stop [REV] [WITHSCORES]     → members by position; REV counts from the top
ZREVRANK key member                          → 0-based rank from the highest score, or null
ZSCORE key member                            → the score, or null
```

```text
redis.internal:6379> ZADD lb:daily:2026-11-27 9800 player:7 9130 player:42 8700 player:19
(integer) 3
redis.internal:6379> ZINCRBY lb:daily:2026-11-27 900 player:42
"10030"
redis.internal:6379> ZRANGE lb:daily:2026-11-27 0 1 REV WITHSCORES
1) "player:42"
2) "10030"
3) "player:7"
4) "9800"
redis.internal:6379> ZREVRANK lb:daily:2026-11-27 player:7
(integer) 1
```

`ZINCRBY` added 900 to player 42, which moved it from second place to first. Each day gets its own key with a TTL of a week. [Note 3](03-how-a-key-is-stored-in-memory.md) shows the structure that makes `ZREVRANK` O(log N).

### Gotchas

1. Mixing up rank direction. `ZRANK` counts from the lowest score and `ZREVRANK` from the highest, and both start at 0, so the top player has `ZREVRANK` 0. Add 1 before showing "#1".
2. Assuming ties keep insertion order. Members with equal scores are ordered by their bytes, so `player:19` sorts before `player:42` at 8700, and `REV` lists `player:42` first. To break ties by time, fold a timestamp into the score.

## 10. Choosing a type for each key

| Question | Type | Game key | Commands on the request path |
|---|---|---|---|
| What is the value stored for this ID? | String | `profile:42` | `SET ... EX`, `GET` |
| How many times has this happened in this window? | String used as a counter | `rl:player:42:1005` | `INCR`, `EXPIRE` |
| Which fields belong to this object? | Hash | `session:9f2c` | `HGET`, `HSET`, `HINCRBY` |
| What is the next job, or the last N items? | List | `jobs:scoring`, `recent:player:42` | `LPUSH`, `BRPOP`, `LTRIM`, `LRANGE` |
| Has this member been seen? | Set | `answered:901:q7` | `SADD`, `SCARD` |
| What is the order by score, or one member's rank? | Sorted set | `lb:daily:2026-11-27` | `ZINCRBY`, `ZRANGE ... REV`, `ZREVRANK` |

Streams, an append-only log with consumer groups, are in [note 6](06-streams-and-work-queues.md). Bitmaps and HyperLogLog are commands over strings, and geo commands store coordinates in a sorted set; see [HyperLogLog](../../09-specialized-structures/05-hyperloglog.md), [Bloom Filters](../../09-specialized-structures/01-bloom-filters.md), and [Geospatial Indexing](../../09-specialized-structures/02-geospatial-indexing.md).

## 11. Interview use

When you add Redis to a design, state four things for each key:

1. Its role. `profile:42` is a cache, and the database is the source of truth. `rl:player:42:1005` exists only in Redis.
2. Its type and the commands on the request path. "A sorted set per day; `ZINCRBY` on each scored round, `ZRANGE 0 9 REV` and `ZREVRANK` per page view."
3. Its lifetime. "Rate-limit keys expire after 60 seconds, sessions after 24 hours."
4. Its size bound. "One member per daily player, so 2 M members per board."

The role decides what a data loss costs. A lost cache entry costs one database read, and a lost session logs a player out. Notes 4 and 5 show when Redis loses data.

## 12. Check yourself

<details><summary>1. A refresh job runs SET profile:42 &lt;json&gt; every minute on keys first written with EX 600. What does TTL profile:42 return after the first refresh?</summary>-1. SET without KEEPTTL dropped the TTL, so the profiles never expire. Write the refresh as SET ... EX 600.</details>

<details><summary>2. INCR rl:player:42:1005 returns 1, and the app server crashes before EXPIRE. What happens to the limit at 10:06, and to memory?</summary>The limit is unaffected, because 10:06 uses rl:player:42:1006. The old key has no TTL and stays in memory until someone deletes it.</details>

<details><summary>3. HSET session:9f2c match 903 returns 0. Did the write fail?</summary>No. The reply counts fields added. match already existed, so HSET replaced its value.</details>

<details><summary>4. Player 42 and player 19 both have 8700 points. Which does ZRANGE ... REV list first?</summary>player:42. Ties sort by member bytes, ascending, so player:19 comes first in ascending order, and REV reverses it.</details>

## 13. Quick reference

| Type | O(1) or O(log N) | O(N): keep off large keys |
|---|---|---|
| String | `SET`, `GET`, `INCR`, `MGET` (per key) | |
| Hash | `HSET`, `HGET`, `HMGET`, `HINCRBY` | `HGETALL`, `HKEYS`, `HVALS` |
| List | `LPUSH`, `RPUSH`, `LPOP`, `RPOP`, `BRPOP` | `LRANGE 0 -1`, `LINDEX` deep in the list |
| Set | `SADD`, `SREM`, `SISMEMBER`, `SCARD` | `SMEMBERS`, `SINTER` |
| Sorted set | `ZSCORE` (O(1)); `ZADD`, `ZINCRBY`, `ZREVRANK` (O(log N)) | `ZRANGE 0 -1` |

```text
TTL          EXPIRE k s | TTL k (-1 no TTL, -2 missing) | SET without KEEPTTL drops the TTL
first-write  SET k v NX EX s | SADD returns 1 for a new member
null reply   a missing key, not an error; check redis.Nil separately from errors
```

## 14. Related notes

- [How Redis Runs Commands](02-command-execution.md): one thread, atomic commands, transactions, scripts, and pipelining.
- [Caching and Read Scaling](../../07-read-path/01-caching-and-read-scaling.md): cache-aside and invalidation.
- [Access Patterns and Keys](../../03-data-modeling/01-access-patterns-and-keys.md): choosing keys from access patterns.
- [Write-Ahead Logging and Crash Recovery](../02-write-ahead-logging.md): what a database commit writes.
- [Distributed Rate Limiter](../../10-problems/01-distributed-rate-limiter.md): the rate limiter as a full design problem.

Sources: Redis docs for [data types](https://redis.io/docs/latest/develop/data-types/), [SET](https://redis.io/docs/latest/commands/set/), [TTL](https://redis.io/docs/latest/commands/ttl/), [the RESP protocol](https://redis.io/docs/latest/develop/reference/protocol-spec/), and [go-redis](https://redis.uptrace.dev/).
