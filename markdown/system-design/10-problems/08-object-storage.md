# Object Storage (S3)

Pixie, a photo-sharing app, uploads a 2 MB photo with `PUT /pixie-photos/u42/sunset.jpg`. The bucket is `pixie-photos` and the key is `u42/sunset.jpg`. This note designs the service that answers that request. It runs in one region with three **availability zones**, called zones below. Each zone has its own buildings, power and network.

![The index row for u42/sunset.jpg points to extent x7031 at offset 412 MB. The extent map lists nine fragments of x7031 on nine drives, three in each zone. Offset 412 MB is 12 MB into fragment D3 in zone c.](assets/object-storage/01-one-photo.svg)

The store uses three kinds of data to find the photo:

1. The **index** has a row for each version of an object. The row holds its size, checksum and location: extent `x7031`, offset 412 MB, length 2 MB.
2. An **extent** is a 1 GB append-only file that holds the bytes of many objects. Once it's full, the store **seals** it, and its contents never change again.
3. The **extent map** lists the drives that hold each extent.

After sealing x7031, the store splits it into five 200 MB pieces and calculates four more (section 10). These nine **fragments** sit on nine racks, three in each zone, and any five of them can rebuild the extent. Offset 412 MB falls in the third piece, D3, so a normal read of the photo takes one read from one drive.

When that drive fails, the store rebuilds D3 on another drive and updates the extent map entry for x7031. About 1,000 objects share the extent, and none of their index rows change.

---

## 1. The trap, the invariant, and the recognition signal

### The trap

A common first answer saves each object as a file on three servers and keeps the servers' addresses in a database row. It has five problems:

- A file per object makes small reads expensive. Before Haystack, Facebook's photo store typically needed three disk operations per photo, because the file system read its own metadata first. Haystack packed photos into large files and needed at most one.
- Drive addresses in object rows make repair expensive. A drive holds about 16 TB, or 16 million objects of 1 MB, so one failed drive means 16 million row updates.
- Three full copies need 3 EB of drives for 1 EB of data. The code in this design needs 1.8 EB.
- "Three copies" doesn't give you a durability figure. With a one-day repair window, the model in section 11 gives three copies 9.7 nines, short of the target of eleven.
- A trillion rows don't fit in one database. Because users list keys in order, the index also has to be split by key range, which creates hot ranges (section 13).

### The invariant

When a PUT returns success, the bytes are on drives in three zones, and a majority of the index replicas hold the row that points to them. Every later read returns that version or a newer state of the key. Background jobs never delete bytes that a row points to now or could point to later. During a zone outage, new bytes may use three racks in the two remaining zones, as section 18 explains.

The design follows three rules:

1. A PUT stores the bytes first, then makes them visible with one index commit (section 9).
2. Committed bytes never change. Overwrites, repair, compaction and moves between storage classes write new bytes, then update one record to point to them.
3. Only the index can say whether a key exists. A cache or filter that falls behind could report a new object as missing (section 7).

### The recognition signal

The prompt is about storing large numbers of files under keys, with very high durability at a low cost per GB. Clients replace whole objects and don't edit bytes inside them. Phrases such as "design S3", "blob store" and "storage for photos and backups" point here.

| If the prompt is mainly about | Use |
| --- | --- |
| Transcoding and streaming video to viewers | [Video streaming](05-video-streaming.md), which keeps its files in this store |
| Syncing folders across devices and handling conflicting edits | File sync, B9 in the [prompt index](../12-curriculum/03-prompt-index.md), which keeps its blocks in this store |
| Large files in directories with append and rename | A distributed file system such as GFS or HDFS (section 21) |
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
- A CDN. The store is the origin for one (section 13).
- Block storage, with small writes to the middle of a volume.
- Transactions across keys. Each commit covers one key, so it stays in one index partition. Customers who need to publish several objects together can write them first, then publish a manifest with one conditional PUT.
- Writes that wait for another region. Cross-region replication is asynchronous (section 17).
- The identity service, key management service (KMS) and billing system. This design calls them.
- Search inside objects. An indexing service can use change events.

---

## 3. Clarifying questions (S5)

Ask three or four, then commit to a design.

| Question | What the answer changes |
| --- | --- |
| What's the average object size, and how varied are the sizes? | The fleet size can depend on capacity or on reads per second. With this note's traffic, reads decide below an average of about 270 KB (section 4). |
| Must data survive the loss of a zone? Of a region? | Surviving a zone plus one more drive needs 5+4 or a similar code. Surviving a region needs a copy in another region. |
| Must reads and lists be strongly consistent? | If so, every lookup goes through the index leader, and caches can't decide whether a key exists. |
| How do clients name and list keys? | Ordered lists need range partitions. Keys that start with a time send all new writes to one range. |
| How often are objects read after their first month? | This decides the storage classes, and whether retrieval fees cancel out the savings. |
| Do any objects have legal retention rules? | Object Lock needs checks on every version delete, and even administrators can't bypass its strictest mode. |
| How much recent data can we lose if a region fails? | Asynchronous replication can lose whatever hasn't been copied yet. Losing nothing means waiting for a second region on every write. |

This note assumes 1 trillion objects averaging 1 MB, three zones, strong consistency, versioning as an option for each bucket, and asynchronous replication to a second region.

---

## 4. Sizing

```text
Objects   1 trillion × 1 MB               = 1 EB of customer data
Writes    20K PUT/s average, 60K/s peak   = 20 GB/s average, 60 GB/s peak
Reads     200K GET/s average, 600K/s peak = 200 GB/s average, 600 GB/s peak
Drives    20 TB hard drives, 80% full     = 16 TB used, about 100 random reads/s each
```

Writes add about 1.7 billion objects and 1.7 PB a day before deletes. All sizes are decimal. In 2023, an S3 engineer put a hard drive's limit at [about 120 random operations a second](https://www.allthingsdistributed.com/2023/07/building-and-operating-a-pretty-big-storage-system.html), so 100 leaves some room.

### Bytes and drives

```text
3 copies   3.0 × 1 EB = 3.0 EB   / 16 TB = 187,500 drives
5+4 code   1.8 × 1 EB = 1.8 EB   / 16 TB = 112,500 drives
```

The code saves 75,000 drives. New data is kept as three copies for up to a day before it's encoded. That's 1.7 PB × 3 = 5.2 PB, or about 0.3% of the raw storage.

### Reads per drive

Assume each GET needs one drive read when all fragments are available. If a zone is down, about a third of reads need a missing fragment. Each of those reads five other fragments instead (section 10):

```text
All zones up    600K reads/s / 112,500 drives              = 5.3 reads/s per drive
One zone down   600K × (2/3 × 1 + 1/3 × 5)                 = 1.4M reads/s
                1.4M reads/s / 75,000 drives               = 18.7 reads/s per drive
```

To keep drives at 70% of their limit with a zone down, the store needs 1.4M / 70 = 20,000 surviving drives, or 30,000 in total. It already needs 112,500 for capacity, so capacity decides the fleet size.

Smaller objects can change that. With the same number of objects and requests but an average size of 64 KB, customer data is 64 PB. Its 115 PB of raw storage fits on 7,200 drives, but reads still need 30,000. Both limits need the same number of drives at about 270 KB. Below that, packing objects doesn't help with reads, because each read still uses a drive. You'd need more drives, a cache or an NVMe tier.

These are averages. Popular objects can overload a few drives while the rest are mostly idle (section 13). Measure real traffic too, since large reads and background work also take drive time.

### The index

```text
Row          about 500 bytes: key, version, checksums, metadata, encrypted data key, location
One copy     1 trillion × 500 bytes     = 500 TB
3 replicas   500 TB × 3                 = 1.5 PB of NVMe
Partitions   500 TB / 10 GB             = 50,000
Nodes        1.5 PB / 5 TB per node     = 300
Extent map   1 billion extents × 300 B  = 300 GB per copy
```

Old versions also have rows. If half the objects each have one old version, the index grows by 50%. Leave extra space for the LSM tree's temporary files too.

The peak of 60,000 commits a second averages just over one per partition. Storage size sets the number of index nodes, while hot ranges limit throughput.

### Front-end bandwidth

Peak traffic between clients and front ends is 600 + 60 = 660 GB/s. At 6 GB/s per server, about half of a 100 Gb/s link in each direction, that takes 110 servers. To handle the same load without one zone, run 165. Also measure CPU use for TLS, checksums and encryption.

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
| PUT, including parts | 20K/s | three storage nodes → index leader | three durable appends, then one commit |
| HEAD | 50K/s (assumed) | index leader | one index read |
| DELETE | 10K/s (assumed) | index leader | one commit; the space is reclaimed later |
| LIST | 2K/s (assumed) | one or more index partitions | rows scanned can greatly exceed keys returned |
| Scrubbing and repair | continuous | storage nodes | about 6 MB/s of scrub reads per drive |
| Lifecycle scan | daily | index followers | 500 TB read a day, or about 19 MB/s per index node |

GETs set most of the latency and bandwidth needs. Capacity sets the number of drives in this example, and the number of rows sets the size of the index.

---

## 6. Source of truth

The store can't rebuild these from another live system:

```text
IndexRow      bucket_id, key, seq → version_id, kind, size, checksum, etag, metadata,
                                    storage_class, wrapped_data_key, retention, locations[]
Upload, Part  bucket_id, key, upload_id[, part] → state, or location + size + checksum
Bucket        name → bucket_id, owner, policy, versioning, default encryption, lifecycle rules
ExtentEntry   extent_id → state, length, code, replica or fragment locations, epoch
Extent bytes  object, part and manifest records stored as replicas or fragments
```

Each one answers a different question:

| Data | What it decides | If it's lost |
| --- | --- | --- |
| Object rows | which versions exist, which is current, and where their bytes are | Those objects can't be found by key. Restore the partition from backup (section 11). |
| Upload and part rows | which uploaded parts still exist | Unfinished uploads can't be completed. |
| Bucket records | who owns the bucket and which rules apply | Access must stop until the rules are restored. |
| Extent map entries | which replicas or fragments are current | Storage nodes can report what they hold, and their recorded epochs help the placement service rebuild the entry. Rebuilding a whole cell's map is slow, so it also needs replicas and backups. |
| Extent bytes | the object's contents | Data is lost if neither a copy nor enough fragments remain in any region. |

Every record in an extent starts with a header holding its bucket, key, version or part, length and checksum. Compaction uses it to find the matching index row (section 14). Headers can help recover bytes, but they can't rebuild the full index because they don't record later deletes, the order of commits or changes to metadata. They also contain customer key names, so the store encrypts them with its own key.

---

## 7. Derived views

These can be rebuilt from the index and the extents:

- The **data cache** stores blocks by version ID and block number. A version's contents never change, so a cached block can't become outdated. Each GET still reads the current row and checks access before using the cache.
- **Live-byte counts** show how much of each extent is still in use. The daily index scan calculates them, and compaction uses them only to choose which extents to check.
- **Inventory and usage reports** come from the same scan. Billing also uses request logs.
- **Change events** drive notifications and replication. Each index partition saves an event in the same transaction as the object change. Delivery can repeat an event, so consumers use the version ID or the key's `seq` to remove duplicates and handle changes in order.

The replica in another region is copied by that event stream. It can be rebuilt while the source is healthy, but once the source region is gone, the replica may be the only remaining copy (section 17).

> [!CAUTION]
> Don't put an asynchronously updated Bloom filter or a "not found" cache in front of the index. Suppose a GET for a new key arrives just after its PUT succeeds. If the filter doesn't have the key yet, it says the key is absent, and the store incorrectly returns 404. A [Bloom filter](../09-specialized-structures/01-bloom-filters.md) has no false negatives only for keys that have already been added to it. Keep the filters inside the [LSM tree](../04-storage/04-lsm-trees.md#5-skipping-files-with-bloom-filters). Each one covers an SSTable that never changes, so it can't be out of date, and reads also check the memtable.

S3 had a similar problem. Before December 2020, writes could update one part of its metadata cache while reads used another. It kept the cache but changed how metadata updates are replicated, so it can determine the order of changes to each object. It also added a **witness**, which is notified of every change, so a read can [check whether its cached entry is out of date](https://www.allthingsdistributed.com/2021/04/s3-strong-consistency.html). If it is, S3 reads the entry from the persistence layer. This design reads from the index leader, which keeps popular rows in memory.

---

## 8. Key design

### Object rows and versions

The primary key is `(bucket_id, key, seq)`. Within each key, `seq` is sorted from highest to lowest, so the newest row comes first. `bucket_id` is random so that new buckets don't all end up in the same part of the index.

Each partition has a counter. Its leader gives every new version the next number when it commits, so for any one key, a higher `seq` was committed later. When a partition splits, both halves continue from the old counter. If two partitions merge, the new one continues from the higher counter. A key's numbers therefore keep increasing even if all its versions are deleted, and the store doesn't need to keep a counter for each key. Clients see a random version ID instead.

In a versioned bucket, two PUTs and a DELETE of `u42/sunset.jpg` leave three rows:

![A PUT creates v1, a second PUT creates v2, and a DELETE adds delete marker v3. GET then returns 404. Deleting v3 by its version ID removes the marker, so GET returns v2.](assets/object-storage/02-versions.svg)

The DELETE adds a **delete marker**, v3. A GET finds it first and returns 404, but `?versionId=v2` still returns the second photo. Deleting v3 by its version ID makes v2 current again. Deleting v2 by its ID permanently removes that row, and its bytes are reclaimed later. [S3 works the same way](https://docs.aws.amazon.com/AmazonS3/latest/userguide/DeleteMarker.html).

In a bucket without versioning, a PUT adds the new row and removes the old one in the same transaction. A DELETE removes the row. Since the current version is always the first row, there's no separate pointer to update.

### Range partitions

The index is split into 50,000 ranges of `(bucket_id, key)`. Each range is about 10 GB and has three replicas, one per zone, which use [Raft](../06-consistency/05-consensus-leases-and-fencing.md#7-raft) to agree on the order of changes. Each replica stores its data in an LSM tree on NVMe.

Keeping keys in order lets a LIST read nearby rows. Hashing the full key would spread a prefix across all partitions, so each page would have to query them all and merge the results. It would spread writes more evenly, though. S3 directory buckets, used by S3 Express One Zone, [return LIST results in no particular order](https://docs.aws.amazon.com/AmazonS3/latest/userguide/directory-buckets-overview.html).

Front ends cache a map from key ranges to partitions. Each partition checks that a key belongs to it and that the request uses the current range version. If not, it rejects the request, and the front end refreshes its map. A partition can split only between keys, so all rows for one key stay together. That also means one key with millions of versions can't be split. S3 recommends [fewer than 100,000 versions per object](https://docs.aws.amazon.com/AmazonS3/latest/userguide/troubleshooting-versioning.html).

### Listing with a delimiter

Keys don't have real folders. A slash is just another character. Pixie can still show the contents of `u42/` like a folder:

```http
GET /pixie-photos?list-type=2&prefix=u42/&delimiter=/
```

![A list of u42/ returns avatar.png, concert.mp4 and sunset.jpg. At the first key under u42/trips/, it records that prefix and seeks to u42/trips0, which skips the remaining keys under u42/trips/. The next key starts with u43/, so the scan stops.](assets/object-storage/03-list-delimiter.svg)

1. The scan seeks to `u42/` and returns `avatar.png`, `concert.mp4` and `sunset.jpg`.
2. `u42/trips/2025/beach.jpg` has another slash after the requested prefix. The scan adds `u42/trips/` to `CommonPrefixes`, then skips everything else in that group.
3. To skip it, the scan seeks to `u42/trips0`, because `0` comes right after `/` in ASCII. Even if the group had a million photos, one seek could skip them all. It may take more if the group crosses partitions.
4. The next key starts with `u43/`, so the scan stops.

For each key, the scan checks the newest row and leaves out the key if that row is a delete marker. It then seeks past the key's older versions. If many keys have delete markers, a LIST still has to check each one, even when it returns few results (section 18).

Each page can have up to 1,000 results, counting both keys and common prefixes. A **continuation token** stores the last key or common prefix returned so the next page knows where to resume. If a page crosses partitions, the front end reads them in order and checks that their ranges haven't changed or left a gap. Every key committed before a page request began is included if it belongs on that page. Different pages can show different points in time, so the full list isn't a snapshot. A new key that sorts before the token won't appear on later pages.

At 50 ms per page, listing 1 billion keys one page at a time takes about 14 hours. Clients can list different prefixes in parallel, or use a daily inventory report for jobs that don't need current results.

### Upload and part rows

Multipart uploads use these keys:

```text
Upload   (bucket_id, key, upload_id)
Part     (bucket_id, key, upload_id, part_number)
```

Both tables use the same `(bucket_id, key)` ranges as object rows. The object, upload and part rows for a key are therefore always in the same partition, so completing an upload needs one local transaction (section 12).

### Extent IDs and the extent map

Extents are grouped into **cells**. With 20 cells, each has about 5,600 drives across all three zones and its own **placement service**, which manages its part of the extent map. An extent ID includes its cell number. Having separate services and deployments limits how much a placement bug can affect. Front ends can write to another cell if one isn't healthy, but existing extents still depend on their own cell.

```text
x7031 → cell 7, encoded, 1 GB, 5+4, epoch 5
        zone a: D1, D4, P2    zone b: D2, D5, P3    zone c: D3, P1, P4
        one drive address for each fragment
```

Each change to a map entry increases its **epoch**. Sealed bytes don't change, so a front end can use an older cached entry if its drive still has the requested copy. Storage nodes check the extent and fragment IDs. If a fragment has moved, the read fails and the front end refreshes its entry.

Open extents need a stricter check. The placement service gives the storage node that assigns append offsets, called the **primary**, a lease and an epoch. Every replica rejects appends with an old epoch, so an old primary can't add records after a new one takes over. [Leases and fencing](../06-consistency/05-consensus-leases-and-fencing.md#13-fencing-tokens) explain why the replicas have to check this themselves.

### Technology choices

| Component | What it needs | Choice | Alternative |
| --- | --- | --- | --- |
| Object index | 1.5 PB, ordered scans, transactions within a key, strong reads, online splits | A range-partitioned key-value store using Raft and LSM trees | FoundationDB or Spanner, after testing scale, latency and cost |
| Extent map | 300 GB per copy, strong updates, cached reads | Separate Raft-backed databases in each cell | A shared database, with a larger failure domain |
| Extents | cheap capacity and large sequential writes | Hard drives with an NVMe journal | SSDs for workloads limited by reads per second |
| Data cache | fast repeated reads of unchanged blocks | Memory and local NVMe on the front ends | A shared cache service |
| Change events | no missed changes, ability to replay | A durable log in each index partition, copied to [Kafka](../14-kafka/01-topics-partitions-and-the-log.md) | Read each partition's log directly |
| Bucket settings | unique names and consistent updates | A small replicated database, with cached copies that expire | The same database engine as the index, run separately |

The object store can't rely on itself to start. Keep the live index and extent map on their own drives. Store backups separately, so the store can start and restore an index without needing that same index to find the backup.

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
3. All three nodes save the record, usually in an NVMe journal, before confirming the write. They can copy it from the journal to a hard drive later. If a node restarts first, it replays the journal.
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

For that last case, the partition saves the result of each commit under its version ID, in the same transaction, for at least 24 hours. Commits are allowed for only six hours after the bytes are written (section 14). If another PUT has since replaced the object, the retry still gets its original result and doesn't add the old version again.

### Retrying a PUT after a timeout

A client may not know whether its first PUT worked. Its retry goes through a new front-end request and gets a new version ID, so it isn't the same as retrying an internal commit:

| PUT | What a retry can do |
| --- | --- |
| Bucket without versioning | Write the same contents again. If another client changed the object in between, the retry overwrites that change. |
| Versioned bucket | Add another version with the same contents. |
| `If-None-Match: *` | Return 412 if the first attempt created the object. |
| `If-Match: <old ETag>` | Return 412 if the first attempt, or another client, changed the object. |

To tell what happened, save a random operation ID in the object's metadata and make the PUT conditional. If the retry gets 412, use HEAD to read the ID. If it matches, the first attempt worked. If it doesn't, another client's write is current, but the first attempt may have worked before it. To know for sure, keep a separate record of each operation. [Idempotency tokens](../06-consistency/04-idempotency-tokens.md) explain the details.

### Concurrent and conditional writes

When two clients write to the same key, the leader commits one first. In this design, the second commit becomes the current version. S3 instead says that for simultaneous PUTs, the request with the [latest timestamp wins](https://docs.aws.amazon.com/AmazonS3/latest/userguide/Welcome.html#ConsistencyModel). A read sees one complete version, never a mixture.

`If-None-Match: *` creates an object only if the key has no current object. `If-Match` replaces it only if its ETag still matches. The leader checks the condition and commits the new row in the same transaction. Suppose two clients both read ETag `e1` and then try to replace the object using `If-Match: e1`. The first succeeds and changes the ETag to `e2`, so the second gets 412. Without the condition, the second write could silently erase the first.

S3 supports [both conditions](https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes.html). It can also return 409 when another request happens at the same time. For a PutObject, read the object again, confirm the write is still needed, and retry. For a failed multipart completion, S3 may require a new upload.

### Following a GET

1. The front end verifies the signature and checks access, then asks the key's index leader for the newest row. If there isn't one, or it's a delete marker, it returns 404. S3 returns 403 if the caller isn't allowed to list the bucket, so they can't find out which keys exist.
2. The front end checks any access rules that depend on the object, such as its tags. It then finds x7031 in its cached extent map.
3. x7031 has been encoded, and D3 holds bytes 400 to 600 MB of the original extent. The photo starts at offset 412 MB, so it's 12 MB into D3.
4. The storage node reads 2 MB and checks the block checksums. The front end decrypts the blocks, verifies them and streams the result.

Before replying, a leader must confirm that another leader hasn't replaced it. It can check with a majority for each read, or use a lease with safe limits on clock error. A replica that just assumes it's the leader could [return old data](../06-consistency/05-consensus-leases-and-fencing.md#stale-reads-from-a-partitioned-leader).

For a range request, the front end reads only the blocks it needs. It encrypts each block separately, so it can verify a range without reading the rest of the object. This doesn't verify the checksum for the whole object. If an object spans multiple extents, the front end reads them in order and starts fetching the next one early. If compaction moves the object while it's being read, the old extent stays available for seven days. After that, the front end looks up the same version ID again and continues from the next byte, provided that version still exists.

These are planning targets for the server work at p50, with no queues:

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

Keeping three full copies would need 75,000 more drives than this design. **Erasure coding** stores extra calculated data that can rebuild missing pieces, so it needs less space than full copies.

### Rebuilding lost values

Suppose you have two numbers and calculate two more:

```text
Data:    a = 3, b = 5
Parity:  p = a + b = 8
         q = a + 2b = 13

If a and b are lost:
         b = q - p = 5
         a = p - b = 3
```

Any two of the four values can recover the others. **Reed-Solomon** coding uses the same idea with `k` data fragments and `m` **parity fragments**, the ones it calculates. Any `k` of the `n = k + m` fragments can rebuild the data. It uses finite-field arithmetic on bytes so the results fit in fixed-size values and don't have rounding errors.

Each byte in a parity fragment depends only on the bytes at the same position in the data fragments. To recover bytes 12 to 14 MB of one fragment, you only need that range from `k` others. Facebook's [f4](https://www.usenix.org/system/files/conference/osdi14/osdi14-paper-muralidhar.pdf) uses the same approach to rebuild part of a block.

### Encoding a sealed extent

![Sealed extent x7031 is split into data fragments D1 to D5, each 200 MB. Four parity fragments, P1 to P4, are calculated from them. Zone a stores D1, D4 and P2, zone b stores D2, D5 and P3, and zone c stores D3, P1 and P4. The photo is in D3.](assets/object-storage/06-encode-extent.svg)

This design uses **5+4** coding: five data fragments and four parity fragments. To encode x7031, a worker:

1. Reads a sealed replica and verifies its checksums.
2. Splits it into D1 to D5, each 200 MB, and calculates P1 to P4.
3. Saves the nine fragments on drives in nine racks, with three racks in each zone. It confirms that all nine are stored durably.
4. Reads them back and checks that they can rebuild the extent.
5. Updates the extent map from sealed replicas at epoch 4 to 5+4 fragments at epoch 5, but only if the entry is still at epoch 4. If it has changed, the worker doesn't publish its fragments.
6. Keeps the replicas for another hour, then removes them. If a read still uses an old map entry after that, it refreshes the entry and retries.

Each data fragment is one continuous section of the extent. D1 holds bytes 0 to 200 MB, D2 holds 200 to 400 MB and D3 holds 400 to 600 MB. The photo at offset 412 MB is 12 MB into D3, so a normal read doesn't need any decoding. Records average 1 MB, so only about 0.5% cross into another fragment and need a second drive read. The index still points to x7031 at 412 MB, so it doesn't change.

### Choosing a code for three zones

Suppose `n` fragments are divided evenly across three zones. If one zone is lost, two-thirds of the fragments remain. To rebuild the data even if one more fragment is lost, at least `k + 1` must remain:

```text
2n/3 ≥ k + 1
m ≥ n/3 + 1        because k = n - m
```

![After losing zone c, 10+4 can have only 9 of the 10 fragments it needs. 6+3 has 6 of the 6 it needs, with none to spare. 5+4 has 6 and needs 5, so it can lose one more.](assets/object-storage/07-zone-loss.svg)

| Code | Storage used | Fragments per zone | Worst result after losing a zone |
| --- | ---: | --- | --- |
| 3 copies | 3.0× | 1, 1, 1 | 2 copies remain, so 1 more can fail |
| 10+4 | 1.4× | 5, 5, 4 | 9 fragments remain, but 10 are needed |
| 6+3 | 1.5× | 3, 3, 3 | 6 remain and 6 are needed, so none can fail |
| **5+4** | **1.8×** | **3, 3, 3** | **6 remain and 5 are needed, so 1 can fail** |
| 7+5 | 1.71× | 4, 4, 4 | 8 remain and 7 are needed, so 1 can fail |
| 11+7 | 1.64× | 6, 6, 6 | 12 remain and 11 are needed, so 1 can fail |

10+4 survives any four failures, but a zone can hold five fragments. 6+3 survives one zone going down, but not another drive failure at the same time. 5+4 meets the requirement with nine fragments. Wider codes take less space, but they read more fragments to recover data and need more separate racks. Choose one after measuring these costs.

AWS says S3 Standard is designed to withstand [the loss of a zone](https://docs.aws.amazon.com/AmazonS3/latest/userguide/DataDurability.html), but that page doesn't say how it encodes data. A [third-party article](https://bigdata.2minutestreaming.com/p/how-aws-s3-scales-with-tens-of-millions-of-hard-drives) says the S3 team described a 5-of-9 code. Treat that as background. This design uses 5+4 because it meets the requirements above.

### Reading when a fragment is missing

![Normally, the front end reads 2 MB of D3 in zone c. When zone c is down, it reads the same 12 to 14 MB range from D1, D2, D4, D5 and P2, then rebuilds that range of D3. P3 is available if another read fails.](assets/object-storage/08-degraded-read.svg)

If zone c is down, D3, P1 and P4 are unavailable. The front end reads bytes 12 to 14 MB from D1, D2, D4, D5 and P2, then uses them to rebuild that range of D3. This is called a **degraded read**. It reads 10 MB from five drives instead of 2 MB from one. If one of those five reads fails, P3 can replace it. The photo stays available, but reads need more drive time and network traffic. The front end verifies the rebuilt blocks before sending them.

The front end can also use a degraded read when D3 is available but slow. If D3 hasn't replied within its p95 response time, for example, the front end starts reading from five other fragments and uses whichever result arrives first. Starting a second read to avoid waiting on a slow one is called a **hedged read**. Each one adds five reads, so allow it for only a small share of requests, such as 2%. Stop hedging when many drives are busy, because the extra reads would make things worse. Reading more than one copy at once can also cut tail latency for new data that still has three replicas.

### Reducing the cost of repair

To rebuild one lost 200 MB fragment, 5+4 reads five fragments, or 1 GB. A 12+4 Reed-Solomon code reads 12. Azure's **Local Reconstruction Code (LRC)**, written 12+2+2, divides its 12 data fragments into two groups of six. Each group has its own **local parity** fragment, and there are two **global parity** fragments for the full set. Rebuilding one data fragment reads the other five in its group and their local parity, or six in total. Both codes use 1.33× storage. Azure's LRC can recover any three failures, and some combinations of four. A 12+4 code can recover any four, so LRC tolerates fewer failures to make common repairs cheaper. [Azure's paper](https://www.usenix.org/system/files/conference/atc12/atc12-final181_0.pdf) explains the design.

A 12+2+2 extent has 16 fragments, so spreading them across three zones puts at least six in one of them. Losing that zone leaves too few fragments to recover the data. Azure's paper describes using this code within a storage cluster. To survive a zone failure, use another copy elsewhere or a different code. f4 uses 10+4 within a data center. To survive losing the whole data center, f4 also stores an XOR of pairs of blocks in a third data center. With that, each logical byte uses 2.1 bytes of storage.

### Encoding during the write

This design writes three replicas first, then encodes them later. Encoding the data as it arrives can be better for large objects:

| | Replicate, then encode | Encode during the write |
| --- | --- | --- |
| Data written to drives | 3× for the replicas + 1.8× for fragments = 4.8×, plus a full read; journal writes add more | 1.8×, plus any journal writes |
| What a PUT waits for | three durable replicas and a commit | nine durable fragments and a commit |
| Small objects | packed into an extent before encoding | nine small writes unless objects from several requests are combined |
| Reads of new data | any of three full copies | usually one data fragment, or five to rebuild it |
| Where it fits | small objects and new data | large objects, where fewer writes matter more |

Start with three replicas for every object, then encode large ones during the write if testing shows it helps. For example, the front end can collect 40 MB, split it into five 8 MB data blocks and calculate four 8 MB parity blocks. It saves all nine, records each 40 MB stripe's layout, and commits the object only after every stripe is durable. The extent map needs this layout as well, since x7031's simple offset calculation doesn't work here.

---

## 11. Durability

Losing one drive rarely loses any data. The risk is that enough other drives holding the same extent fail before the first one's data is repaired.

### Estimating data loss

![A drive failure starts a repair window for a 5+4 extent. Its eight other drives are still working. If four of them fail before the first fragment is repaired, only four fragments are left and the data is lost.](assets/object-storage/09-repair-window.svg)

Let **AFR** be the **annualized failure rate**, or the average number of failures per drive per year. This example uses 2%. Backblaze reported [1.36% for 2025](https://www.backblaze.com/cloud-storage/resources/hard-drive-test-data), so 2% is a little higher. Let `T` be the **repair window**, which includes the time needed to find the failure, wait for repair and rebuild the data.

For a 5+4 extent with a 24-hour repair window:

```text
First failures          9 drives × 0.02 a year                 = 0.18 a year
One drive fails in T    0.02 × 24 / 8,760                      = 5.5 × 10⁻⁵
Four of the other 8     C(8, 4) × (5.5 × 10⁻⁵)⁴                = 70 × 9.0 × 10⁻¹⁸
Estimated loss rate     0.18 × 70 × 9.0 × 10⁻¹⁸                = 1.1 × 10⁻¹⁶ per extent per year
```

More generally:

```text
loss rate ≈ n × AFR × C(n - 1, m) × (AFR × T / 8,760)^m
```

`C(8, 4) = 70` is the number of ways to choose four drives from eight. This is an approximation for rare, independent failures with the same repair window for each. Repairing every lost fragment separately is another assumption. It doesn't include the correlated failures described below.

| Scheme | T = 1 hour | T = 24 hours | T = 7 days |
| --- | ---: | ---: | ---: |
| 3 copies | 3.1 × 10⁻¹³ | 1.8 × 10⁻¹⁰ | 8.8 × 10⁻⁹ |
| 6+3 | 1.2 × 10⁻¹⁶ | 1.7 × 10⁻¹² | 5.7 × 10⁻¹⁰ |
| **5+4** | **3.4 × 10⁻²²** | **1.1 × 10⁻¹⁶** | **2.7 × 10⁻¹³** |
| 10+4 | 5.4 × 10⁻²¹ | 1.8 × 10⁻¹⁵ | 4.3 × 10⁻¹² |

The table shows expected losses per extent per year. A small object in one extent has the same risk as that extent. An object across five extents has about five times the risk. Losing an extent also loses the roughly 1,000 objects in it together. If `p` is the annual loss rate, the number of **nines** is `-log₁₀(p)`, so `1.1 × 10⁻¹⁶` is about 16 nines.

At `T = 24 hours`, three copies give 9.7 nines, which misses the target of eleven. Losing the data takes `m` more failures within the window, so the loss rate grows with `T^m`. For 5+4, going from one day to seven makes it `7⁴ = 2,401` times higher. Faster detection and repair can therefore matter as much as adding parity.

5+4 is well below the target rate of `10⁻¹¹` in this model, but that doesn't prove the system has eleven nines. The rest of this section covers failures the model leaves out. Backblaze also uses a drive-failure model, but says that once the result reaches about [eight nines](https://www.backblaze.com/blog/cloud-storage-durability/), other risks, such as a disaster or an expired payment method, are more likely to cause data loss.

### Spreading out repairs

![Rebuilding a failed 16 TB drive onto one spare at 150 MB/s takes about 30 hours. Spreading its 80,000 fragments across about 5,000 drives lets them share the 96 TB of reads and writes. At 10 MB/s per drive, it takes about 32 minutes.](assets/object-storage/10-repair.svg)

A 16 TB drive holds 80,000 fragments. Rebuilding them all onto one spare at 150 MB/s takes about 30 hours, even if reading the source data isn't a limit. **Declustered placement** avoids this by spreading the other fragments from these extents across many drives. It also writes the rebuilt fragments to many drives:

```text
Data to read      5 × 16 TB                         =  80 TB
Data to write                                       =  16 TB
Repair speed      5,000 drives × 10 MB/s            =  50 GB/s of total drive I/O
Time              (80 TB + 16 TB) / 50 GB/s         ≈  32 minutes
```

This assumes the network and CPUs can keep up and enough drives have free space. Rebuilding a server with 36 such drives takes 19 hours at the same speed. Finding the failure, waiting 15 minutes and any queue add to that. With 24 hours as the target for `T`, this leaves less than five hours, so track every extent's actual repair time.

The repair system follows four rules:

- Repair extents with the fewest extra fragments first. For 5+4, an extent with only five left can't lose any more, so it goes ahead of one with eight.
- If a server stops responding, wait 15 minutes before rebuilding its data. Google found that [fewer than 10% of node outages](https://research.google/pubs/availability-in-globally-distributed-storage-systems/) lasted longer than 15 minutes. Start right away if a drive has failed permanently or an extent is already at high risk.
- Stop automatic bulk repair if, for example, more than 5% of a zone disappears at once. It may be a network problem. A repair storm could also overload the remaining drives. Continue repairs for extents that have few extra fragments, and ask an operator to check the rest.
- Publish a rebuilt fragment by updating the extent map only if its epoch hasn't changed. If another worker has already repaired that fragment, remove the extra copy. Don't reuse the old drive's fragment until its ID, epoch and checksums have been verified.

> [!NOTE]
> Spreading fragments widely makes repair faster, but it also creates more combinations of drives whose failure would lose an extent. If many drives fail at once, at least one extent is more likely to be affected. [Copysets](https://www.usenix.org/conference/atc13/technical-sessions/presentation/cidon) limit the number of combinations. They reduce how often data loss happens, but each incident affects more data. The average loss can stay the same.

### Finding damaged data

A drive can return incorrect bytes without reporting an error. Each storage node keeps a checksum for every block, which also covers the extent, fragment and block IDs. This catches damaged bytes and valid data read from the wrong place. A storage node checks them whenever it reads the block.

A **scrubber** also reads every fragment, even if customers don't. For a 30-day cycle, each drive reads 16 TB / 30 days, or about 6.2 MB/s. If damage can happen at any time, it waits an average of 15 days to be found, and up to 30 plus any delays. Include these waits when calculating the risk of undetected damage. When a checksum fails, the store rebuilds the fragment from five good ones. It checks the result before replacing it, and stops using the drive if it keeps causing errors.

In this example, scrubbing uses more drive I/O than the other background work:

| Work | Average I/O per drive |
| --- | ---: |
| Scrubbing every 30 days | about 6.2 MB/s |
| Replicating and encoding 1.7 PB of new data a day, including writes | about 1.0 MB/s |
| Repairing about six failed drives a day across the fleet | about 0.06 MB/s |

Repairs use little I/O on average, but a large failure can create a lot of work at once. Plan for that peak as well. Compaction and journal writes add to these totals.

### Planning for a destroyed zone

A zone outage is usually temporary. Its fragments become available again when the zone recovers. If a zone is permanently destroyed, though, its fragments have to be rebuilt elsewhere. These estimates use the same independent-drive model for the remaining fragments:

```text
Data lost with the zone       1.8 EB / 3                       = 0.6 EB
Space left elsewhere          75,000 drives × 4 TB             = 0.3 EB

Restore 1 fragment each       1 billion × 200 MB               = 0.2 EB
Read 5 + write 1              6 × 0.2 EB                       = 1.2 EB
At 20 MB/s per drive          1.2 EB / (75,000 × 20 MB/s)      ≈ 9 days
```

The remaining drives don't have enough free space to restore all 0.6 EB right away. They can first restore one fragment per extent, which adds some protection. Including delays, assume this takes 10 days. Restoring the rest needs more drives and can take longer. Even with all nine fragments restored, two zones hold them all. One zone has at least five, so losing it leaves at most four. That won't survive a second zone failure. Full protection needs a new third zone, or a copy elsewhere.

To estimate the loss over those first 10 days, this calculation assumes no extent has received its extra fragment yet. This overestimates the risk as repairs finish. `T` still describes how quickly individual failures are repaired during that period:

| Code and repair time | Remaining / needed | Chance of losing each extent in 10 days | Average lost out of 1 billion |
| --- | --- | ---: | ---: |
| 6+3 | 6 / 6 | 3.3 × 10⁻³ | 3.3 million |
| 5+4, T = 24 hours | 6 / 5 | 9.0 × 10⁻⁷ | about 900 |
| 5+4, T = 1 hour | 6 / 5 | 3.8 × 10⁻⁸ | about 38 |

With 6+3, losing any of the six remaining fragments loses the extent. With 5+4, two have to fail before either is repaired. Multiply that chance by how often you expect to lose a zone each year to get its share of the annual loss rate. It would use up the whole target of `10⁻¹¹` if the region lost a zone permanently about once every 90,000 years with a 24-hour repair time, or about once every 3,750 years with a one-hour repair time. You can't show that a zone is lost that rarely, so faster repair only does so much. Keep a copy of irreplaceable data in another region.

### Planning for other failures

The formula assumes that drives fail independently. Real failures can affect several at once, such as a rack losing power or a bad firmware update. In Google's study, [37% of node failures](https://research.google/pubs/availability-in-globally-distributed-storage-systems/) happened in bursts of at least two nodes.

Put fragments in different racks and spread them across power feeds, drive models and firmware versions. Update one zone and a small share of its drives at a time, and stop if errors increase. Before taking any drive or rack offline, check how many fragments every affected extent would have left. Two updates can be safe separately but dangerous together.

Bugs and mistakes can also delete valid data. Keep services that can delete data separate, limit how quickly they work, and check each batch before they start (section 14). A separate audit continuously confirms that:

- Each live index row points to the correct record and checksum.
- Each extent has the required number of replicas or fragments, all verified and in different racks and zones.
- No extent has been removed while a live row still points to it.

### Protecting the index

If the only copies of an index row are lost, customers can't find the object, even though its bytes still exist. The index therefore needs the same durability target as the objects. For three copies with a 2% AFR and a 20-minute repair window, the same model gives:

```text
3 × 0.02 × (0.02 × 20 minutes / 525,600 minutes)²  = 3.5 × 10⁻¹⁴ per partition per year
```

Copying one 10 GB partition takes 100 seconds at 100 MB/s. A failed node can have hundreds of them, so many nodes need to share the work to meet the 20-minute target. This estimate treats each partition as fully replicated. A commit needs just two of its three replicas, so track how far behind the third is and limit how much it can lag. A zone outage or software bug can also affect several copies at once.

If one zone goes down, two of the three replicas in each partition remain. They can still commit writes, but if either fails, writes to that partition stop until it has two again. Adding two replicas doesn't solve this. With five replicas across three zones, losing the zone that holds two leaves three, which is exactly the majority. With seven, losing the zone that holds three leaves four, also exactly the majority. Replace the lost replicas quickly while there's still a majority, because Raft needs one to change the group.

Copy each partition's LSM files and committed log to separate storage that uses different access keys. Keep seven days of backups, along with the bytes their rows need (section 14), and test restoring them. Before a restored partition serves requests, replay its log from the backup onward. If part of the log is missing, it may include a delete or a successful PUT. Keep the affected keys unavailable until you know what was committed.

---

## 12. Uploading large objects

Pixie uploads a 5 GB video, `u42/concert.mp4`, in 50 parts of 100 MB. If one fails, the client uploads only that part again.

![The client starts upload up9 and sends 50 parts in parallel. Each part is stored in extents and has its own part row. CompleteMultipartUpload checks all 50 rows, then adds version v1 and marks up9 complete in one index transaction. The video becomes visible only then.](assets/object-storage/11-multipart.svg)

1. `CreateMultipartUpload` creates upload `up9` and records the object's settings and permissions.
2. The client uploads parts in parallel. Each part follows the PUT path, but its commit adds a part row, so it isn't visible as an object. If the client uploads part 7 again, its new row replaces the old one and the old bytes are no longer used. Both writes check that `up9` is still open.
3. The client sends `CompleteMultipartUpload` with the part numbers and ETags. The store checks the part sizes and checksums and builds the list of their locations, in order. A long list is stored in a separate **manifest record**.
4. In one transaction on the key's index partition, the leader checks that `up9` is still open and none of its parts have changed. It also checks any write condition, assigns `seq`, adds the object row and marks `up9` complete. The video is visible only after this commit succeeds.

Object, upload and part rows for `u42/concert.mp4` are all in the same partition. The transaction also moves the references to the uploaded parts from their part rows to the new object. During this change, garbage collection always sees a reference to their bytes. It marks any parts not included in the final list as no longer needed.

If the client never gets a response, it can send the same `CompleteMultipartUpload` request again. The upload row returns the original result, even if another PUT has since changed the current object. Keep that result for a set time, such as seven days. If a cancel and a complete arrive together, the leader commits one first and rejects the other.

With 10,000 parts and 40 bytes for each location, the list can take 400 KB. If it's too large for an index row, save it as a manifest record before the commit and store its location in the row instead. Deleting the object also makes its manifest unused. A large object can have many references without making each index row very large.

As of late 2026, S3 limits are [10,000 parts, 5 MiB to 5 GiB each](https://docs.aws.amazon.com/AmazonS3/latest/userguide/qfacts.html), except that the last part can be smaller. A single PUT can upload up to 5 GB, and objects can be [up to 50 TB](https://aws.amazon.com/about-aws/whats-new/2025/12/amazon-s3-maximum-object-size-50-tb). At 50 TB and 10,000 parts, each part is 5 GB. AWS recommends multipart uploads for objects of 100 MB or more.

> [!NOTE]
> If two multipart uploads use the same key, this design makes whichever one commits last current. With versioning on, S3 uses [whichever upload was started last](https://docs.aws.amazon.com/AmazonS3/latest/userguide/mpuoverview.html), even if it finishes first. Use a conditional completion when one upload shouldn't overwrite the other.

### Uploading without using the app server

Pixie's app server can give the phone a presigned URL for each part. The phone then sends the bytes to the object store without using the app server. The requests still go to the store's front ends, which check the signature, access and limits. They then save the data and record each part. The phone never connects directly to a storage node or gets its internal address.

The app server still decides which key, parts and size the user can upload, and checks the uploaded object before publishing it. [Pre-Signed URLs](../02-identity-and-access/08-presigned-urls.md) covers these checks. Incomplete parts keep using storage, so set a lifecycle rule that cancels old uploads. Keep these rules separate from normal object expiry, because an unfinished object isn't visible in a LIST.

---

## 13. Scaling bottleneck: hot ranges, objects and drives

There are 50,000 index partitions and 112,500 drives, but traffic isn't spread evenly. A few keys or drives can become busy while most of the system has room to spare.

### Keys that always increase

Suppose one index partition can handle about 3,500 writes a second. A bucket receives 6,000 writes a second spread across its keys, so its partition splits in two. Each half gets about 3,000. Keys that start with the current time behave differently:

![Splitting a range with keys spread evenly sends about 3,000 writes a second to each half. If keys start with increasing times, all 6,000 writes a second still go to the later half after the split.](assets/object-storage/12-hot-range.svg)

Every new timestamp goes after all the older ones. Splitting the partition moves old keys, but all the new ones still go to the later half. Automatic splitting helps when traffic is spread across the range, but it can't spread writes at one end.

Pixie stores logs in `pixie-logs` and writes 10,000 objects a second, with keys such as `2026-11-30T18:00:01-a7f2`. It can add one of 16 hash prefixes, such as `4/2026-11-30T18:00:01-a7f2`. Hash a value that differs for each log, so traffic is spread across all 16 prefixes:

```text
Before   one time range     × 10,000 writes/s
After    16 hash prefixes   × about 625 writes/s each, after the range has split
```

Reading logs from one hour now takes 16 LIST requests, one for each prefix, and their results must be merged. If Pixie doesn't need lists in time order, it could use random IDs as its keys instead. The store can't rename keys, so changing existing ones means copying each object to its new key.

Splits aren't immediate. Increase traffic gradually, or split the range before a planned launch. Cloud Storage suggests starting at or below 1,000 writes and 5,000 reads a second for a bucket, then at most [doubling them every 20 minutes](https://cloud.google.com/storage/docs/request-rate). S3 currently supports at least [3,500 writes or 11,000 reads a second for each partitioned prefix](https://docs.aws.amazon.com/AmazonS3/latest/userguide/optimizing-performance.html). Older material gives 5,500 reads. S3 can return 503 Slow Down while it scales. A partitioned prefix isn't a folder; a slash doesn't create a partition.

### Popular objects

A CDN can serve a popular public object from a location near its readers. Once it's cached there, it may be out of date after the object changes. Use a new key or version for each change, and choose a cache time that suits the content. Don't let a CDN serve private objects without checking access.

For requests that reach the store, front ends can cache object data by version ID. A GET still checks the latest index row and access rules first. When many requests need the same row, a front end can combine the lookups. This needs an extra check to keep reads consistent:

```text
1. Lookup L1 starts and reads the old row, v1.
2. A PUT commits v2, and its client gets 200.
3. A new GET arrives before L1's reply.
```

The new GET can't share L1's result, because it must return v2 or newer. It waits for a new lookup that starts after it arrives. Other requests that are already waiting for this second lookup can use its result too. With 165 front ends, the leader still gets at most 165 lookups at a time for that key.

### Busy drives

A hard drive's capacity has grown much faster than the number of random reads it can handle. As a result, each terabyte now gets fewer reads a second. Popular objects can slow down every request that uses the same drive.

The placement service spreads new extents across drives based on how full and busy they are. It can compare a few randomly chosen drives without checking them all. Front ends cache popular blocks, and reads can use another replica or a degraded read when a drive is busy. A background worker can also move a busy extent to drives with more room or to NVMe. It copies and checks every fragment first, then updates the extent map if its epoch hasn't changed. The index doesn't change.

The S3 team says that combining traffic from many customers [makes the total more predictable](https://www.allthingsdistributed.com/2023/07/building-and-operating-a-pretty-big-storage-system.html). It also spreads each customer's data across many drives so they can share short bursts of traffic. You can't assume traffic will spread itself evenly, so track how busy individual drives are as well as the fleet average.

### Too many requests

Limit the requests and bytes each account, bucket and index partition can use. When the system is too busy, slow or pause background work before limiting more customer requests. Keep repairing extents with one or no extra fragments, though, since delaying those makes data loss more likely. Reduce hedged reads too, because each one adds work.

When a limit is reached, return `503 Slow Down`. Clients should retry more slowly, with a random delay and a limit on the number of retries. If they all retry at once, they'll overload the store again. [Distributed Rate Limiter](01-distributed-rate-limiter.md) covers ways to enforce these limits.

---

## 14. Deletes and garbage collection

A DELETE changes the index first. It removes the object, or hides it with a delete marker if versioning is on (section 8). Its bytes are still in an extent with about 1,000 other objects, so they can't be removed separately. Overwrites, failed PUTs, canceled uploads and replaced multipart data also leave unused bytes.

### Compacting an extent

**Compaction** copies the bytes still in use to another extent, then removes the old one. To compact x7031, a worker:

1. Uses the daily live-byte counts to find sealed extents with at least 30% unused space. Every record in the extent must be at least 24 hours old. The counts may be a day old, so the worker uses them only to choose which extents to check.
2. Reads each record's header and asks the index leader for the row it names. A record is in use if the row for that version or part still points to this extent and offset. This includes older versions, not only the current one. For an object with a manifest, the worker checks the locations listed there.
3. Copies each record in use to another extent and verifies it. In one transaction, the leader changes the location only if the row still exists and has the old location. Manifests don't change, so if one lists the record, the worker saves a new manifest and updates the row to point to it.
4. Checks x7031 again. Once nothing points to it, the worker marks it as **quarantined**. Reads that already have its location can still use it.
5. Waits seven days, checks for references and backups once more, then deletes it.

The check in step 3 stops a late update from undoing a DELETE:

```text
1. Compaction reads v1 at x7031.
2. A DELETE removes the v1 row.
3. Compaction tries to change v1's location from x7031 to x9120.
```

The row is gone, so the update fails and the copy at x9120 goes unused. Without the check, compaction could bring v1 back.

If 30% of an extent is unused, compaction copies 0.7 GB to reclaim 0.3 GB, or about 2.3 GB for each 1 GB reclaimed. At 50%, it copies 1 GB for each 1 GB. Waiting longer means less copying but uses more storage. Compaction also needs space for its copies, so start before drives are nearly full.

### Protecting an object while it's being uploaded

When garbage collection checks a new upload, it may find bytes that don't have an index row yet:

![Without a deadline, garbage collection finds an unreferenced record at 10:05 and deletes it. The PUT commits its row at 10:07, so the object points to missing bytes. With the deadline, the record written at 10:00 can be referenced only until 16:00. Garbage collection waits until 10:00 the next day before checking it.](assets/object-storage/13-gc-race.svg)

A PUT writes its bytes at 10:00. If garbage collection checks them at 10:05, it doesn't find a row and deletes them. The PUT then adds its row at 10:07, so the object points to missing data. Checking the index again just before the delete doesn't help if the PUT commits after that check.

Two rules prevent this:

- Each record includes a signed time from its primary storage node. The index rejects new references more than six hours after that time. This applies to objects, parts and manifests. If an upload takes longer, its records must be written again.
- Garbage collection waits at least 24 hours before checking whether a record is unused. The 18 hours between these limits leaves time for clock differences. If the clocks might differ by more than their allowed limit, stop garbage collection and reject these commits.

If a record has no reference after 24 hours, it can't get one later. For this to work, a server-side copy has to write new bytes, because pointing to the original bytes could add a reference after the deadline. Compaction also writes new bytes.

Completing a multipart upload is the exception. Its parts already have references, and one transaction moves them to the object, so they're never unreferenced. An upload can therefore stay open for longer than six hours.

### Keeping data for recovery

Suppose a bug in the index removes valid rows. Restoring yesterday's index helps only if their bytes still exist. If you can restore the index to any point in the last seven days, keep the bytes for at least that long. That's why a compacted extent is quarantined for seven days. If backups last longer, keep the extents longer too.

The store has to keep the whole extent, including the data compaction has already copied. If half of each day's new data is deleted and extents are compacted at 30% unused, the wait adds about 2% to raw storage:

```text
Unused data        1.7 PB × 50%                  = 0.85 PB a day
Extents replaced   0.85 PB / 30%                 = 2.8 PB a day
Kept for 7 days    2.8 PB × 7 × 1.8              = 35.3 PB raw
Share of storage   35.3 PB / 1.8 EB              = 2%
```

Restoring an old index can bring back deleted objects. Before the partition serves requests again, replay the change log so they're removed again, especially if the law requires it.

### Preventing unwanted deletes

Versioning helps when a normal DELETE adds a delete marker. It doesn't stop someone with permission from deleting a version by its ID. **Object Lock** prevents that while a version has an active lock. S3 supports:

- **Compliance mode**, where no one, including the account's root user, can delete the version or shorten its retention period.
- **Governance mode**, where only someone with permission can override the lock by explicitly asking to do so.
- A **legal hold**, which has no end date and stays until someone with permission removes it. It's separate from the version's retention settings.

The index leader checks these locks in the transaction that deletes a version, so lifecycle rules have to follow them too. A normal DELETE can still add a delete marker that [hides a locked version](https://docs.aws.amazon.com/AmazonS3/latest/userguide/object-lock.html). Garbage collection keeps the version's bytes because its row still points to them.

A version locked in compliance mode can't be deleted early, even if a privacy law requires it. Check both sets of rules before you turn on the lock.

With one data key per object, you can make the bytes unreadable by destroying every copy of that key. This is called **crypto-shredding**. Index backups still hold the encrypted data key, so a deleted object can be recovered until the last backup containing it expires.

---

## 15. Storage classes and lifecycle

Storage classes let customers pay less for data they rarely read, but retrieving it can cost more or take longer. These S3 classes were current in late 2026:

| Class | Zones | Minimum time | Minimum billable size | Retrieval |
| --- | --- | ---: | ---: | --- |
| Standard | at least 3 | none | none | milliseconds |
| Intelligent-Tiering | at least 3 | none | none | milliseconds by default; objects under 128 KB aren't monitored |
| Standard-IA | at least 3 | 30 days | 128 KB | milliseconds, with a retrieval fee |
| One Zone-IA | 1 | 30 days | 128 KB | milliseconds, with a retrieval fee |
| Glacier Instant Retrieval | at least 3 | 90 days | 128 KB | milliseconds, with a retrieval fee |
| Glacier Flexible Retrieval | at least 3 | 90 days | none | minutes to hours |
| Glacier Deep Archive | at least 3 | 180 days | none | hours |
| Express One Zone | 1 | none | none | single-digit milliseconds |

"Minimum time" is how long S3 charges for an object, even if it's deleted earlier. The classes are all [designed for eleven nines](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html), but Express One Zone and One Zone-IA can lose data if their zone is destroyed. Use either one only if you can recreate the data or have another copy. Intelligent-Tiering can also move objects to optional archive tiers, which take longer to read.

In this design, colder classes can cost less by using a wider code such as 11+7, which takes 1.64× storage, or drives that have more capacity but support fewer reads. An archive can also use slower media if customers can wait hours for a restore. S3's class documentation describes how each class behaves, but doesn't say what hardware it uses.

### Moving a backup to archive storage

Pixie keeps a database backup for two years. Its lifecycle rules move it to Standard-IA after 30 days and Deep Archive after 120:

![A backup starts in Standard, moves to Standard-IA after 30 days and to Deep Archive after 120, then expires after 730. For each move, the store copies its bytes to another extent, checks them and changes its location. The key and version ID stay the same.](assets/object-storage/14-lifecycle.svg)

A scanner checks lifecycle rules against index snapshots every day. Reading 500 TB takes about 5.8 GB/s across the fleet, or 19 MB/s on each of 300 index nodes, so it uses follower replicas. The scan may be out of date, but each action checks the latest row before changing it:

- To move an object, a worker copies its bytes to the new class and verifies them. The leader changes its location and class only if the same version, old location and current rules still apply. If the version is deleted or changed first, the new bytes go unused. Standard-IA can serve the object right away, but archived classes need a restore first. Large objects may be split across many extents, so the worker copies them all before changing the row or manifest once.
- To expire an object, the leader checks again that the same version is due to expire, then deletes it or adds a delete marker. It also checks Object Lock. An old scan can't delete a new version with the same key.

Before a new rule runs, show how many objects and bytes it will affect. Start with a small batch, limit its speed and make it easy to pause.

### Checking whether a move saves money

Suppose Standard costs $0.023 per GB-month, Standard-IA costs $0.0125, and moving 1,000 objects costs $0.01. These assumptions are close to S3's us-east-1 prices, but check [current pricing](https://aws.amazon.com/s3/pricing/) for a real estimate. The table shows how many months it takes to pay for the move:

| Object size | Saved each month | Cost to move | Time to recover the cost |
| ---: | ---: | ---: | ---: |
| 128 KB | $0.0000013 | $0.00001 | 7.8 months |
| 1 MB | $0.0000103 | $0.00001 | 1.0 month |
| 10 MB | $0.0001025 | $0.00001 | 0.1 months |

Sizes in this table are binary. It doesn't include retrieval, request or early deletion costs. Small objects can take a long time to pay for the move, so S3 [doesn't move objects under 128 KB by default](https://docs.aws.amazon.com/AmazonS3/latest/userguide/lifecycle-transition-general-considerations.html). For Glacier Flexible Retrieval and Deep Archive, S3 adds 40 KB to each object: 32 KB at the archive price and 8 KB at the Standard price. Combining small files can reduce these costs, but you may need to restore all of them to read one.

---

## 16. Security and tenant isolation

The front end checks each request in this order:

1. The signature, its timestamp and any session token. For a presigned URL, it also checks the expiry and everything the signature covers.
2. The caller's access to the bucket, object and version. An explicit deny wins over any allow. This check also runs before a cached block is returned.
3. The account's and bucket's request and bandwidth limits. Failed signatures count toward a separate limit, so someone else's bad requests don't use up a customer's quota.

The index leader then checks write conditions and locks when it commits the change.

Front ends cache bucket settings, so changes take time to reach all of them. S3 recommends waiting [15 minutes after you first enable versioning](https://docs.aws.amazon.com/AmazonS3/latest/userguide/Welcome.html#ConsistencyModel) before you write or delete objects. Give settings a version number. For changes that must apply everywhere at once, such as denying access, wait until every front end is using the new version before you report success. Remove any that can't confirm it.

With **envelope encryption**, each object has its own data key. A key from the KMS encrypts the data key, and the index row stores the result. To avoid a KMS call for every object, the KMS can issue a short-lived bucket key that encrypts the data keys. If someone loses access to the KMS key, the cached bucket key keeps working until it expires, so keep its lifetime short.

Limits on accounts, buckets and partitions keep one customer from slowing down others. **Shuffle sharding** also assigns each account to its own small set of front ends. Two accounts rarely have exactly the same set, so if one overloads its front ends, most others still have working ones. Index partitions and drives are still shared, so they need their own limits.

---

## 17. Replicating to another region

![A PUT commits in region A, adding a change event in the same transaction. A worker copies its bytes to region B, verifies them and commits the same version ID. Until then, region B doesn't have the new version.](assets/object-storage/15-cross-region.svg)

Pixie replicates `pixie-photos` from region A to region B:

1. Region A commits v1 and its change event in one transaction, and the PUT returns without waiting for region B.
2. A worker reads the event, copies the bytes to region B and verifies them.
3. Region B commits a row with the same version ID and source order. If the event is delivered again, region B already has that version ID, so it doesn't add a second copy. Replicated changes record the region they came from, so B doesn't send them back to A.

The time between the two commits is the **replication lag**. If region A is lost, so are the changes that haven't reached region B. The amount of recent data you can afford to lose is the **recovery point objective (RPO)**. Track the age of the oldest event that hasn't been copied, because one stuck object can exceed the RPO while the average lag looks fine. S3 Replication Time Control is designed to copy [99.9% of objects within 15 minutes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/replication-time-control.html), which doesn't cover every object. To lose nothing, a PUT has to wait for both regions. That makes writes slower, and you'd have to decide what they do when one region is down.

Turning on replication copies only new changes. A separate job copies existing objects, then compares versions and checksums. [S3's current rules](https://docs.aws.amazon.com/AmazonS3/latest/userguide/replication-what-is-isnot-replicated.html) treat deletes differently:

| Change in the source | What happens in the other region |
| --- | --- |
| A normal DELETE adds a delete marker | By default, the marker isn't copied. You can turn this on for rules that don't use tags. |
| A specific version is permanently deleted | The deletion isn't copied, so a mistake or a stolen key in the source doesn't remove the copy. |
| A lifecycle rule expires or moves an object | The action isn't copied, so each region needs its own rules. |

A data deletion required by law therefore needs a separate, tracked request in each region. Keep the copy in another account, so credentials stolen from the source account can't delete it.

Choose one region to accept writes for each bucket. Each region's index assigns its own `seq` numbers, so they can't decide which of two conflicting writes came last.

Region A gets a [lease](../06-consistency/05-consensus-leases-and-fencing.md#10-leases-to-amortize-consensus) to write to the bucket from a small consensus group spread across three regions, so the group still works if A is lost. Each commit checks that the lease is still valid. If A can't renew it, A stops accepting writes when it expires. The group gives B a lease only after A's has expired, with extra time for clock errors and commits that are still running. Telling A to stop, or changing DNS, isn't enough. A network failure could stop A from getting the message while clients can still reach it. Without a lease, keep B read-only until you've confirmed that A has stopped.

When A returns, compare versions, deletes and settings before moving any writes back. [Multi-Region and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md) covers failover in more detail.

---

## 18. Failure modes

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

Check the write rate for each partition and look at the newest keys. If every new key sorts last, splitting won't help (section 13). Keep the limit in place, add hash prefixes to new keys, and split those ranges before increasing traffic. If the keys are already spread out, a delayed split or an account limit may be the cause.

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

Stop every job that can delete extents. Save its logs, the index backups and the extents it deleted, then find the affected rows. Compare their commit times with the write times in the record headers. A commit after six hours, a server-side copy that reused old bytes or a location update without a check would break the rules in section 14.

If the extent is still in its safety period, verify it and restore its map entry. Otherwise, use a copy in another region or another backup. Find the rule that failed, test it with delayed commits and late workers, and audit other extents before cleanup starts again.

### A lifecycle rule deletes the wrong objects

Pause the rule and stop cleanup for the affected bytes. If the rule added delete markers, remove those markers. If it permanently deleted versions, restore their rows and check that their bytes still exist. Reapply valid changes made after the backup, including legally required deletes. Before turning the rule back on, preview its changes, run a small batch and limit its speed.

### An index partition can't accept writes

Check whether a majority of its replicas can communicate, then look at their terms and most recent committed entries. With a majority, the new leader may still be catching up. Without one, writes and strong reads have to wait. Don't turn the one replica you can reach into a new group, because it might not have the latest committed writes.

Bring back replicas until there's a majority again. If that isn't possible, restore the backup and replay its committed log (section 11). Keep affected keys unavailable until you know which changes were committed, including deletes.

### A whole region goes down

For each bucket, check the oldest change that hasn't been copied, along with settings, encryption keys and spare capacity in the other region. Work out which objects could be missing. Wait for the old region's write lease to expire, then move one bucket at a time and watch for errors and missing objects (section 17).

Once the second region accepts writes, don't send them back to the first if something goes wrong. Keep the second region in use or pause writes. Compare both regions before moving anything back.

---

## 19. Migration playbook (S1)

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

An extent ID includes its cell, so moving its data creates a new extent. Copy and verify the records, then change each row only if it still has the old location, as compaction does. Keep the old extent until the checks in section 14 are complete. Start with extents that are rarely read, limit the copying speed, and stop if repairs or customer requests slow down.

---

## 20. Staff-level tradeoffs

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

## 21. Canonical prompts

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

## 22. Drill questions

1. Trace the 2 MB PUT. When are the bytes durable, when is the photo visible, and what can happen if there's no response?
<details><summary>Answer</summary>The bytes are durable after all three append replicas save them, but clients can't see them until the index commits. After that commit, the PUT may have worked even if the client didn't get a response. An internal commit retry uses the same version ID to get its original result. A client's new PUT can overwrite another change or create a new version, so it needs a condition and an operation ID when that matters.</details>

2. Why can 6+3 survive a zone outage but still miss the durability requirement here?
<details><summary>Answer</summary>Losing a zone removes three of its nine fragments. The other six can still rebuild the data, but losing one more leaves too few. This design must survive a zone and one more failure, so 5+4 works: six remain and only five are needed. With 10+4, one zone may hold five fragments, leaving nine when ten are needed.</details>

3. A drive fails. Why don't its objects need new index rows?
<details><summary>Answer</summary>Each index row stores an extent ID, offset and length, not a drive address. Repair reads five other fragments, rebuilds the missing one, then updates the extent map if its epoch hasn't changed. The objects keep the same location inside the extent.</details>

4. Estimate the 5+4 loss rate with a 2% AFR and a 24-hour repair window. What does the result leave out?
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
<details><summary>Answer</summary>There's 64 PB of customer data, which needs about 7,200 drives for 5+4. Reads still need about 30,000 drives to keep their use at 70% with a zone down. Packing objects into extents reduces extra metadata reads, but it doesn't reduce the number of objects customers read. Use more drives, NVMe or caching, based on measurements. In this model, both limits need the same number of drives when objects average about 270 KB.</details>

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

## 23. Quick reference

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
| Rebuild a 16 TB drive | 96 TB of drive reads and writes; about 32 minutes when 5,000 drives each provide 10 MB/s |
| Scrubbing | 30-day cycle, or about 6.2 MB/s per drive |
| Estimated independent loss rate | 1.1 × 10⁻¹⁶ per extent per year with T = 24 hours; not the full durability result |
| Garbage collection | no new references after six hours; check after 24 hours; keep for at least seven days and while backups need it |
| S3 scale limit | at least 3,500 writes or 11,000 reads a second for each partitioned prefix |
| S3 multipart limits | 10,000 parts, 5 MiB to 5 GiB each; last part can be smaller; objects up to 50 TB |

The order to present in 45 minutes:

1. Spend about 5 minutes on the object sizes, request rates, zone requirements and whether lists need to be ordered.
2. Size drives for both capacity and reads, then size the index. Leave enough drives for one zone to be down.
3. Draw the index, extent map and storage nodes. Trace `u42/sunset.jpg` through its PUT and GET, and show when it becomes visible.
4. Compare three copies, 6+3, 10+4 and 5+4 across three zones. Then use one repair example to explain durability and what the calculation leaves out.
5. Explain how multipart completion and garbage collection keep references to bytes safe. If asked about scaling, cover LIST and keys that always increase.
6. Use the remaining time for a zone failure, a wrong delete or a region failure, then explain costs, team ownership and how you'd migrate safely.

---

## 24. Related notes and references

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
