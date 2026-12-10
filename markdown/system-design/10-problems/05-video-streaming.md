# Video Streaming (YouTube, Netflix)

## Understanding the problem

A video streaming platform accepts large uploaded video files, converts each upload into multiple quality versions split into short playable pieces, enforces privacy and takedown rules, and streams video smoothly to millions of viewers across changing networks. Throughout this note, Maya uploads `surf.mov` (10 minutes of 1080p video at 20 Mbit/s, 1.5 GB), which Vireo identifies as `surf-video`. Omar watches it on a train whose cellular link starts at 8 Mbit/s and drops to 0.6 Mbit/s for a minute, so his player must start fast, switch down to a smaller version without stalling, and stop immediately if staff take the video down.

![Maya uploads surf.mov (10 min, 1.5 GB). Vireo stores the original durably, checks safety and rights, prepares smaller copies in 6-second aligned pieces (480p first, then HD), checks privacy and takedown rules, and lets Omar stream adaptively (720p down to 240p) while blocking taken-down videos.](assets/video-streaming/00-overview.svg)

> [!NOTE]
> Use this design whenever large uploaded media files are processed asynchronously and watched far more often than they are written. Keep large media bytes off application servers, keep publishing separate from access control, and never overwrite published media files.

---

## 1. Requirements and scope

### Functional requirements

- Upload videos up to 12 hours long or 256 GB. If the connection drops mid-upload, resume without restarting from byte zero.
- Play videos on phones, browsers, and TVs across varying network speeds, adapting quality during playback and supporting seek to any timestamp.
- Make a standard-definition version (480p and below) playable quickly, then upgrade the video with high-definition versions (720p and 1080p) once ready.
- Support public, unlisted, and private visibility, country restrictions, and staff takedowns (such as copyright or safety blocks).
- Support captions, thumbnails, and timeline scrubbing previews.
- Display an approximate view count and save each viewer's playback position so they can resume later.
- Allow owners to trim/replace a video's content (blocking viewers from watching the removed footage) and to soft-delete a video with a 30-day recovery window before permanent deletion.

### Non-functional requirements

| Requirement | Target or guarantee (assumptions marked) |
| --- | --- |
| Startup latency | First video frame renders within 1 second at p50 and 2 seconds at p95, measured from play click to first frame at the player (assumed target). |
| Playback smoothness | Less than 0.5% of total watch time spent waiting for video data (rebuffering), measured across all active player sessions (assumed target). |
| Processing latency | For videos up to 30 minutes, 480p and below are playable within 1 minute at p50 and 5 minutes at p95 unless human review is required; 720p and 1080p finish within 3 hours at p95, including busy peaks (assumed targets). |
| Upload durability | Once an upload reports complete, the original survives the loss of an entire availability zone and its processing job is durably queued. Originals copy asynchronously to a second geographic region within a 15-minute target; uncopied recent uploads remain at risk if the primary region is destroyed. |
| Availability | 99.99% for playback and 99.9% for uploads and processing, measured at the service entry points (assumed targets). Existing videos keep playing when uploads or processing are down. |
| Publishing integrity | Every playable version references complete, immutable media files whose pieces align across quality levels and have passed required checks. |
| Access and takedowns | After a policy change or takedown commits, new playback authorizations stop using the old policy within 10 seconds, and at least 99.9% of active delivery locations reject prior grants within 60 seconds (hard ceiling: 10 minutes for Vireo's apps, 6 hours for legacy players that cannot refresh access, plus clock skew). |

A study of 23 million views found that viewers began abandoning videos once startup exceeded two seconds, with each extra second increasing abandonment by [5.8%](https://people.cs.umass.edu/~ramesh/Site/HOME_files/imc208-krishnan.pdf); in matched sessions, viewers experiencing 1% or more rebuffering watched about 5% less of the video.

### Out of scope

| Responsibility | Why it belongs elsewhere |
| --- | --- |
| Live video streaming | Live streams have no finished file to inspect or split and require changing manifests with seconds of end-to-end delay. Section 15 outlines the changes needed to add live delivery. |
| Recommendations, search, comments, and subscription feeds | Discovery and social ranking optimize query-time relevance and tolerate seconds of staleness. They subscribe to publish and takedown events emitted by this platform rather than sharing its storage. |
| Ads, creator payouts, and subscriptions | Ad auctions and financial settlement require double-entry accounting and audited billing counts, covered in [Payments and Ledgers](14-payments-and-ledgers.md). |
| Building the underlying durable file storage platform | Multi-zone durability, erasure coding, and low-level disk repair belong to the storage layer covered in [Object Storage](08-object-storage.md). |
| Developing video codecs or safety/copyright ML models | Codec math and policy classifiers evolve independently; the processing pipeline invokes them as isolated tasks and records their verdicts. |
| Digital rights management (DRM) license server internals | Encrypted media decryption keys and hardware device attestation belong in a dedicated DRM platform that Vireo integrates for paid videos. |
| In-browser video editing UI | Timeline editing produces a trimmed master file that enters Vireo as a new version of the video through the normal upload and processing flow. |

### Clarifying questions

Ask three or four product questions that change capacity or correctness, then commit to explicit assumptions:

| Question | What the answer changes |
| --- | --- |
| Can anyone upload, or is this a smaller licensed studio catalog? | Open user uploads require automated safety/copyright checks and handle unpredictable long-tail popularity. A licensed catalog justifies heavier per-title encoding and pre-positioning popular releases before launch. |
| Is playback on demand, live, or both? | On-demand files are finite and immutable once encoded; live broadcasts need continuous ingest, real-time encoding, and rolling manifests. |
| How many hours are watched per day, and at what typical quality? | Sets peak delivery bandwidth, which dominates infrastructure cost. |
| How many hours of footage arrive per day, and how quickly must new uploads play? | Sets encoding compute capacity and whether standard definition must preempt high definition during bursts. |
| How often are older videos watched? | Governs cold storage tiering, when rarely watched HD copies can be removed, and how fast originals must restore. |
| Which playback devices, maximum resolutions (1080p vs 4K), and compression formats are required? | Each extra compression format or 4K tier multiplies encoding compute and media storage. |
| Do any videos require encrypted DRM playback or offline downloads? | Paid content needs a separate license service, and offline licenses can continue working until expiry even after a takedown. |
| How fast must a takedown stop active viewers, and does it vary by country? | Controls access-grant lifetimes, regional policy checks, and how quickly policy updates must propagate worldwide. |
| How much recent upload data can be lost if an entire geographic region fails? | Zero recent upload loss forces synchronous cross-region writes before acknowledging upload completion, adding latency and cross-region coupling. |

This note commits to open global user uploads, on-demand playback up to 1080p, universal H.264 output plus AV1 for high-traffic videos, DRM for paid titles only, and asynchronous second-region replication of originals after upload completion.

---

## 2. Back-of-the-envelope sizing

Derive the physical bandwidth, storage growth, compute, and metadata ceilings directly from the workload before picking internal architectures. All peak multipliers, average durations, and core-hour rates below are explicit assumptions you can substitute with measured production figures, using decimal units (`1 GB = 10⁹ B`, `1 Tbit = 10¹² bits`). [Back-of-the-Envelope Estimation](../00-estimation/01-back-of-the-envelope-estimation.md) · [Number Sense for Scale](../00-estimation/02-number-sense-for-scale.md)

![Three physical ceilings derived from requirements: 1 billion daily watch hours yield 208 Tbit/s peak delivery and 1.125 EB/day; 500 footage hours per minute yield 4.32M uploads/day and 9.7 PB/day of new media (3.5 EB/yr); encoding 30,000 footage hours/hr needs 123,000 average cores and 369,000 peak cores, or ~176,000 fleet cores at 70% average utilization.](assets/video-streaming/01-problem-sizing.svg)

### Playback delivery bandwidth

Start from 1 billion watch hours per day (a scale YouTube reported in [2017](https://blog.youtube/news-and-events/you-know-whats-cool-billion-hours/)). Dividing daily watch hours by 24 gives average concurrent streams: if four people watch during the same 12 hours and nobody watches the other 12 hours, those 48 watch hours divided by 24 hours equal two active streams on average. Assume a watch-time-weighted average bitrate of 2.5 Mbit/s (roughly 720p plus audio), a 2× peak-to-average viewing factor, and an average view length of 6 minutes (0.1 hour):

```text
Daily watch time     1,000,000,000 watch hours/day
Average streams      1,000,000,000 / 24                ≈ 41.7M concurrent streams
Peak streams (2×)    41.7M × 2                         ≈ 83.3M concurrent streams
Peak bandwidth       83.3M × 2.5 Mbit/s                ≈ 208 Tbit/s (~200 Tbit/s rounded)

Data per watch hour  2.5 Mbit/s × 3,600 s / 8          = 1.125 GB/watch hour
Daily delivery       1B watch hours × 1.125 GB         = 1.125 EB/day
Daily play starts    1B watch hours / 0.1 hr/view      = 10B starts/day
Peak play starts     (10B / 86,400 s) × 2              ≈ 231,000 starts/s
```

Mental shortcut: 1 million streams at 1 Mbit/s require 1 Tbit/s, so 80 million streams at 2.5 Mbit/s immediately give 200 Tbit/s. Keep 208 Tbit/s with less rounding for delivery cache sizing in Section 6. At 208 Tbit/s, serving bytes from application servers or a central origin is physically and financially impossible; almost all playback bytes must be served from distributed caches close to viewers.

### Upload rate and daily storage growth

Start from 500 hours of footage uploaded per minute (a scale YouTube has [published](https://blog.youtube/inside-youtube/new-era-video-infrastructure/)), an average upload length of 10 minutes (matching `surf-video` at 20 Mbit/s = 1.5 GB original), and a 3× upload peak factor. Because storage retains all encoded quality copies (summing to about 10 Mbit/s combined, or 0.75 GB for 10 minutes), each uploaded video adds roughly 2.25 GB before redundancy:

```text
Daily footage        500 hr/min × 1,440 min/day        = 720,000 footage hours/day
Daily uploads        720,000 hr × 6 videos/hr          = 4.32M uploads/day
Upload rate          4.32M / 86,400 s                  = 50 uploads/s avg (150/s at 3× peak)
Peak upload ingress  150/s × 1.5 GB × 8 bits/B         = 1.8 Tbit/s

Daily originals      4.32M × 1.5 GB                    ≈ 6.48 PB/day
Daily encoded copies 4.32M × 0.75 GB                   ≈ 3.18 PB/day (exact ladder: 737 MB/video)
Total new logical    6.48 + 3.18                       ≈ 9.7 PB/day (~3.5 EB/year raw)
With 5+4 erasure     3.5 EB × 1.8                      ≈ 6.3 EB/year (single region, no deletes)
```

Using exact 86,400 seconds per day matters here because 50 uploads/s is exact (`4,320,000 / 86,400`). Even at 3× peak, upload bandwidth (1.8 Tbit/s) is more than 100× smaller than playback bandwidth (208 Tbit/s), yet raw media storage grows by 3.5 EB every year before replication or [5+4 erasure coding](08-object-storage.md#5-cutting-storage-cost-with-erasure-coding). Storage tiering and cold-HD cleanup are therefore mandatory long-term levers.

<details><summary>Check yourself: What changes if average upload duration doubles from 10 minutes to 20 minutes at the same 500 footage hours per minute?</summary>Each video doubles in bytes and the number of uploads per second halves (from 50/s to 25/s), so daily storage growth (9.7 PB/day) and peak upload ingress bandwidth (1.8 Tbit/s) stay unchanged while per-video metadata and file creation rates halve.</details>

### Encoding compute ceiling

Converting compressed uploads into multiple smaller bitrates is CPU-intensive. Suppose encoding all video qualities for one 10-minute upload keeps 8 CPU cores busy for 5 minutes (40 core-minutes), which scales to roughly 4 core-hours per hour of footage (4.1 core-hours when separating standard definition and high definition in Section 8):

```text
Arrival rate         500 hr/min × 60 min/hr            = 30,000 footage hours/hour
Average compute      30,000 × 4.1 core-hr/hr           = 123,000 saturated cores
Peak compute (3×)    123,000 × 3                       = 369,000 cores
Fleet at 70% util    123,000 / 0.70                    ≈ 176,000 cores
```

Sizing a static fleet for 3× peak (369,000 cores) would leave two-thirds of the hardware idle most of the day. Provisioning around 176,000 cores covers average demand with headroom and absorbs 3× peaks by prioritizing fast standard-definition encodes while queuing high-definition work (analyzed in Section 8).

### Metadata and telemetry volume

```text
Catalog metadata     10B videos × 6 KB/record          = 60 TB logical per copy
Playback heartbeats  83.3M peak streams / 30 s         ≈ 2.8M events/s
```

The entire catalog metadata (60 TB) is five orders of magnitude smaller than one year of media bytes (3.5 EB), while playback progress events (2.8M/s) dwarf upload API calls (150/s). Metadata, media bytes, and telemetry have completely different traffic profiles and must stay on separate paths. Technology-specific figures (per-segment object counts, edge server counts, shield miss traffic, token renewals, and watch-progress batching) are computed inside the deep dives that introduce each mechanism.

---

## 3. Minimal baseline and core flow

Start with the smallest working design: six components split into a control plane for small JSON metadata and a data plane for multi-gigabyte video files.

![Minimal six-component baseline: Maya's app sends metadata to the stateless Video API backed by Metadata DB, then uploads surf.mov directly to Object Storage. Workers read the original, write renditions and playlists, and publish a package to Metadata DB. Omar's player asks Video API where to play and fetches cached playlists and segments from CDN Edge, which reads misses from Object Storage.](assets/video-streaming/02-baseline.svg)

Four media primitives define the data that moves through this baseline:

- **Original:** the raw file Maya uploaded (`surf.mov`). Every other copy derives from it.
- **Rendition:** the video re-encoded at one resolution and bitrate, or its encoded audio track. `surf-video` produces five video renditions (240p, 360p, 480p, 720p, 1080p) and one audio rendition, all stored as one file per rendition. The set of video renditions is called a bitrate ladder.
- **Segment:** a 6-second interval of one rendition. Each rendition of `surf-video` contains 100 segments (numbered 0 to 99) aligned to identical timestamps so players can fetch them independently and switch quality between segments.
- **Package:** an immutable set of playlists (text manifests listing available renditions and segment locations) saved in object storage. Database rows point to the video's current package.

Trace `surf-video` end to end through the six components:

**(1) Register upload:** Maya's app sends video metadata (`title`, `size`, client `request_id`) to the stateless Video API, which writes a record in Metadata DB and returns a time-limited direct upload URL (a presigned URL) signed by the API for Object Storage.

**(2) Direct upload:** Maya's app sends `surf.mov` bytes straight to Object Storage using that presigned URL. No video bytes touch the Video API.

**(3) Asynchronous transcoding and publish:** Transcode Workers read the original from Object Storage, produce aligned renditions and playlists, write them back to Object Storage, and update Metadata DB to point `surf-video` to the published package.

**(4) Playback lookup:** When Omar clicks Play, his player calls the Video API. The API checks whether Omar may watch, reads the current package pointer from Metadata DB, and returns a CDN URL for the package's main playlist.

**(5) Cached segment delivery:** Omar's player fetches the main playlist, picks a quality (such as 720p), fetches that quality's playlist, and downloads 6-second segments from CDN Edge. On a cache miss, CDN Edge pulls the missing bytes from Object Storage. When Omar's train signal drops from 8 Mbit/s to 0.6 Mbit/s, his player simply requests the next segment from the 240p rendition.

### Core public API

The baseline exposes separate endpoints for metadata, direct uploads, and playback startup. Additional endpoints for access policies, takedown blocks, token renewal, and playback heartbeats are introduced in the sections that require them.

```http
POST   /v1/videos                          {request_id, size, title} -> 201 {video_id, upload_id, part_size}
POST   /v1/uploads/{upload_id}/parts       {parts: [1, 2, 3]}        -> 200 {urls} (presigned URL per part)
PUT    <presigned upload URL>              <part bytes>              -> 200 ETag (direct to object storage)
POST   /v1/uploads/{upload_id}/complete    {parts: [{number, etag}]} -> 202 {state: "processing"}
GET    /v1/videos/{video_id}                                         -> 200 {title, owner, processing_state}
PATCH  /v1/videos/{video_id}               {title}                   -> 200
DELETE /v1/videos/{video_id}                                         -> 202 (hide immediately, purge after 30 d)
POST   /v1/videos/{video_id}/playback                                -> 200 {session, expires, playlists}
```

Every API endpoint authenticates the caller and enforces authorization. `POST /v1/videos` records `(user_id, request_id) -> video_id` so network retries return the existing video instead of creating duplicates.

### Where the baseline breaks

This six-component design handles a quiet catalog on a single region, yet eight concrete pressures break it at Vireo's scale:

1. Dropped mobile connections restart large uploads from zero, and crashes between Object Storage and Metadata DB leave orphaned uploads or dropped encoding jobs (Section 4).
2. Single-worker encoding misses the 1-to-5 minute standard-definition startup target, naive segment boundaries break quality switching, and retried workers overwriting files corrupt cached playlists (Section 5).
3. Serving 208 Tbit/s through naive edge caches collapses under variable byte ranges, viral miss storms, and multi-CDN failover (Section 6).
4. Checking Metadata DB per segment fails at 27.8M requests/s, placing user tokens in CDN cache keys destroys cache sharing, and single-column `status = READY` lets late workers resurrect taken-down videos (Section 7).
5. A 3× upload burst overwhelms a 176,000-core fleet unless standard definition preempts high definition (Section 8).
6. Storing 3.5 EB/year forever drives storage costs past `$31.7M/month` within a year, yet naive file deletion breaks active viewers and races with publishing (Section 9).
7. Updating view counts and watch positions directly in SQL collapses under 2.8M heartbeats/s (Section 10).
8. Losing one region takes down playback or risks exposing edited/blocked content unless replication and failover respect access policy (Section 11).

Each section below solves one pressure and introduces only the components, tables, and local calculations it requires.

---

## 4. Resumable direct uploads and durable ingest

### Why single-request uploads and API-proxied transfers fail

Proxying 150 peak uploads/s of 1.5 GB files through API servers demands 1.8 Tbit/s of application ingress and ties up thousands of long-lived worker threads. Even with direct-to-storage uploads, a single HTTP `PUT` of a 256 GB file fails completely when a mobile network drops at 80%. Worse, object storage and Metadata DB cannot share an ACID transaction: if the API crashes after object storage commits the file but before Metadata DB saves the processing job, the upload appears lost or never transcodes.

### Presigned multipart upload with explicit completion state

Vireo splits `surf.mov` (1.5 GB) into 15 parts of 100 MB using S3's multipart upload protocol, driven by two distinct IDs: `vireo-upload-1` (owned by Vireo's database) and `s3-upload-1` (returned by S3).

![Sequence diagram of Maya's upload: POST /v1/videos sends metadata only; Upload API creates surf-video and vireo-upload-1, calls CreateMultipartUpload for s3-upload-1, and signs 15 presigned UploadPart URLs locally. Maya's app PUTs 15 x 100 MB parts directly to S3 collecting ETags, then calls complete. Upload API verifies ListParts, calls CompleteMultipartUpload (yielding object-version-1), and commits source-1, job, and outbox in one SQL transaction.](assets/video-streaming/03-upload.svg)

**(1) Create metadata only:** Maya's app sends `POST /v1/videos` with `request_id`, `title`, and `size` (no video bytes).

**(2) Initialize upload records:** Upload API records `(user_id, request_id) -> surf-video` in the user-sharded `Request` table, initializes a private access policy at version 1 in the 3-region Policy DB, inserts `Video` (`surf-video`) and `Upload` (`vireo-upload-1`) on `surf-video`'s Metadata DB shard, calls S3 `CreateMultipartUpload` for key `originals/surf-video/vireo-upload-1`, saves the returned `s3-upload-1`, and responds `201` with `part_size: 100000000` (at 100 MB per part, even a maximum 256 GB upload needs 2,560 parts, well under S3's 10,000-part cap). Because those three databases do not share a transaction, retries that hit the existing `Request` row idempotently ensure (`INSERT ... ON CONFLICT DO NOTHING`) that the `Policy`, `Video`, and `Upload` rows all exist before returning `201`, and Playback API fails closed if a `Policy` row is absent.

**(3) Request part URLs:** The app calls `POST /v1/uploads/vireo-upload-1/parts` with the part numbers it wants to upload next (and optional per-part SHA-256 checksums).

**(4) Sign locally with part size bounds:** Upload API verifies Maya owns `vireo-upload-1` and locally signs one short-lived (15-minute) presigned `UploadPart` URL per part embedding key, `s3-upload-1`, `partNumber`, the exact signed `Content-Length` (100 MB for full parts, exact remainder for the final part), and any supplied `x-amz-checksum-sha256`, without calling S3. Signing `Content-Length` stops an abusive client from uploading 5 GB into a 100 MB part slot before `/complete` checks total size. If a URL expires before a slow upload finishes, the app requests a fresh URL for the remaining part numbers.

**(5) Direct parallel `PUT`:** The app uploads each 100 MB part straight to S3 and stores the returned `ETag`. If part 7 drops, only part 7 retries. At 150 peak uploads/s × 15 parts, object storage receives 2,250 part `PUT`s/s while Upload API handles only small JSON calls. For global creators uploading tens or hundreds of gigabytes far from Region A, public-internet TCP stalls over high RTT; Vireo terminates upload TLS/QUIC (HTTP/3) at the nearest edge PoP and forwards parts over private backbone links to Region A's object storage (similar to S3 Transfer Acceleration), or ingests into a nearby regional bucket for local transcoding, while still keeping video bytes completely off Upload API servers.

**(6) Request completion:** Once all 15 parts succeed, the app posts the part numbers and ETags to `POST /v1/uploads/vireo-upload-1/complete`.

**(7) Verify and assemble in S3:** Upload API marks `vireo-upload-1` as `completing`, calls `ListParts` to verify every part's ETag and total byte length match the declared file size, and invokes `CompleteMultipartUpload` in part order. S3 joins the parts into one durable multi-zone object with version `object-version-1`.

**(8) Atomic SQL commit:** Upload API confirms the finished object's size and, in a single local SQL transaction, marks `vireo-upload-1` `complete`, inserts `Source` (`source-1`, pointing to key plus `object-version-1`), creates the encoding `Job`, and writes an `Outbox` event so the scheduler discovers it reliably.

**(9) Acknowledge durability:** Upload API returns `202 {"state": "processing"}`. Only now is the upload considered complete: the original sits durably in three availability zones of Region A and its processing job is persisted.

Here is the wire exchange for creating the upload and transferring part 1 (host and signature shortened):

```http
POST /v1/videos
{"request_id": "request-1", "title": "Surf", "size": 1500000000}

201 Created
{"video_id": "surf-video", "upload_id": "vireo-upload-1", "part_size": 100000000}

POST /v1/uploads/vireo-upload-1/parts
{"parts": [1]}

200 OK
{"urls": {"1": "https://<bucket>/originals/surf-video/vireo-upload-1?partNumber=1&uploadId=s3-upload-1&X-Amz-Signature=..."}}

PUT https://<bucket>/originals/surf-video/vireo-upload-1?partNumber=1&uploadId=s3-upload-1&X-Amz-Signature=...
<100 MB of file bytes>

200 OK
ETag: "<ETag for part 1>"
```

### Cloud provider differences for direct uploads

Cloud object stores differ in whether the backend or the client manages the multipart session. [Pre-Signed URLs](../02-identity-and-access/08-presigned-urls.md) details signing internals.

| Provider / mechanism | Who starts and commits multipart | Client upload flow |
| --- | --- | --- |
| **AWS S3 presigned `UploadPart`** (used above) | Backend calls `CreateMultipartUpload` and `CompleteMultipartUpload`. | Client asks backend for presigned URLs per part number and `PUT`s parts to S3. |
| **OCI Pre-Authenticated Request (PAR)** | Client talks directly to OCI Object Storage via a write-scoped PAR URL to start multipart, `PUT` parts, and commit. | Backend issues the PAR, then verifies object existence and size after the client reports completion before saving `Source` and `Job`. |
| **Google Cloud Storage / YouTube / Mux resumable URL** | Backend initiates a resumable upload session and returns one session URI. | Client streams resumable byte chunks (`Content-Range`) to that single URI; GCS exposes the object only once the final byte commits. |
| **Azure Blob Storage SAS** | Client uploads numbered blocks (`Put Block`) and commits a block list (`Put Block List`) using a Shared Access Signature, or backend commits the block list. | Similar to S3 parts, with block IDs replacing sequential part numbers. |

### Recovering from crashes between S3 and SQL

Because S3 and Metadata DB do not share a transaction, every failure point leaves a specific state in `vireo-upload-1` that retries or background sweeps resolve safely:

| Crash or failure point | Durable state left behind | Recovery path |
| --- | --- | --- |
| API crashes during `POST /v1/videos` after writing `Request`, before `Policy` or `Video` | `(user_id, request_id) -> surf-video` exists; downstream rows partial | Retry resolves `surf-video` from `Request` and idempotently upserts `Policy`, `Video`, and `Upload` before returning `201`. Missing `Policy` rows fail closed on playback. |
| API crashes after `CreateMultipartUpload`, before saving `s3-upload-1` | Orphaned S3 multipart upload unused by `vireo-upload-1` | Retry starts a new S3 multipart upload and stores its ID conditionally only if `s3_upload_id` is still null. An S3 lifecycle rule aborts uncompleted multipart uploads after 7 days. |
| Client loses connectivity mid-upload | Partial set of uploaded S3 parts | App checks its local ETag list, requests fresh presigned URLs for missing part numbers, and resumes. |
| API crashes before `CompleteMultipartUpload` | `vireo-upload-1` is `completing`; S3 parts remain unjoined | Client retries `POST /complete` with the same part list. |
| API crashes after S3 step 7, before SQL step 8 | Finished S3 object exists (`object-version-1`), but `source-1` does not | Retry or sweeper inspects the object key and byte size directly (without treating a "no such multipart upload" error from S3 as a failure) and completes step 8. |
| Network drops `202` response after step 8 | `vireo-upload-1` is `complete`; `source-1` and `Job` exist | Retry observes `complete` and returns the idempotent `202` response. |
| Scheduler misses the outbox event | `Job` is saved in SQL, unstarted | Outbox relay retries delivery; scheduler also scans for unstarted jobs. |

### Upload parts versus early-encoding upload segments

Multipart upload parts and early-encoding upload segments solve different problems:

![Comparison of single PUT, byte-cut multipart upload parts, and keyframe-cut upload segments. Single PUT and multipart uploads both assemble one object on completion; multipart parts can cut mid-frame and miss container metadata. Keyframe-cut upload segments carry their own headers so workers can decode arriving segments early.](assets/video-streaming/04-multipart-and-segments.svg)

| Property | Multipart upload part | Upload segment (e.g. Facebook SVE) |
| --- | --- | --- |
| Purpose | Parallel transfer and per-part retry on unreliable links | Start transcoding before the full upload finishes |
| Split boundary | Fixed byte offset (100 MB) | Just before a keyframe, using closed GOPs with its own container metadata |
| Assembly | Object storage concatenates raw bytes into one original | Video tool joins encoded outputs without re-encoding |

A raw byte-cut part can slice directly through a compressed frame and lack the container's file index (which many MP4s store at the end of the file; see [Video Files and Encoding](../04-storage/05-video-files-and-encoding.md)). Even though S3 supports [`GetPart`](https://aws.amazon.com/about-aws/whats-new/2026/11/amazon-s3-supports-reading-parts-multipart-uploads/) to read uploaded parts before completion, a single part is rarely decodable on its own, whereas Google Cloud resumable uploads [expose nothing until finished](https://docs.cloud.google.com/storage/docs/resumable-uploads).

> [!TIP]
> Wait for `CompleteMultipartUpload` before dispatching transcoding unless ultra-fast publish latency for long uploads justifies custom client segmentation. Waiting avoids wasting CPU on cancelled uploads, gives every worker one immutable `object-version-1`, and avoids re-checking replaced part ETags.

### Duplicate file uploads

After the original commits, a background worker can compute its content hash (SHA-256). If another video already stores an identical original, both `Source` rows can reference the same S3 object (protected by reference counting before deletion) while preserving independent owners, policies, and safety checks. Never let a client claim deduplication by sending a hash upfront: an attacker who guesses or learns the hash of a private video could attach that private footage to their own account. Exact file hashing also misses cropped or re-encoded copies; copyright systems instead match perceptual audio/video fingerprints and attach policy blocks without merging files.

### Authoritative schema and key design for uploads

`Video`, `Upload`, `Source`, and `Outbox` rows live in sharded relational SQL (PostgreSQL or MySQL) partitioned by `hash(video_id)`. Placing every record for `surf-video` on one shard lets upload completion commit `Upload`, `Source`, `Job`, and `Outbox` in one local ACID transaction without distributed commit. `Request` rows mapping `(user_id, request_id) -> video_id` partition by `user_id` and commit first so retries resolve the same `video_id` before routing to the video's shard.

A `video_id` carries 64 random bits encoded in 11 URL-safe characters (`surf-video` stands in for readability), enforced unique by the shard primary key. Across 10 billion videos, a random guess has roughly a 1 in 1.8 billion chance of hitting a valid ID (still rate-limit failed lookups, and require private access rules rather than unlisted URLs for confidential videos). Why not shard metadata by `channel_id`? Watch pages receive `video_id` without `channel_id`, and mega-channels would create hot shards. Channel pages instead read a separate derived table keyed by `(channel_id, published_at, video_id)`, updated asynchronously from outbox events.

---

## 5. Parallel transcoding, keyframe alignment, and immutable publishing

### Why single-worker transcoding, unaligned segments, and mutable filenames break

Transcoding a 10-minute video on one worker sequentially cannot meet the 1-to-5 minute standard-definition target, and a 12-hour upload would take hours on a single machine. Splitting the timeline naively breaks adaptive quality switching whenever a segment lacks a standalone starting frame. Storing each 6-second segment as its own object multiplies object-store writes 100× (30,000 `PUT`s/s instead of 300/s). Finally, overwriting filenames on worker retry corrupts playlists and CDN caches whose byte offsets point to the prior file, while a single `status = READY` column lets a finishing worker accidentally un-block a taken-down video.

### The parallel encoding flow

A chunk is a time interval of the original assigned to one worker so many workers share the job; a segment is a 6-second playable piece of a finished rendition. Chunks exist only during encoding; players see only segments. Trace the mechanism on a minimal 2-chunk, 2-rendition example before scaling to `surf-video`:

![Parallel encoding flow: original splits logically into chunks A and B; Workers A and B encode high and low renditions in parallel with keyframes at every segment start; assembly joins halves into one file per rendition; player plays high 1, high 2, then switches cleanly to low 3 and low 4.](assets/video-streaming/05-encoding-flow.svg)

**(1) Divide logically:** The scheduler assigns chunk A (first half) to Worker A and chunk B (second half) to Worker B. The stored original is never physically sliced; each worker reads only the byte ranges it needs.

**(2) Encode in parallel:** Both workers decode their intervals and produce high and low renditions concurrently, cutting wall-clock time roughly in half.

**(3) Align keyframes and segment boundaries:** Both workers follow the exact same keyframe schedule. Every segment starts with a keyframe at identical timestamps across renditions, and every chunk ends cleanly on a segment boundary.

**(4) Assemble one file per rendition:** Assembly joins the encoded halves into one high file and one low file, recording exact segment byte offsets in playlists. Players never see chunk boundaries.

**(5) Switch cleanly during playback:** The player downloads high 1 and high 2, then switches to low 3 and low 4 without stalling because low 3 begins with a standalone keyframe.

### Inspecting and sandboxing untrusted uploads

Before chunking, an inspection task reads the container's index (which may sit at the end of an MP4; [Video Files and Encoding](../04-storage/05-video-files-and-encoding.md)) and records duration, codecs, rotation, and timestamps. Phones often shoot at variable frame rates, so 30 seconds may not hold exactly 900 frames; Vireo splits chunks by presentation timestamp rather than frame count to keep audio and video synchronized. Because malicious files routinely target media decoders, every inspection and transcode task runs in an isolated sandbox with no outbound network access, strict CPU/memory/wall-clock caps, and read/write grants scoped solely to its input original and its unique output path.

### Keyframes, closed GOPs, and why unaligned switches stall

A keyframe (specifically an IDR frame) decodes completely on its own and forbids later frames from referencing pictures before it. Non-keyframes encode compact deltas from nearby frames. A group of pictures (GOP) runs from one keyframe up to the next; in a closed GOP, every frame decodes using only frames inside that same GOP.

Vireo encodes 6-second playback segments with an IDR keyframe every 2 seconds (three closed GOPs of 60 frames each at 30 fps). Trace what happens when Omar switches from 1080p segment 39 to 240p segment 40 at `4:00`:

![Keyframe alignment during playback switch at 4:00: Case A puts IDR keyframe K1 at the start of 240p segment 40 so playback continues without stalling. Case B puts the first keyframe at K37 (4:01.2), so a 60-frame GOP spans segment 39 and 40; frames 1 to 36 depend on undownloaded 240p frame 180 and cannot use 1080p frame 180, leaving 36 unplayable frames (1.2 s stall).](assets/video-streaming/06-keyframes.svg)

**(1) Keyframes are fixed at encode time:** Uploading never alters frames. Workers decode Maya's original and decide exact keyframe placement while encoding each rendition.

**(2) Players decode finished renditions:** Later, Omar's player downloads and decodes the workers' outputs. The player cannot insert keyframes; it depends entirely on what the encoder produced.

**(3) Shared switch point (`4:00`):** In both cases, Omar's player downloaded segment 39 in 1080p (ending at frame 180) and switches to 240p for segment 40. It has neither 240p segment 39 nor 1080p segment 40.

**(4) Case A (aligned keyframe `K1`):** 240p segment 40 starts at `4:00` with IDR frame `K1`, starting a fresh 60-frame closed GOP. The player decodes `K1`, then frames 2, 3, and onward with zero gap.

**(5) Case B (misaligned keyframe `K37` at `4:01.2`):** The first keyframe arrives 1.2 seconds late (`1.2 × 30 = 36` frames into segment 40). Those 36 frames belong to a 60-frame GOP that started at `K157` back in 240p segment 39 (`3:59.2`).

**(6) Missing reference frame:** 240p frame 1 encodes deltas from 240p frame 180, which the player never downloaded.

**(7) Cross-rendition reference is impossible:** The player holds 1080p frame 180, but cannot apply 240p compression deltas to a differently scaled, separately compressed 1080p picture.

**(8) Cascade failure:** Frame 2 depends on frame 1, frame 3 on frame 2, through frame 36. All 36 frames are undecodable, stalling video for 1.2 seconds until `K37` arrives.

Encoders prevent Case B by forcing aligned IDR keyframes at every segment start across all renditions (extra interior keyframes at scene cuts remain fine). More frequent keyframes increase file size because independent pictures compress less tightly than deltas. [Apple HLS authoring rules](https://developer.apple.com/streaming/hls-authoring-specification-for-apple-devices)

### Splitting `surf-video` into 30-second chunks

For `surf-video` (600 seconds), the scheduler creates 20 chunks of 30 seconds for the SD pass (`480p`, `360p`, `240p`) and 20 chunks for the HD pass (`720p`, `1080p`). [YouTube](https://blog.youtube/news-and-events/speed-thrills-tackling-youtube-video/) describes parallel chunked processing and reassembly; the 30-second chunk size is Vireo's chosen balance between latency and overlap cost.

| Unit | Owner | How Vireo defines it |
| --- | --- | --- |
| Upload part | App & Object Storage | 100 MB byte range of the original; storage concatenates parts into one object. |
| Encoding chunk | Scheduler & Workers | 30-second timeline window of the original, processed in parallel across machines. |
| Playback segment | Player & CDN | 6-second interval of one finished rendition, addressed by byte range in a playlist. |

![Chunk 7 encoding trace: stored original splits into 20 chunks; chunk 7 worker seeks back to source keyframe 3:27.4, discards pre-roll frames, keeps 3:30 to 4:00, decodes once into 480p, 360p, and 240p with 2-second keyframes (15 GOPs -> segments 35 to 39), and assembly joins all 20 chunks into one fMP4 file with segments 0 to 99.](assets/video-streaming/07-chunks.svg)

**(1) Immutable original input:** Every chunk task reads `originals/surf-video/vireo-upload-1` pinned to `object-version-1`.

**(2) Keyframe pre-roll:** The source picture at `3:30` may depend on earlier source frames. The chunk-7 worker uses the MP4 index to seek back to the nearest prior source keyframe (here `3:27.4`) and decodes forward, discarding pre-roll frames before `3:30`. [FFmpeg input seeking](https://ffmpeg.org/ffmpeg.html#Main-options)

**(3) Exact half-open window `[3:30, 4:00)`:** Chunk 7 emits frames up to (excluding) `4:00`; chunk 8 emits the frame at `4:00`. Neighboring workers read a few overlapping source bytes, yet produce zero duplicate output frames.

**(4) Output keyframe cadence:** Because each encoder receives reconstructed raw pictures, it emits a fresh IDR keyframe at `3:30` and every 2 seconds thereafter (900 frames / 60 = 15 closed GOPs).

**(5) Shared decode across outputs:** The SD worker decodes chunk 7 once and fans raw frames out to three encoders (`480p`, `360p`, `240p`), writing three intermediate files containing segments 35 through 39 (3 GOPs each). [YouTube's video acceleration paper](https://research.google/pubs/warehouse-scale-video-acceleration-co-design-and-deployment-in-the-wild/) documents sharing one decode across outputs. Audio encodes in a single task to prevent splice clicks.

**(6) Assembly:** Once all 20 chunks finish, an assembly task concatenates chunks 0–19 for each rendition into one file holding segments 0–99.

Chunk size trades wall-clock latency against per-chunk overhead. Suppose 8 minutes of total encode work carries 1 minute of startup and keyframe pre-roll overhead per chunk: 1 chunk takes 9 minutes wall-clock and 9 core-minutes total; 4 chunks take 3 minutes wall-clock (1 + 2) for 12 core-minutes total; 8 chunks cut wait only to 2 minutes while doubling total work to 16 core-minutes. Thirty-second chunks sit near the knee of that curve for multi-minute uploads.

### Two-pass encoding (SD first, HD second)

HD accounts for 76% of rendition bytes and nearly three-quarters of CPU cost. Running an SD pass (`480p`, `360p`, `240p` + audio) ahead of the HD pass (`720p`, `1080p`) lets viewers play the video within minutes while HD continues in the background. Decoding each chunk a second time for the HD pass adds only about 2.5% total compute while isolating SD latency during peaks (Section 8).

### Assembling one fMP4 per rendition and packaging HLS playlists

Once chunks finish, three steps make a video playable: assembly merges chunks into one fragmented MP4 (`fMP4`) per rendition and records an internal JSON segment index; packaging reads those JSON indexes to emit HLS playlists; and publishing updates Metadata DB atomically.

![Storage handoff from assembly to packaging: Video, Package, and Media rows in sharded SQL link to sibling prefixes under media/surf-video/source-1/. Packaging writes main.m3u8 and 720p.m3u8 (containing EXT-X-BYTERANGE 1902000@74310000) by reading 720p-<unique-id>.json produced beside 720p-<unique-id>.mp4 during assembly.](assets/video-streaming/08-assembly-package-layout.svg)

**(1) Database references:** `Video.package_id` points to `hd-package`, whose `Package` row stores `playlist_key` (`main.m3u8`) and references each rendition's `Media` row. Each `Media` row records both `media_key` (the fMP4) and `index_key` (its JSON segment index), along with checksums, encoder version, and `state`.

**(2) HLS packaging output (`hd-package-<unique-id>/`):** `main.m3u8` is the UTF-8 master playlist advertising available codecs, resolutions, bitrates, audio tracks, and relative links such as `720p.m3u8`. `720p.m3u8` is the media playlist specifying `EXT-X-MAP` (decoder initialization bytes), `EXTINF:6.000`, `EXT-X-BYTERANGE:1902000@74310000`, and relative target `../renditions/720p-<unique-id>.mp4`. [RFC 8216 HLS playlists](https://www.rfc-editor.org/rfc/rfc8216#section-4) DASH uses an XML manifest and can share the exact same CMAF-compliant fMP4 files.

**(3) Assembly output (`renditions/`):** Assembly writes `720p-<unique-id>.mp4` (decoder setup data plus all 100 segments) alongside `720p-<unique-id>.json` (start time, duration, offset, length, setup range, codec, and bitrate for all 100 segments). Storing the JSON index lets future packagers build new playlists (for example, adding HD to existing SD tracks, adding AV1 alongside H.264, or emitting a DASH manifest) without re-scanning gigabytes of MP4 bytes.

Audio stays in its own demuxed rendition file rather than being muxed into each video MP4. Demuxing lets all five video renditions share one 9.6 MB audio file instead of duplicating audio bytes five times, and lets creators attach multiple dubbed language tracks without duplicating gigabytes of video.

The same immutable `Package` model handles multi-codec upgrades cleanly. When `surf-video` later crosses the AV1 popularity break-even threshold (Priority 3 in Section 8, sized in Section 14), workers encode AV1 fMP4 renditions from `source-1`, register their `Media` rows, and publish a fresh `Package` (`seq = 3`) whose `main.m3u8` advertises both H.264 (`CODECS="avc1..."`) and AV1 (`CODECS="av01..."`) streams while reusing the existing live H.264 and audio `Media` rows. Hardware-capable players choose AV1 directly from `main.m3u8`, while older devices keep playing H.264 with zero Playback API changes.

<details><summary>Quality verification at chunk joins</summary>Assembly checks total duration, segment count, monotonic timestamps, byte-range bounds, and audio-video sync, verifies every segment begins with an IDR keyframe, and sample-decodes segments with their initialization header to catch corrupt frames. Matching encoder settings and rate-control caps across chunks keeps visual quality steady across joins.</details>

### Local sizing: bitrate ladder and one-file-per-rendition savings

Why pack all 100 segments into one file per rendition instead of writing 100 separate segment objects? At 50 average uploads/s, 6 tracks × 100 segments = 600 segment objects per 10-minute video:

```text
One file per segment    600 objects × 50 uploads/s   = 30,000 object PUTs/s (media alone)
One file per rendition    6 objects × 50 uploads/s   =    300 object creations/s (100× fewer)
```

One file per rendition cuts object creation rates and metadata catalog cardinality by 100×, while HTTP byte-range requests let players and CDNs fetch individual segments cleanly. Here is the full bitrate ladder for `surf-video` (10 minutes):

| Track | Bitrate | 10-minute file size | Share of renditions | Average 6 s segment |
| --- | ---: | ---: | ---: | ---: |
| 1080p video | 5.0 Mbit/s | 375.0 MB | 50.9% | 3.75 MB |
| 720p video | 2.5 Mbit/s | 187.5 MB | 25.4% | 1.875 MB |
| 480p video | 1.2 Mbit/s | 90.0 MB | 12.2% | 900 KB |
| 360p video | 0.7 Mbit/s | 52.5 MB | 7.1% | 525 KB |
| 240p video | 0.3 Mbit/s | 22.5 MB | 3.1% | 225 KB |
| Audio | 0.128 Mbit/s | 9.6 MB | 1.3% | 96 KB |
| **Total (6 tracks)** | **9.828 Mbit/s** | **737.1 MB** | **100%** | |

HD (`720p` + `1080p`) makes up 76.3% of rendition bytes, while keeping `480p` and below plus audio takes only 23.7% (174.6 MB).

### Authoritative schema and key design for metadata and media

![Authoritative sharded Metadata SQL schema for surf-video: Video, Package, Media, and Source rows sit on one shard keyed by hash(video_id) and reference immutable S3 objects by key and object version.](assets/video-streaming/09-metadata-schema.svg)

**(1) Sharded Metadata SQL (`hash(video_id)`):** Holds `Video` (pointing to current `package_id`, monotonic `package_seq`, and fallback `sd_package_id`, plus `channel_id`, `title`, and `deleted_at`), `Package` (`package_id`, `source_id`, `seq`, `playlist_key`, `media_keys`, `replaced_at`), `Media` (`media_key`, `index_key`, `state`, `encoder`, checksums), and `Source` (`source_id`, `number`, `object_key`, `object_version`, validation status, replication status), together with `Upload`, `Job`, `Task`, and `Outbox` rows on the same shard.

**(2) Immutable S3 object layout:** Every attempt writes to a fresh `<unique-id>` path so retries and new encoders never overwrite bytes that a live playlist or CDN cache already references:

```text
originals/surf-video/vireo-upload-1                              (pinned by object-version-1)
work/surf-video/source-1/hd/chunk-07/<unique-id>/720p.mp4        (temporary chunk attempt, 7 d TTL)
media/surf-video/source-1/renditions/720p-<unique-id>.mp4        (immutable finished rendition)
media/surf-video/source-1/renditions/720p-<unique-id>.json       (internal segment offset index)
media/surf-video/source-1/hd-package-<unique-id>/main.m3u8       (package master playlist)
media/surf-video/source-1/hd-package-<unique-id>/720p.m3u8       (package media playlist)
```

### Worker leases, atomic publishing, and video edits

The scheduler and `Job`/`Task` rows operate like a lightweight [workflow engine](11-workflow-engine-as-a-service.md), using [leases and heartbeats](11-workflow-engine-as-a-service.md#task-lease-semantics) to detect crashed workers and retry tasks. Because a paused worker can wake after its lease expires ([Consensus, Leases and Fencing](../06-consistency/05-consensus-leases-and-fencing.md)), every attempt writes a new unique file and the scheduler accepts completions only from the task's current attempt number (matching AWS Step Functions [task token checks](https://docs.aws.amazon.com/step-functions/latest/apireference/API_SendTaskSuccess.html) and Temporal [idempotent activities](https://docs.temporal.io/activity-definition)).

To publish a package (first SD, then HD reusing the same SD fMP4 files plus new 720p/1080p fMP4s), the publisher verifies all referenced files exist in S3, then runs one short SQL transaction on `surf-video`'s shard locking the `Video` row and every referenced `Media` row in deterministic order and checking four guards:

1. The package matches the video's current `Source`, that source passed all required safety/copyright checks, and `deleted_at` is null.
2. Every referenced `Media` row is still `live` (never `deleting`, which prevents racing with Section 9's cleanup job).
3. The new package's `seq` is strictly greater than `Video.package_seq`, stopping a delayed HD job from clobbering a newer package.
4. The publishing task matches the current attempt number and started less than 6 hours ago (the orphan-file GC fence from Section 9).

Inside that same transaction, the publisher inserts the `Package` row, sets `replaced_at` on the prior package, updates `Video.package_id` and `Video.package_seq`, keeps `Video.sd_package_id` pointing to the SD package as a fallback, and inserts a [transactional outbox](https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/transactional-outbox.html) event for search and channel pages. If the publish reply is lost, a retry checks whether that exact package already committed and returns success even if a newer package subsequently took over. Publishing never touches access policy or takedown blocks, which live in a separate store (Section 7).

**Replacing a video after an edit:** Suppose Maya trims `surf-video` to remove a private address. The trimmed file becomes `source-2` and runs through encoding and checks while `source-1` keeps playing (if the address must vanish immediately, add a policy block first). Once `source-2` publishes, Vireo raises `Policy.min_source = 2` and increments the policy version in the Policy DB (Section 7). New playback grants cover only `source-2`, edges reject older `source-1` tokens, and any secondary region lacking `source-2` refuses playback rather than leaking the unedited video.

---

## 6. Adaptive playback, byte-range caching, and delivery scaling

### Why direct range reads, uncoordinated caches, and single-CDN delivery fail

At 208 Tbit/s (83.3M peak concurrent streams, 27.8M segment requests/s), sending even 10% of viewer traffic to object storage demands 20.8 Tbit/s of origin egress. Worse, every segment has a slightly different byte length and offset: if an edge caches exact player `Range` headers, misaligned seeks or segment retries miss already-cached bytes. Under a viral release (100,000 starts/s across 1,000 edge sites), uncoalesced misses send 20,000 simultaneous fetches for the same bytes straight into object storage.

### Playback request flow and client-side adaptive bitrate (ABR)

![Five-step playback flow: Omar's app calls Playback API for a package URL and token, fetches main.m3u8, 720p.m3u8, and byte-range MP4 segments from CDN Edge, and locally picks the next segment's quality from download speed and playback buffer.](assets/video-streaming/10-playback.svg)

**(1) Start session:** Omar clicks Play; his app calls `POST /v1/videos/surf-video/playback`. Playback API checks access policy, selects `hd-package`, signs a short-lived token (Section 7), and returns primary and backup CDN URLs for `main.m3u8`.

**(2) Fetch master playlist:** The player sends `GET` to CDN Edge for `main.m3u8`, learning the available video and audio renditions.

**(3) Fetch rendition playlist:** The player picks a starting quality and fetches its media playlist (such as `720p.m3u8`, plus the audio playlist) from CDN Edge.

**(4) Fetch segments by byte range:** The player sends `GET` with an HTTP `Range` header for each segment's byte offset in the fMP4 (for example, `Range: bytes=74310000-76211999`).

**(5) Choose next quality on the device:** Before fetching the next segment, the player checks its download throughput and how many seconds of video sit ready in its local buffer, then picks the rendition for segment `n + 1`.

| Player action | Where handled | Network activity |
| --- | --- | --- |
| Pause or mute | Local device | None. |
| Seek to `4:03` | Local playlist lookup -> segment 40 (`4:00–4:06`) | Uses buffer if already loaded; otherwise sends one `Range` `GET` for segment 40 (skipping segments 0–39), plus the tiny `EXT-X-MAP` initialization range (~1 KB inside block 0) if this rendition has not initialized yet. Scrubbing previews load tiled storyboard images or keyframe-only I-frame playlists ([Apple HLS scrubbing](https://developer.apple.com/documentation/http-live-streaming/hls-authoring-specification-for-apple-devices)). |
| Switch to `480p` | Local ABR decision | Fetches `480p.m3u8` and its `EXT-X-MAP` initialization bytes once if uncached, then requests subsequent segments from `480p-<id>.mp4`. |
| Enable captions | Local text track selector | Displays embedded captions or fetches HLS WebVTT subtitle playlist and text segments from CDN Edge ([RFC 8216 subtitles](https://www.rfc-editor.org/rfc/rfc8216#section-4.3.4.1)). |

Why does the player choose bitrate rather than a central server? The player observes instantaneous socket throughput and exact buffer occupancy without waiting a round trip for stale server decisions. When Omar's train enters a tunnel, his player drops quality aggressively (canceling an in-flight high-bitrate segment if it will miss the buffer deadline and re-requesting the same segment at 240p) and climbs back up slowly to avoid quality oscillation. In a large Netflix production experiment, buffer-based rate adaptation cut rebuffering by [10% to 20%](http://yuba.stanford.edu/~nickm/papers/sigcomm2014-video.pdf). Six-second segments balance fast ABR reaction against request overhead; shorter segments switch quicker but raise HTTP request rate.

**Meeting the startup latency budget (`< 1 s` p50, `< 2 s` p95):** A naive player spends four serial control round trips before media bytes start downloading (edge TCP/TLS handshake, `POST /playback`, `GET main.m3u8`, and `GET 480p.m3u8`). On a 120 ms mobile RTT, those control hops alone consume ~600 ms before segment 0 arrives. Vireo cuts startup well below 1 second by preconnecting TLS to the edge while Omar browses the feed, returning the token-prefixed CDN URL plus inlined `main.m3u8` (and the opening rendition's init and segment 0 byte range) directly inside `POST /v1/videos/surf-video/playback` for Vireo's own app, and fetching segment 0 at a low starting bitrate (360p/480p, 525–900 KB) in parallel with audio (96 KB):

| Startup step (mobile cellular, ~100–120 ms RTT) | Naive serial player | Optimized Vireo app |
| --- | ---: | ---: |
| Edge DNS + TCP/TLS handshake | 180–250 ms | 0 ms (preconnected on page open) |
| `POST /playback` (API + policy/package lookup) | 100–140 ms | 100–140 ms (returns inlined manifest + seg 0 range) |
| `GET main.m3u8` + `GET 480p.m3u8` (2 serial RTTs) | 200–280 ms | 0 ms (skipped via inlined metadata) |
| `GET` init (`EXT-X-MAP`, block 0) + low-bitrate seg 0 + audio | 250–450 ms | 200–350 ms (parallel fetch, preloaded/cached edge) |
| Hardware decoder init + first IDR keyframe render | 60–100 ms | 60–100 ms |
| **Total time to first frame (p50 typical)** | **~800–1,220 ms** | **~360–590 ms** |

Standard third-party HLS players still follow the normal `main.m3u8 -> 480p.m3u8` URL path while benefiting from preconnected edge caches and low-bitrate opening segments.

### Slicing rendition files into fixed 2 MB edge cache blocks

A segment follows playback time (6 seconds, variable bytes); an edge cache block follows a fixed byte grid (2 MB, numbered from 0). Their boundaries are independent:

![Segment 40 (4:00 to 4:06, bytes 74,310,000 to 76,211,999, length 1,902,000 B) mapped across fixed 2 MB edge cache blocks 37 and 38 of 720p-<unique-id>.mp4, alongside the six aligned renditions of segment 40.](assets/video-streaming/11-segment-cache-blocks.svg)

| Cache block | File byte range (inclusive) | Bytes contributed to segment 40 |
| --- | --- | ---: |
| Block 37 | 74,000,000 to 75,999,999 | 1,690,000 (starting at 74,310,000) |
| Block 38 | 76,000,000 to 77,999,999 | 212,000 (ending at 76,211,999) |

The edge slices every incoming `Range` request onto whole 2 MB blocks (`floor(offset / 2,000,000)`), fetches any missing full 2 MB block upstream, caches it under `(token-stripped path, block number)`, and stitches the requested byte slice (`1,690,000 + 212,000 = 1,902,000` bytes) back to Omar. Cutting across a compressed frame at the 76,000,000-byte cache boundary is harmless because Omar's player receives the complete segment 40 bytes. [NGINX's slice module](https://nginx.org/en/docs/http/ngx_http_slice_module.html) implements this exact fixed-block byte-range cache. Smaller blocks reduce over-fetch waste on tiny audio tracks; larger blocks shrink cache-index metadata and upstream request counts.

### Three-tier cache hierarchy, hit-rate sensitivity, and request coalescing

Edge caches alone cannot protect object storage at 208 Tbit/s across 1,000 global edge sites. Vireo places 10 regional shields between edge sites and object storage so misses from multiple edge sites consolidate in one shared regional cache before touching origin.

![Top: 208 Tbit/s peak viewer traffic passes through edge sites (95% hit -> 10.4 Tbit/s) and regional shields (80% hit -> 2.1 Tbit/s origin); a 1% edge hit-rate drop raises shield traffic 20% to 12.5 Tbit/s. Bottom: request coalescing collapses 20,000 concurrent cold-block requests into 1,000 edge-site fetches and 10 shield fetches to origin.](assets/video-streaming/12-cache-tiers-and-coalescing.svg)

**Local delivery sizing:**

```text
Segment request rate  83.3M peak streams × (2 segs / 6 s)   ≈ 27.8M segment req/s
Edge server fleet     208 Tbit/s / (200 Gbit/s × 60% util)  ≈ 1,740 servers (minimum, before skew/headroom)

Tiered bandwidth funnel (illustrative hit targets):
  Viewer demand       208 Tbit/s                            (100%)
  Edge miss (5%)      208 × 0.05                            = 10.4 Tbit/s to shields
  Shield miss (20%)   10.4 × 0.20                           = 2.08 Tbit/s to origin (1% of demand)
```

Notice the non-linear sensitivity to miss rate: if edge byte hit rate slips by just 1 percentage point (from 95% to 94%), miss rate rises from 5% to 6%, multiplying shield traffic by `6 / 5 = +20%` (from 10.4 to 12.5 Tbit/s).

<details><summary>Cache admission: why edges admit blocks on the second request</summary>In Akamai's web traces, 74% of requested objects were seen only once; tracking first requests in a compact <a href="../09-specialized-structures/01-bloom-filters.md">Bloom filter</a> and writing to disk only on the second request within a window lifted byte hit rate from 74% to 83% while cutting SSD writes by 44% (<a href="https://www.akamai.com/site/en/documents/technical-publication/algorithmic-nuggets-in-content-delivery-technical-publication.pdf#page=8">Akamai study</a>). Similarly, a <a href="https://www.yongyeol.com/papers/cha-youtube-2007.pdf">YouTube trace study</a> observed strong skew (top 10% of videos drawing nearly 80% of views) alongside a deep tail (titles older than a month represented 80% of requested videos and 72% of requests).</details>

**Surviving cold-block miss storms (request coalescing):** When a viral upload launches at 100,000 starts/s spread evenly across 1,000 edge sites and both caches are cold, a 200 ms origin fetch sees `100 starts/s × 0.2 s = 20` concurrent requests for block 0 at every site (20,000 total). Consistent hashing routes all 20 requests for `(path, block 0)` to one cache server inside each site, which opens one upstream fetch and streams incoming bytes to all 20 waiting players as they arrive ([CloudFront request collapsing](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/RequestAndResponseBehaviorCustomOrigin.html#request-custom-request-collapsing)). Ten regional shields apply the same coalescing across edge sites: `20,000 -> 1,000 -> 10` origin reads. Cap waiter queues per key, allow one hedged retry if the primary fetch stalls, and cache transient upstream errors only briefly.

Even a 100% cache hit can saturate one edge server's NIC: 40,000 viewers watching 1080p at 5 Mbit/s consume 200 Gbit/s. Hot blocks therefore replicate across multiple servers inside a site so traffic fans out across NICs.

### Proactive preloading of opening segments

Copying full renditions of predicted popular uploads to every edge wastes petabytes of transit. Preloading only the opening 30 seconds (five segments) of the most common starting tracks (`720p`, `480p`, `360p`, plus audio ≈ 4.5 Mbit/s -> 17 MB raw, ~22 MB rounded to 2 MB blocks) gives first viewers instant startup while later segments populate on demand. For the top 1% of daily uploads (`43,200` titles/day):

| Preload scope | Raw bytes / title | Per edge site / day | Across 1,000 sites / day |
| --- | ---: | ---: | ---: |
| Full bitrate ladder | 737 MB | ~32 TB | ~32 PB |
| Opening 30 s (4 tracks) | 17 MB | ~0.73 TB | ~734 TB |

Target preloads only to regions expecting demand and throttle them automatically whenever live playback traffic rises. Netflix uses off-peak fill windows and peer appliance copies across its [Open Connect](https://openconnect.netflix.com/Open-Connect-Overview.pdf) fleet.

### Multi-CDN steering and cold-cache traffic shifts

Vireo runs its own edge sites alongside commercial CDNs for overflow and regional reach. At playback start, a Steering Service selects a primary and backup CDN URL using viewer proximity, link health, spare capacity, and cache affinity, returning both in the `playlists` array. Supporting players can switch mid-session via [HLS Content Steering](https://developer.apple.com/videos/play/wwdc2021/10141/) or upon Vireo's 8-minute token renewal.

Never dump large traffic slices onto a cold CDN at once. Moving just 10% of peak load (`20.8 Tbit/s`) from a warm CDN (5% miss -> `1.04 Tbit/s` to shields) to a cold CDN (50% miss -> `10.4 Tbit/s` to shields) raises total shield load from `10.4 Tbit/s` to `19.8 Tbit/s`; if the new CDN bypassed shields, its misses alone would send 5× normal peak traffic into object storage. Always point every CDN at the same regional shields, preload popular starts, and ramp traffic gradually while monitoring origin headroom. Under overload, shed load in order: pause preloads first, cap maximum advertised resolution (for example, 480p) on subsequent segments, and refuse new playback starts only as a last resort.

---

## 7. Access control, shared caches, and fast global takedowns

### Why naive auth checks, per-user cache keys, and single-status flags fail

Four traps break naive video access control:

1. Calling Metadata DB on every segment fetch means 27.8M database reads/s, which swamps the database tier.
2. Authorizing only `main.m3u8` leaves raw MP4 segment URLs wide open to link sharing.
3. Embedding a per-viewer signed token inside the CDN cache key breaks cross-viewer cache sharing, turning nearly all 208 Tbit/s into cache misses.
4. Storing encoding state and takedown state in one `Video.status` column allows an in-flight HD encode worker to overwrite `BLOCKED` back to `READY` and resurrect a taken-down video.

### Authoritative schema and key design for access policy

Vireo isolates all access rules in a separate Policy SQL database replicated across three geographic regions (A, B, and C), completely outside Metadata DB. Encoding workers hold zero write privileges on Policy DB.

![Policy DB schema replicated across regions A, B, and C: Policy, Block, and country-scoped PolicyLog rows commit in one 2-of-3 quorum transaction so a copyright block raises Policy.version from 7 to 8 and appends PolicyLog change 500 durably across a region loss.](assets/video-streaming/13-policy-schema.svg)

**(1) Three authoritative tables:** `Policy` (keyed by `video_id`) stores `version`, `visibility` (`public`, `unlisted`, `private`, `deleted`), allowed `countries`, and `min_source` (the minimum `Source.number` Playback API may serve). `Block` (keyed by `(video_id, block_id)`) stores one independent row per takedown (`copyright-block`, safety hold, court order) so lifting one block never accidentally clears another. `PolicyLog` (keyed by monotonic `change_no`) records an ordered stream of `(video_id, countries, min_policy_version)` mutations for CDN edges, where `countries` is `"all"` for global takedowns or privacy changes and a country list (such as `["DE"]`) for regional blocks. Owner policy edits (`PUT /v1/videos/{id}/policy`) require `If-Match: "<version>"` to prevent lost updates.

**(2) 2-of-3 cross-region quorum commit:** Every policy update or staff takedown (`POST /v1/admin/videos/{id}/blocks`, audited) commits `Block`, bumps `Policy.version`, and appends `PolicyLog` in one ACID transaction that waits for WAL durability in at least two of the three regions. Takedowns therefore survive losing an entire region with zero lost blocks.

### Ed25519 path JWTs and token-stripped cache keys

When Omar starts playback, Playback API verifies `Policy`, confirms zero active `Block` rows cover Omar's country, confirms `Package.source_number >= Policy.min_source`, and embeds a signed compact [JWT](../02-identity-and-access/05-jwts.md#2-a-signed-envelope-the-verifier-reads-for-itself) ([RFC 7515](https://www.rfc-editor.org/rfc/rfc7515#section-3.1), [RFC 9864 Ed25519](https://www.rfc-editor.org/rfc/rfc9864#section-2.2)) directly in the CDN URL prefix:

```json
{
  "session": "session-1",
  "expires": "2026-12-01T14:05:00Z",
  "playlists": [
    "https://edge-mumbai.vireo.example/token/<jwt>/surf-video/source-1/hd-package-<id>/main.m3u8",
    "https://cdn-2.example/token/<jwt>/surf-video/source-1/hd-package-<id>/main.m3u8"
  ]
}
```

Because `main.m3u8` and `720p.m3u8` use relative paths (`720p.m3u8`, `../renditions/720p-<id>.mp4`), standard HTTP [relative URL resolution](https://www.rfc-editor.org/rfc/rfc3986#section-5.2.2) automatically carries `/token/<jwt>/` on every playlist and segment request (redact `/token/...` from access logs). The compact JWT (`base64url(header).base64url(payload).base64url(signature)`) carries header `{"alg":"Ed25519","kid":"signing-key-1"}` and payload:

```json
{
  "video": "surf-video", "source": "source-1", "policy": 7,
  "country": "IN", "session": "session-1", "exp": 1796133900
}
```

At the CDN edge, an enforcement gate runs on every request (including cache hits), verifying the Ed25519 signature via the public key for `kid`, checking `exp`, confirming the request path matches `video` and `source`, checking the connection's approximate country matches `country` (allowing mobile IP handoffs without breaking playback; multi-location session abuse stops at renewal), and checking `token.policy >= local_min_policy[video, country]` (combining the global floor for `"all"` with any entry targeting the viewer's `country`). Only after passing that gate does the edge strip `/token/<jwt>` to form the shared cache key:

![Before/after comparison at CDN edge: validating Omar's and Asha's different JWTs at an edge gate then stripping the token maps both requests to one shared cache key for 720p block 37 (Omar misses, Asha hits), whereas leaving the token inside the cache key causes both to miss.](assets/video-streaming/14-token-cache-key.svg)

```text
Incoming request  GET /token/<Omar-jwt>/surf-video/source-1/renditions/720p-<id>.mp4
                  Range: bytes=74310000-76211999
Shared cache keys /surf-video/source-1/renditions/720p-<id>.mp4 | block 37
                  /surf-video/source-1/renditions/720p-<id>.mp4 | block 38
```

[Google Media CDN](https://docs.cloud.google.com/media-cdn/docs/caching) similarly decouples authentication validation from cache key construction.

### Token lifetimes, renewal, and Playback API sizing

Short tokens bound takedown exposure on disconnected edges, yet must not cut off a 2-hour movie. Vireo splits lifetimes by player capability:

| Player class | Token lifetime | Continuation mechanism |
| --- | --- | --- |
| Vireo mobile/web apps | Up to 10 minutes (from policy-read time) | Calls `POST /v1/playback/{session}/token` at minute 8; refreshes expired tokens after long pauses. |
| Legacy/built-in players that cannot swap URLs | Video duration + 1 hour, capped at 6 hours | Starts a fresh session after expiry. |

**Local Playback API sizing and viral hot-key protection:** Renewing 83.3M peak concurrent sessions every 8 minutes (480 s) adds `83.3M / 480 ≈ 174,000` renewals/s on top of `231,000` peak starts/s, for an upper bound of `405,000` req/s (lower in practice because short sessions end before 8 minutes). Stateless Playback API servers verify policies from local read replicas and sign Ed25519 tokens locally in microseconds.

Aggregate QPS is easy to scale horizontally, yet a single viral upload drawing 100,000 starts/s hashes to one Metadata SQL shard and one Policy SQL row. Without caching, that single `video_id` saturates the owning Metadata SQL shard and Policy SQL replica. Playback API therefore caches `(Policy + active Blocks + current Package)` per `video_id` in a short-TTL regional and in-process cache (`2–3 s` TTL, invalidated proactively via `PolicyLog`) paired with singleflight request coalescing so concurrent misses share one database query. Because `replica_lag + cache_age` stays well inside the 10-second freshness cap, hot viral starts collapse from 100,000 DB reads/s down to a handful per second while preserving takedown bounds.

To rotate signing keys, push the new public key to every edge and confirm receipt before signing tokens with it, keeping the old public key until its last token expires. If a private key leaks, revoke its `kid` at every edge immediately so active sessions re-authenticate.

### Tracing a fast global takedown at `14:00:00`

A takedown blocks `video_id` across all sources, packages, playlists, and segments in affected countries.

![Takedown propagation and Gantt timeline: at 14:00:00 Policy DB commits copyright-block (version 7 to 8, change 500). Playback API stops issuing v7 within 10 s; most edges reject Omar's v7 token by 14:00:02 and slow edges by 14:00:40; app tokens expire by 14:10 and legacy tokens by 20:00; edges retain change 500 for 7 hours until 21:00.](assets/video-streaming/15-takedown.svg)

**(1) Commit block (`14:00:00`):** Staff call `POST /v1/admin/videos/surf-video/blocks`. Policy DB atomically inserts `copyright-block`, increments `Policy.version` from `7` to `8`, and appends `PolicyLog` change `500` (`countries = "all"` here) across two of three regions.

**(2) Stop new tokens (`<= 14:00:10`) via heartbeat freshness proof:** A silent Policy DB primary or a stalled replication stream can look "zero transactions behind" if a replica checks only the last policy write timestamp. To prove true freshness, the Policy DB primary updates a tiny heartbeat timestamp row every second. On every read, Playback API computes `policy_age = (now - replica.heartbeat_ts) + cache_entry_age`, anchors every minted token's `exp` to `now - policy_age`, and fails closed (refusing to issue or renew tokens) whenever `policy_age > 10 s`. By `14:00:10`, zero `v7` tokens can be minted.

**(3) Push to edges and reject existing tokens (`~14:00:02`):** Policy Service streams ordered `PolicyLog` entries to every edge, and edges also poll every 10 seconds to close gaps (loading a 7-hour snapshot on cold boot before serving traffic). Most edges set `min_policy[surf-video, "all"] = 8` by `14:00:02` (a lagging edge catches up via poll at `14:00:40`) and immediately reject Omar's `v7` token before touching the cache.

**Why country-scoped `PolicyLog` entries prevent global thundering herds:** Suppose staff add a copyright block restricted to Germany (`countries = ["DE"]`) on a live viral video watched by 2 million viewers in India and the US. If `PolicyLog` bumped a global minimum version for every country, edges would immediately reject all 2 million unaffected viewers, breaking 6-hour legacy players and sending a sudden flood of renewal requests to Playback API. Scoping `PolicyLog` by `countries` lets edges reject only `DE` connections while `IN` and `US` viewers keep streaming uninterrupted until normal minute-8 renewal. For global policy changes that do reject active tokens (such as switching visibility or adding a worldwide block), Vireo's app adds bounded random jitter before retrying renewal on `403`, and stops retrying immediately when Playback API confirms a permanent block.

> [!IMPORTANT]
> Anchor every token's `exp` timestamp to the replica heartbeat freshness time (`now - policy_age`) rather than wall clock at signing. Retaining `PolicyLog` entries at edges for 7 hours covers every 6-hour legacy token plus clock skew, guaranteeing that an edge never evicts a takedown entry while a pre-takedown token remains unexpired.

If one edge loses contact with Policy Service, do not take down healthy edges globally: steer new sessions away from the lagging edge, rely on token expiry as the backstop, or drain/shut down that specific edge if a legal takedown cannot wait.

Other policy updates reuse the exact same version mechanism: switching a video to private bumps the version (`countries = "all"`) so only the owner obtains new tokens; removing `copyright-block` bumps `v8 -> v9`, which edges requiring `>= 8` accept once Playback API verifies no second block remains active. Vireo also sends CDN purge requests, though enforcement never waits for purge completion. Once downloaded into a viewer's local buffer or third-party proxy, bytes cannot be clawed back; for private or paid videos, set `Cache-Control: private, no-store` toward browsers while configuring CDN caching separately ([CloudFront invalidation notes](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/Invalidation.html)).

### DRM for paid videos

Tokens govern who may download bytes; DRM governs who may decrypt them. Paid videos must play across Apple FairPlay, Android/Chrome Widevine, and TV/Edge PlayReady, yet encrypting a separate set of renditions per DRM system would triple storage and fragment edge caches three ways. Using CMAF Common Encryption (`cbcs`), Vireo stores one encrypted fMP4 file per rendition shared across all DRM platforms and CDN caches. Decryption keys live exclusively in a separate key/license service, never in playlists or Metadata DB; each DRM platform's license server wraps and delivers the same content decryption key in its native license format after checking purchase, device, location, and active stream limits. On takedown, the license server stops issuing new licenses; note that previously granted offline licenses can keep decrypting until expiry or the player's next online check ([W3C EME stored licenses](https://www.w3.org/TR/encrypted-media/)), and screen capture via an external camera remains outside cryptographic control.

---

## 8. Encoding queue scheduling and overload control

### Why a single FIFO queue misses startup SLOs during upload bursts

Section 2 sized the encoding fleet to 176,000 cores (70% average utilization for 123,000 average saturated cores). During a 3× upload peak, total encoding demand jumps to 369,000 core-hours/hour, more than double the fleet. In a single FIFO queue, heavy HD jobs and one creator's 12-hour upload (`1,440` chunks per pass) pile ahead of newly uploaded 5-minute clips, pushing standard-definition availability far past its 1-to-5 minute target.

### SD-first capacity reservation and peak backlog math

Separating SD (`1.1` core-hr/footage-hr -> `33,000` avg, `99,000` peak) from HD (`3.0` core-hr/footage-hr -> `90,000` avg, `270,000` peak) lets SD preempt HD on the 176,000-core fleet:

![Left: core allocation across 176,000 cores during 3x peak (99K SD + 77K HD) and average load (33K SD + 143K HD). Right: HD backlog builds at +193K core-hr/hr to 386K after a 2-hour peak, giving a 2.7-hour wait for the last peak job and 7.3 hours to drain completely.](assets/video-streaming/16-encoding-queue.svg)

| Fleet metric (176,000 cores) | During 3× peak (hours 0–2) | After peak (average load) |
| --- | ---: | ---: |
| Cores reserved for SD first | 99,000 (100% met) | 33,000 |
| Cores remaining for HD | 77,000 | 143,000 |
| Arriving HD demand (core-hr/hr) | 270,000 | 90,000 |

Trace a 2-hour 3× peak followed by average traffic:

```text
HD deficit at peak   270,000 - 77,000            = 193,000 core-hr queued/hr
Backlog after 2 hr   193,000 × 2                 = 386,000 core-hr waiting
Wait for last job    386,000 / 143,000 cores     ≈ 2.7 hours before start (FIFO among HD)
Net drain rate       143,000 - 90,000            = 53,000 core-hr/hr
Full queue drain     386,000 / 53,000            ≈ 7.3 hours after peak ends
```

SD meets its 1-to-5 minute target throughout the entire burst. Meanwhile, the last peak HD job waits 2.7 hours before encoding starts, leaving little margin below the 3-hour HD p95 SLO. Any longer peak requires bursting additional worker capacity or relaxing the HD target.

### Priority tiers, per-account fairness, and overload shedding

The scheduler drains four priority classes while reserving a small floor for lower tiers so background work never starves, keeping per-worker prefetch queues short so priority shifts take effect within seconds:

| Priority | Workload |
| --- | --- |
| 1 (Highest) | Required safety/copyright checks and SD pass (`480p` and below) for new uploads |
| 2 | HD pass (`720p`, `1080p`) for new uploads and repairs for actively watched videos |
| 3 | AV1 encoding for popular videos crossing the bandwidth break-even threshold |
| 4 (Lowest) | Codec backfills, quality experiments, and HD recreation for cold videos that regain views |

Three operational guardrails keep the fleet healthy under skew and spikes:

- **Per-account concurrency caps:** Limit simultaneous chunks per account so one 12-hour upload (`1,440` chunks) cannot monopolize the fleet, while permitting bursts into idle slots when other accounts are quiet.
- **Interruptible workers:** Because completed 30-second chunks persist independently to `work/`, spot/preemptible compute instances lose at most one chunk on reclamation; pair them with a baseline pool of dedicated on-demand instances for Priority 1 SD work.
- **Graduated shedding and work-weighted alerts:** Under sustained overload, pause Priority 4 first, then AV1, then spill HD jobs to a second region holding replicated originals. If Priority 1 SD lags, keep originals durable, surface processing-delay notices to creators, and throttle new uploads before ingest buffers fill. Page on oldest queued job age and total waiting core-hours (not raw job count, since one 12-hour upload holds 720× the work of a 1-minute clip). Facebook's [SVE paper](https://sns.cs.princeton.edu/assets/papers/2017-sosp-huang.pdf#page=13) applies similar priority deferral under peak load.

Custom video coding ASICs drastically reduce software fleet size: [YouTube](https://blog.youtube/inside-youtube/new-era-video-infrastructure/) reported 20× to 33× higher compute efficiency from its custom video transcoding units compared with earlier software pipelines. Always benchmark cost at identical perceptual video quality and budget for hardware failure rates.

---

## 9. Storage lifecycle, safe cleanup, and video deletion

### Why keeping every copy hot multiplies storage cost, and naive cleanup breaks playback

Section 2 showed `9.7 PB/day` (`3.5 EB/year` logical, `6.3 EB/year` with `5+4` erasure coding) of new media. Keeping every original and HD rendition in hot object storage forever drives storage costs past `$31.7M/month` after just one year. Yet deleting all renditions and archiving the original breaks playback: restoring from cold archive storage like S3 Glacier Deep Archive takes [12 hours standard or 48 hours bulk](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html), leaving viewers staring at an error screen. Conversely, re-encoding a full year of lost renditions (`1.08 billion` core-hours) using Vireo's `53,000` average spare cores would take `2.3 years`.

### Tiering policy and the HD break-even calculation

Vireo keeps originals in cold archive after 30 days, removes cold HD after 90 unwatched days, and preserves `480p` and below in hot storage for the entire lifetime of the video:

![Four lifecycle phases for surf-video: first 30 days all copies stay hot; after 30 days the 1.5 GB original archives; after 90 unwatched days 720p and 1080p (563 MB) are safely removed while 480p and below (175 MB) stay playable; if popularity returns (20 views/day), the original restores and HD recreates while viewers watch 480p.](assets/video-streaming/17-storage-over-time.svg)

Never archive an original until its encoding jobs and second-region copy have completed. Keep the original rather than deleting it: re-encoding from a compressed rendition compounds generation loss and prevents future codec upgrades. YouTube's [accelerator paper](https://research.google/pubs/warehouse-scale-video-acceleration-co-design-and-deployment-in-the-wild/) applies the same popularity-weighted compute-versus-storage trade-off.

**Local break-even math (keep HD vs. delete and recreate):** One hour of `720p` + `1080p` (`7.5 Mbit/s`) occupies `3.375 GB`. At illustrative assumed prices of `$9/TB-month` (`$0.009/GB-month`) for hot logical storage and `$0.02/core-hour` for encoding:

```text
Keep HD hot          3.375 GB × $0.009/GB-mo      = $0.030/month per video-hour
Recreate HD          3.0 core-hours × $0.02       = $0.060 one-time (before archive restore fees)
Break-even horizon   $0.060 / $0.030              ≈ 2 months
```

Waiting 90 days without views avoids thrashing (repeatedly deleting and recreating HD), and requiring a threshold such as 20 views in a single day before triggering archive restore + HD re-encode avoids spending restore and compute fees for one stray view. Meanwhile, `480p` and below use only 23.7% of rendition storage and serve viewers immediately throughout the 12-to-48-hour archive restore.

### Removing HD safely without racing publishing or active viewers

Deleting HD files directly while viewers hold live playlists causes mid-video playback failures, and uncoordinated cleanup can delete a file at the exact millisecond a publisher links it into a new package. Vireo enforces a four-step protocol:

1. **Publish an SD-only package first:** Build new playlists pointing to the existing live SD fMP4 files (zero media copying) and publish with a higher `package_seq` so all new sessions stop referencing HD.
2. **Wait 7 days:** Retain the replaced HD package and its files for 7 days, exceeding the 6-hour maximum legacy token lifetime and preserving a fast rollback window.
3. **Lock and transition `live -> deleting`:** In one shard transaction locking the `Video` row and candidate `Media` rows in the exact same lock order used by publishing, confirm no file is referenced by `Video.package_id`, `Video.sd_package_id`, or any `Package` with `replaced_at` within the last 7 days. Mark eligible `Media` rows `deleting` and commit.
4. **Sweep S3 and purge caches:** Delete the objects from S3 idempotently, update rows to `deleted`, and issue edge cache purges. Never transition a `deleting` row back to `live` (bytes may already be gone); rollbacks within the 7-day grace window simply publish a new higher-sequence package referencing still-`live` HD rows.

**Orphaned files from failed worker attempts:** A crashed worker may leave files in `media/` with no `Media` or `Package` row. Cleanup cannot delete brand-new unreferenced objects immediately because a healthy worker might be about to commit its row. Vireo pairs two strict time bounds (the same pattern used in [Object Storage](08-object-storage.md#protecting-an-object-while-its-being-uploaded)): every assembly or publishing attempt must commit within 6 hours of its recorded DB start time (never reusing unsaved playlist folders from prior attempts), and orphan cleanup touches only unreferenced `media/` objects at least 24 hours old (an 18-hour safety margin for clock drift and slow transactions; halt cleanup if cluster clocks drift).

Discrete-event simulations of 100,000 high-overlap runs quantify all three invariants:

| Race tested (100,000 simulated runs) | Broken packages without guard | Broken packages with guard |
| --- | ---: | ---: |
| Concurrent publish vs. HD cleanup (shared row locks) | 66,743 | **0** |
| Retry reusing unsaved playlist folder (unique folder per attempt) | 4,264 | **0** |
| Long worker pause vs. orphan GC (6 h commit fence + 24 h GC age) | 4,338 | **0** |

Temporary files under `work/` carry an S3 7-day expiration lifecycle rule; never put automatic TTL expiration on `media/`, because retained packages can reference years-old SD files.

### Soft deletion and 30-day recovery

When Maya calls `DELETE /v1/videos/surf-video`, the API writes `visibility = deleted` and bumps `Policy.version` in Policy DB first (stopping playback globally), then records `deleted_at` in Metadata DB (stopping any new package publication) and enqueues job cancellation; a background reconciler finishes the second step if a crash splits them. Maya can restore the video within 30 days unless blocked by staff. After 30 days, permanent deletion checks legal holds and shared-original references, removes originals, renditions, playlists, captions, and thumbnails, clears caches, and emits deletion events to downstream services (and reapplies deletions if backups are later restored).

---

## 10. Playback telemetry: view counts and watch progress

### Why updating SQL per heartbeat collapses

Players send `POST /v1/playback/{session}/events` every 30 seconds carrying `(session_id, video_id, event_seq, position_sec, bitrate, rebuffer_ms)`. At 83.3M peak concurrent streams, that produces 2.8M events/s. Incrementing a `videos.views` counter row per request creates extreme write contention on viral videos, and writing watch progress every minute for 30% of active streams produces `83.3M × 0.30 / 60 = 417,000` database writes/s.

### Partitioned event log, approximate views, and batched progress

The Event Service verifies the session token and appends events asynchronously into a partitioned [Kafka](../14-kafka/01-topics-partitions-and-the-log.md) log. Playback never blocks if telemetry fails or drops events. Downstream consumers deduplicate retried heartbeats by `(session_id, event_seq)`:

- **View counts:** Stream aggregators apply product view-definition rules (for example, minimum watch duration), fold batches per video across partitions, and publish approximate public counts asynchronously ([Counters and Analytics](13-counters-and-analytics.md#13-counting-each-event-once)). Creator payouts and ad billing must use separate bot-filtered, audited pipelines rather than the approximate public counter.
- **Saved watch progress:** Keyed by `(user_id, video_id)`. Buffering progress in a fast cache and flushing batches every 5 minutes cuts persistent DB writes 5× (from 417,000/s to ~83,000/s), supplemented by best-effort immediate flushes on pause or app exit (accepting loss of the last few minutes if a cache node crashes). When one account watches on two devices, order writes by server receipt time (ignoring unreliable device clocks) while enforcing monotonic `event_seq` inside each session so a delayed packet never rewinds newer progress.

Retain raw playback events only as long as needed for analytics, quality debugging, and billing reconciliation, with strict access controls because viewing history is personal user data.

---

## 11. Multi-region replication and disaster recovery

### Why single-region origins fail availability and naive failover leaks edits

If Region A suffers a full outage, cached blocks at global CDN edges keep playing briefly, yet every cache miss (2.1 Tbit/s steady state, surging higher as caches cool) and every new playback session fails unless Region B can serve metadata, policies, and origin media. Naive failover creates a subtler danger: if Maya trimmed private info in `source-2` just before Region A failed, letting Region B silently fall back to its older `source-1` copy leaks the removed footage.

### Active-passive media regions with a 3-region Policy quorum

Region A accepts uploads, encoding writes, and metadata mutations; Region B holds warm playback APIs, replicated metadata, and selectively replicated media; and Policy SQL spans regions A, B, and C with 2-of-3 quorum commits.

![Normal operation vs Region A failure: Region A replicates metadata, originals (15 min target), all SD files, and recent 30-day HD files asynchronously to Region B while Policy SQL spans A, B, and C. After A fails, Policy quorum continues on B and C; B serves HD for recently watched videos and SD fallback for surf-video only if source >= min_source, taking over metadata writes after A's lease expires.](assets/video-streaming/18-regions.svg)

| Data asset | Replication strategy | Exposure if Region A is destroyed |
| --- | --- | --- |
| Policy and blocks | Synchronous 2-of-3 quorum across A, B, C | Zero committed takedowns or policy edits lost. |
| Metadata DB | Asynchronous replication A -> B | Last few seconds of mutations. |
| Originals | Asynchronous A -> B (15-min target) into archive tier (`+6.5 PB/day`) | Uncopied recent uploads (~45,000 videos at 50/s × 900 s); Vireo's app retains the local upload until confirmed in B. |
| 480p and below | Asynchronous A -> B for every video (`+0.75 PB/day` raw) | Uncopied brand-new uploads (recreatable if original reached B). |
| 720p and 1080p | Copied to B only for videos watched in the last 30 days | Cold videos degrade cleanly to 480p in B until HD recreates. |
| Playback events | Asynchronous Kafka mirror A -> B | Recent heartbeats (minor drift in counts/saved positions). |

Waiting for synchronous cross-region original writes would cut upload loss to zero, but adds cross-region latency to every upload and halts uploads whenever the cross-region link degrades.

### Region B playable-packages index and five-step failover runbook

Region B maintains a local derived index of playable packages, inserting a package only after verifying every file in `media_keys` has finished copying to Region B's object storage. On playback in Region B, Playback API checks Policy DB (still writable via B + C quorum) and selects the newest complete package in B whose `Source.number >= Policy.min_source`. If `hd-package` was not copied (like cold `surf-video`), B serves `sd-package`; if no copied package satisfies `min_source` (such as an uncopied `source-2` trim), B fails closed and refuses playback.

**Failover runbook when Region A goes down:**

1. **Shift playback and shield origin to B:** Route Playback API and regional shields to Region B's object storage (provisioned for at least 2.1 Tbit/s plus extra cold-miss surge from lost Region A shields; validate regularly with live traffic drills).
2. **Fence Region A before promoting metadata writes:** Wait until Region A's database write lease expires plus clock-skew allowance, then promote Region B as metadata leader with a higher fencing term so A rejects stale writes if it recovers ([Multi-Region and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md)).
3. **Reconcile metadata against storage and Policy DB:** Compare replicated rows against copied package files and Policy DB; republish any lost package pointer with a higher `package_seq` and prompt creators to re-upload missing originals.
4. **Resume encoding in B:** If the 176,000-core fleet splits 50/50 across A and B, Region B holds 88,000 cores: enough for average SD (`33,000`) but short of peak SD (`99,000`) and total average (`123,000`), so HD queues until extra compute scales up.
5. **Controlled failback:** When A recovers, bring its Metadata DB online strictly read-only, replicate B's writes back, reconcile, and schedule a planned cutover. Never run dual active metadata writers.

What if two of the three Policy DB regions fail simultaneously? Policy DB cannot commit changes or prove freshness, so after 10 seconds Playback API stops issuing or renewing tokens while existing edge tokens play out until expiry (failing closed protects takedowns; loosening this for public videos is a deliberate business decision to settle before an outage).

---

## 12. Full evolved architecture and end-to-end lifecycle

Every component below has now been justified by a specific bottleneck or correctness invariant from Sections 4 through 11. Five isolated planes ensure that upload spikes, encoding backlogs, and telemetry outages never degrade active playback.

![Full evolved Vireo architecture across five planes: Upload & Metadata (Upload API, sharded Metadata SQL, Object Storage), Async Processing (Scheduler, 176K-core sandboxed Transcode Workers, Lifecycle GC), Delivery (CDN Edges with JWT gate and 2 MB cache, 10 Regional Shields), Access Policy (Playback API + Steering, 3-region Policy SQL, Policy Service, DRM License), and Telemetry (Event Service, Kafka, View Counters, Watch Progress, Outbox-driven Channel Pages/Search).](assets/video-streaming/19-evolved-architecture.svg)

**(1) Upload and ingest plane:** Maya's app sends metadata JSON to Upload API and `PUT`s 15 × 100 MB parts straight to Object Storage via presigned URLs. Completion commits `Upload`, `Source`, `Job`, and `Outbox` atomically on `surf-video`'s Metadata SQL shard.

**(2) Async processing and lifecycle plane:** Scheduler dispatches prioritized, lease-protected 30-second chunk tasks to sandboxed workers (176,000 cores). Workers write immutable fMP4 renditions, JSON indexes, and HLS playlists, publishing SD then HD via fenced SQL transactions. Lifecycle GC archives 30-day originals and safely removes 90-day unwatched HD under shared row locks.

**(3) Delivery plane:** CDN Edge Sites enforce JWT signatures and policy versions at the gate, strip tokens to cache shared 2 MB blocks, and coalesce misses through 10 Regional Shields before hitting Object Storage (`208 -> 10.4 -> 2.1 Tbit/s`).

**(4) Access policy plane:** Three-region Policy SQL commits blocks and privacy changes via 2-of-3 quorum; Playback API reads fresh policies (`<= 10 s`), selects packages from metadata read replicas, and signs Ed25519 JWTs; Policy Service pushes ordered `PolicyLog` changes to edges within seconds.

**(5) Telemetry and derived views plane:** Event Service ingests `2.8M` heartbeats/s into Kafka for approximate view counts and 5-minute batched watch progress; Metadata SQL outbox feeds Channel Pages and Search asynchronously.

### End-to-end lifecycle trace of `surf-video`

1. **Upload:** Maya calls `POST /v1/videos` (`request-1`, 1.5 GB) -> receives `surf-video` and `vireo-upload-1`. She fetches 15 presigned URLs, `PUT`s 15 × 100 MB parts directly to S3, and calls `/complete`. Upload API verifies `ListParts`, runs `CompleteMultipartUpload` (`object-version-1`), and commits `source-1`, `Job`, and `Outbox` in one shard transaction (`202 processing`).
2. **SD publish:** Inspection verifies container metadata. Twenty Priority 1 chunk tasks decode once per 30-second window into `480p`, `360p`, `240p` with 2-second IDR keyframes; audio encodes in one task. Assembly writes immutable fMP4s + JSON indexes; packaging writes `sd-package` playlists. After safety/copyright checks pass, publishing commits `Video.package_id = sd-package` (`seq = 1`) and `sd_package_id = sd-package`.
3. **HD upgrade:** Twenty Priority 2 chunk tasks produce `720p` and `1080p`. Packaging writes `hd-package` reusing the live SD fMP4 keys plus the new HD keys; publishing bumps `Video.package_id = hd-package` (`seq = 2`).
4. **Adaptive playback:** Omar clicks Play (`POST /v1/videos/surf-video/playback`). Playback API verifies Policy `v7` (`<= 10 s` old), reads `hd-package`, and returns Mumbai edge and backup CDN URLs embedding an Ed25519 10-minute JWT. Omar's player fetches `main.m3u8`, `720p.m3u8`, and segment 40 (`74,310,000–76,211,999`), which the edge stitches from shared cached 2 MB blocks 37 and 38 after validating and stripping his JWT. When his train hits 0.6 Mbit/s, the player switches to `240p` at segment 41's IDR keyframe, renews its JWT at minute 8, and posts 30-second heartbeats to Kafka.
5. **Takedown (`14:00:00`):** Staff insert `copyright-block` in Policy SQL (`v7 -> v8`, `PolicyLog` change `500`, 2-of-3 quorum). Playback API denies new starts and renewals by `14:00:10`; edges apply change `500` by `14:00:02` and reject Omar's `v7` token before checking cache.

### Summary of peak access patterns

| Operation | Peak rate | Path |
| --- | ---: | --- |
| Media segment `GET` | 27.8M/s (`208 Tbit/s`) | Player -> CDN Edge -> Regional Shield -> Object Storage (1% miss) |
| Playback start or token renew | Up to 405K/s | Player -> Playback API -> Policy SQL (<=10 s) + Metadata read replica |
| Playback heartbeat | 2.8M/s | Player -> Event Service -> Kafka -> Counters & Watch Progress |
| Upload control (`POST /videos`, `/parts`, `/complete`) | 150/s each | App -> Upload API -> Metadata SQL (+ Policy SQL on create, S3 on create/complete) |
| Direct part upload (`PUT`) | 2,250/s (`1.8 Tbit/s`) | App -> Object Storage (bypasses API servers) |
| Policy / takedown mutation | ~12/s avg (assumed) | Admin/Owner -> Policy API -> Policy SQL (2-of-3) -> Policy Service -> Edges |

### Summary of authoritative stores, derived views, and consistency

| Store or view | Role | Consistency & durability | Degraded behavior |
| --- | --- | --- | --- |
| Object Storage originals | **Authoritative** | 3-zone durable on ack; async Region B (15 min target) | Uncopied uploads lost on Region A loss; restore archive or re-upload |
| Metadata SQL (`Video`, `Source`, `Upload`, `Media`, `Package`, `Job`, `Task`) | **Authoritative** | Local ACID per `video_id` shard; async copy to B | B serves playable packages; writes wait for A lease expiry |
| Policy SQL (`Policy`, `Block`, `PolicyLog`) | **Authoritative** | 2-of-3 cross-region quorum; API freshness <= 10 s | If 2 regions fail, stop minting tokens after 10 s; old tokens expire |
| Renditions, JSON indexes, playlists | **Derived (keep durable)** | Immutable files; `live` state locked against GC | Re-encoding 1 yr takes 2.3 yrs spare CPU; store durably |
| Edge & shield 2 MB block caches | **Derived** | Token-free key `(path, block)` | Clearable without data loss; cold misses surge origin |
| Edge `min_policy` table | **Derived** | Ordered country-scoped `PolicyLog` + 7-hr boot snapshot | Lagging edge bounded by token expiry (or drained if urgent) |
| Playback API policy/package cache | **Derived** | 2–3 s TTL + singleflight + `PolicyLog` invalidation (`replica_lag + cache_age <= 10 s`) | Falls back to replica read; fails closed if heartbeat lag exceeds 10 s |
| Region B playable-packages index | **Derived** | Added only after all `media_keys` verified in B | Falls back to SD; refuses if `< Policy.min_source` |
| Channel pages, Search, View counts, Progress | **Derived** | Eventual via Outbox / Kafka | May lag seconds/minutes; Playback API always re-checks Policy |

### Identifiers and concurrency fences

| Identifier | Minted by | Race or bug it prevents |
| --- | --- | --- |
| `request_id` | Client app | Retried `POST /v1/videos` creating duplicate videos |
| `object-version-1` | Object storage | Worker reading overwritten bytes at the same original key |
| Task `attempt` number | Scheduler | Paused worker committing stale output after lease takeover |
| Output `<unique-id>` | Worker | Retry or new encoder overwriting live/cached media or playlists |
| `package_seq` | Metadata SQL | Delayed HD publish overwriting a newer package |
| `policy_version` | Policy SQL | Old viewer JWT working after edge applies a takedown |
| `(session_id, event_seq)` | Player | Retried heartbeat double-counting views or rewinding progress |

### Technology choices summary

| Component | Key requirement | Primary choice | Viable alternative |
| --- | --- | --- | --- |
| Media bytes | Exabyte durability, multipart, range reads | [Object storage](08-object-storage.md) | Managed cloud store (S3/GCS/OCI) at smaller scale |
| Metadata | Single-video ACID transactions, ID lookups | PostgreSQL / MySQL sharded by `video_id` | Distributed SQL (Spanner / CockroachDB) |
| Policy | 2-of-3 cross-region quorum, bounded read staleness | 3-region consensus SQL | Single-region primary if takedowns may pause during regional outage |
| Policy fan-out | Ordered log, boot snapshots, per-edge ack tracking | Regional Policy Service reading `PolicyLog` | Managed CDN KV store if propagation SLA is verifiable |
| Task orchestration | Persistent progress, leases, 4 priorities | SQL `Task` rows + custom scheduler | Dedicated [workflow engine](11-workflow-engine-as-a-service.md) |
| Telemetry stream | Multi-million/s ingest and replay | [Kafka](../14-kafka/01-topics-partitions-and-the-log.md) | Managed event streaming (Kinesis / Pub/Sub) |

---

## 13. Failure modes and observability

| Observed symptom | First checks and safe remediation |
| --- | --- |
| **New uploads stuck in `processing`** | Check oldest task age, queued core-hours by priority, and safety-check latency. Verify outbox relay vs. scheduler pickup. If Priority 1 SD lags, pause Priority 3/4 and add workers (Section 8). If isolated to one video, inspect its failed task for malformed frames or unsupported codec. |
| **Playback freezes at quality switch** | Identify failing segment index and the two renditions involved. Verify both segments start with aligned IDR keyframes, closed GOPs, matching timestamps, and valid `EXT-X-MAP` init headers. Halt the offending encoder deploy and publish a repaired package with higher `package_seq`. |
| **One rendition errors at the same timestamp for everyone** | Compare S3 object size/checksum against its `Media` row, then fetch that byte range from origin and multiple edges. If origin matches and an edge differs, evict that block and inspect edge disk/RAM. If origin is corrupt, stop any rogue writer, publish a package excluding the bad rendition, and re-encode to a new `<unique-id>` (never repair in place while cached). |
| **Origin bandwidth spikes abruptly** | Inspect edge and shield byte hit rates plus recent CDN config deploys. Compare cache keys of two viewers requesting the same block; roll back immediately if tokens leaked into cache keys. Also check block-size changes, uncoalesced misses, or sudden multi-CDN traffic shifts; pause preloads and cap max resolution if origin saturates. |
| **Rebuffering rises in one metro** | Slice metrics by edge PoP, ISP, CDN, and player version. Drain traffic gradually off a single degraded edge. If an ISP peering link is congested, moving to another edge on the same link will not help; steer to an alternate CDN path or cap bitrate there while guarding neighboring PoPs from overload. |
| **Long videos fail at minute 10** | Look for `401/403` expired-token clusters at `t = 600 s`. Audit renewal API errors, app client versions, and clock skew; confirm legacy non-renewing players receive 6-hour tokens. Never blindly switch every app to 6-hour tokens, which widens takedown exposure. |
| **Taken-down video still plays** | Log request edge, timestamp, token `policy` version, and `exp` (never log raw JWTs). Verify whether the edge applied `PolicyLog` change `500` and loaded its startup snapshot, and confirm Playback API obeyed the 10-second policy freshness cap. Drain/shut down any lagging edge for urgent takedowns. If the edge already rejects requests, the copy is locally buffered, offline DRM, or a duplicate upload under a different `video_id`. |
| **New encoder deploy produces visual artifacts** | Halt rollout and query `Media.encoder` to enumerate affected videos. Republish prior `live` files (or fallback `sd_package_id` if unaffected and `>= min_source`) with a higher `package_seq`, then re-encode bad files with the stable encoder. Add perceptual sample checks, not just duration checks. |
| **HD files disappear while viewers watch** | Pause Lifecycle GC immediately. Find current or `< 7 d` replaced packages referencing missing keys; publish `sd_package_id` (if valid and `>= min_source`) with a higher `package_seq` while recreating HD from the original. Audit cleanup queries and row-lock ordering before restarting GC. |
| **Original file missing or corrupted** | Pause GC, check exact `object_version` on `Source`, and verify Region B's archive copy before restoring. If no clean copy exists, check shared-hash `Source` rows and contact the creator; never silently substitute a compressed rendition as the original. Existing renditions can stay playable during investigation. |
| **Policy DB cannot commit writes** | Confirm whether 2 of 3 regions are reachable. Never record a takedown solely in an ephemeral cache. For urgent legal blocks, push a temporary emergency path block directly to all edges and commercial CDNs, then replace it with a durable Policy DB commit once quorum returns. |
| **Primary Region A fails** | Confirm Policy quorum on B + C and verify Region B storage bandwidth and playable packages. Serve playback from B, wait for A's write lease expiry before promoting B's Metadata DB, reconcile recent uploads/packages (Section 11), and keep returning Region A read-only until planned failback. |

<details><summary>Diagnostic drill 1: After a CDN configuration push, edge hit rate plunges from 95% to 12% and origin bandwidth jumps 18× even though traffic volume is flat. What is the single fastest thing to inspect?</summary>Inspect the normalized edge cache key for two different viewers requesting the same 720p block. A sudden collapse in hit rate across all popular videos with flat demand almost always means the per-viewer <code>/token/&lt;jwt&gt;</code> prefix (or a query parameter) stopped being stripped before cache lookup, destroying both cache sharing and request coalescing. Roll back the CDN config immediately and cap max playback bitrate until caches re-warm.</details>

<details><summary>Diagnostic drill 2: Staff add a copyright block at 14:00:00, yet at 14:03:00 an audit probe confirms one healthy edge PoP still served a 720p segment with a version 7 token. Where are the two places this bug can live?</summary>(1) The edge PoP stopped receiving or polling <code>PolicyLog</code> updates (or booted without loading its 7-hour snapshot), so its local <code>min_policy[surf-video]</code> stayed below 8 while the 10-minute app token had not yet expired; or (2) the edge ran cache lookup before token/policy enforcement, serving cached block 37 without checking the token's policy version.</details>

### Key metrics and synthetic checks

| Signal | What it catches |
| --- | --- |
| Startup latency, rebuffer ratio, error rate, and bitrate (sliced by device, ISP, PoP, CDN) | Regional peering saturation or broken player releases hidden by global averages. |
| Edge and shield hit rates (by bytes and requests) | Cache-key regressions, cold shifts, or broken coalescing before origin saturates. |
| Peak egress on hottest edge server, PoP, and peering link | Single-site NIC exhaustion while aggregate CDN capacity looks green. |
| Oldest task age and waiting core-hours by priority tier | True compute backlog (accurate across mixed 1-minute and 12-hour uploads). |
| Sample-decode and checksum failures by worker pool and `encoder` version | Faulty hardware or bad codec deploys before catalog damage spreads. |
| Max `PolicyLog` replication lag and last applied `change_no` per edge | Exact worst-case takedown enforcement window across every PoP. |
| Token renewal error rate and rejected stale-policy counts | Broken client refresh logic vs. expected takedown rejections. |
| Missing objects referenced by live or `< 7 d` packages; `deleting` anomalies | Cleanup race bugs (halt GC on any count `> 0`). |
| Oldest original awaiting Region B replication | Live RPO exposure for recent uploads. |

Run continuous end-to-end synthetic probes from multiple metros: upload a test clip, verify SD and HD publish, play across a bitrate switch, apply a test block, and verify every edge rejects the active token within SLA. A `200 OK` from the API alone never proves the data plane or edge gate worked.

---

## 14. Evolution, cost model, and team boundaries

### Growth stages and zero-downtime migration playbooks

Build one stage at a time as measured triggers appear, keeping `video_id` immutable and access rules separated from processing from Stage 1 onward.

![Schematic four-stage growth staircase: Stage 1 single MP4 (1K hr/day) -> mobile rebuffering -> Stage 2 managed ABR ladder (100K hr/day) -> slow jobs and origin load -> Stage 3 parallel chunks, immutable packages, shields, multi-CDN (10M hr/day) -> CDN spend exceeding 5M hr/day -> Stage 4 own edge PoPs, storage tiering, and Region B (1B hr/day).](assets/video-streaming/20-growth-stages.svg)

| Stage | Example daily viewing | Core stack | Trigger to advance |
| --- | ---: | --- | --- |
| 1. Single MP4 | 1,000 hr (`1.1 TB/d`) | Object storage, one MP4, commercial CDN, separate access rules | Mobile users stall on a single bitrate. |
| 2. Managed ABR | 100,000 hr (`113 TB/d`) | Managed encoder, bitrate ladder, HLS playlists | Long uploads process too slowly; managed service lacks custom controls. |
| 3. Chunks & shields | 10M hr (`11.3 PB/d`) | Parallel 30 s chunks, immutable packages, shields, multi-CDN | Delivery bills and petabyte storage growth justify custom infrastructure. |
| 4. Own edges & DR | 1B hr (`1.125 EB/d`) | Own edge PoPs + commercial overflow, storage tiering, priority queues, Region B | Continuous optimization (AV1, custom ASICs, regional PoP expansion). |

**Five zero-downtime migrations:**

- **Single MP4 to immutable packages:** Add `Source`, `Package`, and separate `Policy` rows while serving the old MP4; dual-write access changes and reconcile diffs; verify old MP4 playback checks the new `Policy` (preventing rollback from undoing a takedown); transcode and shadow-test packages; ramp new sessions by player and region without disrupting active plays; retire legacy writers only after zero active MP4 sessions remain and retain the original MP4 as `source-1`. Never treat a shared legacy `status` column as authoritative during dual-write.
- **Rolling out a new encoder or playlist format:** Encode a diverse shadow corpus unpublished and verify visual quality, keyframes, file sizes, and device decode compatibility; canary a small percentage of uploads with higher `package_seq` and fresh `<unique-id>` filenames; keep old `live` files through the rollback window (rolling back also increments `package_seq`); backfill high-traffic older videos at Priority 4 only if future views justify archive restore and encode cost.
- **Enabling edge token enforcement:** Issue new JWTs in shadow mode while legacy auth stays authoritative; verify edges log diffs (redacting tokens) and confirm zero tokens leak into cache keys or shield requests; deploy `PolicyLog` streaming plus 7-hour boot snapshots and test restarts and lagging edges; enable enforcement for test accounts, then small traffic slices; pass a live urgent-takedown drill across every CDN before full cutover.
- **Onboarding a new CDN:** Verify byte-range slicing, path tokens, token-stripped cache keys, `PolicyLog` enforcement, and purges in staging; point the new CDN at existing regional shields, preload popular opening segments, and ramp new sessions slowly while watching shield and origin egress; keep full fallback capacity on the incumbent CDN until steady state.
- **Resharding Metadata SQL:** Migrate ranges of `hash(video_id)` with all co-located video rows via snapshot plus change-stream catch-up, brief write freeze per range, routing-version bump, and old-shard fencing ([Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md#14-resharding-without-downtime)). Migrate user-sharded `Request` rows separately so upload retries continue resolving original video IDs without interruption.

### Monthly cost model and investment break-evens

Using consistent illustrative unit prices (replace with live contracts; 30-day delivery month, 730-hour compute month): `$0.002/GB` own-edge delivery, `$0.02/core-hour` compute, `$9/TB-month` hot logical storage (matching `$5/raw TB-month × 1.8` erasure coding in [Object Storage](08-object-storage.md)), and `$2/TB-month` cold archive:

| Cost bucket (after 1 year of uploads) | Volume | Monthly cost |
| --- | ---: | ---: |
| Global playback delivery | 33.75 EB/month | **`$67.5M`** |
| Baseline storage: all originals + renditions hot | 3.53 EB logical | `$31.7M` |
| After 30-day original archive | 194 PB hot orig + 2.17 EB archive + 1.16 EB renditions | `$16.6M` |
| Also removing 90-day unwatched HD (80% cold assumed) | Saves ~535 PB hot storage | **`$11.7M`** |
| Encoding fleet | 176,000 cores | **`$2.6M`** |
| Region B DR copies (originals archived + all SD hot) | 2.37 EB archive + 275 PB hot (before recent HD) | **`$7.2M`** |

These estimates exclude AV1, cross-region transit, API/database servers, Kafka, restore fees, and staffing, yet expose the economic hierarchy clearly: delivery (`$67.5M/mo`) dominates everything, storage compounds every year unless tiered (`$31.7M -> $11.7M/mo`), and software encoding (`$2.6M/mo`) is the smallest line item. That ratio drives two key staff-level investment calculations:

**1. When a second codec (AV1) pays for itself:** Suppose H.264 video averages `2.372 Mbit/s` (excluding `0.128 Mbit/s` audio) and AV1 cuts video bitrate by 30% at equal quality (saving `0.32 GB` per watch-hour), costing 40 core-hours/video-hour to encode and `3.06 GB/video-hour` to store for a year, with 60% device compatibility:

```text
Delivery saved       0.32 GB × $0.002                     = $0.00064 / watch-hour
AV1 encode + 1 yr    (40 × $0.02) + (3.06 × $0.009 × 12)  = $0.80 + $0.33 = $1.13 / video-hour
Break-even           $1.13 / ($0.00064 × 60%)             ≈ 2,940 future full plays / year
```

(At 100% device support, break-even drops to ~1,760 future full plays.) Evaluate strictly against predicted future watch time because past views never recoup a new encode. Netflix reported in December 2025 that AV1 represented roughly 30% of its streaming hours while using about one-third less bandwidth than H.264/HEVC ([report quoting Netflix](https://www.streamingmediablog.com/2025/12/netflix-av1.html)).

**2. Building your own edge CDN vs. buying commercial CDN:** Compare a commercial CDN at `$0.020/GB` against operating your own edge footprint at `$0.002/GB` variable cost plus `$3M/month` fixed PoP, transit, power, and staffing overhead:

```text
Monthly break-even   $3M / ($0.020 - $0.002)/GB           = 167 PB / month
Daily volume         167 PB / 30 days                     ≈ 5.6 PB / day
Daily watch hours    5.6 PB / 1.125 GB/watch-hr           ≈ 4.9M watch hours / day
```

Below ~5M daily watch hours (or in low-density geographies), commercial CDNs win easily. Even far above break-even, keep at least one commercial CDN active for failover and regional tail traffic.

**Licensed catalogs and per-title encoding:** Services like Netflix hold far fewer titles with predictable launch demand and high-grade studio masters, justifying [per-title encoding](https://streamingmedia.com/Articles/Editorial/Featured-Articles/How-Netflix-Pioneered-Per-Title-Video-Encoding-Optimization-108547.aspx) (testing multiple encode curves per title so simple animations use much lower bitrates than action films), manual QA before release, DRM licensing, and pre-launch edge preloading. For open user uploads, apply per-title optimization selectively to predicted high-view videos or pick from a small set of complexity-classified ladders.

### Team boundaries and shared safety contracts

| Team | Owns | Interface and invariant contract |
| --- | --- | --- |
| **Uploads** | `Video`, `Upload`, `Source`, `Request`, direct multipart ingest | Guarantees verified multi-zone original (`object-version`) and durable job creation. |
| **Media Processing** | Scheduler, sandboxed workers, checks, assembly, packaging, `Package`/`Media` | Publishes complete immutable packages; has zero write access to Policy DB. |
| **Access Policy** | Policy SQL, `Policy`, `Block`, `PolicyLog`, Policy Service | Commits 2-of-3 quorum policy changes, fans out to edges, owns takedown SLA verification. |
| **Playback API** | Session start, token renewal, package selection, steering integration | Enforces `<= 10 s` policy freshness and `min_source`; signs Ed25519 JWTs. |
| **Player** | ABR controller, seeking, token renewal, heartbeats, DRM client | Adapts bitrate locally, renews at minute 8, degrades smoothly if telemetry fails. |
| **Content Delivery** | Edge PoPs, regional shields, commercial CDN configs, steering | Enforces JWT + `min_policy` before cache lookup; strips tokens from cache keys; coalesces misses. |
| **Storage Lifecycle** | Archive tiering, 90-day HD cleanup, orphan GC, 30-day hard deletion | Shares row-lock order and 6 h / 24 h / 7 d fences with Media Processing. |
| **Telemetry & Analytics** | Event Service, Kafka, approximate counters, saved progress | Deduplicates by `(session_id, event_seq)`; separates public counters from audited payout counts. |

Two cross-team boundaries require joint contract tests because unilateral changes break correctness: (1) Playback API + Access Policy + Content Delivery share the JWT format, token-free cache-key tests, and `PolicyLog` retention window; and (2) Media Processing + Storage Lifecycle share row-lock ordering, `deleting` checks, and the 6-hour/24-hour orphan GC fence.

### Comparing production systems

| System | Publicly documented design highlight | Takeaway for Vireo |
| --- | --- | --- |
| [YouTube video acceleration](https://research.google/pubs/warehouse-scale-video-acceleration-co-design-and-deployment-in-the-wild/) (ASPLOS 2021) | Parallel chunk encoding, single decode shared across renditions, popularity-weighted compute, custom VCUs | Hardware efficiency transforms encode cost, while chunking and shared decode apply even on CPUs. |
| [Facebook SVE](https://www.cs.princeton.edu/~wlloyd/papers/sve-sosp17.pdf) (SOSP 2017) | Early upload-segment processing, DAG task scheduler, dynamic priority deferral under overload | Prioritize fast publish latency when social sharing is the core product loop. |
| [Netflix Open Connect](https://openconnect.netflix.com/Open-Connect-Overview.pdf) | Dedicated ISP-embedded appliances, off-peak catalog pre-fill, health- and content-aware steering | Predictable catalog demand shifts the balance heavily toward proactive edge fills. |
| [AWS CloudFront](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/origin-shield.html) | Origin Shield (shared regional cache) and request collapsing | Before adopting a commercial CDN, verify custom token-stripped cache keys and takedown propagation speed. |

---

## 15. Canonical prompts, quick reference, and check yourself

### Canonical interview variants

| Prompt | What changes from Vireo |
| --- | --- |
| **Design YouTube** | Full Vireo design: open uploads, safety/copyright checks, fast SD before HD, power-law caching, cold storage tiering, fast takedowns. |
| **Design Netflix** | Licensed catalog, DRM license server, per-title encoding, pre-release QA, and off-peak full/opening preloading onto edge appliances; smaller upload rate, sharp release-day viewing spikes. |
| **Design TikTok / Reels playback** | Short clips where sub-second swipe startup dominates; aggressively preload the opening 1–2 seconds of the next queued clip without over-fetching skipped videos (clip ranking is a separate recommendation problem). |
| **Design Spotify / podcasts** | Smaller audio files, fewer bitrate tiers, heavy offline download licensing/sync, resume positions; licensed music adds DRM and exact royalty stream auditing. |
| **Design video calls (Zoom / Meet)** | Interactive real-time media uses WebRTC / SFU media relays for sub-200 ms latency; segmented CDN files add far too much delay. |
| **Design a video upload pipeline** | Focus deeply on Sections 4, 5, and 8 (presigned multipart, crash recovery, chunking, keyframe alignment, worker fencing, queue priorities). |
| **Design a CDN** | Focus on global PoP routing, anycast/DNS steering, fixed-block caching, request coalescing, hot-key fan-out, and fast configuration/policy propagation across mixed traffic types. |
| **Design live streaming (Twitch / YouTube Live)** | Apply the live ingest and manifest changes below, then re-process the recording into a normal VOD package afterward. |

**Adapting Vireo for live streaming:** Because there is no finished file, broadcasters push continuous media (RTMP/SRT/WebRTC) to redundant ingest endpoints. Dedicated reserved encoders transcode all renditions in real time (falling behind creates visible viewer stalls, so live never shares queues with batch HD) with synchronized keyframes across failover encoders. Media playlists append new segments continuously and carry tiny cache TTLs (`1–2 s`). Since millions of viewers request the brand-new segment simultaneously, aggressive edge + shield request coalescing is mandatory. Low-latency HLS/DASH streams sub-second partial segments before a full 6-second segment closes, trading lower delay for higher request rates. Meanwhile, a parallel recorder saves the raw stream to object storage; once the broadcast ends, the recording enters Vireo's standard on-demand pipeline and replaces the live playlists only after the VOD package verifies cleanly.

### 90-second recap and 45-minute interview pacing

**90-second summary:** Upload metadata through an API, then stream 100 MB parts directly from the client to object storage via presigned URLs so video bytes never hit app servers. Complete the multipart upload and commit `Source`, `Job`, and `Outbox` in one shard transaction. Sandboxed workers split the original into 30-second chunks, decode once across renditions, enforce aligned 2-second IDR keyframes for 6-second segments, and assemble one immutable fMP4 per rendition plus an internal JSON index. Packaging writes HLS playlists pointing to byte ranges; publishing commits SD first then HD using monotonic `package_seq` and shared row locks with cleanup. Access policy and takedowns live in a separate 2-of-3 quorum Policy DB so encoding can never undo a block. Players choose bitrate locally, carry Ed25519 path JWTs checked at the edge gate before stripping tokens from shared 2 MB block cache keys, and pull misses through coalescing regional shields (`208 -> 10.4 -> 2.1 Tbit/s`). Policy changes propagate via an ordered log in seconds, bounded by 10-minute renewable tokens. Archive originals at 30 days and safely remove 90-day cold HD while keeping 480p and below always playable.

| Key number | Value in Vireo |
| --- | --- |
| Example upload (`surf-video`) | 10 min, 1080p at 20 Mbit/s = 1.5 GB original; 6 tracks = 737 MB renditions |
| Segment & keyframe cadence | 6 s segments (100/rendition), IDR keyframe every 2 s (3 closed GOPs/segment) |
| Upload & storage growth | 500 hr/min -> 4.32M uploads/day (50/s avg, 150/s peak) -> 9.7 PB/day (3.5 EB/yr raw) |
| Peak delivery & cache funnel | 83.3M streams, 208 Tbit/s -> 10.4 Tbit/s shields (95% edge) -> 2.1 Tbit/s origin (80% shield) |
| Object count win | 30,000 segment PUTs/s vs. 300 rendition files/s (100× reduction) |
| Encoding fleet & peak queue | 123K avg cores, 176K provisioned -> 2 h 3× peak queues 386K HD core-hr (2.7 h wait, 7.3 h drain) |
| Auth & takedown bounds | `<= 10 s` API policy freshness; 10 min app token (8 min renew) / 6 hr legacy; 7 hr edge log retention |
| Playback API & telemetry | Up to 405K starts+renewals/s; 2.8M heartbeats/s; 83K batched progress writes/s |
| Economics | Delivery `$67.5M/mo`, tiered storage `$11.7M/mo`, encode `$2.6M/mo`; AV1 ~2,940 plays/yr; own CDN ~4.9M hr/day |

**45-minute pacing:**
1. **0–5 min:** Clarify open uploads vs. licensed catalog, VOD vs. live, daily watch/upload hours, and takedown/DR bounds.
2. **5–10 min:** Derive peak delivery (`208 Tbit/s`), storage (`9.7 PB/day`), and compute (`176K cores`); establish control-plane vs. data-plane split.
3. **10–18 min:** Draw the 6-component baseline and trace `surf-video` from presigned multipart upload to Omar's first frame.
4. **18–28 min:** Deep-dive parallel 30 s chunks, aligned IDR keyframes (Case A vs. B), one-fMP4-per-rendition + immutable packages, and fenced publishing separate from Policy DB.
5. **28–38 min:** Deep-dive ABR, 2 MB byte-range cache blocks, token-stripped cache keys, 3-tier coalescing (`20,000 -> 1,000 -> 10`), and the 14:00 takedown timeline.
6. **38–45 min:** Cover SD-first peak queues or cold storage lifecycle + safe HD cleanup, Region A failover, cost drivers, team boundaries, and staged rollout.

### Mistakes that cost points

- Proxying uploads or playback bytes through application servers.
- Acknowledging upload completion before both the multi-zone original and encoding job commit durably.
- Combining processing status, visibility, and takedown blocks in one `Video.status` column.
- Overwriting filenames on worker retry or encoder upgrade.
- Assuming source keyframes guarantee aligned output playback segments across renditions.
- Authorizing only `main.m3u8` while leaving rendition playlists and MP4 segments unprotected.
- Including per-viewer tokens inside CDN cache keys, or skipping edge token verification on cache hits.
- Handing out short tokens with no renewal path, or 6-hour tokens everywhere without bounded takedown propagation.
- Archiving originals while deleting all playable renditions (leaving hours-long playback blackouts during restore).
- Treating CDN purge calls as synchronous takedown enforcement, or assuming deletion revokes already-buffered or offline-DRM copies.
- Assuming lost renditions are fast and cheap to rebuild (`2.3 years` for one year of uploads on spare capacity).

### Check yourself

1. Trace `surf-video` from Maya's first request to Omar's first frame. Exactly when is the upload complete, and when does the video become playable?
<details><summary>Answer</summary><code>POST /v1/videos</code> sends metadata only, creates <code>surf-video</code> and <code>vireo-upload-1</code>, and starts S3 multipart <code>s3-upload-1</code>. Maya's app obtains locally signed presigned URLs, <code>PUT</code>s 15 × 100 MB parts directly to S3, and calls <code>/complete</code>. Upload API verifies <code>ListParts</code>, runs <code>CompleteMultipartUpload</code> (<code>object-version-1</code>), and commits <code>upload = complete</code>, <code>source-1</code>, <code>Job</code>, and <code>Outbox</code> in one shard transaction; only then is the upload complete. Workers encode 480p and below and run required checks; the video becomes playable once <code>sd-package</code> publishes and Policy DB permits Omar to watch, after which Playback API issues an Ed25519 JWT and CDN Edge serves cached playlists and byte ranges. HD upgrades afterward in <code>hd-package</code>.</details>

2. Upload API succeeds on `CompleteMultipartUpload` and crashes before committing `source-1` to Metadata DB. How does Vireo recover without re-uploading 1.5 GB?
<details><summary>Answer</summary><code>vireo-upload-1</code> remains in <code>completing</code>. On retry or background sweep, the service checks the finished S3 object at <code>originals/surf-video/vireo-upload-1</code> and verifies its byte size (ignoring that S3 no longer lists the completed multipart ID), then commits <code>complete</code>, <code>source-1</code>, <code>Job</code>, and <code>Outbox</code> in one SQL transaction.</details>

3. Why is an encoding chunk not the same as a playback segment?
<details><summary>Answer</summary>A chunk (30 s) is a parallel unit of encoder work on the original; a segment (6 s) is a playable byte range fetched by viewers. One chunk produces five aligned segments per rendition. A chunk worker may seek back to an earlier source keyframe and discard pre-roll frames, whereas every finished playback segment must begin with its own IDR keyframe at matching timestamps across all renditions.</details>

4. At `4:00`, Omar switches from 1080p segment 39 to 240p segment 40, whose first keyframe sits at `4:01.2`. What breaks and why?
<details><summary>Answer</summary>The first 36 frames of 240p segment 40 (<code>1.2 s × 30 fps</code>) belong to a GOP starting back in 240p segment 39 and depend on 240p frame 180, which the player never downloaded. It cannot substitute 1080p frame 180 because compression deltas are rendition-specific, causing a 1.2-second video stall until <code>K37</code>. Fix: force aligned IDR keyframes and closed GOPs at every 6-second segment start across all renditions.</details>

5. An assembly worker pauses past its lease and a second worker takes over; later both finish. Why is a lease alone insufficient?
<details><summary>Answer</summary>The paused worker can still write bytes after its lease expires. Each attempt therefore writes to a distinct <code>&lt;unique-id&gt;</code> path so it never corrupts the active attempt's files, and Metadata SQL commits results only for the task's current attempt number within the 6-hour commit window. Orphan GC deletes the stale file safely after 24 hours.</details>

6. A copyright block commits while `hd-package` is encoding. Why can publishing `hd-package` never make the video playable again?
<details><summary>Answer</summary>Blocks and visibility live in separate Policy SQL, where encoding workers have zero write grants. Publishing can only update <code>Video.package_id</code> in Metadata SQL. Playback API requires both a published package and an allowing Policy DB read with zero matching active <code>Block</code> rows.</details>

7. Maya trims private information from `surf-video`. How do you ensure viewers never see the old footage, even after Region A fails?
<details><summary>Answer</summary>The edit creates <code>source-2</code>, encodes and publishes its package, then bumps <code>Policy.min_source = 2</code> and increments <code>Policy.version</code> across 2 of 3 regions. Edges reject older tokens immediately upon receiving the log update, and new tokens scope strictly to <code>source-2</code>. If Region B lacks <code>source-2</code> during failover, its playable-packages check sees no package meeting <code>min_source = 2</code> and fails closed. (For immediate hiding before encoding finishes, add a block first.)</details>

8. Why store one fMP4 per rendition instead of one object per 6-second segment?
<details><summary>Answer</summary>At 50 uploads/s and 600 segments per 10-minute video, separate segment objects demand 30,000 object PUTs/s and 100× larger catalog metadata. Packing each rendition into one fMP4 cuts media object creations to 300/s while HTTP <code>Range</code> requests and fixed 2 MB edge cache blocks let players fetch and share individual segments efficiently.</details>

9. Why must CDN edges verify Omar's JWT even on a cache hit, while excluding that JWT from the cache key?
<details><summary>Answer</summary>Cache keys must omit per-viewer tokens so Omar and Asha hit the same cached 2 MB block (preserving ~95% edge hit rate and request coalescing). Because the cached block is shared across viewers, a cache hit proves nothing about the caller's authorization; running the edge JWT + <code>min_policy</code> gate first prevents unauthorized viewers and taken-down videos from leaking out of shared cache.</details>

10. At `14:00:00`, staff block `surf-video`. At peak (`208 Tbit/s`), edge hit rate also slips from 95% to 94%, while a cold viral block draws 100,000 starts/s across 1,000 edge sites (200 ms fetch). What are the takedown bounds, new shield bandwidth, and origin fetches?
<details><summary>Answer</summary>Takedown: Playback API stops issuing <code>v7</code> tokens by <code>14:00:10</code>; most edges reject <code>v7</code> within seconds once change <code>500</code> arrives; lagging edges are bounded by expiry (<code>14:10</code> app, <code>20:00</code> legacy) unless drained immediately. Shield bandwidth: a 1% edge drop raises miss rate from 5% to 6% (+20%), pushing shield load from <code>10.4</code> to <code>12.5 Tbit/s</code>. Cold viral block: 20,000 concurrent misses collapse via consistent hashing to 1,000 edge-site fetches and then 10 regional shield fetches reaching object storage.</details>

11. After a 2-hour 3× upload peak on the 176,000-core fleet, how long does the last peak HD job wait to start, and when does the queue empty?
<details><summary>Answer</summary>SD takes 99,000 cores at peak, leaving 77,000 for HD against 270,000 core-hr/hr demand (+193,000/hr -> 386,000 core-hr queued after 2 hours). Once load returns to average, SD drops to 33,000 cores leaving 143,000 for HD: the last peak job waits <code>386,000 / 143,000 ≈ 2.7 hours</code> to start, and with 90,000 new HD core-hr/hr still arriving (net drain 53,000/hr), the queue clears in <code>386,000 / 53,000 ≈ 7.3 hours</code>.</details>

12. A video gets zero views for 90 days and then spikes back to popularity. Which copies stay stored, how is HD safely removed, and what do viewers see while HD restores?
<details><summary>Answer</summary>The original archived at day 30; at day 90, Vireo publishes an SD-only package first, waits 7 days, locks <code>Video</code> and <code>Media</code> rows in the same order as publishing, verifies no active or recent package references HD, marks rows <code>deleting</code>, and deletes HD from S3 while keeping 480p and below hot. When views cross the threshold (20/day), Vireo triggers archive restore (12–48 h) and re-encodes HD while viewers watch immediately at up to 480p.</details>

---

## 16. Related notes and references

- [Video Files and Encoding](../04-storage/05-video-files-and-encoding.md) explains frames, codecs, IDR keyframes, closed GOPs, containers, and MP4 indexes.
- [Object Storage](08-object-storage.md) covers multi-zone durability, 5+4 erasure coding, multipart uploads, checksums, and orphan garbage collection.
- [Pre-Signed URLs](../02-identity-and-access/08-presigned-urls.md) covers direct-to-storage upload signing across cloud providers; [JWTs](../02-identity-and-access/05-jwts.md) covers compact signed tokens.
- [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md#12-cdn-and-client-caches) covers CDN caching; [Bloom Filters](../09-specialized-structures/01-bloom-filters.md) covers cache-on-second-request admission.
- [Workflow Engine](11-workflow-engine-as-a-service.md), [Messaging and Streams](../08-async/01-messaging-and-streams.md), and [Consensus, Leases and Fencing](../06-consistency/05-consensus-leases-and-fencing.md) cover task leases, fencing, and transactional outboxes.
- [Counters and Analytics](13-counters-and-analytics.md) covers high-rate approximate counting; [Multi-Region and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md) covers leader leases and failover.
- Curriculum context: [Design Problem Patterns](../12-curriculum/04-problem-patterns.md) (Section 7.3) and [Prompt Index](../12-curriculum/03-prompt-index.md).
- Ranganathan et al., [Warehouse-Scale Video Acceleration](https://research.google/pubs/warehouse-scale-video-acceleration-co-design-and-deployment-in-the-wild/) (ASPLOS 2021); Huang et al., [SVE](https://www.cs.princeton.edu/~wlloyd/papers/sve-sosp17.pdf) (SOSP 2017).
- Huang et al., [A Buffer-Based Approach to Rate Adaptation](http://yuba.stanford.edu/~nickm/papers/sigcomm2014-video.pdf) (SIGCOMM 2014); Krishnan and Sitaraman, [Video Stream Quality Impacts Viewer Behavior](https://people.cs.umass.edu/~ramesh/Site/HOME_files/imc208-krishnan.pdf) (IMC 2012).
- Maggs and Sitaraman, [Algorithmic Nuggets in Content Delivery](https://courses.cs.duke.edu/spring16/compsci590.6/CCRpaper.pdf) (2015); Cha et al., [I Tube, You Tube, Everybody Tubes](https://anlab-kaist.github.io/traces/IMC2007) (IMC 2007).
- [RFC 8216](https://www.rfc-editor.org/rfc/rfc8216) (HLS), [Apple HLS Authoring Specification](https://developer.apple.com/documentation/http-live-streaming/hls-authoring-specification-for-apple-devices), [draft-pantos-hls-rfc8216bis](https://datatracker.ietf.org/doc/draft-pantos-hls-rfc8216bis/) (Content Steering), and [Netflix Open Connect Overview](https://openconnect.netflix.com/Open-Connect-Overview.pdf).
