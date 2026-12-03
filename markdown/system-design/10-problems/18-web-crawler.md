# Web Crawler

A Pune news site publishes a metro update at `https://news.pune.example/metro/line-3`. A crawler starts with the publisher's homepage, follows the link to the article, and saves the HTML for a search indexer. It also finds new links on the article and schedules future visits. Publisher names and URLs in this design are fictional. Times in the walkthrough are IST.

![A Pune homepage links to the metro article. The crawler fetches the article, saves it for search, and queues its newly discovered links.](assets/web-crawler/01-one-page-lifecycle.svg)

**(1)** The crawler follows a link from a starting URL, called a **seed**. **(2)** It fetches the article when the host is ready. **(3)** It saves the page for downstream readers and sends newly found links back to the scheduler.

---

## 1. The trap, the invariant, and the recognition signal

### The trap

The Pune homepage links to 100 articles on the same host. Add those URLs to a shared queue and 100 idle workers can all contact the same publisher at once. Each worker sees a different URL. They need shared state about the host to know whether a request is already in progress.

Assign all URLs for `news.pune.example` to Shard 14. Its scheduler keeps one active request and one next-allowed time for the host. It can keep other workers busy on other hosts while Pune waits.

### The invariant

**Each host has one owner that enforces its crawl rules and admits at most one active request by default.** A high-priority URL, a retry, and work resumed after a shard move all pass through that owner. A request begins only when its host is eligible.

A separate rule protects the downstream handoff. A published archive pointer refers to bytes that have already been saved durably.

### The recognition signal

Crawling continuously discovers work from external websites. Each host controls what you can fetch and how quickly you can return. A batch ingestion system can reuse the host scheduler when it reads partner endpoints. A price tracker with a fixed URL list mainly needs the recrawl scheduler.

## 2. Requirements

- Accept seed URLs, XML sitemaps, and requests to revisit a page. Fetch public HTML, follow links, and revisit changing pages.
- Respect publisher rules and crawl budgets. Bound the damage one slow response, broken site, or runaway URL pattern can cause.
- Save fetched content and let search consumers read it at their own pace. Avoid sending a second search document for an already indexed copy of the same article.
- Support pages that need JavaScript in a separate worker pool.
- Plan for 10 billion page fetch attempts per month and 50 billion known URLs. Give selected publisher homepages a 15-minute freshness target. Allocate the remaining visits by priority and observed change rate.

Search ranking, login flows, and bulk media downloads are out of scope (S4). The crawler supplies public HTML, extracted links, and a stream of indexable content.

## 3. Clarifying questions (S5)

| Ask | Example answer | Design decision |
| --- | --- | --- |
| How much of the known URL set stays active? | Keep 50B records. Revisit only an eligible subset on a schedule. | Size metadata from the full set and fetch capacity from scheduled attempts. |
| How quickly must a change be visible? | Selected publisher homepages within 15 minutes. | Reserve work for those pages and measure time to indexed content. |
| Which pages need a browser? | Assume 10% of attempts need a second pass. | Budget browser CPU separately and limit its queue. |
| How much raw history can consumers replay? | Keep page archives for 30 days. | Expire archive pointers and cap event replay to the retention window. |
| Where do requests originate? | Start with one region. Add regional ownership when needed. | Keep one owner per host through failover and migration. |

## 4. Sizing

![Ten billion attempts per month lead to about 4,000 attempts per second. Three branches estimate candidate links, archive bandwidth, and concurrent HTTP fetches.](assets/web-crawler/14-sizing.svg)

**(1)** Use about 2.5 million seconds in a month. `10B ÷ 2.5M ≈ 4,000 attempts/s`. With a peak twice the average, plan for 8,000/s. For a first estimate, assume every attempt returns a changed HTML page with 50 links and a 25 KB compressed archive record. Use decimal units.

- **(2) Link checks.** `4,000 × 50 ≈ 200,000 links/s`. Size link admission for candidates. Many links will be repeats.
- **(3) Archive writes.** `4,000 × 25 KB ≈ 100 MB/s`. One month at the assumed volume is about 250 TB before replicas. Multiply the actual archive record rate by retention if many attempts return errors or unchanged pages.
- **(4) HTTP concurrency.** `4,000/s × 0.5 s ≈ 2,000 requests in flight`. A 2× peak with 1-second responses means about 8,000 in flight. Measure socket limits, CPU, and timeout behavior before picking a fleet size.

The same throughput estimates two other costs. At **50 KB on the wire per HTML response**, ingress is roughly **200 MB/s** before browser assets and retries. At **10% needing a browser**, `400 renders/s × 2 CPU-seconds ≈ 800 vCPUs` just for rendering. The HTTP pass runs for all 4,000 pages/s. At 5 ms of CPU each, it needs around 20 vCPUs before headroom.

Size URL metadata independently. `50B URLs × 200 B/row ≈ 10 TB` logical, or `30 TB` with three copies before indexes and SSD headroom. At 10B attempts/month, revisiting all 50B would take at least **five months**. The active subset needs its own budget. For example, 10 million pages once a day uses about 100 attempts/s if you round a day to 100,000 seconds. Failed attempts, first visits, and high-frequency visits spend from the same budget. Browser subrequests and robots fetches also spend from each host's allowance.

## 5. API and access patterns

| Caller | Operation | Data path |
| --- | --- | --- |
| Operator or publisher | `POST /v1/seeds`, `POST /v1/recrawl` | Normalize the URL and send it to the owning shard. |
| Operator | `PUT /v1/hosts/{host}/policy` | Set a crawl delay, request cap, or stop flag. |
| HTTP or browser worker | `Lease`, `FetchDone` | Take one eligible job. Return the status and network completion time. |
| Archive packer | `ArchiveReady(attempt_id, pointer)` | Report where the durable page bytes live. |
| Parser or search indexer | Read `page.fetched` or `page.indexable` | Consume independently of fetch workers and replay by event ID. |

The high-rate operations are a lookup for each candidate URL, a small state transition for each attempt, and a streaming write for each saved page. The scheduler needs fast lookup by host and efficient access to work that is due.

## 6. Source of truth

### Scheduler records on SSD

![Shard 14 stores a Host record, URL record, ordered queue entry and Outbox entry in RocksDB. The host row shows when Pune can be contacted, the URL row shows when the article is due again, and the outbox points to the archived attempt.](assets/web-crawler/10-state-layout.svg)

These are **ordered key-value records in RocksDB on Shard 14's SSDs**, shown as rows so the keys and fields are visible. The shard leader commits changes through a three-replica Raft log, then each replica applies the committed batch to RocksDB. The rows show the completed Pune fetch.

1. **Host record.** The normalized hostname is the key. It holds the active lease and the earliest time any next request may start. Pune becomes eligible at **10:00:05.5**. While a lease is active it carries the lease ID, expiry, and ownership epoch.
2. **URL record.** The key combines the host and a hash of the cleaned URL. The value retains the full URL, attempt ID and state, last and next visit times, HTTP validators, and the latest archive pointer. The article is due again at **16:00**. Another Pune article can run when the host is ready.
3. **Due queue entry.** Key it by `(due_at, url_key)` so two URLs can share a timestamp and a time scan finds only work that is due. The entry carries the priority. The queue and URL row move together in the same shard write batch. A separate in-memory ready heap helps pick hosts.
4. **Outbox entry.** The shard writes a pending `page.fetched` record in the same batch that commits the URL's archive pointer. A publisher sends it to Kafka. If it crashes after sending, it may send again. Consumers use the stable event ID to deduplicate.

### Control rows and archive files

![The coordinator reads SQL host assignment and policy rows. A separate diagram shows the URL archive pointer resolving to a byte range in a WARC object.](assets/web-crawler/11-archive-layout.svg)

**(1)** The control database is relational. Its **assignment table** maps a routing partition to an owner, region, and ownership epoch. The owner must renew its authority before it expires. A **host policy table** stores operator overrides keyed by hostname. The shard keeps fetched robots rules in an expiring cache keyed by the URL's scheme, host, and port.

**(2)** Object storage holds sealed **Web ARChive (WARC)** files. A record contains the fetched URL, timestamp, and response. Compress each record independently so a reader can retrieve one record with a byte-range read. The Pune pointer identifies `crawl-0042.warc.gz`, offset **100 MB**, length **25 KB**. The URL record and event carry the same pointer. [WARC 1.1 specification](https://iipc.github.io/warc-specifications/specifications/warc-format/warc-1.1/)

Keep the archive longer than the supported replay horizon. Archive pointers carry an expiry so lookup and replay consumers can tell when bytes are no longer available. A longer-lived URL record can still answer when the page was last seen.

## 7. Derived views and caches

| Helper | Rebuild or refresh from | Why it exists |
| --- | --- | --- |
| Ready-host min-heap | Host records and due queue entries | Find the next eligible host by time without scanning SSD. |
| RocksDB Bloom filters | The keys in each SSD table file | Skip files that cannot contain the URL. Verify possible matches against the exact record. |
| Content fingerprint index | A compact log of fingerprints for indexed pages | Find copies of the same article across different URLs, even after the raw archive expires. |
| DNS and robots caches | DNS answers and each site's rules file | Reduce repeated external requests. |
| Search index | `page.indexable` | Answer searches outside the crawler. |

A Bloom filter can say a URL *might* exist. Treating that as a confirmed match silently drops new pages. The owning shard makes the admission decision using its exact record. [RocksDB Bloom filters](https://github.com/meta/rocksdb/wiki/RocksDB-Bloom-Filter)

## 8. Key design and host ownership

![A tracking parameter and a comments fragment are removed from two Pune URLs. Both resolve to one normalized URL and the same RocksDB key on Shard 14.](assets/web-crawler/02-url-canonicalization.svg)

**(1)** Resolve relative links against the page URL, lowercase the scheme and hostname, remove the default port and fragment, and strip known tracking parameters under a site-aware policy. Preserve path case, meaningful query parameters, and their order unless there is evidence that a site treats variants as equivalent.

**(2)** Route by normalized hostname. The host hash selects a stable logical partition. The assignment table maps that partition to Shard 14. Changing a partition's owner moves its hosts together.

**(3)** Within a shard, key the exact URL record by `(host, url_hash)`. This puts one host's keys in a contiguous range for scans and migration. Compare the canonical URL on a key match and use the full URL as a tie-breaker if hashes collide. The shard creates the URL row and due entry in one commit if the URL is new. A repeated discovery leaves its recrawl schedule in place.

A large publisher can fill more of its shard's disk than many small sites. Cap waiting work per host first. Move a large host's partition to dedicated capacity if it still dominates. The host continues to have one owner and one crawl budget.

## 9. Baseline architecture

![The control plane sets host policy and shard ownership. The crawl path goes from frontier to fetch workers and archive. A durable page event goes to the parser, which produces new links and indexable pages.](assets/web-crawler/03-architecture.svg)

**(1)** The control plane accepts seeds, updates crawl policy, and assigns partitions. The data plane runs each fetch. **(2)** The frontier is the scheduler that holds due URLs and hands eligible work to workers. **(3)** The packer reports a durable archive pointer to the shard, which publishes `page.fetched` from its outbox. **(4)** The parser reads that pointer and emits two independent results. `url.discovered` feeds the scheduler. `page.indexable` carries content that passed the duplicate checks to search.

### Following the Pune fetch

![The shard leases attempt a19, the worker fetches v4 in half a second, the host can be fetched again five seconds later, and archive commit makes a replayable event available.](assets/web-crawler/04-crawl-lifecycle.svg)

1. **Lease.** An idle worker polls a shard for work. At 10:00, Shard 14 grants lease `L9` and records URL attempt `a19` in the same write batch. The worker gets the old ETag `"v3"` and a deadline. A lease is a time-limited reservation to send traffic for that host.
2. **HTTP fetch.** The worker checks the host rules and requests the article with `If-None-Match: "v3"`. The publisher returns `200`, new HTML, and `"v4"` in half a second.
3. **Release the host.** Once network I/O ends, the worker reports `FetchDone`. With a five-second pause, another request to Pune may start at 10:00:05.5. The URL attempt waits separately for its archive write. A deadline lets the shard retry the attempt if the packer never acknowledges it.
4. **Commit the page.** After object storage confirms the sealed object, the packer returns the byte range. The shard checks that `a19` is still current and commits the URL state and outbox entry together. The article is due at 16:00. The outbox publisher can retry the event without fetching the page again. [Event and record fields](#appendix-implementation-details)

Packing trades a short publication delay for fewer objects. Flush on size or age so a quiet worker does not leave a fetched page waiting indefinitely. The delay between fetch and index belongs in the freshness budget.

## 10. Scheduling by priority and host readiness

Suppose Shard 14 also owns the host for a Kochi ferry timetable.

![At 10:00:01 a high-priority Pune article is blocked by the host's cooldown, while an ordinary Kochi article is eligible and can be leased.](assets/web-crawler/05-mercator-frontier.svg)

**(1)** Once a URL is due, its priority controls how quickly it enters a host's waiting queue. A Pune service update can have higher priority than an archived timetable. **(2)** The host's eligibility time controls when any of its waiting URLs can run. At 10:00:01, Pune waits until 10:00:05.5, so the fetcher can take the normal-priority Kochi article now. **(3)** A min-heap gives the scheduler the earliest eligibility time. A leased host stays out of the ready heap until its network request finishes.

This is a Mercator-style split between priority queues and per-host queues. Give the high-priority tiers more turns when staging URLs, and bound each host's in-memory queue. Store overflow and future work on SSD. Within an eligible host, reserve a share for normal work so it still makes progress. [Priority admission example](#priority-admission) · [Najork and Heydon, High-Performance Web Crawling](https://marc.najork.org/papers/SRC-173.pdf#page=15)

Set the next allowed time after the request ends. Start with a one-second floor, use `10 × fetch time` when that is longer, and honor a longer configured delay or `Retry-After`. Slow intake if queue age or archive lag grows faster than workers can drain it. Extra workers mainly help when there are enough eligible hosts.

## 11. Deduplicating URLs and page content

| Case | When to check | What the crawler does |
| --- | --- | --- |
| The same Pune URL appears in an article and a sitemap | Before scheduling a new URL | One canonical URL row and one initial visit. |
| A Mumbai publisher republishes the Pune article word for word | After fetching and extracting article text | Hash the normalized text. Keep both URL records and link the copy to the original search document. |
| The Mumbai copy has a slightly different introduction | After exact text comparison | Compare similarity fingerprints. Treat a close match as evidence for grouping. |

Save accepted fetched content before parsing so extraction can be replayed. Extract links even from a copied article. The Mumbai page can point to useful local sources. The parser acknowledges the input event after its outputs are durable. A retry can emit the same outputs again, so downstream consumers apply them idempotently.

**SimHash** makes similar texts likely to have fingerprints with only a few differing bits. The lookup index first finds likely candidates and then compares the full fingerprints. Small chunk keys return large candidate lists at web scale. Use wider combined keys, shard the lookup service, and measure candidate count and detection quality. [Worked lookup](#simhash-candidate-search)

## 12. Fetching politely and safely

![Three points limit crawler traffic: host rules before a request, a time and byte budget during it, and per-host admission limits on links found afterward.](assets/web-crawler/07-spider-traps.svg)

1. **Before connecting.** Check the site's rules and the operator stop flag. Resolve names with a bounded, asynchronous DNS client. Isolate workers from internal networks and restrict them to validated public destinations, including redirects and browser requests. Apply per-host limits and an additional shared-IP budget for non-CDN origins. IP budgets must be coordinated across host shards because several publishers can share one server.
2. **During a response.** Cap the total request duration, redirect count, and decompressed bytes. Stop slow responses before they occupy a worker indefinitely. A redirect to another origin requires that origin's policy and request budget.
3. **After parsing.** Track URL growth by site and path pattern. A Jaipur exam calendar can generate a `next month` link forever. Cap how many links that calendar can add and let other paths continue. Queue caps also bound the damage from a buggy parser.

For `robots.txt`, apply the rules for the crawler's user agent and origin. A `404` can allow crawling under this design's policy. A `5xx` or network failure without usable cached rules pauses the origin until a refresh succeeds. Honor backoff on `429`. Treat any configured crawl delay as crawler policy. [RFC 9309](https://www.rfc-editor.org/rfc/rfc9309.html#section-2)

## 13. Revisiting pages

![The next Pune visit sends the stored ETag. A 304 retains the existing content and reschedules the URL. A 200 goes through archive and parsing and can shorten the interval if content changed.](assets/web-crawler/12-recrawl.svg)

**(1)** At 16:00 the shard sends the article back through the normal host scheduler. The worker sends `If-None-Match: "v4"`. **(2)** A `304 Not Modified` updates visit times and keeps the existing content reference. There is no new body to archive or parse. **(3)** A `200` saves a new version. Compare the normalized article text to see if it changed before increasing its recrawl frequency. [HTTP conditional requests](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.2)

A page on a six-hour interval might move to twelve hours after an unchanged visit, or three hours if the article text changed. Set bounds by page class and remove persistently unavailable URLs from the active schedule. Reserve part of the budget for fresh publisher feeds and homepages. Newly discovered URLs pass through the same host eligibility check.

## 14. Rendering JavaScript and batching archives

### Rendering an empty HTML shell

![Every job takes the HTTP path first. Complete HTML goes to the archive. An empty Nashik bus timetable shell queues a separately scheduled browser visit.](assets/web-crawler/08-js-rendering-pipeline.svg)

**(1)** Fetch the HTML for a Nashik bus timetable. If it already contains the routes and links, send it to the archive. **(2)** If it contains only an empty shell and a script, release the original lease and write a render job to the shard's due queue. **(3)** A sandboxed browser takes a new scheduled visit. Its network gateway serializes same-host requests within the lease and applies each destination's rules and budget to cross-host requests. Cap the render time and total requests. A bounded browser pool and queue protect ordinary HTTP work during spikes.

Some JavaScript sites serve an unchanged shell while the underlying data changes. Track freshness for the rendered page separately. A `304` on the shell cannot establish that the timetable still has the same routes.

### Packing WARC files

At 25 KB per record, about **40,000 pages** fit in a **1 GB** archive. Seal a pack when it reaches the size target or an age limit. Fewer large objects reduce object creation requests and make bulk replay sequential. Small byte-range reads remain available for individual pages. The packer can add workers as traffic grows, with the cost that low-rate workers seal smaller packs. [Archive layout](#control-rows-and-archive-files)

## 15. Multiple regions and shard movement

![Ownership moves from the Mumbai shard to the Hyderabad shard by stopping new leases, draining active requests, copying committed state and moving to a higher epoch.](assets/web-crawler/13-ownership-handoff.svg)

**(1)** The Mumbai shard stops leasing work for the Pune partition. It drains outstanding network requests and saves the latest host timers, due queue, and committed URL and outbox records. **(2)** The Hyderabad shard catches up to that committed state. Any ambiguous attempt is retried after its deadline and cooldown. **(3)** The coordinator atomically assigns the partition to Hyderabad at epoch 8. Only the new owner can grant new leases for it. Other regions forward newly discovered Pune links to the current owner.

Use the same procedure when splitting scheduler capacity within one region. During failover, enforce lease deadlines at the network gateway and account for clock skew and cooldown before granting new leases. Check the ownership epoch on state writes to reject stale results. A region that loses access to the ownership service stops admitting work when its authority expires. Automatic regional recovery also needs a replica with the committed state. A standby restored from a lagging snapshot needs a separate recovery procedure for missing records and pending events.

## 16. Failure modes

| Symptom | Recovery | What to inspect |
| --- | --- | --- |
| Worker disappears during a request | Enforce the network deadline, honor a conservative cooldown, and retry under a new attempt ID. | Expired leases, stuck I/O, retries per host. |
| Worker crashes after `FetchDone` or archive seal | The attempt waits for its commit deadline. Retry if no pointer committed. Unreferenced sealed bytes age out with their pack. | Age of attempts awaiting archive. |
| Publisher crashes after the URL state commits | Replay the pending event from the outbox. Consumers deduplicate by event ID. | Oldest pending outbox entry, publish retries. |
| Parser restarts mid-batch | Replay `page.fetched`. Upsert search documents by stable ID and admit discovered URLs idempotently. | Consumer lag, archive expiry, duplicate output. |
| Pune replies `429` or `503` | Back off for that host, honoring any longer `Retry-After`. Pause on repeated errors. | Errors and crawl rate by host and origin IP. |
| One site creates millions of new URLs | Apply path and host caps. Pause new admissions for the pattern if needed. | New URLs per fetched page, longest host queues. |
| Indexing falls behind | Track oldest unread event against archive retention. Slow input or extend retention before unread archives expire. | Oldest event age, archive age and disk budget. |

A fresh homepage can miss its target in the frontier, at the packer, or downstream at search. Measure each stage's age separately. Keep an operator stop flag for publishers that report excessive traffic.

## 17. Migration playbook (S1)

![Four build stages progress from one reliable crawler to host shards, then archive batching, then browser and regional capacity. Each stage has a trigger.](assets/web-crawler/09-growth-stages.svg)

1. **(1) One process.** Start with a disk-backed URL set, one per-host scheduler, and public HTML. Measure admission rate, queue age, and politeness errors.
2. **(2) Host shards.** Add logical partitions when one machine reaches its SSD or scheduler limit. Move whole host partitions using the [ownership handoff](#15-multiple-regions-and-shard-movement).
3. **(3) Packed archives.** Introduce WARC when object count and request cost grow. Deploy readers that understand both old per-page pointers and WARC byte ranges before changing writers. Replay a sample and check record contents before broadening rollout.
4. **(4) Browser and regional pools.** Add browser workers when missing page text matters. Add regions when geography materially affects latency or availability. Limit each rollout and measure its effect on publisher error rates, freshness, and cost.

## 18. Staff-level tradeoffs

### Cost model (S2)

At the assumed rates, browser rendering needs about **800 vCPUs**, and the first HTTP pass about **20 vCPUs** before headroom. Lowering the render share from 10% to 5% saves about 400 vCPUs at the same attempt rate. Measure lost indexable text before tightening the render rule. Archive compression, retention, and the changed-page fraction determine storage bytes. Batching mainly saves object requests. [Worked cost estimates](#worked-cost-estimates)

### Team boundaries (S3)

| Team | Owns | Contract |
| --- | --- | --- |
| Scheduling | Host budgets, due work, ownership and URL state | `Lease`, `FetchDone`, and committed attempts |
| Fetch and storage | Safe network I/O, browser isolation, archive writes | Durable `ArchiveReady` pointer per accepted attempt |
| Content and search | Parsing, deduplication, search indexing | Replay `page.fetched`, emit `url.discovered` and `page.indexable` |
| Operations | Publisher policy, incident response, regional moves | Stop flag, freshness and error budgets |

Ownership and request admission need coordinated state. URL rows and their due entries need atomic updates on the owning shard. The fingerprint index and search index can lag by a bounded amount. Keep a measurable duplicate rate and freshness target so you know when that lag matters.

## 19. Interview variants

| Prompt | Adapt the design |
| --- | --- |
| Index Indian regional news | Seed with sitemaps and feeds, prioritize homepages, and measure freshness by publisher. Preserve language information and keep near-duplicate thresholds conservative across languages. |
| Track prices from a known catalogue | Replace open-ended link discovery with a fixed URL list, conditional requests, and a recrawl budget. |
| Collect public research articles | Raise retention and replay requirements. Give archive format, provenance, and document-level deduplication more weight. |
| Read from partner APIs | Reuse per-host budgets and retries. Replace HTML parsing with validation of the partner response schema. |

## 20. Check your understanding

1. **A breaking Pune story is waiting and a Kochi page has lower priority. Why might Kochi run first?**  
<details><summary>Answer</summary>Pune is still cooling down. Only eligible hosts can issue work. The scheduler can send the Kochi request while Pune waits.</details>

2. **The Pune URL row committed, but Kafka never received the page. Does anyone need to download it again?**  
<details><summary>Answer</summary>The same batch that committed the pointer saved the pending event. The publisher can replay the outbox. A consumer that sees the event twice handles it by ID.</details>

3. **After a half-second fetch, why are there two next times in the database?**  
<details><summary>Answer</summary>The host can accept another request after a short cooldown. The URL is scheduled for its next freshness check hours later. Those decisions belong to different records.</details>

4. **How do you double the size of the crawl fleet without doubling traffic to one publisher?**  
<details><summary>Answer</summary>Assign new workers to additional eligible hosts. If you move a partition, drain the old leases, transfer the timers with the committed data, and switch ownership at a new epoch.</details>

5. **How many monthly attempts would it take to revisit all 50B URLs every month?**  
<details><summary>Answer</summary>At least 50B attempts, five times the example's budget, before new URLs, retries, or high-frequency pages. Control freshness by explicitly budgeting the active subset.</details>

## Appendix. Implementation details

### Event and record fields

| Record or message | Fields used by the design |
| --- | --- |
| Host state | `host, next_allowed_at, lease_id, lease_expires_at, owner_epoch` |
| URL state | `url_key, canonical_url, attempt_id, state, last_visit_at, next_visit_at, etag, last_modified, archive_pointer` |
| Due entry | Key `(due_at, url_key)`, value `priority, job_kind` |
| Archive pointer | `object_key, byte_offset, record_length, expires_at` |
| `Lease` and `FetchDone` | `lease_id, attempt_id, owner_epoch` identify both messages. The lease adds validators and a deadline. The result adds status, duration, validators, and any backoff. |
| `page.fetched` | `event_id, url_key, attempt_id, fetched_at, archive_pointer` |
| `url.discovered` | `canonical_url, source_url, priority` |
| `page.indexable` | `document_id, canonical_url, crawl_version, extracted_content` |

The happy-path URL states are `queued → fetching → awaiting_archive → scheduled`. An unchanged plain HTML page goes from `fetching` straight to `scheduled` on a `304`. An empty shell goes back to `queued` with a render job. Deadline recovery replaces the old attempt ID before handing out a retry. Check the ID on each result so an old worker cannot overwrite a newer fetch. Use one immutable event identity per completed attempt and order competing index updates by crawl version.

### Priority admission

When both tiers have work, take three entries from the urgent queue for every one from the normal queue. An empty tier gives up its turn. If a host's waiting queue is full, leave its overflow on SSD and continue staging work for other hosts. The weights govern which URLs enter the host queues. The host's timer still governs when a worker can send the request.

### Computing a small SimHash

Use four bits to see how a text change affects the fingerprint. Hash each term and add its weight where the term hash has a 1. Subtract the weight where it has a 0. The sign of each column determines the final bit.

```text
Term       Weight  Term hash   Bit totals contributed
metro         3      1011      +3  -3  +3  +3
pune          3      1101      +3  +3  -3  +3
line          2      0011      -2  -2  +2  +2
Sum                            +4  -2  +2  +8
Fingerprint                     1   0   1   1
```

Add the word `update` with weight 1 and term hash `0010`. The totals become `+3, -3, +3, +7`. The fingerprint stays `1011` because no column changes sign.

### SimHash candidate search

![Two metro articles differ in two of four fingerprint chunks. The identical chunks find candidates whose full fingerprint is compared.](assets/web-crawler/06-simhash-lsh.svg)

**(1)** Split a 64-bit fingerprint into four chunks. If two fingerprints differ in at most three bits, at least one chunk matches exactly. **(2)** Use each matching chunk to look up candidates. Count differing bits across the full fingerprints to confirm the threshold. Text normalization and fingerprint thresholds need quality tests. Similar meaning alone offers no guarantee that a fingerprint is close.

With 50B stored fingerprints, a 16-bit chunk gives roughly `50B ÷ 65K ≈ 770K` candidates per bucket on average under uniform keys. Wider combined keys cut candidate checks at the cost of maintaining more tables. Measure the heavy buckets separately because similar pages can cluster. [Manku, Jain, and Das Sarma, §3.1.1](https://par.cse.nsysu.edu.tw/resource/paper/2017/170425/Detecting%20NearDuplicates%20for%20web%20crawling.pdf#page=3)

### Worked cost estimates

- **Archive objects.** At full 1 GB packs, `250 TB ÷ 1 GB ≈ 250,000 objects/month` instead of up to 10B objects. Short age-based flushes can increase the count. Multiply actual upload requests by their unit price and include range reads separately.
- **Storage.** `10B attempts × 25 KB × fraction archived` estimates monthly compressed ingest. Multiply by the number of months retained. Budget replicas, reclaimable bytes, and consumer replay overhead separately.
- **Compute.** `render attempts/s × CPU-seconds/render` estimates the minimum rendering CPU at saturation. Add headroom and size browser concurrency from wall time. Use billed CPU hours and compare both cost per million attempts and cost per million pages actually indexed.

## Related notes

- [Back-of-the-envelope estimation](../00-estimation/01-back-of-the-envelope-estimation.md)
- [Object Storage](08-object-storage.md) for extent packing and stable byte pointers
- [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md) and [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md)
- [LSM Trees](../04-storage/04-lsm-trees.md), [Bloom Filters](../09-specialized-structures/01-bloom-filters.md), and [Inverted Index](../09-specialized-structures/03-inverted-index.md)
