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


