# How Redis Runs Commands

## 1. Updating one counter from two app servers

This note continues the quiz game from [Redis Keys, Values, and Commands](01-keys-values-and-commands.md). Player 42 has 8 answers this minute, so `rl:player:42:1005` holds 8. The ninth and tenth answers arrive at app servers 7 and 31 in the same millisecond, and each server has to add 1 to the counter. The figure shows two ways to do it:

![GET then SET from two servers loses an increment; INCR from two servers does not](assets/command-execution/01-two-increments.svg)

The left side does the arithmetic in the app: each server sends `GET`, adds 1 in its own code, and sends `SET`. Both `GET`s run before either `SET`, so both servers read 8 and both write 9. One answer is lost from the count, and player 42 can submit an eleventh answer before the counter reaches 10. This is a **lost update**: each server's read was correct when it ran, but the value changed before its write.

The right side sends `INCR`, which does the read, the add, and the write inside Redis. Redis runs every command on one thread, the **main thread**, and finishes each command before it starts the next. The first `INCR` reads 8 and stores 9, the second reads 9 and stores 10, and both answers are counted.

> [!IMPORTANT]
> Redis runs one command at a time, so a single command is atomic. A sequence of commands is not: other clients' commands can run between yours, as the `GET` and `SET` above show. Section 3 shows how to run a sequence as one unit.

## 2. One thread for every connection

The 50 app servers hold about 2,000 open connections, and the main thread serves all of them with an event loop over `epoll` (or `kqueue`), as described in [Single-Threaded Servers](../../01-request-path/02-single-threaded-servers.md). For each connection with data, Redis reads the bytes into that connection's **query buffer**, parses the RESP array, runs the command against the keyspace, and appends the reply to the connection's **output buffer**. Several connections can be ready at once, and Redis runs their commands one after another.

A blocking command does not block the thread. When `BRPOP jobs:scoring 5` finds the list empty, Redis records the connection as waiting on `jobs:scoring` and moves on. When an `LPUSH` adds a job, Redis pops it for the first waiting client and queues the reply, and after 5 seconds without a job it replies with a null.

An `INCR` is a hash table lookup and an integer add, well under a microsecond of CPU. Most of the time Redis spends on one small command goes to the `read()` and `write()` system calls and to parsing, about 5 to 10 µs per command in total. One process therefore handles roughly 100,000 to 200,000 small commands per second when each client sends one command per round trip; `redis-benchmark -t incr,get -c 50 -n 1000000` measures it on your hardware.

The game at peak sends 40,000 answers per second, each costing one `HGET` for the session and one `INCR` for the limit, so about 80,000 commands per second. That fits one process. The limit is that commands use one core however many the host has. Section 6 shows which work Redis moves to other threads, and [note 8](08-redis-cluster.md) spreads keys across several processes.

## 3. Running several commands as one unit

Two sequences in the game need more than one command:

- The rate limiter runs `INCR`, then `EXPIRE` when the reply is 1. A crash between them leaves a key with no TTL ([note 1, section 5](01-keys-values-and-commands.md#5-expiring-keys)).
- A player buys a shield power-up for 50 coins. The app must check that `coins:player:42` holds at least 50, then subtract 50 and add `shield` to the set `powerups:player:42`. If two devices buy at once with 60 coins, both checks can pass before either subtraction runs.

Redis offers three ways to run a sequence without other clients' commands in between.

### 3.1 MULTI and EXEC

```text
MULTI                      → OK; each later command replies QUEUED
EXEC                       → one reply per queued command, or null if WATCH aborted it
DISCARD                    → OK; drops the queued commands
```

After `MULTI`, Redis queues the connection's commands instead of running them and replies `QUEUED` to each. `EXEC` runs all the queued commands back to back, with no other client's command between them, and returns an array with one reply per command:

```text
redis.internal:6379> MULTI
OK
redis.internal:6379(TX)> INCR rl:player:42:1005
QUEUED
redis.internal:6379(TX)> EXPIRE rl:player:42:1005 60 NX
QUEUED
redis.internal:6379(TX)> EXEC
1) (integer) 3
2) (integer) 0
```

`EXPIRE ... NX` (Redis 7.0 and later) sets the TTL only if the key has none. This was the third answer of the minute, so the TTL from the first answer was already there and `EXPIRE` returned 0. The app server can send the same pair for every answer without looking at the `INCR` reply. If the app server crashes before it sends `EXEC`, Redis discards the queued commands when the connection closes, so the `INCR` never runs without its `EXPIRE`. Client libraries send the whole block in one write; in `go-redis` it is `rdb.TxPipelined`.

A transaction does not roll back. If a queued command fails while running, for example an `INCR` on a key that holds JSON, the other commands still run and `EXEC` returns the error in that command's slot. A command that is malformed when queued, such as one with the wrong number of arguments, makes `EXEC` abort with `EXECABORT` and run nothing.

`MULTI` cannot express the shield purchase. Replies arrive only at `EXEC`, so the app cannot read the coin balance inside the transaction and decide whether to subtract.

### 3.2 WATCH and retry

```text
WATCH key [key ...]        → OK
UNWATCH                    → OK; forgets every watched key
```

`WATCH` asks Redis to abort the next `EXEC` if another client changes that key in the meantime. The app reads the balance, decides, and then writes inside `MULTI`:

```text
WATCH coins:player:42
GET coins:player:42                  "60", and the app checks 60 >= 50
MULTI
DECRBY coins:player:42 50
SADD powerups:player:42 shield
EXEC                                 an array of replies, or (nil) if the coins changed after WATCH
```

Suppose the phone and the tablet both run this sequence. Both `GET`s return 60. The phone's `EXEC` runs first and leaves 10 coins. The tablet watched `coins:player:42` too, and the phone's `DECRBY` changed it, so the tablet's `EXEC` returns `(nil)` and runs nothing. The tablet starts over from `WATCH`, reads 10, and rejects the purchase.

This is **optimistic concurrency**: nothing is locked, and a client that loses the race retries. It costs at least two round trips per attempt, and when many clients write the same key, most attempts fail and retry.

### 3.3 Lua scripts

```text
EVAL script numkeys [key [key ...]] [arg [arg ...]]       → whatever the script returns
EVALSHA sha1 numkeys [key [key ...]] [arg [arg ...]]      → the same, for a loaded script
SCRIPT LOAD script                                        → the script's SHA-1 digest
FCALL function numkeys [key [key ...]] [arg [arg ...]]    → whatever the function returns
```

`EVAL` sends a Lua script that Redis runs on the main thread. The script runs to completion before any other command, so it can read, decide, and write as one unit:

```lua
-- KEYS[1] = coins key, KEYS[2] = power-up set, ARGV[1] = price, ARGV[2] = item
local coins = tonumber(redis.call('GET', KEYS[1]) or '0')
if coins < tonumber(ARGV[1]) then
  return 0
end
redis.call('DECRBY', KEYS[1], ARGV[1])
redis.call('SADD', KEYS[2], ARGV[2])
return 1
```

```text
EVAL "<script>" 2 coins:player:42 powerups:player:42 50 shield
```

The `2` says the first two arguments are keys. A script must receive every key it touches through `KEYS`, so that Redis Cluster can check that all of them live on the same node ([note 8](08-redis-cluster.md)). The purchase takes one round trip and never retries. `SCRIPT LOAD` stores a script and returns its SHA-1 digest, so later calls send `EVALSHA <sha> ...` instead of the source. Redis 7.0 adds functions (`FUNCTION LOAD`, `FCALL`), which store named scripts on the server as part of the dataset, so replicas and restarts keep them.

A script blocks every other client for as long as it runs, so it must stay short. Section 4 shows what happens when one does not.

| Method | Can decide based on a value it read | Round trips | When another client wrote the same key |
|---|---|---|---|
| One command (`INCR`, `SET NX`, `SADD`) | Only inside that command | 1 | Cannot interleave |
| `MULTI` / `EXEC` | No | 1 when sent together | Cannot interleave once `EXEC` starts |
| `WATCH` + `MULTI` / `EXEC` | Yes, in app code | 2 or more | `EXEC` returns null; the app retries |
| Lua script or function | Yes, in the script | 1 | Cannot interleave |

## 4. One slow command delays every client

### 4.1 A command's cost grows with what it touches

The main thread runs one command at a time, so a command that runs for 400 ms makes every other client wait 400 ms. Suppose an engineer debugging a rate-limit complaint runs this against production:

```text
KEYS rl:player:42:*
```

```text
KEYS pattern               → every key that matches the pattern, as an array
```

The pattern is a glob: `*` matches any run of characters, `?` one character, and `[abc]` one of the listed characters. `KEYS` compares every key in the keyspace with the pattern. The Redis docs measure about 40 ms per million keys on an entry-level laptop. The game's instance holds 10 million keys, so the call runs for about 400 ms.

![A KEYS call holds the main thread while other commands wait](assets/command-execution/03-slow-command.svg)

At 80,000 commands per second, about 32,000 commands arrive during those 400 ms. They wait in their query buffers until `KEYS` returns. The app servers use a 50 ms timeout, so most of those requests time out, and their retries arrive on top of the backlog.

A command's cost grows with the number of elements it touches and the bytes it returns. `ZRANGE lb:daily:2026-11-27 0 9 REV` reads 10 members and is cheap. `ZRANGE lb:daily:2026-11-27 0 -1 WITHSCORES` reads all 2 million members. Each member costs about 25 bytes in the reply (`$9\r\nplayer:42\r\n` plus `$4\r\n9130\r\n`), so Redis builds a reply of about 50 MB in that client's output buffer on the main thread. The buffer holds the 50 MB until the client has read it.

### 4.2 Commands to keep off the request path

The replacements in the table below use these commands:

```text
SCAN cursor [MATCH pattern] [COUNT count] [TYPE type]   → the next cursor and a batch of keys
HSCAN key cursor [MATCH pattern] [COUNT count]          → the next cursor and a batch of fields
UNLINK key [key ...]                                    → how many keys were removed
FLUSHALL [ASYNC | SYNC]                                 → OK
```

`SSCAN` and `ZSCAN` take the same arguments as `HSCAN` and walk a set or a sorted set.

| Command | Work on the main thread | Use instead |
|---|---|---|
| `KEYS pattern` | Every key in the keyspace | `SCAN` from a maintenance job, or keep a set that indexes the keys you need |
| `HGETALL`, `SMEMBERS`, `LRANGE 0 -1`, `ZRANGE 0 -1` on a large key | Every element, and a reply just as large | `HMGET` of named fields, bounded `LRANGE` and `ZRANGE`, or `HSCAN`, `SSCAN`, `ZSCAN` |
| `DEL` of a key with millions of elements | Frees every element | `UNLINK`, which removes the key at once and frees the elements on a background thread (section 6) |
| `FLUSHALL`, `FLUSHDB` | Frees every key | `FLUSHALL ASYNC` |
| `SAVE` | Writes the whole dataset to disk | `BGSAVE`, which writes from a child process ([note 5](05-persistence-rdb-and-aof.md)) |
| `SINTER`, `SUNIONSTORE`, `ZUNIONSTORE` on large inputs | Grows with the sizes of all inputs | Precompute the result, or run it on a replica |
| A script that loops over many keys or elements | Blocks like one long command | Process in bounded batches, one call per batch |

`SCAN` walks the keyspace in steps. Each call examines a bounded number of entries and returns a cursor for the next call, and a cursor of 0 means the walk is done:

```text
redis.internal:6379> SCAN 0 MATCH rl:player:42:* COUNT 1000
1) "48213"
2) 1) "rl:player:42:1005"
redis.internal:6379> SCAN 48213 MATCH rl:player:42:* COUNT 1000
1) "0"
2) (empty array)
```

`COUNT` is a hint for how many entries to examine per call, so a call can return no matches and still have more to walk. A full walk returns every key that existed for the whole walk at least once, and it can return a key twice. It still visits every key; the difference from `KEYS` is that other clients' commands run between the calls.

A script that runs too long cannot be preempted. After `busy-reply-threshold` (5 seconds by default), Redis starts answering other clients with a `BUSY` error. `SCRIPT KILL` stops a script that has not written anything yet. A script that has already written can only be stopped with `SHUTDOWN NOSAVE`, because Redis cannot undo half of a script.

### 4.3 Finding the slow command

```text
SLOWLOG GET [count]        → recent slow entries: ID, time, duration in µs, arguments, client
SLOWLOG RESET              → OK; empties the log
INFO [section ...]         → server statistics as text, for example INFO commandstats
LATENCY LATEST             → the latest recorded stall for each event type
LATENCY DOCTOR             → a written analysis of the recorded stalls
```

`SLOWLOG GET 10` lists the 10 most recent commands whose execution took longer than `slowlog-log-slower-than` (10,000 µs by default), with their arguments and duration. Redis keeps the last 128 entries (`slowlog-max-len`). The time covers execution only, so a slow network or a client that reads a large reply slowly does not appear there.

`INFO commandstats` reports, for each command, the number of calls and the average execution time as `usec_per_call`. A rising `usec_per_call` for `ZRANGE` means the ranges or the keys are growing. Setting `latency-monitor-threshold` to a value in milliseconds turns on `LATENCY LATEST` and `LATENCY DOCTOR`, which also record stalls that are not commands, such as the fork in [note 5](05-persistence-rdb-and-aof.md).

## 5. Round trips and pipelining

When match 901 ends, the scoring worker adds each of its 100 players' points to the daily leaderboard with `ZINCRBY`. Sent one at a time, each command waits for the previous reply:

```text
one command per round trip    100 × 0.2 ms round trip           = 20 ms of waiting
work inside Redis             100 × about 5 µs                   = 0.5 ms
```

The worker spends 97% of the time waiting on the network. With **pipelining**, the client writes all 100 commands without waiting for replies, then reads the 100 replies:

![Sending commands one per round trip compared with a pipeline](assets/command-execution/04-pipelining.svg)

```text
pipelined                     1 round trip + 0.5 ms in Redis     ≈ 0.7 ms
```

```go
_, err := rdb.Pipelined(ctx, func(p redis.Pipeliner) error {
	for _, s := range scores {
		p.ZIncrBy(ctx, "lb:daily:2026-11-27", float64(s.Points), s.Player)
	}
	return nil
})
```

Pipelining also saves CPU inside Redis. One `read()` often returns many commands, and one `write()` sends many replies, so the system call cost is shared across the batch. With deep pipelines, one process reaches roughly a million small commands per second on current hardware.

A pipeline is not a transaction. Redis runs the 100 commands in order, but other clients' commands can run between them. The other tools from this note fit different needs:

| Tool | Commands | Atomic | Round trips |
|---|---|---|---|
| Pipeline | Many | No | 1 |
| Variadic command (`MGET`, `ZADD` with many pairs, `HMGET`) | One | Yes | 1 |
| `MULTI` / `EXEC` sent as a pipeline | Many | Yes | 1 |

Redis buffers every reply in a batch until the client reads it, so a batch of a million commands holds a million replies in memory. The Redis docs suggest batches of a reasonable size, such as 10,000 commands, for bulk jobs. A request path uses smaller batches, because the request waits for the whole batch.

## 6. Work that runs off the main thread

The main thread executes every command, but a Redis process also has other threads and sometimes a child process. They take work that would otherwise stall the main thread, and none of them runs commands:

![The threads and processes inside one Redis server](assets/command-execution/05-threads.svg)

### 6.1 I/O threads

With `io-threads 4`, Redis starts extra threads that read sockets, parse requests, and write replies in parallel. The main thread still executes the parsed commands one at a time, so the atomicity from section 1 does not change. I/O threads help when system calls are the bottleneck: many connections, many small commands, and spare cores. A single slow command takes as long as before. The default is 1, which means the main thread does all I/O itself.

I/O threads arrived in Redis 6.0. Redis 8.0 replaced the implementation and reports up to 112% more throughput with `io-threads 8` on a multi-core Intel CPU. Valkey 8.0 also reworked its I/O threading.

### 6.2 Background threads

The background I/O (**bio**) threads do work that blocks or runs long: closing files, calling `fsync` for the append-only file ([note 5](05-persistence-rdb-and-aof.md)), and freeing large values. `UNLINK` and `FLUSHALL ASYNC` hand the freeing to a bio thread, and the `lazyfree-lazy-*` settings ([note 4](04-expiry-and-eviction.md)) do the same for keys deleted by expiry and eviction.

### 6.3 The forked child

To write a snapshot of the dataset, Redis calls `fork()`. The child process sees memory as it was at the fork and writes it to a file while the parent keeps serving commands. Snapshots, rewrites of the append-only file, and the first sync of a new replica all use a child. [Note 5](05-persistence-rdb-and-aof.md) covers the memory and latency this costs.

> [!NOTE]
> Other servers execute commands on several threads. Memcached uses many threads with locks, stores only strings (with `INCR` and compare-and-set), and has no built-in persistence or replication. Dragonfly and KeyDB speak RESP and run commands on several threads in one process. A Redis deployment that outgrows one core usually adds Redis processes and splits the keys between them ([note 8](08-redis-cluster.md)).

## 7. Incidents

### Every client's latency spikes at the same moment

p99 latency on all 50 app servers jumps to several hundred milliseconds for under a second, then recovers. Redis CPU looks normal on the one-minute graph.

<details><summary>Cause and fix</summary>One command held the main thread. Run SLOWLOG GET and look for KEYS, HGETALL or ZRANGE 0 -1 on a large key, DEL of a large key, or a long script, and check usec_per_call in INFO commandstats. Replace the command using the table in section 4.2, and block KEYS for application users with an ACL rule such as -@dangerous. If SLOWLOG is empty, the stall was not a command: check latest_fork_usec in INFO persistence (note 5).</details>

### A player gets 12 answers accepted in one minute

The rate limit is 10, and the logs show 12 accepted answers from player 42 in the minute starting 10:05, with no errors.

<details><summary>Cause and fix</summary>The limiter reads and writes in separate commands: GET, a comparison in app code, then SET. Concurrent requests read the same value and overwrite each other's increments (section 1). Use INCR and compare its reply with the limit, or move the check into a script.</details>

### Rate-limit keys without a TTL pile up

used_memory grows a little every day. Sampling with SCAN finds rl: keys for minutes long past, and TTL returns -1 for them.

<details><summary>Cause and fix</summary>INCR and EXPIRE are separate commands, and an app server that crashed or timed out between them left a key with no TTL. Send INCR and EXPIRE ... NX together in MULTI / EXEC, or use a script (section 3). Delete the leaked keys with a SCAN job.</details>

### Throughput stops at about 150,000 commands per second

Redis uses 100% of one core, the host's other cores are idle, and INFO commandstats shows only cheap commands with low usec_per_call.

<details><summary>Cause and fix</summary>The main thread spends its time on system calls for many small commands. Batch the commands with pipelines or variadic commands such as MGET (section 5), and enable io-threads if the host has spare cores (section 6). If that is not enough, split the keys across several processes (note 8).</details>

### Power-up purchases slow down during an event

Purchase latency rises and app logs show many EXEC calls returning null and retrying.

<details><summary>Cause and fix</summary>Many clients WATCH the same keys, so most transactions abort and retry (section 3.2). Move the check and the writes into one script, which needs one round trip and never retries.</details>

## 8. Interview use

- State the rule and its limit: "Redis runs one command at a time, so `INCR` is atomic. The check-and-decrement for a purchase is two steps, so it goes in a Lua script."
- For each command on the request path, name how many elements it touches. "`ZRANGE 0 9 REV` reads 10 members; the board itself has 2 M."
- When asked whether Redis is single-threaded, answer precisely: commands run on one thread; I/O threads parse and write, bio threads `fsync` and free memory, and a forked child writes snapshots.
- Batch with pipelines and give the arithmetic: 100 commands at a 0.2 ms round trip cost 20 ms one by one and under 1 ms pipelined.

## 9. Check yourself

<details><summary>1. The phone and the tablet both run WATCH, GET, MULTI, DECRBY, SADD, EXEC with 60 coins. Which EXEC runs, and what does the other see?</summary>The EXEC that arrives first runs and leaves 10 coins. The other connection watched coins:player:42, which the first transaction changed, so its EXEC returns null and runs nothing. It retries, reads 10, and rejects the purchase.</details>

<details><summary>2. Is a pipeline of GET coins:player:42 followed by DECRBY coins:player:42 50 a safe purchase?</summary>No. The DECRBY is sent before the GET's reply arrives, so the app cannot use the balance to decide, and other clients' commands can run between the two.</details>

<details><summary>3. ZRANGE is O(log N + M). Why is ZRANGE lb:daily:2026-11-27 0 -1 unsafe on the request path?</summary>M is the number of members returned, and 0 -1 returns all 2 million. The main thread walks every member and builds a reply of about 50 MB, and every other client waits.</details>

<details><summary>4. With io-threads 8, can two INCRs on the same key interleave?</summary>No. I/O threads read, parse, and write in parallel, but the main thread still executes commands one at a time.</details>

<details><summary>5. At 40 ms per million keys, how long does KEYS block on 25 million keys, and how many commands arrive meanwhile at 80,000 per second?</summary>About 1 second, during which about 80,000 commands queue behind it.</details>

<details><summary>6. An EXEC returns an array whose second element is an error. Did the first command's write survive?</summary>Yes. Redis transactions do not roll back. Each queued command runs, and a runtime error affects only its own slot.</details>

## 10. Quick reference

```text
execution     one main thread runs every command to completion, one at a time
atomic        one command | MULTI/EXEC | Lua script or function
not atomic    a sequence of separate commands | a pipeline
WATCH         EXEC returns null if a watched key changed; retry from WATCH
no rollback   a runtime error in EXEC affects only that command
slow          KEYS | O(N) reads of big keys | DEL of a big key (UNLINK) | SAVE (BGSAVE) | long scripts
KEYS          about 40 ms per million keys on an entry-level laptop
SCAN          cursor walk; COUNT is a hint; may repeat keys; 0 = done
pipelining    100 commands at 0.2 ms RTT: 20 ms one by one, under 1 ms pipelined
find it       SLOWLOG GET (execution > 10 ms) | INFO commandstats usec_per_call | LATENCY DOCTOR
threads       I/O threads parse and write | bio threads fsync, close, free | fork child writes snapshots
```

| Setting | Default | Effect |
|---|---|---|
| `io-threads` | 1 | Threads for socket reads, parsing, and writes; commands stay on the main thread |
| `slowlog-log-slower-than` | 10000 µs | Execution time above which a command enters the slow log |
| `slowlog-max-len` | 128 | Entries kept in the slow log |
| `busy-reply-threshold` | 5000 ms | Script run time after which other clients get `BUSY` |
| `latency-monitor-threshold` | 0 (off) | Records stalls longer than this many milliseconds |

## 11. Related notes

- [Redis Keys, Values, and Commands](01-keys-values-and-commands.md): the game's keys and the commands this note runs.
- [Single-Threaded Servers](../../01-request-path/02-single-threaded-servers.md): non-blocking sockets, `epoll`, and event loops in general.
- [Distributed Rate Limiter](../../10-problems/01-distributed-rate-limiter.md): the limiter as a full design problem.
- [Scarce Resource Reservation](../../10-problems/07-scarce-resource-reservation.md): check-and-decrement for stock and seats.

Sources: Redis docs for [KEYS](https://redis.io/docs/latest/commands/keys/), [SCAN](https://redis.io/docs/latest/commands/scan/), [pipelining](https://redis.io/docs/latest/develop/using-commands/pipelining/), [SLOWLOG](https://redis.io/docs/latest/commands/slowlog/), [transactions](https://redis.io/docs/latest/develop/using-commands/transactions/), [Lua scripting](https://redis.io/docs/latest/develop/programmability/eval-intro/), [`redis.conf`](https://github.com/redis/redis/blob/unstable/redis.conf), and the [Redis 8.0 release post](https://redis.io/blog/redis-8-ga/).
