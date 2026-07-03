# Interview Prep Missing Topic Map

Date: 2026-06-02

This map is based on the current Markdown tree. It is not a list of every topic that could exist. It is the set of gaps that matter from an interview-prep point of view.

Rerun note: this was refreshed after finding newer notes for Go concurrency, chat LLD, movie-ticket booking LLD, Bloom filters, geospatial indexing, and CRDT/OT.

## Sharp Read

The biggest missing piece is not raw knowledge. The repository already has strong long-form notes for many foundations. The gap is interview conversion: timed drills, concise review paths, and common bucket coverage.

If this repository is meant to improve interview performance, the next work should prioritize practice surfaces before more encyclopedic notes.

## P0: Missing Interview Conversion Layer

These gaps directly affect interview performance.

| Gap | Why It Matters | Suggested Artifact |
|---|---|---|
| Timed system-design drill writeups | The curriculum lists drills, but there are no actual attempted answers to score. | `markdown/system-design/drills/<drill-name>.md` |
| Estimation and numbers sheet | Most HLD interviews start with traffic, storage, QPS, latency, or cost sizing. | `markdown/system-design/foundations/numbers-for-system-design.md` |
| Topic indexes for DSA, LLD, Go, and AI | Notes exist, but there is no curated sequence for review. | `markdown/<topic>/index.md` |
| Mock interview scorecards | Without scoring, study can feel productive while avoiding weak spots. | `markdown/interview-prep/mock-scorecard-template.md` |
| Staff story bank | Staff-level interviews require examples of ownership, ambiguity, conflict, failure, and influence. | `markdown/interview-prep/staff-story-bank.md` |

## P0: System Design Buckets Missing

Current coverage has strong foundations and a few bucket notes, but many common interview systems are still missing.

Detailed expansion: [P0 System Design Bucket Gaps](p0-system-design-bucket-gaps.md).

| Missing Bucket | Common Interview Forms |
|---|---|
| Read-heavy feeds | News feed, timeline, home feed, activity feed |
| Realtime messaging and presence | Chat, WhatsApp, Slack, live presence |
| Media storage and streaming | YouTube, photo upload, video processing |
| Search and autocomplete | Typeahead, product search, log search |
| Scarce-resource reservation | Ticket booking, hotel booking, seat inventory |
| Money and ledger | Payment system, wallet, transaction ledger |
| Counters and analytics | Metrics dashboard, view counts, click analytics |
| File sync and cloud storage | Dropbox, Google Drive, versioned file sync |
| Collaborative editing | Google Docs, shared whiteboard, CRDT/OT-backed editing |
| Authorization and multi-tenancy | Zanzibar-style IAM, tenant isolation |
| Web crawler and batch pipeline | Crawler, indexing pipeline, deduplication |
| Observability platform | Logs, metrics, traces, alerting |
| Recommendation pipeline | Feed ranking, retrieval/ranking pipeline, ML serving |

## P0: DSA Topics Missing

Current DSA coverage is good for trees, BSTs, graphs, stacks, queues, tries, intervals, sliding windows, two pointers, priority queues, and recursion. The missing high-frequency areas are:

| Missing Topic | Why It Matters |
|---|---|
| Arrays and hash maps | Most easy/medium screens start here. Needs a dedicated pattern note. |
| Prefix sums and difference arrays | Core for subarray counting, range updates, and hash-map transforms. |
| Binary search | Needs templates for answer-space search, lower bound, rotated arrays, and monotonic predicates. |
| Dynamic programming | Missing as a dedicated path: 1D, 2D, knapsack, LIS, intervals, trees, bitmask. |
| Greedy | Interval scheduling, jump games, heap-greedy, exchange arguments. |
| Linked lists | Still common for screens, even if less staff-relevant. |
| Bit manipulation | Subsets, masks, XOR tricks, bit DP, low-level edge cases. |
| Math and combinatorics | Modular arithmetic, gcd/lcm, counting, primes, probability basics. |
| Backtracking as its own interview pattern | Recursion note helps, but candidates usually need a direct backtracking problem map. |
| Problem-set ladder | The notes teach patterns, but there is no explicit graded set from warmup to hard. |

## P1: System Design Foundations Missing Or Underlinked

Some foundation topics are present but not discoverable from the index. Others are genuinely missing.

| Topic | Status |
|---|---|
| Messaging and streams | Note exists, but foundation index does not link it. |
| Consensus, leases, and fencing | Note exists, but index coverage should be clearer. |
| Replication from first principles | Note exists, but should be linked into F6. |
| Concurrency control and MVCC | Notes exist, but F7 should point to them explicitly. |
| Bloom filters | Dedicated note exists under `system-design/data-structures-for-scale/`, but foundation index does not surface it. |
| Geospatial indexing | Dedicated note exists under `system-design/data-structures-for-scale/`, but the main curriculum index does not surface it clearly. |
| CRDT and OT | Dedicated foundation exists, but it should be linked from F14 and the collaborative-editing bucket. |
| HyperLogLog | Mentioned in multiple notes and roadmap, but missing a dedicated note. |
| Count-Min Sketch | Mentioned in multiple notes and roadmap, but missing a dedicated note. |
| Merkle trees | Missing dedicated note. Important for sync, anti-entropy, and integrity. |

## P1: LLD Topics Missing

Current LLD coverage includes parking lot, elevator, LRU cache, rate limiter, meeting scheduler, vending machine, chat application, and movie-ticket booking. Missing common LLD interview prompts:

| Missing Topic | Why It Matters |
|---|---|
| Splitwise or expense sharing | Tests domain modeling, balances, settlement, and precision. |
| Chess or game engine | Tests rules, polymorphism, extensibility, and validation. |
| Snake and ladder or board game | Simpler game modeling and state transitions. |
| File system | Tests tree modeling, permissions, traversal, and storage abstractions. |
| Logger or logging framework | Tests appenders, formatters, levels, async behavior, and backpressure. |
| Pub-sub or notification dispatcher | Partly covered inside chat and movie-ticket notes, but missing as a standalone LLD prompt. |
| Ride-sharing LLD | Tests matching, trip lifecycle, pricing, and state transitions. |
| Shopping cart or order system | Tests lifecycle, inventory, pricing, coupons, and payment boundary. |

## P1: Go Interview Topics Missing

Current Go notes cover generics, slices, design patterns, and concurrency. Missing interview-critical Go topics:

| Missing Topic | Why It Matters |
|---|---|
| Interfaces and error handling | More important than generics in most Go interviews. |
| Testing, benchmarks, and profiling | Concurrency note touches tooling, but there is no dedicated practical testing and performance note. |
| HTTP/gRPC service patterns | Connects language skill to backend interviews. |

## P2: AI System Design Gaps

AI foundations are strong, but the index is not wired to the existing notes. Missing if targeting AI/backend hybrid roles:

| Missing Topic | Why It Matters |
|---|---|
| LLM observability | Prompt traces, eval drift, replay, cost attribution. |
| Cost and latency budgets | Model routing, batching, cache policy, timeout tiers. |
| AI worked HLDs | On-call assistant, doc-search system, code-review bot, extraction pipeline. |

## Recommended Next Ten

Do these in order if the goal is interview readiness:

1. Add `markdown/dsa/index.md`.
2. Add `markdown/system-design/foundations/numbers-for-system-design.md`.
3. Write D1 URL shortener drill.
4. Write D2 rate limiter drill using the existing rate limiter material.
5. Write read-heavy feed bucket.
6. Write chat/presence bucket.
7. Write binary search DSA note.
8. Write dynamic programming DSA note.
9. Write Go interfaces, errors, testing, and profiling note.
10. Create staff story bank and mock scorecard template.

## What Not To Do Next

Do not start by writing another long Redis or cryptography deep dive. Those are useful, but they are not the current bottleneck.

Do not create empty placeholder files for every missing bucket. That makes the tree look complete while hiding the real work.

Do not over-index on rare DSA topics before binary search, DP, arrays/hash maps, and prefix sums are solid.
