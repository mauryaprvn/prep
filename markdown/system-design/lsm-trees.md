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


