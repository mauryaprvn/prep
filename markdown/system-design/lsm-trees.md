# LSM Trees: A Day in the Life of a Key

> A staff-level walkthrough of Log-Structured Merge-trees, told through the journey of a single key.

## 1. Meet the key

It's 09:14:02 UTC. A user logs in. Somewhere in a Go service, a line runs:

```go
db.Put("user:42:session", "tok_9f3a…  exp=09:44:02Z")
```

That call returns in under a millisecond, the user gets their dashboard, and everyone moves on. But the key — `user:42:session` — is now a tiny protagonist with a long life ahead of it. Over the next thirty minutes it will be **written**, **read**, **overwritten**, **deleted**, **resurrected from a crash**, **merged with its older selves**, and eventually **forgotten**. Every one of those moves is a different gear in an LSM tree turning.

This tutorial follows that one key. Each section is a single move in its life, and each move forces us to invent — or rediscover — one piece of the LSM machine: the WAL, the memtable, SSTables, levels, bloom filters, tombstones, compaction. By the time the key is forgotten, you'll have built the whole engine in your head.

A quick orientation before we open the door:

```
                      our key lives here
                            │
                            ▼
   ┌─────────────────────────────────────────────────────┐
   │  client  →  [ LSM-backed key/value store ]  → disk  │
   └─────────────────────────────────────────────────────┘
                            │
              the same shape powers:
              RocksDB · LevelDB · Cassandra · ScyllaDB
              HBase · BigTable · DynamoDB's storage layer
              CockroachDB · TiKV · InfluxDB · Kafka's compacted log
```

If you've used any of those at scale, you've already paid an LSM tree's tax and enjoyed its discounts. You just may not have watched a key go through it frame by frame.

Pour a coffee. Our key is about to knock on the database's front door.

---

## 2. The whole machine, in one picture

Before we move the key, here is the entire engine on one page. Pin it. We'll spend the rest of the tutorial walking into each labeled box.

```
                                CLIENT
                                  │
                  ┌───────────────┼───────────────┐
                  │               │               │
               PUT k,v          GET k          DELETE k
                  │               │               │
                  ▼               │               ▼
   ┌──────────────────────────────┼──────────────────────────────┐
   │                       IN-MEMORY (RAM)                       │
   │                                                             │
   │     ┌──────────────────────┐                                │
   │     │   WAL  (append-only) │── fsync ──▶ disk     §3        │  durability
   │     └──────────┬───────────┘                                │
   │                │                                            │
   │                ▼                                            │
   │     ┌──────────────────────┐                                │
   │     │   Active Memtable    │  sorted skiplist     §4        │  hot writes
   │     │   (mutable)          │  ◀──────────────── GET reads   │
   │     └──────────┬───────────┘                  here first    │
   │                │ size threshold → seal                      │
   │                ▼                                            │
   │     ┌──────────────────────┐                                │
   │     │ Immutable Memtable   │  being flushed       §5        │  bridge
   │     └──────────┬───────────┘                                │
   └────────────────┼────────────────────────────────────────────┘
                    │ flush  (one big sequential write)
                    ▼
   ┌─────────────────────────────────────────────────────────────┐
   │                         ON-DISK                             │
   │                                                             │
   │   L0:   [SST] [SST] [SST]            (may overlap)   §6     │  fresh
   │            │     │     │                                    │
   │            └─────┴─────┴── compaction ──┐           §8      │
   │                                         ▼                   │
   │   L1:   [SST][SST][SST][SST]         (non-overlapping)      │
   │   L2:   [SST][SST][SST][SST][SST][SST][SST][SST]            │  10×
   │   L3:   [SST] × ~80 …                                       │  100×
   │   ⋮                                                         │  1000×
   │                                                             │
   │   Every SSTable on disk carries:                            │
   │     ├─ data blocks      (sorted k → v, compressed)   §6     │
   │     ├─ sparse index     (block-level, in RAM)        §7     │
   │     ├─ bloom filter     "definitely not in this SST" §9     │
   │     └─ tombstones       (k → ⌀, for deletes)         §10    │
   │                                                             │
   │   MANIFEST: which SSTs exist, which level, key ranges §11   │
   └─────────────────────────────────────────────────────────────┘

   READ PATH (GET k):
       memtable → immutable → L0 (every file) → L1 → L2 → … → Ln
                  first hit wins · bloom filters skip whole SSTs

   WRITE PATH (PUT k,v):
       WAL.append(k,v)  ──fsync──▶   memtable.insert(k,v)   ──ack──▶  client
                                          (everything else is background)
```

A few things to notice before we move on, because they govern every design choice we'll meet:

1. **Writes only ever go right and down.** RAM → flush → L0 → compact → L1 → L2 → … Nothing is ever updated in place. That single rule is why LSM trees exist.
2. **Reads, by contrast, can fan out across many places** — and the whole game of the read path is to make that fan-out cheap (bloom filters, sparse indexes, level layout).
3. **The disk pyramid widens by a fixed factor** (typically 10×). L1 is ~10× the size of L0, L2 ~10× of L1, and so on. This is what bounds total levels to a handful even at petabyte scale.

This map is your `you are here` for the rest of the tutorial. Every following section opens one box.

---

## 3. The 1000× cliff: why our key will hit a log, not a tree

Our key is still at the door. Before we let it in, one question has to be answered, because the answer dictates *everything* about what waits behind that door:

> If we have to write to disk eventually, what's the cheapest way to do it?

The answer is the single physical fact that an LSM tree is built around.

### The asymmetry

Disks — both spinning and solid-state — punish you for jumping around and reward you for staying put.

```
                      one 4 KB write, measured on real hardware
                      ─────────────────────────────────────────

  HDD                    random                  sequential
  (7200 RPM)        ~10 ms per write       part of a 200 MB/s stream
                    ≈ 100 writes/sec       ≈ 50,000 writes/sec
                                                         ▲
                                         ┌───────────────┘
                                         │   ~500× faster
                                         ▼

  SSD                    random                  sequential
  (NVMe, mixed)     ~50–200 k IOPS         3–7 GB/s = ~1 M IOPS
                    + write amplification  + minimal amplification
                    from FTL/GC                        ▲
                                         ┌─────────────┘
                                         │   ~10–100× faster, and
                                         │   wears the drive far less
                                         ▼
```

The numbers shift with hardware generation, but the **shape** is invariant. Sequential writes are always dramatically cheaper, and on SSDs they also save the drive's life — random small writes force the Flash Translation Layer to read, erase, and rewrite whole erase blocks, multiplying every logical write into several physical ones.

### What a B-tree does with our `PUT`

A B-tree stores keys in sorted pages. To insert `user:42:session`, it must:

```
   1. Walk the tree to find the right leaf page   (random read)
   2. Modify that page in place                   (random write)
   3. If full, split the page into two            (more random writes)
   4. Update the parent pointer                   (yet another random write)
```

Every write is a small, scattered, in-place poke. At 100 writes/sec on an HDD or after FTL amplification on an SSD, a write-heavy workload — telemetry, logs, time series, social feeds, anything append-shaped — runs straight into the cliff.

### The design move

You can't change physics, but you *can* change which side of the cliff your writes live on. The trick is amortization:

```
   N small random writes      ──▶   buffer them, sorted, in RAM
                                            │
                                            ▼
                                  1 large sequential write
                                  (when the buffer is full)
```

That's the entire LSM thesis in one box. Don't fight random I/O — refuse to do it. Accept that the cost moves elsewhere (now reads have to look in more places, and the background has to merge files), and pay it back later, in bulk, sequentially.

Everything we meet from here on — the WAL, the memtable, immutable SSTables, levels, compaction — is just bookkeeping in service of that one decision.

So when our key knocks at the door in the next section, the door opens onto a **log**, not a tree. Now you know why.

---

## 4. First stop: the Write-Ahead Log

09:14:02.000 UTC. Our key knocks.

```go
db.Put("user:42:session", "tok_9f3a…  exp=09:44:02Z")
```

Behind that single call, the database does almost nothing — and that "almost nothing" is the whole point. Here is the full dance:

```
   1.  encode record = {seqno, op=PUT, key, value, crc32}
   2.  wal.append(record)        ── write to OS page cache
   3.  wal.fsync()               ── force to durable storage
   4.  memtable.insert(k, v)     ── sorted skiplist, in RAM
   5.  return ACK to client
```

Five lines. Two of them touch disk. Only one of them (the fsync) is slow. And that one is **sequential** — the WAL is a single file we only ever append to, so we're firmly on the cheap side of the cliff from §3.

### The timeline

```
        client                  WAL file                memtable
   ──────────────────────────────────────────────────────────────▶  t
   PUT ─►│
         │ append record  ────►│
         │                     │ fsync (≈ 50–500 μs on NVMe)
         │                     │■■■■■
         │ ◄──── durable ──────│
         │ insert ─────────────────────────────────────► (≈ 1 μs)
   ◄─ACK │
```

Notice the asymmetry: the client waits almost entirely for the fsync. The skiplist insert is noise next to it. This is why every LSM-backed store you'll ever read about — RocksDB, LevelDB, Cassandra, ScyllaDB — obsesses over the fsync.

### The durability contract

State it the way you'd state it in a design doc, because interviewers will ask:

> A write is **acknowledged** only after its record is `fsync`'d in the WAL. After acknowledgement, the database guarantees the write survives a process crash or a power loss; the *only* thing it might lose on crash is in-memory state that was already redundantly captured in the WAL.

That's it. The memtable can vanish; the SSTables haven't been written yet; nothing matters except: *is the WAL record on durable storage?*

### Group commit: paying the fsync once, for many writers

An fsync is the slowest thing in the dance, and we're doing one per `PUT`. That cripples write throughput under concurrency — 200 μs of fsync × 5,000 clients/sec = the disk is the bottleneck before you even started.

The trick is to **fsync once for a batch**:

```
   client A ─► append ─┐
   client B ─► append  ├─►  one fsync  ─►  ACK A, ACK B, ACK C
   client C ─► append ─┘
```

Each individual writer waits a few hundred microseconds longer, but the system as a whole completes thousands of writes per fsync instead of one. RocksDB calls this **group commit**; Postgres calls it **commit_delay**; Kafka calls it **linger**. Different names, same trick — and it's the first knob you reach for when write throughput stalls.

### Crash recovery, in two sentences

The process dies at 09:14:02.001 — *after* the ACK, *before* the memtable ever flushes to an SSTable. On restart:

```
   1.  open the latest WAL file(s)
   2.  for each record in order:  memtable.insert(record.k, record.v)
   3.  open for business
```

We're back exactly where we were. The WAL is just the **redo log of the memtable** — once a memtable has been safely flushed to an SSTable, the WAL segment that fed it can be deleted. (We'll watch that handoff in §5.)

### Where the key sits now

```
   on disk:   WAL  ──► [ … , {seqno=9001, PUT, "user:42:session", "tok_9f3a…"} ]
   in RAM:    memtable (skiplist):   …
                                     "user:42:session" → "tok_9f3a…"
                                     …
```

Two copies of the same fact: one for durability, one for serving. Our key is alive, durable, and reachable in under a millisecond. Now we can ask the next question: *why is that in-memory structure a skiplist?*

---

## 5. The memtable: why a skiplist

We dropped the word "skiplist" twice already. Time to earn it.

### The three constraints the memtable must satisfy

```
   ┌────────────────────────────────────────────────────────────────┐
   │  C1.  Stay sorted by key.                                      │
   │         Because when the memtable flushes, it must emit a      │
   │         sorted SSTable in one streaming pass — no re-sort.     │
   │                                                                │
   │  C2.  Cheap concurrent insert.                                 │
   │         Every write in the database lands here first.          │
   │         Lock contention here = throughput ceiling.             │
   │                                                                │
   │  C3.  Cheap ordered iteration.                                 │
   │         Both flush (full scan) and range-query reads           │
   │         (GET, scan, prefix) walk the structure in key order.   │
   └────────────────────────────────────────────────────────────────┘
```

Three constraints, one data structure. Let's audit the usual suspects.

### The audit

|  Candidate              | C1 sorted | C2 concurrent insert       | C3 ordered scan | Verdict             |
|-------------------------|:---------:|:---------------------------|:----------------|:--------------------|
| Hash map                |     ✗     | excellent                  | impossible      | fails C1            |
| Self-balancing BST (RB) |     ✓     | rotations need locks       | good            | C2 bottleneck       |
| B-tree (in-RAM)         |     ✓     | split/merge under writes   | good            | overkill, hot pages |
| Sorted array            |     ✓     | O(n) insert                | great           | fails C2            |
| **Skiplist**            |   **✓**   | **lock-free CAS variants** | **great**       | **wins**            |

The skiplist isn't the smartest structure on this list — a balanced BST has tighter constants. It wins because **it's the only one that satisfies all three constraints without introducing a contention point** under heavy concurrent writes. No tree rotations, no whole-page locks, just per-node CAS for inserts at each level.

### What a skiplist actually looks like

A skiplist is a stack of sorted linked lists. The bottom list (level 0) contains every key. Each higher level contains a random subset — each node is "promoted" to the next level with probability ½. The result: expected `O(log n)` search, insert, and delete, with no global rebalancing.

Here's a small skiplist holding four keys, about to receive our `user:42:session`:

```
                                                            HEAD = sentinel
                                                            ●   = node at this level
   level 3:   HEAD ───────────────────────────────────────────────► u:42 ───────────► NIL
   level 2:   HEAD ─────────────────► k:7 ─────────────────────────► u:42 ───────────► NIL
   level 1:   HEAD ──► a:1 ─────────► k:7 ──────────► m:9 ─────────► u:42 ──► z:99 ──► NIL
   level 0:   HEAD ──► a:1 ──► c:3 ─► k:7 ──► l:8 ──► m:9 ──► t:1 ─► u:42 ──► z:99 ──► NIL
```

To insert `user:42:session`, we do a single top-down search to find the predecessors at every level — `u:42` at levels 0–3 — then flip a coin to pick a random height (say height 2) and link the new node in:

```
                                  user:42:session inserted at height 2
                                  predecessors at L0, L1: u:42

   level 3:   HEAD ─────────────────────────────────────► u:42 ─────────────────────► NIL
   level 2:   HEAD ─────────────► k:7 ─────────────────► u:42 ─────────────────────► NIL
   level 1:   HEAD ──► a:1 ─────► k:7 ─────► m:9 ──────► u:42 ──► user:42 ─► z:99 ──► NIL
   level 0:   HEAD ──► a:1 ► c:3 ► k:7 ► l:8 ► m:9 ► t:1 ► u:42 ──► user:42 ─► z:99 ──► NIL
                                                                    ▲
                                                            two CAS pointer swings,
                                                            one per touched level
```

That's the whole game: search top-down, link bottom-up. Two pointer swings, no rebalancing, and a writer on `a:1` doesn't contend with a writer on `z:99` — they touch disjoint nodes.

### Why this matters at flush time

When the active memtable hits its size threshold (typically 64 MB in RocksDB) and gets sealed (§6), the flusher just walks **level 0, left to right**, and streams every key/value into an SSTable file:

```
   level 0:   HEAD ──► a:1 ──► c:3 ──► k:7 ──► l:8 ──► m:9 ──► t:1 ──► u:42 ──► user:42 ──► z:99 ──► NIL
                                              │
                                              │ one in-order pass, O(n)
                                              ▼
                                    SSTable on disk (sorted)
```

The sort is already paid for. There's no quicksort, no external merge, no temporary scratch space. The choice of skiplist quietly made the flush almost free — that's the kind of compounding design decision staff candidates are expected to notice.

### Real-world implementations

- **RocksDB** uses an arena-allocated, lock-free skiplist (`InlineSkipList`) — keys live in a bump-allocated buffer, so a flush can throw away the whole arena in one shot instead of `free()`-ing every node.
- **LevelDB** uses a simpler single-writer skiplist (insertions are serialized; reads are lock-free).
- **Cassandra**'s on-heap memtable wraps Java's `ConcurrentSkipListMap`.

Different languages, different concurrency models — same data structure, for the same reasons.

Our key now sits at a random height in the active memtable, durable in the WAL behind it, ready to be read. The question almost asks itself: what happens when someone tries to **read** it?

…but before we get there, the room our key lives in starts filling up.

---

## 6. The memtable fills up: seal, flush, fresh start

Our key has been in the active memtable for about twenty minutes. In that window, the database has been ingesting writes from every other client too — session refreshes, cart updates, telemetry, the whole firehose. The memtable has crept from a few hundred kilobytes to its configured size limit. In RocksDB this defaults to 64 MB; in Cassandra it's tuned by heap size; the exact number doesn't matter — what matters is what happens at the threshold.

### The seal moment

The instant the active memtable would exceed its size limit, the engine performs a tiny atomic dance:

```
                 BEFORE                                   AFTER
   ┌─────────────────────────┐              ┌─────────────────────────┐
   │  active memtable (full) │              │  active memtable (NEW,  │
   │     ~64 MB, mutable     │   ──seal──►  │     empty, mutable)     │
   └─────────────────────────┘              └─────────────────────────┘
                                            ┌─────────────────────────┐
                                            │ immutable memtable      │
                                            │   = old active, frozen  │
                                            └─────────────────────────┘
```

Two pointer swaps under a brief lock and we're done. The full memtable is **sealed** — it will never accept another write — and a brand-new empty memtable takes its place. The WAL also rolls to a new segment, so the new memtable has its own redo log.

This is the "two memtable" trick, and it exists for one reason: **writers must never block on flush**. If we only had one memtable and it filled up, every incoming `PUT` would have to wait for the flush to finish — possibly hundreds of milliseconds while we stream 64 MB to disk. By sealing and swapping, foreground writes keep landing in the new memtable at full speed, while the sealed one becomes a background problem.

### What reads see during the gap

The sealed memtable still holds real, live data. Until it's flushed to disk, every read has to check **both** memtables:

```
   GET k :
       1. check active memtable     (newest writes)
       2. check immutable memtable  (sealed, still in RAM)
       3. fall through to disk      (next section)
       first hit wins
```

Two cheap in-memory lookups. The read path will grow more layers as we add disk tiers, but the rule never changes: **newest first, first hit wins**.

### The flush, in three steps

A background flush thread now owns the sealed memtable. Its job:

```
   1. iterate sealed memtable, level 0, left to right     (sorted, §5)
   2. stream every (k, v) into a new SSTable file in L0   (sequential write!)
   3. fsync the SSTable, then atomically update MANIFEST  (§11)
   4. discard the immutable memtable AND its WAL segment  (no longer needed)
```

Step 2 is the moment our key, `user:42:session`, **first touches disk as data** — not as a redo log entry, but as a real, indexed, durable storage record. The write is one big sequential stream of maybe 64 MB, exactly the kind of I/O the cliff in §3 told us to prefer.

Step 4 is the elegant part. Once the SSTable is durable, the data in the WAL is *redundant* — it exists in two durable places. So we delete the WAL segment that fed this memtable. The WAL is bounded; it never grows without limit. This is why an LSM tree can run forever on a finite disk despite logging every single write.

### Timeline

```
        active memtable        immutable memtable           disk
   ──────────────────────────────────────────────────────────────────▶  t
   …writes accumulating…│
                        │ SEAL  (~µs)
                        │─────► immutable ────┐
                        │                     │  flush starts
   new active accepting │                     │  (background)
   writes here ────────►│                     │■■■■■■■■■■■■
                        │                     │      │ writing SSTable
                        │                     │      │ to L0  (sequential)
                        │                     │      │
                        │                     │      ▼
                        │                     │  SSTable durable + MANIFEST swap
                        │                     │      │
                        │           ◄─────────┘      │ discard immutable
                        │           ◄────────────────┘ discard WAL segment
```

The hot path — accepting new writes — never paused. The cold path — flushing — happened in the background. Two memtables, two WAL segments, one moment of pointer-swap atomicity, and the engine has effectively *moved itself forward* without ever stopping the world.

### When flushing can't keep up: back-pressure

The two-memtable trick assumes the flusher eventually catches up. If writes arrive faster than the flusher can drain, sealed memtables pile up:

```
   active  →  immutable #3  →  immutable #2  →  immutable #1  →  flushing…
                                      (memory pressure building)
```

Every LSM engine has a knob for this. RocksDB's `max_write_buffer_number` caps how many memtables can stack up; once that ceiling is hit, the database **throttles or stalls foreground writes** — adds artificial latency to incoming `PUT`s so the flusher can catch up. It's an explicit choice to slow down writes rather than run out of RAM. Watching `db.write_stall` in production is one of the first signs that compaction (next chapter) is lagging.

### Where the key sits now

```
   in RAM:    active memtable      (new session writes from other users)
              immutable memtable   (empty — just flushed)

   on disk:   L0  ──► [ SST_001 ]
                          │
                          └── contains  "user:42:session" → "tok_9f3a…"
                              plus every other key from the sealed memtable,
                              all sorted.
```

Our key is now a row inside a single file in a single directory on the disk. That file is an **SSTable**, and it has a precise internal layout that decides whether the next `GET` takes microseconds or milliseconds. Let's open it.


