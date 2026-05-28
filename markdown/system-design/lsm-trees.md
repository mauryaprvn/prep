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

A skiplist is built up by adding "express lanes" over a plain sorted linked list. Easiest way to see it is to construct it in three moves.

**Move 1 — Start with a sorted linked list.** It satisfies C1 (sorted) and C3 (ordered scan) trivially:

```
   L0:   HEAD ─► a:1 ─► c:3 ─► k:7 ─► l:8 ─► m:9 ─► t:1 ─► u:42 ─► z:99 ─► NIL
```

But searching for `t:1` has to walk every node from the head — `O(n)`. For a memtable with millions of entries, that's hopeless.

**Move 2 — Add one express lane on top.** A second list that links every other node. To search, ride the express until you would overshoot, then drop down to the local lane:

```
   L1:   HEAD ─────────► c:3 ─────────► l:8 ─────────► t:1 ─────────► z:99 ─► NIL
                          │              │              │              │
   L0:   HEAD ─► a:1 ─► c:3 ─► k:7 ─► l:8 ─► m:9 ─► t:1 ─► u:42 ─► z:99 ─► NIL
```

Search `t:1`:
```
   L1:   HEAD ──► c:3 ──► l:8 ──► t:1   ✓                three hops
                                        ▲
                                   found at L1
```

Three hops instead of six. The express skipped over half the work.

**Move 3 — Keep adding lanes.** Each new lane skips twice as far as the one below. With `log₂(n)` lanes stacked up, search drops to `O(log n)`:

```
   L2:   HEAD ───────────────► l:8 ───────────────────► z:99 ─► NIL
   L1:   HEAD ─────────► c:3 ─────► l:8 ─────► t:1 ─────────► z:99 ─► NIL
   L0:   HEAD ─► a:1 ─► c:3 ─► k:7 ─► l:8 ─► m:9 ─► t:1 ─► u:42 ─► z:99 ─► NIL
```

That's a skiplist — *literally* a list you can skip ahead in.

### The randomization trick

There's a problem with strict "every other node" lanes: every insert or delete shifts which nodes belong to which lane, so we'd have to rebuild the upper levels on every write. Back to `O(n)`.

The skiplist invention is to **randomize the heights** instead. When a new node is created, it flips a coin to decide its height:

```
   - With probability ½, the node lives on L1 (one lane above L0).
   - If yes, flip again — with probability ½ it also reaches L2.
   - Keep flipping until a coin comes up tails.
```

The expected distribution comes out exactly the same as strict every-other:

```
   on average:   1/2  of all nodes reach L1
                 1/4  reach L2
                 1/8  reach L3
                 ...
```

Same shape, same `O(log n)` search — but each node decides its own height independently, so an insert never disturbs anyone else's height. **Zero rebalancing.**

### A real skiplist with our keys

Here's the same eight keys with heights chosen by coin flips. Notice the irregular tower heights — that's the randomization in action:

```
   L3:   HEAD ───────────────────────────────────► u:42 ──────────────► NIL
   L2:   HEAD ───────────────► k:7 ───────────────► u:42 ──────────────► NIL
   L1:   HEAD ─► a:1 ─────────► k:7 ─────► m:9 ───► u:42 ─► z:99 ──────► NIL
   L0:   HEAD ─► a:1 ─► c:3 ─► k:7 ─► l:8 ─► m:9 ─► t:1 ─► u:42 ─► z:99 ─► NIL
```

Each node is a **tower** with a `next` pointer at every level it reaches. `u:42` happens to have rolled high (height 3), so it appears on all four lanes. `c:3` came up tails immediately, so it only lives on L0.

### Searching for `t:1`, step by step

Always start at the **top-left** (HEAD on the highest lane) and walk **right** when you can without overshooting, **down** when the next key on this lane would be too big:

```
   start ─► L3 HEAD              compare HEAD.next = u:42.   u:42 > t:1 → drop
            │
            ▼ drop
            L2 HEAD              HEAD.next = k:7.   k:7 < t:1 → walk right
                  │
                  ▼ walk
            L2 k:7               k:7.next = u:42.   u:42 > t:1 → drop
            │
            ▼ drop
            L1 k:7               k:7.next = m:9.   m:9 < t:1 → walk right
                  │
                  ▼ walk
            L1 m:9               m:9.next = u:42.   u:42 > t:1 → drop
            │
            ▼ drop
            L0 m:9               m:9.next = t:1.   t:1 == target → FOUND ✓
```

Five comparisons, alternating right and down. For 1 million keys it would still only take ~20 steps instead of 500,000 — that's the `O(log n)` payoff.

### Inserting `user:42:session`

Insertion reuses the search. Walk top-left to bottom-right as before, but **remember the last node you were at on every level before dropping down** — those are the predecessors where we'll splice in the new node.

```
   predecessors discovered during the search:
       L3: HEAD     (no L3 node ≤ "user:42:session" except HEAD; u:42 is next)
       L2: u:42
       L1: u:42
       L0: u:42
```

Now flip coins for the new node's height. Say we get height 2 (so the new node lives on L0 and L1). Splice it into the `next` pointers of the recorded predecessors at L0 and L1:

```
   L3:   HEAD ─────────────────────────────────► u:42 ──────────────────────► NIL
   L2:   HEAD ───────────► k:7 ─────────────────► u:42 ──────────────────────► NIL
   L1:   HEAD ─► a:1 ─────► k:7 ─────► m:9 ─────► u:42 ─► user:42 ─► z:99 ───► NIL
   L0:   HEAD ─► a:1 ► c:3 ► k:7 ► l:8 ► m:9 ► t:1 ► u:42 ─► user:42 ─► z:99 ─► NIL
                                                              ▲
                                                       two pointer swings
                                                       (one per touched level)
```

That's the whole game: **search top-down, splice bottom-up.** No rotations, no rebalancing, and a writer touching `a:1` doesn't share memory with a writer touching `z:99` — they CAS disjoint pointer slots. That's how concurrent inserts stay cheap (constraint C2 from earlier).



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

Our key has been in the active memtable for about twenty minutes. In that window, the database has been ingesting writes from every other client too: session refreshes, cart updates, telemetry, the whole firehose. The memtable has crept from a few hundred kilobytes to its configured size limit. In RocksDB this defaults to 64 MB; in Cassandra it's tuned by heap size; the exact number doesn't matter. What matters is what happens at the threshold.

### The seal moment

The instant the active memtable would exceed its size limit, the engine performs a tiny metadata handoff:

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

![Memtable seal pointer handoff](./assets/lsm-trees/01-memtable-seal-pointer-handoff.svg)

"Pointer swap" is shorthand. The engine is not copying 64 MB of memtable data. It is changing which in-memory object the database calls **active**, while keeping the old object reachable for reads and for the background flusher.

Think of the metadata like this:

```go
type DB struct {
    mu        sync.Mutex
    active    *MemTable
    activeWAL *WALSegment
    immutable []*MemTable
}
```

At the seal point, the critical section is tiny:

```go
db.mu.Lock()

oldMem := db.active
oldMem.sealed = true

newWAL := openNextWALSegment()
newMem := NewMemTable(newWAL)

db.immutable = append(db.immutable, oldMem) // old data still visible to reads
db.active = newMem                          // future writes land here
db.activeWAL = newWAL                       // future redo records land here

db.mu.Unlock()

flushQueue <- oldMem
```

So, is this like `atomic.Pointer` or compare-and-swap in Go? Conceptually adjacent, but usually **not** the main technique. A CAS publishes one memory word atomically. This handoff needs several facts to become true together: the old memtable is sealed, readers can still find it, the flusher can own it, new writes use a fresh memtable, and those writes are logged to a fresh WAL segment. Real engines usually serialize writers or hold a short DB mutex for this metadata update. A toy engine could use `atomic.Pointer[*MemTable]` for the active pointer, but CAS alone would not make the whole handoff coherent.

The full memtable is now **sealed**. It will never accept another write. A brand-new empty memtable takes its place, and the WAL rolls to a new segment, so the new memtable has its own redo log.

This is the "two memtable" trick, and it exists for one reason: **writers must never block on flush**. If we only had one memtable and it filled up, every incoming `PUT` would have to wait for the flush to finish, possibly hundreds of milliseconds while we stream 64 MB to disk. By sealing and swapping, foreground writes keep landing in the new memtable at full speed, while the sealed one becomes a background problem.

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

### The flush, in four steps

A background flush thread now owns the sealed memtable. Its job:

```
   1. iterate sealed memtable, level 0, left to right     (sorted, §5)
   2. stream every (k, v) into a new SSTable file in L0   (sequential write!)
   3. fsync the SSTable, then atomically update MANIFEST  (§13)
   4. discard the immutable memtable AND its WAL segment  (no longer needed)
```

Step 2 is the moment our key, `user:42:session`, **first touches disk as data**: not as a redo log entry, but as a real, indexed, durable storage record. The write is one big sequential stream of maybe 64 MB, exactly the kind of I/O the cliff in §3 told us to prefer.

Step 4 is the elegant part. Once the SSTable is durable, the data in the WAL is *redundant*, because it exists in two durable places. So we delete the WAL segment that fed this memtable. The WAL is bounded; it never grows without limit. This is why an LSM tree can run forever on a finite disk despite logging every single write.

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

The hot path, accepting new writes, never paused. The cold path, flushing, happened in the background. Two memtables, two WAL segments, one short metadata handoff, and the engine has effectively *moved itself forward* without ever stopping the world.

### When flushing can't keep up: back-pressure

The two-memtable trick assumes the flusher eventually catches up. If writes arrive faster than the flusher can drain, sealed memtables pile up:

```
   active  →  immutable #3  →  immutable #2  →  immutable #1  →  flushing…
                                      (memory pressure building)
```

Every LSM engine has a knob for this. RocksDB's `max_write_buffer_number` caps how many memtables can stack up; once that ceiling is hit, the database **throttles or stalls foreground writes**. It adds artificial latency to incoming `PUT`s so the flusher can catch up. It's an explicit choice to slow down writes rather than run out of RAM. Watching `db.write_stall` in production is one of the first signs that compaction (next chapter) is lagging.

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

---

## 7. Inside an SSTable

"SSTable" is short for **Sorted String Table**. Two words doing all the work: *sorted* (keys are stored in ascending order) and *table* (it's a single self-contained file with everything needed to find a key inside it). The format was popularised by Google's Bigtable paper and is now the de-facto on-disk shape for every LSM engine in production.

### The file, end to end

An SSTable is one immutable file laid out as a series of regions. Reading from low offset to high offset:

```
   ┌─────────────────────────────────────────────────────────┐  offset 0
   │  Data block 1     "a:1"  "c:3"  "k:7"   …               │   ~4–64 KB,
   │  ─────────────────────────────────────                  │   compressed
   │  Data block 2     "l:8"  "m:9"  "t:1"   …               │   (snappy/zstd/lz4)
   │  ─────────────────────────────────────                  │
   │  Data block 3     "u:42" "user:42:session" "z:99" …     │  ◀── our key
   │  ─────────────────────────────────────                  │      lives here
   │  …                                                      │
   │  Data block N                                           │
   ├─────────────────────────────────────────────────────────┤
   │  Filter block    bloom filter for every key in file     │   §9
   ├─────────────────────────────────────────────────────────┤
   │  Index block     (first_key_of_block_i → offset_i)      │   sparse:
   │                  one entry per data block, not per key  │   1 per block
   ├─────────────────────────────────────────────────────────┤
   │  Metadata        compression codec, key count,          │
   │                  min/max key, creation time, …          │
   ├─────────────────────────────────────────────────────────┤
   │  Footer          fixed-size, magic number,              │   end of file
   │                  pointers to index + filter blocks      │
   └─────────────────────────────────────────────────────────┘  EOF
```

Three properties make this layout work:

1. **Read from the back.** The footer is at a known fixed offset from EOF. From it you learn where everything else lives. One small read bootstraps the file.
2. **The index is sparse.** It records the *first key* of each data block, not every key. For an SST with millions of keys and 4 KB blocks, the index is tiny — kilobytes — and lives in RAM (cached) for the file's whole life.
3. **The unit of I/O is a block, not a key.** Even to read one key, you read one whole block (typically 4–64 KB). This is deliberate: a single block read is one sequential disk access, and the surrounding keys may be useful for range scans.

### Point lookup, in three reads

To find `user:42:session` in an SSTable already opened by the engine:

```
   step 1   already in RAM:  footer + index block + filter block
                              (loaded once, cached forever)

   step 2   filter.probe("user:42:session")
             ├─ "definitely not here" → return MISS, done       (§9)
             └─ "possibly here"       → continue

   step 3   binary-search the index
             └─ find: "u:42" starts block 3, "z:99" starts block 4
                so the key, if present, is in block 3.

   step 4   read block 3 from disk (one sequential ~16 KB read)
             linear-scan block 3 for the key.
             return value (or MISS if not found).
```

Steady-state cost: **one disk read per point lookup**, regardless of file size. The footer, index, and filter are all in memory; only the data block has to come off disk — and even that's often in the OS page cache.

### Why immutability is a feature

The file is **written once, never modified**. That single property gives us:

- **No locking on reads** — readers can stream through any block at any offset without coordinating.
- **Cheap caching** — a block at offset X today is the same block at offset X tomorrow.
- **Safe concurrent compaction** — a background thread can read this file while it's being merged into a new one; no torn-write risk.
- **Trivial replication** — copy the file once; you're done forever.

The downside, of course, is that an "update" can't modify this file; it has to live in a *newer* SSTable that shadows this one. That's the trade we accepted in §3, and the bill arrives during compaction (§11).

### Where our key lives now

```
   L0/SST_001.sst
       │
       └─ block 3 contains:  …  "u:42" → …  "user:42:session" → "tok_9f3a…"  …
   index block         (in RAM):    "a:1" → blk1, "l:8" → blk2, "u:42" → blk3, …
   filter block        (in RAM):    bloom over every key in SST_001
   footer              (cached):    points to the above
```

The file is sealed. The key is sorted, indexed, and filtered. We are ready for the question we've been deferring: what happens when somebody asks for this key back?

---

## 8. The read path: a GET fires

09:34:11 UTC. Twenty minutes after the original `PUT`, the user reloads their dashboard. Some service calls:

```go
val := db.Get("user:42:session")
```

The database now has to find the key. Unlike the write — which always lands in exactly one place (the active memtable) — the read could be in *any* tier, and the engine must search them in **age order, newest first, returning the first hit**.

### The full read path, as a waterfall

```
   GET("user:42:session")

   ┌─────────────────────────────────────────────────────────────┐
   │  1.  Active memtable           skiplist lookup, O(log n)    │  RAM
   │      hit? → return value                                    │
   ├─────────────────────────────────────────────────────────────┤
   │  2.  Immutable memtable(s)     skiplist lookup              │  RAM
   │      hit? → return value                                    │
   ├─────────────────────────────────────────────────────────────┤
   │  3.  L0 SSTables               check EVERY file in L0       │  disk
   │      (overlapping ranges)      newest-first by file_id      │
   │      hit? → return value                                    │
   ├─────────────────────────────────────────────────────────────┤
   │  4.  L1 SSTables               at most ONE file can contain │  disk
   │      (non-overlapping)         our key (binary search on    │
   │      hit? → return value       per-level key ranges)        │
   ├─────────────────────────────────────────────────────────────┤
   │  5.  L2, L3, … Ln              same: one file per level     │  disk
   │      hit? → return value                                    │
   ├─────────────────────────────────────────────────────────────┤
   │  miss → return NOT_FOUND                                    │
   └─────────────────────────────────────────────────────────────┘
```

Two things make this work: every level (except L0) is partitioned into non-overlapping files, so we know at most one file per level can hold a given key. And the engine keeps each level's key ranges in memory, so finding the candidate file is a binary search, not a scan.

### How many places might we look?

In a steady-state RocksDB-style configuration:

```
   1  active memtable                  +  1 RAM lookup
   0–1  immutable memtable(s)          +  0–1 RAM lookups
   up to 4  L0 SSTables                +  up to 4 disk-tier probes
   1  L1 SSTable                       +  1 disk-tier probe
   1  L2 SSTable                       +  1 disk-tier probe
   …                                   …
   1  L6 SSTable                       +  1 disk-tier probe
   ────────────────────────────────────────────────────────────
   ≈ 10 distinct SSTables might claim "the key could be in me"
```

That count is **read amplification** — the number of places the engine has to look on disk for a single key. And it grows as the database grows: more data → more levels → more SSTables to consult.

If each of those 10 SSTables required a real block read from disk, a single `GET` would do 10 random I/Os, putting us back on the wrong side of §3's cliff. That's the price the design has been quietly accumulating since we accepted the LSM trade.

### Where the key actually is

Our key was written ~20 minutes ago. Plenty has happened since:

```
   1.  active memtable        ──  no, never written here again
   2.  immutable memtable     ──  empty / absent
   3.  L0/SST_001.sst         ──  YES — written by the flush in §6
       L0/SST_002.sst              (newer, doesn't contain our key)
       …
   4–6  L1, L2, L3 …          ──  no (not compacted yet)
```

So the answer lives in L0/SST_001. To know that without checking every other file, we need a cheap way to **rule files out** before doing any disk I/O. That cheap way is the one piece of the diagram in §2 we haven't opened yet: the bloom filter.

---

## 9. Bloom filters: skipping SSTables in nanoseconds

The read path's enemy is the question "*could* this key be in this file?" If the only honest way to answer is "open the file and look," every level costs a disk read. A **bloom filter** answers a weaker but vastly cheaper question:

> Is this key **definitely not** in this set?

If the answer is yes, we skip the file entirely. If the answer is "maybe," we fall through to the real lookup. False positives waste a disk read; false negatives never happen.

### The mechanism, in one diagram

A bloom filter is a bit array of `m` bits and `k` independent hash functions. To insert a key, hash it `k` ways and set those `k` bits to 1. To probe a key, hash it `k` ways and check if **all** `k` bits are 1. If any is 0, the key was never inserted.

```
   Insert "user:42:session"  with  k = 3 hash functions, m = 16 bits

      h1("user:42:session") = 2
      h2("user:42:session") = 7
      h3("user:42:session") = 13

   bit:     0  1  2  3  4  5  6  7  8  9 10 11 12 13 14 15
            ┌──┬──┬──┬──┬──┬──┬──┬──┬──┬──┬──┬──┬──┬──┬──┬──┐
   before:  │0 │0 │0 │0 │0 │0 │0 │0 │0 │0 │0 │0 │0 │0 │0 │0 │
            └──┴──┴──┴──┴──┴──┴──┴──┴──┴──┴──┴──┴──┴──┴──┴──┘
                       ▲           ▲                 ▲
                      set         set               set

            ┌──┬──┬──┬──┬──┬──┬──┬──┬──┬──┬──┬──┬──┬──┬──┬──┐
   after:   │0 │0 │1 │0 │0 │0 │0 │1 │0 │0 │0 │0 │0 │1 │0 │0 │
            └──┴──┴──┴──┴──┴──┴──┴──┴──┴──┴──┴──┴──┴──┴──┴──┘
```

To probe `"cart:99"`, hash it three ways, check those bits. If `h2("cart:99") = 5` and bit 5 is 0, we are 100% certain the key was never inserted. Done in nanoseconds, no disk touched.

### What lives in an LSM bloom filter

Every SSTable carries a bloom filter over **all the keys in that file**, built at flush time and stored in the filter block (§7). It's tiny: typically **~10 bits per key**, giving roughly a **1% false-positive rate**. A 64 MB SSTable with a million keys spends about 1.25 MB on its filter — small enough that filter blocks for all live SSTables are typically pinned in RAM.

The bit budget is a knob. Pay more bits, get a lower false-positive rate:

```
   bits per key       false-positive rate     memory cost (per 1M keys)
   ───────────────────────────────────────────────────────────────────
        6                  ~6%                       ~750 KB
       10                  ~1%                       ~1.25 MB    ◀ default
       16                  ~0.05%                    ~2 MB
       20                  ~0.005%                   ~2.5 MB
```

### What it does to the read path

Take our 10-SSTable read path from §8 and add a bloom probe in front of every disk read:

```
   GET("cart:99")        ← a key that DOES NOT exist anywhere

   without bloom filters                 with bloom filters
   ─────────────────────                 ──────────────────────────────
   active memtable    miss               active memtable      miss
   L0 SST_004         disk read, miss    L0 SST_004  bloom →  "no"
   L0 SST_003         disk read, miss    L0 SST_003  bloom →  "no"
   L0 SST_002         disk read, miss    L0 SST_002  bloom →  "no"
   L0 SST_001         disk read, miss    L0 SST_001  bloom →  "no"
   L1 SST             disk read, miss    L1 SST      bloom →  "no"
   L2 SST             disk read, miss    L2 SST      bloom →  "no"
   …                  …                  …                    …
   L6 SST             disk read, miss    L6 SST      bloom →  "no"
   ─────────────────────                 ──────────────────────────────
   ≈ 10 disk reads                       0 disk reads, ~10 ns of hashing
```

For keys that **don't exist**, bloom filters reduce the read cost from ~10 disk I/Os to ~0. That's the difference between a database that can serve 1,000 negative lookups per second and one that can serve a million.

For keys that **do exist**, bloom filters still help — every level except the one holding the key answers "no," so the lookup short-circuits at the first match. In the typical case, a successful `GET` costs **one bloom hit + one disk read**, no matter how many levels deep the data lives.

### The catch

Bloom filters have two limitations a staff candidate should be able to name:

1. **They only work for point lookups.** A range scan (`SCAN("user:42:*")`) can't be bloom-filtered — you have to actually walk every file whose key range overlaps the prefix. Prefix bloom filters mitigate this for some workloads, but the underlying truth stands: bloom filters are a *point-lookup* optimization.
2. **They cost memory.** Filter blocks for all live SSTables are typically kept in RAM. At 10 bits per key, a 1 TB database with 1 KB average keys has 10⁹ keys → ~1.25 GB of filter just to do its job. This is one of the silent reasons LSM engines feel "RAM-hungry" in production.

Without bloom filters, the LSM design would be lopsided: cheap writes paid for by expensive reads. With them, the read path stays at roughly one disk seek per `GET` even as the database grows by orders of magnitude. They're the single optimization that makes the whole architecture viable.

Our `GET` finds its hit in L0/SST_001 after exactly one bloom probe (positive) and one block read. The value comes back to the client in well under a millisecond. But the user isn't done — they're about to do something that creates the most interesting problem in the entire LSM machine.

---

## 10. Levels and the L0 overlap problem

We have one SSTable on disk so far. Real workloads produce dozens of them per minute. If they all sat in a flat directory and the read path scanned them linearly, we'd be back to scanning a haystack. The fix is to arrange SSTables into a **leveled pyramid** with one structural rule that changes everything.

### The pyramid

```
                 ┌──────────────┐
   L0    new ──▶ │ SST SST SST  │   may overlap in key range
                 │ SST SST      │   small (~64 MB each, ~4 files)
                 └──────────────┘
                        │ compaction
                        ▼
                 ┌────────────────────────────┐
   L1            │ SST | SST | SST | SST      │   ~256 MB total
                 └────────────────────────────┘   NON-overlapping
                        │
                        ▼
                 ┌────────────────────────────────────────────┐
   L2            │ SST|SST|SST|SST|SST|SST|SST|SST|SST|SST    │   ~2.5 GB total
                 └────────────────────────────────────────────┘   NON-overlapping
                        │
                        ▼

   L3            ~25 GB,  ~80 files, non-overlapping
   L4            ~250 GB, ~800 files
   L5            ~2.5 TB
   L6            ~25 TB     ← bottom level, oldest data
```

Two rules govern the shape:

1. **Each level is ~10× the size of the one above.** This is the `level multiplier T`, configurable (RocksDB defaults to 10). It bounds the total number of levels: even at 25 TB, we only need 7 levels.
2. **Within L1 and below, files are partitioned by key range and never overlap.** L1's first file might cover `[a, e]`, the second `[e, k]`, the third `[k, q]`, and so on, like tiles on a floor. The union covers the whole keyspace; no key appears in two files at the same level.

The second rule is the powerful one. It's the reason the read path in §8 could say *"at most one file per level can contain our key"* — a binary search on the per-level key-range table lands us on the single candidate file, no scanning.

### Why L0 breaks the rule

L0 is the one level where files **can overlap**. Why? Because L0 files are produced directly by memtable flushes, and consecutive memtables almost always cover overlapping key ranges:

```
   memtable_1 flushed at t=0    →   L0/SST_001  keys: { a:1, k:7, u:42, user:42:session, z:99 }
   memtable_2 flushed at t=60s  →   L0/SST_002  keys: { b:2, k:7,  user:42:session, w:5 }
   memtable_3 flushed at t=120s →   L0/SST_003  keys: { c:3, p:1, user:42:session, y:8 }
```

`k:7` appears in two L0 files. `user:42:session` appears in three. Reading L0 means checking *every* file (bloom-gated, but every file), because we don't know which ones hold a candidate.

We accept this messy layer for one reason: **flushes must be cheap and synchronous-with-no-extra-work**. If flushing had to merge with existing files, it would block the memtable handoff (§6) and write-stall the database. So L0 absorbs the chaos, and a background job pushes that chaos down into the orderly tiles below.

That background job is **compaction**, and choosing how it runs is the single most consequential tuning decision in any LSM engine.

---

## 11. Compaction: paying back the debt

Every cheap thing we did earlier created debt. We appended to the WAL instead of rewriting data pages. We flushed memtables into L0 without merging. We kept old versions and tombstones because SSTables are immutable.

**Compaction is the cleanup worker.** It turns many messy, overlapping, versioned files into fewer cleaner files. But the hard part is not the word "merge." The hard part is the policy question: **which files should we merge, and what invariant should the next level maintain?**

```
   CHOOSE    input SSTables that are too many, too old, or overlapping
   MERGE     their sorted streams by key
   KEEP      the newest visible version, plus tombstones that are still needed
   PUBLISH   new SSTables through one MANIFEST edit
   DELETE    old SSTables after the new version is durable
```

If you can say one sentence in an interview, say this:

> Compaction is a background merge that pays down read debt, space debt, and delete debt, then uses the MANIFEST to atomically swap old files for new files.

### The three debts

| Debt | What caused it | What compaction fixes |
|------|----------------|-----------------------|
| **Read debt** | L0 files overlap, so a read may check many files. | Merge overlapping ranges so lower levels have at most one candidate file per key. |
| **Space debt** | Old versions stay on disk after overwrites. | Drop versions that no live snapshot can still see. |
| **Delete debt** | Tombstones hide data but do not immediately free space. | Drop shadowed data, then later drop the tombstone itself when it reaches a level where no older copy can remain. |

This is why compaction is not optional. Without it, writes stay fast for a while, then reads get slower, disk usage grows, and deletes do not really reclaim space.

Do not picture compaction as one generic background box. Picture two different strategies.

### Strategy A: size-tiered compaction

Mental picture: **runs become bigger, but overlap is tolerated.**

![Size-tiered compaction](./assets/lsm-trees/02-size-tiered-compaction.svg)

Size-tiered compaction waits until it has several SSTables of roughly the same size. Then it merges that whole batch into one larger SSTable in the next tier. Cassandra's traditional compaction strategy follows this shape.

```
   L0:  [16M] [16M] [16M] [16M]
                  |
                  |  merge the whole batch
                  v
   L1:  [64M]

   L1:  [64M] [64M] [64M] [64M]
                  |
                  v
   L2:  [256M]
```

The key detail is that those same-sized files can overlap in key range. Four 16 MB files might all cover `a..z`, because each one came from a different flushed memtable. Size-tiered compaction accepts that mess until enough similar files accumulate.

Why it helps writes: a user byte gets rewritten only when its run joins a bigger batch. It does not get constantly pushed through carefully maintained level tiles. That keeps write amplification lower and makes this strategy attractive for logs, metrics, time-series ingest, and write-heavy Cassandra-style workloads.

Why it hurts reads and space: old versions can sit in sibling runs for a long time. A point lookup may need to ask several files in the same tier, and the disk may hold multiple stale copies of the same logical key until a large merge finally happens.

The interview sentence:

> Size-tiered compaction batches similar-sized overlapping runs. It is write-friendly, but it pays with higher read amplification, higher space amplification, and burstier compaction work.

### Strategy B: leveled compaction

Mental picture: **lower levels are floor tiles, and a key belongs to at most one tile per level.**

![Leveled compaction](./assets/lsm-trees/03-leveled-compaction.svg)

Leveled compaction keeps L1 and below partitioned by non-overlapping key ranges. When a file from level `L_i` needs to move down, the compactor finds only the files in `L_{i+1}` whose ranges overlap it. It merges that local range and writes replacement tiles back into `L_{i+1}`.

```
   L1 overflow:        [e-k]

   L2 before:   [a-c] [c-e] [e-h] [h-k] [k-m] [m-p]
                              ^     ^
                              |_____|
                         overlap with [e-k]

   merge:       [e-k] + [e-h] + [h-k]

   L2 after:    [a-c] [c-e] [e-g] [g-j] [j-k] [k-m] [m-p]
```

The key detail is the invariant after compaction: within a lower level, files do not overlap. That is why a point lookup can binary-search the level's file ranges and consult at most one file in L1, one file in L2, one file in L3, and so on.

Why it helps reads and space: stale versions are cleaned up more continuously, and the lower levels stay range-partitioned. The database spends background I/O to keep the read path predictable.

Why it hurts writes: a long-lived byte is rewritten again and again as it moves through levels. With a level multiplier near 10, leveled compaction often turns one user byte into roughly ten physical bytes over its lifetime. That is not a bug; that is the price paid to keep reads and space tight.

The interview sentence:

> Leveled compaction keeps each lower level non-overlapping. It is read-friendly and space-friendly, but it pays with higher write amplification and constant background I/O.

### The RUM trade-off

Compaction is where the RUM trade-off becomes visible:

| Axis | Question it asks |
|------|------------------|
| **Read amplification** | How many SSTables might a `GET` or range scan consult? |
| **Write amplification** | How many physical bytes do we write per user byte? |
| **Space amplification** | How many disk bytes do we keep per live byte? |

The two common strategies pick different pain:

| Strategy | Best memory hook | Wins on | Pays with |
|----------|------------------|---------|-----------|
| **Size-tiered** | Batch similar files into bigger files. | Write amplification | Read amplification, space amplification, bursty compactions |
| **Leveled** | Keep lower levels as non-overlapping tiles. | Read and space amplification | Write amplification, constant background I/O |

There is no universally best compaction strategy. For write-heavy logs and time-series ingest, size-tiered is often the right bias. For low-latency point lookups, leveled is often the right bias. Mixed workloads usually use hybrids, for example leveled near the top and more tiered behavior near the bottom.

### What our key sees

Twenty minutes after we wrote `user:42:session`, L0 has become crowded. A leveled compaction picks `SST_001`, finds the overlapping files in L1, and runs the five verbs:

```
   CHOOSE:
      L0/SST_001        contains "user:42:session" -> "tok_9f3a..."
      L0/SST_004
      L1/SST_017        overlaps the selected key range
      L1/SST_018        overlaps the selected key range

   MERGE:
      stream all records in sorted key order

   KEEP:
      "user:42:session" -> "tok_9f3a..." survives
      because no newer version or tombstone exists yet

   PUBLISH:
      MANIFEST adds L1/SST_201, L1/SST_202, L1/SST_203
      MANIFEST removes L0/SST_001, L0/SST_004, L1/SST_017, L1/SST_018

   DELETE:
      old files are unlinked after the manifest edit is durable
```

Our key has moved one tier deeper. The L0 mess is cleaner. The important correction is that "background" does not mean "free": foreground requests usually do not wait for the merge itself, but compaction can still steal disk bandwidth, fill worker queues, and eventually trigger write stalls if it falls behind.

---

## 12. Overwrites, versions, deletes, tombstones

So far our key has been static — written once, read back, shuffled down a level. The interesting questions only show up when keys **change** and **disappear**. And LSM's answer to both is the same: don't modify anything, just **write something newer**.

### Overwrite: the user refreshes their session

09:44:02 UTC. The session is about to expire. The service writes a refreshed token:

```go
db.Put("user:42:session", "tok_b8c2…  exp=10:14:02Z")
```

The new value follows the same write path as the original. It lands in the active memtable. The WAL captures it. The old value is still sitting in L1/SST_202 from §11. Now **two records for the same key exist at the same time**:

```
   memtable :   "user:42:session" → "tok_b8c2…"    seqno = 12,481  (newer)
   L1 SST   :   "user:42:session" → "tok_9f3a…"    seqno =  9,001  (older)
```

How does the database know which one to return on the next `GET`? Two mechanisms work together, but they solve different problems:

1. **Sequence numbers.** Every write gets a monotonically increasing 64-bit `seqno` assigned at commit time. Records are stored as `(key, seqno, value)` internally, not just `(key, value)`.
2. **Newest-first read path.** The waterfall in §8 already searches in age order — memtable before L0, L0 before L1, and so on. The first hit wins, and within an SSTable, multiple versions of the same key are sorted by `(key ASC, seqno DESC)`, so the newest version sits first.

The common trap is thinking the second point makes the first unnecessary. It does not.

The read path gives a **rough place order**: check newer places before older places. The sequence number gives an **exact version order**: among records with the same user key, which write happened later?

| Ordering | What it answers | Why it is not enough alone |
|----------|-----------------|----------------------------|
| `memtable -> L0 -> L1 -> ...` | Which storage area should the read try first? | Compaction can move versions around, and multiple versions can end up in the same SSTable. |
| `(key ASC, seqno DESC)` | For this exact key, which record is newest? | It needs the `seqno`; sorting by `key` alone cannot order two versions of the same key. |

Picture an SSTable after compaction:

```
   internal sort order:

   ("user:42:session", seqno=12481) -> "tok_b8c2..."
   ("user:42:session", seqno= 9001) -> "tok_9f3a..."
```

Both records have the same user key. If the file were sorted only by `key`, the database would know these records belong together, but not which one represents the later write. The `seqno` is what turns "same key" into "newer version first."

This becomes essential in three places:

| Situation | Why the `seqno` is needed |
|-----------|---------------------------|
| **Compaction** | It merges records from many files and levels. It needs a total version order to keep the newest live version and drop stale ones. |
| **Snapshots** | A snapshot must return the newest version with `seqno <= snapshot_seqno`, not simply the newest version overall. |
| **Tombstones** | A delete is just another version. A tombstone at seqno 14,902 hides values below it, but must not hide a future value above it. |

So the staff-level answer is: **newest-first search reduces how much we look at; sequence numbers define correctness once versions collide.**

A `GET` finds the memtable record (seqno 12,481), returns the new token, and never even looks at L1. The old version is *shadowed*: still on disk, still reachable in principle, but invisible to the present.

### Snapshots fall out for free

Because every record carries its own sequence number, a **snapshot** is just a number you remember:

```
   snapshot_at_seqno = 10,000

   GET("user:42:session") under snapshot
        → return the newest version with seqno ≤ 10,000
        → that's the seqno 9,001 record:  "tok_9f3a…"
```

No copy-on-write, no extra file, no extra structure. The snapshot is a single integer that tells the read path "ignore anything newer than me." MVCC and point-in-time reads in RocksDB, Cassandra, CockroachDB, TiKV — all use this mechanism. It's a quietly elegant consequence of storing versions instead of mutating them.

### Delete: the token expires

10:14:02 UTC. A background sweeper notices the session has expired:

```go
db.Delete("user:42:session")
```

The file containing the key is immutable. We can't reach in and erase the record. Instead, we write a **tombstone** — a record with a special type that says "this key is deleted as of this sequence number":

```
   memtable :   "user:42:session" → TOMBSTONE      seqno = 14,902  (newest)
   L1 SST   :   "user:42:session" → "tok_b8c2…"    seqno = 12,481  (overwrite)
   L1 SST   :   "user:42:session" → "tok_9f3a…"    seqno =  9,001  (original)
```

A `GET` walks the read path, hits the tombstone first, and returns `NOT_FOUND`. Done — to the user, the key is gone, even though three records still live on disk.

```
   wire format of a tombstone record:
        { key, seqno, type=DELETE }      ← no value, just metadata
```

### Range deletes (the staff-level footnote)

A single tombstone covers one key. To delete a whole range — `"user:42:*"` when a user is offboarded, or all telemetry older than 30 days — you'd otherwise write millions of point tombstones. RocksDB and friends offer a **range tombstone**: a single record that says "every key in `[start, end)` is deleted as of seqno N." It's stored separately from the data blocks and is consulted on every read of that key range. Cheap to write, cheap to read, expensive only when the actual data finally gets compacted away.

### When does the data actually get freed?

This is the sharp question. A tombstone is just another write — it propagates through the same flush + compaction pipeline. The data it shadows only **disappears** when a compaction encounters both the tombstone *and* every older version it shadows, and is confident no older snapshot could still need them.

```
   compaction sees:
       "user:42:session" → TOMBSTONE        seqno 14,902
       "user:42:session" → "tok_b8c2…"      seqno 12,481
       "user:42:session" → "tok_9f3a…"      seqno  9,001

   the compactor emits:
       "user:42:session" → TOMBSTONE        seqno 14,902     (only — older versions dropped)
```

The two old values are gone. Disk space reclaimed. But notice: the tombstone itself survives — because in higher-numbered SSTables not part of this compaction, an even older version of the key might still exist. Only when the compaction reaches the **bottom level** can the engine be sure no shadow remains, and only then is the tombstone itself dropped.

Two practical consequences staff candidates should know:

1. **Deletes are not immediate.** Disk usage may not drop right away. If you delete a TB of data, it can take hours or days of compaction before the space actually returns. This is why `compaction_pri` and manual compaction APIs exist.
2. **Tombstone scans are slow.** A range scan over a heavily-tombstoned range pays for every tombstone it walks past. Workloads that do many deletes followed by many scans (queues built on KV, for example) can degrade pathologically — the "phantom queue" problem. The fix is usually a major compaction or a smarter key design that lets you drop the whole range.

Our key is now logically gone, but its three records (original, overwrite, tombstone) are still floating across the levels, waiting for their next compaction to thin them out, and a final compaction at the bottom to forget them entirely. The key's life is winding down — but before we finish the story, we owe one piece of the original map we haven't unpacked: how the database keeps track of which SSTables are even *alive*.

---

## 13. The MANIFEST: who's alive, who's gone

After everything we've watched happen — flushes producing SSTables, compactions producing new ones and obsoleting old ones, levels filling and draining — a basic question lingers: **how does the database, on restart, know which of the hundreds of `.sst` files in its directory are still in use?**

The answer can't be "ask the filesystem," because half-finished compactions can leave orphan files. And it can't be "scan every file and figure it out," because that's exactly the slow boot you're trying to avoid. The answer is: a single dedicated log of every structural change, called the **MANIFEST**.

### Structure on disk

A live LSM database directory looks roughly like this:

```
   /db/
   ├── 000123.log              ← active WAL
   ├── 000118.sst   L0
   ├── 000119.sst   L0
   ├── 000111.sst   L1
   ├── 000112.sst   L1
   ├── 000098.sst   L2
   ├── …
   ├── MANIFEST-000045         ← the source of truth
   └── CURRENT                 ← a tiny file: contains "MANIFEST-000045\n"
```

`CURRENT` is one filename. `MANIFEST-000045` is a log of every structural change ever made to the database — flushes, compactions, level multiplier changes, the lot. Each entry is a **VersionEdit**: a small record like

```
   VersionEdit {
       new_files:     [ (level=1, file=120, range="m..p", smallest_seqno=…, largest_seqno=…), … ]
       deleted_files: [ (level=0, file=98),  (level=1, file=99), … ]
       log_number:    123        ← the WAL segment that supersedes prior WALs
       next_file:     124
       last_sequence: 15001
   }
```

To get the current state of the database, the engine reads `CURRENT`, opens the named MANIFEST file, and **replays** every VersionEdit from start to finish. The result is a `Version` object — the canonical list of live SSTables at each level, with their key ranges and sequence numbers. That `Version` is exactly the data structure the read path in §8 uses to know what to consult.

### Why this is the right shape

Three properties matter:

1. **Atomic structural change.** A compaction that swaps three input files for two output files is a single VersionEdit. Either every other process sees the old set or the new set; never a torn middle. The actual write is one append + one fsync.
2. **CURRENT is the only mutable pointer.** Switching from MANIFEST-45 to MANIFEST-46 (after periodic rolling) is a one-line atomic rename. Filesystems guarantee rename atomicity, so the cutover never leaves the database in a half-state.
3. **Recovery is bounded.** On boot you replay one MANIFEST file (megabytes) and one WAL segment (tens of MB) — not the entire SSTable tree. Even a 25 TB database boots in seconds.

### The full crash recovery dance

We can now state the complete recovery procedure, gluing together every section so far:

```
   on startup:

   1.  read CURRENT                                                          §13
       └─ open MANIFEST-XXX
       └─ replay VersionEdits → Version V (list of live SSTables per level)

   2.  for each unflushed WAL segment listed in V:                           §4
       └─ open the WAL
       └─ replay every record into a fresh memtable

   3.  open every live SSTable in V                                          §7
       └─ mmap or buffer-cache its footer + index + filter blocks

   4.  open for business — accept reads and writes                           §8
```

That's the whole engine, restartable from one MANIFEST file and a handful of WAL segments. The hundreds of SSTables on disk could be in any state of recency — half-compacted leftovers, fully obsolete files waiting to be deleted, brand-new files from the last flush — and none of it matters. The MANIFEST is the truth; everything else is data.

The engine is now back online, our deleted key's tombstone is sitting in the memtable, and the user has long since logged out. Time to close out the story.

---

## 14. The full journey, and what you take to the interview

We started with one line of Go and a key called `user:42:session`. Here is its complete life, as a single trace:

```
   t = 0       PUT(k, v1)
                 → WAL.append; fsync                              §4
                 → memtable.insert(k, v1)        seqno=9001       §5
                 → ACK to client

   t = 20m     memtable hits 64 MB
                 → seal, swap, fresh active memtable               §6
                 → background flush
                 → L0/SST_001 written sequentially                 §6, §7
                 → WAL segment discarded

   t = 20m     GET(k)
                 → memtable miss
                 → bloom probes across L0 files                    §9
                 → SST_001 bloom hits
                 → block read, value returned                      §7, §8

   t = 40m     compaction L0+L1 → L1
                 → SST_001 merged into L1/SST_202                  §11

   t = 30m     PUT(k, v2)     [overwrite — session refresh]
                 → memtable.insert(k, v2)        seqno=12,481      §12
                 → v1 in L1 now shadowed but still on disk

   t = 1h      DELETE(k)
                 → memtable.insert(k, TOMBSTONE) seqno=14,902      §12
                 → reads now return NOT_FOUND

   t = 1h 30m  more flushes, more compactions
                 → tombstone meets v2 and v1 in a compaction       §12
                 → compactor emits: tombstone only

   t = ~6h     compaction reaches the bottom level
                 → no older shadow can exist
                 → tombstone itself dropped
                 → key forgotten, disk reclaimed                   §11, §12
```

Every move was either a sequential write or a cached read. No in-place modification. No random poke into a tree. The key's whole story is what an LSM tree is *for*.

### Tuning knobs you should be able to name

If an interviewer asks "what would you tune to fix problem X," these are the moves they're listening for:

| Symptom                              | Knob to reach for                                    | Why                                                          |
|--------------------------------------|------------------------------------------------------|--------------------------------------------------------------|
| Write throughput too low             | larger memtable, more `max_write_buffer_number`      | flushes happen less often, more group-commit per fsync       |
| `write stall` warnings               | speed up compaction (more threads), or accept lower ingest | flusher is falling behind; back-pressure is engaging         |
| Point-read latency too high          | more bloom bits/key, leveled compaction               | fewer false positives + fewer SSTables per key             |
| Range-scan latency too high          | larger block size, prefix bloom filters               | fewer block reads per scan                                  |
| Space amplification too high         | leveled compaction; smaller level multiplier          | one live copy per key per level                              |
| Write amplification too high         | tiered (or universal) compaction; larger L0           | each byte rewritten fewer times                              |
| Slow recovery on restart             | smaller WAL segments, periodic checkpoints            | less WAL to replay                                           |
| RAM usage too high                   | fewer bloom bits/key, smaller block cache, partitioned filters | bloom blocks + index blocks are the usual culprits |

### When the answer is *not* an LSM tree

Staff-level rigor includes knowing when a tool is the wrong tool. Reach for something else when:

- **Reads dominate writes by orders of magnitude and keys are random.** A B-tree's in-place updates are cheaper to read; LSM's read amplification is dead weight. (PostgreSQL, MySQL InnoDB.)
- **Strict P99/P99.9 latency on writes.** Compaction is bursty by nature. If a write must complete within 1 ms with 4-nines reliability, an LSM's write-stall risk is hard to bound. Sometimes the answer is a B-tree, sometimes an in-memory store with async durability.
- **Tiny working set, no growth.** The overhead of WAL + memtable + multiple SST tiers + filters + manifest is not worth it for a 50 MB config store. A `bolt` / `lmdb` style single-file B-tree is simpler.
- **Workloads dominated by long scans over fresh data.** A copy-on-write B-tree (like LMDB) gives you better locality for those scans because data isn't sharded across N levels.

The honest framing: LSM trees buy you cheap, durable, append-shaped writes at scale. They charge you in background CPU/IO and design complexity. When the workload matches, the trade is one of the best in systems engineering. When it doesn't, you're paying for nothing.

### The one-page cheat sheet

```
   LSM tree, in one breath:
     Buffer writes in RAM (memtable, skiplist) behind a WAL.
     Flush sealed memtables sequentially as immutable SSTables.
     Background-compact SSTables down a leveled pyramid (L0..Ln),
       merging duplicates and dropping shadowed records.
     Reads search newest-first across memtable + every level,
       bloom filters short-circuit misses,
       sparse per-block indexes locate hits with one disk read.
     Overwrites and deletes are just newer writes (tombstones for delete).
     A MANIFEST log atomically tracks the live set of SSTables;
       crash recovery = replay MANIFEST + replay tail of WAL.

   Three invariants you can recite under pressure:
     1.  Writes only move RIGHT and DOWN; nothing is ever updated in place.
     2.  Reads fan out; bloom filters and level layout make the fan-out cheap.
     3.  Every cheap foreground write has a matching background compaction cost,
         and you choose where that cost lands by picking a compaction strategy.
```

That's the engine. You've watched a single key walk through every gear of it. The next time you read RocksDB tuning docs, a Cassandra incident postmortem, or a paper on a new compaction strategy, you'll have somewhere concrete to hang every word.

The dashboard is dark. The session is forgotten. Somewhere down on L6, the last echo of `user:42:session` got merged out hours ago. The database keeps running.









