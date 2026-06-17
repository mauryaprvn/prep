# Media Storage & Streaming HLD — Design YouTube (Netflix / Vimeo / Twitch VOD)

## Interview Positioning

The interviewer is not testing whether you know the word "CDN". They are testing whether you can **split the small mutable metadata (control plane) from the huge immutable bytes (data plane), keep playback bytes off your services entirely, and treat upload as a durable write followed by an asynchronous pipeline that makes the video playable.**

A staff-level answer threads three claims through the whole hour:

> 1. **Control plane vs data plane.** Metadata (title, owner, status, references) is tiny, mutable, and lives in your databases. Media bytes are enormous, immutable, write-once, and live in object storage fronted by a CDN. **The two planes meet only through opaque references and signed URLs — bytes never traverse your application tier on the read path.**
> 2. **Upload ≠ publish; raw ≠ playable.** Ingest is a durable write of the raw master, followed by an *asynchronous* transcoding pipeline that fans the master into many renditions (resolution × bitrate × codec), each segmented for adaptive bitrate streaming. The video is "uploaded" in seconds but "ready" in minutes. The pipeline *is* the write path.
> 3. **Reads are CDN-served and power-law-skewed.** ~99% of playback bytes are served from CDN edge caches and never touch origin. A viral head and a cold long tail force a tiered storage + cache hierarchy. Your object store is the source of truth and the cache-fill backstop — not the serving path.

Every architectural choice below follows from those three claims. The interview becomes easy when you can derive the design from these principles rather than reciting "YouTube uses a CDN".

**Recognition signal (Beat 3):** you are in this bucket whenever the payload is *large immutable media* (video, audio, large images/files), reads dwarf writes, and the right answer is "serve the bytes from the edge, store metadata in a DB, and do the heavy work in an async pipeline." If the prompt is really about a clever data structure, it is a different bucket. If it is about *low-latency live ingest*, that is realtime (B2), not this.

> **Foundations this leans on:** [Storage families](../foundations/storage-families.md) (F3 — object vs block vs DB), [Pre-signed URLs](../foundations/presigned-urls-and-pre-authenticated-requests.md) (F4 — direct-to-store upload), [Caching & read scaling / CDNs](../foundations/caching-and-read-scaling-hld.md) (F8), [Messaging & streams](../foundations/messaging-and-streams.md) (F9 — the transcode queue + event bus), and [Partitioning & sharding](../foundations/partitioning-and-sharding.md) (F6 — metadata sharding).

---

## 0. The Trap: Treating The Video As One File That Flows Through Your Servers

Spend the first two minutes naming this, because it is the single thing that separates a senior answer from a staff answer.

The naive design says: "accept the uploaded file in my API server, save it to disk/blob, store a row in the DB, and on `GET /watch` stream the file back through my server." Every clause of that sentence is wrong at YouTube scale:

| Naive move | Why it breaks | The staff move |
| --- | --- | --- |
| **Bytes flow client → app server → client** | Your service tier becomes a petabyte/sec proxy; egress and connection counts explode; one popular video saturates a region | Bytes flow **client ⇄ CDN edge**; the app tier only hands out a signed URL |
| **Store and serve the uploaded file as-is** | A 4K ProRes master is unplayable on a phone on 3G; one resolution serves no one well | **Transcode** into a bitrate ladder; client adapts per segment |
| **Serve the whole file as one object** | No seeking, no bitrate switching, terrible cache granularity | **Segment** into 2–10s chunks; cache and switch per segment |
| **Upload is synchronous: return when "done"** | A 2-hour 4K upload + transcode would block the request for many minutes | Ack after the **durable raw write**; transcode async; publish later |
| **`UPDATE videos SET views = views + 1`** | A single hot row at millions of increments/sec is a write hotspot | View count is an **approximate counter** (B8), aggregated offline |
| **Delete = remove the DB row** | Bytes still sit in caches/edges worldwide; takedown leaks | Tombstone + **invalidate edge + revoke signed URLs** |

The four properties that break the "it's just a file" model:

| Property | What it forces |
| --- | --- |
| **Bytes are huge** | Keep them off the app tier; object store + CDN; never proxy |
| **Master is not playable** | Async transcode into a segmented multi-bitrate ladder |
| **Popularity is power-law** | Tiered storage/cache; lazy transcode for the cold tail |
| **Bytes are immutable once made** | Long cache TTLs, content-addressable keys, atomic publish |

If you commit to "store the file, return the file", the interviewer will hand you a 4K master, a phone on a train, and a video that just went viral, and watch the design fall over. Name the planes first, then design each for its own invariant.

---

## 1. Requirements

### Functional

- A creator **uploads a video** (large file, resumable). They get a durable ack quickly, then the video processes in the background.
- The system **transcodes** the master into multiple renditions (resolutions/bitrates/codecs), each segmented for streaming.
- A video becomes **playable ("READY")** only once enough renditions exist; before that it shows "processing".
- A viewer **watches a video**: fetch a manifest, stream segments with **adaptive bitrate** that tracks available bandwidth, seek freely.
- Metadata CRUD: title, description, thumbnail, visibility (public/unlisted/private), captions.
- **View counts** and basic watch analytics (approximate, eventually consistent).
- **Delete / takedown** removes the video from playback everywhere, including edge caches (legal/DMCA).
- Adjacent (referenced, not designed here): search, recommendations, comments, channels/subscriptions.

### Non-Functional

- **Startup latency (time-to-first-frame):** P50 < 1 s, P99 < 2.5 s. Dominated by the first manifest + first segment fetch — so both must come from the edge.
- **Rebuffer ratio:** < 0.5% of playback time. ABR exists to protect this; the design must let the player downshift instantly.
- **Upload durability:** once acked, the raw master is **never** lost (11-nines object storage, multi-region). Losing a master is a data-loss incident.
- **Time-to-publish (upload → READY):** P50 a few minutes for a typical video; minutes-to-hours acceptable for very long 4K. Not on the synchronous path.
- **Read:write ratio:** **enormous** — for a popular video, one upload yields millions of watches. Optimize relentlessly for read; tolerate expensive writes.
- **Availability:** **playback must stay up even when ingest/transcode is down.** Watching is the product; uploading can degrade.
- **Global:** viewers everywhere need an edge near them; masters need geo-durable storage.

### Explicit Non-Goals (S4 — What Not To Build)

- **Live streaming / low-latency ingest.** Live has a *different dominant invariant* (sub-second glass-to-glass, no pre-transcode, segment-as-you-go). That is the realtime bucket (B2) with a VOD tail. We design **VOD**.
- **The recommendation model.** We serve `VideoReady` events into the recs pipeline and serve its output, but ranking/training is B16.
- **Search ranking.** We feed the search index; the inverted index + query ranking is B5.
- **Comments / social graph / subscriptions feed.** That is read-heavy feeds (B1).
- **The video player / codec internals.** We define the contract (manifest + segments + DRM license URL); we do not implement H.264/AV1 or the ABR heuristic itself.
- **Monetization / ads ledger.** Ad selection and the money ledger are B7.
- **DRM/key-server internals.** We say *where* license acquisition sits; we do not design the key server.

---

## 2. Clarifying Questions (S5)

Ask three or four, then commit. These materially change the design:

| Question | Why it changes the design |
| --- | --- |
| **VOD or live?** | Live kills the "transcode first, then publish" assumption and adds a low-latency segment pipeline + edge ingest. Completely different latency budget. We assume **VOD**. |
| **UGC (YouTube) or licensed catalog (Netflix)?** | UGC means **unbounded upload volume, untrusted/poison inputs, content moderation, and lazy transcode for a massive cold tail**. A licensed catalog is small, trusted, and justifies **per-title encoding** + eager full-ladder transcode + heavy QC. |
| **Scale: DAU, uploads/day, avg length, peak concurrent streams?** | Sets transcode fleet size, egress bandwidth (the dominant cost), and storage growth. Drives the eager-vs-lazy transcode decision. |
| **Which devices / max resolution / HDR / codecs?** | Determines the bitrate ladder and codec matrix (H.264 universal vs VP9/AV1 cheaper egress but costlier encode). More device classes = bigger ladder = more transcode + storage. |
| **Global or single region?** | Global forces multi-region master durability, geo-routing to the nearest edge, and regional shields. |
| **DRM / monetization in scope?** | DRM adds a license-acquisition step and encrypted segments; signed URLs alone are weaker. Monetization adds an ad-stitching/decisioning hop. |
| **Time-to-publish SLO?** | Tight SLO forces eager parallel transcode and priority lanes; loose SLO lets you batch and lazily transcode the tail to save money. |
| **Moderation / legal takedown requirements?** | Forces a hard-delete + edge-invalidation + URL-revocation path, and possibly pre-publish scanning. |

For the rest of this note I assume **UGC VOD, global, DRM optional** — i.e. "Design YouTube" — and call out where a licensed-catalog (Netflix) answer would differ.

---

## 3. Sizing — Why The Bytes Dominate Everything

```text
Daily active users (DAU)               ≈ 2 B
Uploads per minute                     ≈ 500 hours of video / min  (UGC firehose)
Avg watch time per user per day        ≈ 30–60 min
Concurrent streams at peak             ≈ tens of millions

Storage growth (the master + ladder)
  1 min of source video                ≈ ~100–300 MB raw, depending on resolution
  transcoded ladder (6–8 renditions)   ≈ 1.5–3× the master, segmented
  500 h/min × 60 × 24                   ⇒ ~exabytes/year of new content
  ⇒ object storage, tiered; masters to cold/archive, hot renditions on standard tier

Egress bandwidth (THE cost)
  1080p stream                         ≈ ~5 Mbit/s
  10 M concurrent 1080p streams        ≈ ~50 Tbit/s of egress
  ⇒ must be ~99% served from CDN edge; origin egress would be ruinous

Transcode compute
  encoding is CPU/GPU-heavy: ~minutes of compute per minute of high-res video × renditions
  500 h/min of ingest ⇒ a very large, elastic transcode fleet
  ⇒ the eager-vs-lazy transcode decision is a multi-million-dollar lever
```

Two headline insights, repeated:

1. **Egress bandwidth is the dominant *cost*, transcode compute is the dominant *operational* load.** Everything else (metadata DB, view counts) is rounding error by comparison. A staff answer keeps returning to these two.
2. **Popularity is power-law.** A small head of videos takes ~95% of views; the long tail is watched almost never. This single fact justifies tiered storage, lazy transcode for the tail, and aggressive edge caching for the head. If you size as if all videos are equally hot, every number is wrong.

If the design transcodes the full ladder eagerly for every cold-tail UGC upload and stores all of it on hot storage forever, push back — that is the senior-vs-staff line on cost.

---

## 4. Core Entities

```text
Video        { video_id (opaque), channel_id, title, description, visibility,
               status: UPLOADING|UPLOADED|TRANSCODING|READY|FAILED|TAKEN_DOWN,
               duration, created_at, master_ref, default_thumbnail_ref }
Rendition    { video_id, profile (e.g. 1080p_h264), codec, bitrate,
               manifest_ref, segment_prefix }                 // DERIVED from master
Manifest     { HLS .m3u8 / DASH .mpd listing renditions → segments }  // DERIVED
Segment      { video_id, profile, index, byte_range/object_key }      // DERIVED, immutable
Thumbnail    { video_id, time_offset, image_ref }                     // DERIVED
UploadSession{ upload_id, video_id, parts[], checksum, status }       // resumable upload state
ViewEvent    { video_id, user/anon, ts, position, quality }           // append-only stream
ViewCount    { video_id → approximate count }                        // DERIVED rollup (B8)
```

Two things are durable and authoritative; the rest are derived:

- **Source of truth (Beat 5):** the **raw master** (in object storage) and the **`Video` catalog row** (metadata DB). Together they fully determine everything else.
- **Derived, rebuildable (Beat 6):** every `Rendition`, `Manifest`, `Segment`, `Thumbnail`, the CDN cache, the search index, recommendation features, and the view-count rollup.

The discipline that earns staff signal: **say out loud which entities you would happily delete and rebuild, and which would page someone at 3am if lost.** Lose a rendition → re-transcode from the master. Lose a manifest → re-package. Lose the **master** → unrecoverable data loss. That asymmetry is why the master is replicated to the most durable tier and kept forever, while renditions can live on cheaper storage and even be deleted for the cold tail.

### 4.1 API Sketch (Control Plane Only)

Every endpoint is small and returns *references*, never bytes — the API tier is a pure control plane. Upload uses a **pre-signed, resumable** flow so even the upload bytes skip the app servers.

```http
# --- Upload (creator) ---
POST  /videos                      # reserve video_id, open an UploadSession
   → { video_id, upload_url, upload_id }    # upload_url is a pre-signed, resumable target
PUT   {upload_url}?part=N          # client uploads chunks DIRECTLY to object store (resumable)
POST  /videos/{video_id}/complete  # verify checksum → status=UPLOADED → enqueue TranscodeJob
   → { video_id, status: "PROCESSING" }
PATCH /videos/{video_id}           # title, description, visibility, thumbnail (metadata only)

# --- Playback (viewer) ---
GET   /videos/{video_id}/playback  # authz + visibility + DRM/geo gate
   → { manifest_url (signed, short-TTL), license_url? }   # NO bytes; one tiny call
#   …player then fetches manifest_url + segments straight from the CDN edge

# --- Engagement / metadata ---
POST  /videos/{video_id}/heartbeat # lightweight watch beacon → ViewEvent stream (async counts)
GET   /videos/{video_id}           # watch-page metadata (cacheable)
```

Two API decisions carry the whole design: (1) **`complete` is the publish trigger but only flips to `PROCESSING`** — `READY` is set later by the pipeline, so the contract never promises a playable video before the ladder exists; (2) **`/playback` returns a signed URL, not a stream** — the single line that keeps petabytes of egress off your services.

---

## 5. Access Patterns

| Pattern | Frequency | Path | Notes |
| --- | --- | --- | --- |
| Upload (resumable) | low QPS, huge bytes | Upload Svc → object store (master) | Ack on durable write; not on transcode |
| Transcode | async, CPU/GPU-heavy | Queue → workers → renditions | The expensive write; off the request path |
| Publish (flip READY) | low | Catalog DB update + emit event | Atomic; only after ladder exists |
| **Watch — manifest fetch** | very high | Playback API → CDN | One small signed call to start |
| **Watch — segment fetch** | **enormous** | Player ⇄ CDN edge | The dominant byte path; ~99% edge hit |
| Seek | bundled w/ watch | request a different segment index | Why we segment + index by time |
| Metadata read (watch page) | high | Catalog DB / cache | Small; cacheable |
| View-count increment | very high | event stream → async rollup | Approximate; never a hot-row UPDATE |
| Search / browse | high | Search index (B5) | Separate system, fed by events |
| Delete / takedown | low | tombstone + edge invalidation | Must reach the data plane |

The two patterns that dominate capacity planning are **segment fetch** (egress/throughput, served by CDN) and **transcode** (compute). Everything else is rounding error. Design the whole system so those two are isolated, elastic, and cheap-per-unit.

---

## 6. Source Of Truth vs Derived Views — The Spine

This is the spine of the whole design. Two planes, coupled only by opaque references.

![Control plane vs data plane](assets/video-streaming-platform-hld/control-vs-data-plane.svg)

```text
SOURCE OF TRUTH (durable, authoritative)
  Raw Master       — the uploaded file, immutable, kept forever on durable/archival storage
  Catalog Row      — video_id → owner, status, visibility, references to renditions/manifest

DERIVED VIEWS (rebuildable; allowed to be evicted, deleted, or rebuilt)
  Renditions       — transcoded ladder, segmented; re-makeable from the master
  Manifests        — HLS/DASH playlists; re-packageable
  Thumbnails       — sampled from the master
  CDN edge cache   — copies of segments near users
  Search index     — fed by VideoReady events
  Recs features    — fed by view/engagement events
  View-count rollup— aggregated from the ViewEvent stream
```

The rule, stated as a principle you can defend: **derived views are functions of `(master, catalog)`.** This buys three things, exactly mirroring the read-heavy bucket's discipline:

1. **Disaster recovery is "rebuild", not "restore".** A lost rendition shard is repaired by re-transcoding from the master, not by restoring a backup of derived bytes. A corrupted edge cache heals on the next cache-fill.
2. **You can change the derived representation freely.** Add an AV1 rendition, change the segment length, re-package to a new manifest format, re-shard storage — all without touching the authoritative master or catalog. (This is the migration story in §12.)
3. **Takedown is correct by construction** *if* you also invalidate the data plane — see §13. The catalog row is the authority for "may this play"; the bytes are just cached copies.

The control plane / data plane split is the physical expression of this. The full baseline:

![Baseline architecture](assets/video-streaming-platform-hld/architecture.svg)

The one sentence to internalize: **the control plane hands out a key or a signed URL; it never touches a media byte on the read path.** That is what keeps your service tier small while the data plane scales to tens of Tbit/s.

---

## 7. Key & Index Design

The keys are where the design becomes concrete and cache-friendly.

### 7.1 `video_id` — opaque, non-sequential

`video_id` is an **opaque, unguessable** identifier (e.g. base62 of random/Snowflake bits — like YouTube's 11-char id), **not** an auto-increment. Two reasons:

- **No enumeration.** Sequential ids let anyone scrape the catalog and leak unlisted/private videos by guessing neighbors. Opaque ids make "unlisted" a real (if soft) access tier.
- **No information leak.** Auto-increment reveals total counts and upload ordering.
- **Sharding.** A random-prefixed id spreads metadata and object keys evenly across partitions, avoiding a monotonic write hotspot.

### 7.2 Object storage key layout

The key layout makes segments independently cacheable and content-addressable:

```text
{video_id}/master.mov                         # raw master (SOURCE OF TRUTH, cold tier)
{video_id}/hls/master.m3u8                     # top-level manifest (lists renditions)
{video_id}/hls/{profile}/index.m3u8            # per-rendition playlist
{video_id}/hls/{profile}/seg_00001.ts          # immutable segment
{video_id}/hls/{profile}/seg_00002.ts
{video_id}/thumbs/{t}.jpg                       # sampled thumbnails / storyboard sprites
```

Why this shape:

- **Segments are immutable** ⇒ long/`immutable` cache TTLs at the edge, no revalidation, near-100% hit rate on hot content.
- **Per-segment keys** ⇒ the CDN caches at segment granularity, so seeking and bitrate-switching only fetch what's needed.
- **Prefix `{video_id}/`** ⇒ a takedown can target a single prefix; storage lifecycle rules can tier a whole video at once.
- **`{profile}` in the path** ⇒ adding/removing a rendition is an additive write, never a rewrite.

### 7.3 Metadata partitioning

Partition the `Video` catalog by `video_id` (hash). The watch-page read is a single-key lookup (`get(video_id)`), trivially cacheable. The channel's video list is a secondary index `channel_id → [video_id]` (its own partition). Neither is on the byte path, so a relational store or a wide-column store both work; choose by your transaction needs (e.g. visibility changes).

### 7.4 View count — never a hot row

`views:{video_id}` is **not** a column you `UPDATE … +1`. A single viral video would be a multi-million-QPS hot row. Instead: emit a `ViewEvent` to a partitioned stream, aggregate asynchronously (sharded counters / probabilistic counting), and store an **approximate** rollup. This is the counters/analytics bucket (B8); the only thing this design owns is *emitting the event off the playback heartbeat*, never blocking playback on a count write.

### 7.5 Metadata Sharding — By `video_id`, Not `channel_id`

A classic interview sub-question: shard the metadata DB by `channel_id` or by `video_id`?

| Shard key | Upside | Downside |
| --- | --- | --- |
| `channel_id` | a channel's video list is one partition | **hot/celebrity skew** — a mega-channel or one viral video overloads a single shard; uneven shard sizes |
| **`video_id`** (chosen) | watch-page read is a single-key lookup; load spreads evenly; no celebrity-channel hotspot | a channel's video list spans shards → needs a secondary index |

Shard by **`video_id`** (hash). The dominant read — *open a watch page* — is a single-key get, exactly what you want to spread uniformly. The rarer "list a channel's videos" query is served by a secondary index `channel_id → [video_id]` (its own partition) or the search/browse system. Same lesson as the celebrity tail in read-heavy feeds: **don't shard by the high-skew entity.**

---

## 8. Write Path — Upload + Transcode (Deep Dive)

Upload is durable in seconds; playable in minutes. The pipeline is the heart of the write path.

![Upload and transcode pipeline](assets/video-streaming-platform-hld/upload-transcode-pipeline.svg)

```text
1. Client requests an upload session → Upload Svc creates UploadSession + video_id (status=UPLOADING)
2. Client uploads in resumable chunks (e.g. direct-to-object-store with signed URLs)
     - resumable so a dropped connection resumes from the last acked part, not byte 0
3. On completion: verify checksum, finalize the master object   (DURABLE — the master now exists)
4. Catalog status → UPLOADED; ack the creator ("processing…")    (ack does NOT wait for transcode)
5. Enqueue a TranscodeJob(video_id) on a durable, partitioned queue
6. Transcode workers run the pipeline (a DAG):
     a. Probe/validate (codec, duration, is-it-actually-a-video, virus/abuse scan)
     b. Split the master into GOP-aligned segments
     c. Fan out: encode each segment into every ladder profile (parallel, CPU/GPU)
     d. Package: write HLS/DASH manifests, generate thumbnails/sprites, optional DRM-encrypt
     e. Write all renditions + manifests to the object store (DERIVED)
7. Atomic publish: catalog status → READY  (ONLY after enough renditions exist)
8. Emit VideoReady → search index, recommendations, notify subscribers
   On repeated failure → Dead-Letter Queue → status=FAILED, alert, surface to creator
```

Key decisions on this path:

- **Ack after the durable master write, not after transcode.** The upload SLO is "creator's bytes are safe and acked quickly." Transcode is async behind a durable queue. Never block the ack on minutes of encoding.
- **Resumable, direct-to-store upload.** Large files over flaky networks must resume from the last part. Where possible the client uploads *directly* to object storage via signed URLs, so even the upload bytes skip the app tier (the upload-side mirror of "keep bytes off your services").
- **The queue is durable and partitioned by priority.** A worker crash must not lose a video's processing. Separate lanes (e.g. short videos / Premium creators fast lane; very long 4K throttled lane) so one 10-hour 8K upload can't head-of-line-block everyone else.
- **Transcode is idempotent and checkpointed.** Jobs retry; re-encoding a segment overwrites deterministically. Segment-level parallelism + checkpointing means a worker death re-does one segment, not the whole film.
- **The pipeline is a DAG; stages pass references, not bytes.** A lightweight scheduler expands the job into a DAG (probe → split → encode-per-profile → package) and assigns stage tasks to an elastic worker pool (CPU for cheap profiles, GPU for heavy 4K/AV1). Intermediate artifacts (split segments, per-rendition encodes) are written to object storage and referenced by key between stages — workers never ship media to each other.
- **Atomic publish is the invariant.** A video is **never** marked READY until enough renditions + a valid manifest exist. This designs out the "manifest references a segment that isn't there" failure. Publish flips one catalog field; readers gate on it.
- **Validate/scan before publish.** UGC is untrusted: probe for "is this a real video", run abuse/CSAM/copyright scanning, quarantine poison inputs to the DLQ. (Licensed-catalog ingest replaces this with QC + per-title encode.)

### 8.1 Deduplication & Content-ID

Two different problems interviewers often conflate:

- **Exact-duplicate dedup (cost saving).** Hash the uploaded master (content hash). If the bytes already exist, store one copy and point the new `video_id` at it — skipping a re-upload *and* a re-transcode. Meaningful at UGC scale where the same clip is re-uploaded constantly. The catalog row is per-`video_id`; the object reference is shared.
- **Near-duplicate / copyright matching (Content-ID).** Compute a perceptual **fingerprint** (audio + video) and match against a reference database of claimed content. This is fuzzy matching — resilient to re-encoding, cropping, pitch-shift — not a byte hash, and it runs as an async stage in the pipeline. The *match policy* (block / monetize / track) is a separate business system; we only own producing the fingerprint and emitting the match event.

Keep them distinct: exact dedup is an optimization on the storage key; Content-ID is a fuzzy-matching pipeline feeding a policy engine.

### 8.2 Thumbnails — The Small-Object Problem

The pipeline also samples thumbnails and storyboard sprites (the preview strip you see scrubbing the timeline). These are **huge in count but tiny in size** — billions of ~10–40 KB images, the opposite profile from video segments. Storing each as its own object wastes metadata/inode overhead and per-request cost.

The standard fix is a **small-object blob store that packs many images into large append-only files** (Facebook's Haystack is the canonical design; an object store with packed blobs works too), fronted by the CDN like everything else. Thumbnails are derived, so they inherit the rule: re-sample from the master if lost. (The same store suits avatars and other small media.)

---

## 9. Read Path — Adaptive Bitrate Playback (Deep Dive)

This is the hot path: huge byte volume, latency-critical at startup. It is where the plane split pays off.

![Adaptive bitrate playback](assets/video-streaming-platform-hld/abr-playback.svg)

```text
1. Player calls Playback API: getPlaybackInfo(video_id)
     - authz + visibility (status=READY? public/unlisted/private? geo/age gate? DRM?)
     - returns a SIGNED, short-lived manifest URL (and a DRM license URL if encrypted)
2. Player fetches the manifest from the CDN edge (small, cacheable)
3. Player begins fetching SEGMENTS from the CDN edge:
     - measures throughput + buffer health
     - picks the next segment's bitrate from the ladder (step up when bw is high, down when low)
4. On a cold edge miss: edge → regional shield (coalesces) → origin object store → fill caches
5. Player emits a lightweight watch heartbeat → ViewEvent stream (for counts/analytics)
```

Decisions that matter:

- **One small control-plane call bootstraps a data-plane session.** `getPlaybackInfo` is the *only* time the player talks to your services for content; afterwards every byte is player ⇄ CDN. This is what lets a handful of API servers support tens of millions of concurrent streams.
- **The client, not the server, chooses quality.** The manifest lists every rendition's segments; the player's ABR controller decides per segment. The server stays stateless; adaptation is pushed to the edge of the system (the device) where the bandwidth signal actually lives. To downshift on congestion the player just requests a lower-bitrate segment next — instantly, no server round trip.
- **Segments are immutable + long-TTL ⇒ ~99% edge hit rate.** This is the entire economic argument: the origin is touched only on a cold miss. Time-to-first-frame is "first manifest + first segment from a nearby edge", which is why both must be edge-served.
- **Signed, short-lived URLs (or DRM) enforce access on the data plane.** The catalog is the authority for "may this play"; the signed URL carries that decision to the CDN so the edge can serve bytes without calling back. Private/age/geo gates are checked at `getPlaybackInfo`; the signature's expiry bounds the blast radius of a leaked link. (For strong protection, DRM-encrypt segments and gate the license URL.)
- **Seeking is a segment fetch.** Because segments are indexed by time, seeking to 1:23:00 fetches the segment covering that offset — no scanning, no server work.

---

## 10. Storage Tiering & CDN — The Cost Story (Scaling Bottleneck, Beat 9)

Popularity is power-law, so storage and cache are tiered to match each population to the cheapest tier that meets its read rate.

![CDN tiering and popularity skew](assets/video-streaming-platform-hld/cdn-tiering-and-skew.svg)

The tiers, hottest to coldest:

| Tier | Holds | Cost / latency | Maps to |
| --- | --- | --- | --- |
| **CDN edge** (RAM/SSD, near user) | hot head segments | most expensive/GB, lowest latency; serves ~99% of bytes | viral + recent |
| **Regional shield / mid-cache** | warm content | cheaper; coalesces edge misses, shields origin | medium-popularity |
| **Hot object store** (standard) | full rendition ladder | standard /GB; cache-fill backstop; **derived** | active catalog |
| **Cold / archive** | raw master (+ cold-tail renditions trimmed) | cheapest/GB, slow retrieval; **source of truth** | rarely-watched tail |

The two scaling bottlenecks and how the tiers address them:

1. **Egress bandwidth (the cost bottleneck).** Solved by the CDN: ~99% edge hit means origin egress is a tiny fraction of delivered bytes. Levers to cut it further: more efficient codecs (AV1/VP9 cut bytes-per-pixel at the cost of encode CPU), per-title encoding (Netflix: tune the ladder per video so simple content ships fewer bits), and owning the CDN / peering (Open Connect) to cut transit costs.
2. **Transcode compute (the operational bottleneck).** Solved by elasticity + the **eager-vs-lazy** decision: eagerly transcode the full ladder only for content likely to be watched (new uploads from large channels, licensed catalog); **lazily** transcode the cold tail just-in-time on first view, or store fewer renditions for it. Given the power-law, this is a multi-million-dollar lever, not a micro-optimization.

The invariant that makes tiering safe: **the master is sacred and lives forever; every other tier is a cost/latency optimization that can be rebuilt.** You can delete a cold-tail video's renditions to save money because the next viewer triggers a re-transcode from the master — slower first play, far cheaper storage.

---

## 11. Consistency Model — Per-Subsystem

Staff answers name explicitly what is authoritative vs best-effort, and how each fails.

| Subsystem | What's stored | Consistency | Failure response |
| --- | --- | --- | --- |
| **Raw master (object store)** | uploaded file | **Strong durability** (read-after-write, 11-nines, multi-region) | **Fail-closed** on upload: don't ack if not durable |
| **Catalog DB** | video_id → status, visibility, refs | **Strong** for visibility + status (a takedown must take effect) | Fail-closed on writes; reads cacheable |
| Renditions / manifests | transcoded ladder | Derived; eventually present (after transcode) | Rebuild from master; gate playback on status=READY |
| CDN edge cache | segment copies | Eventually consistent (TTL + invalidation) | Fail-open: miss → fill from origin |
| View count | approximate total | Eventually consistent | Fail-open: show last-known / approximate |
| Search / recs | index, features | Eventually consistent (event-fed) | Fail-open: stale results acceptable |

The rule: **two strong-consistency islands — the raw master's durability and the catalog's visibility/status. Everything else is derived and heals from those two.**

Why visibility/status must be strong while delivery is eventual: a stale *view count* is harmless; a video that plays *after* a legal takedown is a serious failure. So `status` and visibility are authoritative and checked at `getPlaybackInfo`, and takedown additionally reaches into the eventually-consistent data plane (invalidate edges, revoke signatures) — see §13.4.

---

## 12. Migration Playbook (S1) — Evolving Under Load Without A Rewrite

How the system grows, in order, each step safe because derived data can always be rebuilt:

1. **v0 — MVP: one file, one resolution, served from the app.** Store the upload in object storage, save a row, stream it back through a signed URL. Correct, simple, won't scale — but real. No transcode, no ABR.
2. **v1 — Put a CDN in front.** Bytes now served edge-first; origin is the object store. Immediate egress + latency win, no API change. (Biggest single lever; do it early.)
3. **v2 — Add the transcode pipeline + ABR.** Introduce the durable queue, workers, the bitrate ladder, segmentation, and HLS/DASH manifests. Gate playback on `status=READY`. Old single-file videos keep working; new ones get the ladder. Backfill lazily.
4. **v3 — Resumable, direct-to-store upload.** Move upload bytes off the app tier; add resumability for large/flaky uploads.
5. **v4 — Storage tiering + lazy transcode for the tail.** Move masters to cold/archive; trim cold-tail renditions and re-transcode on demand. Pure cost reduction, no API change.
6. **v5 — Multi-region + regional shields + per-title encoding.** Geo-durable masters, nearest-edge routing, miss-coalescing shields, and ladders tuned per title to cut egress.
7. **v6 — Own the CDN / edge appliances + advanced codecs (AV1).** Cut transit cost at the largest scale; trade encode CPU for egress savings where the audience is large enough to amortize it.

The property that makes every step safe: **renditions, manifests, caches, and indexes are all derived, so any step that changes how they're built can fall back to "rebuild from the master + catalog."** There is never a moment where you risk the source of truth.

---

## 13. Failure Modes — With Recovery (Beat 10)

A staff interview lives or dies here. Each gets a detection and a response.

### 13.1 Transcode failure / poison input

- **Cause:** a corrupt, malicious, or unsupported upload; a worker bug; an OOM on an 8K file.
- **Detection:** job exceeds retry budget; probe-stage rejection.
- **Response:** retries with backoff; on repeated failure route to a **Dead-Letter Queue**, set `status=FAILED`, surface a clear error to the creator, and alert. **The master is untouched**, so a fixed encoder can reprocess later. Poison/abusive content is quarantined, never published.
- **Why it's safe:** the video simply never reaches READY; nothing half-broken is exposed.

### 13.2 Manifest references a missing/not-ready segment

- **Detection:** N/A — designed out.
- **Response:** **atomic publish.** The catalog flips to READY only after the full set of renditions + a valid manifest exists in the object store. Readers gate on `status`, so a player can never fetch a manifest that points at bytes that aren't there.

### 13.3 Viral-video cache-miss storm (thundering herd)

- **Cause:** a brand-new video goes viral; it's a cold miss at every edge simultaneously, so millions of edges fetch the same first segment at once.
- **Detection:** origin/shield QPS spike on a single key prefix.
- **Response:** **request coalescing at the regional shield** (collapse N concurrent misses for the same object into one origin fetch), plus **pre-warming** predicted-popular content to the edge. This turns "millions hit the origin" into "one shield fetch per region, then edge hits." Segment immutability + long TTL means once warmed it stays warm.
- **Why it's safe:** the origin is a backstop sized for *miss* traffic, not *delivery* traffic; coalescing keeps misses bounded.

### 13.4 Stale content after takedown / delete

- **Cause:** a video is deleted or legally taken down, but segment copies still sit in edge caches worldwide and signed URLs are still valid.
- **Detection:** N/A — must be handled, not detected.
- **Response:** (1) flip catalog `status=TAKEN_DOWN` so `getPlaybackInfo` stops issuing new URLs (authoritative, immediate); (2) **invalidate the CDN** for the `{video_id}/` prefix to purge edge copies; (3) **rotate the signing key / short signature TTL** so already-issued URLs expire fast; (4) for DRM content, refuse new license grants — even cached segments are useless without a key. Correctness comes from the catalog gate; the data-plane invalidation closes the window.
- **Mid-level mistake:** deleting only the DB row and assuming the bytes are gone. The bytes live in the data plane; you must reach it.

### 13.5 Origin / object-store region unavailable

- **Detection:** elevated cache-fill errors, region health.
- **Response:** masters and hot renditions are **replicated across regions**; the CDN fails over to fill from a healthy region. Edge-cached hot content keeps serving throughout (the long-TTL edge is itself a layer of availability). Only cold-miss traffic for that region degrades.

### 13.6 Upload interrupted mid-transfer

- **Response:** resumable sessions — the client resumes from the last acked part using the persisted `UploadSession`, not from byte 0. An abandoned session is GC'd after a TTL; no partial master is ever published (publish gates on a completed, checksum-verified master).

### 13.7 View-count loss or double-count

- **Response:** counts are **approximate and fail-open** — the playback path never blocks on them. The event stream is at-least-once; the rollup tolerates duplicates (idempotent windows / probabilistic counting). A lost count is a cosmetic inaccuracy, never a playback failure.

---

## 14. Staff-Level Tradeoffs

### 14.1 Cost Model (S2)

| Axis | What drives it | Lever |
| --- | --- | --- |
| **Egress bandwidth** (dominant) | bytes delivered to viewers | CDN edge hit rate; efficient codecs (AV1/VP9); per-title encoding; own-CDN/peering |
| **Transcode compute** | renditions × minutes × resolution | eager-vs-lazy (lazy for cold tail); fewer renditions for the tail; GPU encode; reuse across re-uploads |
| **Storage** | master + Σ renditions × replication × time | tier masters to archive; trim cold-tail renditions (re-make on demand); dedupe identical uploads |

The economic argument, stated crisply: **egress is the bill, transcode is the load, and the power-law is the lever.** Because a tiny head takes ~95% of views, you spend on edge capacity + full ladders for the head, and aggressively cheapen the tail (lazy transcode, archive storage, fewer renditions). A design that treats all videos uniformly overspends on both transcode and hot storage for content nobody watches. Rough shape: CDN egress and the transcode fleet dominate spend; the metadata DB is negligible.

### 14.2 Eager vs Lazy Transcode — The Defining Choice

| | Eager (transcode full ladder on upload) | Lazy / JIT (transcode on first view, or partial) |
| --- | --- | --- |
| Time-to-first-play (cold tail) | fast | slower first view (encode-on-demand latency) |
| Compute cost | pays for renditions nobody watches | pays only for what's watched |
| Storage | stores the full ladder forever | stores master + popular renditions |
| Best for | **licensed catalog** (small, all watched), large-channel uploads | **UGC long tail** (huge, mostly unwatched) |

The staff move is **hybrid by predicted popularity**: eager full ladder for the head (large channels, trending, licensed titles), a minimal ladder eagerly + the rest lazily for the tail. The threshold is a tuning knob set by `expected_views × storage/compute cost`.

### 14.3 Codec & Ladder Tradeoffs

- **H.264:** universal device support, cheap/fast encode, more bytes. Always ship it as the compatibility floor.
- **VP9 / AV1:** 30–50% fewer bytes (egress savings) but much costlier encode. Worth it only when the audience is large enough to amortize the encode cost over the egress saved — i.e. the head.
- **Per-title / per-scene encoding (Netflix):** tune the bitrate ladder to the content's complexity; a slideshow ships far fewer bits than an action scene at the same quality. Big egress win for a fixed catalog.

### 14.4 Team Boundary Design (S3)

Conway-law cut that matches the data flow — control-plane teams own metadata + APIs; the data-plane team owns the pipeline, storage, and CDN; the contract between them is *opaque references and signed URLs*:

| Service | Owns | Contract |
| --- | --- | --- |
| **Upload / Ingest** | resumable sessions, master write | `createUpload`, `completeUpload`; emits `MasterStored` |
| **Transcode Pipeline** | queue, workers, packaging, DRM | consumes `MasterStored`; writes renditions; emits `VideoReady` |
| **Catalog / Metadata** | `Video` rows, status, visibility | `getVideo`, `setVisibility`, owns the READY/TAKEN_DOWN gate |
| **Playback** | `getPlaybackInfo`, signed URLs, authz/geo/DRM gate | hands the player a manifest URL; **stateless, no bytes** |
| **Storage / CDN (data plane)** | object store, tiering, edge, shields, invalidation | serves bytes; exposes purge/invalidate |
| **View / Analytics (B8)** | view events, rollups | consumes `ViewLogged` |

The clean cut: **Upload + Catalog own the source of truth; Transcode + Storage/CDN own derived bytes; Playback is a thin stateless authorizer.** This lets the CDN/codec team iterate on delivery (new codecs, edge logic) and the pipeline team iterate on encoding without ever touching the catalog's data model — the org-level expression of "the planes meet only through references."

### 14.5 What Not To Build (S4)

Repeating the non-goals as deliberate scope cuts, because naming them is a staff signal: no live streaming (different invariant — realtime ingest, B2), no recommendation model (B16), no search ranking (B5), no comments/subscriptions feed (B1), no ads/monetization ledger (B7), no DRM key-server internals, no video player. Each is a different bucket with a different dominant invariant; pulling them in dilutes the design and burns interview time.

---

## 15. Mental Models To Carry Out Of This Note

1. **Two planes.** Metadata is small + mutable (your DBs); media is huge + immutable (object store + CDN). They couple only through opaque references and signed URLs.
2. **Bytes never touch your services on read.** The control plane hands out a URL; the viewer streams from the edge. This is what keeps the service tier small.
3. **Upload ≠ publish; raw ≠ playable.** Ack the durable master fast; transcode async into a segmented ladder; flip READY atomically only when the ladder exists.
4. **The master is sacred; everything else is derived.** Lose a rendition → re-transcode. Lose the master → data loss. Rebuild, don't restore.
5. **The client picks the bitrate, per segment.** ABR pushes adaptation to where the bandwidth signal lives; the server stays stateless.
6. **Segments are immutable ⇒ cache forever ⇒ ~99% edge hit.** That single property is the entire delivery economy.
7. **Popularity is power-law.** Tier storage and cache; eager-transcode the head, lazy-transcode the tail. This is the biggest cost lever.
8. **Egress is the bill; transcode is the load.** Keep returning to these two; everything else is rounding error.
9. **Takedown must reach the data plane.** Catalog gate (authoritative) + edge invalidation + short signed-URL TTL. Deleting the row is not enough.
10. **Playback stays up even when ingest is down.** Watching is the product; degrade uploads, never delivery.

---

## 16. Canonical Prompts (Beat 12)

- Design YouTube.
- Design Netflix (licensed-catalog variant: small trusted catalog ⇒ eager full-ladder + per-title encoding + heavy QC; no UGC moderation).
- Design Vimeo / a video-on-demand platform.
- Design Twitch **VOD** (the recorded tail; live ingest is the realtime bucket).
- Design a podcast / music streaming service (audio: simpler ladder, same plane split + CDN + tiering).
- Design an image-hosting / large-file-download service (no transcode ladder, but identical control/data-plane split, signed URLs, and CDN tiering).
- Design Google Drive / Dropbox video preview (file sync, B9, plus this bucket's transcode-for-preview).

All share the bucket's invariant. The differences are knobs: **UGC vs licensed** (moderation + eager/lazy transcode economics), **VOD vs live** (live is a different bucket), **video vs audio vs image** (size of the ladder, or no ladder), **DRM or not**. The storage model, plane split, pipeline shape, and delivery decision are identical.

---

## 17. Drill Questions (Beat 13)

- Walk the full path from "creator clicks upload" to "the video plays on a phone." Where is the ack, and why there?
- Exactly what makes a video "READY"? Show why a viewer can never fetch a manifest that points at a missing segment.
- A video goes viral in 60 seconds. Trace what happens at the edge, the shield, and the origin. What stops the origin from melting?
- Cost: estimate egress for 10M concurrent 1080p streams. Now justify eager vs lazy transcode for a UGC tail of a billion rarely-watched videos.
- How does ABR pick a bitrate? Where does the adaptation decision live, and why there rather than the server?
- A video is taken down for legal reasons. Prove it stops playing worldwide — including already-cached edges and already-issued URLs.
- Design resumable upload for a 4-hour 4K file over a flaky connection. What state do you persist, and what happens on a mid-upload crash?
- View count for a video getting 1M views/sec — why is `UPDATE … +1` wrong, and what replaces it?
- The master is in region A and region A goes down. What still works for viewers, and what degrades?
- Netflix vs YouTube: name three places the design diverges and the invariant behind each.
- 10× scale: where does this break first — egress, transcode compute, object storage, or the metadata DB? Defend your answer. (Hint: it's not the DB.)
- When would you store fewer renditions for a video, and how does the next viewer still get a smooth stream?

---

## 18. Coverage Cross-Check vs Standard Prep Platforms

Benchmarked against the canonical "Design YouTube" treatments (Design Gurus / *Grokking the System Design Interview*, Educative, Hello Interview, ByteByteGo, AlgoMaster/AlgoMonster). Their standard beats and where each lives here:

| Standard beat (their framing) | Where it is here |
| --- | --- |
| Requirements (functional / non-functional) | §1 |
| Capacity estimation & constraints | §3 |
| **System APIs** | §4.1 |
| Database schema / core entities | §4, §7 |
| High-level design — upload flow + streaming flow | §6, §8, §9 |
| Transcoding pipeline — **DAG scheduler + workers + temp storage** | §8 (+ pipeline SVG) |
| **GOP-aligned segments**, parallel encode | §8 |
| Adaptive bitrate streaming (HLS/DASH) | §9 (+ ABR SVG) |
| **Pre-signed URLs + resumable/multipart upload** | §4.1, §8 |
| CDN, caching, "80-20 / only popular on CDN" | §10 (tiering + power-law) |
| **Metadata sharding** (video_id vs channel_id) | §7.5 |
| **Video deduplication / Content-ID** | §8.1 |
| **Thumbnail storage at scale (Haystack)** | §8.2 |
| Cost optimization (codecs, CDN, tiering) | §10, §14.1–14.3 |
| Fault tolerance / failure handling | §13 |

Where this note deliberately goes **beyond** the course treatments (the staff bar): the explicit **control-plane / data-plane invariant** as the organizing idea (§0, §6), **eager-vs-lazy transcode economics** tied to the power-law (§10, §14.2), a **per-subsystem consistency model** (§11), a **no-downtime migration playbook** (§12), **failure modes with recovery** rather than a checklist (§13), and the **S1–S5 staff signals** (cost model, team boundaries, what-not-to-build, clarifying questions) that most course treatments omit.

---

## 19. References And Further Reading

- Netflix Technology Blog: "Per-Title Encode Optimization" and "Dynamic Optimizer" — the canonical per-title encoding case.
- Netflix Open Connect — owning the CDN / edge appliances + ISP peering to control egress cost.
- HLS (RFC 8216) and MPEG-DASH — the manifest + segment formats behind adaptive bitrate.
- "ABR algorithms" (BOLA / buffer-based adaptation) — how the player chooses bitrate per segment.
- YouTube engineering talks on Vitess (metadata scaling) and the transcode/serving pipeline.
- AWS reference architectures for VOD (MediaConvert + S3 + CloudFront) — a clean control/data-plane reference.
- *Designing Data-Intensive Applications* (Kleppmann) — derived data and the "source of truth vs derived views" framing used throughout this note.
- Facebook/Meta "Everstore" / haystack-style blob storage — small-object media storage at scale (adjacent for thumbnails/images).
- Prep-platform treatments benchmarked for coverage (§18): Design Gurus / *Grokking the System Design Interview*; Educative; Hello Interview, *System Design in a Hurry*; ByteByteGo / Alex Xu, *System Design Interview* Vol. 1–2; AlgoMaster / AlgoMonster "Design YouTube".
