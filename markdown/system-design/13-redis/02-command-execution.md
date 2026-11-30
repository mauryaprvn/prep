# How Redis Runs Commands

## 1. One command at a time

This note continues the quiz game from [Redis Keys, Values, and Commands](01-keys-values-and-commands.md). Redis runs every command on one thread, the **main thread**, and finishes each command before it starts the next. A single command is therefore **atomic**: no other client's command runs in the middle of it. `INCR rl:player:42:1005` reads the counter, adds 1, and writes the result as one step, so when servers 7 and 31 both send `INCR` to a counter at 8, they get 9 and 10.

A sequence of commands gets no such protection. If each server sends `GET`, adds 1 in its own code, and sends `SET`, Redis can run `GET`, `GET`, `SET`, `SET`. Both servers read 8, both write 9, and one answer goes uncounted. This is a **lost update**: each read was correct when it ran, but the value changed before the write.

> [!IMPORTANT]
> One command is atomic. A sequence of commands is not, because other clients' commands can run between yours. Section 3 shows three ways to run a sequence as one unit.

## 2. One thread for every connection

The 50 app servers hold about 2,000 open connections, and the main thread serves all of them with one event loop over `epoll` (or `kqueue`), as described in [Single-Threaded Servers](../01-request-path/02-single-threaded-servers.md). The figure follows three of those connections:

![Three connections' query buffers feed the main thread, which reads, parses, runs, and replies one command at a time, while BRPOP on an empty list parks the worker's connection](assets/command-execution/01-event-loop.svg)

Each connection has a **query buffer** for the bytes it has sent and an **output buffer** for the replies waiting to go back. The main thread takes one complete command at a time from any ready connection, runs it, and appends the reply. Several connections can be ready at once, and their commands still run one after another.

A blocking command does not block the thread. `BRPOP jobs:scoring 5` on an empty list parks worker 3's connection on a waiting list for `jobs:scoring`, and the loop moves on to other connections. The next `LPUSH` to that list hands its job to the client that has waited longest. After 5 seconds with no job, Redis replies nil.

<details><summary>Predict: worker 3 and then worker 8 run BRPOP jobs:scoring 0 on an empty list. One LPUSH arrives. Which worker gets the job, and what happens to the other?</summary>Worker 3, because it blocked first. Worker 8 stays parked until the next push; a timeout of 0 waits forever.</details>

An `INCR` is a hash table lookup and an integer add, well under a microsecond of CPU. Most of the 5 to 10 µs that one small command costs goes to the `read()` and `write()` system calls and to parsing:

```text
one small command per round trip    5 to 10 µs each         ≈ 100,000 to 200,000 commands/s per process
game at peak                        40,000 answers/s × 2    = 80,000 commands/s (one HGET, one INCR each)
```

The game fits in one process, but commands use one core however many the host has. `redis-benchmark -t incr,get -c 50 -n 1000000` measures the rate on your hardware. Section 6 shows which work Redis moves to other threads, and [note 8](08-redis-cluster.md) spreads keys across several processes.

## 3. Running several commands as one unit

Two sequences in the game need more than one command:

- The rate limiter runs `INCR`, then `EXPIRE` when the reply is 1. A crash between them leaves a key with no TTL ([note 1, section 5](01-keys-values-and-commands.md#5-expiring-keys)).
- A player buys a shield for 50 coins: check that `coins:player:42` holds at least 50, subtract 50, and add `shield` to the set `powerups:player:42`. The player's phone and tablet buy at the same moment with 60 coins.

Each lane of the figure is the main thread running commands from two clients, left to right:

![Four timelines of the main thread: separate commands let two purchases both pass; MULTI/EXEC runs queued commands together; WATCH makes the second EXEC return nil; a Lua script runs the check and the writes as one block](assets/command-execution/02-sequences.svg)

The top lane is the purchase sent as separate commands. Both `GET`s return 60 before either `DECRBY` runs, so both checks pass and the balance ends at -40. The other three lanes are the three ways to prevent that.

### 3.1 MULTI and EXEC

| Command | Does | Reply |
|---|---|---|
| `MULTI` | starts queuing this connection's commands | `OK`; each later command replies `QUEUED` |
| `EXEC` | runs the queued commands back to back | one reply per command, or nil if `WATCH` aborted it |
| `DISCARD` | drops the queued commands | `OK` |

In the second lane, server 7's `INCR` and `EXPIRE` wait in its connection while server 31's `HGET` runs. `EXEC` then runs both with nothing between them and returns `[3, 0]`. `EXPIRE ... NX` (Redis 7.0+) sets a TTL only if the key has none. This was the third answer of the minute, so the TTL was already set and the reply is 0. The server can send the same pair for every answer without looking at the `INCR` reply. If it crashes before `EXEC`, Redis drops the queue when the connection closes, so `INCR` never runs without its `EXPIRE`. In `go-redis` the block is `rdb.TxPipelined`, sent in one write.

<details><summary>Predict: a transaction queues INCR rl:player:42:1005 and INCR profile:42, where profile:42 holds JSON. What does EXEC return, and is the first increment kept?</summary>EXEC returns 4 for the first command and an error for the second. The first increment is kept: Redis transactions do not roll back, and a runtime error affects only its own slot.</details>

A command that is malformed when queued, such as one with the wrong number of arguments, is different: `EXEC` fails with `EXECABORT` and runs nothing.

`MULTI` cannot express the purchase. Replies arrive only at `EXEC`, so the app cannot read the balance inside the transaction and decide whether to subtract.

### 3.2 WATCH and retry

| Command | Does | Reply |
|---|---|---|
| `WATCH key [key ...]` | makes the next `EXEC` abort if another client changes one of the keys first | `OK` |
| `UNWATCH` | forgets every watched key | `OK` |

The app reads the balance after `WATCH`, decides in its own code, and writes inside `MULTI`:

```text
WATCH coins:player:42
GET coins:player:42                  "60"; the app checks 60 >= 50
MULTI
DECRBY coins:player:42 50
SADD powerups:player:42 shield
EXEC                                 the replies, or nil if the coins changed after WATCH
```

In the third lane both devices read 60. The phone's `EXEC` runs first and leaves 10. The tablet's watched key has changed, so its `EXEC` returns nil and runs nothing. The tablet starts again from `WATCH`, reads 10, and rejects the purchase.

This is **optimistic concurrency**: nothing is locked, and the client that loses the race retries. Each attempt costs at least two round trips, and when many clients write the same key, most attempts fail and retry.

### 3.3 Lua scripts

| Command | Does | Reply |
|---|---|---|
| `EVAL script numkeys [key ...] [arg ...]` | runs a Lua script as one unit | what the script returns |
| `SCRIPT LOAD script` | stores a script | its SHA-1 digest |
| `EVALSHA sha1 numkeys [key ...] [arg ...]` | runs a stored script by digest | what the script returns |
| `FCALL function numkeys [key ...] [arg ...]` | calls a stored function (Redis 7.0+) | what the function returns |

A script runs to completion on the main thread before any other command, so it can read, decide, and write as one unit:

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

In the bottom lane the phone's script buys the shield, and the tablet's script reads 10 and returns 0. Each device needs one round trip and never retries.

The `2` says the first two arguments are keys. A script must receive every key it touches through `KEYS`, so that Redis Cluster can check that all of them live on the same node ([note 8](08-redis-cluster.md)). Functions (`FUNCTION LOAD`, `FCALL`) are named scripts stored with the dataset, so replicas and restarts keep them. A script blocks every other client for as long as it runs, so it must stay short (section 4).

| Method | Can decide based on a value it read | Round trips | When another client wrote the same key |
|---|---|---|---|
| One command (`INCR`, `SET NX`, `SADD`) | Only inside that command | 1 | Cannot interleave |
| `MULTI` / `EXEC` | No | 1 when sent together | Cannot interleave once `EXEC` starts |
| `WATCH` + `MULTI` / `EXEC` | Yes, in app code | 2 or more | `EXEC` returns nil; the app retries |
| Lua script or function | Yes, in the script | 1 | Cannot interleave |

## 4. One slow command delays every client

### 4.1 A command's cost grows with what it touches

An engineer debugging a rate-limit complaint runs `KEYS rl:player:42:*` against production. `KEYS pattern` returns every key that matches a glob pattern (`*` matches any run of characters, `?` one character, `[abc]` one of the listed characters), and to find them it compares every key in the keyspace. The Redis docs measure about 40 ms per million keys on an entry-level laptop, so the game's 10 million keys take about 400 ms:

![A KEYS call holds the main thread while other commands wait](assets/command-execution/03-slow-command.svg)

At 80,000 commands per second, about 32,000 commands arrive during those 400 ms and wait in their query buffers. The app servers time out after 50 ms, and their retries arrive on top of the backlog.

A command's cost grows with the number of elements it touches and the bytes it returns. `ZRANGE lb:daily:2026-11-27 0 9 REV` reads 10 members. `ZRANGE lb:daily:2026-11-27 0 -1 WITHSCORES` reads all 2 million. Each member costs about 25 bytes of reply (`$9\r\nplayer:42\r\n` plus `$4\r\n9130\r\n`), so the main thread builds a reply of about 50 MB in that client's output buffer, which holds it until the client has read it.

### 4.2 Commands to keep off the request path

| Command | Work on the main thread | Use instead |
|---|---|---|
| `KEYS pattern` | Every key in the keyspace | `SCAN` from a maintenance job, or keep a set that indexes the keys you need |
| `HGETALL`, `SMEMBERS`, `LRANGE 0 -1`, `ZRANGE 0 -1` on a large key | Every element, and a reply just as large | `HMGET` of named fields, bounded `LRANGE` and `ZRANGE`, or `HSCAN`, `SSCAN`, `ZSCAN` |
| `DEL` of a key with millions of elements | Frees every element | `UNLINK` (section 6) |
| `FLUSHALL`, `FLUSHDB` | Frees every key | `FLUSHALL ASYNC` |
| `SAVE` | Writes the whole dataset to disk | `BGSAVE`, which writes from a child process ([note 5](05-persistence-rdb-and-aof.md)) |
| `SINTER`, `SUNIONSTORE`, `ZUNIONSTORE` on large inputs | Grows with the sizes of all inputs | Precompute the result, or run it on a replica |
| A script that loops over many keys or elements | Blocks like one long command | Process in bounded batches, one call per batch |

The replacements:

| Command | Does | Reply |
|---|---|---|
| `SCAN cursor [MATCH pattern] [COUNT n] [TYPE type]` | walks the keyspace in steps | the next cursor and a batch of keys |
| `HSCAN key cursor [MATCH pattern] [COUNT n]` | walks one hash; `SSCAN` and `ZSCAN` walk a set or sorted set | the next cursor and a batch of fields |
| `UNLINK key [key ...]` | removes the keys now and frees their memory on a background thread | number removed |
| `FLUSHALL ASYNC` | removes every key and frees memory in the background | `OK` |

Each `SCAN` call examines a bounded number of entries and returns the cursor for the next call. The walk starts at cursor 0 and ends when a reply's cursor is 0:

| Call | Reply cursor | Keys in the batch |
|---|---|---|
| `SCAN 0 MATCH rl:player:42:* COUNT 1000` | `48213` | `rl:player:42:1005` |
| `SCAN 48213 MATCH rl:player:42:* COUNT 1000` | `0`, so the walk is done | none |

<details><summary>Predict: a SCAN call returns cursor 7731 and an empty batch. Is the walk done?</summary>No. COUNT is a hint for how many entries to examine, not how many matches to return, so a batch can be empty mid-walk. Only cursor 0 ends the walk.</details>

A full walk returns every key that existed for the whole walk at least once, and it can return a key twice. It still visits every key; the difference from `KEYS` is that other clients' commands run between the calls.

A script that runs too long cannot be preempted. After `busy-reply-threshold` (5 seconds by default), Redis answers other clients with a `BUSY` error. `SCRIPT KILL` stops a script that has not written anything yet. A script that has already written can only be stopped with `SHUTDOWN NOSAVE`, because Redis cannot undo half of a script.

### 4.3 Finding the slow command

| Command | Does | Reply |
|---|---|---|
| `SLOWLOG GET [count]` | lists recent commands whose execution took longer than `slowlog-log-slower-than` | ID, time, duration in µs, arguments, client |
| `SLOWLOG RESET` | empties the slow log | `OK` |
| `INFO commandstats` | reports calls and `usec_per_call` for each command | text |
| `LATENCY LATEST` | shows the latest stall for each event type | one entry per event |
| `LATENCY DOCTOR` | analyses the recorded stalls | text |

The slow log keeps the last 128 entries (`slowlog-max-len`), and its threshold defaults to 10,000 µs. It times execution only, so a slow network or a client that reads a large reply slowly does not appear there. A rising `usec_per_call` for `ZRANGE` means the ranges or the keys are growing. Setting `latency-monitor-threshold` to a value in milliseconds turns on the `LATENCY` commands, which also record stalls that are not commands, such as the fork in [note 5](05-persistence-rdb-and-aof.md).

## 5. Round trips and pipelining

When match 901 ends, the scoring worker adds each of its 100 players' points to the daily leaderboard with `ZINCRBY`. Sent one at a time, each command waits for the previous reply. With **pipelining**, the client writes all 100 commands without waiting, then reads the 100 replies:

![Sending commands one per round trip compared with a pipeline](assets/command-execution/04-pipelining.svg)

```text
one command per round trip    100 × 0.2 ms round trip            = 20 ms of waiting
work inside Redis             100 × about 5 µs                    = 0.5 ms
pipelined                     1 round trip + 0.5 ms in Redis      ≈ 0.7 ms
```

```go
_, err := rdb.Pipelined(ctx, func(p redis.Pipeliner) error {
	for _, s := range scores {
		p.ZIncrBy(ctx, "lb:daily:2026-11-27", float64(s.Points), s.Player)
	}
	return nil
})
```

Pipelining also saves CPU inside Redis. One `read()` often returns many commands and one `write()` sends many replies, so the system call cost is shared across the batch. With deep pipelines, one process reaches roughly a million small commands per second on current hardware.

A pipeline is not a transaction. Redis runs the 100 commands in order, but other clients' commands can run between them:

| Tool | Commands | Atomic | Round trips |
|---|---|---|---|
| Pipeline | Many | No | 1 |
| Variadic command (`MGET`, `ZADD` with many pairs, `HMGET`) | One | Yes | 1 |
| `MULTI` / `EXEC` sent as a pipeline | Many | Yes | 1 |

Redis holds every reply in a batch until the client reads it, so a batch of a million commands holds a million replies in memory. The Redis docs suggest batches such as 10,000 commands for bulk jobs. A request path uses smaller batches, because the request waits for the whole batch.

## 6. Work that runs off the main thread

The main thread executes every command, but a Redis process has other threads and sometimes a child process. They take work that would otherwise stall the main thread, and none of them runs commands:

![The threads and processes inside one Redis server](assets/command-execution/05-threads.svg)

| Thread | Does | Used when |
|---|---|---|
| I/O threads | read sockets, parse requests, write replies | `io-threads N` is above 1 (default 1: the main thread does all I/O) |
| bio threads | close files, `fsync` the append-only file, free large values | `UNLINK`, `FLUSHALL ASYNC`, the `lazyfree-lazy-*` settings ([note 4](04-expiry-and-eviction.md)), `appendfsync everysec` |
| Forked child | writes the dataset as it was at the `fork()` | `BGSAVE`, AOF rewrites, a new replica's first sync ([note 5](05-persistence-rdb-and-aof.md)) |

I/O threads help when system calls are the bottleneck: many connections, many small commands, and spare cores. A slow command takes as long as before. They arrived in Redis 6.0. Redis 8.0 replaced the implementation and reports up to 112% more throughput with `io-threads 8` on a multi-core Intel CPU, and Valkey 8.0 also reworked its I/O threading.

<details><summary>Predict: with io-threads 8, can two INCRs on the same key interleave?</summary>No. I/O threads read, parse, and write in parallel, but the main thread still executes commands one at a time, so the atomicity from section 1 does not change.</details>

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

Purchase latency rises and app logs show many EXEC calls returning nil and retrying.

<details><summary>Cause and fix</summary>Many clients WATCH the same keys, so most transactions abort and retry (section 3.2). Move the check and the writes into one script, which needs one round trip and never retries.</details>

## 8. Interview use

- State the rule and its limit: "Redis runs one command at a time, so `INCR` is atomic. The check-and-decrement for a purchase is two steps, so it goes in a Lua script."
- For each command on the request path, name how many elements it touches. "`ZRANGE 0 9 REV` reads 10 members; the board itself has 2 M."
- When asked whether Redis is single-threaded, answer precisely: commands run on one thread; I/O threads parse and write, bio threads `fsync` and free memory, and a forked child writes snapshots.
- Batch with pipelines and give the arithmetic: 100 commands at a 0.2 ms round trip cost 20 ms one by one and under 1 ms pipelined.

## 9. Recall drill

Write each command or answer, then open it.

<details><summary>1. Send INCR and EXPIRE for rl:player:42:1005 as one unit that is safe to send on every answer.</summary><code>MULTI</code>, <code>INCR rl:player:42:1005</code>, <code>EXPIRE rl:player:42:1005 60 NX</code>, <code>EXEC</code>. NX leaves an existing TTL alone.</details>

<details><summary>2. Make the purchase abort if the coin balance changes after you read it.</summary><code>WATCH coins:player:42</code> before the <code>GET</code>, then <code>MULTI</code> ... <code>EXEC</code>. A nil reply from EXEC means retry from WATCH.</details>

<details><summary>3. Run the purchase script without sending its source each time.</summary><code>SCRIPT LOAD "&lt;script&gt;"</code> once, then <code>EVALSHA &lt;sha1&gt; 2 coins:player:42 powerups:player:42 50 shield</code>.</details>

<details><summary>4. List the 10 most recent slow commands.</summary><code>SLOWLOG GET 10</code></details>

<details><summary>5. Find player 42's rate-limit keys without blocking other clients.</summary><code>SCAN 0 MATCH rl:player:42:* COUNT 1000</code>, then repeat with each returned cursor until it is 0.</details>

<details><summary>6. Delete a set with 5 million members without stalling the main thread.</summary><code>UNLINK key</code>. The key disappears at once, and a bio thread frees the members.</details>

<details><summary>7. Which command's average cost is growing?</summary><code>INFO commandstats</code>, and compare <code>usec_per_call</code> over time.</details>

<details><summary>8. Is a pipeline of GET coins:player:42 followed by DECRBY coins:player:42 50 a safe purchase?</summary>No. The DECRBY is sent before the GET's reply arrives, so the app cannot use the balance to decide, and other clients' commands can run between the two.</details>

<details><summary>9. ZRANGE is O(log N + M). Why is ZRANGE lb:daily:2026-11-27 0 -1 unsafe on the request path?</summary>M is the number of members returned, and 0 -1 returns all 2 million. The main thread walks every member and builds a reply of about 50 MB, and every other client waits.</details>

<details><summary>10. At 40 ms per million keys, how long does KEYS block on 25 million keys, and how many commands arrive meanwhile at 80,000 per second?</summary>About 1 second, during which about 80,000 commands queue behind it.</details>

## 10. Settings

| Setting | Default | Effect |
|---|---|---|
| `io-threads` | 1 | Threads for socket reads, parsing, and writes; commands stay on the main thread |
| `slowlog-log-slower-than` | 10000 µs | Execution time above which a command enters the slow log |
| `slowlog-max-len` | 128 | Entries kept in the slow log |
| `busy-reply-threshold` | 5000 ms | Script run time after which other clients get `BUSY` |
| `latency-monitor-threshold` | 0 (off) | Records stalls longer than this many milliseconds |

## 11. Related notes

- [Redis Keys, Values, and Commands](01-keys-values-and-commands.md): the game's keys and the commands this note runs.
- [Single-Threaded Servers](../01-request-path/02-single-threaded-servers.md): non-blocking sockets, `epoll`, and event loops in general.
- [Distributed Rate Limiter](../10-problems/01-distributed-rate-limiter.md): the limiter as a full design problem.
- [Scarce Resource Reservation](../10-problems/07-scarce-resource-reservation.md): check-and-decrement for stock and seats.

Sources: Redis docs for [BLPOP](https://redis.io/docs/latest/commands/blpop/), [KEYS](https://redis.io/docs/latest/commands/keys/), [SCAN](https://redis.io/docs/latest/commands/scan/), [SCRIPT KILL](https://redis.io/docs/latest/commands/script-kill/), [pipelining](https://redis.io/docs/latest/develop/using-commands/pipelining/), [SLOWLOG](https://redis.io/docs/latest/commands/slowlog/), [transactions](https://redis.io/docs/latest/develop/using-commands/transactions/), [Lua scripting](https://redis.io/docs/latest/develop/programmability/eval-intro/), [`redis.conf`](https://github.com/redis/redis/blob/unstable/redis.conf), and the [Redis 8.0 release post](https://redis.io/blog/redis-8-ga/).
