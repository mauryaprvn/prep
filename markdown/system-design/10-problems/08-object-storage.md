# Object Storage (S3)

## Understanding the problem

An object store saves arbitrary files under flat string keys inside named buckets, keeps those bytes durable across hardware and data-center failures, and serves them back at high throughput for a low cost per gigabyte. Clients replace whole objects rather than editing bytes inside a file. Here, Pixie, a photo-sharing app, uploads a 2 MB photo with `PUT /pixie-photos/u42/sunset.jpg` (bucket `pixie-photos`, key `u42/sunset.jpg`) to a store running across three availability zones in one region, each with its own buildings, power, and network.

![Storing and reading u42/sunset.jpg across three availability zones. PUT saves immutable copies in three zones, records the photo's location so the key becomes visible, and returns 200 OK. GET looks up the recorded location and reads from an available zone copy.](assets/object-storage/00-overview.svg)

On `PUT`, the store writes immutable copies of `u42/sunset.jpg` in all three zones before recording where those bytes live. Recording that location makes the photo visible under its key, and only then does the store return `200 OK`. If a failure strikes after saving the bytes but before recording the location, the photo stays invisible and unused space is cleaned up later; once the location is recorded, every later `GET` finds the photo even if Pixie never receives the `200 OK` response.

> [!NOTE]
> The core invariant of object storage is durability before visibility: every visible object version must point to complete, durable bytes, and space reclamation must never remove bytes that a live version or restorable backup still references.

---

## 1. Requirements and scope

### Functional requirements

- Store, read, inspect metadata for, and delete objects by `(bucket, key)`. Reads must support partial byte ranges.
- Upload large objects in independent parts in parallel, retrying only failed parts, and assemble them atomically on completion.
- List a bucket's keys in lexicographical order by prefix, in paginated responses, with an optional delimiter that groups nested keys like folders.
- Support optional bucket versioning so overwrites keep older versions, deletes hide the object without destroying prior versions, specific versions can be permanently deleted, and versions can be locked against deletion until a retention date or legal hold clears.
- Support conditional writes that succeed only when a key does not yet exist or still matches a caller-supplied version tag (`ETag`).
- Issue time-limited access to a single object through a [presigned URL](../02-identity-and-access/08-presigned-urls.md) so client apps can upload or download without routing payloads through application servers.
- Transition or expire objects automatically by age, emit change notifications on object mutations, and copy objects asynchronously to a second region for disaster recovery.

### Non-functional requirements

| Requirement | Target or guarantee |
| --- | --- |
| Durability | Eleven nines per year (`99.999999999%`), averaging at most 10 lost objects per year out of 1 trillion. An object must survive the simultaneous loss of one entire availability zone plus one additional drive failure. |
| Availability | `99.99%` measured at the regional service endpoint. Reads and writes continue serving when one availability zone is unavailable. |
| Consistency | Strong read-after-write and list consistency within a region: once a `PUT` or `DELETE` succeeds, every subsequent `GET`, `HEAD`, and `LIST` reflects it. |
| Latency (assumed) | For small objects measured at the regional service boundary (excluding client upload time): `GET` first byte under 50 ms at p50 and 200 ms at p99; a 2 MB `PUT` adds under 50 ms of server processing at p50. |
| Scale | Up to 1 trillion live objects and up to 50 TB per individual object. |
| Tenant isolation | One customer's traffic spike, hot key, or invalid requests must not degrade latency or consume quota for other customers. |

Durability is the probability that stored bytes still exist over a year; availability is the probability that a request succeeds right now. During a temporary zone outage, copies inside that zone are unavailable, yet they are not lost.

### Out of scope

| Responsibility | Why it belongs elsewhere |
| --- | --- |
| POSIX file system operations (atomic directory rename, in-place append, partial overwrites) | Keys are flat strings with no real directory tree; renaming a prefix would rewrite every matching key. Use a distributed file system (such as GFS or HDFS) when directory semantics are required. |
| Edge content delivery (CDN) | Object storage acts as the durable origin. Edge caching, TLS termination close to end users, and global PoP routing belong in a CDN layer in front of the store. |
| Block storage (random small writes to a mounted volume) | Low-latency 4 KB random overwrites require a mounted block store (such as EBS), not immutable whole-object replacement. |
| Multi-key transactions | Each mutation commits on one key to stay within a single metadata owner. Callers publishing several objects atomically write the data objects first, then publish one manifest object with a conditional `PUT`. |
| Synchronous cross-region writes | Waiting for a second region on every `PUT` adds inter-region round-trip latency and blocks writes whenever the cross-region link degrades. Cross-region copies run asynchronously. |
| Identity, key management (KMS), and billing platforms | Object storage calls those external services for authentication, encryption keys, and usage metering rather than re-implementing them. |
| Search inside object contents | Full-text or structured querying belongs in a downstream indexing pipeline fed by object change notifications. |

### Clarifying questions

Ask three or four product questions that change capacity or correctness, then commit to a target workload.

| Question | Why the answer changes the design |
| --- | --- |
| What is the mean object size, and how wide is the size spread? | Large objects exhaust disk capacity first. Small objects at the same request rate exhaust random disk reads before drives fill up. |
| Must data survive losing a zone, or also an entire region? | Determines how many copies can disappear in one correlated outage and whether an asynchronous second-region replica is needed. |
| Must reads and lists be strongly consistent immediately after writes? | Strong consistency forbids serving existence checks or `LIST` results from lagging caches or asynchronously updated copies. |
| Do clients require lexicographically ordered `LIST`, and how do they name keys? | Ordered listing requires range-ordered storage. Keys starting with increasing timestamps concentrate all new writes on the newest range. |
| How often are objects read after their first month? | Decides whether colder storage tiers save money or whether retrieval delays and access fees cancel the savings. |
| Do regulatory rules forbid even administrators from deleting certain objects? | Compliance locks must be enforced inside every delete path, including automated expiry jobs, and cannot be bypassed. |
| How much recent data can be lost if a whole region is destroyed? | Asynchronous replication can lose whatever has not copied yet. Zero recent loss forces synchronous multi-region writes and availability trade-offs. |

This design targets 1 trillion live objects in a three-zone region, strong consistency, optional versioning and locks, and asynchronous replication to a second region.

---

## 2. Back-of-the-envelope sizing

Derive the physical capacity, request rates, and network bandwidth directly from the problem targets before picking any internal storage layout or technology.

Start from 1 trillion live objects (`10¹²`) with an assumed mean object size of 1 MB (using decimal units) and an assumed average lifetime of 500 days. At steady state, newly written objects replace expired or deleted ones. Use `100,000 seconds/day` for the mental first pass, assume one `PUT` per new object, a 10:1 read-to-write ratio (10 full-object `GET`s per `PUT`), and a 3× peak-to-average factor.

![Problem-level sizing pipelines: 1 trillion live objects times 1 MB gives 1 EB of logical data and 2 PB/day ingest at a 500-day lifetime; dividing 2 billion daily objects by 100,000 seconds yields 20K average and 60K peak PUT/s (60 GB/s) plus 200K average and 600K peak GET/s (600 GB/s), for 660 GB/s total peak customer bandwidth.](assets/object-storage/01-problem-sizing.svg)

```text
Live inventory     1 trillion objects (10¹²)
Logical capacity   1 trillion × 1 MB              = 1 EB (10¹⁸ bytes)
Daily new objects  1 trillion / 500 days          = 2 billion objects/day
Daily ingest       2 billion × 1 MB               = 2 PB/day (before deletes)

Average PUTs       2 billion / 100,000 s          = 20K PUT/s  (20 GB/s ingress)
Average GETs       20K PUT/s × 10                 = 200K GET/s (200 GB/s egress)
Peak PUTs (3×)     20K × 3                        = 60K PUT/s  (60 GB/s ingress)
Peak GETs (3×)     200K × 3                       = 600K GET/s (600 GB/s egress)
Peak customer I/O  60 GB/s + 600 GB/s             = 660 GB/s
```

Using exact `86,400 seconds/day` raises every per-second rate by about 16% (`~23K PUT/s` average, `~70K PUT/s` peak, and `~700K GET/s` peak); keep that margin in mind when provisioning real clusters, and size overwrites, retries, multipart parts, and range reads separately when a workload depends on them. [Back-of-the-Envelope Estimation](../00-estimation/01-back-of-the-envelope-estimation.md) · [Number Sense for Scale](../00-estimation/02-number-sense-for-scale.md)

Notice how two independent inputs drive two separate ceilings:

**(1) Capacity ceiling (`1 EB`):** Inventory times mean size sets raw disk space. Halving the average object lifetime from 500 days to 250 days doubles daily ingest and `PUT` rate while leaving total stored bytes unchanged.

**(2) Throughput and bandwidth ceiling (`600K GET/s`, `660 GB/s`):** Reads dominate network bandwidth and request latency. If mean object size shrinks well below 1 MB at the same request rate, random disk reads overtake disk capacity as the fleet limiter (recalculated in Section 5 once the storage layout is fixed).

---

## 3. Minimal baseline and core request flow

Start with the smallest working design for one region spanning three availability zones: stateless front ends authenticate requests, stream bytes to three zone-separated storage nodes, and record object metadata in a strongly consistent metadata store.

![Minimal five-component baseline architecture: Client sends HTTPS requests to stateless Front Ends, which write three object copies across Zone a, Zone b, and Zone c storage nodes (step 1), commit or look up object rows in the Metadata Store (step 2), and return 200 OK or photo bytes (step 3).](assets/object-storage/02-baseline-architecture.svg)

**(1) Data path:** Front ends stream encrypted object bytes to three storage nodes (one in Zone a, one in Zone b, one in Zone c) on `PUT`, and read from any healthy copy on `GET`.

**(2) Metadata path:** Front ends record the bucket settings and each object's location in a strongly consistent Metadata Store. Only committing the metadata row makes a written key visible.

**(3) Client response:** Front ends return `200 OK` with an `ETag` (and `versionId` when versioning is enabled) only after both the three durable copies and the metadata commit succeed.

### Public API

```http
PUT    /{bucket}/{key}                                 store an object
GET    /{bucket}/{key}                                 read an object (Range: bytes=0-1048575 for a slice)
HEAD   /{bucket}/{key}                                 read object metadata only
DELETE /{bucket}/{key}                                 delete an object (or add a delete marker)
DELETE /{bucket}/{key}?versionId=v2                    permanently delete one version
GET    /{bucket}?list-type=2&prefix=u42/&delimiter=/   list keys in order by prefix
```

A `PUT` returns an `ETag` (an opaque version tag used in conditional headers) and, in a versioned bucket, a `versionId`. Clients also send a checksum header (such as SHA-256 or CRC32C) with the bytes; never treat an `ETag` as a whole-object MD5 checksum, because multipart and encrypted objects compute `ETag` differently.

### Following a PUT

Trace `PUT /pixie-photos/u42/sunset.jpg` (2 MB) end to end through the baseline:

![Six-step PUT trace for u42/sunset.jpg. Step 1 sends the photo and checksum to the front end. Steps 2 and 3 persist encrypted blocks across Zone a, Zone b, and Zone c. Step 4 verifies the client checksum. Step 5 commits the metadata row, switching the photo from durable-but-invisible to durable-and-visible before step 6 returns 200 OK.](assets/object-storage/03-put-flow.svg)

**(1) Validate and prepare:** Pixie sends the 2 MB photo and its checksum over HTTPS. The front end verifies the request signature, checks access rules and quotas, picks a random `version_id` (`v1`), and generates a fresh data encryption key for this object.

**(2) Stream encrypted blocks:** As bytes arrive, the front end calculates a running checksum, encrypts the payload in independent blocks (for example, 64 KB AES-GCM blocks), and streams the blocks to the primary storage node in Zone a, which forwards copies to storage nodes in Zone b and Zone c.

**(3) Persist in all three zones:** Each of the three storage nodes appends the record to a fast NVMe write-ahead journal (a [write-ahead log](../04-storage/02-write-ahead-logging.md)) and acknowledges only once the write is durable, flushing to slower bulk disk later and replaying the journal on restart.

**(4) Verify client checksum:** The front end compares its computed checksum against the client's header. On a mismatch, it immediately returns `400 BadDigest` without touching metadata.

**(5) Commit metadata row:** The front end sends the object metadata and storage location to the Metadata Store, which atomically checks any write conditions and commits the row for `(pixie-photos, u42/sunset.jpg, v1)`.

**(6) Return `200 OK`:** The front end returns `200 OK` with `ETag` and `versionId`.

Saving all three copies before step 5 enforces durability before visibility: if the metadata row were inserted before step 3, a crash mid-upload would leave a visible key pointing to missing bytes.

| Crash point during PUT | State left behind | Recovery behavior |
| --- | --- | --- |
| Client disconnects before step 5 | Partial or full bytes with no metadata row | Key stays invisible; background cleanup reclaims unused bytes later. |
| One storage node fails before confirming | Partial bytes on surviving nodes | Front end retries the data write to three healthy nodes, then commits the new location. |
| Client checksum mismatch at step 4 | Complete bytes with no metadata row | Request returns `400 BadDigest`; cleanup reclaims the bytes later. |
| Front end crashes before step 5 | Complete bytes with no metadata row | Client times out and may retry; cleanup reclaims the orphaned bytes. |
| Front end crashes after step 5 | Durable bytes and committed row | Object is already visible to any `GET` even though the client timed out. |
| Metadata store leader fails during step 5 | Commit outcome ambiguous to front end | Front end retries the commit with the same `version_id` and receives the original result if it succeeded. |

To make internal commit retries safe in that last case, the Metadata Store records each commit result under its `version_id` inside the same commit transaction and retains it for at least 24 hours. If a newer `PUT` has already overwritten the key before the retry arrives, the retried commit sees its stored result and returns success without re-inserting the older version.

#### Concurrent writes, conditional headers, and client retries

When two clients issue unconditional `PUT`s to `u42/sunset.jpg` concurrently, the Metadata Store serializes their commits one at a time. In this design, the second commit becomes current (S3 uses [whichever request carries the latest timestamp](https://docs.aws.amazon.com/AmazonS3/latest/userguide/Welcome.html#ConsistencyModel)). Because each version's bytes are immutable and published in one atomic row commit, readers always see one complete version and never a torn mix of two writes.

To stop one writer from silently clobbering another, clients pass conditional headers checked atomically during step 5:

- `If-None-Match: *` creates the object only if no current version exists.
- `If-Match: <old ETag>` replaces the object only if the current `ETag` still matches (compare-and-swap). If two clients both read `e1` and send `If-Match: e1`, the first commits `e2` and the second gets `412 Precondition Failed`.

S3 supports [both conditional headers](https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes.html) and can also return `409 Conflict` when two conflicting writes race simultaneously.

A client retry after a network timeout opens a brand-new HTTP request with a new `version_id`, so it cannot hit the front end's internal 24-hour commit cache:

| PUT mode | What a client retry after a timeout can do |
| --- | --- |
| Unversioned bucket | Overwrites the key again; if another client wrote in between, the retry silently erases that write. |
| Versioned bucket | Creates a second identical version with a new `version_id`. |
| `If-None-Match: *` | Returns `412` if the timed-out attempt actually committed. |
| `If-Match: <old ETag>` | Returns `412` if either the timed-out attempt or another client modified the object. |

To distinguish your own committed write from another client's on a `412`, attach a random client operation ID in custom object metadata on the conditional `PUT`, then inspect it with `HEAD`. If your operation ID is present, your first attempt succeeded; for strict multi-step deduplication, track an external operation record ([Idempotency Tokens](../06-consistency/04-idempotency-tokens.md)).

### Following a GET

1. The front end verifies the request signature, checks bucket-level access, and performs a strongly consistent read of the newest metadata row for `(pixie-photos, u42/sunset.jpg)`. If no row exists (or the newest row marks a deletion), it returns `404` (S3 returns `403` when the caller lacks list permission so callers cannot probe key existence).
2. The front end checks object-level access rules (such as tags), unwraps the object's data encryption key, and selects a healthy storage copy.
3. The storage node reads the 2 MB payload, verifies its on-disk block checksums, and returns the ciphertext.
4. The front end verifies each block's authentication tag, decrypts it, and streams plaintext immediately to the client.

Verification runs twice and encryption splits objects into independent blocks because each layer protects against a distinct fault:

| Layer | Work performed on GET | Fault caught or capability enabled |
| --- | --- | --- |
| Storage node | Verifies on-disk block checksums covering ciphertext and record identity | Catches silent drive bit rot or misdirected reads on disk; front end transparently retries another healthy copy. |
| Front end (encryption at rest) | Decrypts blocks with the per-object data key stored in metadata | Storage nodes hold only ciphertext and never see keys, so stolen or retired drives expose zero plaintext. |
| Front end (authenticated blocks) | Verifies per-block AES-GCM auth tags before streaming | Catches network/memory corruption or tampering; independent blocks allow byte-range `GET`s to start decrypting directly at the requested block instead of byte 0, and allow large `GET`s to stream the first byte immediately without buffering the whole object. |

A byte-range `GET` verifies only the blocks it reads rather than the whole-object checksum. Planning targets for server-side p50 latency (excluding client upload time and drive queueing):

| Step | GET first byte (p50) | 2 MB PUT after upload (p50) |
| --- | ---: | ---: |
| Signature, access, and quota checks | 2 ms | 2 ms |
| Persist across three zones (NVMe journal) | none | 8 ms |
| Metadata read or commit | 4 ms | 8 ms |
| Storage disk read and internal network | 15 ms | included in persist |
| Checksums, encryption, and streaming overhead | 4 ms | 4 ms |
| **Total server work** | **~25 ms** | **~22 ms** |

Drive queues dominate tail latency; always measure end-to-end p99 directly rather than summing individual stage p99s.

### Front-end bandwidth sizing

Front ends are stateless servers handling TLS termination, request signing, encryption, checksums, and streaming. From Section 2, peak customer traffic is `600 GB/s` egress plus `60 GB/s` ingress (`660 GB/s` combined). Budget `6 GB/s` of customer-facing traffic per front end (leaving the rest of a 100 Gbps NIC and CPU headroom for backend storage traffic, TLS, and AES-GCM):

```text
Surviving front ends needed   660 GB/s / 6 GB/s per server   = 110 front ends
With 1 of 3 zones offline     110 / 2 surviving zones        = 55 per zone
Installed across 3 zones      55 × 3                         = 165 front ends
```

Verify the `6 GB/s` budget under bidirectional load with real TLS, checksum, and encryption profiles.

This five-component baseline works cleanly at modest scale. At 1 trillion objects and 1 EB, six concrete physical limits break it: per-file disk seeks and drive-repair storms, 3× raw disk cost (`3 EB`), multi-day drive rebuilds, 500 TB of strongly consistent ordered metadata and 50 TB uploads, hot keys and busy spindles, and safe space reclamation plus regional disasters. The next six sections fix each limit one at a time.

---

## 4. Packing objects into extents and cellular storage

### Why one file per object and direct drive addresses fail

Two failures hit the baseline storage layer as object count climbs into the billions:

1. **Extra disk seeks per small object:** Saving each 1 MB photo as its own operating-system file requires reading file-system directory and inode metadata from disk before reading the payload. Facebook's original photo store typically required three disk I/Os per photo; [Haystack](https://www.usenix.org/legacy/event/osdi10/tech/full_papers/Beaver.pdf) cut that down to one by packing many photos into large files and keeping compact location metadata in memory.
2. **Drive-repair metadata storms:** Suppose every object's metadata row stores the three physical drive addresses holding its copies (`u42/sunset.jpg -> Drive A, Drive B, Drive C`). A 16 TB drive holding 1 MB objects contains roughly 16 million objects. When Drive A fails and its data rebuilds onto a replacement drive, the store must rewrite 16 million object rows just to replace one failed disk.

To eliminate both costs, pack objects sequentially into large, append-only 1 GB files called extents, and insert one level of indirection called the extent map.

### Extent map and physical disk layout

Each object row stores an immutable logical pointer `(extent_id, offset, length)` (`x7031, offset 412 MB, length 2 MB`) instead of physical drive addresses. A separate Extent Map, owned by a Placement Service, tracks which physical drives hold each 1 GB extent. Once an extent reaches 1 GB (or ages out, or hits an append error), the Placement Service seals it so no further bytes are ever appended.

![Trap versus extent map indirection paired with physical containment inside Cell 7. Left: direct drive addresses force 16 million row rewrites when a 16 TB drive fails, whereas packing ~1,000 objects into 1 GB extent x7031 reduces drive repair to a single extent map update, with an epoch 4 gate fencing stale primaries. Right: nested containment from Cell 7 to Storage Node-12 (AZ a), 16 TB Drive A, 1 GB Extent x7031, and 2 MB u42/sunset.jpg.](assets/object-storage/04-extent-and-cell-layout.svg)

Look at the two stores and the physical boundaries shown in the figure:

- **Extent map (`KEY: extent_id`):** Owned by the cell's Placement Service and stored in a small strongly consistent replicated database. For open extent `x7031`, the entry stores `state: open`, a monotonically increasing `epoch: 4`, and its three replica locations (`N12/DrvA` in AZ a, `N44/DrvB` in AZ b, `N89/DrvC` in AZ c). When 1,000 photos share `x7031` and Drive A fails, rebuilding `x7031` onto a replacement drive updates one extent-map row once; all 1,000 object rows keep pointing to `x7031` and their original offsets.
- **Extent file on disk:** A 1 GB append-only file inside a 16 TB drive (`~16,000` full extent files per drive, `~36` drives per storage node). Each object record inside the extent begins with an encrypted self-describing header (`bucket`, `key`, `version_id` or part number, length, signed write timestamp, and checksum) so background verification and compaction workers can inspect any byte range without guessing which object owns it.
- **Per-extent replication (never 1-to-1 node mirroring):** Neighboring extent `x7032` on Drive A places its Zone b and Zone c copies on completely different drives than `x7031`. Spreading peers randomly across the cell lets drive repairs read and write across many drives in parallel instead of bottlenecking on one peer.

#### Open-extent leases, fencing, and sealing on append failure

While an extent is open for appends, the Placement Service grants one replica a primary append lease tied to `epoch` (for example, `epoch = 4`). That `epoch` acts as a [fencing token](../06-consistency/05-consensus-leases-and-fencing.md#13-fencing-tokens): every storage replica rejects any append carrying an older `epoch`, blocking a slow or partitioned previous primary from causing split-brain appends.

If an append to an open extent is not confirmed by all three replicas, the Placement Service revokes the primary's lease (bumping `epoch`), queries reachable replicas for their durable lengths, blocks further writes, and seals the extent at the shortest confirmed length. Every previously confirmed `PUT` succeeded on all three replicas, so every committed record lies within that sealed length. Any unconfirmed record within that prefix has no metadata row and is reclaimed later; an unreachable replica must truncate or sync to the sealed length before rejoining. The front end retries its `PUT` into a different open extent. This append-only extent, NVMe journal, and seal-on-failure design follows the stream layer in the [2011 Windows Azure Storage paper](https://sigops.org/s/conferences/sosp/2011/current/2011-Cascais/printable/11-calder.pdf).

> [!TIP]
> Sealed extent bytes never change, so front ends can cache extent-map entries aggressively and read with a stale cached `epoch`. If a cached extent moved, the storage node rejects the request and the front end refreshes its map and retries.

#### Splitting storage into 20 independent cells

Running one global placement service and extent map across hundreds of thousands of drives creates a single blast radius: a placement bug, map corruption, or bad rollout can stall the entire region. Split the storage fleet into 20 independent cells, each spanning all three availability zones with its own Placement Service and Extent Map.

Encode the cell ID directly inside `extent_id` (`x7031 -> Cell 7`). Front ends parse `Cell 7` straight from `x7031` with zero global directory lookups, routing reads directly to Cell 7's Extent Map and spilling new `PUT`s automatically to healthy cells (`Cells 8..20`) if Cell 7 degrades.

### Three-copy fleet and extent map sizing

Size physical drives, random reads, and the extent map for the 1 EB workload under three-way replication:

```text
Physical storage (3 copies)   3 × 1 EB                          = 3 EB raw
Usable space per 20 TB drive  20 TB × 80% (leave 20% headroom)  = 16 TB usable
Drives needed for capacity    3 EB / 16 TB                      = 187,500 drives (~9,375/cell)

Total 1 GB extents            1 EB / 1 GB                       = 1 billion extents
Extent map (1 copy, ~300 B)   1 billion × 300 B                 = 300 GB total
Extent map per cell (÷ 20)    300 GB / 20 cells                 = 15 GB per cell (fits in RAM)
```

Check whether random disk reads constrain the fleet before disk capacity does. A spinning hard drive completing one random seek in ~10 ms sustains roughly 100 random reads/s (an S3 engineer reported [about 120 random operations/s per drive in 2023](https://www.allthingsdistributed.com/2023/07/building-and-operating-a-pretty-big-storage-system.html)). Budgeting 70 customer reads/s per drive to leave headroom for background work:

```text
Surviving drives for 600K peak GET/s   600,000 / 70          ≈ 8,600 drives (2 surviving zones)
Installed across 3 zones               (8,600 / 2) × 3       ≈ 13,000 drives (plan ~15,000)
```

At 1 MB mean object size, disk space (`187,500 drives`) exceeds read demand (`~15,000 drives`) by more than 12×. Capacity dominates the hardware bill, and paying for `3 EB` of raw disk to hold `1 EB` of customer data is the next bottleneck.

---

## 5. Cutting storage cost with erasure coding

### Why three full copies become too expensive

Every new `PUT` writes three full copies across three zones for fast, low-latency appends. Keeping all three copies forever turns 1 EB of customer data into 3 EB of raw disk (`187,500 drives`). Once an extent is sealed and immutable, background workers can replace those three full copies with erasure coding that survives the exact same failures using 40% less disk.

### Reed–Solomon 5+4 across three zones

Take sealed 1 GB extent `x7031`. An encoder splits it into five consecutive 200 MB data fragments (`D1` through `D5`) holding the original bytes, then computes four 200 MB parity fragments (`P1` through `P4`) from those five pieces and places all nine fragments on nine distinct drives across nine racks (three per zone).

To see how parity recovers missing bytes, take two numbers `3` and `5` and store their sum `8` on a third disk. If the disk holding `5` dies, subtracting `3` from `8` recovers `5`. Reed–Solomon generalizes that idea over finite-field byte arithmetic (keeping every parity byte within one byte): with `k` data fragments and `m` parity fragments, storing `k + m` pieces allows any `k` surviving fragments to reconstruct the original data, at a storage multiplier of `(k + m) / k`. [Ceph erasure-coding overhead](https://docs.ceph.com/en/reef/rados/operations/erasure-code/#erasure-coded-pool-overhead)

For `5+4`, five data fragments (1 GB) plus four parity fragments (800 MB) use 1.8 GB on disk instead of 3.0 GB, cutting raw storage by 40%.

![Disk space and failure survival for 5+4 erasure coding. Top: proportional bars show 5+4 taking 1.8 GB (five 200 MB data fragments D1 to D5 and four 200 MB parity fragments P1 to P4), saving 1.2 GB versus three 1 GB copies. Bottom: with three fragments per zone, losing Zone c drops D3, P1, and P4 (6 left), and losing Drive P3 leaves 5 fragments, meeting the 5-fragment threshold.](assets/object-storage/05-encode-and-zone-loss.svg)

Section 1 requires surviving one full availability zone failure plus one additional drive failure simultaneously. Count the worst-case zone first: with nine fragments spread evenly (3, 3, 3), losing Zone c removes three fragments (`D3`, `P1`, `P4`), leaving six; losing one more drive (`P3`) leaves `9 - 3 - 1 = 5`. Any code meeting this requirement must carry enough parity `m` to cover the largest zone's fragment count plus one extra drive.

| Scheme | Raw disk per 1 GB | Fragments per zone | Surviving after worst zone + 1 drive | Needed (`k`) | Meets requirement? |
| --- | ---: | --- | ---: | ---: | --- |
| 3 full copies | 3.00 GB | `1, 1, 1` | 1 | 1 | Yes |
| `10+4` | 1.40 GB | `5, 5, 4` | 8 | 10 | No (fails even on 1 zone loss: 9 < 10) |
| `6+3` | 1.50 GB | `3, 3, 3` | 5 | 6 | No (zero margin after 1 zone loss) |
| `3+3` | 2.00 GB | `2, 2, 2` | 3 | 3 | Yes (fewer racks, 200 MB/GB costlier) |
| **`5+4`** | **1.80 GB** | **`3, 3, 3`** | **5** | **5** | **Yes (chosen)** |
| `7+5` | 1.71 GB | `4, 4, 4` | 7 | 7 | Yes (higher rack count & repair reads) |
| `11+7` | 1.64 GB | `6, 6, 6` | 11 | 11 | Yes (18 racks, 11-way degraded reads) |

`10+4` is a frequent interview mistake for three-zone storage: because `14 / 3` forces at least one zone to hold five fragments, losing that zone leaves only nine fragments when ten are needed. `6+3` survives a zone outage with zero safety margin for a concurrent drive failure. `5+4` is the lowest-overhead nine-fragment code that meets the zone-plus-drive target while keeping degraded reads to five drives.

> [!NOTE]
> Amazon S3 Standard documents survival of an entire Availability Zone failure ([S3 durability documentation](https://docs.aws.amazon.com/AmazonS3/latest/userguide/DataDurability.html)). Choosing `5+4` here follows directly from our stronger zone-plus-one-drive requirement.

### Switching a sealed extent from replicas to fragments

Background encoder workers convert sealed extents from three replicas to `5+4` without interrupting reads or touching a single object row:

1. Read and checksum-verify one sealed replica of `x7031`, then compute the nine 200 MB fragments (`D1–D5`, `P1–P4`).
2. Write all nine fragments to nine drives across nine racks (three per zone), then read them back to verify checksums and confirm they reconstruct `x7031`. If the worker crashes here, the three replicas keep serving reads untouched.
3. Update `x7031` in Cell 7's Extent Map from `epoch 4` (three replica drives) to `epoch 5` (nine fragment locations) with a compare-and-swap (`only if epoch == 4`). If another worker won the race, discard the duplicate fragments.
4. Retain the three old replicas for an hour so front ends with cached `epoch 4` maps finish in-flight reads, then delete the replicas. Late readers with stale maps get rejected by the storage node, refresh `x7031` at `epoch 5`, and retry.

The object row for `u42/sunset.jpg` stays untouched (`x7031, offset 412 MB, 2 MB`).

### Reading an object with and without its drive

Because `x7031` is split into five consecutive 200 MB data fragments, `D3` holds bytes `400–600 MB`, so `u42/sunset.jpg` at offset `412 MB` sits at bytes `12–14 MB` inside `D3`.

![Normal read versus degraded read for u42/sunset.jpg. Top byte strip shows x7031 split into D1 through D5 with sunset.jpg at 412 MB (12 MB into D3). Normal read fetches 2 MB from D3 in one drive read. Degraded read with Zone c down fetches bytes 12 to 14 MB from D1, D2, D4, D5, and P2 (5 reads, 10 MB total) and reconstructs the 2 MB photo.](assets/object-storage/06-degraded-read.svg)

- **Normal read (D3 healthy):** The front end issues one 2 MB read at offset `12–14 MB` on `D3`'s drive. Only objects straddling a 200 MB fragment boundary need two reads (about `1 / 200 = 0.5%` of evenly placed 1 MB objects).
- **Degraded read (Zone c unavailable):** Because each parity byte is computed from the identical byte offset across `D1–D5`, the front end reads only bytes `12–14 MB` from five surviving peers (`D1`, `D2`, `D4`, `D5`, `P2`, using `P3` as backup if any of those fails), decodes the 2 MB slice in memory, checks block authentication tags, and streams the photo. Returning 2 MB costs 5 drive reads and 10 MB of internal transfer. [Reed–Solomon range reconstruction](https://github.com/Backblaze/JavaReedSolomon/blob/master/src/main/java/com/backblaze/erasure/ReedSolomon.java)
- **Hedged read (slow drive tail latency):** If the direct read from `D3` stalls past a latency threshold, the front end can launch the five-way reconstruction in parallel and return whichever completes first. That costs up to six reads for one `GET`, so cap hedged reads at a small fraction of traffic (for example, 2%) and disable them automatically whenever drive queues climb. (On unencoded three-copy extents, hedging only adds one extra read.)

### Fleet sizing after encoding: capacity versus random reads

Recalculate both disk capacity and zone-outage random read load under `5+4`:

```text
Capacity drives (3 copies)    3.0 × 1 EB / 16 TB                     = 187,500 drives
Capacity drives (5+4)         1.8 × 1 EB / 16 TB                     = 112,500 drives (~5,625/cell)
Fragments per 16 TB drive     16 TB / 200 MB                         = 80,000 fragments/drive

Normal peak reads/drive       600,000 GET/s / 112,500 drives         = 5.3 reads/s per drive

Zone-down peak reads (2 AZs = 75,000 surviving drives):
  Healthy-zone GETs (2/3)     400,000 GET/s × 1 drive read           = 400,000 drive reads/s
  Down-zone GETs (1/3)        200,000 GET/s × 5 drive reads          = 1,000,000 drive reads/s
  Total surviving drive IOPS  400,000 + 1,000,000                    = 1,400,000 drive reads/s
  Reads per surviving drive   1,400,000 / 75,000                     = 18.7 reads/s per drive
  Read-bound drive floor      (1,400,000 / 70 reads/s) × (3 / 2)     = 30,000 drives installed

Encoding backlog (1 day)      2 PB/day × (3.0 - 1.8) extra raw       = 2.4 PB temporary headroom
```

Always provision the larger of the capacity drive count (`112,500`) and the zone-down read drive count (`30,000`). At 1 MB mean size, capacity still dominates (`112,500` drives), leaving ample read headroom (`18.7` vs `70 reads/s` budget) even with a whole zone offline.

> [!IMPORTANT]
> Check the small-object crossover: keeping `1 trillion` objects and `600K peak GET/s` fixed, capacity drives scale as `112,500 × mean_size_MB` while zone-down read drives stay fixed at `30,000`. They cross at `30,000 / 112,500 ≈ 267 KB`. Below ~267 KB average object size (for example, 64 KB thumbnails), random disk reads force you to buy far more drives than capacity requires.

#### Coding trade-offs at scale

- **Local Reconstruction Codes (LRC):** Standard Reed–Solomon reads `k` fragments to repair one missing fragment. Adding local parity over smaller subgroups cuts repair I/O in half: [Azure's LRC](https://www.usenix.org/system/files/conference/atc12/atc12-final181_0.pdf) rebuilds a missing data fragment with 6 reads instead of 12, at a slight storage overhead.
- **Layered geo-parity:** [Facebook f4](https://www.usenix.org/conference/osdi14/technical-sessions/presentation/muralidhar) uses `10+4` Reed–Solomon inside one datacenter for drive failures and layers cross-datacenter XOR parity for site failures.
- **Replicate-then-encode versus inline encoding:** Replicating first packs small `PUT`s into sequential appends with 3-node latency; inline encoding avoids the temporary 3× writes for huge multi-gigabyte uploads, at the cost of waiting for 9 storage nodes on the write path.

---

## 6. Durability, parallel repair, and silent corruption

### Why single-spare rebuilds break durability

Losing one drive never loses a `5+4` extent. Data loss occurs only when more than `m = 4` fragments of the same extent become unreadable before repairs finish, or when a correlated outage, silent corruption, or software bug strikes multiple copies together.

Suppose a 16 TB drive fails and you rebuild its 80,000 fragments sequentially onto one hot spare writing at 150 MB/s. That rebuild takes `16 TB / 150 MB/s ≈ 107,000 seconds` (~30 hours). Every hour that extent stays degraded leaves four remaining parity slots racing against additional failures across the fleet.

### Repair window T and declustered parallel repair

Once the first fragment fails, the extent enters the repair window `T` (failure detection, waiting out transient reboots, and rebuilding the missing fragment). For independent drive failures at annual failure rate `λ` (for example, `2%/year` = `0.02`), the rate of losing a `5+4` extent scales with the fourth power of `T`:

```text
First-failure rate across 9 fragments   9 × 0.02                             = 0.18 / year
Single-drive failure prob in T = 24 h   p = 0.02 × (24 / 8,760)              = 5.48 × 10⁻⁵
4 more of 8 surviving drives fail in T  C(8, 4) × p⁴ = 70 × (5.48 × 10⁻⁵)⁴   = 6.31 × 10⁻¹⁶
Estimated annual loss rate per extent   0.18 × 6.31 × 10⁻¹⁶                  ≈ 1.1 × 10⁻¹⁶ / year
```

Because loss probability multiplies as `T⁴`, doubling `T` multiplies loss risk by `16×`, and letting repair slip from one day to seven days multiplies risk by `7⁴ ≈ 2,400×`.

![Repair window T step charts and declustered parallel rebuild comparison. Top: short T (~32 min) restores 8 fragments back to 9 before other drives fail; long T allows four more drives to fail, dropping to 4 fragments and losing data (risk grows as T to the 4th power). Bottom: rebuilding 16 TB onto one spare at 150 MB/s takes ~30 hours, whereas declustered parallel repair across ~5,000 cell drives (80 TB reads plus 16 TB writes at 10 MB/s total per drive) finishes in ~32 minutes (~60x faster).](assets/object-storage/07-repair-window-and-parallel.svg)

Declustered placement from Section 4 collapses `T` without buying extra parity disks. Because each of the failed drive's 80,000 fragments has its surviving peers scattered across roughly 5,000 healthy drives in Cell 7, all ~5,000 drives participate in parallel. Rebuilding 16 TB of missing fragments reads 5 peers per fragment (`80 TB` reads) and writes `16 TB` (`96 TB` total I/O, or ~16 rebuilt fragments per target drive). Throttling repair I/O to a gentle `10 MB/s` total per drive (`5,000 × 10 MB/s = 50 GB/s` aggregate) finishes the entire 16 TB drive rebuild in `96 TB / 50 GB/s = 1,920 seconds ≈ 32 minutes`, roughly 60× faster than one spare.

> [!IMPORTANT]
> Shrinking `T` from 24 hours to 32 minutes cuts independent drive-loss risk by `(24 / 0.53)⁴ ≈ 4 million×` at zero extra disk cost. Never cite independent drive math as proof of eleven nines: once independent math drops below `10⁻⁸`, real-world data loss comes from correlated failures, silent corruption, delete bugs, and lost metadata.

#### Four guardrails for the repair loop

Aggressive parallel repair can trigger self-inflicted outages if left unchecked:

1. **Prioritize lowest redundancy first:** Repair extents down to 5 surviving fragments ahead of extents with 8 surviving fragments.
2. **Wait ~15 minutes for unresponsive servers:** Google's storage study found that [over 90% of node outages recover within 15 minutes](https://research.google/pubs/availability-in-globally-distributed-storage-systems/); wait out transient reboots before bulk-rebuilding a server, while repairing confirmed dead drives and critically degraded extents immediately.
3. **Circuit-break on sudden mass unavailability:** If more than 5% of a zone vanishes at once, suspect a network partition or power event rather than mass disk death. Pause bulk repair, continue repairing only critically degraded extents (at most 1 spare fragment left), and throttle repair I/O so customer reads stay fast.
4. **Publish rebuilt fragments with `epoch` CAS:** Update the Extent Map only if `epoch` still matches the version read before repair, preventing concurrent repair workers from overwriting a newer layout.

> [!NOTE]
> Wide random declustering minimizes `T`, but creates more distinct combinations of drives whose simultaneous failure touches at least one extent. [Copysets](https://www.usenix.org/conference/atc13/technical-sessions/presentation/cidon) restrict placement to fewer drive groups, reducing the frequency of correlated loss events while increasing how much data each incident loses.

### Silent corruption and background scrubbing

Hard drives can silently flip bits (bit rot) or write valid bytes to the wrong sector without returning an I/O error. Every stored block carries a checksum covering both its ciphertext bytes and its identity `(extent_id, fragment_id, block_id)`, verified on every `GET`.

Cold objects can sit unread for months while corruption quietly eats away at parity margins. A background scrubber continuously reads and checksum-verifies every fragment on every drive on a 30-day cycle:

```text
Scrub bandwidth per drive   16 TB usable / (30 × 86,400 s)   ≈ 6.2 MB/s per drive
```

Scrubbing is the largest steady-state background disk workload in the fleet. When a checksum mismatches, the scrubber immediately rebuilds that fragment from five healthy peers, verifies the rebuilt copy before swapping it in via Extent Map CAS, and flags drives with rising error rates for retirement.

### Correlated failures, permanent zone destruction, and continuous auditing

Google's availability study found that [37% of node failures occur in correlated bursts of two or more nodes](https://research.google/pubs/availability-in-globally-distributed-storage-systems/). Four structural defenses address the failure classes that independent drive math ignores:

| Failure class | Why independent math misses it | Structural defense |
| --- | --- | --- |
| Shared power, racks, and firmware | One failed rack switch, power bus, or defective drive firmware hits many fragments at once. | Place all nine fragments across distinct racks, power feeds, drive models, and firmware versions; roll out firmware one zone and a small canary slice at a time; verify extent redundancy before draining any rack for maintenance. |
| Permanent zone destruction | Destroys one-third of all raw capacity (`0.6 EB`) when the two surviving zones only hold `0.3 EB` of free headroom. | First rebuild one extra fragment per extent across the surviving two zones to restore a 2-failure safety margin (~10 days). Even after adding new hardware, placing all nine fragments across only two zones forces one zone to hold at least five fragments, so losing that second zone still loses data. Full protection requires standing up a third zone or replicating to another region (Section 9). |
| Delete bugs and bad lifecycle rules | A single software bug can wipe live data simultaneously across all three zones. | Isolate services permitted to delete data, rate-limit batch deletions, enforce conditional updates and quarantine holds, and dry-run lifecycle batches (Section 9). |
| Silent placement or reference drift | Unnoticed orphan deletions or rack-placement violations silently reduce margins before a failure occurs. | Run an independent continuous auditor that verifies live object rows against checksummed extent bytes and checks every extent against its zone and rack placement rules. |

---

## 7. Strongly consistent metadata, versioning, LIST, and multipart uploads

### Why one metadata store cannot hold a trillion keys

So far we treated the Metadata Store as a single box. At 1 trillion objects (`500 TB` of logical metadata), one server cannot hold the dataset, and strong consistency forbids fronting it with an eventually consistent cache. We also need four behaviors from the metadata layer: lexicographically ordered prefix `LIST` with delimiter skipping, durable multi-version history with delete markers, atomic commits for 50 TB multipart uploads without distributed transactions across shards, and fast lookups of bucket-wide policies.

### Bucket database and object index key design

Split metadata into two region-wide stores alongside the per-cell Extent Map from Section 4, matching each store to its scale and update frequency:

| Store | Scope & scale | Primary key | Store type & consistency | Role |
| --- | --- | --- | --- | --- |
| Bucket DB | Region-wide · millions of rows | `bucket_name` | Small Raft-replicated KV/SQL store across 3 AZs | Maps `pixie-photos -> b42`; stores owner, access policy, versioning flag, and `settings_version`. Heavily cached on front ends. |
| Object Index | Region-wide · trillions of rows (`500 TB`) | `(bucket_id, key, seq DESC)` | Ordered LSM-tree KV store across 50,000 3-AZ Raft range partitions on NVMe | Serves strongly consistent `GET`, `HEAD`, `LIST`, single-key `PUT`/`DELETE` commits, and local multipart completion transactions. |
| Extent Map | Per cell (×20) · 1B rows total (`15 GB/cell`) | `extent_id` | Raft-replicated KV store across 3 AZs inside each cell | Maps `x7031 -> physical fragment drives + epoch`. Cached on front ends. |

Trace `GET /pixie-photos/u42/sunset.jpg` across all four storage layers:

![Four-layer key design and lookup chain for GET /pixie-photos/u42/sunset.jpg. Step 1 resolves pixie-photos to bucket_id b42 in the Bucket Database. Step 2 looks up (b42, u42/sunset.jpg, seq=41) in the ordered Object Index to get extent x7031, offset 412 MB, length 2 MB. Step 3 parses Cell 7 from x7031 and reads epoch 5 fragment D3 on Node-89/Drive C from Cell 7's Extent Map. Step 4 reads bytes 12 to 14 MB from Fragment D3.](assets/object-storage/08-metadata-key-layout.svg)

**(1) Bucket database:** Translates `pixie-photos` into a random internal `bucket_id` (`b42`). Using a random `bucket_id` as the leading sort key component spreads newly created buckets uniformly across the Object Index instead of clustering alphabetically similar bucket names together.

**(2) Object index:** Keyed by `(bucket_id, key, seq)` with `seq` sorted highest-first (`DESC`) so a point seek to `(b42, u42/sunset.jpg)` lands immediately on the newest version without maintaining a separate "current version" pointer. The serialized value holds `extent_id` (`x7031`), `offset` (`412 MB`), `length` (`2 MB`), `version_id` (`v1`), `etag`, `checksum`, `storage_class`, `wrapped_data_key`, `tags`, and lock/retention fields.

**(3) Extent map:** Front ends parse `Cell 7` from `x7031` and check their cached Cell 7 Extent Map (`epoch 5`, `5+4`) to find `D3` on `Node-89 / Drive C` in Zone c.

**(4) Storage node:** Reads bytes `12–14 MB` inside the 200 MB immutable fragment `D3`, verifies the on-disk checksum, and returns ciphertext to the front end.

#### Partition-level monotonic `seq`

The Raft leader assigns `seq` from one in-memory monotonic counter per partition rather than one counter per object key (or wall-clock timestamps, which can skew or collide). A per-key counter would force every `PUT` to read the key's previous row from disk to learn `n + 1`, maintain 1 trillion counters, and reset to `1` if all versions of a key were deleted and recreated. One partition counter avoids all three, guarantees higher `seq` means a later commit for every key in that partition (even as other keys consume intermediate numbers, so `u42/sunset.jpg` jumps from `seq 41` to `seq 57`), and doubles as the commit sequence for the partition's change log (Section 9). When a partition splits at `seq = 100`, both halves continue from `100`; when two partitions at `100` and `250` merge, the merged partition continues from `250` so `seq` never moves backward. Clients see an opaque random `version_id` rather than `seq`.

#### Strong reads and why uncoordinated caches break consistency

To guarantee strong read-after-write consistency, every `GET`, `HEAD`, and `LIST` queries the key's Raft leader directly, and that leader confirms it still holds leadership (via a majority heartbeat or bounded-clock leader lease) so a partitioned former leader cannot [return stale data](../06-consistency/05-consensus-leases-and-fencing.md#stale-reads-from-a-partitioned-leader). Hot index rows stay warm in the leader's memory and NVMe page cache.

> [!CAUTION]
> Never put an asynchronously updated [Bloom filter](../09-specialized-structures/01-bloom-filters.md) or "not found" negative cache in front of the Object Index. If a `GET` arrives milliseconds after a successful `PUT`, a lagging filter reports the key absent and returns a false `404`. Keep Bloom filters inside the [LSM tree](../04-storage/04-lsm-trees.md#5-skipping-files-with-bloom-filters): each filter covers one immutable SSTable (so it can never lag), and every lookup checks the in-memory memtable first.

Before December 2020, S3's metadata caches could lag behind writes. When S3 launched strong consistency, it kept its metadata cache for latency, serialized per-object metadata replication, and added a **witness** notified on every mutation so reads [detect stale cache entries](https://www.allthingsdistributed.com/2021/04/s3-strong-consistency.html) and fall back to persistence. Reading directly from the Raft leader avoids maintaining a separate witness tier here.

#### Choosing LSM trees over B-trees for the object index

| Storage engine | Strength | Trade-off |
| --- | --- | --- |
| LSM tree (this design) | Converts heavy random metadata mutations (`PUT`s, multipart commits, permanent deletes) into sequential NVMe appends with lower space amplification. | Permanent deletes write LSM tombstones that accumulate until compaction and can slow `LIST` scans. |
| B-tree (for example, FoundationDB Redwood) | Predictable point-read latency with lower read amplification. | Higher random write amplification under heavy ingest. |

#### Protecting index durability and bootstrap independence

Losing an index partition renders its objects unfindable even when their extent bytes survive. Each index partition replicates via 3-replica Raft across all three zones, backed by out-of-band snapshots and committed WAL replay. Two specifics matter in interviews:

1. **Why 5 or 7 Raft replicas across three zones do not survive zone + 1 replica loss:** Splitting 5 replicas across 3 zones places `(2, 2, 1)`; losing a 2-replica zone plus 1 more replica leaves only 2 of 5 (no majority). Splitting 7 replicas `(3, 2, 2)` leaves 3 of 7 (no majority). Surviving a zone plus an extra replica failure requires either 5 zones or fast replacement of failed replicas.
2. **Bootstrap independence:** The Object Index, Bucket DB, and Extent Maps run on their own dedicated NVMe drives, and their backups live on completely separate storage outside the object store so operators can restore a lost index without needing that same index to locate its backup. Retain index backups for 7 days, matching the 7-day grace window before deleted extents are removed from disk (Section 9).

### Range partitions and split fencing

Split the ordered `(bucket_id, key)` space into ~50,000 range partitions of roughly 10 GB each. Keeping keys sorted by `(bucket_id, key)` lets `LIST` scan contiguous rows inside one or a few partitions; hashing the full key would scatter a prefix across all 50,000 partitions and force fan-out-and-merge on every `LIST` page. (S3 directory buckets / S3 Express One Zone take the opposite trade-off for ultra-low latency and [return `LIST` results in no particular order](https://docs.aws.amazon.com/AmazonS3/latest/userguide/directory-buckets-overview.html).)

![Range partition split and stale-epoch routing retry. Ordered key space splits Partition P2 between keys into P2a and P2b at epoch 4. Step 1 shows a front end with a stale epoch 3 map sending PUT u42/sunset.jpg to P2a's epoch gate, which rejects it because 3 is less than 4. Step 2 refreshes the partition map to epoch 4. Step 3 retries on P2b's leader at epoch 4 and commits.](assets/object-storage/09-range-partitions.svg)

Splits always cut between object keys and never split one key's versions across two partitions (so S3 recommends [fewer than 100,000 versions per key](https://docs.aws.amazon.com/AmazonS3/latest/userguide/troubleshooting-versioning.html)). Both new child partitions bump their range `epoch`:

**(1) Stale route rejected:** A front end holding a cached `epoch 3` map sends `PUT u42/sunset.jpg` to `P2a`. `P2a` is at `epoch 4` and rejects the stale request immediately.

**(2) Refresh partition map:** The front end fetches the updated range boundaries for `P2a` and `P2b` at `epoch 4`.

**(3) Commit on new owner:** The front end retries against `P2b`'s Raft leader at `epoch 4`, which commits `u42/sunset.jpg`.

### Versioning and delete markers

In a versioned bucket, two `PUT`s and two `DELETE`s on `u42/sunset.jpg` produce this newest-first row stack inside one partition:

![Four-step versioning progression for u42/sunset.jpg. Step 1 PUT inserts seq 41 v1 (GET returns v1). Step 2 PUT inserts seq 57 v2 ahead of v1 (GET returns v2). Step 3 plain DELETE inserts delete marker seq 90 v3 ahead of v2 (GET returns 404). Step 4 DELETE ?versionId=v3 removes the marker so GET returns v2 again.](assets/object-storage/10-versions.svg)

A plain `DELETE` inserts a customer-visible delete marker row (`seq 90, v3`) ahead of `v2`, so plain `GET` reads the top row and returns `404` while `GET ?versionId=v2` still returns `v2`. Issuing `DELETE ?versionId=v3` permanently removes the marker row and restores `v2`; issuing `DELETE ?versionId=v2` permanently removes `v2`'s row so garbage collection reclaims its bytes later ([S3 delete markers](https://docs.aws.amazon.com/AmazonS3/latest/userguide/DeleteMarker.html)). In an unversioned bucket, `PUT` replaces the existing row in one Raft transaction and `DELETE` removes it directly.

> [!NOTE]
> An S3 delete marker is a normal customer-visible index row (`kind = delete_marker`), not a storage-engine delete. An LSM tombstone is an internal engine marker written only on permanent row removal (such as `DELETE ?versionId=v2` or an unversioned `DELETE`) and dropped during LSM compaction. Database MVCC (`xmin`/`xmax` in Postgres) isolates short-lived concurrent transactions and vacuums old tuples quickly; object versioning cannot rely on MVCC because old versions and delete markers must remain queryable for years.

### Ordered LIST with prefix and delimiter

Object keys have no real directories; `/` is just another byte in the key string. Pixie can still list `u42/` like a folder with `GET /pixie-photos?list-type=2&prefix=u42/&delimiter=/`:

![Prefix LIST with delimiter skipping nested keys. Step 1 seeks to u42/ and emits three direct keys. Step 2 hits u42/trips/2025/beach.jpg and records u42/trips/ in CommonPrefixes. Step 3 seeks straight to u42/trips0 (ASCII 48 right after '/' at 47) to skip the remaining nested keys in one jump. Step 4 stops at u43/avatar.png and returns 4 results.](assets/object-storage/11-list-delimiter.svg)

**(1) Direct keys:** Seek to `(b42, "u42/")` and emit `u42/avatar.png`, `u42/concert.mp4`, and `u42/sunset.jpg` (reading only the top live row per key and skipping older versions).

**(2) First nested key:** Encountering `u42/trips/2025/beach.jpg` reveals an extra `/` after `u42/`, so the scan records `u42/trips/` in `CommonPrefixes`.

**(3) One-seek subtree skip:** Instead of scanning every photo under `u42/trips/`, compute the next byte after `/` (ASCII `47` -> `'0'`, ASCII `48`) and seek straight to `u42/trips0`, jumping over the entire subtree in one LSM seek.

**(4) Page boundary:** Reaching `u43/avatar.png` exits the `u42/` prefix and returns the page (3 keys + 1 common prefix = 4 results).

Each page returns up to 1,000 results plus a continuation token carrying the last emitted key or prefix. When a page crosses partition boundaries, the front end walks partitions in order and checks range `epoch` values so concurrent splits cannot skip or duplicate keys. Each page is strongly consistent as of when that page request started, though a multi-page `LIST` is not a single point-in-time snapshot across pages. Scanning 1 billion keys sequentially at 50 ms per 1,000-key page takes ~14 hours, so full-bucket jobs list multiple prefixes in parallel or read the daily offline inventory report.

### Multipart uploads for large objects

Uploading Pixie's 5 GB video `u42/concert.mp4` in a single HTTP `PUT` wastes gigabytes of transfer whenever a mobile connection drops at 95%. Multipart upload adds four public endpoints so clients upload parts in parallel and retry only failed parts:

```http
POST   /{bucket}/{key}?uploads                         start a multipart upload (returns uploadId)
PUT    /{bucket}/{key}?partNumber=7&uploadId=up9       upload one part (5 MiB to 5 GiB)
POST   /{bucket}/{key}?uploadId=up9                    atomically complete the upload
DELETE /{bucket}/{key}?uploadId=up9                    cancel and discard parts
```

If open uploads and uploaded parts lived in a separate database or separate partition from the final object row, completing `u42/concert.mp4` would require a distributed cross-shard transaction (or risk garbage collection seeing part bytes as unreferenced in the gap between deleting part rows and inserting the object row). Instead, store open upload rows and part rows inside the same Object Index under the exact same `(bucket_id, key)` sort-key prefix:

![Atomic multipart completion for 5 GB u42/concert.mp4 inside one Object Index partition. Left: open upload row up9 and 50 part rows (including part 7 in x7032) share the (b42, u42/concert.mp4) sort-key prefix. Right: CompleteMultipartUpload validates all 50 parts, writes the visible object row at seq 88, marks up9 completed with a 7-day cached result, and deletes all 50 part rows in one local Raft transaction.](assets/object-storage/12-multipart-commit.svg)

Each `PUT ?partNumber=7&uploadId=up9` saves its 100 MB bytes into an extent (`x7032`) and writes an invisible part row `(b42, u42/concert.mp4, part, up9, 7)`. Re-uploading part 7 replaces that part row and leaves the superseded bytes for garbage collection. On `CompleteMultipartUpload`, the single partition's Raft leader validates `up9` and all 50 part rows, writes the visible object row `(b42, u42/concert.mp4, seq=88)`, marks `up9` completed (caching `completion_result` for 7 days so retried completions stay idempotent), and deletes all 50 part rows in one local Raft transaction. Because references transfer atomically from part rows to the object row, garbage collection never sees live part bytes as unreferenced (Section 9).

> [!TIP]
> Colocating upload and part rows under `(bucket_id, key)` eliminates two-phase commit across partitions and keeps garbage-collection reference handoff atomic. The trade-off is that one key with many concurrent large uploads shares a single partition's commit throughput.

For very large objects (S3 supports [10,000 parts of 5 MiB to 5 GiB each](https://docs.aws.amazon.com/AmazonS3/latest/userguide/qfacts.html), up to [50 TB](https://aws.amazon.com/about-aws/whats-new/2025/12/amazon-s3-maximum-object-size-50-tb), recommended above 100 MB), 10,000 part locations (~400 KB) exceed comfortable single-row index size, so the front end writes the part list into an immutable manifest record inside an extent before committing and stores only the manifest pointer in the object row. App servers hand clients [presigned URLs](../02-identity-and-access/08-presigned-urls.md) to upload parts straight to the store's front ends (never directly to storage nodes). Always configure a bucket lifecycle rule to abort stale incomplete uploads because unfinished parts are invisible to `LIST` and silently accumulate storage charges.

> [!NOTE]
> If two multipart uploads race on the same key, this design makes whichever completes last current. In versioned buckets, S3 instead selects [whichever upload initiated last](https://docs.aws.amazon.com/AmazonS3/latest/userguide/mpuoverview.html); pass a conditional completion header when concurrent uploads must not overwrite each other.

### Object index sizing

Size the Object Index NVMe fleet from the 1 trillion object count, budgeting ~500 B per live object row (key, version, checksums, metadata, wrapped data key, extent location), 10 GB logical target per range partition, and 5 TB usable NVMe per index node:

```text
One logical copy     1 trillion × 500 B         = 500 TB
3× Raft replicas     500 TB × 3                 = 1.5 PB NVMe
Range partitions     500 TB / 10 GB             = 50,000 partitions
Index nodes          1.5 PB / 5 TB per node     = 300 NVMe nodes
Avg peak commits     60,000 PUT/s / 50,000      = 1.2 commits/s per partition
```

Old versions add full rows (if half of objects keep one prior version, index storage grows 50%), and LSM compaction needs extra NVMe headroom for temporary SSTables. Average commit rate per partition is tiny (`1.2/s`), so storage capacity sizes the node fleet while skewed hot ranges limit write throughput.

---

## 8. Handling hot ranges, hot objects, and hot drives

### Why even fleet averages hide local saturation

Fleet-wide averages look comfortable: 1.2 commits/s per index partition and 5.3 reads/s per drive. Real multi-tenant traffic skews sharply in three places: sequential key names hammer one index partition, a viral photo hammers one index leader and one drive, and one heavy tenant's extent saturates a shared HDD spindle while peer drives sit idle.

### Hot index ranges, viral reads, and hot drives

![Monotonic key hot ranges versus hash prefixes and linearizable lookup coalescing. Left: timestamp keys keep 100% of writes on rightmost split partition P8b, whereas short hash prefixes (0a/, 3f/, 9c/) spread writes evenly across P1, P4, and P8. Right: lookup L1 starts at t0 and reads v1 while PUT v2 commits at t1; GET2 arriving at t2 cannot share L1's stale result and starts a fresh lookup L2 reading v2.](assets/object-storage/13-hotspots-and-coalescing.svg)

1. **Hot index ranges (monotonic keys):** Keys starting with timestamps (`2026-12-07T14:00:01`) always sort at the high end of the bucket range. Splitting hot partition `P8` moves older keys to `P8a` while 100% of new writes still land on `P8b`. Prepend a short deterministic hash prefix (16 prefixes cut a 10,000 write/s hot partition down to ~625 writes/s per partition, trading 16 merged `LIST` calls to scan a time window), or use random IDs when time-ordered `LIST` is unnecessary. Ramp traffic gradually or pre-split before launches: S3 sustains at least [3,500 writes/s or 11,000 reads/s per partitioned prefix](https://docs.aws.amazon.com/AmazonS3/latest/userguide/optimizing-performance.html) (GCS advises [doubling at most every 20 minutes](https://cloud.google.com/storage/docs/request-rate)) and returns `503 Slow Down` while splitting.
2. **Hot objects (viral reads):** Put a CDN using versioned URLs in front of public viral objects, and cache hot immutable data blocks keyed by `(version_id, block_no)` in front-end memory and local NVMe. Because strong consistency still requires checking the current index row and access rules on every `GET`, front ends coalesce concurrent lookups for the same key using linearizable coalescing below.
3. **Hot drives (IOPS skew):** Drive capacity grows far faster than random HDD IOPS, so one busy extent can stall unrelated tenants sharing that spindle. Place new extents using power-of-two choices weighted by both free space and live load, serve hot reads from front-end cache or alternate replicas on unencoded extents, and migrate hot extents to cooler drives or an NVMe tier via a single Extent Map CAS without touching the Object Index ([S3 storage fleet talk](https://www.allthingsdistributed.com/2023/07/building-and-operating-a-pretty-big-storage-system.html)).

> [!WARNING]
> **Linearizable lookup coalescing:** Suppose front-end lookup `L1` starts at `t0` and reads `v1`, then a `PUT` commits `v2` and returns `200` at `t1`, and `GET2` arrives at `t2` before `L1` returns. `GET2` must never share `L1`'s result (it would return stale `v1`). It must trigger a fresh lookup `L2` starting after `t2`, which any subsequent concurrent `GET`s may share. Across 165 front ends, the index leader still sees at most 165 concurrent lookups for a viral key.

### Tenant isolation, load shedding, and request security

Front ends authenticate and throttle every request in strict order before touching storage:

1. **Signature and presigned constraints:** Verify the request signature, timestamp window, and session token (plus expiry and signed headers for presigned URLs).
2. **Authorization:** Evaluate bucket, object, and version access policies where an explicit deny always overrides any allow. This check runs even when serving a cached data block.
3. **Quotas and isolation:** Enforce per-account, per-bucket, and per-partition request and bandwidth limits ([Distributed Rate Limiter](01-distributed-rate-limiter.md)). Count invalid signatures against a separate bucket so an attacker sending forged requests cannot exhaust a legitimate customer's quota.

Apply **shuffle sharding** on front ends so each customer account maps to a small distinct subset of the 165 front ends; two accounts rarely share the exact same subset, isolating noisy neighbors at the front-end tier while partition and drive quotas protect shared storage underneath.

When a cell or partition nears overload, shed work in strict priority order:

```text
1. Disable hedged reads
2. Pause background scrubbing, compaction, and non-urgent repairs
3. Keep repairing critically degraded extents (≤ 1 spare fragment remaining)
4. Return 503 Slow Down so clients back off with jitter
```

#### Policy propagation and envelope encryption

Front ends cache bucket settings from the Bucket DB, so settings updates take time to propagate (S3 advises waiting [15 minutes after first enabling versioning](https://docs.aws.amazon.com/AmazonS3/latest/userguide/Welcome.html#ConsistencyModel) before mutating keys). Tag every bucket settings record with a monotonically increasing `settings_version`. For security-critical updates such as adding an explicit access deny, wait until every active front end acknowledges the new `settings_version` before returning success, fencing or draining any front end that fails to confirm.

For encryption at rest, use **envelope encryption**: each object receives its own random data encryption key, wrapped (encrypted) by a customer KMS key and stored inside the object's index row. To avoid calling KMS at `60K PUT/s` and `600K GET/s`, KMS issues a short-lived bucket key cached on front ends to wrap and unwrap per-object data keys. Keep that bucket key's lifetime short because revoking KMS permissions takes effect only after cached bucket keys expire.

---

## 9. Garbage collection, lifecycle, and cross-region replication

### Why deleting an index row cannot free bytes immediately

`DELETE` mutates only the Object Index (either removing the row or inserting a delete marker). The object's 2 MB payload remains packed inside 1 GB extent `x7031` alongside ~999 live objects, mixed with orphaned bytes from overwrites, crashed `PUT`s, and aborted multipart uploads. Reclaiming that dead space creates three subtle data-loss races: deleting bytes from a slow in-flight `PUT` before it commits, resurrecting a newly deleted object during compaction, and erasing bytes still pointed to by a 7-day-old index backup.

### Protecting an object while it's being uploaded

Because a `PUT` persists bytes to an extent before committing its Object Index row (Section 3), a naive garbage collector scanning a newly sealed extent can spot an unreferenced record belonging to an in-flight upload and delete it right before the front end commits the index row.

![Upload-versus-GC timeline invariant and four-step extent compaction. Top: bytes saved at t=0 carry a signed write timestamp; the index rejects commits after 6 hours (commit fence), leaving an 18-hour clock-skew buffer before GC becomes eligible at t+24 hours. Bottom: compaction picks x7031 (sealed over 24 hours, at least 30% dead), verifies live records against the index leader, copies live data to x9120 with conditional index updates, and quarantines x7031 for 7 days to match index backups.](assets/object-storage/14-gc-safety-and-compaction.svg)

> [!IMPORTANT]
> Never let garbage collection inspect or reclaim unreferenced bytes younger than 24 hours, and make the Object Index reject any new commit more than 6 hours after the record's signed storage-node write timestamp. The 18-hour gap absorbs clock skew: if a record has no index reference after 24 hours, no future commit can ever create one.

For this guarantee to hold, server-side `CopyObject` and compaction must always write fresh bytes rather than pointing a new row at bytes older than 6 hours. `CompleteMultipartUpload` is the single safe exception because every uploaded part already holds a live part-row reference in the index that transfers atomically to the final object row inside one Raft transaction (Section 7).

### Compacting fragmented extents and preventing unwanted deletes

Compaction reclaims dead space by packing still-live records from fragmented extents into fresh extents:

1. **Select candidates:** Use daily offline live-byte hints to select sealed extents older than 24 hours with at least 30% dead space.
2. **Verify against truth:** Read each record's self-describing header and verify against the Object Index leader (or manifest) whether any live version or open multipart part still references `(x7031, offset)`. Never trust the offline hint alone.
3. **Copy and CAS update:** Copy surviving records to a fresh extent (`x9120`), verify checksums, and update each index row (or write a new manifest) using a conditional commit (`only if the version still exists and still points to x7031`). If a concurrent `DELETE` removed `v1` mid-copy, the conditional commit fails instead of resurrecting `v1`.
4. **Quarantine for 7 days:** Once nothing references `x7031`, move it into a 7-day quarantine so long-running in-flight `GET`s finish and 7-day index backups remain restorable. Re-verify zero references before deleting `x7031`. If an older index backup is ever restored, replay the committed change log before serving traffic so legally deleted objects stay deleted.

#### Compaction amplification and quarantine overhead

Compacting at 30% dead space copies `0.7 GB` of live data to reclaim `0.3 GB` (`2.3×` copy amplification; waiting until 50% dead space drops copy amplification to `1.0×` at the cost of extra disk). Under steady-state deletes matching `2 PB/day` of logical ingest, compacting extents at 30% dead space retires `2 PB / 0.30 ≈ 6.67 PB/day` of old logical extents (`12 PB/day` raw at `5+4`):

```text
7-day quarantine at 30% dead trigger   6.67 PB/day × 1.8 raw × 7 days   ≈ 84 PB raw (~4.7% of 1.8 EB)
7-day quarantine at 50% dead trigger   4.00 PB/day × 1.8 raw × 7 days   ≈ 50 PB raw (~2.8% of 1.8 EB)
```

Never shorten the 7-day quarantine during a disk-space crunch, because deleting quarantined extents silently invalidates restorable index backups.

#### Preventing unwanted deletes: Object Lock and crypto-shredding

Bucket versioning protects against accidental plain `DELETE`s (which add a delete marker), not explicit `DELETE ?versionId=...` calls. **Object Lock** enforces immutability inside the Object Index leader's delete transaction (covering both API calls and automated lifecycle rules):

- **Compliance mode:** Blocks every caller, including the account root user, from deleting the version or shortening its retention date until the date passes (verify legal privacy-deletion conflicts before enabling).
- **Governance mode:** Blocks deletes unless the caller carries an explicit bypass permission.
- **Legal hold:** An indefinite on/off lock independent of retention dates.

A plain `DELETE` may still insert a delete marker that [hides a locked version](https://docs.aws.amazon.com/AmazonS3/latest/userguide/object-lock.html), while garbage collection retains the bytes because the locked row stays in the index. Separately, because every object has its own data encryption key, destroying every copy of its wrapping KMS key (**crypto-shredding**) renders all copies unreadable once index backups holding the wrapped key expire.

### Storage classes and lifecycle scans

Storage classes let customers trade retrieval latency or per-read access fees for lower monthly storage cost. Colder tiers cut physical cost by moving sealed extents onto slower high-density drives, encoding with wider erasure codes, or storing copies in a single zone for easily recreated data.

Lifecycle rules automatically transition objects across storage classes, expire aged objects and noncurrent versions, and abort abandoned multipart uploads. A daily background scanner reads from Object Index followers to avoid adding read load to leaders:

```text
Daily index scan per node   500 TB logical / 300 nodes / 86,400 s   ≈ 19.3 MB/s per index node
```

Every transition or expiration executes as a conditional update on the Object Index leader so a stale follower scan never overwrites a newer version or bypasses an Object Lock.

### Replicating to another region

Everything built so far survives a zone failure plus an extra drive failure inside one region. Surviving the permanent destruction of an entire region requires a dedicated asynchronous cross-region replication extension.

Each Object Index partition appends a change event into an outbox inside the same Raft commit as the object mutation, and relays those events into [Kafka](../14-kafka/01-topics-partitions-and-the-log.md). Background replication workers consume the change log, stream object bytes to Region B, verify checksums, and commit the row under the same `version_id` (deduplicating retries and tagging the source region so Region B never echoes the write back to Region A). Enabling replication covers new writes only; a separate batch backfill copies pre-existing objects.

Three operational rules govern multi-region durability and failover:

1. **RPO equals oldest uncopied event:** Monitor the age of the oldest unreplicated event per bucket rather than average lag, because everything newer than that watermark can be lost if Region A dies permanently. Zero RPO requires synchronous two-region commits, which add cross-region RTT to every `PUT` and force a choice between blocking writes or relaxing durability when the WAN link breaks.
2. **Isolate deletes and blast radius:** Permanent version deletes and lifecycle actions do not replicate (and [S3 disables delete-marker replication by default](https://docs.aws.amazon.com/AmazonS3/latest/userguide/replication-what-is-isnot-replicated.html)). Store Region B's replica inside a separate destination account so compromised credentials or a delete bug in Region A cannot wipe Region B, and issue legally mandated deletions separately in each region.
3. **Single active write region fenced by consensus lease:** Because each region assigns its own partition `seq`, allow only one active write region per bucket. Region A holds a [write lease](../06-consistency/05-consensus-leases-and-fencing.md#10-leases-to-amortize-consensus) from a small three-region consensus group. During disaster failover, Region B waits for Region A's lease to expire plus a clock-skew margin before taking write ownership; switching DNS alone risks split-brain writes if cached clients still reach Region A. Reconcile divergent versions before failing back ([Multi-Region and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md)).

---

## 10. Full evolved architecture and request lifecycle

Every component earned across Sections 3 through 9 fits into three clean planes: a region-wide front-end and metadata plane, 20 independent three-zone storage cells, and asynchronous maintenance and cross-region replication workers.

![Full evolved object storage architecture across three planes. Plane 1 shows Clients/CDN, 165 shuffle-sharded Front Ends with local NVMe block cache, region-wide Raft Bucket DB and 50,000-range LSM+Raft Object Index (300 NVMe nodes), and Kafka change log fed by the transactional outbox. Plane 2 shows 20 independent 3-AZ storage cells, highlighting Cell 7 with its Raft Placement and Extent Map and 5+4 HDD/NVMe storage nodes. Plane 3 shows background Erasure Encoder, Repair/Scrubber/Auditor, Compactor/GC, Lifecycle Scanner, and Cross-Region Replicator fenced by a 3-region write lease.](assets/object-storage/15-full-architecture.svg)

**(1) Region-wide front ends and metadata plane:** 165 stateless, shuffle-sharded front ends terminate TLS, enforce signatures, policies, and quotas, wrap/unwrap KMS bucket keys, cache immutable blocks on local NVMe, and parse cell IDs (`x7031 -> Cell 7`). Region-wide Raft metadata holds Bucket DB and the 50,000-partition Object Index (`300 NVMe nodes`), whose transactional outbox feeds Kafka.

**(2) 20 independent storage cells:** Each cell spans AZ a, b, and c with its own Raft Placement Service and Extent Map (`15 GB/cell`, enforcing open-extent `epoch` fencing and CAS updates) over ~5,625 HDDs (plus NVMe journals). A placement bug or bad rollout hits at most 5% of capacity while new `PUT`s spill to healthy cells (`Cells 8..20`).

**(3) Background maintenance and cross-region replication:** Independent stateless worker pools encode sealed extents (`3× -> 5+4`), run 32-minute parallel repair and 30-day scrubbing plus continuous auditing, compact 30%-dead extents with 7-day quarantine, scan index followers daily for lifecycle rules, and replicate Kafka change events asynchronously to Region B under a 3-region write lease.

### End-to-end lifecycle of `u42/sunset.jpg`

1. **Ingest (`PUT`):** Front end checks signature, policy, and quota, encrypts 2 MB blocks with a wrapped data key, appends `u42/sunset.jpg` at offset `412 MB` to open extent `x7031` in Cell 7 across AZ a/b/c NVMe journals, verifies the client checksum, and commits `(b42, u42/sunset.jpg, seq=41)` plus an outbox event on `P2b`'s Raft leader before returning `200 OK`.
2. **Encode:** Once `x7031` hits 1 GB and seals, an encoder builds nine 200 MB `5+4` fragments across nine racks (`D3` in Zone c), CAS-updates Cell 7's Extent Map (`epoch 4 -> 5`), and deletes the three replicas after 1 hour.
3. **Degraded read (`GET` during Zone c outage):** Front end reads `(b42, u42/sunset.jpg, seq=41)` from `P2b`'s confirmed leader, parses `Cell 7`, reads bytes `12–14 MB` from `D1, D2, D4, D5, P2` (10 MB total), reconstructs and authenticates the 2 MB blocks, caches hot blocks by `version_id`, and streams plaintext.
4. **Replicate:** Cross-region replicator consumes the Kafka change event, copies `v1` to Region B, verifies checksums, and commits `v1` under Region B's separate account.
5. **Delete and compact:** Deleting `v1` removes its index row (or adds delete marker `v3`). Once `x7031` exceeds 24 hours and 30% dead space, compaction verifies remaining live records against the index leader, copies them to `x9120` with CAS index updates, quarantines `x7031` for 7 days to preserve backups, and then frees the space.

### Derived views and caches

Strong consistency forbids using lagging derived state to answer whether a key exists or which version is current. Derived views appear in three explicitly safe places:

| Category | Examples | Why bounded staleness is safe |
| --- | --- | --- |
| Front-end caches (read path) | Data blocks keyed by `(version_id, block_no)`, extent-map entries, bucket settings | Data blocks and sealed extents are immutable. Every `GET` still verifies access and the current index row first; stale extent locations fail fast at the storage node and trigger a refresh. Security-critical bucket policy denies wait for `settings_version` confirmation. |
| Offline scans (background) | Per-extent live-byte counts, daily bucket inventory reports, billing usage | Live-byte counts are hints only: compaction verifies every record against the Object Index leader before reclaiming bytes. Inventory and billing are explicitly periodic snapshots. |
| Transactional change log (async) | Event notifications, search/analytics consumers, cross-region replicas | Explicitly asynchronous. Each Raft commit writes an outbox event atomically so no committed change is lost; consumers deduplicate by `version_id` or `seq`. (Once the source region dies, the cross-region replica becomes the surviving source of truth.) |

### Consistency by component

| Component | Guarantee | Behavior when degraded or stale |
| --- | --- | --- |
| Object, upload, and part rows | Linearizable single-key commits and strong leader reads | Writes and strong reads wait if a partition loses Raft quorum. |
| `LIST` page | Strongly consistent as of page start; multi-page scans are not one snapshot | Fails if a spanned partition lacks quorum; later pages may reflect concurrent writes. |
| Bucket and access rules | Documented propagation window; synchronous `settings_version` barrier for critical denies | Fail closed (reject request) if access rules cannot be verified. |
| Extent map | Linearizable CAS updates; cached entries may lag | Refresh on storage-node rejection; return `5xx` if fewer than 5 fragments are reachable. |
| Extent bytes | Immutable once confirmed; checksummed on every read | Transparently switch replicas or run 5-way degraded reconstruction; error if unrecoverable. |
| Data block cache | Immutable per `version_id`; served only after index + access checks | Fall back directly to storage nodes on miss or eviction. |
| Change events & CRR | At-least-once delivery per committed change; async lag sets RPO | Replay from checkpoint and deduplicate; follow lease-fenced failover during region loss. |

Note that `HEAD` and `LIST` read only the Object Index, so they can succeed even if underlying extent bytes are corrupt or lost; the continuous durability auditor (Section 6) catches that discrepancy.

---

## 11. Failure modes and operational playbooks

| Symptom or incident | First checks | System response and operator action |
| --- | --- | --- |
| **One availability zone goes down** | Determine network partition vs power outage vs permanent damage; count index partitions without quorum and extents with fewer than 6 fragments. | Encoded `5+4` extents stay readable (1/3 of reads become 5-way degraded) and retain 1-drive margin. New open extents store 3 replicas across 3 racks in the 2 surviving zones (reject writes if insufficient racks/space); keep them replicated until Zone 3 returns. Pause bulk repair while continuing urgent repairs (≤1 spare left). Every index partition stays up at 2/3 quorum, though losing a second replica stalls that partition. Verify returning zone data before re-admitting and rebalancing. |
| **Correlated drive failures after firmware rollout** | Halt rollout immediately; rank extents by fewest surviving fragments; correlate by drive model, firmware version, and rack. | Repair lowest-redundancy extents first and preserve failed drives for lab recovery. If any extent drops below 5 fragments, freeze all GC/cleanup jobs, search unexpired 1-hour/7-day replicas, readable sectors on damaged drives, and Region B copies, verifying identity and checksums before restoring. |
| **Checksum mismatches across multiple drives** | Group mismatches by drive, storage server, and timestamp. | Single drive: rebuild damaged fragments from 5 peers and retire drive if errors persist. Multiple drives on one server: suspect bad ECC RAM or storage controller; isolate the server and audit every extent it recently wrote or encoded (corrupt data encoded *before* parity generation passes all 9 fragment checksums yet reconstructs bad bytes; cross-check original record checksums and replicas). |
| **Newly written object returns `404`** | Confirm original `PUT` returned `200` and no subsequent `DELETE` ran; query the confirmed Raft leader directly. | If the row exists on the leader, investigate stale-leader reads, follower reads, or an illegal negative cache (Section 7). If the row exists but storage bytes are missing, return `500` and page durability on-call as potential data loss, never masking missing bytes as `404`. |
| **One bucket gets `503 Slow Down` while fleet is idle** | Inspect per-partition write rates and newest key names. | Monotonic timestamps pin writes to the rightmost split (Section 8); keep quota active, advise hash-prefixed keys, and pre-split prefixes before ramping. If keys are well distributed, check delayed partition splits or account quotas. |
| **Small prefix takes seconds to `LIST`** | Compare index rows scanned against keys returned. | High scanned-to-returned ratio indicates accumulated delete markers, old versions, or uncompacted LSM tombstones. Verify version skipping and delimiter seeks (`u42/trips0`); configure lifecycle expiration for old versions and expired delete markers after checking retention rules. Splitting partitions will not reduce scanned rows. |
| **GC deletes a live object** | Halt every deletion and compaction job immediately; preserve logs, index backups, and quarantine maps. | Compare affected rows' commit times against record-header write timestamps to catch violations of the 6-hour commit fence, illegal byte reuse on copy, or missing CAS checks (Section 9). If the extent is still in 7-day quarantine, verify and restore its map entry; otherwise recover from Region B or backups, fix and soak-test the invariant bug, and audit extents before re-enabling GC. |
| **Buggy lifecycle rule wipes wrong objects** | Pause the rule and freeze GC on affected extents immediately. | If delete markers were added, delete those markers to restore objects without backups. If versions were permanently removed, restore index rows from backup while bytes sit in quarantine, replay post-backup valid mutations and legal deletes, and require dry-run previews plus strict batch rate limits before re-enabling. |
| **Index partition stops accepting writes** | Check Raft quorum reachability, election terms, and commit indices across all 3 zones. | With 2/3 healthy, wait for leader catch-up. Without quorum, block writes and strong reads; never force a single surviving replica into a new 1-node group (it may lack committed writes). Restore dead replicas or recover from out-of-band backup plus committed WAL replay, keeping affected keys unavailable until committed deletes and writes are confirmed. |
| **Entire region fails** | Check oldest unreplicated event per bucket, Region B policies, KMS keys, and spare capacity. | Compute exact RPO exposure per bucket, wait for Region A's 3-region write lease to expire (plus clock skew), fail over one bucket at a time to Region B, and watch errors. Once Region B accepts writes, never blindly fail back to Region A; reconcile versions and deletes before moving write leadership back. |

#### Diagnosing runaway physical storage growth

When physical storage climbs faster than billable customer bytes, break excess usage into five buckets before taking action (and never shorten the 7-day quarantine to buy space):

| Excess storage bucket | First place to inspect |
| --- | --- |
| Old object versions | Bucket lifecycle rules, Object Lock retention dates, and legal holds |
| Unfinished multipart uploads | Missing lifecycle abort rules and clients crashing without calling abort |
| Fragmented dead space in extents | Compaction failures or dead-space threshold set too high |
| Quarantined extents | Unusually large recent delete or compaction batch (waits out 7 days safely) |
| Unencoded 3× replicas | Erasure encoder backlog/errors or an active zone outage halting encoding |

---

## 12. Evolution, cost model, and team boundaries

### Phased rollout and migration

Add architectural layers only when measured triggers justify the operational complexity. Object keys and `version_id`s never change across stages.

![Four-stage schematic growth staircase with workload triggers on each riser: Stage 1 One server (10K photos, 20 GB) upgrades on drive loss and uptime to Stage 2 Three copies (10M photos, 20 TB), upgrades on IOPS, rebuilds, and 3x disk cost to Stage 3 Extents and 5+4 (1B photos, 2 PB), and upgrades on blast radius and region DR to Stage 4 Cells and regions (1T objects, 1 EB).](assets/object-storage/16-growth-stages.svg)

The first three stages trace Pixie's 2 MB photos growing on its own; Stage 4 scales to the full multi-tenant store averaging 1 MB per object:

| Stage | Workload scale | Architecture | Measured trigger for next stage |
| --- | --- | --- | --- |
| 1. One server | 10K photos · 20 GB | Single database, one file per photo, periodic backups | Single drive failure loses recent uploads and takes the app offline. |
| 2. Three copies | 10M photos · 20 TB (`60 TB` raw) | Replicated database, three checksummed file copies with repair | Per-file inode IOPS, 16M-row drive-repair churn, single-DB ceiling, and 3× disk cost. |
| 3. Extents & `5+4` | 1B photos · 2 PB (`3.6 PB` raw) | 1 GB packed extents, range-partitioned index, `5+4` coding, GC compaction | Single placement/map blast radius across the fleet and regional disaster requirements. |
| 4. Cells & regions | 1T objects · 1 EB (`1.8 EB` raw) | 20 independent cells, storage tiers, lifecycle automation, async cross-region replication | Target scale |

Most small applications should use a managed object store rather than building one. If you build one, get end-to-end checksums, automated repair, and tested backups working at Stage 2 before relying on any durability target.

#### Four zero-downtime live migrations

1. **Single files to packed extents:** Dual-write new `PUT`s to both the legacy file and an extent record (storing both pointers in the row while reading the legacy file). Backfill older files in the background, verifying checksums and attaching extent pointers via conditional row updates. Shadow-read a small percentage of `GET`s from extents and compare bytes, errors, and latency; cut over reads one key range at a time while keeping dual-writes for rollback. After a soak period, stop writing legacy files and delete old files only after verifying zero references and backup expiry (GC must count both pointers as live references throughout).
2. **Three copies to `5+4` erasure coding:** Canary-encode a small slice of older sealed extents using Section 5's CAS switch, but keep the three old replicas for a full week instead of one hour. Shift a small fraction of reads to fragments and monitor errors, tail latency, and repair queues. Before replicas expire, rollback is one Extent Map CAS; afterward, rollback requires rebuilding three verified copies first.
3. **Single metadata database to range partitions:** Per range, copy a snapshot to three new Raft replicas and tail the old store's log until rows, delete markers, retry caches, and outbox events match with low lag. Fence writes on the old owner, bump the range `epoch` so both sides reject stale callers, drain final changes, and open traffic on the new Raft leader. Rollback is safe only until the new leader accepts its first write ([Resharding Without Downtime](../05-scaling-data/02-partitioning-and-sharding.md#14-resharding-without-downtime)).
4. **Moving extents between cells:** Because `extent_id` encodes its cell, migrating bytes out of an overloaded cell writes a new extent in a healthy cell, verifies checksums, conditionally updates each referencing object row (exactly like compaction), and retires the old extent through 7-day quarantine while throttling copy bandwidth below customer and repair budgets.

### Cost model

| Cost driver | Formula or lever | Full-scale example (`1 EB` logical) |
| --- | --- | --- |
| Drives, servers, racks, power | `logical × code_overhead / usable_drive` (or read-bound floor if larger) | `1.8 EB` raw, `112,500` drives (`187,500` with 3 copies) |
| Index NVMe fleet | `live_rows × row_bytes × 3 replicas` (+ versions & LSM overhead) | `1.5 PB` NVMe across `300` nodes (`50,000` partitions) |
| Random read IOPS | Peak `GET`s, zone-down 5-way degraded reads, cache hit rate, background I/O | `5.3 reads/s` per drive normal; `18.7/s` with 1 zone down |
| Network & front ends | Customer ingress/egress + internal 3× appends, degraded reads, repairs | `660 GB/s` peak customer I/O across `165` front ends |
| Background maintenance | Continuous 30-day scrub + daily follower lifecycle scan + compaction | `6.2 MB/s` scrub per HDD; `19.3 MB/s` lifecycle scan per index node |
| Recovery & safety buffers | 7-day extent quarantine + 1-day encoding backlog + out-of-band backups + CRR | `~84 PB` (`~4.7%`) quarantine at 30% dead trigger; `2.4 PB` encoding buffer |

At an illustrative fully loaded raw storage cost of `$5/TB-month` (hardware amortization, power, cooling, and rack space):

```text
3 full copies   3.0 million raw TB × $5/TB-mo   = $15 million / month
5+4 coding      1.8 million raw TB × $5/TB-mo   =  $9 million / month
Gross saving                                    =  $6 million / month
```

Part of that `$6 million/month` gross saving pays for encoder CPU, internal network traffic, and 5-way degraded reads; always compare options with identical headroom and zone-down peak budgets. Five design dials trade directly against each other:

- Wider codes save disk space, yet increase rack spread, degraded-read fan-out, and repair I/O.
- Raising the compaction dead-space trigger lowers write amplification and quarantine volume, yet consumes extra raw disk.
- Extending the scrub cycle saves background disk bandwidth, yet widens silent bit-rot detection time.
- Larger index partitions cut Raft-group overhead, yet slow recovery and raise hot-range contention.
- Shorter backup and quarantine retention saves raw disk, yet narrows recovery time after delete bugs.

### Team boundaries

Align team boundaries around invariants and failure domains so one team's release cannot silently compromise durability:

| Team | Owns | Contract and boundary |
| --- | --- | --- |
| API & Traffic | Front ends, request signing, presigned URLs, shuffle sharding, rate limits, HTTP API | Routes authenticated traffic, enforces quotas, streams verified encrypted blocks, returns clear retry semantics. |
| Index | Bucket DB, Object Index Raft partitions, splits, range epochs, index backups, outbox | Linearizable single-key commits, ordered `LIST`, strong leader reads, transactional change events. |
| Storage & Placement | Storage nodes, NVMe journals, 1 GB extents, 20 cells, Placement Service, Extent Map | Durable appends, checksummed reads, open-extent fencing, CAS-guarded Extent Map updates. |
| Durability | Durability SLOs, parallel repair, 30-day scrubber, continuous auditor, firmware gates | Detects and repairs degraded/corrupt extents; holds veto authority to halt risky rollouts or cleanup jobs. |
| Data Management | Compaction, 7-day quarantine GC, lifecycle rules, Object Lock | Enforces 6 h/24 h upload fence, Object Lock checks, and conditional index updates; never deletes without verification. |
| Replication | Cross-region replicators, lag monitoring, backfill, 3-region write leases | Verifies replicated versions, surfaces oldest-uncopied-event RPO, coordinates safe failover. |
| Platform Security | IAM, access policies, KMS, bucket keys | Evaluates access decisions and supplies envelope encryption keys. |

The Index, Storage, and Data Management teams share one hard contract covering record header formats, extent references, and the 6-hour commit deadline; changing any piece unilaterally risks data loss, so all three must sign off jointly.

### Comparing real systems

| System | Design highlight | Comparison to this note |
| --- | --- | --- |
| [Amazon S3](https://docs.aws.amazon.com/AmazonS3/latest/userguide/Welcome.html#ConsistencyModel) | Strongly consistent reads and `LIST`; Standard built for ≥3 AZs; witness-validated metadata cache | Public docs confirm consistency, prefix limits, and 50 TB multipart limits, without publishing internal extent or coding parameters. |
| [Windows Azure Storage (2011/2012)](https://sigops.org/s/conferences/sosp/2011/current/2011-Cascais/printable/11-calder.pdf) | Partitioned metadata layer over 3-way replicated, append-only 1 GB extents sealed on failure, later encoded with [LRC](https://www.usenix.org/system/files/conference/atc12/atc12-final181_0.pdf) | Direct inspiration for the extent/NVMe-journal/seal-on-failure stream layer here. |
| [Facebook f4](https://www.usenix.org/conference/osdi14/technical-sessions/presentation/muralidhar) | Warm blob store combining `10+4` Reed–Solomon locally with cross-DC XOR parity | Rebuilds only the requested byte range on degraded reads and deletes objects by removing index keys. |
| [Facebook Haystack](https://www.usenix.org/legacy/event/osdi10/tech/full_papers/Beaver.pdf) | Packs photos into large append-only files with compact in-memory metadata | Cuts typical photo reads from 3 disk I/Os down to 1 and reclaims space via background compaction. |
| [Google Cloud Storage](https://cloud.google.com/storage/docs/consistency) | Strongly consistent reads and ordered `LIST` over a range-ordered index | Sequential key names can bottleneck range splits while autoscaling adjusts (recommends gradual ramp). |

Cloud object stores expose equivalent primitives under slightly different API terms:

| Amazon S3 | Oracle Cloud (OCI) | Google Cloud Storage | Azure Blob Storage |
| --- | --- | --- | --- |
| Bucket and object | Bucket and object in a namespace | Bucket and object | Container and blob |
| Multipart upload | Multipart upload | XML multipart or resumable upload | Put Block + Put Block List |
| Presigned URL | Pre-authenticated request (PAR) | Signed URL | Shared Access Signature (SAS) |

---

## 13. Canonical prompts, quick reference, and check yourself

### Canonical interview prompts

| Prompt | How the design adapts |
| --- | --- |
| Design S3 / general blob store | Use this full design; confirm ordered `LIST`, strong consistency, and zone vs region durability upfront. |
| Photo storage (Instagram / Pixie) | Emphasize extent packing to cut inode IOPS, check the ~267 KB small-object read-bound crossover, front with CDN, and separate access checks from image blobs. |
| Video storage (YouTube / Netflix) | Emphasize parallel multipart uploads, byte-range `GET`s, and large sequential extents; [Video Streaming](05-video-streaming.md) covers transcoding and playback. |
| Backup & archival store | Emphasize versioning, Object Lock (Compliance mode), separate-account cross-region replicas, and cold-tier restore latency. |
| Data-lake / analytics file store | Emphasize byte-range reads (Parquet/ORC), atomic table publication via conditional `PUT` on a manifest, and compacting tiny files to cut `LIST`/read overhead. |
| File sync (Dropbox) | Store immutable content-addressed blocks in object storage; keep folder hierarchy, sync cursors, and conflict resolution in dedicated sync metadata ([prompt index](../12-curriculum/03-prompt-index.md)). |
| Distributed file system (GFS / HDFS) | Requires real directory trees, atomic rename, append semantics, and explicit file-visibility rules instead of immutable whole-object replacement. |
| Object storage vs database | Use a database for small mutable rows and secondary queries; use object storage for large immutable payloads, keeping in mind cross-store writes are not one transaction ([Storage Families](../04-storage/01-storage-families.md#object-storage)). |

Watch out for Azure's distinction between block blobs (assembled from uploaded blocks) and append blobs (optimized for append-only logs), since append semantics change concurrency and visibility rules.

### 90-second recap and key numbers

The 90-second spoken summary: pack objects into append-only 1 GB extents so every Object Index row stores `(extent_id, offset, length)` instead of physical drive addresses, while a per-cell Raft Extent Map tracks which drives hold each extent. On `PUT`, front ends stream encrypted blocks to three zones before committing one single-key Raft row in the range-partitioned LSM Object Index, enforcing durability before visibility. Once an extent seals, background workers encode it with Reed–Solomon `5+4` (three 200 MB fragments per zone), cutting raw storage by 40% while surviving one full zone outage plus one extra drive failure. Normal reads hit one fragment; degraded reads reconstruct only the requested byte range from five peers. Declustered parallel repair shrinks drive rebuild time from ~30 hours to ~32 minutes, collapsing the `T⁴` vulnerability window, while 30-day scrubbing catches bit rot. Range partitioning powers ordered `LIST` (with single-seek delimiter skipping) and colocates multipart parts under `(bucket_id, key)` for one local Raft commit. Garbage collection enforces a 6-hour commit fence against a 24-hour GC floor, updates index locations via CAS during compaction, and quarantines retired extents for 7 days to match out-of-band index backups.

| Parameter | Value in this design |
| --- | --- |
| Logical inventory & capacity | 1 trillion objects × 1 MB mean = `1 EB` (`2 PB/day` ingest at 500d lifetime) |
| Peak customer traffic | `60K PUT/s` (`60 GB/s`) + `600K GET/s` (`600 GB/s`) = `660 GB/s` across `165` front ends |
| Raw disk & drive count | `1.8 EB` (`112,500` drives) with `5+4` vs `3.0 EB` (`187,500` drives) with 3 copies |
| Drive read load & crossover | `5.3 reads/s` normal; `18.7/s` with 1 zone down; `30,000`-drive read floor (`~267 KB` crossover) |
| Object Index | `500 TB` logical, `1.5 PB` NVMe (3× Raft), `50,000` 10 GB partitions, `300` nodes |
| Extents & cells | `1 billion` 1 GB extents across `20` cells (`15 GB/cell` Extent Map; `80,000` 200 MB frags/drive) |
| `5+4` survival margin | 3 fragments per zone; Zone loss leaves 6, +1 drive loss leaves 5 = 5 needed |
| Parallel repair & scrub | `~32 min` declustered rebuild (`96 TB ÷ 50 GB/s`) vs `~30 h` single spare; `6.2 MB/s` 30-day scrub |
| GC & backup safety fences | `6 h` commit deadline, `24 h` GC floor (`18 h` skew margin), `7-day` quarantine (`~84 PB` at 30% dead) |
| S3 reference limits | ≥3,500 writes/s or 11,000 reads/s per partitioned prefix; 10,000 parts (5 MiB–5 GiB), up to 50 TB |

Pacing a 45-minute interview:

1. **0–5 min:** Align on object size distribution, request rates, zone vs region survival, strong consistency, and ordered `LIST`.
2. **5–12 min:** Derive logical capacity and peak bandwidth, draw the 5-component baseline, and trace `u42/sunset.jpg` through `PUT` and `GET` highlighting durability before visibility.
3. **12–22 min:** Introduce 1 GB extents + Extent Map indirection (solving the 16M-row drive-repair trap), then compare `3 copies`, `10+4`, `6+3`, and `5+4` across three zones and re-check zone-down read IOPS.
4. **22–34 min:** Cover `T⁴` durability + 32-minute declustered repair + scrubbing, then Object Index key design `(bucket_id, key, seq DESC)`, range splits, delimiter `LIST`, and local-Raft multipart completion.
5. **34–45 min:** Deep dive on 6 h/24 h GC safety + 7-day quarantine, hot timestamp keys / linearizable lookup coalescing, one operational failure (zone loss, bad delete, or region failover), plus cost, cells, and team boundaries.

### Check yourself

1. Trace `PUT /pixie-photos/u42/sunset.jpg` (2 MB). When are the bytes durable, when is the photo visible, and what happens if the client times out without a response?
<details><summary>Answer</summary>Bytes are durable once all three zone storage nodes persist them to NVMe journals (step 3), yet the key stays invisible until the Object Index commits the row (step 5). If a crash occurs after step 5, `GET` finds the photo even though the client timed out. An internal front-end commit retry reuses the same `version_id` and hits the 24-hour commit result cache; a fresh client retry generates a new `version_id` and can silently overwrite another write or create a duplicate version unless guarded by conditional headers (`If-None-Match` / `If-Match`) and an operation ID in metadata.</details>

2. Why do both `10+4` and `6+3` fail this design's three-zone durability requirement?
<details><summary>Answer</summary>Across three zones, `10+4` places fragments `(5, 5, 4)`, so losing a 5-fragment zone immediately leaves 9 when 10 are needed. `6+3` places `(3, 3, 3)`, so losing a zone leaves 6 when 6 are needed, giving zero margin for a simultaneous drive failure. `5+4` places `(3, 3, 3)`: losing one zone plus one drive leaves 5 fragments, matching `k = 5`.</details>

3. A 16 TB drive fails. Why does repairing its data require zero updates to the Object Index?
<details><summary>Answer</summary>Object rows store `(extent_id, offset, length)` rather than physical drive addresses. Parallel repair reconstructs each missing 200 MB fragment from five surviving peers and updates only the per-cell Extent Map via an `epoch` CAS. Every object's extent ID and byte offset remain unchanged.</details>

4. Estimate the annual loss probability of one `5+4` extent at `2%` annual drive failure rate and a `24-hour` repair window `T`. Why does that number not prove eleven nines?
<details><summary>Answer</summary>`9 × 0.02 × C(8, 4) × (0.02 × 24 / 8,760)⁴ ≈ 1.1 × 10⁻¹⁶` per extent per year. It assumes independent failures and fixed repair time, ignoring correlated rack/power/firmware outages, silent corruption before encoding, delete bugs, and lost index metadata, all of which dominate real data loss well above `10⁻¹¹`.</details>

5. One availability zone is permanently destroyed. Even if you buy extra drives in the two surviving zones, can `5+4` return to full zone-loss protection?
<details><summary>Answer</summary>No. Rebuilding all nine fragments across two zones forces one zone to hold at least five fragments; losing that zone leaves at most four when five are needed. You must first rebuild one extra fragment per extent within the surviving `0.3 EB` headroom to restore drive-failure margin, and ultimately bring up a third zone or rely on a cross-region replica.</details>

6. Fragment `D3` is slow during a `GET` for `u42/sunset.jpg` (at offset `412 MB`, length `2 MB`). How can the front end serve the photo without waiting for `D3`, and why must this be capped?
<details><summary>Answer</summary>Issue a hedged degraded read for bytes `12–14 MB` across any five surviving peers (such as `D1, D2, D4, D5, P2`), reconstruct the 2 MB slice, verify block auth tags, and return whichever finishes first. Because hedging consumes 5 extra reads and 10 MB of transfer per request, cap it (for example, at 2%) and shed it first whenever drive queues rise.</details>

7. How does `CompleteMultipartUpload` for 5 GB `u42/concert.mp4` avoid cross-partition distributed transactions and GC races?
<details><summary>Answer</summary>Open upload `up9` and all 50 part rows share the `(b42, u42/concert.mp4)` sort-key prefix inside the same Object Index partition. One local Raft transaction validates the parts, inserts the visible object row (`seq=88`), marks `up9` completed (caching its result for 7 days), and deletes all 50 part rows, transferring byte references atomically so GC never observes live parts as unreferenced. For 10,000-part objects, part locations live in an immutable manifest extent written prior to commit.</details>

8. In `LIST prefix=u42/ delimiter=/`, what happens upon reading `u42/trips/2025/beach.jpg`?
<details><summary>Answer</summary>The scanner records `u42/trips/` in `CommonPrefixes` and immediately seeks to `u42/trips0` (ASCII `48`, right after `'/'` at `47`), skipping the entire nested subtree in one seek. Continuation tokens store the last emitted key or prefix; each page is strongly consistent, while multi-page lists are not one point-in-time snapshot.</details>

9. Keys beginning with ISO timestamps overload the rightmost index partition. Why does splitting that partition fail to solve the bottleneck?
<details><summary>Answer</summary>Every newly arriving timestamp still sorts after the split point, sending 100% of writes to the new rightmost child while the left child drops to 0%. Prepend a short hash prefix (trading parallel merged `LIST`s across prefixes) and pre-split before ramping traffic, or switch to random keys if time-ordered `LIST` is unnecessary.</details>

10. A Bloom filter in front of the Object Index refreshes asynchronously every few seconds. What bug does it introduce?
<details><summary>Answer</summary>A `GET` arriving right after a successful `PUT` hits the stale filter, gets told the key is absent, and wrongly returns `404`, violating strong consistency. Keep Bloom filters inside the LSM tree covering immutable SSTables only, and always check the live memtable and confirmed Raft leader.</details>

11. Lookup `L1` starts before a `PUT` commits `v2`; `GET2` arrives after the `PUT` returns `200` while `L1` is still in flight. Can `GET2` share `L1`'s response?
<details><summary>Answer</summary>No. `L1` may return `v1`, which is stale relative to `GET2`. `GET2` must wait for a fresh lookup `L2` initiated after `GET2` arrived; other concurrent `GET`s arriving before `L2` starts may share `L2`.</details>

12. Garbage collection finds unreferenced bytes in a sealed extent. How does the store prove no in-flight `PUT` can ever commit a reference to them?
<details><summary>Answer</summary>The Object Index rejects any commit arriving more than 6 hours after the record's signed storage-node write timestamp, while GC waits at least 24 hours. The 18-hour margin absorbs clock skew, so an unreferenced record past 24 hours can never gain a new reference. Server-side copies and compaction write fresh bytes; multipart completion transfers existing references atomically.</details>

13. A compaction worker copies live object `v1` from `x7031` to `x9120`, and a concurrent `DELETE` removes `v1` before compaction updates the index. What prevents `v1` from reappearing?
<details><summary>Answer</summary>Compaction updates `v1`'s location using a conditional commit on the Object Index leader (`only if v1 still exists and still points to x7031`). Because `DELETE` already removed the row, the conditional commit fails inside the Raft transaction and the copied bytes in `x9120` become harmless garbage reclaimed later.</details>

14. A buggy lifecycle rule permanently deletes customer versions. Why is restoring yesterday's index backup insufficient by itself?
<details><summary>Answer</summary>Restoring index rows only works if the referenced extent bytes still exist on disk (including manifest records). Matching a 7-day extent quarantine to 7-day out-of-band index backups keeps those bytes intact; after restoring the backup, replay post-backup committed changes and legally required deletes before serving traffic.</details>

15. Region A dies with unreplicated events still in its outbox. What happens during failover to Region B?
<details><summary>Answer</summary>Unreplicated objects are unavailable (or permanently lost if Region A never recovers); RPO equals the age of the oldest uncopied event. Region B waits for Region A's 3-region consensus write lease to expire plus a clock-skew margin before accepting writes to prevent split-brain, and operators reconcile versions before any eventual failback.</details>

16. Keep `1 trillion` objects and `600K peak GET/s`, but shrink average object size from `1 MB` to `64 KB`. What changes?
<details><summary>Answer</summary>Logical data shrinks to `64 PB` (`115.2 PB` raw under `5+4`), which fits on only `7,200` drives (`115.2 PB / 16 TB`). Yet during a zone outage, `400K × 1 + 200K × 5 = 1.4M drive reads/s` at `70 reads/s` per drive still requires `20,000` surviving drives (`30,000` installed across 3 zones). Random disk reads now size the fleet (crossover occurs at `~267 KB` per object).</details>

### Mistakes that cost points

- Putting physical drive addresses directly inside every object's index row.
- Claiming `10+4` survives a three-zone availability zone failure without counting fragments per zone.
- Citing independent drive-failure math (`10⁻¹⁶`) as proof of eleven-nines durability while ignoring correlated outages, bit rot, and delete bugs.
- Committing an object's index row before its bytes are durable across zones.
- Placing an asynchronous Bloom filter or negative cache in front of a strongly consistent index.
- Routing presigned uploads directly to storage nodes instead of through stateless front ends.
- Expecting partition splits to relieve hot monotonic timestamp keys.
- Reclaiming unreferenced bytes without an upload commit fence (`6 h` vs `24 h`) or deleting extents before index backups expire (`7-day` quarantine).
- Launching full bulk repairs immediately when a whole zone drops off the network.
- Treating asynchronous cross-region replication as zero RPO, or failing over by DNS alone without a consensus write lease.

---

## 14. Related notes and references

- [Back-of-the-Envelope Estimation](../00-estimation/01-back-of-the-envelope-estimation.md) and [Number Sense for Scale](../00-estimation/02-number-sense-for-scale.md)
- [Storage Families](../04-storage/01-storage-families.md#object-storage) for choosing object storage and publishing objects safely alongside database rows
- [Write-Ahead Logging](../04-storage/02-write-ahead-logging.md), [LSM Trees](../04-storage/04-lsm-trees.md), and [Bloom Filters](../09-specialized-structures/01-bloom-filters.md)
- [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md) and [Multi-Region and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md)
- [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md) and [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md)
- [Pre-Signed URLs](../02-identity-and-access/08-presigned-urls.md), [Distributed Rate Limiter](01-distributed-rate-limiter.md), and [Video Streaming](05-video-streaming.md)
- [Kafka Topics, Partitions, and the Log](../14-kafka/01-topics-partitions-and-the-log.md)
- Curriculum context: section 7.1 in [Design Problem Patterns](../12-curriculum/04-problem-patterns.md) and [Prompt Index](../12-curriculum/03-prompt-index.md)
- Andy Warfield, [Building and Operating a Pretty Big Storage System Called S3](https://www.allthingsdistributed.com/2023/07/building-and-operating-a-pretty-big-storage-system.html) (2023)
- Werner Vogels, [Diving Deep on S3 Consistency](https://www.allthingsdistributed.com/2021/04/s3-strong-consistency.html) (2021)
- Calder et al., [Windows Azure Storage](https://sigops.org/s/conferences/sosp/2011/current/2011-Cascais/printable/11-calder.pdf) (SOSP 2011), and Huang et al., [Erasure Coding in Windows Azure Storage](https://www.usenix.org/system/files/conference/atc12/atc12-final181_0.pdf) (USENIX ATC 2012)
- Beaver et al., [Finding a Needle in Haystack](https://www.usenix.org/legacy/event/osdi10/tech/full_papers/Beaver.pdf) (OSDI 2010), and Muralidhar et al., [f4: Facebook's Warm BLOB Storage System](https://www.usenix.org/conference/osdi14/technical-sessions/presentation/muralidhar) (OSDI 2014)
- Ford et al., [Availability in Globally Distributed Storage Systems](https://research.google/pubs/availability-in-globally-distributed-storage-systems/) (OSDI 2010), and Cidon et al., [Copysets](https://www.usenix.org/conference/atc13/technical-sessions/presentation/cidon) (USENIX ATC 2013)
- Backblaze, [Cloud Storage Durability](https://www.backblaze.com/blog/cloud-storage-durability/) and [Drive Stats](https://www.backblaze.com/cloud-storage/resources/hard-drive-test-data)
