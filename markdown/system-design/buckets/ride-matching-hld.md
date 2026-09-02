# Ride Matching HLD (Uber / Lyft)

## Interview Positioning

The interviewer is not testing whether you know that Uber uses a geospatial index. They are testing whether you can **make the right choice at each layer and defend it against the alternatives you rejected**.

A staff-level answer threads three claims through the whole hour:

> 1. The match hot path is **region-local**. The system looks global but is sharded by city.
> 2. Live driver position is a **stream, not a record**. Durability is sampled; freshness is rebuilt from the stream.
> 3. There is exactly **one strongly-consistent island**: the offer ledger. Everything else is eventually consistent and reconciles from the stream.

Every architectural choice below is a consequence of those three claims. The interview becomes easy when you can derive the design from those principles rather than memorizing it.

---

## 0. The Three Hard Problems Hiding Inside "Match a Rider to a Driver"

Spend the first three minutes naming them. Most candidates skip to architecture and lose the framing.

**Problem 1 — Find K nearest available drivers in milliseconds, under 1M+ location updates/sec.**
This is a high-write geospatial index problem. The naive answer ("Redis GEO") fails at the second order: 1M writes/sec, hot cells, shard rebalance, region isolation. We will build a custom in-memory index sharded by H3 cell.

**Problem 2 — Pick the best assignment given a pool of requests and a pool of drivers.**
This is not "nearest neighbor". It is a **bipartite assignment problem** under a time budget, where the cost is ETA, not distance, and naive greedy assignment is 10–20% worse than the optimum. We will batch over a 1–2 s window and run Hungarian / LAP.

**Problem 3 — Guarantee exactly one offer per driver under racing matchers, eventual-consistency Supply, network partitions, and 15-second human response times.**
This is a distributed-systems consistency problem. We will solve it with a CAS-protected offer ledger keyed by `driverId`.

The rest of the note is a deep dive into each of those three problems, plus the failure modes and the production concerns that sit on top.

---

## 1. Requirements

### Functional

- A rider requests a ride from `(lat, lng)` for a product type (X, Pool, Premier, XL).
- Driver app streams location ~every 4 s and toggles state: `offline → online → on-offer → on-trip`.
- The system selects one driver and presents a binding offer; the driver responds `accept` / `decline` / TTL-expiry.
- On decline, timeout, or driver cancel-before-pickup, re-match without losing the rider's position in queue.
- Support rider-side cancellation cleanly, with a tombstone that an in-flight offer can race against.
- Per-city configuration: search radius, batch window, product eligibility, exclusion rules.

### Non-Functional

- **Match latency:** P50 < 2 s, P99 < 5 s from request to driver-visible offer.
- **Location ingest:** ~1 M writes/sec global peak; P99 ingest cost < 5 ms.
- **Geo-query:** P99 < 50 ms for "K nearest available drivers around point P".
- **Correctness invariants:** at most one active offer per driver, at most one match per rider. **Strong consistency on those invariants only.** Location, ETA, and search results may be eventually consistent.
- **Regional isolation:** a corrupted index or bad deploy in one city cannot touch another city.
- **Operability:** per-city kill switches, batch-window tuning, shadow matching, dispatch replay, A/B routing for matching policy.

### Explicit Non-Goals

- Real-time global cross-region matching (a NY rider is never matched to an LA driver).
- Exact-cost ETA. We use contracted-graph ETAs with traffic overlays, not turn-by-turn re-routing per request.
- Surge price computation (Pricing service consumes telemetry from matching; the price itself is its own problem).
- Long-haul driver rebalancing between cities.

---

## 2. Clarifying Questions

Ask three or four, then commit.

| Question | Why it changes the design |
| --- | --- |
| One-to-one matching, or pool? | Pool turns assignment into constrained insertion + ILP; different solver, different latency budget. |
| Maps/ETA in scope or a black box? | If in scope, doubles the design. Treat as dependency unless probed. |
| Are multiple concurrent offers per driver allowed? | "No" forces a CAS-keyed-by-driver offer ledger. "Yes" (hedged dispatch) is a different design entirely — discussed below. |
| Aggressiveness of reassignment after driver cancel? | Tunes the offer state machine and rider UX. |
| What ping frequency? | 4 s vs 1 s is a 4× cost difference in ingest, plus different stale-detection thresholds. |
| Dispatch-ahead with predicted demand, or strictly current supply? | Dispatch-ahead pulls in ML inference on the hot path — out of scope for this HLD. |

---

## 3. Sizing — and Why City-Locality Is the Whole Game

**Supply — the write side:**

```text
5 M drivers live at peak × 1 ping / 4 s = 1.25 M location writes/s
```

**Demand — the read side, and where locality saves you:**

```text
100 K ride requests/s globally, spread over ~10 K cities
  ⇒ median city ~10 req/s; the largest (NYC, London) ~200 req/s
A NY rider is never matched against an LA driver ⇒ the city is the shard:
  1.25 M writes/s ÷ ~100 geo shards ≈ 12 K writes/s per node
  — an in-memory index in one process handles that trivially
```

**Per request:**

```text
Candidates: 20–200 drivers → same count of ETAs (one batched RPC to Maps)
Offer CAS:  matches × ~1.2 retry factor ≈ 120 K CAS/s global — city-local again
```

**Supply hot state — the counter-surprise:**

```text
5 M drivers × 200 B = 1 GB total (⇒ ~10 MB/node sharded)
The entire world's live supply fits in one machine's RAM.
The problem was never storage — it's write rate and freshness.
```

The headline insight, repeated: **the system looks huge but it is sharded by city.** A NY rider is never matched against an LA driver. The match hot path is bounded by a city's supply pool, not a global one. Sharding by coarse H3 cell turns a 1.25M-writes/sec problem into ~100 nodes each handling ~12K writes/sec — trivially within reach of a single process holding an in-memory index.

If the design has a single global anything on the match hot path, push back. That includes "global driver table", "global pending-request queue", and "global ETA cache". All of those are city-scoped.

---

## 4. Geospatial Index — The First Real Decision

This is where junior, senior, and staff answers diverge sharply. The junior answer is "use a geohash". The senior answer is "use a quadtree or H3". The staff answer is "let me walk through five options, explain why each was considered at Uber, and pick the right one for **this** workload".

### 4.1 What does the index actually need to do?

Two operations, with very different patterns:

1. **Read: `kNearest(point, K)` or `withinRadius(point, R)`** — at request time, ~100K times/sec global, P99 < 50 ms.
2. **Write: `update(driverId, newPoint)`** — continuous, 1.25M/sec global.

Index choice is dominated by the write rate. A naive R-tree on disk gives you the read pattern of your dreams but melts on writes.

### 4.2 The Five Real Candidates

| Index | Read | Write | Distinguishing property | Where it actually breaks |
| --- | --- | --- | --- | --- |
| **PostGIS R-tree** | Excellent, ad-hoc queries free | Slow under contention, page splits, vacuum | SQL queryable, mature | Lock contention at 50K+ writes/sec. Vacuum storms. |
| **Redis GEO** (geohash under the hood) | Fast in-memory | Fine for moderate load | Trivially adopted, ZSET-backed | No shard control, no region isolation, one big keyspace. Hot-key meltdown on a single popular geohash. |
| **Quadtree** | Adaptive — deep where dense | Mutable tree under high write is painful: rebalancing under lock | Naturally handles skew | Rebalance latency spikes at exactly the wrong moments (Friday 6pm). |
| **Google S2** | Spherical, hierarchical | Comparable to geohash | Used by Google, Lyft | Cell neighbors are not equidistant; cell area varies; ring expansion is anisotropic. |
| **Uber H3** | Hex grid, 16 resolutions, `kRing(c, k)` first-class | In-memory friendly | 6 equidistant neighbors, uniform cell area per resolution | Children don't perfectly tile parent (vertex distortion); not a strict hierarchy. |

### 4.3 Why H3 specifically — the visual proof

A square grid has two distinct neighbor distances; a hex grid has one. That single property makes ring expansion isotropic and kills a class of bugs in the candidate-retrieval logic.

![Hex vs square neighbors](assets/ride-matching/hex-vs-square-neighbors.svg)

Three concrete consequences for matching:

1. **Equal neighbor distance.** With squares, the 4 edge neighbors are at distance `d`; the 4 corner neighbors at `d√2`. So "is this cell adjacent?" has two answers, and ring-2 of a square grid contains cells at distances `2d, d√5, 2d√2` — directional bias when you expand outward. Hexes don't have this problem; ring k is a clean isotropic shell.
2. **Native ring API.** `kRing(c, k)` returns the cell plus all cells within k steps in O(k²). This is exactly the candidate-retrieval primitive — no glue code, no boundary-condition gymnastics.
3. **Principled resolution choice.** H3 publishes the mean area at each of 16 resolutions, so picking r=8 vs r=9 is a back-of-envelope decision driven by city density.

### 4.4 The geohash boundary trap (why we rejected it)

Geohash interleaves lat/lng bits onto a Z-order curve. Prefix length = cell size. Adjacent geohash prefixes are usually adjacent on the map — but at certain bit boundaries (the "creases" of the Z-curve), they jump arbitrarily far. Two points 10 m apart can have prefixes that differ in the first character, which means a prefix scan misses them.

The fix is to query 9 neighboring prefixes per lookup, which works but doubles every read and breaks down at the poles. For a workload where missing a single nearby driver can mean a 2-minute ETA hit, it is the wrong primitive. H3 has nothing analogous because the hex grid is constructed geometrically, not from a bit-interleave trick.

### 4.5 Resolution choice

| Resolution | Mean cell area | Edge length | What it's good for |
| --- | --- | --- | --- |
| 5 | 252 km² | 8.5 km | Coarse shard key (Supply Service partitioning) |
| 7 | 5.2 km² | 1.2 km | Surge multiplier granularity |
| 8 | 0.74 km² | 460 m | Suburban pickup matching |
| 9 | 0.10 km² | 174 m | Dense urban pickup matching |
| 10 | 0.015 km² | 65 m | Walking-distance pickup hints |

Two resolutions matter most:

- **r=5 for sharding.** A r=5 cell is roughly the size of a small city neighborhood. Hash this cell to pick the Supply node. Coarse enough that drivers don't constantly cross shard boundaries; fine enough to balance load across nodes.
- **r=9 for candidate retrieval.** Pickup cell at r=9, kRing(1) gives 7 cells ≈ 700 m radius, plenty for an urban match. Dense areas can drop to r=10; suburbs go to r=8 with kRing(2).

### 4.6 The hierarchy gotcha

H3 children do **not** perfectly tile their parent (icosahedron projection causes vertex distortion). So `cellToChildren(parent)` is a set of mostly-but-not-entirely-inside cells. We use parent/child only for hierarchical filtering hints, never for exact set operations. The fix when exactness matters: precompute the exact tiling offline, or use H3's `polyfill` over the parent's geometry.

### 4.7 What about the read storage itself?

Two real options:

| Option | Why considered | Why rejected (for hot path) |
| --- | --- | --- |
| KV-store-backed index (Redis / DynamoDB GSI) | Operationally simple, replication for free | Network hop per query; no in-process ring expansion; high tail latency under contention |
| **App-managed in-memory map per shard** | One process owns one city slice; updates land directly in heap; kRing is array math | Recovery on restart needs a snapshot stream — accepted cost |

We choose the in-memory map. The point of the Supply Service is that it owns one city slice end-to-end and serves both candidate retrieval and location ingest with no external dependency on the read path.

---

## 5. High-Level Architecture

![Architecture](assets/ride-matching/architecture.svg)

### 5.1 Components

- **API Gateway**: TLS termination, authN/authZ, pickup geocoding, rate limiting per rider.
- **Demand Service**: Owns `TripRequest` lifecycle. Strongly consistent per request (idempotency keyed on a client request id). Pushes a request into the appropriate city's DISCO queue.
- **Driver Edge**: Long-lived gRPC/WebSocket connections to driver apps. Multiplexes pings, heartbeats, offer pushes, accept/decline responses. Pure I/O fabric — no business logic.
- **Supply Service**: Sharded by H3 cell at r=5 via Ringpop consistent hashing. Owns live driver state in memory: `H3Cell → Set<DriverID>` and `DriverID → DriverRecord`. Eventually consistent; backed by sampled Schemaless snapshots.
- **DISCO (Dispatch)**: Stateless matcher. Holds requests in short batch windows per city, pulls candidates from Supply, ETAs from Maps, runs assignment, writes offers via CAS.
- **Maps / ETA**: Black-box dependency. Many-to-many ETA over a contracted road graph with live traffic overlay (CH/CRP). Sub-ms per pair once graph is loaded.
- **Offer Store**: Strongly-consistent KV (Spanner / DynamoDB conditional / FoundationDB / Schemaless single-row CAS) keyed by `driverId` and `riderId`. **The only strong-consistency dependency on the match hot path.**
- **Pricing / Surge**: Subscribes to supply/demand telemetry. Pushes per-cell multipliers into Demand (rider price) and DISCO (`w_surge` term in score).
- **Trip Service**: Takes over after `accept`. Out of scope here.

### 5.2 Why DISCO is stateless

Two reasons that come up at staff level:

1. **Deploy velocity.** Matching policy changes weekly: scoring weights, A/B variants, acceptance prior models. Stateless lets you ship without orchestrating data migrations.
2. **Blast radius.** A DISCO crash mid-batch loses in-flight computations but no committed state. The request lives in Demand, the offer (if written) lives in Offer Store. A sibling DISCO pod re-picks the request from the next batch tick.

### 5.3 Why DISCO talks to Supply by RPC, not by tailing a stream

Considered alternative: DISCO replicates Supply state locally by tailing a Kafka stream of cell deltas. Rejected for two reasons:

- **Staleness.** Stream lag of a few hundred ms × 1M updates/sec = your local view is constantly behind the source. Bad for "find me a driver right now".
- **Memory cost.** Every DISCO pod replicates every city it might serve. Cheaper to call the authoritative Supply shard.

Supply RPC is the bottleneck-shaped right: low-latency, in-region, single hop.

---

## 6. Driver Location Ingest — Deep Dive

This is the highest-throughput subsystem and the place where order-of-magnitude design errors happen.

![Location pipeline](assets/ride-matching/location-pipeline.svg)

### 6.1 Throughput math

```text
5M drivers × 0.25 pings/sec = 1.25M writes/sec sustained
Peak (rush hour, dense markets) ≈ 1.5–2.0M writes/sec
Payload ~80 bytes wire per ping (after framing)
Network: ~150 MB/sec ingest globally — substantial but routine
```

The cost is not in the bytes. The cost is in:
- TCP handshake amortization (so: persistent connections, no HTTP per ping).
- Connection count (5M open sockets globally → fanout across thousands of Edge pods).
- Write amplification if you naively replicate to a DB (so: in-memory, sampled durability).
- Hot cells (airports, concerts → 10,000 drivers in one H3 r=5 shard).

### 6.2 The persistent connection decision

| Approach | Cost at 1.25M ping/sec | Notes |
| --- | --- | --- |
| HTTP POST per ping | ~1.25M TCP handshakes/sec — melts at the LB | Inefficient even with keep-alive due to header overhead. |
| WebSocket / gRPC streaming | ~5M idle sockets globally | Amortized framing; multiplexed; native to mobile networks. |
| MQTT | Same connection model as gRPC | Used by some fleets; adds broker dependency. |

We pick gRPC streaming. Bidirectional, multiplexed, native flow control, integrates with the Edge fabric used for offer pushes back to the driver.

### 6.3 Sharding choice — three real options

This is a question worth asking yourself out loud in the interview:

| Strategy | Pros | Cons | Verdict |
| --- | --- | --- | --- |
| Hash on `driverId` | Trivially uniform load | A query for "drivers near P" must fan out to **every shard** — bad for read latency | Wrong primitive. |
| Hash on `h3CellAtRes5(driver)` | Reads stay local — neighbors of P live on the same or adjacent shards | Cross-cell handoff on shard boundary | **Chosen.** |
| Range on `(lat, lng)` directly | Locality-aware | Hot ranges (Manhattan) overwhelm one shard; rebalance needs careful handling | Acceptable for static workloads, not for ours. |

The decision is: **shard key = `hash(h3CellAtRes5(driver))`**. This colocates drivers in the same r=5 cell on the same shard, so a candidate query at r=9 hits one shard plus rarely 2–3 neighbors. The trade is that drivers crossing a r=5 boundary trigger a shard handoff.

### 6.4 Consistent hashing with virtual nodes

![Consistent hashing](assets/ride-matching/consistent-hashing-ring.svg)

We use Ringpop (Uber's gossip-based consistent-hash library on TChannel). Two properties we depend on:

1. **Bounded movement on node loss.** Losing one of N physical nodes moves ~1/N of keys; the rest stay put. Compare this to mod-N hashing where adding a node can reshuffle every key.
2. **Membership via gossip.** Failure detection in ~1 s. SWIM-style ping-and-suspect-and-confirm gives both fast detection and few false positives.

We use ~100–200 virtual nodes per physical replica so load distributes evenly even at low N. Each Supply node owns a slice of the ring; H3 cells hash onto the ring and route clockwise to the next owner.

### 6.5 Cross-cell handoff — the hidden correctness problem

When driver D pings from a new r=5 cell, the previous owner must drop D and the new owner must add D. Two questions:

1. **What if both happen, or neither?** Idempotency. Each ping carries a monotonic timestamp `ping_ts`. Both sides accept the operation if and only if `ping_ts > stored.last_ping_ts`. Out-of-order pings (common with mobile networks) are silently dropped.
2. **What about a brief window where D appears in both shards?** Tolerated. Candidate retrieval deduplicates by `driverId` before scoring. A few hundred ms of duplication is invisible at 200 req/sec/city.

### 6.6 No DB on the hot path — why

The naive design is: every ping writes to Cassandra. At 1.25M writes/sec, you need a cluster the size of a small bank, and you've added 5–20 ms of P99 latency to ingest for no functional reason. Live position is **never queried from the DB** during matching — it's queried from the in-memory Supply index. The DB is a cold-start oracle and an analytics source, nothing more.

Pattern: in-memory write on the hot path, sampled snapshots to durable storage every 10–30 s. On a Supply node restart, the new owner of those cells loads the latest snapshot and the next pings (≤4 s away) bring it current. Worst-case freshness gap: one ping cycle.

### 6.7 The hot-cell problem (airport, concert)

What happens when 10,000 drivers cluster in one r=5 cell at SFO?

| Problem | Mitigation |
| --- | --- |
| One Supply shard handles all those drivers' pings and queries | Sub-shard hot cells: detect cells exceeding a threshold of drivers and split into sub-shards keyed by `(cell, hash(driverId) mod K)`. K is per-cell adaptive. |
| Candidate set explodes (thousands of candidates per request) | Bound the candidate set by haversine pre-filter before sending to Maps for ETAs. Top-N (N≈100) is plenty. |
| Airport queue semantics (FIFO order) | Layer a separate "virtual queue" service: drivers get queue tickets, DISCO only matches when the ticket is at the head. |

The general pattern: **detect skew, sub-shard adaptively, and degrade gracefully** (e.g., relax ranking if the candidate set is enormous, since marginal candidates are below the noise floor anyway).

### 6.8 GPS noise and stale drivers

Two failure modes worth naming:

- **GPS teleport.** A driver "moves" 200 m between pings due to bad GPS. Mitigations: client-side Kalman filtering before the ping is even sent; server-side speed sanity check rejects updates exceeding `Δd > v_max × Δt`.
- **Stale drivers.** A driver in an urban canyon or tunnel can stop pinging for 60 s. We mark drivers `stale` after `t > 10 s` of silence and exclude them from candidates. On the next ping, they're re-included. Hard offline state is set after `t > 60 s`.

---

## 7. Candidate Retrieval

![kRing expansion](assets/ride-matching/kring-expansion.svg)

### 7.1 Algorithm

```text
1. pickupCell = h3FromLatLng(request.lat, request.lng, r=9)
2. for k in [1, 2, 3]:
     cells = kRing(pickupCell, k)
     drivers = ⋃_{c ∈ cells} supplyIndex[c]
     filtered = drivers.filter(predicates)
     if |filtered| >= min_pool: break
   else:
     return DISPATCH_FAIL_NO_SUPPLY
3. cap by haversine top-N (N ≈ 100)
4. return filtered
```

Predicates: `state == online`, no active offer, product mask matches, vehicle eligibility, exclusions, rating bucket.

### 7.2 Why kRing is bounded at k=3

Every unbounded loop is a P99 tail in waiting. At r=9, k=3 spans ~1 km radius. Beyond that, you should not be matching — you should be telling the rider "no drivers nearby, try again". Returning a 7-minute-ETA match is worse UX than failing fast.

### 7.3 Why filter inside Supply, not inside DISCO

Two reasons. First, predicate evaluation is cheap and Supply has the data in hand; sending 10,000 candidate IDs to DISCO over the network just to filter is silly. Second, Supply's local filter can use indexes that DISCO doesn't have (e.g., a per-product driver set).

### 7.4 Cross-shard fanout

If `kRing(c, k)` crosses an r=5 boundary, the request fans out to 2–3 Supply nodes in parallel. Bounded by the geometry: even k=3 at r=9 spans at most 4 r=5 cells. Results merge in DISCO with deduplication.

---

## 8. ETA Computation — Why Distance Is Not Enough

![ETA vs distance](assets/ride-matching/eta-vs-distance.svg)

### 8.1 The cost of getting this wrong

A driver 200 m away on the wrong side of a divided highway has a worse pickup ETA than one 500 m away with a direct route. Greedy by distance picks the wrong driver, locking in 4 extra minutes of rider wait. Across millions of trips, this is the single biggest match-quality lever after batched assignment.

### 8.2 What we can't do

| Approach | Why not |
| --- | --- |
| **Haversine distance** | Ignores road network, one-ways, rivers. Used only as a coarse pre-filter and as a degraded-mode fallback. |
| **Dijkstra per pair** | O(V log V) per pair × 100 candidates × 200 req/sec/city = grinding the road graph to powder. Network depth is ~10⁶ edges in a metro. |
| **A\*** | Faster than Dijkstra, still O(per-pair query) over a huge graph. Doesn't share work across pairs. |

### 8.3 What we do — Contraction Hierarchies (CH) or CRP

The intuition: **preprocess the road graph so a single query is sub-millisecond**, even on a graph the size of California.

Two production-grade preprocessing schemes:

- **Contraction Hierarchies (CH).** Rank nodes by "importance" (heuristic). Process from least-important to most-important; for each node, add "shortcut" edges that preserve all-pair shortest paths if the node were removed. The resulting graph has the property that any shortest path is a sequence of upward-then-downward moves in the hierarchy. Query: bidirectional Dijkstra on the contracted graph terminates in microseconds.
- **CRP (Customizable Route Planning).** Designed for live traffic. Split the graph into nested cells offline; precompute boundary-to-boundary shortest paths per cell. When traffic changes, recompute only the affected cells. Used by Google Maps and Lyft.

Either way, the **many-to-many** query (one origin × many destinations, or many × many) is much faster than running pairwise queries because the search can share work.

### 8.4 Traffic overlay

Edge weights are speed estimates from a live traffic feed (other vehicles' GPS traces aggregated per road segment, refreshed every minute). The preprocessing is robust to small weight changes via CRP, or rebuilt offline on a slower cadence for CH.

### 8.5 Why we batch the RPC

For one rider with 100 candidate drivers, we make **one RPC** to Maps with all 100 `(driver_pos → pickup)` pairs. The server runs a single multi-source Dijkstra-like routine on the contracted graph. Latency is sub-10 ms for 100 pairs. Pairwise RPCs would be 100× round trips.

### 8.6 ML-learned ETAs (alternative)

Some teams train a model that predicts ETA from features (origin, destination, time of day, weather, recent traffic on path). Pros: faster than graph search, captures patterns the graph misses (school zones at 3pm). Cons: harder to debug, opaque to riders ("why was the ETA so wrong?"). Production pattern: graph as the base, ML as a correction term.

---

## 9. The Matching Algorithm — Where the Interview Earns Its Title

This is the longest section, because this is the section that distinguishes a senior answer from a staff answer.

### 9.1 Why greedy is wrong — four reasons

1. **Nearest by distance ≠ nearest by ETA.** Already covered.
2. **Greedy is globally suboptimal.** R1 takes its best driver D1; R2 arrives and finds its best driver gone. Worst case: 20% higher mean ETA.
3. **Greedy thrashes under decline.** First-pick driver declines → fall to second-pick → that one declines → etc. Each step is sequential and adds latency. Batched matching can re-shuffle in one pass.
4. **Greedy can't express global constraints.** "Total wait under cap", "fairness budget over the shift", "concentrate idle drivers in high-demand cells" all require a global objective.

### 9.2 Bipartite matching formulation

Restate the problem:

```text
Given:
  R = pending requests in the current batch window
  D = union of candidate drivers across all requests in R
  C[i, j] = score(r_i, d_j)   (lower is better; ∞ if d_j ∉ candidates(r_i))

Find:
  π : R → D, injective
  minimizing  Σ_i C[i, π(i)]
```

This is the **linear assignment problem** on a bipartite graph. It has been studied for 70+ years.

### 9.3 The worked example

![Greedy vs batched](assets/ride-matching/greedy-vs-batched.svg)

Three requests, three drivers, ETA cost matrix:

|     | D1 | D2 | D3 |
| --- | --- | --- | --- |
| R1  | 1  | 4  | 9  |
| R2  | 2  | 8  | ∞  |
| R3  | ∞  | 3  | 7  |

**Greedy by arrival order R1 → R2 → R3:** R1 takes D1 (1, its best), R2 takes D2 (8, its only remaining option since D3 is ∞), R3 takes D3 (7). Total: **16 min**.

**Optimal (Hungarian):** R1 → D2 (4), R2 → D1 (2), R3 → D3 (7). Total: **13 min**. Greedy was 23% worse.

Published numbers from Uber and Lyft put the real-world gain at 10–20% mean ETA reduction in dense areas. The variance is what's interesting: at low load, greedy and optimal are similar (every driver is a fine match); at high load, the gap widens dramatically.

### 9.4 Hungarian algorithm — intuition

![Hungarian walkthrough](assets/ride-matching/hungarian-walkthrough.svg)

The key insight is the **invariance lemma**: subtracting a constant from a whole row (or column) of the cost matrix does not change the optimal assignment. It shifts every possible assignment's cost by the same amount.

So the algorithm:

1. **Row reduce.** Subtract each row's minimum from that row. Now every row has at least one zero.
2. **Column reduce.** Subtract each column's minimum. Now there are even more zeros.
3. **Cover all zeros with the minimum number of horizontal + vertical lines.** If that minimum equals n (matrix size), a perfect zero-assignment exists — that's the optimum.
4. **If less than n lines suffice**, take the smallest uncovered value, subtract it from every uncovered cell, add it to every doubly-covered cell, and repeat from step 3. This creates new zeros without changing the optimal assignment.
5. **Read off the assignment**: one zero per row and column.

Complexity: O(n³). At per-city batch sizes (n in the low hundreds), this is well under 10 ms. Comfortably inside the 1–2 s batch window.

### 9.5 Alternative solvers — what to mention

| Algorithm | When to use | Why not default |
| --- | --- | --- |
| **LAP-JV (Jonker–Volgenant)** | Better constant factor, ~3× faster than Hungarian on dense matrices | Same asymptotic; switch if microseconds matter at high batch sizes. |
| **Min-cost flow** | Generalizes to many-to-many (Pool), capacity constraints | More complex to implement; same complexity class. |
| **Auction algorithm (Bertsekas)** | Sparse cost matrices, parallelizable, naturally distributed | Slower convergence on dense problems; useful when only ~1% of entries are finite. |
| **LP relaxation + rounding** | Adds soft constraints (fairness, surge balance) cleanly | Solver cost can dominate; integer rounding can break feasibility. |

For our typical workload (city batch, ~100 drivers × ~100 requests, dense), **Hungarian or LAP-JV are the right defaults**.

### 9.6 The batch window — how long do we wait?

![Batch window tradeoff](assets/ride-matching/batch-window-tradeoff.svg)

The window is the tunable lever between latency and quality:

- **Quality saturates fast.** Most of the assignment win comes from holding requests for the first second — by that point a city's batch typically contains enough requests that the bipartite graph has plenty of cross-edges to exploit.
- **Latency grows linearly** in window length.
- **Sweet spot ≈ 1.5 s** in dense cities. Tunable per city.

We make the window adaptive:

```text
target_quality = 0.95 * optimal_in_steady_state
window = max(0.5s, min(2s, P95_arrival_gap × β))
```

where `β` is the number of requests we want in a batch to saturate the assignment graph.

### 9.7 Hedged dispatch — the alternative model

Worth mentioning because some startups use it.

| Model | How it works | Trade |
| --- | --- | --- |
| **Single-offer (what we use)** | One driver gets one offer; one rider sees one match. Strict CAS invariant. | Lower over-offer rate; cleaner UX; tighter consistency. |
| **Hedged (multi-offer)** | Send the request to top-K drivers simultaneously; first to accept wins. | Lower P99 match latency under high decline rates; ugly UX ("ride taken before you could respond"); needs careful state to revoke losing offers. |

Mature platforms tend to single-offer + batched matching because the UX cost of hedged dispatch is high and the latency win disappears as accept rates climb. Worth knowing both exist and being able to defend the choice.

---

## 10. Offer Protocol & The Consistency Decision

This is where the system's correctness sits.

### 10.1 The invariant

> At any moment in time, each driver has **at most one** active offer. Each rider has **at most one** active match.

Everything else (location freshness, ETA accuracy, surge multipliers) is best-effort. This single invariant is the contract.

### 10.2 The threat model

Two DISCO pods can race for the same driver because:

- Supply state is eventually consistent across reads from different DISCO pods.
- The batch windows on different DISCO pods are independent (one per region, but in practice multiple pods per region).
- The match decision is a pure function of the read, so identical reads → identical decisions → race.

### 10.3 Three real solutions

| Solution | How it enforces the invariant | Why we picked / rejected |
| --- | --- | --- |
| **Distributed lock per driver** | Acquire lock on `lock:driverId`, then write offer | High latency (lock + write + unlock), lock-store dependency adds an outage point, deadlocks are real. Rejected. |
| **Leader-per-driver via partitioning** | Hash drivers to dispatch "owners"; only the owner can offer | Re-shuffles every time DISCO scales. Bad for blast radius and deploy velocity. Rejected. |
| **CAS on offer-store, keyed by driverId** | `PUT offer:driverId IF NOT EXISTS, TTL=15s` | One atomic op. Loser knows immediately. TTL handles crashed-loser case. **Chosen.** |

### 10.4 The race walkthrough

![Offer race condition](assets/ride-matching/offer-race-condition.svg)

Two DISCO pods independently pick driver D for different requests. They race on the CAS:

1. DISCO-1 PUTs `offer:D` if absent — succeeds, gets the TTL'd lease, pushes offer to D.
2. DISCO-2 PUTs `offer:D` if absent — fails with 409 Conflict.
3. DISCO-2 returns R_b to the queue annotated with `recent_loss(D)` so the next batch picks a different driver.

The race is decided in **O(1)** without any distributed coordination. The Offer Store's single-row CAS is the synchronization point.

### 10.5 Why CAS keyed by driverId, not requestId

Subtle but important.

- **Keyed by driverId**: enforces "one offer per driver" directly. Multiple requests racing for one driver collide on the CAS and lose cleanly.
- **Keyed by requestId**: enforces "one offer per request", which is a weaker invariant. Two requests could each successfully offer to D (different keys), violating "one offer per driver".

The harder invariant is the driver-side one, so that's the key shape.

### 10.6 TTL — why 15 seconds

The driver-facing UX shows a 12-second countdown. We add ~3 s of slack for network and clock skew. Choosing TTL is itself a tradeoff:

| TTL | Effect |
| --- | --- |
| Too short (5 s) | Driver legitimately tries to accept, but the TTL expires mid-accept due to network lag — race condition on accept. |
| Too long (60 s) | DISCO crash leaves driver locked for a full minute. Bad utilization. |
| **15 s** | Slightly larger than the worst-case driver decision time, much smaller than any human-meaningful interval. |

We pair TTL with an explicit `revoke` from DISCO when the request is cancelled, so the common case doesn't wait for TTL.

### 10.7 State machine

![Offer state machine](assets/ride-matching/offer-state-machine.svg)

Every path is bounded:

- Decline / TTL / cancel → free driver, retry budget decremented.
- Accept → trip created, driver moves to `on-trip`.
- N retries / T elapsed → fail the request to the rider with a friendly message and a re-request option.

No path can pin a driver indefinitely. No path can stall a rider silently.

### 10.8 Idempotency on accept

Driver clicks accept twice (or the network retries the click). The accept handler:

```text
CAS: confirm offer:driverId still belongs to this trip;
     if so, atomically create trip + delete offer key
```

Subsequent accepts find the offer gone and return 200 with the existing trip. Clean.

---

## 11. Consistency Model — Per-Subsystem CAP Table

Staff-level answers explicitly name what is approximate vs exact, fail-open vs fail-closed.

| Subsystem | What's stored | Consistency | Failure response |
| --- | --- | --- | --- |
| Supply in-memory | Live driver positions | Eventually consistent (per ping, may lag by 1 cycle) | Stale candidates filtered by next ping; fail-open on quality |
| Demand DB | TripRequest rows | Strongly consistent per request (idempotent) | Fail-closed: can't request a ride if Demand is down |
| **Offer Store** | Active offers | **Strongly consistent (CAS, per-key linearizable)** | **Fail-closed**: halt matching in affected region |
| Trip Service | Trip lifecycle | Strongly consistent per trip | Fail-closed on accept; in-flight trips read from cache |
| Maps/ETA | Road graph + traffic | Stale-tolerant (minutes) | Fail-open: degrade to haversine |
| Cassandra/Schemaless | Sampled snapshots | Eventually consistent | Recovery oracle only; no hot-path read |
| Kafka | Dispatch events, cell deltas | At-least-once | Downstream consumers must dedupe |
| Pricing/Surge | Cell multipliers | Eventually consistent (~30 s lag) | Fail-open: use last known multiplier |

The rule: **one strong-consistency island. Everything else heals from a stream.**

### 11.1 Why we accept eventually consistent Supply

Drivers move continuously. The "true" position is unknowable anyway; the freshest ping is already 0–4 s old. A consistency model stronger than "best-effort eventual" buys you nothing and costs latency. The optimization is in shortening the ping interval, not in strengthening the consistency.

### 11.2 Why the Offer Store must be linearizable per key

Because the CAS semantics depend on a total order of operations on a single key. If two writes to `offer:D` could be reordered, both could "succeed" and we'd violate the invariant. Per-key linearizability (which Spanner, DynamoDB conditional, FoundationDB, and most modern KV stores provide) is exactly enough.

---

## 12. Driver Decline — The Signal Nobody Models Right

Declines are a 20–40% problem in real markets. Treating them as random noise is wrong.

### 12.1 Markov view

Each driver has a per-trip accept probability `p_a(d, t, r)` that depends on:

- Driver state (idle time, recent acceptance rate, home heading).
- Trip features (estimated fare, pickup distance, destination far from city center).
- Time of day, surge state.

Greedy retry on decline treats each retry as i.i.d. — wrong. A driver who declined for "pickup too far" will decline again. A driver who declined for "destination not aligned" might accept the next request if its destination is back toward the city center.

### 12.2 Fade vs hard-exclude

When R declines from D, what do we do for R's next offer attempt?

| Policy | Pros | Cons |
| --- | --- | --- |
| Hard-exclude D from R's candidates for the rest of this request | Simple, no repeat insult | Loses a potentially good match if reason was transient |
| Fade D's score upward (penalty) for ~60 s | Lets D come back if no better option exists | More state to keep |
| Ignore decline | Maximum re-attempt rate | UX disaster |

We **fade**. Add a penalty term `w_recent_decline × num_declines(d, r)` to the score. Penalty decays exponentially over 60 s.

### 12.3 Acceptance-rate prior

A driver with a 95% historical accept rate is a stronger candidate than one with 50%, even if their geometry is identical. Bake this into the score as `w_acc × (1 - acceptance_rate(d))`. This shows up in the score formula in §9.5.

### 12.4 Decline cascades — when to escalate

If a request gets 5+ consecutive declines:

1. Expand `kRing` (k=2, then k=3).
2. Relax filters in tiers: rating bucket → vehicle preference → product fit (e.g., upgrade-on-the-house for X riders to Premier when no X is available).
3. After T seconds (typically 60–90 s), surface "no drivers nearby" to the rider with a re-request option.

Never silently drop. The rider must always see resolution within bounded time.

---

## 13. Surge Pricing as a Control Loop

Surge looks like a pricing problem; it's actually a control system. Worth understanding because the matcher's score depends on it.

### 13.1 The loop

```text
Supply Svc ─┐
            ├─→ Surge ─→ multiplier per H3 r=7 cell ─→ Rider price
Demand Svc ─┘                                        └→ DISCO score term
```

Inputs: supply count and request rate per r=7 cell, sampled every 30 s.

### 13.2 PID-shaped controller

Naive: `multiplier = f(demand / supply)`. This oscillates. When the multiplier rises, drivers move into the cell; supply rises; multiplier drops; drivers move out; supply falls; cycle repeats. Riders see prices yo-yoing.

Better: a damped controller with proportional (current ratio), integral (sustained imbalance), and derivative (rate of change) terms. The derivative term is the key insight — it prevents over-correction.

### 13.3 Why this matters for the matcher

The score includes a `w_surge × surge(cell)` term. When surge is high in a cell, we prefer matching a driver into that cell (rewarding the supply that responded to the price signal). This couples the systems intentionally — surge drives behavior, dispatch reinforces it.

### 13.4 Anti-pattern: matching only by surge

Some teams over-weight surge in the dispatch score, which causes the matcher to send drivers across town to chase a surge that's about to evaporate by the time they arrive. Mitigation: bound `w_surge` and decay the surge signal by predicted lag-to-arrival.

---

## 14. Failure Modes — With Recovery Procedures

A staff interview lives or dies here. Every important component needs a named failure and a named response.

### 14.1 Supply shard loss

- **Detection:** Ringpop gossip detects missing member in ~1 s.
- **Reassignment:** Cells owned by the lost node reassign to neighbors clockwise on the ring.
- **Effect:** Drivers in those cells appear missing for ≤1 ping cycle (≤4 s).
- **Recovery:** New owner loads latest Schemaless snapshot to seed memory; next pings overwrite with fresh data.
- **Worst-case freshness gap:** ~4 s for a slice of one city. Documented and acceptable.
- **Action:** Auto-recovery; alert if it happens > 1×/hour.

### 14.2 Offer Store unavailable

- **Detection:** CAS RPCs timeout or return 5xx; circuit breaker trips.
- **Effect:** Cannot enforce the offer invariant.
- **Response:** **Halt matching in affected region.** Better to delay than double-offer.
- **Rider UX:** "Finding driver…" with extended timeout, fall through to retry after 30 s.
- **Action:** Page on-call. This is one of two **fail-closed** dependencies.

### 14.3 Maps/ETA degraded

- **Detection:** P99 latency spike or error rate.
- **Response:** Fall back to **haversine distance × city-specific multiplier** as the score input.
- **Effect:** Match quality drops by 5–10%; service stays up.
- **Action:** Page if sustained > 5 min. **Fail-open.**

### 14.4 DISCO crash mid-batch

- **Detection:** Pod liveness probe.
- **Recovery:** Stateless. Sibling pod re-picks pending requests from Demand on next batch tick.
- **Offers in flight:** Already CAS'd in the Offer Store, so they proceed. Push to driver is idempotent on offer id.
- **Worst-case impact:** ~1 batch window of latency added for in-flight requests.

### 14.5 Driver decline cascade

Covered in §12.4. Expand ring, relax filters, surface failure with re-request.

### 14.6 Rider cancel mid-match

- Demand writes a `cancelled` tombstone on the request.
- DISCO checks the tombstone before assignment commit; aborts if set.
- If an offer is already in flight, **let the TTL fire** rather than racing to revoke. Cheaper than coordinated cancel and avoids "ghost ride" races.

### 14.7 Driver goes offline mid-offer

- Edge detects disconnect, marks `stale` after 10 s.
- Supply demotes driver but offer record stays.
- Offer TTL (15 s) fires.
- Request returns to queue.
- **Worst-case latency add:** 15 s. Mitigated by graceful-disconnect signal from driver app to clear immediately.

### 14.8 Region isolation breach

- A bad deploy or corrupt index in NYC must not touch SF.
- Enforce by: separate DISCO + Supply + Offer Store partitions per region; no cross-region calls on hot path; canary deploys per region.
- Cross-region calls only for analytics rollup, never for matching.

### 14.9 Network partition between DISCO and Supply

- **Detection:** RPC timeout.
- **Response:** DISCO cannot match without candidates; halt that city's matching until recovery.
- Don't try to match from a cached candidate set — it will be hopelessly stale within seconds.

### 14.10 Schemaless snapshot lag during cold start

- New Supply node loads snapshot up to N seconds old.
- For N seconds, that shard is "warming" and excluded from candidate queries.
- Other shards take the load; warming shard auto-joins once it has caught up via ping stream.

---

## 15. Production Concerns

What distinguishes a working design from a designed-for-production design.

### 15.1 Shadow matching

Run a candidate matching policy in parallel with production. Compare outcomes offline. Specifically:

- Real production matches commit and ship offers to drivers.
- Shadow matcher consumes the same request stream, picks a different driver per request, logs the choice.
- Offline analysis: compare ETA, acceptance, completion rate between control and shadow.
- Promote shadow to production via gradual rollout (1% → 10% → 100%) when shadow is materially better.

### 15.2 Dispatch replay

Save the full request + supply state stream per city. Replay against a candidate policy in a sandbox. Used for:

- Onboarding a new city: tune batch window and ring expansion against synthetic load.
- Regression testing a policy change against last week's traffic.
- Postmortems: replay an incident with a fix to verify it would have prevented the issue.

### 15.3 A/B routing for matching policy

Each rider hashes to a policy bucket (control / treatment). Stable per rider so they don't see flapping behavior. Per-bucket metrics: match latency P50/P99, decline rate, ETA, completion rate, NPS.

### 15.4 Per-cell metrics

Dashboards at r=7 granularity:

- Supply count, demand count, supply/demand ratio.
- Match latency P50/P99 per cell.
- Decline rate per cell.
- Ring-expand rate (how often k=1 fails).
- Fallback-to-haversine rate.
- Time-since-last-ping distribution (stale-driver health).

### 15.5 Per-city kill switches

Pause matching in a region without redeploy. Used during incidents (degraded Maps, spike in fraud signals, etc.).

### 15.6 Canarying matching policy

Per-region canary. Roll out a new scoring weight to one small city first; promote if metrics hold.

---

## 16. What This Design Does Not Solve

Be explicit. Naming gaps is a staff signal.

- **Dispatch-ahead positioning.** Predicting demand 5–10 min out and incentivizing drivers to reposition. Requires ML inference on the hot path, demand forecasting models, and rider-facing incentives. Separate system.
- **Driver income equity over long horizons.** A single match optimizes assignment cost; driver income variance across a shift is a separate optimization, usually handled by per-driver "next match weight" boosts.
- **Pool / shared rides** (sketched above). Different solver, different latency budget.
- **Multi-modal trips.** Train-leg + ride-leg orchestration is a separate problem.
- **Airport queues.** FIFO virtual queue layered on top of normal matching.
- **Cross-city transfers.** Drivers crossing city boundaries during a trip need handoff between region clusters — owned by Trip Service.
- **Adversarial behavior.** Fake GPS, decline farming, ghost rides. Fraud detection runs alongside but does not block the hot path.
- **Hot cells beyond a single sub-shard.** A 50,000-driver concert venue may need its own bespoke routing — manual operations work.
- **Cancellation games.** Drivers who accept then cancel to game incentives. Mitigated by acceptance-rate scoring, not by the matcher itself.

---

## 17. Mental Models to Carry Out of This Note

1. **Hot path is region-local, period.** If the design has a single global anything on the match path, push back.
2. **Live position is a stream, not a record.** Durable writes are sampled.
3. **Match is an assignment problem.** Greedy is the wrong default at scale.
4. **Exactly one strong-consistency island: the offer ledger.** Everything else is eventually consistent and reconciles from the stream.
5. **Fail open on quality (ETA), fail closed on invariants (offers).** Name both explicitly.
6. **Shard via consistent hashing on a coarse spatial cell** to keep the system local under rebalance.
7. **Bounded fanout, bounded ring expansion, bounded retries.** Every unbounded loop is a P99 tail in waiting.
8. **Stateless control plane, stateful data plane.** Deploy velocity without losing committed state.
9. **Decline is signal, not noise.** Model it.
10. **Surge is control theory, not pricing.** Damping prevents oscillation.

---

## 18. Practice Prompts

- Walk through the offer state machine including driver disconnect mid-offer, rider cancel after CAS, and DISCO crash between CAS and push.
- Size the Offer Store: write QPS, key cardinality, TTL behavior, hot-key risk. What store would you pick and why?
- Design the batching window controller. What signals drive window length per city?
- Propose a back-pressure mechanism when matching can't keep up with demand. What does the rider see?
- Compare H3 vs S2 for this specific use case in three sentences each.
- Why is the Offer Store keyed by `driverId` and not by `requestId`? What invariant does that choice protect?
- Describe how surge multipliers re-enter the dispatch score and what damping prevents.
- Sketch the data flow for shadow matching without affecting production offers.
- A new product launches: "scheduled rides 1 hour in advance". What changes in this design?
- 10× scale (50 M drivers): where does this system break first?
- Pick one component and propose a fail-open vs fail-closed decision matrix.
- Walk through the assignment algorithm for a 4×4 cost matrix end-to-end.

---

## 19. References And Further Reading

- Uber Engineering: H3 Hexagonal Hierarchical Spatial Index. <https://www.uber.com/us/en/blog/h3/>
- Uber Engineering: Ringpop / TChannel for sharded services.
- Google Research: S2 Geometry Library.
- Hungarian algorithm (Kuhn–Munkres): O(n³) bipartite assignment.
- Jonker–Volgenant LAP solver — typically ~3× faster constant factor.
- Contraction Hierarchies (Geisberger et al.) — graph preprocessing for road networks.
- Customizable Route Planning (Delling et al.) — CH variant designed for live traffic updates.
- Bertsekas, "Auction Algorithms" — sparse assignment, naturally parallel.
- DiDi engineering blog: real-time dispatch papers (KDD).
- Lyft engineering blog: dispatch and pricing posts.
