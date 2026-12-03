# Prompt Index

Interviewers ask for **products** ("design Twitter", "design Uber"). This track is organized by **invariant**, not product ([Design Problems](../10-problems/00-overview.md)). This page is the bridge: hear a prompt, find its row, jump to the node that owns the invariant.

> You are not memorizing ~60 products. You are routing them to ~16 invariants and recombining. Twitch chat, Discord, and live sports commentary are the same fan-out problem wearing different logos. Find the invariant, reuse the bucket.

This page aggregates every bucket's **Canonical Prompts** (Beat 12 in [adr.md](01-adr.md)) into one reverse lookup, and stays honest about what is not yet covered.

## How to use it

1. Find the prompt below (skim by invariant, or use the [alphabetical lookup](#fast-alphabetical-lookup)).
2. Open the routed node — bucket, foundation, or drill.
3. Answer it with the **13 writing beats** ([decision record](01-adr.md)) and **staff signals S1–S5** ([rubric.md](02-rubric.md)). A composite prompt (see below) pulls in more than one node.

## Status legend

- ✅ Worked HLD written
- 🟡 Bucket defined in the DAG; note not yet written
- ⛔ Gap: no node in the DAG yet (see [Coverage gaps](#coverage-gaps))

## Routing by dominant invariant

| Invariant (bucket) | If the prompt is… | Why it is this invariant | Status |
| --- | --- | --- | --- |
| **[B1] Read-heavy feeds** | Twitter, Twitter timeline, Instagram, Facebook newsfeed, Reddit, Gmail | Fan-out on write vs. fan-in on read; the timeline is a derived view over a firehose | ✅ [HLD](../10-problems/02-read-heavy-feeds.md) |
| **[B2] Realtime messaging / presence** | WhatsApp, Discord, Facebook Messenger, Twitch chat | Ordered low-latency delivery to live connections; presence and room fan-out | ✅ [HLD](../10-problems/03-realtime-messaging.md) |
| **[B3] Geo-spatial / proximity** | Uber, Lyft, Yelp, Nearby Friends | "What is near here, right now" over moving points; cell index then exact geometry | ✅ [HLD](../10-problems/04-ride-matching.md) |
| **[B4] Media storage / streaming** | YouTube, Netflix | Delivery is the largest cost; immutable packages, adaptive bitrate, shared edge caches, and access rules kept separate from encoding | ✅ [HLD](../10-problems/05-video-streaming.md) |
| **[B5] Search / autocomplete** | Twitter search, Google Search, typeahead, autocomplete | Inverted index / trie with near-real-time indexing under a tight latency budget | ✅ [HLD](../10-problems/06-search-autocomplete.md) |
| **[B6] Scarce-resource reservation** | Ticketmaster, Airbnb booking, flash sale / limited drop, airline seat booking, OpenTable / appointments, parking / EV-charging / GPU-quota reservation | One unit, many claimants; a hold, a separate payment state and late results can't sell it twice | ✅ [HLD](../10-problems/07-scarce-resource-reservation.md) |
| **[B7 Money / ledger](../10-problems/14-payments-and-ledgers.md)** | Payment system, Stripe, Amazon shopping cart | Balanced postings, funds checks, saved provider operations and reconciliation | 🟢 written |
| **[B8] Counters / analytics** | YouTube likes counter, ad click aggregator | Each event counted once in the number its reader trusts; hot keys pre-aggregated in the stream; exact batch recount for billing | ✅ [HLD](../10-problems/13-counters-and-analytics.md) |
| **[B9] File sync / cloud storage** | Dropbox | Chunk, dedup, conflict-resolve; Merkle diff of client vs. server state | 🟡 defined |
| **[B10] Collaborative editing** | Google Docs, collaborative whiteboard (Miro) | Concurrent mutations must converge; OT / CRDT under low latency | ✅ [HLD](../10-problems/09-collaborative-editing.md) |
| **[B11] Distributed coordination** | Distributed lock manager (Chubby), distributed rate limiter | Agreement on shared state; leases and fencing over consensus | ✅ [HLD](../10-problems/01-distributed-rate-limiter.md) |
| **[B12] Authorization / multi-tenancy** | Zanzibar-style IAM (repo drill D13; not in the article list) | Relation-based access checks at scale; tenant isolation | 🟡 defined |
| **[B13] Web crawler / batch pipeline** | Web crawler, Google News aggregator | Frontier management and politeness; stream/batch dedup and clustering | ✅ [HLD](../10-problems/18-web-crawler.md) |
| **[B14] Notification / scheduler** | Distributed cron, reminder system, notification system | **Two invariants:** *when* (fire N jobs at T, exactly once, timing wheels) and *how/where* (multi-channel delivery semantics per push/email/SMS/in-app) | ✅ [Scheduler HLD](../10-problems/11-workflow-engine-as-a-service.md) · [Notification Delivery HLD](../10-problems/10-notification-system.md) |
| **[B15] Observability platforms** | Metrics & monitoring (Datadog) | Time-series ingest and rollups; cardinality control | 🟡 defined |
| **[B16] Recommendations / ML serving** | Netflix recommendation, Facebook newsfeed ranking, Google Ads | Matching releases for each request, training on the values used for ranking, and visibility checks kept separate from ranking | ✅ [HLD](../10-problems/15-recommendation-system.md) |

### Composite prompts (more than one invariant)

Real prompts rarely sit in one bucket. Name the dominant invariant first, then the secondary ones — that ordering *is* the staff signal.

| Prompt | Dominant | Also pulls in |
| --- | --- | --- |
| Instagram | B1 read-heavy feeds | B4 media storage |
| Facebook newsfeed | B1 read-heavy feeds | B16 ranking |
| Airbnb | B6 reservation | B1 listing search |
| Google Search | B5 search | B13 crawler |
| Google News | B13 batch pipeline | B16 ranking |
| Google Ads | B16 ML serving | B8 click aggregation |
| Pastebin | D1 primitive | F3 blob storage, B8 view counts |

## Primitives and building blocks

The article's "core infrastructure primitives" mostly live in **foundations and early drills**, not buckets — they are reused parts, not standalone systems. (Some primitives *are* buckets because they grow into systems: lock manager → B11, scheduler → B14, metrics → B15.)

| If the prompt is… | Routes to | Why it is not a bucket |
| --- | --- | --- |
| URL shortener (TinyURL) | [D1] drill ([Drills](../11-drills/00-overview.md)) | Key generation, base62, read/write ratio, sharding |
| API rate limiter (algorithms) | [D2] drill | Token / leaky bucket, sliding window — single-node first |
| Unique ID generator (Snowflake) | [F18] [Unique ID Generation](../05-scaling-data/06-unique-id-generation.md) | Clock + machine id + sequence; worker-ID leases, clock rollback, ordering guarantees |
| Distributed cache (Redis) | [F8] caching + [Redis Expiry and Eviction](../13-redis/04-expiry-and-eviction.md) | Eviction, write policy, stampede, hot keys |
| Key-value store (DynamoDB) | [F3]/[F6] + [storage engines](../04-storage/03-database-storage-engines.md) | Quorum, anti-entropy, tunable consistency |
| API gateway | [F4] networking & connection patterns | Auth, routing, throttling, request shaping |
| Object store (S3 / OCI / blob) | [Object Storage HLD](../10-problems/08-object-storage.md) — worked HLD (F3/F5) | Durable blob substrate; B4 media & B9 sync build on it |

## Case studies (read as papers)

The article makes these a separate reading track. This repo deliberately **inlines** them next to the foundation or bucket they support rather than maintaining a calibration folder ([decision record](01-adr.md)).

| Paper / system | Read alongside |
| --- | --- |
| Amazon Dynamo | [F6] replication & partitioning, [F3] storage families |
| Apache Cassandra | [lsm-trees.md](../04-storage/04-lsm-trees.md), [F6] |
| Apache Kafka | [F9] messaging & streams |
| Google Chubby | [B11] coordination, [F16] consensus / leases / fencing |
| Google File System | [F3] storage families, [B9] file sync |
| HDFS | [F3], [B9] |
| Google BigTable | [F3] storage engines, [lsm-trees.md](../04-storage/04-lsm-trees.md) |

**LLM-shaped prompts** (Design ChatGPT, an on-call assistant, a doc-search-and-cite bot) route to their own layer: [AI Foundations](../../ai/ai-foundations/index.md) — context-window economics, the agentic loop, prompt caching, and worked AI HLDs.

## Coverage gaps

Prompts the article treats as standalone that have **no node in the DAG yet**. Listing them here keeps the index honest and turns it into a coverage tracker.

| Prompt | Why it is a gap | Proposed home |
| --- | --- | --- |
| Amazon Lambda / serverless / FaaS | No node touches it | New foundation or bucket: container pools, pre-warming, scheduling |
| Code deployment / progressive rollout | Absent | New bucket or drill: blue-green, canary, health checks, rollback |
| Sandboxed code execution (LeetCode judge) | Absent | New bucket: untrusted-code isolation + result queueing |
| Facebook PYMK / LinkedIn degrees | B16 is ML serving, not graph traversal | New bucket: social-graph BFS + offline precompute |
| Google Calendar | No home (B6 is reservation, not this) | New foundation/drill: recurrence + timezone + invite data model |
| Stock exchange / matching engine | Only implied by B7 | New bucket or B7 extension: strict ordering, microsecond latency |

## Fast alphabetical lookup

| Prompt | Routes to |
| --- | --- |
| Ad click aggregator | B8 |
| Airbnb | B6 (+ B1) |
| Airline seat booking | B6 |
| Amazon Lambda / serverless | ⛔ gap |
| Amazon S3 / object store | [Object Storage HLD](../10-problems/08-object-storage.md) |
| Amazon shopping cart | B7 (Dynamo: F3 / F6) |
| API gateway | F4 |
| API rate limiter | D2 |
| Autocomplete | B5 |
| ChatGPT / LLM app | ai-foundations |
| Code deployment | ⛔ gap |
| Collaborative whiteboard (Miro) | B10 |
| Discord | B2 |
| Distributed cache (Redis) | F8 |
| Distributed job scheduler (cron) | B14 |
| Distributed lock manager (Chubby) | B11 / F16 |
| Distributed rate limiter | B11 |
| Dropbox | B9 |
| Facebook Messenger | B2 |
| Facebook newsfeed | B1 (+ B16) |
| Facebook PYMK | ⛔ gap |
| Flash sale | B6 |
| Gmail | B1 / B5 |
| Google Ads | B16 (+ B8) |
| Google Calendar | ⛔ gap |
| Google Docs | B10 |
| Google News | B13 (+ B16) |
| Google Search | B5 (+ B13) |
| Instagram | B1 (+ B4) |
| Key-value store (DynamoDB) | F3 / F6 |
| LeetCode code judge | ⛔ gap |
| LinkedIn connections | ⛔ gap |
| Metrics & monitoring (Datadog) | B15 |
| Netflix | B4 |
| Netflix recommendation | B16 |
| Notification system | B14 |
| OpenTable / restaurant reservation | B6 |
| Pastebin | D1 / F3 / B8 |
| Payment system | B7 |
| Reddit | B1 |
| Reminder alert system | B14 |
| Stock exchange | ⛔ gap |
| Stripe gateway | B7 |
| Ticketmaster | B6 |
| Twitch chat | B2 |
| Twitter | B1 |
| Twitter search | B5 |
| Twitter timeline | B1 |
| Typeahead | B5 |
| Uber / Lyft | B3 |
| Unique ID generator | F18 |
| URL shortener (TinyURL) | D1 |
| Web crawler | B13 |
| WhatsApp | B2 |
| Yelp / Nearby Friends | B3 |
| YouTube | B4 |
| YouTube likes counter | B8 |

## Maintenance

- When you write a bucket note, copy its **Canonical Prompts** (Beat 12) into the routing table here so the two never drift.
- When you fill a gap, move its row out of [Coverage gaps](#coverage-gaps) and update the status flag.
- Keep status flags (✅ / 🟡 / ⛔) current; this page is the at-a-glance coverage map for the whole track.
