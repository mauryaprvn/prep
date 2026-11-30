# Redis Persistence: RDB and AOF

## 1. What a restart loses

The quiz game's state instance holds sessions and today's leaderboard, and Redis is the only copy of both ([note 4](04-expiry-and-eviction.md#34-choosing-what-may-disappear)). A deploy, a crash, or a host reboot restarts the process with empty memory. Every player is logged out and the day's scores are gone.

**Persistence** writes the dataset to disk so that a restarted process can load it back. Redis has two mechanisms, snapshots (section 2) and an append-only log (section 3), and each one is judged on the same three questions:

- How many acknowledged writes does a restart lose?
- How long does the restart take before Redis serves traffic again?
- What does persistence cost while the server runs, in latency, memory, and disk?

Persistence protects against a restart of the same server. When a server dies and a replica takes over, writes the replica never received are lost no matter what the old server wrote to its disk. [Note 7](07-replication-and-failover.md) covers that case.

## 2. Snapshots (RDB)

### 2.1 Writing a snapshot without stopping

A snapshot, or **RDB file**, is the whole dataset written to disk in a compact binary format. Writing 2 GB takes seconds, so the main thread cannot do it: `SAVE` does, and blocks every client until it finishes ([note 2](02-command-execution.md)). The snapshot also has to show the data at one moment, while commands keep changing it.

`BGSAVE` solves both problems with `fork()`. The kernel creates a child process that sees the parent's memory exactly as it was at the fork. The child walks that memory, writes it to a temporary file, flushes it to disk, and renames it over `dump.rdb`, so a crash during the save leaves the previous snapshot intact. Meanwhile the parent keeps serving commands.

The kernel does not copy the memory at the fork. Both processes share the same physical pages, marked read-only, and a page is copied only when one of them writes to it. This is **copy-on-write**:

![Parent and child share pages after fork; a write by the parent copies one page](assets/persistence-rdb-and-aof/01-fork-copy-on-write.svg)

### 2.2 The cost of a fork

The fork has two costs, and both grow with the dataset.

The first is a pause. `fork()` copies the parent's **page table**, the kernel's map from the process's memory to physical pages, and it does so on the main thread. The Redis latency docs measure about 10 to 13 ms per GB of resident memory on modern hardware, and about 240 ms per GB on older Xen virtual machines. The game's state instance uses about 2.4 GB of resident memory ([note 4](04-expiry-and-eviction.md#4-setting-maxmemory-for-the-game)), so each fork stalls every client for about 25 to 30 ms. `INFO persistence` reports the last one as `latest_fork_usec`.

The second is memory: every page the parent writes during the save is duplicated. Suppose the game writes 40,000 times a second, each write landing on an effectively random 4 KB page of the 2 GB dataset (524,288 pages). After `w` writes, the share of pages written at least once is `1 − e^(−w / 524,288)`:

![Share of the 2 GB dataset copied during a save at 40,000 random writes per second: 32% for a 5 second save, 53% for 10 seconds, and nearly all of it with 2 MB huge pages](assets/persistence-rdb-and-aof/02-cow-share.svg)

A 5-second save copies about 0.65 GB, the 0.6 GB in note 4's host budget. A longer save or a higher write rate pushes the share toward 100%, so a write-heavy instance can need up to twice its data size during a save. `INFO persistence` reports the measured amount as `rdb_last_cow_size`.

> [!WARNING]
> Transparent huge pages make the kernel manage memory in 2 MB pages instead of 4 KB, as in the right panel. Nearly every page gets copied, each copy moves 2 MB on the main thread's write path, and write latency spikes during every save. Disable transparent huge pages on Redis hosts.

### 2.3 How often to snapshot

Redis takes a snapshot when one of its save rules fires. The default rules are `save 3600 1 300 100 60 10000`: 1 change in an hour, 100 changes in 5 minutes, or 10,000 changes in a minute. At the game's write rate the last rule fires every minute, so a new snapshot starts about once a minute.

<details><summary>Predict: the last snapshot started at 10:00:00 and the host loses power at 10:00:58. What does the restart load, and what is lost?</summary>It loads the 10:00:00 snapshot. Every write after the fork is lost: 58 seconds of sessions and score updates.</details>

Snapshotting more often loses less, but every snapshot pays a fork pause and its copied pages, so snapshots cannot run every second.

> [!WARNING]
> If a snapshot fails, for example because the disk is full, Redis by default rejects every write with a `MISCONF` error until a snapshot succeeds (`stop-writes-on-bgsave-error yes`). A server that can no longer persist stops accepting data it would lose, and reads keep working.

Loading an RDB file is fast: Redis reads the file sequentially and rebuilds each key without running commands. Load time still grows with the dataset, and nothing is served until it finishes, so time a restart of a full-size instance before you rely on it. `INFO persistence` shows `loading_eta_seconds` during a load.

## 3. The append-only file (AOF)

### 3.1 Logging every write

To lose less than a minute, Redis can log each write as it happens. With `appendonly yes`, after a command changes the data, Redis appends the command to an in-memory buffer. Before the event loop sends that turn's replies, it writes the buffer to the **append-only file** with `write()`. A restart replays the file from the start to rebuild the data.

The order differs from a database's [write-ahead log](../04-storage/02-write-ahead-logging.md):

![A database writes and fsyncs its log before it replies; Redis applies the write, writes the AOF to the page cache, replies, and fsyncs about once a second in a background thread](assets/persistence-rdb-and-aof/03-wal-vs-aof.svg)

A file write lands in the kernel's page cache, which belongs to the kernel and survives the process. A process crash (a bug, `kill -9`, the OOM killer) therefore loses nothing that was acknowledged, because each reply leaves only after its write is in the file. A machine crash (power loss, kernel panic, a VM that disappears) loses whatever was in the page cache and not yet flushed to disk, and how much that is depends on the fsync policy.

Replay happens later than the original command, so Redis logs each command in a form that gives the same result whenever it is replayed. `SPOP` is logged as `SREM` of the member it actually removed, and a script is logged as the writes it made.

<details><summary>Predict: how does Redis log EXPIRE session:9f2c 86400, and why?</summary>As PEXPIREAT with an absolute deadline in milliseconds. A relative TTL replayed after a restart would extend the key's life by the time the server was down; an absolute deadline gives the same expiry whenever it is replayed.</details>

### 3.2 When the log reaches the disk

`fsync()` forces the file's page-cache contents onto the disk. The `appendfsync` setting decides who calls it and when:

![AOF writes and fsync under everysec, with what a process crash and a machine crash lose](assets/persistence-rdb-and-aof/04-aof-everysec.svg)

| `appendfsync` | Who calls `fsync`, and when | A machine crash loses | Cost |
|---|---|---|---|
| `everysec` (default) | a background thread, once a second | about the last second, up to 2 s on a slow disk | a `write()` per loop turn |
| `always` | the main thread, before each loop turn's replies | nothing acknowledged | every write waits for the disk: about 0.1 ms on local NVMe, a millisecond or more on network block storage |
| `no` | the kernel, on its own schedule | typically up to about 30 s on Linux | none beyond the `write()` |

Under `always`, all commands from one loop turn share one `fsync`, the same group commit a database uses.

> [!WARNING]
> Under `everysec`, if the previous `fsync` is still running, Redis holds back its `write()` calls for up to 2 seconds and then writes anyway. A `write()` issued behind a slow `fsync` can block the main thread, so a slow or shared disk turns into stalls for every client. `INFO persistence` counts these events as `aof_delayed_fsync`.

### 3.3 Rewriting the log

The log grows with every write, not with the data. Each of the game's 40,000 `INCR` calls a second adds a line, though the counters they change hold a few hundred thousand small values at any moment. Replaying a day of log would rerun billions of commands.

Redis periodically rewrites the log into the shortest form that recreates the current data. Since Redis 7.0 the AOF is a directory of files listed in a manifest, which lets the rewrite run without stopping writes:

![The AOF directory before, during, and after a rewrite](assets/persistence-rdb-and-aof/05-aof-rewrite.svg)

The parent forks a child, as for a snapshot, starts a new incremental file for writes from that moment, and adds it to the manifest at once, so a crash during the rewrite replays the old base and both incremental files. The child writes a new **base file** from its view of memory, in RDB format by default (`aof-use-rdb-preamble yes`). When it finishes, Redis renames a new manifest into place that lists only the new base and the new incremental file, and deletes the old files. Each manifest change is a rename, so a crash at any point leaves one complete manifest. A rewrite starts when the log has doubled since the last rewrite and is at least 64 MB (`auto-aof-rewrite-percentage 100`, `auto-aof-rewrite-min-size 64mb`).

A restart loads the base file at RDB speed, then replays the incremental files command by command, so restart time grows with the writes since the last rewrite. With both RDB and AOF enabled, Redis loads from the AOF, because it is the more complete of the two.

## 4. Choosing persistence for each instance

The figure puts the modes side by side for one machine crash at 10:00:58:

![What a machine crash at 10:00:58 loses under each mode: everything without persistence, 58 seconds with RDB, about one second with AOF everysec, nothing acknowledged with AOF always](assets/persistence-rdb-and-aof/06-loss-windows.svg)

| Mode | A restart loses | Restart time | Cost while running |
|---|---|---|---|
| None | Everything | Instant, but empty | None |
| RDB, default rules | Writes since the last snapshot: about a minute here | Fast load | A fork pause and copied pages per snapshot |
| AOF `everysec` | Nothing on a process crash; about 1 to 2 s on a machine crash | Base load plus replay | A `write()` per loop turn, rewrite forks, stalls on slow disks |
| AOF `always` | Nothing acknowledged | Base load plus replay | An `fsync` on every loop turn's critical path |

For the game:

| Instance | Persistence | Why |
|---|---|---|
| State: sessions, today's board | AOF `everysec`, plus RDB snapshots copied off the host as backups | a machine crash can lose about a second of session changes and score updates |
| Cache: profiles | none, or RDB if a cold restart would overload the database | every key can be rebuilt; a snapshot lets the cache restart warm, at the cost of a fork once a minute |

The leaderboard needs a decision. If losing a second of scores in a machine crash is not acceptable, `appendfsync always` makes every write wait for the disk. The alternative is to change the leaderboard's role: record each scored round in the database or an event log first, and treat the sorted set as a view that can be rebuilt from it.

> [!WARNING]
> A primary with persistence off that restarts automatically comes back empty, and its replicas then copy the empty dataset and delete everything they held. Either enable persistence on the primary or stop it from restarting on its own ([note 7](07-replication-and-failover.md)).

Persistence also needs disk. A snapshot writes a full temporary file before it replaces the old one, and a rewrite holds the old and new AOF files at the same time, so plan for two to three times the dataset size in free disk.

## 5. Incidents

### Latency spikes once a minute

p99 latency jumps by tens of milliseconds about once a minute. SLOWLOG shows nothing.

<details><summary>Cause and fix</summary>Each snapshot's fork copies the page table on the main thread (section 2.2). Check latest_fork_usec and the save rules. Spread snapshots out, take them on a replica instead of the primary, disable transparent huge pages, or keep each instance's memory smaller so each fork is shorter.</details>

### All writes fail after the disk fills

Every write returns an error mentioning MISCONF, and reads work. INFO persistence shows rdb_last_bgsave_status:err.

<details><summary>Cause and fix</summary>A snapshot failed, and stop-writes-on-bgsave-error rejects writes until one succeeds (section 2.3). Free disk space and run BGSAVE. Add disk alerts so the next one is caught before writes stop.</details>

### Writes stall for seconds on a shared disk

Clients see multi-second stalls, and the Redis log says "Asynchronous AOF fsync is taking too long".

<details><summary>Cause and fix</summary>Another process saturates the disk, the background fsync takes over 2 seconds, and Redis writes behind it, blocking the main thread (section 3.2). Check aof_delayed_fsync. Give Redis a disk of its own, or move snapshots and rewrites to a replica.</details>

### The process is killed during a save

The kernel's OOM killer ends redis-server while a snapshot or rewrite runs. used_memory was below maxmemory.

<details><summary>Cause and fix</summary>Copied pages during the save pushed resident memory past the host's RAM (section 2.2). Check rdb_last_cow_size and aof_last_cow_size. Lower maxmemory to leave room, disable transparent huge pages, or move to a larger host.</details>

### A restart takes ten minutes

After a crash, Redis spends ten minutes loading before it serves any traffic.

<details><summary>Cause and fix</summary>The incremental AOF files hold hours of writes since the last rewrite, and Redis replays them command by command (section 3.3). Make sure rewrites run and finish, keep the RDB preamble on, and keep instances small enough that a full load fits your recovery target.</details>

## 6. Interview use

- Name the three questions for any persistence choice: what a restart loses, how long it takes, and what it costs while running.
- Explain `BGSAVE` as fork plus copy-on-write, then give both costs: a pause of about 10 ms per GB for the page table, and up to twice the memory under heavy writes.
- Contrast the AOF with a database WAL: Redis logs after applying and fsyncs later, so a process crash loses nothing acknowledged and a machine crash loses up to about 2 seconds under `everysec`.
- Choose per instance: a cache needs no persistence unless a cold restart would overload the database; Redis-only state needs AOF; data that must not lose a second either pays for `always` or gets a durable source of truth elsewhere.
- Separate restart from failover: persistence does not save writes that never reached the replica that took over.

## 7. Recall drill

Write each answer, then open it.

<details><summary>1. Take a snapshot now without blocking clients, and check that it worked.</summary><code>BGSAVE</code>, then <code>INFO persistence</code>: <code>rdb_last_bgsave_status:ok</code>. <code>LASTSAVE</code> returns the Unix time of the last successful save.</details>

<details><summary>2. Turn on the append-only file with the default fsync policy.</summary><code>CONFIG SET appendonly yes</code> and <code>CONFIG SET appendfsync everysec</code>, and the same lines in redis.conf.</details>

<details><summary>3. Compact the AOF now.</summary><code>BGREWRITEAOF</code></details>

<details><summary>4. How long did the last fork stall the main thread, and how much memory did the last snapshot copy?</summary><code>INFO persistence</code>: <code>latest_fork_usec</code> and <code>rdb_last_cow_size</code>.</details>

<details><summary>5. Disable transparent huge pages on a Redis host.</summary><code>echo never &gt; /sys/kernel/mm/transparent_hugepage/enabled</code>, and make it persist across reboots.</details>

<details><summary>6. With AOF everysec, redis-server is killed with kill -9 right after replying OK to a write. Is the write lost?</summary>No. The reply went out after the write was in the file, and the file's data is in the kernel's page cache, which survives the process. A power loss before the next fsync would lose it.</details>

<details><summary>7. Both RDB and AOF are enabled, and dump.rdb is newer than the last AOF rewrite. Which does Redis load at startup?</summary>The AOF. It contains every write up to the last fsync, while the snapshot stops at the moment its fork happened.</details>

<details><summary>8. At 40,000 random writes a second, a save takes 10 seconds. About how much of the 2 GB dataset gets copied?</summary>400,000 writes over 524,288 pages touch 1 − e^(−0.76) ≈ 53% of pages, about 1.1 GB, which no longer fits note 4's budget.</details>

## 8. Related notes

- [Write-Ahead Logging and Crash Recovery](../04-storage/02-write-ahead-logging.md): log-before-apply, fsync, and group commit in a database.
- [Redis Expiry and Eviction](04-expiry-and-eviction.md): the host memory budget that leaves room for copied pages.
- [How Redis Runs Commands](02-command-execution.md): the fork child and the background threads.
- [Replication and Failover](07-replication-and-failover.md): what failover loses, whatever is on disk.

Sources: Redis docs on [persistence](https://redis.io/docs/latest/operate/oss_and_stack/management/persistence/) and [latency diagnosis](https://redis.io/docs/latest/operate/oss_and_stack/management/optimization/latency/); Redis 7.4 source for [`aof.c`](https://github.com/redis/redis/blob/7.4.0/src/aof.c), [`server.c`](https://github.com/redis/redis/blob/7.4.0/src/server.c), [`config.c`](https://github.com/redis/redis/blob/7.4.0/src/config.c), and [`redis.conf`](https://github.com/redis/redis/blob/7.4.0/redis.conf).
