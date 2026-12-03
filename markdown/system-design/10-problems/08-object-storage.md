# Object Storage (S3)

Pixie, a photo-sharing app, uploads a 2 MB photo with `PUT /pixie-photos/u42/sunset.jpg`. The bucket is `pixie-photos` and the key is `u42/sunset.jpg`. The store runs in one region with three **availability zones**, each with its own buildings, power and network.

1. On `PUT`, the store saves a copy of the photo in each of the three healthy zones. The bytes stay the same for the lifetime of this version.
2. Once the copies are durable, the store commits a row in the **index** that tells it where to find the photo. The commit makes the photo visible under its key. The store then returns success.
3. On `GET`, the store looks up the key in the index and reads the photo from an available copy. If Pixie later replaces the photo, another PUT saves new bytes and publishes a new version under the same key.

If the store crashes after saving the bytes and before committing the row, the photo stays invisible. Once the row is committed, a GET can find the photo even if Pixie never receives the PUT response.

---

## 1. The trap, the invariant, and the recognition signal

### The trap

Suppose the index row for `sunset.jpg` lists the three drives that hold its copies. When one drive fails, the store rebuilds its data on a replacement drive. Then it has to change every index row that lists the failed drive. A 16 TB drive holding 1 MB objects could need about 16 million row updates for a single drive replacement.

Pack photos into large files called **extents**. The object index records which extent contains a photo and where its bytes start. The **extent map** records which drives hold copies of each extent.

If 1,000 photos share extent `x7031` and one copy moves to a replacement drive, the store updates the map entry for `x7031` once. All 1,000 object rows still point to the same extent and offsets. A drive replacement now needs one map update per extent it rebuilds. [Packing objects into extents](#packing-objects-into-extents)

### The invariant

**Whenever the index exposes an object version for reads, it points to the complete, durable bytes of that version.**

The store verifies the required copies before it commits the index row. Before reclaiming bytes, garbage collection checks whether a live version still points to them. [PUT path](#following-a-put) · [Garbage collection](#13-deletes-and-garbage-collection)

### The recognition signal

The prompt is about storing large numbers of files under keys, with very high durability at a low cost per GB. Clients replace whole objects and don't edit bytes inside them. Phrases such as "design S3", "blob store" and "storage for photos and backups" point here.

| If the prompt is mainly about | Use |
| --- | --- |
| Transcoding and streaming video to viewers | [Video streaming](05-video-streaming.md), which keeps its files in this store |
| Syncing folders across devices and handling conflicting edits | File sync, B9 in the [prompt index](../12-curriculum/03-prompt-index.md), which keeps its blocks in this store |
| Large files in directories with append and rename | A distributed file system such as GFS or HDFS (section 20) |
| Volumes that a server mounts and writes at random offsets | Block storage, such as EBS |

---

## 2. Requirements

### Functional

- PUT, GET, HEAD and DELETE an object. GET can return a byte range.
- Upload a large object in parts, in parallel, and retry only the parts that fail.
- List a bucket's keys in order by prefix, in pages. A delimiter can group keys that look like folders.
- Keep old versions, restore them, and lock versions so they can't be deleted.
- Write only if the key doesn't exist or still has a given ETag.
- Give a client time-limited access to one object through a [presigned URL](../02-identity-and-access/08-presigned-urls.md).
- Move or expire objects by age, replicate them to another region, and send events when they change.

### Non-functional

- Durability: eleven nines a year, or an average of at most 10 objects lost a year out of 1 trillion. Losing one zone mustn't lose an object, even if one more drive in its extent then fails.
- Availability: 99.99%. Reads and writes keep working when a zone goes down.
- Consistency: once a write or delete succeeds, every later GET, HEAD and LIST reflects it.
- Latency: for small objects, the first byte of a GET arrives in under 50 ms at p50 and 200 ms at p99. A 2 MB PUT adds less than 50 ms of server work at p50, not counting upload time.
- Size: up to 50 TB per object and trillions of objects.
- Isolation: one customer's traffic doesn't slow down another's.

**Durability** is the chance that stored bytes still exist. **Availability** is the chance that a request works right now. During a short zone outage the affected fragments are unavailable, but they aren't lost.

### What not to build (S4)

- File system operations such as atomic directory rename, append and changes to part of an object. Renaming a prefix would mean changing every key below it.
- A CDN. The store is the origin for one (section 12).
- Block storage, with small writes to the middle of a volume.
- Transactions across keys. Each commit covers one key, so it stays in one index partition. Customers who need to publish several objects together can write them first, then publish a manifest with one conditional PUT.
- Writes that wait for another region. Cross-region replication is asynchronous (section 16).
- The identity service, key management service (KMS) and billing system. This design calls them.
- Search inside objects. An indexing service can use change events.

---

## 3. Clarifying questions (S5)

Ask three or four, then commit to a design.

| Question | What the answer changes |
| --- | --- |
| What's the average object size, and how varied are the sizes? | Large objects can fill the drives first. With small objects and the same request rate, you may need more drives to handle the reads. |
| Must data survive the loss of a zone? Of a region? | Count how many copies can disappear in one failure. Surviving a region needs a copy in another region. |
| Must reads and lists be strongly consistent? | If so, each lookup needs a current view of the index. A stale cache can miss a key that was just written. |
| How do clients name and list keys? | Ordered lists need range partitions. Keys that start with a time send all new writes to one range. |
| How often are objects read after their first month? | This decides the storage classes, and whether retrieval fees cancel out the savings. |
| Do any objects have legal retention rules? | Object Lock needs checks on every version delete, and even administrators can't bypass its strictest mode. |
| How much recent data can we lose if a region fails? | Asynchronous replication can lose whatever hasn't been copied yet. Losing nothing means waiting for a second region on every write. |

This design targets 1 trillion live objects in three zones, strong consistency, optional bucket versioning, and asynchronous replication to a second region.

---

## 4. Sizing

### From live objects to steady-state traffic

Start with **1 trillion live objects**. Assume each stays live for about `500 days`. At steady state, new objects replace the ones that expire. Divide the live count by retention to get new objects per day. Use `100,000 seconds` for a day in the mental calculation. Assume one PUT per new object, ten full-object GETs per PUT, and a peak of three times average. Size overwrites, retries and multipart requests separately when they matter.

```text
New objects    1 trillion / 500 days ≈ 2 billion/day
Average PUTs   2 billion / 100,000 s  ≈ 20K/s
Average GETs   20K PUT/s × 10         ≈ 200K/s
Peak rates     3 × average           ≈ 60K PUT/s and 600K GET/s
```

Assume 1 MB per object and use decimal units. Multiply inventory by mean object size for capacity. Multiply requests per second by bytes per request for bandwidth. For a workload with range reads, use the average bytes actually returned per GET.

```text
Logical capacity   1 trillion × 1 MB    = 1 EB
Daily ingest       2 billion × 1 MB    ≈ 2 PB/day before deletes
Peak ingress       60K PUT/s × 1 MB     = 60 GB/s
Peak egress        600K GET/s × 1 MB    = 600 GB/s
```

At the same target inventory, halving the average lifetime doubles the new-object rate. The live object count and its storage capacity stay fixed. If the interviewer gives you daily active users instead, derive daily writes from uploads per user and multiply by retention to get the inventory. [Pilot sizing example](16-object-storage-design-review.md#4-access-patterns-and-pilot-sizing)

### Bytes and drives

Three copies of 1 EB need 3 EB of physical storage. A 20 TB drive with 20% left free holds 16 TB of payload. Divide `3 EB / 16 TB` to get roughly **200,000 drives**.

### Reads per drive

Use 100 random reads/s per drive as a planning assumption. A drive that completes one read at a time in about 10 ms can serve about `1 / 0.010 = 100 reads/s`. An S3 engineer reported a limit of about 120 random operations per second in 2023. [S3 storage fleet talk](https://www.allthingsdistributed.com/2023/07/building-and-operating-a-pretty-big-storage-system.html)

With one disk read per GET and a budget of 70 customer reads/s per drive, `600K / 70` needs fewer than 10,000 drives available. Roughly 15,000 drives across three zones would meet that read target with one zone down. Disk space sets the fleet size in this three-copy estimate. The read estimate assumes traffic spreads across the surviving copies, so check skew and background I/O before ordering drives.

### Packing objects into extents

A small file can take a disk read for its file-system metadata before the store can read the payload. Pack objects into an **extent**, a large file that receives new records at the end. Each version's index row stores an extent ID, offset and length, so the store can read the payload at that offset. This design uses 1 GB extents. The store **seals** an extent when it's full and stops adding records to it.

Facebook's earlier photo store typically needed three disk operations per photo. Haystack brought the usual cost down to one by packing photos into large files and keeping compact metadata in memory. [Haystack paper](https://www.usenix.org/legacy/event/osdi10/tech/full_papers/Beaver.pdf)

The **extent map** records the drives that hold each extent. A 16 TB drive can hold about 16 million objects of 1 MB each. If every index row held a drive address, a drive replacement could require millions of row updates. With an extent map, the store updates one entry per extent that moves. Every object keeps the same extent ID and offset. Three copies still take 3 EB, which motivates [erasure coding](#10-scaling-bottleneck-storage-cost-and-erasure-coding) for sealed extents.

### The index

Estimate metadata from the object count. Use 500 bytes per live object as a starting row size, a 10 GB logical target per partition, and 5 TB of usable index storage per node. Size the extent map from the number of 1 GB extents the payload fills.

```text
Row          about 500 bytes: key, version, checksums, metadata, encrypted data key, location
One copy     1 trillion × 500 bytes     = 500 TB
3 replicas   500 TB × 3                 = 1.5 PB of NVMe
Partitions   500 TB / 10 GB             = 50,000
Nodes        1.5 PB / 5 TB per node     = 300
Extents      1 EB / 1 GB                = 1 billion
Extent map   1 billion extents × 300 B  = 300 GB per copy
```

Old versions also have rows. If half the objects each have one old version, the index grows by 50%. Leave extra space for the LSM tree's temporary files too.

The peak of 60,000 commits a second averages just over one per partition. Storage size sets the number of index nodes, while hot ranges limit throughput.

### Front-end bandwidth

The **front ends** are the servers that handle client requests. Peak customer traffic is `600 GB/s` out and `60 GB/s` in. Use a planning budget of `6 GB/s` of combined customer traffic per front end after reserving resources for requests to the storage fleet. That needs `660 / 6 = 110` available front ends. Each surviving zone must provide `55`, so install `3 × 55 = 165`. Verify the per-server budget with traffic in both directions and measure CPU usage for TLS, checksums and encryption.

---

## 5. API and access patterns

```http
PUT    /{bucket}/{key}                                 store an object
GET    /{bucket}/{key}                                 read it; Range: bytes=0-1048575 reads part of it
HEAD   /{bucket}/{key}                                 read its metadata
DELETE /{bucket}/{key}                                 delete it
DELETE /{bucket}/{key}?versionId=v2                    permanently delete one version
GET    /{bucket}?list-type=2&prefix=u42/&delimiter=/   list keys

POST   /{bucket}/{key}?uploads                         start a multipart upload
PUT    /{bucket}/{key}?partNumber=7&uploadId=up9       upload one part
POST   /{bucket}/{key}?uploadId=up9                    complete it
DELETE /{bucket}/{key}?uploadId=up9                    cancel it
```

A PUT returns an ETag, an identifier clients use in conditional requests, plus a version ID if versioning is on. Clients also send a checksum with the bytes. An ETag isn't always an MD5 hash of the object, especially after a multipart upload, so don't use it as a checksum.

| Operation | Average rate | Path | Cost |
| --- | --- | --- | --- |
| GET | 200K/s | index leader → cached extent map → one storage node | one index read, and usually one drive read |
| PUT, single-request baseline | 20K/s | three storage nodes → index leader | three durable appends, then one commit |
| HEAD | 50K/s (assumed) | index leader | one index read |
| DELETE | 10K/s (assumed) | index leader | one commit; the space is reclaimed later |
| LIST | 2K/s (assumed) | one or more index partitions | rows scanned can greatly exceed keys returned |
| Scrubbing and repair | continuous | storage nodes | about 6 MB/s of scrub reads per drive |
| Lifecycle scan | daily | index followers | 500 TB read a day, or about 19 MB/s per index node |

GETs set most of the latency and bandwidth needs. Capacity sets the number of drives in this example, and the number of rows sets the size of the index.

---

## 6. Source of truth

Object storage splits its metadata across **three separate stores** instead of one database, because each layer has a different scale, update rate, and job:

| Store | Scale | Key | Why it's separate |
| --- | --- | --- | --- |
| **Bucket database** | millions of rows | `name` | Tiny and rarely changes, so front ends cache it heavily. |
| **Object index** | trillions of rows | `(bucket_id, key, seq)` | Massive ordered key-value store; must support prefix `LIST` and atomic single-key commits. |
| **Extent map** | billions of rows | `extent_id` | Decouples physical drive locations from object keys, so drive repairs never rewrite the object index. |

The storage nodes hold the object bytes in append-only extent files. Each metadata store maps a key to a serialized value rather than acting as a relational SQL table. The figure traces `GET /pixie-photos/u42/sunset.jpg` across all four layers.

![Lookup chain for GET /pixie-photos/u42/sunset.jpg. Step 1 looks up pixie-photos in the bucket database to get bucket_id b42. Step 2 shows the ordered object index containing both multipart rows for u42/concert.mp4 (upload up9 and part 7 in x7032) and the active row (b42, u42/sunset.jpg, seq=41) pointing to x7031 at offset 412 MB, 2 MB. Step 3 looks up x7031 in the extent map to find Drive A, Drive B and Drive C. Step 4 reads the 2 MB photo at offset 412 MB in extent file x7031 on Drive A.](assets/object-storage/17-storage-layout.svg)

**(1) Bucket database.** One entry per bucket, keyed by `name`. It translates the human-readable bucket name `pixie-photos` into an internal `bucket_id` (`b42`) and stores bucket-wide settings such as owner, access policy, versioning, and default encryption. A `settings_version` counter lets front ends confirm they hold current settings (section 15).

**(2) Object index.** An ordered key-value store backed by LSM trees and Raft (section 8). Its sort key is `(bucket_id, key, seq)`, with the newest `seq` sorted first so a lookup finds the current version immediately. The serialized value holds `version_id`, `etag`, `checksum`, `storage_class`, and a list of logical `locations` (`extent_id`, byte offset, and length), plus fields used by later features such as `size`, `tags`, `wrapped_data_key` (section 15), and `retention` or `legal_hold` (section 13).

**(3) Extent map.** One entry per 1 GB extent, keyed by `extent_id`. The placement service owns it and increments `epoch` whenever an extent's drives or encoding change. For an unencoded extent, the value lists the three replica drives (`Drive A, Drive B, Drive C`); after erasure coding, it lists the nine fragment locations (section 10).

**(4) Extent file.** An append-only 1 GB file on a storage node. On Drive A, the 2 MB range starting at offset 412 MB in `x7031` holds `sunset.jpg`. Each record on disk starts with an encrypted header containing its bucket, key, version or part number, length, and checksum so background workers can verify and compact extents without guessing what a byte range belongs to.

### Multipart uploads (large objects)

Large objects such as Pixie's 5 GB video `u42/concert.mp4` (50 parts of 100 MB) reuse the exact same object index and extent files so clients can upload parts in parallel and retry only failed parts:

![Multipart upload lifecycle for u42/concert.mp4 showing the same Object Index key-value rows from above transforming in one local Raft transaction from open upload up9 and 50 part rows (including part 7 in x7032) into the visible object row (b42, u42/concert.mp4, seq=88) and completed upload row.](assets/object-storage/11-multipart.svg)

In-progress uploads do not need a separate database. Upload `up9` and its 50 parts share the `(b42, u42/concert.mp4)` sort-key prefix with `upload` and `part` tags, so they always land in the same Raft partition. Each uploaded part stores bytes in an extent (`x7032` for part 7) and writes an invisible part row; re-uploading part 7 replaces its row and leaves the old bytes for garbage collection. On `CompleteMultipartUpload`, the leader validates `up9` and all 50 part rows, writes the visible object row (`seq=88`), marks `up9` complete (caching `completion_result` for seven days so retried completions stay idempotent), and removes the part rows in **one local Raft transaction**. Because references transfer atomically from part rows to the object row, garbage collection never sees live part bytes as unreferenced (section 13).

For very large objects (S3 supports [10,000 parts of 5 MiB to 5 GiB each](https://docs.aws.amazon.com/AmazonS3/latest/userguide/qfacts.html), up to [50 TB](https://aws.amazon.com/about-aws/whats-new/2025/12/amazon-s3-maximum-object-size-50-tb), recommended above 100 MB), 10,000 part locations (~400 KB) are too large for one index row, so the store writes them to an immutable **manifest record** in an extent before committing and stores its pointer in the object row. App servers can hand clients [presigned URLs](../02-identity-and-access/08-presigned-urls.md) to upload parts straight to the store's **front ends** (never directly to storage nodes), and buckets should set a lifecycle abort rule for stale uploads because unfinished parts are invisible to `LIST` and leak storage.

> [!NOTE]
> If two multipart uploads target the same key, this design makes whichever commits last current. With versioning enabled, S3 instead uses [whichever upload started last](https://docs.aws.amazon.com/AmazonS3/latest/userguide/mpuoverview.html); use a conditional completion when concurrent uploads must not overwrite each other.

### Recovering lost metadata

If an index partition fails, the store restores its backup and replays its committed log to recover object versions, deletes, and metadata changes. The placement service can rebuild a lost extent map from storage node reports, and keeps replicas and backups of the map so recovery is fast.

---

## 7. Derived views

Strong consistency rules out stale derived views on the core metadata path: `GET`, `HEAD`, and `LIST` cannot rely on an asynchronous copy of the object index to decide whether a key exists or which version is current.

Object storage uses derived views in three places, each safe for a different reason:

| Category | Examples | Why staleness is safe |
| --- | --- | --- |
| **Front-end caches (read path)** | Data blocks keyed by `(version_id, block_no)`, extent-map entries, and bucket settings | Data blocks and sealed extents are immutable. Every GET still checks the current index row and access rules first; if a cached extent moved, the storage node rejects it and the front end refreshes. Bucket settings are bounded by `settings_version` (section 15). |
| **Offline scans (background)** | Per-extent live-byte counts, daily inventory reports, and billing usage | Live-byte counts are advisory hints only: compaction verifies every record against the index leader before reclaiming space (section 13). Inventory and billing are explicitly periodic snapshots. |
| **Transactional change log (async)** | Bucket event notifications and cross-region replicas | Explicitly asynchronous. Each index partition writes an event in the same Raft transaction as the object commit so no change is missed; consumers deduplicate by `version_id` or `seq`. |

A cross-region replica is derived from that change log and can be rebuilt while the source region is healthy. Once the source region is lost, though, the replica becomes the only surviving copy (section 16).

### What interviewers test here: caches that break strong consistency

> [!CAUTION]
> Don't put an asynchronously updated Bloom filter or a "not found" cache in front of the index. Suppose a GET for a new key arrives just after its PUT succeeds. If the filter doesn't have the key yet, it says the key is absent, and the store incorrectly returns 404. A [Bloom filter](../09-specialized-structures/01-bloom-filters.md) has no false negatives only for keys that have already been added to it. Keep the filters inside the [LSM tree](../04-storage/04-lsm-trees.md#5-skipping-files-with-bloom-filters). Each one covers an immutable SSTable, so it can't be out of date, and reads also check the memtable.

An uncoordinated metadata cache causes the same bug. Before December 2020, S3 writes could update one part of its metadata cache while reads hit another. S3 kept the cache for latency, changed how metadata updates replicate so each object's changes have a clear order, and added a **witness** notified of every change so a read can [check whether its cached entry is out of date](https://www.allthingsdistributed.com/2021/04/s3-strong-consistency.html). If it is, S3 falls back to the persistence layer. This design avoids a separate metadata cache and reads directly from the index leader, which keeps hot rows in memory.

---

## 8. Key design

### Object rows and versions

Each object version has the sort key `(bucket_id, key, seq)`:

- `bucket_id` is random so newly created buckets do not all land in the same part of the index.
- `seq` is a **monotonic sequence number** sorted from highest to lowest within each key, so the newest version always sits first.

The Raft leader assigns `seq` from **one monotonic counter per partition** in memory, rather than one counter per object key (or wall-clock timestamps, which can skew or collide). A per-key counter would force every `PUT` to read the key's previous row from disk just to learn `n + 1`, require storing 1 trillion counters, and reset to `1` if all versions of a key were deleted and recreated. One partition counter avoids all three and doubles as the commit order for the partition's change log (section 7).

Other keys in the partition take the numbers in between (so `u42/sunset.jpg` jumps from `seq 41` to `seq 57`), and a higher `seq` still guarantees a later commit for that key. On a partition split at `100`, both halves continue from `100`; on a merge of `100` and `250`, the merged partition continues from `250`, so `seq` never moves backwards. Clients see an opaque random `version_id` instead of `seq`.

In a versioned bucket, two PUTs and two DELETEs of `u42/sunset.jpg` produce this sequence:

![Compact four-step progression: PUT v1, PUT v2, DELETE adds delete marker v3 so GET returns 404, and DELETE ?versionId=v3 removes the marker so GET returns v2.](assets/object-storage/02-versions.svg)

A plain `DELETE` inserts a **delete marker** (`v3`) ahead of `v2`, so `GET` returns 404 while `?versionId=v2` still returns `v2`. Deleting `v3` by its ID removes the marker and restores `v2`, while deleting `v2` permanently removes that row so garbage collection reclaims its bytes later ([S3 works the same way](https://docs.aws.amazon.com/AmazonS3/latest/userguide/DeleteMarker.html)). In an unversioned bucket, `PUT` replaces the old row in one transaction and `DELETE` removes it directly; neither mode needs a separate "current version" pointer because the newest row always sits first.

> [!NOTE]
> **Delete markers vs. LSM tombstones vs. MVCC (`xmin`/`xmax`).** An S3 delete marker is an ordinary, customer-visible row in the index (`kind=delete_marker`), not a storage-engine delete. By contrast, an **LSM tombstone** is an internal marker written when a row is *permanently* deleted (such as `DELETE ?versionId=v2` or a delete in a non-versioned bucket); LSM compaction eventually drops both the tombstone and the shadowed row. **MVCC** (`xmin`/`xmax` in B-tree databases like Postgres) handles short-lived transaction isolation so concurrent readers don't see uncommitted writes, and vacuum reclaims old tuples quickly. Object versioning cannot rely on MVCC because old versions and delete markers must remain durable and queryable for years.

### Range partitions and storage engine

The object index is split into 50,000 **range partitions** of `(bucket_id, key)`, each about 10 GB and replicated across three zones with [Raft](../06-consistency/05-consensus-leases-and-fencing.md#7-raft).

![The ordered key space is split into 10 GB range partitions, each backed by 3 Raft replicas and an LSM tree on NVMe. After P2 splits between keys into P2a and P2b at epoch 4, a front end with a stale epoch 3 map sends PUT u42/sunset.jpg to P2a (1), P2a rejects the stale epoch so the front end refreshes its map (2), and the retry commits on P2b at epoch 4 (3).](assets/object-storage/18-range-partitions.svg)

Keeping keys in order lets `LIST` scan contiguous rows. Hashing the full key would scatter a prefix across all 50,000 partitions and force every page to fan out and merge, though it spreads writes more evenly; S3 directory buckets (S3 Express One Zone) make that trade and [return LIST results in no particular order](https://docs.aws.amazon.com/AmazonS3/latest/userguide/directory-buckets-overview.html).

Front ends cache the range-to-partition map. When a partition splits (always between keys, never inside one key's versions), both new halves increment their **range epoch**. In the figure, a front end with a stale map sends `PUT u42/sunset.jpg` at `epoch 3` **(1)**, `P2a` rejects the stale epoch so the front end refreshes **(2)**, and the retry commits on `P2b` at `epoch 4` **(3)**. Because splits cannot break up a single key, S3 recommends [fewer than 100,000 versions per object](https://docs.aws.amazon.com/AmazonS3/latest/userguide/troubleshooting-versioning.html).

Both **LSM trees** and **B-trees** support ordered range scans for `LIST` and fast point lookups for `GET`, so either can back a partition:

| Storage engine | Strength | Trade-off |
| --- | --- | --- |
| **LSM tree (this design)** | Turns heavy random metadata writes (PUTs, multipart commits, deletes) into sequential NVMe appends with lower space amplification. | Tombstones from permanent deletes accumulate until compaction and can slow `LIST` scans. |
| **B-tree (e.g., FoundationDB Redwood)** | Predictable read latency with lower read amplification. | Higher random write amplification under heavy ingest. |

### Listing with a delimiter

Object keys have no real directories; `/` is just another byte in the key. Pixie can still list `u42/` like a folder:

```http
GET /pixie-photos?list-type=2&prefix=u42/&delimiter=/
```

![Compact diagram of LIST with prefix u42/ and delimiter /. Step 1 seeks to u42/ and emits 3 direct keys. Step 2 hits an extra / at u42/trips/2025/beach.jpg and records u42/trips/ in CommonPrefixes. Step 3 seeks to u42/trips0 (ASCII 48 right after / at 47) to skip the entire nested group in one seek. Step 4 stops at u43/avatar.png.](assets/object-storage/03-list-delimiter.svg)

If a prefix contains many delete markers or uncompacted LSM tombstones, `LIST` still has to scan past them even when it returns few live keys (section 17).

Each page returns up to 1,000 results (counting both keys and common prefixes) plus a **continuation token** holding the last returned key or prefix. If a page spans partitions, the front end walks them in order and checks their range epochs so splits cannot leave a gap. Each page reflects every key committed before that page request began, but different pages read at different times, so a multi-page `LIST` is not a point-in-time snapshot. At 50 ms per page, scanning 1 billion keys sequentially takes about 14 hours, so full-bucket jobs either list prefixes in parallel or read the daily inventory report.

### System layout, cells, and technology choices

![System layout and physical containment. (1) Stateless region-wide front ends with local NVMe block cache parse Cell 7 from x7031. (2) Region-wide Raft-replicated metadata DBs: Object Index (50K LSM/NVMe ranges plus Kafka change log) and Bucket DB. (3) Per-cell Raft Placement and Extent Map translates 1 GB file x7031 to physical nodes and drives and enforces open-extent epoch fencing. (4) Storage nodes (HDD plus NVMe journal) replicate per extent across AZ a, b, and c. (5) Nested physical containment inside Cell 7 from storage node to 16 TB drive to 1 GB extent x7031 to 2 MB sunset.jpg.](assets/object-storage/19-cells-and-extents.svg)

The system splits a **region-wide control and metadata layer** from **20 independent storage cells**, each spanning all three availability zones:

| Component | Scope | Storage & replication | Choice & why | Alternative |
| --- | --- | --- | --- | --- |
| **Front ends & data cache (1)** | Region-wide | Stateless; local memory/NVMe cache | Caches immutable blocks by version ID plus bucket and cell maps; parses `Cell 7` directly from `x7031`. | Shared cache service |
| **Object index & events (2)** | Region-wide | 1.5 PB NVMe · 50K Raft groups (3 AZs) | Range-partitioned LSM KV store for ordered `LIST` and atomic single-key commits; transactional outbox copied to [Kafka](../14-kafka/01-topics-partitions-and-the-log.md). | B-tree KV (e.g., FoundationDB Redwood) or Spanner |
| **Bucket DB (2)** | Region-wide | Small Raft-replicated DB (3 AZs) | Holds unique bucket names (`pixie-photos → b42`) and policies; heavily cached on front ends. | Separate deployment of index engine |
| **Placement & extent map (3)** | Per cell (×20) | 300 GB total · 20 independent Raft DBs | Maps logical 1 GB extent IDs to physical `(node, drive)` locations; limits placement blast radius to 1 cell. | Single global extent map (larger blast radius) |
| **Storage nodes & extents (4)** | Per cell (×20) | ~10K HDDs/cell (~5.6K after 5+4) + NVMe journal | Cheap sequential capacity on HDDs with NVMe WAL for low-latency appends; replicated per extent across 3 AZs. | All-SSD tier for random-IOPS-bound workloads |

#### Why region-wide metadata and cellular storage

Keeping the object index **(2)** region-wide lets any bucket place new extents across the whole fleet without manual bucket-to-cell sharding. Splitting the storage fleet into 20 independent cells bounds the blast radius of a placement bug or bad rollout to 5% of capacity. Encoding the cell number inside `extent_id` (`x7031` → Cell 7) removes the need for a global directory: front ends **(1)** route straight to Cell 7's extent map **(3)** on reads, and spill new `PUT`s to healthy cells (`Cell 8..20`) if Cell 7 degrades.

#### Per-extent replication and open-extent fencing

As **(4)** and **(5)** show, an extent (`x7031`) is a 1 GB file inside a 16 TB drive (~16,000 files per drive, ~36 drives per server). Storage nodes are never mirrored 1-to-1; instead, replication happens **per extent** across three zones (`N12/DrvA`, `N44/DrvB`, `N89/DrvC`), while a neighboring file `x7032` on Drive A places its other copies on different drives so repairs fan out across the cell.

Every extent-map update increments `epoch`. Sealed bytes never change, so front ends safely read with a cached older epoch and refresh only if the storage node rejects a moved extent. On an open extent, one node holds a primary lease and `epoch` from **(3)**; here `epoch` acts as a **fencing token** so storage replicas reject **split-brain** appends from a slow or partitioned old primary ([Leases and fencing](../06-consistency/05-consensus-leases-and-fencing.md#13-fencing-tokens)).

#### Bootstrap independence

The object store cannot depend on itself to recover. The live index, bucket DB, and extent maps run on their own dedicated NVMe drives, and their backups live on separate storage outside the object store so operators can restore metadata without needing that same index to locate the backup.

---

## 9. Baseline architecture

![Clients send requests to front ends. Front ends append object bytes to replicas in three zones, then commit the location to the index. They cache locations from the placement service. Background services encode, scrub, repair and compact extents, run lifecycle rules and copy changes to another region.](assets/object-storage/04-architecture.svg)

The main services are:

- **Front ends** check requests, encrypt and stream bytes, and coordinate each request. They don't store permanent data.
- The **index service** stores object, upload and part rows. Only a partition's leader commits its changes.
- A **placement service** in each cell chooses drives, seals extents and updates the extent map.
- **Storage nodes** store replicas and fragments, and verify their checksums when reading them.
- **Background workers** encode extents and find, repair or remove data. They change the extent map or index only if the entry hasn't changed since they read it.

### Following a PUT

![A PUT has six steps. Steps 2 and 3 save the photo on three replicas. Step 5 commits the index row, making the photo visible, before step 6 returns 200. After step 3, a crash can leave unused bytes, but the object isn't visible until the commit.](assets/object-storage/05-put-path.svg)

1. The client sends the photo and its checksum. The front end verifies the signature, then checks access, bucket settings and request limits.
2. It chooses a random version ID and creates a data key for this object. As it receives the photo, it calculates the checksum, encrypts the bytes in blocks and sends them to the primary for open extent x7031. The primary chooses offset 412 MB and forwards the record to replicas in the other two zones.
3. All three nodes save the record, usually in an NVMe journal (in mechanism, a [write-ahead log](../04-storage/02-write-ahead-logging.md)), before confirming the write. They can copy it from the journal to a hard drive later. If a node restarts first, it replays the journal.
4. The front end checks its checksum against the client's. If they don't match, it returns `400 BadDigest` without committing the object.
5. It sends the metadata and location to the leader for the key. In one Raft transaction, the leader checks any conditions, assigns `seq` and adds the row. The commit succeeds when a majority of replicas have saved it.
6. The front end returns 200 with the ETag and, for a versioned bucket, the version ID.

The photo is durable after step 3, but clients can't see it until the commit in step 5. After step 5, a later GET can find it even if the client never gets the response. If the index row were added first, a crash before step 3 could leave a visible row with no bytes.

Storing all three copies before the response is also what Azure Storage does. Its [2011 paper](https://sigops.org/s/conferences/sosp/2011/current/2011-Cascais/printable/11-calder.pdf) describes 1 GB extents, three replicas and journal drives.

If an append isn't confirmed by all three replicas, the placement service first revokes the primary's append lease. It asks the replicas it can reach for their lengths, blocks further writes and seals the extent at the shortest length. Every confirmed record is on all three replicas, so it falls within that length. Another record may be there too, even if its PUT didn't get a response. If it has no row, it's unused. A replica that was unreachable must match the sealed length before it can be used again. The front end retries the append in another extent, and the placement service replaces any missing copy of the first.

If a request stops partway through:

| Failure | What's left behind | What happens next |
| --- | --- | --- |
| The client disconnects before the commit | A partial or complete record with no row | The object isn't visible. Garbage collection removes the record later. |
| A storage node fails before it confirms | Possibly unused bytes in an extent | The front end writes a new copy to another extent, then commits that location. |
| The checksums don't match | A complete record with no row | The request fails, and garbage collection removes the record later. |
| The front end fails before the commit | A complete record with no row | The client may retry. Garbage collection removes the first record. |
| The front end fails after the commit | A visible object | The client may time out even though the PUT worked. |
| The leader fails during the commit | The row may or may not be there | The front end retries with the same version ID and bytes, and gets the first result if the commit worked. |

For that last case, the partition saves the result of each commit under its version ID, in the same transaction, for at least 24 hours. Commits are allowed for only six hours after the bytes are written (section 13). If another PUT has since replaced the object, the retry still gets its original result and doesn't add the old version again.

### Concurrent writes, conditions, and client retries

When two clients send unconditional `PUT`s to the same key, the Raft leader commits them one at a time. In this design, the second commit becomes current (S3 instead lets the request with the [latest timestamp win](https://docs.aws.amazon.com/AmazonS3/latest/userguide/Welcome.html#ConsistencyModel)). Because each version is immutable and committed in one row, readers always see one complete version, never a mix of two writes.

To prevent one writer from silently overwriting another, clients use conditional headers checked atomically by the index leader in the same commit transaction:

- `If-None-Match: *` creates the object only if no current version exists.
- `If-Match: <old ETag>` replaces the object only if its current ETag still matches (compare-and-swap). If two clients both read `e1` and send `If-Match: e1`, the first commits `e2` and the second gets `412 Precondition Failed`.

S3 supports [both conditions](https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes.html) and can also return `409` on simultaneous conflicting writes (for `PutObject`, re-read and retry if still needed; for a failed multipart completion, S3 may require a new upload).

These same conditions matter when a client retries after a timeout. Unlike an internal front-end commit retry (which reuses the same `version_id` and hits the 24-hour commit cache above), a client retry opens a new request with a **new** `version_id`:

| PUT type | What a client retry after a timeout can do |
| --- | --- |
| Unversioned bucket | Overwrites the key again; if another client wrote in between, the retry silently erases that write. |
| Versioned bucket | Creates a duplicate version with the same bytes. |
| `If-None-Match: *` | Returns `412` if the timed-out attempt actually succeeded. |
| `If-Match: <old ETag>` | Returns `412` if either the timed-out attempt or another client changed the object. |

To tell whether a `412` came from your own timed-out write or from another client, store a random operation ID in the object's metadata on the conditional `PUT` and inspect it with `HEAD` on `412`. If the ID matches, your first attempt succeeded; if not, another writer is current (though your write may have succeeded before theirs). For strict end-to-end deduplication, keep a separate operation record ([Idempotency tokens](../06-consistency/04-idempotency-tokens.md)).

### Following a GET

1. The front end verifies the signature, checks bucket-level access, and asks the key's index leader for the newest row. To guarantee strong consistency, the leader confirms it has not been replaced (via a majority heartbeat or a bounded-clock lease) so a partitioned leader cannot [return stale data](../06-consistency/05-consensus-leases-and-fencing.md#stale-reads-from-a-partitioned-leader). If no row exists, or the top row is a delete marker, it returns `404` (S3 returns `403` when the caller lacks list permission so callers cannot probe which keys exist).
2. The front end checks object-level rules (such as tags), unwraps the object's data key, and looks up `x7031` in its cached extent map.
3. Because `x7031` still has three full copies here, the front end picks a healthy replica and requests 2 MB at offset 412 MB.
4. The storage node reads 2 MB, verifies its on-disk block checksums, and returns the ciphertext. The front end decrypts and authenticates each block as it arrives and streams plaintext to the client.

Reads verify integrity twice and encrypt in independent blocks rather than encrypting the whole object as one stream, because each layer catches a different failure:

| Layer | What runs on GET | Why it is needed |
| --- | --- | --- |
| **Storage node** | Verifies on-disk block checksums (covering ciphertext plus extent/block IDs) | Catches silent drive corruption (bit rot) or misdirected reads on disk. On failure, the front end immediately retries another replica instead of returning corrupt bytes. |
| **Front end (encryption at rest)** | Decrypts blocks with the object's data key from the index row | Storage nodes hold only ciphertext and never see keys, so stolen or decommissioned drives expose nothing. |
| **Front end (authenticated blocks)** | Verifies each block's auth tag (e.g., AES-GCM) before streaming | Catches in-transit network/memory corruption and block tampering. Independent per-block encryption lets **byte-range `GET`s** decrypt only the requested range (instead of starting from byte 0) and lets large `GET`s stream the first byte immediately without buffering the whole object. |

A range request verifies only the blocks it reads, not the whole-object checksum. If an object spans multiple extents, the front end prefetches the next extent while streaming the current one. If compaction moves the object mid-read, the old extent remains readable during its seven-day quarantine; for longer reads, the front end re-reads the same `version_id` row and resumes from the next byte.

These are planning targets for server work at p50, assuming no drive queues and lease-based leader reads:

| Step | GET first byte | 2 MB PUT, after upload |
| --- | ---: | ---: |
| Request and access checks | 2 ms | 2 ms |
| Append to three nodes | none | 8 ms |
| Index read or commit | 4 ms | 8 ms |
| Extent map | under 1 ms from cache | under 1 ms from cache |
| Hard drive and internal network | 15 ms | included in the append |
| Encryption, checksums and other work | 4 ms | 4 ms |
| **Total** | **about 25 ms** | **about 22 ms** |

Drive queues can make the slowest reads much slower. Measure p99 for the whole request; adding the p99 of each step doesn't give you that number. Section 10 covers how to handle a slow drive.

---

## 10. Scaling bottleneck: storage cost and erasure coding

Each new PUT goes to three full copies, one in each availability zone. If we kept all three copies forever, every 1 GB extent would use 3 GB of disk. At 1 EB of customer data, that means 3 EB of disk. Once the store seals an extent and stops appending to it, it can keep the same bytes with less redundancy on disk.

### How 1 GB takes 1.8 GB on disk

![Three full 1 GB copies take 3 GB. Five 200 MB data fragments and four 200 MB parity fragments take 1.8 GB. The difference is 1.2 GB per extent.](assets/object-storage/06-encode-extent.svg)

Take the sealed 1 GB extent `x7031`. An encoder cuts it into five consecutive 200 MB pieces, `D1` through `D5`. These **data fragments** contain the original bytes. It then calculates four more 200 MB pieces, `P1` through `P4`. These **parity fragments** hold values calculated from the data. Save each of the nine fragments on a separate drive.

To see why parity helps, start with two values, `3` and `5`. Save their sum, `8`, as a third value. If the drive holding `5` fails, the system has `3` and `8`, so it can recover `5` by subtracting. **Reed–Solomon** is the erasure code used here. It calculates a different combination for each parity fragment so that any five of the nine fragments contain enough information to recover the data. Its byte arithmetic keeps each parity result within one byte.

`5+4` means five data fragments plus four parity fragments. More generally, with `k` data fragments and `m` parity fragments, you store `k + m` pieces and need any `k` to recover. The storage multiplier is `(k + m) / k`. For `x7031`, the data still takes 1 GB and the four parity fragments add 800 MB, so the total is **1.8 GB**, or **40% less disk space** than three full copies. [Ceph erasure-coding documentation](https://docs.ceph.com/en/reef/rados/operations/erasure-code/#erasure-coded-pool-overhead)

### Choosing `5+4` for three availability zones

![Each zone starts with three fragments. Losing zone c takes D3, P1 and P4 offline, leaving six. Losing the drive that holds P3 leaves five, enough to recover x7031.](assets/object-storage/07-zone-loss.svg)

Section 2 requires the extent to stay readable after losing one zone and one more drive. Start with nine fragments, three per zone on distinct racks. Losing a zone makes three fragments unavailable. One more drive takes a fourth. That leaves `9 − 3 − 1 = 5` fragments, so the code must recover from five. With nine fragments, five data and four parity is the lowest storage cost that meets that requirement.

For any placement, count how many fragments sit together in the biggest zone. The parity count has to cover that zone's entire share plus the extra drive.

| Code | Disk per 1 GB | Fragments per zone | Left after worst zone + drive loss | Needed |
| --- | ---: | --- | --- | --- |
| 3 full copies | 3.00 GB | 1, 1, 1 | 1 | 1 ✓ |
| `10+4` | 1.40 GB | 5, 5, 4 | 8 | 10 ✗ |
| `6+3` | 1.50 GB | 3, 3, 3 | 5 | 6 ✗ |
| `3+3` | 2.00 GB | 2, 2, 2 | 3 | 3 ✓ |
| **`5+4`** | **1.80 GB** | **3, 3, 3** | **5** | **5 ✓** |
| `7+5` | 1.71 GB | 4, 4, 4 | 7 | 7 ✓ |
| `11+7` | 1.64 GB | 6, 6, 6 | 11 | 11 ✓ |

`10+4` needs ten fragments and already falls to nine when a zone of five goes down. `6+3` survives the zone loss and uses every remaining fragment to recover. `3+3` also meets the full requirement and needs only six racks. This design uses `5+4` to save 200 MB per GB compared with `3+3`. Each cell can place the extent on nine separate racks, and the read budget below covers reads from five drives during recovery. Wider codes can save more space as long as the fleet can handle their higher rack count and repair traffic.

> [!NOTE]
> S3 Standard documents that it can withstand the loss of an entire Availability Zone. The `5+4` choice here comes from this design's zone-plus-drive requirement. [S3 durability documentation](https://docs.aws.amazon.com/AmazonS3/latest/userguide/DataDurability.html)

### Switching `x7031` from replicas to fragments

The placement service stops appends and fixes the extent's final length when it fills, ages out, or has an append failure. A background worker can now encode a stable set of bytes while reads continue using the replicas. 

1. The worker reads and verifies a sealed replica of `x7031`, then creates the nine fragments.
2. It writes all nine fragments and reads them back to verify their checksums and that they reconstruct `x7031`. The replicas still serve reads if the worker fails here.
3. It updates the extent map from `epoch 4` (three replica locations) to `epoch 5` (nine fragment locations), only if the entry is still at `epoch 4`. If another worker won the update, it discards its own fragments.
4. It keeps the replicas for an hour while readers using cached `epoch 4` entries finish. After deletion, readers with stale locations refresh the extent map and retry.

The object index row for `u42/sunset.jpg` keeps the same `(extent_id, offset, length)` values, `x7031`, `412 MB`, and `2 MB`. Only the extent map changes where those bytes are read from.

### Reading the photo with and without its drive

![The photo starts at 412 MB in x7031, or 12 MB into D3. A normal read gets 2 MB from D3. With zone c down, the front end gets 2 MB each from D1, D2, D4, D5 and P2 and rebuilds the same photo.](assets/object-storage/08-degraded-read.svg)

**Normal read.** `D3` starts at offset 400 MB in the extent, so the photo at 412 MB starts 12 MB into `D3`. The front end asks one drive for the 2 MB from offset 12 MB up to 14 MB. A photo that crosses a fragment boundary needs a read from each side. For 1 MB objects with evenly distributed offsets, that happens for about `1 / 200 = 0.5%` of reads.

**Degraded read.** If zone c goes down, `D3` is unavailable. The front end reads the same 12–14 MB range from `D1`, `D2`, `D4`, `D5` and `P2`. Each parity byte was computed from the matching position in the five data fragments. That lets the front end rebuild just the requested 2 MB from those five ranges, then check the authentication tags and stream the photo. `P3` can take the place of any one of the five if its read fails. The system reads 10 MB across five drives to return the same 2 MB. [Reed–Solomon range reconstruction implementation](https://github.com/Backblaze/JavaReedSolomon/blob/master/src/main/java/com/backblaze/erasure/ReedSolomon.java)

**Hedged read.** If the direct read is slow, the front end can start the same five-way reconstruction in parallel and return whichever finishes first. That can issue up to six reads, including the original. Cap hedges to a small share of requests (for example, 2%) and disable them if drive queues rise. A three-copy extent can hedge with just one extra read from another replica.

### Fleet sizing after encoding: capacity vs. random reads

**Disk space.** With 1 EB of customer data and 16 TB usable per drive:

```text
Three copies   3.0 × 1 EB / 16 TB = 187,500 drives
5+4 encoding   1.8 × 1 EB / 16 TB = 112,500 drives
```

Use the larger of the drive counts for disk space and for peak reads with a zone down. [Small-object sizing drill](#21-drill-questions)

**Encoding backlog.** Data waiting to be encoded still takes `3 GB` per GB instead of `1.8 GB`. A day's backlog of about `1.7 PB` of new data needs roughly `2 PB` of extra space.

### Staff-level coding trade-offs

- Reed–Solomon repair reads `k` fragments. Parity for smaller groups can cut that cost. Azure's code rebuilds a missing data fragment with six reads instead of twelve. [Azure paper](https://www.usenix.org/system/files/conference/atc12/atc12-final181_0.pdf)
- Count what survives the largest failure you need to handle. Facebook f4 uses local coding for drive failures and adds parity in a separate datacenter for site loss. [f4 paper](https://www.usenix.org/conference/osdi14/technical-sessions/presentation/muralidhar)
- Replicate first to pack small PUTs and encode in the background. Encoding large uploads inline saves the replica writes, but the PUT waits for more drives.

### Check your understanding

1. Why does adding four parity fragments cost only 800 MB? Each one is computed from all five data fragments and takes up the same 200 MB as one data fragment.
2. Zone c goes down and the drive holding `P3` fails. Can we still read the photo? Yes. `D1`, `D2`, `D4`, `D5` and `P2` provide the five matching ranges needed to rebuild it.
3. What do you size again after choosing a code? Count the drives needed for capacity and for reads during a failure, and use the larger number. Account for temporary copies while encoding catches up.

---

## 11. Durability

Losing one drive rarely loses data. Data loss happens when **more than `m` fragments of the same extent fail before repairs finish**, or when a correlated failure, silent corruption, or software bug hits multiple copies together.

### Keep the repair window (`T`) short

![Compact comparison of short vs long repair window T for a 5+4 extent. Left: short T finishes rebuilding back to 9 fragments safely. Right: long T allows four more drives to fail, dropping below 5 needed and losing data; risk grows as T^4.](assets/object-storage/09-repair-window.svg)

Once the first drive fails, the extent enters a race against time called the **repair window `T`** (detecting the failure, waiting out transient reboots, and rebuilding the missing fragment). To lose a `5+4` extent, all four remaining parity margins (`m = 4`) must fail inside that same window before the first drive is rebuilt.

Every extra hour an extent stays degraded widens the window for *each* of those `m` extra failures, so loss risk multiplies exponentially with `T` (`T^m`, or `T⁴` for `5+4`). Doubling `T` increases loss risk by `16×`; letting repair slip from one day to seven days increases it by `7⁴ ≈ 2,400×` ([worked estimate](#21-drill-questions)).

> [!IMPORTANT]
> Shrinking `T` (fast detection and fast parallel rebuild) protects data as powerfully as adding extra parity, at zero extra disk cost. Never treat independent drive-failure math as proof of eleven nines: once drive math drops below `~10⁻⁸`, real data loss comes from **correlated failures**, **silent corruption**, **delete bugs**, and **lost metadata**.

### How to keep `T` tiny: declustered parallel repair

![Compact comparison of single-spare rebuild vs declustered parallel repair. Left: rebuilding 16 TB onto 1 spare drive at 150 MB/s takes ~30 hours. Right: spreading 80,000 fragments across ~5,000 drives at 10 MB/s each rebuilds in ~32 minutes.](assets/object-storage/10-repair.svg)

Rebuilding a dead 16 TB drive onto a single spare drive bottlenecks on that one spare's write speed (~30 hours), stretching `T` to more than a day. **Declustered placement** solves this by spreading every extent's fragments across different random drives in the cell: when one drive dies, thousands of healthy drives read and write its 80,000 fragments in parallel, collapsing `T` from **~30 hours to ~32 minutes** (~60× faster).

> [!IMPORTANT]
> Fast parallel repair is how you keep `T` tiny, but blind repair can trigger self-inflicted outages. Protect the repair loop with four guardrails below.

- Repair lowest-redundancy extents first (5 fragments left goes ahead of 8 left).
- Wait ~15 minutes before rebuilding an unresponsive server (Google found [over 90% of node outages](https://research.google/pubs/availability-in-globally-distributed-storage-systems/) recover within 15 minutes); start immediately for dead drives or critically degraded extents.
- Circuit-break bulk repair if >5% of a zone disappears at once (likely a network partition, not dead drives), continuing only for at-risk extents, and throttle repair I/O so customer reads stay fast.
- Publish each rebuilt fragment with a compare-and-swap on the extent map's `epoch` so concurrent workers never overwrite a newer entry.

> [!NOTE]
> Wide declustering minimizes `T`, but creates more combinations of drives whose simultaneous failure hits at least one extent. [Copysets](https://www.usenix.org/conference/atc13/technical-sessions/presentation/cidon) limit placement to fewer drive sets, reducing how often loss events occur while increasing how much data each incident affects.

### Silent corruption (bit rot) and scrubbing

Hard drives can silently corrupt bytes or return valid bytes from the wrong sector without reporting an I/O error. Every block stores a checksum covering both its **bytes and its identity** (`extent_id`, `fragment_id`, `block_id`), verified on every read.

Because cold objects may go unread for months, a background **scrubber** continuously reads and verifies every fragment on a 30-day cycle (~6 MB/s per drive, the largest steady-state background I/O). On a checksum mismatch, it rebuilds the fragment from five healthy peers, verifies the result before swapping it in, and retires drives that accumulate errors.

### Correlated failures, permanent zone loss, and delete bugs

Google's storage study found that [37% of node failures](https://research.google/pubs/availability-in-globally-distributed-storage-systems/) occur in bursts of two or more nodes. Four defenses cover the non-independent failures that drive real-world data loss:

| Failure class | Why independent drive math misses it | Defense |
| --- | --- | --- |
| **Shared infrastructure & firmware** | One bad power feed, rack switch, or firmware bug hits many drives together. | Spread all nine fragments across distinct racks, power feeds, drive models, and firmware versions; roll out firmware one zone and a small canary slice at a time; check extent redundancy before draining any rack. |
| **Permanent zone destruction** | Destroys a third of capacity (`0.6 EB`) when the surviving two zones only hold `0.3 EB` of free headroom. | First restore one extra fragment per extent to regain safety margin (~10 days). Even if capacity is added to restore all nine fragments across two zones, one zone must hold ≥5 fragments, so a second zone loss still loses data; surviving full disaster requires a new third zone or cross-region replication (section 16). |
| **Delete bugs & bad rules** | A buggy GC worker or lifecycle rule can wipe live objects across all zones at once. | Isolate services that can delete data, rate-limit batch deletions, and preview batches before running (section 13). |
| **Silent drift** | Unnoticed orphan deletions or placement violations weaken redundancy before a drive fails. | Run an independent continuous auditor verifying that every live index row points to checksummed bytes and every extent meets its placement rules. |

### Protecting the object index

Losing an index partition makes its objects unfindable even when their extent bytes survive, so the index follows standard Raft database durability (3 replicas across 3 zones, out-of-band backups, and WAL/log replay). Two object-store specifics matter in interviews: first, adding more Raft replicas (`5` or `7`) across three zones does not survive a zone plus one replica loss, because losing the largest zone still leaves an exact majority (`3` or `4`); second, index backups (7-day retention) must be stored outside the object store and matched by a 7-day quarantine on deleted extents so a restored index never points to reclaimed bytes (section 13).

---

## 12. Scaling bottleneck: hot ranges, objects and drives

Having 50,000 index partitions and 112,500 drives does not prevent skew: one hot prefix, viral object, or busy spindle can saturate while the rest of the fleet sits idle.

- Monotonic keys (hot index range)
  - Keys starting with timestamps always sort last; splitting the partition moves old keys left while 100% of new writes still hit the rightmost half.
  - Prepend a short hash prefix (e.g., 16 prefixes turns 10K writes/s on one partition into ~625/s each, trading 16 merged `LIST`s to read a time range) or use random IDs if time-ordered `LIST` isn't needed.
  - Ramp traffic gradually or pre-split before launches: S3 supports at least [3,500 writes or 11,000 reads/s per partitioned prefix](https://docs.aws.amazon.com/AmazonS3/latest/userguide/optimizing-performance.html) (GCS recommends [doubling at most every 20 minutes](https://cloud.google.com/storage/docs/request-rate)) and returns `503 Slow Down` while splitting.
- Hot objects (viral reads)
  - Put a CDN (using versioned keys) in front of public hot objects and cache immutable blocks by `version_id` on front ends.
  - Every `GET` still hits the index leader for strong consistency, so front ends coalesce concurrent lookups for the same key using linearizable coalescing (below).
- Hot drives (IOPS skew)
  - HDD capacity grows far faster than random IOPS, so one busy extent can stall unrelated tenants sharing that spindle.
  - Spread new extents by both free space and live load (power-of-two choices), serve hot reads from front-end cache or alternate replicas, and migrate hot extents to cooler drives or NVMe via an extent-map CAS update without touching the index ([S3 storage fleet talk](https://www.allthingsdistributed.com/2023/07/building-and-operating-a-pretty-big-storage-system.html)).
- Overload (`503 Slow Down`)
  - Enforce per-account, per-bucket, and per-partition quotas ([Distributed Rate Limiter](01-distributed-rate-limiter.md)).
  - Shed load in strict priority order: stop hedged reads → pause scrubbing, compaction, and non-urgent repairs → keep repairing critically degraded extents (≤1 spare fragment) → return `503 Slow Down` so clients back off with jitter.

> [!WARNING]
> **Linearizable lookup coalescing (interview trap).** Suppose lookup `L1` starts and reads `v1`, then a `PUT` commits `v2` and returns `200`, and a new `GET` arrives before `L1` finishes. That new `GET` **cannot** share `L1`'s result (it would return stale `v1`). It must wait for a new lookup `L2` that starts *after* it arrives; any other `GET`s already waiting can share `L2`. With 165 front ends, the index leader still sees at most 165 concurrent lookups for a viral key.

---

## 13. Deletes and garbage collection

A `DELETE` updates only the object index (removing the row, or adding a delete marker if versioning is on). The object's bytes stay inside a 1 GB extent shared with ~1,000 other objects, alongside dead bytes from overwrites, failed `PUT`s, and aborted multipart uploads.

### Compacting an extent

**Compaction** reclaims dead space by copying only the still-live records out of a fragmented extent into a fresh extent, updating their index locations, and deleting the old extent:

1. Use daily live-byte hints to pick sealed extents (>24 hours old) with at least 30% dead space.
2. Read each record's header and verify against the index leader (or manifest) whether any live version or open multipart part still points to `(x7031, offset)`.
3. Copy each live record to a new extent (`x9120`), verify checksums, and update the index row (or write a new manifest) with a **conditional commit** (`only if the row still exists and still points to x7031`). If a concurrent `DELETE` removed `v1` mid-compaction, the conditional update fails instead of resurrecting `v1`.
4. Once nothing references `x7031`, mark it **quarantined** for 7 days so in-flight reads finish and 7-day index backups remain restorable (~2% raw storage overhead at 30% dead space), then re-check references and delete it. If an old index backup is ever restored, replay the change log before serving traffic so legally deleted objects stay deleted.

Compacting at 30% dead space copies `0.7 GB` to reclaim `0.3 GB` (`2.3×` copy amplification; `1×` at 50%). Waiting longer reduces write amplification at the cost of extra disk space, so compact well before drives approach full.

### Protecting an object while it's being uploaded

Because a `PUT` writes bytes to an extent *before* committing its index row, garbage collection could inspect a fresh upload mid-flight, see no index row yet, and delete live bytes before the `PUT` commits.

> [!IMPORTANT]
> Never delete unreferenced bytes younger than **24 hours**, and reject any new index commit more than **6 hours** after the record's signed storage-node write timestamp. The 18-hour gap absorbs clock skew: if a record has no index reference after 24 hours, it can never acquire one later.

For this invariant to hold, server-side copies and compaction always write fresh bytes (never pointing a new row at old bytes past the 6-hour window). Completing a multipart upload is the one safe exception, because its parts already hold index references that transfer atomically to the final object row in one transaction (section 6).

### Preventing unwanted deletes

Versioning protects against accidental plain `DELETE`s (which add a delete marker), not explicit `DELETE ?versionId=...` calls. **Object Lock** blocks permanent version deletes inside the index leader's delete transaction (enforced on lifecycle rules too):

- Compliance mode blocks everyone, including the account root user, from deleting the version or shortening retention (check privacy-law conflicts before enabling).
- Governance mode allows override only with an explicit bypass permission.
- A legal hold is an indefinite flag independent of retention dates.

A plain `DELETE` can still add a delete marker that [hides a locked version](https://docs.aws.amazon.com/AmazonS3/latest/userguide/object-lock.html), and GC retains its bytes because the locked row stays in the index. Separately, because each object has its own encryption key, destroying every copy of that key (**crypto-shredding**) renders its bytes unreadable once all index backups holding the wrapped key expire.

---

## 14. Storage classes and lifecycle

**Storage classes** let customers pay less for data they rarely read in exchange for slower retrieval or a fee when they do read it. Under the hood, colder tiers cut cost by storing data on cheaper, slower drives, using wider erasure codes with less overhead, or keeping copies in only one zone when the customer can recreate the data.

**Lifecycle rules** automatically move objects to cheaper classes or delete them once they reach a set age (and cancel old unfinished multipart uploads). A daily background scan reads index followers to find eligible objects, then moves or deletes each one through a conditional update on the index leader so a stale scan never touches a newer version or a locked object.

---

## 15. Security and tenant isolation

The front end checks each request in this order:

1. The signature, its timestamp and any session token. For a presigned URL, it also checks the expiry and everything the signature covers.
2. The caller's access to the bucket, object and version. An explicit deny wins over any allow. This check also runs before a cached block is returned.
3. The account's and bucket's request and bandwidth limits. Failed signatures count toward a separate limit, so someone else's bad requests don't use up a customer's quota.

The index leader then checks write conditions and locks when it commits the change.

Front ends cache bucket settings, so changes take time to reach all of them. S3 recommends waiting [15 minutes after you first enable versioning](https://docs.aws.amazon.com/AmazonS3/latest/userguide/Welcome.html#ConsistencyModel) before you write or delete objects. Give settings a version number. For changes that must apply everywhere at once, such as denying access, wait until every front end is using the new version before you report success. Remove any that can't confirm it.

With **envelope encryption**, each object has its own data key. A key from the KMS encrypts the data key, and the index row stores the result. To avoid a KMS call for every object, the KMS can issue a short-lived bucket key that encrypts the data keys. If someone loses access to the KMS key, the cached bucket key keeps working until it expires, so keep its lifetime short.

Limits on accounts, buckets and partitions keep one customer from slowing down others. **Shuffle sharding** also assigns each account to its own small set of front ends. Two accounts rarely have exactly the same set, so if one overloads its front ends, most others still have working ones. Index partitions and drives are still shared, so they need their own limits.

---

## 16. Replicating to another region

Cross-region replication is asynchronous by default and works like a standard **transactional outbox** driven by background workers:

1. Region A commits `v1` and appends a change event in the same Raft transaction, then returns `200` without waiting for Region B.
2. A background worker reads the event, copies the bytes to Region B, verifies checksums, and commits the row under the same `version_id` (deduplicating retries and tagging the source region so B never replicates it back to A). Turning on replication copies only new writes; a separate backfill job copies existing objects.

Three operational rules matter in interviews:

- Replication lag sets RPO: uncopied changes are lost if Region A dies permanently, so monitor the age of the *oldest* uncopied event rather than average lag. Zero RPO requires waiting for both regions on every `PUT`, which adds cross-region latency and forces a choice when one region is unreachable.
- Permanent version deletes and lifecycle actions are not replicated (and delete markers are off by default in [S3](https://docs.aws.amazon.com/AmazonS3/latest/userguide/replication-what-is-isnot-replicated.html)). Keep the replica in a separate account so a bug or stolen credentials in Region A cannot wipe Region B, and issue legally required deletions separately in each region.
- Allow only one active write region per bucket because each region assigns its own `seq`. Region A holds a [write lease](../06-consistency/05-consensus-leases-and-fencing.md#10-leases-to-amortize-consensus) from a small three-region consensus group; Region B can take over writes only after A's lease expires (plus clock-skew margin), because DNS cutover alone risks split-brain if clients still reach A. Reconcile versions before failing back ([Multi-Region and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md)).

---

## 17. Failure modes

### A zone goes down

First find out if this is a network problem, a power failure or permanent damage. Then count the index partitions without a majority and the extents with fewer than six fragments.

Extents encoded with 5+4 can be read and can lose one more fragment. About a third of reads are degraded. New extents store three replicas on three racks across the two remaining zones. This keeps writes available, but losing the zone with two replicas would leave only one. These extents stay replicated until the third zone returns. If the remaining zones don't have enough racks or space for three copies, reject new writes.

Every index partition has lost one of its three replicas. The other two are still a majority, but if either fails, that partition's writes and strong reads stop. Pause bulk repairs until you know whether the zone will come back, but keep repairing the extents most at risk (section 11). When the zone returns, verify its data before using it. Then move the new extents to all three zones and encode them.

### Drives fail after a firmware update

Stop the update, then find the extents with the fewest fragments. Compare the failed drives' models, firmware and racks. Repair the extents most at risk first, and keep the failed drives in case you need to recover data from them.

If an extent has fewer than five readable fragments, stop cleanup jobs that could remove other copies of its data. Look for replicas that haven't been removed yet, fragments on damaged drives that can still be read, and copies in another region. Check their identity and checksums before using them, then report anything you can't recover.

### Checksums fail on several drives

Compare the failures by drive, server and time. If several drives on one server return bad data, check its memory and storage controller. If it's just one drive, rebuild its damaged fragments from five good ones.

Also check data written or encoded by that server. If it damaged a record before calculating parity, all nine fragments can match their own checksums and still rebuild bad data. Use the original record checksums and any remaining replicas to find it.

### A new object returns 404

Check that the PUT returned success, and that nothing deleted the object afterward. Then read the row from the confirmed index leader. If it's there, the front end may have used an old leader, a lagging follower or a cached "not found" result. Every GET needs a confirmed, current index read (section 7).

If the row exists but the bytes don't, return an error and treat it as possible data loss. A 404 would hide the problem.

### One bucket's writes get 503s while other partitions are idle

Check the write rate for each partition and look at the newest keys. If every new key sorts last, splitting won't help (section 12). Keep the limit in place, add hash prefixes to new keys, and split those ranges before increasing traffic. If the keys are already spread out, a delayed split or an account limit may be the cause.

### A small prefix takes seconds to list

Compare the rows scanned with the keys returned. If the scan reads many rows but returns few keys, look for old versions and delete markers. Check that it skips old versions of each key and seeks past common prefixes (section 8). Use a lifecycle rule to remove old versions and expired delete markers, but only after checking recovery and retention rules. Adding partitions doesn't reduce the number of rows a scan has to read.

### Storage grows faster than customer data

Break down the extra storage into old versions, unfinished multipart uploads, unused space in extents, extents waiting out the seven-day safety period and replicas waiting to be encoded. Each has a different fix:

| What's growing | What to check |
| --- | --- |
| Old versions | lifecycle rules, retention and legal holds |
| Unfinished uploads | a rule to cancel old ones, and clients that never complete or cancel |
| Unused space | compaction errors or a threshold that's set too high |
| Extents in the safety period | whether the last delete or compaction batch was unusually large |
| Replicas | encoding errors or a lost zone |

Don't shorten the safety period to free up space.

### Garbage collection deletes a live object

Stop every job that can delete extents. Save its logs, the index backups and the extents it deleted, then find the affected rows. Compare their commit times with the write times in the record headers. A commit after six hours, a server-side copy that reused old bytes or a location update without a check would break the rules in section 13.

If the extent is still in its safety period, verify it and restore its map entry. Otherwise, use a copy in another region or another backup. Find the rule that failed, test it with delayed commits and late workers, and audit other extents before cleanup starts again.

### A lifecycle rule deletes the wrong objects

Pause the rule and stop cleanup for the affected bytes. If the rule added delete markers, remove those markers. If it permanently deleted versions, restore their rows and check that their bytes still exist. Reapply valid changes made after the backup, including legally required deletes. Before turning the rule back on, preview its changes, run a small batch and limit its speed.

### An index partition can't accept writes

Check whether a majority of its replicas can communicate, then look at their terms and most recent committed entries. With a majority, the new leader may still be catching up. Without one, writes and strong reads have to wait. Don't turn the one replica you can reach into a new group, because it might not have the latest committed writes.

Bring back replicas until there's a majority again. If that isn't possible, restore the backup and replay its committed log (section 11). Keep affected keys unavailable until you know which changes were committed, including deletes.

### A whole region goes down

For each bucket, check the oldest change that hasn't been copied, along with settings, encryption keys and spare capacity in the other region. Work out which objects could be missing. Wait for the old region's write lease to expire, then move one bucket at a time and watch for errors and missing objects (section 16).

Once the second region accepts writes, don't send them back to the first if something goes wrong. Keep the second region in use or pause writes. Compare both regions before moving anything back.

---

## 18. Migration playbook (S1)

![The store grows in four stages: a database and files on one server, three copies, packed extents with a range-partitioned index, then 5+4 encoding and several independent cells. Object keys and version IDs don't change when the storage layout changes.](assets/object-storage/16-growth.svg)

Grow only when measurements show you need to. The first three rows are Pixie's 2 MB photos. The last is the full store from section 4, which holds many customers' objects averaging 1 MB:

| Stage | Example size | What it has | Why it needs the next stage |
| --- | ---: | --- | --- |
| One server | 10,000 photos, 20 GB | a database, one file per photo and backups | If the drive fails, photos added since the last backup are lost. |
| Three copies | 10 million photos, 20 TB (60 TB raw) | a replicated database, and three checked copies of each file with repair | Reading each file takes extra disk operations, one database can't keep growing, and three copies use too much space. |
| Extents and ranges | 1 billion photos, 2 PB (3.6 PB raw) | packed extents, index ranges, 5+4 and compaction | A placement bug or bad update can affect every extent, and all the data is in one region. |
| Cells and regions | 1 trillion objects, 1 EB (1.8 EB raw) | separate cells, storage classes and a copy in another region | |

A small service should use a managed object store unless building one would save money. If you build one, get checksums, repair and tested backups working before you rely on its durability estimate.

### Moving files into extents

1. For new PUTs, save both the old file and an extent record, and store both locations in the row. The old file is still used for reads.
2. Copy older files in the background. For each version, check the size and checksum, then add its extent location only if the row hasn't changed.
3. Read both copies for a small share of GETs, but return the old one. Compare their bytes, errors and latency, and fix any differences.
4. Move reads to extents one key range at a time. Keep saving both copies for new writes, so you can switch reads back.
5. After an agreed safety period, stop writing the old files. Remove existing ones only after checking for references and backups.

Garbage collection has to count both locations as references during the move. Object keys and version IDs stay the same.

### Moving from three copies to 5+4

Encode a few older extents first. Follow the steps in section 10, but keep the replicas for a week instead of an hour. Send a small share of reads to the fragments, then compare their data, latency and drive use with the replicas. Pause if errors or the repair queue grow. Before replicas are removed, you can switch the map entry back if its epoch is still current. Afterward, you'd need to rebuild and verify three copies first.

### Splitting the index into ranges

For each key range:

1. Copy a snapshot to three new replicas, then apply changes from the old database's log.
2. Compare rows, deletes, retry results and change events until the copies match and the lag is low.
3. Stop the old owner from accepting writes for this range. Increase its range version, and make both owners reject requests with an old version. Apply the remaining changes.
4. Start the new leader, send it a small share of traffic, then move the rest of the range.

Until the new range accepts a write, you can give ownership back using another new range version. After that, copy its new changes back before you switch. Never let both owners accept writes. [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md#14-resharding-without-downtime) covers this in more detail.

### Moving extents between cells

An extent ID includes its cell, so moving its data creates a new extent. Copy and verify the records, then change each row only if it still has the old location, as compaction does. Keep the old extent until the checks in section 13 are complete. Start with extents that are rarely read, limit the copying speed, and stop if repairs or customer requests slow down.

---

## 19. Staff-level tradeoffs

### Cost model (S2)

| Cost | What changes it | In this example |
| --- | --- | --- |
| Drives, servers, racks and power | logical bytes × encoding, free space and the number of drives needed for reads | 1.8 EB raw and about 112,500 drives. Three copies would need 187,500. |
| Index storage | versions × row size × replicas | 1.5 PB before old versions and LSM overhead |
| Reads | requests, degraded reads, cache hits and background work | 5.3 reads/s per drive normally, or 18.7 with a zone down |
| Network | customer traffic plus traffic between services and zones | 660 GB/s of peak customer traffic, plus internal copies and repairs |
| Background work | new data, scrubbing, failures, compaction and storage class changes | about 6.2 MB/s per drive for a 30-day scrub cycle |
| Recovery | backups, replicas in other regions and data kept after deletion | about 35 PB of raw storage, or 2%, for compacted extents kept for seven days |

To see how much the raw storage costs, suppose one raw TB costs $5 a month, including drives, power, servers and space:

```text
3 copies   3.0 million raw TB × $5   = $15 million a month
5+4        1.8 million raw TB × $5   =  $9 million a month
Saving                               =  $6 million a month
```

The $5 is only an example, so use your own costs. Some of the saving pays for the extra CPU, network traffic and repair reads that 5+4 needs. Compare both options with the same free space and peak traffic.

Lowering one cost can raise another:

- A wider code uses less storage, but repairs read more drives and transfer more data.
- Waiting for more unused space before compaction means less copying, but uses more drives.
- Scrubbing less often saves drive time, but takes longer to find damaged data.
- Larger index partitions mean fewer groups, but take longer to recover and can become busier.
- Shorter retention saves space, but leaves less time to recover deleted data.

### Team boundaries (S3)

| Team | Owns | Interface and responsibility |
| --- | --- | --- |
| API and traffic | front ends, signatures, limits and public API behavior | routes requests, sends data and reports clear retry results |
| Index | rows, Raft groups, partitions and index recovery | commits and reads versions, returns ordered pages, provides change events |
| Storage and placement | extents, storage nodes, cells and the extent map | appends, reads and publishes extent locations with checked epochs |
| Durability | durability targets, repair, scrubbing and audits | finds and repairs unsafe data; can stop risky deployments and cleanup |
| Data management | garbage collection, lifecycle rules and Object Lock | uses conditional index updates and never deletes without required checks |
| Replication | copies in other regions and replication status | verifies copied versions and reports lag and missing data |
| Platform security | identity, policies and key management | checks access and provides encryption keys |

The index, storage and data management teams share the rules for record formats, extent references and the six-hour commit deadline. Changing one on its own could cause data loss, so all three have to agree on changes. The durability team can stop another team's deployment or cleanup job if it puts data at risk.

### Consistency by component

| Component | What's guaranteed | If it's unavailable or out of date |
| --- | --- | --- |
| Object and upload rows | ordered commits and strong reads within one key | Writes stop without a majority. Strong reads need a confirmed leader or another linearizable read. |
| LIST page | all keys committed before that page began are included when they match, though pages aren't one snapshot | A page fails if it can't read every range it needs. Later pages can show newer changes. |
| Bucket and access rules | the documented rules for when changes take effect | Reject a request if the rules needed to make a safe decision can't be checked. |
| Extent map | conditional updates; cached entries can be old but point to unchanged data | Refresh an old entry. If no usable location remains, return an error. |
| Extent bytes | confirmed bytes don't change, and checksums are checked on every read | Use other copies or fragments. Return an error if the data can't be rebuilt. |
| Data cache | blocks are tied to one version; access and the current row are checked first | Read the data from its extent. |
| Change events | one event for each committed change; delivery can repeat | Replay events from the saved position and ignore duplicates. |
| Another region | follows committed changes later, unless writes wait for both regions | Returned objects can be out of date or missing. Follow the failover and recovery rules. |
| Reports and usage | calculated later from index snapshots and logs | Show when the data was updated, then check any missing records. |

HEAD and LIST read only the index, so they can succeed even when an object's bytes are missing. Use the audits in section 11 to find that.

### Comparing real systems

| System | What it does | Useful comparison |
| --- | --- | --- |
| [Amazon S3](https://docs.aws.amazon.com/AmazonS3/latest/userguide/Welcome.html#ConsistencyModel) | gives strong reads and lists; Standard is designed for at least three zones | The public docs describe its behavior, but not its full index design or encoding. |
| [Azure Storage in 2011](https://sigops.org/s/conferences/sosp/2011/current/2011-Cascais/printable/11-calder.pdf) | uses partitioned metadata and three-way replicated, append-only 1 GB extents | Its stream layer sealed extents, and [later encoded them](https://www.usenix.org/system/files/conference/atc12/atc12-final181_0.pdf). |
| [Facebook f4](https://www.usenix.org/system/files/conference/osdi14/osdi14-paper-muralidhar.pdf) | encodes large blocks with Reed-Solomon 10+4 and protects against a data center failure with XOR | It rebuilds just the needed part of a block, and deletes objects by removing their keys. |
| [Haystack](https://www.usenix.org/legacy/event/osdi10/tech/full_papers/Beaver.pdf) | packs photos into large files and keeps small location records in memory | Most photos need one disk read instead of several. Compaction removes deleted or duplicate data. |
| [Google Cloud Storage](https://cloud.google.com/storage/docs/consistency) | strongly consistent object reads and lists, with an ordered key index | Sequential names can make part of the index busy while it adjusts to traffic. |

Azure, f4 and Haystack are described as they were when their papers came out, and may work differently now. The cloud providers have similar features under different names, but their limits and rules vary:

| S3 | OCI | Google Cloud | Azure |
| --- | --- | --- | --- |
| Bucket and object | Bucket and object in a namespace | Bucket and object | Container and blob |
| Multipart upload | Multipart upload | XML API multipart or resumable upload | Upload blocks, then commit a block list |
| Presigned URL | Pre-authenticated request | Signed URL | Shared access signature |

---

## 20. Canonical prompts

| Prompt | What changes |
| --- | --- |
| Design S3 or a blob store | Use this full design. Decide whether lists need to be ordered, and whether data must survive losing a zone or region. |
| Store an app's photos | Pack small objects together, size for reads per second, use a CDN, and keep access checks separate from image storage. |
| Store videos | Use multipart uploads, range reads and large continuous writes. [Video streaming](05-video-streaming.md) covers transcoding and playback. |
| Design a backup store | Focus on recovery, versions, locks and separate accounts or regions. Cold storage can increase how long a restore takes. |
| Store files for data analysis | Support range reads and publish a completed manifest with one conditional PUT. Combining many small files can reduce list and read costs. |
| Design Dropbox | Keep file versions and sync history in separate metadata, and store blocks in object storage. Sync across devices and conflicts need their own design. |
| Design HDFS or GFS | Directories, atomic renames and appends need different metadata rules. They also need a clear definition of when a file is complete. |
| Compare object storage with a database | Use a database for small records and field queries. Use object storage for large files accessed by key, but remember that updating both isn't one transaction. |

Azure's **block blobs** build an object from saved blocks, while its **append blobs** add data to the end. Their rules differ from a PUT that replaces the whole object, so check which operation a prompt needs.

---

## 21. Drill questions

1. Trace the 2 MB PUT. When are the bytes durable, when is the photo visible, and what can happen if there's no response?
<details><summary>Answer</summary>The bytes are durable after all three append replicas save them, but clients can't see them until the index commits. After that commit, the PUT may have worked even if the client didn't get a response. An internal commit retry uses the same version ID to get its original result. A client's new PUT can overwrite another change or create a new version, so it needs a condition and an operation ID when that matters.</details>

2. Why can 6+3 survive a zone outage but still miss the durability requirement here?
<details><summary>Answer</summary>Losing a zone removes three of its nine fragments. The other six can still rebuild the data, but losing one more leaves too few. This design must survive a zone and one more failure, so 5+4 works: six remain and only five are needed. With 10+4, one zone may hold five fragments, leaving nine when ten are needed.</details>

3. A drive fails. Why don't its objects need new index rows?
<details><summary>Answer</summary>Each index row stores an extent ID, offset and length, not a drive address. Repair reads five other fragments, rebuilds the missing one, then updates the extent map if its epoch hasn't changed. The objects keep the same location inside the extent.</details>

4. Estimate the 5+4 loss rate with a 2% annual drive failure rate and a 24-hour repair window. What does the result leave out?
<details><summary>Answer</summary>The estimate is 9 × 0.02 × C(8, 4) × (0.02 × 24 / 8,760)⁴, or about 1.1 × 10⁻¹⁶ per extent per year. It assumes failures are independent and each repair takes the full window. It doesn't include rack or zone failures, hidden damage, software bugs, index loss or unwanted deletes, so it doesn't prove the full system has that durability.</details>

5. One zone is permanently destroyed. Can a 5+4 store become fully protected using the other two?
<details><summary>Answer</summary>No. They can restore missing fragments if there's enough space, but one of the two zones must then hold at least five of the nine. Losing it would leave at most four, when five are needed. The store needs another zone or a separate copy to survive a second zone failure. At this size, the other zones also don't have enough free space to rebuild all 0.6 EB right away.</details>

6. D3 is slow. How can you read the photo without waiting for it, and why limit this?
<details><summary>Answer</summary>Read bytes 12 to 14 MB from any five other fragments, rebuild that range of D3 and verify its checksums. Return whichever valid result finishes first. This adds 10 MB and five reads for a 2 MB photo. If used for too many requests, hedged reads can overload drives, so limit them and reduce them when drives are busy.</details>

7. How does multipart completion avoid needing a transaction across index partitions?
<details><summary>Answer</summary>The object, upload and part tables all use bucket_id and key for their ranges. Their rows are always in the same partition. The complete transaction checks the upload and its parts, moves their references to the object row, adds the object and saves its result. A large location list can be in a manifest record that's written before the commit.</details>

8. LIST uses `prefix=u42/` and `delimiter=/`. What happens at `u42/trips/2025/beach.jpg`?
<details><summary>Answer</summary>It adds u42/trips/ to CommonPrefixes, then seeks to u42/trips0. This skips the other keys in that group. If the group spans partitions, it may need more seeks. The token stores the last result, whether it's a key or a common prefix. Each page is strongly consistent, but the complete list isn't a snapshot.</details>

9. Keys that start with a timestamp overload the last index partition. Why doesn't splitting it solve the problem?
<details><summary>Answer</summary>All new timestamps still sort after the split point, so they go to the later half. Add a hash prefix based on a value that differs between objects, then make enough splits before traffic increases. Reading a time range now needs one LIST for each prefix, and those lists have to be merged. If lists don't need time order, use random keys instead.</details>

10. A Bloom filter in front of the index updates every few seconds. What can go wrong?
<details><summary>Answer</summary>A new object's PUT can succeed before its key reaches the filter. A later GET would be told the key is absent and return 404. Keep the filters inside the LSM tree for files that never change, and check the memtable too. Even a correctly updated filter can't decide whether a deleted object or its current version exists, so the index must still make that decision.</details>

11. Two GETs could share an index lookup. The first starts before a PUT succeeds, and the second arrives after. Can they use the same result?
<details><summary>Answer</summary>No. The first lookup may have read the old version, but the second GET has to see the PUT. It must use a lookup that starts after it arrives. Other GETs that arrive before this lookup starts can share its result. Data blocks can still be cached by version ID, after checking the current row and access.</details>

12. Garbage collection finds bytes without an index row. When is it safe to delete them?
<details><summary>Answer</summary>The index rejects commits more than six hours after the bytes are written. Garbage collection waits at least 24 hours, so clock differences can't let a commit add a reference after its check. A record without a reference at that point can't get one. Copies need new bytes, and completing a multipart upload moves existing references in one transaction. Rows for older versions count as references too. Keep the old extent for seven days, then check references and backups again before deleting it.</details>

13. A compaction worker finds v1, but a DELETE removes it before the worker changes its location. What prevents v1 from coming back?
<details><summary>Answer</summary>The index leader changes the location only if v1 still exists and points to the old location. The DELETE has removed its row, so this check fails in the same transaction. The new copy is unused and can be removed later. A check made before the transaction wouldn't prevent this.</details>

14. A lifecycle rule deletes the wrong versions. Why might an index backup not be enough to recover them?
<details><summary>Answer</summary>The backup can restore their rows, but garbage collection may have deleted their bytes. Keep those bytes until all usable backups no longer need them, including any records referenced through old manifests. After restoring the index, replay later changes and required legal deletions before serving requests. If the rule only added delete markers, removing the markers can restore the older versions without a backup.</details>

15. Region A fails before it copies its newest objects. What does failing over to region B mean?
<details><summary>Answer</summary>Region B can only serve what it already received. The unreplicated objects are unavailable, or lost if region A can't be recovered. Before B accepts writes, A's write lease must have expired. When A returns, compare its objects and deletes before letting it accept writes. For no recent data loss, writes have to wait for both regions, which makes them slower and may stop them if either region is down.</details>

16. You have the same traffic but objects average 64 KB. What changes?
<details><summary>Answer</summary>The 64 PB fits on about 7,200 drives with 5+4. Assume requests are spread evenly across zones. With a zone down, 400K GETs/s take one drive read each and 200K take five each, for 1.4M drive reads/s. At 70 reads/s per drive, you need 20,000 drives in the two surviving zones, or 30,000 installed across three. Reads therefore set the fleet size. In this model, both limits require the same number of drives at about 270 KB per object.</details>

### Mistakes that cost points

- Putting drive addresses in every object's index row.
- Saying 10+4 survives a zone failure without counting the fragments in each zone.
- Calling a drive-failure estimate proof of eleven nines.
- Adding an index row before its bytes are durable.
- Using an out-of-date filter or cache to decide that an object doesn't exist.
- Saying a presigned URL sends bytes directly to a storage node.
- Expecting a partition split to spread keys that always increase.
- Deleting unused bytes while a PUT can still commit a reference to them, or while a backup may need them.
- Starting full repairs immediately during a zone outage.
- Treating asynchronous replication as no data loss, or letting both regions write without rules for conflicts.

---

## 22. Quick reference

The 90-second answer: the index maps each object version to an extent, offset and length, and the extent map lists the drives for that extent. A PUT saves the bytes on three replicas in three zones, then commits one index row in a Raft transaction. Only then does the object become visible and the PUT return. Full 1 GB extents are encoded with 5+4, with three fragments in each zone. If a zone and one more fragment are lost, the other five can still rebuild the data. A normal read takes one data fragment, while a degraded read takes the same range from five others. Repair updates the extent map, so object rows don't change. LIST reads keys in order from range partitions. To keep garbage collection from deleting live data, the index rejects new references after six hours, and cleanup waits at least 24 hours. Old extents are kept for at least seven days so backups can still use their data.

| Item | Value in this design |
| --- | --- |
| Customer data | 1 trillion objects averaging 1 MB, or 1 EB |
| Peak traffic | 60K PUT/s and 600K GET/s |
| Raw data | 1.8 EB with 5+4, or 3 EB with three copies |
| Drives for capacity | 112,500 with 5+4, or 187,500 with three copies |
| Reads per drive | 5.3/s normally, or 18.7/s with a zone down |
| Drives needed for reads | about 30,000 at 70% use with a zone down |
| Index | 500 TB per copy, 1.5 PB with three replicas and 50,000 partitions |
| Extents | 1 billion at 1 GB each; nine 200 MB fragments after encoding |
| 5+4 after losing a zone | six fragments remain and five are needed |
| Drive repair | Rebuild fragments in parallel across many drives |
| Scrubbing | Check blocks in the background and rebuild damaged bytes |
| Data loss | Estimate overlapping failures during repair and assess shared failures separately |
| Garbage collection | no new references after six hours; check after 24 hours; keep for at least seven days and while backups need it |
| S3 scale limit | at least 3,500 writes or 11,000 reads a second for each partitioned prefix |
| S3 multipart limits | 10,000 parts, 5 MiB to 5 GiB each; last part can be smaller; objects up to 50 TB |

The order to present in 45 minutes:

1. Spend about 5 minutes on the object sizes, request rates, zone requirements and whether lists need to be ordered.
2. Trace `u42/sunset.jpg` through a PUT and GET. Show where the replicas go and when the key becomes visible.
3. Estimate capacity and reads from the workload. Show why the design packs small objects into extents and how the extent map lets them move.
4. Compare three copies, 6+3, 10+4 and 5+4 across three zones. Recheck drive count when a zone goes down, then use one repair example to explain durability.
5. Explain how multipart completion and garbage collection keep references to bytes safe. If asked about scaling, cover LIST and keys that always increase.
6. Use the remaining time for a zone failure, a wrong delete or a region failure, then explain costs, team ownership and how you'd migrate safely.

---

## 23. Related notes and references

- [Storage Families](../04-storage/01-storage-families.md#object-storage) explains when an application should use object storage and how to publish an object and its database row safely.
- [LSM Trees](../04-storage/04-lsm-trees.md) and [Bloom Filters](../09-specialized-structures/01-bloom-filters.md) explain how the index finds rows and skips files.
- [Consensus, Leases and Fencing](../06-consistency/05-consensus-leases-and-fencing.md) explains Raft commits, strong reads and how old owners are stopped.
- [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md) explains range splits, busy shards and moving data without downtime.
- [Pre-Signed URLs](../02-identity-and-access/08-presigned-urls.md) explains uploads that don't use an application server.
- [Video Streaming](05-video-streaming.md) uses object storage for videos and their segments. [Distributed Rate Limiter](01-distributed-rate-limiter.md) explains how to limit requests.
- [Multi-Region and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md) covers data loss, recovery and moving writes to another region.
- For the curriculum, see section 7.1 in [Design Problem Patterns](../12-curriculum/04-problem-patterns.md) and the [prompt index](../12-curriculum/03-prompt-index.md).
- Andy Warfield, [Building and Operating a Pretty Big Storage System Called S3](https://www.allthingsdistributed.com/2023/07/building-and-operating-a-pretty-big-storage-system.html) (2023), covers drive limits, spreading busy data and durability reviews. Werner Vogels, [Diving Deep on S3 Consistency](https://www.allthingsdistributed.com/2021/04/s3-strong-consistency.html) (2021), explains S3's metadata changes.
- Calder et al., [Windows Azure Storage](https://sigops.org/s/conferences/sosp/2011/current/2011-Cascais/printable/11-calder.pdf) (SOSP 2011), and Huang et al., [Erasure Coding in Windows Azure Storage](https://www.usenix.org/system/files/conference/atc12/atc12-final181_0.pdf) (USENIX ATC 2012), cover append-only extents and Azure's LRC.
- Beaver et al., [Finding a Needle in Haystack](https://www.usenix.org/legacy/event/osdi10/tech/full_papers/Beaver.pdf) (OSDI 2010), and Muralidhar et al., [f4: Facebook's Warm BLOB Storage System](https://www.usenix.org/system/files/conference/osdi14/osdi14-paper-muralidhar.pdf) (OSDI 2014), cover packed photos and erasure-coded blocks.
- Ford et al., [Availability in Globally Distributed Storage Systems](https://research.google/pubs/availability-in-globally-distributed-storage-systems/) (OSDI 2010), and Cidon et al., [Copysets](https://www.usenix.org/conference/atc13/technical-sessions/presentation/cidon) (USENIX ATC 2013), study failures that happen together and how data placement affects losses.
- Backblaze, [Cloud Storage Durability](https://www.backblaze.com/blog/cloud-storage-durability/) and [Drive Stats](https://www.backblaze.com/cloud-storage/resources/hard-drive-test-data), provide a durability calculation and drive failure data.
