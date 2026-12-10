# Web Crawler

## Understanding the problem

A web crawler follows links to discover public pages, saves raw copies for a developer search engine, and revisits pages on a schedule to pick up changes. Here, the crawler starts at an engineering blog's archive page and discovers articles such as `https://blog.syseng.example/posts/raft-leases`.

![The crawler queues pages by host and allows one active request per host by default. It saves the raw page and reads that copy to extract text and discover more links. The blog archive adds 100 links, and pages due for a revisit return to their host queue.](assets/web-crawler/00-crawl-overview.svg)

The crawler places the archive page's 100 article links into that blog's queue. One host scheduler controls when the next request can go to `blog.syseng.example` so workers never flood a small origin, while the rest of the fleet fetches other sites in parallel. After saving each raw page durably, the crawler extracts article text for search and feeds newly discovered links back into the queue.

---

## 1. Requirements and scope

### Functional requirements

- Start from seed URLs and follow outbound links to discover public web pages.
- Store fetched raw page copies and deliver extracted article text to a downstream search pipeline.
- Revisit known pages on a schedule, or on operator request, to capture edits and new posts.
- Allow operators to add seeds, trigger recrawls, and override per-host crawl limits, including an emergency stop for any site.

### Non-functional targets

- **Scale:** 10 billion fetch attempts per month across 50 billion known URLs.
- **Politeness:** Respect every site's published crawl rules (`/robots.txt`) and avoid overloading any origin host (at most one active request per host by default, with a cooldown between requests).
- **Freshness:** Priority sites (selected engineering blogs, security advisories, and status pages such as `blog.syseng.example`) reach search within 15 minutes of an update. Remaining pages share the crawl budget by importance and observed change rate.
- **Replayability:** Keep raw fetched page bytes readable for 30 days so parsers and search pipelines can reprocess pages after extraction bug fixes or schema changes.
- **Failure isolation:** A broken host, a site generating endless pagination links, or a burst of JavaScript-heavy pages must never stall ordinary HTML crawling for healthy sites.

### Clarifying questions

| Ask | Agreed answer | Why it changes the design |
| --- | --- | --- |
| Do we revisit all 50 billion known URLs every month? | Keep 50B URL records, but revisit only an eligible active subset within the 10B monthly budget. | Separates total metadata storage (driven by 50B URLs) from active crawl throughput (driven by 10B attempts/month) and forces priority scheduling. |
| How quickly must a new post or outage update appear in search? | Priority engineering blogs and status pages within 15 minutes; general docs can wait hours or days. | Requires prioritized scheduling and bounds how long any buffering step can delay urgent pages. |
| Do target pages need JavaScript execution to show their content? | Roughly 10% of attempts return an empty client-side JavaScript shell (such as interactive API explorers). | Forces a split between lightweight HTML fetching and heavier browser rendering so JavaScript pages do not bottleneck plain HTML. |
| How far back must downstream consumers re-read raw fetched pages? | 30 days of raw page history. | Sets raw storage retention and requires durable pointers from page metadata to saved bytes. |
| Must crawls originate from specific regions? | Start in one region (`us-east`); add regional crawling (`eu-west`) later. | Requires moving a host's crawl ownership cleanly across regions without two regions ever fetching the same host at once. |

### What not to build

This system delivers public HTML, extracted links, and deduplicated indexable text. Keep three neighboring concerns outside the crawler:

- **Search ranking and query serving:** Ranking models deploy frequently and need inverted indexes, link graphs, and query-time scoring. Stopping the crawler at extracted text lets search teams re-index and replay without risking origin politeness.
- **Authenticated or private crawling:** Storing login tokens or private cookies inside shared fetch fleets creates cross-tenant leak risks and legal exposure. Private wiki or intranet connectors belong in isolated, tenant-scoped ingestion services.
- **Bulk binary and media downloads:** Release tarballs and video files multiply ingress bandwidth by 100x and store bytes a text search pipeline never parses. Reject disallowed `Content-Type` headers early and cap decoded response size.

---

## 2. Problem-level sizing

Before choosing any storage engine or cluster topology, derive the physical rates and volumes directly from the requirements.

![Two calculations start from different inputs. Ten billion monthly attempts become roughly 4,000 attempts per second. Fifty billion known URLs at 200 bytes each occupy 10 TB before replication.](assets/web-crawler/02-sizing.svg)

**(1)** The monthly fetch budget gives the average request rate. A 30-day month has roughly 2.6 million seconds (`30 × 86,400`), so `10B attempts ÷ 2.6M s ≈ 3,850 attempts/s`. Round to 4,000 attempts/s average and plan for 8,000 attempts/s at a 2× traffic peak.

**(2)** The known URL set sizes durable metadata. Budgeting 200 B per record (URL, visit state, validators, and saved page pointer) yields `50B URLs × 200 B = 10 TB` of logical metadata, or 30 TB with 3× durability replication before indexes and storage overhead.

### Work per fetch attempt

Follow one attempt to size connections, compute, and link discovery. Assume one usable page per attempt for a conservative ceiling; in production, errors and unchanged responses produce less downstream work.

| Resource to size | Per attempt | At 4,000 attempts/s |
| --- | --- | --- |
| Open HTTP requests | 0.5 s in flight | `4,000 × 0.5 = 2,000` open (`8,000` at 2× peak, 1 s fetch) |
| Plain HTML fetch CPU | 5 ms CPU | `4,000 × 0.005 = 20` vCPUs saturated (`~35` vCPUs at 60% target) |
| Browser render CPU | 1 in 10 attempts needs 2 CPU-s | `4,000 × 0.1 × 2 = 800` vCPUs saturated (`~1,400` vCPUs at 60% target) |
| Outbound links | 50 links per usable page | `4,000 × 50 = 200,000` candidate links/s |

At steady load, arrival rate times average duration gives average concurrency (Little's Law). Notice the 40× compute asymmetry between plain HTML fetching (~35 vCPUs) and rendering just 10% of pages in headless browsers (~1,400 vCPUs). [Back-of-the-envelope estimation](../00-estimation/01-back-of-the-envelope-estimation.md)

### Network ingress, raw storage, and revisit budget

At 50 KB of raw HTML per usable page, network ingress averages 200 MB/s (`4,000 × 50 KB`) before extra browser subresources. At 25 KB per compressed page, raw archive writes average 100 MB/s and accumulate 250 TB over the 30-day replay window (`10B × 25 KB`).

At 10B attempts/month, one full pass across 50B known URLs takes at least five months. Revisiting 10M priority blog and advisory pages daily costs only `10M ÷ 86,400 ≈ 120 attempts/s` (3% of average capacity), leaving 97% for discovery, retries, and slower-changing docs.

---

## 3. Minimal baseline and core crawl loop

Start with the smallest end-to-end design that satisfies the functional requirements on a single region and modest URL count. The **Frontier** is the central URL store and scheduler: it remembers every known URL, tracks per-host cooldowns, and decides which page a worker may fetch next.

![Minimal five-component baseline crawler: Seed and Policy API feeds a Frontier that leases URLs to Fetch Workers, saves raw HTML to a Raw Page Store, and parses text for Search while looping discovered links back to the Frontier.](assets/web-crawler/03-baseline-architecture.svg)

**(1) Lease next due URL:** An idle fetch worker pulls a short-lived lease from the Frontier for `https://blog.syseng.example/posts/raft-leases`, along with its last stored page version tag (`ETag: "v3"`). The Frontier marks `blog.syseng.example` busy so no second worker fetches that host concurrently.

**(2) Fetch the page:** The worker checks cached `/robots.txt` rules, sends `GET /posts/raft-leases` with `If-None-Match: "v3"`, and receives `200 OK`, `ETag: "v4"`, and 50 KB of HTML in 0.5 s.

**(3) Save raw copy and update state:** The worker persists the raw HTML into the 30-day Raw Page Store and reports `FetchDone(status=200, duration=0.5 s, ETag="v4")` back to the Frontier, which clears the host lock, starts the cooldown timer, and schedules the next visit.

**(4) Parse and feed back links:** A parser reads the saved copy, strips navigation boilerplate, sends article text to Search, and queues newly discovered links back onto the Frontier.

### Public API and baseline state machine

| Caller | Interface | Responsibility |
| --- | --- | --- |
| Operator or publisher | `POST /v1/seeds`, `POST /v1/recrawl` | Submit starting URLs or request an immediate revisit. |
| Operator | `PUT /v1/hosts/{host}/policy` | Set per-host overrides (`blocked`, `max_active`, `delay_floor`). |
| Fetch worker | `Lease`, `FetchDone` | Pull one eligible host URL; report HTTP status, latency, and validators. |

In this baseline, each known URL moves through three states on the Frontier: `queued -> fetching -> scheduled`.

This five-component design works cleanly up to a few hundred million URLs on a single machine. At 50 billion URLs, 4,000 attempts/s, 200,000 links/s, and hostile public origins, five concrete pressures force it to evolve. Each of the next five sections fixes one pressure and introduces only the mechanism needed for it.

---

## 4. Scheduling at scale: host-sharded frontiers, politeness, and priority

### Why a shared queue breaks politeness, and why a single node cannot hold 50B URLs

Two failures hit the baseline Frontier as soon as traffic and URL volume grow. First, suppose the crawler fetches `blog.syseng.example/archive` and pushes its 100 article links into one shared FIFO queue. Because each URL looks distinct, 100 idle workers pull all 100 links at once and fire a 100× burst at one small blog, triggering `429` errors or IP bans. Second, storing 50B URL records requires 10 TB of logical metadata (30 TB with 3× replication), which exceeds one machine's SSD and RAM.

To keep one owner per host while scaling across machines, partition by hostname rather than full URL. Hash each hostname (`blog.syseng.example`) into 4,096 virtual partitions (`p14`) instead of using `hash(host) % N_shards` directly; virtual partitions let you move a busy host or add shards by reassigning small partition ranges instead of reshuffling every host. A small strongly consistent Control SQL database records which Frontier shard owns each partition (`p14 -> Shard 14`).

![A shared URL queue floods blog.syseng.example with 100 concurrent requests; one host owner serializes syseng while keeping workers busy on godb and graphql docs.](assets/web-crawler/01-trap-vs-invariant.svg)

**(1) Shared queue trap:** Each URL looks unique, so workers share no per-host state and fire a 100× burst at one blog.

**(2) One owner per host (`Shard 14`):** Routing every `blog.syseng.example` URL to Shard 14 enforces at most one active request (`W1 · lease L9`) while keeping `W2` and `W3` busy on `docs.godb.example` and `docs.graphql.example`.

**(3) Per-host cooldown:** While `blog.syseng.example` cools down until `10:00:05.5`, its remaining 99 URLs wait locally on Shard 14 without blocking other sites.

> [!NOTE]
> Partitioning by hostname instead of full URL hash keeps one host's cooldown timer and URLs on a single shard with zero cross-shard locks. The trade-off is host skew, handled below with per-host overflow and dedicated shard placement.

### Balancing priority and politeness inside Shard 14

Once Shard 14 owns hundreds of thousands of hosts, you need a scheduler inside the shard that satisfies two competing goals: fetch high-value pages first (priority), and wait out each host's cooldown before touching it again (politeness). Both obvious single-queue designs fail:

- **One priority queue sorted by urgency:** Suppose `blog.syseng.example` finishes a fetch at `10:00:00.5` and must cool down until `10:00:05.5`, while 50 urgent `blog.syseng.example` articles sit at the top of the queue. Meanwhile, `docs.godb.example` (normal priority) is eligible right now at `10:00:01.0`. If a worker pops the top item, it violates `blog.syseng.example`'s cooldown; if it scans past blocked entries to find an eligible host, every poll wastes CPU walking thousands of cooling URLs.
- **Only one FIFO queue per host:** Politeness becomes trivial (pick any host whose timer expired), but priority disappears. A breaking security advisory discovered on `blog.syseng.example` today waits behind 500 old archive links queued last week, and a massive site like `git.forge.example` consumes the same crawl turns as an urgent engineering blog.

No single queue can order by URL importance and host readiness at the same time. The fix is to split scheduling into two stages: a **front stage** that selects URLs by priority, feeding into a **back stage** that groups URLs by host and tracks each host's next allowed timestamp in a min-heap. This two-stage design is the [Mercator frontier architecture](https://marc.najork.org/papers/SRC-173.pdf#page=15).

![Inside Shard 14 at 10:00:01, slotted front priority queues feed a 3:1 selector into per-host pipes with SSD overflow; the circular binary min-heap pops eligible docs.godb.example (10:00:01.0) while higher-priority blog.syseng.example waits until 10:00:05.5.](assets/web-crawler/08-mercator-frontier.svg)

**(1) Front-end priority queues (`F1` to `F3`):** A background stager loads due URLs from SSD into priority tiers (`F1 Urgent` for engineering blogs and status pages, `F2 Normal` for reference docs, `F3 Low` for deep archives), scored by seed tier, change rate, sitemap `<lastmod>`, and link in-degree. A weighted selector drains them (3 urgent turns per 1 normal turn, skipping empty tiers) so urgent updates move fast without starving normal docs.

**(2) Back-end per-host FIFO pipes (`B1` to `B3`):** Each URL popped by the selector enters its host's dedicated FIFO pipe (capped in RAM, for example 1,000 URLs per host). If a massive host like `git.forge.example` hits that cap, excess URLs spill to its own per-host SSD overflow instead of evicting `blog.syseng.example` or `docs.godb.example`.

**(3) Ready-host binary min-heap:** Every non-empty, unleased host pipe holds one node in an in-memory binary min-heap keyed by `next_allowed_at`. At `10:00:01`, `docs.godb.example` (`10:00:01.0`) sits at the root above cooling `blog.syseng.example` (`10:00:05.5`), while leased `docs.graphql.example` is absent until its worker reports completion.

On `FetchDone`, Shard 14 computes an adaptive cooldown and reinserts the host into the heap:

```text
next_allowed_at = fetch_end + max(1 s floor, 10 × fetch_time, host_policy.delay_floor, Retry-After)
```

Scaling the delay by `10 × fetch_time` automatically backs off against slow origins (a 2 s origin waits 20 s) while holding fast CDNs to a 1 s floor.

> [!TIP]
> Splitting front priority queues from per-host back pipes lets workers find the next eligible host in `O(log H)` via the min-heap, instead of scanning past thousands of cooled-down URLs in one priority queue. The trade-off is extra staging bookkeeping per host.

### Durable scheduling state on Control SQL and Shard 14

The in-memory Mercator queues and min-heap only hold a small working set; all 50B URL records (10 TB logical), host timers, and future recrawl times must survive machine crashes on disk. An in-memory store cannot hold 10 TB economically, while crawling generates steady small updates (leases, cooldowns, new links) that an LSM tree (RocksDB on NVMe SSD) turns into sequential appends. Replicating each shard across a three-replica Raft group ensures a single machine crash never wipes active host cooldowns or forgets known URLs. At 1 TB of usable SSD per shard, 10 TB sets a floor of 10 shard groups; plan 16 to 32 NVMe shards for write throughput, compaction headroom, and hot-host isolation.

Storing everything in one table keyed by URL cannot answer "what is the next urgent URL due?" without a full scan, and storing due URLs in one global `(due_at, url_key)` index lets 500,000 normal links from a noisy host bury an urgent blog post. Control SQL and Shard 14 therefore separate ownership metadata from four purpose-built RocksDB column families:

![Control SQL ownership and policy tables paired with the four RocksDB scheduling column families on Shard 14.](assets/web-crawler/06-shard-state-layout.svg)

**(1) Control SQL (`shard_assignment`, `host_policy`):** Stores partition-to-shard ownership (`p14 -> Shard 14`) and operator overrides (`blocked`, `max_active`, `delay_floor`). Two fields guard against split ownership during shard moves (covered in Section 8): `epoch` (`7`) is a monotonically increasing version number bumped every time `p14` changes owners, and `valid_until` bounds how long Shard 14 may issue leases if it loses contact with Control SQL. Shards cache policy snapshots locally so brief Control SQL outages never stall live fetching.

**(2) Host record (`KEY: host`):** Tracks the active `lease_id`, `owner_epoch = 7` (the shard's current ownership version), and `next_allowed_at = 10:00:05.5`. Granting a lease is one atomic Raft check-and-set on that key.

**(3) URL record (`KEY: (host, url_hash)`):** Stores `canonical_url` (to break hash collisions), active `attempt_id` (`a19`, a per-visit token so a delayed retry cannot overwrite a newer attempt), validators (`ETag = "v4"`), `last_visit_at`, `next_visit_at = 16:00`, state, and a reference to the saved raw page. Notice the two independent clocks: the host row (`10:00:05.5`) paces all traffic to `blog.syseng.example`, while the URL row (`16:00`) schedules freshness for one article.

**(4) Priority due index (`KEY: (priority, due_at, url_key)`):** Placing `priority` ahead of `due_at` gives `O(1)` seek to urgent due items. A naive `(due_at, url_key)` key causes priority inversion whenever 500,000 normal URLs become due one second ahead of an urgent post-mortem.

**(5) Per-host SSD overflow (`KEY: (host, priority, due_at, url_hash)`):** When `git.forge.example` fills its in-memory back pipe, excess entries spill into this host-prefixed column family. The stager skips `git.forge.example` completely until its RAM pipe drains, keeping noisy hosts from clogging global due-index scans.

---

## 5. Deduplicating URLs and near-duplicate content

Our sizing showed 200,000 discovered links/s across 50B known URLs. Because navigation bars, footers, and documentation sidebars repeat the same links across thousands of pages, roughly 90% (`180,000/s`) point to URLs we already know. Querying SSD for 200,000 links/s saturates disk IOPS, and syndication aggregators republish identical articles under new URLs.

### Conservative URL canonicalization

Before checking any cache or routing a link to its shard, normalize surface variants into one canonical string so tracking parameters and fragments never create duplicate fetches.

![Three variants of the Raft leases post collapse through a normalization funnel into one canonical URL, hash by hostname to partition p14 on Shard 14, and land in one contiguous host-prefixed RocksDB key range.](assets/web-crawler/05-url-canonicalization.svg)

**(1) Normalize conservatively:** Resolve relative links (`/posts/raft-leases`) against the page URL or `<base>`, lowercase scheme and hostname, strip default ports (`:80`, `:443`) and `#fragments`, and drop known tracking parameters (`utm_source`, `fbclid`) via a site-aware allow/deny list. Preserve path case and meaningful query parameters unless confirmed equivalent.

**(2) Route by canonical hostname:** Hashing the canonical host sends every spelling of `blog.syseng.example` to `p14 -> Shard 14` from Section 4, so deduplication and politeness meet at the same owner.

**(3) Keep host keys contiguous:** Prefixing RocksDB keys by `(host, url_hash)` stores every `blog.syseng.example` URL side by side on SSD, improving prefix compression and partition splits while checking the stored `canonical_url` against hash collisions.

### Filtering 200,000 links/s and detecting near-duplicate content

Querying RocksDB on disk for all 200,000 canonicalized links/s quickly saturates SSD IOPS because roughly 90% (`180,000/s`) already exist in the store. A second problem appears after fetching: aggregators such as `digest.devnews.example/reprints/raft-leases` republish `blog.syseng.example`'s article under a new URL with a two-sentence intro or different sidebar. Exact hashing (SHA-256) flips completely when a single byte changes, so catching syndicated near-duplicates requires a similarity fingerprint (SimHash) where small edits flip only a few bits.

![A tapering URL deduplication funnel drops 160K/s repeats in an LRU cache before RocksDB Bloom filters; 6-block SimHash catches a syndicated Raft post.](assets/web-crawler/09-dedup-and-simhash.svg)

**(1) Hot-URL LRU cache (RAM):** Place a bounded LRU cache of recently seen canonical URLs inside parsers (and a second tier on Frontier shards). Zipfian docs sidebars and blog index links hit RAM, dropping roughly 80% (`~160,000/s`) before crossing the network or querying RocksDB.

**(2) RocksDB Bloom filters + exact check:** Only the remaining `~40,000 links/s` reach Frontier shards (~20,000/s new URLs plus ~20,000/s cold repeats). Per-SSTable Bloom filters skip disk reads for missing keys, leaving exact `(host, url_hash)` lookups only for cold repeats and ~1% false positives (~200/s on new lookups). At 10 bits per key across 50B URLs, one copy of the Bloom filters requires 62.5 GB RAM (`50B × 10 ÷ 8`), or ~188 GB across all three Raft replicas. [LSM Trees](../04-storage/04-lsm-trees.md)

> [!TIP]
> Bloom filters only skip SSD reads for *unseen* URLs (negatives); for the 90% of links that are repeats, the SSTable holding the key returns positive and still triggers disk I/O unless the hot-URL LRU absorbs them in RAM first.

> [!WARNING]
> Never drop a candidate URL on a Bloom filter positive alone. False positives can silently discard new pages; always confirm against the exact `(host, url_hash)` record in RocksDB.

**(3) Boilerplate stripping + SHA-256 + 64-bit SimHash:** After fetching `digest.devnews.example/reprints/raft-leases`, parsers strip navigation chrome and sidebars first (shared HTML templates make unrelated docs look identical), run SHA-256 to catch verbatim mirrors, and compute a 64-bit SimHash over weighted word shingles (overlapping 3-to-5-word phrases) to catch near-duplicates within Hamming distance `<= 3`. Even when a reprint is grouped as a duplicate for search, still extract and emit its outbound links.

**(4) 6-block SimHash index at 50-billion scale:** Linearly scanning 50B stored 64-bit fingerprints per fetched page is impossible at 4,000 pages/s, so parsers index bit prefixes to fetch a tiny candidate bucket. Splitting 64 bits into 4 chunks of 16 bits guarantees at least one matching chunk for `k <= 3` differing bits, but each 16-bit bucket still averages `50B ÷ 65,536 ≈ 770,000` candidates. Following [Manku, Jain, and Das Sarma (§3.1.1)](https://par.cse.nsysu.edu.tw/resource/paper/2017/170425/Detecting%20NearDuplicates%20for%20web%20crawling.pdf#page=3), split the 64 bits into 6 blocks (10–11 bits each). By the pigeonhole principle, at least 3 of the 6 blocks must match identically (Blocks 2, 4, 5, and 6 match in the figure). Indexing all `C(6, 3) = 20` three-block ~32-bit combinations shrinks the average bucket from `770,000` down to `50B ÷ 2^32 ≈ 12` candidates to verify by exact 64-bit Hamming distance.

<details><summary>Worked 4-bit SimHash example (how term weights produce stable fingerprints)</summary>Hash each weighted word shingle to an N-bit vector, adding its weight where the bit is 1 and subtracting where the bit is 0; the sign of each column forms the final fingerprint. For a 4-bit toy example: `raft` (weight 3, hash `1011`) adds `+3, -3, +3, +3`; `lease` (weight 3, hash `1101`) adds `+3, +3, -3, +3`; `quorum` (weight 2, hash `0011`) adds `-2, -2, +2, +2`. Column sums are `+4, -2, +2, +8`, giving `1011`. Adding a minor word `notes` (weight 1, hash `0010`) shifts sums to `+3, -3, +3, +7`, leaving the fingerprint unchanged at `1011`.</details>

---

## 6. Archiving 250 TB cheaply without stalling freshness

### Why storing one object per page fails

At 10 billion pages per month, writing each fetched page as its own S3 or GCS object incurs `10B × $0.005 / 1,000 ≈ $50,000/month` in PUT request fees alone and turns 30-day reprocessing into billions of random reads.

### Packed 1 GB WARC files and age-capped flushing

Instead of writing individual objects, fetch workers stream accepted HTML bodies to Archive Packers, which bundle roughly 40,000 pages into sealed 1 GB files in the standard [WARC 1.1 format](https://iipc.github.io/warc-specifications/specifications/warc-format/warc-1.1/) in object storage. Packing drops monthly PUT volume from 10B objects down to 250,000 PUTs/month (`250 TB ÷ 1 GB`, costing `~$1.25/month`).

Compressing each page as an independent gzip member inside the 1 GB file lets any parser read a single article via one `HTTP Range: bytes=100000000-100024999` request without downloading the surrounding gigabyte. Retain WARC packs slightly past the 30-day replay window and embed `expires_at` in every pointer so lagging consumers detect expired bytes explicitly.

Packing introduces a freshness trade-off: across 20 packers, 4,000 pages/s is 200 pages/s per packer, so filling 1 GB (40,000 pages) takes ~200 s (and much longer off-peak). To protect the 15-minute freshness target for priority blogs and advisories, seal every pack on whichever arrives first: 1 GB size or a 30-to-60-second age cap (with an optional 10-second flush pool for urgent feeds).

### Decoupled host release and atomic outbox handoff to Kafka

Packing creates two coordination traps, plus a downstream coupling risk:
1. Holding `blog.syseng.example`'s host lease until a 30-second WARC pack seals blocks the blog for 30 seconds instead of its 5-second cooldown.
2. Letting the Archive Packer notify parsers directly while Shard 14 updates URL state separately creates split state if either side crashes mid-flight.
3. Calling parsers synchronously from the fetch path couples crawl politeness to parser crashes, extraction deploys, and 30-day bulk replays.

To break all three couplings, split completion into two steps (`FetchDone` then `ArchiveReady`), add a fifth RocksDB column family (Outbox CF) on Shard 14, and hand off pointer events asynchronously through Kafka:

![Packed 1 GB WARC object storage with byte-range reads paired with decoupled host release and Shard 14's atomic Raft outbox relay to Kafka.](assets/web-crawler/07-archive-and-outbox.svg)

**(1) Packed WARC byte pointer:** Each durable page is addressed by `(object_key, byte_offset, record_length, expires_at)`. Parsers issue a single 25 KB HTTP Range read against immutable object storage.

**(2) Step A (`FetchDone` at 0.5 s):** As soon as HTTP I/O finishes, the worker calls `FetchDone(L9, a19, 0.5 s)` on Shard 14 and streams HTML to an Archive Packer. Shard 14 releases the host lease immediately (`next_allowed_at = 10:00:05.5`) and moves `a19` to `awaiting_archive` with a commit deadline (if the worker crashes before the packer receives the body, the deadline expires and Shard 14 retries under `a20`).

**(3) Step B (`ArchiveReady` + Transactional Outbox):** Once object storage persists `crawl-0042.warc.gz`, the packer sends `ArchiveReady(a19, epoch=7, pointer)` to Shard 14. Shard 14 commits three writes in one atomic Raft + RocksDB batch: the URL record (`state = scheduled`, `WARC pointer`), the next due-index entry (`16:00`), and an Outbox entry (`seq 9041 · h42/a19`) for `page.fetched`. An async outbox relay publishes `page.fetched` to Kafka and frees acknowledged batches with RocksDB `DeleteRange` instead of point-deleting processed queue rows, which leaves millions of LSM tombstones that slow down range scans.

Parsers consume `page.fetched` independently, read the WARC byte range, emit canonical article text to `page.indexable` for Search, and send LRU-filtered new links back to Frontier shards via `url.discovered`.

> [!TIP]
> Routing `ArchiveReady` back through Shard 14 and an async Kafka outbox adds one extra Raft commit (~12K–24K small commits/s cluster-wide, or ~500–1,500/s per shard), but guarantees search never indexes an uncommitted attempt and isolates crawler politeness from parser outages or 30-day replays.

---

## 7. Open-web safety, JavaScript rendering, and adaptive recrawls

Crawling the open internet exposes fetch workers to hostile hosts, SSRF attacks, infinite link traps, dynamic JavaScript apps, and wasted recrawls of unchanged pages.

### Three safety checkpoints for untrusted origins

If HTTP workers and headless browsers open sockets directly to arbitrary web links, any redirect bug or untrusted JavaScript subrequest can probe internal cloud metadata (`169.254.169.254`), skip `/robots.txt`, or overwhelm a small server when two domains on different shards resolve to the same IP. Funnelling every outbound connection through a dedicated Egress Proxy fleet in an isolated VPC subnet creates one hardened choke point before traffic leaves the network, backed by response stream limits and post-parse link filters:

![Three defensive stages: an octagonal Egress Proxy shield checks robots.txt, local async DNS, SSRF/rebinding blocks, and a cross-shard shared-IP Redis semaphore; a vertical valve pipeline caps deadlines, redirects, and gzip bombs; a parser sieve drops git.forge commit-pagination traps while allowing releases and docs.](assets/web-crawler/10-egress-safety-and-traps.svg)

**(1) Before connecting (Egress Shield and local async DNS):** The Egress Proxy enforces cached `/robots.txt` rules, resolves hostnames via a dedicated non-blocking local DNS pool (Unbound or CoreDNS, ~2 s timeout, avoiding blocking OS `getaddrinfo()` calls and public resolver throttling), rejects private/loopback/metadata IPs (`127/8`, `::1`, RFC 1918, `169.254.169.254`), and checks a regional shared-IP concurrency cap.

**(2) During the response (stream valves):** Enforce a hard 10 s wall-clock deadline against slowloris origins, cap redirect chains at 5 hops (re-running SSRF and `robots.txt` checks on every hop, and re-enqueuing cross-host redirects onto the target host's shard), and stream decompression through a 5 MB decoded-byte valve so a 10 MB gzip bomb expanding to 10 GB aborts mid-stream.

**(3) After parsing (spider traps and HTML directives):** Self-hosted Git UIs (`git.forge.example`) generate unbounded commit-pagination and diff URLs (`/commits?page=101 -> 102 -> 103...`). Track discovered URL counts per `(host, path_template)` and drop new admissions once a template exceeds its budget, cutting off `/commits?page=*` while `/releases/v4.2` and `/docs/install` keep crawling. Respect `<link rel="canonical">`, `noindex`, and `nofollow`, and cap total queued URLs per host on each shard.

Two details inside Checkpoint 1 catch subtle failures in production:

- **Robots policy ([RFC 9309](https://www.rfc-editor.org/rfc/rfc9309.html#section-2)):** Cache `/robots.txt` per `(scheme, host, port)` up to 24 hours and apply longest-path matching inside the matching `User-agent` group (falling back to `*`). Under RFC 9309, `4xx` (such as `404`) permits crawling, while `5xx` or unreachable rules without a valid cache pause crawling for that origin. Treat published `Crawl-delay` as voluntary policy alongside `host_policy` overrides, and remember `/robots.txt` is crawl guidance, not access control (preventing indexing requires `noindex`).
- **Cross-shard shared-IP semaphore:** Host sharding gives one owner per hostname, yet two independent sites (`notes.compiler.example` on Shard 3 and `blog.syseng.example` on Shard 14) can share one small VPS at `203.0.113.50`. Before opening a socket, the Egress Proxy acquires a concurrency slot in a regional Redis semaphore keyed by destination IP (exempting multi-tenant anycast CDNs like Cloudflare, Fastly, and Akamai).

```text
# https://git.forge.example/robots.txt
User-agent: *
Disallow: /commits
Disallow: /diff
Allow: /releases/
Sitemap: https://git.forge.example/sitemap.xml
```

> [!WARNING]
> Never validate DNS in one step and let an HTTP client resolve the hostname again. An attacker can return a `TTL = 0` public IP during validation and `169.254.169.254` a millisecond later (DNS rebinding); resolve once in the Egress Proxy and connect straight to that validated IP while sending the original `Host` header and TLS SNI.

### Adaptive conditional recrawls and two-pass JavaScript rendering

Two sources of waste dominate ongoing crawl cost if every revisit downloads full HTML and runs a browser. First, most revisited documentation pages have not changed since the last visit; blindly downloading, archiving, and re-parsing 50 KB of unchanged HTML wastes bandwidth, WARC storage, and parser CPU. Second, Section 2 showed that rendering every URL in a headless browser would take roughly 8,000+ vCPUs, even though 90% of pages already include complete article text in raw HTML. Conditional requests (`If-None-Match`) eliminate wasted recrawls, and a two-pass fetch splits cheap HTTP from expensive browser rendering:

![Band A shows conditional GET with ETag v4 at 16:00 branching at a decision diamond into a cheap 304 interval extension or a 200 text-change check; Band B shows an Empty JS shell decision diamond routing 90% plain HTML straight to WARC and 10% SPA docs like docs.graphql.example/explorer into a bounded browser queue.](assets/web-crawler/11-recrawl-and-js.svg)

**(1) Send stored validators:** When `blog.syseng.example/posts/raft-leases` comes due at `16:00`, the worker sends `If-None-Match: "v4"` (and `If-Modified-Since`) per [RFC 9110 conditional requests](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.2).

**(2) Cheap `304 Not Modified`:** On `304`, Shard 14 extends the recrawl interval (`6 h -> 12 h`, capped by page class), preserves the existing WARC pointer, and skips archiving and parsing entirely.

**(3) Meaningful text-change check on `200 OK`:** Dynamic sidebars and deploy timestamps alter raw HTML bytes without changing article content. Compare the hash of extracted main text before shortening the interval (`6 h -> 3 h`); if only chrome changed, hold the interval steady. Drop persistent `404`/`410` URLs from the active schedule.

**(4) Pass 1 (cheap HTTP for all 4,000 attempts/s):** Every URL hits lightweight HTTP workers first (~35 vCPUs). Roughly 90% (`3,600/s`) return full HTML and stream straight to Archive Packers.

**(5) Pass 2 (bounded browser queue for empty SPA shells):** When an interactive API portal (`docs.graphql.example/explorer`) returns an empty `<div id="root"></div>` shell (~10%, `400/s`), the HTTP worker releases its host lease via `FetchDone` and enqueues a `job_kind = RENDER` visit into a bounded render queue. Sandboxed Chromium workers pull render leases from the same host owner and route every script, fetch, and XHR subrequest through the Egress Proxy with strict wall-time and subrequest caps.

> [!TIP]
> Running a cheap HTTP pass before headless browsers keeps plain HTML at ~35 vCPUs instead of burning ~8,000+ vCPUs rendering every page, at the cost of a second host visit for the ~10% of URLs that truly need JS.

> [!WARNING]
> An HTTP `304` on a single-page app's `index.html` shell does not prove the rendered docs stayed unchanged, because its JSON API bundle can update independently. Track SPA recrawl freshness from extracted rendered DOM text instead of shell ETags.

---

## 8. Multi-region ownership and safe shard movement

Rebalancing shards inside a region or moving `blog.syseng.example` (partition `p14`) from `us-east` to `eu-west` creates a classic split-brain race. Suppose `us-east` stops scheduling `p14` and hands ownership to `eu-west`, but a `us-east` worker froze in a 15-second garbage-collection pause right before sending its HTTP GET or returning `ArchiveReady`. When that worker wakes up, `eu-west` is already crawling `blog.syseng.example`; without fencing, the stale worker either fires a duplicate request at the blog or overwrites `eu-west`'s newer URL record.

Two distinct consensus layers prevent that overlap: inside a region, each Frontier shard's three-replica Raft group recovers single-node failures with zero committed data loss; across shards and regions, Control SQL's `shard_assignment` table enforces single partition ownership via a monotonically increasing `owner_epoch`.

![Band A shows zero-overlap handoff from us-east epoch 7 to eu-west epoch 8 via drain, Raft state transfer, and a circular SQL CAS switch; Band B shows a stale epoch-7 worker blocked by two octagonal gates at the Egress Proxy and eu-west Shard.](assets/web-crawler/13-ownership-handoff.svg)

**(1) Stop new leases and drain (`us-east`, `epoch = 7`):** `us-east` stops granting leases for `p14` and waits for in-flight fetches to complete or reach their lease deadline. Incoming `url.discovered` links for `p14` buffer safely in Kafka during the brief pause.

**(2) Transfer committed state:** `eu-west` loads a RocksDB/Raft snapshot of `p14` and tails the Raft log up to `us-east`'s last committed entry, preserving cooldown timers, due queues, URL rows, and pending outbox items.

**(3) Atomic epoch flip (`eu-west`, `epoch = 8`):** The Shard Coordinator runs a compare-and-swap on `shard_assignment` (`epoch 7 -> 8`, owner = `eu-west`). `eu-west` waits any remaining host cooldown plus a clock-skew margin before issuing its first lease (`a20`).

**(4) Network fencing at the Egress Proxy:** If a `us-east` worker holding `epoch = 7` lease `L9` freezes in a GC pause and wakes up late, the Egress Proxy checks the lease deadline embedded in the request token and blocks the outbound GET before it hits the network.

**(5) Write fencing at the `eu-west` shard:** If that stale worker already downloaded HTML before pausing and sends a late `ArchiveReady(epoch=7, a19)`, `eu-west` rejects it because `7 < 8` (and `a19 != a20`), keeping `a20` intact while unreferenced WARC bytes expire in 30 days.

> [!NOTE]
> Fencing at both the Egress Proxy and the Frontier shard covers two different failures: shard epoch checks prevent state corruption on commit, while proxy lease-deadline checks stop duplicate outbound traffic from ever reaching the origin site.

If `us-east` loses connectivity to Control SQL during a partition, it stops issuing new leases as soon as its `valid_until` authority window expires. For disaster recovery when an entire region goes dark without a clean drain, maintain an asynchronous cross-region replica of committed shard state, wait one full maximum lease deadline plus cooldown before promoting `eu-west` at `epoch = 8`, and reconcile any ambiguous in-flight attempts or outbox entries.

---

## 9. Full evolved architecture and request lifecycle

Every component earned across Sections 4 through 8 now fits into three clean layers: a small Control Plane, a Crawl & Archive Data Plane, and an Async Parsing & Feedback Loop.

![Control plane writes policies and partition epochs to SQL; Frontier shards lease work to fetch and browser pools behind an octagonal Egress Proxy; archived WARC pointers commit to the shard outbox and drive async parsing and link feedback.](assets/web-crawler/03-architecture.svg)

**(1) Control plane:** Seed & Policy API writes overrides to Control SQL; the Shard Coordinator manages partition leases and `CAS` epochs, while Frontier shards cache policy snapshots locally.

**(2) Frontier shards (`Shard 14`):** Host-partitioned RocksDB + 3× Raft shards running Mercator priority queues, per-host pipes with SSD overflow, ready-host min-heaps, and the transactional outbox.

**(3) Fetch and browser pools:** Stateless HTTP workers (~35 vCPUs) handle 100% of first passes; isolated Chromium workers (~1,400 vCPUs) render only the ~10% empty SPA shells.

**(4) Egress Proxy + local DNS:** Single outbound security boundary enforcing `/robots.txt`, non-blocking local DNS, single-resolution SSRF protection, lease-deadline fencing, and cross-shard shared-IP caps.

**(5) Archive Packer + WARC Object Storage:** Bundles 40,000 independently gzipped pages into 1 GB immutable WARC packs (flushing at 1 GB or 30–60 s) and sends fenced `ArchiveReady` callbacks to Shard 14.

**(6) Async parsing, dedup, and search handoff:** Outbox relays publish `page.fetched` to Kafka; parsers run byte-range WARC reads, SHA-256 + 6-block SimHash dedup, emit canonical text to `page.indexable`, and return LRU-filtered canonical links via `url.discovered`.

### End-to-end trace of one Raft article fetch

Follow `https://blog.syseng.example/posts/raft-leases` at `10:00:00` UTC through the full system:

![Sequence of attempt a19: Shard 14 grants lease L9, the Egress Proxy validates the public IP and fetches ETag v4 in 0.5 s, FetchDone immediately starts the 5 s host cooldown, and ArchiveReady triggers one atomic Raft commit for URL state and the page.fetched outbox.](assets/web-crawler/04-crawl-lifecycle.svg)

**(1) Grant lease (`10:00:00`):** Shard 14 pops eligible `blog.syseng.example`, commits lease `L9` and attempt `a19` in Raft, and hands the HTTP worker `ETag: "v3"`, `epoch = 7`, and a strict deadline.

**(2) Validate and fetch:** Egress Proxy checks lease deadline, `/robots.txt`, and validated public IP, then forwards `GET /posts/raft-leases` (`If-None-Match: "v3"`). The origin replies `200 OK`, `ETag: "v4"`, 50 KB HTML in 0.5 s.

**(3) Release host immediately (`10:00:00.5`):** Worker calls `FetchDone(L9, a19, 0.5 s)` and streams HTML to an Archive Packer. Shard 14 clears the host lease, starts the 5 s cooldown (`10:00:05.5`), and moves `a19` to `awaiting_archive`.

**(4) Fenced archive + outbox commit:** Once `crawl-0042.warc.gz` is durable, the packer sends `ArchiveReady(a19, epoch=7, off=100 MB, len=25 KB)`. Shard 14 verifies `epoch == 7` and `a19` current, then atomically commits URL state (`scheduled`, `16:00`), due entry, and `page.fetched` outbox row.

### Internal wire contracts and URL state transitions

Every internal call carries `owner_epoch` and `attempt_id` so delayed retries cannot corrupt newer state:

```text
Lease        { lease_id: "L9", attempt_id: "a19", owner_epoch: 7, url_key: "blog.syseng.example:h42",
               etag: "v3", job_kind: "HTTP", deadline_ms: 10:00:10.0 }

FetchDone    { lease_id: "L9", attempt_id: "a19", owner_epoch: 7, status: 200,
               duration_ms: 500, etag: "v4", retry_after_s: 0 }

ArchiveReady { attempt_id: "a19", owner_epoch: 7, url_key: "blog.syseng.example:h42",
               archive: { object_key: "crawl-0042.warc.gz", offset: 100000000, length: 25000, expires_at: "+30d" } }

page.fetched { event_id: "h42/a19", url_key: "blog.syseng.example:h42", attempt_id: "a19",
               fetched_at: "10:00:00.5",
               archive: { object_key: "crawl-0042.warc.gz", offset: 100000000, length: 25000, expires_at: "+30d" } }
```

| Fetch outcome | Complete URL state transitions |
| --- | --- |
| Changed HTML (`200`) | `queued -> fetching -> awaiting_archive -> scheduled` |
| Unchanged conditional GET (`304`) | `queued -> fetching -> scheduled` (skips archive and parser) |
| Empty JavaScript shell | `queued -> fetching -> queued (job_kind = RENDER)` |

### Summary of derived views and caches

| Derived structure | Rebuilt or refreshed from | Role |
| --- | --- | --- |
| Ready-host min-heap | Host records and staged back pipes on Shard 14 | Pops the next eligible host in `O(log H)` RAM without SSD scans. |
| Hot-URL LRU cache | Observed links on Parser and Frontier nodes | Drops ~80% of repeated Zipfian links in RAM before RocksDB. |
| RocksDB Bloom filters | Keys inside each SSTable (~62.5 GB per full copy) | Skips SSTables that cannot contain a new URL; positives verify exactly. |
| 6-block SimHash index | Compact fingerprint log of indexed articles | Detects syndicated near-duplicates even after 30-day WARC packs expire. |
| Local DNS and robots caches | Authoritative DNS and origin `/robots.txt` | Cuts external lookups at the Egress Proxy. |
| Search index | `page.indexable` Kafka stream | Serves search queries independently of crawl scheduling. |

---

## 10. Scaling bottlenecks and failure modes

### Four physical scaling cliffs

Adding stateless HTTP workers solves none of the four bottlenecks that appear at 10 billion attempts/month. Each deep dive above targeted one of these four physical limits:

![Four scaling bottlenecks at 10B attempts per month: 180K repeated links per second, host skew on Shard 14, the browser CPU gap, and small-object PUT fees.](assets/web-crawler/12-scaling-bottlenecks.svg)

With those capacity ceilings mitigated, the remaining operational risk is component failure along the crawl, archive, and parsing pipeline.

### Operational failure modes and recovery

| Failure or symptom | System response and recovery | What to inspect |
| --- | --- | --- |
| Fetch worker crashes mid-request | Egress Proxy enforces lease deadline; Shard 14 waits for lease expiry + conservative cooldown, then retries as a new `attempt_id`. | Expired lease rate, stuck egress sockets, retries per host. |
| Worker crashes after `FetchDone` before archive seals | Host cooldown still holds cleanly; `a19` stays in `awaiting_archive` until its commit deadline expires, then retries as `a20`. Orphaned WARC bytes expire in 30 days. | Age of URLs in `awaiting_archive`, packer drop metrics. |
| Outbox publisher crashes after URL row commits | Restarted relay scans pending Outbox CF entries from RocksDB and replays `page.fetched`; parsers deduplicate by `event_id` (`h42/a19`). | Oldest pending outbox sequence age, Kafka publish retries. |
| Parser crashes mid-batch | Kafka consumer resumes from last committed offset, re-reads WARC range, upserts search docs by `(document_id, crawl_version)`, and emits `url.discovered` idempotently. | Kafka consumer lag, duplicate index-write metrics. |
| Origin replies `429` or `503` | Shard 14 applies exponential host backoff honoring any longer `Retry-After`, and pauses the host on sustained errors. | `429`/`5xx` rate by host and by shared origin IP. |
| Infinite spider trap floods links | Parser path-template cap drops excess URLs (`git.forge.example/commits?page=*`); shard per-host overflow and queue caps isolate peer hosts. | New URLs per fetched page, top host queue depths. |
| Search indexing lags near 30-day WARC expiry | Alert well before oldest unread Kafka offset nears WARC retention; throttle low-priority discovery or extend bucket retention temporarily. | Oldest unread `page.fetched` age vs WARC `expires_at`. |
| Local DNS stalls on dead authoritative server | Async DNS aborts at ~2 s timeout, briefly caches negative/SERVFAIL, and backs off the host without blocking workers. | DNS p99 latency, resolver timeouts, negative-cache rate. |

An urgent engineering post can miss its 15-minute freshness target in three independent places: waiting in Shard 14's due queue, buffering inside an Archive Packer, or lagging behind Kafka consumers at the Parser or Search Indexer. Instrument each stage's age separately so on-call engineers immediately spot where lag grew, and keep an operator stop flag in `host_policy` that propagates to shards and egress proxies within seconds whenever a site owner requests a halt.

---

## 11. Evolution, cost, and team boundaries

### Phased rollout and migration

Climb each architectural tier only when measured workload metrics cross its trigger:

![Ascending four-stage migration staircase with workload triggers: single-node crawler under 500M URLs, host-sharded frontier over 1 TB SSD, WARC packing over 100M objects/month, and separate browser and regional pools.](assets/web-crawler/14-growth-stages.svg)

**(1) Single-node crawler (`< 500M` URLs):** Start with one process backed by local RocksDB, an in-memory per-host ready heap, and plain HTTP fetching. Measure admission rate, queue age, politeness errors, and SSD write amplification before adding distributed coordination.

**(2) Host-sharded frontier (`> 1 TB` SSD or scheduler saturation):** Split the URL keyspace into 4,096 virtual host partitions in Control SQL. Cut over with zero politeness overlap by pausing leases per partition batch, snapshotting contiguous host ranges onto the target shard, verifying row counts, flipping `shard_assignment` at a higher epoch, and resuming after one cooldown interval.

**(3) Packed WARC archives (`> 100M` objects/month):** Deploy dual-format parsers first so readers support both legacy single-page pointers and `(object_key, byte_offset, record_length)` WARC pointers. Enable WARC writers on a 1% canary slice, replay samples to verify gzip framing and checksums, then roll to 100%.

**(4) Browser pools and multi-region shards (`> 5%` JS loss or geo latency):** Add the bounded Chromium pool only when audits confirm material indexable text loss on empty JS shells, and add regional shards using the epoch-fenced handoff from Section 8.

> [!CAUTION]
> Changing URL canonicalization rules in production alters `url_hash` for existing URLs and can trigger a sudden re-crawl storm across billions of pages. Deploy dual-lookup first (check both new and legacy canonical hashes in RocksDB and migrate hits lazily) before retiring the old rule.

### Monthly cost model

Illustrative cloud list rates (`$0.005` per 1,000 PUTs, `$23/TB-month` object storage, `~$30/vCPU-month` compute) show which levers dominate the bill at 10B attempts/month:

```text
Item                        Calculation                                        Illustrative monthly cost
--------------------------  -------------------------------------------------  -------------------------
Object PUTs (unpacked)      10B PUTs × $0.005 / 1,000                          ~$50,000 / mo  (eliminated)
Object PUTs (1 GB WARC)     250K PUTs × $0.005 / 1,000                         ~$1.25 / mo
WARC storage (30-day)       250 TB × ~$23 / TB-mo (standard tier)              ~$5,800 / mo
HTTP fetch compute          ~35 vCPUs (20 sat, 60% util) × ~$30                ~$1,050 / mo
Browser render compute      ~1,400 vCPUs (10% JS, 60% util) × ~$30             ~$42,000 / mo
Frontier NVMe + Raft (3×)   30 TB replicated across ~36 NVMe nodes             ~$14,000 / mo
```

Two levers control almost the entire bill: cutting the JS render rate from 10% down to 5% saves `~$21,000/month`, and packing 40,000 pages per 1 GB WARC object removes `$50,000/month` in PUT fees while leaving 30-day storage at `~$5,800/month`. Track both cost per million attempts and cost per million net-new indexed articles so spider traps and duplicates show up directly in spend.

### Team and consistency boundaries

Align service ownership with failure domains and deployment cadence (Conway's Law) so one team's release cannot break origin politeness:

| Team | Owns | Interface contract |
| --- | --- | --- |
| Scheduling & Frontier | Host ownership, Mercator queues, URL/due state, Raft shards, shard handoffs | `Lease`, `FetchDone`, fenced `ArchiveReady`, `page.fetched` outbox |
| Fetch, Egress & Archive | HTTP workers, Chromium pool, Egress Proxy, local DNS, SSRF/IP caps, WARC packers | Safe outbound traffic honoring lease deadlines; durable `ArchiveReady` pointers |
| Content & Search | Kafka parsers, boilerplate extraction, SimHash index, link extraction, search indexing | Replay `page.fetched`; emit LRU-filtered `url.discovered` and `page.indexable` |
| Operations & Site Trust | `host_policy` overrides, emergency stop flags, freshness and error SLOs | Seconds-level stop-flag propagation and site-owner incident response |

Host admission, `shard_assignment` epochs, and Shard 14's `(URL row + due entry + outbox)` write batch require strong consistency because relaxing them violates politeness or loses fetched pages. By contrast, the SimHash near-duplicate index, hot-URL LRU caches, and downstream search index tolerate bounded eventual lag, monitored continuously against freshness and duplicate-rate SLOs.

---

## 12. Interview variants and check yourself

### Canonical interview variants

| Prompt | How the design adapts |
| --- | --- |
| Developer search & tech-blog aggregator | Seed with RSS/Atom feeds, sitemaps, and status pages; reserve urgent priority for engineering blogs and advisories; enforce a 10-to-30-second WARC flush cap; strip code-theme chrome before SimHash. |
| Package registry & release monitor | Drop open-ended link discovery and SimHash; use a fixed package URL table, conditional GETs, tight JS-render budgets, and release-driven recrawl intervals. |
| Public RFC & research paper archive | Extend WARC retention from 30 days to years (cold/glacier tiers), record cryptographic provenance hashes, allow PDF `Content-Type` with larger byte caps, and focus on document-level deduplication. |
| Partner API ingestion pipeline | Keep host-sharded rate budgets, retries, and Egress Proxy isolation; replace HTML parsing and link discovery with partner pagination cursors and schema validation. |

### Check your understanding

1. **An urgent incident post-mortem on `blog.syseng.example` sits in `F1 Urgent`, while `docs.godb.example/v2/lsm-compaction` sits in `F2 Normal`. Why can `docs.godb.example` run first?**
<details><summary>Answer</summary>Priority queues only govern how URLs enter each host's back pipe; host eligibility governs when a worker may send traffic. At `10:00:01`, `blog.syseng.example` is cooling down until `10:00:05.5`, so `docs.godb.example` (`10:00:01.0`) sits at the root of the ready-host min-heap and leases immediately.</details>

2. **You extract 200,000 links/s against 50 billion known URLs, and 90% are repeats. Why do RocksDB Bloom filters fail to eliminate SSD reads for those 90%, and how do you fix it?**
<details><summary>Answer</summary>A Bloom filter negative rules out an SSTable, but for the ~180,000 repeated URLs/s the file holding the key returns positive and still requires an exact lookup (potentially hitting SSD). Putting a hot-URL LRU cache in RAM on parsers and shards drops ~80% of repeats before they ever reach RocksDB.</details>

3. **Why does keying the SSD due queue by `(due_at, url_key)` break under a noisy code host like `git.forge.example`, and how does this design fix it?**
<details><summary>Answer</summary>Two reasons: omitting `priority` from the prefix forces scans past 500,000 normal commit pages due at `10:00` before reaching an urgent post due at `10:00:01`, and once `git.forge.example`'s RAM queue fills, every stager scan repeatedly walks and skips its entries. Keying the due index by `(priority, due_at, url_key)` gives `O(1)` seek per tier, and spilling capped hosts to a separate `(host, priority, due_at, url_hash)` overflow column family isolates noisy sites completely.</details>

4. **`us-east` (`epoch = 7`) hands partition `p14` to `eu-west` (`epoch = 8`). A GC-paused `us-east` worker wakes up holding lease `L9` / attempt `a19`. How does the system stop both a double fetch and a stale overwrite?**
<details><summary>Answer</summary>Two independent fences stop it. If the worker sends an outbound HTTP GET, the Egress Proxy blocks it because `L9`'s lease deadline expired during the handoff drain. If the worker already downloaded HTML and sends a delayed `ArchiveReady(epoch=7, a19)`, `eu-west` rejects the write because `7 < 8` (and `a19 != a20`), while orphaned WARC bytes expire in 30 days.</details>

5. **An attacker publishes a link with `TTL = 0` DNS returning a public IP on the first lookup and `169.254.169.254` a millisecond later. How do you block this SSRF attack?**
<details><summary>Answer</summary>Never resolve DNS twice. Resolve once inside the isolated Egress Proxy via local async DNS, reject loopback, RFC 1918, and cloud metadata IPs, and connect directly to that validated IP while passing the original `Host` header and TLS SNI. Repeat the check on every redirect hop and browser subrequest.</details>

6. **Shard 14 commits `blog.syseng.example`'s URL row with its WARC pointer, then crashes before Kafka receives `page.fetched`. Must the crawler download the article again?**
<details><summary>Answer</summary>No. The URL update and the pending `page.fetched` outbox row committed inside the same Raft-replicated RocksDB batch, and the WARC bytes are already durable in object storage. When Shard 14 recovers (or a Raft follower takes over), the outbox relay publishes `page.fetched`, and parsers deduplicate by `event_id` (`h42/a19`).</details>

7. **Packing 40,000 pages into 1 GB WARC files cuts monthly PUT fees from `$50,000` to `$1.25`. How do you prevent batching from breaking the 15-minute freshness target for priority engineering blogs?**
<details><summary>Answer</summary>At 200 pages/s per packer, filling 1 GB takes ~200 s (and longer off-peak). Seal every pack on whichever comes first: 1 GB size or a 30-to-60-second age cap (with an optional 10-second flush pool for urgent feeds), keeping independent per-record gzip framing so parsers immediately byte-range read new articles once sealed.</details>

---

## Related notes

- [Back-of-the-envelope estimation](../00-estimation/01-back-of-the-envelope-estimation.md)
- [Object Storage](08-object-storage.md) for extent packing and immutable byte-range pointers
- [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md) and [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md)
- [LSM Trees](../04-storage/04-lsm-trees.md), [Bloom Filters](../09-specialized-structures/01-bloom-filters.md), and [Inverted Index](../09-specialized-structures/03-inverted-index.md)
- [Messaging and Streams](../08-async/01-messaging-and-streams.md) and [Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md)
