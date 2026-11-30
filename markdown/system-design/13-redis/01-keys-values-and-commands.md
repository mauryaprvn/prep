# Redis Keys, Values, and Commands

![Fourteen Redis data types on a ring in five groups, each type's commands fanning outward with what they do, and the commands for any key in the centre](assets/keys-values-and-commands/01-type-ring.svg)

Each key holds one value of one type. The ring groups the types by what they store, and each type's most-used commands fan out from it. A dashed type is stored inside another type, so `TYPE` on a HyperLogLog key replies `string` and on a geo key replies `zset`. Redis 8.0 moved JSON, time series, and the probabilistic structures into Redis Open Source and added vector sets as a preview; 8.8 added arrays.

This note teaches the five core types through one quiz game. Streams are in [note 6](06-streams-and-work-queues.md), and bitmaps, HyperLogLog, Bloom filters, and geo in [HyperLogLog](../09-specialized-structures/05-hyperloglog.md), [Bloom Filters](../09-specialized-structures/01-bloom-filters.md), and [Geospatial Indexing](../09-specialized-structures/02-geospatial-indexing.md). The ring is 2300 pixels wide; [open it at full size](assets/keys-values-and-commands/01-type-ring.svg) to read the commands.

## 1. Sharing state across app servers

A quiz game runs 50 app servers behind a load balancer, and one player's requests land on many of them. Two pieces of per-player state must look the same from every server:

- A rate limit: at most 10 answers per player per minute.
- A session: the token on each request must map to a player.

A counter in each server's memory never fires: player 42's 30 answers spread over about 30 servers, and each server counts 1 or 2. The database could hold the counter, but at a peak of 40,000 answers per second that is 40,000 durable commits per second, each with a [WAL record](../04-storage/02-write-ahead-logging.md), for state that is useless after 60 seconds.

**Redis** is a server process that keeps all of its data in RAM and answers commands over TCP (port 6379 by default). What fits in RAM is covered in [note 3](03-how-a-key-is-stored-in-memory.md) and [note 4](04-expiry-and-eviction.md), and what survives a restart in [note 5](05-persistence-rdb-and-aof.md).

## 2. Sending a command and reading the reply

`redis-cli` sends each line you type as a command and prints the reply:

```text
$ redis-cli -h redis.internal -p 6379
redis.internal:6379> SET profile:42 "Asha"
OK
redis.internal:6379> GET profile:42
"Asha"
redis.internal:6379> GET profile:99
(nil)
```

Command names are case-insensitive. Keys and values are compared byte for byte, so `Profile:42` is a different key. A missing key returns a null reply, which `redis-cli` prints as `(nil)`.

In the syntax tables below, a lowercase word is a placeholder, `[ ]` marks an optional part, and `...` means the part can repeat.

### What travels over the connection

Client and server exchange messages in **RESP** (the Redis serialization protocol). A command is an array of length-prefixed strings:

![The bytes of SET profile:42 Asha and its reply](assets/keys-values-and-commands/02-request-reply.svg)

The server reads exactly the number of bytes each `$n` announces, so keys and values are **binary safe**: a value can hold `\r\n`, an image, or a protobuf message. The first byte of a reply gives its type:

| First byte | Reply type | Example |
|---|---|---|
| `+` | status | `+OK` |
| `-` | error | `-WRONGTYPE ...` |
| `:` | integer | `:3` |
| `$` | string; `$-1` is null | `$4` then `Asha` |
| `*` | array | `*2` then two replies |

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

A Redis server holds one flat collection of keys, the **keyspace**. There are no tables or schemas. Each key holds one value, and the first command that creates the key sets the value's **type**. The game uses all five core types:

![The game's keys with their types and values](assets/keys-values-and-commands/03-keyspace-types.svg)

Each type has its own commands, and the first letter of a command names its type: `H` for hash, `L` for list, `S` for set, `Z` for sorted set. String commands have no prefix. Section 10 puts every command from this note in one grid. `TYPE key` names a key's type, or `none` for a missing key.

A write such as `HSET`, `LPUSH`, `SADD`, or `ZADD` on a missing key creates the key with that type, and a collection key disappears when its last element is removed. A command of the wrong type fails and changes nothing:

```text
redis.internal:6379> LPUSH profile:42 x
(error) WRONGTYPE Operation against a key holding the wrong kind of value
```

The key name is the only index Redis has. The game names keys `<kind>:<id>`, so `rl:player:42:1005` is player 42's counter for the minute starting 10:05; Redis does not interpret the colons. Three naming rules:

- Add a version when the value's shape changes (`profile:v2:42`), so old and new readers can run side by side while old keys expire.
- Put the owner in the name, so deleting one player's data targets known keys instead of scanning the keyspace.
- Never put raw tokens or raw user input in a key, because keys appear in logs and admin tools. The session key is `session:<SHA-256 of the token>`.

> [!NOTE]
> A server has 16 numbered databases (`SELECT 3`), but Redis Cluster supports only database 0, so most teams use database 0 and separate data with prefixes or separate instances.

## 4. Strings: cached profiles and counters

A **string** is a sequence of bytes of up to 512 MB: text, JSON, or digits that `INCR` treats as a 64-bit signed integer. The game uses strings for three keys, and each row of the figure is one of them:

![SET and GET on a profile, INCR on a counter, and SET NX on a request marker](assets/keys-values-and-commands/04-string-commands.svg)

| Command | Does | Reply |
|---|---|---|
| `SET key value [options]` | writes the value; `EX seconds` sets a TTL, `NX` writes only if the key is missing, `XX` only if it exists, `KEEPTTL` keeps the current TTL | `OK`, or nil if `NX` or `XX` blocked the write |
| `GET key` | reads the value | the value, or nil |
| `MGET key [key ...]` | reads several keys in one round trip | the values, with nil for missing keys |
| `INCR key`, `INCRBY key n` | adds 1 or n; a missing key counts as 0 | the new value |

The app server compares each `INCR` reply with the limit and rejects the answer when the reply reaches 11. The minute is part of the key, so at 10:06 the next answer increments a fresh key, `rl:player:42:1006`.

The second `SET ... NX` returns nil because the request ID is already recorded, so the server drops the retry. The check and the write are one command, so two servers cannot both see the key as missing ([note 2](02-command-execution.md) explains why).

<details><summary>Predict: profile:42 holds the JSON string. What does INCR profile:42 return?</summary>An error, ERR value is not an integer or out of range. INCR parses the value as a 64-bit integer, and the key keeps its JSON value.</details>

> [!WARNING]
> Changing one field of a JSON string means `GET`, parse, change, and `SET` of the whole value. Two servers that do that at once overwrite each other's change. Fields that change one at a time belong in a hash (section 6).

## 5. Expiring keys

A **time to live (TTL)** makes Redis delete a key at a deadline. Redis stores the deadline as an absolute Unix time in milliseconds, so the TTL counts down whether or not anyone reads the key. The figure follows `profile:42` along two timelines:

![Two timelines for profile:42: the deadline passes and the key is deleted, or a plain SET removes the TTL](assets/keys-values-and-commands/05-ttl-timeline.svg)

| Command | Does | Reply |
|---|---|---|
| `EXPIRE key seconds [NX]` | sets a TTL; `NX` (Redis 7.0+) only if the key has none | 1 if set, 0 if not |
| `EXPIREAT key unix-time` | sets an absolute deadline | 1 if set, 0 if not |
| `TTL key` | reads the time left | seconds; -1 if no TTL; -2 if the key does not exist |
| `PERSIST key` | removes the TTL | 1 if a TTL was removed |

The lower timeline shows how a key loses its TTL. A refresh job that runs `SET profile:42 <json>` replaces the value and its TTL, so the profile never expires. Write the refresh as `SET ... EX 600` or `SET ... KEEPTTL`. `DEL`, `SET`, `GETSET`, and the `*STORE` commands clear the TTL. Commands that change a value in place, such as `INCR`, `HSET`, and `LPUSH`, keep it.

<details><summary>Predict: EXPIRE rl:player:42:1005 60 runs at 10:05:00, and INCR runs on the key at 10:05:30. When does the key expire?</summary>At 10:06:00. INCR changes the value in place and keeps the TTL, so it does not restart the 60 seconds.</details>

> [!WARNING]
> The limiter runs `INCR`, and when the reply is 1, `EXPIRE rl:player:42:1005 60`. An app server that crashes between the two leaves a counter with no TTL. The limit still works, because the next minute uses a new key, but each crash leaks a key. [Note 2](02-command-execution.md) sends both as one unit.

Redis does not delete every expired key the moment its deadline passes. [Note 4](04-expiry-and-eviction.md) shows how expired keys are found and what happens when memory fills first.

## 6. Hashes: the session

A **hash** stores field-value pairs under one key, and each value is a string, so a hash cannot nest. The session's fields change one at a time and expire together. The server creates it at login with `HSET session:9f2c player_id 42 name Asha match 901 answers 7` (reply 4); the figure shows it after two more writes:

![The session hash with HSET and HINCRBY changing fields, HMGET and HGET reading them, HGETALL reading all of them, and one TTL on the key](assets/keys-values-and-commands/06-hash-commands.svg)

| Command | Does | Reply |
|---|---|---|
| `HSET key field value [field value ...]` | sets fields | number of fields added; 0 if all existed |
| `HGET key field` | reads one field | the value, or nil |
| `HMGET key field [field ...]` | reads named fields | the values, nil for missing fields |
| `HINCRBY key field n` | adds n to a field | the new value |
| `HGETALL key` | reads every field and value | all pairs |

<details><summary>Predict: HSET session:9f2c match 903 returns 0. Did the write fail?</summary>No. The reply counts fields added. match already existed, so HSET replaced its value and added no field.</details>

The same session could be stored three ways:

| Layout | Read one field | Change one field | Keys per session |
|---|---|---|---|
| One string holding JSON | `GET`, then parse the whole value | Rewrite the whole value | 1 |
| One hash | `HGET` | `HSET` or `HINCRBY` | 1 |
| One string key per field | `GET session:9f2c:name` | `SET` that key | 1 per field |

JSON fits the profile cache, which is always read and written whole. A key per field costs per-key memory ([note 3](03-how-a-key-is-stored-in-memory.md)) and helps only when fields need separate TTLs on a server without `HEXPIRE`.

> [!WARNING]
> `EXPIRE` applies to the whole hash. Per-field TTLs (`HEXPIRE`) exist only on Redis 7.4+ and Valkey 9.0+, so on older servers a field that needs its own lifetime must be its own key.

> [!CAUTION]
> `HGETALL` returns every field, so a hash with 100,000 fields costs 100,000 fields of work and reply on every call. Read named fields with `HMGET`.

## 7. Lists: a queue of scoring jobs

A **list** is an ordered sequence of strings with O(1) push and pop at both ends. When a match ends, the app server pushes a scoring job, and workers pop jobs. Indexes count from 0 at the left end and from -1 at the right end:

![The scoring queue with indexes from both ends, LPUSH at the left, BRPOP at the right, and LTRIM keeping indexes 0 to 19](assets/keys-values-and-commands/07-list-commands.svg)

| Command | Does | Reply |
|---|---|---|
| `LPUSH key element [element ...]` | adds at the left end (`RPUSH`: right end) | the new length |
| `LPOP key` | removes from the left end (`RPOP`: right end) | the element, or nil if empty |
| `BRPOP key timeout` | `RPOP` that waits up to `timeout` seconds for an element | `[key, element]`, or nil after the timeout |
| `LRANGE key start stop` | reads elements by index, both ends included | the elements |
| `LTRIM key start stop` | keeps only that range | `OK` |
| `LLEN key` | counts elements | integer |

`LPUSH` at the left and `BRPOP` at the right make the oldest job come out first, and each job goes to exactly one worker. An idle worker waits on its connection instead of polling, while Redis keeps serving other clients ([note 2](02-command-execution.md)).

<details><summary>Predict: the queue holds match:903, match:902, match:901 from left to right. A worker calls LPOP jobs:scoring. Which job does it get, and what goes wrong?</summary>match:903, the newest job. LPUSH with LPOP takes from the same end, so the list behaves as a stack and match:901 waits behind every newer job.</details>

> [!WARNING]
> `BRPOP` removes the job before the worker scores it, so a worker that crashes mid-job loses that job. [Note 6](06-streams-and-work-queues.md) keeps each job until a worker confirms it.

A "recent matches" list needs a trim on every push, or it grows with the player's history: `LPUSH recent:player:42 match:901` followed by `LTRIM recent:player:42 0 19` keeps 20 entries. `LRANGE 0 -1` on a long list walks every element.

## 8. Sets: who answered a question

A **set** holds unique strings in no order. Each question accepts one answer per player, and `SADD` reports whether the member is new:

![The answered set with SADD returning 0 for a repeat and 1 for a new member, SISMEMBER and SCARD reading it, and SMEMBERS returning every member](assets/keys-values-and-commands/08-set-commands.svg)

| Command | Does | Reply |
|---|---|---|
| `SADD key member [member ...]` | adds members | number of new members |
| `SREM key member [member ...]` | removes members | number removed |
| `SISMEMBER key member` | tests membership | 1 or 0 |
| `SCARD key` | counts members | integer |
| `SMEMBERS key` | reads every member | all members |
| `SSCAN key cursor` | walks the set in steps | next cursor and a batch of members |

Reply 1 from `SADD` means this is player 42's first answer, and reply 0 rejects the repeat.

<details><summary>Predict: two app servers receive player 42's answer at the same moment. Each runs SISMEMBER, sees 0, then runs SADD. How many answers are accepted?</summary>Two. Both checks run before either SADD. Drop the SISMEMBER and use the SADD reply: SADD checks and inserts in one command, so exactly one server gets 1.</details>

> [!CAUTION]
> Each match creates a set per question, and the sets are useless once the match is scored. Give each one a TTL when it is created, and use `SCARD` or `SSCAN` instead of `SMEMBERS` on a large set.

## 9. Sorted sets: the daily leaderboard

The game shows the top 10 players of the day and each player's rank among 2 million. In SQL, a rank is a count of higher scores:

```sql
SELECT COUNT(*) FROM daily_scores WHERE day = '2026-11-27' AND score > 9130;
```

An index on `(day, score)` finds the start, but the count still reads every entry above 9130, so the player ranked 1,000,000th costs a million index reads per page view. A **sorted set** keeps unique members ordered by a numeric score and returns a rank in O(log N):

![The leaderboard before and after ZINCRBY, with ZREVRANK counted from the top, ZRANK from the bottom, and ZRANGE 0 1 REV selecting the top two](assets/keys-values-and-commands/09-sorted-set-commands.svg)

| Command | Does | Reply |
|---|---|---|
| `ZADD key score member [score member ...]` | adds members; score comes first | number of members added |
| `ZINCRBY key n member` | adds n to a member's score | the new score, as a string |
| `ZRANGE key start stop [REV] [WITHSCORES]` | reads members by position; `REV` counts from the highest score | members, with scores if asked |
| `ZREVRANK key member` | rank counted from the highest score, starting at 0 | integer, or nil |
| `ZRANK key member` | rank counted from the lowest score, starting at 0 | integer, or nil |
| `ZSCORE key member` | reads a member's score | the score, or nil |

Each day gets its own key with a TTL of a week. [Note 3](03-how-a-key-is-stored-in-memory.md) shows the structure that makes `ZREVRANK` O(log N).

> [!WARNING]
> `ZRANK` counts from the lowest score and `ZREVRANK` from the highest, and both start at 0, so the top player has `ZREVRANK` 0. Add 1 before showing "#1".

<details><summary>Predict: player:19 and player:42 both have 8700 points. Which one does ZRANGE ... REV list first?</summary>player:42. Members with equal scores are ordered by their bytes, ascending, so player:19 comes first in ascending order and REV reverses that. To break ties by time, fold a timestamp into the score.</details>

## 10. The command grid

Every command in this note fits one grid. Each row is an operation and each column is a type, so you can rebuild a command from the type's prefix letter and the operation:

![Redis core commands in a grid of operations by type, with type prefixes in blue and irregular names in orange](assets/keys-values-and-commands/10-command-grid.svg)

The orange notes are the exceptions to memorise, and the orange row reads every element, so its cost grows with the key. Replies follow six rules:

| The command | Replies with | Examples |
|---|---|---|
| adds items | the number of new items | `HSET`, `SADD`, `ZADD`; `DEL` counts keys removed |
| pushes onto a list | the new length | `LPUSH`, `RPUSH` |
| increments | the new value | `INCR`, `INCRBY`, `HINCRBY`; `ZINCRBY` returns it as a string |
| reads one missing thing | nil | `GET`, `HGET`, `ZSCORE`, `ZREVRANK`, `RPOP` on an empty list |
| writes conditionally | `OK`, or nil when blocked | `SET ... NX`, `SET ... XX` |
| reports a TTL | seconds, -1 for no TTL, -2 for a missing key | `TTL` |

A read of a whole collection on a missing key, such as `LRANGE`, `SMEMBERS`, or `HGETALL`, returns an empty array instead of nil.

## 11. Interview recipes

Most interview uses of Redis are one of these patterns:

| Need | Type and key | Commands |
|---|---|---|
| Rate limit per minute | string `rl:player:42:1005` | `INCR`; `EXPIRE key 60` when the reply is 1 |
| Drop a retried request | string `seen:req:7f3a` | `SET key 1 NX EX 300`; nil means a duplicate |
| Cache a record | string `profile:42` | `SET key <json> EX 600`, `GET key` |
| Session | hash `session:9f2c` | `HSET`, `EXPIRE key 86400`, `HMGET` |
| Accept once per member | set `answered:901:q7` | `SADD`; 0 means a repeat |
| Leaderboard top 10 and rank | sorted set `lb:daily:2026-11-27` | `ZINCRBY`, `ZRANGE key 0 9 REV WITHSCORES`, `ZREVRANK` |
| Job queue | list `jobs:scoring` | `LPUSH`, `BRPOP key 5` |
| Last N items | list `recent:player:42` | `LPUSH`, then `LTRIM key 0 19` |
| Lock with an expiry | string `lock:top10` | `SET key <random token> NX PX 5000`; [note 9](09-redis-in-a-system-design.md) covers release and fencing |

## 12. Interview use

When you add Redis to a design, state four things for each key:

| Say | Example |
|---|---|
| Its role | `profile:42` is a cache over the database; `rl:player:42:1005` exists only in Redis |
| Its type and request-path commands | a sorted set per day; `ZINCRBY` per scored round, `ZRANGE 0 9 REV` and `ZREVRANK` per page view |
| Its lifetime | rate-limit keys 60 seconds, sessions 24 hours |
| Its size bound | one member per daily player, so 2 M members per board |

The role decides what a data loss costs: a lost cache entry costs one database read, and a lost session logs a player out. Notes 4 and 5 show when Redis loses data.

## 13. Recall drill

Cover the grid in section 10, write each command, then open the answer.

<details><summary>1. Add 900 to player 42's score on today's board.</summary><code>ZINCRBY lb:daily:2026-11-27 900 player:42</code>. The amount comes before the member.</details>

<details><summary>2. Read today's top 10 with their scores.</summary><code>ZRANGE lb:daily:2026-11-27 0 9 REV WITHSCORES</code></details>

<details><summary>3. Show player 42's position as "#n".</summary><code>ZREVRANK lb:daily:2026-11-27 player:42</code>, then add 1, because the top player is rank 0.</details>

<details><summary>4. Record request 7f3a for 5 minutes, only if it is new.</summary><code>SET seen:req:7f3a 1 NX EX 300</code>. OK means new; nil means a retry.</details>

<details><summary>5. Count player 42's answers in the minute starting 10:05.</summary><code>INCR rl:player:42:1005</code>, and <code>EXPIRE rl:player:42:1005 60</code> when the reply is 1.</details>

<details><summary>6. Read the player ID and match from session 9f2c in one call.</summary><code>HMGET session:9f2c player_id match</code></details>

<details><summary>7. Add 1 to the session's answers field.</summary><code>HINCRBY session:9f2c answers 1</code>. The field comes before the amount.</details>

<details><summary>8. Make a worker wait up to 5 seconds for the next scoring job.</summary><code>BRPOP jobs:scoring 5</code></details>

<details><summary>9. Keep only the 20 newest entries of player 42's recent matches.</summary><code>LTRIM recent:player:42 0 19</code>, run after each <code>LPUSH</code>.</details>

<details><summary>10. Accept player 42's answer to question 7 only once.</summary><code>SADD answered:901:q7 player:42</code>. Reply 1 accepts; reply 0 rejects the repeat.</details>

<details><summary>11. How many players answered question 7?</summary><code>SCARD answered:901:q7</code></details>

<details><summary>12. Refresh profile:42 without losing its TTL.</summary><code>SET profile:42 &lt;json&gt; EX 600</code>, or <code>SET profile:42 &lt;json&gt; KEEPTTL</code>. A plain SET drops the TTL.</details>

<details><summary>13. TTL rl:player:42:1005 returns -1. What does that mean, and what would -2 mean?</summary>-1: the key exists with no TTL, usually a missing EXPIRE. -2: the key does not exist.</details>

<details><summary>14. INCR rl:player:42:1005 returns 1, and the app server crashes before EXPIRE. What happens to the limit at 10:06, and to memory?</summary>The limit is unaffected, because 10:06 uses rl:player:42:1006. The old key has no TTL and stays in memory until someone deletes it.</details>

## 14. Related notes

- [How Redis Runs Commands](02-command-execution.md): one thread, atomic commands, transactions, scripts, and pipelining.
- [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md): cache-aside and invalidation.
- [Access Patterns and Keys](../03-data-modeling/01-access-patterns-and-keys.md): choosing keys from access patterns.
- [Write-Ahead Logging and Crash Recovery](../04-storage/02-write-ahead-logging.md): what a database commit writes.
- [Distributed Rate Limiter](../10-problems/01-distributed-rate-limiter.md): the rate limiter as a full design problem.

Sources: Redis docs for [data types](https://redis.io/docs/latest/develop/data-types/), [the Redis 8.0 release notes](https://redis.io/docs/latest/operate/oss_and_stack/stack-with-enterprise/release-notes/redisce/redisos-8.0-release-notes/), [arrays](https://redis.io/docs/latest/develop/data-types/arrays), [GEOADD](https://redis.io/docs/latest/commands/geoadd/), [XREADGROUP](https://redis.io/docs/latest/commands/xreadgroup/), [VADD](https://redis.io/docs/latest/commands/vadd/), [SET](https://redis.io/docs/latest/commands/set/), [EXPIRE](https://redis.io/docs/latest/commands/expire/), [TTL](https://redis.io/docs/latest/commands/ttl/), [the RESP protocol](https://redis.io/docs/latest/develop/reference/protocol-spec/), and [go-redis](https://redis.uptrace.dev/).
