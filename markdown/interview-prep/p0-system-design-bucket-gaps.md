# P0 System Design Bucket Gaps

Date: 2026-06-02

This note expands the P0 system-design gaps from `missing-topic-map.md`.

## Sharp Read

The missing buckets are not random product ideas. They are reusable interview invariants that show up under many prompt names.

The current repository has strong foundations and three bucket-style notes:

| Bucket | Current Artifact |
|---|---|
| Geo-spatial / proximity | `markdown/system-design/10-problems/04-ride-matching.md` |
| Distributed coordination | `markdown/system-design/10-problems/01-distributed-rate-limiter.md` |
| Notification / scheduler | `markdown/system-design/10-problems/11-workflow-engine-as-a-service.md` |

Everything below is still missing as a dedicated HLD bucket.

## Coverage Map

| Missing Bucket | Common Prompts | Dominant Invariant |
|---|---|---|
| Read-heavy feeds | News feed, timeline, home feed, activity feed | Build many personalized read views from shared write events. |
| Realtime messaging and presence | WhatsApp, Slack, Discord, live presence | Preserve per-conversation order while handling online/offline delivery. |
| Media storage and streaming | YouTube, TikTok upload, photo storage | Separate immutable blob storage from mutable metadata and derived encodings. |
| Search and autocomplete | Typeahead, product search, document search | Turn writes into searchable indexes with bounded query latency. |
| Scarce-resource reservation | Ticket booking, hotel booking, seat inventory | Prevent double allocation while allowing temporary holds and expiry. |
| Money and ledger | Payment system, wallet, bank ledger | Maintain append-only financial truth with idempotent side effects. |
| Counters and analytics | Metrics dashboard, views, clicks, top-K | Aggregate high-volume events with explicit exactness vs approximation. |
| File sync and cloud storage | Dropbox, Google Drive, backup sync | Reconcile versioned file state across clients and devices. |
| Collaborative editing | Google Docs, whiteboard, multiplayer editor | Merge concurrent edits without corrupting user intent. |
| Authorization and multi-tenancy | Zanzibar, IAM, tenant isolation | Answer access checks quickly without leaking cross-tenant data. |
| Web crawler and batch pipeline | Crawler, indexing pipeline, dedup pipeline | Drive a massive frontier while deduplicating and respecting politeness. |
| Observability platform | Logs, metrics, traces, alerts | Ingest high-cardinality telemetry and query recent data cheaply. |
| Recommendation pipeline | Feed ranking, candidates, ML serving | Separate candidate generation, ranking, feedback, and freshness. |

## 1. Read-Heavy Feeds

This bucket is missing a dedicated note such as `markdown/system-design/10-problems/02-read-heavy-feeds.md`.

| What To Cover | Detail |
|---|---|
| Common prompt shapes | Design Twitter home timeline, Facebook feed, Instagram activity feed, LinkedIn feed. |
| Core entities | User, follow edge, post, feed item, timeline, ranking feature, visibility rule. |
| Key access patterns | Write post, fan out to followers, read home feed, paginate, hide/delete post, follow/unfollow. |
| Main design choices | Fanout-on-write vs fanout-on-read vs hybrid fanout. |
| Staff trap | Treating all users equally. Celebrities, inactive users, private accounts, and ranking all change the design. |
| Source of truth | Post store and social graph. Home timelines are derived views. |
| Failure modes | Fanout backlog, stale feed items after delete, celebrity hot partitions, privacy rule drift. |
| Staff signal | Explain how the system evolves from chronological feed to ranked feed without rewriting the storage model. |

The note should force a concrete stance on fanout. For example, normal users can use fanout-on-write, celebrities can use fanout-on-read or hybrid merge at read time.

## 2. Realtime Messaging And Presence

This is still missing at HLD level even though `markdown/lld/chat-application-lld.md` exists. The LLD covers in-process modeling; the HLD must cover distributed delivery, storage, fanout, presence, and multi-device behavior.

| What To Cover | Detail |
|---|---|
| Common prompt shapes | Design WhatsApp, Slack, Discord, live chat, typing indicators, presence. |
| Core entities | User, device, conversation, message, membership, delivery cursor, presence session. |
| Key access patterns | Send message, fetch history, receive live message, mark read, reconnect, sync missed messages. |
| Main design choices | Per-conversation ordering, partitioning by conversation, websocket/gRPC connection edge, push notification fallback. |
| Staff trap | Saying "use Kafka" without explaining ordering scope, replay cursor, mobile reconnect, and offline delivery. |
| Source of truth | Durable message log per conversation. Presence is ephemeral and TTL-based. |
| Failure modes | Duplicate delivery, out-of-order display, connection edge loss, presence false-online, push after logout. |
| Staff signal | Separate message durability from realtime delivery. The socket is not the database. |

The hard part is not broadcasting bytes. The hard part is defining what order is guaranteed, which cursor proves delivery, and what happens when a user has three devices.

## 3. Media Storage And Streaming

This bucket is missing a dedicated note such as `markdown/system-design/buckets/media-storage-streaming-hld.md`.

| What To Cover | Detail |
|---|---|
| Common prompt shapes | Design YouTube, photo upload, video processing, stories, CDN-backed media. |
| Core entities | Asset, upload session, object key, metadata row, rendition, thumbnail, manifest, playback session. |
| Key access patterns | Upload large file, resume upload, transcode, generate thumbnails, stream by range, delete asset. |
| Main design choices | Object storage vs database blobs, multipart upload, async processing pipeline, CDN cache policy. |
| Staff trap | Designing only upload and forgetting playback, encoding variants, backpressure, and abuse scanning. |
| Source of truth | Metadata database plus object store. Derived renditions are rebuildable outputs. |
| Failure modes | Partial upload, duplicate processing, bad transcode, CDN stale content, hot viral object. |
| Staff signal | Explain why immutable blobs plus mutable metadata are easier to operate than updating media in place. |

This is a common senior/staff prompt because it blends storage, queues, CDN, failure handling, and cost.

## 4. Search And Autocomplete

This bucket is missing a full HLD, although foundations such as inverted indexes and vector search exist.

| What To Cover | Detail |
|---|---|
| Common prompt shapes | Typeahead, product search, document search, log search, autocomplete. |
| Core entities | Document, term, posting list, shard, segment, query, ranking feature, suggestion. |
| Key access patterns | Index document, update document, search, autocomplete prefix lookup, delete or hide document. |
| Main design choices | Inverted index vs trie vs vector index vs hybrid lexical/vector retrieval. |
| Staff trap | Talking about Elasticsearch as a black box instead of index freshness, shard fanout, ranking, and deletions. |
| Source of truth | Primary document store. Search index is a derived serving view. |
| Failure modes | Index lag, stale deleted results, hot query, shard imbalance, ranking drift. |
| Staff signal | Make freshness explicit: read-your-write search, near-real-time search, or batch indexing. |

Autocomplete deserves special attention because prefix search, popularity ranking, personalization, and typo tolerance produce different designs.

## 5. Scarce-Resource Reservation

This bucket is still missing at HLD level even though `markdown/lld/movie-ticket-booking-lld.md` exists. The HLD must cover distributed inventory, locks or leases, payment boundary, and expiry at scale.

| What To Cover | Detail |
|---|---|
| Common prompt shapes | Ticketmaster, BookMyShow, hotel booking, restaurant reservation, inventory hold. |
| Core entities | Resource, availability unit, hold, reservation, payment intent, expiry, user session. |
| Key access patterns | Search availability, hold resource, extend hold, pay, confirm, expire, cancel. |
| Main design choices | Pessimistic lock, optimistic version, lease with TTL, queue/waitroom, per-event partition. |
| Staff trap | Charging payment before proving inventory, or holding inventory forever while payment hangs. |
| Source of truth | Inventory/reservation store. Search cache is derived and may be stale. |
| Failure modes | Double booking, orphan hold, payment succeeded but reservation failed, thundering herd on popular event. |
| Staff signal | Define the transaction boundary between inventory and external payment. |

The important interview move is to say what must be exact and what may be stale. Availability search can be stale; final confirmation cannot.

## 6. Money And Ledger

This bucket is missing a dedicated note such as `markdown/system-design/buckets/money-ledger-hld.md`.

| What To Cover | Detail |
|---|---|
| Common prompt shapes | Wallet, payment processor, bank ledger, split payment, transaction history. |
| Core entities | Account, ledger entry, journal transaction, authorization, capture, refund, settlement, idempotency key. |
| Key access patterns | Debit, credit, transfer, refund, get balance, export statement, reconcile. |
| Main design choices | Append-only ledger, double-entry accounting, idempotency, external payment state machine. |
| Staff trap | Storing only mutable balance and losing the audit trail. |
| Source of truth | Immutable ledger entries. Balance is a derived projection. |
| Failure modes | Double charge, lost update, partial external side effect, reconciliation mismatch, replayed webhook. |
| Staff signal | Explain why every money movement has an idempotency key and an auditable journal entry. |

This is one of the highest-signal staff buckets because it tests correctness under retries, not just scale.

## 7. Counters And Analytics

This bucket is missing a dedicated note such as `markdown/system-design/buckets/counters-analytics-hld.md`.

| What To Cover | Detail |
|---|---|
| Common prompt shapes | View counts, metrics dashboard, click analytics, top-K trends, unique visitors. |
| Core entities | Event, metric, dimension, time bucket, aggregate, sketch, query. |
| Key access patterns | Ingest event, aggregate by time, query dashboard, compute unique count, top-K, late-arriving event correction. |
| Main design choices | Raw log plus aggregates, stream processing vs batch, exact counters vs sketches. |
| Staff trap | Using one global counter per key and creating hot partitions. |
| Source of truth | Event log for replay. Aggregates are serving views. |
| Failure modes | Duplicate events, late events, hot dimensions, high-cardinality explosion, expensive dashboard query. |
| Staff signal | State where approximation is acceptable and where it is not. |

This bucket should connect directly to HyperLogLog and Count-Min Sketch. Those dedicated notes are still missing.

## 8. File Sync And Cloud Storage

This bucket is missing a dedicated note such as `markdown/system-design/buckets/file-sync-cloud-storage-hld.md`.

| What To Cover | Detail |
|---|---|
| Common prompt shapes | Dropbox, Google Drive, iCloud Drive, backup sync. |
| Core entities | File, folder, block, version, device cursor, sync event, conflict copy. |
| Key access patterns | Upload file, download file, list folder, sync delta, move/rename, resolve conflict. |
| Main design choices | Whole-file vs block sync, version vectors, content hashing, metadata vs blob separation. |
| Staff trap | Treating file rename as delete plus upload and losing identity/history. |
| Source of truth | Metadata tree plus blob/block store. Local device state is a replica. |
| Failure modes | Concurrent edits, tombstone loss, missed delta, partial upload, duplicate blocks, sync loop. |
| Staff signal | Explain how a device catches up after being offline for a week. |

Merkle trees should show up here for efficient comparison and anti-entropy.

## 9. Collaborative Editing

This bucket is missing a dedicated HLD, though `crdts-and-operational-transformation.md` now exists as a foundation.

| What To Cover | Detail |
|---|---|
| Common prompt shapes | Google Docs, shared whiteboard, Figma-like editing, multiplayer document. |
| Core entities | Document, operation, revision, client session, presence cursor, snapshot, conflict policy. |
| Key access patterns | Apply edit, broadcast edit, reconnect, load document, compact history, restore version. |
| Main design choices | OT vs CRDT, central sequencer vs peer merge, snapshot plus operation log. |
| Staff trap | Saying "use CRDT" without explaining memory growth, ordering, compaction, and permission checks. |
| Source of truth | Operation log plus snapshots, or CRDT state plus causal metadata. |
| Failure modes | Divergent document state, duplicate operation, unbounded metadata, stale permission on edit. |
| Staff signal | Define the collaboration invariant: convergence, intention preservation, or both. |

This bucket should be written after the CRDT/OT foundation is linked into the curriculum.

## 10. Authorization And Multi-Tenancy

This bucket is missing a dedicated note such as `markdown/system-design/buckets/authorization-multi-tenancy-hld.md`.

| What To Cover | Detail |
|---|---|
| Common prompt shapes | Zanzibar, IAM, RBAC/ABAC, tenant isolation, permission checks. |
| Core entities | Principal, resource, relation tuple, policy, tenant, namespace, caveat, consistency token. |
| Key access patterns | Write policy, check access, list resources user can access, audit decision, revoke access. |
| Main design choices | ACLs vs relation tuples vs policy engine, precomputed indexes vs online graph traversal. |
| Staff trap | Caching allow decisions without thinking about revoke latency. |
| Source of truth | Policy/relationship store. Cached decisions are derived and bounded by consistency rules. |
| Failure modes | Cross-tenant leak, stale allow after revoke, policy explosion, recursive group cycle. |
| Staff signal | State the consistency model for authorization checks. Strong, bounded-stale, or eventual. |

This bucket is not just security vocabulary. It is a low-latency graph/query-serving problem with catastrophic failure modes.

## 11. Web Crawler And Batch Pipeline

This bucket is missing a dedicated note such as `markdown/system-design/buckets/web-crawler-batch-pipeline-hld.md`.

| What To Cover | Detail |
|---|---|
| Common prompt shapes | Web crawler, sitemap crawler, indexing pipeline, dedup pipeline. |
| Core entities | URL, frontier, fetch task, robots rule, content hash, canonical URL, crawl policy. |
| Key access patterns | Add seed URL, fetch page, extract links, deduplicate, schedule recrawl, handle robots. |
| Main design choices | Frontier partitioning, politeness per host, dedup by canonical URL and content hash, retry queues. |
| Staff trap | Maximizing crawl throughput while accidentally DDoSing one host. |
| Source of truth | Crawl frontier and fetched content store. Indexes are derived. |
| Failure modes | Duplicate crawl storm, infinite URL space, host overload, poisoned content, parser failure. |
| Staff signal | Explain host-level rate limiting and dedup before talking about global scale. |

Bloom filters help here, but false positives must be placed carefully because skipping a new URL may be acceptable for broad crawl but not for compliance crawl.

## 12. Observability Platform

This bucket is missing a dedicated note such as `markdown/system-design/buckets/observability-platform-hld.md`.

| What To Cover | Detail |
|---|---|
| Common prompt shapes | Logs platform, metrics system, traces, alerting, Datadog-like system. |
| Core entities | Log event, metric sample, trace span, label, time series, retention tier, alert rule. |
| Key access patterns | Ingest telemetry, query recent data, downsample, alert, search logs, trace request. |
| Main design choices | Push vs pull, raw events vs aggregates, columnar storage, inverted index, time partitioning. |
| Staff trap | Ignoring cardinality. High-cardinality labels can bankrupt the system. |
| Source of truth | Raw telemetry for retention window, plus rollups for long-term queries. |
| Failure modes | Ingestion spike, dropped telemetry, expensive regex query, cardinality explosion, noisy alert storm. |
| Staff signal | Define retention tiers and cost controls before drawing dashboards. |

This is a staff-level bucket because it tests cost, operability, and abuse resistance, not just ingestion.

## 13. Recommendation Pipeline

This bucket is missing a dedicated note such as `markdown/system-design/buckets/recommendation-pipeline-hld.md`.

| What To Cover | Detail |
|---|---|
| Common prompt shapes | Feed ranking, related videos, product recommendations, candidate generation. |
| Core entities | User, item, event, feature, candidate set, ranker, model version, feedback signal. |
| Key access patterns | Log user event, update features, generate candidates, rank, serve recommendations, measure feedback. |
| Main design choices | Offline training vs online features, candidate generation vs ranking, cache vs freshness. |
| Staff trap | Jumping straight to ML model choice and ignoring data freshness, feedback loops, and serving latency. |
| Source of truth | Event log and catalog. Feature stores and embeddings are derived. |
| Failure modes | Feedback loop, stale features, model rollback, cold start, popularity bias, expensive online ranking. |
| Staff signal | Separate retrieval from ranking and define the latency budget for each. |

This bucket should reuse search, analytics, caching, and AI foundations, but it still needs its own HLD because the product invariant is different.

## Best Next Order

| Order | Bucket | Why First |
|---|---|---|
| 1 | Read-heavy feeds | It teaches fanout, derived views, ranking, and celebrity hot-key handling. |
| 2 | Realtime messaging and presence | It teaches connection edges, ordering, replay cursors, and ephemeral state. |
| 3 | Scarce-resource reservation | It teaches exactness, holds, leases, and external payment boundaries. |
| 4 | Money and ledger | It teaches correctness under retries and append-only truth. |
| 5 | Search and autocomplete | It converts existing index foundations into a full product HLD. |
| 6 | Counters and analytics | It forces exact vs approximate tradeoffs and leads naturally into HLL and Count-Min. |

## What Not To Confuse

| Looks Covered By | Still Missing |
|---|---|
| `chat-application-lld.md` | Distributed chat/presence HLD with multi-region storage, reconnect, fanout, and push fallback. |
| `movie-ticket-booking-lld.md` | Distributed scarce-resource reservation HLD with search caches, inventory partitions, waitrooms, and payment integration. |
| `inverted-index-staff-interview-prep.md` | Product-level search/autocomplete HLD with indexing pipeline, freshness, ranking, and shard fanout. |
| `crdts-and-operational-transformation.md` | Collaborative editing HLD that applies CRDT/OT to product flows, storage, sessions, and permissions. |
| `bloom-filters.md` | Web crawler or analytics HLD that places the probabilistic structure inside a full pipeline. |

