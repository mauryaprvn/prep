# Ride Matching HLD (Uber / Lyft)

## Interview Positioning

The staff-level answer is not "use a geohash and find the nearest driver." That is the starting point.

The stronger answer is:

> Ride matching is an **assignment problem solved over a sharded in-memory geo-index**, with a CAS-protected offer ledger as the only strongly-consistent component. The hot path is region-local, driver location is treated as a stream rather than a record, and matches are produced by short-window batched optimization rather than greedy per-request lookups.

Keep this HLD focused on the **matching engine**: candidate retrieval, scoring, assignment, offer lifecycle, and the failure model around them. Pricing, payments, trip lifecycle after pickup, fraud, KYC, and maps internals are dependencies, not topics here.

For the spatial index internals (H3 cell math, S2 cell IDs, geohash bit layout) keep a separate note when needed. This HLD references those as black boxes with named tradeoffs.

## Requirements

### Functional

- A rider requests a ride from `(lat, lng)` for a product type (X, Pool, Premier, XL).
- A driver app streams location every ~4 s and toggles state: `offline`, `online`, `on-offer`, `on-trip`.
- The system selects one driver and presents a binding offer.
- Driver responds with `accept`, `decline`, or times out.
- On decline / timeout / driver cancel-before-pickup, the system re-matches without losing the rider's place.
- Support rider-side cancellation cleanly, with a tombstone that an outstanding offer can race against.
- Support per-city configuration: search radius, batch window, product eligibility, exclusion rules.

### Non-Functional

- **Match latency:** P50 < 2 s, P99 < 5 s from request to driver-visible offer.
- **Location ingest:** ~1 M writes/sec global peak, with single-digit-ms ingestion cost.
- **Geo-query:** P99 < 50 ms for "K nearest available drivers around point P".
- **Correctness invariants:** at most one active offer per driver, at most one match per rider. Strong consistency on this invariant only. Location, ETA, and search results may be eventually consistent.
- **Regional isolation:** a bad deploy or corrupted index in one city must not touch another city.
- **Operability:** per-city kill switches, batch-window tuning, shadow matching, dispatch replay, A/B routing for matching policy.

### Explicit Non-Goals

- Real-time global cross-region matching. A NY rider is never matched to an LA driver.
- Exact-cost ETA. We use contracted-graph ETAs with traffic overlays, not turn-by-turn re-routing per request.
- Surge price computation (handled by Pricing, which subscribes to supply/demand telemetry).
- Long-haul rebalancing of drivers between cities. Different system.

## Clarifying Questions

Ask these quickly, then commit to assumptions.

| Question | Why it matters |
| --- | --- |
| Are we matching one rider to one driver, or pooling? | Pool changes the algorithm from assignment to constrained insertion + ILP. |
| What is the city scale we are sizing for? | A 20 K driver city is different from a 2 K driver city for batch windows and shard size. |
| Is ETA computation a separate service, or in scope? | Treat Maps/ETA as a black box dependency; if in scope, the design doubles. |
| Are drivers allowed to see multiple offers concurrently? | "No" forces a CAS-protected offer ledger and changes retry semantics. |
| How aggressively should we reassign after driver cancel? | Affects how we model the offer state machine and rider experience. |
| What is the freshness requirement on driver location? | 4 s ping vs 1 s ping is a 4x cost difference in ingest. |
| Are we matching against future supply (dispatch-ahead) or only current supply? | Dispatch-ahead pulls in ML positioning models and dramatically changes the design. |

## Staff-Level Assumptions

- 5 M active drivers worldwide at peak, ping every 4 s ⇒ 1.25 M writes/sec.
- 100 K matching requests/sec globally at peak, but distributed across thousands of cities.
- A busy city peaks around 200 requests/sec and 5 K active drivers.
- One-to-one matching for the primary product (UberX). Pool is a documented extension.
- ETAs are computed by a Maps service exposing a batched many-to-many endpoint over a contracted road graph with live traffic.
- Driver and rider apps both speak a persistent gRPC/WebSocket connection to regional edges.
- Strong consistency only on the offer ledger; everything else is eventually consistent.

## Back-of-Envelope

```text
Location ingest
  5M drivers * (1 ping / 4s)        = 1.25M writes/sec
  payload ~64 bytes after batching  ≈ 80 MB/sec ingest, mostly absorbed in-memory

Matching requests
  100K req/sec global peak, but city-local
  Largest cities: ~200 req/sec
  Per request: kRing fanout (1-3 cells) -> 20-200 candidate drivers
  ETA batch RPC: 1 call, 20-200 pairs, sub-ms per pair on contracted graph

Offer ledger writes
  Each request: 1 conditional PUT (CAS) per offer attempt
  Avg retries to fill: ~1.2x driver decline factor
  ~120K CAS/sec global, sharded by driver_id, trivially partitioned

Supply state in-memory
  5M drivers * ~200 bytes (id, lat, lng, heading, state, last_seen, product flags)
  ~1 GB hot state globally, sharded per city
  Easily fits in a single mid-size node per shard with replicas
```

The headline insight: **the system looks huge but is sharded by city locality.** A staff answer makes this explicit before drawing any boxes.

## Geo-Indexing — The First Real Decision

This is where most candidates either earn or lose the offer. Walk through the options explicitly.

| Index | How it works | Pros | Cons |
| --- | --- | --- | --- |
| **Geohash** | Interleaves lat/lng bits into a Z-order string. Prefix = cell. | Trivial to compute. Cacheable. Range queries map to prefix scans on KV/SQL. | Boundary effects: two points 10 m apart can have totally different prefixes if they straddle a fault line. Non-uniform cell shapes near equator vs pole. |
| **Quadtree** | Recursive 4-way subdivision; deeper where points are dense. | Adapts to skewed distributions. Good for static or low-churn data. | Mutable tree under 1 M writes/sec is a nightmare. Rebalancing under contention. |
| **S2 (Google)** | Spherical projection onto cube faces, Hilbert curve over cells. | Great for spherical correctness. Used by Google/Lyft. Hierarchical. | Cell neighbors not equidistant. Cell area varies. |
| **H3 (Uber)** | Icosahedron projected to hex grid, 16 resolutions. `kRing(cell, k)` for neighbors. | Hexes have 6 equidistant neighbors. Uniform cell area per resolution. Ring queries are first-class. Open-source library. | Slight distortion at icosahedron vertices. Not a strict hierarchy: children don't tile parents exactly. |

**Pick H3.** Three concrete reasons to articulate:

1. **Equal neighbor distance.** With squares/geohashes, the 4 "edge" neighbors are closer than the 4 "corner" neighbors, so expansion-ring logic introduces directional bias. Hexes don't.
2. **Native ring API.** `kRing(cell, k)` returns the cell plus all cells within k steps. This is exactly the candidate retrieval primitive, with no glue code.
3. **Resolution choice is principled.** Pickup matching typically lands at resolution 8 (~0.74 km² area) or 9 (~0.10 km² area, ~174 m edge). Dense city core ⇒ r=9, suburb ⇒ r=8 with wider kRing.

### Cell Resolution Cheat Sheet

| H3 Resolution | Avg area (km²) | Edge length | Typical use |
| --- | --- | --- | --- |
| 5 | 252 | 8.5 km | City-level sharding key |
| 7 | 5.2 | 1.2 km | Coarse demand heatmap |
| 8 | 0.74 | 460 m | Suburban pickup matching |
| 9 | 0.10 | 174 m | Dense urban pickup matching |
| 10 | 0.015 | 65 m | Walking-distance pickup hints |

### Definitions

- **Cell**: a hex region at a fixed resolution, identified by a 64-bit `H3Index`.
- **kRing(cell, k)**: the set of cells whose hex distance from `cell` is ≤ k. `kRing(c, 0) = {c}`, `kRing(c, 1)` is the 7 cells, `kRing(c, 2)` is 19, etc.
- **Parent / child**: H3 supports `cellToParent` and `cellToChildren` at adjacent resolutions, but child hexes do not perfectly tile the parent. Use parents only for hierarchical filtering, not for set operations that require exact tiling.

## High-Level Architecture

```mermaid
flowchart LR
  RA[Rider App] -- HTTPS --> GW[API Gateway]
  DA[Driver App] -- gRPC/WS --> EDGE[Driver Edge / Location Pipeline]

  GW --> DS[Demand Service]
  DS --> DISCO[DISCO / Dispatch]
  EDGE --> SUPPLY[Supply Service]

  DISCO --> SUPPLY
  DISCO --> MAPS[Maps / ETA Service]
  DISCO --> OFFER[(Offer Store - strongly consistent KV)]
  DISCO --> PRICE[Pricing / Surge]
  DISCO --> TRIP[Trip Service]
  DISCO --> KAFKA[(Kafka - dispatch events)]

  SUPPLY -. async snapshot .-> CASS[(Cassandra / Schemaless)]
  SUPPLY -. cell delta .-> KAFKA
```

### Roles

- **API Gateway**: AuthN, request validation, geo-coding the pickup address.
- **Demand Service**: Owns `TripRequest` lifecycle. Creates a request row, validates product eligibility, hands off to DISCO. Idempotent on client request id.
- **Driver Edge**: Long-lived gRPC/WebSocket to driver apps. Multiplexes pings, heartbeats, offer pushes, accept/decline responses.
- **Supply Service**: Sharded by H3 cell. Owns live driver state in memory: `H3Cell → Set<DriverID>` and `DriverID → DriverRecord`.
- **DISCO (Dispatch)**: Stateless matcher. Pulls candidates from Supply, ETAs from Maps, runs the assignment, writes offers to the Offer Store, emits events.
- **Maps / ETA**: Black-box dependency exposing many-to-many ETA over a contracted road graph with traffic overlay.
- **Offer Store**: Strongly-consistent KV (Spanner, DynamoDB with conditional writes, FoundationDB, or Schemaless with single-row CAS) keyed by `driverId` and `riderId`. The only place we pay for strong consistency.
- **Pricing / Surge**: Subscribes to supply/demand telemetry from Supply and DISCO. Pushes surge multipliers back into Demand.
- **Trip Service**: Takes over after `accept`. Manages pickup → dropoff state machine. Out of scope for this HLD.

### Why Stateless DISCO

Two reasons. First, deploy velocity: matching policy changes weekly (acceptance models, scoring weights, A/B variants), so it must roll forward independently of state. Second, blast radius: a DISCO node crash drops in-flight matching computations but loses no committed state — the request is in the Offer Store / Demand DB, and DISCO can re-pick it up.

## Driver Location Ingest

This is the highest-throughput subsystem. Designing it right is half the interview.

### Pipeline

```mermaid
sequenceDiagram
  participant D as Driver App
  participant E as Driver Edge
  participant R as Ringpop Router
  participant S as Supply Shard (H3 cell owner)
  participant K as Kafka
  participant C as Cassandra (durable)

  D->>E: ping(lat, lng, heading, t)
  E->>E: batch pings per driver
  E->>R: route by driver's current cell shard key
  R->>S: forward
  S->>S: update in-memory cell index + driver record
  S-->>K: cell delta event (if cell membership changed)
  S-->>C: async snapshot every N seconds
```

### Key Choices

- **Persistent connection.** HTTP per ping at 1 M pings/sec melts you on TCP handshakes alone. WebSocket / gRPC streaming amortizes it.
- **No DB write on the hot path.** Live location is a stream. Durable writes are sampled (snapshot every 10–30 s) and async.
- **Sharding via Ringpop.** Each driver belongs to an H3 cell at a coarse resolution (say r=5), which is the shard key. A gossip-based membership ring (Ringpop is Uber's open-source one on TChannel) routes the ping to the owning Supply node.
- **Cross-cell hand-off.** When a driver crosses a coarse-cell boundary, the previous owner removes them from its set and the new owner inserts. Both operations are idempotent on a monotonically-increasing ping timestamp; out-of-order pings are dropped by sequence number.
- **Backpressure.** Edge buffers per driver with a small bounded queue. On overflow, drop oldest — driver location can tolerate a missed ping but not unbounded buffering.

### Definitions

- **Ping**: a `(driverId, lat, lng, heading, speed, accuracy, timestamp)` tuple, ~64 bytes after framing.
- **Cell delta event**: an event published to Kafka when a driver crosses a cell boundary. Surge, demand heatmaps, and analytics subscribe; matching does not.
- **Driver record**: in-memory `{id, lat, lng, state, vehicle, productMask, ratingBucket, lastPing, currentOffer?}`. ~200 B.

### What This Does Not Solve

- **GPS noise.** Naive ingestion lets a driver "teleport" 200 m between pings due to bad GPS. Mitigation lives in the Edge: client-side Kalman filtering + server-side speed sanity checks. Out of scope here but worth naming.
- **Tunnels and urban canyons.** Pings can vanish for 60 s in Lower Manhattan. Drivers in `last_seen > T` are flagged as `stale` and excluded from matching, then re-included on next ping.

## The Matching Algorithm — Where Staff-Level Depth Shows

A naive "find nearest driver, send offer" is wrong for three reasons. Each is worth its own section.

### Why Greedy Per-Request Is Wrong

1. **Nearest by distance ≠ nearest by ETA.** A driver 200 m away on the wrong side of a divided highway has a worse pickup ETA than one 500 m away with a direct route.
2. **Greedy is globally suboptimal.** Match request A to its best driver D1. Now request B arrives, and its only candidate is D2 — but D2 was a much better fit for A. Sum-of-ETAs is materially higher than the optimal assignment.
3. **It thrashes under decline.** Greedy retries serially, so a string of declines linearly increases match latency. Batched matching can re-shuffle assignments in one pass.

### The Four Phases

```mermaid
flowchart TB
  REQ[Request enters DISCO window] --> CAND[Candidate Retrieval]
  CAND --> SCORE[ETA + Score]
  SCORE --> ASSIGN[Batched Assignment]
  ASSIGN --> OFFER[Offer Protocol]
  OFFER -->|accept| DONE[Trip Created]
  OFFER -->|decline / timeout| REQ
```

### Phase 1 — Candidate Retrieval

```text
1. Compute pickup cell at r=9 (dense) or r=8 (sparse).
2. cells = kRing(pickupCell, k=1)            # 7 cells
3. drivers = union of supply_index[c] for c in cells
4. Filter:
     - state == 'online'
     - currentOffer is None
     - product mask matches request
     - vehicle eligibility (XL, Black, accessibility)
     - exclusion: rider's previous declines / blocked drivers
     - rating bucket >= threshold
5. If |drivers| < min_pool, expand k to 2, then 3.
6. Cap at max_pool (e.g., 200) — sorted by haversine pre-filter to keep best.
```

The expansion logic is bounded: we never go beyond k=3 (≈19 cells, ~1 km radius at r=9) without falling back to a longer-batch strategy. Unbounded expansion is how matching latency tail blows up.

### Phase 2 — ETA Scoring

Distance is a coarse pre-filter. The real score uses ETA from the Maps service.

```text
score(driver, request) =
      w_eta  * eta_seconds(driver.pos -> request.pickup)
    + w_acc  * (1 - driver.acceptance_rate)
    + w_idle * -driver.idle_seconds          # reward idle drivers for fairness
    + w_pref * destination_alignment(driver.heading, request.dropoff)
    + w_surge * -surge_contribution(driver.cell)
```

Lower is better. Weights are tuned per city offline; staff-level answer mentions A/B routing and offline replay infra.

ETAs are computed in **one batched RPC** to Maps with all `(driver_pos, pickup)` pairs in the current candidate set. Maps runs Contraction Hierarchies or CRP — both pre-process the road graph offline so a single shortest-path query is sub-ms once the graph is loaded.

### Phase 3 — Batched Assignment

This is the staff-level differentiator. DISCO holds requests in a **short batch window** per region (1–2 s), then solves a bipartite assignment.

```text
Inputs:
  Requests R = {r_1, ..., r_m}
  Drivers  D = {d_1, ..., d_n}    (union of all candidate sets)
  Cost matrix C[i,j] = score(d_j, r_i) if d_j ∈ candidates(r_i) else +∞

Goal:
  Find assignment π: R -> D minimizing sum C[i, π(i)]
  subject to: π injective (each driver matched at most once)
```

Solution: the **Hungarian algorithm** (Kuhn–Munkres), O(n³). At per-city batch sizes (m, n in the low hundreds), it runs in milliseconds. For larger batches, use a **min-cost flow** formulation or LAP-JV with early termination once gain falls below a threshold.

#### Why Batching Wins

A toy example makes it visceral:

```text
Pickup A wants either D1 (eta 2 min) or D2 (eta 5 min).
Pickup B wants only D1 (eta 3 min) — D2 is out of range.

Greedy by arrival:
  A arrives first, takes D1.
  B has no choice but to wait for the next batch or get D far away.
  Total ETA: 2 + 9 = 11 min (B waits 6 min and gets D3).

Batched (1.5s window, A and B both queued):
  Hungarian picks A->D2, B->D1.
  Total ETA: 5 + 3 = 8 min.
```

Published numbers from Uber and Lyft put the gain at roughly **10–20% reduction in mean pickup ETA** in dense areas.

#### Batch Window Tradeoff

| Window | Effect |
| --- | --- |
| 0 s (greedy) | Lowest perceived latency, worst global cost. |
| 1–2 s | Practical sweet spot. Rider barely notices, assignment quality is materially better. |
| 5 s+ | Noticeable "searching for driver" UX. Marginal gains taper off after batch size saturates the local matching graph. |

Window is tuned per city. Sparse city + 5 candidates = small win from batching. Dense city + 200 candidates = large win.

### Phase 4 — Offer Protocol

The output of the assignment is a set of `(request, driver)` pairs. For each:

```text
1. Conditional write to Offer Store:
     PUT offer:{driverId}
       IF NOT EXISTS
       TTL 15s
       body = { tripId, riderId, pickup, expiresAt, dispatchedAt }
2. If CAS succeeds:
     - Push offer to driver via Driver Edge.
     - Set DriverRecord.currentOffer in Supply (async, advisory only).
3. If CAS fails (another DISCO node already offered this driver):
     - Discard this assignment.
     - Put request back into the next batch with a `recent_loss` annotation.
```

The CAS is what guarantees the **"one active offer per driver"** invariant globally. Two DISCO nodes racing on the same driver — possible because Supply state is eventually consistent across DISCO replicas — is resolved by the Offer Store as the single source of truth.

#### Driver Response

```mermaid
stateDiagram-v2
    [*] --> Offered: CAS success, push sent
    Offered --> Accepted: driver clicks accept
    Offered --> Declined: driver declines
    Offered --> Expired: TTL fires (15s)
    Accepted --> [*]
    Declined --> [*]
    Expired --> [*]
```

On `Accepted`: write trip row in Trip Service (separate strong-consistency write), delete offer key, mark driver `on-trip` in Supply, ack rider.

On `Declined` or `Expired`: delete offer key, add driver to request's `recent_declines` set, return request to DISCO queue for next batch. After N declines or T seconds, expand kRing or fail the request to the rider with a friendly message.

#### Why TTL on the Offer

If a DISCO node crashes between writing the offer and pushing it to the driver, the offer would otherwise lock that driver forever. TTL bounds the worst case to 15 s. Pair with a watchdog that proactively cleans up after the push acknowledgment fails.

## Pool / Shared Rides — Extension

The assignment problem generalizes from one-to-one to **one-driver-to-many-requests** under capacity constraints. This is materially harder.

| Aspect | UberX | Pool |
| --- | --- | --- |
| Matching | Bipartite assignment | Insertion + local search on a per-driver route |
| Cost function | Pickup ETA | Detour cost + rider wait + total trip extension |
| Solver | Hungarian | ILP relaxation + heuristics, often greedy insertion + tabu search |
| Latency budget | 1–2 s batch | 2–5 s batch (smaller pools per batch) |

The state-of-the-art pool matching pipeline:

1. For each new request, enumerate every active Pool route in range.
2. For each route, compute the best insertion point (where to add pickup and dropoff in the existing sequence) under capacity, detour, and ETA constraints.
3. Score insertions by marginal cost.
4. If no acceptable insertion, fall back to dispatching a new driver as the first leg.

Mention this only briefly in an interview — it's a 30-minute topic on its own.

## Surge — The Closed Loop

```mermaid
flowchart LR
  S[Supply Svc] -- supply per cell --> SURGE[Surge Service]
  D[Demand Svc] -- requests per cell --> SURGE
  SURGE -- multipliers per cell --> P[Pricing Service]
  P --> R[Rider App]
  P --> DISCO
```

Surge ingests `(supply, demand)` per coarse H3 cell (r=7 or r=8), every 30–60 s, runs a damped multiplier model, and publishes per-cell multipliers. Both rider price and the dispatch score (`w_surge`) consume them.

The loop is intentionally damped to avoid oscillation: if a surge spike pulls drivers into a cell and the multiplier drops as supply rises, you need exponential smoothing to avoid the supply yo-yoing between cells.

## Data Stores Summary

| Store | Purpose | Consistency | Why |
| --- | --- | --- | --- |
| In-memory Supply index | Live driver position and cell membership | Eventually consistent | Hot path; 1 M writes/sec; rebuilds from ping stream in seconds. |
| Cassandra / Schemaless | Durable driver snapshots | Eventually consistent | Cold-start recovery, analytics. Sampled writes. |
| Offer Store (Spanner / DynamoDB / FoundationDB) | One offer per driver | **Strong** (CAS) | Sole invariant that must not break under split-brain. |
| Trip Service DB | Trip lifecycle after accept | Strong per trip | Atomic trip creation on accept. |
| Demand DB | TripRequest rows | Strong per request | Idempotent on client request id. |
| Kafka | Dispatch events, cell deltas | At-least-once | Async fanout to surge, analytics, ML training. |
| Maps graph cache | Contracted road graph + traffic | Stale-tolerant | Refreshed every few minutes; per-edge speed deltas pushed continuously. |

## Failure Modes

A staff interview lives or dies here.

### Supply Shard Loss

Detection: Ringpop gossip detects a missing member in ~1 s. Cells owned by the lost node are reassigned to neighbors (consistent hashing minimizes churn).

Effect: drivers in those cells appear missing for one ping cycle (≤4 s). Next ping repopulates the in-memory state on the new owner.

Mitigation:
- Driver Edge re-sends recent ping on shard handoff to shorten the gap.
- Cassandra snapshot is the cold-start oracle on full cluster restart.
- Worst-case: ~4 s of stale supply for one city slice. Documented and acceptable.

### Offer Store Unavailable

The strong-consistency dependency. If it's down, **stop matching in that region.** Better to delay than double-offer.

- DISCO returns `try-again` to Demand with a backoff hint.
- Riders see "Finding driver…" with extended timeout.
- Hedge with a local idempotency cache so retries from the same DISCO node don't double-attempt CAS.

This is one of two places we fail closed. Names matter:

- **Fail open**: Maps degraded → fall back to haversine.
- **Fail closed**: Offer Store down → halt matching.

### Maps / ETA Service Degraded

Fall back to haversine-distance × city-specific multiplier as the score. Match quality drops by 5–10% but service stays up. Emit degradation metrics; alert on >5 min sustained fallback.

### Driver Decline Cascade

If a request gets 5+ consecutive declines:

- Expand kRing (k=2, then k=3).
- Relax filters in tiers: rating bucket → vehicle preference → product fit.
- After T seconds (e.g., 90 s), surface "no drivers nearby" to the rider with a re-request option. Never silently drop.

### Rider Cancels Mid-Match

- Demand writes a tombstone on the request.
- DISCO checks the tombstone before assignment commit; aborts if set.
- If an offer is already in flight, **let it expire naturally** rather than racing to revoke. Driver sees the offer disappear at TTL; cheaper than a coordinated cancel and avoids "ghost ride" race conditions.

### DISCO Node Crash

DISCO is stateless. Crash mid-batch: the requests that hadn't been committed to the Offer Store rejoin the next batch on a sibling node, since they're still in Demand. Offers that were committed proceed normally — the offer push to driver is idempotent on offer id.

### Region Isolation

Each city/region runs its own DISCO, Supply shard set, and Offer Store partition. No cross-region call on the match hot path. A corrupted index or bad deploy in NYC must not touch SF.

Cross-region only for: analytics rollup, ML training, eng dashboards. None of these are hot-path dependencies.

### Driver Going Offline Mid-Offer

State machine handles it:

```text
1. Driver disconnects from Edge.
2. Edge marks driver `stale` after 10s no-ping.
3. Supply demotes driver from candidate pool but keeps the offer record.
4. Offer TTL expires (15s).
5. Request returns to queue.
```

Worst-case latency add: 15 s. Mitigated by aggressive `stale` detection in Edge — if the driver app sends a graceful disconnect, the offer is cleared immediately.

## What This Design Does Not Solve

Be explicit. Staff answers always name the gaps.

- **Dispatch-ahead positioning.** Predicting demand 5–10 min out and incentivizing drivers to reposition. Requires ML inference in the loop, demand forecasting models, and rider-facing incentives. Different system.
- **Driver fairness over long horizons.** A single match decision optimizes assignment cost. Driver income equity across a shift is a separate optimization, often solved by per-driver "next match weight" boosts in the scoring function.
- **Multi-modal trips.** Train-leg + ride-leg trips need a different orchestrator.
- **Airport queues.** Airports run a FIFO virtual queue layered on top of normal matching. The queue is a separate service that holds driver "tickets" and only releases drivers for dispatch in order.
- **Cross-city transfers.** Drivers crossing city boundaries during a trip need handoff between region clusters — handled by the Trip Service, not matching.
- **Adversarial behavior.** Fake GPS, decline farming, ghost rides. Fraud detection runs alongside but does not block the hot path.

## Operability

- **Per-city kill switches**: pause matching in a region without redeploy.
- **Shadow matching**: run a candidate matching policy in parallel without binding offers, compare outcomes offline.
- **Dispatch replay**: replay a city's request stream against a new policy in a sandbox.
- **A/B routing**: a request gets a policy assignment hash; control vs treatment cohorts are stable per rider.
- **Per-cell metrics**: supply, demand, match latency P50/P99, decline rate, expand-ring rate, fallback-to-haversine rate. Dashboards aggregate to per-city heatmaps.

## Common Interview Variants

| Variant | Twist |
| --- | --- |
| Design DoorDash / Instacart batching | Multi-stop, capacity-aware, batched picker assignment. Same skeleton, different cost function. |
| Design food delivery courier dispatch | Add restaurant prep time to ETA, multi-order bundling. |
| Design autonomous vehicle dispatch | No driver acceptance; fleet planning replaces offer protocol. |
| Design scooter/bike rebalancing | Match scooters to maintenance crews. Same geo-index, batched optimization, different cost. |
| Design ride matching at 10x scale | Push on shard-density limits, per-cell hot spots (concerts, airports), offer ledger throughput. |

## Mental Models to Carry Out of This Note

1. **Hot path is region-local, period.** If the design has a single global anything on the match path, push back.
2. **Live position is a stream, not a record.** Durable writes are sampled.
3. **Match is an assignment problem.** Greedy is the wrong default at scale.
4. **Exactly one strong-consistency island: the offer ledger.** Everything else is eventually consistent and reconciles from the stream.
5. **Fail open on quality (ETA), fail closed on invariants (offers).** Name both explicitly.
6. **Sharding via consistent hashing on a coarse spatial cell** keeps the system local under rebalance.
7. **Bounded fanout, bounded ring expansion, bounded retries.** Every unbounded loop is a latency tail in waiting.

## Practice Prompts

- Walk through the offer state machine including driver disconnect mid-offer, rider cancel after CAS, and DISCO crash between CAS and push.
- Size the Offer Store: write QPS, key cardinality, TTL behavior, hot-key risk.
- Design the batching window controller. What signals drive window length per city?
- Propose a back-pressure mechanism when matching can't keep up with demand. What does the rider see?
- Compare H3 vs S2 for this specific use case in three sentences each.
- Why is the Offer Store keyed by `driverId` and not by `requestId`? What invariant does that choice protect?
- Describe how surge multipliers re-enter the dispatch score and what damping prevents.
- Sketch the data flow for shadow matching without affecting production offers.

## References And Further Reading

- Uber Engineering: H3 Hexagonal Hierarchical Spatial Index. <https://www.uber.com/us/en/blog/h3/>
- Uber Engineering: Ringpop / TChannel for sharded services.
- Google Research: S2 Geometry Library.
- "Real-time Ride-Hailing Dispatch" papers from DiDi and Lyft engineering blogs.
- Hungarian algorithm (Kuhn–Munkres): O(n³) bipartite assignment.
- Contraction Hierarchies (CH) and Customizable Route Planning (CRP) for road-graph routing.
