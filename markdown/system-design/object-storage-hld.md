# Object Storage HLD — Design Amazon S3 (OCI Object Storage / GCS / Azure Blob)

## Interview Positioning

The interviewer is not testing whether you know the word "bucket." They are testing whether you can **separate a tiny, strongly-consistent index from a vast, immutable, erasure-coded data plane, and then defend eleven nines of durability as a number you engineer — out of redundancy, independent failure domains, and repair speed — rather than a slogan.**

A staff answer threads four claims through the whole hour:

> 1. **Two planes.** A small **index/metadata plane** maps `key → version → manifest → shard placement`. It is the *source of truth for what exists and where*, and it is strongly consistent. A massive **data plane** holds the bytes as immutable, erasure-coded shards. The planes meet only through a **manifest** — a list of shard locations. The index is kilobytes per object; the data plane is exabytes.
> 2. **Durability is engineered, not assumed.** 11 nines = **erasure coding across independent failure domains × independence × repair speed (MTTR) + continuous scrubbing.** You can derive the nines from drive AFR, the EC parameters, and how fast you reconstruct. "We keep three copies" is the senior answer; *"here is how I'd hit the durability SLO and what breaks it"* is the staff answer.
> 3. **Objects are immutable; PUT is write-new-then-commit.** A write lays down new immutable shards, *then* performs **one atomic index commit** that flips the object's current version. Readers see the old version or the new one — never a torn write. This buys read-after-write consistency, trivial caching, and safe background data movement (re-encode, re-tier, repair) without ever mutating live bytes.
> 4. **The keyspace is flat, and it is the unit of scale.** A bucket is a flat namespace; "folders" are an illusion over `/`-delimited key **prefixes**. `LIST` is a range scan over a sorted index. Writes scale with **key entropy**, not hardware — sequential keys melt one partition while the fleet idles.

Every choice below follows from those four claims. Derive the design from them and the unfamiliar parts (degraded reads, anti-entropy, lifecycle) fall out for free.

**Recognition signal (Beat 3):** you are in this bucket whenever the payload is *opaque immutable blobs* addressed by a key, the headline requirement is **extreme durability at low $/GB**, and the right answer is "strongly-consistent index over an erasure-coded, self-healing data plane." If the prompt is about *streaming media to viewers*, that is the media bucket (B4) sitting **on top of** this one. If it is about *file sync with conflict resolution*, that is B9. This note is the storage substrate both of them assume.

> **Foundations this leans on:** [Storage families](foundations/storage-families.md) (F3 — object vs block vs file), [Database storage engines](foundations/database-storage-engines.md) (F5 — the LSM/B-tree under the index), [Partitioning & sharding](foundations/partitioning-and-sharding.md) (F6 — range-partitioning the keyspace), [Distributed transactions](foundations/distributed-transactions.md) and [transaction isolation/MVCC](transaction-isolation-and-mvcc.md) (F7 — the atomic commit + versioning), [Consensus, leases, fencing](foundations/index.md) (F16 — replicating the index, fencing GC), [Bloom filters](data-structures-for-scale/bloom-filters.md) (F11 — existence checks), and Merkle trees (F15 — anti-entropy between replicas). Pre-signed URLs reuse [F4](foundations/presigned-urls-and-pre-authenticated-requests.md).

---

## 0. The Trap: Treating It As One Giant Filesystem (Or A DB With A BLOB Column)

Spend the first two minutes naming this. It is the line between a senior and a staff answer.

The naive design says: "objects are files, buckets are directories; store the blob in a big filesystem (or a `BYTEA` column), keep a row of metadata, and serve `GET` by reading the file back." Every clause breaks at scale:

| Naive move | Why it breaks | The staff move |
| --- | --- | --- |
| **Folders are a real directory tree** | A tree means deep hierarchical metadata, rename-the-subtree, and a listing that walks nodes; it does not shard | **Flat keyspace**; "folders" are key prefixes; `LIST` is a sorted range scan |
| **Store blobs in a database / one big filesystem** | A DB is sized for small mutable rows, not exabytes of immutable bytes; a single FS namespace can't span a fleet | **Split planes**: small index in a DB-like store; bytes as shards on a storage fleet |
| **Keep 3 full copies for durability** | 3× storage cost; and "3 copies" alone doesn't tell you your nines or survive correlated failure | **Erasure coding** (e.g. EC(10,4) = 1.4×) across **independent failure domains** |
| **PUT overwrites bytes in place** | A reader mid-overwrite sees a torn object; repair/re-tier can't move live bytes safely | **Immutable objects + atomic commit**; overwrite = new version + pointer flip |
| **Durability is a checkbox** | You can't defend 11 nines or know what threatens it | Derive nines from EC + failure domains + **MTTR**; scrub + repair continuously |
| **Sequential keys (timestamps) are fine** | Monotonic keys all sort into the tail partition → one hot shard | **High-entropy prefixes**; auto-split hot ranges |
| **Delete = remove the row** | Bytes linger in shards; a GC that races a commit can delete a live object | **Tombstone + versioned delete**; GC fenced behind the index commit |
| **Bytes flow client → app → disk → app → client** | The app tier becomes an exabyte proxy; one big object saturates it | Stream through a thin data path; offload direct transfer with **pre-signed URLs** |

The four properties that break the "it's just files" model:

| Property | What it forces |
| --- | --- |
| **Bytes are huge and immutable** | Erasure-code into shards; never mutate in place; cache and move freely |
| **Durability must be extreme + cheap** | EC across failure domains + scrub + fast repair; not N full copies |
| **Object *count* is astronomical** | The index itself is a partitioned, range-sharded database; small-object packing |
| **Keyspace is flat + sorted** | Range-partition by key; defend against hot prefixes; `LIST` = range scan |

If you commit to "files in directories with three copies," the interviewer hands you a trillion objects, a viral hot prefix, a silently corrupting disk, and a correlated rack failure, and watches it fall over. Name the two planes first, then design each for its own invariant.

---

## 1. Requirements

### Functional

- **PUT** an object (opaque bytes + user metadata) under a `bucket/key`; get a durable ack with an **ETag** and (if versioning on) a **version-id**.
- **GET** an object, including **range GET** (bytes `m–n`) for partial/resumable reads.
- **DELETE** an object (and, with versioning, prior versions / delete markers).
- **Multipart upload**: upload a large object as independent parts, in parallel, resumable, then complete.
- **LIST** keys in a bucket by **prefix**, ordered, paginated; roll up "subfolders" via a delimiter.
- **Versioning**: keep prior versions; a delete creates a delete marker, not a hard erase.
- **Bucket ops**: create/delete buckets, set policies (access, lifecycle, encryption, retention).
- **Pre-signed URLs** (S3) / **pre-authenticated requests** (OCI): time-boxed, capability-bearing URLs so clients transfer bytes directly.
- **Lifecycle**: transition objects between storage classes by age/access; expire them.
- **Server-side encryption** at rest; integrity via checksums.
- Adjacent (referenced, not designed here): IAM/policy evaluation, billing/metering, event notifications, cross-region replication config UI.

### Non-Functional

- **Durability:** **11 nines** (99.999999999%) for the standard class. Losing an acked object is a company-defining incident.
- **Availability:** ~4 nines for reads/writes; **reads must survive a single-AZ loss**. Durability ≠ availability — design both, separately.
- **Consistency:** **read-after-write** for new objects, and **strong** read-after-overwrite and read-after-delete (no stale or phantom reads). `LIST` reflects committed writes.
- **Latency:** small-object GET P50 tens of ms; first-byte latency dominated by index lookup + one shard fetch. Throughput-oriented for large objects (saturate the client's link).
- **Scale:** **trillions of objects**, **exabytes** of data, millions of requests/sec, single-key objects from bytes to terabytes.
- **Cost:** $/GB-month is the headline; the cheapest durable encoding that meets the SLO wins. Egress and per-request cost matter.
- **Elasticity:** capacity grows by adding storage nodes; the index grows by splitting ranges. No global rewrite to scale.

### Explicit Non-Goals (S4 — What Not To Build)

- **A filesystem.** No `rename`, no in-place append, no POSIX semantics, no atomic directory ops. (That's a different invariant — a distributed file system, GFS/HDFS-style. We expose a *key→blob* API.)
- **A CDN.** We are the **origin**; edge caching for read-hot public objects is B4/F8 layered on top.
- **Block storage.** No mountable volumes with random in-place writes (that's EBS-style).
- **Strong cross-region consistency.** Cross-region replication is **async**; we design single-region strong consistency + async geo-replication, and say so.
- **The IAM engine, billing pipeline, or KMS internals.** We define *where* authz, metering, and key management plug in; we don't design them.
- **Search inside objects.** We store opaque bytes; content indexing is a separate system fed by events.

---

## 2. Clarifying Questions (S5)

Ask three or four, then commit. These materially change the design:

| Question | Why it changes the design |
| --- | --- |
| **Durability target — 11 nines, or "good enough"?** | Sets EC parameters, number of failure domains, replication factor of the index, scrub cadence, and how much repair headroom you provision. |
| **Object size distribution — many tiny, few huge, or both?** | Tiny objects make the **index cardinality** and per-object overhead the bottleneck (pack small objects); huge objects make **EC + multipart + streaming** the bottleneck. The mix decides where you spend. |
| **Read/write ratio + hotness?** | Read-hot public objects justify a cache/CDN tier and replication for hot keys; write-heavy ingest stresses the index commit path and hot-prefix handling. |
| **Consistency — is strong read-after-overwrite required?** | If eventual is acceptable you can decouple the index; modern expectation (post-2020 S3) is **strong**, which forces the commit-in-index design. |
| **Single region or global?** | Global forces async cross-region replication, region-failover routing, and a conversation about RPO/RTO. We assume single-region strong + async geo. |
| **Compliance — WORM / retention / legal hold?** | Object Lock changes delete semantics (immutable for a retention window) and makes the control plane the audited surface. |
| **Multi-tenant isolation + QoS?** | Noisy-neighbor control: per-tenant rate limits, per-bucket partitioning, and fair-share on the storage fleet. |

For the rest of this note I assume **a single-region, strongly-consistent object store with 11-nines durability, a mixed object-size workload, versioning on, and async cross-region replication available** — i.e. "Design S3" — and call out where OCI/GCS/Azure differ only when the *shape* changes.

---

## 3. Sizing — Why Durability And Object Count Dominate

```text
Objects                          ≈ 10^12–10^13 (trillions)      → the INDEX is a big distributed DB
Total bytes                      ≈ exabytes                     → the DATA plane is the cost story
Avg object size                  ≈ wildly bimodal: KBs (logs/thumbs) + GBs (media/backups)
Request rate                     ≈ millions of req/s, read-skewed
Per-object index entry           ≈ ~1 KB (key, version, manifest, checksums, acl ref)
  10^12 objects × ~1 KB          ⇒ ~petabyte-scale INDEX → must be sharded, on its own engine

Durability budget (the headline)
  drive annual failure rate      ≈ ~2% (AFR)
  EC(10,4): lose data only if >4 of 14 shards die within one repair window
  with independent domains + minutes-scale MTTR ⇒ ~11+ nines
  ⇒ durability is bought with PARITY + INDEPENDENCE + REPAIR SPEED, not copies

Storage cost (the bill)
  3× replication  = 3.0× raw bytes
  EC(10,4)        = 1.4× raw bytes   ⇒ ~2.1× cheaper for the same-or-better durability
  ⇒ at exabyte scale, EC vs replication is a nine-figure line item
```

Two headline insights, repeated all hour:

1. **There are two scaling problems, not one.** The **bytes** are a *durability + $/GB* problem (solved by erasure coding + tiering). The **object count** is a *metadata cardinality* problem (solved by a range-partitioned index database). Junior answers see only the bytes. A trillion 4 KB objects can be a harder problem than an exabyte of 4 GB objects.
2. **Erasure coding is the dominant cost lever.** Going from 3× replication to EC(10,4) roughly halves the storage bill at constant-or-better durability. At exabyte scale that is the single biggest number in the design. Everything else (index, front-end fleet) is rounding error against raw storage + the repair/egress traffic.

If a candidate keeps three full copies of an exabyte "for durability," push back — that is the senior-vs-staff line on cost.

---

## 4. Core Entities & API

```text
Bucket        { name (globally unique), owner, region, policy, versioning,
                default_encryption, lifecycle_rules }
Object        { bucket, key, current_version_id }                 // logical pointer
Version       { bucket, key, version_id, size, etag, content_type,
                user_metadata, manifest_ref, storage_class, created_at,
                is_delete_marker }                                 // immutable once committed
Manifest      { version_id, chunk_list[], ec_scheme(k,m),
                shard_locations[{shard_id, node, az, checksum}] }  // index → data coupling
Chunk/Shard   { shard_id, bytes, checksum }                       // immutable, on a storage node
MultipartUpload { upload_id, bucket, key, parts[{n, etag, manifest_ref}], created_at }
Placement     { placement_group → set of nodes across failure domains }
```

Two things are authoritative; everything else is derived:

- **Source of truth (Beat 5):** the **committed index entries** (`Object → Version → Manifest`) and the **immutable shards** they point to. The index is the authority for *what exists, which version is current, and where the bytes live*. The shards are the bytes. Both are durable; neither is rebuildable from the other alone (the index without shards is dangling; shards without the index are unaddressable).
- **Derived, rebuildable (Beat 6):** the existence **Bloom filter**, the hot-object **read cache**, secondary **`LIST` indexes**, usage/metering rollups, and every **cross-region replica** (re-derivable by re-replicating). Lose any of these → rebuild by scanning the index.

The discipline that earns staff signal: **say which entities page someone at 3 a.m. if lost.** Lose the read cache → cold reads, no data loss. Lose the Bloom filter → rebuild from the index. Lose an **index shard** → objects in that key range are unaddressable until its replica takes over (hence the index is consensus-replicated). Lose **shards below the EC floor before repair** → actual data loss. That asymmetry is why the index runs a Raft group per shard and the data plane runs scrub-and-repair forever.

### 4.1 API Sketch

The API is small. Most calls touch only the index; only PUT/GET move bytes.

```http
# --- Object I/O ---
PUT    /{bucket}/{key}                      # body = bytes; → 200 + ETag + x-version-id
GET    /{bucket}/{key}                      # optional Range: bytes=m-n → 206 partial
HEAD   /{bucket}/{key}                      # metadata only (size, etag, class) — index-only
DELETE /{bucket}/{key}                      # versioned: writes a delete marker

# --- Multipart (large objects) ---
POST   /{bucket}/{key}?uploads             # → upload_id
PUT    /{bucket}/{key}?partNumber=N&uploadId=…   # upload one part (≥5 MB, except last); → part ETag
POST   /{bucket}/{key}?uploadId=…          # CompleteMultipartUpload(parts[]) → assembles + commits
DELETE /{bucket}/{key}?uploadId=…          # AbortMultipartUpload → GC the parts

# --- Listing & buckets ---
GET    /{bucket}?prefix=img/&delimiter=/&continuation-token=…   # ordered, paginated range scan
PUT    /{bucket}                            # create bucket (+ policy, versioning, lifecycle, SSE)

# --- Capability URLs & policy ---
#  pre-signed URL (S3) / pre-authenticated request (OCI): a signed, expiring URL that lets a
#  client PUT/GET directly, so the bytes skip your front door entirely.
```

Two API decisions carry the design: (1) **`CompleteMultipartUpload` is the publish trigger** — parts are durable as they arrive, but the object becomes visible only at the final atomic commit; (2) **pre-signed URLs push the byte transfer to the client↔storage edge**, the object-store mirror of "keep bytes off your services."

> **Same shape across clouds.** S3 *bucket/key/version/multipart/pre-signed URL* ≅ OCI *namespace+bucket/object/pre-authenticated request* ≅ GCS *bucket/object/resumable upload/signed URL* ≅ Azure *container/blob/block-blob/SAS*. The vocabulary differs; the **two-plane, EC, immutable-commit, flat-keyspace** invariant is identical. Design the invariant, then map the nouns.

---

## 5. Access Patterns

| Pattern | Frequency | Path | Notes |
| --- | --- | --- | --- |
| GET small object | very high | index lookup → 1 shard set → stream | latency = index + first shard |
| GET range / large | high | index → relevant chunks' shards | partial; resumable |
| PUT small | high | front-end → EC → place → **commit** | commit-last; read-after-write |
| PUT large (multipart) | medium, huge bytes | parallel parts → EC each → complete | resumable; parts durable on arrival |
| HEAD / metadata | very high | **index only** | no bytes touched |
| LIST by prefix | medium | **range scan** on sorted index | paginated; can be hot for big buckets |
| DELETE | medium | index tombstone/marker; GC later | bytes reclaimed asynchronously |
| Scrub + repair | continuous | background read/verify/reconstruct | the durability engine; off request path |
| Cross-region replicate | continuous | async ship committed versions | derived; eventual |
| Lifecycle transition | batched | re-tier / re-encode / expire | cost optimization; background |

The two patterns that dominate capacity planning are **GET small object** (index lookup + one shard read, the latency-critical hot path) and **scrub/repair** (the continuous background IO that *buys the nines*). Everything else is shaped around keeping those two fast and isolated.

---

## 6. Two Planes — Index (Source Of Truth) vs Data (Immutable Bytes)

This is the spine. A thin, strongly-consistent index over a vast, immutable, self-healing data plane.

![Object store architecture: front-end fleet, range-partitioned index plane (source of truth), erasure-coded data plane across AZs, and background scrub/repair/GC/replication services](assets/object-storage/architecture.svg)

```text
SOURCE OF TRUTH (durable, authoritative)
  Index entries   — key → version → manifest → shard placement; strongly consistent;
                    range-partitioned; each shard a Raft group on an LSM engine
  Committed shards— the immutable erasure-coded bytes on the storage fleet

DERIVED VIEWS (rebuildable; may be evicted, rebuilt, or re-derived)
  Bloom filter    — "does this key exist?" to skip index/shard lookups on misses
  Read cache      — hot objects near the front door
  LIST indexes    — secondary orderings; rebuilt by scanning the index
  Usage/metering  — aggregated from request logs
  Cross-region    — async replicas of committed versions
```

The rule, stated as a principle you can defend: **the index says what is true; the shards hold the bytes; everything else is a performance copy.** This buys three things:

1. **Repair is local and never touches the truth.** A dead shard is reconstructed from its EC peers; the index entry is unchanged. A corrupted cache heals on the next fill. The source of truth is only ever *appended to and pointer-flipped*, never edited.
2. **You can move bytes freely.** Re-tier to cold storage, re-encode to a different EC scheme, rebalance to new nodes — all by writing new shards and updating the manifest, with the object continuously readable.
3. **Strong consistency lives in one small place.** Only the index needs consensus and ordering. The data plane is immutable blobs, which are trivially cacheable and replicable because they never change.

The one sentence to internalize: **the front-end coordinates bytes, but only the index commit makes them real.** That single atomic step is where consistency, versioning, and durability all converge.

---

## 7. Key & Index Design — The Flat Keyspace Is The Unit Of Scale

![Flat sorted keyspace, range-partitioned index, the sequential-prefix hotspot vs high-entropy spread, LIST as range scan, and online auto-split of a hot range](assets/object-storage/keyspace-partitioning.svg)

### 7.1 Flat namespace, sorted index

A bucket is a **flat** map from key to object. There is no directory tree; `a/b/c.jpg` is a single opaque key whose `/`s are convention. The index keeps keys **sorted** (an LSM-tree or B-tree per shard), which is what makes `LIST prefix=a/b/` a cheap **range scan** over `[a/b/, a/b0)` with a continuation token, and lets `delimiter=/` roll up "subfolders" as common prefixes. No tree walk, ever.

### 7.2 Range-partition the index, not hash

Partition the index **by key range** (`[a–h), [h–p), …`), not by hash. Range partitioning is what preserves ordered `LIST`; a pure hash partition would scatter a prefix across every shard and make listing a fan-out-to-all. Each range shard is a **Raft group** (3–5 replicas) over an LSM engine, so an index node loss is a leader election, not data loss.

### 7.3 The hot-prefix trap (the classic sub-question)

| Key strategy | What happens | Verdict |
| --- | --- | --- |
| **Monotonic prefix** (`2026-06-19T10:00:01…`) | adjacent keys sort together → all land in the **tail** partition → one shard takes 100% of writes | ✗ hotspot; fleet idles |
| **High-entropy prefix** (`e3f1·…`, hash/reverse first) | keys fan out across all range shards | ✓ even write spread |
| **System auto-split** | a hot/large range splits in two and rebalances, online | ✓ the platform's safety net |

Writes scale with **key entropy**, not hardware. The platform also **auto-splits** a range that gets too hot or too large — the same move as a B-tree/LSM split, lifted to the cluster — and migrates one half to another node. (Historically S3 required users to randomize prefixes; modern S3 auto-scales per prefix, which *is* this auto-split working behind the scenes. Both facts are worth stating.)

### 7.4 Versioning keys

With versioning on, the index stores `(/{bucket}/{key}/{version_id})` entries, newest-first, and the bare `key` resolves to the current version. A `DELETE` writes a **delete marker** as a new version (so the key "disappears" but history is intact); a permanent delete removes a specific version and tombstones its shards for GC. This makes overwrite and delete **non-destructive by default** — the first line of defence for the control-plane risk in §14.

### 7.5 Existence checks with a Bloom filter

Most `GET`s on a missing key, and most "does this exist?" probes, should not pay a full index round-trip. A per-shard **Bloom filter** answers "definitely absent / maybe present"; a *maybe* falls through to the index. It is derived (rebuilt from the index), one-sided (no false negatives → never hides a real object), and it shields the index from negative-lookup storms. (See [F11](data-structures-for-scale/bloom-filters.md).)

---

## 8. The Write Path — Durable On Shards First, Then One Atomic Commit

![Write path: client PUT/multipart, front-end checksum and chunk, erasure-code each chunk, place shards across failure domains, then a single atomic index commit; with failure handling before and after commit](assets/object-storage/write-path.svg)

```text
1. Client PUT (or multipart: CreateMultipartUpload → UploadPart ×N in parallel, resumable)
2. Front-end: authenticate (SigV4), verify Content-MD5, encrypt (SSE), split into fixed chunks
3. Erasure-code each chunk → k data + m parity shards (e.g. EC(10,4))
4. Place the k+m shards ≤1 per node, spread across AZs/racks; write + fsync; WAIT for durable quorum
5. Write the manifest into the index as PENDING, then ATOMICALLY flip the object's current version
6. Only now: 200 OK + ETag + version-id   (read-after-write holds from this instant)
```

Key decisions on this path:

- **Commit is the last step, and it is atomic.** Bytes are durable on `k+m` shards *before* the index commit. The commit — a single index transaction that flips `current_version` — is what makes the new bytes visible. A reader therefore sees the old version or the new one, never a half-written object. This one ordering rule *is* read-after-write consistency.
- **Overwrite is never in-place.** A PUT to an existing key writes a brand-new immutable manifest + shards and flips the pointer; the old version's shards are tombstoned for GC (or retained if versioning is on). Immutability is what makes caching, replication, and background movement safe.
- **Multipart parts are durable as they arrive.** Each part is independently checksummed, erasure-coded, and stored; `CompleteMultipartUpload` stitches the part manifests into one object manifest and commits. A dropped connection resumes from the last acked part, not byte 0. An abandoned upload is GC'd after a TTL.
- **Never commit below the durability floor.** If a shard write fails, write to another node or re-encode *before* committing. The object simply does not become visible until enough shards are durable. **Nothing half-written is ever readable.**
- **Durability is maintained after commit too.** If a committed shard later dies, the scrubber detects it (checksum mismatch) and repair reconstructs it from any `k` survivors into a fresh failure domain. Write-time durability and lifetime durability are different guarantees; the design owns both.

---

## 9. The Durability Engine — Erasure Coding, Failure Domains, Scrub & Repair

This is the section the whole interview is really about. Durability is a *number you build*.

### 9.1 Erasure coding vs replication

![Erasure coding vs 3× replication: an object split into k data + m parity shards across independent failure domains, reconstructed from any k survivors, with a scheme-comparison table](assets/object-storage/erasure-coding.svg)

**Reed–Solomon EC(k, m):** split a chunk into `k` data shards, compute `m` parity shards, store all `n = k+m` on **different failure domains**. Any `k` of the `n` reconstruct the original; you can lose any `m`. Storage overhead is `n/k`.

| Scheme | Overhead | Tolerates | Reach for it when… |
| --- | --- | --- | --- |
| **3× replication** | 3.0× (200% extra) | 2 copies | small/hot objects; lowest read latency; cheapest *repair* |
| **EC(6,3)** | 1.5× | 3 shards | balanced; lays 2 shards in each of 3 AZs |
| **EC(10,4)** | 1.4× | 4 shards | large/cold objects; best **durability per dollar** |

The cost of EC is on **read and repair**: serving or reconstructing needs `k` shards gathered from `k` nodes (more IO, CPU, and cross-node fan-out) versus one read of one replica. That is exactly why tiny, latency-critical, hot objects often stay **replicated**, while large and cold objects are **erasure-coded** — a per-object policy, not a global one.

> **Local Reconstruction Codes (LRC, Azure):** add local parity groups so a single-shard repair reads only a handful of nearby shards instead of all `k`. You trade a little extra storage for *much* cheaper repair — and cheaper repair means faster MTTR, which means more nines. Mention it; it's a staff-level detail.

### 9.2 How eleven nines is actually computed

![Where eleven nines comes from: redundancy times independence times repair speed, the lever list, the race-against-repair timeline, and the warning that correlated failures and the control plane are the real risks](assets/object-storage/durability-math.svg)

The intuition, stated as a formula you can defend:

> `P(lose an object) ≈ P(more than m of its shards fail within ONE repair window, across independent failure domains)`

Four levers move the nines:

- **▲ Parity `m`** — tolerate more simultaneous losses (EC(10,4) survives any 4).
- **▲ Independent failure domains** — shards on different drives, nodes, racks, AZs, so failures don't correlate. *This is the load-bearing assumption.*
- **▼ MTTR (repair time)** — reconstruct fast and the vulnerable window shrinks to minutes. Repair speed comes from **declustered placement**: spread an object's shards (and their reconstruction reads) across *many* nodes, so repair parallelizes instead of bottlenecking on one replacement disk. **MTTR is the single biggest tunable.**
- **▲ Scrub frequency** — continuously read and checksum every shard so silent corruption (bit rot) is caught and repaired *before* a second failure stacks on it.

The "race against repair": every shard loss starts a clock; repair must restore redundancy before `m` more losses land in the same window. With independent domains and minutes-scale MTTR, you'd need (say) five independent failures inside one short window to lose an EC(10,4) object — astronomically unlikely, and that improbability *is* the eleven nines.

### 9.3 What actually threatens durability

Disk AFR is the *easy* part. The real risks are the ones that break the independence assumption or bypass it:

- **Correlated failures** — a shared rack PDU, a firmware bug across one drive batch, an AZ-wide event. Mitigate with failure-domain-aware placement, staggered firmware/rollouts, and capacity headroom so repair never queues.
- **The control plane** — buggy deletes, a lifecycle rule that expires too aggressively, GC racing a commit, operator fat-fingering a prefix. **In practice this is the dominant durability threat, not bit rot.** Defend it with versioning, MFA-delete / Object Lock (WORM) for critical data, fenced GC (a shard is reclaimable only after the index confirms no manifest references it), and audited, rate-limited delete paths.
- **Silent corruption in flight** — checksums end-to-end (client → front-end → shard, verified on every read and every scrub) so corruption is detected, not served.

---

## 10. The Read Path — GET, Range, Degraded Reads

```text
1. Front-end authenticates; checks the Bloom filter (fast "absent?"), then the index
2. Index returns the manifest: which shards, on which nodes/AZs, + checksums + version
3. Read k shards (the cheapest/nearest k); verify checksums; if EC, decode → object bytes
4. Stream to client (range GET → only the chunks covering bytes m..n); update read cache for hot keys
5. DEGRADED READ: if a shard is missing/slow, read another; with EC, any k of n suffice →
   a slow or dead node never blocks a read (this is also how repair stays invisible to readers)
```

Decisions that matter:

- **Any `k` shards serve a read**, so the read path is naturally tail-tolerant: skip the slow node, read a different shard. Erasure coding doubles as **hedging against gray failure** — you were going to need only `k` of `n` anyway.
- **Range GET reads only the relevant chunks.** Because the object is chunked and each chunk independently coded, a read of bytes `m..n` fetches just those chunks' shards — no whole-object reconstruction to serve a 1 MB range of a 1 TB object.
- **The index lookup is the latency floor.** Keep it in RAM-resident LSM levels + cache it; the Bloom filter kills negative-lookup cost. First-byte latency ≈ one index hit + one shard fetch.
- **Hot public objects get a cache/CDN in front.** That's F8/B4 layered on the origin — not this system's job, but the seam (immutable objects + ETags + long cache TTLs) is designed to make it trivial.

---

## 11. Consistency Model — Per Subsystem

Staff answers name what is authoritative vs best-effort, and how each fails.

| Subsystem | What's stored | Consistency | Failure response |
| --- | --- | --- | --- |
| **Index (per range shard)** | key → version → manifest | **Strong** (Raft; linearizable commit) | Fail-closed on write; leader election on node loss |
| **Committed shards** | immutable EC bytes | **Strong durability** (quorum write before ack) | Don't ack below the floor; scrub+repair forever |
| **Read-after-write** | new object visible | **Strong** — visible exactly at commit | A reader sees old or new version, never torn |
| **LIST** | ordered keys | **Strong** — reflects committed writes | Paginated snapshot via continuation token |
| Bloom filter | existence hints | Eventually consistent (one-sided) | Fail-safe: a stale *maybe* just causes an index check |
| Read cache | hot objects | Eventually consistent (TTL/invalidate) | Fail-open: miss → read from shards |
| Cross-region replica | committed versions | **Eventual** (async ship) | Fail-open: serve from primary; RPO > 0 |
| Usage/metering | counters | Eventually consistent | Fail-open: approximate, reconciled offline |

The rule: **one strong-consistency island — the index commit — and everything else heals from it.** Modern object stores (S3 since Dec 2020) provide **strong read-after-write *and* read-after-overwrite *and* list consistency**; the older "eventually consistent overwrites/LIST" caveat is gone precisely because the commit is now a strongly-consistent index transaction. Say this explicitly — it's a dated detail that signals you've tracked the platform.

Why strong only at the index: a stale *cache* or *metering* number is harmless; a `GET` that returns a previous version after an overwrite, or a `LIST` that omits a just-committed object, is a correctness bug. So ordering and visibility live in the index, and only there.

---

## 12. Storage Tiering & Lifecycle — The Cost Story

![Storage classes from Standard to Deep Archive trading $/GB against retrieval latency, plus an object lifecycle timeline and the One-Zone failure-domain tradeoff](assets/object-storage/tiering-lifecycle.svg)

Access is power-law and cools with age, so the platform offers **storage classes** and **lifecycle policies** that move objects to the cheapest tier meeting their read SLO:

| Class | $/GB | Retrieval | Failure domain | Use |
| --- | --- | --- | --- | --- |
| **Standard** | highest | instant (ms) | multi-AZ | hot, frequently read |
| **Standard-IA** | lower | instant + retrieval fee | multi-AZ | infrequent, kept warm |
| **One-Zone-IA** | lower still | instant | **single AZ** | only **re-creatable** data |
| **Archive** (Glacier) | low | minutes–hours (restore job) | multi-AZ | rarely accessed |
| **Deep Archive** | cheapest (¢) | up to ~12 h | multi-AZ | compliance / cold |

The staff framing:

- **Tiering is a cost lever on the read SLO.** Colder classes cut $/GB by 5–20× but make reads slower and add a retrieval bill. **Lifecycle rules** transition objects by age (e.g. 30 d → IA, 90 d → Archive, 365 d → Deep Archive, expire at N); **Intelligent-Tiering** moves them by *observed* access with no rules. Internally this is the same machinery as repair — write new shards in the target tier (often a wider EC scheme for cold data, e.g. EC(20,4) for even lower overhead), update the manifest, drop the old shards.
- **One-Zone trades a failure domain for ~20% off.** It drops multi-AZ spread, so an AZ loss can lose data. Use it **only** for derived/re-creatable objects (thumbnails, re-encodable renditions), never an irreplaceable source of truth. This is the same source-of-truth-vs-derived discipline from §6, expressed as a billing choice.

> Same invariant as everywhere: **the irreplaceable bytes stay maximally durable; everything re-creatable is fair game for a cheaper tier.**

---

## 13. Migration Playbook (S1) — Evolving Under Load Without A Rewrite

How the system grows, each step safe because the index is the only strong-consistency surface and the bytes are immutable:

1. **v0 — MVP:** one front-end, one metadata DB, 3× replication of whole objects across nodes. Correct, simple, expensive. Real.
2. **v1 — Erasure coding:** introduce EC(k,m) for large/cold objects; keep replication for tiny/hot. Background **re-encode** old replicated objects to EC by writing new shards + flipping the manifest — zero downtime, because the object stays readable throughout. (Biggest single cost win.)
3. **v2 — Shard the index:** split the metadata DB into range-partitioned Raft groups; add auto-split for hot ranges. Removes the central-metadata bottleneck.
4. **v3 — Scrub + declustered repair:** add continuous checksum scrubbing and parallel reconstruction; this is what turns "EC math on a slide" into *actual* sustained nines.
5. **v4 — Tiering + lifecycle:** add storage classes and age/access-based transitions; move cold data to wider EC + cheaper media. Pure cost reduction, no API change.
6. **v5 — Pre-signed URLs + multipart at scale:** push large-object byte transfer to the client↔storage edge; make uploads resumable.
7. **v6 — Async cross-region replication + region failover:** ship committed versions to a second region; define RPO/RTO; route reads to the nearest healthy region.

The property that makes every step safe: **you only ever add new immutable shards and flip index pointers.** There is never a moment where you mutate a live object or risk the source of truth — re-encoding, re-tiering, rebalancing, and repair are all the same "write-new-then-commit" move.

---

## 14. Failure Modes — With Recovery (Beat 10)

A staff interview lives or dies here. Each gets a detection and a response.

### 14.1 Disk / node death

- **Detection:** health checks + scrub finds missing/unreadable shards.
- **Response:** **repair** — reconstruct the lost shards from any `k` survivors into fresh failure domains; declustered so reconstruction reads spread across many nodes (fast MTTR). The index entry never changes. Capacity headroom ensures repair never queues.

### 14.2 Silent data corruption (bit rot)

- **Detection:** the **scrubber** continuously reads every shard and verifies its checksum; reads also verify on the fly.
- **Response:** treat a checksum mismatch as a lost shard → reconstruct from peers. End-to-end checksums (client → store, verified on read) mean corruption is *detected, never served*.

### 14.3 Correlated / AZ-wide failure

- **Detection:** many shards across one domain go unavailable at once.
- **Response:** placement guarantees ≤1 shard per object per failure domain, so an AZ loss costs at most one shard of an EC(k,m≥2) object → still readable + repairable from survivors. Reads degrade (fewer nearby shards) but don't fail. This is the entire reason for failure-domain-aware placement.

### 14.4 Hot prefix / hot partition

- **Detection:** one index range shard's QPS or size spikes.
- **Response:** **auto-split** the range and migrate half elsewhere; for read-hot *objects*, replicate them more widely / push to a cache tier. Educate against monotonic keys (§7.3).

### 14.5 Torn / partial write (crash mid-PUT)

- **Detection:** N/A — designed out.
- **Response:** **commit-last.** The object becomes visible only at the atomic index commit; a crash before commit leaves orphaned shards (GC'd later) and an invisible object. Readers can never see a partial object.

### 14.6 GC races a commit (the dangerous one)

- **Cause:** GC sees shards that look orphaned and deletes them while a slow commit is still referencing them.
- **Response:** **fence GC behind the index.** A shard is reclaimable only after the index confirms *no committed manifest references it* and a grace period has passed; use generation/fencing tokens so a stale GC worker can't act on outdated placement. Mark-and-sweep with the index as the authority — never delete bytes the index might still point to.

### 14.7 Accidental delete / lifecycle misfire (the real risk)

- **Cause:** operator error, an over-broad lifecycle rule, a buggy client.
- **Response:** **versioning** (delete = a marker, recoverable), **Object Lock / WORM** + retention for critical data, **MFA-delete**, audited + rate-limited delete paths, and replication to a second region/account so a single blast radius can't erase the only copy. This — not disk failure — is where most real-world data loss comes from.

### 14.8 Region loss

- **Response:** **async cross-region replication** of committed versions; fail reads over to the healthy region. RPO = replication lag (> 0), RTO = failover time. State the trade honestly: cross-region is eventual, so a tiny window of just-written objects may not have replicated.

---

## 15. Staff-Level Tradeoffs

### 15.1 Cost Model (S2)

| Axis | What drives it | Lever |
| --- | --- | --- |
| **Storage $/GB** (dominant) | raw bytes × encoding overhead × time | **EC over replication** (1.4× vs 3×); wider EC + cheaper media for cold; lifecycle tiering; dedup |
| **Repair / scrub IO** | failure rate × object count × scrub cadence | declustered placement; LRC to cut repair reads; right-size scrub frequency to the durability SLO |
| **Index** | object *count* × per-entry size | range-shard the index; pack small objects; compress metadata |
| **Egress + requests** | reads served, especially cross-region | cache/CDN hot objects; keep reads in-region; charge/limit per tenant |

The economic argument, crisply: **the storage bill is bytes × encoding overhead, so erasure coding is the lever; the durability bill is repair IO, so MTTR and declustering are the levers; the metadata bill is object count, so the index sharding is the lever.** Name which one dominates for the given workload (huge-objects → encoding; trillions-of-tiny → index) and optimize that one.

### 15.2 Replication vs Erasure Coding — The Defining Choice

| | 3× Replication | Erasure Coding EC(k,m) |
| --- | --- | --- |
| Storage overhead | 3.0× | ~1.4–1.5× |
| Read cost | 1 read of 1 replica (cheapest) | gather `k` shards (more IO/CPU/fan-out) |
| Repair cost | copy 1 replica (cheap, fast) | read `k` shards to rebuild 1 (LRC mitigates) |
| Small/hot objects | **win** (latency) | overhead of fan-out hurts |
| Large/cold objects | wasteful | **win** (durability per dollar) |

The staff move is **hybrid by object profile**: replicate tiny/hot objects for latency and cheap repair; erasure-code large/cold objects for cost. The threshold is a tuning knob set by size × hotness × $/GB.

### 15.3 Team Boundary Design (S3)

A Conway-law cut that matches the planes:

| Service | Owns | Contract |
| --- | --- | --- |
| **Front-end / API** | auth, request shaping, byte streaming, EC coordination | the S3 API; stateless |
| **Index / Metadata** | range shards, Raft, commit, versioning, LIST | `lookup`, `commit`, `list`; owns the source of truth |
| **Storage fleet (data plane)** | shard write/read, checksums, capacity | `putShard`, `getShard`; immutable blobs |
| **Durability (background)** | scrub, repair, GC, rebalance | consumes placement; emits repair/health events |
| **Lifecycle / tiering** | transitions, re-encode, expiry | reads policy; rewrites manifests |
| **Replication** | async cross-region | consumes committed versions |

The clean cut: **the index team owns *truth and ordering*; the storage + durability teams own *bytes and their health*; the front-end is a thin stateless coordinator.** Each can iterate independently because the only contract between truth and bytes is the manifest.

### 15.4 What Not To Build (S4)

Repeating the non-goals as deliberate scope cuts: no POSIX filesystem semantics (rename/append/in-place), no CDN (we're the origin), no block storage, no synchronous cross-region consistency, no in-house IAM/KMS/billing engine, no content search. Each is a different system with a different invariant; pulling them in dilutes the design and burns interview time. Naming them is the staff signal.

---

## 16. Mental Models To Carry Out Of This Note

1. **Two planes.** A small strongly-consistent **index** (truth: what exists & where) over a vast immutable **data plane** (the bytes). They meet only through a manifest.
2. **Durability is a number you build.** `EC parity × independent failure domains × repair speed (MTTR) + scrubbing`. You can derive the nines; you can also name what subtracts them.
3. **Erasure coding beats replication on cost.** EC(10,4) is 1.4× vs 3×; the price is `k`-shard reads/repair. Hybrid by object profile.
4. **Immutable + commit-last.** Write new shards, then one atomic index commit. Old-or-new, never torn. Overwrite = new version + pointer flip.
5. **Flat keyspace, range-partitioned.** "Folders" are prefixes; `LIST` is a range scan; writes scale with key entropy; auto-split hot ranges.
6. **Any `k` shards serve a read.** Reads are tail-tolerant and repair is invisible because you only ever needed `k` of `n`.
7. **Two scaling problems.** Bytes = durability + $/GB (erasure + tiering). Object count = metadata cardinality (index sharding). Don't conflate them.
8. **The control plane is the real durability risk.** Bad deletes, lifecycle misfires, GC races — not disk AFR. Versioning, Object Lock, fenced GC.
9. **Tiering is a cost lever on the read SLO.** Colder = cheaper to store, slower + pricier to read; only move cooled objects; never put a source of truth on One-Zone.
10. **Strong consistency lives in one place** — the index commit — and everything else (cache, Bloom, replica, metering) heals from it.

---

## 17. Canonical Prompts (Beat 12)

- Design Amazon S3 / a blob store.
- Design OCI Object Storage / Google Cloud Storage / Azure Blob Storage (same invariant; remap the nouns).
- Design the storage backend for a photo/video service (this is the origin under B4's CDN + pipeline).
- Design a backup / archival store (lean hard on EC, Deep-Archive tiering, Object Lock/WORM).
- Design a data-lake storage layer (object store + many small objects + lifecycle).
- "How does S3 get eleven nines?" — the durability-engine drill (§9) as a standalone question.
- "Why can't you store large files in your database?" — the §0 trap as an opener.

All share the invariant. The knobs that differ: **durability target** (EC params, failure domains), **object-size mix** (index-bound vs byte-bound), **consistency** (strong index commit vs eventual), **single vs multi-region**, and **compliance** (WORM/retention). The two-plane split, erasure coding, immutable commit, and flat keyspace are identical every time.

---

## 18. Drill Questions (Beat 13)

- Walk a `PUT` from the client to the 200 OK. Where exactly is the object durable, and where is it *visible*? Why are those different moments?
- Derive eleven nines. What are your EC params, how many failure domains, what MTTR — and what single assumption, if violated, throws the whole number away?
- EC(10,4) vs 3× replication: storage cost, read cost, repair cost. When do you pick each, and would you mix them in one bucket?
- A whole AZ goes dark. Which objects are still readable, which degrade, and what does repair do next?
- A disk silently corrupts a shard. How is it detected, and how is the object served correctly in the meantime?
- Why is `UPDATE object SET bytes=…` the wrong mental model? Show how overwrite + versioning + GC actually work, and how GC avoids deleting a live object.
- A customer uses `yyyy-mm-ddThh:mm:ss` as their key prefix and write throughput collapses. Diagnose and fix it two ways.
- Implement `LIST bucket?prefix=img/&delimiter=/`. What does the index do, and how do you paginate a billion-key bucket?
- Design resumable upload for a 5 TB object over a flaky link. What's durable as parts arrive, and what happens on a mid-upload crash?
- S3 became strongly consistent in 2020. What changed internally, and what bug class did it eliminate?
- 10× the *object count* (not bytes): where does this break first — index, data plane, repair, or front-end? Defend it.
- When would you store an object on One-Zone-IA, and when would that be a fireable mistake?

---

## 19. Coverage Cross-Check vs Standard Prep Platforms

Benchmarked against canonical "Design S3 / object storage / Dropbox-storage-layer" treatments (Design Gurus / *Grokking*, Hello Interview, ByteByteGo / Alex Xu, educative, AlgoMaster):

| Standard beat (their framing) | Where it is here |
| --- | --- |
| Requirements (functional / non-functional) | §1 |
| Capacity estimation | §3 |
| APIs (PUT/GET/multipart/list) | §4.1 |
| Metadata vs data separation | §6 |
| Data layout / chunking | §8 |
| **Replication vs erasure coding** | §9.1, §15.2 |
| **Durability math (nines, AFR, MTTR)** | §9.2 |
| Consistency model | §11 |
| Multipart / resumable upload | §8 |
| Versioning & delete semantics | §7.4, §14.7 |
| Hot-prefix / partitioning | §7 |
| Storage tiering / lifecycle | §12 |
| Fault tolerance | §14 |

Where this note deliberately goes **beyond** the course treatments (the staff bar): the **derive-the-nines** durability engine (§9.2) including declustered repair, LRC, and *why the control plane is the real risk*; the **commit-last ordering** as the consistency mechanism (§8, §11) and the **strong-consistency-in-2020** detail; the **GC-races-commit** fencing hazard (§14.6); the **two-scaling-problems** framing (bytes vs object count, §3); the explicit **migration playbook** (§13); and the **S1–S5 staff signals** (cost model, replication-vs-EC choice, team boundaries, what-not-to-build, clarifying questions) most treatments omit.

---

## 20. References And Further Reading

- **Amazon S3** — the canonical object store; the 2020 "strong consistency for all requests" announcement; storage classes & lifecycle docs.
- **OCI Object Storage** — namespaces, buckets, pre-authenticated requests, Standard/Infrequent-Access/Archive tiers (the OCI mapping used throughout).
- **Reed–Solomon erasure coding** — the math behind EC(k,m); Backblaze's open-source RS library write-ups are an accessible intro with real durability numbers.
- **Azure Storage / "Erasure Coding in Windows Azure Storage" (Huang et al., USENIX ATC 2012)** — **Local Reconstruction Codes** and the cheap-repair tradeoff.
- **Facebook f4: "Warm BLOB Storage" (OSDI 2014)** and **Haystack** — erasure coding for warm blobs and small-object packing.
- **Ceph / RADOS (Weil et al.)** — CRUSH placement, declustered replication/EC, scrub & repair in an open system you can read end-to-end.
- **Google Colossus / GFS** — the metadata-plane-over-data-plane lineage (note: GFS is a *file* system; contrast its semantics with an object store's flat keyspace).
- **Dynamo (DeCandia et al., SOSP 2007)** — quorums, anti-entropy, Merkle-tree reconciliation; the consistency vocabulary reused here.
- *Designing Data-Intensive Applications* (Kleppmann) — partitioning, replication, and the source-of-truth-vs-derived framing used throughout this note.
- Prep-platform "Design S3 / object storage" treatments benchmarked for coverage (§19): Design Gurus / *Grokking the System Design Interview*; Hello Interview; ByteByteGo / Alex Xu Vol. 1–2; educative; AlgoMaster.
