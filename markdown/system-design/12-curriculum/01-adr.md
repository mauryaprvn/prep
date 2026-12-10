# Curriculum Decision Record

## Status

Accepted

## Date

2026-05-18

## Context

This system design track is for staff-level FAANG interview preparation. The goal is not to maintain a loose list of topics. The goal is to build a dependency-aware curriculum where each concept supports later design buckets, drills expose weak understanding early, and bucket writeups force staff-level tradeoff thinking.

The repository should remain a long-lived study knowledge base. Markdown notes under `markdown/` are the source of truth. Topic notes will be created one node at a time as the curriculum is expanded.

## Decision

Use a DAG-shaped curriculum:

- Learn building blocks first to interview-ready depth.
- Then study system-design buckets by dominant invariant.
- Use drills as gates, not as end-of-track review.
- Keep specialized data structures lazy-loaded by the buckets that need them.
- Apply staff-signal checks to every bucket writeup.

Do not create a `calibration/` folder or maintain C-nodes. External engineering posts, papers, talks, and blogs should be linked inline from the relevant foundation, bucket, or drill note when they are used.

## File Layout

```text
markdown/system-design/
  index.md                       start page: groups in reading order
  AGENTS.md
  00-estimation/                 M4
  01-request-path/               F4, F17
  02-identity-and-access/        F4
  03-data-modeling/              F1, F2
  04-storage/                    F3, F5
  05-scaling-data/               F6, F18
  06-consistency/                F7, F16
  07-read-path/                  F8
  08-async/                      F9, F19, F10
  09-specialized-structures/     F11 to F15
  10-problems/                   B-nodes
  11-drills/                     D-nodes
  12-curriculum/                 this record, rubric, prompt index
  13-redis/                      F5: the Redis series; legacy/ holds the two notes it replaced
  14-kafka/                      F9: the Kafka series; read after 08-async/01 and before 08-async/04
```

A two-digit prefix on a folder or file sets reading order in the reader and the file tree. Each folder keeps note-scoped assets in `<folder>/assets/<note-name>/`. Folders group foundations by the part of a system they cover; the F-node IDs stay fixed, so dependencies below do not change. A technology that needs a series of notes gets its own numbered folder after `12-curriculum/`, with its own two-digit prefixes and `assets/` folder. Redis is in `13-redis/`, and the two notes the series replaced are in `13-redis/legacy/`. Kafka is in `14-kafka/`: it teaches log-broker internals, while `08-async/01` compares brokers and `08-async/04` covers running pipelines in production.

## Meta Nodes

These run continuously and are not terminal prerequisites.

```text
[M1] Exit criteria template
[M2] File layout
[M3] Drill mechanism: 45-min timed, recorded, written, scored
[M4] Numbers cheat sheet: latency, throughput, cost
[M5] Communication tape review
```

## Foundations

```text
[F1] Data contracts
[F2] Key and index design - depends: F1
[F3] Storage families - depends: F1
[F4] Networking and connection patterns
[F5] Storage internals - depends: F2, F3
[F6] Replication and partitioning - depends: F2, F3
[F7] Consistency and transactions - depends: F6
[F8] Caching and CDNs - depends: F1, F3
[F9] Messaging and streams - depends: F1, F6
[F10] Reliability patterns - depends: F7, F9
[F11] Bloom / HLL / Count-Min - depends: F1
[F12] Inverted index and trie - depends: F1, F2
[F13] Geohash / quadtree / S2 / H3 - depends: F2
[F14] CRDT / OT - depends: F7, F9
[F15] Merkle tree - depends: F6
[F16] Consensus, leases, fencing - depends: F6, F7
[F17] Request routing: DNS, load balancers, proxies, API gateways, service discovery - depends: F4
[F18] Unique ID generation - depends: F1, F6
[F19] Stream processing: windows, watermarks, state - depends: F9
```

Study order for the core nodes: F4, F17, F1, F2, F3, F5, F6, F7, F8, F9, F10. F4 and F17 come first because the request path is the first box drawn in any design. Node IDs stay fixed so bucket and drill dependencies do not change.

## Early Drills

```text
[D0] Estimation warmup - depends: M4
[D1] URL shortener - depends: F1, F2, F3, D0
[D2] Rate limiter - depends: F2, F8, F9, F10
```

## Buckets

```text
[B1] Read-heavy feeds - depends: F1, F2, F6, F8, F9
[B2] Realtime messaging / presence - depends: F4, F9, F10
[B3] Geo-spatial / proximity - depends: F2, F9, F13
[B4] Media storage / streaming - depends: F3, F4, F8, F9
[B5] Search / autocomplete - depends: F2, F8, F12
[B6] Scarce-resource reservation - depends: F2, F7, F10
[B7] Money / ledger - depends: F1, F2, F7, F10
[B8] Counters / analytics - depends: F9, F11
[B9] File sync / cloud storage - depends: F2, F3, F10, F15
[B10] Collaborative editing - depends: F4, F9, F10, F14
[B11] Distributed coordination - depends: F7, F16
[B12] Authorization / multi-tenancy - depends: F1, F2, F7, F8
[B13] Web crawler / batch pipeline - depends: F8, F9, F11
[B14] Notification / scheduler - depends: F9, F10
[B15] Observability platforms - depends: F9, F11, B8
[B16] Recommendations / ML serving - depends: F1, F8, F9, B5, B8
```

## Bucket Writing Beats

Open with a concrete example under **Understanding the problem**, then move into problem-domain requirements. Summarise any opening trap, invariant, or recognition cue in plain terms using the [compact opening format](../AGENTS.md#note-structure), and explain how the design enforces the guarantee where that mechanism appears.

The beats below are a **coverage checklist**, not a fixed upfront section order. Sequence the note incrementally according to [AGENTS.md](../AGENTS.md#note-structure) and [Interview and Foundation Layouts](05-interview-and-foundation-layouts.md): problem-domain scope and initial sizing, then minimal baseline architecture and core interface, then incremental deep dives (placing source of truth, key design, derived views, scaling, and local sizing beside the mechanism that needs each), then the full synthesis architecture, followed by failure modes, staff trade-offs, canonical prompts, and drills.

```text
- Scope and Requirements (problem language only)
- Access Patterns and Public Interface
- Minimal Baseline Architecture
- Source of Truth (co-located with the mechanism it serves)
- Key Design (co-located with the storage or routing choice it serves)
- Derived Views / Indexes / Caches (co-located with the read or dedup path)
- Scaling Bottlenecks and Full Synthesis Architecture
- Failure Modes
- Staff-Level Tradeoffs
- Canonical Prompts
- Drill Questions
```

## Staff Signals

Every bucket writeup must cover these signals in substance without placing rubric codes like `(S1)` to `(S5)` in reader-facing headings:

```text
[S1] Migration playbook: how the system evolves under load without downtime
[S2] Cost model: cost per QPS, GB, request, or event where relevant
[S3] Team boundary design: service ownership, API contract, and Conway-law cut
[S4] What not to build: rejected scope and why
[S5] Clarifying-question checklist: questions that materially change the design
```

Staff-level coverage requires the writing beats and S1–S5.

## Consequences

- The curriculum can be traversed in dependency order.
- Drills can fail early and point back to specific prerequisites.
- Topic notes can be created gradually without committing to empty placeholder pages.
- External references stay attached to the notes they support instead of becoming a separate maintenance track.
